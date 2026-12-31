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
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "site")
DIST = os.path.join(ROOT, "dist")
FILES = ["index.html", "styles.css", "app.js", "gate.js", "intake.js", "data.js", "logo.svg", "favicon.svg"]
# the two fonts are self-hosted: no Google hotlink, no network call at runtime
ASSET_DIRS = [os.path.join("fonts", "fonts.css"), os.path.join("fonts", "instrument-sans.woff2"),
              os.path.join("fonts", "jetbrains-mono.woff2")]


REF = re.compile(r'(?:href|src)="([^"]+)"')


def references(html):
    """Every local path index.html points at, in the order it points at them."""
    out = []
    for ref in REF.findall(html):
        if ref.startswith(("http://", "https://", "#", "data:", "mailto:")):
            continue
        out.append(ref.lstrip("./"))
    return out


def check_references():
    """The bundle must contain every path the page asks for, fonts included."""
    html = open(os.path.join(DIST, "index.html"), encoding="utf-8").read()
    missing = [ref for ref in references(html) if not os.path.isfile(os.path.join(DIST, ref))]
    if missing:
        print("index.html points at files the bundle does not contain: %s" % ", ".join(missing))
        return 1
    return 0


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
    os.makedirs(os.path.join(DIST, "fonts"), exist_ok=True)
    for name in FILES:
        shutil.copy2(os.path.join(SITE, name), os.path.join(DIST, name))
    for name in ASSET_DIRS:
        shutil.copy2(os.path.join(SITE, name), os.path.join(DIST, name))
    if check_references():
        return 1
    total = sum(os.path.getsize(os.path.join(DIST, name)) for name in FILES)
    for name in FILES:
        print("%-14s %7d bytes" % (name, os.path.getsize(os.path.join(DIST, name))))
    print("dist/ %d bytes in %d files" % (total, len(FILES)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
