# -*- coding: utf-8 -*-
"""B65-7c P3 (a)(c)(d) — tester S1: ca pha them. 0 Groq / MES / DB / ghi file.
(c) ky tu vo hinh sau tu loai THEO LOP (Cf + soft hyphen + U+2061..2064 + LRM/RLM + U+3000), (d) cat <=8 + "va M muc khac",
(a) notice time_defaulted theo co. Chay: python tests/test_b65_7c3_tester.py (tu Backend)."""
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_b65_7c3 as B  # noqa: E402  (nap app; main khong chay khi import)

from app import response_blocks as rb  # noqa: E402
from app.planner import ten_goi_map as tgm  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, str(info)[:300])


LOP_VO_HINH = {"ZWSP": "​", "ZWNJ": "‌", "ZWJ": "‍", "WJ": "⁠", "BOM": "﻿", "NBSP": "\xa0",
               "NNBSP": " ", "SHY": "­", "U2061": "⁡", "U2062": "⁢", "U2063": "⁣",
               "U2064": "⁤", "U3000": "　", "LRM": "‎", "RLM": "‏"}


def phan_c():
    for ten, ch in LOP_VO_HINH.items():
        # tu loai + vo hinh + ten: khong duoc loc im lang theo ten ("line fusing" -> processCode 1411)
        for q in ("line %sfusing", "line%sfusing", "model %sfront flange", "model%sfront flange"):
            f = B.loc_(q % ch)
            check("c %s %r khong loc im lang theo ten (%s)" % (ten, q, f), f[0] == {} and not f[1] and f[2] in ("line", "model"))
        # tu loai dung: ket qua giong het khi khong co ky tu vo hinh
        a, b = B.loc_("process %sfusing" % ch), B.loc_("process fusing")
        check("c %s process: nhu khong co vo hinh (%s vs %s)" % (ten, a, b), a == b)
        # giua ten: khong doan
        f = B.loc_("process fu%sing" % ch)
        check("c %s giua ten: khong sinh ma (%s)" % (ten, f), f[0] == {})
        # chi ky tu vo hinh / rong
        B.loc_(ch * 3)
    for q in ("", " ", "line", "line ", "​", None):
        try:
            tgm.chuan(q)
            tgm.tim_ten_goi(q, "DJVN1")
            check("c rong %r khong nem" % (q,), True)
        except Exception as e:  # noqa: BLE001
            check("c rong %r nem %s" % (q, e), False)
    check("c nha may la khong nem", tgm.tim_ten_goi("line ​fusing", "XYZ9") is not None)
    check("c chuan KO vo hinh", tgm.chuan("라인​퓨징") is not None)


def phan_d():
    N = tgm.HOI_LAI_TOI_DA
    for n in (N - 1, N, N + 1):
        sl = {"ten_goi": "x", "khoa": "processCode", "loai": "line",
              "lua_chon": [{"ma": "M%02d" % i, "ten_danh_muc": "ten%d" % i, "ten_goi": "x", "khoa": "processCode", "loai": "công đoạn"} for i in range(n)]}
        for lg, tail in (("vi", "và %d mục khác"), ("en", "and %d more"), ("ko", "외 %d개")):
            s = tgm.cau_hoi_sai_loai(sl, "DJVN", lg)
            bl = [x for x in s.split("\n") if x.startswith("•")]
            ok = (len(bl) == n) if n <= N else (len(bl) == N and (tail % (n - N)) in s)
            check("d cau_hoi_sai_loai n=%d %s (%d bullet)" % (n, lg, len(bl)), ok, s)
            if n <= N:
                check("d n=%d %s khong tail" % (n, lg), (tail % 1)[:3] not in s.split("\n")[-1] or n == 0, s)
    check("d dong trong", tgm.rut_gon_dong([], "vi") == "" and tgm.rut_gon_dong(["a"] * 9, "ko-KR").endswith("외 1개"))
    check("d EN-us", tgm.rut_gon_dong(["a"] * 11, "en-US").endswith("and 3 more"))
    check("d dong tu nhien 1 dong", tgm.rut_gon_dong(["a\nb"] * 3, "vi") == "a\nb\na\nb\na\nb")
    check("d toi_da=0", tgm.rut_gon_dong(["a", "b"], "vi", 0) == "và 2 mục khác")


def phan_a():
    td = {"from": "2026-10-01", "to": "2026-10-31"}
    for loc, note in (("vi", B.NOTE), ("en", B.NOTE_EN), ("ko", B.NOTE_EN)):
        # khong co td -> khong notice du co True/False
        for co in (True, False, None, "x", 1):
            r = {"chat_text": note + "\n\nTra loi.", "planner_result": {"data": B.ROWS, "count": 1}}
            if co is not None:
                r["time_note_first"] = co
            check("a %s khong td co=%r -> khong notice" % (loc, co), not B.notices(r, loc))
        # co khong phai bool (str "False"/1) -> dung cach do cu, khong tach hai lan
        r = {"time_defaulted": td, "chat_text": note + "\n\nTra loi.", "time_note_first": "yes",
             "planner_result": {"data": B.ROWS, "count": 1}}
        check("a %s co khong bool -> dung nhu cu, dung 1 notice" % loc, len(B.notices(r, loc)) == 1)
        # dung mot lan, khong trung trong text
        r = {"time_defaulted": td, "chat_text": note + "\n\nTra loi.", "time_note_first": True,
             "planner_result": {"data": B.ROWS, "count": 1}}
        bl = rb.build_blocks(r, locale=loc)
        check("a %s dung 1 notice, text khong lap" % loc, len([b for b in bl if b.get("code") == "time_defaulted"]) == 1
              and "mốc thời gian" not in B.txt(r, loc) and "No period" not in B.txt(r, loc))
        # bang rong: chat_text = chi cau mac dinh
        r = {"time_defaulted": td, "chat_text": note, "time_note_first": True, "planner_result": {"data": [], "count": 0}}
        check("a %s chat_text chi co note -> khong nem" % loc, len(B.notices(r, loc)) == 1)
        # canh bao khac dung truoc (co False) -> khong tach, khong mat
        r = {"time_defaulted": td, "chat_text": "⚠️ Cat trang.\n\n" + note + "\n\nTra loi.", "time_note_first": False,
             "planner_result": {"data": B.ROWS, "count": 1}}
        check("a %s co False -> note con trong text" % loc, not B.notices(r, loc) and ("mốc thời gian" in B.txt(r, loc) or "No period" in B.txt(r, loc)))
        # td la gia tri la
        for bad in (None, [], "x", 0):
            r = {"time_defaulted": bad, "chat_text": note + "\n\nT.", "time_note_first": True, "planner_result": {"data": B.ROWS, "count": 1}}
            try:
                rb.build_blocks(r, locale=loc)
                check("a %s td=%r khong nem" % (loc, bad), True)
            except Exception as e:  # noqa: BLE001
                check("a %s td=%r nem %s" % (loc, bad, e), False)
    # payload khong co td/co: giong het truoc/sau (khong them khoa notice)
    r = {"chat_text": "Tra loi.", "planner_result": {"data": B.ROWS, "count": 1}}
    check("a khong td: khong notice", not B.notices(r))


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    for ph in (phan_a, phan_c, phan_d):
        try:
            ph()
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check("%s nem %s: %s" % (ph.__name__, type(e).__name__, e), False)
    print(("DAT — 0 loi / %d ca" % total) if not fails else "HONG — %d loi / %d ca" % (fails, total))
    sys.exit(1 if fails else 0)
