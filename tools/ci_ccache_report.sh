#!/usr/bin/env bash
# 对比若干次 CI 构建的 ccache 命中与关键步骤耗时。
#
# 为什么需要：ccache 接不接得上、提速多少只能看实测。手工翻日志很容易只看到
# "编译 5 分钟"就下结论，而真正有用的是 Hits/Misses 与"配置"步骤是否通过。
#
# 用法： ./tools/ci_ccache_report.sh <run_id> [run_id ...]
set -u
REPO=MengWanYu/mt6896-kernel-ci

[ $# -ge 1 ] || { sed -n '2,7p' "$0"; exit 2; }

for RUN in "$@"; do
  echo "=============================================================="
  C=$(gh run view "$RUN" --repo "$REPO" --json conclusion --jq '.conclusion // "-"' 2>/dev/null)
  SHA=$(gh run view "$RUN" --repo "$REPO" --json headSha --jq '.headSha[0:8]' 2>/dev/null)
  TS=$(gh run view "$RUN" --repo "$REPO" --json createdAt --jq '.createdAt' 2>/dev/null)
  echo "run=$RUN  commit=$SHA  created=$TS  conclusion=$C"

  gh run view "$RUN" --repo "$REPO" --json jobs -q '
    .jobs[0].steps[] | select(.name|test("配置|编译 Image.gz|恢复 ccache|产物指纹")) |
    "  \(.name)\t\(.status)\t\((.startedAt // "-")) -> \((.completedAt // "-"))"' 2>/dev/null

  JOB=$(gh run view "$RUN" --repo "$REPO" --json jobs --jq '.jobs[0].databaseId' 2>/dev/null)
  [ -n "${JOB:-}" ] || continue
  LOG=$(gh api --allow-escape-sequences "repos/$REPO/actions/jobs/$JOB/logs" 2>/dev/null | tr -d '\r')
  [ -n "$LOG" ] || { echo "  (日志尚不可取：job 未结束)"; continue; }

  # 日志里既有 ANSI 颜色，也有 workflow 回显的命令行；先去掉这两类噪声再挑关键行
  CLEAN=$(printf '%s\n' "$LOG" | sed -e 's/\x1b\[[0-9;]*m//g' -e 's/^[0-9T:.Z-]* //' \
              | grep -v '##\[group\]' | grep -v '^[[:space:]]*echo ')

  echo "  -- ccache --"
  printf '%s\n' "$CLEAN" | grep -E "使用 ccache|cache-hit =|Cacheable calls|Hits:|Misses:" | head -10 || true
  echo "  -- 钉树 --"
  printf '%s\n' "$CLEAN" | grep -E "钉住的 tree sha|检出成功|^tree sha =" | head -4 || true
done
