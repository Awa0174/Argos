# Oracle-Integrationsvertrag

**Entwurf für den Makroausbau.** Oracle ist die gemeinsame Herkunft für Wirtschaftsdaten und deren historische Versionen. Der Markt-Pilot CHR-001 benötigt keine Makroabfrage. Oracle enthält bereits Fed- und FRED-/ALFRED-Ingestion, MySQL-Vintages und `vintage_value` für eine Reihe und Referenzperiode. Das vorhandene Oracle-v1-Schema umfasst Quellen, Dokumente, Ereignisse, Hypothesen und Prüfnachrichten. Ein Makro-Snapshot-Batch und seine Übergabe an Chronos fehlen in diesem Vertrag. [Vintage-Auswahl](../../Oracle/ingestion.py#L391) · [Datenmodell](../../Oracle/docs/oracle/datenmodell.md) · [Oracle-v1-Schema](../../Oracle/contracts/v1/oracle.schema.json)

## Vorgeschlagenes Leseprofil

| Gruppe | Pflichtinhalt |
|---|---|
| Anforderung | Vertragsversion, zulässige Serien/Quellversionen, benötigte Perioden, Modus `historical_reconstruction` oder `prospective_replay`, `information_cutoff`, fester Oracle-Archivstichtag und Konfigurationsreferenz |
| Beobachtung | Serien- und Beobachtungs-ID, Referenzperiode, Wert oder Fehlgrund, Einheit und Skalierung, Vintage-ID und Quellgültigkeitsintervall, `available_at`, `recorded_at`, Zeitbasis, Belegreferenz und ggf. zusätzliche lokale Erfassungs- bzw. Verarbeitungsgrenze |
| Snapshot | Schema-Version, exakt aufgelöste Anfrage, feste Reihenfolge, Daten- und Quellenmanifest mit SHA-256, enthaltene bzw. fehlende Perioden, Nutzungsrechte, Snapshot-ID und Herausgabezeit |
| Fehler | Fehlende oder widersprüchliche Fassungen, ungeklärte Zeitschranke, abgemeldete Serie, unzureichende Abdeckung, Einheitenkonflikt oder Oracle-Verfügbarkeit. Keine Ausweichwahl auf den neuesten Wert. |

Der historische Modus verwendet die jüngste fachlich zulässige Vintage der Referenzperiode mit `available_at <= information_cutoff` und `recorded_at <= archive_cutoff`. Der Archivstichtag ist gepinnt und kann bei einer historischen Rekonstruktion nach dem simulierten Fachstichtag liegen. Im prospektiven Replay muss zudem die lokale Verfügbarkeit einschließlich Erfassung und Verarbeitung bis zur tatsächlichen Entscheidung nachgewiesen sein. Später eingespielte Korrekturen bleiben in neuen Artefaktversionen erhalten. Die im Oracle-Ingest verwendete konservative Grenze für ALFRED-Datumsangaben ist Beginn von D+2 UTC (`alfred_day_safe`). Datum, Zeitbasis und Freigabezeit werden unverändert mitgegeben.

Der vorgeschlagene Adapter nutzt einen autorisierten, reproduzierbaren Batch-Export aus der Oracle-Schnittstelle. Ein einzelner Aufruf von `vintage_value` ist ein Ausgangspunkt. Die Funktion liefert noch kein vollständiges Exportmanifest samt Quellen- und Einheitenbelegen. Der Export braucht eine konsistente Sicht für alle Zeilen eines Snapshots. Oracle hält Rohbelege und Zugänge. Chronos registriert nur die benötigten, freigegebenen Snapshotdaten und Transformationen in Mnemosyne.

Chronos bindet niedrigfrequente Makroregime an die letzte zulässige Veröffentlichung mit numerischer Einheitenregel, definierter Maximalalterung und eigenem Beobachtungshorizont. Eine aufgefüllte Tageszeile zählt weiterhin als derselbe Makrostand. Fehlende, alte oder nicht eindeutig belegte Dimensionen ergeben ein begründetes `UNKNOWN`.

Die Abnahme verlangt Tests mit Veröffentlichung nach Marktschluss, verspätetem Import, Revision, Konflikt bei gleichem Vintage-Tag, fehlendem Wert, abgelaufener Gültigkeit und Future Mutation auf späteren Fassungen. Die Live-Verfügbarkeit eines Oracle-Endpunkts, konkrete Serienrechte und vollständige Historien müssen vor Einsatz belegt werden. [Oracle-Ingestionstests](../../Oracle/tests/test_ingestion.py) · [PIT-Protokoll](07-point-in-time-data.md)
