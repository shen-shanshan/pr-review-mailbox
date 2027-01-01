#!/usr/bin/env python3
"""Build the Latin subset of LXGW Yozai used by the page (site/fonts/).

Yozai (https://github.com/lxgw/yozai-font, SIL OFL 1.1) ships 15 MB TTF
files; the page is English, so only Latin, punctuation and the few symbols
the UI draws are kept, as WOFF2. Dev-only (needs fonttools + brotli); the
output is committed and not rebuilt by the workflow.

    gh release download v0.868 -R lxgw/yozai-font -p 'Yozai-Regular.ttf' \\
        -p 'Yozai-Medium.ttf' -D /tmp/yozai
    gh api repos/lxgw/yozai-font/contents/OFL.txt --jq .content | base64 -d \\
        > /tmp/yozai/OFL.txt
    python scripts/build_fonts.py /tmp/yozai
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from fontTools import subset

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "site" / "fonts"

WEIGHTS = {"Regular": "yozai-regular.woff2", "Medium": "yozai-medium.woff2"}

UNICODES = [
    *range(0x20, 0x7F),      # ASCII
    *range(0xA0, 0x100),     # Latin-1 (·, ×, accents)
    *range(0x2010, 0x2028),  # dashes, quotes, bullet, ellipsis
    *range(0x2030, 0x203B),  # per mille, primes, angle quotes
    *range(0x2190, 0x2194),  # arrows
    0x21BB,                  # ↻ reload button
    0x25B8, 0x25BE,          # ▸ ▾ group toggles
    0x2600, 0x263E,          # ☀ ☾ theme toggle
    0x2709, 0x2715,          # ✉ ✕
]


def build(src: Path, dst: Path) -> None:
    options = subset.Options()
    options.flavor = "woff2"
    options.layout_features = ["*"]
    options.name_IDs = ["*"]  # keep copyright and license records
    options.notdef_outline = True
    font = subset.load_font(str(src), options)
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=UNICODES)
    subsetter.subset(font)
    subset.save_font(font, str(dst), options)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", type=Path, help="directory with Yozai-*.ttf and OFL.txt")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for weight, name in WEIGHTS.items():
        build(args.src / f"Yozai-{weight}.ttf", OUT / name)
        print(f"wrote {OUT / name}: {(OUT / name).stat().st_size} bytes")
    shutil.copy(args.src / "OFL.txt", OUT / "OFL.txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
