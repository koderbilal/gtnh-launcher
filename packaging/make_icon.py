"""Build the application icons from the logo (run when the logo changes; the results are committed).

    python packaging/make_icon.py

Writes packaging/icon.ico (Windows executable icon) and packaging/icon.png (256 px, for Linux desktop entries).
"""

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def square_icon(logo: Image.Image, size: int = 256, margin: float = 0.04) -> Image.Image:
    logo = logo.convert("RGBA")
    box = logo.getchannel("A").getbbox()  # trim the transparent border so the mark fills the icon
    if box:
        logo = logo.crop(box)
    inner = int(size * (1 - 2 * margin))
    logo.thumbnail((inner, inner), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.alpha_composite(logo, ((size - logo.width) // 2, (size - logo.height) // 2))
    return canvas


def main() -> None:
    with Image.open(ROOT / "gtnh_launcher" / "assets" / "logo.png") as logo:
        icon = square_icon(logo)
    icon.save(ROOT / "packaging" / "icon.png", optimize=True)
    icon.save(ROOT / "packaging" / "icon.ico", sizes=SIZES)
    print("wrote packaging/icon.ico and packaging/icon.png")


if __name__ == "__main__":
    main()
