# Point-in-Time-Datenprotokoll

## Zeitachsen

Chronos speichert Zeitzonen-normalisierte UTC-Zeitpunkte mit ISO-8601-Darstellung und die anwendbare Kalender-/Zeitzonenversion. Eine Handelssitzung ist separat als lokales Kalenderdatum codiert. Naive Zeitstempel im Quellenmaterial benötigen eine belegte Zuordnung durch den Adapter. Fehlende Zuordnung ist ein Datenqualitätsfehler.

| Feld | Bedeutung |
|---|---|
| `observation_at` | Fachlicher Beobachtungszeitpunkt, zum Beispiel der Schluss der Instrumentensitzung. Bei Makro kann die Beobachtungsperiode wesentlich früher liegen. |
| `available_at` | Frühester nachgewiesener Nutzungszeitpunkt der konkreten Eingangsversion. Stammt aus belegter Veröffentlichung, dokumentierter konservativer Quellenregel oder nachweisbarem Eingang. |
| `recorded_at` | Tatsächlicher Zeitpunkt, zu dem eine konkrete Quelle, Modellversion oder Inferenz gespeichert wurde. Dient als eigener Auditzeitpunkt. |
| `training_end` | Letzter verwendeter Trainingsbeobachtungszeitpunkt. |
| `fit_cutoff` | Obergrenze für die Verfügbarkeit aller beim Fit verwendeten Beobachtungen und Labels. Transformationsparameter werden aus diesem Datenstand geschätzt. |
| `information_cutoff` | Obergrenze zulässiger Informationen für die historisch simulierte oder tatsächliche Entscheidung. |
| `inferred_at` | Zeitpunkt der nun verfügbaren Inferenz. Historische Replays setzen einen explizit simulierten Zeitpunkt. |
| `tradable_from` | Frühester in der Studie zulässiger simulierter Ausführungszeitpunkt. Für unbrauchbare Studienzustände bleibt er leer. |

Für jede entscheidungsbezogene Inferenz gilt `observation_at <= information_cutoff <= inferred_at`. Jede verwendete Quellversion erfüllt `available_at <= information_cutoff`. Das eingefrorene Modell ist zum Inferenzzeitpunkt wirksam. Die Trainingsdaten enden vor der ersten Anwendung des Modells im Folgetest und `training_end <= fit_cutoff < information_cutoff`. Training, Skalierung, Schwellen, Labelbildung, Imputation und Kalibrierung sehen ausschließlich ihre zugelassenen Folds. Trainingslabels müssen vor dem Fit bekannt und von überlappenden Testlabel-Intervallen gemäß registriertem Purging und Embargo isoliert sein.

Wenn ein Preisfeature den Schluss der Sitzung verwendet, liegt ein möglicher simulierter Trade frühestens an der nächsten passenden Eröffnung nach Verfügbarkeit und Rechenlatenz. Damit gilt `inferred_at < tradable_from`. Bei verspäteter Quelle gilt der nächste tatsächlich erreichbare Termin. Ein Replay darf zur Anzeige historische Entscheidungen von heute aus nachrechnen und benötigt dafür getrennte Angaben für simuliertes `inferred_at` und reales `recorded_at`.

Ein später eingehender Balken darf eine bereits protokollierte Entscheidung nicht rückwirkend verändern. Für den nächsten zulässigen Entscheidungsstichtag liest der Adapter das dann gültige Beobachtungsfenster einschließlich später eingegangener Versionen neu. Eine nachgelieferte ältere Beobachtung ersetzt dabei keinen neueren Entscheidungszustand. Die Auswahl der letzten verfügbaren Version erfolgt je Beobachtungsschlüssel.

## Quellen, Revisionen und Verfügbarkeitsbelege

1. Instrumentidentität, Datenrolle, Schlüssel der Beobachtung, Quelle, Kursbasis, Sitzung, Währung und Version sind vor der Abfrage bekannt. Der Eingangsdatensatz trägt einen Fingerprint des unveränderten Originals und einen des normalisierten Artefakts.
2. Der Adapter wählt je Beobachtungsschlüssel die letzte zum Cutoff verfügbare Version. Bei gleichen Verfügbarkeitszeitpunkten entscheidet eine belegte Versionsreihenfolge. Unauflösbare Widersprüche ergeben einen Qualitätsfehler. Für die Reproduktion wird zusätzlich ein Ledger-Cutoff bzw. ein fixierter Datensatz-Manifestabdruck verwendet. Dieselbe Beobachtung wird nach einer Korrektur mittels zusätzlicher Zeile mit neuem Verfügbarkeitszeitpunkt abgebildet. Der frühere Zustand bleibt referenzierbar.
3. Für Yahoo-/Stooq-Snapshots im lokalen Archiv ist der eigene Abruf der älteste dort direkt belegbare Kenntnisstand. Das historische Kerzendatum beschreibt die Beobachtung. Alt-Historie aus einem späten Snapshot eignet sich als gesondert bezeichnete explorative Approximation, sofern vorab genehmigt. Für einen strikten historischen Replay werden versions- und zeitbelegte Daten oder eine entsprechend begrenzte Vorwärtsbeobachtung benötigt.
4. Für Makrodaten gelten die von Oracle dokumentierte Vintage, Veröffentlichung und `available_at` zusammen mit dem Quellnachweis. Beobachtungsperioden werden nicht als Veröffentlichungsdatum interpretiert. Ein Datum ohne Uhrzeit benötigt konservative, versionierte Verfügbarkeitsregeln. Chronos stützt sich für diese Reihen auf Oracle.
5. Corporate Actions erhalten Ex-Datum und eigene Verfügbarkeit. Rückwirkend bereinigte Providerkurse, Rohpreise und zeitpunktgetreue Anpassungsfaktoren werden als getrennte Preisbasen geführt. Anbieterwechsel und Datenlücken sind qualitätsrelevant. Cross-Asset-Joins verwenden den UTC-Cutoff jeder Eingabe, lokale Sitzungsgrenzen und Staleness, damit ein später schließender Markt keine Information vorzeitig beisteuert.

## Sequenz und Schutzgrenzen

Der spätere Forschungspfad liest die genehmigte Partition über einen Quellenadapter. Er prüft Fingerprints und Eingabezeiten, baut Features aus dem erlaubten Präfix, trainiert und friert die Modellversion auf dem Trainingszeitraum ein und verarbeitet Inferenzsitzungen zeitlich aufsteigend. Ein neuer Trainingsstichtag erzeugt eine neue Version für nachfolgende Entscheidungen. Zustandsmodelle geben `predicted` nur aus früheren Beobachtungen und `filtered` aus bis zum betreffenden Cutoff verfügbaren Beobachtungen aus. Der retrospektive `smoothed`-Modus, falls später ergänzt, erhält einen separaten Forschungszugang und wird in Entscheidungspfaden und Auswertungen historischer Echtzeitinformation abgewiesen.

Chronos erhält während Entwicklung und explorativer Forschung einen partitionierten Read-only-Zugriff. Das bestehende Argos-Holdout-Gate liefert Prinzipien für die einmalige, protokollierte Auswertung. Für die Chronos-Studie muss Aegis einen unabhängigen, vorab registrierten Prüfpfad samt Split, Trainings-/Evaluationsrechten und Ergebnisfreigabe bestätigen. Daten derselben oder einer wesensgleichen Hypothese, welche Variantenentscheidungen bereits beeinflusst haben, zählen zur Exploration. Auf unbekannten oder unzureichend belegten Daten meldet der Pfad die Einschränkung und lässt `tradable_from` leer.

## Future Mutation Tests

Ein Test mit eingefrorenem früherem Cutoff vergleicht Basislauf, Präfixlauf, Suffix-Anfügung und Suffix-Ersetzung. Als Suffix gelten auch später veröffentlichte Korrekturen früherer Beobachtungen, verspätete Makrodaten, spätere Splits, eine später verfügbare Kerze eines anderen Markts und spätere Zielrenditen. Geänderte bzw. fehlende Tage vor dem Cutoff bilden getrennte Tests für zulässige Eingabeänderung. Bei gleicher früherer Eingabe werden Featurewerte, Dtypes, Qualitätsgründe, Modellartefakt und eingefrorene Schwellen, Zustandsausgaben, Zeitfelder und frühere simulierte Exposition verglichen. Laufbezogene Speicherzeitpunkte und Datensatzreferenzen über den Cutoff hinaus werden vom Input-Fingerprint für das geprüfte Präfix unterschieden. Negativkontrollen mit versetzter Labelreihe, Zukunftsnormalisierung, nachträglich revidierter Makroreihe und `smoothed`-Werten müssen den Test zuverlässig auslösen.

Als zusätzliche Grenzfälle dienen vorzeitiger Börsenschluss, Sommerzeitwechsel, Wochenende, unvollständiger Tag, ungültige Zeitzone, ungültiges Versionsintervall, mehrere Korrekturen mit identischer Eingangszeit und ein Cutoff exakt an der Freigabegrenze. Aegis prüft spätere Replays anhand von genehmigten Manifesten und unabhängigen synthetischen Testfällen. Die Datenquellen für einen ununterbrochenen strikten historischen CHR-001-Replay bleiben offen.
