"""
Schnappschuss-Archiv fuer Rohdaten (nur anhaengen, nie ueberschreiben)
=====================================================================

Warum? Viele Quellen aendern ihre Vergangenheit: Yahoo rechnet alte Kurse nach jeder Dividende um,
FRED korrigiert Arbeitsmarktzahlen, GDELT zaehlt nachtraeglich Artikel dazu. Rechnet ein Backtest mit
dem Stand von heute, weiss er manchmal mehr, als man damals wissen konnte (Vorschau-Verzerrung).

Deshalb legt jeder Abruf eine NEUE Datei an:
    echtdaten/rohdaten/<quelle>/<name>/<JJJJMMTT>T<HHMMSS>Z.<endung>.gz
und schreibt eine Zeile in echtdaten/rohdaten/abrufe.jsonl:
    Abrufzeit (UTC), Quelle, Name, Datei, Groesse, SHA-256, Adresse OHNE Schluessel, Hinweis.

stand_bis(quelle, name, zeitpunkt) gibt den Schnappschuss, der zu einem Zeitpunkt der neueste war.
So kann ein spaeterer Lauf genau mit den Daten rechnen, die an einem Tag vorlagen (Point-in-time).

Der Ordner rohdaten/ bleibt auf dem Laptop (.gitignore). Ins Repo kommen nur die Berichte.
"""
from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import re
from pathlib import Path

ORDNER = Path(__file__).parent / "rohdaten"
VERZEICHNIS = "abrufe.jsonl"


def jetzt_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def sicherer_name(text: str) -> str:
    """Zeichen ausser A-Z, a-z, 0-9, Punkt und Minus werden zu _ (wie laufzettel.py in Etappe 3)."""
    return re.sub(r"[^A-Za-z0-9.\-]", "_", str(text)) or "_"


def ohne_geheimes(text: str, geheim: list[str] | tuple[str, ...] = ()) -> str:
    """Schluessel aus einer Adresse oder Fehlermeldung entfernen: api_key=..., und jeder Wert aus 'geheim'."""
    text = re.sub(r"(api_key|apikey|key|token)=[^&\s]+", r"\1=***", str(text), flags=re.I)
    for g in geheim:
        if g:
            text = text.replace(g, "***")
    return text


def abdruck_tabelle(tabelle) -> str:
    """Fingerabdruck einer pandas-Tabelle, gleiche Formel wie laufzettel.abdruck() (Etappe 3):
    erste 16 Zeichen von SHA-256 ueber to_csv(lineterminator="\\n", float_format="%.17g").
    So laesst sich spaeter zuordnen, welcher Pruefstand mit welchem Abruf rechnete."""
    text = tabelle.to_csv(lineterminator="\n", float_format="%.17g")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def ablegen(quelle: str, name: str, inhalt: bytes, endung: str, adresse: str = "", hinweis: str = "",
            abdruck: str = "", ordner: Path | None = None, zeit: dt.datetime | None = None) -> Path:
    """Rohdaten als neue Datei ablegen und im Verzeichnis eintragen. Rueckgabe: Pfad der Datei.
    Gibt es schon eine Datei mit derselben Sekunde, wird eine Nummer angehaengt (nie ueberschreiben)."""
    ordner = Path(ordner) if ordner is not None else ORDNER
    zeit = zeit or jetzt_utc()
    ziel_ordner = ordner / sicherer_name(quelle) / sicherer_name(name)
    ziel_ordner.mkdir(parents=True, exist_ok=True)
    stempel = zeit.strftime("%Y%m%dT%H%M%SZ")
    datei = ziel_ordner / f"{stempel}.{endung}.gz"
    nummer = 1
    while datei.exists():
        nummer += 1
        datei = ziel_ordner / f"{stempel}_{nummer}.{endung}.gz"
    with open(datei, "xb") as f:                     # "x": scheitert, statt etwas zu ueberschreiben
        f.write(gzip.compress(inhalt, mtime=0))
    eintrag = {
        "abruf_utc": zeit.isoformat().replace("+00:00", "Z"),
        "quelle": quelle, "name": name,
        "datei": datei.relative_to(ordner).as_posix(),
        "bytes": len(inhalt),
        "sha256": hashlib.sha256(inhalt).hexdigest(),
        "adresse": ohne_geheimes(adresse),
        "hinweis": hinweis,
    }
    if abdruck:
        eintrag["abdruck"] = abdruck
    with open(ordner / VERZEICHNIS, "a", encoding="utf-8") as f:
        f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
    return datei


def eintraege(ordner: Path | None = None) -> list[dict]:
    """Alle Zeilen des Verzeichnisses. Eine halbe letzte Zeile (Absturz beim Schreiben) wird uebersprungen."""
    pfad = (Path(ordner) if ordner is not None else ORDNER) / VERZEICHNIS
    if not pfad.exists():
        return []
    ergebnis = []
    for zeile in pfad.read_text(encoding="utf-8").splitlines():
        try:
            ergebnis.append(json.loads(zeile))
        except ValueError:
            continue
    return ergebnis


def _zeit(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))


def stand_bis(quelle: str, name: str, zeitpunkt=None, ordner: Path | None = None) -> dict | None:
    """Der neueste Eintrag zu (quelle, name), der bis 'zeitpunkt' abgerufen war. None = keiner.
    zeitpunkt: datetime, Datum oder Text 'JJJJ-MM-TT' (dann gilt das Ende dieses Tages in UTC)."""
    if zeitpunkt is None:
        grenze = None
    elif isinstance(zeitpunkt, str) and len(zeitpunkt) == 10:
        grenze = _zeit(zeitpunkt + "T23:59:59+00:00")
    elif isinstance(zeitpunkt, dt.datetime):
        grenze = zeitpunkt if zeitpunkt.tzinfo else zeitpunkt.replace(tzinfo=dt.timezone.utc)
    elif isinstance(zeitpunkt, dt.date):
        grenze = dt.datetime.combine(zeitpunkt, dt.time(23, 59, 59), dt.timezone.utc)
    else:
        grenze = _zeit(str(zeitpunkt))
    passend = [e for e in eintraege(ordner) if e["quelle"] == quelle and e["name"] == name
               and (grenze is None or _zeit(e["abruf_utc"]) <= grenze)]
    return max(passend, key=lambda e: e["abruf_utc"]) if passend else None


def lesen(eintrag: dict, ordner: Path | None = None) -> bytes:
    """Inhalt eines Schnappschusses. Prueft die Pruefsumme: Eine veraenderte Datei faellt auf."""
    ordner = Path(ordner) if ordner is not None else ORDNER
    inhalt = gzip.decompress((ordner / eintrag["datei"]).read_bytes())
    if hashlib.sha256(inhalt).hexdigest() != eintrag["sha256"]:
        raise ValueError(f"Pruefsumme passt nicht: {eintrag['datei']} wurde nach dem Abruf veraendert")
    return inhalt
