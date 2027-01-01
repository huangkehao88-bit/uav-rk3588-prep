#!/bin/bash
tail -12 /var/log/xrdp-sesman.log 2>/dev/null
echo "--- xrdp.log ---"
tail -6 /var/log/xrdp.log 2>/dev/null