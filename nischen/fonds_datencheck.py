"""
Datencheck fuer die Nischen-Frage "Abschlaege bei geschlossenen Fonds" (Schritt 0)
=================================================================================

Ein geschlossener Fonds hat zwei Preise: den Boersenkurs und den Wert seines Inhalts je Anteil (Fondswert, NAV).
Der Boersenkurs liegt oft darunter (Abschlag). Bevor daraus eine Regel wird, schaut dieses Programm nur nach,
OB es die Daten dafuer kostenlos gibt. Es beantwortet drei Fragen:

  1. Fuer wie viele Fonds der festen Liste liefert Yahoo Boersenkurse?
  2. Fuer wie viele liefert Yahoo auch den Fondswert? Yahoo fuehrt ihn meist unter X + Kuerzel + X
     (PDI -> XPDIX). Das ist eine Vermutung, genau die wird hier geprueft.
  3. Wie weit reichen beide Reihen zurueck, und wie viele gemeinsame Tage gibt es?

Es rechnet KEINE Renditen und KEINE Abschlaege. Gezaehlt werden nur Tage. Nichts nach dem 31.12.2022 wird
abgefragt (dort beginnt, wie bei den anderen Nischen-Studien, der Holdout).

Bekannte Schwaeche, die der Check nicht behebt: Die Liste enthaelt Fonds, die es heute gibt oder bis vor
Kurzem gab. Aufgeloeste Fonds fehlen weitgehend. Das steht im Bericht und gehoert spaeter in den Entwurf.

Start (im Projektordner):
    python -m nischen.fonds_datencheck          echte Daten von Yahoo, einige Minuten
    python -m nischen.fonds_datencheck --demo   kuenstliche Daten, nichts aus dem Netz

Ergebnis: nischen/ergebnisse/fonds_datencheck.md
"""
from __future__ import annotations

import argparse
import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd

ORDNER = Path(__file__).resolve().parent
ERGEBNISSE = ORDNER / "ergebnisse"

VON = dt.date(2005, 1, 1)
BIS = dt.date(2022, 12, 31)                       # danach Holdout: wird nie abgefragt
JAHRE_MINDESTENS = 10                             # so viele Jahre gemeinsame Daten gelten als "lang genug"
TAGE_JE_JAHR = 252

# Feste Liste, aus dem Gedaechtnis zusammengestellt (Aktien-, Anleihe-, Kommunal-, Laender- und Branchenfonds).
# Nicht nach Erfolg ausgesucht. Kuerzel, die es nicht (mehr) gibt, zeigt der Check als "ohne Kurse".
KANDIDATEN = tuple(sorted(set("""
ADX GAM CET USA ASG GDV GAB GUT GGT BST BDJ BME BGY BOE CII BGR BUI ETG ETV ETY EXG ETW ETB EOS EOI EVT NFJ
JPC JQC JFR NZF NEA NAD NVG NUV PDI PTY PCN PFL PFN PHK RNP RQI RFI UTF UTG DNP HTD PDT HPI HPS HPF FFC FLC
DSL DBL EVV EFR EFT FRA BGT VVR AWF GHY HYT HIO EMD EDD TEI MSD CHI CHY CSQ CHW CGO AOD AGD IGR NRO RVT RMT
MXF IFN CAF JEQ JOF TWN CHN SWZ TDF AEF FAX IAF FCO CEE MMU MUI MQY MYI MVF BBN GOF KYN TYG NML CEM FEN SRV
GGN GNT BCX ASA PEO STK KTF LEO VKQ VGM IIM VMO IQI OIA PML PMF PMX PCQ BFK BLE MHD BTT NXP NAC NKX PPT PIM
MIN MGF MCR MMT CXE VBF VLT HIX TY GF KF
""".split())))


def nav_symbol(ticker: str) -> str:
    """Yahoo fuehrt den Fondswert meist als X + Kuerzel + X."""
    return f"X{ticker}X"


def yahoo_laden(symbol: str, von: dt.date, bis: dt.date) -> pd.DataFrame:
    """Unbereinigte Tagesdaten: Spalten Close und Volume, Index Datum. Leer, wenn Yahoo nichts hat."""
    if bis > BIS:
        raise ValueError("Holdout: Nach dem 31.12.2022 wird nichts abgefragt.")
    import yfinance as yf
    roh = yf.download(symbol, start=str(von), end=str(bis + dt.timedelta(days=1)), auto_adjust=False,
                      progress=False, threads=False)
    if roh is None or roh.empty:
        return pd.DataFrame(columns=["Close", "Volume"])
    if isinstance(roh.columns, pd.MultiIndex):
        roh.columns = roh.columns.get_level_values(0)
    return roh[["Close", "Volume"]].dropna(subset=["Close"])


def fonds_pruefen(laden, ticker: str) -> dict:
    """Zaehlt nur Tage. Der Kurs selbst wird nur fuer den mittleren Tagesumsatz in Dollar angefasst."""
    e = {"ticker": ticker, "kurs_tage": 0, "nav_tage": 0, "gemeinsam": 0, "von": None, "bis": None,
         "umsatz": None, "fehler": ""}
    try:
        kurs = laden(ticker, VON, BIS)
        nav = laden(nav_symbol(ticker), VON, BIS)
    except ValueError:
        raise
    except Exception as fehler:                                       # noqa: BLE001 - jeder Fonds darf scheitern
        return dict(e, fehler=(str(fehler).splitlines() or [type(fehler).__name__])[0][:120])
    e["kurs_tage"], e["nav_tage"] = int(len(kurs)), int(len(nav))
    if len(kurs):
        e["umsatz"] = float(np.median(kurs["Close"].astype(float) * kurs["Volume"].astype(float)))
    tage = kurs.index.intersection(nav.index)
    if len(tage):
        e.update(gemeinsam=int(len(tage)), von=tage.min().date(), bis=tage.max().date())
    return e


def zusammenfassung(zeilen: list[dict]) -> dict:
    lang = [z for z in zeilen if z["gemeinsam"] >= JAHRE_MINDESTENS * TAGE_JE_JAHR]
    start = pd.Series([z["von"].year for z in zeilen if z["von"]], dtype="int64")
    return {"fonds": len(zeilen), "mit_kurs": sum(z["kurs_tage"] > 0 for z in zeilen),
            "mit_nav": sum(z["nav_tage"] > 0 for z in zeilen), "mit_beidem": sum(z["gemeinsam"] > 0 for z in zeilen),
            "lang_genug": len(lang), "fehler": sum(bool(z["fehler"]) for z in zeilen),
            "erster_fehler": next((z["fehler"] for z in zeilen if z["fehler"]), ""),
            "start_bis_2010": int((start <= 2010).sum()), "start_bis_2015": int((start <= 2015).sum()),
            "umsatz_median_lang": float(np.median([z["umsatz"] for z in lang])) if lang else None}


def bericht_text(zeilen: list[dict], kuenstlich: bool) -> str:
    s = zusammenfassung(zeilen)
    t = ["# Datencheck: Abschläge bei geschlossenen Fonds" + ("  (KÜNSTLICHE DATEN)" if kuenstlich else ""), "",
         f"Abgefragt {VON} bis {BIS}. Keine Renditen, keine Abschläge, nur gezählte Tage.", "",
         f"- Fonds in der Liste: {s['fonds']}",
         f"- mit Börsenkursen: {s['mit_kurs']}",
         f"- mit Fondswert (X + Kürzel + X): {s['mit_nav']}",
         f"- mit beidem am selben Tag: {s['mit_beidem']}",
         f"- davon mit mindestens {JAHRE_MINDESTENS} Jahren gemeinsamer Daten: {s['lang_genug']}",
         f"- gemeinsame Daten beginnen bis 2010: {s['start_bis_2010']}, bis 2015: {s['start_bis_2015']}",
         f"- Abfragefehler: {s['fehler']}" + (f" (erster: {s['erster_fehler']})" if s["erster_fehler"] else "")]
    if s["umsatz_median_lang"] is not None:
        t.append(f"- mittlerer Tagesumsatz der Fonds mit langen Daten (Median): {s['umsatz_median_lang'] / 1e6:.2f} Mio. USD")
    t += ["", "Schwäche: Aufgelöste Fonds fehlen in der Liste weitgehend.", "",
          "| Fonds | Kurstage | Fondswert-Tage | gemeinsam | von | bis |", "|---|---:|---:|---:|---|---|"]
    t += [f"| {z['ticker']} | {z['kurs_tage']} | {z['nav_tage']} | {z['gemeinsam']} | {z['von'] or ''} | {z['bis'] or ''} |"
          for z in zeilen]
    return "\n".join(t) + "\n"


def demo_laden(symbol: str, von: dt.date, bis: dt.date) -> pd.DataFrame:
    """Kuenstlich: Jeder vierte Fonds hat keinen Fondswert, jeder fuenfte beginnt erst 2016."""
    kern = symbol[1:-1] if len(symbol) > 3 and symbol.startswith("X") and symbol.endswith("X") else symbol
    nr = sum(ord(c) for c in kern)
    if symbol != kern and nr % 4 == 0:
        return pd.DataFrame(columns=["Close", "Volume"])
    tage = pd.bdate_range(dt.date(2016, 1, 4) if nr % 5 == 0 else von, bis)
    w = np.random.default_rng(nr + (symbol != kern))
    return pd.DataFrame({"Close": 10 + w.random(len(tage)), "Volume": 50_000.0}, index=tage)


def main(argv=None, laden=None) -> int:
    ap = argparse.ArgumentParser(description="Datencheck geschlossene Fonds (keine Renditen)")
    ap.add_argument("--demo", action="store_true", help="künstliche Daten, nichts aus dem Netz")
    ap.add_argument("--ausgabe", default=str(ERGEBNISSE))
    a = ap.parse_args(argv)
    laden = laden or (demo_laden if a.demo else yahoo_laden)
    zeilen = []
    for nr, ticker in enumerate(KANDIDATEN, 1):
        zeilen.append(fonds_pruefen(laden, ticker))
        if nr % 20 == 0:
            print(f"  {nr} von {len(KANDIDATEN)} Fonds geprüft")
    s = zusammenfassung(zeilen)
    ausgabe = Path(a.ausgabe)
    ausgabe.mkdir(parents=True, exist_ok=True)
    datei = ausgabe / ("fonds_datencheck_demo.md" if a.demo else "fonds_datencheck.md")
    datei.write_text(bericht_text(zeilen, a.demo), encoding="utf-8")
    print(f"Fonds mit Kursen: {s['mit_kurs']} von {s['fonds']}, mit Fondswert: {s['mit_nav']}, "
          f"mit mindestens {JAHRE_MINDESTENS} Jahren gemeinsam: {s['lang_genug']}")
    print(f"Bericht: {datei}")
    print("Es wurden keine Renditen und keine Abschläge gerechnet.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
