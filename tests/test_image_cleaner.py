import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from refs import ASSET
from remove_cs_watermark.image_cleaner import clean_image


def make_doc(with_banner: bool = True, footer_left: bool = False) -> Image.Image:
    img = Image.new("RGB", (1200, 1600), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=28)
    for i in range(12):
        y = 120 + i * 95
        draw.rectangle([80, y, 1120, y + 40], outline="black", width=2)
        draw.text((100, y + 8), f"Document line {i}: test content 2026", fill="black", font=font)
    if footer_left:
        draw.text((80, 1500), "第 1 页 共 3 页", fill="black", font=font)
    if with_banner:
        banner = Image.open(ASSET).convert("RGB").resize((300, 86))
        img.paste(banner, (850, 1474))
    return img


@unittest.skipUnless(ASSET.is_file(), "缺少水印模板")
class ImageCleanerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, img: Image.Image):
        src = self.dir / "in.png"
        out = self.dir / "out.png"
        img.save(src)
        report = clean_image(src, out)
        return report, out

    def test_removes_banner_and_preserves_document(self):
        img = make_doc()
        report, out = self._run(img)
        self.assertEqual(report.watermarks_removed, 1)
        before = np.asarray(img)
        after = np.asarray(Image.open(out).convert("RGB"))
        self.assertGreaterEqual(int(after[1460:1570, 840:1170].min()), 250)
        self.assertEqual(int((before[:1400] != after[:1400]).sum()), 0)

    def test_rejects_page_number_only(self):
        img = make_doc(with_banner=False, footer_left=True)
        report, out = self._run(img)
        self.assertEqual(report.output_path, "")
        self.assertFalse(out.exists())

    def test_preserves_footer_next_to_banner(self):
        img = make_doc(footer_left=True)
        report, out = self._run(img)
        self.assertEqual(report.watermarks_removed, 1)
        before = np.asarray(img)
        after = np.asarray(Image.open(out).convert("RGB"))
        self.assertEqual(int((before[1490:1540, 60:300] != after[1490:1540, 60:300]).sum()), 0)
        self.assertGreaterEqual(int(after[1460:1570, 840:1170].min()), 250)

    def test_keeps_jpeg_format(self):
        img = make_doc()
        src = self.dir / "in.jpg"
        out = self.dir / "out.jpg"
        img.save(src, quality=95)
        report = clean_image(src, out)
        self.assertEqual(report.watermarks_removed, 1)
        with Image.open(out) as result:
            self.assertEqual(result.format, "JPEG")


if __name__ == "__main__":
    unittest.main()
