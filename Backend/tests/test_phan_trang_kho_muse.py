# -*- coding: utf-8 -*-
"""MUSE-C21 - wh_service._fetch / supply_service._fetch qua phan_trang (B08e4 muc 2).

Chay _fetch THAT (mes_gateway.request gia, 0 luot MES). Chi stdlib + app.
Chay:  python3 tests/test_phan_trang_kho_muse.py   (tu thu muc Backend).
In `DAT - 0 loi / N ca` hoac `HONG - N loi / M ca`, exit 1 khi hong.
"""
import asyncio
import io
import os
import random
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import wh_service as wh  # noqa: E402

fails = 0
total = 0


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


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


class Resp:
    def __init__(self, body, status=200):
        self._body = body
        self.status_code = status
        self.text = repr(body)[:120]

    def json(self):
        return self._body

    def raise_for_status(self):
        return None


def run_fetch(svc, path, bodies, env_max=None):
    """Gia mes_gateway.request tra bodies theo page; tra (rows, pages_goi, truncated)."""
    pages = []
    async def fake_request(method, url, params=None, headers=None, timeout=None, **kw):
        pg = (params or {}).get("page", 0)
        pages.append(pg)
        b = bodies[pg] if pg < len(bodies) else bodies[-1]
        return Resp(b)
    old_req = mes_gateway.request
    old_env = os.environ.get("MES_MAX_PAGES")
    mes_gateway.request = fake_request
    if env_max is None:
        os.environ.pop("MES_MAX_PAGES", None)
    else:
        os.environ["MES_MAX_PAGES"] = env_max
    try:
        data_notes.begin()
        with _khai_tok(None):
            rows = asyncio.run(svc._fetch("TMS", path, {"factoryCode": "TMS"}))
        trunc = data_notes.snapshot()["truncated"]
    finally:
        mes_gateway.request = old_req
        if old_env is None:
            os.environ.pop("MES_MAX_PAGES", None)
        else:
            os.environ["MES_MAX_PAGES"] = old_env
    return rows, pages, trunc


def rows_n(n, start=1):
    return [{"id": i} for i in range(start, start + n)]


def page_content(n, tp, start=1):
    return {"data": {"content": rows_n(n, start), "totalPages": tp}}


SERVICES = [
    ("WH", wh.WhService(), "/gr/purchase/search"),
    ("SUPPLY", ss.SupplyService(), "/stock-closing-report/search"),
]

# ---- 0 dong: moi ca cho ca hai service ----
ZERO_BODIES = [
    ("data-rong", {"data": {}}),
    ("data-totalPages-0", {"data": {"totalPages": 0}}),
    ("data-totalElements-0", {"data": {"totalElements": 0, "totalPages": 0, "number": 0, "size": 500}}),
    ("data-content-None", {"data": {"content": None, "totalPages": 0}}),
    ("content-None", {"content": None, "totalPages": 0}),
    ("status-500", {"status": 500, "message": "err"}),
    ("data-status-500", {"data": {"status": 500, "message": "err"}}),
    ("data-None", {"data": None}),
    ("data-str", {"data": "x"}),
    ("data-so", {"data": 5}),
    ("data-bool", {"data": True}),
    ("chuoi", "chuoi"),
    ("None", None),
    ("list-rong", []),
]

for tag, svc, path in SERVICES:
    for name, body in ZERO_BODIES:
        r, p, t = run_fetch(svc, path, [body])
        check("%s 0-dong %s -> [] 1 luot, khong note" % (tag, name), r == [] and p == [0] and t == [])

# ---- loc dong: chi dict ----
for tag, svc, path in SERVICES:
    r, p, t = run_fetch(svc, path, [{"data": [None, "x", 1, [], {"id": 1}]}])
    check("%s loc-list -> [id1]" % tag, r == [{"id": 1}] and p == [0] and t == [])
    r, p, t = run_fetch(svc, path, [{"data": {"content": [None, {"id": 1}], "totalPages": 1}}])
    check("%s loc-content -> [id1]" % tag, r == [{"id": 1}] and p == [0] and t == [])
    r, p, t = run_fetch(svc, path, [[{"id": 1}, None]])
    check("%s loc-list-cap1 -> [id1]" % tag, r == [{"id": 1}] and p == [0] and t == [])

# ---- ban ghi don giu ----
for tag, svc, path in SERVICES:
    r, p, t = run_fetch(svc, path, [{"data": {"id": 7, "qty": 5}}])
    check("%s don id7 -> 1 dong" % tag, r == [{"id": 7, "qty": 5}] and p == [0] and t == [])
    r, p, t = run_fetch(svc, path, [{"data": {"totalPages": 0, "qty": 1}}])
    check("%s don totalPages0+qty -> 1 dong" % tag, r == [{"totalPages": 0, "qty": 1}] and p == [0])

# ---- phan trang ----
for tag, svc, path in SERVICES:
    r, p, t = run_fetch(svc, path, [page_content(1, "2", 1), page_content(1, "2", 2)])
    check("%s tp-chuoi-2 -> 2 luot 2 dong" % tag, r == [{"id": 1}, {"id": 2}] and p == [0, 1] and t == [])
    r, p, t = run_fetch(svc, path, [page_content(3, "abc")])
    check("%s tp-abc+3dong -> 1 luot, khong note" % tag, len(r) == 3 and p == [0] and t == [])
    r, p, t = run_fetch(svc, path, [page_content(500, None)])
    check("%s tp-None+500dong -> 1 luot + unreadable" % tag,
          len(r) == 500 and p == [0] and len(t) == 1 and t[0].get("reason") == "unreadable"
          and t[0].get("pages") == 1 and t[0].get("total_pages") is None)
    r, p, t = run_fetch(svc, path, [page_content(1, 2.5, 1), page_content(1, 2.5, 2), page_content(1, 2.5, 3)])
    check("%s tp-2.5 -> 3 luot" % tag, len(r) == 3 and p == [0, 1, 2] and t == [])
    for bad in ("x", "0"):
        r, p, t = run_fetch(svc, path, [page_content(1, 10 ** 9)] * 41, env_max=bad)
        check("%s MAX-%s -> tran 40" % (tag, bad), p == list(range(40)) and len(t) == 1
              and t[0].get("reason") == "cap" and t[0].get("pages") == 40)
    r, p, t = run_fetch(svc, path, [page_content(1, 10 ** 9)] * 4, env_max="3")
    check("%s MAX-3 tp-1e9 -> 3 luot cap 1e9" % tag, p == [0, 1, 2] and len(t) == 1
          and t[0].get("reason") == "cap" and t[0].get("total_pages") == 10 ** 9)
    r, p, t = run_fetch(svc, path, [page_content(2, 3, 1), {"data": {"totalPages": 3}}])
    # B72: trang giua vo + totalPages=3 cho biet con trang sau -> cat + unreadable (truoc day im lang)
    check("%s trang-giua-vo -> giu 2 dong, cat unreadable" % tag, r == [{"id": 1}, {"id": 2}] and p == [0, 1] and len(t) == 1 and t[0].get("reason") == "unreadable")
    # nan / vo o trang dau
    r, p, t = run_fetch(svc, path, [page_content(2, float("nan"))])
    check("%s tp-nan+2dong -> 1 luot het" % tag, len(r) == 2 and p == [0] and t == [])

# ---- bo sung ca bang (du >= 60 ca moi service) ----
EXTRA_ZERO = [
    ("data-content-rong", {"data": {"content": [], "totalPages": 0}}),
    ("data-content-rong-tp5", {"data": {"content": []}}),
    ("content-rong", {"content": []}),
    ("data-tp-None", {"data": {"totalPages": None}}),
    ("data-False", {"data": False}),
    ("data-0", {"data": 0}),
    ("dict-rong", {}),
    ("dict-la", {"a": 1}),
    ("data-list-rong-trong", {"data": {"content": [], "totalPages": 3}}),
    ("data-vo-full", {"data": {"content": None, "totalPages": 5, "totalElements": 0}}),
]
for tag, svc, path in SERVICES:
    for name, body in EXTRA_ZERO:
        r, p, t = run_fetch(svc, path, [body])
        # B72: trang dau rong ma totalPages > 1 -> cat unreadable; con lai (tp<=1 / khong doc duoc) -> het
        co_tiep = name in ("data-list-rong-trong", "data-vo-full")
        check("%s 0-dong-x %s -> []" % (tag, name),
              r == [] and p == [0] and (t == [] if not co_tiep else (len(t) == 1 and t[0].get("reason") == "unreadable")))

for tag, svc, path in SERVICES:
    r, p, t = run_fetch(svc, path, [{"data": [{"id": 1}, {"id": 2}, None, "z"]}])
    check("%s loc-list-2dict -> 2 dong" % tag, r == [{"id": 1}, {"id": 2}] and t == [])
    r, p, t = run_fetch(svc, path, [{"data": {"content": [{"id": 1}, None, 5, {"id": 2}], "totalPages": 1}}])
    check("%s loc-content-2dict -> 2 dong" % tag, r == [{"id": 1}, {"id": 2}] and t == [])
    r, p, t = run_fetch(svc, path, [[None, "x", 5]])
    check("%s loc-list-cap1-toan-rac -> []" % tag, r == [] and t == [])
    r, p, t = run_fetch(svc, path, [{"data": {"content": [], "totalPages": 1}}])
    check("%s content-rong-tp1 -> [] het" % tag, r == [] and p == [0] and t == [])

for tag, svc, path in SERVICES:
    r, p, t = run_fetch(svc, path, [{"data": {"id": 7}}])
    check("%s don id7-min -> 1 dong" % tag, r == [{"id": 7}] and t == [])
    r, p, t = run_fetch(svc, path, [{"data": {"qty": 1, "code": "A"}}])
    check("%s don qty-code -> 1 dong" % tag, r == [{"qty": 1, "code": "A"}] and t == [])
    r, p, t = run_fetch(svc, path, [{"content": [{"id": 9}]}])
    check("%s content-cap1-list -> 1 dong" % tag, r == [{"id": 9}] and t == [])

for tag, svc, path in SERVICES:
    r, p, t = run_fetch(svc, path, [page_content(1, " 2 ", 1), page_content(1, " 2 ", 2)])
    check("%s tp-' 2 ' -> 2 luot" % tag, len(r) == 2 and p == [0, 1] and t == [])
    r, p, t = run_fetch(svc, path, [page_content(1, 2.0, 1), page_content(1, 2.0, 2)])
    check("%s tp-2.0 -> 2 luot" % tag, len(r) == 2 and p == [0, 1] and t == [])
    r, p, t = run_fetch(svc, path, [page_content(1, "2.0", 1), page_content(1, "2.0", 2)])
    check("%s tp-'2.0' -> 2 luot" % tag, len(r) == 2 and p == [0, 1] and t == [])
    r, p, t = run_fetch(svc, path, [page_content(4, True)])
    check("%s tp-True+4dong -> 1 luot het" % tag, len(r) == 4 and p == [0] and t == [])
    r, p, t = run_fetch(svc, path, [page_content(4, 0)])
    check("%s tp-0+4dong -> 1 luot het" % tag, len(r) == 4 and p == [0] and t == [])
    r, p, t = run_fetch(svc, path, [page_content(4, -3)])
    check("%s tp-am+4dong -> 1 luot het" % tag, len(r) == 4 and p == [0] and t == [])
    r, p, t = run_fetch(svc, path, [page_content(500, "abc")])
    check("%s tp-abc+500dong -> unreadable" % tag,
          len(r) == 500 and p == [0] and len(t) == 1 and t[0].get("reason") == "unreadable")
    r, p, t = run_fetch(svc, path, [page_content(3, None)])
    check("%s tp-None+3dong -> het khong note" % tag, len(r) == 3 and p == [0] and t == [])
    r, p, t = run_fetch(svc, path, [page_content(2, 1, 1)])
    check("%s tp-1 -> 1 luot" % tag, len(r) == 2 and p == [0] and t == [])
    r, p, t = run_fetch(svc, path, [page_content(2, {}, 1)])
    check("%s tp-dict+2dong -> het" % tag, len(r) == 2 and p == [0] and t == [])
    r, p, t = run_fetch(svc, path, [page_content(2, [], 1)])
    check("%s tp-list+2dong -> het" % tag, len(r) == 2 and p == [0] and t == [])
    r, p, t = run_fetch(svc, path, [page_content(499, 2, 1), page_content(499, 2, 500)])
    check("%s tp-2 full-499 -> 2 luot" % tag, len(r) == 998 and p == [0, 1] and t == [])

for tag, svc, path in SERVICES:
    r, p, t = run_fetch(svc, path, [{"data": {"content": [{"id": 1}], "totalPages": "xyz"}}])
    check("%s content-1dict-tp-xyz -> 1 dong het" % tag, r == [{"id": 1}] and p == [0] and t == [])
    r, p, t = run_fetch(svc, path, [{"data": {"content": [{"id": 1}] * 500}}])
    check("%s content-500-khong-tp -> unreadable" % tag,
          len(r) == 500 and p == [0] and len(t) == 1 and t[0].get("reason") == "unreadable")
    r, p, t = run_fetch(svc, path, [{"data": {"content": "x", "totalPages": 3}}])
    check("%s content-str -> 0 dong, cat (tp=3)" % tag, r == [] and p == [0] and len(t) == 1 and t[0].get("reason") == "unreadable")
    r, p, t = run_fetch(svc, path, [{"data": {"content": 5}}])
    check("%s content-so -> 0 dong" % tag, r == [] and p == [0] and t == [])
    r, p, t = run_fetch(svc, path, [{"data": {"content": {"id": 1}}}])
    check("%s content-dict -> 0 dong" % tag, r == [] and p == [0] and t == [])
    r, p, t = run_fetch(svc, path, [{"data": {"message": "het", "totalPages": 2}}])
    check("%s vo-message-tp2 -> 0 dong, cat (tp=2)" % tag, r == [] and p == [0] and len(t) == 1 and t[0].get("reason") == "unreadable")

# ---- qua toan luong: norm_gr tren vo trang -> [] ; content co None khong AttributeError ----
wh_svc = wh.WhService()
r, p, t = run_fetch(wh_svc, "/gr/purchase/search", [{"data": {"totalPages": 0, "totalElements": 0}}])
check("WH norm_gr vo-trang -> []", wh_svc._norm_gr(r, "purchase") == [])
r, p, t = run_fetch(wh_svc, "/gr/purchase/search", [{"data": {"content": [None, {"grNo": "G1"}], "totalPages": 1}}])
try:
    nr = wh_svc._norm_gr(r, "purchase")
    check("WH norm_gr content-None khong AttributeError", isinstance(nr, list) and len(nr) == 1)
except AttributeError:
    check("WH norm_gr content-None khong AttributeError", False)
ss_svc = ss.SupplyService()
r, p, t = run_fetch(ss_svc, "/stock-closing-report/search", [{"data": {"content": [None, {"id": 1}], "totalPages": 1}}])
check("SUPPLY content-None khong vo", r == [{"id": 1}])

# ---- so voi ban cu: _fetch_cu (than cu, khong phan HTTP) ----
def fetch_cu(bodies, max_pages):
    items = []
    pages = []
    trunc = []
    page = 0
    while True:
        d = bodies[page] if page < len(bodies) else bodies[-1]
        pages.append(page)
        data = d.get("data", d) if isinstance(d, dict) else d
        if isinstance(data, list):
            items.extend(data)
            break
        content = data.get("content") if isinstance(data, dict) else None
        if content is None:
            if data:
                items.append(data)
            break
        items.extend(content)
        tp = data.get("totalPages") or 1
        if page + 1 >= tp or not content:
            break
        page += 1
        if page >= max_pages:
            trunc.append({"pages": max_pages, "total_pages": int(tp) if tp else None, "reason": "cap"})
            break
    return items, pages, trunc


def fetch_moi(svc, path, bodies, max_pages):
    pages = []
    async def fake_request(method, url, params=None, headers=None, timeout=None, **kw):
        pg = (params or {}).get("page", 0)
        pages.append(pg)
        b = bodies[pg] if pg < len(bodies) else bodies[-1]
        return Resp(b)
    old_req = mes_gateway.request
    old_env = os.environ.get("MES_MAX_PAGES")
    os.environ["MES_MAX_PAGES"] = str(max_pages)
    mes_gateway.request = fake_request
    try:
        data_notes.begin()
        with _khai_tok(None):
            rows = asyncio.run(svc._fetch("TMS", path, {"factoryCode": "TMS"}))
        trunc = data_notes.snapshot()["truncated"]
    finally:
        mes_gateway.request = old_req
        if old_env is None:
            os.environ.pop("MES_MAX_PAGES", None)
        else:
            os.environ["MES_MAX_PAGES"] = old_env
    return rows, pages, trunc


_LOOP = asyncio.new_event_loop()
rng = random.Random(20261020)
NCMP = 0 if os.getenv("C21_FAST") == "1" else 2000
for tag, svc, path in SERVICES:
    for i in range(NCMP):
        tp = rng.randint(1, 60)
        mx = rng.randint(1, 60)
        n0 = rng.randint(1, 499)
        bodies = []
        need = min(tp, mx)
        nid = 1
        for pg in range(need):
            n = n0 if pg == 0 else rng.randint(1, 499)
            bodies.append(page_content(n, tp, nid))
            nid += n
        rm, pm, tm = fetch_moi(svc, path, bodies, mx)
        rc, pc, tc = fetch_cu(bodies, mx)
        tm_s = [(x.get("pages"), x.get("total_pages"), x.get("reason")) for x in tm]
        tc_s = [(x.get("pages"), x.get("total_pages"), x.get("reason")) for x in tc]
        if not (rm == rc and pm == pc and tm_s == tc_s):
            check("%s so-cu #%d (tp=%d mx=%d)" % (tag, i, tp, mx), False)
            break
    else:
        check("%s so-cu %d bo" % (tag, NCMP), True)

print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(0 if fails == 0 else 1)
