#!/usr/bin/env bash
# Test gia lap chay_luong.sh + cho.sh (khong goi Cline that, khong cham /srv/muse, chi dung mktemp).
# Chay: bash Tools/muse/test_chay_luong.sh            -> in DAT/SAI tung ca, ma thoat 0 neu dat het
#       RUNNER=<ban chay_luong khac> bash ...          -> chay cac ca tren ban do (dung cho dot bien)
#       bash Tools/muse/test_chay_luong.sh --dot-bien  -> them: bo dieu kien "0 run_commands" thi ca (b) PHAI do
set -u
DIR=$(cd "$(dirname "$0")" && pwd)
RUNNER=${RUNNER:-$DIR/chay_luong.sh}
CHO=$DIR/cho.sh
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
dat=0; sai=0
kiem() { # $1 ten, $2.. lenh test
  local ten=$1; shift
  if "$@"; then echo "DAT  $ten"; dat=$((dat+1)); else echo "SAI  $ten"; sai=$((sai+1)); fi
}

# ---- Cline gia: hanh vi theo file kich ban $FAKE_KB/<ma> (mac dinh dong "GIA: <kieu>" trong de-bai.md) ----
mkdir -p "$T/bin"
cat > "$T/bin/cline" <<'GIA'
#!/usr/bin/env bash
dir=""; cfg=""; prev=""
for a in "$@"; do
  [ "$prev" = "-c" ] && dir=$a
  [ "$prev" = "--config" ] && cfg=$a
  prev=$a; last=$a
done
ma=$(basename "$dir"); luong=$(basename "$cfg" | sed 's/^\.cline-//' | tr a-z A-Z)
echo "$luong $ma" >> "$FAKE_NHAT"
printf '%s\n' "$last" > "$FAKE_LENH/$ma"
kieu=$(cat "$FAKE_KB/$ma" 2>/dev/null || sed -n 's/^GIA: *//p' "$dir/de-bai.md" | head -1)
E=$(printf '\033')
case "$kieu" in
  chat)
    echo "Doc de bai trong thu muc hien tai."
    echo "Minh khong co cac cong cu cua extension Cline (read_files, run_commands, editor) trong phien nay."
    echo "${E}[36m[submit_and_exit]${E}[0m {\"summary\":\"Khong hoan thanh\"}"
    ;;
  thay_runner)   # trong luc goi dang chay, file runner bi thay bang ban moi (mv: inode moi)
    mv "$FAKE_THAY_SRC" "$FAKE_THAY_DST"
    echo "${E}[36m[run_commands]${E}[0m ls -la"
    echo "XONG" > "$MUSE_OUTBOX/$ma/XONG.txt"
    ;;
  thay_hong)   # ban moi loi cu phap
    mv "$FAKE_THAY_SRC" "$FAKE_THAY_DST"
    echo "${E}[36m[run_commands]${E}[0m ls -la"
    echo "XONG" > "$MUSE_OUTBOX/$ma/XONG.txt"
    ;;
  thuong)
    sleep "${FAKE_NGU:-0}"
    echo "${E}[36m[run_commands]${E}[0m ls -la"
    echo "   ⎿ total 8"
    echo "XONG" > "$MUSE_OUTBOX/$ma/XONG.txt"
    ;;
  treo)   # Cline treo, sinh tien trinh chau (nhu .cline mo coi dem 26/10): het han phai dung CA NHOM
    sh -c "sleep $FAKE_CHAU & wait"
    ;;
  treo_tach)   # chau tu tach phien (setsid) — chi cgroup (scope systemd) bat duoc
    setsid sleep "$FAKE_CHAU" &
    sleep 600
    ;;
  gw_dung)   # muse-gw ban 27/10 dung task vi Muse khong goi function nhieu luot (chay lau, co lenh)
    echo "${E}[36m[run_commands]${E}[0m ls"
    echo "Error: Muse trả lời 3 lượt liền không gọi function nào (từ chối...) — muse-gw dừng task này để không lặp vô hạn"
    exit 1
    ;;
  lenh_khong_xong)   # bai thuong ket thuc nhanh ma khong ghi XONG: KHONG duoc coi la chat-mode
    echo "${E}[36m[read_files]${E}[0m de-bai.md"
    echo "${E}[36m[run_commands]${E}[0m git status"
    echo "   ⎿ clean"
    ;;
esac
exit 0
GIA
chmod +x "$T/bin/cline"

# ---- moi truong runner ----
moi() { # dung lai INBOX/OUTBOX/WS sach
  rm -rf "$T/inbox" "$T/outbox" "$T/ws" "$T/home" "$T/kb" "$T/lenh" "$T/logc"
  mkdir -p "$T/inbox" "$T/outbox" "$T/ws" "$T/home/.cline-m1" "$T/home/.cline-m2" "$T/kb" "$T/lenh" "$T/logc"
  touch "$T/home/.cline-m1/.dang_nhap_ok" "$T/home/.cline-m2/.dang_nhap_ok"
  : > "$T/nhat"
}
goi() { # $1 ma, $2 luong-dong, $3 thu-tu ("" = khong co), $4 kieu GIA, $5 khong-giao (""), $6 vong (1)
  mkdir -p "$T/inbox/$1"
  {
    echo "Luồng: $2"
    echo "Vòng: ${6:-1}"
    [ -n "$3" ] && echo "Thứ tự: $3"
    [ -n "${5:-}" ] && echo "Không giao: $5"
    echo
    echo "# $1: bai thu"
    echo "GIA: $4"
    echo "Ghi ket qua vao \`/srv/muse/outbox/$1/REVIEW.md\` roi XONG.txt; khong lam duoc ghi /srv/muse/outbox/$1/KHONG-XONG.txt."
    echo "Lien quan: $1x khong doi, X$1 khong doi."
  } > "$T/inbox/$1/de-bai.md"
}
chay() { # $1 luong; them bien qua env
  env HOME="$T/home" PATH="$T/bin:$PATH" MUSE_CLINE=cline MUSE_INBOX="$T/inbox" MUSE_OUTBOX="$T/outbox" \
      MUSE_WS="$T/ws" MUSE_LOGCHUNG="$T/logc" MUSE_NGU=0 MUSE_NGU_GIUA=0 MUSE_NGU_MANG=0 MUSE_MOT_VONG=1 \
      FAKE_NHAT="$T/nhat" FAKE_KB="$T/kb" FAKE_LENH="$T/lenh" MUSE_OUTBOX="$T/outbox" \
      FAKE_CHAU="${FAKE_CHAU:-1}" ${HAN:+MUSE_HAN_GIAY=$HAN} ${KHONG_SCOPE:+MUSE_KHONG_SCOPE=$KHONG_SCOPE} \
      ${CHAT_GIAY:+MUSE_CHAT_GIAY=$CHAT_GIAY} timeout "${TO:-120}" bash "$RUNNER" "$1" >/dev/null 2>&1
}
log_dong() { grep -c -- "$2" "$T/ws/$1/chay_luong.log" 2>/dev/null; }
khoa() { mkdir -p "$T/outbox/$1/.nhan-v$2"; echo "$3 2026-10-26 00:00:00" > "$T/outbox/$1/.nhan-v$2/luong"; } # ma vong luong
nhat() { awk '{print $2}' "$T/nhat" | paste -sd' '; }

# ===== (a) chat-mode -> giao lai 1 lan -> lan 2 van chat -> KHONG-XONG CHAT-MODE =====
ca_a() {
  moi; goi MUSE-K M1 1 chat
  chay M1; chay M2   # L2 uu tien lan kia (de khong co "Không giao")
  [ "$(nhat)" = "MUSE-K MUSE-K-L2" ] || { echo "  nhat: $(nhat)"; return 1; }
  [ -f "$T/outbox/MUSE-K/DA-CHUYEN.txt" ] && grep -q '^CHAT-MODE lan 1' "$T/outbox/MUSE-K/DA-CHUYEN.txt" || { echo "  thieu DA-CHUYEN"; return 1; }
  [ ! -e "$T/outbox/MUSE-K/KHONG-XONG.txt" ] || { echo "  bai goc bi ghi KHONG-XONG"; return 1; }
  grep -q '^CHAT-MODE' "$T/outbox/MUSE-K-L2/KHONG-XONG.txt" || { echo "  L2 khong co KHONG-XONG CHAT-MODE"; return 1; }
  # de-bai L2: duong outbox doi sang ma moi, ma khac (MUSE-Kx, XMUSE-K) giu nguyen, khong con duong outbox cu
  grep -q '/srv/muse/outbox/MUSE-K-L2/REVIEW.md' "$T/inbox/MUSE-K-L2/de-bai.md" || { echo "  de-bai L2 chua doi duong"; return 1; }
  grep -q 'MUSE-Kx khong doi, XMUSE-K khong doi' "$T/inbox/MUSE-K-L2/de-bai.md" || { echo "  doi nham ma khac"; return 1; }
  ! grep -q '/srv/muse/outbox/MUSE-K/' "$T/inbox/MUSE-K-L2/de-bai.md" || { echo "  con duong outbox cu"; return 1; }
  # lenh gui Cline (tin dau cua task = khoa phien muse-gw) phai mang ma moi
  grep -q 'outbox/MUSE-K-L2/' "$T/lenh/MUSE-K-L2" || { echo "  LENH L2 khong mang ma moi"; return 1; }
  # khong co thu muc tam con sot
  [ -z "$(ls -A "$T/inbox" | grep '^\.')" ] || { echo "  sot thu muc tam"; return 1; }
}
# (a2) giao lai thanh cong o lan 2 -> XONG o L2, khong co KHONG-XONG
ca_a2() {
  moi; goi MUSE-K M1 1 chat; echo thuong > "$T/kb/MUSE-K-L2"
  chay M1; chay M2
  [ -f "$T/outbox/MUSE-K-L2/XONG.txt" ] && [ ! -e "$T/outbox/MUSE-K-L2/KHONG-XONG.txt" ] && [ -f "$T/outbox/MUSE-K/DA-CHUYEN.txt" ]
}
# ===== (b) bai binh thuong khong bi giao lai =====
ca_b() {
  moi; goi MUSE-N M1 1 lenh_khong_xong; goi MUSE-T M1 2 thuong
  chay M1
  [ "$(nhat)" = "MUSE-N MUSE-T" ] || { echo "  nhat: $(nhat)"; return 1; }
  [ ! -e "$T/inbox/MUSE-N-L2" ] && [ ! -e "$T/outbox/MUSE-N/DA-CHUYEN.txt" ] || { echo "  MUSE-N bi giao lai"; return 1; }
  grep -q '^Cline ket thuc' "$T/outbox/MUSE-N/KHONG-XONG.txt" || { echo "  MUSE-N thieu KHONG-XONG chung"; return 1; }
  [ -f "$T/outbox/MUSE-T/XONG.txt" ] && [ ! -e "$T/outbox/MUSE-T/KHONG-XONG.txt" ] && [ ! -e "$T/inbox/MUSE-T-L2" ]
}
# (b2) chat nhung chay lau hon nguong -> khong phai chat-mode
ca_b2() {
  moi; goi MUSE-K M1 1 chat
  CHAT_GIAY=0 chay M1
  [ "$(nhat)" = "MUSE-K" ] && grep -q '^Cline ket thuc' "$T/outbox/MUSE-K/KHONG-XONG.txt" && [ ! -e "$T/inbox/MUSE-K-L2" ]
}
# ===== (c) thu tu nhan: Thứ tự nho truoc, thieu = cuoi, cung thu tu theo chu cai =====
ca_c() {
  moi
  goi MUSE-A M1 2 thuong; goi MUSE-Z M1 1 thuong; goi MUSE-B M1 "" thuong; goi MUSE-Y M1 1 thuong
  goi MUSE-C M2 1 thuong   # luong khac: M1 khong nhan
  chay M1
  [ "$(nhat)" = "MUSE-Y MUSE-Z MUSE-A MUSE-B" ] || { echo "  nhat: $(nhat)"; return 1; }
  [ ! -e "$T/outbox/MUSE-C" ] || { echo "  M1 cham goi cua M2"; return 1; }
}
# ===== (d) "Luồng: M1|M2" + "Không giao: M1" =====
ca_d() {
  moi
  goi MUSE-D "M1|M2" 1 thuong M1
  goi MUSE-E "M1|M2" 2 thuong
  chay M1
  [ "$(nhat)" = "MUSE-E" ] || { echo "  M1 nhat: $(nhat)"; return 1; }
  : > "$T/nhat"
  chay M2
  [ "$(nhat)" = "MUSE-D" ] || { echo "  M2 nhat: $(nhat)"; return 1; }
  grep -q '^M1 ' "$T/outbox/MUSE-E/.nhan-v1/luong" && grep -q '^M2 ' "$T/outbox/MUSE-D/.nhan-v1/luong"
}
# (d2) hai luong chay dong thoi tren cung hang "M1|M2": moi goi dung 1 lan
ca_d2() {
  moi
  for i in 1 2 3 4 5 6; do goi "MUSE-P$i" "M1|M2" 1 thuong; done
  ( FAKE_NGU=1; export FAKE_NGU; chay M1 ) & p1=$!
  ( FAKE_NGU=1; export FAKE_NGU; chay M2 ) & p2=$!
  wait $p1 $p2
  local tong lap
  tong=$(wc -l < "$T/nhat"); lap=$(awk '{print $2}' "$T/nhat" | sort | uniq -d | wc -l)
  [ "$tong" -eq 6 ] && [ "$lap" -eq 0 ] || { echo "  tong=$tong lap=$lap: $(cat "$T/nhat" | paste -sd,)"; return 1; }
  # ca 2 luong deu co viec (khong ep, nhung voi 6 goi x 1s gan nhu chac chan)
  awk '{print $1}' "$T/nhat" | sort -u | paste -sd' ' | grep -q 'M1 M2' || echo "  (ghi chu: chi 1 luong nhan viec)"
}
# (d3) tuong thich cu: "Luong: M2" khong dau, **Luồng:** dam
ca_d3() {
  moi
  mkdir -p "$T/inbox/MUSE-O1" "$T/inbox/MUSE-O2"
  printf 'Luong: M2\nGIA: thuong\n' > "$T/inbox/MUSE-O1/de-bai.md"
  printf '**Luồng:** M1\nGIA: thuong\n' > "$T/inbox/MUSE-O2/de-bai.md"
  chay M1; [ "$(nhat)" = "MUSE-O2" ] || { echo "  M1 nhat: $(nhat)"; return 1; }
  : > "$T/nhat"; chay M2; [ "$(nhat)" = "MUSE-O1" ] || { echo "  M2 nhat: $(nhat)"; return 1; }
}
# ===== (e) cho.sh: 0 thay mau / 1 het gio / 2 sai tham so =====
ca_e() {
  local f="$T/cho.log" rc
  : > "$f"
  ( sleep 2; echo "dang chay"; echo "KET THUC rc=0" ) >> "$f" &
  bash "$CHO" "$f" 'KET THUC rc=' 10 > "$T/cho.out" 2>&1; rc=$?
  [ $rc -eq 0 ] && grep -q '^THAY MAU' "$T/cho.out" && grep -q 'dang chay' "$T/cho.out" || { echo "  thay mau rc=$rc"; return 1; }
  bash "$CHO" "$f" 'KHONG BAO GIO CO' 2 > "$T/cho.out" 2>&1; rc=$?
  [ $rc -eq 1 ] && grep -q '^HET GIO' "$T/cho.out" && grep -q 'KET THUC rc=0' "$T/cho.out" || { echo "  het gio rc=$rc"; return 1; }
  # tu-byte: mau nam truoc byte -> khong tinh
  bash "$CHO" "$f" 'KET THUC' 1 "$(stat -c %s "$f")" > /dev/null 2>&1; rc=$?
  [ $rc -eq 1 ] || { echo "  tu-byte rc=$rc"; return 1; }
  for args in "" "$f" "$f x 26" "$f x 0" "$f x abc" "$f ( 5" "$f x 5 -1" "$f x 5 0 thua"; do
    # shellcheck disable=SC2086
    bash "$CHO" $args > /dev/null 2>&1; rc=$?
    [ $rc -eq 2 ] || { echo "  tham so '$args' rc=$rc (can 2)"; return 1; }
  done
}

# ===== (f) loi quyen khi giu khoa: khong quay nong, log 1 lan, goi khac van chay =====
ca_quyen() {
  moi; goi MUSE-Q M1 1 thuong; goi MUSE-R M1 2 thuong; goi MUSE-S M1 1 thuong; goi MUSE-U M1 1 thuong
  mkdir -p "$T/outbox/MUSE-Q"; chmod 555 "$T/outbox/MUSE-Q"          # outbox khong ghi duoc
  mkdir -p "$T/outbox/MUSE-S"; : > "$T/outbox/MUSE-S/.nhan-v1"        # cho khoa bi chiem boi FILE (khong phai luong khac)
  khoa MUSE-U 1 M1; chmod 555 "$T/outbox/MUSE-U"                      # khoa cua chinh minh nhung outbox khong ghi duoc
  local rc n tong m
  TO=5 chay M1; rc=$?
  chmod 755 "$T/outbox/MUSE-Q" "$T/outbox/MUSE-U"
  tong=$(wc -l < "$T/ws/M1/chay_luong.log")
  for m in MUSE-Q MUSE-S MUSE-U; do
    n=$(log_dong M1 "LOI khoa $m")
    [ "$n" -eq 1 ] || { echo "  $m log_loi=$n rc=$rc tong_log=$tong nhat=$(nhat)"; return 1; }
  done
  [ "$rc" -eq 0 ] && [ "$tong" -lt 12 ] && [ "$(nhat)" = "MUSE-R" ] \
    || { echo "  rc=$rc tong_log=$tong nhat=$(nhat)"; return 1; }
}
# ===== (g) luong khac dang giu khoa vong hien tai: khong nhan, khong quay nong =====
ca_khoa_khac() {
  moi; goi MUSE-H "M1|M2" 1 thuong; khoa MUSE-H 1 M1
  local rc
  TO=5 chay M2; rc=$?
  [ "$rc" -eq 0 ] && [ -z "$(nhat)" ] && [ "$(wc -l < "$T/ws/M2/chay_luong.log")" -lt 5 ] \
    || { echo "  rc=$rc nhat=$(nhat) log=$(wc -l < "$T/ws/M2/chay_luong.log")"; return 1; }
}
# ===== (h) Vòng 2: khoa theo vong =====
ca_vong2() {
  moi
  goi MUSE-V "M1|M2" 1 thuong M1 2; khoa MUSE-V 1 M1   # vong 1 M1 da lam; vong 2 cam M1 -> M2 phai nhan
  goi MUSE-W "M1|M2" 2 thuong "" 2; khoa MUSE-W 2 M1   # vong 2 M1 dang giu (vd sau loi mang) -> M2 khong nhan, M1 nhan lai
  local rc
  TO=10 chay M2; rc=$?
  [ "$rc" -eq 0 ] && [ "$(nhat)" = "MUSE-V" ] || { echo "  M2 rc=$rc nhat=$(nhat)"; return 1; }
  grep -q '^M2 ' "$T/outbox/MUSE-V/.nhan-v2/luong" && grep -q '^M1 ' "$T/outbox/MUSE-V/.nhan-v1/luong" \
    || { echo "  khoa MUSE-V sai"; return 1; }
  : > "$T/nhat"
  TO=10 chay M1; rc=$?
  [ "$rc" -eq 0 ] && [ "$(nhat)" = "MUSE-W" ] || { echo "  M1 rc=$rc nhat=$(nhat)"; return 1; }
}

# ===== (i) het han: dung CA NHOM tien trinh, 0 tien trinh sot, rc=124, KHONG-XONG =====
ca_han() { # $1 = "" (scope systemd neu co) | 1 (ep setsid); $2 kieu Cline gia (treo)
  local chau=$((90000 + RANDOM))
  moi; goi MUSE-H M1 1 "${2:-treo}"
  FAKE_CHAU=$chau HAN=3 KHONG_SCOPE=$1 CHAT_GIAY=0 chay M1
  sleep 1
  ! pgrep -u "$(id -u)" -f "^sleep $chau\$" >/dev/null || { echo "  con tien trinh sot: $(pgrep -u "$(id -u)" -af "^sleep $chau\$")"; pkill -u "$(id -u)" -f "^sleep $chau\$"; return 1; }
  [ "$(log_dong M1 'xong MUSE-H rc=124')" = 1 ] || { echo "  log: $(grep 'xong MUSE-H' "$T/ws/M1/chay_luong.log")"; return 1; }
  grep -q '^Cline ket thuc (rc=124)' "$T/outbox/MUSE-H/KHONG-XONG.txt" || return 1
  # unit scope khong nam lai (failed) -> luot sau cung goi khong trung ten unit
  ! systemctl --user list-units --type=scope --all --no-pager --plain 2>/dev/null | grep -q "muse-M1-MUSE-H-"
}
ca_han_scope() { ca_han ""; }
ca_han_setsid() { ca_han 1; }
ca_han_tach() { ca_han "" treo_tach; }
# ===== (j) muse-gw dung task (khong goi function) -> CHAT-MODE, giao lai L2 uu tien lan kia =====
ca_gw() {
  moi; goi MUSE-G M1 1 gw_dung
  CHAT_GIAY=0 chay M1
  [ "$(nhat)" = "MUSE-G" ] || { echo "  nhat: $(nhat) (L2 khong duoc ve lai M1)"; return 1; }
  grep -q '^CHAT-MODE lan 1: muse-gw' "$T/outbox/MUSE-G/DA-CHUYEN.txt" || { echo "  thieu DA-CHUYEN"; return 1; }
  [ "$(grep -cE '^Luồng: M1\|M2$' "$T/inbox/MUSE-G-L2/de-bai.md")" = 1 ] && grep -q '^Không giao: M1$' "$T/inbox/MUSE-G-L2/de-bai.md" || { echo "  L2 chua doi lan"; return 1; }
  chay M2
  [ "$(nhat)" = "MUSE-G MUSE-G-L2" ] || { echo "  M2 khong nhan L2: $(nhat)"; return 1; }
}
# (j2) de da co "Không giao" (luat nguoi cham khac nguoi lam) -> L2 giu nguyen Luồng/Không giao
ca_gw2() {
  moi; goi MUSE-G M1 1 gw_dung M2
  CHAT_GIAY=0 chay M1
  grep -q '^Luồng: M1$' "$T/inbox/MUSE-G-L2/de-bai.md" && grep -q '^Không giao: M2$' "$T/inbox/MUSE-G-L2/de-bai.md" \
    && [ "$(grep -c '^Không giao' "$T/inbox/MUSE-G-L2/de-bai.md")" = 1 ]
}

kiem "(i) het han (scope systemd): 0 tien trinh sot, rc=124" ca_han_scope
kiem "(i2) het han (setsid): 0 tien trinh sot, rc=124" ca_han_setsid
kiem "(i3) het han, chau tu setsid (scope systemd): 0 sot" ca_han_tach
kiem "(j) muse-gw dung task -> CHAT-MODE, L2 sang lan kia" ca_gw
kiem "(j2) L2 giu Không giao san co" ca_gw2
kiem "(a) chat-mode -> giao lai L2 -> lan 2 KHONG-XONG CHAT-MODE" ca_a
kiem "(a2) chat-mode -> L2 lam duoc -> XONG" ca_a2
kiem "(b) bai co run_commands ket thuc nhanh khong bi giao lai; bai XONG khong bi giao lai" ca_b
kiem "(b2) chat nhung lau hon nguong -> khong giao lai" ca_b2
kiem "(c) thu tu nhan theo Thứ tự roi chu cai, thieu Thứ tự = cuoi" ca_c
kiem "(d) Luồng M1|M2 + Không giao" ca_d
kiem "(d2) 2 luong dong thoi khong nhan trung goi" ca_d2
kiem "(d3) tuong thich Luong khong dau / **Luồng:**" ca_d3
kiem "(e) cho.sh ma thoat 0/1/2" ca_e
kiem "(f) loi quyen giu khoa: log 1 lan, khong quay nong, goi khac van chay" ca_quyen
kiem "(g) luong khac giu khoa vong hien tai: khong nhan, khong quay nong" ca_khoa_khac
kiem "(h) Vòng 2: khoa .nhan-v<Vòng> rieng tung vong" ca_vong2

# ===== (n3) co bao tri muse-gw: khong nhan goi moi; khong co -> nhan; co qua han -> canh bao =====
ca_n3a() {
  moi; goi MUSE-BT M1 1 thuong; mkdir -p "$T/home/.muse-gw-m1"; touch "$T/home/.muse-gw-m1/MAINTENANCE"
  chay M1
  [ -z "$(nhat)" ] && [ -z "$(ls -d "$T"/outbox/MUSE-BT/.nhan-v* 2>/dev/null)" ] && [ "$(log_dong M1 'bao tri muse-gw')" = 1 ]
}
ca_n3b() {
  moi; goi MUSE-BT M1 1 thuong
  chay M1
  [ "$(nhat)" = "MUSE-BT" ] && [ -f "$T/outbox/MUSE-BT/XONG.txt" ] && [ "$(log_dong M1 'bao tri')" = 0 ]
}
ca_n3c() {
  moi; goi MUSE-BT M1 1 thuong; mkdir -p "$T/home/.muse-gw-m1"; touch -d '3 hours ago' "$T/home/.muse-gw-m1/MAINTENANCE"
  chay M1
  [ -z "$(nhat)" ] && [ "$(log_dong M1 'CANH BAO: co bao tri muse-gw qua 2 gio')" = 1 ]
}
ca_n3d() {   # cờ mới (chưa quá ngưỡng) -> KHÔNG cảnh báo
  moi; goi MUSE-BT M1 1 thuong; mkdir -p "$T/home/.muse-gw-m1"; touch "$T/home/.muse-gw-m1/MAINTENANCE"
  chay M1
  [ "$(log_dong M1 'CANH BAO')" = 0 ]
}
kiem "(n3a) co bao tri -> khong nhan goi, log bao tri 1 lan" ca_n3a
kiem "(n3b) khong co -> nhan goi nhu cu" ca_n3b
kiem "(n3c) co cu hon nguong -> CANH BAO qua 2 gio" ca_n3c
kiem "(n3d) co moi -> khong canh bao" ca_n3d

# ===== (nl) runner tu nap lai khi file bi thay, chi luc ranh; goi dang chay giu nguyen XONG/rc =====
ca_nl() { # $1 kieu goi dau (thay_runner | thay_hong)
  moi; local goc=$RUNNER R="$T/r/chay_luong.sh"
  mkdir -p "$T/r"; cp "$RUNNER" "$R"
  if [ "$1" = thay_runner ]; then
    sed 's/^ghi "bat dau luong \$LUONG, tai khoan \$CFG"$/&; ghi "BAN_MOI"/' "$R" > "$T/r/moi.sh"
  else
    { cat "$R"; echo 'if then fi ((('; } > "$T/r/moi.sh"
  fi
  goi MUSE-NA M1 1 "$1"; goi MUSE-NB M1 2 thuong
  RUNNER=$R FAKE_THAY_SRC="$T/r/moi.sh" FAKE_THAY_DST="$R" chay M1
  RUNNER=$goc
  local ok=1
  [ "$(nhat)" = "MUSE-NA MUSE-NB" ] || { echo "  nhat: $(nhat)"; ok=0; }
  [ -f "$T/outbox/MUSE-NA/XONG.txt" ] && [ -f "$T/outbox/MUSE-NB/XONG.txt" ] || { echo "  thieu XONG"; ok=0; }
  [ "$(log_dong M1 'xong MUSE-NA rc=0')" = 1 ] || { echo "  thieu dong xong NA rc=0"; ok=0; }
  if [ "$1" = thay_runner ]; then
    [ "$(log_dong M1 'nap lai ban runner moi')" = 1 ] && [ "$(log_dong M1 'BAN_MOI')" = 1 ] || { echo "  khong nap lai"; ok=0; }
    # nap lai SAU khi NA xong, TRUOC khi nhan NB
    [ "$(grep -n -e 'xong MUSE-NA' -e 'nap lai' -e 'nhan MUSE-NB' "$T/ws/M1/chay_luong.log" | cut -d' ' -f3- | sed 's/ .*//' | paste -sd' ')" = "xong nap nhan" ] \
      || { echo "  thu tu sai"; ok=0; }
  else
    [ "$(log_dong M1 'loi cu phap')" = 1 ] && [ "$(log_dong M1 'nap lai')" = 0 ] || { echo "  ban hong van nap"; ok=0; }
  fi
  [ "$ok" = 1 ]
}
ca_nl_moi() { ca_nl thay_runner; }
ca_nl_hong() { ca_nl thay_hong; }
# ===== (dp) M3 la lan du phong: khong nhan goi "bất kỳ", chi nhan goi ghi ro M3 =====
ca_dp() {
  moi; mkdir -p "$T/home/.cline-m3"; touch "$T/home/.cline-m3/.dang_nhap_ok"
  goi MUSE-DPA "bất kỳ" 1 thuong
  chay M3
  [ "$(nhat)" = "" ] || { echo "  M3 nhan goi bat ky: $(nhat)"; return 1; }
  goi MUSE-DPB M3 2 thuong
  chay M3
  [ "$(nhat)" = "MUSE-DPB" ] || { echo "  M3 khong nhan goi ghi ro M3: $(nhat)"; return 1; }
  chay M1
  [ "$(nhat)" = "MUSE-DPB MUSE-DPA" ] || { echo "  M1 khong nhan goi bat ky: $(nhat)"; return 1; }
}
# (dp2) chia tai BAT (tai_lan.py ghi m3_tai) -> M3 nhan goi bat ky; CHAT-MODE giao lai gom M3
ca_dp2() {
  moi; mkdir -p "$T/home/.cline-m3"; touch "$T/home/.cline-m3/.dang_nhap_ok"
  echo "BAT 1" > "$T/logc/m3_tai"
  goi MUSE-DPA "bất kỳ" 1 thuong
  chay M3
  [ "$(nhat)" = "MUSE-DPA" ] || { echo "  M3 khong nhan goi bat ky khi BAT: $(nhat)"; return 1; }
  goi MUSE-G M1 1 gw_dung
  CHAT_GIAY=0 chay M1
  grep -qE '^Luồng: M1\|M2\|M3$' "$T/inbox/MUSE-G-L2/de-bai.md" || { echo "  L2 khong gom M3 khi BAT"; return 1; }
}
kiem "(dp2) chia tai BAT: M3 nhan goi bat ky, giao lai CHAT-MODE gom M3" ca_dp2
kiem "(dp) M3 du phong: bo goi bat ky, nhan goi ghi ro M3; M1 van nhan goi bat ky" ca_dp
kiem "(nl1) file runner bi thay -> nap lai luc ranh, goi dang chay giu XONG/rc, goi sau chay ban moi" ca_nl_moi
kiem "(nl2) ban moi loi cu phap -> giu ban cu, log 1 lan, van chay tiep" ca_nl_hong

dot_bien() { # $1 ten, $2 bieu thuc sed, $3 ca phai DO
  local M="$T/dotbien.sh" goc=$RUNNER
  sed "$2" "$RUNNER" > "$M"
  if cmp -s "$M" "$RUNNER"; then echo "SAI  dot bien '$1' khong ap duoc"; sai=$((sai+1)); return; fi
  RUNNER=$M
  if "$3" > /dev/null 2>&1; then echo "SAI  dot bien '$1': $3 van XANH"; sai=$((sai+1))
  else echo "DAT  dot bien '$1': $3 DO"; dat=$((dat+1)); fi
  RUNNER=$goc
}
if [ "${1:-}" = "--dot-bien" ]; then
  echo "--- DOT BIEN ---"
  dot_bien "bo dieu kien 0 run_commands" 's/if \[ "\$nrc" -eq 0 \]; then/if true; then/' ca_b
  dot_bien "bo chan goi loi khoa (BO_QUA)" 's/\[ "\$kq" -eq 2 \] && BO_QUA\[\$ma\]=1/:/' ca_quyen
  dot_bien "loi khoa coi nhu luong khac giu" 's/\[ -d "\$k" \] || return 2/[ -d "$k" ] || return 1/' ca_quyen
  dot_bien "bo kiem outbox ghi duoc" '/\[ -w "\$OUTBOX\/\$1" \] || return 2/d' ca_quyen
  dot_bien "bo kiem khoa theo vong o nhan_duoc" '/\[ -d "\$OUTBOX\/\$ma\/\.nhan-v\$v" \]/d' ca_khoa_khac
  dot_bien "khong dung scope systemd" 's/^CO_SCOPE=0$/CO_SCOPE=0; MUSE_KHONG_SCOPE=1/' ca_han_tach
  dot_bien "bo nhan dien muse-gw dung task" 's/liền không gọi function/XYZ_KHONG_CO/' ca_gw
  dot_bien "L2 khong doi lan" 's/|| doi_lan_kia /|| true /' ca_gw
  dot_bien "khoa khong theo vong (vong_cua luon 1)" 's/^vong_cua() {.*/vong_cua() { echo 1; }/' ca_vong2
  dot_bien "bo khoi kiem co bao tri" 's/if \[ -e "\$CO_BAO_TRI" \]; then/if false; then/' ca_n3a
  dot_bien "lan du phong nhan goi bat ky" 's/la_du_phong "\$LUONG" \&\& return 1; return 0;/return 0;/' ca_dp
  dot_bien "bo doc trang thai chia tai" 's/^m3_bat() {.*/m3_bat() { false; }/' ca_dp2
  dot_bien "khong tu nap lai" 's/; exec bash "\$TU_THAN" "\$LUONG"$/; :/' ca_nl_moi
  dot_bien "nap ca ban loi cu phap" 's/if bash -n "\$TU_THAN" 2>\/dev\/null; then/if true; then/' ca_nl_hong
fi
echo "TONG: dat $dat, sai $sai"
[ "$sai" -eq 0 ]
