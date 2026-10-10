# -*- coding: utf-8 -*-
"""B10b-2a — truy_vet (thuan, khong DB): kiem dau vao (ma rong / khoang trang / dai / Cc / Cs / khong phai chuoi, nha
may la / None, tran sai) -> loi TRUOC SQL; nguoc / xuoi tren kho gia (run gia mo phong dung nghia tung cau SQL): nhan
khong ton tai, nhan chi o nha may kia, id trung hai nha may, nhan khong co PO -> "khong noi duoc" kem ly do, PO vuot
tran -> bi_cat, lo dung o nhieu PO, do chac (thang / qua_po / theo_vat_tu), NCC theo vat tu; SQL tinh: moi bang kg_*
loc factory = $1, moi LIMIT la $n, so $n = so tham so, gia tri nguoi dung khong bao gio nam trong SQL; dot bien bo loc
nha may / bo tran / dao chieu canh bi bo kiem bat.

Chay:  python tests/test_truy_vet.py   (tu thu muc Backend). Khong DB / Groq / MES.
"""
import datetime as dt
import io
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import truy_vet as tv  # noqa: E402

fails = 0
n_checks = 0
D = dt.date


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def raises(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except tv.TruyVetError:
        return True
    return False


# ----------------------------------------------------------------------------- kho gia
class Kho:
    """Mo phong dung nghia tung cau SQL cua truy_vet tren bang Python. Nhan dien cau qua chinh ham sql_* (goi lai moi
    lan -> monkeypatch ham van nhan ra). Ghi lai (sql, params) cua moi lan goi."""

    def __init__(self):
        self.tt_n, self.tt_e, self.dm_n, self.dm_e = [], [], [], []
        self.calls = []

    def run(self, sql, params):
        self.calls.append((sql, list(params)))
        m = {tv.sql_tim_nhan("code"): self._tim_code, tv.sql_tim_nhan("lot_no"): self._tim_lot,
             tv.sql_po_cua_nhan_sp(): self._po_sp, tv.sql_po_cua_nhan_vt(): self._po_vt,
             tv.sql_po_info(): self._po_info, tv.sql_po_dm(): self._po_dm, tv.sql_nhan_vt_cua_po(): self._vt_po,
             tv.sql_vat_tu_cua_po(): self._mat_po, tv.sql_ncc_cua_vat_tu(): self._ncc, tv.sql_nhan_sp_cua_po():
             self._sp_po}
        if sql not in m:
            raise AssertionError("SQL la: %s" % sql[:120])
        return m[sql](*params)

    def ntt(self, f, t, i, code, state="RUNNING", lot=None):
        self.tt_n.append((f, t, i, code, state, lot))

    def ett(self, f, st, si, rel, dt_, di, n=1, d0=None, d1=None):
        self.tt_e.append((f, st, si, rel, dt_, di, n, d0, d1))

    def ndm(self, f, t, i, code, name=None, state="RUNNING"):
        self.dm_n.append((f, t, i, code, name, state))

    def edm(self, f, st, si, rel, dt_, di, n=1, d0=None, d1=None):
        self.dm_e.append((f, st, si, rel, dt_, di, n, d0, d1))

    def _tt(self, f, t, i):
        r = sorted((x[3], x[4], x[5] or "") for x in self.tt_n if x[0] == f and x[1] == t and x[2] == i)
        return (r[0][0], r[0][1], r[0][2] or None) if r else (None, None, None)

    def _dm(self, f, t, i):
        r = sorted((x[3], x[4] or "", x[5]) for x in self.dm_n if x[0] == f and x[1] == t and x[2] == i)
        return (r[0][0], r[0][1] or None, r[0][2]) if r else (None, None, None)

    def _tim(self, f, t, ma, lim, k):
        ids = sorted({x[2] for x in self.tt_n if x[0] == f and x[1] == t and x[k] == ma})
        return [(i,) + self._tt(f, t, i) for i in ids][:lim]

    def _tim_code(self, f, t, ma, lim):
        return self._tim(f, t, ma, lim, 3)

    def _tim_lot(self, f, t, ma, lim):
        return self._tim(f, t, ma, lim, 5)

    def _e(self, f, st, rel, dt_):
        return [x for x in self.tt_e if x[0] == f and x[1] == st and x[3] == rel and x[4] == dt_]

    def _po_sp(self, f, ids, lim):
        g = {}
        for x in self._e(f, "nhan_sp", tv.REL_SP_PO, "po"):
            if x[2] in ids:
                g[(x[5], x[2])] = min(d for d in (g.get((x[5], x[2])), x[7]) if d) if x[7] else g.get((x[5], x[2]))
        return [(k[0], k[1], v) for k, v in sorted(g.items())][:lim]

    def _po_vt(self, f, ids, lim):
        g = {}
        for x in self._e(f, "po", tv.REL_PO_VT, "nhan_vt"):
            if x[5] in ids:
                a = g.setdefault(x[2], [set(), 0, [], []])
                a[0].add(x[5])
                a[1] += x[6]
                a[2].append(x[7])
                a[3].append(x[8])
        return [(k, len(a[0]), a[1], min(a[2]), max(a[3])) for k, a in sorted(g.items())][:lim]

    def _po_info(self, f, ids):
        return [(i,) + self._dm(f, "po", i) for i in sorted(ids)]

    def _po_dm(self, f, ids, lim):
        s = sorted({(x[3], x[2], x[5], x[4]) for x in self.dm_e if x[0] == f and x[1] == "po" and x[2] in ids
                    and (x[3], x[4]) in ((tv.REL_PO_LINE, "line"), (tv.REL_PO_MODEL, "material"))})
        return [(si, rel, di) + self._dm(f, t, di) for rel, si, di, t in s][:lim]

    def _vt_po(self, f, ids, lim):
        g = {}
        for x in self._e(f, "po", tv.REL_PO_VT, "nhan_vt"):
            if x[2] in ids:
                a = g.setdefault((x[2], x[5]), [0, [], []])
                a[0] += x[6]
                a[1].append(x[7])
                a[2].append(x[8])
        r = [(k[0], k[1]) + tuple(self._tt(f, "nhan_vt", k[1])[j] for j in (0, 2, 1)) + (a[0], min(a[1]), max(a[2]))
             for k, a in g.items()]
        return sorted(r, key=lambda x: (x[0], x[2] or "", x[1]))[:lim]

    def _mat_po(self, f, ids, lim):
        vt = {x[5] for x in self._e(f, "po", tv.REL_PO_VT, "nhan_vt") if x[2] in ids}
        g = {}
        for x in self._e(f, "nhan_vt", tv.REL_VT_LA, "material"):
            if x[2] in vt:
                g.setdefault(x[5], set()).add(x[2])
        r = [(k, len(v)) + self._dm(f, "material", k) for k, v in g.items()]
        return sorted(r, key=lambda x: (x[2] or "", x[0]))[:lim]

    def _ncc(self, f, ids, lim):
        g = {}
        for x in self.dm_e:
            if x[0] == f and x[1] == "partner" and x[3] == tv.REL_NCC and x[4] == "material" and x[5] in ids:
                a = g.setdefault((x[5], x[2]), [0, [], []])
                a[0] += x[6]
                a[1].append(x[7])
                a[2].append(x[8])
        r = [(k[0], k[1]) + self._dm(f, "partner", k[1]) + (a[0], min(a[1]), max(a[2])) for k, a in g.items()]
        return sorted(r, key=lambda x: (x[0], x[2] or "", x[1]))[:lim]

    def _sp_po(self, f, ids, lim):
        g = {}
        for x in self._e(f, "nhan_sp", tv.REL_SP_PO, "po"):
            if x[5] in ids:
                g[(x[5], x[2])] = x[7]
        r = [(k[0], k[1]) + self._tt(f, "nhan_sp", k[1])[:2] + (v,) for k, v in g.items()]
        return sorted(r, key=lambda x: (x[0], x[2] or "", x[1]))[:lim]


def kho_mau():
    k = Kho()
    d1, d2 = D(2026, 9, 10), D(2026, 9, 12)
    for f, pfx in (("FAC01", ""), ("DJVN1", "DJ")):
        k.ndm(f, "po", 500, pfx + "PO1")
        k.ndm(f, "po", 501, pfx + "PO2", state="HIDDEN")
        k.ndm(f, "line", 1, pfx + "L01")
        k.ndm(f, "line", 2, pfx + "L02")
        k.ndm(f, "material", 40, pfx + "M1", "vat tu 1")
        k.ndm(f, "material", 41, pfx + "M2")
        k.ndm(f, "material", 42, pfx + "MOD")
        k.ndm(f, "partner", 60, pfx + "PT60", "NCC A")
        k.edm(f, "po", 500, tv.REL_PO_LINE, "line", 1)
        k.edm(f, "po", 500, tv.REL_PO_MODEL, "material", 42)
        k.edm(f, "partner", 60, tv.REL_NCC, "material", 40, 3 if f == "FAC01" else 99, d1, d1)
    # FAC01
    k.ndm("FAC01", "partner", 61, "PT61", "NCC B")
    k.edm("FAC01", "po", 501, tv.REL_PO_LINE, "line", 2)
    k.edm("FAC01", "partner", 61, tv.REL_NCC, "material", 41, 1, d2, d2)
    k.edm("FAC01", "partner", 61, tv.REL_NCC, "material", 41, 2, d1, d1)
    for i, c in ((1, "SP1"), (2, "SP2"), (3, "SPDUP"), (4, "SPDUP")):
        k.ntt("FAC01", "nhan_sp", i, c)
    k.ett("FAC01", "nhan_sp", 1, tv.REL_SP_PO, "po", 500, 1, D(2026, 10, 1), D(2026, 10, 1))
    k.ett("FAC01", "nhan_sp", 3, tv.REL_SP_PO, "po", 500, 1, D(2026, 10, 1), D(2026, 10, 1))
    k.ett("FAC01", "nhan_sp", 4, tv.REL_SP_PO, "po", 501, 1, D(2026, 10, 2), D(2026, 10, 2))
    for i in range(10, 20):
        k.ntt("FAC01", "nhan_sp", i, "S%d" % i)
        k.ett("FAC01", "nhan_sp", i, tv.REL_SP_PO, "po", 500, 1, D(2026, 10, 1), D(2026, 10, 1))
    k.ntt("FAC01", "nhan_vt", 9001, "VT1", lot="LOTA")
    k.ntt("FAC01", "nhan_vt", 9002, "VT2", lot="LOTA")
    k.ntt("FAC01", "nhan_vt", 9003, "VT3")
    k.ett("FAC01", "po", 500, tv.REL_PO_VT, "nhan_vt", 9001, 1, d1, d1)
    k.ett("FAC01", "po", 500, tv.REL_PO_VT, "nhan_vt", 9001, 2, d2, d2)
    k.ett("FAC01", "po", 501, tv.REL_PO_VT, "nhan_vt", 9001, 1, d2, d2)
    k.ett("FAC01", "po", 500, tv.REL_PO_VT, "nhan_vt", 9002, 1, d1, d1)
    k.ett("FAC01", "po", 500, tv.REL_PO_VT, "nhan_vt", 9003, 1, d1, d1)
    k.ett("FAC01", "nhan_vt", 9001, tv.REL_VT_LA, "material", 40, 1, d1, None)
    k.ett("FAC01", "nhan_vt", 9002, tv.REL_VT_LA, "material", 40, 1, d1, None)
    k.ett("FAC01", "nhan_vt", 9003, tv.REL_VT_LA, "material", 41, 1, d1, None)
    # DJVN1: CUNG id 1 / 9001 / PO 500 voi ma khac; nhan 50 chi co o DJVN
    k.ntt("DJVN1", "nhan_sp", 1, "DJ1")
    k.ntt("DJVN1", "nhan_sp", 50, "CHIDJ")
    k.ett("DJVN1", "nhan_sp", 1, tv.REL_SP_PO, "po", 500, 1, D(2026, 9, 1), D(2026, 9, 1))
    k.ett("DJVN1", "nhan_sp", 50, tv.REL_SP_PO, "po", 500, 1, D(2026, 9, 1), D(2026, 9, 1))
    k.ntt("DJVN1", "nhan_vt", 9001, "DJVT", lot="LOTA")
    k.ett("DJVN1", "po", 500, tv.REL_PO_VT, "nhan_vt", 9001, 5, d1, d1)
    k.ett("DJVN1", "nhan_vt", 9001, tv.REL_VT_LA, "material", 40, 1, d1, None)
    return k


# ----------------------------------------------------------------------------- dau vao
def dau_vao():
    def no_run(sql, params):
        raise AssertionError("run khong duoc goi khi dau vao sai")

    xau_ma = ("", " ", "\t", "　 ", "A" * 101, "A\x00", "\x00", "A\nB", "A\tB", "\x1b[31m", "A\x7f", "A\x85",
              "A\ud800", None, 123, 1.5, True, b"SP1", ["SP1"], ("SP1",))
    for m in xau_ma:
        check("nguoc: label_no xau %r -> loi truoc SQL" % (m,), raises(tv.nguoc, "FAC01", m, no_run))
        check("xuoi: lot_no xau %r -> loi truoc SQL" % (m,), raises(tv.xuoi, "FAC01", no_run, lot_no=m)
              if m is not None else True)
        check("xuoi: label_no xau %r -> loi truoc SQL" % (m,), raises(tv.xuoi, "FAC01", no_run, label_no=m)
              if m is not None else True)
    for f in (None, "", "fac01", "FAC02", "TMS", "DJVN", " FAC01", "FAC01 ", 1, b"FAC01", ["FAC01"]):
        check("nha may la %r -> loi truoc SQL" % (f,), raises(tv.nguoc, f, "SP1", no_run)
              and raises(tv.xuoi, f, no_run, lot_no="LOTA"))
    for t in (0, -1, tv.TRAN_TOI_DA + 1, 10 ** 30, 1.0, "5", None, True, False):
        check("tran sai %r -> loi truoc SQL" % (t,), raises(tv.nguoc, "FAC01", "SP1", no_run, tran=t)
              and raises(tv.xuoi, "FAC01", no_run, lot_no="LOTA", tran=t))
    check("xuoi: thieu ca hai / co ca hai lot_no + label_no -> loi",
          raises(tv.xuoi, "FAC01", no_run) and raises(tv.xuoi, "FAC01", no_run, lot_no="A", label_no="B"))
    # Ma hop le co ky tu la / khoang trang dau-cuoi: KHONG strip, di nguyen qua $n
    for m in ("A" * 100, " SP1", "SP1 ", " SP1", "모델", "Mẫu", "a'b", "a\\b", "$1", "%s%d", "' OR '1'='1",
              "\u200bSP1", "\ufeffSP1", "SP\u200d1", "\u202eSP1", "SP1\ufffd", "\uff33\uff30\uff11"):
        k = kho_mau()
        o = tv.nguoc("FAC01", m, k.run)
        check("ma la %r hop le: di qua $n nguyen van, khong tim thay" % (m[:20],),
              o["trang_thai"] == "khong_tim_thay" and k.calls[0][1][2] == m
              and all(m not in s or m in ("$1",) for s, _ in k.calls))
    check("ca hai nha may hop le", all(tv.kiem(f, "X") == (f, "X", tv.TRAN_MAC_DINH) for f in ("FAC01", "DJVN1")))


# ----------------------------------------------------------------------------- nguoc / xuoi
def nghiep_vu():
    k = kho_mau()
    o = tv.nguoc("FAC01", "SP1", k.run)
    check("nguoc SP1: ok, 1 nhan, PO 500 PO1 thang %s" % o["po"],
          o["trang_thai"] == "ok" and [x["id"] for x in o["nhan_sp"]["nut"]] == [1]
          and [(x["id"], x["code"], x["nhan_sp_id"]) for x in o["po"]["nut"]] == [(500, "PO1", 1)]
          and o["po"]["do_chac"] == "thang" == bc.KG_TT_REL_DO_CHAC[o["po"]["rel"]]
          and o["po"]["rel"] == "nhan_sp_thuoc_po")
    check("nguoc SP1: line L01 / model MOD thang",
          [(x["po_id"], x["code"]) for x in o["line"]["nut"]] == [(500, "L01")]
          and [(x["po_id"], x["code"]) for x in o["model"]["nut"]] == [(500, "MOD")]
          and o["line"]["do_chac"] == o["model"]["do_chac"] == "thang"
          and not o["line"]["bi_cat"] and not o["model"]["bi_cat"])
    check("nguoc SP1: nhan VT da xuat cho PO 500 (9001 gop 2 ngay 3 luot) qua_po %s" % o["nhan_vt"]["nut"],
          [(x["id"], x["code"], x["lot_no"], x["so_luot_xuat"], x["ngay_dau"], x["ngay_cuoi"])
           for x in o["nhan_vt"]["nut"]]
          == [(9001, "VT1", "LOTA", 3, D(2026, 9, 10), D(2026, 9, 12)), (9002, "VT2", "LOTA", 1, D(2026, 9, 10),
                                                                         D(2026, 9, 10)),
              (9003, "VT3", None, 1, D(2026, 9, 10), D(2026, 9, 10))]
          and o["nhan_vt"]["do_chac"] == "qua_po" and "KHONG phai lo lap" in o["nhan_vt"]["ghi_chu"]
          and o["lo"] == ["LOTA"] and o["lo_bi_cat"] is False)
    check("nguoc SP1: vat tu M1 (2 nhan) / M2 (1) thang; NCC theo vat tu %s" % o["ncc"]["nut"],
          [(x["code"], x["so_nhan_vt"]) for x in o["vat_tu"]["nut"]] == [("M1", 2), ("M2", 1)]
          and o["vat_tu"]["do_chac"] == "thang"
          and [(x["material_id"], x["code"], x["so_dong_nhap"], x["ngay_dau"], x["ngay_cuoi"])
               for x in o["ncc"]["nut"]]
          == [(40, "PT60", 3, D(2026, 9, 10), D(2026, 9, 10)), (41, "PT61", 3, D(2026, 9, 10), D(2026, 9, 12))]
          and o["ncc"]["do_chac"] == "theo_vat_tu" and "theo vat tu, khong theo lo" in o["ncc"]["ghi_chu"])
    # id trung hai nha may: DJVN nhan 1 -> PO 500 DJVN (ma DJ*), khong lan sang FAC01
    o = tv.nguoc("DJVN1", "DJ1", k.run)
    check("nguoc DJVN DJ1 (id 1 trung FAC01): chi du lieu DJVN %s" % o["nhan_vt"]["nut"],
          o["trang_thai"] == "ok" and [x["code"] for x in o["po"]["nut"]] == ["DJPO1"]
          and [(x["id"], x["code"], x["so_luot_xuat"]) for x in o["nhan_vt"]["nut"]] == [(9001, "DJVT", 5)]
          and [x["code"] for x in o["vat_tu"]["nut"]] == ["DJM1"]
          and [(x["code"], x["so_dong_nhap"]) for x in o["ncc"]["nut"]] == [("DJPT60", 99)]
          and [x["code"] for x in o["line"]["nut"]] == ["DJL01"])
    check("moi cau SQL deu nhan dung nha may o $1",
          all(p[0] == "DJVN1" for _, p in k.calls[-7:]) and all(p[0] in ("FAC01", "DJVN1") for _, p in k.calls))
    for f, m in (("FAC01", "CHIDJ"), ("DJVN1", "SP1"), ("FAC01", "DJ1"), ("FAC01", "KHONGCO")):
        o = tv.nguoc(f, m, k.run)
        check("nhan %s khong co o %s (du co o nha may kia) -> khong_tim_thay, khong nhac nha may kia %s"
              % (m, f, o["ly_do"]), o["trang_thai"] == "khong_tim_thay" and "po" not in o
              and f in o["ly_do"] and ("DJVN1" if f == "FAC01" else "FAC01") not in o["ly_do"])
    o = tv.nguoc("FAC01", "SP2", k.run)
    check("nguoc SP2 khong canh PO -> khong_noi_duoc kem ly do, khong buoc sau",
          o["trang_thai"] == "khong_noi_duoc" and o["ly_do"] == tv.LY_DO_KHONG_PO and "nhan_vt" not in o
          and "khong suy" in o["ly_do"])
    o = tv.nguoc("FAC01", "VT1", k.run)
    check("nguoc bang ma nhan VT -> khong_tim_thay + goi y truy xuoi", o["trang_thai"] == "khong_tim_thay"
          and "nhan VAT TU" in o["ly_do"])
    o = tv.nguoc("FAC01", "SPDUP", k.run)
    check("ma nhan trung 2 nut -> truy ca hai PO 500 / 501",
          [(x["nhan_sp_id"], x["id"]) for x in o["po"]["nut"]] == [(3, 500), (4, 501)]
          and [(x["po_id"], x["code"]) for x in o["line"]["nut"]] == [(500, "L01"), (501, "L02")]
          and [x["code"] for x in o["po"]["nut"]] == ["PO1", "PO2"])
    o = tv.nguoc("FAC01", "SPDUP", k.run, tran=1)
    check("ma nhan trung, tran 1 -> nhan_sp bi_cat + ghi chu", o["nhan_sp"]["bi_cat"]
          and [x["id"] for x in o["nhan_sp"]["nut"]] == [3] and any("chi truy 1" in x for x in o["ghi_chu"]))
    o = tv.nguoc("FAC01", "SP1", k.run, tran=2)
    check("tran 2: nhan VT bi cat (3 > 2), lo_bi_cat, vat tu van du (tinh tren moi nhan cua PO)",
          o["nhan_vt"]["bi_cat"] and len(o["nhan_vt"]["nut"]) == 2 and o["lo_bi_cat"]
          and o["nhan_vt"]["tran"] == 2 and [x["code"] for x in o["vat_tu"]["nut"]] == ["M1", "M2"])
    # tran + 1 di vao LIMIT $n
    k.calls = []
    tv.nguoc("FAC01", "SP1", k.run, tran=7)
    lims = [p[-1] for s, p in k.calls if "LIMIT $" in s]
    check("LIMIT = tran + 1 (line/model 2 x tran + 1) %s" % lims,
          lims and all(x in (8, 15, 1) for x in lims) and 15 in lims)

    # ---- xuoi
    o = tv.xuoi("FAC01", k.run, lot_no="LOTA")
    check("xuoi lo LOTA: 2 nhan VT, 2 PO (lo dung o nhieu PO) qua_po %s" % o["po"]["nut"],
          o["trang_thai"] == "ok" and [x["id"] for x in o["nhan_vt"]["nut"]] == [9001, 9002]
          and [(x["id"], x["code"], x["so_nhan_vt"], x["so_luot_xuat"]) for x in o["po"]["nut"]]
          == [(500, "PO1", 2, 4), (501, "PO2", 1, 1)] and o["po"]["do_chac"] == "qua_po"
          and "KHONG phai lo lap" in o["po"]["ghi_chu"])
    check("xuoi lo LOTA: moi nhan SP cua PO 500 / 501 (13 nhan) thang",
          [(x["po_id"], x["id"]) for x in o["nhan_sp"]["nut"]]
          == [(500, i) for i in range(10, 20)] + [(500, 1), (500, 3), (501, 4)]
          and o["nhan_sp"]["do_chac"] == "thang" and not o["nhan_sp"]["bi_cat"])
    o = tv.xuoi("FAC01", k.run, lot_no="LOTA", tran=5)
    check("xuoi PO co nhieu nhan hon tran 5 -> bi_cat, dung 5 nut",
          o["nhan_sp"]["bi_cat"] and len(o["nhan_sp"]["nut"]) == 5 and o["nhan_sp"]["tran"] == 5)
    o = tv.xuoi("FAC01", k.run, label_no="VT3")
    check("xuoi nhan VT3 (khong lo) -> PO 500", [x["id"] for x in o["po"]["nut"]] == [500]
          and o["nhan_vt"]["nut"][0]["lot_no"] is None)
    o = tv.xuoi("DJVN1", k.run, lot_no="LOTA")
    check("xuoi DJVN LOTA: chi nhan 9001 DJVN -> PO 500 DJVN -> nhan DJ1 / CHIDJ",
          [x["code"] for x in o["nhan_vt"]["nut"]] == ["DJVT"]
          and [(x["id"], x["code"], x["so_luot_xuat"]) for x in o["po"]["nut"]] == [(500, "DJPO1", 5)]
          and [x["code"] for x in o["nhan_sp"]["nut"]] == ["CHIDJ", "DJ1"])
    o = tv.xuoi("FAC01", k.run, label_no="SP1")
    check("xuoi bang ma nhan SP -> khong_tim_thay + goi y truy nguoc",
          o["trang_thai"] == "khong_tim_thay" and "nhan SP" in o["ly_do"])
    o = tv.xuoi("FAC01", k.run, lot_no="KHONGCO")
    check("xuoi lo khong co -> khong_tim_thay", o["trang_thai"] == "khong_tim_thay" and "nhan_sp" not in o)
    k.ntt("FAC01", "nhan_vt", 9999, "MOCOI", lot="LMC")
    o = tv.xuoi("FAC01", k.run, lot_no="LMC")
    check("xuoi nhan VT khong canh PO -> khong_noi_duoc", o["trang_thai"] == "khong_noi_duoc" and o["ly_do"])
    # Gia tri tu driver dang chuoi (psql -A) van doc dung
    k2 = kho_mau()

    def run_str(sql, params):
        return [tuple("" if v is None else str(v) for v in r) for r in k2.run(sql, params)]

    a, b = tv.nguoc("FAC01", "SP1", run_str), tv.nguoc("FAC01", "SP1", kho_mau().run)
    check("driver tra chuoi ('' = NULL) -> ket qua y het", a == b)


# ----------------------------------------------------------------------------- SQL tinh
def bo_kiem_sql(sql, n_tham_so, co_limit=True):
    """Loi tim thay (rong = sach): moi bang kg_* co bi danh phai loc <bi danh>.factory = $1::text, so $n lon nhat =
    n_tham_so, LIMIT phai la $n, khong LIMIT so cung."""
    loi = []
    for bang, a in re.findall(r"\bcore\.(kg_\w+) (\w+)", sql):
        if "%s.factory = $1::text" % a not in sql:
            loi.append("%s %s khong loc nha may" % (bang, a))
    so = [int(x) for x in re.findall(r"\$(\d+)", sql)]
    if not so or max(so) != n_tham_so:
        loi.append("so $n %s != %d" % (sorted(set(so)), n_tham_so))
    if co_limit and not re.search(r"LIMIT \$\d+::int$", sql):
        loi.append("khong co LIMIT $n o cuoi")
    # LIMIT 1 cua LATERAL tra ma nut (mot nut / khoa) la hop le; moi LIMIT so khac la tran cung
    if re.search(r"LIMIT (?!1\) )\d", sql):
        loi.append("LIMIT so cung")
    return loi


CAU = (("tim code", lambda v=tv.V: tv.sql_tim_nhan("code", v), 4, True),
       ("tim lot", lambda v=tv.V: tv.sql_tim_nhan("lot_no", v), 4, True),
       ("po<-sp", tv.sql_po_cua_nhan_sp, 3, True), ("po<-vt", tv.sql_po_cua_nhan_vt, 3, True),
       ("po info", tv.sql_po_info, 2, False), ("po dm", tv.sql_po_dm, 3, True),
       ("vt<-po", tv.sql_nhan_vt_cua_po, 3, True), ("mat<-po", tv.sql_vat_tu_cua_po, 3, True),
       ("ncc", tv.sql_ncc_cua_vat_tu, 3, True), ("sp<-po", tv.sql_nhan_sp_cua_po, 3, True))


def sql_tinh():
    for ten, f, np_, lim in CAU:
        s = f()
        check("SQL %s sach %s" % (ten, bo_kiem_sql(s, np_, lim)), bo_kiem_sql(s, np_, lim) == [])
        check("SQL %s chi doc (SELECT, khong ;)" % ten, s.startswith("SELECT ") and ";" not in s
              and not re.search(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|GRANT|TRUNCATE)\b", s))
        check("SQL %s doi schema duoc (v=)" % ten, "core." not in _v(f, "tv_x") and "tv_x.kg_" in _v(f, "tv_x"))
    check("cot tim la -> loi", raises(tv.sql_tim_nhan, "label_no; DROP") and raises(tv.sql_tim_nhan, "code "))
    check("rel lay tu build_core", (tv.REL_SP_PO, tv.REL_PO_VT, tv.REL_VT_LA) == tuple(r[1] for r in bc.KG_TT_RELS))
    # Chieu canh dung KG_TT_RELS (src -> dst)
    for rel, st, dt_ in bc.KG_TT_RELS:
        for ten, f, _, _ in CAU:
            s = f()
            if "e.rel = '%s'" % rel in s:
                check("SQL %s: chieu %s %s -> %s" % (ten, rel, st, dt_),
                      "e.src_type = '%s'" % st in s and "e.dst_type = '%s'" % dt_ in s)
    # Gia tri nguoi dung khong bao gio vao SQL
    k = kho_mau()
    sent = "SENT'\"; DROP TABLE core.kg_tt_node; --"
    tv.nguoc("FAC01", sent, k.run)
    tv.xuoi("FAC01", k.run, lot_no=sent)
    tv.xuoi("FAC01", k.run, label_no=sent)
    check("chuoi nguoi dung chi o tham so, khong o SQL",
          all(sent not in s for s, _ in k.calls) and sum(sent in p for _, p in k.calls) >= 3)


def _v(f, v):
    return f(v=v)


# ----------------------------------------------------------------------------- dot bien
def dot_bien():
    """Bo kiem / test nghiep vu phai bat duoc: bo loc nha may, bo tran, dao chieu canh."""
    goc = tv.sql_nhan_vt_cua_po
    s = goc()
    check("dot bien bo loc nha may -> bo kiem SQL bat",
          bo_kiem_sql(s.replace("e.factory = $1::text AND ", "", 1), 3) != [])
    check("dot bien bo loc nha may o LATERAL -> bo kiem SQL bat",
          bo_kiem_sql(s.replace("n.factory = $1::text AND ", "", 1), 3) != [])
    check("dot bien bo LIMIT $n -> bo kiem SQL bat", bo_kiem_sql(s.replace(" LIMIT $3::int", ""), 3) != [])
    check("dot bien LIMIT so cung -> bo kiem SQL bat", bo_kiem_sql(s.replace("LIMIT $3::int", "LIMIT 100000"), 2) != [])
    # Dao chieu canh: bo kiem chieu (sql_tinh) bat o muc van ban; muc nghiep vu o test_truy_vet_db (SQL that)
    for rel, st, dt_ in bc.KG_TT_RELS[:1]:
        m = tv.sql_po_cua_nhan_sp().replace("e.src_type = '%s'" % st, "e.src_type = '%s'" % dt_)
        check("dot bien dao chieu %s -> bo kiem chieu bat" % rel, "e.src_type = '%s'" % st not in m)
    # Bo tran o Python (_buoc khong cat) -> test bi_cat bat
    gb = tv._buoc
    tv._buoc = lambda rows, tran, *a, **kw: dict(gb(rows, 10 ** 9, *a, **kw), tran=tran)
    try:
        o = tv.xuoi("FAC01", kho_mau().run, lot_no="LOTA", tran=5)
        check("dot bien bo tran -> test bi_cat bat", not (o["nhan_sp"]["bi_cat"] and len(o["nhan_sp"]["nut"]) == 5))
    finally:
        tv._buoc = gb


dau_vao()
nghiep_vu()
sql_tinh()
dot_bien()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
