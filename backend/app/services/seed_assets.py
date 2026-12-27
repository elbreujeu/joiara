from __future__ import annotations

import asyncio
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

PALETTES = [
    ((52, 24, 72), (255, 122, 102), (255, 200, 140)),
    ((20, 44, 68), (98, 190, 255), (170, 240, 220)),
    ((58, 24, 40), (255, 110, 150), (255, 190, 160)),
    ((24, 50, 44), (95, 211, 154), (210, 255, 200)),
    ((48, 34, 20), (255, 184, 107), (255, 232, 190)),
    ((34, 28, 72), (150, 130, 255), (220, 200, 255)),
    ((64, 22, 28), (255, 100, 100), (255, 200, 170)),
    ((24, 40, 60), (90, 170, 220), (240, 210, 255)),
]


def _hex_to_rgb(color: tuple[int, int, int]) -> tuple[int, int, int]:
    return color


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ):
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


def generate_character_placeholder(index: int, letter: str, width: int = 640, height: int = 854) -> bytes:
    import io

    top, accent, glow = PALETTES[(index - 1) % len(PALETTES)]
    img = Image.new("RGB", (width, height), top)
    grad_draw = ImageDraw.Draw(img)
    for y in range(height):
        t = y / max(1, height - 1)
        r = min(255, int(top[0] * (1 - t) + accent[0] * 0.35 * t + 10 * t))
        g = min(255, int(top[1] * (1 - t) + accent[1] * 0.25 * t + 8 * t))
        b = min(255, int(top[2] * (1 - t) + accent[2] * 0.30 * t + 14 * t))
        grad_draw.line([(0, y), (width, y)], fill=(r, g, b))

    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    # Abstract shapes / silhouette feel
    d.ellipse(
        [int(width * 0.18), int(height * 0.16), int(width * 0.82), int(height * 0.80)],
        fill=(*glow, 46),
    )
    d.ellipse(
        [int(width * 0.30), int(height * 0.20), int(width * 0.70), int(height * 0.60)],
        fill=(*accent, 70),
    )
    d.ellipse(
        [int(width * 0.14), int(height * 0.60), int(width * 0.86), int(height * 1.25)],
        fill=(*top, 170),
    )
    # Star sparkles
    for sx, sy, size in ((0.16, 0.14, 9), (0.82, 0.22, 6), (0.74, 0.72, 7), (0.22, 0.72, 5)):
        x, y = int(width * sx), int(height * sy)
        d.line([(x - size, y), (x + size, y)], fill=(*glow, 180), width=3)
        d.line([(x, y - size), (x, y + size)], fill=(*glow, 180), width=3)

    # Large initial monogram
    font = _font(int(width * 0.36))
    bbox = d.textbbox((0, 0), letter, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx, ty = (width - tw) / 2 - bbox[0], (height - th) / 2 - bbox[1] - int(height * 0.02)
    d.text((tx + 4, ty + 6), letter, font=font, fill=(0, 0, 0, 70))
    d.text((tx, ty), letter, font=font, fill=(255, 246, 238, 235))

    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    out = io.BytesIO()
    img.save(out, format="WEBP", quality=85, method=4)
    return out.getvalue()


async def ensure_placeholder(settings, relative_path: str, index: int, letter: str) -> None:
    target = settings.resolved_uploads_dir / relative_path
    if target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    data = await asyncio.to_thread(generate_character_placeholder, index, letter)
    await asyncio.to_thread(target.write_bytes, data)
