"""Remove CamScanner's bottom banner watermark from images via template matching.

The bundled template is the CamScanner banner (QR + CS logo + 扫描全能王).
Only removes a match near the bottom edge whose surroundings are blank paper.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from .report import CleanReport
from .util import default_output_path, unique_path

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
_TEMPLATE_PATH = Path(__file__).with_name("assets") / "camscanner_watermark.jpg"
_THRESHOLD = 0.65

_template: Image.Image | None = None


def _get_template() -> Image.Image:
    global _template
    if _template is None:
        if not _TEMPLATE_PATH.is_file():
            raise FileNotFoundError(f"缺少水印模板: {_TEMPLATE_PATH}")
        _template = Image.open(_TEMPLATE_PATH).convert("L")
    return _template


def _ncc_peak(image: np.ndarray, template: np.ndarray) -> tuple[float, int, int]:
    h, w = template.shape
    ih, iw = image.shape
    if h >= ih or w >= iw:
        return -1.0, 0, 0
    n = h * w
    ii = np.pad(image.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    ii2 = np.pad((image * image).cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    win_sum = ii[h:, w:] - ii[:-h, w:] - ii[h:, :-w] + ii[:-h, :-w]
    win_sum2 = ii2[h:, w:] - ii2[:-h, w:] - ii2[h:, :-w] + ii2[:-h, :-w]
    mean = win_sum / n
    var = np.maximum(win_sum2 / n - mean * mean, 0.0)

    spectrum = np.fft.rfft2(image)
    tpl_spectrum = np.fft.rfft2(template, s=image.shape)
    corr = np.fft.irfft2(spectrum * np.conj(tpl_spectrum), s=image.shape)
    num = corr[: ih - h + 1, : iw - w + 1] - mean * template.sum()
    tvar = float(((template - template.mean()) ** 2).sum())
    ncc = np.full(num.shape, -1.0)
    valid = var > 10.0
    ncc[valid] = num[valid] / np.sqrt(n * var[valid] * tvar)
    y, x = np.unravel_index(int(np.argmax(ncc)), ncc.shape)
    return float(ncc[y, x]), int(x), int(y)


def _find_banner(gray: np.ndarray) -> tuple[float, tuple[int, int, int, int]]:
    full_h, full_w = gray.shape
    work_w = min(1200, full_w)
    if work_w < 80:
        return -1.0, (0, 0, 0, 0)
    work_h = max(1, round(full_h * work_w / full_w))
    work = np.asarray(Image.fromarray(gray).resize((work_w, work_h), Image.BILINEAR))

    y_start = int(work_h * 0.55)
    search = np.asarray(
        Image.fromarray(work[y_start:]).filter(ImageFilter.GaussianBlur(1.2))
    ).astype(np.float64)
    template = _get_template()
    th, tw = template.height, template.width

    best_score = -1.0
    best_box = (0, 0, 0, 0)
    for frac in np.geomspace(0.10, 0.45, 30):
        target_w = int(frac * work_w)
        target_h = max(8, round(th * target_w / tw))
        if target_h >= search.shape[0] or target_w >= search.shape[1]:
            continue
        tpl = template.resize((target_w, target_h), Image.BICUBIC)
        tpl = tpl.filter(ImageFilter.GaussianBlur(max(0.6, 1.2 * target_w / tw)))
        score, x, y = _ncc_peak(search, np.asarray(tpl).astype(np.float64))
        if score > best_score:
            best_score = score
            best_box = (x, y + y_start, target_w, target_h)

    if best_score < _THRESHOLD:
        return best_score, (0, 0, 0, 0)
    x, y, w, h = best_box
    scale_x = full_w / work_w
    scale_y = full_h / work_h
    box = (
        int(x * scale_x),
        int(y * scale_y),
        int((x + w) * scale_x),
        int((y + h) * scale_y),
    )
    if box[3] < 0.80 * full_h:
        return -1.0, (0, 0, 0, 0)
    return best_score, box


def _save(img: Image.Image, out: Path, original: Image.Image, ext: str) -> None:
    params = {}
    fmt = (original.format or ext.lstrip(".")).upper()
    if fmt == "JPG":
        fmt = "JPEG"
    info = original.info
    if fmt == "JPEG":
        params = {"quality": 95, "subsampling": 0}
        if info.get("dpi"):
            params["dpi"] = info["dpi"]
        if info.get("exif"):
            params["exif"] = info["exif"]
    elif fmt == "PNG" and info.get("icc_profile"):
        params["icc_profile"] = info["icc_profile"]
    try:
        img.save(out, format=fmt, **params)
    except Exception:
        img.save(out, format=fmt)


def clean_image(
    input_path: str | Path,
    output_path: str | Path | None = None,
    *,
    overwrite: bool = False,
) -> CleanReport:
    src = Path(input_path).expanduser()
    if not src.is_file():
        raise FileNotFoundError(f"文件不存在: {src}")
    if src.suffix.lower() not in IMAGE_SUFFIXES:
        raise ValueError(f"不支持的图片格式: {src}")

    if output_path is None:
        out = unique_path(default_output_path(src))
    else:
        out = Path(output_path).expanduser()
        if out.resolve() == src.resolve():
            raise ValueError("输出路径不能与输入相同")
        if out.exists() and not overwrite:
            raise FileExistsError(f"输出文件已存在: {out}")
        out.parent.mkdir(parents=True, exist_ok=True)

    with Image.open(src) as original:
        original.load()
        rgb = np.asarray(original.convert("RGB")).copy()
        gray = np.asarray(original.convert("L"))
        score, (bx0, by0, bx1, by1) = _find_banner(gray)
        if bx1 <= bx0 or by1 <= by0:
            return CleanReport(
                input_path=str(src),
                output_path="",
                kind="image",
                warnings=["未检测到水印（仅支持底部横幅水印）"],
            )

        frame = max(2, round((by1 - by0) * 0.25))
        fx0, fy0 = max(0, bx0 - frame), max(0, by0 - frame)
        fx1, fy1 = min(rgb.shape[1], bx1 + frame), min(rgb.shape[0], by1 + frame)
        region = rgb[fy0:fy1, fx0:fx1]
        paper_mask = region.min(axis=2) >= 235
        if paper_mask.mean() < 0.6:
            return CleanReport(
                input_path=str(src),
                output_path="",
                kind="image",
                warnings=["水印区域不在空白页边，已跳过"],
            )
        paper = np.median(region[paper_mask], axis=0)
        pad = max(2, round((bx1 - bx0) * 0.01))
        rx0, ry0 = max(0, bx0 - pad), max(0, by0 - pad)
        rx1, ry1 = min(rgb.shape[1], bx1 + pad), min(rgb.shape[0], by1 + pad)
        rgb[ry0:ry1, rx0:rx1] = paper.astype(np.uint8)

        result = Image.fromarray(rgb)
        tmp = out.with_name(out.name + ".tmp")
        try:
            _save(result, tmp, original, src.suffix)
            os.replace(tmp, out)
        finally:
            tmp.unlink(missing_ok=True)

    return CleanReport(
        input_path=str(src),
        output_path=str(out),
        kind="image",
        watermarks_removed=1,
        warnings=[f"匹配度 {score:.2f}"] if score < 0.75 else [],
    )
