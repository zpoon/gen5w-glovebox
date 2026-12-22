#!/usr/bin/env python3
"""Checks the page's zips for every choice of packages, and runs the drive's script against a
stand-in head unit (sh, and mksh as on the car when it's installed).
Usage: python3 tests/test.py <build.py's out dir>"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import build  # noqa: E402

out = os.path.abspath(sys.argv[1])
site = os.path.join(out, "site")
data = json.load(open(os.path.join(site, "data.json"), encoding="utf-8"))
pk = {p["key"]: p for p in data["packages"]}
fails = 0


def check(ok, what):
    global fails
    print(("ok    " if ok else "FAIL  ") + what)
    fails += not ok


# 1. the page's zips: whole, and the same text as build.py writes
tmp = tempfile.mkdtemp()
subprocess.run(["node", os.path.join(HERE, "tests", "zip.js"), site, tmp], check=True)
made = sorted(os.listdir(tmp))
check(len(made) == 2 ** len(pk) - 1, f"{len(made)} choices of packages")
for z in made:
    c = [pk[k] for k in z[:-4].split("-")]
    with zipfile.ZipFile(os.path.join(tmp, z)) as f:
        ok = f.testzip() is None
        got = {n: f.read(n) for n in f.namelist()}
    n = sum(1 << data["packages"].index(p) for p in c)
    want = {k: v.encode() for k, v in build.stick_files(c, f"id{n}", data["date"]).items()}
    if len(c) > 1:
        want["NEMESIS.sh"] = open(os.path.join(HERE, "stick", "NEMESIS.sh"), "rb").read()
    for p in c:
        want["packages/" + p["file"]] = open(os.path.join(site, "packages", p["file"]), "rb").read()
    check(ok and got == want and b"\r" not in want.get("NEMESIS.sh", b""), z + ": the page's drive is build.py's")
    if pk["evergreen"] in c:
        check(b"wireless.carplay.aa.zip" in got["NEMESIS.data"], z + ": NEMESIS.data names Evergreen's file (its option files work)")

# 2. the script against a stand-in: `nemesis` answers from files, `am` keeps the toasts
FAKE = r'''#!/bin/sh
S=$GS_DATA/fake
case "$1" in
pkg-info)
    f=${2##*/}; id=${f%.zip}
    echo "id=$id"; echo "package-version=9"
    if [ -f "$S/have.$id" ]; then echo "installed=1"; echo "installed-version=$(cat "$S/have.$id")"
    else echo "installed=0"; echo "installed-version="; fi
    echo "compat=$(cat "$S/compat.$id" 2>/dev/null || echo full)" ;;
install)
    cat > /dev/null   # an install that reads standard input
    for a in "$@"; do z=$a; done
    f=${z##*/}; id=${f%.zip}
    echo "$*" >> "$S/calls"
    [ -f "$S/rc.$id" ] && exit "$(cat "$S/rc.$id")"
    while IFS='|' read -r k file i n v b; do
        [ "$file" = "$f" ] || continue
        echo "$v" > "$S/have.$id"; mkdir -p "$GS_DATA/apps/$i"; [ -n "$b" ] && echo "$b" > "$GS_DATA/apps/$i/BUILD"
    done < STICK
    [ "$id" = wireless.carplay.aa ] && kill -9 $PPID   # Evergreen restarts the head unit
    exit 0 ;;
ui) echo "$3" > "$S/error" ;;
esac
'''


class Unit:
    def __init__(self, shell, keys):
        self.shell, self.dir = shell, tempfile.mkdtemp()
        self.usb, self.data, self.bin = (os.path.join(self.dir, d) for d in ("usb", "data", "bin"))
        self.fake = os.path.join(self.data, "fake")
        for d in (self.usb, self.fake, self.bin):
            os.makedirs(d)
        for name, text in (("nemesis", FAKE), ("am", '#!/bin/sh\necho "$6" >> "$GS_DATA/fake/toasts"\n')):
            p = os.path.join(self.bin, name)
            open(p, "w").write(text)
            os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR)
        self.stick(keys)

    def stick(self, keys):
        shutil.rmtree(self.usb)
        with zipfile.ZipFile(os.path.join(tmp, keys + ".zip")) as z:
            z.extractall(self.usb)

    def set(self, name, text):
        open(os.path.join(self.fake, name), "w").write(text)

    def read(self, name):
        p = os.path.join(self.fake, name)
        return open(p).read() if os.path.exists(p) else ""

    def run(self):
        for f in ("calls", "toasts", "error"):
            if os.path.exists(os.path.join(self.fake, f)):
                os.remove(os.path.join(self.fake, f))
        env = {"GS_PATH": self.bin + ":/usr/bin:/bin", "GS_LIB": "", "GS_NEMESIS": os.path.join(self.bin, "nemesis"),
               "GS_DATA": self.data, "PATH": "/usr/bin:/bin"}
        r = subprocess.run([self.shell, "NEMESIS.sh"], cwd=self.usb, env=env, capture_output=True, text=True, timeout=60)
        self.said = r.stdout + r.stderr
        return r.returncode

    def calls(self):
        return [c.split("packages/")[1] + (" --update" if "--update" in c else "") for c in self.read("calls").splitlines()]


W, K, E = "battery.watchdog.zip", "kilowatch.zip", "wireless.carplay.aa.zip"
ALL = "watchdog-kilowatch-evergreen"
for shell in [s for s in ("sh", "mksh") if shutil.which(s)]:
    def t(ok, what, u):
        check(ok, f"{shell}: {what}")
        if not ok:
            print(u.said, u.calls(), u.read("toasts"))
    u = Unit(shell, ALL)
    rc = u.run()
    t(u.calls() == [W, K, E] and rc != 0, "all three install in order, the head unit restarting during Evergreen", u)
    t("(1 of 3)" in u.read("toasts") and "(3 of 3)" in u.read("toasts"), "a message for each", u)
    t(u.run() == 0 and u.calls() == [], "the same drive after the restart: nothing installed again", u)

    u = Unit(shell, "watchdog-kilowatch")
    t(u.run() == 0 and u.calls() == [W, K], "two without Evergreen: both, and it ends well", u)

    u = Unit(shell, ALL)
    u.set("compat.kilowatch", "incompatible")
    u.run()
    t(u.calls() == [W, E] and "isn't made for this car" in u.read("toasts"), "a package not for this car is skipped, the rest go on", u)

    u = Unit(shell, ALL)
    u.set("compat.wireless.carplay.aa", "partial")
    u.run()
    t(u.calls() == [W, K, E], "partly compatible (Evergreen's basic mode) is still installed", u)

    u = Unit(shell, "watchdog-kilowatch")
    u.set("rc.battery.watchdog", "23")
    t(u.run() == 1 and u.calls() == [W, K] and "conflicts" in u.read("toasts") and "Battery Watchdog" in u.read("error"),
      "one that fails is named, the other still installs, and it ends as failed", u)

    u = Unit(shell, "watchdog-kilowatch")
    u.set("have.battery.watchdog", "0.7.10")
    u.set("have.kilowatch", "0.0.9")
    t(u.run() == 0 and u.calls() == [W + " --update", K + " --update"], "older versions are updated", u)
    u.stick("watchdog-kilowatch")
    u.set("have.battery.watchdog", "10.0")
    t(u.run() == 0 and u.calls() == [], "newer or the same: left alone", u)
    u.set("have.kilowatch", pk["kilowatch"]["version"] + ".57")
    t(u.run() == 0 and u.calls() == [K + " --update"], "a test build is replaced by its full release", u)

    u = Unit(shell, ALL)
    for i, k in (("battery.watchdog", "watchdog"), ("kilowatch", "kilowatch"), ("wireless.carplay.aa", "evergreen")):
        u.set("have." + i, pk[k]["version"])
    d = os.path.join(u.data, "apps", "wireless.carplay.aa")
    os.makedirs(d)
    open(os.path.join(d, "BUILD"), "w").write("beta 2026-01-01\n")
    u.run()
    t(u.calls() == [E + " --update"], "an Evergreen beta with the release's version is replaced", u)
    u = Unit(shell, ALL)
    for i, k in (("battery.watchdog", "watchdog"), ("kilowatch", "kilowatch"), ("wireless.carplay.aa", "evergreen")):
        u.set("have." + i, pk[k]["version"])
    d = os.path.join(u.data, "apps", "wireless.carplay.aa")
    os.makedirs(d)
    open(os.path.join(d, "BUILD"), "w").write(pk["evergreen"]["build"] + "\n")
    t(u.run() == 0 and u.calls() == [], "everything there already: nothing to do", u)
    open(os.path.join(u.usb, "EVERGREEN-NO-EV"), "w").close()
    u.run()
    t(u.calls() == [E + " --update"], "an Evergreen option file on the drive installs it again", u)
    t(u.run() == 0 and u.calls() == [], "but only once per drive", u)

    u = Unit(shell, "watchdog-kilowatch")
    os.remove(os.path.join(u.usb, "packages", K))
    t(u.run() == 1 and u.calls() == [W] and "extract the zip again" in u.said, "a file missing from the drive is reported", u)

print("all passed" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
