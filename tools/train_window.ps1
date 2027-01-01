# GPU 冒烟训练演示窗口
# 目的：在 Windows 桌面开一个能看见的窗口，把"跑的是哪个程序、看的是什么"展示清楚
chcp 65001 | Out-Null
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Host.UI.RawUI.WindowTitle = "VisDrone GPU 训练 | RTX 5060 Ti 8GB | 冒烟 3 epoch"
Set-Location D:\Projects\uav-rk3588-prep
$py = "D:\Projects\.venvs\uav-train\Scripts\python.exe"

Write-Host "################################################################" -ForegroundColor Cyan
Write-Host "#  程序：examples\train_visdrone.py" -ForegroundColor Cyan
Write-Host "#  数据：D:\datasets\visdrone_yolo\data.yaml  (548 张 VisDrone，6 类)" -ForegroundColor Cyan
Write-Host "#  目的：验证这块 8GB 卡能不能真训，吃多少显存、多快" -ForegroundColor Cyan
Write-Host "################################################################" -ForegroundColor Cyan
Write-Host ""
Write-Host "[训练前] GPU 基线状态：" -ForegroundColor Yellow
& nvidia-smi --query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu --format=csv,noheader
Write-Host ""

& $py examples\train_visdrone.py --epochs 3 --batch 4 --imgsz 640 --workers 4 --name smoke_b4

Write-Host ""
Write-Host "################################################################" -ForegroundColor Cyan
Write-Host "#  训练结束，窗口保留，可以上去看 runs\smoke_b4\ 里的图" -ForegroundColor Cyan
Write-Host "################################################################" -ForegroundColor Cyan
