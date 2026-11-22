"""
Ereignisregister: Welche Ereignisse, wann waren sie bekannt, und woher wissen wir das?
=====================================================================================

Ein Register ist eine Textdatei mit einer Zeile je Ereignis (Trennzeichen ';', UTF-8). Bitte mit einem
Texteditor bearbeiten, nicht mit Excel: Excel schreibt Zeitangaben beim Speichern oft um.

Spalten (alle muessen da sein, leer lassen ist bei den mit * markierten erlaubt):
  id              eindeutig, nur Buchstaben, Ziffern, '-' und '_' (z. B. OPEC-2016-11-30)
  familie         zu welcher Ereignisfamilie der Studie es gehoert (z. B. A, G, L)
  art             welcher Teil der Auswahlregel greift (z. B. A1)
  titel           kurz, worum es geht
  gremium         wer es bekannt gemacht hat (z. B. OPEC-Konferenz, Saudi-Arabien)
  bekannt_ab      fruehester Zeitpunkt, zu dem die Nachricht oeffentlich war, MIT Zeitzone
                  (z. B. 2016-11-30T13:00+01:00). Ist nur das Datum bekannt: 00:00 Ortszeit an dem Tag.
  bekannt_bis     spaetester Zeitpunkt, zu dem sie sicher oeffentlich war (nur Datum bekannt: 23:59 Ortszeit)
  zeit_beleg      woher die Zeit stammt
  menge*          Groesse (z. B. -1.2 fuer eine Kuerzung um 1,2 Millionen Barrel pro Tag), Punkt als Komma
  einheit*        Einheit der Menge (z. B. mb/d)
  maerkte         betroffene Maerkte, mit Komma getrennt (z. B. Oel,XLE,XOP,JETS)
  quelle          Beleg (Adresse im Netz)
  quelle2*        zweiter, unabhaengiger Beleg
  konsens         was vorher erwartet wurde: erwartet, teilweise, ueberraschend oder unbekannt
  konsens_beleg*  woher wir das wissen
  begruendung     warum das Ereignis nach der Regel in diese Familie gehoert
  sicherheit      hoch, mittel oder niedrig
  eingetragen_am  Tag, an dem die Zeile geschrieben wurde (JJJJ-MM-TT)

Die Datei mit den verworfenen Kandidaten hat dieselben Spalten und dazu
  familie_wenn_gezaehlt*  in welche Familie der Kandidat gehoeren wuerde, wenn man ihn doch zaehlt (nur fuer die
                          Kontroll-Rechnung mit den verworfenen Kandidaten). Leer: gehoert in keine Familie.
Dort steht in 'familie' "keine" (die Regel schliesst ihn aus) oder "unklar" (die Regel laesst sich nicht sicher
anwenden). In 'begruendung' steht der Grund.

lade(pfad, familien)  liest und prueft. Jeder Fehler steht mit Zeilennummer in der Meldung, im Zweifel wird
nicht gerechnet. So kann kein Tippfehler in einer Zeitangabe still einen falschen Kurs auswaehlen.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import re
from pathlib import Path

import pandas as pd

from ereignisse import kalender

SPALTEN = ("id", "familie", "art", "titel", "gremium", "bekannt_ab", "bekannt_bis", "zeit_beleg", "menge", "einheit",
           "maerkte", "quelle", "quelle2", "konsens", "konsens_beleg", "begruendung", "sicherheit", "eingetragen_am")
SPALTEN_VERWORFEN = SPALTEN + ("familie_wenn_gezaehlt",)
DUERFEN_LEER = {"menge", "einheit", "quelle2", "konsens_beleg", "familie_wenn_gezaehlt"}
KONSENS = {"erwartet", "teilweise", "ueberraschend", "unbekannt"}
SICHERHEIT = {"hoch", "mittel", "niedrig"}
VERWORFEN_FAMILIEN = {"keine", "unklar"}
MAX_FENSTER = pd.Timedelta(days=3)       # ein breiteres Nachrichtenfenster ist fast immer ein Tippfehler
TRENNER = ";"
_ID = re.compile(r"[A-Za-z0-9_-]+")
_ZEIT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2}|Z)")
_ZAHL = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)")      # z. B. -1.2 oder 0.5: Ziffern, Punkt, Minus der Tastatur
_BOMS = ((b"\x00\x00\xfe\xff", "UTF-32"), (b"\xff\xfe\x00\x00", "UTF-32"),     # zuerst: beginnt wie UTF-16
         (b"\xff\xfe", "UTF-16"), (b"\xfe\xff", "UTF-16"))
_UTF8_BOM = b"\xef\xbb\xbf"


class RegisterFehler(ValueError):
    """Das Register ist nicht in Ordnung. Die Meldung nennt jede fehlerhafte Zeile (auf Deutsch)."""


def _zeit(text: str) -> pd.Timestamp | None:
    """'2016-11-30T13:00+01:00' -> Zeitpunkt. Ohne Zeitzone oder in anderer Schreibweise: None."""
    if not _ZEIT.fullmatch(text):
        return None
    try:
        return pd.Timestamp(text)
    except ValueError:
        return None


class _Zeilenzaehler:
    """Gibt die Zeilen einer Datei weiter und zaehlt mit. So stimmt die Zeilennummer in jeder Meldung auch dann,
    wenn Leerzeilen dazwischen stehen oder ein Feld in Anfuehrungszeichen ueber mehrere Zeilen geht."""

    def __init__(self, text: str):
        self._zeilen = io.StringIO(text, newline="")
        self.gelesen = 0

    def __iter__(self):
        return self

    def __next__(self) -> str:
        zeile = next(self._zeilen)
        self.gelesen += 1
        return zeile


def _text(pfad: Path) -> str:
    """Inhalt als Text. Erlaubt ist nur UTF-8 (mit oder ohne BOM am Anfang, wie ihn der Windows-Editor schreibt)."""
    if not pfad.is_file():
        raise RegisterFehler(f"Das Register {pfad} gibt es nicht. Es muss eine Textdatei mit ';' als Trennzeichen "
                             "sein, die erste Zeile sind die Spaltennamen.")
    try:
        roh = pfad.read_bytes()
    except OSError as fehler:
        raise RegisterFehler(f"{pfad.name} l\u00e4sst sich nicht lesen ({type(fehler).__name__}). Ist die Datei "
                             "gerade in einem anderen Programm offen? Dann dort schlie\u00dfen.") from None
    for bom, name in _BOMS:
        if roh.startswith(bom):
            raise RegisterFehler(f"{pfad.name} ist als {name} gespeichert (das macht zum Beispiel Windows "
                                 "PowerShell mit '>'). Bitte im Texteditor mit 'Speichern unter' als UTF-8 speichern.")
    if b"\x00" in roh:
        raise RegisterFehler(f"{pfad.name} enth\u00e4lt Null-Zeichen, ist also vermutlich als UTF-16 oder UTF-32 "
                             "gespeichert. Bitte im Texteditor mit 'Speichern unter' als UTF-8 speichern.")
    inhalt = roh[len(_UTF8_BOM):] if roh.startswith(_UTF8_BOM) else roh
    try:
        return inhalt.decode("utf-8")
    except UnicodeDecodeError as fehler:
        zeile = inhalt[:fehler.start].count(b"\n") + 1
        raise RegisterFehler(f"{pfad.name}, Zeile {zeile}: Die Datei ist nicht als UTF-8 gespeichert (zum Beispiel "
                             "von Excel als 'CSV'). Bitte im Texteditor mit 'Speichern unter' als UTF-8 speichern."
                             ) from None


def _lesen(pfad: Path, spalten: tuple[str, ...]) -> list[dict]:
    zaehler = _Zeilenzaehler(_text(pfad))
    # strict: Ein Anfuehrungszeichen an falscher Stelle ist ein Fehler, nicht still ein anderes Feld
    leser = csv.reader(zaehler, delimiter=TRENNER, strict=True)
    kopf: tuple[str, ...] = ()
    try:
        for roh_kopf in leser:
            if any(c.strip() for c in roh_kopf):
                kopf = tuple(c.strip() for c in roh_kopf)
                break
    except csv.Error as fehler:
        raise RegisterFehler(f"{pfad.name}, Kopfzeile: {fehler}") from None
    if "" in kopf:
        raise RegisterFehler(f"{pfad.name}: Die Kopfzeile hat eine Spalte ohne Namen (ein ';' am Zeilenende oder "
                             f"zwei hintereinander?). Erlaubt sind genau: {', '.join(spalten)}.")
    fehlen = [s for s in spalten if s not in kopf]
    zu_viel = [s for s in kopf if s not in spalten]
    doppelt = sorted({s for s in kopf if kopf.count(s) > 1})
    if fehlen or zu_viel or doppelt:
        teile = ([f"es fehlen die Spalten {', '.join(fehlen)}"] if fehlen else []) + \
                ([f"unbekannte Spalten {', '.join(zu_viel)}"] if zu_viel else []) + \
                ([f"doppelte Spalten {', '.join(doppelt)}"] if doppelt else [])
        raise RegisterFehler(f"{pfad.name}: {'; '.join(teile)}. Erlaubt sind genau: {', '.join(spalten)}.")
    zeilen = []
    while True:
        nummer = zaehler.gelesen + 1           # die Zeile, in der der naechste Eintrag beginnt
        try:
            felder = next(leser)
        except StopIteration:
            break
        except csv.Error as fehler:
            raise RegisterFehler(f"{pfad.name}, Zeile {nummer}: {fehler} (ein Anfuehrungszeichen zu viel "
                                 "oder zu wenig?)") from None
        if not any(f.strip() for f in felder):
            continue
        if any("\n" in f or "\r" in f for f in felder):
            # Eine Zeile je Ereignis: Ein Feld ueber mehrere Zeilen ist fast immer ein vergessenes Anfuehrungszeichen,
            # das sonst still die folgenden Ereignisse verschluckt
            raise RegisterFehler(f"{pfad.name}, Zeile {nummer}: Ein Feld geht \u00fcber das Zeilenende hinaus. "
                                 "Fehlt ein schlie\u00dfendes Anf\u00fchrungszeichen? Jedes Ereignis steht in "
                                 "genau einer Zeile.")
        if len(felder) > len(kopf):            # mehr Felder als Spalten: ein ';' zu viel im Text
            raise RegisterFehler(f"{pfad.name}, Zeile {nummer}: mehr Felder als Spalten (ein ';' im Text oder am "
                                 "Zeilenende? Ein ';' im Text muss in Anfuehrungszeichen stehen).")
        felder = felder + [""] * (len(kopf) - len(felder))
        werte = {k: v.strip() for k, v in zip(kopf, felder)}
        werte["_zeile"] = nummer
        zeilen.append(werte)
    return zeilen


def _pruefe_zeile(w: dict, familien: set[str], name: str, verworfen: bool) -> list[str]:
    f = []
    ort = f"{name}, Zeile {w['_zeile']}"
    for s in (SPALTEN_VERWORFEN if verworfen else SPALTEN):
        if s not in DUERFEN_LEER and not w.get(s):
            f.append(f"{ort}: '{s}' ist leer")
    if w.get("id") and not _ID.fullmatch(w["id"]):
        f.append(f"{ort}: id {w['id']!r} darf nur Buchstaben, Ziffern, '-' und '_' enthalten")
    if w.get("familie") and w["familie"] not in familien:
        f.append(f"{ort}: familie {w['familie']!r} gibt es hier nicht (erlaubt: {', '.join(sorted(familien))})")
    if verworfen and w.get("familie_wenn_gezaehlt") and w["familie_wenn_gezaehlt"] in VERWORFEN_FAMILIEN:
        f.append(f"{ort}: familie_wenn_gezaehlt muss eine echte Familie sein oder leer bleiben")
    ab, bis = (_zeit(w.get(s, "")) for s in ("bekannt_ab", "bekannt_bis"))
    for s, t in (("bekannt_ab", ab), ("bekannt_bis", bis)):
        if w.get(s) and t is None:
            f.append(f"{ort}: {s} {w[s]!r} ist keine Zeit mit Zeitzone (Beispiel: 2016-11-30T13:00+01:00)")
    if ab is not None and bis is not None:
        if bis < ab:
            f.append(f"{ort}: bekannt_bis liegt vor bekannt_ab")
        elif bis - ab > MAX_FENSTER:
            f.append(f"{ort}: das Zeitfenster ist laenger als {MAX_FENSTER.days} Tage (Tippfehler?)")
        try:                                   # Bezugstag und Einstieg muessen im Kalender liegen (New Yorker Zeit)
            kalender.bezugstag(ab)
            kalender.erster_handel(bis)
        except ValueError as fehler:
            f.append(f"{ort}: {fehler}")
    if w.get("menge") and not _ZAHL.fullmatch(w["menge"]):
        f.append(f"{ort}: menge {w['menge']!r} ist keine Zahl. Erlaubt sind Ziffern, ein Dezimalpunkt (kein Komma) "
                 "und davor ein Minus von der Tastatur, z. B. -1.2")
    for s in ("quelle", "quelle2"):
        if w.get(s) and not re.match(r"https?://", w[s]):
            f.append(f"{ort}: {s} muss eine Adresse im Netz sein (beginnt mit http)")
    if w.get("konsens") and w["konsens"] not in KONSENS:
        f.append(f"{ort}: konsens {w['konsens']!r} (erlaubt: {', '.join(sorted(KONSENS))})")
    if w.get("sicherheit") and w["sicherheit"] not in SICHERHEIT:
        f.append(f"{ort}: sicherheit {w['sicherheit']!r} (erlaubt: {', '.join(sorted(SICHERHEIT))})")
    if w.get("eingetragen_am"):
        try:
            dt.date.fromisoformat(w["eingetragen_am"])
        except ValueError:
            f.append(f"{ort}: eingetragen_am {w['eingetragen_am']!r} ist kein Datum (JJJJ-MM-TT)")
    return f


def lade(pfad: str | Path, familien, verworfen: bool = False) -> pd.DataFrame:
    """Register lesen und pruefen. familien: die erlaubten Familien der Studie.
    verworfen=True: Datei der verworfenen Kandidaten (familie "keine" oder "unklar").
    Rueckgabe: Tabelle, sortiert nach bekannt_bis, mit den Spalten der Datei (Zeiten als Zeitpunkte)."""
    pfad = Path(pfad)
    familien = set(familien)
    erlaubt = VERWORFEN_FAMILIEN if verworfen else familien
    zeilen = _lesen(pfad, SPALTEN_VERWORFEN if verworfen else SPALTEN)
    fehler = []
    for w in zeilen:
        fehler += _pruefe_zeile(w, erlaubt, pfad.name, verworfen)
        if verworfen and w.get("familie_wenn_gezaehlt") and w["familie_wenn_gezaehlt"] not in familien:
            fehler.append(f"{pfad.name}, Zeile {w['_zeile']}: familie_wenn_gezaehlt "
                          f"{w['familie_wenn_gezaehlt']!r} gibt es hier nicht")
    gesehen: dict[str, int] = {}
    for w in zeilen:
        if w.get("id") in gesehen:
            fehler.append(f"{pfad.name}, Zeile {w['_zeile']}: id {w['id']} steht schon in Zeile {gesehen[w['id']]}")
        gesehen.setdefault(w.get("id"), w["_zeile"])
    if fehler:
        raise RegisterFehler("Das Register ist nicht in Ordnung, gerechnet wird nicht:\n  " + "\n  ".join(fehler))
    spalten = list(SPALTEN_VERWORFEN if verworfen else SPALTEN) + ["_zeile"]
    tab = pd.DataFrame(zeilen, columns=spalten)
    for s in ("bekannt_ab", "bekannt_bis"):
        tab[s] = [pd.Timestamp(x) for x in tab[s]]
    tab["menge"] = pd.Series([float(x) if x else float("nan") for x in tab["menge"]], index=tab.index, dtype=float)
    return tab.sort_values(["bekannt_bis", "id"], key=lambda s: s.map(_sortier)).reset_index(drop=True)


def _sortier(x):
    return pd.Timestamp(x).tz_convert("UTC") if isinstance(x, pd.Timestamp) else x


def zeitpunkte(tab: pd.DataFrame) -> pd.DataFrame:
    """Zu jedem Ereignis: Bezugstag (letzter Schluss vor der Nachricht), Einstiegstag und Art des ersten handelbaren
    Kurses (eroeffnung oder schluss). Regel: ereignisse/kalender.py."""
    tab = tab.copy()
    erster = [kalender.erster_handel(t) for t in tab["bekannt_bis"]]
    # Feste Datentypen, auch wenn das Register noch leer ist (sonst scheitert spaeter jeder Vergleich mit einem Tag)
    tab["bezugstag"] = pd.DatetimeIndex([kalender.bezugstag(t) for t in tab["bekannt_ab"]], dtype="datetime64[ns]")
    tab["einstieg_tag"] = pd.DatetimeIndex([e[0] for e in erster], dtype="datetime64[ns]")
    tab["einstieg_art"] = pd.Series([e[1] for e in erster], index=tab.index, dtype=object)
    return tab


def abstand_regel(tab: pd.DataFrame, min_tage: int = 20) -> pd.DataFrame:
    """Liegen zwei Ereignisse weniger als 'min_tage' Handelstage auseinander (gemessen am Einstieg, gleich welcher
    Familie), zaehlt nur das fruehere. Neue Spalte 'zaehlt' (True/False) und 'grund' (warum nicht).
    Braucht die Spalten aus zeitpunkte()."""
    tab = tab.copy()
    reihenfolge = sorted(range(len(tab)), key=lambda i: (tab["einstieg_tag"].iloc[i],
                                                          tab["einstieg_art"].iloc[i] == "schluss",
                                                          _sortier(tab["bekannt_bis"].iloc[i]), tab["id"].iloc[i]))
    zaehlt, grund = [True] * len(tab), [""] * len(tab)
    tage = [pd.Timestamp(t).normalize() for t in tab["einstieg_tag"]]
    nummer = {t: n for n, t in enumerate(kalender.handelstage(min(tage), max(tage)))} if tage else {}

    def abstand_tage(j: int, i: int) -> int:          # Handelstage von j bis i, wie len(handelstage(j, i)) - 1
        if tage[j] in nummer and tage[i] in nummer:
            return max(nummer[tage[i]] - nummer[tage[j]], -1)
        return len(kalender.handelstage(tage[j], tage[i])) - 1

    for nr, i in enumerate(reihenfolge):
        for j in reihenfolge[:nr]:
            abstand = abstand_tage(j, i)
            if abstand < min_tage:
                zaehlt[i] = False
                grund[i] = (f"nur {abstand} Handelstage nach {tab['id'].iloc[j]} (mindestens {min_tage}), "
                            "es zaehlt das fruehere")
                break
    tab["zaehlt"] = pd.Series(zaehlt, index=tab.index, dtype=bool)
    tab["grund"] = pd.Series(grund, index=tab.index, dtype=object)
    return tab
