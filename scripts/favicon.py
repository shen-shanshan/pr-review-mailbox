#!/usr/bin/env python3
"""Write site/favicon.png: the reviewer's GitHub avatar cut to a circle.

Browsers show favicons as-is (CSS cannot round them), so the circle is baked
into a transparent PNG. Run by .github/workflows/update.yml on every run, so
the icon follows avatar changes.
"""

from __future__ import annotations

import argparse
import io
import sys
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mailbox.config import ROOT, load_settings  # noqa: E402

SIZE = 128
SUPERSAMPLE = 4  # draw the mask larger, then downscale, for a smooth edge


def circle_icon(avatar: Image.Image, size: int = SIZE) -> Image.Image:
    big = size * SUPERSAMPLE
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, big - 1, big - 1), fill=255)
    mask = mask.resize((size, size), Image.LANCZOS)
    icon = avatar.convert("RGBA").resize((size, size), Image.LANCZOS)
    icon.putalpha(mask)
    return icon


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=str(ROOT / "site" / "favicon.png"))
    args = ap.parse_args()

    url = f"https://github.com/{load_settings().reviewer}.png?size={SIZE * 2}"
    with urllib.request.urlopen(url, timeout=30) as resp:
        avatar = Image.open(io.BytesIO(resp.read()))
    circle_icon(avatar).save(args.out, optimize=True)
    print(f"wrote {args.out} from {url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
