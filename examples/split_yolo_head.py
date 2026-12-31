#!/usr/bin/env python3
"""把 YOLO 的单输出 (1, 4+nc, 8400) 拆成两个输出：框 (1,4,8400) + 分数 (1,nc,8400)。

**为什么必须拆**：RKNN 的 INT8 量化是逐张量一个 scale。框坐标 0~640、类别分数 0~1
混在同一个张量里，scale 会被框坐标拉到 ~2.5，于是 0~1 的分数全被量化成 0——
现象是「余弦相似度 0.999 但一个框都出不来」。拆开后两个张量各算 scale，分数就活下来了。

rknn_model_zoo 里的 YOLOv8 demo 也是拆开导出的，这不是野路子。

用法：
    python3 split_yolo_head.py --src yolo11n.onnx --dst yolo11n_split.onnx
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--dst", default=None)
    ap.add_argument("--nc", type=int, default=80, help="类别数，默认 COCO 80")
    ap.add_argument("--verify", action="store_true", default=True)
    args = ap.parse_args()

    import onnx
    from onnx import TensorProto, helper

    src = Path(args.src).expanduser().resolve()
    dst = Path(args.dst).expanduser().resolve() if args.dst else src.with_name(src.stem + "_split.onnx")

    m = onnx.load(str(src))
    if len(m.graph.output) != 1:
        print(f"输出已经是 {len(m.graph.output)} 个：{[o.name for o in m.graph.output]}")
        print("不需要再拆，直接转换即可")
        return

    out = m.graph.output[0]
    name = out.name
    dims = [d.dim_value for d in out.type.tensor_type.shape.dim]
    print(f"原输出 {name} 形状 {dims}")
    if len(dims) != 3 or dims[1] != 4 + args.nc:
        raise SystemExit(f"!! 形状不是 (1, {4+args.nc}, N)，用 --nc 指定正确类别数（当前 {args.nc}）")

    opset = next((o.version for o in m.opset_import if o.domain in ("", "ai.onnx")), 12)
    box_name, cls_name = name + "_box", name + "_cls"
    if opset >= 13:      # 13+ 的 Split 尺寸走第二个输入
        m.graph.initializer.append(
            helper.make_tensor(name + "_split_sizes", TensorProto.INT64, [2], [4, args.nc]))
        node = helper.make_node("Split", [name, name + "_split_sizes"],
                                [box_name, cls_name], axis=1)
    else:                # 12 及以下走属性
        node = helper.make_node("Split", [name], [box_name, cls_name], axis=1,
                                split=[4, args.nc])
    m.graph.node.append(node)

    m.graph.output.pop()
    m.graph.output.extend([
        helper.make_tensor_value_info(box_name, TensorProto.FLOAT, [1, 4, dims[2]]),
        helper.make_tensor_value_info(cls_name, TensorProto.FLOAT, [1, args.nc, dims[2]]),
    ])
    onnx.checker.check_model(m)
    onnx.save(m, str(dst))
    print(f"已写 {dst}（opset {opset}），新输出 {[o.name for o in m.graph.output]}")

    if args.verify:
        import onnxruntime as ort

        s1 = ort.InferenceSession(str(src), providers=["CPUExecutionProvider"])
        s2 = ort.InferenceSession(str(dst), providers=["CPUExecutionProvider"])
        iname = s1.get_inputs()[0].name
        # 输入尺寸从模型里读，别写死 640——多分辨率消融时会直接对不上
        shape = s1.get_inputs()[0].shape
        dims_in = [d if isinstance(d, int) and d > 0 else 640 for d in shape]
        x = np.random.rand(*dims_in).astype(np.float32)
        full = s1.run(None, {iname: x})[0]
        box, cls = s2.run(None, {iname: x})
        err = float(np.abs(np.concatenate([box, cls], axis=1) - full).max())
        print(f"验证（输入 {dims_in}）：拆开再拼回，与原输出最大误差 {err:.2e} → "
              + ("一致，可安全转换" if err < 1e-5 else "!! 不一致，别用"))


if __name__ == "__main__":
    main()
