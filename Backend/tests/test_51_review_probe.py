# -*- coding: utf-8 -*-
"""MUSE-51-RA independent review probe for the 5.1 wiring (G3 + CFG).

Observational only: this probe does NOT assert right or wrong. It prints,
for each case, the input and the observed result, and it always ends with
the line "DAT \u2014 0 loi / N ca" (an em dash, written literally). It is NOT
registered in run_all. Fake MES only, following the harness style of
tests/test_51_wiring.py: a scripted LLM frame, a fake KG index (machine
M01 under line L1, station WS1), and a fake data adapter that records one
plan per MES run and can be told to fail for one factory (r2).

Cases: (r1) shadow flag byte equality with the off flag on 3 questions,
(r2) one of two factories failing with HTTP 500 / timeout, (r3) HQ with
rights for one factory only, (r4) the same metric under two different
source-field names, (r5) totals grouped by a date dimension key,
(r6) English and Korean repeats of (r1)/(r2), (r7) the off flag never
importing frame_scope (checked first, before any shadow/on turn).

Run (from Backend): python3 tests/test_51_review_probe.py
"""
import copy
import hashlib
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

total = 0
ROWS = []


def show(case, given, observed):
    global total
    total += 1
    line = "| %s | %s | %s |" % (case, given, observed)
    ROWS.append(line)
    print(line, flush=True)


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
ERR_BY_FACTORY = [None]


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
    err = (ERR_BY_FACTORY[0] or {}).get(str(fac))
    if err == "http500":
        import httpx as _httpx
        req = _httpx.Request("GET", "http://mes.invalid/production")
        raise _httpx.HTTPStatusError("fake MES 500", request=req, response=_httpx.Response(500, request=req))
    if err == "timeout":
        import httpx as _httpx
        req = _httpx.Request("GET", "http://mes.invalid/production")
        raise _httpx.ConnectTimeout("fake MES timeout", request=req)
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


def ask(question, anchor, tool, metrics, items, period, flag, factories=None, fac="TMS", loc="vi", rows=None, err=None):
    LLM.xoa()
    LLM.dat(anchor, _frame(tool, metrics, items, period, factories))
    del PLANS[:]
    del KG_CALLS[:]
    del LOG_RECORDS[:]
    ROWS_BY_FACTORY[0] = rows
    ERR_BY_FACTORY[0] = err
    try:
        return hoi(question, loc=loc, fac=fac, khung=flag)
    finally:
        ROWS_BY_FACTORY[0] = None
        ERR_BY_FACTORY[0] = None


def text_of(res):
    body = res.get("body") or {}
    return " ".join(str(body.get(k) or "") for k in ("chat_text", "analysis_text", "answer", "message"))


def text_all(res):
    parts = [text_of(res)]
    for b in ((res.get("body") or {}).get("blocks") or []):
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


def answer_sha(res):
    body = res.get("body") or {}
    payload = {"chat_text": body.get("chat_text"), "blocks": body.get("blocks"),
               "planner_result": body.get("planner_result")}
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def clip(text, n=280):
    return " ".join(str(text or "").split())[:n].replace("|", "/")


def run_case(case, given, fn):
    try:
        show(case, given, fn())
    except Exception as ex:
        show(case, given, "EXCEPTION %s: %s" % (type(ex).__name__, clip(ex, 160)))


_install_fakes()
print("| case | input | observed result |")
print("|---|---|---|")


# ------------------------------------------------------------------ r7: off flag, checked FIRST
def _r7():
    RIGHTS[0] = []
    ask("san luong hom nay", "san luong", "san_luong", ["actual_production_qty"], [], "hom nay", "tat")
    ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "tat", factories=["TMS", "DJVN"])
    ask("OEE may M01 hom nay", "m01", "oee", ["oee"], [{"loai": "may", "nguyen_van": "M01"}], "hom nay", "tat")
    mods = sorted(m for m in sys.modules if "frame_scope" in m)
    return "after 3 tat turns: 'app.planner.frame_scope' in sys.modules = %s; modules containing 'frame_scope': %s" % ("app.planner.frame_scope" in sys.modules, mods)


run_case("r7", "flag tat, 3 turns (1 factory, 2 factories, OEE at machine M01)", _r7)


# ------------------------------------------------------------------ r1: shadow vs off, byte equality
PERIOD_BY_LOC = {"vi": "hom nay", "en": "today", "ko": "\uc624\ub298"}


def _shadow_pair(question, anchor, tool, metrics, items, factories, rights, loc="vi"):
    RIGHTS[0] = list(rights)
    period = PERIOD_BY_LOC[loc]
    res_tat = ask(question, anchor, tool, metrics, items, period, "tat", factories=factories, loc=loc)
    sha_tat, plans_tat = answer_sha(res_tat), plan_factories()
    res_bong = ask(question, anchor, tool, metrics, items, period, "bong", factories=factories, loc=loc)
    sha_bong, plans_bong = answer_sha(res_bong), plan_factories()
    f51 = any("[F51]" in line for line in LOG_RECORDS)
    return ("status tat=%s bong=%s; sha tat=%s bong=%s; answers equal=%s; MES plans tat=%s bong=%s; "
            "tables tat=%d bong=%d; [F51] counts log in bong turn=%s"
            % (res_tat["status"], res_bong["status"], sha_tat, sha_bong, sha_tat == sha_bong,
               plans_tat, plans_bong, len(tables_of(res_tat)), len(tables_of(res_bong)), f51))


run_case("r1a", "flag bong vs tat, 1 factory: 'san luong hom nay'",
         lambda: _shadow_pair("san luong hom nay", "san luong", "san_luong", ["actual_production_qty"], [], None, []))
run_case("r1b", "flag bong vs tat, 2 factories (rights both): 'san luong TMS va DJVN hom nay'",
         lambda: _shadow_pair("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], ["TMS", "DJVN"], ["DJVN1"]))
run_case("r1c", "flag bong vs tat, question with machine: 'san luong may M01 hom nay'",
         lambda: _shadow_pair("san luong may M01 hom nay", "m01", "san_luong", ["actual_production_qty"], [{"loai": "may", "nguyen_van": "M01"}], None, []))


# ------------------------------------------------------------------ r2: one factory fails
def _error_case(kind, loc="vi", question="san luong TMS va DJVN hom nay", anchor="tms"):
    RIGHTS[0] = ["DJVN1"]
    res = ask(question, anchor, "san_luong", ["actual_production_qty"], [], PERIOD_BY_LOC[loc], "bat",
              factories=["TMS", "DJVN"], loc=loc, err={"DJVN1": kind})
    txt = text_all(res)
    return ("status=%s; MES plans=%s; tables=%d rows=%s; total rows=%s; text mentions DJVN=%s, '500'=%s; "
            "answer text: %s"
            % (res["status"], plan_factories(), len(tables_of(res)),
               clip([t.get("rows") for t in tables_of(res)], 200), clip(total_rows_of(res), 160),
               "DJVN" in txt, "500" in txt, clip(txt, 620)))


run_case("r2a", "flag bat, 2 factories, DJVN MES raises HTTP 500", lambda: _error_case("http500"))
run_case("r2b", "flag bat, 2 factories, DJVN MES raises timeout", lambda: _error_case("timeout"))


# ------------------------------------------------------------------ r3: HQ with rights for one factory
def _hq_case(rights):
    RIGHTS[0] = list(rights)
    res = ask("san luong toan cong ty hom nay", "toan cong ty", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["toan cong ty"])
    txt = text_all(res)
    perm = any(w in txt for w in ("quy\u1ec1n", "permission", "\uad8c\ud55c"))
    return ("status=%s; MES plans=%s (count=%d); tables=%d; total rows=%s; any permission wording=%s; answer text: %s"
            % (res["status"], plan_factories(), len(plan_factories()), len(tables_of(res)),
               clip(total_rows_of(res), 160), perm, clip(txt, 300)))


run_case("r3a", "flag bat, HQ / 'toan cong ty', rights = sentence factory only (no other factory granted)", lambda: _hq_case([]))
run_case("r3b", "flag bat, HQ / 'toan cong ty', rights = sentence factory + DJVN1", lambda: _hq_case(["DJVN1"]))


# ------------------------------------------------------------------ r4: same metric, two source-field names
def _r4():
    RIGHTS[0] = ["DJVN1"]
    rows = {"FAC01": [{"lineCode": "L1", "actualQty": 100, "factoryCode": "FAC01"}],
            "DJVN1": [{"lineCode": "L1", "qty": 200, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows)
    return ("status=%s; MES plans=%s; per-factory tables=%s; total rows=%s"
            % (res["status"], plan_factories(), clip([t.get("rows") for t in tables_of(res)], 900), clip(total_rows_of(res), 220)))


run_case("r4", "flag bat, same metric actual_production_qty: FAC01 returns column 'actualQty'=100, DJVN1 returns column 'qty'=200 (both declared in source_fields), same line L1", _r4)


# ------------------------------------------------------------------ r5: total grouped by date key
def _r5():
    RIGHTS[0] = ["DJVN1"]
    rows = {"FAC01": [{"lineCode": "L1", "planDate": "2025-01-15", "actualQty": 100, "factoryCode": "FAC01"},
                      {"lineCode": "L1", "planDate": "2025-02-15", "actualQty": 50, "factoryCode": "FAC01"}],
            "DJVN1": [{"lineCode": "L1", "planDate": "2025-01-15", "actualQty": 200, "factoryCode": "DJVN1"},
                      {"lineCode": "L1", "planDate": "2025-02-15", "actualQty": 70, "factoryCode": "DJVN1"}]}
    res = ask("san luong TMS va DJVN hom nay", "tms", "san_luong", ["actual_production_qty"], [], "hom nay", "bat", factories=["TMS", "DJVN"], rows=rows)
    return ("status=%s; MES plans=%s; per-factory tables=%s; total rows=%s"
            % (res["status"], plan_factories(), clip([t.get("rows") for t in tables_of(res)], 900), clip(total_rows_of(res), 320)))


run_case("r5", "flag bat, each factory returns 2 rows by planDate (2025-01-15 and 2025-02-15), same line L1", _r5)


# ------------------------------------------------------------------ r6: en / ko repeats of r1 and r2
run_case("r6a", "en, flag bong vs tat, 1 factory: 'production today'",
         lambda: _shadow_pair("production today", "production", "san_luong", ["actual_production_qty"], [], None, [], loc="en"))
run_case("r6b", "en, flag bong vs tat, 2 factories: 'production at TMS and DJVN today'",
         lambda: _shadow_pair("production at TMS and DJVN today", "tms", "san_luong", ["actual_production_qty"], [], ["TMS", "DJVN"], ["DJVN1"], loc="en"))
run_case("r6c", "ko, flag bong vs tat, 1 factory question",
         lambda: _shadow_pair("\uc624\ub298 \uc0dd\uc0b0\ub7c9", "\uc0dd\uc0b0\ub7c9", "san_luong", ["actual_production_qty"], [], None, [], loc="ko"))
run_case("r6d", "ko, flag bong vs tat, 2 factories question",
         lambda: _shadow_pair("TMS\uc640 DJVN \uc624\ub298 \uc0dd\uc0b0\ub7c9", "tms", "san_luong", ["actual_production_qty"], [], ["TMS", "DJVN"], ["DJVN1"], loc="ko"))
run_case("r6e", "en, flag bat, 2 factories, DJVN MES raises HTTP 500",
         lambda: _error_case("http500", loc="en", question="production at TMS and DJVN today", anchor="tms"))
run_case("r6f", "ko, flag bat, 2 factories, DJVN MES raises HTTP 500",
         lambda: _error_case("http500", loc="ko", question="TMS\uc640 DJVN \uc624\ub298 \uc0dd\uc0b0\ub7c9", anchor="tms"))

print("DAT \u2014 0 loi / %d ca" % total)
