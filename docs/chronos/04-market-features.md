# Spezifikation der Marktmerkmale

## Bestätigter Ausgangspunkt

Argos stellt tägliche OHLCV-Tabellen, einen Feature-Katalog und rückwärtsgerichtete Preismerkmale bereit. `preis_merkmale()` liefert unter anderem annualisierte 20-Sitzungs-Volatilität, logarithmische Renditen und Effizienz. Das [Audit der Daten und des Argos-Kerns](evidence/data-core.md) dokumentiert die vorhandenen Quellen und zwei reproduzierte Ganzreihen-Abhängigkeiten in optionalen Feature-Zweigen. Die Wiederverwendung erfolgt auf Ebene verifizierter, semantisch passender Teilberechnungen und über einen zeitbewussten Adapter.

## Vorgeschlagenes MVP-Profil für Tagesdaten

Alle Fenster zählen reguläre Sitzungen des versionierten Instrumentenkalenders. `P_t` bezeichnet den für Sitzung `t` gewählten Schlusskurs in der registrierten Preisbasis. Features nutzen gültige, abgeschlossene Beobachtungen aus dem [Point-in-Time-Protokoll](07-point-in-time-data.md). Der Kurs zur simulierten Ausführung folgt einer separaten Preis- und Kostenkonvention.

| Feature-ID | Definition | Einheit und Voraussetzung |
|---|---|---|
| `log_return_1d` | `ln(P_t / P_(t-1))` | Dezimalzahl. Zwei aufeinanderfolgende Sitzungen mit positiven, endlichen Preisen. |
| `realized_volatility_20d` | Stichprobenstandardabweichung (`ddof=1`) der letzten 20 Logrenditen mal `sqrt(periods_per_year)` | Annualisierte Dezimalzahl. 21 lückenlose Preise. Für die US-ETF-Studie CHR-001 ist `periods_per_year=252` vorgeschlagen. |
| `log_momentum_20d` | `ln(P_t / P_(t-20))` | Dezimalzahl. 21 lückenlose Preise, Vorzeichen zeigt Richtung. |
| `sma_distance_100d` | `P_t / mean(P_(t-99), …, P_t) - 1` | Dezimalzahl. 100 lückenlose Preise. Rohabstand mit eigener Version, da die gleichnamigen Argos-Merkmale zusätzlich nach Volatilität skaliert sind. |
| `trend_efficiency_50d` | `abs(P_t - P_(t-50)) / sum(abs(P_i - P_(i-1)), i=t-49…t)` | Bereich 0 bis 1. 51 lückenlose Preise. Bei konstanten Preisen greift die vorab dokumentierte Konvention `0`, weil keine gerichtete Bewegung vorliegt. |

Die vorgeschlagenen Trendfenster 100 und 50 orientieren sich an der vorhandenen Argos-Trendregel. Änderungen an Formel, Fenster, Datenbasis, Kalender, Rundung, Nullkonvention oder Datenanforderungen erzeugen eine neue Feature-Version. Die Volatilität bleibt in natürlichen Einheiten. Die Studie schätzt Quantilschwellen je Trainingsfenster. Eine Anzeige als Perzentil referenziert die Trainingsverteilung der Modellversion und hält diese im folgenden Inferenzfenster fest.

## Schnittstelle und Provenienz

Eine `FeatureDefinition` enthält `feature_id`, `feature_version`, Formel-ID und Parameter, Formelfingerprint, Einheit, benötigte Eingangsfelder, Warm-up, Kalender-/Zeitzonenregeln, Preisbasis, Qualitätsregeln und zulässige Frequenzen. Ein unveränderlicher `FeatureSnapshot` referenziert `instrument_id`, Sitzung, `observation_at`, `available_at`, `information_cutoff`, Feature-Set-Version, Datenversions-IDs, Transformationsversion, Build-Status sowie Eingabe- und Inhaltsfingerprints. Eine stabile Instrumentidentität enthält Quelle, Handelssymbol und Symbolhistorie, Preis-/Währungseinheit, Zeitzone, Handelskalender und eine Rolle als Instrument, Marktindikator oder Referenzreihe.

Pro Wert sind `value`, Qualität und ein Grund im Fehlerfall erforderlich. Vorgeschlagene Gründe sind `WARMUP`, `MISSING`, `GAP`, `STALE`, `NON_FINITE`, `INVALID_PRICE`, `AVAILABILITY_UNVERIFIED` und `SOURCE_MISMATCH`. Fehlende Werte bleiben leer. Ein geschlossener Feiertag gilt kalenderkonform, eine fehlende Beobachtung in einer erwarteten Sitzung gilt als Lücke. Volatilität null bei konstanten gültigen Preisen ist ein gemessener Wert. Stale und unbekannte Werte werden über Qualität transportiert. Es gibt keine automatische Fortschreibung von Kursen über fehlende Sitzungen. Bei Quellwechseln gelten neue Segment-ID und dokumentierter Warm-up, sofern die Übereinstimmung der Preisbasis nicht belegt ist.

## Erweiterte Dimensionen

| Dimension | Spätere Kandidaten | Vorbedingung |
|---|---|---|
| Volatilität | ATR, EWMA, implizite Volatilität, schnelle und langsame Volatilität | Konsistente OHLC- bzw. Indikatorbasis. EWMA-Initialisierung und Zerfall versionieren. |
| Liquidität | Relativer Bid-Ask-Spread, echtes Handelsvolumen, Tickvolumen als eigener Proxy | Quellenbedeutung und Einheit dokumentieren. Handelsvolumen und Tickzählung sind verschiedene Merkmale. |
| Risiko und Stress | Rollierender Drawdown, Downside-Volatilität, Stresskomponenten | Horizont, Zielrendite und Gewichtung vorab festlegen. Jede fehlende Stresskomponente transparent behandeln. |
| Abhängigkeiten | Rollierende Korrelation, Synchronität, Divergenz | Gemeinsame zulässige Beobachtungen an UTC-Cutoff ausrichten und Mindestzahl gepaarter Sitzungen registrieren. |
| Marktstruktur | Marktbreite, relative Stärke | Historisch gültige Universumszugehörigkeit, Währungen und Corporate Actions nachweisen. |
| Makro | Zinsstruktur, Inflation, Arbeitsmarkt und Kreditspreads | Versionierte Oracle-Daten mit belegtem `available_at`, Vintages und Serienfrequenz. |
| Dynamik | Zeitliche Änderungen von Featurewerten und per Training fixierte Perzentile | Kausaler Lag sowie eingefrorene Referenzdaten und Transformationen. |

## Prüfkriterien und offene Punkte

Formeltests umfassen konstante Reihen, einen einzigen Sprung, Kalenderlücken, zwei Anbieterstände, Splits, nicht positive Preise und reproduzierbare Warm-ups. Ein Paritätstest vergleicht wiederverwendete Argos-Rechenpfade im identischen, sauberen Tagesfenster. Ein Future Mutation Test tauscht ausschließlich den nach dem Cutoff verfügbaren Teil aus und vergleicht Werte, Spalten, Qualitätsgründe und Provenienz des früheren Feature-Snapshots. Offen sind die freigegebene Preisbasis für CHR-001, der Datenanbieter mit ausreichendem Verfügbarkeitsnachweis sowie die endgültige Kalenderfreigabe. Die vorgeschlagenen Formeln liefern überprüfbare Messgrößen. Ihre wirtschaftliche Aussagekraft bleibt Gegenstand von CHR-001 und anschließender Validierung.
