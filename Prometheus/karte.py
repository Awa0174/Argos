"""Die Literaturkarte von Prometheus: lesen und prüfen.

Eine Karte ist eine JSON-Datei je Fachartikel. Diese Datei kennt kein Register, öffnet keinen Link und rechnet
nichts nach. Sie sagt nur, ob eine Karte dem Format "prometheus-karte-v1" entspricht, und nennt alle Fehler auf
einmal.

Geprüft wird streng, statt stillschweigend zu berichtigen: Gespeichert wird später genau der Inhalt der Datei.
Die einzige abgeleitete Angabe ist der Fundort ("locator"). Felder, die das Format nicht kennt, werden abgelehnt.
So kann niemand versehentlich Textauszüge, eigene Testergebnisse oder Kursdaten auf eine Karte schreiben.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

# Diese Namen stehen in jeder gespeicherten Karte. Nie ändern: Neues kommt als freiwilliges Feld dazu.
SCHEMA = "prometheus-karte-v1"
MAX_BYTES = 64 * 1024

EDITIONS = ("journal_article", "working_paper", "preprint", "book", "report", "other")
PEER_REVIEW = ("verified", "unavailable", "unknown")
METHODS = ("manual", "assistant_suggestion")
BASES = ("full_text", "abstract_only", "secondary_source")
CLAIM_TYPES = ("empirical", "methodological", "theoretical", "causal")
COSTS = ("net", "gross", "not_reported", "not_applicable")
REPLICATION = ("not_searched", "none_found", "supports", "mixed", "contradicts", "not_applicable")
DATA = ("free", "paid", "unavailable", "unknown", "not_applicable")
REVIEW_STATUS = ("draft", "verified", "rejected")
OHNE_ZEITRAUM = ("not_reported", "not_applicable")

_PFLICHT = ("schema", "contract_version", "record_type", "id", "version", "synthetic", "title", "citation",
            "authors", "year", "edition", "peer_review", "extraction", "claims")
_FREI = ("doi", "url", "locator", "idea_refs", "change_note")
_STELLEN = ("page_label", "section", "equation", "table", "figure")
_KENNUNG = re.compile(r"PRO-(PUB|UEB)-[0-9]{4}")
_BEHAUPTUNG = re.compile(r"PRO-(PUB|UEB)-[0-9]{4}-C[0-9]{2}")
_DOI = re.compile(r"10\.[0-9]{4,9}/[!#-~]+")                   # nur druckbare ASCII-Zeichen, kein Leerzeichen
_NAME = re.compile(r"[0-9A-Za-zÀ-ÖØ-öø-ÿ][0-9A-Za-zÀ-ÖØ-öø-ÿ .\-]{0,59}")
_IDEE = re.compile(r"I-[0-9]{8}-[0-9]{1,3}")
_ZEIT = re.compile(r"[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?")
_TAG = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _unsauber(zeichen):
    """Steuerzeichen und halbe Sonderzeichen (einzelne \\ud...-Angaben), die sich nicht speichern lassen."""
    return ord(zeichen) < 32 or 0xD800 <= ord(zeichen) <= 0xDFFF


class _Pruefer:
    """Sammelt alle Fehler als deutsche Sätze mit dem Namen des Feldes davor."""

    def __init__(self):
        self.probleme = []

    def fehler(self, pfad, satz):
        self.probleme.append(f"{pfad}: {satz}")

    @staticmethod
    def unter(pfad, name):
        return f"{pfad}.{name}" if pfad else name

    def objekt(self, wert, pfad, pflicht, frei=()):
        if not isinstance(wert, dict):
            self.fehler(pfad or "Karte", "muss ein Objekt in geschweiften Klammern sein.")
            return None
        for name in wert:
            if name not in pflicht and name not in frei:
                self.fehler(self.unter(pfad, name), "dieses Feld kennt das Format nicht.")
        for name in pflicht:
            if name not in wert:
                self.fehler(self.unter(pfad, name), "fehlt.")
        return wert

    def text(self, obj, name, pfad, kurz, lang):
        """Text ohne Rand-Leerzeichen und Steuerzeichen in der erlaubten Länge, sonst None."""
        return self.text_wert(obj[name], self.unter(pfad, name), kurz, lang) if name in obj else None

    def text_wert(self, wert, wo, kurz, lang):
        if not isinstance(wert, str):
            self.fehler(wo, "muss Text in Anführungszeichen sein.")
        elif any(0xD800 <= ord(zeichen) <= 0xDFFF for zeichen in wert):
            self.fehler(wo, "hier steht das unvollständige Sonderzeichen.")
        elif wert != wert.strip() or any(map(_unsauber, wert)):
            self.fehler(wo, "bitte ohne Leerzeichen am Anfang oder Ende und ohne Zeilenumbruch schreiben.")
        elif not kurz <= len(wert) <= lang:
            self.fehler(wo, f"braucht {kurz} bis {lang} Zeichen (jetzt {len(wert)}).")
        else:
            return wert
        return None

    def wahl(self, obj, name, pfad, werte):
        if name not in obj:
            return None
        wert = obj[name]
        if isinstance(wert, str) and wert in werte:
            return wert
        self.fehler(self.unter(pfad, name), "erlaubt ist nur: " + ", ".join(werte) + ".")
        return None

    def tag(self, obj, name, pfad):
        if name not in obj:
            return None
        wert = obj[name]
        try:
            if isinstance(wert, str) and _TAG.fullmatch(wert):
                date.fromisoformat(wert)
                return wert
        except ValueError:
            pass
        self.fehler(self.unter(pfad, name), "muss ein Datum in der Form JJJJ-MM-TT sein, zum Beispiel 2026-12-07.")
        return None

    def name(self, obj, name, pfad):
        if name not in obj:
            return None
        wert = obj[name]
        if isinstance(wert, str) and _NAME.fullmatch(wert) and wert == wert.strip():
            return wert
        self.fehler(self.unter(pfad, name), "muss ein kurzer Name sein (Buchstaben, Ziffern, Leerzeichen, Punkt, "
                                            "Bindestrich, höchstens 60 Zeichen, keine Mail-Adresse).")
        return None

    def liste(self, obj, name, pfad, wenigstens, hoechstens):
        if name not in obj:
            return None
        wert, wo = obj[name], self.unter(pfad, name)
        if not isinstance(wert, list):
            self.fehler(wo, "muss eine Liste in eckigen Klammern sein.")
        elif not wenigstens <= len(wert) <= hoechstens:
            self.fehler(wo, f"braucht {wenigstens} bis {hoechstens} Einträge (jetzt {len(wert)}).")
        else:
            return wert
        return None


def _ganzzahl(wert):
    return type(wert) is int


def _endliche_zahl(wert):
    try:
        return type(wert) in (int, float) and math.isfinite(wert)
    except OverflowError:                                    # eine Ganzzahl mit hunderten Stellen
        return False


def _gleicher_name(a, b):
    """Derselbe Name, auch wenn er einmal klein oder mit Punkt geschrieben ist."""
    kern = [re.sub(r"[ .\-]", "", name).casefold() if isinstance(name, str) else None for name in (a, b)]
    return kern[0] is not None and kern[0] == kern[1]


def _zeitpunkt(wert, ende):
    """Ein Jahr, ein Monat oder ein Tag als vergleichbares Datum (frühester oder spätester Tag), sonst None."""
    if not isinstance(wert, str) or not _ZEIT.fullmatch(wert):
        return None
    teile = [int(teil) for teil in wert.split("-")]
    try:
        if len(teile) == 3:
            return date(*teile)
        if len(teile) == 1:
            return date(teile[0], 12 if ende else 1, 31 if ende else 1)
    except ValueError:
        return None
    for tag in (31, 30, 29, 28) if ende else (1,):           # der letzte Tag, den dieser Monat wirklich hat
        try:
            return date(teile[0], teile[1], tag)
        except ValueError:
            pass
    return None


def fundort(karte) -> str:
    """Der Fundort ("locator") einer Karte: DOI vor Link, Übungskarten bekommen eine interne Kennung."""
    if isinstance(karte.get("doi"), str):
        return "doi:" + karte["doi"]
    if isinstance(karte.get("url"), str):
        return karte["url"]
    return f"urn:argos:uebung:{karte.get('id')}"


def _pruefe_quelle(p, karte, kennung):
    echt = kennung is not None and kennung.startswith("PRO-PUB-")
    if "synthetic" in karte:
        if type(karte["synthetic"]) is not bool:
            p.fehler("synthetic", "muss true oder false sein (ohne Anführungszeichen).")
        elif kennung is not None and karte["synthetic"] is echt:
            p.fehler("synthetic", "muss bei PRO-UEB-Karten true und bei PRO-PUB-Karten false sein.")
    doi = karte.get("doi")
    if "doi" in karte and not (isinstance(doi, str) and _DOI.fullmatch(doi) and doi == doi.lower()):
        p.fehler("doi", "bitte nur die DOI selbst und klein geschrieben, zum Beispiel 10.3905/jpm.2014.40.5.094 "
                        "(ohne https://doi.org/ und ohne doi: davor), ohne Leerzeichen, Umlaute oder unsichtbare "
                        "Zeichen. Nach dem Kopieren aus einem PDF hilft es, die DOI von Hand abzutippen.")
        doi = None
    url = karte.get("url")
    if "url" in karte:
        try:
            sauber = isinstance(url, str) and all(33 <= ord(zeichen) <= 126 for zeichen in url)
            teile = urlsplit(url) if sauber else None
            gut = bool(teile and teile.scheme == "https" and teile.hostname and "@" not in teile.netloc
                       and not teile.netloc.endswith(":") and teile.port is None and len(url) <= 500)
        except ValueError:
            gut = False
        if not gut:
            p.fehler("url", "muss ein Link mit https:// sein, ohne Benutzername, Passwort oder Portnummer, ohne "
                            "Leerzeichen, Umlaute oder andere Sonderzeichen und höchstens 500 Zeichen lang.")
            url = None
        elif teile.hostname.rstrip(".").removeprefix("www.") in ("doi.org", "dx.doi.org"):
            p.fehler("url", "ist ein DOI-Link. Die DOI gehört ohne https://doi.org/ ins Feld doi.")
            url = None
    if kennung is None:
        return
    if echt and "doi" not in karte and "url" not in karte:
        p.fehler("doi", "eine echte Karte braucht doi oder url, damit der Artikel auffindbar ist.")
    if not echt and ("doi" in karte or "url" in karte):
        p.fehler("doi" if "doi" in karte else "url", "eine erfundene Übungskarte hat weder doi noch url.")
    fehlt = echt and "doi" not in karte and "url" not in karte
    if "locator" in karte and not fehlt and ("doi" not in karte or doi) and ("url" not in karte or url):
        if karte["locator"] != fundort(karte):
            p.fehler("locator", f"wird aus doi oder url abgeleitet und müsste \"{fundort(karte)}\" heißen. "
                                "Am einfachsten das Feld weglassen.")


def _pruefe_beleglage(p, beleg, pfad):
    if p.objekt(beleg, pfad, ("sample", "costs", "replication", "data_availability")) is None:
        return
    if "sample" in beleg:
        zeitraum, wo = beleg["sample"], f"{pfad}.sample"
        if isinstance(zeitraum, dict):
            if p.objekt(zeitraum, wo, ("start", "end")) is not None and {"start", "end"} <= zeitraum.keys():
                start, ende = _zeitpunkt(zeitraum["start"], False), _zeitpunkt(zeitraum["end"], True)
                if start is None or ende is None:
                    p.fehler(wo, "start und end müssen JJJJ, JJJJ-MM oder JJJJ-MM-TT sein.")
                elif start > ende:
                    p.fehler(wo, "start liegt nach end.")
        elif zeitraum not in OHNE_ZEITRAUM:
            p.fehler(wo, "muss {\"start\": ..., \"end\": ...} sein oder ausdrücklich \"not_reported\" "
                         "(steht nicht im Artikel) oder \"not_applicable\" (passt hier nicht).")
    p.wahl(beleg, "costs", pfad, COSTS)
    p.wahl(beleg, "replication", pfad, REPLICATION)
    p.wahl(beleg, "data_availability", pfad, DATA)


def _pruefe_behauptung(p, behauptung, pfad, kennung, erfassung):
    pflicht = ("id", "statement", "claim_type", "source_locations", "evidence", "review_status")
    if p.objekt(behauptung, pfad, pflicht, ("reported_numbers", "review")) is None:
        return None
    nummer = behauptung.get("id")
    if "id" in behauptung:
        if not (isinstance(nummer, str) and _BEHAUPTUNG.fullmatch(nummer)):
            p.fehler(f"{pfad}.id", "muss aus der Kennung der Karte und -C01, -C02 ... bestehen.")
            nummer = None
        elif kennung is not None and not nummer.startswith(kennung + "-"):
            p.fehler(f"{pfad}.id", f"muss mit der Kennung der Karte beginnen ({kennung}-C..).")
    p.text(behauptung, "statement", pfad, 15, 800)
    p.wahl(behauptung, "claim_type", pfad, CLAIM_TYPES)
    stellen = p.liste(behauptung, "source_locations", pfad, 0, 10)
    for index, stelle in enumerate(stellen or ()):
        wo = f"{pfad}.source_locations[{index}]"
        if p.objekt(stelle, wo, (), (*_STELLEN, "note")) is None:
            continue
        for name in (*_STELLEN, "note"):
            p.text(stelle, name, wo, 1, 200)
        if not any(name in stelle for name in _STELLEN):
            p.fehler(wo, "braucht mindestens eine Angabe aus: " + ", ".join(_STELLEN) + ".")
    for index, zahl in enumerate(p.liste(behauptung, "reported_numbers", pfad, 0, 20) or ()):
        wo = f"{pfad}.reported_numbers[{index}]"
        if p.objekt(zahl, wo, ("name", "value", "unit")) is None:
            continue
        p.text(zahl, "name", wo, 1, 120)
        p.text(zahl, "unit", wo, 1, 40)
        if "value" in zahl and not _endliche_zahl(zahl["value"]):
            p.fehler(f"{wo}.value", "muss eine Zahl sein (mit Punkt statt Komma, ohne Anführungszeichen).")
    if "evidence" in behauptung:
        _pruefe_beleglage(p, behauptung["evidence"], f"{pfad}.evidence")
    status = p.wahl(behauptung, "review_status", pfad, REVIEW_STATUS)
    pruefung = behauptung.get("review")
    if "review" in behauptung and p.objekt(pruefung, f"{pfad}.review", ("by", "at"), ("note",)) is not None:
        p.name(pruefung, "by", f"{pfad}.review")
        p.tag(pruefung, "at", f"{pfad}.review")
        p.text(pruefung, "note", f"{pfad}.review", 1, 800)
    if status == "draft" and "review" in behauptung:
        p.fehler(f"{pfad}.review", "ein Entwurf (draft) hat noch keine Prüfung. Entweder review weglassen oder "
                                   "review_status auf verified oder rejected setzen.")
    if status in ("verified", "rejected") and "review" not in behauptung:
        p.fehler(f"{pfad}.review", "fehlt. Wer hat wann geprüft? Zum Beispiel {\"by\": \"Awa\", \"at\": "
                                   "\"2026-12-07\"}.")
    if status == "verified" and stellen is not None and not stellen:
        p.fehler(f"{pfad}.source_locations", "eine bestätigte Behauptung braucht mindestens eine Fundstelle.")
    if (status in ("verified", "rejected") and isinstance(pruefung, dict) and isinstance(erfassung, dict)
            and erfassung.get("method") == "assistant_suggestion"
            and _gleicher_name(pruefung.get("by"), erfassung.get("by"))):
        p.fehler(f"{pfad}.review.by", "einen Vorschlag des Assistenten muss jemand anderes prüfen als der, "
                                      "der ihn geschrieben hat.")
    return nummer


def pruefe(karte) -> list:
    """Alle Fehler einer Karte als deutsche Sätze. Eine leere Liste heißt: Die Karte ist gültig."""
    p = _Pruefer()
    if p.objekt(karte, "", _PFLICHT, _FREI) is None:
        return p.probleme
    try:
        json.dumps(karte, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError:
        p.fehler("Karte", "enthält ein unvollständiges Sonderzeichen (eine einzelne \\ud...-Angabe in der Datei). "
                          "Bitte das Zeichen direkt eintippen oder die Angabe löschen.")
    except (TypeError, ValueError, RecursionError):
        pass                                                 # kein JSON-Wert: das melden die Feldprüfungen
    for name, soll in (("schema", SCHEMA), ("contract_version", 1), ("record_type", "publication")):
        if name in karte and (type(karte[name]) is not type(soll) or karte[name] != soll):
            p.fehler(name, f"muss genau {json.dumps(soll)} sein.")
    kennung = karte.get("id")
    if "id" in karte and not (isinstance(kennung, str) and _KENNUNG.fullmatch(kennung)):
        p.fehler("id", "muss PRO-PUB- (echter Artikel) oder PRO-UEB- (erfundene Übungskarte) und vier Ziffern "
                       "sein, zum Beispiel PRO-PUB-0001.")
        kennung = None
    fassung = karte.get("version")
    if "version" in karte and not (_ganzzahl(fassung) and 1 <= fassung <= 999):
        p.fehler("version", "muss eine ganze Zahl von 1 bis 999 sein (ohne Anführungszeichen).")
        fassung = None
    _pruefe_quelle(p, karte, kennung)
    p.text(karte, "title", "", 1, 240)
    p.text(karte, "citation", "", 1, 4000)
    for index, autor in enumerate(p.liste(karte, "authors", "", 1, 50) or ()):
        p.text_wert(autor, f"authors[{index}]", 1, 200)
    naechstes = date.today().year + 1
    if "year" in karte and not (_ganzzahl(karte["year"]) and 1600 <= karte["year"] <= naechstes):
        p.fehler("year", f"muss ein Jahr zwischen 1600 und {naechstes} sein (ohne Anführungszeichen).")
    p.wahl(karte, "edition", "", EDITIONS)
    p.wahl(karte, "peer_review", "", PEER_REVIEW)
    erfassung = karte.get("extraction")
    if "extraction" in karte and p.objekt(erfassung, "extraction", ("method", "by", "at", "basis")) is not None:
        p.wahl(erfassung, "method", "extraction", METHODS)
        p.name(erfassung, "by", "extraction")
        p.tag(erfassung, "at", "extraction")
        p.wahl(erfassung, "basis", "extraction", BASES)
    ideen = p.liste(karte, "idea_refs", "", 0, 20)
    for index, idee in enumerate(ideen or ()):
        if not (isinstance(idee, str) and _IDEE.fullmatch(idee)):
            p.fehler(f"idea_refs[{index}]", "muss die Nummer einer Ideenkarte sein, zum Beispiel I-20261129-1.")
    if ideen and len(set(map(str, ideen))) != len(ideen):
        p.fehler("idea_refs", "nennt eine Ideenkarte doppelt.")
    if fassung == 1 and "change_note" in karte:
        p.fehler("change_note", "gehört erst zu einer Berichtigung (version 2 und höher). Bei version 1 weglassen.")
    if fassung is not None and fassung > 1:
        if "change_note" not in karte:
            p.fehler("change_note", "fehlt. Ab version 2 bitte kurz sagen, was sich geändert hat.")
        p.text(karte, "change_note", "", 15, 800)
    nummern = []
    for index, behauptung in enumerate(p.liste(karte, "claims", "", 0, 30) or ()):
        nummer = _pruefe_behauptung(p, behauptung, f"claims[{index}]", kennung, erfassung)
        if nummer is not None and nummer in nummern:
            p.fehler(f"claims[{index}].id", f"{nummer} gibt es auf dieser Karte schon.")
        nummern.append(nummer)
    return p.probleme


def _ohne_doppelte(paare):
    ergebnis = {}
    for name, wert in paare:
        if name in ergebnis:
            raise ValueError(f"Das Feld \"{name}\" steht doppelt in der Datei. Bitte eines davon löschen.")
        ergebnis[name] = wert
    return ergebnis


def _keine_sonderzahl(name):
    raise ValueError(f"\"{name}\" ist keine erlaubte Zahl.")


def _ganze_zahl(text):
    if len(text.lstrip("-")) > 300:
        raise ValueError("Eine Zahl in der Datei hat mehr als 300 Stellen. Das ist sicher ein Tippfehler.")
    return int(text)


def lade(pfad) -> dict:
    """Eine Kartendatei lesen. Meldet verständlich, wenn die Datei fehlt, falsch gespeichert oder kein JSON ist."""
    pfad = Path(pfad)
    if not pfad.is_file():
        raise ValueError(f"Die Kartendatei {pfad} gibt es nicht.")
    roh = pfad.read_bytes()
    if len(roh) > MAX_BYTES:
        raise ValueError(f"{pfad.name} ist größer als {MAX_BYTES // 1024} KB. Eine Karte enthält nur Angaben zum "
                         "Artikel, keinen Volltext.")
    if roh[:2] in (b"\xff\xfe", b"\xfe\xff") or b"\x00" in roh[:200]:
        raise ValueError(f"{pfad.name} ist als UTF-16 gespeichert (das macht PowerShell bei der Umleitung mit >). "
                         "Bitte im Editor über \"Speichern unter\" die Kodierung UTF-8 wählen.")
    try:
        text = roh.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError(f"{pfad.name} ist nicht als UTF-8 gespeichert. Bitte im Editor über \"Speichern unter\" "
                         "die Kodierung UTF-8 wählen.") from None
    try:
        karte = json.loads(text, object_pairs_hook=_ohne_doppelte, parse_constant=_keine_sonderzahl,
                           parse_int=_ganze_zahl)
    except json.JSONDecodeError as fehler:
        raise ValueError(f"{pfad.name} ist kein gültiges JSON (Zeile {fehler.lineno}, Spalte {fehler.colno}). Oft "
                         "fehlt dort ein Komma oder ein Anführungszeichen, oder hinter dem letzten Eintrag steht "
                         "ein Komma zu viel.") from None
    except RecursionError:
        raise ValueError(f"{pfad.name} ist zu tief verschachtelt.") from None
    if not isinstance(karte, dict):
        raise ValueError(f"{pfad.name} muss ein JSON-Objekt in geschweiften Klammern sein.")
    return karte


def teile(karte) -> tuple:
    """Titel und Registerinhalt einer gültigen Karte: der Inhalt der Datei ohne Titel, plus der Fundort."""
    body = json.loads(json.dumps({name: wert for name, wert in karte.items() if name != "title"}))
    body["locator"] = fundort(karte)
    return karte["title"], body


def karte_aus(titel, body) -> dict:
    """Aus einem gespeicherten Eintrag wieder eine Karte machen (Umkehrung von teile)."""
    return {**json.loads(json.dumps(body)), "title": titel}


def zusammenfassung(karte) -> dict:
    stati = [behauptung.get("review_status") for behauptung in karte.get("claims", ())]
    return {"claims": len(stati), **{status: stati.count(status) for status in REVIEW_STATUS}}


def hinweise(karte) -> list:
    """Was an der Beleglage schwach ist. Wird bei jeder Anzeige neu berechnet und nie gespeichert."""
    liste = []
    if karte.get("synthetic"):
        liste.append("Erfundene Übungskarte, kein echter Artikel.")
    if karte.get("peer_review") != "verified":
        liste.append("Begutachtung (Peer Review) ist nicht belegt.")
    grundlage = (karte.get("extraction") or {}).get("basis")
    if grundlage == "abstract_only":
        liste.append("Die Karte beruht nur auf der Zusammenfassung des Artikels.")
    if grundlage == "secondary_source":
        liste.append("Die Karte beruht auf einer Quelle aus zweiter Hand, nicht auf dem Artikel selbst.")
    for behauptung in karte.get("claims", ()):
        kurz = str(behauptung.get("id", "?")).rsplit("-", 1)[-1]
        beleg = behauptung.get("evidence") or {}
        if behauptung.get("review_status") == "draft":
            liste.append(f"{kurz}: noch nicht von einem Menschen bestätigt (Entwurf).")
        if beleg.get("sample") == "not_reported":
            liste.append(f"{kurz}: Testzeitraum der Autoren nicht berichtet.")
        if beleg.get("costs") == "gross":
            liste.append(f"{kurz}: ohne Handelskosten berichtet.")
        if beleg.get("costs") == "not_reported":
            liste.append(f"{kurz}: Handelskosten nicht berichtet.")
        wort = {"not_searched": "Replikationen nicht gesucht.", "none_found": "keine unabhängige Replikation gefunden.",
                "mixed": "Replikationen sind uneinheitlich.",
                "contradicts": "Replikationen widersprechen der Behauptung."}.get(beleg.get("replication"))
        if wort:
            liste.append(f"{kurz}: {wort}")
        wort = {"unavailable": "Daten sind nicht zu bekommen.",
                "unknown": "unklar, ob man an die Daten kommt."}.get(beleg.get("data_availability"))
        if wort:
            liste.append(f"{kurz}: {wort}")
    return liste


class KartenFehler(ValueError):
    """Eine Karte ist ungültig. Die Meldung nennt alle Fehler, je einen pro Zeile."""

    def __init__(self, probleme):
        self.probleme = list(probleme)
        anzahl = "einen Fehler" if len(self.probleme) == 1 else f"{len(self.probleme)} Fehler"
        super().__init__(f"Die Karte hat {anzahl}:\n" + "\n".join(f"  - {zeile}" for zeile in self.probleme))


def verlange_gueltig(karte) -> dict:
    probleme = pruefe(karte)
    if probleme:
        raise KartenFehler(probleme)
    return karte
