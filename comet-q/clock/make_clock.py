#!/usr/bin/env python3
"""Render the KVM Q clock's art: three dials and their hands, pre-rotated, for clock.py on the device.

    python make_clock.py <fonts dir> <out dir>       # on any computer with numpy + Pillow (about a minute, 35 MB out)

The Comet Q's round screen is 360x360. Everything is drawn at 4x and reduced, so edges are clean. The device only
composites: a dial, the hour and minute hands (one full-screen image per position, already with their shadows), the
second hand (240 positions, a quarter of a second each) as small sprites with their offsets, and the glass, so a frame
changes only the part of the screen the second hand covers.

Dials (original designs, no brand marks):
  noir     black guilloché, applied gold faceted batons, gold sword hands, blued sweep second, moon phase at 6
  enamel   white grand-feu enamel, upright Roman numerals, railroad track, blued Breguet hands, seconds at 6
  bleu     sunray blue, polished steel batons, dauphine hands, red-tipped sweep, date at 3
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

S = 360                  # the screen
K = 4                    # supersampling
B = S * K                # drawing canvas
C = B / 2                # centre, canvas units
R = 174 * K              # dial radius
HOUR_STEPS, MIN_STEPS, SEC_STEPS = 720, 360, 240

FONTS: Path = Path(".")


def font(name: str, size: float, wght: int | None = None) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONTS / name), int(size))
    if wght is not None:
        f.set_variation_by_axes([wght])
    return f


def polar(r: float, deg: float, cx: float = C, cy: float = C) -> tuple[float, float]:
    a = math.radians(deg - 90)
    return cx + r * math.cos(a), cy + r * math.sin(a)


def dist_angle():
    y, x = np.mgrid[0:B, 0:B].astype(np.float32)
    dx, dy = x - C + 0.5, y - C + 0.5
    return np.hypot(dx, dy), np.arctan2(dy, dx)


def rgb(a: np.ndarray) -> Image.Image:
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGB")


def finish_dial(img: Image.Image) -> Image.Image:
    """Round it, shade under the bezel, a thin polished rim, reduce to the screen."""
    d, ang = dist_angle()
    a = np.asarray(img.convert("RGB")).astype(np.float32)
    shade = np.clip((d - (R - 22 * K)) / (22 * K), 0, 1) ** 2.2 * 0.6
    a *= (1 - shade)[..., None]
    rim = (d > R - 2.2 * K) & (d <= R)
    light = 0.5 + 0.5 * np.cos(ang + 2.3)
    a[rim] = (np.stack([150 + 90 * light, 150 + 90 * light, 156 + 90 * light], -1))[rim]
    a[d > R] = 0
    return rgb(a).resize((S, S), Image.LANCZOS)


def upright_text(img: Image.Image, xy, s: str, f, fill):
    ImageDraw.Draw(img).text(xy, s, font=f, fill=fill, anchor="mm")


def facet_bar(dr, deg, r_out, r_in, w, hi, lo, edge, off=0.0, cx=C, cy=C):
    """An applied, faceted baton: a light half, a dark half, a bright edge on top."""
    a0 = math.radians(deg - 90)
    nx, ny = -math.sin(a0), math.cos(a0)
    xo, yo = polar(r_out, deg, cx, cy)
    xi, yi = polar(r_in, deg, cx, cy)
    xo, yo, xi, yi = xo + nx * off, yo + ny * off, xi + nx * off, yi + ny * off
    dr.polygon([(xo + nx * w, yo + ny * w), (xi + nx * w, yi + ny * w), (xi, yi), (xo, yo)], fill=hi)
    dr.polygon([(xo, yo), (xi, yi), (xi - nx * w, yi - ny * w), (xo - nx * w, yo - ny * w)], fill=lo)
    dr.line([(xo + nx * w, yo + ny * w), (xo - nx * w, yo - ny * w)], fill=edge, width=int(1.2 * K))


# ------------------------------------------------------------------------------------------------ dials
def dial_noir() -> Image.Image:
    d, ang = dist_angle()
    # guilloché "clous de Paris" crossed with a soft sunburst
    y, x = np.mgrid[0:B, 0:B].astype(np.float32)
    p = 9.0 * K
    clous = (np.abs(((x + y) % p) - p / 2) + np.abs(((x - y) % p) - p / 2)) / p
    sweep = 0.5 + 0.5 * np.cos(ang * 2 + 0.9)
    v = 16 + 12 * clous + 10 * sweep * (1 - d / R)
    img = rgb(np.stack([v, v, v * 1.06], -1))
    dr = ImageDraw.Draw(img)
    gold, gold_hi, gold_lo = (214, 178, 102), (255, 232, 168), (124, 92, 40)
    for m in range(60):
        if m % 5:
            dr.line([polar(R - 12 * K, m * 6), polar(R - 18 * K, m * 6)], fill=(190, 190, 196), width=int(1.3 * K))
    for h in range(12):
        if h == 6:                                     # the moon phase takes 6 o'clock
            continue
        long_ = h % 3 == 0
        r_in = R - (70 if long_ else 58) * K
        for off in ((-7.5 * K, 7.5 * K) if h == 0 else (0.0,)):
            facet_bar(dr, h * 30, R - 24 * K, r_in, (5.2 if h == 0 else 6) * K, gold_hi, gold_lo, gold, off)
    # moon phase at 6: a night sky, a gold moon with a face shading, two "humps" that hide it as it turns
    img.paste(moon_window(34 * K, gold), (int(C - 34 * K), int(C + 92 * K - 34 * K)), moon_window(34 * K, gold, mask=True))
    upright_text(img, (C, C - 64 * K), "VOITTA", font("Cinzel.ttf", 20 * K, 650), gold)
    upright_text(img, (C, C - 44 * K), "CHRONOMÈTRE", font("Cinzel.ttf", 7.5 * K, 500), (168, 168, 174))
    return finish_dial(img)


def moon_window(mr: float, gold, mask: bool = False) -> Image.Image:
    """A moon-phase window (upper half-disc, 2*mr wide): a night-blue sky with gold stars, a full moon shaded like a
    sphere in the middle, two humps in clous-de-Paris black with a gold edge. With mask=True, the window's shape."""
    n = int(mr * 2)
    shape = Image.new("L", (n, n), 0)
    ImageDraw.Draw(shape).pieslice([0, 0, n, n], 180, 360, fill=255)
    if mask:
        return shape
    y, x = np.mgrid[0:n, 0:n].astype(np.float32)
    t = y / mr
    sky = np.dstack([10 + 10 * t, 20 + 22 * t, 60 + 50 * t])
    img = rgb(sky)
    dr = ImageDraw.Draw(img)
    rng = np.random.default_rng(5)
    for _ in range(40):
        sx, sy = rng.uniform(0, n), rng.uniform(0, mr)
        rr = rng.uniform(0.4, 1.1) * K
        dr.ellipse([sx - rr, sy - rr, sx + rr, sy + rr], fill=(246, 230, 180))
    # the moon: a sphere-shaded gold disc, centred
    mrad, mcx, mcy = mr * 0.36, mr, mr * 0.56
    d = np.hypot(x - mcx, y - mcy) / mrad
    lt = np.clip(1 - np.hypot(x - mcx + mrad * 0.35, y - mcy + mrad * 0.35) / (mrad * 1.5), 0, 1)
    moon = np.dstack([200 + 55 * lt, 162 + 70 * lt, 86 + 80 * lt])
    m = Image.fromarray((np.clip(1 - d, 0, 1) * mrad * 255).clip(0, 255).astype(np.uint8), "L")
    img.paste(rgb(moon), (0, 0), m)
    # the humps: clous de Paris, framed in gold
    p = 9.0 * K
    clous = (np.abs(((x + y) % p) - p / 2) + np.abs(((x - y) % p) - p / 2)) / p
    hv = 16 + 12 * clous
    humps = rgb(np.dstack([hv, hv, hv * 1.06]))
    hm = Image.new("L", (n, n), 0)
    hd = ImageDraw.Draw(hm)
    for hx in (mr * 0.42, mr * 1.58):
        hr = mr * 0.42
        hd.pieslice([hx - hr, mr - hr, hx + hr, mr + hr], 180, 360, fill=255)
    img.paste(humps, (0, 0), hm)
    for hx in (mr * 0.42, mr * 1.58):
        hr = mr * 0.42
        dr.arc([hx - hr, mr - hr, hx + hr, mr + hr], 180, 360, fill=gold, width=int(1.6 * K))
    dr.arc([1, 1, n - 2, n - 2], 180, 360, fill=gold, width=int(2.4 * K))
    dr.line([(0, mr - K), (n, mr - K)], fill=gold, width=int(2.4 * K))
    return img


ROMAN = ["XII", "I", "II", "III", "IIII", "V", "VI", "VII", "VIII", "IX", "X", "XI"]


def dial_enamel() -> Image.Image:
    d, _ = dist_angle()
    warm = 250 - 8 * (d / R) ** 2
    img = rgb(np.stack([warm, warm - 4, warm - 14], -1))
    dr = ImageDraw.Draw(img)
    ink = (20, 20, 26)
    r_out, r_in = R - 14 * K, R - 23 * K
    for r in (r_out, r_in):
        dr.ellipse([C - r, C - r, C + r, C + r], outline=ink, width=int(1.3 * K))
    for m in range(60):
        dr.line([polar(r_out, m * 6), polar(r_in, m * 6)], fill=ink, width=int((2.8 if m % 5 == 0 else 1.1) * K))
    f = font("CormorantGaramond.ttf", 31 * K, 600)
    for h, s in enumerate(ROMAN):
        if h == 6:                                     # the seconds subdial takes 6 o'clock
            continue
        upright_text(img, polar(R - 46 * K, h * 30), s, f, ink)
    sx, sy, sr = C, C + 82 * K, 30 * K
    dr.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(242, 238, 228), outline=ink, width=int(1.2 * K))
    for m in range(60):
        r2 = sr - (6.5 if m % 5 == 0 else 3.5) * K
        dr.line([polar(sr * 0.94, m * 6, sx, sy), polar(r2, m * 6, sx, sy)], fill=ink, width=int(K * (1.6 if m % 15 == 0 else 1)))
    for v, deg in ((60, 0), (15, 90), (30, 180), (45, 270)):
        upright_text(img, polar(sr * 0.55, deg, sx, sy), str(v), font("CormorantGaramond.ttf", 8 * K, 600), ink)
    upright_text(img, (C, C - 62 * K), "VOITTA", font("Cinzel.ttf", 17 * K, 650), ink)
    upright_text(img, (C, C - 44 * K), "Genève", font("CormorantGaramond.ttf", 14 * K, 500), (70, 70, 80))
    return finish_dial(img)


def dial_bleu() -> Image.Image:
    d, ang = dist_angle()
    sun = 0.5 + 0.5 * np.cos(ang * 2 + 0.7)
    rays = 0.5 + 0.5 * np.sin(ang * 720)
    v = 0.5 + 0.4 * sun + 0.06 * rays - 0.28 * (d / R) ** 2
    img = rgb(np.stack([14 * v, 56 * v, 140 * v + 16], -1))
    dr = ImageDraw.Draw(img)
    hi, lo, edge = (255, 255, 255), (150, 160, 178), (226, 232, 242)
    for m in range(60):
        if m % 5:
            dr.line([polar(R - 12 * K, m * 6), polar(R - 18 * K, m * 6)], fill=(196, 208, 230), width=int(1.3 * K))
    for h in range(12):
        if h == 3:                                     # the date takes 3 o'clock
            continue
        facet_bar(dr, h * 30, R - 24 * K, R - (68 if h % 3 == 0 else 56) * K, (5 if h % 3 == 0 else 3.6) * K, hi, lo, edge)
    wx, wy = C + 116 * K, C
    dr.rounded_rectangle([wx - 16 * K, wy - 11 * K, wx + 16 * K, wy + 11 * K], radius=2 * K, fill=(250, 250, 252),
                         outline=edge, width=int(2.6 * K))
    upright_text(img, (C, C - 62 * K), "VOITTA", font("Cinzel.ttf", 18 * K, 650), (246, 248, 252))
    upright_text(img, (C, C - 44 * K), "AUTOMATIC", font("BarlowCondensed-Medium.ttf", 9 * K), (190, 202, 224))
    upright_text(img, (C, C + 70 * K), "300M · 1000FT", font("BarlowCondensed-Medium.ttf", 8 * K), (176, 190, 216))
    return finish_dial(img)


# ------------------------------------------------------------------------------------------------ hands
def blank():
    return Image.new("RGBA", (B, B), (0, 0, 0, 0))


def hand_sword(length, width, tail, hi, lo, lume=None):
    img = blank()
    dr = ImageDraw.Draw(img)
    tip, base = (C, C - length), (C, C + tail)
    shoulder = C - length * 0.80
    dr.polygon([base, (C - width * 0.5, C), (C - width * 0.5, shoulder), tip, (C, C)], fill=hi)
    dr.polygon([base, (C + width * 0.5, C), (C + width * 0.5, shoulder), tip, (C, C)], fill=lo)
    if lume:
        dr.polygon([(C - width * 0.22, C - length * 0.25), (C + width * 0.22, C - length * 0.25),
                    (C + width * 0.22, shoulder + width * 0.2), (C, shoulder - width * 0.6),
                    (C - width * 0.22, shoulder + width * 0.2)], fill=lume)
    return img


def hand_dauphine(length, width, tail, hi, lo):
    img = blank()
    dr = ImageDraw.Draw(img)
    tip, base = (C, C - length), (C, C + tail)
    dr.polygon([base, (C - width / 2, C - length * 0.16), tip, (C, C)], fill=hi)
    dr.polygon([base, (C + width / 2, C - length * 0.16), tip, (C, C)], fill=lo)
    return img


def hand_needle(length, width, tail, color, counter=None, tip=None):
    """A sweep second: a fine tapered needle, a counterweight (a ring) on the tail, an optional coloured tip."""
    img = blank()
    dr = ImageDraw.Draw(img)
    dr.polygon([(C - width, C + tail), (C + width, C + tail), (C + width * 0.4, C - length), (C - width * 0.4, C - length)],
               fill=color)
    if counter:
        r, cy = counter * K, C + tail * 0.72
        dr.ellipse([C - r, cy - r, C + r, cy + r], fill=color)
        hole = r * 0.5
        dr.ellipse([C - hole, cy - hole, C + hole, cy + hole], fill=(0, 0, 0, 0))
    if tip:
        start = C - length + 34 * K
        dr.polygon([(C - width * 0.75, start), (C + width * 0.75, start), (C + width * 0.4, C - length),
                    (C - width * 0.4, C - length)], fill=tip)
    return img


def hand_breguet(length, width, apple_at, apple_r, color, hi):
    """Blued steel Breguet hand: a tapered shaft, an open moon (the "pomme") near the tip, a fine point."""
    img = blank()
    dr = ImageDraw.Draw(img)
    dr.polygon([(C - width * 0.55, C + 16 * K), (C + width * 0.55, C + 16 * K), (C + width * 0.28, C - apple_at),
                (C - width * 0.28, C - apple_at)], fill=color)
    dr.polygon([(C - width * 0.22, C - apple_at), (C + width * 0.22, C - apple_at), (C, C - length)], fill=color)
    ay = C - apple_at
    dr.ellipse([C - apple_r, ay - apple_r, C + apple_r, ay + apple_r], fill=color)
    hole = apple_r * 0.58
    dr.ellipse([C - hole, ay - hole - apple_r * 0.14, C + hole, ay + hole - apple_r * 0.14], fill=(0, 0, 0, 0))
    dr.line([(C - width * 0.15, C + 10 * K), (C - width * 0.15, ay + apple_r)], fill=hi, width=max(1, int(0.9 * K)))
    return img


def with_shadow(hand: Image.Image, dx=3, dy=5, blur=5, alpha=0.5) -> Image.Image:
    a = hand.getchannel("A").filter(ImageFilter.GaussianBlur(blur * K))
    sh = Image.new("RGBA", hand.size, (0, 0, 0, 0))
    sh.putalpha(a.point(lambda v: int(v * alpha)))
    out = Image.new("RGBA", hand.size, (0, 0, 0, 0))
    out.alpha_composite(sh, (int(dx * K), int(dy * K)))
    out.alpha_composite(hand)
    return out


def cap(color, hi, size=7.5) -> Image.Image:
    """A polished domed cap: a radial gradient from the highlight to the colour, a dark rim, a sharp specular."""
    n = int(size * 2 * K)
    y, x = np.mgrid[0:n, 0:n].astype(np.float32)
    r = n / 2
    d = np.hypot(x - r + 0.5, y - r + 0.5) / r
    lt = np.clip(1 - np.hypot(x - r * 0.62, y - r * 0.55) / (r * 1.25), 0, 1) ** 1.6
    c, h = np.array(color, np.float32), np.array(hi, np.float32)
    a = c * (1 - lt[..., None]) + h * lt[..., None]
    a *= (1 - 0.35 * np.clip((d - 0.78) / 0.22, 0, 1))[..., None]
    alpha = np.clip((1 - d) * r, 0, 1) * 255
    dome = Image.fromarray(np.dstack([np.clip(a, 0, 255), alpha]).astype(np.uint8), "RGBA")
    ImageDraw.Draw(dome).ellipse([r * 0.5, r * 0.42, r * 0.82, r * 0.7], fill=(255, 255, 255, 210))
    dome = dome.resize((int(size * 2), int(size * 2)), Image.LANCZOS)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    img.alpha_composite(dome, (int(S / 2 - size), int(S / 2 - size)))
    return img


def glass() -> Image.Image:
    """The sapphire crystal: a soft diagonal reflection and a faint bright arc at the top left."""
    d, ang = dist_angle()
    y, x = np.mgrid[0:B, 0:B].astype(np.float32)
    band = np.exp(-(((x - y) / B + 0.18) ** 2) / 0.02) * 22
    arc = np.exp(-((d - (R - 10 * K)) / (6 * K)) ** 2) * np.clip(np.cos(ang + 2.3), 0, 1) ** 3 * 46
    a = np.clip(band + arc, 0, 255)
    a[d > R] = 0
    img = Image.new("RGBA", (B, B), (255, 255, 255, 0))
    img.putalpha(Image.fromarray(a.astype(np.uint8), "L"))
    return img.resize((S, S), Image.LANCZOS)


def positions(hand_big: Image.Image, steps: int, out: Path, crop: bool, centre=(C, C)):
    out.mkdir(parents=True, exist_ok=True)
    offs = []
    for i in range(steps):
        r = hand_big.rotate(-360 * i / steps, resample=Image.BICUBIC, center=centre).resize((S, S), Image.LANCZOS)
        if crop:
            box = r.getchannel("A").point(lambda v: 255 if v > 2 else 0).getbbox() or (0, 0, 1, 1)
            r = r.crop(box)
            offs.append(box[:2])
        r.save(out / f"{i:03d}.png", optimize=True)
    return offs


GOLD = ((255, 232, 168), (150, 112, 52))
STEEL = ((255, 255, 255), (138, 146, 162))
BLUE, BLUE_HI = (36, 62, 168), (110, 140, 236)


def faces():
    """name -> hands (4x canvases) and options. The sweep of `enamel` turns round the subdial at 6."""
    return {
        "noir": dict(dial=dial_noir,
                     hour=hand_sword(104 * K, 15 * K, 20 * K, *GOLD, lume=(238, 232, 210)),
                     minute=hand_sword(150 * K, 11 * K, 24 * K, *GOLD, lume=(238, 232, 210)),
                     second=hand_needle(158 * K, 1.4 * K, 34 * K, (70, 104, 214), counter=5),
                     cap=cap((214, 178, 102), (255, 236, 180)), centre=(C, C)),
        "enamel": dict(dial=dial_enamel,
                       hour=hand_breguet(108 * K, 8 * K, 70 * K, 13 * K, BLUE, BLUE_HI),
                       minute=hand_breguet(150 * K, 4.4 * K, 132 * K, 6 * K, BLUE, BLUE_HI),
                       second=_small_seconds(),
                       cap=cap(BLUE, BLUE_HI), centre=(C, C + 82 * K)),
        "bleu": dict(dial=dial_bleu,
                     hour=hand_dauphine(104 * K, 17 * K, 16 * K, *STEEL),
                     minute=hand_dauphine(152 * K, 12 * K, 18 * K, *STEEL),
                     second=hand_needle(160 * K, 1.5 * K, 38 * K, (238, 242, 250), counter=5, tip=(214, 40, 40)),
                     cap=cap((226, 232, 242), (255, 255, 255)), centre=(C, C)),
    }


def _small_seconds() -> Image.Image:
    """The enamel dial's seconds hand: a fine blued needle turning round the subdial at 6."""
    img = blank()
    dr = ImageDraw.Draw(img)
    cx, cy = C, C + 82 * K
    dr.polygon([(cx - 0.9 * K, cy + 7 * K), (cx + 0.9 * K, cy + 7 * K), (cx + 0.5 * K, cy - 27 * K), (cx - 0.5 * K, cy - 27 * K)],
               fill=BLUE)
    dr.ellipse([cx - 2.6 * K, cy - 2.6 * K, cx + 2.6 * K, cy + 2.6 * K], fill=BLUE)
    return img


def build(out: Path):
    meta = {"size": S, "hour_steps": HOUR_STEPS, "minute_steps": MIN_STEPS, "second_steps": SEC_STEPS, "faces": {}}
    glass().save(out / "glass.png")
    for name, f in faces().items():
        d = out / name
        d.mkdir(parents=True, exist_ok=True)
        f["dial"]().save(d / "dial.png", optimize=True)
        positions(with_shadow(f["hour"], 2.5, 4, 5, 0.5), HOUR_STEPS, d / "hour", crop=False)
        positions(with_shadow(f["minute"], 3, 5, 5, 0.5), MIN_STEPS, d / "minute", crop=False)
        offs = positions(with_shadow(f["second"], 3, 5, 3, 0.35), SEC_STEPS, d / "second", crop=True, centre=f["centre"])
        f["cap"].save(d / "cap.png")
        meta["faces"][name] = {"second_offsets": offs, "date": name == "bleu", "sub_seconds": name == "enamel"}
        print(name, "done", flush=True)
    (out / "clock.json").write_text(json.dumps(meta))


if __name__ == "__main__":
    FONTS = Path(sys.argv[1])
    build(Path(sys.argv[2]))
