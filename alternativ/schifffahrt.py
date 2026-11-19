"""
73 / 74 (und 58)  Schiffsverkehr an Meerengen - IMF PortWatch
=============================================================

Rohe AIS-Schiffspositionen (Idee 73) sind fuer Privatleute kaum zu bekommen:
  - Historische weltweite AIS-Daten kosten bei Anbietern (Spire, MarineTraffic, Kpler) viel Geld.
  - Kostenlose Echtzeit-Stroeme (z. B. aisstream.io) decken nur Kuesten ab und haben KEINE
    Vergangenheit: man muesste monatelang selbst sammeln, bevor man irgendetwas testen kann.
  - US-Kuestendaten (MarineCadastre) gibt es kostenlos, aber mit ca. einem Jahr Verzug.

Was es kostenlos und sauber gibt: IMF PortWatch (Internationaler Waehrungsfonds + Universitaet
Oxford). Sie werten AIS-Daten selbst aus und veroeffentlichen TAEGLICHE Durchfahrten durch
die wichtigsten Meerengen (Suezkanal, Bab el-Mandeb, Strasse von Hormus, Panamakanal,
Malakka ...) seit 2019, aufgeteilt nach Schiffstyp (Tanker, Container, Massengut).
  Webseite: https://portwatch.imf.org     Abruf ueber deren ArcGIS-Schnittstelle, ohne Schluessel.

Ehrliche Grenzen:
  - PortWatch aktualisiert woechentlich. Im Backtest gilt ein Tag deshalb erst VERZUG_TAGE
    spaeter als bekannt. Schnelle Ereignisse (Ever Given im Suezkanal 2021, 6 Tage) sind damit
    vorbei, bevor die Zahl kommt. Nachrichten sind hier schneller als Daten.
  - Seit 2019 gab es nur eine Handvoll grosser Stoerungen (Rotes Meer ab Dezember 2023,
    Panama-Duerre 2023). Mit so wenigen Faellen ist KEINE Strategie statistisch pruefbar.
    Darum bauen wir hier einen Monitor (Lagebild) und eine Ereignisstudie - keine Handelsstrategie.
  - 74 Hafenstau / Liegezeiten: PortWatch hat auch Hafen-Anlaeufe je Hafen, aber keine Liegezeiten.
    Liegezeiten gibt es nur bei kostenpflichtigen Anbietern.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import basis as b

URL = ("https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
       "Daily_Chokepoints_Data/FeatureServer/0/query")
VERZUG_TAGE = 9
FELDER = ["date", "portname", "n_total", "n_tanker", "n_container", "n_dry_bulk", "capacity"]


def antwort_lesen(antwort: dict) -> pd.DataFrame:
    """ArcGIS-JSON -> Tabelle. 'date' kommt als Millisekunden seit 1970."""
    zeilen = [f["attributes"] for f in antwort.get("features", [])]
    if not zeilen:
        return pd.DataFrame(columns=FELDER)
    t = pd.DataFrame(zeilen)
    t["date"] = pd.to_datetime(t["date"], unit="ms").dt.normalize()
    return t[[c for c in FELDER if c in t.columns]]


def lade_engpaesse(neu_laden: bool = False) -> pd.DataFrame:
    """Alle Meerengen, alle Tage. Seitenweise, weil der Server je Abruf nur einen Teil liefert."""
    if not neu_laden and (c := b.aus_cache("portwatch_engpaesse")) is not None:
        return c.rename_axis("date").reset_index()
    teile, offset = [], 0
    while True:
        antwort = b.http_json(URL, {"where": "1=1", "outFields": ",".join(FELDER), "f": "json",
                                    "orderByFields": "date", "resultOffset": offset,
                                    "resultRecordCount": 2000})
        if "error" in antwort:
            raise SystemExit(f"PortWatch meldet einen Fehler: {antwort['error']}")
        t = antwort_lesen(antwort)
        teile.append(t)
        offset += len(t)
        if not antwort.get("exceededTransferLimit") or len(t) == 0:
            break
    alles = pd.concat(teile, ignore_index=True)
    b.in_cache("portwatch_engpaesse", alles.set_index("date"))
    return alles


def durchfahrten(roh: pd.DataFrame, spalte: str = "n_total") -> pd.DataFrame:
    """Tabelle Tag x Meerenge."""
    return roh.pivot_table(index="date", columns="portname", values=spalte, aggfunc="sum").sort_index()


def rueckgang(reihe: pd.Series, glaetten: int = 7) -> pd.Series:
    """7-Tage-Schnitt gegen den Median des Jahres davor (ohne die letzten 30 Tage), in %.
    -50 heisst: halb so viele Schiffe wie ueblich."""
    s = reihe.asfreq("D")
    jetzt = s.rolling(glaetten, min_periods=glaetten - 1).mean()
    normal = s.shift(30).rolling(335, min_periods=200).median()
    return (jetzt / normal - 1) * 100


def stoerungen(roh: pd.DataFrame, schwelle: float = -30.0, pause_tage: int = 60,
               verzug: int = VERZUG_TAGE) -> pd.DataFrame:
    """Beginn jeder Stoerung: erster Tag, an dem der Rueckgang unter 'schwelle' faellt
    (danach mindestens 'pause_tage' Ruhe, damit eine Krise nicht zehnmal zaehlt).
    bekannt_ab = Tag + Verzug der Datenquelle -> so nutzbar fuer basis.ereignis_studie."""
    zeilen = []
    for name, reihe in durchfahrten(roh).items():
        r = rueckgang(reihe)
        unter = r < schwelle
        letzter = None
        for tag in r.index[unter & ~unter.shift(1, fill_value=False)]:
            if letzter is not None and (tag - letzter).days < pause_tage:
                continue
            zeilen.append({"datum": tag, "bekannt_ab": tag + pd.Timedelta(days=verzug), "meerenge": name,
                           "rueckgang_prozent": round(float(r.loc[tag]), 1)})
            letzter = tag
    return pd.DataFrame(zeilen, columns=["datum", "bekannt_ab", "meerenge", "rueckgang_prozent"])


def lagebild(roh: pd.DataFrame) -> dict[str, str]:
    out = {}
    tab = durchfahrten(roh)
    for name in tab.columns:
        r = rueckgang(tab[name]).dropna()
        if len(r) and tab[name].iloc[-60:].sum() > 0:
            out[f"{name} (bis {r.index[-1].date()})"] = f"{r.iloc[-1]:+.0f} % gegen Vorjahr, " \
                                                       f"{tab[name].iloc[-7:].mean():.0f} Schiffe/Tag"
    return out


def demo_roh(start: str = "2019-01-01", ende: str = "2026-11-01", seed: int = 2) -> pd.DataFrame:
    """Zwei kuenstliche Meerengen, eine mit einer grossen Stoerung (wie Rotes Meer 2023/24)."""
    rng = np.random.default_rng(seed)
    tage = pd.date_range(start, ende, freq="D")
    zeilen = []
    for name, niveau in [("Demo-Kanal", 60), ("Demo-Strasse", 110)]:
        n = rng.poisson(niveau, len(tage)).astype(float)
        if name == "Demo-Kanal":
            krise = (tage >= "2023-12-15") & (tage <= "2025-03-01")
            n[krise] *= 0.45
        zeilen.append(pd.DataFrame({"date": tage, "portname": name, "n_total": n,
                                    "n_tanker": n * 0.3, "n_container": n * 0.25,
                                    "n_dry_bulk": n * 0.3, "capacity": n * 50_000}))
    return pd.concat(zeilen, ignore_index=True)
