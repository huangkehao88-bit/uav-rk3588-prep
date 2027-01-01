# -*- coding: utf-8 -*-
"""只截指定窗口的截图工具（不截整个桌面）。

用法：
    python shot_window.py <标题关键字> <输出名> [--pad 0]

例：
    python shot_window.py "WSL2 环境验证" env_proof
    python shot_window.py "rqt_image_view" detect_ok

流程：按标题关键字找可见窗口 → 取窗口矩形 → 只截这块 → 缩到 1400 宽存 JPEG。
窗口被遮挡时会先尝试置前，避免截到别的东西。
"""
import ctypes
import ctypes.wintypes as wt
import sys
from pathlib import Path

from PIL import ImageGrab

OUT = Path(r"D:\Projects\uav-rk3588-prep\docs\assets")
OUT.mkdir(parents=True, exist_ok=True)

user32 = ctypes.windll.user32
user32.SetProcessDPIAware()


def find_windows(keyword: str):
    """返回 [(hwnd, title)]，标题包含 keyword 的可见窗口。"""
    hits = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n == 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        title = buf.value
        if keyword.lower() in title.lower():
            rect = wt.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            w, h = rect.right - rect.left, rect.bottom - rect.top
            if w > 100 and h > 100:
                hits.append((hwnd, title, rect))
        return True

    user32.EnumWindows(cb, 0)
    return hits


def bring_to_front(hwnd):
    """尽量把窗口提到前台，失败不致命。"""
    try:
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
    except Exception:
        pass


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)

    keyword, name = sys.argv[1], sys.argv[2]
    pad = 0
    if "--pad" in sys.argv:
        pad = int(sys.argv[sys.argv.index("--pad") + 1])

    hits = find_windows(keyword)
    if not hits:
        print(f"没找到标题含「{keyword}」的可见窗口。当前可见窗口：")
        for hwnd, title, _ in find_windows("")[:20]:
            print("   ", title)
        sys.exit(2)

    hwnd, title, rect = hits[0]
    print(f"目标窗口: {title}")

    bring_to_front(hwnd)
    import time

    time.sleep(0.6)

    # 重新取一次矩形（置前后可能变化）
    rect = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))

    left = max(0, rect.left - pad)
    top = max(0, rect.top - pad)
    right = rect.right + pad
    bottom = rect.bottom + pad

    im = ImageGrab.grab(bbox=(left, top, right, bottom))
    png = OUT / f"{name}.png"
    im.save(png)
    print(f"原图 {png}  {im.width}x{im.height}  {png.stat().st_size/1024/1024:.2f} MB")

    w = min(1400, im.width)
    h = max(1, int(im.height * w / im.width))
    jpg = OUT / f"{name}.jpg"
    im.resize((w, h)).convert("RGB").save(jpg, quality=85, optimize=True)
    print(f"缩略 {jpg}  {w}x{h}  {jpg.stat().st_size/1024/1024:.2f} MB")


if __name__ == "__main__":
    main()
