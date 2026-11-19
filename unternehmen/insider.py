"""
65  Insider Transaction Monitor: Kaeufe und Verkaeufe von Vorstaenden und Direktoren
================================================================================

Wer im Vorstand oder Aufsichtsrat ("Director") sitzt oder mehr als 10 % haelt, muss jeden
Handel in eigenen Aktien innerhalb von zwei Werktagen per Form 4 melden.

Was davon ist aussagekraeftig? (Forschung grob zusammengefasst, keine Garantie)
  * Kaeufe an der Boerse (Code P) mit eigenem Geld: am ehesten ein Signal. Besonders, wenn
    mehrere Insider kurz hintereinander kaufen ("Cluster").
  * Verkaeufe (Code S): viele harmlose Gruende (Steuern, Hauskauf, Streuung). Viele laufen ueber
    vorab festgelegte Plaene nach Regel 10b5-1 - die sagen fast nichts.
  * Zuteilungen (A), Optionsausuebung (M), Steuereinbehalt (F), Schenkungen (G): Verguetung bzw.
    Technik, kein Signal.

Zeitpunkt: Fuer Backtests zaehlt, wann die MELDUNG kam (verfuegbar_ab), nicht der Handelstag.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET

import pandas as pd

from .hinweise import Hinweis

CODES = {
    "P": "Kauf an der Boerse", "S": "Verkauf an der Boerse", "A": "Zuteilung (Verguetung)",
    "M": "Optionsausuebung", "X": "Optionsausuebung", "F": "Steuereinbehalt", "G": "Schenkung",
    "D": "Rueckgabe an die Firma", "C": "Umwandlung", "J": "Sonstiges", "I": "Ermessenstransaktion",
    "W": "Erbschaft", "K": "Tauschgeschaeft", "V": "freiwillig gemeldet",
}


def _text(knoten, pfad: str, ersatz=None):
    """Wert aus <pfad><value>...</value></pfad> oder <pfad>...</pfad>."""
    k = knoten.find(pfad)
    if k is None:
        return ersatz
    v = k.find("value")
    text = (v.text if v is not None else k.text) or ""
    return text.strip() or ersatz


def _ja(wert) -> bool:
    return str(wert).strip().lower() in ("1", "true")


def _zahl(wert) -> float:
    try:
        return float(str(wert).replace(",", ""))
    except (TypeError, ValueError):
        return float("nan")


def lese_form4(xml: bytes | str) -> list[dict]:
    """Form-4-XML -> Liste von Transaktionen (nur Aktien, Tabelle 'nonDerivative').

    Schluessel: name, rolle, ist_direktor, ist_officer, ist_10_prozent, datum, code, art,
                stueck, preis, wert, erworben, plan_10b5_1, direkt
    """
    wurzel = ET.fromstring(xml)
    besitzer = wurzel.findall("reportingOwner")
    namen, rollen = [], []
    flags = dict(ist_direktor=False, ist_officer=False, ist_10_prozent=False)
    for b in besitzer:
        namen.append(_text(b, "reportingOwnerId/rptOwnerName", "?"))
        rel = b.find("reportingOwnerRelationship")
        if rel is None:
            continue
        d, o, z = (_ja(_text(rel, x, "0")) for x in ("isDirector", "isOfficer", "isTenPercentOwner"))
        flags["ist_direktor"] |= d
        flags["ist_officer"] |= o
        flags["ist_10_prozent"] |= z
        titel = _text(rel, "officerTitle")
        rollen.append(titel if o and titel else "Director" if d else "10%-Eigner" if z else "Sonstige")
    # 10b5-1-Plan: seit 2023 eigenes Feld, vorher nur in Fussnoten erwaehnt
    fussnoten = " ".join((f.text or "") for f in wurzel.iter("footnote")).lower()
    plan = _ja(_text(wurzel, "aff10b5One", "0")) or "10b5-1" in fussnoten

    out = []
    for t in wurzel.iter("nonDerivativeTransaction"):
        code = _text(t, "transactionCoding/transactionCode", "?")
        stueck = _zahl(_text(t, "transactionAmounts/transactionShares"))
        preis = _zahl(_text(t, "transactionAmounts/transactionPricePerShare"))   # fehlt -> NaN (unbekannt)
        out.append(dict(name=" / ".join(namen), rolle=" / ".join(sorted(set(rollen))) or "?", **flags,
                        datum=pd.Timestamp(_text(t, "transactionDate")), code=code,
                        art=CODES.get(code, code), stueck=stueck, preis=preis, wert=stueck * preis,
                        erworben=_text(t, "transactionAmounts/transactionAcquiredDisposedCode") == "A",
                        plan_10b5_1=plan,
                        direkt=_text(t, "ownershipNature/directOrIndirectOwnership", "D") == "D"))
    return out


def form4_meldungen(meldungen: pd.DataFrame, ab=None) -> pd.DataFrame:
    m = meldungen[meldungen["form"].isin(["4", "4/A"])]
    if ab is not None:
        m = m[m["verfuegbar_ab"] >= pd.Timestamp(ab)]
    return m


def roh_dokument(primaer: str) -> str:
    """Die SEC zeigt Form 4 als HTML-Ansicht 'xslF345X05/datei.xml'. Das Roh-XML hat
    denselben Namen ohne den Ordner davor."""
    return primaer.split("/", 1)[1] if primaer.startswith("xsl") and "/" in primaer else primaer


def insider_transaktionen(client, cik, meldungen: pd.DataFrame, ab=None, max_meldungen: int = 300) -> pd.DataFrame:
    """Holt und liest alle Form-4-Meldungen ab 'ab' (hoechstens max_meldungen, neueste zuerst).
    Jede Meldung ist eine Anfrage bei der SEC; einmal Geladenes kommt danach aus dem Cache."""
    zeilen = []
    for _, m in form4_meldungen(meldungen, ab).head(max_meldungen).iterrows():
        try:
            transaktionen = lese_form4(client.dokument(cik, m["accession"], roh_dokument(m["dokument"])))
        except ET.ParseError:
            continue                                   # kaputtes oder fremdes Format: ueberspringen
        for t in transaktionen:
            zeilen.append(dict(t, verfuegbar_ab=m["verfuegbar_ab"], accession=m["accession"]))
    return tabelle(zeilen)


def tabelle(zeilen: list[dict]) -> pd.DataFrame:
    spalten = ["verfuegbar_ab", "datum", "name", "rolle", "code", "art", "stueck", "preis", "wert",
               "erworben", "plan_10b5_1", "ist_direktor", "ist_officer", "ist_10_prozent", "direkt", "accession"]
    t = pd.DataFrame(zeilen, columns=spalten)
    return t.sort_values("verfuegbar_ab").reset_index(drop=True)


def auswertung(transaktionen: pd.DataFrame, stand=None, tage: int = 90, cluster_tage: int = 30,
               cluster_mindestens: int = 3) -> dict:
    """Zusammenfassung der letzten 'tage' Tage bis 'stand' (nach Meldedatum).

    kaufwert / verkaufswert   Boersenkaeufe (P) bzw. -verkaeufe (S) in USD, Planverkaeufe getrennt
    kaeufer                   Anzahl verschiedener Insider mit Boersenkauf
    cluster                   True, wenn mindestens 'cluster_mindestens' verschiedene Insider
                              innerhalb von 'cluster_tage' Tagen an der Boerse gekauft haben
    """
    t = transaktionen
    stand = pd.Timestamp(stand) if stand is not None else (t["verfuegbar_ab"].max() if len(t) else pd.Timestamp.today())
    t = t[(t["verfuegbar_ab"] <= stand) & (t["verfuegbar_ab"] > stand - pd.Timedelta(days=tage))]
    kauf = t[t["code"] == "P"].sort_values("verfuegbar_ab")
    verkauf = t[t["code"] == "S"]
    cluster, cluster_ende = False, None
    for ende in kauf["verfuegbar_ab"]:
        fenster = kauf[(kauf["verfuegbar_ab"] <= ende) & (kauf["verfuegbar_ab"] > ende - pd.Timedelta(days=cluster_tage))]
        if fenster["name"].nunique() >= cluster_mindestens:
            cluster, cluster_ende = True, ende          # erster Tag, an dem der Cluster bekannt war
            break
    return dict(stand=stand, tage=tage, kaufwert=kauf["wert"].sum(), kaeufer=kauf["name"].nunique(),
                verkaufswert=verkauf.loc[~verkauf["plan_10b5_1"], "wert"].sum(),
                verkaufswert_plan=verkauf.loc[verkauf["plan_10b5_1"], "wert"].sum(),
                verkaeufer=verkauf.loc[~verkauf["plan_10b5_1"], "name"].nunique(),
                cluster=cluster, cluster_bekannt_ab=cluster_ende)


def insider_hinweise(transaktionen: pd.DataFrame, stand=None, tage: int = 90) -> list[Hinweis]:
    if transaktionen.empty:
        return []
    a = auswertung(transaktionen, stand, tage)
    out = []
    if a["cluster"]:
        out.append(Hinweis(65, "info", f"Cluster-Kauf: {a['kaeufer']} Insider kauften an der Boerse fuer "
                                       f"{a['kaufwert'] / 1e6:,.2f} Mio. USD (letzte {tage} Tage, bekannt ab "
                                       f"{a['cluster_bekannt_ab']:%Y-%m-%d}). Moeglicher positiver Hinweis, "
                                       "viele andere Erklaerungen moeglich."))
    elif a["kaufwert"] > 0:
        out.append(Hinweis(65, "info", f"{a['kaeufer']} Insider kauften an der Boerse fuer "
                                       f"{a['kaufwert'] / 1e6:,.2f} Mio. USD (letzte {tage} Tage)"))
    if a["verkaufswert"] > 0 and a["verkaufswert"] > 2 * a["kaufwert"]:
        out.append(Hinweis(65, "beobachten", f"{a['verkaeufer']} Insider verkauften ausserhalb von 10b5-1-Plaenen fuer "
                                             f"{a['verkaufswert'] / 1e6:,.2f} Mio. USD (letzte {tage} Tage)"))
    return out
