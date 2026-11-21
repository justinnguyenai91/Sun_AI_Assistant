# -*- coding: utf-8 -*-
"""KHOAN-412-TRUY-VET-V3 (7.5) — serial production-chain trace, chat acceptance.

Written BEFORE the contract wiring (CAN-S2 proposal A): a ticket whose object kind is
'serial' must reach the serial chain — ticket_adapter gives args ten='serial_no',
chieu='serial'; truy_vet_service then reads the warehouse through dw_reader.truy_vet_serial
(app/dw/truy_vet_serial, already accepted at the data layer) and answers with khung_tra_loi
tvs_* sentences, through POST /analyze with a fake selector ticket (E165: the real
ticket_adapter -> _validate path runs). Every MES turn must carry the USER's Bearer token
(BAI 54), never the service token.

Edge cases (spec 4.12, Nghiem thu 1), all on hand-written fake data (E54): TMS multi-station
with a station whose workforce uses another shift-code system; a night shift crossing
midnight; a scan outside shift hours on a day-only line; a scan day with no calendar (falls
back to the previous work day); a station with no equipment; a line with no calendar at all
(no shift, no worker named); a lot whose sequence exceeds the day's PO count (lot returned
unchanged plus the warning sentence); DJVN ASSB traced like TMS; DJVN line outside the
declared list -> the unsupported sentence; an unknown serial.

Run:  python tests/test_412_serial_trace.py   (from Backend). No Groq / MES / sun_dw / Redis.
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
USER_TOK = "tok412-Nguoi-Hoi-77cd"
SVC_TOK = "tok412-DichVu-0000"
API_KEY = "khoa-thu-412"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
    "DW_READER_PASSWORD": "Pw!412#x", "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": SVC_TOK,
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://x412:x@127.0.0.1:1/khong_co",
}
POP = ("DW_READ_TIMEOUT_S", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

import types as _types  # noqa: E402

# The package snapshot on this machine has no app/ai/groq_keys.py (it exists on the full
# tree); stub it like test_e138r3v4_analyze_e2e does so the app imports. The stub's
# chat_async is replaced below by the suite's own fake (any non-selector LLM call raises).
_stub = _types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: True


async def _stub_chat_async(payload, timeout=None, *a, **k):
    raise RuntimeError("412: groq stub — no LLM call expected")


def _stub_nope_sync(*a, **k):
    raise RuntimeError("412: groq stub — no sync LLM call expected")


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
        _sa(1, "FAC01", "ST-TMS-1", datetime(2026, 9, 5, 7, 10), "ST-A", "P1", "CA01", "26090502"),
        _sa(2, "FAC01", "ST-TMS-1", datetime(2026, 9, 5, 15, 20), "ST-B", "P2", "CA01", "26090502"),
        _sa(3, "FAC01", "ST-OTH-1", datetime(2026, 9, 5, 9, 0), "ST-A", "P1", "CA01", "26090501"),
        _sa(4, "FAC01", "ST-TMS-LECH", datetime(2026, 9, 5, 8, 0), "ST-A", "P1", "CA01", "26090509"),
        _sa(5, "FAC01", "ST-NIGHT-1", datetime(2026, 9, 6, 1, 0), "ST-N", "PN", "NL01", "26090501"),
        _sa(6, "FAC01", "ST-LATE-1", datetime(2026, 9, 5, 20, 0), "ST-A", "P1", "CA01", "26090501"),
        _sa(7, "FAC01", "ST-PREV-1", datetime(2026, 9, 6, 10, 0), "ST-A", "P1", "CA01", "26090502"),
        _sa(8, "FAC01", "ST-NOCAL-1", datetime(2026, 9, 5, 10, 0), "ST-X", "PX", "NC01", "26090501"),
        _sa(9, "DJVN1", "ST-DJ-1", datetime(2026, 9, 5, 9, 0), "ST-J1", "PJ1", "ASSB", "26090501"),
        _sa(10, "DJVN1", "ST-DJ-2", datetime(2026, 9, 5, 9, 0), "ST-J2", "PJ2", "XYZB", "26090501"),
    ],
    "prod_scan": [
        _ps(1, "FAC01", 101, 201, 11, 900), _ps(2, "FAC01", 102, 202, 11, 900),
        _ps(3, "FAC01", 101, 201, 11, 910), _ps(4, "FAC01", 101, 201, 11, 900),
        _ps(5, "FAC01", 103, 203, 12, 920), _ps(6, "FAC01", 101, 201, 11, 910),
        _ps(7, "FAC01", 101, 201, 11, 900), _ps(8, "FAC01", 104, 204, 13, 930),
        _ps(9, "DJVN1", 301, 401, 21, 950), _ps(10, "DJVN1", 302, 402, 23, 952),
    ],
    "pos": {
        900: {"po_no": "PO-S-900", "model_code": "MOD-T1", "line_code": "CA01", "date": D5},
        910: {"po_no": "PO-S-910", "model_code": "MOD-T1", "line_code": "CA01", "date": D5},
        920: {"po_no": "PO-S-920", "model_code": "MOD-N1", "line_code": "NL01", "date": D5},
        930: {"po_no": "PO-S-930", "model_code": "MOD-X1", "line_code": "NC01", "date": D5},
        950: {"po_no": "PO-S-950", "model_code": "MOD-J1", "line_code": "ASSB", "date": D5},
        952: {"po_no": "PO-S-952", "model_code": "MOD-J3", "line_code": "XYZB", "date": D5},
    },
    "equipment": [
        {"factory": "FAC01", "workstation_id": 101, "equipment_code": "EQ-A", "equipment_name": "May A"},
        {"factory": "FAC01", "workstation_id": 103, "equipment_code": "EQ-N", "equipment_name": "May N"},
        {"factory": "DJVN1", "workstation_id": 301, "equipment_code": "EQ-J1", "equipment_name": "May J1"},
    ],
    # CA01 has a calendar on D4/D5 only (none on D6); NL01 only the D5 night frame;
    # NC01 has no calendar at all.
    "calendar": [
        _cal("FAC01", 11, D4, "D001001", datetime(2026, 9, 4, 6, 0), datetime(2026, 9, 4, 14, 0)),
        _cal("FAC01", 11, D5, "D001001", datetime(2026, 9, 5, 6, 0), datetime(2026, 9, 5, 14, 0)),
        _cal("FAC01", 12, D5, "N001001", datetime(2026, 9, 5, 22, 0), datetime(2026, 9, 6, 6, 0)),
        _cal("DJVN1", 21, D5, "D001001", datetime(2026, 9, 5, 6, 0), datetime(2026, 9, 5, 14, 0)),
    ],
    "workforce": [
        {"factory": "FAC01", "process_id": 201, "work_date": D5, "shift_code": "D001001", "worker_code": "FAKE001", "worker_name": "Fake Worker One"},
        {"factory": "FAC01", "process_id": 201, "work_date": D5, "shift_code": "D001001", "worker_code": "FAKE002", "worker_name": "Fake Worker Two"},
        # process 202 is assigned that day only under another shift-code system
        {"factory": "FAC01", "process_id": 202, "work_date": D5, "shift_code": "X999", "worker_code": "FAKE777", "worker_name": "Fake Mismatch"},
        {"factory": "FAC01", "process_id": 203, "work_date": D5, "shift_code": "N001001", "worker_code": "FAKE009", "worker_name": "Fake Night"},
        {"factory": "DJVN1", "process_id": 401, "work_date": D5, "shift_code": "D001001", "worker_code": "FAKE101", "worker_name": "Fake Worker J1"},
    ],
}


def _joined():
    prod = {(p["factory"], p["scan_id"]): p for p in CORE["prod_scan"]}
    return [(s, prod[(s["factory"], s["scan_id"])]) for s in CORE["scan_all"]
            if (s["factory"], s["scan_id"]) in prod]


def _run(sql, params):
    """Execute one SQL string of the serial-trace library on CORE (tuples, SELECT order)."""
    p = list(params)
    if sql == tvse.sql_scans():
        rows = [(s, pr) for s, pr in _joined() if s["factory"] == p[0] and s["serial_no"] == p[1]]
        rows.sort(key=lambda sp: sp[0]["scan_time_vn"])
        return [(s["scan_time_vn"], pr["workstation_id"], s["workstation_code"], pr["process_id"],
                 s["process_code"], pr["line_id"], s["line_code"], pr["po_id"], s["lot_no"],
                 s["scan_type"]) for s, pr in rows]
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
        def _day(s):
            if "scan_time_vn" in sql:
                return s["scan_time_vn"].date()
            return (s["scan_time_vn"] - timedelta(hours=7)).date()
        hits = {pr["po_id"] for s, pr in _joined() if s["factory"] == p[0]
                and _day(s) == p[2]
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
    # 1. TMS multi-station: head, equipment of the station itself, both assigned workers listed
    out, t = _txt_serial("FAC01", "ST-TMS-1")
    check("1: TMS ok, head line/PO/model/lot", out["status"] == "ok"
          and (out["header"]["line_code"], out["header"]["po_code"], out["header"]["model_code"], out["header"]["lot_no"])
          == ("CA01", "PO-S-900", "MOD-T1", "26090502"), out.get("header"))
    check("1: steps in VN scan order", [b["workstation_code"] for b in out["steps"]] == ["ST-A", "ST-B"])
    check("1: text has PO/model/lot + equipment EQ-A + assigned-workers phrase + both workers",
          all(x in t for x in ("PO-S-900", "MOD-T1", "26090502", "EQ-A", "người được phân công vào công đoạn trong ca",
                               "Fake Worker One (FAKE001)", "Fake Worker Two (FAKE002)")), t)
    check("1: station without equipment says so", "trạm chưa gắn máy trong MES" in t, t)
    check("1: second station workforce under another shift-code system -> mismatch sentence, worker NOT named",
          "khác hệ mã ca" in t and "FAKE777" not in t and "Fake Mismatch" not in t, t)
    check("1: no lot warning when seq 2 <= day count 2", "không khớp số PO" not in t, t)
    rows = tvs.flatten_serial_chain(out, "vi")
    check("1: flat rows, one per step, section + worker list",
          len(rows) == 2 and all(r["section"] == tvs.SEC_SERIAL for r in rows)
          and rows[0]["workers"] == "Fake Worker One (FAKE001), Fake Worker Two (FAKE002)"
          and rows[1]["equipment_code"] is None, rows)
    json.dumps(rows)
    # 2. Night shift crossing midnight: scan 01:00 on D6 belongs to the D5 night shift
    out, t = _txt_serial("FAC01", "ST-NIGHT-1")
    ca = out["steps"][0]["shift"]
    check("2: night scan -> shift N001001 of work date D5", ca["shift"] == "N001001" and ca["work_date"] == "2026-09-05", ca)
    check("2: night worker named", "Fake Night (FAKE009)" in t and "ca N001001 (05/09/2026)" in t, t)
    # 3. Scan outside shift hours on a day-only line -> nearest earlier day shift of that day
    out, t = _txt_serial("FAC01", "ST-LATE-1")
    ca = out["steps"][0]["shift"]
    check("3: 20:00 scan -> day shift D001001, work date D5", ca["shift"] == "D001001" and ca["work_date"] == "2026-09-05", ca)
    # 4. Scan day has no calendar -> falls back to the previous work day
    out, t = _txt_serial("FAC01", "ST-PREV-1")
    ca = out["steps"][0]["shift"]
    check("4: D6 scan, calendar only to D5 -> work date D5", ca["work_date"] == "2026-09-05" and ca["shift"] == "D001001", ca)
    # 5/6. Line with no calendar at all -> no shift, no worker named; station has no equipment
    out, t = _txt_serial("FAC01", "ST-NOCAL-1")
    check("5: no calendar -> status no_calendar, 0 workers", out["steps"][0]["shift"]["worker_status"] == "no_calendar"
          and out["steps"][0]["shift"]["workers"] == [], out["steps"])
    check("5: text says the line has no shift calendar and names no shift/worker",
          "không có lịch ca quanh lúc quét" in t and "Fake" not in t and "ca D" not in t, t)
    check("5: station without equipment says so", "trạm chưa gắn máy trong MES" in t, t)
    # 7. Lot sequence above the day PO count -> lot unchanged + warning sentence
    out, t = _txt_serial("FAC01", "ST-TMS-LECH")
    check("7: lot_mismatch flagged (seq 9 > count 2)", out["header"]["lot_mismatch"] is True
          and out["header"]["lot_no"] == "26090509", out["header"])
    check("7: warning sentence with the lot as recorded", "26090509" in t and "không khớp số PO trong ngày" in t
          and "có thể đã sửa tay" in t, t)
    # 8. DJVN: ASSB traced like TMS; a line outside the declared list is unsupported
    out, t = _txt_serial("DJVN1", "ST-DJ-1")
    check("8: ASSB traced with its worker", out["status"] == "ok" and "Fake Worker J1 (FAKE101)" in t, t)
    out, t = _txt_serial("DJVN1", "ST-DJ-2")
    check("8: XYZB unsupported sentence with the reason", out["status"] == "unsupported"
          and "chưa hỗ trợ truy vết serial" in t and "tem box" in t, t)
    # 9. Unknown serial -> not-found sentence naming the serial and factory
    out, t = _txt_serial("FAC01", "ST-UNKNOWN-1")
    check("9: unknown serial sentence", out["status"] == "not_found"
          and "ST-UNKNOWN-1" in t and "TMS" in t and "FAC01" not in t, t)
    # 10. en / ko renderings carry the same facts
    out, te = _txt_serial("FAC01", "ST-TMS-1", "en")
    check("10: en has assigned-workers phrase + names", "workers assigned to the process in the shift" in te
          and "Fake Worker One (FAKE001)" in te, te)
    out, tk = _txt_serial("DJVN1", "ST-DJ-2", "ko")
    check("10: ko unsupported sentence", "지원하지 않습니다" in tk, tk)


# ----------------------------------------------------------------------------- dw_reader path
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
            out = asyncio.run(real_tv("FAC01", "ST-TMS-1"))
            check("dw: truy_vet_serial ok through the real reader", out["status"] == "ok"
                  and len(out["steps"]) == 2, out.get("status"))
            check("dw: every SQL run is in the serial whitelist",
                  bool(conn.sql) and all(s in dw_reader.TRUY_VET_SERIAL_SQL for s in conn.sql), conn.sql[:1])
            conn.sql = []
            for bad in (("TMS", "ST-TMS-1"), ("FAC01", "A\x00"), ("FAC01", "A" * 101), ("FAC01", "  ")):
                try:
                    asyncio.run(real_tv(*bad))
                    ok = False
                except dw_reader.DwUnavailable:
                    ok = True
                check("dw: bad input %r -> DwUnavailable" % (bad,), ok)
            check("dw: bad input ran 0 SQL", conn.sql == [])
        # E878: without any declaration the same call must raise
        # LOI_KHAI_BAO (pins E863 R4: a declaration error surfaces instead
        # of silently falling back to the default day start).
        try:
            asyncio.run(real_tv("FAC01", "ST-TMS-1"))
            ok = False
        except auth_plan.LOI_KHAI_BAO:
            ok = True
        check("dw: truy_vet_serial without khai raises LOI_KHAI_BAO", ok)
    finally:
        dw_reader._ket_noi = real_kn


# ----------------------------------------------------------------------------- contract (adapter)
def _ticket(loai=None, ma=None, nha_may=""):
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
    return t


def contract_part():
    # CAN-S2 proposal A: a serial object on a truy_vet ticket becomes the serial-chain args
    a = (ta.to_legacy_obj(_ticket("serial", "ST-TMS-1", "TMS")).get("args") or {})
    check("contract: serial ticket -> ma from the object", a.get("ma") == "ST-TMS-1", a)
    check("contract: serial ticket -> ten serial_no", a.get("ten") == "serial_no", a)
    check("contract: serial ticket -> chieu serial", a.get("chieu") == "serial", a)
    # the label / lot mappings of R5B stay untouched
    a = (ta.to_legacy_obj(_ticket("nhan", "LB-F", "TMS")).get("args") or {})
    check("contract: label ticket unchanged", a.get("ten") == "label_no" and a.get("chieu") == "nguoc", a)
    a = (ta.to_legacy_obj(_ticket("lo", "LOT-F", "TMS")).get("args") or {})
    check("contract: lot ticket unchanged", a.get("ten") == "lot_no" and a.get("chieu") == "xuoi", a)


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


async def fake_serial(factory, ma):
    DW_CALLS.append((factory, ma))
    return tvse.serial_chain(factory, _run, ma)


class Dem:
    groq = 0
    analysis = 0


async def fake_chat_async(payload, timeout=None, *a, **k):
    Dem.groq += 1
    raise RuntimeError("412: the serial trace must not call the LLM beyond the selector")




async def fake_analysis(**kw):
    Dem.analysis += 1
    raise RuntimeError("412: no generate_analysis on the serial trace")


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
    "truy vết serial ST-TMS-1": ("serial", "ST-TMS-1", "TMS"),
    "truy vết serial ST-DJ-2": ("serial", "ST-DJ-2", "DJVN"),
}


def selector_reply(q):
    if q in _PHIEU:
        loai, ma, nha_may = _PHIEU[q]
        return _ticket(loai, ma, nha_may)
    return fs.chat()


REAL = {"request": mes_gateway.request, "snapshot_date": dw_reader.snapshot_date,
        "serial": dw_reader.truy_vet_serial, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED,
        "analysis": synthesis.generate_analysis,
        "ctx": appmod.context_manager, "record": history.record_exchange,
        "route": llm_router.route_llm}


def install():
    mes_gateway.request = MES.request
    dw_reader.snapshot_date = fake_snapshot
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


def ask(text, factory="TMS"):
    ss._token_cache.clear()
    MES.reset()
    DW_CALLS.clear()
    Dem.groq = Dem.analysis = 0
    Ctx.saved = {}
    ctx = {"locale": "vi", "session_id": "412-v3", "mesToken": USER_TOK}
    if factory:
        ctx["factoryCode"] = factory
    r = goi_analyze(client, "/analyze", json={"input": text, "context": ctx},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def chat_part():
    code, body = ask("truy vết serial ST-TMS-1")
    t = str(body.get("chat_text") or "")
    check("e2e: HTTP 200 + serial chain answer", code == 200 and "Truy vết serial" in t
          and "PO-S-900" in t and "Fake Worker One (FAKE001)" in t, (code, t[:200]))
    check("e2e: warehouse read FAC01 / ST-TMS-1", DW_CALLS == [("FAC01", "ST-TMS-1")], DW_CALLS)
    check("e2e: rows are the serial steps", [r.get("section") for r in (body.get("planner_result") or {}).get("data") or []]
          == [tvs.SEC_SERIAL, tvs.SEC_SERIAL], body.get("planner_result"))
    auths = [a for _u, a in MES.checks + MES.fetches]
    check("e2e BAI54: every MES turn carries the USER Bearer, none the service token",
          bool(auths) and all(a == "Bearer " + USER_TOK for a in auths)
          and all(SVC_TOK not in a for a in auths), auths)
    check("e2e: 0 LLM beyond the selector", Dem.groq == 0 and Dem.analysis == 0, (Dem.groq, Dem.analysis))
    code, body = ask("truy vết serial ST-DJ-2", factory="DJVN")
    t = str(body.get("chat_text") or "")
    check("e2e DJVN: unsupported line sentence through /analyze", code == 200
          and "chưa hỗ trợ truy vết serial" in t and "XYZB" in t, (code, t[:200]))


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
