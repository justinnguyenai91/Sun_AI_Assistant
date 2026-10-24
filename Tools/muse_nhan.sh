#!/usr/bin/env bash
# Nhận bài của luồng Muse về, hoặc trả lại vòng sau (chủ SP 18/10/2026).
# Dùng:
#   Tools/muse_nhan.sh <mã>                  — áp outbox/<mã>/*.patch lên nhánh muse/<mã>[-vN] (worktree
#                                               .claude/worktrees/muse-<mã>) từ đúng commit gốc sun/job của gói.
#                                               Sau đó điều phối giao tester → reviewer như việc thường.
#   Tools/muse_nhan.sh <mã> --vong <file>    — HONG: ghi phản hồi (outbox/<mã>/PHAN-HOI.md + inbox/<mã>/PHAN-HOI-vN.md),
#                                               cất patch/XONG cũ vào outbox/<mã>/vong<N-1>/, đổi "Vòng: N" để luồng nhặt lại.
#                                               Tối đa 3 vòng; quá thì thu hồi về luồng Claude.
#   Tools/muse_nhan.sh --kiem                — trạng thái mọi gói + TONG (gói chờ, bài chờ nhận; ≥ 4 bài chờ nhận → dừng đóng gói).
set -euo pipefail
SUN=/home/sun_agent/sun
INBOX=/srv/muse/inbox; OUTBOX=/srv/muse/outbox
sgc() { sg muse_share -c "$1"; }

if [ "${1:-}" = "--kiem" ]; then
  # trạng thái: cho (chưa trả bài) / XONG|KHONG-XONG (chờ nhận về) / da-nhan (đã muse_nhan, đang tester/reviewer)
  sgc "c=0; n=0; for d in $INBOX/*/; do m=\$(basename \$d); [ \$m = THU-M1 ] && continue; l=\$(head -1 \$d/de-bai.md 2>/dev/null); v=\$(grep -m1 '^Vòng:' \$d/de-bai.md 2>/dev/null); t=\$(grep -m1 '^Thứ tự:' \$d/de-bai.md 2>/dev/null); s=cho; [ -e $OUTBOX/\$m/XONG.txt ] && s=XONG; [ -e $OUTBOX/\$m/KHONG-XONG.txt ] && s=KHONG-XONG; [ \$s != cho ] && [ -e $OUTBOX/\$m/DA-NHAN ] && s=da-nhan; [ \$s = cho ] && c=\$((c+1)); case \$s in XONG|KHONG-XONG) n=\$((n+1));; esac; echo \"\$m | \$l | \$v | \$t | \$s\"; done; echo \"TONG: goi cho \$c, bai cho nhan \$n\""
  exit 0
fi

MA="${1:?Can ma viec}"
[[ "$MA" =~ ^[A-Za-z0-9_-]{2,40}$ ]] || { echo "Ma viec khong hop le" >&2; exit 2; }
VONG=$(sgc "grep -m1 '^Vòng:' $INBOX/$MA/de-bai.md" | sed 's/[^0-9]//g'); VONG=${VONG:-1}

if [ "${2:-}" = "--vong" ]; then
  FB="${3:?Can file phan hoi}"
  N=$((VONG + 1))
  [ "$N" -le 3 ] || { echo "Da $VONG vong — THU HOI ve luong Claude, khong giao lai" >&2; exit 3; }
  TMP=$(mktemp -d); cp "$FB" "$TMP/fb.md"
  sgc "set -e; mkdir -p $OUTBOX/$MA/vong$VONG
       for f in $OUTBOX/$MA/*.patch $OUTBOX/$MA/XONG.txt $OUTBOX/$MA/KHONG-XONG.txt $OUTBOX/$MA/PHAN-HOI.md $OUTBOX/$MA/DA-NHAN; do [ -e \"\$f\" ] && mv \"\$f\" $OUTBOX/$MA/vong$VONG/; done
       cp $TMP/fb.md $OUTBOX/$MA/PHAN-HOI.md
       cp $TMP/fb.md $INBOX/$MA/PHAN-HOI-v$N.md
       sed -i 's/^Vòng: .*/Vòng: $N/' $INBOX/$MA/de-bai.md
       chgrp muse_share $OUTBOX/$MA/PHAN-HOI.md $INBOX/$MA/PHAN-HOI-v$N.md
       chmod g+rw $OUTBOX/$MA/PHAN-HOI.md $INBOX/$MA/PHAN-HOI-v$N.md"
  echo "Da tra $MA ve vong $N"
  exit 0
fi

sgc "test -e $OUTBOX/$MA/XONG.txt" || { echo "Chua co XONG.txt cho $MA"; sgc "cat $OUTBOX/$MA/KHONG-XONG.txt 2>/dev/null" || true; exit 1; }
# Chủ SP 24/10 v3: hộp cát còn nối được DB/Redis của dự án khác qua 127.0.0.1 → trước khi nhận, quét cline.log
# tìm lệnh client DB hoặc các cổng đó. Có khớp (hoặc không có log để quét) thì KHÔNG nhận, báo chủ SP kèm dòng log.
QUET='psql|redis-cli|pg_dump|(^|[^0-9])(5432|5532|6379|6579|8086|7687)([^0-9]|$)'
sgc "test -s $OUTBOX/$MA/cline.log" || { echo "DUNG: khong co $OUTBOX/$MA/cline.log de quet — KHONG nhan, bao chu SP" >&2; exit 4; }
if KHOP=$(sgc "grep -nE '$QUET' $OUTBOX/$MA/cline.log"); then
  echo "DUNG: cline.log cua $MA co dau hieu cham DB/Redis/cong cam — KHONG nhan, bao chu SP kem cac dong:" >&2
  echo "$KHOP" | head -40 | cut -c1-300 >&2
  exit 4
fi
GOC=$(sgc "cat $INBOX/$MA/.goc_sun_job")
NHANH="muse/$MA"; [ "$VONG" -gt 1 ] && NHANH="muse/$MA-v$VONG"
WT="$SUN/.claude/worktrees/muse-$MA"; [ "$VONG" -gt 1 ] && WT="$WT-v$VONG"
TMP=$(mktemp -d)
sgc "cp $OUTBOX/$MA/*.patch $OUTBOX/$MA/XONG.txt $TMP/ && chmod -R u+rw $TMP"
ls "$TMP"/*.patch >/dev/null 2>&1 || { echo "Khong co patch" >&2; exit 1; }
git -C "$SUN" worktree add -q -b "$NHANH" "$WT" "$GOC"
if ! git -C "$WT" -c user.name=muse -c user.email=muse@local am -3 -q "$TMP"/*.patch; then
  git -C "$WT" am --abort || true
  echo "git am HONG — patch khong ap duoc len $GOC (worktree $WT de nguyen de xem)" >&2; exit 1
fi
sgc "touch $OUTBOX/$MA/DA-NHAN && chmod g+rw $OUTBOX/$MA/DA-NHAN"
echo "== XONG.txt"; cat "$TMP/XONG.txt"
# git am sinh hash mới: in đối chiếu hash của luồng (dòng "From <hash>" của patch) → hash bên Sun,
# để tester không chấm nhầm hash trong XONG.txt là bịa (C30/C30N 24/10).
echo "== Hash luong -> hash Sun"
paste <(for p in "$TMP"/*.patch; do head -1 "$p" | cut -c6-17; done) \
      <(git -C "$WT" rev-list --reverse --abbrev-commit "$GOC..HEAD")
echo "== Nhanh $NHANH @ $(git -C "$WT" rev-parse --short HEAD), goc $GOC, worktree $WT"
git -C "$WT" diff --stat "$GOC" HEAD | tail -20
python3 "$SUN/.claude/worktrees/job/Tools/kiem_bi_mat.py" "$GOC..HEAD" --repo "$WT"
