# -*- coding: utf-8 -*-
"""Kiem thu doc lap B07a vong 5 (sun-tester) — --kiem / --tu-khoa-file / doi so, KHONG DB / docker / LLM.

doc_danh_muc va kiem_db bi thay bang ham gia; moi file ghi trong mkdtemp va xoa qua dung bien do.
Chay:  python tests/test_ten_goi_tester_v2.py      (tu thu muc Backend)
"""
import csv
import io
import json
import logging
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import ten_goi as tg  # noqa: E402

logging.disable(logging.CRITICAL)
fails = 0
CSV_THAT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "docs", "ten-goi", "ung-vien-B07.csv"))


def check(name, cond):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name)


def run_kiem(path, mo_ho=True):
    """main --kiem voi danh muc gia rong; kiem_mo_ho that (mo_ho=True) hoac bo qua. Tra ve rc hoac 'EXC ...'."""
    tg.doc_danh_muc = lambda: []
    tg.kiem_db = lambda rows: []
    km = tg.kiem_mo_ho
    if not mo_ho:
        tg.kiem_mo_ho = lambda rows, toan_bo: []
    try:
        return tg.main(["--kiem", path])
    except SystemExit as e:
        return "EXIT %s" % e.code
    except Exception as e:  # noqa: BLE001
        return "EXC %s" % type(e).__name__
    finally:
        tg.kiem_mo_ho = km


def ghi(path, cols, rows, enc="utf-8-sig"):
    with open(path, "w", encoding=enc, newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            w.writerow([r.get(c, "") for c in cols])


base_rows = tg.doc_csv(CSV_THAT)
nodes = [{"factory": "FAC01", "loai": "line", "node_id": 21, "code": "BA00", "name": "BASE", "freq": 1}]


def tu_khoa(d):
    for n in nodes:
        n.pop("chon", None)
    return tg.sinh_ung_vien(nodes, [], [], nodes, tg.loc_da_khop(d, nodes))


t = tempfile.mkdtemp(prefix="sun_test_ten_goi_v2_")
try:
    # ------------------------------------------------------------ 0. doi so CLI (dang dat)
    for argv in ([], ["--xuat", "a", "--kiem", "b"], ["--kiem", "a", "--tu-khoa", "FAC01=raw_tms_20260930"],
                 ["--xuat", "a", "--tu-khoa", "x", "--tu-khoa-file", "y"]):
        try:
            tg.main(argv)
            check("doi so sai phai thoat 2: %s" % argv, False)
        except SystemExit as e:
            check("doi so sai phai thoat 2: %s" % argv, e.code == 2)

    # ------------------------------------------------------------ 1. file goc qua kiem hinh dang
    p = os.path.join(t, "goc.csv")
    ghi(p, tg.COLUMNS, base_rows)
    check("file goc (bo kiem mo ho) qua kiem", run_kiem(p, mo_ho=False) == 0)

    # ------------------------------------------------------------ 2. --kiem: file hong -> rc 1, khong traceback
    check("kiem file khong ton tai -> rc 1, khong nem", run_kiem(os.path.join(t, "khong_co.csv")) == 1)
    p = os.path.join(t, "utf16.csv")
    with open(p, "w", encoding="utf-16", newline="") as f:
        f.write(open(CSV_THAT, encoding="utf-8-sig").read())
    check("kiem file UTF-16 (Excel 'Unicode Text') -> rc 1, khong nem", run_kiem(p) == 1)
    p = os.path.join(t, "cp1258.csv")
    with open(p, "wb") as f:
        f.write(b"stt,nha_may,loai\r\n1,FAC01,m\xe1y\r\n")
    check("kiem file ma hoa ANSI -> rc 1, khong nem", run_kiem(p) == 1)
    p = os.path.join(t, "thieu_loai.csv")
    ghi(p, [c for c in tg.COLUMNS if c != "loai"], base_rows)
    check("kiem thieu cot loai -> rc 1, khong nem KeyError", run_kiem(p) == 1)
    r2 = [dict(r) for r in base_rows]
    r2[0]["node_id"] = "abc"
    p = os.path.join(t, "node_chu.csv")
    ghi(p, tg.COLUMNS, r2)
    check("kiem node_id khong phai so -> rc 1, khong nem ValueError", run_kiem(p) == 1)

    # ------------------------------------------------------------ 3. --kiem: hong ma kiem hien cho qua
    p = os.path.join(t, "bo_2_cot.csv")
    ghi(p, tg.COLUMNS[:-2], base_rows)
    check("kiem thieu cot dung_sai/sua_thanh -> rc 1", run_kiem(p, mo_ho=False) == 1)
    p = os.path.join(t, "them_cot.csv")
    ghi(p, tg.COLUMNS + ["x"], base_rows)
    check("kiem them cot la -> rc 1", run_kiem(p, mo_ho=False) == 1)
    r2 = [dict(r) for r in base_rows]
    r2[1]["ten_danh_muc"] = "=cmd|' /C calc'!A0"
    p = os.path.join(t, "inj.csv")
    ghi(p, tg.COLUMNS, r2)  # ghi tho, KHONG qua boc_o
    check("kiem o '=cmd' chua boc tren dia -> rc 1", run_kiem(p, mo_ho=False) == 1)
    r2 = [dict(r) for r in base_rows]
    r2[0]["nguon"] = "bia_dat"
    p = os.path.join(t, "nguon.csv")
    ghi(p, tg.COLUMNS, r2)
    check("kiem nguon ngoai {go_tay,mo_ho,chon,chat,eval,tan_suat} -> rc 1", run_kiem(p, mo_ho=False) == 1)
    p = os.path.join(t, "trung.csv")
    ghi(p, tg.COLUMNS, base_rows + [dict(base_rows[0])])
    check("kiem dong trung lap (cung nha_may/loai/ten_goi/node_id) -> rc 1", run_kiem(p, mo_ho=False) == 1)

    # ------------------------------------------------------------ 4. --tu-khoa-file sua tay / hong
    g = tu_khoa({"FAC01": {"base": {"hien": "BASE", "keys": {"password": 5}}}})
    check("tu-khoa-file: khoa tham so cam (password) khong duoc dem chon (chon=%s)" % nodes[0].get("chon"),
          not nodes[0].get("chon"))
    g = tu_khoa({"FAC01": {"base": {"hien": "BASE", "keys": {"userName": 5}}}})
    check("tu-khoa-file: khoa userName (TU_KHOA_NAME_CAM) khong thanh go_tay",
          not any(x["tu_khoa"] for x in g))
    g = tu_khoa({"FAC01": {"base": {"hien": "BASE", "keys": {"searchKeyword": -5}}}})
    check("tu-khoa-file: so lan am khong thanh nhom go_tay", not any(x["tu_khoa"] for x in g))
    for name, d in (("thieu keys", {"FAC01": {"base": {"hien": "BASE"}}}), ("gia tri la chuoi", {"FAC01": {"base": "x"}})):
        p = os.path.join(t, "tk.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f)
        try:
            tu_khoa(tg.doc_tu_khoa_tam(p))
            check("tu-khoa-file %s phai bao ValueError" % name, False)
        except ValueError:
            pass
        except Exception as e:  # noqa: BLE001
            check("tu-khoa-file %s phai bao ValueError, nhan %s" % (name, type(e).__name__), False)
    p = os.path.join(t, "rong.json")
    open(p, "w").close()
    try:
        tg.doc_tu_khoa_tam(p)
        check("tu-khoa-file rong phai bao loi", False)
    except ValueError:  # JSONDecodeError la ValueError
        pass

    # ------------------------------------------------------------ 5. --tu-khoa: nha may lap lai
    try:
        tg.phan_tich_raw("FAC01=raw_tms_20260930,FAC01=raw_tms_20261001")
        check("--tu-khoa lap FAC01 hai lan phai bao loi (dang ghi de im lang)", False)
    except ValueError:
        pass

    # ------------------------------------------------------------ 6. boc / mo o: khu hoi
    for v in ("=1", "'=1", "'", "''", "-", "@a", "\r=1", "+", "\t", "x", ""):
        check("boc/mo khu hoi %r" % v, tg.mo_o(tg.boc_o(v)) == v)
finally:
    shutil.rmtree(t)

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
