"""
Nachrichten sammeln (Kategorie E, Idee 41: Global News Aggregator)
==================================================================

Quellen, die hier eingebaut sind - alle frei nutzbar:
  GDELT DOC 2.0 API   Weltweite Online-Nachrichten in ~65 Sprachen, alle 15 Minuten aktualisiert.
                      Wir bekommen nur Titel, Link, Sprache, Land und 'seendate' (wann GDELT den
                      Artikel gesehen hat) - KEINE Artikeltexte. Die API reicht ca. 3 Monate zurueck,
                      hoechstens 250 Treffer pro Abfrage. Bitte hoechstens 1 Abfrage alle 5 Sekunden.
  RSS/Atom-Feeds      z. B. Pressemitteilungen von Fed, EZB und SEC (amtliche Primaerquellen).

Lizenz: Wir laden NIE Artikelseiten von Zeitungen herunter, sondern nur Metadaten (Titel, Link,
Zeit). Fuer Seiten mit Bezahlschranke und Nutzungsbedingungen gegen automatisches Auslesen (z. B.
Wall Street Journal) wird nicht einmal das gespeichert: GESPERRTE_DOMAINS filtert sie heraus.
Die Liste ist ein Startpunkt, keine Rechtsberatung - vor jeder neuen Quelle die Bedingungen lesen.

Zeitpunkte (siehe meldung.py, Idee 45):
  GDELT: veroeffentlicht = erfasst = seendate. Das ist die Zeit, zu der GDELT den Artikel gesehen
         hat - im Backtest mindestens 15 Minuten Verzoegerung dazurechnen (GDELT_VERZOEGERUNG).
  RSS:   veroeffentlicht = Angabe im Feed, erfasst = Zeitpunkt UNSERES Abrufs. Darum lohnt es sich,
         Feeds regelmaessig abzurufen und ins Archiv zu schreiben: nur so entsteht ein ehrlicher
         Verlauf, wann wir was wussten.

Werkzeuge:
  gdelt_url(), hole_gdelt(), gdelt_parsen()
  hole_rss(), rss_parsen(), FREIE_FEEDS
  sammle()            mehrere Abrufe -> eine bereinigte Liste (gleiche URL nur einmal, Sperrliste)
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Iterable

from nachrichten.meldung import UTC, Meldung, domain, zeit_utc, zusammenfuehren

GDELT_API = "https://api.gdeltproject.org/api/v2/doc/doc"
GDELT_VERZOEGERUNG = timedelta(minutes=15)
GDELT_PAUSE_SEKUNDEN = 5.0
BENUTZERKENNUNG = "Argos-Lernprojekt/1.0 (privates Forschungsprojekt)"

# Bezahlschranke / Nutzungsbedingungen gegen automatisches Auslesen -> nicht speichern.
GESPERRTE_DOMAINS = frozenset({
    "wsj.com", "dowjones.com", "barrons.com", "marketwatch.com", "ft.com", "bloomberg.com",
    "economist.com", "nytimes.com", "handelsblatt.com", "faz.net",
})

# Amtliche Feeds (Primaerquellen). Aus der Cloud-Umgebung nicht erreichbar - auf deinem Laptop
# einmal mit `python -m nachrichten.starten --rss` ausprobieren.
FREIE_FEEDS = {
    "Fed Pressemitteilungen": "https://www.federalreserve.gov/feeds/press_all.xml",
    "EZB Presse": "https://www.ecb.europa.eu/rss/press.html",
    "SEC Pressemitteilungen": "https://www.sec.gov/news/pressreleases.rss",
}

SPRACHEN = {   # GDELT schreibt Sprachen aus, wir nutzen ISO-Kuerzel
    "english": "en", "german": "de", "french": "fr", "spanish": "es", "italian": "it",
    "portuguese": "pt", "dutch": "nl", "russian": "ru", "chinese": "zh", "japanese": "ja",
    "arabic": "ar", "turkish": "tr", "polish": "pl", "korean": "ko", "hindi": "hi",
    "ukrainian": "uk", "swedish": "sv", "norwegian": "no", "danish": "da", "czech": "cs",
}


def ist_gesperrt(url_oder_domain: str, gesperrt: Iterable[str] = GESPERRTE_DOMAINS) -> bool:
    d = domain(url_oder_domain) if "/" in url_oder_domain else url_oder_domain.lower()
    return any(d == g or d.endswith("." + g) for g in gesperrt)


# ===========================================================================
# GDELT
# ===========================================================================
def gdelt_url(suche: str, start: datetime | None = None, ende: datetime | None = None,
              max_treffer: int = 250, sprache: str | None = None, zeitraum: str | None = None) -> str:
    """Baut die Abfrage-URL. Beispiele fuer 'suche':
         'gold'                         ein Wort
         '"interest rate" fed'          Wortgruppe in Anfuehrungszeichen plus Wort
         '(gold OR silver) sourcelang:german'
       Entweder start/ende (UTC) ODER zeitraum (z. B. '24h', '7d') angeben."""
    q = suche + (f" sourcelang:{sprache}" if sprache else "")
    p = {"query": q, "mode": "artlist", "format": "json",
         "maxrecords": str(max(1, min(250, max_treffer))), "sort": "dateasc"}
    if zeitraum:
        p["timespan"] = zeitraum
    if start is not None:
        p["startdatetime"] = zeit_utc(start).strftime("%Y%m%d%H%M%S")
    if ende is not None:
        p["enddatetime"] = zeit_utc(ende).strftime("%Y%m%d%H%M%S")
    return GDELT_API + "?" + urllib.parse.urlencode(p)


def gdelt_parsen(antwort: dict | str, abgerufen: datetime | None = None) -> list[Meldung]:
    """GDELT-JSON -> Meldungen. 'abgerufen' wird nur gebraucht, falls ein seendate fehlt."""
    if isinstance(antwort, str):
        antwort = json.loads(antwort) if antwort.strip() else {}
    erg = []
    for a in antwort.get("articles", []) or []:
        url, titel = a.get("url", ""), (a.get("title") or "").strip()
        gesehen = zeit_utc(a.get("seendate")) if a.get("seendate") else abgerufen
        if not url or not titel or gesehen is None:
            continue
        erg.append(Meldung(
            titel=titel, quelle=a.get("domain") or domain(url), url=url,
            veroeffentlicht=gesehen, erfasst=gesehen,
            sprache=SPRACHEN.get((a.get("language") or "").lower(), (a.get("language") or "")[:2].lower()),
            land=a.get("sourcecountry") or "", herkunft="gdelt"))
    return erg


def _abruf(url: str, versuche: int = 3, timeout: float = 30.0) -> str:
    anfrage = urllib.request.Request(url, headers={"User-Agent": BENUTZERKENNUNG})
    letzter = None
    for i in range(versuche):
        try:
            with urllib.request.urlopen(anfrage, timeout=timeout) as r:
                return r.read().decode(r.headers.get_content_charset() or "utf-8", errors="replace")
        except (urllib.error.URLError, TimeoutError) as e:
            letzter = e
            code = getattr(e, "code", None)
            if code is not None and 400 <= code < 500 and code != 429:
                break                       # Fehler in der Anfrage: Wiederholen hilft nicht
            time.sleep(GDELT_PAUSE_SEKUNDEN * (i + 1))
    raise ConnectionError(f"Abruf fehlgeschlagen: {url}\n  Grund: {letzter}")


def hole_gdelt(suche: str, start=None, ende=None, max_treffer: int = 250, sprache: str | None = None,
               zeitraum: str | None = None) -> list[Meldung]:
    """Fragt GDELT ab (braucht Internet). Wartet danach 5 Sekunden, damit wir GDELT nicht ueberlasten."""
    roh = _abruf(gdelt_url(suche, start, ende, max_treffer, sprache, zeitraum))
    time.sleep(GDELT_PAUSE_SEKUNDEN)
    try:
        return gdelt_parsen(roh, abgerufen=datetime.now(UTC))
    except json.JSONDecodeError:
        # GDELT antwortet bei Problemen mit Klartext, z. B. "Please limit requests..."
        raise ConnectionError(f"GDELT hat kein JSON geliefert: {roh[:200]!r}") from None


# ===========================================================================
# RSS / Atom
# ===========================================================================
def _feld(element, *namen) -> str:
    for n in namen:
        for kind in element:
            if kind.tag.split("}")[-1] == n and (kind.text or kind.attrib.get("href")):
                return (kind.text or kind.attrib.get("href") or "").strip()
    return ""


def _rss_zeit(text: str):
    if not text:
        return None
    try:
        z = parsedate_to_datetime(text)             # RSS: 'Wed, 19 Nov 2026 14:00:00 GMT'
        if z.tzinfo is None:
            z = z.replace(tzinfo=UTC)               # RFC 822 ohne Zone bedeutet laut Norm UTC (-0000)
        return z.astimezone(UTC)
    except (TypeError, ValueError):
        pass
    try:
        return zeit_utc(text)                       # Atom: '2026-11-19T14:00:00Z'
    except ValueError:
        return None


def rss_parsen(xml_text: str, quelle: str = "", abgerufen: datetime | None = None,
               sprache: str = "") -> list[Meldung]:
    """RSS 2.0 oder Atom -> Meldungen. erfasst = abgerufen (Zeitpunkt unseres Abrufs)."""
    abgerufen = abgerufen or datetime.now(UTC)
    wurzel = ET.fromstring(xml_text)
    eintraege = [e for e in wurzel.iter() if e.tag.split("}")[-1] in ("item", "entry")]
    erg = []
    for e in eintraege:
        titel = _feld(e, "title")
        link = _feld(e, "link", "guid", "id")
        roh_zeit = _feld(e, "pubDate", "published", "date", "issued")
        zeit = _rss_zeit(roh_zeit)
        akt = _rss_zeit(_feld(e, "updated", "modified"))
        if not titel or zeit is None:
            continue
        nur_datum = bool(roh_zeit) and len(roh_zeit.strip()) <= 10      # '2026-11-19'
        erg.append(Meldung(
            titel=titel, text=_ohne_html(_feld(e, "description", "summary", "content")),
            quelle=quelle or domain(link), url=link, veroeffentlicht=zeit, erfasst=abgerufen,
            aktualisiert=akt if akt and akt > zeit else None, nur_datum=nur_datum,
            sprache=sprache, herkunft="rss"))
    return erg


def _ohne_html(text: str) -> str:
    import html
    import re
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())


def hole_rss(url: str, sprache: str = "") -> list[Meldung]:
    """Holt einen Feed (braucht Internet)."""
    jetzt = datetime.now(UTC)
    return rss_parsen(_abruf(url), quelle=domain(url), abgerufen=jetzt, sprache=sprache)


# ===========================================================================
# Zusammenfuehren
# ===========================================================================
def sammle(*listen: Iterable[Meldung], gesperrt: Iterable[str] = GESPERRTE_DOMAINS) -> tuple[list[Meldung], dict]:
    """Mehrere Abrufe -> eine Liste: gleiche Meldung (gleiche id/URL) nur einmal, mit dem
    fruehesten Erfassungszeitpunkt; gesperrte Domains werden verworfen.
    Rueckgabe: (Meldungen nach Zeit sortiert, Statistik)."""
    gesperrt = frozenset(gesperrt)
    bestand: dict[str, Meldung] = {}
    stat = {"eingang": 0, "gesperrt": 0, "doppelte_url": 0}
    for liste in listen:
        for m in liste:
            stat["eingang"] += 1
            if ist_gesperrt(m.url or m.quelle, gesperrt) or ist_gesperrt(m.quelle, gesperrt):
                stat["gesperrt"] += 1
                continue
            if m.id in bestand:
                stat["doppelte_url"] += 1
                bestand[m.id] = zusammenfuehren(bestand[m.id], m)
            else:
                bestand[m.id] = m
    erg = sorted(bestand.values(), key=lambda x: (x.veroeffentlicht, x.id))
    stat["behalten"] = len(erg)
    return erg, stat
