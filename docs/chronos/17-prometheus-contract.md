# Prometheus-Integrationsvertrag

**Entwurf für die Methodenübernahme.** Prometheus liegt im geprüften Stand als Phase-0-Dokumentation vor. Für den Chronos-MVP können nachvollziehbar geprüfte Methodenmanifest-Dateien lokal als Eingabe registriert werden. Der spätere Transport soll dieselben Felder und Referenzregeln verwenden. Mnemosyne kennt die Modultypen `publication` und `replication`. Ein nativer Prometheus-Dienst oder Chronos-Anschluss ist im aktiven Quellbaum nicht belegt. [Prometheus-Stand](../../Prometheus/README.md) · [Replikationsspezifikation](../prometheus/replication-specification.md) · [Moduleingang](../../Mnemosyne/integration.py#L49)

| Richtung | Vorschlag v1 |
|---|---|
| Chronos an Prometheus | Forschungsfrage, Modellfamilie, vorgesehener Einsatz, benötigte Frequenz und Vergleichsgruppe, konkrete Replikationsfrage und ggf. Referenz auf einen autorisierten Lauf |
| Prometheus an Chronos | `contract_version`, Methoden-ID und Version, Publikations-/Claim-Referenz und Fundstelle, Quellenstatus, Spezifikationsreferenz, Prüf- und Lizenzstand, Quell- und Inhaltshash |
| Fachspezifikation | Replikationstyp, mathematische Definition, Einheiten, Parametrisierung und Initialisierung, geforderte Daten und Zeitgrenzen, aus der Quelle belegte Annahmen, Testfälle, Toleranzen, bekannte Lücken und Recheneigenschaften |
| Modellsicherheitsprofil | Bedarf an späteren Beobachtungen, zulässiger Inferenzmodus, Seedbedarf, Trainings- und Statuszuordnung, Geltungsbereich der Quellenprüfung, Abweichungen für Argos und offene Reviewpunkte |
| Rückmeldung | Registrierungs-, Lauf- und Berichtreferenz, Vergleich mit der Quelle, numerische Abweichung, lokale Einschränkungen, exakter Aegis-Nachweis und erlaubte Weitergabe |

Chronos löst alle Referenzen vor der Methodenübernahme auf, dokumentiert die wissenschaftliche Annahme separat von der lokalen Umsetzung und bindet eine feste Methodenfassung an das Protokoll. Ein Methodenupdate erzeugt eine neue Forschungs- und Modellversion, sobald es Ergebnisse beeinflussen kann. Quellenkorrektur, widerrufener Claim, ungeeignete PIT-Eigenschaften oder unaufgelöster Widerspruch blockieren die betroffene Verwendung bis zum Review.

Der eigentliche Runner erhält nur deklarierte Methodenparameter sowie geprüften, lokal freigegebenen Code und feste Eingaben. Ein Literaturartefakt dient als Evidenz. Der registrierte Chronos-Lauf bestimmt, wie die Methode umgesetzt wird. Aegis bewertet deren konkrete Eignung und wirtschaftlichen Informationswert.

Beispiel für einen späteren Methodenvergleich ist ein Regimemodell mit expliziter Trennung von vorhergesagten, gefilterten und geglätteten Zustandswahrscheinlichkeiten. Das Manifest enthält Parameterbindungen und den Informationsstand der jeweiligen Ausgabe. Die Entscheidungsprojektion akzeptiert ausschließlich die registrierte zeitgerechte Variante.

Vertragstests prüfen stabile Referenzen, Schema- und Versionskonflikte, korrigierte oder unvollständige Quellen, uneindeutige Einheiten, retrospektiven Modus, fehlende Lizenz sowie Zurückweisung einer unpassenden Methodenfassung. Ein manuell geprüftes Testmanifest kann die Schnittstelle vor einem produktiven Provider validieren.
