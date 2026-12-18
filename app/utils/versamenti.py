"""Versamenti presunti del regime forfettario: saldo e acconti.

Usato dal riepilogo annuale e dal suo PDF, cosi' date e importi coincidono.
Metodo storico: gli acconti dell'anno successivo si calcolano sull'anno fiscale.
"""
from datetime import date, timedelta

# Soglie dell'acconto dell'imposta sostitutiva: sotto la prima non si versa,
# sotto la seconda si versa tutto a novembre, altrimenti 40% + 60%.
ACCONTO_MINIMO = 51.65
ACCONTO_UNICA_RATA = 257.52


def giorno_utile(d):
    """Una scadenza che cade di sabato o domenica slitta al lunedi'."""
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def acconti(tax):
    """Acconti dell'anno successivo calcolati sull'anno fiscale (metodo storico).

    INPS gestione separata: 80% dei contributi, in due rate del 40%.
    Imposta sostitutiva: 100%, 40% a giugno e 60% a novembre.
    Restituisce (prima rata, seconda rata).
    """
    inps = tax['contributi_inps'] * 0.40
    imposta = tax['imposta_sostitutiva']
    if imposta <= ACCONTO_MINIMO:
        return inps, inps
    if imposta < ACCONTO_UNICA_RATA:
        return inps, inps + imposta
    return inps + imposta * 0.40, inps + imposta * 0.60


def scadenze(year, ft, gia_versati=0.0):
    """Versamenti presunti per l'anno fiscale: [(data, voce, importo)]."""
    saldo = max(ft['totale_da_pagare'] - gia_versati, 0.0)
    prima, seconda = acconti(ft)
    giugno = giorno_utile(date(year + 1, 6, 30))
    return [
        (giugno, 'Saldo %d' % year, saldo),
        (giugno, '1° acconto %d' % (year + 1), prima),
        (giorno_utile(date(year + 1, 11, 30)), '2° acconto %d' % (year + 1), seconda),
    ]


def versamenti_presunti(year, ft, prev_tax=None):
    """Scadenze dell'anno fiscale. prev_tax e' la simulazione dell'anno prima:
    se c'e' fatturato, il saldo si riduce degli acconti versati durante l'anno.
    """
    gia_versati = sum(acconti(prev_tax)) if prev_tax and prev_tax['fatturato_lordo'] else 0.0
    elenco = scadenze(year, ft, gia_versati)
    return {
        'scadenze': elenco,
        'gia_versati': gia_versati,
        'totale_giugno': sum(importo for _, _, importo in elenco[:2]),
    }
