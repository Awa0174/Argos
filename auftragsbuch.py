"""
Auftragsbuch: Was wollte Argos beim Broker, was hat der Broker geantwortet, was ist danach wirklich da?
=====================================================================================================
Fahrplan vom 21.11.2026, Verbesserung 1 (Brokerabgleich).

Jeder Abendlauf bekommt eine Lauf-ID, jede Order eine Auftrags-ID. Zu jeder Order stehen bis zu drei
Eintraege in paper_auftraege.jsonl (eine Zeile je Eintrag, die Datei waechst nur, sie wird nie umgeschrieben):

  ABSICHT   steht in der Datei, BEVOR die Order an den Broker geht: Aktion, Menge, Kurs, Stop, Grund und der
            Geld- und Briefkurs dieses Augenblicks.
  ANTWORT   was der Broker geantwortet hat, in eine Klasse sortiert (siehe unten).
  ABGLEICH  was die Position beim Broker danach zeigt: Menge, Einstiegskurs, Stop.

Warum drei Schritte? Eine Order kann beim Broker ankommen, waehrend die Antwort verloren geht. Wer dann einfach
noch einmal sendet, kauft doppelt. Wer es vergisst, haelt eine Position, von der er nichts weiss. Deshalb: erst
aufschreiben, dann senden, dann beim Broker nachsehen. Bleibt eine ABSICHT ohne Abschluss zurueck (Absturz mitten
im Lauf, Antwort verloren), klaert der naechste Lauf sie ZUERST (Eintrag WIEDERANLAUF) und sendet erst danach
etwas Neues.

Die Klassen einer Antwort:
  ausgefuehrt      Der Broker meldet: erledigt.
  teilweise        Der Broker hat nur einen Teil der Menge ausgefuehrt.
  abgelehnt        Der Broker hat klar Nein gesagt (mit Code und Text).
  keine_antwort    Keine oder keine eindeutige Antwort (nichts zurueckgekommen, Fehler, Zeit abgelaufen).
                   Ob die Order beim Broker angekommen ist, weiss man dann nur durch Nachsehen.
  nicht_gesendet   Es ging nichts hinaus (NOTAUS, oder das Auftragsbuch liess sich vor einem Kauf nicht schreiben).
  trockenlauf      Der Lauf zeigt nur, was er tun wuerde.

Die Ergebnisse eines Abgleichs:
  bestaetigt                 Der Broker zeigt, was die Antwort sagt.
  abweichung                 Der Broker zeigt etwas anderes (z. B. Position da, aber kein Stop).
  nachtraeglich_ausgefuehrt  Die Antwort fehlte, aber beim Broker ist die Order wirksam geworden.
  nicht_ausgefuehrt          Die Antwort fehlte, und beim Broker hat sich nichts geaendert.
  nicht_pruefbar             Der Broker nennt die Positionen gerade nicht.

In dieser Datei steht nie eine Kontonummer, kein Servername und kein Schluessel.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import platform
from dataclasses import dataclass
from pathlib import Path

DATEI = "paper_auftraege.jsonl"

AUSGEFUEHRT, TEILWEISE, ABGELEHNT, KEINE_ANTWORT, NICHT_GESENDET, TROCKENLAUF = (
    "ausgefuehrt", "teilweise", "abgelehnt", "keine_antwort", "nicht_gesendet", "trockenlauf")
BESTAETIGT, ABWEICHUNG, NACHTRAEGLICH, NICHT_AUSGEFUEHRT, NICHT_PRUEFBAR = (
    "bestaetigt", "abweichung", "nachtraeglich_ausgefuehrt", "nicht_ausgefuehrt", "nicht_pruefbar")

KAUF, SCHLIESSEN, STOP_SETZEN, STOP_NACHZIEHEN = "KAUF", "SCHLIESSEN", "STOP SETZEN", "STOP NACHZIEHEN"
STOP_AKTIONEN = (STOP_SETZEN, STOP_NACHZIEHEN)

# Rueckgabecodes von MetaTrader 5 (order_send). Die Zahlen stehen hier fest, damit die Einordnung auch mit dem
# nachgebauten Broker der Tests gilt.
CODE_FERTIG, CODE_TEILWEISE = 10009, 10010
CODES_UNKLAR = {10008: "Order angenommen, aber noch nicht ausgefuehrt",
                10011: "Fehler bei der Verarbeitung",
                10012: "Zeit abgelaufen",
                10031: "keine Verbindung zum Handelsserver"}

NOTAUS_TEXT = "NOTAUS aktiv, es wird nichts gesendet"
OHNE_ANTWORT_TEXT = "Senden gescheitert, siehe Risiko-Zeilen"


# ---- Kennungen ----------------------------------------------------------------
def lauf_id_neu(jetzt: dt.datetime | None = None, vorsatz: str = "L") -> str:
    """Lauf-ID: Zeit des Starts (UTC) und vier zufaellige Zeichen, z. B. L261121-213005-a1b2.
    vorsatz: L = Abendlauf, P = Prueflauf (laufzettel.py)."""
    jetzt = jetzt or dt.datetime.now(dt.timezone.utc)
    return f"{vorsatz}{jetzt:%y%m%d-%H%M%S}-{os.urandom(2).hex()}"


def code_fingerabdruck(dateien) -> dict[str, str]:
    """Kurzer Fingerabdruck (SHA-256, 12 Zeichen) je Programmdatei: Welche Fassung des Codes lief an dem Abend?
    Auf dem Laptop gibt es kein Git, deshalb wird der Inhalt der Dateien selbst gemessen."""
    abdruck = {}
    for datei in dateien:
        datei = Path(datei)
        try:
            abdruck[datei.name] = hashlib.sha256(datei.read_bytes()).hexdigest()[:12]
        except OSError:
            abdruck[datei.name] = "nicht lesbar"
    return abdruck


def umgebung() -> dict[str, str]:
    """Python und die wichtigsten Pakete, mit denen der Lauf gerechnet hat."""
    import numpy
    import pandas
    return {"python": platform.python_version(), "pandas": pandas.__version__, "numpy": numpy.__version__}


def _json(wert):
    """Zahlen von numpy und Datumswerte in etwas verwandeln, das JSON kennt."""
    if hasattr(wert, "item"):
        return wert.item()
    return str(wert)


# ---- Die Datei ----------------------------------------------------------------
class Auftragsbuch:
    """Schreibt die Eintraege eines Laufs. datei=None: nur im Speicher (Trockenlauf)."""

    def __init__(self, datei: str | Path | None, lauf_id: str | None = None, uhr=None):
        self.datei = Path(datei) if datei is not None else None
        self.lauf_id = lauf_id or lauf_id_neu()
        self.uhr = uhr or (lambda: dt.datetime.now(dt.timezone.utc))
        self.eintraege: list[dict] = []
        self.nummer = 0
        self.nicht_geschrieben: list[str] = []       # Fehlertexte, wenn die Datei sich nicht schreiben liess

    def schreibe(self, art: str, **felder) -> dict:
        """Einen Eintrag festhalten. Er ist auf der Platte, wenn die Funktion zurueckkehrt (fsync).
        Laesst sich die Datei nicht schreiben, bleibt der Eintrag im Speicher und der Fehler wird gemerkt."""
        eintrag = {"art": art, "lauf_id": self.lauf_id, "nr": len(self.eintraege) + 1,
                   "zeit": self.uhr().isoformat(timespec="seconds"), **felder}
        self.eintraege.append(eintrag)
        if self.datei is not None:
            zeile = json.dumps(eintrag, ensure_ascii=False, default=_json) + "\n"
            try:
                anfang = ""
                if self.datei.exists() and self.datei.stat().st_size > 0:
                    with self.datei.open("rb") as f:     # endet die Datei mitten in einer Zeile (Abbruch)?
                        f.seek(-1, os.SEEK_END)
                        if f.read(1) != b"\n":
                            anfang = "\n"
                with self.datei.open("ab") as f:
                    f.write((anfang + zeile).encode("utf-8"))
                    f.flush()
                    os.fsync(f.fileno())
            except OSError as fehler:
                self.nicht_geschrieben.append(f"{type(fehler).__name__}: {fehler}")
                eintrag["_nicht_geschrieben"] = True
        return eintrag

    def absicht(self, symbol: str, aktion: str, **felder) -> dict:
        self.nummer += 1
        return self.schreibe("ABSICHT", auftrag_id=f"{self.lauf_id}-{self.nummer}", symbol=symbol, aktion=aktion,
                             **felder)


def lese(datei: str | Path) -> tuple[list[dict], int]:
    """Alle Eintraege einer Auftragsbuch-Datei. Rueckgabe (Eintraege, Zahl der unlesbaren Zeilen).
    Eine halbe letzte Zeile (Abbruch waehrend des Schreibens) zaehlt als unlesbar und geht nicht verloren:
    Der naechste Eintrag beginnt in einer neuen Zeile."""
    datei = Path(datei)
    if not datei.exists():
        return [], 0
    eintraege, kaputt = [], 0
    for zeile in datei.read_text(encoding="utf-8", errors="replace").splitlines():
        if not zeile.strip():
            continue
        try:
            eintrag = json.loads(zeile)
            if not isinstance(eintrag, dict) or "art" not in eintrag:
                raise ValueError("kein Eintrag")
            eintraege.append(eintrag)
        except ValueError:
            kaputt += 1
    return eintraege, kaputt


def ungeklaert(eintraege: list[dict]) -> list[dict]:
    """Die Absichten, die noch keinen Abschluss haben, in der Reihenfolge, in der sie geschrieben wurden.

    Abgeschlossen ist eine Absicht, wenn
      - der Broker klar abgelehnt hat oder nichts gesendet wurde, oder
      - der Broker 'ausgefuehrt' oder 'teilweise' gemeldet hat UND danach beim Broker nachgesehen wurde, oder
      - die Antwort fehlte und das Nachsehen ergab: die Order ist wirksam geworden, oder
      - ein spaeterer Lauf sie geklaert hat (WIEDERANLAUF).
    Offen bleibt also: keine Antwort und beim Nachsehen (noch) nichts zu sehen. Die Order kann unterwegs sein."""
    antwort, abgleich, geklaert = {}, {}, set()
    for e in eintraege:
        nummer = e.get("auftrag_id")
        if e["art"] == "ANTWORT":
            antwort[nummer] = e.get("klasse")
        elif e["art"] == "ABGLEICH":
            abgleich[nummer] = e.get("ergebnis")
        elif e["art"] == "WIEDERANLAUF" and e.get("ergebnis") != NICHT_PRUEFBAR:
            geklaert.add(nummer)
    offen = []
    for e in eintraege:
        if e["art"] != "ABSICHT" or e.get("modus") == TROCKENLAUF:
            continue
        nummer = e.get("auftrag_id")
        klasse, nachgesehen = antwort.get(nummer), abgleich.get(nummer)
        if nummer in geklaert or klasse in (ABGELEHNT, NICHT_GESENDET):
            continue
        if klasse in (AUSGEFUEHRT, TEILWEISE) and nachgesehen not in (None, NICHT_PRUEFBAR):
            continue
        if klasse == KEINE_ANTWORT and nachgesehen == NACHTRAEGLICH:
            continue
        offen.append(e)
    return offen


# ---- Beim Broker nachsehen ------------------------------------------------------
def position_lesen(mt5, symbol: str, magic: int) -> tuple[bool, object]:
    """Die eigene Position in einem Symbol. Rueckgabe (lesbar, Position oder None).
    lesbar False: MT5 hat einen Fehler gemeldet. Dann weiss niemand, was offen ist."""
    try:
        alle = mt5.positions_get(symbol=symbol)
    except Exception:                                # noqa: BLE001 - Nachsehen darf den Lauf nie abbrechen
        return False, None
    if alle is None:
        fehler = mt5.last_error()
        code = fehler[0] if isinstance(fehler, tuple) and fehler else None
        if code != 1:                               # Nur ein ausdruecklicher Erfolg bestaetigt den Leerstand.
            return False, None
        alle = ()
    eigene = [p for p in alle if getattr(p, "symbol", symbol) == symbol and getattr(p, "magic", None) == magic]
    if len(eigene) > 1:
        return False, None
    return True, (eigene[0] if eigene else None)


def _zahl(objekt, name: str):
    wert = getattr(objekt, name, None)
    try:
        return float(wert) if wert is not None else None
    except (TypeError, ValueError):
        return None


def _stand(position) -> dict:
    """Was eine Position beim Broker zeigt (leer, wenn es keine gibt)."""
    if position is None:
        return {"menge": 0.0, "einstieg": None, "stop": None}
    return {"menge": _zahl(position, "volume") or 0.0, "einstieg": _zahl(position, "price_open"),
            "stop": _zahl(position, "sl") or 0.0}


def _gleich(a, b, toleranz: float) -> bool:
    return a is not None and b is not None and abs(float(a) - float(b)) <= toleranz


def deal_kosten(mt5, deal) -> dict:
    """Was der Broker zum ausgefuehrten Geschaeft nennt: Kurs, Menge, Kommission, Finanzierung (Swap), Gebuehr.
    Nicht jeder Broker und nicht jede MT5-Fassung liefert das. Dann bleibt das Ergebnis leer."""
    if not deal or not hasattr(mt5, "history_deals_get"):
        return {}
    try:
        gefunden = mt5.history_deals_get(ticket=deal) or ()
    except Exception:                                # noqa: BLE001
        return {}
    for d in gefunden:
        return {k: w for k, w in (("deal_kurs", _zahl(d, "price")), ("deal_menge", _zahl(d, "volume")),
                                  ("kommission", _zahl(d, "commission")), ("swap", _zahl(d, "swap")),
                                  ("gebuehr", _zahl(d, "fee"))) if w is not None}
    return {}


def klassifiziere(ergebnis, fehler: Exception | None = None) -> tuple[str, str]:
    """Eine Antwort von order_send einordnen. Rueckgabe (Klasse, Text fuer Menschen)."""
    if fehler is not None:
        return KEINE_ANTWORT, f"order_send: {fehler!r}"
    if ergebnis is None:
        return KEINE_ANTWORT, "MT5 gab keine Antwort auf die Order"
    code, text = getattr(ergebnis, "retcode", None), str(getattr(ergebnis, "comment", "") or "")
    if code == CODE_FERTIG:
        return AUSGEFUEHRT, ""
    if code == CODE_TEILWEISE:
        return TEILWEISE, "nur ein Teil der Menge wurde ausgefuehrt"
    if code in CODES_UNKLAR:
        return KEINE_ANTWORT, f"Code {code} {text} ({CODES_UNKLAR[code]})"
    return ABGELEHNT, f"vom Broker abgelehnt, Code {code} {text}".rstrip()


# ---- Eine Order senden und abgleichen -------------------------------------------
@dataclass
class Ausfuehrung:
    """Was aus einer Order geworden ist."""
    auftrag_id: str
    klasse: str                       # Klasse der Antwort
    wirksam: bool | None              # True: beim Broker wirksam geworden. False: sicher nicht. None: ungeklaert
    menge: float = 0.0                # beim Broker bestaetigte Menge dieser Order
    kurs: float | None = None         # Ausfuehrungskurs
    stop: float | None = None         # Stop, den die Position beim Broker danach zeigt
    stop_fehlt: bool = False          # gekauft, aber der Stop liegt nicht (oder anders) beim Broker
    grund: str = ""                   # warum nicht (leer im Trockenlauf und bei Erfolg)
    abgleich: str = ""                # Ergebnis des Nachsehens
    antwort: object = None            # die rohe Antwort von order_send


def ausfuehren(mt5, buch: Auftragsbuch, risiko, anfrage: dict, aktion: str, magic: int, handeln: bool,
               grund: str = "", bid: float | None = None, ask: float | None = None,
               toleranz: float = 1e-6) -> Ausfuehrung:
    """Eine Order aufschreiben, senden, einordnen und beim Broker nachsehen.

    Reihenfolge: (1) NOTAUS und Trockenlauf senden nichts. (2) Stand beim Broker VOR der Order lesen.
    (3) ABSICHT auf die Platte. (4) senden. (5) ANTWORT auf die Platte. (6) Stand NACH der Order lesen und
    vergleichen (ABGLEICH). (7) Die Serie der Orderfehler in der Risiko-Schicht fortschreiben: Sie endet nur
    durch eine ausgefuehrte und bestaetigte Order."""
    symbol = anfrage["symbol"]
    wunsch = {"menge": anfrage.get("volume"), "kurs": anfrage.get("price"), "stop": anfrage.get("sl"),
              "grund": grund, "bid": bid, "ask": ask}
    if risiko.ist_notaus():
        a = buch.absicht(symbol, aktion, modus="handeln" if handeln else TROCKENLAUF, **wunsch)
        buch.schreibe("ANTWORT", auftrag_id=a["auftrag_id"], symbol=symbol, aktion=aktion, klasse=NICHT_GESENDET,
                      text=NOTAUS_TEXT)
        return Ausfuehrung(a["auftrag_id"], NICHT_GESENDET, False, grund=NOTAUS_TEXT)
    if not handeln:
        a = buch.absicht(symbol, aktion, modus=TROCKENLAUF, **wunsch)
        return Ausfuehrung(a["auftrag_id"], TROCKENLAUF, None)

    lesbar_vorher, vorher = position_lesen(mt5, symbol, magic)
    davor = _stand(vorher)                           # jetzt festhalten, nicht erst nach der Order
    a = buch.absicht(symbol, aktion, modus="handeln", vorher=davor if lesbar_vorher else None, **wunsch)
    nummer = a["auftrag_id"]
    if aktion == KAUF and (not lesbar_vorher or vorher is not None):
        text = "Positionsstand unklar oder Position bereits offen. Kauf gesperrt."
        buch.schreibe("ANTWORT", auftrag_id=nummer, symbol=symbol, aktion=aktion, klasse=NICHT_GESENDET, text=text)
        return Ausfuehrung(nummer, NICHT_GESENDET, False, grund=text)
    if a.get("_nicht_geschrieben") and aktion == KAUF:
        # Ohne Eintrag kein Kauf: Geht die Antwort verloren, wuesste morgen niemand von dieser Order.
        # Verkaufen und Stops setzen geht trotzdem hinaus, denn das macht das Risiko kleiner.
        text = "Auftragsbuch liess sich nicht schreiben, deshalb kein Kauf"
        buch.schreibe("ANTWORT", auftrag_id=nummer, symbol=symbol, aktion=aktion, klasse=NICHT_GESENDET, text=text)
        return Ausfuehrung(nummer, NICHT_GESENDET, False, grund=text)

    if aktion == KAUF and hasattr(mt5, "order_check"):
        try:
            probe = mt5.order_check(anfrage)
            meldung = ("keine Antwort" if probe is None else
                       f"{probe.retcode} {probe.comment}" if probe.retcode != 0 else "")
        except Exception as fehler:
            meldung = str(fehler)
        if meldung:
            text = f"Broker-Vorpruefung: {meldung}"
            buch.schreibe("ANTWORT", auftrag_id=nummer, symbol=symbol, aktion=aktion, klasse=NICHT_GESENDET, text=text)
            return Ausfuehrung(nummer, NICHT_GESENDET, False, grund=text)

    ergebnis, fehler = None, None
    try:
        ergebnis = mt5.order_send(anfrage)
    except Exception as e:                           # noqa: BLE001 - jeder Fehler zaehlt als "keine Antwort"
        fehler = e
    klasse, text = klassifiziere(ergebnis, fehler)
    if klasse == KEINE_ANTWORT and ergebnis is None and fehler is None:
        text = f"{text} (letzte Meldung von MT5: {mt5.last_error()})"
    gemeldet = {"retcode": getattr(ergebnis, "retcode", None), "kommentar": getattr(ergebnis, "comment", None),
                "kurs": _zahl(ergebnis, "price"), "menge": _zahl(ergebnis, "volume"),
                "order": getattr(ergebnis, "order", None), "deal": getattr(ergebnis, "deal", None),
                "bid": _zahl(ergebnis, "bid"), "ask": _zahl(ergebnis, "ask")}
    buch.schreibe("ANTWORT", auftrag_id=nummer, symbol=symbol, aktion=aktion, klasse=klasse, text=text,
                  **{k: w for k, w in gemeldet.items() if w is not None})

    lesbar, nachher = position_lesen(mt5, symbol, magic)
    danach = _stand(nachher)
    aus = Ausfuehrung(nummer, klasse, None, antwort=ergebnis)
    hinweis = ""
    if not (lesbar and lesbar_vorher):
        aus.abgleich = NICHT_PRUEFBAR
        aus.wirksam = True if klasse in (AUSGEFUEHRT, TEILWEISE) else (False if klasse == ABGELEHNT else None)
        hinweis = "Der Broker nennt die Positionen gerade nicht"
        if aus.wirksam:
            aus.menge, aus.kurs = gemeldet["menge"] or float(anfrage.get("volume") or 0), gemeldet["kurs"]
            aus.stop = anfrage.get("sl")
    elif aktion in STOP_AKTIONEN:
        liegt = nachher is not None and _gleich(danach["stop"], anfrage.get("sl"), toleranz)
        aus.wirksam, aus.stop, aus.menge = liegt, danach["stop"], danach["menge"]
        if liegt:
            aus.abgleich = BESTAETIGT if klasse == AUSGEFUEHRT else NACHTRAEGLICH
        elif klasse == AUSGEFUEHRT:
            aus.abgleich = ABWEICHUNG
            hinweis = (f"Broker meldet erledigt, aber der Stop liegt bei {danach['stop']} statt {anfrage.get('sl')}"
                       if nachher is not None else "die Position ist nicht mehr da")
        else:
            aus.abgleich = BESTAETIGT if klasse == ABGELEHNT else NICHT_AUSGEFUEHRT
    else:
        richtung = +1 if aktion == KAUF else -1
        bewegt = round(richtung * (danach["menge"] - davor["menge"]), 8)       # um so viel hat sich die Menge bewegt
        aus.menge = max(bewegt, 0.0)
        aus.wirksam = bewegt > 0
        aus.stop = danach["stop"] if nachher is not None else None
        if aus.wirksam:
            aus.kurs = gemeldet["kurs"] or (danach["einstieg"] if aktion == KAUF else None)
            ganz = _gleich(bewegt, anfrage.get("volume"), 1e-8)
            if klasse == AUSGEFUEHRT:
                aus.abgleich = BESTAETIGT if ganz else ABWEICHUNG
                hinweis = "" if ganz else f"Menge beim Broker {bewegt} statt {anfrage.get('volume')}"
            elif klasse == TEILWEISE:
                aus.abgleich = BESTAETIGT
                hinweis = f"nur {bewegt} von {anfrage.get('volume')} Lot ausgefuehrt"
            else:
                aus.abgleich = NACHTRAEGLICH if klasse == KEINE_ANTWORT else ABWEICHUNG
                hinweis = ("die Antwort fehlte, aber beim Broker ist die Order wirksam geworden"
                           if klasse == KEINE_ANTWORT else "Broker lehnte ab, trotzdem hat sich die Position bewegt")
        elif klasse in (AUSGEFUEHRT, TEILWEISE):
            # Der Broker sagt erledigt, zu sehen ist nichts. Die Antwort gilt, der Widerspruch wird gemeldet.
            aus.abgleich, aus.wirksam = ABWEICHUNG, True
            aus.menge, aus.kurs = gemeldet["menge"] or float(anfrage.get("volume") or 0), gemeldet["kurs"]
            aus.stop = anfrage.get("sl") if aktion == KAUF else None
            hinweis = "Broker meldet erledigt, aber an der Position ist nichts zu sehen"
        else:
            aus.abgleich = BESTAETIGT if klasse == ABGELEHNT else NICHT_AUSGEFUEHRT
        if (aktion == KAUF and aus.wirksam and nachher is not None
                and not _gleich(danach["stop"], anfrage.get("sl"), toleranz)):
            aus.stop_fehlt = True
            aus.abgleich = ABWEICHUNG
            hinweis = "; ".join(t for t in (hinweis, (
                f"die Position hat KEINEN Stop beim Broker (gewollt {anfrage.get('sl')})" if not danach["stop"]
                else f"Stop beim Broker {danach['stop']} statt {anfrage.get('sl')}")) if t)
    kosten = deal_kosten(mt5, gemeldet["deal"]) if aus.wirksam else {}
    buch.schreibe("ABGLEICH", auftrag_id=nummer, symbol=symbol, aktion=aktion, ergebnis=aus.abgleich,
                  wirksam=aus.wirksam, menge=aus.menge, kurs=aus.kurs, stop=aus.stop,
                  nachher=danach if lesbar else None, hinweis=hinweis, **kosten)

    # Die Serie der Orderfehler: Sie endet nur durch eine ausgefuehrte und bestaetigte Order.
    if klasse == ABGELEHNT:
        risiko.orderfehler_melden(f"{symbol}: {aktion}, Order abgelehnt, Code {gemeldet['retcode']} "
                                  f"{gemeldet['kommentar'] or ''}".rstrip())
    elif klasse == KEINE_ANTWORT:
        risiko.orderfehler_melden(f"{symbol}: {aktion}, {text}. Nachgesehen: "
                                  + {NACHTRAEGLICH: "Die Order ist trotzdem wirksam geworden",
                                     NICHT_AUSGEFUEHRT: "beim Broker hat sich nichts geaendert",
                                     NICHT_PRUEFBAR: "nicht pruefbar"}.get(aus.abgleich, aus.abgleich))
    elif aus.abgleich == ABWEICHUNG:
        risiko.orderfehler_melden(f"{symbol}: {aktion}, {hinweis}")
    elif klasse == AUSGEFUEHRT and aus.abgleich == BESTAETIGT:
        risiko.ordererfolg_melden()

    if not aus.wirksam:
        aus.grund = {ABGELEHNT: text, KEINE_ANTWORT: OHNE_ANTWORT_TEXT}.get(klasse, hinweis or text)
        if klasse == KEINE_ANTWORT:
            aus.grund += {NICHT_AUSGEFUEHRT: "; nachgesehen: beim Broker hat sich nichts geaendert",
                          NICHT_PRUEFBAR: "; ob die Order ankam, ist NICHT geklaert"}.get(aus.abgleich, "")
        elif aus.abgleich == ABWEICHUNG:
            aus.grund = hinweis
    else:
        aus.grund = hinweis                          # wirksam, aber mit Anmerkung (teilweise, Stop fehlt ...)
    return aus


# ---- Wiederanlauf ---------------------------------------------------------------
def _deals_seit(mt5, symbol: str, magic: int, seit: str):
    """Die eigenen Geschaefte in einem Symbol seit einem Zeitpunkt. None = nicht abfragbar."""
    if not hasattr(mt5, "history_deals_get"):
        return None
    try:
        von = dt.datetime.fromisoformat(seit) - dt.timedelta(minutes=5)
        deals = mt5.history_deals_get(von, dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1))
    except Exception:                                # noqa: BLE001
        return None
    if deals is None:
        return None
    return [d for d in deals if getattr(d, "symbol", None) == symbol and getattr(d, "magic", None) == magic]


def wiederanlauf(mt5, buch: Auftragsbuch, alte_eintraege: list[dict], magic: int,
                 toleranz: float | dict = 1e-6) -> list[dict]:
    """Klaert Absichten frueherer Laeufe, die ohne Abschluss geblieben sind, BEVOR der Lauf etwas Neues sendet.
    toleranz: wie in ausfuehren; ein dict gibt sie je Symbol an.

    Rueckgabe: je Absicht ein dict mit symbol, aktion, ergebnis und 'folge':
      'gekauft'          Die Position ist da. Nichts weiter zu tun, sie wird wie jede Position behandelt.
      'geschlossen'      Die Position ist weg, und Argos wollte sie schliessen: kein Stop, keine Pause.
      'vermutlich_stop'  Es wurde gekauft, die Position ist aber nicht mehr da, oder es laesst sich nicht klaeren:
                         Das Symbol pausiert vorsichtshalber wie nach einem Stop.
      'nichts'           Die Order ist nie wirksam geworden. Der Lauf entscheidet neu.
      'unklar'           Der Broker nennt die Positionen nicht."""
    antworten = {e.get("auftrag_id"): e.get("klasse") for e in alte_eintraege if e["art"] == "ANTWORT"}
    geklaert = []
    for absicht in ungeklaert(alte_eintraege):
        symbol, aktion, nummer = absicht["symbol"], absicht["aktion"], absicht["auftrag_id"]
        gemeldet = antworten.get(nummer) in (AUSGEFUEHRT, TEILWEISE)
        lesbar, position = position_lesen(mt5, symbol, magic)
        stand = _stand(position)
        if not lesbar:
            ergebnis, folge, hinweis = NICHT_PRUEFBAR, "unklar", "Der Broker nennt die Positionen gerade nicht"
        elif aktion == KAUF:
            if position is not None:
                ergebnis, folge = (BESTAETIGT if gemeldet else NACHTRAEGLICH), "gekauft"
                hinweis = "Die Position ist beim Broker zu sehen"
            else:
                deals = None if gemeldet else _deals_seit(mt5, symbol, magic, absicht["zeit"])
                if gemeldet or deals:
                    ergebnis, folge = ABWEICHUNG, "vermutlich_stop"
                    hinweis = "Gekauft, aber die Position ist nicht mehr da (vermutlich hat der Stop gegriffen)"
                elif deals is None:
                    ergebnis, folge = ABWEICHUNG, "vermutlich_stop"
                    hinweis = ("Nicht zu klaeren, ob gekauft wurde (der Broker nennt die Geschaefte nicht). "
                               "Vorsichtshalber pausiert das Symbol wie nach einem Stop")
                else:
                    ergebnis, folge, hinweis = NICHT_AUSGEFUEHRT, "nichts", "Beim Broker gibt es kein Geschaeft dazu"
        elif aktion == SCHLIESSEN:
            if position is None:
                ergebnis, folge = (BESTAETIGT if gemeldet else NACHTRAEGLICH), "geschlossen"
                hinweis = "Die Position ist nicht mehr da. Argos wollte sie schliessen: Das zaehlt nicht als Stop"
            else:
                ergebnis, folge, hinweis = NICHT_AUSGEFUEHRT, "nichts", "Die Position ist noch offen"
        else:
            if position is None:
                ergebnis, folge, hinweis = NICHT_AUSGEFUEHRT, "nichts", "Die Position ist nicht mehr da"
            elif _gleich(stand["stop"], absicht.get("stop"),
                         toleranz.get(symbol, 1e-6) if isinstance(toleranz, dict) else toleranz):
                ergebnis, folge = (BESTAETIGT if gemeldet else NACHTRAEGLICH), "nichts"
                hinweis = "Der Stop liegt beim Broker"
            else:
                ergebnis, folge = NICHT_AUSGEFUEHRT, "nichts"
                hinweis = f"Der Stop liegt bei {stand['stop']}, nicht bei {absicht.get('stop')}"
        buch.schreibe("WIEDERANLAUF", auftrag_id=nummer, symbol=symbol, aktion=aktion, ergebnis=ergebnis,
                      folge=folge, hinweis=hinweis, aus_lauf=absicht.get("lauf_id"),
                      nachher=stand if lesbar else None)
        geklaert.append({"auftrag_id": nummer, "symbol": symbol, "aktion": aktion, "ergebnis": ergebnis,
                         "folge": folge, "hinweis": hinweis})
    return geklaert
