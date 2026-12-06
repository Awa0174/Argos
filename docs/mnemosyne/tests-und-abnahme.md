# Test Strategy

## Bestandsprüfung

Aus dem Ordner `trading_ki` ausgeführt. Die Testzahlen zählen die vom Runner übersprungenen Fälle mit.

```powershell
.\.venv\Scripts\python.exe -B -m unittest test_laufzettel test_validierung test_oberflaeche_daten echtdaten.test_echtdaten
.\Oracle\.venv\Scripts\python.exe -B -m unittest discover -s Oracle/tests
```

Argos meldete 178 Tests, davon einen übersprungen. Oracle meldete 39 Tests, davon sieben übersprungen. Beide Läufe waren erfolgreich. Oracle-MySQL-Integration ist opt-in und wurde in diesem Audit nicht ausgeführt. Argos meldete bestehende pandas-Deprecation-Warnungen. Hashprüfungen der Forschungsdateien sind im [Inventar](audit.md#inventar-der-verfügbaren-forschungsdaten) dokumentiert.

## Implementierungsnachweise

| Prüfung | Beobachtung |
|---|---|
| Argos-Einstieg und Replay | `regeln_pruefen.py --demo --mnemosyne` hat den Pilotlauf mit 420 synthetischen Handelssitzungen angelegt. Der Wiederholungslauf hat alle acht Kennzahlen innerhalb der registrierten Toleranzen reproduziert. |
| Historischer Import | Das Archivregister enthält 978 Herkunftsbelege. Der wiederholte Import ergab dieselbe Audit-Spitze. 856 Rohdatenabrufe und 31 Kursdateien wurden erneut verifiziert. Ein historischer Studienstart bleibt ohne Ergebnis. |
| Snapshot und Restore | Verschlüsselte Windows-Snapshots für Pilot und Archiv wurden in leere Testverzeichnisse wiederhergestellt. Die Restore-Prüfungen haben 31 bzw. 980 Registerereignisse und die jeweiligen Audit-Spitzen abgeglichen. Der Replay aus dem wiederhergestellten Pilotregister war erneut exakt. |
| Schnittstelle | Lokaler HTTP-Aufruf hat die Authentifizierung, Lesezugriff auf das Manifest und die Kommunikationsgrenzen zwischen Browser und Dienstidentität geprüft. Die Oracle- und Aegis-Vertragstests verwenden Fixtures. |
| Letzte Phase | Eine registrierte synthetische Studie hat sechs Einheiten auf zwei Gruppen verteilt und die Vergleichsauswertung erzeugt. RTO und Datenverlustgrenze im Betrieb sind mit realen Sicherungsmedien und produktiven Datenbeständen zu messen. |

Die Testbefehle und die Betriebsgrenzen stehen in der [Mnemosyne-Anleitung](../../Mnemosyne/README.md).

## Vorgesehene Mnemosyne-Tests

| Testgruppe | Abgedeckte Fälle |
|---|---|
| Domäne | Kanonisierung und Hashvektoren, Projekt- und Typgrenzen, registriert vor Start, einmaliges Terminalereignis, falsche Version, Amendments und unveränderte Historie |
| Persistenz | FKs und DB-Trigger, konkurrierende Starts und Finalisierungen, Neustart zwischen Dateipublikation und DB-Commit, Wiederzustellung und Konflikt, WAL-Snapshot |
| Adapter und Replay | Ein echter Argos-Codepfad auf synthetischen Inputs. Kosten, Seed, Zeitfenster und Eingabehashes vergleichen. Negative Ausgänge, absichtlich fehlgeschlagene Läufe, abgebrochene Worker und Replay mit falscher Umgebung |
| Provenienz | Unbekannter Zeitstand, falsch geordnete Fenster, Revision, Quellverlust, Hashfehler, fehlende Lizenz, Restore verifizierter Bytes |
| Schnittstellen | Aegis-Stub mit eigener Identität, verbotene Fremdentscheidung, Oracle-v1-Fixtures, alte Schemaversion, Rückgabe derselben Quittung nach Wiederanlauf |
| Migration | SQL- und Dateizählung gegen Quellinventar, zweiter Import ohne neue Objekte, unvollständiges Journal, defekte Zeile, Kollision, neu belegte Fassung, importierte Freigabe bleibt historisch |
| Informationsgrenzen | Markierte synthetische C/D-Belege erscheinen nicht in A/B-Ansichten, Suche, Trefferzahlen, Cache, Logs, Reports, Export, Duplikaten, Artefakt-IDs oder Rohdateipfaden. Getrennte Windows-Konten prüfen direkte Datenbank-, WAL-, Backup- und Legacy-Zugriffe vor realem Einsatz. |
| Holdout-Audit | Zwei konkurrierende Reservierungen, erneute Nachricht, Absturz vor und nach Offenlegung, kontaminierte Familie und unbekannte Historie |
| Oberfläche | Übersicht, Filter, exakte Version, leere Datenbank, fehlendes Artefakt, Bildschirmeinheiten, Fixture-Kennzeichnung und nachvollziehbare Herkunft |
| Restore | Konsistenter DB-/Blob-Snapshot bei parallelen Läufen, fehlendes Artefakt, beschädigtes Manifest, falscher Schlüssel, Wiederanlauf und Ausgangsmetriken |

# MVP Acceptance Criteria

Die Kriterien sind zukünftige Abnahmebedingungen. Eine geplante Funktion gilt erst mit dem dazugehörigen Beleg als abgenommen.

| Nr. | Kriterium und Nachweis |
|---|---|
| AC-01 | Architecture Audit geprüft. Bestandsbefunde, offene Fragen und Integrationsentscheidungen sind nachvollziehbar. |
| AC-02 | Datenmodell überprüft. Hypothese, Strategie, Protokoll, Versuch, Lauf, Prüfresultat und wissenschaftlicher Claim haben unterscheidbare Identitäten und Bezüge. |
| AC-03 | Hypothesenregister speichert strukturierte Eingaben, Projektbezug und Herkunft über die normale lokale Schnittstelle. |
| AC-04 | Registrierungsschutz weist spätes Registrieren eines bestätigenden Laufs und Überschreiben des Freeze zurück. Amendment erhält die frühere Fassung. |
| AC-05 | Audit dokumentiert verantwortlichen Akteur, Befehlszeit, Version, Hash und Ergebnis in stabiler Reihenfolge. |
| AC-06 | Ein normaler Pilot-Workflow speichert einen Argos-Backtest vom dauerhaft bestätigten Start bis zum Terminalereignis. Regellogik und Kostenmodell stammen aus dem Bestand. |
| AC-07 | Jeder verwendete Datenstand hat verifizierte Identität, Zeitbasis, Herkunft und erlaubte Partition. |
| AC-08 | Der Vault meldet kaputte und fehlende Referenzen und zeigt korrekte Hashes für unveränderte Artefakte. |
| AC-09 | Fixturedurchläufe zeigen fachliche Ablehnung, unzureichende Evidenz, ungültige Daten, Abbruch und technischen Fehler mit getrennten Zuständen. |
| AC-10 | Vereinbarter Altbestand ist importiert. Dry-Run, Wiederholung, Quarantäne und Abgleich mit den Quellen sind belegt. Fehlende Überlieferung ist ausdrücklich markiert. |
| AC-11 | Exakter Duplikat-Hash bleibt über kanonisch gleiche Eingaben stabil. Andere Datenversionen sind unterscheidbar. Replikation erzeugt einen eigenen Lauf. |
| AC-12 | Aegis-v1-Vertrag ist dokumentiert und mit Stub getestet. Fremde Identitäten können keine Entscheidung ablegen. Produktiver Aegis-Anschluss hat seinen eigenen Vertragstest. |
| AC-13 | Schutzgrenzen sind mit synthetischen Belegen und vollständigen Projektionsprüfungen getestet. Reale Holdouts benötigen zusätzlich den nachgewiesenen Betrieb unter getrennten Konten. |
| AC-14 | Gespeicherter Pilotlauf ist aus seinem Manifest innerhalb vorab fixierter Toleranzen reproduzierbar. Replay-Bericht verweist auf Original und neue Lauf-ID. |
| AC-15 | Verifizierte Sicherung wurde in leerer Zielumgebung mit Artefakten und Zugriffsschutz wiederhergestellt. RPO/RTO gemessen. |
| AC-16 | Unit-, Integrations-, Fehlerpfad- und Regressionstests laufen ohne Netzwerk und Broker für lokale Fixtures durch. |
| AC-17 | Grundlegende Forschungssuche liefert autorisierte Treffer mit Projekt-, Status- und Zeitfiltern. |
| AC-18 | Experiment Inspector zeigt Registrierung, Daten, Metriken, Artefakt- und Reproduktionsbelege. |
| AC-19 | Dashboard zeigt Übersicht, Register und Läufe mit verständlichen Leer- und Fehlzuständen. |
| AC-20 | Einrichtung, Datenvertrag, Migration, Schutzgrenzen, Backup, Restore und Testbefehle sind mit dem tatsächlich implementierten Stand dokumentiert. |
