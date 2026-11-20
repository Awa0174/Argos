# Geopolitik und politische Prognosen: Anleitung (Kategorie F, Ideen 51 bis 60)

Ziel: Politische Ereignisse (Zölle, Sanktionen, Gesetze, Wahlen, Konflikte, Störungen von Handelsrouten) **strukturiert erfassen**, ausrechnen **wer betroffen ist**, und daraus **überprüfbare Szenarien** machen. Ein verlässlicher Handelsvorteil ist hier besonders schwer nachzuweisen. Darum steht die Analyse im Vordergrund, und jede Strategie muss erst durch die Validierung (`validierung.py`).

Alles liegt im Ordner `geopolitik/`. Bestehende Dateien wurden **nicht** verändert (nur zwei Zeilen in `.gitignore` und eine Zeile im `README.md`). Es werden **keine neuen Pakete** gebraucht.

## Was ist wo?

| Datei | Idee | Was sie tut |
|---|---|---|
| `grundlagen.py` | alle | Einheitliches Ereignis-Format, Zeitlogik (ab welchem Handelstag darf man es wissen?), Netz „Land → Rohstoff → Branche → Unternehmen“, Schnittstelle zum Nachrichtenmotor |
| `handel.py` | **51, 52, 53** | Register aller Zölle, Sanktionen und Exportkontrollen; Gewinner und Verlierer von Zöllen; wer an Sanktionen hängt; Angebotsrisiko bei Exportverboten; OFAC-Liste einlesen und vergleichen |
| `gesetze.py` | **54** | Gesetzesvorhaben Stufe für Stufe verfolgen, Wahrscheinlichkeit „tritt in Kraft“, Risiko je Branche |
| `diplomatie.py` | **57** | Erklärungen auf einer Eskalationsleiter einordnen; prüfen, ob auf Drohungen echte Maßnahmen folgten; Vergeltungsketten |
| `engpaesse.py` | **58** | Einbrüche bei Schiffsdurchfahrten (Suez, Hormus, Panama …) erkennen; betroffene Rohstoffe |
| `medien.py` | **59** | Sätze als Fakt oder Deutung einordnen; welche Zahlen berichten alle politischen Lager, welche nur eines? |
| `szenarien.py` | **60** | Szenarien mit überprüfbaren Bedingungen und Frist; Frühindikatoren; versiegeltes Szenario-Buch; Kalibrierung |
| `wahlen.py` | **55** | Umfrageschnitt, Siegwahrscheinlichkeit per Simulation, 5-%-Hürde, Wahl als Szenario-Analyse |
| `konflikt.py` | **56** | Konflikt-Index aus GDELT, mit Schutz gegen Medienverzerrung; Beispiel-Strategie für Gold |
| `geopolitik_starten.py` | alle | Ein Lagebericht über alles, schreibt `geopolitik_bericht.txt` |
| `beispieldaten/` | | Übungsdateien (meist **frei erfunden**, siehe Kopf jeder Datei). Gleichzeitig Vorlagen für deine eigenen Dateien |
| `referenz/engpaesse.csv` | 58 | Wichtige Handelsrouten mit groben Ölmengen (**vor Nutzung prüfen**, Quelle steht in der Datei) |
| `test_*.py` | | 81 automatische Tests |

## Schritt 1: Testen ohne Internet (PowerShell, im Ordner `trading_ki`)

```powershell
.\.venv\Scripts\Activate.ps1
python -m unittest discover -s geopolitik -t . -v     # erwartet: 81 Tests, am Ende "OK"
python -m geopolitik.geopolitik_starten --demo        # Lagebericht mit Beispieldaten, ca. 10 Sekunden
python -m geopolitik.geopolitik_starten --demo --validieren   # plus Validierung, ca. 1 Minute
```

Wichtig: Immer aus dem Ordner `trading_ki` starten und **`-m geopolitik.…`** schreiben (mit Punkt, ohne `.py`). Dann findet Python die Dateien im Unterordner. `python geopolitik\geopolitik_starten.py` geht **nicht**.

Wenn du alle Tests des ganzen Projekts laufen lässt (`python -m unittest`), sind die Geopolitik-Tests automatisch dabei.

## Schritt 2: Eigene Daten anlegen

1. Ordner `geopolitik_daten` in `trading_ki` anlegen.
2. Die Vorlagen aus `geopolitik\beispieldaten\` hineinkopieren, die du brauchst, und die Übungszeilen durch echte ersetzen. Zeilen mit `#` am Anfang sind Kommentare.
3. Starten: `python -m geopolitik.geopolitik_starten --am 2025-07-01` (Stichtag weglassen = heute). Fehlt eine Datei, wird dieser Teil einfach übersprungen.

Die Dateien kannst du mit Excel bearbeiten. Beim Speichern **„CSV UTF-8 (durch Trennzeichen getrennt)“** wählen und darauf achten, dass Excel **Kommas** als Trennzeichen verwendet (in deutschem Excel ist oft das Semikolon eingestellt). Sicherer ist ein Texteditor wie VS Code.

| Datei | Wofür | Wichtigste Spalten |
|---|---|---|
| `massnahmen.csv` | 51, 52, 53, 57 | `angekuendigt` (Zeitpunkt der ersten offiziellen Meldung), `wirksam_ab`, `art` (zoll/sanktion/exportkontrolle), `von`, `gegen`, `produkt`, `satz` (Zoll in Prozentpunkten) oder `schaerfe` (0 bis 1) |
| `importe.csv` | 51 | Marktanteile je Lieferland, Inland als `INLAND` |
| `verknuepfungen.csv` | 51, 52, 53 | Netz mit Gewichten 0 bis 1, z. B. `land,CN,rohstoff,Gallium,0.98` |
| `gesetze.csv` | 54 | Ein Statuswechsel pro Zeile, **nie ändern, nur anhängen** |
| `aussagen.csv` | 57 | Politische Erklärungen mit Akteur, Ziel und Text |
| `artikel.csv` | 59 | Mehrere Artikel zum selben Ereignis aus unterschiedlich ausgerichteten Medien |
| `umfragen.csv` | 55 | Eine Zeile je Partei und Umfrage, mit Veröffentlichungsdatum |
| `transits.csv` | 58 | Durchfahrten je Tag (PortWatch-Datei direkt nutzbar) |
| `gdelt_tage.csv` | 56 | entsteht automatisch mit `--gdelt` |

**Zeitpunkte:** `2025-04-02 20:15` wird als **UTC** gelesen (deutsche Sommerzeit minus 2 Stunden, Winterzeit minus 1). Steht nur ein Datum da (`2025-04-02`), rechnet das Programm vorsichtig damit, dass die Meldung erst am **nächsten** Handelstag nutzbar war.

## Kostenlose Datenquellen (alle frei nutzbar)

| Für | Quelle | Hinweis |
|---|---|---|
| 51 Zölle | Federal Register (federalregister.gov), Amtsblatt der EU (eur-lex.europa.eu), WTO-Zolldatenbank | Primärquelle eintragen, `primaerquelle` = ja |
| 51 Handelsanteile | UN Comtrade (comtradeplus.un.org), WITS (wits.worldbank.org) | kostenloses Konto |
| 52 Sanktionen | OFAC-SDN-Liste (sanctionslist.ofac.treas.gov, Datei `sdn.csv`), EU-Sanktionskarte (sanctionsmap.eu) | `handel.lade_ofac_sdn()` und `handel.sdn_aenderungen()` vergleichen zwei Stände |
| 53 Rohstoffanteile | USGS Mineral Commodity Summaries (pubs.usgs.gov) | jährlich neu |
| 54 Gesetze | api.congress.gov (kostenloser Schlüssel), dip.bundestag.de, EUR-Lex | |
| 55 Umfragen | wahlrecht.de, Wahlkommissionen | Veröffentlichungsdatum nehmen, nicht Befragungsdatum |
| 56 Konflikte | GDELT (gdeltproject.org) | siehe Schritt 3 |
| 58 Schiffsverkehr | IMF PortWatch (portwatch.imf.org) | Chokepoint-Daten als CSV |

Das Wall Street Journal und ähnliche Bezahlmedien bitte **nicht** automatisch auslesen: Die Nutzungsbedingungen erlauben das für ein Handelssystem nicht ohne eigene Lizenz.

## Schritt 3: GDELT für den Konflikt-Index (56)

GDELT veröffentlicht alle 15 Minuten eine Datei mit Ereignissen aus Nachrichten weltweit. Die Liste aller Dateien: `http://data.gdeltproject.org/gdeltv2/masterfilelist.txt` (Dateien mit `.export.CSV.zip` am Ende).

```powershell
python -m geopolitik.geopolitik_starten --gdelt "C:\Users\HP\Downloads\gdelt\*.export.CSV.zip"
```

Das liest die Dateien, zählt je Tag und hängt das Ergebnis an `geopolitik_daten\gdelt_tage.csv` an. Für einen sinnvollen Index braucht es **mindestens ein Jahr** an Tagen (der Index vergleicht jeden Tag mit dem Jahr davor). Das sind sehr viele Dateien. Wer mehr Jahre will, fragt besser die GDELT-Tabellen in Google BigQuery ab (kostenloses Kontingent) und speichert eine CSV mit den Spalten `meldungen, material, verbal, gewalt` je Tag.

**Die Datei muss aktuell bleiben.** Die Regel „56 Konflikt-Index“ rechnet nach dem letzten Tag der Datei mit dem letzten bekannten Wert weiter. Seit dem 20.11.2026 gilt deshalb: Ist der letzte Tag in `gdelt_tage.csv` älter als 5 Tage, gibt die Regel abends keine Stimme ab und schreibt im Schattenbetrieb nichts mit. Der Abendlauf sagt das dann. Wer die Regel im Schatten mitlaufen lassen will, muss also regelmäßig neue GDELT-Dateien einlesen. Tust du das nicht, ist das in Ordnung: Die Regel bleibt dann einfach stumm.

Danach: `python -m geopolitik.geopolitik_starten --validieren` lädt Goldkurse (GLD, Yahoo) und prüft die Beispiel-Strategie „Gold halten, wenn der Konflikt-Index über der Schwelle liegt“ mit Walk-Forward, Benchmarks und Zufallstest. `--holdout` läuft nur noch zusammen mit `--demo` (Funktionstest). Mit echten Daten wird der Holdout allein über `python regeln_pruefen.py --holdout "Regelname"` geöffnet, einmal je freigegebener Regel.

## Was die einzelnen Punkte tun

**51 Tariff Intelligence.** Für jedes Produkt rechnet `zoll_wirkung()` aus, wie sich der Zoll für jedes Lieferland ändert und wie sich der Durchschnitt der **Konkurrenz** ändert. Wer weniger stark getroffen wird als die Konkurrenz, gewinnt Wettbewerbsvorteil (Spalte `relativer_vorteil`). Beispiel aus den Übungsdaten: 60 Prozentpunkte auf China, 10 auf alle anderen, dann sind Vietnam, Malaysia und Inlandshersteller Gewinner. Über `verknuepfungen.csv` landet das bei Unternehmen. Grenze: Die Gewichte sind die Marktanteile **vor** den Zöllen; Ausweichreaktionen sagt das Modell nicht voraus.

**52 Sanctions Impact Analyzer.** Sanktionen werden mit dem Netz verknüpft: Wer hängt wie stark an Russland, an einer gelisteten Reederei usw.? Betroffenheit = Schärfe × Gewichte entlang des stärksten Pfades. Mehrere Sanktionen addieren sich. Für die OFAC-Liste: heute und in einer Woche herunterladen, dann zeigt `sdn_aenderungen()`, wer neu gelistet wurde und aus welchen Ländern.

**53 Export Restriction Monitor.** Wie viel vom Weltangebot eines Rohstoffs ist beschränkt, und wie konzentriert ist der Rest (Herfindahl-Index, über 2500 = hoch konzentriert)? Wichtig ist die **Sicht des Käufers**: Chinas Galliumverbot gegen die USA trifft US-Käufer zu 98 %, den Weltmarkt nur über die allgemeine Genehmigungspflicht. Deshalb gibt es `kaeufer="US"`. Ankündigungen zählen standardmäßig schon, weil Märkte meist dann reagieren.

**54 Legislative Change Tracker.** Jede Zeile ist ein Statuswechsel. Daraus weiß das Programm für jeden vergangenen Tag, was damals bekannt war. Die Wahrscheinlichkeit „tritt in Kraft“ je Stufe startet mit groben Annahmen und wird mit deiner eigenen Historie besser (`uebergangsraten()`, Bayes-Rechnung). Achtung: In den USA wird nur ein kleiner Teil aller eingebrachten Vorlagen Gesetz, Regierungsentwürfe im Bundestag dagegen meistens. Eigene Historie je Region sammeln.

**55 Election Scenario Intelligence.** Umfragen werden gewichtet (neuer und größer = mehr Gewicht, je Institut nur die neueste), dann werden 20 000 mögliche Wahlausgänge simuliert. Der Umfragefehler ist mit 2,5 Punkten je Partei eine **Annahme**, und ein Teil davon wirkt auf alle gemeinsam (Umfragen irren oft zusammen). Besser: `fehler_aus_historie()` mit früheren Wahlen füttern. `wahl_analyse()` macht daraus eine Szenario-Analyse für Punkt 60.

**56 Conflict Escalation Index.** GDELT erfasst über die Jahre immer mehr Quellen. Ein Index aus **Anzahlen** würde deshalb einfach mitwachsen. Hier zählen **Anteile** (Konfliktmeldungen geteilt durch alle Meldungen), Ton und Goldstein-Skala, jeweils verglichen mit dem eigenen letzten Jahr (robuster z-Wert mit Median). `medien_check()` zeigt, wie stark ein naiver Anzahl-Index driften würde. Gezählt wird nach dem Tag, an dem GDELT das Ereignis **hinzugefügt** hat, nicht nach dem Ereignisdatum, und ein Tag zählt erst ab dem nächsten Handelstag.

**57 Diplomatic Reaction Analyzer.** Erklärungen werden auf einer Leiter von −1 (Entspannung) bis 5 (Maßnahme beschlossen) eingeordnet, mit Wortlisten auf Deutsch und Englisch. „Schließt Gegenmaßnahmen nicht aus“ zählt als Drohung, „will not impose“ nicht. Spannend für den Handel: `glaubwuerdigkeit()` misst je Regierung, wie oft auf eine Drohung wirklich eine Maßnahme folgte, und zählt nur Drohungen, deren Prüffenster schon vorbei ist.

**58 Strategic Chokepoint Monitor.** Statt Schlagzeilen wird gezählt, wie viele Schiffe durchfahren. Der 7-Tage-Schnitt wird mit dem Median der Wochen davor verglichen. Eine Störung braucht mehrere Tage in Folge mit deutlichem Rückgang, damit einzelne Ausreißer keinen Alarm auslösen. Im künstlichen Beispiel wird ein Einbruch um 50 % ab dem 1. Januar am 5. Januar gemeldet, ohne Fehlalarm im Jahr davor. Für eine Strategie kommt noch die Veröffentlichungsverzögerung dazu (`stoerungs_reihe(..., verzoegerung_tage=7)`, die echte Verzögerung bitte auf der PortWatch-Seite nachsehen).

**59 Narrative Bias Comparison.** Jeder Satz wird eingeordnet: Zahl, Zitat oder Quellenangabe heißt Fakt; Wertungs- und Spekulationswörter heißen Deutung. Wörter **in Zitaten** zählen nicht als Meinung des Mediums. Dann wird verglichen, welche Zahlen alle Lager berichten (Kernfakt) und welche nur eines (genauer prüfen). Grenze: eine Wortliste, kein Sprachverständnis. Was ein Medium **weglässt**, erkennt sie nicht.

**60 Geopolitical Scenario Engine.** Jedes Szenario braucht Bedingungen, die man später objektiv prüfen kann (Indikator, Vergleich, Wert, Frist), dazu ein Auffang-Szenario „keines der anderen“. `pruefe()` lehnt Unprüfbares ab. Frühindikatoren verschieben die Gewichte (Bayes). Das **Szenario-Buch** versiegelt jede gespeicherte Analyse mit einer Prüfsumme. Nach der Auflösung misst `kalibrierung()` mit dem Brier-Score, ob deine Wahrscheinlichkeiten besser waren als „alles gleich wahrscheinlich“. Kleines Beispiel in Python:

```python
from geopolitik import szenarien as sz
a = sz.Analyse(id="zoll_2025", frage="Zollstreit bis Jahresende?", erstellt="2025-06-01", frist="2025-12-31",
    szenarien=[
        sz.Szenario("eskalation", 0.3, [sz.Bedingung("zoll_us_cn", ">=", 100, "2025-12-31")], {"GLD": 5, "SPY": -8}),
        sz.Szenario("einigung", 0.4, [sz.Bedingung("abkommen", "==", "unterzeichnet", "2025-12-31")], {"GLD": -2, "SPY": 6}),
        sz.Szenario("hängepartie", 0.3, [], {"GLD": 1, "SPY": 0}, rest=True)])
print(sz.pruefe(a))                       # {'fehler': [], 'warnungen': []}
sz.SzenarioBuch().speichern(a)            # schreibt szenarien_buch.json
```

## Wie wurde getestet? (ehrlich)

- **Nur mit künstlichen oder erfundenen Daten.** Alle Beispieldateien sind Übungsdaten; die Einträge „angelehnt an“ folgen echten Fällen, sind aber vereinfacht. GDELT, OFAC, PortWatch, Congress und Comtrade sind aus meiner Cloud-Umgebung **nicht erreichbar**. Getestet ist das Verarbeiten von Dateien im dokumentierten Format (GDELT 2.0: 61 Spalten; OFAC `sdn.csv`; PortWatch-Spaltennamen `date, portname, n_total`). Wenn beim ersten echten Lauf eine Fehlermeldung kommt, schick mir den Text.
- Die Zahlen in `referenz/engpaesse.csv` und die Rohstoffanteile in `beispieldaten/verknuepfungen.csv` sind **Größenordnungen aus meinem Wissen**, nicht frisch nachgeschlagen. Vor echter Nutzung mit EIA bzw. USGS abgleichen.
- Die Konflikt-Gold-Strategie hat im Demo-Lauf **nichts bestanden** (kein signifikanter Vorteil). Das ist richtig so: Die künstlichen Goldkurse haben keinen Zusammenhang mit dem Index. Ob es mit echten Daten einen Vorteil gibt, ist offen.
- Zeitlogik ist überall geprüft: Tests stellen sicher, dass Meldungen nach 16:00 New York erst am nächsten Handelstag zählen, dass Gesetzes- und Szenariostände nichts aus der Zukunft kennen, und dass der Konflikt-Index mit gekürzten Daten am Stichtag denselben Wert ergibt.

## Zusammenspiel mit dem Nachrichtenmotor (Kategorie E)

Dieses Modul braucht ihn **nicht**. Wenn er fertig ist, gibt er eine Tabelle mit mindestens `zeitpunkt` und `titel` (besser auch `erstveroeffentlichung`, `quelle`, `url`, `art`). `grundlagen.aus_nachrichten(tabelle)` macht daraus Ereignisse; `engpaesse.meldungen_je_engpass()` ordnet sie Handelsrouten zu. Hat der Motor eine Spalte `erstveroeffentlichung` (Idee 45), wird automatisch die genommen.

## Rückgängig machen

Alles steckt im Ordner `geopolitik/`. Löschen des Ordners entfernt das Modul vollständig; die anderen Bausteine laufen unverändert weiter. In `.gitignore` stehen zwei zusätzliche Zeilen (`szenarien_buch.json`, `gdelt_tage.csv`), die nichts anderes beeinflussen.
