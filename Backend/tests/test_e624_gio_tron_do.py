"""Whole-hour ranges, measured as-is (KHOAN-E624-GIO-TRON-DO-V1 + GS E628).

One valid trong_ngay ticket per question, real chain ticket ->
to_legacy_obj -> kiem_khung -> reconcile_with_text, clock frozen to
2026-10-21 14:37 VN (as in test_b98) so a kept 08:00-10:00 range
marks instead of the future ask-back.

Pinned status (GS E628): kept (moc 08:00-10:00) vi1-vi4, en1-en5,
ko1-ko3 - the five bare one-digit start hours ('8') now anchor when
the digit is a standalone token with range context; the counter-cases
below pin the refusals (fabricated digit, digit inside '18'/'CA08'/'line8',
line code 'line 8' claimed as an hour). Q19 / GS E721 (S2 chot E835-V2):
neg_fab/neg_18/neg_ca08 no longer drop - a bad hour asks back khong_ro
(dropping it would widen to the whole day); neg_line8glue/neg_line8
ask back khong_ro as before.

Run: python3 tests/test_e624_gio_tron_do.py
"""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import _ticket as tk
from app.dw import gio_vn
from app.planner import hieu_cau as hc
from app.planner import ticket_adapter as ta
from app.planner import tool_selector as ts

VN = timezone(timedelta(hours=7))
NOW = datetime(2026, 10, 21, 14, 37, 12, tzinfo=VN)

# id, locale, question, period phrase, start hour, end hour, kept?
CASES = [
    ("vi1", "vi", "\u0110\u1ebfm s\u1ed1 serial \u0111i qua m\u00e1y EOLE 1 t\u1eeb 8h \u0111\u1ebfn 10h h\u00f4m nay",
     "t\u1eeb 8h \u0111\u1ebfn 10h h\u00f4m nay", "8h", "10h", True),
    ("vi2", "vi", "\u0110\u1ebfm s\u1ed1 serial \u0111i qua m\u00e1y EOLE 1 t\u1eeb 8 \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay",
     "t\u1eeb 8 \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay", "8", "10", True),
    ("vi3", "vi", "\u0110\u1ebfm s\u1ed1 serial \u0111i qua m\u00e1y EOLE 1 8-10h h\u00f4m nay",
     "8-10h h\u00f4m nay", "8", "10h", True),
    ("vi4", "vi", "\u0110\u1ebfm s\u1ed1 serial \u0111i qua m\u00e1y EOLE 1 t\u1eeb 8 gi\u1edd \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay",
     "t\u1eeb 8 gi\u1edd \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay", "8 gi\u1edd", "10 gi\u1edd", True),
    ("en1", "en", "How many serials passed machine EOLE 1 from 8 to 10 today",
     "from 8 to 10 today", "8", "10", True),
    ("en2", "en", "How many serials passed machine EOLE 1 8 to 10 today",
     "8 to 10 today", "8", "10", True),
    ("en3", "en", "How many serials passed machine EOLE 1 8am to 10am today",
     "8am to 10am today", "8am", "10am", True),
    ("en4", "en", "How many serials passed machine EOLE 1 from 8:00 to 10:00 today",
     "from 8:00 to 10:00 today", "8:00", "10:00", True),
    ("en5", "en", "How many serials passed machine EOLE 1 between 8 and 10 today",
     "between 8 and 10 today", "8", "10", True),
    ("ko1", "ko", "\uc624\ub298 EOLE 1 \uae30\uacc4\ub97c \ud1b5\uacfc\ud55c \uc2dc\ub9ac\uc5bc\uc774 8\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0 \uba87 \uac1c\uc785\ub2c8\uae4c",
     "8\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0", "8\uc2dc", "10\uc2dc", True),
    ("ko2", "ko", "\uc624\ub298 EOLE 1 \uae30\uacc4\ub97c \ud1b5\uacfc\ud55c \uc2dc\ub9ac\uc5bc\uc774 8\uc2dc~10\uc2dc \uba87 \uac1c\uc785\ub2c8\uae4c",
     "8\uc2dc~10\uc2dc", "8\uc2dc", "10\uc2dc", True),
    ("ko3", "ko", "\uc624\ub298 \uc624\uc804 8\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0 EOLE 1 \uae30\uacc4\ub97c \ud1b5\uacfc\ud55c \uc2dc\ub9ac\uc5bc\uc740 \uba87 \uac1c\uc785\ub2c8\uae4c",
     "\uc624\uc804 8\uc2dc\ubd80\ud130 10\uc2dc\uae4c\uc9c0", "\uc624\uc804 8\uc2dc", "10\uc2dc", True),
    # GS E628: further bare hours 0-9, both ends bare, ko bare, digit twice.
    ("vi5", "vi", "\u0110\u1ebfm s\u1ed1 serial \u0111i qua m\u00e1y EOLE 1 t\u1eeb 0 \u0111\u1ebfn 2 gi\u1edd h\u00f4m nay",
     "t\u1eeb 0 \u0111\u1ebfn 2 gi\u1edd h\u00f4m nay", "0", "2", ("00:00", "02:00")),
    ("vi6", "vi", "\u0110\u1ebfm s\u1ed1 serial \u0111i qua m\u00e1y EOLE 1 t\u1eeb 9 \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay",
     "t\u1eeb 9 \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay", "9", "10", ("09:00", "10:00")),
    ("en6", "en", "How many serials passed machine EOLE 1 from 9 to 10 today",
     "from 9 to 10 today", "9", "10", ("09:00", "10:00")),
    ("en7", "en", "How many serials passed machine EOLE 1 from 8 to 9 today",
     "from 8 to 9 today", "8", "9", ("08:00", "09:00")),
    ("ko4", "ko", "\uc624\ub298 EOLE 1 \uae30\uacc4\ub97c \ud1b5\uacfc\ud55c \uc2dc\ub9ac\uc5bc\uc774 8\ubd80\ud130 10\uae4c\uc9c0 \uba87 \uac1c\uc785\ub2c8\uae4c",
     "8\ubd80\ud130 10\uae4c\uc9c0", "8", "10", True),
    ("pos_line8", "vi", "\u0110\u1ebfm s\u1ed1 serial \u0111i qua m\u00e1y EOLE 1 line 8 t\u1eeb 9 \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay",
     "t\u1eeb 9 \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay", "9", "10", ("09:00", "10:00")),
    ("pos_twice", "vi", "\u0110\u1ebfm s\u1ed1 serial \u0111i qua m\u00e1y EOLE 1 t\u1eeb 8 \u0111\u1ebfn 10 gi\u1edd, m\u00e1y 8 h\u00f4m nay",
     "t\u1eeb 8 \u0111\u1ebfn 10 gi\u1edd", "8", "10", True),
    # GS E628 counter-cases: the bare digit must not become an hour.
    # Q19 / GS E721 (S2 chot E835-V2): old expectation 'drop' -> new False
    # (khong_ro ask-back). A bad start hour must not become an hour, but
    # dropping it would widen the frame to the whole day, so the real
    # chain asks back khong_ro with the remaining period phrase as
    # nguyen_van (checked by the False branch: hoi_lai + nguyen_van).
    ("neg_fab", "vi", "\u0110\u1ebfm s\u1ed1 serial \u0111i qua m\u00e1y EOLE 1 t\u1eeb 9 \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay",
     "t\u1eeb 9 \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay", "8", "10", False),
    ("neg_18", "vi", "\u0110\u1ebfm s\u1ed1 serial \u0111i qua m\u00e1y EOLE 1 t\u1eeb 18 \u0111\u1ebfn 20 gi\u1edd h\u00f4m nay",
     "t\u1eeb 18 \u0111\u1ebfn 20 gi\u1edd h\u00f4m nay", "8", "20", False),
    ("neg_ca08", "vi", "\u0110\u1ebfm s\u1ed1 serial \u0111i qua m\u00e1y EOLE 1 CA08 t\u1eeb 9 \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay",
     "t\u1eeb 9 \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay", "8", "10", False),
    ("neg_line8glue", "vi", "\u0110\u1ebfm s\u1ed1 serial \u0111i qua m\u00e1y EOLE 1 line8 t\u1eeb 9 \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay",
     "t\u1eeb 9 \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay", "8", "10", False),
    ("neg_line8", "vi", "\u0110\u1ebfm s\u1ed1 serial \u0111i qua m\u00e1y EOLE 1 line 8 t\u1eeb 9 \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay",
     "t\u1eeb 9 \u0111\u1ebfn 10 gi\u1edd h\u00f4m nay", "8", "10", False),
]


def _machine(loc):
    if loc == "vi":
        return "m\u00e1y EOLE 1"
    if loc == "en":
        return "machine EOLE 1"
    return "EOLE 1 \uae30\uacc4"


def run_case(cid, loc, cau, nv, gio_bat, gio_ket):
    tf = tk.time_frame(kieu="trong_ngay", nguyen_van=nv, vi_tri="nay", bat_dau="gio",
                       gio_bat_dau_nguyen_van=gio_bat, ket_thuc="gio",
                       gio_ket_thuc_nguyen_van=gio_ket)
    ticket = tk.ticket("dem_serial", metrics=["so_serial"],
                       objects=[{"loai": "may", "nguyen_van": _machine(loc)}],
                       factory="TMS", tf=tf)
    legacy = ta.to_legacy_obj(ticket)
    validated = hc.kiem_khung(legacy, cau)
    khung_tg = ((validated or {}).get("thoi_gian") or {}) if validated else {}
    plan = {"kind": "data", "tool": "dem_serial", "entity": "serial_count",
            "args": dict(legacy.get("args") or {}), "khung": legacy.get("khung")}
    ts._khung_luot.set(validated if validated else legacy.get("khung"))
    plan = ts.reconcile_with_text(plan, cau, {})
    return khung_tg.get("kieu"), plan.get("time_result") or {}


def check():
    gio_goc = gio_vn.bay_gio
    gio_vn.bay_gio = lambda now=None: NOW if now is None else gio_goc(now)
    sai = 0
    try:
        for cid, loc, cau, nv, gio_bat, gio_ket, kept in CASES:
            kieu, tr = run_case(cid, loc, cau, nv, gio_bat, gio_ket)
            if kept is True or isinstance(kept, tuple):
                exp_from, exp_to = kept if isinstance(kept, tuple) else ("08:00", "10:00")
                ok = (kieu == "trong_ngay" and tr.get("gio_tu") == exp_from
                      and tr.get("gio_den") == exp_to
                      and tr.get("from") == "2026-10-21" and tr.get("to") == "2026-10-21")
                got = "moc %s-%s" % (tr.get("gio_tu"), tr.get("gio_den"))
                exp = "moc %s-%s" % (exp_from, exp_to)
            elif kept == "drop":
                ok = (kieu is None and not tr.get("hoi_lai"))
                got = "roi kieu=%s" % (kieu,)
                exp = "roi (khong hoi-lai)"
            else:
                ok = (kieu == "khong_ro" and tr.get("hoi_lai") == "khong_ro"
                      and tr.get("nguyen_van") == nv)
                got = "hoi_lai %s" % tr.get("hoi_lai")
                exp = "hoi_lai khong_ro"
            print(("DAT " if ok else "SAI ") + "%s kiem_khung=%s plan=%s (expected %s)" % (
                cid, kieu, got, exp))
            sai += 0 if ok else 1
    finally:
        gio_vn.bay_gio = gio_goc
    print(("DAT" if sai == 0 else "HONG") + " - %d loi / %d ca" % (sai, len(CASES)))
    return sai


def test_e624_gio_tron_do():
    assert check() == 0


def main():
    return 0 if check() == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

