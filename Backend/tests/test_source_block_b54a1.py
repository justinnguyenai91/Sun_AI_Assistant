# -*- coding: utf-8 -*-
"""B54a1: block source chuan (nguon kho / API, ngay ban sao, gio lay, pham vi, cach tinh, do phu).

Chay:  python tests/test_source_block_b54a1.py      (tu thu muc Backend). Khong goi LLM / MES.
"""
import asyncio
import calendar
import io
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, mes_gateway  # noqa: E402
from app.response_blocks import build_blocks, _method_for  # noqa: E402

fails = 0


def check(name, cond):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name)


def utc(y, mo, d, h, mi):
    return float(calendar.timegm(datetime(y, mo, d, h, mi).timetuple()))


ROWS = [{"lineCode": "L1", "qty": 5}, {"lineCode": "L2", "qty": 7}]


def resp(filters=None, ds=None, rows=ROWS, metrics=None, **kw):
    dec = {"entity": "production", "mode": "render", "filters": filters if filters is not None else
           {"factoryCode": "FAC01", "from": "2026-09-01", "to": "2026-09-30"}}
    if metrics is not None:
        dec["metrics"] = metrics
    r = {"decision": dec, "planner_result": {"data": rows}, "chat_text": "ok"}
    if ds is not None:
        r["data_source"] = ds
    r.update(kw)
    return r


def src(r):
    b = [x for x in build_blocks(r) if x.get("type") == "source"]
    return b[0] if b else None


# 1. data_notes: begin reset nguon; mark_origin giu thu tu, khong trung; snapshot rong -> None
data_notes.begin()
s0 = data_notes.snapshot()
check("begin: origins rong", s0["origins"] == [] and s0["snapshot_date"] is None)
data_notes.mark_origin("kho", "")
check("snapshot rong -> None (khong phai '')", data_notes.snapshot()["snapshot_date"] is None)
data_notes.mark_origin("kho", "   ")
check("snapshot toan khoang trang -> None", data_notes.snapshot()["snapshot_date"] is None)
data_notes.mark_origin("kho", None)
data_notes.mark_origin("kho", 1234)  # khong phai chuoi -> khong doc duoc
check("snapshot khong phai chuoi -> None", data_notes.snapshot()["snapshot_date"] is None)
data_notes.mark_origin("kho", "04/10")
data_notes.mark_origin("mes_api")
data_notes.mark_origin("mes_api")
data_notes.mark_origin("la_hoac")  # nguon la -> bo qua
s1 = data_notes.snapshot()
check("origins kho+api khong trung (%s)" % s1["origins"], s1["origins"] == ["kho", "mes_api"])
check("snapshot_date 04/10", s1["snapshot_date"] == "04/10")
data_notes.begin()
check("begin lan sau reset nguon", data_notes.snapshot()["origins"] == []
      and data_notes.snapshot()["snapshot_date"] is None)


# 1b. Contextvar trong asyncio.gather: task con ghi vao dict cua request
async def _gather():
    data_notes.begin()

    async def kho():
        data_notes.mark_origin("kho", "03/10")

    async def api():
        data_notes.mark_origin("mes_api")

    await asyncio.gather(kho(), api())
    return data_notes.snapshot()

g = asyncio.run(_gather())
check("gather: ca hai nguon ve request (%s)" % g["origins"], sorted(g["origins"]) == ["kho", "mes_api"])


# 1c. Gateway: cache trung (co gio / ban ghi cu khong gio) -> mes_api; lenh kiem token (cacheable=False) -> khong
data_notes.begin()
mes_gateway._unstamp("%s%.0f\n{}" % (mes_gateway._STAMP, 1000.0))
check("cache trung co gio -> mes_api + gio cu", data_notes.snapshot()["origins"] == ["mes_api"]
      and data_notes.snapshot()["oldest_fetch"] == 1000.0)
data_notes.begin()
mes_gateway._unstamp("{}")
check("cache trung ban ghi cu -> mes_api", data_notes.snapshot()["origins"] == ["mes_api"])


class _R:
    status_code = 200
    text = "{}"


class _C:
    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, *a, **k):
        return _R()


async def _req(cacheable):
    data_notes.begin()
    old = mes_gateway.httpx.AsyncClient
    mes_gateway.httpx.AsyncClient = _C
    # BAI 54 v7: moi luot MES phai khop khai bao (chot kiem_luot_mes dau gateway); test nay do nguon du lieu, khong
    # do danh tinh -> khai nguoi hoi "khong token"
    # B111: luot hoi khong token nay -> CanDangNhapMes, 0 luot MES (luat B1). Bo nay do NGUON du lieu (mes_api vs
    # kiem token), khong do danh tinh -> khai nguoi hoi CO token gia de luot MES van chay nhu y do ban dau.
    from app.adapters import auth_plan as _ap
    try:
        with _ap.nguoi_hoi({"mesToken": "tok-gia-b54a1-nguon"}):
            await mes_gateway.request("GET", "http://x.invalid/a", params={"q": str(cacheable)}, retries=1,
                                      cacheable=cacheable, headers={"Authorization": "Bearer tok-gia-b54a1-nguon"})
    finally:
        mes_gateway.httpx.AsyncClient = old
    return data_notes.snapshot()["origins"]

check("goi API that -> mes_api", asyncio.run(_req(True)) == ["mes_api"])
check("kiem token (cacheable=False) khong tinh la nguon API", asyncio.run(_req(False)) == [])

# 2. Giu khoa cu + khoa moi
b = src(resp(ds={"origins": ["kho"], "snapshot_date": "04/10", "oldest_fetch": None, "truncated": []},
             metrics=["defect_percent"]))
check("co block source", b is not None)
for k in ("entity", "factory", "period", "row_count", "origin", "snapshot_date", "fetched_at", "scope", "method",
          "coverage"):
    check("co khoa %s" % k, b is not None and k in b)
check("khoa cu dung", b["entity"] == "production" and b["factory"] == "FAC01" and b["row_count"] == 2
      and b["period"] == {"from": "2026-09-01", "to": "2026-09-30"})
check("kho: origin, snapshot, khong fetched_at", b["origin"] == "kho" and b["snapshot_date"] == "04/10"
      and b["fetched_at"] is None)
check("coverage day du", b["coverage"] == {"row_count": 2, "complete": True})

# 3. Gio VN: 17:30 UTC -> 00:30 ngay hom sau; 31/12 17:30 UTC -> nam moi
b = src(resp(ds={"origins": ["mes_api"], "oldest_fetch": utc(2026, 10, 4, 17, 30), "truncated": []}))
check("17:30 UTC -> 05/10 00:30 VN (%s)" % b["fetched_at"], b["fetched_at"] == "2026-10-05T00:30:00+07:00")
check("api: origin mes_api, khong snapshot", b["origin"] == "mes_api" and b["snapshot_date"] is None)
b = src(resp(ds={"origins": ["mes_api"], "oldest_fetch": utc(2026, 12, 31, 17, 30), "truncated": []}))
check("31/12 17:30 UTC -> nam moi (%s)" % b["fetched_at"], b["fetched_at"] == "2027-01-01T00:30:00+07:00")
for bad in (float("nan"), float("inf"), "hom qua", True, -5, 0):
    b = src(resp(ds={"origins": ["mes_api"], "oldest_fetch": bad, "truncated": []}))
    check("oldest_fetch hong %r -> None" % (bad,), b["fetched_at"] is None)
# Kho thoi ma oldest_fetch co (lenh kiem token) -> khong in gio API
b = src(resp(ds={"origins": ["kho"], "snapshot_date": "04/10", "oldest_fetch": utc(2026, 10, 4, 3, 0)}))
check("kho thuan khong co fetched_at", b["fetched_at"] is None)

# 4. Ky vat sang thang mo: kho + API
b = src(resp(ds={"origins": ["mes_api", "kho"], "snapshot_date": "04/10",
                 "oldest_fetch": utc(2026, 10, 5, 1, 0), "truncated": []}))
check("kho+mes_api (%s)" % b["origin"], b["origin"] == "kho+mes_api" and b["snapshot_date"] == "04/10"
      and b["fetched_at"] == "2026-10-05T08:00:00+07:00")
# snapshot co nhung khong co kho -> khong in (khong de ngay ban sao lac vao cau API)
b = src(resp(ds={"origins": ["mes_api"], "snapshot_date": "04/10", "oldest_fetch": None}))
check("snapshot khi khong co kho -> None", b["snapshot_date"] is None)
# Khong co data_source (vd luong cu) -> van co block, cac khoa moi None/khong bia
b = src(resp())
check("khong data_source: origin None", b["origin"] is None and b["snapshot_date"] is None
      and b["fetched_at"] is None and b["coverage"]["complete"] is True)
b = src(resp(ds={"origins": "kho", "snapshot_date": "", "truncated": "x"}))
check("data_source kieu la -> None, khong vo", b["origin"] is None and b["snapshot_date"] is None
      and b["coverage"]["complete"] is True)

# 5. DJVN1 va thieu factoryCode
b = src(resp(filters={"factoryCode": "DJVN1", "from": "2026-09-01", "to": "2026-09-30"},
             ds={"origins": ["kho"], "snapshot_date": "02/10"}))
check("DJVN1 giu nguyen", b["factory"] == "DJVN1")
b = src(resp(filters={"from": "2026-09-01", "to": "2026-09-30"}, ds={"origins": ["mes_api"]}))
check("thieu factoryCode -> None, khong roi ve FAC01", b is not None and b["factory"] is None)

# 6. Du lieu rong -> khong co block; khong factory va khong from -> khong co block (dieu kien cu)
check("rows rong -> khong co block", src(resp(rows=[], ds={"origins": ["kho"]})) is None)
check("khong factory/from -> khong co block", src(resp(filters={"lineCode": "L1"})) is None)

# 7. Bi cat
b = src(resp(ds={"origins": ["mes_api"], "truncated": [{"path": "/p", "pages": 5, "total_pages": 57}]}))
check("bi cat -> complete False + so trang (%s)" % b["coverage"],
      b["coverage"] == {"row_count": 2, "complete": False, "pages_read": 5, "total_pages": 57})
b = src(resp(ds={"origins": ["mes_api"], "truncated": []}))
check("truncated rong -> complete True", b["coverage"]["complete"] is True and "pages_read" not in b["coverage"])
# So hong: NaN / chuoi -> None, khong thanh 0
b = src(resp(ds={"origins": ["mes_api"], "truncated": [{"pages": float("nan"), "total_pages": "abc"}]}))
check("pages NaN/chuoi hong -> None (%s)" % b["coverage"], b["coverage"]["pages_read"] is None
      and b["coverage"]["total_pages"] is None and b["coverage"]["complete"] is False)
b = src(resp(ds={"origins": ["mes_api"], "truncated": [{"pages": "7", "total_pages": None}]}))
check("pages chuoi so -> int, total None", b["coverage"]["pages_read"] == 7 and b["coverage"]["total_pages"] is None)

# 8. Scope: danh sach trang, chuoi ban
f = {"factoryCode": "FAC01", "from": "2026-09-01", "to": "2026-09-30",
     "lineCode": " L01​\u0007 ",
     "modelCodes": ["M1", "​", "  M2 "],
     "processTypes": "x" * 5000,
     "token": "bi-mat", "userId": "u1", "lineName": None}
b = src(resp(filters=f, ds={"origins": ["kho"]}))
sc = b["scope"] or {}
check("NBSP/ZWSP/Cc strip (%r)" % sc.get("lineCode"), sc.get("lineCode") == "L01")
check("list: bo phan tu rong, strip", sc.get("modelCodes") == ["M1", "M2"])
check("chuoi 5000 ky tu bi cat", len(sc.get("processTypes") or "") == 100)
check("token/userId khong lot", "token" not in sc and "userId" not in sc and "bi-mat" not in str(b))
check("factoryCode/from khong vao scope", "factoryCode" not in sc and "from" not in sc)
b = src(resp(filters={"factoryCode": "FAC01", "lineCode": "L\ud8009\x00", "modelCode": "​﻿\t"}))
check("surrogate le / NUL bo, chi vo hinh -> khong co (%r)" % b["scope"], b["scope"] == {"lineCode": "L9"})
check("block encode duoc UTF-8", bool(json.dumps(b, ensure_ascii=False).encode("utf-8")))
for big in (1e300, 1e400, -0.0):
    check("oldest_fetch %r -> None, khong vo" % big,
          src(resp(ds={"origins": ["mes_api"], "oldest_fetch": big}))["fetched_at"] is None)
check("khong co bo loc pham vi -> scope None", src(resp(ds={"origins": ["kho"]}))["scope"] is None)
check("gia tri bool/dict -> bo", src(resp(filters={"factoryCode": "FAC01", "lineCode": True,
                                                   "modelCode": {"a": 1}}))["scope"] is None)

# 9. Method: tu ontology, khong co -> None; chuoi don van tra duoc
m = _method_for(["defect_rate"])
check("defect_rate -> cong thuc defect_percent (%s)" % m,
      m == [{"metric": "defect_rate", "formula": "(defect_count / actual_production_qty) * 100", "unit": "percent"}])
m = _method_for("defect_percent")
check("metrics chuoi don van tra duoc", m and m[0]["formula"] == "(defect_count / actual_production_qty) * 100"
      and m[0]["unit"] == "percent")
check("metric la -> None", _method_for(["khong_co_metric"]) is None)
check("metric khong co formula (plan_qty) -> None", _method_for(["plan_qty"]) is None)
check("metrics None/so -> None", _method_for(None) is None and _method_for(5) is None and _method_for([]) is None)
b = src(resp(ds={"origins": ["kho"]}, metrics="defect_percent"))
check("block co method tu decision.metrics", b["method"] and b["method"][0]["unit"] == "percent")
b = src(resp(ds={"origins": ["kho"]}, execution_plan={"metrics": ["yield_rate"]}))
check("method tu execution_plan.metrics", b["method"] and b["method"][0]["metric"] == "yield_rate")
check("khong metrics -> method None", src(resp(ds={"origins": ["kho"]}))["method"] is None)

# 10. Cac duong doc kho ghi mark_origin("kho", ngay ban sao) — stub _dw_checked, khong DB, khong MES
from app.adapters import dw_reader, supply_service as ss, mes_api_adapter as maa  # noqa: E402

PERIOD = {"start_vn": datetime(2025, 8, 1), "end_vn": datetime(2025, 8, 31)}


async def _checked(*a, **k):
    return ("FAC01", PERIOD, {"rows": [{"x": 1}], "snapshot": "04/10"})

svc = ss.SupplyService()
svc._dw_checked = _checked
svc._view_stock_dw = lambda rows, factory, raw, scope=None: [{"m": 1}]
svc._view_inout_dw = lambda rows, factory: ([{"m": 1}], False, 0, 0)
data_notes.begin()
asyncio.run(svc._stock_from_dw({}, "TMS", "2025-08"))
s = data_notes.snapshot()
check("ton chot ky kho -> origin kho + 04/10 (%s)" % s["origins"], s["origins"] == ["kho"]
      and s["snapshot_date"] == "04/10")
data_notes.begin()
asyncio.run(svc._inout_from_dw({}, "TMS", "2025-08"))
s = data_notes.snapshot()
check("nhap/xuat/ton kho -> origin kho", s["origins"] == ["kho"] and s["snapshot_date"] == "04/10")


async def _checked_defect(*a, **k):
    return ("FAC01", {"snapshot": ""}, {"rows": [
        {"date": "2025-08-03", "line_code": "L1", "model_code": "M", "symptom_code": "S", "qty": 1.0,
         "plan_date": "2025-08-03", "plan_qty": 1.0, "actual_qty": 1.0, "defect_qty": 0.0, "po_count": 1.0}],
        "snapshot": "02/10"})


class _Svc:
    _dw_checked = staticmethod(_checked_defect)

_old = (dw_reader.enabled, ss.get_supply_service, dw_reader.warehouse_day_marker)
dw_reader.enabled = lambda: True


async def _day_marker(factory, table="defect"):
    # 5febe13f (KHOAN-MOC-PHU-NGAY, GS E536/E537): _defect_from_dw / _po_from_dw now also
    # require the warehouse day marker to reach the last asked day. The fake dump is dated
    # 02/10, so by the real rule (snapshot minus one day) it covers through 01/10 -- past
    # the asked 2025-08 range.
    return datetime(2026, 10, 1).date()


dw_reader.warehouse_day_marker = _day_marker
ss.get_supply_service = lambda: _Svc()
try:
    ad = maa.ApiDataAdapter()
    eff = {"from": "2025-08-01", "to": "2025-08-31"}
    data_notes.begin()
    out = asyncio.run(ad._defect_from_dw({"template_id": "quality.defect.symptom.line", "action": "statistic",
                                          "group_by": ["line"], "filters": {"factoryCode": "TMS"}}, dict(eff)))
    s = data_notes.snapshot()
    check("loi tu kho -> origin kho + 02/10 (%s, %s)" % (out is not None, s["origins"]),
          out is not None and s["origins"] == ["kho"] and s["snapshot_date"] == "02/10")
    data_notes.begin()
    out = asyncio.run(ad._po_from_dw({"template_id": "prod.stat.line", "action": "statistic", "group_by": ["line"],
                                      "filters": {"factoryCode": "TMS"}}, dict(eff)))
    s = data_notes.snapshot()
    check("lenh SX tu kho -> origin kho (%s, %s)" % (out is not None, s["origins"]),
          out is not None and s["origins"] == ["kho"] and s["snapshot_date"] == "02/10")
finally:
    dw_reader.enabled, ss.get_supply_service, dw_reader.warehouse_day_marker = _old

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
