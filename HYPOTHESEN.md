# Hypothesen-Buch

Hier steht für jede Handelsregel, welche Idee dahintersteckt. Der Eintrag wird geschrieben, **bevor** die Regel zum ersten Mal mit echten Kursen getestet wird.

**Warum?** Wer erst testet und sich danach eine Erklärung ausdenkt, findet für jeden Zufallstreffer eine schöne Geschichte. Eine Idee, die vorher aufgeschrieben wurde, kann dagegen scheitern. Nur dann sagt ein bestandener Test etwas aus.

**Die Regeln dieses Buchs**

1. Kein Eintrag, kein Test. `regeln_pruefen.py` prüft nur Regeln, die hier einen Eintrag haben. Alle anderen meldet es als „keine Hypothese hinterlegt“. Ein Eintrag gehört zu einer Regel, wenn der Regelname gleich der Überschrift ist oder danach nur noch ein Zusatz in Klammern kommt: „SMA 200 (GLD)“ gehört zu „SMA 200“. Eine Regel „SMA 200 mit Hebel (SPY)“ gehört nicht dazu und braucht einen eigenen Eintrag. So kann keine neue Regel still die Idee einer anderen erben. Erlaubt ist genau ein Zusatz in Klammern: „SMA 200 (SPY) mit Hebel 3“ gehört nicht mehr zu „SMA 200“. In die Klammer gehört nur der Markt. Was dort steht, kann das Programm nicht prüfen. Ausnahme: Endet eine Überschrift mit einem Stern (`*`), gilt der Eintrag für eine ganze Familie von Regeln, deren Name so beginnt (zum Beispiel eine Regel je Suchbegriff).
2. Erst aufschreiben, dann testen. Der Eintrag kommt ins Repo, bevor die Regel echte Kurse sieht. Das Datum der Änderung im Repo ist der Beleg.
3. Die Varianten stehen im Eintrag. Wer sie später ändert, darf das. Aber alle alten Varianten bleiben im Versuchsbuch und zählen bei Prüfung 5 weiter mit. Das gilt auch, wenn eine Regel unter gleichem Namen umgebaut wird: Rechnet sie in vergangenen Jahren deutlich anders, bleibt ihr alter Stand als eigener Versuch im Buch.
4. Ehrlich bleiben. War die Regel schon getestet, als der Eintrag geschrieben wurde, steht dort „nein (nachträglich)“.
5. Ausfüllen, nicht abschreiben. Die Zeilen „Idee“, „Was die Idee widerlegt“ und „Vor dem ersten Test ...“ sind Pflicht. Steht dort noch der Text aus dem Muster unten, gilt die Zeile als leer. In der letzten Zeile zählt nur ein klares „ja“ oder „nein“ (ein Zusatz in Klammern ist erlaubt).
6. Das Programm liest streng. Ein Eintrag endet an der nächsten Überschrift, egal welcher. Ein Feld ist eine eigene Zeile, die mit `- **` beginnt. Jedes Pflichtfeld steht genau einmal da. „Idee“ und „Was die Idee widerlegt“ brauchen mindestens 15 Zeichen, ein Strich oder ein Fragezeichen ist keine Idee. Im Zweifel gilt ein Eintrag als unvollständig, und die Regel wird nicht geprüft.

**So sieht ein Eintrag aus** (die Überschrift ist der Anfang des Regelnamens, genau wie im Programm):

```
## Name der Regel
- **Bereich:** woher die Regel kommt
- **Idee:** was die Regel tut und warum das Geld bringen soll
- **Wer verliert das Geld, und warum hört er nicht auf:** ohne Verlierer gibt es keinen dauerhaften Vorteil
- **Was die Idee widerlegt:** ein Ergebnis, bei dem wir die Idee aufgeben
- **Vorwissen:** was wir über die echten Kurse schon wussten, als wir die Regel gebaut haben
- **Varianten (fest):** das Parameter-Gitter
- **Aufgeschrieben am:** Datum
- **Vor dem ersten Test mit echten Kursen festgelegt:** ja oder nein
```

Die Einträge der ersten 15 Regeln sind nachträglich entstanden. Diese Regeln wurden am 19.11.2026 getestet, bevor es dieses Buch gab. Bei ihnen ist „Wer verliert das Geld“ deshalb nur eine Vermutung.

---

## SMA 200
- **Bereich:** Grundregel (Gold GLD und US-Aktien SPY)
- **Idee:** Investiert, solange der Schlusskurs über dem Durchschnitt der letzten 200 Handelstage liegt, sonst Cash. Lange Abwärtsphasen sollen so zum großen Teil vermieden werden.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: Anleger, die in Abwärtsphasen zu spät und unter Zwang verkaufen und in Aufwärtsphasen zu spät einsteigen. Viele müssen so handeln (Regeln, Angst, Kreditlinien).
- **Was die Idee widerlegt:** In den Testjahren ist die Regel nach Kosten nicht besser als einfaches Halten, und ihr Timing ist nicht besser als zufällig verschobenes Timing.
- **Varianten (fest):** Durchschnitt über 150, 200 oder 250 Tage (3 Varianten je Markt)
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** nein (nachträglich, erster Test am 19.11.2026)

## Trend-Korb
- **Bereich:** Trend-Korb (zehn Märkte als ein Portfolio, siehe `trendkorb.py`)
- **Idee:** Trends halten in vielen Märkten länger an, als es der Zufall erwarten lässt. Auf einem einzelnen Markt ist dieser Vorteil klein und sehr unsicher. Verteilt auf zehn verschiedene Märkte (Aktien, Anleihen, Gold, Rohstoffe) mittelt sich das Pech einzelner Märkte heraus. Jeder Markt hat einen festen Platz von einem Zehntel des Kontos. Am ersten Handelstag jedes Monats wird der Platz belegt, wenn der Schlusskurs über dem Durchschnitt der letzten 200 Handelstage liegt, sonst bleibt er Cash.
- **Wer verliert das Geld, und warum hört er nicht auf:** Anleger, die neue Nachrichten nur langsam in die Kurse einarbeiten, und Anleger, die Verluste aussitzen und Gewinne zu früh mitnehmen. Dazu kommen Marktteilnehmer, die gar nicht auf Gewinn handeln (Notenbanken, Firmen, die sich absichern). Sie hören nicht auf, weil ihr Verhalten andere Gründe hat als den Kurs: Vorschriften, Absicherung, menschliche Gewohnheit.
- **Was die Idee widerlegt:** In den Testjahren ist der Korb mit Trendregel nach Kosten nicht besser als derselbe Korb ohne Trendregel (Prüfung 3), oder sein Timing ist nicht besser als zufällig verschobenes Timing (Prüfung 4).
- **Vorwissen:** Die Idee ist seit 2007 veröffentlicht und oft nachgerechnet worden (Faber 2007, Moskowitz, Ooi und Pedersen 2012). Der grobe Verlauf der Märkte bis 2026 ist bekannt. Bekannt war auch der Test vom 19.11.2026: SMA 200 allein auf Gold bekam 1 von 5 Punkten, allein auf US-Aktien 2 von 5, und ein Korb aus vier Märkten war in den Testjahren schlechter als Halten (Sharpe 0,86 gegen 1,29). Die zehn Märkte, die 200 Tage und der Monatsrhythmus wurden festgelegt, ohne diesen Korb je mit echten Kursen zu rechnen. Die Märkte wurden nach einer festen Vorgabe gewählt: große, breit gestreute US-Fonds, die es seit spätestens Februar 2006 gibt, keine Fonds auf einzelne Rohstoffe.
- **Erwartung vor dem Test:** Wahrscheinlich besteht der Korb nicht alle fünf Prüfungen. Halten war von 2011 bis 2022 sehr stark, und Prüfung 5 verlangt bei rund elf Testjahren einen Sharpe von etwa 1.
- **Varianten (fest):** genau eine: 200 Tage, zehn Märkte, je ein Zehntel, Entscheidung am ersten Handelstag des Monats
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** ja

## Gold-Paket
- **Bereich:** Kombination (die sieben Gold-Signale als ein Paket, siehe `kombination.py`)
- **Idee:** Jedes der sieben Gold-Signale ist einzeln zu schwach. Die Signale sind aber verschiedenartig (Trend, Gegenbewegung, Blick auf andere Märkte) und irren sich deshalb an verschiedenen Tagen. Im Paket bekommt jedes Signal ein Siebtel des Platzes. Fehler einzelner Signale sollen sich so teilweise ausgleichen, und das Paket soll ruhiger laufen als jedes einzelne Signal.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: dieselben Gegenspieler wie bei den einzelnen Signalen. Das Paket erfindet keinen neuen Vorteil. Es verteilt nur das Risiko.
- **Was die Idee widerlegt:** Das Paket ist in den Testjahren nach Kosten nicht besser als Gold zu halten (Prüfung 3), oder sein Timing ist nicht besser als zufällig verschobenes Timing (Prüfung 4). Dann gleichen sich die Fehler nicht aus, oder es gibt nichts auszugleichen.
- **Vorwissen:** Die Einzelergebnisse vom 19.11.2026 sind bekannt: Keines der sieben Signale hat bestanden (0 bis 2 von 5 Punkten), ihr Sharpe in den Testjahren lag zwischen −0,17 und 0,55. Deshalb werden alle sieben mit ihren Standard-Parametern genommen. Es wird nichts nach diesen Ergebnissen ausgewählt oder gewichtet.
- **Erwartung vor dem Test:** Das Paket besteht wahrscheinlich nicht. Aus sieben Teilen fast ohne Vorteil wird kein starkes Ganzes. Dazu kommen viele kleine Orders mit eigener Gebühr.
- **Varianten (fest):** genau eine: alle sieben Signale, jedes mit Standard-Parametern, gleiches Gewicht
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** ja

## 21 Multi-Timeframe
- **Bereich:** Gold-Signale
- **Idee:** In Gold nur, wenn kurzer, mittlerer und langer Trend gleichzeitig aufwärts zeigen. Mehrere Zeitfenster sollen Fehlsignale eines einzelnen Fensters aussieben.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: wie bei SMA 200, Anleger, die Trends zu spät folgen.
- **Was die Idee widerlegt:** Nicht besser als Gold zu halten und nicht besser als der lange Trend allein.
- **Varianten (fest):** kurz 10, 20 oder 50 Tage, lang 200 oder 250 Tage (6 Varianten)
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** nein (nachträglich, erster Test am 19.11.2026)

## 22 Gold-Dollar
- **Bereich:** Gold-Signale
- **Idee:** Gold und Dollar laufen meist gegeneinander. Ist Gold gemessen am Dollar ungewöhnlich schwach, wird gekauft, bis die Abweichung verschwunden ist.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: Verkäufer, die Gold kurzfristig aus Geldnot oder wegen Stopps abgeben, obwohl sich am Dollar nichts geändert hat.
- **Was die Idee widerlegt:** Die Abweichung schließt sich nicht öfter als zufällig, oder die Regel verdient nach Kosten nichts.
- **Varianten (fest):** Schwelle 1,5, 2,0 oder 2,5, Fenster 120 oder 250 Tage (6 Varianten)
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** nein (nachträglich, erster Test am 19.11.2026)

## 24 Ausbruch+Volumen
- **Bereich:** Gold-Signale
- **Idee:** Kaufen, wenn Gold über sein Hoch der letzten Wochen steigt und dabei deutlich mehr gehandelt wird als sonst. Viel Volumen soll echte Ausbrüche von Fehlausbrüchen trennen.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: Anleger, die neue Hochs für „zu teuer“ halten und dagegen verkaufen.
- **Was die Idee widerlegt:** Ausbrüche mit viel Volumen sind nicht besser als Ausbrüche ohne Volumen-Filter, oder beide verdienen nach Kosten nichts.
- **Varianten (fest):** Fenster 20 oder 55 Tage, Volumen-Faktor 1,2, 1,5 oder 2,0 (6 Varianten)
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** nein (nachträglich, erster Test am 19.11.2026)

## 25 Mean Reversion
- **Bereich:** Gold-Signale
- **Idee:** Kaufen, wenn Gold ungewöhnlich tief unter seinem Durchschnitt steht und der Markt seitwärts läuft. Verkaufen, sobald der Durchschnitt wieder erreicht ist.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: Verkäufer, die bei schnellen Rückgängen schnell Geld brauchen und dafür einen schlechteren Kurs hinnehmen.
- **Was die Idee widerlegt:** Die Rückkehr zum Durchschnitt deckt die Kosten nicht, oder das Timing ist nicht besser als Zufall.
- **Varianten (fest):** Schwelle 1,5 oder 2,0, Seitwärts-Grenze 0,2, 0,3 oder 0,4 (6 Varianten)
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** nein (nachträglich, erster Test am 19.11.2026)

## 26 Kompression
- **Bereich:** Gold-Signale
- **Idee:** Nach einer sehr ruhigen Phase folgt oft eine starke Bewegung. Gekauft wird, wenn Gold nach so einer Ruhe nach oben ausbricht.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: Verkäufer von Absicherungen, die in ruhigen Phasen zu wenig Schwankung einpreisen.
- **Was die Idee widerlegt:** Ausbrüche nach ruhigen Phasen sind nicht besser als Ausbrüche zu beliebigen Zeiten.
- **Varianten (fest):** Ruhe-Grenze 0,1, 0,2 oder 0,3, Fenster 20 oder 40 Tage (6 Varianten)
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** nein (nachträglich, erster Test am 19.11.2026)

## 27 VWAP-Abstand
- **Bereich:** Gold-Signale
- **Idee:** Der VWAP ist der Durchschnittskurs, gewichtet mit dem gehandelten Volumen. Steht Gold deutlich darunter, wird gekauft, bis der VWAP wieder erreicht ist.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: wie bei Mean Reversion, Verkäufer unter Zeitdruck.
- **Was die Idee widerlegt:** Der Kurs kehrt nicht öfter zum VWAP zurück als zufällig, oder die Kosten fressen den Gewinn.
- **Varianten (fest):** Schwelle 1,0, 1,5 oder 2,0, Fenster 10 oder 20 Tage (6 Varianten)
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** nein (nachträglich, erster Test am 19.11.2026)

## 30 Cross-Asset
- **Bereich:** Gold-Signale
- **Idee:** In Gold nur, wenn Gold im Aufwärtstrend ist und andere Märkte das bestätigen (schwacher Dollar, fallende Zinsen, nervöse Aktienmärkte).
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: Anleger, die nur auf den Goldkurs schauen und die Lage der anderen Märkte zu spät einpreisen.
- **Was die Idee widerlegt:** Die Bestätigung durch andere Märkte bringt nichts gegenüber dem Gold-Trend allein.
- **Varianten (fest):** mindestens 1, 2 oder 3 Bestätigungen, Fenster 20, 60 oder 120 Tage (9 Varianten)
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** nein (nachträglich, erster Test am 19.11.2026)

## 31-35 Makro-Score
- **Bereich:** Makro
- **Idee:** Gold halten, wenn die Wirtschaftsdaten für Gold sprechen (hohe Inflation, schwaches Wachstum, lockere Notenbank), sonst Cash. Benutzt werden nur Daten, die an dem Tag schon veröffentlicht waren.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: Anleger, die neue Wirtschaftsdaten nur langsam in ihre Gold-Position übernehmen.
- **Was die Idee widerlegt:** Der Score sagt die Goldrendite der Folgezeit nicht besser voraus als Zufall.
- **Varianten (fest):** alle Signale zusammen, nur Inflation, nur Wachstum oder nur Notenbank (4 Varianten)
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** nein (nachträglich, erster Test am 19.11.2026)

## 81-90 Prognosemodell
- **Bereich:** Prognosemodelle (die Modellkette als eine Regel für Gold, siehe `modelle/regel.py`)
- **Idee:** Zwei Modelle lernen aus Kursmerkmalen, Nachbarmärkten, Marktphasen und der Stellung der sieben Gold-Signale, ob Gold in fünf Handelstagen höher steht. Gehandelt wird nur an Tagen, an denen drei Dinge zusammenkommen: Die Wahrscheinlichkeit liegt deutlich über 50 %, beide Modelle sind sich einig, und frühere, ähnlich sichere Prognosen lagen nachweislich öfter richtig als stumpfes Raten. An allen anderen Tagen bleibt die Regel in Cash.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: dieselben Gegenspieler wie bei den einzelnen Signalen. Das Modell erfindet keinen neuen Vorteil. Es gewichtet nur vorhandene Hinweise und schweigt, wenn sie nicht reichen.
- **Was die Idee widerlegt:** Das Modell enthält sich fast immer (dann gibt es nichts zu handeln), oder die wenigen Signale sind in den Testjahren nicht besser als zufällig verschobenes Timing.
- **Vorwissen:** Auf künstlichen Zufallskursen enthält sich die Kette an allen Tagen. So soll es sein. Bekannt sind die schwachen Einzelergebnisse der sieben Gold-Signale vom 19.11.2026. Die Kette selbst ist, soweit bekannt, noch nie mit echten Kursen gelaufen. Sie wurde festgelegt, ohne echte Ergebnisse zu sehen. Anders als im Bericht `modelle.starten` wird am Ende kein Modell nach dem Gesamtergebnis ausgesucht, es gilt immer das Ensemble.
- **Erwartung vor dem Test:** Wahrscheinlich fast nur Enthaltung und deshalb kein Bestehen.
- **Varianten (fest):** genau eine: Prognose über 5 Handelstage, logistische Regression und Gradient Boosting, Kalibrierung, Ensemble, Enthaltung mit den Standard-Regeln
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** ja

## 56 Konflikt-Index
- **Bereich:** Geopolitik
- **Idee:** Gold gilt als sicherer Hafen. Gold halten, wenn die Zahl schwerer Konfliktmeldungen deutlich über dem Normalen liegt.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: Anleger, die in Krisen erst nach Tagen in Gold umschichten.
- **Was die Idee widerlegt:** Gold steigt nach Konflikt-Spitzen nicht stärker als sonst. Dann ist die Nachricht schon im Kurs, wenn der Index sie zeigt.
- **Varianten (fest):** Schwelle 0,5, 1,0 oder 2,0 (3 Varianten)
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** ja (bis 20.11.2026 nie mit echten Kursen getestet, die GDELT-Daten fehlen noch)

## 75a Trockenfracht-Trend
- **Bereich:** Alternative Daten
- **Idee:** Im Fracht-Fonds BDRY bleiben, solange sein Kurs über dem eigenen Durchschnitt liegt. Frachtraten laufen in langen Wellen.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: Reeder und Verlader, die sich gegen Preisänderungen absichern und dafür zahlen.
- **Was die Idee widerlegt:** Nach Kosten nicht besser als zufälliges Timing. Achtung: BDRY gibt es erst seit 2018, das sind sehr wenige Testjahre.
- **Varianten (fest):** Durchschnitt über 20, 50 oder 100 Tage (3 Varianten)
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** nein (nachträglich, erster Test am 19.11.2026)

## 75b Fracht-Rezession Cass
- **Bereich:** Alternative Daten
- **Idee:** Werden in den USA weniger Güter verschickt als im Vorjahr, schwächelt die Wirtschaft. Dann raus aus US-Aktien, sonst investiert.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: Anleger, die Konjunkturdaten aus der Realwirtschaft später beachten als Kursdaten.
- **Was die Idee widerlegt:** Die Regel ist in den Testjahren nicht besser als Aktien zu halten.
- **Varianten (fest):** Glättung 1 oder 3 Monate, Schwelle 0 oder −3 % (4 Varianten)
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** nein (nachträglich, erster Test am 19.11.2026)

## 76a Oel-Lager-Ueberraschung
- **Bereich:** Alternative Daten
- **Idee:** Sinken die US-Öllager stärker als zu dieser Jahreszeit üblich, ist Öl knapper als gedacht. Dann in den Öl-Fonds USO.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: Marktteilnehmer, die die wöchentlichen Lagerdaten nicht sofort verarbeiten. Das ist unwahrscheinlich, weil Profis diese Zahl im Sekundentakt handeln.
- **Was die Idee widerlegt:** Kein Vorteil gegenüber Zufall an den Tagen nach der Veröffentlichung.
- **Varianten (fest):** 1 oder 4 Wochen, Schwelle 0 oder 0,5 (4 Varianten)
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** nein (nachträglich, erster Test am 19.11.2026)

## 76b Oel-Knappheit
- **Bereich:** Alternative Daten
- **Idee:** Liegen die Öllager unter dem Normalwert der Jahreszeit, ist Öl knapp. Dann in den Öl-Fonds USO.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: Verbraucher, die sich in knappen Zeiten teuer absichern.
- **Was die Idee widerlegt:** Kein Vorteil gegenüber Zufall. Achtung: USO verliert über lange Zeit Wert, weil der Fonds seine Terminkontrakte ständig erneuern muss.
- **Varianten (fest):** Schwelle 0, 3 oder 6 % unter Normal (3 Varianten)
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** nein (nachträglich, erster Test am 19.11.2026)

## 76c Erdgas-Knappheit
- **Bereich:** Alternative Daten
- **Idee:** Liegen die Erdgaslager unter dem Normalwert der Jahreszeit, ist Gas knapp. Dann in den Erdgas-Fonds UNG.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: Versorger, die sich vor dem Winter teuer absichern müssen.
- **Was die Idee widerlegt:** Kein Vorteil gegenüber Zufall. Achtung: UNG verliert über lange Zeit stark an Wert (gleicher Grund wie bei USO).
- **Varianten (fest):** Schwelle 0, 5 oder 10 % unter Normal (3 Varianten)
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** nein (nachträglich, erster Test am 19.11.2026)

## 78a Kaelte-Anomalie
- **Bereich:** Alternative Daten
- **Idee:** Ist es im Heizwinter in den USA deutlich kälter als normal, wird mehr Gas verbraucht. Dann in den Erdgas-Fonds UNG.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: niemand dauerhaft. Wetterdaten sind öffentlich und werden von Profis sofort gehandelt. Die Idee ist deshalb schwach.
- **Was die Idee widerlegt:** Kein Vorteil gegenüber Zufall an den Tagen nach einer Kältephase.
- **Varianten (fest):** 7 oder 14 Tage, Schwelle 0 oder 15 (4 Varianten)
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** ja (bis 20.11.2026 nie mit echten Kursen getestet, der Abruf der Wetterdaten ist am 19.11.2026 gescheitert)

## 78b Hitze und Duerre im Maisguertel
- **Bereich:** Alternative Daten
- **Idee:** Hitze und Trockenheit im Sommer schaden der Maisernte. Dann in den Mais-Fonds CORN.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: niemand dauerhaft, aus demselben Grund wie bei der Kälte-Regel.
- **Was die Idee widerlegt:** Kein Vorteil gegenüber Zufall in den Wochen nach einer Hitzephase.
- **Varianten (fest):** 30 Tage, Schwelle 0,5 oder 1,5 (2 Varianten)
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** ja (bis 20.11.2026 nie mit echten Kursen getestet, der Abruf der Wetterdaten ist am 19.11.2026 gescheitert)

## 79 Suchinteresse *
- **Bereich:** Alternative Daten
- **Idee:** Steigt das Suchinteresse für einen Begriff ungewöhnlich stark, wächst die Aufmerksamkeit für den passenden Markt. Dann wird dort investiert.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: Privatanleger, die erst nach der großen Aufmerksamkeit kaufen. Es kann auch genau umgekehrt sein, die Richtung ist unklar.
- **Was die Idee widerlegt:** Kein Vorteil gegenüber Zufall in den Wochen nach einem Anstieg des Suchinteresses.
- **Varianten (fest):** Schwelle 0 oder 1 je Begriff (2 Varianten)
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** ja (bis 20.11.2026 nie mit echten Kursen getestet, es gibt noch keine eigenen Suchdaten)

# Risiko-Schicht

Die Risiko-Schicht ist keine Handelsregel. Für sie gilt trotzdem dasselbe: erst aufschreiben, dann messen. Jede Fassung der Risiko-Schicht, die mit echten Kursen gemessen wird, steht hier, bevor sie gemessen wird.

## Risiko-Schicht: Notbremse
- **Bereich:** Risiko-Schicht (`risiko.py`, `backtest_mit_risiko.py`, `paper_trading_mt5.py`), keine Handelsregel
- **Idee:** Der Stop soll nur noch eine Notbremse sein. Er bleibt dort, wo er beim Kauf lag (3 ATR unter dem Kaufkurs), und wird nicht mehr jeden Abend nachgezogen. Löst er aus, wird 14 Handelstage lang nicht neu gekauft. Danach darf wieder gekauft werden, wenn die Regel noch „investiert“ sagt. Bisher galt die Sperre so lange, bis die Regel einmal „raus“ gesagt hatte.
- **Warum 14 Handelstage:** So lang ist das Fenster, über das die ATR gemessen wird (die übliche Tagesschwankung, aus ihr ergeben sich Stop-Abstand und Positionsgröße). Nach 14 Handelstagen steckt der Kurssturz ganz in der neuen Messung, der nächste Kauf passt also zur neuen Lage. Die Zahl ist damit keine neue Stellschraube. Sie wird nicht an den Kursen ausprobiert.
- **Wer verliert das Geld, und warum hört er nicht auf:** Niemand. Das ist kein Handelsvorteil. Die Schicht soll die Regel nur schützen und nicht aus ihr eine andere Regel machen.
- **Was die Idee widerlegt:** Gemessen wird wie in der Diagnose (SPY, QQQ, GLD, TLT, 18.10.2005 bis 30.06.2022, der Holdout bleibt zu) gegen die einfache Regel SMA 200. Die Notbremse ist widerlegt und wird nicht Standard, wenn auch nur einer dieser drei Punkte zutrifft: (1) Sie ist im Mittel zu weniger als 80 % so stark investiert wie die einfache Regel. (2) Ihr größter Rückgang ist um mehr als 3 Prozentpunkte schlechter als der der einfachen Regel. (3) Ihr Ertrag pro Jahr liegt um mehr als 2 Prozentpunkte unter dem der einfachen Regel.
- **Vorwissen:** Die Notbremse wurde NACH einem Blick auf echte Ergebnisse gewählt. Die Diagnose vom 20.11.2026 hat auf genau diesen Daten gezeigt: einfache Regel +5,90 % pro Jahr, größter Rückgang -13,85 %, 72 % investiert. Risiko-Schicht wie sie ist: -0,72 %, -17,83 %, 11 %. Ohne Sperre nach einem Stop: +3,79 %. Stop nicht nachgezogen: +1,37 %. Ganz ohne Stops: +4,63 %, -13,13 %, 64 %. Die drei Grenzen oben sind in Kenntnis dieser Zahlen gesetzt. Die Notbremse selbst (fester Stop zusammen mit kurzer Sperre) wurde noch nie gerechnet.
- **Bekannte Schwäche:** Nach einem langen Anstieg liegt der feste Stop weit unter dem Kurs. Läuft der Abendlauf wochenlang nicht, schützt er dann nur noch den Einsatz und nicht die Gewinne. Diese Schwäche sieht die Messung nicht, weil dort die Regel jeden Abend rechnet.
- **Varianten (fest):** genau eine. Stop nicht nachziehen, Sperre 14 Handelstage. Alles andere bleibt, wie es ist (Stop-Abstand 3 ATR, 1 % Risiko je Kauf, Budgets, Verlust-Sperren). Geändert durch den Nachtrag unten: Dazu kommt, wie zwei Budgets das Stop-Risiko zählen.
- **Nachtrag vom 2026-11-20, vor der ersten Messung:** Beim Bauen mit künstlichen Kursen ist ein Denkfehler in diesem Eintrag aufgefallen. Zwei Budgets der Risiko-Schicht rechnen mit dem „Stop-Risiko“ jeder offenen Position: Alle Stop-Risiken zusammen dürfen höchstens 5 % des Kontos sein, die eines Klumpens ähnlich laufender Werte höchstens 2 %. Als Stop-Risiko zählt bisher der Abstand vom aktuellen Kurs zum Stop. Solange der Stop nachgezogen wird, bleibt das rund 1 % je Position. Bleibt der Stop am Kauf liegen, wächst es mit jedem Kursgewinn. Eine Position von 30 % des Kontos füllt nach rund 14 % Kursanstieg das ganze Budget von 5 % allein, und neue Käufe sind gesperrt. Mit künstlichen Kursen fielen dadurch je nach Kursreihe 10 bis 26 % aller Wert-Tage mit Kaufsignal weg. Das wäre eine neue, versteckte Regel („nichts Neues kaufen, solange alte Positionen im Gewinn liegen“) und widerspricht der Idee oben. Deshalb gehört zur Notbremse ein dritter Punkt: Für diese beiden Budgets zählt nur der Einsatz, also der Abstand vom Kaufkurs zum Stop. Liegt der Kurs schon unter dem Kaufkurs, zählt nur noch der Rest bis zum Stop. Die drei Grenzen bleiben, wie sie sind. Was dadurch wegfällt: Bisher begrenzten die Budgets, wie viel das Konto von heute aus verliert, wenn alle Stops zugleich greifen. Mit der Notbremse begrenzen sie nur noch den Verlust des Einsatzes. Kursgewinne schützt dann allein das Verkaufssignal der Regel. Ehrlich dazu: Dieser Nachtrag macht es wahrscheinlicher, dass die Notbremse die Grenzen einhält. In der Diagnose vom 20.11.2026 stand schon „Stop nicht nachgezogen: 38 % investiert bei nur 13 Stops“. Das passt zu diesem Fehler, er wurde beim Aufschreiben übersehen. Neue echte Zahlen sind seit dem Eintrag nicht dazugekommen. Zum Vergleich wird die Fassung ohne diesen Nachtrag mitgerechnet und im Bericht gezeigt. Sie entscheidet nichts und ist der vierzehnte Versuch an diesen Daten.
- **Zählt als Versuch:** ja. An denselben Daten wurden schon die Risiko-Schicht, wie sie ist, zehn Fassungen mit je einem abgeschalteten Baustein und eine Gegenprobe ganz ohne Bausteine gemessen. Die Notbremse ist der dreizehnte Versuch.
- **Was ein bestandener Test bedeutet:** nur, dass die Schicht die Regel auf diesen Daten nicht mehr stark verändert. Er zeigt nicht, dass sie in Zukunft schützt. Dafür gibt es nur neue Zeit: das Paper Trading. Standard wird die Notbremse erst nach Awas ausdrücklichem Ja.
- **Aufgeschrieben am:** 2026-11-20
- **Vor dem ersten Test mit echten Kursen festgelegt:** nein (nachträglich: nach der Diagnose vom 20.11.2026 gewählt. Diese Fassung selbst hat noch keine echten Kurse gesehen)
- **Ergebnis der Messung vom 2026-11-20:** nicht widerlegt. Notbremse +4,96 % pro Jahr, größter Rückgang -12,68 %, im Mittel 65 % investiert, 7 Stops. Einfache Regel: +5,90 %, -13,85 %, 72 %. Alle drei Grenzen sind eingehalten (investiert 91 % der einfachen Regel, Rückgang 1,17 Punkte besser, Ertrag 0,94 Punkte darunter). Ohne den Nachtrag: +3,00 %, 43 % investiert, Grenze 1 und Grenze 3 verletzt. Der Nachtrag hat das Ergebnis also entschieden. Awa hat die Notbremse danach am 2026-11-20 für das Paper Trading im Demokonto eingeschaltet (`RISIKO_FASSUNG = "notbremse"` in `paper_trading_mt5.py`). Die Grenzen wurden nicht verschoben.
