# Replikationsspezifikation v1

**Vertragsentwurf.** Eine Spezifikation ist versioniert und referenziert exakt das Publikations- und Claim-Artefakt, auf das sich der Test bezieht. Die kanonische Referenz ist `{id, version, sha256}`. Fachliche Replikationsart und Mnemosyne-Laufzweck bleiben eigenständige Felder. [Mnemosyne](mnemosyne-integration-contract.md) · [Aegis](aegis-integration-contract.md) · [Argos Core](argos-core-integration-contract.md)

| Gruppe | Vor Registrierung festzuhalten |
| --- | --- |
| Identität | `schema_version`, fachliche ID und Revision, Typ, Autoren- und Fundstellenbezug, Vorgängerversion, Zuständigkeit |
| Forschungsfrage | Hypothese, primärer Endpunkt, Einheit, Richtung, Referenz, Erfolg/Ablehnung und Regeln für unklare oder ungültige Ergebnisse |
| Daten | Version und Hash jedes Inputs, Datenrechte, Stichprobendefinition und Ausschlüsse, Zeitpunkt der Verfügbarkeit, Frequenz und Point-in-Time-Regeln. Bei Bedarf Benchmark- und Vintage-Referenz. |
| Methode | Originalmethodik und Fundstellen, implementierte Algorithmen, Parameter, Einheiten, statistische Annahmen, Inferenz, Testfamilie, Power, Unsicherheit und Sensitivität soweit anwendbar |
| Abweichungen | Fehlende Informationen, Abweichung vom Original, Begründung, Auswirkung und Review. Fachlich blockierende Lücken müssen vor Freigabe aufgelöst sein. |
| Kosten und Risiken | Anwendbare Annahmen zu Brutto/Netto, Spread, Gebühren, Ausführung, Liquidität und Benchmark. `not_applicable` erfordert eine Begründung. |
| Reproduktion | Runner-Profil und Version, Code und Abhängigkeiten, Umgebung, Inputmanifest, Seed oder deterministische Rechnung, Referenzwerte und Prüftoleranzen |
| Validierung | Mnemosyne-Registrierung/Freeze, Aegis-Profil und Prüfer, unabhängiger Holdout für bestätigende Marktstudien, Audit und Ergebnisexport |
| Ausführung | Nur Forschungsprofil. Freigabestatus, stabile Idempotenzkennung und Ressourcenlimit. Livehandel ausgeschlossen. |

Entwurf → Review (Quellen/Methode) → Registrierung und Freeze → autorisierte Ausführung → Aegis → Vergleich → Bericht. Bestätigende Untersuchungen erhalten vor dem Lauf einen registrierten Zweck und den dazugehörigen Freeze. Änderungen an Daten, Endpunkten oder Bewertungsregeln nach Freeze erzeugen eine neue Revision mit Begründung. Der vorherige Plan, fehlgeschlagene Läufe und ihr Ergebnisverweis bleiben erhalten. Entwicklungs-, Bestätigungs- und explorative Nachläufe bekommen getrennte IDs. Bei wissenschaftlich relevantem Input-Konflikt werden Ausführung und Übernahme angehalten.

## Vorgeschlagener Pilot PRO-01

**Independent Reimplementation** des veröffentlichten Zahlenbeispiels in Bailey/López de Prado, „A Numerical Example“ und Gleichung (2). Primärer Endpunkt ist der dimensionslose DSR-Wert mit der intern ungerundet weiterverwendeten Schwelle aus Gleichung (2). Die folgende Tabelle enthält Eingaben und publizierte Referenzen für ein später zu registrierendes Untersuchungsprotokoll. [Journalartikel](https://doi.org/10.3905/jpm.2014.40.5.094) · [Autorenfassung, gedruckte S. 8–10](https://davidhbailey.com/dhbpapers/deflated-sharpe.pdf)

| Eingabe | Publizierter Wert oder Konvention |
| --- | --- |
| Ausgewählte annualisierte Sharpe Ratio | 2,5, für die Tagesrechnung durch √250 geteilt |
| Varianz der annualisierten Sharpe-Schätzer über Versuche | 0,5, für die Tagesrechnung durch 250 geteilt |
| Unabhängige Versuche und Beobachtungen | `N = 100`, `T = 1250` |
| Schiefe und Kurtosis | −3 und 10, Kurtosis ohne Abzug von 3 |
| Schwellenwert und DSR der Autoren | Tages-Schwelle ≈ 0,1132, DSR ≈ 0,9004, Vergleichsgrenze 0,95 |

**Vorschlag für die Präregistrierung.** Eine zweite Person verifiziert Eingaben, Einheiten und Formel anhand der Originalversion. Gleichung (2) setzt die Wurzel um die Varianz und multipliziert diesen Faktor mit dem gewichteten Quantilterm. Der typografische Ausdruck im Zahlenbeispiel der Autorenfassung wirkt anders geklammert. Vor Freeze dokumentiert die mathematische Prüfung die maßgebliche Lesart und die Rundung anhand von Gleichung (2) und der publizierten Zwischenzahl. Ein ungeklärter Widerspruch blockiert den Pilot.

- Primärer Vergleich mit ungerundetem Schwellenwert aus Gleichung (2): `|berechnete DSR − 0.9004| ≤ 0.00005` und gleicher Entscheid relativ zur Grenze `0.95`.
- Beim sekundären Vergleich die Schwelle auf die publizierten vier Dezimalstellen runden. Der Referenzwert ist `0.1132`. Die zusätzliche Rechnung mit fest eingesetztem `0.1132` ist eine Rundungssensitivität. Die arithmetische Vorprüfung des Entwurfs zeigt, dass diese Zwischenrundung die letzte DSR-Stelle verändern kann.
- Klassifizierung des numerischen Ergebnisses: Übereinstimmung innerhalb der vorab festgelegten Toleranz, Abweichung bei gültiger Rechnung oder unentscheidbar bei fehlender Voraussetzung. Aegis prüft die Rechnung mit eigener Referenz, Eingabe- und Einheitenvalidierung sowie Hash-Abgleich.
- Öffentliches Rechenbeispiel mit publizierten Momenten und ohne individuelle Renditeserien. Unabhängiges empirisches Sample, geschützter Holdout, Handelskosten und Konfidenzintervalle für einen neu gemessenen Markteffekt sind für diese Rechnung nicht anwendbar. Die Festlegung muss vor dem Lauf im passenden Mnemosyne- und Aegis-Profil gespeichert werden.

Der Vergleich nativ in Argos verfügbarer Kennzahlen folgt mit geeigneten Rendite- und Trial-Reihen. `Aegis.statistics.sharpe_adjusted` berechnet Stichprobenmomente und liefert zusätzlich Legacy- und HAC-Ausgaben. `validierung.deflated_sharpe` verwendet eigene Schwellenheuristiken und gibt ein Schwanz-p aus. Die Pilotprüfung vergleicht DSR mit DSR und legt die frequenzabhängigen oder inferenziellen Unterschiede offen. [Aegis-Statistik](../../Aegis/statistics.py) · [Argos-Validierung](../../validierung.py)

### Pilotentwurf in YAML

`null` kennzeichnet noch zu bindende Referenzen. Die Rechenparameter liegen bei Registrierung in einem referenzierten, freigegebenen Manifest. Dieses Beispiel beschreibt das Datenformat im Status `draft`.

```yaml
schema_version: 1
replication:
  id: PRO-R-0001
  version: 1
  type: independent_reimplementation
  status: draft
  publication_ref: null
  claim_ref: null
research:
  question: Entspricht die DSR aus den publizierten Eingaben dem Referenzwert?
  primary_endpoint: dsr_from_unrounded_equation_2_threshold
  reference: 0.9004
  absolute_tolerance: 0.00005
  decision_threshold: 0.95
data:
  class: public_benchmark
  input_manifest_ref: null
  independent_holdout: not_applicable
methodology:
  original_locator: 'The Deflated Sharpe Ratio, equation (2) and A Numerical Example'
  implementation: independent
  unresolved:
    - Mathematische Klammerung und Rundung vor Freeze bestätigen.
  trade_costs: not_applicable
validation:
  registration_ref: null
  aegis_profile: public_statistical_benchmark.v1
execution:
  code_ref: null
  environment_ref: null
  live_trading: prohibited
```

## Vergleich und wissenschaftlicher Bericht

Das Vergleichsartefakt führt pro Kennzahl die Originalfundstelle, Einheit, Richtung, Benchmark, Daten- und Laufreferenzen, Stichprobengröße und Zeitraum, publizierten und eigenen Wert, Differenz, Unsicherheit, Signifikanz und Vergleichbarkeit mit Begründung. Empirische Vergleiche weisen Brutto/Netto, Kosten, Risikobereinigung und dokumentierte Designabweichungen separat aus. Vorab definierte Phasen (Original, unabhängige Umsetzung, externe Stichprobe, Kosten, Argos-Adaptation, Aegis und prospektive Beobachtung) bleiben eigenständig.

Der Bericht enthält Abstract, Literatur, registrierte Hypothese, Daten, Methodik, Ergebnisse, Aegis-Prüfung, Diskussion, Grenzen, Reproduktionsmanifest, Schlussfolgerung und verifizierte Referenzen. Berichtrevisionen nennen korrigierte oder zurückgezogene Befunde. Der DSR-Pilot berichtet über Rechentreue und die Grenzen der publizierten Annahmen.
