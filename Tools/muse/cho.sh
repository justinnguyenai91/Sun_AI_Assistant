#!/usr/bin/env bash
# cho.sh — chờ một mẫu xuất hiện trong file log, trong MỘT lệnh (thay vòng sleep+tail).
# Bản gốc: Tools/muse/cho.sh trên sun/job; cài ở /srv/muse/tools/cho.sh.
# Dùng:  cho.sh <file> <mẫu grep -E> [giây] [từ-byte]
#   giây     : chờ tối đa bao lâu, 1..25, mặc định 25. Cline CLI 3.0.73 cắt MỌI lệnh run_commands sau 30 giây
#              ("Command timed out after 30000ms", bashTimeoutMs mặc định 30000, CLI không có cờ đổi) nên không chờ
#              theo phút được; giá trị > 25 là sai tham số.
#   từ-byte  : chỉ xét phần file SAU byte này (mặc định 0). Hết giờ, cho.sh in sẵn lệnh gọi tiếp với từ-byte = cỡ file
#              hiện tại: log còn chạy thì lệnh sau khác lệnh trước, và không khớp nhầm dòng cũ.
# Mã thoát: 0 thấy mẫu · 1 hết giờ chưa thấy · 2 sai tham số.
# Khi kết thúc luôn in 20 dòng cuối file.
# Cách dùng đúng: chạy lệnh dài nền, ghi ra file MỚI và in dấu kết thúc, vd
#   (/srv/muse/tools/tang1_muse.sh .venv/bin/python tests/run_all.py --chi X; echo "KET THUC rc=$?") > /tmp/rq.log 2>&1 &
#   /srv/muse/tools/cho.sh /tmp/rq.log 'KET THUC rc=' 25
set -u
HAN=25
sai() { echo "cho.sh: $*" >&2; echo "Dung: cho.sh <file> <mau grep -E> [giay 1..$HAN] [tu-byte]" >&2; exit 2; }
[ $# -ge 2 ] && [ $# -le 4 ] || sai "can 2-4 tham so"
f=$1; mau=$2; giay=${3:-$HAN}; tu=${4:-0}
[ -n "$f" ] || sai "thieu file"
[ -n "$mau" ] || sai "mau rong"
[[ $giay =~ ^[0-9]{1,4}$ ]] || sai "giay phai la so nguyen: '$giay'"
giay=$((10#$giay))
[ "$giay" -ge 1 ] && [ "$giay" -le "$HAN" ] || sai "giay phai trong 1..$HAN (Cline cat lenh sau 30 giay)"
[[ $tu =~ ^[0-9]{1,15}$ ]] || sai "tu-byte phai la so nguyen: '$tu'"
grep -qE -- "$mau" < /dev/null; [ $? -eq 2 ] && sai "mau grep -E khong hop le: '$mau'"

het=$((SECONDS + giay))
kq=1
while :; do
  if [ -f "$f" ] && tail -c +$((tu + 1)) -- "$f" 2>/dev/null | grep -qE -- "$mau"; then kq=0; break; fi
  [ "$SECONDS" -ge "$het" ] && break
  sleep 1
done
echo "----- 20 dong cuoi $f -----"
tail -n 20 -- "$f" 2>/dev/null || echo "(chua co file)"
echo "-----"
if [ "$kq" -eq 0 ]; then
  echo "THAY MAU: $(tail -c +$((tu + 1)) -- "$f" | grep -m1 -E -- "$mau" | cut -c1-300)"
else
  co=$(stat -c %s -- "$f" 2>/dev/null || echo 0)
  echo "HET GIO ${giay}s, chua thay mau. Goi tiep: /srv/muse/tools/cho.sh '$f' '$mau' $giay $co"
fi
exit "$kq"
