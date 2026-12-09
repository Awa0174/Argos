# Register offener Entscheidungen

Vorgeschlagene Verantwortliche sind Rollen. Die tatsächliche Zuständigkeit wird im Review festgelegt. Eine Entscheidung gilt als geschlossen, wenn verantwortliche Rolle, Begründung und genauer Artefakt- oder Protokollstand festgehalten sind.

| ID | Entscheidung | Vorgeschlagene Verantwortung | Benötigt vor |
|---|---|---|---|
| D01 | Welche SPY-Datenversion und welcher Quellen-/Kalendernachweis erfüllen PIT, Preisbasis, Nutzungsrechte und Abdeckung? Ist eine explizit explorative Rekonstruktion zulässig? | Argos-Datenverantwortliche und Aegis | Erstem empirischen Lauf |
| D02 | Nachweis von Börsenkalender, Zeitzone, Early Close, finalem Balken, Korrekturversion und bar-spezifischer Verfügbarkeit. Wann darf nach einem verspäteten Schluss eine Ausführung simuliert werden? | Argos Core und Chronos | PIT-Adapter |
| D03 | Auswahl und Freeze der Studiengrößen, Mindestinformation, Folds, Quantilmethode, δ, Holm-Familie und unabhängigen Bestätigungsstrategie. | Forschungsleitung und Aegis | Präregistrierung |
| D04 | Welche Mnemosyne-Objektreferenzen und Artefaktklassen tragen Modell, Dataset, Projektionsrechte und negative bzw. synthetische Prüfergebnisse? Welche Rolle registriert sie? | Mnemosyne und Chronos | Registry-Anbindung |
| D05 | Wie wird das Chronos-Prüfprofil versioniert, wie werden Prüfrolle und Worker getrennt und wann ist eine reale Holdout-Ausführung möglich? | Aegis und Mnemosyne | Unabhängigem Lauf |
| D06 | Welche freigegebenen Vintages, Dual-Cutoff-Regeln und Oracle-/Prometheus-Verträge können später in der vorgesehenen Umgebung konsumiert werden? | Oracle, Prometheus und Chronos | Phase 5–6 |
| D07 | Wo liegt die freigegebene lokale Dashboard-Projektion, welche Ansichten brauchen eigene Authentisierung, wie wird Zugriff auf Fixture und Forschung getrennt? | Argos-Oberfläche und Betreiber | Dashboard-Implementierung |
| D08 | Welche Projektkostenstelle, Budgetprüfung und Datenlizenzprüfung gelten für neue Abrufe? | Argos-Betreibende | Optionalen kostenpflichtigen Abrufen |
| D09 | Reichen Ausführungsmodell, Exposure- und Turnover-Matching, Placebo-Anzahl und Kalibrierung für die vorab registrierte Aussage? | Aegis und Argos Core | Kontrollmodell und Studien-Freeze |
| D10 | Wie wird ein freigegebener lokaler Arbeitsstand für Code- und Umgebungsreplay identifiziert, solange keine Git-Metadaten zugänglich sind? | Argos und Mnemosyne | Kanonischem Studienregister |

Die Entscheidungen betreffen unter anderem die Datenzulassung, den Timing- und Placebo-Erkenntniswert und die Reproduzierbarkeit. Rollen und Freigaben werden mit dem aktuellen Team abgestimmt. [Phase-0-Befunde](01-current-architecture.md) · [Implementierungsbacklog](23-implementation-backlog.md)

## Festgehalten: Kursbrücke Stufe 1 (9.12.2026)

Teilantwort auf D01 und D02 für die explorative Rekonstruktion mit SPY. Zustimmung von Awa am 9.12.2026 zu allen fünf Fragen des Entwurfs „Echte Kurse für Chronos und Aegis, Stufe 1“:

- Grenze: Entwicklungsdaten nur bis 31.12.2021. Gelesen wird bis vor den 1.1.2022, spätere Zeilen werden nie gedeutet. Der Zeitraum 1.1.2022 bis 4.7.2022 war in Argos schon Entwicklung und darf nie Teil eines Aegis-Holdouts werden.
- Verfügbarkeit (ausgewiesene Näherung): Ein Tagesschlusskurs gilt ab Börsenschluss 16:00 New York als bekannt, auch an den verkürzten Tagen (dort die vorsichtige Richtung). Kalenderversion `nyse-16uhr-v1`, Abgleich mit `ereignisse/kalender.py`.
- Abruf: `kurse/SPY/20261121T204810Z.csv.gz` (Yahoo, abgerufen 2026-11-21T20:48:10Z, fester Stichtag 2026-11-21), SHA-256 `b9771cf8463d1dbf67b44c17c3bbc2e0c3d20cc189256f882ca326ef44fcad0e`.
- Preisbasis: selbst dividendenbereinigt bis 2021-12-31 (nur Schluss und Dividenden vor der Grenze, nicht Yahoos Adj Close).
- Umfang: nur SPY, Beginn 1993 (erster Handelstag im Abruf). Awa startet die Befehle, Claude liest nur den Bericht ohne Kurse.

Offen bleiben: Nutzungsrechte, Korrekturversionen, Rollen-Trennung (D05) und jede Registrierung. Stufe 1 registriert nichts; der erste registrierte Lauf (Stufe 2) braucht einen eigenen Entwurf und Awas Ja.
