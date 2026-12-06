#!/usr/bin/env python3
"""Voitta KVM Q: an analog clock on the round screen until it is touched; GL's own screen while it is used.

    python3 clock.py [art dir] [--face noir|enamel|bleu] [--once out.png HH:MM:SS]

The screen (fb0, 360x360 shown out of a 360x720 buffer, 32-bit BGRA) belongs to GL's GUI (gl_kvm_gui). While the clock
shows, the GUI is paused (SIGSTOP: the process stays, so GL's watchdog leaves it alone) and this program draws. A touch
resumes the GUI and gives the screen back; after IDLE_S without a touch the clock returns. Touch is read from the
touchscreen's event device (shared with the GUI: reading does not take it away).

Frames are drawn into the hidden half of the buffer and then shown by panning, so a frame never tears. Only the second
hand's area changes each frame; the hour and minute hands are redrawn when they move. All the art is pre-rendered by
make_clock.py: this only composites.

If anything goes wrong, the GUI is resumed first (the screen must never stay stuck on a frozen GL screen).
"""
from __future__ import annotations

import fcntl
import json
import math
import mmap
import os
import select
import signal
import struct
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

ART = Path(__file__).resolve().parent / "art"
TZ = ZoneInfo(os.environ.get("CLOCK_TZ", "America/New_York"))
FACE = os.environ.get("CLOCK_FACE", "noir")
IDLE_S = float(os.environ.get("CLOCK_IDLE_S", "60"))
FPS = 8                                     # the second hand moves in quarter-second steps; 8 fps shows every one
BRIGHTNESS = int(os.environ.get("CLOCK_BRIGHTNESS", "180"))
FB, TOUCH = "/dev/fb0", "/dev/input/event0"
BACKLIGHT = Path("/sys/class/backlight/backlight/brightness")
S = 360
LOG = Path("/var/log/voitta-clock.log")

GL_CONF = Path("/etc/glinet/kvm-gui.conf")
DIRECTION = int(json.loads(GL_CONF.read_text())["Direction"]) % 360 if GL_CONF.exists() else 0

FBIOGET_VSCREENINFO, FBIOPAN_DISPLAY = 0x4600, 0x4606
EV = struct.Struct("llHHi")                 # struct input_event on 64-bit: timeval, type, code, value


def log(msg: str) -> None:
    with LOG.open("a") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


# ------------------------------------------------------------------------------------------------ the art
class Face:
    def __init__(self, art: Path, name: str):
        meta = json.loads((art / "clock.json").read_text())
        d = art / name
        self.dial = Image.open(d / "dial.png").convert("RGBA")
        self.cap = Image.open(d / "cap.png").convert("RGBA")
        self.glass = Image.open(art / "glass.png").convert("RGBA")
        self.hour_dir, self.minute_dir, self.second_dir = d / "hour", d / "minute", d / "second"
        self.hs, self.ms, self.ss = meta["hour_steps"], meta["minute_steps"], meta["second_steps"]
        self.offsets = meta["faces"][name]["second_offsets"]
        self.date = meta["faces"][name]["date"]
        self.seconds = [Image.open(self.second_dir / f"{i:03d}.png").convert("RGBA") for i in range(self.ss)]
        self._hm_key, self._hm = None, None
        self._date_font = ImageFont.truetype(str(art / "BarlowCondensed-Medium.ttf"), 17) if self.date else None

    def hours_minutes(self, now: datetime) -> Image.Image:
        """The dial with the hour and minute hands (and the date), cached until a hand moves."""
        h = int(((now.hour % 12) * 60 + now.minute + now.second / 60) / 720 * self.hs) % self.hs
        m = int((now.minute * 60 + now.second) / 3600 * self.ms) % self.ms
        key = (h, m, now.day)
        if key != self._hm_key:
            img = self.dial.copy()
            if self.date:
                ImageDraw.Draw(img).text((S / 2 + 116, S / 2 + 1), str(now.day), font=self._date_font, fill=(20, 20, 26),
                                         anchor="mm")
            img.alpha_composite(Image.open(self.hour_dir / f"{h:03d}.png").convert("RGBA"))
            img.alpha_composite(Image.open(self.minute_dir / f"{m:03d}.png").convert("RGBA"))
            self._hm_key, self._hm = key, img
        return self._hm

    def frame(self, now: datetime) -> tuple[Image.Image, tuple[int, int, int, int]]:
        """The whole frame, and the box the second hand covers (for the next frame's partial update)."""
        img = self.hours_minutes(now).copy()
        i = int((now.second + now.microsecond / 1e6) / 60 * self.ss) % self.ss
        sp, (x, y) = self.seconds[i], self.offsets[i]
        img.alpha_composite(sp, (x, y))
        img.alpha_composite(self.cap)
        img.alpha_composite(self.glass)
        return img, (x, y, x + sp.width, y + sp.height)


# ------------------------------------------------------------------------------------------------ the screen
class Screen:
    def __init__(self):
        self.fd = os.open(FB, os.O_RDWR)
        info = bytearray(160)
        fcntl.ioctl(self.fd, FBIOGET_VSCREENINFO, info)
        self.info = info
        xres, yres, xv, yv = struct.unpack_from("4I", info, 0)
        if (xres, yres, xv, yv) != (S, S, S, 2 * S):
            raise RuntimeError(f"unexpected framebuffer {xres}x{yres} of {xv}x{yv}")
        self.stride = xv * 4
        self.mem = mmap.mmap(self.fd, self.stride * yv)
        self.shown = 0                       # the half on screen: 0 = top, 1 = bottom
        self._gl: tuple[bytes, int] | None = None

    def _yoffset(self) -> int:
        fcntl.ioctl(self.fd, FBIOGET_VSCREENINFO, self.info)
        return struct.unpack_from("I", self.info, 20)[0]

    def _pan_y(self, y: int) -> None:
        struct.pack_into("I", self.info, 20, y)
        fcntl.ioctl(self.fd, FBIOPAN_DISPLAY, self.info)

    def take(self) -> None:
        """Before the first frame: keep GL's whole buffer and where it was looking. The clock draws into both halves,
        and GL's app redraws only what it thinks changed, so its own picture must be put back exactly."""
        y = self._yoffset()
        self._gl = (bytes(self.mem[:]), y)
        self.shown = 1 if y >= S else 0

    def show(self, img: Image.Image) -> None:
        """Draw into the hidden half, then pan to it. The panel is mounted turned: GL draws its screen rotated by its
        "Direction" setting (counter-clockwise; 90 on this unit, measured 2026-12-02), and so does the clock."""
        half = 1 - self.shown
        if DIRECTION:
            img = img.rotate(DIRECTION)
        self.mem.seek(half * S * self.stride)
        self.mem.write(img.convert("RGBA").tobytes("raw", "BGRA"))
        self._pan_y(half * S)
        self.shown = half

    def give_back(self) -> None:
        """GL's buffer and its view exactly as they were when the clock took the screen."""
        if self._gl is None:
            return
        data, y = self._gl
        self.mem.seek(0)
        self.mem.write(data)
        self._pan_y(y)
        self._gl = None


def backlight(value: int) -> None:
    BACKLIGHT.write_text(str(value))


# ------------------------------------------------------------------------------------------------ GL's GUI
def gui_pids() -> list[int]:
    out = []
    for p in Path("/proc").iterdir():
        if p.name.isdigit():
            try:
                if (p / "comm").read_text().strip() == "gl_kvm_gui":
                    out.append(int(p.name))
            except OSError:
                pass
    return out


def gui(sig: int) -> None:
    """Every copy (S96voitta-home may restart the GUI while the clock shows: the new copy is paused too)."""
    for pid in gui_pids():
        os.kill(pid, sig)


# ------------------------------------------------------------------------------------------------ touch
EVIOCGRAB = 0x40044590
EV_SYN, EV_KEY, EV_ABS, BTN_TOUCH, ABS_MT_TRACKING_ID = 0, 1, 3, 330, 57


def grab(fd: int, on: bool) -> None:
    """While the clock shows, only this program gets the touches: the tap that dismisses the clock must not also
    press whatever is under it on GL's screen when the GUI resumes."""
    fcntl.ioctl(fd, EVIOCGRAB, 1 if on else 0)


def events(fd: int, timeout: float) -> list[tuple[int, int, int]]:
    r, _, _ = select.select([fd], [], [], timeout)
    if not r:
        return []
    data = os.read(fd, EV.size * 64)
    return [(t, c, v) for _, _, t, c, v in EV.iter_unpack(data[: len(data) // EV.size * EV.size])]


def touched(evs) -> bool:
    return any(t in (EV_KEY, EV_ABS) for t, _, _ in evs)


def lifted(evs) -> bool:
    return any((t == EV_KEY and c == BTN_TOUCH and v == 0) or (t == EV_ABS and c == ABS_MT_TRACKING_ID and v == -1)
               for t, c, v in evs)


def wait_for_lift(fd: int) -> None:
    """Until the finger is off (or nothing has come for half a second)."""
    end = time.monotonic() + 3
    while time.monotonic() < end:
        evs = events(fd, 0.5)
        if not evs or lifted(evs):
            return


ABS_MT_POSITION_X, ABS_MT_POSITION_Y = 53, 54
TAP_MAX_S = 0.30            # a tap: down and up within this
TAP_MOVE = 30               # and moved less than this (touch units, the panel's 360 px)
DOUBLE_GAP_S = 0.40         # the second tap starts within this after the first ended
DOUBLE_NEAR = 70            # and near the first


class DoubleTap:
    """Finds a double tap in the touchscreen's events, fed as they come with the time they were read. A swipe or a
    long press is not a tap, so scrolling or holding on GL's screen never brings the clock."""

    def __init__(self):
        self.down_at = None
        self.down_pos = None
        self.pos = [0, 0]
        self.last_tap = None            # (time it ended, position)

    def feed(self, evs, now: float) -> bool:
        hit = False
        for t, c, v in evs:
            if t == EV_ABS and c == ABS_MT_POSITION_X:
                self.pos[0] = v
            elif t == EV_ABS and c == ABS_MT_POSITION_Y:
                self.pos[1] = v
            down = (t == EV_KEY and c == BTN_TOUCH and v == 1) or (t == EV_ABS and c == ABS_MT_TRACKING_ID and v >= 0)
            up = (t == EV_KEY and c == BTN_TOUCH and v == 0) or (t == EV_ABS and c == ABS_MT_TRACKING_ID and v == -1)
            if down and self.down_at is None:
                self.down_at, self.down_pos = now, None
            elif up and self.down_at is not None:
                start = self.down_pos or tuple(self.pos)
                moved = math.dist(start, self.pos)
                if now - self.down_at <= TAP_MAX_S and moved < TAP_MOVE:
                    if self.last_tap and now - self.last_tap[0] <= DOUBLE_GAP_S + TAP_MAX_S \
                            and math.dist(self.last_tap[1], start) < DOUBLE_NEAR:
                        hit, self.last_tap = True, None
                    else:
                        self.last_tap = (now, start)
                else:
                    self.last_tap = None
                self.down_at = None
        if self.down_at is not None and self.down_pos is None and any(t == EV_SYN for t, _, _ in evs):
            self.down_pos = tuple(self.pos)          # where the finger came down (its first full report)
        return hit


# ------------------------------------------------------------------------------------------------ the loop
def run(art: Path, face_name: str) -> None:
    face = Face(art, face_name)
    screen = Screen()
    touch = os.open(TOUCH, os.O_RDONLY | os.O_NONBLOCK)

    def give_back():
        try:
            grab(touch, False)
        except OSError:
            pass
        screen.give_back()
        gui(signal.SIGCONT)

    def stop(*_):
        give_back()
        log("stopped: GUI resumed")
        sys.exit(0)

    poke = []                                   # SIGUSR1: as if the screen were touched (testing without a finger)
    double = []                                 # SIGUSR2: as if it were double-tapped
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, stop)
    signal.signal(signal.SIGUSR1, lambda *_: poke.append(1))
    signal.signal(signal.SIGUSR2, lambda *_: double.append(1))
    log(f"started: face {face_name}, idle {IDLE_S:.0f} s, tz {TZ.key}, direction {DIRECTION}")
    try:
        while True:
            # ---- the clock
            grab(touch, True)
            gui(signal.SIGSTOP)
            time.sleep(0.05)                    # a frame GL's app was writing is finished before it is kept
            screen.take()
            backlight(BRIGHTNESS)
            log("clock shown")
            paused_at = time.monotonic()
            while True:
                t0 = time.monotonic()
                screen.show(face.frame(datetime.now(TZ))[0])
                if t0 - paused_at > 1:
                    gui(signal.SIGSTOP)
                    paused_at = t0
                if touched(events(touch, max(0.0, 1 / FPS - (time.monotonic() - t0)))) or poke:
                    break
            # ---- GL's screen while it is used
            if not poke:
                wait_for_lift(touch)
            poke.clear()
            give_back()
            log("touched: GUI resumed")
            last = time.monotonic()
            taps = DoubleTap()
            double.clear()
            while time.monotonic() - last < IDLE_S:
                evs = events(touch, 0.2)
                if touched(evs):
                    last = time.monotonic()
                if taps.feed(evs, time.monotonic()) or double:
                    log("double tap: clock")
                    double.clear()
                    break
    except Exception as exc:
        give_back()
        log(f"error, GUI resumed: {exc!r}")
        raise


def once(art: Path, face_name: str, out: str, hms: str) -> None:
    """Render one frame to a PNG at the given time (checking the art without touching the screen)."""
    h, m, s = map(int, hms.split(":"))
    face = Face(art, face_name)
    img, _ = face.frame(datetime(2026, 12, 2, h, m, s, tzinfo=TZ))
    img.save(out)


if __name__ == "__main__":
    args = sys.argv[1:]
    art = Path(args.pop(0)) if args and not args[0].startswith("--") else ART
    if "--face" in args:
        FACE = args[args.index("--face") + 1]
    if "--once" in args:
        i = args.index("--once")
        once(art, FACE, args[i + 1], args[i + 2])
    else:
        run(art, FACE)
