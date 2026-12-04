"""Festivita' nazionali italiane e apertura dell'esercizio.

L'apertura di un anno fa due cose, entrambe ripetibili senza duplicare nulla:
  1. aggiunge alla tabella le festivita' nazionali dell'anno che mancano;
  2. registra come ferie le festivita' (nazionali e locali) che cadono da
     lunedi' a venerdi', cosi' vengono escluse dai giorni fatturati.
"""
from datetime import date, timedelta

from app import db
from app.models.holiday import Holiday
from app.models.timesheet import TimesheetEntry

# Festivita' a data fissa (giorno, mese, nome)
FESTIVITA_FISSE = (
    (1, 1, 'Capodanno'),
    (6, 1, 'Epifania'),
    (25, 4, 'Festa della Liberazione'),
    (1, 5, 'Festa del Lavoro'),
    (2, 6, 'Festa della Repubblica'),
    (15, 8, 'Ferragosto'),
    (1, 11, 'Ognissanti'),
    (8, 12, 'Immacolata Concezione'),
    (25, 12, 'Natale'),
    (26, 12, 'Santo Stefano'),
)

# San Francesco d'Assisi e' di nuovo festa nazionale dal 2026 (L. 151/2025)
SAN_FRANCESCO_DAL = 2026


def easter(year):
    """Domenica di Pasqua (calendario gregoriano, algoritmo di Meeus)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


def national_holidays(year):
    """Festivita' nazionali dell'anno, come lista ordinata di (data, nome)."""
    giorni = [(date(year, mese, giorno), nome) for giorno, mese, nome in FESTIVITA_FISSE]
    pasqua = easter(year)
    giorni.append((pasqua, 'Pasqua'))
    giorni.append((pasqua + timedelta(days=1), "Lunedi' dell'Angelo"))
    if year >= SAN_FRANCESCO_DAL:
        giorni.append((date(year, 10, 4), "San Francesco d'Assisi"))
    return sorted(giorni)


def ensure_national_holidays(year):
    """Aggiunge le festivita' nazionali mancanti. Restituisce quante ne ha create."""
    esistenti = {h.date for h in Holiday.query.filter(
        Holiday.date >= date(year, 1, 1), Holiday.date <= date(year, 12, 31)).all()}
    create = 0
    for giorno, nome in national_holidays(year):
        if giorno not in esistenti:
            db.session.add(Holiday(date=giorno, name=nome, kind='Nazionale'))
            create += 1
    return create


def register_holidays_as_ferie(year, from_date=None):
    """Registra come ferie le festivita' feriali dell'anno (dal giorno indicato).

    Un giorno che ha gia' delle voci viene lasciato com'e': non si supera mai
    una giornata e non si sovrascrive quanto registrato a mano.
    Restituisce (registrate, saltate) dove saltate sono i giorni gia' occupati.
    """
    inizio = max(date(year, 1, 1), from_date) if from_date else date(year, 1, 1)
    festivi = Holiday.query.filter(Holiday.date >= inizio,
                                   Holiday.date <= date(year, 12, 31)).all()
    voci = TimesheetEntry.query.filter(
        TimesheetEntry.work_date >= inizio,
        TimesheetEntry.work_date <= date(year, 12, 31)).all()
    occupati = {e.work_date for e in voci}
    lavorati = {e.work_date for e in voci if not e.is_ferie}

    registrate, saltate = 0, 0
    for h in festivi:
        if not h.is_weekday:
            continue
        if h.date in occupati:
            # Gia' in ferie (es. apertura ripetuta): niente da fare. Se invece
            # e' una giornata lavorata la si segnala, senza toccarla.
            if h.date in lavorati:
                saltate += 1
            continue
        db.session.add(TimesheetEntry(
            work_date=h.date,
            project_id=None,
            days_worked='1.0',
            is_ferie=True,
            notes='Festivita\': %s' % h.name,
        ))
        registrate += 1
    return registrate, saltate


def open_year(year, from_date=None, today=None):
    """Apre l'esercizio: festivita' nazionali in tabella e registrate come ferie.

    Le ferie si registrano solo da oggi in poi (o dalla data indicata, se
    successiva): i mesi passati sono gia' stati fatturati e aggiungere ferie
    li ricalcolerebbe, facendo divergere i riepiloghi da quanto fatturato.
    Non fa commit: lo decide il chiamante.
    """
    today = today or date.today()
    dal = max(d for d in (date(year, 1, 1), from_date, today) if d is not None)

    aggiunte = ensure_national_holidays(year)
    db.session.flush()
    if dal > date(year, 12, 31):
        registrate, saltate = 0, 0
    else:
        registrate, saltate = register_holidays_as_ferie(year, dal)
    return {'aggiunte': aggiunte, 'registrate': registrate, 'saltate': saltate,
            'dal': dal}
