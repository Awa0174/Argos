# Zielarchitektur

**Vorschlag für Phase 1–3.** Python im bestehenden Workspace, schrittweise als Paket unter `Prometheus/`. Mnemosyne ist die kanonische Forschungshaltung. Prometheus nimmt Quellen auf, strukturiert Befunde und koordiniert Übergaben. Die lokalen Cache-, Job- und Abrechnungsdaten können bei Bedarf in einer schlanken SQLite-Datei liegen. Der gemeinsame Kern rechnet registrierte Forschungsaufträge, Aegis prüft sie unabhängig und Oracle liefert datierte wirtschaftliche Beobachtungen.

```mermaid
flowchart LR
    S[Offizielle Literaturquellen] --> D[Prometheus Discovery und Screening]
    D --> X[Extraktion und Methodikprüfung]
    X --> F[Machbarkeit und Protokoll]
    O[Oracle Datenvintages] --> F
    F --> M[Mnemosyne Registrierung und Freeze]
    M --> C[Argos Forschungsrunner]
    C --> A[Aegis Validierung]
    A --> R[Prometheus Vergleich und Bericht]
    C --> R
    R --> M
    M --> U[Lokale Forschungsoberfläche]
```

## Die 20 Module

| Nr. | Modul | MVP und Ausbau |
| --- | --- | --- |
| 01 | Scientific Discovery | OpenAlex und Crossref Adapter, begrenzte Abfragen und Provenienz. Weitere freigegebene Quellen später. |
| 02 | Research Taxonomy | Gemeinsame versionierte Kategorien mit Mnemosyne. Mehrfachzuordnung möglich. |
| 03 | Publication Identity & Versioning | Werk, Version und Datei, verifizierte Kennungen, manuelles Review mehrdeutiger Zuordnungen, Korrekturen und Rückzüge. |
| 04 | Literature Relevance | Suchrelevanz und Untersuchbarkeit mit getrennten Dimensionswerten und vermerkten Unbekannten. |
| 05 | Document Processing | Autorisierte lokale Dokumente, Seiten/Abschnitte, Tabellen und Formeln mit Herkunft und Unsicherheitsmarkierung. |
| 06 | Scientific Claim Extraction | Strukturierte Kandidaten, menschliche Fundstellenprüfung und unabhängiger Replikationsstatus. |
| 07 | Mathematical Interpretation | Formel und Variablenregister, Einheiten, Zeitindex und Lücken. Geprüfte Referenzwerte vor Ausführung. |
| 08 | Methodology Critique | Kriterienkatalog und verwiesene Befunde. Aegis übernimmt quantitative Prüfung. |
| 09 | Citation Intelligence | MVP speichert bestätigte Referenzen. Ausbau typisiert Unterstützung, Kritik, Erwähnung und Methodentransfer. |
| 10 | Scientific Contradiction | Ausbau strukturiert widersprüchliche Ergebnisse entlang gleicher Endpunkte, Daten, Zeiträume und Annahmen. |
| 11 | Replication Feasibility | Daten, Methode, Lizenz, Ressourcen und Klassifikation vor Planübergabe. |
| 12 | Research Data Mapping | Getrennte Datenanforderungen, verfügbare Vintages, Nutzungsrechte und Evidenz zu Point-in-Time. |
| 13 | Replication Specification | Versionierter Entwurf, dokumentierte Abweichungen, reproduzierbarer Freeze in Mnemosyne. |
| 14 | Research Code Engineering | MVP verwendet überprüften lokalen Referenzcode in eingeschränkter Ausführung. Externe Code-Artefakte erst nach Isolationstest. |
| 15 | Replication Execution | Übergabe an Argos-Forschung nach Registrierung, Freigabe und Hash-Prüfung. Spätere Phasen erhalten eigene Laufreferenzen. |
| 16 | Replication Comparison | Pilot vergleicht publizierte Referenzwerte und berechnete Werte. Empirische Vergleiche ergänzen Unsicherheit, Risiken und Kosten. |
| 17 | Post-Publication Decay | Ausbau mit getrennten Zeitfenstern, nachgewiesenen Veröffentlichungsdaten und alternativen Erklärungen. |
| 18 | Scientific Hypothesis Generation | Ausbau mit Verweisen, früherer Evidenz, Duplikatprüfung und registrierbaren Entwürfen. |
| 19 | Scientific Agent Council | Optional ein austauschbarer Anbieter mit Rollenprompts für Bibliothek, Mathematik, Engineering, Review, Forschung und Redaktion. Deterministischer Ablauf zuerst. |
| 20 | Scientific Report | MVP-Bericht mit Quelle, Daten und Design, Ergebnis, Aegis, Grenzen und Reproduktionsmanifest. |

## Daten- und Vertrauensgrenzen

1. Discovery liest freigegebene Provider-Endpunkte. Metadaten und Volltextberechtigungen werden getrennt geprüft. Suchstatus und Cache bleiben auch bei Teilausfällen nachvollziehbar.
2. Dokumente, Repository-Links und KI-Ausgaben gelangen als Daten in den Prüfablauf. Extraktion hinterlegt Fundstelle und Artefakt-Hash. Menschliches Review entscheidet vor Übernahme einer Formel, eines Claims oder eines Referenzwerts.
3. Publikationsversion, Claim-Version, Datenspezifikation, Code- und Umgebungsreferenzen werden zusammen registriert. Mnemosyne bestimmt die autoritativen IDs und den Freeze. Prometheus hält nur Lauf- und Jobverweise sowie abgeleitete Ansichten.
4. Der Ausführungsbroker validiert die erwarteten Hashes. Der geplante DSR-Benchmark nutzt publizierte Rechenparameter. Spätere Marktstudien nutzen geeignete bestehende Argos-Routinen und die Aegis-Protokolle der jeweiligen Studienklasse.
5. Aegis erhält die registrierten Inputs und Ergebnisartefakte über einen eigenen Prüfpfad. Vergleiche bewahren Originaleinheiten und Unterschiede im Design. Der Bericht hält auch blockierte oder unklare Ergebnisse fest.

## MVP-Oberfläche und Betrieb

Die vorgeschlagene lokale Oberfläche verwendet die bestehende Argos-Oberfläche, sofern die Bestandsintegration im Review bestätigt wird. Vier MVP-Ansichten decken Übersicht und Quellstatus, Publikationsbibliothek mit Fundstellen, Replikationswarteschlange mit Registrierungsstatus sowie Vergleich und Bericht ab. Bearbeitung und explizite Forschungsfreigabe erhalten getrennte Berechtigungen. Die API arbeitet auf Loopback. Automatisch abgearbeitete Suchaufträge und Analysejobs zeigen Teilfehler und Budgetstopps. Täglich terminierte Discovery folgt im Dauerbetrieb nach verifizierten Probeläufen. Bestätigende Ausführung und Übernahme von Ergebnissen bleiben kontrollierte Übergänge.

Technischer Ausgangspunkt sind bestehende Python-Komponenten und lokale Tests. Einen HTTP-Client und einen PDF-Parser nach Abhängigkeits-, Lizenz- und Isolationsprüfung auswählen. GROBID, symbolische Algebra, komplexe Agenten und zusätzliche Services kommen nur bei konkretem Bedarf in spätere Phasen. [Schnittstellen](api-specification.md) · [Sicherheitsmodell](research-code-security-model.md) · [Datenbankschema](database-schema.md)
