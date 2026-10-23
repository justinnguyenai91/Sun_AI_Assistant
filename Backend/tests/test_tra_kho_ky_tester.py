# -*- coding: utf-8 -*-
"""B10s2b2a tester: cong ky tra_kho (ky mo / vat thang dong, thieu ky, lich kho loi, thu tu token) + kiem_ky(SQL).
0 Groq / MES / sun_dw / Redis. Chay: python tests/test_tra_kho_ky_tester.py (tu Backend)."""
import contextlib
import asyncio
import io
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
for _k, _v in {"BACKEND": "groq", "API_KEYS": "khoa-thu-b10s2b2a", "RATE_LIMIT": "100000",
               "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
               "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co",
               "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
               "DW_READER_PASSWORD": "Pw!b10s2b2a#x"}.items():
    os.environ.setdefault(_k, _v)
os.environ["TRA_KHO_CHAT"] = "1"
from app.adapters import data_notes, dw_reader, tra_kho_llm as L, tra_kho_service as tks  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters.errors import ThieuNhaMay  # noqa: E402

bad = 0
n_ca = 0


# BAI 54 v3 — ly do khai o file nay: goi thang tra_kho_service.chay / sinh_va_chay, token rong = che do dich vu (tra_kho tu choi khong_token)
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


def check(ten, ok, ct=""):
    global bad, n_ca
    n_ca += 1
    if not ok:
        bad += 1
        print("HONG", ten, ct)


# ---------- A. kiem_ky: SQL doc ky mo phai bi chan (han = het thang 2026-08)
H = "2026-08"
T = "SELECT SUM(qty) AS t FROM core.facts_daily_output WHERE "
ST = "SELECT SUM(closing_qty) AS t FROM core.fact_stock_month WHERE scope='warehouse' AND unit='PCS' AND "
SQL = [  # (ten, sql, phai_chan)
    ("dung: date <= cuoi thang dong", T + "date <= '2026-08-31'", False),
    ("dung: BETWEEN trong thang dong", T + "date BETWEEN '2026-08-01' AND '2026-08-31'", False),
    ("dung: month = 2026-08", ST + "month='2026-08'", False),
    ("dung: to_char YYYYMM dong", T + "to_char(date,'YYYYMM') = '202608'", False),
    ("ky mo: month = 2026-09", ST + "month='2026-09'", True),
    ("ky mo: date >= 09-01 (khong chan tren)", T + "date >= '2026-09-01'", True),
    ("ky mo: BETWEEN dao 31/12..01/01", T + "date BETWEEN '2026-12-31' AND '2026-01-01'", True),
    ("ky mo: to_char YYYYMM 202609", T + "to_char(date,'YYYYMM') = '202609'", True),
    ("ky mo: dd/mm/yyyy", T + "date <= '30/09/2026'", True),
    ("ky mo: nam tron 2026", T + "date <= '2026'", True),
    ("ky mo: so 20260930", T + "date <= 20260930", True),
    ("ky mo: ngay 2026-02-30 vo ly", T + "date <= '2026-02-30'", True),
    ("ky mo: current_date", T + "date <= current_date", True),
    ("ky mo: now()", T + "date <= now()", True),
    ("ky mo: interval", T + "date <= '2026-08-31' + interval '1 month'", True),
    ("ky mo: khong moc ngay", T + "1=1", True),
    # --- bao dong: SQL doc het ky du co mot nhanh <= moc dong (OR / <> / NOT / truy van con / UNION)
    ("lo: OR nhanh khong gioi han", T + "date <= '2026-08-31' OR qty>0", True),
    ("lo: OR nhanh chi chan duoi", T + "date <= '2026-08-31' OR date >= '2026-01-01'", True),
    ("lo: date <> moc dong", T + "date <> '2026-08-31'", True),
    ("lo: NOT (date <= moc dong)", T + "NOT (date <= '2026-08-31')", True),
    ("lo: >= va <> (khong chan tren that)", T + "date >= '2026-01-01' AND date <> '2020-01-01'", True),
    ("lo: truy van con khong loc ky",
     "SELECT (SELECT SUM(qty) FROM core.facts_daily_output) AS a, 1 AS b FROM core.facts_daily_output "
     "WHERE date <= '2026-08-31'", True),
    ("lo: UNION ALL nhanh khong loc ky",
     T + "date <= '2026-08-31' UNION ALL SELECT SUM(qty) FROM core.facts_daily_output", True),
    ("lo: CASE ELSE", T + "date >= '2026-01-01' AND CASE WHEN 1=1 THEN true ELSE date <= '2026-08-31' END", True),
]
for ten, sql, chan in SQL:
    try:
        kq, ly = L.kiem_cau_llm(sql)
    except Exception as e:  # noqa: BLE001
        check("A " + ten, False, "kiem_cau_llm nem %s" % type(e).__name__)
        continue
    if kq is None:
        # cong 1 da chan: voi ca 'phai chan' la dat; voi ca dung thi sai
        check("A " + ten + " (cong 1)", chan, ly)
        continue
    ly_ky = L.kiem_ky(sql, H, list(kq.bang))
    check("A " + ten + " -> %s" % ("chan" if ly_ky else "LOT QUA"), bool(ly_ky) == chan, ly_ky)

# kiem_ky dau vao hong
for han in (None, "", "2026-8", "2026-13", 202608, "2026-08-31", "２０２６-08", "2026-08\n"):
    check("A han_thang hong %r -> chan" % (han,), bool(L.kiem_ky(T + "date <= '2026-08-31'", han, ["facts_daily_output"])))
for s in (None, "", "   ", 5, b"x"):
    check("A sql hong %r -> chan" % (s,), bool(L.kiem_ky(s, H, [])))

# ---------- B. sinh_va_chay: han_thang sai -> 0 LLM; SQL tu cache khong ky -> khong chay kho
from app.ai import groq_keys  # noqa: E402

groq_keys.has_keys = lambda: True
llm_calls = []
chay_calls = []


async def _chay(sql, factory):
    chay_calls.append(sql)
    return {"ok": True, "cot": ["t"], "dong": [[1]], "so_dong": 1, "bang": ["core.facts_daily_output"],
            "co_the_bi_cat": False}


L.tra_kho.chay = _chay


def mk_cache(sql):
    async def g(key):
        return {"sql": sql, "giai_thich": ""}
    return g


for han in (None, "", "2026-13", 5):
    chay_calls.clear()
    r = _chay_dich_vu(L.sinh_va_chay("san luong thang 8", "FAC01", han_thang=han, tu_ngay="2026-08-01", den_ngay="2026-08-31"))
    check("B han_thang %r -> khong ok, 0 chay kho" % (han,), not r.get("ok") and not chay_calls and r.get("so_lan_goi_llm") == 0, r)
for ten, sql, phai_chay in (
        ("cache SQL ky mo", ST + "month='2026-09'", False),
        ("cache SQL khong moc ky", T + "qty>0", False),
        ("cache SQL OR lo", T + "date <= '2026-08-31' OR qty>0", False),
        ("cache SQL dung", ST + "month='2026-08'", True)):
    chay_calls.clear()
    L._cache_get = mk_cache(sql)
    r = _chay_dich_vu(L.sinh_va_chay("tồn kho tháng 8", "FAC01", han_thang=H, tu_ngay="2026-08-01", den_ngay="2026-08-31"))
    check("B %s -> chay kho=%s" % (ten, phai_chay), bool(chay_calls) == phai_chay, (r.get("ly_do"), chay_calls))

# ---------- C. tra_kho_service.chay: ky / lich kho / thu tu token
dw_reader.enabled = lambda: True
tok_calls = []


class Svc:
    async def _token_ok(self, f, t, m):
        tok_calls.append((f, t))
        return t == "tokOK"


ss.get_supply_service = lambda: Svc()
sinh_kw = []


async def sinh(c, f, **kw):
    sinh_kw.append((c, f, kw))
    return {"ok": True, "cot": ["a"], "dong": [[1]], "so_dong": 1}


SINH_OK = sinh
L.sinh_va_chay = sinh
SNAP = {"v": date(2026, 10, 1), "calls": 0}
NOW = {"v": datetime(2026, 10, 10, 10, 0, tzinfo=tks._VN)}


async def _snap(code):
    SNAP["calls"] += 1
    v = SNAP["v"]
    if isinstance(v, Exception):
        raise v
    return v


dw_reader.snapshot_date = _snap
tks._bay_gio = lambda: NOW["v"]


def run(frm, to, tok="tokOK", fac="TMS", snap=date(2026, 10, 1), now=None, extra=None, sinh_fn=None):
    tok_calls.clear()
    sinh_kw.clear()
    SNAP["v"], SNAP["calls"] = snap, 0
    NOW["v"] = now or datetime(2026, 10, 10, 10, 0, tzinfo=tks._VN)
    L.sinh_va_chay = sinh_fn or SINH_OK
    f = {"factoryCode": fac}
    if frm is not None:
        f["from"] = frm
    if to is not None:
        f["to"] = to
    if extra:
        f.update(extra)
    plan = {"adapter": "tra_kho", "raw_query": "x", "filters": f, "auth": {"mes_token": tok}}
    data_notes.begin()
    try:
        _chay_dich_vu(tks.chay(plan))
        return "rows"
    except ThieuNhaMay:
        return "hoi_nha_may"
    except tks.TraKhoVeDuongCu as e:
        return "cu:" + e.ly_do
    except tks.TraKhoTraLoi as e:
        return "tc:" + str(e.ly_do or "")
    except Exception as e:  # noqa: BLE001
        return "nem:" + type(e).__name__


VN = tks._VN
C = [  # (ten, ket_qua, kieu_mong_doi, so_lan_sinh, so_lan_doc_lich)
    ("ky dong 8/2026", run("2026-08-01", "2026-08-31"), "rows", 1, 1),
    ("ky mo thang hien tai", run("2026-10-01", "2026-10-10"), "cu:ky_mo", 0, 1),
    ("ky vat dong -> mo", run("2026-09-15", "2026-10-05"), "cu:ky_mo", 0, 1),
    ("ky 30/09 den het (snap 30/09: 09 chua dong)", run("2026-09-01", "2026-09-30", snap=date(2026, 9, 30),
                                                         now=datetime(2026, 10, 10, tzinfo=VN)), "cu:ky_mo", 0, 1),
    ("snap cu 01/07: ky 8 mo", run("2026-08-01", "2026-08-31", snap=date(2026, 7, 1)), "cu:ky_mo", 0, 1),
    ("snap tuong lai 01/12: thang 10 van mo (hom nay 10/10)", run("2026-10-01", "2026-10-31", snap=date(2026, 12, 1)),
     "cu:ky_mo", 0, 1),
    ("lich kho None", run("2026-08-01", "2026-08-31", snap=None), "cu:ky_khong_ro", 0, 1),
    ("lich kho nem", run("2026-08-01", "2026-08-31", snap=RuntimeError("db")), "cu:ky_khong_ro", 0, 1),
    ("lich kho tra chuoi", run("2026-08-01", "2026-08-31", snap="2026-10-01"), "cu:ky_khong_ro", 0, 1),
    ("lich kho tra datetime (dong 8/2026)", run("2026-08-01", "2026-08-31", snap=datetime(2026, 10, 1, 3, 0)), "rows", 1, 1),
    ("giao nam: 00:30 VN 01/01, snap 31/12 -> thang 12 mo", run("2025-12-01", "2025-12-31", snap=date(2025, 12, 31),
                                                                now=datetime(2026, 1, 1, 0, 30, tzinfo=VN)), "cu:ky_mo", 0, 1),
    ("giao nam: snap 01/01 thang 12 dong", run("2025-12-01", "2025-12-31", snap=date(2026, 1, 1),
                                               now=datetime(2026, 1, 1, 0, 30, tzinfo=VN)), "rows", 1, 1),
    ("gio UTC 17:30 31/12 = 00:30 VN 01/01 (thang 12 dong)", run("2025-12-01", "2025-12-31", snap=date(2026, 1, 1),
                                                                   now=datetime(2025, 12, 31, 17, 30,
                                                                                tzinfo=__import__("datetime").timezone.utc)),
     "rows", 1, 1),
    ("ky 31/12 -> 01/01 vat nam", run("2025-12-31", "2026-01-01", snap=date(2026, 2, 1),
                                      now=datetime(2026, 2, 5, tzinfo=VN)), "rows", 1, 1),
    ("thieu from", run(None, "2026-08-31"), "tc:thieu_ky", 0, 0),
    ("thieu to", run("2026-08-01", None), "tc:thieu_ky", 0, 0),
    ("thieu ca hai", run(None, None), "tc:thieu_ky", 0, 0),
    ("from > to", run("2026-08-31", "2026-08-01"), "tc:thieu_ky", 0, 0),
    ("ngay 2026-02-30", run("2026-02-30", "2026-08-31"), "tc:thieu_ky", 0, 0),
    ("ngay thang 13", run("2026-13-01", "2026-13-02"), "tc:thieu_ky", 0, 0),
    ("ngay chu so A Rap", run("٢٠٢٦-08-01", "2026-08-31"), "tc:thieu_ky", 0, 0),
    ("ngay toan khổ", run("２０２６-08-01", "2026-08-31"), "tc:thieu_ky", 0, 0),
    ("ngay kem ZWSP", run("2026-08-01​", "2026-08-31"), "tc:thieu_ky", 0, 0),
    ("ngay kem surrogate", run("2026-08-01\ud800", "2026-08-31"), "tc:thieu_ky", 0, 0),
    ("ngay la so", run(20260801, 20260831), "tc:thieu_ky", 0, 0),
    ("ngay la list", run(["2026-08-01"], "2026-08-31"), "tc:thieu_ky", 0, 0),
    ("ngay Han", run("2026년 8월", "2026-08-31"), "tc:thieu_ky", 0, 0),
    ("ky + nha may la -> hoi nha may (khong doc lich)", run("2026-08-01", "2026-08-31", fac="XYZ"), "hoi_nha_may", 0, 0),
    # thu tu: token truoc lich kho
    ("token sai + ky mo -> tu choi token, 0 doc lich", run("2026-10-01", "2026-10-10", tok="bad"), "tc:", 0, 0),
    ("token rong + ky dong -> 0 doc lich", run("2026-08-01", "2026-08-31", tok=""), "tc:", 0, 0),
    ("token sai + lich nem -> 0 doc lich", run("2026-08-01", "2026-08-31", tok="bad", snap=RuntimeError("x")), "tc:", 0, 0),
]
for ten, kq, mong, nsinh, nlich in C:
    ok_kieu = kq.startswith("tc") if mong == "tc:" else kq == mong
    check("C " + ten + " -> %s" % kq, ok_kieu, "mong %s" % mong)

# kiem lai so lan sinh/doc lich bang lan chay rieng (run reset bo dem)
for ten, args, kw, nsinh, nlich in (
        ("dong: 1 sinh, doc lich 1 lan", ("2026-08-01", "2026-08-31"), {}, 1, 1),
        ("mo: 0 sinh, doc lich 1 lan", ("2026-10-01", "2026-10-10"), {}, 0, 1),
        ("token sai: 0 sinh, 0 doc lich", ("2026-08-01", "2026-08-31"), {"tok": "bad"}, 0, 0),
        ("thieu ky: 0 token, 0 doc lich", (None, None), {}, 0, 0)):
    run(*args, **kw)
    check("C dem %s (sinh %d, lich %d)" % (ten, len(sinh_kw), SNAP["calls"]), len(sinh_kw) == nsinh and SNAP["calls"] == nlich)
run(None, None)
check("C thieu ky -> 0 lan kiem token", not tok_calls)

# han_thang truyen cho sinh_va_chay dung gia tri
run("2026-08-01", "2026-08-31")
check("C han_thang = 2026-09 (snap 01/10, hom nay 10/10)", sinh_kw and sinh_kw[0][2].get("han_thang") == "2026-09", sinh_kw)
run("2026-06-01", "2026-06-30", snap=date(2026, 8, 1), now=datetime(2026, 8, 20, tzinfo=VN))
check("C han_thang = 2026-07 (snap 01/08)", sinh_kw and sinh_kw[0][2].get("han_thang") == "2026-07", sinh_kw)
run("2025-11-01", "2025-11-30", snap=date(2025, 12, 31), now=datetime(2026, 1, 1, 0, 30, tzinfo=VN))
check("C han_thang = 2025-11 (giao nam)", sinh_kw and sinh_kw[0][2].get("han_thang") == "2025-11", sinh_kw)

# sinh_va_chay bao vuot_ky -> ve duong cu; kho khong bao gi duoc doc
async def sinh_vuot(c, f, **kw):
    return {"ok": False, "ly_do": "ky 2026-09 chua dong", "vuot_ky": True}


check("C sinh bao vuot_ky -> VeDuongCu", run("2026-08-01", "2026-08-31", sinh_fn=sinh_vuot) == "cu:sql_vuot_ky")


async def sinh_nem(c, f, **kw):
    raise RuntimeError("boom")


r = run("2026-08-01", "2026-08-31", sinh_fn=sinh_nem)
check("C sinh nem -> khong 500 (%s)" % r, not r.startswith("nem:") and r != "rows")

# co tat: khong doc lich, khong token
os.environ["TRA_KHO_CHAT"] = "0"
r = run("2026-08-01", "2026-08-31")
check("C co tat -> tu choi, 0 token, 0 lich, 0 sinh (%s)" % r, r.startswith("tc") and not tok_calls and not SNAP["calls"] and not sinh_kw)
os.environ["TRA_KHO_CHAT"] = "1"

# ---------- D. _sua_surrogate + template an khi co tat
from app import app as appmod  # noqa: E402

f = appmod._sua_surrogate
for ten, vao, ra in (("cap hop le", "a😀b", "a\U0001F600b"), ("le dau", "\ud83d", "?"),
                     ("cap dao nguoc", "\ude00\ud83d", "??"), ("ba nua", "\ud83d😀", "?\U0001F600"),
                     ("emoji that", "x\U0001F600", "x\U0001F600"), ("rong", "", ""), ("Han", "재고 \ud800", "재고 ?")):
    kq = f(vao)
    check("D surrogate %s -> %r" % (ten, kq), kq == ra)
    try:
        kq.encode("utf-8")
        enc = True
    except UnicodeEncodeError:
        enc = False
    check("D surrogate %s ma hoa duoc" % ten, enc)

from app.planner.query_builder import QueryBuilder  # noqa: E402

qb = QueryBuilder.__new__(QueryBuilder)
os.environ["TRA_KHO_CHAT"] = "0"
mau_tat = QueryBuilder._mau()
check("D co tat: khong template adapter tra_kho",
      not any(str(t.get("adapter") or "").lower() == "tra_kho" for t in mau_tat))
check("D co tat: get_template_by_id('tra_kho.default') = None", qb.get_template_by_id("tra_kho.default") is None)
check("D co tat: find_template(warehouse_query) khong ra tra_kho",
      not any(((qb.find_template("warehouse_query", a, None) or {}).get("adapter") == "tra_kho")
              for a in ("list", "aggregate", "query", "summary", "get", "count")))
os.environ["TRA_KHO_CHAT"] = "1"
mau_bat = QueryBuilder._mau()
check("D co bat: giu tat ca template", len(mau_bat) >= len(mau_tat))
os.environ.pop("TRA_KHO_CHAT", None)

print("%d ca, %d hong" % (n_ca, bad))
print("%s — %d loi" % ("DAT" if not bad else "CO LOI", bad))
sys.exit(1 if bad else 0)
