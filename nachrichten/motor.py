"""
Der Nachrichtenmotor: alle Bausteine zusammen (Kategorie E, Ideen 41-50)
=======================================================================

analysiere(meldungen) laesst jede Meldung durch alle Pruefungen laufen und liefert EINE Tabelle:

  Zeit (45)          verfuegbar_ab, zeitwarnungen
  Dubletten (43)     dubletten_gruppe, erstfassung
  Kategorie (42)     kategorie, alle_kategorien, sicherheit
  Unabhaengigkeit (44) geschichte, quellen_status, wurzel, unabhaengig
  Neuigkeit (48)     neuigkeit
  Primaerquelle (46) primaer_status
  Stimmung (49)      stimmung
  Sprache (50)       sprache, sprach_geschichte

tagesmerkmale(tabelle, handelstage) macht daraus Zahlen je Handelstag, die eine Strategie nutzen
kann - z. B. "Anzahl unabhaengiger, neuer Zinspolitik-Meldungen" oder "Stimmung zu Gold".
Gezaehlt werden dabei nur Meldungen (Spalte 'zaehlt'), die
   erstfassung (keine Kopie)  UND  unabhaengig (eigene Belegkette)  UND  neuigkeit >= 0,5
   UND  nicht im Widerspruch zu den Zahlen einer Primaerquelle sind.
Jede Meldung zaehlt fuer den ersten Handelstag, an dessen Schluss sie verfuegbar war.
Ein EREIGNIS ist eine Geschichte (unabhaengigkeit.py): Sie zaehlt einmal, an dem Tag ihrer ersten
zaehlenden Meldung. Weitere unabhaengige Meldungen dazu erscheinen als 'belege'.

pruefe_motor_lookahead() beweist, dass tagesmerkmale() nicht in die Zukunft schaut: Fuer
Stichproben-Tage wird alles noch einmal NUR mit den Meldungen gerechnet, die bis zum Schluss
dieses Tages verfuegbar waren. Die Werte muessen gleich sein.

Was NICHT in die Tagesmerkmale darf: marktreaktion.py (schaut absichtlich auf spaetere Kurse) und
primaer_status mit nur_vergangenheit=False.
"""
from __future__ import annotations

from datetime import timedelta

import numpy as np
import pandas as pd

from nachrichten import dubletten, klassifikation, neuigkeit, primaerquellen, sprachen, stimmung, unabhaengigkeit
from nachrichten.meldung import Meldung, als_tabelle, auf_handelstage, verfuegbar_ab, zeitqualitaet

MIN_NEUIGKEIT = 0.5


def analysiere(meldungen: list[Meldung], verzoegerung: timedelta = timedelta(0)) -> pd.DataFrame:
    """Alle Pruefungen fuer alle Meldungen. Eine Zeile je Meldung, sortiert nach verfuegbar_ab."""
    if not meldungen:
        return pd.DataFrame()
    basis = als_tabelle(meldungen, verzoegerung)
    warn = {m.id: " | ".join(zeitqualitaet(m)) for m in meldungen}
    basis["zeitwarnungen"] = basis["id"].map(warn)

    du = dubletten.finde_dubletten(meldungen, verzoegerung=verzoegerung)[["id", "gruppe", "erstfassung"]]
    du = du.rename(columns={"gruppe": "dubletten_gruppe"})
    kl = klassifikation.klassifiziere_alle(meldungen)
    ge = unabhaengigkeit.finde_geschichten(meldungen, verzoegerung=verzoegerung)
    un = unabhaengigkeit.analysiere_unabhaengigkeit(meldungen, ge, verzoegerung=verzoegerung)
    un = un[["id", "geschichte", "status", "wurzel", "unabhaengig"]].rename(columns={"status": "quellen_status"})
    ne = neuigkeit.bewerte_neuigkeit(meldungen, verzoegerung=verzoegerung)[["id", "neuigkeit"]]
    pq = primaerquellen.pruefe_meldungen(meldungen, verzoegerung=verzoegerung)[["id", "status"]]
    pq = pq.rename(columns={"status": "primaer_status"})
    stm = stimmung.bewerte_stimmung(meldungen, verzoegerung)[["id", "stimmung"]]
    sg = sprachen.sprachuebergreifende_geschichten(meldungen, verzoegerung=verzoegerung)[["id", "geschichte"]]
    sg = sg.rename(columns={"geschichte": "sprach_geschichte"})

    tab = basis
    for teil in (du, kl, un, ne, pq, stm, sg):
        tab = tab.merge(teil, on="id", how="left")
    tab["sprache"] = [s or sprachen.erkenne_sprache(f"{t}\n{x}") or "?" for s, t, x in
                      zip(tab["sprache"], tab["titel"], tab["text"])]
    tab["zaehlt"] = (tab["erstfassung"] & tab["unabhaengig"] & (tab["neuigkeit"] >= MIN_NEUIGKEIT)
                     & (tab["primaer_status"] != "zahlen_abweichend"))
    return tab


def tagesmerkmale(tabelle: pd.DataFrame, handelstage: pd.DatetimeIndex, kategorien: list[str] | None = None,
                  schluss: str = "16:00", zeitzone: str = "America/New_York") -> pd.DataFrame:
    """Je Handelstag:
      ereignisse_<kategorie>   neue Ereignisse (Geschichten) dieser Kategorie
      ereignisse_gesamt        alle neuen Ereignisse
      belege                   alle zaehlenden Meldungen (auch weitere unabhaengige zu alten Ereignissen)
      stimmung                 gedaempfter Durchschnitt der Stimmung der zaehlenden Meldungen
      meldungen_roh            alle Meldungen (inkl. Kopien) - nur zum Vergleich
    Die Kategorie eines Ereignisses ist die seiner ersten zaehlenden Meldung."""
    tage = pd.DatetimeIndex(handelstage).normalize()
    if kategorien is None:
        kategorien = sorted(k for k in klassifikation.KATEGORIEN)
    erg = pd.DataFrame(index=tage)
    if tabelle.empty:
        for k in kategorien:
            erg[f"ereignisse_{k}"] = 0
        erg["ereignisse_gesamt"] = 0
        erg["belege"] = 0
        erg["stimmung"] = np.nan
        erg["meldungen_roh"] = 0
        return erg
    t = tabelle.assign(tag=auf_handelstage(list(tabelle["verfuegbar_ab"]), tage, schluss, zeitzone))
    t = t.dropna(subset=["tag"])
    z = t[t["zaehlt"]].sort_values(["verfuegbar_ab", "id"], kind="stable")
    neu = z.drop_duplicates("geschichte", keep="first")
    for k in kategorien:
        erg[f"ereignisse_{k}"] = neu[neu["kategorie"] == k].groupby("tag").size().reindex(tage, fill_value=0)
    erg["ereignisse_gesamt"] = neu.groupby("tag").size().reindex(tage, fill_value=0)
    erg["belege"] = z.groupby("tag").size().reindex(tage, fill_value=0)
    mit_ton = z[z["stimmung"] != 0]
    summe = mit_ton.groupby("tag")["stimmung"].sum().reindex(tage)
    anzahl = mit_ton.groupby("tag").size().reindex(tage, fill_value=0)
    erg["stimmung"] = summe / (anzahl + stimmung.DAEMPFUNG)
    erg["meldungen_roh"] = t.groupby("tag").size().reindex(tage, fill_value=0)
    return erg


def pruefe_motor_lookahead(meldungen: list[Meldung], handelstage: pd.DatetimeIndex, stichproben: int = 6,
                           seed: int = 0, verzoegerung: timedelta = timedelta(0),
                           schluss: str = "16:00", zeitzone: str = "America/New_York") -> list[str]:
    """Rechnet tagesmerkmale() fuer Stichproben-Tage neu, NUR mit den Meldungen, die bis zum Schluss
    dieses Tages verfuegbar waren, und vergleicht. Rueckgabe: Liste der Abweichungen (leer = gut)."""
    tage = pd.DatetimeIndex(handelstage).normalize()
    voll = tagesmerkmale(analysiere(meldungen, verzoegerung), tage, schluss=schluss, zeitzone=zeitzone)
    belegte = voll.index[voll["meldungen_roh"] > 0]
    if len(belegte) < 2:
        return ["zu wenige Tage mit Meldungen - nichts zu pruefen"]
    rng = np.random.default_rng(seed)
    auswahl = sorted(rng.choice(len(belegte), size=min(stichproben, len(belegte)), replace=False))
    fehler = []
    for i in auswahl:
        tag = belegte[i]
        grenze = (pd.Timestamp(tag) + pd.Timedelta(schluss + ":00")).tz_localize(zeitzone).tz_convert("UTC")
        damals = [m for m in meldungen if pd.Timestamp(verfuegbar_ab(m, verzoegerung)) <= grenze]
        teil = tagesmerkmale(analysiere(damals, verzoegerung), tage, schluss=schluss, zeitzone=zeitzone)
        a, b = voll.loc[tag], teil.loc[tag]
        for spalte in voll.columns:
            x, y = a[spalte], b[spalte]
            if not ((pd.isna(x) and pd.isna(y)) or (not pd.isna(x) and not pd.isna(y) and abs(x - y) < 1e-9)):
                fehler.append(f"{tag.date()} {spalte}: mit allen Meldungen {x}, nur mit damals bekannten {y}")
    return fehler
