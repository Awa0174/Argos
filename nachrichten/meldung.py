"""
Meldungen und ihre Zeitpunkte (Kategorie E, Idee 45: News Timing Intelligence)
==============================================================================

Die wichtigste Frage bei Nachrichten im Backtest ist nicht "was stand drin?", sondern
"WANN haette ich das wirklich wissen koennen?". Wer das falsch macht, handelt im Backtest auf
Meldungen, die es zu dem Zeitpunkt noch gar nicht gab - und die Strategie sieht grossartig aus,
obwohl sie live nichts taugt.

Jede Meldung hat deshalb bis zu drei Zeitpunkte (alle in UTC):
  veroeffentlicht  Was die Quelle als Erscheinungszeit angibt. Kann geschoent oder spaeter
                   geaendert sein, und manchmal ist nur das Datum bekannt (nur_datum=True).
  erfasst          Wann ein Sammler (GDELT oder wir selbst) die Meldung wirklich gesehen hat.
                   Das ist der ehrlichste Zeitpunkt, den wir haben.
  aktualisiert     Letzte Aenderung laut Quelle. Wir speichern meistens nur die LETZTE Fassung
                   eines Textes - die gab es erst ab diesem Zeitpunkt.

Daraus: verfuegbar_ab() = der spaeteste der Zeitpunkte, die fuer den genutzten Inhalt gelten,
plus eine Verzoegerung fuer Abruf und Verarbeitung. Nur Datum bekannt -> erst am Tagesende.

Werkzeuge:
  Meldung                  eine Nachricht (Titel, Text, Quelle, Zeitpunkte, Sprache ...)
  meldungs_id(), url_normalisieren()   stabile Kennung, gleiche URL = gleiche Meldung
  zeit_utc()               Zeitangaben einlesen; ohne Zeitzone gibt es einen Fehler statt Raten
  verfuegbar_ab()          Zeitpunkt, ab dem die Meldung nutzbar war
  zeitqualitaet()          Warnungen zu verdaechtigen Zeitstempeln
  stand_zum_zeitpunkt()    nur die Meldungen, die um t schon verfuegbar waren
  auf_handelstage()        Meldung -> erster Handelstag, an dessen Schluss sie bekannt war
  pruefe_nachrichten_lookahead()  Test: benutzt ein Merkmal Meldungen aus der Zukunft?
  als_tabelle(), aus_tabelle(), speichere_archiv(), lade_archiv()
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import pandas as pd

UTC = timezone.utc
_TRACKING = ("utm_", "fbclid", "gclid", "mc_cid", "mc_eid", "ocid", "cmpid", "smid", "ref")


# ===========================================================================
# Zeit
# ===========================================================================
def zeit_utc(wert, naiv_ist: str | None = None) -> datetime | None:
    """Zeitangabe -> datetime in UTC.
    Akzeptiert datetime, pandas.Timestamp, ISO-Text ('2026-11-19T08:30:00Z', '+01:00') und das
    GDELT-Format '20261119T083000Z'. Zeiten OHNE Zeitzone sind gefaehrlich (8:30 in New York ist
    14:30 in Berlin) - dann gibt es einen Fehler, ausser du sagst mit naiv_ist="UTC" oder
    naiv_ist="Europe/Berlin", was gemeint ist."""
    if wert is None or (isinstance(wert, float) and pd.isna(wert)) or wert is pd.NaT:
        return None
    if isinstance(wert, str):
        w = wert.strip()
        if not w:
            return None
        if len(w) == 16 and w[8] == "T" and w.endswith("Z") and w[:8].isdigit():     # GDELT
            w = f"{w[:4]}-{w[4:6]}-{w[6:8]}T{w[9:11]}:{w[11:13]}:{w[13:15]}+00:00"
        ts = pd.Timestamp(w.replace("Z", "+00:00"))
    else:
        ts = pd.Timestamp(wert)
    if ts.tzinfo is None:
        if naiv_ist is None:
            raise ValueError(f"Zeit ohne Zeitzone: {wert!r}. Gib naiv_ist='UTC' (oder z. B. "
                             "'America/New_York') an, damit nichts verschoben wird.")
        ts = ts.tz_localize(naiv_ist)
    return ts.tz_convert("UTC").to_pydatetime()


def _iso(z: datetime | None) -> str | None:
    return None if z is None else z.astimezone(UTC).isoformat().replace("+00:00", "Z")


# ===========================================================================
# Kennung
# ===========================================================================
def url_normalisieren(url: str) -> str:
    """Gleiche Seite = gleicher Text: ohne https/www, ohne Tracking-Parameter, ohne #Anker."""
    if not url:
        return ""
    teile = urlsplit(url.strip())
    host = teile.netloc.lower().removeprefix("www.").removeprefix("m.")
    pfad = teile.path.rstrip("/") or "/"
    query = urlencode(sorted((k, v) for k, v in parse_qsl(teile.query)
                             if not k.lower().startswith(_TRACKING)))
    return urlunsplit(("", host, pfad, query, "")).lstrip("/")


def domain(url: str) -> str:
    """'https://www.reuters.com/markets/...' -> 'reuters.com'"""
    return urlsplit(url.strip()).netloc.lower().removeprefix("www.").removeprefix("m.") if url else ""


def meldungs_id(url: str = "", quelle: str = "", titel: str = "", veroeffentlicht=None) -> str:
    """Stabile Kennung: aus der normalisierten URL, sonst aus Quelle + Titel + Zeit."""
    schluessel = url_normalisieren(url) or f"{quelle}|{titel.strip().lower()}|{_iso(zeit_utc(veroeffentlicht, 'UTC'))}"
    return hashlib.blake2b(schluessel.encode("utf-8"), digest_size=8).hexdigest()


# ===========================================================================
# Die Meldung
# ===========================================================================
@dataclass(frozen=True)
class Meldung:
    titel: str
    quelle: str                          # Domain, z. B. "reuters.com"
    veroeffentlicht: datetime            # UTC
    text: str = ""
    url: str = ""
    erfasst: datetime | None = None      # UTC, wann ein Sammler sie gesehen hat
    aktualisiert: datetime | None = None
    nur_datum: bool = False              # Quelle kennt nur den Tag, keine Uhrzeit
    sprache: str = ""                    # ISO-Kuerzel: "de", "en", "fr" ... ("" = unbekannt)
    land: str = ""
    herkunft: str = ""                   # "gdelt", "rss", "manuell", "demo"
    id: str = field(default="")
    titel_ab: datetime | None = None

    def __post_init__(self):
        for name in ("veroeffentlicht", "erfasst", "aktualisiert", "titel_ab"):
            wert = getattr(self, name)
            if wert is None:
                continue
            if isinstance(wert, datetime) and wert.tzinfo is not None:
                object.__setattr__(self, name, wert.astimezone(UTC))
            else:
                object.__setattr__(self, name, zeit_utc(wert))
        if self.veroeffentlicht is None:
            raise ValueError(f"Meldung ohne Veroeffentlichungszeit: {self.titel!r}")
        if not self.quelle and self.url:
            object.__setattr__(self, "quelle", domain(self.url))
        if not self.id:
            object.__setattr__(self, "id", meldungs_id(self.url, self.quelle, self.titel, self.veroeffentlicht))

    @property
    def inhalt(self) -> str:
        """Titel und Text zusammen - das, was analysiert wird."""
        return f"{self.titel}\n{self.text}".strip()


def verfuegbar_ab(m: Meldung, verzoegerung: timedelta = timedelta(0), nur_titel: bool = False) -> datetime:
    """Ab wann haette man die Meldung (so wie gespeichert) wirklich nutzen koennen?
      - der spaetere Zeitpunkt aus 'veroeffentlicht' und 'erfasst' (wir koennen nichts lesen,
        was noch nicht erschienen ist, und nichts, was wir noch nicht gesehen haben)
      - nur Datum bekannt: erst ab Ende dieses Tages (23:59:59 UTC)
      - mit Text und 'aktualisiert': erst ab der Aktualisierung, denn gespeichert ist meist die
        letzte Fassung. nur_titel=True, wenn du NUR den Titel nutzt und der sich nie aendert.
      - plus Verzoegerung (Abruf, Verarbeitung; bei GDELT mindestens 15 Minuten)."""
    t = m.veroeffentlicht
    if m.nur_datum:
        t = t.replace(hour=23, minute=59, second=59, microsecond=0)
    if m.erfasst is not None and m.erfasst > t:
        t = m.erfasst
    if not nur_titel and m.aktualisiert is not None and m.aktualisiert > t:
        t = m.aktualisiert
    if m.titel_ab is not None:
        t = max(t, m.titel_ab)
    return t + verzoegerung


def zeitqualitaet(m: Meldung, spaet_ab: timedelta = timedelta(hours=1),
                  jetzt: datetime | None = None) -> list[str]:
    """Warnungen zu den Zeitstempeln einer Meldung (leere Liste = alles plausibel)."""
    w = []
    if m.nur_datum:
        w.append("nur Datum bekannt: Uhrzeit unbekannt, erst ab Tagesende nutzbar")
    if m.erfasst is not None:
        abstand = m.erfasst - m.veroeffentlicht
        if abstand > spaet_ab and not m.nur_datum:
            w.append(f"spaet erfasst ({abstand}): Backtest mit 'veroeffentlicht' waere zu optimistisch")
        if abstand < -timedelta(minutes=5):
            w.append("erfasst VOR der angeblichen Veroeffentlichung: Zeitstempel der Quelle unzuverlaessig")
    else:
        w.append("kein Erfassungszeitpunkt: nur die Angabe der Quelle, nicht nachpruefbar")
    if m.aktualisiert is not None and m.aktualisiert < m.veroeffentlicht - timedelta(minutes=1):
        w.append("aktualisiert vor veroeffentlicht: widerspruechliche Zeitstempel")
    if jetzt is not None and m.veroeffentlicht > jetzt + timedelta(minutes=5):
        w.append("Veroeffentlichung liegt in der Zukunft")
    if m.veroeffentlicht.hour == 0 and m.veroeffentlicht.minute == 0 and m.veroeffentlicht.second == 0 and not m.nur_datum:
        w.append("Uhrzeit genau 00:00: vermutlich nur Datum bekannt (nur_datum=True setzen?)")
    return w


def stand_zum_zeitpunkt(meldungen: Iterable[Meldung], t, verzoegerung: timedelta = timedelta(0),
                        nur_titel: bool = False) -> list[Meldung]:
    """Nur die Meldungen, die zum Zeitpunkt t schon verfuegbar waren (verfuegbar_ab <= t)."""
    t = zeit_utc(t)
    return [m for m in meldungen if verfuegbar_ab(m, verzoegerung, nur_titel) <= t]


def auf_handelstage(zeitpunkte: Iterable[datetime], handelstage: pd.DatetimeIndex,
                    schluss: str = "16:00", zeitzone: str = "America/New_York") -> pd.DatetimeIndex:
    """Ordnet jedem Zeitpunkt den ERSTEN Handelstag zu, an dessen Schlusskurs er schon bekannt war.
    Beispiel (Schluss 16:00 New York): Meldung um 15:30 New York -> derselbe Tag;
    um 16:05 -> naechster Handelstag; am Samstag -> Montag. Danach liegt nichts mehr -> NaT.
    So passt es zu den Strategien in validierung.py: entschieden wird mit dem Schlusskurs."""
    tage = pd.DatetimeIndex(handelstage).normalize()
    if tage.tz is not None:
        tage = tage.tz_localize(None)
    std, minute = (int(x) for x in schluss.split(":"))
    schlusszeiten = (tage + pd.Timedelta(hours=std, minutes=minute)).tz_localize(zeitzone).tz_convert("UTC")
    zp = pd.DatetimeIndex([pd.Timestamp(zeit_utc(z)) for z in zeitpunkte])
    if len(zp) == 0:
        return pd.DatetimeIndex([])
    pos = schlusszeiten.searchsorted(zp, side="left")
    return pd.DatetimeIndex([tage[p] if p < len(tage) else pd.NaT for p in pos])


def pruefe_nachrichten_lookahead(merkmal: Callable[[list[Meldung], datetime], object],
                                 meldungen: list[Meldung], zeitpunkte: Iterable,
                                 verzoegerung: timedelta = timedelta(0), toleranz: float = 1e-9) -> list[str]:
    """Wie pruefe_lookahead() in validierung.py, aber fuer Nachrichten.
    merkmal(meldungen, t) -> Zahl (oder etwas Vergleichbares) fuer den Zeitpunkt t.
    Es wird einmal mit ALLEN Meldungen und einmal nur mit denen berechnet, die um t verfuegbar
    waren. Sind die Ergebnisse verschieden, schaut das Merkmal in die Zukunft.
    Rueckgabe: Liste der Abweichungen (leer = bestanden)."""
    fehler = []
    for t in zeitpunkte:
        t = zeit_utc(t)
        a = merkmal(meldungen, t)
        b = merkmal(stand_zum_zeitpunkt(meldungen, t, verzoegerung), t)
        gleich = (abs(float(a) - float(b)) <= toleranz) if _ist_zahl(a) and _ist_zahl(b) else a == b
        if _ist_zahl(a) and _ist_zahl(b) and pd.isna(a) and pd.isna(b):
            gleich = True
        if not gleich:
            fehler.append(f"{_iso(t)}: mit allen Meldungen {a!r}, nur mit damals bekannten {b!r}")
    return fehler


def _ist_zahl(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


# ===========================================================================
# Tabelle und Archiv
# ===========================================================================
SPALTEN = ["id", "titel", "text", "quelle", "url", "veroeffentlicht", "erfasst", "aktualisiert",
           "nur_datum", "sprache", "land", "herkunft", "titel_ab"]


def als_tabelle(meldungen: Iterable[Meldung], verzoegerung: timedelta = timedelta(0)) -> pd.DataFrame:
    """Meldungen -> DataFrame (eine Zeile je Meldung) mit Spalte verfuegbar_ab, sortiert danach."""
    zeilen = []
    for m in meldungen:
        z = {k: getattr(m, k) for k in SPALTEN}
        z["verfuegbar_ab"] = verfuegbar_ab(m, verzoegerung)
        zeilen.append(z)
    df = pd.DataFrame(zeilen, columns=SPALTEN + ["verfuegbar_ab"])
    for k in ("veroeffentlicht", "erfasst", "aktualisiert", "verfuegbar_ab"):
        df[k] = pd.to_datetime(df[k], utc=True)
    return df.sort_values(["verfuegbar_ab", "id"], kind="stable").reset_index(drop=True)


def aus_tabelle(df: pd.DataFrame) -> list[Meldung]:
    erg = []
    for z in df.to_dict("records"):
        werte = {k: z.get(k) for k in SPALTEN if k in z}
        for k in ("erfasst", "aktualisiert", "titel_ab"):
            if werte.get(k) is not None and pd.isna(werte[k]):
                werte[k] = None
        for k in ("text", "url", "sprache", "land", "herkunft", "id"):
            if werte.get(k) is None or (isinstance(werte.get(k), float) and pd.isna(werte[k])):
                werte[k] = ""
        werte["nur_datum"] = bool(werte.get("nur_datum") or False)
        erg.append(Meldung(**werte))
    return erg


def zusammenfuehren(alt: Meldung, neu: Meldung) -> Meldung:
    """Dieselbe Meldung zweimal gesehen: den FRUEHESTEN Erfassungszeitpunkt behalten (der zaehlt
    fuer die Verfuegbarkeit), Text und 'aktualisiert' von der neueren Fassung uebernehmen."""
    erfasst = min((z for z in (alt.erfasst, neu.erfasst) if z is not None), default=None)
    if verfuegbar_ab(neu) < verfuegbar_ab(alt):
        return alt
    if (neu.text and neu.text != alt.text) or (neu.titel != alt.titel):
        # Neue Fassung: sie gab es fruehestens ab ihrer Aktualisierung, sonst ab dem Moment,
        # in dem wir sie gesehen haben. Der aeltere Erfassungszeitpunkt gilt nur fuer die alte Fassung.
        seit = max(filter(None, (neu.aktualisiert, neu.erfasst, neu.veroeffentlicht)))
        akt = max((z for z in (alt.aktualisiert, seit) if z is not None), default=None)
        return replace(neu, erfasst=erfasst, aktualisiert=akt,
                       titel_ab=seit if neu.titel != alt.titel else alt.titel_ab,
                       veroeffentlicht=min(alt.veroeffentlicht, neu.veroeffentlicht))
    return replace(alt, erfasst=erfasst)


def speichere_archiv(meldungen: Iterable[Meldung], pfad: str | Path) -> int:
    """Haengt neue Meldungen an eine JSONL-Datei an (eine Meldung pro Zeile). Schon bekannte
    Meldungen (gleiche id) werden zusammengefuehrt. Rueckgabe: Anzahl NEUER Meldungen.
    Das Archiv ist dein ehrliches Gedaechtnis: 'erfasst' wird nie spaeter ueberschrieben."""
    from lauf_sperre import exklusiver_lauf
    pfad = Path(pfad)
    with exklusiver_lauf(pfad.with_suffix(pfad.suffix + ".lock")):
        return _archiv_ergaenzen(meldungen, pfad)


def _archiv_ergaenzen(meldungen, pfad):
    historisch = _lese_fassungen(pfad)
    alte_ids = {m.id for m in historisch}
    bestand = {}
    fassungen = []
    for m in sorted([*historisch, *meldungen], key=verfuegbar_ab):
        if m.id in bestand:
            aktuell = zusammenfuehren(bestand[m.id], m)
            if aktuell != bestand[m.id]:
                fassungen.append(aktuell)
                bestand[m.id] = aktuell
        else:
            bestand[m.id] = m
            fassungen.append(m)
    tmp = pfad.with_suffix(pfad.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for m in fassungen:
            d = asdict(m)
            for k in ("veroeffentlicht", "erfasst", "aktualisiert", "titel_ab"):
                d[k] = _iso(d[k])
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    tmp.replace(pfad)                    # erst komplett schreiben, dann tauschen: kein halbes Archiv
    return len(bestand.keys() - alte_ids)


def _lese_fassungen(pfad: str | Path) -> list[Meldung]:
    pfad = Path(pfad)
    if not pfad.exists():
        return []
    erg = []
    with pfad.open(encoding="utf-8") as f:
        for nr, zeile in enumerate(f, 1):
            if not zeile.strip():
                continue
            try:
                d = json.loads(zeile)
            except json.JSONDecodeError as e:
                raise ValueError(f"{pfad}, Zeile {nr}: kein gueltiges JSON ({e})") from None
            if "titel_ab" not in d and d.get("aktualisiert"):
                d["titel_ab"] = d["aktualisiert"]
            erg.append(Meldung(**d))
    return erg

def lade_archiv(pfad: str | Path, stand=None) -> list[Meldung]:
    """Je Meldung die letzte zum Stichtag nutzbare Fassung."""
    zeit = zeit_utc(stand) if stand is not None else None
    bestand = {}
    for meldung in _lese_fassungen(pfad):
        if zeit is None or verfuegbar_ab(meldung) <= zeit:
            bestand[meldung.id] = meldung
    return sorted(bestand.values(), key=lambda m: (m.veroeffentlicht, m.id))
