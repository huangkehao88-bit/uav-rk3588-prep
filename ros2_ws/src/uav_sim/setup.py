from setuptools import setup
from glob import glob

package_name = "uav_sim"

setup(
    name=package_name,
    version="0.1.0",
    packages=[package_name],
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
        ("share/" + package_name + "/launch", glob("launch/*.launch.py")),
        ("share/" + package_name + "/config", glob("config/*.yaml")),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="黄可豪",
    maintainer_email="278046537+huangkehao88-bit@users.noreply.github.com",
    description="SITL 仿真：MAVLink 桥 + 合成俯视相机 + 视觉伺服控制器",
    license="MIT",
    entry_points={
        "console_scripts": [
            "sitl_bridge = uav_sim.sitl_bridge:main",
            "ground_camera = uav_sim.ground_camera:main",
            "visual_servo = uav_sim.visual_servo:main",
            "patrol_logger = uav_sim.patrol_logger:main",
        ],
    },
)

