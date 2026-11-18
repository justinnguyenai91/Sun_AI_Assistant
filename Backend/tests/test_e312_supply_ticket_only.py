# -*- coding: utf-8 -*-
"""E312 — chon bao cao ton theo TRUONG PHIEU, khong theo cau hoi.

execute() cua supply chi doc fixed_params.view: view=stock -> duong day du
3 bao cao ton; view=inout -> bao cao bien dong ton (1 bao cao API khi
khong co token / ky mo). Cung plan, raw_query khac nhau (ke ca rong) ->
cung bao cao va cung so. Thieu from -> giu thang hien tai (gio_vn ghim
11/2026) va cau tra loi neu thang qua cau sup_ton_thang_mac_dinh.

Chay:  python tests/test_e312_supply_ticket_only.py   (tu thu muc Backend).
Khong goi Groq / MES / sun_dw: chi thay mes_gateway.request.
"""
import io
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.dw import gio_vn as _gio_vn  # noqa: E402

from _khai_auth import chay_khai, ctx_tu_auth, hai_ca_v5  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# Fixed clock shared with the product (gio_vn): November 2026 is the
# current month, so a missing from must resolve to 2026-11.
_FIXED_NOW = datetime(2026, 11, 18, 10, 0, tzinfo=_gio_vn.VN)
_ORIG_BAY_GIO = _gio_vn.bay_gio
_gio_vn.bay_gio = lambda now=None: _ORIG_BAY_GIO(now if now is not None else _FIXED_NOW)

BASES = {k: "http://mes-prod.gia" for k in ("TMS",)}


class Mes:
    fetches = []

    @classmethod
    def reset(cls):
        cls.fetches = []

    async def request(self, method, url, params=None, **kw):
        path = url.split("/api/rest/v1", 1)[-1]
        self.fetches.append((path, dict(params or {})))
        if path == "/stock-closing-report/search":
            rows = [{"material": {"code": "A1", "name": "Api 1"}, "monthStartQty": 1,
                     "grToWH": 10, "giToLine": 4, "currentQty": 7, "closingQty": 7}]
        elif path == "/line-stock-report/search":
            rows = [{"material": {"code": "A1", "name": "Api 1"}, "currentQty": 3}]
        elif path == "/supplier-stock-report/search":
            rows = [{"material": {"code": "A1", "name": "Api 1"}, "currentQty": 2}]
        else:
            rows = []
        return mes_gateway.CachedResponse(200, json.dumps({"data": rows}))


MES = Mes()
REAL_REQUEST = mes_gateway.request
mes_gateway.request = MES.request


def plan(view="stock", raw="", month="2026-08", with_from=True):
    filters = {"factoryCode": "TMS"}
    if with_from:
        filters["from"] = month + "-01"
        filters["to"] = month + "-28"
    return {"filters": filters, "fixed_params": {"view": view}, "raw_query": raw}


def run(p):
    MES.reset()
    data_notes.begin()
    out = chay_khai(ss.SupplyService().execute(p), ctx=ctx_tu_auth(p.get("auth")))
    notes = " | ".join(vi for vi, _en in data_notes.snapshot()["notes"])
    return out, notes, [p for p, _q in MES.fetches]


def main():
    os.environ["MES_FACTORY_BASE_URLS"] = json.dumps(BASES)
    three = sorted(["/stock-closing-report/search", "/line-stock-report/search",
                    "/supplier-stock-report/search"])

    # (1) view stock, khong truong bien dong -> 3 bao cao ton
    out, _notes, fetches = run(plan(view="stock", raw="tồn kho tháng 8/2026"))
    check("(1) view stock -> 3 bao cao ton (%s)" % (fetches,), sorted(fetches) == three)
    check("(1) view stock -> cot ton cu, khong cot bien dong (%r)" % (out,),
          out and "factory_stock_qty" in out[0] and "grToWH" not in out[0]
          and out[0]["stock_qty"] == 7 and out[0]["line_stock_qty"] == 3)

    # (2) co truong bien dong (view=inout) -> bao cao bien dong, du cau noi ton kho
    out, _notes, fetches = run(plan(view="inout", raw="tồn kho tháng 8/2026"))
    check("(2) view inout + cau ton kho -> 1 bao cao (%s)" % (fetches,),
          fetches == ["/stock-closing-report/search"])
    check("(2) view inout -> cot bien dong, khong cot ton cu (%r)" % (out,),
          out and "grToWH" in out[0] and out[0]["grToWH"] == 10
          and "factory_stock_qty" not in out[0])

    # (3) bat bien raw: cung plan stock, raw khac / rong -> cung bao cao, cung so
    outs = []
    for raw in ("nhập xuất tồn kho tháng 8/2026", "", "tồn kho tháng 8/2026"):
        o, _n, f = run(plan(view="stock", raw=raw))
        outs.append((o, sorted(f)))
    check("(3) bat bien raw x3: cung bao cao (%s)" % ([f for _o, f in outs],),
          outs[0][1] == outs[1][1] == outs[2][1] == three)
    check("(3) bat bien raw x3: cung so (%r)" % ([o for o, _f in outs],),
          outs[0][0] == outs[1][0] == outs[2][0])

    # (4) thieu from -> thang hien tai (gio_vn ghim 11/2026) VA cau tra loi neu thang
    out, notes, fetches = run(plan(view="stock", raw="tồn kho", with_from=False))
    check("(4) thieu from -> 3 bao cao ton (%s)" % (fetches,), sorted(fetches) == three)
    check("(4) thieu from -> cau tra loi neu thang hien tai (%s)" % notes,
          "2026-11" in notes and "tháng hiện tại" in notes and "tính đến hôm nay" in notes)

    # (5) co from ro rang -> khong ghi cau thang mac dinh
    _o, notes, _f = run(plan(view="stock", raw="tồn kho tháng 8/2026"))
    check("(5) co from -> khong ghi cau thang mac dinh (%s)" % notes,
          "tháng hiện tại" not in notes)


try:
    main()
finally:
    mes_gateway.request = REAL_REQUEST
    _gio_vn.bay_gio = _ORIG_BAY_GIO

# BAI 54 v5: hai ca bat buoc cua bo (khai A + plan/tham so khong mang A -> MES nhan A; tham so B -> Tron)
for _t, _ok, _info in hai_ca_v5('supply'):
    check(_t, _ok)
print("%d/%d ca dung" % (total - fails, total))
print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
