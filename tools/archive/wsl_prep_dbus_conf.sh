#!/bin/bash
mkdir -p /usr/local/etc
cp /mnt/d/Projects/uav-rk3588-prep/tools/dbus-standalone.conf /usr/local/etc/dbus-standalone.conf
sed -i 's/\r$//' /usr/local/etc/dbus-standalone.conf
echo "standalone conf 已放好:"
ls -la /usr/local/etc/dbus-standalone.conf