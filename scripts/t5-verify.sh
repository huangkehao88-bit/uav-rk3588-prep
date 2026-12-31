#!/bin/bash
# Step5 verification: per-frame jsonl logging + bag recording switch in detector_node.
REPO="$HOME/uav-rk3588-prep"
MODEL="$HOME/Projects/smoke_rknn/yolo11n_640_split.onnx"

source /opt/ros/humble/setup.bash
source "$REPO/ros2_ws/install/setup.bash"

rm -rf /tmp/det.jsonl /tmp/bag-t5 /tmp/t5_det.log /tmp/t5_vp.log

echo "=== 1) image source: ~/datasets/test40 @ 10 fps ==="
python3 "$REPO/examples/video_publisher.py" --source "$HOME/datasets/test40" --rate 10 >/tmp/t5_vp.log 2>&1 &
VP=$!
sleep 3

echo "=== 2) detector_node: jsonl_path=/tmp/det.jsonl  record_bag=true ==="
timeout -s INT --kill-after=5 12 ros2 run uav_detector detector_node --ros-args \
  -p model_path:="$MODEL" \
  -p jsonl_path:=/tmp/det.jsonl \
  -p record_bag:=true \
  -p bag_dir:=/tmp/bag-t5 >/tmp/t5_det.log 2>&1
kill $VP 2>/dev/null
wait $VP 2>/dev/null

echo
echo "=== 3) detector log: last 8 lines ==="
tail -8 /tmp/t5_det.log

echo
echo "=== 4) jsonl size / line count ==="
wc -l /tmp/det.jsonl
du -h /tmp/det.jsonl

echo
echo "=== 5) jsonl meta line (truncated 240) ==="
head -1 /tmp/det.jsonl | cut -c1-240

echo
echo "=== 6) jsonl frame line (truncated 420) ==="
sed -n '2p' /tmp/det.jsonl | cut -c1-420

echo
echo "=== 7) bag output ==="
ls -la /tmp/bag-t5 2>/dev/null
head -14 /tmp/bag-t5/metadata.yaml 2>/dev/null

echo
echo "=== DONE ==="
