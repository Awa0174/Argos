# Domain Model

| Objekt | Fachliche Bedeutung |
|---|---|
| Forschungsprogramm, Projekt, Forschungsfrage | Hierarchie von längerfristigem Ziel bis zur präzisen Frage. Eine Frage kann mehrere voneinander unterscheidbare Hypothesen haben. |
| Hypothese und Hypothesenversion | Prüfaussage einschließlich Mechanismus, Null- und Alternativhypothese, Scope, primärem Endpunkt, Datenanforderungen, Störfaktoren, Ausschlussregeln, Vorgängern und Einschränkungen. |
| Forschungsprotokoll und Protokollversion | Methode, Parameterraum, Stichprobe, Datenfenster und Zeitstand, Kapital und Kosten, Benchmark, statistisches Verfahren, Abbruchregeln, Reproduktionstoleranzen sowie Aegis-Anforderungen. |
| Strategiefamilie, Strategie, Strategieversion | Ökonomischer Mechanismus, konkrete Strategie und reproduzierbare Fassung von Logik und Parametern. Fachliche Familie und beobachtete Ergebnisabhängigkeit sind eigene Merkmale der Variantenhistorie. |
| Registrierung | Unveränderliche gemeinsame Bindung von exakter Hypothesen- und Protokollversion vor Ausführungsbeginn. Die Registrierung trägt Autor, UTC, Hash und bei einem Amendment den Vorgänger und die Begründung. |
| Experiment | Geplante Untersuchung mit Zweck, strategischem Bezug und registriertem oder explorativem Design. |
| Versuch, Lauf, Laufereignis | Ein Variantentest mit dokumentierter Bedeutung, eine physische Ausführung und deren Zustandsänderung. Ein Batch kann mehrere Varianten rechnen. Replay und Retry werden als eigene Ausführungen mit Vorgänger geführt. Die erneute Nachrichtenübertragung behält dieselbe Ausführung. |
| Datenquelle, Datensatz, Datenversion | Anbieter und Nutzungsrechte, logische Datenidentität sowie unveränderlicher Stand mit Manifest und Herkunft. |
| Metrik, Validierungsresultat, Artefakt | Messwert mit Einheit und Methodenversion, Entscheidung oder Prüfung von Aegis sowie zugehörige Datei bzw. Versandmanifest. |
| Finding und Claim | Finding interpretiert eine konkrete Untersuchung. Claim beschreibt eine prüfbare Aussage mit Geltungsbereich, Einschränkungen und versioniertem Review. |
| Evidenzbeziehung, Publikation, Forschungsaufgabe | Nachweisgerichtete Relation, versionierte Literaturreferenz und vorgeschlagene Folgearbeit mit Herkunft und Status. |

UUIDs sind interne Schlüssel. Optionale öffentliche IDs wie `MN-H-0001` werden innerhalb eines Typs eindeutig vergeben und bleiben stabil. Fremde IDs werden über `(Quellsystem, Herkunftsraum, Typ, Fremd-ID, Fremdversion)` abgebildet. Der Herkunftsraum trennt etwa Fixture und Produktivdaten. Identitäts-, Versions- und Zeitinformationen werden explizit getrennt. Unbekannte belegrelevante Werte tragen `null` und einen Grund wie `not_recorded`, `missing_artifact`, `not_applicable` oder `unverified`.

# Database Schema

Logisches SQLite-Schema v1 für die Implementierung. `id` bezeichnet einen Primärschlüssel. `(objekt_id, version)` ist je Versionstabelle zusätzlich eindeutig. Alle Beziehungen verwenden Fremdschlüssel auf exakte Fassungen, wo sich Inhalte ändern können.

| Tabellen | Schlüssel und Bezug | Felder und Invariante |
|---|---|---|
| `actors`, `access_policies` | `actor_id`, authentifizierte Identität und Policy-Version | Rolle, Projektbezug, zulässige Aktionen und Zonen. Rechte folgen dem authentifizierten Akteur. |
| `research_programs`, `research_projects`, `research_questions` | `id`, Programm → Projekt → Frage | Titel, Eigentümer, Ursprung und Status. Flexible fachliche Verknüpfungen bleiben möglich. |
| `hypotheses`, `hypothesis_versions` | Hypothese → Frage, Version → Hypothese | Entwurfsidentität, kanonischer Inhalt, Hash, Vorgänger und Ersteller. Änderungen ergeben neue Versionen. |
| `research_protocols`, `protocol_versions` | Protokoll → Projekt, Version → Protokoll | Kanonisches Design, Methodenversion und Vorgänger. |
| `registrations` | `registration_id`, zwei Versions-FKs, optionaler Vorgänger | UTC-Serverzeit, Registrierungs-Hash, Grund und Audit-ID. Append-only. |
| `strategy_families`, `strategies`, `strategy_versions` | Familie → Strategie → Version | Mechanismus, Code-/Parameterhash, fachlicher Vorgänger und Provenienz. |
| `experiments` | Projekt, Hypothesen-/Protokollversion, Registrierung und optional Strategieversion | Zweck und Eingabedefinition. Ein bestätigendes Experiment zeigt auf die exakt passende Registrierung. |
| `research_trials`, `experiment_runs`, `run_events` | Versuch → Experiment und Variante, Lauf → Experiment und optional Vorgängerlauf, Ereignis → Lauf | Einzigartige Start-ID und Reihenfolge, Datenmodus, Seed, Umgebung, Reproduktionsart. Ein terminales Ereignis je Lauf. Gruppenläufe binden ihre Versuche über eine Zuordnungstabelle. |
| `data_sources`, `datasets`, `dataset_versions`, `dataset_lineage` | Quelle → Datensatz → Version, Lineage zwischen Datenversionen je Transformation | Zeitbezug, Rechte, Manifest, Hash, Transformationsversion, Schutzklasse. |
| `artifacts`, `run_artifacts`, `run_datasets`, `run_manifests` | Artefaktidentität und Eindeutigkeit über `(storage_scope, sha256)`. Zuordnungen je Lauf und Rolle. | Länge, Typ, Speicherstatus und Klassifikation. Manifest fixiert exakte Eingaben und Ergebnisse. |
| `run_metrics`, `failure_reasons` | Schlüssel je Run/Versuch und Metrik/Fenster, Fehlercode je Taxonomieversion | Wert oder Fehlgrund, Einheit, Frequenz, Methode, Stichprobe, Kostenkonvention, Intervall und Ausfallgrund. |
| `validation_runs`, `validation_results`, `validation_decisions` | Lauf und Testversion, bei Entscheidungen externer Versionsschlüssel samt Geltungsbereich | Aegis-Identität, Eingabe- und Beleggrenzen, Ergebnis, Nachweis, Herkunft. Eine Korrektur verweist auf den Vorgänger. |
| `external_refs`, `migration_records` | Eindeutige externe Schlüssel und stabile Import-ID | Importbatch, Originalhash, Adapterversion, Zeilen-/Dateilokalisation und Konfliktstatus. |
| `holdout_access_events`, `audit_events` | Append-only Ereignisse und Sequenzen je Schutzbereich | Zustände der Kontingente, minimale Zugriffsbelege, Audit-Hash und vorheriger Hash. |
| `inbox_events`, `outbox_events`, `backup_manifests` | Eindeutig je `(producer_id,event_id)` bzw. Snapshot-ID | Payload-Hash, Quittung, Zustellung/Bestätigung, Wiederaufnahme und Sicherungsbezug. Audit und fachliches Ereignis bleiben unveränderlich. |

Leseprojektionen dürfen aktuelle Zustände und privat nutzbare Indizes neu aufbauen. Run-Finalisierung, Registrierung, Import und Event-Annahme sind transaktional. Foreign Keys, eindeutige Schlüssel und Datenbank-Trigger schützen festgeschriebene Fassungen gegen versehentliche Änderungen. Die Service-Transaktion prüft zusätzlich Invarianten über mehrere Tabellen. Indizes beginnen mit Projekt und erlaubter Sicht für Suchabfragen sowie Experiment-ID/Zeit für Laufabfragen. Ein privilegierter Dateizugriff bleibt außerhalb der Trigger-Schutzwirkung.

Ab Phase 4 folgen `research_findings`, `scientific_claims`, `claim_versions`, `evidence_links`, `limitations` und `contradictions`. Phase 5 ergänzt `research_relationships`, `publications` und `publication_references`. `research_queue` und `model_runs` folgen mit der Priorisierung und optionalen KI. Claim-Versionen behalten Aussage, Scope, Evidenzstufe, widersprechende und unterstützende Belege, Einschränkungen und Review. Jede wissenschaftliche Graphkante trägt Quelltyp, Beleg-ID, Ersteller, Klassifikation und Review-Status.
