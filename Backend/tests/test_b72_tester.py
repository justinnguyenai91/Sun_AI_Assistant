# -*- coding: utf-8 -*-
"""B72 tester S1t - pha trang giua rong/vo (oee/wh/supply), offline: mes_gateway.request bi thay, 0 MES/Groq.
Chay: python tests/test_b72_tester.py (tu Backend). Khong ghi file, khong xoa gi."""
import asyncio
import io
import itertools
import logging
import os
import random
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402
from app.adapters import data_notes, mes_gateway, phan_trang  # noqa: E402
from app.adapters import oee_service as oee_mod  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters import wh_service as wh  # noqa: E402
from app.adapters.errors import MesAuthError  # noqa: E402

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
    def __init__(self, b, code=200):
        self._b, self.status_code, self.text = b, code, "x"

    def json(self):
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("loi %d" % self.status_code, request=None, response=None)


class Cap(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.msgs = []

    def emit(self, r):
        self.msgs.append(r.getMessage())


_tag = itertools.count()
SVC = {"oee": (oee_mod.OeeService(), "/production/search-v2", oee_mod.PAGE_SIZE),
       "wh": (wh.WhService(), "/gr/purchase/search", wh.PAGE_SIZE),
       "su": (ss.SupplyService(), "/stock-closing-report/search", ss.PAGE_SIZE)}
TOKEN = "TOK-B72-BI-MAT-XYZ"


def fetch(kind, page_fn, max_pages=None, token=TOKEN):
    """page_fn(p) -> body | ("code", n). Tra dict: ids, calls, tr, logs, err, rows_trunc."""
    svc, path, _ = SVC[kind]
    calls = []
    params = {"t": "b72t-%d" % next(_tag)}

    async def req2(method, url, *, params=None, json_body=None, headers=None, timeout=60, verify=True, retries=3, cacheable=True, nhi_phan=False):
        calls.append(int((params or {}).get("page", 0)))
        if len(calls) > 100:
            raise RuntimeError("lap vo han")
        b = page_fn(calls[-1])
        if isinstance(b, tuple):
            return Resp({"statusCode": 401}, b[1])
        return Resp(b)

    old, oe = mes_gateway.request, os.environ.get("MES_MAX_PAGES")
    mes_gateway.request = req2
    if max_pages is None:
        os.environ.pop("MES_MAX_PAGES", None)
    else:
        os.environ["MES_MAX_PAGES"] = str(max_pages)
    cap = Cap()
    logging.getLogger().addHandler(cap)
    res = {"calls": calls, "logs": cap.msgs, "err": None, "ids": None, "tr": None, "rt": None}
    try:
        async def go():
            data_notes.begin()
            f = svc._fetch_all if kind == "oee" else svc._fetch
            try:
                r = await f("FAC01", path, params, token=token)
                res["ids"] = [x["id"] for x in r]
                res["rt"] = getattr(r, "truncated", None)
            except Exception as e:  # noqa: BLE001
                res["err"] = e
            res["tr"] = data_notes.snapshot()["truncated"]
        with _khai_tok(token):
            asyncio.run(go())
    finally:
        logging.getLogger().removeHandler(cap)
        mes_gateway.request = old
        if oe is not None:
            os.environ["MES_MAX_PAGES"] = oe
    return res


def rows(n, s=0):
    return [{"id": s + i} for i in range(n)]


def pg(n, tp, off=0):
    d = {"content": rows(n, off)}
    if tp is not None:
        d["totalPages"] = tp
    return {"data": d}


UNR = data_notes.REASON_UNREADABLE

# ---- 1. ma tran: kieu vo x vi tri x totalPages (3 service) ----
VO = {
    "dict-rong": lambda tp: {"data": {"totalPages": tp}},
    "content-null": lambda tp: {"data": {"content": None, "totalPages": tp}},
    "content-list-rong": lambda tp: {"data": {"content": [], "totalPages": tp}},
    "content-str": lambda tp: {"data": {"content": "loi", "totalPages": tp}},
    "content-dict": lambda tp: {"data": {"content": {"id": 1}, "totalPages": tp}},
    "dong-khong-dict": lambda tp: {"data": {"content": [None, "a", 3, [1]], "totalPages": tp}},
    "message-vo": lambda tp: {"data": {"message": "loi", "status": 500, "totalPages": tp}},
    "top-level-content-rong": lambda tp: {"content": [], "totalPages": tp},
}
for kind in SVC:
    PS = SVC[kind][2]
    for vname, mk in VO.items():
        for pos in (0, 1, 3):  # vi tri trang hong, tp=5 -> con trang sau
            for tp in (5, "5", 5.0, 4.2):
                def fn(p, mk=mk, pos=pos, tp=tp):
                    return mk(tp) if p == pos else pg(2, tp, p * 10)
                r = fetch(kind, fn)
                t = "%s/%s/pos%d/tp%r " % (kind, vname, pos, tp)
                check(t + "dung dung trang hong", r["calls"] == list(range(pos + 1)), r["calls"])
                check(t + "giu dong cac trang truoc", r["ids"] is not None and len(r["ids"]) == 2 * pos, r["ids"])
                check(t + "1 muc truncated unreadable pages=pos+1",
                      len(r["tr"]) == 1 and r["tr"][0]["reason"] == UNR and r["tr"][0]["pages"] == pos + 1, r["tr"])
                check(t + "khong ro token", not any(TOKEN in m for m in r["logs"]), r["logs"])
        # trang hong dung la trang cuoi / tp=1 / tp het -> khong cat
        for tp, pos in ((5, 4), (3, 2), (1, 0), (2, 1)):
            r = fetch(kind, lambda p, mk=mk, pos=pos, tp=tp: mk(tp) if p == pos else pg(2, tp, p * 10))
            check("%s/%s tp=%d trang cuoi rong khong cat" % (kind, vname, tp), r["tr"] == [] and r["calls"] == list(range(pos + 1)), (r["calls"], r["tr"]))
        for tp in (0, -3, "abc", None, True, float("nan"), float("inf"), "1e3", "٣", [], {}):
            r = fetch(kind, lambda p, mk=mk, tp=tp: mk(tp) if p == 1 else pg(2, 5, p * 10))
            # B72b: trang 0 da bao tp=5 -> tp rac o trang giua khong xoa duoc tong da nho -> cat + unreadable
            check("%s/%s tp-rac %r o trang giua -> cat unreadable (nho tong 5)" % (kind, vname, tp),
                  r["calls"] == [0, 1] and len(r["tr"]) == 1 and r["tr"][0]["reason"] == UNR
                  and r["tr"][0]["pages"] == 2 and r["tr"][0]["total_pages"] == 5, (r["calls"], r["tr"]))

# B72b: totalPages chi doc duoc o trang truoc, trang giua la vo khong co tp -> nho tong 5 -> cat + unreadable.
for kind in SVC:
    for nm, b in (("data-null", {"data": None}), ("data-list-rong", {"data": []}), ("data-dict-rong", {"data": {}}),
                  ("data-str", {"data": "x"})):
        r = fetch(kind, lambda p, b=b: b if p == 1 else pg(2, 5, p * 10))
        check("%s %s: khong nem, dung o trang 2, cat unreadable total 5" % (kind, nm),
              r["err"] is None and r["calls"] == [0, 1] and len(r["tr"]) == 1 and r["tr"][0]["reason"] == UNR
              and r["tr"][0]["pages"] == 2 and r["tr"][0]["total_pages"] == 5, (r["calls"], r["err"], r["tr"]))

# ---- 2. tran MES_MAX_PAGES: trang rong truoc tran -> unreadable (khong phai cap) ----
for kind in SVC:
    r = fetch(kind, lambda p: VO["content-list-rong"](5) if p == 1 else pg(2, 5, p * 10), max_pages=2)
    check(kind + " tran=2, trang 2 rong -> 1 muc, pages=2", len(r["tr"]) == 1 and r["tr"][0]["pages"] == 2, r["tr"])
    r = fetch(kind, lambda p: pg(2, 5, p * 10), max_pages=2)
    check(kind + " tran=2 binh thuong -> cap (khong unreadable)", len(r["tr"]) == 1 and r["tr"][0]["reason"] == data_notes.REASON_CAP, r["tr"])

# OEE: _Rows.truncated (dem_serial doc bi_cat) = page+1 khi cat giua
r = fetch("oee", lambda p: VO["dict-rong"](5) if p == 2 else pg(2, 5, p * 10))
check("oee rows.truncated = 3 khi cat o trang 3", r["rt"] == 3, r["rt"])
r = fetch("oee", lambda p: pg(2, 3, p * 10))
check("oee rows.truncated = 0 khi du", r["rt"] == 0, r["rt"])

# ---- 3. khong lui: trang hop le ngau nhien (seed co dinh) 3 service x 320 -> calls/dong/truncated theo mo hinh ----
rng = random.Random(72)
for kind in SVC:
    PS = SVC[kind][2]
    for i in range(320):
        tp = rng.choice([1, 2, 3, 4, 5, 8])
        fmt = rng.choice([lambda x: x, str, float])
        mp = rng.choice([None, 2, 3, 40])
        ns = [rng.choice([1, 3, PS]) for _ in range(tp)]
        ns[-1] = rng.choice([0, 1, 5, PS])
        r = fetch(kind, lambda p, ns=ns, tp=tp, fmt=fmt: pg(ns[p], fmt(tp), p * 1000), max_pages=mp)
        eff = min(tp, mp or 40)
        want_calls = list(range(eff))
        want_ids = sum(ns[:eff])
        ok = r["calls"] == want_calls and r["err"] is None and len(r["ids"]) == want_ids
        cat = tp > (mp or 40)
        ok = ok and ((len(r["tr"]) == 1 and r["tr"][0]["reason"] == data_notes.REASON_CAP) if cat else r["tr"] == [])
        check("%s hop le #%d tp=%r mp=%r" % (kind, i, tp, mp), ok, (r["calls"], r["tr"], ns))
    # khong tp: trang day -> unreadable; trang ngan -> het
    r = fetch(kind, lambda p: pg(PS, None))
    check(kind + " khong tp, trang day -> cat unreadable 1 trang", r["calls"] == [0] and len(r["tr"]) == 1 and r["tr"][0]["reason"] == UNR, (r["calls"], r["tr"]))
    r = fetch(kind, lambda p: pg(0, None))
    check(kind + " khong tp, rong -> het, khong cat", r["calls"] == [0] and r["tr"] == [], (r["calls"], r["tr"]))

# ---- 4. loi HTTP giua chung van nem nhu cu, khong lo token ----
for kind in SVC:
    for code in (401, 403, 601):
        r = fetch(kind, lambda p, c=code: ("code", c) if p == 1 else pg(2, 5, p * 10))
        check("%s %d giua chung -> MesAuthError" % (kind, code), isinstance(r["err"], MesAuthError) and r["calls"] == [0, 1], (r["err"], r["calls"]))
        check("%s %d khong lo token" % (kind, code), r["err"] is not None and TOKEN not in str(r["err"]) and not any(TOKEN in m for m in r["logs"]))
    for code in (500, 502, 599):
        r = fetch(kind, lambda p, c=code: ("code", c) if p == 2 else pg(2, 5, p * 10))
        check("%s %d giua chung -> nem (khong im lang)" % (kind, code), r["err"] is not None and r["calls"] == [0, 1, 2], (r["err"], r["calls"]))
        check("%s %d khong lo token" % (kind, code), TOKEN not in str(r["err"]) and not any(TOKEN in m for m in r["logs"]))
        if kind == "oee":
            # B93b (de bai 43 muc 2): OEE 5xx -> HTTPStatusError co ma (cau B93), khong con ConnectError
            check("oee %d -> HTTPStatusError ma %d (B93b)" % (code, code), isinstance(r["err"], httpx.HTTPStatusError)
                  and r["err"].response.status_code == code, type(r["err"]))

# ---- 5. lop thuan phan_trang ----
for pg_, tp_, n_, want in [(0, 5, 0, "khong_ro"), (3, 5, 0, "khong_ro"), (4, 5, 0, "het"), (7, 5, 0, "het"),
                           (0, None, 0, "het"), (0, 1, 0, "het"), (-1, 5, 0, "khong_ro"), (0, 5, 3, "tiep")]:
    check("buoc_tiep(%r,%r,%r)" % (pg_, tp_, n_), phan_trang.buoc_tiep(pg_, tp_, n_, 40, 500) == want)
for args in [(None, None), ("x", {}), (0, {"totalPages": object()}), (1, {"totalPages": 10 ** 400}), (2.5, {"totalPages": 9}),
             (None, {"totalPages": 3}), (0, 5), (0, [{"totalPages": 3}])]:
    try:
        v = phan_trang.cat_giua(*args)
        check("cat_giua%r khong nem va la bool" % (args,), isinstance(v, bool))
    except Exception as e:  # noqa: BLE001
        check("cat_giua%r khong nem" % (args,), False, repr(e))

print(("DAT — 0 loi / %d ca" % ncase) if not fails else ("HONG — %d loi / %d ca" % (fails, ncase)))
sys.exit(1 if fails else 0)
