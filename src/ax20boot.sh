#!/bin/sh
# ax20 loader - lives on /data (always present); the flash bootstrap
# /etc/init.d/ax20run runs it at boot. Programs + startup.txt live on the USB.
# This copies the USB programs into RAM (clean exec perms), puts them on PATH,
# and runs the startup list. Edit this file freely over the network - no serial.
USB=/mnt/sda1
RAM=/tmp/ax20/bin
LOG=/tmp/ax20/boot.log
mkdir -p "$RAM"
echo "=== ax20boot $(date 2>/dev/null) ===" >> "$LOG" 2>&1

# wait up to 20s for the USB share to mount
i=0
while [ ! -d "$USB/bin" ] && [ "$i" -lt 20 ]; do sleep 1; i=$((i+1)); done

# sync USB bin -> RAM and make everything executable (FAT loses the +x bit cleanly here)
if [ -d "$USB/bin" ]; then
  cp -a "$USB"/bin/. "$RAM"/ 2>/dev/null
  chmod -R 755 "$RAM" 2>/dev/null
fi

# add the RAM bin to PATH for login shells (ax20sh runs a login shell -> sources /etc/profile)
grep -q "$RAM" /etc/profile 2>/dev/null || echo "export PATH=\$PATH:$RAM" >> /etc/profile

# run each enabled line of the USB startup list, in the background
if [ -f "$USB/startup.txt" ]; then
  while IFS= read -r line; do
    case "$line" in ''|\#*) continue ;; esac
    echo "run: $line" >> "$LOG" 2>&1
    ( cd /root 2>/dev/null; PATH="$PATH:$RAM"; eval "$line" ) >> "$LOG" 2>&1 &
  done < "$USB/startup.txt"
fi
echo "=== ax20boot done ===" >> "$LOG" 2>&1
