# Unternehmensanalyse mit SEC-Daten: Anleitung (Kategorie G, Ideen 61 bis 68)

Argos kann jetzt nicht nur Kurse und Makrodaten lesen, sondern auch die Pflichtmeldungen
amerikanischer Firmen bei der Börsenaufsicht SEC. Daraus entsteht ein Bericht mit Warnzeichen:
sinkende Margen, steigende Schulden, gesenkte Prognosen, Insiderkäufe und so weiter.

**Wichtig vorweg:** Das sind Hinweise zum Nachdenken, keine Kauf- oder Verkaufssignale. Ob ein
Warnzeichen im Kurs schon drinsteckt, kann erst die Validierung zeigen (`ANLEITUNG_VALIDIERUNG.md`).

## Was ist neu?

Alles liegt im Ordner `unternehmen/`. Bestehende Dateien wurden nicht verändert (nur je eine
Zeile in `README.md` und `.gitignore`).

| Datei | Wofür |
|---|---|
| `edgar.py` | Zugang zur SEC: Abruf mit Kontaktangabe, Tempolimit, Wiederholungen, Cache |
| `meldungen.py` | Liste aller Meldungen einer Firma und **ab wann** man sie nutzen durfte |
| `fundamentaldaten.py` | Bilanz-, GuV- und Cashflow-Zahlen je Quartal, zeitpunktgenau |
| `filing_vergleich.py` | **61** Quartalsbericht gegen Vorperioden, neue Posten, nachträgliche Korrekturen |
| `ueberraschung.py` | **62** Wie überraschend waren die Zahlen? |
| `guidance.py` | **63** Hat die Firma ihre Prognose angehoben oder gesenkt? |
| `ereignisse.py` | **64** Ad-hoc-Meldungen (8-K) und wie der Kurs darauf reagiert hat |
| `insider.py` | **65** Käufe und Verkäufe von Vorständen und Direktoren (Form 4) |
| `fundamental_warnungen.py` | **66** Schulden, **67** Margen, **68** Investitionen |
| `hinweise.py` | Gemeinsames Format für alle Befunde |
| `analyse.py` | **Startskript:** alles zusammen, ein Bericht |
| `demo_daten.py` | Erfundene „Demo Corp“ im exakten SEC-Format, für Tests und `--demo` |
| `test_*.py` | 50 automatische Tests, alle ohne Internet |

## Schritt 1: Kontaktangabe für die SEC (einmalig)

Die SEC verlangt bei jedem Abruf einen Namen und eine Mailadresse. Die steht **nicht** im Code,
sondern in einer Umgebungsvariable auf deinem Laptop. Nimm deine eigene Adresse:

```powershell
setx SEC_USER_AGENT "Argos-Lernprojekt deine.mail@beispiel.de"
```

Danach **ein neues PowerShell-Fenster öffnen** (`setx` wirkt erst dort) und die `.venv` wieder aktivieren.
Kontrolle: `echo $env:SEC_USER_AGENT` zeigt deinen Text.

Einen API-Schlüssel braucht die SEC nicht. Die SEC erlaubt höchstens 10 Abrufe pro Sekunde, das
Programm bleibt automatisch darunter.

## Schritt 2: Testen (ohne Internet)

Im Ordner `trading_ki`:

```powershell
.\.venv\Scripts\Activate.ps1
python -m unittest discover -s unternehmen -t . -v    # am Ende muss "OK" stehen
python -m unternehmen.analyse --demo                  # Bericht für die erfundene Demo Corp
```

Achtung: Die Befehle heißen `python -m unternehmen.analyse` (mit Punkt, ohne `.py`), weil die Dateien
in einem Unterordner liegen.

## Schritt 3: Eine echte Firma

```powershell
python -m unternehmen.analyse AAPL
python -m unternehmen.analyse MSFT --stand 2024-06-30
python -m unternehmen.analyse KO --ohne-insider --ohne-guidance
```

| Schalter | Wirkung |
|---|---|
| `--stand JJJJ-MM-TT` | Bericht so, wie man ihn **an diesem Tag** hätte schreiben können. Spätere Meldungen und Korrekturen bleiben draußen. |
| `--ohne-insider` | Form-4-Meldungen nicht laden. Große Firmen haben Hunderte davon, jede ist ein Abruf. |
| `--ohne-guidance` | Pressemitteilungen nicht laden |

Der Bericht steht im Fenster und in `unternehmen/berichte/<TICKER>_bericht.txt`.
Geladene Daten landen in `unternehmen/sec_cache/`. Ein zweiter Lauf am selben Tag ist deshalb schnell.
Beide Ordner kommen nicht ins Repo.

Es funktionieren nur Firmen, die bei der SEC berichten (US-Börse, Formulare 10-Q und 10-K).
Ausländische Firmen mit Formular 20-F, Banken und Versicherungen liefern lückenhafte oder unpassende Zahlen.

## Den Bericht lesen

Ganz oben stehen die **Befunde**, die wichtigsten zuerst: `ERNST`, `WARNUNG`, `BEOBACHTEN`, `INFO`.
Die Zahl in Klammern ist die Nummer der Idee.

| Nr | Was geprüft wird | Wann es anschlägt (Standard) |
|---|---|---|
| 61 | Kernzahlen gegen **Vorjahresquartal** (GuV, Cashflow) bzw. **Vorquartal** (Bilanz). Neue Posten wie „Firmenwertabschreibung“. Nachträglich geänderte Zahlen. | ab ±15 %, Margen ab ±2 Prozentpunkten, Vorzeichenwechsel; jede Korrektur ab 0,5 % |
| 62 | **SUE**: Gewinn je Aktie gegen Vorjahresquartal plus üblichen Zuwachs, geteilt durch die übliche Schwankung. Optional gegen deine eigenen Analystenschätzungen. | SUE ab ±2 |
| 63 | Prognosen aus Pressemitteilungen: neu, bestätigt, angehoben, gesenkt, zurückgezogen | Änderung der Spannenmitte ab 0,5 % in den letzten 120 Tagen |
| 64 | 8-K-Meldungen nach Wichtigkeit (z. B. 4.02 „frühere Abschlüsse nicht verlässlich“ = ernst) | Gewicht 2 und 3 in den letzten 12 Monaten |
| 65 | Insiderkäufe an der Börse, Cluster (3 Insider in 30 Tagen), Verkäufe ohne 10b5-1-Plan | letzte 90 Tage |
| 66 | Zinsdeckung, Nettoschulden/EBITDA, fällige Schulden gegen Kasse und Cashflow, Altman Z'' | Zinsdeckung unter 3, Schulden über 3 x EBITDA, Deckung unter 100 % |
| 67 | Brutto-, operative und Nettomarge, je Quartal und über 12 Monate | 12-Monats-Marge 2 Pp. unter Vorjahr, 3 Quartale in Folge schlechter |
| 68 | Investitionsquote, Investitionen gegen Abschreibungen, Free Cashflow, Rückblick „Mehrumsatz je investiertem Dollar“ | Free Cashflow negativ, Quote 1,5 x höher als vor zwei Jahren |

Alle Grenzwerte stehen oben in der jeweiligen Datei bzw. als Parameter der `*_hinweise()`-Funktionen.
Dort kannst du sie ändern.

### Eigene Analystenschätzungen (Idee 62, freiwillig)

Die SEC kennt keine Analystenschätzungen. Wenn du welche hast, lege `unternehmen/konsens.csv` an:

```
ticker;quartalsende;kennzahl;konsens
AAPL;2025-09-27;eps;1.77
AAPL;2025-09-27;umsatz;102200000000
```

Vorsicht: Analysten schätzen meist den „bereinigten“ Gewinn, die SEC-Zahl ist der offizielle (GAAP).
Die beiden können weit auseinanderliegen. Die Datei kommt nicht ins Repo.

## Das wichtigste Prinzip: kein Blick in die Zukunft

Wie bei den Makrodaten gilt: Ein Backtest darf eine Zahl erst ab dem Tag benutzen, an dem sie
veröffentlicht war. Das Programm achtet auf vier Fallen:

1. **Zeitpunkt der Meldung.** Die SEC stempelt jede Meldung auf die Sekunde. Kam sie vor 16:00 Uhr New York,
   darf sie in die Entscheidung am Abend desselben Tages; sonst erst am nächsten Werktag (`verfuegbar_ab`).
2. **Korrekturen.** Zahlen werden manchmal Monate später geändert. `fassung="erst"` nimmt den Wert,
   den der Markt damals sah, `fassung="letzt"` den neuesten bis zum Stichtag bekannten.
3. **Pressemitteilung vor Quartalsbericht.** Die Firma nennt ihre Zahlen zuerst per 8-K (`bekanntgabe`),
   der Quartalsbericht mit den maschinenlesbaren Zahlen kommt Tage später (`verfuegbar_ab`).
   Für Backtests mit diesen Zahlen gilt der spätere Tag.
4. **Rückblicke.** `investitions_rueckblick()` schaut absichtlich in die „Zukunft“ eines vergangenen
   Quartals. Das ist für die Analyse gedacht und darf **nie** als Backtest-Merkmal verwendet werden.

Für Backtests gibt es `fundamentaldaten.merkmal_zeitreihe()`: Es rechnet ein Merkmal an jedem
Meldungstag neu, nur mit dem damaligen Wissen. `auf_handelstage()` legt es dann auf Börsentage.

## Ehrlich: was geprüft ist und was nicht

- **Alle Tests laufen nur mit künstlichen Daten** (Demo Corp und kleine Handrechnungen). Aus der
  Cloud-Umgebung, in der das gebaut wurde, war die SEC nicht erreichbar.
- Das Datenformat der SEC (companyfacts, submissions, Form-4-XML) ist nach der Dokumentation der SEC
  nachgebaut. Ein Lauf mit echten Firmen steht noch aus. **Bitte beim ersten Mal 2 bis 3 Firmen
  laufen lassen und einige Zahlen mit dem Quartalsbericht auf sec.gov vergleichen.** Abweichungen bitte melden.
- Konzeptnamen: Firmen benennen Posten unterschiedlich. Die Listen in `fundamentaldaten.py`
  (`ZEITRAUM_KONZEPTE`, `STICHTAG_KONZEPTE`) decken die häufigen Namen ab, aber nicht alle. Fehlt eine Spalte,
  verwendet die Firma vermutlich einen anderen Namen.
- Geschäftsjahre, die nicht im Dezember enden (z. B. Apple im September), sind eingeplant, aber nur
  künstlich getestet.
- **Idee 63** ist Textsuche mit Regeln, keine KI. Sie erkennt übliche englische Formulierungen und
  übersieht Tabellen und ungewöhnliche Sätze. Jede gefundene Prognose hat den Originalsatz dabei.
- **Altman Z''** passt nicht für Banken und Versicherungen.
- Die Ereignisstudie (`ereignisse.ereignisstudie`) braucht Kurse (z. B. aus yfinance). Unter etwa
  20 Ereignissen sagt sie nichts Verlässliches.

## Was (noch) fehlt: Ideen 69 und 70

Beide sind in deiner Liste mit niedriger Erfolgschance bewertet, und es gibt keine gute freie Quelle:

- **69 Stellenanzeigen:** Verlässliche Zeitreihen gibt es nur bei kostenpflichtigen Anbietern.
  Webseiten selbst auszulesen ist rechtlich und technisch heikel.
- **70 Patente:** Das US-Patentamt bietet eine kostenlose Schnittstelle (PatentsView) mit eigenem
  Schlüssel. Das wäre machbar, gehört aber zu den langfristigen Hypothesen. Erst sinnvoll, wenn 61 bis 68
  mit echten Daten laufen.

## Rückgängig machen

Alles steckt im Ordner `unternehmen/`. Zum Entfernen genügt:

```powershell
Remove-Item -Recurse unternehmen
```

Mit Git geht es auch Commit für Commit: `git log --oneline` zeigt die Commits, die mit „Unternehmen“
beginnen, `git revert <nummer>` nimmt einen davon zurück.

Für historische Konsensvergleiche gehört die Spalte `geschaetzt_am` mit ISO-Zeit und Zeitzone in die Konsensdatei. Bei bekanntem Meldetermin zählt die jüngste Schätzung vor diesem Termin. Ist nur der Bekanntgabetag dokumentiert, zählt konservativ ein früherer Tag.
 
## Lieferplan und Fertigwaren

`python -m unternehmen.lieferplan_studie --ausgabe unternehmen/lieferplan_bericht.txt` rechnet den Pilot aus dem lokalen SEC-Archiv neu. In der Oberfläche steht das Ergebnis unter „Berichte“. Das Quellenregister im Modul enthält die historischen 737-Lieferraten und gemeldeten Bauteilsätze. Die SEC-Kennzahl für den Bestand fertiger Waren wird zum jeweiligen historischen Stichtag ausgewertet.
