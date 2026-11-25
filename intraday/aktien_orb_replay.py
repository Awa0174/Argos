"""Offline-Ausführung der beiden registrierten Aktienportfolios je Sitzung."""
import datetime as dt

import pandas as pd

from ereignisse import kalender
from intraday.aktien_orb import SLOTGEWICHT, ausbruch, auswahl, eroeffnung
from intraday.studie import ausfuehrungsquote


def _handel(cusip, tag, signal, quotes, frist, kosten):
    if signal.status == "kein_signal":
        return {"status": "cash", "netto_bp": 0.0, "stress_bp": 0.0}
    if signal.status == "datenluecke":
        return {"status": "signal_unbekannt"}

    schluss = kalender.schluss(tag)
    beginn = signal.signal_am
    einstiegsquotes = quotes(cusip, beginn, beginn + frist)
    ein = ausfuehrungsquote(einstiegsquotes.loc[einstiegsquotes.index > beginn], beginn, frist, schluss)
    if ein is None:
        return {"status": "einstiegsquote_fehlt", "signal_am": signal.signal_am}
    ausstiegszeit = schluss - pd.Timedelta(minutes=1)
    aus = ausfuehrungsquote(quotes(cusip, ausstiegszeit, ausstiegszeit + frist), ausstiegszeit, frist, schluss)
    if aus is None:
        return {"status": "ausstiegsquote_fehlt", "signal_am": signal.signal_am, "einstieg": ein.Index}
    brutto_bp = 10000 * ((aus.ask + aus.bid) / (ein.ask + ein.bid) - 1)
    netto_bp = 10000 * (aus.bid / ein.ask - 1) - kosten
    return {"status": "trade", "signal_am": signal.signal_am, "einstieg": ein.Index,
            "ausstieg": aus.Index, "netto_bp": netto_bp, "stress_bp": 2 * netto_bp - brutto_bp}


def planen(tag: dt.date, balken, vorvolumen, regel, opening=None):
    """CUSIP-Auswahl und Bruchzeitpunkte ausschließlich aus den Minutenbalken."""
    regel.replay_pruefen(tag, tag)
    if not kalender.ist_handelstag(tag) or kalender.ist_kurzer_tag(tag):
        return {"tag": tag, "status": "ausgeschlossen"}
    if opening is None:
        opening = {cusip: eroeffnung(daten, tag) for cusip, daten in balken.items()}
    heute = {cusip: werte.volumen for cusip, werte in opening.items() if werte is not None}
    aus = auswahl(heute, vorvolumen, tag, seed=regel.parameter["seed"])
    if len(aus.rvol) < regel.parameter["min_aktien_mit_eroeffnung"]:
        return {"tag": tag, "status": "zu_wenig_aktien", "verfuegbar": len(aus.rvol)}
    gemeinsame = dict.fromkeys((*aus.strategie, *aus.vergleich))
    signale = {cusip: ausbruch(balken[cusip], tag, opening[cusip].hoch) for cusip in gemeinsame}
    return {"tag": tag, "status": "geplant", "verfuegbar": len(aus.rvol), "signale": signale,
            "auswahl": {"strategie": aus.strategie, "vergleich": aus.vergleich}}


def ausfuehren(plan, quotes, regel):
    """quotes(CUSIP, von, bis) liefert sortierte Bid-/Ask-Zeitreihen."""
    tag = plan["tag"]
    regel.replay_pruefen(tag, tag)
    if plan["status"] != "geplant":
        return plan
    frist = pd.Timedelta(seconds=regel.parameter["quote_frist_s"])
    kosten = regel.parameter["kosten_bp"]
    werte = {cusip: _handel(cusip, tag, signal, quotes, frist, kosten)
             for cusip, signal in plan["signale"].items()}
    arme = {name: {cusip: werte[cusip] for cusip in gruppe}
            for name, gruppe in plan["auswahl"].items()}
    vollstaendig = all(z["status"] in {"trade", "cash"} for z in werte.values())
    netto = {
        name: {feld: SLOTGEWICHT * sum(z[feld] for z in gruppe.values()) for feld in ("netto_bp", "stress_bp")}
        for name, gruppe in arme.items()
    } if vollstaendig else None
    return {"tag": tag, "status": "ausgewertet" if vollstaendig else "datenluecke",
            "verfuegbar": plan["verfuegbar"], "arme": arme, "netto": netto}


def sitzung(tag: dt.date, balken, vorvolumen, quotes, regel):
    return ausfuehren(planen(tag, balken, vorvolumen, regel), quotes, regel)
