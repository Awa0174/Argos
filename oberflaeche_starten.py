"""
Startet die Argos-Oberflaeche im Browser. Kein Node.js noetig.

  python oberflaeche_starten.py --demo        kuenstliche Kurse, ohne Internet (zum Ausprobieren)
  python oberflaeche_starten.py               gespeicherte Analysen und aktuelle lokale Berichte
  python oberflaeche_starten.py --neu         alle Analysen mit echten Kursen aktualisieren
  python oberflaeche_starten.py --ohne-tests  schneller: Tests nicht ausfuehren
  python oberflaeche_starten.py --nur-zeigen  nichts neu rechnen, nur die letzte daten.json zeigen

Ablauf:
  1. oberflaeche_daten.py rechnet alle Bausteine durch und schreibt oberflaeche/fertig/daten.json
  2. Ein kleiner Webserver (nur auf DEINEM Rechner, Adresse 127.0.0.1) zeigt den Ordner oberflaeche/fertig
  3. Der Browser oeffnet sich. Beenden mit Strg+C in PowerShell.

Die Oberflaeche aendert nichts: kein Handel, keine Verbindung zu MetaTrader.
"""
import functools
import http.server
import sys
import threading
import webbrowser
from pathlib import Path

ORDNER = Path(__file__).parent
FERTIG = ORDNER / "oberflaeche" / "fertig"
PORT = 8050


def main():
    if not (FERTIG / "index.html").exists():
        sys.exit("oberflaeche/fertig/index.html fehlt. Ist der Ordner oberflaeche komplett kopiert?")

    snapshot = FERTIG / "daten.json"
    if "--neu" in sys.argv or "--demo" in sys.argv or not snapshot.exists() and "--nur-zeigen" not in sys.argv:
        import oberflaeche_daten as od
        demo = "--demo" in sys.argv
        print(f"Rechne Daten ({'KUENSTLICHE Kurse' if demo else 'echte Yahoo-Daten'}) ...")
        od.schreiben(od.erzeugen(demo, mit_tests="--ohne-tests" not in sys.argv))
    elif not (FERTIG / "daten.json").exists():
        sys.exit("Noch keine daten.json. Einmal ohne --nur-zeigen starten.")

    elif "--nur-zeigen" not in sys.argv:
        import json
        import oberflaeche_daten as od
        daten = json.loads(snapshot.read_text(encoding="utf-8"))
        for name, laden in (("berichte", od.abschnitt_berichte), ("paper", od.abschnitt_paper)):
            try:
                daten["abschnitte"][name] = {"ok": True, "daten": laden()}
            except (OSError, ValueError) as fehler:
                daten["abschnitte"][name] = {"ok": False, "fehler": str(fehler)}
        od.schreiben(daten)

    class Leise(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):          # keine Zeile pro Abruf in PowerShell
            pass

    handler = functools.partial(Leise, directory=str(FERTIG))
    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    except OSError:
        sys.exit(f"Port {PORT} ist belegt. Laeuft die Oberflaeche schon in einem anderen Fenster?")
    adresse = f"http://127.0.0.1:{PORT}/"
    print(f"\nOberflaeche laeuft: {adresse}   (beenden mit Strg+C)")
    threading.Timer(0.8, lambda: webbrowser.open(adresse)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nBeendet.")


if __name__ == "__main__":
    main()
