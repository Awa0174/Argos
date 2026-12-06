# Current Architecture Report

## Prüfgrundlage

Geprüft wurde die verfügbare Windows-Arbeitskopie `trading_ki` am 1. Dezember 2026. `git status` meldete, dass der Ordner kein Git-Repository ist. Die Quellpfade beziehen sich auf die Arbeitskopie. Ob ältere Fassungen oder weitere Forschungsstände in einem externen Repository existieren, ist offen. Die vorhandenen Snapshot-ZIPs wurden für das Inventar anhand ihrer Eintragsnamen geprüft. Oracle-MySQL-Daten, Zugangsdaten, Brokerzugänge und echte Holdouts wurden für das Audit nicht geöffnet.

## Bestätigter Bestand

| Bereich | Beobachtung und Konsequenz | Beleg |
|---|---|---|
| Aufbau | Python-Skripte im Projektstamm und Fachpakete für Ereignisse, Intraday, Referenzstudien, Makro, Unternehmen, alternative Daten, Geopolitik, Nachrichten, Modelle und Nischenstudien. Startpunkte sind Skripte und `python -m …`. | [Argos-Übersicht](../../README.md) · [Etappen](../../status/ETAPPEN.md) |
| Forschung und Identität | Das Hypothesenbuch ist Markdown. Die Regelzentrale liest und prüft Einträge beim Start eines Prüflaufs. Studienkatalog und Berichte verweisen teilweise mit bestehenden Lauf-IDs auf das Journal. Eine getrennte versionierte Preregistration mit vertrauenswürdigem Registrierungsbeleg wurde in der Argos-Regelzentrale nicht gefunden. | [Hypothesen](../../HYPOTHESEN.md) · [Katalog](../../status/studien.json) · [Regelzentrale](../../regeln_pruefen.py#L1133) |
| Strategie, Parameter, Backtest | `regeln.py` beschreibt Regeln und Varianten. `validierung.py` enthält Simulation, Kostenmodell, Walk-forward und Inferenz. Die Regelzentrale fasst mehrere Regeln in einem Dateilauf zusammen. Studien besitzen eigene Fenster, Kennzahlen und Urteile. | [Regeln](../../regeln.py) · [Simulation](../../validierung.py#L279) · [Regelprüfungen](../../regeln_pruefen.py#L175) |
| Laufprotokoll | `laufzettel.py` baut auf dem JSONL-Journal aus `auftragsbuch.py` auf. Start enthält Codefingerabdrücke und ausgewählte Paketversionen. Ergebnis, falls geschrieben, folgt später. Manche Pfade rechnen bei Journalfehler weiter. Ein Start ohne Ergebnis ist ein ungeklärter Zustand. | [Journal](../../laufzettel.py#L252) · [Fehlerpfad](../../regeln_pruefen.py#L853) · [Intraday](../../intraday/aktien_orb_starten.py#L129) |
| Datenstände | Kurs-Snapshots sind gzip-komprimierte CSV mit 16-stelligen SHA-256-Präfixen über CSV-Bytes. Codefingerabdrücke sind absichtlich auf 12 Stellen gekürzt. Das Rohdatenarchiv hält volle SHA-256-Werte über entpackte Bytes, Quellnamen und Abrufzeit. Makrodaten und Nachrichten liefern eigene zeitbezogene Archive. | [Kursarchiv](../../laufzettel.py#L176) · [Code](../../laufzettel.py#L217) · [Rohdaten](../../echtdaten/archiv.py#L58) · [Makro](../../makro_daten.py#L83) · [Nachrichten](../../nachrichten/ANLEITUNG_NACHRICHTEN.md) |
| Replay | `--kurse-von` bindet alte Daten und verwendet bei der Regelprüfung die heutige Regellogik. Codeunterschiede können ausgewiesen werden. Einzelne Studien bieten eigene Replay-Pfade. Der vorhandene Laufzettel stellt die historische Umgebung nicht als ausführbare Einheit wieder her. | [Regel-Replay](../../regeln_pruefen.py#L940) · [Studien-Replay](../../referenz/trendkorb_studie.py#L127) |
| Validierung und Statistik | Argos verwendet fünf Regelprüfungen, Versuchsbuch und Stand-Fortschreibung. Aegis Phase 0 dokumentiert methodische Abweichungen in synthetischen Fällen. Mnemosyne muss Prüfverfahren, Versionen und Abdeckung mitführen, damit historische Kennzahlen und neue Prüfungen nachvollziehbar bleiben. | [Regeln und Prüfungen](../../ANLEITUNG_REGELN.md) · [Aegis-Methodik](../../Aegis/docs/aegis/methodik.md) |
| Holdout | Die Regelzentrale hat einen manuellen Öffnungspfad und verwendet Tresor, Ähnlichkeits- und Sperrlogik. Referenzstudien haben zusätzliche eigene Holdout-Pfade. Der normale Regel-Laufzettel friert `r.daten` vor `pruefe()` ein, wo die Entwicklungsteilung erfolgt. Solche Archive können Daten jenseits der Entwicklungsgrenze enthalten. Gleiche OS-Rechte erlauben den Zugriff auch außerhalb der CLI. | [Öffnung](../../regeln_pruefen.py#L581) · [Archivierung](../../regeln_pruefen.py#L853) · [Teilung](../../regeln_pruefen.py#L175) · [Branchenstudie](../../referenz/branchen_studie.py#L155) |
| Aegis | `Aegis/` enthält Audit, Methodik, Prüfprotokolle, einen vorgeschlagenen Mnemosyne-Vertrag und ein synthetisches Messskript. Ein eigenständiger Validierungsdienst wurde im Verzeichnis nicht gefunden. | [Aegis-Status](../../Aegis/README.md) · [Vertrag](../../Aegis/docs/aegis/daten-und-schnittstellen.md) |
| Oracle | Oracle enthält Python-Code, MySQL-Migrationen, Daten- und Artefaktverwaltung, eigenes Dashboard, Tests und einen JSON-Schema-Vertrag v1. Oracle besitzt eigene Hypothesen, Designprüfsummen, Prüfaufträge und Laufreferenzen. Der geplante Argos-Adapter ist im Vertrag beschrieben. Eine aktive Datenbank oder ein produktiver Anschluss wurde nicht verifiziert. | [Oracle](../../Oracle/README.md) · [MySQL-Schema](../../Oracle/docs/oracle/schema.v2.sql) · [Vertrag v1](../../Oracle/docs/oracle/integration.md) |
| Oberfläche und API | Argos erzeugt Daten für eine React/Vite-Oberfläche und stellt die gebauten Dateien über Python auf Loopback bereit. Die Studienansicht liest lokale Journale und Berichte. Eine allgemeine Forschungs-Schreib-API oder berechtigte serverseitige Suchprojektion wurde im Argos-Kern nicht gefunden. | [Oberflächenstart](../../oberflaeche_starten.py) · [Projektion](../../oberflaeche_daten.py#L353) · [Frontend](../../oberflaeche/package.json) |
| Betrieb und Konfiguration | Python-Versionen stehen im Laufzettel, Paketversionen in `requirements.txt`. Lokale Konfiguration und Zugangsdaten haben eigene Konventionen. PowerShell-Skripte starten Tages- und Monatsabläufe. Paper Trading, Orderjournal und Risiko gehören zu getrennten Betriebsabläufen. | [Einrichtung](../../LAPTOP_EINRICHTEN.md) · [Tageslauf](../../taeglich.ps1) · [Paper Trading](../../ANLEITUNG_PAPER_TRADING.md) |
| Backup und Rechte | Historische ZIPs, eine manuelle Umzugsanleitung und Code für die lokale Versuchsbuch-Sicherung sind vorhanden. Einen nachgewiesenen verschlüsselten Backup-/Restore-Ablauf für Mnemosyne oder durchgesetzte OS-Trennung der Argos-Forschungszonen gibt es im verfügbaren Prüfbestand noch nicht. | [Umzug](../../LAPTOP_EINRICHTEN.md) · [Versuchsbuch](../../ANLEITUNG_REGELN.md#das-versuchsbuch-für-prüfung-5) |

## Inventar der verfügbaren Forschungsdaten

| Quelle | Messung | Bedeutung |
|---|---|---|
| `laufzettel_studien.jsonl` | 14 Starts, 13 Ergebnisse, ein Start ohne Ergebnis | Alle 31 verschiedenen referenzierten Kursdateien vorhanden. Jedes entpackte CSV stimmt mit dem gespeicherten Hashpräfix überein. |
| `laufzettel_studien_demo.jsonl` | Sechs Starts, sechs Ergebnisse, 28 Tabellenbezüge ohne Datei | Fixtures haben Tabellenfingerabdrücke. Reproduktion kann bei verfügbarer Fixture- und Codeversion durch Regenerierung erfolgen. |
| `intraday/ergebnisse/laufzettel.jsonl` | Drei Starts, drei Ergebnisse | Eigene Metadaten wie Balken-, Split- und Quote-Referenzen. Der gemeinsame Tabellenparser liefert hierfür keine Dateireferenzen. |
| `status/studien.json` | Neun Katalogeinträge | Kuratierte Studienübersicht. Ein Katalogeintrag kann mehrere Versuche beschreiben. |
| `echtdaten/rohdaten/abrufe.jsonl` | 856 Einträge. Alle Pfade vorhanden, alle SHA-256 über entpackte Bytes korrekt, keine unindexierte gzip-Datei. | Archiv rund 57,3 MiB. Zur jeweiligen Verwendbarkeit gehören die zeitliche Abdeckung und die Nutzungsrechte. |
| `kurse_archiv/` | 31 Dateien, rund 2,3 MiB | Jede Datei hat einen Bezug aus dem regulären Studienjournal. Schutzklasse muss je Bezug geklärt werden. |
| Allgemeine Regelhistorie | `regeln_freigabe.json` vorhanden. Allgemeiner Regellaufzettel, Holdout-Tresor, Versuchsbuch samt Sicherung und Prüfungsstand fehlen. Die acht sichtbaren Snapshot-ZIPs enthalten unter diesen Dateinamen keinen Ersatz. | Übertragungsvollständigkeit und frühere Holdout-Nutzung bleiben ungeklärt. |

Für die Journale wurden Start- und Ergebnisereignisse anhand ihrer Lauf-ID zugeordnet. Die Rohdaten wurden gegen das bestehende Manifest geprüft. Beide Prüfungen belegen die Konsistenz des sichtbaren Bestands. Für die Vollständigkeit historischer Versuche oder einen exakten Replay ist ein eigener Nachweis nötig.

## Offene Bestandsfragen

- Gibt es weitere Forschungsdatenträger mit ursprünglichen Regeljournalen, Sperraufzeichnungen oder ausführbaren Code- und Umgebungsständen?
- Welcher Oracle-Datenbestand ist für einen lokal autorisierten, vertragskonformen Export verfügbar?
- Wer vergibt getrennte Windows-Dienstkonten und prüft die tatsächlichen Dateirechte einschließlich bestehender Archive, Sicherungen und Dashboard-Exporte?
- Welche Lizenzen erlauben das Kopieren der Rohbytes in einen gesicherten Vault und seine Sicherungen?

## Prüfgrundlage für die Umsetzung

Python 3.13.17 mit pandas 3.1.1 wurde lokal geladen. Das mitgelieferte SQLite 3.50.4 enthielt in dieser Umgebung FTS5. Andere Zielrechner brauchen einen Startcheck. Testbefehle und bekannte Auslassungen stehen im [Prüfplan](tests-und-abnahme.md#bestandsprüfung).
