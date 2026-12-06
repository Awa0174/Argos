# Target Architecture

## Vorgeschlagene Systemgrenzen

Mnemosyne besitzt Forschungsidentitäten, unveränderliche Registrierungen, Laufzustände, Daten- und Artefaktreferenzen sowie die zugehörige Historie. Argos führt Berechnungen aus. Aegis entscheidet über Validierung und Freigabe und übermittelt dazu unveränderliche Belege. Oracle besitzt seine Quellobjekte, Vintages und lokalen Workflows. Mnemosyne speichert geprüfte Integrationsreferenzen mit ihrem Herkunftsnachweis.

```mermaid
flowchart LR
    Argos["Argos Backtests und Studien"] --> Gateway["Lokale Python-Schnittstelle"]
    Oracle["Oracle v1 Export"] --> Gateway
    Aegis["Aegis Validator"] <--> Gateway
    Gateway --> Registry["Registry und Governance"]
    Registry --> Store["SQLite · Metadaten, Audit, Outbox"]
    Registry --> Vault["Dateispeicher · nach Zugriffsbereich"]
    Store --> View["Autorisierte Forschungsprojektion"]
    View --> UI["Argos Research Dashboard"]
```

1. Schreibbefehle validieren Identität, Schema, Versionen, Rechte und fachliche Zustandsübergänge. Ein genehmigter Befehl erzeugt die Zustandsänderung, den Auditbeleg und optional das Outbox-Ereignis in einer Transaktion. Der Worker beginnt erst nach persistierter Startquittung.
2. Der erste Adapter kapselt einen Parametertest mit der vorhandenen Simulation `validierung.simuliere` und der SMA-Regellogik. Er nutzt die Fixture-Daten sowie die Kurs- und Laufzettellogik für Formatkompatibilität. Der Adapter löst weder einen bestehenden Regel-Gesamtlauf noch einen Paper- oder Holdout-Lauf aus. Phase 2 ergänzt ausdrücklich einen Pfad im normalen Forschungsbetrieb.
3. Die relationale Registry ist für neue Mnemosyne-Läufe die führende Aufzeichnung. Bestehende Journale bleiben Quellen und während der Übergangszeit auch Export- oder Kompatibilitätsschnittstellen. Ein kanonischer Lauf wird anhand seiner stabilen ID mit einem zusätzlichen Legacy-Eintrag abgeglichen. Der ursprüngliche Herausgeber bleibt für vorhandene Argos-/Aegis-Entscheidungen zuständig.
4. SQLite läuft auf einem lokalen Datenträger, mit Foreign Keys je Verbindung, kurzer Schreibtransaktion, Busy-Timeout und expliziter Versionierung der Migrationen. Datenbank, WAL und Audit werden ausschließlich vom Dienst geöffnet. Authentisierte Python-Aufrufe und eine CLI bilden den Vertrag v1. Die bestehende React-Oberfläche erhält eine reduzierte, autorisierte Leseprojektion.
5. Für echte Holdouts folgen getrennte Konten und ein kontrollierter Validator. Unter einem gemeinsamen Konto ist der Pilot auf Fixtures oder explizit freigegebene Entwicklungsdaten beschränkt. [Rechtegrenzen](governance-und-integritaet.md)

Der Pilot benennt einen festen Worker für die Argos-Berechnung. Ein Ausführungsversuch durchläuft Registrierung, Eingabeprüfung, persistierten Start, Berechnung, Artefaktprüfung und Finalisierung. Ein Neustart überprüft den letzten bestätigten Zustand und vorhandene Ergebnisse. Eine Wiederzustellung finalisiert denselben Lauf. Eine Neuberechnung erhält nach dokumentiertem Abbruch eine eigene ID mit Vorgängerbezug. Die erste Anbindung an einen bestehenden Einstieg erfolgt opt-in und führt nur den ausdrücklich gewählten Forschungszweig aus.

## Component Reuse Matrix

| Modul | Wiederverwendbarer Bestand | Mnemosyne-Arbeit |
|---|---|---|
| 1 · Research Registry | `status/studien.json`, Etappen, Ideen und bestehende IDs | Typisierte Identitäten, Versionen, Herkunft und Aliase |
| 2 · Hypothesis Registry | `HYPOTHESEN.md`, `regeln.hypothesen_laden`, Oracle Registry | Strukturierter Import, Entwürfe und unveränderliche Hypothesenversion |
| 3 · Experiment Protocol Engine | Fenster, Seeds, Kosten und Parameter in Regel- und Studiencode, Oracle-Design | Explizite Protokollfelder und gemeinsame Klassifikation |
| 4 · Immutable Registration Engine | Oracle-Designhash und Vorgänger-ID | Atomarer Freeze beider Fassungen, vollständiger Hash, UTC, Amendments und Audit |
| 5 · Experiment Tracking Engine | `laufzettel`, `auftragsbuch`, Start/Ende und Intraday-Sonderbelege | Persistierter Start, Terminalzustände, Wiederanlauf und Adapter je Laufart |
| 6 · Research Lineage Engine | `Versuchsbuch`, `VersuchsStand`, `kurse_von` | Vollständigkeitskennzeichen im MVP, genealogische Beziehungen ab Phase 4 |
| 7 · Data Provenance Engine | `echtdaten.archiv`, `VintageReihe`, Oracle-Manifest | Quellrechte, Zeitstände, Transformationen und belegte Herkunft vereinheitlichen |
| 8 · Dataset Versioning Engine | eingefrorene Kurse, Quellabrufe, Vintages | Vollständige Prüfsummen, feste Versionen und Vorgänger |
| 9 · Scientific Artifact Vault | Oracle `Blobs` und bestehende gzip-Archive | Zugriffsklassen, atomare Ablage, Hashprüfung und Manifest |
| 10 · Reproducibility Engine | `--kurse-von`, bestehende Simulations- und Replay-Funktionen | Wiederherstellbares Manifest, versionierte Adapter und Toleranzvergleich |
| 11 · Negative Results Intelligence | Studienurteile, Fehlerfälle und Aegis-Methodik | Fachliches Ergebnis getrennt vom Laufstatus, versionierte Fehlerklassifikation |
| 12 · Duplicate Research Detector | Legacy-Hashes, Gruppierung und Gleichlauf | Exakte Fingerprints im MVP. Struktur, Semantik und Signalvergleich später |
| 13 · Evidence & Confidence Engine | Prüfresultate und Studienberichte | E0–E6 als begründete Review-Skala ab Phase 4 |
| 14 · Scientific Claim Registry | Freitext in Ergebnisberichten | Versionierte Behauptung, Geltungsbereich, Review und Gegenbelege ab Phase 4 |
| 15 · Research Knowledge Graph | Oracle-Graph für eigene Events, relationale Objektbezüge | Typisierte Relationen mit Nachweis. Fachübergreifende Graphabfragen ab Phase 5 |
| 16 · Contradiction Intelligence | Widersprüchliche historische Studien als Material | Scope-Vergleich, Review und Folgefragen ab Phase 4 |
| 17 · Research Gap Analyzer | Studienkatalog, Markt- und Modusmetadaten | Abdeckung nach Mechanismus, Unabhängigkeit und Evidenz ab Phase 6 |
| 18 · Research Priority Engine | Ideen und offene Dateneignung in `status/` | Begründete Priorisierung nach Informationswert und Aufwand ab Phase 6 |
| 19 · Meta-Research Engine | Laufzeit, Versuchszahl und bestehende Ablationslogik | Prospektiver Vergleich der Forschungsentscheidungen ab Phase 7 |
| 20 · Research Intelligence Assistant | Bestehende optionale LLM-Anbindungen | Referenzgeprüfte Antworten aus freigegebener Sicht, optional ab Phase 6 |

Das Provenienzmodell übernimmt die Trennung von Entität, Aktivität und verantwortlichem Akteur. Metadaten sollen auffindbar sein, während der Zugriff auf Belege den jeweiligen Rechten folgt. [W3C PROV-DM](https://www.w3.org/TR/prov-dm/) · [FAIR Guiding Principles](https://doi.org/10.1038/sdata.2016.18)

MLflow deckt Runs, Parameter, Metriken und Artefakte ab. DVC kann versionierte Daten und Experimente verwalten. Die vorgeschlagene erste Umsetzung verwendet die vorhandenen Argos-Formate und eine einzige Mnemosyne-Registry. Eine spätere Anbindung lohnt sich bei konkretem Bedarf an deren Integrations- oder Versionsfunktionen. [MLflow Tracking](https://mlflow.org/docs/latest/ml/tracking) · [DVC Experiment Tracking](https://doc.dvc.org/start/experiments/experiment-tracking)
