"""Simulationskern der US500-Studie. Daten werden vom Aufrufer bereitgestellt."""
from math import isfinite

import pandas as pd

from ereignisse import kalender
from intraday.signal import entscheidung
from intraday.studie import ORDERFRIST, ausfuehrungsquote, kontrollpunkte


def replay(ticks, von, bis, zeitraum, *, kosten_bp, ausschluesse, spaetes_signal=False):
    """Chronologisches Tagesprotokoll. Kosten in Basispunkten je Roundtrip."""
    zeitraum.pruefen(von, bis)
    if ticks.index.tz is None or not ticks.index.is_monotonic_increasing:
        raise ValueError("Replay braucht aufsteigend sortierte, zonierte Quotes.")
    if not isfinite(kosten_bp) or kosten_bp < 0:
        raise ValueError("Zusatzkosten müssen endlich und nicht negativ sein.")
    if len(ticks):
        datum = ticks.index.tz_convert(kalender.ZONE)
        zeitraum.pruefen(datum[0].date(), datum[-1].date())
    auss = set(ausschluesse)
    tage = kalender.handelstage(pd.Timestamp(von) - pd.Timedelta(days=14), bis)
    zeilen = []
    for vortag, tag in zip(tage[:-1], tage[1:]):
        if tag.date() < von:
            continue
        zeile = {"sitzung": tag.date(), "status": "ausgewertet", "signal_long": None,
                 "strategie_bp": None, "taeglich_long_bp": None,
                 "strategie_stress_bp": None, "taeglich_long_stress_bp": None}
        zeilen.append(zeile)
        if kalender.ist_kurzer_tag(tag) or tag.date() in auss:
            zeile["status"] = "vorab ausgeschlossen"
            continue
        zeit = kontrollpunkte(tag, vortag)
        signalzeit = zeit["einstieg"] if spaetes_signal else zeit["signal"]
        signal = entscheidung(ticks, zeit["schluss_vortag"], signalzeit)
        zeile["signal_long"] = signal
        schluss = kalender.schluss(tag)
        kauf = ausfuehrungsquote(ticks, zeit["einstieg"], ORDERFRIST, schluss)
        verkauf = (ausfuehrungsquote(ticks, zeit["ausstieg"], ORDERFRIST, schluss)
                   if kauf is not None else None)
        fehler = []
        if signal is None:
            fehler.append("Referenzquote fehlt")
        if kauf is None:
            fehler.append("Einstiegsquote fehlt")
        elif verkauf is None:
            fehler.append("Ausstiegsquote nach simuliertem Einstieg fehlt")
        if fehler:
            zeile["status"] = " / ".join(fehler)
            continue
        brutto = 10_000 * ((verkauf.bid + verkauf.ask) / (kauf.bid + kauf.ask) - 1)
        netto = 10_000 * (verkauf.bid / kauf.ask - 1) - kosten_bp
        stress = 2 * netto - brutto
        zeile.update(strategie_bp=netto if signal else 0.0, taeglich_long_bp=netto,
                     strategie_stress_bp=stress if signal else 0.0, taeglich_long_stress_bp=stress,
                     einstieg=kauf.Index, ausstieg=verkauf.Index, brief=kauf.ask, geld=verkauf.bid)
    return pd.DataFrame(zeilen)
