# Argos v1: eigenes Marktmodell

Das erste eigene Lernmodell von Argos. Es wählt jede Woche aus 28 ETFs bis zu fünf Einstiege für die nächsten
20 Handelstage oder hält Cash. Die Studie ist vorab festgelegt in `HYPOTHESEN.md`, Abschnitt
„Studie: Argos v1 Marktmodell“. Kein Handel, kein Abendlauf, keine Demo-Orders.

## Befehle (im Hauptordner `trading_ki`, mit aktivierter .venv)

| Befehl | Was passiert | Dauer |
|---|---|---|
| `python -m argos_ki daten --holen` | holt fehlende ETFs von Yahoo ins Archiv `echtdaten/`, prüft alle Kurse, rechnet **keine** Renditen | 1-2 Min |
| `python -m argos_ki daten` | nur prüfen | Sekunden |
| `python -m argos_ki studie --demo` | ganze Studie mit künstlichen Kursen (zeigt nur, dass alles läuft) | 1-3 Min |
| `python -m argos_ki studie` | **der echte Lauf**. Der erste vollständige Lauf zählt, jeder weitere entscheidet nichts | 1-3 Min |
| `python -m argos_ki meta --demo` | Argos v2 (Meta-Labeling) mit künstlichen Kursen | unter 1 Min |
| `python -m argos_ki meta` | **der echte Lauf von v2**. Der erste vollständige Lauf zählt | 1-2 Min |
| `python -m unittest argos_ki.test_argos_ki` | Tests | Sekunden |

Berichte landen in `argos_ki/ergebnisse/` (`datencheck.md`, `argos_v1_<Lauf>.md` und `.json`).
Der Laufzettel steht wie bei allen Studien in `laufzettel_studien.jsonl`.

## Was das Programm tut

1. **Kurse:** neuester Abruf je Wert aus `echtdaten/`, alles ab dem 05.07.2022 (Holdout) wird sofort
   abgeschnitten. Dividenden rechnet das Programm selbst ein.
2. **Merkmale:** je ETF und Woche Trend, Schwankung, Rückgang, Volumen und das Marktumfeld (SPY, VIX, Zins,
   Dollar), nur aus Kursen bis Freitagsschluss.
3. **Vorwärtstest:** Für jedes Jahr 2012 bis 2022 lernt das Modell nur aus Fällen, deren Ergebnis vorher
   feststand, und schätzt dann die Einstiege des Jahres.
4. **Depot mit festem Kapital:** fünf Plätze, je ein Fünftel des Depotwerts, Kosten 0,10 % je Seite.
5. **Urteil:** gegen einen gleichgewichteten Korb aller ETFs, eine Momentum-Regel, doppelte Kosten und die
   Deflated Sharpe Ratio (vier Bedingungen, siehe HYPOTHESEN.md).

## Argos v2: Meta-Labeling

Vorab festgelegt in `HYPOTHESEN.md`, Abschnitt „Studie: Argos v2 Meta-Labeling“. Eine feste Regel (Späher)
sagt, welche ETFs „an“ sind (Schluss über dem 200-Tage-Schnitt). Ein Lernmodell (Prüfer) schätzt für diese
ETFs die Wahrscheinlichkeit für ein Plus in den nächsten 20 Handelstagen. Investiert wird nur, wenn beide
ja sagen. Verglichen wird mit dem Späher allein. Bericht: `argos_ki/ergebnisse/argos_v2_<Lauf>.md`.

## Dateien

`universum.py` feste Festlegungen · `daten.py` Kurse und Prüfungen · `merkmale.py` Entscheidungstage, Merkmale,
Ziel · `replay.py` Depots · `modelle.py` vier Modelle und Vorwärtstest · `studie.py` Lauf und Bericht ·
`datencheck.py` Datencheck · `meta.py` Argos v2 (Depot mit Plätzen je ETF, Prüfer, Lauf und Bericht).

Rückgängig machen: Der Ordner `argos_ki/` hängt an nichts anderem. Ordner löschen genügt; der Abendlauf
benutzt ihn nicht.
