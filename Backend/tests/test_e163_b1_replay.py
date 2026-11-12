# -*- coding: utf-8 -*-
"""E163 — B.1 (E159) end to end through POST /analyze: replay of the selector
tickets of prod requests #2769 / #2770 / #2771 / #2919 (12/11 log).

GS E165: the selector LLM call is faked with the ticket JSON (_fake_selector),
then the real ticket_adapter -> _validate -> plan path runs; no hand-built
tool_plan. MES (scan fetch, machine catalogue, shift calendar) and the clock
are faked. Questions are written for the test (E54); the ticket shapes are the
logged ones. #2769 left no ticket in the log: it is rebuilt from its logged
args (factory, equipment, from/to = today, no time_window) with a "today"
calendar frame.

Each case checks: no time-window question, dem_serial counts the expected
window (rows gio_tu / gio_den / so_serial), the answer states the window, the
args reaching dem_serial carry the logged fields, one selector call, every MES
call carries the user's Bearer token.

Mutation (GS E163): with E163_MUTATE=1 the time_window read of dem_serial is
removed (thoi_gian_ghep.khung_tu_args -> None); the suite must go red (#2771
asks for a window). #2770 stays green under it by design: its ticket frame
(trong_ngay, start current_shift, today) still reaches dem_serial through
the H-2 path (kieu_thoi_gian.current_shift_args). No raw-text read is left
(KHOAN-M1-39 V3 removed thoi_gian_ghep.parse from dem_serial).
Run: python tests/test_e163_b1_replay.py (from Backend).
"""
import copy
import os
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
CUT = SRC.index("logging.disable(logging.NOTSET)")
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(head)", "exec"), NS)  # noqa: S102

import _fake_selector as fs  # noqa: E402

install, restore, ask = NS["install"], NS["restore"], NS["ask"]
TestClient, appmod, Planner = NS["TestClient"], NS["appmod"], NS["Planner"]

from app.adapters import dem_serial_service as D  # noqa: E402
from app.adapters.oee_service import _Rows, get_oee_service  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import thoi_gian_ghep, thuc_the  # noqa: E402

MUTATE = os.environ.get("E163_MUTATE") == "1"
USER_TOKEN = "token-test-b111-gia"  # the mesToken ask() sends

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


VN = timezone(timedelta(hours=7))
DM = [{"equipment_code": "TMS-050-0001", "equipment_name": "MAY PLASMA 1",
       "equipment_class_name": "Plasma", "line_id": 1, "state": "RUNNING"}]


def shift_calendar(day):
    # TMS line 1 (VN): D001001 06:00-18:00, D001002 18:00-06:00 next day.
    d6 = datetime(day.year, day.month, day.day, 6, 0, tzinfo=VN)
    return {"doan": [{"bat_dau": d6, "ket_thuc": d6 + timedelta(hours=12), "ten_ca": "D001001", "line": "1"},
                     {"bat_dau": d6 + timedelta(hours=12), "ket_thuc": d6 + timedelta(hours=24), "ten_ca": "D001002",
                      "line": "1"}]}


def scan(utc, prod_day):
    return {"factoryCode": "FAC01", "process": "PLASMA1", "serialQty": 1, "productionTime": utc,
            "actualDate": prod_day}


# Scan times (VN): 11/11 05:30, 07:00, 12:00, 18:30, 19:30, 20:00, 21:30; 12/11 06:30, 07:30, 08:00.
DATA = [scan("2026-11-10T22:30:00Z", "2026-11-10"), scan("2026-11-11T00:00:00Z", "2026-11-11"),
        scan("2026-11-11T05:00:00Z", "2026-11-11"), scan("2026-11-11T11:30:00Z", "2026-11-11"),
        scan("2026-11-11T12:30:00Z", "2026-11-11"), scan("2026-11-11T13:00:00Z", "2026-11-11"),
        scan("2026-11-11T14:30:00Z", "2026-11-11"), scan("2026-11-11T23:30:00Z", "2026-11-12"),
        scan("2026-11-12T00:30:00Z", "2026-11-12"), scan("2026-11-12T01:00:00Z", "2026-11-12")]

ENV = {"now": None, "fetch": [], "calendar": [], "plans": []}


async def fetch(factory, path, params, token=None, *a, **k):
    ENV["fetch"].append((factory, path, dict(params or {}), token))
    out = _Rows(DATA)
    out.truncated = 0
    return out


async def calendar_for(factory, ngay, token=None, bao_loi=False):
    ENV["calendar"].append((factory, ngay, token))
    return shift_calendar(ngay)


async def cong_doan(fac, ma):
    return {"process_id": 77, "so_may": 1}


async def nap(fac):
    return [dict(x, factory="FAC01") for x in DM]


async def co_quyen(fac, args=None):
    return []


def ticket(time=None, refers="khong", **over):
    """A full ticket (ticket_schema shape, every field present) for dem_serial on machine MAY PLASMA 1."""
    tg = {"kieu": "khong_co", "nguyen_van": "", "don_vi": "", "vi_tri": "", "so_nguyen_van": "",
          "ngay_nguyen_van": "", "thang_nguyen_van": "", "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "",
          "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "", "ca_nguyen_van": "",
          "tu_nguyen_van": "", "den_nguyen_van": ""}
    tg.update(time or {})
    base = {"loai_cau": "du_lieu", "cong_cu": "dem_serial", "chi_so": [], "y_dinh": "",
            "nha_may": "TMS", "nha_may_nguyen_van": "", "thoi_gian": tg,
            "doi_tuong": [{"loai": "may", "nguyen_van": "MAY PLASMA 1"}], "pham_vi": [], "chia_theo": [],
            "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""}, "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
            "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []}, "tham_chieu": refers, "thieu": [],
            "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}
    base.update(over)
    return base


# #2770 / #2771 are follow-ups of a serial count on the same machine: the question is the time phrase alone
# (as in prod), the machine comes from the ticket the selector filled from the history.
PREV_MACHINE = [{"nguyen_van": "máy plasma 1", "loai": "may"}]
SAVED_SERIAL = {"factory_code": "FAC01", "last_entity": "serial_count",
                "data_topic": {"last_entity": "serial_count", "doi_tuong": PREV_MACHINE}}
# The previous turn of #2919 asked today's output; the follow-up names the object again but no day, and
# keeps the previous day (from/to). Prod named a station in a rerun turn; here a machine in the question.
SAVED_2919 = {"factory_code": "FAC01", "last_entity": "production",
              "last_time_from": "2026-11-12", "last_time_to": "2026-11-12"}
CASES = [
    # (request, now VN, question, ticket, saved context, logged args subset, (gio_tu, gio_den, so_serial))
    ("#2769", datetime(2026, 11, 11, 21, 12, tzinfo=VN), "máy plasma 1 hôm nay có bao nhiêu serial",
     # The sentence matches the dem_serial rule (tool_selector._rule_tool_params), which replaces the ticket
     # args with {} as in prod; the day reaches dem_serial only as the frame (H-2), checked below.
     ticket({"kieu": "ky_lich", "nguyen_van": "hôm nay", "don_vi": "ngay", "vi_tri": "nay"}), None,
     {}, ("06:00", "21:12", 5)),
    ("#2770", datetime(2026, 11, 11, 21, 13, tzinfo=VN), "tu dau ca toi gjo",
     ticket({"kieu": "trong_ngay", "nguyen_van": "tu dau ca toi gjo", "vi_tri": "nay",
             "bat_dau": "current_shift", "ket_thuc": "bay_gio"}, refers="cau_truoc"), SAVED_SERIAL,
     {"factory": "TMS", "from": "2026-11-11", "to": "2026-11-11",
      "time_window": {"start": "current_shift", "end": "bay_gio"}}, ("18:00", "21:13", 3)),
    ("#2771", datetime(2026, 11, 11, 21, 14, tzinfo=VN), "7h toi den gio",
     ticket({"kieu": "trong_ngay", "nguyen_van": "7h toi den gio", "vi_tri": "nay", "bat_dau": "gio",
             "gio_bat_dau_nguyen_van": "7h toi", "ket_thuc": "bay_gio"}, refers="cau_truoc"), SAVED_SERIAL,
     {"factory": "TMS", "from": "2026-11-11", "to": "2026-11-11",
      "time_window": {"start": "2026-11-11T19:00+07:00", "end": "bay_gio"}}, ("19:00", "21:14", 2)),
    # Follow-up turn: the ticket names no day, the day of the previous turn remains in from/to (E159-B1 path).
    ("#2919", datetime(2026, 11, 12, 7, 55, tzinfo=VN), "còn máy plasma 1 thì sao",
     ticket(refers="cau_truoc"), SAVED_2919,
     {"factory": "TMS", "from": "2026-11-12", "to": "2026-11-12"}, ("06:00", "07:55", 2)),
]


def subset(want, got):
    if not isinstance(got, dict):
        return False
    for k, v in want.items():
        if isinstance(v, dict):
            if not subset(v, got.get(k)):
                return False
        elif str(got.get(k)) != str(v):
            return False
    return True


def run_cases(client):
    plans = {}
    fs.install(lambda q: plans.get(q))
    for rid, now, question, tk, saved, logged, (t0, t1, n) in CASES:
        ENV["now"], ENV["fetch"], ENV["calendar"], ENV["plans"] = now, [], [], []
        plans[question] = tk
        n0 = len(fs.CALLS)
        code, b = ask(client, question, None, "e163" + rid[1:], saved=saved)
        txt = str(b.get("chat_text") or "")
        src = str((b.get("intent") or {}).get("source") or "")
        rows = (b.get("planner_result") or {}).get("data") or []
        r0 = rows[0] if rows and isinstance(rows[0], dict) else {}
        got_args = ENV["plans"][-1].get("args") if ENV["plans"] else None
        check("%s 200 via dem_serial" % rid, code == 200 and src == "dem_serial", (code, src, txt[:120]))
        check("%s no time-window question" % rid,
              (b.get("intent") or {}).get("intent") != "clarify" and "khung giờ" not in txt.lower(), txt[:160])
        check("%s window %s-%s" % (rid, t0, t1), r0.get("gio_tu") == t0 and r0.get("gio_den") == t1, r0)
        check("%s so_serial %d" % (rid, n), r0.get("so_serial") == n, r0)
        check("%s answer states the window" % rid, t0 in txt and t1 in txt, txt[:200])
        check("%s args carry the logged fields" % rid, subset(logged, got_args), got_args)
        got_frame = (ENV["plans"][-1].get("khung") or {}).get("thoi_gian") if ENV["plans"] else None
        check("%s frame period kind is the ticket's" % rid,
              isinstance(got_frame, dict) and got_frame.get("kieu") == tk["thoi_gian"]["kieu"], got_frame)
        check("%s one selector call" % rid, len(fs.CALLS) - n0 == 1, len(fs.CALLS) - n0)
        check("%s 0 planner" % rid, not Planner.requests, Planner.requests)
        check("%s MES scan fetched with the user's token" % rid,
              ENV["fetch"] and all(c[3] == USER_TOKEN for c in ENV["fetch"]), [(c[1], c[3]) for c in ENV["fetch"]])
        check("%s calendar read with the user's token" % rid,
              all(c[2] == USER_TOKEN for c in ENV["calendar"]), ENV["calendar"])


def main():
    svc = get_oee_service()
    real_chay = D.chay

    async def spy_chay(plan):
        ENV["plans"].append(copy.deepcopy(plan))
        return await real_chay(plan)

    saved = (svc._fetch_all, svc.lich_hom_nay, D._cong_doan, D.chay, thuc_the.nap_danh_muc_may,
             thuc_the.nha_may_co_quyen, gio_vn.bay_gio, thoi_gian_ghep.khung_tu_args)
    real_now = gio_vn.bay_gio
    svc._fetch_all, svc.lich_hom_nay, D._cong_doan, D.chay = fetch, calendar_for, cong_doan, spy_chay
    thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = nap, co_quyen
    gio_vn.bay_gio = lambda now=None: ENV["now"] if now is None else real_now(now)
    if MUTATE:
        thoi_gian_ghep.khung_tu_args = lambda args: None
    ctx = appmod.context_manager
    real_save = ctx.save_message

    async def no_save(**kw):
        return None

    ctx.save_message = no_save
    try:
        run_cases(TestClient(appmod.app, raise_server_exceptions=False))
    finally:
        ctx.save_message = real_save
        (svc._fetch_all, svc.lich_hom_nay, D._cong_doan, D.chay, thuc_the.nap_danh_muc_may,
         thuc_the.nha_may_co_quyen, gio_vn.bay_gio, thoi_gian_ghep.khung_tu_args) = saved


if __name__ == "__main__":
    import logging

    logging.disable(logging.CRITICAL)
    install()
    try:
        main()
    finally:
        restore()
    print("%s — %d loi / %d ca%s" % ("DAT" if not fails else "HONG", fails, total, " (MUTATE)" if MUTATE else ""))
    sys.exit(1 if fails else 0)
