# Paper Trading mit MetaTrader 5: Anleitung (Punkt 17)

Die SMA-Regel handelt mit echten Kursen und Spreads auf deinem **Demokonto**. Jede Order läuft durch `risiko.py`.
Das Programm bricht ab, sobald das eingeloggte Konto kein Demokonto ist.

## Schritt 1: MetaTrader 5 installieren und anmelden (einmalig)

1. MetaTrader 5 **von der Webseite deines Brokers** herunterladen, also von dem Broker, bei dem dein Demokonto liegt. Dann ist der richtige Server schon eingetragen. Alternativ geht der Download von metatrader5.com.
2. Installieren und starten.
3. Gehe auf **Datei → Bei Handelskonto anmelden**. Trage Login, Passwort und Server deines Demokontos ein und setze den Haken bei „Passwort speichern“. Die Zugangsdaten stehen in der E-Mail oder im Kundenbereich deines Brokers.
4. Unten rechts muss eine Verbindung angezeigt werden (kein „Keine Verbindung“). Oben links im Navigator sollte bei deinem Konto „Demo“ stehen.
5. Gehe auf **Extras → Optionen → Expert Advisors** und setze den Haken bei **„Algorithmischen Handel erlauben“**. Klicke danach oben in der Leiste auf **„Algo Trading“**, sodass der Knopf grün ist.

Deine Zugangsdaten gehören **nicht** in den Code. Das Python-Programm nutzt einfach das MT5, das gerade geöffnet und eingeloggt ist.

## Schritt 2: Python-Paket installieren (einmalig)

```powershell
.\.venv\Scripts\Activate.ps1
pip install MetaTrader5
```

Das Paket gibt es nur für Windows. Falls `pip` meldet, dass keine passende Version gefunden wurde, liegt es meist an der Python-Version. Schick mir dann die Fehlermeldung.

## Schritt 3: Symbolnamen herausfinden und eintragen

Jeder Broker benennt die Märkte anders. Der S&P 500 heißt zum Beispiel `US500`, `SPX500`, `US500.cash` oder `USA500`.

```powershell
python paper_trading_mt5.py --symbole 500     # sucht alles mit "500" im Namen
python paper_trading_mt5.py --symbole XAU     # Gold
```

Trag die richtigen Namen oben in `paper_trading_mt5.py` bei `SYMBOLE` ein:

```python
SYMBOLE = {
    "US500": "Aktien USA",
    "XAUUSD": "Rohstoffe",
}
```

## Schritt 4: Trockenlauf (es wird nichts gesendet)

```powershell
python paper_trading_mt5.py
```

Das Programm zeigt dir für jedes Symbol, was es tun würde, zum Beispiel KAUF, KEIN KAUF (mit Grund), SCHLIESSEN oder STOP NACHZIEHEN. Dazu kommen die Lots, der Kurs und der Stop.
Prüfe, ob das plausibel ist: Ist der Stop unter dem Kurs? Sind die Lots klein?

## Schritt 5: Wirklich handeln (Demokonto)

```powershell
python paper_trading_mt5.py --handeln
```

Lass das **einmal pro Tag** laufen, am besten abends nach US-Handelsschluss (ab etwa 22:30 Uhr deutscher Zeit). MT5 muss dabei geöffnet sein.
Was dabei passiert:

| Datei | Inhalt |
|---|---|
| `paper_protokoll.csv` | jede Aktion mit Zeit, Lots, Kurs und Stop. Seit dem 21.11.2026 steht dort die vom Broker bestätigte Menge und der ausgeführte Kurs, nicht mehr der angefragte |
| `paper_auftraege.jsonl` | das Auftragsbuch: zu jeder Order die Absicht, die Antwort des Brokers und der Abgleich danach. Entsteht auch im Trockenlauf. Siehe den Abschnitt „Auftragsbuch, Brokerabgleich und Abendbericht“ |
| `abendbericht.txt` | der Bericht zum letzten Lauf zum Lesen. Ansehen mit `python abendbericht.py` |
| `abendberichte.jsonl` | alle Berichte als Daten, eine Zeile je Lauf |
| `paper_konto.csv` | Kontostand pro Tag. Daraus wird ab 60 Tagen der Verfalls-Check (20). Sein Ergebnis steht dann im Auftragsbuch und im Abendbericht. Ein Rechenfehler im Check bricht den Lauf nicht mehr ab |
| `paper_zustand.json` | Gedächtnis der Risiko-Schicht zwischen den Tagen (Höchststand, Sperren, welche Symbole ausgestoppt wurden und an welchem Abend der Lauf das bemerkt hat) |
| `vorhersagen.csv` | jeder Einstieg als Vorhersage „in 20 Handelstagen höher“ (18). Wird automatisch ausgewertet |

Der Stop liegt als echte Stop-Loss-Order beim Broker. Er greift also auch, wenn dein Laptop aus ist.

**Sperre nach einem Stop:** Verschwindet eine Position, ohne dass das Programm sie selbst verkauft hat, war das ein
Stop. Was dann gilt, hängt von der Fassung der Risiko-Schicht ab. Mit der Fassung „notbremse“ (seit dem 20.11.2026
eingestellt) pausiert das Symbol 14 Handelstage. Danach darf es wieder gekauft werden, auch wenn die Regeln in der
Zwischenzeit nie „raus“ gesagt haben. Mit der Fassung „standard“ kauft das Programm das Symbol erst wieder, nachdem die
Regeln einmal „raus“ gesagt haben. Verkauft das Programm selbst (weil die Regeln „raus“ sagen), ist das kein Stop:
Sagen die Regeln am nächsten Abend wieder „investiert“, wird gekauft. Bis zum 20.11.2026 wurde ein eigener Verkauf
fälschlich wie ein Stop behandelt.

**Wenn eine Order nicht ausgeführt wird:** Lehnt der Broker eine Order ab oder bleibt sie ohne Wirkung, steht in der
Statuszeile und in `paper_protokoll.csv` „NICHT AUSGEFUEHRT“ mit dem Grund, zum Beispiel `KAUF NICHT AUSGEFUEHRT`
und dahinter „vom Broker abgelehnt, Code …“. Bis zum 20.11.2026 stand dort trotzdem „KAUF“ oder „fehlenden Stop
gesetzt“, und nur eine Risiko-Zeile weiter unten zeigte die Ablehnung. Steht bei einer Position „hat KEINEN Stop“,
setze bitte in MT5 selbst einen Stop oder schließe die Position. Seit dem 21.11.2026 sieht das Programm nach jeder Order
beim Broker nach, was wirklich passiert ist. Die Einzelheiten stehen im nächsten Abschnitt.

**Alte Kurse von MT5:** Ist die letzte Tageskerze von MT5 älter als 5 Tage, überspringt der Lauf das Symbol und sagt
das in der Statuszeile. Meist ist MT5 dann nicht mit dem Server verbunden. Eine offene Position in diesem Symbol wird
an so einem Abend nicht angefasst. Ihr Stop liegt beim Broker.

**Wenn MT5 die Positionen nicht nennt:** Meldet MT5 beim Abfragen der offenen Positionen einen Fehler, bricht der Lauf
mit „ABBRUCH“ ab, bevor er etwas sendet oder speichert. Vorher hielt er in diesem Fall jede offene Position für
ausgestoppt und merkte sich eine falsche Pause. Einfach MT5 prüfen und den Lauf noch einmal starten.

**Wenn sich `paper_zustand.json` nicht lesen oder schreiben lässt:** Ist die Datei leer oder beschädigt, startet der
Lauf nicht und sagt, was zu tun ist. Lässt sie sich nur gerade nicht schreiben (zum Beispiel, weil ein anderes
Programm sie festhält), läuft er zu Ende und nennt mit „ACHTUNG“, was beim Broker ausgeführt, aber nicht gemerkt ist.
Dann die Datei in anderen Programmen schließen und den Lauf gleich noch einmal starten. Ein Kauf wird dabei nicht
doppelt ausgeführt.

**CSV-Dateien nur ansehen, nie speichern:** Ein Doppelklick öffnet eine CSV-Datei in Excel. Ansehen ist in Ordnung.
Bitte nie speichern: Excel schreibt beim Speichern das Datum um (aus `2026-09-01` wird `01.09.2026`) und kann auch
Zahlen verändern. Seit dem 20.11.2026 liest Argos die deutsche Schreibweise richtig. Zeilen, die es nicht sicher lesen
kann, lässt es weg und nennt ihre Zahl, statt zu raten. Vorher wurde aus dem 1. September still der 9. Januar.
Veränderte Zahlen kann aber kein Programm sicher erkennen. Am besten zum Ansehen eine Kopie öffnen.

**Dateien nicht offen lassen:** Ist eine der CSV-Dateien abends in einem anderen Programm offen (zum Beispiel in
Excel), kann das Programm sie nicht schreiben. Es handelt trotzdem, speichert seinen Zustand und meldet eine WARNUNG.
Die Stimmen der Regeln gehen dabei nicht verloren: Sie landen in `regeln_stimmen_nachtrag.csv` und werden beim
nächsten Lauf an ihren Platz einsortiert. Bei `paper_protokoll.csv` und `paper_konto.csv` fehlt die Zeile dieses Abends.

**Nach einem Abbruch:** Bricht ein Lauf mitten im Schreiben ab, bleibt eine halbe Zeile in der Datei. Der nächste Lauf
beginnt eine neue Zeile, und alle Programme überspringen die halbe. Du musst nichts von Hand reparieren.

**Zusatzdaten zu alt:** Manche Regeln brauchen neben den Kursen eigene Daten (Wirtschaftszahlen, Konflikt-Index,
Suchdaten). Die Wirtschaftszahlen von FRED holt der Abendlauf seit dem 20.11.2026 selbst neu, sobald sie älter als
20 Stunden sind. Das dauert etwa eine Minute. Sind Zusatzdaten trotzdem zu alt, meldet der Lauf zum Beispiel
`HINWEIS: 1 Zusatzquelle(n) sind zu alt` mit dem Namen der Regel, dem Stand und dem Befehl zum Erneuern. Die Regel
stimmt an dem Abend nicht mit und schreibt nichts mit. Vorher hätte sie still mit den alten Daten abgestimmt.
Die Tabelle dazu steht in `ANLEITUNG_REGELN.md` im Abschnitt „Zusatzdaten müssen frisch sein“.

## Auftragsbuch, Brokerabgleich und Abendbericht (seit dem 21.11.2026)

**Warum:** Vorher stand im Protokoll, was das Programm senden wollte, und nicht, was der Broker getan hat. Eine
abgelehnte Order, eine fehlende Antwort und eine nur teilweise ausgeführte Order ließen sich hinterher nicht sicher
unterscheiden. Nach einer fehlenden Antwort sah das Programm nicht nach, ob die Order trotzdem gewirkt hatte.

**Das Auftragsbuch** ist die Datei `paper_auftraege.jsonl`. Sie wird nur verlängert, nie umgeschrieben, und sie
entsteht auch im Trockenlauf. Jeder Lauf bekommt eine Lauf-ID, zum Beispiel `L261121-213005-a1b2` (Tag, Uhrzeit,
vier Zufallszeichen). Zu jeder Order stehen drei Einträge im Buch:

| Eintrag | Bedeutung |
|---|---|
| `ABSICHT` | Was gesendet werden soll und warum. Der Eintrag wird geschrieben, **bevor** die Order hinausgeht. Stürzt der Rechner danach ab, sieht der nächste Lauf, dass etwas offen ist |
| `ANTWORT` | Was der Broker geantwortet hat: `ausgefuehrt`, `teilweise`, `abgelehnt` (mit Code), `keine_antwort`, `nicht_gesendet` (Notaus) oder `trockenlauf` |
| `ABGLEICH` | Was die Position beim Broker **danach** wirklich zeigt: `bestaetigt`, `abweichung`, `nachtraeglich_ausgefuehrt`, `nicht_ausgefuehrt` oder `nicht_pruefbar`. Dazu Geldkurs, Briefkurs, angefragter und ausgeführter Kurs |

Dazu kommen Einträge für den Kopf des Laufs (Zeit, Modus, Fassung und Werte der Risiko-Schicht, Fingerabdruck des
Codes, Stand der Freigabe-Liste), für die Regeln des Abends, für jedes Symbol (letzte Kerze, Status), für den
Wiederanlauf und für den Endzustand beim Broker. Kontonummer, Servername und Schlüssel stehen in keiner dieser
Dateien. Der Kontostand in der Demo-Währung steht im Kopf und am Ende des Laufs.

**Was das Programm jetzt anders macht:**

- **Fehlende Antwort:** Kommt vom Broker keine Antwort, liest das Programm die Position und sieht nach, ob die Order
  trotzdem gewirkt hat. Hat sie gewirkt, zählt sie als ausgeführt (`nachtraeglich_ausgefuehrt`). Hat sie nicht
  gewirkt, steht dort „NICHT AUSGEFUEHRT“.
- **Teilausführung:** Führt der Broker nur einen Teil aus, zählt die Menge, die beim Broker wirklich liegt.
- **Stop:** Nach jeder Stop-Änderung liest das Programm den Stop zurück. Meldet der Broker „erledigt“, der Stop liegt
  aber woanders, ist das eine `abweichung`. Legt der Broker eine Position ohne Stop an, setzt das Programm den Stop
  sofort nach.
- **Wiederanlauf:** Findet ein Lauf mit `--handeln` im Auftragsbuch eine Absicht ohne geklärten Ausgang (Absturz
  mitten im Lauf oder verlorene Antwort), klärt er sie zuerst und sendet erst dann Neues. Lässt sich etwas nicht
  klären, wird das Symbol an diesem Abend vorsichtig wie ausgestoppt behandelt.
- **Eigener Verkauf mit verlorener Antwort:** Er zählt nicht mehr als Stop und löst keine falsche Pause aus.

**Serie von Orderfehlern und Kaufsperre:** Als Orderfehler zählen eine abgelehnte Order, eine Order ohne Antwort
des Brokers (auch wenn sie sich beim Nachsehen als ausgeführt zeigt) und eine Abweichung beim Abgleich. Die Serie wird in `paper_zustand.json` gemerkt und gilt über mehrere
Abende. Ein gültiger Kurs setzt sie nicht zurück. Sie endet nur mit einer Order, die ausgeführt **und** beim Broker
bestätigt ist. Nach 3 Orderfehlern in Folge gilt eine **Kaufsperre**: Das Programm kauft nichts Neues, schließt aber
weiter Positionen und setzt weiter Stops. Der Lauf sagt das jeden Abend („KAUFSPERRE“). Kennst du den Grund, hebst du
die Sperre so auf:

```powershell
python paper_trading_mt5.py --orderfehler-zuruecksetzen
```

Die Kaufsperre ist nicht der Notaus. Der Notaus (`NOTAUS.txt`) würde auch das Setzen eines fehlenden Stops verbieten.
Genau das soll nach Orderfehlern möglich bleiben.

Seit dem 22.11.2026 gibt es dieselbe Kaufsperre auch nach einem **Alarm**: nach drei technischen Fehlern in Folge und
wenn der Verfalls-Check „abschalten“ meldet. Dann legt das Programm die Datei `KAUFSPERRE.txt` an und schreibt den
Grund hinein. Ein weiterer Alarm hängt seinen Grund als neue Zeile an. Sie bleibt, bis du sie löschst. Lösche sie
erst, wenn du den Grund kennst (er steht in der Datei und im Abendbericht). `--orderfehler-zuruecksetzen` hebt nur
die Sperre nach Orderfehlern auf, nicht die aus einem Alarm. Liegt `KAUFSPERRE.txt` oder `NOTAUS.txt` noch im Ordner,
sagt es das mit ACHTUNG. Liegen `NOTAUS.txt` und `KAUFSPERRE.txt` zugleich, nennen Ausgabe, Abendbericht und
Oberfläche beide. Wer nur `NOTAUS.txt` löscht, hat danach noch die Kaufsperre.

**Der Abendbericht** entsteht nach jedem Lauf nur aus dem Auftragsbuch. Er nennt Lauf-ID, Zeit, Datenstand je Symbol,
die Regeln des Abends, die Fassung der Risiko-Schicht, jede beabsichtigte Aktion, die Antwort des Brokers, den
Abgleich und den Endzustand. Auffälligkeiten stehen oben mit „ACHTUNG“ oder „HINWEIS“. Hinter jeder Angabe steht ein
Beleg der Form `Lauf-ID#Nummer`. Das ist die Nummer des Eintrags im Auftragsbuch.

```powershell
python abendbericht.py              # den Bericht zum letzten Lauf zeigen
python abendbericht.py --alle       # eine Zeile je Lauf
python abendbericht.py --lauf L261121-213005-a1b2
python abendbericht.py --demo       # Vorführung ohne MetaTrader, alles darin ist künstlich
```

Die Vorführung rechnet sechs nachgebaute Abende mit Störungen (Ablehnung, verlorene Antwort, Position ohne Stop,
Absturz, Wiederanlauf) und schreibt `abendbericht_demo.txt`. Sie fasst deine eigenen Dateien nicht an.

**Probeorder von Hand:** Der nachgebaute Broker in den Tests ist nur so gut wie meine Annahmen über MT5. Mit

```powershell
python paper_trading_mt5.py --probeorder US500
```

kauft das Programm auf dem Demokonto die kleinste Menge mit Stop, ändert den Stop einmal und schließt die Position
wieder. Jeder der drei Schritte läuft durch das Auftragsbuch. Das kostet auf dem Demokonto den Spread der kleinsten
Menge. Keine Regel löst das aus, und `paper_zustand.json` bleibt unberührt. Ist der Markt geschlossen (Wochenende),
lehnt der Broker ab. Auch das ist ein brauchbarer Probelauf, weil er zeigt, wie ein echtes MT5 eine Ablehnung meldet.
Liegt `KAUFSPERRE.txt` im Ordner, bricht die Probe vor dem Kauf ab und sendet nichts.
Schick mir danach bitte die Ausgabe von `python abendbericht.py`.

**Was noch nicht belegt ist:** Alles hier ist gegen einen nachgebauten Broker getestet. Ob ein echtes MT5 die
Kosten eines Geschäfts (Kommission, Swap) über die Abfrage der Geschäfte liefert, zeigt erst die Probeorder.
Fehlen sie, zeigt der Bericht nur Spanne (Briefkurs minus Geldkurs) und Schlupf (ausgeführter minus angefragter
Kurs), und der Lauf geht weiter.

## Was im Vergleich zum Backtest anders ist

- **Die Positionsgröße wird in Lots gerechnet** und auf die erlaubte Schrittweite **abgerundet**, oft 0,01 oder 0,1. Bei 10.000 € Demokonto und 1 % Risiko ist die Position manchmal kleiner als das Minimum. Dann steht dort „KEIN KAUF … unter Minimum“. Das ist Absicht, denn die Risiko-Schicht wird nie überschritten.
- **Der Spread-Schutz (Baustein 6) arbeitet jetzt wirklich.** Der aktuelle Spread wird mit dem üblichen Spread der letzten 60 Tage verglichen.
- **Bei CFDs fallen Übernachtkosten an** (Swap). Die tauchen im Backtest nicht auf. Ein fairer Vergleich wäre `KostenModell(finanzierung_pa=0.05)` in der Validierung, wobei der Wert vom Broker abhängt.
- Das Programm behandelt **nur seine eigenen Positionen**, erkennbar an der Kennzahl `MAGIC`. Was du von Hand in MT5 handelst, fasst es nicht an.
- **Fassung der Risiko-Schicht:** Oben in `paper_trading_mt5.py` steht seit dem 20.11.2026 `RISIKO_FASSUNG = "notbremse"`. Der Stop bleibt damit, wo er beim Kauf lag, und nach einem Stop wird 14 Handelstage pausiert. Das war deine Entscheidung, nachdem die Messung in `python risiko_diagnose.py` (Abschnitt 8) die Notbremse nicht widerlegt hat. Zurück geht es mit `RISIKO_FASSUNG = "standard"`. Alles dazu steht in `ANLEITUNG_RISIKO.md` im Abschnitt „Die Notbremse“. Ein Tippfehler im Namen startet den Lauf gar nicht.

## Aegis schaut zu (deine Entscheidung vom 02.12.2026)

Aegis ist die Freigabeprüfung aus dem Ordner `Aegis/`. Bei jedem **neuen Kauf** auf dem Demokonto wird Aegis gefragt, ob es diesen Kauf freigeben würde. Was mit der Antwort passiert, steht oben in `paper_trading_mt5.py` in der Zeile `AEGIS_MODUS`:

| Einstellung | Was passiert |
|---|---|
| `"beobachten"` (eingestellt) | Die Order geht zum Broker, genau wie ohne Aegis. Aegis wird erst ganz am Ende des Laufs gefragt, wenn alle Orders draußen sind und der Zustand gespeichert ist. Sein Urteil steht im Auftragsbuch (Eintrag `AEGIS_URTEIL`) und im Abendbericht. Aegis kann eine Order weder aufhalten noch verzögern noch ändern. |
| `"sperren"` | Ohne gültige Aegis-Freigabe wird kein Kauf gesendet. Fällt Aegis aus, wird ebenfalls nicht gekauft. |
| `"aus"` | Aegis wird gar nicht gefragt. |

Im Abendbericht steht dazu unter dem Symbol eine Zeile wie

```
Aegis (beobachtet nur, sperrt nichts): haette gesperrt (Aegis: Freigabepruefung nicht verfuegbar (OperationalError))
```

Das ist eine Beobachtung und kein Alarm, und es gibt nichts zu reparieren: „nicht verfuegbar (OperationalError)“ heißt nur, dass Aegis noch kein eigenes Register hat (`Aegis\state\mnemosyne.sqlite3` fehlt). Solange Aegis für eine Regel keine eigene Demo-Freigabe hat, lautet das Urteil immer „hätte gesperrt“.

Auch die Probeorder (`--probeorder`) wird nur beobachtet. Im Modus `"sperren"` könnte sie nie kaufen, weil hinter ihr keine Regel steht.

**Warum „beobachten“:** Am 01.12.2026 hat Aegis im Abendlauf den Kauf von US500 gesperrt, weil sein Register (`Aegis\state\mnemosyne.sqlite3`) fehlte. Auch mit Register hätte Aegis jeden Kauf gesperrt: Es lässt keine Übungsregeln zu, und es gibt nur in den ersten 15 Minuten nach Börsenöffnung frei, der Abendlauf startet aber um 23:30. Du hast dich deshalb am 02.12.2026 für „beobachten“ entschieden. Verkäufe, Stops, der Trockenlauf und die Tests mit dem nachgebauten MT5 fragen Aegis nie. Der Trockenlauf zeigt deshalb auch im Modus `"sperren"` nicht, ob Aegis sperren würde.

**Zurück:** `AEGIS_MODUS = "aus"` schreiben, mehr nicht. (Ein einzelner Test, `test_im_programm_steht_aegis_auf_beobachten`, meldet sich dann absichtlich: Er erinnert daran, dass diese Zeile dein Ja braucht.) Ein Tippfehler im Namen startet den Lauf gar nicht: Das Programm nennt dann sofort die drei erlaubten Wörter und sendet nichts.

## Testen ohne MetaTrader

```powershell
python -m unittest test_paper_trading.py -v   # mit einem nachgebauten MT5, am Ende muss "OK" stehen
```

Dazu gehören seit dem 21.11.2026 `test_auftragsbuch.py` und `test_abendbericht.py`. Die Tests prüfen: Ein Echtgeldkonto wird abgelehnt, der Trockenlauf sendet nichts, der Stop liegt unter dem Kurs, das Risiko bleibt höchstens 1 %, die Datei `NOTAUS.txt` blockiert, und fremde Positionen bleiben unberührt.
**Ehrlich gesagt:** Mit einem echten MT5 konnte ich das Programm nicht testen. Beim ersten echten Lauf bitte immer zuerst den Trockenlauf machen und mir die Ausgabe schicken. Das gilt besonders für die Fehlerfälle: Wie ein echtes MT5 eine Ablehnung, eine fehlende Antwort oder eine gescheiterte Abfrage genau meldet, kenne ich nur aus seiner Beschreibung.

## Sofort stoppen und Rückgängig machen

- **Nichts Neues kaufen:** Lege im Ordner eine Datei `KAUFSPERRE.txt` an. Dann kauft das Programm nichts Neues, schließt aber weiter Positionen und setzt fehlende Stops. Das Programm legt diese Datei auch selbst an, wenn der Verfalls-Check Alarm schlägt oder drei technische Fehler in Folge passieren. Zum Entsperren löschst du die Datei.
- **Sofort stoppen:** Lege im Ordner eine Datei `NOTAUS.txt` an. Das tust nur du, das Programm legt sie nicht mehr selbst an. Dann sendet das Programm gar nichts mehr an den Broker: Es kauft nicht, es verkauft nicht und es setzt keinen Stop. Offene Positionen bleiben also offen, ihr Stop liegt weiter beim Broker. Der Lauf sagt das jeden Abend in der Ausgabe („NOTAUS ist aktiv“) und schreibt weiter alles mit. Willst du eine Position loswerden, schließe sie in MT5 von Hand (nächster Punkt). Zum Entsperren löschst du die Datei. Bis zum 20.11.2026 brach der Lauf mit einer Fehlermeldung ab, sobald er bei aktivem Notaus eine Position schließen wollte. Das ist etwas anderes als die „Notbremse“ in `ANLEITUNG_RISIKO.md`. Die ist eine Fassung der Risiko-Schicht mit festem Stop.
- **Alles schließen:** In MT5 im Fenster „Handel“ mit Rechtsklick auf die Position → Schließen.
- **Rückgängig machen:** Lösche `paper_trading_mt5.py`, `test_paper_trading.py`, `ANLEITUNG_PAPER_TRADING.md` und die `paper_*`-Dateien. Am Rest ändert sich nichts.

### Ausführung und Kosten (24.11.2026)

Der CLI-Einstieg reserviert pro Projektordner den MT5-Lauf exklusiv. Das Betriebssystem gibt die Sperre nach Prozessende frei. Der Exitcode der Probeorder ist 0 bei drei bestätigten Schritten und 1 bei einer fehlgeschlagenen Probe. Mehrere eigene Tickets im selben Symbol werden mit Gesamtmenge und Einzeltickets im JSON-Bericht dokumentiert. Der Tageslauf bricht bei mehrdeutigem Positionsstand ab.

Im Backtest ist `finanzierung_pa` der Kreditzins. `swap_pa` modelliert als separate Annahme einen jährlichen Nettokostensatz auf den über Nacht gehaltenen Nominalwert, einschließlich Kalendertagen über das Wochenende. Den Satz anhand des jeweiligen Brokerinstruments bestimmen.
