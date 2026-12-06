# Mnemosyne

Mnemosyne ist das lokale Forschungsregister von Argos. Es verbindet versionierte Forschungspläne mit Ausführungen, Daten, Ergebnissen, Validierungsbelegen und späteren wissenschaftlichen Aussagen.

## Start unter Windows

Im Projektordner `trading_ki` mit der vorhandenen Python-Umgebung ausführen.

```powershell
$mnPython = ".\.venv\Scripts\python.exe"
& $mnPython -m Mnemosyne demo --full
& $mnPython -m Mnemosyne serve
```

Beim Serverstart legst du ein Dashboard-Passwort mit mindestens zwölf Zeichen fest. Melde dich auf der ausgegebenen Adresse mit dem Benutzer `mnemosyne` und diesem Passwort an. Standardmäßig ist das Dashboard unter `http://127.0.0.1:8770` erreichbar. Der Demo-Befehl speichert einen registrierten SMA-200-Backtest, seinen Replay, einen Finding-Beleg, einen Claim mit Review, eine synthetische Aegis-Validierung und einen synthetischen Meta-Research-Vergleich. Wiederholungen mit derselben Befehls-ID erhalten den bestehenden Lauf oder die bestehende Quittung.

Der Argos-Einstieg `python regeln_pruefen.py --demo --mnemosyne` führt denselben Pilotadapter aus. Ein gespeicherter Lauf wird nie überschrieben. Ändert sich der Code, die Python-Umgebung oder ein Pilotparameter, legt `demo` deshalb von selbst einen neuen Pilotlauf mit eigenem Schlüssel neben die früheren (die Ausgabe nennt ihn unter `key`). Mit `--key <name>` wählst du den Schlüssel selbst. Ist er schon mit einem anderen Stand belegt, sagt eine Meldung, wie es weitergeht. Es gibt zwei Register, die alle Module teilen: das Übungsregister `Mnemosyne/daten/pilot` (synthetische Daten, auch die Chronos-Demo schreibt dorthin) und das Forschungsregister `Mnemosyne/daten/archiv` (Altimport und echte Entwicklungsdaten). Ohne weitere Angabe meint ein Befehl das Übungsregister. `--forschung` vor dem Unterbefehl wählt das Forschungsregister, `import-history`, `init --profile research` und `aegis-mirror` ohne `--db` nehmen es von selbst. Für ein anderes Register kann die CLI `--home` vor dem Unterbefehl oder `MNEMOSYNE_HOME` verwenden.

## Import, Reproduktion und Sicherung

`aegis-mirror` übernimmt die versiegelten Belege aus dem Aegis-Register (Protokolle, Entwicklungsprüfungen, Holdout, Beobachtung, Freigaben) in dieses Register. Aegis entscheidet weiter allein aus seinem eigenen Register, der Spiegel macht die Belege nur neben Läufen und Befunden sichtbar. Ergebnisse aus geschützten Daten liegen im Prüfer-Bereich C. Ohne `--db` liest der Befehl das echte Aegis-Register und schreibt ins Forschungsregister, dorthin schaut auch `python oekosystem_pruefen.py`. `--db <datei>` wählt eine andere Aegis-Datei, etwa die Übungsdatei `Aegis/state/fixture-v1/fixture.sqlite3`, und schreibt ins Übungsregister. Liegt am Ziel schon ein Register der anderen Art (etwa weil `MNEMOSYNE_HOME` auf das Übungsregister zeigt), schreibt der Befehl nichts und sagt, woran es liegt. `--status` zählt nur, was fehlt.

```powershell
& $mnPython -m Mnemosyne import-history
& $mnPython -m Mnemosyne import-history --apply
& $mnPython -m Mnemosyne --forschung doctor
& $mnPython -m Mnemosyne aegis-mirror --status
& $mnPython -m Mnemosyne aegis-mirror
$mnRunId = "LAUF-ID-AUS-DEM-DEMO"
& $mnPython -m Mnemosyne replay $mnRunId
& $mnPython -m Mnemosyne doctor
& $mnPython -m Mnemosyne backup Mnemosyne/daten/pilot-neu.mnbackup
& $mnPython -m Mnemosyne restore Mnemosyne/daten/pilot-neu.mnbackup Mnemosyne/daten/wiederhergestellt
```

Der Import übernimmt Herkunft, Prüfsummen, historische Identitäten, unvollständige Journale und Konflikte. Ungeprüfte Roh- und Kursdateien bleiben in den Originalarchiven. Das Register hält Pfad und Prüfsumme fest. Ein Mnemosyne-Backup umfasst die Registry und ihre gespeicherten Blobs. Extern referenzierte Altdateien brauchen eine eigene Sicherung. Der Replay prüft Daten, archivierten Quellstand und installierte Umgebung vor der Ausführung und legt Abweichungen je Kennzahl im Manifest ab.

Windows-DPAPI verschlüsselt die Snapshot-Datei im Kontext des aktuellen Windows-Kontos. Der bereitgestellte Restore ist für dieses Konto und seine vorhandenen DPAPI-Schlüssel ausgelegt. Der Wiederherstellungsbefehl verwendet ein neues Ziel und akzeptiert optional `--expected-head` zur Prüfung eines unabhängig aufbewahrten Auditstands. Der Arbeitsordner des Dienstes und separate Sicherungsmedien gehören zu den Betriebseinstellungen. [Microsoft DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata)

## Schnittstellen und Forschungsumfang

| Phase | Verfügbar |
|---|---|
| 1 · Forschungsgrundlage | SQLite-Registry, Rollen und Projekte, Versionen, Vorregistrierung, Amendments und verkettete Historie |
| 2 · Forschungsverlauf | Argos-SMA-Adapter, Daten- und Codebelege, deduplizierte Artefaktbytes, numerische Reproduktion und versionierte Fehlerklassifikation |
| 3 · Integration | Argos-Altimport, exakte Dubletten, Dashboard und Suche, lokale Verträge für Aegis und Oracle, verschlüsselte Sicherung und Restore |
| 4 · Wissenschaftliches Wissen | Findings, versionierte Claims, Review, Evidenzstufen, Gegenevidenz und Vorgängerversionen |
| 5 · Wissensbeziehungen | Autorisierte Graphabfrage, Belege für typisierte Kanten, Literatur und modulbezogene Datensatztypen |
| 6 · Forschungsanalysen | Konzeptbasierte Textsuche, Strukturvergleich, zeitlich ausgerichteter Rendite- und Positionsvergleich, Coverage, Prioritäten und beleggebundener Assistent |
| 7 · Meta-Research und Betrieb | Registrierung balancierter Vergleichsstudien, Erfassung von Budget und Informationsfluss, deskriptive Auswertung sowie Audit- und Restore-Prüfungen |

Die lokale Python-API besteht aus `Registry`, `Knowledge`, `Intelligence`, `Aegis` und `MetaResearch`. `python -m Mnemosyne call <Aktion> <Parameterdatei.json>` nutzt den gleichen Dispatcher als lokaler Operator. Registrierungen speichern die aufgelösten Referenzen `{id, version, sha256}`. Mutation und Quittung werden gemeinsam festgeschrieben. `request_id` ermöglicht die Wiederholung derselben Nachricht. Anders lautende Payloads unter derselben Kennung führen zu einem Versionskonflikt.

Für das Dashboard stehen `GET /v1/search`, `/v1/records/{id}`, `/v1/runs/{id}/manifest`, `/v1/graph/{id}`, `/v1/coverage/{project}`, `/v1/priorities/{project}`, `/v1/contradictions/{project}` und `/v1/assistant` bereit. Mit `serve --actors <Datei>` können lokale Module `POST /v1/commands/{aktion}` mit einem Bearer-Token nutzen. Die betreiberverwaltete Datei enthält eine JSON-Liste mit `name`, `role`, `projects` und `token_sha256` je Dienstidentität. Verwende zufällig erzeugte Tokens mit hoher Entropie. Der Dashboard-Zugang hat nur Leserechte. Oracle-v1-Import verwendet den vorhandenen Validator aus Oracle und seine `jsonschema`-Abhängigkeit.

Im lokalen Betrieb werden synthetische Holdouts mit einem einmaligen Zugriffsbeleg getestet. Der Pfad für reale Holdouts bleibt gesperrt. Dafür fehlen die Betriebsabnahme unter getrennten Windows-Identitäten sowie der Nachweis über alle bisherigen Testdatenzugriffe. Der Aegis-Vertrag ist mit einer Fixture-Identität getestet. Die Verbindung zu einem produktiven Aegis-Dienst, einer Live-Oracle-Datenbank und den übrigen Modulprozessen gehört zur jeweiligen Betriebsintegration. Eine Meta-Research-Aussage über den realen Nutzen erfordert erhobene Beobachtungen aus einer registrierten Vergleichsstudie.

Die Implementierung nutzt typisierte Objekte mit versionsfester relationaler Verknüpfung in SQLite. Neue Mnemosyne-Objekte verwenden den definierten lokalen Hashvertrag `mnemosyne-json-v1` mit UTF-8, sortierten JSON-Schlüsseln und endlichen Zahlen. Bestehende Oracle- und Legacy-Digests bleiben eigenständige Belege. Die [Phase-0-Planung](../docs/mnemosyne/README.md) beschreibt die fachliche Herleitung.

## Prüfen

```powershell
& $mnPython -B -m unittest Mnemosyne.tests.test_workflow -v
```

Die Tests verwenden temporäre Register und synthetische Daten. Der HTTP-Test braucht Zugriff auf einen lokalen Loopback-Socket. Die übrigen Prüfungen laufen ohne Netzwerk.
