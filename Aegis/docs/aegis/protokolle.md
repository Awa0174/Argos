# Validation Protocol Specification

**Vorschlag.** Ein Protokoll ist eine vor Auswertungsbeginn versiegelte, unveränderliche Version mit `protocol_id`, `version`, `schema_version`, `protocol_sha256`, Registrierungszeit in UTC und Vorgängerverweis. Jede Testdefinition benennt `test_id`, `method_version`, `gate`, Pflichtstatus, Eingabeschema, anzuwendenden Datenmodus, Nullhypothese, Effekt und Einheit, Side, Schwelle mit Vergleichsoperator, Mindestinformation, gegebenenfalls Konfidenz- und Signifikanzniveau, Abbruchregel, Annahmen und Ergebnisstatus. Eine Änderung erzeugt eine neue Version und einen Eintrag in der Forschungslinie.

| Abschnitt | Pflichtangaben vor der Versiegelung |
|---|---|
| Identität und Zweck | Hypothesen-ID plus Fassung und Hash, Strategie-ID plus Code-/Parameter-Hash, Varianten und Familien, Erfasser, Forschungsfrage und Zweck `exploratory` oder `confirmatory`. |
| Zeit und Daten | Je Rolle ein Manifest mit Quelle, Herkunft, Verfügbarkeit, Handelssitzung, Zeitzone, Prüfsummen, Roh- und Transformationsversion. Halbintervalle `[von, bis)` für Entwicklung, Folds, finalen Holdout und Prospektive. Warmup separat, Labelhorizont und Purging/Embargo soweit anwendbar. |
| Ausführung | Kalender, Instrumente, Währung, Preis- und Signalverfügbarkeit, erster ausführbarer Kurs, Positions- und Cash-Modell, Kostenannahmen, Handelssperren bei Lücken und Start-/Endzustand. |
| Statistische Zielgröße | Primäre Kennzahl, Benchmark, Effekt-Richtung und minimal relevanter Effekt, Nullmodell, Korrekturfamilie, Mindestinformation, Power-Plan, Intervall und vorab festgelegte Diagnosen. |
| Robustheit | Baseline und 2×-Kosten, ergänzende Kostenfaktoren, Parameter-Nachbarschaft auf Entwicklungsdaten, Placebo-Konstruktion und Matching, Exposure-Maße und Risiko. |
| Reproduktion | Eingabe- und Codehashes, Dependency-Lock, versionierte Seed-Ableitung je Test, Zahl der Ziehungen, Referenzfälle, Toleranzen und kanonisches Berichtsschema. |
| Abschluss | Welche Gates verpflichtend sind, Nachweis unabhängiger Reproduktion, Holdout-Kontingent und Freigabeumfang, prospektive Mindestinformation, Monitoring- und Suspendierungsregeln, Risikolimits und Laufzeit. |

Die Validierung prüft chronologische Fenster, Versionen und Aktualität aller Nachweise. Für künftig eintreffende Daten versiegelt der Auftrag vorab Auswahl- und Erfassungsregeln. Der konkrete Partitionshash wird nach Eintreffen attestiert und auf das eingefrorene Regelwerk geprüft. Explorative Ergebnisse sind Forschungsdaten. Sie können einen neuen bestätigenden Auftrag auf unabhängiger Evidenz begründen.

Das erste Tagesprofil übernimmt die fünf Legacy-Pflichtprüfungen in der Baseline. Änderungen an Schwellen und statistischen Definitionen werden durch eine Protokollversion, einen Vergleich auf festgelegten Entwicklungs-Fixtures und die fachliche Freigabe dokumentiert. [Legacy-Gates](../../../regeln_pruefen.py) · [Methodik](methodik.md)

## Familienprofile

| Profil | Gemeinsame Pflicht und Spezialisierung |
|---|---|
| Regelbasiert täglich, MVP | Kausaler Zeitstand, Replay und Mutation, Walk-Forward, Kosten und Timing, Benchmark, Parameterrobustheit, Mehrfachtests, unabhängige Reproduktion, Holdout, Prospektive. Rollierend 4:1 als Planungsstart. Kürzere vorhandene 2:1-/3:1-Spezifikationen vorab begründen. |
| Event-driven, danach | Verfügbarkeit und handelbare Zeit nach Ereignis, Ereigniscluster und deduplizierte Fenster, passende Placeboevents, fall- oder risikogematchte Kontrolle. Purging beim Überschneiden von Wirkungsfenstern. |
| ML, danach | Feature- und Labelzeitpunkte, Mutation von Rohdaten, Purging/Embargo, verschachtelte zeitliche Optimierung, erneutes Fitting je Fold, Ablation, Produktrisiken und Prospektive. |
| Cross-Asset, danach | Punkt-in-Zeit-Universum, asynchrone Kalender und Währungsumrechnung, gemeinsames Resampling, vergleichbares Risiko und Leverage, gegebenenfalls zuvor registrierte Faktoren. |
| Intraday, danach | Zeitzonen und Handelssitzungen, Datenlücken und Quote-Frische, Signal- und Ausführungszeitpunkt, Bid/Ask plus additive Kosten, Blockung auf Sitzungs- oder Ereignisebene. |

# Statistical Test Catalogue

| ID / Gate | Eingabe und Methode | Entscheidung und Voraussetzungen |
|---|---|---|
| REG / 00 | Versiegelter Auftrag, Strategie- und Forschungslinie, Fenster und Variantenregister | Fehlende Pflichtfelder, Konflikte oder unregistrierte Änderungen blockieren. |
| DQ / 01 | Unsortierte, doppelte, fehlende, nicht verfügbare oder unplausible Kurse, Quellabgleich, Corp Actions, Delistings und Revisionen | Widersprüchliche Daten sind `INVALID`. Fehlende entscheidende Provenienz ergibt `INCONCLUSIVE`. Kalender, zeitliche Granularität, Lückentoleranzen und Materialität gelten je Familie. |
| LEAK / 01 | Präfix-Replay und Future Mutation auf Rohdaten später als der Cutoff, kausaler Neuaufbau für Features und Training | Frühere Entscheidungen müssen bei gleichem Seed innerhalb definierter Toleranz identisch bleiben. Signal, Zielgewicht und Ausführungsplan prüfen. Kontrollfälle umfassen `shift(-1)` und Vollstichproben-Normalisierung. |
| COST / 02 | Identischer Ausführungspfad bei 1×, 1,5×, 2× und 3× auf dem registrierten Kapital-/Kostenmodell | Baseline und 2× mit registrierter wirtschaftlicher Grenze. Kostenzerlegung und kritische Kostenschwelle berichten. Nicht handelbare Fills blockieren. |
| BENCH / 02 | Vergleich synchroner Nettoerträge gegen passende registrierte Benchmark bei gemeinsamem Risiko-/Kapitalbezug | Mindestnettoeffekt und Expositionskennzahlen gelten gemäß Vertrag. Buy-and-Hold bleibt Standardreferenz für geeignete Long-only-Strategien. |
| NET / 03 | Primärer benchmarkbereinigter Nettoeffekt mit HAC oder kalibriertem gepaartem Block-Bootstrap | Effekt, Intervall, korrigierte Evidenz und Mindestinformation ausweisen. `PASS` erfordert die registrierte Evidenz und wirtschaftlich relevante Größe. Unterpowerte oder unklare Ergebnisse sind `INCONCLUSIVE`. |
| DSR / 03 | PSR- und DSR-Referenz, Legacy-DSR und vollständiges Variantenregister auf vergleichbarer Basis | Klar deklarierte Annahmen und Hürde. Höchststand und Anzahl bleiben nachvollziehbar. Ungeklärte Abhängigkeit oder unbekannte Selektionshistorie blockieren bestätigende Evidenz. |
| MULTI / 03 | Definierte Familie gültiger Einzeltests und registrierte Suche | Holm für registrierte Familien als Ausgangspunkt. FDR und PBO methodisch getrennt mit Eignungsnachweis. |
| WF / 04 | Zeitlich eingefrorene Folds, durchgehender OOS-Ausführungspfad und Zuordnung verfügbarer Labels | Modellauswahl ausschließlich aus den für jeden Fold zulässigen Daten. Übergänge, Kosten und Testkalender stimmen zwischen Prüfungen überein. |
| PLACEBO / 04 | Teststatistik und vergleichbare realisierte Kontrollpfade, mit gemeinsamen Ausführungsvorschriften | Quote, Haltedauer, Markt-/Richtungsexposure, Stückelung der Stichprobe und Zeiten genügen dem protokollierten Matching. Unzureichende Vergleichsfälle sind `INCONCLUSIVE`. 300 Läufe explorativ als Ausgangspunkt. |
| PARAM / 04 | Vorab definierte ein- und mehrdimensionale Nachbarschaft auf Entwicklungsdaten | Grenzwerte für Anteil tragfähiger Varianten, Effektverlust und Sensitivität. Gleiche ausgewählte Parameter in vielen Folds sind eine sekundäre Diagnose. |
| RISK / 04 | MaxDD inkl. Startkapital, Verlustkonzentration und Blockpfade, gegebenenfalls Expected Shortfall | Abdeckung und mögliche Grenzwerte pro Familie. Seltene Verluste und Blocklängen-Sensitivität separat sichtbar halten. |
| REPRO und HOLD / 05 | Handfälle plus unabhängige Testpfade. Fixierter Holdout mit eingefrorener Strategie, einmaliger Zugriffsreservierung und registrierter Schwelle | Signal, Orders, Brutto, Kosten, Netto und Equity innerhalb dokumentierter Toleranz. Unerklärte Abweichung oder Kontamination blockiert bestätigende Verwendung. |
| SHADOW / 06 | Einschreibungszeit, neue Beobachtungen und Benchmark, feste prospektive Zielgröße und Ende bzw. sequenzielle Grenzen | Pflichtumfang und Datenzeitstand vor Entscheidung vollständig. Auf ein unerwartetes Ergebnis folgt eine neue, unabhängige Untersuchung. |
| APPROVAL und DECAY / 07–08 | Gültige Evidenzbindung, Demo-Ziel, Limits, Ablauf und laufende Kalibrierung | Freigabezustand und Status je Beobachtung nach Entscheidungsvertrag. Suspendierungsgrund und Zeitpunkt werden protokolliert. |

**Offen.** Effekt, Grenzen, Stichprobengröße, Blocklängen und Prospektivdauer werden für das erste Protokoll mit dem Forschungsinhaber vor der bestätigenden Auswertung festgelegt. [Methodik](methodik.md) · [Entscheidungen](integritaet-und-entscheidungen.md)
