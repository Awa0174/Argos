# Kostenmanagement

MVP-Entwurf · monatlich 0 € Zusatzkosten als Ziel, 10 € als spezifizierter Höchstbetrag unter dem gemeinsamen Argos-Budget. Die Phase-0-Prüfung verwendete den vorhandenen lokalen Bestand und frei zugängliche Primärquellen. Ein Einkauf, Abonnement oder API-Verbrauch mit Abrechnung ist mit dem Entwurf nicht verbunden.

| Bereich | Geplanter Ansatz | Budgetierung |
|---|---|---|
| Berechnung und Speicher | Lokales Python, zeitlich begrenzte Fixture- und Walk-Forward-Läufe, Wiederverwendung gleicher Artefakte | 0 € zusätzliche Services |
| Kursdaten | Bestehende freigegebene Argos-Stände oder synthetische Fixtures | 0 € im MVP. Rechte und Eignung vor Nutzung verifizieren. |
| Makrodaten | Später Oracle-Vintage-Projektion aus dem gemeinsamen Bestand | 0 € zusätzliche Chronos-Erhebung im Entwurf |
| LLM und Hosting | Deterministischer Kern und lokale lesende Oberfläche | 0 € |
| Optionale Zusatzdaten | Separater Bedarf mit Herkunft, Rechten, Quote und Laufzeit | 0–10 € nur innerhalb des gemeinsamen Rahmens |

Der Betreiber führt zusätzliche Erhebungsausgaben in einem gemeinsamen Budgetnachweis mit Zweck, Anbieter, Monat und Kostenstelle. Oracle hat bereits Reservierung und Abschluss für seine eigenen Erhebungsaufgaben. Dessen tatsächliche Nutzung oder ein gemeinsamer Ausgabenweg muss zwischen den Modulen abgestimmt werden. Software, die optionale Erhebungen anbietet, prüft vor dem Abruf Betrag, verfügbaren Rahmen und Freigabe und protokolliert die Quittung. Lokale Laufzeit, Artefaktvolumen und Speicherbedarf werden im MVP gemessen. Strom, Hardware und vorhandene Abonnements zählen gemäß Planung gesondert.

Simulierte Spread-, Slippage-, Gebühren- und gegebenenfalls Finanzierungskosten sind Forschungsinputs. Sie werden bei allen Armen aus demselben eingefrorenen Modell gerechnet und mit vorab definiertem Stress verglichen. Sie sind getrennt von laufenden Projekt- und Beschaffungskosten ausgewiesen.

[Oracle-Budgetfunktionen](../../Oracle/operations.py) · [Studienprotokoll](11-strategy-regime-research.md)
