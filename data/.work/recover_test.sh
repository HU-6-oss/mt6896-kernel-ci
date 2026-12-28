#!/usr/bin/env bash
# 实验：验证 PL_LOG_STORE 的"连续未进安卓"暂停计数，是否只认「从 boot_a 正常启动」，
# 而不认 `fastboot boot` 的 RAM 启动。
#
# 背景：lk-forge 的 AGENTS.md 写"连续 10 次(0xa)未进安卓会暂停落盘；用原厂 boot.img
# 正常进一次系统即可重置计数"。而我之前每次"复位"都是 `fastboot boot z8-dump/boot.img`
# （RAM 启动），如果计数只认正常启动，那我的复位从来没生效过——这能解释
# "连上一版镜像也不再写新记录"。
set -u
TAG=${1:-recover}

echo "== 1) 从 boot_a 正常启动（不是 fastboot boot）=="
fastboot reboot >/dev/null 2>&1 || true
for i in $(seq 1 40); do
  sleep 5
  [ "$(adb devices | grep -c 'device$')" = "0" ] && continue
  B=$(timeout 8 adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r\n')
  if [ "$B" = "1" ]; then echo "boot_completed=1 after $((i*5))s"; break; fi
done
B=$(timeout 8 adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r\n')
[ "$B" = "1" ] || { echo "!! 正常启动没进系统，停"; exit 2; }
echo "让它多待 30s，确保是稳定的一次完整启动"; sleep 30

echo "== 2) 回 bootloader（冷启）=="
adb reboot bootloader >/dev/null 2>&1 || true
SN=""
for i in $(seq 1 30); do
  sleep 2
  SN=$(timeout 5 fastboot devices 2>/dev/null | awk '{print $1}' | head -1)
  [ -n "${SN:-}" ] && { echo "fastboot up after $((i*2))s sn=$SN"; break; }
done
[ -n "${SN:-}" ] || { echo "!! 没进 fastboot"; exit 3; }
export Z8_SN="$SN" MSYS_NO_PATHCONV=1

echo "== 3) 复位后先取一次基线（应无新副本）=="
python tools/expdb_pull.py expdb "expdb/base_$TAG.bin" --offset 0 --len 0x8000000 --quiet >/dev/null 2>&1
python tools/xagr_copies.py "expdb/base_$TAG.bin" 2>/dev/null | tail -3

echo "== 4) RAM 启动 0008 镜像 =="
timeout 45 fastboot boot build-out-fix3/boot_z8.img 2>&1 | grep -E "Sending|Booting|FAILED" || true
sleep 60

echo "== 5) 再取一次，看有没有新 build-id =="
python tools/expdb_pull.py expdb "expdb/after_$TAG.bin" --offset 0 --len 0x8000000 --quiet >/dev/null 2>&1
stat -c %s "expdb/after_$TAG.bin" 2>/dev/null
python tools/xagr_copies.py "expdb/after_$TAG.bin" 2>/dev/null
