# Oberfläche: Argos im Browser

Die Oberfläche zeigt unter `http://127.0.0.1:8050/` auf fünf Seiten, was gerade wichtig ist:

| Reiter | Was du siehst | Woher |
|---|---|---|
| Heute | Ampel (grün, gelb, rot), letzter Abendlauf, Demokonto, was die Kern-Regeln heute sagen, die letzten zehn Abendläufe | `abendberichte.jsonl`, `regeln_stimmen.csv`, `NOTAUS.txt`, `KAUFSPERRE.txt` |
| Kern | Trend-Korb und SMA 200 im Schattenbetrieb gegen einfaches Halten, mit Unsicherheit und Zähler bis 252 Handelstage. Die übrigen Schattenregeln eingeklappt darunter | `schatten_auswerten.py` |
| Paper & Risiko | Demokonto über die Zeit, Einstellungen der Risiko-Schicht, Zustand zwischen den Tagen, Aufträge an den Broker | `paper_konto.csv`, `paper_zustand.json`, `paper_auftraege.jsonl`, `abendberichte.jsonl` |
| Studien | alle gezählten Studien mit Urteil, Hauptzahl und Bericht zum Aufklappen | `status/studien.json`, `laufzettel_studien.jsonl`, `*/ergebnisse/*.md` |
| Ideen | der Ideenkatalog | `ideen/IDEENKATALOG.md` |

Die Oberfläche handelt nicht, verbindet sich nicht mit MetaTrader und hat keine Knöpfe, die etwas ändern.
Sperren (`NOTAUS.txt`, `KAUFSPERRE.txt`) bleiben bewusst Handarbeit.

Nie angezeigt werden: `schluessel.env`, Login, Server und Kontonummer aus MetaTrader, Order- und Dealnummern.
`oberflaeche_daten.py` nimmt aus den Dateien nur ausgewählte Felder (Listen `ERLAUBT_...`), ein Test prüft das.

Welche Studie mit welchem Lauf zählt und welches Urteil sie hat, steht von Hand gepflegt in
`status/studien.json`. Kommt eine neue Studie dazu, dort einen Eintrag ergänzen.

## Starten (kein Node.js nötig)

In PowerShell:

```powershell
cd $HOME\Documents\trading_ki
.\.venv\Scripts\Activate.ps1
python oberflaeche_starten.py
```

Der Browser öffnet sich mit `http://127.0.0.1:8050/`. Beenden: in PowerShell **Strg+C**.

| Befehl | Wofür |
|---|---|
| `python oberflaeche_starten.py` | normal: liest die lokalen Dateien neu (dauert 1 bis 2 Sekunden). Die Seite Kern kommt aus dem letzten Abendlauf |
| `python oberflaeche_starten.py --neu` | zusätzlich die Seite Kern jetzt mit echten Kursen neu rechnen (Internet) |
| `python oberflaeche_starten.py --demo` | Seite Kern mit künstlichen Kursen, ohne Internet (zum Ausprobieren) |
| `python oberflaeche_starten.py --nur-zeigen` | nichts neu lesen, nur den letzten Stand zeigen |

Der Abendlauf (`taeglich.ps1`, Windows-Aufgabe „Argos taeglich“) ruft nach dem Paper Trading
`python oberflaeche_daten.py` auf. Morgens ist die Seite darum schon aktuell, auch die Seite Kern.
Ein Fehler dabei ändert nichts am Paper Trading, er steht in `laeufe_protokoll.txt`.

Oben neben „Stand“ steht **SEITE KERN MIT KÜNSTLICHEN KURSEN**, solange die Seite Kern aus `--demo` stammt.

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
| `oberflaeche/src/teile.tsx` | Karte, Kachel, Liniendiagramm |
| `oberflaeche/src/markdown.tsx` | zeigt die Studienberichte und den Ideenkatalog |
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
- Die alte Oberfläche (sechs Reiter, Stand 19.11.2026) steht im Repo vor dem Umbau vom 30.11.2026.
  Vor dem Kopieren auf den Laptop kommt wie immer eine Sicherung `alter_stand_<Datum>.zip` in den Ordner.
- Nur den Abendlauf zurück: in `taeglich.ps1` die Zeile mit `oberflaeche_daten.py` löschen.
- Oberfläche komplett entfernen: `oberflaeche_starten.py`, `oberflaeche_daten.py`,
  `ANLEITUNG_OBERFLAECHE.md` und den Ordner `oberflaeche` löschen. Kein anderer Baustein
  hängt davon ab.
