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
| Geschlossene Fonds | Kauf bei ungewöhnlich großem Abschlag zum Fondswert | kein Beleg (formal +0,60, mit festem Kapital -0,21) | `nischen/`, PR #34-#39 |
| Odd-Lot-Rückkäufe | Rückkaufangebote mit Vorrang für Kleinstaktionäre | ruht (nur 3-9 Fälle pro Jahr) | PR #38 |
| Daytrading (US500, Eröffnungsausbruch) | Intraday-Momentum | archiviert, nach Kosten negativ | `intraday/` |

Zurückgestellt: bezahlte Kursdaten mit verschwundenen Firmen (Awa, 26.11.2026).
Ohne sie sind Studien mit kleinen US-Aktien eher zu freundlich.

## Neue Ideen

(noch keine Runde gelaufen)

## Verworfen

(noch nichts)
