"""Kaseka, locally.

    python3 app.py            # http://127.0.0.1:8080

Serves the judge page, the case page, the intake form and the two JSON endpoints.
Standard library only, one process, no build step. Nothing here needs a Sprite or a
model, which is the point: the case runs on templates when the compute is gone.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
from http.cookies import CookieError, SimpleCookie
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

# -- the routes that create work, and their guard --------------------------
NEW_CASE_PER_HOUR = 3    # new cases from one address, in an hour
WRITE_PER_HOUR = 20      # any mutating request from one address, in an hour
NEW_CASE_TOTAL = 25      # every case this app will ever create

# The counter and the signing key live outside the tree, so a redeploy that
# replaces the code hands nobody a fresh allowance and signs nobody out.
STATE_DIR = os.environ.get("KASEKA_STATE_DIR") or os.path.join(os.path.dirname(ROOT), ".kaseka-state")
GUARD_FILE = os.path.join(STATE_DIR, "case_guard.json")
SECRET_FILE = os.path.join(STATE_DIR, "cookie.key")
GUARD_LOCK = threading.Lock()
COOKIE_MAX_AGE = 86400


def state_dir():
    os.makedirs(STATE_DIR, exist_ok=True)
    return STATE_DIR


def cookie_secret():
    """One signing key per install, created once, readable only by its owner."""
    state_dir()
    try:
        handle = os.open(SECRET_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        with open(SECRET_FILE, encoding="utf-8") as existing:
            return existing.read().strip()
    with os.fdopen(handle, "w", encoding="utf-8") as fresh:
        secret = secrets.token_hex(32)
        fresh.write(secret)
    return secret


def case_signature(case_id):
    return hmac.new(cookie_secret().encode("utf-8"), case_id.encode("utf-8"), hashlib.sha256).hexdigest()


def case_cookie(case_id):
    return "kaseka_%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Lax" % (
        case_id, case_signature(case_id), COOKIE_MAX_AGE)


def owns_case(handler, case_id):
    """A mutating request must carry the cookie this app set when it made the case."""
    jar = SimpleCookie()
    try:
        jar.load(handler.headers.get("Cookie") or "")
    except CookieError:
        return False
    morsel = jar.get("kaseka_%s" % case_id)
    if morsel is None:
        return False
    return hmac.compare_digest(morsel.value, case_signature(case_id))


def static_file(path):
    """The file inside site/ that this request names, or None. Never a path outside site/."""
    root = os.path.realpath(SITE)
    full = os.path.realpath(os.path.join(root, os.path.normpath(path).lstrip("/")))
    try:
        if os.path.commonpath([root, full]) != root:
            return None
    except ValueError:
        return None
    return full if os.path.isfile(full) else None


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
    state_dir()
    temp = GUARD_FILE + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
    os.replace(temp, GUARD_FILE)


def client_ip(handler):
    """Fly's own header first: the rightmost forwarded hop is the proxy, not the caller."""
    fly = (handler.headers.get("Fly-Client-IP") or "").strip()
    if fly:
        return fly
    forwarded = handler.headers.get("X-Forwarded-For") or ""
    hops = [hop.strip() for hop in forwarded.split(",") if hop.strip()]
    return hops[-1] if hops else handler.client_address[0]


def guard_reserve(handler, kind):
    """(allowed, message). Check, reserve and count under one lock, so a burst cannot slip through."""
    now = time.time()
    with GUARD_LOCK:
        data = guard_read()
        if kind == "case" and data["total"] >= NEW_CASE_TOTAL:
            return False, "This demo has created all %d cases it will create. Nothing more will be filed." % NEW_CASE_TOTAL
        ip = client_ip(handler)
        bucket = data["ips"].setdefault(ip, {})
        recent = [t for t in bucket.get(kind, []) if isinstance(t, (int, float)) and now - t < 3600]
        limit = NEW_CASE_PER_HOUR if kind == "case" else WRITE_PER_HOUR
        if len(recent) >= limit:
            if kind == "case":
                return False, "Too many new cases from this address. Try again in an hour."
            return False, "Too many changes from this address. Try again in an hour."
        recent.append(now)
        bucket[kind] = recent
        data["ips"] = {k: {kk: vv for kk, vv in v.items() if any(now - t < 3600 for t in vv)}
                       for k, v in data["ips"].items()}
        if kind == "case":
            data["total"] = data["total"] + 1
        guard_write(data)
        return True, ""


def guard_release(handler, kind):
    """Give the slot back when the work never happened."""
    with GUARD_LOCK:
        data = guard_read()
        bucket = data["ips"].get(client_ip(handler)) or {}
        recent = bucket.get(kind) or []
        if recent:
            bucket[kind] = recent[:-1]
        if kind == "case" and data["total"] > 0:
            data["total"] = data["total"] - 1
        guard_write(data)


def open_store(root=LIVE_ROOT):
    """KASEKA_STORE=box swaps the backend. Nothing else in the app changes."""
    if os.environ.get("KASEKA_STORE") == "box":
        return store.BoxStore()
    return store.LocalStore(root)


def find_case(case_id):
    # a case id is a name, not a path: anything else is refused before it reaches the store
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", case_id or ""):
        return None, None, False
    if os.environ.get("KASEKA_STORE") == "box":
        box = store.BoxStore()
        record = box.read_state(case_id)
        return (box, record, False) if record else (None, None, False)
    for root in (LIVE_ROOT, SAMPLE_ROOT):
        st = store.LocalStore(root)
        record = st.read_state(case_id)
        if record:
            return st, record, os.path.realpath(root) == os.path.realpath(SAMPLE_ROOT)
    return None, None, False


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

    def redirect(self, location, cookie=None):
        self.send_response(303)
        self.send_header("Location", location)
        if cookie:
            self.send_header("Set-Cookie", cookie)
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
        full = static_file(path)
        if not full:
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
            st, record, _sample = find_case(case_id)
            if not record:
                return self.send(404, "no such case", "text/plain")
            message = (query.get("message") or [None])[0]
            try:
                return self.send(200, views.case_page(record, st, message=message))
            except boxclient.ReconnectRequired:
                return self.send(200, views.case_page(record, st, message="Box needs a reconnect. The grant has lapsed, and the case is safe in the folder until it is restored."))
        if path == "/api/evidence":
            case_id = (query.get("case") or [SAMPLE_CASE])[0]
            st, record, _sample = find_case(case_id)
            if not record:
                return self.json(404, {"error": "no such case"})
            return self.json(200, engine.evidence_api(record, st))
        if path == "/api/health":
            state, sprite, _note = engine.runtime_state()
            try:
                kind = open_store().kind
            except Exception:  # noqa: BLE001 - a broken backend is a fact to report, not a crash
                kind = "unavailable"
            return self.json(200, {
                "ok": True,
                "sprite": sprite or None,
                "sprite_state": state,
                "store": kind,
            })
        return self.send(404, "not found", "text/plain")

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/new":
            allowed, message = guard_reserve(self, "case")
            if not allowed:
                return self.send(429, message, "text/plain; charset=utf-8")
            fields = self.body_fields()
            result = intake.run(fields, open_store(), label="live")
            if not result["ok"]:
                guard_release(self, "case")
                return self.send(200, views.new_case_page(message=f"{result['code']}: {result['message']}"))
            case_id = result["case"]["case_id"]
            return self.redirect("/case/%s" % case_id, cookie=case_cookie(case_id))

        if path.startswith("/case/") and path.endswith("/run"):
            case_id = path[len("/case/"):-len("/run")]
            st, record, sample = find_case(case_id)
            if not record:
                return self.send(404, "no such case", "text/plain")
            if sample:
                return self.send(403, "the worked sample is read-only. Start your own case at /new.", "text/plain; charset=utf-8")
            if not owns_case(self, case_id):
                return self.send(403, "this case was started in another browser. Start your own at /new.", "text/plain; charset=utf-8")
            allowed, message = guard_reserve(self, "write")
            if not allowed:
                return self.send(429, message, "text/plain; charset=utf-8")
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
            st, record, sample = find_case(case_id)
            if not record:
                return self.send(404, "no such case", "text/plain")
            if sample:
                return self.send(403, "the worked sample is read-only. Start your own case at /new.", "text/plain; charset=utf-8")
            if not owns_case(self, case_id):
                return self.send(403, "this case was started in another browser. Start your own at /new.", "text/plain; charset=utf-8")
            allowed, message = guard_reserve(self, "write")
            if not allowed:
                return self.send(429, message, "text/plain; charset=utf-8")
            fields = self.body_fields()
            slot = fields.get("slot")
            text = fields.get("text") or ""
            if slot and text.strip():
                engine.add_evidence_and_rebind(record, st, slot, fields.get("label") or slot, text)
            return self.redirect(f"/case/{case_id}?message=evidence added for {slot}")

        if path == "/api/attack":
            payload = self.json_body()
            case_id = payload.get("case") or SAMPLE_CASE
            st, record, _sample = find_case(case_id)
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
