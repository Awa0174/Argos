"""Spiegelt versiegelte Aegis-Belege in das gemeinsame Mnemosyne-Register.

Das eigene Aegis-Register bleibt massgeblich: Aegis entscheidet weiter allein aus seiner SQLite-Datei. Der Spiegel
macht die Belege nur dort sichtbar, wo auch Laeufe, Studien und Befunde der anderen Module liegen. Er ist beliebig
oft wiederholbar (ein Beleg wird hoechstens einmal uebernommen) und aendert im Aegis-Register nichts. Die Datei
liegt bei Mnemosyne und nicht im Ordner Aegis, damit sie den Fingerabdruck der Aegis-Pruefmaschine nicht veraendert.
"""

from .core import Actor, require
from .integration import external
from .registry import Registry
from .storage import home as register_home

SOURCE = "Aegis"
PROJECT_REQUEST = "aegis.mirror.project.v1"
# Belege, die Ergebnisse aus geschuetzten Daten oder Entscheidungen tragen, liegen im Pruefer-Bereich C.
# Forschende Rollen von Mnemosyne sehen nur A und B und koennen damit nicht am Holdout nachjustieren.
PROTECTED = ("holdout_authorization", "holdout", "enrollment", "prospective", "approval", "suspension", "monitor")
OPEN = ("protocol", "request", "development", "laboratory", "extension", "legacy")
KINDS = OPEN + PROTECTED


def _research(home, profile):
    return Registry(register_home(profile, home), Actor("aegis.mirror", "operator"))


def _aegis(source):
    from Aegis.registry import Registry as AegisRegistry

    return source if isinstance(source, AegisRegistry) else AegisRegistry(source)


def _key(kind, name, sha):
    return f"{kind}:{name}:{sha}"


def _records(aegis):
    return [(kind, name, record) for kind in KINDS for name, record in aegis.list(kind)]


NAMES = {"fixture": "Uebungsregister", "research": "Forschungsregister"}


def mirror(aegis, home=None, *, profile="fixture"):
    """Uebernimmt alle noch fehlenden Aegis-Belege. Liefert, wie viele neu sind und wie viele schon da waren.
    profile sagt, wohin die Belege gehoeren: Uebungsbelege ins Uebungsregister, echte ins Forschungsregister.
    Liegt am Ziel schon ein Register der anderen Art, wird nichts geschrieben (Eintraege sind nicht loeschbar)."""
    aegis = _aegis(aegis)
    require(aegis.path.is_file(), "Aegis-Register fehlt. Es gibt noch nichts zu spiegeln.", "unavailable")
    records = _records(aegis)
    research = _research(home, profile)
    existing = research.store.existing_profile()
    require(existing in (None, profile), (
        f"Diese Aegis-Belege gehoeren in ein {NAMES[profile]}, in {research.store.root} liegt aber ein "
        f"{NAMES.get(existing, existing)}. Es wurde nichts geschrieben. Bitte --home und MNEMOSYNE_HOME pruefen. "
        "Ohne --db meint der Befehl das echte Aegis-Register und das Forschungsregister, mit --db eine "
        "Uebungsdatei und das Uebungsregister, --forschung erzwingt das Forschungsregister."), "version_conflict")
    research.initialize(profile)
    project = research.project("Aegis · Prüfbelege", program="Spiegel der versiegelten Belege aus dem Aegis-Register",
                               request_id=PROJECT_REQUEST)["id"]
    known = _mirrored(research, project)
    added = 0
    for kind, name, record in records:
        key = _key(kind, name, record["sha256"])
        if key in known:
            continue
        external(research, project, SOURCE, key, record["sha256"], "module_record", f"Aegis · {kind} · {name}"[:240],
                 {"namespace": "aegis", "record": {"contract_version": 1, "record_type": kind, "id": name,
                                                   "created_at": record["created_at"], "body": record["body"]}},
                 zone="C" if kind in PROTECTED else "B")
        added += 1
    return {"register": str(research.store.root), "profile": profile, "project": project, "records": len(records),
            "added": added, "already_mirrored": len(records) - added}


def _mirrored(research, project):
    with research.store.connect() as db:
        return {row["external_key"] for row in db.execute(
            "SELECT external_key FROM aliases WHERE project=? AND source=?", (project, SOURCE))}


def status(aegis, home=None, *, profile="fixture"):
    """Zaehlt, wie viele Aegis-Belege im Mnemosyne-Register noch fehlen. Schreibt nichts."""
    aegis = _aegis(aegis)
    if not aegis.path.is_file():
        return {"aegis_register": "fehlt", "records": 0, "missing": 0}
    records = _records(aegis)
    research = _research(home, profile)
    if not research.store.file.is_file():
        return {"aegis_register": "vorhanden", "mnemosyne_register": "fehlt", "records": len(records),
                "missing": len(records)}
    with research.store.connect() as db:
        project = db.execute("SELECT json_extract(result, '$.id') FROM commands WHERE actor=? AND request_id=?",
                             ("aegis.mirror", PROJECT_REQUEST)).fetchone()
    known = _mirrored(research, project[0]) if project else set()
    missing = [f"{kind}/{name}" for kind, name, record in records if _key(kind, name, record["sha256"]) not in known]
    return {"aegis_register": "vorhanden", "mnemosyne_register": "vorhanden",
            "mnemosyne_profile": research.store.existing_profile(), "records": len(records),
            "missing": len(missing), "missing_records": missing[:20]}
