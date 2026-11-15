# -*- coding: utf-8 -*-
"""KHOAN-76 V4 (7.6) — 'cung lo' trong chat: serial + pham_vi cung_lo -> cac
serial cung lo thay cho chuoi cong doan (4.12). Ticket co pham_vi cung_lo
(ticket_adapter:619 dat args['cung_lo']); truy_vet_service doc
dw_reader.truy_vet_same_lot (lot_of -> serials_in_lot + dem tong) va tra
loi bang khoa tvl_* moi trong khung_tra_loi (vi/en/ko). So dem True/None/
False dem trong code tu list; 'hien thi k/N' dung N la tong that
(count_serials_in_lot), khong phai so dong da cat; ghi chu notes dich qua
khoa, so giu nguyen; khong co lo / lo di dang -> cau co dinh; serial khong
thay -> tvs_not_found san co; khong cung_lo -> chuoi 4.12. Ky vong viet tay
theo de bai + luat lop du lieu V1-V3 (khong sao ma san pham). Fixture ten/ma
gia (E54). Chay: python tests/test_76_same_lot_chat.py (tu Backend).
Khong goi Groq / MES / sun_dw / Redis / DB.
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
import types as _types
from datetime import date, datetime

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
USER_TOK = "tok76v4-Nguoi-Hoi-91ab"
SVC_TOK = "tok76v4-DichVu-0000"
API_KEY = "khoa-thu-76v4"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
    "DW_READER_PASSWORD": "Pw!76v4#x", "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": SVC_TOK,
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://x76v4:x@127.0.0.1:1/khong_co",
}
POP = ("DW_READ_TIMEOUT_S", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)
_stub = _types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: True


async def _stub_chat_async(payload, timeout=None, *a, **k):
    raise RuntimeError("76v4: groq stub — no LLM call expected")


def _stub_nope_sync(*a, **k):
    raise RuntimeError("76v4: groq stub — no sync LLM call expected")


_stub.chat_async = _stub_chat_async
_stub.chat_sync = _stub_nope_sync
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.adapters import auth_plan  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import truy_vet_service as tvs  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.dw import truy_vet_lot as lot  # noqa: E402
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


D5 = date(2026, 9, 5)

# (factory, node_id, code, lot_no, model, line, po_no, well_formed) — gia.
NODES = [
    {"factory": "FAC01", "node_id": 101, "code": "S-T1", "lot_no": "26090501", "model": "MOD-A", "line": "L01", "po_no": "PO-A", "wf": True},
    {"factory": "FAC01", "node_id": 102, "code": "S-T2", "lot_no": "26090501", "model": "MOD-A", "line": "L01", "po_no": "PO-T1", "wf": True},
    {"factory": "FAC01", "node_id": 103, "code": "S-T3", "lot_no": "26090501", "model": "MOD-A", "line": "L01", "po_no": "PO-A", "wf": True},
    {"factory": "FAC01", "node_id": 104, "code": "S-T4", "lot_no": "26090501", "model": "MOD-A", "line": "L01", "po_no": "PO-A", "wf": True},
    {"factory": "FAC01", "node_id": 105, "code": "S-T5", "lot_no": "26090501", "model": "MOD-A", "line": "L01", "po_no": "PO-A", "wf": True},
    {"factory": "DJVN1", "node_id": 201, "code": "D-A1", "lot_no": "26090501", "model": "MOD-A", "line": "ASSB", "po_no": "PO-D1", "wf": True},
    {"factory": "DJVN1", "node_id": 202, "code": "D-A2", "lot_no": "26090501", "model": "MOD-A", "line": "ASSB", "po_no": "PO-D1", "wf": True},
    {"factory": "DJVN1", "node_id": 203, "code": "D-M1", "lot_no": "26090501", "model": "MOD-A", "line": "ASSB", "po_no": "PO-D2", "wf": True},
    {"factory": "DJVN1", "node_id": 204, "code": "D-X1", "lot_no": "26090501", "model": "MOD-A", "line": "GL01", "po_no": "PO-D1", "wf": True},
    {"factory": "FAC01", "node_id": 301, "code": "S-BAD", "lot_no": "BADLOT", "model": "MOD-A", "line": "L01", "po_no": "PO-A", "wf": False},
    {"factory": "FAC01", "node_id": 302, "code": "S-NOLOT", "lot_no": "", "model": "MOD-A", "line": "L01", "po_no": "PO-A", "wf": True},
]
# (factory, label_id) co dong loi serial; PO-T1 (1, qty 7), PO-D2 (3, qty 20) co loi dang ky theo model.
DEFECTS = {("FAC01", 101)}
MODEL_DEFECTS = {("FAC01", "PO-T1"): (1, 7), ("DJVN1", "PO-D2"): (3, 20)}
SCANS = {  # code -> (workstation, scan_time_vn)
    "S-T1": ("ST-A", datetime(2026, 9, 5, 7, 0)), "S-T2": ("ST-A", datetime(2026, 9, 5, 8, 0)),
    "S-T3": ("ST-A", datetime(2026, 9, 5, 9, 0)), "S-T4": ("ST-A", datetime(2026, 9, 5, 10, 0)),
    "S-T5": ("ST-A", datetime(2026, 9, 5, 11, 0)), "D-A1": ("ST-J", datetime(2026, 9, 5, 7, 0)),
    "D-A2": ("ST-J", datetime(2026, 9, 5, 8, 0)), "D-M1": ("ST-J", datetime(2026, 9, 5, 10, 0)),
    "D-X1": ("ST-J", datetime(2026, 9, 5, 9, 0)),
}

def _run(sql, params):
    """Execute one SQL string of the lot library on NODES (tuples, SELECT order)."""
    p = list(params)
    if sql == lot.sql_lot_of():
        for n in NODES:
            if n["factory"] == p[0] and n["code"] == p[1]:
                return [(n["factory"], n["code"], n["lot_no"], "label", n["model"],
                         D5 if n["wf"] and n["lot_no"] else None,
                         int(n["lot_no"][6:]) if n["wf"] and len(n["lot_no"]) > 6 else None,
                         n["wf"]) ]
        return []
    if sql == lot.sql_serials_in_lot():
        rows = [n for n in NODES if n["factory"] == p[0] and n["lot_no"] == p[1]
                and n["model"] == p[2]]
        rows.sort(key=lambda n: n["code"])
        out = []
        for n in rows[:p[3]]:
            ws, when = SCANS.get(n["code"], (None, None))
            mn, mq = MODEL_DEFECTS.get((n["factory"], n["po_no"]), (0, 0))
            out.append((n["code"], ws, when, (n["factory"], n["node_id"]) in DEFECTS,
                        n["line"], n["po_no"], mn, mq))
        return out
    if sql == lot.sql_count_serials_in_lot():
        return [(len([n for n in NODES if n["factory"] == p[0] and n["lot_no"] == p[1]
                       and n["model"] == p[2]]),)]
    raise AssertionError("SQL outside the lot library: %r" % (sql,))


def _build_out(fac, ma, limit=None):
    """Same dict shape dw_reader.truy_vet_same_lot returns, built from the real
    lot library over the fake warehouse (service part only; dw part tests the
    real reader separately)."""
    rec = lot.lot_of(fac, _run, ma)
    if rec is None:
        return {"status": "not_found", "factory": fac, "serial_no": ma}
    if not rec.get("lot_no"):
        return {"status": "no_lot", "factory": fac, "serial_no": ma, "lot": rec}
    if not rec.get("well_formed"):
        return {"status": "malformed", "factory": fac, "serial_no": ma, "lot": rec}
    data = lot.serials_in_lot(fac, _run, rec["lot_no"], rec["model_code"],
                              limit if limit is not None else lot.DEFAULT_LIMIT)
    return {"status": "ok", "factory": fac, "serial_no": ma, "lot": rec,
            "total": lot.count_serials_in_lot(fac, _run, rec["lot_no"], rec["model_code"]),
            "serials": data["serials"], "notes": data["notes"], "limit": data["limit"],
            "count": data["count"]}


def _txt_same_lot(fac, ma, loc="vi", limit=None):
    out = _build_out(fac, ma, limit)
    if out["status"] != "ok":
        e = tvs._same_lot_error_reply(out, ("serial_no", ma))
        return out, getattr(e, loc)
    return out, tvs.same_lot_answer_text(out, fac, date(2026, 10, 3), loc)


def service_part():
    # 1. TMS: 5 serials, True/None/False = 1/1/3, model note translated with numbers kept
    out, t = _txt_same_lot("FAC01", "S-T1")
    check("1: TMS ok + counts 1/1/3", out["status"] == "ok" and out["total"] == 5
          and "Tổng 5 serial trong lô: 1 có lỗi, 1 chưa xác định, 3 không lỗi." in t, t)
    check("1: TMS lists all 5 serials, no truncation line",
          all(c in t for c in ("S-T1", "S-T2", "S-T3", "S-T4", "S-T5")) and "Hiển thị" not in t, t)
    check("1: TMS model note in Vietnamese with count and qty",
          "PO PO-T1 có 1 lỗi đăng ký theo mã hàng (số lượng 7), không gắn cho từng serial." in t, t)
    rows = tvs.flatten_same_lot(out)
    check("1: rows are the lot section with station/time/defect",
          len(rows) == 5 and all(r.get("section") == tvs.SEC_LOT for r in rows)
          and rows[0].get("has_defect") is True and rows[1].get("has_defect") is None
          and rows[2].get("has_defect") is False and rows[0].get("last_workstation_code") == "ST-A"
          and rows[0].get("last_scan_time_vn") == "2026-09-05 07:00", rows[:1])
    # 2. Truncation: limit 2 of 5 -> 'hien thi 2/5', N is the real total, not the cut rows
    out2, t2 = _txt_same_lot("FAC01", "S-T1", limit=2)
    check("2: truncated list says 2/5", out2["total"] == 5 and len(out2["serials"]) == 2
          and "Hiển thị 2/5 serial." in t2 and "S-T3" not in t2, t2)
    # 3. DJVN: PO-D2 model defects -> None + note; GL01 line -> None + unsupported note
    out, t = _txt_same_lot("DJVN1", "D-M1")
    check("3: DJVN counts 0/2/2", out["status"] == "ok" and out["total"] == 4
          and "Tổng 4 serial trong lô: 0 có lỗi, 2 chưa xác định, 2 không lỗi." in t, t)
    check("3: DJVN model note with 3 and 20",
          "PO PO-D2 có 3 lỗi đăng ký theo mã hàng (số lượng 20), không gắn cho từng serial." in t, t)
    check("3: DJVN unsupported-line note in Vietnamese",
          "Line GL01 chưa hỗ trợ kiểm tra lỗi serial: chỉ có tem box ở Final, không có mapping box" in t, t)
    # 4. Malformed lot / no lot / unknown serial -> fixed sentences, no guessing
    out, t = _txt_same_lot("FAC01", "S-BAD")
    check("4: malformed lot fixed sentence names the lot",
          out["status"] == "malformed" and "BADLOT" in t and "không đúng định dạng" in t, t)
    out, t = _txt_same_lot("FAC01", "S-NOLOT")
    check("4: serial with no lot -> fixed sentence", out["status"] == "no_lot"
          and "S-NOLOT" in t and "không có lô" in t, t)
    out, t = _txt_same_lot("FAC01", "S-UNKNOWN")
    check("4: unknown serial -> tvs_not_found", out["status"] == "not_found"
          and "S-UNKNOWN" in t and "TMS" in t and "FAC01" not in t and "Không tìm thấy" in t, t)
    # 5. en + ko carry the same facts (one case each)
    out, te = _txt_same_lot("FAC01", "S-T1", "en")
    check("5: en counts + model note", "Total 5 serials in the lot: 1 defective, 1 unknown, 3 clean." in te
          and "PO PO-T1 has 1 model-registered defects (qty 7), not attributable to a serial." in te, te)
    out, tk = _txt_same_lot("DJVN1", "D-M1", "ko")
    check("5: ko counts + unsupported note", "총 4개" in tk and "불량 0개" in tk
          and "라인 GL01는 아직 시리얼 불량 검사를 지원하지 않습니다" in tk, tk)
    # 6. Wrong factory: a FAC01 serial is not visible from DJVN1
    out, t = _txt_same_lot("DJVN1", "S-T1")
    check("6: FAC01 serial not found from DJVN1", out["status"] == "not_found"
          and "S-T1" in t and "DJVN" in t and "DJVN1" not in t, t)


# ----------------------------------------------------------------------------- dw_reader path
class FakeConn:
    def __init__(self):
        self.sql = []

    async def fetch(self, sql, *params):
        self.sql.append(sql)
        return _run(sql, list(params))


def dw_part():
    real_fn = dw_reader.truy_vet_same_lot
    conn = FakeConn()
    real_kn = dw_reader._ket_noi

    @contextlib.asynccontextmanager
    async def fake_kn():
        yield conn

    dw_reader._ket_noi = fake_kn
    try:
        out = asyncio.run(real_fn("FAC01", "S-T1"))
        check("dw: truy_vet_same_lot ok through the real reader", out["status"] == "ok"
              and out["total"] == 5 and len(out["serials"]) == 5, out.get("status"))
        check("dw: every SQL run is in the same-lot whitelist",
              bool(conn.sql) and all(s in dw_reader.TRUY_VET_SAME_LOT_SQL for s in conn.sql), conn.sql[:1])
        check("dw: malformed + no-lot + not-found through the reader",
              asyncio.run(real_fn("FAC01", "S-BAD"))["status"] == "malformed"
              and asyncio.run(real_fn("FAC01", "S-NOLOT"))["status"] == "no_lot"
              and asyncio.run(real_fn("FAC01", "S-UNKNOWN"))["status"] == "not_found")
        conn.sql = []
        for bad in (("TMS", "S-T1"), ("FAC01", "A\x00"), ("FAC01", "A" * 101), ("FAC01", "  ")):
            try:
                asyncio.run(real_fn(*bad))
                ok = False
            except dw_reader.DwUnavailable:
                ok = True
            check("dw: bad input %r -> DwUnavailable" % (bad,), ok)
        check("dw: bad input ran 0 SQL", conn.sql == [])
    finally:
        dw_reader._ket_noi = real_kn


# ----------------------------------------------------------------------------- contract (adapter)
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
    a = (ta.to_legacy_obj(_ticket("serial", "S-T1", "TMS", True)).get("args") or {})
    check("contract: cung_lo ticket -> args cung_lo + serial chain args",
          a.get("cung_lo") == "cung_lo" and a.get("ma") == "S-T1"
          and a.get("ten") == "serial_no" and a.get("chieu") == "serial", a)
    a = (ta.to_legacy_obj(_ticket("serial", "S-T1", "TMS"))).get("args") or {}
    check("contract: plain serial ticket has no cung_lo", "cung_lo" not in a
          and a.get("ten") == "serial_no" and a.get("chieu") == "serial", a)

# ----------------------------------------------------------------------------- POST /analyze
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


async def fake_same_lot(factory, ma, limit=None):
    DW_CALLS.append(("same_lot", factory, ma))
    return _build_out(factory, ma, limit)


async def fake_serial(factory, ma):
    DW_CALLS.append(("serial", factory, ma))
    # KHOAN-412-DOC-V1: the serial lives in ONE fake warehouse (the lot library's),
    # so a both-factory search finds it in one place, like the real reader.
    if lot.lot_of(factory, _run, ma) is None:
        return {"status": "not_found", "factory": factory, "serial_no": ma, "code_kind": "serial_no",
                "header": None, "steps": [], "notes": []}
    return {"status": "ok", "factory": factory, "serial_no": ma, "code_kind": "serial_no",
            "header": {"line_code": "L01", "line_id": 11, "po_code": "PO-A",
                       "model_code": "MOD-A", "lot_no": "26090501", "lot_seq": 1,
                       "po_count": 1, "lot_mismatch": False},
            "steps": [{"scan_time_vn": datetime(2026, 9, 5, 7, 0), "workstation_id": 101,
                       "workstation_code": "ST-A", "process_id": 201, "process_code": "P1",
                       "line_code": "L01", "equipment": None, "shift": {}}], "notes": []}


class Dem:
    groq = 0
    analysis = 0


async def fake_chat_async(payload, timeout=None, *a, **k):
    Dem.groq += 1
    raise RuntimeError("76v4: the same-lot trace must not call the LLM beyond the selector")


async def fake_intent(query):
    return {"intent": "statistic", "source": "76v4"}


async def fake_analysis(**kw):
    Dem.analysis += 1
    raise RuntimeError("76v4: no generate_analysis on the same-lot trace")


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
    "cùng lô với serial S-T1 còn serial nào": ("serial", "S-T1", "TMS", True),
    "cùng lô với serial D-M1 còn serial nào": ("serial", "D-M1", "DJVN", True),
    "which other serials are in the same lot as serial S-T1": ("serial", "S-T1", "TMS", True),
    "시리얼 S-T1과 같은 로트의 다른 시리얼은?": ("serial", "S-T1", "TMS", True),
    "truy vết serial S-T1": ("serial", "S-T1", "TMS", False),
}


def selector_reply(q):
    if q in _PHIEU:
        loai, ma, nha_may, cung_lo = _PHIEU[q]
        return _ticket(loai, ma, nha_may, cung_lo)
    return fs.chat()


REAL = {"request": mes_gateway.request, "snapshot_date": dw_reader.snapshot_date,
        "same_lot": dw_reader.truy_vet_same_lot, "serial": dw_reader.truy_vet_serial,
        "has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async,
        "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
        "analysis": synthesis.generate_analysis, "ctx": appmod.context_manager,
        "record": history.record_exchange, "route": llm_router.route_llm,
        "token": auth_plan.token_nguoi_hoi}


def install():
    mes_gateway.request = MES.request
    dw_reader.snapshot_date = fake_snapshot
    dw_reader.truy_vet_same_lot = fake_same_lot
    dw_reader.truy_vet_serial = fake_serial
    auth_plan.token_nguoi_hoi = lambda: USER_TOK
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = fake_chat_async
    fs.install(selector_reply)
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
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
    auth_plan.token_nguoi_hoi = REAL["token"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.intent_parser.parse = REAL["parse"]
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


def ask(text, factory="TMS", locale="vi"):
    ss._token_cache.clear()
    MES.reset()
    DW_CALLS.clear()
    Dem.groq = Dem.analysis = 0
    Ctx.saved = {}
    ctx = {"locale": locale, "session_id": "76v4", "mesToken": USER_TOK}
    if factory:
        ctx["factoryCode"] = factory
    r = goi_analyze(client, "/analyze", json={"input": text, "context": ctx},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}

def chat_part():
    code, body = ask("cùng lô với serial S-T1 còn serial nào")
    t = str(body.get("chat_text") or "")
    check("e2e: HTTP 200 + same-lot answer", code == 200 and "cùng lô" in t
          and "26090501" in t and "Tổng 5 serial trong lô" in t, (code, t[:200]))
    # GS E244 / KHOAN-412-DOC-V1: no explicit factory in the ticket -> both warehouses
    # are searched (the request factoryCode is resent session state, not explicit).
    check("e2e: same-lot reader searched in both factories",
          DW_CALLS == [("same_lot", "FAC01", "S-T1"), ("same_lot", "DJVN1", "S-T1")], DW_CALLS)
    check("e2e: rows are the lot section",
          [r.get("section") for r in (body.get("planner_result") or {}).get("data") or []]
          == [tvs.SEC_LOT] * 5, body.get("planner_result"))
    check("e2e: 0 LLM beyond the selector", Dem.groq == 0 and Dem.analysis == 0, (Dem.groq, Dem.analysis))
    code, body = ask("cùng lô với serial D-M1 còn serial nào", factory="DJVN")
    t = str(body.get("chat_text") or "")
    check("e2e DJVN: model + unsupported notes through /analyze", code == 200
          and "PO PO-D2 có 3 lỗi đăng ký theo mã hàng (số lượng 20)" in t
          and "Line GL01 chưa hỗ trợ kiểm tra lỗi serial" in t, (code, t[:300]))
    code, body = ask("which other serials are in the same lot as serial S-T1", locale="en")
    t = str(body.get("chat_text") or "")
    check("e2e en: same facts in English", code == 200
          and "Total 5 serials in the lot: 1 defective, 1 unknown, 3 clean." in t, (code, t[:200]))
    code, body = ask("시리얼 S-T1과 같은 로트의 다른 시리얼은?", locale="ko")
    t = str(body.get("chat_text") or "")
    check("e2e ko: same facts in Korean", code == 200 and "총 5개" in t, (code, t[:200]))
    code, body = ask("truy vết serial S-T1")
    t = str(body.get("chat_text") or "")
    check("e2e: no cung_lo -> the 4.12 chain as before", code == 200
          and "Truy vết serial" in t and "ST-A" in t
          # GS E244 / KHOAN-412-DOC-V1: both warehouses searched, found in FAC01 only.
          and DW_CALLS == [("serial", "FAC01", "S-T1"), ("serial", "DJVN1", "S-T1")], (code, DW_CALLS, t[:200]))
    code, body = ask("cùng lô với serial S-T1 còn serial nào", factory="DJVN")
    t = str(body.get("chat_text") or "")
    # GS E244 / KHOAN-412-DOC-V1: a request factoryCode DJVN (resent by the frontend,
    # not named in this question) is not explicit -> the serial's own factory is used.
    check("e2e: request factoryCode not explicit -> serial's factory", code == 200
          and "26090501" in t and "TMS" in t and "FAC01" not in t and "Không tìm thấy" not in t, (code, t[:200]))



def run_part():
    """chay() directly (no selector / _validate in the way): the service reads
    args['cung_lo'] itself and picks the same-lot reader, or the chain without it."""
    async def _go(plan):
        ss._token_cache.clear()
        return await tvs.chay(plan)

    out = asyncio.run(_go({"filters": {"factoryCode": "TMS"},
                           "args": {"chieu": "serial", "ten": "serial_no", "ma": "S-T1", "cung_lo": "cung_lo"},
                           "locale": "vi"}))
    check("chay: cung_lo -> same-lot text + rows", "Tổng 5 serial trong lô" in out["chat_text"]
          and out["factory"] == "FAC01" and len(out["rows"]) == 5
          and all(r.get("section") == tvs.SEC_LOT for r in out["rows"]), out["chat_text"][:200])
    out = asyncio.run(_go({"filters": {"factoryCode": "TMS"},
                           "args": {"chieu": "serial", "ten": "serial_no", "ma": "S-T1"},
                           "locale": "vi"}))
    check("chay: no cung_lo -> the 4.12 chain", "Truy vết serial" in out["chat_text"]
          and len(out["rows"]) == 1 and out["rows"][0].get("section") == tvs.SEC_SERIAL, out["chat_text"][:200])
    try:
        asyncio.run(_go({"filters": {"factoryCode": "DJVN"},
                         "args": {"chieu": "serial", "ten": "serial_no", "ma": "S-T1", "cung_lo": "cung_lo"},
                         "locale": "vi"}))
        ok = False
    except tvs.TruyVetTraLoi as e:
        ok = "Không tìm thấy" in e.cau("vi") and "S-T1" in e.cau("vi")
    check("chay: wrong factory -> not found", ok)
    try:
        asyncio.run(_go({"filters": {"factoryCode": "TMS"},
                         "args": {"chieu": "serial", "ten": "serial_no", "ma": "S-BAD", "cung_lo": "cung_lo"},
                         "locale": "vi"}))
        ok = False
    except tvs.TruyVetTraLoi as e:
        ok = "BADLOT" in e.cau("vi") and "không đúng định dạng" in e.cau("vi")
    check("chay: malformed lot -> fixed sentence", ok)

def main():
    groq_keys.chat_async = fake_chat_async  # the stub's inner call for _fake_selector
    service_part()
    dw_part()
    contract_part()
    install()
    try:
        run_part()
        chat_part()
    finally:
        restore()
    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
