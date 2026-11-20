"""
17  Paper Trading Laboratory - ueber dein MetaTrader-5-DEMOkonto
==============================================================

Gehandelt wird nur, was die Regel-Zentrale (regeln.py) FREIGEGEBEN hat: Eine Regel muss vorher
in  python regeln_pruefen.py  alle fuenf Pruefungen bestehen. Nicht freigegebene Regeln rechnen
trotzdem jeden Tag mit und werden in regeln_stimmen.csv mitgeschrieben (Schattenbetrieb).
Gibt es fuer ein Symbol keine freigegebene Regel, wird dort nichts Neues gekauft und eine eigene
offene Position geschlossen. Jede Order laeuft durch risiko.py.

Voraussetzungen (einmalig):
  0. python regeln_pruefen.py   (schreibt regeln_freigabe.json; danach etwa einmal im Monat wiederholen)
  1. MetaTrader 5 ist geoeffnet und mit dem DEMOkonto eingeloggt.
  2. In MT5: Extras -> Optionen -> Expert Advisors -> "Algorithmischen Handel erlauben" anhaken
     und oben in der Leiste den Knopf "Algo Trading" einschalten (gruen).
  3. pip install MetaTrader5      (nur Windows)

Start (in PowerShell, venv aktiv):
  python paper_trading_mt5.py --symbole 500     Symbole suchen, die "500" enthalten
  python paper_trading_mt5.py                   TROCKENLAUF: zeigt nur, was passieren wuerde
  python paper_trading_mt5.py --handeln         sendet die Orders wirklich (nur ans Demokonto)

Einmal pro Tag laufen lassen, am besten abends nach Handelsschluss (z. B. 22:30 Uhr).
Das Programm verweigert die Arbeit, wenn das eingeloggte Konto KEIN Demokonto ist.

Sicherheit: Liegt eine Datei NOTAUS.txt im Ordner, sendet das Programm NICHTS mehr an den Broker: kein Kauf,
kein Verkauf, kein Stop (Baustein 10). Offene Positionen behalten ihren Stop beim Broker.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from risiko import (FASSUNGEN, Order, Position, RisikoEinstellungen, RisikoManager, atr, handelstag_danach,
                    lade_termine)
import regeln as rg
import validierung as v
from vorhersagen import VorhersageGedaechtnis

# ---- Einstellungen ----------------------------------------------------------
# Symbolname bei DEINEM Broker -> Markt (fuer das Exposure-Budget).
# Die Namen unterscheiden sich je Broker! Mit --symbole SUCHTEXT findest du sie.
SYMBOLE = {
    "US500": "Aktien USA",       # S&P 500 (oft auch "SPX500", "US500.cash", "USA500")
    "XAUUSD": "Rohstoffe",       # Gold
}
SMA_TAGE = 200                   # nur noch fuer die Mindest-Datenmenge und den Verfalls-Check
STRATEGIE = "REGELN"             # Name fuer die Risiko-Schicht (Exposure-Budget je Strategie)
STIMMEN_DATEI = "regeln_stimmen.csv"
MAGIC = 200200                   # Kennzahl: so erkennt das Programm SEINE Positionen
MAX_ABWEICHUNG_PUNKTE = 50       # akzeptierte Kursabweichung bei Ausfuehrung (in Punkten)
VORHERSAGE_TAGE = 20             # 18: jeder Einstieg wird als Vorhersage "in 20 Handelstagen hoeher" gespeichert
MAX_KERZEN_ALTER_TAGE = rg.MAX_DATEN_ALTER_TAGE      # aeltere Tageskerzen von MT5: Das Symbol wird uebersprungen
# Fassung der Risiko-Schicht: "standard" oder "notbremse".
#   "standard"   Der Stop wird jeden Abend nachgezogen, und nach einem Stop wird erst wieder gekauft, wenn die
#                Regeln einmal "raus" gesagt haben.
#   "notbremse"  Der Stop bleibt, wo er beim Kauf lag, und nach einem Stop wird 14 Handelstage pausiert
#                (HYPOTHESEN.md, Eintrag "Risiko-Schicht: Notbremse"; ANLEITUNG_RISIKO.md).
# Eingestellt ist seit dem 20.11.2026 die Notbremse: Die Messung in  python risiko_diagnose.py  (Abschnitt 8)
# hat sie nicht widerlegt, und Awa hat sich danach fuer das Demokonto so entschieden.
# Zurueck: "standard" schreiben, mehr nicht. Eine Aenderung an dieser Zeile braucht Awas ausdrueckliches Ja.
# Mit der Datei NOTAUS.txt hat die Notbremse nichts zu tun.
RISIKO_FASSUNG = "notbremse"
ORDNER = Path(__file__).parent

mt5 = None                       # wird in verbinden() geladen (Tests setzen hier ein Fake ein)


# ---- Verbindung ---------------------------------------------------------------
def verbinden():
    global mt5
    if mt5 is None:
        try:
            import MetaTrader5 as _mt5
        except ImportError:
            raise SystemExit("Paket fehlt. Installieren mit:  pip install MetaTrader5   (nur Windows)")
        mt5 = _mt5
    if not mt5.initialize():
        raise SystemExit(f"Keine Verbindung zu MetaTrader 5: {mt5.last_error()}. "
                         f"Ist MT5 geoeffnet und eingeloggt?")
    konto = mt5.account_info()
    if konto is None:
        raise SystemExit("Kein Konto eingeloggt.")
    if konto.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
        mt5.shutdown()
        raise SystemExit("ABBRUCH: Das eingeloggte Konto ist KEIN Demokonto. "
                         "Dieses Programm handelt nur mit Spielgeld.")
    return konto


def symbole_suchen(suchtext: str):
    verbinden()
    treffer = mt5.symbols_get(group=f"*{suchtext}*") or []
    if not treffer:
        print(f"Kein Symbol mit '{suchtext}' gefunden.")
    for s in treffer:
        print(f"  {s.name:<20} {s.description}")
    mt5.shutdown()


# ---- Daten --------------------------------------------------------------------
def tageskerzen(symbol: str, anzahl: int = 600) -> pd.DataFrame | None:
    """Abgeschlossene Tageskerzen (die heutige, noch laufende Kerze wird weggelassen)."""
    mt5.symbol_select(symbol, True)
    roh = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_D1, 1, anzahl)
    if roh is None or len(roh) == 0:
        return None
    df = pd.DataFrame(roh)
    df.index = pd.to_datetime(df["time"], unit="s")
    df = df.rename(columns={"open": "Open", "high": "High", "low": "Low", "close": "Close"})
    return df[["Open", "High", "Low", "Close", "spread"]]


def geld_pro_kurspunkt(info) -> float:
    """Wie viel Konto-Waehrung bringt 1,0 Kursbewegung bei 1 Lot? (rechnet auch Waehrungen um)"""
    return info.trade_tick_value / info.trade_tick_size


def lots_runden(lots: float, info) -> float:
    """Auf die erlaubte Schrittweite ABrunden. Unter dem Minimum -> 0 (nicht handeln)."""
    schritte = math.floor(lots / info.volume_step + 1e-9)
    lots = round(schritte * info.volume_step, 8)
    if lots < info.volume_min:
        return 0.0
    return min(lots, info.volume_max)


def fuellart(info):
    """Welche Ausfuehrungsart erlaubt der Broker fuer dieses Symbol?"""
    if info.filling_mode & 1:
        return mt5.ORDER_FILLING_FOK
    if info.filling_mode & 2:
        return mt5.ORDER_FILLING_IOC
    return mt5.ORDER_FILLING_RETURN


# ---- Zustand zwischen den Tagen ------------------------------------------------
ZUSTAND = ORDNER / "paper_zustand.json"


def zustand_laden(risiko: RisikoManager) -> dict:
    if not ZUSTAND.exists():
        return {"ausgestoppt": [], "offen": []}
    try:
        z = json.loads(ZUSTAND.read_text(encoding="utf-8"))
        if not isinstance(z, dict):
            raise ValueError("nicht die erwartete Form")
    except (OSError, ValueError) as fehler:          # leere oder beschaedigte Datei
        raise SystemExit(
            f"Abbruch, es wurde nichts gesendet: {ZUSTAND.name} laesst sich nicht lesen ({type(fehler).__name__}).\n"
            "In der Datei stehen der Hoechststand des Kontos, die Sperren der Risiko-Schicht und die Pausen nach\n"
            "einem Stop. Ausweg: die Datei umbenennen (nicht loeschen) und den Lauf neu starten. Dann beginnt\n"
            "dieses Gedaechtnis neu, Sperren und Pausen sind vergessen. Offene Positionen erkennt das Programm\n"
            "beim Broker wieder.") from fehler
    risiko.hoechststand = z.get("hoechststand")
    risiko.letzter_kontostand = z.get("letzter_kontostand")
    risiko.letztes_datum = dt.date.fromisoformat(z["letztes_datum"]) if z.get("letztes_datum") else None
    risiko.tagesstart = z.get("tagesstart")
    risiko.dd_gesperrt = z.get("dd_gesperrt", False)
    if z.get("tagesverlust_sperre_bis"):
        risiko.tagesverlust_sperre_bis = dt.date.fromisoformat(z["tagesverlust_sperre_bis"])
    return z


def gestoppt_am_lesen(z: dict, ausgestoppt: set[str], heute: dt.date) -> dict[str, dt.date]:
    """An welchem Abend hat der Lauf den Stop je Symbol bemerkt? Fehlt das Datum (alter Zustand aus der
    Zeit vor dieser Angabe) oder ist es unlesbar, zaehlt der heutige Abend: lieber zu lange pausieren."""
    tage = {}
    for s_ in ausgestoppt:
        try:
            tage[s_] = dt.date.fromisoformat(str(z.get("gestoppt_am", {}).get(s_)))
        except (AttributeError, ValueError):
            tage[s_] = heute
    return tage


def zustand_speichern(risiko: RisikoManager, offen: list[str], ausgestoppt: list[str],
                      gestoppt_am: dict[str, dt.date] | None = None):
    """In einem Schritt schreiben (erst Nachbardatei, dann umbenennen): nie eine halbe Datei."""
    v.schreibe_sicher(ZUSTAND, json.dumps({
        "hoechststand": risiko.hoechststand,
        "letzter_kontostand": risiko.letzter_kontostand,
        "letztes_datum": str(risiko.letztes_datum) if risiko.letztes_datum else None,
        "tagesstart": risiko.tagesstart,
        "dd_gesperrt": risiko.dd_gesperrt,
        "tagesverlust_sperre_bis": str(risiko.tagesverlust_sperre_bis) if risiko.tagesverlust_sperre_bis else None,
        "offen": sorted(offen), "ausgestoppt": sorted(ausgestoppt),
        "gestoppt_am": {s_: str(tag) for s_, tag in sorted((gestoppt_am or {}).items()) if s_ in ausgestoppt},
    }, indent=2))


PROTOKOLL_SPALTEN = ["zeit", "symbol", "aktion", "lots", "kurs", "stop", "info"]
KONTO_DATEI = "paper_konto.csv"
KONTO_SPALTEN = ["datum", "equity"]


def protokoll(zeilen: list[dict]):
    """Die Aktionen des Abends an paper_protokoll.csv haengen (eine Zeile je Aktion)."""
    fremd = sorted({k for z in zeilen for k in z} - set(PROTOKOLL_SPALTEN))
    if fremd:
        raise ValueError(f"Unbekannte Spalte(n) fuer paper_protokoll.csv: {', '.join(fremd)}")
    rg.protokoll_anhaengen(ORDNER / "paper_protokoll.csv",
                           [[" ".join(str(z.get(s_, "")).split()) if s_ == "info" else z.get(s_, "")
                             for s_ in PROTOKOLL_SPALTEN] for z in zeilen], PROTOKOLL_SPALTEN)


def konto_lesen(datei: Path | None = None) -> pd.Series:
    """paper_konto.csv als Reihe: Tag -> Kontostand, nach Tagen geordnet. Steht ein Tag mehrfach da,
    zaehlt die letzte Zeile.

    Gelesen werden nur die festen Schreibweisen JJJJ-MM-TT und TT.MM.JJJJ (so schreibt ein deutsches
    Excel beim Speichern). Geraten wird nie: pandas wuerde '01.09.2026' sonst still als 9. Januar lesen.
    Zeilen, die sich nicht lesen lassen, fallen weg; wie viele, steht in  .attrs["unlesbar"]."""
    datei = Path(datei) if datei is not None else ORDNER / KONTO_DATEI
    leer = pd.Series([], index=pd.DatetimeIndex([], name="datum"), name="equity", dtype=float)
    leer.attrs["unlesbar"] = 0
    if not datei.exists():
        return leer
    kopf, zeilen, kaputt = rg.protokoll_zeilen(datei)
    if not kopf:
        return leer
    fehlt = [s_ for s_ in KONTO_SPALTEN if s_ not in kopf]
    if fehlt:
        raise ValueError(f"{datei.name} hat nicht mehr die erwartete Kopfzeile (es fehlt: {', '.join(fehlt)}). "
                         "Wurde die Datei in einem anderen Programm veraendert und gespeichert (z. B. Excel)?")
    roh = pd.DataFrame(zeilen, columns=kopf, dtype=object)
    tag, _ = rg.protokoll_zeit(roh["datum"], rg.DATUM_FORMATE + rg.ZEIT_FORMATE)
    stand = rg.protokoll_zahl(roh["equity"])
    gut = tag.notna() & stand.notna()
    reihe = pd.Series(stand[gut].to_numpy(dtype=float), index=pd.DatetimeIndex(tag[gut].dt.normalize(), name="datum"),
                      name="equity")
    reihe = reihe[~reihe.index.duplicated(keep="last")].sort_index()
    reihe.attrs["unlesbar"] = len(kaputt) + int((~gut).sum())
    return reihe


def konto_merken(datum: dt.date, equity: float) -> pd.Series:
    """Den Kontostand des Abends an paper_konto.csv haengen. Es wird nur angehaengt, nie die ganze Datei
    neu geschrieben: Ein Abbruch oder eine veraenderte alte Zeile kostet so nie die bisherigen Tage.
    Rueckgabe: die ganze Reihe (siehe konto_lesen)."""
    datei = ORDNER / KONTO_DATEI
    rg.protokoll_anhaengen(datei, [[f"{pd.Timestamp(datum):%Y-%m-%d}", repr(float(equity))]], KONTO_SPALTEN)
    reihe = konto_lesen(datei)
    if reihe.attrs.get("unlesbar"):
        print(f"\n  HINWEIS: {reihe.attrs['unlesbar']} Zeile(n) von {KONTO_DATEI} lassen sich nicht lesen und "
              "zaehlen nicht mit. Wurde die Datei in Excel gespeichert? Bitte nur ansehen, nie speichern.")
    return reihe


# ---- Order senden -------------------------------------------------------------
NOTAUS_TEXT = "NOTAUS aktiv, es wird nichts gesendet"


def senden(anfrage: dict, handeln: bool, risiko: RisikoManager) -> tuple[object, str]:
    """Die Order an den Broker geben. Rueckgabe: (Ergebnis, "") wenn sie ausgefuehrt wurde, sonst (None, Grund).
    Im Trockenlauf wird nichts gesendet: (None, "").

    Der Notaus stoppt ALLES, auch das Schliessen einer Position und das Setzen eines Stops (risiko.py,
    Baustein 10). Der Lauf bricht deshalb nicht ab: Er sagt, was er nicht getan hat, und schreibt alles mit.
    Das gilt auch im Trockenlauf, damit er zeigt, was der echte Lauf taete."""
    if risiko.ist_notaus():
        return None, NOTAUS_TEXT
    if not handeln:
        return None, ""
    zeilen = len(risiko.protokoll)
    ergebnis = risiko.sicher_ausfuehren(mt5.order_send, anfrage)
    if ergebnis is None:
        if len(risiko.protokoll) == zeilen:          # kein Fehler geworfen, aber auch keine Antwort von MT5
            risiko.fehler_melden(f"{anfrage['symbol']}: MT5 hat die Order nicht angenommen ({mt5.last_error()})")
        return None, "Senden gescheitert, siehe Risiko-Zeilen"
    if ergebnis.retcode != mt5.TRADE_RETCODE_DONE:
        risiko.fehler_melden(f"{anfrage['symbol']}: Order abgelehnt, Code {ergebnis.retcode} {ergebnis.comment}")
        return None, f"vom Broker abgelehnt, Code {ergebnis.retcode} {ergebnis.comment}"
    return ergebnis, ""


def eigene_positionen() -> dict | None:
    """Die offenen Positionen dieses Programms je Symbol (erkennbar an MAGIC). None = MT5 hat einen Fehler
    gemeldet: Dann weiss niemand, was offen ist, und der Lauf darf daraus nicht "alles ausgestoppt" lesen.
    Gibt es keine Positionen, liefert MT5 je nach Version ein leeres Ergebnis oder None OHNE Fehler."""
    alle = mt5.positions_get()
    if alle is None:
        fehler = mt5.last_error()
        code = fehler[0] if isinstance(fehler, tuple) and fehler else None
        if isinstance(code, int) and code < 0:       # MT5 zaehlt Fehler negativ, 1 heisst "Erfolg"
            return None
        alle = ()
    return {p.symbol: p for p in alle if p.magic == MAGIC}


# ---- Regeln fragen ------------------------------------------------------------
def regel_entscheidungen(symbole: list[str]) -> tuple[dict, list[dict]]:
    """Fragt die Regel-Zentrale: Was sagen die FREIGEGEBENEN Regeln heute je Symbol?
    Rueckgabe: ({symbol: Entscheidung}, alle Stimmen inkl. Schattenregeln).
    Tests ersetzen diese Funktion durch eine Attrappe."""
    freigabe = rg.freigabe_laden()
    if not freigabe:
        print("  HINWEIS: regeln_freigabe.json fehlt. Erst  python regeln_pruefen.py  starten.")
        print("           Bis dahin ist keine Regel freigegeben: es wird nichts Neues gekauft.")
    elif freigabe.get("kuenstlich"):
        print("  HINWEIS: regeln_freigabe.json stammt aus einem --demo-Lauf und wird ignoriert.")
        freigabe = {}
    else:
        print(f"  Freigabe-Liste vom {freigabe.get('geprueft_am', '?')}")
        alter = rg.tage_seit(freigabe.get("geprueft_am"))
        if alter is not None and alter > rg.WARN_ALTER_FREIGABE_TAGE:
            print(f"  HINWEIS: Die Freigabe-Liste ist {alter} Tage alt. Bitte neu pruefen:  python regeln_pruefen.py")
        # Eine Freigabe, die nur stehen blieb, weil die Regel nicht pruefbar war, verfaellt nach 45 Tagen -
        # auch wenn seither kein Gesamt-Lauf mehr lief
        freigabe, verfallen = rg.freigabe_heute(freigabe)
        if verfallen:
            print(f"  ACHTUNG: Freigabe verfallen (seit ueber {rg.MAX_TAGE_OHNE_PRUEFUNG} Tagen nicht neu geprueft): "
                  f"{', '.join(verfallen)}")
            print("           Diese Regeln stimmen nicht mehr mit. Neu pruefen:  python regeln_pruefen.py")
        # Wer in der Schlusspruefung (Holdout) durchgefallen ist, handelt nicht - auch wenn die Liste das
        # noch nicht weiss, weil die Schlusspruefung vor dem zweiten Speicherschritt abgebrochen ist
        freigabe, gesperrt = rg.holdout_sperren(freigabe)
        if gesperrt:
            print(f"  ACHTUNG: In der Schlusspruefung (Holdout) durchgefallen, stimmt nicht mehr mit: "
                  f"{', '.join(gesperrt)}")
            print("           Die Freigabe-Liste wusste das noch nicht. Nachtragen:  python regeln_pruefen.py")
    regeln, hinweise = rg.sammeln()
    for h in hinweise:
        if h.regeln == "alle":                       # ein ganzer Bereich konnte nicht geladen werden
            print(f"  HINWEIS: Bereich {h.bereich} konnte nicht geladen werden ({h.grund})")
    # Regeln mit zu alten Zusatzdaten (Makro-Zahlen, Konflikt-Index, Suchdaten) stimmen heute nicht mit und
    # schreiben nichts mit: Eine Stimme mit eingefrorenen Daten saehe sonst aus wie eine von heute.
    zu_alt = rg.veraltet_melden(regeln)
    if zu_alt:
        print(f"  HINWEIS: {len(zu_alt)} Zusatzquelle(n) sind zu alt. Die Regel stimmt heute nicht mit und "
              "schreibt nichts mit:")
        for zeile in zu_alt:
            print(f"           {zeile}")
    stimmen = rg.stimmen_heute(regeln, freigabe)
    # Fehlt eine Regel, die abstimmen muesste (Quelle ausgefallen), wird ihr Symbol "unklar" statt "raus"
    return rg.entscheiden(stimmen, symbole, rg.erwartete_regeln(freigabe)), stimmen


# ---- Ein Tageslauf ------------------------------------------------------------
def tageslauf(handeln: bool = False, heute: dt.date | None = None) -> list[dict]:
    if RISIKO_FASSUNG not in FASSUNGEN:              # Tippfehler: lieber gar nicht starten als mit der falschen Fassung
        raise SystemExit(f"Unbekannte RISIKO_FASSUNG '{RISIKO_FASSUNG}' in paper_trading_mt5.py. "
                         f"Erlaubt: {', '.join(FASSUNGEN)}.")
    konto = verbinden()
    heute = heute or dt.date.today()
    zeit = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    print(f"Konto ...{str(konto.login)[-3:]} bei {konto.company} ({konto.server}), DEMO, "
          f"Equity {konto.equity:,.2f} {konto.currency}")
    print("MODUS: " + ("HANDELN (Demokonto)" if handeln else "TROCKENLAUF - es wird nichts gesendet"))

    termine = ORDNER / "termine.csv"
    risiko = RisikoManager(RisikoEinstellungen(ganze_stuecke=False, **FASSUNGEN[RISIKO_FASSUNG]),
                           termine=lade_termine(termine) if termine.exists() else [],
                           notaus_datei=ORDNER / "NOTAUS.txt")
    pause_tage = risiko.e.sperre_nach_stop_tage      # None = Standard: gesperrt, bis die Regeln einmal "raus" sagten
    if FASSUNGEN[RISIKO_FASSUNG]:
        print(f'Risiko-Schicht: Fassung "{RISIKO_FASSUNG}" ist eingeschaltet ('
              + ", ".join(f"{k}={wert}" for k, wert in sorted(FASSUNGEN[RISIKO_FASSUNG].items())) + ")")
    z = zustand_laden(risiko)
    ausgestoppt = set(z.get("ausgestoppt", []))
    gestoppt_am = gestoppt_am_lesen(z, ausgestoppt, heute)
    risiko.update(heute, konto.equity)

    # Daten und Positionen holen
    kerzen, infos = {}, {}
    status = {}                       # je Symbol eine Zeile: WARUM passiert etwas (oder nicht)?
    for s in SYMBOLE:
        k = tageskerzen(s)
        info = mt5.symbol_info(s)
        if k is None or info is None or len(k) < SMA_TAGE + 20:
            print(f"  {s}: keine oder zu wenig Daten - Symbolname richtig? (--symbole hilft)")
            status[s] = "keine oder zu wenig Kursdaten -> uebersprungen"
            continue
        # Alte Kerzen (MT5 ohne Verbindung zum Server, Symbol ohne neue Kurse): Stop und Groesse einer Order
        # kaemen aus Kursen von frueher. Lieber nichts tun, wie bei einem fehlenden Kurs.
        alter = (pd.Timestamp(heute) - pd.Timestamp(k.index[-1]).normalize()).days
        if alter > MAX_KERZEN_ALTER_TAGE:
            print(f"  {s}: Die letzte Tageskerze von MT5 ist vom {k.index[-1]:%d.%m.%Y} ({alter} Tage alt). "
                  "Ist MT5 mit dem Server verbunden?")
            status[s] = (f"Tageskerzen von MT5 veraltet (letzte vom {k.index[-1]:%d.%m.%Y}, {alter} Tage alt) "
                         "-> uebersprungen")
            continue
        kerzen[s], infos[s] = k, info
    meine = eigene_positionen()
    if meine is None:
        # Ohne die Liste der Positionen wuerde der Lauf jede offene Position fuer ausgestoppt halten, eine
        # falsche Pause merken und im schlimmsten Fall neu kaufen. Lieber nichts tun und nichts speichern.
        print(f"\n  ABBRUCH: MT5 nennt die offenen Positionen nicht ({mt5.last_error()}).")
        print("           Es wurde nichts gesendet und nichts gespeichert. Bitte MT5 pruefen und den Lauf noch "
              "einmal starten.")
        mt5.shutdown()
        return []

    # Wurde seit gestern etwas ausgestoppt? (war offen, ist jetzt weg, ohne dass wir schlossen)
    for s in z.get("offen", []):
        if s not in meine:
            ausgestoppt.add(s)
            gestoppt_am[s] = heute                   # ab heute Abend zaehlt die Pause (nur mit fester Dauer wichtig)

    # Positionen fuer die Risiko-Schicht in KONTO-WAEHRUNG umrechnen:
    # 1 "Stueck" = 1 Lot, Kurs = Wert von 1 Lot in Konto-Waehrung
    positionen = {}
    for s, p in meine.items():
        if s in infos:
            w = geld_pro_kurspunkt(infos[s])
            positionen[s] = Position(s, p.volume, p.price_open * w, p.sl * w,
                                     SYMBOLE[s], STRATEGIE, kurs=p.price_current * w)
    try:
        entscheidungen, stimmen = regel_entscheidungen(list(kerzen))
    except Exception as e:                           # noqa: BLE001 - lieber nichts tun als falsch handeln
        print(f"  Regel-Zentrale nicht erreichbar ({type(e).__name__}: {e}) -> heute nichts Neues")
        entscheidungen, stimmen = {}, []
    closes = pd.DataFrame({s: k["Close"] for s, k in kerzen.items()}).dropna()
    korrelationen = closes.pct_change().tail(risiko.e.korrelation_tage).corr() if len(closes) else None

    ungemerkt = []                    # Fehlertext, solange sich der Zustand nicht schreiben liess
    ausgefuehrt = []                  # was der Broker heute wirklich ausgefuehrt hat (fuer die Meldung dazu)

    def merken():
        """Zustand sofort festhalten. Er entscheidet morgen, ob eine fehlende Position ein Stop war, und
        traegt die Sperren der Risiko-Schicht. Deshalb nach JEDER ausgefuehrten Order, nicht erst am Ende:
        Bricht der Lauf danach ab, ist die Order trotzdem gemerkt.
        Laesst sich die Datei gerade nicht schreiben (z. B. von einem anderen Programm gesperrt), laeuft der
        Lauf weiter: Die uebrigen Symbole werden bearbeitet, am Ende wird es noch einmal versucht, und was
        dann noch fehlt, steht als ACHTUNG in der Ausgabe."""
        if not handeln:
            return
        try:
            zustand_speichern(risiko, [s_ for s_ in meine if s_ in SYMBOLE], list(ausgestoppt), gestoppt_am)
            ungemerkt.clear()
        except OSError as fehler:
            ungemerkt[:] = [f"{type(fehler).__name__}: {fehler}"]

    def nicht_ausgefuehrt(zeile: dict, grund: str) -> dict:
        """Die Zeile fuers Protokoll, wenn eine Order NICHT ausgefuehrt wurde: Aktion und Grund sagen es."""
        return {**zeile, "aktion": f"{zeile['aktion']} NICHT AUSGEFUEHRT",
                "info": "; ".join(t for t in (grund, str(zeile["info"])) if t)}

    aktionen = []
    gedaechtnis = VorhersageGedaechtnis(ORDNER)
    for s, k in kerzen.items():
        info, close = infos[s], k["Close"]
        a = atr(k["High"], k["Low"], close, risiko.e.atr_tage).iloc[-1]
        kurs = float(close.iloc[-1])
        tick = mt5.symbol_info_tick(s)
        if tick is None or not risiko.pruefe_kurs(s, (tick.bid + tick.ask) / 2, kurs):
            status[s] = "aktueller Kurs fehlt oder unplausibel -> uebersprungen (siehe Risiko-Zeilen)"
            continue
        # Ein plausibler Kurs zaehlt als Erfolg: Der Zaehler "technische Fehler in Folge" beginnt neu. In
        # diesem Lauf mit wenigen Symbolen erreicht er die 3 deshalb praktisch nie (ANLEITUNG_RISIKO.md, 10).
        risiko.erfolg_melden()
        e = entscheidungen.get(s) or rg.Entscheidung(s, None, "keine Antwort der Regel-Zentrale")
        investiert = e.investiert                    # True = rein/halten, False = raus, None = unklar
        lage = f"Schluss {kurs:.2f}, Regeln: {e.text}"
        status[s] = lage
        if pause_tage is None:
            if investiert is False:                  # Standard: Die Regeln haben einmal "raus" gesagt
                ausgestoppt.discard(s)
        elif s in ausgestoppt and heute >= handelstag_danach(gestoppt_am[s], pause_tage):
            ausgestoppt.discard(s)                   # Pause mit fester Dauer: Sie endet nur durch Zeit
        w = geld_pro_kurspunkt(info)

        if s in meine:
            p = meine[s]
            if investiert is False:                                   # Verkaufssignal
                anfrage = dict(action=mt5.TRADE_ACTION_DEAL, symbol=s, volume=p.volume,
                               type=mt5.ORDER_TYPE_SELL, position=p.ticket, price=tick.bid,
                               deviation=MAX_ABWEICHUNG_PUNKTE, magic=MAGIC, comment="Regeln raus",
                               type_time=mt5.ORDER_TIME_GTC, type_filling=fuellart(info))
                zeile = {"zeit": zeit, "symbol": s, "aktion": "SCHLIESSEN", "lots": p.volume,
                         "kurs": tick.bid, "stop": "", "info": e.text}
                ergebnis, grund = senden(anfrage, handeln, risiko)
                status[s] = f"{lage} -> Position wird geschlossen"
                if ergebnis is not None:
                    # Selbst verkauft: nicht mehr offen. Sonst hielte der naechste Lauf die fehlende
                    # Position fuer einen Stop und wuerde den Wiedereinstieg sperren.
                    del meine[s]
                    positionen.pop(s, None)
                    ausgefuehrt.append(f"Verkauf {s}")
                    merken()
                elif grund:
                    zeile = nicht_ausgefuehrt(zeile, grund)
                    status[s] = (f"{lage} -> Schliessen NICHT ausgefuehrt ({grund}), Position bleibt offen"
                                 + (f", Stop {p.sl} liegt beim Broker" if p.sl else " und hat KEINEN Stop"))
                aktionen.append(zeile)
                continue
            neu_sl = round(risiko.stop_kurs(kurs, a), info.digits)          # 3 Trailing Stop
            if not risiko.e.stop_nachziehen and p.sl:
                status[s] = f"{lage} -> Position halten (Stop {p.sl} bleibt, wo er beim Kauf lag)"
            elif neu_sl > p.sl:
                # Fester Stop und trotzdem hier: Die Position hat gar keinen Stop (z. B. in MT5 von Hand
                # entfernt). Ohne Stop bleibt keine Position, auch nicht mit der Notbremse.
                fehlte = not risiko.e.stop_nachziehen
                anfrage = dict(action=mt5.TRADE_ACTION_SLTP, symbol=s, position=p.ticket,
                               sl=neu_sl, tp=p.tp, magic=MAGIC)
                zeile = {"zeit": zeit, "symbol": s, "aktion": "STOP SETZEN" if fehlte else "STOP NACHZIEHEN",
                         "lots": p.volume, "kurs": kurs, "stop": neu_sl,
                         "info": "Stop fehlte" if fehlte else f"vorher {p.sl}"}
                ergebnis, grund = senden(anfrage, handeln, risiko)
                status[s] = (f"{lage} -> Position halten, fehlenden Stop gesetzt" if fehlte
                             else f"{lage} -> Position halten, Stop nachziehen")
                if ergebnis is None and grund:
                    # Nicht so tun, als laege der Stop: Eine Position ohne Stop ist das, was nie sein soll
                    zeile = nicht_ausgefuehrt(zeile, grund)
                    status[s] = (f"{lage} -> Position halten, Stop NICHT gesetzt ({grund}). "
                                 + (f"Der bisherige Stop {p.sl} bleibt." if p.sl else
                                    "ACHTUNG: Die Position hat KEINEN Stop. Bitte in MT5 selbst einen setzen."))
                aktionen.append(zeile)
            else:
                status[s] = f"{lage} -> Position halten (Stop {p.sl} bleibt)"
            continue

        if investiert is None:
            status[s] = f"{lage} -> kein Einstieg (Lage unklar, lieber nichts tun)"
            continue
        if not investiert:
            status[s] = f"{lage} -> kein Einstieg"
            continue
        if s in ausgestoppt and pause_tage is not None:
            wieder = handelstag_danach(gestoppt_am[s], pause_tage)
            status[s] = (f"{lage} -> kein Einstieg, am {gestoppt_am[s]:%d.%m.%Y} ausgestoppt ({pause_tage} "
                         f"Handelstage Pause, wieder moeglich ab dem Lauf am {wieder:%d.%m.%Y})")
            continue
        if s in ausgestoppt:
            status[s] = (f"{lage} -> kein Einstieg, wurde ausgestoppt (erst wieder, nachdem die Regeln einmal "
                         "'raus' sagten)")
            continue

        # Einstieg: Vorschlag an die Risiko-Schicht
        preis = round(tick.ask, info.digits)
        stop = round(risiko.stop_kurs(preis, a), info.digits)
        spread = (tick.ask - tick.bid) / ((tick.ask + tick.bid) / 2)
        normal = float((k["spread"] * info.point / close).tail(60).median())   # 6 echte Spread-Pruefung
        order = Order(s, +1, preis * w, stop=stop * w, markt=SYMBOLE[s], strategie=STRATEGIE)
        ent = risiko.pruefe_order(order, heute, positionen, konto.equity, spread=spread,
                                  normaler_spread=normal or None, korrelationen=korrelationen)
        lots = lots_runden(ent.menge, info) if ent.erlaubt else 0.0
        if lots <= 0:
            grund = "; ".join(ent.gruende) if not ent.erlaubt else \
                f"Groesse {ent.menge:.4f} Lot unter Minimum {info.volume_min}"
            aktionen.append({"zeit": zeit, "symbol": s, "aktion": "KEIN KAUF", "lots": 0,
                             "kurs": preis, "stop": stop, "info": grund})
            status[s] = f"{lage} -> Signal, aber KEIN KAUF ({grund})"
            continue
        anfrage = dict(action=mt5.TRADE_ACTION_DEAL, symbol=s, volume=lots, type=mt5.ORDER_TYPE_BUY,
                       price=preis, sl=stop, deviation=MAX_ABWEICHUNG_PUNKTE, magic=MAGIC,
                       comment="Regeln rein", type_time=mt5.ORDER_TIME_GTC, type_filling=fuellart(info))
        zeile = {"zeit": zeit, "symbol": s, "aktion": "KAUF", "lots": lots, "kurs": preis,
                 "stop": stop, "info": "; ".join(ent.gruende)}
        status[s] = f"{lage} -> KAUF {lots} Lot, Stop {stop}"
        ergebnis, grund = senden(anfrage, handeln, risiko)
        if ergebnis is None and grund:               # nichts gekauft: So steht es dann auch im Protokoll
            zeile = nicht_ausgefuehrt(zeile, grund)
            status[s] = f"{lage} -> KAUF NICHT ausgefuehrt ({grund})"
        aktionen.append(zeile)
        if ergebnis is not None:
            risiko.pruefe_fill(Order(s, +1, preis), ergebnis.price)            # 7 Slippage-Kontrolle
            positionen[s] = Position(s, lots, ergebnis.price * w, stop * w, SYMBOLE[s], STRATEGIE)
            meine[s] = True
            ausgefuehrt.append(f"Kauf {s}")
            merken()
            ziel = (pd.Timestamp(heute) + pd.offsets.BDay(VORHERSAGE_TAGE)).date()
            gedaechtnis.speichern(STRATEGIE, s, close.index[-1], kurs, ziel, +1,
                                  kommentar=f"Einstieg Paper, Stop {stop}, Regeln: {' + '.join(e.regeln)}")

    # Ausgabe und Protokolle
    print()
    print("Status je Symbol:")
    for s_, text in status.items():
        print(f"  {s_:<10} {text}")
    schatten = [z for z in stimmen if not z["freigegeben"] and z["gewicht"] is not None]
    if schatten:
        print(f"\nSchattenregeln (nicht freigegeben, handeln NICHT, nur mitgeschrieben): "
              f"{sum(rg._anteil(z) >= 0.5 for z in schatten)} von {len(schatten)} wuerden heute investieren")
    print()
    for a_ in aktionen:
        print(f"  {a_['symbol']:<10} {a_['aktion']:<16} Lots {a_['lots']:<8} Kurs {a_['kurs']:<10} "
              f"Stop {a_['stop']:<10} {a_['info']}")
    if not aktionen:
        print("  Heute nichts zu tun.")
    for zeile in risiko.protokoll:
        print("  Risiko:", zeile)
    if risiko.ist_notaus():
        offen = sorted(s_ for s_ in meine if s_ in SYMBOLE)
        print(f"\n  NOTAUS ist aktiv: {risiko.notaus_grund}")
        print("  Das Programm sendet nichts an den Broker: kein Kauf, kein Verkauf, kein Stop.")
        if offen:
            print(f"  Offen bleibt: {', '.join(offen)}. Die Position bleibt, bis ihr Stop beim Broker greift oder du "
                  "sie in MT5 selbst schliesst.")
        print("  Entsperren: die Datei NOTAUS.txt loeschen - erst, wenn du den Grund kennst.")

    if handeln:
        merken()                                     # zuerst der Zustand, dann erst die Protokolle
        if ungemerkt:
            print(f"\n  ACHTUNG: {ZUSTAND.name} liess sich nicht schreiben ({ungemerkt[0]}).")
            print("           Heute beim Broker ausgefuehrt, aber NICHT gemerkt: "
                  + (", ".join(ausgefuehrt) if ausgefuehrt else "nichts") + ".")
            print("           Bitte die Datei in anderen Programmen schliessen und den Lauf gleich noch einmal "
                  "starten. Ein Kauf wird dabei")
            print("           nicht doppelt ausgefuehrt. Nach einem Verkauf haelt der naechste Lauf die fehlende "
                  "Position aber fuer einen")
            print("           Stop, und das Symbol pausiert.")

        def mitschreiben(datei: str, schreiben):
            """Ein Protokoll darf den Lauf nicht abbrechen (z. B. Datei gerade in Excel offen)."""
            try:
                return schreiben()
            except Exception as e:                   # noqa: BLE001
                print(f"\n  WARNUNG: {datei} konnte nicht geschrieben werden ({type(e).__name__}: {e}).")
                print("           Ist die Datei in einem anderen Programm offen (z. B. Excel)? Bitte schliessen.")
                print("           Gehandelt wurde trotzdem wie oben gezeigt"
                      + (", der Zustand ist gespeichert." if not ungemerkt else "."))
                return None

        mitschreiben("paper_protokoll.csv", lambda: protokoll(aktionen))
        if stimmen:
            ziel = mitschreiben(STIMMEN_DATEI, lambda: rg.stimmen_protokollieren(stimmen, ORDNER / STIMMEN_DATEI))
            if ziel is not None and ziel.name != STIMMEN_DATEI:
                print(f"\n  WARNUNG: {STIMMEN_DATEI} konnte nicht geschrieben werden. Ist die Datei in einem anderen "
                      "Programm offen (z. B. Excel)? Bitte schliessen.")
                print(f"           Die Stimmen von heute stehen in {ziel.name} und werden beim naechsten Lauf "
                      "einsortiert. Nichts ist verloren.")
        equity = mitschreiben(KONTO_DATEI, lambda: konto_merken(heute, mt5.account_info().equity))
        neu = gedaechtnis.auswerten({s: k["Close"] for s, k in kerzen.items()})
        if neu:
            print(f"\n18: {neu} Vorhersage(n) ausgewertet: {gedaechtnis.statistik()}")
        genutzt = [r for e_ in entscheidungen.values() for r in e_.regeln]
        nur_sma = bool(genutzt) and all(r.startswith("SMA 200") for r in genutzt)
        if equity is None:
            print("\n20: Verfalls-Check heute uebersprungen (paper_konto.csv nicht lesbar).")
        elif nur_sma:
            mit_regel = {s: k for s, k in kerzen.items() if entscheidungen.get(s) and entscheidungen[s].regeln}
            verfall_check(equity, mit_regel, risiko)
        else:
            print("\n20: Verfalls-Check vergleicht bisher nur mit dem SMA-200-Backtest; "
                  "fuer andere freigegebene Regeln folgt er spaeter.")
    mt5.shutdown()
    return aktionen


def verfall_check(equity: pd.Series, kerzen: dict, risiko: RisikoManager):
    """20: Laeuft Paper schlechter als der Backtest auf denselben MT5-Daten?"""
    r = equity.pct_change().dropna()
    if len(r) < 60 or not kerzen:
        print(f"\n20: Verfalls-Check ab 60 Paper-Tagen (bisher {len(r)}).")
        return
    daten = {s: k[["Open", "High", "Low", "Close"]] for s, k in kerzen.items()}
    bt = v.simuliere(daten, v.sma_strategie(daten, {"sma": SMA_TAGE})).renditen.iloc[SMA_TAGE:]
    ergebnis = v.verfall_pruefen(r, bt)
    print(f"\n20: {ergebnis}")
    v.verfall_an_risiko_melden(ergebnis, risiko)


if __name__ == "__main__":
    if "--symbole" in sys.argv:
        i = sys.argv.index("--symbole")
        symbole_suchen(sys.argv[i + 1] if len(sys.argv) > i + 1 else "")
    else:
        tageslauf(handeln="--handeln" in sys.argv)
