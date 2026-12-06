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
  python paper_trading_mt5.py --probeorder US500
                                                Probe von Hand: kleinste Menge kaufen, Stop aendern, schliessen
  python paper_trading_mt5.py --orderfehler-zuruecksetzen
                                                die Kaufsperre nach einer Serie von Orderfehlern aufheben

Jede Order steht dreifach im Auftragsbuch (paper_auftraege.jsonl, siehe auftragsbuch.py): die Absicht, die
Antwort des Brokers und der Abgleich mit dem, was die Position beim Broker danach zeigt. Aus dem Auftragsbuch
entsteht nach jedem Lauf der Abendbericht (abendbericht.txt, ansehen mit  python abendbericht.py).

Einmal pro Tag laufen lassen, am besten abends nach Handelsschluss (z. B. 22:30 Uhr).
Das Programm verweigert die Arbeit, wenn das eingeloggte Konto KEIN Demokonto ist.

Sicherheit: Liegt eine Datei NOTAUS.txt im Ordner, sendet das Programm NICHTS mehr an den Broker: kein Kauf,
kein Verkauf, kein Stop (Baustein 10). Offene Positionen behalten ihren Stop beim Broker. NOTAUS.txt legst nur du
von Hand an.
Liegt eine Datei KAUFSPERRE.txt im Ordner, wird nichts Neues gekauft. Schliessen und Stops setzen gehen weiter.
Das Programm legt sie selbst an, wenn der Verfalls-Check Alarm schlaegt oder drei technische Fehler in Folge
passieren (Awas Entscheidung vom 22.11.2026: ein Alarm sperrt nur Kaeufe). Entsperren: die Datei loeschen, erst
wenn du den Grund kennst.

Aegis (Ordner Aegis/) schaut bei jedem neuen Kauf zu und schreibt sein Urteil ins Auftragsbuch und in den
Abendbericht. Es sperrt nichts, solange unten AEGIS_MODUS = "beobachten" steht (Awas Entscheidung vom 02.12.2026).
"""
from __future__ import annotations

import contextlib
import copy
import datetime as dt
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from risiko import (FASSUNGEN, Order, Position, RisikoEinstellungen, RisikoManager, atr, handelstag_danach,
                    lade_termine)
import abendbericht
import auftragsbuch as ab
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
# Aegis (Ordner Aegis/) prueft jeden NEUEN Kauf mit. AEGIS_MODUS sagt, was mit seinem Urteil geschieht:
#   "beobachten"  Die Order geht zum Broker, genau wie ohne Aegis. Am Ende des Laufs schreibt Aegis sein Urteil
#                 ins Auftragsbuch (Eintrag AEGIS_URTEIL) und in den Abendbericht. So hat Awa es am 02.12.2026
#                 gewaehlt.
#   "sperren"     Ohne gueltige Aegis-Freigabe wird kein Kauf gesendet (auch dann nicht, wenn Aegis ausfaellt).
#   "aus"         Aegis wird gar nicht gefragt.
# Eine Aenderung an dieser Zeile braucht Awas ausdrueckliches Ja. Ein Tippfehler startet den Lauf gar nicht.
AEGIS_MODUS = "beobachten"
AEGIS_MODI = ("beobachten", "sperren", "aus")
ORDNER = Path(__file__).parent
KUENSTLICH = False               # nur die Vorfuehrung (abendbericht.py --demo) stellt das um
# Von diesen Dateien haelt jeder Lauf einen Fingerabdruck fest: Welche Fassung des Codes lief an dem Abend?
CODE_DATEIEN = ("paper_trading_mt5.py", "regeln.py", "risiko.py", "validierung.py", "auftragsbuch.py")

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
KAUFSPERRE_DATEI = "KAUFSPERRE.txt"     # Kaufsperre aus einem Alarm (risiko.py), bleibt bis du sie loeschst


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
    try:                                             # Serie gescheiterter Orders: Sie gilt ueber Laeufe hinweg
        risiko.orderfehler_in_folge = max(int(z.get("orderfehler_in_folge") or 0), 0)
    except (TypeError, ValueError):
        risiko.orderfehler_in_folge = 0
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
        "orderfehler_in_folge": risiko.orderfehler_in_folge,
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
NOTAUS_TEXT = ab.NOTAUS_TEXT


AEGIS_FREIGABE, AEGIS_SPERRE = "FREIGABE", "SPERRE"
AEGIS_TEXT_MAX = 300                             # laenger wird kein Text von Aegis im Auftragsbuch
# Die Umlaute stehen als \u-Zeichen da, damit diese Datei reines ASCII bleibt (sie wird von Hand bearbeitet;
# ein versehentliches Speichern in einer anderen Kodierung kann sie so nicht unlesbar machen).
_UMLAUTE = str.maketrans({"\u00e4": "ae", "\u00f6": "oe", "\u00fc": "ue", "\u00c4": "Ae", "\u00d6": "Oe",
                          "\u00dc": "Ue", "\u00df": "ss"})


def _ascii(text) -> str:
    """Texte von Aegis fuer Auftragsbuch und Bericht: ohne Umlaute (das Protokoll der Windows-Aufgabe verstuemmelt
    sie), ohne Zeilenumbrueche und Steuerzeichen, in einer Zeile und hoechstens AEGIS_TEXT_MAX Zeichen lang."""
    roh = str(text or "").translate(_UMLAUTE).encode("ascii", "replace").decode("ascii")
    return " ".join("".join(z if " " <= z <= "~" else " " for z in roh).split())[:AEGIS_TEXT_MAX]


def aegis_modus_pruefen() -> None:
    """Tippfehler in AEGIS_MODUS: lieber gar nicht starten als mitten im Lauf abbrechen."""
    if AEGIS_MODUS not in AEGIS_MODI:
        raise SystemExit(f"AEGIS_MODUS = {AEGIS_MODUS!r} in paper_trading_mt5.py gibt es nicht. "
                         f"Erlaubt: {', '.join(AEGIS_MODI)}.")


def ist_attrappe() -> bool:
    """Spielt gerade der nachgebaute Broker aus mt5_attrappe.py? Dann wird Aegis nie gefragt.
    Der echte Lauf laedt die Attrappe dafuer nicht: Hat sie niemand geladen, kann mt5 keine sein."""
    modul = sys.modules.get("mt5_attrappe")
    return modul is not None and isinstance(mt5, getattr(modul, "FakeMT5", ()))


def aegis_urteil(anfrage: dict, aegis_signal: dict | None, offene_symbole: int,
                 zeit: dt.datetime | None = None) -> tuple[str | None, str]:
    """Aegis fragen, ob es diesen Kauf freigeben wuerde. Rueckgabe: (Kennung der Freigabe oder None, Grund der
    Sperre oder ""). Die Funktion wirft keine Exception (Strg+C geht durch): Fehlt der Ordner Aegis oder faellt
    die Pruefung aus, ist das eine Sperre mit Grund. Der Abendlauf darf an Aegis nicht scheitern. Aegis bekommt
    Kopien, nie die Order selbst. zeit: der Augenblick, fuer den Aegis urteilen soll (sonst: jetzt)."""
    try:
        from Aegis.execution import permit_order

        signal = copy.deepcopy(aegis_signal) if aegis_signal else None
        with permit_order(mt5, signal, dict(anfrage), offene_symbole, at=zeit) as (freigabe, sperre):
            if isinstance(freigabe, str) and freigabe.strip():   # nur eine Kennung ist eine Freigabe
                return freigabe, ""
            return None, _ascii(sperre or "Aegis: keine Freigabe")
    except (Exception, SystemExit, GeneratorExit) as fehler:   # noqa: BLE001  (auch ImportError: Ordner Aegis fehlt)
        return None, f"Aegis: Freigabepruefung nicht verfuegbar ({_ascii(type(fehler).__name__)})"


AEGIS_OFFEN: list = []                           # Kaeufe dieses Laufs, zu denen Aegis noch gefragt wird


def aegis_nachtragen() -> None:
    """Modus "beobachten": Aegis zu den Kaeufen dieses Laufs fragen und sein Urteil ins Auftragsbuch schreiben.
    Das geschieht erst, wenn alle Orders beim Broker sind und der Zustand gespeichert ist. Antwortet Aegis
    langsam (ein gesperrtes Register laesst bis zu 10 Sekunden warten), haelt das keine Order mehr auf."""
    offen, AEGIS_OFFEN[:] = list(AEGIS_OFFEN), []
    for schreiben, anfrage, signal, offene_symbole, zeit in offen:
        try:
            schreiben(*aegis_urteil(anfrage, signal, offene_symbole, zeit))
        except (Exception, SystemExit, GeneratorExit):   # noqa: BLE001  (eine Beobachtung darf den Lauf nie stoeren)
            pass


def senden(anfrage: dict, handeln: bool, risiko: RisikoManager, buch: ab.Auftragsbuch | None = None,
           aktion: str = "", grund: str = "", tick=None, toleranz: float = 1e-6, *,
           aegis_signal: dict | None = None, offene_symbole: int = 0) -> ab.Ausfuehrung:
    """Die Order aufschreiben, an den Broker geben und beim Broker nachsehen, was daraus geworden ist
    (auftragsbuch.ausfuehren). Rueckgabe: eine Ausfuehrung. .wirksam ist True, wenn die Order beim Broker
    wirksam geworden ist; sonst sagt .grund, warum nicht. Im Trockenlauf wird nichts gesendet (.grund leer).

    Der Notaus stoppt ALLES, auch das Schliessen einer Position und das Setzen eines Stops (risiko.py,
    Baustein 10). Der Lauf bricht deshalb nicht ab: Er sagt, was er nicht getan hat, und schreibt alles mit.
    Das gilt auch im Trockenlauf, damit er zeigt, was der echte Lauf taete.

    Aegis: Oeffnet die Order eine neue Position, wird Aegis gefragt (siehe AEGIS_MODUS). Im Modus "beobachten"
    geht die Order zum Broker, genau wie ohne Aegis. senden() merkt sich nur die Frage; gestellt wird sie am Ende
    des Laufs (aegis_nachtragen), und das Urteil steht nur im Auftragsbuch. Im Modus "sperren" wird vorher
    gefragt und ohne Freigabe nicht gesendet (nur im echten Lauf; der Trockenlauf fragt Aegis nie).
    aegis_signal ist die Stimme der einen Regel, die den Kauf ausloest (oder None), offene_symbole die Zahl
    der Symbole mit eigener offener Position. Die Attrappe (mt5_attrappe.FakeMT5) fragt Aegis nie.

    toleranz: so nah muss der Stop beim Broker am gewollten Stop liegen, um als gesetzt zu gelten."""
    if AEGIS_MODUS not in AEGIS_MODI:                # zweite Sicherung; der Lauf prueft das schon beim Start
        raise ValueError(f"AEGIS_MODUS muss eines von {AEGIS_MODI} sein, nicht {AEGIS_MODUS!r}.")
    buch = buch if buch is not None else ab.Auftragsbuch(None)

    def ausfuehren():
        return ab.ausfuehren(mt5, buch, risiko, anfrage, aktion, MAGIC, handeln, grund=grund,
                             bid=getattr(tick, "bid", None), ask=getattr(tick, "ask", None), toleranz=toleranz)

    def urteil_schreiben(freigabe, text: str) -> None:
        buch.schreibe("AEGIS_URTEIL", symbol=anfrage.get("symbol"), aktion=aktion, modus=AEGIS_MODUS,
                      urteil=AEGIS_FREIGABE if freigabe else AEGIS_SPERRE,
                      validation_request=_ascii(freigabe) if freigabe else None, text=text)

    oeffnet_position = aktion == ab.KAUF or (
        anfrage.get("action") == getattr(mt5, "TRADE_ACTION_DEAL", None) and not anfrage.get("position"))
    if AEGIS_MODUS == "aus" or not (handeln and oeffnet_position) or risiko.ist_notaus() or ist_attrappe():
        return ausfuehren()

    if AEGIS_MODUS == "beobachten":
        zeit = dt.datetime.now(dt.timezone.utc)      # Aegis urteilt ueber den Augenblick VOR der Order
        ergebnis = ausfuehren()                      # die Order: Aegis kann sie weder aufhalten noch aendern
        try:                                         # gefragt wird erst am Ende des Laufs (aegis_nachtragen)
            AEGIS_OFFEN.append((urteil_schreiben, dict(anfrage),
                                copy.deepcopy(aegis_signal) if aegis_signal else None, offene_symbole, zeit))
        except Exception:                            # noqa: BLE001  (eine Beobachtung darf den Lauf nie stoeren)
            pass
        return ergebnis

    # "sperren": Die Freigabe bleibt gehalten, bis die Order beim Broker ist (eine Freigabe, eine Order).
    def gesperrt(text: str) -> ab.Ausfuehrung:
        urteil_schreiben(None, text)
        symbol = anfrage.get("symbol")
        nummer = buch.absicht(symbol, aktion, modus="handeln", menge=anfrage.get("volume"),
                              kurs=anfrage.get("price"), stop=anfrage.get("sl"), grund=text)["auftrag_id"]
        buch.schreibe("ANTWORT", auftrag_id=nummer, symbol=symbol, aktion=aktion, klasse=ab.NICHT_GESENDET, text=text)
        return ab.Ausfuehrung(nummer, ab.NICHT_GESENDET, False, grund=text)

    with contextlib.ExitStack() as stapel:
        def zurueckgeben() -> Exception | None:
            """Die Verbindung zu Aegis schliessen. Ein Fehler dabei darf weder den Lauf abbrechen noch das
            Ergebnis einer Order verdraengen: Er kommt als Rueckgabe zurueck."""
            try:
                stapel.close()
            except (Exception, SystemExit, GeneratorExit) as fehler:   # noqa: BLE001
                return fehler
            return None

        try:
            from Aegis.execution import permit_order

            signal = copy.deepcopy(aegis_signal) if aegis_signal else None
            freigabe, sperre = stapel.enter_context(permit_order(mt5, signal, dict(anfrage), offene_symbole))
            freigabe = freigabe if isinstance(freigabe, str) and freigabe.strip() else None   # nur eine Kennung
            sperre = "" if freigabe else _ascii(sperre or "Aegis: keine Freigabe")
        except (Exception, SystemExit, GeneratorExit) as fehler:   # noqa: BLE001  (faellt Aegis aus: kein Kauf)
            zurueckgeben()
            return gesperrt(f"Aegis: Freigabepruefung nicht verfuegbar ({_ascii(type(fehler).__name__)})")
        if not freigabe:
            zurueckgeben()
            return gesperrt(sperre)
        urteil_schreiben(freigabe, "")
        ergebnis = ausfuehren()
        fehler = zurueckgeben()                      # die Order ist beim Broker, ihr Ergebnis bleibt
        if fehler is not None:
            urteil_schreiben(freigabe, "Aegis: Freigabe liess sich nicht abschliessen "
                                       f"({_ascii(type(fehler).__name__)})")
        return ergebnis


def positionstickets():
    """Ein konsistenter Schnappschuss der offenen eigenen Tickets."""
    alle = mt5.positions_get()
    if alle is None:
        fehler = mt5.last_error()
        if not isinstance(fehler, tuple) or not fehler or fehler[0] != 1:
            return None
        alle = ()
    return [p for p in alle if p.magic == MAGIC]


def eigene_positionen() -> dict | None:
    tickets = positionstickets()
    if tickets is None:
        return None
    offen = {p.symbol: p for p in tickets}
    if len(offen) != len(tickets):
        print("Mehrere eigene Tickets je Symbol. Bitte Positionen im Abendbericht pruefen.")
        return None
    return offen


def endzustand() -> dict | None:
    tickets = positionstickets()
    if tickets is None:
        return None
    gruppen = {}
    for p in tickets:
        gruppen.setdefault(p.symbol, []).append(p)
    stand = {}
    for symbol, gruppe in gruppen.items():
        menge = sum(float(p.volume) for p in gruppe)
        stand[symbol] = {"menge": menge, "einstieg": sum(p.volume * p.price_open for p in gruppe) / menge,
                         "stop": min(float(p.sl or 0) for p in gruppe)}
        if len(gruppe) > 1:
            stand[symbol].update(anzahl=len(gruppe), tickets=[
                {"ticket": p.ticket, "menge": p.volume, "stop": p.sl, "einstieg": p.price_open} for p in gruppe])
    return stand


# ---- Auftragsbuch und Abendbericht ------------------------------------------------
def freigabe_stand() -> dict:
    """Fuer den Kopf des Laufs: Von wann ist die Freigabe-Liste, aus welchem Prueflauf (Laufzettel, siehe
    laufzettel.py), und welche Regeln gibt sie mit welchen Einstellungen frei? Ob eine Freigabe heute noch
    gilt, entscheidet regel_entscheidungen."""
    try:
        freigabe = rg.freigabe_laden()
    except ValueError as fehler:
        return {"fehlt": True, "fehler": str(fehler)}
    if not freigabe:
        return {"fehlt": True}
    regeln = {name: r for name, r in sorted(freigabe.get("regeln", {}).items())
              if isinstance(r, dict) and r.get("freigegeben")}
    frei = {name: r.get("params") for name, r in regeln.items()}
    # Konnte eine Regel im letzten Prueflauf nicht neu geprueft werden, stammt ihr Eintrag aus einem frueheren
    frueher = {name: r.get("laufzettel") or "unbekannt" for name, r in regeln.items()
               if r.get("nicht_neu_geprueft_seit")
               or ("laufzettel" in r and r["laufzettel"] != freigabe.get("laufzettel"))}
    return {"geprueft_am": freigabe.get("geprueft_am"), "kuenstlich": bool(freigabe.get("kuenstlich")),
            "laufzettel": freigabe.get("laufzettel"), "freigegeben": list(frei), "einstellungen": frei,
            "aus_frueheren_laeufen": frueher}


def lauf_kopf(buch: ab.Auftragsbuch, modus: str, heute: dt.date, konto, risiko: RisikoManager) -> None:
    """Der erste Eintrag eines Laufs: alles, was man braucht, um ihn spaeter nachzuvollziehen.
    Keine Kontonummer, kein Servername."""
    hier = Path(__file__).parent
    buch.schreibe("LAUF", modus=modus, tag=str(heute), kuenstlich=KUENSTLICH, risiko_fassung=RISIKO_FASSUNG,
                  risiko_parameter=dict(FASSUNGEN[RISIKO_FASSUNG]),
                  code=ab.code_fingerabdruck(hier / name for name in CODE_DATEIEN), umgebung=ab.umgebung(),
                  konto={"demo": True, "waehrung": konto.currency, "equity": float(konto.equity)},
                  symbole=dict(SYMBOLE), freigabe=freigabe_stand(),
                  orderfehler_in_folge=risiko.orderfehler_in_folge)
    print(f"Lauf {buch.lauf_id}")


def lauf_ende(buch: ab.Auftragsbuch, risiko: RisikoManager, zustand_gespeichert: bool | None,
              abgebrochen: str | None = None) -> None:
    """Der letzte Eintrag eines Laufs: der Endzustand beim Broker, frisch nachgesehen. Danach der Bericht."""
    try:
        equity = float(mt5.account_info().equity)
    except Exception:                                # noqa: BLE001
        equity = None
    buch.schreibe("LAUF_ENDE", positionen=endzustand(), equity=equity,
                  orderfehler_in_folge=risiko.orderfehler_in_folge, kaufsperre=risiko.kaufsperre,
                  kaufsperre_grund=risiko.kaufsperre_grund,
                  kaufsperre_nicht_gespeichert=risiko.alarm_nicht_gespeichert or None,
                  notaus=risiko.ist_notaus(), notaus_grund=risiko.notaus_grund,
                  zustand_gespeichert=zustand_gespeichert, abgebrochen=abgebrochen,
                  auftragsbuch_luecken=len(buch.nicht_geschrieben), risiko_zeilen=list(risiko.protokoll))
    try:
        bericht = abendbericht.baue(buch.eintraege, buch.lauf_id)
        abendbericht.speichern(bericht, ORDNER)
        achtung = sum(f["stufe"] == "ACHTUNG" for f in bericht["auffaelligkeiten"])
        print(f"\nAbendbericht: {abendbericht.TEXT_DATEI} (Lauf {buch.lauf_id}, {achtung}x ACHTUNG). "
              "Ansehen:  python abendbericht.py")
    except Exception as e:                           # noqa: BLE001 - der Bericht darf den Lauf nie abbrechen
        print(f"\n  WARNUNG: Der Abendbericht konnte nicht geschrieben werden ({type(e).__name__}: {e}).")
    if buch.nicht_geschrieben:
        print(f"  WARNUNG: {ab.DATEI} liess sich nicht schreiben ({buch.nicht_geschrieben[0]}). "
              "Ist die Datei in einem anderen Programm offen? Bitte schliessen.")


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
    aegis_modus_pruefen()
    AEGIS_OFFEN.clear()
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
                           notaus_datei=ORDNER / "NOTAUS.txt", kaufsperre_datei=ORDNER / KAUFSPERRE_DATEI)
    pause_tage = risiko.e.sperre_nach_stop_tage      # None = Standard: gesperrt, bis die Regeln einmal "raus" sagten
    if FASSUNGEN[RISIKO_FASSUNG]:
        print(f'Risiko-Schicht: Fassung "{RISIKO_FASSUNG}" ist eingeschaltet ('
              + ", ".join(f"{k}={wert}" for k, wert in sorted(FASSUNGEN[RISIKO_FASSUNG].items())) + ")")
    z = zustand_laden(risiko)
    ausgestoppt = set(z.get("ausgestoppt", []))
    gestoppt_am = gestoppt_am_lesen(z, ausgestoppt, heute)
    risiko.update(heute, konto.equity)
    buch = ab.Auftragsbuch(ORDNER / ab.DATEI)
    lauf_kopf(buch, "handeln" if handeln else ab.TROCKENLAUF, heute, konto, risiko)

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
        lauf_ende(buch, risiko, None, abgebrochen="MT5 nennt die offenen Positionen nicht")
        mt5.shutdown()
        return []

    # Wiederanlauf: Absichten frueherer Laeufe ohne Abschluss ZUERST klaeren, dann erst Neues senden.
    # (Absturz mitten im Lauf, oder die Antwort des Brokers ging verloren.)
    offene_risiken = set(meine) - set(infos)
    try:
        alte, _unlesbar = ab.lese(buch.datei)
        if _unlesbar:
            offene_risiken.update(SYMBOLE)
    except OSError as fehler:
        alte = []
        offene_risiken.update(SYMBOLE)
        print(f"  WARNUNG: {ab.DATEI} laesst sich nicht lesen ({type(fehler).__name__}). Offene Auftraege "
              "frueherer Laeufe koennen heute nicht geklaert werden.")
    selbst_geschlossen, vorsicht = set(), set()
    if handeln:
        for g in ab.wiederanlauf(mt5, buch, alte, MAGIC, toleranz={s_: i.point / 2 for s_, i in infos.items()}):
            print(f"  WIEDERANLAUF {g['symbol']} {g['aktion']} (Auftrag {g['auftrag_id']}): {g['hinweis']}.")
            if g["folge"] == "unklar":
                offene_risiken.add(g["symbol"])
            if g["folge"] == "geschlossen":
                selbst_geschlossen.add(g["symbol"])
            elif g["folge"] == "vermutlich_stop":
                vorsicht.add(g["symbol"])
    elif ab.ungeklaert(alte):
        print(f"  HINWEIS: {len(ab.ungeklaert(alte))} Auftrag/Auftraege frueherer Laeufe sind ohne Abschluss. "
              "Der naechste Lauf mit --handeln klaert sie zuerst.")

    # Wurde seit gestern etwas ausgestoppt? (war offen, ist jetzt weg, ohne dass wir schlossen)
    for s in z.get("offen", []):
        if s not in meine and s not in selbst_geschlossen:
            ausgestoppt.add(s)
            gestoppt_am[s] = heute                   # ab heute Abend zaehlt die Pause (nur mit fester Dauer wichtig)
    for s in sorted(vorsicht - set(meine) - ausgestoppt):
        ausgestoppt.add(s)                           # gekauft und schon wieder weg, oder nicht zu klaeren
        gestoppt_am[s] = heute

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
    buch.schreibe("REGELN", entschieden=sorted({r for e_ in entscheidungen.values() for r in e_.regeln}),
                  schatten=sum(1 for z_ in stimmen if not z_["freigegeben"] and z_["gewicht"] is not None),
                  stimmen=len(stimmen))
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

    if handeln:
        genutzt = [r for e_ in entscheidungen.values() for r in e_.regeln]
        nur_sma = bool(genutzt) and all(r.startswith("SMA 200") for r in genutzt)
        try:
            equity = konto_lesen().loc[:pd.Timestamp(heute)].copy()
            equity.loc[pd.Timestamp(heute)] = float(konto.equity)
        except (ValueError, OSError) as fehler:
            equity = None
            buch.schreibe("PRUEFUNG", name="verfall", status="fehler", text=str(fehler))
        if equity is None:
            print("\n20: Verfalls-Check heute uebersprungen (paper_konto.csv nicht lesbar).")
        elif nur_sma:
            mit_regel = {s: k for s, k in kerzen.items() if entscheidungen.get(s) and entscheidungen[s].regeln}
            pruefung = verfall_check(equity, mit_regel, risiko)
            if pruefung["status"] != "zu_frueh":             # die ersten 60 Abende steht nichts im Auftragsbuch
                buch.schreibe("PRUEFUNG", name="verfall", **pruefung)
        else:
            print("\n20: Verfalls-Check vergleicht bisher nur mit dem SMA-200-Backtest; "
                  "fuer andere freigegebene Regeln folgt er spaeter.")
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
                menge, alter_stop = p.volume, p.sl
                anfrage = dict(action=mt5.TRADE_ACTION_DEAL, symbol=s, volume=menge,
                               type=mt5.ORDER_TYPE_SELL, position=p.ticket, price=tick.bid,
                               deviation=MAX_ABWEICHUNG_PUNKTE, magic=MAGIC, comment="Regeln raus",
                               type_time=mt5.ORDER_TIME_GTC, type_filling=fuellart(info))
                zeile = {"zeit": zeit, "symbol": s, "aktion": "SCHLIESSEN", "lots": menge,
                         "kurs": tick.bid, "stop": "", "info": e.text}
                erg = senden(anfrage, handeln, risiko, buch, ab.SCHLIESSEN, e.text, tick, info.point / 2)
                status[s] = f"{lage} -> Position wird geschlossen"
                if erg.wirksam and erg.menge >= menge - 1e-9:
                    # Selbst verkauft: nicht mehr offen. Sonst hielte der naechste Lauf die fehlende
                    # Position fuer einen Stop und wuerde den Wiedereinstieg sperren.
                    del meine[s]
                    positionen.pop(s, None)
                    ausgefuehrt.append(f"Verkauf {s}")
                    if erg.kurs:
                        zeile["kurs"] = erg.kurs     # der Kurs, zu dem wirklich verkauft wurde
                    if erg.grund:                    # z. B. die Antwort fehlte, der Broker zeigt den Verkauf aber
                        zeile["info"] = f"{erg.grund}; {zeile['info']}"
                    merken()
                elif erg.wirksam:
                    # Nur ein Teil ist verkauft: Die Position bleibt offen, der naechste Lauf schliesst den Rest
                    zeile.update(lots=erg.menge, info=f"{erg.grund or 'nur teilweise verkauft'}; {zeile['info']}")
                    status[s] = (f"{lage} -> nur {erg.menge} von {menge} Lot geschlossen, der Rest bleibt offen"
                                 + (f", Stop {alter_stop} liegt beim Broker" if alter_stop else " und hat KEINEN Stop"))
                elif erg.grund:
                    zeile = nicht_ausgefuehrt(zeile, erg.grund)
                    status[s] = (f"{lage} -> Schliessen NICHT ausgefuehrt ({erg.grund}), Position bleibt offen"
                                 + (f", Stop {alter_stop} liegt beim Broker" if alter_stop else " und hat KEINEN Stop"))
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
                alter_stop = p.sl
                erg = senden(anfrage, handeln, risiko, buch, zeile["aktion"], zeile["info"], tick, info.point / 2)
                status[s] = (f"{lage} -> Position halten, fehlenden Stop gesetzt" if fehlte
                             else f"{lage} -> Position halten, Stop nachziehen")
                if not erg.wirksam and erg.grund:
                    # Nicht so tun, als laege der Stop: Eine Position ohne Stop ist das, was nie sein soll
                    zeile = nicht_ausgefuehrt(zeile, erg.grund)
                    status[s] = (f"{lage} -> Position halten, Stop NICHT gesetzt ({erg.grund}). "
                                 + (f"Der bisherige Stop {alter_stop} bleibt." if alter_stop else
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

        if offene_risiken:
            status[s] = "Kein Einstieg: offenes Risiko oder unvollstaendiges Auftragsbuch"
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
        # Aegis bekommt die Stimme der Regel nur, wenn genau EINE Regel diesen Kauf ausloest
        aegis_stimmen = [z_ for z_ in stimmen if z_["mt5"] == s and z_["regel"] in e.regeln]
        aegis_signal = aegis_stimmen[0] if len(aegis_stimmen) == 1 and len(e.regeln) == 1 else None
        erg = senden(anfrage, handeln, risiko, buch, ab.KAUF, "; ".join(ent.gruende), tick, info.point / 2,
                     aegis_signal=aegis_signal, offene_symbole=len(meine))
        if not erg.wirksam and erg.grund:            # nichts gekauft: So steht es dann auch im Protokoll
            zeile = nicht_ausgefuehrt(zeile, erg.grund)
            status[s] = f"{lage} -> KAUF NICHT ausgefuehrt ({erg.grund})"
        elif erg.wirksam:
            # Ins Protokoll kommt, was der Broker wirklich ausgefuehrt hat: Menge und Kurs
            gekauft, fill = erg.menge or lots, erg.kurs or preis
            zeile.update(lots=gekauft, kurs=fill)
            if erg.grund:                            # z. B. nur ein Teil ausgefuehrt, oder die Antwort fehlte
                zeile["info"] = "; ".join(t for t in (erg.grund, str(zeile["info"])) if t)
                status[s] = f"{lage} -> KAUF {gekauft} Lot, Stop {stop} ({erg.grund})"
        aktionen.append(zeile)
        if erg.wirksam:
            risiko.pruefe_fill(Order(s, +1, preis), fill, orderfehler=True)       # 7 Slippage-Kontrolle
            positionen[s] = Position(s, gekauft, fill * w, stop * w, SYMBOLE[s], STRATEGIE)
            meine[s] = True
            ausgefuehrt.append(f"Kauf {s}")
            merken()
            if erg.stop_fehlt:
                # Gekauft, aber der Stop liegt nicht beim Broker: sofort setzen, nicht erst morgen Abend
                lesbar, neu = ab.position_lesen(mt5, s, MAGIC)
                zeile = {"zeit": zeit, "symbol": s, "aktion": "STOP SETZEN", "lots": gekauft, "kurs": fill,
                         "stop": stop, "info": "Stop fehlte nach dem Kauf"}
                if lesbar and neu is not None:
                    nach = dict(action=mt5.TRADE_ACTION_SLTP, symbol=s, position=neu.ticket, sl=stop,
                                tp=getattr(neu, "tp", 0.0), magic=MAGIC)
                    erg2 = senden(nach, handeln, risiko, buch, ab.STOP_SETZEN, zeile["info"], tick, info.point / 2)
                    gesetzt, warum = bool(erg2.wirksam), erg2.grund
                else:
                    gesetzt, warum = False, "die Position ist beim Broker nicht zu sehen"
                if gesetzt:
                    status[s] = (f"{lage} -> KAUF {gekauft} Lot. Der Stop fehlte beim Broker und wurde sofort "
                                 f"gesetzt: {stop}")
                else:
                    zeile = nicht_ausgefuehrt(zeile, warum)
                    status[s] = (f"{lage} -> KAUF {gekauft} Lot. ACHTUNG: Die Position hat KEINEN Stop beim Broker "
                                 f"({warum}). Bitte in MT5 selbst einen setzen.")
                aktionen.append(zeile)
            ziel = (pd.Timestamp(heute) + pd.offsets.BDay(VORHERSAGE_TAGE)).date()
            try:                                     # die Vorhersage darf den Lauf nach einem Kauf nie abbrechen
                gedaechtnis.speichern(STRATEGIE, s, close.index[-1], kurs, ziel, +1,
                                      kommentar=f"Einstieg Paper, Stop {stop}, Regeln: {' + '.join(e.regeln)}")
            except Exception as fehler:              # noqa: BLE001 - z. B. vorhersagen.csv in Excel offen
                print(f"  WARNUNG: Die Vorhersage zu {s} konnte nicht gespeichert werden "
                      f"({type(fehler).__name__}: {fehler}). Der Kauf ist ausgefuehrt und gemerkt.")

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
    if risiko.kaufsperre:
        kaufsperre_zeigen(risiko, risiko.ist_notaus())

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
        mitschreiben(KONTO_DATEI, lambda: konto_merken(heute, mt5.account_info().equity))
        neu = mitschreiben("vorhersagen.csv", lambda: gedaechtnis.auswerten({s: k["Close"]
                                                                               for s, k in kerzen.items()}))
        if neu:
            print(f"\n18: {neu} Vorhersage(n) ausgewertet: {gedaechtnis.statistik()}")
    aegis_nachtragen()                               # alle Orders sind beim Broker, der Zustand ist gespeichert
    # Auftragsbuch: je Symbol der Datenstand und das Ergebnis, dann der Endzustand beim Broker und der Bericht
    for s_ in SYMBOLE:
        k_, e_ = kerzen.get(s_), entscheidungen.get(s_)
        buch.schreibe("SYMBOL", symbol=s_, status=status.get(s_),
                      letzte_kerze=str(k_.index[-1].date()) if k_ is not None else None,
                      kerzen=len(k_) if k_ is not None else 0,
                      schluss=float(k_["Close"].iloc[-1]) if k_ is not None else None,
                      regeln=e_.text if e_ else None, investiert=e_.investiert if e_ else None,
                      regel_namen=list(e_.regeln) if e_ else [])
    lauf_ende(buch, risiko, (not ungemerkt) if handeln else None)
    mt5.shutdown()
    return aktionen


def kaufsperre_zeigen(risiko: RisikoManager, notaus: bool = False) -> None:
    """Am Ende des Laufs: Welche Kaufsperre gilt, warum, und wie man sie aufhebt. Gilt zugleich der Notaus,
    sagt sie, dass sie bleibt, wenn NOTAUS.txt geloescht wird."""
    if notaus:
        print(f"\n  Ausserdem gilt die KAUFSPERRE: {risiko.kaufsperre_grund}.")
        print("  Sie bleibt, wenn du NOTAUS.txt loeschst: Dann wird weiter nichts Neues gekauft, Schliessen und Stops")
        print("  setzen gehen wieder.")
    else:
        print(f"\n  KAUFSPERRE: {risiko.kaufsperre_grund}. Es wird nichts Neues gekauft.")
        print("  Schliessen und Stops setzen geht weiter.")
    if risiko.ist_alarm_sperre():
        if risiko.alarm_nicht_gespeichert and not (ORDNER / KAUFSPERRE_DATEI).exists():
            print(f"  ACHTUNG: {KAUFSPERRE_DATEI} liess sich nicht schreiben ({risiko.alarm_nicht_gespeichert}).")
            print(f"  Die Sperre gilt nur in diesem Lauf. Bitte {KAUFSPERRE_DATEI} selbst im Ordner anlegen.")
        else:
            print(f"  Entsperren: die Datei {KAUFSPERRE_DATEI} loeschen, erst wenn du den Grund kennst.")
    if risiko.orderfehler_sperre:
        print("  Die Sperre nach Orderfehlern endet mit der naechsten ausgefuehrten und bestaetigten Order,")
        print("  oder von Hand, wenn du den Grund kennst:")
        print("    python paper_trading_mt5.py --orderfehler-zuruecksetzen")


def verfall_check(equity: pd.Series, kerzen: dict, risiko: RisikoManager) -> dict:
    """20: Laeuft Paper schlechter als der Backtest auf denselben MT5-Daten?
    Rueckgabe: status und text fuer das Auftragsbuch. Ein Fehler in der Rechnung bricht den Abendlauf nicht
    ab: Er steht als status "fehler" im Ergebnis, und der Lauf schreibt danach sein Ende wie immer.
    Ein echter Alarm ('abschalten') loest die Kaufsperre aus (KAUFSPERRE.txt): ab dem naechsten Lauf wird nichts
    Neues gekauft, Schliessen und Stops gehen weiter. Laesst sich KAUFSPERRE.txt nicht schreiben, bleibt der
    Status "abschalten": Die Sperre gilt dann nur in diesem Lauf. Lag unter dem Namen schon etwas (alte
    gesperrte Datei, Ordner), bleibt das liegen und sperrt weiter. Beides steht im Text und im Abendbericht."""
    try:
        r = equity.pct_change().dropna()
        if len(r) < 60 or not kerzen:
            print(f"\n20: Verfalls-Check ab 60 Paper-Tagen (bisher {len(r)}).")
            return {"status": "zu_frueh", "text": f"ab 60 Paper-Tagen (bisher {len(r)})", "paper_tage": len(r)}
        daten = {s: k[["Open", "High", "Low", "Close"]] for s, k in kerzen.items()}
        bt = v.simuliere(daten, v.sma_strategie(daten, {"sma": SMA_TAGE})).renditen.iloc[SMA_TAGE:]
        ergebnis = v.verfall_pruefen(r, bt)
    except Exception as e:                                   # noqa: BLE001
        print(f"\n20: Verfalls-Check heute nicht moeglich ({type(e).__name__}: {e}). Der Lauf geht weiter.")
        return {"status": "fehler", "text": f"{type(e).__name__}: {e}"}
    print(f"\n20: {ergebnis}")
    eintrag = {"status": ergebnis.status, "text": "; ".join(ergebnis.gruende) or "keine Auffaelligkeit",
               "paper_tage": len(r), "vorlage_tage": len(bt)}
    if ergebnis.status != "abschalten":
        return eintrag
    fehler = ""
    try:                                     # getrennt von der Rechnung: Der Check hat gerechnet, was er fand, gilt
        risiko.alarm_nicht_gespeichert = ""
        v.verfall_an_risiko_melden(ergebnis, risiko)
        fehler = risiko.alarm_nicht_gespeichert               # KAUFSPERRE.txt liess sich nicht schreiben
    except Exception as e:                                   # noqa: BLE001 - lieber melden als abbrechen
        fehler = f"{type(e).__name__}: {e}"
        risiko.alarm_sperre, risiko.alarm_grund = True, "Strategy Decay: " + "; ".join(ergebnis.gruende)
    if not fehler:
        print(f"  KAUFSPERRE ausgeloest ({KAUFSPERRE_DATEI}): Ab jetzt wird nichts Neues gekauft. Schliessen und "
              "Stops gehen weiter.")
        print(f"  Entsperren: die Datei {KAUFSPERRE_DATEI} loeschen, erst wenn du den Grund kennst.")
        eintrag["text"] += f"; Kaufsperre ausgeloest ({KAUFSPERRE_DATEI})"
        return eintrag
    # Dieselbe Frage wie beim Start jedes Laufs (RisikoManager): Liegt dort etwas, sperrt es weiter
    if (ORDNER / KAUFSPERRE_DATEI).exists():
        hinweis = (f"{KAUFSPERRE_DATEI} liess sich nicht schreiben ({fehler}). Was unter dem Namen schon liegt, "
                   "bleibt und sperrt auch die naechsten Laeufe, nur der neue Grund steht nicht darin")
    else:
        hinweis = (f"{KAUFSPERRE_DATEI} liess sich nicht schreiben ({fehler}). Die Kaufsperre gilt nur in diesem "
                   f"Lauf und ist morgen nicht mehr da. Bitte {KAUFSPERRE_DATEI} selbst anlegen")
    print(f"  ACHTUNG: {hinweis}.")
    eintrag.update(text=f"{eintrag['text']}; {hinweis}", kaufsperre_nicht_gespeichert=True)
    return eintrag


def orderfehler_zuruecksetzen() -> None:
    """Die Serie der Orderfehler auf 0 stellen und damit die Kaufsperre nach Orderfehlern aufheben. Nur von Hand,
    und erst, wenn der Grund der Fehler bekannt ist. Braucht kein MetaTrader. Eine Kaufsperre aus einem Alarm
    (KAUFSPERRE.txt) und der Notaus (NOTAUS.txt) bleiben: Sie enden nur, wenn du die Datei loeschst."""
    if not ZUSTAND.exists():
        print(f"{ZUSTAND.name} gibt es noch nicht. Es ist nichts zurueckzusetzen.")
        return
    try:
        z = json.loads(ZUSTAND.read_text(encoding="utf-8"))
        if not isinstance(z, dict):
            raise ValueError("nicht die erwartete Form")
    except (OSError, ValueError) as fehler:
        raise SystemExit(f"{ZUSTAND.name} laesst sich nicht lesen ({type(fehler).__name__}). Es wurde nichts "
                         "geaendert.") from fehler
    alt = z.get("orderfehler_in_folge", 0)
    z["orderfehler_in_folge"] = 0
    v.schreibe_sicher(ZUSTAND, json.dumps(z, indent=2))
    print(f"Orderfehler in Folge: {alt} -> 0. Die Kaufsperre nach Orderfehlern ist damit aufgehoben.")
    if (ORDNER / KAUFSPERRE_DATEI).exists():
        print(f"ACHTUNG: {KAUFSPERRE_DATEI} liegt noch im Ordner. Diese Kaufsperre aus einem Alarm gilt weiter: Es wird "
              "nichts Neues gekauft, bis du die Datei loeschst. Den Grund nennt die Datei.")
    if (ORDNER / "NOTAUS.txt").exists():
        print("ACHTUNG: NOTAUS.txt liegt noch im Ordner. Der Notaus gilt weiter: Es wird nichts gesendet, bis du die "
              "Datei loeschst.")


def probeorder(symbol: str) -> bool:
    """Probe gegen den Broker, nur von Hand gestartet: die kleinste Menge kaufen (mit Stop), den Stop einmal
    aendern, die Position wieder schliessen. Jeder der drei Schritte laeuft durch das Auftragsbuch. So zeigt
    sich am Demokonto, ob Antwort und Abgleich des Brokers so aussehen, wie Argos es erwartet (bisher ist das
    nur gegen einen nachgebauten Broker geprueft). Keine Regel loest das aus. Der Zustand des Abendlaufs
    (paper_zustand.json) und seine Serie der Orderfehler bleiben unberuehrt. Liegt KAUFSPERRE.txt im Ordner,
    bricht die Probe vor dem Kauf ab und sendet nichts. Den Notaus prueft das Risiko-Modul bei jeder Order.
    Rueckgabe: True, wenn alle drei Schritte ausgefuehrt und bestaetigt sind."""
    if symbol not in SYMBOLE:
        print(f"Bitte ein Symbol aus der Liste nennen: {', '.join(SYMBOLE)}. "
              f"Beispiel:  python paper_trading_mt5.py --probeorder {next(iter(SYMBOLE))}")
        return False
    aegis_modus_pruefen()
    AEGIS_OFFEN.clear()
    konto = verbinden()
    heute = dt.date.today()
    risiko = RisikoManager(RisikoEinstellungen(ganze_stuecke=False, **FASSUNGEN[RISIKO_FASSUNG]),
                           notaus_datei=ORDNER / "NOTAUS.txt", kaufsperre_datei=ORDNER / KAUFSPERRE_DATEI)
    buch = ab.Auftragsbuch(ORDNER / ab.DATEI)
    lauf_kopf(buch, "probeorder", heute, konto, risiko)
    print(f"PROBEORDER {symbol} auf dem Demokonto: kleinste Menge kaufen, Stop aendern, schliessen.")
    k, info, tick = tageskerzen(symbol), mt5.symbol_info(symbol), mt5.symbol_info_tick(symbol)
    lesbar, schon_da = ab.position_lesen(mt5, symbol, MAGIC)
    grund = (f"die Kaufsperre gilt ({risiko.alarm_grund}), die Probe kauft nicht. Erst {KAUFSPERRE_DATEI} "
             "loeschen, wenn du den Grund kennst" if risiko.ist_alarm_sperre()
             else "keine Kursdaten" if k is None or info is None or tick is None or len(k) < risiko.e.atr_tage + 2
             else "der Broker nennt die Positionen nicht" if not lesbar
             else f"es gibt schon eine Position von Argos in {symbol}, die Probe fasst sie nicht an"
             if schon_da is not None else "")
    schritte = []
    if grund:
        print(f"  Abbruch, es wurde nichts gesendet: {grund}.")
    else:
        a = atr(k["High"], k["Low"], k["Close"], risiko.e.atr_tage).iloc[-1]
        preis = round(tick.ask, info.digits)
        stop = round(risiko.stop_kurs(preis, a), info.digits)
        halb = info.point / 2
        kauf = dict(action=mt5.TRADE_ACTION_DEAL, symbol=symbol, volume=info.volume_min, type=mt5.ORDER_TYPE_BUY,
                    price=preis, sl=stop, deviation=MAX_ABWEICHUNG_PUNKTE, magic=MAGIC, comment="Argos Probe",
                    type_time=mt5.ORDER_TIME_GTC, type_filling=fuellart(info))
        erg = senden(kauf, True, risiko, buch, ab.KAUF, "Probeorder", tick, halb)
        schritte.append((ab.KAUF, erg))
        lesbar, p = ab.position_lesen(mt5, symbol, MAGIC)
        if erg.wirksam and lesbar and p is not None:
            stop2 = round(stop - 10 * info.point, info.digits)     # ein kleines Stueck weiter weg vom Kurs
            aendern = dict(action=mt5.TRADE_ACTION_SLTP, symbol=symbol, position=p.ticket, sl=stop2,
                           tp=getattr(p, "tp", 0.0), magic=MAGIC)
            schritte.append((ab.STOP_NACHZIEHEN, senden(aendern, True, risiko, buch, ab.STOP_NACHZIEHEN,
                                                        "Probeorder: Stop aendern", tick, halb)))
            tick = mt5.symbol_info_tick(symbol) or tick
            zu = dict(action=mt5.TRADE_ACTION_DEAL, symbol=symbol, volume=p.volume, type=mt5.ORDER_TYPE_SELL,
                      position=p.ticket, price=tick.bid, deviation=MAX_ABWEICHUNG_PUNKTE, magic=MAGIC,
                      comment="Argos Probe", type_time=mt5.ORDER_TIME_GTC, type_filling=fuellart(info))
            schritte.append((ab.SCHLIESSEN, senden(zu, True, risiko, buch, ab.SCHLIESSEN, "Probeorder: schliessen",
                                                   tick, halb)))
    for aktion, erg in schritte:
        print(f"  {aktion:<16} Antwort: {erg.klasse:<14} Abgleich: {erg.abgleich or '-':<26} "
              + (erg.grund or ("wirksam" if erg.wirksam else "")))
    gut = len(schritte) == 3 and all(e.wirksam and e.abgleich == ab.BESTAETIGT for _, e in schritte)
    lesbar, rest = ab.position_lesen(mt5, symbol, MAGIC)
    if rest is not None:
        print(f"  ACHTUNG: In {symbol} ist noch eine Position von Argos offen ({rest.volume} Lot, Stop "
              f"{rest.sl or 'KEINER'}). Bitte in MT5 ansehen und selbst schliessen.")
    aegis_nachtragen()
    bestaetigt = sum(bool(e.wirksam and e.abgleich == ab.BESTAETIGT) for _, e in schritte)
    buch.schreibe("SYMBOL", symbol=symbol,
                  status=(f"Probeorder abgebrochen: {grund}" if grund
                          else f"Probeorder: {bestaetigt} von 3 Schritten ausgefuehrt und bestaetigt"),
                  letzte_kerze=str(k.index[-1].date()) if k is not None and len(k) else None,
                  kerzen=len(k) if k is not None else 0,
                  schluss=float(k["Close"].iloc[-1]) if k is not None and len(k) else None)
    lauf_ende(buch, risiko, None, abgebrochen=grund or None)
    for zeile in risiko.protokoll:
        print("  Risiko:", zeile)
    print("  ERGEBNIS: " + ("alle drei Schritte ausgefuehrt und beim Broker bestaetigt." if gut else
                            "nicht alles bestaetigt. Der Abendbericht zeigt die Einzelheiten."))
    mt5.shutdown()
    return gut


def main():
    if "--symbole" in sys.argv:
        i = sys.argv.index("--symbole")
        symbole_suchen(sys.argv[i + 1] if len(sys.argv) > i + 1 else "")
    elif "--orderfehler-zuruecksetzen" in sys.argv:
        orderfehler_zuruecksetzen()
    elif "--probeorder" in sys.argv:
        i = sys.argv.index("--probeorder")
        sys.exit(0 if probeorder(sys.argv[i + 1] if len(sys.argv) > i + 1 else "") else 1)
    else:
        tageslauf(handeln="--handeln" in sys.argv)


if __name__ == "__main__":
    from lauf_sperre import exklusiver_lauf
    with exklusiver_lauf(ORDNER / "paper_lauf.lock"):
        main()
