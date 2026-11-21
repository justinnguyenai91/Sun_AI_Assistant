# -*- coding: utf-8 -*-
"""E948 - the machine ask-back gate decides BEFORE the lazy grid read (F1b/E939).

Through POST /analyze on the e163 harness (fake selector ticket, fake MES /
shift calendar / clock), with a counting fake for the service's
factory_start_hour (the one Factory Configuration read):

- (a) a dem_serial ticket with a period but no machine cluster asks back
  hoi_may with 0 config reads, and the ask-back text is byte-identical to
  the service's own HoiLai('hoi_may') rendering;
- (b) a ticket with a machine cluster and a period makes exactly 1 config
  read and the same data calls as base;
- (c) a ticket with no period makes 0 config reads (as F1b);
- (d) a ticket whose machine cluster the KG / catalogue cannot resolve to
  any candidate keeps the original behaviour: the grid read still happens
  (1 config read) and the same ask-back / not-found text comes back.

The gate reads only the ticket frame (khung.doi_tuong), never the question
text, and never calls MES / KG. Run: python3 tests/test_e948_machine_gate_before_grid.py (from Backend).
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
from app.adapters import dem_serial_service as _dss  # noqa: E402
from app.adapters.oee_service import get_oee_service  # noqa: E402
from app.ai import day_start, lich_ca  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import kieu_thoi_gian as _kt  # noqa: E402

VN = timezone(timedelta(hours=7))
NOW = datetime(2026, 11, 11, 21, 12, tzinfo=VN)
TIME_TODAY = {"kieu": "ky_lich", "nguyen_van": "h\u00f4m nay", "don_vi": "ngay", "vi_tri": "nay"}
TIME_UNKNOWN = {"kieu": "khong_ro", "nguyen_van": "san luong tms"}
Q_NOMACHINE = "serial hom nay co bao nhieu"
Q_MACHINE = "m\u00e1y plasma 1 h\u00f4m nay c\u00f3 bao nhi\u00eau serial"
Q_NOPERIOD = "may plasma 1 co bao nhieu serial"
Q_NOCAND = "may xyz 9 hom nay co bao nhieu serial"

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


def main():
    svc = get_oee_service()
    D, thuc_the = base.D, base.thuc_the
    real_chay = D.chay

    async def spy_chay(plan):
        fac = str(((plan or {}).get("args") or {}).get("factory") or "")
        PROBES.append((fac, day_start.current_day_start(), _kt._day_start_hm(),
                       _dss._ctx_day_start_hhmm(), lich_ca.ngay_sx_cua(datetime(2026, 11, 20, 6, 30, tzinfo=VN))))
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
        plans[Q_NOMACHINE] = base.ticket(TIME_TODAY, doi_tuong=[])
        plans[Q_MACHINE] = base.ticket(TIME_TODAY)
        plans[Q_NOPERIOD] = base.ticket(TIME_UNKNOWN, doi_tuong=[])
        plans[Q_NOCAND] = base.ticket(TIME_TODAY,
                                      doi_tuong=[{"loai": "may", "nguyen_van": "MAY XYZ 9"}])
        CFG["beh"] = {"TMS": "07:00", "*": "07:00"}

        # (a) Period, no machine cluster: no config read, hoi_may byte-identical.
        fresh()
        code, b = base.ask(client, Q_NOMACHINE, None, "e948-nomachine")
        txt_a = str(b.get("chat_text") or "")
        print("hoi_may text:", repr(txt_a))
        check("(a) no machine: HTTP 200 clarify", code == 200 and (b.get("intent") or {}).get("intent") == "clarify",
              (code, b.get("intent"), txt_a[:160]))
        check("(a) no machine: 0 config reads", len(CFG["calls"]) == 0, CFG["calls"])
        check("(a) no machine: ask-back byte-identical to HoiLai('hoi_may')",
              txt_a == _dss.HoiLai("hoi_may").text("vi"), repr(txt_a))
        check("(a) no machine: 0 data calls", len(base.ENV["fetch"]) == 0, base.ENV["fetch"])

        # (b) Machine + period: exactly 1 config read, same data calls as base.
        fresh()
        code, b = base.ask(client, Q_MACHINE, None, "e948-machine")
        print("(b) data fetch calls:", base.ENV["fetch"])
        check("(b) machine+period: HTTP 200 via dem_serial",
              code == 200 and str((b.get("intent") or {}).get("source") or "") == "dem_serial",
              (code, b.get("intent")))
        check("(b) machine+period: exactly 1 config read", len(CFG["calls"]) == 1, CFG["calls"])
        check("(b) machine+period: 1 data call", len(base.ENV["fetch"]) == 1, base.ENV["fetch"])
        check("(b) machine+period: dem_serial saw anchor (7, 0)", any(p[1] == (7, 0) for p in PROBES), PROBES)
        # (c) No period: 0 config reads.
        fresh()
        code, b = base.ask(client, Q_NOPERIOD, None, "e948-noperiod")
        check("(c) no period: HTTP 200 clarify", code == 200 and (b.get("intent") or {}).get("intent") == "clarify",
              (code, b.get("intent")))
        check("(c) no period: 0 config reads", len(CFG["calls"]) == 0, CFG["calls"])

        # (d) Machine cluster present but no candidate: original behaviour,
        # after the grid read (1 config read, same text as base).
        fresh()
        code, b = base.ask(client, Q_NOCAND, None, "e948-nocand")
        txt_d = str(b.get("chat_text") or "")
        print("(d) no-candidate text:", repr(txt_d), "intent:", b.get("intent"), "fetch:", base.ENV["fetch"])
        check("(d) no candidate: HTTP 200", code == 200, (code, b.get("error")))
        check("(d) no candidate: 1 config read (grid still happens)", len(CFG["calls"]) == 1, CFG["calls"])
        check("(d) no candidate: ask-back, not a data answer",
              (b.get("intent") or {}).get("intent") in ("clarify", "chat"), b.get("intent"))
        check("(d) no candidate: text unchanged from base",
              txt_d == 'Ph\u1ea7n t\u1eed n\u00e0y ch\u01b0a c\u00f3 trong danh m\u1ee5c t\u1edbi t\u1ed1i qua.\nM\u00ecnh kh\u00f4ng th\u1ea5y tr\u1ea1m/m\u00e1y "may xyz 9" \u1edf TMS. C\u00e1c tr\u1ea1m c\u00f3 th\u1eadt \u0111\u1ec3 b\u1ea1n ch\u1ecdn:\n\u2022 MAY PLASMA 1 \u2014 1: TMS-050-0001', repr(txt_d))

        # The shared pure gate, on probe plans (no HTTP, no token, no text).
        check("gate: no cluster -> True",
              _dss.needs_machine_question({"khung": {"doi_tuong": []}}) is True)
        check("gate: blank cluster only -> True",
              _dss.needs_machine_question({"khung": {"doi_tuong": [{"nguyen_van": "  "}]}}) is True)
        check("gate: one cluster -> False",
              _dss.needs_machine_question({"khung": {"doi_tuong": [{"nguyen_van": "MAY PLASMA 1"}]}}) is False)
        check("gate: no frame at all -> True",
              _dss.needs_machine_question({}) is True)
        check("gate: bare phrase list -> False",
              _dss.needs_machine_question(["MAY PLASMA 1"]) is False)
        check("gate: empty phrase list -> True",
              _dss.needs_machine_question([]) is True)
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


