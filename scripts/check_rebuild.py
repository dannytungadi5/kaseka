"""Build the sample twice and fail if the second build writes different bytes.

The page claims the files in the Box folder are the files it runs, so a rebuild has
to be reproducible: same case file, same documents, same data.js. Anything that
reads the wall clock during the build shows up here as a diff.
"""
import hashlib
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WATCH = [
    os.path.join("runtime", "fixture", "Kaseka", "ksk-sample-001"),
    "dist",
]


def snapshot():
    out = {}
    for part in WATCH:
        base = os.path.join(ROOT, part)
        for folder, _dirs, files in os.walk(base):
            for name in sorted(files):
                path = os.path.join(folder, name)
                rel = os.path.relpath(path, ROOT)
                if rel.startswith(os.path.join("dist", "fonts")):
                    continue
                with open(path, "rb") as handle:
                    out[rel] = hashlib.sha256(handle.read()).hexdigest()
    return out


def build():
    for script in ("build_fixture.py", "build_site.py"):
        done = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", script)],
                              capture_output=True, text=True)
        if done.returncode:
            print(done.stdout[-2000:])
            print(done.stderr[-2000:])
            raise SystemExit("%s failed" % script)


build()
first = snapshot()
build()
second = snapshot()

changed = sorted(k for k in set(first) | set(second) if first.get(k) != second.get(k))
if changed:
    print("NOT REPRODUCIBLE: %d file(s) differ between two builds" % len(changed))
    for name in changed:
        print("  " + name)
    raise SystemExit(1)
print("reproducible: %d files identical across two builds" % len(second))
