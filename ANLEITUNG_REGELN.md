# Regel-Zentrale: alle Regeln anschließen, nur geprüfte handeln

## Was ist neu?

Bisher hat das Paper Trading nur mit einer Regel gehandelt: SMA 200. Alle anderen Bausteine liefen für sich und schrieben nur Berichte.

Jetzt gibt es eine **Regel-Zentrale** (`regeln.py`). Sie sammelt alle Regeln, die Kauf- oder Verkaufssignale geben, in einer Liste:

| Bereich | Regeln | Braucht |
|---|---|---|
| Grundregel | SMA 200 für Gold und US-Aktien | nur Internet (Yahoo) |
| Trend-Korb | eine Trendregel über zehn Märkte als ein Portfolio | nur Internet (Yahoo) |
| Gold-Signale | 21, 22, 24, 25, 26, 27, 30 | nur Internet (Yahoo) |
| Kombination | Gold-Paket: die sieben Gold-Signale als ein Paket | nur Internet (Yahoo) |
| Makro | 31-35 als Makro-Score für Gold | `FRED_API_KEY` |
| Geopolitik | 56 Konflikt-Index für Gold | `geopolitik_daten/gdelt_tage.csv` |
| Alternative Daten | 75, 76, 78, 79 | `EIA_API_KEY`, `FRED_API_KEY`, eigene Trends-Dateien |
| Prognosemodelle | 81-90 als eine Regel für Gold | nur Internet (Yahoo) |

**Nicht angeschlossen:** Nachrichten (41-50), Geopolitik-Lageberichte (51-55, 57-60) und Firmenanalyse (61-68) geben keine Kauf- oder Verkaufssignale. Sie sind Werkzeuge und Berichte.

## Der Ablauf

1. **Prüfen** (etwa einmal im Monat):
   `python regeln_pruefen.py`
   Jede Regel muss fünf Prüfungen bestehen: Walk-Forward, doppelte Kosten, besser als Halten, Timing besser als Zufall, Deflated Sharpe (genau erklärt weiter unten). Das Ergebnis steht in `regeln_freigabe.json` und `regeln_bericht.txt`.
2. **Handeln** (jeden Abend):
   `python paper_trading_mt5.py` (Trockenlauf) oder `python paper_trading_mt5.py --handeln`.
   - Nur **freigegebene** Regeln stimmen ab. Sagt die Mehrheit „investiert“, wird gekauft oder gehalten. Bei Gleichstand wird nicht investiert. Eine Regel sagt „investiert“, wenn ihr Platz mindestens zur Hälfte belegt ist (beim Gold-Paket also ab vier von sieben Signalen). Bis zum 20.11.2026 zählte stattdessen das Mittel der Gewichte. Das passte nicht zu diesem Satz und wurde angeglichen.
   - Gibt es für ein Symbol keine freigegebene Regel, wird dort nichts gekauft und eine eigene offene Position geschlossen.
   - Fehlen aktuelle Daten, passiert lieber nichts: kein Kauf, kein Verkauf, der Stop bleibt. Das gilt seit dem 20.11.2026 auch, wenn eine ganze Datenquelle ausfällt (zum Beispiel kein Internet). Vorher sah das aus wie „keine freigegebene Regel“, und eine offene Position wäre verkauft worden. In der Statuszeile steht dann „Regel konnte nicht geladen werden“ mit dem Namen der Regel.
   - „Aktuelle Daten“ heißt: Der letzte Kurs ist höchstens 5 Tage alt. Das gilt für den Markt, den die Regel handelt, und seit dem 20.11.2026 auch für Kurse, die sie nur liest (zum Beispiel den Dollar bei einem Gold-Signal). Trifft eine Regel an einem Abend keine neue Entscheidung, ist das kein Datenfehler: Ihre letzte Entscheidung gilt weiter, genau wie im Backtest. Die dritte Gegenprüfung hat gefunden, dass der Abendlauf das anders sah. Er nahm den Tag der letzten Entscheidung als Stand der Daten. Eine Regel, die seltener als alle fünf Tage entscheidet, hätte er an den meisten Abenden als veraltet behandelt. Von den 22 Regeln entscheidet mit künstlichen Kursen jede an jedem Tag, der Fehler hätte also erst eine künftige Regel getroffen.
   - Bei einem Kurs, den die Regel nur liest, zählt auch eine **Lücke am Ende** als „nicht aktuell“. Der Lader der Gold-Signale füllt einen fehlenden Nachbarkurs höchstens drei Handelstage lang mit dem letzten bekannten Wert. Fehlen mehr Tage, steht danach „kein Wert“. Die kleine Gegenprüfung am 20.11.2026 hat gezeigt, was dann passierte: Der letzte gefüllte Tag sah frisch aus, das Signal 30 rechnete aus „kein Wert“ ein festes „raus“, und der Abendlauf hätte eine offene Gold-Position verkauft. Jetzt gibt die Regel in diesem Fall keine Stimme ab, und im Protokoll steht „am Ende fehlen Kurse“. Ehrlich dazu: Die Prüfung gilt je Datenpaket. Die sieben Gold-Signale teilen sich ein Paket mit Dollar, Zinsen, Aktien und VIX. Bleibt einer dieser Kurse stehen, schweigen alle sieben, auch die Signale, die ihn gar nicht lesen. Das ist Absicht: lieber eine Stimme zu wenig als eine falsche.
   - Dasselbe gilt, wenn die **Zusatzdaten** einer Regel zu alt sind (Makro-Zahlen, Fracht-Index, Konflikt-Index, Suchdaten). Die Regel gibt an so einem Abend keine Stimme ab, und der Lauf sagt, welche Quelle zu alt ist und wie du sie erneuerst. Mehr dazu im Abschnitt „Zusatzdaten müssen frisch sein“.
   - Alle anderen Regeln rechnen trotzdem mit und landen in `regeln_stimmen.csv` (Schattenbetrieb). So siehst du später, ob eine Regel gut gelegen hätte.

Gehandelt werden kann nur, was ein MT5-Symbol hat: Gold-Regeln (GLD) als `XAUUSD`, US-Aktien-Regeln (SPY) als `US500`. Regeln für Öl, Erdgas, Mais oder Fracht werden geprüft, aber noch nicht gehandelt. Neue Zuordnungen kommen in `MT5_SYMBOL` in `regeln.py`.

## Trend-Korb: eine Regel über viele Märkte

Eine Trendregel auf einem einzelnen Markt hat einen kleinen und sehr unsicheren Vorteil. Der **Trend-Korb** (`trendkorb.py`) verteilt dieselbe einfache Regel auf zehn Märkte und wird als **ein** Portfolio geprüft:

- Zehn große US-Fonds: Aktien (SPY, IWM, EFA, EEM, VNQ), Anleihen (IEF, TLT, LQD), Gold (GLD) und ein Rohstoff-Korb (DBC).
- Jeder Markt hat einen festen Platz von einem Zehntel des Kontos.
- Am ersten Handelstag jedes Monats wird nachgesehen: Liegt der Schlusskurs über dem Durchschnitt der letzten 200 Handelstage, wird der Platz belegt. Sonst bleibt er Cash.
- Es gibt mit Absicht nur diese eine Variante. So gibt es nichts zu optimieren.

Prüfung 3 vergleicht den Korb mit „denselben Korb einfach halten“. So zeigt sich nur, was die Trendregel bringt.

Ansehen, welche Plätze heute belegt wären: `python trendkorb.py`

Ehrlich dazu: Der Korb besteht wahrscheinlich nicht alle fünf Prüfungen. Halten war in den Testjahren sehr stark, und Prüfung 5 verlangt bei rund elf Testjahren einen Sharpe von etwa 1. Gehandelt wird der Korb auch bei einer Freigabe noch nicht, weil bei MT5 für die meisten der zehn Märkte die Symbole fehlen. Eine Korb-Regel gilt erst als handelbar, wenn mindestens 80 % ihrer Märkte ein MT5-Symbol haben. Bis dahin läuft sie im Schattenbetrieb mit.

## Gold-Paket: sieben schwache Signale zusammen

Am 19.11.2026 ist jedes der sieben Gold-Signale einzeln durchgefallen. Das **Gold-Paket** (`kombination.py`) prüft, ob sie zusammen besser sind:

- Alle sieben Signale, jedes mit seinen Standard-Einstellungen. Es wird nichts nach den bekannten Ergebnissen ausgesucht.
- Jedes Signal bekommt ein Siebtel des Platzes. Sind drei von sieben Signalen „drin“, ist das Paket zu drei Siebteln in Gold.
- Im Paper Trading würde das Paket ab einem Gewicht von 0,5 als „investiert“ zählen, also wenn mindestens vier von sieben Signalen drin sind.

Ansehen, welche Signale heute drin wären: `python kombination.py`

Ehrlich dazu: Ein Paket ist höchstens so gut wie seine Teile, plus etwas Ausgleich. Aus sieben Teilen fast ohne Vorteil wird kein starkes Ganzes. Dazu kommt, dass jedes Umschalten eines Signals eine eigene kleine Order mit eigener Gebühr ist.

## Prognosemodell: die Modelle 81 bis 90 als eine Regel

Die Modellkette lief bisher nur als Bericht (`python -m modelle.starten`). Jetzt ist sie eine Regel wie jede andere (`modelle/regel.py`) und muss durch dieselben fünf Prüfungen:

1. Merkmale je Tag: Kurs von Gold, Nachbarmärkte, Marktphasen und die Stellung der sieben Gold-Signale.
2. Zwei Modelle schätzen die Wahrscheinlichkeit, dass Gold in fünf Handelstagen höher steht. Gelernt wird nur aus der Vergangenheit, neu trainiert wird jedes Quartal.
3. Die Wahrscheinlichkeiten werden an früheren Treffern geeicht (Kalibrierung) und zu einer Prognose verbunden (Ensemble).
4. Gehandelt wird nur, wenn die Wahrscheinlichkeit deutlich über 50 % liegt, die Modelle sich einig sind und ähnlich sichere Prognosen früher nachweislich öfter richtig lagen als Raten. Sonst bleibt die Regel in Cash (Enthaltung).

Es gibt genau eine Variante. Im Unterschied zum Bericht wird am Ende kein Modell nach dem Gesamtergebnis ausgesucht, denn das wäre ein Blick in die Zukunft.

Ehrlich dazu: Auf künstlichen Zufallskursen enthält sich die Regel an allen Tagen. So soll es sein. Mit echten Kursen ist deshalb zu erwarten, dass sie selten oder nie handelt und nicht besteht. Die Regel braucht für einen Durchlauf etwa eine halbe Minute. Die Prüfung und der tägliche Lauf dauern dadurch ein paar Minuten länger.

## Erst die Idee, dann der Test (Hypothesen-Buch)

Jede Regel braucht einen Eintrag in `HYPOTHESEN.md`: Welche Idee steckt dahinter, wer verliert dabei das Geld, was würde die Idee widerlegen, und welche Varianten werden getestet. Der Eintrag wird geschrieben, **bevor** die Regel echte Kurse sieht.

- Ohne Eintrag prüft `regeln_pruefen.py` die Regel nicht und meldet „keine Hypothese hinterlegt“.
- Die 15 ersten Regeln haben ihren Eintrag nachträglich bekommen. Im Gesamturteil steht deshalb bei ihnen „Idee vorab: nein“.
- Neue Regel bauen heißt ab jetzt: zuerst den Eintrag schreiben, dann den Code, dann testen.
- Das Programm liest den Eintrag streng. Jedes Pflichtfeld steht genau einmal da, als eigene Zeile, die mit `- **` beginnt. „Idee“ und „Was die Idee widerlegt“ brauchen mindestens 15 Zeichen. In der Zeile „Vor dem ersten Test ...“ zählt nur „ja“ oder „nein“, danach höchstens ein Zusatz in Klammern. Ein Eintrag endet an der nächsten Überschrift. Im Zweifel gilt er als unvollständig, und die Regel wird nicht geprüft.
- Ein Regelname gehört zu einem Eintrag, wenn er gleich der Überschrift ist oder danach genau ein Zusatz in Klammern kommt, zum Beispiel „SMA 200 (GLD)“. In die Klammer gehört nur der Markt. Ob dort wirklich nur der Markt steht, kann das Programm nicht prüfen.

## Die fünf Prüfungen

Alle Prüfungen laufen nur auf den Entwicklungsdaten. Die letzten 20 % der Zeit (der Holdout, also der weggeschlossene Rest) bleiben zu.

| Nr. | Prüfung | Bestanden, wenn |
|---|---|---|
| 1 | Walk-Forward hält | Sharpe im Training mindestens 0,25 **und** in den Testjahren bleibt mindestens die Hälfte davon übrig |
| 2 | Doppelte Kosten | Sharpe bleibt über 0, wenn alle Kosten doppelt so hoch sind |
| 3 | Besser als Halten | Sharpe der Regel in den Testjahren höher als „einfach kaufen und liegen lassen“ |
| 4 | Timing besser als Zufall | weniger als 5 % der zufällig verschobenen Versionen sind gleich gut oder besser |
| 5 | Deflated Sharpe | Ergebnis ist auch dann noch auffällig, wenn man alle getesteten Varianten mitzählt |

Sharpe ist die Rendite geteilt durch die Schwankung, auf ein Jahr gerechnet. Walk-Forward heißt: auf einigen Jahren den besten Parameter suchen (Training), im Jahr danach unverändert testen, dann ein Jahr weiterrücken.

### Davor: kein Blick in die Zukunft, auch nicht beim Bauen der Merkmale

Vor den fünf Prüfungen kommt der Blick-in-die-Zukunft-Check. Er schneidet die Kurse an zufälligen Tagen ab und schaut, ob die Regel für diesen Tag dasselbe sagt wie mit allen Kursen. Sagt sie etwas anderes, hat sie Daten von später benutzt und ist sofort raus.

Die zweite Gegenprüfung hat am 20.11.2026 zwei Schwächen dieses Checks gefunden, beide sind behoben:

- **Jede Variante wird geprüft.** Früher lief der Check nur mit den Standard-Einstellungen einer Regel. Der Walk-Forward probiert aber alle Varianten aus und nimmt die beste. Hätte nur eine andere Variante in die Zukunft geschaut, wäre genau sie gewählt und freigegeben worden. Jetzt muss jede Variante den Check bestehen.
- **200 Tage statt 15.** Der Check ist eine Stichprobe. Ein Fehler, der das Ergebnis nur an wenigen Tagen ändert, rutscht bei 15 Tagen oft durch. Im Versuch wurde ein typischer Fehler (Wochenwerte, die auf die Tage davor zurückgelegt werden) bei 15 Tagen in etwa jedem vierten Lauf übersehen, bei 200 Tagen nie. Jetzt sind es 200 Tage je Variante, bei den rechenintensiven Regeln aus den alternativen Daten 80 und beim Prognosemodell 4, weil dort jeder Tag die ganze Modellkette neu rechnet. Darunter sind immer ganze Handelswochen am Stück, weil manche Fehler nur an bestimmten Wochentagen sichtbar sind. Jeden Tag werden andere Tage gezogen. Im Bericht steht, wie viele Tage verglichen wurden.

Die dritte Gegenprüfung hat am selben Tag einen Rückschritt gefunden. Die Reparatur der Lücken (weiter unten, „Lücken in den Gewichten heißen überall halten“) hatte ihn für einige Stunden eingebaut: Der Check verglich nur noch, was an einem Tag **gilt**, also die letzte Entscheidung. Eine Regel, die ihr Signal einen Tag zu früh kennt, fiel damit nur noch an Tagen auf, an denen das Signal gerade wechselt. Bei einer trägen Regel sind das wenige Tage im Jahr, und die Stichprobe konnte sie alle verfehlen.

- **Verglichen wird jetzt beides.** Zuerst der rohe Wert des Tages: Steht mit allen Kursen eine Zahl da und mit den gekürzten Kursen eine Lücke (oder umgekehrt), ist das eine Abweichung. Danach das, was an dem Tag gilt. So fällt ein vorgezogenes Signal wieder an jedem geprüften Tag auf, und eine Regel mit langen Pausen wird trotzdem richtig geprüft. Mit künstlichen Kursen bestehen alle 22 Regeln den strengeren Check ohne Fehlalarm.

Ehrlich dazu: Es bleibt eine Stichprobe. Ein Fehler, der nur an einem von 500 Tagen wirkt, kann auch bei 200 Tagen durchrutschen. Beim Prognosemodell ist der Check mit 4 Tagen schwach, das ist der Preis für die lange Rechenzeit.

Eine unabhängige Gegenprüfung hat am 20.11.2026 eine Lücke gefunden: Zwei Regeln rechnen ihr Merkmal nicht aus den Kursen, sondern bauen es **vorher** aus anderen Rohdaten. Das sind der Makro-Score (aus Wirtschaftszahlen) und der Konflikt-Index (aus Nachrichten). Das fertige Merkmal steckt dann schon in der Regel. Kurse abschneiden ändert daran nichts, der Check hätte also immer „OK“ gesagt, auch bei einem Fehler im Bau. Bei den heutigen Merkmalen wurde kein solcher Fehler gefunden. Es fehlte die Absicherung.

Jetzt gibt es dafür den **Bau-Check**: Das Merkmal wird für einige Tage noch einmal gebaut, aber nur aus den Rohdaten, die es an dem Abend schon gab. Kommt etwas anderes heraus als im fertigen Merkmal, fällt die Regel durch. Bringt eine Regel fertig gerechnete Daten mit und hat keinen Bau-Check, wird sie gar nicht erst geprüft. Im Bericht steht dann „nicht geprueft: Bau-Check fehlt“.

Ehrlich dazu: Der Bau-Check findet Rechenfehler mit Tagen. Er findet nicht, wenn eine Zahl am selben Tag erst nach Börsenschluss veröffentlicht wurde und trotzdem für diesen Tag zählt. Dafür gibt es bei den Makrodaten die Uhrzeiten der Veröffentlichung (siehe `ANLEITUNG_MAKRO.md`).

**Der Melder dafür ist seit dem 20.11.2026 strenger.** Ob eine Regel fertige Daten mitbringt, entscheidet ein kleiner Melder im Programm. Die zweite Gegenprüfung hat gezeigt, dass er zu wenig kannte: nur Tabellen und lange Zahlenreihen. Dasselbe Merkmal in anderer Verpackung kam durch, zum Beispiel als Liste von Tagen, als Wörterbuch (Datum und Zahl), in einem Objekt oder als gelerntes Modell. In der Gegenprüfung wurde eine Regel mit einer vorab gebauten Liste von Tagen, die den Kurs der nächsten Tage kannte, im ganzen Lauf mit 5 von 5 freigegeben. Ich habe das nachgestellt: Der alte Melder sagte nichts, der Check davor sagte „OK“.

Jetzt fragt der Melder umgekehrt. Er sucht nicht mehr nach bekannten Sorten von Daten. Er fragt: Ist das, was die Regel mitbringt, sicher nur eine Einstellung?

- **Das geht durch:** einzelne Zahlen, Texte und Tage und kurze Listen davon. Kurz heißt: bis 20 Zahlen, bis 20 Ja/Nein-Werte, bis 3 Tage und bis 250 Texte (zum Beispiel Ticker).
- **Das wird gemeldet:** Tabellen, längere Reihen von Zahlen, von Ja/Nein-Werten oder von Texten, Listen von Tagen (auch wenn die Tage als Text geschrieben sind), lange Texte über 1000 Zeichen, Objekte aus Bibliotheken (zum Beispiel ein gelerntes Modell), Zwischenspeicher und Erzeuger (ein Stück Programm, das Werte nach und nach liefert).
- **Er schaut weiter als bisher.** Er sieht auch in die Variablen der Datei, die eine Regel benutzt, und folgt dabei den eigenen Hilfsfunktionen, auch in Dateien in Unterordnern.
- **Er fragt erst nach dem Check,** also nachdem die Regel gerechnet hat. Dann sieht er auch, was sie sich beim Rechnen gemerkt hat.
- **Dateien zählen auch.** Liest eine Regel beim Rechnen eine Datei (zum Beispiel eine CSV-Datei mit einem fertigen Merkmal), wird das bemerkt und genauso behandelt. Bemerkt wird, was die Regel selbst öffnet oder über die üblichen Leser liest: pandas, numpy, json, pickle, csv, joblib, scipy und SQLite-Datenbanken.

Eine gemeldete Regel wird nicht geprüft, bis sie einen Bau-Check hat. Im Bericht steht die Fundstelle, zum Beispiel: `Strategie > Variable 'mitgebracht': set mit 300 Eintraegen, darin 300 Zeitpunkte (mehr als 3: Eine Liste von Tagen ist keine Einstellung)`.

**Die kleine Kontrolle am Abend des 20.11.2026 hat am Melder noch einmal Lücken gefunden.** Ich habe jede nachgestellt, alle sind zu:

- **Ja/Nein-Werte und Texte zählten gar nicht.** Ein Signal je Tag als Liste von 3000 Mal „ja“ oder „nein“ galt als Einstellung, genauso eine Liste von Wörtern wie „kaufen“ und „raus“. Jetzt gelten die Grenzen von oben.
- **Tage wurden nur in einer Schreibweise erkannt** (2020-03-09). Dieselbe Liste als 09.03.2020 oder „9. März 2020“ zählte als Text. Jetzt erkennt der Melder die üblichen deutschen und englischen Schreibweisen, auch Quartale (2020Q1) und Wochen (2020-W11).
- **Eine vorab geholte Methode verdeckte ihr Objekt.** Schreibt jemand `nachschlagen = merkmal.get`, sah der Melder nur „eine Funktion von Python“ und nicht das Wörterbuch dahinter. Jetzt schaut er auf das Objekt, an dem die Methode hängt.
- **Ein Merkmal in einer Datei im Unterordner blieb unsichtbar,** ebenso eines, das erst in der Funktion importiert wird.
- **Der Beobachter für Dateien sah nur einen Weg.** `np.loadtxt`, `np.genfromtxt`, `np.memmap`, `os.open` und `joblib.load` gingen an ihm vorbei. Jetzt hängt er an einer Stelle von Python, an der jedes Öffnen einer Datei vorbeikommt.
- **Ein langer Text in einer Liste oder einem Wörterbuch** wurde nicht angeschaut (eine eingepackte Tabelle). Das habe ich beim Nachprüfen selbst gefunden.

Alle Beispiele aus der Kontrolle werden jetzt gemeldet. Bei den 22 Regeln gibt es mit künstlichen Kursen weiter keinen Fehlalarm: Gemeldet werden nur die beiden Regeln, die einen Bau-Check haben.

**Zwischenspeicher:** Manche Regeln rechnen lange und merken sich deshalb ihr Ergebnis. Das ist nur mit `validierung.Gedaechtnis` erlaubt. Es merkt sich ein Ergebnis je Datenstand, also je genauem Inhalt der Kurse. Kürzt der Check die Kurse, ist das ein anderer Datenstand, und es wird neu gerechnet. Ein selbst gebauter Zwischenspeicher kann nach etwas anderem sortiert sein, zum Beispiel nur nach dem Ticker. Dann bekäme der Check für gekürzte Kurse das Ergebnis aus allen Kursen und sähe keinen Unterschied. Das Prognosemodell (81 bis 90) benutzt jetzt dieses Gedächtnis.

Auch am Gedächtnis hat die kleine Kontrolle zwei Fehler gefunden, beide sind behoben. Erstens: Der Schlüssel für die Einstellungen kam aus ihrem gedruckten Text, und den kürzt Python bei langen Reihen mit Punkten ab. Zwei lange Reihen, die sich nur in der Mitte unterschieden, bekamen dasselbe Ergebnis. Jetzt wird der Schlüssel aus dem ganzen Inhalt gerechnet. Zweitens: Zurück kam das gemerkte Ergebnis selbst. Änderte eine Regel es danach, war auch das Gemerkte geändert. Jetzt kommt immer eine Kopie zurück.

Ehrlich dazu, was der Melder nicht sieht:

- Ein kleines gelerntes Modell aus wenigen Zahlen. Fünf gelernte Zahlen sehen genauso aus wie fünf Gewichte, die jemand eingestellt hat. Das gilt auch für zwei gelernte Zahlen je Markt.
- Kurze Reihen unter den Grenzen. Ein Monatssignal über 20 Jahre sind 240 Wörter, das ginge als Text durch.
- Was eine Regel erst beim Rechnen aus dem Internet oder aus einer anderen Datenbank als SQLite holt. Auch Dateien, die an Python vorbei gelesen werden (parquet über pyarrow, HDF5), sieht der Beobachter nicht.
- Ein fertig gerechnetes Merkmal, das als eigene Tabelle in `daten` liegt (siehe die Faustregel unten).
- Was jemand mit Absicht versteckt. Das Netz ist für Versehen gebaut.

Einen Fehlalarm kann es auch geben: Der Melder unterscheidet nicht zwischen `x.index` und einer Variablen, die in derselben Datei `index` heißt. Trägt so eine Variable Daten, meldet er sie, auch wenn die Regel sie gar nicht benutzt. Die Fundstelle nennt dann den Namen der Variablen.

**Die Faustregel für neue Regeln:** In `daten` gehören **Rohdaten**, also Zahlen so, wie sie veröffentlicht wurden. Gerechnet wird in der Regel selbst. Dann kürzt der Check die Rohdaten, die Regel rechnet neu, und ein Fehler fällt auf.

Ein schon fertig gerechnetes Merkmal gehört **nicht** als Tabelle in `daten`. Die frühere Fassung dieser Faustregel („alles, was sich mit der Zeit ändert, gehört in `daten`“) war an dieser Stelle falsch, das hat die kleine Kontrolle gefunden. Der Check schneidet so eine Tabelle nur am Stichtag ab, er baut sie nicht nach. Der Wert für den Tag bleibt derselbe, auch wenn er beim Bauen die Zukunft gesehen hat (um einen Tag verschoben, über die ganze Historie normiert). Ich habe es nachgestellt: Eine Regel mit einem Merkmal, das die nächsten drei Tage kannte, lief als Tabelle in `daten` durch alle Schritte, mit künstlichen Kursen und einem Sharpe von 4,63 in den Testjahren. Wer ein fertiges Merkmal braucht, gibt der Regel einen Bau-Check.

Erkennen kann das Programm diesen Fall nicht. Es sagt aber seit dem 20.11.2026 zwei Dinge dazu:

- Unter Schritt 11 steht ein **Hinweis**, wenn eine Regel neben Kursen noch andere Tabellen liest, mit deren Namen. Bei den Regeln aus den alternativen Daten (Öl-Lager, Wetter, Fracht, Suchinteresse) ist das so gewollt: Dort liegen Rohdaten, und die Regel rechnet selbst.
- Unter Schritt 15 steht eine **Warnung**, wenn der Sharpe in den Testjahren über 3 liegt. So ein Wert ist bei Regeln auf Tageskursen fast immer ein Fehler und kein Fund. Die Warnung ändert das Urteil nicht. Sie heißt: erst die Daten und ihren Bau prüfen, dann dem Ergebnis glauben.

### Prüfung 1 wurde am 20.11.2026 repariert

Vorher wurde gerechnet: Mittel der Sharpes der einzelnen Testjahre geteilt durch das Mittel der Trainings-Sharpes, bestanden ab 0,5. Das hatte zwei Fehler:

- War der Trainings-Sharpe fast null, wurde durch fast null geteilt. Dann kamen Werte wie 5,16 heraus, obwohl die Regel schon im Training nichts konnte.
- Regeln, die selten investiert sind, haben in vielen Testjahren den Sharpe 0 und in einzelnen Jahren riesige Werte. Das Mittel solcher Jahreswerte sagt wenig.

Jetzt zählt: Der Trainings-Sharpe muss mindestens 0,25 sein. Und der Sharpe über **alle Testjahre am Stück** muss mindestens halb so hoch sein wie der Trainings-Sharpe. Im Bericht steht dazu ein Satz, zum Beispiel „hält: 70 % des Trainings-Sharpe bleiben übrig“ oder „im Training kein nennenswerter Vorteil“.

Ehrlich dazu: Die neue Rechnung wurde festgelegt, bevor die neuen Werte der 15 Regeln bekannt waren. Sie kann einzelne Punkte in beide Richtungen verschieben. In einer Simulation mit 2000 künstlichen Regeln je Fall lässt sie weniger Zufallsregeln durch (5,5 % statt 15,4 % bei einer Regel ohne Parameter-Auswahl) und erkennt echte Vorteile öfter (66,6 % statt 57,3 % bei wahrem Sharpe 0,5 und sechs Varianten). Sie ist nicht in jedem Fall strenger: Bei neun Varianten kommen etwas mehr Zufallsregeln durch (7,0 % statt 5,2 %), bei Regeln, die nur an 1 % der Tage investiert sind, ebenfalls (6,2 % statt 1,6 %). Gegen solche Zufallstreffer gibt es die Prüfungen 4 und 5.

### Prüfung 2 und 4 messen seit dem 20.11.2026 dasselbe wie der Handel

Eine unabhängige Gegenprüfung hat einen Widerspruch gefunden: Prüfung 2 (doppelte Kosten) und Prüfung 4 (Timing) haben mit dem **Standard-Parameter** über die ganze Zeit gerechnet. Gehandelt wird eine freigegebene Regel aber mit dem Parameter, den der Walk-Forward **zuletzt gewählt** hat. Die gehandelte Variante war also durch zwei der fünf Prüfungen nie gelaufen.

Jetzt messen alle fünf Prüfungen dieselbe Spur: die Testjahre des Walk-Forward, in jedem Jahr mit dem Parameter, der im Training davor am besten war. So ungefähr würde die Regel auch gehandelt (wie alt die gewählte Einstellung dabei ist, steht weiter unten). Wechselt der Parameter zwischen zwei Jahren, zählen die Kosten für diesen Wechsel mit.

Ehrlich dazu: Auch diese Änderung kann Punkte einzelner Regeln in beide Richtungen verschieben. An den Freigaben vom 19.11.2026 sollte sie nichts ändern, weil alle 15 Regeln deutlich an Prüfung 5 gescheitert sind und Prüfung 5 dadurch nicht leichter geworden ist. Sicher weiß man das erst nach dem nächsten Gesamt-Lauf. Bei Regeln ohne Stellschraube (Trend-Korb, Gold-Paket, Prognosemodell) ändert sich nur der Zeitraum: gemessen werden die Testjahre statt der ganzen Entwicklungszeit.

**Lücken in den Gewichten heißen überall „halten“.** Eine Regel sagt für jeden Tag, wie viel vom Konto in einem Markt stecken soll. Fehlt diese Zahl an einem Tag (im Programm steht dann NaN, „keine Zahl“), gilt seit dem 20.11.2026 überall dasselbe: keine neue Entscheidung, die letzte gilt weiter. Vor der ersten Entscheidung wird nichts gekauft. Wer verkaufen will, schreibt 0.

Die zweite Gegenprüfung hat gefunden, dass das vorher nicht einheitlich war. Die Simulation hat an einem Tag mit Lücke verkauft. Die Spur für Prüfung 2 und 4 und der Abendlauf haben gehalten. Bei einer Regel mit Lücken haben Prüfung 2 und 4 deshalb etwas anderes gemessen als Prüfung 1, 3 und 5. In meinem Test mit einer solchen Regel und künstlichen Kursen waren es andere Renditen an 270 von 1004 Tagen. Der Blick-in-die-Zukunft-Check vergleicht den rohen Wert des Tages und zusätzlich das, was an dem Tag wirklich gilt (siehe oben).

Ehrlich dazu: Von den 22 Regeln liefert mit künstlichen Kursen und Standard-Einstellungen keine einzige eine Lücke. Der Fehler hätte erst eine künftige Regel getroffen. Liefert eine Regel mit echten Kursen doch Lücken, rechnet sie jetzt anders als im letzten Lauf. Ihr alter Stand bleibt dann als eigener Versuch im Versuchsbuch.

**Tage ohne Kurs.** Die dritte Gegenprüfung hat einen verwandten Randfall gefunden. Stehen die Gewichte einer Regel auf einem Kalender mit mehr Tagen, als ihr Markt hat (ein Feiertag des Marktes, eine Datenlücke bei einem von mehreren Märkten), dann ging in der Simulation die Kursbewegung über so eine Lücke verloren: Sie zählte als 0. Außerdem vergaß die Spur für Prüfung 2 und 4 Entscheidungen, die an einem solchen Tag fielen. In meinem Nachbau mit künstlichen Kursen (der Markt hat an 4 % der Werktage zu) unterschieden sich dadurch die Renditen an 21 bis 40 von 1004 Tagen.

Jetzt gilt: Ohne Kurs wird nicht gehandelt. Die Order wartet bis zum nächsten Tag mit Kurs, und die Bewegung über die Lücke zählt an diesem Tag mit. Für die 22 Regeln ändert sich mit künstlichen Kursen nichts: Alle 86 Einstellungen ergeben auf den Entwicklungsdaten Zahl für Zahl dieselben Renditen wie vorher. Mit echten Kursen kann der Trend-Korb betroffen sein, wenn Yahoo für einen der zehn Märkte einen Tag nicht liefert. Er rechnet dann genauer als vorher, und sein alter Stand bleibt als eigener Versuch im Versuchsbuch.

Die kleine Gegenprüfung am 20.11.2026 hat dazu zwei weitere Randfälle gefunden. Ich habe beide nachgestellt und behoben:

- **Eine Zeile mit nur einem der beiden Kurse.** Fehlte an einem Tag nur der Eröffnungskurs, ging die Bewegung dieses Tages verloren. Fehlte nur der Schlusskurs, zählte die Bewegung über Nacht doppelt. Jetzt zählt ein Tag nur dann als Tag mit Kurs, wenn Eröffnung und Schluss beide da sind. Sonst gilt für ihn dasselbe wie für einen Tag ganz ohne Kurs.
- **Handel zum Schlusskurs.** Die Simulation kennt eine vereinfachte Rechenart, bei der zum Schlusskurs des Entscheidungstags gehandelt wird. Fiel dort eine Entscheidung auf einen Tag ohne Kurs, verdiente sie schon die Bewegung seit dem letzten Schlusskurs, also Kurse von vor der Entscheidung. Jetzt wartet auch hier die Order auf den nächsten Schlusskurs. Die fünf Prüfungen und der Abendlauf benutzen diese Rechenart nicht. Sie handeln zur Eröffnung des nächsten Tages.

Auch hier ändert sich für die 22 Regeln mit künstlichen Kursen nichts: Alle 86 Einstellungen ergeben in beiden Rechenarten Zahl für Zahl dasselbe wie vorher. In den künstlichen Kursen kommt allerdings auch keine Zeile mit nur einem Kurs vor. Ob Yahoo solche Zeilen liefert, weiß ich nicht.

### Wie viele Jahre gelernt und getestet wird

Der Walk-Forward lernt auf 2, 3 oder 4 Jahren und testet dann ein Jahr. Wie viele Lernjahre es sind, hängt davon ab, wie viele Jahre einer Regel nach ihrem Vorlauf bleiben. Der Vorlauf sind die ersten Tage, in denen zum Beispiel ein Durchschnitt über 200 Tage noch gar nicht rechnen kann.

| Nutzbare Jahre | Lernjahre | Testjahre |
|---|---|---|
| 3 bis unter 6 | 2 | 1 bis 3 |
| 6 bis unter 8 | 3 | 3 bis 4 |
| ab 8 | 4 | 4 und mehr |

Zusätzlich braucht jede Regel mindestens 4 Jahre Entwicklungsdaten insgesamt, den Vorlauf mitgezählt. Bei einem kurzen Vorlauf reichen 3 nutzbare Jahre also noch nicht.

Im Bericht steht bei Prüfung 1, wie viele Testjahre es geworden sind. Bei weniger als 3 Testjahren steht eine Warnung dabei, denn dann stützen sich alle fünf Prüfungen auf sehr wenige Tage.

Bis zum 20.11.2026 sprang das Lernen bei 7 Jahren Daten von 2 auf 4 Jahre. Die zweite Gegenprüfung hat gezeigt: Ein einziger Tag mehr Daten machte so aus drei Testjahren eines (1763 gegen 1764 Tage Entwicklungsdaten). Weil jeden Tag ein Tag dazukommt, wäre eine Regel von einem Lauf zum nächsten plötzlich auf einer viel kürzeren Strecke gemessen worden. Jetzt wird die Zahl der Testjahre nie kleiner, wenn Daten dazukommen.

Ehrlich dazu: Das ändert, wie Regeln mit kurzer Geschichte geprüft werden, und zwar in beide Richtungen. Ihre Punkte können sich dadurch verschieben.

- Regeln mit 7 bis etwa 9 Jahren Entwicklungsdaten lernen auf weniger Jahren und haben dafür mehr Testjahre. Mit künstlichen Kursen betrifft das eine der 22 Regeln (Trockenfracht mit BDRY: 3 Lernjahre und 3 Testjahre statt 4 und 2).
- Regeln mit einem Vorlauf unter 252 Tagen und knapp unter 7 Jahren Entwicklungsdaten lernen jetzt auf 3 statt 2 Jahren und haben **ein Testjahr weniger**. Bei 120 Tagen Vorlauf (alternative Daten, Konflikt-Index) sind das 1632 bis 1763 Tage Entwicklungsdaten. Die dritte Gegenprüfung hat darauf hingewiesen. Nach meiner Rechnung mit dem Börsenstart von BDRY (März 2018) liegt die Trockenfracht mit echten Kursen in diesem Bereich: 3 Testjahre statt 4. Nachmessen konnte ich das nicht, weil in der Cloud keine echten Kurse verfügbar sind. Der nächste Gesamt-Lauf zeigt es im Bericht.
- Regeln mit langer Geschichte lernen weiter auf 4 Jahren, für sie ändert sich nichts.

### Wie alt die gewählte Einstellung ist

Die fünf Prüfungen messen: in jedem Testjahr die Einstellung, die in den Lernjahren direkt davor am besten war. Gehandelt wird eine freigegebene Regel mit der Einstellung des **letzten** Testjahres. Sie bleibt fest bis zum nächsten Gesamt-Lauf.

Ehrlich dazu: Diese Wahl ist alt. Sie stützt sich auf Lernjahre, die ein bis zwei Jahre vor dem Ende der Entwicklungsdaten aufhören. Danach kommt noch der Holdout, also die letzten 20 % der Zeit. Bei 20 Jahren Kursen sind das rund 4 Jahre. Zusammen ist die Wahl dann etwa 5 bis 6 Jahre alt. In meinem Test mit 40 künstlichen Kursreihen (SMA über 150, 200 oder 250 Tage) hätte der Walk-Forward am Ende der Entwicklungsdaten in 22 Fällen eine andere Einstellung gewählt als die in der Freigabe. Bei Zufallskursen ist das zu erwarten, weil dort keine Einstellung wirklich besser ist. Es zeigt aber: Der Satz „genau so wird gehandelt“ stimmt nur ungefähr.

Ganz vermeiden lässt sich das nicht, solange der Holdout zu bleibt. Wer die Einstellung mit den neuesten Jahren wählt, hat dafür in den Holdout geschaut, und die Schlussprüfung wäre nicht mehr blind.

### Prüfung 4 zieht seit dem 20.11.2026 jede Verschiebung

Prüfung 4 verschiebt die Kauf- und Verkaufstage der Regel zufällig und schaut, wie oft die verschobene Version gleich gut oder besser ist. Bisher wurde nur um 10 % bis 90 % der Länge verschoben. Die zweite Gegenprüfung hat gezeigt, dass das ein Fehler war: Versionen, die nur ein paar Tage früher oder später handeln, sind der echten Regel am ähnlichsten und oft gleich gut. Ohne sie sah die echte Regel zu oft wie ein Ausreißer aus.

Gemessen mit Zufallskursen und Signalen, die mit den Kursen nichts zu tun haben (je 4000 Wiederholungen): Bei lange gehaltenen Signalen meldete die alte Prüfung in 8 bis 10 % der Fälle „besser als Zufall“, erlaubt sind 5 %. Mit allen Verschiebungen sind es 4,0 bis 4,8 %. Bei kurz gehaltenen Signalen war der Fehler klein (5,7 bis 5,9 %).

Ehrlich dazu: Die Änderung macht Prüfung 4 strenger, nicht leichter. Betroffen sind vor allem träge Regeln mit wenigen Testjahren (Makro-Score, Fracht, Wetter, Konflikt-Index). Sehr lange Kursreihen (10 Testjahre) wurden dabei nicht gemessen.

### Das Versuchsbuch (für Prüfung 5)

Wer viele Varianten ausprobiert, findet immer eine, die gut aussieht, auch bei reinem Zufall. Prüfung 5 verlangt deshalb umso mehr, je mehr Varianten getestet wurden. Damit dabei nichts vergessen wird, gibt es das **Versuchsbuch** (`versuchsbuch.json`, liegt nur auf deinem Rechner):

- Jede Variante, die je mit echten Kursen gerechnet wurde, wird eingetragen und zählt für immer mit. Das gilt auch für Regeln, die es später nicht mehr gibt.
- Die Datei bitte nie löschen. Daneben liegt immer eine Sicherung (`versuchsbuch_sicherung.json`). Beim Start werden immer beide gelesen und zusammengeführt: Was in einer der beiden steht, bleibt im Buch. Fehlt das Buch oder ist es beschädigt, nimmt das Programm die Sicherung und sagt das im Bericht.
- Daneben liegt ein kleines **Gedächtnis** (`pruefung5_stand.json`). Es merkt sich, welche Varianten je im Buch standen und wie hoch die Hürde von Prüfung 5 schon einmal war. Jeder Lauf mit echten Kursen schreibt es fort, auch ein Teil-Lauf. Auch diese Datei bitte nie löschen.
- **Fehlen Versuche, wird nichts freigegeben.** Sind Buch und Sicherung weg, kennt das Gedächtnis noch die Namen der fehlenden Varianten. Die Sperre gilt in jedem Lauf, bis genau diese Varianten wieder im Buch stehen. Im Bericht steht dazu eine Warnung mit den zwei Auswegen:
  1. Eine Kopie von `versuchsbuch.json` zurückspielen.
  2. Bewusst neu beginnen: `pruefung5_stand.json` umbenennen (nicht löschen). Die Freigabe-Liste `regeln_freigabe.json` dabei **nicht** löschen, denn ohne sie verkauft der Abendlauf offene Positionen. Nach einem Neuanfang ist Prüfung 5 zu leicht, weil die fehlenden Versuche vergessen sind. Das bitte aufschreiben.
- Ist das Buch beschädigt und die Sicherung auch beschädigt oder weg, bricht das Programm ab, bevor es etwas prüft oder speichert. Die Meldung nennt beide Dateien und sagt, was zu tun ist.
- **Die Hürde kann nur steigen.** Die Streuung der Sharpes wird auf drei Arten gemessen und die größte zählt: über alle Varianten, nur über Varianten, die je investiert waren, und zwischen den Regeln. So können weder viele nie investierte Varianten noch ein großes Gitter fast gleicher Varianten die Hürde senken. Zusätzlich rechnet Prüfung 5 nie mit weniger als ihrem bisherigen Höchstwert. Liegt die Hürde aus dem Buch von heute darunter, steht das als Hinweis im Bericht.
- **Ein Umbau zählt als neuer Versuch.** Zu jeder Variante stehen auch ihre Ergebnisse je Kalenderjahr im Buch. Rechnet dieselbe Variante (gleicher Name, gleiche Einstellung) in vergangenen Jahren plötzlich deutlich anders, wurde die Regel umgebaut: anderer Code, andere Daten oder ein anderer Markt. Dann bleibt der alte Stand als eigener Versuch im Buch (mit dem Zusatz „Stand 1“), und der neue kommt dazu. Der Bericht nennt die betroffenen Varianten.
- Ein **Teil-Lauf** (`--nur ...`) ist nur zum Anschauen. Er schreibt `regeln_bericht_teil.txt` und trägt seine Varianten ins Versuchsbuch ein, ändert aber die Freigabe-Liste nicht. Freigaben vergibt und entzieht nur der Gesamt-Lauf `python regeln_pruefen.py`.

Die zweite Gegenprüfung hat am 20.11.2026 fünf Lücken im Versuchsbuch gefunden, alle sind behoben:

- **Die Hürde konnte doch sinken.** Kamen neue Regeln mit mittelmäßigem Sharpe dazu, wurden alle drei Streuungen kleiner und die Hürde fiel. In einem Nachbau mit ausgedachten Zahlen fiel sie durch zwölf solche Varianten von 1,01 auf 0,80. In der Anleitung stand bis dahin das Gegenteil. Jetzt gilt der Höchstwert.
- **Ein Umbau unter gleichem Namen überschrieb den alten Eintrag.** Wer eine Regel so lange umbaut, bis sie gut aussieht, hatte danach nur einen Versuch im Buch statt vieler. Jetzt bleibt jeder alte Stand stehen.
- **Die Sperre zählte nur die Anzahl.** Nach einem gelöschten Buch reichte es, genug andere Varianten zu rechnen, bis die alte Zahl wieder erreicht war. Jetzt müssen genau die fehlenden Varianten zurück sein.
- **Eine alte Kopie des Buchs überschrieb die Sicherung.** Wer ein älteres Buch zurückspielte, verlor die neueren Einträge in beiden Dateien. Jetzt werden Buch und Sicherung immer zusammengeführt.
- **Buch und Sicherung beide beschädigt:** Die Meldung nannte nur eine Datei, und ihr Rat führte in dieselbe Meldung zurück. Jetzt nennt sie beide Dateien und den Weg heraus.

Ehrlich dazu, was das Versuchsbuch **nicht** sehen kann:

- Versuche außerhalb von `regeln_pruefen.py`. Wer eine Idee mit einem anderen Programm oder von Hand an echten Kursen ausprobiert und nur die beste Fassung als Regel einbaut, hat Versuche gemacht, die nirgends stehen. Dagegen hilft nur die Regel aus dem Hypothesen-Buch: erst aufschreiben, dann testen.
- Einen sehr kleinen Umbau. „Deutlich anders“ heißt: Mindestens zwei und mehr als ein Fünftel der gemeinsamen vergangenen Jahre weichen um mehr als einen Prozentpunkt ab. Ändert ein Umbau nur ein einziges Jahr, fällt er nicht auf. Verglichen wird immer mit dem zuerst gemerkten Wert eines Jahres, viele kleine Schritte summieren sich also und fallen irgendwann auf.
- Werden Buch, Sicherung und Gedächtnis alle drei gelöscht, beginnt die Zählung bei null. Dasselbe gilt auf einem neuen Rechner, wenn die Dateien nicht mitgenommen werden. Das Programm sagt es dann im Bericht, sperrt aber nichts: Liegt die Freigabe-Liste noch da, steht dort ein Hinweis, und der bisherige Höchstwert der Hürde bleibt erhalten, weil er auch in der Liste steht. Fehlt auch die Liste, steht dort die Warnung, dass es in diesem Ordner noch keinen Gesamt-Lauf gab.

Im Gesamturteil steht je Regel, welche Prüfungen bestanden sind. Die Spalte „noetig fuer 5“ zeigt, wie hoch der Sharpe in den Testjahren für Prüfung 5 hätte sein müssen. So siehst du, wie weit eine Regel davon entfernt ist.

## Die Zeit arbeiten lassen: Schattenbetrieb auswerten

Alle Rückrechnungen haben eine Schwäche: Die Vergangenheit war beim Bauen der Regeln schon bekannt. Wirklich neue Tage gibt es nur in der Zukunft. Deshalb schreibt der tägliche Lauf `python paper_trading_mt5.py --handeln` in `regeln_stimmen.csv` mit, was **jede** Regel an diesem Abend gesagt hat, auch die nicht freigegebenen.

`python schatten_auswerten.py` rechnet daraus nach, wie jede Regel seit Beginn des Mitschreibens gelaufen wäre, neben „die Märkte der Regel einfach halten“. Das Ergebnis steht auch in `schatten_bericht.txt`.

- Das Programm entscheidet nichts und ändert keine Freigabe.
- Ein paar Wochen sagen nichts. Nach einem Vierteljahr liegt die Unsicherheit des Sharpe bei etwa plus/minus 4. Die Tabelle zeigt die Unsicherheit immer mit an.
- Brauchbar wird die Auswertung frühestens nach einem Jahr. Bis dahin bitte keine Regel wegen dieser Tabelle ändern.
- Voraussetzung: Der tägliche Lauf muss wirklich jeden Handelstag laufen. Ohne ihn entsteht `regeln_stimmen.csv` nicht.
- Gezählt werden nur Tage, die durch Einträge gedeckt sind. Schreibt eine Regel nicht mehr mit (umbenannt, entfernt, Datenquelle dauerhaft weg), endet ihre Auswertung am letzten Eintrag, und in der Spalte „Hinweis“ steht „seit TT.MM.JJJJ kein Eintrag mehr“. Bei einer Korb-Regel gilt das schon, wenn nur einer ihrer Märkte verstummt. Bis zum 20.11.2026 lief die letzte Stimme endlos weiter und sah aus wie ein Ergebnis der Regel.
- Die Warnung „zu kurz“ am Ende richtet sich nach den Regeln, die noch mitschreiben. Schreibt gar keine Regel mehr mit, steht dort die Frage, ob der tägliche Lauf noch läuft.
- Die Unsicherheit war bis zum 20.11.2026 falsch gerechnet: Bei einem großen gemessenen Sharpe war der Bereich bis zu dreimal zu breit. Jetzt stimmt die Formel mit einer Simulation überein. Sie nimmt an, dass die Tage voneinander unabhängig sind. Bei echten Kursen ist der Bereich eher noch etwas breiter.
- `regeln_stimmen.csv` bitte in Excel nur ansehen, nie speichern (siehe `ANLEITUNG_PAPER_TRADING.md`). Zeilen, die das Programm nicht sicher lesen kann, lässt es weg und nennt ihre Zahl oben im Bericht. Es rät nie.
- Eine Stimme zählt frühestens ab dem Tag, an dem der Lauf sie geschrieben hat (Spalte `lauf`), nicht schon ab dem Tag ihrer Daten (Spalte `datum`). Bis zum 21.11.2026 zählte nur das Datum. Hatte der Lauf am Abend erst die Kerze von gestern, oder wurde ein Lauf nachgeholt, handelte die Auswertung an Tagen, an denen es die Stimme noch gar nicht gab. Das machte Regeln im Schatten besser, als sie waren. Liegen mehr als 3 Tage zwischen Datum und Lauf, steht das oben im Bericht. Bewusst vorsichtig: Ein Lauf am Wochenende zählt erst ab Montag und wird am Dienstag gehandelt, einen Tag später als möglich. Genauer geht es erst mit einem Börsenkalender.
  Ausnahme: Zeilen ohne lesbare Uhrzeit in `lauf` (ältere Dateien, oder ein anderes Programm hat die Spalte verändert) zählen weiter ab ihrem Datum. Sie können damit zu früh zählen und den Schatten besser aussehen lassen. Wie viele es sind, steht oben im Bericht. Am selben Tag geht eine Zeile mit lesbarer Uhrzeit einer ohne vor.
- Gab es an einem Tag mehrere Läufe, zählt der letzte. Der Bericht vergleicht mit ETF-Kursen zur nächsten Eröffnung und mit Modell-Kosten. Der Handel mit Spielgeld läuft dagegen abends über MT5 mit Risiko-Schicht und Stops. Die beiden Ergebnisse sind deshalb nicht gleich.

## Zusatzdaten müssen frisch sein

Manche Regeln brauchen mehr als Kurse: Wirtschaftszahlen, einen Fracht-Index, einen Konflikt-Index oder Suchdaten. Diese Zusatzdaten liegen in eigenen Dateien auf deinem Rechner. Werden sie nicht erneuert, rechnet die Regel mit dem letzten bekannten Wert einfach weiter. Die Kurse sind dann von heute, die Zusatzdaten vielleicht ein Jahr alt, und am Ergebnis sieht man das nicht.

Die zweite Gegenprüfung hat am 20.11.2026 genau das gefunden: Die Makro-Daten wurden nie von selbst erneuert, und die Makro-Regel hätte mit jedem noch so alten Stand abgestimmt. In einem Nachbau mit künstlichen Daten, die 400 Tage alt waren, wäre die Stimme an 88 von 287 Tagen anders gewesen. Jetzt gilt:

| Zusatzdaten | Regel | Wer erneuert sie? | Zu alt nach |
|---|---|---|---|
| Wirtschaftszahlen von FRED | 31-35 Makro-Score | das Programm selbst, bei jedem Abendlauf und Gesamt-Lauf, wenn sie älter als 20 Stunden sind | 5 Tagen ohne gelungenen Abruf |
| Fed-Texte | 31-35 Makro-Score | du: `python makro_starten.py --texte-laden` | 70 Tagen seit dem letzten Text |
| Cass-Frachtindex von FRED | 75 Fracht | das Programm selbst, wie oben | 5 Tagen ohne gelungenen Abruf |
| GDELT-Tageswerte | 56 Konflikt-Index | du: neue GDELT-Dateien einlesen (siehe `geopolitik/ANLEITUNG_GEOPOLITIK.md`) | 5 Tagen seit dem letzten Tag in der Datei |
| Suchdaten von Google Trends | 79 Suchinteresse | du: Datei neu herunterladen | 14 Tagen (Wochenwerte) oder 40 Tagen (Monatswerte) seit dem letzten nutzbaren Wert |

Energie-Daten (EIA) und Wetter holen sich schon immer bei jedem Lauf selbst frische Daten. Klappt das nicht, fehlt die Regel an dem Abend ganz, und ihr Markt ist „unklar“.

Was passiert, wenn Zusatzdaten zu alt sind:

- **Abends** gibt die Regel keine Stimme ab. Ist sie freigegeben, heißt das für ihren Markt: halten, nichts kaufen und nichts verkaufen, der Stop bleibt. Im Schattenbetrieb bleibt der Tag ohne Eintrag. Der Lauf nennt die Quelle, ihren Stand und den Befehl zum Erneuern.
- **Im Gesamt-Lauf** wird die Regel trotzdem geprüft, solange die Zusatzdaten bis zum Ende der Entwicklungsdaten reichen. Die fünf Prüfungen sehen die letzten 20 % der Zeit ohnehin nicht. Im Bericht steht ein Hinweis. Enden die Zusatzdaten früher, wird die Regel nicht geprüft, und eine bestehende Freigabe bleibt wie bei jedem Ausfall vorerst stehen.
- **Die Schlussprüfung** bleibt für so eine Regel zu. Sonst würde sie im letzten Teil des Holdout mit eingefrorenen Daten rechnen, und der eine Blick wäre verschenkt.

Ehrlich dazu: „Frisch“ heißt bei den FRED-Daten nur „vor Kurzem geholt“. Ob eine Behörde eine Zahl verspätet veröffentlicht, sieht das Programm nicht. Und die Grenzen (5, 14, 40, 70 Tage) sind vernünftige Schätzungen, nichts Gemessenes.

## Die Schlussprüfung: der Holdout, einmal und nur über eine Tür

Die letzten 20 % der Zeit sieht keine der fünf Prüfungen. Dieser weggeschlossene Rest heißt Holdout. Er ist die letzte Kontrolle für eine Regel, die schon freigegeben ist: Hält sie auch auf Tagen, die beim Bauen und Prüfen niemand gesehen hat?

```powershell
python regeln_pruefen.py --holdout "SMA 200 (GLD)"
```

Den Namen schreibst du genau so, wie er im Bericht steht. Das Programm zeigt zuerst, was passieren wird, und rechnet erst, wenn du `OEFFNEN` tippst.

- **Nur eine Tür:** Mit echten Daten geht der Holdout nur noch über diesen Befehl auf. Die älteren Programme (`validierung_starten.py`, `signale_validieren.py`, `makro_starten.py`, `alternativ.starten`, `geopolitik_starten`) brechen bei `--holdout` mit echten Daten ab. Auch die Lern-Programme `erster_backtest.py` und `backtest_mit_risiko.py` und der Reiter „Backtest & Risiko“ der Oberfläche enden mit echten Kursen am ersten Tag des Holdouts. Sie zeigen SMA 200, und dieselbe Regel steht als „SMA 200 (SPY)“ und „SMA 200 (GLD)“ in der Regel-Zentrale. Mit künstlichen Kursen zeigen sie weiter die ganze Zeit, denn dort gibt es nichts zu schützen.
- **Nur für freigegebene Regeln:** Wer nicht alle fünf Prüfungen bestanden hat, bekommt den Holdout nicht zu sehen. Sonst würde man ihn für Regeln verbrauchen, die ohnehin nicht handeln dürfen.
- **Nur einmal je Regel, auch unter anderem Namen:** Jeder Blick steht in `holdout_tresor.json`. Ein zweiter Versuch wird abgelehnt. Die Datei bitte nie löschen, und bei einem Umzug auf einen neuen Rechner muss sie mit (siehe `LAPTOP_EINRICHTEN.md`). Die Sperre hängt nicht nur am Namen, sondern auch daran, was die Regel tut. Wie das geht, steht im Abschnitt „Dieselbe Wette unter anderem Namen“ weiter unten.
- **Der Maßstab steht vorher fest:** Bestanden ist nur, wenn der Sharpe im Holdout über 0 liegt und mindestens halb so hoch ist wie der Sharpe aus den Testjahren. Das ist dieselbe Idee wie bei Prüfung 1.
- **Bestanden gilt für die geprüfte Fassung, nicht für den Namen:** Wählt die Regel in einem späteren Gesamt-Lauf eine Variante, die auf den Entwicklungsdaten anders läuft als die damals geprüfte, steht im Urteil „Holdout bestanden nur mit einer früheren Fassung, die heutige ist dort NICHT geprüft“. Einen zweiten Blick bekommt die neue Fassung nicht. Für sie liefert nur der Schattenbetrieb neue ehrliche Daten. Bis zum 21.11.2026 stand dort weiter einfach „Holdout bestanden“. Über die Freigabe entscheiden wie immer die fünf Prüfungen.
  - Wurde der Tresor nachgebaut (siehe „Wenn der Tresor fehlt“), stammen seine Spuren aus dem Code vom Tag des Nachbaus. Dann steht dort höchstens „lässt sich nicht prüfen“, nie wieder das einfache „bestanden“: Der Vergleich sähe sonst nur den Code von heute mit sich selbst.
  - Konnte die Regel diesmal nicht geprüft werden und hat sie seit dem Blick andere Einstellungen, heißt es ebenfalls „lässt sich nicht prüfen“.
  - Der Gleichlauf im Urteil hat drei Stellen und wird bei „anders“ abgerundet. Sonst stünde knapp unter der Grenze (zum Beispiel bei 0,9496) die Grenze 0,95 selbst da, obwohl die Spur darunter liegt.
- **Ein eigener bestandener Blick schützt nicht vor einer geerbten Sperre:** Ist die heutige Fassung dieselbe Wette wie eine andere Regel, die im Holdout durchgefallen ist, wird sie gesperrt wie jede Regel, die diese Sperre erbt. Im Urteil steht dann „Holdout bestanden, die heutige Fassung ist aber dieselbe Wette wie die durchgefallene "…": gesperrt“. Bis zum 21.11.2026 verdeckte der eigene Blick die Sperre (Fund der Gegenprüfung, nachgestellt mit SMA 200: Eine zweite Regel mit bestandenem Blick wählte später genau SMA 200 und blieb freigegeben). Auch diese Sperre wird in jedem Gesamt-Lauf neu abgeleitet. Fällt sie weg, steht im Bericht „Geerbte Sperre aufgehoben“ mit dem Satz, dass der eigene Blick bleibt, wie er war.
- **Durchgefallen heißt gesperrt:** Die Regel verliert die Freigabe und bekommt sie auch in späteren Gesamt-Läufen nicht zurück. Sie schreibt im Schattenbetrieb weiter mit. Eine Ausnahme ist die Übungsregel (letzter Abschnitt): Sie zählt dann nicht mehr als geprüfte Regel, handelt aber weiter mit Spielgeld, als Übung. Die Tür sagt das vor der Bestätigung und beim Ergebnis.
- **Zu kurzer Holdout bleibt zu:** Unter 252 Handelstagen sagt die Schlussprüfung nichts, dann wird gar nicht erst geöffnet.
- **Ein Abbruch mittendrin richtet keinen Schaden an:** Der Blick wird im Tresor vermerkt, bevor gerechnet wird. Danach kommt das Ergebnis in den Tresor, dann in die Freigabe-Liste, und erst zuletzt siehst du es. Bricht das Programm dazwischen ab (Strom weg, Datei gesperrt), startest du denselben Befehl einfach noch einmal. Er rechnet zu Ende oder trägt nach, was fehlt. Es bleibt bei dem einen Blick.
- **Der Abendlauf schaut selbst in den Tresor:** Eine Regel, die dort als durchgefallen steht, stimmt abends nicht mehr mit, auch wenn die Freigabe-Liste das wegen eines Abbruchs noch nicht weiß.

Die letzten zwei Punkte hat die zweite Gegenprüfung am 20.11.2026 gefunden. Vorher konnte ein Abbruch zwischen den beiden Speicherschritten eine durchgefallene Regel freigegeben lassen, und sie hätte abends weiter gehandelt.

Aus derselben Gegenprüfung stammen die Zusätze bei „Nur eine Tür“ und „auch unter anderem Namen“. Ehrlich dazu:

**Der Holdout von SMA 200 war schon zu sehen.** Bis zum 20.11.2026 zeigten `erster_backtest.py`, `backtest_mit_risiko.py` und der Reiter „Backtest & Risiko“ SMA 200 mit echten Kursen bis zum letzten Tag. Bei „SMA 200 (SPY)“ war das genau diese Regel, bei „SMA 200 (GLD)“ war Gold einer von vier Werten in einem Korb. Das lässt sich nicht zurücknehmen. Die Tür sagt es bei diesen beiden Regeln vor der Bestätigung dazu („Nicht blind“), und ihr Ergebnis zählt weniger als bei einer Regel, deren Holdout niemand kannte.

### Dieselbe Wette unter anderem Namen

Die dritte Gegenprüfung hat diese Sperre am 20.11.2026 genau untersucht und mehrere Schwächen gefunden. Sie ist danach neu gebaut worden. So arbeitet sie jetzt:

Zu jedem Blick merkt sich der Tresor eine **Spur** der Regel. Das sind ihre Wochenrenditen aus der Zeit **vor** dem Holdout. Eine Spur gibt es für **jede Einstellung** der Regel, und der Tresor weiß, welche davon im Holdout geprüft wurde. Will später eine andere Regel ihren Blick, vergleicht die Tür die Spuren. Das Maß ist der Gleichlauf, also die Korrelation: 1 heißt völlig gleich, 0 heißt kein Zusammenhang. Ab 0,95 gelten zwei Spuren als „fast gleich“.

Eine Regel gilt als **dieselbe Wette** und bekommt keinen eigenen Blick, wenn eines von beidem zutrifft:

1. Ihre gewählte Einstellung läuft fast gleich wie die Einstellung, die damals im Holdout geprüft wurde.
2. Es ist dieselbe Regel in anderer Verpackung, und sie hat eine der alten Einstellungen gewählt. „Dieselbe Regel“ heißt hier: Jede Einstellung der einen Regel hat in der anderen eine, die fast gleich läuft. Das trifft die Kopie unter neuem Namen, einen Ausschnitt aus der Regel und die Regel mit zusätzlichen Einstellungen. So hilft es nicht, eine durchgefallene Regel umzubenennen und auf eine andere Einstellung zu hoffen. Unter ihrem alten Namen bliebe sie ja auch gesperrt.

Eine **wirklich andere Regel** behält ihren Blick. Das gilt auch, wenn in ihrem Gitter eine einzelne Einstellung steckt, die einer geprüften Regel gleicht (zum Beispiel eine, bei der ihr zweiter Filter nie greift), solange sie selbst eine andere gewählt hat. Vorher reichte ein einziges ähnliches Paar von Einstellungen, und die Sperre traf auch solche Regeln.

**Geerbte Sperren.** Ist die erste Regel durchgefallen, wird auch die zweite im nächsten Gesamt-Lauf gesperrt. Im Urteil steht dann zum Beispiel `Holdout NICHT bestanden (als "SMA 200 (GLD)"): gesperrt`. Diese geerbte Sperre wird in jedem Gesamt-Lauf neu geprüft. Wählt die Regel später eine Einstellung, die etwas anderes tut, fällt die Sperre weg, und im Bericht steht „Geerbte Sperre aufgehoben“. Einen eigenen Blick hatte die Regel ja nie. Die Sperre aus einem **eigenen** Blick bleibt dagegen für immer, egal welche Einstellung die Regel später wählt.

Läuft eine Regel wie **zwei** frühere Blicke, von denen einer bestanden hat und einer durchgefallen ist, dann zählt für die Sperre der durchgefallene. Vorher zählte nur der ähnlichste Blick. Hatte der bestanden, durfte die Regel handeln, obwohl dieselbe Wette im Holdout schon einmal durchgefallen war. Das hat die kleine Gegenprüfung am 20.11.2026 gefunden, und ich habe es nachgestellt: Ein Blick mit SMA 180 fiel durch, einer mit SMA 220 bestand, und SMA 200 lief wie beide. Vor der Reparatur blieb SMA 200 freigegeben, jetzt ist sie gesperrt „als SMA 180“.

**Was die Spur misst:**

- Die Renditen **vor Kosten** und unabhängig vom Einsatz. Dieselbe Regel mit halbem Einsatz hat dieselbe Spur.
- **Ohne den Anlauf.** Die Wochen, bevor eine Regel zum ersten Mal etwas tut, zählen nicht mit. Sonst sähe dieselbe Regel schon deshalb anders aus, weil ihre Daten später anfangen.
- Einstellungen, die nie etwas tun, zählen nicht mit.

**Wenn sich der Vergleich nicht machen lässt, bleibt die Tür im Zweifel zu.** Zwei Spuren lassen sich nur vergleichen, wenn sie mindestens 104 gemeinsame Wochen haben (zwei Jahre), in denen beide Einstellungen schon handeln. Die Tür nennt das Ergebnis „unklar“ in drei Fällen:

1. Keine einzige Einstellung lässt sich mit einer von damals vergleichen. Das gilt auch, wenn ein alter Eintrag gar keine Spur hat (Blicke vor dem 20.11.2026).
2. Die gewählte Einstellung lässt sich nicht mit der Einstellung vergleichen, die damals geprüft wurde. Das ist der Vergleich, auf den es am meisten ankommt.
3. Nur ein Teil der Einstellungen lässt sich vergleichen, und mindestens eine davon läuft fast gleich wie eine von damals. Dann sieht es nach derselben Regel aus, und nur die fehlenden Vergleiche könnten das widerlegen.

Fall 2 und 3 hat die kleine Gegenprüfung am 20.11.2026 gefunden. Sie treten auf, wenn die Kurse einer Regel später anfangen: Ihre langsamen Einstellungen haben dann noch zu wenige Wochen, die schnellen schon genug. Ich habe es nachgestellt: Dieselbe Regel mit den drei Einstellungen 150, 200 und 250 bekam unter einem neuen Namen einen zweiten Blick, wenn ihre Kurse 1650 Handelstage später anfingen und sie die Einstellung 150 gewählt hatte. Jetzt bleibt die Tür zu.

Bei „unklar“ gilt: Handeln beide Regeln denselben Markt, und überschneidet sich der Holdout von damals mit dem von heute, bekommt die neue Regel keinen Blick. Ehrlich dazu:

- Das kann eine wirklich andere Regel treffen. Der umgekehrte Fehler wäre schlimmer, denn dann bekäme dieselbe Wette zwei Blicke.
- Damit es nicht zu viele trifft, zählt Fall 3 nur mit dem genannten Anhaltspunkt (eine Einstellung läuft fast gleich). Ohne ihn gilt die Regel als andere Wette. Sonst würde ein einziger Blick, in dessen Gitter eine Einstellung erst spät etwas tut, die Tür für alle anderen Regeln desselben Marktes schließen.
- Dadurch bleibt eine Lücke: Hatte schon der **erste** Blick späte Kurse, sind seine langsamen Einstellungen im Tresor mit nichts vergleichbar. Eine neue Regel, die nur aus einer solchen Einstellung besteht und anders läuft als die damals geprüfte, gilt dann als andere Wette und bekäme einen Blick.
- „Unklar“ schließt nur die Tür, es sperrt nicht den Handel. Eine Sperre erbt eine Regel nur, wenn sie erkennbar dieselbe Wette ist. Eine geerbte Sperre, die schon besteht, bleibt bei „unklar“ aber bestehen.

**Wenn der Tresor fehlt.** Kennt die Freigabe-Liste eine Schlussprüfung, die im Tresor nicht steht (zum Beispiel nach einem Umzug ohne die Datei), dann steht im Bericht des Gesamt-Laufs eine Warnung mit „ACHTUNG“, und die Tür bleibt für alle anderen Regeln zu. Die Sperre über den Namen trägt die Liste weiter, die Spuren stehen aber nur im Tresor. Ausweg 1: die Datei vom alten Rechner zurückkopieren. Ausweg 2: den Gesamt-Lauf starten. Gibt es die Regel noch, baut er ihren Eintrag nach, mit dem Ergebnis aus der Liste und den Spuren aus der Regel von heute. Das steht dann im Bericht.

**Wenn sich der Tresor nicht lesen lässt.** Das passiert, wenn die Datei leer oder nur halb geschrieben ist, zum Beispiel nach einem Absturz beim Kopieren. Der Gesamt-Lauf bricht dann sofort ab, bevor er etwas rechnet, und die Tür bleibt zu. Beide sagen, was zu tun ist: eine Kopie der Datei zurückspielen, oder die Datei umbenennen (nicht löschen) und den Gesamt-Lauf starten. Die Sperren aus der Freigabe-Liste gelten dabei weiter, und der Lauf baut ihre Einträge im Tresor nach. Vorher fiel so eine Datei erst ganz am Ende des Gesamt-Laufs auf, mit einer Python-Fehlermeldung, und weder Liste noch Bericht wurden geschrieben.

Ehrlich dazu:

- **Die Grenze 0,95 ist eine Festlegung.** Gemessen habe ich nur mit künstlichen Kursen: 40 Zufallsreihen mit je 5000 Tagen. Geprüft war jeweils SMA 200 mit nur dieser einen Einstellung, und die andere Regel hatte auch nur eine.

| Andere Regel | Gleichlauf, kleinster bis größter Wert | Dieselbe Wette in |
|---|---|---|
| SMA 195 | 0,988 bis 0,998 | 40 von 40 Reihen |
| SMA 190 | 0,967 bis 0,994 | 40 von 40 |
| SMA 180 | 0,957 bis 0,986 | 40 von 40 |
| SMA 220 | 0,956 bis 0,992 | 40 von 40 |
| SMA 170 | 0,940 bis 0,978 | 36 von 40 |
| SMA 250 | 0,914 bis 0,972 | 25 von 40 |
| SMA 160 | 0,917 bis 0,965 | 20 von 40 |
| SMA 150 | 0,899 bis 0,955 | 8 von 40 |
| SMA 300 | 0,836 bis 0,953 | 2 von 40 |
| SMA 100 | 0,779 bis 0,919 | 0 von 40 |
| SMA 50 | 0,696 bis 0,842 | 0 von 40 |
| einfach halten | 0,650 bis 0,882 | 0 von 40 |

  Eine kleine Änderung an der Einstellung wird also erkannt. SMA 150 ist aber fast dieselbe Idee wie SMA 200 und bekäme in 32 von 40 Reihen trotzdem einen eigenen Blick, wenn beide Regeln nur diese eine Einstellung haben. Hat die geprüfte Regel die drei Einstellungen 150, 200 und 250 (so ist die Grundregel gebaut), dann gilt eine Regel nur mit SMA 150, nur mit SMA 160 oder nur mit SMA 250 in allen 40 Reihen als dieselbe Wette, SMA 300 in 35 von 40, SMA 100 und SMA 50 in keiner.
- **Eine Regel mit nur einer Einstellung wird streng behandelt.** Sie gilt schon als dieselbe Wette, wenn sie fast gleich läuft wie **irgendeine** Einstellung einer geprüften Regel, auch wenn damals eine andere geprüft wurde. Sie lässt sich von einem Ausschnitt aus dieser Regel nicht unterscheiden, und im Zweifel bleibt die Tür zu. Von den 22 Regeln haben drei nur eine Einstellung: Trend-Korb, Gold-Paket und Prognosemodell.
- **Die Sperre fängt Versehen ab, keine Absicht.** Wer eine durchgefallene Regel mit Absicht so umbaut, dass ihre Spuren anders aussehen, bekommt einen neuen Blick. Dagegen hilft nur die Regel am Ende dieses Abschnitts: nach einem Durchfallen nicht drehen.
- **Mit künstlichen Kursen gilt keine der 22 Regeln als dieselbe Wette wie eine andere.** Der höchste Gleichlauf zwischen zwei verschiedenen Regeln lag bei 0,94, also knapp unter der Grenze. Ein Teil der Paare ist dort aber „unklar“, weil die künstlichen Kurse der Bereiche verschiedene Jahre abdecken. Gezählt habe ich jede Regel gegen jeden möglichen früheren Blick einer anderen Regel. Das sind 420 Paare aus 21 Regeln (das Prognosemodell ist mit den künstlichen Kursen in der Entwicklungszeit nie investiert und zählt nicht mit). Bei 44 davon kann „unklar“ herauskommen, je nachdem, welche Einstellungen gewählt und geprüft sind. 22 dieser 44 teilen sich einen Markt, dort bliebe die Tür zu. Vor der Reparatur vom 20.11.2026 waren es 20 und 18. Mit echten Kursen kann das alles anders aussehen, zum Beispiel rechnen dort alle Gold-Regeln auf demselben Goldkurs.

**Wenn sich eine Datei nicht ersetzen lässt:** Unter Windows kann ein anderes Programm eine Datei kurz festhalten (Virenscanner, OneDrive, ein Editor). Das Programm versucht es dann ein paar Mal. Klappt es nicht, sagt es dir, welche Datei gemeint ist. Schließe sie und starte den Lauf noch einmal. Der Gesamt-Lauf schreibt zuerst die Freigabe-Liste und dann den Bericht. So kann im Bericht nie etwas anderes stehen als in der Liste, die abends gilt.

Ehrlich dazu: Auch diese Prüfung ist unsicher. Der Holdout ist meist nur etwa vier Jahre lang. In so kurzer Zeit ist ein gemessener Sharpe nur auf etwa plus/minus 1 genau. Eine gute Regel kann also durchfallen und eine schlechte kann bestehen. Die Schlussprüfung fängt grobe Fälle ab, mehr nicht. Und sie verliert an Wert, je mehr Regeln man durch sie schickt.

Nach einer durchgefallenen Schlussprüfung bitte **nicht** an der Regel drehen und noch einmal schauen. Dann wäre der Holdout nur noch eine weitere Stellschraube. Ehrlich ist ab da nur noch neue Zeit, siehe Abschnitt davor.

## Laufzettel: Womit hat ein Prüflauf gerechnet?

Seit dem 21.11.2026 (Fahrplan, Punkt 5). Ein Ergebnis lässt sich nur nachprüfen, wenn feststeht, womit es entstanden ist. Yahoo ändert alte Kurse nachträglich: Jede Dividende verschiebt die bereinigte Historie. Auch der Code und die Pakete ändern sich. Ohne Aufzeichnung kann man später nicht sagen, ob ein anderes Ergebnis an den Daten, am Code oder an der Regel liegt.

Deshalb schreibt jeder `python regeln_pruefen.py` einen **Laufzettel** in `laufzettel.jsonl` (bei `--demo` in `laufzettel_demo.jsonl`). Er hat eine Kennung wie `P261121-210000-a1b2` (P wie Prüflauf, dann Datum und Uhrzeit in UTC) und zwei Einträge:

- **vor dem Rechnen:** Einstellungen (Kosten, Holdout-Anteil, Zahl der Zufallsläufe, Startwert der Stichproben), ein Fingerabdruck jeder Programmdatei des Projekts (ohne Tests, denn die Strategien stehen in vielen Dateien), die Fassungen von Python, pandas, numpy, scipy, scikit-learn und yfinance, und je Regel und Markt: Zahl der Zeilen, erster und letzter Tag und ein Fingerabdruck der Kurstabelle. Ein Fingerabdruck ist eine kurze Prüfsumme. Ändert sich eine einzige Zahl, ist er ein anderer.
- **nach dem Rechnen:** je Regel die gewählte Variante, die Punkte, das Urteil und die Kennzahlen.

Der zweite Eintrag kommt erst, wenn die Freigabe-Liste geschrieben ist. Fehlt er, ist der Lauf vorher abgebrochen. Ließ er sich nur nicht schreiben (Platte voll, Datei gesperrt), steht das als HINWEIS im Bericht. Die Kennung steht auch in `regeln_freigabe.json` und im Abendbericht („Freigabe-Liste vom ... (Laufzettel P...)“). So siehst du jeden Abend, aus welchem Prüflauf die Regeln stammen, nach denen gehandelt wird.

Konnte eine Regel im Lauf nicht neu geprüft werden (Ausfall, siehe „Eine Freigabe verschwindet nie still“ weiter unten), stammen ihre Variante und ihre Kennzahlen aus einem früheren Lauf. Dann steht in ihrem eigenen Eintrag in `regeln_freigabe.json` die Kennung dieses früheren Laufs, und der Abendbericht nennt sie in einer eigenen Zeile. Im Laufzettel steht sie als „übernommen“ ohne Kennzahlen, und eine Nachrechnung vergleicht sie nicht. Bis zum 21.11.2026 stand für jede Regel die Kennung des letzten Laufs da, und die Nachrechnung meldete für übernommene Regeln eine falsche Abweichung (Fund der Gegenprüfung).

Bei echten Daten legt der Lauf die Kurstabellen selbst in den Ordner `kurse_archiv` (eingefrorene Kurse). Jede Fassung einer Tabelle liegt dort nur einmal. Eine Tabelle mit 5000 Tagen braucht gepackt etwa 200 KB. Weil jeden Tag eine Kerze dazukommt, legt fast jeder Lauf neue Fassungen ab, bei allen Regeln zusammen grob einige MB je Lauf. Laufzettel und Archiv bleiben auf deinem Rechner (`.gitignore`). Im Archiv stehen auch die Kurse der Holdout-Jahre, so wie sie heruntergeladen wurden. Ausgewertet wird davon nichts: Die Nachrechnung öffnet den Holdout nicht.

Befehle:

- `python laufzettel.py` zeigt die letzten Läufe.
- `python laufzettel.py --pruefen P261121-...` sieht nach, ob die eingefrorenen Kurse dieses Laufs noch unverändert da sind.
- `python regeln_pruefen.py --kurse-von P261121-...` rechnet diesen Lauf noch einmal, mit den eingefrorenen Kursen, derselben Zahl von Zufallsläufen und demselben Startwert. Das ist **nur zum Anschauen** wie ein Teil-Lauf: Freigabe-Liste, Versuchsbuch, Stand von Prüfung 5 und Tresor bleiben unverändert. Der Bericht kommt nach `regeln_bericht_nachrechnung.txt`. Er sagt für jede Regel des Laufs von damals, ob sie dieselbe Variante und dieselben Kennzahlen liefert. Eine Regel, die es heute nicht mehr gibt oder deren Kurse im Archiv fehlen, steht unter „Nicht nachgerechnet“. Dazu steht da, welche Programmdateien und Pakete sich seitdem geändert haben. „Damit nachgerechnet“ steht nur, wenn alles gleich ist.

Ehrlich dazu:

- Prüfung 5 und die Punkte werden beim Nachrechnen nicht verglichen. Sie hängen am Versuchsbuch, und das ist seit damals gewachsen.
- Nicht eingefroren wird, was schon vor der Prüfung fertig gebaut in einer Regel steckt: der Makro-Score und der Konflikt-Index. Diese Regeln lassen sich nur so weit nachrechnen, wie ihre Quelle heute noch dasselbe liefert. Im Bericht steht das bei jeder Abweichung dabei.
- Eine Regel, die es damals noch nicht gab, wird beim Nachrechnen genannt und ausgelassen.
- Ein Fehler beim Schreiben des Laufzettels stoppt die Prüfung nie. Dann fehlt der Zettel für diesen Lauf, und der Bericht sagt es.

## Wichtig

- „Freigegeben“ heißt **nicht** „macht Gewinn“. Es heißt nur: Die Regel hat die Prüfung bestanden und darf mit Spielgeld zeigen, was sie kann.
- Wenn keine Regel besteht, handelt das Paper Trading nichts. Das ist ein ehrliches Ergebnis und kein Fehler.
- `python regeln_pruefen.py --demo` prüft mit künstlichen Kursen, nur als Funktionstest. Diese Freigaben zählen nie.
- **Eine Freigabe verschwindet nie still.** Konnte eine bisher freigegebene Regel in einem Gesamt-Lauf nicht geprüft werden, bleibt ihr alter Eintrag stehen. Im Bericht steht dann eine Warnung und beim Urteil „nicht neu geprueft seit ...“ mit dem Grund. Das gilt in drei Fällen: Eine Datenquelle ist ausgefallen (kein Internet, ein Schlüssel oder eine Datei fehlt, Yahoo liefert einen einzelnen Kurs nicht). Oder die Regel wurde gar nicht gefunden, ohne dass jemand einen Ausfall gemeldet hat. Oder die Prüfung ist mit einem Fehler abgebrochen. Abends gilt die Regel so lange weiter als freigegeben. Lässt sie sich auch abends nicht laden, heißt das für ihren Markt: halten, nichts kaufen und nichts verkaufen, der Stop bleibt.
- **Die Frist dafür sind 45 Tage,** gezählt ab dem ersten Lauf, der die Regel nicht prüfen konnte (das Datum steht im Vermerk). Danach verfällt die Freigabe, denn eine Regel, die sich nicht mehr prüfen lässt, soll nicht ewig handeln dürfen. Auch der Abendlauf achtet selbst darauf. Die Freigabe verfällt also auch dann, wenn `regeln_pruefen.py` gar nicht mehr läuft.
- **Eine Regel mit Absicht entfernen:** Hast du eine freigegebene Regel selbst gelöscht oder umbenannt, sag es dem Programm: `python regeln_pruefen.py --vergessen "Regelname"`. Dann ist ihre Freigabe sofort weg, und der Abendlauf wartet nicht mehr auf sie. Das Ergebnis einer Schlussprüfung bleibt dabei gespeichert. Eine Sperre lässt sich so nicht löschen.
- **Verliert eine Regel ihre Freigabe durch eine echte Prüfung,** steht das im Bericht unter „Freigabe verloren seit dem letzten Gesamt-Lauf“. Der nächste Abendlauf verkauft dann eine offene Position, wenn keine andere freigegebene Regel für denselben Markt „investiert“ sagt.
- Ist die Freigabe-Liste älter als 35 Tage, erinnert der Abendlauf daran, neu zu prüfen. Das ist nur ein Hinweis, er ändert nichts.
- Nur einzelne Bereiche anschauen: `python regeln_pruefen.py --nur Grundregel Gold-Signale` (Teil-Lauf, ändert keine Freigabe)

## Rückgängig machen

Die alte Version liegt als `paper_trading_mt5_vorher.py` im Ordner. Umbenennen genügt, um wieder nur mit SMA 200 zu handeln.

## Tests

`python -m unittest test_regeln.py test_laufzettel.py test_trendkorb.py test_kombination.py test_schatten.py test_paper_trading.py -v`

Die Modell-Regel hat eigene Tests, sie dauern etwa eine Minute: `python -m unittest modelle.test_regel -v`

## Schlüssel

Die Schlüssel stehen in `schluessel.env` im Ordner `trading_ki` (eine Zeile je Schlüssel, z. B. `FRED_API_KEY=...`). `schluessel.py` liest die Datei automatisch. Durch `*.env` in `.gitignore` kommt sie nie ins Repo. Ein mit `setx` gesetzter Schlüssel hat Vorrang. Neuen Schlüssel bekommen: einfach die Zeile in der Datei ersetzen.

## Übungsregel

Weil am 19.11.2026 keine Regel bestanden hat, handelt **SMA 200 (SPY) auf US500 als Übung** mit Spielgeld. Das ist keine Gewinnerwartung, sondern dient dazu, Orders, Spreads, Stops und die Risiko-Schicht echt kennenzulernen. In der Statuszeile steht dann `[UEBUNG: ...]`. Abschalten: in `regeln.py` die Zeile `UEBUNGSREGELN = {"SMA 200 (SPY)"}` durch `UEBUNGSREGELN = set()` ersetzen.

Die Übungsregel entscheidet nur, solange es für ihren Markt **keine** Regel gibt, die die Prüfung bestanden hat. Sobald eine bestandene Regel für denselben Markt da ist, schweigt die Übungsregel: Sie darf eine geprüfte Regel nie überstimmen und auch kein Unentschieden erzeugen. In der Statuszeile steht dann `[Uebungsregel stimmt nicht mit: ...]`. Bis zum 20.11.2026 zählte ihre Stimme gleich viel wie die einer geprüften Regel.

**Übungsregel und Schlussprüfung:** Besteht die Übungsregel einmal die fünf Prüfungen und fällt dann in der Schlussprüfung durch, zählt sie nicht mehr als geprüfte Regel. Sie handelt aber weiter als Übung, solange ihr Name in `UEBUNGSREGELN` steht. Die Tür sagt das vor der Bestätigung und beim Ergebnis. Bis zum 20.11.2026 stand dort nur „bleibt gesperrt“, und das stimmte für diese eine Regel nicht.

Im Protokoll `regeln_stimmen.csv` steht die Übungsregel mit `freigegeben = 0` und `uebung = 1`, im Schatten-Bericht mit „Uebung“. Bis zum 20.11.2026 stand sie dort als freigegeben und war von einer Regel, die die Prüfung bestanden hat, nicht zu unterscheiden.
