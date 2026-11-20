# Oberfläche: alles grafisch anschauen

Die Oberfläche zeigt im Browser, was die Argos-Bausteine ausrechnen:

| Reiter | Was du siehst | Woher |
|---|---|---|
| Übersicht | alle 90 Bausteine als farbige Kacheln (läuft echt / nur künstlich getestet / wartet auf dich / fehlt), dazu die Testergebnisse | `status/bausteine.json`, alle `test_*.py` |
| Backtest & Risiko | SMA 200 gegen Kaufen und Halten, Kontoverlauf mit Risiko-Schicht, Drawdown, wie oft welche Risiko-Regel eingegriffen hat | `erster_backtest.py`, `backtest_mit_risiko.py` |
| Gold-Signale | Lagebild heute, jedes Signal 21-30 als Kurve gegen „Gold halten“ | `signale.py` |
| Validierung | Gesamturteil, Walk-Forward, Monte-Carlo-Histogramm, Kosten-Stresstest, Signifikanz | `validierung.py` |
| Paper Trading | Demokonto über die Zeit, letzte Aktionen | `paper_konto.csv`, `paper_protokoll.csv` |
| Berichte | die Textberichte der Startskripte | `*_bericht.txt` |

Die Oberfläche handelt nicht und verbindet sich nicht mit MetaTrader. Sie liest nur.

Mit echten Kursen endet der Reiter „Backtest & Risiko“ am ersten Tag des Holdouts. Das sind die letzten 20 % der Zeit, sie bleiben für die Schlussprüfung in `regeln_pruefen.py` verschlossen. Unter der Überschrift der Karte steht, ab welchem Tag das gilt. Mit `--demo` siehst du die ganze künstliche Zeit.

Auch im Reiter „Gold-Signale“ enden die Ergebnis-Kurven der Signale vor dem Holdout. Zwei Dinge reichen dort bis heute: das Lagebild (was die Signale heute sagen) und der Goldkurs selbst. Beides ist kein Ergebnis einer Regel, der Holdout wird dadurch nicht verbraucht. Ehrlich dazu: Wer den Goldkurs der letzten Jahre kennt, ist nicht mehr ganz unvoreingenommen. Das lässt sich bei einem öffentlichen Kurs nicht vermeiden.

## Starten (kein Node.js nötig)

In PowerShell:

```powershell
cd $HOME\Documents\trading_ki
.\.venv\Scripts\Activate.ps1
python oberflaeche_starten.py --demo
```

Nach etwa 20 Sekunden öffnet sich der Browser mit `http://127.0.0.1:8050/`.
Beenden: in PowerShell **Strg+C**.

| Befehl | Wofür |
|---|---|
| `python oberflaeche_starten.py --demo` | künstliche Kurse, ohne Internet (zum Ausprobieren) |
| `python oberflaeche_starten.py` | echte Yahoo-Tagesdaten (braucht Internet, dauert etwas länger) |
| `python oberflaeche_starten.py --ohne-tests` | schneller, Tests werden nicht ausgeführt |
| `python oberflaeche_starten.py --nur-zeigen` | nichts neu rechnen, letzten Stand zeigen |

Oben rechts neben „Stand“ steht **KÜNSTLICHE KURSE**, solange du mit `--demo` startest.
Zahlen mit künstlichen Kursen sagen nichts über echte Märkte, sie zeigen nur, dass alles läuft.

Geht ein Teil schief (z. B. kein Internet), zeigt der Reiter einen roten Punkt und
auf der Seite steht der Fehler. Die anderen Reiter funktionieren trotzdem.

## Wie es aufgebaut ist

```
Python-Bausteine  ──>  oberflaeche_daten.py  ──>  daten.json  ──>  Oberfläche (TypeScript)
(rechnen)              (sammelt Ergebnisse)       (eine Datei)      (malt nur Diagramme)
```

| Datei / Ordner | Inhalt |
|---|---|
| `oberflaeche_starten.py` | startet alles: Daten rechnen, kleinen Webserver starten, Browser öffnen |
| `oberflaeche_daten.py` | die Datenbrücke: ein `abschnitt_...()` pro Reiter |
| `oberflaeche/src/` | der TypeScript-Quellcode (React + Recharts) |
| `oberflaeche/src/typen.ts` | wie `daten.json` aufgebaut ist |
| `oberflaeche/src/seiten/` | eine Datei pro Reiter |
| `oberflaeche/src/teile.tsx` | Karte, Kachel, Liniendiagramm, Kennzahlen-Tabelle |
| `oberflaeche/fertig/` | die fertig gebaute Oberfläche (daraus liest `oberflaeche_starten.py`) |

`oberflaeche/fertig/` liegt absichtlich mit im Repo, damit du die Oberfläche ohne
Node.js starten kannst. `daten.json` kommt nicht ins Repo (steht in `.gitignore`).

## Selbst etwas ändern (braucht Node.js)

Einmalig Node.js LTS von https://nodejs.org installieren, dann:

```powershell
cd $HOME\Documents\trading_ki\oberflaeche
npm install            # einmalig, lädt React, Recharts, Vite in node_modules\
cd ..
python oberflaeche_daten.py --demo     # schreibt auch oberflaeche\public\daten.json
cd oberflaeche
npm run dev            # Browser öffnet sich, jede gespeicherte Änderung erscheint sofort
```

Wenn alles passt: `npm run build`. Das prüft die Typen und schreibt den neuen Stand
nach `oberflaeche\fertig\`. Danach zeigt auch `python oberflaeche_starten.py` deine Änderung.

### Beispiel: neuen Wert anzeigen

1. In `oberflaeche_daten.py` im passenden `abschnitt_...()` den Wert ins zurückgegebene dict schreiben.
2. In `oberflaeche/src/typen.ts` das Feld beim passenden `interface` eintragen.
3. In `oberflaeche/src/seiten/<Seite>.tsx` anzeigen, z. B. `<Kachel name="Neu" wert={zahl(b.neu)} />`.
4. `npm run pruefen` meldet Tippfehler, bevor du die Seite öffnest.

### Neue Seite

Datei in `oberflaeche/src/seiten/` anlegen (am einfachsten eine bestehende kopieren) und in
`oberflaeche/src/App.tsx` in der Liste `SEITEN` eine Zeile ergänzen.

## Rückgängig machen

- Eine Änderung an einer Datei verwerfen: die Datei aus dem Repo neu holen
  (GitHub → Datei → „Raw“ → speichern) oder aus deiner Sicherungskopie zurückkopieren.
- Oberfläche komplett entfernen: `oberflaeche_starten.py`, `oberflaeche_daten.py`,
  `ANLEITUNG_OBERFLAECHE.md` und den Ordner `oberflaeche` löschen. Kein anderer Baustein
  hängt davon ab.
