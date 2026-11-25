"""
Kuenstliche Firma "Demo Corp" im Format der SEC (fuer Tests und --demo)
=====================================================================

Die SEC ist aus der Testumgebung nicht immer erreichbar, und Tests sollen ohne Internet laufen.
Deshalb baut dieses Modul eine erfundene Firma, deren Daten GENAU so aussehen wie die
echten SEC-Antworten (companyfacts, submissions, Form-4-XML). Mit demo_abruf() kann der
SecClient sie laden, als kaemen sie von der SEC.

Eingebaute Besonderheiten, damit die Bausteine etwas zu finden haben:
  * Geschaeftsjahr = Kalenderjahr 2020 bis 2025; Quartalsberichte ~35 Tage, Jahresbericht
    ~60 Tage nach Periodenende
  * Kapitalflussrechnung nur "seit Jahresanfang" (wie bei echten 10-Q)
  * Q1/2024 Umsatz wird im 10-Q fuer Q1/2025 um 3 % nach unten korrigiert (Restatement)
  * Ab 2025 sinken die Margen deutlich (Kosten steigen schneller als der Umsatz)
  * Die Schulden steigen 2025 stark, ein grosser Teil wird in 12 Monaten faellig
  * 8-K-Meldungen: Quartalszahlen (2.02) vor jedem 10-Q/10-K, CFO-Abgang (5.02),
    Nicht-Verlaesslichkeit frueherer Abschluesse (4.02)
  * Form 4: drei Insider kaufen im Maerz 2025 an der Boerse (Cluster), ein Plan-Verkauf
Alle Zahlen sind ERFUNDEN.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

CIK = 9999999
TICKER = "DEMO"
NAME = "Demo Corp"
JAHRE = range(2020, 2026)


def _quartalsenden(jahr):
    return [pd.Timestamp(f"{jahr}-03-31"), pd.Timestamp(f"{jahr}-06-30"),
            pd.Timestamp(f"{jahr}-09-30"), pd.Timestamp(f"{jahr}-12-31")]


def _wahre_quartalszahlen() -> pd.DataFrame:
    """Die 'wahren' Einzelquartale der Demo Corp."""
    zeilen = []
    for jahr in JAHRE:
        for q, ende in enumerate(_quartalsenden(jahr), start=1):
            i = (jahr - 2020) * 4 + q - 1
            umsatz = 1000e6 * (1.02 ** i) * (1.0, 0.95, 1.0, 1.15)[q - 1]
            spaet = jahr >= 2025
            kostenquote = 0.60 + (0.04 + 0.015 * (q - 1) if spaet else 0.0)
            herst = umsatz * kostenquote
            brutto = umsatz - herst
            opex = umsatz * 0.20
            ebit = brutto - opex
            zins = 12e6 + (10e6 * q if spaet else 0)
            vorsteuer = ebit - zins
            netto = vorsteuer * 0.79
            abschr = umsatz * 0.05
            capex = umsatz * (0.06 if jahr < 2023 else 0.11)    # ab 2023 Ausbau
            ocf = netto + abschr + umsatz * 0.01
            aktien = 200e6
            zeilen.append(dict(ende=ende, jahr=jahr, q=q, umsatz=umsatz, herst=herst, brutto=brutto,
                               ebit=ebit, zins=zins, vorsteuer=vorsteuer, netto=netto, abschr=abschr,
                               capex=capex, ocf=ocf, aktien=aktien, eps=round(netto / aktien, 2)))
    t = pd.DataFrame(zeilen).set_index("ende")
    # Bilanz am Quartalsende
    t["kasse"] = 400e6 + np.arange(len(t)) * 5e6
    t["umlauf"] = t["kasse"] + t["umsatz"] * 0.5
    schulden = 1500e6 + np.arange(len(t)) * 10e6
    schulden[t["jahr"].values >= 2025] += np.array([600e6, 900e6, 1200e6, 1500e6])
    t["schulden_lang"] = schulden * 0.8
    t["schulden_kurz"] = schulden * 0.2
    t.loc[t["jahr"] >= 2025, "schulden_kurz"] = schulden[t["jahr"].values >= 2025] * 0.45
    t["kurzfr_verb"] = t["schulden_kurz"] + t["umsatz"] * 0.3
    t["eigenkapital"] = 3000e6 + t["netto"].cumsum()
    t["gewinnruecklagen"] = 1000e6 + t["netto"].cumsum()
    t["bilanz"] = t["eigenkapital"] + t["schulden_lang"] + t["kurzfr_verb"] + 800e6
    return t


# ---------------------------------------------------------------------------
# companyfacts und submissions erzeugen
# ---------------------------------------------------------------------------
def _meldungstermine():
    """(form, periodenende, eingereicht, accession) fuer alle 10-Q / 10-K."""
    termine, nr = [], 1
    for jahr in JAHRE:
        for q, ende in enumerate(_quartalsenden(jahr), start=1):
            form = "10-K" if q == 4 else "10-Q"
            tage = 60 if q == 4 else 35
            eingereicht = ende + pd.Timedelta(days=tage)
            while eingereicht.dayofweek >= 5:
                eingereicht += pd.Timedelta(days=1)
            termine.append((form, ende, eingereicht, f"0009999999-{str(jahr)[2:]}-{nr:06d}"))
            nr += 1
    return termine


def demo_companyfacts() -> dict:
    w = _wahre_quartalszahlen()
    fakten: dict[tuple, list] = {}

    def neu(konzept, einheit, start, ende, wert, accn, form, filed):
        fakten.setdefault((konzept, einheit), []).append({
            **({"start": start.strftime("%Y-%m-%d")} if start is not None else {}),
            "end": ende.strftime("%Y-%m-%d"), "val": float(round(wert, 2)) if einheit != "USD" else int(round(wert)),
            "accn": accn, "fy": int(filed.year), "fp": "FY" if form == "10-K" else "Q",
            "form": form, "filed": filed.strftime("%Y-%m-%d")})

    guv = {"RevenueFromContractWithCustomerExcludingAssessedTax": "umsatz", "CostOfRevenue": "herst",
           "GrossProfit": "brutto", "OperatingIncomeLoss": "ebit", "InterestExpense": "zins",
           "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest":
               "vorsteuer", "NetIncomeLoss": "netto"}
    cf = {"NetCashProvidedByUsedInOperatingActivities": "ocf",
          "PaymentsToAcquirePropertyPlantAndEquipment": "capex",
          "DepreciationDepletionAndAmortization": "abschr"}
    bil = {"CashAndCashEquivalentsAtCarryingValue": "kasse", "AssetsCurrent": "umlauf", "Assets": "bilanz",
           "LiabilitiesCurrent": "kurzfr_verb", "StockholdersEquity": "eigenkapital",
           "RetainedEarningsAccumulatedDeficit": "gewinnruecklagen",
           "LongTermDebtNoncurrent": "schulden_lang", "LongTermDebtCurrent": "schulden_kurz"}

    for form, ende, filed, accn in _meldungstermine():
        jahr, q = ende.year, (ende.month // 3)
        jahresstart = pd.Timestamp(f"{jahr}-01-01")
        for vj in (0, 1):                                    # aktuelles Jahr und Vorjahresvergleich
            e = ende - pd.DateOffset(years=vj)
            if e not in w.index:
                continue
            js = jahresstart - pd.DateOffset(years=vj)
            qs = pd.Timestamp(e.year, e.month - 2, 1)
            ytd = w[(w["jahr"] == e.year) & (w["q"] <= w.loc[e, "q"])]
            for konzept, spalte in guv.items():
                wert_q = w.loc[e, spalte]
                if konzept.startswith("Revenue") and e == pd.Timestamp("2024-03-31") and filed.year == 2025:
                    wert_q *= 0.97                           # Restatement Q1/2024
                if form == "10-Q":
                    neu(konzept, "USD", qs, e, wert_q, accn, form, filed)
                if q > 1:
                    neu(konzept, "USD", js, e, ytd[spalte].sum(), accn, form, filed)
            for konzept, spalte in cf.items():               # Kapitalfluss nur YTD
                neu(konzept, "USD", js, e, ytd[spalte].sum(), accn, form, filed)
            if form == "10-Q":
                neu("EarningsPerShareDiluted", "USD/shares", qs, e, w.loc[e, "eps"], accn, form, filed)
                neu("WeightedAverageNumberOfDilutedSharesOutstanding", "shares", qs, e,
                    w.loc[e, "aktien"], accn, form, filed)
            else:
                neu("EarningsPerShareDiluted", "USD/shares", js, e, round(ytd["netto"].sum() / 200e6, 2),
                    accn, form, filed)
        # Neue, auffaellige Posten 2025: Restrukturierung ab Q1, Firmenwertabschreibung in Q3
        if jahr == 2025:
            neu("RestructuringCharges", "USD", pd.Timestamp("2025-01-01"), ende, 15e6 * q, accn, form, filed)
            if q >= 3:
                neu("GoodwillImpairmentLoss", "USD", pd.Timestamp("2025-07-01"), pd.Timestamp("2025-09-30"),
                    80e6, accn, form, filed)
        # Bilanz: Quartalsende und letztes Geschaeftsjahresende
        for e in {ende, pd.Timestamp(f"{jahr - 1}-12-31")}:
            if e in w.index:
                for konzept, spalte in bil.items():
                    neu(konzept, "USD", None, e, w.loc[e, spalte], accn, form, filed)
        if form == "10-K":
            kurz = w.loc[ende, "schulden_kurz"]
            lang = w.loc[ende, "schulden_lang"]
            for konzept, anteil in (("InYearTwo", 0.3), ("InYearThree", 0.3), ("InYearFour", 0.2),
                                    ("InYearFive", 0.1), ("AfterYearFive", 0.1)):
                neu("LongTermDebtMaturitiesRepaymentsOfPrincipal" + konzept, "USD", None, ende,
                    lang * anteil, accn, form, filed)
            neu("LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths", "USD", None, ende,
                kurz, accn, form, filed)

    us_gaap = {}
    for (konzept, einheit), liste in fakten.items():
        us_gaap.setdefault(konzept, {"label": konzept, "description": "", "units": {}})
        us_gaap[konzept]["units"][einheit] = liste
    return {"cik": CIK, "entityName": NAME, "facts": {"us-gaap": us_gaap}}


# Insiderkaeufe und -verkaeufe (Form 4): (tag, name, rolle, code, stueck, preis, plan_10b5_1)
INSIDER = [
    ("2024-08-12", "Muster Anna", "CEO", "S", 20_000, 61.0, True),
    ("2024-11-05", "Beispiel Ben", "Director", "A", 3_000, 0.0, False),
    ("2025-03-03", "Muster Anna", "CEO", "P", 10_000, 44.0, False),
    ("2025-03-10", "Probe Paul", "CFO", "P", 5_000, 43.5, False),
    ("2025-03-14", "Beispiel Ben", "Director", "P", 8_000, 42.8, False),
    ("2025-08-20", "Probe Paul", "CFO", "F", 1_200, 47.0, False),
]

# 8-K: (eingereicht, uhrzeit, items)
ACHT_K_SONDER = [
    ("2024-06-03", "16:45:10", "5.02"),
    ("2025-04-28", "08:05:00", "4.02,9.01"),
    ("2025-07-07", "17:15:00", "1.01,2.03,9.01"),
]


# Prognosen (Guidance) in den Pressemitteilungen: je Quartalsende der Satz zur Jahresprognose
GUIDANCE = {
    "2024-12-31": "For fiscal 2025, the Company expects revenue of $6.4 billion to $6.6 billion "
                  "and diluted EPS of $3.40 to $3.60.",
    "2025-03-31": "Demo Corp reaffirms its full-year 2025 outlook: revenue of $6.4 billion to $6.6 billion "
                  "and diluted EPS of $3.40 to $3.60.",
    "2025-06-30": "The Company lowers its full-year 2025 guidance and now expects revenue of $6.1 billion "
                  "to $6.3 billion and diluted EPS of $2.60 to $2.80.",
    "2025-09-30": "For fiscal 2025, Demo Corp now expects revenue of $6.2 billion to $6.3 billion "
                  "and diluted EPS of $2.40 to $2.50.",
}


def _pressemitteilung(ende: pd.Timestamp) -> str:
    w = _wahre_quartalszahlen().loc[ende]
    satz = GUIDANCE.get(ende.strftime("%Y-%m-%d"), "")
    return (f"<html><body><p><b>Demo Corp Reports Results for the Period Ended {ende:%B %d, %Y}</b></p>"
            f"<p>Revenue was ${w['umsatz'] / 1e9:.2f} billion. Diluted EPS was ${w['eps']:.2f}.</p>"
            f"<p>Outlook</p><p>{satz}</p><p>This press release contains forward-looking statements.</p>"
            f"</body></html>")


def _form4_xml(tag, name, rolle, code, stueck, preis, plan) -> str:
    direktor = "1" if rolle == "Director" else "0"
    officer = "0" if rolle == "Director" else "1"
    erworben = "A" if code in ("P", "A", "M") else "D"
    return f"""<?xml version="1.0"?>
<ownershipDocument>
  <schemaVersion>X0508</schemaVersion>
  <documentType>4</documentType>
  <periodOfReport>{tag}</periodOfReport>
  <issuer><issuerCik>{CIK:010d}</issuerCik><issuerName>{NAME}</issuerName>
    <issuerTradingSymbol>{TICKER}</issuerTradingSymbol></issuer>
  <reportingOwner>
    <reportingOwnerId><rptOwnerCik>0001234567</rptOwnerCik><rptOwnerName>{name}</rptOwnerName></reportingOwnerId>
    <reportingOwnerRelationship><isDirector>{direktor}</isDirector><isOfficer>{officer}</isOfficer>
      <isTenPercentOwner>0</isTenPercentOwner><isOther>0</isOther>
      {"<officerTitle>" + rolle + "</officerTitle>" if officer == "1" else ""}
    </reportingOwnerRelationship>
  </reportingOwner>
  <aff10b5One>{"1" if plan else "0"}</aff10b5One>
  <nonDerivativeTable>
    <nonDerivativeTransaction>
      <securityTitle><value>Common Stock</value></securityTitle>
      <transactionDate><value>{tag}</value></transactionDate>
      <transactionCoding><transactionFormType>4</transactionFormType>
        <transactionCode>{code}</transactionCode><equitySwapInvolved>0</equitySwapInvolved></transactionCoding>
      <transactionAmounts>
        <transactionShares><value>{stueck}</value></transactionShares>
        <transactionPricePerShare><value>{preis}</value></transactionPricePerShare>
        <transactionAcquiredDisposedCode><value>{erworben}</value></transactionAcquiredDisposedCode>
      </transactionAmounts>
      <postTransactionAmounts><sharesOwnedFollowingTransaction><value>100000</value></sharesOwnedFollowingTransaction></postTransactionAmounts>
      <ownershipNature><directOrIndirectOwnership><value>D</value></directOrIndirectOwnership></ownershipNature>
    </nonDerivativeTransaction>
  </nonDerivativeTable>
</ownershipDocument>
"""


def _sec_zeit(tag, uhrzeit: str) -> str:
    """New-Yorker Ortszeit -> Schreibweise der SEC (UTC mit "Z"), wie im echten submissions-JSON."""
    ort = pd.Timestamp(f"{pd.Timestamp(tag):%Y-%m-%d}T{uhrzeit}", tz="America/New_York")
    return ort.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%S.000Z")


def demo_submissions_und_dokumente() -> tuple[dict, dict[str, bytes]]:
    zeilen, dokumente, nr = [], {}, 500
    for form, ende, filed, accn in _meldungstermine():
        zeilen.append(dict(accessionNumber=accn, filingDate=filed.strftime("%Y-%m-%d"),
                           reportDate=ende.strftime("%Y-%m-%d"),
                           acceptanceDateTime=_sec_zeit(filed, "16:20:00"),
                           form=form, items="", primaryDocument=f"demo-{ende:%Y%m%d}.htm",
                           primaryDocDescription=form))
        # Quartalszahlen per Pressemitteilung (8-K 2.02) eine Woche vor dem Bericht, vor Boersenbeginn
        pm = filed - pd.Timedelta(days=7)
        while pm.dayofweek >= 5:
            pm -= pd.Timedelta(days=1)
        nr += 1
        accn_pm = f"0009999999-{pm:%y}-{nr:06d}"
        basis = f"https://www.sec.gov/Archives/edgar/data/{CIK}/{accn_pm.replace('-', '')}/"
        dokumente[basis + "index.json"] = json.dumps({"directory": {"item": [
            {"name": "pm.htm"}, {"name": "demo-ex991.htm"}, {"name": "0009999999-index.htm"}]}}).encode()
        dokumente[basis + "demo-ex991.htm"] = _pressemitteilung(ende).encode()
        zeilen.append(dict(accessionNumber=accn_pm, filingDate=pm.strftime("%Y-%m-%d"),
                           reportDate=pm.strftime("%Y-%m-%d"), acceptanceDateTime=_sec_zeit(pm, "07:00:00"),
                           form="8-K", items="2.02,9.01", primaryDocument="pm.htm", primaryDocDescription="8-K"))
    for tag, zeit, items in ACHT_K_SONDER:
        nr += 1
        zeilen.append(dict(accessionNumber=f"0009999999-{tag[2:4]}-{nr:06d}", filingDate=tag, reportDate=tag,
                           acceptanceDateTime=_sec_zeit(tag, zeit), form="8-K", items=items,
                           primaryDocument="ereignis.htm", primaryDocDescription="8-K"))
    for eintrag in INSIDER:
        nr += 1
        tag = pd.Timestamp(eintrag[0])
        meldetag = tag + pd.offsets.BDay(2)                  # Form 4 muss in 2 Werktagen kommen
        accn = f"0001234567-{tag:%y}-{nr:06d}"
        zeilen.append(dict(accessionNumber=accn, filingDate=meldetag.strftime("%Y-%m-%d"),
                           reportDate=eintrag[0], acceptanceDateTime=_sec_zeit(meldetag, "18:30:00"),
                           form="4", items="", primaryDocument="xslF345X05/form4.xml",
                           primaryDocDescription="FORM 4"))
        url = f"https://www.sec.gov/Archives/edgar/data/{CIK}/{accn.replace('-', '')}/form4.xml"
        dokumente[url] = _form4_xml(*eintrag).encode("utf-8")
    zeilen.sort(key=lambda z: z["filingDate"], reverse=True)
    recent = {k: [z[k] for z in zeilen] for k in zeilen[0]}
    sub = {"cik": str(CIK), "name": NAME, "tickers": [TICKER], "exchanges": ["DEMO"],
           "filings": {"recent": recent, "files": []}}
    return sub, dokumente


def demo_abruf(url: str, kopf: dict) -> bytes:
    """Ersatz fuer das Internet: beantwortet SEC-URLs mit den Demo-Daten."""
    sub, dokumente = demo_submissions_und_dokumente()
    if url.endswith("company_tickers.json"):
        return json.dumps({"0": {"cik_str": CIK, "ticker": TICKER, "title": NAME}}).encode()
    if url.endswith(f"submissions/CIK{CIK:010d}.json"):
        return json.dumps(sub).encode()
    if url.endswith(f"companyfacts/CIK{CIK:010d}.json"):
        return json.dumps(demo_companyfacts()).encode()
    if url in dokumente:
        return dokumente[url]
    import urllib.error
    raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
