"""训练日志实时查看窗口（tkinter 自绘，避开 PowerShell 代码页乱码）。

用法：
    python tools/watch_train.py                       # 默认看 runs/train_full_b12.log
    python tools/watch_train.py path\to\other.log

设计要点：
- 日志里 tqdm 用 \\r 重写同一行，按 \\r 和 \\n 都切分，否则会挤成一坨。
- 超过 16 行自动裁掉顶部，窗口不滚动堆积。
- 只读文件，不锁文件，训练进程照常写。
"""
import os
import re
import sys
import tkinter as tk

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, "runs", "train_full_b12.log")

KEEP = 16

# tqdm 在进度条末尾写 \x1b[K 清行，直接显示会变成 ▯K
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def split_lines(text):
    text = ANSI_RE.sub("", text)
    return [p.rstrip() for p in text.replace("\r", "\n").split("\n") if p.strip()]


class Viewer:
    def __init__(self, root, path):
        self.root = root
        self.path = path
        self.pos = 0
        root.title("UAV 训练进度")
        root.geometry("1180x520")
        root.configure(bg="#1e1e1e")
        root.attributes("-topmost", True)   # 置顶：截图时不会被其他窗口盖住

        self.txt = tk.Text(
            root, bg="#1e1e1e", fg="#d4d4d4", insertbackground="#d4d4d4",
            font=("Consolas", 10), wrap="none", bd=0, padx=10, pady=8,
        )
        self.txt.pack(fill="both", expand=True)
        self.txt.tag_configure("dim", foreground="#6a9955")
        self.reload()
        self.poll()

    def reload(self):
        try:
            with open(self.path, "r", encoding="utf-8", errors="replace") as f:
                parts = split_lines(f.read())
            self.txt.delete("1.0", "end")
            self.txt.insert("end", "\n".join(parts[-KEEP:]))
            self.txt.see("end")
            self.pos = os.path.getsize(self.path)
        except FileNotFoundError:
            self.txt.insert("end", "日志还没生成：" + self.path)

    def poll(self):
        try:
            size = os.path.getsize(self.path)
            if size < self.pos:
                self.reload()
            elif size > self.pos:
                with open(self.path, "r", encoding="utf-8", errors="replace") as f:
                    f.seek(self.pos)
                    chunk = f.read()
                    self.pos = f.tell()
                parts = split_lines(chunk)
                if parts:
                    self.txt.insert("end", "\n" + "\n".join(parts))
                    all_lines = self.txt.get("1.0", "end").split("\n")
                    if len(all_lines) > KEEP + 6:
                        self.txt.delete("1.0", f"{len(all_lines) - (KEEP + 6)}.0")
                    self.txt.see("end")
        except Exception:
            pass
        self.root.after(600, self.poll)


if __name__ == "__main__":
    if not os.path.exists(LOG):
        print("找不到日志：" + LOG)
        sys.exit(1)
    r = tk.Tk()
    Viewer(r, LOG)
    r.mainloop()
