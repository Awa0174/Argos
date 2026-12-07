"""Literaturkarten im gemeinsamen Mnemosyne-Register. Die einzige Datei von Prometheus, die mit Mnemosyne spricht.

Jeder Artikel ist ein Eintrag der vorhandenen Mnemosyne-Art "publication" im eigenen Projekt "Prometheus ·
Literatur". Fassung 2 einer Karte ist derselbe Eintrag mit einer neuen Fassung, Fassung 1 bleibt lesbar.
Mnemosyne selbst wird nicht geändert. Geschrieben werden nur Projekt und Artikel, nichts anderes.

Reihenfolge beim Speichern: erst die Karte prüfen, dann alle Sperren nur lesend prüfen, und erst wenn die Karte
wirklich angenommen wird, etwas anlegen. Eine abgelehnte Karte hinterlässt nichts, auch keinen leeren Ordner.
"""

from __future__ import annotations

from pathlib import Path

from Mnemosyne import storage
from Mnemosyne.core import Actor, ResearchError, canonical, identifier, require
from Mnemosyne.registry import Registry
from Mnemosyne.storage import Store, reference

from . import karte as karten

# Diese fünf Namen stehen in jedem Register, das Prometheus einmal benutzt hat. Nie ändern.
PROJECT_TITLE = "Prometheus · Literatur"
PROJECT_REQUEST = "prometheus.project.v1"
OPERATOR = "prometheus.local.operator"       # legt nur Register und Projekt an
ADAPTER = "module.prometheus"                # schreibt nur Artikel, nur im eigenen Projekt
READER = "prometheus.leser"                  # schwächste Rolle: liest nur die offene Zone A

PROFILE = {"fixture": "Übungsregister", "research": "Forschungsregister"}
_SEITE = 500


def registerordner(profile="fixture", home=None) -> Path:
    """Der Registerordner: ausdrücklicher Ordner (--home), sonst MNEMOSYNE_HOME, sonst das gemeinsame Register."""
    return storage.home(profile, home)


def _name(profile):
    return PROFILE.get(profile, "anderes Register")


def _leser(ordner):
    return Registry(ordner, Actor(READER, "assistant"))


def _seiten(suche):
    """Alle Treffer einer Suche. Mnemosyne liefert höchstens 500 je Abruf."""
    zeilen, versatz = [], 0
    while True:
        seite = suche(limit=_SEITE, offset=versatz)
        zeilen.extend(seite)
        if len(seite) < _SEITE:
            return zeilen
        versatz += _SEITE


def _projekt(ordner):
    """Das Prometheus-Projekt eines vorhandenen Registers, sonst None. Liest nur."""
    leser = _leser(ordner)
    for zeile in _seiten(lambda **seite: leser.search(kind="project", text=PROJECT_TITLE, **seite)):
        if zeile["title"] == PROJECT_TITLE and zeile["owner"] == OPERATOR:
            return zeile
    return None


def _eigene(ordner, projekt):
    """Die neueste Fassung jedes Eintrags, den Prometheus im Projekt angelegt hat. Liest nur."""
    leser = _leser(ordner)
    zeilen = _seiten(lambda **seite: leser.search(projekt["id"], kind="publication", **seite))
    return [zeile for zeile in zeilen if zeile["owner"] == ADAPTER and zeile["body"].get("schema") == karten.SCHEMA]


def _karten(ordner, projekt):
    """Die neueste Fassung jeder Karte des Projekts, nach Kennung sortiert. Liest nur.

    Als Karte zählt nur, was Prometheus selbst geschrieben hat: Solche Einträge sind immer geprüfte Karten. Hat
    jemand anderes eine Fassung angehängt, fehlt die Karte hier, und "aufnehmen" lehnt in diesem Register ab.
    """
    return sorted((zeile for zeile in _eigene(ordner, projekt) if zeile["author"] == ADAPTER),
                  key=lambda zeile: str(zeile["body"].get("id", "")))


def _aufgeloest(pfad):
    try:
        return Path(pfad).resolve()
    except RuntimeError as fehler:                           # Python 3.11 und 3.12: Verknüpfung im Kreis
        raise ResearchError("invalid_input", f"{pfad} lässt sich nicht auflösen ({fehler}). "
                                             "Es wurde nichts geschrieben.") from None


def _selber_artikel(alt, neu):
    """Zwei Karten meinen denselben Artikel: Haben beide eine DOI, entscheidet sie allein, sonst der Link."""
    if "doi" in alt and "doi" in neu:
        return alt["doi"] == neu["doi"]
    return alt.get("locator") == neu["locator"] or ("url" in neu and alt.get("url") == neu["url"])


def _ergebnis(status, ordner, profile, projekt, zeile):
    return {"status": status, "register": str(ordner), "profile": profile, "project_ref": reference(projekt),
            "publication_ref": reference(zeile), "id": zeile["body"]["id"], "version": zeile["version"],
            "claims": karten.zusammenfassung(zeile["body"])}


def aufnehmen(karte, *, profile="fixture", home=None) -> dict:
    """Eine Karte prüfen und speichern. Status "created", "versioned" oder "unchanged".

    profile "fixture" ist das Übungsregister, "research" das dauerhafte Forschungsregister. home ist ein
    ausdrücklich genannter Ordner (--home). Jede Ablehnung schreibt nichts.
    """
    karten.verlange_gueltig(karte)
    require(profile in PROFILE, "Unbekanntes Betriebsprofil.")
    kennung, fassung = karte["id"], karte["version"]
    ordner = registerordner(profile, home)
    forschung = profile == "research"
    if karte["synthetic"]:
        require(not forschung, "Eine erfundene Übungskarte gehört nicht ins Forschungsregister. "
                               "Es wurde nichts geschrieben.")
    else:
        gemeinsam = _aufgeloest(storage.RUNTIME / storage.HOMES["fixture"])
        require(forschung or (home is not None and _aufgeloest(ordner) != gemeinsam),
                "Eine echte Karte kommt nicht ins gemeinsame Übungsregister, dort liegen nur erfundene "
                "Übungskarten. Prüfen: \"check DATEI\". Ausprobieren: \"add DATEI --home ORDNER\" (ORDNER = ein "
                "leerer Wegwerf-Ordner). Dauerhaft speichern: \"add DATEI --forschung\". Es wurde nichts geschrieben.")
        require(not forschung or any(b["review_status"] != "draft" for b in karte["claims"]),
                "Ins Forschungsregister kommt eine Karte erst, wenn mindestens eine Behauptung von einem Menschen "
                "geprüft ist (review_status \"verified\" oder \"rejected\"). Reine Entwürfe bleiben Dateien, die "
                "\"check\" prüft. Es wurde nichts geschrieben.")
    anderes = "fixture" if forschung else "research"
    require(_aufgeloest(ordner) != _aufgeloest(storage.RUNTIME / storage.HOMES[anderes]),
            f"{ordner} ist der feste Platz für das {_name(anderes)}. Für ein {_name(profile)} bitte einen anderen "
            "Ordner nennen. Es wurde nichts geschrieben.")
    vorhanden = Store(ordner).existing_profile()
    require(vorhanden in (None, profile),
            f"In {ordner} liegt ein {_name(vorhanden)}, diese Karte gehört in ein {_name(profile)}. "
            "Es wurde nichts geschrieben.", "version_conflict")

    # Ab hier wird nur gelesen, bis feststeht, dass die Karte angenommen wird.
    titel, body = karten.teile(karte)
    auftrag = identifier(f"prometheus.karte.{kennung}.v{fassung}")
    inhalt = canonical([titel, body])        # was Mnemosyne nicht speichern könnte, scheitert vor jedem Schreiben
    projekt = _projekt(ordner) if vorhanden else None
    stand = _karten(ordner, projekt) if projekt else []
    require(not projekt or len(stand) == len(_eigene(ordner, projekt)),
            "In diesem Register hat jemand anderes als Prometheus eine Karte geändert. Bitte zuerst klären, was "
            "dort passiert ist. Es wurde nichts geschrieben.", "integrity_error")
    gleiche = [zeile for zeile in stand if zeile["body"].get("id") == kennung]
    require(len(gleiche) <= 1, f"{kennung} ist in diesem Register mehrfach vorhanden.", "integrity_error")
    letzte = gleiche[0] if gleiche else None
    hier = f"im {_name(profile)}" if forschung or karte["synthetic"] else "in diesem Probeordner"
    if letzte is None:
        require(fassung == 1, f"Von {kennung} ist {hier} noch nichts gespeichert, die erste Fassung muss "
                              "\"version\": 1 haben (ohne \"change_note\"). Es wurde nichts geschrieben.")
    elif fassung <= letzte["version"]:
        alt = letzte if fassung == letzte["version"] else _leser(ordner).get(letzte["id"], fassung, "publication")
        if canonical([alt["title"], alt["body"]]) == inhalt:
            return _ergebnis("unchanged", ordner, profile, projekt, alt)
        if forschung or karte["synthetic"]:
            rat = (f"Für eine Berichtigung \"version\": {letzte['version'] + 1} setzen und in \"change_note\" kurz "
                   "sagen, was sich geändert hat.")
        else:
            rat = ("Zum Ausprobieren einen neuen leeren --home-Ordner nehmen oder diesen Probeordner löschen. "
                   "\"version\" nur erhöhen, wenn die Karte schon im Forschungsregister steht.")
        raise ResearchError("version_conflict", f"Fassung {fassung} von {kennung} ist {hier} schon mit anderem "
                            f"Inhalt gespeichert. Gespeichertes wird nie überschrieben. {rat} "
                            "Es wurde nichts geschrieben.")
    else:
        require(fassung == letzte["version"] + 1,
                f"Von {kennung} ist {hier} Fassung {letzte['version']} gespeichert. Die nächste Fassung ist "
                f"{letzte['version'] + 1}, nicht {fassung}. Es wurde nichts geschrieben.")
        neue = {behauptung["id"] for behauptung in karte["claims"]}
        fehlen = [b["id"] for b in letzte["body"].get("claims", ()) if b.get("id") not in neue]
        require(not fehlen, "In einer neuen Fassung darf keine Behauptung verschwinden (es fehlt: "
                            f"{', '.join(fehlen)}). Eine überholte Behauptung bleibt stehen und bekommt "
                            "review_status \"rejected\". Es wurde nichts geschrieben.")
    doppelt = [zeile["body"] for zeile in stand
               if zeile["body"].get("id") != kennung and _selber_artikel(zeile["body"], body)]
    gleich = body["locator"] if any(alt.get("locator") == body["locator"] for alt in doppelt) else body.get("url")
    require(not doppelt, f"Derselbe Artikel ({gleich}) ist hier schon als {', '.join(alt['id'] for alt in doppelt)} "
                         "gespeichert. Es wurde nichts geschrieben.", "version_conflict")

    # Die Karte wird angenommen. Erst jetzt entsteht, was noch fehlt: Register, Projekt, Eintrag.
    if vorhanden is None:
        Registry(ordner, Actor(OPERATOR, "operator")).initialize(profile)
    if projekt is None:
        projekt = Registry(ordner, Actor(OPERATOR, "operator")).project(PROJECT_TITLE, request_id=PROJECT_REQUEST)
    schreiber = Registry(ordner, Actor(ADAPTER, "adapter", frozenset({projekt["id"]})))
    zeile = schreiber.define(projekt["id"], "publication", titel, body, prior=reference(letzte) if letzte else None,
                             request_id=auftrag)
    return _ergebnis("versioned" if letzte else "created", ordner, profile, projekt, zeile)


def liste(*, profile="fixture", home=None) -> dict:
    """Alle gespeicherten Karten (neueste Fassung), nach Kennung sortiert. Liest nur und legt nichts an.

    "zustand" ist "ok", "fehlt" (kein Register) oder "anderes_profil" (dort liegt ein Register der anderen Art).
    """
    ordner = registerordner(profile, home)
    vorhanden = Store(ordner).existing_profile()
    zustand = "fehlt" if vorhanden is None else "ok" if vorhanden == profile else "anderes_profil"
    projekt = _projekt(ordner) if zustand == "ok" else None
    return {"register": str(ordner), "profile": profile, "zustand": zustand, "liegt": vorhanden,
            "karten": _karten(ordner, projekt) if projekt else []}


def zeige(kennung, version=None, *, profile="fixture", home=None) -> dict:
    """Der gespeicherte Eintrag einer Karte, neueste oder genannte Fassung. Liest nur."""
    stand = liste(profile=profile, home=home)
    require(stand["zustand"] != "anderes_profil",
            f"In {stand['register']} liegt ein {_name(stand['liegt'])}, kein {_name(profile)}.", "version_conflict")
    treffer = [zeile for zeile in stand["karten"] if zeile["body"].get("id") == kennung]
    rat = (" Echte Karten liegen im Forschungsregister: --forschung anhängen."
           if profile == "fixture" and str(kennung).startswith("PRO-PUB-")
           and registerordner("research", home) != Path(stand["register"]) else "")
    require(treffer, f"{kennung} ist im {_name(profile)} ({stand['register']}) nicht gespeichert.{rat}", "not_found")
    zeile, neueste = treffer[0], treffer[0]["version"]
    if version is not None and (type(version) is not int or version != neueste):
        require(type(version) is int and 1 <= version < neueste,
                f"Von {kennung} gibt es hier " + ("nur Fassung 1." if neueste == 1 else f"die Fassungen 1 bis {neueste}."),
                "not_found")
        zeile = _leser(stand["register"]).get(zeile["id"], version, "publication")
    return {**zeile, "latest_version": neueste}


def status(*, profile="fixture", home=None) -> dict:
    """Kurzer Bestand für die Ökosystem-Prüfung. Liest nur und legt nichts an."""
    stand = liste(profile=profile, home=home)
    zahlen = [karten.zusammenfassung(zeile["body"]) for zeile in stand["karten"]]
    return {"zustand": stand["zustand"], "register": stand["register"], "karten": len(zahlen),
            "behauptungen": sum(zahl["claims"] for zahl in zahlen),
            "bestaetigt": sum(zahl["verified"] for zahl in zahlen)}
