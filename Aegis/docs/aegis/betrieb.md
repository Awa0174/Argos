# Lokaler Betrieb

## Funktionsumfang und Abnahme

| Phase | Verfügbar |
|---|---|
| 0 · Audit | Ist-Architektur, Methodenprüfung und reproduzierbare Gegenbeispiele. |
| 1 · Foundation | Lokale CLI, unveränderliche Protokolle, SHA-256, Aegis-Gates, SQLite-Referenzregister und Legacy-Metadatenimport. |
| 2 · Integrity | Getrennte Datenpartitionen, fester Sitzungskalender, OHLC- und Zeitstandprüfung, Argos-Replay, Future Mutation, Worker-/Prüferbindung und transaktionales Holdout-Kontingent. |
| 3 · Statistics | Ein zusammenhängender OOS-Ausführungspfad, klassische und Argos-spezifische DSR, HAC-Inferenz, Holm, wirksame Stichprobengröße und Null-/Power-Labor. Bestätigende Forschungsprotokolle müssen eine passende Laborkalibrierung registrieren. |
| 4 · Adversarial | Ausführungsgematchtes Timing, lokale Parameterstabilität, doppelte Kosten, zusätzliche Ausführungsszenarien, Drawdown, Verlustkonzentration und Block-Bootstrap. |
| 5 · Verification | Unabhängige SMA-Signale und tägliche Long/Cash-Kontorechnung, Abgleich von Brutto, Kosten, Netto, Orderzahl und Equity sowie reproduzierbare JSON- und Markdown-Berichte. |
| 6 · Decision | Einmaliger historischer Abschluss, vor der Zieleröffnung erfasste Beobachtungen, befristete Demo-Autorisierung, Widerruf, Monitoring und Freigabeprüfung vor neuen MT5-Positionen. |
| 7 · Forschung | Oracle-Ereignisstudien, bestehender Intraday-Bid-/Ask-Replay, verschachteltes ML mit Purging und Embargo, kausale Marktregime, Portfolio- und Krisenstress, gemeinsamer Stationary Bootstrap sowie PBO. Erkenntnisse aus diesen Profilen sind diagnostisch. |

Die synthetische Abschlussstrecke ergibt `DEVELOPMENT_PASS → HISTORICAL_PASS → PROSPECTIVE_PASS`, `Monitoring OK` und `SIMULATION_ONLY`. Der synthetische Nullmarkt endet in `REJECTED` vor dem Holdout. Die Tests verwenden vorgegebene Seeds, isolierte temporäre Register und Broker-Attrappen. [Offline-Tests](../../tests/test_aegis.py)

**Prüfstand.** 19 Aegis-Tests und 230 gezielte Argos-, Oracle- und Intraday-Bestandstests bestanden. In den Aegis-Tests wird der Entwicklungsbericht neu berechnet und bytegenau verglichen. Enthalten sind ferner ein konkurrierender Holdout-Zugriff, Daten- und Merkmalsfehler, die freigegebene Orderkonstellation und die Sperre bei Registerausfall, Kontotypwechsel, Versions- oder Mengenabweichung, Ablauf und Suspendierung.

## Daten und Register

Das lokale Register ist die ausführbare Referenzimplementierung des Mnemosyne-Vertrags. `--db` setzt den Pfad je Aufruf. Argos verwendet `AEGIS_REGISTRY` oder standardmäßig `Aegis/state/mnemosyne.sqlite3`. `init` bindet ein Entwicklungsverzeichnis, ein getrenntes geschütztes Verzeichnis, den Kalender und die Betriebssystem-Identitäten für Prüfer und Worker. `identity` zeigt die Windows-SID bzw. auf POSIX-Systemen die effektive UID. `versions` zeigt die Code-Hashes. [Datenvertrag](daten-und-schnittstellen.md)

Der Kalender enthält `session` oder `session,open,close` mit geordneten ISO-Sitzungsdaten und optionalen lokalen Sonderzeiten. Er umfasst auch die geplante prospektive Stichprobe. Die Marktpartitionen liegen unter `<sha256>.csv`. Sie enthalten `session,symbol,available_at,Open,High,Low,Close`. `available_at` ist ein zonierter Zeitstempel nach Schluss und vor der folgenden Eröffnung. Fenster sind halboffen. Pro Instrument und Kalendersitzung ist genau eine geordnete Zeile erforderlich. Der protokollierte Datenersteller bestätigt Preisbasis, Universum, Revisionen und Kapitalmaßnahmen. Aegis verifiziert Datenstruktur und Zeitstand, während unabhängige Quellen- und Survivorship-Prüfungen auf realen Daten vom jeweiligen Forschungsprotokoll und verifizierbarer Provenienz abhängen.

`demo --output <leerer-ordner>` erzeugt ein vollständiges Beispiel für Protokoll und Dateiformate. Das Beispiel bleibt im Modus `fixture`. Für bestätigende reale Forschung wird ein eigener Auftrag mit belastbarer Herkunft, präregistrierter Hypothese, exakter Strategieversion und Labornachweis benötigt.

Die Befehle `register`, `run <auftrag> <protokoll@version>`, `run … --repeat`, `report <auftrag> [--markdown]`, `get`, `list` und `audit` versiegeln und prüfen die Belege. Ein Rechenfehler, ein wissenschaftlicher Fehlschlag und zu wenig Information erhalten unterschiedliche Status. `import-legacy` importiert ausdrücklich vorhandene historische Metadaten und Hashes. Historisch dokumentierte überlappende Holdouts werden gesperrt. Unbekannte Zuordnungen werden konservativ behandelt. Historische Freigaben werden als Forschungsbelege erfasst.

Für den geschützten Zugriff genehmigt der eingetragene Prüfer den Auftrag über `authorize-holdout`. Der separate Worker führt `holdout <auftrag> --confirm <auftrag>` aus. Die Reservierung wird vor dem Datenlesen verbraucht. Ein Prozessabbruch nach dieser Stelle lässt den Zugriff verbraucht. Das gespeicherte Holdout-Ergebnis enthält aggregierte Evidenz. Es eignet sich für die Dokumentation der bereits erfolgten Öffnung.

## Kalibrierung

`calibrate <id> --runs … --sessions … --lags … --effect … --alpha … --variants …` speichert für synchronisierte Testfamilien simulierte Fehlalarmraten und Power mit Wilson-Intervallen. Die Zahl der Tests umfasst den primären Vergleich und die registrierten Parameteralternativen. Ein bestätigendes Protokoll referenziert die gespeicherte Kalibrierung über `statistics.calibration_id`. Das obere Konfidenzende der Fehlalarmrate muss innerhalb des registrierten Familienbudgets `family_alpha` liegen, das untere Ende der Power muss das registrierte Ziel erreichen. Code, HAC-Verzögerung, nominales `alpha`, simulierter Effekt und Familiengröße müssen zum Protokoll passen. Die Entwicklungsstichprobe muss die simulierte Länge erreichen. Dieses Labor prüft konkrete Nullmodelle. Die Eignung für reale Daten hängt zusätzlich von deren erfasster Abhängigkeit und vom Forschungsdesign ab.

Im Laborversuch mit nominalen 5 % wurden beim untersuchten Modell mit Volatilitätsclustern 67 von 1.000 Familien fälschlich als signifikant eingestuft. Ein gesonderter konservativer Referenzlauf verwendete nominale 2 %, 1.000 Sitzungen, 20 HAC-Lags, vier korrelierte Tests, einen eingepflanzten Tagesnettoeffekt von 0,25 % und 4.000 Wiederholungen je Szenario. Die obersten 95-%-Wilson-Grenzen der Fehlalarmrate lagen zwischen 2,51 % und 3,30 %. Die kleinste untere 95-%-Grenze der Power betrug 91,96 %. Die Werte gelten für dieses synthetische Design.

## Prospektive Validierung und MT5

`enroll` friert die ersten zulässigen zukünftigen Sitzungen und das Ende der Stichprobe ein. Der autorisierte Beobachter registriert mit `capture` das Signal zwischen Schluss der vorherigen Sitzung und Eröffnung der Zielsitzung. `settle` protokolliert danach den tatsächlich erfassten Netto- und Benchmark-Ertrag mit Quellhash. Die Prüfstelle attestiert Herkunft, Aktualität und Zuordnung der bereitgestellten Beobachtungen. Dieser lokale Adapter holt keine Ausführungsbelege direkt von einem Datenanbieter ab. `prospective` wertet das festgelegte Fenster aus und `monitor` prüft die registrierte relative Drawdown-Grenze. `suspend` setzt einen Auftrag mit Begründung aus.

`approve-demo` bindet eine bestandene Forschungskette an Demo-Login, Symbol, Argos-Regelname, Parameter, Ausführungscode, Risikolimits und Ablauf. Die Orderbindung der ersten Version gilt für eine einzelne kompatible Tages-SMA-Regel. Die bestehende Entscheidung kommt über genau eine geprüfte Argos-Regelstimme mit denselben Parametern. Die Zielsitzung braucht ein zuvor gespeichertes Signal und aktuelle Monitoring-Evidenz. Beim Kauf prüft der bestehende MT5-Pfad die Autorisierung im registrierten 15-Minuten-Fenster nach Börsenbeginn. Das Zeitfenster und die Zuordnung von Forschungsinstrument zu CFD-Ausführung müssen im realen Setup abgenommen werden. Der vorhandene Abendlauf kann deshalb weiterhin beobachten und bestehende Risikoaktionen ausführen. Neue Einstiege erfordern einen zeitlich passenden produktiven Lauf.

**Stand 02.12.2026: Aegis beobachtet nur.** In `paper_trading_mt5.py` steht `AEGIS_MODUS = "beobachten"`. Der Abendlauf sendet die Orders wie ohne Aegis und fragt Aegis erst am Ende des Laufs. Das Urteil steht als `AEGIS_URTEIL` im Auftragsbuch und im Abendbericht und sperrt nichts. Grund: Am 01.12.2026 sperrte die Prüfung den Kauf, weil das Register fehlte, und ein Lauf um 23:30 liegt nie im Zeitfenster nach Börsenbeginn. Die folgenden Sätze beschreiben den Modus `"sperren"`. Alles dazu steht in `ANLEITUNG_PAPER_TRADING.md`, Abschnitt „Aegis schaut zu“.

Im Modus `"sperren"` gilt: Ohne gültigen Registerbeleg, bei abgelaufener oder suspendierter Prüfung, beim Versuch einer realen Probeorder sowie bei einem unbestätigten Regelmix bleibt die Eröffnung gesperrt. Der bestehende Notaus, Brokerabgleich, Stops und Positionsschließungen laufen über Argos. Test-Attrappen bleiben für vorhandene Simulationen verfügbar.

## Forschungsprofile

`analyze <profil> <id> <datei.json>` bindet die Eingabe per SHA-256 an einen versionierten Diagnosebericht. Akzeptierte Profile und Eingaben:

| Profil | Eingabe |
|---|---|
| `event` | `hypothesis`, `dataset`, `mode` gemäß bestehendem Oracle-Studienvertrag. |
| `intraday` | `development`, `report_window`, `exclude`, `quotes` mit zoniertem `at` und Bid/Ask, `cost_bps`. |
| `ml` | `rows` mit `decision_at`, `available_at`, `label_end`, `features` und binärem `label`, dazu `training`, `testing`, `embargo_days`, `c_values`, `hac_lags` und `alpha`. |
| `regimes` | Gleich lange `market_returns`, `strategy_returns`, `lookback` und `trend_band`. |
| `portfolio` | Synchronisierte `returns`, `weights`, `maintenance_margin`, `financing_annual`, `draws`, `block` und optional `sessions` für historische Krisenfenster. |
| `pbo` | Synchronisierte Matrix `returns` mit mindestens zwei Varianten und gerade Zahl `blocks` von vier bis zwölf. |

## Grenzen der produktiven Abnahme

- Für den kanonischen Mnemosyne-Dienst gab es keinen verfügbaren Endpunkt. Geprüft wurde der SQLite-Vertrag. Der Produktivbetrieb braucht Dienstzugang, Migrationsabnahme und verifizierte Berechtigungen.
- Windows-Konten, Datei- und Datenbank-ACLs sowie geschützte Verzeichnisse wurden im bereitgestellten Umfeld nicht provisioniert. Die Anwendungsrolle bindet Nutzer an ihre OS-Identität. Personen oder Programme mit direkten Schreibrechten am Register gehören zur Vertrauensbasis. Für die operative Trennung muss ein vertrauenswürdiger Registerdienst die schreibenden Operationen ausführen und der Host die geschützte Partition abgrenzen. Die lokale SQLite-Ausführung hält während des Orderversuchs eine Transaktionssperre, damit ein Widerruf und eine Freigabeentscheidung serialisiert werden.
- Die synthetische Kette erteilt keine echte Demo- oder Echtgeldfreigabe. Eine reale Strategie benötigt zuvor versiegelte Forschungsdaten, einen unberührten Holdout und tatsächlich neu beobachtete Sitzungen. Für Intraday, ML, Ereignis- und Portfolioprofile sind eigene bestätigende Kalibrierungen erforderlich.
- Paketdateien von Aegis und die Orderbrücke ändern den neuen Argos-Codefingerabdruck. Alte Laufzettel behalten ihren historischen Hash. Rechenvergleiche benötigen entsprechend den damaligen Quellstand.
