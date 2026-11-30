"""Shared result type for cleaners."""

from dataclasses import dataclass, field


@dataclass
class CleanReport:
    input_path: str
    output_path: str
    kind: str  # "pdf" | "image"
    pages: int = 1
    watermarks_removed: int = 0
    annotations_removed: int = 0
    cropped: bool = False
    warnings: list[str] = field(default_factory=list)
