"""
Datencheck fuer die Wiederholung der Branchen-Regel auf Laendern (Schritt 0)
===========================================================================

Dieses Programm schaut nur nach, WELCHE Daten es bei Kenneth French fuer Laender gibt:
welche Dateien, welche Laender, welcher Zeitraum, wie viele Spalten und Luecken.

Es rechnet KEINE Renditen einer Regel, keine Mittelwerte, keine Charts. Aus jeder Datei zeigt es
nur die ersten Zeilen (Kopf) und zaehlt Zeilen und Datumsangaben. So bleibt die Studie ungesehen,
bis Regel, Messfenster und Holdout in HYPOTHESEN.md stehen.

Start (im Projektordner):
    python -m referenz.laender_datencheck             Verzeichnis lesen, Kandidaten laden, Bericht schreiben
    python -m referenz.laender_datencheck --datei X   zusaetzlich die Datei X (Name aus dem Verzeichnis) laden
    python -m referenz.laender_datencheck --demo      mit kuenstlichen Daten zeigen, wie der Bericht aussieht

Ergebnis: referenz/ergebnisse/laender_datencheck.md und die Rohdateien im Archiv (echtdaten/rohdaten/french/).
"""
from __future__ import annotations

import argparse
import io
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path

ORDNER = Path(__file__).resolve().parent
PROJEKT = ORDNER.parent
if str(PROJEKT) not in sys.path:
    sys.path.insert(0, str(PROJEKT))

ERGEBNISSE = ORDNER / "ergebnisse"
QUELLE = "french"
SEITE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html"
BASIS = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
# Vermutete Namen (aus dem Gedaechtnis, nicht geprueft). Was es wirklich gibt, zeigt das Verzeichnis.
KANDIDATEN = ("F-F_International_Countries.zip",)
STICHWORTE = ("countr", "international", "intl", "developed", "europe", "japan", "asia", "emerging", "global")
KOPFZEILEN = 8
_LINK = re.compile(r'href\s*=\s*"(?:ftp/)?([^"/]+\.zip)"', re.IGNORECASE)
_DATUM = re.compile(r"^\s*(\d{6})(?!\d)")
_ZAHL = re.compile(r"-?\d+(?:\.\d+)?")


def _echtdaten():
    from echtdaten import archiv, quellen
    return archiv, quellen


def links_aus_seite(html: str) -> list[str]:
    """Alle zip-Dateien des Verzeichnisses, deren Name nach Laendern oder Regionen klingt."""
    namen = dict.fromkeys(_LINK.findall(html))                       # Reihenfolge behalten, doppelte weg
    return [n for n in namen if any(s in n.lower() for s in STICHWORTE)]


def datei_beschreiben(name: str, inhalt: bytes) -> dict:
    """Eine Datei aus dem Archiv: Kopf, Zeilenzahl, Datumsbereich, Spaltenzahl. Keine Rechnung mit den Werten."""
    text = inhalt.decode("latin-1")
    zeilen = text.splitlines()
    daten, spalten = [], Counter()
    for z in zeilen:
        m = _DATUM.match(z)
        if m and 1 <= int(m.group(1)[4:]) <= 12 and 1900 <= int(m.group(1)[:4]) <= 2100:
            daten.append(m.group(1))
            spalten[len(_ZAHL.findall(z)) - 1] += 1
    monate = sorted(set(daten))
    luecken = 0
    if monate:
        von, bis = int(monate[0][:4]) * 12 + int(monate[0][4:]), int(monate[-1][:4]) * 12 + int(monate[-1][4:])
        luecken = (bis - von + 1) - len(monate)
    return {"name": name, "zeilen": len(zeilen), "kopf": zeilen[:KOPFZEILEN],
            "monatszeilen": len(daten), "erster": monate[0] if monate else "", "letzter": monate[-1] if monate else "",
            "fehlende_monate": luecken, "wiederholte_monate": len(daten) - len(monate),
            "spalten": dict(sorted(spalten.items())),
            "fehlwerte": sum(z.count("-99.99") + z.count("-999") for z in zeilen)}


def zip_beschreiben(inhalt: bytes) -> list[dict]:
    with zipfile.ZipFile(io.BytesIO(inhalt)) as z:
        return [datei_beschreiben(n, z.read(n)) for n in z.namelist() if not n.endswith("/")]


def pruefen(dateien=(), ordner=None, holer=None) -> dict:
    """Verzeichnis lesen, Kandidaten und gewuenschte Dateien laden und beschreiben."""
    archiv, quellen = _echtdaten()
    e = {"verzeichnis": [], "verzeichnis_fehler": "", "archive": []}
    try:
        e["verzeichnis"] = links_aus_seite(quellen.holen(SEITE, holer=holer).decode("latin-1"))
    except RuntimeError as fehler:
        e["verzeichnis_fehler"] = str(fehler)
    for name in dict.fromkeys([*KANDIDATEN, *dateien]):
        adresse = BASIS + name
        eintrag = {"name": name, "adresse": adresse, "fehler": "", "dateien": [], "bytes": 0, "abgelegt": ""}
        try:
            inhalt = quellen.holen(adresse, holer=holer)
            eintrag["bytes"] = len(inhalt)
            eintrag["dateien"] = zip_beschreiben(inhalt)
            kurz = re.sub(r"[^a-z0-9]+", "_", name.lower().removesuffix(".zip")).strip("_")
            eintrag["abgelegt"] = str(archiv.ablegen(QUELLE, "laender_" + kurz, inhalt, "zip", adresse=adresse,
                                                     hinweis="Kenneth R. French Data Library, Datencheck",
                                                     ordner=ordner))
        except (RuntimeError, zipfile.BadZipFile) as fehler:
            eintrag["fehler"] = str(fehler)
        e["archive"].append(eintrag)
    return e


def bericht_text(e: dict, kuenstlich: bool = False) -> str:
    z = ["# Datencheck: Länderdaten von Kenneth French" + ("  (KÜNSTLICHE DATEN)" if kuenstlich else ""), "",
         "Dieser Bericht zeigt nur Aufbau und Umfang der Dateien. Es wurden keine Renditen einer Regel gerechnet.", "",
         "## Dateien im Verzeichnis, die nach Ländern oder Regionen klingen", ""]
    if e["verzeichnis_fehler"]:
        z.append(f"Das Verzeichnis war nicht lesbar: {e['verzeichnis_fehler']}")
    elif not e["verzeichnis"]:
        z.append("Keine gefunden.")
    else:
        z += [f"- `{n}`" for n in e["verzeichnis"]]
    for a in e["archive"]:
        z += ["", f"## Archiv `{a['name']}`", ""]
        if a["fehler"]:
            z.append(f"Nicht geladen: {a['fehler']}")
            continue
        z.append(f"{a['bytes']} Bytes, {len(a['dateien'])} Dateien. Abgelegt: `{Path(a['abgelegt']).name}`")
        z += ["", "| Datei | Zeilen | Monatszeilen | Erster Monat | Letzter Monat | Fehlende Monate | Wiederholte Monate "
              "| Zahlen je Zeile (Anzahl Zeilen) | Fehlwert-Marken |", "|---|---|---|---|---|---|---|---|---|"]
        for d in a["dateien"]:
            spalten = ", ".join(f"{k} ({v})" for k, v in d["spalten"].items()) or "keine"
            z.append(f"| {d['name']} | {d['zeilen']} | {d['monatszeilen']} | {d['erster']} | {d['letzter']} | "
                     f"{d['fehlende_monate']} | {d['wiederholte_monate']} | {spalten} | {d['fehlwerte']} |")
        for d in a["dateien"]:
            z += ["", f"### Kopf von `{d['name']}`", "", "```", *[k.rstrip()[:160] for k in d["kopf"]], "```"]
    z += ["", "Wiederholte Monate bedeuten meist: Die Datei enthält mehrere Tabellen untereinander.", ""]
    return "\n".join(z)


def _demo_holer(adresse: str, kopf: dict) -> bytes:
    if adresse == SEITE:
        return (b'<a href="ftp/F-F_International_Countries.zip">Laender</a>'
                b'<a href="ftp/12_Industry_Portfolios_CSV.zip">Branchen</a>'
                b'<a href="ftp/Europe_3_Factors_CSV.zip">Europa</a>')
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        for land in ("Demoland", "Beispielien"):
            zeilen = ["  Kuenstliche Datei " + land, "            Mkt    Hoch   Tief"]
            zeilen += [f"{jahr}{monat:02d}   1.00   2.00   -99.99" for jahr in (1975, 1976) for monat in range(1, 13)]
            z.writestr(land + ".Dat", "\n".join(zeilen))
    return puffer.getvalue()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Datencheck Länderdaten (rechnet keine Renditen)")
    p.add_argument("--datei", action="append", default=[], help="zusätzliche zip-Datei aus dem Verzeichnis")
    p.add_argument("--demo", action="store_true", help="künstliche Daten, nichts aus dem Netz")
    p.add_argument("--ausgabe", default=None, help="Ordner für den Bericht")
    p.add_argument("--archiv", default=None, help=argparse.SUPPRESS)
    a = p.parse_args(argv)
    ausgabe = Path(a.ausgabe) if a.ausgabe else ERGEBNISSE
    ausgabe.mkdir(parents=True, exist_ok=True)
    if a.demo:
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            e = pruefen(a.datei, ordner=Path(d), holer=_demo_holer)
    else:
        e = pruefen(a.datei, ordner=Path(a.archiv) if a.archiv else None)
    ziel = ausgabe / ("laender_datencheck_demo.md" if a.demo else "laender_datencheck.md")
    ziel.write_text(bericht_text(e, kuenstlich=a.demo), encoding="utf-8")
    geladen = [x for x in e["archive"] if not x["fehler"]]
    print(f"Im Verzeichnis gefunden: {len(e['verzeichnis'])} passende Dateien"
          + (f" (Verzeichnis nicht lesbar: {e['verzeichnis_fehler']})" if e["verzeichnis_fehler"] else ""))
    for x in e["archive"]:
        print(f"  {x['name']}: " + (f"NICHT geladen ({x['fehler']})" if x["fehler"] else f"{len(x['dateien'])} Dateien"))
    print(f"Bericht: {ziel}")
    print("Es wurden keine Renditen gerechnet." + ("" if geladen else " Keine Datei geladen: bitte den Bericht schicken."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
