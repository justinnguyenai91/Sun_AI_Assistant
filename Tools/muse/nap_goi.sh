#!/usr/bin/env bash
# Nap goi tu hang cho vao inbox Muse (lo 8, S2). Ban goc: Tools/muse/nap_goi.sh tren sun/job — sua o do, roi chep len
# /srv/muse/tools (chep file moi + mv nguyen tu, giu quyen 755 group muse_share).
# Dung: bash /srv/muse/tools/nap_goi.sh [--thu]
#   --thu : chi IN ra se lam gi, khong di chuyen, khong ghi log.
#
# Hang cho: $MUSE_HANG_CHO (mac dinh /srv/muse/inbox/.hang_cho), goi dat ten <3 chu so>-<MA> (vd 001-MUSE-LO8-N04).
# Runner bo qua ten bat dau bang dau cham nen hang cho khong bi quet. Moi lan chay, voi MOI lan (M1, M2):
#   dem goi CHUA XONG trong inbox ma lan do NHAN DUOC (cung luat voi nhan_duoc() cua chay_luong.sh:
#   dong "Luồng:" co ten lan hoac "bất kỳ"; dong "Không giao:" co ten lan thi KHONG nhan; outbox da co XONG.txt |
#   KHONG-XONG.txt | XONG-BO.txt | DA-CHUYEN.txt thi da xong; khoa .nhan-v<Vòng> do lan khac giu thi khong phai cua minh).
#   Dem < MUSE_TOI_DA (mac dinh 2) -> `mv -T` goi HOP LE dau tien (so nho nhat) ma lan do nhan duoc tu hang cho vao
#   inbox/<MA> (bo tien to so), lap toi khi du hoac het goi. Ghi log vao $MUSE_LOGCHUNG/nap_goi.log.
# Goi hop le = ten dung <3 so>-<MA>, MA gom [A-Za-z0-9._-], co de-bai.md, inbox/<MA> chua ton tai.
# KHONG BAO GIO xoa gi. Khong tu chay: caller (cron) do chu SP duyet.
set -u
THU=0
[ "${1:-}" = "--thu" ] && THU=1
INBOX="${MUSE_INBOX:-/srv/muse/inbox}"
OUTBOX="${MUSE_OUTBOX:-/srv/muse/outbox}"
HANG="${MUSE_HANG_CHO:-$INBOX/.hang_cho}"
LOGCHUNG="${MUSE_LOGCHUNG:-/srv/muse/log}"
LOG="$LOGCHUNG/nap_goi.log"
TOIDA="${MUSE_TOI_DA:-2}"
LANES="${MUSE_LANES:-M1 M2}"   # M3 la lan du phong (chu SP 27/10 15:45): chi nap khi tai_lan.py bat chia tai (N.9)


ghi() {
  echo "$*"
  [ "$THU" = 1 ] && return 0
  echo "$(date '+%F %T') $*" >> "$LOG" 2>/dev/null || true
}

dong() {
  grep -m1 -iE "^ *(\*\*)?$2(\*\*)? *:" "$1" 2>/dev/null | sed -E 's/^[^:]*: *//; s/\*//g; s/[[:space:]]+$//'
}
co_luong() {  # $1 = gia tri dong, $2 = ten lan
  local t
  echo "$1" | grep -qiE '^(b.{1,3}t k.{1,3}|any)$' && return 0
  for t in $(echo "$1" | tr '|,/;+' '     '); do
    [ "$(echo "$t" | tr 'a-z' 'A-Z')" = "$2" ] && return 0
  done
  return 1
}
vong_cua() { local v; v=$(dong "$1/de-bai.md" 'v.{1,3}ng' | grep -oE '^[0-9]{1,3}'); echo "${v:-1}"; }

# Goi (thu muc $1, ma $2) lan $3 nhan duoc va CHUA xong?
nhan_duoc() {
  local dir=$1 ma=$2 lane=$3 db="$1/de-bai.md" kg k v khoa
  [ -f "$db" ] || return 1
  co_luong "$(dong "$db" 'lu.{1,3}ng')" "$lane" || return 1
  kg=$(dong "$db" 'kh.{1,3}ng +giao')
  [ -n "$kg" ] && co_luong "$kg" "$lane" && return 1
  return 0
}
chua_xong() {  # $1 = ma, $2 = thu muc goi, $3 = lan
  local ma=$1 dir=$2 lane=$3 k v khoa
  for k in XONG.txt KHONG-XONG.txt XONG-BO.txt DA-CHUYEN.txt; do [ -e "$OUTBOX/$ma/$k" ] && return 1; done
  v=$(vong_cua "$dir")
  khoa="$OUTBOX/$ma/.nhan-v$v"
  if [ -d "$khoa" ]; then
    [ "$(cut -d' ' -f1 "$khoa/luong" 2>/dev/null)" = "$lane" ] || return 1
  fi
  return 0
}

dem_lan() {  # $1 = lan -> so goi chua xong trong inbox lan do nhan duoc
  local lane=$1 d ma n=0
  for d in "$INBOX"/*/; do
    ma=$(basename "$d")
    case "$ma" in *[!A-Za-z0-9._-]*|.*) continue;; esac
    nhan_duoc "${d%/}" "$ma" "$lane" || continue
    chua_xong "$ma" "${d%/}" "$lane" || continue
    n=$((n + 1))
  done
  echo "$n"
}

# Do tai + bat/tat chia tai M3 (chu SP 27/10 15:50). Loi do tai khong chan nap goi.
if [ "$THU" = 0 ]; then
  python3 "$(dirname "$0")/tai_lan.py" --cap-nhat >/dev/null 2>&1 || ghi "tai_lan.py loi (bo qua)"
fi
if [ -z "${MUSE_LANES:-}" ] && [ "$(cut -d' ' -f1 "$LOGCHUNG/m3_tai" 2>/dev/null)" = BAT ]; then LANES="M1 M2 M3"; fi

DA_NAP=" "   # goi da (se) nap trong luot nay (che do --thu khong di chuyen that nen phai nho)
for lane in $LANES; do
  n=$(dem_lan "$lane")
  while [ "$n" -lt "$TOIDA" ]; do
    ten=""
    for cand in $(ls -1 "$HANG" 2>/dev/null | LC_ALL=C sort); do
      case "$DA_NAP" in *" $cand "*) continue;; esac
      echo "$cand" | grep -qE '^[0-9]{3}-[A-Za-z0-9._-]+$' || continue
      ma=${cand#???-}
      [ -d "$HANG/$cand" ] && [ -f "$HANG/$cand/de-bai.md" ] || continue
      [ -e "$INBOX/$ma" ] && continue
      nhan_duoc "$HANG/$cand" "$ma" "$lane" || continue
      ten=$cand
      break
    done
    if [ -z "$ten" ]; then
      ghi "$lane: $n/$TOIDA goi cho, hang cho khong co goi hop le cho lan nay"
      break
    fi
    ma=${ten#???-}
    if [ "$THU" = 1 ]; then
      ghi "THU $lane: $n/$TOIDA -> se mv -T $HANG/$ten $INBOX/$ma"
    elif mv -T "$HANG/$ten" "$INBOX/$ma" 2>/dev/null; then
      ghi "$lane: $n/$TOIDA -> da nap $ma tu hang cho ($ten)"
    else
      ghi "$lane: LOI mv -T $ten -> $ma (bo qua, khong xoa gi)"
      DA_NAP="$DA_NAP$ten "
      break
    fi
    DA_NAP="$DA_NAP$ten "
    n=$((n + 1))
  done
  [ "$n" -ge "$TOIDA" ] && ghi "$lane: $n/$TOIDA goi cho, khong nap"
done
exit 0
