# -*- coding: utf-8 -*-
"""B09d4 — OEE (OA x OP x OQ) theo thang lich da dong doc tu core.facts_daily_line_oee.

Luat: OP = ideal_minutes / (work - line_loss) (B08b, H11=a tact lenh SX); tact luon la giay (H13): OP > 100 % giu dung
so + ghi chu bat thuong, khong doi don vi, khong de trong; no_tact_qty > 0 -> OP trong + "N sp khong co tact time".
Chay OeeService.execute THAT; chi thay mes_gateway.request (kiem token + API) va dw_reader._run (kho gia):
  (a) SQL_OEE_RANGE hang so, trong ALL_SQL, chi core.facts_daily_line_oee, $1..$3, khong ';'
  (b) oee_range: Decimal -> float, work NULL giu None, cot khac NULL / NaN / Inf / chu / am -> DwUnavailable,
      -0 / 0 nhan; thieu cot (kho truoc B08b) -> DwUnavailable + log rieng
  (c) FAC01 11/2025: ideal 5.641,8 / van hanh 6.095 -> OP 92,56 % (cong roi moi chia, khong trung binh ti le);
      moi cot = _view_oee di duong API cung so; 0 luot MES du lieu, 1 luot kiem token; nhom line/thang/ngay/qua nam
  (d) OP > 100 % (DJVN PR01 1.248 %) giu so, ghi chu "Số vô lý" + "bất thường theo số liệu"
  (e) no_tact_qty > 0 -> OP trong nhom do + ghi chu so sp
  (f) kho thieu cot -> API, log, khong exception
  (g) kho rong / thieu thang / DJVN truoc go-live / khong san luong / loi ket noi -> API; work None -> OA None
  (h) work = loss -> OP None, OA 0; loss > work -> OA am (nhu API), OP None
  (i) thang mo / nhom ca / cong doan / DW tat / khong token / MES TEST / nha may la / from > to -> khong doc kho
  (m) dot bien: trung binh ti le, cat OP > 100, work NULL -> 0, bo log thieu cot, bo chan am, bo no_tact
Chay:  python tests/test_dw_month_b09d4.py   (tu thu muc Backend). Khong goi Groq / MES / kho that.
"""
import contextlib
import asyncio
import inspect
import io
import json
import logging
import os
import re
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


def env():
    os.environ["DW_READ_ENABLED"] = "true"
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["DW_READER_PASSWORD"] = "Pw!b09d4#x"
    os.environ.pop("DW_READ_TIMEOUT_S", None)
    os.environ.pop("MES_FACTORY_DEFAULT_PARAMS", None)
    os.environ["EXTERNAL_API_TOKEN"] = "svc-token-b09d4"
    os.environ.pop("MES_API_TOKEN", None)
    os.environ["MES_FACTORY_BASE_URLS"] = json.dumps(BASES)
    os.environ["EXTERNAL_API_BASE_URL"] = "http://khong-duoc-dung:1"
    os.environ["EXTERNAL_API_PREFIX"] = "/api/rest/v1"


env()

from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.dw import gio_vn  # noqa: E402  (B61: 'hom nay' cua app la ngay VN)
from app.adapters import oee_service as oe  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402

fails = 0
total = 0
TOKEN = "tokB09d4-Nguoi-Hoi-77bb"
D = date


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


class Logs(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.msgs = []

    def emit(self, record):
        self.msgs.append(record.getMessage())


LOGS = Logs()
for _n in ("app.adapters.dw_reader", "app.adapters.oee_service", "app.adapters.supply_service"):
    logging.getLogger(_n).addHandler(LOGS)
    logging.getLogger(_n).setLevel(logging.DEBUG)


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


def dec(v):
    return v if v is None or isinstance(v, (Decimal, str, float)) else Decimal(str(v))


def orow(fac, d, line, work, loss, out, dq, ideal, nt=0):
    return {"_f": fac, "date": d, "line_code": line, "work_minutes": dec(work), "line_loss_minutes": dec(loss),
            "out_qty": dec(out), "defect_qty_manual": dec(dq), "ideal_minutes": dec(ideal), "no_tact_qty": dec(nt)}


# TMS 11/2025: L1 hai ngay co lich -> ideal 3000 + 2641,8 = 5641,8; van hanh (3500-300) + (3200-305) = 6095 -> 92,56 %
# (trung binh ti le ngay = (93,75 + 91,25)/2 = 92,50 -> sai). L2: ngay 05 khong lich (work NULL) van co san luong.
# L3: chi ngay khong lich -> OA trong. Thang 12/2025 + 01/2026 cho ca qua nam.
OEE = [orow("FAC01", D(2025, 11, 3), "L1", 3500, 300, 1000, 10, "3000.0"),
       orow("FAC01", D(2025, 11, 4), "L1", 3200, 305, 900, 5, "2641.8"),
       orow("FAC01", D(2025, 11, 3), "L2", 480, 30, 200, 2, 400),
       orow("FAC01", D(2025, 11, 5), "L2", None, 0, 50, 0, 20),
       orow("FAC01", D(2025, 11, 6), "L3", None, 0, 10, 1, 5),
       orow("FAC01", D(2025, 12, 15), "L1", 400, 40, 100, 0, 300),
       orow("FAC01", D(2026, 1, 10), "L1", 500, 0, 120, 6, 450),
       # DJVN 09/2026: PR01 dap 1.248 %; A1 lap rap binh thuong
       orow("DJVN1", D(2026, 9, 2), "PR01", 1000, 0, 2440000, 0, 12480),
       orow("DJVN1", D(2026, 9, 2), "A1", 600, 100, 300, 3, 400)]


class Kho:
    def __init__(self):
        self.reset()

    def reset(self, snap="raw_tms_20261005", oee=None, fail=None):
        self.snap = snap
        self.oee = OEE if oee is None else oee
        self.fail = fail
        self.calls = []

    async def run(self, *queries):
        out = []
        for sql, args in queries:
            if sql not in dw_reader.ALL_SQL:
                raise dw_reader.DwUnavailable("cau SQL khong nam trong danh sach hang so")
            self.calls.append((sql, args))
            if self.fail and sql == dw_reader.SQL_OEE_RANGE:
                raise dw_reader.DwUnavailable(self.fail)
            if sql == dw_reader.SQL_SNAPSHOT:
                out.append([(self.snap,)])
            elif sql == dw_reader.SQL_OEE_RANGE:
                out.append([r for r in self.oee if r["_f"] == args[0] and args[1] <= r["date"] <= args[2]])
            else:
                out.append([])
        return out

    def oee_calls(self):
        return [a for s, a in self.calls if s == dw_reader.SQL_OEE_RANGE]


MES = Mes()
KHO = Kho()
REAL = {"request": mes_gateway.request, "_run": dw_reader._run}


def oplan(gb="line", factory="TMS", frm="2025-11-01", to="2025-11-30", token=TOKEN, raw="OEE theo line"):
    p = {"filters": {"factoryCode": factory, "from": frm, "to": to}, "fixed_params": {"view": "oee"},
         "group_by": gb, "raw_query": raw}
    if token is not None:
        p["auth"] = {"mes_token": token}
    return p


# BAI 54 v3 — ly do khai o file nay: run() goi thang OeeService().execute (duong kho / API), ca 'khong token' = che do dich vu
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


def run(p, check_code=200, **kho):
    """(rows, luot kiem token, luot MES du lieu, luot doc OEE kho, ghi chu)."""
    ss._token_cache.clear()
    MES.reset(check_code)
    KHO.reset(**kho)
    LOGS.msgs.clear()
    data_notes.begin()
    try:
        rows = _chay_dich_vu(oe.OeeService().execute(p))
    except Exception as e:  # noqa: BLE001
        rows = e
    return rows, MES.checks, MES.fetches, KHO.oee_calls(), data_notes.snapshot()["notes"]


def raises(fn):
    try:
        fn()
    except dw_reader.DwUnavailable:
        return True
    return False


def by(rows, *keys):
    return {tuple(r.get(k) for k in keys): r for r in rows} if isinstance(rows, list) else {}


def vi(notes):
    return " ".join(n[0] for n in notes)


# ---------------------------------------------------------------- (a) SQL
def sql_ok(s):
    if not isinstance(s, str) or ";" in s or "%" in s or "{" in s or not s.lstrip().upper().startswith("SELECT"):
        return False
    cols = ("date", "line_code", "work_minutes", "line_loss_minutes", "out_qty", "defect_qty_manual",
            "ideal_minutes", "no_tact_qty")
    return (all(re.search(r"\b%s\b" % c, s) for c in cols) and "factory = $1" in s
            and "date BETWEEN $2 AND $3" in s and "/" not in s and "op_pct" not in s
            and re.findall(r"\b(?:FROM|JOIN)\s+([A-Za-z_][\w.]*)", s, re.I) == ["core.facts_daily_line_oee"])


def case_sql():
    s = dw_reader.SQL_OEE_RANGE
    check("(a) SQL_OEE_RANGE trong ALL_SQL, cau cu van con",
          s in dw_reader.ALL_SQL and all(x in dw_reader.ALL_SQL for x in (
              dw_reader.SQL_CLOSED_PERIOD, dw_reader.SQL_SNAPSHOT, dw_reader.SQL_DEFECT_RANGE, dw_reader.SQL_PO_RANGE,
              dw_reader.SQL_LOSS_RANGE, dw_reader.SQL_LOSS_CAL)))
    check("(a) SQL_OEE_RANGE dat dieu kien (chi facts_daily_line_oee, $1..$3, khong ';', khong chia)", sql_ok(s))
    for name, m in (("bo loc ngay", s.replace(" AND date BETWEEN $2 AND $3", "")),
                    ("bo loc nha may", s.replace("factory = $1 AND ", "")),
                    ("them ';'", s + ";"), ("bo ideal_minutes", s.replace("ideal_minutes, ", "")),
                    ("tinh op_pct trong SQL", s.replace("no_tact_qty FROM", "no_tact_qty, ideal_minutes / "
                                                        "work_minutes AS op_pct FROM"))):
        check("(a) dot bien SQL %s -> bat duoc" % name, m != s and not sql_ok(m))


# ---------------------------------------------------------------- (b) oee_range
def orr(oee=None, fail=None, fac="FAC01", frm=D(2025, 11, 1), to=D(2025, 11, 30), fn=None):
    KHO.reset(oee=oee, fail=fail)
    LOGS.msgs.clear()
    return asyncio.run((fn or dw_reader.oee_range)(fac, frm, to))


def b_ok(fn=None):
    """Nhom dieu kien (b) — dung lai cho dot bien."""
    out = []
    got = orr(fn=fn)
    rows = got["rows"]
    out.append(("tham so ma goc + ngay", KHO.calls[0][1] == ("FAC01", D(2025, 11, 1), D(2025, 11, 30))))
    out.append(("mot ket noi 2 cau", len(KHO.calls) == 2))
    out.append(("5 dong thang 11", len(rows) == 5))
    r0 = rows[0]
    out.append(("Decimal -> float, ngay ISO", isinstance(r0["ideal_minutes"], float) and r0["ideal_minutes"] == 3000.0
                and r0["date"] == "2025-11-03" and r0["work_minutes"] == 3500.0))
    out.append(("work NULL giu None", rows[3]["work_minutes"] is None and rows[4]["work_minutes"] is None))
    out.append(("ban sao 05/10", got["snapshot"] == "05/10"))
    for col in ("work_minutes",) + dw_reader.OEE_NUM_COLS:
        for bad in (Decimal("NaN"), Decimal("Infinity"), float("-inf"), "abc", Decimal("1e400"), Decimal(-1),
                    Decimal("-0.5"), -3.0):
            out.append(("%s %r -> DwUnavailable" % (col, bad),
                        raises(lambda: orr(oee=[dict(OEE[0], **{col: bad})], fn=fn))))
        out.append(("%s -0 / 0 nhan" % col,
                    not raises(lambda: orr(oee=[dict(OEE[0], **{col: Decimal("-0")})], fn=fn))
                    and not raises(lambda: orr(oee=[dict(OEE[0], **{col: Decimal(0)})], fn=fn))))
    for col in dw_reader.OEE_NUM_COLS:
        out.append(("%s NULL -> DwUnavailable (bang luon coalesce 0)" % col,
                    raises(lambda: orr(oee=[dict(OEE[0], **{col: None})], fn=fn))))
    # loi o dong thu hai (dong dau tot) van chan ca cau
    out.append(("am o dong thu hai -> DwUnavailable",
                raises(lambda: orr(oee=[OEE[0], dict(OEE[1], out_qty=Decimal(-1))], fn=fn))))
    miss = 'UndefinedColumnError: column "ideal_minutes" does not exist'
    out.append(("thieu cot -> DwUnavailable", raises(lambda: orr(fail=miss, fn=fn))))
    out.append(("thieu cot -> log 'chua dung lai B08b'", any("chua dung lai B08b" in m for m in LOGS.msgs)))
    raises(lambda: orr(fail="ConnectionRefusedError: gia", fn=fn))
    out.append(("loi ket noi -> khong log nham thieu cot", not any("B08b" in m for m in LOGS.msgs)))
    return out


def case_oee_range():
    for name, ok in b_ok():
        check("(b) " + name, ok)


# ---------------------------------------------------------------- (c) duong kho + so voi duong API
OUT_COLS = ("work_minutes", "loss_minutes", "operating_minutes", "work_days", "oa_pct", "actual_qty",
            "ideal_minutes", "op_pct", "defect_count", "oq_pct", "oee_pct")


def api_data():
    """Cung so voi OEE thang 11 nhung o dang _load cua API: lich theo cong doan (L1 hai cong doan, max), dung la tung
    doan, san luong tung luot quet, loi tung ban ghi."""
    cal = {("P1", "2025-11-03", "SHIFT 1"): 3500.0, ("P1b", "2025-11-03", "SHIFT 1"): 2000.0,
           ("P1", "2025-11-04", "SHIFT 1"): 3200.0, ("P2", "2025-11-03", "SHIFT 1"): 480.0}
    pl = {"P1": "L1", "P1b": "L1", "P2": "L2"}

    def loss(ln, d, m):
        return {"line": ln, "process": None, "date": d, "shift": "SHIFT 1", "minutes": m, "productive": True}

    def scan(ln, d, q, im):
        return {"line": ln, "date": d, "po": "PO", "qty": q, "ideal_minutes": im, "no_tact_qty": 0.0}

    scans = [scan("L1", "2025-11-03", 600.0, 1800.0), scan("L1", "2025-11-03", 400.0, 1200.0),
             scan("L1", "2025-11-04", 900.0, 2641.8), scan("L2", "2025-11-03", 200.0, 400.0),
             scan("L2", "2025-11-05", 50.0, 20.0), scan("L3", "2025-11-06", 10.0, 5.0)]
    defects = [{"line": "L1", "date": "2025-11-03", "qty": 10.0}, {"line": "L1", "date": "2025-11-04", "qty": 5.0},
               {"line": "L2", "date": "2025-11-03", "qty": 2.0}, {"line": "L3", "date": "2025-11-06", "qty": 1.0}]
    return {"cal_proc": cal, "proc_line": pl, "line_loss": [loss("L1", "2025-11-03", 100.0),
                                                            loss("L1", "2025-11-03", 200.0),
                                                            loss("L1", "2025-11-04", 305.0),
                                                            loss("L2", "2025-11-03", 30.0)],
            "mc_loss": [], "po": [], "defects": defects, "scans": scans, "scan_off_range": 0,
            "scan_rows": len(scans), "scan_truncated": False, "defect_truncated": False}


def same(a, b):
    if a is None or b is None:
        return a is b
    return abs(float(a) - float(b)) < 0.011


def c_ok(rows):
    """Dieu kien so cua (c) theo line x thang — dung lai cho dot bien."""
    m = by(rows, "line", "month")
    l1 = m.get(("L1", "2025-11"))
    if not l1:
        return False
    return (l1["op_pct"] == 92.56 and l1["operating_minutes"] == 6095.0 and l1["ideal_minutes"] == 5641.8
            and l1["oa_pct"] == round(6095 / 6700 * 100, 2) and l1["oq_pct"] == round(1885 / 1900 * 100, 2)
            and l1["oee_pct"] == round(6095 / 6700 * 5641.8 / 6095 * 1885 / 1900 * 100, 2)
            and l1["work_days"] == 2 and l1["actual_qty"] == 1900.0 and l1["defect_count"] == 15.0)


def case_dw_path():
    p = oplan(["line", "month"])
    rows, checks, fetches, calls, notes = run(p)
    check("(c) 0 luot MES du lieu, 1 luot kiem token %r" % ((len(fetches), len(checks)),),
          isinstance(rows, list) and not fetches and len(checks) == 1)
    check("(c) dw_source sun_core, ma goc FAC01, dung khoang %r" % (calls,),
          p.get("dw_source") == "sun_core" and calls == [("FAC01", D(2025, 11, 1), D(2025, 11, 30))])
    check("(c) L1 11/2025: OP 92,56 %% (5641,8 / 6095, cong roi chia), OA/OQ/OEE %r"
          % (by(rows, "line", "month").get(("L1", "2025-11")),), c_ok(rows))
    check("(c) khong phai trung binh ti le ngay (92,50)", round((3000 / 3200 + 2641.8 / 2895) / 2 * 100, 2) != 92.56)
    check("(c) plan_qty None (kho khong co ke hoach, khong ghi 0) %r" % ([r.get("plan_qty") for r in rows]
                                                                      if isinstance(rows, list) else rows,),
          isinstance(rows, list) and rows and all(r["plan_qty"] is None for r in rows))
    # So voi _view_oee di duong API cung so (lich nhieu cong doan, nhieu luot quet)
    data_notes.begin()
    api_rows = oe.OeeService()._view_oee(api_data(), ["line", "month"])
    km, am = by(rows, "line", "month"), by(api_rows, "line", "month")
    check("(c) cung tap nhom voi duong API %r / %r" % (sorted(km), sorted(am)), sorted(km) == sorted(am))
    for k in sorted(am):
        if k in km:
            diff = [c for c in OUT_COLS if not same(km[k].get(c), am[k].get(c))]
            check("(c) %s cot bang duong API (lech %s)" % (k, diff), not diff)
            check("(c) %s tap cot nhu API" % (k,), set(km[k]) == set(am[k]) | {"factoryCode"})
    l2, l3 = km.get(("L2", "2025-11"), {}), km.get(("L3", "2025-11"), {})
    check("(g) L2: ngay khong lich van cong san luong (250), work_days 1 %r" % (l2,),
          l2.get("actual_qty") == 250.0 and l2.get("work_days") == 1 and l2.get("work_minutes") == 480.0)
    check("(g) L3 chi ngay khong lich: OA None, OP None, van co san luong + OQ %r" % (l3,),
          l3.get("oa_pct") is None and l3.get("op_pct") is None and l3.get("actual_qty") == 10.0
          and l3.get("oq_pct") == 90.0 and l3.get("work_days") == 0)
    v = vi(notes)
    check("(c) ghi chu nguon: kho ban sao 05/10 (FAC01), giay/san pham, lech nhe MES %r" % v[:300],
          "OEE từ 01/11/2025 đến 30/11/2025" in v and "kho bản sao 05/10 (FAC01" in v
          and "giây/sản phẩm" in v and "Kế hoạch (plan) không đọc từ kho" in v)
    check("(c) khong co ghi chu bat thuong / thieu tact khi so binh thuong",
          "bất thường" not in v and "tact time (lệnh" not in v and "Số vô lý" not in v)
    en = " ".join(n[1] for n in notes)
    check("(c) ghi chu EN", "OEE from 01/11/2025 to 30/11/2025" in en and "seconds/unit" in en)

    # Nhom theo line (mac dinh) / theo ngay / tron khoang con trong thang / mot ngay
    rows, _c, fetches, _k, _n = run(oplan("line"))
    check("(c) nhom line: L1 OP 92,56 %r" % (by(rows, "line").get(("L1",)),),
          not fetches and by(rows, "line").get(("L1",), {}).get("op_pct") == 92.56)
    rows, _c, fetches, _k, _n = run(oplan(["line", "date"]))
    d = by(rows, "line", "date")
    check("(c) nhom ngay: L1 03/11 93,75, 04/11 91,25 %r" % (sorted(d),),
          not fetches and d.get(("L1", "2025-11-03"), {}).get("op_pct") == 93.75
          and d.get(("L1", "2025-11-04"), {}).get("op_pct") == 91.25)
    rows, _c, fetches, calls, _n = run(oplan("line", frm="2025-11-04", to="2025-11-20"))
    l1 = by(rows, "line").get(("L1",), {})
    check("(c) khoang le 04..20/11 -> kho, chi ngay trong khoang %r" % (calls,),
          not fetches and calls == [("FAC01", D(2025, 11, 4), D(2025, 11, 20))]
          and l1.get("op_pct") == round(2641.8 / 2895 * 100, 2) and ("L3",) in by(rows, "line"))
    rows, _c, fetches, calls, _n = run(oplan("line", frm="2025-11-03", to="2025-11-03"))
    check("(c) mot ngay 03/11 -> kho %r" % (by(rows, "line").get(("L1",)),),
          not fetches and by(rows, "line").get(("L1",), {}).get("op_pct") == 93.75)
    # Qua nam: 12/2025 + 01/2026, nhom thang
    rows, _c, fetches, calls, _n = run(oplan(["line", "month"], frm="2025-12-01", to="2026-01-31"))
    m = by(rows, "line", "month")
    check("(c) qua nam: hai thang tach rieng %r" % (sorted(m),),
          not fetches and m.get(("L1", "2025-12"), {}).get("op_pct") == round(300 / 360 * 100, 2)
          and m.get(("L1", "2026-01"), {}).get("op_pct") == 90.0 and m.get(("L1", "2026-01"), {}).get("oq_pct") == 95.0)
    # Nhieu thang (11 + 12) nhom line: cong ca hai thang roi moi chia
    rows, _c, fetches, _k, _n = run(oplan("line", frm="2025-11-01", to="2025-12-31"))
    check("(c) 11+12 nhom line: (5641,8 + 300) / (6095 + 360) %r" % (by(rows, "line").get(("L1",)),),
          not fetches and by(rows, "line").get(("L1",), {}).get("op_pct") == round(5941.8 / 6455 * 100, 2))
    # Hai line_id cung ma, cung ngay (bang khoa line_id x ngay): cong ca hai, khong max / khong mat dong
    dup = [OEE[0], orow("FAC01", D(2025, 11, 3), "L1", 500, 100, 50, 0, 200)]
    rows, _c, fetches, _k, _n = run(oplan("line"), oee=dup)
    l1 = by(rows, "line").get(("L1",), {})
    check("(c) hai line_id cung ma L1 -> cong: work 4000, loss 400, OP (3200/3600) %r" % (l1,),
          not fetches and l1.get("work_minutes") == 4000.0 and l1.get("loss_minutes") == 400.0
          and l1.get("op_pct") == round(3200 / 3600 * 100, 2) and l1.get("actual_qty") == 1050.0)
    # line_code NULL -> nhom '?' nhu API, khong mat san luong
    rows, _c, fetches, _k, _n = run(oplan("line"), oee=OEE[:2] + [orow("FAC01", D(2025, 11, 7), None, 100, 0, 9, 0, 50)])
    check("(c) line NULL -> nhom '?' %r" % (by(rows, "line").get(("?",)),),
          not fetches and by(rows, "line").get(("?",), {}).get("actual_qty") == 9.0)


# ---------------------------------------------------------------- (d) OP > 100 %
def d_ok(rows, notes):
    pr = by(rows, "line").get(("PR01",), {})
    v = vi(notes)
    return (pr.get("op_pct") == 1248.0 and pr.get("oa_pct") == 100.0 and pr.get("oee_pct") == 1248.0
            and "Số vô lý" in v and "kiểm tra lịch làm việc." in v and "bất thường theo số liệu" in v
            and "PR01 OP 1248,00%" in v and "không tự đổi đơn vị" in v)


def case_over():
    p = oplan("line", factory="DJVN", frm="2026-09-01", to="2026-09-30")
    rows, _c, fetches, calls, notes = run(p, snap="raw_djvn_20261005")
    check("(d) DJVN 09/2026 -> kho DJVN1 %r" % (calls,), not fetches and calls and calls[0][0] == "DJVN1")
    check("(d) PR01 OP 1.248 %% giu so, ghi chu bat thuong %r / %r" % (by(rows, "line").get(("PR01",)),
                                                                         vi(notes)[-400:]), d_ok(rows, notes))
    a1 = by(rows, "line").get(("A1",), {})
    check("(d) A1 binh thuong khong bi ghi bat thuong %r" % (a1,),
          a1.get("op_pct") == 80.0 and "A1 OP" not in vi(notes))


# ---------------------------------------------------------------- (e) thieu tact
def e_ok(rows, notes):
    m = by(rows, "line")
    v = vi(notes)
    return (m.get(("L1",), {}).get("op_pct") is None and m.get(("L1",), {}).get("oa_pct") is not None
            and m.get(("L1",), {}).get("oq_pct") is not None and m.get(("L2",), {}).get("op_pct") is not None
            and "7 sp không có tact time" in v and "OP để trống ở 1 nhóm (L1)" in v)


def case_no_tact():
    oee = [dict(OEE[0], no_tact_qty=Decimal(7))] + OEE[1:3]
    rows, _c, fetches, _k, notes = run(oplan("line"), oee=oee)
    check("(e) no_tact 7 -> OP L1 trong, L2 con, ghi chu 7 sp %r / %r" % (by(rows, "line"), vi(notes)[-300:]),
          not fetches and e_ok(rows, notes))
    rows, _c, fetches, _k, notes = run(oplan("line"), oee=[dict(OEE[0], no_tact_qty=Decimal("2.5"))])
    check("(e) no_tact le 2,5 sp -> ghi chu '2,5 sp'", "2,5 sp không có tact time" in vi(notes))


# ---------------------------------------------------------------- (f)(g)(h)(i) duong API
def case_api_paths():
    def api(name, p, check_code=200, expect_checks=None, expect_db=None, **kho):
        rows, checks, fetches, calls, notes = run(p, check_code=check_code, **kho)
        check("(i) %s -> duong API (co luot MES du lieu) %r" % (name, rows if not isinstance(rows, list) else ""),
              isinstance(rows, list) and len(fetches) >= 1)
        check("(i) %s -> khong ghi chu kho, khong dw_source" % name,
              not any("kho bản sao" in n[0] for n in notes) and not p.get("dw_source"))
        if expect_checks is not None:
            check("(i) %s -> %d luot kiem token (co %d)" % (name, expect_checks, len(checks)),
                  len(checks) == expect_checks)
        if expect_db is not None:
            check("(i) %s -> %s doc kho" % (name, "co" if expect_db else "khong"), bool(calls) == expect_db)
        return rows

    api("khong token", oplan(token=None), expect_checks=0, expect_db=False)
    api("FAC01 (MES TEST)", oplan(factory="FAC01"), expect_checks=0, expect_db=False)
    api("DJVN1 (MES TEST)", oplan(factory="DJVN1"), expect_checks=0, expect_db=False)
    api("nha may la", oplan(factory="XYZ"), expect_checks=0, expect_db=False)
    api("token bi tu choi (601)", oplan(), check_code=601, expect_checks=1)
    os.environ["DW_READ_ENABLED"] = "false"
    try:
        api("tat DW_READ_ENABLED", oplan(), expect_checks=0, expect_db=False)
    finally:
        os.environ["DW_READ_ENABLED"] = "true"
    api("thang mo (2099-01)", oplan(frm="2099-01-01", to="2099-01-31"), expect_checks=0, expect_db=False)
    api("thang hien tai", oplan(frm=gio_vn.hom_nay().replace(day=1).isoformat(), to=gio_vn.hom_nay().isoformat()),
        expect_checks=0, expect_db=False)
    api("ban sao chua qua cuoi thang (ban sao 30/11)", oplan(), snap="raw_tms_20251130", expect_db=False)
    api("from/to rong", oplan(frm="", to=""), expect_checks=0, expect_db=False)
    api("from > to", oplan(frm="2025-11-30", to="2025-11-01"), expect_checks=0, expect_db=False)
    api("ngay hong", oplan(frm="2025-11-xx"), expect_checks=0, expect_db=False)
    pf = oplan()
    pf["filters"].pop("factoryCode")
    # B10g: thieu factoryCode -> ThieuNhaMay (app hoi lai): khong kho, khong kiem token, khong luot MES nao
    rows, checks, fetches, calls, notes = run(pf)
    check("(i) thieu factoryCode -> ThieuNhaMay, 0 kiem, 0 MES, 0 kho (%r, %d, %d, %s)"
          % (type(rows).__name__, len(checks), len(fetches), calls),
          type(rows).__name__ == "ThieuNhaMay" and not checks and not fetches and not calls)
    api("nhom theo ca", oplan(["line", "shift"]), expect_checks=0, expect_db=False)
    api("nhom theo cong doan", oplan(["line", "process"]), expect_checks=0, expect_db=False)
    api("nhom la (model)", oplan(["line", "model"]), expect_checks=0, expect_db=False)
    # (f) kho thieu cot B08b
    rows = api("kho thieu cot ideal_minutes", oplan(),
               fail='UndefinedColumnError: column "ideal_minutes" does not exist', expect_db=True)
    check("(f) thieu cot -> log 'chua dung lai B08b', khong exception",
          isinstance(rows, list) and any("chua dung lai B08b" in m for m in LOGS.msgs))
    api("kho loi ket noi", oplan(), fail="ConnectionRefusedError: gia", expect_db=True)
    # (g)
    api("kho rong", oplan(), oee=[], expect_db=True)
    api("kho thieu thang (10 + 11, chi co 11)", oplan(frm="2025-10-01", to="2025-11-30"), expect_db=True)
    api("DJVN 11/2025 truoc go-live (kho khong dong)", oplan(factory="DJVN"), snap="raw_djvn_20261005",
        expect_db=True)
    api("mot ngay khong co dong (02/11)", oplan(frm="2025-11-02", to="2025-11-02"), expect_db=True)
    api("kho khong co san luong ca khoang", oplan(),
        oee=[orow("FAC01", D(2025, 11, 3), "L1", 480, 0, 0, 0, 0)], expect_db=True)
    api("kho NaN", oplan(), oee=[dict(OEE[0], out_qty=Decimal("NaN"))], expect_db=True)
    api("kho am", oplan(), oee=[dict(OEE[0], line_loss_minutes=Decimal(-1))], expect_db=True)
    api("kho ideal NULL", oplan(), oee=[dict(OEE[0], ideal_minutes=None)], expect_db=True)
    # (h) work = loss -> van hanh 0: OP None, OA 0, khong ZeroDivision; loss > work -> OA am nhu API, OP None
    rows, _c, fetches, _k, _n = run(oplan("line"), oee=[orow("FAC01", D(2025, 11, 3), "L1", 480, 480, 10, 0, 5)])
    l1 = by(rows, "line").get(("L1",), {})
    check("(h) work = loss -> kho, OA 0, OP None, OEE None %r" % (rows,),
          not fetches and l1.get("oa_pct") == 0.0 and l1.get("op_pct") is None and l1.get("oee_pct") is None)
    rows, _c, fetches, _k, _n = run(oplan("line"), oee=[orow("FAC01", D(2025, 11, 3), "L1", 400, 500, 10, 0, 5)])
    l1 = by(rows, "line").get(("L1",), {})
    check("(h) loss > work -> OA -25 (nhu API), OP None %r" % (rows,),
          not fetches and l1.get("oa_pct") == -25.0 and l1.get("op_pct") is None)
    rows, _c, fetches, _k, _n = run(oplan("line"), oee=[orow("FAC01", D(2025, 11, 3), "L1", 0, 0, 10, 1, 5)])
    l1 = by(rows, "line").get(("L1",), {})
    check("(h) work 0 -> OA None, OP None, OQ 90 %r" % (rows,),
          not fetches and l1.get("oa_pct") is None and l1.get("op_pct") is None and l1.get("oq_pct") == 90.0)


# ---------------------------------------------------------------- (m) dot bien
def _mut(fn, old, new, ns_mod):
    src = textwrap.dedent(inspect.getsource(fn))
    if old not in src:
        return None
    ns = dict(vars(ns_mod))
    exec(compile(src.replace(old, new), "<dot_bien>", "exec"), ns)  # noqa: S102
    return ns[fn.__name__]


def case_mutants():
    # 1. Trung binh ti le ngay thay vi cong roi chia: dung bang theo ngay, lay trung binh OP -> c_ok phai tu choi
    rows, _c, _f, _k, _n = run(oplan(["line", "date"]))
    ops = [r["op_pct"] for r in rows if r["line"] == "L1" and r["op_pct"] is not None]
    fake = [{"line": "L1", "month": "2025-11", "op_pct": round(sum(ops) / len(ops), 2), "operating_minutes": 6095.0,
             "ideal_minutes": 5641.8, "oa_pct": round(6095 / 6700 * 100, 2), "oq_pct": round(1885 / 1900 * 100, 2),
             "oee_pct": None, "work_days": 2, "actual_qty": 1900.0, "defect_count": 15.0}]
    check("(m) dot bien trung binh ti le (%s) -> (c) bat duoc" % (fake[0]["op_pct"],), not c_ok(fake))

    # 2. Cat OP > 100 %
    real_after = oe.OeeService.__dict__["_dw_oee_after"]
    m = _mut(real_after.__func__, '        r["plan_qty"] = None\n',
             '        r["plan_qty"] = None\n'
             '        if r.get("op_pct") is not None:\n'
             '            r["op_pct"] = min(r["op_pct"], 100.0)\n', oe)
    check("(m) tao duoc dot bien cat OP", m is not None)
    if isinstance(m, staticmethod):
        m = m.__func__  # nguon co dong @staticmethod -> exec ra staticmethod
    if m is not None:
        oe.OeeService._dw_oee_after = staticmethod(m)
        try:
            rows, _c, _f, _k, notes = run(oplan("line", factory="DJVN", frm="2026-09-01", to="2026-09-30"),
                                          snap="raw_djvn_20261005")
            check("(m) dot bien cat OP > 100 -> (d) bat duoc", not d_ok(rows, notes))
        finally:
            oe.OeeService._dw_oee_after = real_after

    # 3. work NULL -> 0 trong oee_range
    m = _mut(dw_reader.oee_range, 'rec.setdefault("work_minutes", None)', 'rec.setdefault("work_minutes", 0.0)',
             dw_reader)
    check("(m) tao duoc dot bien work NULL -> 0", m is not None)
    if m is not None:
        res = dict(b_ok(m))
        check("(m) dot bien work NULL -> 0 -> (b) bat duoc", not res["work NULL giu None"])
        real = dw_reader.oee_range
        dw_reader.oee_range = m
        try:
            rows, _c, _f, _k, _n = run(oplan(["line", "month"]))
            l3 = by(rows, "line", "month").get(("L3", "2025-11"), {})
            check("(m) dot bien work NULL -> 0 -> L3 work_days 1 (dung la 0) %r" % (l3,), l3.get("work_days") == 1)
        finally:
            dw_reader.oee_range = real

    # 4. Bo nhanh log thieu cot
    m = _mut(dw_reader.oee_range,
             '"UndefinedColumn" in str(e) or "ideal_minutes" in str(e) or "no_tact_qty" in str(e)', 'False',
             dw_reader)
    check("(m) tao duoc dot bien bo nhanh thieu cot", m is not None)
    if m is not None:
        res = dict(b_ok(m))
        check("(m) dot bien bo nhanh thieu cot -> (b) bat duoc", not res["thieu cot -> log 'chua dung lai B08b'"])

    # 5. Bo chan so am
    m = _mut(dw_reader.oee_range, "            if v < 0:\n", "            if False:\n", dw_reader)
    check("(m) tao duoc dot bien bo chan am", m is not None)
    if m is not None:
        res = dict(b_ok(m))
        check("(m) dot bien bo chan am -> (b) bat duoc", not res["out_qty Decimal('-1') -> DwUnavailable"])

    # 6. Bo no_tact khi dung dict cho _view_oee
    real_load = oe.OeeService._load_dw_oee
    m = _mut(real_load, '"no_tact_qty": r["no_tact_qty"]})', '"no_tact_qty": 0.0})', oe)
    check("(m) tao duoc dot bien bo no_tact", m is not None)
    if m is not None:
        oe.OeeService._load_dw_oee = m
        try:
            rows, _c, _f, _k, notes = run(oplan("line"), oee=[dict(OEE[0], no_tact_qty=Decimal(7))] + OEE[1:3])
            check("(m) dot bien bo no_tact -> (e) bat duoc", not e_ok(rows, notes))
        finally:
            oe.OeeService._load_dw_oee = real_load


def main():
    mes_gateway.request = MES.request
    dw_reader._run = KHO.run
    try:
        env()
        case_sql()
        case_oee_range()
        case_dw_path()
        case_over()
        case_no_tact()
        case_api_paths()
        case_mutants()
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
