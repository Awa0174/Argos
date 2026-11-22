# Validierung: Anleitung (Kategorie B, Punkte 11 bis 20)

Ziel: Die KI soll unterscheiden können, ob eine Strategie einen **echten Vorteil** hat oder nur **zufällig** gut aussah.

## Was ist neu?

| Datei | Wofür |
|---|---|
| `validierung.py` | Alle Prüfwerkzeuge (11 bis 16, 19, 20). Kostenannahmen stehen oben in `KostenModell`. |
| `vorhersagen.py` | 18: Gedächtnis für Vorhersagen mit Zeitstempel. Nachträgliche Änderungen fallen auf. |
| `validierung_starten.py` | Führt alle Prüfungen nacheinander aus und schreibt `validierung_bericht.txt`. |
| `test_validierung.py` | 25 automatische Tests. |
| `backtest_mit_risiko.py` | **Geändert**, aber nur erweitert: `backtest()` nimmt jetzt optional `sma_tage` und `kosten`. Ohne diese Angaben rechnet es genau wie vorher (geprüft: gleiche Ausgabe). |

`risiko.py` und `erster_backtest.py` sind unverändert.

## Der Ablauf, den `validierung_starten.py` vorführt

1. **11 Replay-Check**: Für zufällige Tage wird die Strategie zweimal gerechnet: einmal mit allen Daten, einmal nur mit den Daten bis zu diesem Tag. Wenn die Ergebnisse abweichen, hat die Strategie in die Zukunft geschaut. Dann bricht das Programm ab. Außerdem wird erst **am nächsten Morgen zur Eröffnung** gehandelt, nicht schon zum Schlusskurs, aus dem das Signal stammt.
2. **16 Holdout**: Die letzten 20 % der Zeit werden weggeschlossen. Alles Forschen passiert nur auf den ersten 80 %.
3. **12 Walk-Forward**: Vier Jahre lang wird die beste SMA-Länge (50, 100, 150, 200 oder 250) gesucht und dann im folgenden Jahr getestet. Danach rückt das Fenster ein Jahr weiter. Die Testjahre zusammen ergeben eine ehrliche Kurve.
4. **14 Kosten**: Gebühr, Spread, Slippage, Finanzierung und Leihgebühr. Danach kommt ein Stresstest mit 0-, 1-, 2- und 3-fachen Kosten.
5. **15 Benchmarks**: Die Strategie wird verglichen mit der einfachen SMA-200-Regel, mit Halten, mit Nichtstun und mit SMA 200 plus Risiko-Schicht. Ein gepaarter Bootstrap prüft, ob der Unterschied belastbar ist.
6. **13 Monte-Carlo**: Aus den echten Tagesrenditen werden 2000 mögliche Zehn-Jahres-Verläufe gewürfelt. Ergebnis: schlimmster plausibler Drawdown und die Wahrscheinlichkeit, dass die Drawdown-Sperre aus `risiko.py` (20 %) auslöst.
7. **19 Signifikanz**: Drei Tests, jeder mit einem p-Wert.
   - *Sharpe größer als 0?* (Probabilistic Sharpe Ratio)
   - *Deflated Sharpe*: Die Hürde steigt mit der Zahl der getesteten Varianten. Wer 100 Varianten probiert, findet immer eine, die gut aussieht.
   - *Zufalls-Timing*: Dieselben Signale werden zeitlich zufällig verschoben. Ist die echte Strategie nicht besser, kommt der Gewinn vom Markt und nicht vom Timing.
8. **20 Verfall**: Ein CUSUM-Test summiert Tag für Tag, wie weit die Renditen hinter dem Backtest zurückbleiben. Das Ergebnis heißt „ok“, „beobachten“, „abschalten“ oder „nicht prüfbar“. Mit `verfall_an_risiko_melden()` löst „abschalten“ die Kaufsperre in `risiko.py` aus (seit dem 22.11.2026, vorher den Notaus): nichts Neues kaufen, Schließen und Stops gehen weiter. „Nicht prüfbar“ heißt: Die Vorlage hatte im Vergleichszeitraum selbst keinen positiven Mittelwert. Dann lässt sich mit dem CUSUM nicht messen, ob ein Vorteil verloren ging. Die beiden anderen Signale gelten trotzdem: Ein rollender Sharpe unter 0 heißt „beobachten“, ein Drawdown über der Grenze heißt „abschalten“. Nur wenn keines davon anschlägt, bleibt es bei „nicht prüfbar“, und es wird nichts ausgelöst. Bis zum 21.11.2026 hieß dieser Fall sofort „abschalten“. Lässt sich nach einem „abschalten“ im Abendlauf `KAUFSPERRE.txt` nicht schreiben, gilt die Kaufsperre nur in diesem Lauf. Ausnahme: Unter dem Namen `KAUFSPERRE.txt` lag schon etwas (eine ältere Datei, die gesperrt ist, oder ein Ordner). Das bleibt liegen und sperrt auch die nächsten Läufe. Beides steht dann mit ACHTUNG im Abendbericht.
9. **Gesamturteil**: eine Checkliste mit sieben Prüfungen.

**p-Wert, einfach erklärt:** So wahrscheinlich wäre ein mindestens so gutes Ergebnis, wenn die Strategie in Wahrheit **keinen** Vorteil hätte. Unter 0,05 gilt als „wahrscheinlich kein Zufall“. Das ist ein Hinweis, kein Beweis.

## Testen (im Ordner `trading_ki`, PowerShell)

```powershell
.\.venv\Scripts\Activate.ps1
python -m unittest test_validierung.py -v    # am Ende muss "OK" stehen
python -m unittest test_risiko.py -v         # muss weiter "OK" zeigen
python validierung_starten.py --demo         # künstliche Kurse, dauert ca. 10 Sekunden
python validierung_starten.py                # echte Kurse von Yahoo
```

Den **Holdout** prüfst du erst, wenn du mit der Strategie fertig bist, und dann nur **einmal**. Seit dem 20.11.2026 gibt es dafür nur noch **eine Tür**, und zwar für alle Regeln dieselbe: `python regeln_pruefen.py --holdout "Regelname"`. Sie geht nur für Regeln auf, die alle fünf Prüfungen bestanden haben, und für jede Regel nur einmal (siehe `ANLEITUNG_REGELN.md`, Abschnitt „Die Schlussprüfung“).

`python validierung_starten.py --holdout` bricht deshalb mit echten Kursen sofort ab. Zusammen mit `--demo` läuft der Schalter weiter, aber nur als Funktionstest mit künstlichen Kursen.

Jeder echte Blick wird in `holdout_tresor.json` festgehalten. Wer nach dem Holdout die Strategie ändert und noch einmal schaut, hat keinen ehrlichen Test mehr. Neue ehrliche Daten liefert dann nur noch die Zeit (Schattenbetrieb und Paper Trading).

## Vorhersagen speichern (18)

```python
from vorhersagen import VorhersageGedaechtnis
g = VorhersageGedaechtnis()
g.speichern("SMA200", "SPY", basis_datum="2026-11-17", basis_kurs=590.0,
            ziel_datum="2026-12-17", richtung=+1, wahrscheinlichkeit=0.6)
# einen Monat später, mit Schlusskursen (dict Ticker -> Series):
g.auswerten({"SPY": schlusskurse_spy})
print(g.statistik())          # Trefferquote, p-Wert gegen Münzwurf, Brier-Score
print(g.pruefe_integritaet()) # leere Liste = nichts manipuliert
```

Eine Vorhersage mit einem Zieldatum in der Vergangenheit wird abgelehnt. Rückwirkende Vorhersagen sind wertlos.

## Was die Demo zeigt, und was nicht

Die Demo-Kurse sind Zufall. Dort **soll** die SMA-Strategie durchfallen, und das tut sie auch (1 von 7 Prüfungen bestanden). So sieht man, dass die Prüfungen Zufall nicht durchwinken. Die Tests prüfen umgekehrt, dass ein echter Vorteil erkannt wird und dass eine Schummel-Strategie auffliegt.

## Ehrliche Grenzen

- **Yahoo-Daten sind nicht ganz „point-in-time“.** Bereinigte Kurse werden bei jeder Dividende rückwirkend angepasst. Außerdem siehst du nur Werte, die es heute noch gibt (Survivorship Bias). Für ETFs wie SPY ist das klein, bei Einzelaktien ist es groß.
- **Die schnelle Simulation (`simuliere`) kennt keine Stops.** Sie rechnet mit Zielgewichten. Die Zeile „SMA 200 + Risiko-Schicht“ in der Benchmark-Tabelle nutzt dagegen den echten `backtest_mit_risiko.py`.
- **Der Verfall lässt sich nur langsam erkennen.** Bei Tagesdaten und einem Sharpe um 0,5 braucht der CUSUM im Schnitt mehrere Jahre, bis ein verschwundener Vorteil sicher auffällt. Das Programm zeigt dir diese Zeit an. Deshalb gibt es zusätzlich die schnelle Drawdown-Grenze aus Monte-Carlo.
- **Der Verfalls-Check schlägt auch ohne Verfall an.** Die Schwelle ist so gewählt, dass im Schnitt alle 10 Jahre ein Fehlalarm kommt (`fehlalarm_jahre=10`). Über fünf Jahre ist das etwa jede dritte bis jede zweite Strategie, obwohl sich nichts verschlechtert hat. In einer Probe mit künstlichen Kursen waren es 105 von 253 Fällen. Im Abendlauf kommt dazu, dass die Vorlage nur etwa 400 Tage lang ist und ihr Mittelwert deshalb stark schwankt. Ein Alarm ist ein Anlass nachzusehen, kein Beweis.

## Selbst ausprobieren

- In `validierung_starten.py` das `GITTER` auf 20 SMA-Längen erweitern. Wie verändert sich die Hürde beim Deflated Sharpe?
- `KostenModell(spread=0.002)` setzen, das ist etwa ein CFD- oder Krypto-Spread. Überlebt die Strategie das?
- Eine eigene Strategie schreiben, also eine Funktion `(daten, params) -> gewichte` wie `sma_strategie`, und zuerst `pruefe_lookahead` darauf laufen lassen.

## Rückgängig machen

Diese Dateien löschen: `validierung.py`, `vorhersagen.py`, `validierung_starten.py`, `test_validierung.py`, `ANLEITUNG_VALIDIERUNG.md` sowie gegebenenfalls `validierung_bericht.txt`, `holdout_tresor.json`, `vorhersagen*.csv`.
Für `backtest_mit_risiko.py` liegt die alte Version als `backtest_mit_risiko_vorher.py` daneben. Lösche die neue Datei und benenne die alte zurück. Mit den Standard-Einstellungen rechnet die neue Datei exakt wie die alte, sie funktioniert also auch mit dem alten Code. Eine Ausnahme: Mit `ganze_stuecke=False` wird die Grenze „nicht mehr als das Bargeld“ nicht mehr auf ganze Stücke abgerundet.
