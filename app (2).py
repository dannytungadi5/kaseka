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
KEY_LOCK = threading.Lock()
COOKIE_MAX_AGE = 7776000  # 90 days: the length of the ladder, renewed on every case page visit
KEY_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def key_is_valid(secret):
    return bool(secret) and bool(KEY_PATTERN.match(secret))


def _read_secret():
    try:
        with open(SECRET_FILE, encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return ""


def state_dir():
    os.makedirs(STATE_DIR, exist_ok=True)
    return STATE_DIR


def cookie_secret():
    """One signing key per install, written whole to a private temp file and published atomically.

    A reader can never see a half-written key: the file only appears when it is
    complete, and a racing creator loses the link and reads the winner's key.
    A key that is already there but is not a key (empty, truncated, not hex) is
    never used to sign anything: it is replaced atomically, and only after a
    second look, so a valid key another process just wrote always wins.
    """
    state_dir()
    with KEY_LOCK:
        secret = _read_secret()
        if key_is_valid(secret):
            return secret
        temp = "%s.%s.tmp" % (SECRET_FILE, secrets.token_hex(6))
        handle = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as fresh:
                fresh.write(secrets.token_hex(32))
                fresh.flush()
                os.fsync(fresh.fileno())
            try:
                os.link(temp, SECRET_FILE)
            except FileExistsError:
                rival = _read_secret()
                if key_is_valid(rival):
                    return rival
                os.replace(temp, SECRET_FILE)  # a corrupt file, replaced whole
            secret = _read_secret()
            if not key_is_valid(secret):
                raise RuntimeError(
                    "the ownership key in %s is not a key, and it could not be replaced" % SECRET_FILE
                )
            return secret
        finally:
            try:
                os.unlink(temp)
            except OSError:
                pass


def case_signature(case_id):
    return hmac.new(cookie_secret().encode("utf-8"), case_id.encode("utf-8"), hashlib.sha256).hexdigest()


def case_cookie(case_id, secure=False):
    return "kaseka_%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Lax%s" % (
        case_id, case_signature(case_id), COOKIE_MAX_AGE, "; Secure" if secure else "")


def owns_case(handler, case_id):
    """A mutating request must carry the cookie this app set when it made the case.

    No key, no signature, no header: every one of those answers no. Fail closed.
    """
    jar = SimpleCookie()
    try:
        jar.load(handler.headers.get("Cookie") or "")
        signature = case_signature(case_id)
    except (CookieError, OSError, RuntimeError):
        return False
    morsel = jar.get("kaseka_%s" % case_id)
    if morsel is None:
        return False
    return hmac.compare_digest(morsel.value, signature)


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


def open_store(root=None):
    """KASEKA_STORE=box swaps the backend. Nothing else in the app changes."""
    if os.environ.get("KASEKA_STORE") == "box":
        return store.BoxStore()
    return store.LocalStore(root or LIVE_ROOT)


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
    def send(self, status, body, content_type="text/html; charset=utf-8", cookie=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def renew(self, case_id):
        """The owner's cookie, reissued. Only ever for a request that already proved it."""
        try:
            return case_cookie(case_id, secure=self.arrived_over_https())
        except (OSError, RuntimeError):
            return None

    def arrived_over_https(self):
        """Did this request reach the app through TLS? The proxy says so in a header."""
        for name in ("X-Forwarded-Proto", "Fly-Forwarded-Proto"):
            value = (self.headers.get(name) or "").split(",")[0].strip().lower()
            if value:
                return value == "https"
        return False

    def case_error(self, status, case_id, st, record, message, prefill=None):
        """The case page again, with the typed input kept and the retry verdict in the banner.

        It renders the folder's state, not the request's: a page must never show
        work as filed when the save behind it did not land.
        """
        stored = None
        try:
            _st, stored, _sample = find_case(case_id)
        except Exception:  # noqa: BLE001 - a store that cannot answer leaves only the message
            stored = None
        if stored is not None:
            try:
                body = views.case_page(stored, st, message=message, prefill=prefill)
                return self.send(status, body, "text/html; charset=utf-8", cookie=self.renew(case_id))
            except Exception:  # noqa: BLE001 - a broken store must still get a readable answer
                pass
        body = views.case_error_page(message, case_id)
        return self.send(status, body, "text/html; charset=utf-8", cookie=self.renew(case_id))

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
            cookie = self.renew(case_id) if owns_case(self, case_id) else None
            try:
                return self.send(200, views.case_page(record, st, message=message), cookie=cookie)
            except boxclient.ReconnectRequired:
                return self.send(200, views.case_page(record, st, message="Box needs a reconnect. The grant has lapsed, and the case is safe in the folder until it is restored."), cookie=cookie)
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
            # The reservation is given back exactly once, on every path that did not
            # save a case, and always before the answer is written. Once the case is
            # saved the slot is spent and nothing releases it.
            state = {"spent": False, "released": False}

            def give_back():
                if state["spent"] or state["released"]:
                    return
                state["released"] = True
                guard_release(self, "case")

            fields = {}
            try:
                fields = self.body_fields()
                result = intake.run(fields, open_store(), label="live")
                if not result["ok"]:
                    give_back()
                    return self.send(200, views.new_case_page(
                        message=f"{result['code']}: {result['message']}", prefill=fields))
                state["spent"] = True  # the case exists: the slot is spent
                case_id = result["case"]["case_id"]
                try:
                    cookie = case_cookie(case_id, secure=self.arrived_over_https())
                except (OSError, RuntimeError):
                    return self.send(503, "The case was created but its ownership key could not be written, so it cannot be run from this browser. Nothing else was changed.", "text/plain; charset=utf-8")
                return self.redirect("/case/%s" % case_id, cookie=cookie)
            except (store.StoreUnavailable, boxclient.BoxError) as error:
                give_back()
                return self.send(503, views.new_case_page(
                    message=("The case folder is not answering right now, so this case was not opened and its folder was not completed. "
                             "Your input is still here. Retrying is safe: it starts a fresh case and cannot touch an existing one. %s" % error),
                    prefill=fields), "text/html; charset=utf-8")
            finally:
                # an exception outside the store errors lands here first, so the slot is
                # back before the generic 500 handler writes anything
                give_back()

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
            rung_id = fields.get("rung") or None
            try:
                result = engine.run_rung(record, st, rung_id)
            except store.OverwriteRefused as error:
                return self.case_error(409, case_id, st, record,
                    "This step is already in the folder with different bytes, so nothing was written. Retrying the same request will be refused again: the case file is additive only. %s" % error)
            except (store.StoreUnavailable, boxclient.BoxError) as error:
                return self.case_error(503, case_id, st, record,
                    "The case folder is not answering right now, so the case file was not updated. Retrying is safe: a document that is already in the folder is kept, never duplicated. %s" % error)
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
            keep_input = {slot: text} if slot else None
            if slot and text.strip():
                try:
                    engine.add_evidence_and_rebind(record, st, slot, fields.get("label") or slot, text)
                except store.OverwriteRefused as error:
                    return self.case_error(409, case_id, st, record,
                        "This evidence item is already in the folder with different bytes, so nothing was written and your text is still here. Retrying the same text will be refused again. %s" % error,
                        prefill=keep_input)
                except (store.StoreUnavailable, boxclient.BoxError) as error:
                    return self.case_error(503, case_id, st, record,
                        "The case folder is not answering right now. Your text is still here. Retrying is safe: a piece that is already saved is kept, never duplicated. %s" % error,
                        prefill=keep_input)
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
    try:
        cookie_secret()  # before any request: no valid key, no service
    except OSError as error:
        raise SystemExit("cannot create the ownership key in %s: %s" % (STATE_DIR, error))
    except RuntimeError as error:
        raise SystemExit("refusing to start: %s" % error)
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
