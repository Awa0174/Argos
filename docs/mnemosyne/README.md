# Mnemosyne · Architektur-Audit und Umsetzungsplan

**Phase-0-Planung · 1. Dezember 2026.** Einrichtung, Befehle und der aktuelle Implementierungsstand stehen in der [Mnemosyne-Anleitung](../../Mnemosyne/README.md).

Mnemosyne soll Argos-Forschung von der Hypothese über das eingefrorene Protokoll bis zum einzelnen Ausführungsversuch und seiner Reproduktion nachvollziehbar machen. Der MVP beginnt mit einem bestehenden Argos-Backtest und synthetischen Kursen. Die bestehenden Regelprüfungen, Validierungsentscheidungen und Oracle-Daten bleiben in der Verantwortung ihrer heutigen Komponenten.

Der vorliegende Projektstand enthält bereits 14 reguläre und sechs synthetische Studienstarts sowie drei separate Intraday-Starts. Bei einem regulären Studienstart fehlt der Ergebniseintrag. 31 referenzierte Kursdateien und 856 Rohdatenabrufe wurden gegen ihre vorhandenen Prüfsummen geprüft. Der allgemeine Regellaufzettel, das Versuchsbuch und der Holdout-Tresor fehlen in der Arbeitskopie. Der vorhandene Freigabestand kann daher historische Freigaben dokumentieren, aber keine vollständige Prüfhistorie belegen. [Prüfbasis und Inventar](audit.md)

Der Integrationsplan sieht einen lokalen Python-Dienst mit SQLite-Metadaten und einem prüfsummenbasierten Dateispeicher vor. Argos liefert wissenschaftliche Laufdaten über einen Adapter. Oracle behält seine MySQL-Datenbank. Aegis liefert als fachliche Autorität versionierte Prüfresultate und Entscheidungen. Der erste Pilot verwendet eine isolierte Fixture-Umgebung. Echte geschützte Holdouts benötigen getrennte Betriebssystemrechte und einen bestandenen Isolationstest. [Architektur](architektur.md) · [Integrität](governance-und-integritaet.md)

## Planungsunterlagen

| Dokument | Geforderte Liefergegenstände |
|---|---|
| [Bestand](audit.md) | Current Architecture Report |
| [Architektur](architektur.md) | Component Reuse Matrix, Target Architecture |
| [Datenmodell](datenmodell.md) | Domain Model, Database Schema |
| [Governance und Integrität](governance-und-integritaet.md) | Scientific Governance Specification, Research Integrity Specification, Security Architecture |
| [Daten und Wiederholbarkeit](daten-und-reproduktion.md) | Data Provenance Specification, Artifact Storage Design, Reproducibility Protocol |
| [Schnittstellen](schnittstellen.md) | Aegis Integration Contract, Module Integration Contracts, API Specification, Event Schema |
| [Migration und Betrieb](migration-und-betrieb.md) | Historical Migration Plan, Backup and Recovery Plan |
| [Prüfplan](tests-und-abnahme.md) | Test Strategy, MVP Acceptance Criteria |
| [Umsetzung](umsetzung.md) | Prioritized Implementation Backlog, Development Roadmap, Architecture Decision Records, Cost and Resource Estimates, Open Decisions Register |

Der Implementierungsstand dokumentiert die getroffenen Pilot- und Betriebsentscheidungen. Die folgenden Architekturentscheidungen und Abnahmekriterien stammen aus dem Audit. [Offene Entscheidungen aus Phase 0](umsetzung.md#open-decisions-register)
