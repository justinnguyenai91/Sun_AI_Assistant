# -*- coding: utf-8 -*-
"""B08e1 vong 2 — ca pha _fetch_all cua tester (0 luot MES / Groq). Chay: python tests/test_oee_b08e1_pha2.py (tu Backend)."""
import asyncio
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes, mes_gateway  # noqa: E402
from app.adapters.oee_service import OeeService  # noqa: E402

fails = 0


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
    global fails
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


def fetch(pages, tag):
    """pages: list body theo so trang; tra (items, so_lan_goi, loi)."""
    calls = []

    async def req(method, url, *, params=None, json_body=None, headers=None, timeout=60, verify=True, retries=3, cacheable=True, nhi_phan=False):
        p = int((params or {}).get("page", 0))
        calls.append(p)
        return Resp(pages[p] if p < len(pages) else {"data": {"content": [], "totalPages": len(pages)}})

    old = mes_gateway.request
    mes_gateway.request = req
    try:
        async def go():
            data_notes.begin()
            return await OeeService()._fetch_all("FAC01", "/production/search-v2", {"t": tag})
        try:
            with _khai_tok(None):
                return list(asyncio.run(go())), calls, None
        except Exception as e:  # noqa: BLE001
            return None, calls, e
    finally:
        mes_gateway.request = old


def page(content, tp):
    return {"data": {"content": content, "totalPages": tp}}


# 1. content la chuoi rong / chuoi / dict / so -> 0 dong, khong lap tung ky tu
for i, c in enumerate(["", "abc", {"a": 1}, 0, 5, True]):
    items, calls, err = fetch([page(c, 1)], "c-%d" % i)
    check("content=%r -> 0 dong" % (c,), err is None and items == [], (items, err))
    check("content=%r -> 1 lan goi" % (c,), calls == [0], calls)

# 2. content = [] voi totalPages 3 -> 0 dong, dung ngay (khong goi trang 1, 2)
items, calls, err = fetch([page([], 3), page([{"a": 2}], 3), page([{"a": 3}], 3)], "empty-tp3")
check("content [] tp3 -> 0 dong", err is None and items == [], (items, err))
check("content [] tp3 -> 1 lan goi", calls == [0], calls)

# 3. Nhieu trang, trang cuoi content null -> giu cac trang truoc, khong vang
items, calls, err = fetch([page([{"a": 1}], 3), page([{"a": 2}], 3), page(None, 3)], "last-null")
check("trang cuoi null -> giu 2 dong", err is None and items == [{"a": 1}, {"a": 2}], (items, err))
check("trang cuoi null -> 3 lan goi", calls == [0, 1, 2], calls)

# 3b. Trang cuoi la data null / data list rong / body la
for i, last in enumerate([{"data": None}, {"data": []}, {"status": 500, "message": "x"}, {"data": {}}]):
    items, calls, err = fetch([page([{"a": 1}], 2), last], "last-%d" % i)
    want = [{"a": 1}]
    check("trang cuoi %r -> %r" % (last, want), err is None and items == want, (items, err))

# 3c. Trang giua content null -> dung, giu trang 0 (khong vang, khong lap vo han)
items, calls, err = fetch([page([{"a": 1}], 3), page(None, 3), page([{"a": 3}], 3)], "mid-null")
check("trang giua null -> giu trang 0", err is None and items == [{"a": 1}], (items, err))

# 3d. Phan trang day du 3 trang
items, calls, err = fetch([page([{"a": 1}], 3), page([{"a": 2}], 3), page([{"a": 3}], 3)], "full3")
check("3 trang day du", err is None and items == [{"a": 1}, {"a": 2}, {"a": 3}] and calls == [0, 1, 2], (items, calls, err))

# 3e. totalPages am / 0 / None -> 1 trang
for i, tp in enumerate([-1, 0, None]):
    items, calls, err = fetch([page([{"a": 1}], tp), page([{"a": 2}], tp)], "tp-%d" % i)
    check("totalPages=%r -> 1 trang" % (tp,), err is None and items == [{"a": 1}] and calls == [0], (items, calls, err))

# 4. data la dict khong co content dang list -> 0 dong (vong 3: bo han nhanh ban ghi don, 7 endpoint OEE
# khong endpoint nao tra ban ghi don trong data; khong phan biet duoc voi vo trang)
items, calls, err = fetch([{"data": {"id": 7, "lossTime": 60}}], "single")
check("dict khong content -> 0 dong", err is None and items == [], (items, err))

# 4b. Body cap 1 khong co data nhung co content null -> 0 dong
items, calls, err = fetch([{"content": None, "totalPages": 0}], "top-null")
check("content null cap 1 -> 0 dong", err is None and items == [], (items, err))

# 4d. Vo trang KHONG co khoa content ({}, chi khoa phan trang) khong phai ban ghi -> 0 dong
# (vong 2: dang append thanh 1 ban ghi rong -> luot quet OP 0% gia, giong loi vong 1)
for i, d in enumerate([{}, {"totalPages": 0}, {"totalElements": 0, "totalPages": 0, "number": 0, "size": 1000}]):
    items, calls, err = fetch([{"data": d}], "shell-%d" % i)
    check("vo trang khong content %r -> 0 dong" % (d,), err is None and items == [], (items, err))

# 4c. Ban ghi don co truong that ten "content" (chuoi) -> hien bi bo (ghi nhan; 7 endpoint OEE deu tra trang/list)
items, calls, err = fetch([{"data": {"id": 9, "content": "ghi chu"}}], "single-content")
check("1 ban ghi co truong content: khong vang", err is None, err)

print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
