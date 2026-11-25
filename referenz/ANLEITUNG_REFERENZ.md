# Vergleichsstudien: eine Regel gegen eine Referenz

Dieser Ordner beantwortet eine Frage: **Bringt eine Regel nach Kosten mehr als das, was man ohne sie einfach halten
könnte?** Die erste Studie vergleicht den Trend-Korb (`trendkorb.py`) mit demselben Korb ohne Trendregel. Was sie
misst und was sie entscheidet, steht in `HYPOTHESEN.md` unter „Studie: Trend-Korb gegen gehaltenen Korb“. Es stand
dort, bevor der Trend-Korb einen echten Kurs gesehen hat.

## Was die Dateien tun

| Datei | Aufgabe |
|---|---|
| `trendkorb_studie.py` | Liest die Kurse, prüft sie, rechnet die drei Körbe und schreibt den Bericht. |
| `test_trendkorb_studie.py` | Tests mit künstlichen Kursen. Sie schreiben nur in einen Ordner auf Zeit. |
| `ergebnisse/` | Berichte (`.md`), Charts (`.png`) und Zahlen (`.json`). Probeläufe heißen `trendkorb_demo` und bleiben auf dem Rechner. |

## Die drei Körbe

1. **Trend-Korb:** zehn Märkte zu je einem Zehntel. Am ersten Handelstag jedes Monats bleibt ein Markt nur
   investiert, wenn sein Schlusskurs über dem 200-Tage-Schnitt liegt. Sonst ist sein Zehntel bis zum nächsten
   Monatsersten Cash.
2. **Gehaltener Korb:** dieselben zehn Märkte zu je einem Zehntel, immer investiert.
3. **Mischung:** 70 % gehaltener Korb, 30 % Cash. Sie schwankt ungefähr so wie der Trend-Korb und zeigt, ob er nur
   deshalb weniger verliert, weil er seltener investiert ist.

Entscheidend ist allein der **Sharpe-Unterschied** zwischen Trend-Korb und gehaltenem Korb nach Kosten (Ertrag pro
Schwankung, auf das Jahr gerechnet). Er muss größer als null sein, und sein p-Wert muss unter 0,05 liegen. Sonst gilt
die Idee als widerlegt. Ein Nein heißt „kein belegter Vorteil“, nicht „kein Vorteil“: Bei rund 15 Jahren ist der
Test schwach.

## Starten (aus `trading_ki`, mit aktivierter .venv)

```
python -m referenz.trendkorb_studie --demo
```
Probelauf mit **künstlichen** Kursen. Er zeigt nur, dass alles läuft, und dauert wenige Sekunden. Sein Bericht
steht groß als künstlich markiert in `referenz/ergebnisse/trendkorb_demo.md` und zählt nie als Versuch.

```
python -m referenz.trendkorb_studie
```
Der echte Lauf. Er nimmt je Markt den neuesten Kursabruf aus `echtdaten/`, der bis einschließlich 21.11.2026 geholt
wurde. Das ist vorab so festgelegt. Ein neuer Abruf hilft deshalb nicht, wenn einer fehlt: Er wird nie genommen. Die
Abrufe liegen nur auf dem Laptop (`echtdaten/rohdaten/`), also läuft die Studie dort. Der Bericht heißt
`referenz/ergebnisse/trendkorb_S....md`, die Kennung steht am Ende der Ausgabe. Bericht und Zahlen (`.json`) bitte
nicht löschen oder verschieben: Sie belegen, welcher Lauf zuerst fertig war.

```
python -m referenz.trendkorb_studie --kurse-von S261122-...
```
Rechnet einen früheren Lauf mit seinen eingefrorenen Kursen noch einmal. Kommt dasselbe heraus, steht im Bericht
„Gleich.“.

## Was das Programm schützt

- **Holdout:** Kurse ab dem 05.07.2022 schneidet es sofort nach dem Lesen ab, noch vor jeder Prüfung. Was dort steht,
  kann weder das Ergebnis noch einen Abbruch beeinflussen. Diese Studie öffnet den Holdout nie.
- **Abbruch vor dem Rechnen:** wenn ein Abruf nicht von Yahoo stammt (Stooq hat keine Dividenden), wenn an einem
  genutzten Tag (06.02.2006 bis 04.07.2022) ein Kurs fehlt oder nicht größer als null ist, wenn mehr als 20
  Handelstage fehlen oder wenn eine Tabelle einen Tag doppelt hat. Dann steht da „Nichts gerechnet, kein Laufzettel,
  kein Versuch.“
- **Versuche:** Jeder Lauf mit echten Kursen bekommt einen Laufzettel (`laufzettel_studien.jsonl`) und friert seine
  Kurse in `kurse_archiv/` ein. Lässt sich der Laufzettel nicht schreiben (etwa weil ein anderes Programm die Datei
  gerade offen hat), rechnet die Studie nicht. Entscheidend ist der erste vollständige Lauf. Ändern sich später Kurse,
  Code oder Kosten, ist das ein neuer Versuch, und der Bericht sagt, was sich geändert hat. Zum Code zählen hier
  `referenz/`, `trendkorb.py`, `validierung.py` und aus `ereignisse/` das Bereinigen der Kurse (`auswertung.py`) und
  der Börsenkalender (`kalender.py`).
- **Welcher Lauf zuerst fertig war,** steht im Laufzettel. Die Zahlen jedes Laufs (`.json`) entstehen vor seinem
  Bericht und belegen es auch ohne Laufzettel, etwa wenn sein Ergebnis-Eintrag nicht geschrieben werden konnte oder
  die Datei bei einem Umzug fehlt. Beim Umzug trotzdem `laufzettel_studien.jsonl` und `kurse_archiv/` mitnehmen.

## Testen und zurück

```
python -m unittest referenz.test_trendkorb_studie
```
Läuft auf dem Laptop etwa drei Minuten. Geht nach einer Änderung etwas schief: Die Studie ändert keine Regel, keine Order
und kein Risiko. Es reicht, die Dateien in `referenz/` durch die vorige Fassung zu ersetzen.

## Zweite Studie: Branchen-Kombination aus Momentum und Trendfilter

Das ist die Hauptfrage seit dem 25.11.2026. Was sie misst und was sie entscheidet, steht in `HYPOTHESEN.md` unter
„Studie: Branchen-Kombination aus Momentum und Trendfilter“. Es stand dort, bevor Argos die Daten geladen hat.

**Die Frage:** Bringt eine feste Kombination aus Momentum und Trendfilter über zwölf US-Branchen nach Kosten mehr
Ertrag pro Schwankung, als alle zwölf einfach zu halten?

**Die Regel in drei Sätzen:** Am Monatsende werden die zwölf Branchen nach ihrer Rendite der letzten zwölf Monate
ohne den jüngsten geordnet. Die besten vier bekommen je ein Viertel des Kontos. Eine gewählte Branche wird nur
gehalten, wenn ihr Kurs über dem Durchschnitt der letzten zehn Monatsenden liegt, sonst liegt ihr Viertel im Zins.

**Die Daten:** Monatsrenditen ab 1926 aus der Datenbibliothek von Kenneth French (gratis). Gemessen wird von Juli
1927 bis Dezember 2005. Alle Monate ab Januar 2006 sind der Holdout und werden vor jeder Rechnung abgeschnitten.

| Datei | Aufgabe |
|---|---|
| `branchen_studie.py` | Holt die Daten, prüft sie, rechnet Regel und Vergleich und schreibt den Bericht. |
| `test_branchen_studie.py` | 36 Tests mit künstlichen Daten in einem Ordner auf Zeit. |

**Starten (aus `trading_ki`, mit aktivierter .venv):**

```
python -m referenz.branchen_studie --demo       Probelauf mit künstlichen Daten, zählt nie
python -m referenz.branchen_studie --abrufen    holt die zwei Dateien von Kenneth French ins Archiv
python -m referenz.branchen_studie              der Lauf, der zählt
```

Es zählt der **erste vollständige Lauf** mit echten Daten. Jeder spätere Lauf steht im Bericht als „entscheidet
nichts“. Deshalb zuerst `--demo` starten und erst dann den echten Lauf.

**Bestanden ist Stufe 1 nur, wenn alle drei Bedingungen gelten:**

1. Der Sharpe-Unterschied ist größer als null und sein p-Wert kleiner als 0,01.
2. Mit doppelten Kosten bleibt der Unterschied größer als null.
3. Kein Zeitabschnitt (Jahrzehnt) liefert mehr als die Hälfte des Vorsprungs.

Ist eine verletzt, gilt die Idee als widerlegt, und der Holdout bleibt zu.

**Der Holdout** öffnet sich nur nach einem bestandenen ersten Lauf, nur einmal und nur mit Awas ausdrücklichem Ja:
`python -m referenz.branchen_studie --holdout --awa-sagt-ja`. Das Programm prüft selbst, ob der erste Lauf bestanden
hat, ob Code und Abruf noch dieselben sind und ob die Tür schon einmal offen war.

**Zurücknehmen:** Die Studie ändert keine andere Datei. Wer sie nicht mehr will, löscht `referenz/branchen_studie.py`
und `referenz/test_branchen_studie.py`. Der Abendlauf merkt davon nichts.

## Datencheck für die Wiederholung auf Ländern (Schritt 0)

Bevor dieselbe Regel auf Länderindizes geprüft wird, schaut ein kleines Programm nach, welche Dateien es bei
Kenneth French gibt und wie sie aufgebaut sind. Es rechnet keine Renditen.

```
python -m referenz.laender_datencheck --demo
python -m referenz.laender_datencheck
```

Der erste Befehl zeigt mit künstlichen Daten, wie der Bericht aussieht. Der zweite liest das Verzeichnis der
Datenbibliothek, lädt die vermutete Länderdatei ins Archiv und schreibt `referenz/ergebnisse/laender_datencheck.md`.
Mit `--datei NAME.zip` lässt sich eine weitere Datei aus dem Verzeichnis laden.

Zurücknehmen: Die beiden Dateien `referenz/laender_datencheck.py` und `referenz/test_laender_datencheck.py`
löschen. Sonst hängt nichts davon ab.

## Wiederholung der Branchen-Regel auf Ländern

Dieselbe Regel wie bei den Branchen, unverändert, auf 14 Länderindizes von Kenneth French (in US-Dollar, ohne
USA). Regel, Messfenster (Januar 1976 bis Dezember 2015), Holdout (ab Januar 2016) und die drei möglichen
Urteile stehen in `HYPOTHESEN.md` und wurden vor der ersten Rechnung festgelegt.

| Datei | Aufgabe |
|---|---|
| `laender_studie.py` | Liest die Länderdatei und den Zins aus dem Archiv, prüft sie, rechnet und schreibt den Bericht. Simulation, Kosten und Bootstrap kommen unverändert aus `branchen_studie.py`. |
| `test_laender_studie.py` | 17 Tests mit künstlichen Daten in einem Ordner auf Zeit. |

```
python -m referenz.laender_studie --demo     Probelauf mit künstlichen Daten, zählt nie
python -m referenz.laender_studie            der Lauf, der zählt
```

Die Daten liegen schon im Archiv: die Länder vom Datencheck, der Zins vom Abruf der Branchen-Studie. Es zählt
der erste vollständige Lauf. Der Bericht liegt danach in `referenz/ergebnisse/laender_S….md`.

**Die drei Urteile:** „bestätigt“ (Unterschied über null, p unter 0,05, hält doppelte Kosten aus, kein
Zeitabschnitt trägt mehr als die Hälfte), „offen“ (Unterschied über null, aber nicht alle Bedingungen),
„nicht bestätigt“ (Unterschied null oder negativ). „Offen“ ist kein Erfolg. Das Programm hat keine Tür zum
Holdout.

**Zurücknehmen:** `referenz/laender_studie.py` und `referenz/test_laender_studie.py` löschen. Sonst hängt
nichts davon ab. Solange die Studie zählt, darf `branchen_studie.py` nicht geändert werden, weil ihr
Fingerabdruck zum Code der Länder-Studie gehört.

## Trendfilter allein auf den Branchen ab 2006

In beiden Studien kam der Vorsprung vor allem vom Trendfilter, aber das war nur eine Nebenzahl. Diese Studie
macht daraus eine eigene Frage und prüft sie auf den Monaten, die bisher verschlossen waren: Januar 2006 bis
September 2026. Awa hat am 25.11.2026 entschieden, den Holdout der Branchen-Studie dafür zu öffnen. Er ist
danach verbraucht.

| Datei | Aufgabe |
|---|---|
| `trend_studie.py` | Liest Branchen und Zins aus dem Archiv, prüft sie, rechnet und schreibt den Bericht. Regel, Simulation, Kosten und Bootstrap kommen unverändert aus `branchen_studie.py`. |
| `test_trend_studie.py` | 12 Tests mit künstlichen Daten in einem Ordner auf Zeit. |

```
python -m referenz.trend_studie --demo     Probelauf mit künstlichen Daten, zählt nie
python -m referenz.trend_studie            der Lauf, der zählt
```

**Zwei Vergleiche:** Halten (alle zwölf zu gleichen Teilen) und verdünntes Halten (dauerhaft so viel
investiert, wie der Trendfilter im Mittel investiert war, der Rest im Zins). Der zweite zeigt, ob der Filter
den Zeitpunkt trifft oder nur weniger investiert ist.

**Die drei Urteile:** „bestätigt“ (Sharpe-Unterschied gegen Halten über null mit p unter 0,05, hält doppelte
Kosten aus, größter Rückgang kleiner als beim verdünnten Halten), „offen“ (Unterschied über null, aber nicht
alle Bedingungen), „nicht bestätigt“ (Unterschied null oder negativ).

**Zurücknehmen:** `referenz/trend_studie.py` und `referenz/test_trend_studie.py` löschen. Ein gelaufener Lauf
lässt sich nicht zurücknehmen: Die Monate ab 2006 sind dann gesehen.
