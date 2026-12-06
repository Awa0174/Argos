# Argos-Core-Integrationsvertrag v1

**Entwurf.** Die bestehenden Module `validierung.py` und `trendkorb.py` bieten Simulation, Ausführungszeitpunkt, Kosten und quantitativen Vergleich. `Mnemosyne.pilot` zeigt eine registrierte Ausführung mit synthetischen Kursdaten. Das bestehende SMA-Profil ist auf seinen Fixture-Datensatz begrenzt. Der DSR-Zahlenpilot benötigt ausschließlich einen kleinen Forschungs-Kennzahlenrunner mit veröffentlichten Eingabeparametern. [Argos-Validierung](../../validierung.py) · [Trendkorb](../../trendkorb.py) · [Mnemosyne-Pilot](../../Mnemosyne/pilot.py)

## Auftrag und Ergebnis

| Richtung | Vorschlag für v1 |
| --- | --- |
| Auftrag | `contract_version`, `request_id`, exakt referenzierte Studie und Replikationsspezifikation, autoritative Ausführungsfreigabe, erforderliche Freeze-/Registrierungsreferenz, präzises Runner-Profil, Hashes von Daten, Code und Umgebung, Ressourcenlimits |
| Identität | Für registrierte Artefakte `{id, version, sha256}`. Die Fachklassifikation und der registrierte Laufzweck bleiben erhalten. |
| Ergebnis | `run_ref`, Status, Start-/Endzeit in UTC, beobachtete Eingabe-/Umgebungshashes, Kennzahlen mit Einheiten und Rechenkonventionen, Artefaktprüfsummen, neutraler Fehlercode und ggf. Vorgängerlauf |
| Wiederholung | Gleiche `request_id` mit gleichem kanonischem Auftrag liefert den bestehenden Status. Abweichender Inhalt ist ein Konflikt. Neustart verweist bei autorisierter Wiederholung auf den Vorgängerlauf. |

Der Broker validiert fachlichen Zweck, Freigabe und Hashes, bevor er ein erwartetes Profil mit bekannten Eingabefeldern anstößt. Profil, Modul und Eingabedateien stammen aus lokal geprüfter Konfiguration. Ergebnisreferenzen werden auch für fehlgeschlagene Läufe atomar oder über nachvollziehbare Wiederaufnahme ins Register übergeben. Mnemosyne besitzt den autoritativen Laufstatus. Aegis erhält die feste Auftrags- und Ergebnisversion separat. [Mnemosyne-Vertrag](mnemosyne-integration-contract.md) · [Aegis-Vertrag](aegis-integration-contract.md)

Beim DSR-Profil bestehen die Inputs aus einem kanonischen Manifest mit öffentlichen Zahlen, mathematischer Konvention und geprüfter Fundstelle. Der vorgeschlagene Runner hat Zugriff auf genau dieses Manifest und den lokalen Referenzcode. Geplante Marktprofile verwenden Daten- und Kostenverträge mit Point-in-Time-Nachweis, Versionsbindung und einem durch Aegis kontrollierten Holdout-Pfad. Für die spätere praktische Übertragung ist die vorhandene Simulation auf äquivalente Ausführungs- und Kostenregeln zu prüfen. [Replikationsspezifikation](replication-specification.md) · [Sicherheitsmodell](research-code-security-model.md)
