#!/usr/bin/env bash
# Luong phu Muse chay khong can nguoi duyet (Cline CLI headless) — chay duoi user muse_dev trong tmux.
# Ban goc: Tools/muse/chay_luong.sh tren sun/job — sua o do, roi S2 chep len /srv/muse/tools (chep file moi + mv nguyen tu,
# KHONG sua tai cho file dang chay: bash doc script dan dan).
# Dung: bash /srv/muse/tools/chay_luong.sh M1     (hoac M2, M3)
#
# Nhan goi (TRA-LOI-S2-2610 muc 4):
#   - Goi = /srv/muse/inbox/<ma>/de-bai.md. Dong "Luồng:" nhan "M1", "M2" hoac nhieu luong "M1|M2" (luong nao ranh
#     truoc nhan truoc); "bất kỳ" = moi luong. Dong "Không giao: Mx" = luong Mx KHONG nhan goi nay (nguoi code vong do).
#   - Thu tu nhan: dong "Thứ tự: N" nho truoc, thieu = cuoi; cung thu tu thi theo chu cai cua ma. Xong moi goi thi
#     quet lai inbox (goi uu tien moi den duoc nhan truoc).
#   - Bo qua goi da co outbox/<ma>/XONG.txt | KHONG-XONG.txt | XONG-BO.txt | DA-CHUYEN.txt.
#   - Hai luong khong nhan trung goi: khoa nguyen tu mkdir outbox/<ma>/.nhan-v<Vòng> (ben trong: file luong = ten luong).
#     Khoa giu lai lam dau vet; vong sau (muse_nhan --vong doi "Vòng: N") co khoa moi. Muon giao lai cung vong cho
#     luong khac: xoa thu muc khoa do. Khong tao/ghi duoc khoa vi quyen/dia (khac voi luong khac giu that) -> log 1 lan,
#     bo qua goi do toi lan ranh sau, khong quay nong.
#   - Chep goi vao ~/ws/<luong>/<ma>/ -> chay Cline -y (toi da 3 gio).
# Sau moi luot Cline:
#   - Loi mang tam thoi: thu lai toi da 3 lan. Het han muc mien phi: ngu roi lam lai.
#   - CHAT-MODE: Cline thoat < 3 phut, Muse khong ghi XONG.txt/KHONG-XONG.txt, va phan cline.log cua luot nay khong co
#     dong "[run_commands]" nao (Muse tra loi kieu chat "khong co cong cu extension" — gap o side chat Muse moi, muse-gw
#     ghi "#1 fresh ... 0 tool call") -> giao lai 1 lan voi ma moi <ma>-L2 (inbox/<ma>-L2, de-bai doi ma; ma moi = tin dau
#     moi cua task Cline = khoa phien muse-gw moi, nen gw khong phat lai cau tra loi cu), ghi outbox/<ma>/DA-CHUYEN.txt.
#     <ma>-L2 lai CHAT-MODE -> outbox/<ma>-L2/KHONG-XONG.txt bat dau bang "CHAT-MODE".
#   - Con lai ma khong co XONG/KHONG-XONG: runner ghi KHONG-XONG.txt "Cline ket thuc ... khong ghi XONG".
# Hang rao an toan that su la user muse_dev (khong sudo/docker, khong doc ~/sun, bi chan mang noi bo).
# Bien moi truong (chi de test; mac dinh = he thong that): MUSE_CLINE, MUSE_INBOX, MUSE_OUTBOX, MUSE_WS, MUSE_LOGCHUNG,
#   MUSE_NGU (giay nghi khi het goi), MUSE_NGU_GIUA (giay nghi giua 2 goi), MUSE_NGU_MANG, MUSE_CHAT_GIAY,
#   MUSE_MOT_VONG=1 (het goi thi thoat thay vi ngu).
set -u
export NVM_DIR="$HOME/.nvm"; [ -s "$NVM_DIR/nvm.sh" ] && . "$NVM_DIR/nvm.sh" >/dev/null 2>&1
CLINE="${MUSE_CLINE:-cline}"
command -v "$CLINE" >/dev/null || { echo "Khong tim thay lenh $CLINE (nvm?)" >&2; exit 1; }
LUONG="${1:?Can ten luong: M1, M2 hoac M3}"
case "$LUONG" in M[0-9]) ;; *) echo "Ten luong phai dang M<so> (M1, M2)" >&2; exit 2;; esac
INBOX="${MUSE_INBOX:-/srv/muse/inbox}"
OUTBOX="${MUSE_OUTBOX:-/srv/muse/outbox}"
WS="${MUSE_WS:-$HOME/ws}/$LUONG"
LOG="$WS/chay_luong.log"
LOGCHUNG="${MUSE_LOGCHUNG:-/srv/muse/log}"; mkdir -p "$LOGCHUNG" 2>/dev/null
NGU="${MUSE_NGU:-300}"
NGU_GIUA="${MUSE_NGU_GIUA:-5}"
NGU_MANG="${MUSE_NGU_MANG:-120}"
CHAT_GIAY="${MUSE_CHAT_GIAY:-180}"
MOT_VONG="${MUSE_MOT_VONG:-0}"
BAO_TRI_GIAY="${BAO_TRI_GIAY:-7200}"   # co bao tri muse-gw ton tai qua ngung nay thi canh bao (chi test doi)
CO_BAO_TRI="$HOME/.muse-gw-${LUONG,,}/MAINTENANCE"
HAN_GIAY="${MUSE_HAN_GIAY:-11400}"   # han 1 luot Cline (190 phut); het han thi dung CA NHOM tien trinh, rc=124
# Cach dung khi het han: scope systemd --user (cgroup: bat ca tien trinh con da setsid/tach nhom) neu dung duoc,
# khong thi setsid + timeout -k (giet ca nhom tien trinh). MUSE_KHONG_SCOPE=1 ep dung cach thu hai (test).
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
CO_SCOPE=0
[ "${MUSE_KHONG_SCOPE:-0}" != 1 ] && systemd-run --user --scope --quiet -- true >/dev/null 2>&1 && CO_SCOPE=1
LENH='Lam viec duoc giao trong thu muc hien tai (doc de-bai.md) theo .clinerules. Xong: commit, git format-patch vao /srv/muse/outbox/<ma>/ va ghi XONG.txt; khong lam duoc thi ghi KHONG-XONG.txt neu ly do. Tra loi tieng Viet.'
# Moi luong mot tai khoan Cline rieng: ~/.cline-m1, ~/.cline-m2 (dang nhap: cline auth --config DIR --data-dir DIR/data,
# xong thi: touch DIR/.dang_nhap_ok). Chua co dau .dang_nhap_ok -> luong cho, khong nhan viec.
CFG="$HOME/.cline-$(echo "$LUONG" | tr 'A-Z' 'a-z')"
mkdir -p "$WS"
ghi() { echo "$(date '+%F %T') $*" >> "$LOG"; }

# Gia tri dong "<khoa>: gia tri" dau tien cua de-bai (khoa la ERE; cho phep **dam**, khong phan biet hoa thuong;
# chu co dau hay khong dau deu khop vi .{1,3} nuot 1 ky tu UTF-8 hoac 1-3 byte o locale C).
dong() {
  grep -m1 -iE "^ *(\*\*)?$2(\*\*)? *:" "$1" 2>/dev/null | sed -E 's/^[^:]*: *//; s/\*//g; s/[[:space:]]+$//'
}
# Lan du phong (chu SP 27/10 15:45: M3 chi nhan viec khi M1+M2 deu ban hoac mot lan hong mat cham cheo -> S2 giao
# dich danh). Lan du phong KHONG nhan goi "bất kỳ"/"any" va khong nam trong MOI_LAN; chi nhan goi ghi ro ten minh.
DU_PHONG="${MUSE_DU_PHONG:-M3}"
# Chia tai theo tai (chu SP 27/10 15:50): tai_lan.py (nap_goi goi 10 phut/lan) ghi "$LOGCHUNG/m3_tai" = BAT|TAT.
m3_bat() { [ "$(cut -d' ' -f1 "$LOGCHUNG/m3_tai" 2>/dev/null)" = BAT ]; }
la_du_phong() { m3_bat && return 1; case " $DU_PHONG " in *" $1 "*) return 0;; esac; return 1; }
co_luong() {  # $1 = gia tri dong (vd "M1|M2", "M2 (cham)", "bất kỳ"); dung neu co luong minh
  local t
  echo "$1" | grep -qiE '^(b.{1,3}t k.{1,3}|any)$' && { la_du_phong "$LUONG" && return 1; return 0; }
  for t in $(echo "$1" | tr '|,/;+' '     '); do
    [ "$(echo "$t" | tr 'a-z' 'A-Z')" = "$LUONG" ] && return 0
  done
  return 1
}
vong_cua() { local v; v=$(dong "$INBOX/$1/de-bai.md" 'v.{1,3}ng' | grep -oE '^[0-9]{1,3}'); echo "${v:-1}"; }
chu_khoa() { cut -d' ' -f1 "$OUTBOX/$1/.nhan-v$2/luong" 2>/dev/null; }

# Goi $1 co duoc luong nay nhan khong.
nhan_duoc() {
  local ma=$1 db="$INBOX/$1/de-bai.md" kg k v
  [ -f "$db" ] || return 1
  co_luong "$(dong "$db" 'lu.{1,3}ng')" || return 1
  kg=$(dong "$db" 'kh.{1,3}ng +giao')
  [ -n "$kg" ] && co_luong "$kg" && return 1
  for k in XONG.txt KHONG-XONG.txt XONG-BO.txt DA-CHUYEN.txt; do [ -e "$OUTBOX/$ma/$k" ] && return 1; done
  [ -e "$WS/$ma/.dang_chay" ] && return 1
  # Goi luong khac dang giu khoa vong hien tai -> khong phai viec cua minh. Dong nay KHONG thua: thieu no, chon_goi
  # cu tra lai goi do, giu_khoa that bai, vong chinh quay nong suot thoi gian luong kia lam bai (test ca_khoa_khac).
  v=$(vong_cua "$ma")
  [ -d "$OUTBOX/$ma/.nhan-v$v" ] && [ "$(chu_khoa "$ma" "$v")" != "$LUONG" ] && return 1
  # Goi giu khoa loi (quyen/dia) trong dot quet nay -> bo qua toi lan ranh sau (xem giu_khoa, vong chinh).
  [ -n "${BO_QUA[$ma]:-}" ] && return 1
  return 0
}

# In ma goi ke tiep: Thứ tự nho truoc (thieu = cuoi), roi theo chu cai (LC_ALL=C).
chon_goi() {
  local d ma tt
  for d in "$INBOX"/*/; do
    ma=$(basename "$d")
    case "$ma" in *[!A-Za-z0-9._-]*|.*) continue;; esac
    nhan_duoc "$ma" || continue
    tt=$(dong "$d/de-bai.md" 'th.{1,3} +t.{1,3}' | grep -oE '^[0-9]{1,6}')
    printf '%06d\t%s\n' "$((10#${tt:-999999}))" "$ma"
  done | LC_ALL=C sort -t "$(printf '\t')" -k1,1n -k2,2 | head -1 | cut -f2
}

# Khoa nguyen tu: mkdir chi thanh cong o mot luong. Khoa cua chinh minh (chay lai sau loi mang/het han muc) van nhan.
# Ma tra ve: 0 da giu (moi hoac cua minh) · 1 luong khac dang giu that (thu muc khoa ton tai) · 2 LOI: khong tao
# duoc khoa ma thu muc khoa cung khong co (quyen, dia day...) — khac han viec luong khac giu khoa.
giu_khoa() {
  local k="$OUTBOX/$1/.nhan-v$2"
  mkdir -p "$OUTBOX/$1" 2>/dev/null || return 2
  [ -w "$OUTBOX/$1" ] || return 2   # khoa cu cua minh con do nhung outbox khong ghi duoc: chay Cline cung vo ich
  if mkdir "$k" 2>/dev/null; then echo "$LUONG $(date '+%F %T')" > "$k/luong"; return 0; fi
  [ -d "$k" ] || return 2
  [ "$(chu_khoa "$1" "$2")" = "$LUONG" ] && return 0
  return 1
}

# Goi giao lai uu tien lan kia: chi khi de KHONG co dong "Không giao" (dong do la luat nguoi cham khac nguoi lam, giu
# nguyen). Dong "Luồng" dau tien -> moi lan trong MUSE_LANES ("M1|M2", khong gom lan du phong), them "Không giao: <luong nay>".
doi_lan_kia() {
  local MOI_LAN="${MUSE_LANES:-M1 M2}"
  [ -z "${MUSE_LANES:-}" ] && m3_bat && MOI_LAN="M1 M2 M3"
  L="$LUONG" LL="${MOI_LAN// /|}" perl -i -pe 'if (!$xong && /^ *(\*\*)?lu.{1,3}ng(\*\*)? *:/i) { $_ = "Luồng: $ENV{LL}\nKhông giao: $ENV{L}\n"; $xong = 1 }' "$1"
}

# CHAT-MODE: lan 1 -> giao lai <ma>-L2; lan 2 (ma da la -L2) hoac khong giao lai duoc -> KHONG-XONG nhan CHAT-MODE.
xu_ly_chat_mode() {
  local ma=$1 ly_do=$2 ma2 tam
  if [ "${ma%-L2}" != "$ma" ]; then
    printf 'CHAT-MODE (lan 2, goi giao lai tu %s): %s. Xem ~/ws/%s/%s/cline.log\n' "${ma%-L2}" "$ly_do" "$LUONG" "$ma" > "$OUTBOX/$ma/KHONG-XONG.txt"
    ghi "CHAT-MODE lan 2 $ma -> KHONG-XONG"; return
  fi
  ma2="$ma-L2"
  if [ ${#ma2} -gt 40 ] || [ -e "$INBOX/$ma2" ] || [ -e "$OUTBOX/$ma2" ]; then
    printf 'CHAT-MODE: %s. Khong tu giao lai duoc (%s da ton tai hoac ma qua 40 ky tu). Xem ~/ws/%s/%s/cline.log\n' "$ly_do" "$ma2" "$LUONG" "$ma" > "$OUTBOX/$ma/KHONG-XONG.txt"
    ghi "CHAT-MODE $ma, khong giao lai duoc -> KHONG-XONG"; return
  fi
  # Dung goi moi o thu muc an (glob */ khong thay) roi mv -T nguyen tu: luong kia khong bao gio thay goi do dang.
  tam="$INBOX/.$ma2.tam.$$"
  rm -rf "$tam"
  if cp -rp "$INBOX/$ma" "$tam" 2>>"$LOG" \
     && MA="$ma" MA2="$ma2" perl -pi -e 's/(?<![A-Za-z0-9_-])\Q$ENV{MA}\E(?![A-Za-z0-9_-])/$ENV{MA2}/g' "$tam/de-bai.md" \
     && { [ -n "$(dong "$tam/de-bai.md" 'kh.{1,3}ng +giao')" ] || doi_lan_kia "$tam/de-bai.md"; } \
     && printf '\n\n---\nGhi chu cua runner: goi nay duoc giao lai tu dong tu %s (luot truoc Cline tra loi kieu chat, khong chay lenh nao). Ma moi: %s. Ket qua ghi vao /srv/muse/outbox/%s/.\n' "$ma" "$ma2" "$ma2" >> "$tam/de-bai.md" \
     && { chmod -R g+rwX "$tam" 2>/dev/null; true; } \
     && mv -T "$tam" "$INBOX/$ma2" 2>>"$LOG"; then
    printf 'CHAT-MODE lan 1: %s. Da giao lai thanh %s (inbox/%s). Ket qua xem outbox/%s/.\n' "$ly_do" "$ma2" "$ma2" "$ma2" > "$OUTBOX/$ma/DA-CHUYEN.txt"
    ghi "CHAT-MODE $ma -> giao lai $ma2"
  else
    rm -rf "$tam"
    printf 'CHAT-MODE: %s. Giao lai %s that bai (xem %s). Xem ~/ws/%s/%s/cline.log\n' "$ly_do" "$ma2" "$LOG" "$LUONG" "$ma" > "$OUTBOX/$ma/KHONG-XONG.txt"
    ghi "CHAT-MODE $ma, giao lai that bai -> KHONG-XONG"
  fi
}

# chay_han <ten> lenh...: chay voi han HAN_GIAY; ma ra nhu `timeout` (124 = het han). Du thoat binh thuong hay het han,
# moi tien trinh con/chau con sot (vd .cline mo coi chay tiep 10 gio dem 26/10) deu bi dung truoc khi tra ve.
chay_han() {
  local ten=$1 t0 rc p; shift
  t0=$(date +%s)
  if [ "$CO_SCOPE" = 1 ]; then
    systemd-run --user --scope --quiet --unit="$ten" -p RuntimeMaxSec="$HAN_GIAY" -p TimeoutStopSec=30 -- "$@"
    rc=$?
    systemctl --user stop "$ten.scope" >/dev/null 2>&1
    systemctl --user reset-failed "$ten.scope" >/dev/null 2>&1   # unit het han nam lai "failed" -> lan sau trung ten
    [ $(( $(date +%s) - t0 )) -ge "$HAN_GIAY" ] && rc=124
  else
    setsid timeout -k 30 "$HAN_GIAY" "$@" &   # nen trong script: khong phai truong nhom -> setsid khong fork, pid = PGID
    p=$!
    wait "$p"; rc=$?
    kill -KILL -- -"$p" 2>/dev/null
  fi
  return "$rc"
}

lam_goi() {
  local ma=$1 truoc t0 t1 rc n h m cho nrc
  mkdir -p "$WS/$ma" "$OUTBOX/$ma"
  cp -rn "$INBOX/$ma/." "$WS/$ma/"
  cp -n "$WS/.clinerules" "$WS/$ma/.clinerules" 2>/dev/null
  touch "$WS/$ma/.dang_chay"
  ghi "nhan $ma"
  tail -200 "$LOG" > "$LOGCHUNG/$LUONG.log" 2>/dev/null   # tai_lan.py do % ban tu log chung: can ca dong "nhan"
  truoc=$(stat -c %s "$WS/$ma/cline.log" 2>/dev/null || echo 0)
  t0=$(date +%s)
  chay_han "muse-$LUONG-$(echo "$ma" | tr -c 'A-Za-z0-9\n-' '_')-$$" "$CLINE" --config "$CFG" --data-dir "$CFG/data" -y --auto-approve true -t 10800 --retries 5 -c "$WS/$ma" "$(echo "$LENH" | sed "s/<ma>/$ma/g")" < /dev/null >> "$WS/$ma/cline.log" 2>&1
  rc=$?
  t1=$(date +%s)
  rm -f "$WS/$ma/.dang_chay"
  ghi "xong $ma rc=$rc sau $((t1-t0))s"
  tail -c 300000 "$WS/$ma/cline.log" | sed 's/\x1b\[[0-9;?]*[A-Za-z]//g' > "$OUTBOX/$ma/cline.log" 2>/dev/null
  tail -200 "$LOG" > "$LOGCHUNG/$LUONG.log" 2>/dev/null
  # Loi mang tam thoi (dut ket noi, qua tai): thu lai toi da 3 lan, khong ghi KHONG-XONG
  if [ ! -e "$OUTBOX/$ma/XONG.txt" ] && tail -c +$((truoc+1)) "$WS/$ma/cline.log" | tail -c 6000 | grep -qiE "ECONNRESET|socket connection was closed|ETIMEDOUT|EAI_AGAIN|overloaded|503 Service|502 Bad|rate limit exceeded"; then
    n=$(cat "$WS/$ma/.loi_mang" 2>/dev/null || echo 0); n=$((n+1)); echo $n > "$WS/$ma/.loi_mang"
    if [ "$n" -le 3 ]; then ghi "loi mang $ma lan $n — thu lai sau ${NGU_MANG}s"; sleep "$NGU_MANG"; return; fi
  fi
  # Het han muc mien phi trong ngay cua Cline: KHONG coi la Muse lam hong. Ghi CHO-HAN-MUC.txt, ngu toi khi mo lai, roi lam lai dung viec nay.
  if [ ! -e "$OUTBOX/$ma/XONG.txt" ] && tail -c +$((truoc+1)) "$WS/$ma/cline.log" | tail -c 4000 | grep -q "free model limit reached"; then
    h=$(tail -c +$((truoc+1)) "$WS/$ma/cline.log" | tail -c 4000 | grep -oE 'Try again in [0-9]+h' | tail -1 | grep -oE '[0-9]+'); h=${h:-1}
    m=$(tail -c +$((truoc+1)) "$WS/$ma/cline.log" | tail -c 4000 | grep -oE 'Try again in [0-9]+h [0-9]+m' | tail -1 | grep -oE '[0-9]+m' | tr -d m); m=${m:-0}
    cho=$(( h*3600 + m*60 + 600 ))
    echo "Het han muc mien phi Muse trong ngay luc $(date '+%F %T %Z'). Luong $LUONG ngu ${h}h${m}m roi tu lam lai viec nay. Khong phai loi cua bai." > "$OUTBOX/$ma/CHO-HAN-MUC.txt"
    ghi "het han muc, ngu ${cho}s"
    sleep "$cho"
    rm -f "$OUTBOX/$ma/CHO-HAN-MUC.txt"
    return
  fi
  # muse-gw (ban 27/10) dung task vi Muse nhieu luot lien khong goi function -> CHAT-MODE, khong ke thoi gian/so lenh.
  if [ ! -e "$OUTBOX/$ma/XONG.txt" ] && [ ! -e "$OUTBOX/$ma/KHONG-XONG.txt" ] \
     && tail -c +$((truoc+1)) "$WS/$ma/cline.log" | tail -c 20000 | grep -q "liền không gọi function"; then
    xu_ly_chat_mode "$ma" "muse-gw dung task: Muse nhieu luot lien khong goi function (rc=$rc, sau $((t1-t0))s)"
    return
  fi
  # CHAT-MODE: thoat nhanh, Muse khong ghi gi, va luot nay khong co lenh run_commands nao.
  if [ ! -e "$OUTBOX/$ma/XONG.txt" ] && [ ! -e "$OUTBOX/$ma/KHONG-XONG.txt" ] && [ $((t1-t0)) -lt "$CHAT_GIAY" ]; then
    nrc=$(tail -c +$((truoc+1)) "$WS/$ma/cline.log" | sed 's/\x1b\[[0-9;?]*[A-Za-z]//g' | grep -cE '^\[run_commands\]')
    if [ "$nrc" -eq 0 ]; then
      xu_ly_chat_mode "$ma" "Cline thoat sau $((t1-t0))s (rc=$rc), 0 lenh run_commands, Muse khong ghi XONG/KHONG-XONG"
      return
    fi
  fi
  if [ ! -e "$OUTBOX/$ma/XONG.txt" ] && [ ! -e "$OUTBOX/$ma/KHONG-XONG.txt" ]; then
    echo "Cline ket thuc (rc=$rc) ma khong ghi XONG.txt — xem ~/ws/$LUONG/$ma/cline.log" > "$OUTBOX/$ma/KHONG-XONG.txt"
  fi
}

declare -A BO_QUA=() DA_BAO=()
DA_GHI_BT=""; LAN_CB_BT=0
ghi "bat dau luong $LUONG, tai khoan $CFG"
# Tu nap lai: bash doc tiep ban script luc khoi dong, thay file khong co tac dung. Dau moi vong (lan dang ranh:
# lam_goi chay tron trong vong truoc) so dau file (inode:mtime:size) voi luc khoi dong; khac -> exec ban moi.
# Ban moi loi cu phap -> giu ban cu, ghi log mot lan moi dau file.
TU_THAN=$(readlink -f "$0"); DAU_THAN=$(stat -c '%i:%Y:%s' "$TU_THAN" 2>/dev/null); DA_BAO_NAP=""
while true; do
  dau=$(stat -c '%i:%Y:%s' "$TU_THAN" 2>/dev/null)
  if [ -n "$dau" ] && [ -n "$DAU_THAN" ] && [ "$dau" != "$DAU_THAN" ]; then
    if bash -n "$TU_THAN" 2>/dev/null; then
      ghi "nap lai ban runner moi ($DAU_THAN -> $dau)"; exec bash "$TU_THAN" "$LUONG"
    elif [ "$DA_BAO_NAP" != "$dau" ]; then
      ghi "ban runner moi loi cu phap — giu ban dang chay"; DA_BAO_NAP=$dau
    fi
  fi
  if [ ! -e "$CFG/.dang_nhap_ok" ]; then
    ghi "chua dang nhap $CFG — cho"; [ "$MOT_VONG" = 1 ] && exit 0; sleep "$NGU"; continue
  fi
  # Co bao tri muse-gw: khong nhan goi MOI (goi dang chay do khong bi anh huong vi lam_goi chay tron trong vong lap)
  if [ -e "$CO_BAO_TRI" ]; then
    if [ -z "$DA_GHI_BT" ]; then ghi "bao tri muse-gw — cho"; DA_GHI_BT=1; fi
    tuoi=$(( $(date +%s) - $(stat -c %Y "$CO_BAO_TRI" 2>/dev/null || date +%s) ))
    if [ "$tuoi" -gt "$BAO_TRI_GIAY" ] && [ $(( $(date +%s) - LAN_CB_BT )) -ge 3600 ]; then
      LAN_CB_BT=$(date +%s); ghi "CANH BAO: co bao tri muse-gw qua 2 gio ($((tuoi/60)) phut) — bao chu SP"
    fi
    [ "$MOT_VONG" = 1 ] && exit 0
    sleep "$NGU"; continue
  fi
  DA_GHI_BT=""
  ma=$(chon_goi)
  if [ -z "$ma" ]; then
    [ "$MOT_VONG" = 1 ] && exit 0
    BO_QUA=()   # het viec: lan ranh sau thu lai cac goi loi khoa (vd da sua quyen)
    sleep "$NGU"; continue
  fi
  giu_khoa "$ma" "$(vong_cua "$ma")"; kq=$?
  if [ "$kq" -ne 0 ]; then
    # kq=1: luong khac giu khoa that (nhan_duoc se tu loai o lan quet sau). kq=2: loi quyen/dia -> chan goi nay toi
    # lan ranh sau. Ca hai: ghi log MOT lan moi goi trong ca doi tien trinh, khong quay nong.
    [ "$kq" -eq 2 ] && BO_QUA[$ma]=1
    if [ -z "${DA_BAO[$ma.$kq]:-}" ]; then
      DA_BAO[$ma.$kq]=1
      if [ "$kq" -eq 2 ]; then ghi "LOI khoa $ma: khong tao/ghi duoc $OUTBOX/$ma/.nhan-v* (quyen?) — bo qua toi lan ranh sau"
      else ghi "bo qua $ma: luong khac dang giu khoa"; fi
    fi
    continue
  fi
  lam_goi "$ma"
  sleep "$NGU_GIUA"
done
