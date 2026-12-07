# Prometheus

Prometheus erschließt Fachliteratur für Argos. **Stufe 1 ist eine Literaturkartei:** Für jeden Fachartikel gibt es eine kleine Karte. Auf ihr steht, welcher Artikel es ist, was er behauptet, wo genau das steht und wie gut es belegt ist.

Diese Stufe **sammelt und ordnet, sie testet nichts**. Sie rechnet nichts über Märkte aus, geht nicht ins Internet, ruft keine KI auf und kostet nichts. Aegis und der Abendlauf werden nicht berührt.

Wichtig zum Verständnis: Eine Karte belegt nur, was ein Artikel **behauptet**. Ob eine Idee bei uns nach Kosten trägt, entscheidet weiterhin erst eine eigene Studie mit Eintrag in `HYPOTHESEN.md` vor dem Code.

Alle Befehle laufen im Ordner `trading_ki` mit aktivierter `.venv`:

```powershell
cd $HOME\Documents\trading_ki
.\.venv\Scripts\Activate.ps1
```

## Eine Karte prüfen

```powershell
python -m Prometheus check Prometheus\beispiele\uebungskarte.json
```

Erwartete Ausgabe (gekürzt):

```text
PRO-UEB-0001, Fassung 1: gültig.
  Titel:        Ein erfundener Artikel zum Üben
  Fundort:      urn:argos:uebung:PRO-UEB-0001
  Behauptungen: 2 (1 bestätigt, 1 Entwurf, 0 verworfen)
Hinweise zur Beleglage:
  - Erfundene Übungskarte, kein echter Artikel.
  - Begutachtung (Peer Review) ist nicht belegt.
  - C01: ohne Handelskosten berichtet.
  ...
Es wurde nichts gespeichert.
```

`check` öffnet kein Register und speichert nichts. Es ist der normale Weg, eine Karte auszuprobieren. Ist etwas falsch, kommen **alle** Fehler auf einmal, jeweils mit dem Namen des Feldes davor:

```text
Prometheus: Die Karte hat 2 Fehler:
  - year: muss ein Jahr zwischen 1600 und 2027 sein (ohne Anführungszeichen).
  - claims[0].evidence.costs: erlaubt ist nur: net, gross, not_reported, not_applicable.
```

`claims[0]` ist die erste Behauptung der Karte, `claims[1]` die zweite.

## So sieht eine Karte aus

Eine Karte ist eine Textdatei im Format JSON, eine pro Artikel. Als Vorlage dient [`beispiele/uebungskarte.json`](beispiele/uebungskarte.json). Wichtig beim Speichern im Editor: Kodierung **UTF-8**.

| Feld | Bedeutung |
|---|---|
| `schema`, `contract_version`, `record_type` | Immer genau `"prometheus-karte-v1"`, `1` und `"publication"`. |
| `id` | Kennung der Karte. `PRO-PUB-0001` für echte Artikel, `PRO-UEB-0001` für erfundene Übungskarten. Von Hand vergeben, nie wiederverwenden. |
| `version` | Fassung der Karte. Beginnt bei 1. Eine Berichtigung ist Fassung 2 und braucht das Feld `change_note` (was hat sich geändert). |
| `synthetic` | `true` bei Übungskarten, `false` bei echten Artikeln. |
| `title`, `citation`, `authors`, `year` | Welcher Artikel es ist. |
| `edition` | `journal_article`, `working_paper`, `preprint`, `book`, `report` oder `other`. |
| `peer_review` | Ob der Artikel begutachtet wurde: `verified`, `unavailable` oder `unknown`. |
| `doi`, `url` | Wo der Artikel zu finden ist. Echte Karten brauchen mindestens eines davon. Die DOI ohne Vorsatz und klein geschrieben (`10.3905/jpm.2014.40.5.094`), der Link mit `https://`, aber kein Link auf `doi.org` (die DOI steht im Feld `doi`). Der Code öffnet den Link nie. |
| `extraction` | Wer die Karte geschrieben hat (`by`), wann (`at`), wie (`method`: `manual` oder `assistant_suggestion`) und worauf sie beruht (`basis`: `full_text`, `abstract_only` oder `secondary_source`). |
| `idea_refs` | Freiwillig. Nummern von Ideenkarten aus `ideen/IDEENKATALOG.md`, zum Beispiel `I-20261129-1`. |
| `claims` | Die Behauptungen des Artikels, höchstens 30. |

Jede Behauptung in `claims` hat:

| Feld | Bedeutung |
|---|---|
| `id` | Kennung der Karte plus `-C01`, `-C02` und so weiter. |
| `statement` | Eine einzelne Aussage des Artikels in eigenen, neutralen Worten. |
| `claim_type` | `empirical` (gemessen), `methodological` (Verfahren), `theoretical` oder `causal`. |
| `source_locations` | Wo es im Artikel steht: `page_label`, `section`, `equation`, `table` oder `figure`, dazu freiwillig `note`. Seitenzahlen beziehen sich immer auf die Ausgabe, die `doi` oder `url` nennt. |
| `reported_numbers` | Freiwillig. Zahlen, die der Artikel selbst nennt (`name`, `value`, `unit`). Nie ein eigenes Ergebnis. |
| `evidence` | Pflicht. Die Beleglage, siehe unten. |
| `review_status` | `draft` (Entwurf), `verified` (von einem Menschen am Artikel bestätigt) oder `rejected` (verworfen). |
| `review` | Bei `verified` und `rejected` Pflicht: wer (`by`) und wann (`at`), freiwillig `note`. Bei `draft` nicht erlaubt. |

Der Block `evidence` hat vier Angaben. Für jede gibt es ein ausdrückliches "steht nicht drin", ein leeres Feld gibt es nicht:

| Angabe | Frage dahinter | Mögliche Werte |
|---|---|---|
| `sample` | Auf welchem Zeitraum haben die Autoren getestet? | `{"start": "1990", "end": "2015"}` (auch mit Monat oder Tag), `"not_reported"`, `"not_applicable"` |
| `costs` | Sind Handelskosten abgezogen? | `net`, `gross`, `not_reported`, `not_applicable` |
| `replication` | Hat jemand anderes das nachgeprüft? | `not_searched`, `none_found`, `supports`, `mixed`, `contradicts`, `not_applicable` |
| `data_availability` | Kommt man an die Daten? | `free`, `paid`, `unavailable`, `unknown`, `not_applicable` |

Drei Regeln schützen vor Selbsttäuschung:

- **Bestätigt braucht einen Menschen.** `verified` verlangt eine Fundstelle, einen Namen und ein Datum. Eine Karte, die ein Assistent vorgeschlagen hat (`assistant_suggestion`), muss jemand anderes prüfen. Der Code kann nicht beweisen, dass jemand den Artikel gelesen hat: `verified` ist deine unterschriebene Aussage.
- **Felder, die das Format nicht kennt, werden abgelehnt.** So landen keine Textauszüge, eigenen Testergebnisse oder Kursdaten auf einer Karte.
- **Hinweise zur Beleglage** zeigt `check` jedes Mal neu an. Sie werden nie gespeichert.

## Gefahrlos ausprobieren

Alles landet in einem Wegwerf-Ordner:

```powershell
python -m Prometheus demo --home $env:TEMP\prometheus-probe
```

Die Ausgabe enthält `"status": "created"`. Beim zweiten Mal steht dort `"unchanged"`: Dieselbe Karte wird erkannt und nicht doppelt gespeichert. Wieder entfernen:

```powershell
Remove-Item -Recurse $env:TEMP\prometheus-probe
```

## Karten speichern

| Befehl | Was er tut |
|---|---|
| `python -m Prometheus demo` | Speichert die erfundene Übungskarte im Übungsregister. Berührt nie das Forschungsregister. |
| `python -m Prometheus add DATEI --home ORDNER` | Speichert eine Karte zur Probe in einem Wegwerf-Ordner. |
| `python -m Prometheus add DATEI --forschung` | Speichert eine echte Karte **dauerhaft** im Forschungsregister. |
| `python -m Prometheus add DATEI` | Nur für erfundene Übungskarten (`PRO-UEB-...`): ins gemeinsame Übungsregister. |

Wo die Karten liegen: Es gibt keine zweite Datenbank. Die Kartendatei bleibt eine Datei, der gespeicherte Eintrag liegt im gemeinsamen Mnemosyne-Register, im eigenen Projekt "Prometheus · Literatur".

| Register | Ordner | Wofür |
|---|---|---|
| Forschung | `Mnemosyne\daten\archiv` | Echte Karten, nur mit `--forschung` |
| Übung | `Mnemosyne\daten\pilot` | Nur erfundene Übungskarten |
| Wegwerf | beliebiger Ordner | Zum Ausprobieren mit `--home ORDNER` |

**Gespeichert ist für immer.** Im Register wird nichts überschrieben und nichts gelöscht:

- Dieselbe Karte noch einmal einreichen ändert nichts (`"unchanged"`).
- Anderer Inhalt unter derselben `version` wird abgelehnt.
- Eine Berichtigung ist eine neue Fassung: `"version": 2` und in `"change_note"` kurz sagen, was sich geändert hat. Fassung 1 bleibt lesbar. Eine Behauptung darf dabei nicht verschwinden. Ist sie überholt, bekommt sie `review_status` `rejected`.

Bevor etwas geschrieben wird, greifen diese Sperren. Eine abgelehnte Karte hinterlässt nichts, auch keinen leeren Ordner:

- Die Karte ist ungültig.
- Am Ziel liegt ein Register der anderen Art (Übung statt Forschung oder umgekehrt).
- Mit `--home` ist der feste Ordner des anderen Registers genannt (der des Forschungsregisters für eine Übung oder umgekehrt).
- Eine erfundene Übungskarte soll ins Forschungsregister.
- Eine echte Karte soll ins gemeinsame Übungsregister.
- Eine echte Karte soll ins Forschungsregister, obwohl noch keine ihrer Behauptungen von einem Menschen geprüft ist. Reine Entwürfe bleiben Dateien, die `check` prüft.
- Derselbe Artikel existiert schon unter einer anderen Kennung. Haben beide Karten eine DOI, entscheidet die DOI, sonst der gleiche Link.

Neben einer vorhandenen Registerdatei können schon beim Lesen zwei Hilfsdateien der Datenbank entstehen (`research.sqlite-shm` und `research.sqlite-wal`). Sie sind keine Einträge und dürfen liegen bleiben.

Der Weg einer echten Karte ist deshalb: Datei schreiben, mit `check` prüfen, mit dem Artikel vergleichen und die geprüften Behauptungen auf `verified` oder `rejected` setzen, dann `add DATEI --forschung`. Wer vorher mit `--home` probiert und die Datei danach ändert, nimmt einfach einen neuen leeren Probeordner. Die `version` bleibt dabei 1: Erhöht wird sie erst, wenn die Karte schon im Forschungsregister steht.

Eine neue Karte legst du an, indem du die letzte Kartendatei kopierst und die nächste freie Nummer vergibst (`PRO-PUB-0002`, dann `0003`).

## Karten ansehen

```powershell
python -m Prometheus list --forschung
python -m Prometheus show PRO-PUB-0001 --forschung
```

Beide Befehle lesen nur. Ohne `--forschung` zeigen sie das Übungsregister, mit `--home ORDNER` einen Probeordner.

| Befehl | Was er zeigt |
|---|---|
| `list` | Je Artikel eine Zeile: Kennung, Fassung, Jahr, erster Autor, Titel, Zahl der Behauptungen. |
| `show KENNUNG` | Einen Artikel mit allen Behauptungen, Fundstellen, Zahlen des Artikels, Beleglage und Hinweisen. Dazu immer die Zeile "Nachgerechnet: nein". |
| `show KENNUNG --version 1` | Eine ältere Fassung. |
| `show KENNUNG --karte --output DATEI` | Schreibt die gespeicherte Fassung wieder als Kartendatei. So kommst du an jede alte Fassung zurück, auch wenn die Datei inzwischen geändert oder verloren ist. Eine vorhandene Datei wird nicht überschrieben. |
| `list --json`, `show KENNUNG --json` | Dasselbe als JSON, mit Prüfsumme und Zeitpunkt des Eintrags. |

Tipp: Für eine Kartendatei immer `--output` nehmen und nicht die Umleitung mit `>`. Die alte PowerShell speichert bei `>` in einer Kodierung (UTF-16), die `check` ablehnt.

## Deine erste echte Karte

Unter [`karten/PRO-PUB-0001.json`](karten/PRO-PUB-0001.json) liegt ein **Entwurf** für "The Deflated Sharpe Ratio" von Bailey und López de Prado (2014). Der Artikel beschreibt, wie man eine Sharpe Ratio dafür korrigiert, dass man viele Varianten ausprobiert hat.

Der Entwurf stammt aus den Planungsdokumenten unter `docs/prometheus`, nicht aus dem Artikel selbst. Deshalb steht dort `"basis": "secondary_source"`, jede Behauptung ist `draft`, und es gibt keine Seitenzahlen. Kein Befehl speichert ihn von selbst, und das Forschungsregister lehnt ihn ab, solange nichts geprüft ist.

So wird daraus eine echte Karte:

1. Ansehen, was der Entwurf behauptet:
   ```powershell
   python -m Prometheus check Prometheus\karten\PRO-PUB-0001.json
   ```
2. Den Artikel öffnen (der Link steht im Feld `url`) und jede Behauptung vergleichen: Stimmt die Aussage, stimmt die Fundstelle, stimmen die Zahlen? Auch das Zitat im Feld `citation` prüfen.
3. In der Datei bei jeder geprüften Behauptung `"review_status": "verified"` (oder `"rejected"`) setzen und darunter eintragen, wer wann geprüft hat:
   ```json
   "review_status": "verified",
   "review": {"by": "Awa", "at": "2026-12-08"}
   ```
   Was du noch nicht geprüft hast, bleibt `draft`.
4. Noch einmal `check`, dann dauerhaft speichern:
   ```powershell
   python -m Prometheus add Prometheus\karten\PRO-PUB-0001.json --forschung
   python -m Prometheus show PRO-PUB-0001 --forschung
   ```

Ab dann liegt deine geprüfte Fassung im Forschungsregister. Sollte die Datei einmal verloren gehen oder überschrieben werden, holt `show PRO-PUB-0001 --forschung --karte --output DATEI` sie zurück.

## Der einfache Test

```powershell
python -m unittest Prometheus.tests.test_karte Prometheus.tests.test_befehle Prometheus.tests.test_integration
```

Am Ende muss `OK` stehen. Die Tests laufen ohne Internet, brauchen nur ein paar Sekunden und schreiben nur in Wegwerf-Ordner.

## Rückgängig machen

| Was | Wie |
|---|---|
| Ausprobieren im Wegwerf-Ordner | Den Ordner löschen, zum Beispiel `Remove-Item -Recurse $env:TEMP\prometheus-probe` |
| Einträge im Übungsregister | Lassen sich nicht löschen, stören aber nicht. |
| Einträge im Forschungsregister | Lassen sich nicht löschen. Eine falsche Karte wird durch eine neue Fassung berichtigt. Deshalb immer erst `check`. |
| Der Code | Den Ordner `Prometheus` sowie die Dateien `oekosystem_pruefen.py` und `test_oekosystem_pruefen.py` durch den Stand aus der Sicherung (zip) ersetzen. Der Abendlauf hängt an keiner dieser Dateien. |

## Was nicht dabei ist

Kein Internetabruf, kein Lesen von PDFs, keine KI-Aufrufe, kein Nachrechnen von Zahlen, keine Prüfung durch Aegis. Der große Plan dafür liegt unter [`docs/prometheus`](../docs/prometheus/README.md) und bleibt das Fernziel. Jede weitere Stufe bekommt einen eigenen Entwurf.
