"""Datencheck fuer Argos v1: Sind alle Kurse da und brauchbar? Rechnet KEINE Renditen.

    python -m argos_ki daten            nur pruefen, was im Archiv von echtdaten/ liegt
    python -m argos_ki daten --holen    fehlende Werte vorher von Yahoo ins Archiv holen

Gezaehlt wird nur vor dem Holdout (05.07.2022). Bericht: argos_ki/ergebnisse/datencheck.md
"""
from __future__ import annotations

import argparse
import datetime as dt
from pathlib import Path

from argos_ki import daten as dn
from argos_ki import universum as u

ERGEBNISSE = Path(__file__).resolve().parent / "ergebnisse"


def holen(fehlend: list[str], ordner=None, laden=None, melden=None) -> dict[str, str]:
    """Fehlende Werte ueber echtdaten.quellen.abruf_kurse ins Archiv (nur Yahoo, kein Stooq-Ersatz)."""
    from echtdaten import quellen as q
    melden = melden or print
    ergebnis = {}
    for w in fehlend:
        try:
            a = q.abruf_kurse(w, ordner=ordner, laden=laden, stooq=False)
            ergebnis[w] = f"geholt, {a.zeilen} Zeilen"
        except Exception as fehler:                                   # noqa: BLE001  ein Wert stoppt nicht alles
            ergebnis[w] = f"FEHLER: {str(fehler)[:120]}"
        melden(f"  {w:10} {ergebnis[w]}")
    return ergebnis


def pruefen(roh: dict, eintraege: dict) -> tuple[list[dict], list[str]]:
    """Je Wert eine Zeile ohne Renditen. Rueckgabe: (Zeilen, Probleme)."""
    tage = dn.nyse_tage(u.KURSE_FRUEHESTENS - dt.timedelta(days=800), u.HOLDOUT_AB - dt.timedelta(days=1))
    zeilen, probleme = [], []
    for w in u.ALLE_WERTE:
        zeile = {"wert": w, "art": u.ART.get(w, "markt"), "abruf": "", "quelle": ""}
        if w not in roh:
            zeile["zustand"] = "fehlt im Archiv"
            probleme.append(f"{w}: fehlt im Archiv")
            zeilen.append(zeile)
            continue
        tab, quelle = roh[w]
        zeile["abruf"] = (eintraege.get(w) or {}).get("abruf_utc", "")
        zeile["quelle"] = quelle
        try:
            zeile.update(dn.pruefen_wert(w, dn.abschneiden(tab), quelle, tage, ist_etf=w in u.ETFS))
            zeile["zustand"] = "ok"
        except dn.DatenFehler as fehler:
            zeile["zustand"] = str(fehler)
            probleme.append(str(fehler))
        zeilen.append(zeile)
    return zeilen, probleme


def bericht_text(zeilen: list[dict], probleme: list[str], geholt: dict, heute: str) -> str:
    z = ["# Argos v1: Datencheck", "", f"Stand {heute}. Gezählt nur vor dem {u.HOLDOUT_AB:%d.%m.%Y}. "
         "Es wurden keine Renditen gerechnet.", "",
         f"Ergebnis: {'alles brauchbar' if not probleme else f'{len(probleme)} Problem(e)'}.", ""]
    if geholt:
        z += ["Geholt: " + ", ".join(f"{w} ({t})" for w, t in geholt.items()) + ".", ""]
    z += ["| Wert | Art | Quelle | Abruf (UTC) | erster Kurs | Tage | fehlende NYSE-Tage | Dividenden | Splits | Zustand |",
          "|---|---|---|---|---|---:|---:|---:|---:|---|"]
    for r in zeilen:
        z.append(f"| {r['wert']} | {r['art']} | {r['quelle']} | {r['abruf']} | {r.get('erster_kurs', '')} | "
                 f"{r.get('tage', '')} | {r.get('fehlende_handelstage', '')} | {r.get('dividenden', '')} | "
                 f"{r.get('splits', '')} | {r['zustand']} |")
    if probleme:
        z += ["", "## Probleme", ""] + [f"- {p}" for p in probleme]
    return "\n".join(z) + "\n"


def main(argv=None, ordner=None, laden=None, ausgabe: Path | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m argos_ki daten", description="Datencheck Argos v1 (ohne Renditen)")
    ap.add_argument("--holen", action="store_true", help="fehlende Werte von Yahoo ins Archiv holen")
    a = ap.parse_args(argv)
    roh, eintraege = dn.aus_archiv(ordner)
    geholt = {}
    if a.holen:
        fehlend = [w for w in u.ALLE_WERTE if w not in roh or roh[w][1] != "yahoo"]
        if fehlend:
            print(f"Hole {len(fehlend)} Werte von Yahoo ...")
            geholt = holen(fehlend, ordner, laden)
            roh, eintraege = dn.aus_archiv(ordner)
    zeilen, probleme = pruefen(roh, eintraege)
    ausgabe = ausgabe or ERGEBNISSE
    ausgabe.mkdir(parents=True, exist_ok=True)
    datei = ausgabe / "datencheck.md"
    datei.write_text(bericht_text(zeilen, probleme, geholt, dt.date.today().isoformat()), encoding="utf-8")
    for p in probleme:
        print("  PROBLEM:", p)
    print(f"{len(u.ALLE_WERTE) - len(probleme)} von {len(u.ALLE_WERTE)} Werten brauchbar. Bericht: {datei}")
    return 0 if not probleme else 1
