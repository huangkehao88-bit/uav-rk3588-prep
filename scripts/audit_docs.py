#!/usr/bin/env python3
"""静态审计仓库文档：文件引用是否存在、锚点是否有效、同一指标是否出现互相矛盾的数字。

不跑任何实验，纯粹读 md + 比对文件系统。用法：
    python scripts/audit_docs.py            # 在仓库根跑
    python scripts/audit_docs.py --metrics  # 额外打印各指标的全部取值
退出码：0 = 没发现问题；1 = 有问题
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "build", "install", "log", "__pycache__"}

# 指标 -> 正则（数值 + 单位），用于发现"同一指标多个值"
METRICS = {
    "ONNX 体积": r"ONNX[^\n]{0,20}?([\d.]+)\s*MB",
    "浮点 RKNN 体积": r"(?:float|浮点)[^\n]{0,12}?RKNN[^\n]{0,12}?([\d.]+)\s*MB",
    "INT8 体积": r"INT8[^\n]{0,30}?([\d.]+)\s*MB",
    "INT8 召回": r"INT8[^\n]{0,40}?([\d.]+)\s*%",
    "浮点召回": r"(?:fp16|fp32|浮点)[^\n]{0,20}?(?:召回)[^\n]{0,10}?([\d.]+)\s*%",
    "节点单帧延迟": r"单帧[^\n]{0,10}?([\d.]+[–\-~][\d.]+)\s*ms",
    "端到端延迟": r"端到端[^\n]{0,12}?([\d.]+[–\-~][\d.]+)\s*ms",
    "量化损失": r"[−\-]([\d.]+)\s*pt",
    "巡检路径": r"([\d.]+)\s*m\s*/\s*\d+\s*点",
    "SITL 收敛": r"(\d+)\s*步",
}

FILE_REF = re.compile(r"(?<![\w/:])((?:examples|scripts|docs|ros2_ws|config|assets)/[\w./\-]+\.(?:py|sh|md|png|jpg|json|yaml|yml|onnx|rknn|pt))")
IMG_REF = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
LINK_REF = re.compile(r"(?<!!)\[[^\]]*\]\(([^)]+)\)")


def md_files() -> list[Path]:
    out = []
    for p in ROOT.rglob("*.md"):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        out.append(p)
    return sorted(out)


def exists_loose(ref: str, src: Path) -> bool:
    """引用可能相对仓库根、相对当前 md 所在目录、或相对 docs/。"""
    ref = ref.split("#")[0].strip()
    if not ref:
        return True
    cands = [ROOT / ref, src.parent / ref, ROOT / "docs" / ref]
    if ref.startswith("docs/"):
        cands.append(ROOT / ref[len("docs/"):])
    return any(c.exists() for c in cands)


def anchors(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    out = set()
    for m in re.finditer(r"^#{1,6}\s+(.+)$", text, re.M):
        t = m.group(1).strip().lower()
        t = re.sub(r"[`*_]", "", t)
        t = re.sub(r"[^\w\u4e00-\u9fff \-]", "", t)
        out.add(t.replace(" ", "-"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--metrics", action="store_true", help="打印各指标的全部取值")
    args = ap.parse_args()

    problems: list[str] = []
    files = md_files()

    # 1) 文件引用 / 图片引用
    for md in files:
        rel = md.relative_to(ROOT)
        text = md.read_text(encoding="utf-8", errors="ignore")
        for m in FILE_REF.finditer(text):
            ref = m.group(1).rstrip(".,)")
            if not exists_loose(ref, md):
                problems.append(f"[文件缺失] {rel}: {ref}")
        for m in IMG_REF.finditer(text):
            ref = m.group(1)
            if ref.startswith("http"):
                continue
            if not exists_loose(ref, md):
                problems.append(f"[图片缺失] {rel}: {ref}")

    # 2) 内部锚点
    readme = ROOT / "README.md"
    if readme.exists():
        anc = anchors(readme)
        text = readme.read_text(encoding="utf-8", errors="ignore")
        for m in LINK_REF.finditer(text):
            ref = m.group(1)
            if ref.startswith("#"):
                a = ref[1:].lower()
                if a and a not in anc and not any(a == x.replace(" ", "-") for x in anc):
                    problems.append(f"[锚点缺失] README.md: {ref}")

    # 3) 指标取值分布
    values: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for md in files:
        rel = md.relative_to(ROOT)
        text = md.read_text(encoding="utf-8", errors="ignore")
        for name, pat in METRICS.items():
            for m in re.finditer(pat, text):
                line = text[: m.start()].count("\n") + 1
                values[name][m.group(1)].append(f"{rel}:{line}")

    for name, vals in values.items():
        if len(vals) > 1:
            detail = "；".join(f"{v} @{len(locs)}处" for v, locs in sorted(vals.items()))
            problems.append(f"[指标多值] {name}: {detail}")

    # 4) 输出
    print(f"扫描 {len(files)} 个 md，仓库根 {ROOT}")
    if problems:
        print(f"\n发现 {len(problems)} 条待查：\n")
        for p in problems:
            print(" -", p)
    else:
        print("\n没发现问题。")

    if args.metrics:
        print("\n=== 指标取值明细 ===")
        for name, vals in values.items():
            print(f"\n{name}:")
            for v, locs in sorted(vals.items()):
                print(f"  {v:>10}  <- {', '.join(locs[:6])}{' …' if len(locs) > 6 else ''}")

    # 指标多值只作提示（不同批次允许不同值），文件缺失/锚点缺失才算错
    hard = [p for p in problems if p.startswith("[文件缺失]") or p.startswith("[图片缺失]") or p.startswith("[锚点缺失]")]
    return 1 if hard else 0


if __name__ == "__main__":
    sys.exit(main())
