# -*- coding: utf-8 -*-
"""C20 - test phan_trang + noi vao OeeService._fetch_all (offline, 0 luot MES/Groq)."""
import asyncio
import io
import math
import os
import random
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, mes_gateway, phan_trang
from app.adapters.oee_service import PAGE_SIZE, OeeService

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

TRAN_CASES = [
    (None, 40), ("", 40), ("  ", 40), ("abc", 40), ("0", 40), ("-2", 40),
    ("3.5", 40), ("1e2", 40), ("12full", 40), (True, 40), (False, 40),
    (40, 40), ("1", 1), (" 3 ", 3), ("40", 40), ("1000", 1000),
    ("1001", 1000), ("999999", 1000), ("1234567", 40), ("007", 7),
    ("000001", 1), (" 1000 ", 1000), ("000000", 40), ("123456", 1000),
    ("9999999", 40), ("3,5", 40), ("+3", 40), (" 3.0 ", 40), (3.0, 40),
    ([3], 40), ({"n": 3}, 40), ("0x10", 40), ("1_0", 40),
]
for raw, want in TRAN_CASES:
    got = phan_trang.doc_tran_trang(raw)
    check("tran %r -> %r" % (raw, want), got == want, got)
# fullwidth / arabic-indic (dang escape de tranh loi encoding heredoc)
for raw, want in [("\uFF11\uFF12", 40), ("\u0661\u0662", 40), (" \uFF11\uFF12 ", 40)]:
    got = phan_trang.doc_tran_trang(raw)
    check("tran %r -> %r" % (raw, want), got == want, got)

TONG_CASES = [
    (3, 3), ("3", 3), (" 3 ", 3), ("3.0", 3), (3.0, 3), (2.5, 3), ("2.5", 3),
    (10**9, 10**9), (10**400, 10**400),
    (0, None), (-1, None), ("-1", None), ("0", None),
    (True, None), (False, None),
    (float("nan"), None), (float("inf"), None), (float("-inf"), None),
    ("nan", None), ("inf", None), ("-inf", None), ("Infinity", None),
    ("1,234", None), ("1.234.5", None), ("", None), ("abc", None),
    ("1e3", None), ([3], None), ({"n": 3}, None), (None, None),
    ("  ", None), ("-0", None), ("0.0", None), ("0.5", 1), (0.5, 1),
    (2.0, 2), ("2.00", 2), (1, 1), ("1", 1), ("0003", 3), ("0003.0", 3),
    ("2.1", 3), (2.1, 3), ("10.0", 10), ("999999999", 999999999),
    ("999999999.4", 1000000000), ("1000000000", None),
    ("9999999999", None), ((1, 2), None),
    (b"3", None), ("3 trang", None), ("+3", None), (" 3.5 ", 4), ("007", 7),
    (" 007.0 ", 7), ("1_000", None),
]
for v, want in TONG_CASES:
    got = phan_trang.doc_tong_trang(v)
    check("tong %r -> %r" % (v, want), got == want, got)
for v, want in [("\uFF13", None), ("\u0661\u0662", None), ("\uFF11\uFF12", None)]:
    got = phan_trang.doc_tong_trang(v)
    check("tong %r -> %r" % (v, want), got == want, got)
for v in [object(), float("nan"), "abc", None, [1], {"a": 1}, True, 10**500]:
    try:
        phan_trang.doc_tong_trang(v)
    except Exception as e:
        check("tong %r khong nem" % (type(v).__name__,), False, repr(e))
BUOC_CASES = [
    (0, 5, 0, 40, 500, "khong_ro"),  # B72: trang rong nhung con trang sau
    (4, 5, 0, 40, 500, "het"),
    (0, None, 499, 40, 500, "het"),
    (0, None, 500, 40, 500, "khong_ro"),
    (0, None, 501, 40, 500, "khong_ro"),
    (2, 3, 10, 40, 500, "het"),
    (2, 10**9, 10, 3, 500, "tran"),
    (0, 2, 10, 1, 500, "tran"),
    (0, 3, 10, 40, 500, "tiep"),
    (0, 1, 10, 40, 500, "het"),
    (5, 6, 3, 40, 500, "het"),
    (0, None, 1, 40, 500, "het"),
    (0, None, 0, 40, 500, "het"),
    (39, 100, 5, 40, 500, "tran"),
    (38, 100, 5, 40, 500, "tiep"),
    (99, 100, 5, 1000, 500, "het"),
    (0, 100, 5, 1000, 500, "tiep"),
    (0, 100, 0, 1, 500, "khong_ro"),
    (1, 2, 500, 40, 500, "het"),
    (0, 2, 500, 40, 500, "tiep"),
    (2, 3, 500, 2, 500, "het"),
]
for pg, tong, so, tran, ks, want in BUOC_CASES:
    got = phan_trang.buoc_tiep(pg, tong, so, tran, ks)
    check("buoc p%d t%s n%d tr%d -> %s" % (pg, tong, so, tran, want), got == want, got)

VO_CASES = [
    ({}, True), ({"totalPages": 0}, True),
    ({"content": None, "totalPages": 0}, True),
    ({"content": [], "size": 500}, True),
    ({"status": 500, "message": "err"}, True),
    ({"id": 7, "qty": 5}, False), ({"content": [{"a": 1}]}, False),
    ({"totalPages": 0, "qty": 1}, False),
    ([], False), (None, False), ("x", False),
    ({"content": [1]}, False), ({"content": "abc"}, True),
    ({"content": [{"a": 1}], "totalPages": 1}, False),
    ({"unknown": 1}, False), ({"content": [], "unknown": 1}, False),
    ({"first": True, "last": False, "empty": True}, True),
    ({"pageable": {}, "sort": []}, True), ({"path": "/x", "timestamp": 1}, True),
    ({"error": "e", "statusCode": 1}, True),
]
for x, want in VO_CASES:
    check("vo %r -> %r" % (x, want), phan_trang.la_vo_trang(x) == want, phan_trang.la_vo_trang(x))
check("TRAN_MAC_DINH=40", phan_trang.TRAN_MAC_DINH == 40, phan_trang.TRAN_MAC_DINH)
check("TRAN_TOI_DA=1000", phan_trang.TRAN_TOI_DA == 1000, phan_trang.TRAN_TOI_DA)
check("KHOA_VO frozenset", isinstance(phan_trang.KHOA_VO, frozenset))
class Resp:
    status_code = 200
    text = ""
    def __init__(self, b):
        self._b = b
    def json(self):
        return self._b
    def raise_for_status(self):
        pass

def page(content, tp):
    return {"data": {"content": content, "totalPages": tp}}

def fetch(pages, tag, env=None, path="/production/search-v2"):
    calls = []
    async def req(method, url, *, params=None, json_body=None, headers=None, timeout=60, verify=True, retries=3, cacheable=True, nhi_phan=False):
        p = int((params or {}).get("page", 0))
        calls.append(p)
        return Resp(pages[p] if p < len(pages) else pages[-1])
    old = mes_gateway.request
    saved = {k: os.environ.get(k) for k in (env or {})}
    os.environ.update(env or {})
    mes_gateway.request = req
    try:
        async def go():
            data_notes.begin()
            svc = OeeService()
            r = await svc._fetch_all("FAC01", path, {"t": tag})
            return r, svc, data_notes.snapshot(), data_notes.warnings(True, False)
        try:
            with _khai_tok(None):
                r, svc, snap, w0 = asyncio.run(go())
            return list(r), calls, None, getattr(r, "truncated", None), snap, svc, w0
        except Exception as e:
            return None, calls, e, None, None, None, None
    finally:
        mes_gateway.request = old
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

items, calls, err, trunc, snap, _s, _w = fetch(
    [page([{"a": 1}], "3"), page([{"a": 2}], "3"), page([{"a": 3}], "3")], "str3")
check("tp 3str -> 3 luot du dong", err is None and calls == [0, 1, 2]
      and items == [{"a": 1}, {"a": 2}, {"a": 3}], (items, calls, err))
check("tp 3str -> khong cat", trunc == 0 and snap["truncated"] == [], (trunc, snap))
items, calls, err, trunc, snap, _s, _w = fetch([page([{"a": 1}] * 3, "abc")], "abc3")
check("tp abc -> 1 luot", err is None and calls == [0] and items == [{"a": 1}] * 3,
      (items, calls, err))
check("tp abc -> khong ghi chu", trunc == 0 and snap["truncated"] == [], (trunc, snap))
items, calls, err, trunc, snap, _s, _w = fetch([page([{"a": 1}] * 500, None)], "none500")
check("tp None 500d -> 1 luot cat 1", err is None and calls == [0]
      and trunc == 1 and len(items) == 500, (calls, trunc, err))
check("tp None -> reason unreadable",
      snap["truncated"] and snap["truncated"][0]["reason"] == data_notes.REASON_UNREADABLE,
      snap["truncated"])
w = _w
check("tp None -> warning khong doc duoc", any("không đọc được" in x for x in w), w)
async def _cache_twice():
    bodies = [page([{"a": 1}] * 500, None)]
    n = {"c": 0}
    async def req(method, url, *, params=None, json_body=None, headers=None, timeout=60, verify=True, retries=3, cacheable=True, nhi_phan=False):
        n["c"] += 1
        return Resp(bodies[0])
    old = mes_gateway.request
    mes_gateway.request = req
    try:
        data_notes.begin()
        svc = OeeService()
        await svc._fetch_all("FAC01", "/production/search-v2", {"t": "cache-reason"})
        data_notes.begin()
        await svc._fetch_all("FAC01", "/production/search-v2", {"t": "cache-reason"})
        return data_notes.snapshot(), n["c"]
    finally:
        mes_gateway.request = old
with _khai_tok(None):
    snap2, ncalls = asyncio.run(_cache_twice())
check("cache giu unreadable",
      snap2["truncated"] and snap2["truncated"][0]["reason"] == data_notes.REASON_UNREADABLE
      and ncalls == 1, (snap2["truncated"], ncalls))
check("cache unreadable khong qua-nhieu-trang",
      not any("quá nhiều trang" in x for x in data_notes.warnings(True, False)),
      data_notes.warnings(True, False))
items, calls, err, trunc, snap, _s, _w = fetch([page([{"a": 1}], 10**9)], "cap-abc",
                                           env={"MES_MAX_PAGES": "abc"})
check("MES_MAX_PAGES abc -> 40 luot", err is None and calls == list(range(40))
      and trunc == 40, (len(calls), trunc, err))
items, calls, err, trunc, snap, _s, _w = fetch([page([{"a": 1}], 10**9)], "cap3",
                                           env={"MES_MAX_PAGES": "3"})
check("cap3 -> 3 luot cat 3", err is None and calls == [0, 1, 2] and trunc == 3,
      (calls, trunc, err))
check("cap3 -> reason cap",
      snap["truncated"] and snap["truncated"][0]["reason"] == data_notes.REASON_CAP,
      snap["truncated"])
items, calls, err, trunc, snap, _s, _w = fetch(
    [page([{"a": 1}], "2"), page([{"a": 2}], "2")], "serial2")
check("serial tp 2str -> 2 luot", err is None and calls == [0, 1]
      and items == [{"a": 1}, {"a": 2}], (items, calls, err))
items, calls, err, _t, _s2, _sv, _w = fetch([page([{"a": 1}], " 3 "),
    page([{"a": 9}], " 3 "), page([{"a": 8}], " 3 ")], "sp3")
check("tp space-3 khong vang", err is None and calls == [0, 1, 2], (calls, err))
items, calls, err, _t, _s2, _sv, _w = fetch([page([{"a": 1}], "3.0"),
    page([{"a": 9}], "3.0"), page([{"a": 8}], "3.0")], "f3")
check("tp 3.0 khong vang", err is None and calls == [0, 1, 2], (calls, err))
# bool True + trang 500 dong -> tong khong biet -> khong_ro (cat 1, unreadable)
items, calls, err, trunc, snap, _s, _w = fetch([page([{"a": 1}] * 500, True)], "bool500")
check("tp True 500d -> khong_ro cat 1", err is None and calls == [0]
      and trunc == 1 and len(items) == 500, (calls, trunc, err))
check("tp True -> reason unreadable",
      snap["truncated"] and snap["truncated"][0]["reason"] == data_notes.REASON_UNREADABLE,
      snap["truncated"])
def _buoc_cu(pg, tp_raw, content, max_pages):
    tp = tp_raw or 1
    if pg + 1 >= tp or not content:
        return "het"
    if pg + 1 >= max_pages:
        return "tran"
    return "tiep"

rng = random.Random(20261020)
for i in range(2000):
    tp_raw = rng.randint(1, 60)
    max_raw = str(rng.randint(1, 60))
    n_thuc = rng.randint(1, 60)
    lens = [rng.randint(1, 499) for _ in range(n_thuc)]
    max_pages = phan_trang.doc_tran_trang(max_raw)
    pages_cu, n_cu, trunc_cu = [], 0, 0
    pg = 0
    while True:
        if pg >= n_thuc:
            break
        ln = lens[pg]
        pages_cu.append(pg)
        n_cu += ln
        b = _buoc_cu(pg, tp_raw, [1] * ln, int(max_raw))
        if b == "het":
            break
        if b == "tran":
            trunc_cu = int(max_raw)
            break
        pg += 1
    pages_moi, n_moi, trunc_moi = [], 0, 0
    pg = 0
    while True:
        if pg >= n_thuc:
            break
        ln = lens[pg]
        pages_moi.append(pg)
        n_moi += ln
        tp = phan_trang.doc_tong_trang(tp_raw)
        b = phan_trang.buoc_tiep(pg, tp, ln, max_pages, PAGE_SIZE)
        if b == "het":
            break
        if b == "tran":
            trunc_moi = max_pages
            break
        if b == "khong_ro":
            trunc_moi = pg + 1
            break
        pg += 1
    ok = (pages_cu == pages_moi and n_cu == n_moi and trunc_cu == trunc_moi)
    check("tuong-duong #%d" % i, ok,
          (tp_raw, max_raw, n_thuc, pages_cu, pages_moi, trunc_cu, trunc_moi) if not ok else None)

print("DAT — 0 loi / %d ca" % ncase if not fails else "HONG — %d loi / %d ca" % (fails, ncase))
sys.exit(1 if fails else 0)
