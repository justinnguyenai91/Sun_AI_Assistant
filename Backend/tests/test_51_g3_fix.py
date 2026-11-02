# -*- coding: utf-8 -*-
"""MUSE-51-G3-FIX acceptance for review findings N1-N4 (5.1 wiring).

Written BEFORE the fix, so it fails on the base commit. Fake MES only,
following tests/test_51_wiring.py and tests/test_51_review_probe.py:
a scripted LLM frame, a fake KG index, and a fake data adapter that
records one plan per MES run and can fail for one factory.

Run (from Backend): python3 tests/test_51_g3_fix.py
"""
import copy
import hashlib
import json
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
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:500],))


INDEX51 = {
    "FAC01": {
        "factory": "FAC01", "version": 1,
        "nodes": [
            {"node_type": "factory", "node_id": 1, "code": "FAC01", "name": "TMS", "aliases": []},
            {"node_type": "line", "node_id": 101, "code": "L1", "name": "Line Alpha", "aliases": []},
        ],
        "edges": [{"rel": "chua", "src_type": "factory", "src_id": 1, "dst_type": "line", "dst_id": 101}],
    },
    "DJVN1": {
        "factory": "DJVN1", "version": 1,
        "nodes": [
            {"node_type": "factory", "node_id": 2, "code": "DJVN1", "name": "DJVN", "aliases": []},
            {"node_type": "line", "node_id": 151, "code": "DJ1", "name": "Line Delta", "aliases": []},
        ],
        "edges": [{"rel": "chua", "src_type": "factory", "src_id": 2, "dst_type": "line", "dst_id": 151}],
    },
}
API_OF = {"TMS": "FAC01", "DJVN": "DJVN1"}
PLANS = []
RIGHTS = [[]]
ROWS_BY_FACTORY = [None]
ERR_BY_FACTORY = [None]


async def _fake_kg_index(factory, *a, **kw):
    idx = INDEX51.get(str(factory)) or INDEX51.get(API_OF.get(str(factory), ""))
    if idx is None:
        raise dw_reader.DwUnavailable("fake kg index: unknown factory %r" % (factory,))
    return copy.deepcopy(idx)


async def _fake_adapter(plan):
    PLANS.append(copy.deepcopy(plan))
    filters = plan.get("filters") if isinstance(plan, dict) else {}
    fac = (filters or {}).get("factoryCode") or (filters or {}).get("factory") or "?"
    err = (ERR_BY_FACTORY[0] or {}).get(str(fac))
    if err == "http500":
        import httpx as _httpx
        req = _httpx.Request("GET", "http://mes.invalid/production")
        raise _httpx.HTTPStatusError("fake MES 500", request=req, response=_httpx.Response(500, request=req))
    if err == "timeout":
        import httpx as _httpx
        req = _httpx.Request("GET", "http://mes.invalid/production")
        raise _httpx.ConnectTimeout("fake MES timeout", request=req)
    if err == "other":
        raise ValueError("fake other failure")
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


def _frame(tool, metrics, items, period, factories=None):
    khung = {"loai_cau": "data", "chi_so": metrics, "doi_tuong": items,
             "cum_ky_nguyen_van": period,
             "thoi_gian": {"kieu": "ky_lich", "nguyen_van": period, "don_vi": "ngay", "vi_tri": "nay"}}
    if factories is not None:
        khung["nha_may_nguyen_van"] = factories
    return {"kind": "data", "tool": tool, "args": {}, "khung": khung}


def ask(question, anchor, tool, metrics, items, period, flag, factories=None, fac="TMS", loc="vi", rows=None, err=None):
    LLM.xoa()
    LLM.dat(anchor, _frame(tool, metrics, items, period, factories))
    del PLANS[:]
    ROWS_BY_FACTORY[0] = rows
    ERR_BY_FACTORY[0] = err
    try:
        return hoi(question, loc=loc, fac=fac, khung=flag)
    finally:
        ROWS_BY_FACTORY[0] = None
        ERR_BY_FACTORY[0] = None


def text_all(res):
    body = res.get("body") or {}
    parts = [" ".join(str(body.get(k) or "") for k in ("chat_text", "analysis_text", "answer", "message"))]
    for b in (body.get("blocks") or []):
        if isinstance(b, dict) and b.get("type") == "text":
            parts.append(str(b.get("content") or ""))
    return "\n".join(parts)


def tables_of(res):
    return [b for b in ((res.get("body") or {}).get("blocks") or []) if isinstance(b, dict) and b.get("type") == "table"]


def total_rows_of(res):
    out = []
    for t in tables_of(res):
        for row in t.get("rows") or []:
            if isinstance(row, dict) and "factoryCode" not in row and "factory" not in row:
                out.append(row)
    return out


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


def answer_sha(res):
    body = res.get("body") or {}
    payload = {"chat_text": body.get("chat_text"), "blocks": body.get("blocks"),
               "planner_result": body.get("planner_result")}
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


_install_fakes()

# ------------------------------------------------------------------ N1: HQ denied
try:
    RIGHTS[0] = []
    res = ask("san luong toan cong ty hom nay", "toan cong ty", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["toan cong ty"])
    txt = text_all(res)
    want = _cau("frame_51_no_permission", "vi", factory="DJVN")
    check("N1 HQ rights for one factory answers 200", res["status"] == 200, res["status"])
    check("N1 HQ rights for one factory runs one plan", len(plan_factories()) == 1, plan_factories())
    check("N1 HQ denied factory is stated", bool(want) and want in txt, txt[:600])
    check("N1 HQ denied factory has no MES plan", "DJVN1" not in plan_factories(), plan_factories())
except Exception as ex:
    check("N1 HQ denied", False, "%s: %s" % (type(ex).__name__, ex))
try:
    RIGHTS[0] = ["DJVN1"]
    res = ask("san luong toan cong ty hom nay", "toan cong ty", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["toan cong ty"])
    txt = text_all(res)
    want = _cau("frame_51_no_permission", "vi", factory="DJVN")
    check("N1 HQ full rights runs two plans", len(plan_factories()) == 2, plan_factories())
    check("N1 HQ full rights states no denied factory", bool(want) and want not in txt, txt[:600])
except Exception as ex:
    check("N1 HQ permitted", False, "%s: %s" % (type(ex).__name__, ex))

# ------------------------------------------------------------------ N2: same metric, two source-field names
try:
    RIGHTS[0] = ["DJVN1"]
    rows = {"FAC01": [{"lineCode": "L1", "actualQty": 100, "factoryCode": "FAC01"}],
            "DJVN1": [{"lineCode": "L1", "qty": 200, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows)
    per = [r for t in tables_of(res) for r in t.get("rows") or [] if isinstance(r, dict) and r.get("factoryCode") == "DJVN1"]
    tot = total_rows_of(res)
    check("N2 DJVN table keeps qty as totalActualQty", bool(per) and per[0].get("totalActualQty") == 200, per)
    check("N2 total is 300", sum(r.get("totalActualQty") or 0 for r in tot) == 300, tot)
except Exception as ex:
    check("N2 two source names", False, "%s: %s" % (type(ex).__name__, ex))

# N2 same kind: every multi-name metric in the ontology, line and generic branches.
try:
    from app.adapters import mes_api_adapter as maa  # noqa: E402
    from app.planner.planner import Planner  # noqa: E402

    def _pl():
        return Planner(None, None, maa.ApiDataAdapter())

    _same_kind = [
        ("planQty", "totalPlanQty"), ("plan_qty", "totalPlanQty"), ("targetQty", "totalPlanQty"),
        ("target_qty", "totalPlanQty"), ("totalPlanQty", "totalPlanQty"),
        ("actualQty", "totalActualQty"), ("actual_qty", "totalActualQty"), ("serialQty", "totalActualQty"),
        ("serial_qty", "totalActualQty"), ("qty", "totalActualQty"), ("quantity", "totalActualQty"),
        ("totalActualQty", "totalActualQty"),
        ("defectQty", "totalDefectQty"), ("totalDefectQty", "totalDefectQty"), ("defect_qty", "totalDefectQty"),
        ("ngQty", "totalDefectQty"), ("ng_qty", "totalDefectQty"), ("defectCount", "totalDefectQty"),
        ("defect_count", "totalDefectQty"),
    ]
    for field, total_key in _same_kind:
        for gb, row in (("line", {"lineCode": "L1", field: 10}), (["line", "model"], {"lineCode": "L1", "modelCode": "M1", field: 10})):
            out = _pl()._response_phase([dict(row)], {"group_by": gb})
            data = out.get("data") or []
            check("N2 same kind %s via %s gives %s=10" % (field, gb, total_key), len(data) == 1 and data[0].get(total_key) == 10, data)
except Exception as ex:
    check("N2 same kind", False, "%s: %s" % (type(ex).__name__, ex))

# ------------------------------------------------------------------ N3: failed run error line names the factory
def _error_text(loc, question, period):
    RIGHTS[0] = ["DJVN1"]
    res = ask(question, "tms", "san_luong", ["actual_production_qty"], [], period, "bat",
              factories=["TMS", "DJVN"], loc=loc, err={"DJVN1": "http500"})
    return text_all(res)


try:
    txt = _error_text("vi", "san luong TMS va DJVN hom nay", "hom nay")
    check("N3 vi error line names DJVN and keeps 500", "(DJVN)" in txt and "500" in txt, txt[:800])
except Exception as ex:
    check("N3 vi", False, "%s: %s" % (type(ex).__name__, ex))
try:
    txt = _error_text("en", "production at TMS and DJVN today", "today")
    check("N3 en error line names DJVN and keeps 500", "(DJVN)" in txt and "500" in txt, txt[:800])
except Exception as ex:
    check("N3 en", False, "%s: %s" % (type(ex).__name__, ex))
try:
    # Korean wording with a Vietnamese question: this isolates the error-line
    # rendering from Korean factory parsing, which the review probe could
    # not reproduce for two factories (RA note G2).
    txt = _error_text("ko", "san luong TMS va DJVN hom nay", "hom nay")
    check("N3 ko error line names DJVN and keeps 500", "(DJVN)" in txt and "500" in txt, txt[:800])
except Exception as ex:
    check("N3 ko", False, "%s: %s" % (type(ex).__name__, ex))

# ------------------------------------------------------------------ N4: timeout must not leak the exception class name
def _timeout_text(loc, question, period):
    RIGHTS[0] = ["DJVN1"]
    res = ask(question, "tms", "san_luong", ["actual_production_qty"], [], period, "bat",
              factories=["TMS", "DJVN"], loc=loc, err={"DJVN1": "timeout"})
    return text_all(res)


_unreachable = {"vi": "Không kết nối được tới hệ thống MES", "en": "Cannot reach the MES", "ko": "연결할 수 없습니다"}
for _loc, _q, _p in (("vi", "san luong TMS va DJVN hom nay", "hom nay"),
                     ("en", "production at TMS and DJVN today", "today"),
                     ("ko", "san luong TMS va DJVN hom nay", "hom nay")):
    try:
        txt = _timeout_text(_loc, _q, _p)
        check("N4 %s timeout hides class name" % _loc, "ConnectTimeout" not in txt, txt[:800])
        check("N4 %s timeout uses the unreachable sentence" % _loc, _unreachable[_loc] in txt, txt[:800])
    except Exception as ex:
        check("N4 %s" % _loc, False, "%s: %s" % (type(ex).__name__, ex))

# N4 fallback: an unknown exception must not leak its class name either.
try:
    RIGHTS[0] = ["DJVN1"]
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat",
              factories=["TMS", "DJVN"], err={"DJVN1": "other"})
    txt = text_all(res)
    check("N4 fallback hides class name", "ValueError" not in txt, txt[:800])
    check("N4 fallback still names the factory", "(DJVN)" in txt, txt[:800])
except Exception as ex:
    check("N4 fallback", False, "%s: %s" % (type(ex).__name__, ex))

# ------------------------------------------------------------------ flags: tat vs bong byte equality
try:
    RIGHTS[0] = []
    res_tat = ask("san luong hom nay", "san luong", "san_luong", ["actual_production_qty"], [], "hom nay", "tat")
    res_bong = ask("san luong hom nay", "san luong", "san_luong", ["actual_production_qty"], [], "hom nay", "bong")
    check("flag bong answers equal tat byte for byte", answer_sha(res_bong) == answer_sha(res_tat), (answer_sha(res_tat), answer_sha(res_bong)))
except Exception as ex:
    check("flag tat vs bong", False, "%s: %s" % (type(ex).__name__, ex))

print("%s - %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)

