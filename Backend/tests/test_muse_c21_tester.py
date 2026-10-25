# -*- coding: utf-8 -*-
"""MUSE-C21 tester (S3) - pha _fetch cua WhService/SupplyService (offline, 0 MES/Groq). Chay: python tests/test_muse_c21_tester.py (tu Backend)."""
import asyncio
import io
import logging
import os
import random
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, mes_gateway  # noqa: E402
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
    def __init__(self, b, status=200):
        self._b, self.status_code, self.text = b, status, ""

    def json(self):
        return self._b

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("http %d" % self.status_code)


SVCS = [("WH", wh.WhService(), "/gr/purchase/search", wh.PAGE_SIZE),
        ("SU", ss.SupplyService(), "/stock-closing-report/search", ss.PAGE_SIZE)]


class Cap(logging.Handler):
    def __init__(self):
        super().__init__()
        self.msgs = []

    def emit(self, r):
        self.msgs.append(r.getMessage())


def fetch(svc, path, page_fn, env=None, token=None, cap=None):
    """page_fn(p) -> body | Resp | Exception. Tra (items, calls, trunc, err, headers)."""
    calls, hdrs = [], []

    async def req(method, url, params=None, headers=None, timeout=None, **kw):
        calls.append(int((params or {}).get("page", 0)))
        hdrs.append(dict(headers or {}))
        if len(calls) > 1500:
            raise AssertionError("lap vo han")
        r = page_fn(calls[-1] - 0 if False else calls[-1])
        if isinstance(r, BaseException):
            raise r
        return r if isinstance(r, Resp) else Resp(r)

    old, oe = mes_gateway.request, os.environ.get("MES_MAX_PAGES")
    mes_gateway.request = req
    if env is None:
        os.environ.pop("MES_MAX_PAGES", None)
    else:
        os.environ["MES_MAX_PAGES"] = env
    try:
        async def go():
            data_notes.begin()
            r = await svc._fetch("FAC01", path, {"x": 1}, token) if token else await svc._fetch("FAC01", path, {"x": 1})
            return r, data_notes.snapshot()["truncated"]
        try:
            with _khai_tok(token):
                items, tr = asyncio.run(go())
            return items, calls, tr, None, hdrs
        except Exception as e:  # noqa: BLE001
            return None, calls, None, e, hdrs
    finally:
        mes_gateway.request = old
        if oe is None:
            os.environ.pop("MES_MAX_PAGES", None)
        else:
            os.environ["MES_MAX_PAGES"] = oe


def rows(n, s=0):
    return [{"id": s + i} for i in range(n)]


def pg(content, tp):
    return {"data": {"content": content, "totalPages": tp}}


for tag, svc, path, PS in SVCS:
    # 1. vo trang / body la
    junk = [None, "", "x", 0, 5, 1.5, True, False, [], {}, {"data": []}, {"data": {}}, {"data": None}, {"data": ""},
            {"data": 0}, {"data": False}, {"data": [[]]}, {"data": [None]}, {"data": ["a", 1]},
            {"content": []}, {"content": None}, {"content": "x"}, {"content": 5}, {"data": {"content": "x"}},
            {"data": {"content": 5, "totalPages": 3}}, {"data": {"content": {}, "totalPages": 2}},
            {"data": {"content": [], "totalPages": 9}}, {"data": {"content": [None, "a", 3, []], "totalPages": 9}},
            {"data": {"totalPages": "x", "totalElements": None}}, {"data": {"empty": True, "first": True, "last": True}},
            {"data": {"pageable": {}, "sort": {}}}, {"error": "x"}, {"timestamp": 1, "path": "/a", "status": 404},
            {"a": 1}, {"data": {"status": 401}}]
    for i, b in enumerate(junk):
        its, c, tr, e, _ = fetch(svc, path, lambda p, b=b: b)
        exp_rows = [] if not (isinstance(b, dict) and False) else None
        check("%s junk%d %r khong sap" % (tag, i, b), e is None, e)
        check("%s junk%d 1 luot" % (tag, i), c == [0], c)
        check("%s junk%d chi dict" % (tag, i), e is None and all(isinstance(x, dict) for x in its), its)
        if i != 9 and not (isinstance(b, dict) and b == {"a": 1}):
            pass
    # {"a":1}: body khong data/content -> 0 dong
    its, c, tr, e, _ = fetch(svc, path, lambda p: {"a": 1})
    check("%s body-la 0 dong" % tag, its == [], its)
    its, c, tr, e, _ = fetch(svc, path, lambda p: {"data": {"status": 401}})
    check("%s data-status vo 0 dong" % tag, its == [], its)
    # ban ghi don
    its, c, tr, e, _ = fetch(svc, path, lambda p: {"data": {"id": 7, "qty": 5}})
    check("%s ban-ghi-don" % tag, its == [{"id": 7, "qty": 5}] and c == [0], its)
    its, c, tr, e, _ = fetch(svc, path, lambda p: {"data": {"content": "x", "id": 7}})
    check("%s content-chuoi+khoa-la giu 1 ban ghi" % tag, its == [{"content": "x", "id": 7}], its)

    # 2. dong khong phai dict, moi kieu
    for bad in [None, "s", 3, 1.5, True, [], [1], (), ["a"]]:
        for shape in ("list", "content", "root"):
            body = {"list": {"data": [bad, {"id": 1}, bad]}, "content": pg([bad, {"id": 1}, bad], 1),
                    "root": [bad, {"id": 1}]}[shape]
            its, c, tr, e, _ = fetch(svc, path, lambda p, b=body: b)
            check("%s loc %s %r" % (tag, shape, bad), its == [{"id": 1}] and c == [0], its)
    # trang toan rac nhieu trang -> khong lap vo han
    its, c, tr, e, _ = fetch(svc, path, lambda p: pg([None] * 10, 5))
    check("%s trang-rac totalPages5 dung" % tag, e is None and its == [] and len(c) == 1, c)

    # 3. totalPages la
    tps = [0, -1, -5, "0", "-1", "", " ", "abc", None, True, False, float("nan"), float("inf"), -0.5, [], {}, "1e3", "٣", "2,5"]
    for tp in tps:
        its, c, tr, e, _ = fetch(svc, path, lambda p, tp=tp: pg(rows(3), tp))
        check("%s tp=%r 3 dong -> 1 luot, khong note" % (tag, tp), e is None and c == [0] and len(its) == 3 and tr == [], (c, e, tr))
        its, c, tr, e, _ = fetch(svc, path, lambda p, tp=tp: pg(rows(PS), tp))
        check("%s tp=%r day -> 1 luot, unreadable" % (tag, tp), e is None and c == [0] and len(its) == PS
              and len(tr) == 1 and tr[0]["reason"] == "unreadable", (c, e, tr))
    for tp, n in [("2", 2), (" 2 ", 2), (2.0, 2), (2.5, 3), ("2.1", 3), (1, 1), (3, 3), (True and 2, 2)]:
        its, c, tr, e, _ = fetch(svc, path, lambda p: pg(rows(2, p * 10), tp))
        check("%s tp=%r -> %d luot" % (tag, tp, n), e is None and c == list(range(n)) and len(its) == 2 * n and tr == [], (c, e, tr))
    # rat lon + tran
    for big in (10 ** 9, 10 ** 12, 10 ** 30, 1e30):
        its, c, tr, e, _ = fetch(svc, path, lambda p, b=big: pg(rows(2, p * 10), b), env="3")
        check("%s tp=%r tran 3" % (tag, big), e is None and c == [0, 1, 2] and len(its) == 6 and len(tr) == 1
              and tr[0]["reason"] == "cap" and tr[0]["pages"] == 3, (c, e, tr))
    its, c, tr, e, _ = fetch(svc, path, lambda p: pg(rows(2, p * 10), 10 ** 9))
    check("%s tran mac dinh 40" % tag, e is None and len(c) == 40 and tr and tr[0]["reason"] == "cap", (len(c), e, tr))
    for env in ["x", "0", "-3", "", "3.5", "1e2", None, "99999999999999999999", "٣"]:
        its, c, tr, e, _ = fetch(svc, path, lambda p: pg(rows(1, p), 10 ** 6), env=env)
        check("%s env=%r khong sap, <=1000 luot" % (tag, env), e is None and 1 <= len(c) <= 1000, (len(c), e))
    its, c, tr, e, _ = fetch(svc, path, lambda p: pg(rows(1, p), 10 ** 6), env="5000")
    check("%s env=5000 ep 1000" % tag, e is None and len(c) == 1000, len(c))
    # tran bang tong: khong bao tran
    its, c, tr, e, _ = fetch(svc, path, lambda p: pg(rows(2, p * 10), 3), env="3")
    check("%s tong==tran khong bao cat" % tag, c == [0, 1, 2] and tr == [], (c, tr))
    its, c, tr, e, _ = fetch(svc, path, lambda p: pg(rows(2, p * 10), 4), env="3")
    check("%s tong>tran bao cat" % tag, c == [0, 1, 2] and len(tr) == 1 and tr[0]["total_pages"] == 4, (c, tr))

    # 4. trang giua chung
    def mid(p):
        return pg(rows(2, p * 10), 5) if p < 2 else {"data": {"totalPages": 5}}
    its, c, tr, e, _ = fetch(svc, path, mid)
    check("%s vo giua chung giu 4 dong" % tag, e is None and c == [0, 1, 2] and len(its) == 4, (c, its))
    for vo in (None, "x", [], {}, {"data": None}, {"data": []}, {"data": {"content": None}}):
        its, c, tr, e, _ = fetch(svc, path, lambda p, vo=vo: pg(rows(2, p * 10), 5) if p < 2 else vo)
        check("%s trang3=%r giu 4 dong, dung" % (tag, vo), e is None and c == [0, 1, 2] and len(its) == 4, (c, e))
    # luu y: trang giua chung rong khi con trang -> dung nhung co bao thieu khong? (ghi nhan)
    its, c, tr, e, _ = fetch(svc, path, mid)
    # B72 da sua: trang rong giua chung khi biet con trang sau -> cat + unreadable
    check("%s trang rong giua chung: cat unreadable (B72)" % tag, len(tr) == 1 and tr[0]["reason"] == "unreadable", tr)

    # 5. MES loi
    for code in (401, 403, 601):
        for at in (0, 1, 2):
            def f(p, code=code, at=at):
                return Resp({"statusCode": "E"}, code) if p == at else Resp(pg(rows(2, p * 10), 5))
            its, c, tr, e, _ = fetch(svc, path, f)
            check("%s %d o trang %d -> MesAuthError" % (tag, code, at), isinstance(e, MesAuthError) and c == list(range(at + 1)), (e, c))
    for code in (500, 502, 404):
        for at in (0, 2):
            def f(p, code=code, at=at):
                return Resp({"status": code}, code) if p == at else Resp(pg(rows(2, p * 10), 5))
            its, c, tr, e, _ = fetch(svc, path, f)
            check("%s http%d o trang %d -> nem loi, khong tra thieu" % (tag, code, at), e is not None and its is None and c == list(range(at + 1)), (e, c))
    for at in (0, 2):
        def f(p, at=at):
            return asyncio.TimeoutError() if p == at else Resp(pg(rows(2, p * 10), 5))
        its, c, tr, e, _ = fetch(svc, path, f)
        check("%s timeout o trang %d -> nem loi" % (tag, at), e is not None and its is None, (e, c))
        def f2(p, at=at):
            return ValueError("json") if p == at else Resp(pg(rows(2, p * 10), 5))
    class BadJson(Resp):
        def json(self):
            raise ValueError("html")
    its, c, tr, e, _ = fetch(svc, path, lambda p: BadJson(None) if p == 1 else pg(rows(2, p * 10), 5))
    check("%s json hong trang 2 -> khong tra thieu nhu du" % tag, (e is not None) or (tr and tr[0]["reason"] != "cap"), (e, tr))

    # 6. token + log
    cap = Cap()
    lg = logging.getLogger()
    lg.addHandler(cap)
    old_lv = lg.level
    lg.setLevel(logging.DEBUG)
    SECRET = "SECRETTOK_c21xyz"
    try:
        its, c, tr, e, h = fetch(svc, path, lambda p: pg(rows(2, p * 10), 3), token=SECRET)
        check("%s token di moi trang" % tag, len(h) == 3 and all(SECRET in x.get("Authorization", "") for x in h), h)
        check("%s khong 'Bearer Bearer'" % tag, all("Bearer Bearer" not in x.get("Authorization", "") for x in h))
        fetch(svc, path, lambda p: {"data": {"status": 1, "tok": SECRET}} if False else {"a": SECRET})
        fetch(svc, path, lambda p: pg(rows(PS), "x"), token=SECRET)
        fetch(svc, path, lambda p: pg(rows(2), 10 ** 9), env="2", token=SECRET)
        check("%s log khong chua token/gia tri body" % tag, not any(SECRET in m for m in cap.msgs), [m for m in cap.msgs if SECRET in m][:2])
    finally:
        lg.removeHandler(cap)
        lg.setLevel(old_lv)

    # 7. so voi ban cu (chep tu fa9d20b) tren bo hop le
    def fetch_cu(pages, max_pages):
        out, called, trunc, page = [], [], None, 0
        while True:
            called.append(page)
            d = pages[min(page, len(pages) - 1)]
            data = d.get("data", d) if isinstance(d, dict) else d
            if isinstance(data, list):
                out.extend(data)
                break
            content = data.get("content") if isinstance(data, dict) else None
            if content is None:
                if data:
                    out.append(data)
                break
            out.extend(content)
            tp = data.get("totalPages") or 1
            if page + 1 >= tp or not content:
                break
            page += 1
            if page >= max_pages:
                trunc = (max_pages, int(tp))
                break
        return out, called, trunc
    rnd = random.Random(2110)
    bad = 0
    for k in range(250):
        tp = rnd.randint(1, 60)
        mp = rnd.randint(1, 60)
        pages = [pg([{"id": (q, j)} for j in range(rnd.randint(1, 499))], tp) for q in range(tp)]
        eo, eca, et = fetch_cu(pages, mp)
        its, c, tr, e, _ = fetch(svc, path, lambda p, pages=pages: pages[p], env=str(mp))
        ok = e is None and its == eo and c == eca and ((not tr and et is None) or (len(tr) == 1 and et == (tr[0]["pages"], tr[0]["total_pages"])))
        if not ok:
            bad += 1
        check("%s so-voi-cu #%d tp=%d mp=%d" % (tag, k, tp, mp), ok, (c[:3], eca[:3], tr, et))

# 8. nhanh: _norm_gr qua luong
w = wh.WhService()
for body in ({"data": {"totalPages": 0}}, {"data": {"content": None, "totalPages": 0}}, {"status": 500, "message": "e"}):
    its, c, tr, e, _ = fetch(w, "/gr/purchase/search", lambda p, b=body: b)
    try:
        n = w._norm_gr(its, "purchase")
    except Exception as ex:  # noqa: BLE001
        n = ex
    check("WH _norm_gr %r -> []" % (body,), n == [], n)
its, c, tr, e, _ = fetch(w, "/gr/purchase/search", lambda p: pg([None, "x", {"id": 1}], 1))
try:
    w._norm_gr(its, "purchase")
    okn = True
except Exception as ex:  # noqa: BLE001
    okn = False
check("WH _norm_gr content co None khong AttributeError", okn)

print()
print(("DAT — 0 loi / %d ca" % ncase) if not fails else ("HONG — %d loi / %d ca" % (fails, ncase)))
sys.exit(1 if fails else 0)
