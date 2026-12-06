# Datenbankschema

**Bestätigt.** Mnemosyne verwendet SQLite mit `objects`, unveränderlichen `versions`, `links`, idempotenten `commands`, Audit-`events`, externen `aliases`, Ausführungs- und Abschlussindizes sowie einem getrennten Artefaktspeicher. `Store.put` validiert die Vorgängerversion. `Store.command` speichert Objekt, Ereignis und Quittung innerhalb derselben Datenbanktransaktion. `aliases` bindet eine unveränderliche externe Eingangsidentität an eine gespeicherte Version. [Bestandsschema](../../Mnemosyne/schema.v1.sql) · [Speicherlogik](../../Mnemosyne/storage.py)

## Vorgeschlagene fachliche Zuordnung

| Fachliche Entitäten des Auftrags | Autoritative Ablage und Bindung |
|---|---|
| `publication_sources`, `license_records` | Quellenregister und geprüfter Lizenzbeleg als versionierte Quellenobjekte oder zugehörige Fachbelege in Mnemosyne. Prüfreferenz mit Geltungsbereich, Bedingungen, Erfassungszeit und Prüfer. |
| `publications`, `publication_versions` | Natives `publication`-Objekt und seine Versionen. Fachliche Ausgaben samt externen Identifikatoren bleiben im geprüften Publikationsprofil adressierbar. |
| `publication_files` | Mnemosyne-Artefakt plus Metadatensatz mit vollständigem SHA-256, Abruf-, Lizenz- und Publikationsfassungsbezug. |
| `literature_queries`, `screening_decisions` | Reproduzierbare Suchmanifeste und Auswahlentscheidungen als versionierte Fachbelege. Schlüssel aus Suchprofilrevision, Anbieter, Zeitfenster und Auftrags-ID. Rang und Entscheidung enthalten Bewertungsversion und Gründe. |
| `document_sections`, `extracted_formulas` | Zugelassene Extraktionsartefakte mit Parserrevision, exakter Datei und Fundstellen. Prüffassung und unsichere Lesarten bleiben adressierbar. |
| `publication_claims`, `claim_source_locations` | Geplanter typisierter `publication_claim` mit eigener Versionslinie und Quellenankern auf konkrete Publikations- und ggf. Dateiversionen. Quellenanker sind im MVP Bestandteil der Claim-Version. |
| `methodology_reviews`, `publication_relationships`, `research_contradictions` | Versionierte Review-, Beziehungs- und Widerspruchsbelege. Kanten halten genaue Fassungen und Begründung. Native Mnemosyne-Kanten nur bei passender Semantik verwenden. |
| `data_requirements`, `replication_specs`, `replication_deviations` | Anforderungen und Abweichungen sind Bestandteile der versionierten `replication`-Spezifikation. Der ausführbare, eingefrorene Stand ist zusätzlich über native Hypothese, Protokoll und Registrierung gebunden. |
| `replication_runs` | Native Experiment- und Run-Referenz mit Daten-, Methoden-, Code- und Umgebungsbindung. Ausführungsevidenz kommt aus Argos. |
| `replication_comparisons`, `scientific_reports` | Versionierter Vergleich und redigierter Bericht als Fachbelege bzw. Artefakte. Originalfundstelle, Protokoll, Run, Aegis-Evidenz, Autor und Veröffentlichungsversion bleiben auflösbar. |
| `agent_runs` | Minimierter Verarbeitungsbeleg mit Rolle, Provider, Modell, Vorlagen-/Eingabehash, Kosten und Quellenreferenzen, soweit KI für den Schritt aktiviert ist. |

Ein Fachbeleg kann in v1 ein gemeinsam versioniertes Artefakt mit streng validiertem Inhalt sein. Häufig abgefragte Entitäten brauchen einen typisierten Projekt- und Versionsbezug. Objekte und Kanten tragen die Zugriffszone ihres Inhalts. Das MVP bindet seine Forschungsansichten an freigegebene Projektionen aus Mnemosyne.

### Kanonische Eindeutigkeit

Die vorhandene Alias-Tabelle bindet Identität **und** Hash an eine konkrete Version und passt damit für unveränderte Quellbelege. Für DOI und andere versionsübergreifende Publikationsschlüssel ist ein zusätzlicher atomarer Resolver im Mnemosyne-Dienst vorgesehen. Ein vorgeschlagenes logisches Indexprofil enthält `project`, `namespace`, `normalized_identifier`, `publication_id`, `edition_id`, `introduced_version` und den Zuordnungsbeleg. Der aktive Schlüssel ist je Projekt und Namespace eindeutig. Gesperrte bzw. supersedierte Zuordnungen bleiben über versionierte Zuordnungsereignisse nachvollziehbar. Dieselbe Transaktion prüft alle vorhandenen Schlüssel, bindet die Werkfassung, schreibt die Aliase und quittiert den Befehl. Zwei gleichzeitige Einreichungen desselben DOI müssen auf dieselbe Werkidentität konvergieren. Ein Konflikt mit verschiedenen Werken bleibt offen, bis eine dokumentierte Entscheidung vorliegt.

### Optionale Prometheus-Koordinationshaltung

| Zweck | Minimaler technischer Schlüssel und Inhalt |
|---|---|
| Abrufcache | `(provider, request_fingerprint)` mit Suchparameterversion, Abrufzeit, Ablauf, ETag/Änderungsdatum sofern verfügbar, Status und Ablaufklasse für zulässige Antworten. |
| Auftrags-/Übertragungsjournal | `(project, actor, operation, request_id)` mit Payload-Hash, Zustand, Versuchszahl, Zeitpunkt, letzter Fehlerklasse und kanonischer Quittungsreferenz. Die kleinste wiederholbare Übertragung enthält dieselben autorisierten Bytes oder einen fixierten Artefaktbezug. |
| Budgetreservierung | Reservierungs-ID, UTC-Ereigniszeit, Abrechnungsmonat gemäß Kostenplan, Anbieter, Limitklasse, reservierter und verbuchter Betrag bzw. Anfragevolumen, Zustand `reserved`, `settled` oder `released`. Atomare Prüfung von Monats- und Anfragelimit. |

Falls diese Funktionen bereits durch einen wiederverwendbaren Betriebsbaustein abgedeckt werden, genügt dessen Zustand. Eine lokale SQLite-Datenbank ist auf Cache, Auftragskoordination und Ausgabenbegrenzung beschränkt. Anwendungsdaten entstehen aus kanonischen Belegen und Quittungen. Vor einem Fehler bestätigte lokale Anfragen werden mit derselben ID und Prüfsumme reconciliert. Bei Wiederaufbau sind offene Budgetreservierungen zunächst zu rekonstruieren oder durch einen Betreiber aufzulösen. Abgelaufene Rohcache-Einträge unterliegen der Lizenz- und Aufbewahrungsregel. Ein Migrationslauf erfolgt zuerst auf einer isolierten Fixture-Datenbank mit Prüffällen für konkurrierende Upserts, Rückzüge, Versionskonflikte und Wiederanlauf.

**Offen.** Native Schemaerweiterung, Zugriffssichten und Retention-Grenzen vor Phase 1 abnehmen. Physische DDL, Migration und Backfill gehören zur Implementierung nach Phase 0. [Publikationsdatenmodell](publication-data-model.md) · [Mnemosyne-Vertrag](mnemosyne-integration-contract.md)
