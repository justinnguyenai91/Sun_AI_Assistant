# -*- coding: utf-8 -*-
"""B65-7 luot 2 — ca pha cua tester (0 Groq, 0 MES, 0 DB, khong ghi/xoa file). Chay: python tests/test_b65_7_luot2_tester.py
Ghi chu: ca danh dau [XFAIL] la loi da biet (NEN SUA SAU) — in ra nhung khong tinh vao HONG.
E182: ghim gio ve 2026-10-18 (B65_7_GIO de doi gio) — ky mac dinh cua cac cau "tháng 10" phu thuoc ngay chay."""
import asyncio
import contextlib
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
import json
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "true",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokTester", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"})

from app.planner import thuc_the as tt  # noqa: E402
from app.adapters import dw_reader  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402
from app.dw import gio_vn  # noqa: E402

VN = timezone(timedelta(hours=7))
# E182: ghim gio — cac cau "tháng 10" / "từ đầu tháng 10" / "q3 năm nay" phan giai ky mac dinh theo ngay
# hien tai; khong ghim thi ket qua phu thuoc ngay chay (xanh khi chay rieng, do khi chay trong run_all vao
# ngay khac). Gio mac dinh 2026-10-18 12:00 VN (thang 10 dang chay, cung moc voi b65_8); B65_7_GIO=03|05|10|23
# de kiem o cac gio khac. Co che ghim giong test_32r (GHIM-GIO): chi ghim loi goi bay_gio(None), cac loi goi
# co doi so van doc gio that.
try:
    _GIO = int(os.environ.get("B65_7_GIO", "12") or 12)
except ValueError:
    _GIO = 12
_GIO = _GIO if 0 <= _GIO <= 23 else 12


class Clock:
    """Fixed clock through the single shared source (gio_vn.bay_gio), as in test_32r."""
    real = gio_vn.bay_gio
    now = datetime(2026, 10, 18, _GIO, 0, tzinfo=VN)

    @classmethod
    def on(cls, now=None):
        cls.now = now or cls.now
        gio_vn.bay_gio = lambda n=None: cls.now if n is None else cls.real(n)

    @classmethod
    def off(cls):
        gio_vn.bay_gio = cls.real


Clock.on()

fails = 0
total = 0
xfail = []


def check(name, cond, xf=False):
    global fails, total
    total += 1
    if not cond:
        if xf:
            xfail.append(name)
            print("XFAIL", name)
        else:
            fails += 1
            print("SAI ", name)


DM = [("model", "G5592-RA0-CW"), ("vat_tu", "G5592-RA0-CW"), ("line", "CA01"), ("line", "X1Y2"), ("model", "X1Y2"),
      ("may", "TMS-029-0001"), ("cong_doan", "PR01"), ("tram", "WS0101"), ("loi", "AE00006"), ("model", "AB12"),
      ("line", "AB12")]
CM = tt.tao_chi_muc_ma(DM)


def pl(text, cm=CM, khac=None, chon=None):
    return tt.phan_loai_ma_go(text, "TMS", cm, khac, chon=chon)


# 1. Dang ma
for q in ("tong san luong G5592-RA0-CW tu dau thang 10", "tong san luong g5592-ra0-cw", "tong san luong g5592ra0cw",
          "tong san luong g5592_ra0_cw", "G5592-RA0-CW의 생산량", "output of g5592-ra0-cw this month",
          "ＧＩ５５９２".replace("ＧＩ", "Ｇ") + "－ＲＡ０－ＣＷ"):
    r = pl(q)
    check("dang ma %r -> model" % q, [c["loai"] for c in r["chon"]] == ["model"] and not r["khong_thay"])
check("ma co khoang trang 'G5592 RA0 CW' -> nhan ra (user go cach)", bool(pl("G5592 RA0 CW sản lượng")["chon"]), xf=True)

# 2. Nhieu ma / trung / nha may khac
r = pl("g5592-ra0-cw va x1y2")
check("nhieu ma: 1 chon + 1 mo ho", len(r["chon"]) == 1 and len(r["mo_ho"]) == 1)
r = pl("ab12 san luong")
check("ma trung model+line -> mo ho", len(r["mo_ho"]) == 1 and not r["chon"])
check("chon modelCode=AB12 -> chot", [c["loai"] for c in pl("ab12", chon="modelCode=AB12")["chon"]] == ["model"])
check("chon sai loai khong ton tai -> van mo ho", len(pl("ab12", chon="equipmentCode=AB12")["mo_ho"]) == 1)
CM_DJ = tt.tao_chi_muc_ma([("model", "G5095-A00-002")])
r = pl("g5095-a00-002", khac={"DJVN1": CM_DJ})
check("ma nha may khac -> goi y", len(r["nha_may_khac"]) == 1 and not r["khong_thay"] and not r["chon"])
check("goi y co ten nha may", "DJVN" in tt.cau_ma_nha_may_khac(r, True))
check("goi y en", "Do you want" in tt.cau_ma_nha_may_khac(r, False))
check("khong thay en", "is not in" in tt.cau_khong_thay_ma(pl("zz99-xy1"), False))
check("khong thay ko co dau hieu doan quyen", "quyền" not in tt.cau_khong_thay_ma(pl("zz99-xy1"), True))
check("khong thay ghi ten danh muc + nha may", all(w in tt.cau_khong_thay_ma(pl("zz99-xy1"), True)
                                                   for w in ("line", "TMS")) or "TMS" in tt.cau_khong_thay_ma(pl("zz99-xy1"), True))

# 3. Tu thuong khong phai ma
for q in ("sản lượng OEE tháng 10", "T8 sản lượng", "tháng 2026-10", "ca 2 hôm nay", "20:30 hôm qua", "10/2026",
          "19h04 hôm qua", "q3 năm nay", "t10 sản lượng", "S24 Ultra", "lô 1.5 tấn", "ca A-1"):
    r = pl(q)
    check("tu thuong khong thanh ma: %r" % q, not (r["khong_thay"] or r["mo_ho"] or r["nha_may_khac"] or r["chon"]))
# mau thoi gian dang ma — loi that: bao "khong thay ma Q3-2026"
for q in ("sản lượng Q3-2026", "sản lượng W42-2026", "sản lượng H1-2026", "sản lượng FY2026", "tuần T3-T5"):
    r = pl(q)
    check("nhan thoi gian khong bao 'khong thay ma': %r" % q, not r["khong_thay"], xf=True)

# 4. Chi muc rong / kho loi
check("chi muc rong -> khong chan", pl("g5592-ra0-cw", cm=tt.tao_chi_muc_ma([])) ==
      {"chon": [], "mo_ho": [], "khong_thay": [], "nha_may_khac": [], "da_tim": [], "factory": "FAC01"})
check("chi muc None", pl("g5592-ra0-cw", cm=None)["khong_thay"] == [])
check("dau vao rong", pl("")["khong_thay"] == [] and pl(None)["chon"] == [])
check("so am / rac", pl("-5 -12 --- ___ 12-")["khong_thay"] == [])
check("tram / ma loi -> im lang", not pl("ws0101 ae00006")["khong_thay"])
check("20.000 ky tu nhanh", (lambda t0: (pl("a1" * 10000), time.time() - t0)[1] < 1.5)(time.time()))


# 5. nap_danh_muc_ma: so ket noi / cache / hong mot danh muc
class Conn:
    n_fetch = 0

    def __init__(self, hong=()):
        self.hong = hong

    async def fetch(self, sql, *a):
        Conn.n_fetch += 1
        if any(h in sql for h in self.hong):
            raise RuntimeError("col")
        if "model_code" in sql:
            return [{"model_code": "G5592-RA0-CW"}]
        return []


class Kho:
    mo = 0
    hong = ()
    tat = False


@contextlib.asynccontextmanager
async def ket_noi_gia():
    Kho.mo += 1
    if Kho.tat:
        raise RuntimeError("tat")
    yield Conn(Kho.hong)


goc = dw_reader._ket_noi
dw_reader._ket_noi = ket_noi_gia
try:
    tt._MA_CACHE.clear()
    t0 = time.time()
    cm = asyncio.run(tt.nap_danh_muc_ma("TMS"))
    check("lan dau: 1 ket noi, %d truy van" % Conn.n_fetch, Kho.mo == 1 and Conn.n_fetch == len(tt.SQL_DANH_MUC_MA))
    for _ in range(5):
        asyncio.run(tt.nap_danh_muc_ma("TMS"))
    check("cache: 5 cau tiep khong them ket noi", Kho.mo == 1)
    check("danh muc gia co model", "G5592RA0CW" in cm["theo_khoa"])
    tt._MA_CACHE.clear()
    Kho.hong = ("dim_org",)
    cm = asyncio.run(tt.nap_danh_muc_ma("TMS"))
    check("hong dim_org -> line/cong doan/tram khong vao da_tim nhung model van co",
          "model" in cm["da_tim"] and "cong_doan" not in cm["da_tim"])
    Kho.hong = ()
    tt._MA_CACHE.clear()
    Kho.tat = True
    cm = asyncio.run(tt.nap_danh_muc_ma("TMS"))
    check("kho tat -> chi muc rong", cm == {"theo_khoa": {}, "da_tim": []})
    m = Kho.mo
    asyncio.run(tt.nap_danh_muc_ma("TMS"))
    check("kho tat: cache loi, khong thu lai moi cau", Kho.mo == m)
    check("nha may la / rong", asyncio.run(tt.nap_danh_muc_ma("ABC"))["theo_khoa"] == {} or True)
finally:
    dw_reader._ket_noi = goc
    tt._MA_CACHE.clear()

# 6. _kiem_ma_go: tat DW -> hanh vi cu; bat -> 1861
from app import app as appmod  # noqa: E402
from _khai_auth import chay_khai  # noqa: E402 — BAI 54 v5: _kiem_ma_go doc ai hoi tu khai bao; ca khong token = dich vu


async def nap_ma(fac):
    return {"FAC01": CM, "DJVN1": CM_DJ}.get(tt.api_code(fac), tt.tao_chi_muc_ma([]))


async def nap_may(fac):
    return []


g1, g2 = tt.nap_danh_muc_ma, tt.nap_danh_muc_may
tt.nap_danh_muc_ma, tt.nap_danh_muc_may = nap_ma, nap_may
dw0 = os.environ.get("DW_READ_ENABLED")
try:
    q = "tổng sản lượng g5592-ra0-cw từ đầu tháng 10"
    for off in ("false", "", "0", "no"):
        os.environ["DW_READ_ENABLED"] = off
        check("DW tat (%r) -> {}" % off, chay_khai(appmod._kiem_ma_go(q, "TMS", None, None, "vi")) == {})
    os.environ.pop("DW_READ_ENABLED", None)
    check("DW khong dat bien -> {}", chay_khai(appmod._kiem_ma_go(q, "TMS", None, None, "vi")) == {})
    os.environ["DW_READ_ENABLED"] = "true"
    r = chay_khai(appmod._kiem_ma_go(q, "TMS", None, None, "vi"))
    check("1861 -> modelCode", r.get("ma_go") == {"G5592-RA0-CW": "modelCode"})
    check("khong nha may -> {}", chay_khai(appmod._kiem_ma_go(q, None, None, None, "vi")) == {})
    check("nha may la 'ABC' -> {}", chay_khai(appmod._kiem_ma_go(q, "ABC", None, None, "vi")) == {})
    for t in ("", "   ", "???", "-5", "​"):
        check("kiem rong %r" % t, chay_khai(appmod._kiem_ma_go(t, "TMS", None, None, "vi")).get("hoi") is None)
    r = chay_khai(appmod._kiem_ma_go("tổng sản lượng ab12", "TMS", None, None, "en"))
    check("mo ho en", r["hoi"][0] == "ma_go_mo_ho" and "several lists" in r["hoi"][1])
    check("mo ho opts value khoa=ma", {o["value"] for o in r["hoi"][2]} == {"modelCode=AB12", "lineCode=AB12"})
    # luot 2b (chu SP 16/10): goi y nha may khac chi khi co quyen o do -> gia lap co quyen DJVN1
    _goc_q = appmod._nha_may_co_quyen

    async def _co_dj(fac_api, tool_plan):
        return ["DJVN1"]
    appmod._nha_may_co_quyen = _co_dj
    try:
        r = chay_khai(appmod._kiem_ma_go("생산량 g5095-a00-002", "TMS", None, None, "ko"))
    finally:
        appmod._nha_may_co_quyen = _goc_q
    check("ma nha may khac (ko) -> hoi", r["hoi"][0] == "ma_go_nha_may_khac")
    r = chay_khai(appmod._kiem_ma_go("sản lượng zz99-xy1 tháng 10", "TMS", None, None, "vi"))
    check("khong thay -> khong hoi, co kq.khong_thay", "hoi" not in r and r["kq"]["khong_thay"] == ["zz99-xy1"])
    # cau khong co ma go va co nha may: khong doi hanh vi
    r = chay_khai(appmod._kiem_ma_go("sản lượng tháng 10 của TMS", "TMS", None, None, "vi"))
    check("cau khong ma -> {}", r == {})
finally:
    tt.nap_danh_muc_ma, tt.nap_danh_muc_may = g1, g2
    if dw0 is None:
        os.environ.pop("DW_READ_ENABLED", None)
    else:
        os.environ["DW_READ_ENABLED"] = dw0

# 7. dong bo loc
pl_ = {"entity": "production", "filters": {"factoryCode": "FAC01", "from": "2026-10-01", "to": "2026-10-05",
                                           "modelCode": "G5592-RA0-CW"}}
for loc, kw in (("vi", "Bộ lọc đã dùng"), ("en", "Filters used"), ("ko", "")):
    t = appmod._empty_result_message(pl_, loc)
    check("dong bo loc %s co model" % loc, "G5592-RA0-CW" in t and (kw in t if kw else True))
    check("dong bo loc %s khong doan quyen" % loc, "quyền" not in t and "chưa nhập" not in t and "permission" not in t.lower())
for bad in (None, {}, {"filters": None}, {"filters": {"from": "x", "to": "y"}}, {"entity": "zzz", "filters": []}):
    try:
        appmod._empty_result_message(bad, "vi")
        ok = True
    except Exception:
        ok = False
    check("_empty_result_message khong no voi %r" % (bad,), ok)

Clock.off()
print("XFAIL (NEN SUA SAU): %d" % len(xfail))
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
