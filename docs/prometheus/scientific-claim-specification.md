# Wissenschaftliche Claims und Fundstellen

**Phase 0 · Entwurf v1.** Ein `publication_claim` ist eine überprüfbare Aussage, die einer konkreten Publikationsfassung zugeschrieben wird. Mnemosyne verwaltet ihre kanonische Referenz und Versionshistorie. Der vorhandene `Knowledge.claim` setzt mindestens ein aus einem Argos-Lauf abgeleitetes `finding` voraus. Für Literaturclaims wird deshalb der neue Modul-Datensatztyp `publication_claim` mit eigener Validierung vorgeschlagen. [Mnemosyne-Integrationsvertrag](mnemosyne-integration-contract.md).

## Fachliches Schema

| Feld | Inhalt |
|---|---|
| `contract_version`, `record_type`, `id`, `version` | Vertragsversion `1`, Typ `publication_claim`, stabiler Prometheus-Schlüssel `PRO-C-…` und positive Claim-Version. Mnemosyne liefert zusätzlich seine persistente Versionsreferenz. |
| `publication_ref`, `edition_id`, `edition_revision`, `previous_ref` | Exakte Mnemosyne-Referenz `{id, version, sha256}` des Publikationsobjekts und Ausgabe innerhalb dieser Objektversion. Bei revidierten Claims zusätzlich die exakte Vorgängerreferenz. |
| `statement`, `claim_type` | Möglichst präzise, neutrale Paraphrase einer einzelnen Aussage. Typ `empirical`, `methodological`, `theoretical` oder `causal`. Eine kausale Formulierung wird ausdrücklich den Autoren zugeschrieben. |
| `research_question`, `mechanism`, `scope` | Forschungsfrage, ökonomischer oder statistischer Mechanismus und Geltungsbereich mit Markt, Instrumentenklasse, Stichprobe, Zeitraum, Frequenz und Zeithorizont, soweit belegt. |
| `reported_effect` | Zielgröße, Richtung, numerischer Wert, Einheit, Vergleichsgruppe oder Benchmark, Konfidenzintervall, Signifikanzniveau, Methode und Kostenbasis, jeweils soweit berichtet. Brutto und netto bleiben unterscheidbar. |
| `data_requirements`, `assumptions`, `limitations`, `unknowns` | Berichtete Daten, Modellannahmen und Einschränkungen. Fehlende Informationen erhalten einen expliziten Status und einen Grund. |
| `source_locations` | Mindestens eine nachprüfbare Fundstelle. Kopie, Locator und Interpretationsstatus folgen dem unten beschriebenen Format. |
| `extraction` | Werkzeug- und Schemaversion, Zeitpunkt, optional Modell-/Promptversion, Kontext, Prüfflaggen und Reviewentscheidung mit Rollenkennung und Zeit. |
| `review_status`, `replication_status`, `applicability_status` | Getrennte Status für Extraktion, Argos-Untersuchung und praktische Übertragbarkeit. |
| `research_refs` | Optionale exakte Referenzen auf registrierte Replikationspläne, Läufe, zugängliche Aegis-Nachweise und daraus abgeleitete Argos-Erkenntnisse. |

Der Payload enthält pro Feld eine überprüfbare Verknüpfung zu Fundstellen oder einen begründeten Status für fehlende Informationen. `not_reported` bedeutet, dass die geprüfte Fassung die Information offenlässt. `not_accessible` bedeutet, dass die einschlägige Fassung oder Fundstelle unter den dokumentierten Zugangsbedingungen fehlt. `ambiguous` bezeichnet mehrere plausible Lesarten. `not_applicable` verlangt eine fachliche Begründung.

## Fundstellen und Dokumentverarbeitung

- Jede Referenz bindet sich an `publication_ref`, `edition_id` und `edition_revision`. Für Volltext enthält sie eine autorisierte `artifact_ref` oder dokumentierte Versionskennung, jeweils mit Datei-SHA‑256 und Quellen-URL. Zugang und Rechte sind je Fassung zu prüfen. [Quellenregister](scientific-source-registry.md), [Publikationsdatenmodell](publication-data-model.md).
- Ein PDF-Locator enthält den nullbasierten Datei-Seitenindex sowie die gedruckte Seitenbezeichnung, falls vorhanden. Abschnittspfad, Formelnummer oder Tabellenname, Zeile, Spalte, Fußnote und Einheit ergänzen je nach Inhalt den Locator. Bei HTML werden stabile Abschnittskennung oder Anker und Abrufstand verwendet. Metadaten-/Abstract-Fundstellen benennen Provider, Feld, Datensatzversion oder Abrufzeit und begrenzen den prüfbaren Geltungsbereich.
- Titel, Autoren und Abstract, Forschungsfrage, Formeln, Variablen, Daten, Tabellen, Methoden, Ergebnisse, Einschränkungen, Anhänge, Referenzen und Codehinweise sind einzeln rückverfolgbar. Ein kurzer Textausschnitt darf sich nur auf klar erlaubte Nutzung stützen. Fachliche Paraphrase und Locator reichen für den Regelfall.
- Erkennung und Interpretation erhalten eigene Prüfmerkmale. OCR, schlecht lesbare Vorzeichen, Indizes, Skalen, Dezimaltrennzeichen, Spaltengrenzen oder Fußnoten erzeugen `needs_review`. Ein Reviewer prüft Wert, Einheit und Geltungsbereich visuell gegen dieselbe Fassung. Ohne verifizierten Anker bleibt der Eintrag ein Entwurf.

## Formale Beschreibung einer Formel

Für eine einfach lineare Renditegleichung werden die genaue Schreibweise, Quelle, Eingaben, Ausgaben, Zeitindex und verfügbare Information zum Entscheidungszeitpunkt erfasst. Eine Variablenspezifikation nennt Bedeutung, Dimension, Einheit, Filter, Berechnung, Schätzer, Refit-Fenster und Annahmen zur Fehlerstruktur, soweit berichtet. Jede gewählte Ergänzung steht als dokumentierte Abweichung im Replikationsprotokoll. Fehlende kritische Definitionen blockieren eine originalgetreue Reproduktion.

| Synthetisches Symbol | Zu klärende Bedeutung |
|---|---|
| `r[i,t+1]` | Renditedefinition, Instrument, Prognosehorizont und Verfügbarkeit des Zielwerts |
| `X[i,t]` | Vor dem Handel belegbar verfügbare Merkmale mit Quelle, Verzögerung und Revisionen |
| `alpha`, `beta` | Schätzer, Trainingsfenster, Regularisierung und Parameterstabilität |
| `epsilon[i,t+1]` | Fehlerannahmen, Abhängigkeit und Standardfehlerverfahren |

Die geplante Ablage behandelt Formeln als strukturierte Daten. Eine freigegebene Implementierung benötigt ein geprüftes formales Verfahren und mathematische Referenztests. [Replikationsspezifikation](replication-specification.md), [Sicherheitsmodell für Forschungscode](research-code-security-model.md).

## Status, Beziehungen und Änderungen

| Achse | Vorgeschlagene Werte und verantwortliche Stelle |
|---|---|
| Extraktionsstatus | `draft`, `needs_review`, `verified`, `rejected`, `superseded`. Ein menschlicher Reviewer bestätigt die Übereinstimmung mit der Fundstelle. |
| Replikationsstatus | `untested`, `registered`, `completed`, `invalidated`. Status und Ergebnis stammen aus referenzierten Mnemosyne-Läufen. Bei mehreren Läufen werden die Ergebnisse je Untersuchungsart und Stichprobe erhalten. |
| Praktische Übertragbarkeit | `unassessed`, `context_specific`, `not_supported`, `inconclusive`. Voraussetzung sind explizite Instrumenten-, Daten- und Kostenannahmen mit verknüpftem Evidenzbericht. |

Fundstellen zu Beziehungen erfassen `mentions`, `uses_method`, `extends`, `criticizes`, `supports` oder `contradicts` jeweils zwischen exakten Fassungen oder Claims. Aussagen über Unterstützung oder Widerspruch brauchen geprüfte, vergleichbare Geltungsbereiche und einen Beleg für die Interpretation. Mehrere Versionen desselben Werks, überlappende Stichproben, replizierter Code und gemeinsame Autorenschaft werden bei der Beurteilung der Unabhängigkeit offengelegt.

Korrekturen und Rückzüge bleiben als nachvollziehbare Änderungsereignisse erhalten. Eine neue Fassung löst eine Quellenprüfung aus. Korrigierte Claims erhalten eine neue Revision, abhängige Protokolle oder Berichte behalten ihre ursprüngliche Referenz und zeigen einen Hinweis auf die Neubeurteilung. Die ursprüngliche Fassung und das ursprüngliche Ergebnis bleiben auditierbar.
