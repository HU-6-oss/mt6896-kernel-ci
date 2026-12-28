#!/usr/bin/env bash
# 上机回路 v3：修正 v2 的两个缺陷
#   1. 原厂复位只等 adb 出现（~12s）不够，要等到 sys.boot_completed=1，
#      否则 PL_LOG_STORE 的"连续未进系统"计数没复位，新内核的日志根本不会写进 expdb
#      （症状：dump 里没有新 build-id，最新还是上一轮的）
#   2. adb reboot bootloader 后固定睡 20s 太薄（实测 18s），改为轮询等 fastboot
#
# 用法： ./run_cycle_v3.sh <img_path> <tag> <expect_buildid_prefix>
set -u
IMG=${1:?need image path}
TAG=${2:?need tag}
EXPECT=${3:-}

echo "== 1) 原厂复位：等到 boot_completed=1 =="
timeout 45 fastboot boot z8-dump/boot.img 2>&1 | grep -E "Booting|FAILED" || true
for i in $(seq 1 30); do
  sleep 5
  [ "$(adb devices | grep -c 'device$')" = "0" ] && continue
  B=$(timeout 8 adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r\n')
  if [ "$B" = "1" ]; then echo "boot_completed=1 after $((i*5))s"; break; fi
done
B=$(timeout 8 adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r\n')
[ "$B" = "1" ] || { echo "!! 原厂系统没起来，复位不可靠，停"; exit 2; }

echo "== 2) 冷启进 bootloader（轮询，不固定睡） =="
adb reboot bootloader >/dev/null 2>&1 || true
SN=""
for i in $(seq 1 30); do
  sleep 2
  SN=$(timeout 5 fastboot devices 2>/dev/null | awk '{print $1}' | head -1)
  [ -n "${SN:-}" ] && { echo "fastboot up after $((i*2))s, sn=$SN"; break; }
done
[ -n "${SN:-}" ] || { echo "!! 没进 fastboot"; exit 3; }

echo "== 3) RAM 启动新镜像 =="
OUT=$(timeout 45 fastboot boot "$IMG" 2>&1)
echo "$OUT" | grep -E "Sending|Booting|FAILED|unknown" || true
case "$OUT" in *"unknown command"*|*FAILED*) echo "!! boot 不可用，需冷启动重来"; exit 4;; esac
sleep 55

echo "== 4) 取整个 expdb 并判据 =="
export Z8_SN="$SN" MSYS_NO_PATHCONV=1
OUTF="expdb/full_$TAG.bin"
rm -f "$OUTF"
python tools/expdb_pull.py expdb "$OUTF" --offset 0 --len 0x8000000 --quiet >/dev/null 2>&1
SZ=$(stat -c %s "$OUTF" 2>/dev/null || echo 0)
echo "dump 大小 = $SZ"
[ "$SZ" = "134217728" ] || { echo "!! dump 不完整"; exit 5; }
python tools/xagr_copies.py "$OUTF"
echo
python tools/xagr_verdict.py "$OUTF"
