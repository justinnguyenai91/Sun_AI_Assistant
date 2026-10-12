#!/bin/sh
# Quét bí mật trước khi push. Dùng: Tools/kiem_bi_mat.sh origin/main..<commit>
# Mã thoát khác 0 → KHÔNG push.
exec python3 "$(dirname "$0")/kiem_bi_mat.py" "$@"
