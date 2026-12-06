"""Preview the three faces at 10:09:30, side by side (no position sets rendered), to judge the look.

    python preview.py <fonts dir> <out.png>
"""
import sys
from pathlib import Path

from PIL import Image

import make_clock as mc

mc.FONTS = Path(sys.argv[1])
S, C = mc.S, mc.C
h, m, s = 10, 9, 30
gl = mc.glass()
out = Image.new("RGB", (S * 3 + 40, S + 20), (40, 40, 44))
for i, (name, f) in enumerate(mc.faces().items()):
    img = f["dial"]().convert("RGBA")
    for hand, deg, sh, centre in ((f["hour"], (h % 12 + m / 60) * 30, (2.5, 4, 5, 0.5), (C, C)),
                                  (f["minute"], (m + s / 60) * 6, (3, 5, 5, 0.5), (C, C)),
                                  (f["second"], s * 6, (3, 5, 3, 0.35), f["centre"])):
        r = mc.with_shadow(hand, *sh).rotate(-deg, resample=Image.BICUBIC, center=centre)
        img.alpha_composite(r.resize((S, S), Image.LANCZOS))
    img.alpha_composite(f["cap"])
    img.alpha_composite(gl)
    out.paste(img.convert("RGB"), (10 + i * (S + 10), 10))
out.save(sys.argv[2])
