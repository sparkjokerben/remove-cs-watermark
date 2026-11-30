"""Command line interface."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .image_cleaner import IMAGE_SUFFIXES, clean_image
from .pdf_cleaner import clean_pdf
from .util import default_output_path, unique_path

SUPPORTED = IMAGE_SUFFIXES | {".pdf"}


def _expand(paths: list[str]) -> tuple[list[Path], list[tuple[str, str]]]:
    files: list[Path] = []
    errors: list[tuple[str, str]] = []
    seen: set[str] = set()
    for raw in paths:
        path = Path(raw).expanduser()
        if path.is_dir():
            candidates = sorted(child for child in path.iterdir() if child.is_file())
            for child in candidates:
                if child.suffix.lower() not in SUPPORTED:
                    continue
                key = str(child.resolve())
                if key not in seen:
                    seen.add(key)
                    files.append(child)
        elif path.is_file():
            if path.suffix.lower() not in SUPPORTED:
                errors.append((str(path), "不支持的文件类型"))
                continue
            key = str(path.resolve())
            if key not in seen:
                seen.add(key)
                files.append(path)
        else:
            errors.append((str(path), "文件不存在"))
    return files, errors


def _target(path: Path, outdir: Path | None, suffix: str, overwrite: bool) -> Path:
    out = default_output_path(path, outdir, suffix)
    return out if overwrite else unique_path(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="remove-cs-watermark",
        description="去除扫描全能王（CamScanner）免费版水印",
    )
    parser.add_argument("paths", nargs="+", help="PDF/图片文件或目录")
    parser.add_argument("-o", "--outdir", type=Path, help="输出目录")
    parser.add_argument("--suffix", default="_无水印", help="输出文件名后缀")
    parser.add_argument("--overwrite", action="store_true", help="覆盖已存在的输出文件")
    parser.add_argument("--no-crop", action="store_true", help="PDF 保留水印页边，不裁剪")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    args = parser.parse_args(argv)

    outdir = args.outdir.expanduser() if args.outdir else None
    if outdir:
        outdir.mkdir(parents=True, exist_ok=True)

    files, errors = _expand(args.paths)
    reports = []
    failures = list(errors)
    for path in files:
        try:
            out = _target(path, outdir, args.suffix, args.overwrite)
            if path.suffix.lower() == ".pdf":
                report = clean_pdf(path, out, crop=not args.no_crop, overwrite=args.overwrite)
            else:
                report = clean_image(path, out, overwrite=args.overwrite)
            reports.append(report)
        except Exception as exc:
            failures.append((str(path), str(exc)))

    if args.json:
        payload = {
            "results": [
                {
                    "input": report.input_path,
                    "output": report.output_path,
                    "kind": report.kind,
                    "pages": report.pages,
                    "watermarks_removed": report.watermarks_removed,
                    "annotations_removed": report.annotations_removed,
                    "cropped": report.cropped,
                    "warnings": report.warnings,
                }
                for report in reports
            ],
            "errors": [{"input": path, "error": error} for path, error in failures],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for report in reports:
            if report.output_path:
                extra = f"，{report.watermarks_removed} 处水印"
                if report.annotations_removed:
                    extra += f"，{report.annotations_removed} 个链接"
                if report.cropped:
                    extra += "，已裁页边"
                print(f"✓ {report.input_path} → {report.output_path}（{report.pages} 页{extra}）")
                for warning in report.warnings:
                    print(f"  ! {warning}")
            else:
                reason = "；".join(report.warnings) if report.warnings else "未检测到水印"
                print(f"- {report.input_path}：跳过（{reason}）")
        for path, error in failures:
            print(f"✗ {path}：{error}", file=sys.stderr)
        done = sum(1 for report in reports if report.output_path)
        print(f"完成：处理 {done} 个，跳过 {len(reports) - done} 个，失败 {len(failures)} 个")

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
