# Ist-Architektur von Argos

Phase 0 · Bestandsprüfung vom 1. Dezember 2026

Die Prüfung umfasst die aktiven Quell-, Konfigurations-, Dokumentations-, Schema- und Testpfade. Kursbestände wurden über freiliegende Abrufmetadaten und vorhandene Manifeste inventarisiert. Die Kopie ist lokal verfügbar, `git status` erkennt darin kein Repository. Commit-Stand, Remote, produktive Laufzustände und Historie von Berechtigungen bleiben daher unbelegt. Archivkopien, Brokerzugänge, Zugangsdaten und Holdout-Inhalte lagen außerhalb der Prüfung.

## Bestätigte Befunde

| Prüfgebiet | Bestand und Grenze |
|---|---|
| Argos Core und Backtesting | Die Core-Funktionen liegen in Root-Skripten. `validierung.simuliere` rechnet aus täglichen Open-/Close-Reihen und Zielgewichten Brutto-/Nettorenditen, ausgeführte Gewichte und Kosten. Der Standardpfad handelt zur nächsten handelbaren Eröffnung. Risiko-Backtests, Ereignisstudien und Intraday-Replays besitzen eigene Rechenpfade. [Simulator](../../validierung.py#L279) · [Daten-Backtest](../../echtdaten/backtest_echt.py) · [Risiko-Backtest](../../backtest_mit_risiko.py) |
| Daten und Versionierung | Tagesreihen sind als Archivstände und dokumentierte Abrufe vorhanden. Kursstände lassen sich einfrieren. Abruf-, Daten- und Referenzversionen haben jeweils ihren eigenen Geltungsbereich. Eine spätere Archivkopie beweist keine damalige Datenverfügbarkeit. [Datenquellen](../../DATENQUELLEN.md) · [Archiv](../../echtdaten/archiv.py) · [Laufzettel](../../laufzettel.py) · [Datenbefunde](evidence/data-core.md) |
| Features | Ein Merkmalskatalog bündelt Preis-, Kontext- und Regimefeatures. Der Preis- und Kontextpfad prüft einzelne Bedingungen über die ganze Eingabereihe. Diese Bedingungen und die datumsindexierte Schnittstelle brauchen unabhängige Point-in-Time-Nachweise, bevor das Verhalten übernommen wird. [Merkmalskatalog](../../modelle/merkmale.py#L62) · [Preismerkmale](../../modelle/merkmale.py#L119) |
| Statistische Modelle | Vorhanden sind Volatilitätsränge, Trendzustände, ein NumPy-Gauss-HMM mit vorwärts gefilterter Inferenz, BOCPD, PELT und Drift-Diagnostik. Expandierende Volatilitätsränge bilden einen anderen Schätzer als die im Studienentwurf pro Trainingsabschnitt eingefrorenen Quantile. PELT arbeitet anhand einer gesamten Reihe. Die HMM- und Strukturbruchfunktionen sind Ausgangspunkte für spätere geprüfte Module. [Regime](../../modelle/regime.py) · [Strukturbruch](../../modelle/strukturbruch.py) · [Drift](../../modelle/drift.py) |
| Modelltraining und Validierung | Argos hat Walk-Forward, Vergleichsrenditen, Kostenstress und einen Legacy-Holdout-Tresor. Der Prognosepfad prüft die Label-Verfügbarkeit beim Training. Aegis ergänzt Future Mutation, Random Timing, eigene Prüfnachweise und kontrollierten Zugriff. Das Tagesprotokoll hat aktuell eigene feste Strategieprofile. Ein Chronos-Protokoll mit Prüfung der Zeitstempel und des Fits fehlt. [Walk-Forward](../../validierung.py#L1525) · [Prognosepfad](../../modelle/prognose.py) · [Tresor](../../validierung.py#L1115) · [Aegis-Prüfungen](../../Aegis/validation.py) |
| Mnemosyne | Das lokale Register verwaltet Versionen, Experimente, Runs und Artefakte. Das Modul-Gateway kennt Chronos-Einträge vom Typ `dataset` und `regime`. Ein fachspezifischer Payload-Vertrag und ein Chronos-Schreibadapter fehlen. [Schema](../../Mnemosyne/schema.v1.sql) · [Modul-Eingang](../../Mnemosyne/integration.py) |
| Aegis | Ein unabhängiger Prüfpfad kann synthetische Fixtures prüfen und enthält Bausteine für Kosten, Ausführungszeitpunkt und abhängige Stichproben. Vorhandene Regime-Diagnostik ist enger als die geplante Chronos-Validierung. [Protokoll](../../Aegis/protocol.py) · [Diagnostik](../../Aegis/extensions.py) |
| Oracle | Die MySQL-basierte Oracle-Infrastruktur speichert wirtschaftliche Informationen mit Informations- und Erfassungszeitständen. Eine öffentliche allgemeine Vintage-Schnittstelle für Chronos wurde im bestehenden Server nicht gefunden. Makrodaten sind für CHR-001 entbehrlich. [Oracle-Schema](../../Oracle/docs/oracle/schema.v1.sql) · [Oracle-Server](../../Oracle/server.py) |
| Prometheus | Lokal liegt der Planungsstand vor. Der Projektordner enthält einen Einstieg in die Phase-0-Verträge. Eine Runtime für Methodenübergaben wurde im aktiven Quellbestand nicht gefunden. [Prometheus](../../Prometheus/README.md) · [Modulbefunde](evidence/integrations.md) |
| MT5 | Ein Demo-Ausführungsablauf, Brokerattrappe und Intraday-Datenprüfer sind vorhanden. Der Tagesreader schließt den laufenden Balken aus und liefert datierte Reihen, deren Zeitzonen- und Veröffentlichungssemantik für Chronos belegt werden muss. Die Prüfung umfasst die Schnittstellen im Code. [MT5-Pfad](../../paper_trading_mt5.py) · [Demo-Testattrappe](../../mt5_attrappe.py) |
| API und Frontend | Argos erzeugt einen lokalen JSON-Snapshot für die statische Oberfläche auf Loopback. Mnemosyne und Oracle besitzen eigene lokale Server. Im geprüften Argos-Startskript liegt keine gemeinsame Forschungs-REST-API vor. Die MVP-Oberfläche lässt sich als schreibgeschützte Projektion entwerfen. [Argos-Frontend](../../oberflaeche_starten.py) · [Datensnapshot](../../oberflaeche_daten.py) · [Mnemosyne-Server](../../Mnemosyne/server.py) |
| Tests und Betrieb | Die aktive Kopie verwendet lokale `unittest`-Suiten mit synthetischen Testfällen und temporären Registern. Tages- und Monatsskripte betreiben Paper Trading und Regelprüfung. Der Chronos-Tagesablauf braucht einen separaten Einstieg. [Tests im Argos-README](../../README.md#tests) · [Tageslauf](../../taeglich.ps1) · [Monatslauf](../../monatlich.ps1) |
| Kostenmanagement | Argos rechnet simulierte Handelskosten über `KostenModell`. Oracle hat ein eigenes Budgetbuch für Erhebungskosten. Eine modulübergreifende Chronos-Freigabe oder externe Einkaufseinrichtung ist aus den geprüften Pfaden nicht ersichtlich. [Simulationskosten](../../validierung.py#L130) · [Oracle-Budget](../../Oracle/operations.py) |

## Annahmen für die Planung

- Das MVP kann Python und die vorhandene lokale Bibliotheks- und Testumgebung nutzen. Das zuständige Team kann Entscheider- und Prüferrollen für freigegebene Forschungsdaten einrichten.
- Die vorhandene Argos-SMA-Regel ist ein geeigneter Kandidat für eine neue explorative Untersuchung. Ein SPY-Archivstand dient als Datenkandidat. Beide werden erst mit Dimensions-, Kalender-, Rechte- und Zeitnachweis an eine Studie gebunden.

## Offene Entscheidungen

- Der Datenverantwortliche muss den zulässigen Datensatz, die Vintage- und Session-Evidenz sowie die abhängige Bestätigungsstichprobe festlegen.
- Die Betreiber von Mnemosyne und Aegis müssen den genauen Registrierungs- und Validierungspfad abstimmen. Der Review legt ebenso die Laufzeitgrenze und den Modus der lokalen Projektion fest.

## Wissenschaftliche Unsicherheiten

Kursabdeckung allein sagt nichts über Informationsverfügbarkeit, Robustheit, Kalibrierung oder wirtschaftlichen Zusatznutzen aus. Frühere Argos-Untersuchungen können die Hypothesenauswahl beeinflusst haben. Der Nachweis von Falschalarmen oder Erkennungsverzögerungen benötigt bekannte synthetische Zustände oder unabhängig definierte Referenzen.

[Wiederverwendungsmatrix](02-component-reuse.md) · [Offene Entscheidungen](26-open-decisions.md)
