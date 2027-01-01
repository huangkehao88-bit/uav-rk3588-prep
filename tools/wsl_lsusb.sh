#!/bin/bash
lsusb
echo "--- dmesg 尾部 ---"
dmesg 2>/dev/null | tail -6