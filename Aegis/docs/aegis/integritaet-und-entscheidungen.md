# Research Integrity Firewall Design

**Vorschlag.** Der Datenimport erzeugt getrennte, unveränderliche Partitionen für Entwicklung, bestätigenden Holdout und Prospektive. Jedes Manifest bindet Snapshot, halboffenes Fenster, Instrumente, Kalender, Zulässigkeitszweck und Provenienz. Forschung erhält bereits geschnittene Artefakte. Die Bestätigung erfolgt über einen lokalen Worker mit eigener Windows-Identität und Leserechten ausschließlich für die konkret genehmigte Partition. Der Worker erhält registrierten Code und Eingaben, erlaubt strukturierte Ausgaben und hat keinen Brokerzugriff. Schreibbare Arbeitsverzeichnisse, gewöhnliche Logs und Caches sind zwischen Forschungs- und Holdout-Worker getrennt.

| Rolle | Zulässige Operationen |
|---|---|
| Research, Oracle, Hydra, Prometheus | Entwicklungsdaten und freigegebene Forschungsmetadaten lesen, Hypothesen und Aufträge vorschlagen. |
| Registerdienst | Aufträge, Protokolle, Versionen, Zugriffe und freigegebene Ergebnisse speichern. Geschützte Evidenz per Hash und Referenz verknüpfen. |
| Prüfer | Registrierten Umfang, Verwandtschaft, Fensterzustand und geplante Veröffentlichung prüfen und zugeordneten Auftrag genehmigen. |
| Holdout-Worker | Genehmigte Partition für den attestierten Auftrag lesen und eng begrenztes Ergebnis schreiben. |
| Demo-Ausführung | Autorisierung, Ablauf, Sperrstatus und zulässige Einsatzgrenzen abfragen. |
| Audit-/Datenverwaltung | Rollenzuordnung, überprüfbare Log-Kopie, Vorfallbehandlung und Wiederherstellung durchführen. |

## Öffnen, Wiederholen und Veröffentlichen

1. Prüfer und Dienst gleichen vorherige Zugriffe und Forschungslinie gegen Fenster und Instrumentuniversum ab. Legacy-Renamings, Vorgängervarianten und verwandte Fenster bleiben abfragbar. Historisch unbekannte Vorbelastung wird `unknown`, bekannte adaptive Nutzung `contaminated`. Beide Zustände blockieren die Verwendung als unabhängige Bestätigung.
2. Der Dienst reserviert den Auftrag atomar und bindet dabei Strategiecode, Strategie- und Protokollhash, Datensnapshot und Fenster, Familie, Prüfer und Artefaktumfang. Eine transaktionale Eindeutigkeitsregel verhindert konkurrierenden Verbrauch desselben Testkontingents. Vollständigkeit des Logs ist Freigabevoraussetzung.
3. Der Worker prüft die an Auftrag und Identität gebundene Berechtigung vor der ersten Lesefreigabe. Zustände: `sealed → reserved → consumed → result_recorded`. Davor kann `denied` protokolliert werden. `contaminated` übersteuert die Verwendbarkeit jederzeit. Ein Ausfall nach möglicher Datenlesung bleibt `consumed`. Eine Wiederherstellung setzt denselben attestierten Auftrag unter Kontrolle fort oder schließt ihn als `INVALID`, ohne ein neues Testkontingent zu erzeugen.
4. Vorab festlegen, wer welche Felder sehen darf. Forschungsberichte enthalten zulässige aggregierte Statusdaten und die Verfügbarkeitsangabe. Tagesreihen, exakte Trades, Rohdaten und Detailtraces bleiben restricted. Hat ein Ergebnis adaptive Entwicklung beeinflusst, erhalten darauf basierende Aufträge eine Kontaminationsbeziehung und benötigen unabhängige Evidenz.

# Security and Access Control Design

- Windows-ACLs und getrennte Dienst- bzw. Ausführungsidentitäten schützen Daten, Cache, Credentials und Worker. Ein lokaler Dateipfad ist kein Zugriffstoken. Der Testprozess bekommt ein aufgelöstes erlaubtes Manifest und fest registrierte Methoden. Importierte Anfragen enthalten strukturierte IDs und Parameter. Berechtigungen gelten für Quellarchiv, Kopien, Berichte, Backups und Zwischenartefakte gleichermaßen.
- Audit-Ereignisse sind append-only im operativen Rollenmodell und werden mit redundanter, eingeschränkt beschreibbarer Kopie geprüft. Operationen tragen UTC-Zeit, Rolle, Auftragsreferenz, Ergebnis und nachvollziehbaren Grund. Hashes dienen der Integritätsprüfung. Ein Administrator mit Hostkontrolle bleibt Teil der Vertrauensbasis. Mehrbenutzerbetrieb und getrennte Rollen müssen in der tatsächlichen Windows-Konfiguration abgenommen werden.
- Aegis erhält ausschließlich Forschungs- und Freigaberechte. MT5-Ausführung verwendet getrennte Berechtigungen und Brokerabgleich, die bestehenden Risiko- und Sicherheitsprüfungen laufen zusätzlich. KI-Erläuterungen nutzen freigegebene Daten und eigener Erklärtext hat keinen Einfluss auf Freigaben.

# Decision Engine Specification

| Einzelstatus | Bindende Bedeutung |
|---|---|
| `PASS` | Registrierte Voraussetzung mit gültiger Evidenz erfüllt. |
| `FAIL` | Registrierte Anforderung ist mit belastbarer Evidenz oder anhand einer anwendbaren harten Grenze verfehlt. |
| `INCONCLUSIVE` | Datenlage, Präzision, Vergleichbarkeit oder Power reicht für das vorregistrierte Urteil nicht aus. |
| `INVALID` | Integritätsbruch, methodischer Fehler, inkonsistente Eingabe oder fehlerhafte Ausführung. |
| `NOT_APPLICABLE` | Nur bei versiegeltem bedingtem Test und nachgewiesener Anwendbarkeitsregel zulässig. Der Protokollvalidator lehnt absolut verpflichtende Tests mit diesem Status ab. |
| `PENDING` | Test steht aus oder wurde gemäß früherer Blockade nicht ausgeführt. |

Die Entscheidung erzeugt für jedes Gate eine reproduzierbare Liste von Belegen und Gründen. Maßgeblich sind geprüfte Primäreingaben in voller Zahlenpräzision. Gültigkeit ist global zu prüfen. Für fällige Pflichtnachweise gilt die Reihenfolge `INVALID` vor `REJECTED` (mindestens ein `FAIL`), `INCONCLUSIVE` vor `PENDING`, anschließend Stufenabschluss bei vollständigem `PASS` beziehungsweise zulässigem `NOT_APPLICABLE`. Ein unzulässiger Status, fehlender Testbeleg oder Schemafehler blockiert. Diagnostik gleicht keine Pflichtprüfung aus. Ein diagnostischer Fund, der die Eingaben oder das Verfahren widerlegt, löst eine Integritätsprüfung aus.

| Gate | Voraussetzung und Output |
|---|---|
| 00–01 | Registrierung, Daten und Code. Erst bei erfüllten Voraussetzungen wird die passende Datenansicht ausgewertet. |
| 02–04 | Wirtschaftlichkeit, statistische Evidenz und Robustheit. Erst nach allen Pflichtnachweisen kann die finale Verifikation beginnen. |
| 05 | Unabhängige Reproduktion plus gültiger finaler Holdout. Ergebnis `HISTORICAL_PASS` berechtigt zur Einschreibung für Schattenbeobachtung. |
| 06 | Vorab registrierte, tatsächlich neue Daten nach Einschreibung. Ergebnis `PROSPECTIVE_PASS` berechtigt zur Prüfung der Betriebsfreigabe. |
| 07 | Harte Demo-Risikogrenzen, Kontotyp, Laufzeit, geprüfte Ausführungsversion und passende Autorisierung. Ergebnis `DEMO_APPROVED`. |
| 08 | Laufendes Monitoring mit registrierten Signal- und Datenqualitätsregeln. Übertreten harter Grenzen führt zu `SUSPENDED`. Eine abgelaufene Autorisierung ist `EXPIRED`. |

Ein Freigabesatz bindet Strategie-ID, exakte Strategieversion und Parameter, Protokoll-ID und Version, jeweils verwendete Daten-/Beobachtungsnachweise, relevante Ausführungsversion, Geltungsbereich, Risikolimits, Aussteller und Ablauf. Sperren und Widerrufe gelten vor dem Öffnen oder Erhöhen von Exposure. Bei fehlender, beschädigter, abgelaufener oder nicht überprüfbarer Autorisierung bleibt der Kauf-/Erhöhungspfad gesperrt. Vorgeplante schützende Stops und risikoreduzierende Aktionen bleiben über den vorhandenen Risiko- und Notauspfad behandelbar. Eine Legacy-Freigabe und eine Übungsausnahme autorisieren keine Aegis-verwaltete Demo-Order. Übungs- und Probeorders nach Umstellung benötigen einen separat isolierten Simulationspfad oder dieselbe Autorisierung. Echtgeld ist ausgeschlossen.

**Offen.** Windows-Konten, zuständige Freigaberollen, Wiederherstellungsverfahren und Einsatzpolitik bei offenen Positionen sind vor dem produktiven Authentifizierungswechsel zu bestätigen. [Umsetzungsplan](umsetzung.md)
