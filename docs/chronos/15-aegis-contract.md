# Aegis-Integrationsvertrag

**Entwurf v1.** Aegis erstellt eigenständige Prüfevidenz zu Datenintegrität, Statistik und wirtschaftlichem Mehrwert. Das vorhandene Tagesprotokoll ist auf `sma` und `trendkorb` mit einem bestimmten Parameter- und Holdout-Aufbau beschränkt. Die Diagnose `regimes` bietet kausale Gruppenvergleiche und liefert einen methodischen Ausgangspunkt. Für CHR-001 ist ein eigenes Prüfprofil für die registrierte Vergleichsstudie und den unabhängigen Prüfpfad erforderlich. [Tagesprotokoll](../../Aegis/protocol.py#L110) · [Regimediagnose](../../Aegis/extensions.py#L48) · [Betriebsgrenzen](../../Aegis/docs/aegis/betrieb.md)

| Vertragsbestandteil | Inhalt |
|---|---|
| Prüfauftrag | `contract_version`, `request_id`, Projekt, Profilversion, Zweck, Quittung der Vorregistrierung, genaue Run-/Modell-/Strategie-/Protokoll-/Datenreferenzen, Zielgrößen und Prüfzuständigkeit |
| Reproduzierbarkeit | Trainings- und Testgrenzen je Fold, Punktverfügbarkeitsbelege, Daten- und Kalenderhash, Adapter/Code und Umgebung, Seed, Metriken, Toleranzen, vorgesehene Kosten und Platzierungszeitpunkte |
| Statistik | Feste Testfamilie und Schutzgrenze, Fallzahlen und Abhängigkeit, Effektgröße und Unsicherheit, Ausschlussregeln, registrierte Konsequenzen bei fehlenden Belegen |
| Wirtschaftlichkeit | Baseline und gematchte Kontrollen, Exposition, Turnover, Kosten, Paarung auf denselben Sitzungen, wirtschaftlicher Mindestnutzen und getrennte Auswertung von Drift und Kostenstress |
| Prüfoutput | Test-ID, Ebene `statistical`, `predictive` oder `economic`, Status und Grund, beobachtete Hashes, Ergebnisse/Intervalle, erwartete und tatsächlich ausgeführte Prüfungen, Audit- und Artefaktreferenzen |

Die prädiktive Prüfung benennt den Zielzustand und das zulässige Informationsset. Für das erste regelbasierte Profil sind echte Prognose- oder Kalibrierungsaussagen nur mit einer registrierten Prognose und realisiertem Ziel möglich. Das Abdeckungsmanifest führt ausgelassene und nicht anwendbare Prüfungen mit Grund und registriertem Pflichtstatus. `NOT_EVALUATED` bezeichnet dort fehlende Ausführung. Fehlt bei einem ausgewerteten Pflichtvergleich die nötige Evidenz, lautet das Prüfergebnis `inconclusive` oder bei verletzten Voraussetzungen `invalid`.

## Unabhängige Prüfkette

1. Aegis verifiziert den eingefrorenen Studienentwurf, seine Zeitgrenzen, Umfang der Variantenhistorie und die Hashes. Ein vollständiger Versuchssatz oder explizit unbekannte historische Vollständigkeit wird dokumentiert.
2. Der Prüfer rekonstruiert Stichproben, Features und Entscheidungspfade anhand der deklarierten Regeln. Future Mutation prüft auch Normalisierung, Training und Publikationsverfügbarkeit. Die Referenz prüft zusätzlich Positionen, Ausführung, Kosten und gepaarte Ertragskennzahlen.
3. Aegis entscheidet je benanntem Test `pass`, `fail`, `inconclusive`, `invalid` oder `aborted`. Forschungszweck, Schutzmodus, Prüferunabhängigkeit und Aussagegrenzen erscheinen im Ergebnis.
4. Der getrennte Validator schreibt über Mnemosyne `store_validation` einen `validation_result` mit `contract_version`, `record_type`, stabiler `id`, `created_at`, exakter terminaler `run`-Referenz und `payload` inklusive `test` und `status`. Die Wiederholung derselben Nachricht liefert dieselbe Quittung. Eine berichtigte Prüfung trägt eine neue fachliche Identität und verweist auf den vorherigen Beleg.
5. Für die Chronos-Anzeige werden nur im Zugriffsscope zulässige Prüfbelege publiziert. `publish_validation_summary` ist derzeit auf bestandene Prüfungen für Läufe außerhalb von `fixture` und `final_holdout` begrenzt. Für autorisierte Anzeigen negativer, synthetischer oder anderweitig eingeschränkter Prüfungen braucht es eine gesondert geprüfte Ausgaberegel. Bis dahin zeigt Chronos einen offenen Anzeigezustand mit dem zulässigen Hinweis zur Verfügbarkeit.

Wiederverwendbar nach Profilprüfung sind Aegis-Future-Mutation, Random Timing, HAC, Block-Bootstrap, die Laborlogik und die unabhängige Ausführungsreferenz. Die vorhandene Matchingmethode und Referenzsimulation müssen zur CHR-001-Einheit und zum festgeschriebenen Ausführungsmodell passen. [Validierung](../../Aegis/validation.py) · [Statistik](../../Aegis/statistics.py) · [Ausführungsreferenz](../../Aegis/verification.py) · [Evidenzeingang](../../Mnemosyne/integration.py#L109)

## Schutz und Abnahme

Chronos übergibt für eine spätere Bestätigung nur registrierte Aufträge und freigegebene Artefaktreferenzen. Geschützte Datenverarbeitung und Einmalverbrauch liegen beim autorisierten Worker. Mnemosynes eigener realer Holdout-Pfad ist gesperrt. Die betriebliche Trennung von Host-Identitäten, Dateirechten, Register und Ausgabe sowie die Historie bisheriger Datenzugriffe brauchen eine eigene Abnahme. CHR-001 läuft im MVP explorativ. Ein technisch erfolgreiches Fixture begründet keine wirtschaftliche Bestätigung oder Orderfreigabe. [Aegis-Holdout](../../Aegis/lifecycle.py#L57) · [Mnemosyne-Holdout](../../Mnemosyne/integration.py#L196)

Vertragstests prüfen Version, falsche Rolle, veränderte Artefakte, negativen und unklaren Endzustand, Quittungsverlust, fehlende Prüfdeckung, eingeschränkte Sicht und Trennung der Datenmodi. Das Fixture enthält mindestens einen absichtlichen Zeitfehler und ein Nullszenario, das einen positiven Regimebericht gerade nicht rechtfertigt.
