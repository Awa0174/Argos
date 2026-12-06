from __future__ import annotations

import base64
import hmac
import json
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .api import dispatch
from .core import Actor, ResearchError, canonical, identifier, require, sha256
from .intelligence import Intelligence
from .registry import Registry

MAX_BODY = 2 * 1024 * 1024
STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/app.css": ("app.css", "text/css; charset=utf-8")}
ERROR_CODES = {"not_found": 404, "forbidden": 403, "version_conflict": 409, "invalid_transition": 409,
               "unavailable": 503, "missing_artifact": 409, "integrity_error": 409}


def read_session_policy(path):
    """Operator-managed JSON list. Store high-entropy token SHA-256 digests, never plaintext."""
    rows = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    require(isinstance(rows, list), "Dienstrollen müssen als Liste vorliegen.")
    actors = {}
    names = set()
    for row in rows:
        projects = frozenset(row["projects"]) if row.get("projects") is not None else None
        principal = Actor(row["name"], row["role"], projects)
        key = row["token_sha256"]
        require(isinstance(key, str) and re.fullmatch(r"[a-f0-9]{64}", key)
                and key not in actors and principal.name not in names and principal.name != "dashboard.reader",
                "Ungültige oder doppelte Dienstidentität.")
        actors[key] = principal
        names.add(principal.name)
    return actors


def build_server(home, port, password, *, projects=None, actors=None):
    require(isinstance(password, str) and len(password) >= 12, "Dashboard-Passwort braucht mindestens 12 Zeichen.")
    reader = Actor("dashboard.reader", "researcher", frozenset(projects) if projects is not None else None)
    browser_key = base64.b64encode(f"mnemosyne:{password}".encode()).decode()
    command_actors = actors or {}
    assets = Path(__file__).with_name("dashboard")

    class Handler(BaseHTTPRequestHandler):
        timeout = 10
        server_version = "Mnemosyne"

        def log_message(self, *_):
            pass

        def reply(self, status, data, media="application/json; charset=utf-8", *, challenge=False):
            self.send_response(status)
            self.send_header("Content-Type", media)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; script-src 'self'; style-src 'self'; frame-ancestors 'none'; "
                             "object-src 'none'; base-uri 'none'; form-action 'self'")
            if challenge:
                self.send_header("WWW-Authenticate", 'Basic realm="Mnemosyne", charset="UTF-8"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def json(self, status, value, *, challenge=False):
            self.reply(status, canonical(value), challenge=challenge)

        def principal(self):
            scheme, _, secret = self.headers.get("Authorization", "").partition(" ")
            if scheme.casefold() == "basic" and hmac.compare_digest(secret.encode(), browser_key.encode()):
                return reader
            if scheme.casefold() == "bearer" and len(secret) <= 256:
                return command_actors.get(sha256(secret.encode()))
            return None

        def authorize(self, *, write=False):
            allowed = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
            if self.headers.get("Host", "").casefold() not in allowed:
                self.json(403, {"error": "forbidden"})
                return None
            actor = self.principal()
            if not actor:
                self.json(401, {"error": "authentication_required"}, challenge=not write)
                return None
            if write and actor == reader:
                self.json(403, {"error": "forbidden"})
                return None
            return Registry(home, actor)

        def execute(self, fn):
            try:
                return self.json(200, fn())
            except ResearchError as error:
                return self.json(ERROR_CODES.get(error.code, 400), {"error": error.code, "message": str(error)})
            except (TypeError, ValueError, UnicodeError, KeyError):
                return self.json(400, {"error": "invalid_input"})
            except (OSError, sqlite3.Error):
                return self.json(503, {"error": "unavailable"})

        def do_GET(self):
            registry = self.authorize()
            if not registry:
                return
            address = urlsplit(self.path)
            if address.path in STATIC:
                name, media = STATIC[address.path]
                return self.reply(200, (assets / name).read_bytes(), media)
            self.execute(lambda: self.query(registry, address))

        @staticmethod
        def query(registry, address):
            params = {name: values[0] for name, values in parse_qs(address.query, max_num_fields=20).items()}
            route = address.path.strip("/").split("/")
            if route == ["v1", "search"]:
                return registry.search(params.get("project"), text=params.get("q", ""), kind=params.get("kind"),
                                       outcome=params.get("outcome"), after=params.get("after"), before=params.get("before"),
                                       limit=int(params.get("limit", 60)), offset=int(params.get("offset", 0)))
            if route[:2] == ["v1", "records"] and len(route) == 3:
                return registry.get(route[2], int(params["version"]) if "version" in params else None)
            if route[:2] == ["v1", "graph"] and len(route) == 3:
                return dispatch(registry, "graph", {"object_id": identifier(route[2]), "depth": int(params.get("depth", 2))})
            if route[:2] == ["v1", "meta"] and len(route) == 3:
                return dispatch(registry, "analyze_meta_study", {"study_id": identifier(route[2])})
            if route[:2] == ["v1", "runs"] and len(route) == 4:
                run_id, view = identifier(route[2]), route[3]
                if view == "series":
                    return Intelligence(registry).series(run_id)
                if view == "manifest":
                    record = registry.get(run_id, kind="run")
                    ref = record["body"].get("artifacts", {}).get("manifest")
                    require(ref, "Lauf enthält kein freigegebenes Manifest.", "not_found")
                    return json.loads(registry.artifact_bytes(ref["id"]))
            if len(route) == 3 and route[0] == "v1" and route[1] in {"coverage", "priorities", "contradictions"}:
                return dispatch(registry, route[1], {"project": identifier(route[2])})
            if route == ["v1", "assistant"]:
                return Intelligence(registry).assistant(identifier(params.get("project")), params.get("q", ""))
            raise ResearchError("not_found", "Endpunkt nicht gefunden.")

        def do_POST(self):
            registry = self.authorize(write=True)
            if not registry:
                return

            def invoke():
                match = re.fullmatch(r"/v1/commands/([a-z_]+)", urlsplit(self.path).path)
                require(match, "Endpunkt nicht gefunden.", "not_found")
                require(self.headers.get_content_type() == "application/json", "JSON-Befehl erforderlich.")
                length = int(self.headers.get("Content-Length", "0"))
                require(0 < length <= MAX_BODY, "Befehl ist leer oder zu groß.")
                return dispatch(registry, match[1], json.loads(self.rfile.read(length)))

            self.execute(invoke)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
