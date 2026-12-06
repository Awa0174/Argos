# API-Spezifikation

**Entwurf v1.** Für den MVP sind typisierte Python-Kommandos bzw. Abfragen, eine lokale CLI und eine lesende Dashboard-Projektion vorgesehen. Das bestehende Argos-Frontend serviert vorbereitete JSON-Daten über Loopback. Mnemosyne hat einen lokalen authentifizierten HTTP-Dispatcher. Die folgenden HTTP-Routen beschreiben die angestrebte Fassade. Ihre Umsetzung kann nach der ersten CLI- und Dashboard-Abnahme entschieden werden. [Argos-Oberfläche](../../oberflaeche_starten.py) · [Mnemosyne-HTTP](../../Mnemosyne/server.py)

| Route | Operation und Vertrag | Verfügbarkeit im Zielplan |
|---|---|---|
| `GET /v1/regimes/current` | `instrument_id`, Modellversion, Horizont, `as_of`. Liefert den letzten zeitgerecht verfügbaren Zustand mit Aktualität und Unsicherheitsgrund. | MVP über Python/CLI und lesende Projektion |
| `GET /v1/regimes/history` | Wie `current` plus Fenster, Datenmodus, limitierte Ergebnisse und stabiler Cursor. Liefert eine zeitlich geordnete, kohärente Snapshot-Sicht. | MVP über Python/CLI und lesende Projektion |
| `GET /v1/regimes/probabilities` | Exakte Regime- oder Modellreferenz und Stichtag. Liefert den Wahrscheinlichkeitsvektor oder `not_applicable` bei deterministischen Regeln. | Ausbau ab probabilistischem Modell |
| `GET /v1/regimes/transitions` | Referenz zur Taxonomie und Schätzung. Liefert Zählungen, Matrix, Fenster, Stichprobe und Unsicherheit. | Ausbau |
| `POST /v1/models/train` | Registrierungs-, Daten-, Code-/Umgebungs- und Modellspezifikation, Fenster, Seed, Zweck und `request_id`. Liefert nach Registrierung eine Auftragsquittung und später den Trainingslauf. | MVP über autorisiertes Python-Kommando/CLI |
| `GET /v1/models/{id}` | Explizite Version oder eine als aktuell deklarierte autorisierte Katalogansicht. Liefert Provenienz, Status, Methodik und Grenzen. | MVP über Python/CLI und lesende Projektion |
| `POST /v1/models/{id}/validate` | Bindet die genaue Modell- und terminale Laufreferenz an Prüfprofil und Registrierungsnachweis. Liefert eine Auftragsquittung. Rollen und Evidenzsichten liegen bei Aegis/Mnemosyne. | MVP über autorisierten Adapter |
| `POST /v1/research/conditional` | Referenziert registrierte Studie, Strategien, Vergleichsarme, Kosten, Daten, Runner-Profil und Seed. Liefert die Quittung für eine reine Forschungsausführung. | MVP über autorisiertes Python-Kommando/CLI |
| `GET /v1/strategies/{id}/regimes` | Exakte Strategie-, Run- und Predicate-Version liefern Gruppenmetriken mit Fallzahl, Exposition, Einheiten und Unsicherheit. | MVP über Python/CLI und lesende Projektion |
| `GET /v1/monitoring/drift` | Modell- und Monitorversion, Zeitfenster und ggf. Alarmstufe. Liefert Schätz- und Grenzwertbezug. | Ausbau |
| `GET /v1/forecasts` | Modell/Run, Erstellungsstichtag, Horizont, Zieldefinition und Baseline. Zielwerte und Bewertung kommen aus separatem Evaluationsbeleg. | Ausbau |
| `GET /v1/reports/{id}` | Berichtversion oder explizit markierte aktuelle Sicht, geprüfte Provenienz und autorisiertes Artefakt. | MVP über Python/CLI und lesende Projektion |

## Gemeinsame Schnittstelleneigenschaften

Das Abfrageprofil nutzt `schema_version`, Datenmodus, stabile IDs und Versionsreferenzen `{id, version, sha256}`. Beginn inklusive und Ende exklusive bilden ein UTC-Zeitfenster. `as_of` ist ein Fachstichtag und von Archivsnapshot und Projektionsstand getrennt. Das Ergebnis enthält exakte Eingabe- und Ausgabeversionen. Paginierung bindet Cursor an Projekt, Sicht, Filter, Modellversion und Snapshot. Ein historischer Replay weist rekonstruierte gegenüber tatsächlich beobachteten Inferenzzeiten aus. Die Entscheidungssicht begrenzt die Ausgabe auf registrierte, bis zum angefragten Stichtag nutzbare Inferenzmodi.

Schreibende Aufträge erfordern eine autorisierte Rolle, zugelassene Datenpartition, festgeschriebenen Zweck und `request_id`. Gleiches Kommando mit gleicher Nutzlast liefert dieselbe Quittung. Bei Schlüsselwiederverwendung mit anderer Nutzlast folgt `version_conflict`. Auftrag, Laufstatus und Forschungsurteil sind eigenständig. Die Schnittstelle sieht Schreibaktionen für Forschung und Validierung vor. Handelsausführung und Strategiefreigaben gehören zu ihren bestehenden Verantwortlichen.

| Fehler oder fachlicher Zustand | Verhalten |
|---|---|
| `invalid_input` · 400 | Pflichtfelder, Typ oder Zeitfenster unzulässig |
| `authentication_required` · 401 / `forbidden` · 403 | Fehlende Authentisierung oder fehlendes Recht für die Operation |
| `not_found` · 404 | Objekt fehlt oder ist im aktuellen Sichtumfang nicht vorhanden |
| `version_conflict`, `invalid_transition` · 409 | Versions-/Idempotenzkonflikt oder unzulässiger Zustandswechsel |
| `unavailable` · 503 | Dienst oder Abhängigkeit vorübergehend nicht verfügbar. Wiederholung mit gleicher Kennung. |
| `UNKNOWN`, `UNCERTAIN`, `not_applicable` | Fachlich gültige Antwort mit begründetem leeren Wert, Qualitätsstatus oder uneindeutiger Zuordnung |

## Dashboard-Projektion

Die MVP-Ansichten zeigen Forschungsüberblick, Regime-Timeline, Feature-/Regime-Inspector, Modellversionen, Aegis-Status, CHR-001-Vergleich und Bericht. Pro Ansicht erscheinen Modus, Projektionszeit, Datenstand und Gültigkeit. Ein Datensatz wird vor Ausgabe nach Datenmodus, Berechtigung und Artefaktklasse gefiltert. Fixture-Ergebnisse sind durchgängig markiert und eine fehlende Kalibrierung erhält ihren Grund. Für den Ausbau sind globale Übersicht, statistisches Labor, Übergänge, Strukturbruch- und Driftmonitor, Makro-/Cross-Asset-Ansicht, Adaptionsstudien, Forecast-Evaluation, Unsicherheitsansicht, synthetisches Labor, Archiv und Systemzustand vorgesehen. Geteilte Projektionswerte dürfen ausschließlich aus freigegebener Sicht stammen.

Vertragstests prüfen unangemeldete Aufrufe, Rollentrennung, Namespace, Versionierung, lesende Ansicht, Cursorbindung, Fehlercodes und fehlende Wahrscheinlichkeiten. Der PIT-Vertragstest mutiert Daten nach dem Fachstichtag und verifiziert, dass frühere Entscheidungsantworten für dieselbe Version gleich bleiben. [Datenschema](13-database-schema.md) · [PIT-Protokoll](07-point-in-time-data.md)
