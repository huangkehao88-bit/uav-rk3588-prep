"""pipeline 核心逻辑的单元测试。不需要模型、不需要 ROS2、不需要 GPU。

跑法：
    pip install numpy pytest
    pytest tests/ -v
"""
import numpy as np
import pytest

from pipeline.types import Box, Track, iou, iou_matrix
from pipeline.track import ByteTrack, Kalman8, predict_next


# ------------------------------------------------------------------ Box

def test_box_properties():
    b = Box(x1=10, y1=20, x2=50, y2=80, score=0.9, cls=2)
    assert b.w == 40
    assert b.h == 60
    assert b.cx == 30
    assert b.cy == 50
    assert b.area == 2400


def test_box_xywh_roundtrip():
    b = Box(x1=10, y1=20, x2=50, y2=80, score=0.9, cls=2)
    c = Box.from_xywh(*b.to_xywh(), score=b.score, cls=b.cls)
    assert c.x1 == pytest.approx(b.x1)
    assert c.y1 == pytest.approx(b.y1)
    assert c.x2 == pytest.approx(b.x2)
    assert c.y2 == pytest.approx(b.y2)


def test_box_degenerate_area():
    """宽或高为负时面积应为 0，不能变成负数。"""
    b = Box(x1=50, y1=60, x2=10, y2=20, score=0.5, cls=0)
    assert b.area == 0


# ------------------------------------------------------------------ IoU

def test_iou_no_overlap():
    a = Box(0, 0, 10, 10, 1, 0)
    b = Box(20, 20, 30, 30, 1, 0)
    assert iou(a, b) == 0.0


def test_iou_identical():
    a = Box(0, 0, 10, 10, 1, 0)
    assert iou(a, a) == pytest.approx(1.0)


def test_iou_half_overlap():
    """两个 10x10 框横向重叠一半：交集 50，并集 150。"""
    a = Box(0, 0, 10, 10, 1, 0)
    b = Box(5, 0, 15, 10, 1, 0)
    assert iou(a, b) == pytest.approx(50 / 150)


def test_iou_contained():
    """小框完全在大框内：交集=小框面积，并集=大框面积。"""
    big = Box(0, 0, 100, 100, 1, 0)
    small = Box(40, 40, 60, 60, 1, 0)
    assert iou(big, small) == pytest.approx(400 / 10000)


def test_iou_matrix_shape():
    tracks = [Track(1, 0, Box(0, 0, 10, 10, 1, 0)),
              Track(2, 0, Box(5, 0, 15, 10, 1, 0))]
    dets = [Box(0, 0, 10, 10, 1, 0), Box(50, 50, 60, 60, 1, 0),
            Box(6, 0, 16, 10, 1, 0)]
    m = iou_matrix(tracks, dets)
    assert m.shape == (2, 3)
    assert m[0, 0] == pytest.approx(1.0)
    assert m[0, 1] == pytest.approx(0.0)


# ------------------------------------------------------------------ Kalman

def test_kalman_learns_constant_velocity():
    """匀速直线运动，收敛后预测应该贴着真实值走。"""
    kf = Kalman8(np.array([100.0, 100.0, 20.0, 20.0], dtype=np.float32))
    # 每帧向右 5 像素
    for i in range(1, 31):
        kf.predict()
        kf.update(np.array([100.0 + 5 * i, 100.0, 20.0, 20.0], dtype=np.float32))

    pred = kf.predict()
    # 下一帧真值应该是 100 + 5*31 = 255
    assert pred[0] == pytest.approx(255.0, abs=3.0)
    assert pred[1] == pytest.approx(100.0, abs=1.0)


def test_kalman_state_shape():
    """state 对外只暴露位置和尺寸 4 维，速度是内部状态不外露。"""
    kf = Kalman8(np.array([10.0, 20.0, 5.0, 5.0], dtype=np.float32))
    assert kf.state.shape == (4,)


# ------------------------------------------------------------------ ByteTrack

def test_bytetrack_keeps_id_on_consecutive_frames():
    """同一目标连续移动，ID 不能变。"""
    bt = ByteTrack(high_thresh=0.5, low_thresh=0.1, match_thresh=0.2,
                   max_lost=10, min_hits=1)
    ids = []
    for i in range(10):
        cx = 100.0 + 3 * i
        det = Box.from_xywh(cx, 200.0, 20.0, 40.0, score=0.9, cls=0)
        tracks = bt.update([det])
        assert len(tracks) == 1, f"第 {i} 帧应该只有一条轨迹，实际 {len(tracks)}"
        ids.append(tracks[0].track_id)
    assert len(set(ids)) == 1, f"ID 发生了变化：{ids}"


def test_bytetrack_separates_two_targets():
    """两个相距很远的目标应得到两个不同 ID。"""
    bt = ByteTrack(high_thresh=0.5, low_thresh=0.1, match_thresh=0.2,
                   max_lost=10, min_hits=1)
    tracks = []
    for i in range(5):
        a = Box.from_xywh(100.0, 100.0, 20.0, 20.0, score=0.9, cls=1)
        b = Box.from_xywh(500.0, 400.0, 20.0, 20.0, score=0.9, cls=1)
        tracks = bt.update([a, b])
    assert len(tracks) == 2
    assert tracks[0].track_id != tracks[1].track_id


def test_bytetrack_uses_low_score_for_continuation():
    """高分跟踪上之后，低分检测应该能续接同一条轨迹，而不是新建。"""
    bt = ByteTrack(high_thresh=0.5, low_thresh=0.1, match_thresh=0.2,
                   max_lost=10, min_hits=1)
    # 先喂 3 帧高分
    for i in range(3):
        det = Box.from_xywh(100.0 + 2 * i, 100.0, 20.0, 20.0, score=0.9, cls=0)
        tracks = bt.update([det])
    tid = tracks[0].track_id

    # 第 4 帧只给低分检测
    low = Box.from_xywh(106.0, 100.0, 20.0, 20.0, score=0.3, cls=0)
    tracks = bt.update([low])
    assert len(tracks) == 1
    assert tracks[0].track_id == tid, "低分检测应该续接原轨迹"


def test_bytetrack_empty_input_keeps_track_alive():
    """中途漏检几帧，轨迹应该还在。"""
    bt = ByteTrack(high_thresh=0.5, low_thresh=0.1, match_thresh=0.2,
                   max_lost=10, min_hits=1)
    for i in range(5):
        det = Box.from_xywh(100.0, 100.0, 20.0, 20.0, score=0.9, cls=0)
        bt.update([det])
    tracks = bt.update([])
    assert len(tracks) == 1


# ------------------------------------------------------------------ 预测

def test_predict_next_extrapolates():
    """直线运动的历史点，外推应该沿着同一条线继续。"""
    t = Track(track_id=1, cls=0, box=Box(95, 95, 105, 105, 0.9, 0))
    # 历史：每帧向右 10 像素
    t.history = [(10.0 + 10 * i, 50.0) for i in range(8)]
    predict_next([t], horizon=1)
    assert t.predicted is not None
    cx, cy = t.predicted
    # 最后一点是 80，下一次应该是 90 左右
    assert cx == pytest.approx(90.0, abs=1.0)
    assert cy == pytest.approx(50.0, abs=0.5)


def test_predict_next_needs_history():
    """历史点太少时不该崩，也不该给出奇怪的值。"""
    t = Track(track_id=1, cls=0, box=Box(0, 0, 10, 10, 0.9, 0))
    t.history = [(5.0, 5.0)]
    predict_next([t], horizon=1)
    # 要么是 None，要么等于当前位置，不能是 NaN
    if t.predicted is not None:
        assert not any(np.isnan(v) for v in t.predicted)
