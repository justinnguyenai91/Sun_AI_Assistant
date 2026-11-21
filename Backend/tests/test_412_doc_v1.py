# -*- coding: utf-8 -*-
"""KHOAN-412-DOC-V1 — serial trace: mid-station scans + both-factory search.

Fake warehouse (hand-written, E54): serial A (FAC01) has 2 scans, the
mid-station one with NO fact_production_scan row and the final one with a
PO; serial B (DJVN1) has ONLY a mid-station scan (no production row, so no
PO); serial C exists in BOTH factories; serial D exists in neither.

Run:  python tests/test_412_doc_v1.py   (from Backend). No Groq / MES / sun_dw / Redis.
"""
import os as _os_ga, sys as _sys_ga  # helper for /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import contextlib
import io
import json
import logging
import os
import sys
from datetime import date, datetime, timedelta

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

PROD_TMS = "http://172.17.0.1:19083"
PROD_DJVN = "http://172.17.0.1:19084"
TEST_FAC = "http://113.test:9082"
TEST_DJVN = "http://113.test:9083"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "DJVN": PROD_DJVN, "DJVN1_PROD": PROD_DJVN,
         "FAC01": TEST_FAC, "FAC01_TEST": TEST_FAC, "FAC01_CLOUD": TEST_FAC,
         "DJVN1": TEST_DJVN, "DJVN1_TEST": TEST_DJVN, "DJVN1_CLOUD": TEST_DJVN}
USER_TOK = "tok412doc-Nguoi-Hoi-77cd"
SVC_TOK = "tok412doc-DichVu-0000"
API_KEY = "khoa-thu-412doc"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
    "DW_READER_PASSWORD": "Pw!412doc#x", "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": SVC_TOK,
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://x412doc:x@127.0.0.1:1/khong_co",
}
POP = ("DW_READ_TIMEOUT_S", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

import types as _types  # noqa: E402
_stub = _types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: True


async def _stub_chat_async(payload, timeout=None, *a, **k):
    raise RuntimeError("412doc: groq stub — no LLM call expected")


def _stub_nope_sync(*a, **k):
    raise RuntimeError("412doc: groq stub — no sync LLM call expected")


_stub.chat_async = _stub_chat_async
_stub.chat_sync = _stub_nope_sync
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import auth_plan  # noqa: E402
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import truy_vet_service as tvs  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.dw import truy_vet_serial as tvse  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
import _fake_selector as fs  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, info)


D4, D5, D6 = date(2026, 9, 4), date(2026, 9, 5), date(2026, 9, 6)


def _sa(scan_id, fac, serial, when, ws, pr, ln, lot):
    return {"scan_id": scan_id, "factory": fac, "serial_no": serial, "scan_time_vn": when,
            "workstation_code": ws, "process_code": pr, "line_code": ln, "lot_no": lot,
            "scan_type": "SERIAL"}


def _ps(scan_id, fac, ws_id, pr_id, ln_id, po):
    return {"scan_id": scan_id, "factory": fac, "workstation_id": ws_id, "process_id": pr_id,
            "line_id": ln_id, "po_id": po}


def _cal(fac, ln_id, day, shift, start, end):
    return {"factory": fac, "line_id": ln_id, "date": day, "shift": shift,
            "fixed_start_at": start, "fixed_end_at": end,
            "fixed_is_valid": True, "is_valid": True, "excluded": False, "process_id": None}

CORE = {
    "scan_all": [
        # A (FAC01): mid scan 101 has NO production row; final scan 102 has PO 900.
        _sa(101, "FAC01", "DOC-A", datetime(2026, 9, 5, 7, 10), "ST-MID", "P1", "CA01", "26090502"),
        _sa(102, "FAC01", "DOC-A", datetime(2026, 9, 5, 15, 20), "ST-FIN", "P2", "CA01", "26090502"),
        # B (DJVN1): ONLY a mid scan, no production row -> no PO.
        _sa(201, "DJVN1", "DOC-B", datetime(2026, 9, 5, 9, 0), "ST-MID2", "P9", "ASSB", "26090503"),
        # C exists in BOTH factories, each with a production row.
        _sa(301, "FAC01", "DOC-C", datetime(2026, 9, 5, 8, 0), "ST-C1", "P1", "CA01", "26090501"),
        _sa(302, "DJVN1", "DOC-C", datetime(2026, 9, 5, 8, 30), "ST-C2", "PJ1", "ASSB", "26090501"),
    ],
    "prod_scan": [
        _ps(102, "FAC01", 102, 202, 11, 900),
        _ps(301, "FAC01", 101, 201, 11, 910),
        _ps(302, "DJVN1", 301, 401, 21, 950),
    ],
    "pos": {
        900: {"po_no": "PO-S-900", "model_code": "MOD-T1", "line_code": "CA01", "date": D5},
        910: {"po_no": "PO-S-910", "model_code": "MOD-T1", "line_code": "CA01", "date": D5},
        950: {"po_no": "PO-S-950", "model_code": "MOD-J1", "line_code": "ASSB", "date": D5},
    },
    "equipment": [
        {"factory": "FAC01", "workstation_id": 102, "equipment_code": "EQ-FIN", "equipment_name": "May Fin"},
        {"factory": "FAC01", "workstation_id": 101, "equipment_code": "EQ-C1", "equipment_name": "May C1"},
        {"factory": "DJVN1", "workstation_id": 301, "equipment_code": "EQ-C2", "equipment_name": "May C2"},
    ],
    "calendar": [
        _cal("FAC01", 11, D4, "D001001", datetime(2026, 9, 4, 6, 0), datetime(2026, 9, 4, 14, 0)),
        _cal("FAC01", 11, D5, "D001001", datetime(2026, 9, 5, 6, 0), datetime(2026, 9, 5, 14, 0)),
        _cal("DJVN1", 21, D5, "D001001", datetime(2026, 9, 5, 6, 0), datetime(2026, 9, 5, 14, 0)),
    ],
    "workforce": [
        {"factory": "FAC01", "process_id": 202, "work_date": D5, "shift_code": "D001001", "worker_code": "FAKE002", "worker_name": "Fake Worker Two"},
        {"factory": "FAC01", "process_id": 201, "work_date": D5, "shift_code": "D001001", "worker_code": "FAKE001", "worker_name": "Fake Worker One"},
        {"factory": "DJVN1", "process_id": 401, "work_date": D5, "shift_code": "D001001", "worker_code": "FAKE101", "worker_name": "Fake Worker J1"},
    ],
}


def _left_joined():
    prod = {(p["factory"], p["scan_id"]): p for p in CORE["prod_scan"]}
    return [(s, prod.get((s["factory"], s["scan_id"]))) for s in CORE["scan_all"]]


def _run(sql, params):
    """Execute one SQL string of the serial-trace library on CORE (tuples, SELECT order).
    sql_scans is a LEFT JOIN: a scan without a production row still returns,
    with workstation_id / process_id / line_id / po_id None."""
    p = list(params)
    if "fact_scan_all_process" in sql and "fact_production_scan" in sql:
        # Simulate the JOIN the SQL string actually carries: INNER drops a scan
        # with no production row, LEFT keeps it with NULL ids.
        rows = [(s, pr) for s, pr in _left_joined() if s["factory"] == p[0] and s["serial_no"] == p[1]]
        if "INNER JOIN" in sql:
            rows = [(s, pr) for s, pr in rows if pr is not None]
        rows.sort(key=lambda sp: sp[0]["scan_time_vn"])
        return [(s["scan_time_vn"], pr["workstation_id"] if pr else None, s["workstation_code"],
                 pr["process_id"] if pr else None, s["process_code"],
                 pr["line_id"] if pr else None, s["line_code"],
                 pr["po_id"] if pr else None, s["lot_no"], s["scan_type"]) for s, pr in rows]
    if sql == tvse.sql_po_core():
        po = CORE["pos"].get(p[1])
        return [] if po is None else [(p[1], po["po_no"], po["model_code"], po["line_code"], po["date"])]
    if sql == tvse.sql_equipment():
        return [(e["workstation_id"], e["equipment_code"], e["equipment_name"]) for e in CORE["equipment"]
                if e["factory"] == p[0] and e["workstation_id"] in p[1]]
    if sql == tvse.sql_calendar():
        rows = [c for c in CORE["calendar"] if c["factory"] == p[0] and c["line_id"] == p[1]
                and p[2] <= c["date"] <= p[3]]
        return [(c["date"], c["shift"], c["fixed_start_at"], c["fixed_end_at"], c["fixed_is_valid"],
                 c["is_valid"], c["excluded"], c["line_id"], c["process_id"]) for c in rows]
    if sql == tvse.sql_workforce():
        rows = [w for w in CORE["workforce"] if w["factory"] == p[0] and w["process_id"] in p[1]
                and p[2] <= w["work_date"] <= p[3]]
        return [(w["process_id"], w["work_date"], w["shift_code"], w["worker_code"], w["worker_name"]) for w in rows]
    if "count(DISTINCT" in sql and "fact_production_order" in sql:
        hits = {pr["po_id"] for s, pr in _left_joined() if pr is not None and s["factory"] == p[0]
                and s["scan_time_vn"].date() == p[2]
                and CORE["pos"].get(pr["po_id"], {}).get("model_code") == p[1]}
        return [(len(hits),)]
    raise AssertionError("SQL outside the serial-trace library: %r" % (sql,))


def _txt_serial(fac, ma, loc="vi"):
    out = tvse.serial_chain(fac, _run, ma)
    if out["status"] != "ok":
        e = tvs._serial_error_reply(out, ("serial_no", ma))
        return out, getattr(e, loc)
    return out, tvs.serial_answer_text(out, fac, date(2026, 10, 3), loc)


def service_part():
    out, t = _txt_serial("FAC01", "DOC-A")
    check("A: ok, 2 steps in VN scan order incl. mid scan", out["status"] == "ok"
          and [b["workstation_code"] for b in out["steps"]] == ["ST-MID", "ST-FIN"], out.get("steps"))
    check("A: PO from the final scan, not the mid scan", out["header"]["po_code"] == "PO-S-900"
          and out["header"]["model_code"] == "MOD-T1" and out["header"]["lot_no"] == "26090502", out.get("header"))
    check("A: mid scan keeps its own codes, ids None; chain line id from the final scan",
          out["steps"][0]["workstation_id"] is None and out["steps"][0]["process_id"] is None
          and out["steps"][0]["workstation_code"] == "ST-MID" and out["header"]["line_id"] == 11,
          (out["steps"][0], out["header"]))
    check("A: mid scan still gets its shift from the chain line calendar",
          out["steps"][0]["shift"]["shift"] == "D001001", out["steps"][0]["shift"])
    check("A: text has PO + final station worker", "PO-S-900" in t and "Fake Worker Two (FAKE002)" in t, t)
    check("A: mid station without equipment says so", "trạm chưa gắn máy trong MES" in t, t)
    out, t = _txt_serial("DJVN1", "DOC-B")
    check("B: found, 1 mid step, no traceback", out["status"] == "ok" and len(out["steps"]) == 1
          and out["steps"][0]["workstation_code"] == "ST-MID2", out)
    check("B: PO is none (no production row)", out["status"] == "ok" and out["header"]["po_code"] is None
          and out["header"]["model_code"] is None, out.get("header"))
    check("B: text says there is no PO yet", "Chưa có PO" in t, t)
    out, _t = _txt_serial("FAC01", "DOC-C")
    check("C: found in FAC01", out["status"] == "ok" and (out.get("header") or {}).get("po_code") == "PO-S-910", out.get("header"))
    out, _t = _txt_serial("DJVN1", "DOC-C")
    check("C: found in DJVN1", out["status"] == "ok" and (out.get("header") or {}).get("po_code") == "PO-S-950", out.get("header"))
    out, _t = _txt_serial("FAC01", "DOC-D")
    check("D: not found in FAC01", out["status"] == "not_found", out)
    out, _t = _txt_serial("DJVN1", "DOC-D")
    check("D: not found in DJVN1", out["status"] == "not_found", out)


class FakeConn:
    def __init__(self):
        self.sql = []

    async def fetch(self, sql, *params):
        self.sql.append(sql)
        return _run(sql, list(params))


def dw_part():
    real_tv = dw_reader.truy_vet_serial
    conn = FakeConn()
    real_kn = dw_reader._ket_noi

    @contextlib.asynccontextmanager
    async def fake_kn():
        yield conn

    dw_reader._ket_noi = fake_kn
    try:
        # E878: the real reader reaches factory_day_start, which needs the
        # asker's token (BAI 54); declare the asker with the fake token
        # already used by the /analyze part of this suite.
        with auth_plan.nguoi_hoi({"mesToken": USER_TOK}):
            out = asyncio.run(real_tv("FAC01", "DOC-A"))
            check("dw: truy_vet_serial ok through the real reader, 2 steps",
                  out["status"] == "ok" and len(out["steps"]) == 2, out.get("status"))
            check("dw: every SQL run is in the serial whitelist (LEFT JOIN string included)",
                  bool(conn.sql) and all(s in dw_reader.TRUY_VET_SERIAL_SQL for s in conn.sql), conn.sql[:1])
    finally:
        dw_reader._ket_noi = real_kn


def _ticket(loai=None, ma=None, nha_may="", cung_lo=False):
    t = {"loai_cau": "du_lieu", "cong_cu": "truy_vet", "chi_so": [], "y_dinh": "",
         "nha_may": nha_may, "nha_may_nguyen_van": nha_may,
         "thoi_gian": {"kieu": "khong_co", "nguyen_van": "", "don_vi": "", "vi_tri": "",
                       "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "",
                       "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "",
                       "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
                       "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""},
         "doi_tuong": [], "pham_vi": [], "chia_theo": [],
         "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
         "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
         "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
         "tham_chieu": "khong", "thieu": [],
         "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": []}
    if loai is not None:
        t["doi_tuong"] = [{"loai": loai, "nguyen_van": ma}]
    if cung_lo:
        t["pham_vi"] = [{"khoa": "cung_lo", "gia_tri": "cung_lo", "nguyen_van": ""}]
    return t


def contract_part():
    a = (ta.to_legacy_obj(_ticket("serial", "DOC-A", "")).get("args") or {})
    check("contract: serial ticket without factory -> serial chain args, no factory",
          a.get("ma") == "DOC-A" and a.get("ten") == "serial_no" and a.get("chieu") == "serial"
          and not a.get("factory"), a)
    a = (ta.to_legacy_obj(_ticket("serial", "DOC-A", "", True)).get("args") or {})
    check("contract: same-lot ticket -> args cung_lo", a.get("cung_lo") == "cung_lo", a)


class Mes:
    def __init__(self):
        self.reset()

    def reset(self):
        self.checks = []
        self.fetches = []

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        auth = (headers or {}).get("Authorization") or ""
        if url.endswith(ss.TOKEN_CHECK_PATH) and (params or {}).get("size") == 1:
            self.checks.append((url, auth))
            return mes_gateway.CachedResponse(200, json.dumps(
                {"data": [{"material": {"code": "M1", "name": "m1"}, "currentQty": 1}]}))
        self.fetches.append((url, auth))
        return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


MES = Mes()
DW_CALLS = []


async def fake_snapshot(factory):
    return date(2026, 10, 3)


async def fake_serial(factory, ma):
    DW_CALLS.append((factory, ma))
    return tvse.serial_chain(factory, _run, ma)


async def fake_same_lot(factory, ma, limit=None):
    DW_CALLS.append(("same_lot", factory, ma))
    if factory == "FAC01" and ma == "DOC-A":
        return {"status": "ok", "factory": factory, "serial_no": ma,
                "lot": {"lot_no": "26090502", "model_code": "MOD-T1"}, "total": 2,
                "serials": [{"serial": "DOC-A", "last_workstation_code": "ST-FIN",
                             "last_scan_time_vn": datetime(2026, 9, 5, 15, 20), "has_defect": False},
                            {"serial": "DOC-A2", "last_workstation_code": "ST-FIN",
                             "last_scan_time_vn": datetime(2026, 9, 5, 15, 25), "has_defect": False}],
                "notes": [], "limit": 500, "count": 2}
    return {"status": "not_found", "factory": factory, "serial_no": ma}


class Dem:
    groq = 0
    analysis = 0


async def fake_chat_async(payload, timeout=None, *a, **k):
    Dem.groq += 1
    raise RuntimeError("412doc: the serial trace must not call the LLM beyond the selector")




async def fake_analysis(**kw):
    Dem.analysis += 1
    raise RuntimeError("412doc: no generate_analysis on the serial trace")


async def fake_record(**kw):
    return None


def fake_route(messages, *a, **kw):
    return "TRA LOI BANG CU GIA"


class Ctx:
    saved = {}

    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return dict(Ctx.saved)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None

    async def recent_turns(self, *a, **kw):
        return []


_PHIEU = {
    "trace serial DOC-A": ("serial", "DOC-A", "", False),
    "trace serial DOC-B": ("serial", "DOC-B", "", False),
    "trace serial DOC-B o DJVN": ("serial", "DOC-B", "DJVN", False),
    "trace serial DOC-C": ("serial", "DOC-C", "", False),
    "trace serial DOC-C o DJVN": ("serial", "DOC-C", "DJVN", False),
    "trace serial DOC-D": ("serial", "DOC-D", "", False),
    "serial nao cung lo voi serial DOC-A": ("serial", "DOC-A", "", True),
    "trace nhan LB-X": ("nhan", "LB-X", "", False),
}


def selector_reply(q):
    if q in _PHIEU:
        loai, ma, nha_may, cung_lo = _PHIEU[q]
        return _ticket(loai, ma, nha_may, cung_lo)
    return fs.chat()


REAL = {"request": mes_gateway.request, "snapshot_date": dw_reader.snapshot_date,
        "same_lot": dw_reader.truy_vet_same_lot, "serial": dw_reader.truy_vet_serial,
        "has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async,
        "ENABLED": ts.ENABLED,         "analysis": synthesis.generate_analysis, "ctx": appmod.context_manager,
        "record": history.record_exchange, "route": llm_router.route_llm}


def install():
    mes_gateway.request = MES.request
    dw_reader.snapshot_date = fake_snapshot
    dw_reader.truy_vet_same_lot = fake_same_lot
    dw_reader.truy_vet_serial = fake_serial
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = fake_chat_async
    fs.install(selector_reply)
    ts.ENABLED = True
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_record
    llm_router.route_llm = fake_route
    logging.getLogger().setLevel(logging.CRITICAL)


def restore():
    mes_gateway.request = REAL["request"]
    dw_reader.snapshot_date = REAL["snapshot_date"]
    dw_reader.truy_vet_same_lot = REAL["same_lot"]
    dw_reader.truy_vet_serial = REAL["serial"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    synthesis.generate_analysis = REAL["analysis"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


client = TestClient(appmod.app, raise_server_exceptions=False)


def ask(text, factory=None, session_factory=None):
    ss._token_cache.clear()
    MES.reset()
    DW_CALLS.clear()
    Dem.groq = Dem.analysis = 0
    Ctx.saved = {"factory_code": session_factory} if session_factory else {}
    ctx = {"locale": "vi", "session_id": "412-doc-v1", "mesToken": USER_TOK}
    if factory:
        ctx["factoryCode"] = factory
    r = goi_analyze(client, "/analyze", json={"input": text, "context": ctx},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def chat_part():
    code, body = ask("trace serial DOC-A")
    t = str(body.get("chat_text") or "")
    check("chat A: HTTP 200 + both stations + PO from final scan", code == 200
          and "ST-MID" in t and "ST-FIN" in t and "PO-S-900" in t, (code, t[:200]))
    check("chat A: both factories searched, FAC01 first", DW_CALLS == [("FAC01", "DOC-A"), ("DJVN1", "DOC-A")], DW_CALLS)
    check("chat A: 0 LLM beyond the selector", Dem.groq == 0 and Dem.analysis == 0, (Dem.groq, Dem.analysis))
    auths = [a for _u, a in MES.checks + MES.fetches]
    check("chat A BAI54: every MES turn carries the USER Bearer, none the service token",
          bool(auths) and all(a == "Bearer " + USER_TOK for a in auths)
          and all(SVC_TOK not in a for a in auths), auths)
    code, body = ask("trace serial DOC-B")
    t = str(body.get("chat_text") or "")
    check("chat B: found in DJVN1, 1 mid station, no PO yet", code == 200
          and "ST-MID2" in t and ("Chưa có PO" in t or "No PO for this serial" in t), (code, t[:200]))
    check("chat B: both factories searched", DW_CALLS == [("FAC01", "DOC-B"), ("DJVN1", "DOC-B")], DW_CALLS)
    code, body = ask("trace serial DOC-C")
    t = str(body.get("chat_text") or "")
    check("chat C: in both factories -> ask back which factory", code == 200
          and ("có ở các nhà máy" in t or "is in factories TMS, DJVN" in t) and "TMS" in t and "DJVN" in t, (code, t[:200]))
    check("chat C: both factories searched", DW_CALLS == [("FAC01", "DOC-C"), ("DJVN1", "DOC-C")], DW_CALLS)
    code, body = ask("trace serial DOC-C o DJVN")
    t = str(body.get("chat_text") or "")
    check("chat C DJVN: explicit factory -> DJVN1 only", code == 200 and "ST-C2" in t
          and DW_CALLS == [("DJVN1", "DOC-C")], (code, t[:200], DW_CALLS))
    code, body = ask("trace serial DOC-D")
    t = str(body.get("chat_text") or "")
    check("chat D: not found, naming both factories searched", code == 200
          and ("Không tìm thấy" in t or "No scan of serial" in t) and "TMS" in t and "DJVN" in t, (code, t[:200]))
    # 4-turn chain (aidev L3/L4): turn 2 asks a DJVN serial, turn 3 asks serial A
    # with no factory, turn 4 asks the same lot as A — the session factory (DJVN1)
    # must not decide either turn.
    code, body = ask("trace serial DOC-B o DJVN", factory="DJVN")
    t = str(body.get("chat_text") or "")
    check("chain turn 2: DJVN serial found in DJVN1", code == 200 and "ST-MID2" in t, (code, t[:200]))
    code, body = ask("trace serial DOC-A", session_factory="DJVN1")
    t = str(body.get("chat_text") or "")
    check("chain turn 3: serial A found in FAC01 despite session DJVN1", code == 200
          and "PO-S-900" in t and "Không tìm thấy" not in t, (code, t[:200]))
    check("chain turn 3: both factories searched", DW_CALLS == [("FAC01", "DOC-A"), ("DJVN1", "DOC-A")], DW_CALLS)
    code, body = ask("serial nao cung lo voi serial DOC-A", session_factory="DJVN1")
    t = str(body.get("chat_text") or "")
    check("chain turn 4: same lot as A is the FAC01 lot", code == 200
          and "26090502" in t and "DOC-A2" in t, (code, t[:200]))
    check("chain turn 4: same lot searched in both factories",
          DW_CALLS == [("same_lot", "FAC01", "DOC-A"), ("same_lot", "DJVN1", "DOC-A")], DW_CALLS)
    check("chain: 0 LLM beyond the selector", Dem.groq == 0 and Dem.analysis == 0, (Dem.groq, Dem.analysis))
    # The real frontend resends the factory named in turn 2 as request factoryCode
    # (App.jsx factoryCodes): that is not an explicit factory of this turn either.
    code, body = ask("trace serial DOC-A", factory="DJVN", session_factory="DJVN1")
    t = str(body.get("chat_text") or "")
    check("chain turn 3 UI-resent DJVN: serial A found in FAC01", code == 200
          and "PO-S-900" in t and "Không tìm thấy" not in t, (code, t[:200]))
    check("chain turn 3 UI-resent DJVN: both factories searched",
          DW_CALLS == [("FAC01", "DOC-A"), ("DJVN1", "DOC-A")], DW_CALLS)
    code, body = ask("serial nao cung lo voi serial DOC-A", factory="DJVN", session_factory="DJVN1")
    t = str(body.get("chat_text") or "")
    check("chain turn 4 UI-resent DJVN: same lot is the FAC01 lot", code == 200
          and "26090502" in t and "DOC-A2" in t, (code, t[:200]))
    code, body = ask("trace serial DOC-B", factory="TMS")
    t = str(body.get("chat_text") or "")
    check("UI-resent TMS: DJVN-only serial B still found in DJVN1", code == 200
          and "ST-MID2" in t, (code, t[:200]))
    code, body = ask("trace nhan LB-X")
    check("label without factory: still asks back for a factory", code == 200
          and body.get("needs_factory") is True, (code, body))


def main():
    groq_keys.chat_async = fake_chat_async  # the stub's inner call for _fake_selector
    service_part()
    dw_part()
    contract_part()
    install()
    try:
        chat_part()
    finally:
        restore()
    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    sys.exit(1 if fails else 0)


main()

