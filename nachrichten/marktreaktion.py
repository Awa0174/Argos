"""
Passt die Marktreaktion zur Nachricht? (Kategorie E, Idee 47: Market Contradiction Detector)
===========================================================================================

"Gute Nachricht, aber der Kurs faellt" - solche Widersprueche sind lehrreich:
  - Die Nachricht war schon EINGEPREIST (der Markt hatte sie erwartet, der Kurs lief vorher).
  - Die Deutung war falsch (fuer Gold ist "starke Wirtschaft" eher schlecht, nicht gut).
  - Etwas anderes war an dem Tag wichtiger.
Wenn eine Kategorie von Meldungen STAENDIG widersprochen wird, taugt deine Deutung dieser Meldungen
nicht als Handelssignal. Genau das misst dieses Modul.

Vorgehen je Ereignis (Tagesdaten, Schlusskurse):
  Tag d     = erster Handelstag, an dessen Schluss die Meldung bekannt war (meldung.auf_handelstage)
  vorher    = Schlusskurs am Handelstag VOR d (letzter Kurs ohne die Nachricht)
  reaktion  = log(Kurs am Schluss von Tag d+h-1 / vorher)            (h = horizont, Standard 1 Tag)
  z         = reaktion / (uebliche Tagesschwankung * Wurzel(h))  - Schwankung aus 60 Tagen VOR d
  vorlauf_z = dasselbe fuer die h Tage VOR der Nachricht (lief der Kurs schon vorher?)

  erwartung (+1 = Kurs sollte steigen, -1 = fallen, 0 = keine Meinung) - z. B. aus der Stimmung
  status:  bestaetigt     erwartung * z >= schwelle (Standard 1,0)
           widerspruch    erwartung * z <= -schwelle
           keine_reaktion dazwischen
           eingepreist    keine Reaktion/Widerspruch, aber der Kurs lief VORHER schon in die
                          erwartete Richtung (erwartung * vorlauf_z >= schwelle)

ACHTUNG: Dieses Modul schaut ABSICHTLICH in die Zukunft (Kurs NACH der Nachricht). Es ist
Forschung, um Deutungen zu pruefen - das Ergebnis darf nie direkt als Merkmal in eine Strategie.
Und: Bei wenigen Ereignissen sind Anteile reiner Zufall. zusammenfassung() zeigt darum die Anzahl
und einen Bereich, in dem der wahre Anteil wahrscheinlich liegt (95-%-Intervall nach Wilson).

Werkzeuge:
  erwartung_aus_stimmung(stimmung)  -> +1 / -1 / 0
  marktreaktion(ereignisse, kurse)  -> Tabelle je Ereignis
  zusammenfassung(tabelle, nach="kategorie")
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from nachrichten.meldung import auf_handelstage


def erwartung_aus_stimmung(stimmung: float, schwelle: float = 0.2, umkehren: bool = False) -> int:
    """Stimmung -> erwartete Kursrichtung. umkehren=True fuer Werte, die bei guten Nachrichten
    eher FALLEN (z. B. Gold als 'sicherer Hafen' bei guter Konjunktur)."""
    if pd.isna(stimmung) or abs(stimmung) < schwelle:
        return 0
    r = 1 if stimmung > 0 else -1
    return -r if umkehren else r


def marktreaktion(ereignisse: pd.DataFrame, kurse: pd.Series, horizont: int = 1, schwelle: float = 1.0,
                  vola_tage: int = 60, schluss: str = "16:00", zeitzone: str = "America/New_York") -> pd.DataFrame:
    """ereignisse: Spalten 'zeit' (verfuegbar_ab, UTC) und 'erwartung'; weitere Spalten (id,
    kategorie ...) werden mitgenommen. kurse: Schlusskurse, Index = Handelstage.
    Rueckgabe: ereignisse plus tag, reaktion, z, vorlauf_z, status."""
    kurse = kurse.dropna().sort_index()
    tage = pd.DatetimeIndex(kurse.index).normalize()
    if tage.tz is not None:
        tage = tage.tz_localize(None)
    kurse.index = tage
    log_kurs = np.log(kurse.astype(float))
    rendite = log_kurs.diff()
    erg = ereignisse.copy().reset_index(drop=True)
    erg["tag"] = auf_handelstage(list(erg["zeit"]), tage, schluss, zeitzone)
    reaktion, z, vorlauf_z, status = [], [], [], []
    for _, zeile in erg.iterrows():
        d = zeile["tag"]
        pos = tage.get_loc(d) if not pd.isna(d) and d in tage else None
        if pos is None or pos < max(vola_tage // 2, horizont + 1) or pos + horizont - 1 >= len(tage):
            reaktion.append(np.nan); z.append(np.nan); vorlauf_z.append(np.nan); status.append("zu_wenig_daten")
            continue
        vola = rendite.iloc[max(1, pos - vola_tage):pos].std()
        skala = vola * math.sqrt(horizont) if vola and vola > 0 else np.nan
        r = log_kurs.iloc[pos + horizont - 1] - log_kurs.iloc[pos - 1]
        v = log_kurs.iloc[pos - 1] - log_kurs.iloc[pos - 1 - horizont]
        zr, zv = r / skala, v / skala
        e = int(zeile.get("erwartung", 0) or 0)
        if e == 0:
            s = "keine_erwartung"
        elif e * zr >= schwelle:
            s = "bestaetigt"
        elif e * zv >= schwelle:
            s = "eingepreist"
        elif e * zr <= -schwelle:
            s = "widerspruch"
        else:
            s = "keine_reaktion"
        reaktion.append(r); z.append(zr); vorlauf_z.append(zv); status.append(s)
    erg["reaktion"] = np.round(reaktion, 6)
    erg["z"] = np.round(z, 3)
    erg["vorlauf_z"] = np.round(vorlauf_z, 3)
    erg["status"] = status
    return erg


def wilson_intervall(treffer: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95-%-Bereich fuer einen Anteil (funktioniert auch bei kleinen Zahlen besser als +-2 Standardfehler)."""
    if n == 0:
        return (float("nan"), float("nan"))
    p = treffer / n
    nenner = 1 + z * z / n
    mitte = (p + z * z / (2 * n)) / nenner
    breite = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / nenner
    return (round(max(0.0, mitte - breite), 3), round(min(1.0, mitte + breite), 3))


def zusammenfassung(tabelle: pd.DataFrame, nach: str | None = "kategorie") -> pd.DataFrame:
    """Je Gruppe: Anzahl Ereignisse mit Erwartung, Anteile bestaetigt/widerspruch/eingepreist und der
    95-%-Bereich fuer den Widerspruchs-Anteil. Faustregel: unter 30 Ereignissen nichts glauben."""
    t = tabelle[tabelle["status"].isin(["bestaetigt", "widerspruch", "keine_reaktion", "eingepreist"])]
    gruppen = t.groupby(nach) if nach and nach in t.columns else [("alle", t)]
    zeilen = []
    for name, teil in gruppen:
        n = len(teil)
        w = int((teil["status"] == "widerspruch").sum())
        unten, oben = wilson_intervall(w, n)
        zeilen.append({"gruppe": name, "ereignisse": n,
                       "anteil_bestaetigt": round((teil["status"] == "bestaetigt").mean(), 3) if n else np.nan,
                       "anteil_widerspruch": round(w / n, 3) if n else np.nan,
                       "anteil_eingepreist": round((teil["status"] == "eingepreist").mean(), 3) if n else np.nan,
                       "widerspruch_von": unten, "widerspruch_bis": oben})
    return pd.DataFrame(zeilen).set_index("gruppe") if zeilen else pd.DataFrame()
