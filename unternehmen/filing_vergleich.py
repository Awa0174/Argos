"""
61  Financial Filing Intelligence: Quartalsbericht mit Vorperioden vergleichen
==========================================================================

Drei Fragen an jeden neuen 10-Q / 10-K:

1. vergleich()       Wie haben sich die Kernzahlen veraendert?
                     GuV und Kapitalfluss gegen das VORJAHRESQUARTAL (Saison faellt heraus),
                     Bilanz gegen das VORQUARTAL (Stichtagswerte haben keine Saison im selben Sinn).
2. neue_posten()     Welche Posten tauchen zum ersten Mal auf (oder fehlen ploetzlich)?
                     Eine neue Zeile "Firmenwertabschreibung" oder "Restrukturierung" sagt oft mehr
                     als jede Prozentzahl.
3. revisionen()      Wurden frueher gemeldete Zahlen nachtraeglich geaendert? Groessere
                     Korrekturen sind ein Warnzeichen fuer die Qualitaet der Buchhaltung.

Alle Funktionen nehmen stand=... wie fundamentaldaten.quartalstabelle(): dann zaehlt nur, was
an diesem Tag bekannt war.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import fundamentaldaten as fd
from .hinweise import Hinweis

# Zeitraumgroessen (Vergleich zum Vorjahresquartal) und Bilanzgroessen (Vergleich zum Vorquartal)
KERN_ZEITRAUM = ["umsatz", "bruttogewinn", "operatives_ergebnis", "nettogewinn", "eps_verwaessert",
                 "operativer_cashflow", "capex"]
KERN_BILANZ = ["kasse", "finanzschulden", "eigenkapital", "umlaufvermoegen", "kurzfr_verbindlichkeiten"]
MARGEN = {"bruttomarge": "bruttogewinn", "operative_marge": "operatives_ergebnis",
          "nettomarge": "nettogewinn"}

SCHWELLE_PROZENT = 0.15        # ab 15 % Veraenderung gilt eine Zahl als auffaellig
SCHWELLE_MARGE_PP = 2.0        # ab 2 Prozentpunkten bei Margen

# Posten, deren erstes Auftauchen fast immer wichtig ist
WARN_KONZEPTE = {
    "GoodwillImpairmentLoss": "Firmenwertabschreibung",
    "ImpairmentOfIntangibleAssetsExcludingGoodwill": "Abschreibung immaterieller Werte",
    "AssetImpairmentCharges": "Wertminderung von Vermoegen",
    "RestructuringCharges": "Restrukturierungskosten",
    "RestructuringAndRelatedCostIncurredCost": "Restrukturierungskosten",
    "LossContingencyAccrualAtCarryingValue": "Rueckstellung fuer Rechtsrisiken",
    "LossContingencyLossInPeriod": "Verlust aus Rechtsrisiken",
    "DebtInstrumentDebtDefaultAmount": "Kreditausfall (Default)",
    "GainsLossesOnExtinguishmentOfDebt": "Gewinn/Verlust aus Schuldentilgung",
    "DisposalGroupIncludingDiscontinuedOperationRevenue": "aufgegebener Geschaeftsbereich",
    "IncomeLossFromDiscontinuedOperationsNetOfTax": "aufgegebener Geschaeftsbereich",
    "InventoryWriteDown": "Abschreibung auf Vorraete",
}


def _aenderung(neu, alt):
    if pd.isna(neu) or pd.isna(alt) or alt == 0:
        return np.nan
    return (neu - alt) / abs(alt)


def _zeile_davor(tabelle: pd.DataFrame, ende: pd.Timestamp, jahre: int = 0, quartale: int = 0):
    """Zeile ca. 'jahre' bzw. 'quartale' vor 'ende' (Toleranz 10 Tage), sonst None."""
    ziel = ende - pd.DateOffset(years=jahre, months=3 * quartale)
    nah = tabelle[(tabelle.index >= ziel - pd.Timedelta(days=10)) & (tabelle.index <= ziel + pd.Timedelta(days=10))]
    return nah.iloc[-1] if len(nah) else None


# ===========================================================================
# 1. Kernzahlen vergleichen
# ===========================================================================
def vergleich(tabelle: pd.DataFrame, quartal=None) -> pd.DataFrame:
    """Vergleichstabelle fuer ein Quartal (Standard: das neueste).

    Spalten: art, aktuell, vorquartal, vorjahr, veraenderung (relativ bzw. Prozentpunkte bei Margen),
             basis ('Vorjahr' | 'Vorquartal'), auffaellig, hinweis
    """
    if tabelle.empty:
        return pd.DataFrame()
    ende = pd.Timestamp(quartal) if quartal is not None else tabelle.index.max()
    jetzt = tabelle.loc[ende]
    vq = _zeile_davor(tabelle, ende, quartale=1)
    vj = _zeile_davor(tabelle, ende, jahre=1)

    def wert(zeile, spalte):
        return np.nan if zeile is None or spalte not in zeile else zeile[spalte]

    zeilen = []
    for name in KERN_ZEITRAUM + KERN_BILANZ:
        if name not in tabelle:
            continue
        a, q, j = wert(jetzt, name), wert(vq, name), wert(vj, name)
        zeitraum = name in KERN_ZEITRAUM
        basis = j if zeitraum else q
        d = _aenderung(a, basis)
        hinweis = ""
        if zeitraum and pd.notna(a) and pd.notna(basis) and np.sign(a) != np.sign(basis) and basis != 0:
            hinweis = "Vorzeichenwechsel (" + ("Gewinn -> Verlust" if a < 0 else "Verlust -> Gewinn") + ")"
        auffaellig = bool(hinweis) or (pd.notna(d) and abs(d) >= SCHWELLE_PROZENT)
        zeilen.append(dict(kennzahl=name, art="Zeitraum" if zeitraum else "Bilanz", aktuell=a,
                           vorquartal=q, vorjahr=j, veraenderung=d,
                           basis="Vorjahr" if zeitraum else "Vorquartal",
                           auffaellig=auffaellig, hinweis=hinweis))
    for marge, zaehler in MARGEN.items():
        if zaehler not in tabelle or "umsatz" not in tabelle:
            continue
        m = [100 * wert(z, zaehler) / wert(z, "umsatz") if z is not None and wert(z, "umsatz") else np.nan
             for z in (jetzt, vq, vj)]
        d = m[0] - m[2]
        zeilen.append(dict(kennzahl=marge, art="Marge in %", aktuell=m[0], vorquartal=m[1], vorjahr=m[2],
                           veraenderung=d, basis="Vorjahr (Prozentpunkte)",
                           auffaellig=bool(pd.notna(d) and abs(d) >= SCHWELLE_MARGE_PP), hinweis=""))
    t = pd.DataFrame(zeilen).set_index("kennzahl")
    t.attrs["quartal"] = ende
    return t


# ===========================================================================
# 2. Neue und verschwundene Posten
# ===========================================================================
def berichte(fakten: pd.DataFrame, stand=None) -> pd.DataFrame:
    """Alle 10-Q/10-K mit Periodenende (laengster Stichtag der Meldung), neueste zuletzt."""
    f = fakten[fakten["form"].isin(fd.FORMULARE)]
    if stand is not None:
        f = f[f["verfuegbar_ab"] <= pd.Timestamp(stand)]
    return (f.groupby("accession").agg(form=("form", "first"), periodenende=("ende", "max"),
                                       verfuegbar_ab=("verfuegbar_ab", "min"))
            .sort_values("verfuegbar_ab"))


def vergleichsbericht(liste: pd.DataFrame, accession: str):
    """Derselbe Berichtstyp ein Jahr frueher (10-Q Q2 mit 10-Q Q2 usw.)."""
    z = liste.loc[accession]
    ziel = z["periodenende"] - pd.DateOffset(years=1)
    kand = liste[(liste["form"].str[:4] == z["form"][:4])
                 & ((liste["periodenende"] - ziel).abs() <= pd.Timedelta(days=10))]
    return kand.index[0] if len(kand) else None


def neue_posten(fakten: pd.DataFrame, accession: str | None = None, vergleich_mit: str | None = None,
                stand=None) -> pd.DataFrame:
    """Konzepte, die im Bericht 'accession' stehen, im Vergleichsbericht aber nicht (und umgekehrt).

    Gezaehlt wird nur, was sich auf das aktuelle Jahr bezieht (Werte mit Periodenende in den
    letzten 12 Monaten vor dem Stichtag des Berichts), damit Vergleichszahlen nicht stoeren.
    Spalten: konzept, status ('neu' | 'weggefallen'), bedeutung, warnung
    """
    liste = berichte(fakten, stand)
    if liste.empty:
        return pd.DataFrame(columns=["konzept", "status", "bedeutung", "warnung"])
    accession = accession or liste.index[-1]
    vergleich_mit = vergleich_mit or vergleichsbericht(liste, accession)
    if vergleich_mit is None:
        return pd.DataFrame(columns=["konzept", "status", "bedeutung", "warnung"])

    def konzepte(accn):
        f = fakten[fakten["accession"] == accn]
        ende = liste.loc[accn, "periodenende"]
        f = f[f["ende"] > ende - pd.DateOffset(years=1)]
        return set(f["konzept"])

    neu, alt = konzepte(accession), konzepte(vergleich_mit)
    zeilen = [dict(konzept=k, status="neu") for k in sorted(neu - alt)]
    zeilen += [dict(konzept=k, status="weggefallen") for k in sorted(alt - neu)]
    t = pd.DataFrame(zeilen, columns=["konzept", "status"])
    t["bedeutung"] = t["konzept"].map(WARN_KONZEPTE).fillna("")
    t["warnung"] = t["bedeutung"] != ""
    t.attrs.update(accession=accession, vergleich_mit=vergleich_mit)
    return t.sort_values(["warnung", "status"], ascending=[False, True]).reset_index(drop=True)


# ===========================================================================
# 3. Nachtraegliche Korrekturen
# ===========================================================================
def revisionen(fakten: pd.DataFrame, stand=None, schwelle: float = 0.005,
               nur_kern: bool = True) -> pd.DataFrame:
    """Zahlen, die fuer DENSELBEN Zeitraum spaeter mit anderem Wert gemeldet wurden.

    schwelle: kleinere relative Aenderungen (Rundung) werden ignoriert.
    Spalten: konzept, start, ende, erstwert, neuwert, aenderung, erst_accession, neu_accession, bekannt_ab
    """
    f = fakten[fakten["form"].isin(fd.FORMULARE)]
    if nur_kern:
        kern = {k for liste in list(fd.ZEITRAUM_KONZEPTE.values()) + list(fd.STICHTAG_KONZEPTE.values())
                for k in liste}
        f = f[f["konzept"].isin(kern)]
    if stand is not None:
        f = f[f["verfuegbar_ab"] <= pd.Timestamp(stand)]
    f = f.sort_values("verfuegbar_ab")
    zeilen = []
    for (konzept, einheit, start, ende), g in f.groupby(["konzept", "einheit", "start", "ende"], dropna=False):
        if g["wert"].nunique() < 2:
            continue
        erst = g.iloc[0]
        for _, spaeter in g.iloc[1:].iterrows():
            d = _aenderung(spaeter["wert"], erst["wert"])
            if pd.notna(d) and abs(d) >= schwelle:
                zeilen.append(dict(konzept=konzept, start=start, ende=ende, erstwert=erst["wert"],
                                   neuwert=spaeter["wert"], aenderung=d, erst_accession=erst["accession"],
                                   neu_accession=spaeter["accession"], bekannt_ab=spaeter["verfuegbar_ab"]))
                break                                   # erste Korrektur reicht als Befund
    spalten = ["konzept", "start", "ende", "erstwert", "neuwert", "aenderung", "erst_accession",
               "neu_accession", "bekannt_ab"]
    return pd.DataFrame(zeilen, columns=spalten).sort_values("bekannt_ab").reset_index(drop=True)


# ===========================================================================
# Befunde
# ===========================================================================
def hinweise(tabelle: pd.DataFrame, fakten: pd.DataFrame, stand=None) -> list[Hinweis]:
    out = []
    v = vergleich(tabelle)
    if not v.empty:
        q = v.attrs["quartal"]
        for name, z in v[v["auffaellig"]].iterrows():
            if z["art"] == "Marge in %":
                text = f"{name}: {z['aktuell']:.1f} % statt {z['vorjahr']:.1f} % im Vorjahr ({z['veraenderung']:+.1f} Pp.)"
                stufe = "warnung" if z["veraenderung"] <= -SCHWELLE_MARGE_PP else "info"
            else:
                text = f"{name}: {z['veraenderung']:+.0%} gegen {z['basis']}" if pd.notna(z["veraenderung"]) else name
                if z["hinweis"]:
                    text += f", {z['hinweis']}"
                schlecht = (name in ("finanzschulden", "kurzfr_verbindlichkeiten", "capex")) == (z["veraenderung"] > 0)
                stufe = "warnung" if (z["hinweis"].startswith("Vorzeichenwechsel (Gewinn") or
                                      (schlecht and abs(z["veraenderung"]) >= 2 * SCHWELLE_PROZENT)) else "beobachten"
            out.append(Hinweis(61, stufe, text, q))
    np_ = neue_posten(fakten, stand=stand)
    for _, z in np_[np_["warnung"] & (np_["status"] == "neu")].iterrows():
        out.append(Hinweis(61, "warnung", f"Neuer Posten im Bericht: {z['bedeutung']} ({z['konzept']})"))
    r = revisionen(fakten, stand=stand)
    if stand is None and len(r):
        r = r[r["bekannt_ab"] >= r["bekannt_ab"].max() - pd.DateOffset(years=2)]
    for _, z in r.iterrows():
        stufe = "warnung" if abs(z["aenderung"]) >= 0.02 else "beobachten"
        out.append(Hinweis(61, stufe, f"Korrektur {z['konzept']} fuer {z['ende']:%Y-%m-%d}: "
                                      f"{z['aenderung']:+.1%} (bekannt ab {z['bekannt_ab']:%Y-%m-%d})"))
    return out
