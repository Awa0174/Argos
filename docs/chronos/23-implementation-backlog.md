# Priorisiertes Implementierungsbacklog

Das Präfix `CHR-B` kennzeichnet Bauaufgaben. `CHR-001` bezeichnet die Studie. P0 bedeutet Voraussetzung oder wissenschaftliches Pflichtstück, P1 bedeutet zusätzliches MVP-Deliverable mit fachlichen Vorabhängigkeiten. Die Reihenfolge folgt zusätzlich den Abhängigkeiten.

| ID | Priorität | Liefergegenstand | Abhängigkeit | Abnahme |
|---|---|---|---|---|
| CHR-B01 | P0 | Repository- und Daten-Audit, Planungsreview | — | M01–M02 · Audit erstellt |
| CHR-B02 | P0 | Daten-, Feature-, Session- und Provenienzvertrag | B01, Review | M03 |
| CHR-B03 | P0 | PIT-Adapter und qualifiziertes Dataset-Manifest | B02, D01–D02 | M04 |
| CHR-B04 | P0 | Versionierte Logrendite und Realized Volatility | B02–B03 | M05 |
| CHR-B05 | P0 | Versioniertes Trendmerkmal mit Warm-up | B02–B03 | M06 |
| CHR-B06 | P0 | Getrennte Trend- und Volatilitätsregeln mit Gründen | B04–B05 | M07 |
| CHR-B07 | P0 | Sequentielle Inferenz und kontrollierte verspätete Daten | B03, B06, B08 | M08 |
| CHR-B08 | P0 | Unveränderliche Versionen, Fit-Manifest und Statusprojektion | B02, B06 | M09 |
| CHR-B09 | P0 | Future Mutation über Daten, Fit, Ausgabe und Entscheidung | B04–B08 | M10 |
| CHR-B10 | P0 | Deterministische Labor-Szenarien und Referenzzustände | B02–B03 | M11 |
| CHR-B11 | P0 | Alarmrate, Delay, verpasste Wechsel, Abstention-Ursachen | B07, B09–B10 | M12–M13 |
| CHR-B12 | P1 | Strategie-Regime-Metriken auf Argos-Simulator | B06–B07, B13 | M14 |
| CHR-B13 | P0 | Baseline und gematchte Kontrollen mit Kostenprüfung | B03, B07, D03, D09 | M15 |
| CHR-B14 | P0 | Mnemosyne-Workflow und Artefaktadapter | B02, B08, D04 | M16 |
| CHR-B15 | P0 | Aegis-Prüfprofil, unabhängige Referenz und registrierte Evidenz | B09, B11, B13–B14, D05 | M17 |
| CHR-B16 | P1 | CHR-001 registrieren und im freigegebenen Modus ausführen | B11–B15 | M18 |
| CHR-B17 | P1 | Bericht aus publizierbarem Reproduktionssatz erzeugen | B14–B16 | M19 |
| CHR-B18 | P1 | Lesendes Dashboard mit Instrument, Verlauf und Prüfbelegen | B07, B14–B15, B17, D07 | M19 |
| CHR-B19 | P0 | Reproduktion in getrenntem Prozess, Hash- und Toleranzprüfung | B16–B18 | M19 |
| CHR-B20 | P0 | Vertrags-, Sicherheits- und End-to-End-Abnahme | B14–B19 | M20 |

Die Phase-0-Dokumentation liefert die Planungsanteile von CHR-B01. Ein Arbeitsbeginn an B02 ff. setzt den im Entwicklungsauftrag vorgesehenen Review voraus. Bei fehlender Datenqualifikation können freigegebene synthetische Fixtures die technischen Arbeitspakete prüfen. Die empirische Studie behält ihre eigene Datenabnahme.

[Roadmap](24-development-roadmap.md) · [Entscheidungsregister](26-open-decisions.md)
