# API Specification

Der MVP beginnt mit typisierten Python-Verträgen, einer lokalen CLI und einer lesenden Dashboard-Projektion. Authentifizierung und Autorisierung finden an der Dienstgrenze statt. Die HTTP-Pfade beschreiben die spätere Fassade für dieselben Befehlstypen, falls sie gebraucht wird.

| Befehl oder Abfrage | HTTP v1 | Vertrag |
|---|---|---|
| `create_project`, `create_hypothesis` | `POST /v1/projects`, `POST /v1/hypotheses` | Autorisierter Entwurf. Projekt und Frage müssen auflösbar sein. |
| `register`, `amend_registration` | `POST /v1/hypotheses/{id}/register`, `POST /v1/hypotheses/{id}/amendments` | Konkrete Hypothesen- und Protokollversion, vorhandener Vorgänger und Begründung bei Änderung. Quittung enthält kombinierte Registrierungs-ID, UTC und Hash. |
| `create_experiment`, `start_run` | `POST /v1/experiments`, `POST /v1/runs` | Zweck, exakte Versionen, Datenmodus, Worker, Start-ID, Seed. Die Startquittung muss vor der Berechnung vorliegen. |
| `finalize_run`, `get_run_manifest` | `POST /v1/runs/{id}/finalize`, `GET /v1/runs/{id}/manifest` | Erwarteter Zustand, Resultat, Metriken und zugelassene Artefakte. Lesende Antwort enthält nur autorisierte Felder. |
| `get_data_manifest`, `check_exact_duplicates`, `search` | `GET /v1/datasets/{id}/versions/{version}`, `POST /v1/duplicates/check`, `GET /v1/search` | Versionierter Scope. Suche filtert nach Projekt, Modus, Ausgang und Zeitraum. Stabile Cursor verwenden Zeit und ID, zusätzlich an Sicht und Abfrage gebunden. |
| `register_dataset_version`, `put_artifact`, `get_artifact` | `POST /v1/datasets/{id}/versions`, `POST /v1/artifacts`, `GET /v1/artifacts/{id}` | Manifest und Vollhash, autorisierter Artefakt-Scope und opake IDs. Downloads prüfen Integrität. |
| `get_audit` | `GET /v1/audit` | Berechtigter Zugriff in D mit eingeschränkten Filtern. |

Nach dem MVP folgen `POST /v1/findings`, `POST /v1/claims/{id}/review`, `GET /v1/graph`, `GET /v1/contradictions`, `GET /v1/research/gaps` und `GET /v1/research/priorities`.

Schreibanfragen binden eine Idempotenz-ID an authentifizierten Produzenten, Operation und Request-Hash. Quittung enthält Objekt-ID, Version, vollständigen Hash und `committed_at` oder einen stabilen Fehlercode. Gleiches Kommando mit gleichem Inhalt erhält dieselbe Quittung. Ein anderer Inhalt unter derselben ID führt zu `version_conflict`. Fehlercodes sind außerdem `invalid_input`, `invalid_transition`, `not_found`, `forbidden` für unabhängige Berechtigungsfehler, `missing_provenance` und `unavailable`. Bei einem dem Akteur nicht sichtbaren Objekt antwortet die Forschungsoberfläche wie bei einem unbekannten Objekt. Nach `unavailable` kann der Sender denselben Befehl wiederholen.

## Forschungsoberfläche

| Phase | Ansicht und Aufgaben |
|---|---|
| MVP | Übersicht mit autorisierten Bestandszahlen, Register für Programme, Hypothesen und Protokolle, Experiment Explorer mit Filtern und Fehlergründen, Datensatz- und Artefaktbezüge sowie Replay-Status |
| 4–5 | Strategielinien, Claims, Evidenz, Widersprüche, Knowledge Graph und Publikationen |
| 6–7 | Duplikat- und Abdeckungsanalyse, Forschungswarteschlange, Assistent und Meta-Research. Berechtigte Betriebsansichten für Sicherheit, Audit, Sicherungszustand und Einstellungen. |

Der Experiment Inspector zeigt exakte Eingabeversionen, Ausführungszustand, Urteil und dokumentierte Unsicherheit. Er vergleicht Strategie und Benchmark auf derselben Zeit- und Kostenbasis, sofern beide autorisierten Kurven vorliegen. Kostenkonvention, Einheiten, Fallzahlen und Prüfbelege erscheinen direkt beim Ergebnis. Fixture-Werte sind gekennzeichnet. Bei leeren Ergebnissen oder fehlenden Artefakten steht der jeweilige Grund an der betroffenen Ansicht. Das Design folgt dem Memo mit dunklem Hintergrund, silberner Typografie und zurückhaltenden violetten Akzenten.

# Aegis Integration Contract

Das vorgeschlagene Aegis-Profil verwendet `contract_version`, `record_type`, `id`, `created_at`, typisierte Versionsreferenzen und Payload. Der authentifizierte Aegis-Akteur wird beim Empfang aus dem Kanal ermittelt. Hashes werden über kanonisierte UTF-8-Bytes mit festem, versionsgebundenem Schema geprüft. Nachrichteneingang und persistierte Quittung sind atomar mit der zugehörigen fachlichen Änderung. [Aegis-Vertragsentwurf](../../Aegis/docs/aegis/daten-und-schnittstellen.md)

| Operation | Umfang |
|---|---|
| `get_hypothesis`, `get_strategy_version`, `get_data_manifest` | Versionierte Eingaben mit Prüfsummen und erlaubter Partition. |
| `list_trials(family, until)` | Sortiertes Register einschließlich negativer, ungültiger und abgebrochener Versuche. Stichtag, methodische Vergleichbarkeit und Vollständigkeitskennzeichen im Ergebnis. |
| `put_protocol`, `submit_validation` | Versionierte Testdefinition und dafür autorisierter Auftrag mit idempotenter Quittung. |
| `store_run`, `store_evidence`, `store_decision` | Nur Aegis schreibt seine Prüfbelege und versionierten Entscheidungen. Alle Entscheidungen binden Strategie, Protokoll, Daten, Belege, Geltungsbereich, Herausgeber und Zeit. |
| `reserve_holdout`, `record_access` | Atomare Kontingentprüfung und Zugriffsjournal im geschützten Pfad. Wirksam erst nach betrieblicher Isolation und Abnahmetest. |
| `get_approval`, `get_run`, `get_tests`, `get_report` | Berechtigter Abruf der betreffenden Version. Freigabestatus `approved`, `denied`, `expired`, `suspended` oder `unavailable`, nur mit prüfbarem Minimalnachweis. |
| `record_observation`, `store_alert`, `record_suspension` | Spätere versionierte Betriebsbeobachtungen und Aegis-Sperrereignisse. |

Mnemosyne bewahrt Aegis-Aussagen und deren Nachfolger auf. Ein historischer Import, ein Research-Status oder ein synthetischer Test kann keine aktive Freigabe erzeugen. Das MVP testet den Vertrag mit einem autorisierten Stub. Der produktive Vertragstest braucht den Aegis-Dienst und dessen Identitätskonfiguration.

# Module Integration Contracts

Jeder Adapter nutzt die gemeinsame API mit eigener Identität, Projektberechtigung, Herkunftsraum, externen IDs und exakten Versionen. Er darf Objekte seines Typs anlegen und freigegebene Projektionen lesen. Fachliche Ergebnisbegriffe bleiben modulübergreifend gleich.

| Modul | Schreibt | Liest |
|---|---|---|
| Aegis | Prüfungen, Fehlerklassifikation und Entscheidungen | Registrierungen, Historie, Varianten- und Datenmanifeste |
| Oracle | Quell-, Dokument-, Ereignis- und Hypothesenreferenzen | Freigegebene Forschung und Ergebnisbelege seiner Aufträge |
| Prometheus | Literaturreferenzen und Replikationen | Offene Forschungsfragen und registrierte Methoden |
| Chronos | Regimeerkenntnisse und Datenversionen | Historische Regimeexperimente |
| Nexus | Versionierte Marktbeziehungen und Evidenz | Cross-Asset-Effekte |
| Hydra | Strategievarianten und Begründungen | Duplikathinweise und negative Resultate |
| Psyche | Verhaltensexperimente | Behavioral-Finance-Evidenz |
| Hermes | Handelskostenmodelle und Ausführungsmessungen | Autorisierte Strategie- und Risikometadaten |
| Helios | Portfolioexperimente und Benchmarks | Freigegebene Strategiemetadaten |
| Cassandra | Krisenindikatoren und Stressbelege | Historische Stressuntersuchungen |
| Atlas | Quell-, Lizenz- und Datenstandsreferenzen | Dokumentierter Datenbedarf und Quellenbewertungen |
| Eden | Marktsimulationen als solche markiert | Wirtschaftliche Forschungsfragen |

Für Oracle v1 werden die sechs vorhandenen Datensatztypen validiert und autorisierte Originalbytes mit Exportprüfsumme festgehalten. Oracle-`request_sha256`, Design-/Manifest-Hash, Betriebsmodus, Seed und Argos-Lauf-ID bleiben explizite Verknüpfungen. Ein Oracle-Freeze wird nur bei belegbarer zeitlicher und fachlicher Bindung als Vorregistrierungsnachweis anerkannt. `not_supported` entspricht `rejected` nur bei vorab bindenden Kriterien. `blocked`, `error` und unsichere Historie bleiben getrennt. Oracle- und Fixture-Ergebnisse bleiben ihrer tatsächlichen Methode zugeordnet. [Oracle-Vertrag v1](../../Oracle/docs/oracle/integration.md)

# Event Schema

Der authentifizierte Produzent, `event_id`, `event_type`, `schema_version`, `occurred_at`, `correlation_id` und der typisierte `payload` bilden den Envelope. Die Registry ergänzt `received_at` und eine lokale Sequenz. UTC-Zeiten verwenden RFC-3339-Format. Die Deduplizierung bindet `(producer_id,event_id)` an den kanonischen Payload und Envelope. Gleiche fachliche Lauf-ID nutzt bei Wiederzustellung dieselbe Start-ID. Ungültige Referenzen werden abgewiesen. Outbox-Zustellung ist mindestens einmal möglich, der Empfänger verarbeitet idempotent.

```json
{
  "schema_version": 1,
  "event_type": "experiment.completed",
  "event_id": "25ef219d-9f2d-4c77-8a5e-becde656070f",
  "occurred_at": "2026-12-01T10:15:00Z",
  "producer_id": "argos.research",
  "correlation_id": "d1f6b4ff-ada2-4f75-b89c-57505c961bcf",
  "payload": {
    "experiment_id": "MN-E-0001",
    "run_id": "MN-R-0001",
    "status": "completed",
    "manifest_id": "MN-A-0001"
  }
}
```

MVP-Ereignisse sind `hypothesis.created`, `hypothesis.registered`, `dataset.versioned`, `experiment.started`, `experiment.completed`, `experiment.failed`, `experiment.aborted`, `artifact.verified` und `validation.completed`. Phase 4 ergänzt `finding.proposed`, `finding.reviewed` und `contradiction.detected`. `strategy.suspended` gehört zur Aegis-Entscheidungsschnittstelle. Für C/D bleibt die Outbox privat. Benachrichtigungen in A werden aus einer freigegebenen Projektion abgeleitet.
