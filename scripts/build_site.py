"""Assemble the static bundle exactly as it would be uploaded.

    python3 scripts/build_site.py

Writes dist/ with the five files the page needs and nothing else: index.html,
styles.css, app.js, gate.js and data.js. data.js is regenerated from the case
first, so the bundle never carries a stale fixture. The page makes no network
call at runtime, so the bundle is the whole deployment.

Deploy (once a host is chosen and the account is approved):

    CLOUDFLARE_API_TOKEN=... npx wrangler pages deploy dist --project-name kaseka --branch main

Any static host works the same way, because every path in the bundle is relative.
"""
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "site")
DIST = os.path.join(ROOT, "dist")
FILES = ["index.html", "styles.css", "app.js", "gate.js", "data.js"]


def main():
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "build_fixture.py")],
                   check=True, stdout=subprocess.DEVNULL)
    if os.path.isdir(DIST):
        shutil.rmtree(DIST)
    os.makedirs(DIST)
    missing = [name for name in FILES if not os.path.exists(os.path.join(SITE, name))]
    if missing:
        print("missing from site/: %s" % ", ".join(missing))
        return 1
    for name in FILES:
        shutil.copy2(os.path.join(SITE, name), os.path.join(DIST, name))
    total = sum(os.path.getsize(os.path.join(DIST, name)) for name in FILES)
    for name in FILES:
        print("%-14s %7d bytes" % (name, os.path.getsize(os.path.join(DIST, name))))
    print("dist/ %d bytes in %d files" % (total, len(FILES)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
