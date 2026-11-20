# -*- coding: utf-8 -*-
"""KHOAN-E780: intraday output grouped by process / work_station.
Expectations come from the brief, not from product code: the B08d fixture
(Backend/tests/fixtures/mes_production_result_b08d.json, a real MES probe)
shows every /production-result/details/search row carries flat string
fields 'process' and 'workstation'; sums below are hand-computed from the
mock rows in this file. No Groq / MES / DB / Redis. Run from Backend:
python3 tests/test_e780_sl_tram_ngay.py
"""
import asyncio
import io
import json
import logging
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-e780", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false", "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}), "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": "tok-e780-DichVu", "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://xe780:x@127.0.0.1:1/khong_co"}
os.environ.update(ENV)
for _k in ("HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(_k, None)
logging.disable(logging.CRITICAL)
from app.adapters import auth_plan  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import production_intraday as PI  # noqa: E402
from app.adapters.oee_service import SCAN_PATH, _Rows, get_oee_service  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import ticket_adapter  # noqa: E402

HANGUL = re.compile("[\uac00-\ud7af]")
VN = timezone(timedelta(hours=7))
D = date(2026, 10, 21)
NOW = datetime(2026, 10, 21, 10, 30, tzinfo=VN)
fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:300],))
    else:
        print("DAT ", name)


def run(coro):
    return asyncio.run(coro)


class Clock:
    real = gio_vn.bay_gio
    now = NOW

    @classmethod
    def on(cls, now=NOW):
        cls.now = now
        gio_vn.bay_gio = lambda n=None: cls.now if n is None else cls.real(n)

    @classmethod
    def off(cls):
        gio_vn.bay_gio = cls.real


def _utc(day, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(day.year, day.month, day.day, h, m, tzinfo=VN).astimezone(timezone.utc)


def seg(line, ca_ma, ca_ten, tu, den, day):
    a, b = _utc(day, tu), _utc(day, den)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": day.isoformat(), "state": "RUNNING", "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}}, "shift": {"code": ca_ma, "name": ca_ten}, "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"), "workTime": (b - a).total_seconds() / 60}


def lich_items():
    return [seg("L1", "D001001", "SHIFT 1", "05:00", "14:00", D), seg("L2", "D001001", "SHIFT 1", "07:00", "15:00", D)]


FINAL = "FINAL INSPECTION"
FINAL_WS = "FINAL INSPECTION CASE ASS'Y"
SMT = "SMT"
SMT_WS = "SMT LINE"


def scan(vn_hhmm, qty, line="L1", process=FINAL, ws=FINAL_WS, final="Y", day=D):
    h, m = int(vn_hhmm[:2]), int(vn_hhmm[3:5])
    t = datetime(day.year, day.month, day.day, h, m, tzinfo=VN).astimezone(timezone.utc)
    act = (day if (h, m) >= (6, 0) else day - timedelta(days=1)).isoformat()
    return {"factoryCode": "FAC01", "lineCode": line, "modelCode": "M1", "process": process, "workstation": ws, "serialQty": qty, "finalYn": final, "reflect": "Y", "productionTime": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "actualDate": act}


SCANS = [scan("05:30", 7), scan("06:00", 10), scan("07:00", 20, process=SMT, ws=SMT_WS), scan("08:00", 30, line="L2"), scan("09:00", 40, line="L2", process=SMT, ws=SMT_WS), scan("09:30", 5, final="N")]
# Hand-computed: 06:00 window -> FINAL 10+30=40, SMT 20+40=60, total 100
# (line L1 10+20=30, L2 30+40=70). dau_ca window adds the 05:30 scan:
# FINAL 47, SMT 60, total 107.

class Mes:
    def __init__(self, rows=None, lich=None):
        self.rows = SCANS if rows is None else rows
        self.lich = lich_items() if lich is None else lich
        self.calls = []

    async def fetch(self, factory, path, params, token=None):
        self.calls.append((path, dict(params), token))
        if path == "/work-calendar/search":
            return _Rows(self.lich)
        if path == SCAN_PATH:
            out = _Rows(r for r in self.rows if params["from"] <= r["actualDate"] <= params["to"] and (params.get("finalYn") is None or r.get("finalYn", "Y") == params["finalYn"]))
            out.truncated = 0
            return out
        return _Rows()

    def scan_calls(self):
        return [c for c in self.calls if c[0] == SCAN_PATH]

    def install(self):
        svc = get_oee_service()
        self._saved = svc._fetch_all
        svc._fetch_all = self.fetch
        return self

    def uninstall(self):
        get_oee_service()._fetch_all = self._saved


def window(start="dau_ca", end="bay_gio", detail="trong_ngay:dau_ca", phrase="s\u00e1ng gi\u1edd"):
    return {"start": start, "end": end, "day": D.isoformat(), "detail": detail, "phrase": phrase}


def run_tool(mes, args=None, locale="vi", text="", fac="TMS", now=NOW):
    mes.install()
    Clock.on(now)
    try:
        plan = {"filters": {"factoryCode": fac}, "args": args if args is not None else {"time_window": window()}, "text": text, "locale": locale}
        with auth_plan.nguoi_hoi({"mes_token": "tok-gia"}):
            try:
                r = run(PI.run(plan))
                return r.get("chat_text") or "", r.get("rows") or [], None
            except Exception as e:  # noqa: BLE001
                return (e.text(locale) if hasattr(e, "text") else ""), [], e
    finally:
        Clock.off()
        mes.uninstall()


def nums(text):
    return {int(x) for x in re.findall(r"\d+", re.sub(r"(?<=\d)[.,](?=\d{3}\b)", "", str(text)))}


def ticket(chia):
    return {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": ["actual_production_qty"], "chia_theo": [chia]}


def run_ticket(mes, chia, win, locale, question):
    """Ticket path: fake ticket -> to_legacy_obj -> adapter (GS E780)."""
    legacy = ticket_adapter.to_legacy_obj(ticket(chia))
    args = dict(legacy.get("args") or {})
    args["time_window"] = win
    return legacy, run_tool(mes, args=args, locale=locale, text=question)


Q_VI = "S\u1ea3n l\u01b0\u1ee3ng theo c\u00f4ng \u0111o\u1ea1n s\u00e1ng gi\u1edd th\u1ebf n\u00e0o?"
Q_EN = "How much output by process since this morning?"
Q_KO = "\uc624\ub298 \uc544\uce68\ubd80\ud130 \uacf5\uc815\ubcc4 \uc0dd\uc0b0\ub7c9\uc740?"
WIN_6H = window(start=D.isoformat() + "T06:00+07:00", detail="trong_ngay:gio", phrase="T\u1eeb 6h s\u00e1ng t\u1edbi gi\u1edd")

legacy, (txt, rows, exc) = run_ticket(Mes(), "process", window(), "vi", Q_VI)
check("E780-1 ticket process hom nay (dau_ca): FINAL 47 / SMT 60 / total 107", exc is None and rows and rows[0]["groups"] == {FINAL: 47, SMT: 60} and rows[0]["total"] == 107, (txt, rows, exc))
check("E780-1b ticket maps chia_theo process to args group_by processType", (legacy.get("args") or {}).get("group_by") == ["processType"], legacy.get("args"))

legacy, (txt, rows, exc) = run_ticket(Mes(), "process", WIN_6H, "vi", Q_VI)
check("E780-2 ticket process sang nay (06:00): FINAL 40 / SMT 60 / total 100", exc is None and rows and rows[0]["groups"] == {FINAL: 40, SMT: 60} and rows[0]["total"] == 100 and rows[0]["group_by"] == ["process"], (txt, rows, exc))
check("E780-2b answer text names both processes and the total", FINAL in txt and SMT in txt and 100 in nums(txt), txt)

legacy, (txt, rows, exc) = run_ticket(Mes(), "work_station", WIN_6H, "vi", Q_VI)
check("E780-3 ticket work_station sang nay: 40 / 60 / total 100", exc is None and rows and rows[0]["groups"] == {FINAL_WS: 40, SMT_WS: 60} and rows[0]["total"] == 100, (txt, rows, exc))
check("E780-3b ticket maps chia_theo work_station to args group_by work_station", (legacy.get("args") or {}).get("group_by") == ["work_station"], legacy.get("args"))

legacy, (txt, rows, exc) = run_ticket(Mes(), "process", WIN_6H, "en", Q_EN)
check("E780-4 ticket process en: same numbers, English text", exc is None and rows and rows[0]["groups"] == {FINAL: 40, SMT: 60} and not HANGUL.search(txt), (txt, rows, exc))

legacy, (txt, rows, exc) = run_ticket(Mes(), "process", WIN_6H, "ko", Q_KO)
check("E780-5 ticket process ko: same numbers, Korean text", exc is None and rows and rows[0]["groups"] == {FINAL: 40, SMT: 60} and bool(HANGUL.search(txt)), (txt, rows, exc))

txt, rows, exc = run_tool(Mes(), args={"time_window": WIN_6H, "group_by": ["line"]})
check("E780-6 group_by line still works: L1 30 / L2 70 / total 100", exc is None and rows and rows[0]["groups"] == {"L1": 30, "L2": 70} and rows[0]["total"] == 100, (txt, rows, exc))

m = Mes()
txt, rows, exc = run_tool(m, args={"time_window": WIN_6H, "group_by": ["shift"]})
check("E780-7 group_by shift still asks back, 0 scan calls", isinstance(exc, dss.HoiLai) and len(m.scan_calls()) == 0 and bool(txt.strip()) and not rows, (txt, exc))

m = Mes()
txt, rows, exc = run_tool(m, args={"time_window": WIN_6H, "group_by": ["process", "shift"]})
check("E780-8 group_by process+shift still asks back, 0 scan calls", isinstance(exc, dss.HoiLai) and len(m.scan_calls()) == 0 and not rows, (txt, exc))

t0 = datetime(2026, 10, 21, 6, 0, tzinfo=VN)
t1 = datetime(2026, 10, 21, 10, 30, tzinfo=VN)
# sum_window is pure: it does NOT filter finalYn (the MES fetch does that;
# G6-21 precedent counts a finalYn=N row here). So the 09:30 qty-5 row
# counts: FINAL 45, total 105 on the pure path, 100 through the adapter.
r = PI.sum_window(list(SCANS), t0, t1, ["process"])
check("E780-9 sum_window group_by process: FINAL 45 / SMT 60 / total 105", r == {"total": 105, "groups": {FINAL: 45, SMT: 60}}, r)
r = PI.sum_window(list(SCANS), t0, t1, ["work_station"])
check("E780-10 sum_window group_by work_station: 45 / 60 / total 105", r == {"total": 105, "groups": {FINAL_WS: 45, SMT_WS: 60}}, r)
r = PI.sum_window(list(SCANS) + [scan("09:15", 3, line="L2", process=SMT, ws=None)], t0, t1, ["work_station"])
check("E780-11 sum_window row without workstation groups as ?", r == {"total": 108, "groups": {FINAL_WS: 45, SMT_WS: 60, "?": 3}}, r)

txt, rows, exc = run_tool(Mes(), args={"time_window": WIN_6H, "group_by": ["processType"]})
check("E780-12 group_by processType (ticket spelling) works directly", exc is None and rows and rows[0]["groups"] == {FINAL: 40, SMT: 60}, (txt, rows, exc))

print("E780: %d/%d DAT" % (total - fails, total))
