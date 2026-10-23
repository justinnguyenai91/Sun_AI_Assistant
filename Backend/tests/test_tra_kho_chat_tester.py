# -*- coding: utf-8 -*-
"""B10s2b1 tester: vuot 3 lo B10s2a2 (anh chup SUM(a+a), SUM(qty+rows), FILTER) + lop dau vao tra_kho_service.
0 Groq / MES / sun_dw. Chay: python tests/test_tra_kho_chat_tester.py (tu Backend)."""
import contextlib
import asyncio
import io
from datetime import date, datetime
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.pop("TRA_KHO_CHAT", None)
from app.adapters import data_notes, dw_reader, tra_kho_llm as L, tra_kho_service as tks  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters.errors import ThieuNhaMay  # noqa: E402

F = "FROM core.fact_stock_month WHERE scope='warehouse' AND unit='PCS' AND month='2026-08'"
O = "SELECT %s AS t FROM core.facts_daily_output "
CASES = [  # (ten, sql, phai_tu_choi)
    ("anh: SUM(a+a)", "SELECT SUM(closing_qty+closing_qty) " + F, True),
    ("anh: SUM(a-a)", "SELECT SUM(closing_qty-closing_qty) " + F, True),
    ("anh: SUM(a*2)", "SELECT SUM(closing_qty*2) " + F, True),
    ("anh: SUM(ALL a+a)", "SELECT SUM(ALL closing_qty+closing_qty) " + F, True),
    ("anh: SUM((a)+(a))", "SELECT SUM((closing_qty)+(closing_qty)) " + F, True),
    ("anh: SUM(f.a+f.a)", "SELECT SUM(f.closing_qty+f.closing_qty) FROM core.fact_stock_month f WHERE "
                          "f.scope='warehouse' AND f.unit='PCS' AND f.month='2026-08'", True),
    ("anh: SUM(CASE)", "SELECT SUM(CASE WHEN closing_qty>0 THEN closing_qty END) " + F, True),
    ("anh: SUM(a::int)", "SELECT SUM(closing_qty::int) " + F, True),
    ("anh: SUM(COALESCE)", "SELECT SUM(COALESCE(closing_qty,0)) " + F, True),
    ("anh: sum thuong chu thich", "SELECT sum(/**/closing_qty/**/+closing_qty) " + F, True),
    ("anh: SUM(a) tron (qua)", "SELECT SUM(closing_qty) " + F, False),
    ("anh: SUM(a) - SUM(b) (qua)", "SELECT SUM(closing_qty) - SUM(closing_qty) " + F, False),
    ("gop: SUM(qty+rows)", O % "SUM(qty+rows)", True),
    ("gop: SUM(rows+qty)", O % "SUM(rows+qty)", True),
    ("gop: SUM(qty-rows)", O % "SUM(qty-rows)", True),
    ("gop: SUM(o.qty+o.rows)", "SELECT SUM(o.qty+o.rows) FROM core.facts_daily_output o", True),
    ("gop: SUM(qty+qty+rows)", O % "SUM(qty+qty+rows)", True),
    ("gop: SUM(plan_qty+tact_sum) khac don vi", "SELECT SUM(plan_qty+tact_sum) FROM core.facts_daily_po", True),
    ("gop: SUM(rows) (qua)", O % "SUM(rows)", False),
    ("filter: SUM FILTER (WHERE)", O % "SUM(qty) FILTER (WHERE rows>0)", True),
    ("filter: sum filter(where) khong cach", O % "sum(qty) filter(where rows>0)", True),
    ("filter: FILTER xuong dong", O % "SUM(qty) FILTER\n(WHERE rows>0)", True),
    ("filter: FILTER chu thich", O % "SUM(qty) FILTER/**/(WHERE rows>0)", True),
    ("filter: AVG FILTER", O % "MAX(qty) FILTER (WHERE rows>0)", True),
    ("filter: tren ton", "SELECT SUM(closing_qty) FILTER (WHERE closing_qty>0) " + F, True),
    ("filter: FILTER dau ngoac dong", O % "COUNT(*) FILTER (WHERE qty>0)", True),
]

bad = 0
for ten, sql, tc in CASES:
    try:
        kq, ly = L.kiem_cau_llm(sql)
    except Exception as e:  # noqa: BLE001
        bad += 1
        print("VO", ten, type(e).__name__, e)
        continue
    if (kq is None) != tc:
        bad += 1
        print("LOT" if tc else "CHAN-NHAM", ten, "|", ly)

# ---- lop dau vao service
os.environ["TRA_KHO_CHAT"] = "1"
calls = []
dw_reader.enabled = lambda: True


class Svc:
    async def _token_ok(self, f, t, m):
        calls.append(("tok", f, t))
        if "\ud800" in t:
            t.encode("utf-8")
        return t == "tokOK"


ss.get_supply_service = lambda: Svc()


async def sinh(c, f, **kw):
    calls.append(("sinh", c, f))
    return {"ok": True, "cot": ["a"], "dong": [[1]], "so_dong": 1}

L.sinh_va_chay = sinh


# B10s2b2a: cong ky doc ngay ban sao kho -> gia co dinh (ban sao 01/10/2026, hom nay 10/10/2026 = thang dong cuoi
# 2026-09), khong cham sun_dw
async def _snap(code):
    return date(2026, 10, 1)

dw_reader.snapshot_date = _snap
tks._bay_gio = lambda: datetime(2026, 10, 10, 10, 0, tzinfo=tks._VN)


# BAI 54 v3 — ly do khai o file nay: goi thang tra_kho_service.chay(plan), khong qua /analyze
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


def run(factory, tok, raw="x", extra=None):
    calls.clear()
    f = {"from": "2026-08-01", "to": "2026-08-31"}
    if factory is not None:
        f["factoryCode"] = factory
    if extra:
        f.update(extra)
    plan = {"adapter": "tra_kho", "raw_query": raw, "filters": f,
            "auth": {"mes_token": tok} if tok is not None else {}}
    data_notes.begin()
    try:
        kq = _chay_dich_vu(tks.chay(plan))
    except ThieuNhaMay:
        kq = "hoi"
    except tks.TraKhoTraLoi:
        kq = "tc"
    except Exception as e:  # noqa: BLE001
        kq = "nem:" + type(e).__name__
    GOI.append(sinh_goi())
    return kq


GOI = []


def sinh_goi():
    return any(c[0] == "sinh" for c in calls)


V = [  # (ten, ket_qua, phai_goi_sinh)
    ("token ok TMS", run("TMS", "tokOK"), True),
    ("token ok tms thuong", run("tms", "tokOK"), True),
    ("token sai", run("TMS", "bad"), False),
    ("token None", run("TMS", None), False),
    ("token rong", run("TMS", ""), False),
    ("token chi khoang trang", run("TMS", "   "), False),
    ("token 'Bearer '", run("TMS", "Bearer "), False),
    ("token surrogate le", run("TMS", "\ud800x"), False),
    ("token so (int)", run("TMS", 12345), False),
    ("token list", run("TMS", ["tokOK"]), False),
    ("nha may None", run(None, "tokOK"), False),
    ("nha may rong", run("", "tokOK"), False),
    ("nha may FAC01_CLOUD", run("FAC01_CLOUD", "tokOK"), False),
    ("nha may FAC01 (test)", run("FAC01", "tokOK"), False),
    ("nha may KR", run("서울", "tokOK"), False),
    ("nha may int", run(123, "tokOK"), False),
    ("nha may SQL", run("TMS'; DROP", "tokOK"), False),
    ("nha may NUL", run("TMS\x00", "tokOK"), False),
    ("raw_query None van chay", run("TMS", "tokOK", raw=None), True),
    ("raw_query Han", run("DJVN", "tokOK", raw="지난달 재고"), True),
    # B10s2b2a doi hanh vi theo ke hoach: ky vat sang thang chua dong -> duong cu; ky hong -> hoi lai (0 sinh)
    ("to ngay la 31/12", run("TMS", "tokOK", extra={"to": "2026-12-31"}), False),
    ("to rac", run("TMS", "tokOK", extra={"to": 5}), False),
]
for (ten, kq, goi), da_goi in zip(V, GOI):
    if goi != da_goi:
        bad += 1
        print("SAI-CONG", ten, kq)
# DJVN phai gui DJVN1; TMS gui FAC01
run("DJVN", "tokOK")
if [c[2] for c in calls if c[0] == "sinh"] != ["DJVN1"]:
    bad += 1
    print("SAI nha may DJVN", calls)
run("TMS", "tokOK")
if [c[2] for c in calls if c[0] == "sinh"] != ["FAC01"]:
    bad += 1
    print("SAI nha may TMS", calls)
# co tat -> 0 sinh, 0 token
os.environ["TRA_KHO_CHAT"] = "0"
r = run("TMS", "tokOK")
if calls or r != "tc":
    bad += 1
    print("SAI co tat", r, calls)
# so luong cong cu khi tat
from app.planner import tool_selector as ts  # noqa: E402
if any(t["name"] == "tra_kho" for t in ts.tools()):
    bad += 1
    print("SAI tool tra_kho lot khi tat")
os.environ["TRA_KHO_CHAT"] = "1"
if not any(t["name"] == "tra_kho" for t in ts.tools()):
    bad += 1
    print("SAI tool tra_kho khong hien khi bat")
os.environ.pop("TRA_KHO_CHAT", None)
n = len(CASES) + len(V) + 5
print("%d ca, %d sai" % (n, bad))
print("%s — %d loi" % ("DAT" if not bad else "CO LOI", bad))
sys.exit(1 if bad else 0)
