# Prognosemodelle und Kalibrierung: Anleitung (Kategorie I, Ideen 81 bis 90)

Ziel: nicht möglichst viele KI-Modelle, sondern **Wahrscheinlichkeiten, die stimmen**, und ein System, das sich **ausdrücklich enthält**, wenn die Beweislage dünn ist. Jede Datenquelle (auch Nachrichten, Satelliten, LLMs aus den anderen Kategorien) muss im Ablationslabor zeigen, dass sie die Prognose messbar verbessert.

## Was ist neu?

Alles liegt im neuen Ordner `modelle/`. Bestehende Dateien wurden nicht verändert, nur `.gitignore` hat zwei Zeilen dazubekommen (`llm_cache/`, `quellen_archiv/`).

| Datei | Idee | Wofür |
|---|---|---|
| `modelle/merkmale.py` | Grundlage | Merkmals-Tabelle, Ziel „steigt in h Tagen?“, Zukunfts-Test für Merkmale, **Andock-Stelle für die Kategorien E bis H** |
| `modelle/prognose.py` | Grundlage | Walk-Forward-Prognose mit Purging und Embargo, Kennzahlen (Log-Loss, Brier, AUC), Block-Bootstrap-Vergleich |
| `modelle/kalibrierung.py` | **87** | Stimmen die Wahrscheinlichkeiten? Zuverlässigkeits-Tabelle, Brier-Zerlegung, Spiegelhalter-Test, Platt/Beta/isotonische Korrektur |
| `modelle/enthaltung.py` | **88** | Signal nur, wenn frühere, ähnlich sichere Prognosen nachweislich getroffen haben; sonst „kein Signal“ mit Grund |
| `modelle/drift.py` | **89** | Sehen die heutigen Daten noch aus wie die Trainingsdaten? Ampel und Sperre |
| `modelle/ablation.py` | **90** | Jede Datenquelle entfernen, neu trainieren, Unterschied mit Konfidenzintervall messen |
| `modelle/boosting.py` | **83** | Gradient Boosting für die CPU, vorsichtig eingestellt, mit Einstellungs-Auswahl ohne Zukunftswissen |
| `modelle/ensemble.py` | **86** | Modelle kombinieren, aber nur wenn ihre Fehler verschieden sind |
| `modelle/regime.py` | **81** | Marktphasen: Vola-Rang, Trend, verstecktes Markov-Modell (nur gefilterte Wahrscheinlichkeiten) |
| `modelle/strukturbruch.py` | **82** | Brüche erkennen (online BOCPD, Rückblick PELT), veraltete Modelle sperren |
| `modelle/ereignisse.py` | **84** | Nachrichten → strukturierte Ereignisse (Regeln oder Claude), jedes mit wörtlichem Zitat |
| `modelle/belege.py` | **85** | Quellenarchiv und Recherche, bei der jede Aussage mit einer Primärquelle belegt sein muss |
| `modelle/llm.py` | 84, 85 | Gemeinsamer Claude-Zugang (Schlüssel nur aus der Umgebung, Antwort-Cache) |
| `modelle/starten.py` | alle | Alles nacheinander, schreibt `modelle_bericht.txt` |
| `modelle/testdaten.py` | Tests | Künstliche Daten mit **bekannter Wahrheit** |
| `modelle/test_*.py` | Tests | 88 automatische Tests |

## Schritt 1: Testen ohne Internet (PowerShell, im Ordner `trading_ki`)

Die Dateien kommen aus GitHub (Ordner `modelle/` und `ANLEITUNG_MODELLE.md`) in deinen Ordner `trading_ki`, sodass dort ein Unterordner `modelle` liegt.

```powershell
.\.venv\Scripts\Activate.ps1
python -m unittest discover -s modelle -t . -v     # erwartet: 88 Tests, am Ende "OK" (ca. 1 Minute)
python -m unittest                                 # alle alten Tests müssen weiter "OK" zeigen
python -m modelle.starten --demo                   # künstliche Kurse, ca. 2 bis 4 Minuten
```

Für 81 bis 83 und 86 bis 90 werden **keine neuen Pakete** gebraucht (pandas, numpy, scikit-learn reichen; scipy kommt mit scikit-learn mit). Nur für Claude (84, 85) brauchst du zusätzlich `python -m pip install anthropic`.

Tipp: Starte nie zwei rechenintensive Läufe gleichzeitig (z. B. Tests und Startskript). scikit-learn nutzt alle Kerne; zwei Läufe nebeneinander wurden in der Cloud über fünfmal langsamer.

**Was du bei `--demo` erwarten musst:** Die Demo-Kurse sind Zufall. Richtig ist also: kein Modell schlägt die Basisrate, die Ablation findet keine nützliche Gruppe, und die Enthaltung gibt (fast) nie ein Signal. Im Probelauf in der Cloud: 0 % Tage mit Signal, Drift-Ampel 96 % grün, kein Strukturbruch, Laufzeit gut 2 Minuten. Genau das zeigt, dass die Werkzeuge sich nicht selbst etwas vormachen.

## Schritt 2: Echter Lauf mit Gold

```powershell
python -m modelle.starten                 # Yahoo-Tagesdaten ab 2005, Horizont 5 Tage
python -m modelle.starten --horizont 20   # Prognose über einen Monat
python -m modelle.starten --schnell       # ohne Ablation und Boosting-Auswahl
```

**Der Holdout bleibt zu.** Die letzten 20 % der Zeit schneidet das Programm gleich nach dem Laden ab. Die Abschnitte 1 bis 8 rechnen nur mit den Kursen davor, oben im Bericht steht, ab welchem Tag alles zu bleibt. Bis zum 20.11.2026 lief der Bericht über die ganze Zeit. Damit hätte man bei jedem Lauf gesehen, wie die Modelle in den letzten 20 % abgeschnitten haben, und die Schlussprüfung der Regel „81-90 Prognosemodell“ wäre kein blinder Test mehr gewesen. Das hat die zweite Gegenprüfung gefunden. Soweit bekannt, war das Programm bis dahin noch nie mit echten Kursen gelaufen (auf dem Laptop lag kein `modelle_bericht.txt`).

Danach `modelle_bericht.txt` öffnen. So liest du ihn:

1. **Abschnitt 3:** `logloss_skill` und `brier_skill` über 0 heißt besser als „immer die Basisrate sagen“. Entscheidend ist die Zeile „gegen Basisrate“: Nur wenn das 95-%-Intervall komplett über 0 liegt, ist der Vorteil belegt. Bei Tagesdaten auf Gold ist ein Skill von 0,5 bis 1 % schon viel.
2. **Kalibrierungs-Bericht:** `Steigung` deutlich unter 1 heißt „zu selbstsicher“. Die Spalte `passt` zeigt je Klasse, ob die gesagte Wahrscheinlichkeit im Intervall der echten Häufigkeit liegt.
3. **Abschnitt 4:** Fehlerkorrelation über 0,9 heißt, die Modelle irren sich gemeinsam. Dann bringt das Ensemble nichts, und das Skript nimmt das Boosting-Modell allein.
4. **Abschnitt 6:** `Abdeckung` ist der Anteil Tage mit Signal. Die Abdeckungs-Kurve muss mit höherer Stufe treffsicherer werden, sonst ist die „Sicherheit“ des Modells bedeutungslos.
5. **Abschnitt 7:** Handel mit Kosten gegen „Gold halten“. Erst hier zeigt sich, ob Treffer auch Geld bringen.
6. **Abschnitt 8:** Urteil je Merkmalsgruppe. `kein Nachweis` oder `schadet` heißt: Diese Quelle bekommt keine Rolle.
7. **Abschnitt 9:** Das Signal von heute. Nur hier werden alle Kurse bis heute benutzt, und zwar mit der festen Kette der Regel „81-90 Prognosemodell“, so wie sie abends abstimmt. Gezeigt wird nur „Signal“ oder „kein Signal“ mit der Wahrscheinlichkeit. Wie oft frühere Prognosen getroffen haben, steht dort mit Absicht nicht, weil ein Teil davon im Holdout liegt.

## Was die Bausteine genau tun

### Grundgerüst: Walk-Forward ohne Blick in die Zukunft
Das Modell lernt mit 3 Jahren Daten, sagt das nächste Quartal voraus, lernt neu, und so weiter. Zwei Fallen werden vermieden: **Purging** (das Ziel von Tag t kennt man erst an Tag t+h, also darf es vorher nicht ins Training) und **Embargo** (zusätzlicher Abstand, weil benachbarte Tage sich ähneln). Ein Test beweist das: Ändert man die Zukunft, bleiben alle früheren Prognosen exakt gleich.

### 87 Kalibrierung
Sagt das Modell 60 %, sollte das Ereignis in etwa 60 von 100 Fällen eintreten. `kalibriere_walk_forward()` lernt die Korrektur nur aus früheren Prognosen, deren Ausgang damals schon feststand. Bei Horizont über 1 zählen n Tage nur wie n/h unabhängige Fälle; alle Intervalle rechnen damit. `aus_gedaechtnis()` prüft auch die Vorhersagen aus `vorhersagen.py`.

### 88 Enthaltung
Für jeden Tag: Wie oft lag das Modell **früher** richtig, wenn es ähnlich sicher war? Nur wenn die **Untergrenze** des 95-%-Intervalls dieser Trefferquote über 50 % (plus Kostenaufschlag) liegt, gibt es ein Signal. Dazu kommen Sperren aus Drift (89), Strukturbruch (82) und Uneinigkeit im Ensemble (86). Jede Enthaltung hat einen Grund, `enthaltung.heute()` schreibt ihn als Satz.

### 89 Drift
Je Merkmal wird verglichen: letzte 126 Tage gegen die Trainingsdaten des gerade gültigen Modells (PSI, KS, Anteil außerhalb des Trainingsbereichs, fehlende Werte). Wichtig: Träge Merkmale (z. B. 250-Tage-Durchschnitte) schwanken auch ohne echte Veränderung stark. Deshalb wird jedes Merkmal an **seinem eigenen Normalbereich** gemessen, nicht an einer festen Grenze. Mit der festen Grenze 0,25 stand die Ampel im Demo-Lauf an 100 % der Tage auf „abschalten“.

### 90 Ablation
Für jede Gruppe (Preis, Kontext-Märkte, Regime, später Makro, Nachrichten, Satellit …): ohne sie komplett neu trainieren und Tag für Tag den Fehler vergleichen. Block-Bootstrap gibt das Intervall, Holm-Korrektur verhindert Zufallsfunde bei vielen Gruppen. Für ein neues Modul einer anderen Kategorie gibt es die Pforte `ablation.nutzen_neuer_quelle(X_basis, X_neu, y)`.

### 83 Gradient Boosting
`HistGradientBoostingClassifier` aus scikit-learn, läuft auf der CPU (5000 Tage, 20 Merkmale, 68 Trainings: unter einer Minute). Flache Bäume, kleine Lernrate, große Blätter. Ehrlicher Befund aus den Tests: Selbst so weicht Boosting auf reinem Rauschen im Mittel um etwa 5 Prozentpunkte von 50 % ab. Deshalb immer Kalibrierung und Enthaltung dahinter.

### 86 Ensemble
`diversitaet()` misst, wie stark die Fehler der Modelle zusammenhängen. Stacking lernt Gewichte nur aus der Vergangenheit. Die faire Messlatte ist `bestes_bisher()` (jeweils das bis dahin beste Einzelmodell), nicht „das im Nachhinein beste“.

### 81 Regime
`vola_regime()` vergleicht die heutige Schwankung mit der **bisherigen** Geschichte. Das HMM benutzt nur gefilterte Wahrscheinlichkeiten (die in vielen Anleitungen gezeigte geglättete Variante schaut in die Zukunft). `regime_filter()` macht aus jeder Strategie eine, die nur in erlaubten Phasen handelt. Achtung: Kannte das Training noch keine Krise, heißt „Zustand unruhig“ nur „etwas unruhiger als bisher“.

### 82 Strukturbruch
BOCPD läuft Tag für Tag und nutzt nur Vergangenheit. Gemessen auf künstlichen Daten: etwa ein Fehlalarm in 25 Jahren, Erkennung nach 10 bis 35 Tagen. PELT findet alle Brüche einer abgeschlossenen Reihe, schaut dafür aber in die Zukunft und ist **nur für Rückblicke**. `fehler_bruch()` beobachtet die Trefferquote des Modells; `modell_veraltet()` sperrt Signale, bis ein Training genug Daten nach dem Bruch hatte.

### 84 Ereignisse aus Nachrichten
`RegelExtraktor` (Schlagwörter, kostenlos) und `ClaudeExtraktor` (Claude Opus 5.5 mit festem JSON-Schema) liefern dieselben Ereignis-Datensätze. Jedes Claude-Ereignis braucht ein Zitat, das **wörtlich** in der Meldung steht, sonst wird es verworfen. Der Zeitpunkt kommt von der Quelle, nie vom Sprachmodell; Meldungen nach Handelsschluss zählen für den nächsten Tag. `ereignis_quelle()` meldet die Ereignisse im Merkmals-Katalog an, damit die Ablation prüfen kann, ob Claude besser ist als die Regeln.

### 85 Belegte Recherche
Dokumente kommen ins `quellen_archiv/` (unveränderlich dank Prüfsumme, mit Art primär/sekundär und Veröffentlichungszeit). `ClaudeRecherche.frage()` sucht passende Absätze, Claude antwortet nur daraus, und `pruefe()` kontrolliert jede Aussage: Zitat wörtlich da? Dokument unverändert? Vor dem Stichtag veröffentlicht? Primärquelle? Unbelegte Sätze werden markiert.

```python
from modelle.belege import QuellenArchiv, ClaudeRecherche
archiv = QuellenArchiv()
archiv.speichern(text, "FOMC Statement März 2026", "primaer", "2026-03-18 18:00",
                 url="https://www.federalreserve.gov/...", herausgeber="Fed")
r = ClaudeRecherche(archiv).frage("Was hat die Fed zum Leitzins entschieden?", stichtag="2026-03-19")
print(r.text())
```

## Claude-Schlüssel (nur für 84 und 85)

```powershell
python -m pip install anthropic
$env:ANTHROPIC_API_KEY = "dein_schluessel"     # nur für dieses Fenster
# dauerhaft: setx ANTHROPIC_API_KEY "dein_schluessel"  und neues Fenster öffnen
```

Der Schlüssel gehört nie in eine Datei, in den Chat oder ins Repo. Jede Antwort wird in `llm_cache/` gespeichert, dieselbe Frage kostet also nur einmal. Ein Aufruf kostet Geld (Opus 5.5: 4 $ je Million Eingabe-Token, 20 $ je Million Ausgabe-Token); eine typische Meldung liegt im Bereich von Zehntelcent bis wenigen Cent.

## Andocken für die anderen Kategorien (E bis H)

Jedes Modul liefert eine `MerkmalsQuelle`: eine Funktion `(handelstage, daten) -> DataFrame`, deren Zeile t nur enthält, was am Abend von t bekannt war.

```python
from modelle.merkmale import MerkmalsQuelle, standard_katalog, pruefe_merkmal_lookahead
katalog = standard_katalog("GLD")
katalog.dazu(MerkmalsQuelle("satellit", meine_funktion, gruppe="H Alternative Daten"))
print(pruefe_merkmal_lookahead(katalog.quellen[-1], daten, tage))   # [] = in Ordnung
X, gruppen = katalog.baue(tage, daten)
```

Danach entscheidet `ablation.ablation(X, y, gruppen=gruppen)`, ob die Quelle bleibt.

## Ehrlich: Was ist geprüft und was nicht?

- **Nur mit künstlichen Daten getestet.** Alle 88 Tests laufen mit Zufallsdaten, bei denen die Wahrheit bekannt ist (welches Merkmal hilft, wo der Bruch liegt, wann Drift beginnt). Ein echter Lauf mit Yahoo-Daten steht aus, Yahoo ist aus der Cloud nicht erreichbar.
- **Claude wurde nicht echt aufgerufen.** Die Tests simulieren die Antworten. Aufbau der Anfrage und das Verwerfen erfundener Zitate sind geprüft; wie gut Claude echte Meldungen zerlegt, nicht.
- Die Fehlalarm-Raten von Drift und Strukturbruch sind auf künstlichen Daten gemessen. Echte Märkte haben dickere Ränder und Phasen; rechne dort mit mehr Alarmen.
- Makro-Merkmale (Kategorie D) sind noch nicht im Startskript, weil sie den FRED-Schlüssel brauchen. Andocken geht mit `merkmale.tabellen_quelle("makro", makro_strategie.baue_merkmale(...), gruppe="D Makro")`.

## Wenn etwas schiefgeht

- `ModuleNotFoundError: modelle`: Du startest nicht aus dem Ordner `trading_ki`, oder der Ordner `modelle` liegt nicht direkt darin.
- `ModuleNotFoundError: sklearn`: `python -m pip install -r requirements.txt` in der aktivierten `.venv`.
- Rückgängig machen: Den Ordner `modelle/` und `ANLEITUNG_MODELLE.md` löschen. Keine andere Datei hängt davon ab.
