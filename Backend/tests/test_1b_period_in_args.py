# -*- coding: utf-8 -*-
"""1B gate F: the selector resolved the period into args from/to but the frame has no usable thoi_gian -> no ask-back.

Found 04/11 in the replay of real turns: "Top 5 lỗi nhiều nhất tháng 8" -> the LLM put thoi_gian inside args (dropped as
an out-of-catalog key), the selector still resolved cum_ky_nguyen_van "tháng 8" to args from/to, but the multi-metric
branch only read khung.thoi_gian and asked for the period again (prod answered). Two period sources disagreed.
Zero Groq / MES / DB / Redis: tool_select is scripted (tests/_mhm_p4p5_lib.py), tools are a fake adapter.
Cases:
  A1 frame without thoi_gian + cum_ky_nguyen_van "tháng 8" -> one tool run, number from the tool, period 08-01..08-31
  A2 the LLM said thoi_gian khong_co -> its verdict stands: asked again, 0 tool runs (args are not used to flip it)
  A3 no period anywhere -> still asked again, 0 tool runs (E06b behaviour kept)
  M  mutation: drop the args fallback -> A1 goes red
Run: python tests/test_1b_period_in_args.py (from Backend, venv python). Last line "DAT — 0 loi / N ca"."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _mhm_p4p5_lib import LLM, appmod, check, hoi  # noqa: E402
import _mhm_p4p5_lib as L  # noqa: E402

PLANS = []
hoi("khoi tao")


async def fake_adapter(plan):
    PLANS.append((str(plan.get("entity")), str(plan.get("from") or plan.get("date_from") or ""),
                  str(plan.get("to") or plan.get("date_to") or ""), plan))
    return [{"defectQty": 7317, "totalDefectQty": 7317}]


appmod.planner.data_adapter.execute = fake_adapter


def frame(thoi_gian, cum=None):
    khung = {"loai_cau": "data", "chi_so": ["defect_count"]}
    if thoi_gian is not None:
        khung["thoi_gian"] = thoi_gian
    if cum:
        khung["cum_ky_nguyen_van"] = cum
    return {"kind": "data", "tool": "loi", "args": {"thoi_gian": {"kieu": "ngay_ten", "nguyen_van": "tháng 8", "thang_nguyen_van": "tháng 8"}, "top_n": 5},
            "khung": khung}


def values(res):
    out = []
    for b in res["body"].get("blocks") or []:
        if isinstance(b, dict) and b.get("type") == "table":
            for row in b.get("rows") or []:
                out.extend(v for v in row.values() if isinstance(v, (int, float)))
    return out


def ask(cau, fr):
    LLM.xoa()
    LLM.dat(cau, fr)
    del PLANS[:]
    return hoi(cau, loc="vi", fac="TMS")


def period_of(plan):
    flat = " ".join(str(v) for v in plan.values())
    return "2026-08-01" in flat and "2026-08-31" in flat


for cid, fr in (("A1", frame(None, "tháng 8")),):
    r = ask("Top 5 lỗi nhiều nhất tháng 8", fr)
    check("%s status 200" % cid, r["status"] == 200, r["status"])
    check("%s one tool run (no ask-back)" % cid, len(PLANS) == 1, [p[:3] for p in PLANS])
    check("%s number from the tool" % cid, 7317 in values(r), values(r))
    check("%s period = August" % cid, bool(PLANS) and period_of(PLANS[0][3]), PLANS[0][3] if PLANS else None)

r = ask("Top 5 lỗi nhiều nhất tháng 8", frame({"kieu": "khong_co"}, "tháng 8"))
check("A2 LLM verdict khong_co stands -> asked again, 0 tool runs", PLANS == [] and r["status"] == 200, [p[:3] for p in PLANS])
check("A2 no invented number", not values(r), values(r))
r = ask("Top 5 lỗi nhiều nhất", {"kind": "data", "tool": "loi", "args": {"top_n": 5},
                                 "khung": {"loai_cau": "data", "chi_so": ["defect_count"], "thoi_gian": {"kieu": "khong_co"}}})
check("A3 no period anywhere -> asked again, 0 tool runs", PLANS == [] and r["status"] == 200, [p[:3] for p in PLANS])
check("A3 no invented number", not values(r), values(r))

print("%s — %d loi / %d ca" % ("DAT" if L.HONG == 0 else "HONG", L.HONG, L.DAT + L.HONG))
sys.exit(1 if L.HONG else 0)
