"""
Unternehmensanalyse starten: alle Bausteine 61 bis 68 fuer eine Firma, ein Bericht
================================================================================

Beispiele (im Ordner trading_ki, .venv aktiv):
    python -m unternehmen.analyse --demo                  # erfundene Demo Corp, ohne Internet
    python -m unternehmen.analyse AAPL                    # echte SEC-Daten (SEC_USER_AGENT noetig)
    python -m unternehmen.analyse MSFT --stand 2024-06-30 # so, wie man es am 30.06.2024 wissen konnte
    python -m unternehmen.analyse AAPL --ohne-insider --ohne-guidance   # schneller, weniger Abrufe

Der Bericht erscheint im Fenster und wird zusaetzlich gespeichert:
    unternehmen/berichte/<TICKER>_bericht.txt
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from . import demo_daten, edgar
from . import ereignisse as er
from . import filing_vergleich as fv
from . import fundamental_warnungen as fw
from . import fundamentaldaten as fd
from . import guidance as gd
from . import insider as ins
from . import meldungen as ml
from . import ueberraschung as ue
from .hinweise import sortiert

BERICHT_ORDNER = Path(__file__).parent / "berichte"


def _mio(x) -> str:
    return "-" if pd.isna(x) else f"{x / 1e6:,.0f}"


def _tabelle_text(df: pd.DataFrame) -> str:
    with pd.option_context("display.width", 160, "display.max_columns", 20, "display.max_colwidth", 60):
        return df.to_string()


def analysiere(client: edgar.SecClient, ticker: str, stand=None, insider: bool = True,
               guidance: bool = True, konsens_datei: Path | None = None) -> dict:
    """Fuehrt alle Bausteine aus und gibt die Ergebnisse als Woerterbuch zurueck."""
    cik = client.cik_von(ticker)
    sub = client.submissions(cik)
    liste = ml.meldungsliste(sub)
    if stand is not None:
        liste = liste[liste["verfuegbar_ab"] <= pd.Timestamp(stand)]
    fakten = fd.fakten_tabelle(client.companyfacts(cik), ml.zeitpunkte_je_accession(liste))
    tabelle = fd.quartalstabelle(fakten, stand=stand, fassung="letzt")
    if tabelle.empty:
        raise edgar.SecFehler(f"Keine Abschlusszahlen fuer {ticker} gefunden (meldet die Firma 10-Q/10-K?).")

    hinweise = (fv.hinweise(tabelle, fakten, stand) + fw.margen_hinweise(tabelle)
                + fw.schulden_hinweise(tabelle) + fw.investitions_hinweise(tabelle)
                + er.ereignis_hinweise(liste, stand))
    konsens = ue.lade_konsens(konsens_datei or ue.KONSENS_DATEI, ticker)
    ueb = ue.ueberraschungen(tabelle, liste, konsens)
    hinweise += ue.ueberraschung_hinweise(ueb)

    stichtag = pd.Timestamp(stand) if stand is not None else liste["verfuegbar_ab"].max()
    tx = pd.DataFrame()
    if insider:
        tx = ins.insider_transaktionen(client, cik, liste, ab=stichtag - pd.Timedelta(days=365))
        hinweise += ins.insider_hinweise(tx, stand=stichtag)
    aend = pd.DataFrame()
    if guidance:
        texte = gd.lade_texte(client, cik, liste, ab=stichtag - pd.Timedelta(days=540))
        aend = gd.aenderungen(gd.guidance_tabelle(texte))
        hinweise += gd.guidance_hinweise(aend, stand=stichtag)

    return dict(ticker=ticker.upper(), cik=cik, name=sub.get("name", ""), stand=stichtag,
                meldungen=liste, fakten=fakten, tabelle=tabelle, hinweise=sortiert(hinweise),
                vergleich=fv.vergleich(tabelle), margen=fw.margen(tabelle), schulden=fw.schulden(tabelle),
                tilgung=fw.tilgungsplan(tabelle), investitionen=fw.investitionen(tabelle),
                ereignisse=er.ereignisse_8k(liste, ab=stichtag - pd.Timedelta(days=365), min_gewicht=1),
                ueberraschungen=ueb, insider=tx, guidance=aend)


def bericht(e: dict) -> str:
    t = e["tabelle"]
    q = t.index.max()
    z = []
    z.append(f"UNTERNEHMENSANALYSE {e['ticker']} - {e['name']} (CIK {e['cik']})")
    z.append(f"Datenstand: {e['stand']:%Y-%m-%d}   letztes Quartal: {q:%Y-%m-%d}   "
             f"bekannt ab: {t.loc[q, 'bekannt_ab']:%Y-%m-%d}")
    z.append("Quelle: SEC EDGAR (XBRL, Meldungen). Keine Anlageberatung, keine Kauf-/Verkaufssignale.")
    z.append("")
    z.append("=== Befunde (wichtigste zuerst) ===")
    z += [f"  {h}" for h in e["hinweise"]] or ["  keine"]
    z.append("")
    z.append("=== 61 Kernzahlen im Vergleich (Mio. USD; Margen in %) ===")
    v = e["vergleich"].copy()
    for s in ("aktuell", "vorquartal", "vorjahr"):
        v[s] = [f"{w:,.1f}" if art == "Marge in %" else (f"{w:,.2f}" if k == "eps_verwaessert" else _mio(w))
                for k, w, art in zip(v.index, v[s], v["art"])]
    v["veraenderung"] = [("-" if pd.isna(w) else f"{w:+.1f} Pp." if art == "Marge in %" else f"{w:+.1%}")
                         for w, art in zip(e["vergleich"]["veraenderung"], v["art"])]
    v["auffaellig"] = v["auffaellig"].map({True: "!", False: ""})
    z.append(_tabelle_text(v[["aktuell", "vorquartal", "vorjahr", "veraenderung", "basis", "auffaellig", "hinweis"]]))
    z.append("")
    z.append("=== 67 Margen (letzte 6 Quartale, %) ===")
    m = e["margen"][["brutto_marge", "operativ_marge", "netto_marge", "operativ_marge_ttm",
                     "operativ_marge_ttm_vj_pp"]].tail(6)
    z.append(_tabelle_text(m.round(1)))
    z.append("")
    z.append("=== 66 Schulden (letzte 4 Quartale) ===")
    s = e["schulden"][["zinsdeckung", "netto_zu_ebitda", "liquiditaet_1", "deckung_12m", "altman_z"]].tail(4)
    z.append(_tabelle_text(s.round(2)))
    if len(e["tilgung"]):
        z.append("Tilgungsplan laut letztem Jahresbericht (Mio. USD): "
                 + ", ".join(f"{k.replace('tilgung_', '')} {_mio(w)}" for k, w in e["tilgung"].items()))
    z.append("")
    z.append("=== 68 Investitionen (letzte 4 Quartale) ===")
    i = e["investitionen"][["capex_quote", "capex_zu_abschr", "free_cashflow_ttm", "fcf_marge"]].tail(4).copy()
    i["free_cashflow_ttm"] = i["free_cashflow_ttm"].map(_mio)
    z.append(_tabelle_text(i.round(3)))
    z.append("")
    z.append("=== 62 Ueberraschungen (letzte 6 Quartale) ===")
    u = e["ueberraschungen"]
    spalten = [c for c in ("eps", "eps_vorjahr", "sue_eps", "sue_umsatz", "ueberraschung_eps",
                           "bekanntgabe", "verfuegbar_ab") if c in u]
    z.append(_tabelle_text(u[spalten].tail(6).round({c: 2 for c in spalten if c not in ("bekanntgabe", "verfuegbar_ab")})))
    z.append("")
    z.append("=== 64 Ereignisse aus 8-K (letzte 12 Monate, ohne Anhaenge) ===")
    ev = e["ereignisse"]
    z.append(_tabelle_text(ev[["verfuegbar_ab", "item", "beschreibung", "gewicht"]].head(25)) if len(ev) else "  keine")
    z.append("")
    z.append("=== 65 Insider (letzte 12 Monate) ===")
    tx = e["insider"]
    if len(tx):
        a = ins.auswertung(tx, stand=e["stand"], tage=365)
        z.append(f"  Boersenkaeufe: {a['kaufwert'] / 1e6:,.2f} Mio. USD von {a['kaeufer']} Insidern; "
                 f"Verkaeufe ohne Plan: {a['verkaufswert'] / 1e6:,.2f} Mio. USD; "
                 f"Planverkaeufe (10b5-1): {a['verkaufswert_plan'] / 1e6:,.2f} Mio. USD")
        wichtig = tx[tx["code"].isin(["P", "S"])][["verfuegbar_ab", "name", "rolle", "art", "stueck", "preis",
                                                   "plan_10b5_1"]].tail(15)
        z.append(_tabelle_text(wichtig) if len(wichtig) else "  keine Boersenkaeufe oder -verkaeufe")
    else:
        z.append("  nicht abgefragt oder keine Meldungen")
    z.append("")
    z.append("=== 63 Prognosen (Guidance) aus Pressemitteilungen ===")
    g = e["guidance"]
    if len(g):
        g = g.copy()
        g["von"] = [f"{w:,.2f}" if k == "eps" or k.endswith("marge") else _mio(w) for w, k in zip(g["von"], g["kennzahl"])]
        g["bis"] = [f"{w:,.2f}" if k == "eps" or k.endswith("marge") else _mio(w) for w, k in zip(g["bis"], g["kennzahl"])]
        z.append(_tabelle_text(g[["verfuegbar_ab", "kennzahl", "zeitraum", "von", "bis", "richtung"]].tail(12)))
        z.append("  Hinweis: automatisch aus dem Text gelesen. Originalsatz steht in der Spalte 'satz'; bitte stichprobenartig pruefen.")
    else:
        z.append("  keine erkannt (oder nicht abgefragt)")
    return "\n".join(z)


def main(argv=None):
    p = argparse.ArgumentParser(description="Unternehmensanalyse mit SEC-Daten (Kategorie G)")
    p.add_argument("ticker", nargs="?", help="z. B. AAPL (nur US-Firmen, die bei der SEC melden)")
    p.add_argument("--demo", action="store_true", help="erfundene Demo Corp, ohne Internet")
    p.add_argument("--stand", help="Datenstand JJJJ-MM-TT: nur, was damals bekannt war")
    p.add_argument("--ohne-insider", action="store_true", help="Form 4 nicht laden (spart viele Abrufe)")
    p.add_argument("--ohne-guidance", action="store_true", help="Pressemitteilungen nicht laden")
    a = p.parse_args(argv)
    if not a.demo and not a.ticker:
        p.error("Ticker angeben oder --demo")

    if a.demo:
        import os
        os.environ.setdefault(edgar.UMGEBUNGSVARIABLE, "Argos-Demo demo@example.com")  # nur fuer den Demo-Abruf
        client = edgar.SecClient(None, abruf=demo_daten.demo_abruf)
        ticker = demo_daten.TICKER
    else:
        client = edgar.SecClient()
        ticker = a.ticker
    try:
        e = analysiere(client, ticker, a.stand, insider=not a.ohne_insider, guidance=not a.ohne_guidance)
    except edgar.SecFehler as fehler:
        print(f"FEHLER: {fehler}", file=sys.stderr)
        return 1
    text = bericht(e)
    print(text)
    BERICHT_ORDNER.mkdir(exist_ok=True)
    datei = BERICHT_ORDNER / f"{e['ticker']}_bericht.txt"
    datei.write_text(text, encoding="utf-8")
    print(f"\nGespeichert: {datei}  ({client.anfragen} Abrufe bei der SEC)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
