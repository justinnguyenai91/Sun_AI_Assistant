# -*- coding: utf-8 -*-
"""Kiem thu doc lap B07a (sun-tester) — ca pha app/dw/ten_goi.py tren du lieu GIA, khong DB / docker / LLM.

Chay:  python tests/test_ten_goi_tester.py      (tu thu muc Backend)
"""
import io
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import ten_goi as tg  # noqa: E402

fails = 0


def check(name, cond):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name)


def no_raise(name, fn):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        check("%s khong duoc nem loi (%r)" % (name, e), False)
        return None


# ------------------------------------------------------------------ 1. ma la / rong
check("line ma rong", no_raise("line rong", lambda: tg.bien_the_line("", "")) == [])
check("line ma None", no_raise("line None", lambda: tg.bien_the_line(None, None)) == [])
v = no_raise("line ma Han", lambda: tg.bien_the_line("라인01", "모터 라인")) or []
check("line ma Han khong sinh 'chuyen 1' sai (%s)" % v, "chuyền 1" not in v or "라인01".isascii())
check("line ma ky tu dac biet", no_raise("line dac biet", lambda: tg.bien_the_line("L-1/2", "X")) is not None)
check("may ma None", no_raise("may None", lambda: tg.bien_the_may(None, None, None)) == [])
check("may ma khong theo mau", not any("số" in x for x in tg.bien_the_may("TMS-012-0001-X", "A", "B")))
check("may so 000 -> so 0", "máy press số 0" in tg.bien_the_may("TMS-000-0001", "A", "Press"))
check("model rong", tg.bien_the_model("") == [] and tg.bien_the_model(None) == [])
check("model ma am / ky tu la", tg.bien_the_model("-RA1") == ["model -RA1"])
check("vat tu None", tg.bien_the_vat_tu(None, None) == [])
check("cong doan None", tg.bien_the_cong_doan(None, None) == [])
check("cong doan tram trung ten khac hoa", tg.bien_the_cong_doan("01", ["Bal", "BAL ", "bal"])[0] == "công đoạn bal")
check("ncc ten chi dau hieu cong ty -> chi ma", tg.bien_the_ncc("X1", "CO., LTD") == ["ncc X1"])
try:
    tg._bien_the({"loai": "kho", "code": "K1"})
    check("loai la phai nem ValueError", False)
except ValueError:
    pass

# ------------------------------------------------------------------ 2. dem tron tu voi ky tu regex
texts = [tg.khoa(t) for t in ["s/a hybrid [ipi90] hong", "c++ line", "line a.b", "line axb"]]
check("dem ten co ngoac vuong", tg.dem_xuat_hien("s/a hybrid [ipi90]", texts) == 1)
check("dem ten co dau cham khong khop dai dien", tg.dem_xuat_hien("line a.b", texts) == 1)
check("dem tieng Han", tg.dem_xuat_hien("모터", [tg.khoa("모터 라인 불량")]) == 1)
check("dem tieng Anh hoa thuong", tg.dem_xuat_hien("LINE CA01", [tg.khoa("line ca01 output")]) == 1)

# ------------------------------------------------------------------ 3. ten giong ten nguoi o NCC
for name in ("Nguyễn Thị Hoa", "TRAN VAN BINH", "Kim Min Su", "CÔNG TY TNHH NGUYỄN VĂN AN", "HKD Lê Văn Tám"):
    check("ten nguoi bi loc: %s" % name, tg.giong_ten_nguoi(name))
# ho kinh doanh / doanh nghiep tu nhan = ca nhan dang ky — co that trong kho (FAC01 node 148 "HỘ KINH DOANH TRẦN ...")
for name in ("HỘ KINH DOANH TRẦN NGỌC QUÝ", "DNTN Lê Văn Tám", "Doanh nghiệp tư nhân Phạm Văn Đồng"):
    check("ho kinh doanh / DNTN mang ten nguoi phai bi loc: %s" % name, tg.giong_ten_nguoi(name))
for name in ("SAMSUNG ELECTRONICS VIETNAM", "POSCO", "CTY TNHH DAECHANG RUBBER VIETNAM", ""):
    check("khong phai ten nguoi: %r" % name, not tg.giong_ten_nguoi(name))

# NCC ten nguoi khong lot ra o bat ky cot nao sau sinh + chon
nodes = [{"factory": "DJVN1", "loai": "NCC", "node_id": 1, "code": "P1", "name": "Trần Văn Bình", "freq": 999},
         {"factory": "DJVN1", "loai": "NCC", "node_id": 2, "code": "P2", "name": "CTY TNHH ABC VINA", "freq": 1}]
rows = tg.chon_dong(tg.sinh_ung_vien(nodes, ["ncc tran van binh giao tre"], []))
check("NCC ten nguoi khong ra du co trong chat", not any("binh" in tg.khoa(str(v)) for r in rows for v in r.values()))

# ------------------------------------------------------------------ 4. bang trong / q = 0
check("chon_o rong", tg.chon_o([], 8) == [])
check("chon_dong rong", tg.chon_dong([]) == [])
check("sinh rong", tg.sinh_ung_vien([], [], []) == [])
check("kiem_dong rong bao tong + 12 o", len(tg.kiem_dong([])) == 13)
one = tg.sinh_ung_vien([{"factory": "FAC01", "loai": "line", "node_id": 1, "code": "CA01", "name": "C", "freq": 1}], [], [])
check("chon_o q=0", tg.chon_o(one, 0) == [])
check("so am van xep", no_raise("freq am", lambda: tg.chon_o(tg.sinh_ung_vien(
    [{"factory": "FAC01", "loai": "line", "node_id": 1, "code": "CA01", "name": "C", "freq": -5}], [], []), 8)) != [])

# ------------------------------------------------------------------ 5. CSV: escape + injection (thu muc tam, tu xoa)
base = {"stt": 1, "nha_may": "FAC01", "loai": "NCC", "ma": "X1", "node_id": 1, "nguon": "tan_suat",
        "so_lan_dung": 1, "dung_sai": "", "sua_thanh": ""}
evil = [
    dict(base, ten_goi="ncc a, b", ten_danh_muc='ABC "VINA", LTD'),
    dict(base, ten_goi="ncc x", ten_danh_muc="dong 1\ndong 2"),
    dict(base, ten_goi="=HYPERLINK(\"http://x\",\"y\")", ten_danh_muc="=1+1"),
    dict(base, ten_goi="+SUM(A1)", ten_danh_muc="-2+3"),
    dict(base, ten_goi="ncc y", ten_danh_muc="\t=cmd"),
]
t = tempfile.mkdtemp(prefix="sun_test_ten_goi_tester_")
try:
    p = os.path.join(t, "x.csv")
    tg.ghi_csv(evil, p)
    back = tg.doc_csv(p)
    check("so dong giu nguyen khi co phay/ngoac kep/xuong dong", len(back) == len(evil))
    check("phay + ngoac kep doc lai nguyen", back[0]["ten_danh_muc"] == 'ABC "VINA", LTD' and back[0]["ten_goi"] == "ncc a, b")
    check("xuong dong doc lai nguyen", back[1]["ten_danh_muc"] == "dong 1\ndong 2")
    check("cot ma giu nguyen sau ghi/doc (kiem_db so ma)", all(r["ma"] == "X1" for r in back))
    # CSV injection: o bat dau bang = + - @ tab phai bi vo hieu (vd tien to ') truoc khi Excel mo
    raw = open(p, encoding="utf-8-sig", newline="").read()
    cells = [c for ln in raw.splitlines() for c in ln.split(",")]
    danger = [c for c in cells if c.lstrip('"')[:1] in ("=", "+", "-", "@", "\t")]
    check("CSV injection: khong o nao bat dau bang = + - @ tab (%s)" % danger[:3], not danger)
finally:
    shutil.rmtree(t)

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
