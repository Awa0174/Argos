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
| Der Zähler für technische Fehler sieht einen fehlenden Kurs, alte Kerzen und eine gescheiterte Abfrage der Positionen nicht. Umgekehrt lösen drei unplausible Kurse in einem Lauf seit dem 22.11.2026 die Kaufsperre aus, vorher den Notaus | `paper_trading_mt5.py`, `risiko.py` | verschoben, siehe Etappe 3 „Offen“ |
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
- Erledigt am 22.11.2026 (Awas Entscheidung, siehe Etappe 4): Ein echter CUSUM-Alarm des Verfalls-Checks löst nur
  noch die Kaufsperre aus, nicht mehr den Notaus. Der Check schlägt so eingestellt über fünf Jahre bei etwa jeder
  dritten bis zweiten Strategie ohne Verfall an (Probe mit künstlichen Kursen: 105 von 253), und seine Vorlage ist
  nur etwa 400 Tage lang.
- Der Fund zum Zähler für technische Fehler ist verschoben. Seit dem 22.11.2026 löst er die Kaufsperre aus, nicht den
  Notaus. Offen bleibt, ob ein fehlender Kurs, alte Kerzen und eine gescheiterte Abfrage der Positionen mitzählen und
  ob er über mehrere Abende zählt. Das braucht Awas Entscheidung. Mit den zwei Symbolen in `SYMBOLE` können drei
  unplausible Kurse in einem Lauf derzeit nicht vorkommen.
- Schatten: Ein Lauf am Wochenende wird einen Tag später gehandelt als möglich. Genauer geht es erst mit einem
  Börsenkalender (Schritt 3).
- Laufzettel: Der Makro-Score und der Konflikt-Index werden schon vor der Prüfung gebaut und nicht eingefroren. Diese
  Regeln lassen sich nur so weit nachrechnen, wie ihre Quelle heute noch dasselbe liefert. Prüfung 5 und die Punkte
  hängen am Versuchsbuch und werden beim Nachrechnen nicht verglichen. Ein Lauf mit echten Kursen steht noch aus.

## Etappe 4: Ereignisregister und Öl-Studie (22.11.2026)

Das ist Schritt 3 der Reihenfolge aus Etappe 1. Erfüllt Verbesserung 3 (Ereignisregister) und den ersten Teil von
Verbesserung 4 (Ereignisstudien und Chartvergleiche). Behebt die drei Funde aus Etappe 1 zur alten Ereignisstudie
(Kurslücke mitgezählt, zu viele Fehlalarme, kein Register und kein Börsenkalender).

**Vorab festgelegt:** Die Regel der Öl-Studie steht in `HYPOTHESEN.md` (Commit e50a79a). Sie wurde gepusht, bevor die
Liste gesammelt und bevor ein Kurs gerechnet wurde. Hauptzahl: Familie A (Kürzungen der OPEC, von OPEC+ oder
Saudi-Arabiens ab 2000, mindestens 0,1 mb/d), XLE, Einstieg zum ersten handelbaren Kurs, Ausstieg nach 5 Handelstagen,
netto nach 0,52 % Kosten, Vorzeichen-Tausch-Test zweiseitig. Widerlegt, wenn netto höchstens 0 oder p mindestens 0,05.
Bei weniger als 12 Ereignissen gibt es kein Urteil. Dazu die Gegenprobe G (Erhöhungen), die Nebenfamilie L
(Lieferausfälle ab 1 mb/d mit Menge von EIA oder IEA) und das Fallbeispiel 24.02.2022. Der Holdout ab 05.07.2022
bleibt zu.

**Umgesetzt:**
- `ereignisse/kalender.py`: Börsenkalender der NYSE mit Feiertagen, Sonderschließungen und verkürzten Tagen. Er
  findet zu jeder Nachricht den letzten Schluss davor (Bezugskurs) und den ersten Kurs danach, zu dem man handeln konnte.
- `ereignisse/register.py`: Ereignisregister mit strenger Prüfung beim Laden (Quelle, Familie, Menge, Zeitfenster mit
  Zeitzone und höchstens 3 Tagen, Märkte, Konsens) und die Abstandsregel von 20 Handelstagen.
- `ereignisse/auswertung.py`: neue Auswertung neben der alten Ereignisstudie. Lücke und handelbarer Teil getrennt,
  marktbereinigt über dieselbe Zeit, Vorzeichen-Tausch-, Vorzeichen- und Vertauschungstest, Holm über die Nebenzahlen.
  Mit doppelter Schwankung nach dem Ereignis gibt es 4,5 % Fehlalarme statt 25 %.
- `ereignisse/bericht.py` und `ereignisse/oel_studie.py`: Startprogramm mit Probelauf, Chart Tag -5 bis +20,
  Horizonte 1, 5 und 20 Tage, Median, Streuung, Gegenbeispiele, alles nach Kosten. Der Holdout wird vor jeder Rechnung
  abgeschnitten. Jeder Lauf bekommt einen Laufzettel (Kennung S), `python laufzettel.py --studien` zeigt sie.
- `ereignisse/ANLEITUNG_EREIGNISSE.md`: Anleitung für Awa.
- `ereignisse/oel_register.csv` und `ereignisse/oel_verworfen.csv`: die Ereignisliste (unten).

**Ereignisliste:** Die Liste entstand, ohne dass jemand einen Kurs angesehen hat. Fünf Sammler und fünf Prüfer haben
Kandidaten von 2000 bis November 2026 zusammengetragen. Alle Helfer zusammen dürfen nur etwa 100 Webseiten pro Stunde
abrufen. In der ersten Runde ist deshalb vieles nur aus dem Gedächtnis entschieden worden. Danach wurde in sieben Runden
jede Entscheidung, die nicht an einer gelesenen Quelle hing, gegen gelesene Quellen nachgeprüft: die strittigen Fälle,
die Fälle im Holdout, 48 Kandidaten ohne Quelle (45 haben jetzt eine) und zuletzt 92 verworfene Fälle, bei denen Sammler
und Prüfer sich nur aus der Erinnerung einig waren. Diese letzte Runde fand keine übersehene Kürzung. Sie hat drei
Fälle von keine auf unklar gesetzt (eine Zuteilung an neue Mitglieder 2007, eine russische Umstellung von Ausfuhr- auf
Förderkürzung 2024, ein Ausfall 2007) und bei einer Erhöhung von 2021 das Fenster auf die erste Meldung vorgezogen.

Für A und G gilt als Beleg die Pressemitteilung der OPEC oder des saudischen Energieministeriums, sonst zwei
unabhängige Quellen. Fehlt das, steht der Fall als unklar in `oel_verworfen.csv`, mit der Familie, in die er gezählt
käme. Mit diesen Fällen wird nur zur Kontrolle gerechnet.

Zweimal wurde gegengelesen, ob die Regel auf alle Fälle gleich angewendet ist, und jeder Fund wurde von einem zweiten
Prüfer nachgestellt. Die erste Runde änderte 23 Fälle, vor allem bedingte Beschlüsse (es zählt der Tag der ersten
Bekanntgabe) und spiegelbildliche Fälle bei A und G. Die zweite Runde betraf den Holdout und die Lieferausfälle: Fünf
Ausfälle stehen jetzt als unklar, weil die Menge beim ersten Bericht unter 1 mb/d lag oder nicht von EIA oder IEA
stammt, zwei doppelte Einträge sind zusammengeführt. Eine Suche nach fehlenden Treffen schlug 36 Termine vor. Sieben,
die in eine Familie fallen könnten, wurden online geprüft. Für 2022 bis 2026 wurden zusätzlich die Mitteilungen der
OPEC durchgesehen. Dabei kam kein fehlender Beschluss heraus, nur vier Treffen ohne Beschluss.

Ergebnis: 58 Ereignisse im Register und 259 verworfene Kandidaten mit Grund. Zwei Kandidaten ohne einzelnen Zeitpunkt
(Fenster über 3 Tage) sind nicht aufgenommen: MEXIKO-2001-11 und AUSFALL-2026-10, beide ohne Familie.

| Familie | gesamt | vor dem Holdout | davon nach Abstandsregel | im Holdout (nach Abstandsregel) |
|---|---|---|---|---|
| A, Kürzungen | 23 | 17 | 17 | 6 (5) |
| G, Erhöhungen | 31 | 16 | 12 | 15 (12) |
| L, Lieferausfälle | 3 | 1 | 1 | 2 (2) |
| F, Fallbeispiel | 1 | 1 | 1 | 0 |

17 Kürzungen vor dem Holdout reichen für ein Urteil (mindestens 12). Verworfen sind 196 Fälle ohne Familie und 63
unklare: 19 mit A, 17 mit G, 23 mit L und 4 ohne Familie. Das einzige L vor dem Holdout ist der Angriff auf Abqaiq am
14.09.2019. Die Libyen-Blockade vom Januar 2020 steht jetzt als unklar, weil beim ersten Bericht nur 0,8 mb/d genannt
waren.

Grenzfall Fallbeispiel: Das Fenster für den 24.02.2022 beginnt um 00:00 Moskauer Zeit, das ist 16:00 New Yorker Zeit
am 23.02., genau der Schluss. Weil dieser Schluss damit nicht sicher vor der Nachricht liegt, ist der Bezugskurs der
Schluss vom 22.02. Die Lücke reicht dadurch über einen Handelstag mehr.

Drei Quelladressen nennen im Namen eine Ölpreisbewegung am Tag des Ereignisses (Überschriften von Agenturen, bei
ONOMM-2022-09-05, SAUDI-2011-02-25 und GRUPPE-2023-07-03). Die Helfer hatten die Anweisung, Preisangaben zu überlesen,
und keine Einordnung stützt sich darauf. Kurse von XLE, XOP oder JETS hat niemand angesehen.

**Gegenprüfung:** Zwei Prüfrunden am Code mit 17 und 13 Funden, alle behoben, jede Reparatur mit Test:
- Erste Runde: verkürzte Tage genau nach dem NYSE-Kalender und Bezugskurs mit dem echten Schluss. Holm über alle
  Nebenzahlen, auch A gegen G und die Kontrolle, und für jede Zahl Gegenbeispiele und „netto über 0“. p-Werte ohne
  irreführendes Runden. Versuche werden gezählt, Änderungen an der Liste stehen im Bericht, jeder Lauf hat einen
  eigenen Bericht. Die prüfbaren Teile der Auswahlregel (ab 2000, Menge, Vorzeichen) prüft das Programm selbst, und der
  Holdout wird vor dem Bereinigen abgeschnitten.
- Zweite Runde: Das Register wird streng gelesen. Ein vergessenes Anführungszeichen verschluckt keine Ereignisse mehr,
  und ein Feld über mehrere Zeilen ist ein Fehler. Klare Meldungen bei UTF-16, gesperrter Datei, leerem Spaltennamen,
  Zahlen wie -inf und Zeiten am Kalenderrand. `--kurse-von` vergleicht mit dem nachgerechneten Lauf, und unveränderte
  Kontrollzeilen zählen in Holm nicht doppelt.
- Danach zählt die Abstandsregel die Handelstage nur einmal statt je Paar (gleiches Ergebnis, 0,1 statt 70 Sekunden).

**Getestet:** Die volle Reihe lief mit der endgültigen Liste: 924 Tests bestanden, nach Etappe 3 waren es 886
(Cloud, Python 3.13.18, 498 Sekunden). Die Tests der Ereignisse und des Laufzettels (58, davon ein neuer, der die
mitgelieferten Listen lädt und die prüfbaren Teile der Regel ohne Kurse prüft) liefen auch einzeln mit der
endgültigen Liste. `python -m ereignisse.oel_studie --nur-pruefen` lädt beide Listen ohne Fehler. Mit echten Kursen
ist nichts gerechnet. Das ist Absicht: Die Liste sollte fertig sein, bevor jemand einen Kurs sieht.

**Ergebnis (22.11.2026, Laptop): widerlegt.** Lauf S261122-150456-e221 mit den Yahoo-Kursen vom 22.11.2026, der
Holdout vor der Rechnung abgeschnitten. Hauptzahl: Familie A, XLE, 5 Tage, nach Kosten -1,26 % im Mittel bei
17 Ereignissen, p = 0,343. Ohne Kosten -0,74 %, Median +0,66 %, 10 von 17 über null, das schlechteste Ereignis
-15,1 %, das beste +7,0 %. Die Lücke bei XLE lag im Mittel bei +0,05 %. Keine Nebenzahl liegt nach Holm unter 0,05.
Der Vorlauf S261122-150316-04d2 mit den Kursen vom 21.11.2026 ergab dieselben Zahlen und zählt mit ihm als ein
Versuch. Bericht, Zahlen und Charts liegen in `ereignisse/ergebnisse/`, das Ergebnis steht in `HYPOTHESEN.md`. Aus der
Studie wird keine Handelsregel gebaut. Der Holdout bleibt zu.

**Gegenprüfung des Rechenwegs (nach dem Lauf):** Drei Prüfer haben unabhängig den ganzen Weg von der Archivdatei bis
zur Hauptzahl nachgerechnet: künstliche Kurse im Yahoo-Format über den echten Abruf ins Archiv, mit eingepflanztem
Effekt (+3 % ergibt +2,46 % netto, -3 % ergibt -3,57 %, beides auf 1e-16 wie die eigene Rechnung), Dividenden in und
neben den Fenstern, Splits, drei Arten Zeitzone und Unsinn ab 05.07.2022 (die Zahlen bleiben bitgleich). Eingebaute
Fehler wie fehlende Dividenden, falscher Tag oder umgedrehte Richtung fallen auf. Kein Fund verfälscht die Zahlen.
Die ersten zwei Funde haben je zwei Gegenprüfer nachgestellt und für diesen Lauf als ohne Wirkung bestätigt, der
dritte betrifft nur den Bericht:
- Fällt Yahoo beim Abruf aus, springt Stooq ein. Dessen Kurse haben keine Dividenden, und die Studie sagt das nicht.
  Beide echten Läufe hatten nachweislich Yahoo-Kurse: Ihre Zahlen weichen nur um 1e-7 ab, ein Stooq-Ersatz hätte
  1000-mal mehr verschoben. Für künftige Studien sollte `kurse_echt` abbrechen oder warnen, wenn `Adj Close` fehlt.
- Eine fremde Änderung an `validierung.py`, auch nur an einem Kommentar, ändert den Fingerabdruck des Codes. Der
  nächste Lauf zählt dann als neuer Versuch. Das ist streng, aber kein Rechenfehler.
- Abweichungen vom Börsenkalender stehen nur auf dem Bildschirm, nicht im Bericht. Die Zahl der Kurstage passt im
  echten Lauf genau zum Kalender.

Nicht prüfbar ohne echte Kurse: ob Yahoos frühe Eröffnungskurse (vor 2005) echt sind. Wären sie nur der Schluss des
Vortags, verschöbe sich bei 6 der 17 Ereignisse die Aufteilung in Lücke und handelbaren Teil. In der Nachstellung mit
künstlichen Kursen änderte das die Hauptzahl um etwa 0,45 Punkte. Das Urteil kippt dadurch nicht (-1,26 % bei
p = 0,343).

**Entschieden (Awa, 22.11.2026):** Ein Alarm sperrt nur noch Käufe. Drei technische Fehler in Folge und ein Alarm des
Verfalls-Checks („abschalten“) lösen die Kaufsperre aus, nicht mehr den Notaus. Das Programm legt `KAUFSPERRE.txt`
an. Der Abendlauf kauft dann nichts Neues, er schließt aber weiter Positionen und setzt weiter fehlende Stops. Die
Sperre bleibt, bis Awa die Datei löscht. `NOTAUS.txt` stoppt weiter alles, kommt aber nur noch von Hand. Umgesetzt mit
Tests in `risiko.py`, `validierung.py`, `paper_trading_mt5.py`, `abendbericht.py`, Backtest, Diagnose und Oberfläche.
Eine Gegenprüfung des Umbaus fand sieben Punkte, alle behoben und mit Test: Die Probeorder kauft nicht, solange
`KAUFSPERRE.txt` liegt (vorher hielt der Notaus sie auf). `--orderfehler-zuruecksetzen` sagt genau, welche Sperre
endet, und warnt, wenn `KAUFSPERRE.txt` oder `NOTAUS.txt` noch liegt. Liegen Notaus und Kaufsperre zugleich, nennen
Ausgabe, Abendbericht und Oberfläche beide. Ein weiterer Alarm hängt seinen Grund an, statt den ersten zu
überschreiben. Dazu kamen Anleitungen und fehlende Prüfungen in drei Tests. In der Diagnose vom 20.11.2026 hat
dieser Baustein nie ausgelöst, ihre Zahlen ändern sich nicht. Die volle Reihe lief danach einmal: 956 Tests bestanden
(Cloud, Python 3.13.18, 418 Sekunden). Auch das ist nur gegen den nachgebauten Broker geprüft.

**Offen:**
- Die meisten Beschlüsse haben nur ein Datum und keine Uhrzeit. Das Fenster ist dann der ganze Tag in Ortszeit, und der
  Einstieg liegt oft einen Handelstag später als möglich. Das macht den handelbaren Teil eher kleiner, nie zu groß.
- Einige Pressemitteilungen sind in Wiedergaben gelesen (etwa Euro-Petrole oder Scoop), nicht auf opec.org selbst.
- Die Familie L ist klein und entscheidet nichts. Viele Ausfälle stehen als unklar, weil die Menge der EIA oder IEA
  fehlt.
- Der Holdout bleibt zu. Seine Liste steht schon, damit sie später nicht nach den Kursen angepasst werden kann.
- Aus Etappe 3 offen: ob ein fehlender Kurs, alte Kerzen und eine gescheiterte Abfrage der Positionen als technischer
  Fehler zählen und ob der Zähler über mehrere Abende zählt.
- Am Abend des Alarms wird noch gekauft, weil der Verfalls-Check am Ende des Laufs rechnet. Die Sperre gilt ab dem
  nächsten Lauf. Löscht Awa `KAUFSPERRE.txt`, während der Check weiter anschlägt, kauft der nächste Abend einmal, dann
  kommt die Sperre zurück.
- Erledigt am 22.11.2026: Auf dem Laptop liegt seitdem der Stand von main nach PR #16, also auch Etappe 3 und die
  Kaufsperre.

## Laptop-Testlauf (22.11.2026)

Nach dem Abgleich liefen auf dem Laptop 226 Tests. Drei scheiterten, nur dort. Keiner der Fehler lag in der Kaufsperre
oder änderte, was gehandelt wird:
- Der Datei-Beobachter (`dateien_beobachten` in `validierung.py`) zählte einen Versuch von pandas als Lesen einer
  Datei. Der Laptop hat pandas 3.1.1, die Cloud 3.0.5. pandas 3.1 versucht beim ersten `read_csv`,
  `/sys/fs/cgroup/cpu.max` zu öffnen, auch unter Windows, wo es die Datei nicht gibt. Jetzt gilt unter Windows ein Pfad
  von Linux als System, wenn dort nichts liegt. Liegt dort etwas, zählt er weiter: `/dev/merkmal.csv` ist unter
  Windows `C:\dev\merkmal.csv`. `/dev/shm` zählt jetzt überall, weil dort jedes Programm schreiben kann.
- Die nachgebaute MT5 (`mt5_attrappe.py`) rechnete die Kerzenzeit mit der Uhr des Rechners. In Berlin begann die
  letzte Kerze am Vortag um 23 Uhr, zwei Tests sahen einen Tag zu wenig. Jetzt rechnet sie in UTC wie MT5 und führt
  dahinter die laufende Kerze, die `tageskerzen()` weglassen muss. `paper_trading_mt5.py` las die Zeit schon richtig.

**Gegenprüfung:** Zwei Runden mit zusammen elf Prüfern. Die Reparaturen hielten. Gefunden wurden dazu ältere Fallen,
die nur auf dem Laptop oder erst später zuschlagen. Alle sind behoben und mit Test belegt:
- Ein Test in `test_regeln.py` rief die Holdout-Schlussprüfung gegen den echten Projektordner auf. Wäre SMA 200 (GLD)
  auf dem Laptop freigegeben, hätte er den echten, einmaligen Holdout geöffnet. Dort ist keine Regel freigegeben,
  passiert ist also nichts. Jetzt sehen alle Tests in `test_regeln.py` einen Ordner auf Zeit.
- Weitere Tests lasen oder schrieben echte Dateien im Projektordner: Holdout-Tresor und Freigabe-Liste (Paper
  Trading), SEC-Zwischenspeicher und `unternehmen/konsens.csv`, `konsens.csv`, `alternativ_bericht.txt` und eigene
  Listen in `alternativ/ereignisse` und `alternativ/trends`. Eine Spur über die ganze Reihe zeigt: Kein Test schreibt
  mehr in den Projektordner. Mit absichtlich kaputten eigenen Dateien bestehen die betroffenen Tests weiter.
- Tests mit festen Tagen im November 2026 wären ab dem 17.12.2026 auf jedem Rechner gescheitert oder hätten nichts mehr
  geprüft, weil eine Vorhersage nach der echten Uhr ihr Ziel verpasst. In den Paper-Trading-Tests entsteht eine
  Vorhersage jetzt am Abend nach der letzten Kerze.

**Getestet:** Die volle Reihe lief zweimal mit 960 Tests, alle bestanden: einmal wie in der Cloud (UTC, pandas
3.0.5, 364 Sekunden) und einmal wie auf dem Laptop (Berlin-Zeit, pandas 3.1.1, 324 Sekunden). Ein neuer Test läuft
nur unter Windows und wurde in der Cloud übersprungen. Unter Windows selbst läuft die Reihe erst auf dem Laptop.

**Offen:**
- Beim Wiederanlauf fragt `auftragsbuch.py` die Geschäfte mit einem Zeitfenster in UTC ab, MT5 führt Zeiten in der
  Zeit des Servers. Bei Servern östlich von UTC (üblich) ist das Fenster nur breiter. Bei einem Server westlich von UTC
  könnten Geschäfte der letzten Stunden fehlen. Nicht geändert, weil es die Logik nach einem Stop betrifft.

## Trend-Korb als Referenz (22.11.2026)

Verbesserung 7 aus dem Fahrplan: Bringt die Trendregel im Trend-Korb nach Kosten mehr Ertrag pro Schwankung als
derselbe Korb ohne Timing? Und wie sieht das gegen eine vorab festgelegte Mischung aus Korb und Cash aus?

**Vorab festgelegt:** in `HYPOTHESEN.md` unter „Studie: Trend-Korb gegen gehaltenen Korb“ (Commits ebbd9bc und
9c81a8e, beide gepusht, bevor der Korb einen echten Kurs gesehen hat). Hauptzahl: Sharpe-Unterschied Trend-Korb minus
gehaltener Korb nach Kosten, `validierung.vorteil_gegen` mit 2000 Durchläufen, Blöcken von 20 Tagen, seed 0.
Widerlegt, wenn der Unterschied nicht größer als null ist oder p mindestens 0,05. Unter 2520 Messtagen kein Urteil.
Kurse: je Markt der neueste Abruf aus `echtdaten/` bis einschließlich 21.11.2026. Messfenster vom 261. gemeinsamen
Kurstag bis zum letzten vor dem 05.07.2022 (erwartet 20.02.2007 bis 01.07.2022, 3870 Tage). Der Holdout bleibt zu,
diese Studie ist keine zweite Tür zu ihm.

**Umgesetzt:**
- `referenz/trendkorb_studie.py`: liest die Kurse, schneidet alles ab dem 05.07.2022 sofort ab, prüft die Kurse
  (nur Yahoo, an den genutzten Tagen Adj Close, Open und Close größer als null, höchstens 20 fehlende Handelstage der
  NYSE, kein doppelter Tag), bereinigt und gleicht an, rechnet die drei Körbe (Trend-Korb, gehaltener Korb,
  70 % Korb und 30 % Cash) und alle Nebenzahlen (a) bis (e). Bericht auf Deutsch, Chart mit dem Verlauf und dem
  Rückgang vom Hoch, Zahlen als `.json`.
- Laufzettel wie bei der Öl-Studie: Jeder echte Lauf friert seine Kurse ein und lässt sich mit `--kurse-von`
  nachrechnen. Der Bericht sagt, welche Fassung (Kursstand, Code, Kosten, Mischung) das ist, was sich geändert hat und
  welcher Lauf entscheidet: der erste vollständige mit echten Kursen.
- Ein Abbruch passiert immer vor dem Rechnen und hinterlässt keinen Laufzettel. Der doppelte Tag ist als Abbruch
  dazugekommen, weil sich mit ihm nicht rechnen lässt. Er sieht keine Zahl und ändert keine Regel.
- `referenz/ANLEITUNG_REFERENZ.md`, Hinweise in `laufzettel.py`, Probeläufe in `.gitignore`.

**Gegenprüfung:** vier Blickwinkel (Treue zur Vorab-Festlegung, Holdout und Abbrüche, Rechnung, Ablauf und Bericht),
jeder Fund von einem zweiten Prüfer nachgestellt, danach eine zweite Runde nur über die Reparaturen. Die Rechnung und
der Holdout hatten keinen Fund. Alle echten Funde betrafen die Frage, welcher Lauf entscheidet, und die Meldungen.
Sie sind behoben und mit Test belegt:
- Der Fingerabdruck des Codes ließ das Bereinigen der Kurse (`ereignisse/auswertung.py`) und den Börsenkalender
  (`ereignisse/kalender.py`) aus. Eine Änderung dort hätte als „nichts geändert“ gegolten. Jetzt zählen beide zum Code
  der Studie. Das zählt Versuche strenger, an der Entscheidung ändert es nichts.
- Ließ sich der Laufzettel nicht schreiben (unter Windows etwa, wenn ein Sync- oder Virenprogramm die Datei kurz
  sperrt), oder ging er bei einem Umzug verloren, hätte sich ein späterer Lauf ebenfalls für den entscheidenden
  gehalten. Jetzt rechnet ein echter Lauf ohne Laufzettel gar nicht. Die Zahlen (`.json`) entstehen vor dem Bericht
  und belegen einen vollständigen Lauf auch ohne Ergebnis-Eintrag, auch nach einem Umzug des Projektordners und auch,
  wenn der Laufzettel ganz fehlt. Es entscheidet der zeitlich erste vollständige Lauf. Die Zahlen nennen auch ihre
  Fassung, so zählt ein Lauf ohne Laufzettel bei den Versuchen mit.
- Die Hinweise nach einem gescheiterten Ergebnis-Eintrag unterscheiden jetzt Probelauf, Nachrechnen und echten Lauf.
- Fehlte ein Abruf bis 21.11.2026 oder der Ordner `echtdaten/`, riet die Meldung zu einem neuen Abruf, der nie
  genommen wird. Jetzt sagt sie das. `python laufzettel.py --studien` zeigt einen Lauf ohne Ergebnis-Eintrag nicht mehr
  als sicher abgebrochen. `LAPTOP_EINRICHTEN.md` nennt `laufzettel_studien.jsonl` beim Umzug.

**Getestet:** 27 neue Tests in `referenz/test_trendkorb_studie.py`, alle mit künstlichen Kursen und in einem Ordner
auf Zeit. Sie prüfen unter anderem: alle Werte wie in `HYPOTHESEN.md`, Unsinn nach dem 05.07.2022 ändert keine Zahl
und löst keinen Abbruch aus, jeden Abbruchgrund (fremde Quelle, fehlende Spalte oder fehlender Markt, schlechte Werte
an genutzten Tagen, zu viele fehlende Tage, doppelter Tag, kein Abruf bis 21.11.2026, veränderte Archivdatei, fehlende
eingefrorene Kurse, fremder oder unvollständiger Laufzettel, fehlendes Paket oder fehlender Ordner), ein späterer
Abruf nach dem 21.11.2026 wird nicht genommen, ohne Trend kein belegter Vorteil (Sharpe-Unterschied -0,27, p 0,945),
mit eingepflanztem Trend ein klarer (+0,89, p unter 0,001), Nachrechnen ergibt „Gleich.“. Die volle Reihe lief vor
der Gegenprüfung zweimal mit 983 Tests, alle bestanden: wie in der Cloud (pandas 3.0.5, 358 Sekunden) und wie auf dem
Laptop (Berlin-Zeit, pandas 3.1.1, 325 Sekunden). Nach den Reparaturen lief sie noch einmal mit 987 Tests, alle
bestanden (Cloud 412 Sekunden, wie auf dem Laptop 351 Sekunden). Die letzte kleine Änderung danach betraf nur
`referenz/`: Die 85 Tests von `referenz/`, `ereignisse/` und `test_laufzettel.py` liefen in beiden Fassungen durch.

**Ergebnis (23.11.2026, Lauf S261123-013346-cd9d auf dem Laptop):** widerlegt. Sharpe-Unterschied nach Kosten
+0,13 (Trend-Korb 0,63, gehaltener Korb 0,50), p = 0,218. Kein belegter Vorteil. Der Trend-Korb war ruhiger, aber nicht
ertragreicher: größter Rückgang -11,8 % statt -35,9 %, Schwankung 7,1 % statt 13,0 % pro Jahr, Ertrag 4,3 % statt
5,8 % pro Jahr. Der Vorsprung stammt fast ganz aus 2007 bis 2011. Alle Zahlen und die Einordnung stehen in
`HYPOTHESEN.md`, der Bericht in `referenz/ergebnisse/`. Der Laptop rechnete genau den Code aus main (gleicher
Fingerabdruck). Ein erster Lauf drei Minuten vorher brach ohne Ergebnis ab und entscheidet nichts.

**Offen:**
- Cash bringt in der Rechnung 0 % Zins. Das benachteiligt den Trend-Korb leicht und steht im Bericht.
- Die vorab gewählte Mischung (70 %) schwankte 27 % mehr als der Trend-Korb. Ein fairerer Vergleich bei gleicher
  Schwankung wäre ein neuer, vorab festzulegender Versuch, kein Umdeuten dieses Ergebnisses.
- Auf dem Laptop (pandas 3.1.1) warnt `laufzettel.py` beim Auftauen eingefrorener Kurse, dass
  `float_precision="round_trip"` in pandas 4 wegfällt. Heute ist das nur eine Warnung. Vor einem Wechsel auf pandas 4
  muss das geändert und das Nachrechnen erneut geprüft werden.
- Im Chart überlagern sich die Beschriftungen am rechten Rand, wenn zwei Körbe fast gleich enden. Nur Optik. Eine
  Änderung am Code der Studie wäre für spätere Läufe eine neue Fassung.
- Die Tests der Studie brauchen auf dem Laptop etwa drei Minuten, in der Cloud etwa 40 Sekunden.
 
## Argos Intraday · Etappe 1 (25.11.2026)

- Lesender MT5-Datencheck für M1, M5, M30, Sitzungsabdeckung und vier Quote-Fenster. Preisabruf setzt eine bestätigte Regelregistrierung in HYPOTHESEN.md voraus. Die angefragten Datumsgrenzen werden vor dem Verbindungsaufbau und im Datencheck geprüft.
- MT5-Randdatumsabfrage vom Laptop am 25.11.2026. Die ältesten sichtbaren Kerzen beginnen in New Yorker Zeit am 13.08.2026 (M1), 29.04.2025 (M5) und 02.04.2018 (M30). Alle drei Abfragen lieferten 100.000 Kerzen. Der Holdout ist daher wie vereinbart ab 01.01.2025 festgeschrieben. Preis- und Tickabdeckung im Entwicklungsfenster stehen noch aus.
- Der vorläufige Replay-Kern verarbeitet künstliche Quotes, erfasst Ausfälle und berechnet Cash-, Long- und handelszahlgleiche Vergleiche. Sieben gezielte Tests prüfen die Attrappe, die Zeitsperre und den Simulationskern.
- Offen sind die historische Tickabdeckung, die Brokerkosten, die wirtschaftliche Bestehensgrenze, der Replay-Laufzettel und die Einbindung in das Dashboard. Schattenbetrieb, KI und Demo-Ausführung folgen nach den vorgesehenen Prüfungen.

Für den nächsten Schritt im Projektordner bei geöffnetem MT5 ausführen:

```powershell
.\.venv\Scripts\python.exe -m intraday.datencheck_mt5
```

**Ergebnis der historischen Stichprobe (25.11.2026):** M30 ist in 1246 von 1258 US-Sitzungen vollständig. Für M1 und M5 lieferte das Terminal im Entwicklungsfenster keine Kerzen. Alle vier Tickfenster waren an 177 von 180 vorab über die Monate verteilten regulären Sitzungen brauchbar. Das sind 98,3 % der Stichprobe. Der Broker-Handelsmodus ist gesperrt. Der Bericht liegt unter `intraday/ergebnisse/datencheck_20261125T000838Z.md`.

**Vollprüfung (25.11.2026):** Alle vier Fenster lagen an 1233 von 1249 regulären Sitzungen vor. Je Jahr waren es 243/251 (2020), 251/251 (2021), 247/250 (2022), 247/248 (2023) und 245/249 (2024). Es fehlen fünf Ausstiegsfenster, bei denen ein Replay prüfen muss, ob ein Einstieg vorlag. Der Median-Spreads beträgt an Einstieg und Ausstieg jeweils 0,51 Basispunkte. Bericht `intraday/ergebnisse/datencheck_20261125T001539Z.md`, archivierter Tick-SHA-256 `d13879bcb189589b79006167d8ac71daf54dfc4d2d54f4829de136e84e93afd3`. Bis hierhin wurden keine Strategierenditen berechnet. Die nächste Etappe ist die Festschreibung der Kostenannahmen und Entscheidungskriterien vor dem Replay.

## Argos Intraday · US500-Replay v1 (25.11.2026)

Entwicklungslauf `S261125-002113-0ca0`, 2020–2024. 1233 von 1249 regulären Sitzungen ausgewertet, 677 abgeschlossene Strategietrades. Zwei Ausstiege fehlten nach einem möglichen Einstieg der täglichen Long-Referenz. Die Daten- und Stichprobengrenzen waren erfüllt.

Momentum erzielte netto −1,70 bp je auswertbarer Sitzung beziehungsweise −3,10 bp je Trade. Täglich Long lag bei −2,33 bp, die handelszahlgleiche Zufallsreferenz bei −1,25 bp. Der Vorteil gegen täglich Long betrug +0,63 bp mit 95-%-Block-Bootstrap-Intervall [−0,67; +1,79] bp. Unter doppelten Kosten lag Momentum bei −3,22 bp je Sitzung. Urteil: auf den Entwicklungsdaten nicht bestanden. Der Holdout bleibt geschlossen. Tagesprotokoll, Ergebnis und Laufzettel liegen in `intraday/ergebnisse/`.

## Argos Intraday · US500 mit spätem Signal (25.11.2026)

Die neue Fassung ist vor dem Abruf registriert. Sie misst den Mittelkurs strikt vor 15:30 New Yorker Zeit. Einstieg, Ausstieg, Kosten, Zeitraum und Entscheidungsschwellen entsprechen v1. Das neue Zeitfenster wird für alle regulären Sitzungen aus 2020–2024 separat abgefragt und unveränderlich archiviert. Beide Datenabdrücke gehen in den Laufzettel ein. Neun gezielte Tests bestanden. Im Ausführungskontext der Entwicklungsumgebung war kein MT5-Terminal sichtbar. Der neue Abruf und das Ergebnis stehen aus.

Am Laptop mit geöffnetem Terminal im Projektordner ausführen:

```powershell
.\.venv\Scripts\python.exe -m intraday.replay_starten --spaet --mt5-abrufen
```

**Ergebnis:** Lauf `S261125-011320-b9a4` abgeschlossen. Der Zusatzabruf enthielt an 1246 Sitzungen einen gültigen Signalquote, ohne Abruffehler. 1237 von 1249 regulären Sitzungen waren paarweise auswertbar, mit 683 abgeschlossenen Strategietrades. Netto −1,51 bp je Sitzung (−2,73 bp je Trade), täglich Long −2,53 bp, Zufallsreferenz −1,45 bp. Der Vorteil gegen täglich Long lag bei +1,02 bp, 95-%-Intervall [−0,18; +2,17] bp. Unter doppelten Kosten lag die Regel bei −3,03 bp je Sitzung. Urteil: auf den Entwicklungsdaten nicht bestanden. Der Holdout ab 2025 bleibt geschlossen. Damit ist die Untersuchung der beiden Schlussphasenregeln für US500 abgeschlossen.

## Argos Intraday · Daten für ungewöhnlich aktive Einzelaktien (25.11.2026)

Die im US500-Bericht gespeicherte MT5-Liste umfasst 13.226 Symbole. AAPL, MSFT, NVDA, TSLA, AMD und PLTR sind enthalten. Die historischen Kürzel TWTR, ATVI, SIVB, FRC, SAVE und BBBY fehlen in dieser Liste. Für einen breit angelegten Aktientest brauchen wir das je Sitzung gültige Universum. Eine aktuelle Terminal-Liste reicht dafür nicht.

Die lesende Stichprobe `python -m intraday.aktien_datencheck_mt5` meldet M1/M5-Randdaten, Minutenabdeckung, befülltes Stückvolumen und Quote-Verfügbarkeit für fest gewählte Titel und Tage. Zehn gezielte Tests bestanden. Der Terminalprozess war aus der Entwicklungsumgebung nicht sichtbar. Die Stichprobe mit echten Terminalsitzungen steht aus.

Alternativquelle für einen kleinen historischen Probelauf ist Alpaca mit explizitem SIP-Feed und historischer Abfrage. In der Umgebung ist kein Zugang eingerichtet. Für das historische Universum kommt Massive All Tickers mit Datum infrage. Der Gratisplan reicht nach Anbieterangaben zwei Jahre zurück. NBBO-Quotes sind bei Massive separat tarifgebunden. Anbieterzugang und Historiengrenzen vor einer Studienfreigabe mit einer festen Stichprobe prüfen. Es wurden keine Einzelaktienrenditen gerechnet.

**MT5-Stichprobe abgeschlossen:** In den 18 Kombinationen aus sechs aktuell sichtbaren Aktien und drei festgelegten Tagen in 2022–2024 lieferte MT5 keine M1-Balken und keine Quotes in den Ausführungsfenstern. Die Randabfrage zeigt M1 erst ab November 2025 und M5 seit Oktober 2021. Historisches M5-Stückvolumen wurde nicht geprüft. M5 allein kann die fehlenden Ausführungsquotes nicht ersetzen. Bericht: `intraday/ergebnisse/aktien_datencheck_mt5.md`. Nächste Quellenprobe: historische SIP-Minutenbalken und Quotes für dieselben Stichprobentage und zusätzlich einen damals börsennotierten, inzwischen delisteten Kontrolltitel. Dafür fehlt ein Alpaca-Datenzugang.

Die lesende Alpaca-Probe ist als `python -m intraday.aktien_datencheck_alpaca` vorbereitet. Sie prüft die 18 bisherigen Aktie-Tag-Kombinationen und TWTR am 15.02.2022 über den historischen SIP-Feed. Selektiert wird jeweils das am Datum gültige Kürzel. Der Bericht enthält nur Abdeckung und Verfügbarkeit. Die künstliche Prüfung deckte 19 Fälle, 57 Abfragen und API-Paginierung ab. Die echte Abfrage wartet auf lokal hinterlegte Zugangsdaten. Die API-Schlüssel werden über `schluessel.env` geladen.

**Echte Alpaca-SIP-Probe abgeschlossen:** Alle 19 Aktie-Tag-Kombinationen lieferten 390/390 Minutenbalken, positives Stückvolumen in den ersten fünf Minuten und gültige Bid-/Ask-Quotes in beiden Ausführungsfenstern. Der Kontrollfall TWTR am 15.02.2022 war vollständig. Bericht: `intraday/ergebnisse/aktien_datencheck_alpaca.md`. Der Zugang liefert die für den Test benötigten Datenarten. Ein stichtagsbezogenes Aktienuniversum für den breiten Versuch steht noch aus. Es wurden keine Strategierenditen berechnet.

**Historische Listenprobe:** `python -m intraday.aktienuniversum_sec` extrahiert die US-Stammaktienpositionen aus drei bereits vor dem jeweiligen Stichtag veröffentlichten SPY-Fondsberichten. Für 15.02.2022, 15.02.2023 und 15.02.2024 ergeben sich 479, 479 und 476 eindeutige CUSIPs. Die Listen enthalten die im Bericht gemeldeten Positionen. Sie bilden ein historisches Large-Cap-Universum für eine mögliche Vorstudie ab. Das tagesgenaue Universum aller gelisteten US-Aktien steht weiterhin aus.

Die CSV `intraday/ergebnisse/aktienuniversum_sec.csv` hält Bestandsdatum, Veröffentlichungsdatum, CUSIP/ISIN, EDGAR-Meldung und SHA-256 fest. Die ursprünglichen SPY-Meldungen enthalten in diesen Zeilen keine Ticker. Ein OpenFIGI-Gegencheck lieferte für Twitter und Activision die gesuchten Kürzel, für SVB und First Republic hingegen die späteren OTC-Kürzel SIVBQ und FRCB. Historische Ticker müssen für einen Replay deshalb datiert zugeordnet werden. Die drei angefragten FINRA-Tagesdateien antworteten mit HTTP 403. Ein kostenpflichtiger Datenzugang wurde nicht eingerichtet. Die Quellenprüfung berechnete keine Renditen.

Die CSV wurde auf 1.434 eindeutige Stichtag-CUSIP-Paare und Veröffentlichung vor dem jeweiligen Stichtag geprüft. Twitter steht in beiden älteren Fondslisten. Am zweiten Prüftag, dem 15.02.2023, war TWTR bereits vom Handel ausgesetzt (NYSE-Meldung https://www.sec.gov/Archives/edgar/data/876661/000087666122000890/ruleprovisionnotice.htm). Eine Fondsposition zählt deshalb als Kandidat. Die Börsenhandelbarkeit am konkreten Handelstag wird gesondert belegt.

**Large-Cap-Pilotgruppe festgelegt und geprüft:** Die 24 US-Stammaktienpositionen mit höchstem gemeldetem USD-Bestandswert aus dem SPY-Bericht zum 30.09.2021, veröffentlicht am 26.11.2021. Die Gruppe bleibt für die drei Prüftage fest und enthält 24 Aktienklassen, davon zwei Alphabet-Klassen. Alle 24 CUSIPs sind in allen drei SEC-Kandidatenlisten enthalten. Die Tickerzuordnung wurde über OpenFIGI geprüft. Bei Meta wird die veröffentlichte Umstellung FB → META ab 09.06.2022 berücksichtigt. Für Exxon wird das historisch belegte XOM und für Johnson & Johnson JNJ benutzt. Berkshire Klasse B liefert bei Alpaca unter BRK.B Daten.

Alpaca-SIP-Probe `intraday/ergebnisse/aktienpilot_alpaca.csv`: 72 Pilotfälle und 6 Kontrollen. In allen 72 Pilotfällen war das Stückvolumen in den ersten fünf Minuten positiv und es gab einen gültigen Quote ab 09:35 und ab 15:59. 63 von 72 Fällen enthielten alle 390 Minutenbalken. Bei TWTR, SIVB und FRC gab es am Kontrolltag vor dem jeweiligen Ende des regulären Börsenhandels Balken und Quotes und am Kontrolltag danach weder Balken noch Quotes zum ursprünglichen Börsenkürzel. Die Drei-Tage-Probe prüft die Anschlussfähigkeit der Daten. Die vollständige Zeitreihe, tatsächlich ausgelöste Ausbruchsfenster und der Aktien-Holdout sind noch offen. Es wurden keine Strategierenditen berechnet.

## Argos Intraday · Eröffnungsausbruch mit relativem Volumen (25.11.2026)

- Hypothese, 24er-Universum, Kosten, Zufallsreferenz, Stichprobengrenzen und getrennte Zeiträume in HYPOTHESEN.md festgeschrieben. Vorlauf ab 29.11.2021, Entwicklung 2022–2024, Aktien-Holdout ab 01.01.2025.
- Signalkern und sitzungsweiser Replay auf künstlichen Daten. Maximal vier gleich große Slots, 20-Sitzungs-Volumenreferenz, 35 Sekunden modellierte Balkenverzögerung. Fehlende Daten und Ausstiegsquotes werden gesondert erfasst. 17 gezielte Tests bestanden.
- Lesender Mehrsymbolabruf archiviert rohe SIP-M1-Balken mit historischen Kürzeln und Prüfsumme. Probe 15.02.2022: 24 Aktien, 2.158 von 2.160 erwarteten Balken im Morgenfenster, 23 vollständige Fenster. Wiederholung nutzte den lokalen Cache. CLI und Archivleser wiesen eine Anfrage in den Holdout ab.
- Der Probearbeitsschritt berechnete keine echten Strategierenditen. Der historische Entwicklungslauf wurde anschließend mit den unveränderten Kriterien gestartet.

**Entwicklungslauf `S261125-023737-1dbd`:** 771 archivierte reguläre Balkentage einschließlich Vorlauf, fünf abgeglichene Split-Ereignisse auf Aktienklassenebene und 2.334 verfügbare, per SHA-256 dokumentierte Quote-Fenster. 683 von 747 regulären Entwicklungssitzungen (91,43 %) gingen in den gepaarten Vergleich ein. 50 Sitzungen verfehlten die Mindestzahl von 20 gültigen Aktien beim Öffnungsvolumen oder seinem Vorlauf. Bei 14 Sitzungen waren ausgewählte Signale oder Ausstiege nicht vollständig. Datendiagnose: 44 der 50 Sitzungen hätten die Mindestzahl auch ohne Split-Neustart verfehlt. Bei BRK.B und PG fehlte mindestens eine der fünf erforderlichen Öffnungsminuten oder ihr positives Volumen an 77 beziehungsweise 34 Entwicklungstagen.

Der Volumenfilter erzielte −1,50 bp je Sitzung und −7,12 bp je Trade über 574 Trades. Die Referenz erzielte −2,82 bp je Sitzung bei 629 Trades. Die gepaarte Differenz betrug +1,32 bp je Sitzung mit einem 95-%-Block-Bootstrap-Intervall von −2,27 bis +4,30 bp. Mittelkurs vor modellierten Ausführungskosten −1,72 bp je Strategietrade. Kostenstress −2,63 bp für die Strategie je Sitzung. Formales Urteil: offen wegen Abdeckung unter 95 %. Der beobachtete Nettoertrag auf vollständigen Paaren genügt auch wirtschaftlich nicht. Der Aktien-Holdout ab 2025 bleibt geschlossen.

Die Auswertung in `intraday/ergebnisse/aktien_orb_S261125-023737-1dbd.json`, das Tagesprotokoll und der Laufzettel wurden abgeglichen. 22 gezielte Intraday-Tests bestanden. Keine Orders.

## Argos Intraday · Datenprüfung für vorbörsliche Quartalszahlen (25.11.2026)

Das SEC-Register für das feste Universum aus 24 Aktienklassen und 23 Emittenten enthält für 2022–2024 insgesamt 310 Meldungskandidaten. Bei 134 war die EDGAR-Annahme vor 09:25 Uhr New Yorker Zeit. Die Annahmezeit stimmte in allen 134 Fällen mit dem jeweiligen SEC-Filing-Index überein. Nach Prüfung auf gleiches Berichtsdatum, Hinweise auf veröffentlichte Quartalszahlen im Originaltext und Deduplizierung blieben 116 Aktie-Tag-Fälle von 13 Emittenten an 85 unterschiedlichen Handelstagen. Die EDGAR-Annahmezeit ist ein Zeitindikator. Eine minutengenaue öffentliche Veröffentlichung belegt sie allein nicht.

Bei acht Fällen an acht Tagen belegen zeitgestempelte Pressemitteilungen von Bank of America und Home Depot eine Veröffentlichung vor Börsenbeginn. Die Pressebelege wurden stichprobenartig gesucht und sind in `intraday/earnings_pressebelege.csv` hinterlegt. Der Zeitstempel belegt die Veröffentlichung über den jeweiligen Nachrichtenverteiler. Andere Kanäle könnten die Zahlen früher veröffentlicht haben.

Alpaca SIP lieferte in allen 116 Fällen fünf Öffnungsminuten mit positivem Stückvolumen und gültige Geld- und Briefkurse im Fenster vor dem vorherigen regulären Börsenschluss sowie ab 09:35 und 15:59 Uhr New Yorker Zeit. Das gilt auch für alle acht Fälle mit direktem Pressebeleg. Ergebnisse in `intraday/ergebnisse/aktien_earnings_sec.csv` und `intraday/ergebnisse/aktien_earnings_abdeckung.csv`. `python -m unittest discover -s intraday -q` bestand alle 25 Tests.

Die Stichprobe mit direkten Pressebelegen ist für einen Renditetest zu klein und auf zwei Unternehmen konzentriert. Nächster Prüfschritt sind weitere belegte Veröffentlichungszeiten im Entwicklungsfenster. Es wurden keine Gap-Signale oder Renditen berechnet, keine Holdout-Daten ab 2025 abgefragt und keine Orders ausgelöst.

## Neuausrichtung: eine Hauptfrage (25.11.2026)

**Entschieden (Awa, 25.11.2026):** Argos bekommt eine Hauptfrage statt vieler einzelner Regeln. Daytrading wird
archiviert, neue Module und Datenquellen ruhen. Der Abendlauf auf dem Demokonto läuft als Übung weiter. Die
Hauptfrage: Bringt eine feste Kombination aus Momentum und Trendfilter über mehrere Märkte nach Kosten mehr Ertrag
pro Schwankung als einfaches Halten? Bis Ende Februar 2027 soll die Antwort feststehen. Beide Antworten zählen.

**Umgesetzt:**
- Eintrag „Studie: Branchen-Kombination aus Momentum und Trendfilter“ in `HYPOTHESEN.md`, vor dem ersten Abruf der
  Daten (eigener Commit).
- `referenz/branchen_studie.py`: Abruf der zwei Dateien von Kenneth French über `echtdaten/archiv.py`, Prüfung der
  Daten, die Regel in einer Fassung, Simulation je Monat mit Kosten, Hauptzahl mit Block-Bootstrap, die drei
  Bedingungen, Nebenzahlen, Bericht mit Chart, Laufzettel. Dazu die Holdout-Tür mit vier Riegeln.
- `referenz/ANLEITUNG_REFERENZ.md` um die zweite Studie ergänzt.

**Getestet:** 36 neue Tests in `referenz/test_branchen_studie.py`, alle mit künstlichen Daten in einem Ordner auf
Zeit. Sie prüfen unter anderem: Die Entscheidung für einen Monat ändert sich nicht, wenn spätere Renditen anders sind.
Momentum lässt den jüngsten Monat aus. Der Trendfilter legt gewählte Branchen im Abwärtstrend in den Zins. Kosten
fallen auf beiden Seiten eines Wechsels an. Der Lauf sieht keinen Monat ab 2006. Ein zweiter Lauf entscheidet nichts.
Die Holdout-Tür bleibt zu ohne Awas Ja, ohne bestandenen ersten Lauf, bei geändertem Code und nach dem ersten Öffnen.

**Nicht getestet:** Das Lesen der echten Dateien von Kenneth French. Die Cloud erreicht die Seite nicht. Der
Leser ist nach dem bekannten Aufbau der Dateien gebaut und bricht mit einer klaren Meldung ab, wenn etwas nicht
passt. Ein solcher Abbruch ist kein Versuch.

**Offen:**
- Awa startet auf dem Laptop: `--demo`, dann `--abrufen`, dann den Lauf, der zählt.
- Der Intraday-Zweig liegt nur auf dem Laptop und muss als Archiv ins Repo.

## SEC-Zeitstempel repariert (25.11.2026)

**Fehler:** `unternehmen/meldungen.py` las die Annahmezeit der SEC (`acceptanceDateTime`) als New Yorker
Ortszeit. Sie ist UTC. Meldungen aus den letzten vier bis fünf Stunden vor Börsenschluss galten deshalb erst am
nächsten Tag als bekannt. Der Fehler ging in die sichere Richtung: nie zu früh, höchstens einen Tag zu spät.

**Gebaut:** Die Zeit wird als UTC gelesen und mit Sommer- und Winterzeit nach New York umgerechnet. Die
künstlichen Daten schreiben die Zeit jetzt so wie die SEC.

**Getestet:** Neuer Test mit je einer Meldung in Sommer- und Winterzeit, vor und nach Börsenschluss, dazu
fehlende und unlesbare Uhrzeit. Alle 51 Tests in `unternehmen/` und die 25 in `echtdaten/` bestanden.

**Wirkung:** Keine Regel im Abendlauf nutzt diese Zeit. Betroffen sind nur Auswertungen in `unternehmen/`.
Frühere Ergebnisse dort waren eher zu vorsichtig.

## Intraday-Teil archiviert (25.11.2026)

**Entschieden (Awa, 25.11.2026):** Daytrading ist geparkt. Der Intraday-Teil wird nicht weitergebaut.

**Im Repo liegt jetzt** der Stand vom Laptop, unverändert: der Ordner `intraday/` mit Programmen, 25 Tests und
den Berichten in `intraday/ergebnisse/`, dazu `lauf_sperre.py`, `ARGOS_INTRADAY_PROJEKTSKRIPT.txt` und die
Einträge in `HYPOTHESEN.md` und oben in dieser Datei.

**Ergebnisse in einem Satz je Versuch:** US500 Momentum in der letzten halben Stunde in zwei Fassungen nach
Kosten negativ und nicht bestanden. Eröffnungsausbruch bei 24 Aktien nach Kosten negativ, formal offen wegen
zu wenig Abdeckung. Vorbörsliche Quartalszahlen: nur acht belegte Fälle, kein Urteil. Beide Holdouts ab 2025
sind nie geöffnet worden und bleiben zu.

**Nur auf dem Laptop bleiben** die Rohdaten in `echtdaten/rohdaten/`, die Tagesprotokolle der Läufe und
`intraday/ergebnisse/laufzettel.jsonl`. Laufzettel und Rohdaten sind im ganzen Projekt von Git ausgenommen.

## Branchen-Kombination: Ergebnis des Laufs, der zählt (25.11.2026)

Lauf `S261125-152446-6ac1` auf dem Laptop, echte Daten von Kenneth French, 942 Monate von Juli 1927 bis
Dezember 2005. Die Demo lief vorher zweimal, sie zählt nie.

**Urteil: widerlegt.** Der Sharpe-Unterschied nach Kosten beträgt +0,17 (Kombination 0,61, Halten 0,44) mit
p = 0,0214. Verlangt war p unter 0,01. Bedingung 2 (doppelte Kosten, +0,14) und Bedingung 3 (größter
Abschnitt 1950er mit 26 %) sind erfüllt, Bedingung 1 nicht.

**Folgen, wie vorab festgelegt:** Der Holdout ab 2006 bleibt zu und wird für diese Regel nicht geöffnet.
Stufe 2 mit Sektor-ETFs findet nicht statt. Es werden keine Varianten auf denselben Daten nachgeschoben.

**Nebenzahlen (entscheiden nichts):** größter Rückgang -65 % statt -84 %, Schwankung 15 % statt 19 %, Kosten
0,55 % pro Jahr. Bericht, Zahlen und Chart liegen in `referenz/ergebnisse/`.

## Laptop-Änderungen vom 24.11.2026 ins Repo übernommen (25.11.2026)

Am 24.11.2026 wurden auf dem Laptop rund 20 bestehende Dateien geändert, ohne dass sie im Repo standen. Sie
sind jetzt durchgesehen und unverändert übernommen. Alle 1057 Tests bestehen (einer übersprungen).

**Abendlauf, alles in die vorsichtige Richtung:**
- Ein zweiter gleichzeitiger Lauf wird abgewiesen (`lauf_sperre.py`).
- Kein Kauf, wenn der Positionsstand unklar ist, schon eine Position offen ist oder das Auftragsbuch
  unvollständig ist. Vor jedem Kauf fragt Argos den Broker mit `order_check`.
- Mehrere eigene Tickets im selben Symbol brechen den Lauf ab und stehen einzeln im Bericht.
- Freigaben verfallen jetzt auch, wenn das Prüfdatum der Regel selbst zu alt ist. Das kann Regeln sperren,
  nie freischalten.

**Rechenmaschine:**
- Körbe aus mehreren Märkten werden mit Stückzahlen und Cash gerechnet. Zwischen zwei Umschichtungen laufen
  die Gewichte mit den Kursen. Vorher wurden sie täglich auf das Zielgewicht zurückgesetzt.
- Neuer Kostensatz `swap_pa` für über Nacht gehaltene CFDs.
- Der Trend-Korb wurde danach zweimal neu gerechnet (Sharpe-Unterschied +0,13, p 0,229). Beide Läufe
  entscheiden nichts, das Urteil vom 23.11.2026 bleibt.
- Das Prognosemodell zählt eine Richtung erst als Gewinn, wenn sie die Kosten für Kauf und Verkauf deckt.

**Sonstiges:** Nachrichtenarchiv behält alle Fassungen einer Meldung und kann zu einem Stichtag gelesen
werden. Konsensschätzungen zählen nur, wenn sie vor der Bekanntgabe datiert sind. Zulieferer- und
Lieferplan-Pilot in `unternehmen/`. Die Oberfläche zeigt gespeicherte Analysen und die Studienberichte.
`requirements.txt` nennt feste Versionen.

**Zu beobachten:** `auftragsbuch.py` wertet jede Brokerantwort außer „Erfolg“ als unklaren Stand. Das ist
sicher, kann aber einen Kauf blockieren, wenn MT5 bei leerem Konto einen anderen Code meldet. Im
Abendbericht auf „Positionsstand unklar“ achten.

## Wiederholung auf Ländern: Schritt 0, Datencheck (25.11.2026)

**Entschieden (Awa, 25.11.2026):** Dieselbe Regel wird unverändert auf Länderindizes von Kenneth French
wiederholt. Grenze für „bestätigt“ ist p unter 0,05, weil es ein einzelner vorab festgelegter Test ist. Das
Urteil der Branchen-Studie bleibt „widerlegt“.

**Gebaut:** `referenz/laender_datencheck.py` liest das Verzeichnis der Datenbibliothek, lädt die Länderdatei
ins Archiv und beschreibt nur ihren Aufbau: Dateien, Zeilen, erster und letzter Monat, Lücken, Spaltenzahl,
Kopfzeilen. Keine Renditen, keine Regel.

**Getestet:** 8 Tests mit künstlichen Daten. Der Name der echten Datei ist eine Vermutung, deshalb liest das
Programm zuerst das Verzeichnis und meldet sauber, wenn die Datei fehlt.

**Offen:** Awa startet den Datencheck auf dem Laptop. Danach kommen Eintrag in `HYPOTHESEN.md` mit
Holdout-Datum (Awas Ja nötig) und der eine Lauf, der zählt.

## Wiederholung auf Ländern: Eintrag und Programm (25.11.2026)

**Datencheck gelaufen (Laptop, 25.11.2026):** `F-F_International_Countries.zip` gibt es, 21 Länderdateien,
Januar 1975 bis Dezember 2025. 14 Länder sind ab Januar 1975 vollständig.

**Entschieden (Awa, 25.11.2026):** Holdout ab Januar 2016. Gemessen wird Januar 1976 bis Dezember 2015
(480 Monate) mit 14 festen Ländern.

**Gebaut:** Eintrag „Studie: Wiederholung der Branchen-Regel auf Ländern“ in `HYPOTHESEN.md` (eigener Commit
vor dem Code). `referenz/laender_studie.py` rechnet die Regel mit der Simulation, den Kosten und dem Bootstrap
der Branchen-Studie. Drei Urteile: bestätigt, offen, nicht bestätigt. Keine Tür zum Holdout.

**Getestet:** 17 Tests mit künstlichen Daten. Für zwölf Märkte liefert die Auswahl genau die Anteile der
Branchen-Studie. In der Cloud wurde an der echten Datei nur geprüft, dass sie sich lesen lässt (14 Länder,
492 Monate, keine Lücken). Es wurde keine Rendite einer Regel gerechnet.

**Offen:** Awa startet den Lauf auf dem Laptop. Erwartung: Die Studie erkennt einen Vorsprung in der Größe
der Branchen-Studie nur in etwa 4 von 10 Fällen, „offen“ ist das wahrscheinlichste Urteil.

## Wiederholung auf Ländern: Ergebnis (25.11.2026)

**Lauf S261125-161757-ccc7 (Laptop): offen.** Sharpe-Unterschied nach Kosten +0,09 (0,57 gegen 0,49),
p = 0,287. Doppelte Kosten: +0,05, erfüllt. Größter Zeitabschnitt: 2000er mit 59 %, nicht erfüllt. Größter
Rückgang -38,7 % gegen -58,0 %.

**Was das heißt:** Der Vorsprung ist da, aber nicht vom Zufall zu unterscheiden. Er kommt fast ganz vom
Trendfilter (+0,14 allein), Momentum allein bringt +0,02. Der Holdout ab 2016 bleibt zu, die Regel wird nicht
angepasst.

**Offen:** Awa entscheidet, wie es weitergeht. Keine neue Rechnung auf denselben Daten.


## Trendfilter allein: Eintrag und Programm (25.11.2026)

**Entschieden (Awa, 25.11.2026, per Karte):** „A: Branchen ab 2006 öffnen“. Der Holdout der Branchen-Studie
wird für die neue Frage „Trendfilter allein“ geöffnet und ist danach verbraucht. Die Holdout-Prüfung der
Kombination entfällt endgültig. Der Holdout der Länder ab 2016 bleibt zu.

**Gebaut:** Eintrag „Studie: Trendfilter allein auf den Branchen ab 2006“ in `HYPOTHESEN.md` (eigener Commit
vor dem Code). `referenz/trend_studie.py` rechnet die Zeile „nur Trendfilter“ unverändert von Januar 2006 bis
September 2026 (249 Monate), gegen Halten und gegen verdünntes Halten.

**Getestet:** 12 Tests mit künstlichen Daten. An den echten Dateien wurde nur geprüft, dass sie bis September
2026 reichen und keine Lücken haben. Es wurde keine Rendite daraus gerechnet.

**Offen:** Awa startet den Lauf auf dem Laptop. Die Studie erkennt einen Vorsprung von +0,14 nur in etwa
einem Drittel der Fälle, „offen“ ist das wahrscheinlichste Urteil.

## Trendfilter allein: Ergebnis (25.11.2026)

**Lauf S261125-163954-0eeb (Laptop): offen.** Sharpe-Unterschied nach Kosten +0,12 (0,74 gegen 0,62),
p = 0,249. Doppelte Kosten: +0,10, erfüllt. Größter Rückgang -13,9 % gegen -38,5 % beim verdünnten Halten,
erfüllt.

**Was das heißt:** Der Trendfilter hat in drei Messungen (Branchen bis 2005, Länder bis 2015, Branchen ab
2006) je +0,12 bis +0,14 beim Sharpe gezeigt, nie belegt. Der Schutz vor großen Rückgängen ist deutlich und
kommt nicht nur vom geringeren Anteil. Der Preis: Seit 2010 lag der Filter leicht hinten, und über das ganze
Fenster brachte er weniger Ertrag pro Jahr als Halten (+8,3 % gegen +10,5 %).

**Stand:** Der Holdout der Branchen ist verbraucht. Der Holdout der Länder ab 2016 bleibt zu. Keine neue
Rechnung auf diesen Daten.


## Aufräumen nach den drei Studien (25.11.2026)

**Erledigt:**
- `laufzettel.py` liest eingefrorene Tabellen jetzt über `_lese_genau`. Die Warnung von pandas 3.1 zu
  `float_precision` bleibt stumm, und fällt die Angabe in einem späteren pandas weg, wird ohne sie gelesen.
  Geprüft mit pandas 3.0.5 und 3.1.1, ein neuer Test.
- `auftragsbuch.position_lesen` geprüft: Nur eine leere Liste oder die Antwort „nichts“ mit dem Code 1 (Erfolg)
  gilt als „keine Position“. Jeder andere Code heißt „Stand unbekannt“, dann wird nicht gekauft. Das ist so
  gewollt und kein Fehler. Ein neuer Test hält die Fälle fest. Am echten MT5 ist es noch nicht belegt.

**Bewusst nicht geändert:**
- Cash bringt in `validierung.simuliere` weiter 0 % Zins. Das zu ändern würde jede Messung aller Regeln
  verschieben und ist eine Methodenänderung, kein Aufräumen. Die drei neuen Studien in `referenz/` rechnen
  bereits mit dem risikofreien Zins.
- Die Beschriftungen im Chart der Trend-Korb-Studie. Die Studie ist abgeschlossen, und eine Änderung an ihrem
  Code würde ihren Fingerabdruck ändern.

**Offen bei Awa:** MT5 lehnte die Probeorder am 24.11. mit „Trade disabled“ ab. Es fehlt der Blick in die
Spezifikation von US500 und XAUUSD (Zeile „Handel“). Danach der erste echte Lauf und die Entscheidung zum
Fehlerzähler.

## Neue Richtung: eine Nische prüfen (25.11.2026)

Nach drei Studien ohne Beleg hat Awa am 25.11.2026 entschieden: Argos prüft eine Nische, in der große Fonds
kaum handeln können. Gewählt ist die Frage, ob gehäufte Käufe von Vorständen und Direktoren kleiner Firmen
(SEC Form 4, Code P) einen Vorteil nach Kosten bringen.

**Schritt 0, Datencheck:** `python -m unternehmen.insider_datencheck` zählt Kaufgruppen pro Jahr aus den
Vierteljahres-Datensätzen der SEC und prüft an einer festen Stichprobe, ob Alpaca Tageskurse liefert, auch für
Firmen, die es heute nicht mehr gibt. Das Programm rechnet keine Renditen und liest keine Kurse nach dem
Meldetag (15 Tests). Bericht: `unternehmen/ergebnisse/insider_datencheck.md`.

**Ergebnis des Checks (25.11.2026):** Die SEC-Dateien wurden sauber gelesen (2016q1 bis 2026q1). Rund 9.100
Kaufgruppen ab 3 Käufern, etwa 900 pro Jahr. Alpaca lieferte für 85 von 88 Stichproben Kurse. Etwa ein Drittel
der Firmen hat mehr als 10 Mio. USD Tagesumsatz, die Regel braucht also einen Filter für „klein“.

**Schritt 1, festgeschrieben (25.11.2026):** Awa hat den Entwurf per Karte freigegeben. Der Eintrag steht in
`HYPOTHESEN.md` unter „Studie: Gehäufte Insiderkäufe bei kleinen Firmen“: mindestens 3 Käufer und 100.000 USD
in 30 Tagen, Umsatz 0,1 bis 10 Mio. USD, Kurs ab 2 USD, Kauf zum Schlusskurs des Folgetags, 63 Handelstage
halten, 0,5 % Kosten je Seite, 30 % Abschlag bei verschwundenen Firmen im Minus, Vergleich IWM, Messfenster
April 2016 bis Dezember 2022, p unter 0,05. Alles ab 2023 ist Holdout und wird vom Programm nicht abgefragt.

**Schritt 2, Programm:** `python -m unternehmen.insider_studie` (22 Tests). Der erste vollständige Lauf zählt.
Der Lauf lädt einige tausend Kursreihen und dauert etwa eine Stunde. Geladenes bleibt in
`unternehmen/sec_cache/alpaca_tage/` liegen, ein abgebrochener Lauf kann einfach neu gestartet werden.
Bericht: `unternehmen/ergebnisse/insider_<Laufkennung>.md`.

**Schritt 3, Ergebnis (25.11.2026): offen.** Lauf S261125-214157-babb, erster vollständiger Lauf. Sharpe-Unterschied
nach Kosten +0,10 (Regel 0,60, IWM 0,49), p = 0,711. Keine der drei Bedingungen erfüllt: p weit über 0,05, mit
doppelten Kosten -0,05, und der ganze Vorsprung stammt aus 2016 (ohne 2016 lag die Regel hinten). 1958 Positionen
aus 4419 Signalen. Nur 4 Positionen gelten als verschwunden, das ist für kleine Firmen auffällig wenig:
Vermutlich fehlen bei Alpaca verschwundene Firmen, das Ergebnis wäre dann noch zu freundlich. Der Holdout ab 2023
bleibt zu. Die Regel wird nicht angepasst. Bericht: `unternehmen/ergebnisse/insider_S261125-214157-babb.md`.

## Richtung ab 26.11.2026: Kern und Versuche

Awa hat am 26.11.2026 entschieden: Der Kern von Argos ist Marktrendite mit kleineren Einbrüchen (Trendfilter,
Trend-Korb). Er läuft bereits jeden Abend im Schattenbetrieb mit, Auswertung mit `python schatten_auswerten.py`.
Daneben werden weiter Nischen geprüft, jede mit Datencheck, Eintrag in `HYPOTHESEN.md` und einem Lauf.
Echte Demo-Orders für den Kern gibt es vorerst nicht: US500 ist auf dem MetaQuotes-Demokonto gesperrt, und
handeln dürfen nur Regeln, die ihren Test bestanden haben.

**Nächster Versuch, Gewinnüberraschungen, Schritt 0:** `python -m unternehmen.ueberraschung_datencheck` zählt
die Firmen pro Jahr (aus den Insider-Datensätzen der SEC, also auch verschwundene Firmen), prüft an einer festen
Stichprobe von 120 Firmen, ob die SEC Quartalsgewinne und Pressetage hat, und fragt Alpaca nach Kursen. Keine
Renditen, nichts nach dem 31.12.2022 (9 Tests). Bericht: `unternehmen/ergebnisse/ueberraschung_datencheck.md`.

**Schritt 1, Eintrag (26.11.2026):** Die Regel steht in `HYPOTHESEN.md` unter „Studie: Gewinnüberraschungen bei
kleinen Firmen“, vor dem Code festgehalten: 2.000 fest gezogene Firmen, Überraschung (SUE) ab 2,0, Signaltag ist
der Tag der Pressemitteilung (sonst des Quartalsberichts), Filter wie in der Insider-Studie (Umsatz 0,1 bis
10 Mio. USD, Kurs ab 2 USD), Kauf zum Schlusskurs der ersten Kerze am oder nach dem Signaltag, 63 Handelstage
halten, 0,5 % Kosten je Seite, 30 % Abschlag bei verschwundenen Firmen im Minus, Vergleich IWM, Messfenster
April 2016 bis Dezember 2022, p unter 0,05. Alles ab 2023 ist Holdout und wird vom Programm nicht abgefragt.

**Schritt 2, Programm:** `python -m unternehmen.ueberraschung_studie` (15 Tests). Der erste vollständige Lauf
zählt. Der Lauf lädt die Gewinnzahlen von 2.000 Firmen bei der SEC und danach die Kurse bei Alpaca und dauert
mehrere Stunden. Fertige Firmen liegen in `unternehmen/sec_cache/ueberraschung_firmen/`, Kurse in
`unternehmen/sec_cache/alpaca_tage/`: Ein abgebrochener Lauf kann einfach neu gestartet werden.
Bericht: `unternehmen/ergebnisse/ueberraschung_<Laufkennung>.md`.

**Schritt 3, Ergebnis (26.11.2026): nicht bestätigt.** Lauf S261126-034317-4c64, erster vollständiger Lauf.
Sharpe-Unterschied nach Kosten -0,38 (Regel 0,11, IWM 0,49), p = 0,954. Keine der drei Bedingungen erfüllt. Die
Regel brachte +0,33 % pro Jahr, IWM +8,39 %; in fünf von sieben Jahren lag sie nicht vorn oder klar hinten. 867
Positionen aus 2.502 Signalen bei 2.000 Firmen, keine Abfragefehler. Der Holdout ab 2023 bleibt zu. Die Regel wird
nicht angepasst. Bericht: `unternehmen/ergebnisse/ueberraschung_S261126-034317-4c64.md`.

## Neue Nischen ab 26.11.2026 abends: nur noch Ideen mit einem Grund

Nach fünf Studien ohne Beleg gilt für neue Versuche: nur Ideen, bei denen sich vorher sagen lässt, warum große
Anleger den Vorteil liegen lassen. Awa hat am 26.11.2026 zwei gewählt: (A) Abschläge bei geschlossenen Fonds,
(B) Rückkaufangebote, die Kleinstmengen bevorzugen. Bezahlte Kursdaten mit verschwundenen Firmen sind für später
vorgemerkt und brauchen Awas ausdrückliches Ja.

**A, Schritt 0:** `python -m nischen.fonds_datencheck` prüft an einer festen Liste von 146 Fonds, ob Yahoo
Börsenkurse und Fondswerte (X + Kürzel + X) liefert und wie weit beide zurückreichen. Keine Renditen, keine
Abschläge, nichts nach dem 31.12.2022 (6 Tests). Bericht: `nischen/ergebnisse/fonds_datencheck.md`.

**A, Schritt 1, festgeschrieben (27.11.2026):** Awa hat den Entwurf gelesen, sich erklären lassen und die
Umsetzung freigegeben. Der Eintrag steht in `HYPOTHESEN.md` unter „Studie: Abschläge bei geschlossenen Fonds“:
Kauf, wenn der Abschlag mindestens 2 Streuungen unter seinem Mittel der letzten 252 Tage liegt, Kauf zum
Schlusskurs des Folgetags, 63 Kurstage halten, 0,3 % Kosten je Seite, Vergleich alle Fonds der Liste halten,
Messfenster Januar 2007 bis Dezember 2022, p unter 0,05. Alles ab 2023 ist Holdout.

**A, Schritt 2, Programm:** `python -m nischen.fonds_studie` (15 Tests). Der erste vollständige Lauf zählt.
Geladene Reihen liegen in `nischen/cache/`, ein abgebrochener Lauf kann neu gestartet werden.
Bericht: `nischen/ergebnisse/fonds_<Laufkennung>.md`.

**B, Schritt 0 (Rückkaufangebote für Kleinstmengen):** `python -m nischen.rueckkauf_datencheck` zählt in den
Quartalslisten der SEC die Rückkaufangebote (Form SC TO-I, ohne Nachträge) von 2016 bis 2022 und liest eine
feste Zufallsstichprobe von 150 Meldungen: Wie oft steht dort ein Vorrang für Kleinstmengen (unter 100 Stück),
und wie viele davon sind gewöhnliche Firmen statt Fonds? Keine Renditen, keine Kurse, nichts nach dem
31.12.2022 (8 Tests). Bericht: `nischen/ergebnisse/rueckkauf_datencheck.md`. Erst mit diesem Bericht wird
entschieden, ob daraus ein Entwurf für eine Studie wird.

**A, Ergebnis (27.11.2026):** bestätigt nach den vorab festgelegten Bedingungen. Lauf S261127-130958-505f:
Sharpe-Unterschied nach Kosten +0,60 (Regel 1,06, Vergleich 0,46), p unter 0,0002, mit doppelten Kosten +0,46,
größtes Jahr 2008 mit 22 %. 1.629 Positionen. Einschränkung, nach dem Lauf erkannt: Der Vorsprung entsteht fast
nur in Absturzmonaten, und die festgelegte Depotrechnung zählt dort mitten im Monat gekaufte Positionen mit
vollem Gewicht. Je Position sind es nur +2,38 % vor Kosten in drei Monaten. Das Urteil bleibt stehen, als Beleg
für „Markt schlagen“ reicht es so noch nicht. Der Holdout ab 2023 bleibt zu, bis Awa Ja sagt und vorher eine
Depotrechnung mit festem Kapital festgeschrieben ist. Einzelheiten in `HYPOTHESEN.md`.

**B, Ergebnis des Datenchecks (29.11.2026):** 3.142 Rückkaufangebote 2016 bis 2022 (374 bis 526 pro Jahr), die
meisten von nicht börsengehandelten Fonds. In der Stichprobe von 150 Meldungen (alle lesbar) haben nur 6 eine
Vorrang-Formulierung für Kleinstmengen. Die Fonds-Erkennung des Programms ist zu grob (sie hält auch White
Mountains und Herbalife für Fonds, weil das Gesetz von 1940 im Standardtext vorkommt). Von Hand gelesen sind
3 der 6 gewöhnliche Firmen. Hochgerechnet sind das etwa 3 bis 9 Fälle pro Jahr, also 20 bis 60 in sieben
Jahren. Das ist zu wenig für eine Studie mit Statistik, und der Gewinn je Fall ist auf 99 Aktien begrenzt.
B wird deshalb nicht zur Studie und ruht. Bericht: `nischen/ergebnisse/rueckkauf_datencheck.md`.

**A, Diagnose mit festem Kapital (29.11.2026):** Auf Awas Wunsch werden die alten Zahlen realistisch
nachgerechnet. `python -m nischen.fonds_depot` (12 Tests) führt dieselben Positionen der Studie in einem echten
Depot: 20 Plätze, je Kauf ein Zwanzigstel des Depotwerts, kein Platz frei heißt verfallen, Bargeld ohne Zins.
Vorab festgelegt in `HYPOTHESEN.md` unter „Diagnose: Fonds-Regel mit festem Kapital“. Die Diagnose entscheidet
nichts und gibt kein Urteil, die Studie bleibt unverändert, der Holdout ab 2023 bleibt zu.
Bericht: `nischen/ergebnisse/fonds_depot_<Laufkennung>.md`.

**A, Ergebnis der Diagnose (30.11.2026):** Lauf S261129-232151-20b6. Die Rechnung der Studie ergibt wieder +0,60,
mit festem Kapital sind es -0,21 (Depot 0,25, Vergleich 0,46), mit doppelten Kosten -0,31. Depot +2,38 % pro
Jahr gegen +5,92 %. Nur 690 der 1.629 Positionen konnten gekauft werden, im Mittel waren 56 % investiert. Der
Vorsprung der Studie kam aus der Depotrechnung, nicht aus der Regel. Das Urteil „bestätigt“ bleibt formal
eingetragen, gilt aber nicht als Beleg. Der Holdout ab 2023 bleibt zu. Lehre: Bei Regeln, deren Signale sich in
Abstürzen häufen, gilt künftig von Anfang an ein Depot mit festem Kapital.
