# Wissenschaftliches Quellenregister

**Stand 01.12.2026 · Phase 0 · Entwurf.** Die Zugangs- und Konditionsangaben für OpenAlex und Crossref sind anhand ihrer offiziellen Dokumentation geprüft. Die Freigaben gelten als Vorschlag für die spätere Implementierung.

## Auswahl für den ersten Ausbau

| Quellen-ID | Priorität | Geplanter Zugriff und Zweck | Primärdokumentation |
|---|---|---|---|
| `openalex` | P0, MVP | Works API für laufende Themensuche, bibliografische Metadaten, IDs, Referenzen und Hinweise auf Dokumentfassungen | [Authentifizierung und Limits](https://help.openalex.org/api/authentication/), [Preisstruktur](https://help.openalex.org/access/pricing/) |
| `crossref` | P0, MVP | REST Works API für DOI-Abgleich, ergänzende Suche, registrierte Versionsbeziehungen und Publikationsänderungen | [REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/), [Zugriff und Limits](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/), [Retraction Watch](https://www.crossref.org/documentation/retrieve-metadata/retraction-watch/) |
| `arxiv` | P0, nach MVP | Offizielle API für Preprints in Mathematik, Statistik und Quantitative Finance. Preprint-ID und Versionssuffix übernehmen. | [API-Nutzungsbedingungen](https://info.arxiv.org/help/api/tou.html) |
| `nber` | P1 | Offizielle Metadatendateien und Working-Paper-Nummern. Verknüpfungen zu Journalfassungen als Hinweise prüfen. | [Working Papers und Chapters Metadata](https://www.nber.org/research/data/nber-working-papers-and-chapters-metadata), [Volltextzugang](https://www.nber.org/papers) |
| `ssrn` | P1 | Finanzwissenschaftliche Preprints zunächst über autorisierte Metadaten und manuell geprüfte SSRN-Links. Automatisierter Direktabruf bleibt bis zur Klärung der Nutzungsbedingungen und Schnittstelle deaktiviert. | [Offizielle Plattforminformation](https://www.ssrn.com/sites/en/assets/File/SSRN-StartsHere_v2.pdf#page=1) |
| `semantic-scholar` | P1 | Offizielle Academic Graph API für ähnliche Arbeiten, Zitationsmetadaten und Literatursuche. | [Academic Graph API](https://api.semanticscholar.org/api-docs/) |
| `repec` | P1 | ReDIF-Metadaten nach den Vorgaben der bereitstellenden Archive, inklusive RePEc-Handle. | [RePEc-Metadatenzugang](https://ideas.repec.org/getdata.html) |
| `zenodo` | P2 | Offizielle API für versionierte Replikationsartefakte und Daten. Versions-DOI und dokumentierte Lizenz je Datensatz. | [Zenodo REST API](https://developers.zenodo.org/) |
| `github` | P2 | Recherche öffentlich verlinkter Forschungsartefakte, Zuordnung zu Release oder Commit und Prüfung der jeweiligen Lizenz. | [REST API-Limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api), [Lizenzierung](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository) |

Vor der Aktivierung weiterer Adapter werden Konditionen, Rate Limits, kommerzielle Nutzbarkeit, Rechte für Speicherung, Verarbeitung und Weitergabe sowie verfügbare Identifikatoren am jeweiligen Anbieter geprüft. Die Adapter bleiben bis zu dieser Freigabe deaktiviert.

## Zugang, Raten und Rechte im MVP

| Quelle | Anbietergrenze am Prüfdatum | Vorgeschlagene MVP-Konfiguration |
|---|---|---|
| OpenAlex | Ohne Schlüssel kostenlos nutzbarer Tagesrahmen von 0,10 USD, 10 Anfragen je Sekunde und IP allgemein. Kostenloser Schlüssel mit verifizierter E-Mail, 1 USD täglicher Rahmen, 30 Anfragen je Sekunde allgemein. Für komplexe Anfragen gelten niedrigere Grenzen. Cursor-Paginierung über die erste Seite hinaus setzt einen Schlüssel voraus. Reset um 00:00 UTC. Neu eröffnete kostenlose Konten können ihren ersten Dollar mit bis zu 0,10 USD pro fünf Minuten nutzen. [Authentifizierung](https://help.openalex.org/api/authentication/), [Preisstruktur](https://help.openalex.org/access/pricing/), [Kostenbeispiele](https://help.openalex.org/access/example-costs/) | Kostenloser Zugang ohne Prepaid-Guthaben und ohne Zahlungsprofil. Optionaler Schlüssel aus der Laufzeitumgebung über geschützten Header. Bei fehlendem Schlüssel bleibt die erste Cursor-Seite verfügbar und der Suchlauf weist die gekürzte Abdeckung aus. |
| Crossref | Kostenloser Public Pool ohne Registrierung. DOI-Einzelabruf 5/s, Filter und Suche 1/s, Nebenläufigkeit 1. Kostenloser Polite Pool mit hinterlegter Kontaktadresse. DOI-Einzelabruf 10/s, Filter und Suche 3/s, Nebenläufigkeit 3. Response-Header geben die betrieblichen Limits an. [Zugriff und Rate Limits](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/) | Public Pool als Voreinstellung. Polite Pool nur mit ausdrücklich konfigurierter Kontaktadresse. Metadata Plus bleibt deaktiviert. |

Beide Adapter starten mit je einer Anfrage pro Sekunde, einer gleichzeitig laufenden Anfrage und höchstens fünf Seiten pro Suchanfrage und Quelle. Eine niedrigere Anbietergrenze hat Vorrang. Bei vorübergehenden Fehlern gelten maximal zwei Wiederholungen mit `Retry-After` oder ansteigendem Warteintervall. OpenAlex `429` mit Grund `daily_budget` beendet den Anbieterabschnitt bis zum nächsten UTC-Tagesfenster. Verbrauch, Tagesrest, Wartefrist und Abbruchgrund werden im Suchlauf protokolliert. Zugangsdaten und Kontaktangaben werden vor dem Speichern oder Anzeigen aus Request-Informationen entfernt.

OpenAlex stellt seine eigenen Metadaten unter CC0 bereit. PDF und aus einer konkreten Fassung abgeleiteter Volltext unterliegen den für diese Kopie geltenden Bedingungen. Die Standortlizenz ist ein Prüfsignal, der Nachweis stammt vom Rechteinhaber oder Repositorium. [OpenAlex-Lizenzen](https://help.openalex.org/data/licenses/), [OpenAlex-Volltextzugang](https://help.openalex.org/access/fulltext/).

Crossref macht bibliografische Metadaten frei abrufbar. Bei Abstracts können Rechte beim Verlag oder den Autoren liegen. Ein Volltext- oder TDM-Link liefert einen Abrufweg. Speicherung, Verarbeitung und Weitergabe brauchen eine für den konkreten Zweck dokumentierte Erlaubnis. [Crossref-Lizenzhinweise](https://www.crossref.org/documentation/retrieve-metadata/), [Crossref TDM-FAQ](https://support.crossref.org/hc/en-us/articles/215750203-Researcher-FAQ).

## Kandidaten für die Datenzuordnung in Replikationen

| Datenanforderung | Mögliche Quelle | Bei der Machbarkeit zu prüfen |
|---|---|---|
| Historische Marktpreise | Bestehende Argos-Datenbasis | Instrumentenumfang, Zeitzone, Handelszeiten, Währung, verfügbare Historie und Behandlung ausgeschiedener Instrumente. [Argos-Datenquellen](../../DATENQUELLEN.md) |
| Makroökonomische Daten | Oracle, FRED und ALFRED | Veröffentlichungszeit und tatsächlich bekannte Fassung je Entscheidungstag. [Oracle-Vertrag](oracle-integration-contract.md), [ALFRED-Echtzeitperioden](https://fred.stlouisfed.org/docs/api/fred/realtime_period.html) |
| Unternehmensinformationen | SEC EDGAR | Zugangs- und Meldedatum, begleitende Korrekturen, Matching historischer Unternehmenskennungen und Rechte je Artefakt. [EDGAR-Daten-API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) |
| Akademische Faktorportfolios | Kenneth French Data Library | Faktorformel, Universum, Währung, Einheiten, Gewichtung und Datenstand. [Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/Data_Library.html) |
| Publizierte Renditeprädiktoren | Open Source Asset Pricing | Datenrelease, Portfolio- gegen Signaldaten, Frequenz und Nutzungsrechte. [Autorenprojekt](https://www.openassetpricing.com/), [Working Paper und Datensatz](https://www.federalreserve.gov/econres/feds/open-source-cross-sectional-asset-pricing.htm) |
| Alternative Daten, Handelskosten, Marktregime | Künftige Module Atlas, Hermes und Chronos | Verfügbarkeit und Vertrag offen. Datierung und Rechte, Kosten je Instrument und Ausführungszeitpunkt beziehungsweise reproduzierbare und zeitlich verfügbare Regimezuordnung sind gesondert nachzuweisen. |

Die Zuordnung speichert für jede Datenanforderung Originalquelle, möglichen Argos-Datensatz, Referenz oder Datei-Hash, Rechte, Felder, Frequenz, Zeitzone, Abdeckung, Zeit der Informationsverfügbarkeit, Vintage, Transformation und dokumentierte Abweichung. Der Status `exact`, `proxy` oder `unavailable` macht sichtbar, welche Replikationsart möglich ist. Aggregierte Faktor-Renditeserien erlauben Analysen publizierter Effekte. Eine praktische Adaption braucht zusätzlich instrumentenspezifische Daten, handelbare Symbole und überprüfbare Ausführungskosten.

## Einträge und Freigabe

Jede Quellenkonfiguration erhält `source_id`, Revision, Status, offizielle Dokumentations- und Konditions-URL, Prüfdatum, zulässige Hosts und Zugriffsmethoden, Authentifizierungstyp, aktuelle Limits, lokales Anfragebudget, zulässige Datenklassen und Aufbewahrungsregeln. Änderungen werden mit Wirksamkeitsdatum festgehalten. Ein Bezug zu Oracle erfordert zusätzlich den [Oracle-Integrationsvertrag](oracle-integration-contract.md).

Für ein konkretes Artefakt werden Fassung, ursprüngliche URL, gegebenenfalls geprüfte Ziel-URL, Abrufzeit, Größe, SHA‑256, Rechtebasis, Quellenbeleg und zulässiger Nutzungsumfang aufgezeichnet. Bei unbekannten Rechten bleiben bibliografische Metadaten und ein Link verfügbar. Dateien, kostenpflichtige APIs, institutionelle Datensätze, Weitergabe an KI-Anbieter und Veröffentlichung von Volltext sind jeweils eigene Nutzungen mit eigener Rechteprüfung. [Forschungsintegrität](research-integrity-policy.md), [Publikationsdatenmodell](publication-data-model.md).
