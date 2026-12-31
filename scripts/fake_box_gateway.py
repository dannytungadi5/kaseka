"""A fake connector gateway that answers the paths the Box connector forwards.

It exists so the Box code is tested without spending a real call. The surface
here was measured from inside Sprite kaseka-1 on 31 Dec 2026, including the
refusals: PUT and DELETE on files and folders, search and metadata come back 403
with the connector's own wording, and anything else falls to the allow-list.
Nothing here touches the network beyond localhost.
"""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STATE = {
    "folders": {"0": {"name": "All Files", "parent": None}},
    "files": {},
    "versions": {},
    "webhooks": [],
    "fault": None,
    "calls": [],
    "deny_metadata": False,
    "deny_webhooks": True,
    "has_versions": True,
    "upload_host": "upload",
}
_counter = {"n": 0}


def _next_id(prefix):
    _counter["n"] += 1
    return "%s%d" % (prefix, _counter["n"])


def _multipart(raw, content_type):
    match = re.search(r"boundary=([^\s;]+)", content_type or "")
    if not match:
        return {}, None, None
    boundary = ("--" + match.group(1)).encode()
    parts = raw.split(boundary)
    attributes, filename, content = {}, None, None
    for part in parts:
        if b"Content-Disposition" not in part:
            continue
        head, _, body = part.partition(b"\r\n\r\n")
        head_text = head.decode("utf-8", "replace")
        if 'name="attributes"' in head_text:
            try:
                attributes = json.loads(body.rstrip(b"\r\n-").decode("utf-8"))
            except Exception:
                attributes = {}
        elif 'name="file"' in head_text:
            name = re.search(r'filename="([^"]*)"', head_text)
            filename = name.group(1) if name else "file"
            content = body[:-2] if body.endswith(b"\r\n") else body
    return attributes, filename, content


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _send(self, status, payload=None, raw=None):
        body = raw if raw is not None else json.dumps(payload or {}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/octet-stream" if raw is not None else "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _route(self, method):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        path = self.path.split("?")[0]
        STATE["calls"].append({"method": method, "path": path})

        if path == "/__fault":
            STATE["fault"] = json.loads(raw or b"{}")
            return self._send(200, {"ok": True})
        if path == "/__state":
            return self._send(200, {"folders": len(STATE["folders"]), "files": len(STATE["files"]), "calls": len(STATE["calls"])})

        fault = STATE.get("fault")
        if fault and fault.get("count", 0) > 0:
            fault["count"] -= 1
            return self._send(fault.get("status", 500), {"error": "injected"})

        match = re.match(r"^/box/([^/]+)/(.*)$", path)
        if not match:
            return self._send(404, {"error": "not a gateway path"})
        rest = match.group(2)

        # folders
        if method == "POST" and rest == "2.0/folders":
            payload = json.loads(raw or b"{}")
            parent = (payload.get("parent") or {}).get("id", "0")
            if parent not in STATE["folders"]:
                return self._send(404, {"error": "no parent"})
            folder_id = _next_id("f")
            STATE["folders"][folder_id] = {"name": payload.get("name"), "parent": parent}
            return self._send(201, {"id": folder_id, "name": payload.get("name"), "type": "folder"})

        folder_items = re.match(r"^2\.0/folders/([^/]+)/items$", rest)
        if method == "GET" and folder_items:
            folder_id = folder_items.group(1)
            if folder_id not in STATE["folders"]:
                return self._send(404, {"error": "no folder"})
            entries = []
            for fid, folder in STATE["folders"].items():
                if folder.get("parent") == folder_id:
                    entries.append({"id": fid, "name": folder["name"], "type": "folder"})
            for key, item in STATE["files"].items():
                if item["parent"] == folder_id:
                    entries.append({"id": item["id"], "name": item["name"], "type": "file", "size": len(item["content"])})
            return self._send(200, {"entries": entries})

        folder_info = re.match(r"^2\.0/folders/([^/]+)$", rest)
        if method == "GET" and folder_info:
            folder_id = folder_info.group(1)
            if folder_id not in STATE["folders"]:
                return self._send(404, {"error": "no folder"})
            return self._send(200, {"id": folder_id, "name": STATE["folders"][folder_id]["name"], "type": "folder"})

        # uploads, on the connector's own upload prefix
        if method == "POST" and rest == "upload/files/content":
            attributes, filename, content = _multipart(raw, self.headers.get("Content-Type"))
            parent = (attributes.get("parent") or {}).get("id", "0")
            name = attributes.get("name") or filename
            file_id = _next_id("fl")
            STATE["files"][file_id] = {"id": file_id, "name": name, "parent": parent, "content": content or b""}
            STATE["versions"][file_id] = [{"id": "v1"}]
            return self._send(201, {"entries": [{"id": file_id, "name": name, "type": "file"}]})

        upload_version = re.match(r"^upload/files/([^/]+)/content$", rest)
        if method == "POST" and upload_version:
            file_id = upload_version.group(1)
            if file_id not in STATE["files"]:
                return self._send(404, {"error": "no file"})
            _attributes, _filename, content = _multipart(raw, self.headers.get("Content-Type"))
            STATE["files"][file_id]["content"] = content or b""
            STATE["versions"].setdefault(file_id, []).append({"id": "v%d" % (len(STATE["versions"][file_id]) + 1)})
            return self._send(201, {"entries": [{"id": file_id}]})

        file_info = re.match(r"^2\.0/files/([^/]+)$", rest)
        if method == "GET" and file_info:
            file_id = file_info.group(1)
            if file_id not in STATE["files"]:
                return self._send(404, {"error": "no file"})
            item = STATE["files"][file_id]
            return self._send(200, {"id": file_id, "name": item["name"], "type": "file", "size": len(item["content"])})

        download = re.match(r"^2\.0/files/([^/]+)/content$", rest)
        if method == "GET" and download:
            file_id = download.group(1)
            if file_id not in STATE["files"]:
                return self._send(404, {"error": "no file"})
            return self._send(200, raw=STATE["files"][file_id]["content"])

        # everything the real connector refuses, refused here in the same words
        if method in ("PUT", "DELETE"):
            return self._send(403, {"error": "endpoint is not supported by the Box connector"})
        if method == "POST" and rest == "2.0/search":
            return self._send(403, {"error": "endpoint is not supported by the Box connector"})
        if re.match(r"^2\.0/files/[^/]+/metadata", rest):
            return self._send(403, {"error": "request is not supported by this connector"})
        if method == "POST" and rest == "2.0/webhooks":
            if STATE["deny_webhooks"]:
                return self._send(403, {"error": "endpoint is not in allowed list"})
            STATE["webhooks"].append(json.loads(raw or b"{}"))
            return self._send(201, {"id": "wh1"})

        return self._send(403, {"error": "endpoint is not in allowed list"})

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_PUT(self):
        self._route("PUT")


def start(port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1]


if __name__ == "__main__":
    server, port = start(8765)
    print("fake gateway on http://127.0.0.1:%d" % port)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        server.shutdown()
