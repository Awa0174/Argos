# Kostenmanagementplan

**Vorgabe.** Maximal 15 € monatliche Zusatzkosten im gemeinsamen Argos-Rahmen. Die Phase-0-Prüfung benötigt keine Kostenpflicht. Die MVP-Baseline nutzt lokalen Betrieb und kostenlose Literaturmetadaten. Externe Inferenz ist optional und standardmäßig deaktiviert. Erwerb institutioneller Datensätze bedarf einer separaten Freigabe.

| Kostenart | MVP-Ansatz pro Monat |
| --- | ---: |
| OpenAlex und Crossref Metadaten | 0 € im vorgesehenen Gratiszugang |
| Lizenzierter Datensatz und externe Rechenleistung | 0 € |
| Optionale KI-Aufrufe nach Budgetfreigabe | bis 10 € |
| Reserve innerhalb des Rahmens | bis 5 € |

Die vorgeschlagenen Beträge berücksichtigen Zusatzkosten. Bestehende Abos, Hardware und Strom bleiben separat messbar. Gebühren, Währungsumrechnung und Steuern zählen bei freigegebenen bezahlten Aufrufen in die Obergrenze. Der operativ erlaubte Betrag ist das Minimum aus Modulrahmen und tatsächlich verfügbarem Argos-Restbudget. Ohne verlässliche Preisdaten, gemeinsame Budgetzuordnung oder Anbieterkonto mit durchsetzbarer Kostenbegrenzung bleiben bezahlte Aufrufe gesperrt.

## Abrufgrenzen

OpenAlex dokumentiert Gratisguthaben bis 1 USD pro Tag mit kostenlosem Key, 0,10 USD ohne Key und Reset um 00:00 UTC. Suche kostet laut Preistabelle regulär 1 USD je 1.000 Aufrufe, einfache Listen/Filter 0,10 USD je 1.000. OpenAlex läuft im MVP ohne Prepaid-Guthaben. Crossref bietet kostenlose Public- und Polite-Pools mit unterschiedlichen technischen Grenzen. Anbieterquoten werden getrennt von tatsächlichen Euro-Ausgaben erfasst. [OpenAlex Preise](https://help.openalex.org/access/example-costs/) · [OpenAlex Authentifizierung](https://help.openalex.org/api/authentication/) · [Crossref REST](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication)

Lokale Startgrenzen je Provider sind ein Request pro Sekunde, ein paralleler Abruf, bis fünf Seiten pro Suchlauf und höchstens zwei Wiederholungsversuche für temporäre Fehler, jeweils innerhalb der Provider- und Zeitbudgets. Planungswert für die automatisierte Nutzung sind höchstens 50 externe Suchrequests pro Tag pro Provider einschließlich Retries. Verifizierte Abrufzeiten und Cursor bleiben zur Wiederaufnahme erhalten. Abrechnungslimits stoppen Abrufe, Ratenlimits respektieren `Retry-After`, und Cachetreffer sparen Providerkapazität. [Suchprotokoll](literature-search-protocol.md) · [Quellenregister](scientific-source-registry.md)

## Reservieren, abrechnen und prüfen

1. Vor dem Dispatch speichert der zentrale Budgetpfad eine atomare Reservierung unter einer eindeutigen Aufruf-ID. Kostenobergrenze anhand Preisversion, maximaler Token/Aufrufgröße und konservativer Umrechnung berechnen. Anbieterquote zusätzlich prüfen.
2. Erfolg und Fehler verbuchen den beobachteten Verbrauch. Bei unklarem Timeout bleibt die Reservierung bis zur Abstimmung bestehen. Eine erneute Anfrage reserviert erneut, wenn der Anbieter keine Idempotenz garantiert.
3. Monat und Zeitzone des Argos-Budgets festlegen, vorgeschlagen `Europe/Berlin`. UTC bleibt Basis für Ereigniszeitstempel und Anbieterreset. Entstehungsmonat und Zuordnung der Reservierung bleiben bei späteren Abrechnungen nachvollziehbar.
4. Warnungen bei 70 % und 90 % des Monatslimits, Blockade vor Überschreitung. Suchcache und Offline-Workflow bleiben nutzbar. Dashboard zeigt Restbudget, Providerquote, gesperrte Jobs und offene Reservierungen.

Tests simulieren Parallelreservierungen, Preisänderung, Quotenstopp ohne Retry-Schleife, Timeout, Tages-/Monatswechsel, Rundung und die Verbindung zum Argos-Gesamtlimit. [Teststrategie](test-strategy.md)
