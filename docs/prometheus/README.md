# Prometheus · Phase 0

> **Stand 7. Dezember 2026: Stufe 1 ist gebaut.** Sie ist bewusst viel kleiner als der Plan auf dieser Seite: eine Literaturkartei, die Karten zu Fachartikeln prüft und im gemeinsamen Mnemosyne-Register ablegt. Kein Internetabruf, keine PDFs, keine Nachrechnung, keine Prüfung durch Aegis. Anleitung: [`Prometheus/README.md`](../../Prometheus/README.md). Von den offenen Entscheidungen ist damit nur D-01 berührt, und nur vorläufig: Behauptungen stehen vorerst auf der Karte des Artikels. Alle anderen Entscheidungen bleiben offen. Der Plan hier bleibt das Fernziel, jede weitere Stufe bekommt einen eigenen Entwurf.

Stand 1. Dezember 2026. Der Entwicklungsauftrag sieht zuerst eine Architekturprüfung und einen vollständigen Integrationsplan vor. **Bestätigt** bezeichnet direkt überprüfte Befunde. **Vorschlag** bezeichnet einen Entwurf für den Review. **Annahme** braucht einen Nachweis und **offen** erfordert eine Entscheidung oder Prüfung vor dem betreffenden Meilenstein.

| Bereich | Dokumente |
| --- | --- |
| Architektur | [Ist-Bericht](current-architecture-report.md) · [Wiederverwendung](component-reuse-matrix.md) · [Zielarchitektur](target-architecture.md) · [Architekturentscheidungen](architecture-decision-records.md) · [Offene Entscheidungen](open-decisions-register.md) |
| Literatur | [Quellenregister](scientific-source-registry.md) · [Suchprotokoll](literature-search-protocol.md) · [Publikationsdatenmodell](publication-data-model.md) · [Claim-Spezifikation](scientific-claim-specification.md) · [Methodikprüfung](methodology-review-protocol.md) |
| Replikation | [Taxonomie](replication-taxonomy.md) · [Replikationsspezifikation und Pilot](replication-specification.md) · [Forschungsprogramm](research-program.md) |
| Integration | [Datenbankschema](database-schema.md) · [Mnemosyne](mnemosyne-integration-contract.md) · [Aegis](aegis-integration-contract.md) · [Oracle](oracle-integration-contract.md) · [Argos Core](argos-core-integration-contract.md) · [API](api-specification.md) |
| Betrieb und Integrität | [Sicherheitsmodell](research-code-security-model.md) · [Integritätsrichtlinie](research-integrity-policy.md) · [Kostenplan](cost-management-plan.md) · [Teststrategie](test-strategy.md) |
| Lieferung | [MVP-Abnahme](mvp-acceptance-criteria.md) · [Priorisierter Backlog](prioritized-implementation-backlog.md) · [Roadmap](development-roadmap.md) |

Für den Planungsreview sind die kanonische Datenhaltung, die unabhängige Prüfung und der zuerst vorgesehene Replikationsumfang die zentralen Entscheidungen. Der vorgeschlagene Pilot ist die unabhängige Nachrechnung eines veröffentlichten DSR-Zahlenbeispiels mit öffentlichen Kennzahlen. Das MVP muss danach separat gegen die Abnahmekriterien geprüft werden.
