# -*- coding: utf-8 -*-
"""E201-3: a future intraday frame names its normalized start hour.

Prod 11:58: '7h toi den gio' was answered with the generic future-period
sentence, repeating the user's raw phrase as the period label and offering
year/month examples for an intraday question. Rule (brief E201 (3)):
- when the ticket carries an intraday frame for today with a normalized
  start hour, the fixed sentence names that HH:MM, says today has not
  reached it, and suggests the same start hour yesterday;
- a period without an hour (day/week/month/year) keeps the old sentence;
- the blocking condition itself is unchanged (only the sentence).

Unit part calls app._cau_ky_tuong_lai on hand-written tickets shaped like
the selector's real output (a future intraday frame yields
time_result {hoi_lai: tuong_lai, phrase}; the normalized hour is recovered
from the frame). End-to-end part goes through POST /analyze on the
test_e163_b1_replay harness (MES, calendar and clock faked). Questions are
written for this test (E54).
Run: python tests/test_e201_future_hour.py (from Backend).
"""
import logging
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)

import test_e163_b1_replay as base  # noqa: E402

from app.app import _cau_ky_tuong_lai  # noqa: E402

VN = timezone(timedelta(hours=7))
DAY = date(2026, 11, 13)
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


def intraday_plan(start_text, frame_text, args=None, time_result=None):
    tg = {"kieu": "trong_ngay", "nguyen_van": frame_text, "ngay": {"vi_tri": "nay"},
          "bat_dau": "gio", "gio_bat_dau_nguyen_van": start_text, "ket_thuc": "bay_gio"}
    return {"kind": "data", "tool": "dem_serial", "args": args or {},
            "khung": {"thoi_gian": tg},
            "time_result": time_result if time_result is not None else
            {"hoi_lai": "tuong_lai", "nguyen_van": frame_text, "phrase": frame_text}}


def unit_part():
    # '7h toi den gio' at 11:58: the frame normalizes the start to 19:00.
    r = _cau_ky_tuong_lai("vi", DAY, intraday_plan("7h toi", "7h toi den gio")) or ""
    check("unit vi names normalized hour", "19:00" in r, r)
    check("unit vi says today", "hôm nay" in r, r)
    # dot14 merge: E889 closes the suggestion at the working-day start (GS E889/E897).
    check("unit vi suggests yesterday same hour", "hôm qua" in r and "*từ 19:00 hôm qua đến 06:00 sáng nay*" in r, r)
    check("unit vi no raw phrase as label", "7h toi" not in r, r)
    check("unit vi no year/month suggestion", "năm nay" not in r and "tháng trước" not in r, r)
    # A plain named hour: 'tu 20h' asked at 08:00 -> 20:00 (flat day-position shape).
    p = intraday_plan("20h", "tu 20h den gio")
    _tg = p["khung"]["thoi_gian"]
    _tg["vi_tri"] = _tg.pop("ngay")["vi_tri"]
    r = _cau_ky_tuong_lai("vi", DAY, p) or ""
    check("unit vi 20h names 20:00", "20:00" in r and "hôm qua" in r, r)
    # The normalized hour may also sit on the ticket as an HH:MM field.
    p = intraday_plan("7h toi", "7h toi den gio", args={"gio_tu": "19:00"})
    r = _cau_ky_tuong_lai("vi", DAY, p) or ""
    check("unit vi hour from args field", "19:00" in r and "hôm qua" in r, r)
    # English and Korean get the same intraday sentence in their language.
    r = _cau_ky_tuong_lai("en", DAY, intraday_plan("7h toi", "7h toi den gio")) or ""
    check("unit en names hour + yesterday", "19:00" in r and "yesterday" in r and "7h toi" not in r, r)
    r = _cau_ky_tuong_lai("ko", DAY, intraday_plan("7h toi", "7h toi den gio")) or ""
    check("unit ko names hour + yesterday", "19:00" in r and "어제" in r and "7h toi" not in r, r)
    # Next year (no hour): the old generic sentence stays untouched.
    p = {"kind": "data", "tool": "san_luong",
         "args": {"from": "2027-01-01", "to": "2027-12-31"},
         "khung": {"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "năm sau"}},
         "time_result": {"from": "2027-01-01", "to": "2027-12-31", "phrase": "năm sau"}}
    r = _cau_ky_tuong_lai("vi", DAY, p) or ""
    check("unit next year keeps old sentence", "năm sau" in r and "năm nay" in r and "tháng trước" in r, r)
    check("unit next year no hour sentence", "19:00" not in r and "hôm qua" not in r, r)
    # An hour field on a month frame must not trigger the intraday sentence.
    p = {"kind": "data", "tool": "san_luong",
         "args": {"from": "2026-12-01", "to": "2026-12-31"},
         "khung": {"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "tháng sau"}},
         "time_result": {"from": "2026-12-01", "to": "2026-12-31", "phrase": "tháng sau", "gio_tu": "19:00"}}
    r = _cau_ky_tuong_lai("vi", DAY, p) or ""
    check("unit month frame keeps old sentence", "tháng sau" in r and "hôm qua" not in r, r)
    # E216b: a future DAY with an hour names the normalized hour + the day
    # from the ticket (14/11), never the raw phrase, never 'yesterday'.
    p = intraday_plan("7h toi", "7h toi ngay mai",
                      args={"from": "2026-11-14", "to": "2026-11-14"},
                      time_result={"from": "2026-11-14", "to": "2026-11-14", "phrase": "7h toi ngay mai"})
    p["khung"]["thoi_gian"]["ngay"]["vi_tri"] = "sau"
    r = _cau_ky_tuong_lai("vi", DAY, p) or ""
    check("unit tomorrow names hour + ticket day", "19:00" in r and "14/11" in r, r)
    check("unit tomorrow no yesterday / raw / year tip", "hôm qua" not in r and "7h toi" not in r and "năm nay" not in r, r)
    r = _cau_ky_tuong_lai("en", DAY, p) or ""
    check("unit tomorrow en names hour + day", "19:00" in r and "14/11" in r and "yesterday" not in r, r)
    r = _cau_ky_tuong_lai("ko", DAY, p) or ""
    check("unit tomorrow ko names hour + day", "19:00" in r and "14/11" in r and "어제" not in r, r)


# --- end to end through POST /analyze -------------------------------------
TIME = {"kieu": "trong_ngay", "nguyen_van": "7h toi den gio", "vi_tri": "nay", "bat_dau": "gio",
        "gio_bat_dau_nguyen_van": "7h toi", "ket_thuc": "bay_gio"}
YEAR = {"kieu": "ky_lich", "nguyen_van": "năm sau", "don_vi": "nam", "vi_tri": "sau"}
E2E = [
    ("intraday 11:58", datetime(2026, 11, 13, 11, 58, tzinfo=VN),
     "san luong tms tu 7h toi den gio", base.ticket(TIME, cong_cu="san_luong", doi_tuong=[]), "hour"),
    ("next year 11:58", datetime(2026, 11, 13, 11, 58, tzinfo=VN),
     "sản lượng TMS năm sau", base.ticket(YEAR, cong_cu="san_luong", doi_tuong=[]), "old"),
]


def run_cases(client):
    plans = {}
    base.fs.install(lambda q: plans.get(q))
    for case, now, question, tk, want in E2E:
        base.ENV["now"], base.ENV["fetch"], base.ENV["calendar"], base.ENV["plans"] = now, [], [], []
        plans[question] = tk
        code, b = base.ask(client, question, None, "e201f" + case.replace(":", "").replace(" ", ""))
        txt = str(b.get("chat_text") or "")
        check("e2e %s 200" % case, code == 200, code)
        if want == "hour":
            check("e2e %s names 19:00 + yesterday" % case, "19:00" in txt and "hôm qua" in txt, txt[:220])
            check("e2e %s no raw phrase / year-month tip" % case,
                  "7h toi" not in txt and "năm nay" not in txt and "tháng trước" not in txt, txt[:220])
            _cfg_e201 = [f for f in base.ENV["fetch"] if f[1] == "/factory-configuration/search"]
            _data_e201 = [f for f in base.ENV["fetch"] if f[1] != "/factory-configuration/search"]
            check("e2e %s no MES data fetched" % case, not _data_e201, _data_e201)
            assert len(_cfg_e201) <= 1, (case, len(_cfg_e201))
        else:
            check("e2e %s keeps old sentence" % case, "2027" in txt and "năm nay" in txt and "tháng trước" in txt, txt[:220])
            check("e2e %s no hour sentence" % case, "19:00" not in txt and "hôm qua" not in txt, txt[:220])


def main():
    unit_part()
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
    sys.exit(1 if fails else 0)
