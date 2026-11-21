# -*- coding: utf-8 -*-
"""E904 - the turn wiring of the production-day start (app.py only).

Through POST /analyze on the e163 harness (fake selector ticket, fake
MES / shift calendar / clock): the one selector turn must anchor the
turn's day_start context from dem_serial_service.factory_day_start
(the Factory Configuration of the turn's real factory), once per turn,
and _analyze_chinh must reset it in its finally after lap_payload.

Spies: dem_serial.chay and khung_tra_loi.lap_payload record lich_ca's
reading of the anchor at their consumption point - the
current_day_start() pair and the production day of a fixed probe
moment (2026-11-20 06:30 VN: day 19/11 under a 07:00 start, day
20/11 under 06:00). Cases: config 07:00 / 06:00 (old behaviour),
cache (second turn of one factory adds 0 config reads), config error
(fallback hour, turn still answers), LOI_KHAI_BAO (surfaces, no data
turn), slow config (turn cap 5 s: default anchor, turn still 200),
strange factory (not in factory_registry: 0 config reads), two
concurrent turns TMS 07:00 / DJVN 06:00 (no cross-talk), and a direct
_analyze_chinh call after which the caller's context is back at
(6, 0) - the reset check a mutation removing the reset turns red.
Run: python tests/test_e904_day_start_wiring.py (from Backend).
"""
import asyncio
import copy
import os
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
CUT = SRC.index("logging.disable(logging.NOTSET)")
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(head)", "exec"), NS)  # noqa: S102

import _fake_selector as fs  # noqa: E402

install, restore, ask = NS["install"], NS["restore"], NS["ask"]
TestClient, appmod = NS["TestClient"], NS["appmod"]
API_KEY = NS.get("API_KEY") or "khoa-thu-b65-4"

from app.adapters import auth_plan as _auth_plan  # noqa: E402
from app.adapters import dem_serial_service as D  # noqa: E402
from app.adapters.oee_service import _Rows, get_oee_service  # noqa: E402
from app.ai import day_start, khung_tra_loi, lich_ca  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import factory_registry, scope_filters, thuc_the  # noqa: E402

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
PROBE = datetime(2026, 11, 20, 6, 30, tzinfo=VN)
NOW = datetime(2026, 11, 11, 21, 12, tzinfo=VN)
Q_TMS = "m\u00e1y plasma 1 h\u00f4m nay c\u00f3 bao nhi\u00eau serial"
Q_DJVN = "serial may plasma 1 cua nha may DJVN hom nay"


def scan(utc, prod_day):
    return {"factoryCode": "FAC01", "process": "PLASMA1", "serialQty": 1, "productionTime": utc,
            "actualDate": prod_day}


# Scan times (VN) 11/11: 05:30, 07:00, 12:00, 18:30, 19:30, 20:00, 21:30.
DATA = [scan("2026-11-10T22:30:00Z", "2026-11-10"), scan("2026-11-11T00:00:00Z", "2026-11-11"),
        scan("2026-11-11T05:00:00Z", "2026-11-11"), scan("2026-11-11T11:30:00Z", "2026-11-11"),
        scan("2026-11-11T12:30:00Z", "2026-11-11"), scan("2026-11-11T13:00:00Z", "2026-11-11"),
        scan("2026-11-11T14:30:00Z", "2026-11-11")]

ENV = {"now": NOW, "cfg": {}, "cfg_calls": [], "chay": [], "lap": []}


async def fetch(factory, path, params, token=None, *a, **k):
    out = _Rows(DATA)
    out.truncated = 0
    return out


def shift_calendar(day):
    d6 = datetime(day.year, day.month, day.day, 6, 0, tzinfo=VN)
    return {"doan": [{"bat_dau": d6, "ket_thuc": d6 + timedelta(hours=12), "ten_ca": "D001001", "line": "1"},
                     {"bat_dau": d6 + timedelta(hours=12), "ket_thuc": d6 + timedelta(hours=24),
                      "ten_ca": "D001002", "line": "1"}]}


async def calendar_for(factory, ngay, token=None, bao_loi=False):
    return shift_calendar(ngay)


async def cong_doan(fac, ma):
    return {"process_id": 77, "so_may": 1}


async def nap(fac):
    return [dict(x, factory=factory_registry.api_code(fac)) for x in DM]


async def co_quyen(fac, args=None):
    return []

async def fake_start_hour(factory, token=None):
    """The fake svc's Factory Configuration read: behaviour per routing key."""
    key = str(factory or "").strip().upper()
    ENV["cfg_calls"].append(key)
    beh = ENV["cfg"].get(key, ENV["cfg"].get("*", "06:00"))
    if beh == "raise":
        raise RuntimeError("config unreadable (fake)")
    if beh == "loi":
        raise _auth_plan.ChuaKhaiNguoiHoi()
    if beh == "sleep":
        await asyncio.sleep(30)
        return "07:00"
    return beh


def ticket(factory="TMS", span=None, objects=None, **over):
    tg = {"kieu": "ky_lich", "nguyen_van": "h\u00f4m nay", "don_vi": "ngay", "vi_tri": "nay",
          "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "", "nam_nguyen_van": "",
          "bat_dau": "", "ket_thuc": "", "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
          "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""}
    base = {"loai_cau": "du_lieu", "cong_cu": "dem_serial", "chi_so": [], "y_dinh": "",
            "nha_may": factory, "nha_may_nguyen_van": factory if span is None else span,
            "thoi_gian": tg,
            "doi_tuong": [{"loai": "may", "nguyen_van": "MAY PLASMA 1"}] if objects is None else objects,
            "pham_vi": [], "chia_theo": [], "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
            "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
            "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []}, "tham_chieu": "khong",
            "thieu": [], "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}
    base.update(over)
    return base


def _anchor_probe():
    return day_start.current_day_start(), lich_ca.ngay_sx_cua(PROBE)


def _turn(client, question, tk, sid):
    plans = {question: tk}
    fs.install(lambda q: plans.get(q))
    ENV["chay"], ENV["lap"] = [], []
    return ask(client, question, None, sid)


def run_cases(client):
    # --- A: config 07:00 anchors the whole turn ---------------------------
    D._FACTORY_DAY_START_CACHE.clear()
    ENV["cfg"] = {"TMS": "07:00", "*": "07:00"}
    n_cfg0 = len(ENV["cfg_calls"])
    code, b = _turn(client, Q_TMS, ticket(), "e904a")
    src = str((b.get("intent") or {}).get("source") or "")
    rows = (b.get("planner_result") or {}).get("data") or []
    r0 = rows[0] if rows and isinstance(rows[0], dict) else {}
    check("A 200 via dem_serial", code == 200 and src == "dem_serial", (code, src))
    check("A config read at least once", len(ENV["cfg_calls"]) - n_cfg0 >= 1, ENV["cfg_calls"])
    check("A dem_serial saw anchor (7, 0) and probe day 19/11",
          ("TMS", (7, 0), date(2026, 11, 19)) in ENV["chay"], ENV["chay"])
    check("A lap_payload still saw anchor (7, 0) (reset runs after it)",
          (7, 0) in ENV["lap"], ENV["lap"])
    check("A answer window unchanged (06:00-21:12, 5 serials)",
          r0.get("gio_tu") == "06:00" and r0.get("gio_den") == "21:12" and r0.get("so_serial") == 5, r0)
    check("A after the turn the anchor is (6, 0)", day_start.current_day_start() == (6, 0))
    # --- A2: second turn of the same factory adds 0 config reads (cache) --
    n_cfg1 = len(ENV["cfg_calls"])
    code, b = _turn(client, Q_TMS, ticket(), "e904a2")
    check("A2 second turn still 200 via dem_serial",
          code == 200 and str((b.get("intent") or {}).get("source") or "") == "dem_serial", code)
    check("A2 cache: 0 new config reads", len(ENV["cfg_calls"]) == n_cfg1,
          (n_cfg1, ENV["cfg_calls"]))
    check("A2 dem_serial still saw anchor (7, 0)",
          ("TMS", (7, 0), date(2026, 11, 19)) in ENV["chay"], ENV["chay"])
    # --- B: config 06:00 = the old behaviour, unchanged --------------------
    D._FACTORY_DAY_START_CACHE.clear()
    ENV["cfg"] = {"TMS": "06:00", "*": "06:00"}
    code, b = _turn(client, Q_TMS, ticket(), "e904b")
    rows = (b.get("planner_result") or {}).get("data") or []
    r0 = rows[0] if rows and isinstance(rows[0], dict) else {}
    check("B 200, window 06:00-21:12, 5 serials (as before)",
          code == 200 and r0.get("gio_tu") == "06:00" and r0.get("gio_den") == "21:12"
          and r0.get("so_serial") == 5, (code, r0))
    check("B dem_serial saw anchor (6, 0) and probe day 20/11",
          ("TMS", (6, 0), date(2026, 11, 20)) in ENV["chay"], ENV["chay"])
    # --- C: config raises -> fallback hour, the turn still answers ---------
    D._FACTORY_DAY_START_CACHE.clear()
    ENV["cfg"] = {"TMS": "raise", "*": "raise"}
    code, b = _turn(client, Q_TMS, ticket(), "e904c")
    fb = day_start.parse_day_start(D.default_day_start()) or (6, 0)
    check("C 200 via dem_serial despite the config error",
          code == 200 and str((b.get("intent") or {}).get("source") or "") == "dem_serial", code)
    check("C anchor is the fallback hour", any(a == fb for _f, a, _d in ENV["chay"]), ENV["chay"])
    # --- D: LOI_KHAI_BAO from the config read surfaces, no data turn -------
    D._FACTORY_DAY_START_CACHE.clear()
    ENV["cfg"] = {"TMS": "loi", "*": "loi"}
    n_cfgd = len(ENV["cfg_calls"])
    code, b = _turn(client, Q_TMS, ticket(), "e904d")
    check("D config was read", len(ENV["cfg_calls"]) > n_cfgd, ENV["cfg_calls"])
    check("D no dem_serial turn ran", ENV["chay"] == [], ENV["chay"])
    check("D answer is not a dem_serial data answer",
          str((b.get("intent") or {}).get("source") or "") != "dem_serial"
          and not (b.get("planner_result") or {}).get("data"), (code, str(b)[:160]))
    # --- E: slow config -> turn cap, default anchor, turn still answers ----
    D._FACTORY_DAY_START_CACHE.clear()
    ENV["cfg"] = {"TMS": "sleep"}
    t0 = time.monotonic()
    code, b = _turn(client, Q_TMS, ticket(), "e904e")
    elapsed = time.monotonic() - t0
    check("E slow config: turn still 200 via dem_serial",
          code == 200 and str((b.get("intent") or {}).get("source") or "") == "dem_serial",
          (code, elapsed))
    check("E turn finished within the cap + slack (< 15 s)", elapsed < 15, elapsed)
    check("E anchor stayed (6, 0)", any(a == (6, 0) for _f, a, _d in ENV["chay"]), ENV["chay"])
    # --- F: strange factory (outside factory_registry) -> 0 config reads ---
    D._FACTORY_DAY_START_CACHE.clear()
    ENV["cfg"] = {"TMS": "07:00"}
    real_isfc = scope_filters.is_factory_code
    scope_filters.is_factory_code = lambda c: str(c or "").strip().upper() == "XX99" or real_isfc(c)
    ENV["cfg"] = {"TMS": "07:00", "XX99": "07:00"}
    n_cfgf = len(ENV["cfg_calls"])
    plans_f = {Q_TMS: ticket(factory="XX99")}
    fs.install(lambda q: plans_f.get(q))
    ENV["chay"], ENV["lap"] = [], []
    try:
        code, b = ask(client, Q_TMS, None, "e904f", saved={"factory_code": "XX99"})
    finally:
        scope_filters.is_factory_code = real_isfc
    check("F strange factory: anchor was not set to its config hour",
          all(a == (6, 0) for _f, a, _d in ENV["chay"]) and bool(ENV["chay"]), ENV["chay"])
    check("F strange factory: 0 config reads", len(ENV["cfg_calls"]) == n_cfgf,
          ENV["cfg_calls"][n_cfgf:])
    # --- G: two concurrent turns, TMS 07:00 / DJVN 06:00, no cross-talk ----
    D._FACTORY_DAY_START_CACHE.clear()
    ENV["cfg"] = {"TMS": "07:00", "DJVN": "06:00"}
    plans = {Q_TMS: ticket(), Q_DJVN: ticket(factory="DJVN")}
    fs.install(lambda q: plans.get(q))
    ENV["chay"], ENV["lap"] = [], []
    out = {}

    def _one(tag, question, sid):
        c = TestClient(appmod.app, raise_server_exceptions=False)
        out[tag] = ask(c, question, None, sid)

    ths = [threading.Thread(target=_one, args=("tms", Q_TMS, "e904g1")),
           threading.Thread(target=_one, args=("djvn", Q_DJVN, "e904g2"))]
    for t in ths:
        t.start()
    for t in ths:
        t.join(120)
    check("G both turns answered 200", out.get("tms", (0,))[0] == 200 and out.get("djvn", (0,))[0] == 200,
          {k: v[0] for k, v in out.items()})
    check("G TMS turn kept its (7, 0) anchor", ("TMS", (7, 0), date(2026, 11, 19)) in ENV["chay"],
          ENV["chay"])
    check("G DJVN turn kept its (6, 0) anchor", ("DJVN", (6, 0), date(2026, 11, 20)) in ENV["chay"],
          ENV["chay"])
    check("G no cross-talk between the two anchors",
          not any(f == "TMS" and a == (6, 0) for f, a, _d in ENV["chay"])
          and not any(f == "DJVN" and a == (7, 0) for f, a, _d in ENV["chay"]), ENV["chay"])

def run_direct_reset_case():
    """H: a direct _analyze_chinh call in this very context: during the
    turn the anchor is the factory's, after it the context is (6, 0)
    again - this is the check that turns red when the reset is removed."""
    import json as _json
    from starlette.requests import Request
    D._FACTORY_DAY_START_CACHE.clear()
    ENV["cfg"] = {"TMS": "07:00", "*": "07:00"}
    plans = {Q_TMS: ticket()}
    fs.install(lambda q: plans.get(q))
    ENV["chay"], ENV["lap"] = [], []
    body = _json.dumps({"input": Q_TMS, "context": {"mesToken": "token-test-b111-gia",
                                                     "locale": "vi", "session_id": "e904h",
                                                     "factoryCode": "TMS"}}).encode("utf-8")
    sent = {"done": False}

    async def receive():
        if not sent["done"]:
            sent["done"] = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    scope = {"type": "http", "method": "POST", "path": "/analyze", "scheme": "http",
             "server": ("test", 80), "client": ("test", 1), "query_string": b"",
             "headers": [(b"authorization", ("Bearer " + API_KEY).encode()),
                         (b"content-type", b"application/json")],
             "state": {}, "app": appmod.app}

    async def _go():
        req = Request(scope, receive)
        resp = await appmod._analyze_chinh(req, "Bearer " + API_KEY)
        return resp.status_code, day_start.current_day_start()

    status, after = asyncio.run(_go())
    check("H direct turn 200", status == 200, status)
    check("H during the turn dem_serial saw anchor (7, 0)",
          ("TMS", (7, 0), date(2026, 11, 19)) in ENV["chay"], ENV["chay"])
    check("H after the turn the caller's anchor is reset to (6, 0)", after == (6, 0), after)


def main():
    svc = get_oee_service()
    real_chay = D.chay
    real_lap = khung_tra_loi.lap_payload

    async def spy_chay(plan):
        fac = str(((plan or {}).get("args") or {}).get("factory") or "")
        anchor, probe_day = _anchor_probe()
        ENV["chay"].append((fac, anchor, probe_day))
        return await real_chay(plan)

    def spy_lap(payload):
        ENV["lap"].append(day_start.current_day_start())
        return real_lap(payload)

    saved = (svc._fetch_all, svc.lich_hom_nay, svc.factory_start_hour, D._cong_doan, D.chay,
             thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio,
             khung_tra_loi.lap_payload)
    real_now = gio_vn.bay_gio
    svc._fetch_all, svc.lich_hom_nay, svc.factory_start_hour = fetch, calendar_for, fake_start_hour
    D._cong_doan, D.chay = cong_doan, spy_chay
    thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = nap, co_quyen
    gio_vn.bay_gio = lambda now=None: ENV["now"] if now is None else real_now(now)
    khung_tra_loi.lap_payload = spy_lap
    ctx = appmod.context_manager
    real_save = ctx.save_message

    async def no_save(**kw):
        return None

    ctx.save_message = no_save
    try:
        run_cases(TestClient(appmod.app, raise_server_exceptions=False))
        run_direct_reset_case()
    finally:
        ctx.save_message = real_save
        (svc._fetch_all, svc.lich_hom_nay, svc.factory_start_hour, D._cong_doan, D.chay,
         thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen, gio_vn.bay_gio,
         khung_tra_loi.lap_payload) = saved


if __name__ == "__main__":
    import logging

    logging.disable(logging.CRITICAL)
    install()
    try:
        main()
    finally:
        restore()
    print("Passed: %d/%d" % (total - fails, total))
    sys.exit(1 if fails else 0)
