"""
Marktanalyse und Signale fuer Gold (Kategorie C, Punkte 21-30)
==============================================================

Gold wird ueber den ETF GLD gehandelt (Yahoo-Tagesdaten mit echtem Boersenvolumen).
Kontext-Werte, ebenfalls Tagesdaten von Yahoo:
  DX-Y.NYB  US-Dollar-Index        ^TNX  Rendite 10-jaehriger US-Staatsanleihen (in %)
  SPY       US-Aktien (S&P 500)    ^VIX  Volatilitaetsindex (Angst-Barometer)

Was hier drin ist (Nummern wie in deiner Liste):
  21 Multi-Timeframe Trend      -> multi_timeframe(),        strategie_multi_timeframe()
  22 Gold-Dollar-Divergenz      -> gold_dollar_divergenz(),  strategie_gold_dollar()
  23 Handelszeiten              -> nacht_und_tag()  (Tagesdaten: Nacht vs. US-Handelszeit)
                                   sitzungs_analyse() (Stundendaten, z. B. spaeter aus MT5)
  24 Volumen-bestaetigte Ausbrueche -> ausbrueche(),         strategie_ausbruch()
  25 Mean Reversion             -> mean_reversion(),         strategie_mean_reversion()
  26 Volatilitaets-Kompression  -> kompression(), kompression_auswertung(), strategie_kompression()
  27 VWAP-Abstand               -> rollender_vwap(),         strategie_vwap()
                                   (VWAP aus TAGES-Daten ueber 20 Tage, kein Intraday-VWAP!)
  30 Cross-Asset-Bestaetigung   -> cross_asset(),            strategie_cross_asset()
  28 Order Flow, 29 Spot-Futures-Basis: NICHT gebaut, dafuer fehlen die Daten (siehe ANLEITUNG_SIGNALE.md).

Jede strategie_...() hat dieselbe Form wie in validierung.py:
    strategie(daten, params) -> gewichte   (Spalte GLD, 1.0 = ganzes Konto in Gold, 0.0 = Cash)
entschieden mit dem SCHLUSSKURS des Tages, gehandelt wird am naechsten Morgen.
Deshalb laufen alle durch die Validierung (signale_validieren.py) - kein Signal gilt
als Vorteil, bevor es dort bestanden hat.

Alle Berechnungen schauen nur in die Vergangenheit (rolling, shift). Die einzige Ausnahme
ist kompression_auswertung(): Sie ist Forschung und schaut absichtlich in die Zukunft.
"""
from __future__ import annotations

import math
from statistics import NormalDist

import numpy as np
import pandas as pd

GOLD = "GLD"
DOLLAR = "DX-Y.NYB"
ZINS = "^TNX"
AKTIEN = "SPY"
VOLA = "^VIX"
ALLE_WERTE = [GOLD, DOLLAR, ZINS, AKTIEN, VOLA]
TAGE_PRO_JAHR = 252
_N = NormalDist()


# ===========================================================================
# Daten
# ===========================================================================
def lade_daten(start: str = "2005-01-01") -> dict[str, pd.DataFrame]:
    """Tagesdaten mit Volumen von Yahoo. Massgeblich sind die Handelstage von GLD.
    Fehlt bei einem Kontext-Wert ein Tag (andere Feiertage), gilt der letzte bekannte Kurs
    (hoechstens 3 Tage alt). Das schaut nur zurueck, also kein Blick in die Zukunft."""
    import yfinance as yf
    roh = yf.download(ALLE_WERTE, start=start, auto_adjust=True, progress=False, group_by="ticker")
    if roh.empty:
        raise SystemExit("Keine Daten erhalten. Internet pruefen oder mit --demo starten.")
    gold = roh[GOLD][["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
    daten = {GOLD: gold}
    for t in ALLE_WERTE[1:]:
        df = roh[t][["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
        if df.empty:
            raise SystemExit(f"Keine Daten fuer {t}. Yahoo-Ticker pruefen.")
        daten[t] = df.reindex(gold.index).ffill(limit=3)
    erster = max(df["Close"].first_valid_index() for df in daten.values())
    return {t: df.loc[erster:] for t, df in daten.items()}


def demo_daten(tage: int = 5000, seed: int = 3, start: str = "2005-01-03") -> dict[str, pd.DataFrame]:
    """Kuenstliche Kurse, nur damit der Code ohne Internet laeuft.
    Gold haengt hier (wie in echt, grob) negativ am Dollar und an den Zinsen.
    Ergebnisse mit diesen Daten sagen NICHTS ueber echte Maerkte."""
    rng = np.random.default_rng(seed)
    index = pd.bdate_range(start, periods=tage)
    dollar_r = rng.normal(0.0, 0.005, tage)
    zins_aend = rng.normal(0.0, 0.05, tage)
    aktien_r = rng.normal(0.0004, 0.012, tage)
    gold_r = 0.0003 - 0.5 * dollar_r - 0.02 * zins_aend + rng.normal(0, 0.009, tage)

    def ohlcv(r, start_kurs, volumen=True):
        close = start_kurs * np.exp(np.cumsum(r))
        open_ = close * np.exp(rng.normal(0, 0.003, tage))
        high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.004, tage)))
        low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.004, tage)))
        vol = (rng.lognormal(16, 0.4, tage) * (1 + 30 * np.abs(r))) if volumen else np.zeros(tage)
        return pd.DataFrame({"Open": open_, "High": high, "Low": low, "Close": close, "Volume": vol},
                            index=index)

    zins = np.clip(3 + np.cumsum(zins_aend), 0.2, 8)
    vix = np.clip(18 * np.exp(np.cumsum(rng.normal(0, 0.05, tage)) * 0.3 - 6 * np.convolve(
        aktien_r, np.ones(20) / 20, mode="same")), 9, 80)
    return {
        GOLD: ohlcv(gold_r, 60),
        DOLLAR: ohlcv(dollar_r, 85, volumen=False),
        ZINS: pd.DataFrame({"Open": zins, "High": zins, "Low": zins, "Close": zins, "Volume": 0.0}, index=index),
        AKTIEN: ohlcv(aktien_r, 120),
        VOLA: pd.DataFrame({"Open": vix, "High": vix, "Low": vix, "Close": vix, "Volume": 0.0}, index=index),
    }


def _gewicht(position: pd.Series) -> pd.DataFrame:
    """0/1-Position -> Gewichte-Tabelle im Format von validierung.py (nur Spalte GLD)."""
    return position.fillna(0.0).astype(float).to_frame(GOLD)


def _ein_aus(einstieg: pd.Series, ausstieg: pd.Series) -> pd.Series:
    """Position 1 ab einem Einstiegs-Tag, bis ein Ausstiegs-Tag kommt (dann 0).
    Kommen beide am selben Tag, gewinnt der Einstieg."""
    pos = pd.Series(np.nan, index=einstieg.index)
    pos[ausstieg.fillna(False).astype(bool)] = 0.0
    pos[einstieg.fillna(False).astype(bool)] = 1.0
    return pos.ffill().fillna(0.0)


# ===========================================================================
# 21  Multi-Timeframe Trend Analyzer
# ===========================================================================
def multi_timeframe(close: pd.Series, kurz: int = 20, mittel: int = 100, lang: int = 250) -> pd.DataFrame:
    """Trend in drei Zeitfenstern: +1 = Kurs ueber seinem Durchschnitt, -1 = darunter.
    'einig' ist +1 / -1, wenn alle drei gleich zeigen, sonst 0 (widerspruechlich -> Finger weg).
    Mit Tagesdaten sind die Zeitfenster Tage, Wochen und Monate - Stundencharts gehen erst mit MT5."""
    t = pd.DataFrame(index=close.index)
    for name, n in [("kurz", kurz), ("mittel", mittel), ("lang", lang)]:
        sma = close.rolling(n).mean()
        t[name] = np.where(sma.isna(), np.nan, np.where(close > sma, 1.0, -1.0))
    summe = t[["kurz", "mittel", "lang"]].sum(axis=1, min_count=3)
    t["einig"] = np.where(summe == 3, 1.0, np.where(summe == -3, -1.0, 0.0))
    t.loc[summe.isna(), "einig"] = np.nan
    return t


def strategie_multi_timeframe(daten, params) -> pd.DataFrame:
    """In Gold, wenn alle drei Zeitfenster aufwaerts zeigen.
    params: kurz, mittel, lang. Mit nur_lang=True: nur das lange Fenster (Vergleich ohne Filter)."""
    close = daten[GOLD]["Close"]
    t = multi_timeframe(close, params.get("kurz", 20), params.get("mittel", 100), params["lang"])
    if params.get("nur_lang"):
        return _gewicht((t["lang"] == 1).astype(float))
    return _gewicht((t["einig"] == 1).astype(float))


# ===========================================================================
# 22  Gold-Dollar Divergence Detector
# ===========================================================================
def gold_dollar_divergenz(gold: pd.Series, dollar: pd.Series, fenster: int = 120,
                          summe_tage: int = 20) -> pd.DataFrame:
    """Normalerweise faellt Gold, wenn der Dollar steigt (Gold kostet in Dollar).
    Wir schaetzen laufend, WIE STARK Gold auf den Dollar reagiert (Beta), und messen,
    wie weit Gold in den letzten 'summe_tage' davon abgewichen ist.
      beta      : Reaktion von Gold auf 1 % Dollar (meist negativ)
      korrelation
      abweichung: Gold-Rendite minus 'was der Dollar erwarten liess', aufsummiert
      z         : abweichung in Standardabweichungen. z = -2 -> Gold ungewoehnlich schwach."""
    rg = np.log(gold).diff()
    rd = np.log(dollar).diff()
    beta = (rg.rolling(fenster).cov(rd) / rd.rolling(fenster).var()).shift(1)   # nur Vergangenheit
    rest = rg - beta * rd
    streuung = rest.rolling(fenster).std().shift(1)
    abweichung = rest.rolling(summe_tage).sum()
    return pd.DataFrame({
        "beta": beta,
        "korrelation": rg.rolling(fenster).corr(rd),
        "abweichung": abweichung,
        "z": abweichung / (streuung * math.sqrt(summe_tage)),
    })


def strategie_gold_dollar(daten, params) -> pd.DataFrame:
    """Gold ist gemessen am Dollar ungewoehnlich schwach (z < -schwelle) -> kaufen,
    raus, wenn die Abweichung verschwunden ist (z > 0)."""
    d = gold_dollar_divergenz(daten[GOLD]["Close"], daten[DOLLAR]["Close"],
                              params.get("fenster", 120), params.get("summe_tage", 20))
    return _gewicht(_ein_aus(d["z"] < -params["schwelle"], d["z"] > 0))


# ===========================================================================
# 23  Trading Session Analyzer
# ===========================================================================
def _statistik(r: pd.Series, name: str) -> dict:
    r = r.dropna()
    n = len(r)
    s = r.std()
    t = r.mean() / (s / math.sqrt(n)) if n > 1 and s > 0 else 0.0
    return {"Teil": name, "Tage": n, "Rendite/Jahr": r.mean() * TAGE_PRO_JAHR,
            "Vola/Jahr": s * math.sqrt(TAGE_PRO_JAHR), "Anteil Plus-Tage": (r > 0).mean(),
            "t-Wert": t, "p-Wert": 2 * (1 - _N.cdf(abs(t)))}


def nacht_und_tag(df: pd.DataFrame) -> pd.DataFrame:
    """Was mit Tagesdaten geht: Die Rendite jedes Tages in zwei Teile zerlegen.
      Nacht = Schluss gestern -> Eroeffnung heute  (Asien + Europa, GLD ist zu)
      Tag   = Eroeffnung -> Schluss                 (US-Handelszeit 15:30-22:00 deutscher Zeit)
    Asien und Europa lassen sich so NICHT trennen - dafuer braucht es Stundendaten (sitzungs_analyse).
    p-Wert < 0,05: Durchschnitt dieses Teils unterscheidet sich klar von null."""
    nacht = np.log(df["Open"] / df["Close"].shift(1))
    tag = np.log(df["Close"] / df["Open"])
    return pd.DataFrame([_statistik(nacht, "Nacht (Asien+Europa)"),
                         _statistik(tag, "Tag (USA)"),
                         _statistik(nacht + tag, "Ganzer Tag")]).set_index("Teil")


# Feste UTC-Stunden (Sommer-/Winterzeit vereinfacht). [von, bis)
SITZUNGEN_UTC = {"Asien": (0, 7), "Europa": (7, 13), "USA": (13, 21), "Spaet/Pause": (21, 24)}


def sitzungs_analyse(stunden: pd.DataFrame, zeitzone: str = "UTC",
                     sitzungen: dict = SITZUNGEN_UTC) -> pd.DataFrame:
    """Fuer STUNDEN-Kerzen (z. B. XAUUSD H1 aus MetaTrader 5).
    stunden: DataFrame mit Close, Index = Zeitpunkt des Kerzen-BEGINNS.
    zeitzone: Zeitzone dieser Zeitstempel. Achtung: MT5-Server laufen oft auf
              Osteuropa-Zeit (z. B. 'Europe/Athens'), nicht UTC - beim Broker nachsehen!
    Ergebnis je Sitzung: Durchschnittsrendite, Schwankung und Anteil an der Tagesbewegung."""
    s = stunden.copy()
    idx = s.index
    if idx.tz is None:      # Zeitumstellung: doppelte/fehlende Stunde verwerfen statt abstuerzen
        idx = idx.tz_localize(zeitzone, ambiguous="NaT", nonexistent="NaT")
    s.index = idx.tz_convert("UTC")
    s = s[s.index.notna()]
    r = np.log(s["Close"]).diff()
    abstand = s.index.to_series().diff()
    r = r[abstand == pd.Timedelta(hours=1)]       # nur echte Stunde-zu-Stunde-Schritte (Wochenenden raus)
    stunde = r.index.hour
    zeilen = []
    gesamt_abs = r.abs().groupby(r.index.date).sum().sum()
    for name, (von, bis) in sitzungen.items():
        teil = r[(stunde >= von) & (stunde < bis)]
        je_tag = teil.groupby(teil.index.date).sum()
        z = _statistik(je_tag, name)
        z["Anteil an Bewegung"] = teil.abs().sum() / gesamt_abs if gesamt_abs > 0 else np.nan
        zeilen.append(z)
    return pd.DataFrame(zeilen).set_index("Teil")


# ===========================================================================
# 24  Volume-Verified Breakouts
# ===========================================================================
def ausbrueche(df: pd.DataFrame, fenster: int = 20, vol_fenster: int = 50) -> pd.DataFrame:
    """Ausbruch = Schluss ueber dem hoechsten Hoch der letzten 'fenster' Tage (ohne heute).
    vol_verhaeltnis = heutiges Volumen / Durchschnitt der letzten 'vol_fenster' Tage.
    Volumen von GLD ist echtes Boersenvolumen. Bei Index-Werten ohne Volumen geht das nicht."""
    if "Volume" not in df or (df["Volume"].fillna(0) <= 0).mean() > 0.5:
        raise ValueError("Keine brauchbaren Volumendaten (mehr als die Haelfte der Tage 0 oder leer).")
    hoch = df["High"].rolling(fenster).max().shift(1)
    vol_schnitt = df["Volume"].replace(0, np.nan).rolling(vol_fenster, min_periods=vol_fenster // 2).mean().shift(1)
    return pd.DataFrame({
        "ausbruch": df["Close"] > hoch,
        "vol_verhaeltnis": df["Volume"] / vol_schnitt,
        "tief_halb": df["Low"].rolling(max(2, fenster // 2)).min().shift(1),
    })


def strategie_ausbruch(daten, params) -> pd.DataFrame:
    """Kaufen bei Ausbruch MIT mindestens vol_faktor-fachem Volumen.
    vol_faktor=0 -> jeder Ausbruch zaehlt (Vergleich ohne Volumen-Filter).
    Raus, wenn der Schluss unter das Tief der letzten fenster/2 Tage faellt."""
    df = daten[GOLD]
    a = ausbrueche(df, params["fenster"], params.get("vol_fenster", 50))
    ein = a["ausbruch"] & (a["vol_verhaeltnis"] >= params["vol_faktor"])
    aus = df["Close"] < a["tief_halb"]
    return _gewicht(_ein_aus(ein, aus))


# ===========================================================================
# 25  Mean Reversion Detector
# ===========================================================================
def effizienz(close: pd.Series, n: int) -> pd.Series:
    """Kaufman Efficiency Ratio: 1 = Kurs lief schnurgerade (Trend), nahe 0 = Hin und Her (Seitwaerts).
    Mean Reversion klappt eher in Seitwaerts-Phasen - das ist die 'geeignete Marktphase'."""
    return (close - close.shift(n)).abs() / close.diff().abs().rolling(n).sum()


def mean_reversion(close: pd.Series, fenster: int = 20) -> pd.DataFrame:
    """z = Abstand zum Durchschnitt der letzten 'fenster' Tage in Standardabweichungen."""
    sma = close.rolling(fenster).mean()
    return pd.DataFrame({"z": (close - sma) / close.rolling(fenster).std(),
                         "effizienz": effizienz(close, fenster)})


def strategie_mean_reversion(daten, params) -> pd.DataFrame:
    """Kaufen, wenn Gold ungewoehnlich tief unter seinem Durchschnitt steht (z < -schwelle)
    UND der Markt seitwaerts laeuft (effizienz < er_max). Raus, sobald z wieder >= 0.
    er_max=1 -> Marktphasen-Filter aus (Vergleich)."""
    m = mean_reversion(daten[GOLD]["Close"], params.get("fenster", 20))
    ein = (m["z"] < -params["schwelle"]) & (m["effizienz"] < params["er_max"])
    return _gewicht(_ein_aus(ein, m["z"] >= 0))


# ===========================================================================
# 26  Volatility Compression Scanner
# ===========================================================================
def kompression(close: pd.Series, fenster: int = 20, rang_fenster: int = 250) -> pd.DataFrame:
    """Bollinger-Bandbreite = Schwankung relativ zum Kurs. 'rang' = wo die heutige Bandbreite
    im Vergleich zum letzten Jahr steht (0 = so ruhig wie nie, 1 = so wild wie nie)."""
    breite = 4 * close.rolling(fenster).std() / close.rolling(fenster).mean()
    rang = breite.rolling(rang_fenster, min_periods=rang_fenster // 2).rank(pct=True)
    return pd.DataFrame({"bandbreite": breite, "rang": rang})


def kompression_auswertung(close: pd.Series, horizont: int = 10, grenze: float = 0.2,
                           fenster: int = 20) -> pd.DataFrame:
    """FORSCHUNG (schaut absichtlich in die Zukunft, nie als Signal benutzen!):
    Sind die Bewegungen nach ruhigen Phasen wirklich groesser als sonst?"""
    k = kompression(close, fenster)
    zukunft = np.log(close.shift(-horizont) / close)
    ruhig = k["rang"] < grenze
    zeilen = []
    for name, maske in [("nach Kompression", ruhig), ("sonst", ~ruhig & k["rang"].notna())]:
        z = zukunft[maske].dropna()
        zeilen.append({"Phase": name, "Tage": len(z),
                       f"Bewegung {horizont} Tage (Betrag)": z.abs().mean(),
                       f"Rendite {horizont} Tage": z.mean(), "Anteil Plus": (z > 0).mean()})
    return pd.DataFrame(zeilen).set_index("Phase")


def strategie_kompression(daten, params) -> pd.DataFrame:
    """War Gold in den letzten 'merken' Tagen sehr ruhig (rang < grenze) und bricht jetzt
    nach oben aus dem fenster-Hoch aus -> kaufen. Raus unter dem fenster-Durchschnitt."""
    close = daten[GOLD]["Close"]
    n = params.get("fenster", 20)
    k = kompression(close, n)
    war_ruhig = (k["rang"] < params["grenze"]).astype(float).rolling(params.get("merken", 10)).max() > 0
    ein = war_ruhig & (close > daten[GOLD]["High"].rolling(n).max().shift(1))
    return _gewicht(_ein_aus(ein, close < close.rolling(n).mean()))


# ===========================================================================
# 27  VWAP Deviation Analyzer (rollend, aus Tagesdaten)
# ===========================================================================
def rollender_vwap(df: pd.DataFrame, fenster: int = 20) -> pd.DataFrame:
    """Durchschnittspreis der letzten 'fenster' Tage, gewichtet mit dem Volumen.
    Typischer Tagespreis = (Hoch + Tief + Schluss) / 3. Das ist KEIN Intraday-VWAP
    (der braucht Minutendaten), sondern 'wo wurde in den letzten Wochen im Schnitt gehandelt'.
    abstand_z = Abstand Kurs zu VWAP, geteilt durch die uebliche Tagesschwankung."""
    if (df["Volume"].fillna(0) <= 0).mean() > 0.5:
        raise ValueError("Keine brauchbaren Volumendaten fuer den VWAP.")
    preis = (df["High"] + df["Low"] + df["Close"]) / 3
    vwap = (preis * df["Volume"]).rolling(fenster).sum() / df["Volume"].rolling(fenster).sum()
    abstand = df["Close"] / vwap - 1
    schwankung = np.log(df["Close"]).diff().rolling(fenster).std() * math.sqrt(fenster)
    return pd.DataFrame({"vwap": vwap, "abstand": abstand, "abstand_z": abstand / schwankung})


def strategie_vwap(daten, params) -> pd.DataFrame:
    """Kaufen, wenn Gold deutlich unter seinem VWAP steht (abstand_z < -schwelle),
    raus, wenn der Kurs den VWAP wieder erreicht."""
    v = rollender_vwap(daten[GOLD], params.get("fenster", 20))
    return _gewicht(_ein_aus(v["abstand_z"] < -params["schwelle"], v["abstand"] >= 0))


# ===========================================================================
# 30  Cross-Asset Confirmation Engine
# ===========================================================================
def cross_asset(daten, fenster: int = 60) -> pd.DataFrame:
    """Was sagen die anderen Maerkte ueber die letzten 'fenster' Tage? +1 = spricht fuer Gold.
      dollar : Dollar gefallen             (Gold wird fuer den Rest der Welt billiger)
      zinsen : 10-J.-Rendite gefallen      (Gold bringt keine Zinsen, wird relativ attraktiver)
      angst  : VIX ueber seinem Jahres-Median (Gold als sicherer Hafen)
      aktien : Aktien gefallen             (Flucht aus Risiko)
    punkte = Summe (0 bis 4). Dazu die Korrelationen von Gold mit jedem Wert (Kontext).
    Ehrlich: Diese Zusammenhaenge sind nicht immer stabil - genau das prueft die Validierung."""
    c = {t: daten[t]["Close"] for t in ALLE_WERTE}
    t = pd.DataFrame(index=c[GOLD].index)
    t["dollar"] = (c[DOLLAR] < c[DOLLAR].shift(fenster)).astype(float)
    t["zinsen"] = (c[ZINS] < c[ZINS].shift(fenster)).astype(float)
    t["angst"] = (c[VOLA] > c[VOLA].rolling(250, min_periods=120).median()).astype(float)
    t["aktien"] = (c[AKTIEN] < c[AKTIEN].shift(fenster)).astype(float)
    t["punkte"] = t[["dollar", "zinsen", "angst", "aktien"]].sum(axis=1)
    rg = np.log(c[GOLD]).diff()
    for name, w in [("korr_dollar", DOLLAR), ("korr_aktien", AKTIEN), ("korr_vix", VOLA)]:
        t[name] = rg.rolling(fenster).corr(np.log(c[w]).diff())
    t["korr_zinsen"] = rg.rolling(fenster).corr(c[ZINS].diff())
    t.iloc[:fenster] = np.nan
    return t


def strategie_cross_asset(daten, params) -> pd.DataFrame:
    """In Gold, wenn Gold ueber seinem 'lang'-Durchschnitt steht UND mindestens
    'min_punkte' der vier anderen Maerkte das bestaetigen. min_punkte=0 -> nur Trend (Vergleich)."""
    close = daten[GOLD]["Close"]
    trend = close > close.rolling(params.get("lang", 200)).mean()
    x = cross_asset(daten, params.get("fenster", 60))
    return _gewicht((trend & (x["punkte"] >= params["min_punkte"])).astype(float))


# ===========================================================================
# Uebersicht fuer heute (was sagen die Signale am letzten Tag?)
# ===========================================================================
def lagebild(daten) -> dict:
    """Alle Kennzahlen am letzten verfuegbaren Tag - zum Anschauen, nicht zum blinden Handeln."""
    g = daten[GOLD]
    mtf = multi_timeframe(g["Close"]).iloc[-1]
    gd = gold_dollar_divergenz(g["Close"], daten[DOLLAR]["Close"]).iloc[-1]
    mr = mean_reversion(g["Close"]).iloc[-1]
    ko = kompression(g["Close"]).iloc[-1]
    x = cross_asset(daten).iloc[-1]
    lage = {
        "Datum": str(g.index[-1].date()),
        "GLD Schluss": round(float(g["Close"].iloc[-1]), 2),
        "21 Trend kurz/mittel/lang": f"{mtf['kurz']:+.0f} / {mtf['mittel']:+.0f} / {mtf['lang']:+.0f}",
        "22 Gold-Dollar z (unter -2 = Gold auffaellig schwach)": round(float(gd["z"]), 2),
        "22 Beta Gold auf Dollar": round(float(gd["beta"]), 2),
        "25 Mean-Reversion z / Effizienz": f"{mr['z']:.2f} / {mr['effizienz']:.2f}",
        "26 Kompression (Rang 0..1, unter 0,2 = sehr ruhig)": round(float(ko["rang"]), 2),
        "30 Cross-Asset-Punkte (0..4)": int(x["punkte"]),
    }
    try:
        a = ausbrueche(g).iloc[-1]
        v = rollender_vwap(g).iloc[-1]
        lage["24 Ausbruch heute / Volumen x"] = f"{bool(a['ausbruch'])} / {a['vol_verhaeltnis']:.2f}"
        lage["27 Abstand zum 20-Tage-VWAP"] = f"{v['abstand']:+.2%}"
    except ValueError as fehler:
        lage["24/27"] = str(fehler)
    return lage


# Alle testbaren Signale fuer signale_validieren.py:
#   name -> (strategie, Parameter-Gitter, Standard-Parameter, Parameter "ohne Filter" oder None)
def katalog():
    from validierung import parameter_gitter as g
    return {
        "21 Multi-Timeframe": (strategie_multi_timeframe, g(kurz=[10, 20, 50], lang=[200, 250]),
                               {"kurz": 20, "lang": 250}, {"kurz": 20, "lang": 250, "nur_lang": True}),
        "22 Gold-Dollar": (strategie_gold_dollar, g(schwelle=[1.5, 2.0, 2.5], fenster=[120, 250]),
                           {"schwelle": 2.0, "fenster": 120}, None),
        "24 Ausbruch+Volumen": (strategie_ausbruch, g(fenster=[20, 55], vol_faktor=[1.2, 1.5, 2.0]),
                                {"fenster": 20, "vol_faktor": 1.5}, {"fenster": 20, "vol_faktor": 0}),
        "25 Mean Reversion": (strategie_mean_reversion, g(schwelle=[1.5, 2.0], er_max=[0.2, 0.3, 0.4]),
                              {"schwelle": 2.0, "er_max": 0.3}, {"schwelle": 2.0, "er_max": 1.0}),
        "26 Kompression": (strategie_kompression, g(grenze=[0.1, 0.2, 0.3], fenster=[20, 40]),
                           {"grenze": 0.2, "fenster": 20}, {"grenze": 1.01, "fenster": 20}),
        "27 VWAP-Abstand": (strategie_vwap, g(schwelle=[1.0, 1.5, 2.0], fenster=[10, 20]),
                            {"schwelle": 1.5, "fenster": 20}, None),
        "30 Cross-Asset": (strategie_cross_asset, g(min_punkte=[1, 2, 3], fenster=[20, 60, 120]),
                           {"min_punkte": 2, "fenster": 60}, {"min_punkte": 0, "fenster": 60}),
    }
