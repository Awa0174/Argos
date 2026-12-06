# Aegis-Integrationsvertrag

**Bestätigt.** Aegis registriert und hasht seine Protokolle lokal und besitzt Prüfungen für Kausalität, Handelskosten, Walk-forward und Referenzausführung. Das bestehende Tagesprofil akzeptiert `sma` oder `trendkorb` und verlangt Markt-, Kalender-, Kosten- und Holdout-Parameter. Der zugehörige Runner nimmt Entwicklungsdaten und ein registriertes Aegis-Protokoll. Mnemosyne stellt seinerseits `store_validation` und `publish_validation_summary` für berechtigte Validatoren zur Verfügung. Ein fertig verdrahteter Prometheus-Adapter ist im Bestand nicht belegt. [Protokollvalidator](../../Aegis/protocol.py) · [Runner](../../Aegis/validation.py) · [Mnemosyne-Adapter](../../Mnemosyne/integration.py)

## Vorgeschlagenes Profil v1

| Teil | Inhalt und Verantwortung |
|---|---|
| Forschungsauftrag | Prometheus stellt `contract_version`, `record_type`, `validation_request_id`, `project`, Profil samt Version, Freigabestatus, Protokollquittung und genaue Publikations-, Claim-, Replikations- und Eingabereferenzen zusammen. Mnemosyne ist Autorität für persistierte Referenzen. |
| Methodenbindung | Katalogisierte Prüfoperation, erwartete Test-IDs, Referenzquelle, Umgebungs- und Codehash, zulässige Datenklasse, Kennzahlen, Einheiten, numerische Toleranzen, Abbruchregeln und bei Bedarf registrierter Seed. |
| Laufbezug | Argos liefert die abgeschlossene Run-Version und den Ergebnisbeleg. Der Namenraum des Claims und die erwartete Run-Version stehen fest. Der Prüfauftrag kann vorher geplant werden, die Ergebnisvalidierung erfolgt auf dem abgeschlossenen Stand. |
| Prüfergebnis | Aegis liefert typisierte Prüfzellen mit `pass`, `fail`, `inconclusive`, `invalid` oder `aborted`, Begründungen, nachgewiesener Prüfdeckung, konkreten Eingabe- und Referenzhashes, Prüferprofil und Audit-Referenz. Prometheus zeigt den freigegebenen Umfang. |
| Ablage und Ausgabe | Aegis schreibt als eigener Validator `validation_result` gegen den exakten Abschlusslauf in Mnemosyne. Der vorhandene Vertrag verlangt `contract_version`, `record_type`, `id`, `created_at`, `run`, `payload` und die benannte Prüfung. `publish_validation_summary` erlaubt eine Zusammenfassung bei `pass` für zulässige Läufe in Zone B, mit gesonderter Angabe der Prüferunabhängigkeit. |

Identitäten und Hashes unterscheiden zwischen Prometheus-Protokoll, Mnemosyne-Version und Aegis-Testprofil. Zustellung mit identischer ID und Bytes wiederholt dieselbe Prüfung bzw. liest dieselbe Quittung. Abweichende Bytes unter derselben ID blockieren die Verarbeitung. Fehlende Pflichtprüfungen, ungeeignete Quellen oder abweichende Eingaben bleiben bis zur Behebung sichtbar. `fail` bewertet das vorab festgelegte Kriterium. `invalid` bezeichnet unbrauchbare Evidenz oder einen Vertragsbruch. `inconclusive` steht für ein auswertbares, fachlich unbestimmtes Resultat. Die bewertete Frage und der Geltungsbereich erscheinen beim Status.

Für ablehnende, offene und ungültige Pilotprüfungen braucht der Forschungsbericht eine zusätzliche redigierte Statusprojektion. Der vorhandene `publish_validation_summary`-Pfad ist auf `pass` begrenzt. Die geplante Projektion gibt nur geeignete Felder aus dem freigegebenen Benchmarkkontext frei und lässt den autoritativen Prüfbeleg in der Validatorzone.

### Benchmarkprofil für den Pilotlauf

Ein eigenes, noch freizugebendes Profil `public_statistical_benchmark.v1` prüft die Nachrechnung des veröffentlichten DSR-Zahlenbeispiels von Bailey und López de Prado. Aegis kontrolliert Fassung, Gleichung (2) und den Abschnitt „A Numerical Example“ sowie publizierte Eingaben, Renditefrequenz und Skalierung, Schiefe, Kurtosis-Konvention, Rundung, Vergleichstoleranz und Sensitivität gegenüber gerundeten Eingaben. Die unabhängige Referenzrechnung verwendet einen eigenen Rechenkern. `Aegis.statistics.sharpe_adjusted` dient als Bestandsvergleich für Definitionen und Konventionen. Die Methode aus dem bestehenden Marktprofil benötigt Renditeserien und hat zusätzliche Argos-/HAC-Komponenten. [Pilot](replication-specification.md) · [Statistikbestand](../../Aegis/statistics.py)

Erfolgreiche Gates belegen die Rechnung aus den publizierten Eingangswerten und dokumentierten Konventionen. Das Profil beschränkt Datenzugriff auf freigegebene Publikationswerte. Auftrags- und Ergebnisschema enthalten keinen Übergang zu `approve_demo`, `permit_order` oder zur Holdout-Öffnung. Für ein späteres Marktprofil übernimmt Aegis seinen bestehenden autorisierten Entwicklungs- und Schutzdatenpfad mit eigener Freigabe, wo dessen Methoden und Kalenderanforderungen fachlich passen.

### Vertragsabnahme

Mit isolierten Artefakten prüfen, dass die Anfrage ohne gültige Registerquittung, bei Hashabweichung, Profilfehler, unerlaubtem Datenbezug und unvollständiger Prüfsumme abgewiesen wird. Einen Referenzfall numerisch reproduzieren sowie falsche Rundung und Frequenz absichtlich einspeisen. Die Registry muss Abbruch, Konflikt und Wiederanlauf dauerhaft unterscheiden. Die Forschungsansicht muss Prüfdeckung, Begründung und Evidenzlink im jeweiligen Geltungsbereich abbilden.

**Offen.** Benchmarkprofil, unabhängige Prüferidentität, Projektion und Ende-zu-Ende-Austausch der Quittungen sind nach Phase 0 zu implementieren und zu prüfen. [Mnemosyne-Vertrag](mnemosyne-integration-contract.md) · [Aegis-Protokolle](../../Aegis/docs/aegis/protokolle.md)
