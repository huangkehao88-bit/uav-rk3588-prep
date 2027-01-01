"""把新权重的两组关键数据画成一张双联图。

左：分辨率消融（640/512/416/320 的真实召回 + 耗时）
右：切片增益（整图 / 2x2 / 3x3）+ 和 COCO 权重时期的对比

数据来源都是 docs/results/gt_*_onnx.json，画之前重读一遍，避免手抄错。
"""

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

REPO = Path(__file__).resolve().parent.parent
RES = REPO / "docs" / "results"
OUT = REPO / "docs" / "assets" / "visdrone_new_model.png"

# 中文字体在 Windows 上是 SimHei / Microsoft YaHei
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


def load(name):
    p = RES / name
    if not p.exists():
        raise SystemExit(f"缺 {p}")
    return json.loads(p.read_text(encoding="utf-8"))


# ---- 左：分辨率消融 ----
sizes = [640, 512, 416, 320]
recalls, times = [], []
for s in sizes:
    j = load(f"gt_{s}_onnx.json")
    recalls.append(j["recall"] * 100)
    b = load(f"bench_new_{s}.json")
    r = next(x for x in b["resolution"] if x["imgsz"] == s)
    times.append(r["fp32"]["ms_median"])

# ---- 右：切片 ----
tiles = [("整图 1×1", "gt_640_onnx.json"),
         ("2×2 切片", "gt_tile2x2_onnx.json"),
         ("3×3 切片", "gt_tile3x3_onnx.json")]
tile_recall = [load(f)["recall"] * 100 for _, f in tiles]
# COCO 权重时期（步骤 7），硬编码是因为那是旧数据，文件在 visdrone_val_stats.json
coco = [16.7, 30.0, 37.2]

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5))

# 左图：召回 + 耗时 双轴
ax1.plot(sizes, recalls, "o-", color="#c0392b", lw=2.4, ms=9, label="真实召回")
for x, y in zip(sizes, recalls):
    ax1.annotate(f"{y:.1f}%", (x, y), textcoords="offset points",
                 xytext=(0, 10), ha="center", fontsize=11, color="#c0392b",
                 fontweight="bold")
ax1.set_xlabel("输入分辨率", fontsize=12)
ax1.set_ylabel("召回（相对标注）", fontsize=12, color="#c0392b")
ax1.tick_params(axis="y", labelcolor="#c0392b")
ax1.set_xticks(sizes)
ax1.set_ylim(20, 62)
ax1.grid(alpha=0.3)
ax1.invert_xaxis()          # 640 在左，320 在右，读起来更自然

ax1b = ax1.twinx()
ax1b.plot(sizes, times, "s--", color="#2980b9", lw=1.8, ms=7, label="单帧耗时")
ax1b.set_ylabel("ONNX CPU 单帧 (ms)", fontsize=12, color="#2980b9")
ax1b.tick_params(axis="y", labelcolor="#2980b9")
for x, y in zip(sizes, times):
    # 最后一个点贴右边框，标签往左上挪，否则被裁
    dx, dy = (-14, 8) if x == sizes[-1] else (0, 10)
    ax1b.annotate(f"{y:.0f}ms", (x, y), textcoords="offset points",
                  xytext=(dx, dy), ha="center", fontsize=9, color="#2980b9")

ax1.set_title("分辨率消融：降分辨率省时间，代价是召回\n（6 类微调权重，548 张 VisDrone val）",
              fontsize=12.5, pad=12)

# 右图：切片对比
x = range(len(tiles))
w = 0.36
b1 = ax2.bar([i - w/2 for i in x], coco, w, label="COCO 权重（未微调）",
             color="#bdc3c7", edgecolor="#7f8c8d")
b2 = ax2.bar([i + w/2 for i in x], tile_recall, w, label="6 类微调",
             color="#27ae60", edgecolor="#1e8449")

for bars in (b1, b2):
    for r in bars:
        h = r.get_height()
        ax2.annotate(f"{h:.1f}%", (r.get_x() + r.get_width()/2, h),
                     textcoords="offset points", xytext=(0, 4),
                     ha="center", fontsize=10.5, fontweight="bold")

ax2.set_xticks(list(x))
ax2.set_xticklabels([t for t, _ in tiles], fontsize=11.5)
ax2.set_ylabel("召回（相对标注）", fontsize=12)
ax2.set_ylim(0, 78)
ax2.legend(fontsize=10.5, loc="upper left")
ax2.grid(axis="y", alpha=0.3)
ax2.set_title("切片增益：微调后 3×3 已经饱和\n（2×2 值得，3×3 多 2.25 倍算力只换 1.1 pt）",
              fontsize=12.5, pad=12)

# 在右图标出 +12.7 / +1.1
ax2.annotate("", xy=(1 + w/2, tile_recall[1]), xytext=(1 - w/2, coco[1]),
             arrowprops=dict(arrowstyle="->", color="#e67e22", lw=2))
ax2.text(1, 52, "+12.7 pt", fontsize=11, color="#e67e22", fontweight="bold",
         ha="center", bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="#e67e22"))

fig.tight_layout()
OUT.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(OUT, dpi=130, bbox_inches="tight")
print(f"已存 {OUT}")

# 顺手把数字打出来，核对图上的标注
print()
print("分辨率消融:")
for s, r, t in zip(sizes, recalls, times):
    print(f"  {s}: 召回 {r:.1f}%  耗时 {t} ms")
print("切片:")
for (name, _), v, c in zip(tiles, tile_recall, coco):
    print(f"  {name}: 新权重 {v:.1f}%  COCO {c:.1f}%")
