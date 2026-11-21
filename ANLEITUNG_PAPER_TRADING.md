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
| `paper_protokoll.csv` | jede Aktion mit Zeit, Lots, Kurs und Stop |
| `paper_konto.csv` | Kontostand pro Tag. Daraus wird ab 60 Tagen der Verfalls-Check (20) |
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

**Wenn eine Order nicht ausgeführt wird:** Lehnt der Broker eine Order ab oder kommt keine Antwort, steht in der
Statuszeile und in `paper_protokoll.csv` „NICHT AUSGEFUEHRT“ mit dem Grund, zum Beispiel `KAUF NICHT AUSGEFUEHRT`
und dahinter „vom Broker abgelehnt, Code …“. Bis zum 20.11.2026 stand dort trotzdem „KAUF“ oder „fehlenden Stop
gesetzt“, und nur eine Risiko-Zeile weiter unten zeigte die Ablehnung. Steht bei einer Position „hat KEINEN Stop“,
setze bitte in MT5 selbst einen Stop oder schließe die Position.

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

## Was im Vergleich zum Backtest anders ist

- **Die Positionsgröße wird in Lots gerechnet** und auf die erlaubte Schrittweite **abgerundet**, oft 0,01 oder 0,1. Bei 10.000 € Demokonto und 1 % Risiko ist die Position manchmal kleiner als das Minimum. Dann steht dort „KEIN KAUF … unter Minimum“. Das ist Absicht, denn die Risiko-Schicht wird nie überschritten.
- **Der Spread-Schutz (Baustein 6) arbeitet jetzt wirklich.** Der aktuelle Spread wird mit dem üblichen Spread der letzten 60 Tage verglichen.
- **Bei CFDs fallen Übernachtkosten an** (Swap). Die tauchen im Backtest nicht auf. Ein fairer Vergleich wäre `KostenModell(finanzierung_pa=0.05)` in der Validierung, wobei der Wert vom Broker abhängt.
- Das Programm behandelt **nur seine eigenen Positionen**, erkennbar an der Kennzahl `MAGIC`. Was du von Hand in MT5 handelst, fasst es nicht an.
- **Fassung der Risiko-Schicht:** Oben in `paper_trading_mt5.py` steht seit dem 20.11.2026 `RISIKO_FASSUNG = "notbremse"`. Der Stop bleibt damit, wo er beim Kauf lag, und nach einem Stop wird 14 Handelstage pausiert. Das war deine Entscheidung, nachdem die Messung in `python risiko_diagnose.py` (Abschnitt 8) die Notbremse nicht widerlegt hat. Zurück geht es mit `RISIKO_FASSUNG = "standard"`. Alles dazu steht in `ANLEITUNG_RISIKO.md` im Abschnitt „Die Notbremse“. Ein Tippfehler im Namen startet den Lauf gar nicht.

## Testen ohne MetaTrader

```powershell
python -m unittest test_paper_trading.py -v   # mit einem nachgebauten MT5, am Ende muss "OK" stehen
```

Die Tests prüfen: Ein Echtgeldkonto wird abgelehnt, der Trockenlauf sendet nichts, der Stop liegt unter dem Kurs, das Risiko bleibt höchstens 1 %, die Datei `NOTAUS.txt` blockiert, und fremde Positionen bleiben unberührt.
**Ehrlich gesagt:** Mit einem echten MT5 konnte ich das Programm nicht testen. Beim ersten echten Lauf bitte immer zuerst den Trockenlauf machen und mir die Ausgabe schicken. Das gilt besonders für die Fehlerfälle: Wie ein echtes MT5 eine Ablehnung, eine fehlende Antwort oder eine gescheiterte Abfrage genau meldet, kenne ich nur aus seiner Beschreibung.

## Sofort stoppen und Rückgängig machen

- **Sofort stoppen:** Lege im Ordner eine Datei `NOTAUS.txt` an. Dann sendet das Programm gar nichts mehr an den Broker: Es kauft nicht, es verkauft nicht und es setzt keinen Stop. Offene Positionen bleiben also offen, ihr Stop liegt weiter beim Broker. Der Lauf sagt das jeden Abend in der Ausgabe („NOTAUS ist aktiv“) und schreibt weiter alles mit. Willst du eine Position loswerden, schließe sie in MT5 von Hand (nächster Punkt). Zum Entsperren löschst du die Datei. Bis zum 20.11.2026 brach der Lauf mit einer Fehlermeldung ab, sobald er bei aktivem Notaus eine Position schließen wollte. Das ist etwas anderes als die „Notbremse“ in `ANLEITUNG_RISIKO.md`. Die ist eine Fassung der Risiko-Schicht mit festem Stop.
- **Alles schließen:** In MT5 im Fenster „Handel“ mit Rechtsklick auf die Position → Schließen.
- **Rückgängig machen:** Lösche `paper_trading_mt5.py`, `test_paper_trading.py`, `ANLEITUNG_PAPER_TRADING.md` und die `paper_*`-Dateien. Am Rest ändert sich nichts.
