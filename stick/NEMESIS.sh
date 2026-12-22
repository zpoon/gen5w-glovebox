#!/system/bin/sh
# Gen5W Glovebox: installs every package on this drive after one Yes.
#
# NEMESIS runs this as root with the drive as the working folder (type=execute). STICK lists
# the packages in install order; one that restarts the head unit (Evergreen) is last. Each is
# installed by NEMESIS itself, with the same checks as from its Package Store: nothing here
# accepts a compatibility risk or forces an install. A package that doesn't fit the car, or is
# already there in this version or a newer one, is skipped. NEMESIS 1.17 and later get the whole
# list through NEMESIS's own install queue: a restart that a package asks for then waits until
# all of them are done (installed one by one, it would cut off the rest). Before 1.17 there is no
# queue and they are installed one after the other. Only the shell's own commands are
# used: the head unit has no sed, awk, head or cut.
export PATH=${GS_PATH:-/data/nemesis/bin:/sbin:/vendor/bin:/system/sbin:/system/bin:/system/xbin}
export LD_LIBRARY_PATH=${GS_LIB:-/vendor/lib:/system/lib}
N=${GS_NEMESIS:-/system/xbin/nemesis}
DATA=${GS_DATA:-/data/nemesis}
SEEN=$DATA/state/gen5w-glovebox.seen     # the last drive that ran here
LOG=./glovebox-install.log

log() {
    echo "$1"
    echo "$1" >> "$LOG" 2>/dev/null
    echo "$1" >> "$DATA/gen5w-glovebox.log" 2>/dev/null
    true
}

toast() {
    am broadcast -a com.hkmc.intent.action.TOAST \
        -e com.hkmc.intent.extra.TOAST_MESSAGE "$1" \
        --ez com.hkmc.intent.extra.TOAST_POPUPSHOWING true >/dev/null 2>&1
    true
}

# newer <a> <b>: dotted number a is higher than b
newer() {
    local _a="$1." _b="$2." _x _y
    while [ -n "$_a$_b" ]; do
        _x=${_a%%.*}; _y=${_b%%.*}
        _a=${_a#*.}; _b=${_b#*.}
        [ -n "$_x" ] || _x=0
        [ -n "$_y" ] || _y=0
        case "$_x$_y" in *[!0-9]*) return 1 ;; esac
        [ "$_x" -gt "$_y" ] && return 0
        [ "$_x" -lt "$_y" ] && return 1
    done
    return 1
}

# info <zip>: sets HAVE (the installed version, empty when not installed) and COMPAT
info() {
    local _l
    HAVE=; COMPAT=; INST=0
    "$N" pkg-info "$1" > "$DATA/gen5w-glovebox.info" 2>/dev/null
    while read -r _l; do
        case "$_l" in
            installed=1) INST=1 ;;
            installed-version=*) HAVE=${_l#installed-version=} ;;
            compat=*) COMPAT=${_l#compat=} ;;
        esac
    done < "$DATA/gen5w-glovebox.info"
    rm -f "$DATA/gen5w-glovebox.info"
}

# current <id> <version> <build>: nothing to do for this package
current() {
    local _b=
    [ $INST = 1 ] || return 1
    newer "$HAVE" "$2" && {
        # a test build is <version>.<build number>: the full release replaces it
        case "$HAVE" in "$2".*) return 1 ;; esac
        return 0
    }
    [ "$HAVE" = "$2" ] || return 1
    [ "$AGAIN" = 1 ] && return 0          # this same drive already ran: never twice
    [ "$1" = wireless.carplay.aa ] && for _f in EVERGREEN-* LEAFIA-WIFI-CLIENT; do
        [ -f "$_f" ] && return 1          # an Evergreen option file: takes effect by installing again
    done
    if [ -n "$3" ]; then                  # a beta and its release can have the same version
        [ -f "$DATA/apps/$1/BUILD" ] && read -r _b < "$DATA/apps/$1/BUILD"
        [ "$_b" = "$3" ] || return 1
    fi
    return 0
}

# say_why <name> <exit code of nemesis install>
say_why() {
    local _y
    case $2 in
        20) _y="not marked as compatible with this car" ;;
        22) _y="it needs another package first" ;;
        23) _y="another installed package conflicts with it: uninstall that one first" ;;
        24) _y="it needs a newer NEMESIS" ;;
        *) _y="the install stopped (code $2)" ;;
    esac
    log "$1: NOT installed: $_y"
    toast "$1 was not installed: $_y."
    bad=1; missed="$missed $1"
}

# queue_state: reads NEMESIS's queue into the q_<job number> variables; BUSY=1 while a job of
# ours waits or runs, or a restart is about to happen
queue_state() {
    local _s _st _a _i _rc _x
    BUSY=0
    for _s in $JOBS; do eval "q_$_s=done"; done
    "$N" queue list > "$DATA/gen5w-glovebox.queue" 2>/dev/null
    while read -r _s _st _a _i _rc _x; do
        [ "$_s $_st" = "reboot requested" ] && { BUSY=1; continue; }
        case " $JOBS " in *" $_s "*) ;; *) continue ;; esac
        case "$_st" in
            queued|running) BUSY=1 ;;
            *) eval "q_$_s=${_rc#rc=}" ;;
        esac
    done < "$DATA/gen5w-glovebox.queue"
    rm -f "$DATA/gen5w-glovebox.queue"
}

mkdir -p "$DATA/state" 2>/dev/null
log "== Gen5W Glovebox ($(date 2>/dev/null))"
[ -x "$N" ] || { log "FAIL: $N is missing"; exit 1; }
[ -f STICK ] || { log "FAIL: STICK is missing: extract the zip again, to the top of the drive"; exit 1; }

read -r _w STICK_ID < STICK
AGAIN=0; _last=
[ -f "$SEEN" ] && read -r _last < "$SEEN"
[ -n "$STICK_ID" ] && [ "$_last" = "$STICK_ID" ] && AGAIN=1

total=0
while IFS='|' read -r kind _r; do [ "$kind" = package ] && total=$((total + 1)); done < STICK
[ $total -gt 0 ] || { log "FAIL: no packages listed in STICK"; exit 1; }

QUEUE=0; JOBS=; TOP=$PWD
"$N" queue list >/dev/null 2>&1 && QUEUE=1

n=0; bad=0; missed=; did=0; later=0
# file descriptor 3: the installs may read standard input
while IFS='|' read -r kind file id name version restart build <&3; do
    [ "$kind" = package ] || continue
    n=$((n + 1))
    if [ ! -f "packages/$file" ]; then
        log "$name: packages/$file is missing: extract the zip again"
        bad=1; missed="$missed $name"
        continue
    fi
    info "packages/$file"
    if [ "$COMPAT" = incompatible ]; then
        log "$name: not for this car, skipped"
        toast "$name isn't made for this car, so it was skipped."
        continue
    fi
    if current "$id" "$version" "$build"; then
        log "$name: $HAVE is already installed, skipped"
        continue
    fi
    # written first: a package that restarts the head unit doesn't come back here
    echo "$STICK_ID" > "$SEEN" 2>/dev/null
    sync
    if [ $QUEUE = 1 ]; then
        # from / and without the drive's files open: the queue runs on by itself, and Android
        # would stop it when the drive comes out
        ( cd / && exec "$N" queue add "$TOP/packages/$file" ) > "$DATA/gen5w-glovebox.add" 2>&1 < /dev/null 3<&-
        rc=$?; _w=; _s=
        read -r _w _s _x < "$DATA/gen5w-glovebox.add"
        [ $rc = 0 ] || log "$(cat "$DATA/gen5w-glovebox.add")"
        rm -f "$DATA/gen5w-glovebox.add"
        case "$rc$_w$_s" in
            0queued*[!0-9]*) rc=1 ;;
            0queued?*) ;;
            *) [ $rc = 0 ] && rc=1 ;;
        esac
        if [ $rc = 0 ]; then
            log "$name $version: queued"
            JOBS="$JOBS $_s"; eval "name_$_s=\$name"
        elif [ $rc = 6 ]; then
            log "$name: NOT installed: not enough free space"
            toast "$name was not installed: not enough free space."
            bad=1; missed="$missed $name"
        else
            say_why "$name" $rc
        fi
        continue
    fi
    log "$name $version: installing ($n of $total)"
    toast "Installing $name ($n of $total)..."
    _u=; [ $INST = 1 ] && _u=--update
    # shellcheck disable=SC2086 # empty means no argument
    "$N" install $_u "packages/$file" >> "$LOG" 2>&1 < /dev/null
    rc=$?
    if [ $rc = 0 ]; then
        did=1
        [ "$restart" = needs ] && later=1
        log "$name: installed"
    else
        say_why "$name" $rc
    fi
done 3< STICK

if [ -n "$JOBS" ]; then
    # Package Manager shows how it goes, as after NEMESIS's own USB install
    am start -n com.nemesis.manager/.PackageManagerActivity -f 0x10000000 >/dev/null 2>&1
    # stay until all are done, and through NEMESIS's restart countdown (this script ends with a
    # message of its own, which would cover it); at most an hour
    _t=0
    while queue_state; [ $BUSY = 1 ] && [ $_t -lt ${GS_WAIT:-1200} ]; do sleep ${GS_SLEEP:-3}; _t=$((_t + 1)); done
    for _s in $JOBS; do
        eval "_rc=\$q_$_s; name=\$name_$_s"
        if [ "$_rc" = done ]; then did=1; log "$name: installed"; else say_why "$name" "$_rc"; fi
    done
    [ $BUSY = 1 ] && log "NEMESIS was still busy when this script stopped waiting: see Package Manager."
fi
[ $later = 1 ] && { log "Restart the head unit to finish."; toast "Restart the head unit to finish (parked)."; }

sync
if [ $bad = 1 ]; then
    log "Not installed:$missed. Details are above and in NEMESIS Manager > Logs."
    "$N" ui error "Not installed:$missed. See glovebox-install.log on the drive." >/dev/null 2>&1
    exit 1
fi
if [ $did = 1 ]; then log "Done."; else log "Nothing to install: all up to date."; toast "Everything on this drive is already installed."; fi
exit 0
