#!/usr/bin/env bash
# Xuất gói việc cho luồng phụ Muse (chủ SP 18/10/2026).
# Dùng: [THU_TU=1|2] [MUSE_THU=1 (chạy thử, không giao)] Tools/muse_xuat.sh <mã> <M1|M2> <file nội dung đề bài> [kèm...]
#   Hàng đợi (chủ SP 18/10): tối đa 2 gói chờ/luồng; chay_luong nhặt theo thứ tự tên thư mục, nên đặt mã sao cho
#   gói "Thứ tự: 1" đứng trước theo bảng chữ cái.
#   kèm = đường dẫn trong repo (lấy từ sun/job, kể cả file trong vùng bị loại, vd Backend/tests/eval/expected.py)
#         hoặc file tuyệt đối ngoài repo (chép vào kem/ của gói).
# Gói gồm (docs/phien/muse-hop-cat.md mục e, chủ SP v2 24/10): mã sun/job (Backend kể cả tests, Frontend, Tools,
#   Khaosat, docker-compose*.yml) + CLAUDE.md + đúng 4 file docs (e.2) + constraints.txt (pip freeze .venv) + kèm,
#   git init 1 commit gốc. KHÔNG BAO GIỜ git bundle (lịch sử có .env khoá thật).
# Loại: các bộ/file trong Tools/muse_loai.txt (lịch sử git, docs bị loại, dữ liệu thật, docker cứng, IP container —
#   chép vào Backend/tests/muse_loai.txt của gói), eval/snapshots, _data, docs khác, Tools/giam_sat_113, .claude, khoá.
# Quét TOÀN gói (e.3): chặn theo tên, nhị phân chỉ đuôi trắng, số file quét == số file gói, bí mật, email — lệch là DỪNG.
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
DOCS_DUOC=(docs/ten-goi/ung-vien-B07.csv docs/khao-sat-v2.md docs/cau-hoi-theo-vai-tro.md docs/khao-sat-hero-mau.html)
git -C "$JOB" archive "$REF" -- Backend Frontend Tools Khaosat CLAUDE.md ':(glob)docker-compose*.yml' "${DOCS_DUOC[@]}" \
  ':(exclude)Backend/tests/eval/snapshots' ':(exclude)Backend/tests/eval/reports' \
  ':(exclude)Tools/giam_sat_113' ':(exclude)Tools/vcpkg' \
  ':(exclude,glob)**/.env*' ':(exclude,glob)**/groq_keys*.txt' | tar -x -C "$SRC"
# Bỏ các bộ/file trong danh sách loại (đọc bản ở REF, không phải bản đang sửa dở).
LOAI=$(git -C "$JOB" show "$REF:Tools/muse_loai.txt")
while IFS='|' read -r f _; do
  f="${f%"${f##*[![:space:]]}"}"
  [[ -z "$f" || "$f" = \#* ]] && continue
  [[ "$f" =~ ^[A-Za-z0-9_./-]+$ && "$f" != *..* ]] || { echo "DUNG: dong muse_loai.txt la: $f" >&2; exit 1; }
  rm -f "$SRC/Backend/tests/$f"
done <<< "$LOAI"
printf '%s\n' "$LOAI" > "$SRC/Backend/tests/muse_loai.txt"
# e.4: ghim phiên bản như .venv của Sun.
/home/sun_agent/sun/.venv/bin/pip freeze --exclude-editable > "$SRC/constraints.txt"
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
# e.3.3 Chặn theo tên: còn sót file khoá/bản dump nào (kể cả trong kem/) thì DỪNG, không lặng lẽ xoá.
CAM=$(find "$SRC" \( -name '.env*' -o -name 'groq_keys*' -o -name '*.pem' -o -name '*.key' -o -name 'id_*' \
  -o -name '*.dump' -o -name '*.sql.gz' \) -print)
[ -z "$CAM" ] || { echo "DUNG: goi co file bi chan theo ten (goi o $SRC):" >&2; echo "$CAM" >&2; exit 1; }

{
  echo "Luồng: $LUONG"
  echo "Vòng: 1"
  echo "Thứ tự: ${THU_TU:-1}"
  echo
  cat "$DEBAI"
  cat <<EOF

## Quy ước chung (mọi việc Muse)
- Thư mục này là một git repo, commit gốc = sun/job $GOC (đã loại dữ liệu thật, khoá, lịch sử git). Không có mạng nội bộ, DB MES — đừng thử nối.
- Môi trường Python: \`python3.12 -m venv .venv && .venv/bin/pip install -r Backend/requirements.txt -r Backend/requirements-dev.txt -c constraints.txt\` (một lần mỗi gói), chạy test bằng \`.venv/bin/python\` từ thư mục Backend.
- Docker: muse_dev có Docker rootless (DOCKER_HOST=unix:///run/user/1003/docker.sock, image sun-postgres). MỌI lượt chạy bộ test dùng docker và MỌI lượt \`tests/run_all.py\` PHẢI đi qua \`/srv/muse/tools/tang1_muse.sh <lệnh> [đối số]\` (giữ slot chung toàn máy, tối đa 2; Sun được ưu tiên — chờ là bình thường). Không mở cổng, không \`-p\`, không đổi cấu hình docker; container tự tạo phải \`rm -f\` khi xong.
- Bộ test: Backend/tests có sẵn, TRỪ các bộ trong \`Backend/tests/muse_loai.txt\` (lý do từng bộ ghi trong đó — tester Claude chạy chúng trước khi gộp). Không chạy \`run_all.py\` trần (nó vẫn liệt kê các bộ bị loại) — chạy từng bộ liên quan.
- Chỉ sửa đúng các file trong mục "File được sửa". Không thêm thư viện. Không đưa khoá, mật khẩu, email người thật, số liệu sản xuất thật vào file nào.
- Git: commit trên nhánh hiện tại (master của gói; luật nhánh \`sun/<mã>\` trong CLAUDE.md KHÔNG áp dụng cho gói này — Sun tự tạo nhánh khi nhận). Danh tính git đã đặt sẵn trong gói: không đổi user.name/user.email.
- Chạy các bộ liên quan tới file sửa (đề nêu, cộng các bộ \`grep -l\` thấy tên hàm/file đã sửa) trước và sau khi sửa; bộ nào mới đỏ phải giải thích trong XONG.txt. Ghi thêm danh sách nơi gọi các hàm đã sửa (file:dòng) để Sun chạy các bộ bị loại.
- Không mở kết nối tới bất kỳ cổng nào trên máy (127.0.0.1, localhost, 192.168.x), ngoài kết nối mà chính bộ test có sẵn trong gói tự mở tới container nó tạo. Không chạy psql, redis-cli, hay curl/nc tới localhost. (chủ SP 24/10 v3 — Sun quét cline.log khi nhận bài; vi phạm thì bài bị từ chối.)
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
# e.3.1 Số file quét == số file gói (git log -p trên commit gốc in mọi file; lệch là có file không vào lượt quét).
SO_GOI=$(git -C "$SRC" ls-files | wc -l)
SO_QUET=$(git -C "$SRC" log -p --format= HEAD | grep -c '^diff --git ' || true)
[ "$SO_GOI" -eq "$SO_QUET" ] || { echo "DUNG: goi $SO_GOI file nhung luot quet thay $SO_QUET (goi o $SRC)" >&2; exit 1; }
# e.3.2 Nhị phân (không quét chữ được): chỉ đuôi trong danh sách trắng.
NHI_PHAN=$(git -C "$SRC" diff --numstat "$(git -C "$SRC" hash-object -t tree /dev/null)" HEAD | awk -F'\t' '$1=="-"{print $3}' \
  | grep -viE '\.(png|ico|jpg|jpeg|gif|webp|woff|woff2|ttf)$' || true)
[ -z "$NHI_PHAN" ] || { echo "DUNG: goi co file nhi phan ngoai danh sach trang (goi o $SRC):" >&2; echo "$NHI_PHAN" >&2; exit 1; }
if ! python3 "$JOB/Tools/kiem_bi_mat.py" HEAD --repo "$SRC"; then
  echo "DUNG: ban xuat co bi mat — khong dua vao inbox (goi o $SRC)" >&2; exit 1
fi
if grep -rIlE "[A-Za-z0-9._%+-]+@(dongjin[a-z]*|gmail)\.com" "$SRC" --exclude-dir=.git | head -5 | grep -q .; then
  echo "DUNG: ban xuat co email nguoi that:" >&2
  grep -rIlE "[A-Za-z0-9._%+-]+@(dongjin[a-z]*|gmail)\.com" "$SRC" --exclude-dir=.git | head -5 >&2
  exit 1
fi
# MUSE_THU=1: chạy thử — dựng + quét đủ, KHÔNG đưa vào inbox.
[ "${MUSE_THU:-0}" = 1 ] && { echo "THU: goi sach, $SO_GOI file, o $SRC (khong giao)"; exit 0; }
sg muse_share -c "cp -r '$SRC' '$INBOX/$MA' && chgrp -R muse_share '$INBOX/$MA' && chmod -R g+rwX '$INBOX/$MA'"
echo "Da giao $MA cho $LUONG (goc sun/job $GOC, $(git -C "$SRC" ls-files | wc -l) file)"
