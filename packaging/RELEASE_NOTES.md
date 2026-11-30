## 下载

- Windows 桌面版：`RemoveCSWatermark-Windows-x64.zip`，解压后双击 `RemoveCSWatermark.exe`；支持拖拽 PDF/图片、选择输出目录。
- Linux CLI：`remove-cs-watermark-linux-x86_64.tar.gz`，解压后 `chmod +x remove-cs-watermark`。
- macOS CLI：`remove-cs-watermark-macos-arm64.tar.gz`（Apple Silicon）或 `remove-cs-watermark-macos-x86_64.tar.gz`（Intel），解压后 `chmod +x remove-cs-watermark`。

这些二进制没有代码签名，Windows SmartScreen / macOS Gatekeeper 可能提示。macOS 若提示已损坏或被隔离，可执行：

```bash
xattr -d com.apple.quarantine remove-cs-watermark
```

仅用于处理你有权修改的文档。本项目与扫描全能王 / INTSIG 无关。
