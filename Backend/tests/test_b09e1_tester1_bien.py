# -*- coding: utf-8 -*-
"""B09e1 — tester1: ca bien THEM (ngoai nhung gi test_b09e_kho_nguon.py da co).

4 ca:
  1. Ranh cache token CHINH XAC o TOKEN_CHECK_S=600s (supply_service.py:56): 599s truoc van am (0 luot kiem),
     601s truoc da lanh (1 luot kiem) — test cu chi test "am" (gan nhu ngay) / "lanh" (xoa het cache), khong
     cham ranh gioi 600s dung luc TOKEN_CHECK_S doi (vd chu SP rut ngan/keo dai ngung).
  2. Khoang ngay vat qua nam (thang 12/2025 -> thang 1/2026) qua _po_from_dw / _defect_from_dw: ghi chu va
     _dw_months_missing khong lam rung ky hieu nam, khong roi ve API oan.
  3. DJVN loi thanh pham tra 0 dong (thuc te do 08/10: DJVN1 chua khai bao loi thanh pham, B57) -> phai ve API
     (None), KHONG mark_origin kho, KHONG mark_note — _p_defect truoc gio chi test TMS/DJVN deu CO dong.
  4. Dot bien DOC LAP (khong dung _mut cua tester coder): monkeypatch truc tiep data_notes.ORIGIN_KHO thanh gia
     tri sai ngay tren module (khong sua source bang regex) truoc khi goi _load_dw_oee — mark_origin(moi gia
     tri) se KHONG duoc ghi nhan la "kho" (vi warnings/_source_block loc origin in ("kho","mes_api")) -> origins
     rong, phai bi test bat.

Chay:  python tests/test_b09e1_tester1_bien.py   (tu Backend). Khong goi Groq / MES / sun_dw / Redis / DB.
"""
import contextlib
import asyncio
import hashlib
import io
import json
import logging
import os
import sys
import time
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ENV = {
    "BACKEND": "groq", "API_KEYS": "khoa-thu-b09e1-tester1", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
    "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "true",
    "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core", "DW_READER_PASSWORD": "Pw!b09e1t1#x",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB09e1t1-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b09e1t1:x@127.0.0.1:1/khong_co",
}
POP = ("DW_READ_TIMEOUT_S", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.adapters import oee_service as oe  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402

logging.getLogger().setLevel(logging.WARNING)

fails = 0
total = 0


# BAI 54 v3 — ly do khai o file nay: goi thang _p_po/_p_defect/_p_oee cua kho nguon (token trong plan), khong qua /analyze
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f(ly_do) if f else contextlib.nullcontext()


def _khai_theo_loi_goi(coro):
    """BAI 54 v4: plan["auth"] / tham so token KHONG con la nguon token nguoi hoi (chi khai bao). Ca goi thang adapter
    voi plan mang token (hoac tham so token=) = nguoi hoi CO token -> KHAI nguoi hoi nhu cua vao that, tu auth cua plan
    / tham so ma ca truyen vao coroutine (doc doi so da gan: cr_frame.f_locals truoc lan chay dau). Khong token ->
    khai dich vu nhu v3. Cay truoc v4 (plan con la nguon) -> giu khai dich vu."""
    ly_do = os.path.basename(__file__) + ": goi thang adapter"
    try:
        from app.adapters import auth_plan as _ap, mes_token as _mt
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    if not hasattr(_ap, "authorization"):
        return _dich_vu(ly_do)
    loc = getattr(getattr(coro, "cr_frame", None), "f_locals", None) or {}
    pl = loc.get("plan", loc.get("execution_plan"))
    a = pl.get("auth") if isinstance(pl, dict) else None
    ctx = {}
    if isinstance(a, dict):
        if "mes_token" in a:
            ctx["mes_token"] = a.get("mes_token")
        if "token" in a:
            ctx["externalApiToken"] = a.get("token")
    if not ctx and loc.get("token") is not None:
        ctx["mes_token"] = loc.get("token")
    if all(_mt.rong(v) for v in ctx.values()):
        return _dich_vu(ly_do)
    return _ap.nguoi_hoi(ctx)


def _chay_dich_vu(coro):
    """asyncio.run trong khai bao cua ca (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _khai_theo_loi_goi(coro):
        return asyncio.run(coro)


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


USER_TOK = "tokB09e1t1-Nguoi-Hoi"


class Mes:
    def __init__(self):
        self.reset()

    def reset(self):
        self.checks, self.fetches = [], []

    def count(self):
        return len(self.checks) + len(self.fetches)

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        if url.endswith(ss.TOKEN_CHECK_PATH) and (params or {}).get("size") == 1:
            self.checks.append(url)
            return mes_gateway.CachedResponse(200, json.dumps(
                {"data": [{"material": {"code": "M1", "name": "m1"}, "currentQty": 1}]}))
        self.fetches.append(url)
        return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


MES = Mes()


def _days(frm, to):
    out, y, m = [], frm.year, frm.month
    while (y, m) <= (to.year, to.month):
        out.append(date(y, m, 1).isoformat())
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


class Kho:
    asked = []
    snap = "08/10"
    defect_rows = True  # False = gia DJVN chua khai bao loi (0 dong)

    @staticmethod
    async def calendar_range_closed(factory, frm, to, now_vn=None):
        Kho.asked.append(("lich", factory, frm, to))
        return {"start_vn": frm, "end_vn": to, "months": dw_reader.months_between(frm, to), "snapshot": Kho.snap}

    @staticmethod
    async def defect_range(factory, frm, to):
        Kho.asked.append(("loi", factory))
        if not Kho.defect_rows:
            return {"rows": [], "snapshot": Kho.snap}
        return {"rows": [{"date": d, "line_code": "L1", "model_code": "M1", "symptom_code": "S1",
                          "symptom_name": "xuoc", "qty": 3.0} for d in _days(frm, to)], "snapshot": Kho.snap}

    @staticmethod
    async def po_range(factory, frm, to):
        Kho.asked.append(("po", factory))
        return {"rows": [{"plan_date": d, "line_code": "L1", "model_code": "M1", "po_count": 2.0, "plan_qty": 100.0,
                          "actual_qty": 90.0, "defect_qty": 1.0, "tact_sum": 20.0, "tact_po_count": 2.0}
                         for d in _days(frm, to)], "snapshot": Kho.snap}

    @staticmethod
    async def oee_range(factory, frm, to):
        Kho.asked.append(("oee", factory))
        return {"rows": [{"date": d, "line_code": "L1", "work_minutes": 480.0, "line_loss_minutes": 30.0,
                          "out_qty": 100.0, "defect_qty_manual": 1.0, "ideal_minutes": 400.0, "no_tact_qty": 0.0}
                         for d in _days(frm, to)], "snapshot": Kho.snap}


REAL = {"request": mes_gateway.request, "calendar_range_closed": dw_reader.calendar_range_closed,
        "defect_range": dw_reader.defect_range, "po_range": dw_reader.po_range, "oee_range": dw_reader.oee_range}


def install():
    mes_gateway.request = MES.request
    dw_reader.calendar_range_closed = Kho.calendar_range_closed
    dw_reader.defect_range = Kho.defect_range
    dw_reader.po_range = Kho.po_range
    dw_reader.oee_range = Kho.oee_range


def restore():
    mes_gateway.request = REAL["request"]
    dw_reader.calendar_range_closed = REAL["calendar_range_closed"]
    dw_reader.defect_range = REAL["defect_range"]
    dw_reader.po_range = REAL["po_range"]
    dw_reader.oee_range = REAL["oee_range"]
    ss._token_cache.clear()
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def _plan(routing, tok=USER_TOK, **kw):
    p = {"filters": {"factoryCode": routing}, "auth": {"mes_token": tok} if tok else {}}
    p.update(kw)
    return p


async def _p_defect(routing, frm, to, token=USER_TOK):
    p = _plan(routing, tok=token, template_id="quality.defect.symptom.line", action="statistic", group_by=["line"])
    return await maa.ApiDataAdapter()._defect_from_dw(p, {"from": frm.isoformat(), "to": to.isoformat()})


async def _p_po(routing, frm, to, token=USER_TOK):
    p = _plan(routing, tok=token, template_id="prod.stat.line", action="statistic", group_by=["line"])
    return await maa.ApiDataAdapter()._po_from_dw(p, {"from": frm.isoformat(), "to": to.isoformat()})


async def _p_oee(routing, frm, to, token=USER_TOK):
    return await oe.OeeService()._load_dw_oee(_plan(routing, tok=token), routing, frm.isoformat(), to.isoformat(), ["line"])


def _reset(routing="TMS"):
    ss._token_cache.clear()
    MES.reset()
    Kho.asked = []
    Kho.snap = "08/10"
    Kho.defect_rows = True


# ------------------------------------------------------------ 1. ranh cache token 600s dung TOKEN_CHECK_S
def case_token_boundary():
    assert ss.TOKEN_CHECK_S == 600, "TOKEN_CHECK_S doi gia tri — cap nhat ca bien nay"
    key = (hashlib.sha256(USER_TOK.encode("utf-8")).hexdigest(), "TMS")

    _reset()
    ss._token_cache[key] = time.monotonic() - 599  # 599s truoc: < 600 -> van am
    data_notes.begin()
    res = _chay_dich_vu(_p_po("TMS", date(2026, 8, 1), date(2026, 8, 31)))
    check("(1) 599s truoc TOKEN_CHECK_S: van am, 0 luot kiem token (%d)" % len(MES.checks), len(MES.checks) == 0)
    check("(1) 599s truoc: doc duoc kho (khong ve API)", res is not None)

    _reset()
    ss._token_cache[key] = time.monotonic() - 601  # 601s truoc: >= 600 -> lanh, phai kiem lai
    data_notes.begin()
    res = _chay_dich_vu(_p_po("TMS", date(2026, 8, 1), date(2026, 8, 31)))
    check("(1) 601s truoc TOKEN_CHECK_S: lanh, dung 1 luot kiem token (%d)" % len(MES.checks), len(MES.checks) == 1)
    check("(1) 601s truoc: 0 luot lay du lieu (chi kiem token) (%s)" % MES.fetches, not MES.fetches)
    check("(1) 601s truoc: van doc duoc kho sau khi kiem lai", res is not None)


# ------------------------------------------------------------ 2. khoang ngay vat qua nam (12/2025 -> 1/2026)
def case_year_boundary():
    frm, to = date(2025, 12, 1), date(2026, 1, 31)
    for name, fn in (("lenh_sx", _p_po), ("loi", _p_defect)):
        _reset()
        data_notes.begin()
        res = _chay_dich_vu(fn("TMS", frm, to))
        sn = data_notes.snapshot()
        nm = "(2) %s vat nam 2025/2026" % name
        check("%s: doc duoc kho (khong roi ve API oan vi vat nam)" % nm, res is not None)
        check("%s: origins == ['kho']" % nm, sn.get("origins") == ["kho"])
        text_vi = "\n".join(v for v, _e in sn.get("notes") or [])
        check("%s: ghi chu co ca 01/12/2025 va 31/01/2026 (khong rung nam)" % nm,
              "01/12/2025" in text_vi and "31/01/2026" in text_vi)


# ------------------------------------------------------------ 3. DJVN loi thanh pham 0 dong (B57, do that 08/10)
def case_djvn_defect_empty():
    _reset("DJVN")
    Kho.defect_rows = False
    data_notes.begin()
    res = _chay_dich_vu(_p_defect("DJVN", date(2026, 8, 1), date(2026, 8, 31)))
    sn = data_notes.snapshot()
    check("(3) DJVN loi 0 dong: ve API (None), khong 'kho rong ma van tra dong'", res is None)
    check("(3) DJVN loi 0 dong: khong mark_origin kho (%s)" % sn.get("origins"), sn.get("origins") == [])
    check("(3) DJVN loi 0 dong: khong co ghi chu kho (%s)" % sn.get("notes"), sn.get("notes") == [])
    check("(3) DJVN loi 0 dong: van co doc kho (chi kho tra rong, khong phai bo qua kho) (%s)" % Kho.asked,
          any(a[0] == "loi" for a in Kho.asked))


# ------------------------------------------------------------ 4. dot bien DOC LAP: bo mark_note o duong OEE
# (khac dot bien cua coder: coder chi thu bo mark_note o lenh_sx (e.2), KHONG thu o OEE; dung monkeypatch
# truc tiep data_notes.mark_note (ham), khong dung inspect.getsource/thay chuoi nhu _mut cua coder).
def case_mutant_doc_lap():
    real_mark_note = data_notes.mark_note
    data_notes.mark_note = lambda *a, **k: None  # vo hieu TOAN BO ghi chu (mo rong hon: moi duong, khong chi OEE)
    try:
        _reset("TMS")
        data_notes.begin()
        res = _chay_dich_vu(_p_oee("TMS", date(2026, 8, 1), date(2026, 8, 31)))
        sn = data_notes.snapshot()
        bat_duoc = res is not None and sn.get("notes") == [] and sn.get("origins") == ["kho"]
        check("(4) dot bien doc lap (vo hieu mark_note) bi bat: doc kho OK, origin con, ghi chu mat (%s)" %
              (sn.get("notes"),), bat_duoc)
    finally:
        data_notes.mark_note = real_mark_note


try:
    install()
    case_token_boundary()
    case_year_boundary()
    case_djvn_defect_empty()
    case_mutant_doc_lap()
finally:
    restore()

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
