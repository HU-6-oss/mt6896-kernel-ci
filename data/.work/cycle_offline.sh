#!/usr/bin/env bash
# 一轮完整上机：等构建 → 下载校验 → erase expdb → fastboot boot →
# 等设备离线 → 等人工掉电后重新枚举 → 取日志 → 判据
#
# 关键前提（台账 §11 实测）：内核的 XAGR 环只在**掉电冷启动**后被 preloader 搬进 expdb。
# 所以脚本会停在"等掉电"那一步，直到设备重新出现。
#
# 用法： ./cycle_offline.sh <run_id> <expect_commit_sha8> <tag>
set -u
RUN=${1:?run id}
EXPECT=${2:?commit sha8}
TAG=${3:?tag}
REPO=MengWanYu/mt6896-kernel-ci
OUT=build-out-$TAG

echo "== 1) 等构建 $RUN =="
for i in $(seq 1 400); do
  S=$(gh run view "$RUN" --repo "$REPO" --json status --jq .status 2>/dev/null)
  [ "$S" = "completed" ] && break
  sleep 15
done
S=$(gh run view "$RUN" --repo "$REPO" --json status --jq .status 2>/dev/null)
[ "$S" = "completed" ] || { echo "!! 等待超时"; exit 3; }
C=$(gh run view "$RUN" --repo "$REPO" --json conclusion --jq .conclusion)
SHA=$(gh run view "$RUN" --repo "$REPO" --json headSha --jq .headSha)
echo "BUILD=$C headSha=${SHA:0:8}"
[ "$C" != "success" ] && {
  JOB=$(gh run view "$RUN" --repo "$REPO" --json jobs --jq '.jobs[0].databaseId')
  gh api --allow-escape-sequences "repos/$REPO/actions/jobs/$JOB/logs" 2>/dev/null \
    | tr -d '\r' | grep -E "error:|undefined symbol" | head -12
  exit 1; }
case "$SHA" in "$EXPECT"*) ;; *) echo "!! commit 不符：${SHA:0:8} vs $EXPECT"; exit 4;; esac

echo "== 2) 下载并校验 =="
rm -rf "$OUT" /tmp/h-$TAG; mkdir -p "$OUT"
gh release download z8-boot --repo "$REPO" --pattern HEAD.txt -D /tmp/h-$TAG --clobber 2>/dev/null
cp /tmp/h-$TAG/HEAD.txt "$OUT"/ 2>/dev/null
grep -qi "$EXPECT" "$OUT/HEAD.txt" 2>/dev/null || { echo "!! Release 资产不是本次构建"; exit 2; }
python tools/par_fetch.py z8-boot boot_z8.img "$OUT" --workers 6 2>&1 | tail -1
[ -f "$OUT/boot_z8.img" ] || { echo "!! 没下到镜像"; exit 1; }

echo "== 3) 清空 expdb（只清日志分区）=="
gh release download z8-boot --repo "$REPO" --pattern SHA256SUMS.txt -D "$OUT" --clobber 2>/dev/null
timeout 60 fastboot erase expdb 2>&1 | head -2

echo "== 4) RAM 启动本次镜像 =="
timeout 45 fastboot boot "$OUT/boot_z8.img" 2>&1 | grep -E "Sending|Booting|FAILED" || true

echo "== 5) 等设备离线（内核接管）=="
for i in $(seq 1 20); do
  sleep 3
  FB=$(timeout 4 fastboot devices 2>/dev/null | wc -l)
  [ "$FB" = "0" ] && { echo "device offline after $((i*3))s"; break; }
done

echo "======================================================"
echo "  现在请长按电源键 10 秒强制掉电，再开机"
echo "  脚本会在 10 分钟内自动等到设备重新出现并取日志"
echo "======================================================"
for i in $(seq 1 200); do
  sleep 3
  FB=$(timeout 4 fastboot devices 2>/dev/null | wc -l)
  AD=$(timeout 4 adb devices 2>/dev/null | grep -c "device$")
  if [ "$FB" != "0" ] || [ "$AD" != "0" ]; then
    echo "设备回来了：fastboot=$FB adb=$AD （等待 $((i*3))s）"
    break
  fi
done

echo "== 6) 取整个 expdb 并判据 =="
SN=$(timeout 6 fastboot devices 2>/dev/null | awk '{print $1}' | head -1)
if [ -z "${SN:-}" ]; then echo "!! 设备不在 fastboot，无法读分区（若在 Android 里请 adb reboot bootloader）"; exit 6; fi
export Z8_SN="$SN" MSYS_NO_PATHCONV=1
rm -f "expdb/full_$TAG.bin"
python tools/expdb_pull.py expdb "expdb/full_$TAG.bin" --offset 0 --len 0x8000000 --quiet >/dev/null 2>&1
SZ=$(stat -c %s "expdb/full_$TAG.bin" 2>/dev/null || echo 0)
echo "dump 大小 = $SZ"
[ "$SZ" = "134217728" ] || { echo "!! dump 不完整"; exit 5; }
python tools/xagr_copies.py "expdb/full_$TAG.bin"
echo
python tools/xagr_verdict.py "expdb/full_$TAG.bin"
