#!/usr/bin/env bash
# 取证补救：pull 失败时（常见原因：Z8_SN 为空，expdb_pull 回落 AEE 序列号）手工补一次。
# 用法： ./repull.sh <tag>
source "$(dirname "$0")/_common.sh"
TAG=${1:?need tag}; OUT="expdb/full_$TAG.bin"; WANT=134217728

SN=$(fastboot devices 2>/dev/null | awk '{print $1}' | head -1)
if [ -z "${SN:-}" ]; then
  echo "fastboot 无设备，尝试 adb reboot bootloader"; adb reboot bootloader >/dev/null 2>&1
  for i in $(seq 1 15); do sleep 4; SN=$(fastboot devices 2>/dev/null | awk '{print $1}' | head -1); [ -n "${SN:-}" ] && break; done
fi
[ -n "${SN:-}" ] || { echo "!! 仍无 fastboot 设备"; exit 1; }
case "$SN" in 0123456789ABCDEF) echo "!! 这是 AEE 序列号，不是 LK fastboot 的"; exit 2;; esac
echo "序列号 = $SN"
export Z8_SN="$SN" MSYS_NO_PATHCONV=1
rm -f "$OUT"
python "$PULL" expdb "$OUT" --offset 0 --len 0x8000000 --quiet
SZ=$(stat -c %s "$OUT" 2>/dev/null || echo 0); echo "大小 = $SZ"
[ "$SZ" = "$WANT" ] || { echo "!! dump 不完整"; exit 3; }
python "$TOOLS/xagr_copies.py" "$OUT"; echo
python "$TOOLS/xagr_verdict.py" "$OUT"
