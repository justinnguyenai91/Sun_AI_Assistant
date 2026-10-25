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
  thuong)
    sleep "${FAKE_NGU:-0}"
    echo "${E}[36m[run_commands]${E}[0m ls -la"
    echo "   ⎿ total 8"
    echo "XONG" > "$MUSE_OUTBOX/$ma/XONG.txt"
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
goi() { # $1 ma, $2 luong-dong, $3 thu-tu ("" = khong co), $4 kieu GIA, $5 khong-giao ("")
  mkdir -p "$T/inbox/$1"
  {
    echo "Luồng: $2"
    echo "Vòng: 1"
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
      ${CHAT_GIAY:+MUSE_CHAT_GIAY=$CHAT_GIAY} timeout 120 bash "$RUNNER" "$1" >/dev/null 2>&1
}
nhat() { awk '{print $2}' "$T/nhat" | paste -sd' '; }

# ===== (a) chat-mode -> giao lai 1 lan -> lan 2 van chat -> KHONG-XONG CHAT-MODE =====
ca_a() {
  moi; goi MUSE-K M1 1 chat
  chay M1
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
  chay M1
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

kiem "(a) chat-mode -> giao lai L2 -> lan 2 KHONG-XONG CHAT-MODE" ca_a
kiem "(a2) chat-mode -> L2 lam duoc -> XONG" ca_a2
kiem "(b) bai co run_commands ket thuc nhanh khong bi giao lai; bai XONG khong bi giao lai" ca_b
kiem "(b2) chat nhung lau hon nguong -> khong giao lai" ca_b2
kiem "(c) thu tu nhan theo Thứ tự roi chu cai, thieu Thứ tự = cuoi" ca_c
kiem "(d) Luồng M1|M2 + Không giao" ca_d
kiem "(d2) 2 luong dong thoi khong nhan trung goi" ca_d2
kiem "(d3) tuong thich Luong khong dau / **Luồng:**" ca_d3
kiem "(e) cho.sh ma thoat 0/1/2" ca_e

if [ "${1:-}" = "--dot-bien" ]; then
  echo "--- DOT BIEN: bo dieu kien 0 run_commands ---"
  M="$T/dotbien.sh"
  sed 's/if \[ "\$nrc" -eq 0 \]; then/if true; then/' "$RUNNER" > "$M"
  if cmp -s "$M" "$RUNNER"; then echo "SAI  dot bien khong ap duoc (khong tim thay dieu kien)"; sai=$((sai+1))
  else
    RUNNER_GOC=$RUNNER; RUNNER=$M
    if ca_b > /dev/null; then echo "SAI  dot bien: (b) van XANH — test khong bat duoc"; sai=$((sai+1))
    else echo "DAT  dot bien: (b) DO nhu mong doi"; dat=$((dat+1)); fi
    RUNNER=$RUNNER_GOC
  fi
fi
echo "TONG: dat $dat, sai $sai"
[ "$sai" -eq 0 ]
