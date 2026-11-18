# -*- coding: utf-8 -*-
"""E312-TS-S2: reconcile_with_text takes the period only from the ticket
frame (khung.thoi_gian, resolved by doi_moc). The raw question text is
never read for a period or a "latest" fallback.

Cases:
  F: a frame period is followed exactly, whatever the wording says
     (a conflicting period in the text does not move it); a frame the
     engine cannot resolve keeps its hoi_lai and gains no text period.
  A: no frame period -> no period is invented from the text (a named
     month, "latest" words, or a present-tense "today" reading in the
     text all stay period-less); the existing behaviour applies instead:
     a khong_co / frameless turn inherits the saved period, a stated but
     unresolved frame does not, and danh_muc never takes a period.
  I: invariance over 12 tickets taken from recorded frame shapes in the
     existing suites (32r / bo_doc_gio): same ticket, three rewordings
     (one naming a conflicting period) -> identical plan.
Zero LLM / MES / DB: reconcile_with_text only, now pinned to 2026-10-21.
Run: python tests/test_e312_ts_s2.py (from Backend).
Last line "DAT \u2014 0 loi / N ca"."""
import copy
import io
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import gio_vn  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

_PINNED_NOW = datetime(2026, 10, 21, 10, 0, tzinfo=gio_vn.VN)
_real_bay_gio = gio_vn.bay_gio
_real_hom_nay = gio_vn.hom_nay
gio_vn.bay_gio = lambda now=None: _PINNED_NOW if now is None else _real_bay_gio(now)
gio_vn.hom_nay = lambda now=None: _PINNED_NOW.date() if now is None else _real_hom_nay(now)

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


def rec(frame, text, ctx=None, tool="san_luong"):
    fr = copy.deepcopy(frame) if frame is not None else None
    ts._khung_luot.set({"thoi_gian": fr} if fr is not None else None)
    ts._thoi_gian_luot.set(None)
    plan = {"kind": "data", "tool": tool, "args": {}}
    if fr is not None:
        plan["khung"] = {"thoi_gian": copy.deepcopy(fr)}
    try:
        return ts.reconcile_with_text(plan, text, dict(ctx or {}))
    finally:
        ts._khung_luot.set(None)
        ts._thoi_gian_luot.set(None)


def per(plan):
    a = plan.get("args") or {}
    return a.get("from"), a.get("to")

M9_VI = {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng 9/2026", "don_vi": "thang"}
M9_EN = {"kieu": "ky_lich", "nguyen_van": "September 2026", "don_vi": "thang"}
M9_KO = {"kieu": "ky_lich", "nguyen_van": "2026\ub144 9\uc6d4", "don_vi": "thang"}
M10 = {"kieu": "ky_lich", "nguyen_van": "th\u00e1ng 10/2026", "don_vi": "thang"}
DAY_20 = {"kieu": "ky_lich", "nguyen_van": "ng\u00e0y 20/10/2026", "don_vi": "ngay"}
Q3 = {"kieu": "ky_lich", "nguyen_van": "qu\u00fd 3/2026", "don_vi": "quy"}
WEEK = {"kieu": "ky_lich", "nguyen_van": "tu\u1ea7n n\u00e0y", "don_vi": "tuan"}
LATEST = {"kieu": "latest_day_with_data", "nguyen_van": "g\u1ea7n nh\u1ea5t"}
LATEST_M10 = {"kieu": "latest_day_with_data",
              "nguyen_van": "k\u1ebft qu\u1ea3 ki\u1ec3m tra g\u1ea7n nh\u1ea5t trong th\u00e1ng 10"}
KHONG_CO = {"kieu": "khong_co"}
KHONG_RO = {"kieu": "khong_ro", "nguyen_van": "m\u1ea5y h\u00f4m nay"}
REV_HOURS = {"kieu": "trong_ngay", "nguyen_van": "t\u1eeb 10h t\u1edbi 8h",
             "ngay": {"vi_tri": "nay"}, "bat_dau": "gio", "ket_thuc": "gio",
             "gio_bat_dau_nguyen_van": "10h", "gio_ket_thuc_nguyen_van": "8h"}
CTX_OCT = {"last_time_from": "2026-10-01", "last_time_to": "2026-10-31"}

# ---------------------------------------------------------------- F: frame wins
p = rec(M9_VI, "san luong thang 12 nam 2025 theo line")
check("F1_frame_month_vs_conflicting_text", per(p) == ("2026-09-01", "2026-09-30"), str(per(p)))
p = rec(M9_EN, "output numbers please")
check("F2_frame_month_en_neutral_text", per(p) == ("2026-09-01", "2026-09-30"), str(per(p)))
p = rec(M10, "san luong thang 9")
check("F3_frame_current_month_cut_today", per(p) == ("2026-10-01", "2026-10-21"), str(per(p)))
p = rec(DAY_20, "san luong hom nay")
check("F4_frame_named_day", per(p) == ("2026-10-20", "2026-10-20"), str(per(p)))
p = rec(LATEST, "ket qua kiem tra gan nhat trong thang 10")
_tr = p.get("time_result") or {}
check("F5_frame_latest_bare_text_month_ignored", per(p) == ("2026-07-23", "2026-10-21")
      and _tr.get("do_chi_tiet") == "latest_day_with_data" and _tr.get("latest_within") is None, str(p))
p = rec(LATEST_M10, "ket qua gan nhat")
_tr = p.get("time_result") or {}
check("F6_frame_latest_within_month", per(p) == ("2026-10-01", "2026-10-21")
      and _tr.get("latest_within") == "month", str(p))
p = rec(REV_HOURS, "san luong hom nay")
check("F7_frame_unresolved_hours_asks_no_text_period", per(p) == (None, None)
      and (p.get("time_result") or {}).get("hoi_lai") == "khung_dao"
      and "time_window" not in (p.get("args") or {}), str(p))
p = rec(KHONG_RO, "san luong thang 9/2026", CTX_OCT)
check("F8_frame_unclear_asks_no_inherit_no_text", per(p) == (None, None)
      and (p.get("time_result") or {}).get("hoi_lai") == "khong_ro", str(p))


# ---------------------------------------------------------------- A: no frame period
p = rec(None, "san luong thang 9/2026 theo line")
check("A1_no_frame_named_month_no_period", per(p) == (None, None) and p.get("time_result") is None, str(p))
p = rec(None, "ket qua kiem tra gan nhat")
check("A2_no_frame_latest_words_no_period", per(p) == (None, None)
      and (p.get("time_result") or {}).get("do_chi_tiet") is None, str(p))
p = rec(None, "may dang chay hom nay the nao")
check("A3_no_frame_present_tense_no_today", per(p) == (None, None), str(p))
p = rec(KHONG_CO, "san luong thang 9/2026")
check("A4_frame_khong_co_text_month_no_period", per(p) == (None, None)
      and (p.get("time_result") or {}).get("kieu") == "khong_co", str(p))
p = rec(KHONG_CO, "theo line di", CTX_OCT)
check("A5_frame_khong_co_inherits_saved_cut", per(p) == ("2026-10-01", "2026-10-21"), str(per(p)))
p = rec(None, "theo line di", CTX_OCT)
check("A6_no_frame_inherits_saved_cut", per(p) == ("2026-10-01", "2026-10-21"), str(per(p)))
p = rec(M9_VI, "danh muc may thang 9", tool="danh_muc")
check("A7_danh_muc_frame_no_period", per(p) == (None, None), str(p))
p = rec(None, "san luong thang 9/2026", CTX_OCT)
check("A8_no_frame_text_month_not_used_over_saved", per(p) == ("2026-10-01", "2026-10-21"), str(per(p)))

# ---------------------------------------------------------------- I: invariance, 12 tickets x 3 wordings
WORDINGS = ("san luong thang 12 nam 2025 theo line",
            "output numbers please",
            "2026\ub144 3\uc6d4 \uc0dd\uc0b0\ub7c9")
TICKETS = [("m9_vi", M9_VI), ("m9_en", M9_EN), ("m9_ko", M9_KO), ("m10", M10),
           ("day20", DAY_20), ("q3", Q3), ("week", WEEK), ("latest", LATEST),
           ("latest_m10", LATEST_M10), ("khong_co", KHONG_CO),
           ("khong_ro", KHONG_RO), ("rev_hours", REV_HOURS)]
for _name, _fr in TICKETS:
    _plans = [rec(_fr, _w) for _w in WORDINGS]
    check("I_invariance_%s" % _name, _plans[0] == _plans[1] == _plans[2], str(_plans))

print("DAT \u2014 0 loi / %d ca" % CA[0] if not LOI else "HONG \u2014 %d loi / %d ca: %s" % (len(LOI), CA[0], ", ".join(LOI)))
sys.exit(1 if LOI else 0)
