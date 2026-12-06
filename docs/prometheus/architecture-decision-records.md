# Architekturentscheidungen

Alle ADRs haben den Status **vorgeschlagen**. Der Planungsreview bestätigt oder ersetzt sie. Betroffene Schnittstellen werden bei einer Änderung zusammen aktualisiert.

## ADR-001 · Eine kanonische Forschungshaltung

Mnemosyne verwaltet Publikationen, Claim-Fassungen, registrierte Protokolle, Läufe und wissenschaftliche Belege. Publikationen verwenden den nativen `publication`-Pfad mit geplanter atomarer Kennungszuordnung. Die generische Modulaufnahme kann Entwürfe transportieren. Prometheus führt nur Betriebsdaten und rekonstruierbare Ableitungen. Eine getrennte Forschungsdatenbank würde Versuche, Publikationen und Versionen erneut verwalten. Die Konsequenz ist ein definierter Ausbau der Mnemosyne-Verträge vor Live-Betrieb. [Datenbankschema](database-schema.md) · [Mnemosyne-Vertrag](mnemosyne-integration-contract.md)

## ADR-002 · Lokales Python-Modul und API

Im bestehenden Projekt wird das Paket `Prometheus/` aufgebaut. Der vorgeschlagene Loopback-Namespace ist `/api/prometheus/v1`. Der Adapter verwendet rollenbeschränkte, versionierte Übergaben. Die vorhandene Oberfläche soll eine Forschungssicht erhalten, wenn der konkrete Host dafür geeignet ist. Vollständige lokale Integrations- und Offline-Fallbacks sind Teil der Abnahme. [API](api-specification.md) · [Wiederverwendung](component-reuse-matrix.md)

## ADR-003 · Der Pilot prüft eine veröffentlichte Rechnung

PRO-01 beginnt mit dem DSR-Zahlenbeispiel von Bailey/López de Prado. Dieser Pilot erlaubt einen deterministischen Vergleich mit publizierten Inputs. Die Auswahl ist auf den wissenschaftlichen Rechenschritt begrenzt. Das numerische Benchmark-Profil und ein fachlich zutreffender Mnemosyne-Laufzweck brauchen eigenständige Freigabe. Die spätere Untersuchung einer Faktorzeitreihe erfordert einen zusätzlichen, fachlich passenden Daten- und Prüfvertrag. [Replikationsspezifikation](replication-specification.md) · [Aegis-Vertrag](aegis-integration-contract.md)

## ADR-004 · Abgegrenzte Ausführung und unabhängige Prüfung

Prometheus koordiniert, Argos führt freigegebene Forschungsprofile aus und Aegis speichert unabhängige Entscheidungen. Der MVP verwendet geprüften lokalen Referenzcode. Verarbeitung fremder Dokumente und spätere Ausführung externer Programme erhalten OS-seitige Grenzen mit nachweisbarem Profil. Eingabe- und Ergebnisbezüge sind auf konkrete Versionen beschränkt. [Sicherheitsmodell](research-code-security-model.md) · [Argos-Vertrag](argos-core-integration-contract.md)

## ADR-005 · Zwei Gratisquellen und deterministischer Kern

OpenAlex und Crossref bilden den ersten Recherchepfad. Normalisierter Abruf, Suchhistorie, Fundstellen und manuelles Review sind Kernfunktionen. Ein optionaler KI-Provider kann Vorschläge machen, wenn Datenrechte, Kosten und Ausgabevalidierung geklärt sind. Anbieterspezifische Leistungen bleiben austauschbar. [Quellenregister](scientific-source-registry.md) · [Kostenplan](cost-management-plan.md)
