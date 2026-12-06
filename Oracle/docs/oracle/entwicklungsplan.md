# Entwicklungsplan und MVP-Abnahme

Phase 0 liefert die Bestandsaufnahme, Zielarchitektur und die überprüfbaren Entwürfe. Der Implementierungsstart folgt der Freigabe aus dem Projektauftrag. Die Wochenangaben der langfristigen Roadmap sind eine Reihenfolge für die Entwicklung. Evidenz, Datenabdeckung und Zeitbedarf werden je Inkrement geprüft.

## Geplante Struktur

```text
trading_ki/
  Oracle/
    README.md
    contracts/v1/          # JSON-Schnittstellenvertrag
    docs/oracle/           # Entscheidungsgrundlagen und Schema
    ingestion/            # ab Phase 1, Argos-Quellenadapter
    storage/              # ab Phase 1, MySQL und Rohdatenreferenzen
    events/               # ab Phase 1, Normalisierung und Evidenz
    research/             # ab Phase 1, Registrierung und Sperre
    integration/          # ab Phase 1, Argos-Prüfauftrag und Resultat
    tests/                # ab Phase 1, Offline-Fixtures und Prüffälle
    intelligence/         # ab Phase 2, KI-Adapter und Rollen
    knowledge/            # ab Phase 4, belegte Wirtschaftsbeziehungen
    monitoring/           # Betrieb, Qualität und Kosten
```

In Phase 1 kommt ein Python-Einstieg im Ordner `Oracle` hinzu. Laufzeitdaten liegen lokal unter `Oracle/var/` mit eigenem Ignore-Eintrag. Der Argos-seitige Validator nutzt bestehende Forschungsfunktionen und schreibt in einen konfigurierten Forschungsbereich. Die spätere Darstellung wird in das vorhandene `oberflaeche/` eingebunden.

| Priorität | Liefergegenstand und Abschluss |
|---|---|
| 1. Fundament und erster Durchstich | MySQL 8.4 und unveränderte Antwortablage einsetzen. Offline-Fixtures für ALFRED und Fed-RSS. Einen geldpolitischen Ereignistyp mit Beleg erfassen, eine Hypothese registrieren und mit Argos auf künstlichen Daten vollständig prüfen. |
| 2. Zuverlässige Datenerfassung und Ereignisse | FRED-/ALFRED- und RSS-Liveabruf, neue und wiederholte Versionen, Zeitgrenzen, Deduplizierung, Quellenstatus und Wiederanlauf. Danach weitere Ereignistypen, annotierte Testdaten und optional strukturierte LLM-Extraktion. |
| 3. Quantitative Forschung | Historische Kandidaten, frühere Argos-Versuche und geprüfte Kursdaten importieren. Studien und A–C-Vergleiche mit Vorregistrierung, Power, Placebo, Überschneidungen und Kosten. Ergebnisse bei fehlender Abdeckung als blockiert oder offen dokumentieren. |
| 4. Economic Intelligence | Belegte Beziehungen und historische Analogien, Analyst, Skeptic, Historian und Researcher. Modell D erst bei nachvollziehbar zeitgerechter Graphabdeckung. |
| 5. Betrieb und Langzeitforschung | Dashboard, Zeitplanung, Berichte, Kostenabrechnung, Wiederherstellung und prospektiver Shadow-Betrieb. Demoausführung nach gültigem Forschungsresultat nur über die Argos-Freigabe. |

## Studien in Reihenfolge

1. **ORC-01 Geldpolitik.** FOMC-Entscheidungen aus Fed-Mitteilungen, mit vorab definiertem Ereignistyp und NYSE-Sitzungskalender. Der erste Kandidat dient dazu, Zeitstempel und Übergabe durchgängig zu prüfen. Für einen echten Test sind eine belegte historische Ereignisliste, ausreichend unabhängige Fälle, geprüfte Marktdaten und ein registriertes Design nötig.
2. **ORC-02 Inflation.** CPI-Erstveröffentlichung über ALFRED mit verlässlichem Veröffentlichungszeitpunkt. Sobald zeitgerecht archivierte Konsenswerte vorliegen, lässt sich die Abweichung vom Marktkonsens prüfen. Andernfalls kommt nur eine ausdrücklich als Veränderung oder Modellabweichung registrierte Forschungsfrage infrage.
3. **ORC-05 Arbeitsmarkt.** Treffsicherheit und Vergleichbarkeit der PAYEMS-Vintages anhand der Erstmeldung prüfen und anschließend eine unabhängige Frage zu Anleihemärkten registrieren. Die Börsenzeiten, Instrumente und Quellen werden bei der Vorabprüfung festgelegt.

ORC-03 Energie beginnt mit dem Import der bereits getesteten Ölansätze. Weitere Energievarianten erfordern eine unterscheidbare Fragestellung und geeignete neue Daten. Die übrigen Themen folgen erst bei fachlicher Dateneignung und freier Kapazität.

## Abnahmekriterien für den ersten funktionsfähigen Stand

| Prüfung | Beobachtbares Ergebnis |
|---|---|
| FRED/ALFRED | Für eine ausgewählte Reihe liegen Originalantworten, Serienmetadaten, Prüfsummen und mindestens ein dokumentierter historischer Revisionsfall vor. Historischer Stichtag liefert Erstwert, späterer Stichtag revidierten Wert. |
| Nachrichtenquelle | Der konfigurierte Fed-RSS-Abruf kann wiederholt und über einen konfigurierbaren Takt ausgeführt werden. Neustart, unveränderte Antwort, temporärer Fehler und fehlender Zeitstempel sind abgedeckt. Live-Verbindung separat von Offline-Fixtures prüfen. |
| Ereignis | Mindestens ein belegter geldpolitischer Ereignistyp wird als versionierte Fassung in der Datenbank gespeichert. Kopien ergeben keinen zusätzlichen Ereignisfall. Widersprüche und unbekannte Zeitangaben lösen die vorgesehene Prüfung aus. Jede verwendete Aussage führt auf eine konkrete Dokumentfassung zurück. |
| Registrierung | Vollständige Hypothese samt Datenmanifest, Familie und Ablehnungskriterium ist vor Ergebniseinsicht registriert. Zwei gleichzeitige Einreichungen ergeben einen Auftrag. Nachträgliche Änderungen werden abgewiesen oder als neuer Versuch registriert. |
| Argos-Übergabe | Ein registrierter Fixture-Auftrag erreicht den vorhandenen Argos-Ereignisstudien- und Validierungscode und liefert Laufzettel und Ergebnis zurück. Ein zweiter Lauf reproduziert bei gleichem Snapshot und Seed die vorab definierten Kennzahlen. Ein bewusst unzureichender Fall löst ein offenes, ein nicht zeitgerechter Fall ein blockiertes Urteil aus. |
| Trennung | Oracle kann den Testzeitraum der bestehenden Holdout-Tür nicht öffnen und hat keine Order- oder Regelfreigabe-Funktion. Bei Fixture-Prüfungen werden die produktiven Argos-Freigaben gehasht und auf unveränderten Inhalt geprüft. |
| Betrieb | Fremdschlüssel, Rohdatenhash, Backup und Wiederherstellung sowie Kostenreservierung werden testbar gemacht. Fehler in Abruf- oder Parserphase lassen sich neu anstoßen. Der Offline-Lauf benötigt weder Netzwerk noch MT5 oder API-Key. |

Die langfristigen Ziele bleiben nachvollziehbare Belege für alle verwendeten Ereignisse, reproduzierbare registrierte Versuche, keine tolerierten Datenleckagen, 0 unberechtigte Aufträge und höchstens 50 EUR monatliche Daten-/API-Kosten. Der Zielwert F1 ≥ 0,85 wird erst anhand eines manuellen Korpus geprüft. Neben dem vorab definierten Makromittel werden Ergebnisse je Klasse, Stichprobengröße und Fehlerarten berichtet. Der Nachweis von Informationsmehrwert ist eine Forschungsaufgabe mit offenem Ausgang.

## Tests nach der Freigabe

- `unittest` in der bestehenden virtuellen Umgebung mit eingefrorenen XML- und JSON-Fixtures, festen Uhren und Seeds sowie einer separaten lokalen MySQL-Testdatenbank. Positiv- und Negativfälle decken Originalbytes, HTTP-Fehler, Rechte, UTC-Normalisierung, Sommerzeit, unbekannte Zeiten und Revisionsauswahl ab.
- Replay-Szenarien prüfen verspäteten RSS-Abruf, GDELT-Indexzeit, spätere Bestätigung, Revisionen, Feiertage, verkürzte Sitzungen, Duplikate und überschneidende Ereignisse. Eine absichtlich undichte Transformation muss den Test scheitern lassen.
- Forschungstests decken ungültige Einreichung, fremde Artefakt-ID, Prüfsummenfehler, parallele Einreichung, gesperrte Anpassungen und Holdout-Überschreitungen ab. Resultate und Quellenmanifest werden nach Neustart verifiziert. Beabsichtigte Provider-Integrationstests laufen separat von der Offline-Suite.

## Offene Entscheidungen vor dem ersten echten Test

| Thema | Ausgangsbasis und Prüfschritt |
|---|---|
| Datenrechte und Abruf | Offizielle Fed-Quellen und FRED sind vorgesehen. Tatsächliche Berechtigungen, derzeitige Erreichbarkeit, Aufbewahrung und Abdeckung der gewählten Serien im Live-Check klären. |
| Reihe und Benchmark | Für den ersten Ablauf die Auswahl klein halten. Vor Live-Forschung exakte Serien-IDs, Point-in-Time-Kursuniversum, Handelspreise, Vergleichsmaßstab und Quellenversion festschreiben. |
| Kalender und Zeit | NYSE ist der erste Kandidat. Den Geltungszeitraum des Argos-Kalenders und einzelne historische Veröffentlichungen gegen Primärquellen prüfen. Marktübergreifende Adapter erst bei einem konkreten Design ergänzen. |
| Vorversuche und Holdout | Frühere Studien und bekannte Zeitfensterzugriffe aus Berichten und dem Argos-Versuchsbuch vollständig abgleichen. Forschungsfamilien, Holdout-Eigentümer und Schreibrechte beim ersten Argos-Adapter festlegen. |
| Statistische Einheit | Primärtest, wirtschaftliche Mindestwirkung, Schätzer, Ereigniscluster, Überlappungsregeln, Placebo-Auswahl und Power je Studie vor Registrierung konkretisieren. |
| Provider und Abos | Anbieter erst nach Korpus- und Kostenmessung auswählen. Ohne historischen Konsens bleibt die Einstufung einer Veränderung als Marktüberraschung gesperrt. |
