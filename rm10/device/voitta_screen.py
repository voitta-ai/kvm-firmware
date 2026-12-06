#!/usr/bin/env python3
"""The KVM's own screen: up to two Wi-Fi networks as buttons, and the VPN state underneath.

Started by /etc/kvmd/user/scripts/S95voitta-screen. It replaces GL's screen program, gl_kvm_gui, on the 456x180 touch
panel. The program is paused with SIGSTOP, not stopped, because gl_kvm_monitor restarts it whenever `pidof` finds
nothing. While it is paused, this draws into /dev/fb0 (180x456 portrait: it draws landscape and rotates, as GL's
does). On SIGTERM the GUI is resumed and redraws its own screen.

- Tap a network to connect to it. If the other one is connected, it is dropped first.
- Tap the connected network to disconnect it. When Wi-Fi is the KVM's only link (no Ethernet), a second tap within
  4 s is needed, because disconnecting cuts the KVM off.
- The choice is remembered in wifi.choice beside this file. The chosen network is joined again after a reboot or a
  drop, at most once a minute, but not after a refused password.

The networks are connman's: /etc/kvmd/user/connman/voitta-wifi.config, mode 600, with their passwords. The order of
its "Name =" lines gives the two buttons, left then right. Touch is read raw from /dev/input/event0 (SPD2010).

Testing without a finger:
- `echo tap 0 > /run/voitta-screen.ctl` taps the left button.
- Every touch is logged, raw and mapped, to /run/voitta-touch.log. touch.json beside this file can swap or flip the
  axes if a tap lands on the wrong button.
- `voitta_screen.py --preview DIR` writes PNGs of the layouts instead of running.
"""
import fcntl
import json
import os
import re
import select
import signal
import struct
import subprocess
import sys
import threading
import time

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FB = "/dev/fb0"
TOUCH = "/dev/input/event0"
W, H = 456, 180                         # drawn landscape ...
PW, PH = 180, 456                       # ... rotated onto the portrait panel
BACKLIGHT = "/sys/class/backlight/backlight/brightness"
BRIGHTNESS = "200"                      # of 255
WIFI_CONF = "/etc/kvmd/user/connman/voitta-wifi.config"
CHOICE = os.path.join(HERE, "wifi.choice")
TOUCH_CONF = os.path.join(HERE, "touch.json")
CTL = "/run/voitta-screen.ctl"
TOUCH_LOG = "/run/voitta-touch.log"
LOG = "/run/voitta-screen.log"
WG_CONF = "/etc/kvmd/user/wireguard/wg0.conf"
WG_WATCH_PID = "/run/wg0-watch.pid"
FONT_DIR = "/etc/rm10-gui/fonts"
FRESH = 180                             # s: a handshake younger than this means the VPN is up
POLL = 2.0                              # s between looks at connman and the VPN
RETRY = 60                              # s: the chosen network is rejoined at most this often
CONFIRM_S = 4.0                         # s to tap again before the only link is dropped
TAP_MAX_S = 1.5                         # a touch longer than this is not a tap

BLUE, AMBER, RED, GREEN = (0, 113, 227), (245, 166, 35), (229, 72, 77), (48, 164, 108)
BG, CARD, EDGE, FG, DIM = (11, 13, 18), (26, 30, 39), (52, 58, 72), (255, 255, 255), (140, 146, 160)

PAD = 8
BTN_W, BTN_H = (W - 3 * PAD) // 2, 126
BUTTONS = [(PAD, PAD, PAD + BTN_W, PAD + BTN_H), (2 * PAD + BTN_W, PAD, 2 * PAD + 2 * BTN_W, PAD + BTN_H)]


def sh(*cmd, timeout=8):
    """(exit code, stdout) of a command; (None, '') when it could not run."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None, ""
    return r.returncode, r.stdout + r.stderr


def log(msg):
    try:
        with open(LOG, "a") as f:
            f.write(f"{time.strftime('%H:%M:%S')} {msg}\n")
    except OSError:
        pass


# ------------------------------------------------------------------ the networks (connman)
def network_names():
    """The two networks' names, from the provisioning file (only its Name lines are read out of it)."""
    try:
        return re.findall(r"^\s*Name\s*=\s*(.+?)\s*$", open(WIFI_CONF).read(), re.M)[:2]
    except OSError:
        return []


def service_id(name):
    """connman's id for a WPA network: wifi_<the radio's MAC>_<the name in hex>_managed_psk."""
    try:
        mac = open("/sys/class/net/wlan0/address").read().strip().replace(":", "")
    except OSError:
        mac = ""
    return f"wifi_{mac}_{name.encode().hex()}_managed_psk"


def service_info(sid):
    """connman's properties of a network, {} when it is not in range (connman does not list it)."""
    code, out = sh("connmanctl", "services", sid)
    props = {}
    for line in out.splitlines():
        m = re.match(r"\s*([A-Za-z.]+)\s*=\s*(.*?)\s*$", line)
        if m:
            props[m.group(1)] = m.group(2)
    return props if code == 0 and "State" in props else {}


def connected(info):
    return info.get("State") in ("ready", "online")


def ethernet():
    """The wired address, or None when the cable is out or has no address."""
    try:
        if open("/sys/class/net/eth0/carrier").read().strip() != "1":
            return None
    except OSError:
        return None
    m = re.search(r"inet ([0-9.]+)", sh("ip", "-4", "-o", "addr", "show", "eth0")[1])
    return m.group(1) if m else None


def wifi_address():
    m = re.search(r"inet ([0-9.]+)", sh("ip", "-4", "-o", "addr", "show", "wlan0")[1])
    return m.group(1) if m else None


# ------------------------------------------------------------------ the VPN (as the logo screen of 2026-10-13 read it)
def pid_alive(pidfile):
    try:
        os.kill(int(open(pidfile).read().strip()), 0)
        return True
    except (OSError, ValueError):
        return False


def vpn_address():
    try:
        m = re.search(r"^\s*Address\s*=\s*([0-9.]+)", open(WG_CONF).read(), re.M)
        return m.group(1) if m else "?"
    except OSError:
        return "?"


def vpn_state():
    """(colour, words)"""
    code, out = sh("wg", "show", "wg0", "latest-handshakes")
    if code != 0:
        return (AMBER, "VPN starting") if pid_alive(WG_WATCH_PID) else (RED, "VPN off")
    stamps = [int(f[1]) for f in (l.split() for l in out.splitlines()) if len(f) == 2 and f[1].isdigit()]
    last, now = max(stamps, default=0), int(time.time())
    if last == 0:
        return AMBER, "VPN connecting"
    if last > now + 60:
        return RED, "VPN clock error"
    return (BLUE, "VPN connected") if now - last <= FRESH else (RED, "VPN down")


# ------------------------------------------------------------------ the panel's state and what a tap does
class Panel:
    def __init__(self):
        self.lock = threading.Lock()
        self.names = network_names()
        self.ids = [service_id(n) for n in self.names]
        self.info = [{} for _ in self.names]
        self.busy = {}                  # button -> "Connecting…" / "Disconnecting…" while connman works
        self.confirm = None             # (button, until): tap again to drop the only link
        self.pressed = None             # the button under a finger
        self.note = {}                  # button -> (words, until): what the last action said
        self.eth, self.wifi_ip = None, None
        self.vpn = (AMBER, "VPN …")
        self.vpn_ip = vpn_address()
        try:
            self.choice = open(CHOICE).read().strip()
        except OSError:
            self.choice = ""
        self.last_try = 0.0

    def own_autoconnect(self):
        """Only the chosen network joins by itself (connman marks a provisioned network to join automatically): with
        nothing chosen, a pulled cable leaves the KVM off Wi-Fi rather than on whichever network connman picks."""
        for name, sid in zip(self.names, self.ids):
            sh("connmanctl", "config", sid, "--autoconnect", "yes" if name == self.choice else "no")

    def poll(self):
        info = [service_info(s) for s in self.ids]
        eth, wip, vpn = ethernet(), wifi_address(), vpn_state()
        with self.lock:
            self.info, self.eth, self.wifi_ip, self.vpn = info, eth, wip, vpn
        self.keep_choice()

    def keep_choice(self):
        """The chosen network, rejoined when it dropped (at most once a minute, never after a refused password)."""
        if self.choice not in self.names or self.busy or time.time() - self.last_try < RETRY:
            return
        i = self.names.index(self.choice)
        info = self.info[i]
        if not info or connected(info) or info.get("State") in ("association", "configuration"):
            return
        if refused(info):
            return
        log(f"rejoining the chosen {self.choice}")
        self.start(i, connect=True, quiet=True)

    def tap(self, i):
        if i >= len(self.names) or self.busy:
            return
        with self.lock:
            info = self.info[i]
        if connected(info):
            if self.eth is None and not (self.confirm and self.confirm[0] == i and time.time() < self.confirm[1]):
                self.confirm = (i, time.time() + CONFIRM_S)          # the only link: ask again
                return
            self.confirm = None
            self.start(i, connect=False)
        else:
            self.confirm = None
            self.start(i, connect=True)

    def start(self, i, connect, quiet=False):
        self.busy[i] = "Connecting…" if connect else "Disconnecting…"
        self.last_try = time.time()
        threading.Thread(target=self._act, args=(i, connect, quiet), daemon=True).start()

    def _act(self, i, connect, quiet):
        me, other = self.ids[i], self.ids[1 - i] if len(self.ids) > 1 else None
        try:
            if connect:
                self.choice = self.names[i]
                save_choice(self.choice)
                if other:
                    sh("connmanctl", "config", other, "--autoconnect", "no")
                    if connected(service_info(other)):
                        sh("connmanctl", "disconnect", other)
                sh("connmanctl", "config", me, "--autoconnect", "yes")
                code, out = sh("connmanctl", "connect", me, timeout=45)
                ok = code == 0 or "Already connected" in out
                log(f"connect {self.names[i]}: {'ok' if ok else out.strip()[-120:]}")
                if not ok and not quiet:
                    self.note[i] = ("Couldn't connect · tap to retry", time.time() + 8)
            else:
                self.choice = ""
                save_choice("")
                sh("connmanctl", "config", me, "--autoconnect", "no")
                code, out = sh("connmanctl", "disconnect", me)
                log(f"disconnect {self.names[i]}: {'ok' if code == 0 else out.strip()[-120:]}")
        finally:
            self.poll()
            self.busy.pop(i, None)

    def status(self, i):
        """(words, colour, hint) for button i."""
        with self.lock:
            info = self.info[i]
        if i in self.busy:
            return self.busy[i], AMBER, ""
        if self.confirm and self.confirm[0] == i and time.time() < self.confirm[1]:
            return "Tap again to confirm", FG, "Disconnects the only link"
        note = self.note.get(i)
        if note and time.time() < note[1]:
            return note[0], RED, ""
        if not info:
            return "Not in range", DIM, ""
        strength = f" · {info['Strength']}%" if info.get("Strength") else ""
        state = info.get("State")
        if connected(info):
            return f"Connected{strength}", FG, "Tap to disconnect"
        if state in ("association", "configuration"):
            return "Connecting…", AMBER, ""
        if state == "failure":
            return ("Wrong password" if refused(info) else "Couldn't connect"), RED, "Tap to try again"
        return f"Tap to connect{strength}", DIM, ""


def refused(info):
    return info.get("Error", "") in ("invalid-key", "auth-failed")


def save_choice(name):
    try:
        with open(CHOICE, "w") as f:
            f.write(name)
    except OSError:
        pass


# ------------------------------------------------------------------ drawing
def font(name, size):
    for d in (FONT_DIR, HERE):
        try:
            return ImageFont.truetype(os.path.join(d, name), size)
        except OSError:
            pass
    return ImageFont.load_default()


FONTS = {}


def fonts():
    if not FONTS:
        for s in range(14, 25):
            FONTS[("name", s)] = font("DMSans-Medium.ttf", s)
        FONTS.update(state=font("IBMPlexSans-Medium.ttf", 17), hint=font("IBMPlexSans-Regular.ttf", 13),
                     foot=font("IBMPlexSans-Regular.ttf", 15), foot_b=font("IBMPlexSans-Medium.ttf", 15))
    return FONTS


def fit(d, text, width):
    """The largest name font, 24 down to 14, that fits on one line."""
    f = fonts()
    for s in range(24, 13, -1):
        if d.textlength(text, font=f[("name", s)]) <= width:
            return f[("name", s)]
    return f[("name", 14)]


def mark(d, x0, y0, s, colour):
    """The Voitta mark: a V on a white rounded square (voitta.ai's favicon), in the VPN's colour."""
    d.rounded_rectangle((x0, y0, x0 + s, y0 + s), radius=round(s * 0.19), fill=FG)
    k = s / 64
    pts = [(x0 + 14 * k, y0 + 18 * k), (x0 + 32 * k, y0 + 50 * k), (x0 + 50 * k, y0 + 18 * k)]
    lw = max(2, round(9 * k))
    d.line(pts, fill=colour, width=lw, joint="curve")
    for x, y in (pts[0], pts[2]):
        d.ellipse((x - lw / 2, y - lw / 2, x + lw / 2, y + lw / 2), fill=colour)


def render(p):
    f = fonts()
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    for i, (x0, y0, x1, y1) in enumerate(BUTTONS):
        if i >= len(p.names):
            break
        words, colour, hint = p.status(i)
        with p.lock:
            on = connected(p.info[i]) and i not in p.busy
        fill = BLUE if on else CARD
        if p.pressed == i:
            fill = tuple(min(255, c + 28) for c in fill)
        edge = {AMBER: AMBER, RED: RED}.get(colour, BLUE if on else EDGE)
        if p.confirm and p.confirm[0] == i and time.time() < p.confirm[1]:
            fill, edge = (150, 96, 10), AMBER                     # asking: amber, not the calm blue
        d.rounded_rectangle((x0, y0, x1, y1), radius=14, fill=fill, outline=edge, width=2)
        name = p.names[i]
        nf = fit(d, name, x1 - x0 - 28)
        d.text((x0 + 14, y0 + 16), name, font=nf, fill=FG if (on or p.info[i]) else DIM)
        dot = GREEN if on else colour
        d.ellipse((x0 + 14, y0 + 66, x0 + 26, y0 + 78), fill=dot if on or colour != DIM else None, outline=dot, width=2)
        d.text((x0 + 34, y0 + 60), words, font=f["state"], fill=FG if on else colour)
        if hint:
            d.text((x0 + 14, y0 + 94), hint, font=f["hint"], fill=(205, 222, 255) if on else DIM)
    if not p.names:                                               # no Wi-Fi networks given: the mark and a line
        mark(d, W // 2 - 32, 14, 64, BLUE)
        words = "Voitta KVM"
        d.text(((W - d.textlength(words, font=f[("name", 22)])) / 2, 86), words, font=f[("name", 22)], fill=FG)
        hint = ("On the cable. No Wi-Fi buttons are set up." if p.eth
                else "On Wi-Fi." if p.wifi_ip else "No network: plug in the cable.")
        d.text(((W - d.textlength(hint, font=f["hint"])) / 2, 114), hint, font=f["hint"], fill=DIM)
    # underneath: the VPN, and the wired and Wi-Fi addresses
    colour, words = p.vpn
    fy = BTN_H + PAD + 10
    mark(d, PAD + 2, fy - 2, 26, colour)
    d.text((PAD + 36, fy), words, font=f["foot_b"], fill=colour)
    x = PAD + 36 + d.textlength(words, font=f["foot_b"]) + 8
    d.text((x, fy), p.vpn_ip, font=f["foot"], fill=DIM)
    # the wired address, else Wi-Fi's (no cable is implied), else nothing at all
    if p.eth:
        right = f"LAN {p.eth}" + (f"  ·  Wi-Fi .{p.wifi_ip.rsplit('.', 1)[-1]}" if p.wifi_ip else "")
    else:
        right = f"Wi-Fi {p.wifi_ip}" if p.wifi_ip else "No network"
    rx = W - PAD - d.textlength(right, font=f["foot"])
    if rx < x + d.textlength(p.vpn_ip, font=f["foot"]) + 12:     # too long for one line: the shorter form
        right = p.eth or p.wifi_ip or "No network"
        rx = W - PAD - d.textlength(right, font=f["foot"])
    d.text((rx, fy), right, font=f["foot"], fill=DIM)
    return im


def fb_bytes(im):
    return im.rotate(90, expand=True).convert("RGBA").tobytes("raw", "BGRA")


# ------------------------------------------------------------------ touch
EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
BTN_TOUCH, ABS_X, ABS_Y, ABS_MT_X, ABS_MT_Y, ABS_MT_TRACK = 0x14A, 0x00, 0x01, 0x35, 0x36, 0x39
EVENT = struct.Struct("llHHi")


def absrange(fd, code):
    buf = bytearray(24)                 # struct input_absinfo: value, minimum, maximum, fuzz, flat, resolution
    try:
        fcntl.ioctl(fd, (2 << 30) | (24 << 16) | (ord("E") << 8) | (0x40 + code), buf)
    except OSError:
        return None
    _, lo, hi = struct.unpack("6i", bytes(buf))[:3]
    return (lo, hi) if hi > lo else None


class Touch:
    """Taps from the touch panel, in the landscape drawing's coordinates."""

    def __init__(self):
        self.fd = os.open(TOUCH, os.O_RDONLY | os.O_NONBLOCK)
        self.rx = absrange(self.fd, ABS_MT_X) or absrange(self.fd, ABS_X) or (0, PW - 1)
        self.ry = absrange(self.fd, ABS_MT_Y) or absrange(self.fd, ABS_Y) or (0, PH - 1)
        try:
            self.conf = json.load(open(TOUCH_CONF))
        except (OSError, ValueError):
            self.conf = {}
        self.x = self.y = None
        self.down = None                # when the finger came down
        self.buf = b""

    def landscape(self, x, y):
        nx = (x - self.rx[0]) / (self.rx[1] - self.rx[0])
        ny = (y - self.ry[0]) / (self.ry[1] - self.ry[0])
        if self.conf.get("swap"):
            nx, ny = ny, nx
        if self.conf.get("flip_x"):
            nx = 1 - nx
        if self.conf.get("flip_y"):
            ny = 1 - ny
        px, py = nx * (PW - 1), ny * (PH - 1)       # the portrait panel; the drawing is rotated 90 degrees onto it
        return W - 1 - py, px

    def read(self):
        """[("down"|"up", x, y, seconds)] since the last call."""
        out = []
        try:
            self.buf += os.read(self.fd, EVENT.size * 64)
        except BlockingIOError:
            return out
        while len(self.buf) >= EVENT.size:
            _, _, typ, code, val = EVENT.unpack(self.buf[:EVENT.size])
            self.buf = self.buf[EVENT.size:]
            if typ == EV_ABS and code in (ABS_MT_X, ABS_X):
                self.x = val
            elif typ == EV_ABS and code in (ABS_MT_Y, ABS_Y):
                self.y = val
            elif (typ == EV_KEY and code == BTN_TOUCH) or (typ == EV_ABS and code == ABS_MT_TRACK):
                touching = val != 0 if typ == EV_KEY else val >= 0
                if touching and self.down is None:
                    self.down = time.monotonic()
                elif not touching and self.down is not None:
                    out.append(("up", self.x, self.y, time.monotonic() - self.down))
                    self.down = None
            elif typ == EV_SYN and self.down is not None and self.x is not None and self.y is not None:
                out.append(("down", self.x, self.y, 0))
        return [(k, *self.landscape(x, y), s) for k, x, y, s in out if x is not None and y is not None] if out else []


def button_at(x, y):
    for i, (x0, y0, x1, y1) in enumerate(BUTTONS):
        if x0 <= x <= x1 and y0 <= y <= y1:
            return i
    return None


# ------------------------------------------------------------------ GL's screen program
def gui_pids():
    pids = []
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                if open(f"/proc/{p}/comm").read().strip() == "gl_kvm_gui":
                    pids.append(int(p))
            except OSError:
                pass
    return pids


def pause_gui():
    """SIGSTOP any running gl_kvm_gui; True if one was running (it may have drawn over us)."""
    paused = False
    for pid in gui_pids():
        try:
            if open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[0] != "T":
                os.kill(pid, signal.SIGSTOP)
                paused = True
        except OSError:
            pass
    return paused


def resume_gui(*_):
    for pid in gui_pids():
        try:
            os.kill(pid, signal.SIGCONT)
        except OSError:
            pass
    sys.exit(0)


def write(path, value):
    try:
        if open(path).read().strip() != value:
            open(path, "w").write(value)
    except OSError:
        pass


# ------------------------------------------------------------------ the loop
def main():
    signal.signal(signal.SIGTERM, resume_gui)
    signal.signal(signal.SIGINT, resume_gui)
    p = Panel()
    log(f"start: networks {p.names}, chosen {p.choice or '-'}")
    try:
        touch = Touch()
    except OSError as e:
        touch = None
        log(f"no touch: {e}")
    if not os.path.exists(CTL):
        os.mkfifo(CTL, 0o600)
    ctl = os.open(CTL, os.O_RDWR | os.O_NONBLOCK)     # read-write: an absent writer is not an endless end of file
    p.own_autoconnect()
    p.poll()
    shown, last_poll = None, time.monotonic()
    while True:
        if pause_gui():
            time.sleep(0.3)                             # let a frame in flight land before we overwrite it
            shown = None
        write(BACKLIGHT, BRIGHTNESS)
        fds = [ctl] + ([touch.fd] if touch else [])
        ready, _, _ = select.select(fds, [], [], 0.2)
        if touch and touch.fd in ready:
            for kind, x, y, secs in touch.read():
                b = button_at(x, y)
                if kind == "down":
                    p.pressed = b
                else:
                    p.pressed = None
                    with open(TOUCH_LOG, "a") as f:
                        f.write(f"{time.strftime('%H:%M:%S')} up at ({x:.0f},{y:.0f}) button {b} {secs:.2f}s\n")
                    if b is not None and secs <= TAP_MAX_S:
                        p.tap(b)
        if ctl in ready:
            for line in os.read(ctl, 512).decode(errors="replace").splitlines():
                m = re.match(r"tap (\d)", line.strip())
                if m:
                    p.tap(int(m.group(1)))
        if time.monotonic() - last_poll >= POLL:
            p.poll()
            last_poll = time.monotonic()
        frame = fb_bytes(render(p))
        if frame != shown:
            fd = os.open(FB, os.O_WRONLY)
            try:
                os.pwrite(fd, frame, 0)
            finally:
                os.close(fd)
            shown = frame


def preview(outdir):
    """PNGs of the layouts, landscape as the panel is held."""
    class Fake(Panel):
        def __init__(self, info, busy=None, confirm=None, names=None, eth="192.168.1.76", wip=None, vpn=(BLUE, "VPN connected")):
            self.lock = threading.Lock()
            self.names = names if names is not None else ["Home 5G", "Office"]
            self.info, self.busy, self.confirm, self.note, self.pressed = info, busy or {}, confirm, {}, None
            self.eth, self.wifi_ip, self.vpn, self.vpn_ip = eth, wip, vpn, "10.8.0.5"
    idle = [{"State": "idle", "Strength": "95"}, {"State": "idle", "Strength": "40"}]
    on = [{"State": "online", "Strength": "95"}, {"State": "idle", "Strength": "40"}]
    states = {
        "1-none": Fake(idle),
        "2-connecting": Fake(idle, busy={1: "Connecting…"}),
        "3-connected": Fake(on, wip="192.168.1.78"),
        "4-only-link": Fake(on, confirm=(0, time.time() + 60), eth=None, wip="192.168.1.78"),
        "6-no-wifi-set": Fake([], names=[]),
        "7-one-network": Fake(on[:1], names=["Home 5G"], wip="192.168.1.78"),
        "5-wrong-password": Fake([{"State": "failure", "Error": "invalid-key", "Strength": "95"}, {}],
                                 vpn=(RED, "VPN down")),
    }
    for name, p in states.items():
        render(p).save(f"{outdir}/screen-{name}.png")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--preview":
        preview(sys.argv[2])
    else:
        main()
