# Prioritized Implementation Backlog

Dieser Plan dokumentiert den Ausgangspunkt aus Phase 0. Die lokale Umsetzung und die offenen Punkte der produktiven Abnahme stehen im aktuellen Betriebsdokument. [Implementierungsstand](betrieb.md)

| ID | Priorität und Abhängigkeit | Arbeitspaket und Nachweis |
|---|---|---|
| AEG-01 | P0 · Freigabe von Phase 0 | Adapter für Tagesstrategien und typisierte Einzelergebnisse. Erster synthetischer Vergleichslauf und eingefrorene Baseline. |
| AEG-02 | P0 · 01 | Protokollschema, Registrierungsvalidator, Seedableitung, Orchestrator und Gate-Auswertung. Versionen und Abbruchfälle in Vertragsfixtures prüfen. |
| AEG-03 | P0 · 01–02 | Mnemosyne-Client und idempotente Registerzustände. Lesen und Probeimport historischer Dateien mit nachvollziehbarer Provenienz, produktiver Anschluss nach Zugangs- und Verträglichkeitstest. |
| AEG-04 | P0 · 01–03 | Geschützte Datenansichten, Datenqualität und Future Mutation. Kontingent, Audit-Journal, Rollen und Crash-Recovery im isolierten Holdout-Worker. |
| AEG-05 | P0 · 01–02 | Walk-Forward-Ausführung mit versioniertem Warmup und Fold-Übergängen. Durchgehende Baseline für Netto, Benchmark und Stress, Reparatur des Startdrawdowns. |
| AEG-06 | P0 · 03, 05 | DSR-Referenz und Legacy-Hürde, Trial-Lineage, Holm und abhängigkeitssensitive Inferenz. Präregistrierte Null- und Power-Kalibrierung. |
| AEG-07 | P0 · 04–06 | Timing-Kontrollen, Parameter-Nachbarschaft, Kostenstress und Risiko. Laborfälle bis zur vorab festgelegten Prüfpräzision ausführen. |
| AEG-08 | P0 · 04–07 | Unabhängige Tages-Referenzsimulation, Abgleich und reproduzierbare Berichte. Holdout in Testumgebung unter tatsächlicher Rollenaufteilung proben. |
| AEG-09 | P0 · 02, 08 | Prospektive Einschreibung, Entscheidungs- und Monitoring-Pfad, Ablauf und Suspendierung. Demo-Autorisierung vor jedem Pfad mit neuem bzw. höherem Exposure prüfen. Umschaltung mit Betriebsverantwortlichem nach bestandener Attrappen-Abnahme. |
| AEG-10 | P1 · akzeptiertes MVP | Ereignis-, Cross-Asset-, ML- und Intraday-Verträge, Regime, Portfolio- und Krisenszenarien, Stationary Bootstrap und PBO nach jeweiligem Eignungsnachweis. |

# Architecture Decision Records

| ADR | Status | Entscheidung und Grundlage |
|---|---|---|
| ADR-01 · Argos-Adapter | Vorgeschlagen | `validierung.py` und fachliche Legacy-Prüfungen weiterverwenden. Verbesserungen am gemeinsamen Pfad versionieren. Eine kleine unabhängige Referenzrechnung dient dem Abgleich. Der Audit zeigt bestehenden Funktionsumfang und die zu behebenden Ausführungsabweichungen. |
| ADR-02 · Versiegelte Eingaben | Vorgeschlagen | Strategien, Protokolle und Evidenz über vollständige Referenzen und Hashes verbinden. Ältere Legacy-Identitäten bleiben als Herkunft erfasst. Reproduktion kann jede abweichende Version benennen. |
| ADR-03 · Ein Forschungsregister | Vorgeschlagen, Backend offen | Mnemosyne ist das kanonische Register. Lokaler Ausführungscache und Test-Backend genügen für die Entwicklung. Produktive Entscheidungszustände hängen an persistierten Registerbelegen. |
| ADR-04 · Zugriffstrennung | Vorgeschlagen, Windows-Identitäten offen | Getrennte Datenbereiche und Identitäten, persistente Einmalreservierung, kontrollierte Veröffentlichung. Bestehende JSON-Historie liefert Migrationsdaten. |
| ADR-05 · Verbindliche Stufen | Vorgeschlagen | Historischer Abschluss, Prospektive und befristete Demo-Autorisierung sind separat. Fehlschläge und unklare Pflichtnachweise blockieren. Bestehende operative Risiko- und Brokerprüfung bleibt zusätzlich wirksam. |
| ADR-06 · Wissenschaftliche Rechenbasis | Vorgeschlagen | Bestands-DSR samt Hürde protokollieren, klassische Referenz und abhängigkeitssensitive Evidenz methodisch sichtbar machen. Kalibrierung im synthetischen Labor vor verbindlichem Einsatz. |
| ADR-07 · Lokaler Lieferumfang | Vorgabe | Arbeit und Dokumentation in `trading_ki/Aegis/`. Die Webintegration entfällt. Python-Tools, CLI und lokale modulare Schnittstellen bilden die Arbeitsoberfläche. |

# Development Roadmap

| Phase | Zeitraum nach Planfreigabe | Abschluss |
|---|---|---|
| 0 · Architektur-Audit | Vor Phase 1 | Ist-Stand, synthetische Gegenproben und Integrationsplan liegen zur Freigabe vor. |
| 1 · Validation Foundation | Woche 1–2 | Tagesadapter, Protokolle, Registervertrag, erste deterministische Gates und dokumentierte Legacy-Baseline. |
| 2 · Research Integrity | Woche 2–3 | Datenqualität, Zeitstand, Replay/Mutation, Zugriffs- und Ausfalltests. |
| 3 · Statistical Intelligence | Woche 3–4 | Ein OOS-Pfad, Replikation der DSR, Null- und Power-Kalibrierung, Familienkontrolle. |
| 4 · Adversarial Testing | Woche 4–5 | Vergleichbare Placebos, Kosten- und Parameterstress, Baseline-Risiko, Laborbericht. |
| 5 · Independent Verification | Woche 6 | Handfälle, Referenzsimulator und Vergleichsberichte. |
| 6 · Decision & Monitoring | Woche 7–8 | Prospektive Aufzeichnung, Autorisierungsstatus, Suspendierung und Ende-zu-Ende-Verifikation mit simuliertem Broker. |
| 7 · Erweiterung | Nach MVP-Abnahme | Regime-, Krisen-, Portfolio- und Familienerweiterungen. |

Die acht Wochen sind ein Planungsziel für den technischen MVP. Der produktive Mnemosyne-Anschluss hängt vom Zugang und der verfügbaren Historie ab. Die Dauer der prospektiven Stichprobe hängt von der registrierten Mindestinformation ab. Eine Demofreigabe entsteht erst, wenn diese Evidenz tatsächlich vorliegt.

**Budget.** Vorgesehen sind lokale Ausführung und vorhandene Bibliotheken und Datenbestände. Die Phase-0-Messungen erforderten keine zusätzlichen kostenpflichtigen Dienste. Vor größeren Experimenten messen die Implementierungsschritte Laufzeit, Speicherbedarf und Zahl wirklich verschiedener Placebos. Strom, zusätzlicher Speicher und etwaige neue Datenlizenzen sind in den 0–10 € pro Monat aus der Vorlage nicht eingerechnet.

## Offene Freigabepunkte

1. Phase 1 für den ersten regelbasierten Tagesadapter freigeben. Vorgeschlagen sind die vorhandenen Standardsignale und ein vollständig synthetisches Ende-zu-Ende-Beispiel, bevor Entwicklungsdaten validiert werden.
2. Kanonischen Mnemosyne-Endpunkt bzw. Projektstand und Identitäten für die Verifikation bestimmen. Rechte und Schutzbereich werden vor Verbindung mit geschützten Artefakten abgenommen.
3. Fachlich den primären Mindestnettoeffekt, das Fehlerbudget, den Prospektivplan und die Behandlung offener Positionen festlegen. Diese Entscheidungen werden vor der jeweiligen bestätigenden Auswertung versioniert.
