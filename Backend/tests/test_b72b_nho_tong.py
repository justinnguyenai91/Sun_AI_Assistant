# -*- coding: utf-8 -*-
"""B72b - nho totalPages lon nhat o cac trang truoc: trang giua la vo KHONG mang totalPages van phai cat + ghi chu.
Offline: mes_gateway.request bi thay, 0 MES/Groq. Chay: python tests/test_b72b_nho_tong.py (tu Backend)."""
import asyncio
import io
import itertools
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, mes_gateway, phan_trang  # noqa: E402
from app.adapters import oee_service as oee_mod  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import wh_service as wh  # noqa: E402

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
    def __init__(self, b):
        self._b, self.status_code, self.text = b, 200, "x"

    def json(self):
        return self._b

    def raise_for_status(self):
        return None


_tag = itertools.count()
SVC = {"oee": (oee_mod.OeeService(), "/production/search-v2"),
       "wh": (wh.WhService(), "/gr/purchase/search"),
       "su": (ss.SupplyService(), "/stock-closing-report/search")}
UNR = data_notes.REASON_UNREADABLE


def fetch(kind, page_fn, params=None, lan=1):
    """Chay _fetch `lan` lan cung tham so (lan 2 voi OEE = trung cache). Tra (calls, ids, truncated cua lan cuoi)."""
    svc, path = SVC[kind]
    calls = []
    params = params or {"t": "b72b-%d" % next(_tag)}

    async def req(method, url, params=None, headers=None, timeout=None):
        calls.append(int((params or {}).get("page", 0)))
        if len(calls) > 50:
            raise RuntimeError("lap vo han")
        return Resp(page_fn(calls[-1]))

    old = mes_gateway.request
    oe = os.environ.pop("MES_MAX_PAGES", None)
    mes_gateway.request = req
    out = {}
    try:
        async def go():
            for _ in range(lan):
                data_notes.begin()
                f = svc._fetch_all if kind == "oee" else svc._fetch
                r = await f("FAC01", path, params, token="tok")
                out["ids"] = [x["id"] for x in r]
                out["tr"] = data_notes.snapshot()["truncated"]
        with _khai_tok("tok"):
            asyncio.run(go())
    finally:
        mes_gateway.request = old
        if oe is not None:
            os.environ["MES_MAX_PAGES"] = oe
    return calls, out["ids"], out["tr"]


def pg(n, tp, off=0):
    d = {"content": [{"id": off + i} for i in range(n)]}
    if tp is not None:
        d["totalPages"] = tp
    return {"data": d}


VO = {"data-dict-rong": {"data": {}}, "data-null": {"data": None}, "data-list-rong": {"data": []},
      "data-str": {"data": "x"}, "content-rong-top": {"content": []}}

for kind in SVC:
    # 1. vo khong totalPages o trang 2, trang 0-1 bao tp=5 -> cat, nho tong 5, khong goi trang sau
    for nm, vo in VO.items():
        calls, ids, tr = fetch(kind, lambda p, vo=vo: vo if p == 2 else pg(2, 5, p * 10))
        t = "%s/%s " % (kind, nm)
        check(t + "dung o trang 3 (3 luot MES)", calls == [0, 1, 2], calls)
        check(t + "giu 4 dong truoc", len(ids) == 4, ids)
        check(t + "1 muc unreadable pages=3 total=5",
              len(tr) == 1 and tr[0]["reason"] == UNR and tr[0]["pages"] == 3 and tr[0]["total_pages"] == 5, tr)

    # 2. tp tang giua chung (3 -> 5): nho 5
    calls, ids, tr = fetch(kind, lambda p: VO["data-dict-rong"] if p == 2 else pg(2, 3 if p == 0 else 5, p * 10))
    check(kind + " tp 3->5 nho 5", calls == [0, 1, 2] and len(tr) == 1 and tr[0]["total_pages"] == 5, (calls, tr))
    # tp giam (5 -> 3): van nho LON nhat
    calls, ids, tr = fetch(kind, lambda p: VO["data-dict-rong"] if p == 2 else pg(2, 5 if p == 0 else 3, p * 10))
    check(kind + " tp 5->3 nho lon nhat 5", calls == [0, 1, 2] and len(tr) == 1 and tr[0]["total_pages"] == 5, (calls, tr))
    # tp chi 3 va trang 2 la vo = trang cuoi that -> khong cat
    for nm, vo in VO.items():
        calls, ids, tr = fetch(kind, lambda p, vo=vo: vo if p == 2 else pg(2, 3, p * 10))
        check("%s/%s trang cuoi rong (tong 3) khong cat" % (kind, nm), calls == [0, 1, 2] and tr == [], (calls, tr))
        calls, ids, tr = fetch(kind, lambda p, vo=vo: vo if p == 4 else pg(2, 5, p * 10))
        check("%s/%s trang 5/5 rong khong cat" % (kind, nm), calls == [0, 1, 2, 3, 4] and tr == [], (calls, tr))
    # 3. chua tung doc duoc tp: luat C20 (trang dau vo -> het, khong cat)
    for nm, vo in VO.items():
        calls, ids, tr = fetch(kind, lambda p, vo=vo: vo)
        check("%s/%s chua tung co tp -> het, khong cat (C20)" % (kind, nm), calls == [0] and tr == [], (calls, tr))
    # trang dau co dong nhung khong co tp, ngan hon trang -> het (C20), khong tinh la nho
    calls, ids, tr = fetch(kind, lambda p: pg(2, None))
    check(kind + " khong tp, trang ngan -> het", calls == [0] and tr == [], (calls, tr))
    # trang vo CO tp rieng lon hon tong da nho -> dung so lon hon
    calls, ids, tr = fetch(kind, lambda p: {"data": {"totalPages": 7}} if p == 1 else pg(2, 5, p * 10))
    check(kind + " vo mang tp=7 > nho 5 -> total 7", calls == [0, 1] and len(tr) == 1 and tr[0]["total_pages"] == 7, (calls, tr))

# 3b. body ngoai cung vo (khong data/content) o trang giua
BODY_VO = {"body-rong": {}, "body-message": {"message": "x"}, "body-tp-khong-data": {"totalPages": 5}}
for kind in SVC:
    for nm, vo in BODY_VO.items():
        calls, ids, tr = fetch(kind, lambda p, vo=vo: vo if p == 2 else pg(2, 5, p * 10))
        check("%s/%s trang 3 -> cat unreadable total 5" % (kind, nm),
              calls == [0, 1, 2] and len(tr) == 1 and tr[0]["reason"] == UNR and tr[0]["pages"] == 3
              and tr[0]["total_pages"] == 5, (calls, tr))
        if "totalPages" not in vo:  # body mang tp=5 tu noi no la bang chung con trang sau -> cat dung
            calls, ids, tr = fetch(kind, lambda p, vo=vo: vo if p == 2 else pg(2, 3, p * 10))
            check("%s/%s trang cuoi (tong 3) khong cat" % (kind, nm), calls == [0, 1, 2] and tr == [], (calls, tr))
        calls, ids, tr = fetch(kind, lambda p, vo=vo: vo)
        check("%s/%s trang 0 khong cat" % (kind, nm), calls == [0] and tr == [], (calls, tr))

# 4. cache OEE giu reason unreadable (lan 2 khong goi MES nua)
calls, ids, tr = fetch("oee", lambda p: VO["data-null"] if p == 2 else pg(2, 5, p * 10), lan=2)
check("oee cache giu reason unreadable", calls == [0, 1, 2] and len(tr) == 1 and tr[0]["reason"] == UNR, (calls, tr))

# 5. don vi: doc_tong_nho / cat_giua
check("doc_tong_nho max", phan_trang.doc_tong_nho(5, {"totalPages": 3}) == 5)
check("doc_tong_nho tang", phan_trang.doc_tong_nho(3, {"totalPages": "5"}) == 5)
check("doc_tong_nho vo khong tp dung nho", phan_trang.doc_tong_nho(5, None) == 5 and phan_trang.doc_tong_nho(5, "x") == 5)
check("doc_tong_nho chua tung biet", phan_trang.doc_tong_nho(None, {}) is None and phan_trang.doc_tong_nho(None, []) is None)
check("doc_tong_nho nho rac", phan_trang.doc_tong_nho(True, {}) is None and phan_trang.doc_tong_nho(0, {}) is None
      and phan_trang.doc_tong_nho("5", {}) is None)
check("cat_giua dung nho", phan_trang.cat_giua(2, None, 5) is True and phan_trang.cat_giua(4, None, 5) is False)
check("cat_giua khong nho giu luat cu", phan_trang.cat_giua(2, {}) is False and phan_trang.cat_giua(2, {"totalPages": 5}) is True)

print(("DAT — 0 loi / %d ca" % ncase) if not fails else ("HONG — %d loi / %d ca" % (fails, ncase)))
sys.exit(1 if fails else 0)
