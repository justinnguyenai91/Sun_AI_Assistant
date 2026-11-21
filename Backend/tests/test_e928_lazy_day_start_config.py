# -*- coding: utf-8 -*-
"""E928 - Factory Configuration is read lazily, once per (factory, workday), TTL 10 minutes.

Through POST /analyze on the e163 harness (fake selector ticket, fake MES /
shift calendar / clock), with a counting fake for the service's
factory_start_hour (the one Factory Configuration read):
- a data turn whose plan has no period asks back with 0 config reads;
- a greeting (chat) turn makes 0 config reads;
- a real data turn makes exactly 1 config read, and the readers on the
data path (kieu_thoi_gian._day_start_hm and dem_serial._ctx_day_start_hhmm,
probed inside dem_serial.chay) see the configured (7, 0);
- a second data turn of the same factory on the same day makes 0 new reads
(the shared memo), and still sees (7, 0);
- after the TTL (+601 s on an injected clock) the next data turn reads again;
- one TMS turn plus one DJVN turn make 2 reads, with anchors (7, 0)/(6, 0);
- a config error keeps the (6, 0) anchor and the next turn re-reads (the
error is never cached);
- a future-hour suggestion turn still reads exactly once (GS E913: its hint
closes at the factory day start);
- a data turn without the asker token makes 0 reads;
- two concurrent factory_day_start calls for one factory on one day make
at most 2 reads and both return the configured value.
Run: python3 tests/test_e928_lazy_day_start_config.py (from Backend).
"""
import asyncio
import logging
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)

import _groq_keys_fallback  # noqa: E402

_groq_keys_fallback.install_if_missing()

import test_e163_b1_replay as base  # noqa: E402
from _goi_analyze import goi_analyze  # noqa: E402
from app.adapters import dem_serial_service as _dss  # noqa: E402
from app.adapters.oee_service import get_oee_service  # noqa: E402
from app.ai import day_start, lich_ca  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import kieu_thoi_gian as _kt  # noqa: E402

NS = base.NS
VN = timezone(timedelta(hours=7))
NOW = datetime(2026, 11, 11, 21, 12, tzinfo=VN)
NOW_FUTURE = datetime(2026, 11, 13, 11, 58, tzinfo=VN)
PROBE = datetime(2026, 11, 20, 6, 30, tzinfo=VN)
TIME_FUTURE = {"kieu": "trong_ngay", "nguyen_van": "7h toi den gio", "vi_tri": "nay", "bat_dau": "gio",
               "gio_bat_dau_nguyen_van": "7h toi", "ket_thuc": "bay_gio"}
TIME_TODAY = {"kieu": "ky_lich", "nguyen_van": "h\u00f4m nay", "don_vi": "ngay", "vi_tri": "nay"}
TIME_UNKNOWN = {"kieu": "khong_ro", "nguyen_van": "san luong tms"}
Q_FUTURE = "san luong tms tu 7h toi den gio"
Q_DATA = "m\u00e1y plasma 1 h\u00f4m nay c\u00f3 bao nhi\u00eau serial"
Q_ASK = "may plasma 1 co bao nhieu serial"
Q_CHAT = "cam on nhe"
Q_DJVN = "serial may plasma 1 cua nha may DJVN hom nay"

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


def ask_factory(client, text, sid, factory, saved=None):
    """Like base.ask, but the request carries the given factoryCode."""
    for k in [k for k in NS["FC"].store if k.startswith("toolsel:") or k.startswith("session:")]:
        NS["FC"].store.pop(k, None)
    NS["Ctx"].saved = dict(saved or {})
    r = goi_analyze(client, "/analyze",
                    json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": "vi",
                                                     "session_id": sid, "factoryCode": factory}},
                    headers={"Authorization": "Bearer " + NS["API_KEY"]})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


def ask_no_token(client, text, sid, saved=None):
    """Like base.ask, but the context carries no MES token at all."""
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
        plans[Q_FUTURE] = base.ticket(TIME_FUTURE, cong_cu="san_luong", doi_tuong=[])
        plans[Q_DATA] = base.ticket(TIME_TODAY)
        plans[Q_ASK] = base.ticket(TIME_UNKNOWN, doi_tuong=[])
        plans[Q_CHAT] = base.fs.chat()
        plans[Q_DJVN] = base.ticket(TIME_TODAY, doi_tuong=[{"loai": "may", "nguyen_van": "MAY PLASMA 1"}], nha_may="DJVN")
        CFG["beh"] = {"TMS": "07:00", "*": "07:00"}
        fresh()
        code, b = base.ask(client, Q_ASK, None, "e928-ask")
        check("askback missing period 200 clarify", code == 200 and (b.get("intent") or {}).get("intent") == "clarify",
              (code, b.get("intent"), str(b.get("chat_text"))[:120]))
        check("askback missing period: 0 config reads", len(CFG["calls"]) == 0, CFG["calls"])
        fresh()
        code, b = base.ask(client, Q_CHAT, None, "e928-chat")
        check("chat greeting 200: 0 config reads", code == 200 and len(CFG["calls"]) == 0, (code, CFG["calls"]))
        fresh()
        code, b = base.ask(client, Q_DATA, None, "e928-data-1")
        check("data turn 200 via dem_serial", code == 200 and str((b.get("intent") or {}).get("source") or "") == "dem_serial",
              (code, b.get("intent")))
        check("data turn: exactly 1 config read", len(CFG["calls"]) == 1, CFG["calls"])
        check("data turn: dem_serial saw anchor (7, 0)", any(p[1] == (7, 0) for p in PROBES), PROBES)
        check("data turn: kieu_thoi_gian reader saw (7, 0)", any(p[2] == (7, 0) for p in PROBES), PROBES)
        check("data turn: dem_serial ctx reader saw 07:00", any(p[3] == "07:00" for p in PROBES), PROBES)
        check("data turn: probe production day 19/11 under 07:00", any(p[4] == date(2026, 11, 19) for p in PROBES), PROBES)
        check("data turn: anchor reset after the turn", day_start.current_day_start() == (6, 0),
              day_start.current_day_start())
        code, b = base.ask(client, Q_DATA, None, "e928-data-2")
        check("second data turn 200", code == 200, code)
        check("second data turn: 0 new config reads (memo, total 1)", len(CFG["calls"]) == 1, CFG["calls"])
        check("second data turn: dem_serial still saw (7, 0)", any(p[1] == (7, 0) for p in PROBES), PROBES)

        if hasattr(day_start, "_MONOTONIC"):
            mono0 = time.monotonic()
            day_start._MONOTONIC = lambda: mono0 + 601
            try:
                n1 = len(CFG["calls"])
                code, b = base.ask(client, Q_DATA, None, "e928-data-3")
                check("after TTL +601s: 1 new config read", code == 200 and len(CFG["calls"]) == n1 + 1,
                      (code, CFG["calls"]))
            finally:
                day_start._MONOTONIC = time.monotonic
        else:
            check("after TTL +601s: 1 new config read", False, "no injectable clock (base has no TTL memo)")
        fresh()
        CFG["beh"] = {"TMS": "07:00", "DJVN": "06:00", "*": "06:00"}
        code, b = base.ask(client, Q_DATA, None, "e928-tms")
        code2, b2 = ask_factory(client, Q_DJVN, "e928-djvn", "DJVN")
        check("TMS+DJVN turns 200", code == 200 and code2 == 200, (code, code2))
        check("TMS+DJVN: 2 config reads", len(CFG["calls"]) == 2, CFG["calls"])
        check("TMS+DJVN: anchors (7, 0) and (6, 0) seen",
              (7, 0) in [p[1] for p in PROBES] and (6, 0) in [p[1] for p in PROBES], PROBES)
        fresh()
        CFG["beh"] = {"TMS": "raise", "*": "raise"}
        code, b = base.ask(client, Q_DATA, None, "e928-err-1")
        check("config error: turn still 200", code == 200, code)
        check("config error: anchor (6, 0) during chay", any(p[1] == (6, 0) for p in PROBES), PROBES)
        n2 = len(CFG["calls"])
        code, b = base.ask(client, Q_DATA, None, "e928-err-2")
        check("config error: next turn re-reads (error not cached)", len(CFG["calls"]) == n2 + 1, CFG["calls"])
        fresh(NOW_FUTURE)
        CFG["beh"] = {"TMS": "07:00", "*": "07:00"}
        code, b = base.ask(client, Q_FUTURE, None, "e928-future")
        txt = str(b.get("chat_text") or "")
        check("future suggestion 200 with the hour hint", code == 200 and "19:00" in txt, (code, txt[:160]))
        check("future suggestion: exactly 1 config read", len(CFG["calls"]) == 1, CFG["calls"])
        fresh()
        code, b = ask_no_token(client, Q_DATA, "e928-data-nt")
        check("data no token: mes_login_required", code == 200 and b.get("error") == "mes_login_required",
              (code, b.get("error")))
        check("data no token: 0 config reads", len(CFG["calls"]) == 0, CFG["calls"])

        class _SlowSvc:
            async def factory_start_hour(self, routing, token=None):
                CFG["calls"].append(str(routing or "").strip().upper())
                await asyncio.sleep(0.05)
                return "07:00"

        async def _conc():
            clear_memo()
            n3 = len(CFG["calls"])
            res = await asyncio.gather(_dss.factory_day_start(_SlowSvc(), "TMS", "token-test-b111-gia"),
                                         _dss.factory_day_start(_SlowSvc(), "TMS", "token-test-b111-gia"))
            return res, len(CFG["calls"]) - n3

        res, nconc = asyncio.run(_conc())
        check("concurrent same factory same day: both (07:00, factory_config)",
              res == [("07:00", "factory_config"), ("07:00", "factory_config")], res)
        check("concurrent same factory same day: <=2 config reads", nconc <= 2, nconc)
    finally:
        ctx.save_message = real_save
        (svc._fetch_all, svc.lich_hom_nay, svc.factory_start_hour, D._cong_doan, D.chay,
         thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio) = saved


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    base.install()
    try:
        main()
    finally:
        base.restore()
    print("Passed: %d/%d" % (total - fails, total))
    sys.exit(1 if fails else 0)

