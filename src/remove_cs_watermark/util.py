"""Small path helpers."""

from pathlib import Path


def default_output_path(input_path: Path, outdir: Path | None = None, suffix: str = "_无水印") -> Path:
    stem = input_path.stem
    if stem.endswith("_有水印"):
        stem = stem[: -len("_有水印")]
    name = f"{stem}{suffix}{input_path.suffix}"
    return (outdir / name) if outdir else input_path.with_name(name)


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    for i in range(1, 1000):
        candidate = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not candidate.exists():
            return candidate
    raise FileExistsError(f"找不到可用文件名: {path}")
