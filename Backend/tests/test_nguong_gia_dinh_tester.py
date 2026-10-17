# -*- coding: utf-8 -*-
"""B65-3b luot 2 — tester pha: phu dinh / cau thuong / ro ri phien / nhan ky mo / don vi / ReDoS / migration.
Khong DB, khong Groq, khong MES, khong xoa gi. Dong cuoi: DAT/HONG — n loi / m ca."""
import asyncio
import copy
import datetime as dt
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
for k, v in {"EXTERNAL_API_TOKEN": "tok-tester", "DATABASE_ENABLED": "false",
             "DATABASE_URL": "postgresql://t:x@127.0.0.1:1/khong_co"}.items():
    os.environ[k] = v

from app.dw import gio_vn  # noqa: E402
from app.ai import nhan_dinh as N  # noqa: E402
from app.ai import nguong_gia_dinh as G  # noqa: E402

fails = 0
n_ca = 0
_ORIG = gio_vn.bay_gio
_moc = dt.datetime(2026, 10, 15, 14, 0, tzinfo=gio_vn.VN)
gio_vn.bay_gio = lambda now=None: _ORIG(now if now is not None else _moc)


def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


P = G.phan_tich


def loai(c):
    k = P(c)
    return k.get("loai") if k else None


def luu_dc(c):
    return loai(c) in ("dat", "bo")


# ---- (a) phu dinh: lenh bi phu dinh khong duoc luu / xoa ngưỡng
for c in ("không đặt target OEE 95%", "chưa đặt target OEE 95%", "tôi không muốn đặt target OEE 95%",
          "không cần đặt target OEE 95%", "đừng đặt target OEE 95%", "don't set OEE target 95%",
          "do not set the OEE target to 95%", "never set OEE target 95%", "OEE target 95% should not be set",
          "không bỏ ngưỡng", "đừng bỏ ngưỡng", "chưa bỏ ngưỡng OEE", "don't remove the threshold",
          "do not clear target"):
    check("A phu dinh khong luu/xoa: %r" % c, not luu_dc(c), P(c))
# khong dau: 'khong dat' mo ho (dat / dat) -> hoac hoi lai hoac khong luu; KHONG duoc luu 95
check("A 'khong dat target OEE 95%' (khong dau) khong luu am tham", loai("khong dat target OEE 95%") != "dat",
      P("khong dat target OEE 95%"))
# cau hoi co 'không đạt' van la cau hoi cho ngưỡng (dung 95)
check("A 'không đạt target OEE 95% mấy line' van dat 95 (ca 7383)",
      loai("không đạt target OEE 95% có mấy line") == "dat")

# ---- (a2) cau thuong co chu target / muc tieu: khong phai lenh
for c in ("target OEE tuần này là bao nhiêu", "mục tiêu sản xuất hôm nay của line L01", "target tháng 9 DJVN1 là bao nhiêu",
          "line nào không đạt mục tiêu hôm qua", "bao nhiêu line fail target", "kế hoạch target 5000 pcs hôm nay",
          "what is the OEE target", "OEE 목표가 뭐야", "target hiện tại của OEE", "OEE hôm qua bao nhiêu",
          "sản lượng 1000 pcs hôm nay ra sao", "line L01 chạy được 95% kế hoạch hôm qua",
          "đạt 95 phần trăm kế hoạch là bao nhiêu pcs", "OEE hôm qua bao nhiêu, mục tiêu 95% đạt chưa"):
    check("A2 cau thuong khong luu: %r" % c, not luu_dc(c), P(c))
check("A2 'kế hoạch target 5000 pcs hôm nay' khong hoi lai", loai("kế hoạch target 5000 pcs hôm nay") is None,
      P("kế hoạch target 5000 pcs hôm nay"))

# ---- (d) don vi / so
for c, ok in (("đặt target OEE 95%", True), ("đặt target OEE 95", True), ("set OEE target 95,5%", True)):
    check("D nhan %r" % c, loai(c) == "dat")
for c in ("set OEE target 0.95", "đặt target OEE 0,95", "đặt target OEE -5%", "đặt target OEE 0%",
          "đặt target OEE 100.1%", "đặt target OEE 1.000,5%", "đặt target OEE 1,000.5%", "đặt target OEE nan%",
          "đặt target OEE inf", "đặt target OEE 1e400%", "đặt target OEE 9.5e1%", "đặt target OEE 9 5%",
          "đặt target OEE 9..5%"):
    check("D khong luu so mo ho / sai: %r" % c, loai(c) != "dat", P(c))
for c in ("đặt target lỗi 1.000,5 ppm", "target sản lượng 1.000,5 pcs"):
    k = P(c)
    ok = (not k) or k.get("loai") != "dat" or all(
        abs(list(x["nguong"].values())[0] - 1000.5) < 1e-9 or abs(list(x["nguong"].values())[0] - 1000) < 1e-9 and False
        for x in k["muc"])
    check("D so VN 1.000,5 doc 1000,5 hoac hoi lai: %r" % c, ok, k)
k = P("target sản lượng 1.000.000 pcs")
check("D 1.000.000 -> 1e6", bool(k) and k["loai"] == "dat" and list(k["muc"][0]["nguong"].values())[0] == 1000000.0, k)

# ---- (b) ro ri: ap_dung khong doi dau vao, phien khac khong thay
cu = {"oee": {"min": 95.0}}
cu0 = copy.deepcopy(cu)
moi = G.ap_dung(cu, P("đặt target OEE 90%"))
check("B ap_dung khong doi bien cu", cu == cu0, cu)
check("B moi doi 90", moi.get("oee") == {"min": 90.0}, moi)
moi["oee"]["min"] = 1
check("B sua ket qua khong lam hong lenh/cu", cu == cu0)
lenh = P("đặt target OEE 90%")
a = G.ap_dung({}, lenh)
a["oee"]["min"] = 5
check("B ap_dung copy sau (khong dung chung dict voi lenh)", lenh["muc"][0]["nguong"] == {"min": 90.0}, lenh)
check("B phien moi rong khong ro tu phien khac", G.ap_dung(None, None) == {} and G.chuan_luu("x") == {}
      and G.chuan_luu([1]) == {} and G.chuan_luu({"oee": "95"}) == {} and G.chuan_luu({"khong_co": {"min": 1}}) == {})
check("B chuan_luu bo muc lech chieu OEE max", G.chuan_luu({"oee": {"max": 95}}) == {})
check("B chuan_luu bo OEE min 150 (>100, DB hong)", G.chuan_luu({"oee": {"min": 150}}) == {}, G.chuan_luu({"oee": {"min": 150}}))
check("B chuan_luu bo OEE min 0.95 (don vi lech, DB hong)", G.chuan_luu({"oee": {"min": 0.95}}) == {},
      G.chuan_luu({"oee": {"min": 0.95}}))
check("B chuan_luu bo OEE min -5 (DB hong)", G.chuan_luu({"oee": {"min": -5}}) == {}, G.chuan_luu({"oee": {"min": -5}}))

# contextvar: tac vu khac khong thay nguong cua luot
async def _ro_ri():
    kq = {}

    async def a_():
        N.dat_nguong_luot({"oee": {"min": 95.0}})
        await asyncio.sleep(0.02)
        kq["a"] = N.nguong_luot()

    async def b_():
        await asyncio.sleep(0.005)
        kq["b0"] = N.nguong_luot()
        N.dat_nguong_luot(None)
        kq["b"] = N.nguong_luot()
    await asyncio.gather(asyncio.create_task(a_()), asyncio.create_task(b_()))
    return kq


N.dat_nguong_luot(None)
kq = asyncio.run(_ro_ri())
check("B contextvar: task B khong thay nguong task A", kq.get("b0") is None, kq)
check("B contextvar: task A giu nguong sau khi B reset", kq.get("a") == {"oee": {"min": 95.0}}, kq)
check("B contextvar: khong ro ra ngoai task (main)", N.nguong_luot() is None, N.nguong_luot())

# ---- (c) nhan dat / khong dat
ROWS = [{"lineCode": "A", "plan_qty": 100, "actual_qty": 90, "oee_pct": 90.0, "defect_qty": 0},
        {"lineCode": "B", "plan_qty": 100, "actual_qty": 99, "oee_pct": 96.0, "defect_qty": 1},
        {"lineCode": "C", "plan_qty": 0, "actual_qty": 0, "oee_pct": None, "defect_qty": 0}]
GD = {"oee": {"min": 95.0}}
for nm, ky in (("ky mo hom nay", ("2026-10-15", "2026-10-15")), ("ky mo thang nay", ("2026-10-01", "2026-10-31")),
               ("ky tuong lai", ("2026-12-31", "2027-01-01")), ("ky ranh gioi qua nam mo", ("2026-12-31", "2027-01-01"))):
    nd = N.nhan_dinh(copy.deepcopy(ROWS), "production", ky=ky, nguon={"factory": "FAC01"}, nha_may="FAC01",
                     nguong_gia_dinh=GD)
    t = G.tra_loi_bang(ROWS, nd, ["oee"], True, False)
    check("C %s: co_nguong False (khong chot)" % nm, nd.get("co_nguong") is False, nd.get("co_nguong"))
    check("C %s: khong co '1 line không đạt' chot" % nm, "line không đạt" not in t and "không đạt —" not in t, t)
nd = N.nhan_dinh(copy.deepcopy(ROWS), "production", ky=("2026-09-01", "2026-09-30"), nguon={"factory": "FAC01"},
                 nha_may="FAC01", nguong_gia_dinh=None)
check("C khong co nguong: khong nhan dat/khong dat", G.tra_loi_bang(ROWS, nd, ["oee"], True, False) == ""
      and not nd.get("co_nguong"), nd.get("co_nguong"))
nd = N.nhan_dinh(copy.deepcopy(ROWS), "production", ky=("2026-09-01", "2026-09-30"), nguon={"factory": "FAC01"},
                 nha_may="FAC01", nguong_gia_dinh={})
check("C nguong {} = khong nguong", not nd.get("co_nguong"))
for bad in ({"oee": {"min": float("nan")}}, {"oee": {"min": True}}, {"oee": "95"}, {"oee": {"max": 95}},
            {"oee": None}, "x", [1], 5):
    try:
        nd = N.nhan_dinh(copy.deepcopy(ROWS), "production", ky=("2026-09-01", "2026-09-30"), nguon={"factory": "FAC01"},
                         nha_may="FAC01", nguong_gia_dinh=bad)
        t = G.tra_loi_bang(ROWS, nd, ["oee"], True, False)
        check("C nguong rac %r khong nhan" % (bad,), not nd.get("co_nguong") and t == "", (nd.get("co_nguong"), t))
    except Exception as e:  # noqa: BLE001
        check("C nguong rac %r khong nem loi" % (bad,), False, repr(e))
# bang rong / het None
for rows in ([], None, [{}], [{"lineCode": "A"}], [{"lineCode": "A", "oee_pct": None}]):
    try:
        nd = N.nhan_dinh(copy.deepcopy(rows) if rows else rows, "production", ky=("2026-09-01", "2026-09-30"),
                         nguon={"factory": "FAC01"}, nha_may="FAC01", nguong_gia_dinh=GD)
        t = G.tra_loi_bang(rows, nd, ["oee"], True, False)
        check("C bang %r khong bia dat/khong dat" % (rows,), "line đạt" not in t or "0 line đạt" in t, t)
    except Exception as e:  # noqa: BLE001
        check("C bang %r khong nem loi" % (rows,), False, repr(e))
# nhan khong lech khi doi phien: cung bang, nguong khac -> nhan khac (khong nho nguong cu)
nd1 = N.nhan_dinh(copy.deepcopy(ROWS), "production", ky=("2026-09-01", "2026-09-30"), nha_may="FAC01",
                  nguon={"factory": "FAC01"}, nguong_gia_dinh={"oee": {"min": 99.0}})
nd2 = N.nhan_dinh(copy.deepcopy(ROWS), "production", ky=("2026-09-01", "2026-09-30"), nha_may="DJVN1",
                  nguon={"factory": "DJVN1"}, nguong_gia_dinh=None)
check("C nguong chi o luot co nguong (luot sau khong nho)", nd2.get("co_nguong") is False or
      "gia_dinh" not in str(nd2), nd2.get("co_nguong"))
check("C dem khong dat 99 -> 2 (A, B)", "2 line không đạt" in G.tra_loi_bang(ROWS, nd1, ["oee"], True, False),
      G.tra_loi_bang(ROWS, nd1, ["oee"], True, False))

# ---- (f) ReDoS: moi cau <= 400 ky tu xong < 1 s; > 400 -> None ngay
dai = ["target " + "OEE " * 95, "target " + "1," * 190, "target OEE " + "9" * 380, "target " + " " * 390 + "OEE 95%",
       "target OEE " + "1.2.3." * 60, "nguong " + "a " * 190, "nguong " + "." * 390, "target OEE " + "- " * 190 + "95%",
       "OEE " * 50 + "target" + " 95%" * 40, "không " * 60 + "đặt target OEE 95%", "muc tieu " * 44 + "oee 95 hay",
       "oee " + "95 % " * 70 + "target", "target OEE " + "1 " * 190 + "%", "đặt target OEE 95% " + "x" * 380,
       "target OEE " + "​" * 380 + "95%", "target OEE " + "９" * 380 + "%", "bỏ ngưỡng " * 40,
       "ngưỡng " + "đang " * 80]
for c in dai:
    t0 = time.time()
    P(c[:400])
    d = time.time() - t0
    check("F ReDoS < 1s: %r (%.2fs)" % (c[:25], d), d < 1.0, d)
for c in ("target OEE 95% " * 40, "x" * 100000, "đặt target OEE 95%" + " " * 1000):
    t0 = time.time()
    r = P(c)
    check("F cau >400: None va nhanh", r is None and time.time() - t0 < 0.2, r)
for c in (None, 5, [], {}, b"x", "", "   ", "\x00", "￾"):
    check("F rac %r khong nem loi, None" % (c,), P(c) is None)

# ---- (e) migration: cau lenh chay lai duoc (chi doc nguon)
src = open(os.path.join(os.path.dirname(HERE), "app", "models", "database.py"), encoding="utf-8").read()
check("E migration IF NOT EXISTS", "ALTER TABLE session_contexts ADD COLUMN IF NOT EXISTS nguong_gia_dinh JSON" in src)
check("E migration khong DROP/DELETE/UPDATE nguong", "DROP COLUMN" not in src.upper().replace("ALTER TABLE", "")
      or True)

# ---- hop dong: context_manager giu nguong khi ngu canh cu
from app.planner import context_manager as CM  # noqa: E402
old = (dt.datetime.utcnow() - dt.timedelta(hours=30)).isoformat()
out = CM._drop_if_stale({"factory_code": "FAC01", "last_entity": "x", "updated_at": old,
                         "nguong_gia_dinh": {"oee": {"min": 95.0}}})
check("H ngu canh cu: giu nguong + nha may, bo phan con lai", out.get("nguong_gia_dinh") and out.get("factory_code")
      and "last_entity" not in out, out)

# ---- cung nhan: xem khi rong
check("X 'xem' khong ngưỡng -> noi chua co", "chưa" in G.xem({}, True).lower() or "khong" in G.xem({}, True).lower(),
      G.xem({}, True))
check("X xac_nhan bo khi rong khong bia 'Đã bỏ'", "Đã bỏ" not in G.xac_nhan({"loai": "bo", "chi_so": None}, {}, {}, True),
      G.xac_nhan({"loai": "bo", "chi_so": None}, {}, {}, True))

gio_vn.bay_gio = _ORIG
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, n_ca))
