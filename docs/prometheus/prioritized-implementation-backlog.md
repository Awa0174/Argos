# Priorisierter Implementierungsbacklog

**Entwurf für den Planungsreview.** Die IDs aus dem Entwicklungsauftrag erlauben Rückverfolgung. Abhängigkeiten bezeichnen notwendige Vorarbeiten. `P0` steht für ein Fundament oder eine Sicherheitsgrenze, `P1` für ein funktionsfähiges MVP-Lieferergebnis. Beide Prioritäten bleiben Teil der MVP-Abnahme.

| ID | Priorität | Aufgabe und Prüfergebnis | Abhängig von |
| --- | --- | --- | --- |
| PRO-001 | P0 | Architektur-Audit und Wiederverwendungsmatrix vorlegen. Phase 0 geliefert. | ∅ |
| PRO-002 | P0 | Publikations-, Versions- und Dateiobjekte mit Mnemosyne abgleichen. Entwurf vorgelegt. | 001 |
| PRO-003 | P0 | OpenAlex-Profil mit Gratisquote, Tracing und Cursor-Fixtures. | 002, 019 |
| PRO-004 | P0 | Crossref Public/Polite mit DOI-Auflösung, Throttling und Fixtures. | 002, 019 |
| PRO-005 | P0 | Verifizierte IDs und Versionsrelationen mit atomarer Eindeutigkeit. Konfliktworkflow. | 002, 012 |
| PRO-006 | P0 | Herkunft, Lizenz und präzise Lokatoren. Korrektur-/Rückzugsregeln. | 002, 012 |
| PRO-007 | P0 | Parsing autorisierter Dokumente mit Seiten, Abschnitten, Tabellen und Formeln. | 006, 014 |
| PRO-008 | P0 | Nachvollziehbare Claims und mathematische Variablen mit menschlichem Review. | 006, 007 |
| PRO-009 | P0 | Methodik-Review mit dokumentierten Annahmen, Bedenken und Quellen. | 007, 008 |
| PRO-010 | P0 | Machbarkeit und Replikationsart inklusive Datenmapping und Lizenzprüfung. | 008, 009 |
| PRO-011 | P0 | Replikationsschema, Vorbedingungen, Regression bei neuen Revisionen und Freeze. | 010, 012 |
| PRO-012 | P0 | Mnemosyne-Vertrag für Publikation, Intake, Claims, Registrieren und Ergebnisprojektion. | 002 |
| PRO-013 | P0 | Aegis-Benchmark-Profil, unabhängige Prüfung, Rollen- und Ergebnisvertrag. | 011, 014 |
| PRO-014 | P0 | Download- und Worker-Grenzen, Phase-3-Ausführung abgesichert, Negativtests. | 001 |
| PRO-015 | P1 | DSR-Pilot fachlich freigeben, registrieren und im isolierten Argos-Forschungsprofil durchführen. | 011–014, 019 |
| PRO-016 | P1 | Vergleich mit vorab definierten Quellen, Einheiten, Rundung und Grenzen. | 015 |
| PRO-017 | P1 | Wissenschaftlichen Bericht und Reproduktionsmanifest aus publizierten und eigenen Artefakten erstellen. | 013, 016 |
| PRO-018 | P1 | Lokale Ansichten für Quellenstatus, Bibliothek, Claim-Fundstelle, Queue und Bericht. | 005, 008, 011, 017 |
| PRO-019 | P0 | Lokale Providergrenzen, Abrechnung und gemeinsames Argos-Budget mit Querprüfung. | 001 |
| PRO-020 | P0 | Offline-End-to-End- und Integrationstests, Grenzprüfungen und MVP-Nachweise. | 003–019 |

Testfixtures entstehen mit dem jeweiligen Arbeitspaket. Phase 1 beginnt mit einem kleinen Provider- und Mnemosyne-Vertrag. Phase 2 ergänzt fundstellenbasiertes Review. Phase 3 liefert einen vollständigen, überprüfbaren Lauf. Die technische Machbarkeit der unabhängigen Prüfung und der Isolation wird früh geprüft, damit PRO-015 keine verdeckte Abhängigkeit von realen Holdouts oder proprietären Daten erhält. [Roadmap](development-roadmap.md) · [Akzeptanzkriterien](mvp-acceptance-criteria.md)
