"""Remove CamScanner watermark objects from PDFs."""

from __future__ import annotations

import os
import re
from collections import defaultdict
from pathlib import Path

import pymupdf

from .report import CleanReport
from .util import default_output_path, unique_path

WATERMARK_TEXT = (
    "扫描全能王",
    "CamScanner",
    "camscanner",
    "扫描生成",
    "3亿人都在用",
    "全球领先的智能文档处理",
)

_WS = b"\x00\t\n\x0c\r "
_DELIM = b"()<>[]{}/%"


class _CannotEdit(Exception):
    pass


def _area(rect: pymupdf.Rect) -> float:
    return max(0.0, rect.width) * max(0.0, rect.height)


def _overlap(a: pymupdf.Rect, b: pymupdf.Rect) -> float:
    x0 = max(a.x0, b.x0)
    y0 = max(a.y0, b.y0)
    x1 = min(a.x1, b.x1)
    y1 = min(a.y1, b.y1)
    return max(0.0, x1 - x0) * max(0.0, y1 - y0)


def _iter_tokens(data: bytes):
    """Yield PDF content-stream tokens as (kind, value, start, end)."""
    i, n = 0, len(data)
    while i < n:
        c = data[i]
        if c in _WS:
            i += 1
            continue
        if c == 0x25:  # %
            j = data.find(b"\n", i)
            i = n if j < 0 else j + 1
            continue
        if c == 0x2F:  # /
            j = i + 1
            while j < n and data[j] not in _WS and data[j] not in _DELIM:
                j += 1
            yield "name", data[i:j], i, j
            i = j
            continue
        if c == 0x28:  # (
            j, depth = i + 1, 1
            while j < n and depth:
                ch = data[j]
                if ch == 0x5C:
                    j += 2
                    continue
                if ch == 0x28:
                    depth += 1
                elif ch == 0x29:
                    depth -= 1
                j += 1
            yield "string", data[i:j], i, j
            i = j
            continue
        if c == 0x3C:  # <
            if data[i:i + 2] == b"<<":
                yield "punct", b"<<", i, i + 2
                i += 2
                continue
            j = data.find(b">", i)
            j = n if j < 0 else j + 1
            yield "string", data[i:j], i, j
            i = j
            continue
        if c in b"[]{}":
            yield "punct", data[i:i + 1], i, i + 1
            i += 1
            continue
        if c == 0x3E and data[i:i + 2] == b">>":
            yield "punct", b">>", i, i + 2
            i += 2
            continue
        if c == 0x49 and data[i:i + 2] == b"BI" and (i + 2 >= n or data[i + 2] in _WS or data[i + 2] in _DELIM):
            raise _CannotEdit("inline image")
        if c in b"0123456789+-.":
            j = i + 1
            while j < n and data[j] not in _WS and data[j] not in _DELIM:
                j += 1
            yield "number", data[i:j], i, j
            i = j
            continue
        j = i
        while j < n and data[j] not in _WS and data[j] not in _DELIM:
            j += 1
        if j == i:
            i += 1
            continue
        yield "op", data[i:j], i, j
        i = j


def _remove_draws(data: bytes, names: set[bytes]) -> tuple[bytes, int]:
    try:
        tokens = list(_iter_tokens(data))
    except _CannotEdit:
        return data, 0
    spans = []
    for k in range(len(tokens) - 1):
        kind, value, start, _ = tokens[k]
        if kind != "name" or value[1:] not in names:
            continue
        kind2, value2, _, end2 = tokens[k + 1]
        if kind2 == "op" and value2 == b"Do":
            spans.append((start, end2))
    if not spans:
        return data, 0
    out = bytearray(data)
    for start, end in reversed(spans):
        del out[start:end]
    return bytes(out), len(spans)


def _xobject_map(doc: pymupdf.Document, page: pymupdf.Page) -> dict[str, int]:
    xref = page.xref
    for _ in range(16):
        kind, value = doc.xref_get_key(xref, "Resources/XObject")
        if kind == "dict":
            text = value
        elif kind == "xref":
            text = doc.xref_object(int(value.split()[0]))
        else:
            text = None
        if text:
            return {
                match.group(1): int(match.group(2))
                for match in re.finditer(r"/([^\s/<>\[\]()]+)\s+(\d+)\s+0\s+R", text)
            }
        kind, value = doc.xref_get_key(xref, "Parent")
        if kind != "xref":
            break
        xref = int(value.split()[0])
    return {}


def _image_boxes(page: pymupdf.Page) -> list[tuple[int, pymupdf.Rect]]:
    try:
        infos = page.get_image_info(xrefs=True)
    except Exception:
        return []
    boxes = []
    for info in infos:
        xref = info.get("xref", 0)
        if not xref:
            continue
        rect = pymupdf.Rect(info["bbox"]) & page.rect
        if _area(rect) > 0:
            boxes.append((xref, rect))
    return boxes


def _find_watermark_images(
    page: pymupdf.Page, boxes: list[tuple[int, pymupdf.Rect]]
) -> tuple[list[tuple[int, pymupdf.Rect]], pymupdf.Rect | None]:
    if not boxes:
        return [], None
    page_area = _area(page.rect)
    ordered = sorted(boxes, key=lambda item: _area(item[1]), reverse=True)
    content = [item for item in ordered if _area(item[1]) >= 0.15 * page_area]
    if not content:
        content = [ordered[0]]
    content_xrefs = {xref for xref, _ in content}
    main = pymupdf.Rect(content[0][1])
    for _, rect in content[1:]:
        main |= rect

    found = []
    seen = set()
    for xref, rect in ordered:
        if xref in content_xrefs or xref in seen:
            continue
        overlap = sum(_overlap(rect, content_rect) for _, content_rect in content)
        outside = 1.0 - overlap / _area(rect)
        aspect = rect.width / rect.height if rect.height else 0.0
        banner_like = (
            2.0 <= aspect <= 6.0
            and rect.width <= 0.5 * page.rect.width
            and rect.height <= 0.15 * page.rect.height
        )
        near_bottom = rect.y1 >= page.rect.y0 + 0.75 * page.rect.height
        if outside >= 0.8 or (banner_like and near_bottom):
            found.append((xref, rect))
            seen.add(xref)
    return found, main


def _remove_text_watermarks(page: pymupdf.Page) -> tuple[int, list[pymupdf.Rect]]:
    spans = []
    try:
        blocks = page.get_text("dict").get("blocks", [])
    except Exception:
        return 0, []
    for block in blocks:
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                text = span.get("text", "")
                color = int(span.get("color", 0))
                rgb = ((color >> 16) & 255, (color >> 8) & 255, color & 255)
                light = 0.45 <= sum(rgb) / (3 * 255) <= 0.97
                if (
                    text
                    and span.get("size", 0) <= 40
                    and light
                    and any(keyword in text for keyword in WATERMARK_TEXT)
                ):
                    spans.append(pymupdf.Rect(span["bbox"]))
    if not spans:
        return 0, []
    for rect in spans:
        page.add_redact_annot(rect, fill=False)
    page.apply_redactions(
        images=pymupdf.PDF_REDACT_IMAGE_NONE,
        graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
        text=pymupdf.PDF_REDACT_TEXT_REMOVE,
    )
    return len(spans), spans


def _remove_watermark_links(page: pymupdf.Page, rects: list[pymupdf.Rect]) -> int:
    removed = 0
    for link in page.get_links():
        link_rect = pymupdf.Rect(link["from"])
        link_area = _area(link_rect)
        if not link_area:
            continue
        covered = max((_overlap(link_rect, rect) for rect in rects), default=0.0) / link_area
        if covered >= 0.8:
            page.delete_link(link)
            removed += 1
    return removed


def _shared_xrefs(page_data: list) -> set[int]:
    positions: dict[int, list[tuple[float, float, float, float]]] = defaultdict(list)
    for page, _, candidates, _, _ in page_data:
        width, height = page.rect.width, page.rect.height
        for xref, rect in candidates:
            positions[xref].append(
                (rect.x0 / width, rect.y0 / height, rect.width / width, rect.height / height)
            )
    shared = set()
    for xref, norms in positions.items():
        if len(norms) < 2:
            continue
        base = norms[0]
        if all(max(abs(a - b) for a, b in zip(base, norm)) <= 0.02 for norm in norms[1:]):
            shared.add(xref)
    return shared


def _confirmed_candidates(
    page: pymupdf.Page,
    candidates: list[tuple[int, pymupdf.Rect]],
    links: list[pymupdf.Rect],
    shared: set[int],
) -> list[tuple[int, pymupdf.Rect]]:
    confirmed = []
    for xref, rect in candidates:
        linked = any(_overlap(rect, link) >= 0.5 * _area(rect) for link in links)
        aspect = rect.width / rect.height if rect.height else 0.0
        banner_like = (
            2.0 <= aspect <= 6.0
            and rect.width <= 0.5 * page.rect.width
            and rect.height <= 0.15 * page.rect.height
        )
        if linked or (xref in shared and banner_like):
            confirmed.append((xref, rect))
    return confirmed


def _can_crop(
    page: pymupdf.Page,
    main: pymupdf.Rect,
    boxes: list[tuple[int, pymupdf.Rect]],
    confirmed_xrefs: set[int],
) -> bool:
    if page.rotation != 0:
        return False
    cb, mb = page.cropbox, page.mediabox
    if max(abs(cb.x0 - mb.x0), abs(cb.y0 - mb.y0), abs(cb.x1 - mb.x1), abs(cb.y1 - mb.y1)) > 0.01:
        return False
    if abs(mb.x0) > 0.01 or abs(mb.y0) > 0.01:
        return False
    page_rect = page.rect
    if main.contains(page_rect):
        return False
    if _overlap(main, page_rect) / _area(page_rect) < 0.7:
        return False
    if main.height < 0.85 * page_rect.height:
        return False
    for xref, rect in boxes:
        if xref not in confirmed_xrefs and not main.contains(rect):
            return False
    for block in page.get_text("dict").get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                if span.get("text", "").strip() and not main.contains(pymupdf.Rect(span["bbox"])):
                    return False
    try:
        for drawing in page.get_drawings():
            if not main.contains(drawing["rect"]):
                return False
    except Exception:
        return False
    for link in page.get_links():
        if not main.contains(pymupdf.Rect(link["from"])):
            return False
    for annot in page.annots() or []:
        if not main.contains(annot.rect):
            return False
    return True


def clean_pdf(
    input_path: str | Path,
    output_path: str | Path | None = None,
    *,
    crop: bool = True,
    overwrite: bool = False,
) -> CleanReport:
    src = Path(input_path).expanduser()
    if not src.is_file():
        raise FileNotFoundError(f"文件不存在: {src}")
    if src.suffix.lower() != ".pdf":
        raise ValueError(f"不是 PDF 文件: {src}")

    if output_path is None:
        out = unique_path(default_output_path(src))
    else:
        out = Path(output_path).expanduser()
        if out.resolve() == src.resolve():
            raise ValueError("输出路径不能与输入相同")
        if out.exists() and not overwrite:
            raise FileExistsError(f"输出文件已存在: {out}")
        out.parent.mkdir(parents=True, exist_ok=True)

    doc = pymupdf.open(str(src))
    try:
        if doc.needs_pass:
            raise ValueError(f"PDF 已加密，无法处理: {src}")
        pages = doc.page_count
        watermarks = 0
        links = 0
        cropped = False
        edited_streams: set[int] = set()

        page_data = []
        for page in doc:
            boxes = _image_boxes(page)
            candidates, main = _find_watermark_images(page, boxes)
            link_rects = [pymupdf.Rect(link["from"]) for link in page.get_links()]
            page_data.append((page, boxes, candidates, main, link_rects))
        shared = _shared_xrefs(page_data)
        skipped_margin = 0
        warnings: list[str] = []

        for page, boxes, candidates, main, link_rects in page_data:
            confirmed = _confirmed_candidates(page, candidates, link_rects, shared)
            skipped_margin += len(candidates) - len(confirmed)
            confirmed_xrefs = {xref for xref, _ in confirmed}
            candidate_rects = [rect for _, rect in confirmed]

            if confirmed:
                name_map = _xobject_map(doc, page)
                names = {
                    name.encode("latin-1", "ignore")
                    for name, xref in name_map.items()
                    if xref in confirmed_xrefs
                }
                removed_draws = 0
                for stream_xref in page.get_contents():
                    if stream_xref in edited_streams:
                        continue
                    data = doc.xref_stream(stream_xref)
                    new_data, count = _remove_draws(data, names)
                    if count:
                        doc.update_stream(stream_xref, new_data)
                        edited_streams.add(stream_xref)
                        removed_draws += count
                if removed_draws == 0:
                    for xref in confirmed_xrefs:
                        try:
                            page.delete_image(xref)
                            removed_draws += 1
                        except Exception:
                            pass
                watermarks += removed_draws

            text_count, text_rects = _remove_text_watermarks(page)
            if text_count:
                watermarks += text_count
                candidate_rects.extend(text_rects)

            if candidate_rects:
                links += _remove_watermark_links(page, candidate_rects)

            if crop and main is not None and candidate_rects and _can_crop(page, main, boxes, confirmed_xrefs):
                page.set_cropbox(main)
                cropped = True

        if skipped_margin:
            warnings.append(f"保留了 {skipped_margin} 个未确认的页边图片")

        if watermarks == 0 and links == 0:
            return CleanReport(
                input_path=str(src),
                output_path="",
                kind="pdf",
                pages=pages,
                warnings=["未检测到水印"] + warnings,
            )

        tmp = out.with_name(out.name + ".tmp")
        try:
            doc.save(str(tmp), garbage=3, deflate=True)
            os.replace(tmp, out)
        finally:
            tmp.unlink(missing_ok=True)

        return CleanReport(
            input_path=str(src),
            output_path=str(out),
            kind="pdf",
            pages=pages,
            watermarks_removed=watermarks,
            annotations_removed=links,
            cropped=cropped,
            warnings=warnings,
        )
    finally:
        doc.close()
