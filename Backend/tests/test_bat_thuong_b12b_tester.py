# -*- coding: utf-8 -*-
"""B12b tester doc lap — canh bao sang (app/dw/bat_thuong.py). Python thuan, run gia; khong DB / Groq / MES.

  python tests/test_bat_thuong_b12b_tester.py   (tu Backend)

Ca co tinh lam hong: ngay moi nhat co lich 0 san luong, ngay tuong lai, moc gio VN/UTC quanh 00:00-07:00,
hai nha may cung line_id, nguong bien ==, nhan CSV la, muc san_luong phai la "bat thuong so lieu" + ghi chu.
"""
import datetime as dt
import io
import os
import sys
import json
from contextlib import redirect_stdout
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import bat_thuong as bt  # noqa: E402

D = dt.date
ca = 0
loi = []


def kiem(ten, dung):
    global ca
    ca += 1
    if not dung:
        loi.append(ten)


def nem_loi(f):
    try:
        f()
    except bt.BatThuongError:
        return True
    except Exception:  # noqa: BLE001
        return False
    return False


def dong(fac, lid, d, loss=30, out=1000, wm=480):
    return {"factory": fac, "line_id": lid, "line_code": "L%s" % lid, "date": d.isoformat(), "work_minutes": wm,
            "line_loss_minutes": loss, "out_qty": out, "defect_qty_manual": 0, "night_scan_no_calendar": False,
            "may_co": None, "may_phut": None, "lk_co": None, "lk_lan": None}


def uv(fac, ngay, cs, diem):
    return {"nha_may": fac, "ngay": ngay, "line_code": "L1", "chi_so": cs, "diem": diem, "don_vi": "", "gia_tri": "1",
            "trung_vi_nen": "0", "huong": "tăng", "ghi_chu": ""}


DN = D(2026, 10, 9)
rows = []
for k in range(1, 21):
    dd = DN - dt.timedelta(days=k)
    rows += [dong("FAC01", 1, dd), dong("DJVN1", 1, dd)]
rows += [dong("FAC01", 1, DN, loss=200, out=5000), dong("DJVN1", 1, DN)]


def mk_run(rs, moi_nhat="2026-10-09"):
    log = []

    def run(sql):
        log.append(sql)
        if "max(o.date)" in sql:
            return [{"ngay": moi_nhat}]
        return list(rs)
    run.log = log
    return run


# 1) ngay >= hom nay: bien == va gio VN / UTC
hn = D(2026, 10, 10)
kiem("ngay == hom nay -> loi, 0 SQL", nem_loi(lambda: bt.chay_canh_bao(mk_run(rows), "2026-10-10", hom_nay=hn)))
r0 = mk_run(rows)
try:
    bt.chay_canh_bao(r0, "2026-10-10", hom_nay=hn)
except bt.BatThuongError:
    pass
kiem("ngay hom nay: khong goi SQL nao", r0.log == [])
kiem("ngay tuong lai (2027) -> loi", nem_loi(lambda: bt.chay_canh_bao(mk_run(rows), "2027-01-01", hom_nay=hn)))
kiem("ngay = hom nay - 1 -> chay", bt.chay_canh_bao(mk_run(rows), "2026-10-09", hom_nay=hn)["ngay"] == "2026-10-09")
kiem("ngay hong -> loi", nem_loi(lambda: bt.chay_canh_bao(mk_run(rows), "09/10/2026", hom_nay=hn)))
kiem("ngay 30/02 -> loi", nem_loi(lambda: bt.chay_canh_bao(mk_run(rows), "2026-02-30", hom_nay=hn)))
kiem("kho tra ngay moi nhat = hom nay (SQL sai) -> loi, khong bao ngay chua xong",
     nem_loi(lambda: bt.chay_canh_bao(mk_run(rows, "2026-10-10"), hom_nay=hn)))
kiem("kho tra ngay moi nhat tuong lai -> loi", nem_loi(lambda: bt.chay_canh_bao(mk_run(rows, "2026-10-11"), hom_nay=hn)))

goc = bt.gio_vn.hom_nay
try:
    def utc(y, m, d, h, mi):
        t = dt.datetime(y, m, d, h, mi, tzinfo=dt.timezone.utc)
        bt.gio_vn.hom_nay = lambda now=None: goc(t)
    # 16:59 UTC 09/10 = 23:59 VN 09/10 -> hom nay VN 09/10 -> ngay 09/10 chua xong
    utc(2026, 10, 9, 16, 59)
    kiem("23:59 VN 09/10 (16:59 UTC): ngay 09/10 chua xong -> loi",
         nem_loi(lambda: bt.chay_canh_bao(mk_run(rows), "2026-10-09")))
    # 17:00 UTC 09/10 = 00:00 VN 10/10 -> ngay 09/10 xong
    utc(2026, 10, 9, 17, 0)
    kiem("00:00 VN 10/10 (17:00 UTC): ngay 09/10 chay duoc", bt.chay_canh_bao(mk_run(rows), "2026-10-09")["tong"] >= 1)
    r1 = mk_run(rows)
    bt.chay_canh_bao(r1)
    kiem("00:00 VN: SQL ngay moi nhat chan < 2026-10-10 (ngay VN, khong phai UTC 09/10)",
         "o.date < DATE '2026-10-10'" in r1.log[0])
    utc(2026, 10, 9, 23, 0)  # 06:00 VN 10/10
    r2 = mk_run(rows)
    bt.chay_canh_bao(r2)
    kiem("06:00 VN 10/10 (23:00 UTC 09/10): van ngay VN 10/10", "o.date < DATE '2026-10-10'" in r2.log[0])
    utc(2026, 12, 31, 17, 0)  # 00:00 VN 01/01/2027
    r3 = mk_run([], moi_nhat="2026-12-31")
    kq3 = bt.chay_canh_bao(r3)
    kiem("ranh nam: 00:00 VN 01/01/2027 chan < 2027-01-01", "o.date < DATE '2027-01-01'" in r3.log[0])
    kiem("ranh nam: ngay 31/12 khong du lieu -> 2 nha may 'khong co du lieu', tong 0",
         kq3["tong"] == 0 and all(v["thong_diep"] == "không có dữ liệu ngày này" for v in kq3["nha_may"].values()))
finally:
    bt.gio_vn.hom_nay = goc

# 2) lich 0 san luong / kho rong / ngay moi nhat None
rows_lich = rows[:-1] + [dong("DJVN1", 1, DN, out=0)]
kq = bt.chay_canh_bao(mk_run(rows_lich), "2026-10-09", hom_nay=hn)
kiem("DJVN1 chi co lich 0 san luong -> 'khong co du lieu ngay nay', khong 'khong co canh bao'",
     kq["nha_may"]["DJVN1"]["thong_diep"] == "không có dữ liệu ngày này")
kiem("FAC01 van canh bao khi DJVN1 thieu", kq["nha_may"]["FAC01"]["so"] >= 1)
for gia_tri_rong in (None, ""):
    kq = bt.chay_canh_bao(lambda s, g=gia_tri_rong: [{"ngay": g}] if "max(o.date)" in s else [], hom_nay=hn)
    kiem("ngay moi nhat %r -> 'kho chua co du lieu', tong 0" % (gia_tri_rong,),
         kq["ngay"] is None and kq["tong"] == 0 and "chưa có dữ liệu" in kq["thong_diep"])
kq = bt.chay_canh_bao(lambda s: [{"ngay": None}] if "max(o.date)" in s else [], hom_nay=hn)
kiem("kho tra [] cho ngay moi nhat -> khong vang", bt.chay_canh_bao(lambda s: [], hom_nay=hn)["tong"] == 0)
kiem("ca hai nha may khong co hang nao (ngay chi dinh) -> ca hai 'khong co du lieu'",
     all(v["thong_diep"] == "không có dữ liệu ngày này"
         for v in bt.chay_canh_bao(lambda s: [], "2026-10-09", hom_nay=hn)["nha_may"].values()))
rows_out_str = [dict(r, out_qty=str(r["out_qty"])) for r in rows]
kiem("out_qty dang chuoi / Decimal van tinh la co du lieu",
     bt.chay_canh_bao(mk_run(rows_out_str), "2026-10-09", hom_nay=hn)["nha_may"]["DJVN1"]["thong_diep"]
     == "không có cảnh báo")
rows_neg = [dict(r, out_qty=-5) if r["date"] == "2026-10-09" and r["factory"] == "DJVN1" else r for r in rows]
kiem("out_qty am ngay do khong lam vang",
     nem_loi(lambda: None) or bt.chay_canh_bao(mk_run(rows_neg), "2026-10-09", hom_nay=hn)["tong"] >= 0)
rows_nan = [dict(r, out_qty="NaN") if r["date"] == "2026-10-09" and r["factory"] == "DJVN1" else r for r in rows]
try:
    kqn = bt.chay_canh_bao(mk_run(rows_nan), "2026-10-09", hom_nay=hn)
    kiem("out_qty NaN: khong vang, DJVN1 khong dem la co san luong",
         kqn["nha_may"]["DJVN1"]["thong_diep"] == "không có dữ liệu ngày này")
except Exception as e:  # noqa: BLE001
    kiem("out_qty NaN vang %r" % e, False)

# 3) hai nha may cung line_id; nha may la / TMS khong lot vao
mix = rows + [dong("TMS", 1, DN, loss=900, out=90000), dong("FAC02", 1, DN, loss=900, out=90000)]
kq = bt.chay_canh_bao(mk_run(mix), "2026-10-09", hom_nay=hn)
kiem("nha may la (TMS / FAC02) bi bo, chi 2 khoa nha may", sorted(kq["nha_may"]) == ["DJVN1", "FAC01"])
kiem("DJVN1 line 1 khong lay nen FAC01 line 1", kq["nha_may"]["DJVN1"]["so"] == 0)
dj = [dong("DJVN1", 1, DN - dt.timedelta(days=k), loss=30, out=1000) for k in range(1, 21)] + \
     [dong("DJVN1", 1, DN, loss=300, out=1000)]
fa = [dong("FAC01", 1, DN - dt.timedelta(days=k), loss=30, out=1000) for k in range(1, 21)] + \
     [dong("FAC01", 1, DN, loss=30, out=1000)]
kq = bt.chay_canh_bao(mk_run(dj + fa), "2026-10-09", hom_nay=hn)
kiem("dung line DJVN1 khong chay sang FAC01", kq["nha_may"]["DJVN1"]["so"] == 1 and kq["nha_may"]["FAC01"]["so"] == 0)

# 4) nguong bien == va nguong hong
u = [uv("FAC01", "2026-10-09", "dung_line_phut", "5"), uv("FAC01", "2026-10-09", "dung_may_phut", "4.99"),
     uv("FAC01", "2026-10-09", "san_luong", "-5"), uv("FAC01", "2026-10-09", "loi_lk_lan", "5.00")]
kq = bt.canh_bao(u, "2026-10-09", Decimal(5))
kiem("bien ==5 vuot (dung_line, san_luong -5, loi_lk 5.00), 4.99 khong", kq["nha_may"]["FAC01"]["so"] == 3)
kiem("canh_bao nguong 5.0 / '5' / int cho cung ket qua",
     all(bt.canh_bao(u, "2026-10-09", n)["tong"] == 3 for n in (5, "5", "5.0", Decimal("5.0"))))
for bad in (0, -1, "abc", "NaN", "Infinity", None, "", float("nan")):
    kiem("nguong %r -> loi" % (bad,), nem_loi(lambda b=bad: bt.canh_bao(u, "2026-10-09", b)))
kiem("san_luong giam (-30) cung canh bao, gia tri duong 4 thi khong",
     [m["chi_so"] for m in bt.canh_bao([uv("DJVN1", "2026-10-09", "san_luong", "-30")], "2026-10-09")["nha_may"]["DJVN1"]["muc"]]
     == ["san_luong"]
     and bt.canh_bao([uv("DJVN1", "2026-10-09", "san_luong", "4")], "2026-10-09")["tong"] == 0)
kiem("chi so am (dung_line -9) khong canh bao (giam la tot)",
     bt.canh_bao([uv("FAC01", "2026-10-09", "dung_line_phut", "-9")], "2026-10-09")["tong"] == 0)
kiem("chi so la / diem hong bi bo, khong vang",
     bt.canh_bao([uv("FAC01", "2026-10-09", "oee", "9"), uv("FAC01", "2026-10-09", "dung_line_phut", "x"),
                  uv("FAC01", "2026-10-09", "dung_line_phut", None), uv("FAC01", "2026-10-09", "dung_line_phut", "NaN")],
                 "2026-10-09")["tong"] == 0)
kiem("ung vien ngay khac khong lot vao", bt.canh_bao([uv("FAC01", "2026-10-08", "dung_line_phut", "9")], "2026-10-09")["tong"] == 0)
kiem("ung_vien rong -> 'khong co cai bao' 2 nha may",
     all(v["thong_diep"] == "không có cảnh báo" for v in bt.canh_bao([], "2026-10-09")["nha_may"].values()))

# 5) loai: san_luong = bat thuong so lieu + ghi chu; con lai = su co that
cs_all = [uv("FAC01", "2026-10-09", c, "9") for c in bt.CHI_SO]
kq = bt.canh_bao(cs_all, "2026-10-09")
muc = {m["chi_so"]: m for m in kq["nha_may"]["FAC01"]["muc"]}
kiem("du 5 chi so, khong chi so nao bi bo", sorted(muc) == sorted(bt.CHI_SO))
kiem("san_luong: loai 'bất thường số liệu' + ghi_chu_loai khong rong",
     muc["san_luong"]["loai"] == "bất thường số liệu" and len(muc["san_luong"]["ghi_chu_loai"]) > 20
     and "in tem" in muc["san_luong"]["ghi_chu_loai"])
kiem("4 chi so con lai: loai 'sự cố thật'", all(m["loai"] == "sự cố thật" for c, m in muc.items() if c != "san_luong"))
kiem("moi muc co loai + ghi_chu_loai khong rong", all(m["loai"] and m["ghi_chu_loai"] for m in muc.values()))
kiem("bo_chi_so mac dinh rong (san_luong KHONG bi bo)", kq["bo_chi_so"] == [] and bt.CANH_BAO_BO_CHI_SO == ())
kiem("nguong canh bao mac dinh = 5", bt.NGUONG_CANH_BAO == Decimal(5) and kq["nguong"] == "5")
kiem("loai di vao JSON CLI (khong mat dau tieng Viet)",
     "bất thường số liệu" in json.dumps(kq, ensure_ascii=False))
# CLI --canh-bao
out = io.StringIO()
with redirect_stdout(out):
    rc = bt.main(["--canh-bao", "--ngay", "2026-10-09"], run=mk_run(rows), hom_nay=hn)
dong_cb = [l for l in out.getvalue().splitlines() if l.startswith("CANH_BAO_SANG: ")]
kiem("CLI --canh-bao: rc 0 va dung 1 dong CANH_BAO_SANG", rc == 0 and len(dong_cb) == 1)
kj = json.loads(dong_cb[0][len("CANH_BAO_SANG: "):]) if dong_cb else {}
kiem("CLI: JSON co loai cho muc san_luong", any(m.get("loai") == "bất thường số liệu"
                                                  for m in kj.get("nha_may", {}).get("FAC01", {}).get("muc", [])))
for argv in (["--canh-bao", "--nguong", "5,6"], ["--canh-bao", "--nguong", "0"], ["--canh-bao", "--nguong", "x"],
             ["--canh-bao", "--ngay", "2026-10-10"], ["--canh-bao", "--ngay", "abc"]):
    with redirect_stdout(io.StringIO()):
        rc = bt.main(argv, run=mk_run(rows), hom_nay=hn)
    kiem("CLI %s -> rc != 0" % " ".join(argv), rc != 0)

# 6) nhan CSV la trong do_nguong, hai nha may, bang rong
nr = [{"nha_may": "FAC01", "chi_so": "dung_line_phut", "diem": "6", "su_co_that": v}
      for v in ("Có", "khong", "Không?", "yes", "예", "có sự cố", "​co", "1", "", None)]
bang, tk = bt.do_nguong(nr, [], [Decimal(5)], {"FAC01": 3})
kiem("nhan la (yes, Han, ZWSP, '1', rong, None) -> chua nhan, khong vao so sanh",
     (tk["co"], tk["khong"], tk["chua_nhan"]) == (1, 1, 8))
kiem("khong ung vien -> tb 0, max 0, khong chia 0",
     bang[0]["nha_may"]["FAC01"]["tb_ngay"] == 0 and bang[0]["nha_may"]["DJVN1"]["tb_ngay"] is None)
kiem("so_ngay 0 / thieu -> tb None, chon_nguong khong chon", bt.chon_nguong(bang) is None)
bang2, tk2 = bt.do_nguong([], [], [Decimal(5)], {"FAC01": 3, "DJVN1": 3})
kiem("CSV nhan rong: ti le su co None (chia 0), khong vang", bang2[0]["ti_le_su_co"] is None and bang2[0]["phu_su_co"] is None)
kiem("do_nguong ngay ngung ==: diem 5 vuot, 4.99 khong",
     bt.do_nguong([{"nha_may": "FAC01", "chi_so": "loi_lk_lan", "diem": d, "su_co_that": "co"} for d in ("5", "4.99")],
                  [], [Decimal(5)], {})[0][0]["bat_thuong"] == 1)
kiem("do_nguong nguong hong -> loi", nem_loi(lambda: bt.do_nguong([], [], [Decimal(0)])))
tb_hai = bt.do_nguong([], [uv("FAC01", "2026-10-09", "dung_line_phut", "9")] * 3 + [uv("DJVN1", "2026-10-09", "dung_line_phut", "9")],
                      [Decimal(5)], {"FAC01": 3, "DJVN1": 3})[0][0]["nha_may"]
kiem("hai nha may dem rieng: FAC01 tong 3 max 3 ngay>1 1; DJVN1 tong 1",
     (tb_hai["FAC01"]["tong"], tb_hai["FAC01"]["max_ngay"], tb_hai["FAC01"]["ngay_tren_toi_da"], tb_hai["DJVN1"]["tong"])
     == (3, 3, 1, 1))

print("%d/%d ca dung" % (ca - len(loi), ca))
if loi:
    print("HONG — %d loi" % len(loi))
    for e in loi:
        print("  SAI", e)
    sys.exit(1)
print("DAT — 0 loi")
