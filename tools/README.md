# tools

放长期用的辅助脚本。一次性的调试脚本在 `archive/`，只是留个历史，不用读。

## 留在这一层的

| 文件 | 干什么 | 怎么用 |
|---|---|---|
| `probe_onnx.py` | 扫 onnxruntime 的线程数和图优化档位，找出最快组合 | `python probe_onnx.py` |
| `verify_onnx_equiv.py` | 验证换配置前后输出是否一致，防止「快了但算错了」 | `python verify_onnx_equiv.py` |
| `bench_infer.py` | 三推理后端（ultralytics / ONNX / RKNN）耗时对比 | `python bench_infer.py --n 80`，加 `--json` 存档 |
| `shot_window.py` | 按窗口标题截屏并裁剪，只留目标窗口 | `python shot_window.py Gazebo 输出名` |
| `shot.py` | 全屏截图，早期用，只在 `shot_window.py` 失效时备用 | `python shot.py` |
| `watch_train.py` | tkinter 训练进度窗口。PowerShell 控制台显示 tqdm 必乱码，只能这样看 | `pythonw watch_train.py` |
| `dl_visdrone_train.py` | VisDrone 训练集分段下载器，8 线程 | `python dl_visdrone_train.py` |
| `train_window.ps1` | 起一个独立的训练监控窗口 | `powershell -File train_window.ps1` |
| `wsl-boot.sh` | WSL2 启动脚本：建 runtime dir、起 dbus、起 xrdp | 装在 `/usr/local/bin/`，由 `/etc/wsl.conf` 的 `command=` 调用 |
| `xsession` / `xsession-xfce` / `xsession_gnome` | xrdp 会话启动脚本，xfce 版是当前在用的 | 放 `~/.xsession` |

## archive

138 个文件，全是搭建环境时的一次性调试脚本，命名形如 `wsl_check_xxx.sh`、`wsl_fix_xxx.sh`、`wsl_diag_xxx.sh`。

留着的原因是里面有不少踩坑记录：比如 `wsl_fix_sockdir.sh` 记录了 `/run/xrdp/sockdir` 权限不是 1777 时 xfce4 画不出东西；`wsl_no_systemd.sh` 记录了开 systemd 后装 GNOME 把 dbus socket 弄坏的全过程。真要查某段历史可以翻，但**不要当成能直接跑的脚本**——它们大多硬编码了当时的路径和状态。

环境搭建的完整叙述在 `docs/wsl2-env.md`，比翻这些脚本清楚。
