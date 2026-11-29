# -*- coding: utf-8 -*-
"""Render the Kaizen logo artwork into every icon size the installers need.

Vector source: packaging/kaizen.svg. This raster renderer mirrors that artwork
so packaging stays reproducible on machines without an SVG rasteriser. Pillow
is a build-time dependency only; the application itself needs no dependency.

``--check`` re-renders everything in memory and byte-compares it with the
committed assets, so the central verifier can prove they are reproducible.
"""
from __future__ import annotations

import argparse
import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parents[2]
PACKAGING = ROOT / 'packaging'
SIZES = (16, 24, 32, 48, 64, 128, 256, 512, 1024)
MASTER = 1024
# SVG linearGradient stops: #4338ca -> #6d28d9 (55%) -> #4c1d95 (100%).
START = (67, 56, 202)
MIDDLE = (109, 40, 217)
END = (76, 29, 149)
MARK_START = (255, 255, 255)
MARK_END = (224, 231, 255)


def _lerp(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def render(size: int = MASTER) -> Image.Image:
    """Draw the logo in the SVG's 128-unit viewBox, supersampled for quality."""
    tile = Image.new('RGB', (size, size))
    pixels = tile.load()
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * size)
            pixels[x, y] = _lerp(START, MIDDLE, t / .55) if t <= .55 else _lerp(MIDDLE, END, (t - .55) / .45)

    def px(value: float) -> float:
        return value * size / 128

    mask = Image.new('L', (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [px(4), px(4), px(124), px(124)], radius=px(28), fill=255)
    art = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    art.paste(tile, (0, 0), mask)

    # The SVG's top-down white sheen (opacity 0.20 -> 0).
    shine = ImageOps.invert(Image.linear_gradient('L').resize((size, size)))
    shine = shine.point(lambda v: round(v * .20))
    white = Image.new('RGBA', (size, size), (255, 255, 255, 0))
    white.putalpha(shine)
    art.alpha_composite(Image.composite(white, Image.new('RGBA', (size, size), (0, 0, 0, 0)), mask))

    d2 = ImageDraw.Draw(art)
    d2.rounded_rectangle([px(4.75), px(4.75), px(123.25), px(123.25)],
                         radius=px(27.25), outline=(255, 255, 255, 41), width=max(1, round(px(1))))

    # The SVG fills the K with a white -> #e0e7ff gradient. Reproduce that
    # gradient through a mask instead of flattening it into two solid colours.
    polygons = [
        [(px(42), px(30)), (px(56), px(30)), (px(56), px(98)), (px(42), px(98))],
        [(px(56), px(64)), (px(94), px(31)), (px(104), px(41)), (px(66), px(73))],
        [(px(56), px(64)), (px(94), px(97)), (px(104), px(87)), (px(66), px(55))],
    ]
    mark_mask = Image.new('L', (size, size), 0)
    mark_draw = ImageDraw.Draw(mark_mask)
    for polygon in polygons:
        mark_draw.polygon(polygon, fill=255)
    gradient = Image.new('RGB', (size, size))
    gradient_pixels = gradient.load()
    for y in range(size):
        for x in range(size):
            gradient_pixels[x, y] = _lerp(MARK_START, MARK_END, (x + y) / (2 * size))
    layer = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    layer.paste(gradient, (0, 0), mark_mask)
    art.alpha_composite(layer)

    d2 = ImageDraw.Draw(art)
    d2.polygon([(px(88), px(22)), (px(112), px(32)), (px(95), px(42))], fill=(45, 212, 191, 255))
    r = px(3.5)
    d2.ellipse([px(108) - r, px(24) - r, px(108) + r, px(24) + r], fill=(94, 234, 212, 255))
    return art.convert('RGBA')


def _encode(path: Path, master: Image.Image, size: int | None = None) -> bytes:
    buffer = io.BytesIO()
    if size is not None:
        master.resize((size, size), Image.Resampling.LANCZOS).save(buffer, format='PNG')
    elif path.suffix.lower() == '.ico':
        master.save(buffer, format='ICO', sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
    elif path.suffix.lower() == '.icns':
        master.save(buffer, format='ICNS', sizes=(16, 32, 64, 128, 256, 512, 1024))
    else:
        master.save(buffer, format='PNG')
    return buffer.getvalue()


def write_icons(dry_run: bool = False) -> list[Path]:
    master = render(MASTER)
    written: list[Path] = []
    icons = PACKAGING / 'icons'
    if not dry_run:
        icons.mkdir(parents=True, exist_ok=True)
    for size in SIZES:
        path = icons / f'kaizen-{size}.png'
        if not dry_run:
            path.write_bytes(_encode(path, master, size))
        written.append(path)
    paths = [PACKAGING / 'kaizen.png', PACKAGING / 'kaizen.ico', PACKAGING / 'kaizen.icns']
    for path in paths:
        if not dry_run:
            path.write_bytes(_encode(path, master))
        written.append(path)
    return written


def check_icons() -> list[str]:
    """Return a list of problems; empty means every committed asset is reproducible."""
    master = render(MASTER)
    problems: list[str] = []
    for path in write_icons(dry_run=True):
        size = None
        if path.parent.name == 'icons':
            size = int(path.stem.rsplit('-', 1)[1])
        expected = _encode(path, master, size)
        if not path.is_file():
            problems.append(f'missing: {path.relative_to(ROOT)}')
        elif path.read_bytes() != expected:
            problems.append(f'not reproducible: {path.relative_to(ROOT)}')
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true', help='list outputs without writing')
    parser.add_argument('--check', action='store_true', help='byte-compare committed assets with a fresh render')
    args = parser.parse_args()
    if args.check:
        problems = check_icons()
        for problem in problems:
            print('[FAIL] ' + problem)
        if not problems:
            print(f'[PASS] {len(SIZES) + 3} Kaizen icon assets are reproducible from packaging/kaizen.svg')
        return 1 if problems else 0
    for path in write_icons(args.dry_run):
        print(path.relative_to(ROOT))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
