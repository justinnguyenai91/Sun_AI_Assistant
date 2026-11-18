# -*- coding: utf-8 -*-
"""KHOAN-M1-39 (B) 3.9: ticket phan biet dau_ca vs current_shift.

POST /analyze that, phieu gia bo chon (E165, _fake_selector + _ticket_plan),
lich ca + quet MES gia, gio co dinh. Ca 1 06:00-18:00, ca 2 18:00-06:00 hom sau.
Ky vong viet tay tu de-bai, khong sao code. Run: python tests/test_m1_39_current_shift.py (tu Backend).
"""
import asyncio
import io
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {
    "BACKEND": "groq", "API_KEYS": "khoa-thu-m139", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "DJVN": "http://mes-b.invalid"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_TOKEN": "tok-m139",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://m139:x@127.0.0.1:1/khong_co",
    "HIEU_CAU_THOI_GIAN": "bat",
}
os.environ.update(ENV)

from app import app as appmod  # noqa: E402
from app.planner import hieu_cau  # noqa: E402
from app.adapters import auth_plan, dem_serial_service as dss, oee_service  # noqa: E402
from app.ai import groq_keys, lich_ca, llm_router, synthesis  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from _goi_analyze import goi_analyze  # noqa: E402  (B111-t1: moi loi goi /analyze qua helper)
import _fake_selector as fs  # noqa: E402
import _ticket_plan as tp  # noqa: E402

VN = gio_vn.VN
UTC = timezone.utc
DAY = date(2026, 11, 2)
NEXT = date(2026, 11, 3)
FAILS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    print(("DAT  " if ok else "SAI  ") + name + ("" if ok else "  -> %r" % (detail,)))
    if not ok:
        FAILS.append(name)


def _utc(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN).astimezone(UTC)


def raw_seg(line, code, name, start, end, day):
    a, b = _utc(day, start), _utc(day, end)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": day.isoformat(), "state": "RUNNING",
            "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}},
            "shift": {"code": code, "name": name},
            "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


def std_segs(day):
    return [raw_seg("CA01", "D001001", "SHIFT 1", "06:00", "18:00", day),
            raw_seg("CA01", "D001002", "SHIFT 2", "18:00", "06:00", day)]


def scan_row(day, hhmm):
    t = _utc(day, hhmm)
    return {"productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "serialQty": 1,
            "process": "P1", "lineCode": "CA01"}


class FakeSvc:
    _defaults = {"TMS": {"factoryPks": "TMS-6"}}

    def __init__(self):
        self.rows = []
        self.loi_lich = False

    async def lich_hom_nay(self, routing, ngay, token=None, bao_loi=True):
        if self.loi_lich:
            return {"_loi": "mes"}
        return lich_ca.doan_tu_api(std_segs(ngay), ngay)

    async def _fetch_all(self, routing, path, params, token=None):
        return [dict(r) for r in self.rows]


SVC = FakeSvc()
ROWS_DAY = [scan_row(DAY, "17:00"), scan_row(DAY, "19:00"), scan_row(DAY, "20:00")]


async def _one_machine(*_a, **_k):
    return {"ma": "M1", "ten": "M1", "process_id": "P1", "so_may": 1}


def _frame(start, phrase):
    return {"kieu": "trong_ngay", "nguyen_van": phrase, "vi_tri": "nay",
            "bat_dau": start, "ket_thuc": "bay_gio"}


Q1 = "máy M1 từ đầu ca đến giờ đã quét bao nhiêu serial"
Q2 = "máy M1 từ sáng tới giờ đã quét bao nhiêu serial"
Q3 = "cho biết máy M1 từ đầu ca đến giờ quét được bao nhiêu serial"
Q6 = "how many serials has machine M1 scanned since the start of the shift"
Q4 = "máy M1 ca này đã quét bao nhiêu serial"
Q5 = "từ đầu ca đến giờ máy M1 quét được bao nhiêu serial"
Q7 = "how many serials has machine M1 scanned this shift"
PLANS = {
    Q1: fs.data("dem_serial", {"factory": "TMS"}, period=_frame("current_shift", "từ đầu ca đến giờ")),
    Q2: fs.data("dem_serial", {"factory": "TMS"}, period=_frame("dau_ca", "từ sáng tới giờ")),
    Q3: fs.data("dem_serial", {"factory": "TMS"}, period=_frame("dau_ca", "từ đầu ca đến giờ")),
    Q6: fs.data("dem_serial", {"factory": "TMS"}, period=_frame("current_shift", "since the start of the shift")),
    Q4: fs.data("dem_serial", {"factory": "TMS"}, period=_frame("current_shift", "ca này")),
    Q5: fs.data("dem_serial", {"factory": "TMS"}, period=_frame("current_shift", "từ đầu ca đến giờ")),
    Q7: fs.data("dem_serial", {"factory": "TMS"}, period=_frame("current_shift", "this shift")),
}

fs.install(lambda q: tp.to_ticket(PLANS.get(q)))
groq_keys.has_keys = lambda: True
appmod.intent_parser.parse = lambda query: {"intent": "statistic", "source": "m139"}
synthesis.generate_analysis = lambda **kw: "nhan xet gia"
llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
oee_service.get_oee_service = lambda: SVC
dss.giai_may = _one_machine
dss.kiem_ngay_args = lambda args: None
auth_plan.token_nguoi_hoi = lambda: None
CLIENT = TestClient(appmod.app, raise_server_exceptions=False)
KEY = os.environ["API_KEYS"]
REAL_BAY = gio_vn.bay_gio


def at(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN)


def run_case(code, question, now, rows, loi_lich=False):
    SVC.rows = list(rows)
    SVC.loi_lich = loi_lich
    gio_vn.bay_gio = lambda *a, **k: now
    try:
        r = goi_analyze(CLIENT, "/analyze", json={"input": question, "context": {
            "mesToken": "token-test-m139", "locale": "vi", "factoryCode": "TMS",
            "session_id": "m139-" + code}}, headers={"Authorization": "Bearer " + KEY})
        try:
            return r.status_code, r.json()
        except Exception:
            return r.status_code, {}
    finally:
        gio_vn.bay_gio = REAL_BAY


def row_of(body):
    data = ((body.get("planner_result") or {}).get("data") or [])
    return data[0] if data else {}


# (ma, cau, gio, hang, loi_lich, gio_tu, so_luot, ngay, chat_can_co)
CASES = [
    ("M39-01", Q1, at(DAY, "20:30"), ROWS_DAY, False, "18:00", 2, DAY.isoformat(), ["18:00", "SHIFT 2"]),
    ("M39-02", Q2, at(DAY, "20:30"), ROWS_DAY, False, "06:00", 3, DAY.isoformat(), ["06:00"]),
    ("M39-03", Q3, at(DAY, "20:30"), ROWS_DAY, False, "06:00", 3, DAY.isoformat(), ["06:00"]),
    ("M39-04", Q1, at(NEXT, "02:00"), ROWS_DAY + [scan_row(NEXT, "01:00")], False, "18:00", 3, DAY.isoformat(), ["18:00"]),
    ("M39-05", Q1, at(DAY, "20:30"), ROWS_DAY, True, "06:00", 3, DAY.isoformat(), ["06:00"]),
    ("M39-06", Q6, at(DAY, "20:30"), ROWS_DAY, False, "18:00", 2, DAY.isoformat(), ["18:00", "SHIFT 2"]),
    ("M39-09", Q4, at(DAY, "20:30"), ROWS_DAY, False, "18:00", 2, DAY.isoformat(), ["18:00", "SHIFT 2"]),
    ("M39-10", Q5, at(DAY, "20:30"), ROWS_DAY, False, "18:00", 2, DAY.isoformat(), ["18:00", "SHIFT 2"]),
    ("M39-11", Q7, at(DAY, "20:30"), ROWS_DAY, False, "18:00", 2, DAY.isoformat(), ["18:00", "SHIFT 2"]),
]

for code, q, now, rows, loi_lich, gio_tu, luot, ngay, chat_can in CASES:
    http, body = run_case(code, q, now, rows, loi_lich)
    row = row_of(body)
    chat = body.get("chat_text") or ""
    check(code + " http 200", http == 200, (http, str(body)[:200]))
    check(code + " window starts " + gio_tu,
          row.get("gio_tu") == gio_tu and row.get("ngay") == ngay, row)
    check(code + " count is " + str(luot), row.get("so_luot") == luot, row)
    check(code + " answer names " + "/".join(chat_can),
          all(s in chat for s in chat_can), chat[:200])

# M39-07: the time-frame validator follows the FRAME, not the sentence.
# A dau_ca frame stays dau_ca even when the sentence names a shift start
# (the post-LLM raw-sentence read is gone). Catches mutation 1.
_out = hieu_cau.kiem_khung_thoi_gian(
    {"kieu": "trong_ngay", "nguyen_van": "từ đầu ca đến giờ",
     "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "bay_gio"},
    "từ đầu ca đến giờ sản lượng")
check("M39-07 validator keeps frame dau_ca with shift phrase", _out.get("bat_dau") == "dau_ca", _out)
_out = hieu_cau.kiem_khung_thoi_gian(
    {"kieu": "trong_ngay", "nguyen_van": "từ đầu ca đến giờ",
     "ngay": {"vi_tri": "nay"}, "bat_dau": "current_shift", "ket_thuc": "bay_gio"},
    "từ đầu ca đến giờ sản lượng")
check("M39-07 validator keeps frame current_shift", _out.get("bat_dau") == "current_shift", _out)

# M39-08: dem_serial reads time_window.start directly (the reconcile path:
# args carry the ticket's tier-1 window, no frame in the plan). Catches
# mutation 3 (dem_serial stops reading time_window.start).
SVC.rows = list(ROWS_DAY)
SVC.loi_lich = False
gio_vn.bay_gio = lambda *a, **k: at(DAY, "20:30")
try:
    _out = asyncio.run(dss.chay({"filters": {"factoryCode": "TMS"},
                                 "args": {"time_window": {"start": "current_shift", "end": "bay_gio",
                                                          "day": DAY.isoformat(),
                                                          "detail": "trong_ngay:current_shift"}},
                                 "text": "may M1 tu dau ca den gio", "locale": "vi"}))
    _rows = _out.get("rows") or []
    check("M39-08 dem_serial reads time_window.start current_shift",
          bool(_rows) and _rows[0].get("so_luot") == 2 and _rows[0].get("gio_tu") == "18:00",
          (_rows, _out.get("chat_text", "")[:200]))
except Exception as _e:
    check("M39-08 dem_serial reads time_window.start current_shift", False, repr(_e))
finally:
    gio_vn.bay_gio = REAL_BAY

# M39-12 (E170, KHOAN-M1-39 V3): dem_serial follows the TICKET's dau_ca even
# when the sentence names a shift start. Restoring the pre-V1 read (dau_ca
# args + a shift-start phrase in the sentence -> current_shift) must turn
# this red: the window would start 18:00 with 2 scans, not 06:00 with 3.
# M39-03 catches the same mutation end to end; this one catches it at the
# service itself, where the removed read used to live.
SVC.rows = list(ROWS_DAY)
SVC.loi_lich = False
gio_vn.bay_gio = lambda *a, **k: at(DAY, "20:30")
try:
    _out = asyncio.run(dss.chay({"filters": {"factoryCode": "TMS"},
                                 "args": {"time_window": {"start": "dau_ca", "end": "bay_gio",
                                                          "day": DAY.isoformat(),
                                                          "detail": "trong_ngay:dau_ca"}},
                                 "text": "may M1 tu dau ca den gio", "locale": "vi"}))
    _rows = _out.get("rows") or []
    check("M39-12 dem_serial follows ticket dau_ca with shift phrase",
          bool(_rows) and _rows[0].get("so_luot") == 3 and _rows[0].get("gio_tu") == "06:00",
          (_rows, _out.get("chat_text", "")[:200]))
except Exception as _e:
    check("M39-12 dem_serial follows ticket dau_ca with shift phrase", False, repr(_e))
finally:
    gio_vn.bay_gio = REAL_BAY

print("%s — %d loi / %d ca" % ("DAT" if not FAILS else "HONG", len(FAILS), COUNT[0]))
sys.exit(1 if FAILS else 0)

