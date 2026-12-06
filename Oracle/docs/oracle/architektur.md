# Zielarchitektur

Oracle sammelt und versioniert Belege, strukturiert Ereignisse, bewertet Quellen und formuliert Forschungsfragen. Argos prüft Daten, führt Ereignisstudien und Simulationen durch und verantwortet die statistischen Urteile. Die bisherige Argos Execution Engine verantwortet jede Aufnahme und Ausführung einer Demostrategie.

```mermaid
flowchart LR
    S[Offizielle Feeds und Datenanbieter] --> C[Oracle-Datenerfassung]
    C --> R[Unveränderte Antwortbytes und Abrufbelege]
    R --> E[Ereignisse und Quellenprüfung]
    E --> I[Wirtschaftliche Analyse und Gegenargumente]
    I --> H[Registrierte Hypothese]
    H -->|Versionierter Prüfauftrag| A[Argos Research und Validation]
    A -->|Prüfergebnis und Laufzettel| M[Forschungsarchiv]
    M --> I
    A -->|Separates Argos-Freigabeverfahren| X[Argos-Demoausführung]
```

Oracle läuft zunächst als lokales Python-Modul in der vorhandenen Argos-Umgebung. MySQL 8.4 LTS mit InnoDB hält Metadaten und den Forschungsstand. Große Rohantworten bleiben in der dateibasierten Ablage. Parquet und DuckDB folgen bei messbarem Bedarf für analytische Abfragen. Das Argos-Dashboard erhält später eine lesende Ansicht auf geprüfte Oracle-Exporte.

## Module und Zuständigkeiten

| Modul | Aufgabe und erstes sinnvolles Inkrement |
|---|---|
| Datenerfassung | FRED/ALFRED für ausgewählte Reihen und der Fed-RSS-Feed für geldpolitische Pressemitteilungen. Jeder Abruf bekommt Originalquelle, Antwortprüfsumme, Abrufzeit, Quellenversion und Verarbeitungsstatus. |
| Ereignisse | Regelbasierte Normalisierung, zunächst Erhöhung, Senkung, unveränderte Zinsen und Liquiditätsmaßnahmen. Die Taxonomie kann Geldpolitik, Konjunktur, Geopolitik, Produktion, Unternehmen, Technologie, Medizin, Energie, Umwelt und Finanzmärkte abdecken. Unklare Kandidaten gehen in die Überprüfung. |
| Quellenprüfung | Belege je Aussage, Primärquelle, unabhängige Bestätigungen, Widersprüche, Zeitqualität, Vollständigkeit und Extraktionsqualität separat halten. Ein Bericht und seine Weiterverbreitungen zählen als eine Belegkette. Qualitätswerte sind nachvollziehbare Heuristiken. |
| Wissensgraph | Quellenbelegte Beziehungen zwischen Unternehmen, Branchen, Ländern, Ressourcen und Instrumenten mit fachlicher Gültigkeit und Bekanntheitszeit. Bestätigte, vermutete und widerlegte Kanten bleiben unterscheidbar. NetworkX kann bei Bedarf eine Sicht auf MySQL-Daten erzeugen. |
| Wirtschaftliche Analyse | Analyst erfasst direkte und indirekte Folgen. Skeptic prüft Einpreisung, Gegenbelege und Alternativerklärungen. Historian sucht Analogien mit demselben Informationsstand. Researcher legt Zielgröße, Stichprobe, Benchmark, Zeithorizont und Ablehnungskriterien fest. Jede Rolle speichert Modell und Eingabebelege. |
| Hypothesenregister | Eindeutige Hypothesen- und Familienkennungen, Vorgänger, Vergleichsdesign, Vorregistrierung, Prüfsummen und Sperre vor Auswertung. Ähnliche Ideen werden vor einem Auftrag im Archiv gesucht. |
| Argos-Übergabe | Lokale versionierte JSON-Artefakte, verständliche Ablehnungsgründe und Argos-Laufzettel. Ein zweiter identischer Import liefert die vorhandene Zuordnung zurück. |
| Forschungsarchiv | Ergebnisse, Ausschlüsse, gescheiterte Varianten, Grenzen und Reproduktionsdaten erhalten. Fachliche Negativevidenz bleibt für spätere Analyse abrufbar. |

## Quellen und Freigabe

| Quelle | Rolle |
|---|---|
| FRED/ALFRED | MVP. Dieselbe offizielle Schnittstelle liefert Werte und Vintage-Intervalle. Zeitgenaue Aussagen benötigen zusätzlich Veröffentlichungsevidenz. [API-Dokumentation der St. Louis Fed](https://fred.stlouisfed.org/docs/api/fred/series_observations.html) |
| Federal Reserve RSS | MVP. Der offizielle Kanal für geldpolitische Pressemitteilungen ist der erste prospektive Feed. Der konkrete XML-Abruf wird in Phase 1 mit Fixture und Live-Check geprüft. [Offizielle Feed-Liste](https://www.federalreserve.gov/feeds/feeds.htm) |
| GDELT | Danach als Entdeckungsquelle mit getrenntem Indexierungs- und Abrufzeitpunkt. Verlagstexte werden nur bei dokumentierter Berechtigung gespeichert. [GDELT-Datenkatalog](https://gdeltproject.org/data.html) |
| SEC EDGAR | Danach über den bestehenden Client. Benutzerkennung, Abrufrate und Zeitinterpretation prüfen. [SEC-API-Dokumentation](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) |
| Eurostat | Eigene Snapshots ab Beginn der Erfassung. Laut Eurostat enthält die reguläre Datenbank jeweils den aktuellen Stand. [Eurostat API](https://ec.europa.eu/eurostat/web/user-guides/data-browser/api-data-access/api-introduction) |
| EZB, EIA, weitere RSS, Forschung und Social Media | Spätere Adapter nach Datenabdeckung, Nutzungsrechten und konkreter Forschungsfrage. Social Media hat die niedrigste Priorität. |

## Datenqualität und Betrieb

- Anbieter, Originalherausgeber und Erfassungsweg getrennt erfassen. Offizielle Veröffentlichungen, Agenturkopien, Zeitstempel unbekannter Herkunft und nachträgliche Korrekturen bekommen unterschiedliche Evidenzmerkmale. Später eingetroffene Belege oder Zusammenführungen verändern frühere Snapshots nicht rückwirkend.
- Externe Texte sind Daten. Die KI erhält abgegrenzte Textausschnitte und Beleg-IDs mit einem JSON Schema. Der Provideradapter hat keinen Werkzeugzugriff. Oracle überprüft die Ausgabe gegen Schema, bekannte Beleg-IDs und zitierte Textstellen und verwirft unbelegte Behauptungen oder Zeitangaben. Prompt, Modell, Parser, Input-Hash, Ergebnisstatus und Nutzungsdaten werden gespeichert. Mehrere Rollen desselben Modells zählen als eine Modellquelle.
- Providervertrag `analyze(request) -> result`. Die Anfrage enthält Aufgaben- und Schemaversion, Belege, Modellkennung, Ausgabelimit und Run-ID. Das Ergebnis enthält strukturierte Ausgabe, Modellversion, Provider-Request-ID, Tokenzahlen und Status. MVP nutzt einen regelbasierten Pfad mit Offline-Fixtures. LLM-Unterstützung folgt nach Messung am annotierten Ereigniskorpus. Heutige Modelle werden für historische Ergebnisse höchstens als explorative Annotation verwendet.
- Abrufe verwenden erlaubte Quellziele, feste Zeit- und Größenlimits, begrenzte Wiederholungen mit Wartezeit und getrennte Fehlergründe. Fremd-URLs in Texten werden nicht automatisch aufgerufen. Geheime Schlüssel bleiben in der bestehenden Argos-Konfiguration oder der Prozessumgebung. Protokolle enthalten bereinigte URLs und keine Zugangsdaten. Vor Aktivierung jeder Quelle werden Speicherung, Aufbewahrung und Weitergabe festgelegt.
- Daten- und API-Grenze 50 EUR pro Kalendermonat, Monatswechsel in `Europe/Berlin`. Phase 1 plant 0 EUR an gebuchten Zusatzkosten. Bei späteren kostenpflichtigen Diensten reserviert Oracle vor dem Aufruf atomar den maximal erwarteten Betrag in Eurocent samt konservativem Wechselkurs. Unklare Abrechnungen bleiben reserviert. Providerlimits und externe Datenabos sind in derselben Kostenrechnung zu berücksichtigen. Abruf-, Daten- und Kostenfehler gehen in den lokalen Status.
- Vorgeschlagener Takt ab Betriebsphase. Alle 30 Minuten abrufen und auswerten, 07:00 Morgenübersicht, 12:00 Aktualisierung, 18:00 Markt-/Informationsabgleich, 23:00 Tagesanalyse, 23:15 Vorschläge, freitags Wochenbericht. Alle Termine sind in `Europe/Berlin` konfigurierbar. Handelssitzungen kommen aus dem Kalender des jeweiligen Instruments. Periodische Jobs laufen mit begrenzten Wiederholungen und einem Schreibprozess. Forschungsversuche werden ausdrücklich freigegeben.
- Dashboard-Ausbau nach dem Forschungs-MVP. Zuerst Übersicht, Ereignisse, Datenqualität, Hypothesen und Argos-Resultate. Danach World Intelligence, Research Lab und Archiv sowie bei vorhandenen Daten Graph, Regime, Logs und Kosten. Alle Ansichten greifen auf denselben Forschungsstand zurück.
