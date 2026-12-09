"""Kursbruecke Stufe 1: echte Kurse aus dem Archiv als Entwicklungsdaten fuer Chronos und Aegis.

    python -m kursbruecke demo    alles einmal mit erfundenen Kursen in einem Wegwerf-Ordner (laeuft ueberall)
    python -m kursbruecke stand   welche SPY-Abrufe im Archiv liegen (liest nur das Verzeichnis, keinen Kurs)
    python -m kursbruecke bauen   Entwicklungsdateien fuer SPY bis 31.12.2021 bauen, pruefen, Bericht schreiben

Danach (Probelauf, registriert nichts):
    python -m Chronos replay --dataset kursbruecke\\ausgabe\\SPY_entwicklung_chronos.json --output kursbruecke\\ausgabe\\probelauf.json
"""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
from pathlib import Path

from echtdaten import archiv
from kursbruecke import bauen, lesen, uebung
from kursbruecke.lesen import BrueckenFehler


def demo() -> dict:
    """Die ganze Bruecke mit erfundenen Kursen in einem Wegwerf-Ordner, samt Chronos-Probelauf. Raeumt selbst auf."""
    from Chronos.__main__ import main as chronos

    with tempfile.TemporaryDirectory(prefix="argos-kursbruecke-", ignore_cleanup_errors=True) as ordner:
        ordner = Path(ordner)
        roh = ordner / "rohdaten"
        uebung.archiv_anlegen(roh, uebung.kurstabelle(von="2005-01-03"))
        eintrag = lesen.abruf_waehlen(uebung.NAME, lesen.STICHTAG, uebung.HERKUNFT, roh)
        gelesen = lesen.bis_zur_grenze(eintrag, ordner=roh)
        ergebnis = bauen.erstellen(gelesen, ordner / "ausgabe", uebung.NAME, uebung.HERKUNFT, demo=True)
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe), contextlib.redirect_stderr(ausgabe):
            code = chronos(["replay", "--dataset", str(ergebnis.dateien["chronos"]),
                            "--output", str(ordner / "ausgabe" / "probelauf_demo.json")])
        if code != 0:
            raise BrueckenFehler("Chronos-Probelauf mit erfundenen Kursen gescheitert: "
                                 + ausgabe.getvalue().strip()[-300:])
        return {"handelstage": ergebnis.handelstage, "von": ergebnis.von, "bis": ergebnis.bis}


def stand(ordner: Path | None = None) -> list[str]:
    """Die SPY-Abrufe aus abrufe.jsonl. Keine Kursdatei wird geoeffnet."""
    ordner = Path(ordner) if ordner is not None else lesen.ARCHIV
    if not (ordner / archiv.VERZEICHNIS).is_file():
        return [f"Kein Archiv gefunden: {ordner / archiv.VERZEICHNIS} fehlt."]
    passend = [e for e in archiv.eintraege(ordner) if e.get("quelle") == "kurse" and e.get("name") == lesen.INSTRUMENT]
    if not passend:
        return [f"Im Archiv liegt kein Abruf von {lesen.INSTRUMENT}."]
    gewaehlt = archiv.stand_bis("kurse", lesen.INSTRUMENT, lesen.STICHTAG, ordner)
    zeilen = [f"Abrufe von {lesen.INSTRUMENT} im Archiv ({ordner}):"]
    for e in sorted(passend, key=lambda e: e["abruf_utc"]):
        marke = "  <- wird benutzt" if gewaehlt and e["datei"] == gewaehlt["datei"] else ""
        hinweis = f", Hinweis: {e['hinweis']}" if e.get("hinweis") else ""
        zeilen.append(f"  {e['abruf_utc']}  Quelle {e.get('adresse')}{hinweis}, {e.get('bytes')} Bytes, "
                      f"SHA-256 {e.get('sha256', '')[:16]}...{marke}")
    if gewaehlt is None:
        zeilen.append(f"Kein Abruf bis zum Stichtag {lesen.STICHTAG}: bauen wird abbrechen.")
    elif gewaehlt.get("adresse") != lesen.HERKUNFT:
        zeilen.append(f"Der Abruf zum Stichtag stammt nicht von {lesen.HERKUNFT}: bauen wird abbrechen.")
    return zeilen


def bauen_echt(ordner: Path | None = None, ausgabe: Path | None = None) -> bauen.Ergebnis:
    eintrag = lesen.abruf_waehlen(ordner=ordner)
    gelesen = lesen.bis_zur_grenze(eintrag, ordner=ordner)
    return bauen.erstellen(gelesen, ausgabe or bauen.AUSGABE, lesen.INSTRUMENT, lesen.HERKUNFT)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 1 or argv[0] not in ("demo", "stand", "bauen"):
        print(__doc__)
        return 2
    try:
        if argv[0] == "demo":
            stand_demo = demo()
            print(f"Demo gelungen: {stand_demo['handelstage']} erfundene Handelstage ({stand_demo['von']} bis "
                  f"{stand_demo['bis']}) gebaut, von Chronos und Aegis angenommen, Chronos-Probelauf gerechnet. "
                  "Der Wegwerf-Ordner ist wieder geloescht.")
        elif argv[0] == "stand":
            print("\n".join(stand()))
        else:
            ergebnis = bauen_echt()
            print(f"Fertig: {ergebnis.handelstage} Handelstage von {ergebnis.von} bis {ergebnis.bis}.")
            print("Chronos und Aegis haben die Dateien angenommen. Bericht (ohne Kurse):")
            print(f"  {ergebnis.dateien['bericht']}")
            print("Naechster Schritt, der Probelauf (registriert nichts):")
            print("  python -m Chronos replay --dataset kursbruecke\\ausgabe\\SPY_entwicklung_chronos.json "
                  "--output kursbruecke\\ausgabe\\probelauf.json")
    except BrueckenFehler as fehler:
        print(f"Kursbruecke: {fehler}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
