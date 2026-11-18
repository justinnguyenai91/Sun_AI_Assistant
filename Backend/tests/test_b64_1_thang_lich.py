# -*- coding: utf-8 -*-
"""B64-1 — bo thang = 30 ngay / nam = 365 ngay; "N thang/nam" tron -> hoi lai (H26 a).

Mong doi TINH TAY tu lich (khong chep dau ra cua ham):
  - hom nay 13/10/2026: 6 thang gan nhat = 14/04..13/10 (13/04 + 1 ngay), 2 thang = 14/08, 3 thang = 14/07,
    1 nam = 14/10/2025, 30 ngay = 14/09 (13/10 - 29), 2 tuan = 30/09 (13/10 - 13).
  - 31/10/2026 - 6 thang = 30/04 (thang 4 co 30 ngay) + 1 = 01/05; - 1 nam = 31/10/2025 + 1 = 01/11/2025.
  - 29/02/2028 - 6 thang = 29/08/2027 + 1 = 30/08/2027; - 1 nam = 28/02/2027 (2027 khong nhuan) + 1 = 01/03/2027.
  - 31/03/2026 - 1 thang = 28/02/2026 + 1 = 01/03/2026.
  - Cach cu (30/365 ngay): 6 thang tu 13/10 = 16/04 -> hut 2 ngay; thu lai cho thay khac.
Khong goi Groq / MES. Chay:  python tests/test_b64_1_thang_lich.py   (tu thu muc Backend).
"""
import contextlib
import asyncio
import io
import json
import logging
import os
import re
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time
from datetime import date

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

# app.app can bien moi truong luc nap; dat tam roi tra lai (giong test_b64_5_v3)
ENV = {
    "BACKEND": "groq", "API_KEYS": "khoa-thu-b64-1", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://khong-duoc-dung:1"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB641-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b641:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from app import app as appmod  # noqa: E402
from app.adapters import mes_api_adapter as ad  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402  # E300: dat khung_luot cho 2 ca resolver
from app.planner.query_builder import QueryBuilder  # noqa: E402

fails = 0
total = 0


# BAI 54 v3 — ly do khai o file nay: _adapter_template()/phan 4 goi thang ApiDataAdapter._execute_api (token trong plan), khong qua /analyze
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + ly_do) if f else contextlib.nullcontext()


def _chay_dich_vu(coro):
    """asyncio.run trong khai dich vu (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _dich_vu(os.path.basename(__file__) + ": goi thang adapter"):
        return asyncio.run(coro)


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


D = date(2026, 10, 13)
ZW = chr(0x200B)
SC = {"last_time_from": "2026-09-01", "last_time_to": "2026-09-30", "last_entity": "defect"}


def ff(q, today=D):
    f = te.find(q, today)
    return (f["from"], f["to"]) if f else None


def loai(q, today=D):
    return [(x["loai"], x["key"]) for x in te.hieu_thoi_gian(q, today)]


# ---------------------------------------------------------------- 1. last_n tinh theo thang lich
def phan_1():
    bang = [
        ("6 tháng gần nhất", D, ("2026-04-14", "2026-10-13")),
        ("2 tháng gần đây", D, ("2026-08-14", "2026-10-13")),
        ("3 tháng qua", D, ("2026-07-14", "2026-10-13")),
        ("1 năm gần nhất", D, ("2025-10-14", "2026-10-13")),
        ("30 ngày gần nhất", D, ("2026-09-14", "2026-10-13")),
        ("2 tuần gần nhất", D, ("2026-09-30", "2026-10-13")),
        ("last 6 months", D, ("2026-04-14", "2026-10-13")),
        ("최근 6개월", D, ("2026-04-14", "2026-10-13")),
        ("LỖI 6 THÁNG GẦN NHẤT", D, ("2026-04-14", "2026-10-13")),
        ("loi 6 thang gan nhat", D, ("2026-04-14", "2026-10-13")),
        # cuoi thang / nhuan
        ("6 tháng gần nhất", date(2026, 10, 31), ("2026-05-01", "2026-10-31")),
        ("1 năm gần nhất", date(2026, 10, 31), ("2025-11-01", "2026-10-31")),
        ("6 tháng gần nhất", date(2028, 2, 29), ("2027-08-30", "2028-02-29")),
        ("1 năm gần nhất", date(2028, 2, 29), ("2027-03-01", "2028-02-29")),
        ("1 tháng gần nhất", date(2026, 3, 31), ("2026-03-01", "2026-03-31")),
    ]
    for q, today, want in bang:
        check("(1) %r ngay %s" % (q, today), ff(q, today) == want, ff(q, today))
    # ham dung chung: unit so nhieu / hoa, unit la, value rac
    check("(1) last_n_range months", te.last_n_range(6, "months", D) == (date(2026, 4, 14), D))
    check("(1) last_n_range YEARS", te.last_n_range(1, "YEARS", D) == (date(2025, 10, 14), D))
    check("(1) last_n_range days", te.last_n_range(30, "days", D) == (date(2026, 9, 14), D))
    check("(1) last_n_range weeks", te.last_n_range(2, "week", D) == (date(2026, 9, 30), D))
    for u in ("quarter", "fortnight", "", None, "thang", "mon"):
        check("(1) unit la %r -> None" % (u,), te.last_n_range(3, u, D) is None)
    check("(1) value qua lon -> None, khong no", te.last_n_range(10 ** 9, "years", D) is None)


# ---------------------------------------------------------------- 2. khong doc nham thanh N thang
def phan_2():
    bang = [
        ("line 2 tháng 9", ("2026-09-01", "2026-09-30")),
        ("ngày 2 tháng 9", ("2026-09-02", "2026-09-02")),
        ("line 2 tháng này", ("2026-10-01", "2026-10-31")),
        ("line 2 tháng trước", ("2026-09-01", "2026-09-30")),
        ("top 5 tháng 9 năm 2025", ("2025-09-01", "2025-09-30")),
        ("ca 2 tháng 9", ("2026-09-01", "2026-09-30")),
        ("sản lượng 2 năm 2025", ("2025-01-01", "2025-12-31")),
        ("tháng 9 năm ngoái", ("2025-09-01", "2025-09-30")),
        ("T9 năm 2025", ("2025-09-01", "2025-09-30")),
        ("THÁNG 9 NĂM 2025 line 3", ("2025-09-01", "2025-09-30")),
        ("line 2 năm ngoái", ("2025-01-01", "2025-12-31")),
        ("ca 2 năm vừa rồi", ("2025-01-01", "2025-12-31")),
        ("2025년 9월 불량", ("2025-09-01", "2025-09-30")),
        ("top 5 defects in September 2025", ("2025-09-01", "2025-09-30")),
        ("line 2 thang 9", ("2026-09-01", "2026-09-30")),
    ]
    for q, want in bang:
        check("(2) %r" % q, ff(q) == want, ff(q))
        check("(2) %r khong hoi_lai" % q, all(lo != "hoi_lai" for lo, _k in loai(q)), loai(q))


# ---------------------------------------------------------------- 3. "N thang/nam" tron -> hoi lai
def _live_range(text, frame=None, saved=None, entity="defect"):
    # E300B (b): duong song thay SemanticResolver: khung (dau ra cua LLM,
    # da kiem) -> reconcile_with_text cho args from/to; khong_co/khong_ro -> None.
    if frame is None:
        try:
            _cur = ts._khung_luot.get()
        except LookupError:
            _cur = None
        frame = (_cur or {}).get("thoi_gian") if isinstance(_cur, dict) else None
    try:
        _truoc = ts._khung_luot.get()
    except LookupError:
        _truoc = None
    try:
        ts._khung_luot.set({"thoi_gian": frame} if frame is not None else None)
        plan = {"kind": "data", "entity": entity, "args": {"factory": "FAC01"}}
        if frame is not None:
            plan["khung"] = {"thoi_gian": frame}
        out = ts.reconcile_with_text(plan, text, saved or {})
    finally:
        ts._khung_luot.set(_truoc)
    args = out.get("args") or {}
    if args.get("from") and args.get("to"):
        return {"from": str(args["from"])[:10], "to": str(args["to"])[:10]}
    return None


def _khoang(f, t):
    # Khung khoang tuyet doi tu mot khoang da biet (INPUT only, mau E301/B5).
    def _ngay(s):
        y, m, d = (int(x) for x in s.split("-"))
        return {"kieu": "ngay_ten", "ngay_nguyen_van": str(d),
                "thang_nguyen_van": str(m), "nam_nguyen_van": str(y)}
    return {"kieu": "khoang", "tu": _ngay(f), "den": _ngay(t)}
TRON = ["lỗi 6 tháng", "sản lượng 2 năm", "12 tháng", "6 months", "3개월", "LOI 6 THANG", "loi 2 nam",
        "6 tháng lỗi line 2", "sản lượng line 2 trong 6 tháng", "defects 2 years", "3년 불량", "100 tháng",
        "6" + ZW + "tháng", "6tháng", "1 year of defects", "6\xa0tháng", "  lỗi 6 tháng\t", "６ tháng"]


def phan_3():
    for q in TRON:
        check("(3) find None %r" % q, te.find(q, D) is None, te.find(q, D))
        check("(3) hoi_lai bare_n_period %r" % q, ("hoi_lai", "bare_n_period") in loai(q), loai(q))


def phan_3_resolver():
    goc = gio_vn.hom_nay
    try:
        gio_vn.hom_nay = lambda now=None: D

        def tr(q, ctx=None):
            # E300B (b): khung cu the van doc tu ts._khung_luot (E301/B5);
            # cau mo ho -> khung khong_ro (hoi lai, khong ke thua ky cu).
            try:
                _cur = ts._khung_luot.get()
            except LookupError:
                _cur = None
            _fr = (_cur or {}).get("thoi_gian") if isinstance(_cur, dict) else None
            if _fr is None:
                _fr = {"kieu": "khong_ro", "nguyen_van": q}
            return _live_range(q, _fr, ctx)
        for q in TRON:
            check("(3) live None %r" % q, tr(q) is None, tr(q))
            check("(3) live None ke ca co ky cu %r" % q, tr(q, SC) is None, tr(q, SC))
            check("(3) app hoi ky %r" % q,
                  appmod._needs_period_question({"kind": "data", "entity": "defect",
                                                 "khung": {"thoi_gian": {"kieu": "khong_ro", "nguyen_van": q}}}, SC) is True)
            check("(3) app hoi ky, plan None %r" % q, appmod._needs_period_question(None, SC, text=q) is True)
        # "line 2 thang 13": thang khong ton tai, khong duoc thanh 2 thang gan nhat
        t13 = tr("lỗi line 2 tháng 13")
        check("(3) 'line 2 tháng 13' khong ra value", not (isinstance(t13, dict) and "value" in t13), t13)
        # cau hop le van ra ky qua resolver (E300/B5: resolver doc ky tu khung
        # luot, khong doc cau tho; truyen khung tuong ung vao tung ca).
        ts._khung_luot.set({"thoi_gian": {"kieu": "khoang",
            "tu": {"kieu": "ngay_ten", "ngay_nguyen_van": "14", "thang_nguyen_van": "4", "nam_nguyen_van": "2026"},
            "den": {"kieu": "ngay_ten", "ngay_nguyen_van": "13", "thang_nguyen_van": "10", "nam_nguyen_van": "2026"}}})
        check("(3) live '6 tháng gần nhất'", tr("lỗi 6 tháng gần nhất") == {"from": "2026-04-14", "to": "2026-10-13"},
              tr("lỗi 6 tháng gần nhất"))
        ts._khung_luot.set({"thoi_gian": {"kieu": "ngay_ten", "thang_nguyen_van": "9", "nam_nguyen_van": "2026"}})
        check("(3) live 'line 2 tháng 9'", tr("lỗi line 2 tháng 9") == {"from": "2026-09-01", "to": "2026-09-30"},
              tr("lỗi line 2 tháng 9"))
        ts._khung_luot.set(None)
        # resolver khong con sinh {value, unit} cho bat ky cach noi "<so> <don vi>"
        for q in ("lỗi 3 tuần gần nhất", "lỗi 5 ngày gần nhất", "6 months recent", "2 years latest", "lỗi line 2"):
            t = tr(q)
            check("(3) live khong value/unit %r" % q, not (isinstance(t, dict) and "value" in t), t)
    finally:
        gio_vn.hom_nay = goc


# ---------------------------------------------------------------- 4. chuyen doi {value, unit} cu
class _Bat(logging.Handler):
    def __init__(self):
        super().__init__()
        self.msgs = []

    def emit(self, record):
        self.msgs.append(record.getMessage())


def _adapter_template(tr):
    """Duong template (_build_effective_filters): bat effective_filters truoc khi goi kho/MES."""
    a = ad.ApiDataAdapter()
    bat = {}

    async def _gia_kho(plan, eff):
        bat.update(eff)
        return []                      # khac None -> tra ngay, khong goi MES
    a._defect_from_dw = _gia_kho
    plan = {"endpoint": "/x", "method": "GET", "auth": {"mes_token": "t"},
            "filters": {"factoryCode": "TMS", "time_range": tr}}
    _chay_dich_vu(a._execute_api(plan))
    return (bat.get("from"), bat.get("to")) if bat.get("from") else None


def _adapter_po(tr):
    """Duong production_order_search: bat params gui MES (client gia nem loi -> [])."""
    a = ad.ApiDataAdapter()
    bat = {}

    class _Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, params=None, headers=None):
            bat.update(params or {})
            raise ValueError("khong goi MES trong test")
    that = ad.httpx.AsyncClient
    ad.httpx.AsyncClient = _Client
    lg = logging.getLogger(ad.__name__)
    muc = lg.level
    lg.setLevel(logging.CRITICAL)          # loi gia co y -> khong in traceback
    try:
        _chay_dich_vu(a._execute_api({"action": "production_order_search", "auth": {"mes_token": "t"},
                                    "filters": {"factoryCode": "TMS", "time_range": tr}}))
    except ValueError:
        pass  # BAI 55: loi cua client gia nay noi ra (khong con nuot thanh []); test chi can params da bat
    finally:
        ad.httpx.AsyncClient = that
        lg.setLevel(muc)
    return (bat.get("from"), bat.get("to")) if bat.get("from") else None


def phan_4():
    goc = gio_vn.hom_nay
    h = _Bat()
    logging.getLogger().addHandler(h)
    try:
        gio_vn.hom_nay = lambda now=None: D
        qb = QueryBuilder()

        def q(tr):
            r = qb._time_range_to_from_to(tr)
            return (r["from"], r["to"]) if r else None
        bang = [
            ({"value": 6, "unit": "months"}, ff("6 tháng gần nhất")),
            ({"value": 1, "unit": "years"}, ff("1 năm gần nhất")),
            ({"value": 30, "unit": "days"}, ff("30 ngày gần nhất")),
            ({"value": 2, "unit": "weeks"}, ff("2 tuần gần nhất")),
        ]
        for tr, want in bang:
            check("(4) qb %r" % tr, q(tr) == want, q(tr))
            check("(4) adapter template %r" % tr, _adapter_template(tr) == want, _adapter_template(tr))
            check("(4) adapter productionOrder %r" % tr, _adapter_po(tr) == want, _adapter_po(tr))
        y2 = ff("2 năm gần nhất")
        check("(4) qb '2_years'", q("2_years") == y2 == ("2024-10-14", "2026-10-13"), q("2_years"))
        check("(4) adapter po '2_years'", _adapter_po("2_years") == y2, _adapter_po("2_years"))
        # unit la / value rac -> khong doan ky
        for tr in ({"value": 3, "unit": "quarters"}, {"value": "6", "unit": "months"}, {"value": True, "unit": "months"},
                   {"value": 6}, {"unit": "months"}, {"value": 10 ** 9, "unit": "years"}, {"value": 6, "unit": None}):
            check("(4) qb khong doan %r" % tr, q(tr) is None, q(tr))
            check("(4) adapter template khong doan %r" % tr, _adapter_template(tr) is None, _adapter_template(tr))
            check("(4) adapter po khong doan %r" % tr, _adapter_po(tr) is None, _adapter_po(tr))
        check("(4) qb 'x_years' rac", q("x_years") is None, q("x_years"))
        check("(4) qb None / rong", q(None) is None and q({}) is None and q("") is None)
        check("(4) qb value float nan khong doan", q({"value": float("nan"), "unit": "months"}) is None)
        check("(4) adapter po 'x_years' rac", _adapter_po("x_years") is None, _adapter_po("x_years"))
        check("(4) co log canh bao value/unit cu", any("time_range value/unit cu" in m for m in h.msgs), h.msgs[-3:])
        # from/to ro rang van giu nguyen
        check("(4) qb from/to", q({"from": "2026-09-01", "to": "2026-09-30"}) == ("2026-09-01", "2026-09-30"))
    finally:
        gio_vn.hom_nay = goc
        logging.getLogger().removeHandler(h)


# ---------------------------------------------------------------- 5. grep + ReDoS
def phan_5():
    pat = re.compile(r"days=30 \*|days=365 \*")
    con = []
    for goc, _d, files in os.walk(os.path.join(BACKEND, "app")):
        for f in files:
            if f.endswith(".py"):
                p = os.path.join(goc, f)
                with open(p, encoding="utf-8") as fh:
                    if pat.search(fh.read()):
                        con.append(os.path.relpath(p, BACKEND))
    check("(5) khong con 'days=30 *' / 'days=365 *' trong app", con == [], con)
    # E300B (a): 2 ca kiem nguon cua module da xoa, bo; hanh vi "khong sinh
    # {value, unit}" van duoc kiem o phan_3_resolver ("live khong value/unit").
    for L in ("1 tháng " * 3000, "1" * 20000 + " tháng", "1 " + ZW * 20000 + "x", "tháng 1 năm " * 3000,
              "1년" * 5000, "1 months " * 3000, "1 " * 10000 + "năm", "2 năm " * 3000 + "2025",
              "ngày 1 tháng " * 3000, " " * 20000 + "6 tháng"):
        t0 = time.process_time()
        te.find(L, D)
        te.hieu_thoi_gian(L, D)
        dt = time.process_time() - t0
        check("(5) ReDoS < 1 s (%r..., %.2f s)" % (L[:20], dt), dt < 1.0)


try:
    logging.getLogger().setLevel(logging.WARNING)
    phan_1()
    phan_2()
    phan_3()
    phan_3_resolver()
    phan_4()
    phan_5()
finally:
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
