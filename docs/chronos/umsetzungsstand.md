# Chronos · Umsetzungsstand

Die lokale Implementierung verwendet die vorhandene Argos-Python-Umgebung. Alle technischen Verifikationen in diesem Stand arbeiten mit künstlichen Daten. Datenstände und Genehmigungen eines realen Betriebs werden gesondert vom Datenverantwortlichen und Aegis abgenommen.

| Phase | Verfügbarer Pfad | Geltungsbereich |
|---|---|---|
| 1 · Market Feature Foundation | `Chronos.core` mit Eingangsvertrag für Sessionkalender, Datenmodi, Balkenversionen und Feature-Snapshots. Realisierte Volatilität, Logrendite, Momentum, SMA-Abstand und Trendeffizienz. | Tagesdaten und expliziter Entwicklungsnachweis. Ein Archivdatum allein genügt als Eingangsbeleg nicht. |
| 2 · Baseline Regime Models | Versionierte Volatilitätsquantile pro Fold, trendbasierter Zustand, Gründe bei Warm-up, Lücken oder fehlendem Modell, `tradable_from` für simulierte Ausführung. | Gleiche Eingabepräfixe erzeugen identische frühere Features, Fits und Zustände. |
| 3 · Scientific Research Foundation | `Chronos.laboratory` mit zwölf Szenarien und separat gehaltener Zustandswahrheit. `Chronos.research` führt Walk-Forward, bedingte Kennzahlen, A/B-Vergleich, Größenkontrolle und gematchte Placebos mit gemeinsamem Simulationskostenmodell aus. | Placebos sind deskriptiv. Bestätigung erfordert ein kalibriertes Nullmodell und unabhängige Daten. |
| 4 · Core Integration | `Chronos.integration` registriert Daten, Studie und Ausführung in Mnemosyne. `Aegis.chronos` rechnet ausgewählte Tests separat nach. CLI exportiert Bericht, JSON-Projektion und lesendes Dashboard. | Getrennte lokale Rollen, gemeinsame Laufzeit. Technische Fixture-Evidenz und wissenschaftliches Urteil haben getrennte Referenzen. |
| 5 · Advanced Statistical Models | `Chronos.advanced` mit eingefrorenen HMM-, Switching-Regressions-, GMM- und K-Means-Artefakten. Verfügbarkeitsgeprüfte Vorwärtsinferenz und getrennte BOCPD-/PELT-Ausgaben. | Ein kontinuierliches Eingabefenster und explizite Verfügbarkeiten gehören zum Aufrufvertrag. Wirtschaftliche Zustandsnamen und reale Modellüberlegenheit brauchen eigene Evidenz. |
| 6 · Economic Intelligence | `Chronos.intelligence` liest Oracle-Vintages über die bestehende Auswahlfunktion. Doppelte Zeitgrenze, ausgabefähige Makroregeln, synchronisierte Cross-Asset-Korrelation und Volatilität. | Oracle-Integration am Fixture geprüft. Freigabe und durchgängiger Vintage-Export in einem laufenden Oracle-Bestand sind eine Betriebsaufgabe. |
| 7 · Adaptive Research | Übergangsmatrix, Zustandsdauer, probabilistische Prognose gegen Persistenz und Häufigkeit, mehrere Horizonte und begrenzte probabilistische Expositionsregeln. Der Workbench-Pfad simuliert gleich bepreiste A/B/C/D-Arme. | Die beobachtbaren Prognoseziele im Workbench sind auf synthetischen Preisen berechnete Regimelabels. |
| 8 · Monitoring und Langzeitvalidierung | Feature-, Übergangs-, Parameter-, Kalibrierungs-, Performance- und Concept-Drift, eingefrorene prospektive Stichprobe und gepaarte Meta-Forschungsübersicht. | Monitoring erzeugt Prüfbedarf. Eine Modellfreigabe bleibt ein separat belegter Entscheidungsschritt. Echte prospektive Evidenz braucht neue Beobachtungen. |

Die Modellausbaustufe nutzt den vorhandenen Argos-HMM und scikit-learn für Clustering. Die Switching-Regression schätzt eigene zustandsabhängige Regressionskoeffizienten und Varianzen im eingefrorenen Trainingsfenster. SciPy erlaubt dabei stabile Summen im Logarithmusraum. Die fachliche Statsmodels-Referenz und die Dokumentation der vorhandenen Bibliotheken unterstützen den Vergleich. [MarkovRegression](https://www.statsmodels.org/stable/generated/statsmodels.tsa.regime_switching.markov_regression.MarkovRegression.html) · [GaussianMixture](https://scikit-learn.org/stable/modules/generated/sklearn.mixture.GaussianMixture.html) · [SciPy logsumexp](https://docs.scipy.org/doc/scipy/reference/generated/scipy.special.logsumexp.html)

## Verifizierter Lauf

- 28 Chronos-Tests und 15 gezielt ausgewählte bestehende Argos-, Mnemosyne-, Aegis- und Oracle-Tests bestanden.
- CHR-001 durchlief vier Walk-Forward-Fenster mit 1.008 gemeinsam bewerteten synthetischen Sitzungen und 300 gematchten Kontrollpfaden. Drei der vier Folds hatten alternative Pfade. Das registrierte Forschungsurteil lautet `inconclusive`.
- Alle fünf technischen Aegis-Prüfungen im publizierten Lauf bestanden. `Chronos reproduce` las die registrierten Fassungen ein, rechnete die Studie neu und erhielt denselben Artefakt-Fingerabdruck.
- Der Regime-Inspector und die Prüfbelege waren im lokal geladenen Edge-Dashboard sichtbar. Der Workbench-Pfad erzeugte den separaten JSON-Nachweis für die modellstatistischen und zeitpunktbezogenen Erweiterungen.

[CLI und Dashboard](../../Chronos/README.md) · [Planungsstand aus Phase 0](README.md) · [MVP-Abnahmekriterien](22-mvp-acceptance.md)
