# Risiko-Schicht: Anleitung

## Was ist neu?

| Datei | Wofür |
|---|---|
| `risiko.py` | Die Risiko-Schicht. Alle zehn Schutzfunktionen und alle Grenzwerte (Klasse `RisikoEinstellungen` ganz oben). |
| `backtest_mit_risiko.py` | Neuer Backtest: SMA-200-Regel für SPY, QQQ, GLD und TLT, jede Order läuft durch `risiko.py`. |
| `test_risiko.py` | Automatische Tests, mindestens einer pro Schutzfunktion. |
| `termine.csv` | Termine für die Event-Sperre (FOMC-Zinsentscheide 2025 bis 2027 von federalreserve.gov, Stand 17.11.2026; 2027 vorläufig). |

`erster_backtest.py` wurde **nicht** verändert. Der neue Backtest leiht sich daraus nur die Funktion `kennzahlen()`.

## Das Prinzip

Die Strategie macht nur einen **Vorschlag** (eine `Order`). Der `RisikoManager` entscheidet:
ablehnen, kürzen oder freigeben. Später sitzt genau diese Prüfung vor dem Broker.
Positionen schließen ist immer erlaubt, nur neues Risiko wird gebremst. Ausnahme: der Notaus stoppt alles.

Reihenfolge in `pruefe_order()`:
1. Notaus aktiv? (10) → alles ablehnen
2. Schließt die Order nur? → erlauben
3. Kaufsperre aktiv? (10, nach Orderfehlern oder aus einem Alarm) → Kauf ablehnen
4. Kein Stop angegeben? → ablehnen
5. Event-Sperre (8), Tagesverlust-Sperre (2), Drawdown-Sperre (4), Spread zu hoch (6) → ablehnen
6. Größe berechnen (1), bei Drawdown über 10 % halbieren (4)
6. Durch Exposure-Budgets kürzen (9), dann durch Klumpenrisiko (5)
7. Ausführung als Limit-Order (7); Stop nach Volatilität (3)

## Die zehn Bausteine kurz erklärt

| Nr | Name | Was passiert | Standardwert |
|---|---|---|---|
| 1 | Dynamic Position Sizing | Menge = (1 % vom Konto) / Abstand zum Stop. Weiter Stop → kleinere Position. Deckel: max. 30 % des Kontos pro Position. | `risiko_pro_trade = 0.01` |
| 2 | Daily Loss Circuit Breaker | Mehr als 3 % Verlust an einem Tag → einen Handelstag keine neuen Trades (nach einem Freitag also auch am Montag). | `max_tagesverlust = 0.03` |
| 3 | Volatility-Aware Stops | Stop = Einstieg − 3 × ATR (durchschnittliche Tagesschwankung). Er wird nachgezogen, aber nie zurück. | `stop_atr_faktor = 3.0` |
| 4 | Maximum Drawdown Guardian | Ab 10 % unter dem Höchststand: halbe Größe. Ab 20 %: Sperre, bis du `drawdown_entsperren()` aufrufst. | `dd_warnung`, `dd_sperre` |
| 5 | Correlation Risk Manager | Werte mit Korrelation ≥ 0,7 zählen als ein Klumpen. Ihr gemeinsames Stop-Risiko ist auf 2 % begrenzt. | `max_klumpenrisiko = 0.02` |
| 6 | Spread Protection | Spread über 0,5 % oder mehr als 3× normal → nicht handeln. | `max_spread`, `max_spread_faktor` |
| 7 | Slippage Protection | Kauf nur bis 1 % über dem erwarteten Kurs (Limit-Order). Schlechtere Ausführung zählt als technischer Fehler. | `max_slippage = 0.01` |
| 8 | Event Risk Lock | Am Tag vor einem Termin aus `termine.csv` und am Termintag selbst: keine neuen Trades. | `event_tage_vorher = 1` |
| 9 | Exposure Budgeting | Alle Positionen zusammen max. 100 % des Kontos, pro Markt 60 %, pro Strategie 100 %, alle Stop-Risiken zusammen max. 5 %. | `max_exposure_*`, `max_offenes_risiko` |
| 10 | Emergency Kill Switch | 3 technische Fehler in Folge (kaputte Kurse, Kurssprung über 25 %, Broker-Fehler) → **Kaufsperre**: nichts Neues kaufen, Schließen und Stops gehen weiter. Mit Datei: Liegt `KAUFSPERRE.txt` im Ordner, wird nichts gekauft. Der **Notaus** kommt nur noch von dir: Liegt `NOTAUS.txt` im Ordner, ist alles gestoppt. | `max_fehler_in_folge = 3` |

**Ehrlich zum Notaus (Baustein 10) im Abendlauf.** Die kleine Gegenprüfung am 20.11.2026 hat zwei Dinge gezeigt:

- **„Alles gestoppt“ heißt wirklich alles.** Liegt `NOTAUS.txt` im Ordner, kauft der Abendlauf nicht, er verkauft nicht und er setzt keinen Stop. Offene Positionen behalten ihren Stop beim Broker. Der Lauf endet trotzdem ordentlich: Er sagt in der Statuszeile, was er nicht getan hat, und schreibt Zustand, Kontostand und Protokoll. Bis dahin brach er mit einer Fehlermeldung ab, sobald er bei aktivem Notaus eine Position schließen oder einen fehlenden Stop setzen wollte, und schrieb nichts mit. Willst du bei aktivem Notaus eine Position loswerden, schließe sie in MetaTrader 5 von Hand.
- **Orderfehler haben seit dem 21.11.2026 eine eigene Serie.** Eine abgelehnte Order, eine Order ohne Antwort des Brokers und eine Abweichung beim Abgleich mit dem Broker zählen als Orderfehler. Die Serie steht in `paper_zustand.json`, gilt über mehrere Abende und endet nur mit einer ausgeführten und beim Broker bestätigten Order. Ein gültiger Kurs setzt sie nicht zurück. Nach 3 Orderfehlern in Folge (`max_fehler_in_folge`) gilt eine **Kaufsperre**: keine neuen Käufe, Schließen und Stops gehen weiter. Aufheben: `python paper_trading_mt5.py --orderfehler-zuruecksetzen`. Bewusst kein Notaus, weil der Notaus auch das Setzen eines fehlenden Stops verbieten würde. Der Backtest kennt keine Orderfehler, dort ändert sich nichts.
- **Der Zähler „3 Fehler in Folge“ für technische Fehler (kaputte Kurse, Kurssprung) löst im Abendlauf weiter praktisch nie aus.** Er zählt nur innerhalb eines Laufs, und jeder plausible Kurs setzt ihn auf null zurück. Mit zwei Symbolen kommt er nicht über 1. Nachgestellt: Acht Abende hintereinander, an denen jede Order scheitert (16 Versuche), ergeben keine Sperre. Was du dafür bekommst: Eine gescheiterte Order steht jetzt jeden Abend als „NICHT AUSGEFUEHRT“ mit Grund in der Statuszeile.
- **Seit dem 22.11.2026 sperrt ein Alarm nur noch Käufe (Awas Entscheidung).** Drei technische Fehler in Folge und ein Alarm des Verfalls-Checks („abschalten“, ab 60 Paper-Tagen) lösen die **Kaufsperre** aus, nicht mehr den Notaus. Das Programm legt dann `KAUFSPERRE.txt` an und schreibt den Grund hinein. Kommt ein weiterer Alarm dazu, hängt es seinen Grund als neue Zeile an, der frühere bleibt stehen. Ab da kauft der Abendlauf nichts Neues, er schließt aber weiter Positionen und setzt weiter fehlende Stops. Der Grund für den Umbau: Der Verfalls-Alarm schlägt auch ohne echten Verfall oft an (etwa 40 % über fünf Jahre), und der Notaus hätte offene Positionen festgehalten. Die Sperre bleibt, bis du `KAUFSPERRE.txt` löschst. Lösche sie erst, wenn du den Grund kennst. Lässt sich die Datei nicht schreiben, gilt die Sperre nur in diesem Lauf, und Ausgabe und Abendbericht sagen das mit ACHTUNG. Im Backtest gibt es keine Datei. Dort gilt die Sperre bis zum Ende der Rechnung, Verkäufe laufen weiter. In der Diagnose vom 20.11.2026 hat dieser Baustein nie ausgelöst (weder Notaus noch Sperre), ihre Zahlen ändern sich also nicht.

Offen und deine Entscheidung: Soll der Zähler über mehrere Abende zählen? Dann würde auch eine harmlose Ursache, zum Beispiel drei Abende mit geschlossenem Markt, die Käufe sperren, bis du `KAUFSPERRE.txt` löschst. Ich habe das deshalb nicht von mir aus geändert.

## Testen (im Ordner `trading_ki`, PowerShell)

```powershell
.\.venv\Scripts\Activate.ps1
python -m unittest test_risiko.py -v     # am Ende muss "OK" stehen
python backtest_mit_risiko.py --demo     # ohne Internet, mit künstlichen Kursen
python backtest_mit_risiko.py            # mit echten Kursen von Yahoo, zeigt danach ein Diagramm
```

Nach dem Lauf steht in `risiko_protokoll.txt` jede einzelne Entscheidung der Risiko-Schicht
(z. B. „SPY: abgelehnt - Event-Sperre: FOMC …“).

Mit echten Kursen endet der Backtest seit dem 20.11.2026 am ersten Tag des Holdouts. Die letzten 20 % der Zeit
bleiben zu, denn SMA 200 auf SPY und GLD steht auch in der Regel-Zentrale und hat dort eine Schlussprüfung.
Mehr dazu in `ANLEITUNG_REGELN.md` im Abschnitt „Die Schlussprüfung“.

**Hinweis zum Demo-Lauf:** Die künstlichen Kurse sind Zufall. Die Rendite dort sagt nichts über die Strategie aus.
Sie zeigen nur, dass die Schutzfunktionen greifen.

**Was der Backtest nicht echt prüfen kann:** Mit Tagesdaten gibt es keine echten Spreads. Deshalb wird ein fester
Spread angenommen, und die Spread-Sperre greift im Backtest nie. Sie ist über die Tests geprüft und wird erst mit
Live-Kursen vom Broker wirklich wichtig.

## Diagnose: Was kostet welcher Baustein? (`risiko_diagnose.py`)

Im Validierungsbericht bringt die einfache SMA-200-Regel einige Prozent pro Jahr, dieselbe Regel mit Risiko-Schicht
aber fast nichts. `risiko_diagnose.py` misst, woran das liegt. Es ändert nichts an der Risiko-Schicht, es schaut nur zu.

```powershell
python risiko_diagnose.py --demo             # ohne Internet, künstliche Kurse (nur zum Ausprobieren)
python risiko_diagnose.py                    # echte Kurse von Yahoo, dauert etwa eine Minute
python -m unittest test_risiko_diagnose -v   # am Ende muss "OK" stehen
```

Das Ergebnis steht danach auch in `risiko_diagnose_bericht.txt`. Der Holdout (die letzten 20 % der Zeit) bleibt zu.

So liest du den Bericht:

1. **Der Vergleich.** Einfache Regel gegen Risiko-Schicht. Die Spalte „investiert“ zeigt, wie viel vom Konto im Mittel
   in Positionen steckte. Der Rest lag als Bargeld herum und kann nichts verdienen.
2. **Signal an, aber keine Position.** Für jeden Wert und jeden Tag, an dem die Regel „kaufen“ sagt: Gab es eine
   Position? Wenn nein, warum nicht?
3. **Einen Baustein abschalten.** Jede Zeile ist ein eigener Backtest, in dem genau ein Baustein fehlt. Die Spalte
   „Unterschied“ zeigt, wie viel Ertrag pro Jahr dieser eine Baustein gekostet hat. Die Spalte „gesperrt“ zählt die
   Tage mit Drawdown-Sperre. Steht dort eine große Zahl, hat ab da nur noch die Sperre gewirkt, und die Zeile sagt
   wenig über den abgeschalteten Baustein.
4. **Gegenprobe.** Alle Bausteine aus. Dann muss ungefähr die einfache Regel herauskommen (erlaubter Abstand: 0,5
   Prozentpunkte Wachstum pro Jahr). Dann stimmt das Gerüst: Signal, Ausführung und Kosten. Ob jeder einzelne Baustein
   richtig rechnet, prüfen die Tests in `test_risiko.py`, nicht diese Gegenprobe. Steht im Bericht „Gegenprobe NICHT
   bestanden“, lies Abschnitt 3 mit Vorsicht: Ein Unterschied, der kleiner ist als der Abstand der Gegenprobe, sagt
   nichts. Bei stark steigenden Kursen wächst der Abstand von selbst, weil die einfache Regel jeden Tag auf feste
   Anteile zurückstellt und der Backtest einmal kauft und laufen lässt.
5. **Jahr für Jahr**, 6. **Rechenbeispiel zur Positionsgröße**, 7. **Kurz gesagt**.
8. **Die Notbremse.** Eine geänderte Fassung der Risiko-Schicht, gemessen an drei Grenzen, die vorher im
   Hypothesen-Buch standen. Mehr dazu im Abschnitt „Die Notbremse“ weiter unten.

**Wichtig:** Der Bericht erklärt, er empfiehlt nichts. Ein Schutz, der im Rückblick Ertrag gekostet hat, kann trotzdem
richtig sein: Er ist für seltene große Verluste da. Und jede Zeile ist ein Versuch an denselben Daten. Wer danach die
beste Zeile auswählt, hat sie an genau diesen Daten ausgesucht. Eine geänderte Risiko-Schicht gehört deshalb zuerst ins
Hypothesen-Buch (was wird geändert und warum) und wird dann geprüft wie jede Regel.

Die zweite Gegenprüfung hat am 20.11.2026 vier Dinge an der Diagnose und an der Risiko-Schicht gefunden, alle sind
behoben:

- Die Zeile „Größe fest“ hat früher nebenbei auch die halbe Größe in der Verlustphase abgeschaltet. Sie hat also zwei
  Bausteine auf einmal gemessen. Jetzt ersetzt sie nur noch die Größen-Formel, die halbe Größe bleibt an.
- Die Gegenprobe hat jeden Abstand „kleiner Rest“ genannt. Jetzt gibt es eine Grenze und ein klares Urteil.
- Die Pause nach einem Tagesverlust zählte Kalendertage. Nach einem Verlust am Freitag war sie am Samstag vorbei und
  galt am Montag nie. Jetzt zählt sie Handelstage (Montag bis Freitag). Das gilt auch im Paper Trading. Ehrlich dazu:
  Feiertage kennt die Rechnung nicht. Nach einem Verlust am Tag vor einem Feiertag endet die Pause am Feiertag.
- Mit der Einstellung `ganze_stuecke=False` wird die Grenze „nicht mehr als das Bargeld“ nicht mehr auf ganze Stücke
  abgerundet. Mit den Standard-Einstellungen rechnet der Backtest exakt wie vorher. Das ist mit einem Test gegen die
  alte Fassung abgesichert.

Zwei Eigenheiten, die der Bericht sichtbar macht:

- **Sperre nach einem Stop.** Wird eine Position ausgestoppt, kauft die Regel diesen Wert erst wieder, wenn der Kurs
  einmal unter dem SMA 200 lag. In einem langen Aufwärtstrend kann das sehr lange dauern. Dieselbe Sperre gibt es im
  Paper Trading (`paper_trading_mt5.py`). Genau das ändert die Notbremse im nächsten Abschnitt.
- **Drawdown-Sperre.** Ab 20 % Verlust vom Höchststand kauft die Risiko-Schicht nichts mehr, bis du sie von Hand
  aufhebst. Im Backtest hebt sie niemand auf, danach bleibt das Konto für immer in Bargeld.

**Feste Gebühr:** `backtest()` kennt jetzt `gebuehr_fix` (feste Gebühr je ausgeführter Order, Standard 0, also wie
bisher). Der Validierungsbericht gibt dort dieselbe Gebühr mit wie bei der einfachen Regel. Vorher rechnete die Zeile
„SMA 200 + Risiko-Schicht“ ohne diese Gebühr und stand deshalb etwas zu gut da.

## Die Notbremse: seit dem 20.11.2026 im Paper Trading eingeschaltet

Die Diagnose vom 20.11.2026 hat gezeigt: Der nachgezogene Stop und die lange Sperre danach halten die Regel fast immer
aus dem Markt. Im Mittel waren nur 11 % des Kontos investiert, bei der einfachen Regel 72 %. Die „Notbremse“ ist eine
Fassung der Risiko-Schicht, in der der Stop nur noch für den Notfall da ist. Mit der Datei `NOTAUS.txt` hat sie nichts
zu tun. Die stoppt alles: Käufe, Verkäufe und das Setzen von Stops.

**Was sie ändert.** Es sind drei Dinge, die zusammengehören:

| | Standard | Notbremse |
|---|---|---|
| Stop | wird jeden Abend nachgezogen | bleibt, wo er beim Kauf lag (3 ATR unter dem Kaufkurs) |
| Nach einem Stop | erst wieder kaufen, wenn die Regel einmal „raus“ gesagt hat | 14 Handelstage Pause. Danach wieder kaufen, sobald die Regel „kaufen“ sagt. Die Pause endet nur durch Zeit. |
| Budgets für das Stop-Risiko (alle zusammen 5 %, ein Klumpen 2 %) | zählen den Abstand vom aktuellen Kurs zum Stop | zählen nur den Einsatz: Kaufkurs bis Stop |

In `risiko.py` sind das die Einstellungen `stop_nachziehen`, `sperre_nach_stop_tage` und `stop_risiko_ab_kauf`.
Zusammen heißen sie dort `NOTBREMSE`.

**Warum 14 Handelstage?** So lang ist das Fenster, über das die ATR gemessen wird (die übliche Tagesschwankung). Nach
14 Handelstagen besteht die Messung nur noch aus Tagen nach dem Stop. Der nächste Kauf passt also zur neuen Lage. Die
Zahl ist damit keine neue Stellschraube und wird nicht an den Kursen ausprobiert.

**Warum der dritte Punkt?** Bleibt der Stop am Kauf liegen, wächst der Abstand vom Kurs zum Stop mit jedem Kursgewinn.
Die Budgets hätten das als Risiko gezählt. Eine Position von 30 % des Kontos hätte nach rund 14 % Kursanstieg das ganze
Budget allein gefüllt, und neue Käufe wären gesperrt gewesen. Das ist beim Bauen mit künstlichen Kursen aufgefallen.
Es steht als Nachtrag im Hypothesen-Buch, geschrieben vor der ersten Messung mit echten Kursen.

**Erst aufgeschrieben, dann gemessen.** Die Idee steht in `HYPOTHESEN.md` (Eintrag „Risiko-Schicht: Notbremse“),
zusammen mit drei Grenzen. Verglichen wird immer mit der einfachen Regel SMA 200:

1. Die Notbremse ist mindestens 80 % so stark investiert.
2. Ihr größter Rückgang ist höchstens 3 Prozentpunkte schlechter.
3. Ihr Ertrag pro Jahr liegt höchstens 2 Prozentpunkte darunter.

Trifft auch nur eine Grenze nicht zu, ist die Notbremse widerlegt und wird nicht Standard. Die Grenzen werden danach
nicht verschoben.

**Messen:**

```powershell
python risiko_diagnose.py
```

Abschnitt 8 des Berichts zeigt die Notbremse, die drei Grenzen und das Ergebnis. Die Zeile „ohne Nachtrag“ steht nur
zum Vergleich da. Sie zeigt, was der dritte Punkt ausmacht, und entscheidet nichts.

**Das Ergebnis der Messung vom 20.11.2026** (echte Kurse von SPY, QQQ, GLD und TLT, 18.10.2005 bis 30.06.2022, der
Holdout blieb zu):

| | Ertrag pro Jahr | Sharpe | größter Rückgang | im Mittel investiert | Stops |
|---|---|---|---|---|---|
| Einfache Regel SMA 200 | +5,90 % | 0,77 | -13,85 % | 72 % | keine |
| Risiko-Schicht Standard | -0,72 % | -0,32 | -17,83 % | 11 % | 85 |
| Notbremse | +4,96 % | 0,74 | -12,68 % | 65 % | 7 |
| Notbremse ohne den dritten Punkt (nur zum Vergleich) | +3,00 % | 0,55 | -10,28 % | 43 % | 13 |

Alle drei Grenzen sind eingehalten: Die Notbremse war 91 % so stark investiert wie die einfache Regel (Grenze 80 %),
ihr größter Rückgang war 1,17 Punkte besser (erlaubt: bis 3 schlechter), und ihr Ertrag lag 0,94 Punkte darunter
(erlaubt: bis 2). Sie ist auf diesen Daten **nicht widerlegt**. Ehrlich dazu: Ohne den dritten Punkt wären Grenze 1
und Grenze 3 verletzt gewesen. Der Nachtrag hat das Ergebnis also entschieden. Er stand vor der ersten Messung im
Hypothesen-Buch, aber er wurde geschrieben, nachdem die Schwäche mit künstlichen Kursen aufgefallen war.

**Eingeschaltet.** Du hast dich am 20.11.2026 nach dieser Messung dafür entschieden, für das Demokonto. In
`paper_trading_mt5.py` steht deshalb oben `RISIKO_FASSUNG = "notbremse"`. Der Abendlauf meldet oben in seiner
Ausgabe, dass die Fassung eingeschaltet ist. Offene Positionen behalten ihren Stop. Er wird ab jetzt nicht mehr
nachgezogen. Hat eine Position gar keinen Stop, setzt der Abendlauf einen. War ein Symbol beim Umstellen noch nach
der alten Regel gesperrt, pausiert es 14 Handelstage ab dem Abend, an dem der Stop bemerkt wurde. Kennt das Programm
diesen Abend nicht mehr, zählt es ab dem ersten Abendlauf mit der Notbremse.

**Zurückstellen:** die Zeile wieder auf `RISIKO_FASSUNG = "standard"` setzen. Mehr ist nicht nötig. Ein Symbol, das
gerade pausiert, ist danach wieder nach der alten Regel gesperrt (bis die Regeln einmal „raus“ sagen).

**Was du dazu wissen musst:**

- „Nicht widerlegt“ heißt nur: Die Schicht verändert die Regel auf den alten Kursen nicht mehr stark. Ob sie in
  Zukunft schützt, zeigt nur neue Zeit, also das Paper Trading.
- Die Notbremse wurde ausgesucht, nachdem die Zeilen der Diagnose bekannt waren. Ein gutes Ergebnis ist deshalb
  schwächer, als es aussieht.
- Nach einem langen Anstieg liegt der feste Stop weit unter dem Kurs. Läuft der Abendlauf wochenlang nicht, schützt
  der Stop nur noch den Einsatz und nicht mehr die Gewinne. Mit der Notbremse ist der tägliche Abendlauf noch wichtiger.
- Die Budgets begrenzen mit der Notbremse nur noch den Verlust des Einsatzes. Sie begrenzen nicht mehr, wie viel das
  Konto von heute aus verliert, wenn alle Stops zugleich greifen.
- Im Paper Trading zählt die Pause ab dem Abend, an dem der Lauf den Stop bemerkt. Feiertage kennt die Rechnung nicht.
  Der Lauf rechnet nur mit abgeschlossenen Tageskerzen. Der Stop-Tag kann dort deshalb noch als ältester Tag in der
  ATR-Messung stecken.
- Backtest und Validierungsbericht rechnen weiter mit dem Standard. Nur der Abendlauf folgt `RISIKO_FASSUNG`.

## Selbst ausprobieren

- In `risiko.py` in `RisikoEinstellungen` einen Wert ändern, z. B. `risiko_pro_trade = 0.005`, und den Backtest neu starten. Was passiert mit Drawdown und Rendite?
- In `termine.csv` eine Zeile mit einem Datum hinzufügen, z. B. CPI-Termine (US-Inflationsdaten, siehe bls.gov). Format: `2026-12-10;CPI USA;hoch`
- Notaus testen: eine Datei `NOTAUS.txt` anlegen. Der `RisikoManager` muss dafür mit `notaus_datei="NOTAUS.txt"` erstellt werden (im Backtest absichtlich aus).
- Kaufsperre testen: eine Datei `KAUFSPERRE.txt` anlegen und `python paper_trading_mt5.py` (Trockenlauf) starten. Die Ausgabe nennt die Kaufsperre, ein Kaufsignal wird abgelehnt, ein Verkaufssignal nicht. Danach die Datei wieder löschen.

## Rückgängig machen

Alle Änderungen sind **neue Dateien**. Zum Rückgängigmachen löschst du einfach
`risiko.py`, `backtest_mit_risiko.py`, `test_risiko.py`, `termine.csv`, `ANLEITUNG_RISIKO.md`
(und ggf. `risiko_protokoll.txt`). `erster_backtest.py` funktioniert danach wie vorher.

Tipp für später: Mit Git (`git init`, dann `git add .` und `git commit -m "..."`) kannst du jeden Stand sichern
und mit einem Befehl zurückspringen.
