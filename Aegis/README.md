# Aegis · Validierung und Research-Risiko

**Version 1.0 · lokale Umsetzung bis Phase 7.** Aegis verwendet den bestehenden Argos-Simulator, bindet Prüfergebnisse an versionierte Protokolle und trennt Entwicklung, Holdout und prospektive Beobachtung. Das Register läuft lokal mit SQLite und hat eine dokumentierte Schnittstelle für den späteren kanonischen Mnemosyne-Anschluss. [Betrieb und Grenzen der Abnahme](docs/aegis/betrieb.md)

## Ausprobieren

Im Projektordner `trading_ki` mit der vorhandenen Python-Umgebung ausführen.

```powershell
.\.venv\Scripts\python.exe -B -m Aegis demo
.\.venv\Scripts\python.exe -B -m Aegis demo --null
.\.venv\Scripts\python.exe -B -m unittest Aegis.tests.test_aegis
```

Der erste Befehl erzeugt einen positiven synthetischen End-to-End-Fall, der zweite testet eine Strategie im Nullmarkt. Beide verwenden temporäre lokale Register. Mit `demo --output Aegis/state/mein-test` lassen sich die synthetischen Artefakte in einem leeren Ordner ablegen.

## Architektur-Audit aus Phase 0

- Argos hat bereits fünf verbindliche Entwicklungsprüfungen, eine Hypothesenliste, einen Laufzettel und einen dokumentierten Holdout-Prozess. Die geplante Aegis-Schicht verwendet diese Bausteine und macht Prüfung, Forschungshistorie und Demofreigabe an exakten Versionen nachvollziehbar.
- Synthetische Messungen zeigen Unterschiede zwischen der derzeitigen Walk-Forward-Rendite und einer durchgehenden Simulation der tatsächlich gewählten Varianten. Zirkulär verschobene Signale können zu anderen ausgeführten Handelszahlen führen. Die Sharpe-Inferenz zeigt beim geprüften autokorrelierten Nullmodell erhöhte Fehlalarme.
- Eine eigenständige Mnemosyne-Implementierung war im verfügbaren Projektstand nicht auffindbar. Die Argos-Forschungsartefakte und der Oracle-Vertrag sind Ausgangspunkte für den geplanten Anschluss.

## Dokumente

| Dokument | Inhalt |
|---|---|
| [Architektur-Audit](docs/aegis/audit.md) | Current Architecture Report, Existing Validation Audit und offene Prüfpunkte |
| [Wissenschaftliche Methodik](docs/aegis/methodik.md) | Scientific Methodology Review, synthetische Messungen, Quellen und Abnahmekriterien für die Verfahren |
| [Zielarchitektur](docs/aegis/architektur.md) | Target Architecture und Component Reuse Matrix für alle 15 Module |
| [Prüfprotokolle](docs/aegis/protokolle.md) | Validation Protocol Specification und Statistical Test Catalogue |
| [Integrität und Entscheidungen](docs/aegis/integritaet-und-entscheidungen.md) | Research Integrity Firewall Design, Security and Access Control Design und Decision Engine Specification |
| [Daten und Schnittstellen](docs/aegis/daten-und-schnittstellen.md) | Data Model und Mnemosyne Integration Contract |
| [Tests und Abnahme](docs/aegis/tests-und-abnahme.md) | Red Team Laboratory Design, Test Strategy und MVP Acceptance Criteria |
| [Umsetzung](docs/aegis/umsetzung.md) | Prioritized Implementation Backlog, Architecture Decision Records und Development Roadmap |

## Audit-Messungen wiederholen

Die historischen Messfälle erzeugen Marktdaten im Speicher und geben JSON aus. Die Endung `.py.txt` hält dieses Audit-Skript aus dem Bestandsfingerabdruck von `laufzettel.py` heraus. [Messskript](audit_probes.py.txt)

```powershell
.\.venv\Scripts\python.exe -B -c "import runpy; runpy.run_path('Aegis/audit_probes.py.txt', run_name='__main__')"
```
