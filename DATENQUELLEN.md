# Woher kommen die Kursdaten?

| Quelle | Kosten | Wofuer gut | Haken |
|---|---|---|---|
| **yfinance** (Yahoo Finance) | gratis, kein Konto | Start: Tagesdaten fuer Aktien, ETFs, Krypto, Indizes | inoffiziell, kann mal ausfallen, nicht fuer Echtgeld-Handel gedacht |
| **Stooq** | gratis | Lange Tageshistorien, Backup zu Yahoo | weniger Komfort |
| **Alpha Vantage** | gratis mit API-Key (Limit pro Tag) | Tages- und Intraday-Daten, Fundamentaldaten | strenge Abruf-Limits |
| **Tiingo** | gratis-Stufe, guenstiges Abo | saubere Tagesdaten, News | Konto noetig |
| **Broker-APIs** (z. B. Alpaca, Interactive Brokers) | meist gratis mit Konto | Echtzeitdaten und spaeter Paper-/Echtgeld-Trading | erst ab Phase "Paper-Trading" sinnvoll |

**Unser Weg:** Jetzt yfinance (Tagesdaten). Daten spaeter lokal als CSV/Parquet speichern,
damit Backtests reproduzierbar sind. Fuer Paper-Trading dann eine Broker-API (z. B. Alpaca).

**Wichtig:** Bereinigte Kurse (Splits/Dividenden) nutzen, und auf Survivorship Bias achten
(heutige Index-Mitglieder sind die "Ueberlebenden" - das schoent Backtests).
