"""The Box store, tested before there is a Box account.

The fake gateway answers the same paths with the same status codes. What this
proves today: the two backends satisfy one interface, the retry works, a lapsed
token raises the reconnect state instead of a mystery, and a read-only grant on
metadata does not break the case.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import fake_box_gateway  # noqa: E402
from kaseka import store as store_mod  # noqa: E402
from kaseka.boxclient import GatewayClient, PermissionDenied, ReconnectRequired  # noqa: E402

CASE = "ksk-box-test"


def fresh_gateway(**state):
    fake_box_gateway.STATE.update(
        {"folders": {"0": {"name": "All Files", "parent": None}}, "files": {}, "versions": {},
         "webhooks": [], "fault": None, "calls": [], "deny_metadata": False,
         "deny_webhooks": True, "has_versions": True}
    )
    fake_box_gateway.STATE.update(state)
    server, port = fake_box_gateway.start(0)
    return server, "http://127.0.0.1:%d" % port


def box_store(gateway, **kwargs):
    client = GatewayClient(gateway, "conn-1", attempts=kwargs.pop("attempts", 3), backoff=0.01, sleep=lambda _s: None)
    return store_mod.BoxStore(client=client, root_id="0", **kwargs), client


def local_store():
    root = os.path.join(ROOT, "runtime", "box-tests")
    if os.path.isdir(root):
        import shutil

        shutil.rmtree(root)
    return store_mod.LocalStore(root)


def round_trip(store):
    """The operations the engine actually performs, on either backend."""
    store.create_case_folder(CASE)
    store.write_state(CASE, {"case_id": CASE, "status": "open"})
    store.write_evidence(CASE, "ev-001", "12/02 NORTHGATE 142.00", {"label": "statement line"})
    store.write_document(CASE, "01-notice.txt", "Dear Meridian Card Services,\n")
    return {
        "state": store.read_state(CASE)["case_id"],
        "document": store.read_document(CASE, "01-notice.txt"),
        "listing": sorted(item["name"] for item in store.list_folder(CASE)),
    }


def run_all():
    local = round_trip(local_store())

    server, gateway = fresh_gateway()
    try:
        box, client = box_store(gateway)
        remote = round_trip(box)
        assert local["state"] == remote["state"], (local["state"], remote["state"])
        assert local["document"].strip() == remote["document"].strip(), (local["document"], remote["document"])
        # Box nests evidence under a folder, so compare on the documents that matter
        for name in ("00-case.json", "01-notice.txt"):
            assert name in remote["listing"], remote["listing"]
        assert "01-evidence/" in remote["listing"], remote["listing"]
        try:
            box.create_shared_link(CASE, "01-notice.txt")
            raise AssertionError("the connector cannot make a shared link, so this must raise")
        except store_mod.StoreUnavailable:
            pass
        try:
            box.write_document(CASE, "01-notice.txt", "replacement\n")
            raise AssertionError("the store is additive only, so a replace must raise")
        except store_mod.OverwriteRefused:
            pass
        # the same bytes again is a no-op, so a retry after a failed state save converges
        first = box.write_document(CASE, "02-second.txt", "Dear Meridian,\n")
        again = box.write_document(CASE, "02-second.txt", "Dear Meridian,\n")
        assert first == again, (first, again)
        assert box.read_document(CASE, "02-second.txt").strip() == "Dear Meridian,"
        after = len(client.calls)
        box.write_document(CASE, "02-second.txt", "Dear Meridian,\n")
        eq_uploads = len([c for c in client.calls[after:] if c["method"] == "POST"])
        assert eq_uploads == 0, "the second identical write uploaded nothing: %d calls" % eq_uploads
        assert box.needs_reconnect is False, "a healthy call must not raise the reconnect state"
    finally:
        server.shutdown()

    # a lapsed token raises the reconnect state, and does not look like a retry
    server, gateway = fresh_gateway(fault={"status": 401, "count": 99})
    try:
        box, client = box_store(gateway)
        try:
            box.list_folder(CASE)
            raise AssertionError("401 should have raised")
        except ReconnectRequired:
            pass
        assert box.needs_reconnect is True, "the store has to know it needs a reconnect"
        assert len([c for c in client.calls if c["path"].startswith("2.0/folders")]) == 1, "401 is not retried"
    finally:
        server.shutdown()

    # one 500 is retried and the call still succeeds
    server, gateway = fresh_gateway(fault={"status": 500, "count": 1})
    try:
        box, client = box_store(gateway)
        folder = box.create_case_folder(CASE)
        assert folder, "the retry should have recovered"
        retried = [c for c in client.calls if c["attempt"] == 2]
        assert retried, "the second attempt should be visible in the call log"
    finally:
        server.shutdown()

    # a grant that cannot write metadata is not a broken product
    server, gateway = fresh_gateway(deny_metadata=True)
    try:
        box, client = box_store(gateway)
        box.create_case_folder(CASE)
        box.write_document(CASE, "01-notice.txt", "hello\n")
        try:
            box.write_metadata(CASE, {"stage": "open"}, "01-notice.txt")
            raise AssertionError("metadata should have been refused")
        except (PermissionDenied, store_mod.StoreUnavailable):
            pass
        assert box.read_document(CASE, "01-notice.txt").strip() == "hello", "the case still works"
    finally:
        server.shutdown()

    # no version history is also not a broken product
    server, gateway = fresh_gateway(has_versions=False)
    try:
        box, client = box_store(gateway)
        box.create_case_folder(CASE)
        box.write_document(CASE, "01-notice.txt", "hello\n")
        entry = box._index(CASE)["01-notice.txt"]
        try:
            client.request("GET", "2.0/files/%s/versions" % entry["id"])
            raise AssertionError("versions should be missing")
        except Exception as error:
            assert type(error).__name__ in ("NotFound", "PermissionDenied"), error
    finally:
        server.shutdown()

    # reading a case that is not there must not leave a folder behind in Box
    server, gateway = fresh_gateway()
    try:
        box, client = box_store(gateway)
        box.create_case_folder("ksk-real")
        assert box.read_state("ksk-ghost") is None, "a missing case has no state"
        assert box.list_folder("ksk-ghost") == [], "a missing case lists nothing"
        assert box.read_document("ksk-ghost", "01-notice.txt") is None
        names = [f["name"] for f in fake_box_gateway.STATE["folders"].values()]
        assert "ksk-ghost" not in names, "a read created a folder: %r" % (names,)
        # and a write still makes the folder it needs
        box.write_document("ksk-new", "01-notice.txt", "hello\n")
        assert box.read_document("ksk-new", "01-notice.txt").strip() == "hello"
    finally:
        server.shutdown()

    # the probe passes against the fake gateway
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import box_probe

    server, gateway = fresh_gateway()
    try:
        report = box_probe.run(gateway, "conn-1", upload_prefix="upload")
        blocking_failed = [c["name"] for c in report["checks"] if c["blocking"] and not c["ok"]]
        assert not blocking_failed, blocking_failed
        assert report["verdict"].startswith("pass"), report["verdict"]
    finally:
        server.shutdown()
    return True


if __name__ == "__main__":
    run_all()
    print("box store: all checks passed")
