"""
78  Weather Commodity Analyzer - Wetter und Rohstoffe
==================================================

Quelle: Open-Meteo Historical Weather API (https://open-meteo.com), kein Schluessel noetig,
kostenlos fuer NICHT-kommerzielle Nutzung. Taegliche Hoechst-/Tiefsttemperatur und Niederschlag
fuer beliebige Orte seit 1940 (Reanalyse ERA5). Wichtig: ERA5 kommt mit ca. 5 Tagen Verzug.
Deshalb gilt im Backtest jeder Wettertag erst VERZUG_TAGE spaeter als bekannt - genau so,
wie es im Live-Betrieb mit dieser Quelle waere.

Zwei Anwendungen:
  78a Kaelte und Erdgas (UNG)
      Heizgradtage (HDD): wie viel kaelter als 18,3 Grad (65 Fahrenheit) war es im Tagesmittel?
      Das ist das Mass, mit dem der Gasmarkt rechnet. Gewichtet nach Einwohnern grosser
      US-Ballungsraeume (ungefaehr wie die "population-weighted HDD" der Wetterdienste).
      Hypothese: Winterwochen deutlich kaelter als normal -> mehr Gasverbrauch -> Gas fester.
  78b Hitze und Trockenheit im Maisguertel (CORN)
      Juni bis August: Tage ueber 32 Grad und fehlender Regen in Iowa, Illinois, Nebraska,
      Indiana, Minnesota. Hypothese: Hitzestress zur Bluete -> kleinere Ernte -> Mais fester.

Ehrlich vorweg: Der Markt handelt WETTERPROGNOSEN, nicht vergangenes Wetter. Wenn ein
Kaelteeinbruch gemessen ist, war er meist seit Tagen vorhergesagt und im Preis.
Ein Vorteil aus beobachtetem Wetter mit 5 Tagen Verzug waere daher eine Ueberraschung.
Prognose-Archive (z. B. Open-Meteo "Historical Forecast API") reichen nur bis 2021/2022 zurueck -
fuer einen belastbaren Backtest zu kurz. Das waere der naechste Ausbauschritt.
Ausserdem: UNG verliert durch das Rollen der Terminkontrakte ueber die Jahre stark an Wert.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import basis as b

URL = "https://archive-api.open-meteo.com/v1/archive"
VERZUG_TAGE = 5
BASIS_GRAD = 18.3            # 65 Fahrenheit
HITZE_GRAD = 32.0            # ab hier leidet Mais (rund 90 Fahrenheit)
QUELLE_GAS = "alt:wetter_gas"
QUELLE_MAIS = "alt:wetter_mais"

# Name: (Breite, Laenge, Gewicht = Einwohner des Ballungsraums in Mio., grob)
GAS_ORTE = {
    "New York": (40.71, -74.01, 19.5), "Chicago": (41.88, -87.63, 9.4),
    "Philadelphia": (39.95, -75.17, 6.2), "Boston": (42.36, -71.06, 4.9),
    "Detroit": (42.33, -83.05, 4.3), "Washington": (38.91, -77.04, 6.3),
    "Minneapolis": (44.98, -93.27, 3.7), "Atlanta": (33.75, -84.39, 6.2),
    "Dallas": (32.78, -96.80, 7.9), "Houston": (29.76, -95.37, 7.3),
}
MAIS_ORTE = {
    "Des Moines IA": (41.59, -93.62, 1.0), "Champaign IL": (40.12, -88.24, 1.0),
    "Lincoln NE": (40.81, -96.70, 1.0), "Indianapolis IN": (39.77, -86.16, 1.0),
    "Mankato MN": (44.16, -94.00, 1.0),
}


# ===========================================================================
# Laden
# ===========================================================================
def antwort_lesen(antwort: dict) -> pd.DataFrame:
    """Open-Meteo-JSON (ein Ort) -> DataFrame mit tmax, tmin, regen je Tag."""
    d = antwort["daily"]
    return pd.DataFrame({
        "tmax": pd.to_numeric(pd.Series(d["temperature_2m_max"]), errors="coerce").values,
        "tmin": pd.to_numeric(pd.Series(d["temperature_2m_min"]), errors="coerce").values,
        "regen": pd.to_numeric(pd.Series(d["precipitation_sum"]), errors="coerce").values,
    }, index=pd.to_datetime(d["time"]))


def lade_ort(name: str, breite: float, laenge: float, start: str, neu_laden: bool = False) -> pd.DataFrame:
    """Ein Ort. Beim ersten Mal die ganze Historie, danach nur die letzten Wochen nachladen.
    Grund: Open-Meteo zaehlt lange Zeitraeume als viele Abrufe (Tageslimit fuer Gratis-Nutzung).
    Bricht das erste Laden ab, sind die schon geladenen Orte gespeichert - morgen weitermachen."""
    cache = "wetter_" + "".join(c for c in name if c.isalnum())
    alt = None if neu_laden else b.aus_cache(cache, max_alter_stunden=1e9)
    ende = pd.Timestamp.today().normalize() - pd.Timedelta(days=2)
    if alt is not None and len(alt):
        if (ende - alt.index[-1]).days < 3:
            return alt
        von = alt.index[-1] - pd.Timedelta(days=14)          # ERA5 wird in den ersten Tagen noch korrigiert
    else:
        von = pd.Timestamp(start)
    antwort = b.http_json(URL, {"latitude": breite, "longitude": laenge, "start_date": von.strftime("%Y-%m-%d"),
                                "end_date": ende.strftime("%Y-%m-%d"), "timezone": "auto",
                                "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum"})
    neu = antwort_lesen(antwort).dropna(how="all")
    df = neu if alt is None else pd.concat([alt.loc[:von - pd.Timedelta(days=1)], neu])
    b.in_cache(cache, df)
    return df


def lade_alles(start: str = "1998-01-01", neu_laden: bool = False) -> dict[str, dict[str, pd.DataFrame]]:
    return {
        "gas": {n: lade_ort(n, la, lo, start, neu_laden) for n, (la, lo, _) in GAS_ORTE.items()},
        "mais": {n: lade_ort(n, la, lo, start, neu_laden) for n, (la, lo, _) in MAIS_ORTE.items()},
    }


# ===========================================================================
# Merkmale je Kalendertag
# ===========================================================================
def gradtage(tmax: pd.Series, tmin: pd.Series) -> pd.DataFrame:
    """Heiz- und Kuehlgradtage (Grad Celsius x Tage) aus dem Tagesmittel (tmax+tmin)/2."""
    mittel = (tmax + tmin) / 2
    return pd.DataFrame({"hdd": (BASIS_GRAD - mittel).clip(lower=0), "cdd": (mittel - BASIS_GRAD).clip(lower=0)})


def gewichtet(orte: dict[str, pd.DataFrame], gewichte: dict[str, float], spalte_fn) -> pd.Series:
    """Gewichteter Mittelwert ueber Orte. Fehlt ein Ort an einem Tag, zaehlen die uebrigen."""
    werte = pd.DataFrame({n: spalte_fn(df) for n, df in orte.items()})
    g = pd.Series({n: gewichte[n] for n in werte.columns})
    maske = werte.notna()
    return (werte.fillna(0) * g).sum(axis=1) / (maske * g).sum(axis=1).replace(0, np.nan)


def gas_tageswerte(orte: dict[str, pd.DataFrame]) -> pd.DataFrame:
    gew = {n: w for n, (_, _, w) in GAS_ORTE.items()}
    return pd.DataFrame({"hdd": gewichtet(orte, gew, lambda d: gradtage(d["tmax"], d["tmin"])["hdd"])})


def mais_tageswerte(orte: dict[str, pd.DataFrame]) -> pd.DataFrame:
    gew = {n: w for n, (_, _, w) in MAIS_ORTE.items()}
    return pd.DataFrame({
        "hitze": gewichtet(orte, gew, lambda d: (d["tmax"] > HITZE_GRAD).astype(float).where(d["tmax"].notna())),
        "regen": gewichtet(orte, gew, lambda d: d["regen"]),
    })


def als_quellen(roh: dict, handelstage: pd.DatetimeIndex, verzug: int = VERZUG_TAGE) -> dict[str, pd.DataFrame]:
    """Tageswerte -> Verfuegbarkeits-Tabellen. Ein Wettertag gilt 'verzug' Tage spaeter als bekannt,
    Uhrzeit unbekannt -> erst ab dem naechsten Handelstag danach."""
    out = {}
    for name, quelle, fn in [("gas", QUELLE_GAS, gas_tageswerte), ("mais", QUELLE_MAIS, mais_tageswerte)]:
        if name in roh and roh[name]:
            werte = fn(roh[name]).asfreq("D")
            out[quelle] = b.verfuegbarkeits_tabelle(werte, werte.index + pd.Timedelta(days=verzug),
                                                    handelstage, None)
    return out


def _je_tag(tab: pd.DataFrame, spalte: str) -> pd.Series:
    """Spalte der Verfuegbarkeits-Tabelle, aber mit Kalendertag (periode) als Index."""
    return pd.Series(tab[spalte].values, index=pd.DatetimeIndex(tab["periode"])).asfreq("D")


def _zurueck(werte: pd.Series, tab: pd.DataFrame) -> pd.Series:
    """Ergebnis je Kalendertag wieder an die Verfuegbarkeits-Tage der Tabelle haengen."""
    return pd.Series(werte.reindex(pd.DatetimeIndex(tab["periode"])).values, index=tab.index)


def hdd_anomalie(tab: pd.DataFrame, tage: int = 14) -> pd.Series:
    """Summe (HDD - Normal) ueber die letzten 'tage' Wettertage. Positiv = kaelter als normal."""
    hdd = _je_tag(tab, "hdd")
    abw = hdd - b.tages_klimanorm(hdd, jahre=10)
    return abw.rolling(tage, min_periods=tage - 2).sum()


def score_kaelte(tab: pd.DataFrame, params: dict) -> pd.Series:
    """Nur im Heizwinter (November bis Maerz, nach Wettertag) - sonst kein Signal (-> Cash)."""
    a = hdd_anomalie(tab, params.get("tage", 14))
    winter = a.index.month.isin([11, 12, 1, 2, 3])
    return _zurueck(a.where(winter), tab)


def maisstress(tab: pd.DataFrame, tage: int = 30) -> pd.Series:
    """Hitzetage und Regen der letzten 'tage' gegen Normal, als Summe zweier z-Werte.
    Positiv = heisser und/oder trockener als normal (nur Juni bis August)."""
    hitze = _je_tag(tab, "hitze").rolling(tage, min_periods=tage - 3).sum()
    regen = _je_tag(tab, "regen").rolling(tage, min_periods=tage - 3).sum()
    teile = []
    for s, vorzeichen in [(hitze, 1), (regen, -1)]:
        norm = b.tages_klimanorm(s, jahre=10, breite_tage=5)
        abw = s - norm
        sommer = abw.where(abw.index.month.isin([6, 7, 8]))
        streu = sommer.expanding(min_periods=300).std().shift(1)      # nur fruehere Sommer
        teile.append(vorzeichen * abw / streu)
    stress = (teile[0] + teile[1]).where(hitze.index.month.isin([6, 7, 8]))
    return stress


def score_mais(tab: pd.DataFrame, params: dict) -> pd.Series:
    return _zurueck(maisstress(tab, params.get("tage", 30)), tab)


def katalog() -> dict:
    from validierung import parameter_gitter as g
    return {
        "78a Kaelte-Anomalie (UNG)": (
            b.long_flat_strategie("UNG", QUELLE_GAS, score_kaelte, max_alter_tage=10),
            g(tage=[7, 14], schwelle=[0.0, 15.0]), {"tage": 14, "schwelle": 0.0}),
        "78b Hitze und Duerre im Maisguertel (CORN)": (
            b.long_flat_strategie("CORN", QUELLE_MAIS, score_mais, max_alter_tage=10),
            g(tage=[30], schwelle=[0.5, 1.5]), {"tage": 30, "schwelle": 0.5}),
    }


def lagebild(quellen: dict) -> dict[str, str]:
    out = {}
    if QUELLE_GAS in quellen:
        tab = quellen[QUELLE_GAS]
        a = hdd_anomalie(tab).dropna()
        if len(a):
            out[f"Heizgradtage 14 Tage bis {a.index[-1].date()} gegen Normal"] = \
                f"{a.iloc[-1]:+.1f} (positiv = kaelter, Stand mit {VERZUG_TAGE} Tagen Verzug)"
    if QUELLE_MAIS in quellen:
        s = maisstress(quellen[QUELLE_MAIS]).dropna()
        if len(s):
            out[f"Mais-Stress (Sommer) zuletzt {s.index[-1].date()}"] = f"{s.iloc[-1]:+.2f}"
    return out


# ===========================================================================
# Kuenstliche Daten
# ===========================================================================
def demo_roh(start: str = "1993-01-01", ende: str = "2026-11-12", seed: int = 9) -> dict:
    rng = np.random.default_rng(seed)
    tage = pd.date_range(start, ende, freq="D")
    n = len(tage)
    jahr = np.cos(2 * np.pi * (tage.dayofyear.values - 200) / 365.25)    # Sommer = +1

    def ort(mittel, amplitude):
        wetter = pd.Series(rng.normal(0, 1, n)).ewm(alpha=0.3).mean().values * 6   # Wetterlagen halten an
        tm = mittel + amplitude * jahr + wetter
        spanne = 5 + rng.random(n) * 6
        regen = np.where(rng.random(n) < 0.3, rng.exponential(6, n), 0.0)
        return pd.DataFrame({"tmax": tm + spanne, "tmin": tm - spanne, "regen": regen}, index=tage)

    return {"gas": {name: ort(13 + (40 - la) * 0.6, 12) for name, (la, _, _) in GAS_ORTE.items()},
            "mais": {name: ort(11, 14) for name in MAIS_ORTE}}
