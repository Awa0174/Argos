# Protokoll zur Methodenprüfung

**Phase 0 · Entwurf v1.** Prometheus prüft zunächst die Dokumentation und identifiziert Annahmen, Datenlücken und mögliche Verzerrungen. Aegis führt unabhängige empirische und statistische Prüfungen aus. Der Methodenreview begründet den Replikationsumfang und die anschließenden Prüfaufträge. [Aegis-Integrationsvertrag](aegis-integration-contract.md), [Replikationsspezifikation](replication-specification.md).

## Prüfkatalog

| Dimension | Fragen und gesuchte Belege |
|---|---|
| Stichprobenauswahl | Märkte, Zeitraum, Instrumente, Mindestgrößen, Ein-/Ausschlüsse und Datenbereinigung dokumentiert? |
| Survivorship Bias | Auch ausgeschiedene Unternehmen, Delistings und damals gültige Indexmitglieder berücksichtigt? |
| Look-ahead Bias | Beobachtungs-, Veröffentlichungs-, Revisions- und Verfügbarkeitsdaten getrennt? Handelsentscheidungen zeitlich an verfügbare Daten gebunden? |
| Multiple Testing | Anzahl der Varianten, Hypothesen und Teilstichproben sowie Selektionsregeln und Anpassung für Mehrfachtests bekannt? |
| Data Snooping | Trainings-, Auswahl- und Testdaten getrennt? Hyperparametersuche, nachträgliche Filter und Verwendungen früherer Holdouts protokolliert? |
| Statistische Power | Einschlägige Stichprobengröße, Effektgröße, Unsicherheit und Abhängigkeit zwischen Beobachtungen behandelt? |
| Transaktionskosten | Kommissionen, Spread, Slippage, Turnover, Finanzierung, Handelbarkeit und Kostenbasis im relevanten Markt dokumentiert? |
| Benchmark und Risikobereinigung | Benchmark, Exposures, Gewichtung, Risikomodell sowie Einheiten und Periodisierung des Endpunkts vorab begründet? |
| Ökonomische Begründung | Mechanismus, plausible Randbedingungen und alternative Erklärungen beschrieben? |
| Externe Validität | Zeiträume, Anlagemärkte und Marktregime angegeben? Grenzen der Übertragung und Abhängigkeit von einer speziellen Stichprobe belegt? |
| Reproduzierbarkeit | Formeln, Variablendefinitionen, fehlende Parameter, Daten-/Codeversionen, Zufallsquellen und Rechenumgebung bestimmbar? |
| Datenverfügbarkeit | Quellen, Lizenzen, Zugang, zeitliche Granularität, archivierte Fassungen, Revisionshistorie, Kosten und mögliche Ersatzdaten geprüft? |

## Bewertung und Entscheidung

Jeder Check speichert `check_id`, geprüfte Fassung, Claim-Referenz, Fundstellen, Ergebnis `adequate`, `concern`, `undocumented` oder `not_applicable`, Begründung, Schweregrad und nächste Prüfung. `undocumented` bedeutet eine Informationslücke. `not_applicable` hat eine fachliche Begründung. Schweregrade `info`, `material`, `blocking` beziehen sich auf die Aussagekraft oder Zulässigkeit des konkret vorgeschlagenen Experiments.

1. Primären Endpunkt, Forschungsfrage, Stichprobe, Schätzer, Risikobereinigung, Unsicherheitsmaß und Kostenbasis anhand der Quellen extrahieren. Unklare Zahlen und Formeln zur Sichtung markieren.
2. Der Reviewer bestätigt die Fundstellen und die Zuordnung der Befunde. Er prüft Konflikte zwischen Abstract, Haupttext, Anhängen, Quellcode und Fassungen. Die Reviewentscheidung trägt Zeitstempel, Rollenkennung und Vorgängerreferenz.
3. Offene Punkte mit Aktion festhalten, etwa zusätzliche Daten, Rückfrage an Autoren, mathematischer Referenztest, alternative Stichprobe, Zeitstempel-Audit oder Aegis-Validierung. Für Abweichungen werden erwartete Auswirkung, Begründung, betroffene Kennzahlen und gewählte Replikationsart festgehalten.
4. `ready_for_feasibility` schließt den Methodenreview ab und übergibt den Entwurf zur Machbarkeitsprüfung einschließlich Datenzuordnung, Rechenbedarf und verfügbarer mathematischer Methodik. `needs_evidence` hält ihn bis zu definierten Belegen offen. `blocked` gilt bei einer für das vorgesehene Design unlösbaren Mindestanforderung, etwa einem fehlenden primären Endpunkt. Eine getrennte, begründete Konzeptreplikation kann als neuer Entwurf geprüft werden. [Quellenregister und Datenzuordnung](scientific-source-registry.md).
5. Methodisch wesentlich geänderte Publikations-, Claim- oder Protokollversionen werden erneut geprüft. Bei bereits präregistrierten Untersuchungen wird die Abweichung separat dokumentiert und unter dem gültigen Protokoll berichtet.

## Vergleich widersprüchlicher Studien

Die Reviewmatrix vergleicht Datenanbieter und Bereinigung, Zeiträume, Universum, Selektionsregeln und Variantenumfang, Schätzer, Gewichtung, Kosten, Risikobereinigung und Endpunkt. Jede Differenz trägt die Fundstellen beider Studien und die erwartete Wirkung. Ein Forschungsauftrag variiert eine dokumentierte Ursache unter ansonsten vergleichbaren Bedingungen. Offene Widersprüche und spätere Auflösungen werden mit exakten Quellen und Versuchsergebnissen an Mnemosyne übergeben.

Als MVP-Prüffälle dienen eine vollständige Fixture, eine widersprüchliche Tabelle, ein Paper mit fehlendem Datenzeitpunkt, mehrere getestete Modelle ohne dokumentierte Abzählung und ein methodisch plausibler, aber mangels Rechte blockierter Datensatz. Bei allen Fällen müssen Anforderungen, Schweregrad, Quellenanker und Folgeaktion nachvollziehbar sein.
