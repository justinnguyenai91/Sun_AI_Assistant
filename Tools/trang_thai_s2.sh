#!/usr/bin/env bash
# Trang thai S2 trong <=30 dong (CHI-THI-MUSE-TOKEN-2610 B3): agent, Muse, khe tang 1, prod.
# Moi luot dieu phoi chi chay lenh nay. Chi doc, khong sua gi.
# Dung: Tools/trang_thai_s2.sh [thu_muc_task_agent]
TASKS="${1:-/tmp/claude-1002/-home-sun-agent/7735ddb4-636b-452f-933a-c156952387ad/tasks}"
gio() { TZ=Asia/Ho_Chi_Minh date "$@"; }

echo "== $(gio '+%H:%M %d/%m') VN"

echo "-- agent (file ket qua ghi trong 60 phut, phut tu lan ghi cuoi):"
bay_gio=$(date +%s)
find -L "$TASKS" -maxdepth 1 -name 'a*.output' -mmin -60 2>/dev/null | while read -r f; do
  m=$(stat -L -c %Y "$f")
  printf '   %s %s\n' "$(basename "$f" .output | cut -c1-8)" "$(( (bay_gio - m) / 60 ))'"
done | head -6

echo "-- tang 1:"
pgrep -fa 'tang1.sh' | awk '$2=="bash" && $3 ~ /tang1.sh$/' | while read -r pid _ _ wt log rest; do
  con=$(pgrep -P "$pid" -l | awk '{print $2}' | head -1)
  [ "$con" = sleep ] && tt="CHO KHE" || tt="CHAY"
  printf '   %s %s %s %s\n' "$tt" "$(ps -o etime= -p "$pid" | tr -d ' ')" "$wt" "${rest:+(${rest:0:30})}"
done | head -4

echo "-- Muse:"
for m in M1 M2 M3; do
  dong=$(sudo -n -u muse_dev tail -1 "/home/muse_dev/ws/$m/chay_luong.log" 2>/dev/null)
  echo "   $m: ${dong:-?}"
  cb="/home/muse_dev/.muse-gw-$(echo "$m" | tr 'A-Z' 'a-z')/MAINTENANCE"
  if sudo -n -u muse_dev test -e "$cb" 2>/dev/null; then
    mt=$(sudo -n -u muse_dev stat -c %Y "$cb" 2>/dev/null)
    qua=""; [ -n "$mt" ] && [ $(( $(date +%s) - mt )) -gt 7200 ] && qua=" — QUA 2 GIO"
    echo "   $m: CO BAO TRI muse-gw (tu ${mt:+$(TZ=Asia/Ho_Chi_Minh date -d @"$mt" +%H:%M)})$qua"
  fi
done
cho=$(for d in /srv/muse/inbox/*/; do
  ma=$(basename "$d"); [ -f "$d/de-bai.md" ] || continue
  [ -e "/srv/muse/outbox/$ma/XONG.txt" ] || [ -e "/srv/muse/outbox/$ma/KHONG-XONG.txt" ] || [ -e "/srv/muse/outbox/$ma/XONG-BO.txt" ] && continue
  echo "$ma($(head -1 "$d/de-bai.md" | sed 's/.*: *//'))"
done | tr '\n' ' ')
echo "   goi chua xong: ${cho:-khong}"
echo "   $(sg muse_share -c "python3 /srv/muse/tools/tai_lan.py --in" 2>/dev/null || echo "tai_lan: ?")"

echo "-- prod:"
# bo container test tam sun_test_* (tang 1 tao/xoa lien tuc)
docker ps --filter name=^sun_ --format '{{.Names}} {{.Status}}' 2>/dev/null | grep -v '^sun_test_' | sed 's/^/   /' | head -6
