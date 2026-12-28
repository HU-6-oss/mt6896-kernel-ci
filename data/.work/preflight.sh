#!/usr/bin/env bash
# 构建完成的即时预检：确认 Release 资产就是本次 run，且配置符号真的落地。
# 只读 Release，不碰设备。
#
# 用法：  ./preflight.sh <run_id> <expect_commit_sha8>
set -u

RUN=${1:?need run id}
EXPECT=${2:?need expected commit sha8}
REPO=MengWanYu/mt6896-kernel-ci
D=.work/rel-$RUN

echo "== 等 run $RUN =="
for i in $(seq 1 400); do
  S=$(gh run view "$RUN" --repo "$REPO" --json status --jq .status 2>/dev/null)
  [ "$S" = "completed" ] && break
  sleep 15
done
C=$(gh run view "$RUN" --repo "$REPO" --json conclusion --jq .conclusion)
SHA=$(gh run view "$RUN" --repo "$REPO" --json headSha --jq .headSha)
echo "BUILD=$C  headSha=${SHA:0:8}"
if [ "$C" != "success" ]; then
  JOB=$(gh run view "$RUN" --repo "$REPO" --json jobs --jq '.jobs[0].databaseId')
  echo "-- 失败步骤 --"
  gh run view "$RUN" --repo "$REPO" --json jobs --jq '.jobs[0].steps[] | select(.conclusion=="failure") | "\(.number) \(.name)"'
  echo "-- 编译错误（前 15 条）--"
  gh api --allow-escape-sequences "repos/$REPO/actions/jobs/$JOB/logs" 2>/dev/null \
    | tr -d '\r' | grep -E "error:|undefined symbol|No rule to make" | head -15
  exit 1
fi

rm -rf "$D"; mkdir -p "$D"
gh release download z8-boot --repo "$REPO" --pattern HEAD.txt   -D "$D" --clobber 2>/dev/null
gh release download z8-boot --repo "$REPO" --pattern out.config -D "$D" --clobber 2>/dev/null

echo "== HEAD.txt =="
cat "$D/HEAD.txt" 2>/dev/null
if [ -f "$D/HEAD.txt" ] && ! grep -qi "$EXPECT" "$D/HEAD.txt"; then
  echo "!! Release 的 HEAD.txt 不含 $EXPECT —— 资产已被后续构建覆盖"
  exit 2
fi

echo "== 关键符号（期望 5 个 CAM/MMSYS/IMG/MDPSYS/VCODEC 都是 =y）=="
grep -E "CONFIG_COMMON_CLK_MT6895_|CONFIG_MTK_SCPSYS=|CONFIG_MTK_SCPSYS_PM_DOMAINS=|CONFIG_PM_GENERIC_DOMAINS" "$D/out.config" 2>/dev/null

echo "== 判定 =="
ok=1
for s in CAM MMSYS IMG MDPSYS VCODEC MMINFRA; do
  v=$(grep -E "^CONFIG_COMMON_CLK_MT6895_${s}=" "$D/out.config" | cut -d= -f2)
  printf "  %-8s = %s\n" "$s" "${v:-<缺失>}"
  [ "$v" = "y" ] || ok=0
done
if [ "$ok" = "1" ]; then
  echo "PREFLIGHT=PASS —— 6 个 provider 驱动全部内建，可以发车"
else
  echo "PREFLIGHT=FAIL —— 仍有驱动不是 =y，先查为什么，不要发车"
fi
