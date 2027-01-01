# -*- coding: utf-8 -*-
"""截取当前 Windows 桌面全屏，输出 PNG 原图 + 1400 宽 JPEG 缩略。

PowerShell 的 CopyFromScreen 写法会被杀软误判，改用 PIL ImageGrab。
"""
import sys
from pathlib import Path

from PIL import ImageGrab

OUT = Path(r"D:\Projects\uav-rk3588-prep\docs\assets")
OUT.mkdir(parents=True, exist_ok=True)

name = sys.argv[1] if len(sys.argv) > 1 else "screenshot"

im = ImageGrab.grab()
png = OUT / f"{name}.png"
im.save(png)
print(f"原图 {png}  {im.width}x{im.height}  {png.stat().st_size / 1024 / 1024:.2f} MB")

w = 1400
h = max(1, int(im.height * w / im.width))
jpg = OUT / f"{name}.jpg"
im.resize((w, h)).convert("RGB").save(jpg, quality=82, optimize=True)
print(f"缩略 {jpg}  {w}x{h}  {jpg.stat().st_size / 1024 / 1024:.2f} MB")
