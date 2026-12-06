# Forschungsintegrität und Audit

Der vorab eingefrorene Forschungsplan legt Hypothese, Datenmanifest, Kandidaten und Modellzahl, Features, Ausführungszeitpunkt, Kosten, Vergleichsarme, Endpunkte, Korrektur mehrfacher Tests und Regeln für Ausfälle fest. Versionsänderungen erzeugen ein Amendment mit Zeitpunkt und Begründung. Mnemosyne führt erfolgreiche, abgebrochene, abgelehnte und negative Versuche mit ihren Quellen und genauen Versionsbezügen.

## Zugriffs- und Evidenzgrenzen

| Beteiligter | Zugriff und Nachweis |
|---|---|
| Chronos-Entwicklung | Freigegebene Entwicklungsdaten und synthetische Fixtures. Entwicklungsprozess und Tests verwenden eine Identität mit begrenzten Berechtigungen. |
| Aegis-Validierung | Getrennter Prüfer und kontrollierte Ausführung für eine genehmigte Bestätigungsstichprobe. Zugriff an Freeze, Protokoll und Lauf binden. |
| Mnemosyne | Source of Record für Forschungsobjekte, Artefakte, Genehmigungen und deren Auditspur. Hash, ausführender Akteur, Begründung und Zustand müssen nachvollziehbar sein. |
| Dashboard und Bericht | Freigegebene Werte, Referenzen, Unsicherheiten und Grenzen. Geschützte Zeitreihen, Pfade, Debug-Ausgaben und Zwischenergebnisse bleiben in der geschützten Ausführung. |
| Broker und Strategie-Lifecycle | Existierende Handelsprozesse haben eine eigene Berechtigungskette. Chronos publiziert ausschließlich Forschungs- oder ausdrücklich freigegebene Demoprojektionen. |

Der Reproduktionssatz umfasst Eingabe- und Kalendermanifest, Code- oder Quellhash, Softwareversionen, Zeitzone, Seeds, Abhängigkeiten, Berechtigungsprojektion, Prüfbelege und Ausgabeartefakte. Write- und Job-Identitäten leiten sich aus stabilen Referenzen ab. Gleiche Identität und gleicher Payload ergeben dieselbe Quittung. Konflikte werden als Ereignis festgehalten. Ein Fehler oder eine Widerrufsentscheidung bleibt in der Evidenzhistorie sichtbar.

## Wissenschaftliche Fehlerrisiken

| Risiko | Kontrollmaßnahme |
|---|---|
| Nachträglich schöne Historie | Sequenziellen Replay mit PIT-Inputs und zeitgerechten Modellversionen prüfen. Glättung bleibt in der ausdrücklich etikettierten Offline-Diagnostik. |
| Rückwirkend gewählter Filter | Explorative Varianten vollständig registrieren. Die eigenständige Bestätigung benötigt unabhängig verwaltete Daten und einen neuen Freeze. |
| Künstliche Verbesserung durch weniger Einsatz | Angepasste Expositionskontrollen, gleiches Kostenmodell und gepaarte Nettoeffekte. |
| Wenige seltene Zustände | Episoden und Datenabdeckung angeben, Unsicherheit und zensierte Fälle berichten. |
| Modell- und Kalibrierungsdrift | Referenzdiagnose und neue Registrierung nach Änderungen. Alte Versionen behalten ihre Evidenz, eine Rücknahme blockiert den Anwendungsumfang. |
| Fehlinterpretation | Statistische Zustands-IDs, wirtschaftliche Beschreibung und reale Referenzlabels getrennt führen. Wahrscheinlichkeit und Unsicherheitsstatus dokumentieren. |

Statistische, prädiktive und wirtschaftliche Validität erhalten eigene Urteile und Begründungen. Synthetische Daten belegen Verhalten unter definierten Bedingungen. Aussagen über reale wirtschaftliche Eignung brauchen entsprechende Daten und unabhängige Evidenz.

[Validierungsprotokoll](09-regime-validation.md) · [Lebenszyklus](08-model-lifecycle.md) · [Mnemosyne-Vertrag](14-mnemosyne-contract.md)
