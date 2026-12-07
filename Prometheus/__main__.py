"""Prometheus: die Befehle der Literaturkartei. Alles läuft offline."""

from __future__ import annotations

import json
import sys
from argparse import ArgumentParser
from pathlib import Path

from . import karte as karten

BEISPIEL = Path(__file__).resolve().parent / "beispiele" / "uebungskarte.json"


def _zaehlung(karte):
    zahl = karten.zusammenfassung(karte)
    return f"{zahl['claims']} ({zahl['verified']} bestätigt, {zahl['draft']} Entwurf, {zahl['rejected']} verworfen)"


def _hinweise(karte):
    hinweise = karten.hinweise(karte)
    return ["Hinweise zur Beleglage:", *(f"  - {satz}" for satz in hinweise)] if hinweise else []


def _check(args):
    karte = karten.verlange_gueltig(karten.lade(args.datei))
    if args.json:
        return {"valid": True, "id": karte["id"], "version": karte["version"], "title": karte["title"],
                "locator": karten.fundort(karte), "claims": karten.zusammenfassung(karte),
                "hinweise": karten.hinweise(karte)}
    return "\n".join([f"{karte['id']}, Fassung {karte['version']}: gültig.",
                      f"  Titel:        {karte['title']}",
                      f"  Fundort:      {karten.fundort(karte)}",
                      f"  Behauptungen: {_zaehlung(karte)}",
                      *_hinweise(karte),
                      "Es wurde nichts gespeichert."])


def main(argv=None):
    for strom in (sys.stdout, sys.stderr):                  # ein altes Windows-Fenster kennt nicht jedes Zeichen
        if hasattr(strom, "reconfigure"):
            strom.reconfigure(errors="replace")
    parser = ArgumentParser(prog="python -m Prometheus",
                            description="Prometheus Stufe 1: Literaturkarten prüfen, speichern und ansehen.")
    befehle = parser.add_subparsers(dest="befehl", required=True)
    check = befehle.add_parser("check", help="Eine Kartendatei prüfen. Öffnet kein Register und speichert nichts.")
    check.add_argument("datei", type=Path, help="die Kartendatei (JSON)")
    check.add_argument("--json", action="store_true", help="Ergebnis als JSON ausgeben")
    args = parser.parse_args(argv)
    try:
        ergebnis = {"check": _check}[args.befehl](args)
    except (OSError, ValueError) as fehler:
        print(f"Prometheus: {fehler}", file=sys.stderr)
        return 2
    if not isinstance(ergebnis, str):
        ergebnis = json.dumps(ergebnis, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
    print(ergebnis)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
