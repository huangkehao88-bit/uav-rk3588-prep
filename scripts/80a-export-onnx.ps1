# 训练完之后的精度重测（Windows 侧）：导出 ONNX + 拆输出头，然后交给 WSL2 跑量化对比。
#
# 用法：
#   powershell -File scripts\80a-export-onnx.ps1
#   powershell -File scripts\80a-export-onnx.ps1 -Run full_b12_100e
#   powershell -File scripts\80a-export-onnx.ps1 -SkipWsl     # 只导出，不接着跑 WSL2
#
# 为什么分两个脚本：导出要 torch（只有 Windows 有），量化要 rknn-toolkit2（只有 WSL2 有）。
# 在 Windows 上跑 bench_matrix.py 会直接 ModuleNotFoundError: No module named 'rknn'。

param(
    [string]$Run = "full_b12_100e",
    [string]$ValDir = "D:\datasets\visdrone_yolo\images\val",
    [string]$MosaicDir = "D:\datasets\mosaic_eval",
    [switch]$SkipWsl
)

$ErrorActionPreference = "Stop"
$Repo = "D:\Projects\uav-rk3588-prep"
$PY   = "D:\Projects\.venvs\uav-train\Scripts\python.exe"
$W    = Join-Path $Repo "runs\$Run\weights\best.pt"
$O    = Join-Path $Repo "runs\$Run\onnx"
$Ref  = Join-Path $Repo "runs\$Run\refs.json"

Set-Location $Repo

Write-Host "=============================================="
Write-Host " 导出 ONNX：run=$Run"
Write-Host "=============================================="

# ---- 前置检查 ----
if (-not (Test-Path -LiteralPath $W)) {
    Write-Host "!! 找不到权重 $W" -ForegroundColor Red
    Write-Host "   训练还没跑完？先看 runs\$Run\results.csv 到第几代了。"
    exit 1
}

# 关键：best.pt 每代都会更新，光看它存不存在会误判成"训练已结束"。
# 真正的判据是训练进程还在不在。
$csvPath  = Join-Path $Repo "runs\$Run\results.csv"
$doneEpoch = 0
if (Test-Path -LiteralPath $csvPath) {
    $doneEpoch = (Get-Content -LiteralPath $csvPath).Count - 1
}

$trainProc = Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*train_visdrone*" }

if ($trainProc) {
    Write-Host "!! 训练进程还在跑（PID $($trainProc.ProcessId -join ',')，已完成 $doneEpoch 代）" -ForegroundColor Red
    Write-Host "   现在跑重测只能拿到中间权重，数字作废，而且会和训练抢 CPU。" -ForegroundColor Red
    Write-Host "   等训练结束再来。进度看 runs\$Run\results.csv。" -ForegroundColor Yellow
    exit 1
}

# 进程没了但代数明显偏少，多半是中途崩了
if ((Test-Path -LiteralPath $csvPath) -and ($doneEpoch -lt 10)) {
    Write-Host "!! 训练只完成 $doneEpoch 代就退出了，可能中途崩过" -ForegroundColor Red
    Write-Host "   看 runs\train_full_b12.log 末尾有没有 traceback。" -ForegroundColor Yellow
    exit 1
}

$sizeMB = [math]::Round((Get-Item -LiteralPath $W).Length / 1MB, 2)
Write-Host "权重 : $W ($sizeMB MB)"
Write-Host "状态 : 训练已结束，共 $doneEpoch 代" -ForegroundColor Green
Write-Host "测试 : $ValDir"
Write-Host ""

New-Item -ItemType Directory -Force -Path $O | Out-Null

# ---- D1：导出四个分辨率的 ONNX + 基准 refs + 拼图 ----
Write-Host "---- D1 导出 ONNX + refs + 拼图 ----" -ForegroundColor Cyan
& $PY examples\make_ref.py --weights $W --test $ValDir --out-dir $O --ref $Ref --mosaic-dir $MosaicDir --mosaic-groups 10
if ($LASTEXITCODE -ne 0) {
    Write-Host "!! make_ref.py 失败" -ForegroundColor Red
    exit $LASTEXITCODE
}

# ---- D2：每个分辨率拆输出头（nc=6，VisDrone 是 6 类）----
Write-Host ""
Write-Host "---- D2 拆输出头（--nc 6）----" -ForegroundColor Cyan
foreach ($s in 640, 512, 416, 320) {
    $src = Join-Path $O "best_$s.onnx"
    if (-not (Test-Path -LiteralPath $src)) {
        Write-Host "!! 缺 $src，跳过 $s" -ForegroundColor Yellow
        continue
    }
    & $PY examples\split_yolo_head.py --src $src --nc 6
    if ($LASTEXITCODE -ne 0) {
        Write-Host "!! 拆 $s 失败" -ForegroundColor Red
        exit $LASTEXITCODE
    }
}

Write-Host ""
Write-Host "导出完成，产物在 $O" -ForegroundColor Green
Get-ChildItem -LiteralPath $O -Filter "*.onnx" | Select-Object Name, @{n = 'MB'; e = { [math]::Round($_.Length / 1MB, 2) } } | Format-Table -AutoSize

if ($SkipWsl) {
    Write-Host "已跳过 WSL2 部分。要跑量化对比：bash scripts/80b-retest.sh $Run"
    exit 0
}

# ---- 交给 WSL2 ----
Write-Host ""
Write-Host "---- 交给 WSL2 跑量化对比 ----" -ForegroundColor Cyan
# 注意：不要把带引号的长命令塞给 wsl，会被撕碎。执行已写好的 .sh 文件。
wsl -d Ubuntu-22.04 -- bash /mnt/d/Projects/uav-rk3588-prep/scripts/80b-retest.sh $Run
exit $LASTEXITCODE
