# -*- coding: utf-8 -*-
"""B72 - trang GIUA rong/vo khi totalPages cho biet con trang sau -> phai cat + danh dau (offline, 0 MES/Groq).
Chay: python tests/test_b72_trang_giua.py (tu Backend). Truoc B72 vong _fetch dung im lang, trang sau thieu ma so tra nhu du."""
import asyncio
import io
import itertools
import logging
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, mes_gateway, phan_trang  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import wh_service as wh  # noqa: E402
from app.adapters.oee_service import OeeService  # noqa: E402

fails = 0
ncase = 0


def _khai_tok(token=None):
    """BAI 54 v4: header MES dung qua auth_plan.authorization (CHI doc khai bao nguoi hoi). Ca goi thang cua phu
    (_fetch_all / _fetch) ngoai yeu cau phai khai: co token -> nguoi_hoi (token tham so phai trung khai bao), khong
    token -> dich_vu. Chua khai = ChuaKhaiNguoiHoi, 0 luot MES."""
    import contextlib as _cl
    import os as _os
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:
        return _cl.nullcontext()
    if not hasattr(_ap, "authorization"):
        return _cl.nullcontext()
    if token:
        return _ap.nguoi_hoi({"mes_token": token})
    return _ap.dich_vu("kiem_thu: " + _os.path.basename(__file__) + ": goi thang cua phu")


def check(name, cond, got=None):
    global fails, ncase
    ncase += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


class Resp:
    status_code = 200
    text = ""

    def __init__(self, b):
        self._b = b

    def json(self):
        return self._b

    def raise_for_status(self):
        pass


class Cap(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.msgs = []

    def emit(self, r):
        self.msgs.append(r.getMessage())


_tag = itertools.count()
SVC = {"oee": (OeeService(), "/production/search-v2"), "wh": (wh.WhService(), "/gr/purchase/search"),
       "su": (ss.SupplyService(), "/stock-closing-report/search")}


def fetch(kind, page_fn):
    """Tra (so_item, cac_trang_da_goi, truncated, log_msgs, svc, path, params)."""
    svc, path = SVC[kind]
    calls = []
    params = {"t": "b72-%d" % next(_tag)}

    async def req(method, url, params=None, headers=None, timeout=None):
        calls.append(int((params or {}).get("page", 0)))
        if len(calls) > 200:
            raise RuntimeError("lap vo han")
        return Resp(page_fn(calls[-1]))

    old, oe = mes_gateway.request, os.environ.get("MES_MAX_PAGES")
    mes_gateway.request = req
    os.environ.pop("MES_MAX_PAGES", None)
    cap = Cap()
    logging.getLogger().addHandler(cap)
    try:
        async def go():
            data_notes.begin()
            r = await (svc._fetch_all if kind == "oee" else svc._fetch)("FAC01", path, params)
            return len(list(r)), data_notes.snapshot()["truncated"]
        with _khai_tok(None):
            n, tr = asyncio.run(go())
        return n, calls, tr, cap.msgs, svc, path, params
    finally:
        logging.getLogger().removeHandler(cap)
        mes_gateway.request = old
        if oe is not None:
            os.environ["MES_MAX_PAGES"] = oe


def rows(n, s=0):
    return [{"id": s + i} for i in range(n)]


def body(content="MISSING", tp=5):
    d = {"totalPages": tp}
    if content != "MISSING":
        d["content"] = content
    return {"data": d}


def trang(p, loai, tong=5, hong=2, dem=3):
    """Trang `hong` (0-based = trang 3) la loai hong va mang `tong`; cac trang khac co `dem` dong, tong=5 (hop le)
    de ca ca "totalPages rac" chi nam o trang hong (nguyen tac: trang dau van chay dung)."""
    if p != hong:
        return body(rows(dem, p * 10), 5 if tong in (None, "x", 0, -1, True, [], {}) else tong)
    return {"vo": body("MISSING", tong), "null": body(None, tong), "rong": body([], tong),
            "khong_dict": body([None, "a", 3, []], tong)}[loai]


for kind in ("oee", "wh", "su"):
    for loai in ("vo", "null", "rong", "khong_dict"):
        n, calls, tr, logs, *_ = fetch(kind, lambda p, l=loai: trang(p, l))
        t = "%s/%s " % (kind, loai)
        check(t + "dung o trang 3, khong goi 4-5", calls == [0, 1, 2], calls)
        check(t + "giu 6 dong cua 2 trang truoc", n == 6, n)
        check(t + "truncated 1 muc unreadable", len(tr) == 1 and tr[0]["reason"] == data_notes.REASON_UNREADABLE, tr)
        check(t + "pages = 3 (so trang that da doc)", tr and tr[0]["pages"] == 3, tr)
        check(t + "co log canh bao", any("totalPages" in m for m in logs), logs)
        check(t + "log khong lo token/url", not any("http" in m or "Bearer" in m for m in logs), logs)

    # trang cuoi rong (page+1 == totalPages) -> het that, KHONG cat
    for loai in ("vo", "rong", "khong_dict"):
        n, calls, tr, logs, *_ = fetch(kind, lambda p, l=loai: trang(p, l, tong=3, hong=2))
        check("%s/%s trang cuoi rong khong cat" % (kind, loai), calls == [0, 1, 2] and n == 6 and tr == [], (calls, n, tr))

    # B72b: trang hong khong mang tp doc duoc nhung trang 0 da bao tp=5 -> nho tong -> cat + unreadable total 5
    # (luat C20 "het" chi con khi tong CHUA TUNG doc duoc: xem test_b72b_nho_tong)
    for tp in (None, "x", 0, -1, True, [], {}):
        n, calls, tr, logs, *_ = fetch(kind, lambda p, t=tp: trang(p, "rong", tong=t))
        check("%s tp=%r rong -> cat nho tong 5" % (kind, tp), calls == [0, 1, 2] and n == 6 and len(tr) == 1
              and tr[0]["reason"] == data_notes.REASON_UNREADABLE and tr[0]["total_pages"] == 5, (calls, n, tr))
    n, calls, tr, logs, *_ = fetch(kind, lambda p: trang(p, "vo", tong="x"))
    check(kind + " vo + tp rac -> cat nho tong 5", calls == [0, 1, 2] and len(tr) == 1
          and tr[0]["reason"] == data_notes.REASON_UNREADABLE and tr[0]["total_pages"] == 5, (calls, tr))

    # totalPages = 1, trang dau rong -> khong cat
    for loai in ("vo", "rong"):
        n, calls, tr, logs, *_ = fetch(kind, lambda p, l=loai: trang(p, l, tong=1, hong=0))
        check("%s/%s tp=1 rong khong cat" % (kind, loai), calls == [0] and n == 0 and tr == [], (calls, n, tr))

    # totalPages dang chuoi/so thuc van doc duoc ("5", 4.2 -> 5)
    for tp in ("5", 4.2):
        n, calls, tr, *_ = fetch(kind, lambda p, t=tp: trang(p, "rong", tong=t))
        check("%s tp=%r doc duoc -> cat" % (kind, tp), calls == [0, 1, 2] and len(tr) == 1, (calls, tr))

    # trang dau hong (page 0) cung cat khi con trang sau
    n, calls, tr, *_ = fetch(kind, lambda p: trang(p, "rong", hong=0))
    check(kind + " trang dau rong, tp=5 -> cat pages=1", calls == [0] and tr and tr[0]["pages"] == 1, (calls, tr))

    # trang binh thuong khong bi anh huong
    n, calls, tr, *_ = fetch(kind, lambda p: body(rows(3, p * 10), 4))
    check(kind + " 4 trang day du khong cat", calls == [0, 1, 2, 3] and n == 12 and tr == [], (calls, n, tr))

# cache OEE giu reason unreadable o lan doc lai (khong goi MES them)
n, calls, tr, logs, svc, path, params = fetch("oee", lambda p: trang(p, "rong"))
sl = len(calls)


async def lai():
    data_notes.begin()
    calls2 = []

    async def req(*a, **k):
        calls2.append(1)
        raise RuntimeError("khong duoc goi MES khi cache con han")
    old = mes_gateway.request
    mes_gateway.request = req
    try:
        r = await svc._fetch_all("FAC01", path, params)
    finally:
        mes_gateway.request = old
    return len(list(r)), data_notes.snapshot()["truncated"], calls2


with _khai_tok(None):
    n2, tr2, c2 = asyncio.run(lai())
check("oee cache: khong goi MES", c2 == [], c2)
check("oee cache: giu truncated + reason unreadable", len(tr2) == 1 and tr2[0]["reason"] == data_notes.REASON_UNREADABLE, tr2)
check("oee cache: giu so dong", n2 == 6, n2)

# lop thuan: buoc_tiep / cat_giua
check("buoc_tiep 0 dong, tong 5, page 2 -> khong_ro", phan_trang.buoc_tiep(2, 5, 0, 40, 500) == "khong_ro")
check("buoc_tiep 0 dong, trang cuoi -> het", phan_trang.buoc_tiep(4, 5, 0, 40, 500) == "het")
check("buoc_tiep 0 dong, tong None -> het", phan_trang.buoc_tiep(2, None, 0, 40, 500) == "het")
check("buoc_tiep 0 dong, tong 1 -> het", phan_trang.buoc_tiep(0, 1, 0, 40, 500) == "het")
check("cat_giua dict tp5 p2", phan_trang.cat_giua(2, {"totalPages": 5}) is True)
check("cat_giua p4 tp5", phan_trang.cat_giua(4, {"totalPages": 5}) is False)
check("cat_giua khong dict", phan_trang.cat_giua(0, [1]) is False and phan_trang.cat_giua(0, None) is False)
check("cat_giua tp rac", phan_trang.cat_giua(0, {"totalPages": "x"}) is False)

print(("DAT — 0 loi / %d ca" % ncase) if not fails else ("HONG — %d loi / %d ca" % (fails, ncase)))
sys.exit(1 if fails else 0)
