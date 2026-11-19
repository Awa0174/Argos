"""
Fundamentale Warnzeichen aus den Abschlusszahlen
================================================

  67  Margin Deterioration Detector   margen(), margen_hinweise()
  66  Debt Distress Analyzer          schulden(), tilgungsplan(), schulden_hinweise()
  68  Capital Expenditure Tracker     investitionen(), investitions_rueckblick(), investitions_hinweise()

Alle Funktionen bekommen die Quartalstabelle aus fundamentaldaten.quartalstabelle().
Wer sie mit stand=... erzeugt, bekommt die Kennzahlen so, wie man sie damals kannte.

Wichtig fuer Einsteiger: Das sind WARNZEICHEN, keine Kauf- oder Verkaufssignale. Ob sie
im Kurs schon drinstecken, muss erst die Validierung zeigen (siehe ANLEITUNG_VALIDIERUNG.md).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .fundamentaldaten import ttm, vorjahr
from .hinweise import Hinweis


def _spalte(t: pd.DataFrame, name: str) -> pd.Series:
    return t[name] if name in t else pd.Series(np.nan, index=t.index)


def _teilen(a: pd.Series, b: pd.Series) -> pd.Series:
    return a / b.where(b != 0)


# ===========================================================================
# 67  Margen
# ===========================================================================
def margen(t: pd.DataFrame) -> pd.DataFrame:
    """Margen in Prozent je Quartal und ueber die letzten 12 Monate (ttm), dazu die
    Veraenderung zum Vorjahr in Prozentpunkten (Pp.).

    Warum ttm? Einzelquartale schwanken (Saison, Einmaleffekte). Die 12-Monats-Marge
    zeigt den Trend; die Quartalsmarge gegen das Vorjahresquartal zeigt den neuesten Stand.
    """
    umsatz = _spalte(t, "umsatz")
    out = pd.DataFrame(index=t.index)
    for name, zaehler in (("brutto", "bruttogewinn"), ("operativ", "operatives_ergebnis"),
                          ("netto", "nettogewinn")):
        z = _spalte(t, zaehler)
        q = 100 * _teilen(z, umsatz)
        m12 = 100 * _teilen(ttm(z), ttm(umsatz))
        out[f"{name}_marge"] = q
        out[f"{name}_marge_vj_pp"] = q - vorjahr(q).reindex(t.index)
        out[f"{name}_marge_ttm"] = m12
        out[f"{name}_marge_ttm_vj_pp"] = m12 - vorjahr(m12).reindex(t.index)
    # Wie ungewoehnlich ist die aktuelle Veraenderung fuer DIESE Firma? (z-Wert gegen die
    # eigenen letzten 12 Quartale; nur vergangene Werte, kein Blick nach vorn)
    d = out["operativ_marge_vj_pp"]
    mittel = d.shift(1).rolling(12, min_periods=6).mean()
    streu = d.shift(1).rolling(12, min_periods=6).std()
    out["operativ_marge_z"] = (d - mittel) / streu.where(streu > 0)
    return out


def margen_hinweise(t: pd.DataFrame, grenze_pp: float = 2.0) -> list[Hinweis]:
    m = margen(t).dropna(how="all")
    if m.empty:
        return []
    q, z = m.index[-1], m.iloc[-1]
    out = []
    d12 = z["operativ_marge_ttm_vj_pp"]
    if pd.notna(d12) and d12 <= -grenze_pp:
        stufe = "ernst" if d12 <= -3 * grenze_pp else "warnung"
        out.append(Hinweis(67, stufe, f"Operative Marge (12 Monate) {z['operativ_marge_ttm']:.1f} %, "
                                      f"{d12:+.1f} Pp. gegen Vorjahr", q, d12))
    # Serie: wie viele Quartale in Folge liegt die operative Marge unter dem Vorjahresquartal?
    serie = 0
    for wert in m["operativ_marge_vj_pp"].iloc[::-1]:
        if pd.notna(wert) and wert < 0:
            serie += 1
        else:
            break
    if serie >= 3:
        out.append(Hinweis(67, "warnung", f"Operative Marge {serie} Quartale in Folge unter Vorjahr", q, serie))
    # Bruttomarge sinkt, obwohl der Umsatz waechst -> Preisdruck oder steigende Einkaufskosten
    wachstum = _teilen(_spalte(t, "umsatz"), vorjahr(_spalte(t, "umsatz")).reindex(t.index)) - 1
    if pd.notna(z["brutto_marge_vj_pp"]) and z["brutto_marge_vj_pp"] <= -grenze_pp and wachstum.iloc[-1] > 0:
        out.append(Hinweis(67, "warnung", f"Bruttomarge {z['brutto_marge_vj_pp']:+.1f} Pp. trotz "
                                          f"Umsatzwachstum {wachstum.iloc[-1]:+.0%}: Preisdruck oder Kostenanstieg?",
                           q, z["brutto_marge_vj_pp"]))
    if pd.notna(z["operativ_marge_z"]) and z["operativ_marge_z"] <= -2:
        out.append(Hinweis(67, "beobachten", f"Margenrueckgang ungewoehnlich stark fuer diese Firma "
                                             f"(z = {z['operativ_marge_z']:.1f})", q, z["operativ_marge_z"]))
    return out


# ===========================================================================
# 66  Schulden
# ===========================================================================
def altman_z_buch(t: pd.DataFrame) -> pd.Series:
    """Altman Z''-Score (Variante fuer Nicht-Industriefirmen, nur Bilanzzahlen, kein Aktienkurs):
         Z'' = 6,56 X1 + 3,26 X2 + 6,72 X3 + 1,05 X4
         X1 = Working Capital / Bilanzsumme      X2 = Gewinnruecklagen / Bilanzsumme
         X3 = EBIT (12 Monate) / Bilanzsumme     X4 = Eigenkapital / Verbindlichkeiten
       ueber 2,6 sicher, 1,1 bis 2,6 Grauzone, unter 1,1 gefaehrdet.
    Fuer Banken und Versicherungen ist der Wert NICHT aussagekraeftig."""
    bilanz = _spalte(t, "bilanzsumme")
    x1 = _teilen(_spalte(t, "umlaufvermoegen") - _spalte(t, "kurzfr_verbindlichkeiten"), bilanz)
    x2 = _teilen(_spalte(t, "gewinnruecklagen"), bilanz)
    x3 = _teilen(ttm(_spalte(t, "operatives_ergebnis")), bilanz)
    x4 = _teilen(_spalte(t, "eigenkapital"), _spalte(t, "verbindlichkeiten"))
    return 6.56 * x1 + 3.26 * x2 + 6.72 * x3 + 1.05 * x4


def schulden(t: pd.DataFrame) -> pd.DataFrame:
    """Verschuldungskennzahlen je Quartal.

    zinsdeckung        EBIT / Zinsaufwand (12 Monate). Unter 1,5: Gewinn deckt die Zinsen kaum.
    netto_zu_ebitda    (Finanzschulden - Kasse - kurzfristige Wertpapiere) / EBITDA (12 Monate):
                       "In wie vielen Jahren koennte die Firma ihre Schulden aus dem Gewinn tilgen?"
    liquiditaet_1      Umlaufvermoegen / kurzfristige Verbindlichkeiten (Current Ratio)
    deckung_12m        (Kasse + Wertpapiere + operativer Cashflow 12 M.) / in 12 Monaten faellige
                       Finanzschulden. Unter 1: Die Firma muss sich neues Geld besorgen.
    altman_z           siehe altman_z_buch()
    """
    ebit = ttm(_spalte(t, "operatives_ergebnis"))
    ebitda = ebit + ttm(_spalte(t, "abschreibungen"))
    zins = ttm(_spalte(t, "zinsaufwand"))
    liquide = _spalte(t, "kasse").fillna(0) + _spalte(t, "wertpapiere_kurzfristig").fillna(0)
    netto = _spalte(t, "finanzschulden") - liquide
    faellig = _spalte(t, "schulden_faellig_12m").fillna(0) + _spalte(t, "kurzfr_kredite").fillna(0)
    out = pd.DataFrame(index=t.index)
    out["ebit_ttm"] = ebit
    out["ebitda_ttm"] = ebitda
    out["zinsaufwand_ttm"] = zins
    out["zinsdeckung"] = _teilen(ebit, zins)
    out["nettoschulden"] = netto
    out["netto_zu_ebitda"] = _teilen(netto, ebitda.where(ebitda > 0))
    out["liquiditaet_1"] = _teilen(_spalte(t, "umlaufvermoegen"), _spalte(t, "kurzfr_verbindlichkeiten"))
    out["faellig_12m"] = faellig
    out["deckung_12m"] = _teilen(liquide + ttm(_spalte(t, "operativer_cashflow")).fillna(0),
                                 faellig.where(faellig > 0))
    out["altman_z"] = altman_z_buch(t)
    return out


def tilgungsplan(t: pd.DataFrame) -> pd.Series:
    """Tilgungen laut letztem Jahresbericht: Jahr 1 bis 5 und spaeter (in USD)."""
    spalten = [c for c in ("tilgung_jahr1", "tilgung_jahr2", "tilgung_jahr3", "tilgung_jahr4",
                           "tilgung_jahr5", "tilgung_spaeter") if c in t]
    if not spalten:
        return pd.Series(dtype=float)
    plan = t[spalten].dropna(how="all")
    return plan.iloc[-1] if len(plan) else pd.Series(dtype=float)


def schulden_hinweise(t: pd.DataFrame) -> list[Hinweis]:
    s = schulden(t)
    s = s[s[["zinsdeckung", "netto_zu_ebitda", "altman_z", "deckung_12m"]].notna().any(axis=1)]
    if s.empty:
        return []
    q, z = s.index[-1], s.iloc[-1]
    out = []
    zd = z["zinsdeckung"]
    if pd.notna(zd):
        if zd < 1.5:
            out.append(Hinweis(66, "ernst", f"Zinsdeckung nur {zd:.1f}x: Gewinn deckt die Zinsen kaum", q, zd))
        elif zd < 3:
            out.append(Hinweis(66, "warnung", f"Zinsdeckung {zd:.1f}x (unter 3x)", q, zd))
        vj = vorjahr(s["zinsdeckung"]).get(q, np.nan)
        if pd.notna(vj) and vj > 0 and zd < 0.6 * vj:
            out.append(Hinweis(66, "beobachten", f"Zinsdeckung faellt: {vj:.1f}x -> {zd:.1f}x in einem Jahr", q, zd))
    ne = z["netto_zu_ebitda"]
    if pd.notna(ne) and ne > 3:
        out.append(Hinweis(66, "ernst" if ne > 4 else "warnung",
                           f"Nettoschulden = {ne:.1f} x EBITDA", q, ne))
    dk = z["deckung_12m"]
    if pd.notna(dk) and dk < 1:
        out.append(Hinweis(66, "warnung", f"Faellige Schulden (12 Monate) {z['faellig_12m'] / 1e6:,.0f} Mio. USD "
                                          f"nur zu {dk:.1%} durch Kasse und Cashflow gedeckt", q, dk))
    az = z["altman_z"]
    if pd.notna(az):
        if az < 1.1:
            out.append(Hinweis(66, "ernst", f"Altman Z'' = {az:.2f}: Gefahrenzone (unter 1,1)", q, az))
        elif az < 2.6:
            out.append(Hinweis(66, "beobachten", f"Altman Z'' = {az:.2f}: Grauzone (1,1 bis 2,6)", q, az))
    sch = _spalte(t, "finanzschulden").dropna()
    if len(sch) >= 5:
        vj = vorjahr(sch).iloc[-1]
        if pd.notna(vj) and vj > 0 and sch.iloc[-1] / vj - 1 > 0.5:
            out.append(Hinweis(66, "warnung", f"Finanzschulden +{sch.iloc[-1] / vj - 1:.0%} in einem Jahr",
                               sch.index[-1], sch.iloc[-1] / vj - 1))
    return out


# ===========================================================================
# 68  Investitionen (Capex)
# ===========================================================================
def investitionen(t: pd.DataFrame) -> pd.DataFrame:
    """capex_quote        Investitionen / Umsatz (12 Monate): wie kapitalintensiv?
    capex_zu_abschr       Investitionen / Abschreibungen: ueber 1 = Ausbau, unter 1 = Substanz schrumpft
    free_cashflow_ttm     operativer Cashflow - Investitionen (12 Monate)
    fcf_marge             Free Cashflow / Umsatz"""
    capex = ttm(_spalte(t, "capex").abs())       # Auszahlungen sind positiv gemeldet; zur Sicherheit abs()
    umsatz = ttm(_spalte(t, "umsatz"))
    abschr = ttm(_spalte(t, "abschreibungen"))
    ocf = ttm(_spalte(t, "operativer_cashflow"))
    out = pd.DataFrame(index=t.index)
    out["capex_ttm"] = capex
    out["umsatz_ttm"] = umsatz
    out["capex_quote"] = _teilen(capex, umsatz)
    out["capex_zu_abschr"] = _teilen(capex, abschr)
    out["free_cashflow_ttm"] = ocf - capex
    out["fcf_marge"] = _teilen(ocf - capex, umsatz)
    return out


def investitions_rueckblick(t: pd.DataFrame, quartale_spaeter: int = 8) -> pd.DataFrame:
    """Haben fruehere Investitionen spaeter Wachstum gebracht?

    Fuer jedes Quartal q: Umsatz (12 M.) 'quartale_spaeter' Quartale danach im Vergleich zu q,
    und 'Mehrumsatz je investiertem Dollar' = Umsatzzuwachs / Summe der Investitionen dazwischen.
    Das ist ein Blick ZURUECK fuer die Analyse (nur Quartale, deren Zukunft schon bekannt ist),
    KEIN Merkmal fuer einen Backtest - dort waere es ein Blick in die Zukunft.
    """
    inv = investitionen(t)
    capex_q = _spalte(t, "capex").abs()
    zeilen = []
    for i in range(len(t) - quartale_spaeter):
        q, spaeter = t.index[i], t.index[i + quartale_spaeter]
        u0, u1 = inv["umsatz_ttm"].iloc[i], inv["umsatz_ttm"].iloc[i + quartale_spaeter]
        summe = capex_q.iloc[i + 1:i + quartale_spaeter + 1].sum(min_count=quartale_spaeter)
        zeilen.append(dict(quartal=q, bis=spaeter, capex_quote=inv["capex_quote"].iloc[i],
                           umsatzwachstum=u1 / u0 - 1 if u0 else np.nan,
                           mehrumsatz_je_dollar=(u1 - u0) / summe if summe else np.nan))
    return pd.DataFrame(zeilen).set_index("quartal") if zeilen else pd.DataFrame()


def investitions_hinweise(t: pd.DataFrame) -> list[Hinweis]:
    inv = investitionen(t).dropna(subset=["capex_quote"])
    if inv.empty:
        return []
    q, z = inv.index[-1], inv.iloc[-1]
    out = []
    frueher = inv["capex_quote"].iloc[:-8] if len(inv) > 8 else pd.Series(dtype=float)
    if len(frueher) and z["capex_quote"] > 1.5 * frueher.iloc[-1]:
        out.append(Hinweis(68, "beobachten", f"Investitionsquote {z['capex_quote']:.1%} statt "
                                             f"{frueher.iloc[-1]:.1%} vor zwei Jahren: Ausbauphase", q, z["capex_quote"]))
    if pd.notna(z["free_cashflow_ttm"]) and z["free_cashflow_ttm"] < 0:
        out.append(Hinweis(68, "warnung", f"Free Cashflow (12 M.) negativ: {z['free_cashflow_ttm'] / 1e6:,.0f} Mio. USD",
                           q, z["free_cashflow_ttm"]))
    if pd.notna(z["capex_zu_abschr"]) and z["capex_zu_abschr"] < 0.8:
        out.append(Hinweis(68, "beobachten", f"Investitionen nur {z['capex_zu_abschr']:.1f}x Abschreibungen: "
                                             "Anlagen werden auf Verschleiss gefahren?", q, z["capex_zu_abschr"]))
    rb = investitions_rueckblick(t).dropna()
    if len(rb):
        letzter = rb.iloc[-1]
        stufe = "beobachten" if letzter["mehrumsatz_je_dollar"] < 0.5 else "info"
        out.append(Hinweis(68, stufe, f"Rueckblick: Investitionen ab {rb.index[-1]:%Y-%m} brachten "
                                      f"{letzter['mehrumsatz_je_dollar']:.2f} USD Mehrumsatz je investiertem USD "
                                      f"(Umsatz {letzter['umsatzwachstum']:+.0%} in 2 Jahren)",
                           letzter["bis"], letzter["mehrumsatz_je_dollar"]))
    return out
