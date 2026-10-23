# -*- coding: utf-8 -*-
"""B09d3 — dung may / dung line theo thang lich da dong doc tu core.facts_daily_loss + core.fact_work_calendar.

Luat chu SP 20/09 ("ba quy tac cho dung may"): dong am / dai hon 24 gio (is_valid = false) khong vao bao cao. Moi lan
doc mot scope (machine | production), khong bao gio cong hai scope.

Chay OeeService.execute THAT; chi thay mes_gateway.request (kiem token + duong API) va dw_reader._run (kho gia):
  (a) SQL_LOSS_RANGE / SQL_LOSS_CAL: hang so trong ALL_SQL, khong ';', loc scope $4 + is_valid, DISTINCT ON cho
      bang ten; dot bien bo loc scope / is_valid -> kiem SQL bat duoc
  (b) loss_range: Decimal -> float, NaN / Infinity / chu / phut hop le am -> DwUnavailable, nhom chi co dong khong hop
      le bi bo (dem vao bad_*), lich NULL bi bo, scope la -> DwUnavailable
  (c) duong kho: 0 luot MES du lieu, 1 luot kiem token, ma goc, cot ra nhu API, loss_count = so doan that,
      work=0 -> availability None, ghi chu scope + khoang ngay + ban sao + so doan loai; DJVN ca rieng; vat nam
  (d) duong API: khong token / token rong / MES TEST / tat DW / token bi tu choi / thang mo / vat thang mo /
      from-to rong / from > to / nhom ca / cong doan / view oee / kho rong / kho thieu thang (dung, lich) / kho loi /
      NaN / phut am
  (e) bao chung K11..K15 tren kho THAT (docker exec sun_dw, sun_reader, chi doc): rows that qua _view_loss_* ra
      dung so; dot bien SQL tren kho that ra so khac. Khong co docker / sun_dw -> BO QUA phan (e).
Chay:  python tests/test_dw_month_b09d3.py   (tu thu muc Backend). Khong goi Groq / MES.
"""
import contextlib
import asyncio
import inspect
import io
import json
import os
import re
import subprocess
import sys
import textwrap
from datetime import date
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ENV_KEYS = ("DW_READ_ENABLED", "DW_READ_DSN", "DW_READER_PASSWORD", "DW_READ_TIMEOUT_S", "MES_FACTORY_BASE_URLS",
            "MES_FACTORY_DEFAULT_PARAMS", "EXTERNAL_API_BASE_URL", "EXTERNAL_API_PREFIX", "EXTERNAL_API_TOKEN",
            "MES_API_TOKEN")
SAVED = {k: os.environ.get(k) for k in ENV_KEYS}
PROD_TMS = "http://172.17.0.1:19083"
PROD_DJVN = "http://172.17.0.1:19084"
TEST_FAC = "http://113.test:9082"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "DJVN": PROD_DJVN, "DJVN1_PROD": PROD_DJVN, "FAC01": TEST_FAC,
         "DJVN1": TEST_FAC}


# BAI 54 v3 — ly do khai o file nay: goi thang OeeService/ApiDataAdapter.execute va dw_reader, ca khong token / token rong = che do dich vu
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


def env():
    os.environ["DW_READ_ENABLED"] = "true"
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["DW_READER_PASSWORD"] = "Pw!b09d3#x"
    os.environ.pop("DW_READ_TIMEOUT_S", None)
    os.environ.pop("MES_FACTORY_DEFAULT_PARAMS", None)
    os.environ["EXTERNAL_API_TOKEN"] = "svc-token-b09d3"
    os.environ.pop("MES_API_TOKEN", None)
    os.environ["MES_FACTORY_BASE_URLS"] = json.dumps(BASES)
    os.environ["EXTERNAL_API_BASE_URL"] = "http://khong-duoc-dung:1"
    os.environ["EXTERNAL_API_PREFIX"] = "/api/rest/v1"


# Singleton supply_service doc MES_FACTORY_BASE_URLS luc tao -> dat env truoc khi import
env()

from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.dw import gio_vn  # noqa: E402  (B61: 'hom nay' cua app la ngay VN)
from app.adapters import oee_service as oe  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402

fails = 0
total = 0
TOKEN = "tokB09d3-Nguoi-Hoi-41aa"

# Bao chung kho-du-lieu-MES.md (K11..K15, check_api DAT): (nha may routing, from, to, view, so doan, phut)
K = (("K11", "TMS", "2026-08-01", "2026-08-31", "loss_machine", 127, 11901.07),
     ("K12", "TMS", "2026-08-01", "2026-08-31", "loss_line", 157, 2970.0),
     ("K13", "TMS", "2026-07-01", "2026-07-31", "loss_machine", 174, 11930.35),
     ("K14", "TMS", "2026-07-01", "2026-07-31", "loss_line", 235, 3787.0),
     ("K15", "DJVN", "2026-07-01", "2026-07-31", "loss_machine", 28, 3294.07))
# TMS 2024-09 may (do 05/10 tren sun_core): hop le 270 doan / 14.570,70 phut; khong hop le 17 doan / -24.258 phut
K_INVALID = ("FAC01", date(2024, 9, 1), date(2024, 9, 30), 270, 14570.70, 17, -24258.0)


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


class Mes:
    def __init__(self):
        self.reset()

    def reset(self, check_code=200):
        self.check_code = check_code
        self.checks = []
        self.fetches = []

    async def request(self, method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        if url.endswith(ss.TOKEN_CHECK_PATH) and (params or {}).get("size") == 1:
            self.checks.append((url, dict(params or {})))
            body = json.dumps({"data": [{"material": {"code": "M1"}, "currentQty": 1}]}
                              if self.check_code == 200 else {"statusCode": "x"})
            return mes_gateway.CachedResponse(self.check_code, body)
        self.fetches.append((url, dict(params or {})))
        return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


def lrow(scope, d, line, ws, eq, prod, name, pc, n, m, bn=0, bm=0):
    return {"_scope": scope, "date": d, "line_code": line, "workstation_code": ws, "equipment_code": eq,
            "productivity": prod, "equipment_name": name, "process_code": pc,
            "rows": n, "minutes": None if m is None else Decimal(str(m)),
            "bad_rows": bn, "bad_minutes": Decimal(str(bm))}


def crow(pc, line, d, shift, m, bad=0):
    return {"process_code": pc, "line_code": line, "date": d, "shift": shift,
            "minutes": None if m is None else Decimal(str(m)), "bad_rows": bad}


D = date
# TMS 08: EQ1 hai nhom (2 + 1 doan, 30 + 15 phut, them 1 doan am loai); EQ2 chi co doan khong hop le -> bo.
# Line: L1 3 doan 60 phut (productive), L2 1 doan 20 phut (khong productive), L3 khong co lich -> availability None.
LOSS = [lrow("machine", D(2026, 8, 3), "L1", "WS1", "EQ1", None, "May 1", "P1", 2, 30),
        lrow("machine", D(2026, 8, 4), "L1", "WS1", "EQ1", None, "May 1", "P1", 1, 15, 1, -50),
        lrow("machine", D(2026, 8, 5), "L2", "WS2", "EQ2", None, "May 2", "P2", None, None, 1, 2000),
        lrow("production", D(2026, 8, 3), "L1", "WS1", None, "Y", None, "P1", 3, 60),
        lrow("production", D(2026, 8, 10), "L2", "WS2", None, "N", None, "P2", 1, 20),
        lrow("production", D(2026, 8, 11), "L3", "WS3", None, "Y", None, "P3", 1, 10)]
# Lich: L1 hai cong doan cung ca (480, 400) -> line lay max 480; L2 600; P9 moi doan khong hop le (NULL) -> bo
CAL = [crow("P1", "L1", D(2026, 8, 3), "S1", 480), crow("P1b", "L1", D(2026, 8, 3), "S1", 400),
       crow("P2", "L2", D(2026, 8, 10), "S2", 600), crow("P9", "L9", D(2026, 8, 12), "S1", None, 2)]


class Kho:
    def __init__(self):
        self.reset()

    def reset(self, snap="raw_tms_20261004", loss=None, cal=None, fail=False):
        self.snap = snap
        self.loss = LOSS if loss is None else loss
        self.cal = CAL if cal is None else cal
        self.fail = fail
        self.calls = []

    async def run(self, *queries):
        out = []
        for sql, args in queries:
            if sql not in dw_reader.ALL_SQL:
                raise dw_reader.DwUnavailable("cau SQL khong nam trong danh sach hang so")
            self.calls.append((sql, args))
            if self.fail:
                raise dw_reader.DwUnavailable("ConnectionRefusedError: gia")
            if sql == dw_reader.SQL_SNAPSHOT:
                out.append([(self.snap,)])
            elif sql == dw_reader.SQL_LOSS_RANGE:
                out.append([r for r in self.loss if r["_scope"] == args[3] and args[1] <= r["date"] <= args[2]])
            elif sql == dw_reader.SQL_LOSS_CAL:
                out.append([r for r in self.cal if args[1] <= r["date"] <= args[2]])
            else:
                out.append([])
        return out

    def loss_calls(self):
        return [a for s, a in self.calls if s in (dw_reader.SQL_LOSS_RANGE, dw_reader.SQL_LOSS_CAL)]


MES = Mes()
KHO = Kho()
REAL = {"request": mes_gateway.request, "_run": dw_reader._run}


def oplan(view="loss_machine", gb="equipment", factory="TMS", frm="2026-08-01", to="2026-08-31", token=TOKEN,
          raw=None):
    p = {"filters": {"factoryCode": factory, "from": frm, "to": to}, "fixed_params": {"view": view},
         "group_by": gb, "raw_query": raw if raw is not None else ("dừng máy" if view == "loss_machine"
                                                                   else "dừng line")}
    if token is not None:
        p["auth"] = {"mes_token": token}
    return p


def run(p, check_code=200, **kho):
    """(rows, luot kiem token, luot MES lay du lieu, luot doc dung/lich tu kho, ghi chu)."""
    ss._token_cache.clear()
    MES.reset(check_code)
    KHO.reset(**kho)
    data_notes.begin()
    try:
        rows = _chay_dich_vu(oe.OeeService().execute(p))
    except Exception as e:  # noqa: BLE001
        rows = e
    return rows, MES.checks, MES.fetches, KHO.loss_calls(), data_notes.snapshot()["notes"]


# ---------------------------------------------------------------- (a) SQL
def sql_ok(s, cal=False):
    """Dieu kien bat buoc cua cau SQL; dot bien bo loc scope / is_valid phai lam ham nay tra False."""
    if not isinstance(s, str) or ";" in s or "%" in s or "{" in s or not s.lstrip().upper().startswith("SELECT"):
        return False
    if cal:
        return ("FROM core.fact_work_calendar" in s and "factory = $1" in s and "date BETWEEN $2 AND $3" in s
                and "sum(minutes) FILTER (WHERE is_valid)" in s and "fixed_minutes" not in s)
    return ("l.scope = $4" in s and "l.factory = $1" in s and "l.date BETWEEN $2 AND $3" in s
            and "sum(l.rows) FILTER (WHERE l.is_valid)" in s and "sum(l.minutes) FILTER (WHERE l.is_valid)" in s
            and "DISTINCT ON (equipment_code)" in s and "DISTINCT ON (process_id)" in s
            and "DISTINCT ON (workstation_code)" in s)


def mutants():
    s = dw_reader.SQL_LOSS_RANGE
    return (("bo loc scope", s.replace(" AND l.scope = $4", "")),
            ("bo loc is_valid", s.replace(" FILTER (WHERE l.is_valid)", "")),
            ("bo DISTINCT ON may", s.replace("DISTINCT ON (equipment_code) ", "")))


def case_sql():
    s, c = dw_reader.SQL_LOSS_RANGE, dw_reader.SQL_LOSS_CAL
    check("(a) hai cau moi trong ALL_SQL, cau cu van con",
          s in dw_reader.ALL_SQL and c in dw_reader.ALL_SQL and all(x in dw_reader.ALL_SQL for x in (
              dw_reader.SQL_CLOSED_PERIOD, dw_reader.SQL_SNAPSHOT, dw_reader.SQL_DEFECT_RANGE,
              dw_reader.SQL_PO_RANGE)))
    rels = sorted(set(re.findall(r"\b(?:FROM|JOIN)\s+([A-Za-z_][\w.]*)", s, re.I)) - {"("})
    check("(a) SQL_LOSS_RANGE chi doc facts_daily_loss + dim_equipment + dim_org %r" % rels,
          rels == ["core.dim_equipment", "core.dim_org", "core.facts_daily_loss"])
    check("(a) SQL_LOSS_CAL chi doc fact_work_calendar",
          re.findall(r"\b(?:FROM|JOIN)\s+([A-Za-z_][\w.]*)", c, re.I) == ["core.fact_work_calendar"])
    check("(a) SQL_LOSS_RANGE dat dieu kien", sql_ok(s))
    check("(a) SQL_LOSS_CAL dat dieu kien", sql_ok(c, cal=True))
    for name, m in mutants():
        check("(a) dot bien %s -> kiem SQL bat duoc" % name, m != s and not sql_ok(m))
    check("(a) dot bien lich bo is_valid -> bat duoc",
          not sql_ok(c.replace(" FILTER (WHERE is_valid)", ""), cal=True))
    check("(a) scope chi machine / production", dw_reader.LOSS_SCOPES == ("machine", "production"))


# ---------------------------------------------------------------- (b) loss_range
def lr(scope="machine", **kho):
    KHO.reset(**kho)
    return _chay_dich_vu(dw_reader.loss_range("FAC01", scope, D(2026, 8, 1), D(2026, 8, 31)))


def raises(fn):
    try:
        fn()
    except dw_reader.DwUnavailable:
        return True
    return False


def case_loss_range():
    got = lr()
    check("(b) tham so: ma goc, ngay, scope $4 %r" % (KHO.calls[0][1],),
          KHO.calls[0][1] == ("FAC01", D(2026, 8, 1), D(2026, 8, 31), "machine")
          and KHO.calls[1][1] == ("FAC01", D(2026, 8, 1), D(2026, 8, 31)))
    check("(b) mot ket noi (mot lan _run, 3 cau)", len(KHO.calls) == 3)
    check("(b) nhom chi co dong khong hop le bi bo -> 2 nhom %r" % [r["equipment_code"] for r in got["rows"]],
          [r["equipment_code"] for r in got["rows"]] == ["EQ1", "EQ1"])
    r0 = got["rows"][0]
    check("(b) Decimal -> float, ngay ISO, count int %r" % r0,
          isinstance(r0["minutes"], float) and r0["minutes"] == 30.0 and r0["date"] == "2026-08-03"
          and r0["count"] == 2 and isinstance(r0["count"], int) and r0["process_code"] == "P1")
    check("(b) dem doan loai: 2 doan / 1950 phut %r" % ((got["bad_rows"], got["bad_minutes"]),),
          got["bad_rows"] == 2 and got["bad_minutes"] == 1950.0)
    check("(b) lich NULL (moi doan khong hop le) bi bo, dem 2 doan %r" % ((len(got["cal"]), got["cal_bad"]),),
          len(got["cal"]) == 3 and got["cal_bad"] == 2)
    check("(b) ban sao 04/10", got["snapshot"] == "04/10")
    p = lr("production")
    check("(b) production: productive Y/N %r" % [x["productive"] for x in p["rows"]],
          [x["productive"] for x in p["rows"]] == [True, False, True])
    for col in ("rows", "minutes", "bad_rows", "bad_minutes"):
        for bad in (Decimal("NaN"), Decimal("Infinity"), float("-inf"), "abc", Decimal("1e400")):
            check("(b) %s %r -> DwUnavailable" % (col, bad), raises(lambda: lr(loss=[dict(LOSS[0], **{col: bad})])))
    check("(b) co doan hop le ma phut NULL -> DwUnavailable (khong phai 0)",
          raises(lambda: lr(loss=[dict(LOSS[0], minutes=None)])))
    for bad in (Decimal("NaN"), Decimal("-Infinity")):
        check("(b) lich minutes %r -> DwUnavailable" % (bad,), raises(lambda: lr(cal=[dict(CAL[0], minutes=bad)])))
    check("(b) phut hop le am con sot -> DwUnavailable", raises(lambda: lr(loss=[dict(LOSS[0], minutes=Decimal(-5))])))
    # Mau so (lich) phai chan nhu tu so: lich am -> availability > 100 % (reviewer B09d3 v1)
    for bad in (Decimal(-480), Decimal("-0.5"), -1.0):
        check("(b) lich hop le am %r -> DwUnavailable" % (bad,), raises(lambda: lr(cal=[dict(CAL[0], minutes=bad)])))
    check("(b) lich am o khoa thu hai (khoa dau tot) -> DwUnavailable",
          raises(lambda: lr(cal=[CAL[0], dict(CAL[2], minutes=Decimal(-1))])))
    z = lr(cal=[dict(CAL[0], minutes=Decimal(0))])
    check("(b) lich 0 phut -> nhan, 0.0 (khong chan nham) %r" % (z["cal"],),
          len(z["cal"]) == 1 and z["cal"][0]["minutes"] == 0.0)
    check("(b) lich NaN -> DwUnavailable", raises(lambda: lr(cal=[dict(CAL[0], minutes=float("nan"))])))
    check("(b) scope 'none' -> DwUnavailable, 0 cau", raises(lambda: lr("none")) and not KHO.calls)
    check("(b) scope rong -> DwUnavailable", raises(lambda: lr("")))


# ---------------------------------------------------------------- (c) duong kho
def avail(w, l):
    return round((w - l) / w * 100, 2) if w else None


def case_dw_path():
    p = oplan()
    rows, checks, fetches, lcalls, notes = run(p)
    check("(c) may: 0 luot MES du lieu, 1 luot kiem token %r" % ((len(fetches), len(checks)),),
          len(fetches) == 0 and len(checks) == 1)
    # B54s: duong kho cua oee_service cung ghi nguon -> block source noi "kho, ban sao 04/10" (truoc chi co ghi chu)
    _src = data_notes.snapshot()
    check("(c) may: nguon = kho, ban sao 04/10 %r" % ((_src.get("origins"), _src.get("snapshot_date")),),
          _src.get("origins") == ["kho"] and _src.get("snapshot_date") == "04/10")
    check("(c) may: dw_source sun_core, scope machine, ma goc FAC01 %r" % (lcalls[:1],),
          p.get("dw_source") == "sun_core" and lcalls and lcalls[0][0] == "FAC01" and lcalls[0][3] == "machine")
    check("(c) may: mot dong EQ1 %r" % (rows,), isinstance(rows, list) and len(rows) == 1)
    if isinstance(rows, list) and rows:
        r = rows[0]
        check("(c) may: cot nhu API %r" % sorted(r),
              set(r) == {"equipment", "equipment_name", "line", "process", "loss_count", "loss_minutes",
                         "work_minutes", "availability_pct", "factoryCode"})
        check("(c) may: loss_count = 3 doan that (khong phai 2 nhom), 45 phut, lich P1 480 %r" % r,
              r["equipment"] == "EQ1" and r["loss_count"] == 3 and r["loss_minutes"] == 45.0
              and r["work_minutes"] == 480.0 and r["availability_pct"] == avail(480, 45)
              and r["equipment_name"] == "May 1" and r["line"] == "L1" and r["factoryCode"] == "TMS")
    vi = " ".join(n[0] for n in notes)
    en = " ".join(n[1] for n in notes)
    check("(c) ghi chu VN: scope, khoang ngay, ban sao, so doan loai %r" % vi[:300],
          "dừng máy từ 01/08/2026 đến 31/08/2026" in vi and "kho bản sao 04/10 (FAC01" in vi
          and "Đã loại 2 đoạn dừng không hợp lệ" in vi and "1950 phút" in vi and "2 đoạn lịch" in vi
          and "không cộng dừng máy với dừng line" in vi)
    check("(c) ghi chu EN", "machine stops from 01/08/2026 to 31/08/2026" in en and "Excluded 2 invalid" in en)

    p = oplan("loss_line", "line")
    rows, checks, fetches, lcalls, notes = run(p)
    check("(c) line: kho, scope production %r" % (lcalls[:1],),
          len(fetches) == 0 and p.get("dw_source") == "sun_core" and lcalls and lcalls[0][3] == "production")
    by = {r["line"]: r for r in rows} if isinstance(rows, list) else {}
    check("(c) line: 3 line %r" % sorted(by), sorted(by) == ["L1", "L2", "L3"])
    if sorted(by) == ["L1", "L2", "L3"]:
        check("(c) line L1: 3 doan, 60 phut, productive 60, lich max(480, 400) = 480 %r" % by["L1"],
              by["L1"]["loss_count"] == 3 and by["L1"]["loss_minutes"] == 60.0
              and by["L1"]["loss_productive_minutes"] == 60.0 and by["L1"]["work_minutes"] == 480.0
              and by["L1"]["availability_pct"] == avail(480, 60))
        check("(c) line L2: khong productive %r" % by["L2"],
              by["L2"]["loss_productive_minutes"] == 0.0 and by["L2"]["work_minutes"] == 600.0)
        check("(c) line L3 khong lich -> work 0, availability None (khong chia 0) %r" % by["L3"],
              by["L3"]["work_minutes"] == 0.0 and by["L3"]["availability_pct"] is None)
        check("(c) line: cot nhu API", set(by["L1"]) == {"line", "loss_count", "loss_minutes",
                                                          "loss_productive_minutes", "work_minutes", "work_days",
                                                          "availability_pct", "factoryCode"})
    vi = " ".join(n[0] for n in notes)
    check("(c) line ghi chu: dung line, loai 0 doan %r" % vi[:200],
          "dừng line (sản xuất)" in vi and "Đã loại 0 đoạn dừng" in vi)

    # Nhom theo thang (line + month) van doc kho
    p = oplan("loss_line", ["month"])
    rows, _c, fetches, _l, _n = run(p)
    check("(c) line theo thang -> kho, khoa month 2026-08 %r" % (rows,),
          p.get("dw_source") == "sun_core" and not fetches and isinstance(rows, list)
          and all(r.get("month") == "2026-08" for r in rows))

    # DJVN ca rieng (ma ca khac TMS): line van khu trung theo (line, ngay, ca)
    loss = [lrow("machine", D(2026, 7, 2), "DL1", "DW1", "DEQ1", None, "May D", "DP1", 4, 40)]
    cal = [crow("DP1", "DL1", D(2026, 7, 2), "DJ-A", 600), crow("DP1", "DL1", D(2026, 7, 2), "DJ-B", 300)]
    p = oplan(factory="DJVN", frm="2026-07-01", to="2026-07-31")
    rows, checks, fetches, lcalls, _n = run(p, loss=loss, cal=cal, snap="raw_djvn_20261004")
    check("(c) DJVN: ma goc DJVN1, ca rieng cong 900 phut %r" % (rows,),
          not fetches and lcalls and lcalls[0][0] == "DJVN1" and isinstance(rows, list) and len(rows) == 1
          and rows[0]["work_minutes"] == 900.0 and rows[0]["loss_count"] == 4)

    # Vat nam 31/12 -> 01/01, ca hai thang da dong
    loss = [lrow("machine", D(2025, 12, 31), "L1", "WS1", "EQ1", None, "May 1", "P1", 1, 10),
            lrow("machine", D(2026, 1, 1), "L1", "WS1", "EQ1", None, "May 1", "P1", 1, 5)]
    cal = [crow("P1", "L1", D(2025, 12, 31), "S1", 480), crow("P1", "L1", D(2026, 1, 1), "S1", 480)]
    p = oplan(gb=["equipment", "month"], frm="2025-12-01", to="2026-01-31")
    rows, _c, fetches, _l, _n = run(p, loss=loss, cal=cal)
    check("(c) vat nam 12/2025 -> 01/2026 theo thang: 2 dong, moi thang lich rieng %r" % (rows,),
          not fetches and isinstance(rows, list) and sorted((r["month"], r["loss_minutes"], r["work_minutes"])
                                                            for r in rows)
          == [("2025-12", 10.0, 480.0), ("2026-01", 5.0, 480.0)])


# ---------------------------------------------------------------- (d) duong API
def case_api_paths():
    def api(name, p, check_code=200, expect_checks=None, expect_db=None, **kho):
        rows, checks, fetches, lcalls, notes = run(p, check_code=check_code, **kho)
        check("(d) %s -> duong API (co luot MES du lieu) %r" % (name, rows if not isinstance(rows, list) else ""),
              isinstance(rows, list) and len(fetches) >= 1)
        check("(d) %s -> khong ghi chu kho, khong dw_source" % name,
              not any("kho bản sao" in n[0] for n in notes) and not p.get("dw_source"))
        if expect_checks is not None:
            check("(d) %s -> %d luot kiem token (co %d)" % (name, expect_checks, len(checks)),
                  len(checks) == expect_checks)
        if expect_db is not None:
            check("(d) %s -> %s doc kho" % (name, "co" if expect_db else "khong"), bool(lcalls) == expect_db)

    api("khong token", oplan(token=None), expect_checks=0, expect_db=False)
    api("token rong", oplan(token="  "), expect_checks=0, expect_db=False)
    api("FAC01 (MES TEST)", oplan(factory="FAC01"), expect_checks=0, expect_db=False)
    api("DJVN1 (MES TEST)", oplan(factory="DJVN1"), expect_checks=0, expect_db=False)
    api("nha may la", oplan(factory="XYZ"), expect_checks=0, expect_db=False)
    api("token bi tu choi (601)", oplan(), check_code=601, expect_checks=1)
    api("kiem token 500", oplan(), check_code=500, expect_checks=1)
    os.environ["DW_READ_ENABLED"] = "false"
    try:
        api("tat DW_READ_ENABLED", oplan(), expect_checks=0, expect_db=False)
    finally:
        os.environ["DW_READ_ENABLED"] = "true"
    api("thang mo (2099-01)", oplan(frm="2099-01-01", to="2099-01-31"), expect_checks=0, expect_db=False)
    api("thang hien tai", oplan(frm=gio_vn.hom_nay().replace(day=1).isoformat(), to=gio_vn.hom_nay().isoformat()),
        expect_checks=0, expect_db=False)
    api("ban sao chua qua cuoi thang (ban sao 31/08)", oplan(), snap="raw_tms_20260831", expect_db=False)
    api("vat sang thang mo (08..09, ban sao 30/09)", oplan(to="2026-09-05"), snap="raw_tms_20260930",
        expect_db=False)
    api("from/to rong (mac dinh thang hien tai)", oplan(frm="", to=""), expect_checks=0, expect_db=False)
    api("from > to", oplan(frm="2026-08-31", to="2026-08-01"), expect_checks=0, expect_db=False)
    api("ngay hong", oplan(frm="2026-08-xx", to="2026-08-31"), expect_checks=0, expect_db=False)
    pf = oplan()
    pf["filters"].pop("factoryCode")
    # B10g: thieu factoryCode -> ThieuNhaMay (app hoi lai): khong kho, khong kiem token, khong luot MES nao
    rows, checks, fetches, lcalls, notes = run(pf)
    check("(d) thieu factoryCode -> ThieuNhaMay, 0 kiem, 0 MES, 0 kho (%r, %d, %d, %s)"
          % (type(rows).__name__, len(checks), len(fetches), lcalls),
          type(rows).__name__ == "ThieuNhaMay" and not checks and not fetches and not lcalls)
    api("nhom theo ca (may)", oplan(gb=["equipment", "shift"]), expect_checks=0, expect_db=False)
    api("nhom theo ca (line)", oplan("loss_line", ["line", "shift"]), expect_checks=0, expect_db=False)
    api("nhom theo cong doan", oplan("loss_line", ["process"]), expect_checks=0, expect_db=False)
    api("nhom la (model)", oplan("loss_line", ["line", "model"]), expect_checks=0, expect_db=False)
    # B09d4: view oee co cong kho rieng (kiem token 1 lan); kho gia o day khong co dong OEE -> API, khong doc dung
    api("view oee (B09d4, kho OEE rong)", oplan("oee", "line", raw="OEE line"), expect_checks=1, expect_db=False)
    api("kho loi DwUnavailable", oplan(), fail=True)
    api("kho rong (khong tra 0)", oplan(), loss=[], expect_db=True)
    api("kho chi co dong khong hop le", oplan(), loss=[LOSS[2]], expect_db=True)
    api("DJVN dung line (kho production 0 dong)", oplan("loss_line", "line", factory="DJVN", frm="2026-07-01",
                                                        to="2026-07-31"), loss=[], snap="raw_djvn_20261004",
        expect_db=True)
    api("kho thieu thang dung (07 + 08, chi co 08)", oplan(frm="2026-07-01", to="2026-08-31"),
        cal=CAL + [crow("P1", "L1", D(2026, 7, 2), "S1", 480)], expect_db=True)
    api("kho thieu thang lich (07 + 08, lich chi 08)", oplan(frm="2026-07-01", to="2026-08-31"),
        loss=LOSS + [lrow("machine", D(2026, 7, 2), "L1", "WS1", "EQ1", None, "May 1", "P1", 1, 5)],
        expect_db=True)
    api("kho lich rong", oplan(), cal=[], expect_db=True)
    api("kho NaN", oplan(), loss=[dict(LOSS[0], minutes=Decimal("NaN"))], expect_db=True)
    api("kho phut hop le am", oplan(), loss=[dict(LOSS[0], minutes=Decimal("-1"))], expect_db=True)
    api("kho Infinity o lich", oplan(), cal=[dict(CAL[0], minutes=Decimal("Infinity"))], expect_db=True)
    api("kho lich hop le am (may)", oplan(), cal=[dict(CAL[0], minutes=Decimal(-480))], expect_db=True)
    api("kho lich hop le am (line)", oplan("loss_line", "line"), cal=[dict(CAL[0], minutes=Decimal(-480))],
        expect_db=True)
    api("kho lich NaN (line)", oplan("loss_line", "line"), cal=[dict(CAL[0], minutes=Decimal("NaN"))],
        expect_db=True)

    # lich 0 phut hop le -> van doc kho, availability None (khong chia 0, khong 100 %)
    rows, _c, fetches, _l, _n = run(oplan("loss_line", "line"), cal=[dict(CAL[0], minutes=Decimal(0))])
    l1 = [r for r in rows if r.get("line") == "L1"] if isinstance(rows, list) else []
    check("(d) lich 0 phut -> kho, L1 work 0, availability None %r" % (l1,),
          not fetches and len(l1) == 1 and l1[0]["work_minutes"] == 0 and l1[0]["availability_pct"] is None)


def mutant_loss_range():
    """loss_range bo dong chan phut lich am: test lich am phai do tren ban nay."""
    src = textwrap.dedent(inspect.getsource(dw_reader.loss_range))
    guard = ('        if m < 0:\n'
             '            # Mau so phai bi chan dung nhu tu so (phut dung am o tren): lich am lam availability > 100 %\n'
             '            raise DwUnavailable("phut lich hop le am")\n')
    if guard not in src:
        return None
    ns = dict(vars(dw_reader))
    exec(compile(src.replace(guard, ""), "<dot_bien>", "exec"), ns)  # noqa: S102
    return ns["loss_range"]


def case_mutant_cal():
    mut = mutant_loss_range()
    check("(g) tao duoc dot bien bo chan lich am", mut is not None)
    if mut is None:
        return
    real = dw_reader.loss_range
    dw_reader.loss_range = mut
    try:
        cal = [dict(CAL[0], minutes=Decimal(-480))]
        check("(g) dot bien: (b) lich am khong con DwUnavailable -> test bat duoc", not raises(lambda: lr(cal=cal)))
        # View may cong thang phut lich (view line lay max voi 0 nen an lich am) -> loi reviewer hien o day
        p = oplan()
        rows, _c, fetches, _l, notes = run(p, cal=cal)
        # B65-1 vong sua (luat 5): lich am van ra availability > 100 nhu 12273de, kem ghi chu "Số vô lý ... phút lịch âm"
        check("(g) dot bien: view may ra kho, work am + availability > 100 (dung loi reviewer) %r" % (rows,),
              bool(p.get("dw_source")) and not fetches and isinstance(rows, list) and len(rows) == 1
              and rows[0]["work_minutes"] < 0 and (rows[0]["availability_pct"] or 0) > 100)
        check("(g) dot bien: co ghi chu so vo ly vi phut lich am %r" % (notes,),
              any(n[0].startswith("Số vô lý") and "phút lịch âm" in n[0] for n in notes))
    finally:
        dw_reader.loss_range = real


# ---------------------------------------------------------------- (c2) template that qua QueryBuilder + adapter
def case_templates():
    from app.adapters import mes_api_adapter as maa
    from app.planner.query_builder import QueryBuilder

    for tid, gb, raw, want_dw in (("loss.machine", "equipment", "dừng máy theo máy", True),
                                  ("loss.machine.month", ["equipment", "month"], "dừng máy theo tháng", True),
                                  ("loss.line", "line", "dừng line", True),
                                  ("loss.line.month", ["line", "month"], "dừng line theo tháng", True),
                                  ("loss.machine.shift", ["equipment", "shift"], "dừng máy theo ca", False),
                                  ("loss.line.shift", ["line", "shift"], "dừng line theo ca", False),
                                  ("loss.line.process", ["line", "processType"], "dừng line theo công đoạn", False)):
        p = QueryBuilder().build({"entity": "loss_time", "action": "statistic", "group_by": gb, "metrics": None,
                                  "filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-31"},
                                  "template_id": tid, "raw_query": raw, "auth": {"mes_token": TOKEN}})
        ss._token_cache.clear()
        oe._service = None  # singleton giu cache phan hoi MES giua cac ca -> ca API sau khong goi MES
        MES.reset()
        KHO.reset()
        data_notes.begin()
        try:
            rows = _chay_dich_vu(maa.ApiDataAdapter().execute(p))
        except Exception as e:  # noqa: BLE001
            rows = e
        got_dw = p.get("dw_source") == "sun_core" and not MES.fetches and bool(KHO.loss_calls())
        check("(c2) %s (QueryBuilder, adapter %s) -> %s %r" % (tid, p.get("adapter"), "kho" if want_dw else "API",
                                                              rows if not isinstance(rows, list) else len(rows)),
              isinstance(rows, list) and got_dw == want_dw and (want_dw or (MES.fetches and not KHO.loss_calls())))


# ---------------------------------------------------------------- (e) bao chung tren kho that
def _lit(sql, args):
    for i in range(len(args), 0, -1):
        sql = sql.replace("$%d" % i, "'%s'" % args[i - 1])
    return sql


def _psql(sql):
    r = subprocess.run(["docker", "exec", "-i", "sun_dw", "psql", "-U", "sun_reader", "-d", "sun_core", "-At",
                        "-v", "ON_ERROR_STOP=1"], input=sql, capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError("psql: %s" % r.stderr.strip()[:200])
    return r.stdout.strip()


async def _real_run(*queries):
    """Chay cau hang so tren sun_dw that (sun_reader, chi doc) qua psql; tham so la ngay / ma do test dat."""
    out = []
    for sql, args in queries:
        if sql not in dw_reader.ALL_SQL:
            raise dw_reader.DwUnavailable("cau SQL khong nam trong danh sach hang so")
        a = [str(x) for x in args]
        if sql == dw_reader.SQL_SNAPSHOT:
            out.append([(_psql(_lit(sql, a)),)])
        else:
            out.append(json.loads(_psql("SELECT coalesce(json_agg(x), '[]') FROM (%s) x" % _lit(sql, a))))
    return out


def _sum(sql, args):
    return _psql("SELECT coalesce(sum(rows), 0) || '|' || round(coalesce(sum(minutes), 0), 2) FROM (%s) x"
                 % _lit(sql, [str(x) for x in args])).split("|")


def case_live():
    try:
        ok = _psql("SELECT 1") == "1"
    except Exception as e:  # noqa: BLE001
        ok = False
        print("BO QUA (e) bao chung kho that: %s" % str(e)[:120])
    if not ok:
        return
    dw_reader._run = _real_run
    try:
        for code, fac, frm, to, view, n, m in K:
            ss._token_cache.clear()
            MES.reset()
            data_notes.begin()
            svc = oe.OeeService()
            p = oplan(view, "equipment" if view == "loss_machine" else "line", fac, frm, to)
            data = _chay_dich_vu(svc._load_dw(p, fac, frm, to, view, [p["group_by"]]))
            if data is None:
                check("(e) %s doc kho duoc" % code, False)
                continue
            recs = data["mc_loss"] if view == "loss_machine" else data["line_loss"]
            other = data["line_loss"] if view == "loss_machine" else data["mc_loss"]
            got_n = sum(r["count"] for r in recs)
            got_m = sum(r["minutes"] for r in recs)
            check("(e) %s kho %d doan / %.2f phut = bao chung %d / %.2f" % (code, got_n, got_m, n, m),
                  got_n == n and abs(got_m - m) < 0.005 and not other)
            rows = (svc._view_loss_machine(data, ["equipment"]) if view == "loss_machine"
                    else svc._view_loss_line(data, ["line"]))
            vn = sum(r["loss_count"] for r in rows)
            vm = sum(r["loss_minutes"] for r in rows)
            # Moi dong lam tron 0,1 phut -> tong dong lech toi da 0,05 x so dong
            check("(e) %s qua _view_loss_*: %d doan / %.1f phut, %d dong" % (code, vn, vm, len(rows)),
                  vn == n and abs(vm - m) <= 0.05 * len(rows) + 1e-9 and len(MES.fetches) == 0)
            # Noi bang ten khong nhan doi: tong sau noi = tong bang gop truc tiep
            scope = "machine" if view == "loss_machine" else "production"
            api_fac = "DJVN1" if fac == "DJVN" else "FAC01"
            direct = _psql("SELECT sum(rows) || '|' || round(sum(minutes), 2) FROM core.facts_daily_loss "
                           "WHERE factory = '%s' AND scope = '%s' AND is_valid AND date BETWEEN '%s' AND '%s'"
                           % (api_fac, scope, frm, to)).split("|")
            check("(e) %s tong sau noi dim = tong truoc noi %r" % (code, direct),
                  int(direct[0]) == got_n and abs(float(direct[1]) - got_m) < 0.005)
            # Dot bien SQL tren kho that: bo loc scope -> so khac. DJVN chua co dong production nao -> dot bien
            # khong doi so, chi TMS chung minh duoc
            for name, mut in (mutants()[:1] if fac == "TMS" else ()):
                s = _sum(mut, (api_fac, frm, to, scope))
                check("(e) %s dot bien %s -> so khac (%s)" % (code, name, s), int(s[0]) != n)
        fac, a, b, n_ok, m_ok, n_bad, m_bad = K_INVALID
        try:
            got = _chay_dich_vu(dw_reader.loss_range(fac, "machine", a, b))
        except dw_reader.DwUnavailable as e:
            # Bo loc is_valid -> phut am lot vao "hop le" -> loss_range tu choi: van la HONG, khong phai crash
            check("(e) TMS 2024-09 may doc duoc (%s)" % e, False)
            return
        gn, gm = sum(r["count"] for r in got["rows"]), sum(r["minutes"] for r in got["rows"])
        check("(e) TMS 2024-09 may: hop le %d / %.2f, loai %d / %.2f" % (gn, gm, got["bad_rows"], got["bad_minutes"]),
              gn == n_ok and abs(gm - m_ok) < 0.005 and got["bad_rows"] == n_bad
              and abs(got["bad_minutes"] - m_bad) < 0.005)
        s = _sum(dict(mutants())["bo loc is_valid"], (fac, a, b, "machine"))
        check("(e) dot bien bo is_valid tren 2024-09 -> so khac (%s)" % s, int(s[0]) != n_ok)
    finally:
        dw_reader._run = KHO.run


def main():
    mes_gateway.request = MES.request
    dw_reader._run = KHO.run
    try:
        env()
        case_sql()
        case_loss_range()
        case_dw_path()
        case_api_paths()
        case_mutant_cal()
        case_templates()
        case_live()
    finally:
        mes_gateway.request = REAL["request"]
        dw_reader._run = REAL["_run"]
        for k, v in SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
