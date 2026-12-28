#!/usr/bin/env bash
# 取证补救：当自动回路里的 pull 失败（多半是 Z8_SN 取到空值，
# expdb_pull.py 回落到 AEE 序列号 0123456789ABCDEF 而对不上 LK 的 10AE4Y0MDE000BL）
# 时，用这个脚本手工补一次。
#
# 用法：  ./repull.sh <tag>
# 产出：  expdb/full_<tag>.bin（必须正好 134217728 字节）+ 三级判据
set -u

TAG=${1:?need tag}
OUT="expdb/full_${TAG}.bin"
WANT=134217728

echo "== 确认设备在 fastboot =="
SN=$(fastboot devices 2>/dev/null | awk '{print $1}' | head -1)
if [ -z "${SN:-}" ]; then
  echo "fastboot 里没有设备，尝试 adb reboot bootloader"
  adb reboot bootloader >/dev/null 2>&1
  for i in $(seq 1 15); do
    sleep 4
    SN=$(fastboot devices 2>/dev/null | awk '{print $1}' | head -1)
    [ -n "${SN:-}" ] && break
  done
fi
if [ -z "${SN:-}" ]; then
  echo "!! 仍无 fastboot 设备。若设备在 Android 里，先 adb reboot bootloader；"
  echo "   若 boot 命令不可用，需冷启动（adb reboot bootloader）后再 fastboot boot。"
  exit 1
fi
echo "序列号 = $SN"
case "$SN" in
  0123456789ABCDEF) echo "!! 这是 AEE 环境的序列号，不是 LK fastboot 的；pull 会失败，停。"; exit 2;;
esac

export Z8_SN="$SN" MSYS_NO_PATHCONV=1
echo "== 取整个 expdb（--offset 0 --len 0x8000000）=="
rm -f "$OUT"
python tools/expdb_pull.py expdb "$OUT" --offset 0 --len 0x8000000 --quiet
SZ=$(stat -c %s "$OUT" 2>/dev/null || echo 0)
echo "大小 = $SZ 字节"
if [ "$SZ" != "$WANT" ]; then
  echo "!! 大小不对（期望 $WANT），这份 dump 不可用"
  exit 3
fi

echo "== 副本清单 =="
python tools/xagr_copies.py "$OUT"
echo "== 三级判据 =="
python tools/xagr_verdict.py "$OUT"
