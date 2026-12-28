#!/usr/bin/env python3
"""Builds the Gen5W Glovebox: the web page where people pick packages, and the
ready-made drive with all of them.

A package with a "tag" in packages.json (someone else's) is that exact file, checked against its
sha256. For the others it takes the newest full release, or the newest beta while
the project has none, downloads that release's NEMESIS package zip through GitHub's REST API,
checks it against the release's SHA256SUMS when there is one and checks the zip's own
NEMESIS.data id, then writes:

  out/site/                   the page (site/ here, plus data.json, packages/, icons/), for GitHub Pages
  out/gen5w-glovebox-usb.zip   the drive with every package (extract to the root of a USB drive)
                              (only the packages of this repo's owner)
  out/sources/                with --sources: the source code of the other people's packages
  out/versions.txt            one line per package: name, version, source release
  out/notes.md                the release notes

A package with "hmgapi" also has its HMG-API mod taken from the same release, for the page's drive
for HMG-API.

site/stick.js writes the same drives in the browser for any choice of packages; stick_files()
and hmgapi_files() here must stay the same as its stickFiles() and hmgapiFiles() (tests/test.py
compares them).
Python standard library only. GITHUB_TOKEN is used when set (higher rate limit).
Usage: python3 -I build.py [--out DIR] [--check-only] [--sources]
"""
import argparse
import datetime
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import urllib.request
import zipfile

API = "https://api.github.com"
HERE = os.path.dirname(os.path.abspath(__file__))
STICK = "gen5w-glovebox-usb.zip"


def get(url, accept="application/vnd.github+json", api=True):
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "gen5w-glovebox",
                                               "X-GitHub-Api-Version": "2022-11-28"})
    tok = os.environ.get("GITHUB_TOKEN")
    if tok and api:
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


def read_member(data, name):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        try:
            return z.read(name)
        except KeyError:
            return None


def hmgapi_mod(data, want_id, tag):
    """checks a signed HMG-API mod zip: the id, and the same version as the release; returns the HMG-API version it needs"""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        if "mod.json" not in names or "META-HMGAPI/signature" not in names:
            raise ValueError("not a signed HMG-API mod")
        mod = json.loads(z.read("mod.json").decode("utf-8"))
    if mod.get("id") != want_id:
        raise ValueError(f"the mod has id {mod.get('id')!r}, expected {want_id!r}")
    if mod.get("version") != tag.removeprefix("v"):
        raise ValueError(f"the mod is version {mod.get('version')!r}, the release {tag}")
    needs = re.fullmatch(r">=\s*([0-9]+(?:\.[0-9]+)*)", mod.get("hmgapi", ""))
    if not needs:
        raise ValueError(f"needs HMG-API {mod.get('hmgapi')!r}: not a version this can show")
    return needs.group(1)


def restart(p):
    return "self" if p["restarts"] else "needs" if p["needsRestart"] else "no"


def notice(pkgs, name=lambda p: p["file"]):
    """LICENSES/NOTICE.txt: whose each package is, its licence and its source code"""
    r = ["Each package on this drive is its author's own, unchanged, under its own licence.",
         "The licence texts are in this folder.", ""]
    for p in pkgs:
        r += [f"{p['name']} {p['tag']} ({name(p)})", "  " + p["copyright"],
              "  Licence: " + ", ".join(x + ".txt" for x in p["licence"]),
              f"  Source code: https://github.com/{p['repo']}/tree/{p['tag']}"]
        if p["author"]:
            r.append("  A copy of the source code: https://github.com/zpoon/gen5w-glovebox/releases")
        r.append("")
    return "\n".join(r)


def stick_files(pkgs, stick_id, date):
    """the drive's own files (name -> text) for these packages, in install order"""
    paths = ["packages/" + p["file"] for p in pkgs]
    out = {}
    if len(pkgs) == 1:   # NEMESIS's own install, with its own prompts and progress
        out["NEMESIS.data"] = f"[nemesis]\nversion=1.0\ntype=install\npath={paths[0]}\n"
    else:
        # the comment names the packages: Evergreen looks for its file name here before it reads option files
        out["NEMESIS.data"] = ("[nemesis]\nversion=1.0\ntype=execute\npath=NEMESIS.sh\n# installs: "
                               + ", ".join(paths) + "\n")
        out["STICK"] = f"stick {stick_id}\n" + "".join(
            "|".join(["package", p["file"], p["id"], p["name"], p["version"], restart(p), p["build"]]) + "\n" for p in pkgs)
    last = pkgs[-1]
    r = [f"Gen5W Glovebox ({date})", "",
         "1. Extract this zip to the top level of a USB drive (FAT32 or exFAT), so NEMESIS.data",
         "   and the packages folder are at the drive's root.",
         "2. Park, with the car on and the head unit fully started, then plug the drive in.",
         "3. Answer Yes. " + ("NEMESIS installs " + last["name"] + "." if len(pkgs) == 1 else
                              "Everything on the drive is installed, one after the other.")]
    if last["restarts"]:
        r += ["4. The head unit restarts at the end. Take the drive out while it restarts."]
    elif any(p["needsRestart"] for p in pkgs):
        r += ["4. Restart the head unit when it's done: choose Restart Now if NEMESIS asks. Then take the drive out."]
    r += ["", "Leave the drive in until it's done. You need NEMESIS on the head unit already.", "", "On the drive:"]
    r += [f"  {p['name']} {p['tag']}: https://github.com/{p['repo']}/releases/tag/{p['tag']}"
          + (f" (by {p['author']})" if p["author"] else "") for p in pkgs]
    out["README.txt"] = "\n".join(r) + "\n"
    out["LICENSES/NOTICE.txt"] = notice(pkgs)
    return out


def hmgapi_files(pkgs, date):
    """the same for a drive for HMG-API: its app installs the mods in HMGAPI/updates"""
    needs = max((p["hmgapi"]["needs"] for p in pkgs), key=lambda v: [int(x) for x in v.split(".")])
    r = [f"Gen5W Glovebox for HMG-API ({date})", "",
         "1. Extract this zip to the top level of a USB drive (FAT32 or exFAT), so the HMGAPI folder",
         "   is at the drive's root.",
         "2. Park, with the car on and the head unit fully started, then plug the drive in.",
         "3. Open the HMG-API app and tap Check USB updates.",
         "4. Tap " + " and ".join(p["name"] for p in pkgs) + " to install, then go back and tap Apply changes.",
         "", f"You need HMG-API {needs} or newer on the head unit already.",
         "Have the NEMESIS version of one of these? Uninstall it in NEMESIS Manager first.", "", "On the drive:"]
    r += [f"  {p['name']} {p['tag']}: https://github.com/{p['repo']}/releases/tag/{p['tag']}" for p in pkgs]
    return {"README.txt": "\n".join(r) + "\n", "LICENSES/NOTICE.txt": notice(pkgs, lambda p: p["hmgapi"]["file"])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    ap.add_argument("--check-only", action="store_true", help="pick the releases and write versions.txt, download nothing")
    ap.add_argument("--sources", action="store_true", help="also keep the source code of other people's packages (needs git)")
    a = ap.parse_args()
    a.out = os.path.abspath(a.out)
    with open(os.path.join(HERE, "packages.json"), encoding="utf-8") as f:
        cfg = json.load(f)["packages"]
    if any(p["restarts"] for p in cfg[:-1]):
        raise SystemExit("packages.json: a package that restarts the head unit has to be last")
    os.makedirs(a.out, exist_ok=True)

    pkgs, blobs, mods, versions = [], {}, {}, []
    for p in cfg:
        other = "tag" in p
        if other:
            beta, tag, name = False, p["tag"], p["download"]
            url, published = f"https://github.com/{p['repo']}/releases/download/{tag}/{name}", p["published"]
        else:
            rel, beta = pick(p["repo"])
            ast = asset(rel, p["asset"], p["repo"])
            tag, name, url = rel["tag_name"], ast["name"], ast["url"]
            published = (rel.get("published_at") or rel["created_at"])[:10]
        versions.append(f"{p['name']}\t{tag}\thttps://github.com/{p['repo']}/releases/tag/{tag}")
        if a.check_only:
            continue
        data = get(url, "application/octet-stream", api=not other)
        want = p["sha256"] if other else sums(rel).get(name)
        if want and want != hashlib.sha256(data).hexdigest():
            raise SystemExit(f"{p['repo']} {tag}: {name} doesn't match its SHA256")
        try:
            d = descriptor(data)
            if d.get("type") == "install" and d.get("path"):   # a USB bundle: the package is inside it
                inner = d["path"]
                if inner.startswith("/") or ".." in inner:
                    raise ValueError("bad path in the bundle: " + inner)
                data = read_member(data, inner)
                if data is None:
                    raise ValueError("the bundle has no " + inner)
                d = descriptor(data)
        except (zipfile.BadZipFile, ValueError) as e:
            raise SystemExit(f"{p['repo']} {tag}: {name}: {e}")
        if d.get("id") != p["id"]:
            raise SystemExit(f"{p['repo']} {tag}: {name} has id {d.get('id')!r}, expected {p['id']!r}")
        version = d.get("package-version", "")
        if not re.fullmatch(r"[0-9]+(\.[0-9]+)*", version):
            raise SystemExit(f"{p['repo']} {tag}: package-version {version!r} isn't a dotted number")
        build = (read_member(data, "BUILD") or b"").decode("utf-8", "replace").strip().splitlines()
        build = build[0].strip() if build else ""
        if "|" in build:
            raise SystemExit(f"{p['repo']} {tag}: BUILD has a |")
        icon = read_member(data, d.get("favicon", "favicon.png"))
        mod = None
        if "hmgapi" in p:   # from the same release, so both drives have the same version
            ma = asset(rel, p["hmgapi"]["asset"], p["repo"])
            md = get(ma["url"], "application/octet-stream")
            mwant = sums(rel).get(ma["name"])
            if mwant and mwant != hashlib.sha256(md).hexdigest():
                raise SystemExit(f"{p['repo']} {tag}: {ma['name']} doesn't match its SHA256")
            try:
                needs = hmgapi_mod(md, p["hmgapi"]["id"], tag)
            except (zipfile.BadZipFile, ValueError) as e:
                raise SystemExit(f"{p['repo']} {tag}: {ma['name']}: {e}")
            mod = {"file": ma["name"], "needs": needs, "size": len(md), "sha256": hashlib.sha256(md).hexdigest()}
            mods[ma["name"]] = md
        pkgs.append({k: p[k] for k in ("key", "repo", "file", "id", "name", "what", "cars", "restarts")}
                    | {"carsLink": p.get("carsLink", ""), "tag": tag, "beta": beta, "version": version, "build": build,
                       "published": published, "licence": p["licence"], "needsRestart": p.get("needsRestart", False),
                       "author": p.get("author", ""), "copyright": p["copyright"],
                       "warn": p.get("warn", ""), "warnLink": p.get("warnLink", ""), "warnText": p.get("warnText", ""),
                       "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "icon": icon is not None,
                       "hmgapi": mod})
        blobs[p["key"]] = (data, icon)
        print(f"{p['name']:<18} {tag:<16} {name} ({len(data) // 1024} KiB){'  checked' if want else ''}")
        if other and a.sources:   # so its source stays available with our copy, whatever happens to its repo
            src = os.path.join(a.out, "sources")
            os.makedirs(src, exist_ok=True)
            tree = os.path.join(src, "tree")
            shutil.rmtree(tree, ignore_errors=True)
            subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", tag, "--", f"https://github.com/{p['repo']}", tree], check=True)
            top = f"{p['repo'].split('/')[1]}-{tag}"
            subprocess.run(["git", "-C", tree, "archive", "--format=tar.gz", f"--prefix={top}/", "-o",
                            os.path.join(src, f"source-{top}.tar.gz"), "HEAD"], check=True)
            shutil.rmtree(tree)

    with open(os.path.join(a.out, "versions.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(versions) + "\n")
    if a.check_only:
        print("\n".join(versions))
        return

    # the page
    site = os.path.join(a.out, "site")
    shutil.rmtree(site, ignore_errors=True)
    shutil.copytree(os.path.join(HERE, "site"), site)
    # each file's hash in its address: a browser never runs an older saved script with a newer page
    index = os.path.join(site, "index.html")
    with open(index, encoding="utf-8") as f:
        html = f.read()
    for name in ("style.css", "stick.js", "app.js"):
        with open(os.path.join(site, name), "rb") as f:
            v = hashlib.sha256(f.read()).hexdigest()[:12]
        if html.count(f'="{name}"') != 1:
            raise SystemExit(f"site/index.html: expected one link to {name}")
        html = html.replace(f'="{name}"', f'="{name}?{v}"')
    with open(index, "w", encoding="utf-8") as f:
        f.write(html)
    shutil.copy(os.path.join(HERE, "stick", "NEMESIS.sh"), site)
    shutil.copytree(os.path.join(HERE, "licenses"), os.path.join(site, "licenses"))
    for sub in ("packages", "icons"):
        os.makedirs(os.path.join(site, sub))
    for p in pkgs:
        data, icon = blobs[p["key"]]
        with open(os.path.join(site, "packages", p["file"]), "wb") as f:
            f.write(data)
        if icon:
            with open(os.path.join(site, "icons", p["key"] + ".png"), "wb") as f:
                f.write(icon)
    for name, md in mods.items():
        with open(os.path.join(site, "packages", name), "wb") as f:
            f.write(md)
    today = datetime.date.today().isoformat()
    with open(os.path.join(site, "data.json"), "w", encoding="utf-8") as f:
        json.dump({"date": today, "packages": pkgs}, f, indent=1)

    # the ready-made drive with all of them
    everything, pkgs = pkgs, [p for p in pkgs if not p["author"]]
    stick_id = hashlib.sha256("".join(p["sha256"] for p in pkgs).encode()).hexdigest()[:16]
    files = {k: v.encode() for k, v in stick_files(pkgs, stick_id, today).items()}
    with open(os.path.join(HERE, "stick", "NEMESIS.sh"), "rb") as f:
        files["NEMESIS.sh"] = f.read()
    for x in sorted({x for p in pkgs for x in p["licence"]}):
        with open(os.path.join(HERE, "licenses", x + ".txt"), "rb") as f:
            files[f"LICENSES/{x}.txt"] = f.read()
    for p in pkgs:
        files["packages/" + p["file"]] = blobs[p["key"]][0]
    with zipfile.ZipFile(os.path.join(a.out, STICK), "w") as z:
        for name, data in files.items():
            zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))   # fixed time: same inputs, same zip
            zi.compress_type = zipfile.ZIP_STORED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, data)

    page = os.environ.get("PAGE_URL", "https://zpoon.github.io/gen5w-glovebox/")
    notes = [f"**Pick exactly what you want at {page}**, including packages from other people.", "",
             "The zip here has Evergreen, Kilowatch and Battery Watchdog. Extract it to the top level of a FAT32 or exFAT USB drive, plug it in while "
             "parked with the head unit started, and answer Yes: everything is installed, and the head unit "
             "restarts at the end.", "", "| Package | Version |", "|---|---|"]
    notes += [f"| {p['name']} | [{p['tag']}](https://github.com/{p['repo']}/releases/tag/{p['tag']}){' (beta)' if p['beta'] else ''} |"
              for p in pkgs]
    others = [p for p in everything if p["author"]]
    if others:
        notes += ["", "Also on the page: " + ", ".join(
            f"[{p['name']} {p['tag']}](https://github.com/{p['repo']}/releases/tag/{p['tag']}) by {p['author']}" for p in others)
            + ". The `source-` files here are their source code."]
    with open(os.path.join(a.out, "notes.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(notes) + "\n")


if __name__ == "__main__":
    main()
