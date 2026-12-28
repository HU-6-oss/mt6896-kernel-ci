#!/usr/bin/env bash
# 构建完成的即时预检：只读 Release，不碰设备。
# 用法： ./preflight.sh <run_id> <expect_commit_sha8> [需要核对的 CONFIG 符号...]
source "$(dirname "$0")/_common.sh"
RUN=${1:?need run id}; EXPECT=${2:?need commit sha8}; shift 2
SYMS=${*:-}

echo "== 等 run $RUN =="
for i in $(seq 1 400); do
  S=$(gh run view "$RUN" --repo "$REPO" --json status --jq .status 2>/dev/null)
  [ "$S" = "completed" ] && break; sleep 15
done
C=$(gh run view "$RUN" --repo "$REPO" --json conclusion --jq .conclusion)
SHA=$(gh run view "$RUN" --repo "$REPO" --json headSha --jq .headSha)
echo "BUILD=$C  headSha=${SHA:0:8}"
if [ "$C" != "success" ]; then
  JOB=$(gh run view "$RUN" --repo "$REPO" --json jobs --jq '.jobs[0].databaseId')
  gh api --allow-escape-sequences "repos/$REPO/actions/jobs/$JOB/logs" 2>/dev/null | tr -d '\r' \
    | grep -E "error:|undefined symbol|No rule to make" | head -12
  exit 1
fi
case "$SHA" in "$EXPECT"*) ;; *) echo "!! commit 不符"; exit 4;; esac

TAG=$(resolve_tag "$RUN" "$EXPECT") || exit $?
D=".work/rel-$RUN"; rm -rf "$D"; mkdir -p "$D"
gh release download "$TAG" --repo "$REPO" --pattern out.config -D "$D" --clobber 2>/dev/null
echo "== 关键 CONFIG =="
grep -E "^CONFIG_(MTK_SCPSYS|PM_GENERIC_DOMAINS|COMMON_CLK_MT6895)" "$D/out.config" 2>/dev/null | head -20
if [ -n "$SYMS" ]; then
  echo "== 指定符号判定 =="; ok=1
  for s in $SYMS; do v=$(grep -E "^$s=" "$D/out.config" | cut -d= -f2); printf "  %-42s %s\n" "$s" "${v:-<缺失>}"; [ "$v" = "y" ] || ok=0; done
  [ "$ok" = 1 ] && echo "PREFLIGHT=PASS" || { echo "PREFLIGHT=FAIL"; exit 5; }
fi
echo "tag=$TAG"
