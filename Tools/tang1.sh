#!/usr/bin/env bash
# Chạy tầng 1 đầy đủ với tối đa N lượt song song (chủ SP 18/10/2026: 2–3 bản cùng lúc).
# Dùng: Tools/tang1.sh <thư mục Backend của worktree> [file log] [đối số run_all, vd --nhanh]
#   MỌI lần chạy tests/run_all.py (kể cả --nhanh) phải đi qua đây để tính slot (chủ SP 24/10, CHỈ THỊ ỔN ĐỊNH 113 v2).
#   Muốn truyền đối số mà không đặt log: dùng "" cho log, vd Tools/tang1.sh wt/Backend "" --nhanh
#   SUN_TANG1_SLOTS=2 (mặc định, TỐI ĐA 2 TOÀN MÁY — chủ SP 23/10 sau OOM; đặt lớn hơn vẫn chỉ 2). Slot 1 = /tmp/sun_run_all.lock (khoá cũ, prompt cũ vẫn tính),
#   slot k>1 = /tmp/sun_run_all.lock<k>. Hết slot thì chờ (tối đa 6 giờ).
# Container tạm trong test đã đặt tên ngẫu nhiên sun_test_<hex>, nên các lượt không đè nhau.
set -u
BE="${1:?Can thu muc Backend cua worktree}"
LOG="${2:-}"; [ -n "$LOG" ] || LOG="$(mktemp -d)/run_all.log"
shift 2 2>/dev/null || shift $#
N="${SUN_TANG1_SLOTS:-2}"
[ "$N" -ge 1 ] 2>/dev/null || N=2
[ "$N" -gt 2 ] && N=2
PY=/home/sun_agent/sun/.venv/bin/python
cd "$BE" || exit 2
het=$(( $(date +%s) + 21600 ))
while :; do
  for k in $(seq 1 "$N"); do
    lk=/tmp/sun_run_all.lock; [ "$k" -gt 1 ] && lk="/tmp/sun_run_all.lock$k"
    exec 9>>"$lk"
    if flock -n 9; then
      echo "tang1: slot $k, log $LOG, doi so: $*" >&2
      "$PY" tests/run_all.py "$@" > "$LOG" 2>&1
      rc=$?
      flock -u 9
      echo "rc=$rc log=$LOG"
      exit $rc
    fi
    exec 9>&-
  done
  [ "$(date +%s)" -ge "$het" ] && { echo "tang1: cho slot qua 6 gio" >&2; exit 3; }
  sleep 30
done
