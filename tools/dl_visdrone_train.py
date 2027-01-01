#!/usr/bin/env python3
"""
VisDrone2019-DET-train 多线程分段下载器

背景：GitHub release 直连只有 12 KB/s，gh-proxy.com 单线程 140-330 KB/s，
但该源支持 Range，可以分 8 段并行拉，实测能到 1 MB/s 以上。

特性：
- 8 段并行，每段独立临时文件，支持断点续传（重跑只补没下完的部分）
- 每 5 秒打印总进度与瞬时速度
- 全部完成后按顺序合并成 zip 并校验大小

用法：
    python dl_visdrone_train.py
    python dl_visdrone_train.py --threads 12
"""
import argparse
import os
import sys
import threading
import time
import urllib.request

URL = ("https://gh-proxy.com/https://github.com/ultralytics/assets/"
       "releases/download/v0.0.0/VisDrone2019-DET-train.zip")
TOTAL = 1549875511          # 从 Content-Length 读到，写死避免每次再探测
OUT_DIR = r"D:\datasets"
PART_DIR = os.path.join(OUT_DIR, "_visdrone_parts")
FINAL = os.path.join(OUT_DIR, "VisDrone2019-DET-train.zip")

_lock = threading.Lock()
_done_bytes = [0] * 64      # 每段已下字节，给进度用


def fmt(n):
    return f"{n / 1024 / 1024:.1f} MB"


def download_part(idx, start, end, retries=5):
    """下载 [start, end] 区间；end 是包含的（curl 风格），这里用不含。"""
    part_path = os.path.join(PART_DIR, f"part_{idx:02d}")
    expect = end - start
    for attempt in range(1, retries + 1):
        have = os.path.getsize(part_path) if os.path.exists(part_path) else 0
        if have >= expect:
            with _lock:
                _done_bytes[idx] = have
            return True
        if have > 0:
            # 断点续传：从已有长度接着拉
            req_from = start + have
        else:
            req_from = start
        req = urllib.request.Request(
            URL, headers={"Range": f"bytes={req_from}-{end - 1}", "User-Agent": "curl/8"}
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                if r.status not in (200, 206):
                    raise RuntimeError(f"HTTP {r.status}")
                mode = "ab" if have > 0 else "wb"
                with open(part_path, mode) as f:
                    while True:
                        chunk = r.read(262144)
                        if not chunk:
                            break
                        f.write(chunk)
                        have += len(chunk)
                        with _lock:
                            _done_bytes[idx] = have
        except Exception as e:
            print(f"  [段{idx}] 第 {attempt} 次中断: {e}，2 秒后重试", flush=True)
            time.sleep(2)
            continue
        if os.path.getsize(part_path) >= expect:
            with _lock:
                _done_bytes[idx] = os.path.getsize(part_path)
            return True
    print(f"  [段{idx}] 重试 {retries} 次仍未完成，剩余 {fmt(expect - os.path.getsize(part_path) if os.path.exists(part_path) else expect)}", flush=True)
    return False


def progress(threads_n, stop_evt):
    t0 = time.time()
    last = 0
    while not stop_evt.is_set():
        time.sleep(5)
        with _lock:
            cur = sum(_done_bytes[:threads_n])
        el = time.time() - t0
        spd = (cur - last) / 5 / 1024 if el > 5 else cur / max(el, 0.1) / 1024
        last = cur
        pct = cur / TOTAL * 100
        eta = (TOTAL - cur) / max(spd * 1024, 1) / 60
        print(f"  {pct:5.1f}%  {fmt(cur)} / {fmt(TOTAL)}  {spd:6.0f} KB/s  剩 {eta:4.1f} 分钟", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--threads", type=int, default=8)
    args = ap.parse_args()
    n = args.threads

    os.makedirs(PART_DIR, exist_ok=True)
    seg = TOTAL // n

    print(f"目标: {FINAL}")
    print(f"大小: {fmt(TOTAL)}   分段: {n} 段 × 约 {fmt(seg)}")
    print(f"临时: {PART_DIR}")
    print()

    # 已有分段文件就是续传
    if os.path.exists(FINAL) and os.path.getsize(FINAL) == TOTAL:
        print("已经下完了，直接退出。")
        return

    stop_evt = threading.Event()
    th_prog = threading.Thread(target=progress, args=(n, stop_evt), daemon=True)
    th_prog.start()

    workers = []
    for i in range(n):
        s = i * seg
        e = TOTAL if i == n - 1 else (i + 1) * seg
        t = threading.Thread(target=download_part, args=(i, s, e), daemon=True)
        t.start()
        workers.append(t)
    for t in workers:
        t.join()
    stop_evt.set()
    time.sleep(0.2)

    # 校验每段
    bad = []
    for i in range(n):
        p = os.path.join(PART_DIR, f"part_{i:02d}")
        s = i * seg
        e = TOTAL if i == n - 1 else (i + 1) * seg
        want = e - s
        got = os.path.getsize(p) if os.path.exists(p) else 0
        if got != want:
            bad.append((i, got, want))
    if bad:
        print("\n以下分段大小不符，重跑本脚本会自动续传：")
        for i, g, w in bad:
            print(f"  段{i}: {g} / {w}")
        sys.exit(1)

    print("\n全部分段完成，开始合并 ...")
    with open(FINAL, "wb") as out:
        for i in range(n):
            p = os.path.join(PART_DIR, f"part_{i:02d}")
            with open(p, "rb") as f:
                while True:
                    b = f.read(8 * 1024 * 1024)
                    if not b:
                        break
                    out.write(b)
            print(f"  合并段{i} 完成")
    size = os.path.getsize(FINAL)
    print(f"\n完成: {FINAL}  {fmt(size)}")
    if size == TOTAL:
        print("大小校验通过，可以删临时目录：")
        print(f'  Remove-Item -LiteralPath "{PART_DIR}" -Recurse -Force')
    else:
        print(f"⚠ 大小不符：期望 {TOTAL}，实际 {size}")


if __name__ == "__main__":
    main()
