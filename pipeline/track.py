"""ByteTrack 简化实现 + 匀速 Kalman 轨迹预测。

为什么需要这一层：
- 单帧检测是逐帧独立的，同一个目标在相邻帧之间 ID 会跳，画出来的框会闪
- 有了稳定 ID，才能回答"这个目标从哪来、往哪去"
- 有了预测，无人机追踪目标时可以打提前量，不用等目标到位再动作

实现要点（这些是 ByteTrack 区别于普通 SORT 的地方）：
1. 状态 8 维 [cx, cy, w, h, vx, vy, vw, vh]，观测 4 维 [cx, cy, w, h]
2. **高分框先关联，低分框二次关联** —— 这是 ByteTrack 的核心。
   被遮挡的目标分数会掉到 0.1~0.3，普通做法直接丢掉导致 ID 断链；
   ByteTrack 用低分框和"还没匹配上的轨迹"再匹一次，把它们捞回来。
3. 匹配代价用 IoU，指派用匈牙利算法（scipy 的 linear_sum_assignment）
4. 连续 N 帧没观测到才删除轨迹，避免抖动导致频繁新建/销毁

纯 numpy + scipy，不依赖 filterpy / motpy 之类的库。
"""
from __future__ import annotations

import numpy as np

from .types import Box, Track, iou

try:
    from scipy.optimize import linear_sum_assignment
except ImportError:  # 没装 scipy 时退化到贪心匹配，精度略差但能跑
    linear_sum_assignment = None


class Kalman8:
    """8 维匀速模型 Kalman，手写避免引入 filterpy。

    状态 x = [cx, cy, w, h, vx, vy, vw, vh]
    观测 z = [cx, cy, w, h]
    """

    F = np.eye(8)
    for _i in range(4):
        F[_i, _i + 4] = 1.0

    H = np.eye(4, 8)

    def __init__(self, z: np.ndarray):
        self.x = np.zeros(8, dtype=np.float64)
        self.x[:4] = z
        self.P = np.eye(8, dtype=np.float64) * 10.0
        self.P[4:, 4:] *= 1000.0        # 速度初值不确定，给大方差
        self.R = np.eye(4, dtype=np.float64)
        self.R[2:, 2:] *= 10.0          # 宽高观测噪声更大
        self.Q = np.eye(8, dtype=np.float64) * 0.01
        self.Q[4:, 4:] *= 0.01

    def predict(self) -> np.ndarray:
        self.x = self.F @ self.x
        self.P = self.F @ self.P @ self.F.T + self.Q
        return self.x[:4].copy()

    def update(self, z: np.ndarray) -> None:
        y = z - self.H @ self.x
        S = self.H @ self.P @ self.H.T + self.R
        K = self.P @ self.H.T @ np.linalg.inv(S)
        self.x = self.x + K @ y
        self.P = (np.eye(8) - K @ self.H) @ self.P

    @property
    def state(self) -> np.ndarray:
        return self.x[:4].copy()


class _Tracker:
    """单条轨迹的内部状态（对外只暴露 types.Track）。"""

    __slots__ = ("track_id", "cls", "kf", "age", "hits", "time_since_update", "history", "score")

    def __init__(self, box: Box, track_id: int):
        self.track_id = track_id
        self.cls = box.cls
        self.kf = Kalman8(box.to_xywh())
        self.age = 0
        self.hits = 1
        self.time_since_update = 0
        self.history = [(box.cx, box.cy)]
        self.score = box.score

    def predict(self) -> np.ndarray:
        return self.kf.predict()

    def update(self, box: Box) -> None:
        self.kf.update(box.to_xywh())
        self.hits += 1
        self.time_since_update = 0
        self.score = box.score
        self.history.append((box.cx, box.cy))
        if len(self.history) > 60:      # 只留最近 60 帧，够画尾迹
            self.history.pop(0)

    def current_box(self) -> Box:
        cx, cy, w, h = self.kf.state
        return Box.from_xywh(cx, cy, w, h, self.score, self.cls, self.track_id)


def _match(cost: np.ndarray, thresh: float) -> list[tuple[int, int]]:
    """按代价矩阵做指派，返回 [(row, col), ...]，代价超过 thresh 的丢掉。

    代价用 1 - IoU，所以 thresh 相当于最小 IoU 要求。
    """
    if cost.size == 0:
        return []

    if linear_sum_assignment is not None:
        rows, cols = linear_sum_assignment(cost)
    else:
        # 贪心退化：每次取全局最小
        rows, cols = [], []
        c = cost.copy()
        while c.size and len(rows) < min(cost.shape):
            i, j = np.unravel_index(np.argmin(c), c.shape)
            if c[i, j] > 1.0 - thresh:
                break
            rows.append(i)
            cols.append(j)
            c[i, :] = np.inf
            c[:, j] = np.inf

    return [(int(r), int(c_)) for r, c_ in zip(rows, cols) if cost[r, c_] <= 1.0 - thresh]


class ByteTrack:
    """ByteTrack 简化版。

    参数：
        high_thresh  高分框门限（默认 0.5），先和全部轨迹关联
        low_thresh   低分框门限（默认 0.1），再和剩余轨迹二次关联
        match_thresh 最小 IoU（默认 0.2）
        max_lost     连续多少帧没观测到就删轨迹（默认 30）
        min_hits     连续命中多少帧才输出（默认 1，小目标建议设 3 抗抖）
    """

    def __init__(self, high_thresh=0.5, low_thresh=0.1, match_thresh=0.2,
                 max_lost=30, min_hits=1):
        self.high_thresh = high_thresh
        self.low_thresh = low_thresh
        self.match_thresh = match_thresh
        self.max_lost = max_lost
        self.min_hits = min_hits

        self.trackers: list[_Tracker] = []
        self._next_id = 1
        self.frame_count = 0

    # ---------- 内部 ----------
    def _cost(self, trackers: list[_Tracker]) -> np.ndarray:
        """轨迹预测框 vs 检测框的代价矩阵（1 - IoU）。"""
        m = np.zeros((len(trackers), 0), dtype=np.float32)
        return m

    def _cost_vs(self, trackers, dets: list[Box]) -> np.ndarray:
        if not trackers or not dets:
            return np.zeros((len(trackers), len(dets)), dtype=np.float32)
        m = np.zeros((len(trackers), len(dets)), dtype=np.float32)
        for i, t in enumerate(trackers):
            pb = t.current_box()
            for j, d in enumerate(dets):
                m[i, j] = 1.0 - iou(pb, d)
        return m

    # ---------- 主流程 ----------
    def update(self, dets: list[Box]) -> list[Track]:
        """喂入一帧的检测结果，返回当前活跃轨迹（含 track_id）。"""
        self.frame_count += 1

        # 所有轨迹先按运动模型外推一步
        for t in self.trackers:
            t.predict()
            t.age += 1
            t.time_since_update += 1

        high = [d for d in dets if d.score >= self.high_thresh]
        low = [d for d in dets if self.low_thresh <= d.score < self.high_thresh]

        # 第一轮：高分框 ↔ 全部轨迹
        matched_pairs = []
        if self.trackers and high:
            cost = self._cost_vs(self.trackers, high)
            pairs = _match(cost, self.match_thresh)
            used_t = {p[0] for p in pairs}
            used_d = {p[1] for p in pairs}
            for ti, di in pairs:
                self.trackers[ti].update(high[di])
                matched_pairs.append(ti)
            remain_t = [t for i, t in enumerate(self.trackers) if i not in used_t]
            remain_d = [d for i, d in enumerate(high) if i not in used_d]
        else:
            remain_t = list(self.trackers)
            remain_d = list(high)

        # 第二轮：低分框 ↔ 剩下没匹配上的轨迹（ByteTrack 的关键）
        if remain_t and low:
            cost = self._cost_vs(remain_t, low)
            pairs = _match(cost, self.match_thresh)
            used_t = {p[0] for p in pairs}
            for ti, di in pairs:
                remain_t[ti].update(low[di])
            remain_t = [t for i, t in enumerate(remain_t) if i not in used_t]

        # 没匹配上的高分框 → 新建轨迹
        for d in remain_d:
            self.trackers.append(_Tracker(d, self._next_id))
            self._next_id += 1

        # 清理长期丢失的轨迹
        self.trackers = [t for t in self.trackers if t.time_since_update <= self.max_lost]

        # 产出：至少 min_hits 次命中才对外输出
        out = []
        for t in self.trackers:
            if t.hits < self.min_hits and t.time_since_update > 0:
                continue
            out.append(Track(
                track_id=t.track_id,
                cls=t.cls,
                box=t.current_box(),
                age=t.age,
                hits=t.hits,
                time_since_update=t.time_since_update,
                history=list(t.history),
            ))
        return out


def predict_next(tracks: list[Track], horizon: int = 1) -> None:
    """给每条轨迹填 `predicted`：按最近几帧的速度外推 horizon 帧后的中心点。

    为什么不用 Kalman 的内部速度：轨迹被遮挡时 Kalman 会衰减速度，
    用最近历史点的线性拟合更抗这个。少于 3 个历史点时退化为原地。
    """
    for t in tracks:
        h = t.history
        if len(h) < 3:
            t.predicted = (t.box.cx, t.box.cy)
            continue
        pts = np.array(h[-8:], dtype=np.float64)      # 最近 8 帧
        n = len(pts)
        idx = np.arange(n, dtype=np.float64)
        vx = np.polyfit(idx, pts[:, 0], 1)[0]
        vy = np.polyfit(idx, pts[:, 1], 1)[0]
        # 以历史最后一点为基准，不用 box.cx。box 可能已经被 Kalman 预测更新过，
        # 和 history 的最后一次观测存在偏差；基准取观测值更可靠。
        t.predicted = (pts[-1, 0] + vx * horizon, pts[-1, 1] + vy * horizon)
