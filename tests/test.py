#!/usr/bin/env python3
"""Checks the page's zips for every choice of packages, and runs the drive's script against a
stand-in head unit (sh, and mksh as on the car when it's installed).
Usage: python3 tests/test.py <build.py's out dir>"""
import hashlib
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
made = sorted(f for f in os.listdir(tmp) if f.endswith(".zip"))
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
    for x in {x for p in c for x in p["licence"]}:
        want[f"LICENSES/{x}.txt"] = open(os.path.join(HERE, "licenses", x + ".txt"), "rb").read()
    for p in c:
        want["packages/" + p["file"]] = open(os.path.join(site, "packages", p["file"]), "rb").read()
    check(ok and got == want and b"\r" not in want.get("NEMESIS.sh", b""), z + ": the page's drive is build.py's")
    if pk["evergreen"] in c:
        check(b"wireless.carplay.aa.zip" in got["NEMESIS.data"], z + ": NEMESIS.data names Evergreen's file (its option files work)")

# the page asks for its scripts and style by their hash
page = open(os.path.join(site, "index.html"), encoding="utf-8").read()
for name in ("style.css", "stick.js", "app.js"):
    check(f'="{name}?{hashlib.sha256(open(os.path.join(site, name), "rb").read()).hexdigest()[:12]}"' in page, name + ": its hash is in its address")

# the drives for HMG-API: only its mods, where its app looks, in the same version as the NEMESIS package
mods = [p for p in data["packages"] if p["hmgapi"]]
made = sorted(os.listdir(os.path.join(tmp, "hmgapi")))
check([p["key"] for p in mods] == ["watchdog", "kilowatch"] and len(made) == 3, f"{len(made)} choices for HMG-API")
for z in made:
    c = [pk[k] for k in z[:-4].split("-")]
    with zipfile.ZipFile(os.path.join(tmp, "hmgapi", z)) as f:
        ok = f.testzip() is None
        got = {n: f.read(n) for n in f.namelist()}
    want = {k: v.encode() for k, v in build.hmgapi_files(c, data["date"]).items()}
    for x in {x for p in c for x in p["licence"]}:
        want[f"LICENSES/{x}.txt"] = open(os.path.join(HERE, "licenses", x + ".txt"), "rb").read()
    for p in c:
        want["HMGAPI/updates/" + p["hmgapi"]["file"]] = open(os.path.join(site, "packages", p["hmgapi"]["file"]), "rb").read()
    check(ok and got == want and "NEMESIS.data" not in got, "HMG-API " + z + ": the page's drive is build.py's, and nothing for NEMESIS")
    for p in c:
        check(build.hmgapi_mod(got["HMGAPI/updates/" + p["hmgapi"]["file"]], p["hmgapi"]["file"].rsplit("-" + p["tag"][1:], 1)[0], p["tag"]) == p["hmgapi"]["needs"],
              f"HMG-API {z}: {p['name']} {p['tag']}, a signed mod")

with zipfile.ZipFile(os.path.join(out, build.STICK)) as f:
    names = f.namelist()
check(all(("packages/" + p["file"] in names) == (not p["author"]) for p in pk.values()), "the ready-made drive has only the owner's packages")
check(all(p["tag"] and p["sha256"] and p["licence"] and p["copyright"] for p in pk.values()), "every package has a version, sha256, licence and copyright line")

# 2. the script against a stand-in: `nemesis` answers from files, `am` keeps the toasts. With a file
#    "queue" it is NEMESIS 1.17: jobs run one per `queue list`, and a restart waits for the last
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
    while IFS='|' read -r k file i n v r b; do
        [ "$file" = "$f" ] || continue
        echo "$v" > "$S/have.$id"; mkdir -p "$GS_DATA/apps/$i"; [ -n "$b" ] && echo "$b" > "$GS_DATA/apps/$i/BUILD"
    done < STICK
    [ "$id" = wireless.carplay.aa ] && kill -9 $PPID   # Evergreen restarts the head unit
    exit 0 ;;
queue)
    [ -f "$S/queue" ] || exit 1   # before 1.17: no such command
    case "$2" in
    add)
        [ "$PWD" = / ] || { echo "started from the drive" >> "$S/calls"; exit 1; }
        [ -f "$3" ] || exit 1
        [ -f "$S/addrc" ] && { echo "not enough free space"; exit "$(cat "$S/addrc")"; }
        s=$(($(cat "$S/seq" 2>/dev/null || echo 0) + 1)); echo $s > "$S/seq"
        f=${3##*/}; echo "$s ${f%.zip} queued 0" >> "$S/jobs"; echo "queue packages/$f" >> "$S/calls"
        echo "queued $s ${f%.zip}" ;;
    list)
        [ -f "$S/jobs" ] || exit 0
        ran=0; : > "$S/jobs.new"; echo "7 failed install other.one rc=5 unclean=0"
        while read -r s id st rc; do
            if [ $st = queued ] && [ $ran = 0 ]; then
                ran=1; rc=$(cat "$S/rc.$id" 2>/dev/null || echo 0)
                [ $rc = 0 ] && { echo 9 > "$S/have.$id"; case $id in eqengine|wireless.carplay.aa) : > "$S/asked" ;; esac; echo "$s done" >> "$S/order"; continue; }
                st=failed
            fi
            echo "$s $id $st $rc" >> "$S/jobs.new"; echo "$s $st install $id rc=$rc unclean=0"
        done < "$S/jobs"
        mv "$S/jobs.new" "$S/jobs"
        [ -f "$S/asked" ] && { echo "reboot requested"; grep -q queued "$S/jobs" || { rm "$S/asked"; echo "restart" >> "$S/order"; }; } ;;
    esac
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
               "GS_DATA": self.data, "GS_SLEEP": "0", "GS_WAIT": "30", "PATH": "/usr/bin:/bin"}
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

    P, Q = "bluetooth.pan.zip", "eqengine.zip"
    FIVE = "watchdog-kilowatch-pan-eq-evergreen"
    u = Unit(shell, FIVE)
    u.run()
    t(u.calls() == [W, K, P, Q, E], "before NEMESIS 1.17: all five in order, Evergreen last", u)
    u = Unit(shell, "kilowatch-eq")
    t(u.run() == 0 and u.calls() == [K, Q] and "Restart the head unit" in u.read("toasts"), "EQ Engine without Evergreen, before 1.17: asks for a restart", u)

    u = Unit(shell, FIVE)
    u.set("queue", "")
    t(u.run() == 0 and u.calls() == [W, K, P, Q, E] and u.read("order").splitlines() == ["1 done", "2 done", "3 done", "4 done", "5 done", "restart"],
      "NEMESIS 1.17: all five queued, one restart after the last", u)
    t("Restart the head unit" not in u.read("toasts"), "NEMESIS 1.17 asks for the restart itself", u)
    t(u.said.count(": installed") == 5, "all five logged as installed", u)
    u = Unit(shell, FIVE)
    u.set("queue", "")
    u.set("rc.kilowatch", "23")
    u.set("rc.eqengine", "22")
    t(u.run() == 1 and u.said.count(": installed") == 3 and "Kilowatch was not installed: another" in u.read("toasts")
      and "Kilowatch EQ Engine" in u.read("error"), "NEMESIS 1.17: failed ones are named, the others install", u)
    u = Unit(shell, "watchdog-kilowatch")
    u.set("queue", "")
    u.set("addrc", "6")
    t(u.run() == 1 and "free space" in u.read("toasts"), "NEMESIS 1.17: no room for the packages", u)

print("all passed" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
