import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from refs import WM
from remove_cs_watermark.cli import main


@unittest.skipUnless(WM is not None, "缺少 references 样本")
class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_json_and_outdir(self):
        src = self.dir / "扫描件_有水印.pdf"
        shutil.copy(WM, src)
        outdir = self.dir / "out"
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = main([str(src), "-o", str(outdir), "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(stdout.getvalue())
        self.assertEqual(len(payload["results"]), 1)
        self.assertEqual(payload["errors"], [])
        output = Path(payload["results"][0]["output"])
        self.assertTrue(output.is_file())
        self.assertEqual(output.name, "扫描件_无水印.pdf")

    def test_unsupported_file(self):
        path = self.dir / "note.txt"
        path.write_text("x")
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            code = main([str(path)])
        self.assertEqual(code, 1)

    def test_directory_input(self):
        src = self.dir / "扫描件_有水印.pdf"
        shutil.copy(WM, src)
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            code = main([str(self.dir)])
        self.assertEqual(code, 0)
        self.assertTrue((self.dir / "扫描件_无水印.pdf").is_file())


if __name__ == "__main__":
    unittest.main()
