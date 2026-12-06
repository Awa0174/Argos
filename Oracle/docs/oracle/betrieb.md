# Oracle betreiben und prüfen

Der eigenständige Funktionsumfang umfasst die getrennte Offline-Demo, den laufenden Fed- und FRED/ALFRED-Abruf, eine lokale Ereignisstudie, versionierte Wirtschaftsbeziehungen, vier Analyseperspektiven, ein Dashboard, Berichte und Shadow-Beobachtungen. Die frühere Argos-Bestandsaufnahme und der Übergabevertrag bleiben die Grundlage für eine spätere Integration. In Oracle erzeugte Läufe tragen die Kennung `oracle-…` und das Prüfprotokoll nennt die eingesetzte lokale Engine.

## Konfiguration und Betrieb

| Variable | Standard oder Zweck |
|---|---|
| `ORACLE_MYSQL_HOST`, `ORACLE_MYSQL_PORT` | `127.0.0.1`, `3306` |
| `ORACLE_MYSQL_USER`, `ORACLE_MYSQL_PASSWORD` | Benutzername `oracle`, Passwort aus der Umgebung |
| `ORACLE_MYSQL_DATABASE`, `ORACLE_DEMO_MYSQL_DATABASE` | `oracle_research`, separate `oracle_demo` |
| `ORACLE_MYSQL_SSL_CA` | Optionaler CA-Pfad für Zertifikat- und Hostprüfung |
| `ORACLE_DATA_DIR` | Standard `Oracle/var`, getrennte Unterordner für Forschung und Demo |
| `FRED_API_KEY` | Schlüssel für geplante FRED-/ALFRED-Aufrufe |

Die Migration legt zuerst Version 1 und danach die Laufzeittabellen aus Version 2 an. Eine vorhandene v1-Oracle-Datenbank wird erweitert. Für Sicherungen gehören ein MySQL-Dump einschließlich Triggern und der zugehörige Oracle-Dateiordner zusammen. Rohbelege und Forschungsartefakte liegen dort anhand ihrer SHA-256-Prüfsummen abgelegt. Das Dashboard ist lokal unter Loopback erreichbar. Der Zugriff auf entfernte Datenbanken kann über eine CA abgesichert werden.

```powershell
python -m Oracle collect --fred UNRATE --fred CPIAUCSL --from 2024-01-01 --interval 30
python -m Oracle serve
python -m Oracle report daily
python -m Oracle report weekly
python -m Oracle shadow
python -m Oracle costs
```

Den Intervallprozess und das Dashboard in zwei Terminals starten. Der Intervallprozess protokolliert neue Shadow-Ereignisse und legt Berichte ab 23:00 sowie freitags ab 18:00 in `Europe/Berlin` an. Der erste Bericht je Zeitraum bleibt gespeichert. Befehle unter `costs reserve`, `costs settle` und `costs release` führen das Kostenbuch in Eurocent. Die atomare Obergrenze für gebundene Reservierungen und Abrechnungen beträgt 5.000 Cent pro Monat. Die eingebauten Quellen und die lokale Analyse lösen keine kostenpflichtigen Buchungen aus.

### Zeitliche Herkunft

Fed-Stellungnahmen werden beim Abruf erfasst. Eine ältere Meldung, die Oracle erst heute archiviert, erscheint im Replay ab ihrer tatsächlichen Erfassung und Verarbeitung. Veröffentlichungszeit und lokaler Abrufzeitpunkt bleiben separat. Für ALFRED-Tagesangaben nutzt Oracle konservativ den Beginn des zweiten Folgetags in UTC und hält den originalen Vintage-Tag separat. Werte werden nur anhand des fachlichen Stichtags und des gespeicherten Archivstands ausgewählt.

```powershell
python -m Oracle vintage UNRATE 2025-01-01 --as-of 2025-03-01T00:00:00Z
```

## Forschung

1. Mit `artifact ID DATEI.json` das Instrumentenuniversum, das Kostenmodell, die Kapitalregel und den Methodenplan ablegen. Die Kommandozeile gibt jeweils die Referenz mit `artifact_id` und `sha256` zurück. Das Universum enthält `targets` und `benchmark`. Das Kostenmodell enthält `cost_bps` für die Gesamtkosten einer Position. Die unterstützte Kapitalregel trägt `allocation: one_position_no_leverage`.
2. Mit `register HYPOTHESE.json` einen Entwurf nach [JSON-Vertrag v1](../../contracts/v1/oracle.schema.json) registrieren. Die App setzt die Registrierungszeit. Mit `freeze HYPOTHESEN-ID --reviewer NAME` den Stand und die referenzierten Artefakte vor der Prüfung festschreiben.
3. Mit `validate HYPOTHESEN-ID STUDIE.json --mode development --seed 18` den lokalen Prüflauf ausführen. Erwartet werden aufsteigend sortierte `sessions`, `closes` je Instrument und Sitzung, `target`, `events` mit `event_id`, `event_version` und `entry_session`, `calendar`, `session_close_at`, `as_of` und `provenance` mit `prices` und `calendar`. Die Ereignisse werden an die gespeicherten Oracle-Belege gebunden. Die Herkunft der importierten Kurse und Kalendersitzungen gibt der Ersteller des Datenstands an.
4. Der Methodenplan enthält den festen `out_of_sample_start` und kann `expected_event_sd_bps`, `family_size`, `family_p_values` und den dokumentierten Versuchsstand für Deflated Sharpe enthalten. Der Validator verlangt ausreichend unabhängige Fenster, berücksichtigt Kosten und Benchmarks und meldet fehlende Prüfgrundlagen. Der Holdout ist durch die registrierte Grenze ausgeschlossen. Oracle verwendet konservativ den Schlusskurs der ersten Sitzung nach dem UTC-Tag des vollständigen Kenntnisstands.
5. Für `--mode prospective` zusätzlich `window` mit `start` und `end_exclusive` angeben. Der Lauf verwendet Ereignisfassungen, die nach der Hypothesensperre über den Shadow-Prozess protokolliert wurden. Der Prozess sammelt Beobachtungen. Ein auswertbarer Datenstand folgt nach Ablauf der registrierten Fenster.

Die Demo zeigt die Struktur in [`fixtures.py`](../../fixtures.py). `compare DATEI.json --variants B C D --seed 18` vergleicht bereits erzeugte Prognosen gegen A paarweise nach Vorhersagefehler. Jede Zeile enthält `outcome`, `outcome_available_at` und `forecasts`. Je Modell werden `prediction`, `predicted_at`, `training_outcomes_available_through` und `features_available_through` erwartet.

## Graph und Analyse

`analyze EREIGNIS-ID` liefert Analyst, Skeptic, Historian und Researcher mit Belegkennungen. `--model MODELL` nutzt optional einen eingerichteten Ollama-Dienst auf dem lokalen Standardport. Die Ausgabe muss echte Zitate aus den übergebenen Auszügen enthalten, sonst wird die regelbasierte Analyse verwendet. [Ollama Chat API](https://docs.ollama.com/api/chat)

`import-graph DATEI.json` speichert Listen `entities` und `relationships`. Entitäten brauchen `entity_id`, `kind` und `label`. Beziehungen erhalten `relationship_id`, `relationship_version`, `subject_id`, `object_id`, `relation_type`, `document_id` und `status` sowie optional `valid_from`, `valid_to` und `available_at`. Beleg-IDs stehen in der Ereignisanalyse. `paths ENTITÄT --as-of UTC-ZEIT` folgt gerichteten bestätigten Beziehungen. Mit `--include-inferred` erscheinen auch vermutete Zusammenhänge.

## Tests

```powershell
python -m unittest discover -s Oracle/tests -v
$env:ORACLE_TEST_MYSQL = '1'
python -m unittest discover -s Oracle/tests -v
```

Der erste Befehl nutzt Offline-Fixtures. Mit gesetztem `ORACLE_TEST_MYSQL` kommen die Integrationsprüfungen hinzu. Sie legen eine eigene temporäre Datenbank mit dem Präfix `oracle_it_` an und entfernen diese nach Abschluss. Das Testkonto braucht die dafür nötigen DDL-Rechte.

Die erste Forschungsversion konzentriert sich auf US-Geldpolitik und Makro-Vintages. Für einen belegten Informationsmehrwert sind ausreichend echte, vorab definierte Markt- und Ereignisdaten sowie eine prospektive Beobachtungsphase nötig.
