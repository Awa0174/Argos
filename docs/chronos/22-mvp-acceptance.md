# MVP-Abnahmekriterien

Stand 1. Dezember 2026 · lokale Umsetzung. **Fixture** bezeichnet einen technischen Nachweis mit synthetischen Daten. Reale Datenabnahme, wissenschaftliche Schlussfolgerung und Betriebsabnahme benötigen jeweils eigene Evidenz. [Umsetzungsstand](umsetzungsstand.md)

| Status | Kriterium und geforderter Nachweis |
|---|---|
| [x] | **M01**. Architecture Audit durchgeführt. Befunde, Annahmen, offene Entscheidungen und wissenschaftliche Unsicherheit dokumentiert. [Audit](01-current-architecture.md) |
| [x] | **M02**. Verfügbare Marktdaten anhand der lokalen Bestandsbelege inventarisiert und Eignungslücken dokumentiert. [Bestandsregister](evidence/data-core.md) |
| Fixture | **M03**. Gemeinsames Feature-Datenmodell implementiert. Typen, Einheiten, Fenster und Eingaben am Datenvertrag geprüft. |
| [ ] | **M04**. Point-in-Time-Daten überprüft. Mindestens ein freigegebener Entwicklungsdatensatz mit Kalender-, Quellen- und Verfügbarkeitsnachweis besteht die PIT-Tests. |
| Fixture | **M05**. Volatilitätsmerkmale implementiert und unabhängig gegengerechnet. |
| Fixture | **M06**. Trendmerkmale implementiert und an Referenzfällen geprüft. |
| Fixture | **M07**. Regelbasierte Regimeklassifikation mit Grenzfällen und Enthaltungen geprüft. |
| Fixture | **M08**. Sequenzielle Inferenz reproduziert synthetische Zustände anhand des jeweiligen Informationsstands. |
| Teilweise | **M09**. Modellversion und Fitreferenz stehen im Register. Eine Rücknahme operativ freigegebener Modelle bleibt Teil der Betriebsintegration. |
| Fixture | **M10**. Chronos-Future-Mutation-Tests für Revisionen, Trainingsgrenze, Zustände und Strategieauswertung bestehen. |
| Fixture | **M11**. Zwölf synthetische Märkte und getrennte Referenzzustände werden reproduzierbar erzeugt. |
| Fixture | **M12**. Falschalarme lassen sich für stationäre Läufe über mehrere Seeds samt Unsicherheit messen. |
| Fixture | **M13**. Erkennungsverzögerung und verpasste Wechsel an definierten Szenarien gemessen. |
| Fixture | **M14**. Strategie-Regime-Analyse liefert Kosten, Exposition, Nettoeffekt, Unsicherheit und Abdeckungsdiagnose. |
| Fixture | **M15**. Gematchte Kontrollpfade folgen den implementierten Simulations- und Expositionsgrenzen. Timing-Auswertung ist deskriptiv. |
| Fixture | **M16**. Mnemosyne verwaltet Plan, Freeze, Modellreferenz, Lauf, Artefakte und Study Outcomes. |
| Fixture | **M17**. Aegis hat technische Prüfungen im eigenen Chronos-Profil ausgeführt und an die exakte Laufversion gebunden. Die getrennte Bereitstellung im Betrieb bleibt offen. |
| [ ] | **M18**. Die registrierte Studie CHR-001 wurde anhand freigegebener Daten ausgeführt und abschließend berichtet. Die Bestätigungsfrage bleibt bis zur unabhängigen Ausführung als solche markiert. |
| Fixture | **M19**. Wissenschaftlicher Bericht und lesendes Dashboard liegen für den registrierten synthetischen Lauf vor. |
| Fixture | **M20**. Die lokalen Chronos-Vertrags- und Integrationstests bestehen. Betreiberrollen und Berechtigungen müssen für produktive Daten abgenommen werden. |

[Teststrategie](19-test-strategy.md) · [Priorisiertes Backlog](23-implementation-backlog.md)
