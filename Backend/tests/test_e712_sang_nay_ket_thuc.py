# -*- coding: utf-8 -*-
"""E712 (GS E710/E711(3)): a morning-only frame for today ends now.

A ticket for "this morning" carries trong_ngay with an empty start and
an empty end. _morning_start canonicalizes the start to dau_ca, but the
frame check requires both marks, and _day_span_default exits once
bat_dau is set, so the whole period was dropped and the turn asked back
for a period the user had named. The same canonicalization now also
completes the end as bay_gio when the morning is today's; a morning of
another day keeps its sent (endless) shape. Fake tickets go through
to_legacy_obj -> kiem_khung; the kept frame is then resolved with
doi_moc at a fixed clock to show it yields a real from/to window.
Questions are written for the test (E54); Korean is written with
unicode escapes.

Run: python tests/test_e712_sang_nay_ket_thuc.py (from Backend).
"""
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))

from app.planner import hieu_cau  # noqa: E402
from app.planner import kieu_thoi_gian as KT  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402

VN = timezone(timedelta(hours=7))
DAY = date(2026, 11, 12)
fails = 0
total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("OK  ", name)
    else:
        fails += 1
        print("SAI ", name, "" if info is None else "-> %s" % (info,))


def ticket(**tg_over):
    tk = {
        "loai_cau": "du_lieu", "cong_cu": "san_luong",
        "chi_so": ["actual_production_qty"], "y_dinh": "",
        "nha_may": "TMS", "nha_may_nguyen_van": "TMS",
        "thoi_gian": {"kieu": "khong_co", "nguyen_van": "", "don_vi": "",
                      "vi_tri": "", "so_nguyen_van": "", "ngay_nguyen_van": "",
                      "thang_nguyen_van": "", "nam_nguyen_van": "", "bat_dau": "",
                      "ket_thuc": "", "gio_bat_dau_nguyen_van": "",
                      "gio_ket_thuc_nguyen_van": "", "ca_nguyen_van": "",
                      "tu_nguyen_van": "", "den_nguyen_van": ""},
        "doi_tuong": [], "pham_vi": [], "chia_theo": [],
        "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
        "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
        "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
        "tham_chieu": "khong", "thieu": [],
        "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": [],
    }
    tk["thoi_gian"].update(tg_over)
    return tk


def frame(tk):
    return (ta.to_legacy_obj(tk).get("khung") or {}).get("thoi_gian") or {}


def kept(question, tk):
    kh = hieu_cau.kiem_khung(ta.to_legacy_obj(tk), question, {})
    return (kh or {}).get("thoi_gian") or {}


def at(hhmm):
    return datetime(DAY.year, DAY.month, DAY.day, int(hhmm[:2]), int(hhmm[3:]), tzinfo=VN)


def window(fr, hhmm="10:00"):
    r = KT.doi_moc(fr, DAY, at(hhmm), "san_xuat")
    return r if isinstance(r, dict) else None


# (a) Vietnamese: this morning, both marks empty.
tk_a = ticket(kieu="trong_ngay", nguyen_van="s\u00e1ng nay", vi_tri="nay",
              bat_dau="", ket_thuc="")
check("(a) adapter frame is dau_ca..bay_gio",
      frame(tk_a).get("bat_dau") == "dau_ca" and frame(tk_a).get("ket_thuc") == "bay_gio",
      frame(tk_a))
kh_a = kept("s\u1ea3n l\u01b0\u1ee3ng nh\u00e0 m\u00e1y TMS s\u00e1ng nay", tk_a)
check("(a) kiem_khung keeps dau_ca..bay_gio",
      kh_a.get("bat_dau") == "dau_ca" and kh_a.get("ket_thuc") == "bay_gio", kh_a)
win_a = window(kh_a)
check("(a) kept frame resolves to from/to 2026-11-12 06:00..10:00",
      win_a is not None and win_a.get("from") == "2026-11-12"
      and win_a.get("to") == "2026-11-12" and win_a.get("gio_tu") == "06:00"
      and win_a.get("gio_den") == "10:00", win_a)

# (b) English and Korean: the same morning, the same result.
for question, phrase in (
        ("output this morning", "this morning"),
        ("\uc624\ub298 \uc544\uce68 \uc0dd\uc0b0\ub7c9", "\uc624\ub298 \uc544\uce68")):
    tk_b = ticket(kieu="trong_ngay", nguyen_van=phrase, vi_tri="nay",
                  bat_dau="", ket_thuc="")
    kh_b = kept(question, tk_b)
    check("(b) %s keeps dau_ca..bay_gio" % phrase,
          kh_b.get("bat_dau") == "dau_ca" and kh_b.get("ket_thuc") == "bay_gio", kh_b)
    win_b = window(kh_b)
    check("(b) %s resolves to from/to 2026-11-12" % phrase,
          win_b is not None and win_b.get("from") == "2026-11-12"
          and win_b.get("to") == "2026-11-12", win_b)

# (c) A ticket that already ends now is unchanged.
tk_c = ticket(kieu="trong_ngay", nguyen_van="s\u00e1ng nay", vi_tri="nay",
              bat_dau="", ket_thuc="bay_gio")
check("(c) already-marked frame is unchanged",
      frame(tk_c).get("bat_dau") == "dau_ca" and frame(tk_c).get("ket_thuc") == "bay_gio",
      frame(tk_c))
check("(c) already-marked frame is kept",
      kept("s\u1ea3n l\u01b0\u1ee3ng nh\u00e0 m\u00e1y TMS s\u00e1ng nay", tk_c).get("ket_thuc") == "bay_gio")

# (d) A morning of another day is left exactly as sent (base behaviour).
tk_d = ticket(kieu="trong_ngay", nguyen_van="s\u00e1ng h\u00f4m qua",
              vi_tri="hom_qua", bat_dau="", ket_thuc="")
check("(d) yesterday morning gains no end",
      frame(tk_d).get("bat_dau") == "dau_ca" and "ket_thuc" not in frame(tk_d), frame(tk_d))
check("(d) yesterday morning frame drops in kiem_khung, as on base",
      "thoi_gian" not in (hieu_cau.kiem_khung(ta.to_legacy_obj(tk_d), "s\u1ea3n l\u01b0\u1ee3ng nh\u00e0 m\u00e1y TMS s\u00e1ng h\u00f4m qua", {}) or {}))
tk_d2 = ticket(kieu="trong_ngay", nguyen_van="s\u00e1ng 12/10", vi_tri="",
               ngay_nguyen_van="12/10", bat_dau="", ket_thuc="")
check("(d) 12/10 morning gains no end and no day",
      frame(tk_d2).get("bat_dau") == "dau_ca" and "ket_thuc" not in frame(tk_d2)
      and "ngay" not in frame(tk_d2), frame(tk_d2))
check("(d) 12/10 morning frame drops in kiem_khung, as on base",
      "thoi_gian" not in (hieu_cau.kiem_khung(ta.to_legacy_obj(tk_d2), "s\u1ea3n l\u01b0\u1ee3ng nh\u00e0 m\u00e1y TMS s\u00e1ng 12/10", {}) or {}))

# (e) A morning with explicit hours keeps those hours.
tk_e = ticket(kieu="trong_ngay", nguyen_van="s\u00e1ng nay t\u1eeb 08:00 \u0111\u1ebfn 10:00",
              vi_tri="nay", bat_dau="gio", ket_thuc="gio",
              gio_bat_dau_nguyen_van="08:00", gio_ket_thuc_nguyen_van="10:00")
check("(e) explicit hours keep gio..gio",
      frame(tk_e).get("bat_dau") == "gio" and frame(tk_e).get("ket_thuc") == "gio"
      and frame(tk_e).get("gio_bat_dau_nguyen_van") == "08:00"
      and frame(tk_e).get("gio_ket_thuc_nguyen_van") == "10:00", frame(tk_e))
kh_e = kept("s\u1ea3n l\u01b0\u1ee3ng nh\u00e0 m\u00e1y TMS s\u00e1ng nay t\u1eeb 08:00 \u0111\u1ebfn 10:00", tk_e)
win_e = window(kh_e)
check("(e) explicit hours resolve to 08:00..10:00",
      win_e is not None and win_e.get("gio_tu") == "08:00" and win_e.get("gio_den") == "10:00", win_e)

print("%s \u2014 %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
