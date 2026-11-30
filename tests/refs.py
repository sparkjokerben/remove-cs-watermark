from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "references"
ASSET = ROOT / "tests" / "fixtures" / "camscanner_watermark.jpg"


def _find_samples() -> tuple[Path | None, Path | None]:
    if not REF.is_dir():
        return None, None
    for watermarked in sorted(REF.glob("*_有水印.pdf")):
        clean = watermarked.with_name(watermarked.name.replace("_有水印", "", 1))
        if clean.is_file():
            return watermarked, clean
    return None, None


WM, CLEAN = _find_samples()
