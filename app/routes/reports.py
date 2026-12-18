from flask import (Blueprint, render_template, request, Response, send_file,
                   current_app, flash, redirect, url_for)
from flask_login import login_required
from app import db
from app.models.timesheet import TimesheetEntry
from app.models.project import Project
from app.models.customer import Customer
from app.models.settings import Settings
from app.models.fiscal import FiscalPeriod
from datetime import datetime, timedelta, date as date_cls
import calendar
import pandas as pd
import io
from fpdf import FPDF
from fpdf.fonts import FontFace

reports_bp = Blueprint('reports', __name__, url_prefix='/reports')


def _latin1(value):
    """I font core di fpdf2 supportano solo latin-1: i caratteri fuori set
    vengono sostituiti invece di far fallire la generazione."""
    return str(value).encode('latin-1', 'replace').decode('latin-1')


def _eur(value):
    """Importo in formato italiano, es. 1.234,56"""
    return '{:,.2f}'.format(float(value or 0)).replace(',', 'X').replace('.', ',').replace('X', '.')


def _weekdays_between(start, end):
    """Numero di giorni feriali (Lun-Ven) tra due date, estremi inclusi."""
    if not start or not end or end < start:
        return 0
    count = 0
    d = start
    while d <= end:
        if d.weekday() < 5:
            count += 1
        d += timedelta(days=1)
    return count


def _billable_days_span(last_worked, project, month_start, month_end, ferie_entries=None):
    """Giorni fatturabili come giorni feriali (Lun-Ven) continuativi dall'inizio
    della commessa (o inizio mese) fino all'ultimo giorno effettivamente registrato
    nel mese. Non serve registrare ogni giorno: si fattura l'intero periodo lavorato.
    Il range e' ritagliato sull'inizio/fine commessa e sui confini del mese.
    I giorni di ferie che cadono nel periodo vengono sottratti."""
    eff_start = max(month_start, project.start_date) if project.start_date else month_start
    eff_end = min(last_worked, month_end)
    if project.end_date and project.end_date < eff_end:
        eff_end = project.end_date
    days = _weekdays_between(eff_start, eff_end)
    if ferie_entries:
        for fdate, fdays in ferie_entries:
            if eff_start <= fdate <= eff_end and fdate.weekday() < 5:
                days -= fdays
    return max(days, 0)


def _trasferta_expenses(timesheets):
    """Spese rimborsabili per ogni giorno registrato come trasferta.

    Gli importi sono quelli confermati sulla singola voce di timesheet
    (proposti dalla commessa al momento dell'inserimento, ma correggibili
    giornata per giornata) e maturano una volta per giornata: se un giorno
    risulta spezzato su piu' voci, le spese vengono conteggiate una sola volta,
    prendendo quelle della prima voce registrata."""
    rows = []
    charged_days = set()
    entries = sorted(
        (t for t in timesheets if t.is_trasferta and not t.is_ferie and t.project),
        key=lambda t: (t.work_date, t.id)
    )
    for t in entries:
        if t.work_date in charged_days:
            continue
        charged_days.add(t.work_date)
        transport = float(t.trasferta_transport or 0)
        meal = float(t.trasferta_meal or 0)
        extra = float(t.trasferta_extra or 0)
        rows.append({
            'date': t.work_date,
            'project': t.project,
            'customer': t.project.customer,
            'transport': transport,
            'meal': meal,
            'extra': extra,
            'total': transport + meal + extra,
        })
    return rows


def _expenses_by_customer(expense_rows):
    """Totale spese di trasferta per cliente, per la riga di riepilogo."""
    totals = {}
    for r in expense_rows:
        cid = r['customer'].id
        totals[cid] = totals.get(cid, 0.0) + r['total']
    return totals


def _group_by_customer(projects, month_start, month_end, ferie_entries, expenses_by_customer=None):
    """Raggruppa le voci per progetto in una riga per cliente. I giorni e le
    settimane NON vengono sommati commessa per commessa (creerebbe doppio
    conteggio): si calcola un unico periodo per cliente, dall'inizio della prima
    commessa fino all'ultimo giorno registrato, meno le ferie del periodo."""
    by_customer = {}
    for it in projects:
        cid = it['customer'].id
        if cid not in by_customer:
            by_customer[cid] = {
                'customer': it['customer'],
                'projects': [],
                'mondays': set(),
                'codes': [],
                'names': [],
                'rates': set(),
            }
        g = by_customer[cid]
        g['projects'].append(it)
        g['mondays'] |= it['mondays']
        g['codes'].append(it['project'].code)
        g['names'].append(it['project'].name)
        g['rates'].add(float(it['rate']))

    rows = []
    for g in by_customer.values():
        # Periodo unico del cliente (nessun doppio conteggio tra le commesse)
        eff_start = min(
            (max(month_start, it['project'].start_date) if it['project'].start_date else month_start)
            for it in g['projects']
        )
        eff_end = min(month_end, max(it['last_worked'] for it in g['projects']))
        days = _weekdays_between(eff_start, eff_end)
        for fdate, fdays in ferie_entries:
            if eff_start <= fdate <= eff_end and fdate.weekday() < 5:
                days -= fdays
        days = max(days, 0)

        single_rate = next(iter(g['rates'])) if len(g['rates']) == 1 else None
        if single_rate is not None:
            total = days * single_rate
        else:
            # Tariffe diverse tra commesse: ripiego sulla somma per progetto
            total = sum(it['total'] for it in g['projects'])

        expenses = (expenses_by_customer or {}).get(g['customer'].id, 0.0)
        rows.append({
            'customer': g['customer'],
            'code': ', '.join(g['codes']),
            'name': ', '.join(g['names']),
            'weeks_worked': len(g['mondays']),
            'days': days,
            'total': total,
            'rate': single_rate,
            'expenses': expenses,
            'total_with_expenses': total + expenses,
        })
    rows.sort(key=lambda x: x['customer'].company_name)
    return rows

def _monthly_summary(year, month):
    """Riepilogo del mese: righe per cliente, spese di trasferta e totali.

    Logica condivisa da /monthly, dall'export PDF e dalla generazione dei dati
    per la fattura elettronica, cosi' i tre restituiscono sempre gli stessi
    numeri.
    """
    timesheets = TimesheetEntry.query.filter(
        db.extract('year', TimesheetEntry.work_date) == year,
        db.extract('month', TimesheetEntry.work_date) == month
    ).all()

    # Si fatturano i giorni feriali continuativi dall'inizio della commessa fino
    # all'ultimo giorno registrato nel mese: non serve registrare ogni giorno.
    per_project = {}
    for t in timesheets:
        if t.is_ferie or not t.project:
            continue
        pid = t.project_id
        monday = t.work_date - timedelta(days=t.work_date.weekday())
        if pid not in per_project:
            per_project[pid] = {
                'project': t.project,
                'customer': t.project.customer,
                'rate': t.project.daily_rate,
                'mondays': set(),
                'last_worked': t.work_date
            }
        per_project[pid]['mondays'].add(monday)
        if t.work_date > per_project[pid]['last_worked']:
            per_project[pid]['last_worked'] = t.work_date

    month_start = datetime(year, month, 1).date()
    month_end = datetime(year, month, calendar.monthrange(year, month)[1]).date()
    ferie_entries = [(t.work_date, float(t.days_worked)) for t in timesheets if t.is_ferie]

    projects = list(per_project.values())
    for item in projects:
        item['days'] = _billable_days_span(item['last_worked'], item['project'],
                                           month_start, month_end, ferie_entries)
        item['total'] = item['days'] * float(item['rate'])

    expense_rows = _trasferta_expenses(timesheets)
    total_expenses = sum(r['total'] for r in expense_rows)

    summary = _group_by_customer(projects, month_start, month_end, ferie_entries,
                                 _expenses_by_customer(expense_rows))
    total_general = sum(item['total'] for item in summary)

    return {
        'timesheets': timesheets,
        'projects': projects,
        'summary': summary,
        'expense_rows': expense_rows,
        'total_general': total_general,
        'total_expenses': total_expenses,
        'total_with_expenses': total_general + total_expenses,
    }

def _tax_forfettario(fatturato_lordo):
    """Simulazione del regime forfettario su un fatturato.

    La base e' il fatturato lordo complessivo: compensi piu' i rimborsi delle
    spese di trasferta, che concorrono al fatturato. Il calcolo e' lineare,
    quindi la somma dei mesi coincide con il calcolo sul totale dell'anno.
    Usata dal riepilogo mensile e da quello annuale, che restano allineati.
    """
    coeff_redditivita = current_app.config.get('TAX_COEFF_REDDITIVITA', 0.67)
    aliquota_inps = current_app.config.get('TAX_ALIQUOTA_INPS', 0.2623)
    aliquota_imposta = current_app.config.get('TAX_ALIQUOTA_IMPOSTA', 0.15)

    reddito_imponibile_lordo = fatturato_lordo * coeff_redditivita
    contributi_inps = reddito_imponibile_lordo * aliquota_inps
    reddito_imponibile_fiscale = reddito_imponibile_lordo - contributi_inps
    imposta_sostitutiva = reddito_imponibile_fiscale * aliquota_imposta
    return {
        'fatturato_lordo': fatturato_lordo,
        'coeff_redditivita': coeff_redditivita,
        'aliquota_inps': aliquota_inps,
        'aliquota_imposta': aliquota_imposta,
        'reddito_imponibile_lordo': reddito_imponibile_lordo,
        'contributi_inps': contributi_inps,
        'reddito_imponibile_fiscale': reddito_imponibile_fiscale,
        'imposta_sostitutiva': imposta_sostitutiva,
        'totale_da_pagare': contributi_inps + imposta_sostitutiva,
        'netto_in_tasca': fatturato_lordo - contributi_inps - imposta_sostitutiva,
    }


MESI_BREVI = ('Gen', 'Feb', 'Mar', 'Apr', 'Mag', 'Giu',
              'Lug', 'Ago', 'Set', 'Ott', 'Nov', 'Dic')


def _annual_summary(year):
    """Riepilogo dell'anno per cliente, costruito sommando i riepiloghi mensili.

    Si parte da _monthly_summary per ogni mese, cosi' i totali coincidono con
    quanto fatturato mese per mese. Per ogni cliente si tiene anche il dettaglio
    dei contratti (commesse): un rinnovo a meta' anno compare come due righe
    distinte, ognuna con la sua tariffa, e lo storico resta leggibile.
    """
    customers = {}
    month_totals = [0.0] * 12
    expense_rows = []

    for month in range(1, 13):
        data = _monthly_summary(year, month)
        expense_rows.extend(data['expense_rows'])
        expenses_by_project = {}
        for r in data['expense_rows']:
            pid = r['project'].id
            expenses_by_project[pid] = expenses_by_project.get(pid, 0.0) + r['total']

        for row in data['summary']:
            cust = row['customer']
            c = customers.setdefault(cust.id, {
                'customer': cust,
                'months': [0.0] * 12,
                'days': 0.0,
                'compensi': 0.0,
                'expenses': 0.0,
                'total': 0.0,
                'contracts': {},
                'month_detail': [None] * 12,
            })
            # Dettaglio del mese, per il PDF: giorni, tariffa, compensi, spese
            c['month_detail'][month - 1] = {
                'days': float(row['days']),
                'weeks': row['weeks_worked'],
                'rate': row['rate'],
                'code': row['code'],
                'compensi': float(row['total']),
                'expenses': float(row['expenses']),
                'total': float(row['total_with_expenses']),
            }
            c['months'][month - 1] += row['total_with_expenses']
            c['days'] += float(row['days'])
            c['compensi'] += float(row['total'])
            c['expenses'] += float(row['expenses'])
            c['total'] += float(row['total_with_expenses'])
            month_totals[month - 1] += row['total_with_expenses']

        # Dettaglio per contratto. Il totale del cliente conta il periodo del
        # mese una volta sola; le singole commesse invece calcolano ognuna il
        # proprio periodo, che puo' sovrapporsi a quello delle altre. Per far
        # tornare la somma del dettaglio con il totale del cliente, giorni e
        # compensi del cliente si ripartiscono in proporzione tra le commesse.
        summary_by_customer = {row['customer'].id: row for row in data['summary']}
        items_by_customer = {}
        for it in data['projects']:
            items_by_customer.setdefault(it['customer'].id, []).append(it)

        for cid, items in items_by_customer.items():
            row = summary_by_customer[cid]
            raw_days = sum(float(it['days']) for it in items)
            raw_total = sum(float(it['total']) for it in items)
            for it in items:
                project = it['project']
                if len(items) == 1:
                    days, compensi = float(row['days']), float(row['total'])
                else:
                    days = (float(row['days']) * float(it['days']) / raw_days
                            if raw_days else 0.0)
                    compensi = (float(row['total']) * float(it['total']) / raw_total
                                if raw_total else 0.0)
                k = customers[cid]['contracts'].setdefault(project.id, {
                    'project': project,
                    'rate': float(project.daily_rate or 0),
                    'days': 0.0,
                    'compensi': 0.0,
                    'expenses': 0.0,
                    'first_month': month,
                    'last_month': month,
                    'shared': False,
                })
                k['days'] += days
                k['compensi'] += compensi
                k['expenses'] += expenses_by_project.get(project.id, 0.0)
                k['last_month'] = month
                if len(items) > 1:
                    k['shared'] = True

    rows = []
    grand_total = sum(c['total'] for c in customers.values())
    for c in customers.values():
        c['contracts'] = sorted(c['contracts'].values(),
                                key=lambda k: (k['project'].start_date, k['project'].code))
        c['months_billed'] = sum(1 for v in c['months'] if v)
        # Tariffa media effettiva: utile quando nell'anno cambia il contratto
        c['avg_rate'] = c['compensi'] / c['days'] if c['days'] else 0.0
        c['share'] = c['total'] / grand_total * 100 if grand_total else 0.0
        rows.append(c)
    rows.sort(key=lambda c: -c['total'])

    tax_months = [_tax_forfettario(v) for v in month_totals]
    tax_total = {k: sum(t[k] for t in tax_months)
                 for k in ('fatturato_lordo', 'contributi_inps',
                           'imposta_sostitutiva', 'totale_da_pagare', 'netto_in_tasca')}

    return {
        'year': year,
        'rows': rows,
        'month_totals': month_totals,
        'tax_months': tax_months,
        'expense_rows': sorted(expense_rows, key=lambda r: r['date']),
        'tax_total': tax_total,
        'tax_rates': tax_months[0] if tax_months else None,
        'days': sum(c['days'] for c in rows),
        'compensi': sum(c['compensi'] for c in rows),
        'expenses': sum(c['expenses'] for c in rows),
        'total': grand_total,
    }


def _fiscal_map(year):
    """Anno fiscale di ogni mese dell'anno di lavoro: {mese: anno fiscale}."""
    mappa = {m: year for m in range(1, 13)}
    for r in FiscalPeriod.query.filter_by(year=year).all():
        mappa[r.month] = r.fiscal_year
    return mappa


def _fiscal_summary(fiscal_year, known_totals=None):
    """Fatturato e simulazione fiscale di un anno fiscale.

    Comprende i mesi di lavoro dichiarati in quell'anno, anche se lavorati in
    un altro (tipicamente dicembre dell'anno prima, incassato a gennaio), e
    lascia fuori quelli del suo anno dichiarati altrove. known_totals
    {(anno, mese): fatturato} evita di ricalcolare mesi gia' noti.
    """
    known_totals = known_totals or {}
    mesi = {(fiscal_year, m) for m in range(1, 13)}
    spostati = []
    for r in FiscalPeriod.query.filter(db.or_(FiscalPeriod.year == fiscal_year,
                                              FiscalPeriod.fiscal_year == fiscal_year)).all():
        if r.year == fiscal_year and r.fiscal_year != fiscal_year:
            mesi.discard((r.year, r.month))
            spostati.append((r.year, r.month, r.fiscal_year))
        elif r.fiscal_year == fiscal_year:
            mesi.add((r.year, r.month))

    def fatturato(y, m):
        if (y, m) not in known_totals:
            known_totals[(y, m)] = _monthly_summary(y, m)['total_with_expenses']
        return known_totals[(y, m)]

    righe = []
    for y, m in sorted(mesi):
        tot = fatturato(y, m)
        if not tot:
            continue
        riga = _tax_forfettario(tot)
        riga.update({'year': y, 'month': m, 'altro_anno': y != fiscal_year,
                     'label': '%s %d' % (MESI_BREVI[m - 1], y)})
        righe.append(riga)

    usciti = []
    for y, m, fy in sorted(spostati):
        tot = fatturato(y, m)
        if tot:
            usciti.append({'label': '%s %d' % (MESI_BREVI[m - 1], y), 'fiscal_year': fy,
                           'fatturato_lordo': tot})

    return {
        'fiscal_year': fiscal_year,
        'rows': righe,
        'moved_out': usciti,
        'total': _tax_forfettario(sum(r['fatturato_lordo'] for r in righe)),
    }


@reports_bp.route('/fiscal-year', methods=['POST'])
@login_required
def set_fiscal_year():
    """Salva l'anno fiscale di dichiarazione di uno o piu' mesi di lavoro."""
    year = request.form.get('year', type=int)
    if not year:
        flash('Anno non valido.', 'danger')
        return redirect(url_for('reports.annual'))
    cambiati = 0
    for m in range(1, 13):
        fy = request.form.get('fy_%d' % m, type=int)
        if fy is None:
            continue
        if fy not in (year - 1, year, year + 1):
            continue
        if FiscalPeriod.fiscal_year_of(year, m) != fy:
            FiscalPeriod.set(year, m, fy)
            cambiati += 1
    db.session.commit()
    if cambiati:
        flash('Anno fiscale aggiornato per %d mes%s.' % (cambiati, 'e' if cambiati == 1 else 'i'),
              'success')
    destinazione = request.form.get('next') or url_for('reports.annual', year=year)
    if not destinazione.startswith('/'):
        destinazione = url_for('reports.annual', year=year)
    return redirect(destinazione)


def _years_with_data():
    """Anni con almeno una giornata registrata, dal piu' recente."""
    anni = db.session.query(
        db.extract('year', TimesheetEntry.work_date).label('anno')
    ).distinct().all()
    return sorted({int(a.anno) for a in anni if a.anno is not None}, reverse=True)


@reports_bp.route('/annual', methods=['GET'])
@login_required
def annual():
    year = request.args.get('year', datetime.now().year, type=int)

    data = _annual_summary(year)
    previous = _annual_summary(year - 1)
    prev_by_customer = {c['customer'].id: c for c in previous['rows']}

    for c in data['rows']:
        prev = prev_by_customer.get(c['customer'].id)
        c['prev_total'] = prev['total'] if prev else 0.0
        c['delta_pct'] = ((c['total'] - c['prev_total']) / c['prev_total'] * 100
                          if c['prev_total'] else None)

    # Clienti fatturati l'anno prima e non in questo: restano visibili nel confronto
    current_ids = {c['customer'].id for c in data['rows']}
    lost = [p for p in previous['rows'] if p['customer'].id not in current_ids]

    years = sorted(set(_years_with_data()) | {year}, reverse=True)

    known = {}
    for y, d in ((year, data), (year - 1, previous)):
        for i, v in enumerate(d['month_totals']):
            known[(y, i + 1)] = v
    fiscale = _fiscal_summary(year, known)

    return render_template('reports/annual.html',
                           fiscal_map=_fiscal_map(year),
                           fiscale=fiscale,
                           title='Riepilogo Annuale',
                           year=year,
                           years=years,
                           data=data,
                           previous=previous,
                           lost=lost,
                           mesi=MESI_BREVI)


@reports_bp.route('/annual/export_excel', methods=['GET'])
@login_required
def export_annual_excel():
    year = request.args.get('year', datetime.now().year, type=int)
    data = _annual_summary(year)

    clienti = []
    for c in data['rows']:
        riga = {'Cliente': c['customer'].company_name,
                'P.IVA': c['customer'].vat_number or ''}
        for i, nome in enumerate(MESI_BREVI):
            riga[nome] = round(c['months'][i], 2)
        riga.update({
            'Giornate': c['days'],
            'Compensi': round(c['compensi'], 2),
            'Spese Trasferta': round(c['expenses'], 2),
            'Totale': round(c['total'], 2),
            'Tariffa Media': round(c['avg_rate'], 2),
            'Quota %': round(c['share'], 1),
        })
        clienti.append(riga)

    contratti = []
    for c in data['rows']:
        for k in c['contracts']:
            p = k['project']
            contratti.append({
                'Cliente': c['customer'].company_name,
                'Commessa': p.code,
                'Progetto': p.name,
                'Inizio Contratto': p.start_date,
                'Fine Contratto': p.end_date,
                'Rinnova': p.previous_project.code if p.previous_project else '',
                'Mesi': '%s - %s' % (MESI_BREVI[k['first_month'] - 1],
                                     MESI_BREVI[k['last_month'] - 1]),
                'Tariffa': k['rate'],
                'Giornate': round(k['days'], 1),
                'Compensi': round(k['compensi'], 2),
                'Spese Trasferta': round(k['expenses'], 2),
                'Totale': round(k['compensi'] + k['expenses'], 2),
            })

    voci_fiscali = (('Fatturato lordo', 'fatturato_lordo'),
                    ('Contributi INPS', 'contributi_inps'),
                    ('Imposta sostitutiva', 'imposta_sostitutiva'),
                    ('Da tenere da parte', 'totale_da_pagare'),
                    ('Netto in tasca', 'netto_in_tasca'))
    fiscale = []
    for etichetta, chiave in voci_fiscali:
        riga = {'Voce': etichetta}
        for i, nome in enumerate(MESI_BREVI):
            riga[nome] = round(data['tax_months'][i][chiave], 2)
        riga['Totale'] = round(data['tax_total'][chiave], 2)
        fiscale.append(riga)

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        pd.DataFrame(clienti).to_excel(writer, index=False, sheet_name='Clienti')
        pd.DataFrame(contratti).to_excel(writer, index=False, sheet_name='Contratti')
        pd.DataFrame(fiscale).to_excel(writer, index=False, sheet_name='Fiscale')
    output.seek(0)
    return send_file(output, as_attachment=True,
                     download_name='riepilogo_annuale_%d.xlsx' % year,
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


class _AnnualPDF(FPDF):
    """PDF orizzontale con intestazione ripetuta e numero di pagina."""

    def __init__(self, titolo, sottotitolo):
        super().__init__(orientation='L', unit='mm', format='A4')
        self.titolo = titolo
        self.sottotitolo = sottotitolo
        self.set_auto_page_break(auto=True, margin=14)
        self.set_margins(10, 10, 10)

    def header(self):
        self.set_font('Helvetica', 'B', 9)
        self.set_text_color(90, 90, 90)
        self.cell(0, 5, _latin1(self.titolo), new_x='RIGHT', new_y='TOP')
        self.set_font('Helvetica', '', 8)
        self.cell(0, 5, _latin1(self.sottotitolo), align='R', new_x='LMARGIN', new_y='NEXT')
        self.set_draw_color(200, 200, 200)
        self.line(10, self.get_y() + 1, 287, self.get_y() + 1)
        self.ln(4)
        self.set_text_color(0, 0, 0)

    def footer(self):
        self.set_y(-10)
        self.set_font('Helvetica', 'I', 7)
        self.set_text_color(120, 120, 120)
        self.cell(0, 5, _latin1('Pagina %d di {nb}' % self.page_no()), align='C')
        self.set_text_color(0, 0, 0)

    def section(self, titolo, nota=None, spazio=25):
        # Una sezione non inizia in fondo alla pagina con la sola intestazione;
        # spazio sono i mm che servono per tenere insieme una tabella breve.
        if self.get_y() + spazio > self.h - 14:
            self.add_page()
        self.ln(2)
        self.set_font('Helvetica', 'B', 11)
        self.set_text_color(13, 71, 161)
        self.cell(0, 6, _latin1(titolo), new_x='LMARGIN', new_y='NEXT')
        self.set_text_color(0, 0, 0)
        if nota:
            self.set_font('Helvetica', 'I', 7.5)
            self.set_text_color(100, 100, 100)
            self.multi_cell(0, 3.6, _latin1(nota), new_x='LMARGIN', new_y='NEXT')
            self.set_text_color(0, 0, 0)
        self.ln(1)
        self.set_font('Helvetica', '', 7.5)


def _pct(value):
    return ('%.1f' % value).replace('.', ',') + '%'


def _giorni(value):
    value = round(float(value or 0), 1)
    return ('%g' % value).replace('.', ',')


def _variazione(corrente, precedente):
    if not precedente:
        return '-'
    return ('%+.1f' % ((corrente - precedente) / precedente * 100)).replace('.', ',') + '%'


@reports_bp.route('/annual/export_pdf', methods=['GET'])
@login_required
def export_annual_pdf():
    """Riepilogo annuale in PDF: sintesi, fatturato per cliente e mese con la
    simulazione fiscale, dettaglio mensile per cliente, contratti e spese."""
    year = request.args.get('year', datetime.now().year, type=int)
    data = _annual_summary(year)
    previous = _annual_summary(year - 1)
    prev_by_customer = {c['customer'].id: c for c in previous['rows']}
    settings = Settings.get()
    tax = _tax_forfettario(data['total'])
    known = {}
    for y, d in ((year, data), (year - 1, previous)):
        for i, v in enumerate(d['month_totals']):
            known[(y, i + 1)] = v
    fiscale = _fiscal_summary(year, known)

    intestazione = settings.intestazione or current_app.config.get('APP_NAME', 'Timesheet')
    if settings.partita_iva:
        intestazione += ' - P.IVA ' + settings.partita_iva
    pdf = _AnnualPDF('Riepilogo Annuale %d' % year,
                     '%s - generato il %s' % (intestazione,
                                              date_cls.today().strftime('%d/%m/%Y')))
    pdf.alias_nb_pages()
    pdf.add_page()

    bold = FontFace(emphasis='BOLD')
    head = FontFace(emphasis='BOLD', fill_color=(226, 232, 243))
    totale = FontFace(emphasis='BOLD', fill_color=(207, 226, 255))
    netto = FontFace(emphasis='BOLD', fill_color=(209, 231, 221))
    accanto = FontFace(emphasis='BOLD', fill_color=(255, 243, 205))
    tabella = dict(padding=(0.8, 1.2), line_height=4, headings_style=head)

    pdf.set_font('Helvetica', 'B', 16)
    pdf.cell(0, 9, _latin1('Riepilogo Annuale %d' % year), new_x='LMARGIN', new_y='NEXT')

    if not data['rows']:
        pdf.set_font('Helvetica', '', 10)
        pdf.cell(0, 8, _latin1('Nessun dato presente per il %d.' % year))
        output = io.BytesIO(bytes(pdf.output()))
        return send_file(output, as_attachment=True, mimetype='application/pdf',
                         download_name='riepilogo_annuale_%d.pdf' % year)

    # --- 1. Sintesi ---------------------------------------------------------
    avg = data['compensi'] / data['days'] if data['days'] else 0.0
    prev_avg = previous['compensi'] / previous['days'] if previous['days'] else 0.0
    mesi_fatturati = sum(1 for v in data['month_totals'] if v)
    pdf.section('1. Sintesi dell\'anno', 'Confronto con il %d. Importi in euro.' % (year - 1))
    with pdf.table(col_widths=(70, 40, 40, 30), text_align=('LEFT', 'RIGHT', 'RIGHT', 'RIGHT'),
                   width=180, align='LEFT', **tabella) as t:
        r = t.row()
        for h in ('Indicatore', str(year), str(year - 1), 'Variazione'):
            r.cell(h)
        for etichetta, cur, prev, fmt in (
                ('Fatturato lordo (compensi + spese)', data['total'], previous['total'], _eur),
                ('Compensi', data['compensi'], previous['compensi'], _eur),
                ('Spese di trasferta', data['expenses'], previous['expenses'], _eur),
                ('Giornate fatturate', data['days'], previous['days'], _giorni),
                ('Tariffa media effettiva', avg, prev_avg, _eur),
                ('Netto in tasca stimato', tax['netto_in_tasca'],
                 _tax_forfettario(previous['total'])['netto_in_tasca'], _eur)):
            r = t.row()
            r.cell(_latin1(etichetta))
            r.cell(fmt(cur))
            r.cell(fmt(prev) if prev else '-')
            r.cell(_variazione(cur, prev))
    pdf.set_font('Helvetica', '', 7.5)
    pdf.ln(1)
    pdf.cell(0, 4, _latin1('Clienti fatturati: %d - Mesi fatturati: %d - Media mensile sui mesi '
                           'fatturati: %s' % (len(data['rows']), mesi_fatturati,
                                              _eur(data['total'] / mesi_fatturati if mesi_fatturati else 0))),
             new_x='LMARGIN', new_y='NEXT')

    # --- 2. Fatturato per cliente e mese + fiscale --------------------------
    pdf.section('2. Fatturato per cliente e mese',
                'Importi comprensivi delle spese di trasferta, calcolati con le regole del riepilogo '
                'mensile. Contributi INPS, imposta sostitutiva e netto sono una stima per competenza.')
    larghezze = (40,) + (15.5,) * 12 + (14, 23, 14)
    allineamento = ('LEFT',) + ('RIGHT',) * 15
    pdf.set_font('Helvetica', '', 6.8)
    with pdf.table(col_widths=larghezze, text_align=allineamento, **tabella) as t:
        r = t.row()
        for h in ('Cliente',) + MESI_BREVI + ('Giorni', 'Totale', 'Quota'):
            r.cell(h)
        for c in data['rows']:
            r = t.row()
            r.cell(_latin1(c['customer'].company_name))
            for v in c['months']:
                r.cell(_eur(v) if v else '-')
            r.cell(_giorni(c['days']))
            r.cell(_eur(c['total']))
            r.cell(_pct(c['share']))
        r = t.row(style=totale)
        r.cell('TOTALE')
        for v in data['month_totals']:
            r.cell(_eur(v) if v else '-')
        r.cell(_giorni(data['days']))
        r.cell(_eur(data['total']))
        r.cell('100%')
        for etichetta, chiave in (('Contributi INPS', 'contributi_inps'),
                                  ('Imposta sostitutiva', 'imposta_sostitutiva'),
                                  ('Da tenere da parte', 'totale_da_pagare'),
                                  ('Netto in tasca', 'netto_in_tasca')):
            stile = netto if chiave == 'netto_in_tasca' else (accanto if chiave == 'totale_da_pagare' else None)
            r = t.row(style=stile)
            r.cell(etichetta)
            for tm in data['tax_months']:
                r.cell(_eur(tm[chiave]) if tm['fatturato_lordo'] else '-')
            r.cell('')
            r.cell(_eur(data['tax_total'][chiave]))
            r.cell(_pct(data['tax_total'][chiave] / data['total'] * 100) if data['total'] else '')

    # --- 3. Simulazione fiscale dell'anno -----------------------------------
    pdf.section("3. Regime forfettario - simulazione sull'anno", spazio=60, nota=
                "Stessa formula del simulatore mensile. Nella realtà contributi e imposta si versano "
                "con saldo e acconti l'anno successivo: verifica con il commercialista.")
    with pdf.table(col_widths=(90, 35, 75), text_align=('LEFT', 'RIGHT', 'LEFT'),
                   width=200, align='LEFT', **tabella) as t:
        r = t.row()
        for h in ('Voce', 'Importo', 'Calcolo'):
            r.cell(h)
        for etichetta, valore, calcolo, stile in (
                ('Fatturato lordo', _eur(tax['fatturato_lordo']), 'Compensi + rimborsi spese', bold),
                ('Coefficiente di redditività', _pct(tax['coeff_redditivita'] * 100), '', None),
                ('Reddito imponibile lordo', _eur(tax['reddito_imponibile_lordo']),
                 'Fatturato x coefficiente', None),
                ('Contributi INPS (%s%%)' % ('%.2f' % (tax['aliquota_inps'] * 100)).replace('.', ','),
                 _eur(tax['contributi_inps']), 'Reddito imponibile x aliquota INPS', None),
                ('Reddito imponibile fiscale', _eur(tax['reddito_imponibile_fiscale']),
                 'Reddito lordo - contributi', None),
                ('Imposta sostitutiva (%s)' % _pct(tax['aliquota_imposta'] * 100),
                 _eur(tax['imposta_sostitutiva']), 'Reddito fiscale x aliquota', None),
                ('Da tenere da parte (contributi + imposta)', _eur(tax['totale_da_pagare']),
                 _pct(tax['totale_da_pagare'] / tax['fatturato_lordo'] * 100) + ' del fatturato', accanto),
                ('NETTO IN TASCA', _eur(tax['netto_in_tasca']),
                 _pct(tax['netto_in_tasca'] / tax['fatturato_lordo'] * 100) + ' del fatturato', netto)):
            r = t.row(style=stile)
            r.cell(_latin1(etichetta))
            r.cell(valore)
            r.cell(_latin1(calcolo))

    # --- Anno fiscale: mesi dichiarati nell'anno e quanto tenere da parte ---
    ft = fiscale['total']
    nota = ('Mesi di lavoro dichiarati nel %d, anche se lavorati prima (principio di cassa). '
            'Da tenere da parte: %s.' % (year, _eur(ft['totale_da_pagare'])))
    if fiscale['moved_out']:
        nota += ' Dichiarati in un altro anno: ' + ', '.join(
            '%s -> %d' % (u['label'], u['fiscal_year']) for u in fiscale['moved_out']) + '.'
    pdf.section('Anno fiscale %d - quanto tenere da parte' % year, nota,
                spazio=20 + 5 * (len(fiscale['rows']) + 2))
    with pdf.table(col_widths=(50, 38, 38, 38, 42, 38), text_align=('LEFT',) + ('RIGHT',) * 5,
                   width=244, align='LEFT', **tabella) as t:
        r = t.row()
        for h in ('Mese di lavoro', 'Fatturato', 'Contributi INPS', 'Imposta',
                  'Da tenere da parte', 'Netto'):
            r.cell(h)
        for f in fiscale['rows']:
            r = t.row()
            r.cell(_latin1(f['label'] + (' (lavorato nel %d)' % f['year'] if f['altro_anno'] else '')))
            for chiave in ('fatturato_lordo', 'contributi_inps', 'imposta_sostitutiva',
                           'totale_da_pagare', 'netto_in_tasca'):
                r.cell(_eur(f[chiave]))
        r = t.row(style=accanto)
        r.cell('TOTALE %d' % year)
        for chiave in ('fatturato_lordo', 'contributi_inps', 'imposta_sostitutiva',
                       'totale_da_pagare', 'netto_in_tasca'):
            r.cell(_eur(ft[chiave]))

    # --- 4. Dettaglio mensile per cliente -----------------------------------
    for c in data['rows']:
        prev = prev_by_customer.get(c['customer'].id)
        nota = 'Quota sul fatturato %s' % _pct(c['share'])
        if prev:
            nota += ' - %d: %s (%s)' % (year - 1, _eur(prev['total']),
                                        _variazione(c['total'], prev['total']))
        if c['customer'].vat_number:
            nota = 'P.IVA %s - %s' % (c['customer'].vat_number, nota)
        pdf.section('4. Dettaglio mensile - %s' % c['customer'].company_name, nota)
        with pdf.table(col_widths=(16, 52, 18, 16, 24, 30, 26, 30, 30, 30),
                       text_align=('LEFT', 'LEFT') + ('RIGHT',) * 8, **tabella) as t:
            r = t.row()
            for h in ('Mese', 'Commessa', 'Settimane', 'Giorni', 'Tariffa', 'Compensi',
                      'Spese', 'Totale', 'Da tenere da parte', 'Netto stimato'):
                r.cell(h)
            for i, d in enumerate(c['month_detail']):
                if not d:
                    continue
                stima = _tax_forfettario(d['total'])
                r = t.row()
                r.cell(MESI_BREVI[i])
                r.cell(_latin1(d['code']))
                r.cell(str(d['weeks']))
                r.cell(_giorni(d['days']))
                r.cell(_eur(d['rate']) if d['rate'] is not None else 'varie')
                r.cell(_eur(d['compensi']))
                r.cell(_eur(d['expenses']) if d['expenses'] else '-')
                r.cell(_eur(d['total']))
                r.cell(_eur(stima['totale_da_pagare']))
                r.cell(_eur(stima['netto_in_tasca']))
            stima = _tax_forfettario(c['total'])
            r = t.row(style=totale)
            r.cell('TOTALE')
            r.cell('%d mesi' % c['months_billed'])
            r.cell('')
            r.cell(_giorni(c['days']))
            r.cell(_eur(c['avg_rate']))
            r.cell(_eur(c['compensi']))
            r.cell(_eur(c['expenses']) if c['expenses'] else '-')
            r.cell(_eur(c['total']))
            r.cell(_eur(stima['totale_da_pagare']))
            r.cell(_eur(stima['netto_in_tasca']))

    # --- 5. Contratti --------------------------------------------------------
    pdf.section('5. Dettaglio per contratto',
                'Ogni contratto conserva la propria tariffa. (*) Mese condiviso con altre commesse '
                'dello stesso cliente: giorni e compensi ripartiti in proporzione.')
    with pdf.table(col_widths=(40, 60, 40, 22, 22, 18, 25, 22, 28),
                   text_align=('LEFT', 'LEFT', 'LEFT', 'LEFT') + ('RIGHT',) * 5, **tabella) as t:
        r = t.row()
        for h in ('Cliente', 'Commessa', 'Contratto', 'Mesi', 'Tariffa', 'Giorni',
                  'Compensi', 'Spese', 'Totale'):
            r.cell(h)
        for c in data['rows']:
            for k in c['contracts']:
                p = k['project']
                commessa = '%s - %s' % (p.code, p.name)
                if p.previous_project:
                    commessa += ' (rinnova %s)' % p.previous_project.code
                mesi = MESI_BREVI[k['first_month'] - 1]
                if k['last_month'] != k['first_month']:
                    mesi += '-' + MESI_BREVI[k['last_month'] - 1]
                r = t.row()
                r.cell(_latin1(c['customer'].company_name))
                r.cell(_latin1(commessa))
                r.cell(_latin1(p.period_label))
                r.cell(mesi)
                r.cell(_eur(k['rate']))
                r.cell(_giorni(k['days']) + (' *' if k.get('shared') else ''))
                r.cell(_eur(k['compensi']))
                r.cell(_eur(k['expenses']) if k['expenses'] else '-')
                r.cell(_eur(k['compensi'] + k['expenses']))

    # --- 6. Spese di trasferta -----------------------------------------------
    if data['expense_rows']:
        pdf.section('6. Spese di trasferta',
                    '%d giorni di trasferta, una voce per giornata.' % len(data['expense_rows']))
        with pdf.table(col_widths=(32, 60, 50, 32, 32, 32, 32),
                       text_align=('LEFT', 'LEFT', 'LEFT') + ('RIGHT',) * 4, **tabella) as t:
            r = t.row()
            for h in ('Data', 'Cliente', 'Commessa', 'Trasporto', 'Pranzo/Cena', 'Extra', 'Totale'):
                r.cell(h)
            for e in data['expense_rows']:
                r = t.row()
                r.cell(e['date'].strftime('%d/%m/%Y'))
                r.cell(_latin1(e['customer'].company_name))
                r.cell(_latin1(e['project'].code))
                r.cell(_eur(e['transport']))
                r.cell(_eur(e['meal']))
                r.cell(_eur(e['extra']))
                r.cell(_eur(e['total']))
            r = t.row(style=totale)
            r.cell('TOTALE')
            r.cell('')
            r.cell('')
            for chiave in ('transport', 'meal', 'extra', 'total'):
                r.cell(_eur(sum(e[chiave] for e in data['expense_rows'])))

    output = io.BytesIO(bytes(pdf.output()))
    output.seek(0)
    return send_file(output, as_attachment=True, mimetype='application/pdf',
                     download_name='riepilogo_annuale_%d.pdf' % year)


@reports_bp.route('/monthly', methods=['GET'])
@login_required
def monthly():
    year = request.args.get('year', datetime.now().year, type=int)
    month = request.args.get('month', datetime.now().month, type=int)

    data = _monthly_summary(year, month)
    summary = data['summary']
    expense_rows = data['expense_rows']
    total_general = data['total_general']
    total_expenses = data['total_expenses']
    total_with_expenses = data['total_with_expenses']

    total_net = total_with_expenses * 0.73

    # Simulatore Fiscale - Regime Forfettario
    tax = _tax_forfettario(total_with_expenses)

    tax_simulator = dict(tax, compensi=total_general, spese_trasferta=total_expenses)

    return render_template('reports/monthly.html',
                           title='Riepilogo Mensile',
                           summary=summary,
                           year=year,
                           month=month,
                           total_general=total_general,
                           total_net=total_net,
                           expense_rows=expense_rows,
                           total_expenses=total_expenses,
                           total_with_expenses=total_with_expenses,
                           tax_simulator=tax_simulator,
                           fiscal_year=FiscalPeriod.fiscal_year_of(year, month),
                           settings=Settings.get(),
                           today=date_cls.today().strftime('%Y-%m-%d'))

@reports_bp.route('/export_excel', methods=['GET'])
@login_required
def export_excel():
    year = request.args.get('year', datetime.now().year, type=int)
    month = request.args.get('month', datetime.now().month, type=int)

    timesheets = TimesheetEntry.query.filter(
        db.extract('year', TimesheetEntry.work_date) == year,
        db.extract('month', TimesheetEntry.work_date) == month
    ).all()

    # Spese di trasferta, gia' deduplicate per giornata
    expenses_by_date = {r['date']: r for r in _trasferta_expenses(timesheets)}

    data = []
    for t in timesheets:
        if t.is_ferie or not t.project:
            data.append({
                'Data': t.work_date.strftime('%Y-%m-%d'),
                'Cliente': '',
                'Progetto': '',
                'Commessa': '',
                'Giornate': float(t.days_worked),
                'Tariffa': 0,
                'Totale': 0,
                'Attività': '',
                'Luogo': 'Ferie',
                'Trasporto': 0,
                'Pranzo/Cena': 0,
                'Extra Diaria': 0,
                'Spese Trasferta': 0
            })
            continue
        # Le spese sono attribuite alla prima voce della giornata di trasferta
        exp = expenses_by_date.get(t.work_date)
        if exp is None or exp['project'].id != t.project_id:
            exp = None
        data.append({
            'Data': t.work_date.strftime('%Y-%m-%d'),
            'Cliente': t.project.customer.company_name,
            'Progetto': t.project.name,
            'Commessa': t.project.code,
            'Giornate': float(t.days_worked),
            'Tariffa': float(t.project.daily_rate),
            'Totale': float(t.days_worked) * float(t.project.daily_rate),
            'Attività': t.activity.name if t.activity else '',
            'Luogo': 'Smartworking' if t.is_smartworking else ('Trasferta' if t.is_trasferta else 'Sede'),
            'Trasporto': exp['transport'] if exp else 0,
            'Pranzo/Cena': exp['meal'] if exp else 0,
            'Extra Diaria': exp['extra'] if exp else 0,
            'Spese Trasferta': exp['total'] if exp else 0
        })
        if exp:
            expenses_by_date.pop(t.work_date, None)

    df = pd.DataFrame(data)
    
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Timesheet')
    output.seek(0)
    
    filename = f'timesheet_{year}_{month:02d}.xlsx'
    return send_file(output, as_attachment=True, download_name=filename, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

@reports_bp.route('/export_pdf', methods=['GET'])
@login_required
def export_pdf():
    year = request.args.get('year', datetime.now().year, type=int)
    month = request.args.get('month', datetime.now().month, type=int)

    data = _monthly_summary(year, month)
    timesheets = sorted(data['timesheets'], key=lambda t: t.work_date)
    summary = data['summary']
    expense_rows = data['expense_rows']
    total_general = data['total_general']
    total_expenses = data['total_expenses']
    total_with_expenses = data['total_with_expenses']

    total_net = total_with_expenses * 0.73

    # Invece di generare il PDF lato server (che richiede pycairo non compatibile con Vercel),
    # restituiamo un template HTML minimale con window.print()
    return render_template('reports/pdf_template.html',
                           timesheets=timesheets,
                           summary=summary,
                           year=year,
                           month=month,
                           total_general=total_general,
                           total_net=total_net,
                           expense_rows=expense_rows,
                           total_expenses=total_expenses,
                           total_with_expenses=total_with_expenses)

@reports_bp.route('/export_pdf_week', methods=['GET'])
@login_required
def export_pdf_week():
    year = request.args.get('year', datetime.now().year, type=int)
    month = request.args.get('month', datetime.now().month, type=int)

    timesheets = TimesheetEntry.query.filter(
        db.extract('year', TimesheetEntry.work_date) == year,
        db.extract('month', TimesheetEntry.work_date) == month
    ).order_by(TimesheetEntry.work_date).all()

    def flag_label(entry):
        if entry.is_ferie:
            return 'Ferie'
        if entry.is_smartworking:
            return 'Smartworking'
        if entry.is_trasferta:
            return 'Trasferta'
        return 'Sede'

    month_start = datetime(year, month, 1).date()
    month_end = datetime(year, month, calendar.monthrange(year, month)[1]).date()

    # Aggrega per settimana (ISO): una riga per settimana con le attività distinte.
    # Il periodo mostrato e' ritagliato ai confini del mese corrente.
    weeks = {}
    for t in timesheets:
        iso_year, iso_week, _ = t.work_date.isocalendar()
        key = (iso_year, iso_week)
        if key not in weeks:
            monday = t.work_date - timedelta(days=t.work_date.weekday())
            sunday = monday + timedelta(days=6)
            weeks[key] = {
                'week_num': iso_week,
                'start': max(monday, month_start),
                'end': min(sunday, month_end),
                'days': 0,
                'activities': [],  # mantiene l'ordine, distinte
                'flags': []        # dettaglio distinto sede/smartworking/trasferta/ferie
            }
        w = weeks[key]
        w['days'] += float(t.days_worked)
        if t.activity and t.activity.name:
            name = t.activity.name.strip()
            if name and name not in w['activities']:
                w['activities'].append(name)
        label = flag_label(t)
        if label not in w['flags']:
            w['flags'].append(label)

    weeks_list = []
    for key in sorted(weeks.keys()):
        w = weeks[key]
        w['activities_str'] = ', '.join(w['activities'])
        w['flags_str'] = ', '.join(w['flags'])
        weeks_list.append(w)

    total_weeks = len(weeks_list)

    # Riepilogo per progetto conteggiando le settimane lavorate
    # (una settimana conta se lavorata almeno un giorno; le ferie sono escluse)
    project_summary = {}
    for t in timesheets:
        if t.is_ferie or not t.project:
            continue
        pid = t.project_id
        iso_week_key = t.work_date.isocalendar()[:2]  # (iso_year, iso_week)
        if pid not in project_summary:
            project_summary[pid] = {
                'project': t.project,
                'customer': t.project.customer,
                'weeks': set(),
                'last_worked': t.work_date
            }
        project_summary[pid]['weeks'].add(iso_week_key)
        if t.work_date > project_summary[pid]['last_worked']:
            project_summary[pid]['last_worked'] = t.work_date

    project_list = []
    for item in project_summary.values():
        project_list.append({
            'project': item['project'],
            'customer': item['customer'],
            'weeks_worked': len(item['weeks'])
        })
    project_list.sort(key=lambda x: x['project'].name)

    # Giorni lavorati: giorni feriali (Lun-Ven) tenendo conto dell'inizio commessa,
    # dallo start della commessa (o inizio mese) fino all'ultimo giorno registrato,
    # meno le ferie che cadono nel periodo.
    ferie_all = [(t.work_date, float(t.days_worked)) for t in timesheets if t.is_ferie]
    if project_summary:
        eff_start = min(
            (max(month_start, it['project'].start_date) if it['project'].start_date else month_start)
            for it in project_summary.values()
        )
        eff_end = min(month_end, max(it['last_worked'] for it in project_summary.values()))
    else:
        # Nessuna commessa lavorata: fallback all'intero mese
        eff_start, eff_end = month_start, month_end
    working_days_in_month = _weekdays_between(eff_start, eff_end)
    ferie_days = sum(d for fd, d in ferie_all if eff_start <= fd <= eff_end and fd.weekday() < 5)
    giorni_lavorati = working_days_in_month - ferie_days

    # --- Genera un vero PDF lato server (fpdf2: Python puro, compatibile serverless) ---
    def _lat(s):
        # I font core supportano latin-1: sostituisce eventuali caratteri fuori set
        return str(s).encode('latin-1', 'replace').decode('latin-1')

    def _num(n):
        n = float(n)
        return str(int(n)) if n == int(n) else ('%.1f' % n)

    bold = FontFace(emphasis='BOLD')

    pdf = FPDF(orientation='P', unit='mm', format='A4')
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font('Helvetica', 'B', 16)
    pdf.cell(0, 10, _lat('Report Settimanale - %d/%d' % (month, year)), align='C', new_x='LMARGIN', new_y='NEXT')
    pdf.ln(3)

    # Riepilogo per Progetto
    pdf.set_font('Helvetica', 'B', 12)
    pdf.cell(0, 8, _lat('Riepilogo per Progetto'), new_x='LMARGIN', new_y='NEXT')
    pdf.set_font('Helvetica', '', 10)
    with pdf.table(col_widths=(35, 30, 35), text_align='LEFT') as table:
        h = table.row()
        for label in ('Cliente', 'Commessa', 'Progetto'):
            h.cell(_lat(label))
        if project_list:
            for it in project_list:
                r = table.row()
                r.cell(_lat(it['customer'].company_name))
                r.cell(_lat(it['project'].code))
                r.cell(_lat(it['project'].name))
        else:
            table.row().cell(_lat('Nessun dato presente per questo mese.'), colspan=3)
    pdf.ln(4)

    # Dettaglio Settimanale
    pdf.set_font('Helvetica', 'B', 12)
    pdf.cell(0, 8, _lat('Dettaglio Settimanale'), new_x='LMARGIN', new_y='NEXT')
    pdf.set_font('Helvetica', '', 10)
    with pdf.table(col_widths=(24, 40, 116), text_align='LEFT', markdown=True) as table:
        h = table.row()
        for label in ('Settimana', 'Periodo', 'Attività'):
            h.cell(_lat(label))
        if weeks_list:
            for w in weeks_list:
                r = table.row()
                r.cell(_lat('Settimana %s' % w['week_num']))
                r.cell(_lat('%s - %s' % (w['start'].strftime('%d/%m/%Y'), w['end'].strftime('%d/%m/%Y'))))
                text = w['activities_str']
                if w['flags_str']:
                    text = (text + '\n' if text else '') + '**' + w['flags_str'] + '**'
                r.cell(_lat(text))
        else:
            table.row().cell(_lat('Nessun dato presente per questo mese.'), colspan=3)
    pdf.ln(4)

    # Giorni Lavorati
    pdf.set_font('Helvetica', 'B', 12)
    pdf.cell(0, 8, _lat('Giorni Lavorati'), new_x='LMARGIN', new_y='NEXT')
    pdf.set_font('Helvetica', '', 10)
    with pdf.table(col_widths=(150, 40), first_row_as_headings=False, text_align=('LEFT', 'RIGHT')) as table:
        r = table.row()
        r.cell(_lat("Giorni lavorativi (Lun-Ven, dall'inizio commessa)"))
        r.cell(_num(working_days_in_month))
        r = table.row()
        r.cell(_lat('Giorni di ferie'))
        r.cell('- ' + _num(ferie_days))
        r = table.row(style=bold)
        r.cell(_lat('GIORNI LAVORATI'))
        r.cell(_num(giorni_lavorati))

    output = io.BytesIO(bytes(pdf.output()))
    output.seek(0)
    filename = 'report_settimanale_%d_%02d.pdf' % (year, month)
    return send_file(output, as_attachment=True, download_name=filename, mimetype='application/pdf')


def _invoice_lines(row, settings):
    """Righe di dettaglio della fattura per un cliente del riepilogo.

    Riga 1: la prestazione (giorni x tariffa). Riga 2: il rimborso delle spese
    di trasferta, se presenti. Riga 3: la rivalsa INPS, se configurata.
    """
    lines = []
    compensi = float(row['total'])
    if row.get('rate') is not None:
        quantita, prezzo = float(row['days']), float(row['rate'])
    else:
        # Tariffe diverse tra le commesse del cliente: si espone una riga a corpo
        quantita, prezzo = 1.0, compensi
    lines.append({
        'descrizione': settings.descrizione_riga or 'Prestazione di servizi',
        'quantita': quantita,
        'prezzo': prezzo,
        'importo': compensi,
    })

    spese = float(row.get('expenses') or 0)
    if spese > 0:
        lines.append({
            'descrizione': settings.descrizione_spese or 'Rimborso spese di trasferta',
            'quantita': 1.0,
            'prezzo': spese,
            'importo': spese,
        })

    rivalsa_pct = float(settings.rivalsa_inps_percent or 0)
    if rivalsa_pct > 0:
        rivalsa = (compensi + spese) * rivalsa_pct / 100.0
        lines.append({
            'descrizione': 'Rivalsa INPS ' + _eur(rivalsa_pct) + '%',
            'quantita': 1.0,
            'prezzo': rivalsa,
            'importo': rivalsa,
        })
    return lines


def _invoice_totals(lines, settings):
    """Imponibile, bollo e totale del documento."""
    imponibile = sum(l['importo'] for l in lines)
    bollo = 0.0
    if settings.bollo_enabled and imponibile > float(settings.bollo_soglia or 0):
        bollo = float(settings.bollo_importo or 0)
    totale = imponibile + (bollo if settings.bollo_a_carico_cliente else 0.0)
    return {
        'imponibile': imponibile,
        'imposta': 0.0,
        'bollo': bollo,
        'bollo_a_carico_cliente': bool(settings.bollo_a_carico_cliente),
        'totale': totale,
    }


def _pdf_section(pdf, titolo):
    pdf.set_font('Helvetica', 'B', 9)
    pdf.set_fill_color(226, 232, 243)
    pdf.cell(0, 5.2, _latin1(titolo), new_x='LMARGIN', new_y='NEXT', fill=True, border=1)
    pdf.set_font('Helvetica', '', 8)


def _pdf_fields(pdf, coppie):
    """Tabella etichetta/valore: il formato piu' comodo da ricopiare nel portale."""
    with pdf.table(col_widths=(62, 128), first_row_as_headings=False,
                   text_align=('LEFT', 'LEFT'), padding=(0.6, 1.5), line_height=4.2) as table:
        for etichetta, valore in coppie:
            r = table.row()
            r.cell(_latin1(etichetta))
            r.cell(_latin1(valore if valore not in (None, '') else '-'))


@reports_bp.route('/export_invoice_pdf', methods=['GET'])
@login_required
def export_invoice_pdf():
    """PDF con i campi da riportare nella procedura di fattura elettronica
    dell'Agenzia delle Entrate: una pagina per ogni cliente da fatturare."""
    year = request.args.get('year', datetime.now().year, type=int)
    month = request.args.get('month', datetime.now().month, type=int)

    settings = Settings.get()

    # Data documento: oggi salvo diversa indicazione da querystring
    data_arg = request.args.get('date')
    try:
        data_documento = datetime.strptime(data_arg, '%Y-%m-%d').date() if data_arg else date_cls.today()
    except ValueError:
        data_documento = date_cls.today()
    scadenza = data_documento + timedelta(days=int(settings.giorni_scadenza or 0))

    data = _monthly_summary(year, month)
    summary = data['summary']
    if not summary:
        flash('Nessun dato da fatturare per %02d/%d.' % (month, year), 'warning')
        return redirect(url_for('reports.monthly', year=year, month=month))

    numero_base = request.args.get('number', settings.invoice_next_number or 1, type=int)

    bold = FontFace(emphasis='BOLD')
    pdf = FPDF(orientation='P', unit='mm', format='A4')
    pdf.set_auto_page_break(auto=True, margin=10)

    for indice, row in enumerate(summary):
        cliente = row['customer']
        lines = _invoice_lines(row, settings)
        totals = _invoice_totals(lines, settings)
        numero = (settings.invoice_prefix or '') + str(numero_base + indice)

        pdf.add_page()
        pdf.set_font('Helvetica', 'B', 12)
        pdf.cell(0, 6, _latin1('Dati per Fattura Elettronica - Agenzia delle Entrate'),
                 align='C', new_x='LMARGIN', new_y='NEXT')
        pdf.set_font('Helvetica', '', 8)
        pdf.cell(0, 4.5, _latin1('Competenza %02d/%d - %s' % (month, year, cliente.company_name)),
                 align='C', new_x='LMARGIN', new_y='NEXT')
        pdf.ln(2)

        _pdf_section(pdf, '1. DATI DEL CEDENTE / PRESTATORE')
        _pdf_fields(pdf, [
            ('Denominazione', settings.intestazione),
            ('Partita IVA', ((settings.nazione or 'IT') + ' ' + (settings.partita_iva or '')).strip()),
            ('Codice Fiscale', settings.codice_fiscale),
            ('Regime Fiscale', settings.regime_fiscale),
            ('Indirizzo', settings.indirizzo_completo),
            ('Nazione', settings.nazione),
            ('Telefono / Email', ' - '.join(p for p in (settings.telefono, settings.email) if p)),
            ('Iscrizione REA', ' - '.join(p for p in (settings.rea_ufficio, settings.rea_numero) if p)),
        ])
        pdf.ln(1)

        _pdf_section(pdf, '2. DATI DEL CESSIONARIO / COMMITTENTE')
        indirizzo_cliente = ', '.join(p for p in (
            cliente.address,
            ' '.join(x for x in (cliente.zip_code, cliente.city) if x)) if p)
        _pdf_fields(pdf, [
            ('Denominazione', cliente.company_name),
            ('Partita IVA', cliente.vat_number),
            ('Codice Fiscale', cliente.tax_code),
            ('Indirizzo', indirizzo_cliente),
            ('Codice Destinatario SDI', cliente.sdi_code or '0000000'),
            ('PEC', cliente.pec),
        ])
        pdf.ln(1)

        _pdf_section(pdf, '3. DATI GENERALI DEL DOCUMENTO')
        _pdf_fields(pdf, [
            ('Tipo Documento', settings.tipo_documento),
            ('Divisa', 'EUR'),
            ('Data Documento', data_documento.strftime('%d/%m/%Y')),
            ('Numero Documento', numero),
            ('Causale', 'Competenza %02d/%d - Commessa %s' % (month, year, row['code'])),
        ])
        pdf.ln(1)

        _pdf_section(pdf, '4. RIGHE DI DETTAGLIO')
        with pdf.table(col_widths=(86, 20, 28, 24, 32),
                       text_align=('LEFT', 'RIGHT', 'RIGHT', 'CENTER', 'RIGHT'),
                       padding=(0.6, 1.5), line_height=4.2) as table:
            h = table.row()
            for etichetta in ('Descrizione', 'Quantita', 'Prezzo Unit.', 'Natura', 'Importo'):
                h.cell(_latin1(etichetta))
            for l in lines:
                r = table.row()
                r.cell(_latin1(l['descrizione']))
                r.cell(_eur(l['quantita']))
                r.cell(_eur(l['prezzo']))
                r.cell(_latin1(settings.natura_iva))
                r.cell(_eur(l['importo']))
        pdf.ln(1)

        _pdf_section(pdf, '5. DATI RIEPILOGO - operazione senza applicazione IVA')
        _pdf_fields(pdf, [
            ('Aliquota IVA', '0,00%'),
            ('Natura', settings.natura_iva),
            ('Imponibile / Importo', _eur(totals['imponibile'])),
            ('Imposta', _eur(totals['imposta'])),
            ('Riferimento Normativo', settings.riferimento_normativo or ''),
        ])
        pdf.ln(1)

        _pdf_section(pdf, '6. BOLLO')
        if totals['bollo'] > 0:
            _pdf_fields(pdf, [
                ('Bollo Virtuale', 'SI'),
                ('Importo Bollo', _eur(totals['bollo'])),
                ('Addebitato al cliente', 'SI' if totals['bollo_a_carico_cliente'] else 'NO'),
            ])
        else:
            _pdf_fields(pdf, [
                ('Bollo Virtuale', 'NO'),
                ('Motivo', 'Imponibile non superiore a ' + _eur(settings.bollo_soglia) + ' euro'),
            ])
        pdf.ln(1)

        _pdf_section(pdf, '7. DATI DI PAGAMENTO')
        _pdf_fields(pdf, [
            ('Condizioni di Pagamento', settings.condizioni_pagamento),
            ('Modalita di Pagamento', settings.modalita_pagamento),
            ('Data Scadenza', scadenza.strftime('%d/%m/%Y')),
            ('Importo Pagamento', _eur(totals['totale'])),
            ('IBAN', settings.iban),
            ('Istituto', settings.banca),
        ])
        pdf.ln(2)

        with pdf.table(col_widths=(138, 52), first_row_as_headings=False,
                       text_align=('RIGHT', 'RIGHT'), padding=(1, 1.5), line_height=5) as table:
            r = table.row(style=bold)
            r.cell(_latin1('TOTALE DOCUMENTO'))
            r.cell(_eur(totals['totale']))

        pdf.ln(1)
        pdf.set_font('Helvetica', 'I', 7)
        pdf.multi_cell(0, 3.2, _latin1(
            'Documento di supporto alla compilazione: riporta i valori nei campi corrispondenti del '
            'portale Fatture e Corrispettivi. Verifica con il tuo commercialista la natura IVA, il '
            'riferimento normativo e il trattamento di bollo e rimborsi spese.'))

    output = io.BytesIO(bytes(pdf.output()))
    output.seek(0)
    filename = 'dati_fattura_%d_%02d.pdf' % (year, month)
    return send_file(output, as_attachment=True, download_name=filename,
                     mimetype='application/pdf')
