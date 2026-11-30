# remove-cs-watermark

A small CLI to remove the CamScanner (扫描全能王) free-tier watermark from your own scanned PDFs and images.

[![tests](https://github.com/sparkjokerben/remove-cs-watermark/actions/workflows/tests.yml/badge.svg)](https://github.com/sparkjokerben/remove-cs-watermark/actions/workflows/tests.yml)

## 用法

```bash
uv run remove-cs-watermark 文件或目录...
```

默认在同目录生成 `原名_无水印.扩展名`，原文件不动。需要 Python 3.12+ 和 [uv](https://docs.astral.sh/uv/)。

- PDF：删除水印图片/浅灰色水印文字和二维码链接；默认裁掉为水印添加的页边（`--no-crop` 保留）。
- 图片：用内置模板匹配底部二维码横幅，仅在横幅位于空白页边时移除；找不到则跳过。
- 支持 PDF、JPG、PNG、WebP、BMP、TIFF。
- 选项：`-o 输出目录`、`--suffix`、`--overwrite`、`--json`。

## 限制

- PDF 只处理独立叠加的水印对象，不修复已经烧进扫描图片里的水印。
- 图片只支持与内置模板一致的底部横幅，且水印周围必须是空白页边。
- 页边的签名、印章等未确认图片会保留；此时不会自动裁剪页边。

## 开发

```bash
uv sync
uv run python -m unittest discover -s tests -v
```

`references/` 用于放置本地测试样本，该目录不会提交。若其中存在 `*_有水印.pdf` 及其无水印版本，相关测试会自动启用。

## 免责声明

仅用于处理你有权修改的文档。本项目与扫描全能王 / INTSIG 无关；内置模板仅用于定位用户自己文档中的水印。

Use only on documents you have the right to modify. This project is not affiliated with INTSIG.

## License

AGPL-3.0-or-later，因为项目依赖 AGPL-3.0 的 PyMuPDF。
