#!/usr/bin/env python3
"""The Voitta logos for the GL.iNet Comet Q (GL-RMQ1), round 360x360 screen.

    python3 make_logos.py OUT_DIR [--vpn ADDRESS] [--font FONT.ttf] [--gl-icons GL_HOME_ICONS_DIR]

Needs Pillow (pip install pillow). --vpn is the KVM's address on the VPN, drawn into the home screen's backdrop.

Writes, in the formats and orientations GL's own files have (measured on firmware rmq1-1.8.3):
- boot-logo.png  360x360 RGBA: the screen app's start-up picture (/etc/rmq1-gui/picture/boot/logo.png), a dark disc.
- logo.bmp       360x360 24-bit BMP, turned a quarter turn clockwise (/etc/rmq1-gui/picture/logo.bmp).
- home-background.png 360x360 RGBA: the home screen's backdrop (/etc/rmq1-gui/picture/home/background.png).
- splash.bmp     360x360 24-bit BMP for the bootloader (the "logo" flash area, mtd5): turned and mirrored as GL's is.
- preview-*.png  how each looks on the screen, upright, to check by eye.

The mark is the Voitta V (voitta.ai's voitta-mark.svg: a blue #0071e3 chevron) drawn here directly, with the word
Voitta under it. The font is the screen's own (IBM Plex Sans): copy it from the KVM and pass it with --font, or a
default font is used.
"""
import argparse
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

S = 360
BLUE = (0, 113, 227)
WHITE = (255, 255, 255)
DARK = (12, 18, 28)                     # GL's disc colour is near-black navy; ours, a touch bluer


def mark(d: ImageDraw.ImageDraw, cx: int, cy: int, size: int, colour, width: int):
    """The V of voitta-mark.svg (14,18 -> 32,50 -> 50,18 in a 64 box), centred at cx, cy."""
    k = size / 64
    pts = [(cx + (x - 32) * k, cy + (y - 34) * k) for x, y in ((14, 18), (32, 50), (50, 18))]
    d.line(pts, fill=colour, width=width, joint="curve")
    r = width / 2
    for x, y in (pts[0], pts[2]):                         # round caps, as stroke-linecap="round"
        d.ellipse((x - r, y - r, x + r, y + r), fill=colour)


def face(font_path: str | None, disc: bool) -> Image.Image:
    """The upright picture: the V and 'Voitta', on black (outside the round screen) or on a dark disc."""
    im = Image.new("RGBA" if disc else "RGB", (S, S), (0, 0, 0, 0) if disc else (0, 0, 0))
    d = ImageDraw.Draw(im)
    if disc:
        d.ellipse((0, 0, S - 1, S - 1), fill=DARK + (255,))
    mark(d, S // 2, 150, 120, BLUE, 26)
    try:
        f = ImageFont.truetype(font_path, 46) if font_path else ImageFont.load_default(46)
    except OSError:
        f = ImageFont.load_default(46)
    w = d.textlength("Voitta", font=f)
    d.text(((S - w) / 2, 222), "Voitta", font=f, fill=WHITE)
    return im


def home_background(vpn: str | None = None, font_path: str | None = None) -> Image.Image:
    """The home screen's backdrop (/etc/rmq1-gui/picture/home/background.png, GL's picture of the Earth): dark navy and
    a soft blue glow low down. With vpn, one line between the IP (drawn by the screen app, about y 113-150) and the arc
    of the buttons (from y 180): "VPN <address>" in green when the tunnel is up, "VPN off" in grey when not.
    The V is not here (faint behind the IP, it could not be seen): it is the status-row icon."""
    im = Image.new("RGBA", (S, S), DARK + (255,))
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    for i in range(60):                                   # a wide, soft ellipse of light below the centre
        a = int(2 + i * 0.9)
        g.ellipse((-40 + i * 2, 190 + i, S + 40 - i * 2, 470 - i), fill=BLUE + (min(a, 60),))
    im = Image.alpha_composite(im, glow)
    if vpn is not None:
        d = ImageDraw.Draw(im)
        try:
            f = ImageFont.truetype(font_path, 17) if font_path else ImageFont.load_default(17)
        except OSError:
            f = ImageFont.load_default(17)
        up = vpn != "off"
        text = f"VPN {vpn}" if up else "VPN off"
        colour = (64, 214, 120) if up else (150, 158, 170)
        dot, gap = 10, 7
        w = dot + gap + d.textlength(text, font=f)
        x0, y = (S - w) / 2, 158
        d.ellipse((x0, y + 5, x0 + dot, y + 5 + dot), fill=colour if up else None, outline=colour, width=2)
        d.text((x0 + dot + gap, y), text, font=f, fill=colour)
    return im


def status_mark() -> Image.Image:
    """The status row's V (48x48, where GL shows its cloud state): the favicon, a white rounded tile with the blue V,
    drawn at 4x and scaled down for clean edges."""
    k = 4
    big = Image.new("RGBA", (48 * k, 48 * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    pad = 9 * k
    d.rounded_rectangle((pad, pad, 48 * k - pad, 48 * k - pad), radius=6 * k, fill=WHITE + (255,))
    mark(d, 24 * k, 24 * k + 2 * k, 26 * k, BLUE, 5 * k)
    return big.resize((48, 48), Image.Resampling.LANCZOS)


def smaller(src: Image.Image, scale: float) -> Image.Image:
    """GL's button picture made smaller, centred in the same canvas: the screen app places and touches the canvas, so
    the button keeps its place and its touch area."""
    w, h = src.size
    small = src.resize((round(w * scale), round(h * scale)), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.alpha_composite(small, ((w - small.width) // 2, (h - small.height) // 2))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="The Voitta pictures for a Comet Q's round screen.")
    ap.add_argument("out_dir")
    ap.add_argument("--vpn", default=None, help="the KVM's VPN address, for the home screen's VPN line")
    ap.add_argument("--font", default=None, help="IBMPlexSans-Medium.ttf from the KVM")
    ap.add_argument("--gl-icons", default=None, help="a folder with GL's own home icons, to make them smaller")
    args = ap.parse_args()
    out = Path(args.out_dir)
    font = args.font
    out.mkdir(parents=True, exist_ok=True)
    boot = face(font, disc=True)
    boot.save(out / "boot-logo.png")
    flat = face(font, disc=False)
    # GL's logo.bmp shows its wordmark reading bottom to top: the upright picture turned 90 degrees counter-clockwise
    # gives that (PIL's ROTATE_90 is counter-clockwise).
    turned = flat.transpose(Image.Transpose.ROTATE_90)
    turned.save(out / "logo.bmp")
    # The bootloader's copy is the upright picture transposed (mirrored across its diagonal). Measured against GL's own
    # files: of the eight turns and mirrors, ROTATE_90 matches logo.bmp and TRANSPOSE matches the splash, each to within
    # the anti-aliasing of the edges.
    flat.transpose(Image.Transpose.TRANSPOSE).save(out / "splash.bmp")
    home_background().save(out / "home-background.png")
    if args.vpn:
        home_background(args.vpn, font).save(out / "background-vpn-up.png")
        home_background("off", font).save(out / "background-vpn-off.png")
    status_mark().save(out / "status-mark.png")
    gl = Path(args.gl_icons) if args.gl_icons else None        # GL's original home icons, to make smaller
    if gl:
        for f in sorted(gl.glob("*.png")):
            if f.stem.startswith(("km_", "video_")):
                smaller(Image.open(f).convert("RGBA"), 0.72).save(out / f"icon-{f.name}")
            elif f.stem in ("session_on", "session_off"):
                smaller(Image.open(f).convert("RGBA"), 0.78).save(out / f"icon-{f.name}")
    boot.save(out / "preview-boot-logo.png")
    flat.save(out / "preview-upright.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
