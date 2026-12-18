"""PDF del riepilogo annuale in stile report editoriale.

A4 orizzontale, nei colori del logo DS Consulting: copertina con il logo in
evidenza su fondo bianco e i numeri chiave su fondo blu, pagine con il logo
nell'intestazione, titoli in grassetto e riquadri azzurrini per i dati,
pagina finale con il logo.
Carattere Open Sans (licenza OFL, in app/static/fonts), che stampa anche "€".
"""
import os
from datetime import date

from fpdf import FPDF
from fpdf.fonts import FontFace

from app.utils.versamenti import versamenti_presunti

STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static')
FONT_DIR = os.path.join(STATIC_DIR, 'fonts')
LOGO = os.path.join(STATIC_DIR, 'img', 'logo_dsc.png')
LOGO_RAPPORTO = 1252 / 210  # larghezza / altezza dell'immagine

MESI = ('Gen', 'Feb', 'Mar', 'Apr', 'Mag', 'Giu', 'Lug', 'Ago', 'Set', 'Ott', 'Nov', 'Dic')
MESI_LUNGHI = ('Gennaio', 'Febbraio', 'Marzo', 'Aprile', 'Maggio', 'Giugno', 'Luglio',
               'Agosto', 'Settembre', 'Ottobre', 'Novembre', 'Dicembre')

# Palette
INK = (33, 37, 41)
MUTED = (108, 117, 125)
RULE = (206, 212, 218)
BRAND = (3, 72, 141)  # blu del logo
TEAL = BRAND  # colore d'accento: titoletti, barre, evidenze
GREEN = (62, 140, 50)
PANEL = (230, 238, 248)
DARK = (12, 16, 20)
BLUE = BRAND  # fondo della copertina
SKY = (175, 205, 240)
WHITE = (255, 255, 255)
AMBER_BG = (255, 243, 205)
GREEN_BG = (220, 237, 214)
RED = (176, 42, 55)

W, H = 297, 210
M = 15  # margine


def eur(v, simbolo=True):
    s = '{:,.2f}'.format(float(v or 0)).replace(',', 'X').replace('.', ',').replace('X', '.')
    return ('€ ' + s) if simbolo else s


def eur0(v):
    return '€ ' + '{:,.0f}'.format(float(v or 0)).replace(',', '.')


def pct(v, dec=1):
    return ('%.*f' % (dec, v)).replace('.', ',') + '%'


def num(v):
    v = round(float(v or 0), 1)
    return ('%g' % v).replace('.', ',')


def variazione(cur, prev):
    if not prev:
        return None
    return (cur - prev) / prev * 100


class ReportPDF(FPDF):
    def __init__(self, titolo, sottotitolo):
        super().__init__(orientation='L', unit='mm', format='A4')
        self.titolo = titolo
        self.sottotitolo = sottotitolo
        self.cover = False
        self.retro = False
        self.set_margins(M, 22, M)
        self.set_auto_page_break(auto=True, margin=16)
        self.add_font('OS', '', os.path.join(FONT_DIR, 'OpenSans-Regular.ttf'))
        self.add_font('OS', 'B', os.path.join(FONT_DIR, 'OpenSans-Bold.ttf'))
        self.add_font('OSL', '', os.path.join(FONT_DIR, 'OpenSans-Light.ttf'))
        self.add_font('OSS', '', os.path.join(FONT_DIR, 'OpenSans-SemiBold.ttf'))
        self.set_text_color(*INK)

    # --- intestazione e piede ------------------------------------------------
    def header(self):
        if self.cover or self.page_no() == 1:
            return
        if os.path.exists(LOGO):
            self.image(LOGO, x=M, y=7, h=8)
        self.set_draw_color(*BRAND)
        self.set_line_width(0.5)
        self.line(M, 17.5, W - M, 17.5)
        self.set_xy(M, 8)
        self.set_font('OS', 'B', 7)
        self.set_text_color(*INK)
        self.cell(W - 2 * M, 3.5, self.titolo, align='R', new_x='LMARGIN', new_y='NEXT')
        self.set_font('OS', '', 6.5)
        self.set_text_color(*MUTED)
        self.cell(W - 2 * M, 3.2, self.sottotitolo, align='R')
        self.set_text_color(*INK)
        self.set_y(22)

    def footer(self):
        if self.page_no() == 1 or self.cover or self.retro:
            return
        self.set_xy(M, H - 10)
        self.set_font('OS', 'B', 7)
        self.set_text_color(*INK)
        self.cell(W - 2 * M, 4, str(self.page_no()), align='R')

    # --- elementi tipografici ----------------------------------------------
    def page_title(self, testo):
        self.set_font('OS', 'B', 24)
        self.set_text_color(*INK)
        self.set_x(M)
        self.multi_cell(W - 2 * M, 11, testo, new_x='LMARGIN', new_y='NEXT')
        self.ln(3)

    def kicker(self, testo, x=None, w=None):
        """Sottotitolo colorato, come le intestazioni di paragrafo del riferimento."""
        self.set_font('OS', 'B', 10)
        self.set_text_color(*TEAL)
        self.set_x(x if x is not None else M)
        self.multi_cell(w or (W - 2 * M), 5, testo, new_x='LMARGIN', new_y='NEXT')
        self.set_text_color(*INK)
        self.ln(1)

    def body(self, testo, x=None, w=None, size=8.5):
        self.set_font('OS', '', size)
        self.set_text_color(*INK)
        self.set_x(x if x is not None else M)
        self.multi_cell(w or (W - 2 * M), size * 0.55, testo, new_x='LMARGIN', new_y='NEXT')
        self.ln(1.5)

    def note(self, testo, x=None, w=None):
        self.set_font('OS', '', 6.8)
        self.set_text_color(*MUTED)
        self.set_x(x if x is not None else M)
        self.multi_cell(w or (W - 2 * M), 3.4, testo, new_x='LMARGIN', new_y='NEXT')
        self.set_text_color(*INK)

    def panel(self, x, y, w, h, colore=PANEL):
        self.set_fill_color(*colore)
        self.rect(x, y, w, h, style='F')

    def ensure_space(self, mm):
        if self.get_y() + mm > H - 16:
            self.add_page()

    def table(self, intestazioni, righe, larghezze, allineamenti, stili=None, size=7.2,
              x=None, totale=None):
        """Tabella con sole righe orizzontali e intestazione in grassetto.

        stili: per riga, None oppure un colore di sfondo; totale: ultima riga
        in grassetto su fondo azzurrino.
        """
        self.set_font('OS', '', size)
        self.set_draw_color(*RULE)
        self.set_line_width(0.2)
        margine = self.l_margin
        if x is not None:
            # La tabella si allinea al margine sinistro: lo si sposta per la
            # colonna di destra e lo si ripristina subito dopo.
            self.set_left_margin(x)
            self.set_x(x)
        head = FontFace(emphasis='BOLD', color=INK, fill_color=WHITE)
        self.set_fill_color(*WHITE)
        try:
            self._table(intestazioni, righe, larghezze, allineamenti, stili, size, totale, head)
        finally:
            self.set_left_margin(margine)
        self.ln(2)

    def _table(self, intestazioni, righe, larghezze, allineamenti, stili, size, totale, head):
        with super().table(col_widths=larghezze, width=sum(larghezze), align='LEFT',
                           text_align=allineamenti, borders_layout='HORIZONTAL_LINES',
                           headings_style=head, line_height=size * 0.62, padding=(1.2, 1.4),
                           first_row_as_headings=True) as t:
            r = t.row()
            for h in intestazioni:
                r.cell(h)
            for i, riga in enumerate(righe):
                colore = (stili or [None] * len(righe))[i]
                stile = (FontFace(fill_color=colore, emphasis='BOLD') if colore
                         else FontFace(fill_color=WHITE))
                r = t.row(style=stile)
                for v in riga:
                    r.cell(v)
            if totale:
                r = t.row(style=FontFace(emphasis='BOLD', fill_color=PANEL))
                for v in totale:
                    r.cell(v)


# ---------------------------------------------------------------------------
def build_annual_pdf(year, data, previous, fiscale, settings, tax_fn, oggi=None):
    """Restituisce i byte del PDF. tax_fn e' _tax_forfettario dei report."""
    oggi = oggi or date.today()
    tax = tax_fn(data['total'])
    prev_tax = tax_fn(previous['total'])
    ft = fiscale['total']

    nome = settings.intestazione or 'Riepilogo'
    sotto = nome + (' - P.IVA ' + settings.partita_iva if settings.partita_iva else '')
    pdf = ReportPDF('Riepilogo annuale %d' % year,
                    '%s · generato il %s' % (sotto, oggi.strftime('%d/%m/%Y')))

    _cover(pdf, year, data, tax, ft, nome, oggi)
    if not data['rows']:
        pdf.add_page()
        pdf.page_title('Nessun dato per il %d' % year)
        pdf.body('Non risultano giornate fatturabili registrate in questo anno.')
        return bytes(pdf.output())

    _sintesi(pdf, year, data, previous, tax, prev_tax, ft)
    _mese_per_mese(pdf, year, data)
    _fiscale(pdf, year, data, tax, fiscale, tax_fn, versamenti_presunti(year, ft, prev_tax))
    _clienti(pdf, year, data, previous, tax_fn)
    _contratti_spese(pdf, year, data)
    _retro(pdf, nome, settings.partita_iva)
    return bytes(pdf.output())


def _cover(pdf, year, data, tax, ft, nome, oggi):
    pdf.cover = True
    pdf.add_page()
    pdf.set_auto_page_break(False)

    # Meta' sinistra bianca con il logo in grande, meta' destra blu con i numeri
    split = 142
    pdf.set_fill_color(*BLUE)
    pdf.rect(split, 0, W - split, H, style='F')
    pdf.set_fill_color(*BRAND)
    pdf.rect(0, 0, split, 4, style='F')

    lw = split - 2 * (M + 3)
    if os.path.exists(LOGO):
        pdf.image(LOGO, x=M + 3, y=34, w=lw)
    y = 34 + lw / LOGO_RAPPORTO + 14
    pdf.set_draw_color(*BRAND)
    pdf.set_line_width(1.2)
    pdf.line(M + 3, y, M + 3 + 30, y)

    pdf.set_text_color(*BRAND)
    pdf.set_xy(M + 3, y + 30)
    pdf.set_font('OS', 'B', 26)
    pdf.cell(lw, 12, 'Riepilogo annuale %d' % year, new_x='LMARGIN', new_y='NEXT')
    pdf.set_x(M + 3)
    pdf.set_font('OSL', '', 15)
    pdf.set_text_color(*INK)
    pdf.multi_cell(lw, 7.5, 'Fatturato, regime forfettario\ne quanto tenere da parte',
                   new_x='LMARGIN', new_y='NEXT')
    pdf.set_xy(M + 3, 180)
    pdf.set_font('OS', 'B', 8)
    pdf.set_text_color(*INK)
    pdf.cell(lw, 4, nome, new_x='LMARGIN', new_y='NEXT')
    pdf.set_x(M + 3)
    pdf.set_font('OS', '', 7.5)
    pdf.set_text_color(*MUTED)
    pdf.cell(lw, 4, '%s %d' % (MESI_LUNGHI[oggi.month - 1], oggi.year))

    # Anello con i numeri chiave, nel blu del logo
    cx, cy, r = split + (W - split) / 2, H / 2, 58
    with pdf.local_context(fill_opacity=0.10):
        pdf.set_fill_color(*WHITE)
        pdf.circle(x=cx, y=cy, radius=r, style='F')
    for raggio, spessore, colore, opacita in (
            (r + 7, 0.4, WHITE, 0.30), (r + 3, 1.0, SKY, 0.55), (r, 2.2, WHITE, 0.9),
            (r - 3, 0.5, SKY, 0.6), (r - 9, 0.3, WHITE, 0.3)):
        with pdf.local_context(stroke_opacity=opacita):
            pdf.set_draw_color(*colore)
            pdf.set_line_width(spessore)
            pdf.circle(x=cx, y=cy, radius=raggio, style='D')

    def riga(y, testo, font, size, h, colore, stile=''):
        pdf.set_xy(cx - r, y)
        pdf.set_font(font, stile, size)
        pdf.set_text_color(*colore)
        pdf.cell(2 * r, h, testo, align='C')

    riga(cy - 28, 'Fatturato %d' % year, 'OSL', 10, 5, WHITE)
    riga(cy - 22, eur0(data['total']), 'OS', 28, 14, WHITE, 'B')
    riga(cy - 2, 'Da tenere da parte · anno fiscale %d' % year, 'OSL', 9, 5, SKY)
    riga(cy + 4, eur0(ft['totale_da_pagare']), 'OSS', 16, 8, WHITE)
    riga(cy + 18, '%s / %d giornate · netto stimato %s'
         % (num(data['days']), data['theoretical_days'], eur0(tax['netto_in_tasca'])),
         'OSL', 8.5, 5, SKY)

    pdf.set_text_color(*INK)
    pdf.set_auto_page_break(True, margin=16)
    pdf.cover = False


def _retro(pdf, nome, piva):
    """Pagina finale con il logo al centro e i dati di chi emette il report."""
    pdf.cover = True
    pdf.retro = True  # niente numero di pagina: il piede si disegna alla chiusura
    pdf.add_page()
    pdf.set_auto_page_break(False)
    lw = 170
    if os.path.exists(LOGO):
        pdf.image(LOGO, x=(W - lw) / 2, y=H / 2 - lw / LOGO_RAPPORTO / 2 - 10, w=lw)
    pdf.set_fill_color(*BLUE)
    pdf.rect(0, H - 34, W, 34, style='F')
    pdf.set_xy(0, H - 24)
    pdf.set_font('OS', 'B', 10)
    pdf.set_text_color(*WHITE)
    pdf.cell(W, 6, nome, align='C')
    if piva:
        pdf.set_xy(0, H - 18)
        pdf.set_font('OS', '', 8)
        pdf.set_text_color(*SKY)
        pdf.cell(W, 5, 'P.IVA ' + piva, align='C')
    pdf.set_text_color(*INK)
    pdf.cover = False


def _sintesi(pdf, year, data, previous, tax, prev_tax, ft):
    pdf.add_page()
    pdf.page_title('Il %d in sintesi' % year)

    mesi_fatturati = sum(1 for v in data['month_totals'] if v)
    clienti = len(data['rows'])
    avg = data['compensi'] / data['days'] if data['days'] else 0
    prev_avg = previous['compensi'] / previous['days'] if previous['days'] else 0
    var = variazione(data['total'], previous['total'])
    migliore = max(range(12), key=lambda i: data['month_totals'][i])

    testo = ('Nel %d il fatturato è stato di %s, per %s giornate fatturate su %d mesi e %d '
             'client%s, con una tariffa media effettiva di %s al giorno.'
             % (year, eur(data['total']), num(data['days']), mesi_fatturati, clienti,
                'e' if clienti == 1 else 'i', eur(avg)))
    if data['theoretical_days']:
        testo += (' Le giornate lavorative teoriche dal %s al %s, festività escluse, erano %d: '
                  'ne sono state fatturate il %s.'
                  % (data['theoretical_start'].strftime('%d/%m'), data['theoretical_end'].strftime('%d/%m'),
                     data['theoretical_days'], pct(data['days_coverage'])))
    if var is not None:
        testo += (' Rispetto al %d il fatturato è %s del %s.'
                  % (year - 1, 'cresciuto' if var >= 0 else 'diminuito', pct(abs(var))))
    testo += (' Il mese migliore è stato %s, con %s.'
              % (MESI_LUNGHI[migliore].lower(), eur(data['month_totals'][migliore])))

    col = 100
    y0 = pdf.get_y()
    pdf.kicker("L'anno in breve", w=col)
    pdf.body(testo, w=col)
    pdf.kicker('Quanto resta e quanto accantonare', w=col)
    pdf.body('Con le aliquote del regime forfettario, contributi INPS e imposta sostitutiva valgono '
             '%s (%s del fatturato): il netto stimato è %s. Per l\'anno fiscale %d, che comprende i '
             'mesi dichiarati in quell\'anno, conviene tenere da parte %s.'
             % (eur(tax['totale_da_pagare']),
                pct(tax['totale_da_pagare'] / tax['fatturato_lordo'] * 100) if tax['fatturato_lordo'] else '0%',
                eur(tax['netto_in_tasca']), year, eur(ft['totale_da_pagare'])), w=col)
    y_testo = pdf.get_y()

    # Riquadro con sei indicatori
    x0, w0 = M + col + 12, W - 2 * M - col - 12
    tiles = (
        ('Fatturato', eur0(data['total']), variazione(data['total'], previous['total'])),
        ('Giornate fatturate / teoriche', '%s / %d' % (num(data['days']), data['theoretical_days']),
         variazione(data['days'], previous['days'])),
        ('Tariffa media', eur(avg), variazione(avg, prev_avg)),
        ('Spese di trasferta', eur0(data['expenses']), variazione(data['expenses'], previous['expenses'])),
        ('Da tenere da parte', eur0(tax['totale_da_pagare']),
         variazione(tax['totale_da_pagare'], prev_tax['totale_da_pagare'])),
        ('Netto stimato', eur0(tax['netto_in_tasca']),
         variazione(tax['netto_in_tasca'], prev_tax['netto_in_tasca'])),
    )
    th, gap = 30, 4
    tw = (w0 - 2 * gap - 12) / 3
    pdf.panel(x0, y0, w0, 2 * th + gap + 12)
    for i, (label, valore, v) in enumerate(tiles):
        x = x0 + 6 + (i % 3) * (tw + gap)
        y = y0 + 6 + (i // 3) * (th + gap)
        pdf.set_fill_color(*WHITE)
        pdf.rect(x, y, tw, th, style='F')
        pdf.set_xy(x + 4, y + 4)
        pdf.set_font('OS', '', 7.5)
        pdf.set_text_color(*MUTED)
        pdf.cell(tw - 8, 4, label, new_x='LEFT', new_y='NEXT')
        pdf.set_font('OSL', '', 17)
        pdf.set_text_color(*INK)
        pdf.cell(tw - 8, 10, valore, new_x='LEFT', new_y='NEXT')
        pdf.set_font('OS', '', 7)
        if v is None:
            pdf.set_text_color(*MUTED)
            pdf.cell(tw - 8, 4, 'nessun dato per il %d' % (year - 1))
        else:
            meglio_basso = label in ('Da tenere da parte',)
            buono = (v <= 0) if meglio_basso else (v >= 0)
            pdf.set_text_color(*(GREEN if buono else RED))
            pdf.cell(tw - 8, 4, '%s%s vs %d' % ('+' if v >= 0 else '−', pct(abs(v)), year - 1))
    pdf.set_text_color(*INK)

    pdf.set_y(max(y_testo, y0 + 2 * th + gap + 12) + 6)
    pdf.ensure_space(50)
    pdf.kicker('Confronto con il %d' % (year - 1))
    righe = []
    for etichetta, cur, prev, f in (
            ('Fatturato lordo (compensi + spese)', data['total'], previous['total'], eur),
            ('Compensi', data['compensi'], previous['compensi'], eur),
            ('Spese di trasferta', data['expenses'], previous['expenses'], eur),
            ('Giornate fatturate', data['days'], previous['days'], num),
            ('Giornate teoriche (feriali meno festività)', data['theoretical_days'],
             previous['theoretical_days'], num),
            ('Giornate fatturate su teoriche', data['days_coverage'], previous['days_coverage'], pct),
            ('Tariffa media effettiva', avg, prev_avg, eur),
            ('Netto stimato', tax['netto_in_tasca'], prev_tax['netto_in_tasca'], eur)):
        v = variazione(cur, prev)
        righe.append([etichetta, f(cur), f(prev) if prev else '–',
                      ('%+.1f%%' % v).replace('.', ',') if v is not None else '–'])
    pdf.table(['Indicatore', str(year), str(year - 1), 'Variazione'], righe,
              (95, 40, 40, 30), ('LEFT', 'RIGHT', 'RIGHT', 'RIGHT'), size=7.8)


def _mese_per_mese(pdf, year, data):
    pdf.add_page()
    pdf.page_title('Fatturato mese per mese')

    # Grafico a barre nel riquadro azzurrino
    x0, y0, w0, h0 = M, pdf.get_y(), W - 2 * M, 62
    pdf.panel(x0, y0, w0, h0)
    pdf.set_xy(x0 + 6, y0 + 4)
    pdf.set_font('OS', 'B', 8)
    pdf.cell(0, 4, 'Fatturato per mese, %d (compensi + spese)' % year)
    massimo = max(data['month_totals']) or 1
    area_y, area_h = y0 + 14, h0 - 24
    slot = (w0 - 12) / 12
    bw = slot * 0.55
    pdf.set_draw_color(*RULE)
    pdf.set_line_width(0.2)
    pdf.line(x0 + 6, area_y + area_h, x0 + w0 - 6, area_y + area_h)
    for i, v in enumerate(data['month_totals']):
        cx = x0 + 6 + slot * i + slot / 2
        if v:
            bh = area_h * v / massimo
            pdf.set_fill_color(*TEAL)
            pdf.rect(cx - bw / 2, area_y + area_h - bh, bw, bh, style='F')
            pdf.set_font('OS', '', 6.3)
            pdf.set_text_color(*INK)
            pdf.set_xy(cx - slot / 2, area_y + area_h - bh - 4.2)
            pdf.cell(slot, 4, eur0(v).replace('€ ', ''), align='C')
        pdf.set_font('OS', '', 7)
        pdf.set_text_color(*MUTED)
        pdf.set_xy(cx - slot / 2, area_y + area_h + 1.5)
        pdf.cell(slot, 4, MESI[i], align='C')
    pdf.set_text_color(*INK)
    pdf.set_y(y0 + h0 + 6)

    pdf.kicker('Per cliente, con contributi, imposta e netto di ogni mese')
    larghezze = (37,) + (15.3,) * 12 + (13, 21, 12)
    allin = ('LEFT',) + ('RIGHT',) * 15
    righe, stili = [], []
    for c in data['rows']:
        righe.append([c['customer'].company_name] + [eur(v, False) if v else '–' for v in c['months']]
                     + [num(c['days']), eur(c['total'], False), pct(c['share'])])
        stili.append(None)
    totale = (['Totale'] + [eur(v, False) if v else '–' for v in data['month_totals']]
              + [num(data['days']), eur(data['total'], False), '100%'])
    righe.append(totale)
    stili.append(PANEL)
    esente = round((1 - data['tax_rates']['coeff_redditivita']) * 100)
    for etichetta, chiave, colore in (('Escluso dal calcolo (%d%%)' % esente, 'quota_esente', None),
                                      ('Reddito imponibile', 'reddito_imponibile_lordo', None),
                                      ('Contributi INPS', 'contributi_inps', None),
                                      ('Imposta sostitutiva', 'imposta_sostitutiva', None),
                                      ('Da tenere da parte', 'totale_da_pagare', AMBER_BG),
                                      ('Netto in tasca', 'netto_in_tasca', GREEN_BG)):
        righe.append([etichetta] + [eur(t[chiave], False) if t['fatturato_lordo'] else '–'
                                    for t in data['tax_months']]
                     + ['', eur(data['tax_total'][chiave], False),
                        pct(data['tax_total'][chiave] / data['total'] * 100) if data['total'] else ''])
        stili.append(colore)
    pdf.table(['Cliente'] + list(MESI) + ['Giorni', 'Totale', 'Quota'], righe, larghezze, allin,
              stili=stili, size=6.5)
    pdf.note('Importi in euro, comprensivi delle spese di trasferta e calcolati con le regole del '
             'riepilogo mensile. Contributi e imposta sono una stima per competenza.')


def _fiscale(pdf, year, data, tax, fiscale, tax_fn, presunti):
    pdf.add_page()
    pdf.page_title('Regime forfettario e quanto tenere da parte')
    ft = fiscale['total']

    col = 100
    y0 = pdf.get_y()
    pdf.kicker('Come si calcola', w=col)
    pdf.body('Il reddito imponibile è il fatturato moltiplicato per il coefficiente di redditività '
             '(%s). Su questo si applicano i contributi INPS (%s); l\'imposta sostitutiva (%s) si '
             'calcola sul reddito al netto dei contributi. La somma di contributi e imposta è la '
             'cifra da tenere da parte.'
             % (pct(tax['coeff_redditivita'] * 100, 0), pct(tax['aliquota_inps'] * 100, 2),
                pct(tax['aliquota_imposta'] * 100, 0)), w=col)
    pdf.kicker('Principio di cassa', w=col)
    testo = ('Nel forfettario si dichiara nell\'anno dell\'incasso: un mese lavorato a dicembre e '
             'pagato a gennaio va nell\'anno fiscale successivo. L\'anno fiscale %d comprende i '
             'mesi indicati nella tabella a destra.' % year)
    if fiscale['moved_out']:
        testo += ' Dichiarati in un altro anno: %s.' % ', '.join(
            '%s (nel %d)' % (u['label'], u['fiscal_year']) for u in fiscale['moved_out'])
    pdf.body(testo, w=col)

    # Evidenza: quanto tenere da parte
    y = pdf.get_y() + 2
    versamenti = presunti['scadenze']
    gia_versati = presunti['gia_versati']
    alto = 30 + 8 + 5 * len(versamenti) + 13
    pdf.panel(M, y, col, alto, AMBER_BG)
    pdf.set_xy(M + 5, y + 4)
    pdf.set_font('OS', '', 8)
    pdf.cell(col - 10, 4, 'Da tenere da parte per l\'anno fiscale %d' % year, new_x='LEFT', new_y='NEXT')
    pdf.set_font('OS', 'B', 22)
    pdf.cell(col - 10, 12, eur(ft['totale_da_pagare']), new_x='LEFT', new_y='NEXT')
    pdf.set_font('OS', '', 7.5)
    pdf.set_text_color(*MUTED)
    pdf.cell(col - 10, 4, 'contributi %s + imposta %s'
             % (eur(ft['contributi_inps']), eur(ft['imposta_sostitutiva'])),
             new_x='LEFT', new_y='NEXT')
    pdf.set_text_color(*INK)

    # Versamenti presunti: saldo e acconti alle scadenze ordinarie
    pdf.ln(4)
    pdf.set_x(M + 5)
    pdf.set_font('OS', 'B', 8)
    pdf.cell(col - 10, 5, 'Versamenti presunti', new_x='LEFT', new_y='NEXT')
    for giorno, voce, importo in versamenti:
        pdf.set_x(M + 5)
        pdf.set_font('OS', 'B' if voce.startswith('Saldo') else '', 7.8)
        pdf.cell(22, 5, giorno.strftime('%d/%m/%Y'))
        pdf.cell(42, 5, voce)
        pdf.cell(col - 10 - 64, 5, eur(importo), align='R', new_x='LEFT', new_y='NEXT')
        pdf.set_x(M + 5)
    pdf.set_font('OS', '', 6.6)
    pdf.set_text_color(*MUTED)
    nota = ('Il versamento di giugno si può fare entro il 30 luglio con lo 0,40%% in più. '
            'Gli acconti anticipano le tasse del %d e si scalano da quanto accantonerai in quell\'anno'
            % (year + 1))
    nota += ('; il saldo è al netto di %s di acconti stimati già versati nel %d.'
             % (eur(gia_versati), year) if gia_versati else '.')
    pdf.multi_cell(col - 10, 3.2, nota, new_x='LEFT', new_y='NEXT')
    pdf.set_text_color(*INK)
    y_sx = y + alto + 4

    # Colonna destra: simulazione sull'anno di lavoro e anno fiscale
    x1, w1 = M + col + 12, W - 2 * M - col - 12
    pdf.set_xy(x1, y0)
    pdf.kicker('Simulazione sul fatturato %d' % year, x=x1, w=w1)
    righe = [
        ['Fatturato lordo', eur(tax['fatturato_lordo']), 'compensi + rimborsi spese'],
        ['Escluso dal calcolo (costi forfettari)', eur(tax['quota_esente']),
         'fatturato × %s, niente contributi né imposta' % pct((1 - tax['coeff_redditivita']) * 100, 0)],
        ['Reddito imponibile lordo', eur(tax['reddito_imponibile_lordo']),
         'fatturato × %s' % pct(tax['coeff_redditivita'] * 100, 0)],
        ['Contributi INPS', eur(tax['contributi_inps']),
         'reddito × %s' % pct(tax['aliquota_inps'] * 100, 2)],
        ['Reddito imponibile fiscale', eur(tax['reddito_imponibile_fiscale']), 'reddito − contributi'],
        ['Imposta sostitutiva', eur(tax['imposta_sostitutiva']),
         'reddito fiscale × %s' % pct(tax['aliquota_imposta'] * 100, 0)],
        ['Da tenere da parte', eur(tax['totale_da_pagare']),
         pct(tax['totale_da_pagare'] / tax['fatturato_lordo'] * 100) + ' del fatturato'
         if tax['fatturato_lordo'] else ''],
        ['Netto in tasca', eur(tax['netto_in_tasca']),
         pct(tax['netto_in_tasca'] / tax['fatturato_lordo'] * 100) + ' del fatturato'
         if tax['fatturato_lordo'] else ''],
    ]
    stili = [None] * 6 + [AMBER_BG, GREEN_BG]
    pdf.set_x(x1)
    pdf.table(['Voce', 'Importo', 'Calcolo'], righe, (62, 34, w1 - 96),
              ('LEFT', 'RIGHT', 'LEFT'), stili=stili, size=7.5, x=x1)

    pdf.set_x(x1)
    pdf.kicker('Anno fiscale %d: mesi dichiarati' % year, x=x1, w=w1)
    righe = [[r['label'] + (' (lavorato nel %d)' % r['year'] if r['altro_anno'] else ''),
              eur(r['fatturato_lordo'], False), eur(r['totale_da_pagare'], False),
              eur(r['netto_in_tasca'], False)] for r in fiscale['rows']]
    pdf.set_x(x1)
    pdf.table(['Mese di lavoro', 'Fatturato', 'Da parte', 'Netto'], righe,
              (w1 - 96, 32, 32, 32), ('LEFT', 'RIGHT', 'RIGHT', 'RIGHT'), size=7, x=x1,
              totale=['Totale %d' % year, eur(ft['fatturato_lordo'], False),
                      eur(ft['totale_da_pagare'], False), eur(ft['netto_in_tasca'], False)])
    pdf.set_y(max(pdf.get_y(), y_sx))
    pdf.note('Stima: i versamenti avvengono con saldo e acconti l\'anno successivo e i contributi '
             'versati sono deducibili. Verifica importi e scadenze con il commercialista.')


def _clienti(pdf, year, data, previous, tax_fn):
    prev_by = {c['customer'].id: c for c in previous['rows']}
    for c in data['rows']:
        pdf.add_page()
        pdf.page_title(c['customer'].company_name)
        prev = prev_by.get(c['customer'].id)
        testo = ('%s di fatturato nel %d (%s del totale), %s giornate in %d mesi a una tariffa media '
                 'di %s.' % (eur(c['total']), year, pct(c['share']), num(c['days']),
                              c['months_billed'], eur(c['avg_rate'])))
        if prev:
            v = variazione(c['total'], prev['total'])
            testo += ' Nel %d: %s (%s%s).' % (year - 1, eur(prev['total']),
                                             '+' if v >= 0 else '−', pct(abs(v)))
        if c['customer'].vat_number:
            testo += ' P.IVA %s.' % c['customer'].vat_number
        pdf.kicker('Dettaglio mensile')
        pdf.body(testo)
        righe = []
        for i, d in enumerate(c['month_detail']):
            if not d:
                continue
            stima = tax_fn(d['total'])
            righe.append([MESI_LUNGHI[i], d['code'], str(d['weeks']), num(d['days']),
                          eur(d['rate'], False) if d['rate'] is not None else 'varie',
                          eur(d['compensi'], False), eur(d['expenses'], False) if d['expenses'] else '–',
                          eur(d['total'], False), eur(stima['totale_da_pagare'], False),
                          eur(stima['netto_in_tasca'], False)])
        stima = tax_fn(c['total'])
        pdf.table(['Mese', 'Commessa', 'Settimane', 'Giorni', 'Tariffa', 'Compensi', 'Spese',
                   'Totale', 'Da tenere da parte', 'Netto stimato'], righe,
                  (24, 46, 18, 16, 22, 28, 22, 28, 32, 31),
                  ('LEFT', 'LEFT') + ('RIGHT',) * 8, size=7.5,
                  totale=['Totale', '%d mesi' % c['months_billed'], '', num(c['days']),
                          eur(c['avg_rate'], False), eur(c['compensi'], False),
                          eur(c['expenses'], False) if c['expenses'] else '–', eur(c['total'], False),
                          eur(stima['totale_da_pagare'], False), eur(stima['netto_in_tasca'], False)])


def _contratti_spese(pdf, year, data):
    pdf.add_page()
    pdf.page_title('Contratti e spese di trasferta')
    pdf.kicker('Contratti in vigore nel %d' % year)
    pdf.body('Ogni contratto conserva la propria tariffa: dopo un rinnovo le giornate precedenti restano '
             'valorizzate con il contratto in vigore quando sono state lavorate.')
    righe = []
    for c in data['rows']:
        for k in c['contracts']:
            p = k['project']
            commessa = '%s – %s' % (p.code, p.name)
            if p.previous_project:
                commessa += ' (rinnova %s)' % p.previous_project.code
            mesi = MESI[k['first_month'] - 1]
            if k['last_month'] != k['first_month']:
                mesi += '–' + MESI[k['last_month'] - 1]
            righe.append([c['customer'].company_name, commessa, p.period_label, mesi,
                          eur(k['rate'], False), num(k['days']) + (' *' if k.get('shared') else ''),
                          eur(k['compensi'], False), eur(k['expenses'], False) if k['expenses'] else '–',
                          eur(k['compensi'] + k['expenses'], False)])
    pdf.table(['Cliente', 'Commessa', 'Contratto', 'Mesi', 'Tariffa', 'Giorni', 'Compensi',
               'Spese', 'Totale'], righe, (40, 66, 40, 20, 20, 16, 26, 20, 19),
              ('LEFT', 'LEFT', 'LEFT', 'LEFT') + ('RIGHT',) * 5, size=7.5)
    if any(k.get('shared') for c in data['rows'] for k in c['contracts']):
        pdf.note('* Mese condiviso con altre commesse dello stesso cliente: giorni e compensi ripartiti '
                 'in proporzione.')

    if data['expense_rows']:
        pdf.ln(4)
        pdf.ensure_space(30)
        n = len(data['expense_rows'])
        pdf.kicker('Spese di trasferta: %d giornat%s' % (n, 'a' if n == 1 else 'e'))
        righe = [[e['date'].strftime('%d/%m/%Y'), e['customer'].company_name, e['project'].code,
                  eur(e['transport'], False), eur(e['meal'], False), eur(e['extra'], False),
                  eur(e['total'], False)] for e in data['expense_rows']]
        tot = [sum(e[k] for e in data['expense_rows']) for k in ('transport', 'meal', 'extra', 'total')]
        pdf.table(['Data', 'Cliente', 'Commessa', 'Trasporto', 'Pranzo / cena', 'Extra', 'Totale'],
                  righe, (28, 60, 46, 30, 30, 30, 30), ('LEFT', 'LEFT', 'LEFT') + ('RIGHT',) * 4,
                  size=7.5, totale=['Totale', '', ''] + [eur(v, False) for v in tot])
