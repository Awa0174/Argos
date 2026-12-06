# Chronos

Chronos untersucht, welche Marktregime anhand der zum Entscheidungszeitpunkt verfügbaren Informationen erkennbar waren. Der lokale Forschungsablauf verwendet den Argos-Simulator, Mnemosyne als Studienregister und Aegis für technische Prüfbelege.

## Ausprobieren

Vom Projektstamm in PowerShell mit der vorhandenen Python-Umgebung ausführen.

```powershell
& .\.venv\Scripts\python.exe -B -m Chronos demo
& .\.venv\Scripts\python.exe -B -m Chronos lab --scenario CH-LAB-01
& .\.venv\Scripts\python.exe -B -m Chronos workbench --output Chronos/output/workbench.json
& .\.venv\Scripts\python.exe -B -m Chronos inspect --study Chronos/output/chr-001-gemeinsam/studie.json --section current
& .\.venv\Scripts\python.exe -B -m Chronos reproduce --study Chronos/output/chr-001-gemeinsam/studie.json
& .\.venv\Scripts\python.exe -B -m unittest discover -s Chronos/tests -v
```

`demo` registriert CHR-001 vor der Berechnung im gemeinsamen Übungsregister von Mnemosyne (`Mnemosyne/daten/pilot`), `study` im Forschungsregister (`Mnemosyne/daten/archiv`). Ein anderes Register wählt `--home <ordner>` oder `MNEMOSYNE_HOME`. `reproduce` liest ältere Exporte weiter aus dem Ordner `registry` neben der Studie. Der Lauf erzeugt `Chronos/output/chr-001-gemeinsam/index.html` mit Regime-Inspector und Aegis-Prüfbelegen sowie `bericht.md` und `studie.json`. Das Dashboard lässt sich als lokale Datei öffnen. `inspect` liest veröffentlichte Projektionen, unter anderem `--section history --limit 20 --as-of <UTC-Zeit>`. Für einen anderen Seed oder einen geänderten Studienstand einen neuen `--output`-Ordner verwenden.

`lab` unterstützt `CH-LAB-01` bis `CH-LAB-12`. `workbench` führt Gauss-HMM, Markov-Switching-Regression, K-Means und Gaussian Mixtures aus, ermittelt Online-Alarme und retrospektive Strukturbrüche und erzeugt Makro-, Cross-Asset-, Prognose- und Monitoringbelege auf Fixtures. Alle drei Demo-Pfade laufen lokal mit der vorhandenen Umgebung.

## Entwicklungsforschung und Status

`study --dataset <manifest.json> --request-id <id> --output <ordner>` startet eine explorative CHR-001-Auswertung mit einem qualifizierten SPY-Entwicklungsmanifest. `replay --dataset <manifest.json>` gibt Merkmale und Regime für einen qualifizierten Entwicklungsdatensatz aus. Das JSON-Format entspricht `Dataset.to_dict()`. Es enthält Instrument, Sessionkalender, versionierte Open-/Close-Balken, UTC-Verfügbarkeit, Preisbasis und die an den normalisierten Snapshot gebundene `DatasetManifest`-Attestierung. Der Datenverantwortliche belegt Veröffentlichungszeiten, Rechte und Eignung des Datensatzes.

Mit ausdrücklichem `--publish` erstellt `study` zusätzlich Dateien für einen freigegebenen lokalen Lesebereich. Die Verzeichnisberechtigungen liegen beim Betreiber. Der synthetische Studienlauf dient der technischen Reproduktion. Die empirische Auswertung hängt von belegten Point-in-Time-Daten ab. Wissenschaftliche Bestätigung und produktive Aegis-Isolation erfordern die unabhängige Betriebsabnahme. [Umsetzungsstand](../docs/chronos/umsetzungsstand.md) · [Architektur und Planungsdokumente](../docs/chronos/README.md)
