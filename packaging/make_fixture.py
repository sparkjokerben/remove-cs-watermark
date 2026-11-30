import sys
from pathlib import Path

from PIL import Image, ImageDraw

from remove_cs_watermark.image_cleaner import _get_template


def main() -> None:
    target = Path(sys.argv[1])
    target.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (1200, 1600), "white")
    draw = ImageDraw.Draw(img)
    for i in range(12):
        y = 120 + i * 95
        draw.rectangle([80, y, 1120, y + 40], outline="black", width=2)
    banner = _get_template().convert("RGB").resize((300, 86))
    img.paste(banner, (850, 1474))
    img.save(target)


if __name__ == "__main__":
    main()
