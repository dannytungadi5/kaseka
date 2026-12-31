"""Where the case lives.

The case is a folder, not a database row. One document per step, one state file,
one evidence folder, in the order they were filed. That is the whole product
claim, so the interface is written once and two backends implement it:

  LocalStore  a real folder on disk, used by every test and by the local build
  BoxStore    the same folder in Box, through the Sprites connector gateway

BoxStore is the backend the worked sample was filed with: the probe in
fixtures/box-probe-live.json and the listing the page reads both come from it,
through the Sprite's connector gateway. It raises rather than pretend when it has
no gateway, and it refuses to replace a document, because Box on the free plan
keeps a new version but cannot show it.
"""
import json
import os
import re
import shutil

from .core import sha256


class StoreUnavailable(RuntimeError):
    pass


class OverwriteRefused(StoreUnavailable):
    """The store is additive only: a document is never replaced.

    Box on the free plan keeps a new version but cannot show it, so replacing a
    document destroys the previous content with nothing left to look at. Every
    rung files a new numbered document instead.
    """


class LocalStore:
    kind = "local"

    def __init__(self, root):
        self.root = os.path.abspath(root)

    # -- paths ---------------------------------------------------------------
    def case_path(self, case_id):
        return os.path.join(self.root, "Kaseka", case_id)

    def _evidence_dir(self, case_id):
        return os.path.join(self.case_path(case_id), "01-evidence")

    # -- interface -----------------------------------------------------------
    def create_case_folder(self, case_id):
        os.makedirs(self._evidence_dir(case_id), exist_ok=True)
        return self.case_path(case_id)

    def write_state(self, case_id, state):
        self.create_case_folder(case_id)
        path = os.path.join(self.case_path(case_id), "00-case.json")
        body = json.dumps(state, indent=2, sort_keys=False, ensure_ascii=False)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(body + "\n")
        os.replace(tmp, path)
        return path

    def read_state(self, case_id):
        path = os.path.join(self.case_path(case_id), "00-case.json")
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)

    def write_evidence(self, case_id, evidence_id, text, meta=None):
        """The text and its metadata are one item: both or neither.

        A retry after a half write fills in the missing half when the half already
        there is identical, and is refused before anything is written when it is not.
        """
        self.create_case_folder(case_id)
        base = os.path.join(self._evidence_dir(case_id), evidence_id)
        body = (text or "").rstrip() + "\n"
        meta_text = json.dumps(meta or {}, indent=2, ensure_ascii=False)
        pair = ((base + ".txt", body), (base + ".json", meta_text))
        missing = []
        for path, content in pair:
            if os.path.exists(path):
                with open(path, encoding="utf-8") as handle:
                    if handle.read() != content:
                        raise OverwriteRefused(
                            "%s already holds different bytes; nothing was written" % os.path.basename(path)
                        )
                continue
            missing.append((path, content))
        for path, content in missing:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(content)
        return base + ".txt"

    def write_document(self, case_id, filename, text):
        """The same bytes at the same path is a no-op; different bytes are refused.

        A retry after a save that failed halfway has to converge, not collide: the
        document it wrote the first time is already correct, so it is kept and the
        state save behind it is allowed to finish.
        """
        self.create_case_folder(case_id)
        path = os.path.join(self.case_path(case_id), filename)
        body = (text or "").rstrip() + "\n"
        if os.path.exists(path):
            with open(path, encoding="utf-8") as handle:
                if handle.read() == body:
                    return path
            raise OverwriteRefused(
                "%s is already in case %s with different bytes; the case file is additive only"
                % (filename, case_id)
            )
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(body)
        return path

    def read_document(self, case_id, filename):
        path = os.path.join(self.case_path(case_id), filename)
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    def list_folder(self, case_id):
        root = self.case_path(case_id)
        if not os.path.isdir(root):
            return []
        out = []
        for name in sorted(os.listdir(root)):
            full = os.path.join(root, name)
            if os.path.isdir(full):
                files = sorted(os.listdir(full))
                out.append({"name": name + "/", "dir": True, "files": files, "bytes": None})
                continue
            with open(full, "rb") as handle:
                blob = handle.read()
            out.append(
                {
                    "name": name,
                    "dir": False,
                    "bytes": len(blob),
                    "sha256": sha256(blob.decode("utf-8", "replace")),
                }
            )
        return out

    def create_shared_link(self, case_id):
        # A local folder has no shared link. The product never invents one.
        return None

    def write_metadata(self, case_id, metadata):
        return None


class BoxStore:
    """The same folder, in Box, through the Sprites connector gateway.

    The supported surface was measured from inside a Sprite on 31 Dec 2026 and
    is narrower than the Box API. What the connector forwards:

      POST /2.0/folders                       create a folder
      GET  /2.0/folders/{id}                  folder info
      GET  /2.0/folders/{id}/items            list a folder
      POST /upload/files/content              upload a new file (50 MiB ceiling)
      POST /upload/files/{id}/content         upload a new version
      GET  /2.0/files/{id}                    file info
      GET  /2.0/files/{id}/content            download

    What it refuses, even though the OAuth grant is account-wide
    (root_readwrite): PUT on a file or folder, so there is no rename and no
    shared link; metadata; search; delete. The connector forwards only a fixed
    path set, and the access policy's allow-list narrows it further.

    Because a new version lands but the free plan cannot show it, this store is
    additive only: _upload refuses to write over an existing path.
    """

    kind = "box"

    def __init__(self, gateway_base=None, connection_id=None, root_id="0", root_folder="Kaseka",
                 upload_prefix=None, client=None):
        from .boxclient import GatewayClient, ReconnectRequired

        self.gateway_base = gateway_base or os.environ.get("KASEKA_GATEWAY")
        self.connection_id = connection_id or os.environ.get("KASEKA_BOX_CONNECTION")
        self.root_id = root_id or os.environ.get("KASEKA_BOX_ROOT", "0")
        self.root_folder = root_folder
        self.needs_reconnect = False
        self.last_error = None
        self._folders = {}
        self._files = {}
        prefix = upload_prefix if upload_prefix is not None else os.environ.get("KASEKA_BOX_UPLOAD_PREFIX", "upload")
        if client is not None:
            self.client = client
            # a caller that hands over a bare client still gets the store's upload host
            if not getattr(client, "upload_prefix", "") and prefix:
                client.upload_prefix = str(prefix).strip("/")
        else:
            if not self.gateway_base or not self.connection_id:
                raise StoreUnavailable(
                    "BoxStore needs a connector gateway and connection id. No connector exists in this build."
                )
            self.client = GatewayClient(self.gateway_base, self.connection_id, upload_prefix=prefix)

    # -- plumbing ------------------------------------------------------------
    def _call(self, method, path, **kwargs):
        from .boxclient import ReconnectRequired

        try:
            return self.client.request(method, path, **kwargs)
        except ReconnectRequired as error:
            self.needs_reconnect = True
            self.last_error = str(error)
            raise

    def _json(self, method, path, payload=None, **kwargs):
        body = None
        headers = dict(kwargs.pop("headers", {}) or {})
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        _status, raw = self._call(method, path, data=body, headers=headers, **kwargs)
        return json.loads(raw.decode("utf-8") or "{}")

    def _items(self, folder_id):
        data = self._json("GET", "2.0/folders/%s/items?limit=1000&fields=id,name,type,size" % folder_id)
        return data.get("entries") or []

    def _child(self, folder_id, name, kind=None):
        for item in self._items(folder_id):
            if item.get("name") == name and (kind is None or item.get("type") == kind):
                return item
        return None

    def _ensure_folder(self, parent_id, name):
        found = self._child(parent_id, name, "folder")
        if found:
            return found["id"]
        data = self._json("POST", "2.0/folders", {"name": name, "parent": {"id": parent_id}})
        return data["id"]

    def _case_folder_id(self, case_id, create=False):
        """The case folder's id, or None. Only a write may make the folder."""
        if case_id in self._folders:
            return self._folders[case_id]
        if create:
            root = self._ensure_folder(self.root_id, self.root_folder)
            folder = self._ensure_folder(root, case_id)
        else:
            found_root = self._child(self.root_id, self.root_folder, "folder")
            root = found_root["id"] if found_root else None
            found = self._child(root, case_id, "folder") if root else None
            folder = found["id"] if found else None
        if folder is None:
            return None
        self._folders[case_id] = folder
        return folder

    def _walk(self, case_id):
        """Every file in the case, keyed by its path inside the folder.

        Box has no path upload: a file lives in exactly one folder, so the
        evidence folder is a real folder and the key here is the path we mean.
        A case that is not there is an empty index, not a new folder: reading
        must never leave anything behind in the user's Box.
        """
        if case_id in self._files:
            return self._files[case_id]
        folder = self._case_folder_id(case_id)
        index = {}
        if folder is None:
            return index
        for item in self._items(folder):
            if item.get("type") == "file":
                index[item["name"]] = item
            else:
                for kid in self._items(item["id"]):
                    if kid.get("type") == "file":
                        index["%s/%s" % (item["name"], kid["name"])] = kid
        self._files[case_id] = index
        return index

    def _index(self, case_id):
        return self._walk(case_id)

    def _parent_for(self, case_id, path):
        if "/" not in path:
            return self._case_folder_id(case_id, create=True), path
        folder_path, _sep, leaf = path.rpartition("/")
        parent = self._case_folder_id(case_id, create=True)
        for part in folder_path.split("/"):
            parent = self._ensure_folder(parent, part)
        return parent, leaf

    def _upload(self, case_id, path, content, content_type="text/plain"):
        from .boxclient import multipart

        parent, leaf = self._parent_for(case_id, path)
        index = self._walk(case_id)
        if path in index:
            raise OverwriteRefused(
                "%s already exists in case %s; the case file is additive only" % (path, case_id)
            )
        body, boundary = multipart({"name": leaf, "parent": {"id": parent}}, leaf, content.encode("utf-8"), content_type)
        headers = {"Content-Type": boundary}
        _status, raw = self._call("POST", "files/content", upload=True, data=body, headers=headers)
        data = json.loads(raw.decode("utf-8") or "{}")
        entry = (data.get("entries") or [{}])[0]
        if entry.get("id"):
            index[path] = {"id": entry["id"], "name": leaf, "type": "file", "size": len(content)}
        return index.get(path, {}).get("id")

    # -- the interface LocalStore also implements ---------------------------
    def create_case_folder(self, case_id):
        return self._case_folder_id(case_id, create=True)

    def _revision(self, case_id):
        """(number, name) of the highest state revision in the folder. 00-case.json is revision 0."""
        best_name, best_number = "00-case.json", 0
        for name in self._walk(case_id):
            if not (name.startswith("00-case") and name.endswith(".json")):
                continue
            tail = name[len("00-case"):-len(".json")].lstrip(".")
            if tail.isdigit() and int(tail) >= best_number:
                best_name, best_number = name, int(tail)
        return best_number, best_name

    def write_state(self, case_id, state):
        """00-case.json once, then 00-case.<n>.json with n one higher. Never a replace."""
        payload = json.dumps(state, indent=2, ensure_ascii=False) + "\n"
        number, _name = self._revision(case_id)
        if number == 0 and "00-case.json" not in self._walk(case_id):
            return self._upload(case_id, "00-case.json", payload, "application/json")
        attempt = number + 1
        for _ in range(8):
            name = "00-case.%d.json" % attempt
            if name not in self._walk(case_id):
                try:
                    return self._upload(case_id, name, payload, "application/json")
                except OverwriteRefused:
                    pass
            attempt += 1
        raise OverwriteRefused("could not allocate a state revision for %s" % case_id)

    def read_state(self, case_id):
        """The highest revision, compared as a number and nothing else."""
        _number, name = self._revision(case_id)
        if name not in self._walk(case_id):
            return None
        return json.loads(self.read_document(case_id, name))

    def write_evidence(self, case_id, evidence_id, text, meta=None):
        """Additive, and quiet only when both files already hold the same bytes."""
        txt_path = "01-evidence/%s.txt" % evidence_id
        meta_path = "01-evidence/%s.json" % evidence_id
        body = (text or "").rstrip() + "\n"
        meta_text = json.dumps(meta or {}, indent=2)
        index = self._walk(case_id)
        stored_text = self.read_document(case_id, txt_path) if txt_path in index else None
        stored_meta = self.read_document(case_id, meta_path) if meta_path in index else None
        if stored_text is not None and sha256(stored_text) != sha256(body):
            raise OverwriteRefused(
                "%s.txt is already in case %s with different bytes; nothing was written"
                % (evidence_id, case_id)
            )
        if stored_meta is not None and sha256(stored_meta) != sha256(meta_text):
            raise OverwriteRefused(
                "%s.json is already in case %s with different bytes; nothing was written"
                % (evidence_id, case_id)
            )
        if stored_text is None:
            self._upload(case_id, txt_path, body)
        if stored_meta is None:
            self._upload(case_id, meta_path, meta_text, "application/json")
        return txt_path

    def write_document(self, case_id, filename, text):
        """The same bytes at the same path is a no-op; different bytes are refused.

        See LocalStore.write_document: a retry after a failed state save has to
        converge on the document it already wrote, not be refused by it.
        """
        body = (text or "").rstrip() + "\n"
        index = self._walk(case_id)
        if filename in index:
            stored = self.read_document(case_id, filename)
            if stored is not None and stored == body:
                return index[filename].get("id")
            raise OverwriteRefused(
                "%s is already in case %s with different bytes; the case file is additive only"
                % (filename, case_id)
            )
        return self._upload(case_id, filename, body)

    def read_document(self, case_id, filename):
        entry = self._walk(case_id).get(filename)
        if not entry:
            return None
        _status, raw = self._call("GET", "2.0/files/%s/content" % entry["id"])
        return raw.decode("utf-8", "replace")

    def list_folder(self, case_id):
        folder = self._case_folder_id(case_id)
        out = []
        if folder is None:
            return out
        for item in sorted(self._items(folder), key=lambda i: i.get("name") or ""):
            if item.get("type") == "folder":
                kids = self._items(item["id"])
                out.append({"name": item["name"] + "/", "dir": True,
                            "files": sorted(k.get("name") for k in kids), "bytes": None})
            else:
                out.append({"name": item["name"], "dir": False, "bytes": item.get("size"), "sha256": None})
        return out

    def create_shared_link(self, case_id, filename="00-case.json"):
        """Not possible through the connector: PUT on a file is refused."""
        raise StoreUnavailable(
            "the Box connector does not forward file updates, so no shared link can be made"
        )

    def write_metadata(self, case_id, metadata, filename="00-case.json"):
        """Not possible through the connector: metadata is not forwarded."""
        raise StoreUnavailable("the Box connector does not forward metadata")


def open_store(kind="local", root=None):
    if kind == "box":
        return BoxStore()
    return LocalStore(root or os.path.join(os.path.dirname(os.path.dirname(__file__)), "runtime"))


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:40]
