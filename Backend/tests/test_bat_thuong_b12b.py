# -*- coding: utf-8 -*-
"""B12b — do nguong + canh bao sang (app/dw/bat_thuong.py). Python thuan, run gia; khong DB / Groq / MES.

  python tests/test_bat_thuong_b12b.py   (tu Backend)

Lop dau vao: CSV nhan thieu cot / dong trong / BOM / CRLF / nhan la ("Có", "co", " có ", rong, zero-width);
nguong bien ==; ngay khong ung vien -> "không có cảnh báo"; nha may khong du lieu -> "không có dữ liệu ngày này"
(thieu khong phai 0); hai nha may tach; diem NaN / None / am / chu; chi so la; nguong NaN / 0 / am; ngay chua xong.
"""
import datetime as dt
import io
import json
import os
import shutil
import sys
import tempfile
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


def loi_bt(f):
    try:
        f()
    except bt.BatThuongError:
        return True
    return False


BOM = b"\xef\xbb\xbf"
TD = "stt,nha_may,ngay,line_code,chi_so,diem,su_co_that"

# ---------------------------------------------------------------- 1) doc CSV nhan
csv_txt = TD + "\n1,FAC01,2026-07-01,CA01,dung_line_phut,12.14,co\n\n,,,,,,\n2,DJVN1,2026-07-02,PR01,san_luong,8.49,khong\n"
r_bom = bt.doc_nhan_bytes(BOM + csv_txt.encode("utf-8"))
r_kbom = bt.doc_nhan_bytes(csv_txt.encode("utf-8"))
r_crlf = bt.doc_nhan_bytes(BOM + csv_txt.replace("\n", "\r\n").encode("utf-8"))
kiem("CSV: BOM / khong BOM / CRLF doc nhu nhau", r_bom == r_kbom == r_crlf)
kiem("CSV: dong trong va dong toan phay bi bo -> 2 dong", len(r_bom) == 2)
kiem("CSV: tieu de BOM khong dinh vao cot dau", "stt" in r_bom[0])
kiem("CSV: tieu de co khoang trang van nhan cot",
     len(bt.doc_nhan_bytes((" nha_may , chi_so ,diem, su_co_that\nFAC01,loi_lk_lan,9,co\n").encode())) == 1)
kiem("CSV: thieu cot su_co_that -> loi", loi_bt(lambda: bt.doc_nhan_bytes(b"nha_may,chi_so,diem\nFAC01,x,1\n")))
try:
    bt.doc_nhan_bytes(b"nha_may,chi_so,su_co_that\n")
    kiem("CSV: thieu cot diem -> loi", False)
except bt.BatThuongError as e:
    kiem("CSV: thieu cot diem -> loi neu ten cot", "diem" in str(e))
kiem("CSV: file rong -> loi", loi_bt(lambda: bt.doc_nhan_bytes(BOM)))
kiem("CSV: chi dong trong -> loi", loi_bt(lambda: bt.doc_nhan_bytes(b"\n\n")))
kiem("CSV: khong phai UTF-8 -> loi", loi_bt(lambda: bt.doc_nhan_bytes(b"nha_may\xff,chi_so\n")))
kiem("CSV: dong thieu o -> o thieu khong co trong dict (khong vang)",
     bt.doc_nhan_bytes((TD + "\n1,FAC01\n").encode())[0].get("su_co_that") is None)

# ---------------------------------------------------------------- 2) nhan
for v, mong in [("Có", "co"), ("co", "co"), (" có ", "co"), ("CÓ", "co"), ("\xa0có\xa0", "co"), ("Không", "khong"),
                ("khong", "khong"), (" KHÔNG ", "khong"), ("", None), (None, None), ("x", None), ("co?", None),
                ("c​o", None), ("có sự cố", None), ("1", None)]:
    kiem("nhan %r -> %r" % (v, mong), bt.nhan(v) == mong)

# ---------------------------------------------------------------- 3) vuot (bien ==, NaN, am, chi so la)
N5 = Decimal(5)
kiem("vuot: dung_line diem == nguong -> vuot", bt.vuot("5", "dung_line_phut", N5) is True)
kiem("vuot: '5.00' == nguong -> vuot", bt.vuot("5.00", "dung_line_phut", N5) is True)
kiem("vuot: 4.99 < nguong -> khong", bt.vuot("4.99", "dung_line_phut", N5) is False)
kiem("vuot: san_luong -5 (giam, hai chieu) -> vuot", bt.vuot("-5", "san_luong", N5) is True)
kiem("vuot: dung_may -9 (mot chieu, am) -> khong vuot, khong bo", bt.vuot("-9", "dung_may_phut", N5) is False)
for d in ["NaN", "nan", "inf", "-Infinity", "", None, "abc", "5,5", True]:
    kiem("vuot: diem hong %r -> None" % (d,), bt.vuot(d, "loi_lk_lan", N5) is None)
kiem("vuot: Decimal NaN -> None", bt.vuot(Decimal("NaN"), "loi_lk_lan", N5) is None)
kiem("vuot: float nan -> None", bt.vuot(float("nan"), "loi_lk_lan", N5) is None)
kiem("vuot: chi so la -> None", bt.vuot("99", "oee", N5) is None)
kiem("vuot: chi so None -> None", bt.vuot("99", None, N5) is None)
for x in ["NaN", "0", "-1", "abc", None, "inf"]:
    kiem("nguong hong %r -> loi" % (x,), loi_bt(lambda x=x: bt.nguong_hop_le(x)))
kiem("nguong '5' -> Decimal 5", bt.nguong_hop_le("5") == N5)

# ---------------------------------------------------------------- 4) do_nguong (CSV gia 2 chi so, 2 nha may)
nhan_rows = [
    {"nha_may": "FAC01", "chi_so": "dung_line_phut", "diem": "12", "su_co_that": "Có"},
    {"nha_may": "FAC01", "chi_so": "dung_line_phut", "diem": "6", "su_co_that": "co"},
    {"nha_may": "DJVN1", "chi_so": "dung_line_phut", "diem": "4", "su_co_that": " có "},
    {"nha_may": "FAC01", "chi_so": "san_luong", "diem": "-8", "su_co_that": "Không"},
    {"nha_may": "DJVN1", "chi_so": "san_luong", "diem": "6", "su_co_that": "khong"},
    {"nha_may": "DJVN1", "chi_so": "san_luong", "diem": "20", "su_co_that": "co"},
    {"nha_may": "FAC01", "chi_so": "dung_line_phut", "diem": "9", "su_co_that": ""},       # chua nhan
    {"nha_may": "FAC01", "chi_so": "dung_line_phut", "diem": "NaN", "su_co_that": "co"},  # bo
    {"nha_may": "FAC01", "chi_so": "oee", "diem": "9", "su_co_that": "co"},               # bo: chi so la
    {"nha_may": "TMS", "chi_so": "dung_line_phut", "diem": "9", "su_co_that": "co"},      # bo: nha may la
    {"nha_may": "FAC01", "chi_so": "dung_may_phut", "diem": None, "su_co_that": "khong"},  # bo
]


def uv(fac, ngay, cs, diem):
    return {"nha_may": fac, "ngay": ngay, "line_code": "L1", "chi_so": cs, "diem": diem, "don_vi": bt.DON_VI.get(cs, ""),
            "gia_tri": "1", "trung_vi_nen": "0", "huong": "tăng", "ghi_chu": "", "_abs": Decimal(1)}


ung = [uv("FAC01", "2026-07-01", "dung_line_phut", "6"), uv("FAC01", "2026-07-01", "loi_lk_lan", "5"),
       uv("FAC01", "2026-07-01", "san_luong", "-30"), uv("FAC01", "2026-07-02", "dung_may_phut", "4"),
       uv("DJVN1", "2026-07-01", "san_luong", "7"), uv("DJVN1", "2026-07-03", "ty_le_loi_tp", "5"),
       uv("DJVN1", "2026-07-03", "dung_line_phut", "NaN"), uv("TMS", "2026-07-03", "dung_line_phut", "9")]
bang, tk = bt.do_nguong(nhan_rows, ung, ["4", "5", "6", "8"], {"FAC01": 4, "DJVN1": 2})
kiem("do_nguong: dem nhan co/khong/chua/bo", (tk["co"], tk["khong"], tk["chua_nhan"], tk["bo"]) == (4, 2, 1, 4))
kiem("do_nguong: ung vien hong / nha may la bi bo, dem", tk["ung_vien_bo"] == 2)
B = {(b["che_do"], b["nguong"]): b for b in bang}
kiem("do_nguong: 2 che do x 4 nguong", len(bang) == 8)
b = B[("co_san_luong", Decimal(4))]
kiem("co_san_luong @4: bao 6 dung 4 (bien == 4 tinh)", (b["bat_thuong"], b["su_co"]) == (6, 4))
kiem("co_san_luong @4: chinh xac 4/6, phu 4/4", b["ti_le_su_co"] == Decimal(4) / 6 and b["phu_su_co"] == 1)
b = B[("co_san_luong", Decimal(6))]
kiem("co_san_luong @6: bao 5 dung 3 (san_luong -8 tinh theo |diem|)", (b["bat_thuong"], b["su_co"]) == (5, 3))
b = B[("khong_san_luong", Decimal(6))]
kiem("khong_san_luong @6: bao 2 dung 2, phu 2/4", (b["bat_thuong"], b["su_co"], b["phu_su_co"]) == (2, 2, Decimal("0.5")))
b = B[("co_san_luong", Decimal(5))]
kiem("co_san_luong @5 FAC01: 3 canh bao / 4 ngay, max 3 (ngay 07-01), 1 ngay > 1",
     (b["nha_may"]["FAC01"]["tong"], b["nha_may"]["FAC01"]["tb_ngay"], b["nha_may"]["FAC01"]["max_ngay"],
      b["nha_may"]["FAC01"]["ngay_tren_toi_da"]) == (3, Decimal("0.75"), 3, 1))
kiem("co_san_luong @5 DJVN1: 2 / 2 ngay (khong lan voi FAC01)", b["nha_may"]["DJVN1"]["tb_ngay"] == 1)
b = B[("khong_san_luong", Decimal(5))]
kiem("khong_san_luong @5: FAC01 2, DJVN1 1", (b["nha_may"]["FAC01"]["tong"], b["nha_may"]["DJVN1"]["tong"]) == (2, 1))
b = B[("khong_san_luong", Decimal(8))]
kiem("@8: khong ngay nao -> max 0, tb 0", b["nha_may"]["FAC01"]["max_ngay"] == 0 and b["nha_may"]["FAC01"]["tb_ngay"] == 0)
kiem("do_nguong: khong ai bao -> chinh xac None (khong chia 0)",
     bt.do_nguong(nhan_rows, [], ["99"], {"FAC01": 1, "DJVN1": 1})[0][0]["ti_le_su_co"] is None)
kiem("do_nguong: khong nhan 'co' -> phu None", bt.do_nguong([], [], ["5"], {})[0][0]["phu_su_co"] is None)
kiem("do_nguong: nguong NaN -> loi", loi_bt(lambda: bt.do_nguong(nhan_rows, ung, ["NaN"], {})))

# chon_nguong: thap nhat ma MOI nha may TB <= 1
kiem("chon_nguong: mac dinh tinh ca san luong -> 4 (FAC01 4/4 ngay = 1 bien ==, DJVN1 2/2)",
     bt.chon_nguong(bang) == Decimal(4))
kiem("chon_nguong: co san luong, toi da 0.5 -> 6 (FAC01 2/4, DJVN1 1/2)",
     bt.chon_nguong(bang, toi_da=Decimal("0.5")) == Decimal(6))
kiem("chon_nguong: co san luong, toi da 0.25 -> 8", bt.chon_nguong(bang, toi_da=Decimal("0.25")) == Decimal(8))
kiem("chon_nguong: khong san luong, toi da 0.5 -> 5 (FAC01 2/4, DJVN1 1/2 deu == 0.5)",
     bt.chon_nguong(bang, "khong_san_luong", Decimal("0.5")) == Decimal(5))
bang2, _ = bt.do_nguong(nhan_rows, ung, ["4", "5"], {"FAC01": 4})
kiem("chon_nguong: DJVN1 khong co ngay (tb None) -> khong chon", bt.chon_nguong(bang2) is None)
kiem("chon_nguong: bang rong -> None", bt.chon_nguong([]) is None)
md = bt.bang_md(bang, tk)
kiem("bang_md: 1 dong tieu de + 8 dong so, co cot ca hai nha may",
     md.count("\n| ") == 9 and "FAC01 TB/ngay" in md and "DJVN1 TB/ngay" in md)
kiem("bang_md: tb None hien '—' khong hien 0", "| — |" in bt.bang_md(bang2, tk))

# ---------------------------------------------------------------- 5) canh_bao (thuan)
ung5 = [uv("FAC01", "2026-07-01", "dung_line_phut", "5"), uv("FAC01", "2026-07-01", "loi_lk_lan", "4.99"),
        uv("FAC01", "2026-07-01", "dung_may_phut", "12.5"), uv("FAC01", "2026-07-01", "san_luong", "-40"),
        uv("DJVN1", "2026-07-01", "loi_lk_lan", "NaN"), uv("DJVN1", "2026-07-02", "loi_lk_lan", "9"),
        uv("FAC01", "2026-07-01", "oee", "50")]
k = bt.canh_bao(ung5, "2026-07-01", 5)
kiem("canh_bao: FAC01 3 muc (bien == 5 vao, 4.99 ra, san_luong giam VAN bao, chi so la bo)",
     k["nha_may"]["FAC01"]["so"] == 3)
kiem("canh_bao: xep |diem| giam dan", [m["diem"] for m in k["nha_may"]["FAC01"]["muc"]] == ["-40", "12.5", "5"])
M = {m["chi_so"]: m for m in k["nha_may"]["FAC01"]["muc"]}
kiem("canh_bao: san_luong loai 'bất thường số liệu' + ghi chu luat 07/10 in tem/quet",
     M["san_luong"]["loai"] == "bất thường số liệu" and "07/10" in M["san_luong"]["ghi_chu_loai"]
     and "in tem" in M["san_luong"]["ghi_chu_loai"])
kiem("canh_bao: dung may / dung line loai 'sự cố thật'",
     M["dung_may_phut"]["loai"] == M["dung_line_phut"]["loai"] == "sự cố thật")
kiem("hang so: moi chi so co loai", set(bt.LOAI) == set(bt.CHI_SO)
     and all(bt.LOAI[c] == "sự cố thật" for c in ("ty_le_loi_tp", "dung_line_phut", "dung_may_phut", "loi_lk_lan")))
kiem("canh_bao: DJVN1 ngay nay chi co diem NaN -> khong co canh bao",
     k["nha_may"]["DJVN1"] == {"so": 0, "muc": [], "thong_diep": "không có cảnh báo"})
kiem("canh_bao: tong = tong hai nha may", k["tong"] == 3)
kiem("canh_bao: ghi ngay, nguong, bo_chi_so", (k["ngay"], k["nguong"], k["bo_chi_so"]) == ("2026-07-01", "5", []))
kiem("canh_bao: muc khong lo _abs", all("_abs" not in m for m in k["nha_may"]["FAC01"]["muc"]))
k0 = bt.canh_bao(ung5, D(2026, 7, 5), 5)
kiem("canh_bao: ngay khong ung vien -> ca hai 'không có cảnh báo'",
     all(k0["nha_may"][f]["thong_diep"] == "không có cảnh báo" for f in bt.FACTORIES) and k0["tong"] == 0)
k1 = bt.canh_bao(ung5, "2026-07-02", 5, co_du_lieu={"DJVN1"})
kiem("canh_bao: FAC01 khong du lieu -> 'không có dữ liệu ngày này' (khong phai 0 canh bao)",
     k1["nha_may"]["FAC01"]["thong_diep"] == "không có dữ liệu ngày này")
kiem("canh_bao: DJVN1 ngay 02 co 1", k1["nha_may"]["DJVN1"]["so"] == 1)
kiem("canh_bao: bo_chi_so ('san_luong',) -> con 2",
     bt.canh_bao(ung5, "2026-07-01", 5, bo_chi_so=("san_luong",))["nha_may"]["FAC01"]["so"] == 2)
kiem("canh_bao: ngay hong -> loi", loi_bt(lambda: bt.canh_bao(ung5, "2026-13-01")))
kiem("canh_bao: nguong NaN -> loi", loi_bt(lambda: bt.canh_bao(ung5, "2026-07-01", "NaN")))
kiem("canh_bao: mac dinh dung NGUONG_CANH_BAO", bt.canh_bao([], "2026-07-01")["nguong"] == bt._fmt(bt.NGUONG_CANH_BAO, 2))
kiem("hang so: KHONG bo san_luong (chu SP 10/10, H22)", bt.CANH_BAO_BO_CHI_SO == ())
kiem("hang so: nguong chon co trong bang do", bt.NGUONG_CANH_BAO in bt.NGUONG_DO)

# ---------------------------------------------------------------- 6) chay tren run gia (cham that, 2 nha may)
DN = D(2026, 10, 9)


def dong(fac, lid, d, loss=30, out=1000, wm=480):
    return {"factory": fac, "line_id": lid, "line_code": "L%s" % lid, "date": d.isoformat(), "work_minutes": wm,
            "line_loss_minutes": loss, "out_qty": out, "defect_qty_manual": 0, "night_scan_no_calendar": False,
            "may_co": None, "may_phut": None, "lk_co": None, "lk_lan": None}


rows = []
for k_ in range(1, 21):
    dd = DN - dt.timedelta(days=k_)
    rows += [dong("FAC01", 1, dd), dong("DJVN1", 1, dd)]
rows += [dong("FAC01", 1, DN, loss=200, out=5000), dong("DJVN1", 1, DN)]
sql_log = []


def run_gia(sql, moi_nhat=DN.isoformat(), rows=rows):
    sql_log.append(sql)
    if "max(o.date)" in sql:
        return [{"ngay": moi_nhat}]
    return [r for r in rows if r["date"] <= DN.isoformat()]


kq = bt.chay_canh_bao(run_gia, hom_nay=D(2026, 10, 10))
kiem("chay_canh_bao: ngay moi nhat tu kho", kq["ngay"] == "2026-10-09")
kiem("chay_canh_bao: SQL ngay moi nhat chan < hom nay va can san luong",
     "o.date < DATE '2026-10-10'" in sql_log[0] and "o.out_qty > 0" in sql_log[0])
kiem("chay_canh_bao: FAC01 2 canh bao: san_luong tang 5x (26.98, bat thuong so lieu) roi dung_line (22.93)",
     [(m["chi_so"], m["diem"], m["loai"]) for m in kq["nha_may"]["FAC01"]["muc"]]
     == [("san_luong", "26.98", "bất thường số liệu"), ("dung_line_phut", "22.93", "sự cố thật")])
kiem("chay_canh_bao: DJVN1 ngay thuong -> khong co canh bao (khong lay line cung id cua FAC01)",
     kq["nha_may"]["DJVN1"]["thong_diep"] == "không có cảnh báo")
kq2 = bt.chay_canh_bao(lambda s: run_gia(s, rows=[r for r in rows if not (r["factory"] == "DJVN1" and r["date"] == "2026-10-09")]),
                       "2026-10-09", hom_nay=D(2026, 10, 10))
kiem("chay_canh_bao: DJVN1 thieu ngay -> khong co du lieu", kq2["nha_may"]["DJVN1"]["thong_diep"] == "không có dữ liệu ngày này")
rows_lich = rows[:-1] + [dong("DJVN1", 1, DN, out=0)]
kq3 = bt.chay_canh_bao(lambda s: run_gia(s, rows=rows_lich), "2026-10-09", hom_nay=D(2026, 10, 10))
kiem("chay_canh_bao: DJVN1 chi lich, 0 san luong -> khong co du lieu (kho chua nap het?)",
     kq3["nha_may"]["DJVN1"]["thong_diep"] == "không có dữ liệu ngày này")
kq4 = bt.chay_canh_bao(lambda s: [{"ngay": None}] if "max(o.date)" in s else [], hom_nay=D(2026, 10, 10))
kiem("chay_canh_bao: kho rong -> ngay None, thong diep", kq4["ngay"] is None and kq4["thong_diep"] == "kho chưa có dữ liệu")
kq5 = bt.chay_canh_bao(lambda s: [], hom_nay=D(2026, 10, 10))
kiem("chay_canh_bao: run tra [] -> kho rong", kq5["ngay"] is None)
n0 = len(sql_log)
kiem("chay_canh_bao: ngay = hom nay -> loi", loi_bt(lambda: bt.chay_canh_bao(run_gia, "2026-10-10", hom_nay=D(2026, 10, 10))))
kiem("chay_canh_bao: ngay tuong lai -> loi, 0 cau SQL",
     loi_bt(lambda: bt.chay_canh_bao(run_gia, "2026-10-11", hom_nay=D(2026, 10, 10))) and len(sql_log) == n0)
kiem("ngay_hoat_dong: dem theo nha may, bo ngoai ky",
     bt.ngay_hoat_dong(rows, DN - dt.timedelta(days=4), DN) == {"FAC01": 5, "DJVN1": 5})
kiem("nha_may_co_san_luong: out NaN/None khong tinh",
     bt.nha_may_co_san_luong([dict(dong("FAC01", 1, DN), out_qty="NaN"), dict(dong("DJVN1", 1, DN), out_qty=None)], DN) == set())

# chay_do_nguong: ky phai qua kiem_ky (thang dong)
kiem("chay_do_nguong: thang mo -> loi",
     loi_bt(lambda: bt.chay_do_nguong(run_gia, [], "2026-10-01", "2026-10-09", hom_nay=D(2026, 10, 10))))
bg, tkg = bt.chay_do_nguong(lambda s: [dict(r, date=(dt.date.fromisoformat(r["date"]) - dt.timedelta(days=39)).isoformat())
                                       for r in rows], [], "2026-08-29", "2026-08-31", ["5"], hom_nay=D(2026, 10, 10))
kiem("chay_do_nguong: ung vien tu cham, so ngay 3 moi nha may",
     tkg["ung_vien"] >= 1 and bg[0]["nha_may"]["FAC01"]["so_ngay"] == 3 and bg[0]["nha_may"]["DJVN1"]["so_ngay"] == 3)

# ---------------------------------------------------------------- 7) CLI
d = tempfile.mkdtemp(prefix="b12b_")
try:
    out = io.StringIO()
    with redirect_stdout(out):
        rc = bt.main(["--canh-bao"], run=run_gia, hom_nay=D(2026, 10, 10))
    dong_ra = out.getvalue().strip().splitlines()
    kiem("CLI --canh-bao: rc 0, dung 1 dong CANH_BAO_SANG", rc == 0 and len(dong_ra) == 1
         and dong_ra[0].startswith("CANH_BAO_SANG: "))
    kiem("CLI --canh-bao: JSON doc lai duoc, tieng Viet khong escape",
         json.loads(dong_ra[0][len("CANH_BAO_SANG: "):])["ngay"] == "2026-10-09" and "không" in dong_ra[0])
    with redirect_stdout(io.StringIO()):
        kiem("CLI --canh-bao --nguong 4,5 -> rc 2", bt.main(["--canh-bao", "--nguong", "4,5"], run=run_gia) == 2)
        kiem("CLI --canh-bao --nguong abc -> rc 2", bt.main(["--canh-bao", "--nguong", "abc"], run=run_gia) == 2)
        kiem("CLI --canh-bao --ngay hong -> rc 2", bt.main(["--canh-bao", "--ngay", "09/10/2026"], run=run_gia,
                                                           hom_nay=D(2026, 10, 10)) == 2)
    p = os.path.join(d, "nhan.csv")
    with open(p, "wb") as f:
        f.write(BOM + (TD + "\n1,FAC01,2026-08-31,L1,dung_line_phut,22.93,Có\n").encode("utf-8"))
    out = io.StringIO()
    with redirect_stdout(out):
        rc = bt.main(["--do-nguong", p, "--tu", "2026-08-29", "--den", "2026-08-31", "--nguong", "5,30"],
                     run=lambda s: [dict(r, date=(dt.date.fromisoformat(r["date"]) - dt.timedelta(days=39)).isoformat())
                                    for r in rows], hom_nay=D(2026, 10, 10))
    t = out.getvalue()
    kiem("CLI --do-nguong: rc 0, in bang + NGUONG_CHON", rc == 0 and "| khong_san_luong | 5 |" in t and "NGUONG_CHON co_san_luong" in t
         and "NGUONG_CHON khong_san_luong" in t)
    with redirect_stdout(io.StringIO()):
        kiem("CLI --do-nguong thieu --tu -> rc 2", bt.main(["--do-nguong", p], run=run_gia) == 2)
        kiem("CLI --do-nguong file khong co -> rc 1",
             bt.main(["--do-nguong", os.path.join(d, "khong_co.csv"), "--tu", "2026-08-01", "--den", "2026-08-31"],
                     run=run_gia, hom_nay=D(2026, 10, 10)) == 1)
finally:
    shutil.rmtree(d)

print("%d/%d ca dung" % (ca - len(loi), ca))
if loi:
    print("HONG — %d loi" % len(loi))
    for e in loi:
        print("  SAI", e)
    sys.exit(1)
print("DAT — 0 loi")
