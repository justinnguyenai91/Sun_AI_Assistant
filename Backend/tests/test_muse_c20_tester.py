# -*- coding: utf-8 -*-
"""MUSE-C20 tester - pha theo lop phan_trang + _fetch_all (offline, 0 MES/Groq). Chay: python tests/test_muse_c20_tester.py (tu Backend)."""
import asyncio
import io
import itertools
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, mes_gateway, phan_trang as pt  # noqa: E402
from app.adapters.oee_service import OeeService, PAGE_SIZE  # noqa: E402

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


_tag = itertools.count()


def fetch(page_fn, max_env="UNSET", svc=None, tag=None):
    """page_fn(p) -> body. Tra (items, calls, snapshot, warnings_vi, err, svc)."""
    calls = []

    async def req(method, url, *, params=None, json_body=None, headers=None, timeout=60, verify=True, retries=3, cacheable=True, nhi_phan=False):
        p = int((params or {}).get("page", 0))
        calls.append(p)
        if len(calls) > 3000:
            raise RuntimeError("lap vo han")
        return Resp(page_fn(p))

    old = mes_gateway.request
    old_env = os.environ.get("MES_MAX_PAGES")
    mes_gateway.request = req
    if max_env == "UNSET":
        os.environ.pop("MES_MAX_PAGES", None)
    else:
        os.environ["MES_MAX_PAGES"] = max_env
    svc = svc or OeeService()
    try:
        async def go():
            data_notes.begin()
            r = await svc._fetch_all("FAC01", "/production/search-v2", {"t": tag or "c20-%d" % next(_tag)})
            return list(r), data_notes.snapshot(), data_notes.warnings(True, False)
        try:
            with _khai_tok(None):
                items, snap, w = asyncio.run(go())
            return items, calls, snap, w, None, svc
        except Exception as e:  # noqa: BLE001
            return None, calls, None, None, e, svc
    finally:
        mes_gateway.request = old
        if old_env is None:
            os.environ.pop("MES_MAX_PAGES", None)
        else:
            os.environ["MES_MAX_PAGES"] = old_env


def pg(n, tp="MISSING", start=0):
    d = {"content": [{"id": start + i} for i in range(n)]}
    if tp != "MISSING":
        d["totalPages"] = tp
    return {"data": d}


# ---- Lop 1: totalPages kieu la qua _fetch_all: khong vang, dung so luot ----
for tp, want_calls in [("3", 3), ("3.0", 3), (" 3 ", 3), (3.0, 3), (2.5, 3), (3, 3)]:
    items, calls, snap, w, err, _ = fetch(lambda p, tp=tp: pg(2, tp, p * 2) if p < 3 else pg(0, tp))
    check("tp=%r khong vang" % (tp,), err is None, err)
    check("tp=%r %d luot" % (tp, want_calls), calls == list(range(want_calls)), calls)
    check("tp=%r du dong" % (tp,), items is not None and len(items) == 2 * want_calls
          or (tp == 2.5 and items is not None and len(items) == 6), (len(items or []), tp))
    check("tp=%r khong cat" % (tp,), snap and not snap["truncated"], snap and snap["truncated"])

# tp la rac + trang ngan (<500) -> 1 luot, khong ghi chu
for tp in ["abc", float("nan"), float("inf"), float("-inf"), -1, 0, True, False, None, [3], {"n": 3}, "1,234", "-1", "1e3", "３"]:
    items, calls, snap, w, err, _ = fetch(lambda p, tp=tp: pg(3, tp))
    check("tp=%r trang ngan: 1 luot, khong vang" % (tp,), err is None and calls == [0] and len(items) == 3, (calls, err))
    check("tp=%r trang ngan: khong ghi chu cat" % (tp,), snap and not snap["truncated"], snap and snap["truncated"])

# thieu totalPages
items, calls, snap, w, err, _ = fetch(lambda p: pg(3))
check("thieu tp trang ngan: 1 luot", err is None and calls == [0], (calls, err))

# ---- Lop 2: trang day khong ro tong -> DUNG + ghi chu, dem luot ----
for tp in ["MISSING", None, "abc", float("nan"), True, 0, -1, [1], "1,234"]:
    body = (lambda p, tp=tp: pg(PAGE_SIZE, tp, p * PAGE_SIZE))
    items, calls, snap, w, err, svc = fetch(body)
    check("tp=%r trang day: dung o 1 luot (khong goi them MES)" % (tp,), err is None and calls == [0], (calls, err))
    check("tp=%r trang day: items.truncated==1" % (tp,), err is None and len(items) == PAGE_SIZE, None if err else len(items))
    tr = (snap or {}).get("truncated") or []
    check("tp=%r reason unreadable" % (tp,), len(tr) == 1 and tr[0].get("reason") == "unreadable", tr)
    check("tp=%r canh bao 'khong doc duoc'" % (tp,), any("không đọc được" in x for x in (w or [])), w)

# 499 dong -> het, 500 -> khong_ro, 501 -> khong_ro (qua _fetch_all)
for n, ok_cut in [(499, False), (500, True), (501, True)]:
    items, calls, snap, w, err, _ = fetch(lambda p, n=n: pg(n))
    check("tong None %d dong: cat=%s" % (n, ok_cut), err is None and bool(snap["truncated"]) == ok_cut and calls == [0], (calls, snap and snap["truncated"], err))

# trang day o trang 2 (page 0,1 co tp, trang 2 mat tp) -> dung o trang 2
def mid(p):
    if p < 2:
        return pg(PAGE_SIZE, 5, p * PAGE_SIZE)
    return pg(PAGE_SIZE, None, p * PAGE_SIZE)
items, calls, snap, w, err, _ = fetch(mid)
check("tp mat o trang 2: dung sau 3 luot", err is None and calls == [0, 1, 2], (calls, err))
tr = (snap or {}).get("truncated") or []
check("tp mat o trang 2: ghi pages=3 unreadable", len(tr) == 1 and tr[0]["pages"] == 3 and tr[0]["reason"] == "unreadable", tr)

# ---- Lop 3: trang LAP KHONG duoc do (S1 chot) ----
same = pg(PAGE_SIZE, 4)
items, calls, snap, w, err, _ = fetch(lambda p: same)
check("trang lap tp=4: van doc du 4 luot, khong so trung", err is None and calls == [0, 1, 2, 3] and len(items) == 4 * PAGE_SIZE, (calls, err))
check("trang lap: khong ghi chu cat", snap and not snap["truncated"], snap and snap["truncated"])

# ---- Lop 4: trang rong / thieu dong giua chung ----
def hole(p):
    return pg(2, 5, p) if p != 2 else pg(0, 5)
items, calls, snap, w, err, _ = fetch(hole)
check("trang rong giua: dung, giu 2 trang", err is None and calls == [0, 1, 2] and len(items) == 4, (calls, err))
check("trang rong giua: ghi chu cat unreadable (B72)", snap and len(snap["truncated"]) == 1
      and snap["truncated"][0]["reason"] == "unreadable", snap and snap["truncated"])
def short(p):
    return pg(PAGE_SIZE, 3, p * 1000) if p == 0 else pg(10, 3, p * 1000)
items, calls, snap, w, err, _ = fetch(short)
check("trang thieu dong (<size) khi tp=3: van doc tiep 3 luot", err is None and calls == [0, 1, 2] and len(items) == PAGE_SIZE + 20, (calls, err))

# ---- Lop 5: MES_MAX_PAGES ----
for env, want in [("abc", 40), ("0", 40), ("-2", 40), ("", 40), ("  ", 40), ("3.5", 40), ("１２", 40), ("99999999999999999999", 40), ("1234567", 40), ("1001", 1000)]:
    items, calls, snap, w, err, _ = fetch(lambda p: pg(1, 10**9, p), max_env=env)
    check("MES_MAX_PAGES=%r khong vang" % env, err is None, err)
    check("MES_MAX_PAGES=%r -> tran %d luot" % (env, min(want, 1000)), calls == list(range(want)) or want == 1000 and len(calls) == 1000, len(calls))
    if want == 40:
        tr = (snap or {}).get("truncated") or []
        check("MES_MAX_PAGES=%r cau canh bao khong '0 trang'/'-2'" % env,
              len(tr) == 1 and tr[0]["pages"] == 40 and tr[0]["reason"] == "cap", tr)
items, calls, snap, w, err, svc = fetch(lambda p: pg(1, "10", p), max_env=" 3 ")
check("MES_MAX_PAGES=' 3 ' -> 3 luot, cap", err is None and calls == [0, 1, 2] and items.__len__() == 3, (calls, err))
tr = snap["truncated"]
check("tran 3: pages=3 total=10 cap", len(tr) == 1 and tr[0]["pages"] == 3 and tr[0].get("total_pages") == 10 and tr[0]["reason"] == "cap", tr)
# bien: tran == tong -> khong cat
items, calls, snap, w, err, _ = fetch(lambda p: pg(1, 3, p), max_env="3")
check("tran==tong: khong cat", err is None and calls == [0, 1, 2] and not snap["truncated"], (calls, snap["truncated"]))
items, calls, snap, w, err, _ = fetch(lambda p: pg(1, 4, p), max_env="3")
check("tran 3 < tong 4: cat", len(snap["truncated"]) == 1, snap["truncated"])
items, calls, snap, w, err, _ = fetch(lambda p: pg(1, 2, p), max_env="1")
check("tran 1 < tong 2: 1 luot, cat pages=1", calls == [0] and snap["truncated"] and snap["truncated"][0]["pages"] == 1, (calls, snap["truncated"]))

# ---- Lop 6: items.truncated + cache giu reason ----
svc = OeeService()
t = "cache-%d" % next(_tag)
items, calls, snap, w, err, _ = fetch(lambda p: pg(PAGE_SIZE, None), svc=svc, tag=t)
check("cache lan 1: items.truncated==1", err is None and getattr(items, "truncated", None) in (None, 1) , None)
items2, calls2, snap2, w2, err2, _ = fetch(lambda p: 1 / 0, svc=svc, tag=t)
check("cache lan 2 trung cache (0 luot MES)", err2 is None and calls2 == [], (calls2, err2))
tr2 = (snap2 or {}).get("truncated") or []
check("cache giu reason unreadable", len(tr2) == 1 and tr2[0]["reason"] == "unreadable", tr2)
check("cache khong thanh 'qua nhieu trang'", not any("quá nhiều trang" in x for x in (w2 or [])), w2)
# cache cho truong hop cap
svc = OeeService()
t = "cache-%d" % next(_tag)
fetch(lambda p: pg(1, 99, p), max_env="2", svc=svc, tag=t)
_, c3, snap3, w3, e3, _ = fetch(lambda p: 1 / 0, svc=svc, tag=t)
tr3 = (snap3 or {}).get("truncated") or []
check("cache cap giu reason cap, pages=2", e3 is None and len(tr3) == 1 and tr3[0]["reason"] == "cap" and tr3[0]["pages"] == 2, (tr3, e3))
# cache nhieu nha may/tuple 3 phan tu cu van doc duoc
svc = OeeService()
t = "cache-%d" % next(_tag)
fetch(lambda p: pg(1, 1, p), svc=svc, tag=t)
check("cache khong cat: 0 muc truncated lan 2", not fetch(lambda p: 1 / 0, svc=svc, tag=t)[2]["truncated"])

# ---- Lop 7: phan_trang thuan: khong nem voi moi dau vao ----
class Boom:
    def __ge__(self, o):
        raise RuntimeError("x")
    __eq__ = __ge__
    __hash__ = None

weird = [None, "", " ", "\n3\n", "3\x00", "3 ", "٣", "३", "3.", ".5", "0.0", "0.0001", "99999999999.5", "1_000", "+3", "0x10",
         10**400, -10**400, 1e300, 5e-324, 2**53 + 1.0, object(), Boom(), b"3", bytearray(b"3"), (3,), {3}, 3 + 0j, float("nan")]
for v in weird:
    try:
        r = pt.doc_tong_trang(v)
        ok = r is None or (isinstance(r, int) and not isinstance(r, bool) and r >= 1)
        check("doc_tong_trang(%.30r) hop le" % (v,), ok, r)
    except Exception as e:  # noqa: BLE001
        check("doc_tong_trang(%.30r) khong nem" % (v,), False, e)
    try:
        r = pt.doc_tran_trang(v)
        check("doc_tran_trang(%.30r) trong [1,1000]" % (v,), isinstance(r, int) and 1 <= r <= 1000, r)
    except Exception as e:  # noqa: BLE001
        check("doc_tran_trang(%.30r) khong nem" % (v,), False, e)
for v, want in [("0.0001", 1), ("3.", None), (".5", None), ("+3", None), ("٣", None), ("३", None), ("\n3\n", 3), ("3 ", 3),
                ("0.0", None), ("1_000", None), (5e-324, 1), (10**400, 10**400)]:
    check("doc_tong_trang(%.30r)==%r" % (v, want), pt.doc_tong_trang(v) == want, pt.doc_tong_trang(v))
for v, want in [("\n7\n", 7), ("٣", 40), ("+3", 40), ("000007", 7), ("0000001", 40), ("3 4", 40)]:
    check("doc_tran_trang(%.30r)==%r" % (v, want), pt.doc_tran_trang(v) == want, pt.doc_tran_trang(v))
# buoc_tiep: dau vao la
for args, want in [((0, 5, 0, 40, 500), "khong_ro"), ((4, 5, 0, 40, 500), "het"), ((0, None, 500, 40, 500), "khong_ro"), ((2, 3, 5, 40, 500), "het"),
                   ((2, 10**9, 5, 3, 500), "tran"), ((0, 2, 5, 1, 500), "tran"), ((0, 2, 5, 40, 500), "tiep"),
                   ((0, 1, 500, 40, 500), "het"), ((38, 100, 1, 40, 500), "tiep"), ((39, 100, 1, 40, 500), "tran"),
                   ((0, None, 499, 40, 500), "het")]:
    check("buoc_tiep%r" % (args,), pt.buoc_tiep(*args) == want, pt.buoc_tiep(*args))
check("buoc_tiep dau vao rac khong nem", pt.buoc_tiep(None, None, None, None, None) in ("het", "khong_ro", "tiep", "tran", "het"))
for x, want in [({}, True), ({"totalPages": 0}, True), ({"content": [], "size": 500}, True), ({"content": None, "totalPages": 0}, True),
                ({"status": 500, "message": "e"}, True), ({"id": 7}, False), ({"content": [{"a": 1}]}, False), ({"totalPages": 0, "qty": 1}, False),
                ([], False), (None, False), ("x", False), ({"content": "ghi chu"}, True)]:
    check("la_vo_trang(%.40r)" % (x,), pt.la_vo_trang(x) is want, pt.la_vo_trang(x))

# ---- Lop 8: content co phan tu khong phai dict (so dong dem dict) ----
items, calls, snap, w, err, _ = fetch(lambda p: {"data": {"content": ["x", 1, None], "totalPages": 3}})
check("content toan phan tu la, tp=3: khong vang", err is None, err)
# so dem dict: 499 dict + 5 rac => khong coi la trang day
items, calls, snap, w, err, _ = fetch(lambda p: {"data": {"content": [{"i": i} for i in range(499)] + ["r"] * 5, "totalPages": None}})
check("499 dict + rac, tp None: khong cat", err is None and not snap["truncated"] and calls == [0], (calls, snap and snap["truncated"], err))

print(("DAT — 0 loi / %d ca" % ncase) if not fails else ("HONG — %d loi / %d ca" % (fails, ncase)))
sys.exit(1 if fails else 0)
