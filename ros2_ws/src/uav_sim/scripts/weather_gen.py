#!/usr/bin/env python3
"""按天气参数生成 Gazebo world 文件。

不用 XML 解析器是因为 ET 会丢掉全部注释，而这个世界文件里的注释是给人看的。
改成按行定位 + 正则替换，只动那几个数值，其余一个字不动。

用法：
    # 用预设
    python3 weather_gen.py --preset foggy

    # 自定义：太阳高度角 15 度（黄昏）、方位 250 度、雾从 60 m 开始
    python3 weather_gen.py --name dusk_custom --sun-elev 15 --sun-azim 250 --fog-start 60 --fog-end 200

    # 只看参数换算成什么，不写文件
    python3 weather_gen.py --preset dusk --dry-run

输出默认写到 worlds/generated/ 下，文件名 gz_uav_<name>.sdf。
跑的时候把 world 路径指过去就行：
    ign gazebo -r <生成的文件>
"""

import argparse
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORLD_DIR = HERE.parent / "worlds"
TEMPLATE = WORLD_DIR / "gz_uav_demo.sdf"
OUT_DIR = WORLD_DIR / "generated"


# ---------------------------------------------------------------- 预设

# brightness 是环境光/背景色/太阳强度的整体缩放，1.0 等于模板原值
# fog_start / fog_end 单位是米，越小雾越浓
PRESETS = {
    "clear": dict(
        sun_elev=64.0, sun_azim=126.0, brightness=1.0,
        fog_start=40.0, fog_end=280.0,
        sun_color=(0.96, 0.93, 0.87), fog_color=(0.64, 0.72, 0.82),
    ),
    "overcast": dict(
        sun_elev=58.0, sun_azim=140.0, brightness=0.72,
        fog_start=25.0, fog_end=160.0,
        sun_color=(0.82, 0.84, 0.86), fog_color=(0.72, 0.75, 0.78),
    ),
    "dusk": dict(
        sun_elev=12.0, sun_azim=250.0, brightness=0.55,
        fog_start=30.0, fog_end=180.0,
        sun_color=(1.00, 0.72, 0.42), fog_color=(0.55, 0.45, 0.42),
    ),
    "dawn": dict(
        sun_elev=9.0, sun_azim=85.0, brightness=0.60,
        fog_start=35.0, fog_end=200.0,
        sun_color=(1.00, 0.80, 0.62), fog_color=(0.60, 0.58, 0.62),
    ),
    "foggy": dict(
        sun_elev=45.0, sun_azim=130.0, brightness=0.68,
        fog_start=8.0, fog_end=70.0,
        sun_color=(0.88, 0.89, 0.90), fog_color=(0.78, 0.80, 0.82),
    ),
    "night": dict(
        sun_elev=35.0, sun_azim=200.0, brightness=0.18,
        fog_start=20.0, fog_end=140.0,
        sun_color=(0.45, 0.52, 0.72), fog_color=(0.10, 0.12, 0.17),
    ),
}


# ---------------------------------------------------------------- 换算

def dir_from_angles(elev_deg, azim_deg):
    """太阳高度角+方位角 → Gazebo 的 <direction>。

    Gazebo 的 direction 是光线传播方向，指向太阳的反方向。
    方位角 0 度指向 +y，顺时针增加（和常见的东北天坐标系不同，这里按
    模板里实测那个太阳反算过来，保持一致）。
    """
    e = math.radians(elev_deg)
    a = math.radians(azim_deg)
    # 指向太阳的单位向量
    sx = math.cos(e) * math.sin(a)
    sy = math.cos(e) * math.cos(a)
    sz = math.sin(e)
    # 光线从太阳射向地面 = 反向
    return (-sx, -sy, -sz)


def angles_from_dir(dx, dy, dz):
    """反向：从 <direction> 反算高度角和方位角，用来核对现有场景。"""
    n = math.sqrt(dx * dx + dy * dy + dz * dz)
    dx, dy, dz = dx / n, dy / n, dz / n
    elev = math.degrees(math.asin(max(-1.0, min(1.0, -dz))))
    azim = math.degrees(math.atan2(-dx, -dy)) % 360
    return elev, azim


def fmt(v):
    return f"{v:.3f}".rstrip("0").rstrip(".")


def scale_rgb(rgb, k):
    """按亮度系数缩放颜色，夹到 [0,1]。"""
    return tuple(max(0.0, min(1.0, c * k)) for c in rgb)


# ---------------------------------------------------------------- 改写

def build(tpl_text, cfg):
    d = dir_from_angles(cfg["sun_elev"], cfg["sun_azim"])
    bright = cfg["brightness"]

    # 环境光：模板 0.45 0.46 0.48，按亮度缩放
    amb = scale_rgb((0.45, 0.46, 0.48), bright)
    bg = scale_rgb(cfg["fog_color"], max(0.35, bright))
    sun_d = scale_rgb(cfg["sun_color"], max(0.25, bright))
    fill = scale_rgb((0.18, 0.20, 0.24), max(0.1, bright))

    out = tpl_text

    # <scene> 里的 ambient / background
    out = re.sub(
        r"(<scene>\s*\n\s*<ambient>)([^<]*)(</ambient>)",
        lambda m: m.group(1) + f"{fmt(amb[0])} {fmt(amb[1])} {fmt(amb[2])} 1" + m.group(3),
        out,
    )
    out = re.sub(
        r"(<background>)([^<]*)(</background>)",
        lambda m: m.group(1) + f"{fmt(bg[0])} {fmt(bg[1])} {fmt(bg[2])} 1" + m.group(3),
        out,
    )

    # 雾：颜色 / start / end
    out = re.sub(
        r"(<fog>\s*\n\s*<type>linear</type>\s*\n\s*<color>)([^<]*)(</color>)",
        lambda m: m.group(1)
        + f"{fmt(cfg['fog_color'][0])} {fmt(cfg['fog_color'][1])} {fmt(cfg['fog_color'][2])} 1"
        + m.group(3),
        out,
    )
    out = re.sub(
        r"(<start>)([^<]*)(</start>)",
        lambda m: m.group(1) + fmt(cfg["fog_start"]) + m.group(3),
        out,
        count=1,
    )
    out = re.sub(
        r"(<end>)([^<]*)(</end>)",
        lambda m: m.group(1) + fmt(cfg["fog_end"]) + m.group(3),
        out,
        count=1,
    )

    # 太阳方向 + 强度
    out = re.sub(
        r'(<light type="directional" name="sun">[\s\S]*?<diffuse>)([^<]*)(</diffuse>)',
        lambda m: m.group(1) + f"{fmt(sun_d[0])} {fmt(sun_d[1])} {fmt(sun_d[2])} 1" + m.group(3),
        out,
        count=1,
    )
    out = re.sub(
        r'(<light type="directional" name="sun">[\s\S]*?<direction>)([^<]*)(</direction>)',
        lambda m: m.group(1) + f"{fmt(d[0])} {fmt(d[1])} {fmt(d[2])}" + m.group(3),
        out,
        count=1,
    )

    # 补光跟随亮度，避免夜里补光比主光还强
    out = re.sub(
        r'(<light type="directional" name="fill">[\s\S]*?<diffuse>)([^<]*)(</diffuse>)',
        lambda m: m.group(1) + f"{fmt(fill[0])} {fmt(fill[1])} {fmt(fill[2])} 1" + m.group(3),
        out,
        count=1,
    )

    return out


# ---------------------------------------------------------------- 主流程

def main():
    ap = argparse.ArgumentParser(description="按天气参数生成 Gazebo world")
    ap.add_argument("--preset", choices=sorted(PRESETS), help="用预设")
    ap.add_argument("--name", help="输出文件名（不含扩展名），默认等于 preset")
    ap.add_argument("--sun-elev", type=float, help="太阳高度角，度，0=地平线 90=正顶")
    ap.add_argument("--sun-azim", type=float, help="太阳方位角，度")
    ap.add_argument("--brightness", type=float, help="整体亮度缩放，1.0 为模板原值")
    ap.add_argument("--fog-start", type=float, help="雾起始距离（米），越小越浓")
    ap.add_argument("--fog-end", type=float, help="全雾距离（米）")
    ap.add_argument("--dry-run", action="store_true", help="只打印参数，不写文件")
    args = ap.parse_args()

    if not TEMPLATE.exists():
        sys.exit(f"找不到模板：{TEMPLATE}")

    cfg = dict(PRESETS["clear"])
    if args.preset:
        cfg.update(PRESETS[args.preset])
    # 命令行参数覆盖预设
    for key, val in [
        ("sun_elev", args.sun_elev), ("sun_azim", args.sun_azim),
        ("brightness", args.brightness),
    ]:
        if val is not None:
            cfg[key] = val
    if args.fog_start is not None:
        cfg["fog_start"] = args.fog_start
    if args.fog_end is not None:
        cfg["fog_end"] = args.fog_end

    if cfg["fog_end"] <= cfg["fog_start"]:
        sys.exit("fog-end 必须大于 fog-start")

    name = args.name or args.preset or "custom"
    d = dir_from_angles(cfg["sun_elev"], cfg["sun_azim"])

    print(f"天气配置：{name}")
    print(f"  太阳高度角 {cfg['sun_elev']:.1f}°  方位角 {cfg['sun_azim']:.1f}°")
    print(f"  direction  {fmt(d[0])} {fmt(d[1])} {fmt(d[2])}")
    print(f"  亮度系数   {cfg['brightness']:.2f}")
    print(f"  雾         {fmt(cfg['fog_start'])} m 起 → {fmt(cfg['fog_end'])} m 全雾")

    if args.dry_run:
        print("\n(dry-run，未写文件)")
        return

    text = TEMPLATE.read_text(encoding="utf-8")
    result = build(text, cfg)
    if result == text and args.preset != "clear":
        print("\n警告：内容和模板完全一致，替换可能没生效，检查模板是否被改过", file=sys.stderr)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"gz_uav_{name}.sdf"
    out_path.write_text(result, encoding="utf-8")
    print(f"\n已写入 {out_path}")


if __name__ == "__main__":
    main()
