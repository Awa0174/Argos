# Oracle-Integrationsvertrag

**Bestätigt.** Oracle speichert Wirtschaftsdaten, Ereignisse und Belege mit getrennter fachlicher Verfügbarkeit und Aufnahmezeit. `ingestion.vintage_value(db, series, period, available_at, recorded_at)` liefert den jüngsten zulässigen FRED-/ALFRED-Stand und meldet gleichrangige widersprüchliche Quellenwerte. `knowledge.event_analysis` und `graph_paths` unterstützen Stichtage für Ereignis- und Beziehungsprojektionen. Der Dashboard-Endpunkt `/api/state` ist eine Betriebsprojektion. Der bestehende JSON-Vertrag v1 definiert `source`, `document`, `event`, `hypothesis`, `validation_request` und `validation_result`. [Datenmodell](../../Oracle/docs/oracle/datenmodell.md) · [Vintage-Abfrage](../../Oracle/ingestion.py) · [Wissensabfragen](../../Oracle/knowledge.py) · [JSON Schema](../../Oracle/contracts/v1/oracle.schema.json)

## Vorgeschlagenes Leseprofil v1

| Operation | Eingaben und Ausgabe |
|---|---|
| `read_macro_vintage` | `series_id`, Referenzperiode, fachliches `as_of`, archivbezogenes `ledger_as_of`, Modus und erlaubtes Projekt. Antwort mit Wert und Einheit, Vintage-ID und Quelltag, Quellbeleg, Datenstand, Zeitbasis sowie erster belegter Verfügbarkeit und Aufnahmezeit. |
| `read_event_snapshot` | Oracle `event_id`, ggf. exakte Fassung, beide Stichtage und Modus. Antwort mit Event-Version, Status, relevanten Belegen, Zeitgenauigkeit, Freigabeklasse und Fassung/Beleg-Hashes. |
| `export_input_manifest` | Geprüfte operative Exportfunktion für die zuvor autorisierte Projektion. Das Manifest enthält Quell-, Transformations- und Exportversion, exakte Versionsreferenzen, Nutzungsrechte, Hash der Exportbytes, beide Stichtage, bei Zeitreihen Einheit/Frequenz und relevante Sitzungsregeln. |

Der lokal vertrauenswürdige Adapter nutzt schmale Oracle-Lesefunktionen, aus denen ein versioniertes Exportprofil entsteht. Die vorhandene Einzelabfrage ist Ausgangspunkt, während vollständige Exportprovenienz eine zusätzliche autorisierte Projektion benötigt. Oracle bleibt Herkunftsautorität, Mnemosyne registriert das referenzierbare Exportmanifest, Prometheus verknüpft es mit dem wissenschaftlichen Datenbedarf. Das öffentliche DSR-Zahlenbeispiel verwendet ausschließlich publizierte Eingaben. Oracle-Daten sind für spätere makroökonomische Fragestellungen vorgesehen.

### Zeitstand und Fehler

Für eine historische Rekonstruktion gilt `available_at <= as_of` und `recorded_at <= ledger_as_of`. Die Wiederholung derselben Machbarkeitsprüfung verwendet exakt dieselben Stichtage und Datensatzversionen. Für den prospektiven Replay muss die Fassung zum Entscheidungszeitpunkt bereits lokal beobachtet, aufgenommen und für Ereignisse fertig verarbeitet sein. Benötigte Belege erfüllen dieselbe Bedingung. Bei Tagesauflösung gelten dokumentierte zulässige Grenzen mit Quellzeitzone und Sitzungsregel. Ein fehlender oder widersprüchlicher Stand wird als `unknown_availability`, `source_conflict` oder `not_found` zurückgegeben. Technische Fehler sind `unavailable`, unzulässige Abfragen `forbidden` oder `invalid_input`. Der Adapter kennzeichnet spätere Revisionen und friert historische Ergebnisse auf der Ursprungsfassung ein.

Der geplante Adapter braucht eine Leseberechtigung auf die vereinbarte Projektion. Datenbankadministration, Quellabruf mit fremden Schlüsseln, Oracle-Schreiboperationen und Oracle-KI-Analysen gehören zum Oracle-Betrieb. Diagnose und Replay verwenden einen synthetischen Testexport bzw. freigegebene Referenzen. Lizenz- und Rechtebelege reisen mit der Provenienz.

**Offen.** Exportprofil mit Oracle-Version, freigegebenen Serien, Zeitbasis und Lizenzfeldern abstimmen. Ein Integrationstest muss eine Revision nach dem Entscheidungsstichtag und einen Wechsel des Archivstichtags korrekt behandeln. [Oracle-Vertrag](../../Oracle/docs/oracle/integration.md) · [Mnemosyne-Vertrag](mnemosyne-integration-contract.md)
