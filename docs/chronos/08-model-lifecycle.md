# Modelllebenszyklus

## Identität und Inhalt einer Modellversion

Jede Version referenziert Modellfamilie und Schemas, Features mit Version und Parametern, Trainingspartition mit Digest und freigegebenem Fenster, `training_end` als letzte Beobachtung und `fit_cutoff` als Grenze der beim Fit zulässigen Information. Hinzu kommen Transformationen, Trainingseinstellungen, Zufallsseed und Ableitung von Teilseeds, Code- oder Quellmanifest-Digest, Python, Paketstände, Plattform, Modellartefakt-Digest, Konvergenzstatus, Workflow-Konfiguration, Test- und Protokollversion, Validierungsbelege und Einschränkungen. Der chronologische Modellstatus ist ein Auditverlauf zum selben unveränderlichen Artefakt. Eine Änderung am Artefakt oder an seiner Semantik erzeugt eine neue Version. [PIT-Protokoll](07-point-in-time-data.md)

Das Modellartefakt für Regeln besteht aus maschinenlesbaren, schemageprüften Zahlen und Metadaten. Fortgeschrittene Modelle ergänzen Startverteilung, Übergänge, Emissionen, Skalierung und Zustandszuordnung. Eine sichere Lesestrategie ist über den Adapter zu versionieren. Das Replay übernimmt eingefrorene Artefakte und referenziert die autorisierte Datenpartition. Ein Quell-Hash ersetzt bei diesem lokalen Stand die nicht belegte Git-Revision. [Mnemosyne-Reproduktionsprotokoll](../mnemosyne/daten-und-reproduktion.md) · [Integrationsvertrag](14-mnemosyne-contract.md)

| Status im Chronos-Entwurf | Auslöser | Verwendung |
| --- | --- | --- |
| `DRAFT` | Spezifikation und Parameterkandidaten beschrieben | Review und Einrichtung synthetischer Tests |
| `REGISTERED` | Mnemosyne referenziert Hypothese, Protokoll und erlaubten Versuchsrahmen | Autorisierte Entwicklungsversuche nach dem Protokoll |
| `FITTED` | Trainingsmanifest und Parameterartefakt erfolgreich eingefroren | Sequenzielle Inferenz auf autorisierten Entwicklungs- bzw. Bewertungsinputs |
| `UNDER_REVIEW` | Evidenzpaket an Aegis zur unabhängigen Prüfung übergeben | Bewertungszweck der referenzierten Prüfung |
| `VALIDATED` | Aegis dokumentiert bestandene, klar bezeichnete Validierungsebene und Grenzen | Registrierte Forschung und, mit separater expliziter Freigabe, geeignete Demoforschung |
| `INCONCLUSIVE` / `REJECTED` | Stichprobe, Datenbelege oder Wirkung reichen nicht oder ein Pflichtnachweis scheitert | Dokumentierte Analyse der Gründe |
| `SUSPENDED` / `RETIRED` | Freigabe entzogen, Evidenz veraltet oder Version abgelöst | Audit und historische Reproduktion nach Berechtigung |

Das Schema bildet die drei Validierungsebenen separat ab. Die Statuswerte in der Tabelle beschreiben den Modelllebenszyklus. Die Prüfergebnisse aus Aegis speichern die jeweilige Testentscheidung einschließlich Ebene und Geltungsbereich. Eine bestandene synthetische oder statistische Prüfung begründet die Aussage des jeweiligen Tests. Versionierungen, Fit-Fehler, Abbrüche und Evidenzwechsel werden mit Rollen, Zeitstempeln, Grund und Referenzen protokolliert. Der Zulassungsentscheid liegt beim freigegebenen Forschungsworkflow und bleibt an den getesteten Nutzungsbereich gebunden. [Aegis-Integrationsvertrag](15-aegis-contract.md)

## Monitoring und Refit

| Bereich | Geplantes Monitoring | Behandlungsregel |
| --- | --- | --- |
| Daten und Features | Aktualität, Lücken, Wertebereich, Feature-Median und Quantilverschiebung gegen Trainingsreferenz | Qualitätsausfall kennzeichnen. Mindestfenster je Merkmal und Alarmgrenzen im Protokoll fixieren. |
| Zustandsübergänge | Abdeckung, Zustandsfrequenzen, Verweildauern, Übergangszählung und Abweichung zur Trainingsmatrix | Unsicherheit bei seltenen Übergängen ausweisen. Kontrollfenster und Anzahl gültiger Paare speichern. |
| Parameter | Drift der vergleichbar zugeordneten Zustände, Konvergenz und Parameterstabilität eines eingefrorenen Prüf-Fits | Refits sind registrierte neue Modellvarianten. |
| Kalibrierung | Out-of-Sample Brier, Log Loss und Reliability-Diagramm mit Stichprobengrößen je Klasse | Verzögerte Referenzlabels gemäß Prognoseprotokoll abwarten. |
| Zusammenhang und Performance | Vergleich des bedingten Benchmark-Mehrertrags, Kosten, Exposure und vorab definierter Effektmonitor | Alarm an Forschungsprüfung zurückgeben. Wiederholte Sichtungen und Änderungen im Protokoll erfassen. |

Für das MVP reicht ein reproduzierbarer Zustandsbericht mit Datenqualität, Häufigkeiten und Grenzabständen. Formale Driftalarme folgen nach synthetischer Kalibrierung. Sie geben Anlass zur Prüfung und aktivieren keine neue Modellversion. Getrennte Referenzfenster verhindern, dass dieselbe Periode den Alarm und die Bestätigung bestimmt. Modellablösung, manuelle Neubewertung und eventuelle Wiederfreigabe verweisen auf die bisherige Version und deren Evidenz.
