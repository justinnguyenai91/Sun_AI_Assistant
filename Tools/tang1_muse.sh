#!/usr/bin/env bash
# Giữ slot tầng 1 CHUNG toàn máy cho muse_dev rồi chạy lệnh (chủ SP v2/v3 24/10, muse-hop-cat.md mục d).
# Cài ở /srv/muse/tools/tang1_muse.sh (bản gốc: Tools/tang1_muse.sh trên sun/job — sửa ở đó rồi chép lại).
# Dùng (muse_dev): /srv/muse/tools/tang1_muse.sh <lệnh> [đối số...]
#   vd: /srv/muse/tools/tang1_muse.sh .venv/bin/python tests/run_all.py --nhanh
#       /srv/muse/tools/tang1_muse.sh .venv/bin/python tests/test_build_core.py
#   MỌI lượt run_all và MỌI bộ test dùng docker của Muse phải đi qua đây.
# Luật:
#   - Tối đa 2 lượt toàn máy: slot = /srv/muse/khoa/slot1|slot2, chung với Tools/tang1.sh của sun_agent.
#   - Muse NHƯỜNG: còn file /srv/muse/khoa/cho.* mới (< 120 s — Sun đang chờ slot) thì không lấy slot.
#   - /proc/loadavg 1 phút > 44 thì chờ.
#   - Chờ tối đa 6 giờ rồi bỏ (mã 3).
set -u
[ $# -ge 1 ] || { echo "Dung: tang1_muse.sh <lenh> [doi so...]" >&2; exit 2; }
KHOA=/srv/muse/khoa
het=$(( $(date +%s) + 21600 ))
sun_dang_cho() {
  local f
  for f in "$KHOA"/cho.*; do
    [ -e "$f" ] || continue
    [ $(( $(date +%s) - $(stat -c %Y "$f") )) -lt 120 ] && return 0
  done
  return 1
}
while :; do
  tai=$(cut -d' ' -f1 /proc/loadavg); tai=${tai%.*}
  if ! sun_dang_cho && [ "$tai" -le 44 ]; then
    for k in 1 2; do
      exec 9>>"$KHOA/slot$k"
      if flock -n 9; then
        echo "tang1_muse: slot $k, lenh: $*" >&2
        "$@"
        rc=$?
        echo "tang1_muse: rc=$rc" >&2
        exit $rc
      fi
      exec 9>&-
    done
  fi
  [ "$(date +%s)" -ge "$het" ] && { echo "tang1_muse: cho slot qua 6 gio" >&2; exit 3; }
  sleep 30
done
