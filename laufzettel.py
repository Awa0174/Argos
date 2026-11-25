"""
Laufzettel: Womit hat ein Prueflauf oder eine Studie gerechnet?
================================================================

Ein Ergebnis laesst sich nur nachrechnen, wenn feststeht, WOMIT es entstanden ist. Yahoo aendert alte Kurse
nachtraeglich (jede Dividende verschiebt die bereinigte Historie), der Code aendert sich, Pakete aendern sich.
Deshalb schreibt  python regeln_pruefen.py  zu jedem Lauf einen Laufzettel:

  - Kennung und Zeit des Laufs, die Einstellungen (Kosten, Holdout-Anteil, Zufallszahl, Befehlszeile)
  - Fingerabdruck jeder Programmdatei des Projekts (ohne Tests) und die Fassungen von Python und den Paketen
  - je Regel und Markt: Zeilen, erster und letzter Tag und ein Fingerabdruck der Kurstabelle
  - am Ende: je Regel die gewaehlte Variante, die Punkte und der Sharpe der Testjahre

und legt die Kurstabellen selbst in den Ordner kurse_archiv (eingefrorene Kurse). Gleiche Tabellen werden nur
einmal abgelegt. Beide bleiben auf diesem Rechner (.gitignore).

Eingefroren wird alles, was eine Regel als Tabelle bekommt: ihre Kurse und ihre Zusatztabellen (z. B. die
Oel-Lager). NICHT eingefroren ist, was schon vor der Pruefung fertig gebaut in der Regel steckt: der Makro-Score
und der Konflikt-Index. Solche Regeln sind im Zettel markiert ('merkmal_vorab_gebaut'). Sie lassen sich nur so
weit nachrechnen, wie ihre Quelle heute noch dasselbe liefert.

Start (aus trading_ki, mit aktivierter .venv):
  python laufzettel.py                    die letzten Laeufe zeigen
  python laufzettel.py --pruefen ID       nachsehen, ob die eingefrorenen Kurse dieses Laufs noch unveraendert da sind
  python regeln_pruefen.py --kurse-von ID denselben Lauf mit den eingefrorenen Kursen noch einmal rechnen
  python laufzettel.py --studien          dasselbe fuer die Studien (laufzettel_studien.jsonl, Kennung S...),
                                          z. B.  python laufzettel.py --studien --pruefen S261122-...
  python -m ereignisse.oel_studie --kurse-von ID   die Oel-Studie mit den eingefrorenen Kursen nachrechnen
  python -m referenz.trendkorb_studie --kurse-von ID   dasselbe fuer die Studie Trend-Korb gegen gehaltenen Korb
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import platform
import re
import warnings
import zlib
from pathlib import Path

import pandas as pd

import auftragsbuch as ab

ORDNER = Path(__file__).parent
DATEI = "laufzettel.jsonl"
DATEI_DEMO = "laufzettel_demo.jsonl"     # Laeufe mit kuenstlichen Kursen: eigene Datei, wie bei der Freigabe-Liste
DATEI_STUDIEN = "laufzettel_studien.jsonl"            # Studien (ereignisse/), Kennung S...
DATEI_STUDIEN_DEMO = "laufzettel_studien_demo.jsonl"
ARCHIV = "kurse_archiv"
START, ENDE = "LAUFZETTEL", "ERGEBNIS"   # die zwei Eintraege je Lauf: vor dem Rechnen und danach
# Der Fingerabdruck des Codes umfasst JEDE .py-Datei des Projekts, denn die Strategien der Regeln stehen in
# vielen Modulen (trendkorb.py, signale.py, alternativ/, modelle/ ...). Ausgenommen: Tests und diese Ordner.
OHNE_ORDNER = {".venv", "venv", "__pycache__", ".git", ARCHIV}
PAKETE = ("pandas", "numpy", "scipy", "scikit-learn", "yfinance")     # Fassungen stehen im Zettel


class ArchivFehler(ValueError):
    """Eine eingefrorene Tabelle fehlt oder ist nicht mehr die, die im Laufzettel steht (Text auf Deutsch)."""


# ---- Fingerabdruck und Archiv ------------------------------------------------------
def tabelle_als_text(tabelle: pd.DataFrame | pd.Series) -> bytes:
    """Die Tabelle als Text, immer gleich geschrieben: Zahlen mit allen Stellen (so kommt beim Lesen genau
    dieselbe Zahl zurueck). Aus diesem Text entsteht der Fingerabdruck, und genau dieser Text liegt im Archiv."""
    return tabelle.to_csv(lineterminator="\n", float_format="%.17g").encode("utf-8")


def abdruck(tabelle: pd.DataFrame | pd.Series) -> str:
    """Fingerabdruck einer Tabelle (SHA-256 ihres Textes, 16 Zeichen). Aendert sich eine einzige Zahl oder
    kommt eine Zeile dazu, ist er ein anderer."""
    return hashlib.sha256(tabelle_als_text(tabelle)).hexdigest()[:16]


def _tag(wert) -> str:
    try:
        return f"{pd.Timestamp(wert):%Y-%m-%d}"
    except (TypeError, ValueError):
        return str(wert)


def _arten(tabelle: pd.DataFrame | pd.Series) -> list[str]:
    """Die Zahlenart je Spalte (z. B. float64, int64). Sie steht nicht im Text der Tabelle, gehoert aber zur
    Rechnung: Dieselbe Zahl als float32 rechnet spaeter anders weiter als als float64."""
    return [str(tabelle.dtype)] if isinstance(tabelle, pd.Series) else [str(a) for a in tabelle.dtypes]


def stand(tabelle: pd.DataFrame | pd.Series) -> dict:
    """Der Datenstand einer Tabelle fuer den Laufzettel: Zeilen, erster und letzter Tag, Spalten, Fingerabdruck.
    'reihe': Es ist eine einzelne Reihe (Series), keine Tabelle. 'tage': Die Zeilen sind nach Datum geordnet.
    'arten' und 'index_art': die Zahlenart der Spalten und der Zeilenbeschriftung, fuer das Zurueckholen."""
    leer, reihe = len(tabelle) == 0, isinstance(tabelle, pd.Series)
    return {"zeilen": int(len(tabelle)), "von": None if leer else _tag(tabelle.index[0]),
            "bis": None if leer else _tag(tabelle.index[-1]),
            "spalten": [None if tabelle.name is None else str(tabelle.name)] if reihe
            else [str(s) for s in tabelle.columns],
            "arten": _arten(tabelle), "index_art": str(tabelle.index.dtype),
            "reihe": reihe, "tage": isinstance(tabelle.index, pd.DatetimeIndex), "abdruck": abdruck(tabelle)}


def datei_name(name: str, fingerabdruck: str) -> str:
    """Dateiname im Archiv. Zeichen, die in Dateinamen stoeren (GC=F, ^GSPC), werden zu '_'."""
    return f"{re.sub(r'[^A-Za-z0-9.-]', '_', name)}_{fingerabdruck}.csv.gz"


def einfrieren(daten: dict, archiv: Path | None) -> dict[str, dict]:
    """Zu jeder Tabelle den Datenstand bestimmen und sie im Archiv ablegen (einmal je Fingerabdruck).
    archiv=None: nur den Datenstand bestimmen, nichts ablegen (Lauf mit kuenstlichen Kursen).
    Rueckgabe: Name -> Datenstand, dazu 'datei' (Name im Archiv) oder 'nicht_abgelegt' (Grund).
    Was keine Tabelle und keine Reihe von pandas ist, laesst sich nicht einfrieren und steht mit Grund da."""
    ergebnis = {}
    for name, tabelle in daten.items():
        if not isinstance(tabelle, (pd.DataFrame, pd.Series)):
            ergebnis[name] = {"nicht_abgelegt": f"keine Tabelle ({type(tabelle).__name__})"}
            continue
        eintrag = stand(tabelle)
        if archiv is not None:
            ziel = Path(archiv) / datei_name(name, eintrag["abdruck"])
            try:
                neu_geschrieben = not ziel.exists()
                if neu_geschrieben:
                    _ablegen(ziel, tabelle)
                eintrag["datei"] = ziel.name
                grund = _probe(name, eintrag, archiv, tabelle)
                if grund and not neu_geschrieben:
                    # Die Datei war schon da, ist aber beschaedigt (z. B. halb kopiert). Der richtige Inhalt
                    # liegt im Speicher: Unter diesem Namen darf nur genau diese Tabelle liegen.
                    _ablegen(ziel, tabelle)
                    grund = _probe(name, eintrag, archiv, tabelle)
                    if not grund:
                        eintrag["ersetzt"] = "beschaedigte Datei im Archiv neu geschrieben"
                if grund:
                    eintrag["nicht_abgelegt"] = grund
            except Exception as fehler:              # noqa: BLE001 - eine Tabelle kostet nie den ganzen Zettel
                eintrag["nicht_abgelegt"] = f"{type(fehler).__name__}: {fehler}"
        ergebnis[name] = eintrag
    return ergebnis


def _ablegen(ziel: Path, tabelle: pd.DataFrame | pd.Series) -> None:
    """Die Tabelle gepackt unter ihrem endgueltigen Namen ablegen, nie als halbe Datei unter diesem Namen."""
    ziel.parent.mkdir(parents=True, exist_ok=True)
    zwischen = ziel.with_suffix(".teil")
    zwischen.write_bytes(gzip.compress(tabelle_als_text(tabelle), mtime=0))
    zwischen.replace(ziel)


def _probe(name: str, eintrag: dict, archiv: Path, tabelle: pd.DataFrame | pd.Series) -> str | None:
    """Kommt beim Zurueckholen genau dieselbe Tabelle heraus? Sonst waere die Nachrechnung mit eingefrorenen
    Kursen eine andere Rechnung (z. B. bei Zeiten mit Zeitzone im Index). Rueckgabe: None oder der Grund."""
    try:
        zurueck = auftauen(name, eintrag, archiv)
    except ArchivFehler as fehler:
        return str(fehler)
    if (abdruck(zurueck) != eintrag["abdruck"] or not zurueck.index.equals(tabelle.index)
            or _arten(zurueck) != eintrag["arten"] or str(zurueck.index.dtype) != eintrag["index_art"]):
        return "kommt beim Zurueckholen nicht genau gleich heraus"
    return None


def _lese_genau(roh: bytes) -> pd.DataFrame:
    """Die eingefrorene Tabelle so lesen, dass jede Zahl genau wieder herauskommt. Bis pandas 3 braucht es dafuer
    float_precision="round_trip". pandas 3.1 warnt, dass die Angabe wegfaellt, weil genaues Lesen dort der
    Normalfall wird. Deshalb: mit der Angabe lesen und die Warnung dazu stumm halten. Kennt pandas die Angabe
    nicht mehr, ohne sie lesen. Ob die Zahlen stimmen, prueft danach ohnehin der Fingerabdruck beim Nachrechnen."""
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*float_precision.*")
        try:
            return pd.read_csv(io.BytesIO(roh), index_col=0, float_precision="round_trip")
        except TypeError:
            return pd.read_csv(io.BytesIO(roh), index_col=0)


def auftauen(name: str, eintrag: dict, archiv: Path) -> pd.DataFrame | pd.Series:
    """Eine eingefrorene Tabelle zurueckholen und pruefen, dass sie noch den Fingerabdruck aus dem Laufzettel
    hat. Fehlt die Datei oder passt der Fingerabdruck nicht: ArchivFehler."""
    datei = Path(archiv) / (eintrag.get("datei") or datei_name(name, eintrag["abdruck"]))
    if not datei.exists():
        raise ArchivFehler(f"{datei.name} fehlt im Ordner {Path(archiv).name}")
    try:
        roh = gzip.decompress(datei.read_bytes())
    except (OSError, EOFError, zlib.error) as fehler:   # zlib.error: mitten im gepackten Inhalt beschaedigt
        raise ArchivFehler(f"{datei.name} laesst sich nicht lesen ({type(fehler).__name__})") from fehler
    if hashlib.sha256(roh).hexdigest()[:16] != eintrag["abdruck"]:
        raise ArchivFehler(f"{datei.name} wurde veraendert: Der Fingerabdruck passt nicht mehr zum Laufzettel")
    try:
        tabelle = _lese_genau(roh)
        name_index = tabelle.index.name
        if eintrag.get("tage", True):
            tabelle.index = pd.to_datetime(tabelle.index, format="ISO8601")
        if eintrag.get("index_art") and str(tabelle.index.dtype) != eintrag["index_art"]:
            tabelle.index = tabelle.index.astype(eintrag["index_art"])      # z. B. Zeit in Nanosekunden
        tabelle.index.name = name_index
        arten = eintrag.get("arten") or []
        if len(arten) == tabelle.shape[1]:
            for spalte, art in zip(list(tabelle.columns), arten):
                if str(tabelle[spalte].dtype) != art:
                    tabelle[spalte] = tabelle[spalte].astype(art)
        if eintrag.get("reihe"):
            tabelle = tabelle.iloc[:, 0]
            tabelle.name = eintrag["spalten"][0]
    except Exception as fehler:                      # noqa: BLE001 - jede Art, an der Tabelle zu scheitern
        raise ArchivFehler(f"{datei.name} laesst sich nicht als Tabelle lesen ({type(fehler).__name__})") from fehler
    return tabelle


# ---- Code und Umgebung -------------------------------------------------------------
def code_dateien(ordner: Path | None = None) -> list[Path]:
    """Alle Programmdateien des Projekts, deren Inhalt ein Ergebnis beeinflussen kann (ohne Tests)."""
    ordner = Path(ordner or ORDNER)
    return sorted(p for p in ordner.rglob("*.py") if not p.name.startswith("test_")
                  and not OHNE_ORDNER.intersection(p.relative_to(ordner).parts[:-1]))


def code_abdruck(ordner: Path | None = None) -> dict[str, str]:
    """Pfad im Projekt -> Fingerabdruck (SHA-256, 12 Zeichen) jeder Programmdatei."""
    ordner = Path(ordner or ORDNER)
    abdruck_je = {}
    for datei in code_dateien(ordner):
        try:
            abdruck_je[datei.relative_to(ordner).as_posix()] = hashlib.sha256(datei.read_bytes()).hexdigest()[:12]
        except OSError:
            abdruck_je[datei.relative_to(ordner).as_posix()] = "nicht lesbar"
    return abdruck_je


def umgebung() -> dict[str, str]:
    """Python und die Fassungen der Pakete, mit denen gerechnet wurde. Gelesen wird nur die Fassungsnummer,
    das Paket wird dafuer nicht geladen. Fehlt ein Paket, steht 'fehlt' da."""
    from importlib import metadata
    werte = {"python": platform.python_version()}
    for paket in PAKETE:
        try:
            werte[paket] = metadata.version(paket)
        except metadata.PackageNotFoundError:
            werte[paket] = "fehlt"
    return werte


def code_vergleich(damals: dict[str, str], heute: dict[str, str]) -> list[str]:
    """Welche Programmdateien sind seit damals geaendert, neu oder weg? Rueckgabe: kurze Saetze."""
    geaendert = sorted(d for d in damals if d in heute and heute[d] != damals[d])
    neu_da = sorted(d for d in heute if d not in damals)
    weg = sorted(d for d in damals if d not in heute)
    return ([f"geaendert: {', '.join(geaendert)}"] if geaendert else []) + \
        ([f"neu: {', '.join(neu_da)}"] if neu_da else []) + ([f"weg: {', '.join(weg)}"] if weg else [])


# ---- Der Zettel --------------------------------------------------------------------
def neu(datei: Path | None, vorsatz: str = "P", **felder) -> ab.Auftragsbuch:
    """Einen Laufzettel beginnen: Kennung vergeben und den ersten Eintrag schreiben (vor dem Rechnen).
    Die Datei ist wie das Auftragsbuch gebaut: eine Zeile je Eintrag, es wird nur angehaengt.
    vorsatz: erster Buchstabe der Kennung (P = Prueflauf, S = Studie).
    Rueckgabe: das Buch. Mit  buch.schreibe(ENDE, ...)  kommt am Schluss das Ergebnis dazu."""
    buch = ab.Auftragsbuch(datei, ab.lauf_id_neu(vorsatz=vorsatz))
    buch.schreibe(START, code=code_abdruck(), umgebung=umgebung(), **felder)
    return buch


def lese(datei: Path) -> dict[str, dict]:
    """Kennung -> {'start': erster Eintrag, 'ende': Ergebnis oder None}, in der Reihenfolge der Datei."""
    laeufe: dict[str, dict] = {}
    for e in ab.lese(datei)[0]:
        if e["art"] == START:
            laeufe[e["lauf_id"]] = {"start": e, "ende": None}
        elif e["art"] == ENDE and e.get("lauf_id") in laeufe:
            laeufe[e["lauf_id"]]["ende"] = e
    return laeufe


def tabellen(start: dict) -> dict[tuple[str, str], dict]:
    """Alle verschiedenen Tabellen eines Laufs: (Name, Fingerabdruck) -> Datenstand."""
    alle = {}
    for regel in (start.get("regeln") or {}).values():
        for name, eintrag in (regel.get("daten") or {}).items():
            alle[(name, eintrag.get("abdruck", "ohne"))] = eintrag
    return alle


def pruefen(start: dict, archiv: Path) -> list[str]:
    """Sind alle eingefrorenen Tabellen dieses Laufs noch unveraendert da? Rueckgabe: die Maengel (leer = alles da)."""
    maengel = []
    for (name, _), eintrag in sorted(tabellen(start).items()):
        if eintrag.get("nicht_abgelegt") or not eintrag.get("datei"):
            maengel.append(f"{name}: wurde bei diesem Lauf nicht abgelegt ({eintrag.get('nicht_abgelegt', '?')})")
            continue
        try:
            auftauen(name, eintrag, archiv)
        except ArchivFehler as fehler:
            maengel.append(f"{name}: {fehler}")
    return maengel


def uebersicht(laeufe: dict[str, dict], anzahl: int = 10) -> str:
    zeilen = ["Laufzettel (die letzten zuerst):"]
    for kennung, lauf in list(laeufe.items())[::-1][:anzahl]:
        s, e = lauf["start"], lauf["ende"]
        regeln = s.get("regeln") or {}
        zeit = str(s.get("zeit", ""))[:16].replace("T", " ")
        if s.get("studie"):                      # Studie (ereignisse/, referenz/): kein Freigabe-Ergebnis, sondern ein Urteil
            fertig = ("ohne Ergebnis-Eintrag (abgebrochen oder nicht geschrieben, siehe Bericht)" if e is None
                      else "fertig")
            zeilen.append(f"  {kennung}  {zeit} UTC  {s['studie']}, {len(tabellen(s)):>3} Tabellen, {fertig}")
            continue
        fertig = "ohne Ergebnis (abgebrochen?)" if e is None else f"{len(e.get('freigegeben') or [])} freigegeben"
        zeilen.append(f"  {kennung}  {zeit} UTC  {s.get('art_des_laufs', '?'):<13}"
                      f" {len(regeln):>3} Regeln, {len(tabellen(s)):>3} Tabellen, {fertig}")
    if len(zeilen) == 1:
        zeilen.append("  noch keiner. Er entsteht beim naechsten  python regeln_pruefen.py  (Studien: beim "
                      "naechsten  python -m ereignisse.oel_studie  oder  python -m referenz.trendkorb_studie)")
    return "\n".join(zeilen)


def main(argv=None) -> str:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--pruefen", metavar="ID", help="sind die eingefrorenen Kurse dieses Laufs noch unveraendert da?")
    a.add_argument("--demo", action="store_true", help="die Laufzettel der Laeufe mit kuenstlichen Kursen")
    a.add_argument("--studien", action="store_true", help="die Laufzettel der Studien (Kennung S...)")
    args = a.parse_args(argv)
    if args.studien:
        datei = DATEI_STUDIEN_DEMO if args.demo else DATEI_STUDIEN
    else:
        datei = DATEI_DEMO if args.demo else DATEI
    laeufe = lese(ORDNER / datei)
    if args.pruefen is None:
        text = uebersicht(laeufe)
    elif args.pruefen not in laeufe:
        text = f"Den Laufzettel {args.pruefen} gibt es nicht.\n" + uebersicht(laeufe)
    else:
        start = laeufe[args.pruefen]["start"]
        maengel = pruefen(start, ORDNER / ARCHIV)
        text = (f"Laufzettel {args.pruefen}: alle {len(tabellen(start))} eingefrorenen Tabellen sind unveraendert da."
                if not maengel else
                f"Laufzettel {args.pruefen}: {len(maengel)} von {len(tabellen(start))} Tabellen fehlen oder sind "
                "veraendert:\n" + "\n".join(f"  {m}" for m in maengel))
    print(text)
    return text


if __name__ == "__main__":
    main()
