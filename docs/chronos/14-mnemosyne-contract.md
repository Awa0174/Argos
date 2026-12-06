# Mnemosyne-Integrationsvertrag

**Entwurf v1.** Mnemosyne ist Autorität für Projekte, Hypothesen, Protokolle, Vorregistrierungen, Datenartefakte, Experimente, Läufe und Befunde. Die Python-API `Registry` und der Dispatcher sind verfügbar. `ingest_module` akzeptiert für Chronos die Typen `dataset` und `regime`. Der bestehende generische Zweig prüft Rahmen, Modulidentität, ID und Version. Fachschema, PIT-Gültigkeit und Referenzbindung für Chronos brauchen eigene Prüfung. [Registry](../../Mnemosyne/registry.py) · [Dispatcher](../../Mnemosyne/api.py) · [Moduleingang](../../Mnemosyne/integration.py#L49)

| Schritt | Geplante Abbildung |
|---|---|
| Daten fixieren | Quelle und erlaubte Original- oder Snapshot-Bytes als `source` und `artifact` erfassen. Native `dataset`-Version mit Fenster, `as_of`, Partition, Transformation und Quellen-/Artefaktbezug definieren. Für externe Chronos-Metadaten bei Bedarf ein `dataset`-Modulobjekt mit genauer kanonischer Referenz ablegen. |
| Design fixieren | `hypothesis`, `protocol`, optional `family` und `strategy` definieren. Studien-ID, Hauptvergleich, Kostenmodell, statistische Toleranzen, Varianten, Modellkonfiguration und erlaubte Fenster als Manifest binden. `register` quittiert Hypothesen- und Protokollversion. Spätere Änderungen erhalten eine Amendment-Begründung. |
| Berechnung starten | Experiment mit exakt aufgelöster Registrierungs-, Daten- und ggf. Strategieversion anlegen. `start_run` mit registriertem Runner-Profil, Code, Umgebung, Parametern, Seed und Datensplit aufrufen. Erst nach persistierter Startquittung rechnen. |
| Resultat festschreiben | Modell-, Taxonomie-, Feature-, Inferenz- und Ergebnisartefakte vor der Finalisierung registrieren. `finalize_run` mit terminalem Ausführungsstatus, Urteil, Metriken und exakten Referenzen aufrufen. Auch negative, unklare, ungültige und abgebrochene Resultate erhalten einen Laufbeleg. |
| Regime und Bericht veröffentlichen | Autorisierte Batchreferenz über `ingest_module` mit `record_type=regime` publizieren. Reproduzierbaren Bericht und zulässige `finding`-Objekte an den abgeschlossenen Run binden. Modell- und Artefaktidentität im versionierten Inhaltsmanifest sichern. Die geprüfte Berichtversion verweist zusätzlich auf die bereits persistierten Aegis-Belege. |
| Unabhängige Prüfung zuordnen | Der Aegis-Validator publiziert `validation_result` für die exakte terminale Run-Version. Chronos liest nur die autorisierte Sicht oder eine freigegebene Zusammenfassung. |

## Vertragselemente

- Ein Modulobjekt verwendet `contract_version=1`, `record_type`, fachliche `id`, positive `version` und einen expliziten Namespace. Der Payload verweist auf zulässige Projekt-, Modell-, Run-, Daten- und Batchstände. Das Schema legt deren Typen, identitätsgebundene Felder und erlaubte Werte fest. `schema_version` im Artefakt beschreibt die fachlichen Bytes.
- Die Identität `module.chronos` hat die Rolle `adapter` und nur die benötigten Projektberechtigungen in A/B. Praktische Ingestions- oder Validierungsgrenzen dürfen nicht allein durch einen Payload behauptet werden. Der Validator hat eine eigenständige Identität. API- oder Dashboard-Leser sehen nur ihre Projektion.
- Identische `request_id` und kanonische Nutzlast liefern bei unterstützten Registry-Befehlen dieselbe Quittung. Beim Modulingest leitet Mnemosyne die Identität aus Modul, Namespace, Typ, ID und Version ab. Abweichende Bytes unter derselben Identität ergeben `version_conflict`. Transportfehler werden mit derselben Identität wiederholt. Jeder Schritt kann seinen persistierten Vorgänger auflösen.
- Fachliche IDs wie `CHR-001` werden mit der kanonischen Referenz verknüpft. Referenzen tragen `{id, version, sha256}`. Datenherkunfts- und Artefakthashes behalten ihre Herkunft, während der Mnemosyne-Datensatz nach der bestehenden Konvention gehasht wird.

## Berichtsstatus und Vertragsabnahme

Eine technische Laufquittung belegt den Laufzustand. Ein Forschungsurteil wie `supported` beruht auf dem registrierten Vergleich und dem Datenmodus. Ein unabhängiger Prüfstatus braucht den Aegis-Beleg. CHR-001 startet als `exploratory` mit erlaubter Entwicklungsbasis. Die bestehende Schnittstelle sperrt reale Holdouts. Eine bestätigende Untersuchung hat eine eigene Registrierung und bleibt bis zur betrieblichen Abnahme des geschützten Pfads blockiert.

Ein Fixture-Vertragstest mit getrennten Adapter- und Validator-Identitäten prüft Registrierung vor Ausführung, Modell-/Daten-Pins, Verlust einer Quittung, Wiederholung, Identitätskonflikte, Finalisierung negativer Ergebnisse und Schutz der Prüfartefakte. Ein zusätzlicher Entwicklungstest prüft die Kopplung an reale, zulässige Tagesdaten und die vollständige Reproduktion aus den gespeicherten Referenzen. [Mnemosyne-Workflowtests](../../Mnemosyne/tests/test_workflow.py) · [Aegis-Vertrag](15-aegis-contract.md)
