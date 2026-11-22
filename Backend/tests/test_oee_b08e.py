# -*- coding: utf-8 -*-
"""B08e1 — OEE: dong ca khong lap san luong ca line; _fetch_all chiu body la; khong luot quet khong ra 0% gia;
ghep OEE vao bang san luong loi MES thi co ghi chu.

0 luot MES / Groq: _fetch_all va mes_gateway.request deu bi thay. Chay: python tests/test_oee_b08e.py (tu Backend).
"""
import contextlib
import asyncio
import io
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, mes_gateway  # noqa: E402
from app.adapters.oee_service import OeeService, SCAN_PATH, _Rows  # noqa: E402

fails = 0


# BAI 54 v3 — ly do khai o file nay: run()/cac ca goi thang OeeService.execute, plan khong token
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + ly_do) if f else contextlib.nullcontext()


def _chay_dich_vu(coro):
    """asyncio.run trong khai dich vu (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _dich_vu(os.path.basename(__file__) + ": goi thang adapter"):
        return asyncio.run(coro)


def check(name, cond, got=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def cal(line, proc, day, shift, minutes):
    return {"workCalendarSummaryItem": [{"process": {"code": proc, "line": {"code": line}}, "workDate": day,
                                         "shift": {"name": shift}, "workTime": minutes}]}


def scan(no, line, day, qty, tact):
    return {"prodOrderNo": no, "lineCode": line, "actualDate": day, "serialQty": qty, "tactTime": tact,
            "finalYn": "Y", "reflect": "Y"}


def make(data, scan_cut=0):
    """OeeService voi _fetch_all gia (giong test_oee_scan_date)."""
    svc = OeeService()

    async def fake(factory, path, params, token=None):
        rows = _Rows(data.get(path, []))
        if path == SCAN_PATH:
            rows.truncated = scan_cut
        return rows

    svc._fetch_all = fake
    return svc


def run(svc, group_by):
    async def go():
        data_notes.begin()
        rows = await svc.execute({"filters": {"factoryCode": "FAC01", "from": "2026-09-02", "to": "2026-09-02"},
                                  "group_by": list(group_by), "fixed_params": {"view": "oee"}})
        return rows, data_notes.snapshot()
    return _chay_dich_vu(go())


CAL = [cal("L1", "P1", "2026-09-02", "SHIFT 1", 600), cal("L1", "P1", "2026-09-02", "SHIFT 2", 480)]
LOSS = [{"workStation": {"process": {"code": "P1", "line": {"code": "L1"}}}, "lossDate": "2026-09-02",
         "shift": {"name": "SHIFT 2"}, "lossTime": 48 * 60, "lossCause": {}}]
DATA = {
    "/work-calendar/search": CAL,
    "/production/search-v2": LOSS,
    "/productionOrder/search": [{"prodOrderNo": "PO1", "line": {"code": "L1"}, "planDate": "2026-09-02",
                                 "planQty": 100, "tactTime": 60}],
    "/process-defect/search-v2": [{"processDefect": {"workStation": {"process": {"line": {"code": "L1"}}},
                                                     "defectDate": "2026-09-02", "defectQty": 3}}],
    SCAN_PATH: [scan("PO1", "L1", "2026-09-02", 50, 60)],
}

# (1) Line + ca: khong dong ca nao mang san luong / ke hoach / loi cua ca line
rows, snap = run(make(DATA), ("line", "shift"))
check("line+ca: 2 dong ca", len(rows) == 2, rows)
for r in rows:
    for f in ("actual_qty", "plan_qty", "defect_count", "ideal_minutes"):
        check("line+ca %s: %s None" % (r.get("shift"), f), r.get(f) is None, r.get(f))
    check("line+ca %s: OA van tinh" % r.get("shift"), r.get("oa_pct") is not None, r)
sh = {r.get("shift"): r for r in rows}
check("OA ca 2 = (480-48)/480", sh.get("SHIFT 2", {}).get("oa_pct") == 90.0, sh.get("SHIFT 2"))
check("OA ca 1 = 100", sh.get("SHIFT 1", {}).get("oa_pct") == 100.0, sh.get("SHIFT 1"))
check("line+ca: ghi chu vi", any("không tách theo ca" in vi for vi, _ in snap["notes"]), snap["notes"])
check("line+ca: ghi chu en", any("shift" in en.lower() for _, en in snap["notes"]), snap["notes"])
# Khong co ca: van co so (khong lam hong duong thuong)
rows, snap = run(make(DATA), ("line",))
check("theo line: san luong 50", rows and rows[0]["actual_qty"] == 50, rows)
check("theo line: ke hoach 100, loi 3", rows and rows[0]["plan_qty"] == 100 and rows[0]["defect_count"] == 3, rows)
check("theo line: khong ghi chu ca", not any("theo ca" in vi for vi, _ in snap["notes"]), snap["notes"])


# (2) _fetch_all chiu body la
class Resp:
    def __init__(self, body):
        self.status_code, self._b, self.text = 200, body, ""

    def json(self):
        return self._b

    def raise_for_status(self):
        pass


class Grab(logging.Handler):
    def __init__(self):
        super().__init__()
        self.msgs = []

    def emit(self, record):
        self.msgs.append((record.levelno, record.getMessage()))


def fetch(body, tag):
    async def req(method, url, *, params=None, json_body=None, headers=None, timeout=60, verify=True, retries=3, cacheable=True, nhi_phan=False):
        return Resp(body)

    old = mes_gateway.request
    mes_gateway.request = req
    grab = Grab()
    lg = logging.getLogger("app.adapters.oee_service")
    lg.addHandler(grab)
    try:
        async def go():
            data_notes.begin()
            return await OeeService()._fetch_all("FAC01", "/production/search-v2", {"t": tag})
        try:
            return _chay_dich_vu(go()), None, grab.msgs
        except Exception as e:  # noqa: BLE001 — test can thay loai loi
            return None, e, grab.msgs
    finally:
        lg.removeHandler(grab)
        mes_gateway.request = old


items, err, _ = fetch({"data": None}, "a")
check("data null -> 0 dong, khong loi", err is None and items is not None and len(items) == 0, (items, err))
items, err, logs = fetch({"status": "OK", "message": "x"}, "b")
check("dict khong data/content -> 0 dong", err is None and items is not None and len(items) == 0, (items, err))
check("dict khong data/content -> warning", any(lv >= logging.WARNING for lv, _ in logs), logs)
items, err, _ = fetch({"data": [{"a": 1}, None, "x", 3, {"b": 2}]}, "c")
check("list: bo phan tu khong phai dict", err is None and items == [{"a": 1}, {"b": 2}], (items, err))
items, err, _ = fetch({"data": {"content": [{"a": 1}, None], "totalPages": 1}}, "d")
check("content: bo phan tu khong phai dict", err is None and items == [{"a": 1}], (items, err))
# Vong 3: bo nhanh ban ghi don — data la dict khong co content dang list -> 0 dong + warning
items, err, logs = fetch({"data": {"code": "E1"}}, "e")
check("data dict khong content -> 0 dong", err is None and items is not None and len(items) == 0, (items, err))
check("data dict khong content -> warning", any(lv >= logging.WARNING for lv, _ in logs), logs)
items, err, _ = fetch([{"a": 1}, None], "f")
check("body la list tron -> bo None", err is None and items == [{"a": 1}], (items, err))

# (3) Khong luot quet, khong cat, co gio lam -> OP/OEE None + ghi chu "co the"
d3 = {k: v for k, v in DATA.items() if k != SCAN_PATH}
rows, snap = run(make(d3), ("line",))
check("khong quet: OP None (khong 0% gia)", rows and rows[0]["op_pct"] is None, rows)
check("khong quet: OEE None", rows and rows[0]["oee_pct"] is None, rows)
check("khong quet: OA van co", rows and rows[0]["oa_pct"] is not None, rows)
nv = [vi for vi, _ in snap["notes"]]
check("khong quet: ghi chu", any("không đọc được sản lượng" in n and "PP01010101" in n for n in nv), nv)
check("khong quet: khong khang dinh chac", any("có thể" in n for n in nv if "sản lượng" in n), nv)
check("khong quet: ghi chu en", any("PP01010101" in en for _, en in snap["notes"]), snap["notes"])
# Bi cat -> da co ghi chu cat, khong them ghi chu quyen
rows, snap = run(make(d3, scan_cut=1), ("line",))
check("cat: khong ghi chu quyen", not any("PP01010101" in vi for vi, _ in snap["notes"]), snap["notes"])
# Khong co gio lam -> khong ghi chu
rows, snap = run(make({}), ("line",))
check("khong lich: khong ghi chu quyen", not any("PP01010101" in vi for vi, _ in snap["notes"]), snap["notes"])
# Co luot quet -> khong ghi chu
rows, snap = run(make(DATA), ("line",))
check("co quet: khong ghi chu quyen", not any("PP01010101" in vi for vi, _ in snap["notes"]), snap["notes"])


# (4) Ghep OEE vao bang san luong: MES loi -> ghi chu, khong lo chi tiet tho
def attach(exc):
    from app.planner import planner as pl
    import app.adapters.oee_service as osv

    class Svc:
        async def execute(self, plan):
            raise exc

    old_get = osv.get_oee_service
    osv.get_oee_service = lambda: Svc()
    try:
        async def go():
            data_notes.begin()
            resp = {"data": [{"lineCode": "L1", "actual": 5}]}
            plan = {"entity": "production", "filters": {"factoryCode": "FAC01", "from": "2026-09-01",
                                                        "to": "2026-09-03"}, "raw_query": "san luong theo line"}
            out = await pl.Planner._attach_real_oee(None, resp, plan)
            return out, data_notes.snapshot()
        return _chay_dich_vu(go())
    finally:
        osv.get_oee_service = old_get


out, snap = attach(RuntimeError("http://10.0.0.1/api token=BIMAT"))
check("loi MES: bang giu nguyen", out["data"] == [{"lineCode": "L1", "actual": 5}], out)
check("loi MES: ghi chu vi", any("Không ghép được OEE" in vi for vi, _ in snap["notes"]), snap["notes"])
check("loi MES: ghi chu en", any("OEE" in en for _, en in snap["notes"]), snap["notes"])
check("loi MES: khong lo chi tiet", not any("BIMAT" in vi or "BIMAT" in en or "10.0.0.1" in vi
                                            for vi, en in snap["notes"]), snap["notes"])

print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
