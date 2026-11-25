"""Den registrierten US500-Entwicklungsreplay aus dem MT5-Archiv rechnen."""
import argparse
import datetime as dt
from io import BytesIO
import json
from pathlib import Path

import pandas as pd

from echtdaten import archiv
import laufzettel
from intraday.auswertung import auswerten
from intraday.replay import replay
from intraday.studie import REGEL, REGEL_SPAET, lade_registrierung, lade_zeitraum
from lauf_sperre import exklusiver_lauf
from validierung import schreibe_sicher


ORDNER = Path(__file__).resolve().parent / "ergebnisse"
SPAET_ARCHIV = "US500_ticks_signal_1530"


def urteil(tage, zahlen, kriterien):
    regulaer = int(tage.status.ne("vorab ausgeschlossen").sum())
    abdeckung = zahlen["ausgewertet"] / regulaer if regulaer else 0.0
    ausfall = zahlen["fehlende_ausstiege"] / regulaer if regulaer else 0.0
    trades = zahlen.get("trades", 0)
    netto_trade = zahlen["netto_bp"] * zahlen["ausgewertet"] / trades if trades else None
    intervall = zahlen.get("vorteil_intervall_95_bp")
    ergebnis = dict(regulaere_sitzungen=regulaer, abdeckung=abdeckung,
                    anteil_fehlende_ausstiege=ausfall, netto_bp_trade=netto_trade)
    if (abdeckung < kriterien["min_abdeckung"] or ausfall > kriterien["max_fehlende_ausstiege"]
            or trades < kriterien["min_trades"] or intervall is None):
        return {**ergebnis, "urteil": "offen · Daten- oder Stichprobengrenze"}
    pruefung = {
        "netto_gegen_cash": zahlen["netto_bp"] > 0,
        "untergrenze_gegen_long": intervall[0] > 0,
        "kostenstress_gegen_cash": zahlen["stress_bp"] > 0,
        "kostenstress_gegen_long": zahlen["stress_vorteil_bp"] > 0,
        "wirtschaftliche_schwelle": netto_trade >= kriterien["min_netto_bp_trade"],
    }
    return {**ergebnis, "kriterien": pruefung,
            "urteil": "bestanden · Entwicklung" if all(pruefung.values()) else "nicht bestanden · Entwicklung"}


def _zusatzarchiv(von, bis, zeitraum, abrufen):
    vorhanden = [eintrag for eintrag in archiv.eintraege()
                 if eintrag["quelle"] == "mt5_intraday" and eintrag["name"] == SPAET_ARCHIV]
    if vorhanden:
        return min(vorhanden, key=lambda eintrag: eintrag["abruf_utc"])
    if not abrufen:
        raise SystemExit("Es fehlt das Tickfenster vor 15:30 Uhr. Abruf mit --mt5-abrufen.")
    import MetaTrader5 as mt5
    from intraday.datencheck_mt5 import spaete_signalquotes

    if not mt5.initialize():
        raise SystemExit(f"MT5-Verbindung fehlgeschlagen, Fehlercode {mt5.last_error()[0]}.")
    try:
        if not mt5.symbol_select("US500", True):
            raise SystemExit("US500 ist im MT5-Terminal nicht auswählbar.")
        ticks, brauchbar, fehler = spaete_signalquotes(mt5, von, bis, zeitraum)
    finally:
        mt5.shutdown()
    text = ticks.to_csv(index=False, lineterminator="\n").encode("utf-8")
    archiv.ablegen("mt5_intraday", SPAET_ARCHIV, text, "csv",
                   hinweis=f"{von} bis {bis}, {brauchbar} gültige Sitzungen, {fehler} Abruffehler")
    print(f"Spätes Signal: {brauchbar} Sitzungen mit gültigem Quote, {fehler} Abruffehler.", flush=True)
    return archiv.stand_bis("mt5_intraday", SPAET_ARCHIV)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spaet", action="store_true", help="Die registrierte Regel mit Signal vor 15:30 rechnen")
    parser.add_argument("--mt5-abrufen", action="store_true", help="Das noch fehlende späte Tickfenster lesend abrufen")
    args = parser.parse_args()
    if args.mt5_abrufen and not args.spaet:
        parser.error("--mt5-abrufen setzt --spaet voraus.")
    regel = REGEL_SPAET if args.spaet else REGEL
    zeitraum = lade_zeitraum(regel=regel)
    config = lade_registrierung(regel=regel).get("replay")
    if not config:
        raise SystemExit("Die Replay-Parameter sind noch nicht in HYPOTHESEN.md festgeschrieben.")
    if args.spaet and config.get("signalzeit") != "15:30":
        raise SystemExit("Die registrierte späte Signalzeit stimmt nicht mit dem Replay überein.")
    von, bis = zeitraum.beginn, zeitraum.holdout - dt.timedelta(days=1)
    zeitraum.pruefen(von, bis)
    eintraege = [eintrag for eintrag in archiv.eintraege()
                 if eintrag["quelle"] == "mt5_intraday" and eintrag["name"] == "US500_ticks"
                 and eintrag["sha256"] == config["ticks_sha256"]]
    if len(eintraege) != 1:
        raise SystemExit("Der registrierte Tickabruf muss eindeutig im Archiv vorhanden sein.")
    quelle, = eintraege
    ORDNER.mkdir(parents=True, exist_ok=True)
    with exklusiver_lauf(ORDNER / "replay.lock"):
        zusatz = _zusatzarchiv(von, bis, zeitraum, args.mt5_abrufen) if args.spaet else None
        buch = laufzettel.neu(ORDNER / "laufzettel.jsonl", vorsatz="S", studie=regel,
                             entwicklung=[von.isoformat(), bis.isoformat()], parameter=config,
                             tickarchiv=quelle["datei"], zusatzarchiv=zusatz)
        if buch.nicht_geschrieben:
            raise OSError(buch.nicht_geschrieben[0])
        try:
            quellen = (quelle, zusatz) if zusatz else (quelle,)
            ticks = pd.concat([pd.read_csv(BytesIO(archiv.lesen(stand)), usecols=["zeit_utc", "bid", "ask"])
                               for stand in quellen], ignore_index=True)
            ticks.index = pd.to_datetime(ticks.pop("zeit_utc"), utc=True, format="mixed")
            ticks = ticks.sort_index(kind="stable")
            tage = replay(ticks, von, bis, zeitraum, kosten_bp=config["kosten_bp"],
                          ausschluesse=[], spaetes_signal=args.spaet)
            zahlen = auswerten(tage, blocklaenge=config["blocklaenge"],
                               wiederholungen=config["wiederholungen"], seed=config["seed"])
            daten = dict(lauf_id=buch.lauf_id, studie=regel, zeitraum=[von.isoformat(), bis.isoformat()],
                         tickarchiv=quelle, zusatzarchiv=zusatz, parameter=config, zahlen=zahlen,
                         **urteil(tage, zahlen, config))
            ziel = ORDNER / f"replay_{buch.lauf_id}"
            schreibe_sicher(ziel.with_suffix(".csv"), tage.to_csv(index=False))
            text = json.dumps(daten, ensure_ascii=False, indent=2, allow_nan=False)
            schreibe_sicher(ziel.with_suffix(".json"), text + "\n")
            buch.schreibe(laufzettel.ENDE, ergebnis=daten)
        except Exception as fehler:
            buch.schreibe(laufzettel.ENDE, fehler=type(fehler).__name__)
            raise
        if buch.nicht_geschrieben:
            raise OSError(buch.nicht_geschrieben[0])
        print(text)


if __name__ == "__main__":
    main()
