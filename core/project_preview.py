"""Loopback-only preview server. Also copied into builds as standalone preview.py."""
from __future__ import annotations

import json
import secrets
import sqlite3
import threading
import webbrowser
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

MIME = {"index.html": "text/html", "style.css": "text/css", "app.js": "text/javascript"}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob:; font-src data:; media-src data: blob:; "
       "connect-src 'self'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'")


@contextmanager
def serve(folder: Path, *, testing=False):
    """Only serve the browser bundle. Tests always use a disposable database."""
    assets = {name: (folder / name).read_bytes() for name in MIME}
    db = sqlite3.connect(":memory:" if testing else folder / "state.sqlite3",
                         check_same_thread=False)
    lock = threading.Lock()
    prefix = "/" + secrets.token_urlsafe(18) + "/"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Avoid recording the private preview URL in access logs.

        def resource(self):
            path = urlsplit(self.path).path
            if self.headers.get("Host") != host or not path.startswith(prefix):
                return None
            return path[len(prefix):] or "index.html"

        def respond(self, body, mime="application/json", status=200):
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            key = self.resource()
            if key in assets:
                self.respond(assets[key], MIME[key])
            elif key == "api/state":
                with lock:
                    row = db.execute("SELECT value FROM state WHERE id=1").fetchone()
                self.respond(row[0].encode() if row else b"{}")
            else:
                self.respond(b"{}", status=404)

        def do_POST(self):
            if self.resource() != "api/state" or self.headers.get("Origin") != origin:
                return self.respond(b"{}", status=403)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 2_000_000:
                    raise ValueError
                data = json.loads(self.rfile.read(size).decode("utf-8"))
                if not isinstance(data, dict):
                    raise ValueError
                value = json.dumps(data, allow_nan=False)
            except (ValueError, RecursionError):
                return self.respond(b"{}", status=400)
            with lock, db:
                db.execute("INSERT OR REPLACE INTO state VALUES (1, ?)", (value,))
            self.respond(b'{"ok":true}')

    try:
        db.execute("CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY, value TEXT)")
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            host = f"127.0.0.1:{server.server_port}"
            origin = "http://" + host
            thread = threading.Thread(target=server.serve_forever, args=(.1,), daemon=True)
            thread.start()
            try:
                yield origin + prefix
            finally:
                server.shutdown()
                thread.join()
    finally:
        with lock:
            db.close()


if __name__ == "__main__":
    with serve(Path(__file__).resolve().parent) as address:
        print(f"Local preview at {address}\nPress Ctrl+C to stop.")
        webbrowser.open(address)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
