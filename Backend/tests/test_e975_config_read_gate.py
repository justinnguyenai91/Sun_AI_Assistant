# -*- coding: utf-8 -*-
"""E975 - the turn wiring reads Factory Configuration only when the turn
really needs a production-day anchor (GS E975/E976).

Through POST /analyze on the e163 harness (fake selector ticket, fake MES /
shift calendar / clock), with a counting fake for the service's
factory_start_hour (the one Factory Configuration read):
(a) a production/OEE data turn for "today" (TMS and DJVN) makes exactly 1
    config read for the right factory; a second turn for the same factory
    within the TTL makes 0 new reads; a night-shift plan wired directly
    also makes exactly 1 read for its factory;
(b) chat, ask-back, about_result, catalogue, a no-API tool (the test_b105 A
    pattern: a named-month figure), a top-1 answer on the old table, and
    calendar-period tools (inventory / purchasing) make 0 config reads;
(c) profile DJVN + session TMS + a "my factory" plan -> the config read
    goes to DJVN only (wired directly: the plan's resolved factory wins
    over the session factory); the end-to-end proof is
    test_m2_my_factory_ticket (DAT 0/10 on this patch);
(d) the day_start memo key uses the VN date: a fake clock at 23:59 VN and
    at 00:00 VN the next day give different keys, and a value memoized at
    23:59 is a miss at 00:00.
Run: python3 tests/test_e975_config_read_gate.py (from Backend).
"""
import logging
import os
import sys
import time
import types
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)

import _groq_keys_fallback  # noqa: E402

_groq_keys_fallback.install_if_missing()

import test_e163_b1_replay as base  # noqa: E402
from _goi_analyze import goi_analyze  # noqa: E402
from app import app as appmod  # noqa: E402
from app.adapters import dem_serial_service as _dss  # noqa: E402
from app.adapters import oee_service as _oee  # noqa: E402
from app.adapters.oee_service import get_oee_service  # noqa: E402
from app.ai import day_start, lich_ca  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import kieu_thoi_gian as _kt  # noqa: E402

NS = base.NS
VN = timezone(timedelta(hours=7))
NOW = datetime(2026, 11, 11, 21, 12, tzinfo=VN)
PROBE = datetime(2026, 11, 20, 6, 30, tzinfo=VN)
TIME_TODAY = {"kieu": "ky_lich", "nguyen_van": "h\u00f4m nay", "don_vi": "ngay", "vi_tri": "nay"}
TIME_YDAY = {"kieu": "ky_lich", "nguyen_van": "h\u00f4m qua", "don_vi": "ngay", "vi_tri": "truoc"}
TIME_MONTH = {"kieu": "ngay_ten", "nguyen_van": "th\u00e1ng 8/2026",
              "thang_nguyen_van": "th\u00e1ng 8", "nam_nguyen_van": "2026"}
TIME_UNKNOWN = {"kieu": "khong_ro", "nguyen_van": "san luong tms"}
Q_DATA = "m\u00e1y plasma 1 h\u00f4m nay c\u00f3 bao nhi\u00eau serial"
Q_ASK = "may plasma 1 co bao nhieu serial"
Q_CHAT = "cam on nhe"
Q_SL_TODAY = "s\u1ea3n l\u01b0\u1ee3ng TMS h\u00f4m nay"
Q_SL_DJVN = "s\u1ea3n l\u01b0\u1ee3ng DJVN h\u00f4m nay"
Q_SL_MONTH = "s\u1ea3n l\u01b0\u1ee3ng TMS th\u00e1ng 8/2026"

fails = 0
total = 0
CFG = {"calls": [], "beh": {}}
PROBES = []


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("OK  ", name)
    else:
        fails += 1
        print("SAI ", name, "" if info is None else "-> %s" % (info,))


async def fake_start_hour(factory, token=None):
    """The fake svc's Factory Configuration read: behaviour per routing key."""
    key = str(factory or "").strip().upper()
    CFG["calls"].append(key)
    beh = CFG["beh"].get(key, CFG["beh"].get("*", "06:00"))
    if beh == "raise":
        raise RuntimeError("config unreadable (fake)")
    return beh


def clear_memo():
    fn = getattr(day_start, "clear_cached_factory_day_starts", None)
    if callable(fn):
        fn()
    if hasattr(_dss, "_FACTORY_DAY_START_CACHE"):
        _dss._FACTORY_DAY_START_CACHE.clear()


def fresh(now=NOW):
    base.ENV["now"], base.ENV["fetch"], base.ENV["calendar"], base.ENV["plans"] = now, [], [], []
    CFG["calls"].clear()
    PROBES.clear()
    clear_memo()


class _FakeSvc:
    """Minimal service for direct _wire calls: only factory_start_hour."""

    async def factory_start_hour(self, routing, token=None):
        return await fake_start_hour(routing, token)


def wire_direct(plan, ctx_factory="TMS", req_factory="TMS"):
    """Call _wire_turn_day_start directly with a fresh fake service and a
    fresh turn memo; return (calls made, turn pair)."""
    import asyncio

    svc = _FakeSvc()
    real_get = _oee.get_oee_service
    _oee.get_oee_service = lambda: svc
    memo_tok = appmod._TURN_DAY_START_MEMO.set(None)
    req = types.SimpleNamespace(state=types.SimpleNamespace())
    try:
        clear_memo()
        CFG["calls"].clear()
        # asyncio.run copies the context: the turn memo set inside the
        # run is invisible outside it, so read the pair inside the run.
        async def _run():
            await appmod._wire_turn_day_start(
                req, plan, {"factory_code": ctx_factory}, req_factory, "token-test-b111-gia")
            return (appmod._TURN_DAY_START_MEMO.get() or {}).get("pair")
        pair = asyncio.run(_run())
        return list(CFG["calls"]), pair
    finally:
        _oee.get_oee_service = real_get
        appmod._TURN_DAY_START_MEMO.reset(memo_tok)


def _plan(kind="data", tool="san_luong", entity="production", frame=None, args=None, hai_ky=None):
    khung = {"thoi_gian": dict(frame) if frame else {}}
    if hai_ky is not None:
        khung["hai_ky"] = hai_ky
    return {"kind": kind, "tool": tool, "entity": entity, "khung": khung,
            "args": dict(args) if args else {}}


def main():
    svc = get_oee_service()
    D, thuc_the = base.D, base.thuc_the
    real_chay = D.chay

    async def spy_chay(plan):
        fac = str(((plan or {}).get("args") or {}).get("factory") or "")
        PROBES.append((fac, day_start.current_day_start(), _kt._day_start_hm(),
                       _dss._ctx_day_start_hhmm(), lich_ca.ngay_sx_cua(PROBE)))
        base.ENV["plans"].append(plan)
        return await real_chay(plan)

    saved = (svc._fetch_all, svc.lich_hom_nay, svc.factory_start_hour, D._cong_doan, D.chay,
             thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio)
    real_now = gio_vn.bay_gio
    svc._fetch_all, svc.lich_hom_nay, svc.factory_start_hour = base.fetch, base.calendar_for, fake_start_hour
    D._cong_doan, D.chay = base.cong_doan, spy_chay
    thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = base.nap, base.co_quyen
    gio_vn.bay_gio = lambda now=None: base.ENV["now"] if now is None else real_now(now)
    ctx = base.appmod.context_manager
    real_save = ctx.save_message

    async def no_save(**kw):
        return None

    ctx.save_message = no_save
    try:
        client = base.TestClient(base.appmod.app, raise_server_exceptions=False)
        plans = {}
        base.fs.install(lambda q: plans.get(q))
        plans[Q_DATA] = base.ticket(TIME_TODAY)
        plans[Q_ASK] = base.ticket(TIME_UNKNOWN, doi_tuong=[])
        plans[Q_CHAT] = base.fs.chat()
        plans[Q_SL_TODAY] = base.ticket(TIME_TODAY, cong_cu="san_luong", doi_tuong=[], nha_may="TMS")
        plans[Q_SL_DJVN] = base.ticket(TIME_TODAY, cong_cu="san_luong", doi_tuong=[], nha_may="DJVN")
        plans[Q_SL_MONTH] = base.ticket(TIME_MONTH, cong_cu="san_luong", doi_tuong=[], nha_may="TMS")
        CFG["beh"] = {"TMS": "07:00", "DJVN": "06:00", "*": "06:00"}
        # (b) ask-back and chat first: 0 config reads.
        fresh()
        code, b = base.ask(client, Q_ASK, None, "e975-ask")
        check("(b) askback missing period 200 clarify", code == 200 and (b.get("intent") or {}).get("intent") == "clarify",
              (code, b.get("intent")))
        check("(b) askback: 0 config reads", len(CFG["calls"]) == 0, CFG["calls"])
        fresh()
        code, b = base.ask(client, Q_CHAT, None, "e975-chat")
        check("(b) chat greeting 200: 0 config reads", code == 200 and len(CFG["calls"]) == 0, (code, CFG["calls"]))
        # (a) production data turn today, TMS: exactly 1 read for TMS.
        fresh()
        code, b = base.ask(client, Q_SL_TODAY, None, "e975-sl-today")
        check("(a) san luong today TMS 200", code == 200, code)
        check("(a) san luong today TMS: exactly 1 config read", len(CFG["calls"]) == 1, CFG["calls"])
        check("(a) san luong today TMS: read was for TMS", CFG["calls"] == ["TMS"], CFG["calls"])
        # (a) second turn, same factory, within TTL: 0 new reads.
        code, b = base.ask(client, Q_SL_TODAY, None, "e975-sl-today-2")
        check("(a) second turn same factory 200", code == 200, code)
        check("(a) second turn: 0 new config reads (memo, total 1)", len(CFG["calls"]) == 1, CFG["calls"])
        # (a) same question for DJVN: exactly 1 read, for DJVN.
        fresh()
        code, b = base.ask(client, Q_SL_DJVN, None, "e975-sl-djvn")
        check("(a) san luong today DJVN 200", code == 200, code)
        check("(a) san luong today DJVN: exactly 1 config read", len(CFG["calls"]) == 1, CFG["calls"])
        check("(a) san luong today DJVN: read was for DJVN", CFG["calls"] == ["DJVN"], CFG["calls"])
        # (a) dem_serial today (full path): 1 read, anchor (7, 0) seen.
        fresh()
        code, b = base.ask(client, Q_DATA, None, "e975-ds-today")
        check("(a) dem_serial today 200", code == 200, code)
        check("(a) dem_serial today: exactly 1 config read", len(CFG["calls"]) == 1, CFG["calls"])
        check("(a) dem_serial today: anchor (7, 0) seen", any(p[1] == (7, 0) for p in PROBES), PROBES)
        # (b) a named-month figure (test_b105 A pattern): 0 config reads.
        fresh()
        code, b = base.ask(client, Q_SL_MONTH, None, "e975-sl-month")
        check("(b) san luong named month 200", code == 200, code)
        check("(b) san luong named month: 0 config reads", len(CFG["calls"]) == 0, CFG["calls"])
        # (a) after the TTL the next turn reads again.
        if hasattr(day_start, "_MONOTONIC"):
            mono0 = time.monotonic()
            day_start._MONOTONIC = lambda: mono0 + 601
            try:
                n1 = len(CFG["calls"])
                code, b = base.ask(client, Q_SL_TODAY, None, "e975-sl-ttl")
                check("(a) after TTL +601s: 1 new config read", code == 200 and len(CFG["calls"]) == n1 + 1,
                      (code, CFG["calls"]))
            finally:
                day_start._MONOTONIC = time.monotonic
        else:
            check("(a) after TTL +601s: 1 new config read", False, "no injectable clock")
    finally:
        ctx.save_message = real_save
        (svc._fetch_all, svc.lich_hom_nay, svc.factory_start_hour, D._cong_doan, D.chay,
         thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio) = saved

    # (a) night shift + (c) resolved factory: direct _wire calls.
    night = _plan(tool="san_luong", entity="production",
                  frame={"kieu": "ca", "nguyen_van": "ca \u0111\u00eam h\u00f4m qua", "vi_tri": "truoc"},
                  args={"factory": "TMS", "from": "2026-11-10", "to": "2026-11-11"})
    calls, pair = wire_direct(night)
    check("(a) night shift plan: exactly 1 config read", len(calls) == 1, calls)
    check("(a) night shift plan: read was for TMS", calls == ["TMS"], calls)
    check("(a) night shift plan: turn pair set to (07:00, factory_config)", pair == ("07:00", "factory_config"), pair)
    myfac = _plan(tool="san_luong", entity="production", frame=TIME_TODAY, args={"factory": "DJVN"})
    calls, pair = wire_direct(myfac, ctx_factory="TMS", req_factory="TMS")
    check("(c) profile DJVN + session TMS: exactly 1 config read", len(calls) == 1, calls)
    check("(c) profile DJVN + session TMS: read was for DJVN only", calls == ["DJVN"], calls)

    # (b) the gate truth table: one decision, plan fields only.
    gate = appmod._plan_needs_day_start
    check("(b) gate: chat -> False", gate({"kind": "chat"}) is False)
    check("(b) gate: about_result -> False", gate({"kind": "about_result"}) is False)
    check("(b) gate: catalogue -> False",
          gate(_plan(tool="danh_muc", entity="catalogue", frame=TIME_TODAY, args={"factory": "TMS"})) is False)
    check("(b) gate: no-API named-month figure -> False",
          gate(_plan(frame=TIME_MONTH, args={"factory": "TMS", "from": "2026-08-01", "to": "2026-08-31"})) is False)
    check("(b) gate: top-1 on the old table -> False",
          gate(_plan(frame=TIME_MONTH, args={"factory": "TMS", "from": "2026-08-01", "to": "2026-08-31", "top": 1})) is False)
    check("(b) gate: inventory today (calendar day) -> False",
          gate(_plan(tool="ton_kho", entity="inventory", frame=TIME_TODAY, args={"factory": "TMS"})) is False)
    check("(b) gate: purchasing today (calendar day) -> False",
          gate(_plan(tool="hang_dang_ve", entity="inbound_delivery", frame=TIME_TODAY, args={"factory": "TMS"})) is False)
    check("(b) gate: maintenance schedule today -> False",
          gate(_plan(tool="lich_bao_tri", entity="maintenance_schedule", frame=TIME_TODAY, args={"factory": "TMS"})) is False)
    check("(a) gate: san luong today -> True",
          gate(_plan(frame=TIME_TODAY, args={"factory": "TMS"})) is True)
    check("(a) gate: san luong yesterday -> True",
          gate(_plan(frame=TIME_YDAY, args={"factory": "TMS"})) is True)
    check("(a) gate: OEE today -> True",
          gate(_plan(tool="oee", entity="oee", frame=TIME_TODAY, args={"factory": "TMS"})) is True)
    check("(a) gate: night shift frame -> True",
          gate(_plan(tool="dem_serial", entity="serial_count",
                     frame={"kieu": "ca", "vi_tri": "truoc"}, args={"factory": "TMS"})) is True)
    check("(a) gate: two-run today+yesterday -> True",
          gate(_plan(frame={}, hai_ky=[TIME_TODAY, TIME_YDAY], args={"factory": "TMS"})) is True)
    check("(b) gate: two-run named days -> False",
          gate(_plan(frame={}, hai_ky=[TIME_MONTH, TIME_MONTH], args={"factory": "TMS"})) is False)
    check("(b) gate: last week -> False",
          gate(_plan(frame={"kieu": "ky_lich", "don_vi": "tuan", "vi_tri": "truoc"}, args={"factory": "TMS"})) is False)
    check("(b) gate: counted span -> False",
          gate(_plan(frame={"kieu": "gan_day", "don_vi": "ngay", "so_nguyen_van": "3"}, args={"factory": "TMS"})) is False)

    # (d) the memo key follows the VN date, not the machine date.
    real_bay = gio_vn.bay_gio
    try:
        gio_vn.bay_gio = lambda now=None: datetime(2026, 11, 21, 23, 59, tzinfo=VN) if now is None else real_bay(now)
        check("(d) fake clock VN 23:59 -> _TODAY is 2026-11-21", day_start._TODAY() == date(2026, 11, 21), day_start._TODAY())
        # The key normalises the factory through the registry (TMS -> FAC01);
        # the date half is the part this check owns.
        check("(d) memo key at VN 23:59 is 2026-11-21",
              day_start._factory_day_start_key("TMS")[1] == "2026-11-21", day_start._factory_day_start_key("TMS"))
        svc2 = _FakeSvc()
        day_start.set_cached_factory_day_start(svc2, "TMS", ("07:00", "factory_config"))
        check("(d) memoized at VN 23:59 reads back", day_start.get_cached_factory_day_start(svc2, "TMS") == ("07:00", "factory_config"))
        gio_vn.bay_gio = lambda now=None: datetime(2026, 11, 22, 0, 0, tzinfo=VN) if now is None else real_bay(now)
        check("(d) fake clock VN 00:00 -> _TODAY is 2026-11-22", day_start._TODAY() == date(2026, 11, 22), day_start._TODAY())
        check("(d) memo key at VN 00:00 is 2026-11-22",
              day_start._factory_day_start_key("TMS")[1] == "2026-11-22", day_start._factory_day_start_key("TMS"))
        check("(d) value memoized at 23:59 is a miss at 00:00",
              day_start.get_cached_factory_day_start(svc2, "TMS") is None, day_start.get_cached_factory_day_start(svc2, "TMS"))
    finally:
        gio_vn.bay_gio = real_bay
        clear_memo()

    print("%s — %d loi / %d ca" % ("HONG" if fails else "DAT", fails, total))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    base.install()
    try:
        main()
    finally:
        base.restore()
