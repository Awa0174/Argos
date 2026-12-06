# Data Model

**Vorschlag.** Mnemosyne ist die kanonische Datenbasis. Aegis verwaltet lokale Ausführungscaches und eine wiederholbar übertragbare Warteschlange bis zur Speicherung. Bestätigende Ergebnisse und Autorisierungen werden erst aus dauerhaft quittierter Evidenz erzeugt. Laufmetadaten enthalten UTC- und Sitzungstimestamps. Finanzgrößen tragen Einheit, Frequenz und Kostenkonvention, fehlende Ergebnisse typisierte Gründe.

| Entität | Identität und Bindung |
|---|---|
| `hypotheses`, `strategy_versions`, `research_trials` | Kanonische IDs, versioniert. Eltern und Familie, Code/Parameter, zeitliche Vorregistrierung, Variantenschlüssel, Zweck, Daten- und Kennzahlbezug, Erfolg/Abbruch und Informationszugang. |
| `data_versions` | Manifest-ID und SHA-256, erlaubte Partition, Artefakte, Zeitstände, Herkunft, Kalender, Währung, Preis-/Adjustierungsmethode und Transformationen. |
| `validation_protocols`, `test_definitions` | Protokoll-ID plus Version und Hash. Test-ID plus Methodenversion, Pflichtstatus, Hypothese, Eingabe- und Testparameter. |
| `validation_requests`, `validation_runs` | Idempotenz-ID und Eingabehash. Run-ID, Protokoll, Hypothese, Strategie, Daten, Modus, Seed, Zeit, Umgebung und Vorgängerlauf. Reproduktionen referenzieren das Original. |
| `test_results`, `statistical_estimates` | Run-ID plus Test-ID, Status und Begründung, Effekt, Unsicherheit, korrigierte Evidenz, Stichprobengröße, Annahmen und Artefaktreferenz. |
| `stress_scenarios`, `stress_results` | Versionierte Kosten- und Schockvorgabe, Run/Kennzahlen, Wiederholungen und Ergebnisnachweis. |
| `holdout_access_log`, `contamination_links` | Zugriffskontingent und Ereignisse, Artefaktklasse, Rolle, Fenster, Status, Vorgänger und betroffene Forschungslinien. |
| `validation_decisions`, `strategy_approvals` | Ableitung aus referenzierten Run-/Gate-Belegen. Freigabe- und Sperrzustände, Ablauf, Scope, Kontotyp, Risikolimits und Ausführungsversion. |
| `monitoring_observations`, `risk_alerts`, `suspension_events` | Beobachtung auf Strategieversion, UTC- und Sitzungsschlüssel, Benchmark, Laufzeit-/Ausführungsnachweis, Warnung oder Sperre mit Ursache. |
| `red_team_results` | Version des Datengenerators, Szenario, Seeds, Kalibrierungssplit, Erwartung, gemessene Fehlerraten oder Abweichungen sowie Intervall. |

Immutable Objekte verwenden Eindeutigkeit über `(ID, Version)`. Gleiche ID und gleiche kanonische Bytes ergeben bei Wiederholung dieselbe Quittung. Konfligierende Bytes unter derselben Identität werden abgewiesen. Gemessene Werte ändern sich nur durch einen neuen Lauf mit eigener Provenienz. Veröffentlichte Berichte speichern einen stabilen Kern und Metadaten wie Erzeugungszeit getrennt.

# Mnemosyne Integration Contract

## Vorgeschlagenes lokales Vertragsprofil v1

Jede Anfrage enthält `contract_version`, `record_type`, `id`, `created_at` in UTC, aufgelöste Referenzen und einen Payload gemäß Typ. IDs referenzieren erlaubte Manifeste. Hashes sind vollständige SHA-256-Werte über kanonisierte UTF-8-Bytes mit festem Zahlen-, Schlüssel- und Datumsformat. Schemas unterscheiden Pflicht-, optionale und unbekannte Felder. Eine Änderung der Bedeutung benötigt eine neue Vertragsversion.

| Schnittstelle | Datenfluss | Rückgabe und Fehlermodell |
|---|---|---|
| `get_hypothesis(ref)`, `get_strategy_version(ref)`, `get_data_manifest(ref)` | Mnemosyne an Aegis | Versioniertes Objekt oder `not_found`, `forbidden`, `version_conflict`, `unavailable`. |
| `list_trials(family, until)` | Mnemosyne an Aegis | Vollständigkeitskennzeichen, stabiler Stichtag, Varianten samt fehlgeschlagenen/abgebrochenen Versuchen, vergleichbare Kennzahlen und Herkunft. |
| `put_protocol`, `submit_validation` | Registrierung und Auftrag | Kanonische ID und Hash, persistierte Quittung oder Grund für Ablehnung. Modi `fixture`, `development`, `final_holdout`, `prospective`. Zweck `exploratory` oder `confirmatory` ist getrennt. |
| `store_run`, `store_evidence`, `store_decision` | Aegis an Mnemosyne | Persistierte Quittung einschließlich verifizierter Referenzen. Abgebrochene und ungültige Fälle werden mit Gründen gespeichert. |
| `reserve_holdout`, `record_access` | Berechtigter Dienst bzw. Worker | Transaktionaler Zustand samt Kontingent, Audit-Beleg und Ergebnisfreigaberegel. |
| `record_observation`, `store_alert`, `record_suspension` | Prospektive und Betrieb | Versionierte Beobachtung bzw. Sperre mit Strategie- und Laufbezug. |
| `get_approval(strategy_ref, protocol_ref, scope, at)` | Freigabeprüfung in Argos | `approved`, `denied`, `expired`, `suspended` oder `unavailable` mit überprüfbarem, minimiertem Nachweis. |
| `get_run`, `get_tests`, `get_report`, `get_stress`, `get_red_team_results` | Lokale CLI oder berechtigter Moduladapter | Versioniertes Ergebnis mit Zugriffsklasse. Hash- und Rollenprüfung vor Artefaktöffnung. |

Eine spätere HTTP-Fassade kann die Moduloperationen auf `POST /validation/requests`, `GET /validation/{id}`, `GET /validation/{id}/tests`, `GET /validation/{id}/report`, `POST /protocols`, `GET /protocols/{id}`, `POST /stress-tests`, `GET /strategies/{id}/approval`, `POST /strategies/{id}/suspend`, `GET /monitoring/alerts` und `GET /red-team/results` abbilden. Für den lokalen MVP genügen die typisierten Funktionen und die CLI.

## Migration und Betrieb

1. Lesender Import aus `HYPOTHESEN.md`, Studien- und Regel-Laufzetteln, `Versuchsbuch`/`VersuchsStand`, protokollierten Holdout-Zuständen und bestehenden Freigabedatensätzen. Alte IDs, Exportprüfsummen, Quelle, Zeitgenauigkeit und Lücken werden gespeichert. Fehlende Versionsbindung oder Kontamination bleibt als solche sichtbar. Eine alte Freigabe wird als historischer Beleg importiert.
2. Oracle-v1-Ergebnisse und Prüfaufträge über die vorhandenen `request_sha256`-/Lauf-Referenzen anknüpfen. Der zu implementierende Argos-Adapter macht seine tatsächliche Berechnungsmethode explizit. Oracle- bzw. Fixture-Resultate beanspruchen keinen Tages-MVP-Gate-Nachweis ohne validierte Zuordnung. [Oracle-Vertrag](../../../Oracle/docs/oracle/integration.md)
3. Bei Unterbrechung wird ausschließlich die unveränderte gespeicherte Nachricht erneut übertragen. Wiederholung nach Crash respektiert Auftragszustand, Testkontingent und Evidenzsichtbarkeit. Ein dauerhafter Versionskonflikt blockiert die betroffene Freigabe und bleibt mit Grund im Journal. Produktivtest verifiziert Quittung, Restore und Berechtigungen.

**Offen.** Das Mnemosyne-Backend und seine produktiven Zugangsdaten sind nicht im verfügbaren Bestand. Für lokale Vertrags- und Integrationsprüfungen ist ein isoliertes Test-Backend vorgesehen. Der echte Anschluss erfordert den kanonischen Dienst, Identitätsschema und Rechtefreigabe. [Audit](audit.md) · [Umsetzung](umsetzung.md)
