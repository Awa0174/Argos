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

# Studien

Eine Studie ist keine Handelsregel. Sie misst, wie Märkte auf eine ganze Familie von Ereignissen reagieren, oder wie sich eine Regel gegen eine Referenz schlägt, und sagt, ob daraus eine Regel werden kann oder ob eine Regel einen belegten Vorteil hat. Für Studien gilt dasselbe wie für Regeln: erst aufschreiben, dann rechnen. Der Eintrag steht hier, bevor die Studie echte Kurse sieht. Was nicht hier steht, entscheidet nichts. `regeln_pruefen.py` liest diese Einträge mit, prüft aber keine Regel dazu, denn kein Regelname beginnt mit „Studie:“. Womit gerechnet wird, steht im Eintrag der Studie (Öl-Studie: `python -m ereignisse.oel_studie`, Anleitung `ereignisse/ANLEITUNG_EREIGNISSE.md`).

## Studie: Öl-Angebotsschocks
- **Bereich:** Ereignisstudie (`ereignisse/`), keine Handelsregel. Erste Studie aus dem Fahrplan vom 21.11.2026.
- **Frage:** Wie reagieren Ölproduzenten und Airlines, wenn bekannt wird, dass weniger Öl gefördert wird? Bleibt nach dem ersten Kurs, zu dem man nach der Nachricht handeln konnte, noch eine Bewegung übrig, die nach Kosten etwas bringt?
- **Idee:** Wird weniger Öl gefördert, steigt der Ölpreis. Ölproduzenten verdienen dann mehr, Airlines zahlen mehr für Treibstoff. Arbeiten Anleger solche Nachrichten nur langsam in die Kurse ein, steigen die Ölproduzenten (XLE) nach dem ersten handelbaren Kurs noch einige Tage stärker als der Markt, und die Airlines (JETS) fallen weiter. Wer dann kauft, verdient an dieser Nachbewegung.
- **Wer verliert das Geld, und warum hört er nicht auf:** Vermutung: Anleger, die breite Fonds halten und den Ölmarkt nicht verfolgen, und Fonds, die nur in festen Abständen umschichten. Ehrlich: OPEC-Beschlüsse sind sehr bekannte Nachrichten, die Profis in Sekunden handeln. Dass danach noch etwas übrig bleibt, ist eher unwahrscheinlich.
- **Familie A, Kürzungen (Hauptfamilie):** Jede Bekanntgabe ab dem 01.01.2000, mit der (A1) die OPEC-Konferenz oder das gemeinsame Treffen von OPEC und Nicht-OPEC-Ländern (OPEC+) die gemeinsame Fördermenge oder Förderobergrenze senkt, oder (A2) Saudi-Arabien allein oder mehrere OPEC+-Länder gemeinsam eine freiwillige Kürzung zusätzlich zur geltenden Vereinbarung ankündigen. Die Kürzung muss mindestens 0,1 Millionen Barrel pro Tag betragen und neu sein: Sie legt zum ersten Mal eine Menge fest oder senkt eine geltende Menge weiter. Nicht neu sind: die Verlängerung einer geltenden Kürzung, die Bestätigung eines schon angekündigten Plans und die Umsetzung eines früheren Beschlusses. Ist ein Beschluss an eine Bedingung geknüpft, zählt der Tag, an dem er zum ersten Mal bekannt wurde, nicht der Tag der Bestätigung. Beleg ist die Pressemitteilung der OPEC oder des saudischen Energieministeriums, ersatzweise zwei voneinander unabhängige Nachrichtenquellen.
- **Familie G, Erhöhungen (Gegenprobe):** Dieselben Quellen und dieselben Regeln, aber die Fördermenge oder Förderobergrenze steigt um mindestens 0,1 Millionen Barrel pro Tag. Dazu zählt auch die erste Ankündigung, eine geltende Kürzung vorzeitig zu beenden. Nicht dazu zählt das planmäßige Auslaufen einer Kürzung und jeder einzelne Schritt eines schon beschlossenen Stufenplans. Ist die Idee richtig, zeigen die Kurse hier in die Gegenrichtung.
- **Familie L, Lieferausfälle (Nebenfamilie):** Ein plötzlicher Ausfall von Förderung oder Ausfuhr von mindestens 1 Million Barrel pro Tag durch Angriff, Krieg, Streik, Unglück oder Sanktion, mit Menge belegt von der EIA oder der IEA. Der Zeitpunkt ist die erste Meldung über das Ereignis selbst. Stürme zählen nicht, weil der Ausfall vorher absehbar ist und sich kein klarer Zeitpunkt festlegen lässt. Diese Familie ist schwerer nach fester Regel zu sammeln. Sie wird gezeigt und entscheidet nichts.
- **Fallbeispiel:** Der 24.02.2022 (Russland greift die Ukraine an) wird als einzelner Fall mit eigenem Chart gezeigt. Er zählt nur dann in einer Familie mit, wenn er deren Regel erfüllt.
- **Wie die Liste entsteht:** Zuerst steht diese Regel im Repo, dann wird die Liste gesammelt, ohne einen Kurs anzusehen. Jeder Kandidat kommt mit Quelle entweder in `ereignisse/oel_register.csv` oder mit Grund in `ereignisse/oel_verworfen.csv`. Unklare Fälle gehören zu den verworfenen. Gerechnet wird mit ihnen nur zur Kontrolle (Nebenzahl). Ändert sich die Liste, nachdem Kurse gerechnet wurden, steht die Änderung im Bericht, und beide Fassungen zählen als Versuch.
- **Zeitpunkt:** Jedes Ereignis hat ein Zeitfenster, in dem die Nachricht öffentlich wurde (`bekannt_ab` bis `bekannt_bis`). Ist nur das Datum bekannt, reicht das Fenster über den ganzen Tag. Bezugskurs ist der letzte Schlusskurs in New York vor dem Fenster. Der erste handelbare Kurs liegt mindestens 15 Minuten nach dem Ende des Fensters: die Eröffnung um 9:30, wenn die Nachricht bis 9:15 da war; sonst der Schlusskurs desselben Tages, wenn sie bis 15:35 da war (Annahmeschluss für Schlusskurs-Orders 15:50, an verkürzten Tagen 12:50 und damit 12:35); sonst die nächste Eröffnung. Handelstage und verkürzte Tage kommen aus dem Börsenkalender der NYSE in `ereignisse/kalender.py`. Liegen zwei Ereignisse (gleich welcher Familie) weniger als 20 Handelstage auseinander, zählt nur das frühere.
- **Messung:** Kurse mit Dividenden (bereinigt), Markt ist SPY. Marktbereinigt heißt: Rendite des Fonds minus Beta mal Rendite von SPY über genau dieselbe Zeit. Das Beta kommt aus 250 Handelstagen (mindestens 120), die 10 Handelstage vor dem Bezugskurs enden. Kein Alpha. Getrennt gemessen werden die Lücke (Bezugskurs bis erster handelbarer Kurs, nicht handelbar) und der handelbare Teil (erster handelbarer Kurs bis zum 1., 5. und 20. Schlusskurs danach). Fonds: XLE (Ölproduzenten, seit 1998), XOP (Förderer, seit 2006), JETS (Airlines, seit 2015). Chart: Tag -5 bis +20, Mittelwert und Median je Familie, Lücke und handelbarer Teil sichtbar getrennt.
- **Hauptzahl (entscheidet allein):** Familie A, XLE, marktbereinigte Rendite vom ersten handelbaren Kurs bis zum 5. Schlusskurs danach, im Mittel über die Ereignisse, nach Kosten. Kosten: zwei Rundreisen nach `validierung.KostenModell()` (die Position und die Absicherung gegen den Markt), zusammen 0,52 %. p-Wert: Vorzeichen-Tausch-Test des Mittelwerts, zweiseitig. Er bleibt gültig, wenn die Kurse nach einem Ereignis stärker schwanken als sonst. Zur Kontrolle daneben der Vorzeichentest (wie viele Ereignisse liegen über null).
- **Was die Idee widerlegt:** Die Hauptzahl ist nach Kosten nicht größer als null, oder ihr p-Wert ist 0,05 oder größer. Dann gibt es nach dem ersten handelbaren Kurs keinen belegten Vorteil, und aus dieser Studie wird keine Handelsregel gebaut. Mit weniger als 12 Ereignissen in Familie A gibt es kein Urteil, nur eine Beschreibung.
- **Nebenzahlen (entscheiden nichts):** XOP und JETS, 1 und 20 Tage, die Lücke, die Familien G und L, der Vergleich A gegen G (Unterschied der Mittelwerte, Test durch Vertauschen der Familien) und alles mit den verworfenen Kandidaten. Ihre p-Werte stehen mit Holm-Korrektur im Bericht. Für jede Zahl stehen Stichprobe, Mittelwert, Median, Streuung, Anteil über null und die Gegenbeispiele da.
- **Holdout:** Gesammelt wird bis heute, gerechnet nur mit den Ereignissen vor dem 05.07.2022. Alles ab dem 05.07.2022 ist weggeschlossen. Das ist dieselbe Grenze wie im ersten Echtdaten-Backtest. Das Programm schneidet alle Kurse vor dieser Grenze ab, ein Ereignis zählt nur, wenn sein ganzes Fenster bis Tag +20 davor endet. Geöffnet wird der Holdout erst, wenn das Ergebnis auf den Entwicklungsdaten aufgeschrieben ist, einmal, und nur mit Awas ausdrücklichem Ja. Dann wird dieselbe Hauptzahl ohne jede Änderung auf den Ereignissen ab 05.07.2022 gerechnet.
- **Vorwissen:** Kein Kurs von XLE, XOP oder JETS wurde für diese Studie gerechnet oder angesehen. Claude kennt aus dem Training ungefähr, wie Öl und Ölaktien auf einzelne bekannte Ereignisse reagiert haben (zum Beispiel den Angriff auf Abqaiq 2019 oder den 24.02.2022), nicht aber die marktbereinigte Bewegung ab dem ersten handelbaren Kurs. Aus der Forschung ist bekannt, dass OPEC-Ankündigungen den Ölpreis vor allem am Tag selbst bewegen (zum Beispiel Känzig 2021). Die Bestandsaufnahme vom 21.11.2026 hat mit künstlichen Kursen gezeigt, dass die alte Ereignisstudie eine Reaktion in der Kurslücke als handelbar ausgibt. Deshalb werden Lücke und handelbarer Teil hier getrennt.
- **Erwartung vor dem Test:** Wahrscheinlich steckt fast die ganze Reaktion in der Lücke, und die Hauptzahl ist nach Kosten nicht größer als null. Familie A hat bis Mitte 2022 vermutlich nur 15 bis 25 Ereignisse, JETS davon nur wenige. Ein negatives Ergebnis ist ein abgeschlossenes Ergebnis.
- **Varianten (fest):** genau eine Hauptzahl mit den Werten oben. Jede spätere Änderung (anderes Fenster, andere Kosten, andere Liste) ist ein neuer Versuch und steht als solcher im Bericht.
- **Zählt als Versuch:** ja, als erster Versuch dieser Studie.
- **Aufgeschrieben am:** 2026-11-22
- **Vor dem ersten Test mit echten Kursen festgelegt:** ja
- **Ergebnis der Messung vom 2026-11-22:** widerlegt. Lauf S261122-150456-e221 auf dem Laptop mit den Yahoo-Kursen vom 22.11.2026, Holdout vor der Rechnung abgeschnitten (Bericht `ereignisse/ergebnisse/oel_S261122-150456-e221.md`). Hauptzahl: Familie A, XLE, 5 Tage, nach Kosten -1,26 % im Mittel bei 17 Ereignissen, p = 0,343 (Vorzeichen-Tausch), Vorzeichentest p = 0,629. Ohne Kosten -0,74 %, Median +0,66 %, 10 von 17 Ereignissen über null, das schlechteste -15,1 %, das beste +7,0 %. Auch ohne das schlechteste Ereignis bliebe nach Kosten -0,37 % (nur zur Beschreibung, kein eigener Test). Die Lücke, die man nicht handeln kann, lag bei XLE im Mittel bei +0,05 %. Keine Nebenzahl liegt nach Holm unter 0,05, die kleinste ist 0,233 (Erhöhungen mit den verworfenen Kandidaten, XLE, 1 Tag, gegen die Idee). Der Vorlauf S261122-150316-04d2 mit den Kursen vom 21.11.2026 ergab dieselben Zahlen. Liste, Code und Kosten waren gleich, es bleibt ein Versuch. Die Erwartung vor dem Test traf bei der Hauptzahl zu, nicht aber bei der Lücke: Auch dort ist bei XLE kaum eine Reaktion zu sehen. Aus dieser Studie wird keine Handelsregel gebaut, und keine Nebenzahl wird nachträglich zur Regel. Der Holdout bleibt zu: Bei einem Nein auf den Entwicklungsdaten gibt es nichts zu bestätigen, und die Daten ab 05.07.2022 bleiben frisch für spätere, vorab festgelegte Ideen. Geöffnet würde er nur mit Awas ausdrücklichem Ja. Danach haben drei unabhängige Prüfer den Rechenweg mit künstlichen Kursen im Yahoo-Format nachgerechnet, mit eingepflanztem Effekt, Dividenden, Splits und Unsinn im Holdout. Sie fanden keinen Fehler, der die Zahlen verfälscht.

## Studie: Trend-Korb gegen gehaltenen Korb
- **Bereich:** Vergleichsstudie (`referenz/`), keine neue Handelsregel. Verbesserung 7 aus dem Fahrplan vom 21.11.2026 („Trend-Korb als Referenz“). Gerechnet wird mit `python -m referenz.trendkorb_studie`. Untersucht wird die Regel „Trend-Korb (10 Maerkte)“ aus `trendkorb.py`, genau so, wie sie im Eintrag „Trend-Korb“ oben steht.
- **Frage:** Bringt die Trendregel im Trend-Korb nach Kosten mehr Ertrag pro Schwankung als derselbe Korb ohne Trendregel? Und wie sehen Ertrag und größter Rückgang bei ähnlicher Schwankung aus, verglichen mit einer vorab festgelegten Mischung aus Korb und Cash?
- **Idee:** Am ersten Handelstag jedes Monats sieht die Regel nach. Liegt der Schlusskurs eines Marktes dann nicht über seinem 200-Tage-Schnitt, bleibt sein Platz bis zum nächsten Monatsersten Cash. Hält ein Abwärtstrend länger an, spart das mehr Verlust, als die verpassten Erholungen und die Kosten der Wechsel kosten. Über zehn verschiedene Märkte soll sich das zu einem besseren Verhältnis von Ertrag zu Schwankung summieren, als es derselbe Korb ohne Timing hat.
- **Wer verliert das Geld, und warum hört er nicht auf:** wie im Eintrag „Trend-Korb“ oben, dort steht auch, warum sie nicht aufhören.
- **Kurse:** die zehn Märkte aus `trendkorb.MAERKTE` (SPY, IWM, EFA, EEM, VNQ, IEF, TLT, LQD, GLD, DBC). Je Markt gilt der neueste Abruf im Archiv von `echtdaten/`, der bis einschließlich 21.11.2026 geholt wurde (`echtdaten.quellen.kurse_aus_archiv(markt, "2026-11-21")`). Abrufzeit, Prüfsumme und Quelle jedes Abrufs stehen im Bericht, die Kurse werden mit dem Laufzettel eingefroren. Reihenfolge je Markt: zuerst alles ab dem 05.07.2022 abschneiden, dann Open und Close mit dem Faktor Adj Close / Close bereinigen (Dividenden sind enthalten, der 200-Tage-Schnitt und die Entscheidung rechnen mit den bereinigten Schlusskursen, so wie `trendkorb.lade` über Yahoo), dann nur Tage behalten, an denen alle zehn Märkte einen Kurs haben (`trendkorb.angleichen`), ab dem ersten Kurs von DBC bei Yahoo (06.02.2006, `trendkorb.START`). Die Studie bricht ohne Ergebnis ab, wenn ein Abruf nicht von Yahoo stammt (zum Beispiel Stooq ohne Dividenden), wenn an einem Tag vom 06.02.2006 bis zum 04.07.2022 Adj Close fehlt oder ein Open, Close oder Adj Close nicht größer als null ist, oder wenn zwischen dem 06.02.2006 und dem 01.07.2022 mehr als 20 Handelstage der NYSE (`ereignisse/kalender.py`) als gemeinsamer Kurstag fehlen.
- **Die drei Körbe:** (1) Trend-Korb: `trendkorb.strategie` mit 200 Tagen, je Markt ein Zehntel des Kontos. (2) Gehaltener Korb: `trendkorb.korb_halten`, immer alle zehn Märkte zu je einem Zehntel. (3) Mischung: 70 % gehaltener Korb und 30 % Cash, also je Markt 7 % des Kontos. Die 70 % sind gewählt, ohne diesen Korb mit echten Kursen zu rechnen, aber in Kenntnis echter Zahlen zu SMA 200 auf einzelnen Märkten: Die einfache Regel war auf SPY, QQQ, GLD und TLT im Mittel zu 72 % investiert, auf SPY allein 79 % und auf GLD 65 % der Zeit (siehe Vorwissen).
- **Ausführung und Kosten:** wie überall im Projekt. `validierung.simuliere` mit Ausführung zur Eröffnung des nächsten Handelstags, über alle gemeinsamen Kurstage vor dem 05.07.2022. Kosten nach `validierung.KostenModell()` mit den Standardwerten: 0,12 % des gehandelten Anteils je Seite plus eine feste Gebühr von 1 je Order bei einem Konto von 10.000. Cash bringt 0 % Zins, so wie auf dem Demokonto. `validierung.simuliere` setzt alle drei Körbe jeden Tag ohne Kosten auf ihre festen Anteile zurück. Das gilt für alle drei gleich.
- **Messfenster:** vom 261. gemeinsamen Kurstag (vorher gibt es den 200-Tage-Schnitt noch nicht sicher, `trendkorb.VORLAUF` = 260) bis zum letzten gemeinsamen Kurstag vor dem 05.07.2022. Erwartet: 20.02.2007 bis 01.07.2022, rund 3870 Messtage, etwa 15 Jahre. Weichen die Tage ab, steht das im Bericht. Alle drei Körbe werden über genau dieselben Tage gemessen. Die Käufe zu Beginn liegen bei allen drei vor dem Messfenster.
- **Hauptzahl (entscheidet allein):** der Sharpe-Unterschied Trend-Korb minus gehaltener Korb, beide nach Kosten, aus den Tagesrenditen im Messfenster, auf das Jahr gerechnet (Wurzel aus 252), ohne Abzug eines Zinses. Gerechnet mit `validierung.vorteil_gegen(trend, halten, durchlaeufe=2000, block=20, seed=0)`: Die Hauptzahl ist dessen `sharpe_jahr`, der p-Wert dessen `p_wert`. Das ist ein gepaarter Block-Bootstrap mit Blöcken von 20 Handelstagen. Der p-Wert ist der Anteil der Bootstrap-Unterschiede, die 0 oder kleiner sind (einseitig: ist der Trend-Korb besser?). Er kann genau 0 sein.
- **Was die Idee widerlegt:** Der Sharpe-Unterschied ist nach Kosten nicht größer als null, oder sein p-Wert ist 0,05 oder größer. Dann hat die Trendregel im Korb auf den Entwicklungsdaten keinen belegten Vorteil gegen den gehaltenen Korb, und die Idee gilt in dieser Studie als widerlegt. Mit weniger als 2520 Messtagen (10 Jahre) gibt es kein Urteil, nur eine Beschreibung.
- **Nebenzahlen (entscheiden nichts):** (a) Für alle drei Körbe Sharpe, Ertrag pro Jahr, Schwankung pro Jahr und größter Rückgang (`validierung.kennzahlen` im Messfenster), dazu Kosten pro Jahr und Zahl der Orders, beides nur über die Tage des Messfensters. Für den Trend-Korb dazu der mittlere investierte Anteil und der Anteil der Tage, an denen er ganz, teilweise oder gar nicht investiert ist, jeweils aus den tatsächlich gehaltenen Gewichten. (b) Trend-Korb gegen Mischung: Unterschied bei Sharpe, Ertrag pro Jahr und größtem Rückgang, und das Verhältnis der Schwankungen. Ist die Schwankung der Mischung um mehr als 25 % größer oder kleiner als die des Trend-Korbs, steht im Bericht, dass die Mischung nicht ähnlich genug schwankt. Einen eigenen p-Wert gibt es hier nicht: Weil Cash keinen Zins bringt, ist der Sharpe der Mischung fast derselbe wie der des gehaltenen Korbs, der Test wäre die Hauptzahl noch einmal. (c) Zufalls-Timing: `validierung.zufallstest(kurse, gewichte, validierung.KostenModell(), durchlaeufe=300, seed=0)`. Dabei sind `gewichte` die Gewichte von `trendkorb.strategie` aus allen Kursen vor dem 05.07.2022, und Kurse und Gewichte sind auf die Tage des Messfensters zugeschnitten. Die Simulation beginnt dabei am ersten Messtag neu, ihr Sharpe ist deshalb nicht genau die Hauptzahl. Das ist die einzige Nebenzahl mit p-Wert. (d) Der Sharpe-Unterschied, gerechnet wie die Hauptzahl, wenn beide Körbe mit doppelten Kosten rechnen (`KostenModell().mal(2)`). (e) Der Sharpe-Unterschied, gerechnet wie die Hauptzahl, aus denselben Tagesrenditen in drei Teilzeiten: erster Messtag bis 31.12.2011, 01.01.2012 bis 31.12.2016, 01.01.2017 bis letzter Messtag. (d) und (e) ohne p-Wert.
- **Holdout:** Alle Kurse ab dem 05.07.2022 schneidet das Programm ab, bevor es irgendetwas rechnet. Das ist dieselbe Grenze wie in der Öl-Studie. Diese Studie rechnet nie auf Kursen ab dem 05.07.2022, auch nicht nach ihrem Ergebnis. `regeln_pruefen.py` legt für die Regel „Trend-Korb (10 Maerkte)“ eine eigene Grenze bei den letzten 20 % der Tage. Sie liegt heute um Ende September 2022 und wandert mit jedem neuen Abruf nach hinten. Ob die Regel je Kurse ab ihrer Grenze sieht, entscheidet allein die Tür `python regeln_pruefen.py --holdout`, also erst nach allen fünf Prüfungen und nur mit Awas ausdrücklichem Ja. Diese Studie ist keine zweite Tür.
- **Verhältnis zu den fünf Prüfungen:** Das Urteil dieser Studie ersetzt nicht die fünf Prüfungen in `regeln_pruefen.py`. Freigabe und Widerlegung der Regel bleiben dort. Prüfung 3 fragt fast dasselbe für die Testjahre (etwa 2011 bis 2022). Widersprechen sich beide, steht das hier, und keines wird umgedeutet. Wer die Regel nach dieser Studie ändert, macht einen neuen Versuch (Regel 3 dieses Buchs).
- **Vorwissen:** Der Trend-Korb wurde noch nie mit echten Kursen ausgewertet. Er kam am 20.11.2026 ins Repo, nach dem bisher einzigen Lauf von `regeln_pruefen.py` mit echten Kursen (19.11.2026, 15 Regeln, ohne Trend-Korb). Im Ordner auf dem Laptop lagen am 22.11.2026 nur der Prüfbericht vom 19.11.2026, kein Teilbericht und kein Versuchsbuch. Der Abendlauf, der im Schattenbetrieb die heutige Stimme des Korbs rechnen würde, ist dort noch nie gelaufen. Bekannt waren beim Aufschreiben diese echten Zahlen: (1) Echtdaten-Backtest vom 21.11.2026, 2005 bis Juli 2022, nach Kosten: SMA 200 auf SPY Sharpe 0,58 gegen 0,55 beim Halten, 79 % der Zeit investiert, Schwankung 11,8 % statt 19,8 %; auf GLD 0,35 gegen 0,51, 65 % investiert, Schwankung 14,6 % statt 18,2 %. (2) Diagnose der Risiko-Schicht vom 20.11.2026 (SPY, QQQ, GLD, TLT, 18.10.2005 bis 30.06.2022): die einfache Regel SMA 200 +5,90 % pro Jahr, Sharpe 0,77, größter Rückgang -13,85 %, im Mittel 72 % investiert. (3) Ein Korb aus vier Märkten war in den Testjahren schlechter als Halten (Sharpe 0,86 gegen 1,29, Prüfung vom 19.11.2026). Bis zum 20.11.2026 zeigten Programme SMA 200 auf SPY und auf dem Korb aus vier Werten bis zum letzten Kurstag, also auch nach dem 05.07.2022. Aus der Forschung ist bekannt, dass solche Trend-Körbe (Faber 2007) 2008 viel Verlust vermieden haben und in den langen Anstiegen danach hinter dem Halten zurücklagen. Claude kennt aus dem Training ungefähr den Verlauf der Märkte bis etwa Mitte 2026 (Absturz 2008, schneller Absturz und Erholung 2020, Aktien und Anleihen gemeinsam fallend 2022), aber keine Zahl dieses Korbs. Die zehn Fonds wurden 2026 unter großen Fonds gewählt, die es bis heute gibt. Das bevorzugt eher das Halten.
- **Erwartung vor dem Test:** Wahrscheinlich ist der Sharpe-Unterschied klein (zwischen -0,1 und +0,2) und sein p-Wert über 0,05. Dann gilt die Idee als widerlegt. Der Test ist schwach: Bei rund 15 Jahren liegt die Unsicherheit des Sharpe-Unterschieds bei etwa 0,2. Einen echten Vorteil von 0,2 fände er nur etwa jedes vierte Mal. Ein Nein heißt deshalb „kein belegter Vorteil“, nicht „kein Vorteil“. Beim größten Rückgang erwarte ich den Trend-Korb deutlich besser als die Mischung, vor allem wegen 2008. Weil Cash keinen Zins bringt, ist der Trend-Korb in Jahren mit spürbarem Zins (2007, 2018, 2019) leicht benachteiligt. Das macht ein Nein etwas wahrscheinlicher, nicht ein Ja. Ein negatives Ergebnis ist ein abgeschlossenes Ergebnis.
- **Varianten (fest):** genau eine Hauptzahl mit den Werten oben, eine Mischung (70 %), ein Kursstand (Abrufe bis 21.11.2026).
- **Zählt als Versuch:** ja, als erster Versuch dieser Studie. Es zählt der erste vollständige Lauf mit echten Kursen. Jeder spätere Lauf mit anderem Kursstand, anderem Code (Studie, `trendkorb.py`, `validierung.py`) oder anderen Kosten ist ein neuer Versuch. Er steht im Bericht und hier, entscheidend bleibt der erste. Für Prüfung 5 in `regeln_pruefen.py` entsteht keine neue Variante, weil die Regel dieselbe bleibt (200 Tage).
- **Aufgeschrieben am:** 2026-11-22
- **Vor dem ersten Test mit echten Kursen festgelegt:** ja
- **Ergebnis der Messung vom 2026-11-23:** widerlegt. Lauf S261123-013346-cd9d auf dem Laptop mit den Yahoo-Abrufen vom 21.11.2026, Holdout vor der Rechnung abgeschnitten (Bericht `referenz/ergebnisse/trendkorb_S261123-013346-cd9d.md`). Messfenster wie erwartet vom 20.02.2007 bis zum 01.07.2022, 3870 Messtage, kein Handelstag der NYSE fehlte. Hauptzahl: Sharpe-Unterschied nach Kosten +0,13 (Trend-Korb 0,63, gehaltener Korb 0,50), p = 0,218. Der Unterschied ist größer als null, aber nicht belegt. Nebenzahlen, die nichts entscheiden: (a) Trend-Korb +4,33 % pro Jahr, Schwankung 7,12 %, größter Rückgang -11,76 %, Kosten 0,39 % pro Jahr, 275 Orders, im Mittel zu 67,5 % investiert. Gehaltener Korb +5,83 %, 12,95 %, -35,93 %. Mischung +4,22 %, 9,07 %, -26,42 %. (b) Gegen die Mischung: Sharpe +0,13, Ertrag pro Jahr +0,12 Punkte, größter Rückgang 14,66 Punkte kleiner. Die Mischung schwankte aber 27 % mehr als der Trend-Korb und gilt damit als nicht ähnlich genug: Die vorab gewählten 70 % passten nicht, weil der Trend-Korb gerade in unruhigen Zeiten draußen war. (c) Zufalls-Timing: 19 von 300 gleich gut oder besser, p = 0,066. (d) Mit doppelten Kosten +0,07. (e) Teilzeiten: bis Ende 2011 +0,39, 2012 bis 2016 -0,26, ab 2017 +0,04. Die Erwartung vor dem Test traf zu: Unterschied im erwarteten Bereich, p über 0,05, größter Rückgang deutlich kleiner als bei der Mischung, vor allem wegen 2008. Belegt ist damit kein Vorteil beim Ertrag pro Schwankung. Der kleinere Rückgang ist beschrieben, nicht geprüft, und wird nicht nachträglich zur Hauptzahl. Ein erster Lauf S261123-013020-34ce mit derselben Fassung (Kursstand, Code, Kosten, Mischung) brach ohne Ergebnis ab und entscheidet nichts. Dieselbe Fassung rechnet dieselben Zahlen. Es bleibt ein Versuch. Prüfung 3 in `regeln_pruefen.py` lief für den Trend-Korb noch nicht mit echten Kursen. Über seine Freigabe entscheiden weiter allein die fünf Prüfungen. Der Holdout bleibt zu.

### Methodenänderungen am 24.11.2026

Das Prognosemodell verwendet für neue Läufe den nächsten Eröffnungskurs als Einstieg und den Schlusskurs am fünften Handelstag als Ziel. Die Richtung zählt ab den modellierten Kosten für Kauf und Verkauf bei vollem Referenzkonto. Die historische Auswertung behält ihre ursprüngliche Fassung.

Mehrmarkt-Simulationen führen Stückzahlen und Cash. Bei geänderter Zielaufteilung wird umgeschichtet. Dazwischen bewegen sich die Gewichte mit den Kursen. Der gehaltene Korb kauft einmal. Neue Rechnungen werden als neue Fassung gezählt.

### Zuliefererstudie für Halbleiter, Autozulieferer und Luftfahrt

Explorativer Pilot ab 1. April 2019, ausschließlich Meldungen vor 5. Juli 2022. Drei vorab ausgewählte Kundenbeziehungen sind Apple/Qorvo, GM/American Axle und Boeing/Spirit AeroSystems. Die Beziehungen sind aus früheren Geschäftsberichten bekannt. Die Auswahl ist rückblickend und einzelne Krisen sind bekannt.

Signal ist ein erstgemeldeter Rückgang der tatsächlichen Quartalsinvestitionen des Kunden von mindestens 10 % gegenüber dem Vorjahresquartal. Das unterscheidet sich von einer angekündigten Kürzung zukünftiger Investitionen. Ziel ist das Umsatzwachstum des Zulieferers zum Vorjahr im ersten vollen, nach der Meldung beginnenden Quartal. Vergleich sind andere Kundenquartale desselben Paares. Mehrere Meldungen zum selben Zielquartal zählen einmal, mit der frühesten Beobachtung. Auswertung je Paar, keine Handelsfreigabe. Kurse sind für diese wirtschaftliche Vorprüfung entbehrlich.
 
Der Offline-Lauf vom 24.11.2026 ergab elf auswertbare Zielquartale je Firmenpaar. Nach einer Kürzung gegenüber den übrigen Quartalen betrug das mediane Umsatzwachstum bei Qorvo +15,2 % gegenüber +15,7 %, bei American Axle −10,9 % gegenüber −14,1 % und bei Spirit AeroSystems +2,6 % gegenüber +5,9 %. Die Richtung variiert. Die wenigen Vergleichsquartale, die rückblickende Firmenauswahl und der gemeinsame Pandemiezeitraum begrenzen die Aussage. Die einzelnen Fälle und Quellen stehen in `unternehmen/zulieferer_pilot.json`.

## Ideen für weitere Untersuchungen

Die folgenden Ideen sind offene Forschungsfragen. Für jede Untersuchung braucht Argos den ersten öffentlich belegten Zeitpunkt, eine vorab definierte Vergleichsgruppe und ein messbares wirtschaftliches Ergebnis. Ein Kurstest folgt erst, wenn die Beziehung in den Unternehmensdaten sichtbar ist.

| Beobachtung | Messbares Ergebnis | Wichtigster Gegencheck |
|---|---|---|
| Ungewöhnlich volle Firmenparkplätze nach Feierabend | Häufen sich in den nächsten 60 Tagen öffentlich gemeldete Übernahmen? | Aggregierte Belegung desselben Standorts an vergleichbaren Wochentagen. Auch alle Standorte ohne späteren Deal zählen. |
| Häufung von Ausschreibungen für Reinraumtechnik | Beginnt bei Chipproduzenten später tatsächlich ein Kapazitätsausbau? | Ersatzinvestitionen und mehrfach ausgeschriebene Lose herausrechnen. |
| Anträge für industrielle Netzanschlüsse | Steigt die ausgewiesene Produktionskapazität des Antragstellers binnen zwei Jahren? | Antragsdatum, öffentliche Auslegung und erteilte Genehmigung getrennt erfassen. |
| Verlängerte Lieferfristen eines Bauteils bei mehreren Distributoren | Verbessert sich die nächste Bruttomarge des Herstellers? | Identische Teilenummern vergleichen und fehlende Preisangebote gesondert zählen. |
| Mehrere Autohersteller rufen denselben Komponententyp zurück | Steigen die Gewährleistungsrückstellungen des öffentlich benannten Zulieferers? | Die Lieferbeziehung muss aus damaligen Meldungen hervorgehen. Rückrufe nach Stückzahl gewichten. |
| Verschobene Werksferien eines Autobauers | Sinkt der Quartalsumsatz der Zulieferer dieses Werks? | Andere Werke desselben Herstellers und übliche Modellwechsel als Vergleich heranziehen. |
| Wiederholt verschobene Auslieferungen eines Flugzeugtyps | Steigen Vorräte oder Vertragsvermögenswerte des betroffenen Zulieferers? | Erstveröffentlichungen archivieren und andere Programme desselben Zulieferers vergleichen. |
| Zusätzliche Wartungsanweisungen für eine Triebwerksfamilie | Steigt der ausgewiesene Serviceumsatz in den folgenden Quartalen? | Prüfen, wer die Kosten trägt und welche Wartungsfirmen damals zugelassen waren. |
| Geänderte Zuschlagstermine öffentlicher Großaufträge | Verschiebt sich der Auftragseingang bei abhängigen Auftragnehmern? | Tatsächlichen Zuschlag, Rahmenvertrag und unverbindliche Höchstsumme getrennt erfassen. |
| Gehäufte Preisnachlässe für dieselben Produkte bei unabhängigen Händlern | Sinkt die später berichtete Segmentmarge? | Saisonales Abverkaufsmuster, Produktalter und vom Händler finanzierte Aktionen berücksichtigen. |
| Abweichung zwischen angekündigten Werkseröffnungen und öffentlichen Abnahmen | Verfehlt das Unternehmen seine eigene Prognose für den Produktionsanlauf? | Erst den Tag der Veröffentlichung als beobachtbar zählen. Planmäßige Abnahmen mit erfassen. |
| Änderungen an Standard-Zahlungszielen eines Großkunden | Verlängert sich die Forderungslaufzeit besonders abhängiger Lieferanten? | Historische Vertragsfassungen sichern und Währungs- sowie Saisoneffekte vergleichen. |

### Spirit 737 · Lieferplan und Fertigwaren

Retrospektiver Pilot für die ganze Laufzeit der 2019 angekündigten 52er-Rate, Q2 bis Q4. Die Lieferzahlen sind bereits bekannt. Zum 15. April, Juli und Oktober wird die jüngste im Quellenregister belegte Lieferrate mit drei multipliziert. Das ergibt eine eigene Quartalsschätzung. Die Basis erwartet Planerfüllung. Die Zusatzregel warnt, wenn Spirits jüngster publizierter konzernweiter Fertigwarenbestand über dem Bestand desselben Vorjahresquartals liegt. Es zählen nur vor dem Stichtag eingereichte Berichte. Eine materielle Unterschreitung ist eine Lieferung von mindestens 5 % unter der Schätzung. Alle Quartale zählen, auch ohne Warnung. Verglichen werden verpasste Unterschreitungen, Fehlalarme und richtige Einstufungen auf denselben auswertbaren Quartalen. Diese Schwelle ist eine Arbeitsannahme für den Pilot.

## Intraday-Momentum US500 v1 · Regel und Datenfenster

<!-- Intraday-Momentum US500 v1: Beginn -->
```json
{"regel":"Intraday-Momentum US500 v1","freigegeben":true,"entwicklung_ab":"2020-01-01","holdout_ab":"2025-01-01","replay":{"kosten_bp":2,"blocklaenge":10,"wiederholungen":2000,"seed":0,"min_trades":400,"min_abdeckung":0.95,"max_fehlende_ausstiege":0.01,"min_netto_bp_trade":2,"ticks_sha256":"d13879bcb189589b79006167d8ac71daf54dfc4d2d54f4829de136e84e93afd3"}}
```
<!-- Intraday-Momentum US500 v1: Ende -->

- Intraday-Momentum nach Gao et al., übertragen auf den bei MT5 sichtbaren US500-CFD. Je reguläre US-Sitzung den Mittelpunkt aus Geld und Brief am vorherigen NYSE-Schluss mit dem Mittelpunkt um 10:00 New Yorker Zeit vergleichen. Es gilt jeweils der letzte gültige beobachtete Quote strikt vor dem Zeitpunkt, maximal 60 Sekunden alt. Ein verkürzter Vortag zählt mit seinem tatsächlichen Schluss.
- Positives Signal führt zu höchstens einem simulierten Long-Einstieg ab 15:30 New Yorker Zeit. Alles andere bleibt in Cash. Einstieg zum nächsten gültigen Briefkurs, Ausstieg ab 15:59 zum nächsten gültigen Geldkurs, jeweils innerhalb von 30 Sekunden und vor dem NYSE-Schluss. Verkürzte Zielsitzungen auslassen. Fehlende Quotes und fehlgeschlagene Ausstiegsversuche bleiben im Ergebnis sichtbar.
- Primärer Vergleich mit täglich long im selben Fenster auf derselben auswertbaren Stichprobe. Vergleich gegen Cash und zeitlich geblockte Auswahl mit derselben Handelszahl ergänzen. Nettodifferenz pro Sitzung, inklusive Cash-Tagen, mit Block-Bootstrap. Spread ist im Geld-/Briefkurs enthalten. Zusätzliche Gebühren und Slippage kommen aus dem für den Versuch registrierten Kostenmodell. Kostenstress verdoppelt die Differenz zwischen Mittelkursrechnung und Nettoergebnis.
- Festgeschrieben am 25. November 2026 vor dem Kursabruf für diese Studie. Der Holdout beginnt am **1. Januar 2025**. Das Entwicklungsfenster reicht vom 1. Januar 2020 bis einschließlich 31. Dezember 2024. Der Datumscheck auf Awas Laptop meldete M30 ab 2. April 2018 und erfüllt damit die zuvor vereinbarte Bedingung.
- Replay vor der ersten Renditeberechnung festgelegt. Der archivierte Vollabruf ist per SHA-256 gebunden. Zusätzlich zum beobachteten Spread gelten 2 Basispunkte je abgeschlossenem Trade als angenommene Gebühren und Slippage. Stress verdoppelt die gesamten modellierten Kosten. Das Signal verwendet die beobachtbaren, unbereinigten CFD-Quotes. Dividendenbedingte Kurslücken können Teil des Signals sein. Alle simulierten Positionen werden innerhalb der Sitzung gehalten, es wird kein Dividenden- oder Swap-Cashflow verbucht.
- Ein Ergebnis braucht mindestens 95 % paarweise auswertbare reguläre Sitzungen, maximal 1 % fehlende Ausstiege nach simuliertem Einstieg in der täglichen Long-Referenz und mindestens 400 abgeschlossene Strategietrades. Die 400 Trades sind eine vorab gewählte Orientierung, kein Nachweis einer bestimmten Teststärke. Fehlende Fälle werden ausgewiesen, die Nettoeffekte gelten für die vollständigen Paare.
- Der erste Entwicklungstest besteht bei positiver Nettorendite gegen Cash, einer unteren 95-%-Grenze über null für die gepaarte Differenz gegen täglich Long und positiven Punktschätzungen gegen beide Vergleiche unter Kostenstress. Arbeitsannahme für die Wirtschaftlichkeit sind mindestens 2 Basispunkte netto je abgeschlossenem Strategietrade vor Fixkosten. Bootstrap mit Zehn-Sitzungs-Blöcken, 2000 Wiederholungen, Seed 0. Die handelszahlgleiche Zufallsreferenz ist eine Nebenzahl. Auch ein positives Entwicklungsergebnis öffnet den Holdout nicht automatisch.

## Intraday-Momentum US500 · spätes Signal v1

<!-- Intraday-Momentum US500 spät v1: Beginn -->
```json
{"regel":"Intraday-Momentum US500 spät v1","freigegeben":true,"entwicklung_ab":"2020-01-01","holdout_ab":"2025-01-01","replay":{"kosten_bp":2,"blocklaenge":10,"wiederholungen":2000,"seed":0,"min_trades":400,"min_abdeckung":0.95,"max_fehlende_ausstiege":0.01,"min_netto_bp_trade":2,"ticks_sha256":"d13879bcb189589b79006167d8ac71daf54dfc4d2d54f4829de136e84e93afd3","signalzeit":"15:30"}}
```
<!-- Intraday-Momentum US500 spät v1: Ende -->

- Festgeschrieben am 25.11.2026 vor dem Abruf des zusätzlichen Fensters. Hypothese nach Baltussen, Da, Lammers und Martens, Journal of Financial Economics 142 (2021), S. 377–403. Das Morgensignal im bisherigen US500-Replay ist auf diesem Entwicklungszeitraum gescheitert. Diese Folgeuntersuchung verwendet dasselbe Entwicklungsfenster und liefert entsprechend ein Entwicklungsergebnis.
- Einzige Signaländerung: Vortagesschluss bis zum letzten gültigen Bid-/Ask-Mittelpunkt strikt vor 15:30 Uhr New Yorker Zeit, maximal 60 Sekunden alt. Der erste gültige Briefkurs ab 15:30 Uhr dient bei positivem Signal zur simulierten Ausführung. Bisher archivierte Referenz-, Einstiegs- und Ausstiegsfenster bleiben für die Ausführung verbindlich. Das zusätzliche Fenster wird für alle regulären Sitzungen und ausschließlich innerhalb des Entwicklungszeitraums abgefragt.
- Kosten, Ausstieg, Dividendenannahme, Referenzen und Entscheidungsschwellen wie oben. Die abgespeicherten Zeiten und SHA-256 beider Tickabrufe gehören zum Laufzettel. Der Holdout ab 2025 bleibt geschlossen.

## Aktien Eröffnungsausbruch mit relativem Volumen v1

<!-- Aktien Eröffnungsausbruch v1: Beginn -->
```json
{"regel":"Aktien Eröffnungsausbruch v1","freigegeben":true,"vorlauf_ab":"2021-11-29","entwicklung_ab":"2022-01-01","holdout_ab":"2025-01-01","replay":{"relativvolumen_min":2,"volumen_sitzungen":20,"plaetze":4,"balken_verzoegerung_s":35,"quote_frist_s":30,"kosten_bp":2,"min_netto_bp_trade":2,"min_aktien_mit_eroeffnung":20,"min_sitzungsabdeckung":0.95,"min_trades":400,"max_fehlende_ausstiege":0.01,"bootstrap_block":10,"bootstrap_wiederholungen":2000,"seed":0}}
```
<!-- Aktien Eröffnungsausbruch v1: Ende -->

- Stand 25.11.2026, vor dem Strategielauf. Frage: Verbessert ungewöhnliches Eröffnungsvolumen die Aktienauswahl für denselben Long-Eröffnungsausbruch nach Kosten? Der Zeitrahmen und der Volumenfilter orientieren sich an Zarattini, Barbon und Aziz, SFI-Arbeitspapier 24-98. Dieser Pilot prüft eine eigene Long/Cash-Fassung mit festem Large-Cap-Universum.
- Universum: die 24 US-Stammaktienklassen mit dem höchsten gemeldeten USD-Bestandswert des SPY zum 30.09.2021, SEC-Meldung 0001752724-21-258706 vom 26.11.2021. CUSIP als Identität, bei gleichem Bestandswert CUSIP als zweiter Sortierschlüssel, keine späteren Ersatzwerte. FB/META wird nach Datum als dieselbe Aktienklasse geführt. Die Stichproben TWTR, SIVB und FRC sind Datenkontrollen außerhalb des Piloten. Nasdaq- und NYSE-Handel werden in der regulären US-Sitzung betrachtet. Verkürzte Sitzungen werden ausgelassen.
- Entwicklung 01.01.2022 bis 31.12.2024. Ab dem 29.11.2021 dürfen reguläre Sitzungen als Vorlauf für das Eröffnungsvolumen dienen. Der getrennte **Aktien-Holdout ab 01.01.2025 bleibt geschlossen**. Vor dieser Registrierung wurden technische Stichproben zur Abdeckung durchgeführt. Renditen dieser Strategie wurden noch nicht berechnet.
- Signaldaten: Alpaca SIP, rohe Minutenbalken mit Startzeit. Aus den fünf vollständigen Balken von 09:30 bis 09:34 New Yorker Zeit das Hoch und das gehandelte Stückvolumen ermitteln. Jede Auswahl erfolgt um 09:35:35 Uhr. Historische Balken werden erst 35 Sekunden nach Minutenende als verfügbar modelliert. Spätere Berichtigungen in vom Anbieter gelieferten historischen Balken bleiben eine Einschränkung. Das relative Volumen ist das aktuelle Stückvolumen geteilt durch den Median der ersten fünf Minuten der 20 unmittelbar vorangegangenen regulären Sitzungen. Alle 20 Werte müssen aus vollständigen, positiven Öffnungsvolumina stammen. Bei einem Split beginnt der 20-Sitzungs-Vorlauf auf neuer Stückzahlbasis erneut. Ausschüttungen werden nicht als Cashflow verbucht. Für diese Fassung gibt es keine Übernachtpositionen.
- Auswahl: Das verfügbare Universum umfasst nur Aktien mit gültiger Eröffnung und gültigem 20-Sitzungs-Vorlauf. Mindestens 20 der 24 Aktien müssen je Sitzung verfügbar sein. Bis zu vier Titel mit relativem Volumen von mindestens 2 auswählen, absteigend nach Verhältnis, bei Gleichstand nach CUSIP. Die Referenz zieht zur selben Uhrzeit ohne Zurücklegen gleich viele Titel aus demselben verfügbaren Universum. Die Ziehung ist pro Datum mit Seed 0 reproduzierbar. Überschneidungen der beiden Gruppen sind möglich. Je Slot ist ein Viertel des vorgegebenen Notionals reserviert. Freie und ungenutzte Slots bleiben in Cash. Tatsächliche Handelszahlen können sich unterscheiden.
- Ausbruch: erster nach der Eröffnungsspanne abgeschlossener Minutenbalken mit Schluss strikt über dem Eröffnungshoch, Minutenende spätestens 11:00 Uhr. Die Order kann erst nach der modellierten Veröffentlichung dieses Balkens ausgelöst werden. Kauf zum ersten gültigen historischen Briefkurs strikt nach dem Signal, maximal 30 Sekunden danach. Beim letzten zulässigen Balken kann ein Kauf damit bis 11:01:05 Uhr erfolgen. Ausstieg zum ersten gültigen Geldkurs ab 15:59 Uhr, maximal 30 Sekunden danach und vor dem offiziellen Sitzungsschluss. Je Aktie und Sitzung höchstens ein Trade. Long/Cash ohne Hebel und mit fixem Ausstieg für diesen Versuch.
- Eine fehlende Eröffnungsminute oder eine Eröffnungsminute ohne positives Stückvolumen macht die Aktie an diesem Tag ungeeignet. Fehlt eine Minute vor einem bestätigten Ausbruch oder vor dem Suchende, bleibt der Slot unklar. Lücken nach einem bereits bestätigten Signal zählen für das Signal nicht rückwirkend. Ein fehlender Einstiegsquote wird als Datenlücke erfasst. Fehlende Ausstiegsquotes nach einem möglichen Kauf zählen separat. Bei einem unklaren Slot in einem der beiden Arme ist das gepaarte Sitzungsergebnis unvollständig. Sitzungen mit gültigen Eingangsdaten und ohne Signal zählen als Cash.
- Kosten: Bid/Ask plus 2 bp zusätzliche modellierte Roundtrip-Kosten je Trade. Stress verdoppelt die gesamte Differenz zwischen Mittelkursrechnung und Nettorechnung. Für die Wirtschaftlichkeit sind mindestens 2 bp netto pro abgeschlossenem Strategietrade vor Fixkosten eine Arbeitsschwelle. Mindestabdeckung 95 % der regulären Entwicklungssitzungen und mindestens 400 abgeschlossene Strategietrades. Fehlende Ausstiege nach einem möglichen Einstieg dürfen je Arm höchstens 1 % seiner möglichen Einstiege ausmachen. Werden Daten- oder Stichprobengrenzen verfehlt, bleibt das Urteil offen.
- Hauptergebnis ist die gepaarte tägliche Nettodifferenz zur Zufallsauswahl, die ein 95-%-Intervall mit 10-Sitzungs-Blöcken, 2.000 Wiederholungen und Seed 0 erhält. Der untere Grenzwert muss positiv sein. Zusätzlich muss die Strategie netto gegen Cash positiv sein, die wirtschaftliche Schwelle erreichen und unter doppelten Kosten positive Punktschätzungen gegen Cash und Referenz behalten. Jede Sitzung ist eine Beobachtung. Datenarchive, Konfiguration, Ausschlüsse und Prüfergebnis kommen in den Laufzettel. Ein positiver Entwicklungsbefund öffnet den Holdout nicht automatisch.

## Studie: Branchen-Kombination aus Momentum und Trendfilter
- **Bereich:** Vergleichsstudie (`referenz/`), keine neue Handelsregel für den Abendlauf. Hauptfrage nach der Neuausrichtung vom 25.11.2026 (Awa: „Eine Hauptfrage: Kombination“). Gerechnet wird mit `python -m referenz.branchen_studie`.
- **Frage:** Bringt eine feste Kombination aus Momentum und Trendfilter über zwölf US-Branchen nach Kosten mehr Ertrag pro Schwankung, als dieselben zwölf Branchen zu gleichen Teilen zu halten?
- **Idee:** Am Monatsende ordnet die Regel die zwölf Branchen nach ihrer Rendite der letzten zwölf Monate ohne den jüngsten Monat. Die besten vier bekommen je ein Viertel des Kontos. Eine gewählte Branche wird nur gehalten, wenn ihr Kursverlauf über seinem Durchschnitt der letzten zehn Monatsenden liegt, sonst liegt ihr Viertel im risikofreien Zins. Momentum soll die Branchen finden, deren gute Nachrichten erst nach und nach im Kurs ankommen. Der Trendfilter soll lange Abwärtsphasen auslassen. Zusammen soll das mehr Ertrag pro Schwankung geben als das Halten aller zwölf.
- **Wer verliert das Geld, und warum hört er nicht auf:** Anleger, die auf Nachrichten zu einer Branche zu langsam reagieren und Gewinner zu früh verkaufen (Unterreaktion), und Anleger, die an einen Vergleichsindex gebunden sind und Abwärtstrends mitmachen müssen. Beides sind Gewohnheiten und Vorgaben, kein Rechenfehler, deshalb können sie anhalten. Sicher ist das nicht: Die Regel ist seit 1999 (Moskowitz und Grinblatt) und 2007 (Faber) veröffentlicht, und veröffentlichte Vorteile werden im Mittel etwa halb so groß.
- **Daten:** Datenbibliothek von Kenneth French. (1) `12_Industry_Portfolios_CSV.zip`, Abschnitt „Average Value Weighted Returns -- Monthly“, zwölf Branchen, Monatsrenditen in Prozent ab Juli 1926. (2) `F-F_Research_Data_Factors_CSV.zip`, Spalte RF (risikofreier Monatszins). Beide werden mit `python -m referenz.branchen_studie --abrufen` über `echtdaten/archiv.py` abgelegt (Abrufzeit, Prüfsumme). Gerechnet wird mit dem neuesten Abruf im Archiv zum Zeitpunkt des ersten Laufs. Die Studie bricht ohne Ergebnis ab, wenn von Juli 1926 bis Dezember 2005 ein Monat fehlt, ein Wert als fehlend markiert ist (-99,99 oder -999) oder die beiden Dateien nicht dieselben Monate haben.
- **Holdout:** Alle Monate ab Januar 2006 schneidet das Programm ab, bevor es irgendetwas prüft oder rechnet. Der Holdout liegt damit nach beiden Veröffentlichungen und enthält den Momentum-Einbruch von 2009.
- **Die Regel genau (eine Fassung):** Entscheidung am Ende von Monat t-1 für den Monat t. Momentum = aufgezinste Rendite der elf Monate t-12 bis t-2. Die vier Branchen mit dem höchsten Wert werden gewählt; bei Gleichstand gilt die Reihenfolge der Spalten in der Datei. Trendfilter je gewählter Branche: Ihr Index (Startwert 1, mit den Monatsrenditen aufgezinst) am Ende von t-1 ist größer als der Mittelwert ihres Index an den zehn Monatsenden t-10 bis t-1. Trifft das zu, bekommt sie 25 % des Kontos, sonst liegen diese 25 % im risikofreien Zins. Keine Leerverkäufe, kein Hebel. Erster Monat mit Entscheidung: Juli 1927.
- **Vergleich:** Alle zwölf Branchen zu je einem Zwölftel, jeden Monat auf diese Anteile zurückgesetzt.
- **Kosten:** 0,12 % des gehandelten Anteils je Seite, für Regel und Vergleich gleich. Gehandelt wird je Branche der Unterschied zwischen dem Zielanteil und dem Anteil, der sich seit dem Vormonat durch die Kurse ergeben hat. Die Kosten gehen von der Rendite des Monats ab. Der Wechsel in den risikofreien Zins und zurück kostet nur auf der Branchenseite. Die Käufe zu Beginn zählen bei beiden mit. Die feste Gebühr von 1 je Order aus `validierung.KostenModell` entfällt hier, weil sie bei zwölf kleinen Ausgleichsorders im Monat vor allem den Vergleich träfe und die Regel damit besser aussehen ließe. 0,12 % sind heutige Kosten und für die Jahrzehnte vor 1975 zu niedrig. Deshalb ist die Prüfung mit doppelten Kosten Teil des Urteils.
- **Messfenster:** Juli 1927 bis Dezember 2005, 942 Monate. Regel und Vergleich werden über genau dieselben Monate gemessen.
- **Hauptzahl:** der Sharpe-Unterschied Regel minus Vergleich. Beide nach Kosten, aus den Monatsrenditen über dem risikofreien Zins, auf das Jahr gerechnet (Wurzel aus 12). Dazu ein gepaarter Block-Bootstrap: 5000 Durchläufe, Blöcke von 12 aufeinanderfolgenden Monaten mit zufälligem Start, Startwert des Zufalls 0, dieselben Monate für beide. Der p-Wert ist der Anteil der Durchläufe mit einem Unterschied von 0 oder kleiner (einseitig).
- **Was die Idee widerlegt:** Die Idee gilt als widerlegt, wenn eine dieser drei Bedingungen nicht erfüllt ist. (1) Der Sharpe-Unterschied ist größer als null und sein p-Wert kleiner als 0,01. Die Schwelle ist strenger als 0,05, weil der Effekt bekannt ist und von vielen getestet wurde. (2) Mit doppelten Kosten (0,24 % je Seite) für beide bleibt der Sharpe-Unterschied größer als null. (3) Kein Zeitabschnitt liefert mehr als die Hälfte des Vorsprungs. Dafür zählt je Monat der Wert d = Überrendite der Regel geteilt durch ihre Schwankung im ganzen Messfenster minus dasselbe für den Vergleich. Die Summe aller d ist der Vorsprung. Zeitabschnitte sind 1927 bis 1929, dann jedes Jahrzehnt von den 1930ern bis zu den 1990ern, dann 2000 bis 2005. Ist die Summe eines Abschnitts größer als die Hälfte der Gesamtsumme, ist die Bedingung verletzt. Ist eine der drei verletzt, bleibt der Holdout zu.
- **Holdout-Prüfung (nur nach bestandenen Bedingungen 1 bis 3, einmal, nur mit Awas ausdrücklichem Ja):** `python -m referenz.branchen_studie --holdout` rechnet dieselbe Fassung von Januar 2006 bis zum letzten Monat desselben Abrufs. Die Entscheidungen der ersten Monate dürfen Kurse von vor 2006 benutzen. Bestanden, wenn der Sharpe-Unterschied nach Kosten größer als null ist und der größte Rückgang der Regel nicht größer ist als der des Vergleichs. Ein p-Wert wird hier nicht verlangt, weil rund 20 Jahre dafür zu kurz sind. Besteht die Regel den Holdout nicht, gilt die Idee als widerlegt. Die Tür öffnet sich nur einmal.
- **Nebenzahlen (entscheiden nichts, ohne p-Wert):** (a) für Regel und Vergleich Ertrag pro Jahr, Schwankung pro Jahr, Sharpe, größter Rückgang, Kosten pro Jahr, mittlerer Anteil in Branchen. (b) Sharpe-Unterschied gegen den Vergleich für „nur Momentum“ (beste vier ohne Trendfilter) und „nur Trendfilter“ (alle zwölf zu je einem Zwölftel, jede nur über ihrem Zehn-Monats-Schnitt). (c) Sharpe-Unterschied je Zeitabschnitt.
- **Stufe 2 (nur wenn Stufe 1 samt Holdout besteht):** Dieselbe Fassung wird unverändert auf handelbare Branchen-ETFs übertragen, zuerst im Schatten. Dafür kommt dann ein eigener Eintrag. Besteht Stufe 1 nicht, entfällt Stufe 2.
- **Vorwissen:** Argos hat die Daten von Kenneth French noch nie geladen oder gerechnet. Bekannt ist aus der Forschung: Branchen-Momentum war in US-Daten bis in die 1990er deutlich (Moskowitz und Grinblatt 1999), Trendfilter über zehn Monate haben 1929 bis 1932 und 2008 viel Verlust vermieden (Faber 2007), Momentum hatte 1932 und 2009 schwere Einbrüche, und veröffentlichte Effekte werden kleiner. Claude kennt diese Arbeiten aus dem Training, aber keine Rechnung genau dieser Fassung. Aus Argos selbst ist bekannt: SMA 200 und der Trend-Korb brachten auf ETFs von 2005 bis 2022 keinen belegten Sharpe-Vorteil, aber deutlich kleinere Rückgänge. Die Zahlen der Fassung sind ohne Blick in die Daten gewählt: zwölf Branchen (wenige Orders, nah an den rund elf handelbaren Sektor-ETFs), beste vier (oberes Drittel), zwölf Monate ohne den jüngsten (Standard der Forschung), zehn Monate (entspricht den 200 Tagen im Projekt).
- **Erwartung vor dem Test:** Im Messfenster ein Sharpe-Unterschied zwischen +0,1 und +0,3, vor allem durch kleinere Rückgänge. Die Unsicherheit liegt grob bei 0,06, die Schwelle von p < 0,01 wird also ab etwa +0,15 erreicht. Bedingung 3 könnte scheitern, wenn der Vorsprung vor allem aus 1929 bis 1932 kommt. Im Holdout erwarte ich einen deutlich kleineren Unterschied, möglicherweise null oder negativ. Ein Nein halte ich insgesamt für etwa so wahrscheinlich wie ein Ja. Ein negatives Ergebnis ist ein abgeschlossenes Ergebnis.
- **Varianten (fest):** genau eine Fassung mit den Werten oben (12 Branchen, beste 4, Momentum 12 ohne 1, Trend 10 Monate, 0,12 % je Seite).
- **Zählt als Versuch:** ja. Es zählt der erste vollständige Lauf mit echten Daten. Jeder spätere Lauf mit anderem Abruf, anderem Code der Studie oder anderen Werten ist ein neuer Versuch und entscheidet nichts.
- **Aufgeschrieben am:** 2026-11-25
- **Vor dem ersten Test mit echten Kursen festgelegt:** ja
