"""
63  Guidance Change Detector: Hat die Firma ihre eigene Prognose geaendert?
=======================================================================

Viele Firmen nennen in der Pressemitteilung zu den Quartalszahlen (8-K, Anhang "Exhibit 99.1")
eine Prognose ("Guidance"), z. B.:
    "For fiscal 2025, the Company now expects revenue of $6.1 billion to $6.3 billion
     and diluted EPS of $2.40 to $2.50."
Wird diese Spanne angehoben oder gesenkt, ist das oft wichtiger als die Quartalszahl selbst.

So arbeitet dieses Modul:
  1. lade_texte()          holt den Text von Exhibit 99.1 jeder 8-K mit Item 2.02 (oder 7.01)
  2. finde_guidance()      sucht Saetze mit Prognosewoertern ("expects", "outlook", "guidance" ...)
                           und liest daraus Kennzahl, Zeitraum und Spanne
  3. aenderungen()         vergleicht jede Prognose mit der vorherigen fuer dieselbe Kennzahl und
                           denselben Zeitraum: angehoben, gesenkt, bestaetigt

EHRLICH: Das ist Textsuche mit Regeln, keine KI. Sie findet die haeufigen englischen Standard-
formulierungen. Ungewoehnliche Saetze, Tabellen, Bilder und "bereinigte" Kennzahlen (non-GAAP)
werden teilweise falsch oder gar nicht erkannt. Deshalb steht bei jedem Fund der Originalsatz
dabei: Bitte stichprobenartig nachlesen, bevor du einem Ergebnis vertraust.
"""
from __future__ import annotations

import html
import json
import re

import numpy as np
import pandas as pd

from .hinweise import Hinweis

PROGNOSE_WOERTER = re.compile(
    r"\b(expects?|expected|anticipates?|outlook|guidance|projects?|forecasts?|now sees|sees|"
    r"raises?|raising|lowers?|lowering|reaffirms?|reaffirming|reiterates?|maintains?|withdraws?|"
    r"targets?)\b", re.I)
KENNZAHLEN = [
    ("eps", re.compile(r"\b(earnings per (?:diluted )?share|(?:diluted |adjusted |gaap )?eps|"
                       r"(?:net income|earnings) per diluted share)\b", re.I)),
    ("operative_marge", re.compile(r"\boperating margin\b", re.I)),
    ("bruttomarge", re.compile(r"\bgross margins?\b", re.I)),
    ("umsatz", re.compile(r"\b(revenues?|net sales|sales)\b", re.I)),
]
ZAHL = r"\$?\s?(\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)\s*(billion|million|bn|mn|m)?"
SPANNE = re.compile(ZAHL + r"\s*(?:to|and|-|–|—)\s*" + ZAHL, re.I)
EINZEL = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)\s*(billion|million|bn|mn|m)?", re.I)
PROZENT_SPANNE = re.compile(r"(\d+(?:\.\d+)?)\s*%?\s*(?:to|-|–|—)\s*(\d+(?:\.\d+)?)\s*(?:%|percent)", re.I)
PROZENT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|percent)", re.I)
QUARTALE = {"first": 1, "second": 2, "third": 3, "fourth": 4, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4}
FAKTOR = {"billion": 1e9, "bn": 1e9, "million": 1e6, "mn": 1e6, "m": 1e6}


# ---------------------------------------------------------------------------
# Text holen und saeubern
# ---------------------------------------------------------------------------
def html_zu_text(roh: bytes | str) -> str:
    t = roh.decode("utf-8", errors="ignore") if isinstance(roh, bytes) else roh
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    t = html.unescape(t).replace("\xa0", " ")
    return re.sub(r"\s+", " ", t).strip()


def saetze(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?;])\s+(?=[A-Z(•])", text) if s.strip()]


def exhibit_name(dateien: list[str]) -> str | None:
    """Dateiname von Exhibit 99.1 (Pressemitteilung) in einer Meldung."""
    kandidaten = [d for d in dateien if re.search(r"ex[-_]?99", d, re.I) and d.lower().endswith((".htm", ".html", ".txt"))]
    kandidaten.sort(key=lambda d: (not re.search(r"ex[-_]?99[-_.]?0?1", d, re.I), d))
    return kandidaten[0] if kandidaten else None


def lade_texte(client, cik, meldungen: pd.DataFrame, ab=None, max_meldungen: int = 40) -> pd.DataFrame:
    """Pressemitteilungen (8-K mit Item 2.02 oder 7.01) als Text. Spalten: verfuegbar_ab, accession, text"""
    m = meldungen[meldungen["form"].isin(["8-K", "8-K/A"])
                  & meldungen["items"].str.contains(r"2\.02|7\.01", regex=True)]
    if ab is not None:
        m = m[m["verfuegbar_ab"] >= pd.Timestamp(ab)]
    zeilen = []
    for _, z in m.head(max_meldungen).iterrows():
        index = json.loads(client.dokument(cik, z["accession"], "index.json").decode("utf-8"))
        dateien = [e["name"] for e in index.get("directory", {}).get("item", [])]
        name = exhibit_name(dateien) or z["dokument"]
        zeilen.append(dict(verfuegbar_ab=z["verfuegbar_ab"], accession=z["accession"],
                           text=html_zu_text(client.dokument(cik, z["accession"], name))))
    return pd.DataFrame(zeilen, columns=["verfuegbar_ab", "accession", "text"])


# ---------------------------------------------------------------------------
# Prognosen im Text finden
# ---------------------------------------------------------------------------
def _betrag(zahl: str, einheit: str | None, einheit_ersatz: str | None = None) -> float:
    w = float(zahl.replace(",", ""))
    e = (einheit or einheit_ersatz or "").lower()
    return w * FAKTOR.get(e, 1.0)


def zeitraum(satz: str, jahr_ersatz: int | None = None) -> str | None:
    """'Q4 2025', 'GJ 2025' oder None."""
    q = re.search(r"\b(first|second|third|fourth|1st|2nd|3rd|4th)[- ]quarter(?:\s+of)?(?:\s+(?:fiscal|fy))?\s*(?:year\s*)?(\d{4})?", satz, re.I)
    if q:
        jahr = q.group(2) or (str(jahr_ersatz) if jahr_ersatz else "")
        return f"Q{QUARTALE[q.group(1).lower()]} {jahr}".strip()
    j = re.search(r"\b(?:full[- ]year|fiscal(?: year)?|fy|year)\s*'?(\d{4}|\d{2})\b", satz, re.I) \
        or re.search(r"\b(\d{4})\s+(?:full[- ]year|fiscal year|outlook|guidance)\b", satz, re.I)
    if j:
        jahr = j.group(1)
        return f"GJ {'20' + jahr if len(jahr) == 2 else jahr}"
    if re.search(r"\b(full[- ]year|fiscal year|for the year)\b", satz, re.I) and jahr_ersatz:
        return f"GJ {jahr_ersatz}"
    return None


def aktion(satz: str) -> str:
    s = satz.lower()
    if re.search(r"\bwithdr[ae]w", s):
        return "zurueckgezogen"
    if re.search(r"\b(rais(e|es|ed|ing)|increas(e|es|ed|ing)) (its |the )?(full[- ]year |annual )?(outlook|guidance|forecast)", s):
        return "angehoben"
    if re.search(r"\b(lower(s|ed|ing)?|reduc(e|es|ed|ing)|cut(s|ting)?) (its |the )?(full[- ]year |annual )?(outlook|guidance|forecast)", s):
        return "gesenkt"
    if re.search(r"\b(reaffirm|reiterat|maintain|confirm)", s):
        return "bestaetigt"
    return ""


def finde_guidance(text: str, jahr_ersatz: int | None = None) -> list[dict]:
    """Alle Prognosen in einem Text. Je Fund: kennzahl, zeitraum, von, bis, mitte, aktion, satz"""
    funde = []
    for satz in saetze(text):
        if not PROGNOSE_WOERTER.search(satz) or len(satz) > 600:
            continue
        zr = zeitraum(satz, jahr_ersatz)
        # Position jeder Kennzahl im Satz; der Abschnitt bis zur naechsten Kennzahl gehoert ihr
        treffer = sorted((m.start(), m.end(), name) for name, rx in KENNZAHLEN for m in rx.finditer(satz))
        belegt, positionen = set(), []
        for start, ende, name in treffer:
            if any(start < e and ende > s for s, e in belegt):
                continue                                      # "net sales" nicht doppelt als "sales"
            belegt.add((start, ende))
            positionen.append((start, ende, name))
        for i, (start, ende, name) in enumerate(positionen):
            stop = positionen[i + 1][0] if i + 1 < len(positionen) else len(satz)
            abschnitt = satz[ende:stop]
            werte = _werte(name, abschnitt)
            if werte is None and i > 0:
                werte = _werte(name, satz[positionen[i - 1][1]:start])
            if werte is None and i == 0:
                werte = _werte(name, satz[:start])
            if werte is None:
                continue
            von, bis = werte
            funde.append(dict(kennzahl=name, zeitraum=zr, von=von, bis=bis, mitte=(von + bis) / 2,
                              aktion=aktion(satz), satz=satz))
        if aktion(satz) == "zurueckgezogen" and not any(f["satz"] == satz for f in funde):
            funde.append(dict(kennzahl="prognose", zeitraum=zr, von=np.nan, bis=np.nan, mitte=np.nan,
                              aktion="zurueckgezogen", satz=satz))
    # dieselbe Prognose kann im Text mehrfach stehen (Ueberschrift + Tabelle)
    eindeutig = {}
    for f in funde:
        eindeutig.setdefault((f["kennzahl"], f["zeitraum"], f["von"], f["bis"]), f)
    return list(eindeutig.values())


def _werte(kennzahl: str, abschnitt: str):
    if kennzahl in ("operative_marge", "bruttomarge"):
        m = PROZENT_SPANNE.search(abschnitt)
        if m:
            return float(m.group(1)), float(m.group(2))
        m = PROZENT.search(abschnitt)
        return (float(m.group(1)),) * 2 if m else None
    if "%" in abschnitt[:40] and not re.search(r"\$", abschnitt):
        return None                                           # "revenue growth of 5 % to 7 %" ist keine Betragsprognose
    m = SPANNE.search(abschnitt)
    if m and ("$" in m.group(0)):
        e1, e2 = m.group(2), m.group(4)
        von, bis = _betrag(m.group(1), e1, e2), _betrag(m.group(3), e2, e1)
        if kennzahl == "umsatz" and max(von, bis) < 1000:    # Umsatz ohne Einheit ist unplausibel
            return None
        return min(von, bis), max(von, bis)
    m = EINZEL.search(abschnitt)
    if m:
        w = _betrag(m.group(1), m.group(2))
        if kennzahl == "umsatz" and w < 1000:
            return None
        return w, w
    return None


# ---------------------------------------------------------------------------
# Aenderungen erkennen
# ---------------------------------------------------------------------------
def guidance_tabelle(texte: pd.DataFrame) -> pd.DataFrame:
    zeilen = []
    for _, z in texte.iterrows():
        for f in finde_guidance(z["text"], jahr_ersatz=pd.Timestamp(z["verfuegbar_ab"]).year):
            zeilen.append(dict(verfuegbar_ab=z["verfuegbar_ab"], accession=z["accession"], **f))
    spalten = ["verfuegbar_ab", "accession", "kennzahl", "zeitraum", "von", "bis", "mitte", "aktion", "satz"]
    return pd.DataFrame(zeilen, columns=spalten).sort_values("verfuegbar_ab").reset_index(drop=True)


def aenderungen(guidance: pd.DataFrame, toleranz: float = 0.005) -> pd.DataFrame:
    """Jede Prognose gegen die vorherige mit gleicher Kennzahl und gleichem Zeitraum.
    richtung: neu | angehoben | gesenkt | bestaetigt | zurueckgezogen; aenderung = relative
    Aenderung der Spannenmitte (bei Margen in Prozentpunkten)."""
    g = guidance.dropna(subset=["zeitraum"])
    zeilen = []
    for (kennzahl, zr), gruppe in g.groupby(["kennzahl", "zeitraum"]):
        gruppe = gruppe.sort_values("verfuegbar_ab").drop_duplicates("accession")   # je Meldung eine
        vorher = None
        marge = kennzahl.endswith("marge")
        for _, z in gruppe.iterrows():
            if vorher is None:
                richtung, d = "neu", np.nan
            else:
                d = z["mitte"] - vorher["mitte"] if marge else (
                    z["mitte"] / vorher["mitte"] - 1 if vorher["mitte"] else np.nan)
                grenze = 0.25 if marge else toleranz
                richtung = "angehoben" if d > grenze else "gesenkt" if d < -grenze else "bestaetigt"
            if z["aktion"] == "zurueckgezogen":
                richtung = "zurueckgezogen"
            zeilen.append(dict(verfuegbar_ab=z["verfuegbar_ab"], kennzahl=kennzahl, zeitraum=zr,
                               von=z["von"], bis=z["bis"], richtung=richtung, aenderung=d, satz=z["satz"]))
            vorher = z
    spalten = ["verfuegbar_ab", "kennzahl", "zeitraum", "von", "bis", "richtung", "aenderung", "satz"]
    return pd.DataFrame(zeilen, columns=spalten).sort_values("verfuegbar_ab").reset_index(drop=True)


def guidance_hinweise(aend: pd.DataFrame, stand=None, tage: int = 120) -> list[Hinweis]:
    if aend.empty:
        return []
    stand = pd.Timestamp(stand) if stand is not None else aend["verfuegbar_ab"].max()
    a = aend[(aend["verfuegbar_ab"] <= stand) & (aend["verfuegbar_ab"] > stand - pd.Timedelta(days=tage))]
    out = []
    for _, z in a[a["richtung"].isin(["angehoben", "gesenkt", "zurueckgezogen"])].iterrows():
        stufe = "info" if z["richtung"] == "angehoben" else "warnung"
        d = "" if pd.isna(z["aenderung"]) else (f" ({z['aenderung']:+.1f} Pp.)" if z["kennzahl"].endswith("marge")
                                                 else f" ({z['aenderung']:+.1%})")
        out.append(Hinweis(63, stufe, f"Prognose {z['kennzahl']} {z['zeitraum']} {z['richtung']}{d}, "
                                      f"bekannt ab {z['verfuegbar_ab']:%Y-%m-%d}"))
    return out
