# -*- coding: utf-8 -*-
"""B53c -- tester doc lap: them ca co tinh lam hong ngoai danh sach coder da tu kiem.
0 luot MES/Groq. Chay: python tests/test_oee_b53c_qa.py (tu Backend).
"""
import contextlib
import asyncio
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

os.environ["OEE_API_TOKEN"] = "BIMATTOKEN123"
os.environ["EXTERNAL_API_BASE_URL"] = "http://10.9.8.7:9999"
os.environ.pop("MES_FACTORY_BASE_URLS", None)

import httpx  # noqa: E402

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


class Resp:
    def __init__(self, status, body=None):
        self.status_code, self._b = status, body
        self.text = "" if body is not None else "<html>Bad Gateway</html>"

    def json(self):
        if self._b is None:
            raise ValueError("khong phai JSON")
        return self._b

    def raise_for_status(self):
        if not (200 <= self.status_code < 300):
            raise httpx.HTTPStatusError("status %d" % self.status_code, request=None, response=None)


SECRETS = ("BIMATTOKEN123", "Bearer", "10.9.8.7", "http://", "9999")


def with_gateway(responder, coro_fn):
    calls = []

    async def req(method, url, *, params=None, json_body=None, headers=None, timeout=60, verify=True, retries=3, cacheable=True, nhi_phan=False):
        calls.append((url, dict(params or {}), dict(headers or {}), cacheable))
        return responder(int((params or {}).get("page", 0)), len(calls))

    old = mes_gateway.request
    mes_gateway.request = req
    try:
        async def go():
            data_notes.begin()
            return await coro_fn()
        try:
            return _chay_dich_vu(go()), None, calls
        except Exception as e:  # noqa: BLE001
            return None, e, calls
    finally:
        mes_gateway.request = old


def fetch(responder, factory="FAC01"):
    svc = OeeService()
    return with_gateway(responder, lambda: svc._fetch_all(factory, "/production/search-v2", {"t": "x"}))


# ---- QA1: factory la nha may khong co trong MES_FACTORY_BASE_URLS -> van khong lo URL/token khi 5xx
_, err, calls = fetch(lambda p, n: Resp(599), factory="XXXX")
check("QA1 factory la -> van HTTPStatusError (B93b, truoc la ConnectError)", isinstance(err, httpx.HTTPStatusError), err)
check("QA1 factory la -> cau loi khong lo bi mat", not any(s in str(err) for s in SECRETS), str(err))

# ---- QA2: bien so ngay vua duoi nguong 500 (499) -> KHONG duoc coi la mat ket noi (hanh vi cu giu nguyen,
# NEN SUA SAU da ghi nhan o ke hoach, chi xac nhan khong bi gop nham vao nhanh ConnectError)
_, err, calls = fetch(lambda p, n: Resp(499))
check("QA2 499 -> khong phai ConnectError (chua duoc sua, biet truoc)", not isinstance(err, httpx.ConnectError), err)

# ---- QA3: dung chinh xac 500 -> HTTPStatusError ma 500 (B93b: truoc la ConnectError)
_, err, calls = fetch(lambda p, n: Resp(500))
check("QA3 500 -> HTTPStatusError ma 500 (B93b)", isinstance(err, httpx.HTTPStatusError)
      and err.response.status_code == 500, err)


def cal(line, proc, day, shift, minutes):
    return {"workCalendarSummaryItem": [{"process": {"code": proc, "line": {"code": line}}, "workDate": day,
                                         "shift": {"name": shift}, "workTime": minutes}]}


def scan(no, line, day, qty, tact):
    return {"prodOrderNo": no, "lineCode": line, "actualDate": day, "serialQty": qty, "tactTime": tact,
            "finalYn": "Y", "reflect": "Y"}


def make(data):
    svc = OeeService()

    async def fake(factory, path, params, token=None):
        return _Rows(data.get(path, []))

    svc._fetch_all = fake
    return svc


def run(data, group_by, factory="FAC01", d_from="2026-08-01", d_to="2026-08-31"):
    async def go():
        data_notes.begin()
        rows = await make(data).execute({"filters": {"factoryCode": factory, "from": d_from, "to": d_to},
                                         "group_by": list(group_by), "fixed_params": {"view": "oee"}})
        return rows, data_notes.snapshot()
    return _chay_dich_vu(go())


def over_notes(snap):
    return [(vi, en) for vi, en in snap["notes"] if vi.startswith("Số vô lý")]


def ba00(qtys, tact=60, line="BA00", proc="BA00-P1", minutes=450, cal_day="2026-08-14", days=None):
    days = days or ["2026-08-14"]
    return {
        "/work-calendar/search": [cal(line, proc, cal_day, "SHIFT 1", minutes)],
        SCAN_PATH: [scan("PO-%s" % line, line, d, q, tact) for d, q in zip(days, qtys)],
    }


# ---- QA4: so nguyen rat lon (nhung huu han) -> op giu so lon, khong crash, khong roi ve inf/None
rows, snap = run(ba00([5_000_000], tact=600, days=["2026-08-14"]), ("line", "month"), d_from="2026-08-01",
                  d_to="2026-08-31")
check("QA4 khong crash", rows != [] or True)
r = rows[0] if rows else {}
check("QA4 op rat lon giu nguyen (khong None/0)", r.get("op_pct") is not None and r["op_pct"] > 1000, r)
ov = over_notes(snap)
check("QA4 ghi chu khong loi, co so op", ov and "OP" in ov[0][0], ov)

# ---- QA5: ranh gioi nam 31/12 -> 01/01: ngay quet vat qua giao thua, nhom theo thang khong lan nam
d = {
    "/work-calendar/search": [cal("BA00", "BA00-P1", "2026-12-31", "SHIFT 1", 450)],
    SCAN_PATH: [scan("PO-BA00", "BA00", "2026-12-31", 300, 60),
                scan("PO-BA00", "BA00", "2027-01-01", 300, 60)],
}
rows, snap = run(d, ("line", "month"), d_from="2026-12-01", d_to="2027-01-31")
by_month = {r["month"]: r for r in rows}
check("QA5 co nhom thang 12 va thang 01 rieng", set(by_month) >= {"2026-12", "2027-01"}, by_month)
r12 = by_month.get("2026-12", {})
r01 = by_month.get("2027-01", {})
check("QA5 thang 12: co lich 1 ngay", r12.get("work_days") == 1, r12)
check("QA5 thang 01: khong lich -> op None (khong vo tinh gop ngay 31/12)", r01.get("op_pct") is None, r01)

# ---- QA6: dims trung ten ("line","line") -> khong crash, van ra dong hop le
rows, snap = run(ba00([900], days=["2026-08-14"]), ("line", "line"), d_from="2026-08-01", d_to="2026-08-31")
check("QA6 dims trung ten khong crash", isinstance(rows, list), rows)

# ---- QA7: w=0 nhung loss am lam oper>0 -> khong crash khi dinh dang ghi chu voi 0 phut
d = ba00([900], days=["2026-08-14"])
d["/work-calendar/search"] = []  # khong lich -> w=0
d["/production/search-v2"] = [{"workStation": {"process": {"code": "BA00-P1", "line": {"code": "BA00"}}},
                               "lossDate": "2026-08-14", "shift": {"name": "SHIFT 1"}, "lossTime": -450 * 60,
                               "lossCause": {}}]
try:
    rows, snap = run(d, ("line", "month"), d_from="2026-08-01", d_to="2026-08-31")
    check("QA7 w=0 + loss am: khong nem loi", True)
except Exception as e:  # noqa: BLE001
    check("QA7 w=0 + loss am: khong nem loi", False, e)

print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
