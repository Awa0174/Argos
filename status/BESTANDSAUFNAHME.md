# Bestandsaufnahme: Was läuft schon, was nicht?

Stand: 19.11.2026. Die gleiche Liste steht maschinenlesbar in `bausteine.json` (für die Oberfläche).

## Die Zustände

| Zeichen | Bedeutung | Anzahl |
|---|---|---|
| 🟢 echt | Läuft mit echten Daten | 1 |
| 🟡 nur künstlich | Gebaut, Tests grün, aber nur mit künstlichen Daten geprüft | 47 |
| 🟠 wartet auf dich | Gebaut, braucht noch einen Schlüssel oder Daten von dir | 26 |
| 🔵 teilweise | Nur teilweise oder als Ersatz gebaut | 4 |
| ⚪ nicht gebaut | Bewusst nicht gebaut (Begründung in der Anleitung) | 7 |
| ⚫ fehlt | Idee noch nicht geschickt, nichts gebaut | 5 |

**Wichtig:** Alle Tests sind grün (421 Tests in 9 Bereichen plus Paper Trading). Grün heißt aber nur: Der Code rechnet mit erfundenen Daten richtig. Ob ein Signal mit echten Kursen Geld verdient, hat noch kein Baustein gezeigt.

## Bereiche

| Bereich | Nummern | Wo | Auf dem Laptop | Tests |
|---|---|---|---|---|
| A Risiko-Schicht | 1-10 | main | ja | 13 OK |
| B Validierung | 11-20 | main | ja | 25 OK |
| C Gold-Signale | 21-30 | main | ja | 16 OK |
| D Makro und Zentralbanken | 31-40 | main | ja | 31 OK |
| E Nachrichtenmotor | 41-50 | PR #3 (nicht gemergt) | nein | 79 OK |
| F Geopolitik | 51-60 | PR #4 (nicht gemergt) | ja | 81 OK |
| G Unternehmensanalyse (SEC) | 61-70 | PR #2 (nicht gemergt) | nein | 50 OK |
| H Alternative Daten | 71-80 | PR #1 (nicht gemergt) | nein | 31 OK |
| I Prognosemodelle | 81-90 | PR #5 (nicht gemergt) | nein | 88 OK |

## A Risiko-Schicht (1-10)

| Nr | Baustein | Zustand | Braucht | Hinweis |
|---|---|---|---|---|
| 1 | Positionsgröße nach Risiko | 🟡 nur künstlich |  | Hängt schon im Paper Trading, hat dort aber noch keine echte Order geprüft. |
| 2 | Tagesverlust-Sperre | 🟡 nur künstlich |  | Hängt schon im Paper Trading, hat dort aber noch keine echte Order geprüft. |
| 3 | Stops nach Schwankung (ATR) | 🟡 nur künstlich |  | Hängt schon im Paper Trading, hat dort aber noch keine echte Order geprüft. |
| 4 | Drawdown-Wächter | 🟡 nur künstlich |  | Hängt schon im Paper Trading, hat dort aber noch keine echte Order geprüft. |
| 5 | Klumpenrisiko (Korrelation) | 🟡 nur künstlich |  | Hängt schon im Paper Trading, hat dort aber noch keine echte Order geprüft. |
| 6 | Spread-Schutz | 🟡 nur künstlich |  | Hängt schon im Paper Trading, hat dort aber noch keine echte Order geprüft. Greift im Backtest nie, weil Tagesdaten keine echten Spreads haben. |
| 7 | Slippage-Schutz | 🟡 nur künstlich |  | Hängt schon im Paper Trading, hat dort aber noch keine echte Order geprüft. |
| 8 | Termin-Sperre (FOMC) | 🟡 nur künstlich |  | Hängt schon im Paper Trading, hat dort aber noch keine echte Order geprüft. |
| 9 | Exposure-Budgets | 🟡 nur künstlich |  | Hängt schon im Paper Trading, hat dort aber noch keine echte Order geprüft. |
| 10 | Notaus | 🟡 nur künstlich |  | Hängt schon im Paper Trading, hat dort aber noch keine echte Order geprüft. |

## B Validierung (11-20)

| Nr | Baustein | Zustand | Braucht | Hinweis |
|---|---|---|---|---|
| 11 | Replay-Check gegen Zukunftsblick | 🟡 nur künstlich |  | Echter Lauf mit Yahoo noch nicht gemacht (kein Bericht auf dem Laptop). |
| 12 | Walk-Forward | 🟡 nur künstlich |  |  |
| 13 | Monte-Carlo | 🟡 nur künstlich |  |  |
| 14 | Kosten-Simulation | 🟡 nur künstlich |  |  |
| 15 | Vergleich mit einfachen Strategien | 🟡 nur künstlich |  |  |
| 16 | Holdout-Tresor | 🟡 nur künstlich |  | Erst ganz am Ende und nur einmal öffnen. |
| 17 | Paper Trading auf MT5 | 🟢 echt |  | Trockenlauf mit MetaQuotes-Demokonto läuft fehlerfrei. Noch keine echte Demo-Order (--handeln). Die neue Version mit Statuszeilen liegt nur auf dem Laptop, nicht im Repo. |
| 18 | Vorhersage-Gedächtnis | 🟡 nur künstlich |  | Wird vom Paper Trading benutzt, hat aber noch keine echte Vorhersage ausgewertet. |
| 19 | Signifikanz-Tests | 🟡 nur künstlich |  |  |
| 20 | Verfalls-Erkennung | 🟡 nur künstlich |  |  |

## C Gold-Signale (21-30)

| Nr | Baustein | Zustand | Braucht | Hinweis |
|---|---|---|---|---|
| 21 | Mehrere Zeitfenster | 🟡 nur künstlich |  |  |
| 22 | Gold-Dollar-Divergenz | 🟡 nur künstlich |  |  |
| 23 | Handelszeiten (Asien/Europa/US) | 🔵 teilweise |  | Mit Tagesdaten nur Nacht gegen US-Tag. Getrennt geht erst mit Stundendaten aus MT5. |
| 24 | Ausbruch mit Volumen | 🟡 nur künstlich |  |  |
| 25 | Mean Reversion | 🟡 nur künstlich |  |  |
| 26 | Volatilitäts-Kompression | 🟡 nur künstlich |  |  |
| 27 | VWAP-Abstand | 🔵 teilweise |  | Ersatz: 20-Tage-VWAP aus Tagesdaten statt echtem Intraday-VWAP. |
| 28 | Order Flow | ⚪ nicht gebaut |  | Braucht kostenpflichtige CME-Tickdaten. |
| 29 | Spot-Futures-Basis | ⚪ nicht gebaut |  | Kein sauberer Spot-Goldpreis bei Yahoo. |
| 30 | Cross-Asset-Bestätigung | 🟡 nur künstlich |  |  |

## D Makro und Zentralbanken (31-40)

| Nr | Baustein | Zustand | Braucht | Hinweis |
|---|---|---|---|---|
| 31 | Überraschungs-Detektor (Wirtschaftsdaten) | 🟠 wartet auf dich | FRED_API_KEY |  |
| 32 | Veröffentlichungs-Zeitstempel (ALFRED) | 🟠 wartet auf dich | FRED_API_KEY |  |
| 33 | Inflations-Nowcast | 🟠 wartet auf dich | FRED_API_KEY |  |
| 34 | Arbeitsmarkt-Revisionen | 🟠 wartet auf dich | FRED_API_KEY |  |
| 35 | Zentralbank-Sprache | 🟡 nur künstlich |  | Fed-Texte lädt das Programm selbst (ohne Schlüssel), noch nie echt gelaufen. EZB-Texte musst du selbst ablegen. |
| 36 | (Idee noch nicht geschickt) | ⚫ fehlt |  |  |
| 37 | (Idee noch nicht geschickt) | ⚫ fehlt |  |  |
| 38 | (Idee noch nicht geschickt) | ⚫ fehlt |  |  |
| 39 | (Idee noch nicht geschickt) | ⚫ fehlt |  |  |
| 40 | (Idee noch nicht geschickt) | ⚫ fehlt |  |  |

## E Nachrichtenmotor (41-50)

| Nr | Baustein | Zustand | Braucht | Hinweis |
|---|---|---|---|---|
| 41 | Nachrichten sammeln (GDELT, RSS) | 🟡 nur künstlich |  | GDELT braucht keinen Schlüssel, wurde aber noch nie echt abgerufen. |
| 42 | Meldungen einordnen | 🟡 nur künstlich |  | Nur an 43 selbst geschriebenen Schlagzeilen gemessen. |
| 43 | Dubletten erkennen | 🟡 nur künstlich |  |  |
| 44 | Unabhängige Quellen zählen | 🟡 nur künstlich |  |  |
| 45 | Zeitstempel je Meldung | 🟡 nur künstlich |  |  |
| 46 | Abgleich mit Primärquellen | 🟡 nur künstlich |  |  |
| 47 | Passt die Kursreaktion? | 🟡 nur künstlich |  |  |
| 48 | Neuigkeitswert | 🟡 nur künstlich |  |  |
| 49 | Stimmung | 🟡 nur künstlich |  |  |
| 50 | Mehrere Sprachen | 🟡 nur künstlich |  |  |

## F Geopolitik (51-60)

| Nr | Baustein | Zustand | Braucht | Hinweis |
|---|---|---|---|---|
| 51 | Zölle | 🟠 wartet auf dich | eigene CSV-Daten (massnahmen, importe) |  |
| 52 | Sanktionen | 🟠 wartet auf dich | eigene CSV-Daten; OFAC-Liste lädt das Programm selbst |  |
| 53 | Export-Beschränkungen | 🟠 wartet auf dich | eigene CSV-Daten | Rohstoffanteile in den Beispieldaten sind ungeprüfte Näherungen. |
| 54 | Gesetzes-Tracker | 🟠 wartet auf dich | eigene CSV-Daten (gesetze.csv) |  |
| 55 | Wahl-Szenarien | 🟠 wartet auf dich | eigene CSV-Daten (umfragen.csv) |  |
| 56 | Konflikt-Index (GDELT) | 🟡 nur künstlich |  | Läuft ohne Schlüssel, noch nie echt abgerufen. Demo-Validierung Gold: nichts bestanden (erwartet bei Zufallsdaten). |
| 57 | Diplomatische Reaktionen | 🟠 wartet auf dich | eigene CSV-Daten (aussagen.csv) |  |
| 58 | Meerengen (Schiffsverkehr) | 🟠 wartet auf dich | PortWatch-Datei von dir (transits.csv) | Referenzwerte in referenz/engpaesse.csv sind ungeprüfte Näherungen. |
| 59 | Medien-Vergleich | 🟠 wartet auf dich | eigene CSV-Daten (artikel.csv) |  |
| 60 | Szenario-Buch | 🟠 wartet auf dich | eigene Szenarien |  |

## G Unternehmensanalyse (SEC) (61-70)

| Nr | Baustein | Zustand | Braucht | Hinweis |
|---|---|---|---|---|
| 61 | Quartalsbericht-Vergleich | 🟠 wartet auf dich | SEC_USER_AGENT (Name und Mail, kostenlos) |  |
| 62 | Gewinn-Überraschung | 🟠 wartet auf dich | SEC_USER_AGENT (Name und Mail, kostenlos) |  |
| 63 | Prognose angehoben/gesenkt | 🟠 wartet auf dich | SEC_USER_AGENT (Name und Mail, kostenlos) |  |
| 64 | Ad-hoc-Meldungen (8-K) | 🟠 wartet auf dich | SEC_USER_AGENT (Name und Mail, kostenlos) |  |
| 65 | Insider-Käufe | 🟠 wartet auf dich | SEC_USER_AGENT (Name und Mail, kostenlos) |  |
| 66 | Schulden-Warnung | 🟠 wartet auf dich | SEC_USER_AGENT (Name und Mail, kostenlos) |  |
| 67 | Margen-Warnung | 🟠 wartet auf dich | SEC_USER_AGENT (Name und Mail, kostenlos) |  |
| 68 | Investitions-Warnung | 🟠 wartet auf dich | SEC_USER_AGENT (Name und Mail, kostenlos) |  |
| 69 | Stellenanzeigen | ⚪ nicht gebaut |  | Keine gute kostenlose Quelle. |
| 70 | Patente | ⚪ nicht gebaut |  | Später möglich, PatentsView braucht einen Schlüssel. |

## H Alternative Daten (71-80)

| Nr | Baustein | Zustand | Braucht | Hinweis |
|---|---|---|---|---|
| 71 | Parkplätze per Satellit | ⚪ nicht gebaut |  | Kostenlose Bilder zu grob. |
| 72 | Fabrikbau per Satellit | ⚪ nicht gebaut |  | Aufwand hoch, Nutzen fraglich. |
| 73 | Schiffs-Positionen (AIS) | 🔵 teilweise |  | Rohe AIS-Daten nur teuer. Gebaut ist ein Meerengen-Monitor mit PortWatch, keine Strategie. |
| 74 | Hafenstau | 🔵 teilweise |  | Nur Monitor, Liegezeiten gibt es nur kostenpflichtig. |
| 75 | Fracht (BDRY, Cass) | 🟠 wartet auf dich | FRED_API_KEY |  |
| 76 | Öl- und Gaslager (EIA) | 🟠 wartet auf dich | EIA_API_KEY |  |
| 77 | Stromausfälle (Ereignisstudie) | 🟠 wartet auf dich | eigene Ereignisliste als CSV |  |
| 78 | Wetter (Open-Meteo) | 🟡 nur künstlich |  | Kein Schlüssel nötig, noch nie echt abgerufen. |
| 79 | Google-Suchinteresse | 🟠 wartet auf dich | Google-Trends-Dateien von dir |  |
| 80 | Händlerpreise | ⚪ nicht gebaut |  | Webshops auslesen verstößt oft gegen deren Regeln. |

## I Prognosemodelle (81-90)

| Nr | Baustein | Zustand | Braucht | Hinweis |
|---|---|---|---|---|
| 81 | Marktphasen (Regime) | 🟡 nur künstlich |  |  |
| 82 | Strukturbrüche | 🟡 nur künstlich |  |  |
| 83 | Gradient Boosting | 🟡 nur künstlich |  |  |
| 84 | Ereignisse aus Nachrichten | 🟡 nur künstlich |  | Regel-Variante läuft ohne Schlüssel. Die Claude-Variante braucht ANTHROPIC_API_KEY und kostet Geld. |
| 85 | Belegte Recherche mit Claude | 🟠 wartet auf dich | ANTHROPIC_API_KEY (kostet Geld) |  |
| 86 | Ensemble | 🟡 nur künstlich |  |  |
| 87 | Kalibrierung | 🟡 nur künstlich |  |  |
| 88 | Enthaltung | 🟡 nur künstlich |  |  |
| 89 | Drift-Erkennung | 🟡 nur künstlich |  |  |
| 90 | Nutzen jeder Datenquelle (Ablation) | 🟡 nur künstlich |  |  |
