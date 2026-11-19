"""
56  Conflict Escalation Index
=============================

Buendelt mehrere Konfliktindikatoren zu einem historischen Risikomass, berechnet aus GDELT
(kostenlos, weltweite Nachrichten in vielen Sprachen, alle 15 Minuten neu: gdeltproject.org).

Das grosse Problem: Medienverzerrung. Mehr Nachrichten heisst nicht mehr Konflikt - GDELT
erfasst ueber die Jahre immer mehr Quellen, und ein Thema kann einfach "in Mode" sein.
Deshalb rechnet der Index mit ANTEILEN (Konfliktmeldungen / alle Meldungen) statt mit
Anzahlen, vergleicht jeden Tag nur mit der eigenen Vergangenheit (robuster z-Wert) und
medien_check() prueft, ob der Index trotzdem nur der Nachrichtenmenge folgt.

Bausteine:
  lade_gdelt_export()   eine GDELT-2.0-Ereignisdatei (*.export.CSV oder .zip) einlesen
  tageswerte()          Ereignisse -> Zahlen je Tag (nach DATEADDED, also wann GDELT es WUSSTE)
  konflikt_index()      Bestandteile -> robuste z-Werte -> Index (hoch = mehr Konflikt als ueblich)
  medien_check()        haengt der Index am Wachstum der Nachrichtenmenge?
  index_auf_handelstage() ab welchem Handelstag ein Tageswert verwendet werden darf
  baue_gold_strategie()  Beispiel-Strategie im Format von validierung.py (Gold bei hohem Index)

Woher die Daten: http://data.gdeltproject.org/gdeltv2/masterfilelist.txt listet alle
15-Minuten-Dateien. Fuer Jahre an Daten sind das sehr viele Dateien; dann besser die
GDELT-Tabellen in Google BigQuery (kostenloses Kontingent) abfragen und als CSV mit den
Spalten von tageswerte() speichern. Beides konnte aus der Cloud-Umgebung NICHT live getestet werden.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from geopolitik.grundlagen import zustand_auf_handelstage

# GDELT 2.0 Events: 61 Spalten, Tabulator getrennt, keine Kopfzeile (Codebook: data.gdeltproject.org/documentation)
GDELT_SPALTEN = {0: "id", 1: "ereignis_datum", 7: "akteur1_land", 17: "akteur2_land", 25: "ist_wurzel",
                 26: "code", 28: "wurzel_code", 29: "quad_klasse", 30: "goldstein", 31: "erwaehnungen",
                 32: "quellen", 33: "artikel", 34: "ton", 53: "ort_land", 59: "hinzugefuegt", 60: "url"}
GDELT_ANZAHL_SPALTEN = 61
GEWALT_CODES = {"18", "19", "20"}          # CAMEO: Angriff, Kampf, Massengewalt
# QuadClass: 1 verbale Kooperation, 2 materielle Kooperation, 3 verbaler Konflikt, 4 materieller Konflikt

BESTANDTEILE = {               # Spalte -> Vorzeichen (+1: hoeher = mehr Konflikt)
    "anteil_material": +1, "anteil_gewalt": +1, "anteil_verbal": +1, "goldstein": -1, "ton": -1}


def lade_gdelt_export(pfad) -> pd.DataFrame:
    """Liest eine GDELT-2.0-Ereignisdatei (auch als .zip). Codes bleiben Text ('010', nicht 10)."""
    roh = pd.read_csv(pfad, sep="\t", header=None, dtype=str, quoting=3, keep_default_na=False)
    if roh.shape[1] != GDELT_ANZAHL_SPALTEN:
        raise ValueError(f"{pfad}: {roh.shape[1]} Spalten statt {GDELT_ANZAHL_SPALTEN}. Ist das eine GDELT-2.0-"
                         f"Ereignisdatei (*.export.CSV)? Mentions- und GKG-Dateien haben ein anderes Format.")
    t = roh[list(GDELT_SPALTEN)].rename(columns=GDELT_SPALTEN)
    for spalte in ("goldstein", "ton"):
        t[spalte] = pd.to_numeric(t[spalte], errors="coerce")
    for spalte in ("erwaehnungen", "quellen", "artikel", "quad_klasse"):
        t[spalte] = pd.to_numeric(t[spalte], errors="coerce").fillna(0).astype(int)
    t["ist_wurzel"] = t["ist_wurzel"] == "1"
    t["hinzugefuegt"] = pd.to_datetime(t["hinzugefuegt"], format="%Y%m%d%H%M%S", utc=True)
    t["ereignis_datum"] = pd.to_datetime(t["ereignis_datum"], format="%Y%m%d", errors="coerce")
    return t


def tageswerte(ereignisse: pd.DataFrame, akteure: list[str] | None = None, orte: list[str] | None = None,
               nur_wurzel: bool = True, max_alter_tage: int | None = 7) -> pd.DataFrame:
    """Zahlen je UTC-Tag, an dem GDELT die Ereignisse HINZUGEFUEGT hat (nicht das Ereignisdatum!
    Alte Ereignisse tauchen oft spaeter in Artikeln wieder auf.)
      akteure: CAMEO-Laendercodes (3 Buchstaben, z. B. ['IRN','ISR','USA']) - Akteur 1 oder 2
      orte:    FIPS-Laendercodes des Ortes (2 Buchstaben, z. B. ['IR','IS']) - ACHTUNG: FIPS, nicht ISO
      nur_wurzel: nur Ereignisse aus dem Hauptsatz eines Artikels (weniger Rauschen)
      max_alter_tage: Ereignisse, deren Datum laenger zurueckliegt, ignorieren (Wiederholungen)
    Gewichtung mit der Zahl der Artikel, damit grosse Ereignisse mehr zaehlen als Randnotizen.
    Spalten: meldungen, material, verbal, gewalt, anteil_material, anteil_verbal, anteil_gewalt, goldstein, ton."""
    e = ereignisse
    if nur_wurzel:
        e = e[e["ist_wurzel"]]
    if akteure or orte:
        maske = pd.Series(False, index=e.index)
        if akteure:
            maske |= e["akteur1_land"].isin(akteure) | e["akteur2_land"].isin(akteure)
        if orte:
            maske |= e["ort_land"].isin(orte)
        e = e[maske]
    e = e.copy()
    e["tag"] = e["hinzugefuegt"].dt.tz_convert("UTC").dt.tz_localize(None).dt.normalize()
    if max_alter_tage is not None:
        e = e[(e["tag"] - e["ereignis_datum"]).dt.days <= max_alter_tage]
    w = e["artikel"].clip(lower=1)
    e["w"] = w
    e["w_material"] = w * (e["quad_klasse"] == 4)
    e["w_verbal"] = w * (e["quad_klasse"] == 3)
    e["w_gewalt"] = w * e["wurzel_code"].isin(GEWALT_CODES)
    e["w_goldstein"] = w * e["goldstein"].fillna(0)
    e["w_ton"] = w * e["ton"].fillna(0)
    g = e.groupby("tag")[["w", "w_material", "w_verbal", "w_gewalt", "w_goldstein", "w_ton"]].sum()
    t = pd.DataFrame({"meldungen": g["w"], "material": g["w_material"], "verbal": g["w_verbal"],
                      "gewalt": g["w_gewalt"]})
    for teil in ("material", "verbal", "gewalt"):
        t[f"anteil_{teil}"] = t[teil] / t["meldungen"]
    t["goldstein"] = g["w_goldstein"] / g["w"]
    t["ton"] = g["w_ton"] / g["w"]
    return t.asfreq("D")


def _robuster_z(s: pd.Series, fenster: int, min_tage: int) -> pd.Series:
    vergangen = s.shift(1)                                  # heute nicht in der eigenen Basis
    median = vergangen.rolling(fenster, min_periods=min_tage).median()
    mad = vergangen.rolling(fenster, min_periods=min_tage).apply(
        lambda x: np.nanmedian(np.abs(x - np.nanmedian(x))), raw=True)
    streu = 1.4826 * mad
    streu = streu.where(streu > 1e-12)
    return ((s - median) / streu).clip(-6, 6)


def konflikt_index(tage: pd.DataFrame, fenster: int = 365, min_tage: int = 90, glaettung: int = 7,
                   bestandteile: dict[str, int] | None = None, zusatz: pd.Series | None = None) -> pd.DataFrame:
    """Je Tag: robuste z-Werte der Bestandteile (geglaettet ueber 'glaettung' Tage) und ihr Mittel = index.
    index 0 = ueblich, 2 = deutlich mehr Konflikt als im letzten Jahr, -2 = ruhiger.
    zusatz: optional eine eigene Tagesreihe (z. B. Summe der Staerke deiner Konflikt-Ereignisse),
    wird genauso behandelt und mit gemittelt.
    Nur Vergangenheit: geglaettet mit rolling, Basis ohne den aktuellen Tag."""
    bestandteile = BESTANDTEILE if bestandteile is None else bestandteile
    teile = {}
    for spalte, vorzeichen in bestandteile.items():
        if spalte not in tage.columns:
            continue
        s = tage[spalte].rolling(glaettung, min_periods=max(1, glaettung // 2)).mean()
        teile[f"z_{spalte}"] = vorzeichen * _robuster_z(s, fenster, min_tage)
    if zusatz is not None:
        s = zusatz.reindex(tage.index).fillna(0).rolling(glaettung, min_periods=1).sum()
        teile["z_zusatz"] = _robuster_z(s, fenster, min_tage)
    ergebnis = pd.DataFrame(teile, index=tage.index)
    ergebnis["index"] = ergebnis.mean(axis=1, skipna=True)
    ergebnis.loc[ergebnis.drop(columns="index").notna().sum(axis=1) < max(1, len(teile) // 2), "index"] = np.nan
    return ergebnis


def medien_check(tage: pd.DataFrame, index: pd.Series, fenster: int = 365) -> dict:
    """Haengt der Index am WACHSTUM der Nachrichtenmenge (mehr Quellen, mehr Artikel)?
    Echte Krisen erzeugen auch mehr Meldungen; das ist kein Fehler. Gefaehrlich ist der langsame
    Trend: GDELT erfasst ueber die Jahre immer mehr Quellen. Deshalb wird hier mit dem
    Jahreswachstum der Menge verglichen (log-Menge, 90-Tage-Schnitt, gegenueber Vorjahr).
      korrelation_trend        Index gegen Mengenwachstum
      korrelation_trend_naiv   dasselbe fuer einen NAIVEN Index aus reinen Konflikt-ANZAHLEN
      mittel_index / mittel_naiv  Durchschnitt beider Indizes (sollte nahe 0 liegen; ein naiver Index
                               driftet bei wachsender Menge nach oben)
    Warnung, wenn |korrelation_trend| > 0.5."""
    log_menge = np.log1p(tage["meldungen"]).rolling(90, min_periods=30).mean()
    trend = log_menge - log_menge.shift(fenster)
    naiv_s = np.log1p(tage["material"] + tage["gewalt"]).rolling(7, min_periods=3).mean()
    naiv = _robuster_z(naiv_s, fenster, 90)
    df = pd.DataFrame({"index": index, "trend": trend, "naiv": naiv}).dropna()
    if len(df) < 60:
        return {"korrelation_trend": float("nan"), "korrelation_trend_naiv": float("nan"),
                "mittel_index": float("nan"), "mittel_naiv": float("nan"), "warnung": "zu wenig Daten"}
    k1, k2 = float(df["index"].corr(df["trend"])), float(df["naiv"].corr(df["trend"]))
    return {"korrelation_trend": k1, "korrelation_trend_naiv": k2, "mittel_index": float(df["index"].mean()),
            "mittel_naiv": float(df["naiv"].mean()),
            "warnung": "Index folgt dem Wachstum der Nachrichtenmenge" if abs(k1) > 0.5 else ""}


def index_auf_handelstage(index: pd.Series, handelstage: pd.DatetimeIndex) -> pd.Series:
    """Ein UTC-Tag ist bei GDELT erst um 00:00 UTC des Folgetags komplett. Das ist 19:00/20:00 in
    New York, also nach Boersenschluss -> der Wert zaehlt ab dem NAECHSTEN Handelstag."""
    s = index.dropna()
    s.index = [pd.Timestamp(t).tz_localize("UTC") + pd.Timedelta(days=1) for t in s.index]
    return zustand_auf_handelstage(s, handelstage)


def baue_gold_strategie(index_handelstage: pd.Series, ticker: str = "GLD"):
    """Strategie fuer validierung.py: Gold halten, wenn der Konfliktindex ueber 'schwelle' liegt
    (params: {"schwelle": 1.0}). Hypothese: Gold als sicherer Hafen in Krisen. Ob das einen
    Vorteil bringt, entscheidet die Validierung - nicht die Idee."""

    def strategie(daten: dict, params: dict) -> pd.DataFrame:
        index = daten[ticker].index
        s = index_handelstage.reindex(index)
        w = (s > params.get("schwelle", 1.0)).astype(float)          # NaN -> 0 = Cash
        return pd.DataFrame({ticker: w}, index=index)

    return strategie


def demo_tageswerte(tage: int = 1500, start: str = "2019-01-01", seed: int = 5,
                    krisen: tuple = (("2020-06-01", 30), ("2022-02-20", 45))) -> pd.DataFrame:
    """KUENSTLICHE Tageswerte zum Ueben: Die Meldungsmenge waechst ueber die Jahre (wie bei GDELT),
    in den 'krisen' (Start, Dauer in Tagen) steigt der Konfliktanteil. Sagt nichts ueber echte Welt."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start, periods=tage, freq="D")
    menge = 50000 * np.exp(np.linspace(0, 0.8, tage)) * (1 + 0.05 * rng.normal(size=tage))
    material = np.full(tage, 0.10) + rng.normal(0, 0.006, tage)
    gewalt = np.full(tage, 0.04) + rng.normal(0, 0.003, tage)
    verbal = np.full(tage, 0.12) + rng.normal(0, 0.006, tage)
    goldstein = np.full(tage, 0.8) + rng.normal(0, 0.1, tage)
    ton = np.full(tage, -2.0) + rng.normal(0, 0.15, tage)
    for anfang, dauer in krisen:
        m = (idx >= pd.Timestamp(anfang)) & (idx < pd.Timestamp(anfang) + pd.Timedelta(days=dauer))
        material[m] += 0.05
        gewalt[m] += 0.03
        verbal[m] += 0.03
        goldstein[m] -= 1.0
        ton[m] -= 1.0
        menge[m] *= 1.3
    t = pd.DataFrame({"meldungen": menge, "anteil_material": material, "anteil_gewalt": gewalt,
                      "anteil_verbal": verbal, "goldstein": goldstein, "ton": ton}, index=idx)
    t["material"], t["gewalt"], t["verbal"] = (t["anteil_material"] * menge, t["anteil_gewalt"] * menge,
                                               t["anteil_verbal"] * menge)
    return t
