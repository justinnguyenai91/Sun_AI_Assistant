# -*- coding: utf-8 -*-
"""KHOAN-S70-LIET-KE-DONG: per-row listing of a screen table
(app/ai/khung_tra_loi.py dong_bang_man_hinh).

The screen sentence keeps its first line (row count + totals from
_dong_bang) and then lists one line per row: the first text/code column
as the label plus the values of the numeric columns _dong_bang picked
(same column rule; per-row values are printed exactly as stored, never
 rounded, while the totals line keeps _dong_bang formatting). At most
MAX_LISTED_SCREEN_ROWS rows are listed; the rest are counted in one
overflow sentence. With no text column or no numeric column the old
sentence is kept unchanged, and _dong_bang / cau_du_phong (the dead-LLM
fallback) keep their exact output.

0 LLM calls. Run: python tests/test_screen_row_list.py (from Backend).
"""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.ai import kiem_so  # noqa: E402

fails = 0
n_ca = 0


def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


ROWS3 = [{"materialCode": "MAT-A", "stock": 42},
         {"materialCode": "MAT-B", "stock": 17},
         {"materialCode": "MAT-C", "stock": 0}]


def _line(lines, i):
    """Line i of a split answer, or '' when the answer is shorter (so a
    missing listing fails the check instead of crashing the suite)."""
    return lines[i] if 0 <= i < len(lines) else ""


def main():
    # _dong_bang itself is unchanged: exact first line per language.
    check("_dong_bang vi", ktl._dong_bang(ROWS3, "vi")
          == "Đã lấy 3 dòng dữ liệu — tổng: stock = 59.", ktl._dong_bang(ROWS3, "vi"))
    check("_dong_bang en", ktl._dong_bang(ROWS3, "en")
          == "Fetched 3 rows — totals: stock = 59.", ktl._dong_bang(ROWS3, "en"))
    check("_dong_bang ko", ktl._dong_bang(ROWS3, "ko")
          == "데이터 3행을 가져왔습니다 — 합계: stock = 59.", ktl._dong_bang(ROWS3, "ko"))

    # 3 rows: first line kept, each row listed with label + its value + total.
    for loc, head in (("vi", "Đã lấy 3 dòng dữ liệu — tổng: stock = 59."),
                      ("en", "Fetched 3 rows — totals: stock = 59."),
                      ("ko", "데이터 3행을 가져왔습니다 — 합계: stock = 59.")):
        txt = ktl.dong_bang_man_hinh(ROWS3, loc)
        lines = txt.split("\n")
        check("3 rows %s first line kept" % loc, _line(lines, 0) == head, txt)
        check("3 rows %s MAT-A line" % loc, _line(lines, 1) == "MAT-A: stock = 42", txt)
        check("3 rows %s MAT-B line" % loc, _line(lines, 2) == "MAT-B: stock = 17", txt)
        check("3 rows %s MAT-C zero listed" % loc, _line(lines, 3) == "MAT-C: stock = 0", txt)
        check("3 rows %s no overflow" % loc, len(lines) == 4, txt)

    # 25 rows: only the first 10 are listed, the rest are counted.
    rows25 = [{"materialCode": "MAT-%s" % chr(65 + i), "stock": i} for i in range(25)]
    for loc, more in (("vi", "Còn 15 dòng chưa liệt kê."),
                      ("en", "15 more rows not listed."),
                      ("ko", "나열하지 않은 행이 15개 더 있습니다.")):
        txt = ktl.dong_bang_man_hinh(rows25, loc)
        lines = txt.split("\n")
        check("25 rows %s first 10 listed" % loc,
              lines[1:11] == ["MAT-%s: stock = %d" % (chr(65 + i), i) for i in range(10)], txt)
        check("25 rows %s 11th row not listed" % loc, "MAT-K:" not in txt, txt)
        check("25 rows %s overflow line" % loc, _line(lines, 11) == more, txt)
        check("25 rows %s line count" % loc, len(lines) == 12, txt)

    # No text column / no numeric column / empty input: old sentence kept.
    check("no text column", ktl.dong_bang_man_hinh([{"stock": 5}, {"stock": 7}], "vi")
          == ktl._dong_bang([{"stock": 5}, {"stock": 7}], "vi"))
    check("no numeric column",
          ktl.dong_bang_man_hinh([{"materialCode": "MAT-A"}, {"materialCode": "MAT-B"}], "vi")
          == "Đã lấy 2 dòng dữ liệu.")
    check("empty rows", ktl.dong_bang_man_hinh([], "vi") == ktl._dong_bang([], "vi"))
    check("non-list rows", ktl.dong_bang_man_hinh("not a list", "vi") == ktl._dong_bang([], "vi"))
    check("row without label skipped",
          ktl.dong_bang_man_hinh([{"materialCode": "", "stock": 9},
                                  {"materialCode": "MAT-A", "stock": 42}], "vi")
          == "Đã lấy 2 dòng dữ liệu — tổng: stock = 51.\nMAT-A: stock = 42")

    # Same column rule as _dong_bang: two numeric columns listed, the 4th
    # numeric column and ratio columns are not listed.
    txt = ktl.dong_bang_man_hinh(
        [{"materialCode": "MAT-A", "stock": 42, "qty": 5}], "vi")
    check("two numeric columns", "MAT-A: stock = 42; qty = 5" in txt, txt)
    txt = ktl.dong_bang_man_hinh(
        [{"code": "X", "n1": 1, "n2": 2, "n3": 3, "n4": 4}], "vi")
    check("4th numeric column not listed", "X: n1 = 1; n2 = 2; n3 = 3" in txt, txt)
    check("4th numeric column value absent", "= 4" not in txt, txt)
    txt = ktl.dong_bang_man_hinh(
        [{"materialCode": "MAT-A", "stock": 42, "rate_pct": 50}], "vi")
    check("ratio column not listed", "50" not in txt, txt)

    # Fractional values are printed exactly as stored, never rounded to
    # 2 decimals: 1698143.766 stays 1.698.143,766 (vi) / 1,698,143.766 (en),
    # 0.125 stays 0,125 / 0.125, 1e-3 stays 0,001 / 0.001, 12 stays 12,
    # -5.5 stays -5,5 / -5.5, and a large int keeps every digit. The totals
    # line still comes from _dong_bang unchanged (rounded total).
    rows_frac = [{"materialCode": "MAT-A", "stock": 1698143.766},
                 {"materialCode": "MAT-B", "stock": 0.125},
                 {"materialCode": "MAT-C", "stock": 1e-3},
                 {"materialCode": "MAT-D", "stock": 12},
                 {"materialCode": "MAT-E", "stock": -5.5},
                 {"materialCode": "MAT-F", "stock": 1234567890}]
    for loc, head, per_row in (
            ("vi", "Đã lấy 6 dòng dữ liệu — tổng: stock = 1.236.266.040.",
             ["MAT-A: stock = 1.698.143,766", "MAT-B: stock = 0,125",
              "MAT-C: stock = 0,001", "MAT-D: stock = 12",
              "MAT-E: stock = -5,5", "MAT-F: stock = 1.234.567.890"]),
            ("en", "Fetched 6 rows — totals: stock = 1,236,266,040.",
             ["MAT-A: stock = 1,698,143.766", "MAT-B: stock = 0.125",
              "MAT-C: stock = 0.001", "MAT-D: stock = 12",
              "MAT-E: stock = -5.5", "MAT-F: stock = 1,234,567,890"])):
        txt = ktl.dong_bang_man_hinh(rows_frac, loc)
        lines = txt.split("\n")
        check("fractional %s totals line unchanged" % loc, _line(lines, 0) == head, txt)
        check("fractional %s per-row values exact" % loc, lines[1:] == per_row, txt)

    # The exact formatter itself, per locale (vi first, then en).
    for value, vi_exp, en_exp in ((1698143.766, "1.698.143,766", "1,698,143.766"),
                                  (0.125, "0,125", "0.125"),
                                  (1e-3, "0,001", "0.001"),
                                  (12, "12", "12"),
                                  (-5.5, "-5,5", "-5.5"),
                                  (1234567890, "1.234.567.890", "1,234,567,890"),
                                  (12.0, "12", "12"),
                                  (1e20, "100.000.000.000.000.000.000",
                                   "100,000,000,000,000,000,000")):
        check("exact vi %r" % (value,), ktl._format_exact_number(value, True) == vi_exp,
              ktl._format_exact_number(value, True))
        check("exact en %r" % (value,), ktl._format_exact_number(value, False) == en_exp,
              ktl._format_exact_number(value, False))

    # chan_so / kiem_so accept every number the listing prints: the source
    # is recorded the way chan_so does it (begin + ghi_nguon + nguon_hien_tai)
    # and kiem() on the whole answer finds no foreign number.
    txt_frac = ktl.dong_bang_man_hinh(rows_frac, "vi")
    kiem_so.begin()
    kiem_so.ghi_nguon(rows_frac, van_ban=txt_frac)
    check("kiem_so accepts printed fractional numbers",
          kiem_so.kiem(txt_frac, "", kiem_so.nguon_hien_tai())["so_la"] == [],
          kiem_so.kiem(txt_frac, "", kiem_so.nguon_hien_tai())["so_la"])
    check("kiem_so accepts per-row lines alone",
          kiem_so.kiem("\n".join(txt_frac.split("\n")[1:]), "", {"rows": [rows_frac]})["so_la"] == [])

    # Dead-LLM fallback keeps its exact output: no per-row listing there.
    dp = ktl.cau_du_phong(ROWS3, None, "vi")
    check("cau_du_phong first line kept",
          dp.split("\n")[0] == "Đã lấy 3 dòng dữ liệu — tổng: stock = 59.", dp)
    check("cau_du_phong has no listing", "MAT-A:" not in dp, dp)

    print("test_screen_row_list: %d failed / %d total" % (fails, n_ca))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
