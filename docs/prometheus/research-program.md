# Forschungsprogramm und Einstiegsbibliothek

**Phase-0-Planung.** Themen, Vergleichsdesigns und erwartete Artefakte sind Vorschläge. Der erste Auftrag konzentriert sich auf eine kontrollierbare Nachrechnung. Anschließende Studien werden nach Machbarkeit und dokumentierten Datenrechten priorisiert. [Replikationsspezifikation](replication-specification.md) · [Taxonomie und Datenanforderungen](replication-taxonomy.md)

| ID | Priorität | Programm und prüfbare Frage |
| --- | --- | --- |
| PRO-01 | P0 | Statistische Validierung. Rechnet der zugelassene Benchmark die publizierte DSR für die definierte Eingabe und Rundung korrekt nach? |
| PRO-02 | P0 | Time-Series Momentum. Wie stabil ist der vorab definierte Effekt außerhalb der Originalstichprobe? |
| PRO-03 | P0 | Asset Pricing Factors. Welche Faktorendpunkte lassen sich mit versioniertem öffentlichem Material nachrechnen? |
| PRO-04 | P1 | Mean Reversion. Für welche vorab definierten Horizonte und Marktbedingungen bleibt ein Umkehreffekt messbar? |
| PRO-05 | P1 | Post-Publication Decay. Ändert sich der Effekt zwischen den vorgesehenen Zeitfenstern? |
| PRO-06 | P1 | Cross-Asset Momentum. Bleiben die dokumentierten Marktbeziehungen bei anderen Anlageklassen stabil? |
| PRO-07 | P1 | Behavioral Finance. Verbessern definierte Reaktions- oder Aufmerksamkeitsmaße die Vorhersage auf einem unabhängigen Sample? |
| PRO-08 | P1 | Economic Regimes. Variiert der Effekt über vorab festgelegte Regime mit zeitgerecht verfügbaren Klassifizierungen? |
| PRO-09 | P0 | Transaction Costs. Bei welchen tatsächlich modellierten Ausführungskosten verschwindet ein dokumentierter Bruttoeffekt? |
| PRO-10 | P2 | Machine Learning. Liefert das komplexere Modell einen messbaren Vorteil gegenüber einer vorher festgelegten einfachen Referenz? |
| PRO-11 | P2 | Alternative Data. Bringt ein rechtlich und zeitlich nutzbarer Datensatz zusätzliche Vorhersageinformation? |
| PRO-12 | P2 | Portfolio Construction. Wie sensitiv ist der publizierte Effekt gegenüber regelbasierten Gewichtungen und realistischen Nebenbedingungen? |

## Erste Bibliothek

| Werk | Verwendung im Plan |
| --- | --- |
| Hou, Xue und Zhang, *Replicating Anomalies* (2020) | 65 % von 452 Anomalien verfehlten unter den berichteten Bedingungen die einzelne Schwelle von \|t\| = 1,96. Der NBER-Working-Paper-Eintrag nennt 447 Variablen und wird als andere Fassung behandelt. [Zeitschriftenfassung](https://doi.org/10.1093/rfs/hhy131) · [Working Paper](https://www.nber.org/papers/w23394) |
| Jensen, Kelly und Pedersen, *Is There a Replication Crisis in Finance?* (2023) | Alternative Evidenz mit abweichenden Methoden, Datendesigns und einer bayesianischen Modellierung. [Zeitschriftenfassung](https://doi.org/10.1111/jofi.13249) · [Autorenrepository](https://github.com/bkelly-lab/ReplicationCrisis) |
| McLean und Pontiff, *Does Academic Research Destroy Stock Return Predictability?* (2016) | Grundlage zur Unterscheidung von Nachstichproben- und Nachpublikationsfenstern. [Zeitschriftenfassung](https://doi.org/10.1111/jofi.12365) |
| Bailey und López de Prado, *The Deflated Sharpe Ratio* (2014) | Zahlenbeispiel für begrenzten, kontrollierten Pilot. [Zeitschriftenfassung](https://doi.org/10.3905/jpm.2014.40.5.094) · [Autorenfassung](https://davidhbailey.com/dhbpapers/deflated-sharpe.pdf) |
| National Academies, *Reproducibility and Replicability in Science* (2019) | Begriffe, Dokumentationsanforderungen und Einordnung einzelner Replikationsergebnisse. [Methodikkapitel](https://www.nationalacademies.org/read/25303/chapter/3) |
| Chen und Zimmermann, *Open Source Cross-Sectional Asset Pricing* | Autorendaten und Forschungscode nach Release, Hash und Lizenz prüfen. Aggregierte Faktoren sind für statistische Tests als eigene Datengattung zu behandeln. [Zeitschriftenfassung](https://doi.org/10.1561/104.00000112) · [Fed Working Paper](https://www.federalreserve.gov/econres/feds/open-source-cross-sectional-asset-pricing.htm) · [Datenprojekt](https://www.openassetpricing.com/) |

## Widersprüche und zeitliche Übertragbarkeit

Bei Hou/Xue/Zhang und Jensen/Kelly/Pedersen sind Unterschiede in Datenlieferant und -bereinigung, Zeitraum, Universum, Gewichtung, statistischer Methode, Risikobereinigung, Kosten und Auswahl der getesteten Varianten zu dokumentieren. Eine gemeinsame Vergleichstabelle hält vergleichbare Endpunkte und Unsicherheiten fest. Ein Folgetest fixiert eine Dimension und variiert gezielt eine andere, etwa Gewichtung oder Einbezug kleiner Firmen. Zitate werden anhand der Passage als Unterstützung, Kritik, Erwähnung oder Methodentransfer typisiert. Die offene Frage, der Befund pro Fassung und die geplante Klärung werden mit Mnemosyne verknüpft.

Für Verfallsanalysen die ursprüngliche Stichprobe, die Zeit zwischen Stichprobenende und nachgewiesener erster einschlägiger Veröffentlichung, die Zeit danach und eine prospektive Beobachtung getrennt ausweisen. Zeitpunkte für Working Paper und Zeitschrift speichern. Publikationsdatum, Sensitivitätsfenster, Marktregime, Abdeckung, Revisionen, Kosten und Selektionsregeln festschreiben. Änderungen nach Publikation sind mit mehreren möglichen Erklärungen vereinbar. Der Bericht hält die unterscheidbaren Tests und ungelösten Ursachen fest.

## Hypothesen und Meta-Forschung

Kandidaten können aus Erweiterung, Widerspruch, Kombination, bekanntem Limit, zeitlicher oder marktübergreifender Übertragbarkeit, Mechanismus-Isolation oder Kostenanpassung entstehen. Ein Vorschlag enthält Vorarbeiten, Gegenbefunde, genaue Frage, Endpunkt, Datenanforderung und mögliche Widerlegung. Mnemosyne dient zur Suche ähnlicher registrierter Fragen und früherer Resultate. Neue Fragen beginnen als unbestätigt.

Der spätere Meta-Test vergleicht konventionelle und Prometheus-gestützte Recherche auf vorab zugeteilten, vergleichbaren Aufgaben und unter gleichen Zeit- und Datenbudgets. Unabhängige Reviewer bewerten möglichst ohne Kenntnis der Gruppenzuordnung. Gemessen werden Hypothesenqualität, Implementierungsgenauigkeit, Anteil ungültiger Experimente, Zeit bis zur auswertbaren Untersuchung, neue überprüfbare Befunde und Stabilität in unabhängigen Prüfungen. Zuteilung, Endpunkte und Kriterien werden vor Beginn registriert.
