# Target Architecture

**Vorschlag.** Aegis wird ein lokales Python-Paket in `trading_ki/Aegis/`. Ein Orchestrator öffnet die registrierten Eingaben über schmale Adapter, ruft die bestehenden geprüften Argos-Funktionen auf und speichert strukturierte Evidenz. Python, pandas, NumPy, SciPy und `unittest` bilden den Ausgangspunkt. Fachlogik bleibt als importierbare Funktionen verfügbar. Die geplante lokale CLI und die Autorisierung am bestehenden Orderpfad teilen sich denselben Entscheidungsvertrag. Die Argos-Webintegration ist aus dem Lieferumfang herausgenommen.

Zum Einstieg sind `core/` für Orchestrator, Protokolle und Gates, `adapters/` für Argos und Mnemosyne, `integrity/` für Daten- und Zugriffsschutz sowie `tests/` für Verträge und numerische Fixtures vorgesehen. Rechenverfahren bleiben am gemeinsamen Argos-Kern und erhalten dort versionierte Einstiegspunkte. Referenzrechnung und synthetisches Labor bekommen eigene eng begrenzte Module, damit die Referenzimplementierung fachlich unabhängig bleibt.

```mermaid
flowchart TD
  R[Argos Research] --> M[Mnemosyne: Hypothese und Prüfauftrag]
  M --> O[Aegis Orchestrator]
  I[Firewall: zulässige Datenansicht] --> O
  O --> V[Argos-Prüfbausteine und Aegis-Ergänzungen]
  V --> E[Einzelprüfungen und Reproduktionsbelege]
  E --> D[Deterministische Entscheidung]
  D --> M
  D -->|historisch bestanden| S[Prospektiver Schattenbetrieb]
  S -->|registrierte Beobachtungen| D
  D -->|befristete Freigabe| X[Argos Demo-Ausführung]
  X --> A[Monitoring und Suspendierung]
  A --> M
```

1. Der Orchestrator prüft Schema, Versionen, Vorregistrierung, Datenzweck und Vorgänger. Er speichert auch blockierte, abgebrochene und ungültige Prüfungen. Vorab definierte billige Integritätsprüfungen laufen vor Simulation und Inferenz.
2. Der Adapter übergibt die zum Modus gehörende Datenansicht und isoliert Legacy-Ausgaben. Ausschlaggebend sind rohe Kennzahlen mit Einheiten, validierte Eingaben und explizite Teststatus. Ein Lauf schreibt pro Einzelprüfung Begründung und Evidenz, eine kanonische JSON-Datei und optional einen daraus gerenderten Markdown-Bericht.
3. Nach historischer Prüfung beginnt die prospektive Aufzeichnung ohne Orderausführung. Nach Erreichen des registrierten Beobachtungs- und Informationsumfangs bewertet Aegis die getrennte prospektive Stichprobe. Die Argos-Ausführung prüft anschließend eine gültige Demo-Autorisierung vor jeder neuen oder risikosteigernden Order.
4. Archivierung und Wiederholung verwenden inhaltsadressierte Manifeste. Cache-Schlüssel enthalten Modus, Protokoll-, Daten-, Code- und Methodenversion, Seed und Eingabehash. Holdout-Artefakte bleiben in ihrem Zugriffsbereich. Produktive Wiederholungen nach Veröffentlichung lesen gespeicherte Ergebnisse über den vorgesehenen Zugriffspfad.

## Familien und geplante Anschlüsse

Der erste Ende-zu-Ende-Pfad gilt für regelbasierte Tagesstrategien mit expliziter Basisausführung am nächsten handelbaren Open. Ereignis-, Cross-Asset-, ML- und Intraday-Verfahren können zunächst ihre Resultate mit Herkunft und Geltungsbereich einliefern. Ein Familienadapter benötigt ein separat abgenommenes Protokoll samt eigener Kalibrierung, bevor er Freigaben beeinflusst. [Familienprotokolle](protokolle.md)

Oracle liefert Quellen-, Ereignis- und Versionsmetadaten über seinen bestehenden Vertrag. Prometheus braucht reproduzierbare Replikationsanfragen, Hydra und Psyche registrierte Varianten und Hypothesenverwandtschaft. Chronos liefert zeitgerecht verfügbare Regime, Nexus synchronisierte marktübergreifende Eingaben, Atlas Provenienz alternativer Daten. Hermes speist empirische Kostenannahmen, Helios Portfolioeinschätzungen und Cassandra versionierte Stressszenarien ein. Eden liefert synthetische Laborreihen mit expliziter Herkunft. Aegis trifft die Freigabeentscheidung, Mnemosyne hält die Forschungshistorie. [Schnittstellen](daten-und-schnittstellen.md) · [Oracle-Vertrag](../../../Oracle/docs/oracle/integration.md)

# Component Reuse Matrix

| Kernmodul | Bestehender Baustein | Geplante Übernahme und Ergänzung |
|---|---|---|
| 1 · Data Integrity | `echtdaten.archiv`, `makro_daten.VintageReihe`, Nachrichtenfassungen, Oracle-Zeitstand, Intraday-Kurs- und Splitchecks | Quellenadapter wiederverwenden. Vor Simulation Zeit, Preise, Ausfälle, Kalender, Vintages und Herkunft zentral validieren. |
| 2 · Leakage Detection | `validierung.pruefe_lookahead`, `pruefe_bau`, Dateizugriffsdiagnose | Replay und kausalen Merkmalsneubau übernehmen, Zukunftsmutation und Zeitpunktkette ergänzen. |
| 3 · Temporal Validation | `validierung.walk_forward`, `gewichte_der_testjahre`, horizontbezogene ML-Splits | Fensterlogik wiederverwenden. OOS als durchgehende Ausführung mit festen Fold-Grenzen, Warmup und Labelschutz absichern. |
| 4 · Statistical Significance | `sharpe_test`, `_sharpe_standardfehler`, `vorteil_gegen` | Referenzfälle prüfen, Legacy-Variante deklarieren. Primären Effekt mit geeigneten Intervallen, Inferenz und Power ergänzen. |
| 5 · Multiple Testing & Overfitting | `deflated_sharpe`, `Versuchsbuch`, `VersuchsStand`, `ereignisse.auswertung.holm` | Legacy-Versuche importieren, Referenz und Argos-Hürde berichten. Familien, Abhängigkeit und Vollständigkeit protokollieren. PBO nach dem MVP. |
| 6 · Randomization & Placebo | `zufallstest`, Ereignis-Kontrollmodelle | Rotationsvariante als Referenz behalten. Ausführungsbereinigte, vorregistrierte Timing-Kontrolle ergänzen. |
| 7 · Benchmark Intelligence | `halten_strategie`, `trendkorb.korb_halten`, `benchmark_tabelle`, Referenzstudien | Bestehende Benchmarks und Simulator für die passende Familie auswählen. Gleiche Zeit- und Kapitalbasis absichern. |
| 8 · Parameter Robustness | `parameter_gitter`, Walk-Forward-Cache, `parameter_stabil` | Variantenläufe übernehmen. Lokale Nachbarschaft und wirtschaftliche Sensitivität anhand Entwicklungsdaten messen. |
| 9 · Execution Stress | `KostenModell`, `simuliere`, Intraday-Quotes, `auftragsbuch.deal_kosten` | Durchgehende Spur mit 1× bis 3× modellieren. Kostenquellen und Modellfamilien ausweisen. Verzögerung, Ausfälle und Spreadschocks nur mit geeigneten Daten. |
| 10 · Market Regime Robustness | `modelle.regime`, `strukturbruch`, `drift` | Bestehende Zustandsdiagnostik sichten. Bestätigende, zur Laufzeit verfügbare Labels nach dem Tages-MVP. |
| 11 · Tail Risk & Stress | `kennzahlen`, `monte_carlo_bericht`, `risiko.RisikoManager` | Startkapital, MaxDD, Dauer und Konzentration prüfen. Historische und hypothetische Szenarien, Margin und gemeinsame Schocks nachgelagert. |
| 12 · Monte Carlo & Bootstrap | `_block_stichprobe`, `monte_carlo`, Studien-Bootstraps | Moving Block als Baseline validieren. Stationary- und gemeinsame Resampling-Verfahren nach Eignung versioniert ergänzen. |
| 13 · Independent Verification | Handfälle in `test_validierung`, Reproduktion über Laufzettel | Legacy-Replay beibehalten. Eng begrenzte unabhängige Referenzrechnung für das Tages-MVP mit eigener Signal-, Zeit- und Cash-Logik. |
| 14 · Edge Decay Monitor | `verfall_pruefen`, `paper_trading_mt5.verfall_check`, `schatten_auswerten` | Alarm- und Beobachtungspfade übernehmen. Pro Strategie mit Benchmark und realisierten Kosten bewerten, Alarmrate kalibrieren. |
| 15 · Research Integrity Firewall | `teile_holdout`, `HoldoutTresor`, `regeln.holdout_sperren`, Dateisperre | Historische Öffnungen importieren. Feste Datenbereiche, Transaktionen, Rollen und minimierte Ergebnisfreigabe ergänzen. |

**Offene Entscheidungen.** Bevorzugte Mnemosyne-Speicheranbindung, konkrete Windows-Identitäten für den Validator und der produktive Orderpfad beim späteren Wechsel müssen bestätigt sein. [Datenvertrag](daten-und-schnittstellen.md) · [Zugriffsentwurf](integritaet-und-entscheidungen.md)
