# -*- coding: utf-8 -*-
"""B09c2b5 (a)(b) — cau "NXT"/nhap-xuat-ton khong bat nham ma vat tu, ontology du dang viet.

(a) "nxt" chi la tu viet tat khi KHONG la phan cua mot ma: ma = dinh chu/so/`_` o hai
    phia, hoac theo sau la gach + so (NXT-01, ke ca cach quanh gach, hoa/thuong/toan chieu
    rong). Gach + chu cai KHONG phai ma: "NXT-T8" la bao cao NXT ky T8 (test_b09c2b3_pha
    bat phai nhan) nen van nhan. Khoang trang tach roi ("NXT 01") khong phai ma dinh.
(b) Ontology inventory phai nhan cung dang ma _stock_inout nhan: dao thu tu
    (xuat nhap ton), gach noi, nhieu khoang trang, gach cheo, bien dong ton — ca hai
    danh sach priority_synonyms va synonyms, ca co dau va khong dau.
Duong cong khai: SupplyService.execute (view=stock, stub khong MES) phan biet nhanh
INOUT/nhanh STOCK, va registry.priority_entity / canonical_entity.
Chay: python tests/test_b09c2b5_nxt.py (tu Backend). Viet TRUOC khi sua: phai DO tren goc.
"""
import asyncio
import contextlib
import io
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
logging.disable(logging.CRITICAL)

from app.adapters import supply_service as ss  # noqa: E402
from app.planner.domain_registry import DomainRegistry  # noqa: E402

S = ss.SupplyService
reg = DomainRegistry()
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


# ---------------------------------------------------------------- (a) ma: KHONG nhan
for q in ("vật tư NXT-01 tồn kho tháng 8", "nxt-01 tồn bao nhiêu", "mã nxt-99 tháng 8",
          "NXT - 01 tồn kho", "tồn kho ＮＸＴ-０１ tháng 8", "mã NXT001 tháng 8",
          "NXT_A tồn kho", "ANXT tháng 8", "NXTA tháng 8", "nxt_t8 tháng 8"):
    check("(a) ma khong nhan %r" % q, not S._stock_inout(q), S._stock_inout(q))

# ---------------------------------------------------------------- (a) viet tat: VAN nhan
for q in ("báo cáo nxt tháng 8", "NXT kho A", "NXT tháng 8", "NXT-T8", "NXT 01 tồn kho",
          "(NXT) tháng 8", "8월 NXT 보고서", "NXT stock report August", "bao cao nxt thang 8"):
    check("(a) viet tat van nhan %r" % q, S._stock_inout(q), S._stock_inout(q))

# ---------------------------------------------------------------- (b) ontology: inventory
for q in ("xuất nhập tồn tháng 8", "xuat nhap ton thang 8", "nhập xuất tồn tháng 8",
          "nhap xuat ton thang 8", "nhập-xuất-kho tháng 8", "nhap-xuat-kho thang 8",
          "xuất-nhập-kho tháng 8", "xuat-nhap-kho thang 8", "nhập-xuất-tồn tháng 8",
          "xuất-nhập-tồn tháng 8", "nhập  xuất  tồn tháng 8", "xuất  nhập  tồn tháng 8",
          "nhập  xuất  kho tháng 8", "nhập/xuất/tồn tháng 8", "xuat/nhap/ton thang 8",
          "nhập/xuất/kho tháng 8", "biến động tồn tháng 8", "bien dong ton thang 8",
          "biến động của tồn kho tháng 8"):
    check("(b) prio inventory %r" % q, reg.priority_entity(q) == "inventory", reg.priority_entity(q))
    check("(b) canon inventory %r" % q, reg.canonical_entity(q) == "inventory", reg.canonical_entity(q))
# Hai cau rieng khong duoc keo sang inventory nho dang moi them
check("(b) 'nhap kho, xuat kho' khong sang inventory",
      reg.priority_entity("nhập kho, xuất kho tháng 8") != "inventory"
      and reg.canonical_entity("nhập kho, xuất kho tháng 8") != "inventory",
      (reg.priority_entity("nhập kho, xuất kho tháng 8"), reg.canonical_entity("nhập kho, xuất kho tháng 8")))

# ---------------------------------------------------------------- duong cong khai: execute
class _Svc(S):
    def _common(self, factory):
        return {}

    async def _inout_from_dw(self, plan, factory, month):
        return None

    async def _stock_from_dw(self, plan, factory, month, raw):
        return None

    async def _fetch(self, factory, path, params, token=None):
        return []

    def _view_inout_api(self, api_rows, factory, month):
        return [{"nhom": "INOUT"}]

    def _view_stock(self, wh_rows, line_rows, sup_rows, factory, raw, scope=None):
        return [{"nhom": "STOCK"}]


def _dich_vu():
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + os.path.basename(__file__)) if f else contextlib.nullcontext()


def _chay(q):
    plan = {"filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-31"},
            "fixed_params": {"view": "stock"}, "raw_query": q}
    with _dich_vu():
        return asyncio.run(_Svc().execute(plan))


for q, mong in (("vật tư NXT-01 tồn kho tháng 8", "STOCK"),
                ("báo cáo nxt tháng 8", "INOUT"),
                ("nhập-xuất-kho tháng 8", "INOUT"),
                ("xuất nhập tồn tháng 8", "INOUT")):
    got = _chay(q)
    check("(public) execute %r -> %s" % (q, mong), got and got[0].get("nhom") == mong, got)

print("%d/%d ca dung" % (total - fails, total))
print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
