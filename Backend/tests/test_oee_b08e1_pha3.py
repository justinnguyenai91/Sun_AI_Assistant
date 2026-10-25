# -*- coding: utf-8 -*-
"""B08e1 vong 3 — ca pha cua tester (0 luot MES / Groq). Chay: python tests/test_oee_b08e1_pha3.py (tu Backend).

Vong 3 bo nhanh "ban ghi don trong data". Kiem: (a) loi vong 2 (vo trang khong content -> OP 0% gia)
het ca o muc _load/execute chu khong chi _fetch_all; (b) cac dang body moi chua co o pha/pha2;
(c) cac dang that da ghi trong eval/snapshots (list tron, trang content) van doc du.
"""
import contextlib
import asyncio
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, mes_gateway  # noqa: E402
from app.adapters.oee_service import OeeService, SCAN_PATH, _Rows  # noqa: E402

fails = 0
ncase = 0


# BAI 54 v3 — ly do khai o file nay: goi thang OeeService()._fetch_all / execute, plan khong token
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
    global fails, ncase
    ncase += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


class Resp:
    status_code = 200
    text = ""

    def __init__(self, b):
        self._b = b

    def json(self):
        return self._b

    def raise_for_status(self):
        pass


def fetch(pages, tag, path="/production/search-v2", env=None):
    calls = []

    async def req(method, url, params=None, headers=None, timeout=None):
        p = int((params or {}).get("page", 0))
        calls.append(p)
        return Resp(pages[p] if p < len(pages) else pages[-1])

    old = mes_gateway.request
    saved = {k: os.environ.get(k) for k in (env or {})}
    os.environ.update(env or {})
    mes_gateway.request = req
    try:
        async def go():
            data_notes.begin()
            r = await OeeService()._fetch_all("FAC01", path, {"t": tag})
            return r, data_notes.snapshot()
        try:
            r, snap = _chay_dich_vu(go())
            return list(r), calls, None, getattr(r, "truncated", None), snap
        except Exception as e:  # noqa: BLE001
            return None, calls, e, None, None
    finally:
        mes_gateway.request = old
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def page(content, tp):
    return {"data": {"content": content, "totalPages": tp}}


def cal(line, proc, day, shift, minutes):
    return {"workCalendarSummaryItem": [{"process": {"code": proc, "line": {"code": line}}, "workDate": day,
                                         "shift": {"name": shift}, "workTime": minutes}]}


def scan(no, line, day, qty, tact):
    return {"prodOrderNo": no, "lineCode": line, "actualDate": day, "serialQty": qty, "tactTime": tact,
            "finalYn": "Y", "reflect": "Y"}


# ---- A. Loi vong 2 qua duong that _fetch_all -> execute: vo trang khong content khong duoc thanh 1 luot quet
def run_scan_body(body, tag, extra=None):
    svc = OeeService()
    real = svc._fetch_all
    base = {"/work-calendar/search": [cal("L1", "P1", "2026-12-31", "SHIFT 1", 600)]}
    base.update(extra or {})

    async def mixed(factory, path, params, token=None):
        if path == SCAN_PATH:
            async def req(method, url, params=None, headers=None, timeout=None):
                return Resp(body)
            old = mes_gateway.request
            mes_gateway.request = req
            try:
                return await real(factory, path, dict(params or {}, t=tag), token)
            finally:
                mes_gateway.request = old
        return _Rows(base.get(path, []))

    svc._fetch_all = mixed

    async def go():
        data_notes.begin()
        out = await svc.execute({"filters": {"factoryCode": "FAC01", "from": "2026-12-31", "to": "2026-12-31"},
                                 "group_by": ["line"], "fixed_params": {"view": "oee"}})
        return out, data_notes.snapshot()
    return _chay_dich_vu(go())


SHELLS = [{"data": {}}, {"data": {"totalPages": 0}},
          {"data": {"totalElements": 0, "totalPages": 0, "number": 0, "size": 1000}},
          {"data": {"content": None, "totalElements": 0}}, {"data": {"empty": True, "first": True, "last": True}},
          {"data": {"content": {}, "totalPages": 1}}]
for i, body in enumerate(SHELLS):
    rows, snap = run_scan_body(body, "A-%d" % i)
    r0 = rows[0] if rows else {}
    check("A%d vo trang %r: OP None (khong 0%% gia)" % (i, body["data"]), rows and r0.get("op_pct") is None, rows)
    check("A%d vo trang %r: OEE None" % (i, body["data"]), rows and r0.get("oee_pct") is None, rows)
    check("A%d vo trang %r: ghi chu quyen PP01010101" % (i, body["data"]),
          any("PP01010101" in vi for vi, _ in snap["notes"]), snap["notes"])
    check("A%d vo trang: khong ghi chu 'bo 1/1'" % i,
          not any("1/1" in vi for vi, _ in snap["notes"]), snap["notes"])

# A'. Dang that cua luot quet (list tron, theo docs §1.2) van cho OP that, khong ghi chu quyen
rows, snap = run_scan_body({"data": [scan("PO1", "L1", "2026-12-31", 100, 60)]}, "A-real")
check("A' luot quet list tron: OP co so", rows and rows[0].get("op_pct") is not None, rows)
check("A' luot quet list tron: khong ghi chu quyen", not any("PP01010101" in vi for vi, _ in snap["notes"]),
      snap["notes"])

# ---- B. Dang body moi (chua co o pha/pha2)
# B1. data la dict long data ({"data": {"data": [...]}}) -> 0 dong, khong vang
items, calls, err, _, _ = fetch([{"data": {"data": [{"a": 1}]}}], "B1")
check("B1 data long data -> 0 dong", err is None and items == [], (items, err))

# B2. Khoa tieng Han / Viet trong vo trang -> 0 dong, warning khong vang khi sorted()
items, calls, err, _, _ = fetch([{"data": {"총페이지": 0, "nội_dung": None}}], "B2")
check("B2 khoa Han/Viet -> 0 dong", err is None and items == [], (items, err))

# B3. data = False / 0 / "" / 0.0 (falsy khong phai None) -> 0 dong
for i, d in enumerate([False, 0, "", 0.0, "[]"]):
    items, calls, err, _, _ = fetch([{"data": d}], "B3-%d" % i)
    check("B3 data=%r -> 0 dong" % (d,), err is None and items == [], (items, err))

# B4. Trang co content nhung khong co totalPages -> 1 trang, giu du dong
items, calls, err, _, _ = fetch([{"data": {"content": [{"a": 1}, {"a": 2}]}}, page([{"a": 9}], 2)], "B4")
check("B4 content khong totalPages -> 2 dong, 1 lan goi", err is None and items == [{"a": 1}, {"a": 2}]
      and calls == [0], (items, calls, err))

# B5. Trang 0 la trang, trang 1 doi sang list tron -> giu ca hai, dung
items, calls, err, _, _ = fetch([page([{"a": 1}], 3), {"data": [{"a": 2}, None]}], "B5")
check("B5 trang -> list -> giu 2 dong", err is None and items == [{"a": 1}, {"a": 2}] and calls == [0, 1],
      (items, calls, err))

# B6. Trang 1 doi sang vo trang khong content -> giu trang 0, khong them ban ghi rong
items, calls, err, _, _ = fetch([page([{"a": 1}], 3), {"data": {"totalPages": 3}}], "B6")
check("B6 trang giua vo khong content -> giu 1 dong", err is None and items == [{"a": 1}], (items, err))

# B7. totalPages khong lo + MES_MAX_PAGES=3 -> dung o 3 trang, danh dau cat
items, calls, err, trunc, snap = fetch([page([{"a": 1}], 10 ** 9)], "B7", env={"MES_MAX_PAGES": "3"})
check("B7 tp khong lo -> 3 lan goi, 3 dong", err is None and calls == [0, 1, 2] and len(items) == 3,
      (calls, items, err))
check("B7 tp khong lo -> truncated=3", trunc == 3, trunc)

# B8. totalPages kieu float 2.0 -> 2 trang
items, calls, err, _, _ = fetch([page([{"a": 1}], 2.0), page([{"a": 2}], 2.0)], "B8")
check("B8 tp=2.0 -> 2 dong", err is None and items == [{"a": 1}, {"a": 2}], (items, calls, err))

# B9. Body cap 1 co ca data null va content list -> theo data (null) -> 0 dong, khong vang
items, calls, err, _, _ = fetch([{"data": None, "content": [{"a": 1}], "totalPages": 1}], "B9")
check("B9 data null + content cap 1 -> khong vang", err is None, err)

# B10. Body cap 1 la trang (khong data) phan trang 2 trang -> 2 dong
items, calls, err, _, _ = fetch([{"content": [{"a": 1}], "totalPages": 2},
                                 {"content": [{"a": 2}], "totalPages": 2}], "B10")
check("B10 trang cap 1 (khong data) 2 trang -> 2 dong", err is None and items == [{"a": 1}, {"a": 2}],
      (items, calls, err))

# B11. Dang that da ghi (eval/snapshots): productionOrder & work-calendar = list tron; 4 endpoint con lai = trang
for path, body in (("/productionOrder/search", {"data": [{"planQty": 10}]}),
                   ("/work-calendar/search", {"data": [{"workCalendarSummaryItem": []}]}),
                   ("/equipment-id/search-v2", page([{"code": "M1"}], 1)),
                   ("/loss-time/machine/search-v2", page([{"lossTime": 60}], 1)),
                   ("/process-defect/search-v2", page([{"defectQty": 1}], 1)),
                   ("/production/search-v2", page([{"lossTime": 30}], 1)),
                   (SCAN_PATH, {"data": [scan("PO", "L1", "2026-12-31", 1, 60)]})):
    items, calls, err, _, _ = fetch([body], "B11" + path, path=path)
    check("B11 dang that %s -> 1 dong" % path, err is None and len(items) == 1, (items, err))

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, ncase))
sys.exit(1 if fails else 0)
