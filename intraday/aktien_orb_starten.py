"""Entwicklungs-Replay der registrierten Aktien-Eröffnungsausbruchstudie."""
import argparse
from collections import Counter, deque
import datetime as dt
import json
from pathlib import Path

import pandas as pd

from ereignisse import kalender
from intraday.aktien_orb import VORLAUF, eroeffnung
from intraday.aktien_orb_daten import lade_tag
from intraday.aktien_orb_regel import REGEL, lade_aktienregel
from intraday.aktien_orb_replay import ausfuehren, planen
from intraday.aktienpilot_datencheck import KUERZEL, ticker
from lauf_sperre import exklusiver_lauf
import laufzettel
from validierung import schreibe_sicher


ORDNER = Path(__file__).resolve().parent / "ergebnisse"


def _balken(roh):
    zeit = pd.to_datetime([z["t"] for z in roh], format="mixed", utc=True)
    return pd.DataFrame({"high": [z.get("h") for z in roh], "close": [z.get("c") for z in roh],
                         "volume": [z.get("v") for z in roh]}, index=zeit)


def entwicklungsplan(regel, splits, *, abruf=lade_tag):
    """Erst entscheiden, anschließend das jeweils aktuelle Volumen in den Vorlauf legen."""
    ende = regel.holdout - dt.timedelta(days=1)
    regel.daten_pruefen(regel.vorlauf_ab, ende)
    vorgeschichte = {cusip: deque(maxlen=VORLAUF) for cusip in KUERZEL}
    plaene, abdruecke = [], {}
    vorher = regel.vorlauf_ab - dt.timedelta(days=1)
    for sitzung in kalender.handelstage(regel.vorlauf_ab, ende):
        if kalender.ist_kurzer_tag(sitzung):
            continue
        tag = sitzung.date()
        for cusip, termine in splits.items():
            if any(vorher < split <= tag for split in termine):
                vorgeschichte[cusip].clear()
        try:
            daten, eintrag = abruf(regel, tag)
        except FileNotFoundError:
            if tag >= regel.entwicklung_ab:
                plaene.append({"tag": tag, "status": "balkenarchiv_fehlt", "verfuegbar": 0})
            opening = {}
        else:
            if daten.get("feed") != "sip" or daten.get("adjustment") != "raw" or daten.get("timeframe") != "1Min":
                raise ValueError(f"Nicht registrierte Balkenquelle am {tag}.")
            if set(daten["balken"]) != KUERZEL.keys():
                raise ValueError(f"Unvollständiges CUSIP-Verzeichnis am {tag}.")
            if daten.get("symbole") != {cusip: ticker(cusip, tag) for cusip in KUERZEL}:
                raise ValueError(f"Abweichende historische Börsenkürzel im Balkenarchiv am {tag}.")
            abdruecke[tag.isoformat()] = eintrag["sha256"]
            balken = {cusip: _balken(werte) for cusip, werte in daten["balken"].items()}
            opening = {cusip: eroeffnung(tabelle, tag) for cusip, tabelle in balken.items()}
            if tag >= regel.entwicklung_ab:
                plaene.append(planen(tag, balken, vorgeschichte, regel, opening))
        for cusip, geschichte in vorgeschichte.items():
            wert = opening.get(cusip)
            geschichte.append(wert.volumen if wert is not None else None)
        vorher = tag
    return plaene, abdruecke


def quote_fenster(plan, regel):
    """Die benötigte erste Einstiegsspanne und das feste Ausstiegsfenster je Signal."""
    schluss = kalender.schluss(plan["tag"])
    aus = schluss - pd.Timedelta(minutes=1)
    frist = pd.Timedelta(seconds=regel.parameter["quote_frist_s"])
    return [(cusip, beginn, beginn + frist) for cusip, signal in plan.get("signale", {}).items()
            if signal.status == "signal" for beginn in (signal.signal_am, aus)]


def _planbericht(plaene, abdruecke, regel):
    ende = regel.holdout - dt.timedelta(days=1)
    erwartet = sum(not kalender.ist_kurzer_tag(tag)
                   for tag in kalender.handelstage(regel.vorlauf_ab, ende))
    status = Counter(plan["status"] for plan in plaene)
    ohne_signalluecke = sum(p["status"] == "geplant" and all(
        signal.status != "datenluecke" for signal in p["signale"].values()) for p in plaene)
    zaehler = {"sitzungen": len(plaene), "balkentage_mit_vorlauf": len(abdruecke),
               "balkentage_erwartet": erwartet,
               "planbare_sitzungen": status["geplant"],
               "obergrenze_auswertbare_sitzungen_aus_balken": ohne_signalluecke,
               "planstatus": dict(status),
               "signale_mit_quote_bedarf": sum(len(quote_fenster(p, regel)) // 2 for p in plaene)}
    return zaehler


def main():
    from intraday.aktien_orb_splits import lade_splits, splitarchiv

    parser = argparse.ArgumentParser(description=__doc__)
    modus = parser.add_mutually_exclusive_group(required=True)
    modus.add_argument("--nur-signale", action="store_true", help="Datenabdeckung und Quote-Bedarf offline ermitteln")
    modus.add_argument("--quotes-vorladen", action="store_true", help="Bekannte Quote-Fenster ohne Renditerechnung archivieren")
    modus.add_argument("--quotes-abrufen", action="store_true", help="Quote-Fenster abrufen und Replay berechnen")
    modus.add_argument("--nur-archiv", action="store_true", help="Replay ausschließlich aus dem Quote-Archiv berechnen")
    args = parser.parse_args()
    regel = lade_aktienregel()
    splits = lade_splits(regel)
    plaene, abdruecke = entwicklungsplan(regel, splits)
    planbericht = _planbericht(plaene, abdruecke, regel)
    print(json.dumps(planbericht, ensure_ascii=False), flush=True)
    if args.nur_signale:
        return
    if planbericht["planbare_sitzungen"] == 0:
        raise SystemExit("Es gibt noch keine auswertbaren Entwicklungssitzungen im Archiv.")

    from intraday.aktien_orb_quotes import QuoteArchiv

    ORDNER.mkdir(parents=True, exist_ok=True)
    with exklusiver_lauf(ORDNER / "aktien_orb_replay.lock"):
        if args.quotes_vorladen:
            with QuoteArchiv(regel, mindestabstand_s=0.65) as quotes:
                for nr, plan in enumerate(plaene, 1):
                    quotes.vorbereiten(quote_fenster(plan, regel))
                    if nr % 100 == 0:
                        print(f"Quote-Archiv geprüft bis {plan['tag']}.", flush=True)
            return
        if planbericht["balkentage_mit_vorlauf"] != planbericht["balkentage_erwartet"]:
            raise SystemExit("Der geplante Morgenbalkenabruf ist noch unvollständig.")
        from intraday.aktien_orb_auswertung import auswerten

        buch = laufzettel.neu(ORDNER / "laufzettel.jsonl", vorsatz="S", studie=REGEL,
                             entwicklung=[regel.entwicklung_ab.isoformat(), (regel.holdout - dt.timedelta(days=1)).isoformat()],
                             parameter=dict(regel.parameter), splitarchiv=splitarchiv(regel), balken_sha256=abdruecke)
        if buch.nicht_geschrieben:
            raise OSError(buch.nicht_geschrieben[0])
        try:
            ergebnisse = []
            with QuoteArchiv(regel, nur_archiv=args.nur_archiv) as quotes:
                for nr, plan in enumerate(plaene, 1):
                    if not args.nur_archiv:
                        quotes.vorbereiten(quote_fenster(plan, regel))
                    ergebnisse.append(ausfuehren(plan, quotes, regel))
                    if nr % 100 == 0 or nr == len(plaene):
                        print(f"{nr}/{len(plaene)} Sitzungen bearbeitet.", flush=True)
                abdruecke_quotes = dict(quotes.abdruecke)
            befund = dict(lauf_id=buch.lauf_id, studie=REGEL, plan=planbericht,
                          **auswerten(ergebnisse, regel))
            pfad = ORDNER / f"aktien_orb_{buch.lauf_id}"
            schreibe_sicher(pfad.with_suffix(".json"), json.dumps(befund, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
            schreibe_sicher(pfad.with_name(pfad.name + "_tage.json"),
                            json.dumps(ergebnisse, ensure_ascii=False, indent=2, default=str, allow_nan=False) + "\n")
            buch.schreibe(laufzettel.ENDE, ergebnis=befund, quotes_sha256=abdruecke_quotes)
        except Exception as fehler:
            buch.schreibe(laufzettel.ENDE, fehler=type(fehler).__name__)
            raise
        if buch.nicht_geschrieben:
            raise OSError(buch.nicht_geschrieben[0])
        print(json.dumps(befund, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
