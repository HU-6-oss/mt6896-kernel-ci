#!/usr/bin/env bash
# 一轮上机验证的最小回路（iQOO Z8 / 7.3）。
#
# 用法：  ./run_cycle.sh <run_id> <out_dir_tag>
# 例：    ./run_cycle.sh 52125146210 fix
#
# 铁律：只用 fastboot boot 验证，不写 boot_a，不碰 lk_b/preloader/LK 本体/SLTX 槽包，
#       不进 fastbootd。`boot` 命令只在冷启动注册，所以先 adb reboot bootloader。
#
# 取证：先跑 xagr_copies.py 列副本，按 build-id 认本次构建，再 --off 导出；
#       不要只用 --list 的 #N 判断，也不要只读日志尾部。
set -u

RUN=${1:?need run id}
TAG=${2:?need out dir tag}
REPO=MengWanYu/mt6896-kernel-ci
OUT=build-out-$TAG

echo "== 等 run $RUN =="
for i in $(seq 1 120); do
  S=$(gh run view "$RUN" --repo "$REPO" --json status --jq .status 2>/dev/null)
  [ "$S" = "completed" ] && break
  sleep 15
done
C=$(gh run view "$RUN" --repo "$REPO" --json conclusion --jq .conclusion)
echo "BUILD=$C"
[ "$C" != "success" ] && { echo "构建失败，先看日志"; exit 1; }

echo "== 下载产物（Release 可能被后续构建覆盖，故同时落 HEAD.txt 供核对）=="
rm -rf "$OUT" /tmp/h-"$TAG"; mkdir -p "$OUT"
gh release download z8-boot --repo "$REPO" --pattern HEAD.txt       -D /tmp/h-"$TAG" --clobber 2>/dev/null
gh release download z8-boot --repo "$REPO" --pattern SHA256SUMS.txt -D "$OUT"  --clobber 2>/dev/null
cp /tmp/h-"$TAG"/HEAD.txt "$OUT"/ 2>/dev/null
head -2 "$OUT/HEAD.txt" 2>/dev/null
python tools/par_fetch.py z8-boot boot_z8.img "$OUT" --workers 6 2>&1 | tail -1
ls -l "$OUT/boot_z8.img" || exit 1

echo "== 先用原厂镜像进一次系统，恢复 PL_LOG_STORE 写 expdb 的能力 =="
timeout 40 fastboot boot z8-dump/boot.img 2>&1 | grep -E "Booting|FAILED"
for i in $(seq 1 10); do
  sleep 6
  A=$(adb devices | grep -c "device$")
  [ "$A" != "0" ] && { echo stock_ok; break; }
done
sleep 4
adb reboot bootloader >/dev/null 2>&1
sleep 18

echo "== RAM 启动本轮镜像（不写 boot_a）=="
timeout 40 fastboot boot "$OUT/boot_z8.img" 2>&1 | grep -E "Sending|Booting|FAILED"
sleep 50

echo "== 取整个 expdb 并列出所有副本（按 build-id 认人）=="
SN=$(fastboot devices | awk '{print $1}' | head -1)
export Z8_SN=$SN MSYS_NO_PATHCONV=1
python tools/expdb_pull.py expdb "expdb/full_$TAG.bin" --offset 0 --len 0x8000000 --quiet >/dev/null 2>&1
python tools/xagr_copies.py "expdb/full_$TAG.bin"
