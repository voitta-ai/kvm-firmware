#!/bin/sh
# Voitta set-up for a GL.iNet Comet Pro (GL-RM10). This runs ON THE KVM, as root, from the folder it was copied in.
#
#   sh setup.sh install CLIENT.conf [--routes "10.8.0.0/24, 10.9.0.0/24"] [--any-firmware] [--keep-mouse]
#   sh setup.sh check
#   sh setup.sh wifi            networks on standard input: a name line, then its password line; one or two networks
#   sh setup.sh wifi clear
#   sh setup.sh uninstall
#
# install: the WireGuard tunnel (always on, started at boot), the Voitta screen, and a relative mouse.
# It does not reboot. The mouse setting needs one reboot to take effect; `check` says so until then.
# Everything it writes is under /etc/kvmd/user (kept across reboots and firmware updates) plus /etc/kvmd/override.yaml.
# GL's files it changes are saved once in /etc/kvmd/user/voitta/gl-originals/ and put back by `uninstall`.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
U=/etc/kvmd/user
WG=$U/wireguard/wg0.conf
ORIG=$U/voitta/gl-originals
WIFI=$U/connman/voitta-wifi.config
OVERRIDE=/etc/kvmd/override.yaml
TESTED_FIRMWARE="V1.7.2"

die() { echo "STOP: $*" >&2; exit 1; }
say() { echo "$*"; }

# The value of a key in a WireGuard file, whatever the case of the key; empty when it is absent.
conf() { awk -F' *= *' -v k="$2" 'tolower($1) == tolower(k) { sub(/^[^=]*= */, ""); print; exit }' "$1" | tr -d '\r'; }

firmware() { sed -n 's/^RK_VERSION=//p' /etc/version 2>/dev/null; }

need_rm10() {
    grep -q '^RK_MODEL=RM10' /etc/version 2>/dev/null \
        || die "this is not a GL-RM10 (Comet Pro): /etc/version says '$(head -1 /etc/version 2>/dev/null)'. For a Comet Q use comet-q/."
    [ "$(id -u)" = 0 ] || die "run as root"
}

# The KVM's own networks (cable and Wi-Fi), one per line, as 192.168.1.0/24.
own_networks() {
    ip -4 -o addr show | awk '$2 != "lo" && $2 != "wg0" { print $4 }' | python3 -c '
import ipaddress, sys
for line in sys.stdin:
    print(ipaddress.ip_interface(line.strip()).network)'
}

cmd_install() {
    need_rm10
    file="" routes="" any_fw=0 keep_mouse=0
    while [ $# -gt 0 ]; do
        case "$1" in
            --routes) routes=$2; shift 2 ;;
            --any-firmware) any_fw=1; shift ;;
            --keep-mouse) keep_mouse=1; shift ;;
            -*) die "unknown option $1" ;;
            *) file=$1; shift ;;
        esac
    done
    [ -n "$file" ] && [ -f "$file" ] || die "give the WireGuard file: sh setup.sh install CLIENT.conf"

    fw=$(firmware)
    case "$fw" in
        "$TESTED_FIRMWARE"*) say "firmware $fw (tested)" ;;
        *) [ $any_fw = 1 ] || die "firmware is '$fw'; this was tested on $TESTED_FIRMWARE. Update the KVM (GUIDE.md, step 2), or add --any-firmware to go on anyway."
           say "firmware $fw (NOT the tested $TESTED_FIRMWARE; going on as asked)" ;;
    esac
    for t in wg wg-quick python3 connmanctl curl setsid; do
        command -v $t >/dev/null || die "the KVM has no '$t': not the firmware this was made for"
    done
    python3 -c 'import PIL' 2>/dev/null || die "the KVM's python3 has no PIL: not the firmware this was made for"

    addr=$(conf "$file" Address | cut -d, -f1); key=$(conf "$file" PrivateKey); peer=$(conf "$file" PublicKey)
    psk=$(conf "$file" PresharedKey); endpoint=$(conf "$file" Endpoint); mtu=$(conf "$file" MTU)
    [ -n "$addr" ] && [ -n "$key" ] && [ -n "$peer" ] && [ -n "$endpoint" ] \
        || die "$file lacks Address, PrivateKey, PublicKey or Endpoint"
    case "$addr" in */*) ;; *) die "Address in $file has no /length (expected like 10.8.0.5/24)" ;; esac

    # Only the VPN's own network goes through the tunnel, whatever the file's AllowedIPs say: the KVM keeps its own
    # internet connection, and a full tunnel (0.0.0.0/0) in the file is fine to hand over as it is.
    [ -n "$routes" ] || routes=$(python3 -c 'import ipaddress, sys; print(ipaddress.ip_interface(sys.argv[1]).network)' "$addr")
    clash=$(own_networks | python3 -c '
import ipaddress, sys
routes = [ipaddress.ip_network(r.strip(), strict=False) for r in sys.argv[1].split(",") if r.strip()]
for line in sys.stdin:
    n = ipaddress.ip_network(line.strip())
    for r in routes:
        if n.overlaps(r):
            print(f"{n} (the network this KVM is on) overlaps {r} (the VPN)")' "$routes" | sort -u | head -1)
    [ -z "$clash" ] || die "$clash. The tunnel would cut the KVM off from its own network. The VPN or the local network must use other addresses."

    mkdir -p $U/wireguard $U/scripts $U/voitta $ORIG
    chmod 700 $U/wireguard $U/scripts $U/voitta

    # an earlier tunnel (also under its older name) is stopped before its config is replaced
    for s in S90wireguard S90voitta-wg; do
        [ -x $U/scripts/$s ] && $U/scripts/$s stop >/dev/null 2>&1 || true
    done
    rm -f $U/scripts/S90wireguard
    [ -f $WG ] && cp -p $WG $WG.previous
    (
        umask 077
        {
            echo "[Interface]"
            echo "Address = $addr"
            echo "PrivateKey = $key"
            echo "MTU = ${mtu:-1420}"
            echo
            echo "[Peer]"
            echo "PublicKey = $peer"
            [ -z "$psk" ] || echo "PresharedKey = $psk"
            echo "Endpoint = $endpoint"
            echo "AllowedIPs = $routes"
            echo "PersistentKeepalive = 25"
        } > $WG.new
        mv $WG.new $WG
    )
    say "VPN: ${addr%%/*}, routes $routes, server $endpoint"

    install -m 755 "$HERE/S90voitta-wg" $U/scripts/S90voitta-wg
    install -m 755 "$HERE/S95voitta-screen" $U/scripts/S95voitta-screen
    install -m 755 "$HERE/voitta_screen.py" $U/voitta/voitta_screen.py

    # The mouse. GL's override.yaml is only comments; anything else in it was put there by someone and is left alone.
    if [ $keep_mouse = 1 ]; then
        say "mouse: left as it is (--keep-mouse)"
    elif grep -qE '^[[:space:]]*absolute:[[:space:]]*false' $OVERRIDE 2>/dev/null; then
        say "mouse: already relative"
    elif grep -qvE '^[[:space:]]*(#|$)' $OVERRIDE 2>/dev/null; then
        say "mouse: NOT changed: $OVERRIDE has settings of its own. Merge relative-mouse.yaml into it by hand."
    else
        [ -f $ORIG/override.yaml ] || { [ -f $OVERRIDE ] && cp -p $OVERRIDE $ORIG/override.yaml; }
        install -m 644 "$HERE/relative-mouse.yaml" $OVERRIDE
        : > /run/voitta-mouse-pending          # /run is emptied by a reboot
        say "mouse: relative from the next reboot"
    fi

    connmanctl enable wifi >/dev/null 2>&1 || true
    $U/scripts/S90voitta-wg start
    $U/scripts/S95voitta-screen start
    say "installed. The tunnel waits for a trusted clock, then connects: give it a minute, then run: sh setup.sh check"
    say "Reboot once (the mouse setting, and to prove it all starts by itself), then check again."
}

cmd_wifi() {
    need_rm10
    if [ "${1:-}" = clear ]; then
        rm -f $WIFI $U/voitta/wifi.choice
        [ -x $U/scripts/S95voitta-screen ] && $U/scripts/S95voitta-screen start
        say "Wi-Fi networks removed from the screen (a network it is on now stays until it is disconnected)"
        return
    fi
    # Names and passwords come on standard input, never as arguments: arguments show in the process list.
    IFS= read -r n1 || die "no network name on standard input"
    IFS= read -r p1 || die "no password line for '$n1'"
    n2="" p2=""
    if IFS= read -r n2 && [ -n "$n2" ]; then IFS= read -r p2 || die "no password line for '$n2'"; fi
    [ -n "$n1" ] && [ ${#p1} -ge 8 ] || die "a WPA password has at least 8 characters (open networks are not supported here)"
    [ -z "$n2" ] || [ ${#p2} -ge 8 ] || die "the second password is shorter than 8 characters"
    mkdir -p $U/connman
    (
        umask 077
        {
            printf '[service_voitta_wifi_1]\nType = wifi\nName = %s\nPassphrase = %s\n' "$n1" "$p1"
            [ -z "$n2" ] || printf '\n[service_voitta_wifi_2]\nType = wifi\nName = %s\nPassphrase = %s\n' "$n2" "$p2"
        } > $WIFI.new
        mv $WIFI.new $WIFI
    )
    connmanctl enable wifi >/dev/null 2>&1 || true
    # the first network is the chosen one: the screen joins it within a minute, and again after a reboot or a drop
    ( umask 077; printf '%s' "$n1" > $U/voitta/wifi.choice )
    [ -x $U/scripts/S95voitta-screen ] && $U/scripts/S95voitta-screen start
    say "Wi-Fi: '$n1'${n2:+ and '$n2'} are on the screen; joining '$n1'. Check in a minute: sh setup.sh check"
}

cmd_check() {
    need_rm10
    bad=0
    ok() { say "ok    $*"; }
    fail() { say "FAIL  $*"; bad=1; }
    note() { say "note  $*"; }

    fw=$(firmware)
    case "$fw" in "$TESTED_FIRMWARE"*) ok "firmware $fw" ;; *) note "firmware $fw (tested: $TESTED_FIRMWARE)" ;; esac
    [ -x $U/scripts/S90voitta-wg ] && [ -x $U/scripts/S95voitta-screen ] && [ -f $U/voitta/voitta_screen.py ] \
        && ok "boot scripts in place" || fail "boot scripts missing: run install"
    if [ -f $WG ]; then
        [ "$(stat -c %a $WG)" = 600 ] && ok "wg0.conf is private (mode 600)" || fail "wg0.conf is mode $(stat -c %a $WG), not 600"
        want=$(conf $WG Address | cut -d/ -f1)
        have=$(ip -4 -o addr show wg0 2>/dev/null | awk '{ print $4 }' | cut -d/ -f1)
        if [ -n "$have" ] && [ "$have" = "$want" ]; then
            ok "tunnel up as $have"
            last=$(wg show wg0 latest-handshakes 2>/dev/null | awk '{ print $2 }' | head -1)
            now=$(date +%s)
            if [ -z "$last" ] || [ "$last" = 0 ]; then fail "no handshake yet: the server does not answer (wrong key or peer not created? UDP blocked?)"
            elif [ $((now - last)) -le 180 ] && [ "$last" -le $((now + 60)) ]; then ok "handshake $((now - last)) s ago"
            else fail "last handshake $((now - last)) s ago: the tunnel is not passing traffic"; fi
            gw=$(python3 -c 'import ipaddress, sys; print(next(ipaddress.ip_interface(sys.argv[1]).network.hosts()))' "$(conf $WG Address | cut -d, -f1)")
            ping -c 1 -W 3 "$gw" >/dev/null 2>&1 && ok "the VPN's first address, $gw, answers" || note "$gw does not answer a ping (the server may not be at that address)"
        elif kill -0 "$(cat /run/wg0-watch.pid 2>/dev/null)" 2>/dev/null; then
            fail "tunnel not up yet: waiting for a trusted clock or the server. Wait a minute and check again."
        else
            fail "tunnel not running: /etc/kvmd/user/scripts/S90voitta-wg start"
        fi
    else
        fail "no $WG: run install"
    fi
    [ "$($U/scripts/S95voitta-screen status 2>/dev/null)" = running ] && ok "Voitta screen running" || fail "Voitta screen not running (log: /run/voitta-screen.log)"
    if grep -qE '^[[:space:]]*absolute:[[:space:]]*false' $OVERRIDE 2>/dev/null; then
        if [ -e /run/voitta-mouse-pending ]; then note "mouse: relative from the next reboot"; else ok "mouse relative"; fi
    else
        note "mouse: GL's default (absolute)"
    fi
    eth=$(ip -4 -o addr show eth0 2>/dev/null | awk '{ print $4 }'); wl=$(ip -4 -o addr show wlan0 2>/dev/null | awk '{ print $4 }')
    note "cable: ${eth:-none}   Wi-Fi: ${wl:-none}"
    [ -f $WIFI ] && note "Wi-Fi on the screen: $(sed -n 's/^Name = //p' $WIFI | tr '\n' ';')" || note "Wi-Fi on the screen: none set"
    [ $bad = 0 ] && say "ALL OK" || { say "NOT OK"; return 1; }
}

cmd_uninstall() {
    need_rm10
    for s in S95voitta-screen S90voitta-wg; do
        [ -x $U/scripts/$s ] && $U/scripts/$s stop >/dev/null 2>&1 || true
        rm -f $U/scripts/$s
    done
    rm -f $WG $WG.previous $WIFI $U/voitta/voitta_screen.py $U/voitta/wifi.choice $U/voitta/touch.json
    if [ -f $ORIG/override.yaml ]; then
        cp -p $ORIG/override.yaml $OVERRIDE && rm -f $ORIG/override.yaml
        rm -f /run/voitta-mouse-pending
        say "mouse: GL's setting is back from the next reboot"
    fi
    rmdir $ORIG $U/voitta 2>/dev/null || true
    say "uninstalled: GL's screen is back, the tunnel is gone. Reboot once."
}

case "${1:-}" in
    install) shift; cmd_install "$@" ;;
    check) cmd_check ;;
    wifi) shift; cmd_wifi "$@" ;;
    uninstall) cmd_uninstall ;;
    *) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
