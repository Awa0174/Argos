from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .common import ROOT, json_bytes, utc_now, wire_time
from .operations import state


FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/dashboard.js": ("dashboard.js", "text/javascript; charset=utf-8"),
}


def dashboard_server(db, port: int = 8765) -> ThreadingHTTPServer:
    assets = {url: ((ROOT / "dashboard" / name).read_bytes(), media) for url, (name, media) in FILES.items()}

    class DashboardRequest(BaseHTTPRequestHandler):
        def _respond(self, status: int, payload: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'")
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            active_port = self.server.server_port
            if self.headers.get("Host", "").lower() not in {f"127.0.0.1:{active_port}", f"localhost:{active_port}"}:
                self._respond(400, b"Invalid host", "text/plain; charset=utf-8")
                return
            if self.path == "/api/state":
                try:
                    payload = state(db)
                except Exception:
                    payload = {"generated_at": wire_time(utc_now()), "demo": db.settings.demo, "health": {"db": False}}
                self._respond(200, json_bytes(payload), "application/json; charset=utf-8")
            elif self.path in assets:
                self._respond(200, *assets[self.path])
            else:
                self._respond(404, b"Not found", "text/plain; charset=utf-8")

        def log_message(self, format, *args):
            return

    return ThreadingHTTPServer(("127.0.0.1", port), DashboardRequest)
