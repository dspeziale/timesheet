from datetime import datetime, date

from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required

from app import db
from app.models.fuel import FuelRefill
from app.forms.fuel_forms import FuelRefillForm

fuel_bp = Blueprint('fuel', __name__, url_prefix='/rifornimenti')

MESI_BREVI = ('Gen', 'Feb', 'Mar', 'Apr', 'Mag', 'Giu',
              'Lug', 'Ago', 'Set', 'Ott', 'Nov', 'Dic')


def _analyze(refills):
    """Arricchisce ogni rifornimento (ordinati per data e km) con i dati
    calcolati rispetto al precedente.

    - km_since: km percorsi dal rifornimento precedente;
    - cost_per_km: importo / km percorsi, cioe' quanto e' costato rimettere il
      carburante consumato in quel tratto;
    - km_per_liter: consumo da pieno a pieno. Si sommano i litri messi dopo
      l'ultimo pieno e, al pieno successivo, si dividono i km percorsi per quei
      litri. Serve il prezzo al litro su tutti i rifornimenti del tratto.
    """
    righe = []
    prev = None
    last_full = None          # ultimo pieno: punto di partenza del consumo
    liters_acc = 0.0
    liters_ok = True
    for r in refills:
        info = {'refill': r, 'liters': r.liters, 'km_since': None,
                'cost_per_km': None, 'km_per_liter': None}
        if prev is not None:
            km = r.odometer_km - prev.odometer_km
            if km > 0:
                info['km_since'] = km
                info['cost_per_km'] = float(r.amount) / km

        if last_full is not None:
            if r.liters is None:
                liters_ok = False
            else:
                liters_acc += r.liters
            if r.full_tank:
                km = r.odometer_km - last_full.odometer_km
                if liters_ok and liters_acc > 0 and km > 0:
                    info['km_per_liter'] = km / liters_acc
        if r.full_tank:
            last_full, liters_acc, liters_ok = r, 0.0, True
        righe.append(info)
        prev = r
    return righe


def _stats(righe):
    """Totali di un insieme di rifornimenti gia' analizzati."""
    spesa = sum(float(i['refill'].amount) for i in righe)
    km = sum(i['km_since'] or 0 for i in righe)
    # costo al km: solo sui rifornimenti di cui si conoscono i km del tratto
    spesa_tratti = sum(float(i['refill'].amount) for i in righe if i['km_since'])
    con_litri = [i for i in righe if i['liters']]
    litri = sum(i['liters'] for i in con_litri)
    consumi = [i['km_per_liter'] for i in righe if i['km_per_liter']]
    return {
        'count': len(righe),
        'spesa': spesa,
        'km': km,
        'cost_per_km': spesa_tratti / km if km else None,
        'liters': litri,
        # prezzo medio ponderato sui litri
        'avg_price': (sum(float(i['refill'].amount) for i in con_litri) / litri
                      if litri else None),
        'km_per_liter': sum(consumi) / len(consumi) if consumi else None,
        'avg_amount': spesa / len(righe) if righe else None,
    }


def _check_odometer(form, exclude_id=None):
    """I km devono crescere con la data: un valore fuori ordine falserebbe km
    percorsi e consumi. Restituisce True se il valore e' coerente."""
    q = FuelRefill.query
    if exclude_id is not None:
        q = q.filter(FuelRefill.id != exclude_id)
    prima = (q.filter(FuelRefill.date <= form.date.data)
             .order_by(FuelRefill.date.desc(), FuelRefill.odometer_km.desc()).first())
    dopo = (q.filter(FuelRefill.date > form.date.data)
            .order_by(FuelRefill.date, FuelRefill.odometer_km).first())
    km = form.odometer_km.data
    if prima and km < prima.odometer_km:
        form.odometer_km.errors.append(
            'Il %s il contachilometri segnava gia\' %s km.'
            % (prima.date.strftime('%d/%m/%Y'), '{:,}'.format(prima.odometer_km).replace(',', '.')))
        return False
    if dopo and km > dopo.odometer_km:
        form.odometer_km.errors.append(
            'Il %s il contachilometri segnava %s km: questo valore e\' piu\' alto.'
            % (dopo.date.strftime('%d/%m/%Y'), '{:,}'.format(dopo.odometer_km).replace(',', '.')))
        return False
    return True


@fuel_bp.route('/')
@login_required
def index():
    tutti = FuelRefill.query.order_by(FuelRefill.date, FuelRefill.odometer_km).all()
    righe = _analyze(tutti)

    anni = sorted({r.date.year for r in tutti} | {datetime.now().year}, reverse=True)
    year = request.args.get('year', anni[0], type=int)

    anno = [i for i in righe if i['refill'].date.year == year]
    precedente = [i for i in righe if i['refill'].date.year == year - 1]

    mesi = []
    for m in range(1, 13):
        del_mese = [i for i in anno if i['refill'].date.month == m]
        s = _stats(del_mese)
        s['label'] = MESI_BREVI[m - 1]
        mesi.append(s)

    return render_template('fuel/index.html', title='Rifornimenti',
                           year=year, anni=anni,
                           righe=list(reversed(anno)),
                           stats=_stats(anno),
                           prev_stats=_stats(precedente),
                           stats_all=_stats(righe),
                           mesi=mesi,
                           ultimo=tutti[-1] if tutti else None)


@fuel_bp.route('/add', methods=['GET', 'POST'])
@login_required
def add():
    form = FuelRefillForm()
    ultimo = FuelRefill.query.order_by(FuelRefill.date.desc(),
                                       FuelRefill.odometer_km.desc()).first()
    if request.method == 'GET':
        form.date.data = date.today()
        if ultimo and ultimo.price_per_liter:
            form.price_per_liter.data = ultimo.price_per_liter
    if form.validate_on_submit() and _check_odometer(form):
        db.session.add(FuelRefill(
            date=form.date.data,
            odometer_km=form.odometer_km.data,
            amount=form.amount.data,
            price_per_liter=form.price_per_liter.data,
            full_tank=form.full_tank.data,
            notes=form.notes.data,
        ))
        db.session.commit()
        flash('Rifornimento registrato.', 'success')
        return redirect(url_for('fuel.index', year=form.date.data.year))
    return render_template('fuel/form.html', title='Nuovo rifornimento', form=form,
                           ultimo=ultimo)


@fuel_bp.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
def edit(id):
    refill = FuelRefill.query.get_or_404(id)
    form = FuelRefillForm(obj=refill)
    if form.validate_on_submit() and _check_odometer(form, exclude_id=refill.id):
        form.populate_obj(refill)
        db.session.commit()
        flash('Rifornimento aggiornato.', 'success')
        return redirect(url_for('fuel.index', year=refill.date.year))
    return render_template('fuel/form.html', title='Modifica rifornimento', form=form,
                           refill=refill)


@fuel_bp.route('/delete/<int:id>', methods=['POST'])
@login_required
def delete(id):
    refill = FuelRefill.query.get_or_404(id)
    year = refill.date.year
    db.session.delete(refill)
    db.session.commit()
    flash('Rifornimento eliminato.', 'success')
    return redirect(url_for('fuel.index', year=year))
