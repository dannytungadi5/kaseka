"""Kaseka, locally.

    python3 app.py            # http://127.0.0.1:8080

Serves the judge page, the case page, the intake form and the two JSON endpoints.
Standard library only, one process, no build step. Nothing here needs a Sprite or a
model, which is the point: the case runs on templates when the compute is gone.
"""
import json
import os
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kaseka import case as case_mod  # noqa: E402
from kaseka import boxclient  # noqa: E402
from kaseka import engine, gate, intake, rail, store, views  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(ROOT, "site")
LIVE_ROOT = os.path.join(ROOT, "runtime")
SAMPLE_ROOT = os.path.join(ROOT, "runtime", "fixture")
SAMPLE_CASE = "ksk-sample-001"

# -- the one route that creates work, and its guard ------------------------
NEW_CASE_PER_HOUR = 3   # one address, one hour
NEW_CASE_TOTAL = 25     # every case this app will ever create
GUARD_FILE = os.path.join(LIVE_ROOT, "case_guard.json")


def guard_read():
    try:
        with open(GUARD_FILE, encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data, dict) and isinstance(data.get("ips"), dict):
            data["total"] = int(data.get("total") or 0)
            return data
    except (OSError, ValueError):
        pass
    return {"total": 0, "ips": {}}


def guard_write(data):
    os.makedirs(LIVE_ROOT, exist_ok=True)
    temp = GUARD_FILE + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
    os.replace(temp, GUARD_FILE)


def client_ip(handler):
    """The address the Sprite's proxy saw, not one the caller put in front of it."""
    forwarded = handler.headers.get("X-Forwarded-For") or ""
    hops = [hop.strip() for hop in forwarded.split(",") if hop.strip()]
    return hops[-1] if hops else handler.client_address[0]


def new_case_guard(handler):
    """(allowed, message). The attempt is counted, so a bad paste is not free either."""
    now = time.time()
    data = guard_read()
    if data["total"] >= NEW_CASE_TOTAL:
        return False, "This demo has created all %d cases it will create. Nothing more will be filed." % NEW_CASE_TOTAL
    ip = client_ip(handler)
    recent = [t for t in data["ips"].get(ip, []) if isinstance(t, (int, float)) and now - t < 3600]
    if len(recent) >= NEW_CASE_PER_HOUR:
        return False, "Too many new cases from this address. Try again in an hour."
    recent.append(now)
    data["ips"][ip] = recent
    data["ips"] = {k: v for k, v in data["ips"].items() if any(now - t < 3600 for t in v)}
    guard_write(data)
    return True, ""


def new_case_recorded():
    data = guard_read()
    data["total"] = data["total"] + 1
    guard_write(data)


def open_store(root=LIVE_ROOT):
    """KASEKA_STORE=box swaps the backend. Nothing else in the app changes."""
    if os.environ.get("KASEKA_STORE") == "box":
        return store.BoxStore()
    return store.LocalStore(root)


def find_case(case_id):
    # a case id is a name, not a path: anything else is refused before it reaches the store
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", case_id or ""):
        return None, None
    if os.environ.get("KASEKA_STORE") == "box":
        box = store.BoxStore()
        record = box.read_state(case_id)
        return (box, record) if record else (None, None)
    for root in (LIVE_ROOT, SAMPLE_ROOT):
        st = store.LocalStore(root)
        record = st.read_state(case_id)
        if record:
            return st, record
    return None, None


class Handler(BaseHTTPRequestHandler):
    server_version = "Kaseka/0.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    # -- helpers ---------------------------------------------------------
    def send(self, status, body, content_type="text/html; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def handle_one_request(self):
        """An unexpected error returns a clean 500, never a traceback on the wire."""
        try:
            super().handle_one_request()
        except Exception as error:  # noqa: BLE001 - the point is to catch everything
            try:
                self.json(500, {"error": "internal error", "kind": type(error).__name__})
            except Exception:
                pass

    def json(self, status, payload):
        self.send(status, json.dumps(payload, indent=2, ensure_ascii=False), "application/json; charset=utf-8")

    def redirect(self, location):
        self.send_response(303)
        self.send_header("Location", location)
        self.end_headers()

    MAX_BODY = 64 * 1024

    def _content_length(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            return 0
        return max(0, min(length, self.MAX_BODY))

    def body_fields(self):
        length = self._content_length()
        raw = self.rfile.read(length).decode("utf-8", "replace") if length else ""
        return {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}

    def json_body(self):
        length = self._content_length()
        raw = self.rfile.read(length).decode("utf-8", "replace") if length else "{}"
        try:
            parsed = json.loads(raw or "{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}
        return parsed if isinstance(parsed, dict) else {}

    def static(self, path):
        safe = os.path.normpath(path).lstrip("/")
        full = os.path.join(SITE, safe)
        if not full.startswith(SITE) or not os.path.isfile(full):
            return self.send(404, "not found", "text/plain")
        types = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".js": "application/javascript; charset=utf-8", ".json": "application/json",
                 ".svg": "image/svg+xml", ".png": "image/png",
                 ".woff2": "font/woff2", ".woff": "font/woff", ".ico": "image/x-icon"}
        with open(full, "rb") as handle:
            body = handle.read()
        self.send(200, body, types.get(os.path.splitext(full)[1], "application/octet-stream"))

    # -- routes ----------------------------------------------------------
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path in ("/", "/index.html"):
            return self.redirect("/site/index.html")
        if path.startswith("/site/"):
            return self.static(path[len("/site/"):])
        if path == "/new":
            return self.send(200, views.new_case_page())
        if path.startswith("/case/"):
            case_id = path[len("/case/"):]
            st, record = find_case(case_id)
            if not record:
                return self.send(404, "no such case", "text/plain")
            message = (query.get("message") or [None])[0]
            try:
                return self.send(200, views.case_page(record, st, message=message))
            except boxclient.ReconnectRequired:
                return self.send(200, views.case_page(record, st, message="Box needs a reconnect. The grant has lapsed, and the case is safe in the folder until it is restored."))
        if path == "/api/evidence":
            case_id = (query.get("case") or [SAMPLE_CASE])[0]
            st, record = find_case(case_id)
            if not record:
                return self.json(404, {"error": "no such case"})
            return self.json(200, engine.evidence_api(record, st))
        if path == "/api/health":
            name = os.environ.get("SPRITE_NAME") or ""
            on_sprite = bool(name or os.environ.get("SPRITE_ENV_SOCKET") or os.environ.get("FLY_COMPUTE_ID"))
            return self.json(200, {
                "ok": True,
                "sprite": name or None,
                "sprite_state": "running" if on_sprite else "local",
                "store": os.environ.get("KASEKA_STORE") or "local",
            })
        return self.send(404, "not found", "text/plain")

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/new":
            allowed, message = new_case_guard(self)
            if not allowed:
                return self.send(429, message, "text/plain; charset=utf-8")
            fields = self.body_fields()
            result = intake.run(fields, open_store(), label="live")
            if not result["ok"]:
                return self.send(200, views.new_case_page(message=f"{result['code']}: {result['message']}"))
            new_case_recorded()
            return self.redirect(f"/case/{result['case']['case_id']}")

        if path.startswith("/case/") and path.endswith("/run"):
            case_id = path[len("/case/"):-len("/run")]
            st, record = find_case(case_id)
            if not record:
                return self.send(404, "no such case", "text/plain")
            fields = self.body_fields()
            result = engine.run_rung(record, st, fields.get("rung") or None)
            if result["filed"]:
                note = f"filed {result['document']}"
            else:
                needs = ", ".join(n["want"] for n in result.get("needs", []))
                note = f"{result['reason']}: {', '.join(result.get('codes', []))}. Needs {needs}."
            return self.redirect(f"/case/{case_id}?message={note}")

        if path.startswith("/case/") and path.endswith("/evidence"):
            case_id = path[len("/case/"):-len("/evidence")]
            st, record = find_case(case_id)
            if not record:
                return self.send(404, "no such case", "text/plain")
            fields = self.body_fields()
            slot = fields.get("slot")
            text = fields.get("text") or ""
            if slot and text.strip():
                engine.add_evidence_and_rebind(record, st, slot, fields.get("label") or slot, text)
            return self.redirect(f"/case/{case_id}?message=evidence added for {slot}")

        if path == "/api/attack":
            payload = self.json_body()
            case_id = payload.get("case") or SAMPLE_CASE
            st, record = find_case(case_id)
            if not record:
                return self.json(404, {"error": "no such case"})
            text = payload.get("text")
            if not isinstance(text, str):
                return self.json(400, {"error": "text must be a string"})
            gate_payload = case_mod.gate_payload(record, rail.RUNG_BY_ID["01-notice"])
            return self.json(200, gate.attack(text, gate_payload))

        return self.send(404, "not found", "text/plain")


def main():
    port = int(os.environ.get("PORT") or (sys.argv[1] if len(sys.argv) > 1 else 8080))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"Kaseka on http://127.0.0.1:{port}")
    print(f"  judge page  http://127.0.0.1:{port}/site/index.html")
    print(f"  case page   http://127.0.0.1:{port}/case/{SAMPLE_CASE}")
    print(f"  new case    http://127.0.0.1:{port}/new")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
