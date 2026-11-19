"""
Bilanz- und GuV-Zahlen aus SEC-XBRL, zeitpunktgenau (Grundlage fuer 61, 62, 66, 67, 68)
======================================================================================

Was in companyfacts steht: Jede Zahl ("Fakt") hat
  konzept      z. B. us-gaap:Revenues (Umsatz)
  start, ende  Zeitraum (bei Bilanzwerten nur "ende" = Stichtag)
  wert
  accession    in welcher Meldung sie stand
  eingereicht  wann diese Meldung kam ("filed")

Vier Fallen, die dieses Modul abfaengt:

1. Dieselbe Zahl steht in vielen Meldungen. Der Umsatz Q1/2024 steht im 10-Q fuer Q1/2024,
   und noch einmal als Vergleichszahl im 10-Q fuer Q1/2025. Wurde er korrigiert
   (Restatement), stehen dort zwei verschiedene Werte.
     fassung="erst"   der zuerst gemeldete Wert (das, was der Markt damals sah)
     fassung="letzt"  der neueste Wert, der bis zum Stichtag bekannt war

2. Quartalsberichte (10-Q) enthalten oft nur Werte "seit Jahresanfang" (YTD), vor allem
   bei der Kapitalflussrechnung. Und ein viertes Quartal meldet niemand: es steckt im
   Jahresbericht (10-K). Wir rechnen Einzelquartale aus: Q4 = Jahr - 9 Monate, usw.

3. Die Felder fy/fp in companyfacts gehoeren zur MELDUNG, nicht zum Zeitraum der Zahl
   (eine Vergleichszahl von 2023 im Bericht 2024 traegt fy=2024). Wir benutzen deshalb nur
   start und ende.

4. Blick in die Zukunft: stand="2024-05-01" benutzt nur Zahlen, die bis dahin eingereicht
   waren. Fuer Backtests gibt es merkmal_zeitreihe(), das ein Merkmal fuer jeden
   Meldungstag neu berechnet.

Firmen benennen Konzepte unterschiedlich (Umsatz heisst mal "Revenues", mal
"RevenueFromContractWithCustomerExcludingAssessedTax"). KONZEPTE listet je Kennzahl
die Kandidaten in Reihenfolge der Vorliebe; je Zeitraum gewinnt der erste vorhandene.
"""
from __future__ import annotations

from typing import Callable

import numpy as np
import pandas as pd

from .meldungen import verfuegbar_ab

FORMULARE = {"10-Q", "10-K", "10-Q/A", "10-K/A", "10-KT", "10-QT"}

# Zeitraumlaengen in Tagen (Geschaeftsjahre mit 52/53 Wochen schwanken ein wenig)
QUARTAL = (80, 100)
JAHR = (350, 380)

# ---------------------------------------------------------------------------
# Zeitraumgroessen (GuV, Kapitalfluss): Wert ueber einen Zeitraum
# ---------------------------------------------------------------------------
ZEITRAUM_KONZEPTE: dict[str, list[str]] = {
    "umsatz": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues",
               "SalesRevenueNet", "RevenueFromContractWithCustomerIncludingAssessedTax",
               "SalesRevenueGoodsNet"],
    "herstellkosten": ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"],
    "bruttogewinn": ["GrossProfit"],
    "operatives_ergebnis": ["OperatingIncomeLoss"],
    "vorsteuerergebnis": [
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"],
    "nettogewinn": ["NetIncomeLoss", "ProfitLoss"],
    "zinsaufwand": ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt"],
    "abschreibungen": ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization",
                       "DepreciationAmortizationAndAccretionNet", "Depreciation"],
    "operativer_cashflow": ["NetCashProvidedByUsedInOperatingActivities",
                            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
}
NICHT_ADDITIV = {"eps_verwaessert", "aktien_verwaessert"}
ZEITRAUM_EINHEIT = {"eps_verwaessert": "USD/shares", "aktien_verwaessert": "shares"}
ZEITRAUM_KONZEPTE["eps_verwaessert"] = ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"]
ZEITRAUM_KONZEPTE["aktien_verwaessert"] = ["WeightedAverageNumberOfDilutedSharesOutstanding"]

# ---------------------------------------------------------------------------
# Stichtagsgroessen (Bilanz): Wert an einem Tag
# ---------------------------------------------------------------------------
STICHTAG_KONZEPTE: dict[str, list[str]] = {
    "kasse": ["CashAndCashEquivalentsAtCarryingValue",
              "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "wertpapiere_kurzfristig": ["ShortTermInvestments", "MarketableSecuritiesCurrent",
                                "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
    "umlaufvermoegen": ["AssetsCurrent"],
    "bilanzsumme": ["Assets"],
    "kurzfr_verbindlichkeiten": ["LiabilitiesCurrent"],
    "verbindlichkeiten": ["Liabilities"],
    "eigenkapital": ["StockholdersEquity",
                     "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "gewinnruecklagen": ["RetainedEarningsAccumulatedDeficit"],
    # Finanzschulden: langfristiger Teil, kurzfristig faelliger Teil, kurzfristige Kredite
    "schulden_langfristig": ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"],
    "schulden_faellig_12m": ["LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"],
    "kurzfr_kredite": ["ShortTermBorrowings", "CommercialPaper"],
    # Tilgungsplan (steht meist nur im Jahresbericht)
    "tilgung_jahr1": ["LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths"],
    "tilgung_jahr2": ["LongTermDebtMaturitiesRepaymentsOfPrincipalInYearTwo"],
    "tilgung_jahr3": ["LongTermDebtMaturitiesRepaymentsOfPrincipalInYearThree"],
    "tilgung_jahr4": ["LongTermDebtMaturitiesRepaymentsOfPrincipalInYearFour"],
    "tilgung_jahr5": ["LongTermDebtMaturitiesRepaymentsOfPrincipalInYearFive"],
    "tilgung_spaeter": ["LongTermDebtMaturitiesRepaymentsOfPrincipalAfterYearFive"],
}


# ===========================================================================
# 1. Rohtabelle
# ===========================================================================
def fakten_tabelle(companyfacts: dict, zeitpunkte: dict | None = None) -> pd.DataFrame:
    """companyfacts-JSON -> eine Zeile pro Fakt.

    zeitpunkte: {accession: verfuegbar_ab} aus meldungen.zeitpunkte_je_accession(). Ohne diese
    Angabe gilt vorsichtig: verfuegbar am Werktag nach 'eingereicht'.
    """
    zeilen = []
    for taxonomie, konzepte in companyfacts.get("facts", {}).items():
        for konzept, inhalt in konzepte.items():
            for einheit, fakten in inhalt.get("units", {}).items():
                for f in fakten:
                    zeilen.append((taxonomie, konzept, einheit, f.get("start"), f["end"], f["val"],
                                   f.get("accn", ""), f.get("form", ""), f.get("filed"),
                                   f.get("frame")))
    t = pd.DataFrame(zeilen, columns=["taxonomie", "konzept", "einheit", "start", "ende", "wert",
                                      "accession", "form", "eingereicht", "frame"])
    for s in ("start", "ende", "eingereicht"):
        t[s] = pd.to_datetime(t[s], errors="coerce")
    t["wert"] = pd.to_numeric(t["wert"], errors="coerce")
    t = t.dropna(subset=["ende", "eingereicht", "wert"])
    t["tage"] = (t["ende"] - t["start"]).dt.days + 1           # NaN bei Stichtagswerten
    zeitpunkte = zeitpunkte or {}
    t["verfuegbar_ab"] = [zeitpunkte.get(a) if a in zeitpunkte else verfuegbar_ab(e)
                          for a, e in zip(t["accession"], t["eingereicht"])]
    return t.reset_index(drop=True)


def _filtern(fakten: pd.DataFrame, konzepte: list[str], einheit: str, stand, stichtag: bool):
    f = fakten[fakten["konzept"].isin(konzepte) & (fakten["einheit"] == einheit)
               & fakten["form"].isin(FORMULARE)]
    f = f[f["start"].isna()] if stichtag else f[f["start"].notna()]
    if stand is not None:
        f = f[f["verfuegbar_ab"] <= pd.Timestamp(stand)]
    if f.empty:
        return f
    rang = {k: i for i, k in enumerate(konzepte)}
    return f.assign(rang=f["konzept"].map(rang))


def _eine_fassung(f: pd.DataFrame, schluessel: list[str], fassung: str) -> pd.DataFrame:
    """Je Zeitraum ein Wert: bevorzugtes Konzept, dann erste oder letzte Meldung."""
    if fassung not in ("erst", "letzt"):
        raise ValueError("fassung muss 'erst' oder 'letzt' sein")
    f = f.sort_values(["rang", "verfuegbar_ab", "eingereicht"])
    # Bevorzugtes Konzept je Zeitraum bestimmen, dann nur dessen Fakten behalten
    bestes = f.groupby(schluessel)["rang"].transform("min")
    f = f[f["rang"] == bestes]
    return f.groupby(schluessel, as_index=False).nth(0 if fassung == "erst" else -1)


# ===========================================================================
# 2. Einzelquartale fuer Zeitraumgroessen
# ===========================================================================
def quartale(fakten: pd.DataFrame, konzepte: list[str], einheit: str = "USD",
             stand=None, fassung: str = "erst", additiv: bool = True) -> pd.DataFrame:
    """Einzelquartale einer Zeitraumgroesse, Index = Quartalsende.

    Spalten: wert, start, verfuegbar_ab, accession, konzept, abgeleitet
      abgeleitet=True: aus Jahres- bzw. Seit-Jahresanfang-Werten zurueckgerechnet.
    additiv=False fuer Groessen, die man nicht abziehen darf (Gewinn je Aktie, Aktienzahl):
      dann nur direkte Quartalswerte.
    """
    leer = pd.DataFrame(columns=["wert", "start", "verfuegbar_ab", "accession", "konzept",
                                 "abgeleitet"])
    f = _filtern(fakten, konzepte, einheit, stand, stichtag=False)
    if f.empty:
        return leer
    f = _eine_fassung(f, ["start", "ende"], fassung)

    ergebnis: dict[pd.Timestamp, dict] = {}
    # a) direkte Quartalswerte
    for _, z in f[f["tage"].between(*QUARTAL)].iterrows():
        ergebnis[z["ende"]] = dict(wert=z["wert"], start=z["start"], verfuegbar_ab=z["verfuegbar_ab"],
                                   accession=z["accession"], konzept=z["konzept"], abgeleitet=False)
    # b) Differenzen aufeinanderfolgender Seit-Jahresanfang-Werte mit gleichem Start
    for start, gruppe in (f.groupby("start") if additiv else []):
        g = gruppe.sort_values("ende")
        g = g[g["tage"] <= JAHR[1]]
        vorher = None
        for _, z in g.iterrows():
            if z["tage"] < QUARTAL[0]:
                continue
            if vorher is not None and z["ende"] not in ergebnis:
                abstand = (z["ende"] - vorher["ende"]).days
                if QUARTAL[0] <= abstand <= QUARTAL[1] and z["konzept"] == vorher["konzept"]:
                    ergebnis[z["ende"]] = dict(
                        wert=z["wert"] - vorher["wert"], start=vorher["ende"] + pd.Timedelta(days=1),
                        verfuegbar_ab=max(z["verfuegbar_ab"], vorher["verfuegbar_ab"]),
                        accession=z["accession"], konzept=z["konzept"], abgeleitet=True)
            vorher = z
    if not ergebnis:
        return leer
    t = pd.DataFrame.from_dict(ergebnis, orient="index").sort_index()
    t.index.name = "quartalsende"
    t["wert"] = t["wert"].astype(float)
    return t


def stichtage(fakten: pd.DataFrame, konzepte: list[str], einheit: str = "USD",
              stand=None, fassung: str = "erst") -> pd.DataFrame:
    """Bilanzwerte, Index = Stichtag. Spalten: wert, verfuegbar_ab, accession, konzept."""
    f = _filtern(fakten, konzepte, einheit, stand, stichtag=True)
    if f.empty:
        return pd.DataFrame(columns=["wert", "verfuegbar_ab", "accession", "konzept"])
    f = _eine_fassung(f, ["ende"], fassung)
    t = f.set_index("ende")[["wert", "verfuegbar_ab", "accession", "konzept"]].sort_index()
    t.index.name = "stichtag"
    t["wert"] = t["wert"].astype(float)
    return t


def ttm(reihe: pd.Series) -> pd.Series:
    """Letzte vier Quartale zusammen ("trailing twelve months"). Nur, wenn die vier Quartale
    luecklos aufeinander folgen; sonst NaN (lieber keine Zahl als eine falsche)."""
    r = reihe.dropna().sort_index()
    werte = {}
    for i in range(3, len(r)):
        enden = r.index[i - 3:i + 1]
        abstaende = np.diff(enden.values).astype("timedelta64[D]").astype(int)
        if all(QUARTAL[0] <= a <= QUARTAL[1] for a in abstaende):
            werte[r.index[i]] = r.iloc[i - 3:i + 1].sum()
    return pd.Series(werte, dtype=float).reindex(reihe.index)


def vorjahr(reihe: pd.Series) -> pd.Series:
    """Wert desselben Quartals ein Jahr frueher (Saisoneffekte fallen so heraus)."""
    r = reihe.sort_index()
    werte = {}
    for ende in r.index:
        ziel = ende - pd.DateOffset(years=1)
        kandidaten = r[(r.index >= ziel - pd.Timedelta(days=10)) & (r.index <= ziel + pd.Timedelta(days=10))]
        werte[ende] = kandidaten.iloc[-1] if len(kandidaten) else np.nan
    return pd.Series(werte, dtype=float)


# ===========================================================================
# 3. Die Quartalstabelle: alles nebeneinander
# ===========================================================================
def quartalstabelle(fakten: pd.DataFrame, stand=None, fassung: str = "erst") -> pd.DataFrame:
    """Eine Zeile pro Quartal (Index = Quartalsende), Spalten = Kennzahlen.

    Zusatzspalte 'bekannt_ab': ab wann die Umsatz- bzw. Ergebniszahlen dieses Quartals
    verfuegbar waren (Meldung des Quartals selbst).
    """
    spalten, bekannt = {}, {}
    for name, konzepte in ZEITRAUM_KONZEPTE.items():
        q = quartale(fakten, konzepte, ZEITRAUM_EINHEIT.get(name, "USD"), stand, fassung,
                     additiv=name not in NICHT_ADDITIV)
        if not q.empty:
            spalten[name] = q["wert"]
            bekannt[name] = q["verfuegbar_ab"]
    if not spalten:
        return pd.DataFrame()
    t = pd.DataFrame(spalten).sort_index()
    if "bruttogewinn" not in t and {"umsatz", "herstellkosten"} <= set(t):
        t["bruttogewinn"] = t["umsatz"] - t["herstellkosten"]
    elif {"bruttogewinn", "umsatz", "herstellkosten"} <= set(t):
        t["bruttogewinn"] = t["bruttogewinn"].fillna(t["umsatz"] - t["herstellkosten"])

    # Gewinn je Aktie fuer Q4 fehlt meist (nur Jahreswert im 10-K, und EPS darf man nicht
    # einfach abziehen): Naeherung Nettogewinn / zuletzt bekannte verwaesserte Aktienzahl
    if {"nettogewinn", "aktien_verwaessert"} <= set(t):
        naeherung = t["nettogewinn"] / t["aktien_verwaessert"].ffill()
        t["eps_verwaessert"] = t["eps_verwaessert"].fillna(naeherung) if "eps_verwaessert" in t else naeherung

    for name, konzepte in STICHTAG_KONZEPTE.items():
        s = stichtage(fakten, konzepte, "USD", stand, fassung)
        if not s.empty:
            # Bilanzstichtag = Quartalsende (wenige Tage Toleranz)
            t[name] = [_am_tag(s["wert"], ende) for ende in t.index]

    # Verbindlichkeiten fehlen oft als eigene Zeile: Bilanzsumme minus Eigenkapital
    if {"bilanzsumme", "eigenkapital"} <= set(t):
        ersatz = t["bilanzsumme"] - t["eigenkapital"]
        t["verbindlichkeiten"] = t["verbindlichkeiten"].fillna(ersatz) if "verbindlichkeiten" in t else ersatz
    teile = [c for c in ("schulden_langfristig", "schulden_faellig_12m", "kurzfr_kredite") if c in t]
    if teile:
        t["finanzschulden"] = t[teile].sum(axis=1, min_count=1)

    # bekannt_ab = wann die Zahlen dieses Quartals ZUERST verfuegbar waren (Quartalsbericht selbst),
    # auch bei fassung="letzt" - spaetere Vergleichszahlen in neueren Berichten zaehlen hier nicht.
    if fassung != "erst":
        for k in ("umsatz", "nettogewinn", "operatives_ergebnis"):
            if k in bekannt:
                bekannt[k] = quartale(fakten, ZEITRAUM_KONZEPTE[k], "USD", stand, "erst")["verfuegbar_ab"]
    haupt = [bekannt[k] for k in ("umsatz", "nettogewinn", "operatives_ergebnis") if k in bekannt]
    t["bekannt_ab"] = pd.concat(haupt, axis=1).max(axis=1).reindex(t.index) if haupt else pd.NaT
    t.index.name = "quartalsende"
    return t


def _am_tag(reihe: pd.Series, tag: pd.Timestamp, toleranz: int = 7) -> float:
    nah = reihe[(reihe.index >= tag - pd.Timedelta(days=toleranz))
                & (reihe.index <= tag + pd.Timedelta(days=toleranz))]
    return float(nah.iloc[-1]) if len(nah) else np.nan


# ===========================================================================
# 4. Zeitpunktgenaue Merkmale fuer Backtests
# ===========================================================================
def meldungstage(fakten: pd.DataFrame) -> pd.DatetimeIndex:
    """Alle Tage, an denen neue Abschlusszahlen verfuegbar wurden."""
    f = fakten[fakten["form"].isin(FORMULARE)]
    return pd.DatetimeIndex(sorted(f["verfuegbar_ab"].dropna().unique()))


def merkmal_zeitreihe(fakten: pd.DataFrame, merkmal: Callable[[pd.DataFrame], float],
                      fassung: str = "letzt", ab=None) -> pd.Series:
    """Berechnet merkmal(quartalstabelle) neu fuer jeden Meldungstag, NUR mit den Zahlen,
    die an diesem Tag bekannt waren. Ergebnis: Reihe mit Index = verfuegbar_ab.

    Fuer Backtests: reihe.reindex(handelstage, method="ffill") - so kann kein Wert vor
    seinem Meldungstag benutzt werden.
    """
    werte = {}
    for tag in meldungstage(fakten):
        if ab is not None and tag < pd.Timestamp(ab):
            continue
        tabelle = quartalstabelle(fakten, stand=tag, fassung=fassung)
        werte[tag] = merkmal(tabelle) if not tabelle.empty else np.nan
    return pd.Series(werte, dtype=float)


def auf_handelstage(reihe: pd.Series, handelstage) -> pd.Series:
    """Legt eine Merkmalsreihe auf Handelstage (letzter bekannter Wert gilt weiter)."""
    tage = pd.DatetimeIndex(handelstage)
    return reihe.sort_index().reindex(tage.union(reihe.index)).ffill().reindex(tage)
