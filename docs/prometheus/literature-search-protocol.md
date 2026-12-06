# Literatur-Suchprotokoll

**Phase 0 · Entwurf.** Das Protokoll plant reproduzierbare Recherchen mit OpenAlex zur Entdeckung und Crossref für ergänzende Suche, DOI-Abgleich und Publikationsänderungen. Zugriffsbedingungen und Budgets sind im [Quellenregister](scientific-source-registry.md) dokumentiert.

## Registrierung eines Suchlaufs

Vor dem Start legt der Suchauftrag Ziele und Geltungsbereich fest. Er speichert `query_id`, Protokollversion, Forschungsthema, Suchmodus, Abfragezeitraum, Zeitstempel mit UTC-Offset, ausgewählte Quellen, gewünschte Dokumenttypen, Einschlusskriterien, max. Umfang und Rollenkennung. Ein separates `search_run_id` kennzeichnet jeden Versuch. Ausgeschriebene Suchbegriffe, Anbieterparameter, Adapterversion, Seitenreihenfolge und Suchrang machen den Lauf nachvollziehbar. Anbieterabhängige Übersetzungen einer Abfrage bleiben gemeinsam gespeichert.

| Suchmodus | Vorgeschlagenes Vorgehen |
|---|---|
| Entdeckung | Pro Thema mehrere kurze Anfragen mit Suchbegriffen, Synonymen und, falls nötig, Fachbegriffen in weiteren Sprachen. In OpenAlex über `GET /works` mit `search` und passenden Filtern. In Crossref über `GET /works` etwa mit `query.bibliographic`. Normalisierte Parameter gehören zum Suchprotokoll. |
| DOI und bekannte Fassung | DOI in kanonische Form überführen und die registrierten Fassungsmetadaten prüfen. Fehlender Treffer bei einem einzelnen Index bleibt als solcher erhalten. |
| Aktualisierung | Mit gespeicherter Abdeckung und überlappendem Zeitraum suchen, um verspätet indexierte Publikationen zu erfassen. Bereits verknüpfte Fassungen vor einem Review oder einer Berichtsfreigabe auf Korrektur, Rückzug oder neue Version prüfen. |

Beispiel für `PRO-02` sind getrennte Abfragen nach `"time series momentum"`, `"trend following" futures` und `"time series momentum" transaction costs`. Deutschsprachige Begriffe, Gegenbegriffe und Referenzlisten können zusätzliche Treffer liefern. Prometheus meldet die tatsächlich befragten Quellen und die Abdeckung der Suchanfrage.

Der MVP beginnt mit nutzergesteuerten, wiederholbaren Läufen. Das spätere Betriebsmodell sieht tägliche Suche und Klassifizierung, wöchentliche Detailanalyse und Forschungsvorschläge, monatliche Übersicht über bekannte Widersprüche und quartalsweise Priorisierung vor. Zeitsteuerung und Intervall werden erst bei diesem Ausbau je Arbeitsablauf festgelegt.

## Klassifizierung und Auswahl

| Fachgebiet | Unterkategorien |
|---|---|
| Quantitative Finance | Asset Pricing, Alpha Research, Portfolio Theory |
| Financial Econometrics | Zeitreihen, Regression, Kausalität |
| Market Microstructure | Liquidität, Orderbücher, Handelsausführung |
| Behavioral Finance | Überreaktionen, Herdenverhalten, Aufmerksamkeit |
| Macroeconomics | Geldpolitik, Konjunktur, Inflation |
| Machine Learning | Forecasting, Regularisierung, Feature Selection |
| Mathematical Statistics | Hypothesentests, Bootstrap, Bayes-Statistik |
| Alternative Data | Satelliten, Logistik, Nachrichten |
| Risk Management | Extremrisiken, Drawdowns, Abhängigkeiten |
| Scientific Methodology | Reproduzierbarkeit, Overfitting, Multiple Testing |

Prometheus schlägt Kategorien mehrwertig vor und versieht jede Zuordnung mit einer Taxonomieversion. Stabile Fach-IDs und Zuordnung zu Mnemosyne anhand des bestehenden Registers sind vor Implementierung gemeinsam festzulegen. Ein menschlicher Review kann Zuordnungen mit Begründung ändern.

Berücksichtigt werden Publikationen zur registrierten Frage, zur einschlägigen Methodik oder zum Gegenbeleg. Screening protokolliert `include`, `exclude` oder `needs_review` mit Gründen wie fachfremd, Duplikat derselben Version, Volltextrechte ungeklärt, unklare Version, fehlende Methode oder korrigiert/zurückgezogen. Fehlende Daten können die Eignung als Replikationspilot herabsetzen. Fachlich einschlägige negative oder widersprüchliche Ergebnisse bleiben sichtbare Literaturbefunde.

### Vorgeschlagenes Ranking für Arbeitspakete

| Kriterium | Gewicht | Bewertungsbeleg |
|---|---:|---|
| Wissenschaftliche Relevanz | 25 % | Übereinstimmung mit Forschungsfrage und Mechanismus |
| Datenverfügbarkeit | 25 % | Belegter Zugang, Lizenz, Version und Fitness der Daten |
| Methodische Transparenz | 20 % | Formeln, Parameter und empirisches Verfahren dokumentiert |
| Argos-Kompatibilität | 15 % | Datenformate, Rechenbedarf und vorhandener Ausführungspfad |
| Unabhängige Evidenz | 10 % | Unabhängige Stichproben oder Teams, belegte Gegenbefunde |
| Neuartigkeit | 5 % | Offene Forschungslücke gegenüber dem Mnemosyne-Bestand |

Je Kriterium stehen `0` für nachgewiesen nicht erfüllt, `1` für begrenzt, `2` für teilweise und `3` für durch Beleg erfüllt. Unbewertete Kriterien bleiben `unknown`. Bei offenen Kriterien zeigt das Screening den möglichen Wertebereich von der gewichteten bekannten Untergrenze bis zur Obergrenze einschließlich des höchsten möglichen Beitrags aller offenen Kriterien. Vollständige Bewertungen ergeben den gewichteten Wert für die Ressourcenpriorisierung. Reproduzierbarkeit, statistische Qualität, wirtschaftliche Übertragbarkeit und Evidenzstand erhalten in der späteren Untersuchung eigene Einträge.

## Audit und Fehlerfälle

1. Antwortmetadaten mit Anbieter, Protokollversion, bereinigter Anfrage, Datum, Cursor, Original-ID, Ergebnisrang, Antwortstatus und ggf. erlaubter Prüfsumme ablegen. Fassungstreffer nach normalisierter DOI und Quell-ID zusammenführen. Kandidaten für werkbezogene Versionsbeziehungen zur Sichtung vorlegen.
2. Je Anbieter erfolgreiche Seiten, Treffer, verworfene oder doppelte Treffer, Wiederholungen, Warnungen und Stoppgrund erfassen. Fehlschläge, Rechteprobleme, Budgetlimit und fehlende zweite Seite erzeugen `partial` oder `blocked` statt einer scheinbar vollständigen leeren Suche. Der zuletzt bestätigte Cursor beziehungsweise das tatsächlich eingelesene Zeitfenster bleibt weiterverwendbar.
3. Ein Wiederanlauf mit identischem Datenstand verarbeitet gespeicherte Seiten und kanonische Veröffentlichungsidentitäten idempotent. Bei ungültigem Cursor kontrolliert neu abrufen und Treffer anhand dokumentierter Identitäten zusammenführen. Der frühere Suchlauf bleibt mit seinem damaligen Datenstand erhalten.
4. Nach Screening verknüpft der Reviewer das Werk mit einer exakten Fassung. Unklare Dubletten oder widersprüchliche Metadaten gehen mit Originalbelegen in die Sichtung. Bei einem Retraktionstreffer die betroffenen Versionen, Claims und Berichte markieren und offene Verwendungen prüfen.

Abnahmemessung mit Provider-Fixtures umfasst erfolgreiche und leere Antworten, Antwortschemaänderung, DOI-Duplikate, mehrere Fassungen, niedrige Limits, `429`, Netzwerkfehler, unterbrochene Paginierung und einen Lauf, dessen Ergebnisse mit denselben Fixtures und Einstellungen wiederholbar sind. Live-Aufrufe gelten als gesonderter Konnektortest.
