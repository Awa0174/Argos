# Red Team Laboratory Design

**Vorschlag.** Versionierte Generatoren erzeugen Marktreihen, Kalender, Entscheidungen, Trades, Kosten und bekannte Fehler. Jeder Fall beschreibt den eingebauten Effekt, den Fehlerort und den erwarteten Teststatus. Seeds für Entwicklung und Abnahmemessung sind unabhängig und versioniert. Die aktuell ausgeführten [Audit-Messungen](../../audit_probes.py.txt) dienen als frühe Referenzfälle. Die folgenden Laborfälle sind Teil der geplanten MVP-Abnahme bzw. des gekennzeichneten Ausbaus.

| Fall | Eingebauter Sachverhalt | Beobachtung im Labor |
|---|---|---|
| LAB-001 | Strategien mit Nettoeffekt null, IID, AR(1) und Volatilitätscluster | Fehlalarmrate einzelner Tests und der gesamten Freigabekette. |
| LAB-002–003 | Zukunftskurs oder über die Vollstichprobe gefittete Vorverarbeitung | Signal- oder Feature-Abweichung in Replay, Mutation oder Trainingsprovenienz. |
| LAB-004 | Auswahl aus vielen Varianten ohne Effekt | Registrierte Varianten und Korrektur machen den Selektionsprozess prüfbar. FWER wird empirisch gemessen. |
| LAB-005 | Falsche Provision, fehlender Spread, unzutreffende Finanzierung oder doppelte Belastung | Ledger und unabhängige Handrechnungen stimmen an jeder Order, außer im gezielt fehlerhaften Modell. |
| LAB-006 | Ausgeschiedene Instrumente und rückwirkend bereinigter Datenbestand | Der eingefrorene Punkt-in-Zeit-Katalog und Datensatz widersprechen der manipulierten Abdeckung. |
| LAB-007 | Zweite Öffnung, verwandter Versuch, konkurrierende Starts und abgebrochener Zugriff | Zugriffskontingent und Zustände bleiben konsistent, Kontamination wird durch die Forschungslinie weitergegeben. |
| LAB-008–009 | Abweichende Berichtswerte oder verspätete bzw. doppelte Timestamps | Reproduktionsvergleich bzw. Datenintegrität blockieren das Experiment. |
| LAB-010 | Hoch korrelierte Strategiefamilien und Duplikate | DSR, Holm und registrierte Suche werden mit abhängigen Varianten gegen kontrollierte Nullfälle geprüft. |
| LAB-011 | Kontrollierter Übergang von vorhandenem zu fehlendem Nettoeffekt | Trefferquote des Monitorings, Fehlalarme ohne Drift und Verzögerung bis zur Erkennung. |
| LAB-012 | Bekannter positiver Nettoeffekt in mehreren Stärken einschließlich kleinster relevanter Größe | Power-Kurve je Test und über die gesamte Kette. Für vollständige Freigabefälle kommen unabhängige Holdout- und Prospektivdaten hinzu. |
| LAB-013 | Seltene negative Gaps, Serienverluste, Extremdrawdown | Startkapital, Verlustkonzentration und Stresstests sind handprüfbar. Gemeinsame Portfolio- und Marginschocks sind nachgelagert. |
| LAB-014–015 | Doppelt gezählte Orders oder Stichprobe unter Mindestinformation | Reconciliation kennzeichnet doppelte Buchung. Dünne Stichprobe liefert `INCONCLUSIVE`. |

Für jede Nullfamilie werden Testablehnungsrate, Fehler pro Suchfamilie und Anteil fälschlich freigegebener Experimente separat gemessen. Bei bekanntem Effekt werden Power, verfehlte Erkennung und uneindeutige Entscheidungen separat berichtet. `INVALID`, Abbrüche und `INCONCLUSIVE` bleiben in Bericht und Nennerdefinition sichtbar. Berichte enthalten Zähler, Nenner, 95-%-Binomialintervall, Generator, Parameter und Seedregel. Die finale Simulationszahl folgt aus der vorab festgelegten Präzision des Intervalls. Für die Abnahme sind ein Fehlerbudget samt Monte-Carlo-Toleranz und ein Power-Ziel für den minimal relevanten Effekt zu registrieren. Die Akzeptanzgrenzen werden vor dem unangetasteten Laborsplit versiegelt.

# Test Strategy

- **Numerische Referenzen.** Manuelle Fixtures für Long/Cash, Eröffnungs-Gap, Gebühren, Stückzahl, offene Position, Anfangsdrawdown und Wechsel zwischen Folds. Unabhängige DSR-/PSR-Referenzen und Referenzfälle für Holm, Bootstrap, NaN, leere oder konstante Reihen, Singularität und Grenzwertgleichheit. Vergleiche berücksichtigen Einheiten und erstrecken sich auf Testresultat und Entscheidung.
- **Verträge und Zeit.** Unregistrierte Version, falscher Hash, falsch geordnete Fenster, nicht verfügbare Daten, DST und Feiertage, Labelüberlappung, Quellrevisionen und ausfallende Kurse. Protokoll- und Manifest-Migrationen erhalten historische Antworten. Seed und Protokoll dürfen bei Wiederholung keinen Zufall aus der Systemzeit übernehmen.
- **Integration.** In temporären Datenbereichen über normale Einstiegspunkte testen. Stufen von Vorregistrierung über Holdout bis Prospektive mit Fake-Backend, reproduzierbarer Berichtsausgabe, Abbruch, Speicherwiederholung und Replikation. Produktiven Mnemosyne-Anschluss und Schutzbereich gesondert in seiner tatsächlichen Berechtigungsumgebung prüfen.
- **Ausführung.** MT5-Attrappe und unabhängiges Fixture für `order_send`. Fälle umfassen fehlende Autorisierung, Legacy- und Übungspfade, falsche Strategie-, Ausführungs- oder Protokollversion, Konto außerhalb Demo, Widerruf, Ablauf, Backend-Ausfall und parallelen Zustandswechsel. Zulässige Schutzaktionen und Brokerabgleich werden regressionsgeprüft. [MT5-Attrappe](../../../mt5_attrappe.py) · [Auftragsbuch](../../../auftragsbuch.py)
- **Regression und Vergleich.** Legacy und Aegis rechnen synthetische Fixtures und freigegebene Entwicklungsdaten vergleichend durch. Erwartete Abweichungen werden auf eine Methodenänderung zurückgeführt. Für den Holdout erfolgt Reproduktion über attestierte, geschützte Artefakte des genehmigten Laufs. Schwellenrelevante numerische Variation muss innerhalb dokumentierter Toleranzen liegen und das Urteil reproduzieren.

# MVP Acceptance Criteria

Die Kästchen beziehen sich auf die vollständige fachliche und technische Abnahme. Die lokal geprüften Teilnachweise und die offenen Punkte für reale Daten und Berechtigungen stehen im Betriebsdokument. [Prüfstand](betrieb.md)

- [ ] Bestehende Prüfmaschine, Daten- und Orderpfade sind inventarisiert und ihre Wiederverwendung ist an belegten Eintrittspunkten umgesetzt.
- [ ] Numerische Kernmethoden einschließlich Handels- und Kapitalsimulation sind gegen unabhängige Referenzen, Grenzwerte und Regressionen geprüft.
- [ ] Mnemosyne-Anschluss quittiert alle Laufstatus und Evidenz. Unvollständige Legacy-Historien sind gekennzeichnet.
- [x] Protokolle sind kanonisch, versioniert, versiegelt und vor der Auswertung registriert. Unregistrierte Strategieänderungen erhalten keine Autorisierung.
- [ ] Datenintegrität erkennt alle Fälle im verabschiedeten Katalog und typisiert Datenbruch und mangelnde Evidenz.
- [x] Replay und Future Mutation erkennen die getesteten Leckage-Fixtures. Kausale Kontrollfälle bleiben stabil.
- [ ] Holdout-Schutz verhindert im definierten Rollen- und Testkatalog alle unzulässigen Reads und konkurrierende Öffnungen. Absturz, Restore und Offenlegung sind nachvollziehbar.
- [x] Walk-Forward-Folds, Auswahl, gemeinsame OOS-Spur und Kosten stimmen in den Handfällen und im lokalen Integrationslauf.
- [ ] DSR stimmt in anwendbaren Referenzfällen innerhalb `1e-10` absolut für `Φ(z)` überein. Bestandsheuristiken und Abhängigkeit sind getrennt validiert.
- [ ] Multiple Testing verwendet ein vollständig registriertes Suchprotokoll und besteht die vorab definierte Fehlerratenprüfung unter den gewählten Nullmodellen.
- [ ] Placebos bestehen das Matching realisierter Exposure- und Handelsmaße sowie Nullkalibrierung auf denselben Sitzungen.
- [ ] Kostenstresstests verwenden identische Ausführungsannahmen je Szenario. Zerlegung und Beträge stimmen mit Handfällen.
- [x] Parameterrobustheit verwendet die vorher registrierte Nachbarschaft und ausschließlich Entwicklungsdaten.
- [ ] Red-Team-Nullsimulationen sind reproduzierbar und erfüllen das versiegelte Fehlerbudget für Tests und Freigabe.
- [ ] Kontrollierte positive Effekte erreichen das versiegelte Power-Ziel. Fehlalarme bei unveränderter Strategie, Erkennungsverzögerung und Mindestinformation sind dokumentiert.
- [x] Status, Gründe, Gate und Entscheidung sind in der lokalen Prüfstrecke deterministisch reproduzierbar.
- [ ] Ungültige, abgelaufene, widerrufene oder fehlende Autorisierungen blockieren jede im Testkatalog erfasste neue oder risikosteigernde Order.
- [ ] Berichte und Nachweise aller Pflichtprüfungen stimmen innerhalb definierter Toleranzen überein. Jede Entscheidung verweist auf Eingangsdaten, Versionsstände und Belege.
- [ ] Ende-zu-Ende-Tests einschließlich Crash-Recovery, Register und MT5-Attrappe sind bestanden. Ein historisches Ergebnis allein erlaubt ausschließlich die prospektive Aufzeichnung.
- [ ] Fachliche und technische Abnahme ist dokumentiert. Das monatliche Zusatzbudget bleibt im Plan bei höchstens 10 €.
