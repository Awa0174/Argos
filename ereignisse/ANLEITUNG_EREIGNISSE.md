# Ereignisse und Ereignisstudien

Dieser Ordner beantwortet eine Frage: **Wie reagieren Märkte auf eine Art von Nachricht, und bleibt nach dem ersten Kurs, zu dem man wirklich handeln konnte, noch etwas übrig?** Die erste Studie sind Öl-Angebotsschocks (OPEC-Kürzungen). Was sie misst und was sie entscheidet, steht in `HYPOTHESEN.md` unter „Studie: Öl-Angebotsschocks“. Es stand dort, bevor ein Kurs gerechnet wurde.

## Was die Dateien tun

| Datei | Aufgabe |
|---|---|
| `kalender.py` | Börsenkalender der NYSE: Handelstage, Feiertage, verkürzte Tage (nach dem NYSE-Kalender im Paket exchange_calendars). Sagt, welcher Kurs der letzte vor einer Nachricht war (Bezugskurs) und welcher der erste danach, zu dem man handeln konnte. |
| `register.py` | Liest und prüft ein Ereignisregister. Jeder Fehler steht mit Zeilennummer da, dann wird nicht gerechnet. |
| `auswertung.py` | Rechnet die Studie: Lücke und handelbarer Teil getrennt, marktbereinigt, mit p-Werten, die auch bei unruhigen Kursen nach dem Ereignis stimmen. |
| `bericht.py` | Chart (Tag −5 bis +20) und Tabellen. |
| `oel_studie.py` | Die Öl-Studie: liest Register und Kurse, rechnet, schreibt den Bericht. |
| `kuenstlich.py` | Erfundene Kurse für Tests und den Probelauf. Nie für Ergebnisse. |
| `oel_register.csv` | Die Ereignisse der Öl-Studie, jedes mit Quelle und Zeitfenster. |
| `oel_verworfen.csv` | Alle geprüften Kandidaten, die nach der Regel nicht zählen, mit Grund. |

## Drei Zeitpunkte je Ereignis

Ein Beispiel: Die OPEC beschließt am 30.11.2016 in Wien eine Kürzung. Die Nachricht ist gegen 14 Uhr Wiener Zeit draußen, in New York ist es 8 Uhr morgens.

1. **Bezugskurs:** der letzte Schlusskurs in New York, bevor die Nachricht da war. Hier der 29.11.2016.
2. **Erster handelbarer Kurs:** Man braucht mindestens 15 Minuten, um zu reagieren. Die Regel heißt genau: War die Nachricht bis 9:15 New Yorker Zeit da, ist es die Eröffnung um 9:30. War sie bis 15:35 da, ist es der Schlusskurs desselben Tages (Orders dafür nimmt die NYSE bis 15:50 an; an verkürzten Tagen gilt 12:35, weil um 13:00 Schluss ist). Sonst, also auch abends, am Wochenende oder an einem Feiertag, ist es die nächste Eröffnung. Im Beispiel ist die Nachricht um 8:00 da, also ist der erste Kurs die Eröffnung am 30.11. um 9:30.
3. **Ausstieg:** der 1., 5. oder 20. Schlusskurs nach dem Einstieg.

Die Bewegung vom Bezugskurs bis zum ersten handelbaren Kurs heißt **Lücke**. Sie konnte niemand mitnehmen, der erst auf die Nachricht reagiert. Nur was danach kommt, ist **handelbar**. Die alte Ereignisstudie (`alternativ/basis.py`) hat beides zusammengezählt. Mit erfundenen Kursen meldete sie so +5,7 %, obwohl nur +0,7 % handelbar waren.

**Marktbereinigt** heißt: Von der Rendite des Fonds wird abgezogen, was der Gesamtmarkt (SPY) in genau derselben Zeit gemacht hat, mal dem Beta des Fonds. Das Beta sagt, wie stark der Fonds sonst mit dem Markt mitläuft (1,2 heißt: Steigt der Markt um 1 %, steigt der Fonds im Schnitt um 1,2 %).

## Das Ereignisregister

Eine Textdatei, genau eine Zeile je Ereignis, Trennzeichen `;`. Steht ein `;` im Text, kommt das ganze Feld in Anführungszeichen. Ein Feld über mehrere Zeilen meldet das Programm als Fehler (meist fehlt dann ein schließendes Anführungszeichen). Bitte **mit einem Texteditor bearbeiten, nicht mit Excel**: Excel schreibt Zeitangaben beim Speichern oft um. Die Spalten erklärt der Kopf von `register.py`. Die wichtigsten:

- `bekannt_ab` und `bekannt_bis`: das Zeitfenster, in dem die Nachricht öffentlich wurde, **immer mit Zeitzone**, zum Beispiel `2016-11-30T13:00+01:00`. Ist nur das Datum bekannt, reicht das Fenster von 00:00 bis 23:59 Ortszeit. Ein breites Fenster macht die Lücke größer und den Einstieg später, aber nie zu früh.
- `menge` und `einheit`: für die Familien A, G und L Pflicht, in Millionen Barrel pro Tag (`mb/d`), mit Dezimalpunkt und dem Minus der Tastatur, zum Beispiel `-1.2`. Eine Kürzung oder ein Ausfall ist negativ. Das Programm prüft die Grenzen aus `HYPOTHESEN.md`: A höchstens -0,1, G mindestens +0,1, L höchstens -1, und A und G erst ab dem 01.01.2000.
- `quelle`: der Beleg im Netz, am liebsten die Pressemitteilung selbst.
- `konsens`: was vorher erwartet wurde (`erwartet`, `teilweise`, `ueberraschend`, `unbekannt`).

Liegen zwei Ereignisse weniger als 20 Handelstage auseinander, zählt nur das frühere. Sonst würde dieselbe Kursbewegung doppelt gezählt.

## Starten (auf dem Laptop, im Ordner `trading_ki`, mit aktivierter .venv)

```
python -m ereignisse.oel_studie --nur-pruefen
```
Prüft das Register und zeigt für jedes Ereignis den Bezugstag und den ersten handelbaren Kurs. Liest keinen Kurs.

```
python -m ereignisse.oel_studie --demo
```
Probelauf mit erfundenen Kursen. In die Lücke ist eine Reaktion gelegt, danach nichts. Richtig ist also: große Lücke, kein handelbarer Vorteil, Urteil „widerlegt“. Der Bericht steht in `ereignisse/ergebnisse/oel_demo.md` und ist groß als künstlich markiert.

```
python -m echtdaten.starten --nur kurse
python -m ereignisse.oel_studie
```
Die echte Studie. Sie braucht den Ordner `echtdaten/` (Echtdaten-PR) und die Kurse von XLE, XOP, JETS und SPY darin. Kurse ab dem 05.07.2022 schneidet sie gleich nach dem Laden ab, bevor irgendetwas mit ihnen gerechnet wird: Das ist der Holdout. Er wird nur mit deinem ausdrücklichen Ja geöffnet, einmal, nachdem das Ergebnis aufgeschrieben ist.

Ergebnis: `ereignisse/ergebnisse/oel_<Kennung>.md` mit Chart (`.png`) und allen Zahlen (`.json`). Jeder Lauf hat seinen eigenen Bericht, ein zweiter Lauf überschreibt nichts. Dazu kommt ein Laufzettel in `laufzettel_studien.jsonl` (Kennung `S...`), und die verwendeten Kurse liegen eingefroren in `kurse_archiv/`.

```
python laufzettel.py --studien
python laufzettel.py --studien --pruefen S261122-...
python -m ereignisse.oel_studie --kurse-von S261122-...
```
Zeigt die bisherigen Läufe der Studie, prüft, ob die eingefrorenen Kurse eines Laufs noch unverändert da sind, und rechnet einen Lauf mit genau diesen Kursen noch einmal. Dann müssen dieselben Zahlen herauskommen.

## Wie man den Bericht liest

- **Hauptzahl:** Familie A (Kürzungen), XLE, vom ersten handelbaren Kurs bis zum 5. Schlusskurs, marktbereinigt, nach Kosten (0,52 % für Kauf und Verkauf von Fonds und Absicherung). Nur diese Zahl entscheidet.
- **p-Wert:** Wie wahrscheinlich ist ein so großer Mittelwert, wenn es in Wahrheit keinen Effekt gibt? Unter 0,05 gilt als belegt. Der Test tauscht dafür zufällig die Vorzeichen der Ereignisse. Er bleibt richtig, wenn die Kurse nach einem Ereignis stärker schwanken als sonst (mit erfundenen Kursen: 4,5 % Fehlalarme bei erlaubten 5 %).
- **Nebenzahlen** (XOP, JETS, andere Tage, die Lücke, die Gegenprobe) entscheiden nichts. Ihre p-Werte sind nach Holm korrigiert: Wer viele Zahlen prüft, findet sonst zufällig immer eine „gute“.
- **Gegenbeispiele:** die Ereignisse, bei denen nach Kosten nichts übrig blieb, für jede Zahl.
- **Versuche:** Der Bericht sagt, die wievielte Fassung das ist. Jede andere Liste, jeder andere Code der Studie und jede andere Kostenannahme zählt als eigener Versuch. Was sich an der Liste seit dem letzten Lauf geändert hat (neu, weggefallen, geändert), steht mit den Kennungen der Ereignisse da.
- **Ein negatives Ergebnis ist ein Ergebnis.** Wahrscheinlich steckt fast alles in der Lücke. Dann wird aus der Studie keine Handelsregel, und das ist sauber belegt.

## Wenn etwas schiefgeht

- „Das Register ist nicht in Ordnung“ oder „passt nicht zur Auswahlregel“: Die Meldung nennt Datei, Zeile und Grund. Die Zeile im Texteditor korrigieren. Meldet sie, die Datei sei nicht als UTF-8 gespeichert: im Texteditor „Speichern unter“ wählen und als Codierung UTF-8 einstellen.
- „HINWEIS: Der Laufzettel ließ sich nicht schreiben“: Meist ist `laufzettel_studien.jsonl` gerade in einem anderen Programm offen. Schließen und den Lauf wiederholen. Der Hinweis steht auch im Bericht.
- „HINWEIS Kalender“: Die Kurstabelle hat Tage, die der Börsenkalender nicht kennt, oder umgekehrt. Ereignisse, deren Fenster davon betroffen ist, rechnet die Studie nicht und nennt den Grund in der Ereignisliste.
- „Der Ordner echtdaten/ fehlt“: Erst den Echtdaten-PR übernehmen und `python -m echtdaten.starten --nur kurse` laufen lassen.
- Rückgängig machen: Die Studie ändert nichts am Handel, an der Freigabe-Liste oder am Paper Trading. Ihre Ausgaben in `ereignisse/ergebnisse/` können gelöscht werden.
