# Teststrategie

## Phase-0-Verifikation des vorhandenen Bestands

35 ausgewählte bestehende Offline-Tests bestanden in 49,477 Sekunden mit Python 3.13.17. Sie prüfen auf Fixtures Regime, BOCPD, Featurekausalität, Ausführung, Kosten, Simulation, Aegis-Numerik, den vorhandenen Mnemosyne-Modulvertrag und Oracles Evidenzzeit. Der Mnemosyne-Vertragstest prüft vorhandene Oracle- und Modulgrenzen. Die Chronos-Anbindung ist erst Bestandteil des späteren Vertrags- und Integrationslaufs. Reale Datenqualität, produktive ACLs, Oracle-MySQL, Broker und Chronos-spezifische Runtime-Tests liegen außerhalb dieses Nachweises.

```powershell
& .\.venv\Scripts\python.exe -B -m unittest -v `
  modelle.test_regime modelle.test_strukturbruch.TestBOCPD modelle.test_grundlagen.TestMerkmale `
  test_validierung.TestHandelszeitpunkt test_validierung.TestKosten test_validierung.TestWalkForward `
  Aegis.tests.test_aegis.NumericalTests `
  Aegis.tests.test_aegis.ExtensionsTests.test_cross_asset_risk_and_causal_regime_labels `
  Mnemosyne.tests.test_workflow.FixtureCase.test_oracle_and_module_contract `
  Oracle.tests.test_intelligence.SourceVerificationTests
```

Eine ergänzende Auswahl von 48 bestehenden Tests für Feature- und Prognosegrundlagen, Regime, Strukturbruch, Drift und Kalibrierung bestand in 62,2 Sekunden. Beide Auswahlen überschneiden sich. Zwei zusätzliche synthetische Präfix-Experimente reproduzierten Zukunftsabhängigkeiten in optionalen Feature-Zweigen, die von den bestehenden Fixtures nicht abgedeckt werden. [Reproduzierter Feature-Befund](evidence/data-core.md#reproduzierter-feature-befund)

```powershell
& .\.venv\Scripts\python.exe -B -m unittest modelle.test_grundlagen modelle.test_regime `
  modelle.test_strukturbruch modelle.test_drift modelle.test_kalibrierung
```

## Vorgesehene Chronos-Prüfungen

| Test | Ebene | Eingabe und erwartetes Ergebnis |
|---|---|---|
| T001 | PIT / Aegis | Beobachtungen strikt nach einem Cutoff ändern, löschen, ergänzen oder verspäten. Frühere Features, Fits, Regime, Leserprojektionen und Entscheidungen bleiben identisch. |
| T002 | PIT / Aegis | Absichtlich global skalieren, über Gesamtdaten validieren oder Quantile aus dem Testfenster ableiten. Mutation oder Herkunftsprüfung erkennt die Verletzung. |
| T003 | Vertrag / Aegis | Glättung oder nachträglich geschätzte Parameter als sequentielle Inferenz einreichen. Die Ausführungs- und Freigabewege lehnen sie ab. |
| T004 | Labor | Stationäre Serien mit festem Szenario und Seeds. Alarmrate und Intervall über mehrere Läufe dokumentieren. |
| T005 | Labor | Bekannte Wechsel in Volatilität und Mittelwert mit unterschiedlichen Effektgrößen. Erkennungsquote und Verzögerung inklusive verpasster Wechsel berichten. |
| T006 | Merkmale / Labor | Fehlender Input, aus Trainingsbereich gefallene Eingaben und konkurrierende Wahrscheinlichkeiten. Vertrag liefert UNKNOWN oder UNCERTAIN mit Grund und Freigabestatus. |
| T007 | Datenqualität | Feiertage, frühe Schlusszeiten, Sommerzeit, verspätete Balken, fehlende und doppelte Sessions, nichtpositive Preise. PIT-Qualifikation und Ausführung folgen Kalender, Cutoff und Fehlerregel. |
| T008 | Lebenszyklus | Parameter, Eingaben oder Artefakt nach Freeze verändern. Prüfsumme schlägt fehl oder eine neue Version bleibt klar getrennt. |
| T009 | Reproduktion | Zwei Prozesse mit getrennten temporären Verzeichnissen erhalten dieselben Manifeste und Seeds. Kanonische Eingabe- und Referenz-Hashes stimmen überein. Geld- und Gleitkommawerte bleiben innerhalb vorab fixierter Toleranzen. |
| T010 | Wahrscheinlichkeiten | Verteilungen weisen endliche Werte im Intervall 0 bis 1 und eine Summe von 1 im versionierten Toleranzbereich auf. Deterministische Labels benutzen einen eigenen Ausgabetyp. |
| T011 | Sicherheitsgrenze | Unautorisierter Abruf geschützter Daten über Adapter, Dateipfad, UI, API, Logs oder Suchindex. Der Zugriff endet ohne Daten- oder Locator-Leck. Der Test verwendet nur synthetische Schutzdaten. |
| T012 | Wirtschaftliche Prüfung | Alle registrierten Arme durch dieselbe Kosten- und Ausführungssimulation. Exposure, Turnover und aktive Episoden prüfen. Ungeeignetes Matching liefert unzureichende Evidenz. |
| T013 | Drift | Referenz und kontrollierte Änderungen an Merkmalen, Übergängen, Kalibrierung und Effekt. Versionierte Warnung und Replay der Evidenz. |
| T014 | Vintages | Revision nach dem Cutoff hinzufügen. Historischer As-of-Wert und die zugehörige Version bleiben erhalten. |
| T015 | Freigabe und Rollen | Ungeprüfte oder zurückgenommene Modelle über den operativen Leseweg abrufen. Fachliche Sperre greift, der erlaubte Auditverlauf bleibt verfügbar. |

### Integrations- und Abnahmewege

- **Unit**. Zeitgrenzen, robuste Eingabevalidierung, Fenster, Quantil-Gleichstände, Determinismus und nicht handelbare Zeilen.
- **Unabhängige Referenz**. Kleiner fester Kursvektor und hand- oder separat gerechnete Feature-, Filter- und Kostenwerte. Audit verwendet auch einen absichtlich zeitverletzenden Entwurf.
- **Vertrag**. Versionen, Rechte, Artefakthashes, Zonen und Cursor, konkurrierende oder wiederholte Registrierungen, Fehler zwischen Artefaktablage und Quittung.
- **End-to-End**. Synthetisches Tagesmanifest → eingefrorener Studienentwurf → Argos-Simulation → Mnemosyne-Lauf → unabhängiges Aegis-Ergebnis → Dashboard und Bericht. Testdaten enthalten einen reproduzierbaren Nullbefund.
- **Betriebsabnahme**. Betreiber prüft Zugriffstrennung, Freigabe eines echten Entwicklungssnapshots und Auflösung von Modell-, Kalender-, Protokoll- und Berichtreferenzen in der vorgesehenen Umgebung.

[Point-in-Time-Protokoll](07-point-in-time-data.md) · [Aegis-Vertrag](15-aegis-contract.md) · [MVP-Abnahme](22-mvp-acceptance.md)
