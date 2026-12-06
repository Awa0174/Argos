# Richtlinie zur Forschungsintegrität

**Phase 0 · Entwurf.** Prometheus dokumentiert die Herkunft wissenschaftlicher Aussagen, schützt die Trennung von Entwicklung und Bestätigung und führt Ergebnisse mit ihren Einschränkungen in Mnemosyne zusammen.

## Evidenz und Zugriffsrechte

- Aussagen von Autoren, geprüfte Extraktionen, Resultate registrierter Argos-Läufe und unabhängige Aegis-Nachweise führen jeweils den eigenen Status, die exakten Referenzen und den Geltungsbereich.
- Fachliche Behauptungen erhalten eine prüfbare Quelle und Fundstelle. Unbekannte Lizenz, Begutachtungsstatus, Datenverfügbarkeit und Modellannahme bleiben als unbekannt sichtbar. Zitationen, Publikationsversionen und Quellenänderungen werden gegen das Register geprüft.
- Preprint, Working Paper und Journalfassung eines Werks zählen gemeinsam als ein Werk. Eine Zitation bekommt nur bei belegtem Kontext eine Evidenzbeziehung. Datenüberlappung, gemeinsame Quelle und Autorenschaft werden als mögliche Abhängigkeiten ausgewiesen.
- Die Lizenzprüfung hält Quelle, Version, Prüfdatum, Rechteinhaber oder Repositorium, Nutzungsbedingungen und zulässigen Zweck fest. Speicherung, Verarbeitung, Weitergabe und Veröffentlichung werden je Artefakt geprüft. Abonnements und institutionelle Datensätze brauchen eine separate Autorisierung.
- Externe Texte und Code sind nicht vertrauenswürdige Eingaben. Ein optionaler KI-Provider sieht nur ausdrücklich zugelassene Inhalte und Referenzen. Modellvorschläge werden als solche protokolliert, an vorhandene Quellen gebunden und vor Übernahme fachlich überprüft. Rollen derselben Modellverarbeitung zählen als ein Vorschlag. [Sicherheitsmodell für Forschungscode](research-code-security-model.md).

## Präregistrierung und Ausführung

Bestätigende Untersuchungen benötigen vor ihrer Ausführung einen festgehaltenen Mnemosyne-Stand für Hypothese, primären Endpunkt, Datenversionen und zulässige Zeitfenster, Analysemethode, Ausschlussregeln, Vergleich, Erfolgskriterien, Kostenmodell und Aegis-Prüfplan. Änderungen folgen der versionierten Registrierung. Eine nach Auswertung vorgenommene Designänderung wird als explorativ sichtbar und braucht für eine erneute Bestätigung ein neues vorab registriertes Design mit unabhängigen Daten.

Zugriff auf geschützte Holdouts und Freigabe ihrer zulässigen Zusammenfassungen bleiben bei autorisierten Aegis-/Mnemosyne-Pfaden. Prometheus verarbeitet ausschließlich genehmigte Daten und belegte Verweise. Protokoll und Lauf enthalten die genaue Daten-, Code- und Konfigurationsversion, Zeitzone, Laufumgebung, Seeds, Versuchsstatus und Prüfentscheidungen. Die Argos-Ausführung ist auf Forschung beschränkt. Orderausführung und Strategiefreigaben sind außerhalb des Prometheus-Aufgabenbereichs.

## Berichte und Umgang mit Korrekturen

Ein wissenschaftlicher Bericht enthält die exakte Quellenfassung und den Claim, Untersuchungsart, Daten und Unterschiede zur Studie, Stichprobengröße, Effektgröße und Unsicherheit, Benchmark, Kosten, Abweichungen sowie einen Bericht über Aegis-Prüfungen oder deren Ausstand. Ein Bericht verzeichnet neben erfolgreichen auch widersprechende, unklare, ungültige und abgebrochene Versuche mit Gründen. Die Erfolgskennzahl des Moduls ist Prüfbarkeit, einschließlich negativer Ergebnisse.

Korrektur, Rückzug, Quellenkonflikt oder Protokollverletzung lösen eine Prüfung der abhängigen Claims, offenen Runs und Berichte aus. Betroffene Entscheidungsstände werden mit Datum und Ursache gekennzeichnet. Die ursprünglichen Fassungen und Ergebnisse bleiben auditierbar. Der neue Entscheidungsstand enthält die Referenz auf den Vorgänger und die begründete Änderung. Volltextkopien folgen der dokumentierten Aufbewahrungs- und Rechteentscheidung.

## Abnahmekriterien für Integrität

| Nachweis | Vorschlag für die Abnahme |
|---|---|
| Identität und Fundstellen | Jeder freigegebene Claim verweist auf mindestens eine validierte Fundstelle einer exakten Publikationsfassung. Alle freigegebenen Zitate sind im Register auflösbar. |
| Formelgenauigkeit | Für die erste Reproduktion sind jede entscheidende Formel und jeder benutzte Tabellenwert gegen die Originalfassung bestätigt. |
| Vollständige Registrierung | Jeder bestätigende Lauf besitzt eine gültige Registrierung, die dem Laufbeginn zeitlich vorausgeht. Alle bekannten wesentlichen Abweichungen sind nachvollziehbar. |
| Trennung und Autorisierung | Testfälle zeigen, dass unzulässige Codeausführung, Holdout-Zugriffe und Handelsaufträge über die Forschungsgrenzen abgefangen werden. |
| Ausgaben | Zusätzliche monatliche Kosten innerhalb des freigegebenen Budgets, das für den MVP auf maximal 15 EUR innerhalb des gemeinsamen Argos-Rahmens angesetzt ist. [Kostenmanagement](cost-management-plan.md). |
| Reproduzierbarkeit und Nutzen | Die erste Untersuchung lässt sich im deklarierten Umfang mit freigegebenen Artefakten wiederholen. Die Grundlage, Einschränkungen und Informationen für Folgeforschung sind dokumentiert. |

Für eine spätere Meta-Studie werden konventionelle Literaturarbeit und Prometheus-gestützte Forschung bei vergleichbaren Fragestellungen, Daten und Ressourcen untersucht. Vorab festgelegte Endpunkte erfassen nachvollziehbare Hypothesenqualität, Implementierungsübereinstimmung, Anteil ungültiger Experimente, Zeit pro verwertbarem Ergebnis, überprüfbaren Erkenntnisgewinn und unabhängige Stabilitätsprüfung. Ein gemeinsames Bewertungsraster und voneinander unabhängige Prüfer begrenzen Erwartungseffekte. Der Vergleich bleibt ein eigener Forschungsauftrag.
