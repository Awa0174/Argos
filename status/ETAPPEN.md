# Argos: Fahrplan in Etappen

Diese Datei hält nach jeder Etappe fest, was umgesetzt ist, was getestet ist und was offen bleibt.
Auftrag vom 21.11.2026: ein nachvollziehbares Handelssystem, das auf neuen Daten nach realistischen Kosten einen
messbaren Vorteil gegenüber einer passenden Benchmark zeigt. Ein sauber belegtes negatives Ergebnis ist auch ein
Ergebnis. Echtgeldhandel gehört nicht dazu.

Die zehn Verbesserungen: 1 Brokerabgleich, 2 Backtest, Schatten und Demo vergleichbar, 3 Ereignisregister,
4 Ereignisstudien und Chartvergleiche, 5 Forschungsstände reproduzierbar, 6 reale Ausführungskosten,
7 Trend-Korb als Referenz, 8 belegter KI-Abendbericht, 9 Schlafmodus, 10 Schlüssel, Betriebsdaten und Umgebung.

## Etappe 1: Bestandsaufnahme (21.11.2026, abgeschlossen)

Geprüft wurde der Hauptzweig nach PR #11. Sechs Leser haben je ein Thema im Code gelesen, Tests gestartet und
Proben mit künstlichen Kursen gerechnet. Zwei Gegenleser haben die Aussagen zu den Punkten 1, 2 und 5 nachgeprüft.

**Gesamtbild:** Fast alles ist nur mit künstlichen Daten getestet. Im Repo liegt kein Protokoll eines echten
Abendlaufs, kein Prüfergebnis mit echten Kursen und keine echte Antwort von Claude. Diese Dateien bleiben mit
Absicht auf dem Laptop.

**Funde, die noch offen sind** (nachgerechnet mit künstlichen Kursen, wo eine Zahl steht):

| Fund | Stelle | Geplant in |
|---|---|---|
| Verfalls-Check meldet sofort „abschalten“ und löst den Notaus aus, wenn die Nachrechnung im Vergleichszeitraum keinen positiven Mittelwert hat | `validierung.verfall_pruefen`, `paper_trading_mt5.verfall_check` | erledigt in Etappe 3 |
| Verfalls-Check bricht mit einem Rechenfehler ab, wenn der Jahres-Sharpe der Nachrechnung über etwa 2,25 liegt | `validierung._cusum_schwelle` | erledigt in Etappe 3 |
| Im Schatten zählt nur das Datum der Stimme. Ein verspätet verarbeiteter Lauf wirkt rückwirkend | `schatten_auswerten.py` | erledigt in Etappe 3 |
| „Holdout bestanden“ hängt am Namen der Regel, nicht an der geprüften Fassung | `regeln_pruefen.py` (Gesamt-Lauf) | erledigt in Etappe 3 |
| `vorhersagen.csv` verträgt keine halbe Zeile und keine leere Datei: Der nächste Eintrag klebt an der halben Zeile, danach lässt sich die Datei nicht mehr lesen. Seit Etappe 2 bricht der Abendlauf dadurch nicht mehr ab, er warnt nur. Die Vorhersagen fehlen dann aber, bis die Datei repariert ist | `vorhersagen.py` | erledigt in Etappe 3 |
| Der Zähler für technische Fehler sieht einen fehlenden Kurs, alte Kerzen und eine gescheiterte Abfrage der Positionen nicht. Umgekehrt lösen drei unplausible Kurse in einem Lauf den Notaus aus | `paper_trading_mt5.py`, `risiko.py` | verschoben, siehe Etappe 3 „Offen“ |
| Kein Laufzettel: Stand der Kurse, des Codes und der Pakete, Kosten und Zeitfenster eines Prüflaufs werden nicht gespeichert | `regeln_pruefen.py` | erledigt in Etappe 3 |
| Die Ereignisstudie rechnet nur mit Schlusskursen. Steckt die Reaktion in der Kurslücke über Nacht, meldet sie +5,7 %, handelbar ab der nächsten Eröffnung waren +0,7 % | `alternativ/basis.py` (`ereignis_studie`) | Schritt 3 |
| Der p-Wert der Ereignisstudie schlägt ohne Effekt in 6 % der Läufe an, bei doppelter Schwankung nach dem Ereignis in 25 % | `alternativ/basis.py` | Schritt 3 |
| Kein gemeinsames Ereignisregister, kein Börsenkalender je Instrument, kein erster handelbarer Kurs. Die Regel „vor 16 Uhr New York“ ist fünfmal gebaut | mehrere Module | Schritt 3 |
| Vergleich Regel gegen gehaltenen Korb ohne Unsicherheitsbereich. Schwankung, Kosten pro Jahr und Zahl der Orders fehlen in der Ausgabe | `regeln_pruefen.py` | nach Schritt 3 |
| `KostenModell(finanzierung_pa=...)` wirkt nur über 100 % Investition. Die Anleitung empfiehlt es trotzdem für den Swap | `validierung.py`, `ANLEITUNG_PAPER_TRADING.md` | Kostenmessung |
| Der Claude-Zugang fängt einen Netzausfall nicht ab und zählt keine Token. Es gibt keinen Filter für das, was an Claude geht | `modelle/llm.py` | KI-Bericht |
| MetaTrader5 und das Claude-Paket fehlen in `requirements.txt`. Eigene Datenordner und `schluessel.env.txt` sind nicht ausgeschlossen. Mehrere Demo-Läufe überschreiben den echten Bericht gleichen Namens | `requirements.txt`, `.gitignore` | Umgebung |

**Reihenfolge:** Schritt 1 ist Etappe 2 (unten). Schritt 2 sind die Sicherheitsreparaturen und der Laufzettel.
Schritt 3 sind Ereignisregister und die neue Ereignisauswertung mit Chart. Danach folgen Trend-Korb als Referenz,
Kostenmessung, der Abendbericht mit Claude und zuletzt der Schlafmodus.

## Etappe 2: Auftragsbuch, Brokerabgleich und Python-Abendbericht (21.11.2026)

Erfüllt Verbesserung 1 und die Stufe 1 der KI-Entwicklung und legt die Messwerte für Verbesserung 6 an.

**Umgesetzt:**
- `auftragsbuch.py`: Zu jeder Order stehen Absicht (vor dem Senden), Antwort des Brokers und Abgleich mit der
  Position danach in `paper_auftraege.jsonl`. Jeder Lauf hat eine Lauf-ID. Der Wiederanlauf klärt offene Absichten.
- `risiko.py`: eigene Serie für Orderfehler. Ein gültiger Kurs setzt sie nicht zurück. Nach 3 in Folge gilt eine
  Kaufsperre, kein Notaus.
- `paper_trading_mt5.py`: schreibt das Auftragsbuch (auch im Trockenlauf), bucht bestätigte Menge und ausgeführten
  Kurs, setzt einen fehlenden Stop sofort nach. Neu: `--probeorder SYMBOL` und `--orderfehler-zuruecksetzen`.
- `abendbericht.py`: Bericht je Lauf nur aus dem Auftragsbuch, als Text und als Daten, mit Belegen der Form
  `Lauf-ID#Nummer`. `--demo` zeigt sechs nachgebaute Abende mit Störungen.
- `mt5_attrappe.py`: nachgebauter Broker mit Zustand und Störungen für die Tests.

**Getestet:** Alle 818 Tests des Repos laufen durch (21.11.2026, Python 3.13, 304 Sekunden). 41 davon sind
neu. Alle laufen gegen den nachgebauten Broker, keiner gegen ein echtes MT5. Geprüft sind diese Fälle:
Order ausgeführt und bestätigt, Order abgelehnt, Antwort verloren und Order trotzdem ausgeführt, Antwort verloren
und nichts ausgeführt, Teilausführung, Kauf ohne Stop beim Broker, Stop-Änderung nur scheinbar erledigt, Absturz
mitten im Kauf mit Wiederanlauf, eigener Verkauf, der erst später wirkt, Trockenlauf, Kaufsperre nach drei
Orderfehlern, zwei eigene Positionen im selben Symbol, eigene Position in einem fremden Symbol, halbe letzte Zeile
im Auftragsbuch, keine Kontodaten im Auftragsbuch, Probeorder.

**Entschieden (Awa, 21.11.2026):** Drei Orderfehler in Folge lösen die Kaufsperre aus, keinen Notaus. Schließen
und Stops bleiben möglich.

**Offen:**
- Kein Lauf gegen ein echtes MT5. Die Probeorder auf dem Demokonto zeigt, ob Antwort, Abgleich und Kosten so
  ankommen, wie der nachgebaute Broker annimmt.
- Zwei eigene Positionen im selben Symbol und eine eigene Position in einem Symbol außerhalb der Liste `SYMBOLE`
  meldet der Bericht mit „ACHTUNG“. Aufgelöst werden sie nicht.
- Welche Ausführungsart (FOK, IOC) das Demokonto je Symbol meldet, ist nicht belegt. Davon hängt ab, ob eine
  Teilausführung überhaupt vorkommen kann.
- Der Schlusskurs des Signals steht im Auftragsbuch je Symbol, die Auswertung „Bewegung vor dem Einstieg“ fehlt
  noch (Verbesserung 6).

## Etappe 3: Sicherheitsreparaturen und Laufzettel (21.11.2026)

Das ist Schritt 2 der Reihenfolge aus Etappe 1. Erfüllt den ersten Teil von Verbesserung 5 (Forschungsstände
reproduzierbar) und behebt sechs der offenen Funde.

**Umgesetzt:**
- Verfalls-Check (`validierung.py`, `paper_trading_mt5.py`): Hat die Vorlage im Vergleichszeitraum keinen positiven
  Mittelwert, heißt das Ergebnis „nicht prüfbar“ statt „abschalten“ und löst keinen Notaus aus. Die Rechnung der
  Schwelle läuft bei einem sehr guten Jahres-Sharpe der Vorlage nicht mehr über. Ein Fehler im Check bricht den
  Abendlauf nicht ab. Das Ergebnis steht im Auftragsbuch (Eintrag PRUEFUNG) und im Abendbericht.
- Schatten (`schatten_auswerten.py`): Eine Stimme zählt frühestens ab dem Tag, an dem der Lauf sie geschrieben hat.
  Ein verspäteter oder nachgeholter Lauf wirkt nicht mehr rückwirkend. Mehr als 3 Tage Abstand stehen als Hinweis da.
- Holdout (`regeln.py`, `regeln_pruefen.py`): „bestanden“ gilt für die geprüfte Fassung. Wählt die Regel später eine
  Variante, die auf den Entwicklungsdaten anders läuft, steht das im Urteil und im Bericht.
- Laufzettel (`laufzettel.py`, `regeln_pruefen.py`): Jeder Prüflauf hält Code, Pakete, Einstellungen, Zufallszahl
  und je Regel den Stand der Kurse fest, am Ende das Ergebnis. Echte Kurse liegen danach eingefroren in
  `kurse_archiv`. `--kurse-von` rechnet einen früheren Lauf nach, ohne eine Datei der Prüfung zu ändern. Die
  Kennung steht in der Freigabe-Liste und im Abendbericht.
- `vorhersagen.py`: Eine halbe Zeile nach einem abgebrochenen Schreiben zählt nicht und wird genannt. Die nächste
  Zeile beginnt in einer eigenen Zeile. Eine leere Datei bekommt ihre Kopfzeile.

**Gegenprüfung:** Eine unabhängige Prüfung hat 16 Funde gemeldet. Jeder wurde von zwei weiteren Prüfern nachgestellt.
15 sind bestätigt und behoben, einer ist von beiden widerlegt. Jede Reparatur hat einen Test, der mit dem Code von
vorher scheitert. Behoben:
- Verfalls-Check: Ließ sich nach einem echten Alarm `NOTAUS.txt` nicht schreiben, stand „Rechnung brach ab, geprüft
  wurde nichts“ im Bericht. Jetzt bleibt es bei „abschalten“, mit dem Hinweis, dass der Notaus nur in diesem Lauf
  gilt. Ohne Vorteil in der Vorlage fielen auch die Drawdown-Grenze und der rollende Sharpe weg. Jetzt nur der CUSUM.
- Laufzettel: „nachgerechnet“ stand auch da, wenn Regeln fehlten oder sich der Code geändert hatte. Der Fingerabdruck
  umfasste nur vier Programmdateien, jetzt alle. Die Kennung eines Zettels, der sich nicht schreiben ließ, stand in
  der Freigabe-Liste. Eine beschädigte Datei im Archiv wurde nie ersetzt.
- `vorhersagen.py`: Eine mitten im Umlaut abgeschnittene Zeile oder ein BOM am Anfang (Excel) machten die ganze Datei
  unlesbar. Ältere Zeilen mit einem Zeilenumbruch im Feld zerfielen. Eine Nummer konnte zweimal vergeben werden, und
  die neue Vorhersage erbte dann den Ausgang der alten.
- Holdout: Nach einem verlorenen und nachgebauten Tresor sagte der Vergleich „gleich“, weil er den Code von heute mit
  sich selbst verglich. Ein eigener bestandener Blick verdeckte die Sperre einer anderen Regel, die dieselbe Wette
  ist und durchgefallen war (das gab es schon vor Etappe 3). Ohne Spuren und mit anderen Einstellungen stand weiter
  das einfache „bestanden“. Der Gleichlauf im Urteil hat jetzt drei Stellen.
- Schatten: Zeilen ohne lesbare Uhrzeit zählen weiter ab ihrem Datum. Das steht jetzt im Bericht und in der Anleitung.

**Weitere Runden:** Ein Schlussprüfer über den ganzen Stand fand zwei weitere Funde im Laufzettel. Danach wurden die
Reparaturen selbst geprüft, in zwei Runden mit 9 und 3 kleineren Funden. Die letzte Runde fand nur noch Randfälle.
Alle sind behoben:
- Laufzettel: Eine Regel, die nicht neu geprüft werden konnte, stand mit den Werten eines früheren Laufs im neuen
  Zettel, und die Nachrechnung meldete eine falsche Abweichung. Jetzt nennt die Freigabe-Liste je Regel den Lauf, der
  sie wirklich geprüft hat, und der Abendbericht zeigt das. Das Ergebnis kommt erst nach der Freigabe-Liste in den
  Zettel, und ein Fehler dabei steht im Bericht. Eine mitten im Inhalt beschädigte Archivdatei kostete den ganzen
  Zettel des Laufs und wurde nie ersetzt.
- Holdout: Der Hinweis „Geerbte Sperre aufgehoben“ sagte bei einer Regel mit eigenem Blick, sie habe nie einen
  gehabt. Ein Gleichlauf knapp unter der Grenze zeigte trotz drei Stellen wieder die Grenze 0,950.
- `vorhersagen.py`: Ältere Zeilen mit \r\n oder mehreren Zeilenenden in einem Feld lasen falsch. Eine halbe Zeile konnte
  die nächste ganze schlucken. Nach einer Nummer mit zehn Stellen bekam jede neue Vorhersage dieselbe Nummer.
- Berichtstexte: Der Notaus-Hinweis, wenn unter `NOTAUS.txt` schon etwas liegt. „ca. nan Jahre“ im
  Validierungsbericht. Die Zählung der Schatten-Zeilen ohne Uhrzeit.

**Getestet:** 886 Tests bestanden, 68 davon neu in dieser Etappe (Cloud, Python 3.13.18, 372 Sekunden). Nach den drei
letzten kleinen Reparaturen liefen die betroffenen Module noch einmal. Auf dem Laptop lief die volle Reihe nicht, weil
dort kein Remote Control läuft. Geprüft ist alles nur mit künstlichen Kursen und dem nachgebauten Broker. Ein Prüflauf
mit echten Kursen und Laufzettel steht noch aus.

**Offen:**
- Ein echter CUSUM-Alarm des Verfalls-Checks löst weiter den Notaus aus. Der stoppt alles, auch das Schließen. Der
  Check schlägt so eingestellt über fünf Jahre bei etwa jeder dritten bis zweiten Strategie ohne Verfall an (Probe
  mit künstlichen Kursen: 105 von 253), und seine Vorlage ist nur etwa 400 Tage lang. Ob er stattdessen nur die
  Kaufsperre auslösen soll, entscheidet Awa.
- Der Fund zum Zähler für technische Fehler ist verschoben. Ihn zu beheben heißt festzulegen, was künftig den Notaus
  auslöst. Das ist eine Änderung an der Risiko-Schicht und braucht Awas Entscheidung. Mit den zwei Symbolen in
  `SYMBOLE` können drei unplausible Kurse in einem Lauf derzeit nicht vorkommen.
- Schatten: Ein Lauf am Wochenende wird einen Tag später gehandelt als möglich. Genauer geht es erst mit einem
  Börsenkalender (Schritt 3).
- Laufzettel: Der Makro-Score und der Konflikt-Index werden schon vor der Prüfung gebaut und nicht eingefroren. Diese
  Regeln lassen sich nur so weit nachrechnen, wie ihre Quelle heute noch dasselbe liefert. Prüfung 5 und die Punkte
  hängen am Versuchsbuch und werden beim Nachrechnen nicht verglichen. Ein Lauf mit echten Kursen steht noch aus.
