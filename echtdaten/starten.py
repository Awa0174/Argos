"""
Echtdaten-Lauf: alle kostenlosen Quellen abrufen, mit Abrufzeit ablegen, Bericht schreiben
=========================================================================================

Start (im Ordner trading_ki, .venv aktiv):
    python -m echtdaten.starten                 alles holen (dauert etwa 5 bis 15 Minuten)
    python -m echtdaten.starten --nur kurse     nur eine Quelle (kurse, fred, eia, sec, gdelt, cftc)
    python -m echtdaten.starten --liste         zeigt, was geholt wuerde, ohne Internet

Ergebnis:
    echtdaten/rohdaten/...                       die Rohdaten (bleiben auf dem Laptop)
    echtdaten/ergebnisse/abruf_JJJJ-MM-TT.md     Bericht: was kam an, von wann bis wann, was fehlt
Der Bericht enthaelt keine Schluessel und keine Kontodaten, er darf ins Repo.

Faellt eine Quelle aus (kein Schluessel, Server gestoert), laufen die anderen weiter. Im Bericht steht
dann, was zu tun ist.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from . import archiv
from . import quellen as q

ERGEBNISSE = Path(__file__).parent / "ergebnisse"
QUELLEN = ["kurse", "fred", "eia", "sec", "gdelt", "cftc"]
WAS_TUN = {
    "FRED_API_KEY": "FRED_API_KEY in schluessel.env eintragen",
    "EIA_API_KEY": "EIA_API_KEY in schluessel.env eintragen",
    "SEC_USER_AGENT": 'SEC_USER_AGENT=Argos-Lernprojekt deine@mail in schluessel.env eintragen',
    "403": "Server lehnt ab: spaeter wiederholen, bei SEC den User-Agent pruefen",
    "nicht erreichbar": "Internet pruefen und wiederholen",
}


def _was_tun(fehler: str) -> str:
    for schluessel, tipp in WAS_TUN.items():
        if schluessel in fehler:
            return tipp
    return "Fehlertext lesen; bleibt er, an Claude schicken"


def _einzeln(quelle: str, name: str, funktion, *args, **kw) -> list[q.Abruf]:
    start = time.time()
    try:
        ergebnis = funktion(*args, **kw)
        ergebnis = ergebnis if isinstance(ergebnis, list) else [ergebnis]
    except (Exception, SystemExit) as fehler:          # noqa: BLE001  eine Quelle darf den Lauf nicht stoppen
        text = archiv.ohne_geheimes(str(fehler).splitlines()[0] if str(fehler) else type(fehler).__name__)
        ergebnis = [q.Abruf(quelle, name, ok=False, fehler=text[:200])]
    for a in ergebnis:
        a.sekunden = round(time.time() - start, 1)
        zeichen = "OK    " if a.ok else "FEHLER"
        print(f"  {zeichen} {a.quelle:6} {a.name:28} {a.zeilen:>8} Zeilen  {a.von} .. {a.bis}  {a.fehler}")
    return ergebnis


def laufen(nur: list[str] | None = None, ordner=None, katalog: dict | None = None) -> list[q.Abruf]:
    katalog = katalog or q.katalog()
    nur = nur or QUELLEN
    alle: list[q.Abruf] = []
    if "kurse" in nur:
        print("Kurse (Yahoo, Ersatz Stooq) ...")
        for t in katalog["kurse"]:
            alle += _einzeln("kurse", t, q.abruf_kurse, t, ordner=ordner)
    if "fred" in nur:
        print("FRED/ALFRED (alle Datenstaende) ...")
        for s in katalog["fred"]:
            alle += _einzeln("fred", s, q.abruf_fred, s, ordner=ordner)
            if alle[-1].fehler and "FRED_API_KEY" in alle[-1].fehler:
                break                                   # ohne Schluessel muss man es nicht 9-mal hoeren
    if "eia" in nur:
        print("EIA (Oel- und Gaslager) ...")
        for s in katalog["eia"]:
            alle += _einzeln("eia", s, q.abruf_eia, s, ordner=ordner)
            if alle[-1].fehler and "EIA_API_KEY" in alle[-1].fehler:
                break
    if "sec" in nur:
        print("SEC EDGAR ...")
        for t in katalog["sec"]:
            alle += _einzeln("sec", t, q.abruf_sec, t, ordner=ordner)
            if alle[-1].fehler and "SEC_USER_AGENT" in alle[-1].fehler:
                break
    if "gdelt" in nur:
        print("GDELT (Artikel je Tag) ...")
        for i, (name, suche) in enumerate(katalog["gdelt"]):
            if i:
                time.sleep(q.GDELT_PAUSE)
            alle += _einzeln("gdelt", name, q.abruf_gdelt, name, suche, ordner=ordner)
    if "cftc" in nur:
        print("CFTC Commitments of Traders ...")
        for name, code in katalog["cftc"]:
            alle += _einzeln("cftc", name, q.abruf_cftc, name, code, ordner=ordner)
    return alle


def bericht(abrufe: list[q.Abruf], heute: str) -> str:
    ok = [a for a in abrufe if a.ok]
    zeilen = [
        f"# Echtdaten-Abruf vom {heute}",
        "",
        f"{len(ok)} von {len(abrufe)} Abrufen haben echte Daten geliefert. Die Rohdaten liegen mit Abrufzeit "
        "in `echtdaten/rohdaten/` auf dem Laptop (nicht im Repo), das Verzeichnis `abrufe.jsonl` nennt "
        "je Datei Zeit, Groesse und SHA-256.",
        "",
        "## Je Quelle",
        "",
        "| Quelle | Ergebnis |",
        "|---|---|",
    ]
    for quelle in QUELLEN:
        teil = [a for a in abrufe if a.quelle == quelle]
        if teil:
            n_ok = sum(a.ok for a in teil)
            zeilen.append(f"| {quelle} | {n_ok} von {len(teil)} ok |")
    zeilen += ["", "## Einzeln", "",
               "| Quelle | Name | ok | Zeilen | von | bis | Baustein-Probe / Fehler | Sek. |",
               "|---|---|---|---|---|---|---|---|"]
    for a in abrufe:
        text = (a.probe + (f" ({a.hinweis})" if a.hinweis else "")) if a.ok else f"{a.fehler} -> {_was_tun(a.fehler)}"
        text = text.replace("|", "/")
        zeilen.append(f"| {a.quelle} | {a.name} | {'ja' if a.ok else 'nein'} | {a.zeilen} | {a.von} | {a.bis} "
                      f"| {text} | {a.sekunden} |")
    zeilen += ["", "## Was die Zeitstempel bedeuten", "",
               "- **Kurse (Yahoo):** gespeichert sind unbereinigte Kurse plus `Adj Close`. Yahoo rechnet die "
               "Vergangenheit nach jeder Dividende um, der Schnappschuss haelt den Stand des Abrufs fest.",
               "- **FRED/ALFRED:** jede Zeile hat `realtime_start`: ab dann war dieser Wert bekannt. Das ist echtes "
               "Point-in-time.",
               "- **EIA:** keine alten Datenstaende. Bekannt ab: Wochenbericht (Mittwoch 10:30 New York), "
               "siehe `alternativ/energie.py`. Ab heute belegt der Schnappschuss den Stand.",
               "- **SEC:** jede Zahl hat ihr Meldedatum (`filed`), jede Meldung ihren Zeitpunkt.",
               "- **GDELT:** Artikelzahlen koennen sich nachtraeglich aendern; der Schnappschuss legt sie fest.",
               "- **CFTC:** Stand Dienstag, veroeffentlicht Freitag 15:30 New York.",
               ""]
    return "\n".join(zeilen)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Echte Daten abrufen und mit Abrufzeit ablegen")
    p.add_argument("--nur", nargs="+", choices=QUELLEN, help="nur diese Quellen")
    p.add_argument("--liste", action="store_true", help="nur zeigen, was geholt wuerde")
    args = p.parse_args(argv)
    katalog = q.katalog()
    if args.liste:
        for quelle in args.nur or QUELLEN:
            print(f"{quelle}: {', '.join(str(x if isinstance(x, str) else x[0]) for x in katalog[quelle])}")
        return 0
    abrufe = laufen(args.nur, katalog=katalog)
    heute = archiv.jetzt_utc().strftime("%Y-%m-%d")
    ERGEBNISSE.mkdir(exist_ok=True)
    name = f"abruf_{heute}" + ("_" + "_".join(args.nur) if args.nur else "") + ".md"
    (ERGEBNISSE / name).write_text(bericht(abrufe, heute), encoding="utf-8")
    ok = sum(a.ok for a in abrufe)
    print(f"\n{ok} von {len(abrufe)} Abrufen ok. Bericht: echtdaten/ergebnisse/{name}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
