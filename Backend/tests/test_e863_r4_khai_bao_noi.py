# -*- coding: utf-8 -*-
"""KHOAN-E863-R4-KHAI-BAO-NOI-V1: declaration errors surface at the four
auxiliary reads that R4 of test_bai54_v5 flags (BAI 54 v5, GS E863).

Each site used to swallow every exception, including the declaration-error
classes (LOI_KHAI_BAO), and fall back to old behaviour:
  (1) app.resolve_shift_for_question_async <- factory_day_start
  (2) dw_reader.truy_vet_serial <- factory_day_start
  (3) mes_api_adapter._dw_day_covered <- warehouse_day_marker
  (4) dem_serial_service.giai_khung (ISO start -> het_ca) <- lich_hom_nay
After the fix every LOI_KHAI_BAO class propagates to the caller, while
RuntimeError / OSError keep the old behaviour (no crash, old path). The
/analyze answer for a surfaced CanDangNhapMes is the standard B111
sentence, with no numbers (planner_result count 0).

Expectations are hand-written from the ticket; the fake calendars and SQL
rows are the same hand data test_e722 / test_e828 use. No network, no real
MES, no LLM, no DB.

Run: python3 tests/test_e863_r4_khai_bao_noi.py (from Backend).
"""
import asyncio
import contextlib
import io
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ENV = {
    "BACKEND": "groq", "API_KEYS": "khoa-thu-e863", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokE863-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://e863:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from app import app as appmod  # noqa: E402
from app.adapters import auth_plan  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import dw_reader, mes_api_adapter as maa, oee_service  # noqa: E402
from app.adapters import errors  # noqa: E402
from app.adapters.mes_token import TokenHong  # noqa: E402
from app.ai import lich_ca  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.dw import truy_vet_serial as tvse  # noqa: E402

LOI = [("ChuaKhaiNguoiHoi", auth_plan.ChuaKhaiNguoiHoi),
       ("TronNguoiHoi", auth_plan.TronNguoiHoi),
       ("TokenHong", TokenHong),
       ("CanDangNhapMes", auth_plan.CanDangNhapMes)]
FAILS = []
TOTAL = [0]


def check(name, cond, detail=""):
    TOTAL[0] += 1
    if not cond:
        FAILS.append(name)
        print("SAI:", name, "->", detail)


@contextlib.contextmanager
def patched(obj, name, value):
    old = getattr(obj, name)
    setattr(obj, name, value)
    try:
        yield
    finally:
        setattr(obj, name, old)


def expect_raise(cls, thunk):
    try:
        thunk()
    except Exception as e:  # noqa: BLE001 - the test records the raised type
        return type(e) is cls, repr(e)
    return False, "no exception raised"


def raising_fds(cls):
    async def _f(svc, routing, token=None):
        raise cls()
    return _f

# ------------------------------------------------------------ (1) app gate
PREV = date(2026, 11, 18)
DAY = date(2026, 11, 19)
Q_NIGHT = "s\u1ea3n l\u01b0\u1ee3ng ca \u0111\u00eam ng\u00e0y 18/11/2026 line MO01"
PLAN = {"kind": "data", "args": {}}


def row(shift, start, end, day=PREV, excluded=False):
    return {"factory_code": "FAC01", "line_id": "MO01", "process_id": None,
            "date": day.isoformat(), "shift": shift,
            "fixed_start_at": start, "fixed_end_at": end,
            "is_valid": True, "fixed_is_valid": True, "excluded": excluded}


CAL = [row("SHIFT 1", "2026-11-18 08:00", "2026-11-18 20:00"),
       row("SHIFT 2", "2026-11-18 20:00", "2026-11-19 06:00")]
BY_DATE = {PREV.isoformat(): CAL, DAY.isoformat(): [], "2026-11-17": []}


class CfgSvc:
    """Fake MES service: factory_start_hour answers like OeeService."""

    def __init__(self, hour="06:00"):
        self.hour = hour

    async def factory_start_hour(self, routing, token=None):
        return self.hour


def resolve_async(svc=None):
    real = appmod.load_shift_calendar_rows_async

    async def fake_loader(factory, line, work_date):
        return list(BY_DATE.get(str(work_date)[:10], []))

    appmod.load_shift_calendar_rows_async = fake_loader
    try:
        return asyncio.run(appmod.resolve_shift_for_question_async(
            Q_NIGHT, tool_plan=dict(PLAN, args={}), saved_ctx={}, factory_code="TMS",
            svc=svc, token="tok-e863"))
    finally:
        appmod.load_shift_calendar_rows_async = real


print("== (1) app gate <- factory_day_start ==")
for label, cls in LOI:
    with patched(dss, "factory_day_start", raising_fds(cls)):
        ok, detail = expect_raise(cls, lambda: resolve_async(svc=CfgSvc()))
    check("(1) app gate: %s surfaces" % label, ok, detail)
for label, cls in (("RuntimeError", RuntimeError), ("OSError", OSError)):
    with patched(dss, "factory_day_start", raising_fds(cls)):
        r = resolve_async(svc=CfgSvc())
    check("(1) app gate: %s keeps the old frame (ends 00:00 D+1)" % label,
          r["status"] == "ok" and r["frame"]["end"] == "2026-11-20T00:00:00", r)


# ------------------------------------------------------------ (2) dw trace
def _run(sql, params):
    """Execute one SQL string of the serial-trace library on hand data."""
    p = list(params)
    if sql == tvse.sql_scans():
        return [(datetime(2026, 11, 19, 7, 0), 101, "ST-A", 201, "P1", 11, "CA01", 900, "261118001", "scan")]
    if sql == tvse.sql_po_core():
        return [(900, "PO-E863", "MOD-E863", "CA01")]
    if sql == tvse.sql_po_count():
        return [(5,)]
    if sql == tvse.sql_equipment():
        return [(101, "EQ-A", "May A")]
    if sql == tvse.sql_calendar():
        rows = [(date(2026, 11, 18), "SHIFT 1", datetime(2026, 11, 18, 8, 0), datetime(2026, 11, 18, 20, 0), True, True, False, 11, None),
                (date(2026, 11, 18), "SHIFT 2", datetime(2026, 11, 18, 20, 0), datetime(2026, 11, 19, 6, 0), True, True, False, 11, None),
                (date(2026, 11, 19), "SHIFT 1", datetime(2026, 11, 19, 6, 0), datetime(2026, 11, 19, 14, 0), True, True, True, 11, None)]
        return [t for t in rows if p[2] <= t[0] <= p[3]]
    if sql == tvse.sql_workforce():
        return [(201, date(2026, 11, 18), "SHIFT 2", "W1", "An")]
    raise AssertionError("SQL outside the serial-trace library: %r" % (sql,))


class FakeConn:
    async def fetch(self, sql, *params):
        return _run(sql, list(params))


def trace_with(svc):
    real_kn = dw_reader._ket_noi
    real_get = oee_service.get_oee_service
    conn = FakeConn()

    @contextlib.asynccontextmanager
    async def fake_kn():
        yield conn

    dw_reader._ket_noi = fake_kn
    oee_service.get_oee_service = lambda: svc
    try:
        return asyncio.run(dw_reader.truy_vet_serial("FAC01", "ST-E863-1"))
    finally:
        dw_reader._ket_noi = real_kn
        oee_service.get_oee_service = real_get


print("== (2) dw_reader trace <- factory_day_start ==")
for label, cls in LOI:
    with patched(dss, "factory_day_start", raising_fds(cls)):
        ok, detail = expect_raise(cls, lambda: trace_with(CfgSvc()))
    check("(2) dw trace: %s surfaces" % label, ok, detail)
for label, cls in (("RuntimeError", RuntimeError), ("OSError", OSError)):
    with patched(dss, "factory_day_start", raising_fds(cls)):
        out = trace_with(CfgSvc())
    step = (out.get("steps") or [{}])[0].get("shift") or {}
    check("(2) dw trace: %s keeps the old behaviour (07:00 D still on SHIFT 2)" % label,
          out.get("status") == "ok" and step.get("status") == "ok" and step.get("shift") == "SHIFT 2"
          and [w["worker_code"] for w in step.get("workers") or []] == ["W1"], out)


# ------------------------------------------------------------ (3) _dw_day_covered
D3 = date(2026, 10, 21)


def raising_marker(cls):
    async def _m(code, table):
        raise cls()
    return _m


async def ok_marker(code, table):
    return D3


print("== (3) mes_api_adapter._dw_day_covered <- warehouse_day_marker ==")
for label, cls in LOI:
    with patched(dw_reader, "warehouse_day_marker", raising_marker(cls)):
        ok, detail = expect_raise(cls, lambda: asyncio.run(maa._dw_day_covered("TMS", D3, "bang_kho")))
    check("(3) _dw_day_covered: %s surfaces" % label, ok, detail)
for label, cls in (("RuntimeError", RuntimeError), ("OSError", OSError)):
    with patched(dw_reader, "warehouse_day_marker", raising_marker(cls)):
        covered = asyncio.run(maa._dw_day_covered("TMS", D3, "bang_kho"))
    check("(3) _dw_day_covered: %s keeps the old behaviour (unknown coverage -> False)" % label,
          covered is False, covered)
with patched(dw_reader, "warehouse_day_marker", ok_marker):
    covered = asyncio.run(maa._dw_day_covered("TMS", D3, "bang_kho"))
check("(3) _dw_day_covered: readable marker still covers the day (True)", covered is True, covered)


# ------------------------------------------------------------ (4) giai_khung
VN = gio_vn.VN
UTC = timezone.utc
D = date(2026, 10, 21)
D1 = D + timedelta(days=1)


def at(day, hh, mm=0):
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=VN)


def seg(line, code, name, sd, sh, ed, eh, wd):
    a = datetime(sd.year, sd.month, sd.day, int(sh[:2]), int(sh[3:5]), tzinfo=VN)
    b = datetime(ed.year, ed.month, ed.day, int(eh[:2]), int(eh[3:5]), tzinfo=VN)
    return {"workDate": wd.isoformat(), "state": "RUNNING",
            "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}},
            "shift": {"code": code, "name": name},
            "startDateTime": a.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "endDateTime": b.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.astimezone(UTC).strftime("%H:%M:%S"),
            "endTime": b.astimezone(UTC).strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


def items_std(d):
    d1 = d + timedelta(days=1)
    return [seg("CA01", "D001001", "SHIFT 1", d, "08:00", d, "20:00", d),
            seg("CA01", "D001002", "SHIFT 2", d, "20:00", d1, "00:30", d),
            seg("CA01", "D001002", "SHIFT 2", d1, "00:30", d1, "08:00", d)]


CAL4 = {d: lich_ca.doan_tu_api(items_std(d), d) for d in (D - timedelta(days=1), D, D1)}


class CalSvc:
    def __init__(self, lich):
        self.lich = lich

    async def lich_hom_nay(self, routing, ngay, token=None, bao_loi=True):
        return self.lich.get(ngay)


class RaisingCalSvc:
    def __init__(self, err_cls):
        self.err_cls = err_cls

    async def lich_hom_nay(self, routing, ngay, token=None, bao_loi=True):
        raise self.err_cls()


def giai(bd, kt, svc, now):
    real = gio_vn.bay_gio
    gio_vn.bay_gio = lambda *a, **k: now
    try:
        return asyncio.run(dss.giai_khung(bd, kt, svc, "TMS", None))
    finally:
        gio_vn.bay_gio = real


print("== (4) dem_serial_service.giai_khung ISO start -> het_ca <- lich_hom_nay ==")
for label, cls in LOI:
    ok, detail = expect_raise(cls, lambda: giai("2026-10-21T20:00:00+07:00", "het_ca", RaisingCalSvc(cls), at(D, 22)))
    check("(4) giai_khung ISO->het_ca: %s surfaces" % label, ok, detail)
for label, cls in (("RuntimeError", RuntimeError), ("OSError", OSError)):
    try:
        giai("2026-10-21T20:00:00+07:00", "het_ca", RaisingCalSvc(cls), at(D, 22))
        check("(4) giai_khung ISO->het_ca: %s keeps the old ask-back (het_ca_la)" % label, False, "no exception raised")
    except Exception as e:  # noqa: BLE001 - the test records the old ask-back
        check("(4) giai_khung ISO->het_ca: %s keeps the old ask-back (het_ca_la)" % label,
              type(e).__name__ == "HoiLai" and getattr(e, "ly_do", None) == "het_ca_la", repr(e))
out = giai("2026-10-21T20:00:00+07:00", "het_ca", CalSvc(CAL4), at(D, 22))
check("(4) giai_khung ISO->het_ca: readable calendar still resolves 20:00-08:00",
      (out[0], out[1], out[2]) == (D, "20:00", "08:00"), out)


# ------------------------------------------------------------ /analyze answer
print("== /analyze answer for a surfaced declaration error ==")
for locale, fragment in (("vi", "\u0111\u0103ng nh\u1eadp MES"), ("en", "sign in to the MES")):
    try:
        ans = asyncio.run(appmod._tra_loi_loi_khai_bao(
            auth_plan.CanDangNhapMes(), request=None, auth_api=None, context=None,
            request_id="e863-test", locale=locale, session_id=None, user_id=None,
            factory_code="TMS", cau="test", _da_luu_cau={"v": False}))
        check("/analyze: CanDangNhapMes answers the standard B111 sentence (%s), no numbers" % locale,
              isinstance(ans, dict) and fragment in (ans.get("chat_text") or "")
              and (ans.get("planner_result") or {}).get("count") == 0
              and ans.get("error") == errors.MES_CAN_DANG_NHAP, ans)
    except Exception as e:  # noqa: BLE001 - the test records the answer failure
        check("/analyze: CanDangNhapMes answers the standard B111 sentence (%s), no numbers" % locale,
              False, repr(e))

print()
print("Passed: %d/%d" % (TOTAL[0] - len(FAILS), TOTAL[0]))
sys.exit(1 if FAILS else 0)

