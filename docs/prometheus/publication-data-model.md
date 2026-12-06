# Publikationsdatenmodell

**Bestätigt.** Mnemosyne kennt den nativen Objekttyp `publication` mit den Pflichtfeldern `citation` und `locator`. `Registry.define(..., prior=...)` hängt eine Fassung an dasselbe Objekt an. Der vorhandene Vertrag definiert weder fachliche DOI-Eindeutigkeit noch die Zusammenführung von Preprints und Journalartikeln. [Bestandsregister](../../Mnemosyne/registry.py)

## Vorgeschlagenes Profil v1

| Objekt | Identität und Felder |
|---|---|
| Werk | Opake Mnemosyne-ID, stabiler fachlicher Schlüssel wie `PRO-PUB-0001`, `schema_version`, fachliche `work_revision`, `citation`, `locator`, bevorzugte Fassung, Taxonomieversion und Provenienz. Titel und Autoren sind fachliche Metadaten mit Quellen. |
| Publikationsfassung | `edition_id` im Werk, `edition_revision`, Typ `preprint`, `working_paper`, `journal_article` oder `other`, Publikationsdatum mit Genauigkeit, Publikationsorgan, Autorenschaft, verifizierte Identifikatoren, Veröffentlichungs- und Peer-Review-Status mit Beleg. Eine neue bibliografische Ausgabe erhält bei gesicherter Zuordnung ihre eigene `edition_id`. |
| Quellenbefund | `provider`, Anbieter-Datensatz-ID, verifizierte Quell-URL, `retrieved_at` (UTC), Quellenstand sofern vorhanden, Abrufhash, Normalisierungsprofil und Herkunft einzelner Felder. Widersprüchliche Angaben bleiben als Befunde erhalten. |
| Korrektur oder Rückzug | Typisierte Beziehung `corrects`, `retracts` oder `supersedes`, genaue Zielausgabe, Beleg, geprüfter Status und Zeitstand. Eigenständig publizierte Hinweise können einen eigenen Datensatz und DOI besitzen. |
| Datei | Genaue Publikationsfassung, zugelassene Abrufquelle, Medienformat, Bytezahl, SHA-256, Lizenznachweis, Abrufzeit, unveränderliche Artefaktreferenz und Aufbewahrungsklasse. |
| Wissenschaftliche Analyse | Versionierte Verweise auf Claims, Methoden, Formeln, Annahmen, Einschränkungen, Zitationen, Widersprüche und Replikationen. Die Fachobjekte behalten ihre eigene Identität und Provenienz. |

`{id, version, sha256}` fixiert ein Objekt im Mnemosyne-Register. Felder auf eine Originalstelle enthalten zusätzlich `edition_id`, `edition_revision` und bei Datei-Extraktionen den Hash der geprüften Datei. Die historische Publikationsfassung, ihre Metadatenkorrektur und ein erneuter technischer Abruf sind unterschiedliche Vorgänge. Ein neuer Abruf derselben Metadaten kann einen Abrufbeleg ergänzen. Eine fachlich geänderte Aussage oder Zuordnung erzeugt eine neue Fassung mit Vorgängerbezug.

### Abgleich und Versionierung

1. Verifizierten DOI ohne Resolver-URL oder `doi:`-Präfix indexieren und die ASCII-Buchstaben kleinschreiben. Das Originalformat bleibt im Quellenbefund. Escapes werden einmal an der URL-Grenze dekodiert. Zeichen im eigentlichen DOI bleiben erhalten. arXiv-Basis-ID und `vN`, OpenAlex-Work-ID und sonstige Anbieter-IDs besitzen getrennte Namensräume.
2. Derselbe verifizierte Identifikator derselben Namespace-Klasse löst dieselbe bibliografische Ausgabe auf. Ein gleichzeitiger Konflikt mit einer anderen belastbaren Zuordnung erzeugt einen Review-Fall. Quellseitig behauptete Beziehungen zwischen Ausgaben werden als solche gespeichert und geprüft.
3. Explizite und geprüfte Beziehungen zwischen verschiedenen DOIs dürfen mehrere Ausgaben einem Werk zuordnen. Titel-, Autoren- oder Datumsähnlichkeit erzeugt einen Vorschlag für eine menschliche Prüfung. Eine Zusammenführung oder Auftrennung ist als Entscheidung mit Beleg, Akteur, Zeit und den alten Referenzen auditierbar. Versionierte Referenzen bleiben auflösbar.
4. Evidenzzählung erfolgt auf der geprüften Werkidentität und bei bekannten gemeinsamen Daten oder Studiendesigns zusätzlich nach der Evidenzherkunft. Ein Preprint und der zugehörige Journalartikel steuern gemeinsam höchstens ein Werk zur Zahl unabhängiger Bestätigungen bei. Strittige Identitätsfälle werden in Zählungen explizit ausgewiesen.
5. Ein Rückzug markiert den betroffenen Stand, bewahrt ältere Zitate und sperrt die aktuelle Verwendung als unqualifizierten Beleg. Berichte mit alten Fassungen zeigen den später festgestellten Status neben dem historischen Stand. Korrekturen führen vor Wiederverwendung zu einem Review betroffener Extraktionen.

### Unbekannte Angaben und Rechte

Datumsangaben tragen `day`, `month`, `year` oder `unknown` als Genauigkeit. Offener Volltextzugang, archivierungsfähige Lizenz, Peer Review, publizierter Code und verfügbare Daten haben getrennte Zustände `verified`, `unavailable` und `unknown` samt Beleg. Veröffentlichungsstatus und Datum können von Quelle zu Quelle abweichen. Ein DOI, Journalname oder Anbieter-Link allein belegt weder Peer Review noch eine Speichergenehmigung. Dateien werden bei dokumentierter Berechtigung erfasst. Metadaten genügen zur Registrierung eines Werks, solange Volltext- und Extraktionsstatus ausgewiesen sind.

**Offen.** Quellenpriorität und Schwellen für Dublettenhinweise anhand eines gehaltenen Testkorpus mit bekannten Versionen, Namensgleichheiten, Korrekturen und Rückzügen festlegen. [Datenbankschema](database-schema.md) · [Mnemosyne-Vertrag](mnemosyne-integration-contract.md)
