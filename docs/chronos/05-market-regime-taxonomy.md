# Taxonomie der Marktregime

## Mehrdimensionaler Zustand

Ein Zustand wird je Instrument, Beobachtungszeitpunkt, Horizont und Modellversion gespeichert. Trend, Volatilität und optionale Dimensionen werden unabhängig erfasst. Eine steigende Tendenz kann mit hoher Volatilität und geringer Liquidität zusammenfallen. Der Zustand hält Rohwert und Klasse je Dimension, Datenqualität und Begründung. Ein vollständiger Datensatz kann für einzelne Dimensionen `UNKNOWN` enthalten. Ökonomische Beschreibungen werden aus dokumentierten Evidenzen abgeleitet und mit einer eigenen Taxonomieversion gespeichert.

| Dimension | Stabile Zustands-IDs | Vorgeschlagene Bedeutung |
|---|---|---|
| Trendrichtung | `UP`, `DOWN`, `SIDEWAYS` | Vorzeichen des Abstands zum gleitenden Mittel bei ausreichender Trendstärke. Bei schwacher Evidenz der Regel für gerichtete Bewegung ist `SIDEWAYS` ein gültiger Zustand. |
| Trendstärke | Kontinuierlich 0 bis 1 | Kausale Trendeffizienz. Region `STRONG` nach registrierter Schwelle ergänzbar. |
| Volatilität | `LOW_VOLATILITY`, `MEDIUM_VOLATILITY`, `HIGH_VOLATILITY` | Klassifiziert die realisierte Volatilität relativ zu den eingefrorenen Schwellen der gültigen Trainingsperiode. |
| Liquidität | `LOW`, `NORMAL`, `HIGH` | Spätere Dimension mit quellenspezifischer Spread- oder Volumenevidenz. |
| Marktstress | `NORMAL`, `ELEVATED`, `HIGH` | Spätere regelbasierte Kombination gültiger Risiko- und Liquiditätsmerkmale. |
| Korrelation | `LOW`, `NORMAL`, `HIGH` und kontinuierliche Stärke | Spätere marktübergreifende Dimension auf definiertem Universum und Zeitfenster. |
| Makro | Achsen für Wachstum, Inflation, Geldpolitik, Kredit, Arbeit und Zinskurve | Separater Oracle-gestützter Horizont mit eigener Aktualisierungsfrequenz und Datenversion. |
| Persistenz | Zusammenhängende beobachtete Sitzungen, Modellverweildauer | Bei Lücken als zensiert dokumentieren. Übergänge verwenden zusammenhängende gültige Beobachtungen. |
| Unsicherheit | `KNOWN`, `UNKNOWN`, `UNCERTAIN` | Qualitäts- und Evidenzstatus pro Dimension. Die Gründe bleiben maschinenlesbar. |

## Regelbasierte Referenz für das MVP

- **Trend** verwendet als Vorschlag `sma_distance_100d` und `trend_efficiency_50d`. Bei `efficiency >= 0.25` und Abstand größer bzw. kleiner null gilt `UP` bzw. `DOWN`. Bei gültigen Daten und schwächerer Effizienz oder Abstand null gilt `SIDEWAYS`.
- **Volatilität** verwendet für den CHR-001-Entwurf `realized_volatility_20d` mit pro Fold eingefrorenen Trainingsquantilen q25 und q75. Bei strikt geordneten Schwellen gilt `LOW_VOLATILITY` für `x < q25`, `MEDIUM_VOLATILITY` für `q25 <= x <= q75` und `HIGH_VOLATILITY` für `x > q75`. Gleiche Schwellen und ein wegen unzureichender Trainingsabdeckung fehlender Fit ergeben `UNKNOWN` mit eigenem Grund. Der vorhandene Rangklassifikator mit wachsender Historie bildet bei Bedarf einen separaten transparenten Vergleich. [Statistische Modellspezifikation](06-statistical-models.md)
- **Mehrere Horizonte** werden separat versioniert und angezeigt. Ein langfristiger Aufwärtstrend kann bei gleichzeitigem kurzfristigem Abwärtstrend bestehen. Die Langfristachsen und Pseudo-Wahrscheinlichkeiten einer deterministischen Regel sind für das MVP entbehrlich.

## Statistische Zustände und Enthaltung

Latente Zustände erhalten modellversionsspezifische IDs wie `STATE_0`. Eine feste Zuordnung über mehrere Modellversionen erfordert einen vorab definierten Vergleich der Trainingsprofile. Überschneidende Profile oder instabile Zuordnungen bleiben sichtbar. Ein späteres HMM liefert einen Wahrscheinlichkeitsvektor je Inferenzmodus. Kalibrierung, feste Evidenzschwellen und Kennzeichnung von `predicted`, `filtered` und `smoothed` gehören zur Modellversion. Erzwungenes Argmax entfällt bei schwacher Evidenz.

`UNKNOWN` gilt bei Warm-up, fehlender oder veralteter Eingabe, unbrauchbarem Modell, offener Datenverfügbarkeit oder anderen harten Qualitätsfehlern. `UNCERTAIN` gilt bei gültiger Eingabe und unzureichender Modellzuordnung, etwa einer zu kleinen Posterior-Marge oder nach registriertem Uneinigkeitskriterium. Eine deterministische Regel berichtet das ausgelöste Kriterium und seinen Abstand zur Schwelle. Ein Schwellenabstand trägt keine Wahrscheinlichkeitsbedeutung. Eine unbrauchbare Studiendimension erhält kein `tradable_from`. Fehlende optionale Dimensionen werden pro Dimension geführt und schließen eine ansonsten geeignete Studienachse erst aus, wenn die registrierte Hypothese sie voraussetzt.

Die Klassengrenzen sind Planungswerte. Aegis prüft sie auf vorab definierte Stabilität, Abdeckung, Umschalthäufigkeit und konsistente Bedeutung. Die Hypothese, dass eine bestimmte Klasse Zusatznutzen liefert, braucht eine von der Klassendefinition unabhängige Prüfung.
