"""
Gemeinsame Textwerkzeuge fuer den Nachrichtenmotor
=================================================

Alles hier ist bewusst einfach und ohne Zusatzpakete (nur Python-Standardbibliothek):
  normalisiere()    Text vergleichbar machen (klein, Umlaute ausgeschrieben, ohne Satzzeichen)
  woerter()         Woerter ohne Fuellwoerter ("der", "the", ...)
  zahlen()          Zahlen aus dem Text, deutsch UND englisch geschrieben ("0,25" = "0.25")
  zitate()          woertliche Zitate in Anfuehrungszeichen
  zeichen_ngramme() Bausteine fuer den Textvergleich (Dubletten, Abschreiben)
  jaccard(), enthaltensein(), kosinus()   Aehnlichkeitsmasse

Warum Zeichen-N-Gramme statt ganzer Woerter?  "Zinserhoehung" und "Zinserhoehungen" teilen fast
alle 5er-Bausteine, als ganze Woerter waeren sie verschieden. Das macht den Vergleich robust
gegen Beugung, Tippfehler und kleine Umformulierungen.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

_ERSETZUNGEN = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss",
                              "Ä": "ae", "Ö": "oe", "Ü": "ue"})

STOPPWOERTER = frozenset("""
der die das den dem des ein eine einer eines einem einen und oder aber auch als am an auf aus bei
bis durch fuer gegen im in ins ist sind war waren wird werden wurde wurden hat haben hatte mit nach
noch nur ob ohne sich sie er es wir ihr ich so um unter ueber vom von vor wie zu zum zur dass da
dann denn doch hier mehr nicht kein keine schon sein seine seiner sei soll sollen kann koennen
man mal muss nun sehr wenn was wer wo
the a an and or but also as at by for from in into is are was were be been being has have had
it its of on to with this that these those than then there their they he she we you i not no
will would can could should may might said says say over after before about up out new
le la les un une des du de et ou en est sont dans pour sur par au aux
el los las y o es son en por para con del al una uno
il lo gli e di da per con su che
""".split())

_WORT = re.compile(r"[a-z0-9]+")


def normalisiere(text: str) -> str:
    """'Leitzins-Erhöhung: +0,25 %!' -> 'leitzins erhoehung 0,25'  (Zahlen bleiben mit Komma/Punkt)."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", text).translate(_ERSETZUNGEN)
    t = unicodedata.normalize("NFKD", t)
    t = "".join(z for z in t if not unicodedata.combining(z)).lower()   # é -> e
    t = re.sub(r"(?<=\d)[.,](?=\d)", lambda m: m.group(0).replace(".", "\x00").replace(",", "\x01"), t)
    t = re.sub(r"[^a-z0-9\x00\x01]+", " ", t)
    return t.replace("\x00", ".").replace("\x01", ",").strip()


_ENDUNGEN = ("ungen", "ung", "ing", "ern", "ies", "ed", "es", "en", "er", "em", "s", "e", "n")


def stamm(wort: str) -> str:
    """Sehr einfacher Wortstamm fuer Deutsch und Englisch: haengt typische Endungen ab, damit
    'rates'/'rate' oder 'Zinsen'/'Zins' gleich gezaehlt werden. Kein echter Linguistik-Stemmer,
    aber fuer Aehnlichkeitsvergleiche ausreichend. Zahlen und kurze Woerter bleiben unveraendert."""
    if len(wort) <= 4 or wort.isdigit():
        return wort
    for e in _ENDUNGEN:
        if wort.endswith(e) and len(wort) - len(e) >= 4:
            return wort[: -len(e)]
    return wort


def woerter(text: str, ohne_fuellwoerter: bool = True, staemme: bool = False) -> list[str]:
    """Woerter (und Zahlen ohne Trennzeichen) in Kleinschreibung. staemme=True: nur Wortstaemme."""
    w = _WORT.findall(normalisiere(text).replace(".", " ").replace(",", " "))
    w = [x for x in w if not (ohne_fuellwoerter and x in STOPPWOERTER)]
    return [stamm(x) for x in w] if staemme else w


_ZAHL = re.compile(r"(?<![\w.,])[-+]?\d{1,3}(?:([.,])\d{3})+(?:[.,]\d+)?(?![\d.,]?\d)|(?<![\w.,])[-+]?\d+(?:[.,]\d+)?(?![\d.,]?\d)")


def _zahl_lesen(roh: str, sprache: str) -> float | None:
    s = roh.lstrip("+")
    punkt, komma = "." in s, "," in s
    if punkt and komma:                         # beide: das letzte Zeichen ist das Dezimalzeichen
        dez = "." if s.rfind(".") > s.rfind(",") else ","
        tausend = "," if dez == "." else "."
        s = s.replace(tausend, "").replace(dez, ".")
    elif punkt or komma:
        z = "." if punkt else ","
        teile = s.split(z)
        tausender_form = len(teile) > 2 or (len(teile) == 2 and len(teile[1]) == 3)
        if len(teile) > 2:                      # 1.000.000 -> eindeutig Tausender
            s = s.replace(z, "")
        elif tausender_form:                    # "1,500" / "1.500": haengt von der Sprache ab
            dezimal = "," if sprache == "de" else "."
            s = s.replace(z, ".") if z == dezimal else s.replace(z, "")
        else:
            s = s.replace(z, ".")
    try:
        return float(s)
    except ValueError:
        return None


def zahlen(text: str, sprache: str = "en", ohne_jahre: bool = True) -> set[float]:
    """Alle Zahlen im Text als Kommazahlen. Deutsch: '0,25' und '1.500' (=1500).
    Englisch: '0.25' und '1,500' (=1500). Jahreszahlen (1900-2100 ohne Nachkomma) werden
    weggelassen, weil sie fast jede Meldung enthaelt und sie nichts ueber den Inhalt sagen."""
    gefunden = set()
    for m in _ZAHL.finditer(unicodedata.normalize("NFKC", text or "")):
        roh = m.group(0)
        wert = _zahl_lesen(roh, sprache)
        if wert is None:
            continue
        if ohne_jahre and wert.is_integer() and 1900 <= wert <= 2100 and not any(c in roh for c in ".,"):
            continue
        gefunden.add(round(wert, 6))
    return gefunden


_ZITAT = re.compile(r"[\"“”„«»‚‘’]([^\"“”„«»]{12,300})[\"“”„«»‘’]")


def zitate(text: str) -> set[str]:
    """Woertliche Zitate (mindestens 12 Zeichen) in normalisierter Form."""
    return {normalisiere(z) for z in _ZITAT.findall(text or "") if normalisiere(z)}


def zeichen_ngramme(text: str, n: int = 5) -> set[str]:
    """Ueberlappende Bausteine aus n Zeichen. Leerzeichen zaehlen mit (Wortgrenzen bleiben sichtbar)."""
    t = " ".join(normalisiere(text).split())
    if not t:
        return set()
    if len(t) <= n:
        return {t}
    return {t[i:i + n] for i in range(len(t) - n + 1)}


def jaccard(a: set, b: set) -> float:
    """Gemeinsame Teile / alle Teile. 1 = identisch, 0 = nichts gemeinsam."""
    if not a and not b:
        return 0.0
    return len(a & b) / len(a | b)


def enthaltensein(teil: set, ganzes: set) -> float:
    """Welcher Anteil von 'teil' steckt in 'ganzes'? Erkennt gekuerzte oder ergaenzte Kopien:
    Eine Agenturmeldung plus ein eigener Absatz hat geringen Jaccard, aber ihr Agentur-Teil steckt
    vollstaendig im laengeren Text."""
    if not teil:
        return 0.0
    return len(teil & ganzes) / len(teil)


def kosinus(a: Counter, b: Counter) -> float:
    """Kosinus-Aehnlichkeit zweier Wortzaehlungen (0 bis 1)."""
    if not a or not b:
        return 0.0
    skalar = sum(w * b.get(k, 0.0) for k, w in a.items())
    na = math.sqrt(sum(w * w for w in a.values()))
    nb = math.sqrt(sum(w * w for w in b.values()))
    return skalar / (na * nb) if na and nb else 0.0


class Vereinigung:
    """Union-Find: fasst Paare (a gleich b, b gleich c) zu Gruppen zusammen (a, b, c)."""

    def __init__(self, elemente):
        self.eltern = {e: e for e in elemente}

    def wurzel(self, e):
        while self.eltern[e] != e:
            self.eltern[e] = self.eltern[self.eltern[e]]
            e = self.eltern[e]
        return e

    def verbinde(self, a, b):
        wa, wb = self.wurzel(a), self.wurzel(b)
        if wa != wb:
            self.eltern[max(wa, wb)] = min(wa, wb)

    def gruppen(self) -> dict:
        return {e: self.wurzel(e) for e in self.eltern}


def idf(dokument_haeufigkeit: Counter, anzahl_dokumente: int, wort: str) -> float:
    """Inverse Dokumenthaeufigkeit: seltene Woerter ('Chapter', 'Nvidia') wiegen mehr als haeufige
    ('Markt'). +1-Glaettung, damit unbekannte Woerter nicht unendlich zaehlen."""
    return math.log((anzahl_dokumente + 1) / (dokument_haeufigkeit.get(wort, 0) + 1)) + 1.0


def tfidf(woerter_liste: list[str], dokument_haeufigkeit: Counter, anzahl_dokumente: int) -> Counter:
    """Wortzaehlung gewichtet mit idf. Die Haeufigkeiten MUESSEN aus der Vergangenheit stammen,
    sonst steckt Wissen aus der Zukunft im Gewicht."""
    tf = Counter(woerter_liste)
    return Counter({w: (1 + math.log(n)) * idf(dokument_haeufigkeit, anzahl_dokumente, w) for w, n in tf.items()})
