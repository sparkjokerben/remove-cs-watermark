import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image, ImageDraw

from refs import ASSET, CLEAN, WM
from remove_cs_watermark.pdf_cleaner import clean_pdf


@unittest.skipUnless(WM is not None and CLEAN is not None, "缺少 references 样本")
class ReferencePdfTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _diff(self, a: pymupdf.Pixmap, b: pymupdf.Pixmap) -> float:
        self.assertEqual((a.width, a.height), (b.width, b.height))
        na = np.frombuffer(a.samples, np.uint8).astype(np.int16)
        nb = np.frombuffer(b.samples, np.uint8).astype(np.int16)
        return float(np.abs(na - nb).mean())

    def test_matches_clean_reference(self):
        out = self.dir / "out.pdf"
        report = clean_pdf(WM, out)
        self.assertGreaterEqual(report.watermarks_removed, 1)
        self.assertGreaterEqual(report.annotations_removed, 1)
        self.assertTrue(report.cropped)

        result = pymupdf.open(out)
        clean = pymupdf.open(CLEAN)
        try:
            self.assertEqual(result.page_count, clean.page_count)
            for i in range(clean.page_count):
                page, ref = result[i], clean[i]
                self.assertAlmostEqual(page.rect.width, ref.rect.width, places=1)
                self.assertAlmostEqual(page.rect.height, ref.rect.height, places=1)
                self.assertLess(self._diff(page.get_pixmap(dpi=120), ref.get_pixmap(dpi=120)), 0.5)
                self.assertEqual(page.get_links(), [])
                self.assertNotIn(b"/Im2 Do", page.read_contents())
        finally:
            result.close()
            clean.close()

    def test_no_crop_removes_only_watermark(self):
        out = self.dir / "out.pdf"
        report = clean_pdf(WM, out, crop=False)
        self.assertFalse(report.cropped)
        doc = pymupdf.open(out)
        try:
            for page in doc:
                self.assertAlmostEqual(page.rect.width, 595, places=1)
                self.assertAlmostEqual(page.rect.height, 842, places=1)
                pix = page.get_pixmap(dpi=100, clip=pymupdf.Rect(470, 795, 585, 840))
                self.assertGreater(int(np.frombuffer(pix.samples, np.uint8).min()), 245)
                self.assertEqual(page.get_links(), [])
        finally:
            doc.close()

    def test_already_clean_is_skipped(self):
        out = self.dir / "out.pdf"
        report = clean_pdf(CLEAN, out)
        self.assertEqual(report.output_path, "")
        self.assertFalse(out.exists())

    def test_existing_output_requires_overwrite(self):
        out = self.dir / "out.pdf"
        out.write_bytes(b"x")
        with self.assertRaises(FileExistsError):
            clean_pdf(WM, out)
        report = clean_pdf(WM, out, overwrite=True)
        self.assertTrue(Path(report.output_path).is_file())

    def test_default_output_name(self):
        src = self.dir / "扫描件_有水印.pdf"
        shutil.copy(WM, src)
        report = clean_pdf(src)
        self.assertEqual(Path(report.output_path).name, "扫描件_无水印.pdf")
        self.assertTrue(Path(report.output_path).is_file())


class TextWatermarkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_only_light_gray_text_is_removed(self):
        pdf_path = self.dir / "text.pdf"
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        page.insert_text(
            (72, 100),
            "CamScanner is mentioned in this black paragraph.",
            fontsize=12,
            color=(0, 0, 0),
        )
        page.insert_text((72, 780), "CamScanner", fontsize=24, color=(0.75, 0.75, 0.75))
        doc.save(pdf_path)
        doc.close()

        out = self.dir / "text_out.pdf"
        report = clean_pdf(pdf_path, out)
        self.assertEqual(report.watermarks_removed, 1)
        result = pymupdf.open(out)
        try:
            text = result[0].get_text()
            self.assertIn("black paragraph", text)
            self.assertEqual(text.count("CamScanner"), 1)
        finally:
            result.close()


@unittest.skipUnless(ASSET.is_file(), "缺少水印模板")
class SyntheticPdfTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _make_banner_pdf(self, with_signature: bool) -> Path:
        scan = Image.new("RGB", (900, 1200), "white")
        draw = ImageDraw.Draw(scan)
        for i in range(8):
            y = 100 + i * 120
            draw.rectangle([80, y, 820, y + 30], outline="black", width=2)
        scan_path = self.dir / "scan.jpg"
        scan.save(scan_path, quality=90)

        pdf_path = self.dir / ("signed.pdf" if with_signature else "banner.pdf")
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        page.insert_image(
            pymupdf.Rect(23, 0, 572, 790), filename=str(scan_path), keep_proportion=False
        )
        if with_signature:
            signature = Image.new("RGB", (120, 80), "white")
            ImageDraw.Draw(signature).ellipse([10, 10, 110, 70], outline="black", width=5)
            sig_path = self.dir / "sig.png"
            signature.save(sig_path)
            page.insert_image(pymupdf.Rect(100, 795, 160, 835), filename=str(sig_path))
        page.insert_image(pymupdf.Rect(476, 802, 580, 832), filename=str(ASSET))
        page.insert_link(
            {
                "kind": pymupdf.LINK_URI,
                "from": pymupdf.Rect(476, 802, 580, 832),
                "uri": "https://v3.camscanner.com/user/download",
            }
        )
        doc.save(pdf_path)
        doc.close()
        return pdf_path

    def test_crops_added_margin(self):
        out = self.dir / "out.pdf"
        report = clean_pdf(self._make_banner_pdf(False), out)
        self.assertEqual(report.watermarks_removed, 1)
        self.assertEqual(report.annotations_removed, 1)
        self.assertTrue(report.cropped)
        doc = pymupdf.open(out)
        try:
            page = doc[0]
            self.assertAlmostEqual(page.rect.width, 549, delta=1)
            self.assertAlmostEqual(page.rect.height, 790, delta=1)
            self.assertEqual(page.get_links(), [])
        finally:
            doc.close()

    def test_keeps_unconfirmed_signature_in_margin(self):
        out = self.dir / "out.pdf"
        report = clean_pdf(self._make_banner_pdf(True), out)
        self.assertEqual(report.watermarks_removed, 1)
        self.assertEqual(report.annotations_removed, 1)
        self.assertFalse(report.cropped)
        self.assertTrue(any("未确认" in warning for warning in report.warnings))

        result = pymupdf.open(out)
        try:
            page = result[0]
            wm = page.get_pixmap(dpi=100, clip=pymupdf.Rect(470, 795, 585, 840))
            self.assertGreater(int(np.frombuffer(wm.samples, np.uint8).min()), 240)
            sig = page.get_pixmap(dpi=100, clip=pymupdf.Rect(95, 790, 165, 840))
            self.assertLess(int(np.frombuffer(sig.samples, np.uint8).min()), 120)
        finally:
            result.close()


if __name__ == "__main__":
    unittest.main()
