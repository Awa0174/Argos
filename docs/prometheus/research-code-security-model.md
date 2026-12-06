# Sicherheitsmodell für Forschungscode und Dokumente

**Vorschlag.** Externe Dokumente, Metadaten, Archive und Repositories gelten als unvertrauenswürdige Eingaben. Zugriffsgrenzen werden außerhalb des verarbeiteten Dokuments und außerhalb des Forschungsprozesses durchgesetzt.

| Grenze | Geplante Kontrolle | Nachweis für Abnahme |
| --- | --- | --- |
| Abruf | Freigegebene HTTPS-Provider und Endpunkte mit normalisierten Hosts, Grenzen für Größe/Anzahl/Zeit und erneuter Zielprüfung bei Redirects. Separater Abruf autorisierter Volltexte. | Nur registrierte Ziele funktionieren. Dateityp, Redirect-Ziel, Quota und Inhalte mit fehlender Berechtigung werden geprüft. |
| Dokumentparser | Read-only Eingabe und temporäres Ausgabeverzeichnis im eingeschränkten Prozess, kein Netz, keine Ausführung eingebetteter Inhalte, Größen-/Seiten-/Dekompressionsgrenzen | Kuratierte PDF-, Archiv- und Tabellen-Fixtures zeigen kontrolliertes Verhalten bei ungültigen oder übergroßen Eingaben. |
| KI-Verarbeitung | Text als Daten mit klar abgegrenztem Schema. Optionaler Modellaufruf ohne Tools, Ausführungsberechtigungen oder geschützte Inputs. Schema und Fundstellen werden deterministisch validiert. | Testdokument mit fremden Anweisungen führt weder Aktionen aus noch erzeugt es beleglose freigegebene Aussagen. |
| Code und Abhängigkeiten | Quell- und Lizenzherkunft, feste Versionen und Hashes, Review, statische und Abhängigkeitsprüfung, mathematische Referenz- und Unit-Tests | Freigegebener, unveränderter Arbeitsstand ist am Ausführungszeitpunkt nachweisbar. |
| Forschungsrunner | Separater eingeschränkter Worker mit geprüftem Profil, isoliertem Arbeitsverzeichnis, schreibgeschütztem Input, Allowlist der Umgebung, begrenzter Laufzeit, CPU, RAM und Ausgabe. Betriebssystemgrenze schlägt In-Process-Prüfungen. | Selbsttests mit synthetischen Schutzdateien und Netzendpunkten prüfen die tatsächliche Umgebung. Falls Grenzen nicht durchsetzbar sind, blockiert der Start. |
| Geschützte Daten und Handel | Keine Übergabe von Secrets, Broker-/MT5-Identität, Privatdaten oder Roh-Holdouts. Zugriff auf Holdout nur im autorisierten Aegis-Prozess für geeignete Studien. | Versuche mit synthetischen Pfaden, Variablen und Ausführungsanfragen enden vor Zugriff. |
| Registrierte Protokolle | Signifikante Eingaben und Code an Versionen und Hashes binden. Freigabe, Freeze und Läufe über autoritative APIs protokollieren. | Hashwechsel, falsche Rolle und Wiederholungsversuche mit geändertem Payload werden abgewiesen. |
| Kosten und Ausgabe | Atomare Reservierung vor API-Aufruf, Bereinigung von Logs und Ansicht nur von erlaubten Feldern. | Paralleltests, Timeout/Reconciliation und Budgetstopp belegen die Grenzen. |

## Codeweg im MVP

1. Dokumentierte mathematische Spezifikation und Datenrechte prüfen. Externer Quellcode wird als Leseartefakt behandelt.
2. Eigenständige lokale Referenzrechnung entwickeln. Eine zweite Person prüft Code, Annahmen, Datenverfügbarkeit und Abhängigkeiten. Ergebnisse synthetischer Tests können in das Review einfließen.
3. Code, Umgebung, öffentliche DSR-Parameter und Protokollversion in Mnemosyne binden. Den Start separat autorisieren.
4. Bekannten Forschungsrunner mit eingeschränkten Berechtigungen ausführen. Aegis validiert Ergebnis, Prüfpfad und Konfiguration unabhängig.

Spätere externe Codeausführung braucht eine nachgewiesene Isolationsgrenze auf dem gewählten Host. Vorgeschlagen ist eine Wegwerfumgebung ohne Netzwerk mit unprivilegiertem Nutzer und minimalem Eingabemount. Keine gemeinsame Arbeitskopie oder Host-Zugangsdaten als Mount. Abhängigkeiten nur im getrennten Prüfpfad beziehen und als eingefrorene Artefakte bereitstellen. Temporäre Outputs erst nach Schema-, Größen- und Pfadprüfung in das Forschungsarchiv übernehmen. Die konkreten Windows-/Container-Mechanismen bleiben offen, bis die negative Testmatrix bestanden ist.

## Audit und Vorfallbehandlung

Protokolliert werden Quelle, Rechteentscheidung, Hash, verarbeitender Dienst, Profil, Freigabe-/Zeitstempel, bereinigte Fehler und verwiesene Outputs. Erhalten bleiben auch blockierte Läufe und Korrekturen. Bei einem Integritäts- oder Berechtigungsfehler werden betroffene Jobs gestoppt, betroffene Artefakte markiert, kanonische Referenzen geprüft und betroffene Rechte bei Bedarf entzogen. Wiederaufnahme braucht den nachgewiesenen Fix und einen neuen verknüpften Lauf. [Integrität](research-integrity-policy.md) · [Teststrategie](test-strategy.md)
