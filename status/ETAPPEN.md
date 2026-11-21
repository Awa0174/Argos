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
| Verfalls-Check meldet sofort „abschalten“ und löst den Notaus aus, wenn die Nachrechnung im Vergleichszeitraum keinen positiven Mittelwert hat | `validierung.verfall_pruefen`, `paper_trading_mt5.verfall_check` | Schritt 2 |
| Verfalls-Check bricht mit einem Rechenfehler ab, wenn der Jahres-Sharpe der Nachrechnung über etwa 2,25 liegt | `validierung._cusum_schwelle` | Schritt 2 |
| Im Schatten zählt nur das Datum der Stimme. Ein verspätet verarbeiteter Lauf wirkt rückwirkend | `schatten_auswerten.py` | Schritt 2 |
| „Holdout bestanden“ hängt am Namen der Regel, nicht an der geprüften Fassung | `regeln_pruefen.py` (Gesamt-Lauf) | Schritt 2 |
| `vorhersagen.csv` verträgt keine halbe Zeile und keine leere Datei: Der nächste Eintrag klebt an der halben Zeile, danach lässt sich die Datei nicht mehr lesen. Seit Etappe 2 bricht der Abendlauf dadurch nicht mehr ab, er warnt nur. Die Vorhersagen fehlen dann aber, bis die Datei repariert ist | `vorhersagen.py` | Schritt 2 |
| Der Zähler für technische Fehler sieht einen fehlenden Kurs, alte Kerzen und eine gescheiterte Abfrage der Positionen nicht. Umgekehrt lösen drei unplausible Kurse in einem Lauf den Notaus aus | `paper_trading_mt5.py`, `risiko.py` | Schritt 2 |
| Kein Laufzettel: Stand der Kurse, des Codes und der Pakete, Kosten und Zeitfenster eines Prüflaufs werden nicht gespeichert | `regeln_pruefen.py` | Schritt 2 |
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
