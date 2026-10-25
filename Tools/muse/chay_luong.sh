#!/usr/bin/env bash
# Luong phu Muse chay khong can nguoi duyet (Cline CLI headless) — chay duoi user muse_dev trong tmux.
# Dung: bash /srv/muse/tools/chay_luong.sh M1     (hoac M2)
# Moi 5 phut: tim goi trong /srv/muse/inbox/<ma>/ co de-bai.md ghi "Luong: M1" (hoac M2),
# chua co outbox/<ma>/XONG.txt hay KHONG-XONG.txt -> chep vao ~/ws/<luong>/<ma>/ -> chay Cline -y (toi da 3 gio).
# Hang rao an toan that su la user muse_dev (khong sudo/docker, khong doc ~/sun, bi chan mang noi bo).
set -u
export NVM_DIR="$HOME/.nvm"; [ -s "$NVM_DIR/nvm.sh" ] && . "$NVM_DIR/nvm.sh" >/dev/null 2>&1
command -v cline >/dev/null || { echo "Khong tim thay lenh cline (nvm?)" >&2; exit 1; }
LUONG="${1:?Can ten luong: M1 hoac M2}"
INBOX=/srv/muse/inbox
OUTBOX=/srv/muse/outbox
WS="$HOME/ws/$LUONG"
LOG="$WS/chay_luong.log"
LOGCHUNG=/srv/muse/log; mkdir -p "$LOGCHUNG" 2>/dev/null
LENH='Lam viec duoc giao trong thu muc hien tai (doc de-bai.md) theo .clinerules. Xong: commit, git format-patch vao /srv/muse/outbox/<ma>/ va ghi XONG.txt; khong lam duoc thi ghi KHONG-XONG.txt neu ly do. Tra loi tieng Viet.'
# Moi luong mot tai khoan Cline rieng: ~/.cline-m1, ~/.cline-m2 (dang nhap: cline auth --config DIR --data-dir DIR/data,
# xong thi: touch DIR/.dang_nhap_ok). Chua co dau .dang_nhap_ok -> luong cho, khong nhan viec.
CFG="$HOME/.cline-$(echo "$LUONG" | tr 'A-Z' 'a-z')"
mkdir -p "$WS"
echo "$(date '+%F %T') bat dau luong $LUONG, tai khoan $CFG" >> "$LOG"
while true; do
  if [ ! -e "$CFG/.dang_nhap_ok" ]; then
    echo "$(date '+%F %T') chua dang nhap $CFG — cho" >> "$LOG"; sleep 300; continue
  fi
  for d in "$INBOX"/*/; do
    [ -f "$d/de-bai.md" ] || continue
    ma="$(basename "$d")"
    grep -qiE "^ *(\*\*)?lu.{1,3}ng(\*\*)? *: *\**$LUONG\b" "$d/de-bai.md" || continue
    [ -e "$OUTBOX/$ma/XONG.txt" ] || [ -e "$OUTBOX/$ma/KHONG-XONG.txt" ] || [ -e "$OUTBOX/$ma/XONG-BO.txt" ] && continue
    [ -e "$WS/$ma/.dang_chay" ] && continue
    mkdir -p "$WS/$ma" "$OUTBOX/$ma"
    cp -rn "$d". "$WS/$ma/"
    cp -n "$WS/.clinerules" "$WS/$ma/.clinerules" 2>/dev/null
    touch "$WS/$ma/.dang_chay"
    echo "$(date '+%F %T') nhan $ma" >> "$LOG"
    truoc=$(stat -c %s "$WS/$ma/cline.log" 2>/dev/null || echo 0)
    timeout 190m cline --config "$CFG" --data-dir "$CFG/data" -y --auto-approve true -t 10800 --retries 5 -c "$WS/$ma" "$(echo "$LENH" | sed "s/<ma>/$ma/g")" < /dev/null >> "$WS/$ma/cline.log" 2>&1
    rc=$?
    rm -f "$WS/$ma/.dang_chay"
    echo "$(date '+%F %T') xong $ma rc=$rc" >> "$LOG"
    tail -c 300000 "$WS/$ma/cline.log" | sed "s/\[[0-9;]*m//g" > "$OUTBOX/$ma/cline.log" 2>/dev/null
    tail -200 "$LOG" > "$LOGCHUNG/$LUONG.log" 2>/dev/null
    # Loi mang tam thoi (dut ket noi, qua tai): thu lai toi da 3 lan, khong ghi KHONG-XONG
    if [ ! -e "$OUTBOX/$ma/XONG.txt" ] && tail -c +$((truoc+1)) "$WS/$ma/cline.log" | tail -c 6000 | grep -qiE "ECONNRESET|socket connection was closed|ETIMEDOUT|EAI_AGAIN|overloaded|503 Service|502 Bad|rate limit exceeded"; then
      n=$(cat "$WS/$ma/.loi_mang" 2>/dev/null || echo 0); n=$((n+1)); echo $n > "$WS/$ma/.loi_mang"
      if [ "$n" -le 3 ]; then echo "$(date '+%F %T') loi mang $ma lan $n — thu lai sau 2 phut" >> "$LOG"; sleep 120; continue 2; fi
    fi
    # Het han muc mien phi trong ngay cua Cline: KHONG coi la Muse lam hong. Ghi CHO-HAN-MUC.txt, ngu toi khi mo lai, roi lam lai dung viec nay.
    if [ ! -e "$OUTBOX/$ma/XONG.txt" ] && tail -c +$((truoc+1)) "$WS/$ma/cline.log" | tail -c 4000 | grep -q "free model limit reached"; then
      h=$(tail -c +$((truoc+1)) "$WS/$ma/cline.log" | tail -c 4000 | grep -oE 'Try again in [0-9]+h' | tail -1 | grep -oE '[0-9]+'); h=${h:-1}
      m=$(tail -c +$((truoc+1)) "$WS/$ma/cline.log" | tail -c 4000 | grep -oE 'Try again in [0-9]+h [0-9]+m' | tail -1 | grep -oE '[0-9]+m' | tr -d m); m=${m:-0}
      cho=$(( h*3600 + m*60 + 600 ))
      echo "Het han muc mien phi Muse trong ngay luc $(date '+%F %T %Z'). Luong $LUONG ngu ${h}h${m}m roi tu lam lai viec nay. Khong phai loi cua bai." > "$OUTBOX/$ma/CHO-HAN-MUC.txt"
      echo "$(date '+%F %T') het han muc, ngu ${cho}s" >> "$LOG"
      sleep "$cho"
      rm -f "$OUTBOX/$ma/CHO-HAN-MUC.txt"
      continue 2
    fi
    if [ ! -e "$OUTBOX/$ma/XONG.txt" ] && [ ! -e "$OUTBOX/$ma/KHONG-XONG.txt" ]; then
      echo "Cline ket thuc (rc=$rc) ma khong ghi XONG.txt — xem ~/ws/$LUONG/$ma/cline.log" > "$OUTBOX/$ma/KHONG-XONG.txt"
    fi
  done
  sleep 300
done
