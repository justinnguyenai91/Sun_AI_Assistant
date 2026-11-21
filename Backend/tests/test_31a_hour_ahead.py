# -*- coding: utf-8 -*-
"""3.1a (GS E188/E190): a named start hour still ahead today gets the real reason.

Real chain 12/11: "7h toi den gio" asked at 16:40 answered "today's shift has not
started yet", while shift 1 had been running since 06:00; the true reason is that
19:00 has not come yet. Rule (same mark as the dau_ngay_lam_viec branch and the
morning frames): before the working day starts (06:00) the shift has not started;
once the day is running, a start hour still ahead is in the future (hoi_ky_tuong_lai).
The 00:09 owner sentences of 32R (R5) keep "not in shift yet".

Part 1 runs kieu_thoi_gian.doi_moc on ticket frames; part 2 goes end to end
through POST /analyze with the selector faked by the ticket (E165) on the
harness of test_e163_b1_replay (MES, calendar and clock faked). Questions are
written for the test (E54).
Run: python tests/test_31a_hour_ahead.py (from Backend).
"""
import logging
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)

import test_e163_b1_replay as base  # noqa: E402

from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.adapters.dem_serial_service import FACTORY_CONFIG_PATH  # noqa: E402
from app.planner import kieu_thoi_gian as KT  # noqa: E402


def _is_config_call(call):
    """True when a recorded MES call is the day-start Factory Configuration read (E904)."""
    path = call[1] if isinstance(call, (list, tuple)) and len(call) > 1 else None
    return isinstance(path, str) and path.endswith(FACTORY_CONFIG_PATH)


def _mes_data_calls(calls):
    """Recorded MES calls except the day-start Factory Configuration read."""
    return [c for c in calls if not _is_config_call(c)]


def _mes_config_calls(calls):
    """Day-start Factory Configuration reads within the recorded calls (E913: at most one per turn)."""
    return [c for c in calls if _is_config_call(c)]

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


def frame(start, end="bay_gio", end_span=""):
    return {"kieu": "trong_ngay", "nguyen_van": "%s den gio" % start, "ngay": {"vi_tri": "nay"},
            "bat_dau": "gio", "gio_bat_dau_nguyen_van": start, "ket_thuc": end,
            "gio_ket_thuc_nguyen_van": end_span}


def at(hhmm):
    return datetime(DAY.year, DAY.month, DAY.day, int(hhmm[:2]), int(hhmm[3:]), tzinfo=VN)


def reason(fr, hhmm):
    r = KT.doi_moc(fr, DAY, at(hhmm), "san_xuat")
    return r.ly_do if isinstance(r, KT.HoiLai) else r


# --- part 1: the reason chosen by the hour branch ----------------------------------------
UNIT = [
    # (name, frame, now, expected reason or window start)
    ("7h toi at 16:40 -> in the future", frame("7h toi"), "16:40", "tuong_lai"),
    ("8 in the evening at 12:00 -> in the future", frame("8 in the evening"), "12:00", "tuong_lai"),
    ("오후 7시 at 06:01 -> in the future", frame("오후 7시"), "06:01", "tuong_lai"),
    ("2h chieu at 09:00 -> in the future", frame("2h chieu"), "09:00", "tuong_lai"),
    ("8h sang at 05:30 -> shift not started", frame("8h sang"), "05:30", "chua_vao_ca"),
    ("6h sang at 00:09 -> shift not started (32R R5)", frame("6h sang"), "00:09", "chua_vao_ca"),
    ("7h at 06:00 sharp -> shift not started", frame("7h sang"), "06:00", "chua_vao_ca"),
    ("two named marks reversed stay khung_dao", frame("9h toi", "gio", "7h toi"), "21:30", "khung_dao"),
]
for name, fr, now, want in UNIT:
    got = reason(fr, now)
    check("unit " + name, got == want, got)

ok = KT.doi_moc(frame("7h toi"), DAY, at("21:30"), "san_xuat")
check("unit 7h toi at 21:30 -> window 19:00-21:30",
      isinstance(ok, dict) and str(ok.get("gio_tu"))[:5] == "19:00" and str(ok.get("gio_den"))[:5] == "21:30", ok)

# A ticket ending "now" with an empty day position (the 21:30 CT1211-04 ticket had vi_tri "") gets today
# in the adapter; without a start mark or with a named end hour the day stays unset (the frame check asks).
from app.planner import ticket_adapter as TA  # noqa: E402
_flat = {"kieu": "trong_ngay", "nguyen_van": "7h toi den gio", "vi_tri": "", "bat_dau": "gio",
         "gio_bat_dau_nguyen_van": "7h toi", "ket_thuc": "bay_gio"}
_onto = TA._ontology_doc()
lf = TA._legacy_thoi_gian(dict(_flat), _onto, co_chi_so=True)
check("adapter no day + until now -> ngay nay", (lf.get("ngay") or {}).get("vi_tri") == "nay", lf)
lf = TA._legacy_thoi_gian(dict(_flat, ket_thuc="gio", gio_ket_thuc_nguyen_van="9h toi"), _onto, co_chi_so=True)
check("adapter no day + named end hour -> no day", "ngay" not in lf, lf)
lf = TA._legacy_thoi_gian(dict(_flat, vi_tri="truoc"), _onto, co_chi_so=True)
check("adapter keeps a stated day", (lf.get("ngay") or {}).get("vi_tri") == "truoc", lf)

# The sentence of the new reason exists in all three languages and names the future, not the shift.
for lang, word in (("vi", "tương lai"), ("en", "future"), ("ko", "미래")):
    txt = ktl.cau("hoi_ky_tuong_lai", lang)
    check("sentence tuong_lai %s names the future" % lang, word in txt, txt)

# --- part 2: end to end through POST /analyze -------------------------------------------
TIME = {"kieu": "trong_ngay", "nguyen_van": "7h toi den gio", "vi_tri": "nay", "bat_dau": "gio",
        "gio_bat_dau_nguyen_van": "7h toi", "ket_thuc": "bay_gio"}
# The 16:40 real turn reached san_luong (the period ask-back of app._hoi_ky); dem_serial at 21:30 checks the
# window still resolves once 19:00 has passed. dem_serial before 19:00 asks its own generic window question
# on the base too (pre-existing, no wrong number): not pinned here.
E2E = [
    # (case, now, question, ticket, ask-back expected?)
    ("san_luong 16:40", at("16:40"), "san luong tms tu 7h toi den gio",
     base.ticket(TIME, cong_cu="san_luong", doi_tuong=[]), True),
    ("dem_serial 21:30", at("21:30"), "may plasma 1 tu 7h toi den gio bao nhieu serial", base.ticket(TIME), False),
    ("dem_serial 21:30 no day", at("21:30"), "may plasma 1 tu 7h toi den gio bao nhieu serial (no day)",
     base.ticket(dict(TIME, vi_tri="")), False),
]


def run_cases(client):
    plans = {}
    base.fs.install(lambda q: plans.get(q))
    for case, now, question, tk, ask_back in E2E:
        base.ENV["now"], base.ENV["fetch"], base.ENV["calendar"], base.ENV["plans"] = now, [], [], []
        plans[question] = tk
        code, b = base.ask(client, question, None, "t31a" + case.replace(":", "").replace(" ", ""))
        txt = str(b.get("chat_text") or "")
        rows = (b.get("planner_result") or {}).get("data") or []
        r0 = rows[0] if rows and isinstance(rows[0], dict) else {}
        check("e2e %s 200" % case, code == 200, code)
        if ask_back:
            # Either fixed future sentence (hoi_ky_tuong_lai or the B65-8 future-period one) states the reason.
            check("e2e %s says the hour has not come yet" % case, "tương lai" in txt or "chưa tới" in txt, txt[:200])
            check("e2e %s does not say the shift has not started" % case, "chưa vào ca" not in txt.lower(), txt[:200])
            check("e2e %s no MES scan fetched" % case, not _mes_data_calls(base.ENV["fetch"]), base.ENV["fetch"])
            check("e2e %s at most 1 factory config read" % case,
                  len(_mes_config_calls(base.ENV["fetch"])) <= 1, base.ENV["fetch"])
        else:
            check("e2e %s counts 19:00-21:30" % case,
                  r0.get("gio_tu") == "19:00" and r0.get("gio_den") == "21:30", r0)
            check("e2e %s at most 1 factory config read" % case,
                  len(_mes_config_calls(base.ENV["fetch"])) <= 1, base.ENV["fetch"])


def main():
    svc = base.get_oee_service()
    D, thuc_the, gio_vn = base.D, base.thuc_the, base.gio_vn
    real_chay = D.chay

    async def spy_chay(plan):
        base.ENV["plans"].append(plan)
        return await real_chay(plan)

    saved = (svc._fetch_all, svc.lich_hom_nay, D._cong_doan, D.chay, thuc_the.nap_danh_muc_may,
             thuc_the.nha_may_co_quyen, gio_vn.bay_gio)
    real_now = gio_vn.bay_gio
    svc._fetch_all, svc.lich_hom_nay, D._cong_doan, D.chay = base.fetch, base.calendar_for, base.cong_doan, spy_chay
    thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = base.nap, base.co_quyen
    gio_vn.bay_gio = lambda now=None: base.ENV["now"] if now is None else real_now(now)
    ctx = base.appmod.context_manager
    real_save = ctx.save_message

    async def no_save(**kw):
        return None

    ctx.save_message = no_save
    try:
        run_cases(base.TestClient(base.appmod.app, raise_server_exceptions=False))
    finally:
        ctx.save_message = real_save
        (svc._fetch_all, svc.lich_hom_nay, D._cong_doan, D.chay, thuc_the.nap_danh_muc_may,
         thuc_the.nha_may_co_quyen, gio_vn.bay_gio) = saved


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    base.install()
    try:
        main()
    finally:
        base.restore()
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    print("Passed: %d/%d" % (total - fails, total))
    sys.exit(1 if fails else 0)
