"""Pillow helpers: the bundled wallpaper and logo, glass panels, UI icons and the player's head.

The artwork (assets/background.jpg, assets/logo.png) ships as files; only small UI glyphs (sidebar icons,
buttons, avatar) are drawn here.
"""

from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Optional

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps

from .. import paths

RGB = tuple[int, int, int]
SS = 4  # supersampling factor for anti-aliased shapes


def asset(name: str) -> Path:
    return paths.resource_dir() / "assets" / name


# ---------------------------------------------------------------------------------------------- basics
def rounded_mask(size: tuple[int, int], radius: float) -> Image.Image:
    w, h = size
    big = Image.new("L", (w * SS, h * SS), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), radius=radius * SS, fill=255)
    return big.resize((w, h), Image.Resampling.LANCZOS)


def circle_mask(size: int) -> Image.Image:
    big = Image.new("L", (size * SS, size * SS), 0)
    ImageDraw.Draw(big).ellipse((0, 0, size * SS - 1, size * SS - 1), fill=255)
    return big.resize((size, size), Image.Resampling.LANCZOS)


# ------------------------------------------------------------------------------------------ wallpaper
def _cover(img: Image.Image, w: int, h: int) -> Image.Image:
    scale = max(w / img.width, h / img.height)
    resized = img.resize((math.ceil(img.width * scale), math.ceil(img.height * scale)), Image.Resampling.LANCZOS)
    left, top = (resized.width - w) // 2, (resized.height - h) // 2
    return resized.crop((left, top, left + w, top + h))


def _readability_overlay(img: Image.Image) -> Image.Image:
    """Darken the left edge and the bottom a little so white text stays readable on any wallpaper."""
    w, h = img.size
    left = Image.linear_gradient("L").rotate(-90).resize((w, h))  # 255 at the left edge ... 0 at the right
    left = left.point(lambda v: int(max(0, v - 150) * 0.45))  # only the left ~40% is touched
    bottom = Image.linear_gradient("L").resize((w, h)).point(lambda v: int(max(0, v - 170) * 0.55))
    mask = ImageChops.add(left, bottom)
    return Image.composite(Image.new("RGB", (w, h), (2, 4, 10)), img, mask)


def load_background(width: int, height: int, custom: str = "") -> Image.Image:
    """The home-screen wallpaper scaled to cover width x height; `custom` is an optional image of your own."""
    candidates = [Path(custom).expanduser()] if custom else []
    candidates.append(asset("background.jpg"))
    for path in candidates:
        if path.is_file():
            try:
                with Image.open(path) as src:
                    return _readability_overlay(_cover(src.convert("RGB"), width, height))
            except OSError:
                continue
    plain = ImageOps.colorize(Image.linear_gradient("L").resize((width, height)), black=(5, 9, 20), white=(14, 22, 44))
    return _readability_overlay(plain)  # the launcher still starts if the artwork file is missing


def dimmed(img: Image.Image, blur: float = 7, brightness: float = 0.32) -> Image.Image:
    """Blurred, darkened copy of the wallpaper: the backdrop of the settings pages."""
    return ImageEnhance.Brightness(img.filter(ImageFilter.GaussianBlur(blur))).enhance(brightness)


def scrim(img: Image.Image, box: tuple[int, int, int, int], alpha: float = 0.35, blur: float = 40) -> Image.Image:
    """Soft dark patch behind a block of text (no visible edge) so it reads well on a busy wallpaper."""
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=min(box[2] - box[0], box[3] - box[1]) // 3, fill=int(255 * alpha))
    return Image.composite(Image.new("RGB", img.size, (2, 4, 10)), img, mask.filter(ImageFilter.GaussianBlur(blur)))


# ------------------------------------------------------------------------------------------ glass UI
def glass(
    bg: Image.Image,
    box: tuple[int, int, int, int],
    radius: float,
    tint: RGB = (10, 20, 40),
    alpha: float = 0.7,
    blur: float = 10,
    border: Optional[tuple[int, int, int, int]] = (255, 255, 255, 26),
) -> Image.Image:
    """Return a copy of `bg` with a frosted-glass panel baked in at `box` (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = box
    size = (x1 - x0, y1 - y0)
    out = bg.copy().convert("RGBA")
    region = out.crop(box).filter(ImageFilter.GaussianBlur(blur))
    region = Image.alpha_composite(region, Image.new("RGBA", size, tint + (int(255 * alpha),)))
    mask = rounded_mask(size, radius)
    if border:
        inner = Image.new("L", size, 0)
        inner.paste(rounded_mask((size[0] - 2, size[1] - 2), max(0.0, radius - 1)), (1, 1))
        edge = ImageChops.subtract(mask, inner)
        ring = Image.new("RGBA", size, border)
        ring.putalpha(edge.point(lambda v: v * border[3] // 255))
        region = Image.alpha_composite(region, ring)
    out.paste(region, (x0, y0), mask)
    return out.convert("RGB")


def button_image(size: tuple[int, int], fill: RGB, radius: float = 5) -> Image.Image:
    """Flat rounded button background."""
    img = Image.new("RGBA", size, fill + (255,))
    img.putalpha(rounded_mask(size, radius))
    return img


def tinted(icon: Image.Image, factor: float) -> Image.Image:
    """Brighter (>1) or dimmer (<1) copy of an RGBA icon."""
    r, g, b, a = icon.split()
    rgb = Image.merge("RGB", (r, g, b)).point(lambda v: max(0, min(255, int(v * factor))))
    out = rgb.convert("RGBA")
    out.putalpha(a)
    return out


# ------------------------------------------------------------------------------------------- icons
def _canvas(size: int) -> tuple[Image.Image, ImageDraw.ImageDraw, int]:
    big = size * SS
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img), big


def _finish(img: Image.Image, size: int) -> Image.Image:
    return img.resize((size, size), Image.Resampling.LANCZOS)


def icon_person(size: int, color: RGB = (200, 208, 224)) -> Image.Image:
    img, d, b = _canvas(size)
    d.ellipse((b * 0.31, b * 0.10, b * 0.69, b * 0.48), fill=color)
    d.pieslice((b * 0.12, b * 0.52, b * 0.88, b * 1.2), 180, 360, fill=color)
    return _finish(img, size)


def icon_gear(size: int, color: RGB = (205, 212, 228), teeth: int = 8) -> Image.Image:
    img, d, b = _canvas(size)
    c = b / 2
    r_out, r_in = b * 0.47, b * 0.36
    pts = []
    for i in range(teeth):
        a = 2 * math.pi * i / teeth
        step = 2 * math.pi / teeth
        for ang, rad in ((a - step * 0.30, r_in), (a - step * 0.17, r_out), (a + step * 0.17, r_out), (a + step * 0.30, r_in)):
            pts.append((c + rad * math.cos(ang), c + rad * math.sin(ang)))
    d.polygon(pts, fill=color)
    d.ellipse((c - r_in, c - r_in, c + r_in, c + r_in), fill=color)
    hole = Image.new("L", (b, b), 0)
    ImageDraw.Draw(hole).ellipse((c - b * 0.17, c - b * 0.17, c + b * 0.17, c + b * 0.17), fill=255)
    img.putalpha(ImageChops.subtract(img.getchannel("A"), hole))
    return _finish(img, size)


def icon_discord(size: int) -> Image.Image:
    img, d, b = _canvas(size)
    d.ellipse((0, 0, b - 1, b - 1), fill=(88, 101, 242))
    d.rounded_rectangle((b * 0.20, b * 0.30, b * 0.80, b * 0.68), radius=b * 0.16, fill=(255, 255, 255))
    d.polygon([(b * 0.26, b * 0.62), (b * 0.18, b * 0.80), (b * 0.40, b * 0.66)], fill=(255, 255, 255))
    d.polygon([(b * 0.74, b * 0.62), (b * 0.82, b * 0.80), (b * 0.60, b * 0.66)], fill=(255, 255, 255))
    for x in (0.37, 0.63):
        d.ellipse((b * (x - 0.065), b * 0.41, b * (x + 0.065), b * 0.57), fill=(88, 101, 242))
    return _finish(img, size)


def icon_youtube(size: int) -> Image.Image:
    img, d, b = _canvas(size)
    d.rounded_rectangle((0, b * 0.17, b - 1, b * 0.83), radius=b * 0.2, fill=(255, 0, 0))
    d.polygon([(b * 0.41, b * 0.34), (b * 0.41, b * 0.66), (b * 0.69, b * 0.5)], fill=(255, 255, 255))
    return _finish(img, size)


def icon_kick(size: int) -> Image.Image:
    img, d, b = _canvas(size)
    g = (83, 252, 24)
    d.rectangle((b * 0.12, b * 0.10, b * 0.36, b * 0.90), fill=g)
    d.polygon([(b * 0.36, b * 0.46), (b * 0.62, b * 0.10), (b * 0.90, b * 0.10), (b * 0.90, b * 0.30), (b * 0.62, b * 0.5)], fill=g)
    d.polygon([(b * 0.36, b * 0.50), (b * 0.62, b * 0.50), (b * 0.90, b * 0.70), (b * 0.90, b * 0.90), (b * 0.62, b * 0.90)], fill=g)
    return _finish(img, size)


def icon_play(size: int, color: RGB = (255, 255, 255)) -> Image.Image:
    img, d, b = _canvas(size)
    d.polygon([(b * 0.25, b * 0.12), (b * 0.25, b * 0.88), (b * 0.88, b * 0.5)], fill=color)
    return _finish(img, size)


def icon_list(size: int, color: RGB = (214, 222, 238)) -> Image.Image:
    img, d, b = _canvas(size)
    for i, y in enumerate((0.22, 0.5, 0.78)):
        d.ellipse((b * 0.06, b * (y - 0.06), b * 0.18, b * (y + 0.06)), fill=color)
        d.rounded_rectangle((b * 0.3, b * (y - 0.05), b * 0.94 - (i % 2) * b * 0.16, b * (y + 0.05)), radius=b * 0.04, fill=color)
    return _finish(img, size)


# --------------------------------------------------------------------------------------------- logo
def load_logo(size: int, custom: str = "") -> Image.Image:
    """The launcher logo scaled to fit a size x size box (aspect ratio kept); `custom` overrides the bundled one."""
    candidates = [Path(custom).expanduser()] if custom else []
    candidates.append(asset("logo.png"))
    for path in candidates:
        if path.is_file():
            try:
                with Image.open(path) as src:
                    return ImageOps.contain(src.convert("RGBA"), (size, size), Image.Resampling.LANCZOS)
            except OSError:
                continue
    return Image.new("RGBA", (size, size), (0, 0, 0, 0))


def load_app_icon(size: int, custom: str = "") -> Image.Image:
    """Square version of the logo (centred on a transparent canvas) for window and taskbar icons."""
    logo = load_logo(size, custom)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.alpha_composite(logo, ((size - logo.width) // 2, (size - logo.height) // 2))
    return canvas


# --------------------------------------------------------------------------------------------- heads
_DEFAULT_HEAD = [
    "11111111",
    "11111111",
    "12222221",
    "22222222",
    "23322332",
    "22222222",
    "22444422",
    "22422422",
]
_HEAD_PALETTE = {"1": (74, 46, 26), "2": (198, 146, 108), "3": (255, 255, 255), "4": (146, 86, 68)}


def _round(img: Image.Image, radius: float) -> Image.Image:
    out = img.convert("RGBA")
    out.putalpha(ImageChops.multiply(out.getchannel("A"), rounded_mask(out.size, radius)))
    return out


def default_head(size: int, radius: float) -> Image.Image:
    """Placeholder face shown until a skin is available."""
    px = Image.new("RGBA", (8, 8))
    for y, row in enumerate(_DEFAULT_HEAD):
        for x, ch in enumerate(row):
            px.putpixel((x, y), _HEAD_PALETTE[ch] + (255,))
    for pos in ((2, 4), (5, 4)):
        px.putpixel(pos, (60, 80, 180, 255))
    return _round(px.resize((size, size), Image.Resampling.NEAREST), radius)


def head_from_skin(png: bytes, size: int, radius: float) -> Image.Image:
    """Face (with the hat layer) of a Minecraft skin PNG, scaled with hard pixels like the game does."""
    with Image.open(io.BytesIO(png)) as skin:
        skin = skin.convert("RGBA")
        if skin.width < 64 or skin.height < 32:
            raise ValueError("not a skin")
        face = skin.crop((8, 8, 16, 16))
        face.alpha_composite(skin.crop((40, 8, 48, 16)))
    return _round(face.resize((size, size), Image.Resampling.NEAREST), radius)
