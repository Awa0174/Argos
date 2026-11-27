"""
Datencheck fuer die Nischen-Frage "Rueckkaufangebote, die Kleinstmengen bevorzugen" (Schritt 0)
==============================================================================================

Bietet eine Firma an, eigene Aktien zurueckzukaufen (Meldung SC TO-I bei der SEC), wird meist nur ein Teil
der angebotenen Aktien genommen. Wer weniger als 100 Stueck haelt ("odd lot"), wird dabei oft vollstaendig
bedient. Bevor daraus eine Studie wird, schaut dieses Programm nur nach, OB es genug solche Faelle gibt:

  1. Wie viele Rueckkaufangebote (SC TO-I, ohne Nachtraege) gab es pro Jahr? Quelle: die Quartalslisten der SEC.
  2. In wie vielen davon steht eine Kleinstmengen-Regel? Geprueft an einer festen Zufallsstichprobe, deren
     Meldungstext gelesen wird.
  3. Wie viele davon stammen von Fonds (dort gelten andere Regeln) und wie viele von gewoehnlichen Firmen?

Es rechnet KEINE Renditen und fragt KEINE Kurse ab. Es liest keine Meldung nach dem 31.12.2022.

Start (im Projektordner):
    python -m nischen.rueckkauf_datencheck          echte Daten von der SEC, einige Minuten
    python -m nischen.rueckkauf_datencheck --demo   kuenstliche Daten, nichts aus dem Netz

Ergebnis: nischen/ergebnisse/rueckkauf_datencheck.md
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import numpy as np

ORDNER = Path(__file__).resolve().parent
PROJEKT = ORDNER.parent
if str(PROJEKT) not in sys.path:
    sys.path.insert(0, str(PROJEKT))

ERGEBNISSE = ORDNER / "ergebnisse"
QUARTALE = [(j, q) for j in range(2016, 2023) for q in range(1, 5)]          # bis 2022q4, danach Holdout
LISTE_URL = "https://www.sec.gov/Archives/edgar/full-index/{jahr}/QTR{quartal}/form.idx"
TEXT_URL = "https://www.sec.gov/Archives/{datei}"
FORM = "SC TO-I"
STICHPROBE, SAAT = 150, 0

KLEINSTMENGE = re.compile(r"odd[\s\-]+lots?", re.I)
VORRANG = re.compile(r"odd[\s\-]+lots?[^.]{0,400}?(priority|proration|pro[\s\-]+rat|first|all\s+(of\s+the\s+)?shares)"
                     r"|(priority|proration|pro[\s\-]+rat)[^.]{0,400}?odd[\s\-]+lots?", re.I | re.S)
FONDS = re.compile(r"Investment\s+Company\s+Act\s+of\s+1940|closed[\s\-]+end|interval\s+fund", re.I)


def meldungen_aus_liste(text: str) -> list[dict]:
    """Zeilen der Quartalsliste mit genau der Form SC TO-I: [{firma, cik, tag, datei}]."""
    treffer = []
    for zeile in text.splitlines():
        if not zeile.startswith(FORM + " "):                          # 'SC TO-I/A' (Nachtrag) beginnt anders
            continue
        teile = zeile[len(FORM):].split()
        if len(teile) < 4 or not teile[-1].startswith("edgar/"):
            continue
        treffer.append({"firma": " ".join(teile[:-3]), "cik": teile[-3], "tag": teile[-2], "datei": teile[-1]})
    return treffer


def alle_meldungen(client, melden=print) -> tuple[list[dict], list[dict]]:
    alle, verlauf = [], []
    for jahr, quartal in QUARTALE:
        name = f"{jahr}q{quartal}"
        try:
            roh = client.hole(LISTE_URL.format(jahr=jahr, quartal=quartal), unveraenderlich=True)
            neu = meldungen_aus_liste(roh.decode("latin-1"))
            hinweis = ""
        except Exception as fehler:                                   # noqa: BLE001 - ein Quartal darf scheitern
            neu, hinweis = [], (str(fehler).splitlines() or [type(fehler).__name__])[0][:160]
        alle += neu
        verlauf.append({"quartal": name, "anzahl": len(neu), "hinweis": hinweis})
        melden(f"  {name}: {len(neu)} Rückkaufangebote" + (f"  ({hinweis})" if hinweis else ""))
    return sorted(alle, key=lambda m: (m["tag"], m["datei"])), verlauf


def stichprobe(meldungen: list[dict], anzahl: int = STICHPROBE, saat: int = SAAT) -> list[dict]:
    """Feste Zufallsauswahl, in der Reihenfolge der Meldetage."""
    if len(meldungen) <= anzahl:
        return list(meldungen)
    wahl = sorted(np.random.default_rng(saat).choice(len(meldungen), size=anzahl, replace=False).tolist())
    return [meldungen[i] for i in wahl]


def text_pruefen(text: str) -> dict:
    return {"kleinstmenge": bool(KLEINSTMENGE.search(text)), "vorrang": bool(VORRANG.search(text)),
            "fonds": bool(FONDS.search(text))}


def meldung_pruefen(client, meldung: dict) -> dict:
    e = dict(meldung, kleinstmenge=False, vorrang=False, fonds=False, fehler="")
    try:
        roh = client.hole(TEXT_URL.format(datei=meldung["datei"]), unveraenderlich=True)
    except Exception as fehler:                                       # noqa: BLE001 - jede Meldung darf scheitern
        return dict(e, fehler=(str(fehler).splitlines() or [type(fehler).__name__])[0][:160])
    return dict(e, **text_pruefen(re.sub(r"<[^>]+>", " ", roh.decode("latin-1")).replace("&nbsp;", " ")))


def zusammenfassung(meldungen: list[dict], geprueft: list[dict]) -> dict:
    je_jahr = {}
    for m in meldungen:
        je_jahr[m["tag"][:4]] = je_jahr.get(m["tag"][:4], 0) + 1
    gut = [g for g in geprueft if not g["fehler"]]
    vorrang = [g for g in gut if g["vorrang"]]
    firmen = [g for g in vorrang if not g["fonds"]]
    jahre = max(len(je_jahr), 1)
    anteil = len(firmen) / len(gut) if gut else 0.0
    return {"meldungen": len(meldungen), "je_jahr": je_jahr, "geprueft": len(geprueft), "lesbar": len(gut),
            "fehler": len(geprueft) - len(gut), "erster_fehler": next((g["fehler"] for g in geprueft if g["fehler"]), ""),
            "kleinstmenge": sum(g["kleinstmenge"] for g in gut), "vorrang": len(vorrang),
            "vorrang_fonds": len(vorrang) - len(firmen), "vorrang_firmen": len(firmen),
            "hochgerechnet_je_jahr": anteil * len(meldungen) / jahre}


def bericht_text(meldungen: list[dict], geprueft: list[dict], verlauf: list[dict], kuenstlich: bool) -> str:
    s = zusammenfassung(meldungen, geprueft)
    t = ["# Datencheck: Rückkaufangebote, die Kleinstmengen bevorzugen" + ("  (KÜNSTLICHE DATEN)" if kuenstlich else ""),
         "", "Meldungen SC TO-I (ohne Nachträge) 2016 bis 2022. Keine Renditen, keine Kurse.", "",
         f"- Rückkaufangebote insgesamt: {s['meldungen']}",
         "- pro Jahr: " + ", ".join(f"{j}: {n}" for j, n in sorted(s["je_jahr"].items())),
         f"- Stichprobe gelesen: {s['lesbar']} von {s['geprueft']} (Abruffehler: {s['fehler']}"
         + (f", erster: {s['erster_fehler']}" if s["erster_fehler"] else "") + ")",
         f"- davon mit dem Wort für Kleinstmengen (odd lot): {s['kleinstmenge']}",
         f"- davon mit einer Vorrang-Formulierung dazu: {s['vorrang']}",
         f"- davon Fonds: {s['vorrang_fonds']}, gewöhnliche Firmen: {s['vorrang_firmen']}",
         f"- hochgerechnet: etwa {s['hochgerechnet_je_jahr']:.0f} Angebote gewöhnlicher Firmen mit Kleinstmengen-Vorrang pro Jahr",
         ""]
    schlecht = [v for v in verlauf if v["hinweis"]]
    if schlecht:
        t += ["Nicht lesbare Quartalslisten: " + ", ".join(f"{v['quartal']} ({v['hinweis']})" for v in schlecht), ""]
    t += ["Die Vorrang-Formulierung wird nur grob per Textsuche erkannt. Vor einer Studie wird jeder Fall einzeln gelesen.",
          "", "| Tag | Firma | Kleinstmenge | Vorrang | Fonds |", "|---|---|---|---|---|"]
    ja = lambda w: "ja" if w else ""                                  # noqa: E731
    t += [f"| {g['tag']} | {g['firma'][:50]} | {ja(g['kleinstmenge'])} | {ja(g['vorrang'])} | {ja(g['fonds'])} |"
          for g in geprueft if not g["fehler"]]
    return "\n".join(t) + "\n"


class DemoSec:
    """Kuenstliche SEC: 40 Angebote pro Quartal, jedes fuenfte mit Kleinstmengen-Vorrang, jedes dritte ein Fonds."""

    def hole(self, url, unveraenderlich=False):
        if url.endswith("form.idx"):
            jahr, quartal = int(url.split("/")[-3]), int(url.split("/")[-2][3:])
            kopf = "Form Type   Company Name   CIK   Date Filed   File Name\n" + "-" * 60 + "\n"
            zeilen = []
            for i in range(40):
                nr = jahr * 1000 + quartal * 100 + i
                zeilen.append(f"SC TO-I          DEMO FIRMA {nr} INC          {nr}     {jahr}-{quartal * 3:02d}-{i % 27 + 1:02d}"
                              f"  edgar/data/{nr}/0000{nr}-{i % 9}.txt")
                zeilen.append(f"SC TO-I/A        DEMO FIRMA {nr} INC          {nr}     {jahr}-{quartal * 3:02d}-28"
                              f"  edgar/data/{nr}/0000{nr}-a.txt")
            return (kopf + "\n".join(zeilen)).encode("latin-1")
        nr = int(url.split("/")[-2])
        text = "<html>Offer to purchase for cash up to 1,000,000 shares of common stock. "
        if nr % 5 == 0:
            text += "Odd lots: holders of fewer than 100 shares will be accepted first, before any proration. "
        if nr % 3 == 0:
            text += "The Fund is registered under the Investment Company Act of 1940. "
        return (text + "</html>").encode("latin-1")


def main(argv=None, client=None) -> int:
    ap = argparse.ArgumentParser(description="Datencheck Rückkaufangebote (keine Renditen)")
    ap.add_argument("--demo", action="store_true", help="künstliche Daten, nichts aus dem Netz")
    ap.add_argument("--ausgabe", default=str(ERGEBNISSE))
    a = ap.parse_args(argv)
    try:
        if client is None:
            if a.demo:
                client = DemoSec()
            else:
                from unternehmen import edgar
                edgar.user_agent()                                    # ohne Kontaktangabe lehnt die SEC alles ab
                client = edgar.SecClient()
    except RuntimeError as fehler:
        print(fehler)
        return 2
    print("Quartalslisten der SEC lesen ...")
    meldungen, verlauf = alle_meldungen(client)
    auswahl = stichprobe(meldungen)
    print(f"{len(meldungen)} Rückkaufangebote. Stichprobe von {len(auswahl)} Meldungen lesen (einige Minuten) ...")
    geprueft = []
    for nr, m in enumerate(auswahl, 1):
        geprueft.append(meldung_pruefen(client, m))
        if nr % 25 == 0:
            print(f"  {nr} von {len(auswahl)} Meldungen gelesen")
    s = zusammenfassung(meldungen, geprueft)
    ausgabe = Path(a.ausgabe)
    ausgabe.mkdir(parents=True, exist_ok=True)
    datei = ausgabe / ("rueckkauf_datencheck_demo.md" if a.demo else "rueckkauf_datencheck.md")
    datei.write_text(bericht_text(meldungen, geprueft, verlauf, a.demo), encoding="utf-8")
    print(f"Mit Kleinstmengen-Vorrang: {s['vorrang']} von {s['lesbar']} gelesenen, davon gewöhnliche Firmen: "
          f"{s['vorrang_firmen']}. Hochgerechnet etwa {s['hochgerechnet_je_jahr']:.0f} pro Jahr.")
    print(f"Bericht: {datei}")
    print("Es wurden keine Renditen gerechnet und keine Kurse abgefragt.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
