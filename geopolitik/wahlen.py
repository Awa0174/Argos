"""
55  Election Scenario Intelligence
==================================

Aus Umfragen eine Siegwahrscheinlichkeit je Kandidat/Partei schaetzen und daraus Szenarien
(Idee 60) mit moeglichen Marktfolgen bauen.

WICHTIG: Wahlprognosen sind sehr unsicher. Umfragen irren sich gemeinsam (alle in dieselbe
Richtung), Unentschlossene entscheiden spaet, und die Marktreaktion auf ein Ergebnis ist
selbst unsicher. Deshalb rechnet dieses Modul mit einem bewusst grossen Umfragefehler und
zeigt Wahrscheinlichkeiten, keine Gewissheiten.

Eingabe (CSV, siehe beispieldaten/umfragen.csv), eine Zeile je Kandidat und Umfrage:
  veroeffentlicht, institut, befragte, kandidat, anteil     (anteil in % oder als 0.xx)
  'veroeffentlicht' = Tag, an dem die Umfrage OEFFENTLICH war (nicht der Befragungszeitraum!).
Kostenlose Quellen: wahlrecht.de (Deutschland), Wikipedia-Umfragelisten, Wahlkommissionen.

  umfrage_schnitt()        gewichteter Schnitt: neuere und groessere Umfragen zaehlen mehr,
                           je Institut nur die neueste (sonst dominiert, wer am haeufigsten fragt)
  sieg_wahrscheinlichkeit() Monte-Carlo-Simulation mit gemeinsamem und einzelnem Umfragefehler
  fehler_aus_historie()     schaetzt den Umfragefehler aus frueheren Wahlen (besser als die Annahme)
  verlauf()                 Wahrscheinlichkeiten je Tag, nur mit damals bekannten Umfragen
  wahl_analyse()            macht daraus eine Szenario-Analyse fuer szenarien.py
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from geopolitik.szenarien import Analyse, Bedingung, Szenario

# ANNAHME: typischer Fehler des Umfrageschnitts je Kandidat in Anteilspunkten (0.025 = 2,5 Punkte).
# Davon wirkt ein Teil auf alle gemeinsam (systematischer Fehler). Mit fehler_aus_historie() ersetzen.
STANDARD_FEHLER = 0.025
STANDARD_GEMEINSAM = 0.5


def lade_umfragen(pfad_oder_tabelle) -> pd.DataFrame:
    t = (pfad_oder_tabelle.copy() if isinstance(pfad_oder_tabelle, pd.DataFrame)
         else pd.read_csv(pfad_oder_tabelle, comment="#"))
    fehlend = {"veroeffentlicht", "institut", "kandidat", "anteil"} - set(t.columns)
    if fehlend:
        raise ValueError(f"Umfragen: Spalten fehlen: {', '.join(sorted(fehlend))}")
    t["veroeffentlicht"] = pd.to_datetime(t["veroeffentlicht"]).dt.normalize()
    t["anteil"] = t["anteil"].astype(float)
    if t["anteil"].max() > 1.0:
        t["anteil"] = t["anteil"] / 100.0
    if "befragte" not in t.columns:
        t["befragte"] = 1000
    t["befragte"] = t["befragte"].fillna(1000).astype(float)
    return t.sort_values("veroeffentlicht", ignore_index=True)


def umfrage_schnitt(umfragen: pd.DataFrame, am, halbwertszeit_tage: float = 14, max_alter_tage: int = 60,
                    nur_neueste_je_institut: bool = True) -> pd.DataFrame:
    """Gewichteter Schnitt der bis 'am' veroeffentlichten Umfragen.
    Gewicht = 0.5^(Alter/Halbwertszeit) * Wurzel(Befragte/1000).
    Rueckgabe: kandidat, anteil, anteil_normiert (ohne Unentschlossene/Sonstige auf 1 gebracht),
    umfragen (Anzahl genutzter Umfragen)."""
    tag = pd.Timestamp(am).normalize()
    u = umfragen[(umfragen["veroeffentlicht"] <= tag)
                 & (umfragen["veroeffentlicht"] > tag - pd.Timedelta(days=max_alter_tage))].copy()
    if u.empty:
        return pd.DataFrame(columns=["kandidat", "anteil", "anteil_normiert", "umfragen"])
    if nur_neueste_je_institut:
        neueste = u.groupby("institut")["veroeffentlicht"].transform("max")
        u = u[u["veroeffentlicht"] == neueste]
    alter = (tag - u["veroeffentlicht"]).dt.days
    u["gewicht"] = 0.5 ** (alter / halbwertszeit_tage) * np.sqrt(u["befragte"] / 1000.0)
    g = u.groupby("kandidat").apply(lambda x: np.average(x["anteil"], weights=x["gewicht"]), include_groups=False)
    n = u.groupby("kandidat")["institut"].nunique()
    t = pd.DataFrame({"kandidat": g.index, "anteil": g.values, "umfragen": n.reindex(g.index).values})
    t["anteil_normiert"] = t["anteil"] / t["anteil"].sum()
    return t.sort_values("anteil", ascending=False, ignore_index=True)


def sieg_wahrscheinlichkeit(schnitt: pd.DataFrame, fehler: float = STANDARD_FEHLER,
                            gemeinsam: float = STANDARD_GEMEINSAM, schwelle: float | None = None,
                            simulationen: int = 20000, seed: int = 0) -> pd.DataFrame:
    """Simuliert viele moegliche Wahlausgaenge um den Umfrageschnitt herum.
    fehler    Standardabweichung je Kandidat (Anteilspunkte, 0.025 = 2,5 Punkte)
    gemeinsam Anteil (0 bis 1) des Fehlers, der systematisch ist: Er nimmt dem Fuehrenden etwas weg
              und verteilt es auf die anderen (Umfragen liegen oft gemeinsam daneben).
    schwelle  optional, z. B. 0.05 fuer die 5-%-Huerde: P(Anteil >= schwelle) je Kandidat.
    Rueckgabe: kandidat, anteil, sieg (Wahrscheinlichkeit, staerkster zu werden), ueber_schwelle."""
    if schnitt.empty:
        raise ValueError("Keine Umfragen im Zeitraum")
    rng = np.random.default_rng(seed)
    a = schnitt["anteil_normiert"].to_numpy()
    k = len(a)
    einzeln = rng.normal(0, fehler * np.sqrt(1 - gemeinsam), (simulationen, k))
    # systematischer Fehler: eine gemeinsame Verschiebung "gegen den Fuehrenden", summiert auf 0
    richtung = np.where(np.arange(k) == np.argmax(a), -1.0, 1.0 / max(k - 1, 1))
    system = rng.normal(0, fehler * np.sqrt(gemeinsam), (simulationen, 1)) * richtung
    sim = np.clip(a + einzeln + system, 0, None)
    sim = sim / sim.sum(axis=1, keepdims=True)
    sieger = np.bincount(sim.argmax(axis=1), minlength=k) / simulationen
    t = pd.DataFrame({"kandidat": schnitt["kandidat"].values, "anteil": a, "sieg": sieger})
    if schwelle is not None:
        t["ueber_schwelle"] = (sim >= schwelle).mean(axis=0)
    return t


def fehler_aus_historie(vergleich: pd.DataFrame) -> float:
    """vergleich: fruehere Wahlen mit Spalten umfrage_schnitt und ergebnis (beides Anteile 0 bis 1,
    Umfrageschnitt z. B. eine Woche vor der Wahl). Rueckgabe: Standardabweichung der Abweichung.
    Mit weniger als ~10 Werten bleibt die Schaetzung grob."""
    d = vergleich["ergebnis"].astype(float) - vergleich["umfrage_schnitt"].astype(float)
    if len(d) < 3:
        raise ValueError("Zu wenige fruehere Ergebnisse (mindestens 3)")
    return float(np.sqrt((d ** 2).mean()))


def verlauf(umfragen: pd.DataFrame, tage: pd.DatetimeIndex, **einstellungen) -> pd.DataFrame:
    """Siegwahrscheinlichkeit je Tag (Spalten = Kandidaten), jeweils nur mit Umfragen bis zu diesem Tag."""
    zeilen = {}
    schnitt_args = {k: einstellungen.pop(k) for k in ("halbwertszeit_tage", "max_alter_tage") if k in einstellungen}
    for tag in pd.DatetimeIndex(tage):
        s = umfrage_schnitt(umfragen, tag, **schnitt_args)
        if s.empty:
            continue
        p = sieg_wahrscheinlichkeit(s, simulationen=5000, **einstellungen)
        zeilen[tag] = dict(zip(p["kandidat"], p["sieg"]))
    return pd.DataFrame.from_dict(zeilen, orient="index").reindex(pd.DatetimeIndex(tage))


def wahl_analyse(id: str, frage: str, wahltag, erstellt, wahrscheinlichkeiten: pd.DataFrame,
                 wirkungen: dict[str, dict[str, float]], indikator: str | None = None,
                 nachlauf_tage: int = 14) -> Analyse:
    """Baut aus sieg_wahrscheinlichkeit() eine Szenario-Analyse: je Kandidat ein Szenario
    'X gewinnt' mit der pruefbaren Bedingung  <indikator> == X  bis Wahltag + nachlauf_tage.
    wirkungen: {kandidat: {"SPY": -3.0, ...}} deine Einschaetzung der Marktfolgen in %.
    Wahrscheinlichkeiten werden auf 1 % bis 99 % begrenzt (0 und 100 % gibt es bei Wahlen nicht)."""
    indikator = indikator or f"wahlsieger_{id}"
    frist = str((pd.Timestamp(wahltag) + pd.Timedelta(days=nachlauf_tage)).date())
    p = wahrscheinlichkeiten.set_index("kandidat")["sieg"].clip(0.01, 0.99)
    p = p / p.sum()
    szen = [Szenario(f"{k} gewinnt", float(round(v, 4)), [Bedingung(indikator, "==", k, frist)],
                     dict(wirkungen.get(k, {})))
            for k, v in p.items()]
    szen[0].wahrscheinlichkeit = round(1.0 - sum(s.wahrscheinlichkeit for s in szen[1:]), 4)   # Rundung ausgleichen
    return Analyse(id=id, frage=frage, erstellt=str(pd.Timestamp(erstellt).date()), frist=frist, szenarien=szen)
