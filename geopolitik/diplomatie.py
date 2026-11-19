"""
57  Diplomatic Reaction Analyzer
================================

Wertet politische Erklaerungen und echte wirtschaftliche Gegenmassnahmen GEMEINSAM aus.
Die Kernfrage fuer den Handel: Wenn eine Regierung droht, folgt dann auch eine Massnahme?

  eskalationsstufe()      ordnet einen Satz/Text einer Stufe zu (Woerterliste Deutsch + Englisch)
  klassifiziere()         macht das fuer eine ganze Tabelle von Aussagen
  glaubwuerdigkeit()      Anteil der Drohungen je Akteur, auf die wirklich eine Massnahme folgte
  vergeltung()            Massnahme A -> B, danach Gegenmassnahme B -> A?
  eskalations_reihe()     hoechste Stufe der letzten Tage je Handelstag (fuer Strategien)

Eskalationsleiter:
  -1 Entspannung (Einigung, Aufhebung, Gespraeche vereinbart)
   0 neutral
   1 Besorgnis
   2 Kritik / Verurteilung / Protest
   3 Drohung (auch "schliesst Gegenmassnahmen nicht aus")
   4 konkrete Gegenmassnahme angekuendigt
   5 Gegenmassnahme beschlossen / in Kraft

Ehrlich: Eine Woerterliste versteht keine Ironie und keinen Kontext. Sie ist transparent und
pruefbar; fuer echte Texte die Treffer (Spalte 'treffer') stichprobenartig gegenlesen.
"""
from __future__ import annotations

import re

import pandas as pd

from geopolitik.grundlagen import auf_handelstage, nur_datum, zeitpunkt_utc

STUFEN_MUSTER = {
    5: [r"tritt in kraft", r"treten in kraft", r"verh[äa]ngt", r"beschlossen", r"\bimposed\b",
        r"\btakes? effect", r"\bwent into effect", r"\benacted", r"\bhas imposed"],
    4: [r"wird .{0,40}(z[öo]lle|sanktionen|gegenma[ßs]nahmen) (einf[üu]hren|verh[äa]ngen|erheben)",
        r"k[üu]ndigt .{0,40}(gegenma[ßs]nahmen|z[öo]lle|sanktionen) an", r"\bwill impose",
        r"\bannounce[sd]? (retaliatory|counter|new) (tariffs|measures|sanctions)", r"\bplans? to impose",
        r"gegenma[ßs]nahmen angek[üu]ndigt"],
    3: [r"droht", r"drohung", r"\bwarn(s|ed|t)?\b", r"\bthreat", r"wird nicht tatenlos", r"\bconsequences",
        r"konsequenzen", r"nicht ausschlie[ßs]en", r"schlie[ßs]t .{0,40} nicht aus", r"\bnot rul(e|ing) out",
        r"\bdoes not rule out", r"alle optionen", r"\ball options", r"\bresolutely", r"entschlossen reagieren",
        r"\bretaliat"],
    2: [r"verurteil", r"\bcondemn", r"\bprotest", r"kritisier", r"\bcriticiz", r"einbestellt", r"\bsummon",
        r"inakzeptabel", r"\bunacceptable", r"\bdeplor", r"zur[üu]ckgewiesen", r"\breject"],
    1: [r"besorgt", r"besorgnis", r"\bconcern", r"bedauer", r"\bregret", r"beobachten .{0,20} genau",
        r"\bmonitor(ing)? closely"],
    -1: [r"einigung", r"\bagreement", r"\bdeal\b", r"aufgehoben", r"\blift(s|ed)?\b", r"\bpause[sd]?\b",
         r"ausgesetzt", r"\bsuspend", r"gespr[äa]che vereinbart", r"\btruce", r"waffenruhe", r"\bceasefire",
         r"\bde-?escalat", r"deeskal"],
}
# Verneinung direkt davor macht aus einer Massnahme/Drohung hoechstens Besorgnis ("will not impose")
VERNEINUNG = re.compile(r"\b(nicht|keine?n?|kein|not|no|never|nie)\s+(\w+\s+){0,2}$", re.IGNORECASE)
_KOMPILIERT = {stufe: [re.compile(m, re.IGNORECASE) for m in liste] for stufe, liste in STUFEN_MUSTER.items()}


def eskalationsstufe(text: str) -> tuple[int, list[str]]:
    """Hoechste gefundene Stufe und die Treffer. Entspannung (-1) zaehlt nur, wenn nichts
    Eskalierendes im Text steht."""
    text = str(text)
    gefunden: dict[int, list[str]] = {}
    for stufe, muster_liste in _KOMPILIERT.items():
        for muster in muster_liste:
            for treffer in muster.finditer(text):
                davor = text[max(0, treffer.start() - 30):treffer.start()]
                s = stufe
                # "schliesst nicht aus" / "not ruling out" ist selbst eine Verneinung -> bleibt Drohung
                if stufe >= 3 and VERNEINUNG.search(davor) and not muster.pattern.startswith(
                        (r"nicht", r"schlie", r"\bnot", r"\bdoes not")):
                    s = 1
                gefunden.setdefault(s, []).append(treffer.group(0))
    eskalierend = [s for s in gefunden if s >= 1]
    if eskalierend:
        stufe = max(eskalierend)
    elif -1 in gefunden:
        stufe = -1
    else:
        return 0, []
    return stufe, gefunden[stufe]


def lade_aussagen(pfad_oder_tabelle) -> pd.DataFrame:
    """CSV: id, zeitpunkt, akteur, ziel, text, quelle. Ergebnis mit Spalten stufe und treffer."""
    t = (pfad_oder_tabelle.copy() if isinstance(pfad_oder_tabelle, pd.DataFrame)
         else pd.read_csv(pfad_oder_tabelle, dtype=str, keep_default_na=False, comment="#"))
    fehlend = {"zeitpunkt", "akteur", "ziel", "text"} - set(t.columns)
    if fehlend:
        raise ValueError(f"Aussagen: Spalten fehlen: {', '.join(sorted(fehlend))}")
    t["uhrzeit_bekannt"] = [not nur_datum(z) for z in t["zeitpunkt"]]
    t["zeitpunkt"] = [zeitpunkt_utc(z) for z in t["zeitpunkt"]]
    return klassifiziere(t.sort_values("zeitpunkt", ignore_index=True))


def klassifiziere(aussagen: pd.DataFrame) -> pd.DataFrame:
    t = aussagen.copy()
    ergebnisse = [eskalationsstufe(x) for x in t["text"]]
    t["stufe"] = [e[0] for e in ergebnisse]
    t["treffer"] = ["; ".join(e[1]) for e in ergebnisse]
    return t


def glaubwuerdigkeit(aussagen: pd.DataFrame, register: pd.DataFrame, am=None, fenster_tage: int = 120,
                     min_stufe: int = 3) -> pd.DataFrame:
    """Je Akteur: Wie oft folgte auf eine Drohung (Stufe >= min_stufe, aber < 5) innerhalb von
    'fenster_tage' (ab dem Zeitpunkt der Aussage) eine echte Massnahme desselben Akteurs gegen dasselbe Ziel (aus dem
    Massnahmen-Register von handel.py)?
    Nur Drohungen, deren Fenster bis 'am' schon abgelaufen ist, zaehlen (sonst wuesste man die
    Antwort noch gar nicht). quote = (umgesetzt + 1) / (drohungen + 2), damit 1 von 1 nicht 100 % heisst."""
    grenze = zeitpunkt_utc(pd.Timestamp(am)) if am is not None else None
    fenster = pd.Timedelta(days=fenster_tage)
    drohungen = aussagen[(aussagen["stufe"] >= min_stufe) & (aussagen["stufe"] < 5)]
    zeilen = []
    for d in drohungen.to_dict("records"):
        if grenze is not None and d["zeitpunkt"] + fenster > grenze:
            continue
        passend = register[(register["von"] == d["akteur"])
                           & register["gegen"].map(lambda g: d["ziel"] in g or "*" in g)
                           & (register["angekuendigt"] >= d["zeitpunkt"])
                           & (register["angekuendigt"] <= d["zeitpunkt"] + fenster)]
        erste = passend["angekuendigt"].min() if len(passend) else pd.NaT
        zeilen.append({"akteur": d["akteur"], "ziel": d["ziel"], "zeitpunkt": d["zeitpunkt"],
                       "umgesetzt": len(passend) > 0,
                       "tage_bis_massnahme": (erste - d["zeitpunkt"]).days if len(passend) else None})
    if not zeilen:
        return pd.DataFrame(columns=["akteur", "drohungen", "umgesetzt", "quote", "tage_median"])
    t = pd.DataFrame(zeilen)
    ergebnis = t.groupby("akteur").agg(drohungen=("umgesetzt", "size"), umgesetzt=("umgesetzt", "sum"),
                                       tage_median=("tage_bis_massnahme", "median"))
    ergebnis["quote"] = (ergebnis["umgesetzt"] + 1) / (ergebnis["drohungen"] + 2)
    return ergebnis.reset_index()[["akteur", "drohungen", "umgesetzt", "quote", "tage_median"]]


def vergeltung(register: pd.DataFrame, fenster_tage: int = 90) -> pd.DataFrame:
    """Fuer jede Massnahme von A gegen B: kam innerhalb von 'fenster_tage' eine Massnahme
    von B gegen A? Rueckgabe je Massnahme: beantwortet, antwort_id, tage."""
    zeilen = []
    fenster = pd.Timedelta(days=fenster_tage)
    for z in register.to_dict("records"):
        for ziel in z["gegen"]:
            if ziel == "*" or ":" in ziel:
                continue
            antwort = register[(register["von"] == ziel)
                               & register["gegen"].map(lambda g: z["von"] in g)
                               & (register["angekuendigt"] > z["angekuendigt"])
                               & (register["angekuendigt"] <= z["angekuendigt"] + fenster)]
            erste = antwort.iloc[0] if len(antwort) else None
            zeilen.append({"id": z["id"], "von": z["von"], "gegen": ziel, "angekuendigt": z["angekuendigt"],
                           "beantwortet": erste is not None,
                           "antwort_id": erste["id"] if erste is not None else "",
                           "tage": (erste["angekuendigt"] - z["angekuendigt"]).days if erste is not None else None})
    return pd.DataFrame(zeilen, columns=["id", "von", "gegen", "angekuendigt", "beantwortet", "antwort_id", "tage"])


def eskalations_reihe(aussagen: pd.DataFrame, handelstage: pd.DatetimeIndex, akteur: str | None = None,
                      ziel: str | None = None, gedaechtnis_tage: int = 5) -> pd.Series:
    """Hoechste Eskalationsstufe der letzten 'gedaechtnis_tage' Handelstage. 0 an ruhigen Tagen."""
    a = aussagen
    if akteur:
        a = a[a["akteur"] == akteur]
    if ziel:
        a = a[a["ziel"] == ziel]
    if len(a) == 0:
        return pd.Series(0.0, index=pd.DatetimeIndex(handelstage))
    s = auf_handelstage(pd.Series(a["stufe"].values, index=a["zeitpunkt"].values), handelstage,
                        list(a["uhrzeit_bekannt"]) if "uhrzeit_bekannt" in a else True,
                        zusammenfassen="max", fuellen=0.0)
    return s.rolling(gedaechtnis_tage, min_periods=1).max()
