# API-Spezifikation

**Vorschlag.** Die erste ausführbare Version nutzt typisierte lokale Python-Operationen und ein CLI. Das Dashboard erhält dieselben autorisierten Leseprojektionen. Für eine HTTP-Fassade gilt die vorgeschlagene Basis `/api/prometheus/v1` auf Loopback. Routen in der Tabelle sind relativ zu dieser Basis. Die lokalen Mnemosyne- und Oracle-Transporte bleiben eigene Schnittstellen. [Mnemosyne-Server](../../Mnemosyne/server.py) · [Oracle-Dashboard](../../Oracle/server.py)

| Methode und Pfad | Eingabe und Rückgabe |
|---|---|
| `POST /literature/search` | `project`, Suchprofil samt Version, eingegrenzte Suchbegriffe, Anbieter aus dem Quellenregister, Zeitraum und Ergebniskontingent. Startet einen budgetgeprüften Auftrag. Antwort `202` mit `job_id` und Statuslink. |
| `GET /jobs/{id}` | Fehler und Fortschritt eines sichtbaren Auftrags mit Fixierung auf das Suchprofil bzw. die angeforderte Publikationsfassung. Enthält kanonische Referenzen und anbieterspezifische Teilausgänge, sobald vorhanden. |
| `GET /publications` | Autorisierte Literaturliste mit optionaler Taxonomie-, Status- und Datumsfilterung, stabiler Reihenfolge, Archivstand und Cursor. |
| `GET /publications/{id}` | Aktueller oder mit `version` angeforderter Stand samt Werk, Ausgaben, Identitätsbelegen, Zugangsstatus und Reviews. Liefert jeweils die kanonische Referenz. |
| `POST /publications/{id}/screen` | `project`, erwartete Publikationsfassung und Bewertungsprofil. Persistiert Auswahl und Gründe als versionierte Entscheidung. |
| `POST /publications/{id}/extract` | `project`, genaue Publikationsfassung, geprüfte Artefakt-ID, Extraktionsprofil. `202` mit Job-Quittung. Ausgabe enthält Fundstellen, Unsicherheit und Prüfanlässe. |
| `POST /publications/{id}/review` | `project`, Zielversion, Review-Art, Rubrikversion und dokumentierte Entscheidung. Kritische Formeln, Tabellen und Methodenpunkte verlangen eine berechtigte menschliche Review-Entscheidung vor Registrierungsreife. |
| `GET /publications/{id}/claims` | Filter über die gewählte Werk-/Ausgabefassung und die genaue Claim-Version. Zeigt Autorenbehauptung, Extraktionsprüfung und Forschungsevidenz als getrennte Statusfelder. |
| `POST /replications` | `project`, Publikations- und Claim-Referenz, Replikationsart, Typ des Forschungszwecks, Spezifikationsentwurf und Datenanforderungen. Liefert Entwurfsreferenz mit fachlichen Blockern. |
| `GET /replications/{id}/feasibility` | Versionierter Machbarkeitsstand mit Daten, Rechten, Zeitstand, benötigtem Code, Handelsausführung bei einschlägigen Studien, offenen Punkten und Begründung der empfohlenen Replikationsart. `pending` steht für eine noch offene Prüfung. |
| `POST /replications/{id}/register` | Exakte freigegebene Spezifikations-, Hypothesen-, Protokoll- und Datensatzreferenzen sowie autorisierte menschliche Entscheidung. Erfolg erst mit dauerhaftem Mnemosyne-Commit-Beleg. Die Operation friert den Stand ein. Die nachgelagerte Ausführung benötigt einen zugelassenen Forschungsworker. |
| `GET /replications/{id}/comparison` | Autorisierte Kennzahlen und Vergleichsversion mit Einheit, Originalfundstelle, Lauf-/Validierungsreferenz, Unsicherheit, Abweichungen und Auswertungsstatus. Beide Seiten der Vergleichsgröße sind explizit beschriftet. |
| `POST /hypotheses/propose` | Spätere Ausbaustufe. Erzeugt einen belegten Entwurf mit Duplikathinweisen und vorläufigem Forschungsdesign. |
| `GET /reports/{id}` | Versionierter freigegebener Bericht, gegebenenfalls autorisierte Artefaktreferenz und Prüfsumme. |

## Vertragskonventionen

- `schema_version: 1` und `project` stehen in Schreibnachrichten. Alle Schlüssel sind typisiert und auf zulässige Felder beschränkt. Zeiten verwenden RFC 3339 in UTC und behalten Quellenpräzision bei. Forschungsreferenzen verwenden `{id, version, sha256}` mit einem vollständigen Hash. Unbekannte Angaben tragen einen typisierten Fehlgrund.
- Jeder Schreibbefehl trägt `Idempotency-Key`. Der Dienst bindet ihn an Akteur, Projekt, Operation und Request-Hash. Wiederholungen mit identischem Inhalt liefern dieselbe Quittung. Veraltete `expected_version` und Schlüssel mit abweichenden Bytes ergeben `409`. Bei `202` beschreibt der Auftrag seine tatsächlichen Zustände `queued`, `running`, `completed`, `partial`, `blocked`, `failed` oder `aborted` unabhängig vom Forschungsurteil.
- Fachliche IDs bleiben in Benutzeroberflächen sichtbar. `{id}` im Pfad ist die opake Ressourcen-ID aus der Quittung oder der Leseprojektion. Daten- und Artefaktzugriff erfolgen ausschließlich über registrierte Kennungen und versionierte Manifest-Scopes. Rollen werden serverseitig bestimmt. Schreibanfragen verwenden registrierte Quellenprofile und Artefakt-IDs.
- HTTP authentifiziert vor Auflösung der Aktion, bindet Projekt und Rollen serverseitig, beschränkt Host/Origin und schützt zustandsändernde Browseraufrufe vor CSRF. Lesersitzung, Redaktions-/Review-Rolle und Hintergrundworker erhalten minimal benötigte Rechte. Antworten filtern vertrauliche Details, halten Rohtext isoliert und liefern sichere Ansichten für unzuverlässige Metadaten.
- Dashboard-Listen tragen den Quellstand und gegebenenfalls Lade-, Leer-, Teilausfall- und Prüfstatus. Cursor sind an Filter, Sicht und Snapshot gebunden. Suchaufträge mit abgeschalteten Providern, ausgeschöpftem Budget oder fehlenden Rechten geben die jeweiligen Gründe an.

### Fehlerprofil

| HTTP | Code | Bedeutung |
|---|---|---|
| `400`, `422` | `invalid_input`, `missing_provenance` | Nachricht widerspricht dem Format oder fachliche Voraussetzungen sind unvollständig. |
| `401`, `403`, `404` | `unauthenticated`, `forbidden`, `not_found` | Der serverseitige Akteur fehlt, die Aktion ist unzulässig oder die Ressource ist unbekannt bzw. außerhalb des Sichtbereichs. |
| `409` | `version_conflict`, `invalid_transition` | Version, Idempotenz oder Reihenfolge kollidiert mit dem gespeicherten Zustand. |
| `429` | `rate_limited`, `budget_exhausted` | Geschütztes Anfragelimit oder Kostenlimit erreicht. Wiederholungszeitpunkt erscheint, sofern bestimmt. |
| `503` | `unavailable` | Abhängigkeit vorübergehend nicht nutzbar. Erneute Zustellung verwendet dieselbe Idempotenz-ID. |

Fehlerantworten enthalten `schema_version`, `code`, sichere Meldung, `request_id` und bei Eignung Feldfehler bzw. Leitgrund. Eine Schreibquittung enthält `request_id`, Commit-Zeit und die gespeicherte Referenz oder eine Auftrags-ID, mit der dieser Commit später überprüft werden kann. Ausführung, Aegis-Prüfung und Ausgabensteuerung haben operative Schnittstellen und werden aus dem Dashboard lediglich passend zur Rolle angezeigt. [Mnemosyne-Vertrag](mnemosyne-integration-contract.md) · [Aegis-Vertrag](aegis-integration-contract.md) · [Oracle-Vertrag](oracle-integration-contract.md)
