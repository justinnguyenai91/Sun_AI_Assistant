#!/bin/sh
# prompt_diff.sh <commit_a> <commit_b> — MUSE-PR-BUILD (E39).
# Prints the unified diff of the built system prompt at two commits. Each
# side is exported with git archive into a temp dir and built there with
# that tree's own code and configuration (its PROMPT_BUILD default), so the
# worktree is never touched. Used by the supervisor gate (gs_khoa).
set -eu
if [ $# -ne 2 ]; then
  echo "usage: $0 <commit_a> <commit_b>" >&2
  exit 2
fi
REPO=$(git rev-parse --show-toplevel)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT INT TERM
build_prompt() {
  _commit=$1
  _out=$2
  mkdir -p "$TMP/tree_$_commit"
  git -C "$REPO" archive "$_commit" | tar -x -C "$TMP/tree_$_commit"
  (cd "$TMP/tree_$_commit/Backend" && python3 - "$_out" <<'PYEOF'
import sys
sys.path.insert(0, ".")
out_path = sys.argv[1]
try:
    from app.planner import tool_selector as ts
    msgs = ts._build_messages("san luong hom nay?", {}, "vi", khung=True, thoi_gian=True)
    text = msgs[0]["content"]
except Exception as exc:  # old trees may predate pieces of the builder
    text = "BUILD FAILED: %r" % (exc,)
with open(out_path, "w", encoding="utf-8") as f:
    f.write(text)
PYEOF
  )
}
build_prompt "$1" "$TMP/a.txt"
build_prompt "$2" "$TMP/b.txt"
diff -u --label "prompt@$1" --label "prompt@$2" "$TMP/a.txt" "$TMP/b.txt" || true
