#!/usr/bin/env bash
# Xuất gói việc cho luồng phụ Muse (chủ SP 18/10/2026).
# Dùng: [THU_TU=1|2] Tools/muse_xuat.sh <mã> <M1|M2> <file nội dung đề bài> [kèm...]
#   Hàng đợi (chủ SP 18/10): tối đa 2 gói chờ/luồng; chay_luong nhặt theo thứ tự tên thư mục, nên đặt mã sao cho
#   gói "Thứ tự: 1" đứng trước theo bảng chữ cái.
#   kèm = đường dẫn trong repo (lấy từ sun/job, kể cả file trong vùng bị loại, vd Backend/tests/eval/expected.py)
#         hoặc file tuyệt đối ngoài repo (chép vào kem/ của gói).
# Gói gồm: toàn bộ mã sun/job (Backend trừ tests, Frontend, Tools) + CLAUDE.md + kèm, git init 1 commit gốc.
# Loại: Backend/tests (gồm eval/snapshots), _data, docs (trừ khi kèm), Tools/giam_sat_113, deploy, .claude,
#       .env*, groq_keys*, khoá. Quét bí mật trên bản xuất — có kết quả thì DỪNG, không đưa vào inbox.
# Không bao giờ kèm câu trả lời / số liệu Sun.
set -euo pipefail
MA="${1:?Can ma viec}"; LUONG="${2:?Can M1 hoac M2}"; DEBAI="${3:?Can file noi dung de bai}"; shift 3
case "$LUONG" in M1|M2) ;; *) echo "Luong phai la M1 hoac M2" >&2; exit 2;; esac
[[ "$MA" =~ ^[A-Za-z0-9_-]{2,40}$ ]] || { echo "Ma viec khong hop le" >&2; exit 2; }
JOB=/home/sun_agent/sun/.claude/worktrees/job
# MUSE_REF: gốc khác sun/job HEAD (vd làm lại một bài đã gộp, cần gốc trước lần gộp đó — chủ SP 21/10 Laguna)
REF=${MUSE_REF:-sun/job}
INBOX=/srv/muse/inbox
GOC=$(git -C "$JOB" rev-parse --short "$REF")
sg muse_share -c "test ! -e '$INBOX/$MA'" || { echo "Da co $INBOX/$MA — goi vong moi bang Tools/muse_nhan.sh $MA --vong <file>" >&2; exit 2; }

TMP=$(mktemp -d); SRC="$TMP/$MA"; mkdir -p "$SRC"
git -C "$JOB" archive "$REF" -- Backend Frontend Tools CLAUDE.md \
  ':(exclude)Backend/tests' ':(exclude)Tools/giam_sat_113' ':(exclude)Tools/vcpkg' \
  ':(exclude,glob)**/.env*' ':(exclude,glob)**/groq_keys*.txt' | tar -x -C "$SRC"
mkdir -p "$SRC/kem"
for k in "$@"; do
  if [[ "$k" = /* ]]; then
    cp "$k" "$SRC/kem/"
  else
    mkdir -p "$SRC/$(dirname "$k")"
    git -C "$JOB" show "$REF:$k" > "$SRC/$k"
  fi
done
rmdir "$SRC/kem" 2>/dev/null || true
# Lưới thứ hai: bỏ mọi file khoá/bí mật còn sót (chỉ trong thư mục tạm của mình).
find "$SRC" \( -name '.env' -o -name '.env.*' ! -name '.env.example' -o -name 'groq_keys*.txt' \
  -o -name '*.pem' -o -name '*.key' -o -name 'id_rsa*' -o -name 'id_ed25519*' \) -type f -delete

{
  echo "Luồng: $LUONG"
  echo "Vòng: 1"
  echo "Thứ tự: ${THU_TU:-1}"
  echo
  cat "$DEBAI"
  cat <<EOF

## Quy ước chung (mọi việc Muse)
- Thư mục này là một git repo, commit gốc = sun/job $GOC (đã loại test, dữ liệu, khoá). Không có mạng nội bộ, DB, Docker — đừng thử nối.
- Chỉ sửa đúng các file trong mục "File được sửa". Không thêm thư viện. Không đưa khoá, mật khẩu, email người thật, số liệu sản xuất thật vào file nào.
- Git: commit trên nhánh hiện tại (master của gói; luật nhánh \`sun/<mã>\` trong CLAUDE.md KHÔNG áp dụng cho gói này — Sun tự tạo nhánh khi nhận). Danh tính git đã đặt sẵn trong gói: không đổi user.name/user.email.
- Gói chỉ có những bộ test của dự án được kèm theo đề (nếu có, trong Backend/tests). Chạy hết các bộ đó trước và sau khi sửa; bộ nào mới đỏ phải giải thích trong XONG.txt. Ghi thêm danh sách nơi gọi các hàm đã sửa (file:dòng) để Sun chạy các bộ không kèm được.
- Không mở kết nối tới bất kỳ cổng nào trên máy (127.0.0.1, localhost, 192.168.x), ngoài các bộ test có sẵn trong gói. Không chạy psql, redis-cli, hay curl/nc tới localhost. (chủ SP 24/10 v3 — Sun quét cline.log khi nhận bài; vi phạm thì bài bị từ chối.)
- Nguyên tắc cứng: phân tích gốc rễ TRƯỚC khi sửa; sửa đúng tầng, không vá rải rác theo từng giá trị lỗi; không bịa số/không đoán; test đỏ trên mã cũ trước, xanh sau; đột biến SAU commit phải đỏ; chỗ cùng loại liệt kê file:dòng + phân loại, KHÔNG sửa ngoài file được phép.
- XONG.txt mở đầu bằng 4 mục: GOC RE / VI SAO TANG NAY / CHO CUNG LOAI / TU CHAM (TẬN GỐC / NỬA / VÁ + lý do).
- Trả bài: commit trên nhánh hiện tại, rồi \`rm -f /srv/muse/outbox/$MA/*.patch; git format-patch \$(git rev-list --max-parents=0 HEAD)..HEAD -o /srv/muse/outbox/$MA/\` (luôn xuất TOÀN BỘ commit từ gốc), rồi ghi /srv/muse/outbox/$MA/XONG.txt bằng tiếng Việt: đã làm gì, lệnh test đã chạy + kết quả, điều chưa chắc.
- Không làm được: ghi /srv/muse/outbox/$MA/KHONG-XONG.txt nêu lý do.
- **Vòng sau:** nếu thư mục có file PHAN-HOI-v*.md, đọc file số lớn nhất TRƯỚC, sửa đúng các lỗi trong đó (commit thêm, không viết lại lịch sử), rồi trả bài như trên.
EOF
} > "$SRC/de-bai.md"
echo "$GOC" > "$SRC/.goc_sun_job"

git -C "$SRC" init -q
git -C "$SRC" -c user.name=sun-xuat -c user.email=sun-xuat@local add -A
git -C "$SRC" -c user.name=sun-xuat -c user.email=sun-xuat@local commit -q -m "Gốc $MA từ sun/job $GOC"
# Danh tính commit của luồng đặt sẵn trong gói: không đặt thì agent tự chọn (C30N 24/10 chép sun-xuat từ commit gốc).
git -C "$SRC" config user.name "Muse $LUONG"
git -C "$SRC" config user.email "${LUONG,,}@muse.local"
if ! python3 "$JOB/Tools/kiem_bi_mat.py" HEAD --repo "$SRC"; then
  echo "DUNG: ban xuat co bi mat — khong dua vao inbox (goi o $SRC)" >&2; exit 1
fi
if grep -rIlE "[A-Za-z0-9._%+-]+@(dongjin[a-z]*|gmail)\.com" "$SRC" --exclude-dir=.git | head -5 | grep -q .; then
  echo "DUNG: ban xuat co email nguoi that:" >&2
  grep -rIlE "[A-Za-z0-9._%+-]+@(dongjin[a-z]*|gmail)\.com" "$SRC" --exclude-dir=.git | head -5 >&2
  exit 1
fi
sg muse_share -c "cp -r '$SRC' '$INBOX/$MA' && chgrp -R muse_share '$INBOX/$MA' && chmod -R g+rwX '$INBOX/$MA'"
echo "Da giao $MA cho $LUONG (goc sun/job $GOC, $(git -C "$SRC" ls-files | wc -l) file)"
