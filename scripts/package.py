"""Package the page, and prove the package is complete before it leaves.

    python3 scripts/package.py            # dist bundle + repo delta into /tmp
    python3 scripts/package.py --check /tmp/kaseka-repo-delta.zip

The delta carries the whole tree the page needs, not only the files that changed:
index.html, styles.css, app.js, gate.js, data.js, logo.svg, favicon.svg and
fonts/ with both woff2 files. After writing either archive this script extracts
it to a temporary directory and resolves every href and src in index.html against
the extracted tree, so a missing font or icon fails here instead of in the repo.
"""
import argparse
import os
import re
import shutil
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
SITE = os.path.join(ROOT, "site")

# The delta is the whole repo minus what a build regenerates or does not need.
# It used to be a hand-written list, and a list goes stale: gate.py, parity.py and
# check_rebuild.py were fixed in the working tree and left out of the archive, so the
# pushed repo kept the old engine while the page carried the new one. Derived from the
# tree, that cannot happen again.
SKIP_DIRS = {"dist", "runtime", ".git", "__pycache__", "node_modules", ".pytest_cache"}
SKIP_FILES = {".DS_Store"}
SKIP_SUFFIX = (".pyc", ".pyo")


def delta_files():
    out = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(files):
            if name in SKIP_FILES or name.endswith(SKIP_SUFFIX):
                continue
            full = os.path.join(base, name)
            out.append(os.path.relpath(full, ROOT))
    return sorted(out)


REF = re.compile(r'(?:href|src)="([^"]+)"')


def page_refs(html):
    return [r.lstrip("./") for r in REF.findall(html)
            if not r.startswith(("http://", "https://", "#", "data:", "mailto:"))]


def verify(archive, entry="index.html"):
    """Extract the archive and check every path the page references is inside it."""
    temp = tempfile.mkdtemp(prefix="kaseka-package-")
    try:
        with zipfile.ZipFile(archive) as zf:
            names = zf.namelist()
            zf.extractall(temp)
        # the page can sit at the archive root (dist) or under site/ (delta)
        page = None
        for candidate in (os.path.join(temp, entry), os.path.join(temp, "site", entry)):
            if os.path.isfile(candidate):
                page = candidate
                break
        if page is None:
            return ["no %s in the archive" % entry], names
        base = os.path.dirname(page)
        html = open(page, encoding="utf-8").read()
        missing = [ref for ref in page_refs(html) if not os.path.isfile(os.path.join(base, ref))]
        return missing, names
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def build_dist():
    import subprocess
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "build_site.py")], check=True)
    out = "/tmp/kaseka-dist.zip"
    if os.path.exists(out):
        os.remove(out)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for base, _dirs, files in os.walk(DIST):
            for name in sorted(files):
                full = os.path.join(base, name)
                zf.write(full, os.path.relpath(full, DIST))
    return out


def build_delta():
    out = "/tmp/kaseka-repo-delta.zip"
    if os.path.exists(out):
        os.remove(out)
    files = delta_files()
    required = ["kaseka/gate.py", "scripts/parity.py", "scripts/check_rebuild.py", "app.py", "README.md"]
    missing = [p for p in required if not os.path.isfile(os.path.join(ROOT, p))]
    if missing:
        print("cannot package, these are not on disk: %s" % ", ".join(missing))
        return None
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in files:
            zf.write(os.path.join(ROOT, name), name)
    print("delta carries %d files, including %s" % (len(files), ", ".join(required)))
    return out


def report(label, archive):
    missing, names = verify(archive)
    size = os.path.getsize(archive)
    print("%-6s %s  %d files, %.1f KB" % (label, archive, len(names), size / 1024.0))
    for name in names:
        print("       %s" % name)
    if missing:
        print("       MISSING FROM THE PACKAGE: %s" % ", ".join(missing))
        return 1
    print("       every path index.html references is inside the archive")
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", help="verify one archive and exit")
    args = parser.parse_args()
    if args.check:
        return report("check", args.check)
    code = report("dist", build_dist())
    delta = build_delta()
    if delta is None:
        return 1
    code |= report("delta", delta)
    return code


if __name__ == "__main__":
    sys.exit(main())
