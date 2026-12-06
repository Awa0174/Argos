# MVP-Abnahmekriterien

**Stand der Phase 0.** Architekturprüfung und Entwurf des Publikationsdatenmodells liegen vor. Die folgenden Laufzeit- und Integrationsnachweise werden bei Umsetzung des MVP erhoben. Eine Abweichung der gemessenen Zahl von der publizierten Referenz ist ein wissenschaftliches Ergebnis. Die technische Abnahme verlangt einen gültigen, transparent dokumentierten Lauf.

| Nr. | Kriterium | Abnahmenachweis | Status |
| --- | --- | --- | --- |
| 01 | Architecture Audit | Komponenten, Wiederverwendung und Grenzen sind mit Codebezug dokumentiert. | Phase 0 geliefert |
| 02 | Publikationsdatenmodell | Werk, Version, Datei, Kennung und Herkunft sind im Vertragsentwurf definiert. | Phase 0 geliefert · Entwurf |
| 03 | OpenAlex | Offizieller Gratisabruf mit Quota, Paging und normalisiertem Ergebnis. | Offen |
| 04 | Crossref | Suche und DOI-Lookup in erlaubtem Pool mit Rate-/Nebenläufigkeitsgrenzen. | Offen |
| 05 | Duplikate | Zwei Provider ergeben für eine DOI eine Version. Mehrdeutige Versionen gelangen ins Review. | Offen |
| 06 | Quellen und Fundstellen | Jeder freigegebene Claim, jede Formel und jeder Vergleichswert lösen auf konkrete Publikationsversion und Fundstelle auf. | Offen |
| 07 | Dokumentverarbeitung | Kuratiertes, autorisiertes PDF führt zu überprüfbaren Text-, Tabellen- und Formelartefakten. | Offen |
| 08 | Claim Extraction | Menschliches Review bestätigt oder korrigiert Extraktionen im Goldstandard-Datensatz. | Offen |
| 09 | Mathematik | Referenzfälle, Einheiten, Zeitindex und problematische Stellen sind anhand der Quellen geprüft. | Offen |
| 10 | Methodology Review | Dokumentierter Kriterienkatalog mit Quellen, Status und ungelösten Prüfpunkten. | Offen |
| 11 | Machbarkeit | Pilot zeigt ein begründetes `feasible`, Alternativ-Fixtures zeigen `blocked` und `needs_review`. | Offen |
| 12 | Protokollversionierung | Registrierte Revision bleibt unveränderlich. Erneute Bearbeitung erzeugt eine nachvollziehbare Fassung. | Offen |
| 13 | Mnemosyne | Kanonisches Publikations-, Claim-, Registrierungs- und Ergebnisprotokoll mit Referenzen und Idempotenz. | Offen |
| 14 | Aegis | Unabhängige Prüfung mit eigener Referenz und Status für ungültige oder nicht prüfbare Inputs. | Offen |
| 15 | Isolierter Forschungscode | Geprüfte Ausführungsumgebung mit dokumentierten Negativtests für Netz, Geheimnisse, Holdouts und Handel. | Offen |
| 16 | Wissenschaftlicher Pilot | Registrierte, kontrollierte Nachrechnung eines verifizierten DSR-Zahlenbeispiels mit konservierten Inputs und Outcomes. | Offen |
| 17 | Vergleich | Publizierte und errechnete Werte, Einheiten, Toleranzen, Rundung und nicht anwendbare statistische Größen sind dokumentiert. | Offen |
| 18 | Wissenschaftlicher Bericht | Inhalt und Evidenzverweise sind reproduzierbar und fachlich geprüft. | Offen |
| 19 | Kosten und Sicherheit | Quota, monatliche Obergrenze, Rechte, Hashkonflikte und Abbrüche sind nachweisbar getestet. | Offen |
| 20 | Integration und Bedienung | Offline-End-to-End-Tests, getrennte Gratis-Smokes und lokal bedienbare MVP-Oberfläche mit Bibliothek, Queue und Bericht. | Offen |

Messziele für den Review sind 100 % auflösbare Fundstellen bei freigegebenen Aussagen und Formeln, 100 % Vorregistrierung bestätigender Läufe, vollständige Abweichungsdokumentation, 0 unautorisierte Ausführungen und Holdout-Zugriffe bei der Abnahme, 0 unbelegte Referenzen in freigegebenen Berichten und der festgelegte Zusatzkostenrahmen. Die Quote positiv reproduzierter Effekte bleibt ein Untersuchungsergebnis. [Teststrategie](test-strategy.md) · [Kostenplan](cost-management-plan.md)
