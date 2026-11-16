# -*- coding: utf-8 -*-
"""KHOAN-S70-BOC-DATA-V1: tests for screen_service._rows_and_total.

The screen path must read the same MES envelopes as the domain path
(mes_api_adapter._hang_tu_than, BAI 55): {"data": [...], "total": N}
and {"data": {"content": [...], "totalElements": N}}. Before the fix
the envelope fell into the old else-branch and was counted as one row
(rows=[whole envelope], total=1), so Sun reported "1 row" for 3 rows
of stock (42/17/0). Old shapes ({"rows": [...]}, bare list, None) and
unrecognised shapes keep their old behaviour.

Run: cd Backend && python3 tests/test_screen_envelope_rows.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)

from app.mes_screens.screen_service import _rows_and_total  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if cond:
        print("DAT  %s" % name)
    else:
        fails += 1
        print("SAI  %s" % name, "" if got is None else "-> %r" % (got,))


ROWS3 = [{"materialCode": "MAT-A", "stock": 42},
         {"materialCode": "MAT-B", "stock": 17},
         {"materialCode": "MAT-C", "stock": 0}]


def main():
    rows, tot, fields = _rows_and_total(
        {"data": list(ROWS3), "total": 3}, ["fallback"])
    check("envelope data list: 3 rows", rows == ROWS3, rows)
    check("envelope data list: total 3", tot == 3, tot)
    check("envelope data list: fields", fields == ["materialCode", "stock"], fields)

    rows, tot, _ = _rows_and_total(
        {"data": {"content": ROWS3[:2], "totalElements": 5}}, ["fallback"])
    check("envelope content: page rows kept", rows == ROWS3[:2], rows)
    check("envelope content: totalElements wins", tot == 5, tot)

    rows, tot, _ = _rows_and_total(
        {"data": {"content": ROWS3[:1], "total": 4}}, ["fallback"])
    check("envelope content: inner total", rows == ROWS3[:1] and tot == 4, (rows, tot))

    rows, tot, _ = _rows_and_total({"rows": ROWS3[:2], "total": 2}, ["fallback"])
    check("old rows shape kept", rows == ROWS3[:2] and tot == 2, (rows, tot))

    rows, tot, _ = _rows_and_total({"rows": ROWS3[:2]}, ["fallback"])
    check("old rows shape without total", rows == ROWS3[:2] and tot == 2, (rows, tot))

    rows, tot, _ = _rows_and_total(list(ROWS3), ["fallback"])
    check("bare list kept", rows == ROWS3 and tot == 3, (rows, tot))

    rows, tot, fields = _rows_and_total(None, ["fallback"])
    check("None: empty", rows == [] and tot == 0 and fields == ["fallback"],
          (rows, tot, fields))

    rows, tot, _ = _rows_and_total({"unknown": 1}, ["fallback"])
    check("strange dict: old single-row branch", rows == [{"unknown": 1}] and tot == 1,
          (rows, tot))

    one = {"materialCode": "MAT-A", "stock": 42}
    rows, tot, _ = _rows_and_total(dict(one), ["fallback"])
    check("single row dict: one row, no crash", rows == [one] and tot == 1, (rows, tot))

    rows, tot, fields = _rows_and_total(
        {"data": {"content": [], "totalElements": 0, "totalPages": 0}}, ["fallback"])
    check("empty page: empty", rows == [] and tot == 0 and fields == ["fallback"],
          (rows, tot, fields))

    rows, tot, _ = _rows_and_total({"data": None}, ["fallback"])
    check("data null: empty", rows == [] and tot == 0, (rows, tot))

    print("test_screen_envelope_rows: %d failed / %d total" % (fails, total))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
