# Architecture Decision Records

Alle Einträge liegen als Vorschläge zur Prüfung vor. Verbindliche Einschränkungen aus dem Entwicklungsauftrag gelten bereits. Die vorgeschlagenen Implementierungsentscheidungen werden nach Prüfung mit Datum, Geltungsbereich und Begründung bestätigt oder ersetzt.

| ADR | Entscheidungsvorschlag | Begründung und Folge |
|---|---|---|
| 001 · Paket und Ablage | `Chronos/` im Stil der Nachbarmodule, `docs/chronos/` als Planungsquelle, später ein lokaler Python-Einstieg. | Das entspricht dem gewünschten Ordner und der Ablage von Prometheus. Der MVP benötigt weder einen eigenen Dienstcluster noch installierte Spezialpakete. |
| 002 · Kanonische Persistenz | Mnemosyne als kanonisches Register behalten. Arrays und Zeilen als gehashte Artefakte. Lesesichten sind reproduzierbare Ableitungen. | Versionen, Rechte und Provenienz bleiben an einem nachweisbaren Ort. Zusätzliche Abfrageindizes werden bei gemessenem Bedarf bewertet. |
| 003 · Wirkung nach Informationszeit | Objekttypen für Beobachtung, Fit, Inferenz und Freigabe mit expliziten Zeitfeldern. Historischen Replay und retrospektive Analyse kennzeichnen. | OHLC-Datum und Abrufzeit erfassen verschiedene Aussagen. Korrekturen und verspätete Daten erhalten eine neue Version. |
| 004 · Regelbaseline vor komplexeren Modellen | Trend und Volatilität als separate Achsen mit fehlenden und uneindeutigen Zuständen. CHR-001 nutzt die vorgeschlagene Quantilregel pro Fold. | Formeln und Schwellen sind prüfbar. Numerische Konfidenz folgt erst mit einer passenden und kalibrierbaren Methode. |
| 005 · Unabhängige Prüfung und Ausführung | Aegis besitzt Prüfentscheidung und geschützte Ausführung. Argos simuliert den registrierten Plan. Chronos publiziert die zulässigen Forschungsbelege. | Holdout-Zugang, Strategie-Ausführung und wissenschaftliche Urteile sind unterschiedlichen Rollen zugewiesen. |
| 006 · Forschungsstatus | Explorative CHR-001-Auswertung getrennt von später registrierter Bestätigung. Neue Datenversion und unabhängige Evidenz vor bestätigenden Aussagen. | Vorwissen zu SMA 200 und historisch fehlende Zeitnachweise gehören in die Bewertung. |
| 007 · Lokale Oberfläche | Kleines lesendes Dashboard auf freigegebenen Projektionen, Schreibaufträge zunächst über autorisierte CLI oder Python-Schnittstelle. | Die vorhandenen Muster genügen für die MVP-Ansichten. REST-Schreibendpunkte können nach der Abnahme bewertet werden. |
| 008 · Kosten und Datenbeschaffung | Lokale Berechnung und bestehende Daten, zusätzliche Provider erst nach Budget- und Datenfreigabe. | Die vorhandenen Quellen, Cutoffs und Rechte werden am selben Quellmanifest geprüft. |

[Zielarchitektur](03-target-architecture.md) · [Offene Entscheidungen](26-open-decisions.md)
