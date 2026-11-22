# Welche Daten Argos noch helfen würden

Stand 21.11.2026. Ehrlich vorweg: **Mehr Daten machen ein System nicht von selbst besser.** Jede neue Quelle
bringt neue Ideen, und jede ausprobierte Idee ist ein Versuch mehr. Je mehr Versuche, desto leichter findet man
zufällig etwas, das nur in der Vergangenheit funktioniert hat (Überanpassung). Deshalb steht oben, was Argos
**ehrlicher** macht, und erst weiter unten, was vielleicht **neue Signale** bringt.

## Zum Ziel „besser als die besten Trader“

Die besten Profis haben drei Vorteile, die wir mit Tagesdaten nicht kopieren können: schnellere und teurere
Daten, bessere Ausführung (niedrige Kosten, Zugang zu Märkten) und viel Kapital für Forschung. Ein realistisches
Ziel für Argos ist deshalb ein anderes: **ein kleiner, belegter Vorteil nach Kosten, mit kontrolliertem Risiko,
auf Zeiträumen, die Profis wenig interessieren** (Tage bis Wochen, Ereignisse, Regeln mit wenig Kapazität).
Daran messen wir uns: Benchmark, Kosten, Holdout. Wer das schafft, ist besser als die meisten Trader, auch wenn
nicht besser als die besten Fonds.

## Die Liste

Priorität: **A** = jetzt, **B** = wenn A steht, **C** = später oder nur bei klarem Bedarf.

| # | Daten | Nutzen für Argos | Quelle und Kosten | Prio |
|---|---|---|---|---|
| 1 | **Eigene Ausführungsdaten aus MT5**: Spread je Symbol und Uhrzeit, Swap, Kerzen des Brokers | Wir handeln CFDs, nicht ETFs. Ohne diese Zahlen sind alle Kosten im Backtest geschätzt | MT5-Python (`symbol_info`, `copy_rates_range`), gratis mit dem Demokonto | A |
| 2 | **Zins auf Cash** (3-Monats-T-Bill, FRED `DTB3`) | Heute zählt Cash im Backtest 0 %. Mit Zins wird der Vergleich Regel gegen Halten fair | FRED, gratis, Schlüssel ist schon da | A |
| 3 | **Regelmäßige Schnappschüsse** (dieser Ordner, einmal pro Woche) | Baut echte Point-in-time-Geschichte für Yahoo, EIA, GDELT auf. Die gibt es sonst nirgends gratis | eigener Lauf, gratis | A |
| 4 | **Öl-Ereignisliste mit Zeitstempel** (OPEC-Beschlüsse, Lieferausfälle) | Grundlage der Öl-Studie in Etappe 3 | OPEC-Pressemitteilungen, EIA „This Week in Petroleum“, von Hand gepflegt, gratis | A |
| 5 | **Volatilitäts-Familie**: VIX, VIX3M, VVIX, SKEW | Marktstress und Angst früh sehen; gut für Risiko-Schicht und Marktphase (Modell 81) | Yahoo bzw. Cboe-Website, gratis | A |
| 6 | **Zinskurve und Kreditaufschläge** (FRED `DGS2`, `DGS10`, `T10Y2Y`, `BAMLH0A0HYM2`) | Klassische Frühwarnzeichen für Aktienmärkte und Gold | FRED, gratis | B |
| 7 | **Konsensprognosen für Wirtschaftsdaten** | Makro 31 braucht „Überraschung = Ist minus Erwartung“. Heute fehlt die Erwartung | Gratis nur grob (Philadelphia Fed Survey, Atlanta Fed GDPNow). Gut: Trading Economics oder ähnliche, etwa 50 bis 300 USD pro Monat | B |
| 8 | **Gewinnprognosen der Analysten (EPS-Konsens)** | Gewinnüberraschung 62 rechnet heute nur gegen die eigene Vorjahreszahl | Gratis kaum. Financial Modeling Prep, Zacks, Estimize: etwa 20 bis 100 USD pro Monat | B |
| 9 | **Futures-Reihen mit sauberem Roll** (Öl, Gold, Indizes) | CFDs folgen Futures. Yahoo hat nur den vordersten Kontrakt ohne Roll-Bereinigung | Norgate oder CSI Data, etwa 30 bis 60 USD pro Monat | B |
| 10 | **Aktien ohne Überlebens-Verzerrung** (auch Firmen, die vom Markt verschwanden) | Pflicht, sobald Argos einzelne Aktien auswählt. Bei ETFs heute nicht nötig | Norgate, Sharadar: etwa 30 bis 100 USD pro Monat | C |
| 11 | **Intraday-Kurse (Minuten)** | Ausführung und Slippage genauer messen, Reaktion auf Nachrichten in den ersten Minuten | MT5-Broker gratis (begrenzte Historie). Polygon und andere ab etwa 30 USD pro Monat | C |
| 12 | **Leerverkaufs-Daten** (FINRA Short Interest, tägliches Short-Volumen) | Mögliche Signale bei Einzelaktien | FINRA, gratis | C |
| 13 | **Nachrichten in Echtzeit mit genauem Zeitstempel** | Nachrichten 41 bis 50 mit echter Reaktionszeit | GDELT gratis (alle 15 Minuten). Profi-Feeds sehr teuer (vierstellig pro Monat) | C |
| 14 | **Stimmungsumfragen** (AAII wöchentlich) | Schwaches, aber unabhängiges Gegenstimmungs-Signal | AAII, gratis (CSV) | C |
| 15 | Satellit, Schiffsdaten (AIS), Kreditkarten | Profis nutzen das. Für uns zu teuer und zu grob | vier- bis sechsstellig pro Jahr | nein |

## Was ich als Nächstes vorschlage

1. Punkt 1 und 2: Spread und Swap aus MT5 mitschreiben, Zins auf Cash in den Backtest. Beides kostet nichts und
   macht jedes spätere Ergebnis ehrlicher.
2. Punkt 3: `python -m echtdaten.starten` einmal pro Woche in `taeglich.ps1` oder als eigene Aufgabe.
3. Punkt 4 und 5 für die Öl-Studie in Etappe 3.
4. Kostenpflichtiges (7 bis 11) erst, wenn eine Regel mit Gratisdaten im Schattenbetrieb trägt. Vorher mit dir
   abstimmen.
