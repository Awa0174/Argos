"""Ein Befehl, der zeigt, ob das Oekosystem von Argos zusammen funktioniert.

    python oekosystem_pruefen.py            alles pruefen (dauert etwa eine Minute)
    python oekosystem_pruefen.py --schnell  nur den Bestand ansehen, keine Probelaeufe

Geprueft wird in zwei Teilen:
  1. Bestand: Wie steht der Abendlauf zu Aegis? Gibt es die Register, sind sie in sich stimmig, und sind alle
     Aegis-Belege im gemeinsamen Mnemosyne-Register angekommen?
  2. Probelauf mit Uebungsdaten in einem Wegwerf-Ordner: Aegis prueft eine Uebungsregel, Mnemosyne speichert einen
     Uebungslauf, Chronos registriert eine Uebungsstudie im selben Register, die Aegis-Belege werden dorthin
     gespiegelt, und Prometheus legt dort eine Uebungs-Literaturkarte ab. Die Kursbruecke baut erfundene
     Entwicklungsdaten, die Chronos und Aegis lesen (ohne Register). So sieht man, dass die Module wirklich
     aufeinander aufbauen.

Der Befehl liest nur. Er sendet keine Order, fragt keinen Broker und veraendert keinen Eintrag in einem vorhandenen
Register (neben einer Registerdatei koennen dabei zwei leere Hilfsdateien der Datenbank entstehen, -shm und -wal).
Rueckgabewert 0: alles in Ordnung (Hinweise sind erlaubt). Rueckgabewert 1: mindestens eine Pruefung ist fehlgeschlagen.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import sys
import tempfile
from pathlib import Path

OK, HINWEIS, FEHLER = "ok", "Hinweis", "FEHLER"
WURZEL = Path(__file__).resolve().parent


def abendlauf():
    import paper_trading_mt5 as lauf

    modus = lauf.AEGIS_MODUS
    if modus not in lauf.AEGIS_MODI:
        return FEHLER, f"AEGIS_MODUS = {modus!r} gibt es nicht. Erlaubt: {', '.join(lauf.AEGIS_MODI)}."
    text = {"beobachten": "Aegis beobachtet nur. Kaeufe gehen wie gewohnt zum Broker, das Urteil steht im Abendbericht.",
            "sperren": "Aegis sperrt jeden Kauf ohne gueltige Freigabe.",
            "aus": "Aegis wird im Abendlauf nicht gefragt."}[modus]
    return OK, f"AEGIS_MODUS = \"{modus}\". {text}"


PROFILE = {"fixture": "Uebungsregister", "research": "Forschungsregister"}


def mnemosyne_register(profil, name):
    def pruefung():
        from Mnemosyne.core import Actor
        from Mnemosyne.operations import verify
        from Mnemosyne.registry import Registry
        from Mnemosyne.storage import Store, home

        ordner = home(profil)
        wirklich = Store(ordner).existing_profile()
        if wirklich is None:
            return HINWEIS, f"{name} gibt es noch nicht ({ordner})."
        bericht = verify(Registry(ordner, Actor("oekosystem.pruefung", "operator")))
        if not bericht.get("ok"):
            return FEHLER, f"{name} ist nicht in sich stimmig ({ordner})."
        if wirklich != profil:                       # z. B. MNEMOSYNE_HOME zeigt fuer beide auf denselben Ordner
            return HINWEIS, (f"An der Stelle fuer das {name} liegt ein {PROFILE.get(wirklich, wirklich)} ({ordner}). "
                             "Ist MNEMOSYNE_HOME gesetzt?")
        return OK, f"{name}: {bericht['versions']} Eintraege, {bericht['artifact_files']} Dateien, in sich stimmig."
    return pruefung


def aegis_register():
    from Aegis.registry import registry_path
    from Mnemosyne.aegis_mirror import status

    pfad = registry_path()
    if not pfad.is_file():
        return HINWEIS, ("Aegis hat noch kein eigenes Register. Im Beobachten-Modus meldet der Abendbericht deshalb "
                         "bei jedem Kauf \"haette gesperrt\".")
    stand = status(pfad, profile="research")
    if stand.get("mnemosyne_profile") not in (None, "research"):
        return HINWEIS, (f"Aegis-Register: {stand['records']} Belege. An der Stelle des Forschungsregisters liegt "
                         f"aber ein {PROFILE.get(stand['mnemosyne_profile'], 'anderes Register')}, dorthin "
                         "gehoeren sie nicht. Ist MNEMOSYNE_HOME gesetzt?")
    if stand["missing"]:
        return HINWEIS, (f"Aegis-Register: {stand['records']} Belege, davon {stand['missing']} noch nicht im "
                         "Forschungsregister. Nachholen: python -m Mnemosyne aegis-mirror")
    if not stand["records"]:
        return OK, "Aegis-Register: noch keine Belege, also nichts zu spiegeln."
    return OK, f"Aegis-Register: {stand['records']} Belege, alle im Forschungsregister gespiegelt."


def oracle():
    if not (WURZEL / "Oracle" / "__main__.py").is_file():
        return HINWEIS, "Oracle ist nicht vorhanden."
    return HINWEIS, ("Oracle laeuft eigenstaendig und braucht einen MySQL-8.4-Server. Hier nicht mitgeprueft. "
                     "Eigener Test: python -m unittest discover -s Oracle/tests")


def prometheus_vorhanden():
    """Prometheus zaehlt mit, sobald Code da ist (Dateien kommen einzeln). Ob er vollstaendig ist: prometheus_fehlt."""
    return any((WURZEL / "Prometheus" / teil).is_file() for teil in ("integration.py", "__main__.py"))


def prometheus_fehlt():
    """Teile, ohne die Prometheus nicht laeuft. Nicht leer heisst: Der Ordner wurde nur halb kopiert."""
    return [f"Prometheus/{teil}" for teil in ("integration.py", "karte.py", "__main__.py", "beispiele/uebungskarte.json")
            if not (WURZEL / "Prometheus" / teil).is_file()]


def prometheus():
    if not prometheus_vorhanden():
        return HINWEIS, "Prometheus ist bisher nur Planung (docs/prometheus), noch kein Code."
    if prometheus_fehlt():
        return FEHLER, ("Prometheus ist unvollstaendig kopiert. Es fehlt: " + ", ".join(prometheus_fehlt())
                        + ". Bitte den ganzen Ordner Prometheus noch einmal kopieren.")
    from Prometheus.integration import status

    teile = []
    for profil, name in PROFILE.items():
        stand = status(profile=profil)
        if stand["zustand"] == "ok" and stand["karten"]:
            karten = "1 Literaturkarte" if stand["karten"] == 1 else f"{stand['karten']} Literaturkarten"
            teile.append(f"{name}: {karten} mit {stand['behauptungen']} Behauptungen, "
                         f"davon {stand['bestaetigt']} bestaetigt")
    if not teile:
        return HINWEIS, ("Prometheus: noch keine Literaturkarte gespeichert. Gefahrlos ausprobieren: "
                         "python -m Prometheus demo --home $env:TEMP\\prometheus-probe")
    return OK, "Prometheus: " + "; ".join(teile) + "."


KURSBRUECKE_TEILE = ("__init__.py", "lesen.py", "bauen.py", "uebung.py", "__main__.py")


def kursbruecke_vorhanden():
    """Die Kursbruecke zaehlt mit, sobald eine ihrer Dateien da ist. Ob sie vollstaendig ist: kursbruecke_fehlt."""
    return any((WURZEL / "kursbruecke" / teil).is_file() for teil in KURSBRUECKE_TEILE)


def kursbruecke_fehlt():
    """Teile, ohne die die Kursbruecke nicht laeuft. Nicht leer heisst: Der Ordner wurde nur halb kopiert."""
    return [f"kursbruecke/{teil}" for teil in KURSBRUECKE_TEILE if not (WURZEL / "kursbruecke" / teil).is_file()]


def kursbruecke():
    """Nur der Bestand: Ist der Code da, und gibt es schon einen Bericht? Kursdateien werden nicht geoeffnet."""
    if not kursbruecke_vorhanden():
        return HINWEIS, "Kursbruecke ist nicht vorhanden (echte Kurse fuer Chronos und Aegis, Stufe 1)."
    if kursbruecke_fehlt():
        return FEHLER, ("Kursbruecke ist unvollstaendig kopiert. Es fehlt: " + ", ".join(kursbruecke_fehlt())
                        + ". Bitte den ganzen Ordner kursbruecke noch einmal kopieren.")
    bericht = WURZEL / "kursbruecke" / "ausgabe" / "bericht.md"
    if not bericht.is_file():
        return HINWEIS, ("Kursbruecke: noch nicht gebaut. Gefahrlos ausprobieren: python -m kursbruecke demo; "
                         "echte Entwicklungsdaten: python -m kursbruecke bauen")
    import datetime as dt
    gebaut = dt.datetime.fromtimestamp(bericht.stat().st_mtime).strftime("%d.%m.%Y %H:%M")
    return OK, f"Kursbruecke: Entwicklungsdaten SPY gebaut ({gebaut}), Bericht in kursbruecke\\ausgabe\\bericht.md."


def probelauf():
    """Die ganze Kette mit Uebungsdaten in einem Wegwerf-Ordner. Liefert eine Zeile je Schritt."""
    from Aegis import lab
    from Chronos.__main__ import main as chronos
    from Mnemosyne.__main__ import demo as mnemosyne_demo
    from Mnemosyne.aegis_mirror import mirror
    from Mnemosyne.core import Actor
    from Mnemosyne.operations import verify
    from Mnemosyne.registry import Registry

    zeilen = []
    with tempfile.TemporaryDirectory(prefix="argos-oekosystem-", ignore_cleanup_errors=True) as ordner:
        ordner = Path(ordner)
        register = ordner / "register"

        def schritt(name, funktion):
            try:
                zeilen.append((name, *funktion()))
            except Exception as fehler:  # jede Stoerung wird als Fehlschlag dieses Schritts gemeldet
                zeilen.append((name, FEHLER, f"{type(fehler).__name__}: {fehler}"))

        def aegis():
            ergebnis = lab.demo(ordner / "aegis")
            urteile = [ergebnis[stufe]["decision"] for stufe in ("development", "holdout", "prospective")
                       if stufe in ergebnis]
            erwartet = ["DEVELOPMENT_PASS", "HISTORICAL_PASS", "PROSPECTIVE_PASS"]
            return (OK if urteile == erwartet else FEHLER,
                    "Uebungsregel durch alle Stufen: " + ", ".join(urteile))

        def mnemosyne():
            lauf = mnemosyne_demo(register)
            body = lauf["body"]
            return (OK if body["status"] == "completed" else FEHLER,
                    f"Uebungslauf gespeichert (Status {body['status']}, Ergebnis {body['outcome']}).")

        def chronos_studie():
            ausgabe = io.StringIO()
            with contextlib.redirect_stdout(ausgabe), contextlib.redirect_stderr(ausgabe):
                code = chronos(["demo", "--home", str(register), "--output", str(ordner / "chronos")])
                if code == 0:
                    code = chronos(["reproduce", "--home", str(register), "--study",
                                    str(ordner / "chronos" / "studie.json")])
            if code != 0:
                return FEHLER, "Uebungsstudie fehlgeschlagen: " + ausgabe.getvalue().strip()[-300:]
            return OK, "Uebungsstudie im selben Register registriert und unveraendert nachgerechnet."

        def spiegel():
            stand = mirror(ordner / "aegis" / "fixture.sqlite3", register)
            return (OK if stand["added"] == stand["records"] > 0 else FEHLER,
                    f"{stand['added']} Aegis-Belege ins gemeinsame Register uebernommen.")

        def prometheus_karte():
            from Prometheus.__main__ import BEISPIEL             # erst hier geladen: Ein Fehler in Prometheus
            from Prometheus.integration import aufnehmen, status  # trifft nur diesen einen Schritt.
            from Prometheus.karte import lade

            erst = aufnehmen(lade(BEISPIEL), home=register)
            noch = aufnehmen(lade(BEISPIEL), home=register)
            stand = status(home=register)
            gut = (erst["status"], noch["status"], stand["karten"]) == ("created", "unchanged", 1)
            return (OK if gut else FEHLER,
                    f"Uebungs-Literaturkarte im selben Register gespeichert ({stand['behauptungen']} Behauptungen) "
                    "und beim zweiten Mal als unveraendert erkannt.")

        def kursbruecke_probe():
            from kursbruecke.__main__ import demo as bruecke   # erst hier geladen: ein Fehler trifft nur diesen Schritt

            stand = bruecke()       # eigener Wegwerf-Ordner, nur replay und die Lesefunktionen, nie study
            return OK, (f"{stand['handelstage']} erfundene Handelstage bis {stand['bis']} gebaut, von Chronos und "
                        "Aegis angenommen, Chronos-Probelauf ohne Register gerechnet.")

        def gesamt():
            operator = Registry(register, Actor("oekosystem.pruefung", "operator"))
            bericht = verify(operator)
            titel = [zeile["title"] for zeile in operator.search(kind="project")]
            projekte = len(titel)
            module = ["Mnemosyne", "Chronos", "Aegis"]
            if any(name.startswith("Prometheus") for name in titel):   # zaehlt, was wirklich im Register steht
                module.append("Prometheus")
            gut = bericht.get("ok") and projekte == len(module)
            return (OK if gut else FEHLER,
                    f"Ein Register, {projekte} Projekte ({', '.join(module)}), {bericht['versions']} Eintraege, "
                    f"{'in sich stimmig' if bericht.get('ok') else 'NICHT stimmig'}.")

        schritt("Probelauf Aegis", aegis)
        schritt("Probelauf Mnemosyne", mnemosyne)
        schritt("Probelauf Chronos", chronos_studie)
        schritt("Probelauf Aegis-Spiegel", spiegel)
        if prometheus_vorhanden() and not prometheus_fehlt():      # halb kopiert: steht schon im Bestand
            schritt("Probelauf Prometheus", prometheus_karte)
        if kursbruecke_vorhanden() and not kursbruecke_fehlt():  # halb kopiert: steht schon im Bestand
            schritt("Probelauf Kursbruecke", kursbruecke_probe)
        schritt("Probelauf gemeinsames Register", gesamt)
    return zeilen


def pruefe(schnell=False):
    zeilen = []
    for name, funktion in (("Abendlauf", abendlauf),
                           ("Mnemosyne Uebungsregister", mnemosyne_register("fixture", "Uebungsregister")),
                           ("Mnemosyne Forschungsregister", mnemosyne_register("research", "Forschungsregister")),
                           ("Aegis", aegis_register), ("Oracle", oracle), ("Prometheus", prometheus),
                           ("Kursbruecke", kursbruecke)):
        try:
            zeilen.append((name, *funktion()))
        except Exception as fehler:
            zeilen.append((name, FEHLER, f"{type(fehler).__name__}: {fehler}"))
    if not schnell:
        try:
            zeilen.extend(probelauf())
        except Exception as fehler:
            zeilen.append(("Probelauf", FEHLER, f"{type(fehler).__name__}: {fehler}"))
    return zeilen


def als_text(zeilen):
    breite = max(len(name) for name, _, _ in zeilen)
    text = [f"{status:<7}  {name:<{breite}}  {meldung}" for name, status, meldung in zeilen]
    fehler = sum(status == FEHLER for _, status, _ in zeilen)
    hinweise = sum(status == HINWEIS for _, status, _ in zeilen)
    text.append("")
    text.append(f"Ergebnis: {fehler} Fehler, {hinweise} Hinweise, {len(zeilen) - fehler - hinweise} in Ordnung.")
    return "\n".join(text)


def main(argumente=None):
    eingabe = argparse.ArgumentParser(description="Prueft, ob die Module von Argos zusammen funktionieren.")
    eingabe.add_argument("--schnell", action="store_true", help="nur den Bestand ansehen, keine Probelaeufe")
    args = eingabe.parse_args(argumente)
    zeilen = pruefe(args.schnell)
    print(als_text(zeilen))
    return 1 if any(status == FEHLER for _, status, _ in zeilen) else 0


if __name__ == "__main__":
    sys.exit(main())
