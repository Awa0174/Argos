"""
35  Central Bank Language Analyzer
=================================

Liest Texte der Fed und der EZB und misst zwei Dinge:
  1. Haltung:  zaehlt "falkenhafte" (straffere Geldpolitik, hoehere Zinsen) und "taubenhafte"
               (lockerere Geldpolitik, tiefere Zinsen) Formulierungen.
               haltung = (Falke - Taube) / (Falke + Taube), zwischen -1 (sehr taubenhaft) und +1.
  2. Aenderung: wie stark sich der Text gegenueber dem letzten Text derselben Bank veraendert hat,
               und WELCHE Saetze neu sind oder fehlen. Zentralbanken aendern Statements sehr
               vorsichtig - schon ein neuer Halbsatz ist oft die eigentliche Nachricht.

Warum kein KI-Sprachmodell? Auf deinem Laptop (keine CUDA-Grafikkarte) laufen grosse Modelle nicht
sinnvoll. Ein Woerterbuch ist durchschaubar, schnell und du kannst jede Wertung nachpruefen.
Spaetere Ausbaustufe: ein kleines Finanz-Sprachmodell auf der CPU (siehe Anleitung).

Texte ablegen (ein Text pro Datei, Dateiname = Tag der VEROEFFENTLICHUNG):
    zentralbank_texte/FED/2025-01-29.txt
    zentralbank_texte/EZB/2025-01-30.txt
Achtung bei Protokollen (Minutes): die erscheinen ca. 3 Wochen nach der Sitzung. Dateiname =
Erscheinungstag, nicht Sitzungstag, sonst schaut der Backtest in die Zukunft.

Fed-Statements laden:  fed_statements_herunterladen()  (holt die Texte von federalreserve.gov)
"""
from __future__ import annotations

import difflib
import html
import re
import time
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

from makro_daten import auf_handelstage

TEXT_ORDNER = Path(__file__).parent / "zentralbank_texte"

# Formulierungen auf Englisch, so wie sie in Fed- und EZB-Texten vorkommen.
# Laengere Formulierungen haben Vorrang: "less restrictive" zaehlt NICHT zusaetzlich als "restrictive".
FALKE = [
    "raise the target range", "raised the target range", "increase the target range",
    "increased the target range", "additional policy firming", "further policy firming",
    "ongoing increases", "further increases", "inflation remains elevated", "inflation remained elevated",
    "elevated inflation", "upside risks to inflation", "highly attentive to inflation risks",
    "inflationary pressures", "persistent inflation", "tight labor market", "labor market remains tight",
    "restrictive", "sufficiently restrictive", "tightening", "tighten", "hike", "hikes",
    "reduce its holdings", "reducing its holdings", "balance sheet reduction",
    "raise the three key ecb interest rates", "increase the three key ecb interest rates",
    "raised the three key ecb interest rates", "upside risks", "too high for too long",
    "remain vigilant", "robust", "strong",
]
TAUBE = [
    "lower the target range", "lowered the target range", "decrease the target range",
    "reduce the target range", "lower the three key ecb interest rates",
    "lowered the three key ecb interest rates", "less restrictive", "easing", "ease", "cut", "cuts",
    "accommodative", "accommodation", "downside risks", "weakened", "softened", "slowed", "moderated",
    "inflation has eased", "labor market conditions have eased", "unemployment has moved up",
    "patient", "support the economy", "asset purchases", "increase its holdings", "subdued",
    "below 2 percent", "below target", "disinflation", "disinflationary",
]


_MUSTER = [(p, re.compile(r"\b" + re.escape(p) + r"\b"), +1) for p in FALKE] + \
          [(p, re.compile(r"\b" + re.escape(p) + r"\b"), -1) for p in TAUBE]
_MUSTER.sort(key=lambda x: len(x[0]), reverse=True)


def bereinigen(text: str) -> str:
    text = html.unescape(text)
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def saetze(text: str) -> list[str]:
    teile = re.split(r"(?<=[.!?])\s+(?=[A-Z])", bereinigen(text))
    return [s.strip() for s in teile if len(s.strip()) > 20]


def haltung(text: str) -> dict:
    """Zaehlt Falken- und Taubenformulierungen. Ergebnis mit den Fundstellen zum Nachpruefen."""
    t = bereinigen(text).lower()
    belegt = np.zeros(len(t) + 1, dtype=bool)
    falke, taube = [], []
    for phrase, muster, richtung in _MUSTER:
        for treffer in muster.finditer(t):
            a, b = treffer.span()
            if belegt[a:b].any():
                continue                      # schon von einer laengeren Formulierung erfasst
            belegt[a:b] = True
            (falke if richtung > 0 else taube).append(phrase)
    f, d = len(falke), len(taube)
    return {"falke": f, "taube": d, "haltung": (f - d) / (f + d) if f + d else 0.0,
            "woerter": len(t.split()), "falke_woerter": falke, "taube_woerter": taube}


def vergleiche(alt: str, neu: str) -> dict:
    """Was hat sich zwischen zwei Texten geaendert?"""
    a, n = saetze(alt), saetze(neu)
    aehnlich = difflib.SequenceMatcher(None, a, n).ratio()
    return {"aehnlichkeit": aehnlich,
            "neue_saetze": [s for s in n if s not in a],
            "entfernte_saetze": [s for s in a if s not in n],
            "haltung_aenderung": haltung(neu)["haltung"] - haltung(alt)["haltung"]}


def lade_texte(ordner: str | Path = TEXT_ORDNER) -> pd.DataFrame:
    """Alle Texte aus zentralbank_texte/<BANK>/<JJJJ-MM-TT>*.txt (oder .htm/.html)."""
    zeilen = []
    for datei in sorted(Path(ordner).glob("*/*")):
        m = re.match(r"(\d{4}-\d{2}-\d{2})", datei.name)
        if not m or datei.suffix.lower() not in (".txt", ".htm", ".html"):
            continue
        zeilen.append({"bank": datei.parent.name.upper(), "datum": pd.Timestamp(m.group(1)),
                       "datei": datei.name, "text": datei.read_text(encoding="utf-8", errors="replace")})
    return pd.DataFrame(zeilen, columns=["bank", "datum", "datei", "text"])


def analyse(texte: pd.DataFrame) -> pd.DataFrame:
    """Je Text: Haltung, Aenderung zum vorigen Text derselben Bank, Aehnlichkeit."""
    zeilen = []
    for bank, gruppe in texte.sort_values("datum").groupby("bank"):
        vorher = None
        for _, z in gruppe.iterrows():
            h = haltung(z["text"])
            zeile = {"bank": bank, "datum": z["datum"], "datei": z["datei"], "haltung": h["haltung"],
                     "falke": h["falke"], "taube": h["taube"], "woerter": h["woerter"],
                     "aenderung": np.nan, "aehnlichkeit": np.nan, "neue_saetze": 0}
            if vorher is not None:
                v = vergleiche(vorher, z["text"])
                zeile.update(aenderung=v["haltung_aenderung"], aehnlichkeit=v["aehnlichkeit"],
                             neue_saetze=len(v["neue_saetze"]))
            zeilen.append(zeile)
            vorher = z["text"]
    return pd.DataFrame(zeilen)


def haltung_taeglich(analyse_tabelle: pd.DataFrame, bank: str, handelstage: pd.DatetimeIndex,
                     uhrzeit: str | None, glaetten: int = 1) -> pd.Series:
    """Haltung je Handelstag, gueltig ab dem Tag der Veroeffentlichung (nicht frueher).
    glaetten: Mittel ueber die letzten n Texte (1 = nur der letzte)."""
    t = analyse_tabelle[analyse_tabelle["bank"] == bank.upper()].set_index("datum")["haltung"].sort_index()
    t = t.rolling(glaetten, min_periods=1).mean()
    return auf_handelstage(t, handelstage, uhrzeit)


# ---------------------------------------------------------------------------
# Fed-Statements von federalreserve.gov laden (auf deinem Laptop ausfuehren)
# ---------------------------------------------------------------------------
FED_SEITEN = ["https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"]
FED_HISTORISCH = "https://www.federalreserve.gov/monetarypolicy/fomchistorical{jahr}.htm"
_LINK = re.compile(r"/newsevents/pressreleases/monetary(\d{8})a\.htm")


def _hole(url: str) -> str:
    anfrage = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Lernprojekt)"})
    with urllib.request.urlopen(anfrage, timeout=60) as antwort:
        return antwort.read().decode("utf-8", "replace")


def fed_statements_herunterladen(ab_jahr: int = 2006, ordner: str | Path = TEXT_ORDNER,
                                 pause: float = 1.0) -> int:
    """Sucht auf den FOMC-Kalenderseiten die Links zu den Statements und speichert jeden Text als
    zentralbank_texte/FED/<Datum>.txt. Schon vorhandene Dateien werden uebersprungen.
    Rueckgabe: Anzahl neu gespeicherter Texte. Statements stammen vom selben Tag wie die
    Entscheidung (14:00 New York), das Datum im Link ist also der Veroeffentlichungstag."""
    ziel = Path(ordner) / "FED"
    ziel.mkdir(parents=True, exist_ok=True)
    seiten = list(FED_SEITEN)
    heute = pd.Timestamp.today().year
    seiten += [FED_HISTORISCH.format(jahr=j) for j in range(ab_jahr, heute - 4)]
    daten = set()
    for url in seiten:
        try:
            daten |= set(_LINK.findall(_hole(url)))
        except Exception as fehler:          # einzelne Jahresseite fehlt -> weiter
            print(f"  uebersprungen: {url} ({fehler})")
        time.sleep(pause)
    neu = 0
    for d in sorted(daten):
        if int(d[:4]) < ab_jahr:
            continue
        datei = ziel / f"{d[:4]}-{d[4:6]}-{d[6:]}.txt"
        if datei.exists():
            continue
        try:
            roh = _hole(f"https://www.federalreserve.gov/newsevents/pressreleases/monetary{d}a.htm")
        except Exception as fehler:
            print(f"  Fehler bei {d}: {fehler}")
            continue
        absaetze = [bereinigen(p) for p in re.findall(r"(?is)<p[^>]*>(.*?)</p>", roh)]
        text = "\n\n".join(p for p in absaetze if len(p) > 40)
        if text:
            datei.write_text(text, encoding="utf-8")
            neu += 1
        time.sleep(pause)
    return neu
