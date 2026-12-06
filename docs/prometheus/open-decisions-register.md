# Register offener Entscheidungen

**Stand 1. Dezember 2026.** Die Vorschläge in dieser Tabelle sind Optionen für den Planungsreview. Benannte Verantwortlichkeiten sind Rollen, deren Besetzung im Projekt noch festzulegen ist.

| ID | Entscheidung oder Nachweis | Vorschlag und erforderlicher Beleg | Zuständig / bis |
| --- | --- | --- | --- |
| D-01 | Kanonisches Publikationsmodell, Kennungen und Claim-Typ | Native Mnemosyne-`publication` plus atomarer DOI-/Provider-Index und eigener `publication_claim`. Mit bestehenden Objekt- und Rollenregeln sowie konkurrierenden Imports verifizieren. | Mnemosyne und Forschung / vor Phase 1 |
| D-02 | Gemeinsames Betriebsbudget und Providerkonfiguration | Begrenzter Gratiszugang, ein gemeinsames Euro-Budget mit Autorität über Reservierungen, zugelassenes OpenAlex-Keyprofil für Paging und konfiguriertes Crossref-Profil. Providerbedingungen zur Aktivierung erneut prüfen. | Betrieb / vor Phase 1 |
| D-03 | API- und UI-Host | Bestehendes Argos-Frontend mit lokaler Projektion und überprüftem Auth-, Host-/Origin- und Schreibschutz. Bestehende Argos-/Mnemosyne-Transporte auf kompatiblen Betrieb prüfen. | Argos und Betrieb / vor Phase 1 |
| D-04 | PDF-Parser, Lizenzen und Aufbewahrung | Einen Parser mit geprüftem Rechte- und Isolationsmodell auswählen. Nur Artefakte mit dokumentierter Berechtigung und passender Aufbewahrungsregel anlaufen lassen. | Dokumentverarbeitung und Betrieb / vor Phase 2 |
| D-05 | Pilotumfang und mathematische Lesart | DSR-Rechenschritt mit freigegebenem Quellstand und Referenzwert auf vier Dezimalstellen. Unabhängiger Prüfer bestätigt Klammerung und ungerundete Zwischenrechnung vor Registrierung. | Forschung und Aegis / vor Pilot-Freeze |
| D-06 | Mnemosyne-Laufzweck und Datenschema | Typisiertes Benchmark-Profil mit expliziter Literaturherkunft und Freeze für die öffentlichen Rechenparameter. Der bestehende Vertrag verlangt für `dataset` und `protocol` ein Zeitfenster und passt so nicht direkt zum Zahlenbeispiel. | Mnemosyne / vor Pilot-Freeze |
| D-07 | Aegis-Profil und redigierte Statusprojektion | Unabhängige Referenzrechnung, eigenes Profil und redigierte Ergebnisse für negative, unklare und ungültige Prüfungen. Mit getrennten Dienstidentitäten testen. | Aegis und Mnemosyne / vor Pilot-Freeze |
| D-08 | Betriebssystemgrenze | Unterstützte Windows-/Container-Variante für Dateien, Netzwerk, Rechte und Ressourcen nachweisen. Pflege und Tests auf dem Zielhost zuordnen. | Betrieb / vor erster Parser- bzw. Codeausführung |
| D-09 | Empirische Dateneignung | Lizenzen, Instrumentabbildung, Vintage, historisches Anlageuniversum, Ausfälle, Delistings und Kosten für jede Studie separat nachweisen. Keine Annahme aus vorhandenen Dateinamen ableiten. | Datenverantwortliche und Aegis / vor empirischer Präregistrierung |
| D-10 | KI-Provider und zulässige Texte | Optionaler Adapter, Freigabe der Inputrechte, deterministische Fundstellenprüfung und durchsetzbare Budgetgrenze. | Betrieb und Forschung / vor externer Inferenz |
| D-11 | Terminierung und Review-Ownership | Discovery-Jobs nach manuellem Probebetrieb im passenden Scheduler ausführen. Unabhängige Reviewer und Rollen für fachliche Freigaben festlegen. | Betrieb und Projektverantwortliche / vor geplantem Dauerbetrieb |

Kein offener Punkt gilt durch eine Planungsannahme als erledigt. Jede Entscheidung erhält bei Freigabe Datum, zuständige Person, Nachweis und betroffene Vertrags- oder ADR-Version. [Architekturentscheidungen](architecture-decision-records.md) · [Roadmap](development-roadmap.md)
