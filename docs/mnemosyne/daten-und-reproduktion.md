# Data Provenance Specification

Eine Datenversion verknüpft unveränderte Quellbytes, die Transformation mit Eingabe-/Ausgabeversionen und die konkrete Verwendung in einem Lauf. Der Dienst speichert Anbieter, Herkunftsbeleg, Lizenz bzw. Aufbewahrungsgrund, Abrufzeit, Quellsystemzeit, Veröffentlichungs- und Verfügbarkeitszeit soweit bekannt, Handelskalender, Zeitzone, Revision, Währung, Preisbasis, Split-/Dividendenbehandlung, Fenster und Schutzklasse. Datenfenster werden als halboffene Intervalle `[start, end)` mit expliziter Zeitbasis erfasst. Handelsdatumsgrenzen werden mit einer dokumentierten Kalenderfassung in UTC aufgelöst.

| Versionstyp | Inhalt und Prüfschritt |
|---|---|
| Raw | Unveränderte Bytes bzw. die exakte gespeicherte Verpackung mit Herkunft, Abruf und Rechtehinweis. Für bestehende gzip-Quellen den Legacy-Hash über entpackte Bytes separat verifizieren. |
| Processed | Deterministische Transformation mit Code-/Konfigurationshash, Eingabemanifest, Sortier-, Zeitzonen- und Fehlwertregeln und Ausgabedigest. Eine Korrektur erzeugt eine neue Version. |
| Partition | Explizit erlaubtes Entwicklungs-, Test- oder prospektives Fenster, gebunden an eine Datenversion. Vor Export/Replay wird der Inhalt auf Zeitgrenzen geprüft. Die vollständige Quelldatei bleibt im zuständigen Schutzbereich. |
| Oracle / zeitpunktbezogen | Versionierte Oracle-Referenz und Manifest, Vintage und damalige Verfügbarkeit. Bei `as_of` muss jede tatsächlich benutzte Information zu diesem Stand verfügbar gewesen sein. |

Eine Datei kann mehrere, unterschiedlich berechtigte logische Referenzen haben. Adapter dürfen einen archivierten Hashpräfix nicht als vollen Hash behandeln. Ein neuer SHA-256 über heute verfügbare Bytes dokumentiert die heute geprüfte Kopie. Zeitgenössischer Hash, Uhr und Herkunft werden separat erhalten. Fehlt eine Quelle oder eine Zeitinformation, trägt der Manifest-Eintrag den Grund und wird für entsprechende bestätigende oder exakte Replay-Pfade gesperrt.

# Artifact Storage Design

Bytes liegen unter dienstprivaten Wurzeln je Speicher- und Rechtebereich. Layout `sha256/<erste-zwei-hex>/<voller-hash>`. Die API gibt opake Artefakt-IDs aus. Deduplizierung geschieht innerhalb desselben Speicher- und Berechtigungsbereichs. Digest, Datei-Länge, Format, Schema, Schutzklasse, Herkunft und Artefaktrolle sind eigene Felder. Anfragen aus A dürfen die Existenz eines C-Objekts auch bei gleichem Digest nicht erkennen.

1. Der Dienst streamt Bytes in eine exklusive temporäre Datei auf demselben Volume und prüft Größe, Typ, Lizenz, Rechte und Digest. Importpfade werden auf freigegebene Wurzeln begrenzt. Reparse Points und Pfade außerhalb dieser Wurzeln sind ungültig.
2. Der Dienst schließt und synchronisiert die Datei und veröffentlicht sie atomar unter dem Hash. Bei identischer existierender Datei werden Länge und Hash geprüft. Registrierung der Referenz, Laufzustand und Audit folgen gemeinsam in der SQL-Transaktion.
3. Ein Crash vor SQL-Commit kann einen unreferenzierten Blob hinterlassen. Ein Prüflauf behandelt ihn zunächst als verwaist. Löschung kommt nach Frist und nach Abgleich mit aktiven Importen, Referenzen und Sicherungen infrage. Ein fehlender oder fehlerhafter referenzierter Blob sperrt Abruf und Replay, erzeugt einen Auditbeleg und wird über Quarantäne bzw. verifizierte Wiederherstellung behandelt.
4. Downloads und Reports werden aus berechtigten Referenzen erzeugt. Das Dashboard liefert weder direkte Dateipfade noch ungeprüfte HTML-/Markdown-Inhalte. Artefakt- und Berichtstitel werden als Daten gerendert.

# Reproducibility Protocol

Das Manifest `mnemosyne.run/v1` enthält Original-Lauf und experimentelle Versionen, Adapter-ID und Version, Code-Commit oder vollständiges Quellmanifest, Ausführungsplattform, Python- und Abhängigkeitsstände, Parameter, Seeds, Datenversionen und Digests, Partition und Zeitstände, Benchmark, Kosten, Kennzahlmethoden, Ergebnisartefakte und registrierte Toleranzen. Ein Git-Commit steht nur bei belegbarer Revision im Manifest. Ungesicherte Arbeitskopien brauchen für exakte Reproduktion ein unveränderliches Quellpaket und dessen Hash.

Ein Replay prüft zuerst alle Referenzen, Rechte und Versionen. Es startet in isolierter Umgebung mit den eingefrorenen Inputs über einen vorab zugelassenen Adapter. Der MVP benötigt für den Pilotlauf keine Netzwerk- oder Brokerzugänge. Numerische Vergleiche verwenden vor dem Originallauf festgelegte Toleranzen pro Metrik, zum Beispiel `abs(actual - expected) <= atol + rtol * abs(expected)`. Identitäten, Einheiten, Fenster und diskrete Werte wie Handelsanzahl werden exakt verglichen. Ein Replay erhält eine neue Lauf-ID und einen Vergleichsbericht mit den Abweichungen und Eingabebelegen.

| Replay-Status | Voraussetzung |
|---|---|
| Exact reproduction | Gleiches eingefrorenes Design, Code, Daten und Umgebung. Alle vorab definierten Vergleiche bestehen. |
| Approximate legacy replay | Teile der Umgebung oder der Logik waren nicht wiederherstellbar. Vergleich und fehlender Nachweis bleiben sichtbar. |
| Independent replication | Eigene Implementierung der Methode mit referenziertem Design und expliziter Unabhängigkeit. |
| Extended replication | Erweiterung von Daten oder Kontext mit eigener Registrierung, sofern bestätigend. |
| Blocked oder mismatch | Fehlende/unerlaubte Inputs oder belegte Abweichung. Begründung und verfügbare Nachweise bleiben erfassbar. |
