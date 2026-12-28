#!/usr/bin/env bash
# 一轮上机验证回路 v2（iQOO Z8 / 7.3）。
#
# 相比 v1 的三处改进：
#   1. 等待预算 80 分钟（v1 是 25 分钟，三份并发全量编译时不够，会误判成"构建失败"）；
#   2. 下载后核对 Release 的 HEAD.txt 是否就是本次 run 的 commit，
#      不一致就停下不发车（Release 资产会被后续构建覆盖，盲发车会测错镜像）；
#   3. 结束直接跑 tools/xagr_verdict.py 出三级判据，不用手工 grep。
#
# 用法：  ./run_cycle_v2.sh <run_id> <tag> <expect_commit_sha8>
#
# 铁律：只用 fastboot boot；不写 boot_a；不碰 lk_b/preloader/LK 本体/SLTX 槽包；禁 fastbootd。
set -u

RUN=${1:?need run id}
TAG=${2:?need tag}
EXPECT=${3:?need expected commit (8 hex)}
REPO=MengWanYu/mt6896-kernel-ci
OUT=build-out-$TAG

echo "== 等 run $RUN 完成（上限 80 分钟）=="
for i in $(seq 1 320); do
  S=$(gh run view "$RUN" --repo "$REPO" --json status --jq .status 2>/dev/null)
  [ "$S" = "completed" ] && break
  sleep 15
done
S=$(gh run view "$RUN" --repo "$REPO" --json status --jq .status 2>/dev/null)
if [ "$S" != "completed" ]; then
  echo "!! 等待超时，run 仍为 $S —— 不是构建失败，是预算不够，继续等下一次"
  exit 3
fi
C=$(gh run view "$RUN" --repo "$REPO" --json conclusion --jq .conclusion)
SHA=$(gh run view "$RUN" --repo "$REPO" --json headSha --jq .headSha)
echo "BUILD=$C  headSha=${SHA:0:8}"
[ "$C" != "success" ] && { echo "!! 构建真失败了，先看日志"; exit 1; }
case "$SHA" in "$EXPECT"*) ;; *) echo "!! run 的 commit ${SHA:0:8} 与预期 $EXPECT 不符"; exit 4;; esac

echo "== 下载产物 =="
rm -rf "$OUT" /tmp/h-"$TAG"; mkdir -p "$OUT"
gh release download z8-boot --repo "$REPO" --pattern HEAD.txt       -D /tmp/h-"$TAG" --clobber 2>/dev/null
gh release download z8-boot --repo "$REPO" --pattern SHA256SUMS.txt -D "$OUT"        --clobber 2>/dev/null
cp /tmp/h-"$TAG"/HEAD.txt "$OUT"/ 2>/dev/null
echo "--- HEAD.txt ---"; cat "$OUT/HEAD.txt" 2>/dev/null | head -4
if [ -f "$OUT/HEAD.txt" ] && ! grep -qi "$EXPECT" "$OUT/HEAD.txt"; then
  echo "!! Release 里的 HEAD.txt 不含 $EXPECT —— 资产已被后续构建覆盖，发车会测错镜像，停。"
  exit 2
fi
python tools/par_fetch.py z8-boot boot_z8.img "$OUT" --workers 6 2>&1 | tail -1
[ -f "$OUT/boot_z8.img" ] || { echo "!! 没下到 boot_z8.img"; exit 1; }
sha256sum "$OUT/boot_z8.img"

echo "== 基线复位：原厂镜像进一次系统（恢复 PL_LOG_STORE 写 expdb）=="
timeout 45 fastboot boot z8-dump/boot.img 2>&1 | grep -E "Booting|FAILED|unknown" || true
for i in $(seq 1 12); do
  sleep 6
  [ "$(adb devices | grep -c 'device$')" != "0" ] && { echo stock_ok; break; }
done
sleep 4
adb reboot bootloader >/dev/null 2>&1
sleep 20

echo "== RAM 启动本次镜像（不写 boot_a）=="
BOOTOUT=$(timeout 45 fastboot boot "$OUT/boot_z8.img" 2>&1)
echo "$BOOTOUT" | grep -E "Sending|Booting|FAILED|unknown" || true
case "$BOOTOUT" in
  *"unknown command"*|*"FAILED"*) echo "!! boot 命令不可用（多半是热复位没注册）——需冷启动后重来"; exit 5;;
esac
sleep 55

echo "== 取整个 expdb（--offset 0 --len 0x8000000）并判三级判据 =="
SN=$(fastboot devices | awk '{print $1}' | head -1)
export Z8_SN=$SN MSYS_NO_PATHCONV=1
python tools/expdb_pull.py expdb "expdb/full_$TAG.bin" --offset 0 --len 0x8000000 --quiet >/dev/null 2>&1
python tools/xagr_verdict.py "expdb/full_$TAG.bin"
