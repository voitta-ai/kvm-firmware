#!/bin/sh
# Voitta set-up for a GL.iNet Comet Q (GL-RMQ1, the round screen). This runs ON THE KVM, as root, from the folder it
# was copied in. That folder must also hold the two programs from the release: wireguard-go and wgset (armv7).
#
#   sh setup.sh install CLIENT.conf [--routes "10.8.0.0/24, 10.9.0.0/24"]
#   sh setup.sh check
#   sh setup.sh pictures DIR    optional: the Voitta pictures made by make_logos.py, and the VPN line on the home screen
#   sh setup.sh uninstall
#
# install: the WireGuard tunnel (always on, started at boot) and the notes drive shown read-only to the computer.
# It does not reboot.
# Everything it writes is under /etc/kvmd/user (kept across reboots) and /userdata/media (the drive); `pictures` also
# replaces three of GL's pictures in /etc/rmq1-gui/picture, saving GL's own in /etc/kvmd/user/voitta/gl-originals/.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
U=/etc/kvmd/user
WG=$U/wireguard/wg0.conf
BIN=$U/voitta/bin
MEDIA=/userdata/media
PIC=/etc/rmq1-gui/picture
ORIG=$U/voitta/gl-originals

die() { echo "STOP: $*" >&2; exit 1; }
say() { echo "$*"; }
conf() { awk -F' *= *' -v k="$2" 'tolower($1) == tolower(k) { sub(/^[^=]*= */, ""); print; exit }' "$1" | tr -d '\r'; }

need_q() {
    [ -d /etc/rmq1-gui ] || die "this is not a GL-RMQ1 (Comet Q): it has no /etc/rmq1-gui. For a Comet Pro use rm10/."
    [ "$(id -u)" = 0 ] || die "run as root"
}

py_net() { python3 -c 'import ipaddress, sys; print(ipaddress.ip_interface(sys.argv[1]).network)' "$1"; }

cmd_install() {
    need_q
    file="" routes=""
    while [ $# -gt 0 ]; do
        case "$1" in
            --routes) routes=$2; shift 2 ;;
            -*) die "unknown option $1" ;;
            *) file=$1; shift ;;
        esac
    done
    [ -n "$file" ] && [ -f "$file" ] || die "give the WireGuard file: sh setup.sh install CLIENT.conf"
    for b in wireguard-go wgset; do
        [ -f "$HERE/$b" ] || die "$HERE/$b is missing: copy it from the release's comet-q/device folder"
    done
    [ -c /dev/net/tun ] || die "the KVM has no /dev/net/tun: not the firmware this was made for"
    command -v python3 >/dev/null || die "the KVM has no python3: not the firmware this was made for"

    addr=$(conf "$file" Address | cut -d, -f1); key=$(conf "$file" PrivateKey); peer=$(conf "$file" PublicKey)
    psk=$(conf "$file" PresharedKey); endpoint=$(conf "$file" Endpoint); mtu=$(conf "$file" MTU)
    [ -n "$addr" ] && [ -n "$key" ] && [ -n "$peer" ] && [ -n "$endpoint" ] \
        || die "$file lacks Address, PrivateKey, PublicKey or Endpoint"
    case "$addr" in */*) ;; *) die "Address in $file has no /length (expected like 10.8.0.5/24)" ;; esac

    # Only the VPN's own network goes through the tunnel, whatever the file's AllowedIPs say.
    [ -n "$routes" ] || routes=$(py_net "$addr")
    case " $(echo "$routes" | tr ',' ' ') " in *"/0 "*) die "--routes must not hold a default route (anything/0)" ;; esac
    clash=$(ip -4 -o addr show | awk '$2 != "lo" && $2 != "wg0" { print $4 }' | python3 -c '
import ipaddress, sys
routes = [ipaddress.ip_network(r.strip(), strict=False) for r in sys.argv[1].split(",") if r.strip()]
for line in sys.stdin:
    n = ipaddress.ip_interface(line.strip()).network
    for r in routes:
        if n.overlaps(r):
            print(f"{n} (the network this KVM is on) overlaps {r} (the VPN)")' "$routes" | sort -u | head -1)
    [ -z "$clash" ] || die "$clash. The tunnel would cut the KVM off from its own network. The VPN or the local network must use other addresses."

    mkdir -p $U/wireguard $U/scripts $BIN
    chmod 700 $U/wireguard $U/voitta
    [ -x $U/scripts/S90voitta-wg ] && $U/scripts/S90voitta-wg stop >/dev/null 2>&1 || true
    install -m 755 "$HERE/wireguard-go" $BIN/wireguard-go
    install -m 755 "$HERE/wgset" $BIN/wgset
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
    install -m 755 "$HERE/S95voitta-share" $U/scripts/S95voitta-share
    install -m 755 "$HERE/S96voitta-home" $U/voitta/S96voitta-home      # started only once the pictures are there

    # The notes on the drive, with this KVM's VPN address filled in. The drive is detached while they are written.
    if [ -d $MEDIA ] && [ -d "$HERE/drive" ]; then
        $U/scripts/S95voitta-share stop >/dev/null 2>&1 || true
        for f in README-VOITTA.md WIFI-SETUP.txt; do
            sed -e "s#@VPN_ADDRESS@#${addr%%/*}#g" -e "s#@VPN_ROUTES@#$routes#g" "$HERE/drive/$f" > "$MEDIA/$f"
        done
        sync
    else
        say "note: no $MEDIA here; the notes drive is skipped"
    fi
    $U/scripts/S90voitta-wg start
    $U/scripts/S95voitta-share start
    say "installed. The tunnel waits for a trusted clock, then connects: give it a minute, then run: sh setup.sh check"
    say "Reboot once to prove it all starts by itself, then check again."
}

cmd_pictures() {
    need_q
    d=${1:-}
    [ -n "$d" ] && [ -d "$d" ] || die "give the folder make_logos.py wrote: sh setup.sh pictures DIR"
    for f in boot-logo.png logo.bmp background-vpn-up.png background-vpn-off.png; do
        [ -f "$d/$f" ] || die "$d/$f is missing: run make_logos.py with --vpn ADDRESS"
    done
    [ -f $U/voitta/S96voitta-home ] || die "run install first"
    for f in boot/logo.png logo.bmp home/background.png; do
        [ -f $PIC/$f ] || die "$PIC/$f is not there: not the firmware this was made for"
    done
    # GL's own pictures, saved once
    mkdir -p $ORIG/picture/boot $ORIG/picture/home
    for f in boot/logo.png logo.bmp home/background.png; do
        [ -f $ORIG/picture/$f ] || cp -p $PIC/$f $ORIG/picture/$f
    done
    [ -x $U/scripts/S96voitta-home ] && $U/scripts/S96voitta-home stop >/dev/null 2>&1 || true
    mkdir -p $U/voitta/home
    cp "$d/background-vpn-up.png" "$d/background-vpn-off.png" $U/voitta/home/
    cp "$d/boot-logo.png" $PIC/boot/logo.png
    cp "$d/logo.bmp" $PIC/logo.bmp
    cp "$d/background-vpn-off.png" $PIC/home/background.png
    install -m 755 $U/voitta/S96voitta-home $U/scripts/S96voitta-home
    /etc/init.d/S39gl-kvm-gui restart >/dev/null 2>&1 || true
    $U/scripts/S96voitta-home start
    say "pictures in place; the home screen shows the VPN line within half a minute"
}

cmd_check() {
    need_q
    bad=0
    ok() { say "ok    $*"; }
    fail() { say "FAIL  $*"; bad=1; }
    note() { say "note  $*"; }
    note "firmware: $(tr '\n' ' ' < /etc/version 2>/dev/null | cut -c1-80) (tested: rmq1 1.8.3)"
    [ -x $U/scripts/S90voitta-wg ] && [ -x $BIN/wireguard-go ] && [ -x $BIN/wgset ] \
        && ok "boot script and programs in place" || fail "boot script or programs missing: run install"
    if [ -f $WG ]; then
        [ "$(stat -c %a $WG)" = 600 ] && ok "wg0.conf is private (mode 600)" || fail "wg0.conf is mode $(stat -c %a $WG), not 600"
        want=$(conf $WG Address | cut -d/ -f1)
        have=$(ip -4 -o addr show wg0 2>/dev/null | awk '{ print $4 }' | cut -d/ -f1)
        if [ -n "$have" ] && [ "$have" = "$want" ]; then
            ok "tunnel up as $have"
            age=$($BIN/wgset age wg0 2>/dev/null || echo "")
            case "$age" in
                never|'') fail "no handshake yet: the server does not answer (wrong key or peer not created? UDP blocked?)" ;;
                *[!0-9-]*) fail "cannot read the handshake age: $age" ;;
                *) if [ "$age" -ge -60 ] && [ "$age" -le 180 ]; then ok "handshake $age s ago"; else fail "last handshake $age s ago: the tunnel is not passing traffic"; fi ;;
            esac
        else
            fail "tunnel not up (yet): it waits for a trusted clock. Wait a minute; then see /tmp/voitta-wg.log"
        fi
    else
        fail "no $WG: run install"
    fi
    lun=/sys/kernel/config/usb_gadget/rockchip/functions/mass_storage.0/lun.0
    if [ -n "$(cat $lun/file 2>/dev/null)" ]; then
        [ "$(cat $lun/ro 2>/dev/null)" = 1 ] && ok "notes drive shown to the computer, read-only" || fail "the drive is attached read-write: S95voitta-share stop, then start"
    else
        note "notes drive not attached (it attaches up to 2 minutes after a start)"
    fi
    if [ -x $U/scripts/S96voitta-home ]; then
        ok "VPN line on the home screen: $($U/scripts/S96voitta-home status 2>/dev/null)"
    else
        note "Voitta pictures not installed (optional)"
    fi
    note "Wi-Fi: $(ip -4 -o addr show wlan0 2>/dev/null | awk '{ print $4 }')"
    [ $bad = 0 ] && say "ALL OK" || { say "NOT OK"; return 1; }
}

cmd_uninstall() {
    need_q
    for s in S97voitta-clock S96voitta-home S95voitta-share S90voitta-wg; do
        [ -x $U/scripts/$s ] && $U/scripts/$s stop >/dev/null 2>&1 || true
        rm -f $U/scripts/$s
    done
    rm -f $WG $WG.previous $BIN/wireguard-go $BIN/wgset $U/voitta/S96voitta-home
    rm -rf $U/voitta/home $U/voitta/clock
    for p in $(pidof gl_kvm_gui); do kill -CONT "$p" 2>/dev/null; done   # never leave GL's screen app paused
    rm -f $MEDIA/README-VOITTA.md $MEDIA/WIFI-SETUP.txt
    if [ -d $ORIG/picture ]; then
        for f in boot/logo.png logo.bmp home/background.png; do
            [ -f $ORIG/picture/$f ] && cp -p $ORIG/picture/$f $PIC/$f && rm -f $ORIG/picture/$f
        done
        say "GL's pictures are back"
    fi
    say "uninstalled: the tunnel and the notes drive are gone. Reboot once."
}

case "${1:-}" in
    install) shift; cmd_install "$@" ;;
    check) cmd_check ;;
    pictures) shift; cmd_pictures "$@" ;;
    uninstall) cmd_uninstall ;;
    *) sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
