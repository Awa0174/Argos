"""
Argos - Kategorie I: Kuenstliche Intelligenz und Prognosemodelle (Ideen 81 bis 90)
=================================================================================

Ziel ist NICHT, moeglichst viele KI-Modelle zu stapeln, sondern Vorhersagen,
deren Wahrscheinlichkeiten nachweislich stimmen - und die sich enthalten,
wenn die Beweislage duenn ist.

Die Bausteine (Nummern wie in deiner Liste):
  merkmale.py        gemeinsame Merkmals-Tabelle, Andock-Stelle fuer Kategorien E bis H
  prognose.py        Walk-Forward-Prognose ohne Blick in die Zukunft (Purging + Embargo)
  83 boosting.py     Gradient Boosting Prediction Engine (CPU, mit innerer Modellauswahl)
  87 kalibrierung.py Probability Calibration Engine
  88 enthaltung.py   Uncertainty-Aware Abstention
  89 drift.py        Feature Drift Monitor
  90 ablation.py     Feature Ablation Laboratory
  86 ensemble.py     Multi-Model Ensemble (nur wenn die Fehler verschieden sind)
  81 regime.py       Market Regime Classifier
  82 strukturbruch.py Change Point Detection
  84 ereignisse.py   LLM Event Extraction (mit Regel-Ersatz ohne Internet)
  85 belege.py       Source-Grounded Research (jede Aussage mit Primaerquelle)

Gestartet wird alles aus dem Hauptordner, z. B.
    python -m modelle.starten --demo
Tests:
    python -m unittest discover -s modelle -t .
"""
