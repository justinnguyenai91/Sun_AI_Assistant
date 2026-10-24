#!/usr/bin/env bash
# Chạy tầng 1 đầy đủ với tối đa N lượt song song (chủ SP 18/10/2026: 2–3 bản cùng lúc).
# Dùng: Tools/tang1.sh <thư mục Backend của worktree> [file log] [đối số run_all, vd --nhanh]
#   MỌI lần chạy tests/run_all.py (kể cả --nhanh) phải đi qua đây để tính slot (chủ SP 24/10, CHỈ THỊ ỔN ĐỊNH 113 v2).
#   Muốn truyền đối số mà không đặt log: dùng "" cho log, vd Tools/tang1.sh wt/Backend "" --nhanh
#   SUN_TANG1_SLOTS=2 (mặc định, TỐI ĐA 2 TOÀN MÁY — chủ SP 23/10 sau OOM; đặt lớn hơn vẫn chỉ 2).
# Slot CHUNG với Muse (chủ SP v2 24/10, muse-hop-cat.md mục d/e.6): slot k = /srv/muse/khoa/slot<k> (nhóm muse_share);
#   muse_dev giữ cùng file qua /srv/muse/tools/tang1_muse.sh. Slot 1 giữ thêm /tmp/sun_run_all.lock (khoá cũ, tới 01/11)
#   để lệnh cũ còn khoá trực tiếp file đó vẫn bị tính.
#   Ưu tiên Sun: khi đang CHỜ slot, ghi /srv/muse/khoa/cho.<pid> (làm mới mỗi 30 s); Muse thấy file mới thì không lấy slot.
#   Hết slot thì chờ (tối đa 6 giờ).
# Container tạm trong test đã đặt tên ngẫu nhiên sun_test_<hex>, nên các lượt không đè nhau.
set -u
BE="${1:?Can thu muc Backend cua worktree}"
LOG="${2:-}"; [ -n "$LOG" ] || LOG="$(mktemp -d)/run_all.log"
shift 2 2>/dev/null || shift $#
N="${SUN_TANG1_SLOTS:-2}"
[ "$N" -ge 1 ] 2>/dev/null || N=2
[ "$N" -gt 2 ] && N=2
PY=/home/sun_agent/sun/.venv/bin/python
KHOA=/srv/muse/khoa
[ -w "$KHOA/slot1" ] && [ -w "$KHOA/slot2" ] || { echo "tang1: khong ghi duoc $KHOA/slot1|2 (can nhom muse_share)" >&2; exit 2; }
cd "$BE" || exit 2
CHO="$KHOA/cho.$$"
trap 'rm -f "$CHO"' EXIT
het=$(( $(date +%s) + 21600 ))
while :; do
  for k in $(seq 1 "$N"); do
    exec 9>>"$KHOA/slot$k"
    if flock -n 9; then
      if [ "$k" -eq 1 ]; then
        exec 8>>/tmp/sun_run_all.lock
        flock -n 8 || { flock -u 9; exec 9>&- 8>&-; continue; }
      fi
      rm -f "$CHO"
      echo "tang1: slot $k, log $LOG, doi so: $*" >&2
      "$PY" tests/run_all.py "$@" > "$LOG" 2>&1
      rc=$?
      echo "rc=$rc log=$LOG"
      exit $rc
    fi
    exec 9>&-
  done
  touch "$CHO"
  [ "$(date +%s)" -ge "$het" ] && { echo "tang1: cho slot qua 6 gio" >&2; exit 3; }
  sleep 30
done
