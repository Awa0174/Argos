"""
Vorfuehrung des Abendberichts OHNE MetaTrader: sechs nachgebaute Abende gegen einen nachgebauten Broker
=======================================================================================================
Start:  python abendbericht.py --demo

ALLES HIER IST KUENSTLICH. Die Kurse sind erfunden, der Broker ist nachgebaut (mt5_attrappe.py), die Regel ist
eine Attrappe. Die Vorfuehrung zeigt nur, wie der Abendlauf mit Stoerungen umgeht und wie der Bericht dazu
aussieht. Sie sagt nichts ueber dein Konto und nichts darueber, ob eine Regel Geld verdient.

Die sechs Abende:
  1  Kauf, alles normal (der Broker fuehrt etwas schlechter aus als angefragt: Schlupf)
  2  Die Regel sagt "raus", der Broker lehnt das Schliessen ab (Markt geschlossen)
  3  Schliessen: Die Antwort des Brokers geht verloren, ausgefuehrt hat er trotzdem
  4  Kauf: Der Broker legt die Position ohne Stop an, Argos setzt den Stop sofort
  5  Der Lauf stuerzt mitten im Schliessen ab
  6  Wiederanlauf: Der naechste Lauf klaert zuerst die offene Absicht von Abend 5

Gerechnet wird in einem Wegwerf-Ordner. Deine eigenen Dateien (Zustand, Auftragsbuch, Protokolle) bleiben
unberuehrt. Das Ergebnis steht in abendbericht_demo.txt.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import tempfile
from pathlib import Path

import abendbericht
import auftragsbuch as ab

ZIEL_DATEI = "abendbericht_demo.txt"
REGEL = "Vorfuehr-Regel (kuenstlich)"
ABENDE = [
    # (Tag, die Regel sagt investiert?, Stoerung des Brokers, Ueberschrift)
    (dt.date(2026, 11, 2), True, None, "Abend 1: Kauf, alles normal"),
    (dt.date(2026, 11, 3), False, 10018, "Abend 2: Der Broker lehnt das Schliessen ab (Markt geschlossen)"),
    (dt.date(2026, 11, 4), False, "antwort_verloren", "Abend 3: Schliessen, die Antwort geht verloren"),
    (dt.date(2026, 11, 5), True, "ohne_stop", "Abend 4: Kauf, der Broker legt keinen Stop an"),
    (dt.date(2026, 11, 6), False, "absturz", "Abend 5: Absturz mitten im Schliessen"),
    (dt.date(2026, 11, 9), True, None, "Abend 6: Wiederanlauf nach dem Absturz"),
]


def main(ziel: Path | None = None, zeigen: bool = True) -> str:
    """Die sechs Abende rechnen und die Berichte in abendbericht_demo.txt schreiben. Rueckgabe: der Text."""
    import paper_trading_mt5 as pt
    import regeln as rg
    from mt5_attrappe import FakeMT5

    class Absturz(FakeMT5):
        def order_send(self, anfrage):
            super().order_send(anfrage)
            raise KeyboardInterrupt                  # steht fuer: Rechner aus, Programm beendet

    ziel = Path(ziel) if ziel is not None else abendbericht.ORDNER
    gemerkt = {name: getattr(pt, name) for name in ("ORDNER", "ZUSTAND", "SYMBOLE", "mt5", "regel_entscheidungen",
                                                    "KUENSTLICH", "freigabe_stand", "MAX_KERZEN_ALTER_TAGE")}
    altes_buch = ab.Auftragsbuch
    stand = {"abend": 0, "zeit": None}

    class VorfuehrBuch(altes_buch):                  # feste Lauf-IDs und Zeiten, damit die Vorfuehrung gleich bleibt
        def __init__(self, datei, lauf_id=None, uhr=None):
            super().__init__(datei, lauf_id or f"DEMO-{stand['abend']}", uhr or (lambda: stand["zeit"]))

    def regel(investiert: bool):
        def frage(symbole):
            text = f"{int(investiert)} von 1 freigegebenen Regeln sagen investiert"
            return {s: rg.Entscheidung(s, investiert, text, [REGEL]) for s in symbole}, []
        return frage

    teile = ["ARGOS ABENDBERICHT - VORFUEHRUNG", "=" * 32, abendbericht.KUENSTLICH_ZEILE, "",
             "Sechs nachgebaute Abende mit Stoerungen. Was die Stoerung war, steht in der Ueberschrift.", ""]
    with tempfile.TemporaryDirectory() as ordner:
        try:
            pt.ORDNER, pt.ZUSTAND = Path(ordner), Path(ordner) / "paper_zustand.json"
            pt.SYMBOLE, pt.KUENSTLICH, pt.MAX_KERZEN_ALTER_TAGE = {"US500": "Aktien USA"}, True, 10
            pt.freigabe_stand = lambda: {"geprueft_am": "2026-11-01T12:00", "kuenstlich": False, "freigegeben": [REGEL],
                                         "einstellungen": {REGEL: {}}, "laufzettel": "P261101-110000-d3m0"}
            ab.Auftragsbuch = VorfuehrBuch
            positionen, geschaefte = [], []
            for nummer, (tag, investiert, stoerung, titel) in enumerate(ABENDE, start=1):
                stand["abend"] = nummer
                stand["zeit"] = dt.datetime.combine(tag, dt.time(21, 30), tzinfo=dt.timezone.utc)
                klasse = Absturz if stoerung == "absturz" else FakeMT5
                broker = klasse(trend=+1, positionen=positionen, letzte_kerze=tag - dt.timedelta(days=1),
                                stoerungen=[] if stoerung in (None, "absturz") else [stoerung], schlupf=0.5)
                broker.geschaefte, broker.naechste_nummer = geschaefte, 1000 + 100 * nummer
                pt.mt5, pt.regel_entscheidungen = broker, regel(investiert)
                with contextlib.redirect_stdout(io.StringIO()):
                    try:
                        pt.tageslauf(handeln=True, heute=tag)
                    except KeyboardInterrupt:
                        pass
                positionen, geschaefte = broker.positionen or [], broker.geschaefte
                eintraege, _ = ab.lese(Path(ordner) / ab.DATEI)
                bericht = abendbericht.baue(eintraege, f"DEMO-{nummer}")
                teile += ["#" * 100, f"# {titel}", "#" * 100, abendbericht.als_text(bericht)]
        finally:
            ab.Auftragsbuch = altes_buch
            for name, wert in gemerkt.items():
                setattr(pt, name, wert)
    text = "\n".join(teile)
    (ziel / ZIEL_DATEI).write_text(text, encoding="utf-8")
    if zeigen:
        print(text)
        print(f"Gespeichert in {ZIEL_DATEI}. Alles darin ist kuenstlich.")
    return text


if __name__ == "__main__":
    main()
