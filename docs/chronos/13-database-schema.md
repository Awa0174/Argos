# Datenbankschema

**Entwurf für den Architekturreview.** Mnemosyne verwaltet Registrierungen, Datenversionen, Laufhistorie, Ergebnisartefakte und Prüfbelege. Chronos definiert die fachlichen Zeilentypen. Der MVP benötigt keine zweite kanonische Datenbank. Die folgende Tabelle beschreibt das logische Schema. Das vorhandene SQLite-Schema von Mnemosyne verwendet generische Objekte, Versionen, Links, Befehlsquittungen und Audit-Ereignisse. [Mnemosyne-Schema](../../Mnemosyne/schema.v1.sql) · [Integrationsvertrag](14-mnemosyne-contract.md)

| Logische Entität | Schlüssel, Pflichtbindung und Inhalt | Ablagevorschlag |
|---|---|---|
| `market_feature_definitions` | `(feature_id, version)`, Transformation, Eingaben, Einheit, Frequenz, Fenster, Datenregel, Warm-up, Fehlwertregel, Codehash | MVP · typisiertes Manifest |
| `market_feature_snapshots` | `(snapshot_ref, instrument_id, session_id, feature_ref)`, Daten- und Kalenderreferenz, `observation_at`, `available_at`, `information_cutoff`, Wert oder Fehlgrund, Lineage der verwendeten Zeilen oder reproduzierbare Auswahlregel | MVP · sortiertes Zeilenartefakt |
| `regime_taxonomies` | `(taxonomy_id, version)`, Definition unabhängiger Dimensionen, Modellzustände, Interpretationszuordnung, Unsicherheits- und Fehlwertcodes | MVP · typisiertes Manifest |
| `regime_models`, `regime_model_versions` | Modell-ID als Linie. Je Version Taxonomie, Spezifikation, Feature-Referenzen, Trainingslauf, Parametermanifest, Trainingsdaten, Seed, Umgebung, Artefakthash und Einschränkungen. Gültigkeits- und Prüfstatus über eigene versionierte Belege. | MVP · typisiertes Modellmanifest als Artefakt |
| `regime_training_runs` | Kanonische Run-Referenz, Registrierungs- und Modellreferenz, Fold, Trainingsfenster, `training_end` als Zeitpunkt der letzten Trainingsbeobachtung, separater Fitting-Cutoff, Parameter und Laufstatus | MVP · Mnemosyne-Lauf plus Trainingsmanifest |
| `regime_inferences` | `(run_ref, instrument_id, session_id, horizon_id, mode)`, Modellversion, Featuresnapshot, Zeitfelder, Zustandsvektor, Auswahl, Unsicherheits- und Qualitätsgründe | MVP · sortiertes Zeilenartefakt und Modulreferenz |
| `strategy_regime_results` | `(run_ref, strategy_ref, arm_id, regime_predicate_ref, metric_id)`, Schätzfenster, Exposition, Einheit, Benchmark, Kosten, Intervall und Fallzahl. Überschneidende Zustandsgruppen sind explizit markiert. | MVP · Ergebnisartefakt |
| `regime_validation_results` | Run-, Modell- und Prüfprofilreferenz, Ebene, Test-ID, Status, Kennzahlen, Prüfer und Beleg | MVP · vorhandener Aegis-Evidenzeingang |
| `synthetic_market_runs` | Run-Referenz, Generatorversion, Konfigurations- und Seedmanifest, Szenario, erwartete Labels/Übergänge, Beobachtungen und Prüfresultat | MVP · Fixture-Lauf mit Artefakten |
| `regime_reports` | `(report_id, version)`, registrierte Studie, exakte Lauf- und Validierungsreferenzen, Ergebnis, Grenzen, Reproduktionsmanifest, Vorgänger | MVP · Berichtsartefakt mit Finding, soweit zulässig |
| `regime_transitions`, `regime_durations` | `(estimate_ref, taxonomy_ref, state_id[, next_state_id])`, Schätzfenster, Zählungen, bedingte Wahrscheinlichkeit oder Dauer, Zensierung, Unsicherheit und Mindeststichprobe | Ausbau · Schätzartefakte |
| `change_point_events` | `(run_ref, detector_ref, instrument_id, event_id)`, mutmaßlicher Bruchzeitpunkt, Alarmzeitpunkt, beobachtete Verzögerung, Evidenz, Fehlalarmkontext | Ausbau · Ereignisartefakt |
| `regime_forecasts` | `(run_ref, instrument_id, issued_at, horizon_id, target_session_id)`, Ausgangsinferenz, Zieldefinition und Wahrscheinlichkeiten, Modell und Baseline | Ausbau · Prognoseartefakt |
| `regime_drift_events`, `model_calibration_results` | `(run_ref, model_ref, monitor_ref, window_id)`, Zeitbezug, Datenstände, Referenz, Schwellen, Stichprobengröße, beobachtete Abweichung und Folgemaßnahme | Ausbau · Beobachtungs- und Validierungsbelege |

## Zeilenvertrag für Regimeinferenzen

Jede Zeile enthält `schema_version`, fachliche ID, Instrument und Session, Horizont, Modell-, Taxonomie-, Feature- und Laufreferenz, Datenmodus sowie `observation_at`, `information_cutoff`, `inferred_at`, `tradable_from`, `training_end` und `fit_cutoff`. `recorded_at` bezeichnet den tatsächlichen Registrierungszeitpunkt. Für historischen Replay ist `inferred_at` eine rekonstruierte Zeit mit entsprechendem Modus. Ein Abschlusslauf erfasst zusätzlich den tatsächlichen Ausführungszeitpunkt.

- Für die Entscheidungsprojektion gilt `observation_at <= information_cutoff <= inferred_at < tradable_from`, wenn ein Ausführungszeitpunkt existiert. Jede verwendete Inputversion muss bis `information_cutoff` verfügbar sein. `training_end` liegt vor dem Entscheidungsstichtag und vor der ersten Validierungsbeobachtung des Folds. Trainingsmerkmale und -labels müssen zum registrierten Fitting-Cutoff verfügbar gewesen sein. Der Modellstand muss zum Inferenzzeitpunkt im gewählten Modus wirksam sein. `tradable_from` darf bei fehlender Eignung leer sein.
- Der Zustandsvektor speichert dimensionsweise deterministische Labels oder Wahrscheinlichkeitsvektoren mit Bezugsmenge und Methodenart. Ein bereitgestellter Wahrscheinlichkeitsvektor enthält endliche Werte in `[0,1]` und summiert sich innerhalb der registrierten Toleranz zu eins. Bei einer deterministischen Regel dürfen Wahrscheinlichkeiten fehlen. `UNKNOWN` und `UNCERTAIN` tragen Gründe.
- `smoothed` gehört in einen retrospektiven Analysebestand und wird durch die Entscheidungsprojektion ausgeschlossen. Forschungsklassifikation und Prüfstatus referenzieren eigenständige Belege. Eine spätere Prüfung überschreibt keine Modell- oder Ergebnisbytes.

Dieser fiktive Zeilenausschnitt zeigt eine deterministische Inferenz für eine bekannte Volatilitätsachse. In vollständigen Zeilen stehen die Referenzen für exakte Objektversionen gemäß Persistenzvertrag. Der Beispieltermin für die Ausführung stammt aus einem synthetischen Kalender.

```json
{
  "schema_version": 1,
  "id": "CHR-FIXTURE-OBS-0001",
  "instrument_id": "FIXTURE_ETF",
  "session_id": "2026-11-18",
  "horizon_id": "daily",
  "data_mode": "fixture",
  "mode": "rule_based",
  "training_end": "2026-11-17T21:00:00Z",
  "fit_cutoff": "2026-11-17T21:05:00Z",
  "observation_at": "2026-11-18T21:00:00Z",
  "information_cutoff": "2026-11-18T21:05:00Z",
  "inferred_at": "2026-11-18T21:06:00Z",
  "tradable_from": "2026-11-19T14:30:00Z",
  "recorded_at": "2026-12-01T10:00:00Z",
  "state": {
    "volatility": {
      "label": "HIGH_VOLATILITY",
      "uncertainty": "KNOWN",
      "reason": "ABOVE_TRAINING_Q75"
    }
  },
  "validation_status": "research_only"
}
```

## Persistenz, Wiederaufbau und Abnahme

Ein Datensatz wird vor Nutzung mit Quelle, exaktem Stand, Partition, Lizenz, Kalender, Transformation und Artefakt registriert. Referenzen im Format `{id, version, sha256}` müssen auflösbar und für den Vorgang autorisiert sein. Zeilenartefakte verwenden Schema-Version, stabile Sortierung, kanonische Kodierung, vollständigen SHA-256 und deklarierte Einheiten. Eine Korrektur erzeugt eine neue Version mit Vorgängerbezug. Rohdaten liegen beim zuständigen Bestand. Geschützte Zeilen, Schlüssel, Pfade und Inhalte fehlen in den normalen Chronos-Projektionen.

Eine abgeleitete lokale Projektion darf veröffentlichte Artefakte nach `(instrument_id, model_id, model_version, horizon_id, session_id)` indizieren. Für den MVP kommen kleine Zeilenartefakte mit Manifest und begrenzte Abfragen infrage. Die Entscheidung über Parquet, DuckDB oder einen persistenten Index folgt erst nach gemessener Latenz und Größe.

Die Abnahme prüft in einem temporären Register Referenzauflösung, Hashstabilität, Idempotenz, Konflikt bei gleicher Identität und veränderten Bytes, Korrekturversionen, Trennung von Fixture und Forschungsdaten und deterministischen Wiederaufbau. Partitionstrennung wird am Dienst und beim Export geprüft.
