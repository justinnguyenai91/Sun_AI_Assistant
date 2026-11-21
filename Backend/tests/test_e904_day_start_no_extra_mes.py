# -*- coding: utf-8 -*-
"""E904-V2 - turns that read no MES data must not read Factory Configuration.

E904 wired every /analyze turn to read the factory day start right after
the selector ran; S2's wider scoring (E910 round) showed that turns which
never read MES data still paid that one MES call: an about_result turn
without the asker's token (test_b65_4b C4), and by the same gate every
token-less or non-data turn. V3 (GS E913) narrows that gate again: a
future-hour suggestion turn (test_e201_future_hour) does read the
configuration exactly once, because its hint closes at the factory day
start (GS E889/E910).

Through POST /analyze on the test_e163_b1_replay harness (fake selector,
fake MES / calendar / clock), with a call-through spy on
dem_serial_service.factory_day_start (the one Factory Configuration
resolver the wiring uses):
- a future-hour suggestion turn (asker token present) makes exactly 1
  call (GS E913: its hint closes at the factory day start), fetches no
  MES data besides that configuration read, and is still answered by
  the future-period hint;
- an about_result turn without the asker token makes 0 calls and is
  stopped as mes_login_required;
- a data turn without the asker token makes 0 calls, fetches nothing and
  is stopped as mes_login_required;
- a greeting (chat) turn with a token makes 0 calls;
- a real data turn (token, TMS) makes exactly 1 call and does read MES;
- a second consecutive data turn makes exactly 1 call again (the per-turn
  memo does not leak across turns), and the day-start anchor is back at
  the (6, 0) default after every turn.
Run: python3 tests/test_e904_day_start_no_extra_mes.py (from Backend).
"""
import logging
import os
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)

import _groq_keys_fallback  # noqa: E402

_groq_keys_fallback.install_if_missing()

import test_e163_b1_replay as base  # noqa: E402

from _goi_analyze import goi_analyze  # noqa: E402
from app.adapters import dem_serial_service as _dss  # noqa: E402
from app.ai import day_start  # noqa: E402

NS = base.NS
VN = timezone(timedelta(hours=7))
NOW = datetime(2026, 11, 13, 11, 58, tzinfo=VN)
TIME_FUTURE = {"kieu": "trong_ngay", "nguyen_van": "7h toi den gio", "vi_tri": "nay", "bat_dau": "gio",
               "gio_bat_dau_nguyen_van": "7h toi", "ket_thuc": "bay_gio"}
TIME_TODAY = {"kieu": "ky_lich", "nguyen_van": "h\u00f4m nay", "don_vi": "ngay", "vi_tri": "nay"}
Q_FUTURE = "san luong tms tu 7h toi den gio"
Q_DATA = "san luong tms hom nay"
Q_ABOUT = "ket qua vua roi thi sao"
Q_CHAT = "cam on nhe"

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


def ask_no_token(client, text, sid, saved=None):
    """Like base.ask (which always sends the asker token), but the context
    carries no MES token at all (the B111 no-token shape of test_b65_4b)."""
    for k in [k for k in NS["FC"].store if k.startswith("toolsel:") or k.startswith("session:")]:
        NS["FC"].store.pop(k, None)
    NS["Ctx"].saved = dict(saved or {})
    r = goi_analyze(client, "/analyze", khong_token=True,
                    json={"input": text, "context": {"locale": "vi", "session_id": sid,
                                                     "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + NS["API_KEY"]})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


def main():
    svc = base.get_oee_service()
    D, thuc_the, gio_vn = base.D, base.thuc_the, base.gio_vn
    real_chay = D.chay
    calls = []
    real_fds = _dss.factory_day_start

    async def counting_fds(svc_, routing, token=None):
        calls.append(routing)
        return await real_fds(svc_, routing, token)

    async def spy_chay(plan):
        base.ENV["plans"].append(plan)
        return await real_chay(plan)

    saved = (svc._fetch_all, svc.lich_hom_nay, D._cong_doan, D.chay, thuc_the.nap_danh_muc_may,
             thuc_the.nha_may_co_quyen, gio_vn.bay_gio, _dss.factory_day_start)
    real_now = gio_vn.bay_gio
    svc._fetch_all, svc.lich_hom_nay, D._cong_doan, D.chay = base.fetch, base.calendar_for, base.cong_doan, spy_chay
    thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = base.nap, base.co_quyen
    gio_vn.bay_gio = lambda now=None: base.ENV["now"] if now is None else real_now(now)
    _dss.factory_day_start = counting_fds
    if hasattr(_dss, "_FACTORY_DAY_START_CACHE"):
        _dss._FACTORY_DAY_START_CACHE.clear()
    ctx = base.appmod.context_manager
    real_save = ctx.save_message

    async def no_save(**kw):
        return None

    ctx.save_message = no_save
    try:
        client = base.TestClient(base.appmod.app, raise_server_exceptions=False)
        plans = {}
        base.fs.install(lambda q: plans.get(q))
        plans[Q_FUTURE] = base.ticket(TIME_FUTURE, cong_cu="san_luong", doi_tuong=[])
        plans[Q_DATA] = base.ticket(TIME_TODAY, cong_cu="san_luong", doi_tuong=[])
        plans[Q_ABOUT] = base.fs.about_result()
        plans[Q_CHAT] = base.fs.chat()

        def fresh(now=NOW):
            base.ENV["now"], base.ENV["fetch"], base.ENV["calendar"], base.ENV["plans"] = now, [], [], []
            calls.clear()

        fresh()
        code, b = base.ask(client, Q_FUTURE, None, "e904v2-future")
        txt = str(b.get("chat_text") or "")
        check("future suggestion 200 with the hour hint", code == 200 and "19:00" in txt, (code, txt[:160]))
        check("future suggestion: exactly 1 factory_day_start call", len(calls) == 1, calls)
        check("future suggestion: no MES data fetch beyond config",
              all(f[1] == "/factory-configuration/search" for f in base.ENV["fetch"]), base.ENV["fetch"])

        fresh()
        code, b = ask_no_token(client, Q_ABOUT, "e904v2-about-nt", saved=NS.get("NC_SX"))
        check("about_result no token: mes_login_required", code == 200 and b.get("error") == "mes_login_required",
              (code, b.get("error")))
        check("about_result no token: 0 factory_day_start calls", len(calls) == 0, calls)

        fresh()
        code, b = ask_no_token(client, Q_DATA, "e904v2-data-nt")
        check("data no token: mes_login_required", code == 200 and b.get("error") == "mes_login_required",
              (code, b.get("error")))
        check("data no token: 0 factory_day_start calls, no MES fetch",
              len(calls) == 0 and not base.ENV["fetch"], (calls, base.ENV["fetch"]))

        fresh()
        code, b = base.ask(client, Q_CHAT, None, "e904v2-chat")
        check("chat greeting 200: 0 factory_day_start calls", code == 200 and len(calls) == 0, (code, calls))

        fresh(datetime(2026, 11, 11, 21, 12, tzinfo=VN))
        code, b = base.ask(client, Q_DATA, None, "e904v2-data-1")
        check("data turn 200 and read MES", code == 200 and bool(base.ENV["fetch"]), (code, base.ENV["fetch"]))
        check("data turn: exactly 1 factory_day_start call", len(calls) == 1, calls)
        check("data turn: anchor reset after the turn", day_start.current_day_start() == (6, 0),
              day_start.current_day_start())

        fresh(datetime(2026, 11, 11, 21, 12, tzinfo=VN))
        code, b = base.ask(client, Q_DATA, None, "e904v2-data-2")
        check("second data turn: exactly 1 new call (no memo leak)", code == 200 and len(calls) == 1, (code, calls))
        check("second data turn: anchor reset after the turn", day_start.current_day_start() == (6, 0),
              day_start.current_day_start())
    finally:
        ctx.save_message = real_save
        (svc._fetch_all, svc.lich_hom_nay, D._cong_doan, D.chay, thuc_the.nap_danh_muc_may,
         thuc_the.nha_may_co_quyen, gio_vn.bay_gio, _dss.factory_day_start) = saved


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    base.install()
    try:
        main()
    finally:
        base.restore()
    print("Passed: %d/%d" % (total - fails, total))
    sys.exit(1 if fails else 0)
