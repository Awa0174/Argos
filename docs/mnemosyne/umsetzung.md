# Prioritized Implementation Backlog

| ID | Priorität | Arbeit und Abnahmebezug |
|---|---|---|
| MN-001 | P0 | Bestand prüfen, Schnittstellen und Pilot zur Prüfung vorlegen. AC-01 |
| MN-002 | P0 | UUIDs, Legacy-Aliase, Schemakern und Migrationen. AC-02 |
| MN-003 | P0 | Hypothesenregister mit Projekt und validierten Feldern. AC-03 |
| MN-004 | P0 | Protokollversionierung samt Fenster, Kosten und Replay-Toleranzen. AC-04 |
| MN-005 | P0 | Atomare Registrierung, Amendment, Freeze-Prüfung beim Start. AC-04 |
| MN-009 | P0 | Append-only Audit, transaktionale Quittung und Versionskonflikte. AC-05 |
| MN-010 | P0 | Zonen, Identitätsgrenze und geschützte Projektionen. AC-13 |
| MN-006 | P0 | Bestehende Argos-Backtestlogik anbinden, Start/Ende und Abbruch persistieren. AC-06 |
| MN-007 | P0 | Quellen und Datenstände mit Zeitbasis und Partition binden. AC-07 |
| MN-008 | P0 | Vault, Manifest, Hashprüfung und Quarantäne. AC-08 |
| MN-011 | P0 | Manifest, autorisierter Replay und Vergleichsbericht. AC-14 |
| MN-014 | P1 | Negative Ergebnisse und Ausfallgründe erfassen. AC-09 |
| MN-012 | P1 | Historischer Import mit Dry-Run, Provenienz und Abgleich. AC-10 |
| MN-013 | P1 | Exakte Duplikate erkennen. AC-11 |
| MN-015 | P1 | Aegis-v1-Vertrag, autorisierte Testimplementierung und Oracle-v1-Referenzen. AC-12 |
| MN-016 | P1 | Autorisierte Suche mit optionalem SQLite-FTS5-Index und einfacher Rückfallabfrage. AC-17 |
| MN-017 | P1 | Bestehende Oberfläche um Research-Übersicht und Inspector ergänzen. AC-18/19 |
| MN-018 | P0 | Verschlüsselte Sicherung, Abgleich und Wiederherstellung. AC-15 |
| MN-019 | P0 | Integrationstests, Ausfall- und Informationsgrenzen prüfen. AC-16 |
| MN-020 | P1 | Bedienung, Betrieb und Implementierungsstand dokumentieren. AC-20 |

Erster kritischer Pfad nach Planprüfung ist MN-002/003/004/005/009. Darauf bauen MN-006/007/008/011 und der erste End-to-End-Replay auf. MN-010 beginnt in Phase 1, damit Suche, Import und Projektion von Anfang an dieselben Rechte verwenden. Backup, Migration und Oberfläche werden erst mit den betreffenden Abnahmebelegen freigegeben. [Abnahmebedingungen](tests-und-abnahme.md#mvp-acceptance-criteria)

# Development Roadmap

| Phase | Planungshorizont | Prüffähiges Ergebnis |
|---|---|---|
| 0 · Architecture Audit | Aktueller Stand | Inventar, Wiederverwendung, Schutzgrenzen und geprüfter Integrationsentwurf |
| 1 · Scientific Foundation | Woche 1–2 nach Planprüfung | Typisierte Identitäten, Hypothesenregister, Protokollversionen, Freeze und Audit |
| 2 · Persistent Research Memory | Woche 2–4 | End-to-End-Pilot mit Argos-Berechnung, Fehlerpfaden, Vault und reproduzierbarem Manifest. Anbindung an einen normalen Forschungsstartpfad. |
| 3 · Migration & Core Integration | Woche 4–6 | Lesender Import, exakte Duplikate, Suche, Dashboard, Aegis-Vertragstest und Recovery. Abschluss des MVP nach Abnahme. |
| 4 · Scientific Knowledge | Monat 2–3 | Lineage, Findings und Claims mit Review, Gegenevidenz und Korrekturen |
| 5 · Knowledge Infrastructure | Monat 3–4 | Typisierte Graphabfragen, Literatur und modulübergreifende Sichten |
| 6 · Research Intelligence | Monat 4–5 | Struktur-, Semantik- und Verhaltensähnlichkeit, Lückenanalyse, Priorisierung und optionaler Assistent |
| 7 · Meta-Research & Hardening | Monat 5–6 | Messung des Forschungsnutzens, größere Wiederherstellungsübungen und Performanceprüfung |

Für Phase 7 wird ein Vergleich von Forschungsabläufen mit und ohne Mnemosyne-Unterstützung vorab registriert. Die Vergleichsgruppe erhält das gleiche Forschungsbudget und denselben zulässigen Datenzugang. Kriterien sind zum Beispiel wiederholte unnötige Versuche, Quote nachvollziehbarer Reproduktionen, Zeit bis zur Entscheidung und Anteil unabhängiger Bestätigungen. Ein gemeinsamer Wissensbestand kann die Gruppen beeinflussen. Die Vergleichseinheit und mögliche Informationsübertragungen sind im Protokoll zu berücksichtigen. Bei unklarer Evidenz bleiben die Effekte und Priorisierungsschätzungen offen.

# Architecture Decision Records

Alle Einträge sind Vorschläge zur Prüfung.

| ADR | Entscheidung | Begründung und Folge |
|---|---|---|
| ADR-01 | SQLite für lokale Mnemosyne-Metadaten. Oracle bleibt bei MySQL. | SQLite passt zu einem lokalen Dienst mit wenig gleichzeitiger Schreiblast. Schema, konkurrierende Schreibvorgänge und Restore werden gemessen. Bei mehreren Rechnern oder anhaltender Schreibkonkurrenz folgt eine erneute Datenbankentscheidung. |
| ADR-02 | Bestehende Argos-Berechnung mit persistenter Laufsteuerung. | Der Pilot verwendet die vorhandene SMA-Regellogik und Simulation. Die Integration beginnt an einem ausdrücklich ausgewählten Forschungsstartpunkt. |
| ADR-03 | Registrierungen, Laufereignisse und Entscheidungen bleiben append-only. Kanonische JSON-Bytes und voller SHA-256. | Deterministische Reihenfolge, Versions- und Zeitformat sowie plattformübergreifende Testvektoren sind Teil des Vertrags. Für neue Hashprofile ist RFC 8785 die vorgeschlagene Basis. Bestehende Oracle-Hashes werden nach dem Oracle-Vertrag verifiziert. [RFC 8785](https://www.rfc-editor.org/rfc/rfc8785) |
| ADR-04 | Dateivault nach Schutzbereich und nur autorisierter Zugriff über den Dienst. | Die DB enthält Referenzen auf Dateien. Die Quittung folgt auf die Publikation der Datei. Die Betriebsspezifikation behandelt verwaiste Dateien und Sicherungen. |
| ADR-05 | Typisierte lokale Schnittstelle, Audit und SQL-Outbox. | Wiederanlauf und idempotente Verarbeitung ohne zusätzliche Messaging-Infrastruktur. HTTP-Fassade erst bei bestätigtem Bedarf. |
| ADR-06 | Feste Leseprojektionen für Dashboard und Suche. | Schutzklasse und Rechte gelten vor Selektion und Aggregation. Externe Moduladapter erhalten nur die für ihre Aufgaben benötigten Felder. |
| ADR-07 | Fixture-Pilot mit isoliertem Speicher. Gesonderte Betriebsfreigabe für echte Holdouts. | Die bestehende Arbeitskopie kann Rechte und Vollständigkeit des geschützten Altbestands noch nicht belegen. |

# Cost and Resource Estimates

Der sichtbare Kurs- und Rohdatenbestand umfasst zusammen rund 59,6 MiB, ohne Intraday-Sonderarchive, Oracle-Daten, Codepakete oder Sicherungskopien. Das ist eine Teilmessung aus dem Audit. Der lokale Pilot benötigt keine bezahlte API oder Cloud-Infrastruktur. Für zusätzliche Ausgaben bleibt der Rahmen von 0–10 Euro pro Monat aus dem Memo eine Planungsannahme. Hardware oder getrennte Sicherungsmedien und ihre Kosten hängen vom tatsächlichen Speicherbedarf ab.

Für 100.000 Läufe entsprechen durchschnittlich 1 MiB neuer eindeutiger Artefakte je Lauf rund 98 GiB, bei 10 MiB rund 977 GiB vor Sicherungen und Datenwachstum. Metadaten, Kompression, Aufbewahrung, Quellkopien und tatsächlich erreichte Deduplizierung separat messen. Planungsgrundlage sind Laufzahl, neu referenzierte Bytes, Backup-Generationenzahl, täglicher Zuwachs, Restore-Durchsatz und Wartungsaufwand. Die Roadmap verwendet die Schätzwerte des Memos. Für eine belastbare Aufwandsschätzung fehlt der gemessene Pilotaufwand.

# Open Decisions Register

| Punkt | Vorgeschlagene Entscheidung | Vor welchem Schritt klären |
|---|---|---|
| D-01 · Pilot | Synthetischer täglicher SMA-Test mit eingefrorenem Korpus, festem Kostenmodell und Negativ-/Fehlerfällen. | Phase 1 |
| D-02 · Kanonische Zuständigkeit | Mnemosyne für Forschungsidentitäten und Läufe. Argos für Ausführung, Aegis für Validierungsentscheidungen, Oracle für Quellen und Oracle-Workflow. | Phase 1 |
| D-03 · Authentifizierung | Für getrennte lokale Prozesse einen Windows-IPC-Endpunkt mit OS-authentifizierter Identität prüfen. Zulässige Dienstkonten und Freigaberollen vor Integration festlegen. | Phase 1 für den Vertrag, vor echten Daten für Betriebsrechte |
| D-04 · Fehlende Altbestände | Verfügbarkeit von historischem Code, ursprünglichen Regeljournalen, Buch, Stand-Datei und Tresor klären. Sonst mit dokumentierter Lücke migrieren. | Vor Migrationsabnahme |
| D-05 · Datenrechte und Schutz | Für jede zu kopierende Quelle Lizenz und Abdeckung bestätigen. C-relevante Altpfade beim Start unter getrennten Konten tatsächlich abschirmen. | Vor realem Import bzw. geschützt verwendeten Daten |
| D-06 · Sicherungsziel | Medium, Verschlüsselung, Schlüssel- und Aufbewahrungsverfahren für den produktiven Restore festlegen. | Vor AC-15 im echten Betrieb |
| D-07 · Verträge | Aegis-Envelope, Hashprofil und Oracle-Zuordnung gemeinsam anhand synthetischer Fixtures bestätigen. | Vor produktiver Modulfreigabe |
