"""
Stimmung und Stimmungswandel (Kategorie E, Idee 49: Sentiment Shift Analyzer)
=============================================================================

1. Stimmung einer Meldung (stimmung_text): ein kleines eigenes Finanz-Woerterbuch (Deutsch und
   Englisch) mit positiven ("steigt", "Rekordhoch", "beats") und negativen Begriffen ("bricht ein",
   "Gewinnwarnung", "slump"). Steht kurz davor eine Verneinung ("nicht", "kein", "no", "not"),
   dreht sich der Treffer um.
       stimmung = (positiv - negativ) / (positiv + negativ)     von -1 bis +1, 0 = neutral/keine Treffer

2. Verlauf (stimmungsverlauf): je Tag (oder Handelstag) der Durchschnitt - GEDAEMPFT, damit ein
   Tag mit nur einer Meldung nicht gleich +1 zeigt:  summe / (anzahl + DAEMPFUNG).
   Gib am besten nur Originale (dubletten.py) oder unabhaengige Meldungen (unabhaengigkeit.py)
   hinein - sonst zaehlt eine Agenturmeldung 50-fach.

3. Wandel (stimmungswandel): Vergleicht die kurzfristige mit der langfristigen Stimmung
   (exponentielle Durchschnitte ueber 5 und 60 Tage) und teilt durch die uebliche Groesse dieses
   Abstands in den 60 Tagen davor:
       z = (kurz - lang) / Streuung(kurz - lang)      |z| > 2 -> deutlicher Stimmungswandel
   Alles rechnet nur mit der Vergangenheit (ewm, rolling) - kein Blick in die Zukunft.

Ehrlich: Woerterbuch-Stimmung ist grob. Ironie, Zusammenhang ("Zinssenkung" ist fuer Aktien gut,
fuer den Euro eher schlecht) und Fachsprache versteht sie nicht. Sie ist als ERGAENZENDER
Indikator gedacht (Bewertung N in deiner Liste) und muss sich in der Validierung beweisen.

Werkzeuge:
  stimmung_text(text) -> (stimmung, treffer_positiv, treffer_negativ)
  bewerte_stimmung(meldungen) -> Tabelle
  stimmungsverlauf(tabelle, handelstage=None), stimmungswandel(verlauf)
  erwaehnt(meldungen, muster)  nur Meldungen zu einem Thema, z. B. r"gold|goldpreis"
"""
from __future__ import annotations

import re
from datetime import timedelta

import numpy as np
import pandas as pd

from nachrichten.meldung import Meldung, auf_handelstage, verfuegbar_ab
from nachrichten.textwerkzeuge import normalisiere, woerter

DAEMPFUNG = 2.0
VERNEINUNG_ABSTAND = 3

POSITIV = """
steig* stieg* gestiegen zuleg* legte legten erhol* rekordhoch* rekordgewinn* uebertr* aufschwung hausse
rally rallye wachstum wachs* optimis* robust* hochgestuft hochstuf* kaufempfehlung verbesser* boom*
beflueg* gewinnsprung zuversicht* plus gewinne gewinnen gewann
rise rises rising rose risen gain gains gained surg* jump* soar* rall* recover* rebound*
outperform* upgrad* beat beats exceed* improv* optimism optimistic bullish upbeat strong stronger
strength boost* boom* growth expand* expansion confidence higher
""".split()

NEGATIV = """
fall* faell* fiel gefallen bricht brachen sink* sank gesunken verlust* einbruch* einbrech* eingebrochen rutsch* absturz*
abstuerz* crash* krise* rezession* insolvenz* pleite* gewinnwarnung* schwach* schwaech* enttaeusch*
sorge* angst* aengste* abgestuft herabgestuft abstuf* herabstuf* verkaufsempfehlung abschwung baisse
minus belast* einbussen pessimis* talfahrt kursrutsch
drop* declin* plung* slump* tumbl* loss losses lost weak* miss misses missed downgrad* recession*
crisis fear* concern* worr* bankrupt* default* bearish pessimis* slowdown sell-off selloff
plummet* sink sinks sank downturn warning warns warned lower
""".split()

VERNEINUNGEN = {"nicht", "kein", "keine", "keinen", "keiner", "keinem", "ohne", "nie", "niemals", "weder",
                "no", "not", "never", "without", "nor", "didn", "doesn", "isn", "wasn", "aren", "won", "hardly"}


def _teile(liste):
    exakt = {w for w in liste if not w.endswith("*")}
    praefix = tuple(sorted(w[:-1] for w in liste if w.endswith("*")))
    return exakt, praefix


def _vorbereiten(liste):
    """Umlaute wie im Text ausschreiben (ä -> ae), Sternchen behalten."""
    return [normalisiere(w.replace("*", "")) + ("*" if w.endswith("*") else "") for w in liste]


_POS_EXAKT, _POS_PRAEFIX = _teile(_vorbereiten(POSITIV))
_NEG_EXAKT, _NEG_PRAEFIX = _teile(_vorbereiten(NEGATIV))


def _passt(wort: str, exakt: set, praefix: tuple) -> bool:
    return wort in exakt or wort.startswith(praefix)


def stimmung_text(text: str) -> tuple[float, int, int]:
    """-> (stimmung von -1 bis +1, positive Treffer, negative Treffer)."""
    tokens = woerter(text, ohne_fuellwoerter=False)
    pos = neg = 0
    for i, w in enumerate(tokens):
        p = _passt(w, _POS_EXAKT, _POS_PRAEFIX)
        n = _passt(w, _NEG_EXAKT, _NEG_PRAEFIX)
        if p == n:                                # kein Treffer oder beides (mehrdeutig) -> ignorieren
            continue
        verneint = any(t in VERNEINUNGEN for t in tokens[max(0, i - VERNEINUNG_ABSTAND):i])
        if p != verneint:
            pos += 1
        else:
            neg += 1
    gesamt = pos + neg
    return (round((pos - neg) / gesamt, 4) if gesamt else 0.0), pos, neg


def bewerte_stimmung(meldungen: list[Meldung], verzoegerung: timedelta = timedelta(0)) -> pd.DataFrame:
    """Tabelle: id, verfuegbar_ab, stimmung, positiv, negativ."""
    zeilen = []
    for m in meldungen:
        s, p, n = stimmung_text(m.inhalt)
        zeilen.append({"id": m.id, "verfuegbar_ab": verfuegbar_ab(m, verzoegerung), "stimmung": s,
                       "positiv": p, "negativ": n})
    df = pd.DataFrame(zeilen, columns=["id", "verfuegbar_ab", "stimmung", "positiv", "negativ"])
    df["verfuegbar_ab"] = pd.to_datetime(df["verfuegbar_ab"], utc=True)
    return df


def erwaehnt(meldungen: list[Meldung], muster: str) -> list[Meldung]:
    """Nur Meldungen, deren (normalisierter) Titel oder Text das Muster enthaelt.
    Beispiel: erwaehnt(ms, r"\\bgold|goldpreis|feinunze")"""
    rx = re.compile(muster)
    return [m for m in meldungen if rx.search(normalisiere(m.inhalt))]


def stimmungsverlauf(tabelle: pd.DataFrame, handelstage: pd.DatetimeIndex | None = None,
                     daempfung: float = DAEMPFUNG, nur_mit_treffern: bool = True) -> pd.DataFrame:
    """Tabelle aus bewerte_stimmung() -> je Tag: anzahl, stimmung (gedaempfter Durchschnitt).
    Mit handelstage: jede Meldung zaehlt fuer den ersten Handelstag, an dessen Schluss sie bekannt
    war (meldung.auf_handelstage). Tage ohne Meldungen fehlen nicht, sondern haben anzahl 0 und
    stimmung NaN - 'keine Nachricht' ist nicht dasselbe wie 'neutrale Nachricht'."""
    t = tabelle
    if nur_mit_treffern and {"positiv", "negativ"} <= set(t.columns):
        t = t[(t["positiv"] + t["negativ"]) > 0]
    if handelstage is not None:
        tage = auf_handelstage(list(t["verfuegbar_ab"]), handelstage)
        index = pd.DatetimeIndex(handelstage).normalize()
    else:
        tage = pd.DatetimeIndex(pd.to_datetime(t["verfuegbar_ab"], utc=True)).tz_localize(None).normalize()
        index = pd.date_range(tage.min(), tage.max(), freq="D") if len(tage) else pd.DatetimeIndex([])
    t = t.assign(tag=tage).dropna(subset=["tag"])
    g = t.groupby("tag")["stimmung"]
    erg = pd.DataFrame({"anzahl": g.size(), "summe": g.sum()}).reindex(index)
    erg["anzahl"] = erg["anzahl"].fillna(0).astype(int)
    erg["stimmung"] = np.where(erg["anzahl"] > 0, erg["summe"] / (erg["anzahl"] + daempfung), np.nan)
    return erg[["anzahl", "stimmung"]]


def stimmungswandel(verlauf: pd.DataFrame, kurz: int = 5, lang: int = 60, min_tage: int = 20,
                    schwelle: float = 2.0) -> pd.DataFrame:
    """Verlauf -> zusaetzlich stimmung_kurz, stimmung_lang, z, wandel (+1 Aufhellung, -1 Eintruebung, 0).
    Nur Vergangenheit: der Wert am Tag t nutzt nur Tage bis t."""
    s = verlauf["stimmung"]
    erg = verlauf.copy()
    erg["stimmung_kurz"] = s.ewm(span=kurz, ignore_na=True, min_periods=1).mean()
    erg["stimmung_lang"] = s.ewm(span=lang, ignore_na=True, min_periods=min_tage).mean()
    abstand = erg["stimmung_kurz"] - erg["stimmung_lang"]
    # Uebliche Groesse dieses Abstands in den Tagen DAVOR (shift: der heutige Ausreisser soll
    # seinen eigenen Massstab nicht aufblaehen)
    streuung = abstand.rolling(lang, min_periods=min_tage).std().shift(1)
    erg["z"] = abstand / streuung.replace(0, np.nan)
    erg["wandel"] = np.select([erg["z"] > schwelle, erg["z"] < -schwelle], [1, -1], 0)
    return erg
