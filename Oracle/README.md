# Oracle

Oracle ist eine eigenständige Forschungsanwendung für Wirtschaftsdaten, geldpolitische Ereignisse und überprüfbare Hypothesen. Es archiviert Originalbelege, hält historische Datenstände fest und verwendet MySQL 8.4 LTS. Für den Prüfablauf und das Dashboard genügt Oracle selbst.

## Einrichten und ausprobieren

Im Ordner `trading_ki` mit PowerShell 7 ausführen. Voraussetzung sind Python ab 3.11 und ein laufender MySQL-8.4-LTS-Server. Das verwendete Konto braucht für die Ersteinrichtung Schema- und DDL-Rechte. [MySQL Community Server](https://dev.mysql.com/downloads/mysql/8.4.html)

```powershell
python -m venv Oracle/.venv
$oraclePython = ".\Oracle\.venv\Scripts\python.exe"
& $oraclePython -m pip install -r Oracle/requirements.txt

$env:ORACLE_MYSQL_HOST = '127.0.0.1'
$env:ORACLE_MYSQL_USER = 'oracle'
$env:ORACLE_MYSQL_PASSWORD = Read-Host -MaskInput 'MySQL-Passwort'

& $oraclePython -m Oracle demo
& $oraclePython -m Oracle --demo serve
```

Das Dashboard ist anschließend im Browser erreichbar. Der Demobefehl legt eine eigene Datenbank `oracle_demo` an. Er speichert eine synthetische Fed-Meldung und zwei ALFRED-Datenstände, registriert und sperrt eine Hypothese und protokolliert ihren Prüflauf. Der Datensatz enthält einen eingebauten Effekt und prüft die technische Kette. Wiederholungen greifen auf denselben Prüflauf zurück. [Lokales Dashboard](http://127.0.0.1:8765)

## Echte Quellen nutzen

```powershell
& $oraclePython -m Oracle init-db
& $oraclePython -m Oracle collect

$env:FRED_API_KEY = Read-Host -MaskInput 'FRED-API-Schlüssel'
& $oraclePython -m Oracle collect --fred UNRATE --from 2025-01-01
```

`init-db` legt `oracle_research` an oder aktualisiert ein vorhandenes Oracle-v1-Schema. Die reale Datenbank und die Demo haben getrennte Namen und Ablagen. `collect` ruft den geldpolitischen Fed-Feed ab und erfasst bei FOMC-Statements den offiziellen Originaltext. Serien werden mit `--fred` ausgewählt. [Fed-RSS-Feeds](https://www.federalreserve.gov/feeds/feeds.htm), [FRED Observations API](https://fred.stlouisfed.org/docs/api/fred/series_observations.html)

Mit `python -m Oracle --help` sind alle Befehle abrufbar. Die [Betriebsanleitung](docs/oracle/betrieb.md) beschreibt Datenbankvariablen, Forschungseingaben, Shadow-Betrieb, Graph, Berichte und Tests.

## Projektdateien

| Inhalt | Datei |
|---|---|
| Aktueller Betrieb und Eingabeformate | [Betriebsanleitung](docs/oracle/betrieb.md) |
| Datenbank und Point-in-Time-Regeln | [Datenmodell](docs/oracle/datenmodell.md), [MySQL v1](docs/oracle/schema.v1.sql), [Migration v2](docs/oracle/schema.v2.sql) |
| Ursprünglicher Zielentwurf und Entwicklungsplan | [Architektur](docs/oracle/architektur.md), [Entwicklungsplan](docs/oracle/entwicklungsplan.md) |
| Dokumentation für eine spätere Argos-Anbindung | [Bestandsaufnahme](docs/oracle/argos-bestand.md), [Vertrag](docs/oracle/integration.md), [JSON Schema](contracts/v1/oracle.schema.json) |
