"""
Meldungsliste einer Firma mit dem Zeitpunkt, ab dem man sie WIRKLICH kannte
==========================================================================

Fuer Backtests ist die wichtigste Frage: Ab wann haette ich diese Meldung handeln koennen?

Die SEC nennt zwei Zeitangaben:
  filingDate          Kalendertag der Meldung
  acceptanceDateTime  Sekunde, in der die SEC die Meldung angenommen hat

Achtung, bekannte Eigenheit: acceptanceDateTime traegt zwar ein "Z" (wuerde UTC bedeuten),
ist aber New-Yorker Ortszeit. Wir lesen es als Ortszeit New York. Falls es doch UTC waere,
laege der echte Zeitpunkt FRUEHER als angenommen. Der Fehler geht also in die sichere
Richtung: wir tun hoechstens so, als haetten wir die Meldung spaeter gehabt.

Regel (wie bei den Makrodaten, Boersenschluss 16:00 New York, Entscheidung am Abend):
  angenommen vor 16:00  -> verfuegbar_ab = derselbe Tag (fliesst in die Entscheidung am Abend)
  sonst                 -> verfuegbar_ab = naechster Werktag
Ohne Uhrzeit: vorsichtig naechster Werktag nach filingDate.
"""
from __future__ import annotations

import pandas as pd

BOERSENSCHLUSS = pd.Timedelta(hours=16)


def verfuegbar_ab(eingereicht, angenommen=None) -> pd.Timestamp:
    """Erster Tag, an dessen Abend die Meldung in eine Entscheidung einfliessen darf."""
    tag = pd.Timestamp(eingereicht).normalize()
    if angenommen is not None and not pd.isna(angenommen):
        a = pd.Timestamp(angenommen).tz_localize(None) if pd.Timestamp(angenommen).tzinfo \
            else pd.Timestamp(angenommen)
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
        # "Z" bewusst abschneiden: die Zeit ist New-Yorker Ortszeit (siehe oben)
        "angenommen": pd.to_datetime([str(x)[:19] if x else None for x in spalte("acceptanceDateTime")],
                                     errors="coerce"),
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
