"""一条命令起检测节点。

    # 虚拟机（ONNX，CPU）
    ros2 launch uav_detector detect.launch.py \
        model_path:=$HOME/Projects/smoke_rknn/yolo11n_split.onnx backend:=onnx

    # 板上（INT8 RKNN，开 2×2 切片换小目标召回）
    ros2 launch uav_detector detect.launch.py \
        model_path:=$HOME/models/yolo11n_split_int8.rknn backend:=rknn tile:=2
"""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description() -> LaunchDescription:
    args = [
        DeclareLaunchArgument("model_path", description="ONNX 或 RKNN 模型绝对路径"),
        DeclareLaunchArgument("backend", default_value="onnx", description="onnx | rknn"),
        DeclareLaunchArgument("imgsz", default_value="640"),
        DeclareLaunchArgument("conf", default_value="0.25", description="板端从 0.25 起调"),
        DeclareLaunchArgument("iou", default_value="0.45"),
        DeclareLaunchArgument("tile", default_value="0",
                              description="0=整图；2=2×2 切片（召回 +27pt，耗时 ×4）"),
        DeclareLaunchArgument("tile_mode", default_value="grid",
                              description="grid=全部切片；verify=只补跑覆盖不足的格子"),
        DeclareLaunchArgument("min_cover", default_value="0.5",
                              description="verify 模式：格内已被检出框覆盖多少面积才算够了"),
        DeclareLaunchArgument("tile_overlap", default_value="0.2"),
        DeclareLaunchArgument("image_topic", default_value="/camera/image_raw"),
        # 默认不发布带框大图：一帧 0.9 MB，多一次往返就会把回放链路的帧率压掉一半以上。
        # 需要看图就给 annotate_topic:=/detections/image，让 live_view --legacy 去显示。
        DeclareLaunchArgument("annotate_topic", default_value="",
                              description="留空=不发带框图（省一次大图传输）；填话题名则发布"),
    ]
    params = {k: LaunchConfiguration(k) for k in
              ("backend", "model_path", "imgsz", "conf", "iou", "tile", "tile_mode",
               "min_cover", "tile_overlap", "image_topic", "annotate_topic")}

    return LaunchDescription(args + [
        # respawn：节点挂了自动拉起。无人机落地现场没人会去按重启，
        # 检测节点崩一次等于整趟飞行白飞。
        Node(package="uav_detector", executable="detector_node", name="detector_node",
             output="screen", parameters=[params],
             respawn=True, respawn_delay=2.0),
    ])
