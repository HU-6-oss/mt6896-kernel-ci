#!/usr/bin/env bash
# 掉电后守护：等设备重新出现（fastboot 或 adb），然后取 expdb 并出判据。
# 用于主流程窗口到期后仍能兜住"用户晚一点才按电源键"的情况。
#
# 用法： ./wait_and_pull.sh <tag> [最长等待秒数，默认 1800]
set -u
TAG=${1:?tag}
LIMIT=${2:-1800}
STEP=5
N=$(( LIMIT / STEP ))

echo "== 等设备重新出现（最长 ${LIMIT}s）=="
FB=0; AD=0
for i in $(seq 1 $N); do
  FB=$(timeout 4 fastboot devices 2>/dev/null | wc -l)
  AD=$(timeout 4 adb devices 2>/dev/null | grep -c "device$")
  if [ "$FB" != "0" ] || [ "$AD" != "0" ]; then
    echo "设备出现：fastboot=$FB adb=$AD （等待 $((i*STEP))s）"
    break
  fi
  sleep $STEP
done
if [ "$FB" = "0" ] && [ "$AD" = "0" ]; then
  echo "!! ${LIMIT}s 内设备始终没出现"
  exit 1
fi

# 若在 Android 里，需要切回 bootloader 才能读分区
if [ "$FB" = "0" ]; then
  echo "设备在 Android 侧，切回 bootloader"
  adb reboot bootloader >/dev/null 2>&1 || true
  for i in $(seq 1 40); do
    sleep 2
    FB=$(timeout 4 fastboot devices 2>/dev/null | wc -l)
    [ "$FB" != "0" ] && { echo "fastboot up"; break; }
  done
  [ "$FB" != "0" ] || { echo "!! 没进 fastboot"; exit 2; }
fi

SN=$(timeout 6 fastboot devices 2>/dev/null | awk '{print $1}' | head -1)
echo "sn=$SN"
export Z8_SN="$SN" MSYS_NO_PATHCONV=1
OUT="expdb/full_$TAG.bin"
rm -f "$OUT"
python tools/expdb_pull.py expdb "$OUT" --offset 0 --len 0x8000000 --quiet >/dev/null 2>&1
SZ=$(stat -c %s "$OUT" 2>/dev/null || echo 0)
echo "dump 大小 = $SZ"
[ "$SZ" = "134217728" ] || { echo "!! dump 不完整"; exit 3; }
python tools/xagr_copies.py "$OUT"
echo
python tools/xagr_verdict.py "$OUT"
