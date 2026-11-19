"""
64  8-K Event Monitor: wesentliche Unternehmensereignisse aus Pflichtmeldungen
============================================================================

Ein 8-K ist eine Ad-hoc-Meldung: Die Firma muss wichtige Ereignisse innerhalb von vier
Werktagen der SEC melden. Jede Meldung nennt "Items" (Nummern), z. B.
  2.02  Quartalszahlen veroeffentlicht      5.02  Vorstand/Aufsichtsrat geht oder kommt
  4.02  fruehere Abschluesse sind NICHT mehr verlaesslich (sehr ernst)
Das ist eine Primaerquelle: direkt von der Firma, mit Zeitstempel auf die Sekunde.

ereignisse_8k()   Tabelle: ein Ereignis pro Zeile, mit Kategorie und Gewicht
ereignisstudie()  Wie hat der Kurs reagiert? Ueberrendite gegen einen Vergleichsindex
                  (z. B. SPY), getrennt nach
                    reaktion   vom Schluss VOR der Meldung bis Schluss am Ereignistag + n
                               (misst, ob die Meldung den Kurs bewegt)
                    danach     ab Schluss des Tages, an dem wir die Meldung haetten nutzen
                               koennen (verfuegbar_ab) - nur DAS waere handelbar gewesen
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .hinweise import Hinweis

# item: (Beschreibung, Kategorie, Gewicht 0-3)
#   3 = fast immer kursrelevant/ernst, 2 = wichtig, 1 = Routine mit Inhalt, 0 = Anhang/Formalie
ITEMS = {
    "1.01": ("Wesentlicher Vertrag abgeschlossen", "Vertraege", 2),
    "1.02": ("Wesentlicher Vertrag beendet", "Vertraege", 2),
    "1.03": ("Insolvenz oder Zwangsverwaltung", "Krise", 3),
    "1.04": ("Bergbau-Sicherheit", "Sonstiges", 1),
    "1.05": ("Wesentlicher Cybersicherheitsvorfall", "Krise", 3),
    "2.01": ("Kauf oder Verkauf von Vermoegen abgeschlossen", "Uebernahmen", 2),
    "2.02": ("Geschaeftszahlen veroeffentlicht", "Zahlen", 2),
    "2.03": ("Neue Finanzverpflichtung (z. B. Kredit, Anleihe)", "Finanzierung", 1),
    "2.04": ("Ausloeser fuer vorzeitige Faelligkeit von Schulden", "Krise", 3),
    "2.05": ("Kosten fuer Stilllegung oder Restrukturierung", "Restrukturierung", 2),
    "2.06": ("Wesentliche Wertminderung (Abschreibung)", "Restrukturierung", 2),
    "3.01": ("Boersennotierung gefaehrdet oder Wechsel", "Krise", 3),
    "3.02": ("Aktien ohne Registrierung verkauft (Verwaesserung)", "Finanzierung", 1),
    "3.03": ("Rechte der Aktionaere geaendert", "Finanzierung", 1),
    "4.01": ("Wechsel des Wirtschaftspruefers", "Pruefung", 2),
    "4.02": ("Fruehere Abschluesse nicht mehr verlaesslich", "Pruefung", 3),
    "5.01": ("Kontrollwechsel", "Uebernahmen", 3),
    "5.02": ("Wechsel in Vorstand oder Aufsichtsrat", "Personal", 2),
    "5.03": ("Satzung oder Geschaeftsjahr geaendert", "Formalien", 0),
    "5.04": ("Handelssperre fuer Betriebsrente", "Formalien", 0),
    "5.05": ("Ethikregeln geaendert", "Formalien", 0),
    "5.06": ("Kein Mantelunternehmen mehr", "Formalien", 1),
    "5.07": ("Abstimmung der Aktionaere", "Formalien", 0),
    "5.08": ("Nominierung von Direktoren durch Aktionaere", "Formalien", 0),
    "6.01": ("ABS-Informationen", "Formalien", 0),
    "7.01": ("Information nach Regulation FD (z. B. Praesentation)", "Kommunikation", 1),
    "8.01": ("Sonstige Ereignisse", "Kommunikation", 1),
    "9.01": ("Anhaenge (Pressemitteilung, Vertraege)", "Formalien", 0),
}


def ereignisse_8k(meldungen: pd.DataFrame, ab=None, stand=None, min_gewicht: int = 0) -> pd.DataFrame:
    """Ein Ereignis pro Zeile aus der Meldungsliste (meldungen.meldungsliste()).

    Spalten: verfuegbar_ab, angenommen, form, item, beschreibung, kategorie, gewicht, accession
    """
    m = meldungen[meldungen["form"].isin(["8-K", "8-K/A"])]
    if ab is not None:
        m = m[m["verfuegbar_ab"] >= pd.Timestamp(ab)]
    if stand is not None:
        m = m[m["verfuegbar_ab"] <= pd.Timestamp(stand)]
    zeilen = []
    for _, z in m.iterrows():
        for item in [i.strip() for i in str(z["items"]).split(",") if i.strip()]:
            text, kat, gewicht = ITEMS.get(item, (f"Unbekanntes Item {item}", "Sonstiges", 1))
            if z["form"] == "8-K/A":
                text += " (Nachtrag)"
            zeilen.append(dict(verfuegbar_ab=z["verfuegbar_ab"], angenommen=z["angenommen"], form=z["form"],
                               item=item, beschreibung=text, kategorie=kat, gewicht=gewicht,
                               accession=z["accession"]))
    spalten = ["verfuegbar_ab", "angenommen", "form", "item", "beschreibung", "kategorie", "gewicht", "accession"]
    t = pd.DataFrame(zeilen, columns=spalten)
    t = t[t["gewicht"] >= min_gewicht]
    return t.sort_values("verfuegbar_ab", ascending=False).reset_index(drop=True)


def ereignis_hinweise(meldungen: pd.DataFrame, stand=None, tage: int = 365) -> list[Hinweis]:
    stand = pd.Timestamp(stand) if stand is not None else meldungen["verfuegbar_ab"].max()
    e = ereignisse_8k(meldungen, ab=stand - pd.Timedelta(days=tage), stand=stand, min_gewicht=2)
    out = []
    for _, z in e.iterrows():
        if z["item"] == "2.02":
            continue                                    # Quartalszahlen: Routine, siehe 62
        stufe = "ernst" if z["gewicht"] >= 3 else "beobachten"
        out.append(Hinweis(64, stufe, f"8-K Item {z['item']}: {z['beschreibung']} "
                                      f"(verfuegbar ab {z['verfuegbar_ab']:%Y-%m-%d})", None))
    return out


# ===========================================================================
# Ereignisstudie
# ===========================================================================
def ereignisstudie(tage, kurse: pd.Series, markt: pd.Series | None = None,
                   angenommen=None, nach: int = 5) -> pd.DataFrame:
    """Ueberrendite rund um Ereignisse.

    tage        verfuegbar_ab je Ereignis (Liste oder Series)
    angenommen  optional: Annahmezeitpunkte (gleiche Laenge). Wird vor Boersenbeginn (09:30)
                gemeldet, reagiert der Kurs schon am selben Tag; danach erst am naechsten.
    kurse       Schlusskurse der Aktie (Index = Handelstage)
    markt       Schlusskurse eines Vergleichsindex; ohne: einfache Rendite
    nach        wie viele Handelstage nach dem Ereignis betrachtet werden

    Ueberrendite = Rendite Aktie - Rendite Markt (einfaches "marktbereinigtes" Modell).
    Spalten: tag, reaktion (Schluss vor Ereignis -> Schluss Tag 0 + nach), danach (Schluss
             verfuegbar_ab -> + nach Handelstage)
    """
    kurse = kurse.dropna().sort_index()
    idx = kurse.index
    markt = markt.reindex(idx).ffill() if markt is not None else None
    tage = list(pd.to_datetime(list(tage)))
    angenommen = list(angenommen) if angenommen is not None else [None] * len(tage)
    zeilen = []
    for tag, zeit in zip(tage, angenommen):
        # Tag 0 = erster Handelstag, an dem der Kurs reagieren konnte
        null = tag
        if zeit is not None and not pd.isna(zeit):
            zeit = pd.Timestamp(zeit)
            vorboerslich = zeit.normalize() == tag.normalize() and zeit - zeit.normalize() < pd.Timedelta(hours=9, minutes=30)
            null = zeit.normalize() if vorboerslich else zeit.normalize() + pd.offsets.BDay(1)
            null = min(null, tag)
        i0 = idx.searchsorted(null)                  # erster Handelstag >= null
        i_verf = idx.searchsorted(tag)               # Handelstag, an dessen Abend wir handeln
        if i0 == 0 or i_verf + nach >= len(idx):
            continue                                 # zu nah am Rand der Kursdaten

        def rendite(von, bis):
            r = kurse.iloc[bis] / kurse.iloc[von] - 1
            if markt is not None:
                r -= markt.iloc[bis] / markt.iloc[von] - 1
            return r

        zeilen.append(dict(tag=tag, tag0=idx[i0], reaktion=rendite(i0 - 1, min(i0 + nach, len(idx) - 1)),
                           danach=rendite(i_verf, i_verf + nach)))
    return pd.DataFrame(zeilen, columns=["tag", "tag0", "reaktion", "danach"])


def studie_zusammenfassen(studie: pd.DataFrame) -> pd.DataFrame:
    """Mittelwert, t-Wert und Anzahl je Spalte. Faustregel: |t| < 2 ist von Zufall kaum zu unterscheiden.
    Unter ca. 20 Ereignissen bitte gar nichts schliessen."""
    zeilen = {}
    for spalte in ("reaktion", "danach"):
        r = studie[spalte].dropna()
        n = len(r)
        t = r.mean() / (r.std(ddof=1) / np.sqrt(n)) if n > 1 and r.std(ddof=1) > 0 else np.nan
        zeilen[spalte] = dict(anzahl=n, mittel=r.mean() if n else np.nan, t_wert=t,
                              anteil_positiv=(r > 0).mean() if n else np.nan)
    return pd.DataFrame(zeilen).T
