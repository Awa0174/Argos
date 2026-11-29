# Ideenkatalog von Argos

Hier sammelt der **Ideensucher** neue Ansätze, mit denen man den Markt schlagen
könnte. Er sucht nur. Er testet nie, rechnet keine Renditen und öffnet keinen
Holdout. Getestet wird weiter von Awa und Claude nach den Regeln in
`HYPOTHESEN.md`: Regel vorher aufschreiben, Datencheck ohne Renditen, ein
zählender Lauf, Holdout bleibt zu, p < 0,05, doppelte Kosten.

Awa entscheidet, welche Idee als Nächstes geprüft wird.

## Wie der Ideensucher arbeitet

- Er läuft einmal pro Woche (Sonntag) als geplante Claude-Aufgabe. Es gibt kein
  eigenes Python-Modul und keine API-Kosten (Baustopp vom 25.11.2026).
- Quellen: Forschungsarbeiten (SSRN, arXiv q-fin, Zeitschriften), neue oder
  selten genutzte SEC-Meldungsarten, Fachblogs von Praktikern.
- Pro Runde höchstens **3 neue Karten** unter "Neue Ideen". Weniger ist in
  Ordnung. Eine Runde ohne gute Idee ist ein gültiges Ergebnis.
- Eine Idee kommt nur auf eine Karte, wenn es einen klaren Grund gibt, warum
  große Profis den Vorteil liegen lassen. Sonst landet sie unter "Verworfen".
- Eine Variante einer schon geprüften Idee (andere Schwelle, anderer Zeitraum,
  umgedreht) ist **keine neue Idee**. Sie wird unter "Verworfen" mit Verweis
  eingetragen.
- Bekannter Befund: Vorteile aus veröffentlichten Studien werden nach der
  Veröffentlichung im Schnitt deutlich kleiner (McLean und Pontiff, 2016,
  Journal of Finance). Jede Karte rechnet damit.

## Auswahlregeln (Awa, 27.11.2026)

Ziel: Von bisher etwa 1 aus 7 geprüften Ideen sollen mehr bestehen. Darum
bevorzugt der Ideensucher Ideen mit diesen vier Eigenschaften. Jede Karte sagt,
welche davon zutreffen.

1. **Mechanik vor Muster.** Ein Vorteil, der aus einem Vertrag oder einer
   Regel folgt (zum Beispiel ein Rückkaufangebot zu festem Preis, eine
   Indexregel, ein Fondswert), geht vor einem rein statistischen Muster in
   Kursen.
2. **Ein Verkäufer, der verkaufen muss.** Es gibt jemanden, der verkaufen
   muss (Indexregel, Vorschrift, Fondsauflösung, Steuertermin) oder der
   freiwillig schlecht handelt. Sein Verlust ist unser möglicher Gewinn.
3. **Hält nach der Veröffentlichung.** Unabhängige Arbeiten fanden den Effekt
   auch Jahre nach der ersten Studie noch, am besten in Ecken mit
   Handelshürden (klein, wenig Umsatz, Handarbeit), in denen große Fonds nicht
   handeln können.
4. **Genug Fälle für einen scharfen Test.** Genug Ereignisse und ein langer
   Zeitraum, damit ein Lauf vor dem Holdout ein klares Urteil geben kann.

Wichtig: Trefferchance und Gewinngröße ziehen gegeneinander. Ein sehr
sicherer mechanischer Vorteil ist oft klein oder selten. Jede Karte nennt
deshalb beides grob.

## Vorlage für eine Ideenkarte

```
### I-JJJJMMTT-N: Kurzer Name

- Kernidee: zwei Sätze, was gekauft oder verkauft wird und wann.
- Quelle: Titel, Autoren, Jahr, Link.
- Warum Profis es liegen lassen: zu klein / Handarbeit / seltene Daten /
  lange Haltedauer / Regeln verbieten es großen Fonds / ...
- Kostenlose Daten: welche Quelle, ab welchem Jahr, Fälle pro Jahr (grob).
- Kosten und Umsetzbarkeit: Handelskosten grob, geht das mit einem kleinen
  Konto, gibt es den Markt beim Broker?
- Nähe zu bisherigen Ideen: welche, und warum es trotzdem etwas Neues ist.
- Erwartung nach Veröffentlichung: wie groß der Vorteil heute realistisch ist.
- Auswahlregeln erfüllt: 1 Mechanik / 2 Zwangsverkäufer / 3 hält nach
  Veröffentlichung / 4 genug Fälle (je ja, teils oder nein, mit einem Satz).
- Trefferchance gegen Gewinngröße: grob, zum Beispiel "sicher, aber klein".
- Stand: neu (wartet auf Awa)
```

Mögliche Stände: `neu (wartet auf Awa)`, `gewählt`, `im Test`, dann das
Urteil aus `HYPOTHESEN.md` (`bestätigt`, `offen`, `nicht bestätigt`,
`widerlegt`), oder `zurückgestellt`.

## Schon geprüft oder in Arbeit

Diese Ideen gelten als "verbraucht". Neue Karten müssen sich klar von ihnen
unterscheiden.

| Idee | Kern | Urteil | Wo |
|---|---|---|---|
| Öl-Angebotsschocks | Energie-ETF nach OPEC-Kürzungen, 5 Tage | widerlegt | `ereignisse/`, PR #15/#16 |
| Trend-Korb | 10 Märkte, 200-Tage-Schnitt, gegen gehalten | widerlegt (p 0,22) | `referenz/trendkorb_studie.py`, PR #18/#19 |
| Branchen-Kombination | Momentum 12-1 + Trendfilter, 12 Branchen seit 1926 | widerlegt (p 0,021, Grenze 0,01) | `referenz/branchen_studie.py`, PR #20 |
| Länder-Wiederholung | gleiche Regel auf 14 Länderindizes | offen (p 0,287) | `referenz/laender_studie.py` |
| Trendfilter allein | Branchen-Holdout 2006+ | offen (p 0,249), Holdout verbraucht | `HYPOTHESEN.md` |
| Insider-Kaufgruppen | ≥ 3 Insider kaufen bei kleinen Firmen | offen (p 0,711) | `unternehmen/insider_studie.py`, PR #28-#30 |
| Gewinnüberraschungen | Kauf nach positiver Überraschung | nicht bestätigt (p 0,954) | `unternehmen/ueberraschung_studie.py`, PR #31-#33 |
| Geschlossene Fonds | Kauf bei ungewöhnlich großem Abschlag zum Fondswert | bestätigt (p < 0,0002), mit nach dem Lauf erkannter Einschränkung der Depotrechnung; Holdout zu | `nischen/`, PR #34/#37 |
| Odd-Lot-Rückkäufe | Rückkaufangebote mit Vorrang für Kleinstaktionäre | ruht: Datencheck nur 3 bis 9 Fälle pro Jahr | `nischen/ergebnisse/rueckkauf_datencheck.md`, PR #36/#38 |
| Daytrading (US500, Eröffnungsausbruch) | Intraday-Momentum | archiviert, nach Kosten negativ | `intraday/` |

Zurückgestellt: bezahlte Kursdaten mit verschwundenen Firmen (Awa, 26.11.2026).
Ohne sie sind Studien mit kleinen US-Aktien eher zu freundlich.

## Neue Ideen

### Runde vom 29.11.2026

### I-20261129-1: Abgespaltene Firmen (Spin-offs)

- Kernidee: Wenn ein Konzern eine Sparte als eigene Aktie abspaltet, bekommen
  die Aktionäre die neuen Aktien geschenkt und viele verkaufen sie sofort.
  Regel: die neue Aktie einige Wochen nach dem ersten Handelstag kaufen und
  etwa 1 bis 2 Jahre halten.
- Quelle: McConnell, Sibley, Xu: "The Stock Price Performance of Spin-Off
  Subsidiaries, Their Parents, and the Spin-Off ETF, 2001-2013", Journal of
  Portfolio Management 42(1), 2015,
  https://business.purdue.edu/faculty/mcconnell/publications/The%20Stock%20Price...2013%20jpm.2015.42.1.143.pdf
  (146 Abspaltungen 2001 bis 2012, über 22 Monate +0,72 % pro Monat über
  einem Vergleich nach Größe und Bewertung, danach schwächer). Dazu eine
  Masterarbeit (nicht begutachtet): Lynge, Haargaard, CBS 2023, 609 Fälle
  2000 bis 2022, nach 12 Monaten +12,9 % über dem Markt, aber fast doppelte
  Schwankung,
  https://research-api.cbs.dk/ws/portalfiles/portal/98732383/1643122_Spin_off_performance_An_unrelenting_anomaly.pdf
- Warum Profis es liegen lassen: Indexfonds und Fonds mit festen Regeln
  (Größe, Branche, Index) müssen die geschenkten Aktien oft verkaufen, egal
  zu welchem Preis. Viele Abspaltungen sind zu klein für große Fonds.
- Kostenlose Daten: SEC EDGAR, Meldung Form 10-12B (Registrierung der
  abgespaltenen Firma) mit Datum, seit 1996. Grob 30 bis 60 Fälle pro Jahr in
  den USA (Schätzung, im Datencheck zu zählen). Kurse von Yahoo, aber
  übernommene oder pleite gegangene Abspaltungen fehlen dort (Ergebnis wäre
  zu freundlich).
- Kosten und Umsetzbarkeit: normale US-Aktien, oft mittelgroß, Kosten
  mäßig. Beim MT5-Demokonto vermutlich nicht handelbar.
- Nähe zu bisherigen Ideen: ein Ereignis aus SEC-Meldungen wie Insider und
  Odd-Lot, aber ein anderer Grund (Zwangsverkauf statt Wissen der Insider).
  Kein Kursmuster wie Trend oder Momentum.
- Erwartung nach Veröffentlichung: bekannt seit 1993 (Cusatis, Miles,
  Woolridge), trotzdem in beiden neueren Arbeiten noch da. Realistisch
  kleiner als gemessen, eher wenige Prozent pro Jahr.
- Auswahlregeln erfüllt: 1 teils (Zwang folgt aus Indexregeln, der Gewinn
  ist aber ein Muster), 2 ja (Indexfonds müssen verkaufen), 3 ja (2001 bis
  2013 und 2000 bis 2022), 4 teils (wenige hundert Fälle, Fehlen
  verschwundener Firmen).
- Trefferchance gegen Gewinngröße: mittel und mittel; großes Problem ist die
  Datenlücke bei verschwundenen Firmen.
- Stand: neu (wartet auf Awa)

### I-20261129-2: SPACs unter dem Treuhandwert

- Kernidee: Eine SPAC ist eine leere Firma, die Geld auf einem
  Treuhandkonto hält und eine Firma zum Kaufen sucht. Jeder Aktionär kann
  vor dem Kauf sein Geld plus Zinsen zurückverlangen. Regel: SPAC-Aktien nur
  kaufen, wenn sie unter dem Treuhandwert je Aktie handeln, und vor dem
  Firmenkauf zurückgeben.
- Quelle: Klausner, Ohlrogge, Ruan: "A Sober Look at SPACs", 2020,
  https://corpgov.law.harvard.edu/2020/11/19/a-sober-look-at-spacs/ (47
  SPACs 2019 bis 2020: wer zurückgab, kam auf 11,6 % pro Jahr "with
  essentially no downside risk", inklusive geschenkter Optionsscheine). Die
  Folgearbeit "A Second Look at SPACs" (2022) nennt keine neue Zahl dazu.
- Warum Profis es liegen lassen: Sie lassen es nicht ganz liegen, es gibt
  eigene SPAC-Fonds. Aber viele kleine SPACs sind zu klein, und
  Kleinanleger verkaufen manchmal unter dem Treuhandwert.
- Kostenlose Daten: SEC EDGAR (Prospekt 424B4 mit Treuhandbetrag, 8-K zur
  Rückgabe). Viele Fälle seit 2020 (sehr viele SPACs 2020 und 2021). Kurse
  aufgelöster SPACs fehlen bei Yahoo meistens.
- Kosten und Umsetzbarkeit: geringe Kursschwankung, aber Rückgabe muss man
  beim Broker beantragen. Mit MT5 nicht machbar, bräuchte ein US-Depot.
- Nähe zu bisherigen Ideen: sehr nah an den geschlossenen Fonds (Kauf unter
  einem festen inneren Wert). Der Unterschied ist das Rückgaberecht, das den
  Abstand vertraglich schließt.
- Erwartung nach Veröffentlichung: Die 11,6 % stammen aus der SPAC-Blase und
  enthalten Optionsscheine. Heute eher Geldmarktzins plus wenig, also
  sicher, aber vermutlich nicht "Markt schlagen".
- Auswahlregeln erfüllt: 1 ja (Rückgaberecht im Vertrag), 2 teils
  (Kleinanleger verkaufen freiwillig zu billig), 3 nein (nur ein Zeitraum
  geprüft), 4 teils (viele Fälle, aber erst seit wenigen Jahren).
- Trefferchance gegen Gewinngröße: hohe Trefferchance, kleiner Gewinn.
- Stand: neu (wartet auf Awa)

## Verworfen

- 29.11.2026, **Herabgestufte Anleihen (Fallen Angels):** Versicherer müssen
  Anleihen nach Herabstufung auf Ramsch verkaufen (Ellul, Jotikasthira,
  Lundblad, Journal of Financial Economics 2011,
  https://papers.ssrn.com/ab_id=1362190). Eine zweite Arbeit fand aber kaum
  Preisdruck durch diesen Zwang, der Rückgang kommt meist von schlechten
  Nachrichten (Ambrose, Cai, Helwege 2010,
  https://www.newyorkfed.org/medialibrary/media/research/conference/2010/cb/Ambrose_Cai_Helwege1.pdf).
  Dazu sind Kurse einzelner Anleihen nicht kostenlos. Grund: Befunde
  widersprüchlich, keine Gratisdaten.
