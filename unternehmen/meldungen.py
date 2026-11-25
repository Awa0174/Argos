"""
Meldungsliste einer Firma mit dem Zeitpunkt, ab dem man sie WIRKLICH kannte
==========================================================================

Fuer Backtests ist die wichtigste Frage: Ab wann haette ich diese Meldung handeln koennen?

Die SEC nennt zwei Zeitangaben:
  filingDate          Kalendertag der Meldung
  acceptanceDateTime  Sekunde, in der die SEC die Meldung angenommen hat

acceptanceDateTime traegt ein "Z" und ist wirklich UTC (am SEC-Original nachgeprueft, 25.11.2026).
Wir rechnen es nach New York um, mit Sommer- und Winterzeit, und merken es uns als New-Yorker
Ortszeit ohne Zeitzone. Bis zum 25.11.2026 las Argos den Wert faelschlich direkt als Ortszeit.
Dadurch galten Meldungen aus den letzten vier bis fuenf Stunden vor Boersenschluss erst am
naechsten Tag als bekannt. Der Fehler ging in die sichere Richtung (nie zu frueh, nur zu spaet).

Regel (wie bei den Makrodaten, Boersenschluss 16:00 New York, Entscheidung am Abend):
  angenommen vor 16:00  -> verfuegbar_ab = derselbe Tag (fliesst in die Entscheidung am Abend)
  sonst                 -> verfuegbar_ab = naechster Werktag
Ohne Uhrzeit: vorsichtig naechster Werktag nach filingDate.
"""
from __future__ import annotations

import pandas as pd

BOERSENSCHLUSS = pd.Timedelta(hours=16)
ZEITZONE = "America/New_York"


def nach_new_york(werte) -> pd.DatetimeIndex:
    """UTC-Zeitangaben der SEC -> New-Yorker Ortszeit ohne Zeitzone. Unlesbares wird NaT."""
    utc = pd.to_datetime([x if x else None for x in werte], errors="coerce", utc=True)
    return pd.DatetimeIndex(utc).tz_convert(ZEITZONE).tz_localize(None)


def verfuegbar_ab(eingereicht, angenommen=None) -> pd.Timestamp:
    """Erster Tag, an dessen Abend die Meldung in eine Entscheidung einfliessen darf.
    angenommen: New-Yorker Ortszeit. Traegt der Wert eine Zeitzone, wird er nach New York umgerechnet."""
    tag = pd.Timestamp(eingereicht).normalize()
    if angenommen is not None and not pd.isna(angenommen):
        a = pd.Timestamp(angenommen)
        if a.tzinfo:
            a = a.tz_convert(ZEITZONE).tz_localize(None)
        if a.normalize() == tag and a - tag < BOERSENSCHLUSS:
            return tag if tag.dayofweek < 5 else tag + pd.offsets.BDay(1)
    return tag + pd.offsets.BDay(1)


def meldungsliste(submissions: dict) -> pd.DataFrame:
    """submissions-JSON -> Tabelle, eine Zeile pro Meldung, neueste zuerst.

    Spalten: accession, form, eingereicht, stichtag, angenommen, items, dokument, beschreibung,
             verfuegbar_ab
    """
    r = submissions["filings"]["recent"]
    n = len(r.get("accessionNumber", []))

    def spalte(name, ersatz=""):
        werte = r.get(name)
        return list(werte) if werte is not None else [ersatz] * n

    t = pd.DataFrame({
        "accession": spalte("accessionNumber"),
        "form": spalte("form"),
        "eingereicht": pd.to_datetime(spalte("filingDate"), errors="coerce"),
        "stichtag": pd.to_datetime(spalte("reportDate"), errors="coerce"),
        # UTC laut SEC, hier als New-Yorker Ortszeit (siehe oben)
        "angenommen": nach_new_york(spalte("acceptanceDateTime")),
        "items": [x or "" for x in spalte("items")],
        "dokument": spalte("primaryDocument"),
        "beschreibung": spalte("primaryDocDescription"),
    })
    t = t.dropna(subset=["eingereicht"])
    t["verfuegbar_ab"] = [verfuegbar_ab(e, a) for e, a in zip(t["eingereicht"], t["angenommen"])]
    return t.sort_values(["eingereicht", "angenommen"], ascending=False).reset_index(drop=True)


def zeitpunkte_je_accession(liste: pd.DataFrame) -> dict[str, pd.Timestamp]:
    """{accession: verfuegbar_ab} - damit bekommen auch XBRL-Zahlen eine Uhrzeit."""
    return dict(zip(liste["accession"], liste["verfuegbar_ab"]))
