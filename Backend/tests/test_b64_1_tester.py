# -*- coding: utf-8 -*-
"""B64-1 tester vong 1 — ca co tinh lam hong. Mong doi TINH TAY bang calendar (doc lap voi _shift_months).

Moi ngay ranh gioi x N thang/nam phai khop o 4 duong: te.find, reconcile_with_text (khung), QueryBuilder, adapter (template + PO).
Khong Groq / MES. Chay: python tests/test_b64_1_tester.py (tu Backend).
"""
import asyncio
import contextlib
import os
import asyncio, calendar, io, json, logging, os, re, sys, time
from datetime import date, datetime, timedelta, timezone

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
ENV = {
    "BACKEND": "groq", "API_KEYS": "khoa-thu-b64-1t", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://khong-duoc-dung:1"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB641t-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b641:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)
from app import app as appmod  # noqa: E402
from app.adapters import mes_api_adapter as ad  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402  # E301: dat khung_luot cho ca resolver phan_1
from app.planner.query_builder import QueryBuilder  # noqa: E402

fails = 0
total = 0


# BAI 54 v3 — ly do khai o file nay: adapter_template()/phan 1 goi thang ApiDataAdapter._execute_api (token trong plan), khong qua /analyze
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


def tay_thang(d, n):
    """lui n thang lich, kep ngay ve cuoi thang, +1 ngay (tinh tay bang calendar)."""
    m0 = d.year * 12 + (d.month - 1) - n
    y, m = divmod(m0, 12)
    m += 1
    dd = min(d.day, calendar.monthrange(y, m)[1])
    return date(y, m, dd) + timedelta(days=1)


def iso(a, b):
    return (a.isoformat(), b.isoformat())


# adapter helpers
def adapter_template(tr):
    a = ad.ApiDataAdapter()
    bat = {}

    async def _gia(plan, eff):
        bat.update(eff)
        return []
    a._defect_from_dw = _gia
    _chay_dich_vu(a._execute_api({"endpoint": "/x", "method": "GET", "auth": {"mes_token": "t"},
                                "filters": {"factoryCode": "TMS", "time_range": tr}}))
    return (bat.get("from"), bat.get("to")) if bat.get("from") else None


def adapter_po(tr):
    a = ad.ApiDataAdapter()
    bat = {}

    class C:
        def __init__(self, *x, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *x): return False
        async def get(self, url, params=None, headers=None):
            bat.update(params or {})
            raise ValueError("khong goi MES")
    that = ad.httpx.AsyncClient
    ad.httpx.AsyncClient = C
    lg = logging.getLogger(ad.__name__)
    muc = lg.level
    lg.setLevel(logging.CRITICAL)
    try:
        _chay_dich_vu(a._execute_api({"action": "production_order_search", "auth": {"mes_token": "t"},
                                    "filters": {"factoryCode": "TMS", "time_range": tr}}))
    except ValueError:
        pass  # BAI 55 (co chu y): loi cua client gia noi ra (khong con nuot thanh []); chi can params da bat
    finally:
        ad.httpx.AsyncClient = that
        lg.setLevel(muc)
    return (bat.get("from"), bat.get("to")) if bat.get("from") else None


NGAY = [date(2026, 1, 31), date(2026, 2, 28), date(2028, 2, 29), date(2026, 3, 31), date(2026, 4, 30),
        date(2026, 12, 31), date(2027, 1, 1), date(2026, 10, 13), date(2024, 2, 29), date(2026, 5, 31)]
NTHANG = (1, 2, 6, 12, 13, 24)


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


def phan_1():
    qb = QueryBuilder()
    goc_hom = gio_vn.hom_nay
    goc_bay = gio_vn.bay_gio
    try:
        for today in NGAY:
            gio_vn.hom_nay = lambda now=None, t=today: t
            # _cut_open_period reads the real clock through gio_vn.bay_gio:
            # pin it to the same pinned day (10:00, past the 06:00
            # working-day boundary in GS E750), restored after each day.
            gio_vn.bay_gio = lambda now=None, t=today: datetime(
                t.year, t.month, t.day, 10, 0, tzinfo=timezone(timedelta(hours=7)))
            def tr_res(q):
                return _live_range(q)  # khung khoang da dat o ts._khung_luot phia tren
            def qq(tr):
                r = qb._time_range_to_from_to(tr)
                return (r["from"], r["to"]) if r else None
            cases = []
            for n in NTHANG:
                cases.append(("%d tháng gần nhất" % n, {"value": n, "unit": "months"}, iso(tay_thang(today, n), today)))
            for n in (1, 2):
                cases.append(("%d năm gần nhất" % n, {"value": n, "unit": "years"}, iso(tay_thang(today, 12 * n), today)))
            cases.append(("7 ngày gần nhất", {"value": 7, "unit": "days"}, iso(today - timedelta(days=6), today)))
            cases.append(("2 tuần gần nhất", {"value": 2, "unit": "weeks"}, iso(today - timedelta(days=13), today)))
            for q, tr, want in cases:
                tag = "%s | %s" % (today, q)
                f = te.find(q, today)
                check("find " + tag, f and (f["from"], f["to"]) == want, f)
                # E301/B5: resolver reads its period from the frame now;
                # pass the expected range as a khoang frame (INPUT only).
                _ff, _ft = want
                _fy, _fm, _fd = (int(x) for x in _ff.split("-"))
                _ty, _tm, _td = (int(x) for x in _ft.split("-"))
                ts._khung_luot.set({"thoi_gian": {"kieu": "khoang",
                    "tu": {"kieu": "ngay_ten", "ngay_nguyen_van": str(_fd),
                           "thang_nguyen_van": str(_fm), "nam_nguyen_van": str(_fy)},
                    "den": {"kieu": "ngay_ten", "ngay_nguyen_van": str(_td),
                            "thang_nguyen_van": str(_tm), "nam_nguyen_van": str(_ty)}}})
                r = tr_res("lỗi " + q)
                ts._khung_luot.set(None)
                check("live khung " + tag, isinstance(r, dict) and (r.get("from"), r.get("to")) == want, r)
                check("qb " + tag, qq(tr) == want, qq(tr))
                check("adapter template " + tag, adapter_template(tr) == want, adapter_template(tr))
                check("adapter po " + tag, adapter_po(tr) == want, adapter_po(tr))
            for n in (1, 2):
                check("qb N_years %s %d" % (today, n), qq("%d_years" % n) == iso(tay_thang(today, 12 * n), today))
                check("po N_years %s %d" % (today, n), adapter_po("%d_years" % n) == iso(tay_thang(today, 12 * n), today))
            gio_vn.hom_nay = goc_hom
            gio_vn.bay_gio = goc_bay
    finally:
        gio_vn.hom_nay = goc_hom
        gio_vn.bay_gio = goc_bay


def phan_2():
    D = date(2026, 10, 13)
    giu_ky = [("line 2 tháng 9", ("2026-09-01", "2026-09-30")), ("ca 2 tháng 9", ("2026-09-01", "2026-09-30")),
              ("top 5 tháng 9", ("2026-09-01", "2026-09-30")), ("2 năm 2025", ("2025-01-01", "2025-12-31")),
              ("ngày 6 tháng 10", ("2026-10-06", "2026-10-06")),
              ("tháng 6 năm nay", ("2026-06-01", "2026-06-30")),
              ("Q2", ("2026-04-01", "2026-06-30")), ("quý 2", ("2026-04-01", "2026-06-30"))]
    for q, want in giu_ky:
        f = te.find(q, D)
        check("(2) giu ky %r" % q, f and (f["from"], f["to"]) == want, f)
        check("(2) khong hoi_lai %r" % q, all(l != "hoi_lai" for l, _ in
              [(x["loai"], x["key"]) for x in te.hieu_thoi_gian(q, D)]))
    # ghi lai, khong HONG (RUI RO co san tu truoc B64-1: "3 thang 9 nam 2025" tron -> ca thang 9, mat ngay 3)
    print("GHI ", "'3 tháng 9 năm 2025' -> %s" % te.find("3 tháng 9 năm 2025", D))
    for q in ("6 tháng đầu năm 2026", "last 3 months", "past 6 months", "最近 3개월", "최근 3개월", "지난 3개월",
              "sáu tháng", "SAU THANG", "ba tháng gần nhất"):
        print("GHI ", "%r -> find=%s" % (q, te.find(q, D)))


def phan_3():
    D = date(2026, 10, 13)
    SC = {"last_time_from": "2026-09-01", "last_time_to": "2026-09-30", "last_entity": "defect"}
    goc = gio_vn.hom_nay
    gio_vn.hom_nay = lambda now=None: D
    try:
        for q in ("lỗi 6 tháng", "sản lượng 2 năm", "12 tháng", "6 months", "3개월", "LỖI 6 THÁNG", "6 thang",
                  "LOI 6 THANG", "6 THÁNG", "6 MONTHS", "3 YEARS", "2 NĂM", "lỗi 6 tháng của line 2"):
            check("(3) find None %r" % q, te.find(q, D) is None, te.find(q, D))
            t = _live_range(q, {"kieu": "khong_ro", "nguyen_van": q})
            check("(3) live None %r" % q, t is None, t)
            check("(3) app hoi ky co ctx cu %r" % q,
                  appmod._needs_period_question({"kind": "data", "entity": "defect",
                                                 "khung": {"thoi_gian": {"kieu": "khong_ro", "nguyen_van": q}}}, SC) is True)
            check("(3) app hoi ky khong ctx %r" % q,
                  appmod._needs_period_question({"kind": "data", "entity": "defect",
                                                 "khung": {"thoi_gian": {"kieu": "khong_ro", "nguyen_van": q}}}, None) is True)
    finally:
        gio_vn.hom_nay = goc


def phan_4():
    pat = re.compile(r"(\b365\b|\*\s*30\b|\b30\s*\*|timedelta\(days=(30|365|90|180)\b|\"unit\"\s*:\s*\"(months?|years?)\")")
    hit = []
    for goc, _d, fs in os.walk(os.path.join(BACKEND, "app")):
        for f in fs:
            if f.endswith((".py", ".yaml", ".yml", ".json")):
                p = os.path.join(goc, f)
                for i, ln in enumerate(open(p, encoding="utf-8", errors="replace"), 1):
                    if pat.search(ln) and not ln.lstrip().startswith(("#", '"""')) and "tung tinh" not in ln and "truoc day tinh" not in ln:
                        hit.append("%s:%d %s" % (os.path.relpath(p, BACKEND), i, ln.strip()[:100]))
    for h in hit:
        print("GHI ", "grep 30/365/unit:", h)
    # chi chap nhan dong khong lien quan ky (admin_api per_month, app.py gio)
    la = [h for h in hit if not h.startswith(("app/admin_api.py", "app/app.py", "app/dw/"))]
    check("(4) khong noi nao khac tinh 30/365 ngay cho ky", la == [], la)


def phan_5():
    D = date(2026, 10, 13)
    for L in ("1 tháng " * 5000, "6 " * 10000 + "tháng", "tháng " * 5000, "1" * 20000 + " năm",
              "ngày 1 tháng " * 5000, "6 months " * 5000, "6개월 " * 5000, " " * 20000 + "6 thang", "line 2 " * 8000 + "tháng"):
        t0 = time.process_time()
        te.find(L, D)
        te.hieu_thoi_gian(L, D)
        dt = time.process_time() - t0
        check("(5) ReDoS %r %.2fs" % (L[:15], dt), dt < 1.0)


try:
    logging.getLogger().setLevel(logging.ERROR)
    phan_1(); phan_2(); phan_3(); phan_4(); phan_5()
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
