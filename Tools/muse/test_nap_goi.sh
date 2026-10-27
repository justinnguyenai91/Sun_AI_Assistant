#!/usr/bin/env bash
# Test gia lap cho nap_goi.sh — dung thu muc tam mktemp, KHONG cham /srv/muse that.
# Dung: bash Tools/muse/test_nap_goi.sh            (chay ca + dot bien)
#       bash Tools/muse/test_nap_goi.sh --chi-ca <duong dan nap_goi.sh>   (chi chay ca, rc=0 neu DAT het)
set -u
AQUI="$(cd "$(dirname "$0")" && pwd)"
GOC="$AQUI/nap_goi.sh"

ca_tat_ca() {  # $1 = script nap_goi can thu ; in DAT/SAI, tra rc = so loi
  local NAP=$1 loi=0 W
  W=$(mktemp -d)
  trap 'true' RETURN
  ok() { if [ "$2" = "1" ]; then echo "  DAT $1"; else echo "  SAI $1"; loi=$((loi + 1)); fi; }
  mkgoi() {  # $1=thu muc cha $2=ten $3=dong luong $4=(tuy chon) dong khong giao
    mkdir -p "$1/$2"
    { echo "Luồng: $3"; echo "Vòng: 1"; echo "Thứ tự: 1"; [ -n "${4:-}" ] && echo "Không giao: $4"; echo; echo "# de"; } > "$1/$2/de-bai.md"
  }
  moi() {  # dung moi truong gia lap moi
    rm -rf "$W/in" "$W/out" "$W/log"; mkdir -p "$W/in/.hang_cho" "$W/out" "$W/log"
  }
  chay() {
    MUSE_INBOX="$W/in" MUSE_OUTBOX="$W/out" MUSE_LOGCHUNG="$W/log" bash "$NAP" "$@" > "$W/stdout" 2>&1
  }
  co() { [ -d "$W/in/$1" ] && echo 1 || echo 0; }
  conhang() { [ -d "$W/in/.hang_cho/$1" ] && echo 1 || echo 0; }

  # Ca 1: lan du 2 goi chua xong -> khong nap
  moi
  mkgoi "$W/in" A1 M1; mkgoi "$W/in" A2 M1; mkgoi "$W/in" B1 M2; mkgoi "$W/in" B2 M2
  mkgoi "$W/in/.hang_cho" 001-Q1 "M1|M2"
  chay
  ok "ca1 hai lan du 2 -> khong nap" "$([ "$(co Q1)" = 0 ] && [ "$(conhang 001-Q1)" = 1 ] && echo 1 || echo 0)"

  # Ca 2: M1 thieu (1 goi chua xong + 1 goi da XONG) -> nap dung goi so nho nhat cua M1; M2 du
  moi
  mkgoi "$W/in" A1 M1; mkgoi "$W/in" A2 M1; mkdir -p "$W/out/A2"; touch "$W/out/A2/XONG.txt"
  mkgoi "$W/in" B1 M2; mkgoi "$W/in" B2 M2
  mkgoi "$W/in/.hang_cho" 002-QM1b M1; mkgoi "$W/in/.hang_cho" 001-QM2 M2; mkgoi "$W/in/.hang_cho" 003-QM1c M1
  chay
  ok "ca2 M1 thieu -> nap QM1b (so nho nhat cua M1, bo QM2)" "$([ "$(co QM1b)" = 1 ] && [ "$(co QM2)" = 0 ] && [ "$(co QM1c)" = 0 ] && [ "$(conhang 001-QM2)" = 1 ] && echo 1 || echo 0)"
  ok "ca2 log ghi nap" "$(grep -q 'da nap QM1b' "$W/log/nap_goi.log" && echo 1 || echo 0)"

  # Ca 3: Khong giao ton trong: goi M1|M2 co 'Không giao: M1' chi vao M2, khong vao M1
  moi
  mkgoi "$W/in/.hang_cho" 001-KG "M1|M2" M1
  chay
  ok "ca3 goi Khong giao M1 -> nap cho M2, khong dem cho M1" "$([ "$(co KG)" = 1 ] && grep -q 'M2:.*da nap KG' "$W/log/nap_goi.log" && ! grep -q 'M1:.*da nap KG' "$W/log/nap_goi.log" && echo 1 || echo 0)"
  moi
  mkgoi "$W/in/.hang_cho" 001-CHIM2 M2 M1
  mkgoi "$W/in" X1 M1
  chay
  ok "ca3b goi chi M2 khong vao M1 (M1 chi co 1 goi nhung hang cho khong hop M1)" "$([ "$(co CHIM2)" = 1 ] && ! grep -q 'M1:.*da nap' "$W/log/nap_goi.log" && echo 1 || echo 0)"

  # Ca 4: hang cho rong -> khong lam gi, khong loi, khong xoa
  moi
  mkgoi "$W/in" A1 M1
  chay
  ok "ca4 hang cho rong rc=0, goi cu con" "$([ $? -eq 0 ] && [ "$(co A1)" = 1 ] && echo 1 || echo 0)"
  # ten sai dinh dang / khong co de-bai khong duoc nap
  mkdir -p "$W/in/.hang_cho/001-KHONGDEBAI" "$W/in/.hang_cho/ABC-Q" "$W/in/.hang_cho/12-Q"
  mkgoi "$W/in/.hang_cho" ABC-Q M1; mkgoi "$W/in/.hang_cho" 12-Q M1
  chay
  ok "ca4b ten sai / thieu de-bai khong nap" "$([ "$(co KHONGDEBAI)" = 0 ] && [ "$(co Q)" = 0 ] && [ "$(co 12-Q)" = 0 ] && [ "$(co ABC-Q)" = 0 ] && [ "$(conhang 001-KHONGDEBAI)" = 1 ] && echo 1 || echo 0)"

  # Ca 5: goi M1|M2 tinh cho ca hai lan; nap 1 goi M1|M2 -> khong lap lai vo han, dung toi da
  moi
  mkgoi "$W/in/.hang_cho" 001-DUO "M1|M2"; mkgoi "$W/in/.hang_cho" 002-DUO2 "M1|M2"; mkgoi "$W/in/.hang_cho" 003-DUO3 "M1|M2"
  chay
  ok "ca5 M1|M2: nap dung 2 goi (M1 nap 2, M2 da du) con lai o hang cho" "$([ "$(co DUO)" = 1 ] && [ "$(co DUO2)" = 1 ] && [ "$(co DUO3)" = 0 ] && echo 1 || echo 0)"

  # Ca 6: --thu khong di chuyen, khong ghi log
  moi
  mkgoi "$W/in/.hang_cho" 001-T1 M1
  chay --thu
  ok "ca6 --thu in ke hoach nhung khong mv, khong log" "$(grep -q 'THU M1' "$W/stdout" && [ "$(co T1)" = 0 ] && [ ! -e "$W/log/nap_goi.log" ] && echo 1 || echo 0)"

  # Ca 7: da co inbox/<MA> trung -> khong de, khong xoa
  moi
  mkgoi "$W/in" T2 M1; mkgoi "$W/in/.hang_cho" 001-T2 M1
  chay
  ok "ca7 trung ma -> giu ca hai, khong xoa" "$([ "$(conhang 001-T2)" = 1 ] && [ "$(co T2)" = 1 ] && echo 1 || echo 0)"

  # Ca 8: khoa lan khac giu -> khong tinh la cua M1
  moi
  mkgoi "$W/in" L1 "M1|M2"; mkgoi "$W/in" L2 "M1|M2"
  mkdir -p "$W/out/L1/.nhan-v1" "$W/out/L2/.nhan-v1"
  echo "M2 2026-10-27 00:00:00" > "$W/out/L1/.nhan-v1/luong"; echo "M2 2026-10-27 00:00:00" > "$W/out/L2/.nhan-v1/luong"
  mkgoi "$W/in/.hang_cho" 001-Z M1
  chay
  ok "ca8 2 goi M1|M2 do M2 giu khoa -> M1 con thieu -> nap Z" "$([ "$(co Z)" = 1 ] && echo 1 || echo 0)"

  rm -rf "$W"
  return $loi
}

if [ "${1:-}" = "--chi-ca" ]; then
  ca_tat_ca "${2:?can duong dan nap_goi.sh}"
  exit $?
fi

echo "== Ca that (ban goc)"
ca_tat_ca "$GOC"; RC=$?
echo "== Dot bien (moi cai phai lam it nhat 1 ca DO)"
T=$(mktemp -d)
FAIL_DB=0
dot_bien() {  # $1=ten $2=sed expr
  sed -E "$2" "$GOC" > "$T/mut.sh"
  if cmp -s "$GOC" "$T/mut.sh"; then echo "  KHONG DOI duoc ma: $1"; FAIL_DB=$((FAIL_DB + 1)); return; fi
  ca_tat_ca "$T/mut.sh" > "$T/out.txt" 2>&1; local r=$?
  if [ $r -ne 0 ]; then echo "  DO nhu mong doi ($r ca do): $1"; else echo "  LOT (khong ca nao do): $1"; FAIL_DB=$((FAIL_DB + 1)); fi
}
dot_bien "bo kiem Khong giao" 's/\[ -n "\$kg" \] && co_luong "\$kg" "\$lane" && return 1/true/'
dot_bien "tran dem <= thay vi <" 's/while \[ "\$n" -lt "\$TOIDA" \]/while [ "$n" -le "$TOIDA" ]/'
dot_bien "bo kiem goi da xong" 's/\[ -e "\$OUTBOX\/\$ma\/\$k" \] \&\& return 1/true/'
dot_bien "bo kiem ten <3 so>-<MA> o vong nap" 's/echo "\$cand" \| grep -qE .\^\[0-9\]\{3\}-\[A-Za-z0-9._-\]\+\$. \|\| continue/true/'
dot_bien "--thu van mv that" 's/elif mv -T/elif [ 1 = 1 ] \&\& mv -T/; s/if \[ "\$THU" = 1 \]; then$/if false; then/'
rm -rf "$T"
if [ $RC -eq 0 ] && [ $FAIL_DB -eq 0 ]; then echo "DAT — 0 loi"; exit 0; fi
echo "HONG — ca loi=$RC dot bien lot=$FAIL_DB"; exit 1
