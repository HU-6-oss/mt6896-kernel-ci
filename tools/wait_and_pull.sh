#!/usr/bin/env bash
# 掉电后守护：等设备重新出现（fastboot 或 adb），然后取 expdb 并出判据。
# 用法： ./wait_and_pull.sh <tag> [最长等待秒数，默认 1800]
source "$(dirname "$0")/_common.sh"
TAG=${1:?tag}; LIMIT=${2:-1800}; STEP=5
echo "== 等设备重新出现（最长 ${LIMIT}s）=="
FB=0; AD=0
for i in $(seq 1 $(( LIMIT / STEP ))); do
  FB=$(timeout 4 fastboot devices 2>/dev/null | wc -l); AD=$(timeout 4 adb devices 2>/dev/null | grep -c "device$")
  if [ "$FB" != "0" ] || [ "$AD" != "0" ]; then echo "设备出现：fastboot=$FB adb=$AD（等待 $((i*STEP))s）"; break; fi
  sleep $STEP
done
[ "$FB" = "0" ] && [ "$AD" = "0" ] && { echo "!! ${LIMIT}s 内未出现"; exit 1; }
if [ "$FB" = "0" ]; then
  echo "设备在 Android 侧，切回 bootloader"; adb reboot bootloader >/dev/null 2>&1 || true
  for i in $(seq 1 40); do sleep 2; FB=$(timeout 4 fastboot devices 2>/dev/null | wc -l); [ "$FB" != "0" ] && break; done
  [ "$FB" != "0" ] || { echo "!! 没进 fastboot"; exit 2; }
fi
exec "$(dirname "$0")/repull.sh" "$TAG"
