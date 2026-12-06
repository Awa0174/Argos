# Entwicklungsroadmap

**Planungsvorschlag.** Die Zeitfenster laufen ab Freigabe und sind Aufwandsschätzungen aus der Spezifikation. Abhängigkeiten sind fachliche Review-Ergebnisse, verifizierte Anbieterbedingungen, verfügbarer Entwicklungsaufwand und nachgewiesene Isolationsgrenzen.

| Phase | Fenster | Lieferergebnis zum Phasenende |
| --- | --- | --- |
| 0 · Architecture Audit | Vor Entwicklungsfreigabe | Bestandsprüfung, Wiederverwendung, Zielentwurf, Verträge, Sicherheits-/Kostenplan und priorisierte offene Entscheidungen. Plan liegt zum Review vor. |
| 1 · Literature Foundation | Woche 1–3 | OpenAlex und Crossref mit begrenztem Abruf. Kanonische Publikationsregister, Taxonomie, Identität, Versions- und Rechteprovenienz. Ein Such-/Registerpfad läuft Ende zu Ende. |
| 2 · Scientific Extraction | Woche 3–5 | Autorisierte Artefakte, nachvollziehbare Claims/Formeln und grundlegendes Methodik-Review. Sichtbare Quellenqualität und Fehlerzustände. |
| 3 · Replication Foundation | Woche 5–8 | Machbarkeit und Vorregistrierung, isolierter Argos-Auftrag, unabhängige Aegis-Prüfung, Vergleich und Bericht. Bedienbares lokales Dashboard und alle MVP-Nachweise. |
| 4 · Replication Engineering | Monat 3 | Erweiterte Vergleichs- und Datenverträge und geprüfte Referenzimplementierungen. Externen Forschungscode erst nach nachgewiesener Isolation zulassen. |
| 5 · Scientific Intelligence | Monat 4 | Belegte Zitationsbeziehungen, Widerspruchs- und Post-Publication-Analyse, registrierbare Hypothesenvorschläge. |
| 6 · Autonomous Research | Monat 5 | Kontrollierte Aufgabenplanung, optional KI-Rollen, limitierter Ausgabenpfad, erweiterte Berichte und menschliche Eskalation. |
| 7 · Long-Term Validation | Monat 6 und danach | Prospektive Replikationen, Messung des Forschungsnutzens, periodische Prüfungen der Daten-, Kosten- und Sicherheitsgrenzen. |

## Freigabepunkte

- **Vor Phase 1** sind kanonische Datenhaltung, Umgang mit externen Identitäten, Zieloberfläche sowie Providerzugang und Budgetzuständigkeit zu klären.
- **Vor Phase 2** muss der Umgang mit Volltextrechten, Artefakten, ungeprüften Eingaben und Quellenlücken in Test-Fixtures demonstriert sein.
- **Vor dem Pilotlauf** müssen Fundstelle, mathematische Lesart, Datenrechte, Fixierung der Referenzwerte, Ablauf in Mnemosyne und unabhängiges Aegis-Profil geprüft sein. Die Tests für den gewählten Runner müssen bestanden sein.
- **Vor Ausweitung** werden MVP-Kriterien anhand der Ergebnisse bewertet. Erweiterungen und prospektive Studien erhalten eigene Protokolle, Eingabeschranken und Budgetzuordnung.

Der MVP beginnt mit ausgelösten, automatisch abgearbeiteten Suchläufen und manueller Literaturprüfung. Der Dauerbetrieb folgt nach verifiziertem Probebetrieb mit täglicher Suche, wöchentlichem Methoden- und Hypothesen-Review, monatlicher Synthese und quartalsweiser Priorisierung. Registrierung, bestätigende Ausführung und Berichtsfreigabe behalten jeweils ihre Review-Schritte. [Backlog](prioritized-implementation-backlog.md) · [Offene Entscheidungen](open-decisions-register.md)
