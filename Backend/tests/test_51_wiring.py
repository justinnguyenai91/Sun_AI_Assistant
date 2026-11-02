# -*- coding: utf-8 -*-
"""MUSE-51-G3 acceptance (design 5.1 section 4, cases A16-A21), written BEFORE the code.

Wiring of frame_scope + factories into app.py, one place after the G3 4.3
wiring in _kiem_ma_go plus the 3.5 N-run execution block. End to end through
POST /analyze with the _mhm_p4p5_lib harness (scripted LLM frame, fake KG
index, fake data adapter that records one plan per MES run). No real MES,
DB, or network. A fake KG index holds machine M01 under line L1, so the
blocked-line parent name is observable from the index, never guessed.

Order matters: A21 (flag tat, frame_scope never imported) runs FIRST, before
any bat/bong turn imports frame_scope in this process.

Run (from Backend): python3 tests/test_51_wiring.py
"""
import copy
import io
import json
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false",
                    "DATABASE_ENABLED": "false", "DW_READ_ENABLED": "true"})

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:400],))


# ------------------------------------------------------------------ fakes
INDEX51 = {
    "FAC01": {
        "factory": "FAC01", "version": 1,
        "nodes": [
            {"node_type": "factory", "node_id": 1, "code": "FAC01", "name": "TMS", "aliases": []},
            {"node_type": "line", "node_id": 101, "code": "L1", "name": "Line Alpha", "aliases": []},
            {"node_type": "process", "node_id": 110, "code": "PR1", "name": "Process One", "aliases": []},
            {"node_type": "work_station", "node_id": 201, "code": "WS1", "name": "Station One", "aliases": []},
            {"node_type": "equipment_id", "node_id": 301, "code": "M01", "name": "Machine M01", "aliases": []},
        ],
        "edges": [
            {"rel": "chua", "src_type": "factory", "src_id": 1, "dst_type": "line", "dst_id": 101},
            {"rel": "chua", "src_type": "line", "src_id": 101, "dst_type": "process", "dst_id": 110},
            {"rel": "chua", "src_type": "process", "src_id": 110, "dst_type": "work_station", "dst_id": 201},
            {"rel": "chua", "src_type": "work_station", "src_id": 201, "dst_type": "equipment_id", "dst_id": 301},
        ],
    },
    "DJVN1": {
        "factory": "DJVN1", "version": 1,
        "nodes": [
            {"node_type": "factory", "node_id": 2, "code": "DJVN1", "name": "DJVN", "aliases": []},
            {"node_type": "line", "node_id": 151, "code": "DJ1", "name": "Line Delta", "aliases": []},
        ],
        "edges": [
            {"rel": "chua", "src_type": "factory", "src_id": 2, "dst_type": "line", "dst_id": 151},
        ],
    },
}
API_OF = {"TMS": "FAC01", "DJVN": "DJVN1"}
PLANS = []
KG_CALLS = []
RIGHTS = [[]]
LOG_RECORDS = []
EMPTY_ROWS = [False]
ROWS_BY_FACTORY = [None]
FAIL_BY_FACTORY = [None]
G5_BASE_SHA = "4d508b45f9ead416a625c47e4d6da780ffd497d937a43b4b4dcdd23c41f2fba9"


class _LogSink(logging.Handler):
    def emit(self, record):
        try:
            LOG_RECORDS.append(record.getMessage())
        except Exception:
            pass


async def _fake_kg_index(factory, *a, **kw):
    KG_CALLS.append(str(factory))
    idx = INDEX51.get(str(factory)) or INDEX51.get(API_OF.get(str(factory), ""))
    if idx is None:
        raise dw_reader.DwUnavailable("fake kg index: unknown factory %r" % (factory,))
    return copy.deepcopy(idx)


async def _fake_adapter(plan):
    PLANS.append(copy.deepcopy(plan))
    filters = plan.get("filters") if isinstance(plan, dict) else {}
    fac = (filters or {}).get("factoryCode") or (filters or {}).get("factory") or "?"
    if FAIL_BY_FACTORY[0] and str(fac) in FAIL_BY_FACTORY[0]:
        raise FAIL_BY_FACTORY[0][str(fac)]
    if EMPTY_ROWS[0]:
        return []
    if ROWS_BY_FACTORY[0] is not None:
        return copy.deepcopy(ROWS_BY_FACTORY[0].get(str(fac)) or [])
    return [{"actualQty": 100 if fac == "FAC01" else 200, "factoryCode": fac}]


async def _fake_gateway(method, url, **kw):
    return mes_gateway.CachedResponse(200, json.dumps({"data": {"content": [], "totalPages": 1, "totalElements": 0}}))


async def _fake_rights(fac, args=None):
    return list(RIGHTS[0])


from _mhm_p4p5_lib import LLM, hoi  # noqa: E402
from app import app as appmod  # noqa: E402
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import thuc_the  # noqa: E402


def _install_fakes():
    hoi("khoi tao")
    dw_reader.kg_index = _fake_kg_index
    appmod.planner.data_adapter.execute = _fake_adapter
    mes_gateway.request = _fake_gateway
    thuc_the.nha_may_co_quyen = _fake_rights
    logging.getLogger().addHandler(_LogSink())
    logging.disable(logging.NOTSET)
    logging.getLogger().setLevel(logging.INFO)


def _frame(tool, metrics, items, period, factories=None, unclear=None):
    khung = {"loai_cau": "data", "chi_so": metrics, "doi_tuong": items,
             "cum_ky_nguyen_van": period,
             "thoi_gian": {"kieu": "ky_lich", "nguyen_van": period, "don_vi": "ngay", "vi_tri": "nay"}}
    if factories is not None:
        khung["nha_may_nguyen_van"] = factories
    if unclear:
        khung["chua_hieu"] = [{"nguyen_van": t, "loai": "chi_so"} for t in unclear]
    return {"kind": "data", "tool": tool, "args": {}, "khung": khung}


def ask(question, anchor, tool, metrics, items, period, flag, factories=None, fac="TMS", loc="vi", unclear=None, empty=False, rows=None):
    LLM.xoa()
    LLM.dat(anchor, _frame(tool, metrics, items, period, factories, unclear))
    del PLANS[:]
    del KG_CALLS[:]
    del LOG_RECORDS[:]
    EMPTY_ROWS[0] = bool(empty)
    ROWS_BY_FACTORY[0] = rows
    try:
        return hoi(question, loc=loc, fac=fac, khung=flag)
    finally:
        EMPTY_ROWS[0] = False
        ROWS_BY_FACTORY[0] = None


def text_of(res):
    body = res.get("body") or {}
    return " ".join(str(body.get(k) or "") for k in ("chat_text", "analysis_text", "answer", "message"))


def plan_factories():
    out = []
    for plan in PLANS:
        filters = plan.get("filters") if isinstance(plan, dict) else {}
        fac = (filters or {}).get("factoryCode") or (filters or {}).get("factory")
        if fac:
            out.append(str(fac))
    return out


def _cau(key, locale, **kw):
    try:
        return ktl.cau(key, locale, **kw)
    except Exception:
        return ""


def tables_of(res):
    return [b for b in ((res.get("body") or {}).get("blocks") or []) if isinstance(b, dict) and b.get("type") == "table"]


def total_rows_of(res):
    out = []
    for t in tables_of(res):
        for row in t.get("rows") or []:
            if isinstance(row, dict) and "factoryCode" not in row and "factory" not in row:
                out.append(row)
    return out


def text_all(res):
    parts = [text_of(res)]
    for b in ((res.get("body") or {}).get("blocks") or []):
        if isinstance(b, dict) and b.get("type") == "text":
            parts.append(str(b.get("content") or ""))
    return "\n".join(parts)


_install_fakes()

# ------------------------------------------------------------------ A21: tat
try:
    RIGHTS[0] = []
    res = ask("san luong hom nay", "san luong", "san_luong", ["actual_production_qty"], [], "hom nay", "tat")
    check("A21 tat answers 200", res["status"] == 200, res["status"])
    check("A21 tat never imports frame_scope", "app.planner.frame_scope" not in sys.modules, [m for m in sys.modules if "frame_scope" in m])
except Exception as ex:
    check("A21 tat", False, "%s: %s" % (type(ex).__name__, ex))

# ------------------------------------------------------------------ A20: bong
try:
    RIGHTS[0] = []
    res_tat = ask("san luong hom nay", "san luong", "san_luong", ["actual_production_qty"], [], "hom nay", "tat")
    res_bong = ask("san luong hom nay", "san luong", "san_luong", ["actual_production_qty"], [], "hom nay", "bong")
    check("A20 bong answers 200", res_bong["status"] == 200, res_bong["status"])
    check("A20 bong chat_text equals tat byte for byte", text_of(res_bong) == text_of(res_tat), (text_of(res_tat)[:200], text_of(res_bong)[:200]))
    check("A20 bong planner data equals tat", (res_bong.get("body") or {}).get("planner_result") == (res_tat.get("body") or {}).get("planner_result"), (res_tat.get("body") or {}).get("planner_result"))
    check("A20 bong logs an [F51] counts-only line", any("[F51]" in line for line in LOG_RECORDS), LOG_RECORDS[-5:])
except Exception as ex:
    check("A20 bong", False, "%s: %s" % (type(ex).__name__, ex))

# ------------------------------------------------------------------ A16: blocked OEE at M01
try:
    RIGHTS[0] = []
    res = ask("OEE may M01 hom nay", "m01", "oee", ["oee"], [{"loai": "may", "nguyen_van": "M01"}], "hom nay", "bat")
    txt = text_of(res)
    check("A16 blocked OEE answers 200", res["status"] == 200, res["status"])
    check("A16 blocked OEE runs 0 MES plans", PLANS == [], plan_factories())
    want = _cau("frame_51_blocked", "vi", metric="oee", level="line", parent="Line Alpha")
    check("A16 blocked line names oee, line level, parent line name", bool(want) and want in txt, txt[:400])
except Exception as ex:
    check("A16 blocked OEE", False, "%s: %s" % (type(ex).__name__, ex))

# ------------------------------------------------------------------ A17: two blocked metrics
try:
    RIGHTS[0] = []
    res = ask("OEE va loi may M01 hom nay", "m01", "oee", ["oee", "defect_count"], [{"loai": "may", "nguyen_van": "M01"}], "hom nay", "bat")
    txt = text_of(res)
    check("A17 two blocked answers 200", res["status"] == 200, res["status"])
    check("A17 two blocked run 0 MES plans", PLANS == [], plan_factories())
    want_oee = _cau("frame_51_blocked", "vi", metric="oee", level="line", parent="Line Alpha")
    want_loi = _cau("frame_51_blocked", "vi", metric="defect_count", level="work_station", parent="Station One")
    check("A17 both blocked lines are stated", bool(want_oee) and want_oee in txt and bool(want_loi) and want_loi in txt, txt[:500])
except Exception as ex:
    check("A17 two blocked", False, "%s: %s" % (type(ex).__name__, ex))

# ------------------------------------------------------------------ A18: two factories
try:
    RIGHTS[0] = ["DJVN1"]
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"])
    txt = text_of(res)
    check("A18 two factories answers 200", res["status"] == 200, res["status"])
    check("A18 two factories run one plan each", sorted(plan_factories()) == ["DJVN1", "FAC01"], plan_factories())
    check("A18 answer names both factories", "TMS" in txt and "DJVN" in txt, txt[:400])
except Exception as ex:
    check("A18 two factories", False, "%s: %s" % (type(ex).__name__, ex))

# ------------------------------------------------------------------ A19: denied factory
try:
    RIGHTS[0] = []
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"])
    txt = text_of(res)
    check("A19 denied factory answers 200", res["status"] == 200, res["status"])
    check("A19 denied factory runs only the permitted factory", plan_factories() == ["TMS"], plan_factories())
    want = _cau("frame_51_no_permission", "vi", factory="DJVN")
    check("A19 denied factory is stated, no DJVN MES plan", bool(want) and want in txt and "DJVN1" not in plan_factories(), txt[:400])
except Exception as ex:
    check("A19 denied factory", False, "%s: %s" % (type(ex).__name__, ex))

# ------------------------------------------------------------------ HQ + cloud filter
try:
    RIGHTS[0] = ["DJVN1", "ZZ_CLOUD"]
    res = ask("san luong toan cong ty hom nay", "toan cong ty", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["toan cong ty"])
    check("HQ expands to permitted factories only", sorted(plan_factories()) == ["DJVN1", "FAC01"], plan_factories())
except Exception as ex:
    check("HQ expands", False, "%s: %s" % (type(ex).__name__, ex))
finally:
    RIGHTS[0] = []

# ------------------------------------------------------------------ V2 totals (A18 extension)
try:
    RIGHTS[0] = ["DJVN1"]
    rows_year = {"FAC01": [{"lineCode": "L1", "year": 2025, "id": 1, "actualQty": 100, "factoryCode": "FAC01"}], "DJVN1": [{"lineCode": "L1", "year": 2026, "id": 2, "actualQty": 200, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows_year)
    tot = total_rows_of(res)
    check("V2 total year and id are never summed", all(r.get("year") not in (4050, 4051) and r.get("id") != 3 for r in tot) and sum(r.get("totalActualQty") or 0 for r in tot) == 300, tot)
except Exception as ex:
    check("V2 total year", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = ["DJVN1"]
    rows_ratio = {"FAC01": [{"lineCode": "L1", "plan_attainment_percent": 90, "tactTime": 10, "actualQty": 100, "factoryCode": "FAC01"}], "DJVN1": [{"lineCode": "L1", "plan_attainment_percent": 80, "tactTime": 20, "actualQty": 200, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows_ratio)
    tot = total_rows_of(res)
    check("V2 total ratio and average are never summed", all(r.get("plan_attainment_percent") not in (170, 85) and r.get("avgTactTime") not in (30, 15) for r in tot) and sum(r.get("totalActualQty") or 0 for r in tot) == 300, tot)
except Exception as ex:
    check("V2 total ratio", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = ["DJVN1"]
    rows_src = {"FAC01": [{"lineCode": "L1", "actualQty": 100, "factoryCode": "FAC01"}], "DJVN1": [{"lineCode": "L1", "actualQty": 200, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows_src)
    tot = total_rows_of(res)
    check("V2 total declared source field sums", sum(r.get("totalActualQty") or 0 for r in tot) == 300, tot)
except Exception as ex:
    check("V2 total source field", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = ["DJVN1"]
    rows_dim = {"FAC01": [{"lineCode": "L1", "actualQty": 100, "factoryCode": "FAC01"}, {"lineCode": "L2", "actualQty": 400, "factoryCode": "FAC01"}], "DJVN1": [{"lineCode": "L1", "actualQty": 200, "factoryCode": "DJVN1"}, {"lineCode": "L2", "actualQty": 500, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows_dim)
    tot = total_rows_of(res)
    got = sorted((r.get("lineCode"), r.get("totalActualQty")) for r in tot)
    check("V2 total groups by shared dimension", got == [("L1", 300), ("L2", 900)], tot)
except Exception as ex:
    check("V2 total dimension", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = ["DJVN1"]
    rows_none = {"FAC01": [{"lineCode": "L1", "plan_attainment_percent": 90, "avg_cycle_time": 12.5, "factoryCode": "FAC01"}], "DJVN1": [{"lineCode": "L1", "plan_attainment_percent": 80, "avg_cycle_time": 15.5, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows_none)
    check("V2 total absent when no summable column", total_rows_of(res) == [], total_rows_of(res))
    check("V2 total absent note is stated", _cau("frame_51_no_total", "vi") in text_all(res), text_all(res)[:400])
except Exception as ex:
    check("V2 total none", False, "%s: %s" % (type(ex).__name__, ex))

# ------------------------------------------------------------------ V3 totals (A18 revised)
try:
    RIGHTS[0] = ["DJVN1"]
    rows_v3 = {"FAC01": [{"lineCode": "L1", "plan_attainment_percent": 90, "avg_cycle_time": 12.5, "planQty": 200, "actualQty": 100, "factoryCode": "FAC01"}], "DJVN1": [{"lineCode": "L1", "plan_attainment_percent": 80, "avg_cycle_time": 15.5, "planQty": 250, "actualQty": 200, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows_v3)
    tot = total_rows_of(res)
    check("V3 total one total for one line", len(tot) == 1, tot)
    check("V3 total sums to 300", tot and tot[0].get("totalActualQty") == 300, tot)
    check("V3 total sums plan to 450", tot and tot[0].get("totalPlanQty") == 450, tot)
    check("V3 total keeps the shared line", tot and tot[0].get("lineCode") == "L1", tot)
    check("V3 total recomputes ratio from summed counts", tot and tot[0].get("plan_attainment_percent") == 66.67 and tot[0].get("plan_attainment_percent") not in (65, 130, 85), tot)
    check("V3 total has no average column", tot and "avg_cycle_time" not in tot[0], tot)
except Exception as ex:
    check("V3 total one line", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = ["DJVN1"]
    rows_v3_dim = {"FAC01": [{"lineCode": "L1", "plan_attainment_percent": 90, "planQty": 200, "actualQty": 100, "factoryCode": "FAC01"}, {"lineCode": "L2", "plan_attainment_percent": 90, "planQty": 400, "actualQty": 400, "factoryCode": "FAC01"}], "DJVN1": [{"lineCode": "L1", "plan_attainment_percent": 80, "planQty": 250, "actualQty": 200, "factoryCode": "DJVN1"}, {"lineCode": "L2", "plan_attainment_percent": 80, "planQty": 500, "actualQty": 500, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows_v3_dim)
    tot = total_rows_of(res)
    got = sorted((r.get("lineCode"), r.get("totalActualQty")) for r in tot)
    check("V3 total two lines stay separate", got == [("L1", 300), ("L2", 900)], tot)
    got_ratio = sorted((r.get("lineCode"), r.get("plan_attainment_percent")) for r in tot)
    check("V3 total two lines recompute ratio per line", got_ratio == [("L1", 66.67), ("L2", 100.0)], tot)
except Exception as ex:
    check("V3 total two lines", False, "%s: %s" % (type(ex).__name__, ex))


# ------------------------------------------------------------------ CFG totals: avgTactTime, unknown numeric, dimensions
try:
    RIGHTS[0] = ["DJVN1"]
    rows_cfg_tact = {"FAC01": [{"lineCode": "L1", "avgTactTime": 10, "actualQty": 100, "factoryCode": "FAC01"}], "DJVN1": [{"lineCode": "L1", "avgTactTime": 20, "actualQty": 200, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows_cfg_tact)
    tot = total_rows_of(res)
    check("CFG total avgTactTime is one row, not split by tact", len(tot) == 1, tot)
    check("CFG total avgTactTime sums actual to 300", tot and tot[0].get("totalActualQty") == 300, tot)
    check("CFG total avgTactTime has no avgTactTime column", tot and "avgTactTime" not in tot[0], tot)
except Exception as ex:
    check("CFG total avgTactTime", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = ["DJVN1"]
    rows_cfg_unknown = {"FAC01": [{"lineCode": "L1", "strangeQty": 7, "orderCount": 5, "actualQty": 100, "factoryCode": "FAC01"}], "DJVN1": [{"lineCode": "L1", "strangeQty": 9, "orderCount": 7, "actualQty": 200, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows_cfg_unknown)
    tot = total_rows_of(res)
    check("CFG total unknown numeric is one row, not split", len(tot) == 1, tot)
    check("CFG total unknown numeric sums actual to 300", tot and tot[0].get("totalActualQty") == 300, tot)
    check("CFG total unknown numeric has no strangeQty or orderCount", tot and "strangeQty" not in tot[0] and "orderCount" not in tot[0], tot)
except Exception as ex:
    check("CFG total unknown numeric", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = ["DJVN1"]
    rows_cfg_year = {"FAC01": [{"lineCode": "L1", "year": 2025, "actualQty": 100, "factoryCode": "FAC01"}], "DJVN1": [{"lineCode": "L1", "year": 2026, "actualQty": 200, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows_cfg_year)
    # Year itself does not reach the total block in this harness: no production
    # template groups by year, and planner line aggregation drops it first.
    # What is observable here is that year is never summed; year being a
    # declared dimension is covered by the ratchet below, and the numeric
    # dimension lookup in the total block is the same code path as month.
    tot = total_rows_of(res)
    check("CFG total dimension year is never summed", all(r.get("year") not in (4050, 4051) for r in tot) and sum(r.get("totalActualQty") or 0 for r in tot) == 300, tot)
except Exception as ex:
    check("CFG total dimension year", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = ["DJVN1"]
    rows_cfg_month = {"FAC01": [{"lineCode": "L1", "planDate": "2025-01-15", "actualQty": 100, "factoryCode": "FAC01"}], "DJVN1": [{"lineCode": "L1", "planDate": "2025-02-15", "actualQty": 200, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN theo thang hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows_cfg_month)
    tot = total_rows_of(res)
    got = sorted((r.get("month"), r.get("totalActualQty")) for r in tot)
    # Planner fills the current month with a zero row, so the split is proven
    # by the two expected month rows being present and never merged into 300.
    check("CFG total dimension month splits by month", ("2025-01", 100.0) in got and ("2025-02", 200.0) in got and all(v != 300 for _, v in got), tot)
except Exception as ex:
    check("CFG total dimension month", False, "%s: %s" % (type(ex).__name__, ex))
try:
    import yaml as _yaml_cfg
    _onto_cfg = _yaml_cfg.safe_load(open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8"))
    _tpl_cfg = _yaml_cfg.safe_load(open(os.path.join(BACKEND, "app", "config", "templates.yaml"), encoding="utf-8"))
    _agg_cfg = set()
    for _tpl in (_tpl_cfg.get("templates") or []):
        for _agg in (_tpl.get("aggregates") or []):
            if isinstance(_agg, dict) and _agg.get("name"):
                _agg_cfg.add(str(_agg["name"]))
    _src_cfg = set()
    for _spec in ((_onto_cfg.get("metrics") or {}).values()):
        for _field in ((_spec or {}).get("source_fields") or []):
            _src_cfg.add(str(_field))
    _dim_cfg = set(str(x) for x in (_onto_cfg.get("dimension_fields") or []))
    # orderCount is the documented exception (see XONG): no honest metric home
    # in this scope, so the total block drops it instead of summing or splitting.
    _unclassified_cfg = _agg_cfg - _src_cfg - _dim_cfg - {"orderCount"}
    check("CFG ratchet every template aggregate is classified", not _unclassified_cfg, sorted(_unclassified_cfg))
    check("CFG ratchet avgTactTime maps to takt_time", "avgTactTime" in ((_onto_cfg["metrics"]["takt_time"] or {}).get("source_fields") or []), _onto_cfg["metrics"]["takt_time"])
    check("CFG ratchet dimension_fields keeps year and month", "year" in _dim_cfg and "month" in _dim_cfg, sorted(_dim_cfg))
except Exception as ex:
    check("CFG ratchet aggregates", False, "%s: %s" % (type(ex).__name__, ex))

# ------------------------------------------------------------------ V2 chain: 8 combinations
_unsup_line_v2 = _cau("multi_unsupported", "vi", names="do am (" + _cau("multi_reason_not_recognized", "vi") + ")")
try:
    RIGHTS[0] = []
    res = ask("san luong va do am hom nay", "san luong", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", unclear=["do am"])
    body = res.get("body") or {}
    data = (body.get("planner_result") or {}).get("data") or []
    check("V2 chain unsup+data+no note answers with data", len(data) > 0, data)
    check("V2 chain unsup+data+no note names unsupported", _unsup_line_v2 in text_all(res), text_all(res)[:400])
except Exception as ex:
    check("V2 chain 1", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = ["DJVN1"]
    res = ask("san luong TMS va DJVN va do am hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], unclear=["do am"])
    body = res.get("body") or {}
    data = (body.get("planner_result") or {}).get("data") or []
    check("V2 chain unsup+data+note answers with data", len(data) > 0, data)
    check("V2 chain unsup+data+note names unsupported", _unsup_line_v2 in text_all(res), text_all(res)[:400])
    check("V2 chain unsup+data+note names factories", "TMS" in text_all(res) and "DJVN" in text_all(res), text_all(res)[:400])
except Exception as ex:
    check("V2 chain 2", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = []
    res = ask("san luong va do am hom nay", "san luong", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", unclear=["do am"], empty=True)
    body = res.get("body") or {}
    check("V2 chain unsup+no data+no note early return", (body.get("planner_result") or {}).get("data") == [] and body.get("chat_text") == _unsup_line_v2, body.get("chat_text"))
except Exception as ex:
    check("V2 chain 3", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = ["DJVN1"]
    res = ask("san luong TMS va DJVN va do am hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], unclear=["do am"], empty=True)
    body = res.get("body") or {}
    check("V2 chain unsup+no data+note early return", (body.get("planner_result") or {}).get("data") == [] and _unsup_line_v2 in (body.get("chat_text") or "") and "TMS" in (body.get("chat_text") or "") and "DJVN" in (body.get("chat_text") or ""), body.get("chat_text"))
except Exception as ex:
    check("V2 chain 4", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = []
    res = ask("san luong hom nay", "san luong", "san_luong", ["actual_production_qty"], [], "hom nay", "bat")
    body = res.get("body") or {}
    data = (body.get("planner_result") or {}).get("data") or []
    check("V2 chain no unsup+data+no note answers with data", len(data) > 0, data)
    check("V2 chain no unsup+data+no note has no unsupported line", "Chưa trả được" not in text_all(res), text_all(res)[:400])
except Exception as ex:
    check("V2 chain 5", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = ["DJVN1"]
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"])
    body = res.get("body") or {}
    data = (body.get("planner_result") or {}).get("data") or []
    check("V2 chain no unsup+data+note answers with data", len(data) > 0, data)
    check("V2 chain no unsup+data+note names factories", "TMS" in text_all(res) and "DJVN" in text_all(res), text_all(res)[:400])
except Exception as ex:
    check("V2 chain 6", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = []
    res = ask("san luong hom nay", "san luong", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", empty=True)
    check("V2 chain no unsup+no data+no note is not an early return", res["status"] == 200 and "Chưa trả được" not in text_all(res), text_all(res)[:400])
except Exception as ex:
    check("V2 chain 7", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = ["DJVN1"]
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], empty=True)
    body = res.get("body") or {}
    check("V2 chain no unsup+no data+note is not an early return", res["status"] == 200 and (body.get("planner_result") or {}).get("data") == [] and bool((body.get("chat_text") or "").strip()), body.get("chat_text"))
except Exception as ex:
    check("V2 chain 8", False, "%s: %s" % (type(ex).__name__, ex))

# ------------------------------------------------------------------ V3 ratchet: total block reads rollup, no hardcoded names
try:
    import re as _re_v3
    import yaml as _yaml_v3
    _src_v3 = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
    _begin_v3 = _src_v3.index("# MUSE-51-G3-V3 total begin")
    _end_v3 = _src_v3.index("# MUSE-51-G3-V3 total end", _begin_v3)
    _block_v3 = _src_v3[_begin_v3:_end_v3].lower()
    _tokens_v3 = set(_re_v3.split(r"[^a-z0-9_]+", _block_v3))
    _banned_v3 = {"plan_qty", "actual_production_qty", "defect_count", "good_qty", "yield_rate", "variance_qty", "plan_attainment_percent", "defect_percent", "defect_ppm", "productivity_per_hour", "availability_rate", "performance_rate", "quality_rate", "oee", "loss_minutes", "downtime_hours", "total_loss_qty", "scrap_qty", "avg_cycle_time", "takt_time"}
    check("V3 ratchet total block has no hardcoded metric name", not (_tokens_v3 & _banned_v3), sorted(_tokens_v3 & _banned_v3))
    check("V3 ratchet total block has no hardcoded unit string", not any(s in _block_v3 for s in ("pcs", "minutes", "hours", "seconds", "percent")), _block_v3[:200])
    check("V3 ratchet total block reads metrics and rollup from config", '"metrics"' in _block_v3 and '"rollup"' in _block_v3 and '"count"' in _block_v3 and "source_fields" in _block_v3 and '"unit"' not in _block_v3, _block_v3[:200])
    _onto_v3 = _yaml_v3.safe_load(open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8"))
    _metrics_v3 = _onto_v3.get("metrics") or {}
    check("V3 ratchet every ontology metric has a rollup in count or ratio", bool(_metrics_v3) and all((v or {}).get("rollup") in ("count", "ratio") for v in _metrics_v3.values()), {k: (v or {}).get("rollup") for k, v in _metrics_v3.items()})
except Exception as ex:
    check("V3 ratchet", False, "%s: %s" % (type(ex).__name__, ex))

# ------------------------------------------------------------------ G4 totals: ratio recomputed from summed counts
try:
    RIGHTS[0] = ["DJVN1"]
    rows_g4 = {"FAC01": [{"lineCode": "L1", "planQty": 200, "actualQty": 100, "factoryCode": "FAC01"}], "DJVN1": [{"lineCode": "L1", "planQty": 250, "actualQty": 200, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows_g4)
    tot = total_rows_of(res)
    check("G4 total recomputes attainment from summed counts", len(tot) == 1 and tot[0].get("plan_attainment_percent") == 66.67, tot)
    check("G4 total attainment is neither average nor sum", tot and tot[0].get("plan_attainment_percent") not in (65, 130, 65.0, 130.0), tot)
except Exception as ex:
    check("G4 total attainment", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = ["DJVN1"]
    rows_g4_missing = {"FAC01": [{"lineCode": "L1", "planQty": 200, "actualQty": 100, "factoryCode": "FAC01"}], "DJVN1": [{"lineCode": "L1", "actualQty": 200, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows_g4_missing)
    tot = total_rows_of(res)
    check("G4 total missing operand prints no ratio", len(tot) == 1 and "plan_attainment_percent" not in tot[0] and tot[0].get("totalActualQty") == 300, tot)
except Exception as ex:
    check("G4 total missing operand", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = ["DJVN1"]
    rows_g4_zero = {"FAC01": [{"lineCode": "L1", "planQty": 0, "actualQty": 100, "factoryCode": "FAC01"}], "DJVN1": [{"lineCode": "L1", "planQty": 0, "actualQty": 200, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows_g4_zero)
    tot = total_rows_of(res)
    check("G4 total zero denominator prints no ratio", len(tot) == 1 and "plan_attainment_percent" not in tot[0] and tot[0].get("totalActualQty") == 300, tot)
except Exception as ex:
    check("G4 total zero denominator", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = ["DJVN1"]
    rows_g4_defect = {"FAC01": [{"lineCode": "L1", "defectQty": 10, "actualQty": 100, "factoryCode": "FAC01"}], "DJVN1": [{"lineCode": "L1", "defectQty": 20, "actualQty": 200, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows_g4_defect)
    tot = total_rows_of(res)
    check("G4 total defect ratio from summed defect and actual", len(tot) == 1 and tot[0].get("defect_percent") == 10.0, tot)
except Exception as ex:
    check("G4 total defect ratio", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = ["DJVN1"]
    rows_g4_noformula = {"FAC01": [{"lineCode": "L1", "avg_cycle_time": 12.5, "availability_rate": 90, "performance_rate": 80, "oee": 70, "takt_time": 30, "planQty": 200, "actualQty": 100, "factoryCode": "FAC01"}], "DJVN1": [{"lineCode": "L1", "avg_cycle_time": 15.5, "availability_rate": 95, "performance_rate": 85, "oee": 75, "takt_time": 40, "planQty": 250, "actualQty": 200, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows_g4_noformula)
    tot = total_rows_of(res)
    check("G4 total formula-less ratio stays absent", len(tot) == 1 and all(k not in tot[0] for k in ("avg_cycle_time", "availability_rate", "performance_rate", "oee", "takt_time")), tot)
except Exception as ex:
    check("G4 total formula-less ratio", False, "%s: %s" % (type(ex).__name__, ex))
try:
    import re as _re_g4
    import yaml as _yaml_g4
    _src_g4 = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
    _begin_g4 = _src_g4.index("# MUSE-51-G3-V3 total begin")
    _end_g4 = _src_g4.index("# MUSE-51-G3-V3 total end", _begin_g4)
    _block_g4 = _src_g4[_begin_g4:_end_g4]
    _tokens_g4 = set(_re_g4.split(r"[^a-z0-9_]+", _block_g4.lower()))
    _banned_g4 = {"plan_qty", "actual_production_qty", "defect_count", "good_qty", "yield_rate", "variance_qty", "plan_attainment_percent", "defect_percent", "defect_ppm", "productivity_per_hour", "availability_rate", "performance_rate", "quality_rate", "oee", "loss_minutes", "downtime_hours", "total_loss_qty", "scrap_qty", "avg_cycle_time", "takt_time"}
    check("G4 ratchet total block has no hardcoded metric name", not (_tokens_g4 & _banned_g4), sorted(_tokens_g4 & _banned_g4))
    check("G4 ratchet total block reads formula and operands", '"formula"' in _block_g4 and '"depends_on"' in _block_g4 and '"ratio"' in _block_g4, _block_g4[:200])
    check("G4 ratchet total block has no hardcoded ratio arithmetic", "/" not in _block_g4 and "* 100" not in _block_g4, _block_g4[:200])
    _onto_g4 = _yaml_g4.safe_load(open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8"))
    _formulas_g4 = [str((v or {}).get("formula")) for v in ((_onto_g4.get("metrics") or {}).values()) if isinstance((v or {}).get("formula"), str) and (v or {}).get("formula")]
    check("G4 ratchet total block has no hardcoded formula string", bool(_formulas_g4) and not any(f in _block_g4 for f in _formulas_g4), _formulas_g4)
except Exception as ex:
    check("G4 ratchet", False, "%s: %s" % (type(ex).__name__, ex))

# ------------------------------------------------------------------ T1B: the has-note check builds no sentence
# Root-commit behaviour: both note sites first built the note lines in the request locale
# (_f51_note_cur = _f51_note_lines_mm(locale)) and only then tested the string. If building the
# lines raised for some locale, the check itself broke. The check must read the raw frame-plan
# data only; sentences are built solely through _ghi_cau_mm, as before.
try:
    import ast as _ast_t1b

    _src_t1b = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
    _tree_t1b = _ast_t1b.parse(_src_t1b)
    _has_note_t1b = [n for n in _ast_t1b.walk(_tree_t1b) if isinstance(n, _ast_t1b.FunctionDef) and n.name == "_f51_has_note"]
    check("T1B a data-only _f51_has_note helper exists", len(_has_note_t1b) == 1, len(_has_note_t1b))
    _seg_t1b = _ast_t1b.get_source_segment(_src_t1b, _has_note_t1b[0]) if _has_note_t1b else ""
    check("T1B _f51_has_note never builds a sentence (no builder, no catalogue, no locale)",
          bool(_seg_t1b) and "_f51_note_lines_mm" not in _seg_t1b and "ktl" not in _seg_t1b
          and "locale" not in _seg_t1b and "_ghi_cau_mm" not in _seg_t1b, _seg_t1b)
    check("T1B both note sites use the data-only check", _src_t1b.count("if _f51_has_note():") == 2,
          _src_t1b.count("if _f51_has_note():"))
    check("T1B the old build-then-test variable is gone", "_f51_note_cur" not in _src_t1b)
    check("T1B note lines are built only for the merged line and inside _ghi_cau_mm",
          _src_t1b.count("_f51_note_lines_mm(") == 5, _src_t1b.count("_f51_note_lines_mm("))  # G5 v2: +1 for the no-rows answer
except Exception as ex:
    check("T1B has-note source", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = ["DJVN1"]
    _calls_t1b = []
    _orig_cau_t1b = ktl.cau

    def _counting_cau_t1b(key, locale, **kw):
        _calls_t1b.append((key, locale))
        return _orig_cau_t1b(key, locale, **kw)

    ktl.cau = _counting_cau_t1b
    try:
        res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"])
    finally:
        ktl.cau = _orig_cau_t1b
    _title_calls_t1b = [c for c in _calls_t1b if c[0] == "frame_51_factory_title"]
    # Two titles per full build; the remaining builds are the merged unsup line (vi) and the
    # _ghi_cau_mm note (vi/en/ko). One extra vi build would be the old check at the note site.
    check("T1B two-factory ask answers 200", res["status"] == 200, res["status"])
    check("T1B note check builds no sentence (title built for vi merge + vi/en/ko notes only)",
          len(_title_calls_t1b) == 8 and sum(1 for c in _title_calls_t1b if c[1] == "vi") == 4, _title_calls_t1b)
    check("T1B vi note text is byte-identical to the templates",
          _cau("frame_51_factory_title", "vi", factory="TMS") in text_all(res)
          and _cau("frame_51_factory_title", "vi", factory="DJVN") in text_all(res), text_all(res)[:400])
except Exception as ex:
    check("T1B has-note counting", False, "%s: %s" % (type(ex).__name__, ex))

# ------------------------------------------------------------------ G5 missing factory: total only from >= 2 contributing factories
import hashlib  # noqa: E402

import httpx  # noqa: E402

_G5_REQ = httpx.Request("GET", "http://mes.invalid/x")
_G5_500 = httpx.HTTPStatusError("boom", request=_G5_REQ, response=httpx.Response(500, request=_G5_REQ))
_G5_TIMEOUT = httpx.ReadTimeout("slow", request=_G5_REQ)
_G5_ROWS = {"FAC01": [{"lineCode": "L1", "planQty": 200, "actualQty": 100, "factoryCode": "FAC01"}],
            "DJVN1": [{"lineCode": "L1", "planQty": 250, "actualQty": 200, "factoryCode": "DJVN1"}]}

# The reply follows the language of the question, so each locale asks in its own language.
_G5_QUESTION = {"vi": "san luong TMS va DJVN hom nay", "en": "production of TMS and DJVN today", "ko": "TMS 와 DJVN 오늘 생산량"}
_G5_PERIOD = {"vi": "hom nay", "en": "today", "ko": "오늘"}


def _g5_ask(loc, fail=None, rows=None):
    FAIL_BY_FACTORY[0] = fail
    try:
        return ask(_G5_QUESTION[loc], "tms", "san_luong", ["actual_production_qty"], [], _G5_PERIOD[loc], "bat",
                   factories=["TMS", "DJVN"], loc=loc, rows=rows)
    finally:
        FAIL_BY_FACTORY[0] = None


for _loc_g5 in ("vi", "en", "ko"):
    for _why_g5, _fail_g5, _rows_g5 in (("error", {"DJVN1": _G5_500}, _G5_ROWS),
                                        ("timeout", {"DJVN1": _G5_TIMEOUT}, _G5_ROWS),
                                        ("empty", None, {"FAC01": _G5_ROWS["FAC01"], "DJVN1": []})):
        _name_g5 = "G5 %s DJVN %s" % (_loc_g5, _why_g5)
        try:
            RIGHTS[0] = ["DJVN1"]
            res = _g5_ask(_loc_g5, _fail_g5, _rows_g5)
            _txt_g5 = text_all(res)
            _reason_g5 = "empty" if _why_g5 == "empty" else "error"
            _want_g5 = _cau("frame_51_total_missing", _loc_g5, factory="DJVN", reason=_cau("frame_51_total_missing_" + _reason_g5, _loc_g5))
            check(_name_g5 + " answers 200", res["status"] == 200, res["status"])
            check(_name_g5 + " keeps the TMS table", any(r.get("factoryCode") == "FAC01" for t in tables_of(res) for r in (t.get("rows") or []) if isinstance(r, dict)), tables_of(res))
            check(_name_g5 + " prints no total row", total_rows_of(res) == [], total_rows_of(res))
            check(_name_g5 + " note names the missing factory and reason", bool(_want_g5) and _want_g5 in _txt_g5, _txt_g5[:600])
        except Exception as ex:
            check(_name_g5, False, "%s: %s" % (type(ex).__name__, ex))

# Both factories contribute: chat text and total row stay byte-identical to the base 4f41f472.
try:
    RIGHTS[0] = ["DJVN1"]
    res = _g5_ask("vi", None, _G5_ROWS)
    _tot_g5 = total_rows_of(res)
    check("G5 full total unchanged", len(_tot_g5) == 1 and _tot_g5[0].get("totalActualQty") == 300, _tot_g5)
    _sha_g5 = hashlib.sha256(((res.get("body") or {}).get("chat_text") or "").encode("utf-8")).hexdigest()
    check("G5 full chat_text byte-identical to base", _sha_g5 == G5_BASE_SHA, _sha_g5)
    check("G5 full has no missing note", _cau("frame_51_total_missing", "vi", factory="DJVN", reason="") not in text_all(res) or not _cau("frame_51_total_missing", "vi", factory="DJVN", reason=""), text_all(res)[:400])
except Exception as ex:
    check("G5 full total", False, "%s: %s" % (type(ex).__name__, ex))

# ------------------------------------------------------------------ templates vi/en/ko
for loc, blocked_word, denied_word in (("vi", "chỉ có tới cấp", "không có quyền"), ("en", "only reaches", "do not have permission"), ("ko", "수준까지만", "권한이 없습니다")):
    blocked = _cau("frame_51_blocked", loc, metric="oee", level="line", parent="Line Alpha")
    denied = _cau("frame_51_no_permission", loc, factory="DJVN")
    title = _cau("frame_51_factory_title", loc, factory="DJVN")
    check("template %s blocked" % loc, blocked_word in blocked, blocked)
    check("template %s denied" % loc, denied_word in denied and "DJVN" in denied, denied)
    check("template %s factory title" % loc, "DJVN" in title, title)

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
