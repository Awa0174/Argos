"""
58  Strategic Chokepoint Monitor
================================

Erkennt Stoerungen an wichtigen Handelsrouten (Hormus, Suezkanal, Bab el-Mandeb, Panamakanal ...).

Zwei Wege, je nachdem welche Daten du hast:

A) Durchfahrtszahlen je Tag (beste Variante, messbar statt Schlagzeilen):
   Kostenlos beim IMF PortWatch (portwatch.imf.org -> Chokepoints -> Daten als CSV herunterladen).
   lade_transits() erkennt die PortWatch-Spalten (date, portname, n_total, n_tanker) oder deine
   eigenen (datum, engpass, durchfahrten, tanker).
   transit_anomalien() vergleicht den 7-Tage-Schnitt mit dem MEDIAN der Wochen davor
   (robust gegen einzelne Ausreisser) und meldet eine Stoerung, wenn er an mehreren Tagen
   in Folge deutlich darunter liegt.

B) Nur Meldungen (z. B. aus dem Nachrichtenmotor oder eigener Ereignis-CSV):
   meldungen_je_engpass() ordnet Ereignisse per Stichwort einem Engpass zu.

Was betroffen ist (Rohoel, LNG, Container ...), steht in referenz/engpaesse.csv.

Zeitlich ehrlich: PortWatch-Daten erscheinen NICHT am selben Tag. Mit 'verzoegerung_tage' in
stoerungs_reihe() legst du fest, ab wann ein Tageswert fuer eine Strategie verwendet werden darf.
Die tatsaechliche Verzoegerung bitte auf der PortWatch-Seite pruefen (Standard hier: 7 Tage, vorsichtig).
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from geopolitik.grundlagen import Ereignis, Verknuepfungen

REFERENZ = Path(__file__).parent / "referenz" / "engpaesse.csv"
WELT_OELVERBRAUCH = 102.0           # Mio. Barrel pro Tag, Groessenordnung 2023/2024 (IEA/EIA)

PORTWATCH_SPALTEN = {"date": "datum", "portname": "engpass", "n_total": "durchfahrten", "n_tanker": "tanker",
                     "n_container": "container", "n_dry_bulk": "schuettgut"}


def lade_engpaesse(pfad: str | Path = REFERENZ) -> pd.DataFrame:
    t = pd.read_csv(pfad, comment="#", dtype={"stichwoerter": str})
    t["oel_mio_barrel_tag"] = pd.to_numeric(t["oel_mio_barrel_tag"], errors="coerce")
    t["lng_anteil_welthandel"] = pd.to_numeric(t["lng_anteil_welthandel"], errors="coerce")
    return t


def als_verknuepfungen(engpaesse: pd.DataFrame) -> Verknuepfungen:
    """Kanten engpass -> rohstoff: Anteil am Weltverbrauch (Oel) bzw. Welthandel (LNG)."""
    kanten = []
    for z in engpaesse.to_dict("records"):
        if not pd.isna(z["oel_mio_barrel_tag"]):
            kanten.append(("engpass", z["engpass"], "rohstoff", "Rohoel",
                           min(1.0, z["oel_mio_barrel_tag"] / WELT_OELVERBRAUCH), f"EIA ca., {z['oel_stand']}"))
        if not pd.isna(z["lng_anteil_welthandel"]):
            kanten.append(("engpass", z["engpass"], "rohstoff", "LNG", float(z["lng_anteil_welthandel"]), "ca."))
    return Verknuepfungen(pd.DataFrame(kanten, columns=["von_typ", "von", "nach_typ", "nach", "gewicht", "quelle"]))


# ===========================================================================
# A) Durchfahrtszahlen
# ===========================================================================
def lade_transits(pfad_oder_tabelle, namen: dict[str, str] | None = None) -> pd.DataFrame:
    """CSV/DataFrame -> lange Tabelle datum, engpass, durchfahrten (+ tanker, falls vorhanden).
    namen: optional, um Bezeichnungen anzugleichen, z. B. {'Suez Canal': 'Suezkanal'}."""
    t = (pfad_oder_tabelle.copy() if isinstance(pfad_oder_tabelle, pd.DataFrame)
         else pd.read_csv(pfad_oder_tabelle, comment="#"))
    t = t.rename(columns={k: v for k, v in PORTWATCH_SPALTEN.items() if k in t.columns})
    fehlend = {"datum", "engpass", "durchfahrten"} - set(t.columns)
    if fehlend:
        raise ValueError(f"Transits: Spalten fehlen: {', '.join(sorted(fehlend))} "
                         f"(erwartet datum/engpass/durchfahrten oder PortWatch date/portname/n_total)")
    t["datum"] = pd.to_datetime(t["datum"], utc=True).dt.tz_localize(None).dt.normalize()
    if namen:
        t["engpass"] = t["engpass"].replace(namen)
    spalten = ["datum", "engpass", "durchfahrten"] + [s for s in ("tanker", "container", "schuettgut") if s in t]
    t = t[spalten].groupby(["engpass", "datum"], as_index=False).sum()
    return t.sort_values(["engpass", "datum"], ignore_index=True)


def _mad(x: np.ndarray) -> float:
    """Median der absoluten Abweichungen vom Median (robustes Streumass)."""
    x = x[~np.isnan(x)]
    return float(np.median(np.abs(x - np.median(x)))) if len(x) else np.nan


def transit_anomalien(transits: pd.DataFrame, spalte: str = "durchfahrten", glaettung: int = 7,
                      basis_tage: int = 91, schwelle_z: float = -3.0, schwelle_prozent: float = -0.20,
                      min_tage: int = 3) -> pd.DataFrame:
    """Je Engpass und Tag:
      schnitt      Mittel der letzten 'glaettung' Tage (glaettet den Wochenrhythmus)
      basis        Median von 'schnitt' in den 'basis_tage' Tagen VOR diesem Fenster
      abweichung   schnitt / basis - 1   (-0.4 = 40 % weniger Schiffe)
      z            robuste Abweichung: (schnitt - basis) / (1.4826 * MAD)
      stoerung     True, wenn z < schwelle_z UND abweichung < schwelle_prozent an min_tage Tagen in Folge
    Alles nur mit Vergangenheit gerechnet (rolling + shift)."""
    teile = []
    for name, g in transits.groupby("engpass"):
        s = g.set_index("datum")[spalte].asfreq("D")              # fehlende Tage sichtbar machen
        schnitt = s.rolling(glaettung, min_periods=glaettung).mean()
        vergangen = schnitt.shift(glaettung)                     # Basis darf das aktuelle Fenster nicht enthalten
        basis = vergangen.rolling(basis_tage, min_periods=basis_tage // 2).median()
        mad = vergangen.rolling(basis_tage, min_periods=basis_tage // 2).apply(_mad, raw=True)
        streu = (1.4826 * mad).clip(lower=np.maximum(1e-9, 0.02 * basis.abs()))   # nie durch ~0 teilen
        z = (schnitt - basis) / streu
        abw = schnitt / basis.replace(0, np.nan) - 1
        roh = (z < schwelle_z) & (abw < schwelle_prozent)
        folge = roh.astype(int).groupby((~roh).cumsum()).cumsum()     # Tage in Folge
        teile.append(pd.DataFrame({"engpass": name, "wert": s, "schnitt": schnitt, "basis": basis,
                                   "abweichung": abw, "z": z, "stoerung": folge >= min_tage,
                                   "tage_in_folge": folge}).reset_index())
    if not teile:
        return pd.DataFrame(columns=["datum", "engpass", "wert", "schnitt", "basis", "abweichung", "z",
                                     "stoerung", "tage_in_folge"])
    return pd.concat(teile, ignore_index=True)


def stoerungs_reihe(anomalien: pd.DataFrame, handelstage: pd.DatetimeIndex, engpass: str | None = None,
                    verzoegerung_tage: int = 7, wert: str = "stoerung") -> pd.Series:
    """Wert (Standard: 1.0 bei Stoerung) je Handelstag, so wie er damals schon veroeffentlicht war.
    Ein Tageswert vom Tag d gilt erst ab d + verzoegerung_tage (und dann dem naechsten Handelstag).
    engpass=None: hoechster Wert ueber alle Engpaesse."""
    a = anomalien if engpass is None else anomalien[anomalien["engpass"] == engpass]
    s = a.groupby("datum")[wert].max().astype(float)
    s.index = s.index + pd.Timedelta(days=verzoegerung_tage + 1)   # +1: Tageswert ist erst nach Tagesende komplett
    tage = pd.DatetimeIndex(handelstage).normalize()
    return s.reindex(s.index.union(tage)).ffill().reindex(tage)


def engpass_lage(anomalien: pd.DataFrame, engpaesse: pd.DataFrame | None = None, am=None) -> pd.DataFrame:
    """Lagebild an einem Tag (Standard: letzter Tag mit Daten): je Engpass Abweichung, Stoerung seit,
    und wie viel Oel rechnerisch fehlt (Oelfluss * Rueckgang). Grob: Schiffe sind nicht gleich gross,
    und Umwege bedeuten Verspaetung, nicht Verlust."""
    engpaesse = lade_engpaesse() if engpaesse is None else engpaesse
    a = anomalien if am is None else anomalien[anomalien["datum"] <= pd.Timestamp(am)]
    zeilen = []
    for name, g in a.groupby("engpass"):
        g = g.dropna(subset=["schnitt"])
        if g.empty:
            continue
        letzte = g.iloc[-1]
        seit = pd.NaT
        if letzte["stoerung"]:
            seit = letzte["datum"] - pd.Timedelta(days=int(letzte["tage_in_folge"]) - 1)
        info = engpaesse[engpaesse["engpass"] == name]
        oel = float(info["oel_mio_barrel_tag"].iloc[0]) if len(info) else np.nan
        rueckgang = min(0.0, float(letzte["abweichung"])) if pd.notna(letzte["abweichung"]) else np.nan
        zeilen.append({"engpass": name, "stand": letzte["datum"], "abweichung": letzte["abweichung"],
                       "z": letzte["z"], "stoerung": bool(letzte["stoerung"]), "stoerung_seit": seit,
                       "oel_fehlt_mio_barrel_tag": -rueckgang * oel if not np.isnan(oel) else np.nan,
                       "umweg": info["umweg"].iloc[0] if len(info) else ""})
    return pd.DataFrame(zeilen).sort_values("abweichung", ignore_index=True) if zeilen else pd.DataFrame()


# ===========================================================================
# B) Meldungen
# ===========================================================================
def _muster(engpaesse: pd.DataFrame) -> dict[str, re.Pattern]:
    return {z["engpass"]: re.compile("|".join(w.strip() for w in str(z["stichwoerter"]).split(";") if w.strip()),
                                     re.IGNORECASE)
            for z in engpaesse.to_dict("records") if str(z["stichwoerter"]).strip() not in ("", "nan")}


def engpass_erkennen(text: str, engpaesse: pd.DataFrame | None = None) -> list[str]:
    engpaesse = lade_engpaesse() if engpaesse is None else engpaesse
    return [name for name, m in _muster(engpaesse).items() if m.search(str(text))]


def meldungen_je_engpass(ereignisse: list[Ereignis], engpaesse: pd.DataFrame | None = None) -> pd.DataFrame:
    """Ereignisse (jede Art) -> Tabelle zeitpunkt, engpass, staerke, titel, uhrzeit_bekannt.
    Ein Ereignis kann mehrere Engpaesse nennen."""
    engpaesse = lade_engpaesse() if engpaesse is None else engpaesse
    zeilen = []
    for e in ereignisse:
        for name in engpass_erkennen(e.titel, engpaesse):
            zeilen.append({"zeitpunkt": e.zeitpunkt, "engpass": name, "staerke": e.staerke, "titel": e.titel,
                           "uhrzeit_bekannt": e.uhrzeit_bekannt})
    return pd.DataFrame(zeilen, columns=["zeitpunkt", "engpass", "staerke", "titel", "uhrzeit_bekannt"])


def betroffene_rohstoffe(lage: pd.DataFrame, engpaesse: pd.DataFrame | None = None) -> pd.DataFrame:
    """Gestoerte Engpaesse -> Rohstoffe, gewichtet mit dem Rueckgang der Durchfahrten."""
    engpaesse = lade_engpaesse() if engpaesse is None else engpaesse
    gestoert = lage[lage["stoerung"]] if len(lage) else lage
    starts = {("engpass", z["engpass"]): min(1.0, -float(z["abweichung"])) for z in gestoert.to_dict("records")}
    if not starts:
        return pd.DataFrame(columns=["typ", "name", "betroffenheit", "ausloeser"])
    return als_verknuepfungen(engpaesse).betroffen_von_vielen(starts)


def demo_transits(einbruch_ab="2024-01-01", rueckgang=0.5, seed=1):
    """KUENSTLICHE Daten im PortWatch-Format zum Ueben und Testen. Suezkanal ~70 Schiffe/Tag mit Wochenrhythmus und Rauschen; ab 'einbruch_ab' faellt er um
    'rueckgang'. Panamakanal bleibt ruhig."""
    rng = np.random.default_rng(seed)
    tage = pd.date_range("2023-01-01", "2024-03-31", freq="D")
    woche = 1 + 0.08 * np.sin(2 * np.pi * np.asarray(tage.dayofweek) / 7)
    suez = 70 * woche + rng.normal(0, 4, len(tage))
    suez[tage >= pd.Timestamp(einbruch_ab)] *= (1 - rueckgang)
    panama = 35 * woche + rng.normal(0, 3, len(tage))
    return pd.DataFrame({"date": list(tage) * 2, "portname": ["Suez Canal"] * len(tage) + ["Panama Canal"] * len(tage),
                         "n_total": np.r_[suez, panama].round(), "n_tanker": np.r_[suez, panama].round() // 4})
