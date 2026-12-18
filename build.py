#!/usr/bin/env python3
"""Builds the Gen5W starter USB stick: one zip holding several NEMESIS packages and a
type=list NEMESIS.data, so NEMESIS Manager's Package Store opens its USB tab and the owner
ticks what to install (NEMESIS 1.16 or newer, with Android running).

For each project in packages.json it takes the newest full release, or the newest beta while
the project has none, downloads that release's NEMESIS package zip through GitHub's REST API,
checks it against the release's SHA256SUMS when there is one and checks the zip's own
NEMESIS.data id, then writes:

  out/gen5w-starter-usb.zip   the stick (extract to the root of a FAT32 or exFAT USB drive)
  out/versions.txt            one line per package: name, version, source release
  out/notes.md                the release notes

Python standard library only. GITHUB_TOKEN is used when set (higher rate limit).
Usage: python3 -I build.py [--out DIR] [--check-only]
"""
import argparse
import datetime
import hashlib
import io
import json
import os
import re
import sys
import urllib.request
import zipfile

API = "https://api.github.com"
HERE = os.path.dirname(os.path.abspath(__file__))
STICK = "gen5w-starter-usb.zip"


def get(url, accept="application/vnd.github+json"):
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "gen5w-starter",
                                               "X-GitHub-Api-Version": "2022-11-28"})
    tok = os.environ.get("GITHUB_TOKEN")
    if tok:
        req.add_header("Authorization", "Bearer " + tok)
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def pick(repo):
    """the newest full release, else the newest beta; drafts never"""
    rels = [r for r in json.loads(get(f"{API}/repos/{repo}/releases?per_page=30")) if not r.get("draft")]
    full = [r for r in rels if not r.get("prerelease")]
    if full:
        return full[0], False
    if rels:
        return rels[0], True
    raise SystemExit(f"{repo}: no releases")


def asset(rel, pattern, repo):
    pat = re.compile(pattern)
    hits = [a for a in rel["assets"] if pat.match(a["name"])]
    if len(hits) != 1:
        raise SystemExit(f"{repo} {rel['tag_name']}: expected one asset matching {pattern}, found "
                         + (", ".join(a["name"] for a in hits) or "none"))
    return hits[0]


def sums(rel):
    """name -> sha256 from the release's SHA256SUMS, if it has one"""
    for a in rel["assets"]:
        if a["name"] == "SHA256SUMS":
            out = {}
            for line in get(a["url"], "application/octet-stream").decode().splitlines():
                parts = line.split()
                if len(parts) == 2:
                    out[parts[1].lstrip("*")] = parts[0].lower()
            return out
    return {}


def descriptor(data):
    """key=value lines of the [nemesis] section of a package zip's NEMESIS.data"""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = [n for n in z.namelist() if n.rstrip("/").split("/")[-1] == "NEMESIS.data"]
        top = [n for n in names if "/" not in n]
        if not top:
            raise ValueError("no NEMESIS.data at the zip's top level (is it a USB bundle, not a package?)")
        text = z.read(top[0]).decode("utf-8", "replace")
    kv, sect = {}, None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            sect = line.strip("[]").lower()
        elif "=" in line and sect == "nemesis" and not line.startswith(("#", ";")):
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip().strip('"')
    return kv


def ini_value(s):
    """a descriptor value: one line, no quotes or control characters"""
    s = re.sub(r"[\x00-\x1f\"]", "", s).strip()
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    ap.add_argument("--check-only", action="store_true", help="pick and check the releases, write versions.txt, download nothing")
    a = ap.parse_args()
    cfg = json.load(open(os.path.join(HERE, "packages.json"), encoding="utf-8"))
    os.makedirs(a.out, exist_ok=True)

    rows, files, versions = [], [], []
    for p in cfg["packages"]:
        rel, beta = pick(p["repo"])
        ast = asset(rel, p["asset"], p["repo"])
        tag = rel["tag_name"]
        versions.append(f"{p['name']}\t{tag}\thttps://github.com/{p['repo']}/releases/tag/{tag}")
        published = (rel.get("published_at") or rel["created_at"])[:10]
        rows.append((p, tag, beta, published))
        if a.check_only:
            continue
        data = get(ast["url"], "application/octet-stream")
        want = sums(rel).get(ast["name"])
        got = hashlib.sha256(data).hexdigest()
        if want and want != got:
            raise SystemExit(f"{p['repo']} {tag}: {ast['name']} doesn't match the release's SHA256SUMS")
        try:
            d = descriptor(data)
            if d.get("type") == "install" and d.get("path"):   # a USB bundle: the package is inside it
                inner = d["path"]
                if inner.startswith("/") or ".." in inner:
                    raise ValueError("bad path in the bundle: " + inner)
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    data = z.read(inner)
                d = descriptor(data)
        except (zipfile.BadZipFile, ValueError, KeyError) as e:
            raise SystemExit(f"{p['repo']} {tag}: {ast['name']}: {e}")
        if d.get("id") != p["id"]:
            raise SystemExit(f"{p['repo']} {tag}: {ast['name']} has id {d.get('id')!r}, expected {p['id']!r}")
        files.append(("packages/" + p["file"], data))
        print(f"{p['name']:<18} {tag:<16} {ast['name']} ({len(data) // 1024} KiB){'  checked against SHA256SUMS' if want else ''}")

    with open(os.path.join(a.out, "versions.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(versions) + "\n")
    if a.check_only:
        print(open(os.path.join(a.out, "versions.txt")).read(), end="")
        return

    # the stick's own descriptor: NEMESIS Manager's Package Store, USB tab (type=list). The Store
    # reads [package.N] path/name/short-desc/published (StoreList.parseList) and shows each
    # package's version, compatibility and details from the zip itself.
    lines = ["[nemesis]", "version=1.1", "type=list", ""]
    for i, (p, tag, beta, published) in enumerate(rows):
        name = p["name"] + (" (beta)" if beta else "")
        lines += [f"[package.{i}]", f"path=packages/{p['file']}", f"name={ini_value(name)}",
                  f"short-desc={ini_value(p['short-desc'])}", f"published={published}", ""]
    today = datetime.date.today().isoformat()
    readme = ["Gen5W starter USB (" + today + ")", "",
              "1. Extract this zip to the top level of a USB drive (FAT32 or exFAT), so NEMESIS.data",
              "   and the packages folder are at the drive's root.",
              "2. With the car on and the head unit fully started, plug the drive in.",
              "3. NEMESIS Manager opens its Package Store on the drive's list: tick what you want,",
              "   then install. Needs NEMESIS 1.16 or newer.", "",
              "On the drive:"]
    for p, tag, beta, _ in rows:
        readme.append(f"  {p['name']} {tag}{' (beta)' if beta else ''}: https://github.com/{p['repo']}/releases/tag/{tag}")
    readme += ["", "Install options that use a file on the install drive (for example Evergreen's",
               "EVERGREEN-TRACE) are read from a drive with only that project's package: use the",
               "project's own USB download for those.", ""]

    stick = os.path.join(a.out, STICK)
    with zipfile.ZipFile(stick, "w", zipfile.ZIP_DEFLATED) as z:
        def add(name, data):
            zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))   # fixed time: same inputs, same zip
            zi.compress_type = zipfile.ZIP_STORED if name.endswith(".zip") else zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, data)
        add("NEMESIS.data", "\n".join(lines))
        add("README.txt", "\n".join(readme))
        for name, data in files:
            add(name, data)

    notes = ["One USB drive with these NEMESIS packages. Extract it to the root of a FAT32 or exFAT "
             "USB drive and plug it in with the head unit started: NEMESIS Manager's Package Store "
             "opens on the drive's list, where you tick what to install (NEMESIS 1.16 or newer).", "",
             "| Package | Version |", "|---|---|"]
    for p, tag, beta, _ in rows:
        notes.append(f"| {p['name']} | [{tag}](https://github.com/{p['repo']}/releases/tag/{tag}){' (beta)' if beta else ''} |")
    notes += ["", "Each project's newest full release, or its newest beta while it has none. "
              "Install options that need a file on the install drive: use that project's own USB download."]
    with open(os.path.join(a.out, "notes.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(notes) + "\n")
    print(f"wrote {stick} ({os.path.getsize(stick) // 1024} KiB)")


if __name__ == "__main__":
    sys.exit(main())
