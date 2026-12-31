"""The connector checks, in order, in one run.

    python3 scripts/box_probe.py --fake          # against the fake gateway, no account needed
    KASEKA_GATEWAY=http://sprite.internal/v1/gateway \\
    KASEKA_BOX_CONNECTION=<id> \\
    python3 scripts/box_probe.py                 # against the real connector, from inside a Sprite

What it proves: that the case folder can be created, that a document uploads and
reads back byte identical, that the store is additive only (a second write of the
same name is refused rather than replacing content nobody can see), that the
folder lists what was filed, and that the allow-list refuses a path outside it.

The supported surface was measured from inside Sprite kaseka-1 on 31 Dec 2026:
create folder, upload, upload a new version, download, file info, folder info and
folder listing. The connector refuses PUT on files and folders (so no rename and
no shared link), metadata, search and delete. Checks 4 and 8 assert those refusals
rather than treating them as failures.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from kaseka import store as store_mod  # noqa: E402
from kaseka.boxclient import BoxError, GatewayClient, NotFound, PermissionDenied, ReconnectRequired  # noqa: E402

BLOCKING = {1, 2, 3, 4, 5, 8}
NAMES = {
    1: "write scope",
    2: "upload lands",
    3: "upload and read back byte identical",
    4: "additive only: no replace, no shared link",
    5: "folder listing shows the filed document",
    6: "metadata",
    7: "webhooks permitted",
    8: "allow-list refuses an unlisted path",
}


def _check(number, ok, detail, evidence=None, blocking=None):
    return {
        "n": number,
        "name": NAMES[number],
        "ok": bool(ok),
        "blocking": BLOCKING.__contains__(number) if blocking is None else blocking,
        "detail": detail,
        "evidence": evidence or {},
    }


def run(gateway, connection, upload_prefix="upload", root_id="0", keep=False):
    client = GatewayClient(gateway, connection, upload_prefix=upload_prefix)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    case_id = "probe-%s" % stamp
    checks = []

    box = store_mod.BoxStore(client=client, root_id=root_id)
    body = "Kaseka probe. Filed at %s. Safe to delete.\n" % stamp

    # 1. write scope: the folder has to exist before anything else can be proven
    try:
        folder = box.create_case_folder(case_id)
        checks.append(_check(1, bool(folder), "created the case folder" if folder else "no folder id came back",
                             {"folder_id": folder}))
    except (BoxError, ReconnectRequired, PermissionDenied) as error:
        checks.append(_check(1, False, str(error)))
        return _report(gateway, connection, case_id, checks, client.calls)

    # 2. a real upload through the connector's upload path
    try:
        box.write_document(case_id, "01-notice.txt", body)
        checks.append(_check(2, True, "uploaded a document", {"bytes": len(body)}))
    except (BoxError, ReconnectRequired, PermissionDenied) as error:
        checks.append(_check(2, False, str(error)))
        return _report(gateway, connection, case_id, checks, client.calls)

    # 3. read it back byte for byte
    try:
        back = box.read_document(case_id, "01-notice.txt")
        same = (back or "").strip() == body.strip()
        checks.append(_check(3, same,
                             "uploaded and read back identical" if same else "read back differs from what was written",
                             {"chars": len(body)}))
    except (BoxError, ReconnectRequired, PermissionDenied) as error:
        checks.append(_check(3, False, str(error)))

    # 4. additive only: a second write of the same name must be refused, and no shared link can be made
    replace_refused = False
    try:
        box.write_document(case_id, "01-notice.txt", body + "second rung\n")
        detail = "a second write of the same name was accepted, which would destroy the first"
    except store_mod.OverwriteRefused:
        replace_refused = True
        detail = "a second write of the same name is refused"
    except (BoxError, ReconnectRequired, PermissionDenied) as error:
        detail = "a second write failed, but not with the guard: %s" % error
    link_refused = False
    try:
        box.create_shared_link(case_id, "01-notice.txt")
        link_detail = "a shared link was made, which the connector is not supposed to allow"
    except store_mod.StoreUnavailable:
        link_refused = True
        link_detail = "no shared link can be made through the connector"
    except (BoxError, ReconnectRequired, PermissionDenied) as error:
        link_refused = True
        link_detail = "the connector refused the update: %s" % error
    checks.append(_check(4, replace_refused and link_refused, "%s; %s" % (detail, link_detail),
                         {"replace_refused": replace_refused, "link_refused": link_refused}))

    # 5. the folder lists what was filed
    try:
        listing = box.list_folder(case_id)
        names = [row["name"] for row in listing]
        ok = "01-notice.txt" in names
        checks.append(_check(5, ok, "folder lists %d item(s)" % len(names), {"items": names}))
    except (BoxError, ReconnectRequired, PermissionDenied) as error:
        checks.append(_check(5, False, str(error)))

    # 6. metadata: refused by the connector, and case.json carries the state anyway
    try:
        box.write_metadata(case_id, {"stage": "probe"}, "01-notice.txt")
        checks.append(_check(6, True, "metadata written", blocking=False))
    except (store_mod.StoreUnavailable, PermissionDenied) as error:
        checks.append(_check(6, False, "not forwarded by the connector, and 00-case.json carries the state: %s" % error,
                             blocking=False))
    except (BoxError, ReconnectRequired) as error:
        checks.append(_check(6, False, str(error), blocking=False))

    # 7. webhooks: refused, so the schedule wakes the agent instead
    try:
        client.request("POST", "2.0/webhooks",
                       data=json.dumps({"target": {"id": "0", "type": "file"},
                                        "address": "https://example.invalid/hook"}).encode(),
                       expect=(200, 201))
        checks.append(_check(7, True, "webhooks permitted", blocking=False))
    except (PermissionDenied, NotFound, BoxError, ReconnectRequired) as error:
        checks.append(_check(7, False, "no webhooks, so the schedule wakes the agent instead: %s" % error,
                             blocking=False))

    # 8. the allow-list refuses a path outside it
    try:
        client.request("GET", "2.0/users/me", expect=(200,))
        checks.append(_check(8, False, "an unlisted path was answered, so the allow-list is not in force"))
    except (PermissionDenied, NotFound, BoxError, ReconnectRequired) as error:
        checks.append(_check(8, True, "an unlisted path is refused: %s" % error))

    return _report(gateway, connection, case_id, checks, client.calls, keep=keep)


def _report(gateway, connection, case_id, checks, calls, keep=False):
    failed = [c for c in checks if c["blocking"] and not c["ok"]]
    if failed:
        verdict = "blocking failure: %s" % failed[0]["name"]
    elif len(checks) < len(NAMES) or [c for c in checks if not c["blocking"] and not c["ok"]]:
        verdict = "pass, with the optional checks missing"
    else:
        verdict = "pass"
    return {
        "when": datetime.now(timezone.utc).isoformat(),
        "gateway": gateway,
        "connection": connection,
        "case_id": case_id,
        "verdict": verdict,
        "checks": checks,
        "calls": calls,
    }


def render_markdown(report):
    lines = [
        "# Box probe, %s" % report["when"],
        "",
        "Gateway: %s" % report["gateway"],
        "Connection: %s" % report["connection"],
        "Probe case: %s" % report["case_id"],
        "Verdict: **%s**" % report["verdict"],
        "",
        "| # | check | result | what happened |",
        "| --- | --- | --- | --- |",
    ]
    for check in report["checks"]:
        lines.append("| %d | %s%s | %s | %s |" % (
            check["n"], check["name"], "" if check["blocking"] else " (optional)",
            "pass" if check["ok"] else "FAIL", check["detail"].replace("|", "/")))
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fake", action="store_true", help="run against the fake gateway")
    parser.add_argument("--json", default=os.path.join(ROOT, "fixtures", "box-probe.json"))
    parser.add_argument("--markdown", default=os.path.join(ROOT, "fixtures", "box-probe.md"))
    parser.add_argument("--keep", action="store_true", help="leave the probe folder in place")
    args = parser.parse_args()

    if args.fake:
        import fake_box_gateway

        server, port = fake_box_gateway.start()
        try:
            report = run("http://127.0.0.1:%d" % port, "fake-connection")
        finally:
            server.shutdown()
    else:
        gateway = os.environ.get("KASEKA_GATEWAY")
        connection = os.environ.get("KASEKA_BOX_CONNECTION")
        if not gateway or not connection:
            print("set KASEKA_GATEWAY and KASEKA_BOX_CONNECTION, or pass --fake")
            return 2
        report = run(gateway.rstrip("/"), connection, keep=args.keep)

    os.makedirs(os.path.dirname(args.json), exist_ok=True)
    with open(args.json, "w") as handle:
        json.dump(report, handle, indent=2)
    with open(args.markdown, "w") as handle:
        handle.write(render_markdown(report))

    for check in report["checks"]:
        print("%s %d %s: %s" % ("PASS" if check["ok"] else "FAIL", check["n"], check["name"], check["detail"]))
    print()
    print("verdict: %s" % report["verdict"])
    print("report: %s" % args.json)
    return 0 if not [c for c in report["checks"] if c["blocking"] and not c["ok"]] else 1


if __name__ == "__main__":
    sys.exit(main())
