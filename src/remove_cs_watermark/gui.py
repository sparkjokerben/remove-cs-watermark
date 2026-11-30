"""Tkinter drag-and-drop GUI used by the Windows desktop build."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from .image_cleaner import clean_image
from .pdf_cleaner import clean_pdf
from .util import default_output_path, unique_path

SUPPORTED = {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}


def _files(paths: list[str]) -> list[Path]:
    found = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            found.extend(
                p for p in sorted(path.iterdir()) if p.is_file() and p.suffix.lower() in SUPPORTED
            )
        elif path.is_file() and path.suffix.lower() in SUPPORTED:
            found.append(path)
    unique = []
    seen = set()
    for path in found:
        key = str(path.resolve())
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def _open_folder(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def _self_test() -> int:
    from PIL import Image, ImageDraw
    import numpy as np

    from .image_cleaner import _get_template

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        src = tmp / "sample.png"
        out = tmp / "sample_clean.png"
        img = Image.new("RGB", (1200, 1600), "white")
        draw = ImageDraw.Draw(img)
        for i in range(12):
            y = 120 + i * 95
            draw.rectangle([80, y, 1120, y + 40], outline="black", width=2)
        banner = _get_template().convert("RGB").resize((300, 86))
        img.paste(banner, (850, 1474))
        img.save(src)

        report = clean_image(src, out)
        if report.watermarks_removed != 1 or not out.is_file():
            return 1
        arr = np.asarray(Image.open(out).convert("RGB"))
        if int(arr[1470:1560, 850:1150].min()) < 250:
            return 1
    return 0


def _run_gui(initial_paths: list[str], auto_close_ms: int | None = None) -> None:
    import queue
    import tkinter as tk
    import tkinter.font as tkfont
    from tkinter import filedialog, messagebox, ttk

    from tkinterdnd2 import DND_FILES, TkinterDnD

    if sys.platform == "win32":
        try:
            from ctypes import windll

            windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

    root = TkinterDnD.Tk()
    root.title("扫描全能王水印去除")
    root.geometry("780x640")
    root.minsize(640, 520)

    files: list[Path] = []
    outdir: list[Path | None] = [None]
    out_folders: list[Path | None] = [None]

    frame = ttk.Frame(root, padding=14)
    frame.pack(fill="both", expand=True)

    title_font = tkfont.nametofont("TkDefaultFont").copy()
    title_font.configure(size=16, weight="bold")
    ttk.Label(frame, text="扫描全能王水印去除", font=title_font).pack(anchor="w")
    ttk.Label(
        frame,
        text="把 PDF / 图片拖到下面，或点击“添加文件”。原文件不会被修改。",
    ).pack(anchor="w", pady=(2, 10))

    list_frame = ttk.Frame(frame)
    list_frame.pack(fill="both", expand=True)
    listbox = tk.Listbox(list_frame, height=8, selectmode="extended", activestyle="none")
    listbox.pack(side="left", fill="both", expand=True)
    scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=listbox.yview)
    scrollbar.pack(side="right", fill="y")
    listbox.configure(yscrollcommand=scrollbar.set)

    def add_paths(paths):
        for path in _files(paths):
            key = str(path.resolve())
            if all(str(existing.resolve()) != key for existing in files):
                files.append(path)
                listbox.insert("end", str(path))

    def on_drop(event):
        add_paths(list(root.tk.splitlist(event.data)))

    for widget in (listbox, list_frame):
        widget.drop_target_register(DND_FILES)
        widget.dnd_bind("<<Drop>>", on_drop)

    buttons = ttk.Frame(frame)
    buttons.pack(fill="x", pady=(10, 4))
    add_btn = ttk.Button(
        buttons,
        text="添加文件",
        command=lambda: add_paths(
            list(
                filedialog.askopenfilenames(
                    title="选择 PDF 或图片",
                    filetypes=[
                        ("支持的文件", "*.pdf *.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff"),
                        ("所有文件", "*.*"),
                    ],
                )
            )
        ),
    )
    add_btn.pack(side="left")
    clear_btn = ttk.Button(buttons, text="清空", command=lambda: (files.clear(), listbox.delete(0, "end")))
    clear_btn.pack(side="left", padx=(8, 0))

    out_label = ttk.Label(frame, text="输出位置：原文件所在目录")
    out_label.pack(anchor="w", pady=(6, 0))

    def choose_outdir():
        path = filedialog.askdirectory(title="选择输出目录")
        if path:
            outdir[0] = Path(path)
            out_label.configure(text=f"输出位置：{path}")

    def reset_outdir():
        outdir[0] = None
        out_label.configure(text="输出位置：原文件所在目录")

    out_btn = ttk.Button(buttons, text="输出目录…", command=choose_outdir)
    out_btn.pack(side="left", padx=(24, 0))
    reset_btn = ttk.Button(buttons, text="默认位置", command=reset_outdir)
    reset_btn.pack(side="left", padx=(8, 0))

    start_btn = ttk.Button(frame, text="开始处理")
    start_btn.pack(fill="x", pady=(10, 6), ipady=4)
    reveal_btn = ttk.Button(
        frame, text="打开输出文件夹", state="disabled", command=lambda: out_folders[0] and _open_folder(out_folders[0])
    )
    reveal_btn.pack(anchor="e", pady=(0, 6))

    log = tk.Text(frame, height=10, state="disabled", wrap="word")
    log.pack(fill="both", expand=True)

    def log_line(text):
        log.configure(state="normal")
        log.insert("end", text + "\n")
        log.see("end")
        log.configure(state="disabled")

    def worker(paths, target, q):
        processed = skipped = failed = 0
        last_folder = None
        for path in paths:
            try:
                out = unique_path(default_output_path(path, target))
                report = (
                    clean_pdf(path, out)
                    if path.suffix.lower() == ".pdf"
                    else clean_image(path, out)
                )
                if report.output_path:
                    processed += 1
                    last_folder = Path(report.output_path).parent
                    q.put(f"✓ {path.name} → {Path(report.output_path).name}")
                else:
                    skipped += 1
                    reason = "；".join(report.warnings) or "未检测到水印"
                    q.put(f"- {path.name}：跳过（{reason}）")
            except Exception as exc:
                failed += 1
                q.put(f"✗ {path.name}：{exc}")
        q.put(("done", processed, skipped, failed, last_folder))

    def poll(q):
        while True:
            try:
                item = q.get_nowait()
            except queue.Empty:
                break
            if isinstance(item, tuple):
                _, processed, skipped, failed, last_folder = item
                out_folders[0] = last_folder
                start_btn.configure(state="normal")
                add_btn.configure(state="normal")
                reveal_btn.configure(state="normal" if last_folder else "disabled")
                messagebox.showinfo(
                    "完成", f"处理 {processed} 个，跳过 {skipped} 个，失败 {failed} 个"
                )
                return
            log_line(item)
        root.after(80, lambda: poll(q))

    def start():
        if not files:
            messagebox.showinfo("提示", "请先添加 PDF 或图片")
            return
        start_btn.configure(state="disabled")
        add_btn.configure(state="disabled")
        log.configure(state="normal")
        log.delete("1.0", "end")
        log.configure(state="disabled")
        q = queue.Queue()
        threading.Thread(target=worker, args=(list(files), outdir[0], q), daemon=True).start()
        root.after(80, lambda: poll(q))

    start_btn.configure(command=start)

    if initial_paths:
        add_paths(initial_paths)
        root.after(300, start)
    if auto_close_ms is not None:
        root.after(auto_close_ms, root.destroy)
    root.mainloop()


def _gui_smoke_test() -> int:
    try:
        _run_gui([], auto_close_ms=400)
        return 0
    except Exception:
        return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--gui-smoke-test", action="store_true")
    parser.add_argument("paths", nargs="*")
    args = parser.parse_args(argv)
    if args.self_test:
        return _self_test()
    if args.gui_smoke_test:
        return _gui_smoke_test()
    _run_gui(args.paths)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
