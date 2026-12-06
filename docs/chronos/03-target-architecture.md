# Zielarchitektur

**Entwurf für den Phase-0-Review.** Chronos soll als lokales Python-Modul unter `Chronos/` in der bestehenden Argos-Umgebung laufen. Das MVP verarbeitet Tagesdaten, modelliert Trend und Volatilität und stellt Entscheidungen zur Forschungszeit mit ihrer Herkunft und Unsicherheit dar.

## Verarbeitung und Verantwortlichkeiten

```mermaid
flowchart LR
    Data["Argos-Daten und Sessionkalender"] --> In["Chronos PIT-Eingang"]
    In --> Feat["Versionierte Features"]
    Feat --> Reg["Sequenzielle Regimeeinschätzung"]
    Reg --> Exp["Registriertes Argos-Experiment"]
    Exp --> Evi["Mnemosyne: Lauf und Artefakte"]
    Evi --> Aegis["Aegis: getrennte Validierung"]
    Aegis --> Proj["Freigegebene Forschungsprojektion"]
    Evi --> Proj
    Proj --> UI["Lokales Dashboard und Bericht"]
```

- **Daten**. Adapter übergeben ein eingefrorenes Dataset, Sessionkalender, Quelle, Datenrechte, Vintage und nachweisbare Verfügbarkeit. Oracle liefert später makroökonomische Evidenz. Prometheus liefert später Methodenreferenzen, Replikationsspezifikationen und Einschränkungen.
- **Kern**. Features, Regeln und Inferenz arbeiten mit explizitem Cutoff und versioniertem Input. Bibliotheks- und I/O-Adapter bleiben am Rand. Ein sequentieller Batch verarbeitet Sessions in Zeitreihenfolge und referenziert den Fit seiner jeweiligen Modellversion.
- **Forschung**. Chronos richtet Filter und Kontrollarme nach dem Protokoll aus. Argos simuliert sie mit einheitlichen Kostenannahmen und Ausführungsregeln. Mnemosyne verwaltet Plan, Datenreferenzen, Modellartefakte und Versuchsausgänge. Aegis prüft unabhängig und entscheidet über die begrenzte Forschungsfreigabe. Betreiber gehören in die bestehenden Berechtigungsrollen.
- **Projektion**. Freigegebene Ergebnisse enthalten Daten-, Modell-, Lauf- und Validierungsreferenzen. Fehlende Evidenz erzeugt eine nachvollziehbare Enthaltung. Chronos besitzt Forschungs- und Demo-Lesebefugnisse im freigegebenen Umfang. Broker, Orderausführung und Strategiefreigaben liegen außerhalb seiner Berechtigungen.

[Zeitprotokoll](07-point-in-time-data.md) · [Datenmodell](13-database-schema.md) · [API-Vertrag](18-api-specification.md)

## 20 Kernmodule

| Nr. | Modul | Ergebnis und Ausbau |
|---|---|---|
| 1 | Market Data Intelligence Engine | Versionierter Session- und Quelleninput mit Instrumentrolle, Rechtebezug und Qualitätsstatus. Phase 1. |
| 2 | Market Feature Engineering Engine | Versionierte Rendite-, Trend- und Volatilitätsfeatures mit Cutoff und Warm-up. Liquidität, Korrelation und Risiko folgen. Phase 1, Ausbau ab Phase 6. |
| 3 | Market State Classification Engine | Mehrdimensionaler Zustandsvektor mit separaten Achsen und Herkunft je Wert. Phase 2. |
| 4 | Rule-Based Regime Engine | Eingefrorene Transparenzregeln pro Fit mit stabilem Reason Code. Phase 2. |
| 5 | Hidden Markov Model Engine | Vorwärts gefilterte Zustände, eingefrorene Fits, Konvergenz- und Vergleichsbefunde. Phase 5. |
| 6 | Markov Switching Engine | Regimeabhängige Regression, schätzungszeitgerechte Parameter und getrennte Inferenzmodi. Phase 5. |
| 7 | Unsupervised Regime Discovery Engine | Entwicklungssplits für Clustering, GMM und dimensionale Reduktion, reproduzierbare Zuordnung und Stabilität. Phase 5. |
| 8 | Change Point Detection Engine | Online-Alarme mit Entscheidungstag, Schätzregion und Evidenz. PELT separat für Offline-Diagnosen. MVP-Labor prüft definierte Wechsel, Ausbau Phase 5. |
| 9 | Regime Transition Engine | Beobachtete Übergänge, Stichprobenumfang und Zeitabstand. MVP-Deskription im Bericht, Prognoseausbau Phase 7. |
| 10 | Regime Forecasting Engine | Probabilistische Prognosen gegen Persistenz und historische Häufigkeit, getrennt von Detection und Nowcasting. Phase 7. |
| 11 | Macroeconomic Regime Engine | Versionierte Oracle-Vintages für wirtschaftliche Dimensionen mit eigenem Aktualisierungskalender. Phase 6. |
| 12 | Cross-Asset Regime Engine | Gemeinsame Kalender-/Cutoff-fähige Korrelation, Volatilität und Synchronisation. Versionierter Zustandskontext für Nexus. Phase 6. |
| 13 | Strategy-Regime Intelligence | Bedingte Nettoeffekte, Sharpe, Benchmarkdifferenz, Drawdown, n, Intervalle, Turnover und Exposition. Phase 3–4. |
| 14 | Adaptive Strategy Research Engine | Registrierter A–E-Vergleich aus Baseline, einfacher und statistischer Regel, adaptivem Forschungsarm und Placebo. MVP nur spezifizierte CHR-001-Arme, Ausbau Phase 7. |
| 15 | Regime Confidence & Uncertainty Engine | UNKNOWN/UNCERTAIN, Datenreife und Abdeckung. Bei statistischen Modellen zusätzlich Konfidenz, Uneinigkeit und Kalibrierung. Phase 2, Ausbau Phase 8. |
| 16 | Regime Persistence Engine | Beobachtete Verlaufslängen und zensierte Episoden. Modellbasierte Erwartung nur unter dokumentierter Annahme konstanter Übergänge. Phase 3 und 7. |
| 17 | Regime Drift Engine | Befunde zu Feature-, Concept-, Transition-, Model-, Calibration- und Performance-Drift. Alarme lösen eine Prüfung aus. Phase 8. |
| 18 | Multi-Horizon Regime Engine | Getrennte kurz-, mittel- und langfristige Parametersätze und Diagnose. Phase 7. |
| 19 | Regime Explainability Engine | Merkmale, Schwellen, zulässige Zeit, Modellversion, Unsicherheit und Einschränkungen pro Ausgabe. Phase 2, Ausbau Phase 5. |
| 20 | Regime Scientific Reporting Engine | Reproduzierbarer Bericht mit Protokoll, Daten/Code-IDs, Modell, Ergebnis, Kosten, Unsicherheit, Validierungsstatus und Einschränkungen. Phase 4. |

Das **Synthetic Market Laboratory** in Phase 3 erzeugt eingefrorene Beobachtungen und getrennte Zustandswahrheit. Überschneidungen mit der späteren Aufgabe von Eden werden über versionierte Szenarien und austauschbare Generatoren berücksichtigt. Über alle Module gelten festgeschriebene Inputs, rollenbasierter Zugriff, Versionierung, vollständiges Versuchsregister und replaybare Nachweise. [Synthetisches Labor](10-synthetic-laboratory.md) · [Forschungsintegrität](20-research-integrity.md)

## Technischer Stack

| Bedarf | Auswahl für den Review |
|---|---|
| Zeitreihen und Numerik | Vorhandene Python-3.13-Umgebung mit pandas 3.1.1, NumPy 2.5.4 und SciPy 1.18.1. Rollierende Standardabweichung mit explizitem `ddof`, Mindestfenster und Sessionkalender. [pandas-Referenz](https://pandas.pydata.org/docs/reference/api/pandas.api.typing.Rolling.std.html) |
| Chronologische Validierung | Vorhandene Argos-/Aegis-Pfade. `TimeSeriesSplit` aus installiertem scikit-learn 1.9.1 ist für geordnete gleichmäßig gesampelte Fälle und einen festen Gap geeignet. Gelabelte Handelsintervalle benötigen zusätzliche Prüfung der Freigabe und Überlappung. [scikit-learn-Referenz](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html) |
| Fortgeschrittene Statistik | Bestehendes Gauss-HMM und BOCPD vor externen Optionen prüfen. Statsmodels ist lokal aktuell abwesend. Der Markov-Prediction-Default verwendet geglättete Wahrscheinlichkeiten und erfordert für kausale Inferenz eine explizite Moduswahl und einen rechtzeitig abgeschlossenen Fit. [Statsmodels-Referenz](https://www.statsmodels.org/stable/generated/statsmodels.tsa.regime_switching.markov_regression.MarkovRegression.predict.html) |
| Verträge, Daten und Oberfläche | Python-Datentypen sowie bestehende JSON-/Schema-Muster. Kanonische Objekte in Mnemosyne, umfangreiche Reihen als manifestgebundene Artefakte und eine kleine freigegebene Projektion. MVP nutzt vorhandene lokale UI-/Servermuster und `unittest`. |
| Optionen ab Phase 5 | Polars, PyArrow/Parquet, DuckDB, Pydantic, Plotly, Pytest, hmmlearn, ruptures und arch bleiben Optionen. Die geprüfte virtuelle Umgebung enthält sie derzeit nicht. Ein Ausbau braucht ein passendes Problem, unabhängige Referenzprüfung und belegte Kompatibilität. |

## MVP-Oberfläche und Ausbau

Die MVP-Übersicht zeigt den gewählten Instrument- und Datenstand, die Verlaufsspur, getrennte Regimeachsen, letzte explizite Enthaltung, Modellversion und die freigegebene Evidenz. Im Inspector lassen sich Instrument, Zeit, Modellversion und Horizont auswählen. Der Graph folgt Handelskalender und Informationszeit. Der Nutzer kann zu Eingangsmerkmalen, Schwellen, Fehlergründen und Bericht wechseln. Ein Zustand ohne freigegebene Daten erhält eine verständliche Anzeige für fehlende Berechtigung oder fehlende Evidenz. Ein eingefrorener Fixture-Stand trägt die Markierung `SYNTHETISCH`.

| Bereich | Geplanter Umfang |
|---|---|
| MVP | Overview, Market Inspector, Regime Timeline und Feature Explorer als eine lesende Ansicht. Model Registry, Strategy-Regime Matrix, Synthetic Laboratory, Aegis Validation, Research Archive und System Health erscheinen als Status- oder Berichtsteil. |
| Ausbau | Global Regime Monitor, Statistical Laboratory, Transition Center, Change Point Monitor, Macro Intelligence, Cross-Asset Regimes, Adaptive Research, Forecast Evaluation, Uncertainty Center und Drift Monitor jeweils nach dem fachlichen Meilenstein. |

Abnahmedaten stammen aus Fixture und freigegebenen Projektionen. Die Gestaltung kann den dunklen Argos-Modulstil mit Silber und Eisblau übernehmen. Zustände brauchen zusätzlich Textkennzeichen und zugängliche Tabellen.

## Geplanter Betrieb

Der MVP-Einstieg verarbeitet ein freigegebenes lokales Tagesmanifest nach bestätigter finaler Datenverfügbarkeit je Session. Reihenfolgen sind Datenprüfung, Featurebildung, sequentielle Inferenz und Veröffentlichung freigegebener Projektionen. Fehlende Daten blockieren die betroffene Aussage. Ein Wiederanlauf verwendet dieselbe Identität und ersetzt bereits freigegebene Artefakte nur über eine neue ausdrücklich referenzierte Version. Die API liest veröffentlichte Projektionen.

Später erhält der lokale Tageslauf strukturbruch- und driftbezogene Diagnostik, ein wöchentliches Update die Forschungszusammenfassung und eine monatliche Prüfung die Kalibrierungskennzahlen. Training und Aktivierung bleiben an die registrierten Meilensteine und Prüfentscheidungen gebunden. Die Chronos-Prozesse greifen auf freigegebene Datenadapter und Forschungsrollen zu. Die vorhandenen Paper-Trading-Aufgaben laufen als eigenständige Prozesse.

## Weitere Anschlüsse

Nexus erhält zeitgerechten Cross-Asset-Kontext. Hydra, Psyche und Helios referenzieren freigegebene Regimeversionen in eigenen registrierten Experimenten. Hermes liefert später validierte Kostenszenarien, Cassandra nutzt geprüfte Stresszustände, Atlas kann versionierte Merkmale beisteuern und Eden kann synthetische Szenarien tragen. Diese Übergaben stehen zur Planung mit den jeweiligen Modulen an.
