# -*- coding: utf-8 -*-
"""Kiem thu chon ngon ngu tra loi theo cau hoi (app._effective_locale).

Chay:  python tests/test_locale.py      (tu thu muc Backend). Khong goi LLM / MES.
"""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.locale_detect import effective_locale as _effective_locale  # noqa: E402

# (cau, locale giao dien, ngon ngu tra loi mong doi)
CASES = [
    ("nay nhà máy TMS chạy mấy line", "vi", "vi"),
    ("nay nhà máy TMS chạy mấy line", "en", "vi"),
    ("san luong thang nay theo line", "vi", "vi"),
    ("top 5 loi thang nay", "vi", "vi"),
    ("line nao chay nhieu nhat", "vi", "vi"),
    ("show me top 5 defects this year", "vi", "en"),
    ("how many lines are running today", "vi", "en"),
    ("what is the OEE of line 2 last month", "vi", "en"),
    ("production by line in August 2026", "vi", "en"),
    ("오늘 생산량", "vi", "ko"),
    ("지금 가동 중인 라인", "en", "ko"),
    ("Hi", "en", "vi"),
    ("asd", "en", "vi"),
    ("TMS line 2", "vi", "vi"),
    ("TMS line 2", "ko", "ko"),
]


def main() -> int:
    fails = 0
    for text, client, want in CASES:
        got = _effective_locale(text, client)
        if got != want:
            fails += 1
            print("SAI  %-40s (giao dien %s) can %s, nhan %s" % (text, client, want, got))
    print("%d/%d ca dung" % (len(CASES) - fails, len(CASES)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
