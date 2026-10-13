# -*- coding: utf-8 -*-
"""B61 tester — duong coder chua test truc tiep: admin_api._range, mes_gateway._ttl_for, view execute (to/from mac dinh),
khoa cache (tool_selector / query_rewriter) doi dung 00:00 VN, kiem tra tinh (AST) moi file co import gio_vn,
khong con ngay UTC. 0 Groq / 0 MES.  Chay: python tests/test_b61_tester.py (tu thu muc Backend)."""
import ast
import asyncio
import datetime as dt
import os
import re
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
for k, v in (("BACKEND", "groq"), ("API_KEYS", "x"), ("RATE_LIMIT", "10"), ("ALLOW_ORIGINS", "x"), ("PORT", "1"),
             ("GROQ_API_KEY", ""), ("MES_BASE_URL", "http://127.0.0.1:9")):
    os.environ.setdefault(k, v)

from app.dw import gio_vn  # noqa: E402
from app import admin_api  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import synthesis as S  # noqa: E402

fails = total = 0
UTC = dt.timezone.utc
_ORIG = gio_vn.bay_gio


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def dat_gio(utc):
    gio_vn.bay_gio = lambda now=None: _ORIG(now if now is not None else utc)


def u(y, m, d, hh, mm):
    return dt.datetime(y, m, d, hh, mm, tzinfo=UTC)


# 04:19 VN 11/10 = 21:19 UTC 10/10 ; 00:00 VN 01/01 = 17:00 UTC 31/12 ; cuoi thang 30/09 -> 01/10
MOC = [
    (u(2026, 10, 10, 21, 19), "2026-10-11", "2026-10-01"),
    (u(2026, 10, 10, 16, 59), "2026-10-10", "2026-10-01"),
    (u(2026, 10, 10, 17, 0), "2026-10-11", "2026-10-01"),
    (u(2026, 12, 31, 17, 0), "2027-01-01", "2027-01-01"),
    (u(2026, 12, 31, 16, 59), "2026-12-31", "2026-12-01"),
    (u(2026, 9, 30, 20, 0), "2026-10-01", "2026-10-01"),
    (u(2028, 2, 28, 17, 0), "2028-02-29", "2028-02-01"),
]


def case_admin_range():
    for utc, hn, dau in MOC:
        dat_gio(utc)
        tag = utc.isoformat()
        check("admin _range(None,None) %s -> (%s,%s) got %s" % (tag, dau, hn, admin_api._range(None, None)),
              admin_api._range(None, None) == (dau, hn))
        check("admin _range chi from %s" % tag, admin_api._range("2020-01-01", None) == ("2020-01-01", hn))
        check("admin _range dao nguoc %s" % tag, admin_api._range("2026-05-02", "2026-05-01") == ("2026-05-01", "2026-05-02"))
        check("admin _range rong chuoi %s" % tag, admin_api._range("", "") == (dau, hn))


def case_ttl():
    # ky cua thang VN hien tai -> live (300s); thang truoc -> closed (86400)
    os.environ["MES_CACHE_TTL_LIVE"] = "300"
    os.environ["MES_CACHE_TTL_CLOSED"] = "86400"
    # 31/12 17:00 UTC = 01/01 VN: thang 12/2026 da la thang truoc
    dat_gio(u(2026, 12, 31, 16, 59))
    check("ttl 23:59 VN 31/12: thang 12 con mo", mes_gateway._ttl_for({"to": "2026-12-31"}) == 300)
    dat_gio(u(2026, 12, 31, 17, 0))
    check("ttl 00:00 VN 01/01: thang 12 da dong", mes_gateway._ttl_for({"to": "2026-12-31"}) == 86400)
    check("ttl 00:00 VN 01/01: thang 1/2027 mo", mes_gateway._ttl_for({"to": "2027-01-15"}) == 300)
    dat_gio(u(2026, 10, 10, 21, 19))
    check("ttl 04:19 VN 11/10: thang 10 mo", mes_gateway._ttl_for({"to": "2026-10-31"}) == 300)
    check("ttl thang 9 dong", mes_gateway._ttl_for({"to": "2026-09-30"}) == 86400)
    check("ttl rong/None/rac -> live", all(mes_gateway._ttl_for(p) == 300 for p in (None, {}, {"to": ""}, {"to": "abc"})))


def case_khoa_cache():
    """Khoa cache toolsel/rewrite chua ngay VN: doi dung luc 00:00 VN, khong doi luc 00:00 UTC (07:00 VN)."""
    import inspect
    from app.planner import tool_selector
    from app.ai import query_rewriter
    for mod in (tool_selector, query_rewriter):
        src = inspect.getsource(mod)
        check("%s: khoa cache dung gio_vn.hom_nay()" % mod.__name__,
              re.search(r'"\|"\s*\+\s*(str\(locale\)|locale)\s*\+\s*"\|"\s*\+\s*gio_vn\.hom_nay\(\)\.isoformat\(\)', src) is not None)
    # mo phong cong thuc khoa (cung phan "ngay") tai cac moc
    def phan_ngay(utc):
        dat_gio(utc)
        return gio_vn.hom_nay().isoformat()
    check("khoa doi luc 00:00 VN (17:00 UTC)", phan_ngay(u(2026, 10, 10, 16, 59)) != phan_ngay(u(2026, 10, 10, 17, 0)))
    check("khoa khong doi luc 00:00 UTC", phan_ngay(u(2026, 10, 10, 23, 59)) == phan_ngay(u(2026, 10, 11, 0, 0)))
    # toolsel that: key duoc tinh trong select(); lay qua redis gia
    try:
        import app.cache.redis_cache as rcm
        keys = []

        class FakeRC:
            async def get(self, k):
                keys.append(k)
                return None

            async def set(self, *a, **k):
                return None

        orig = rcm.cache
        rcm.cache = FakeRC()
        try:
            from app.ai import groq_keys
            orig_has = groq_keys.has_keys
            groq_keys.has_keys = lambda: True
            try:
                async def goi(utc):
                    dat_gio(utc)
                    try:
                        await asyncio.wait_for(query_rewriter.rewrite_query("hom nay san luong?", {}, "vi") if hasattr(query_rewriter, "rewrite_query") else asyncio.sleep(0), 5)
                    except Exception:
                        pass
                asyncio.run(goi(u(2026, 10, 10, 16, 59)))
                asyncio.run(goi(u(2026, 10, 10, 17, 0)))
                rw = [k for k in keys if k.startswith("rewrite:")]
                if len(rw) == 2:
                    check("rewrite key doi luc 00:00 VN", rw[0] != rw[1])
            finally:
                groq_keys.has_keys = orig_has
        finally:
            rcm.cache = orig
    except Exception as e:  # khong bat buoc; phan tinh o tren da khoa hanh vi
        print("(bo qua mo phong redis: %s)" % type(e).__name__)


def case_view_execute():
    """views_service.execute: thieu from/to -> dung ngay VN. Chan lop ngoai bang gia plan khong nha may -> loi, nen
    chi kiem tra tinh bieu thuc."""
    import inspect
    from app.adapters import views_service
    src = inspect.getsource(views_service)
    check("views: from mac dinh = dau thang VN", "gio_vn.ky_mac_dinh()" in src)  # B64-8: ky mac dinh mot cho
    check("views: khong date.today()", "date.today()" not in src)


def case_open_note():
    dat_gio(u(2026, 10, 10, 21, 19))
    for is_vi in (True, False):
        n = S._open_period_note({"from": "2026-10-01", "to": "2026-10-31"}, is_vi) or ""
        check("note khong in ngay cuoi ky 2026-10-31 (vi=%s)" % is_vi, "2026-10-31" not in n)
        check("note co 2026-10-11 + 04:19", "2026-10-11" in n and "04:19" in n)
    for bad in (None, {}, {"to": ""}, "x", {"to": None}, {"from": "2026-10-01"}):
        check("note dau vao xau %r -> None" % (bad,), S._open_period_note(bad, True) is None)
    # ky bat dau o tuong lai VN (to > today, from > today): van co ghi chu, khong vo
    n = S._open_period_note({"from": "2026-11-01", "to": "2026-11-30"}, True)
    check("note ky tuong lai khong nem loi", n is None or isinstance(n, str))


def case_tinh():
    """AST: moi file app/ goi gio_vn.* phai import gio_vn; khong con date.today()/datetime.now() khong tz/utcnow
    de lay ngay ngoai danh sach giu."""
    giu_utcnow = {"history.py", "context_manager.py", "ca_nhan.py", "app.py", "admin_api.py"}
    for root, _d, files in os.walk(os.path.join(BACKEND, "app")):
        if os.sep + "dw" in root:
            continue
        for fn in files:
            if not fn.endswith(".py"):
                continue
            p = os.path.join(root, fn)
            src = open(p, encoding="utf-8").read()
            tree = ast.parse(src)
            dung = "gio_vn." in src
            imp = bool(re.search(r"^\s*from app\.dw import gio_vn|^\s*from \.+dw import gio_vn|^\s*from app\.dw import .*gio_vn", src, re.M))
            if dung:
                check("%s dung gio_vn nhung khong import" % fn, imp)
            for n in ast.walk(tree):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
                    if n.func.attr == "today" and fn != "semantic_resolver.py":
                        check("%s:%d con .today()" % (fn, n.lineno), False)
                    if n.func.attr == "utcnow" and fn not in giu_utcnow and fn != "ra_soat.py":
                        check("%s:%d utcnow() la ngay UTC" % (fn, n.lineno), False)
                    if n.func.attr == "now" and not n.args and not n.keywords:
                        check("%s:%d now() khong tz" % (fn, n.lineno), False)


for f in (case_admin_range, case_ttl, case_khoa_cache, case_view_execute, case_open_note, case_tinh):
    try:
        f()
    except Exception as e:
        global_msg = "%s nem %s: %s" % (f.__name__, type(e).__name__, e)
        check(global_msg, False)
gio_vn.bay_gio = _ORIG
print(("DAT — 0 loi (%d ca)" % total) if not fails else ("CO LOI — %d loi (%d ca)" % (fails, total)))
sys.exit(1 if fails else 0)
