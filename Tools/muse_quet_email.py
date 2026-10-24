#!/usr/bin/env python3
"""Quét email người thật (@dongjin*.com, @gmail.com) trong gói Muse — Tools/muse_xuat.sh gọi.

Dùng: python3 Tools/muse_quet_email.py <thư mục gói>
Mã thoát: 0 = sạch, 1 = có email (in tên file + địa chỉ đã che).

Khác grep cũ: giải mã \\uXXXX và \\n \\r \\t (fixture JSON) trước khi quét, và phần trước @ phải đứng trọn
một từ (biên chữ Unicode). Địa chỉ giả có phần tên Unicode (vd "hùng" + "@" + tên miền công ty) trong test che
email không còn bị cắt thành "ng" + "@…" rồi báo nhầm; email thật (ASCII) vẫn bị bắt kể cả sau \\n trong JSON.
Không viết địa chỉ mẫu nguyên văn trong file này: file nằm trong gói nên tự bị quét.
"""
import os
import re
import sys

EMAIL = re.compile(r"(?<![\w.%+-])([\w.%+-]{1,64})@((?:dongjin[a-z]*|gmail)\.com)", re.IGNORECASE)
THOAT_U = re.compile(r"\\u([0-9a-fA-F]{4})")
THOAT_C = re.compile(r"\\[nrt]")


def quet(goc):
    thay = []
    for thu_muc, con, tep in os.walk(goc):
        con[:] = [c for c in con if c != ".git"]
        for t in tep:
            duong = os.path.join(thu_muc, t)
            try:
                with open(duong, "rb") as f:
                    du = f.read()
            except OSError:
                continue
            if b"\0" in du:
                continue
            chu = du.decode("utf-8", errors="replace")
            chu = THOAT_U.sub(lambda m: chr(int(m.group(1), 16)), chu)
            chu = THOAT_C.sub(" ", chu)
            for m in EMAIL.finditer(chu):
                ten = m.group(1)
                if ten.isascii():
                    thay.append((os.path.relpath(duong, goc), ten[:2] + "…@" + m.group(2)))
    return thay


def main():
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    thay = quet(sys.argv[1])
    for duong, che in thay[:20]:
        print(f"EMAIL {duong}: {che}")
    return 1 if thay else 0


if __name__ == "__main__":
    sys.exit(main())
