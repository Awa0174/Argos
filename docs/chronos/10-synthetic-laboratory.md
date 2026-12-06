# Synthetic Market Laboratory

## Datengenerator und Vertragsgrenze

Der Entwurf verwendet einen versionierten, deterministischen Generator auf einem expliziten synthetischen Sitzungskalender. Kernprozess `rₜ = μₛ + σₛ εₜ`, `Pₜ = Pₜ₋₁ exp(rₜ)`, `P₀ = 100`, standardnormaler Schock `εₜ`. Für mehrere Instrumente erzeugt eine positiv definite Korrelationsmatrix gemeinsame Schocks. Ein unabhängiger Overnight-Schock mit registrierter Varianz teilt die Gesamtrendite in Opening Gap und Intraday-Rendite. Open und Close bleiben positiv, High und Low begrenzen beide Kurse, sofern der jeweilige Referenzfall sie benötigt. Synthetische Nutzung und Generatorversion stehen im Datenmanifest. Das Aegis-Fixture ist ein Referenzfall für Integration und Nullkalibrierung mit festen Seeds. Der Chronos-Generator ergänzt bekannte Zustandswechsel und Verfügbarkeitsfehler. [Aegis-Labor](../../Aegis/lab.py)

Die Marktdatei enthält Kurse und beobachtbare Zeitstempel. Ein getrenntes Wahrheitsartefakt enthält Zustand pro Sitzung, Mittelwerte, Varianzen, Korrelationen, Wechselpunkte und Korruptionen. Der Bewertungsprozess liest beide Artefakte. Fit und Online-Inferenz erhalten ausschließlich die freigegebenen Marktdaten. Manifest, Kalender, Generatorparameter, Teilseeds und Payload-Digests machen jede Instanz reproduzierbar.

## Szenariokatalog

Vorgeschlagene Laborkonfiguration für die erste Kalibrierung. Je Replikation 1.512 Sitzungen, Grundzustand mit `μ = 0`, `σ = 1 %` täglich, Wechselzeitpunkt `t = 756` sofern angegeben. `P` bezeichnet eine zeilenstochastische Übergangsmatrix. Der MVP umfasst die Szenarien 01, 03, 08, 09, 10 und 11 sowie einen manuellen kleinen Referenzfall. Die übrigen Szenarien testen nachgelagerte Modelle.

| ID | Eingriff | Vorab definierte Wahrheit bzw. Prüfung |
| --- | --- | --- |
| CH-LAB-01 | Stationärer Grundzustand, zweiter vorab getrennter Nullfall mit stabiler serieller Abhängigkeit `φ = 0,25` | Kein struktureller Wechsel. Gezählt werden strukturelle Alarme. Normale Schwellenüberschreitungen einer deskriptiven Volatilitätsklassifikation werden separat ausgewiesen. |
| CH-LAB-02 | `μ` ab Wechsel auf `−0,25 %` pro Tag | Zeitpunkt und Richtung des Mittelwertsprungs |
| CH-LAB-03 | `σ` bei Wechsel von `1 %` auf `2 %`, separater Fall `1 %` auf `1,25 %` | Zeitpunkt und Stärke des Volatilitätssprungs. Erkennung der stärkeren Alternative als MVP-Referenzfall. |
| CH-LAB-04 | `σ` über 60 Sitzungen linear von `1 %` auf `2 %` | Beginn, Mitte und Ende der Rampe. Verzögerung relativ zu deren Beginn separat ausweisen. |
| CH-LAB-05 | Zwei Zustände mit `σ = 1 %` bzw. `2 %`, `Pᵢᵢ = 0,85` | Tatsächlich gezogene Wechsel- und Episodenlängen |
| CH-LAB-06 | Krise über 15 Sitzungen mit `μ = −0,75 %`, `σ = 4 %`, Beginn per Seed zwischen Sitzungen 650 und 950 | Auftreten, verpasste Krise, Übergang nach Ende |
| CH-LAB-07 | Zwei Märkte, Korrelation ab Wechsel `0,10 → 0,80`, jeweils `σ = 1 %` | Korrelationsbruch bei unveränderten Einzelvarianzen |
| CH-LAB-08 | Einzelne vorregistrierte Innovation von `±8σ` | Ereignis als Ausreißer. Alarm und Wiederberuhigung getrennt von echtem Sprung bewerten. |
| CH-LAB-09 | Ab Wechsel drei aufeinanderfolgende Sitzungen mit fehlenden Beobachtungen | `UNKNOWN` mit Lückengrund und erneute Klassifizierung nach genügend vollständig beobachteten Sitzungen |
| CH-LAB-10 | Falsche Reihenfolge, doppelte Sitzung und verspätete Veröffentlichung als getrennte Versionen | Parser weist unauflösbare Widersprüche zurück. Replay berücksichtigt die wirksame Verfügbarkeit. |
| CH-LAB-11 | Neuartiger Zustand ab Wechsel mit `σ = 5 %`, separater dreidimensionaler Fall mit unbekannter Merkmalskombination | Quote akzeptierter falscher Zuordnungen und Quote korrekt ausgewiesener Unsicherheit. Referenzregel darf extreme gültige Werte als hohe Volatilität beschreiben. Erkennung einer unbekannten Verteilung benötigt ein separat validiertes Verfahren. |
| CH-LAB-12 | Zwei Zustände wie 05, `Pᵢᵢ` ab Wechsel von `0,97` auf `0,85` | Änderung der Dynamik, bekannte Parameterversion und simulierte tatsächliche Übergänge |

## Kalibrierung und Kennzahlen

Mindestens drei getrennte Seed-Sätze planen. Beispiele dienen der Entwicklung, Kalibrierungsseeds dienen der Schwellenwahl und Bewertungsseeds werden vor Auswertung eingefroren. Vorschlag sind je 100 Kalibrierungs- und 200 Bewertungsreplikationen pro Kernfall. `numpy.random.SeedSequence` bzw. eine versionierte stabile Teilseed-Ableitung hält unabhängige Zwecke und Indizes auseinander. Algorithmen erhalten in einem Vergleich dieselben Pfade. Auswertung und Bericht enthalten Replikationszahl, Fehlversuche, Seed-Manifest, Generatorversion und Laufzeit.

- **Falschalarme.** Strukturelle Alarme je 1.000 auswertbare Sitzungen und Anteil der Nullreplikationen mit mindestens einem Alarm. Bei simulierten tatsächlichen Wechseln werden Alarme außerhalb der geplanten Zuordnungsfenster gesondert berechnet.
- **Erkennungsverzögerung.** Der erste noch unzugeordnete passende Alarm innerhalb von 40 Sitzungen ab Wechsel zählt als Treffer. Verzögerung in Handelssitzungen ab Ereignis sowie ab erster Verfügbarkeit berichten. Episoden ohne Treffer als verpasst oder bei zu kurzem Beobachtungsfenster als rechtszensiert zählen. Zusätzlich Median und Quantile für Treffer, Anteil der verpassten Ereignisse sowie Streuung über Replikationen.
- **Fehlzustände und Stabilität.** Zustandsabdeckung, `UNKNOWN` und `UNCERTAIN` je Grund, Zustandswechsel pro 100 Sitzungen, Episodendauern, Verwechslungs- und Übergangsmatrix bei registrierter Zuordnung. Für laborspezifische Anforderungen an die Volatilitätsregel wird eine anhaltende Überschreitung über drei gültige Sitzungen als separates Alarmereignis mit Auslösezeit an der dritten Sitzung gemessen. Die Alarmauswertung verändert die ausgewiesenen Tageszustände nicht.
- **Kalibrierung.** Brier Score, Log Loss und Reliability-Diagramm für probabilistische Verfahren mit bekannter synthetischer Zielklasse. Abdeckung und Fehlklassifikation bei Enthaltungen zusammen berichten. Unsicherheit wird über unabhängige Replikationen, bei Bedarf gepaart pro identischem Pfad, ausgewiesen.

Der Bericht speichert die vorab festgelegten Grenzwerte sowie gegebenenfalls das Prüfergebnis `inconclusive` bei knapper Zahl verwertbarer Replikationen. Die konkreten Abnahmewerte für Fehlalarm, Verzögerung und Mindesttrefferquote bestimmen Aegis und Forschungsreview nach Kalibrierung auf getrennten Seeds. Synthetische Experimente belegen Funktionsweise und Aussagekraft unter ihren Generatorannahmen. [Regime-Validierungsprotokoll](09-regime-validation.md)
