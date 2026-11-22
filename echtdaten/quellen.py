"""
Kostenlose echte Datenquellen fuer Argos, je Quelle ein Abruf
==============================================================

Jede Funktion holt die ROHEN Daten einer Quelle (so, wie der Server sie schickt), legt sie mit der
Abrufzeit im Archiv ab (archiv.ablegen) und gibt eine kurze Zusammenfassung zurueck.
Die Bausteine selbst lesen ihre Daten weiter wie bisher; die "Baustein-Probe" in starten.py prueft,
ob der Baustein die echten Rohdaten auch versteht.

| Quelle        | Fuer welche Bausteine                         | Braucht                         |
|---------------|-----------------------------------------------|---------------------------------|
| Yahoo         | Grundregel, Gold, Trend-Korb, Modelle, alle   | nichts (Paket yfinance)         |
| Stooq         | Ersatz, wenn Yahoo fuer einen Wert ausfaellt  | nichts                          |
| FRED/ALFRED   | Makro 31-35, Fracht (Cass)                    | FRED_API_KEY (kostenlos)        |
| EIA           | Energie 76 (Oel- und Gaslager)                | EIA_API_KEY (kostenlos)         |
| SEC EDGAR     | Unternehmen 61-68                             | SEC_USER_AGENT (Name und Mail)  |
| GDELT         | Geopolitik 51-60, Nachrichten 41-50           | nichts                          |
| CFTC COT      | neu: Positionen grosser Spekulanten           | nichts                          |

Alle Schluessel kommen aus schluessel.env bzw. den Umgebungsvariablen. Sie stehen nie in einer Datei
dieses Ordners, nie im Bericht und nie im Verzeichnis der Abrufe (Adressen werden vorher bereinigt).
"""
from __future__ import annotations

import io
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Callable

import pandas as pd

from . import archiv

# ---------------------------------------------------------------------------
# Ergebnis eines Abrufs
# ---------------------------------------------------------------------------
@dataclass
class Abruf:
    quelle: str
    name: str
    ok: bool = False
    zeilen: int = 0
    von: str = ""
    bis: str = ""
    datei: str = ""
    hinweis: str = ""
    fehler: str = ""
    sekunden: float = 0.0
    probe: str = ""                  # was der Baustein mit den Rohdaten anfangen konnte
    extra: dict = field(default_factory=dict)


Holer = Callable[[str, dict], bytes]           # (adresse, kopfzeilen) -> Rohdaten; fuer Tests austauschbar


def _urllib_holen(adresse: str, kopf: dict, timeout: int = 90) -> bytes:
    anfrage = urllib.request.Request(adresse, headers=kopf)
    with urllib.request.urlopen(anfrage, timeout=timeout) as antwort:
        return antwort.read()


def holen(adresse: str, kopf: dict | None = None, versuche: int = 3, holer: Holer | None = None,
          geheim: tuple[str, ...] = ()) -> bytes:
    """GET mit Wiederholung. Fehlermeldungen enthalten nie einen Schluessel."""
    kopf = {"User-Agent": "argos-lernprojekt", **(kopf or {})}
    holer = holer or _urllib_holen
    letzter = None
    for i in range(versuche):
        try:
            return holer(adresse, kopf)
        except urllib.error.HTTPError as f:
            if f.code in (400, 401, 403, 404):
                raise RuntimeError(archiv.ohne_geheimes(f"abgelehnt ({f.code}): {adresse}", geheim)) from None
            letzter = f
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as f:
            letzter = f
        time.sleep(2 ** i)
    raise RuntimeError(archiv.ohne_geheimes(f"nicht erreichbar nach {versuche} Versuchen: {adresse} ({letzter})",
                                            geheim))


def _schluessel(variable: str, wo: str) -> str:
    try:
        import schluessel  # noqa: F401  liest schluessel.env, falls vorhanden
    except ImportError:
        pass
    wert = os.environ.get(variable, "").strip()
    if not wert:
        raise RuntimeError(f"{variable} fehlt. Eintragen in schluessel.env (kostenlos: {wo})")
    return wert


def _bereich(index) -> tuple[str, str]:
    index = pd.to_datetime(pd.Index(index), errors="coerce").dropna()
    if len(index) == 0:
        return "", ""
    return str(index.min().date()), str(index.max().date())


# ===========================================================================
# Kurse: Yahoo (yfinance), Ersatz Stooq
# ===========================================================================
KURSE_START = "1990-01-01"


def kurse_yahoo(ticker: str, start: str = KURSE_START, laden: Callable | None = None) -> pd.DataFrame:
    """Tageskurse UNBEREINIGT plus 'Adj Close', Dividenden und Splits. So bleibt sichtbar, was Yahoo
    spaeter umrechnet. Bereinigte Kurse rechnet backtest_echt.py daraus selbst."""
    if laden is None:
        import yfinance as yf
        laden = lambda t, s: yf.download(t, start=s, auto_adjust=False, actions=True, progress=False)  # noqa: E731
    roh = laden(ticker, start)
    if roh is None or roh.empty:
        raise RuntimeError(f"Yahoo lieferte keine Kurse fuer {ticker}")
    if isinstance(roh.columns, pd.MultiIndex):
        roh.columns = roh.columns.get_level_values(0)
    roh.index = pd.to_datetime(roh.index).tz_localize(None) if getattr(roh.index, "tz", None) else pd.to_datetime(roh.index)
    roh.index.name = "Date"
    spalten = [s for s in ["Open", "High", "Low", "Close", "Adj Close", "Volume", "Dividends", "Stock Splits"]
               if s in roh.columns]
    return roh[spalten].dropna(how="all")


def kurse_stooq(ticker: str, holer: Holer | None = None) -> pd.DataFrame:
    """Ersatzquelle. Achtung: Stooq-Kurse sind NICHT um Dividenden bereinigt."""
    symbol = ticker.lower() + ("" if "." in ticker or ticker.startswith("^") else ".us")
    adresse = f"https://stooq.com/q/d/l/?s={urllib.parse.quote(symbol)}&i=d"
    text = holen(adresse, holer=holer).decode("utf-8", "replace")
    if not text.startswith("Date"):
        raise RuntimeError(f"Stooq lieferte keine Tabelle fuer {ticker}: {text[:80]!r}")
    t = pd.read_csv(io.StringIO(text), parse_dates=["Date"], index_col="Date")
    if t.empty:
        raise RuntimeError(f"Stooq lieferte keine Kurse fuer {ticker}")
    return t


def abruf_kurse(ticker: str, ordner=None, laden: Callable | None = None, holer: Holer | None = None,
                stooq: bool = True) -> Abruf:
    a = Abruf("kurse", ticker)
    try:
        tab, herkunft = kurse_yahoo(ticker, laden=laden), "yahoo"
    except Exception as fehler:                        # noqa: BLE001  jede Stoerung -> Ersatz versuchen
        if not stooq:
            raise
        try:
            tab, herkunft = kurse_stooq(ticker, holer=holer), "stooq"
            a.hinweis = f"Yahoo gescheitert ({str(fehler)[:60]}), Ersatz Stooq: nicht dividendenbereinigt"
        except Exception as fehler2:                   # noqa: BLE001
            raise RuntimeError(f"Yahoo: {str(fehler)[:100]} | Stooq: {str(fehler2)[:100]}") from None
    inhalt = tab.to_csv(lineterminator="\n").encode("utf-8")
    datei = archiv.ablegen("kurse", ticker, inhalt, "csv", adresse=herkunft, hinweis=a.hinweis,
                           abdruck=archiv.abdruck_tabelle(tab), ordner=ordner)
    a.ok, a.zeilen, a.datei = True, len(tab), str(datei)
    a.von, a.bis = _bereich(tab.index)
    a.extra["herkunft"] = herkunft
    a.probe = f"{len(tab)} Handelstage, Spalten {', '.join(tab.columns)}"
    return a


def kurse_aus_archiv(ticker: str, zeitpunkt=None, ordner=None) -> tuple[pd.DataFrame, dict]:
    """Kurse aus dem Archiv (Stand zu 'zeitpunkt', sonst der neueste). Rueckgabe: (Tabelle, Verzeichnis-Eintrag)."""
    e = archiv.stand_bis("kurse", ticker, zeitpunkt, ordner)
    if e is None:
        raise FileNotFoundError(f"Keine Kurse fuer {ticker} im Archiv. Erst: python -m echtdaten.starten --nur kurse")
    tab = pd.read_csv(io.BytesIO(archiv.lesen(e, ordner)), parse_dates=["Date"], index_col="Date")
    return tab, e


# ===========================================================================
# FRED / ALFRED: alle Datenstaende (Vintages), also auch, was an jedem Tag bekannt war
# ===========================================================================
def abruf_fred(serie: str, ordner=None, beobachtungen: Callable | None = None) -> Abruf:
    """Holt die Reihe mit ALLEN Datenstaenden (realtime_start/realtime_end) von ALFRED.
    Nutzt den Abrufer aus makro_daten.py, damit Makro und Archiv dieselben Zeilen sehen."""
    a = Abruf("fred", serie)
    if beobachtungen is None:
        import makro_daten as md
        _schluessel("FRED_API_KEY", "https://fred.stlouisfed.org/docs/api/api_key.html")

        def beobachtungen(s):
            try:
                return md._alle_beobachtungen(s, md.ALLES_AB, md.ALLES_BIS)
            except RuntimeError as fehler:               # zu viele Datenstaende: in Bloecken holen
                if "vintage" not in str(fehler).lower():
                    raise
                zeilen, heute = [], pd.Timestamp.today().year
                for jahr in range(1950, heute + 1, 5):
                    bis = md.ALLES_BIS if jahr + 4 >= heute else f"{jahr + 4}-12-31"
                    zeilen += md._alle_beobachtungen(s, f"{jahr}-01-01", bis)
                return zeilen
    zeilen = beobachtungen(serie)
    if not zeilen:
        raise RuntimeError(f"FRED lieferte keine Werte fuer {serie}")
    inhalt = json.dumps(zeilen, ensure_ascii=False).encode("utf-8")
    datei = archiv.ablegen("fred", serie, inhalt, "json", adresse=f"alfred:series/observations?series_id={serie}",
                           hinweis="alle Datenstaende (ALFRED)", ordner=ordner)
    staende = {z.get("realtime_start") for z in zeilen}
    a.ok, a.zeilen, a.datei = True, len(zeilen), str(datei)
    a.von, a.bis = _bereich([z.get("date") for z in zeilen])
    try:
        import makro_daten as md
        reihe = md.VintageReihe.aus_fred(zeilen, serie)
        a.probe = f"makro_daten liest {len(reihe.tabelle)} Zeilen, {len(staende)} Datenstaende"
    except Exception as fehler:                        # noqa: BLE001
        a.probe = f"makro_daten kann die Zeilen NICHT lesen: {str(fehler)[:100]}"
    return a


# ===========================================================================
# EIA: woechentliche Oel- und Gaslager
# ===========================================================================
EIA_URL = "https://api.eia.gov/v2/seriesid/"


def abruf_eia(serien_id: str, ordner=None, holer: Holer | None = None) -> Abruf:
    """EIA kennt keine alten Datenstaende. Der Abrufzeitpunkt im Archiv ist deshalb der einzige Beleg,
    was an einem Tag bekannt war. Fuer die Vergangenheit rechnet alternativ/energie.py die Termine
    der Wochenberichte (Mittwoch 10:30 New York) nach."""
    a = Abruf("eia", serien_id)
    schluessel = _schluessel("EIA_API_KEY", "https://www.eia.gov/opendata/register.php")
    seiten, offset = [], 0
    while True:
        adresse = EIA_URL + serien_id + "?" + urllib.parse.urlencode(
            {"api_key": schluessel, "offset": offset, "length": 5000})
        antwort = json.loads(holen(adresse, holer=holer, geheim=(schluessel,)).decode("utf-8"))
        seiten.append(antwort)
        n = len(antwort.get("response", {}).get("data", []))
        if n < 5000:
            break
        offset += 5000
    inhalt = json.dumps(seiten, ensure_ascii=False).encode("utf-8")
    datei = archiv.ablegen("eia", serien_id, inhalt, "json", adresse=EIA_URL + serien_id, ordner=ordner)
    try:
        from alternativ import energie
        s = pd.concat([energie.eia_antwort_lesen(p) for p in seiten]).sort_index()
        s = s[~s.index.duplicated(keep="last")]
        a.probe = f"alternativ/energie liest {len(s)} Wochenwerte"
    except Exception as fehler:                        # noqa: BLE001
        s = pd.Series(dtype=float)
        a.probe = f"alternativ/energie kann die Antwort NICHT lesen: {str(fehler)[:100]}"
    if s.empty:
        raise RuntimeError(f"EIA lieferte keine Werte fuer {serien_id}")
    a.ok, a.zeilen, a.datei = True, len(s), str(datei)
    a.von, a.bis = _bereich(s.index)
    return a


# ===========================================================================
# SEC EDGAR: Meldungen und Abschlusszahlen (mit Meldedatum je Zahl -> Point-in-time)
# ===========================================================================
def abruf_sec(ticker: str, ordner=None, client=None) -> list[Abruf]:
    """Zwei Schnappschuesse je Firma: submissions (alle Meldungen mit Zeitpunkt) und companyfacts
    (jede Zahl mit dem Tag, an dem sie gemeldet wurde). Der User-Agent wird nirgends gespeichert."""
    from unternehmen import edgar
    from unternehmen import fundamentaldaten as fd
    from unternehmen import meldungen as ml
    client = client or edgar.SecClient(cache_ordner=None)
    cik = client.cik_von(ticker)
    sub = client.submissions(cik)
    facts = client.companyfacts(cik)
    ergebnis = []
    for teil, daten in (("submissions", sub), ("companyfacts", facts)):
        a = Abruf("sec", f"{ticker}_{teil}")
        inhalt = json.dumps(daten, ensure_ascii=False).encode("utf-8")
        a.datei = str(archiv.ablegen("sec", f"{ticker}_{teil}", inhalt, "json",
                                     adresse=f"data.sec.gov/{teil}/CIK{int(cik):010d}", ordner=ordner))
        a.ok = True
        ergebnis.append(a)
    liste = ml.meldungsliste(sub)
    ergebnis[0].zeilen = len(liste)
    ergebnis[0].von, ergebnis[0].bis = _bereich(liste["verfuegbar_ab"]) if "verfuegbar_ab" in liste else ("", "")
    ergebnis[0].probe = f"unternehmen/meldungen liest {len(liste)} Meldungen"
    try:
        fakten = fd.fakten_tabelle(facts, ml.zeitpunkte_je_accession(liste))
        tabelle = fd.quartalstabelle(fakten, fassung="erst")
        ergebnis[1].zeilen = len(fakten)
        ergebnis[1].von, ergebnis[1].bis = _bereich(tabelle.index) if len(tabelle) else ("", "")
        ergebnis[1].probe = f"unternehmen/fundamentaldaten: {len(fakten)} Zahlen, {len(tabelle)} Quartale (Erstmeldung)"
    except Exception as fehler:                        # noqa: BLE001
        ergebnis[1].probe = f"unternehmen/fundamentaldaten kann die Zahlen NICHT lesen: {str(fehler)[:100]}"
    return ergebnis


# ===========================================================================
# GDELT: Zahl der Artikel je Tag zu einem Thema (weltweit, seit 2017)
# ===========================================================================
GDELT_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
GDELT_PAUSE = 6.0                # GDELT will hoechstens eine Anfrage alle 5 Sekunden


def abruf_gdelt(name: str, suche: str, ordner=None, holer: Holer | None = None,
                ab: str = "20170101000000") -> Abruf:
    """Zeitreihe 'Artikel je Tag' (timelinevolraw) zu einer Suche. GDELT zaehlt manchmal nachtraeglich
    Artikel dazu: Erst der Schnappschuss legt fest, was an einem Tag sichtbar war."""
    a = Abruf("gdelt", name)
    adresse = GDELT_URL + "?" + urllib.parse.urlencode({
        "query": suche, "mode": "timelinevolraw", "format": "json", "startdatetime": ab,
        "enddatetime": archiv.jetzt_utc().strftime("%Y%m%d%H%M%S")})
    inhalt = holen(adresse, holer=holer)
    try:
        daten = json.loads(inhalt.decode("utf-8"))
    except ValueError:
        raise RuntimeError(f"GDELT antwortete ohne Tabelle: {inhalt[:100]!r}") from None
    reihen = daten.get("timeline", [])
    punkte = reihen[0].get("data", []) if reihen else []
    if not punkte:
        raise RuntimeError(f"GDELT lieferte keine Zeitreihe fuer {suche!r}")
    datei = archiv.ablegen("gdelt", name, inhalt, "json", adresse=adresse, hinweis=suche, ordner=ordner)
    tage = pd.to_datetime([p.get("date", "")[:8] for p in punkte], format="%Y%m%d", errors="coerce")
    a.ok, a.zeilen, a.datei = True, len(punkte), str(datei)
    a.von, a.bis = _bereich(tage)
    a.probe = f"{len(punkte)} Tage mit Artikelzahl; fuer geopolitik/ als Zusatzquelle, noch nicht eingebunden"
    return a


# ===========================================================================
# CFTC Commitments of Traders: Positionen grosser Spekulanten je Woche
# ===========================================================================
CFTC_URL = "https://publicreporting.cftc.gov/resource/6dca-aqww.json"   # Legacy, nur Futures


def abruf_cftc(name: str, markt_code: str, ordner=None, holer: Holer | None = None) -> Abruf:
    """Stand je Dienstag, veroeffentlicht am Freitag um 15:30 New York. Nutzbar fuer eine Tagesregel
    also fruehestens zum Schlusskurs am Freitag, sicherer am naechsten Handelstag."""
    a = Abruf("cftc", name)
    adresse = CFTC_URL + "?" + urllib.parse.urlencode({
        "$where": f"cftc_contract_market_code='{markt_code}'",
        "$order": "report_date_as_yyyy_mm_dd", "$limit": 50000})
    inhalt = holen(adresse, holer=holer)
    zeilen = json.loads(inhalt.decode("utf-8"))
    if not isinstance(zeilen, list) or not zeilen:
        raise RuntimeError(f"CFTC lieferte keine Zeilen fuer Markt {markt_code}")
    datei = archiv.ablegen("cftc", name, inhalt, "json", adresse=adresse, hinweis=markt_code, ordner=ordner)
    a.ok, a.zeilen, a.datei = True, len(zeilen), str(datei)
    a.von, a.bis = _bereich([z.get("report_date_as_yyyy_mm_dd", "")[:10] for z in zeilen])
    a.probe = f"{len(zeilen)} Wochenberichte; noch kein Baustein liest COT"
    return a


# ===========================================================================
# Was standardmaessig geholt wird
# ===========================================================================
def katalog() -> dict[str, list]:
    """Alle Werte, die die Bausteine brauchen, aus deren eigenen Listen zusammengesucht (faellt ein
    Import aus, gilt eine feste Liste)."""
    kurse = {"SPY", "GLD", "XLE", "XOP", "JETS"}           # XLE/XOP/JETS: fuer die Oel-Studie (Etappe 3)
    try:
        import trendkorb
        kurse |= set(trendkorb.MAERKTE)
    except Exception:                                  # noqa: BLE001
        kurse |= {"IWM", "EFA", "EEM", "VNQ", "IEF", "TLT", "LQD", "DBC"}
    try:
        import signale
        kurse |= set(signale.ALLE_WERTE)
    except Exception:                                  # noqa: BLE001
        pass
    kurse |= {"USO", "UNG", "BDRY", "CORN"}                 # alternativ/starten.py ZIELE
    fred = ["PAYEMS", "CPIAUCSL", "CPIENGSL", "CPIUFDSL", "CUSR0000SACL1E", "CUSR0000SASLE", "GASREGW",
            "FRGSHPUSM649NCIS", "FRGEXPUSM649NCIS"]
    try:
        import makro_strategie as mst
        fred = list(dict.fromkeys(list(mst.FRED_ID.values()) + fred))
    except Exception:                                  # noqa: BLE001
        pass
    eia = ["PET.WCESTUS1.W", "PET.WGTSTUS1.W", "PET.WDISTUS1.W", "PET.WRPUPUS2.W", "PET.WPULEUS3.W",
           "NG.NW2_EPG0_SWO_R48_BCF.W"]
    return {
        "kurse": sorted(kurse),
        "fred": fred,
        "eia": eia,
        "sec": ["AAPL", "MSFT", "XOM", "DAL"],         # XOM Oelproduzent, DAL Airline (Oel-Studie)
        "gdelt": [
            ("sanktionen", "sanctions (oil OR energy OR bank)"),
            ("zoelle", "tariffs (trade war OR import duties)"),
            ("meerengen", '("strait of hormuz" OR "red sea" OR "suez canal") shipping'),
            ("opec", "OPEC (production cut OR output)"),
            ("konflikt", "(military strike OR invasion OR missile attack)"),
        ],
        "cftc": [
            ("gold", "088691"), ("rohoel_wti", "067651"), ("sp500_emini", "13874A"),
            ("us_10j_anleihe", "043602"), ("euro", "099741"),
        ],
    }
