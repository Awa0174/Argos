# Replikationstaxonomie

**Vorschlag.** Jeder Forschungsauftrag bekommt genau einen primären Typ. Zusätzliche Phasen innerhalb eines Programms erhalten eigene Protokolle und Typen. Die National Academies unterscheiden Reproduzierbarkeit mit ursprünglichen Inputs und Methoden von Replikation mit neuen Daten. Die sechs Kategorien unten sind Prometheus-Arbeitskategorien. [National Academies, Kapitel 3](https://www.nationalacademies.org/read/25303/chapter/3)

| Typ | Mindestnachweis | Beispiel |
| --- | --- | --- |
| `computational_reproduction` | Ursprünglicher Code, identifizierte Originaldaten, ursprüngliche Methode, nachvollziehbare Umgebung und definierte Vergleichstoleranz | Originalskript auf dem archivierten und lizenzierten Originalsnapshot wiederholen |
| `independent_reimplementation` | Dieselben spezifizierten Eingaben und dieselbe Methode, eigenständig geprüfte Implementierung | Publiziertes DSR-Zahlenbeispiel aus den publizierten Eingaben nachrechnen |
| `empirical_replication` | Gleiche Forschungsfrage, geeignete unabhängige Stichprobe und dokumentierte Vergleichbarkeit | Effekt auf separat erhobenen Daten unter demselben Design prüfen |
| `conceptual_replication` | Gleicher theoretischer Mechanismus, begründete Änderung des Designs mit eigenem Endpunkt | Trendmechanismus auf einem Ersatzuniversum mit angepasster Methodik testen |
| `extended_replication` | Definierte zusätzliche Märkte, Zeiträume oder Instrumente, Originalvergleich separat | Replizierte Methode auf vorab definierte weitere Märkte anwenden |
| `practical_adaptation` | Vertrag über Instrumente, Datenverfügbarkeit, Orderzeitpunkt, Kosten, Liquidität, Benchmark und Risikogrenzen | Eine Faktorhypothese mit tatsächlich handelbaren Instrumenten im Argos-Backtester simulieren |

## Machbarkeit und Einordnung

Für jede erforderliche Eingabe dokumentiert die verantwortliche Person `available`, `partial`, `unavailable` oder `unknown`, dazu eine Fundstelle, erwartete Version, Zugriffsrechte, Reproduzierbarkeit und Folgen einer Abweichung. Das umfasst Code, Variablen, Stichprobe, Datenhistorie und Vintages, Bereinigung, Modellparameter, Ressourcen und Kosten. Entscheidungen sind `feasible`, `needs_review` und `blocked`. Eine fehlende benötigte Originaldefinition blockiert das vorgesehene Design. Ein angepasstes Design braucht eine eigene geprüfte Spezifikation und zutreffende Klassifizierung.

| Datenanforderung | Möglicher Vertrag und Nachweis |
| --- | --- |
| Historische Marktpreise | Argos-Datensatzmanifest mit Kalender, Zeitzone, Instrumentabbildung, Adjustierung, Abdeckung und Hash |
| Makro- und Unternehmensdaten | Oracle/FRED/ALFRED oder SEC EDGAR nach Quellenreview, mit Veröffentlichungszeit und Vintage |
| Akademische Renditen | Kenneth French Data Library oder Open Source Asset Pricing mit Datei, Lizenz, Versionsdatum, Frequenz und Portfolio-Konstruktion |
| Alternative Daten, Handelskosten, Regime | Atlas, Hermes und Chronos sind mögliche spätere Integrationen. Verfügbare Ausweichdaten erhalten jeweils Provenienz und Abweichungsmarker. |

Faktor-Renditeserien erlauben statistische Rekonstruktionen auf Portfolioebene. Praktische Adaptation setzt zusätzlich die zeitgerechten Einzeltitel-, Preis- und Ausführungsdaten voraus. Kein Schluss auf Profitabilität allein aus einem numerischen Match, einer empirischen Abweichung oder einem positiven Signifikanztest. Der Ergebnisbericht nennt Daten, Effektunsicherheit, Kostenbehandlung und Geltungsbereich.
