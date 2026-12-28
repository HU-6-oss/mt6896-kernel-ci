#!/usr/bin/env bash
# 一轮完整上机：等构建 → 校验 → 下载 → erase expdb → fastboot boot →
# 等设备离线 → 等人工掉电后重新枚举 → 取日志 → 判据。
#
# 关键前提（PROTOCOL §11 实测）：内核环只在**掉电冷启动**后被 preloader 搬进 expdb。
# 所以脚本会停在"等掉电"，直到设备重新出现。
#
# 用法： ./cycle_device.sh <run_id> <expect_commit_sha8> <tag>
source "$(dirname "$0")/_common.sh"
RUN=${1:?run id}; EXPECT=${2:?commit sha8}; TAG=${3:?tag}
OUT=build-out-$TAG

TAGREL=$(resolve_tag "$RUN" "$EXPECT") || exit $?
echo "release tag = $TAGREL"

rm -rf "$OUT"; mkdir -p "$OUT"
gh release download "$TAGREL" --repo "$REPO" --pattern SHA256SUMS.txt -D "$OUT" --clobber 2>/dev/null || true
gh release download "$TAGREL" --repo "$REPO" --pattern HEAD.txt -D "$OUT" --clobber 2>/dev/null || true
python "$TOOLS/par_fetch.py" "$TAGREL" boot_z8.img "$OUT" --workers 6 2>&1 | tail -1
[ -f "$OUT/boot_z8.img" ] || { echo "!! 没下到镜像"; exit 1; }

echo "== 清空 expdb（只清日志分区）=="
timeout 60 fastboot erase expdb 2>&1 | head -2
echo "== RAM 启动 =="
timeout 45 fastboot boot "$OUT/boot_z8.img" 2>&1 | grep -E "Sending|Booting|FAILED" || true
for i in $(seq 1 20); do sleep 3
  [ "$(timeout 4 fastboot devices 2>/dev/null | wc -l)" = "0" ] && { echo "device offline"; break; }
done
echo "======================================================"
echo "  现在请长按电源键 10 秒强制掉电，再开机"
echo "======================================================"
exec "$(dirname "$0")/wait_and_pull.sh" "$TAG" "${WAIT_SECS:-1800}"
