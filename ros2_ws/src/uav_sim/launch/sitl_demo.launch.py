#!/usr/bin/env python3
"""一键起 SITL 仿真的四个节点：桥 → 相机 → 检测 → 伺服。

    ros2 launch uav_sim sitl_demo.launch.py texture:=/path/bus.jpg alt:=20.0

    # 开避让（障碍是竖直圆柱，俯视下等价平面圆）
    ros2 launch uav_sim sitl_demo.launch.py obstacles:="0.5,-3.0,1.6" avoid:=true

    # 同一组障碍、关掉避让，用来出对照轨迹
    ros2 launch uav_sim sitl_demo.launch.py obstacles:="0.5,-3.0,1.6" avoid:=false

前提：SITL 已经在跑（tmux new-session -d -s sitl "…arducopter…"），
launch 只负责 ROS2 这一侧。要连第二个 SITL 实例改 portoffset。

节点分工见 uav_sim/__init__.py。
"""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description() -> LaunchDescription:
    def arg(name, default, desc):
        return DeclareLaunchArgument(name, default_value=str(default), description=desc)

    args = [
        arg("texture", "/home/hkh/Projects/smoke_rknn/bus.jpg", "地面纹理图"),
        arg("alt", 20.0, "起飞高度（m）"),
        arg("fov", 60.0, "相机视场角（度），垂直与水平相同"),
        arg("size", 640, "画面边长"),
        arg("model_path", "/home/hkh/Projects/smoke_rknn/yolo11n_640_split.onnx", "ONNX/RKNN 模型"),
        arg("backend", "onnx", "onnx（VM）或 rknn（板端）"),
        arg("conf", 0.25, "检测置信度阈值"),
        arg("target_class", "", "只追这些类（如 bus / bus,person），空=任意"),
        arg("patrol", True, "多目标逐个巡访；false=只追最近一个"),
        arg("match_dist", 4.0, "同一目标的关联半径 m（给小了会反复重建目标）"),
        arg("confirm_hits", 3, "新目标连续几帧才承认（抗误检）"),
        arg("smooth", 0.35, "目标位置一阶低通系数"),
        arg("arrive_confirm", 3, "连续几帧在圈内才算到达"),
        arg("max_range", 11.0, "任务区半径 m，超出丢弃（防追纹理外的幻影）"),
        arg("min_alt", 8.0, "低于此高度不处理（反算坐标不可信）"),
        arg("conn", "tcp:127.0.0.1:5760", "MAVLink 连接串"),
        arg("out_dir", "/tmp/servo_ros", "巡检结果输出目录"),
        # 带框的画面单独发一个话题：rqt_image_view 订它就能边飞边看，
        # 但每帧 0.92 MB 在虚拟机 loopback 上是硬成本，只演示时开
        arg("annotate_topic", "/detections/image", "带框画面话题，置空则不发（省带宽）"),
        # ---- 避让 ----
        arg("obstacles", "", "障碍列表 \"n,e,r;n,e,r\"，空=无障碍"),
        arg("avoid", True, "开避让（势场 + 切向绕行）；false 用于出对照轨迹"),
        arg("rep_r", 3.0, "斥力影响半径 m（从障碍表面起算）"),
        arg("k_rep", 1.4, "斥力强度（与引力同量级，超过 2 会只会倒退）"),
        arg("tangential", 1.0, "切向权重（唯一能破掉正对僵局的分量）"),
        # 验证避让时用它把检噪声排除：同一张图逐帧反算出的目标位置每轮能差 3–8 m
        arg("fixed_target", "", "固定目标 \"n,e\"，空=用检测结果"),
    ]

    bridge = Node(
        package="uav_sim", executable="sitl_bridge", name="sitl_bridge", output="screen",
        parameters=[{"conn": LaunchConfiguration("conn"), "alt": LaunchConfiguration("alt")}],
    )
    camera = Node(
        package="uav_sim", executable="ground_camera", name="ground_camera", output="screen",
        parameters=[{"texture": LaunchConfiguration("texture"),
                     "fov": LaunchConfiguration("fov"),
                     "size": LaunchConfiguration("size"),
                     "obstacles": LaunchConfiguration("obstacles")}],
    )
    detector = Node(
        package="uav_detector", executable="detector_node", name="detector_node", output="screen",
        parameters=[{"backend": LaunchConfiguration("backend"),
                     "model_path": LaunchConfiguration("model_path"),
                     "conf": LaunchConfiguration("conf"),
                     "annotate_topic": LaunchConfiguration("annotate_topic")}],
    )
    servo = Node(
        package="uav_sim", executable="visual_servo", name="visual_servo", output="screen",
        parameters=[{"fov": LaunchConfiguration("fov"),
                     "size": LaunchConfiguration("size"),
                     "target_class": LaunchConfiguration("target_class"),
                     "patrol": LaunchConfiguration("patrol"),
                     "match_dist": LaunchConfiguration("match_dist"),
                     "confirm_hits": LaunchConfiguration("confirm_hits"),
                     "smooth": LaunchConfiguration("smooth"),
                     "arrive_confirm": LaunchConfiguration("arrive_confirm"),
                     "max_range": LaunchConfiguration("max_range"),
                     "min_alt": LaunchConfiguration("min_alt"),
                     "avoid": LaunchConfiguration("avoid"),
                     "obstacles": LaunchConfiguration("obstacles"),
                     "rep_r": LaunchConfiguration("rep_r"),
                     "k_rep": LaunchConfiguration("k_rep"),
                     "tangential": LaunchConfiguration("tangential"),
                     "fixed_target": LaunchConfiguration("fixed_target")}],
    )
    recorder = Node(
        package="uav_sim", executable="patrol_logger", name="patrol_logger", output="screen",
        parameters=[{"out_dir": LaunchConfiguration("out_dir"),
                     "texture": LaunchConfiguration("texture"),
                     "obstacles": LaunchConfiguration("obstacles")}],
    )

    return LaunchDescription(args + [bridge, camera, detector, servo, recorder])
