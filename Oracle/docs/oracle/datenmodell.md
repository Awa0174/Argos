# Datenmodell und Point-in-Time-Regeln

Das [MySQL-Schema v1](schema.v1.sql) legt die Oracle-Tabellen mit InnoDB, Fremdschlüsseln, Prüfklauseln, Triggern und nativen JSON-Spalten an. `schema_migrations` hält die installierte Version fest. Die spätere Python-Anbindung verwendet parametrisierte Abfragen, strikten SQL-Modus und aktiviert Fremdschlüsselprüfungen. Sie übernimmt Vertragsvalidierung und die hier beschriebenen fachlichen Regeln über mehrere Datensätze hinweg.

| Gruppe | Speicherung |
|---|---|
| Quellen und Rohdaten | `sources` hält versionierte Konfiguration und Nutzungsrechte. `raw_payloads` adressiert die exakten Antwortbytes per SHA-256. `source_fetches` protokolliert jeden Versuch, auch Fehler und unveränderte Antworten. `raw_documents` zeigt per Extraktionspfad auf eine Meldungsfassung innerhalb der Antwort. Herausgeber, Quellversion und spätere Textkorrekturen bleiben sichtbar. |
| Wirtschaftsdaten | `economic_observations` bezeichnet Quelle, Reihe, Referenzperiode und Maßeinheit. `data_vintages` versieht jeden Wert oder explizit fehlenden Wert mit originalem Vintage-Intervall, Zeitbeleg und Rohdatenreferenz. |
| Ereignisse und Belege | `events` hält aufeinanderfolgende Fassungen mit UTC-Zeiten, Taxonomie, Aussagen und Status. `event_evidence` verbindet eine konkrete Fassung mit unterstützenden, widersprechenden oder kontextuellen Belegen und ihrer Herkunftskette. |
| Wirtschaftsbeziehungen | `entities` identifiziert Entitäten unabhängig vom aktuell sichtbaren Symbol. `relationships` hält versionierte gerichtete Kanten, Gültigkeitsintervall, Bekanntheitszeit, Beleg und Bestätigungsstatus. Diese Tabellen können bis zum Graph-Ausbau leer bleiben. |
| Forschung | `hypotheses` hält unveränderliche Entwürfe im Register und ihre Familienreferenz. `hypothesis_locks` protokolliert die Sperre und die Prüfsumme. `experiments` ordnet Argos-Läufe und deren Datenmanifest dem gesperrten Stand zu. `validation_results` speichert das Ergebnis sowie seine Version und Argos-Referenzen. `legacy_studies` referenziert historische Berichte samt Einschränkungen. |
| Betrieb | `model_runs`, `cost_logs` und `system_logs` halten Extraktionsherkunft, Kostenereignisse und technische Vorgänge. |

## Zwei Zeitachsen

| Feld | Bedeutung |
|---|---|
| `occurred_at` | Belegter Ereigniszeitpunkt. Kann fehlen. |
| `published_at` | Belegte exakte Veröffentlichung der vorliegenden Information. Bei Tagesauflösung werden `published_date` und die belegte `published_timezone` separat gehalten. |
| `source_seen_at` | Zeitstempel eines Indexdiensts wie GDELT. |
| `first_seen_at` | Erste belegte lokale Erfassung der konkreten Fassung. |
| `available_at` | Erster Zeitpunkt, zu dem die Fassung nach der dokumentierten Quellenregel fachlich verwendbar ist. NULL sperrt ihre Verwendung. |
| `recorded_at`, `processed_at` | Aufnahme in das Oracle-Register beziehungsweise Abschluss der Verarbeitung. |
| `revised_at` | Belegter exakter Korrekturzeitpunkt. Kann fehlen. Der ALFRED-Vintage-Tag hat ein eigenes Feld. |

Zeitpunkte werden vor dem Schreiben nach UTC konvertiert und in MySQL als `DATETIME(6)` gespeichert. Die Verbindung nutzt `time_zone = '+00:00'`. Der JSON-Vertrag verwendet weiterhin `YYYY-MM-DDTHH:MM:SS.ffffffZ`. Zeitpunkte ohne Zone werden nur aus dokumentierten Quellformaten übernommen. Reine Kalendertage stehen in `DATE`-Spalten. Für tagesgenaue Aussagen mit belegter Quellzone gilt frühestens der Beginn des Folgetags in dieser Zone. Bei ALFRED darf für Tagesdaten eine vorab definierte spätere Handelssitzung als konservative Grenze verwendet werden, sofern Sitzungskalender und Quellregel den Grenzwert belegen. Ohne belegbare Grenze bleibt `available_at` leer.

- **Historische Rekonstruktion.** Ein Fachstichtag `t` und ein festgeschriebener Archivstand `s` bestimmen die Auswahl. Zulässig sind Fassungen mit `available_at <= t` und `recorded_at <= s`, die nachweislich für den gewählten historischen Modus geeignet sind. Im manifestierten Snapshot gewinnt je Beobachtung der jüngste zulässige Vintage in Quellreihenfolge. Eine von 4,2 auf 4,5 revidierte Zahl bleibt vor Bekanntwerden der Revision bei 4,2. Der originale Herstellerzeitraum bleibt auch für überlappende abgerufene Seiten erhalten. Widersprüche bei gleicher Quellpriorität werden gemeldet.
- **Prospektiver Replay.** Zusätzlich zählt die tatsächliche lokale Verfügbarkeit der Fassung samt Verarbeitung. Bei Dokumenten ist sie frühestens das späteste aus `available_at`, `first_seen_at` und `recorded_at`. Bei einem Ereignis zählen zusätzlich `processed_at` und die Verfügbarkeit seiner Belege. Ein späterer Abruf, ein nachträglich ergänzter Artikeltext, ein bestätigender Beleg oder eine neue Clusterzuordnung kann deshalb keinen früheren Shadow-Lauf verbessern.
- **Handelssitzung und Kosten.** Weder der Tag des Ereignisses noch ein Tagesbalken legt allein einen handelbaren Einstieg fest. Der Validator wendet die vorab registrierte Regel auf belegte Zeitgrenze, Kalender, Feiertage, verkürzte Sitzungen, Reaktionszeit und verfügbare Ausführungspreise an und schließt Fenster aus, die in den Holdout ragen.

## Ablage und Änderungen

Rohbytes werden vor der Normalisierung gespeichert. Der Schreibprozess legt einen Blob temporär neben seinem Ziel ab, prüft die Prüfsumme und veröffentlicht ihn atomar. Danach werden Abruf und Verarbeitungsauftrag in einer MySQL-Transaktion registriert. Nach einem Abbruch kann ein erneuter Abruf denselben Blob referenzieren. Ein Abgleich erkennt verwaiste Dateien und fehlende Blobs. Fehlende oder beschädigte Blobs sperren die betroffenen Studien.

Fassungen werden angehängt. Dieselbe Abrufantwort kann zu mehreren Abrufbelegen und mehreren Meldungen führen. `(source_id, external_id, document_version)` bezeichnet eine genaue Dokumentfassung und ein Abrufdatensatz die konkrete Herkunft. Bei langen externen IDs und Belegpositionen indexiert MySQL abgeleitete SHA-256-Werte und behält den vollständigen Text. Bei Kostenbuchungen erzwingt ein eindeutiger Schlüssel höchstens eine Abrechnung oder Freigabe je Reservierung. Für Ereignisse legt ein Stand der Datenbank oder ein Manifest fest, welche Ereignisfassung und Evidenz zu einer Auswertung gehören.

Der Hypotheseninhalt wird beim Einfrieren als UTF-8-JSON-Artefakt abgelegt, mit SHA-256 über genau diese Bytes. Die MySQL-JSON-Spalte dient der strukturierten Abfrage. Für den Hash wird immer auf das ursprüngliche Artefakt zugegriffen. Zusätzlich erhält jede Hypothese einen fachlichen Fingerabdruck über die normalisierten Auswahl-, Vorhersage-, Simulations- und Prüfparameter samt Hashes der fachlichen Artefaktinhalte. ID, erläuternde Texte, Eingabereihenfolge von Mengen und Registrierungszeit beeinflussen diesen Fingerabdruck nicht. Änderungen der ausführbaren Parameter erzeugen einen neuen Hypotheseneintrag mit Vorgänger und Versuchsgruppe. Eine Ähnlichkeitsprüfung ergänzt den Fingerabdruck für fachlich verwandte Varianten. Separate Abruf- und Versuchsnummern erlauben Wiederholungen und fehlgeschlagene Läufe, ohne Varianten umzuschreiben. Ergebnisse referenzieren lokale Artefaktkennungen und Prüfsummen. Sicherungen enthalten MySQL-Daten einschließlich Triggern, Rohblobs, Contract-Version und Manifeste. Die erste Wiederherstellungsprobe prüft alle referenzierten Hashes.
