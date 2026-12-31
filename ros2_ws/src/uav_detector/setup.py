from glob import glob
import os

from setuptools import find_packages, setup

package_name = "uav_detector"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", [os.path.join("resource", package_name)]),
        (os.path.join("share", package_name), ["package.xml"]),
        (os.path.join("share", package_name, "launch"), glob("launch/*.launch.py")),
        (os.path.join("share", package_name, "config"), glob("config/*.yaml")),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="黄可豪",
    maintainer_email="278046537+huangkehao88-bit@users.noreply.github.com",
    description="无人机目标检测节点（ONNX / RKNN INT8 双后端 + 切片推理）",
    license="MIT",
    entry_points={
        "console_scripts": [
            "detector_node = uav_detector.detector_node:main",
        ],
    },
)
