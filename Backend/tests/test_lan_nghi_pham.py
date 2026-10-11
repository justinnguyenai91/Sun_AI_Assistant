# -*- coding: utf-8 -*-
"""B10b-3a — lan_nghi_pham (thuan, khong DB): kiem dau vao (nha may / po_ids / label_nos / cum / buoc / nhanh / tran:
la, rong, None, bool, str so, am, qua tran, NBSP, zero-width, Cc, qua dai) -> loi TRUOC SQL; lan tren kho gia (run gia
mo phong dung nghia tung cau SQL): cum loi theo luat core_35 (bo AUTO / part / PO nha may kia / ngoai ngay / line
khac), id trung hai nha may, PO chi o nha may kia, hub (vat tu dung chung) bi chan dong + ghi bi_cat, ranh nhanh N / N+1,
vong (canh quay ve nut da tham), tran tong nut, line / model / nha may / ca chi la thuoc tinh co so dem; SQL tinh: moi
bang loc factory = $1, rel cua DI_TIEP co trong build_core; dot bien nhanh + 1 / cho line di tiep bi bat.

Chay:  python tests/test_lan_nghi_pham.py   (tu thu muc Backend). Khong DB / Groq / MES.
"""
import datetime as dt
import io
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import lan_nghi_pham as ln  # noqa: E402
from app.dw import truy_vet as tv  # noqa: E402

fails = 0
n_checks = 0
D = dt.date
F, J = "FAC01", "DJVN1"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ----------------------------------------------------------------------------- kho gia
class Kho:
    """Mo phong nghia tung cau SQL cua lan_nghi_pham. Nhan cau qua chinh ham sql_* (goi lai moi lan -> monkeypatch
    DI_TIEP / LOAI_BIEN van nhan ra)."""

    def __init__(self):
        self.dm_n, self.tt_n, self.dm_e, self.tt_e, self.loi = [], [], [], [], []
        self.calls = []

    def run(self, sql, params):
        self.calls.append((sql, list(params)))
        m = {ln.sql_po_cum_loi(): self._cum, ln.sql_po_cua_nhan(): self._nhan, tv.sql_po_info(): self._info,
             ln.sql_buoc(): self._buoc, ln.sql_thuoc_tinh(): self._tt}
        if sql not in m:
            raise AssertionError("SQL la: %s" % sql[:120])
        return m[sql](*params)

    def ndm(self, f, t, i, code):
        self.dm_n.append((f, t, i, code))

    def ntt(self, f, t, i, code):
        self.tt_n.append((f, t, i, code))

    def edm(self, f, s, si, rel, d, di, n=1, ca=None):
        self.dm_e.append((f, s, si, rel, d, di, n, ca))

    def ett(self, f, s, si, rel, d, di, n=1):
        self.tt_e.append((f, s, si, rel, d, di, n, None))

    def ma(self, f, t, i):
        src = self.tt_n if t in bc.KG_TT_NODE_TYPES else self.dm_n
        r = sorted(x[3] for x in src if x[0] == f and x[1] == t and x[2] == i)
        return r[0] if r else None

    def _cum(self, f, line, d0, d1, sym, lim):
        s = {}
        for (ff, lv, it, pf, po, li, d, sy, q) in self.loi:
            if (ff == f and lv == "product" and it == "MANUAL" and pf == f and po is not None and li == line
                    and d0 <= d <= d1 and (sym is None or sy == sym)):
                s[po] = s.get(po, 0) + q
        return [(str(k), str(v)) for k, v in sorted(s.items(), key=lambda x: (-x[1], x[0]))][:lim]

    def _nhan(self, f, codes, lim):
        r = set()
        for (ff, t, i, code) in self.tt_n:
            if ff == f and t == "nhan_sp" and code in codes:
                for e in self.tt_e:
                    if e[0] == f and e[1] == "nhan_sp" and e[2] == i and e[3] == ln.REL_SP_PO and e[4] == "po":
                        r.add((code, str(e[5])))
        return sorted(r, key=lambda x: (x[0], int(x[1])))[:lim]

    def _info(self, f, ids):
        return [(str(i), self.ma(f, "po", i) or "", "", "") for i in sorted(ids)]

    def _buoc(self, f, *p):
        L = len(ln.LOAI_BIEN)
        bien = dict(zip(ln.LOAI_BIEN, p[:L]))
        vis = set(zip(p[L], p[L + 1]))
        k = p[L + 2]
        g = {}
        for (bang, s, rel, d, ch) in ln.DI_TIEP:
            for e in (self.dm_e if bang == ln.DM else self.tt_e):
                if e[0] != f or e[1] != s or e[3] != rel or e[4] != d:
                    continue
                nt, ni, ot, oi = (s, e[2], d, e[5]) if ch == "xuoi" else (d, e[5], s, e[2])
                if ni not in bien[nt] or (ot, oi) in vis:
                    continue
                key = (nt, ni, rel, ch, ot, oi)
                g[key] = g.get(key, 0) + e[6]
        # Canh may (ln.MAY_NGOAI_HUB) dem hang rieng va khong bi cat theo hang (H25 c) — nhu PARTITION BY ... la_may
        theo = {}
        for key, n in g.items():
            la_may = bool(ln.MAY_NGOAI_HUB) and (key[2], key[4]) == ln.MAY_NGOAI_HUB
            theo.setdefault(key[:2] + (la_may,), []).append((key, n))
        out = []
        for src in theo:
            rs = sorted(theo[src], key=lambda x: (-x[1], x[0][2], x[0][3], x[0][4], x[0][5]))
            for rn, (key, n) in enumerate(rs, 1):
                if rn <= k or src[2]:
                    out.append((key[0], str(key[1]), key[2], key[3], key[4], str(key[5]), str(n), str(rn),
                                self.ma(f, key[4], key[5]) or ""))
        out.sort(key=lambda r: (r[0], int(r[1]), int(r[7]), r[2], r[3], r[4], int(r[5])))
        return out

    def _tt(self, f, cum, lan):
        out = []
        g = {}
        for e in self.dm_e:
            if e[0] == f and e[1] == "po" and (e[1], e[3], e[4]) in ln.THUOC_TINH_REL and e[2] in lan:
                g.setdefault((e[4], e[5], e[3]), set()).add(e[2])
        for (t, i, rel), s in g.items():
            out.append((t, str(i), self.ma(f, t, i) or "", rel, str(len(s & set(cum))), str(len(s))))
        ca = {}
        for e in self.dm_e:
            if e[0] == f and e[1] == "po" and e[3] in ln.REL_CA and e[7] is not None and e[2] in lan:
                ca.setdefault(e[7], set()).add(e[2])
        for c, s in ca.items():
            out.append(("ca", "", c, "", str(len(s & set(cum))), str(len(s))))
        po = {x[2] for x in self.dm_n if x[0] == f and x[1] == "po" and x[2] in lan}
        out.append(("factory", "", f, "", str(len(po & set(cum))), str(len(po))))
        return out


# PO A=1 B=2 C=3 (cum: A, B), tram 11/12/13, hien tuong 21, vat tu 31 (MX dung chung) / 32 / 33 / 34 / 35, NCC 41,
# nhan VT 51 / 52, line 61, model 71, may 81 / 82 (tram 11), 83 (tram 13). DJVN: CUNG id voi ma khac, do thi khac.
def kho_mau(hub_n=30):
    k = Kho()
    for f, p in ((F, "T"), (J, "D")):
        for t, ids in (("po", (1, 2, 3)), ("work_station", (11, 12, 13)), ("symptom", (21,)),
                       ("material", (31, 32, 33, 34, 35, 71)), ("partner", (41,)), ("line", (61,)),
                       ("equipment", (81, 82, 83))):
            for i in ids:
                k.ndm(f, t, i, "%s%s%d" % (p, t[:2].upper(), i))
        for i in (51, 52):
            k.ntt(f, "nhan_vt", i, "%sV%d" % (p, i))
    e = k.edm
    # ---- FAC01
    e(F, "po", 1, "po_quet_tram", "work_station", 11, 5, "1")
    e(F, "po", 1, "po_quet_tram", "work_station", 11, 2, "1")       # ngay khac -> cong n_rows
    e(F, "po", 1, "po_quet_tram", "work_station", 12, 2, "1")
    e(F, "po", 1, "po_co_loi", "work_station", 11, 1, "1")
    e(F, "po", 1, "po_co_loi", "line", 61, 1, "1")                  # thuoc tinh
    e(F, "po", 1, "po_nhan_vat_tu", "material", 31, 1)
    e(F, "po", 1, "po_nhan_vat_tu", "material", 32, 1)
    k.ett(F, "po", 1, ln.REL_PO_VT, "nhan_vt", 51, 2)
    e(F, "po", 2, "po_quet_tram", "work_station", 11, 1, "2")
    e(F, "po", 2, "po_nhan_vat_tu", "material", 31, 1)
    k.ett(F, "po", 2, ln.REL_PO_VT, "nhan_vt", 52, 1)
    k.ett(F, "nhan_vt", 51, ln.REL_VT_LA, "material", 32)
    k.ett(F, "nhan_vt", 52, ln.REL_VT_LA, "material", 31)
    e(F, "work_station", 11, "loi_hien_tuong", "symptom", 21, 1)
    e(F, "work_station", 13, "loi_hien_tuong", "symptom", 21, 1)
    e(F, "po", 3, "po_quet_tram", "work_station", 11, 1, "2")
    e(F, "po", 3, "po_nhan_vat_tu", "material", 33, 1)
    e(F, "partner", 41, "ncc_giao_vat_tu", "material", 32, 3)
    e(F, "partner", 41, "ncc_giao_vat_tu", "material", 34, 1)
    e(F, "material", 32, "bom_con", "material", 35)
    e(F, "material", 35, "bom_con", "material", 32)                # vong BOM
    for p_ in (1, 2, 3):
        e(F, "po", p_, "po_tren_line", "line", 61)
        e(F, "po", p_, "po_lam_model", "material", 71)
    # Hub: MX (31) xuat cho hub_n PO khac + hub_n nhan khac; line / model nhan hub_n PO khac
    for j in range(hub_n):
        e(F, "po", 1000 + j, "po_nhan_vat_tu", "material", 31)
        e(F, "po", 1000 + j, "po_tren_line", "line", 61)
        e(F, "po", 1000 + j, "po_lam_model", "material", 71)
        k.ett(F, "nhan_vt", 5000 + j, ln.REL_VT_LA, "material", 31)
    # May (B10b-3a2): tram 11 hai may, tram 12 khong may, tram 13 (PO cum KHONG quet, chi toi qua hien tuong 21) may 83.
    # line 61 'may_dung' ca ba may: chi de dot bien "nguon la line" thay may cua tram PO khong qua.
    for t_, m_ in ((11, 81), (11, 82), (13, 83)):
        e(F, "work_station", t_, bc.KG_TREE_REL, "equipment", m_)
        e(F, "line", 61, "may_dung", "equipment", m_)
    # ---- DJVN1: PO 1 chi quet tram 13; may 81 CUNG id voi may tram 11 cua FAC01, nhung o tram 13 DJVN
    e(J, "work_station", 13, bc.KG_TREE_REL, "equipment", 81)
    e(J, "po", 1, "po_quet_tram", "work_station", 13, 1, "1")
    e(J, "po", 1, "po_tren_line", "line", 61)
    k.ndm(J, "po", 9, "DPO9")                                     # PO chi o DJVN
    # ---- loi (factory, level, input, po_factory, po, line, ngay, hien tuong, qty)
    for r in ((F, "product", "MANUAL", F, 1, 61, D(2026, 9, 10), 21, 3),
              (F, "product", "MANUAL", F, 2, 61, D(2026, 9, 12), 22, 1),
              (F, "product", "AUTO", F, 4, 61, D(2026, 9, 10), 21, 9),
              (F, "part", "MANUAL", F, 5, 61, D(2026, 9, 10), 21, 9),
              (F, "product", "MANUAL", J, 6, 61, D(2026, 9, 10), 21, 9),
              (F, "product", "MANUAL", F, 7, 61, D(2026, 9, 13), 21, 9),
              (F, "product", "MANUAL", F, 8, 62, D(2026, 9, 10), 21, 9),
              (J, "product", "MANUAL", J, 3, 61, D(2026, 9, 10), 21, 9)):
        k.loi.append(r)
    k.ntt(F, "nhan_sp", 801, "SP801")
    k.ett(F, "nhan_sp", 801, ln.REL_SP_PO, "po", 3)
    k.ntt(J, "nhan_sp", 801, "DSP801")
    k.ett(J, "nhan_sp", 801, ln.REL_SP_PO, "po", 1)
    return k


CUM = {"line_id": 61, "date_from": D(2026, 9, 10), "date_to": D(2026, 9, 12)}


def nut(o, b):
    return sorted((x["loai"], x["id"]) for x in o["buoc"][b - 1]["nut"])


def hubs(o):
    return sorted((x["loai"], x["id"]) for x in o["bi_cat"] if x["ly_do"] == "hub")


# ----------------------------------------------------------------------------- kiem dau vao
def ca_kiem():
    k = Kho()

    def loi(**kw):
        a = dict(factory=F, run=k.run, po_ids=[1])
        a.update(kw)
        try:
            ln.lan(**a)
        except ln.LanError:
            return True
        except Exception as e:  # noqa: BLE001
            print("     (khong phai LanError: %s: %s)" % (type(e).__name__, e))
        return False

    for f in ("FAC02", "", None, 1, "fac01", " FAC01", b"FAC01", ["FAC01"]):
        check("factory %r -> LanError" % (f,), loi(factory=f))
    for p in ([0], [-1], [True], ["5"], [5.0], [2 ** 63], [None], 5, "5", {5: 1}, list(range(1, 503))):
        check("po_ids %r -> LanError" % (str(p)[:30],), loi(po_ids=p))
    check("khong nut dau nao (po_ids [] / None) -> LanError", loi(po_ids=[]) and loi(po_ids=None))
    for m in ([""], ["  "], ["a\x00b"], ["a\nb"], ["\ud800"], ["A" * 101], [5], [None], "SP801", ("a", 1)):
        check("label_nos %r -> LanError" % (str(m)[:30],), loi(po_ids=None, label_nos=m))
    for kw in ({"buoc": 1}, {"buoc": 5}, {"buoc": True}, {"buoc": "3"}, {"buoc": 3.0}, {"nhanh": 0},
               {"nhanh": 201}, {"nhanh": False}, {"tran": 0}, {"tran": 5001}, {"tran": True}, {"tran": None}):
        check("%s -> LanError" % kw, loi(**kw))
    for c in ({}, {"line_id": 61}, dict(CUM, line_id=True), dict(CUM, line_id="61"), dict(CUM, line_id=-1),
              dict(CUM, date_from="2026-09-10"), dict(CUM, date_to=dt.datetime(2026, 9, 12)),
              dict(CUM, date_from=D(2026, 9, 13)), dict(CUM, symptom_id=True), dict(CUM, symptom_id=0),
              dict(CUM, la=1), [61]):
        check("cum %r -> LanError" % (str(c)[:60],), loi(po_ids=None, cum=c))
    check("moi loi dau vao ra TRUOC SQL (0 lan run)", k.calls == [])
    # Bien hop le
    r = ln.kiem(F, po_ids=(3, 1, 3, 2), buoc=2, nhanh=1, tran=3)
    check("po_ids trung -> bo trung, sap; tuple ok; buoc 2 / nhanh 1 / tran 3 hop le", r[1] == [1, 2, 3])
    r = ln.kiem(J, label_nos=[" SP801", "SP​801", "SP801", "SP801", "A" * 100], buoc=4, nhanh=200,
                tran=5000)
    check("NBSP / zero-width giu nguyen van (khop dung, khong chuan hoa), trung bo, 100 ky tu ok",
          r[2] == [" SP801", "SP​801", "SP801", "A" * 100])
    check("cum symptom_id None ok", ln.kiem(F, cum=dict(CUM, symptom_id=None))[3]["symptom_id"] is None)


# ----------------------------------------------------------------------------- lan
def ca_lan():
    k = kho_mau()
    o = ln.lan(F, k.run, cum=CUM, nhanh=10)
    check("cum: chi PO 1, 2 (bo AUTO / part / PO nha may kia / ngoai ngay / line khac) %s" % o["nut_dau"]["po"],
          [(x["id"], x["ma"]) for x in o["nut_dau"]["po"]] == [(1, "TPO1"), (2, "TPO2")]
          and o["nut_dau"]["cum"]["so_loi"] == {1: "3", 2: "1"})
    check("buoc 1: tram 11/12, vat tu 31/32, nhan 51/52 %s" % nut(o, 1), nut(o, 1) == [
        ("material", 31), ("material", 32), ("nhan_vt", 51), ("nhan_vt", 52), ("work_station", 11),
        ("work_station", 12)])
    b1 = {(x["loai"], x["id"]): x for x in o["buoc"][0]["nut"]}
    check("tram 11 tu PO 1 qua po_quet_tram n_rows 7 (cong 2 ngay) thang", (
        b1[("work_station", 11)]["tu"], b1[("work_station", 11)]["rel"], b1[("work_station", 11)]["n_rows"],
        b1[("work_station", 11)]["do_chac"]) == (("po", 1), "po_quet_tram", 7, "thang"))
    check("nhan VT qua_po + vat tu xuat cho PO qua_po + ghi chu", b1[("nhan_vt", 51)]["do_chac"] == "qua_po"
          and b1[("material", 32)]["do_chac"] == "qua_po" and o["ghi_chu_do_chac"]["qua_po"] == tv.GHI_CHU_QUA_PO)
    check("buoc 2: may 81 / 82 (tram 11), hien tuong 21, PO 3 (qua tram 11), NCC 41, BOM 35; MX 31 la hub %s"
          % nut(o, 2), nut(o, 2) == [("equipment", 81), ("equipment", 82), ("material", 35), ("partner", 41),
                                     ("po", 3), ("symptom", 21)])
    check("hub MX 31 ghi bi_cat kem ten, khong mo %s" % hubs(o), hubs(o) == [("material", 31)]
          and [x["ma"] for x in o["bi_cat"] if x["ly_do"] == "hub"] == ["TMA31"]
          and not any(x["id"] >= 1000 for b in o["buoc"] for x in b["nut"]))
    check("buoc 3: tram 13 (qua hien tuong), vat tu 33 (PO 3), 34 (NCC); vong BOM 35->32 khong mo lai %s" % nut(o, 3),
          nut(o, 3) == [("material", 33), ("material", 34), ("work_station", 13)])
    allv = [(x["loai"], x["id"]) for b in o["buoc"] for x in b["nut"]] + [("po", 1), ("po", 2)]
    check("khong nut nao xuat hien hai lan (da tham khong mo lai)", len(allv) == len(set(allv)) == o["so_nut"] == 17)
    check("line / model / nha may khong bao gio la nut", not any(
        t in ln.THUOC_TINH_LOAI or (t, i) == ("material", 71) for t, i in allv))
    tt = {(x["loai"], x["id"] if x["id"] is not None else x["ma"], x["rel"]): (x["so_po_cum"], x["so_po_lan"])
          for x in o["thuoc_tinh"]}
    check("thuoc tinh: line 61 (2 cum / 3 lan), model 71, loi o line, ca 1 / 2, nha may %s" % tt, tt == {
        ("line", 61, "po_tren_line"): (2, 3), ("material", 71, "po_lam_model"): (2, 3),
        ("line", 61, "po_co_loi"): (1, 1), ("ca", "1", None): (1, 1), ("ca", "2", None): (1, 2),
        ("factory", F, None): (2, 3)})
    # Moi nguon <= nhanh canh moi moi buoc — tru canh tram -> may (H25 c: may khong chiu nhanh, chi chiu tran)
    for nh in (1, 2, 3):
        o = ln.lan(F, k.run, cum=CUM, nhanh=nh)
        dem = {}
        for b in o["buoc"]:
            for x in b["nut"]:
                if x["loai"] == "equipment":
                    continue
                dem[(b["buoc"],) + x["tu"]] = dem.get((b["buoc"],) + x["tu"], 0) + 1
        check("nhanh %d: moi nut <= %d canh moi / buoc" % (nh, nh), max(dem.values(), default=0) <= nh)
    # Ranh N / N+1: PO 1 co 6 canh moi o buoc 1 (11, 12, 31, 32, 51 qua 2 rel ve 11 -> 6 cap (rel, dich))
    o6, o5 = (ln.lan(F, k.run, po_ids=[1], nhanh=nh, buoc=2) for nh in (6, 5))
    check("ranh nhanh 6 (= so canh) mo PO 1; 5 -> PO 1 la hub, buoc 1 rong",
          ("po", 1) not in hubs(o6) and len(o6["buoc"][0]["nut"]) == 5 and hubs(o5) == [("po", 1)]
          and o5["buoc"][0]["nut"] == [] and o5["bi_cat"][0]["so_canh_moi_toi_thieu"] == 6)
    # Tran tong nut (ke ca nut dau)
    o = ln.lan(F, k.run, cum=CUM, nhanh=10, tran=5)
    check("tran 5: 2 nut dau + 3 nut buoc 1, bi_cat tran + het_tran %s" % [x["ly_do"] for x in o["bi_cat"]],
          o["so_nut"] == 5 and len(o["buoc"][0]["nut"]) == 3
          and [x["ly_do"] for x in o["bi_cat"]] == ["tran", "het_tran"])
    o = ln.lan(F, k.run, cum=CUM, nhanh=10, tran=1)
    check("tran 1: cum 2 PO > tran -> cat 1 PO + bi_cat cum_vuot_tran",
          [x["id"] for x in o["nut_dau"]["po"]] == [1] and o["bi_cat"][0]["ly_do"] == "cum_vuot_tran"
          and o["nut_dau"]["cum"]["bi_cat"])
    o = ln.lan(F, k.run, cum=dict(CUM, symptom_id=21), nhanh=10)
    check("cum loc hien tuong 21 -> chi PO 1", [x["id"] for x in o["nut_dau"]["po"]] == [1])
    o = ln.lan(F, k.run, cum=dict(CUM, line_id=99))
    check("cum 0 PO -> khong_co_nut_dau, 0 buoc", o["trang_thai"] == "khong_co_nut_dau" and o["buoc"] == []
          and o["nut_dau"]["cum"]["so_po"] == 0)
    # Id trung hai nha may
    o = ln.lan(J, k.run, po_ids=[1], nhanh=10)
    check("DJVN PO 1: chi tram 13 cua DJVN, ma DJVN %s" % o["buoc"][0]["nut"],
          [(x["loai"], x["id"], x["ma"]) for x in o["buoc"][0]["nut"]] == [("work_station", 13, "DWO13")]
          and o["nut_dau"]["po"][0]["ma"] == "DPO1"
          and {(x["loai"], x["rel"]): x["so_po_cum"] for x in o["thuoc_tinh"]}
          == {("line", "po_tren_line"): 1, ("ca", None): 1, ("factory", None): 1})
    check("DJVN PO 1 buoc 2: may 81 cua tram 13 DJVN (ma DJVN), khong lan sang may 81 / 82 FAC01 %s" % nut(o, 2),
          [(x["loai"], x["id"], x["ma"], x["tu"]) for x in o["buoc"][1]["nut"]]
          == [("equipment", 81, "DEQ81", ("work_station", 13))])
    o = ln.lan(J, k.run, cum=CUM)
    check("cum DJVN cung line 61: chi loi DJVN (PO 3)", [x["id"] for x in o["nut_dau"]["po"]] == [3])
    o = ln.lan(F, k.run, po_ids=[9])
    check("PO 9 chi o DJVN, hoi tu FAC01 -> khong_co_po, khong nhac DJVN", o["trang_thai"] == "khong_co_nut_dau"
          and o["nut_dau"]["khong_co_po"] == [9] and J not in str(o))
    o = ln.lan(F, k.run, label_nos=["SP801", "DSP801", " SP801", "SP​801"], nhanh=10)
    check("nhan SP801 -> PO 3 (FAC01); DSP801 (DJVN) / NBSP / zero-width khong khop",
          [(x["id"], x["nguon"]) for x in o["nut_dau"]["po"]] == [(3, ["nhan:SP801"])]
          and o["nut_dau"]["nhan_khong_noi"] == ["DSP801", " SP801", "SP​801"])
    o = ln.lan(F, k.run, po_ids=[3], label_nos=["SP801"], cum=CUM, nhanh=10)
    check("ket hop po_ids + nhan + cum -> hop, PO 3 hai nguon", [(x["id"], x["nguon"]) for x in o["nut_dau"]["po"]]
          == [(1, ["cum"]), (2, ["cum"]), (3, ["po_ids", "nhan:SP801"])])
    # Nut khong co trong kg_node -> khong mo
    k2 = kho_mau()
    k2.dm_n = [x for x in k2.dm_n if not (x[0] == F and x[1:3] == ("work_station", 11))]
    o = ln.lan(F, k2.run, cum=CUM, nhanh=10)
    check("tram 11 khong co nut -> giu ma None, khong mo, bi_cat khong_co_nut",
          ("work_station", 11) in nut(o, 1) and ("po", 3) not in nut(o, 2)
          and not any(t == "equipment" for t, _i in nut(o, 2))
          and any(x["ly_do"] == "khong_co_nut" and x["id"] == 11 for x in o["bi_cat"]))


# ----------------------------------------------------------------------------- SQL tinh
CHUA_MAY = (ln.DM, "work_station", bc.KG_TREE_REL, "equipment", "xuoi")


def sai_di_tiep(di_tiep, loai_bien, do_chac):
    """Ten cac luat bi vi pham (rong = dung). Ham rieng de dot bien goi lai tren DI_TIEP sua."""
    sai = []
    if any(s in ln.THUOC_TINH_LOAI or d in ln.THUOC_TINH_LOAI or r in ("po_lam_model", "po_tren_line")
           for _b, s, r, d, _c in di_tiep):
        sai.append("toi / tu thuoc tinh (line, model, cay to chuc)")
    # 'chua' (cay danh muc) chi mot ngoai le: tram -> may xuoi (H23 b); 'chua' khac / chieu nguoc -> SAI
    if [x for x in di_tiep if x[2] == bc.KG_TREE_REL] != [CHUA_MAY]:
        sai.append("'chua' khac tram -> may xuoi")
    nguon = {s if c == "xuoi" else d for _b, s, _r, d, c in di_tiep}
    if not all(x in loai_bien for x in nguon):
        sai.append("nguon cua luat khong co trong LOAI_BIEN")
    # Dich chi can nam trong LOAI_BIEN neu co luat mo tiep tu no; may la la: khong trong LOAI_BIEN, khong lam nguon
    if not all(x in loai_bien for x in {s for _b, s, _r, d, _c in di_tiep} | {d for _b, _s, _r, d, _c in di_tiep}
               if x in nguon):
        sai.append("loai co luat mo tiep nhung khong trong LOAI_BIEN")
    if "equipment" in loai_bien or "equipment" in nguon:
        sai.append("may lam nguon")
    if not all(r in do_chac for _b, _s, r, _d, _c in di_tiep):
        sai.append("rel thieu do chac")
    return sai


def ca_sql():
    rels = set(bc.KG_RELS) | set(bc.KG_TT_RELS)
    check("moi (nguon, rel, dich) cua DI_TIEP co trong KG_RELS / KG_TT_RELS",
          all((s, r, d) in rels for _b, s, r, d, _c in ln.DI_TIEP))
    check("bang dung: rel kg_tt o TT, rel kg o DM", all((b == ln.TT) == ((s, r, d) in bc.KG_TT_RELS)
                                                        for b, s, r, d, _c in ln.DI_TIEP))
    sai = sai_di_tiep(ln.DI_TIEP, ln.LOAI_BIEN, ln.DO_CHAC)
    check("DI_TIEP / LOAI_BIEN / DO_CHAC dung luat %s" % sai, sai == [])
    check("THUOC_TINH_REL co trong KG_RELS", all(x in bc.KG_RELS for x in ln.THUOC_TINH_REL))
    check("REL_CA la rel muc ngay co ca", all(r in bc.KG_REL_DAILY and r not in bc.KG_REL_NO_SHIFT
                                              for r in ln.REL_CA))
    check("rel truy_vet dung chung (nhan_sp_thuoc_po / po_xuat_nhan_vt / nhan_vt_la)",
          (ln.REL_SP_PO, ln.REL_PO_VT, ln.REL_VT_LA) == tuple(r[1] for r in bc.KG_TT_RELS))
    for ten, s, npar in (("sql_po_cum_loi", ln.sql_po_cum_loi(), 6), ("sql_po_cua_nhan", ln.sql_po_cua_nhan(), 3),
                         ("sql_buoc", ln.sql_buoc(), len(ln.LOAI_BIEN) + 4), ("sql_thuoc_tinh", ln.sql_thuoc_tinh(), 3)):
        bang = re.findall(r"(?:FROM|JOIN) core\.(\w+) (\w+)", s)
        loc = all(("%s.factory = $1::text" % a) in s for _t, a in bang)
        check("%s: moi bang (%d) loc factory = $1" % (ten, len(bang)), bang and loc)
        so = {int(x) for x in re.findall(r"\$(\d+)", s)}
        check("%s: $n = 1..%d" % (ten, npar), so == set(range(1, npar + 1)))
        check("%s: LIMIT chi la $n" % ten, all(x.startswith("$") for x in re.findall(r"LIMIT (\$?\w+)", s)
                                                 if x != "1"))
        check("%s: chi doc" % ten, not re.search(r"\b(INSERT|UPDATE|DELETE|DROP|CREATE|ALTER|TRUNCATE)\b", s))
    check("sql_buoc: mot lan quet / (bang, chieu) = 4, moi canh DI_TIEP co mat",
          ln.sql_buoc().count(" UNION ALL ") == 3 and all("('%s', '%s', '%s')" % (s_, r, d) in ln.sql_buoc()
                                                            for _b, s_, r, d, _c in ln.DI_TIEP))
    check("cum loi: luat core_35 (product, MANUAL, po_factory_code = $1)", all(x in ln.sql_po_cum_loi() for x in (
        "f.level = 'product'", "f.input_type = 'MANUAL'", "f.po_factory_code = $1::text")))
    # Gia tri nguoi dung khong bao gio nam trong SQL
    k = kho_mau()
    ln.lan(F, k.run, po_ids=[3], label_nos=["SP801'; DROP TABLE x; --"], cum=CUM)
    check("ma / id nguoi dung chi di qua tham so", not any("DROP TABLE x" in s or "SP801'" in s for s, _p in k.calls))


# ----------------------------------------------------------------------------- may (B10b-3a2)
def sai_may(o, k, f):
    """May trong ket qua phai: tu tram cua buoc truoc, qua 'chua' xuoi co that trong kho cua nha may f, do chac thang;
    may khong bao gio lam nguon; khong bao gio may 83 (tram 13: PO cum khong quet)."""
    sai, truoc = [], {("po", x["id"]) for x in o["nut_dau"].get("po", [])}
    canh = {(e[0], e[2], e[5]) for e in k.dm_e if e[1] == "work_station" and e[3] == bc.KG_TREE_REL}
    for b in o["buoc"]:
        for x in b["nut"]:
            if x["tu"][0] == "equipment":
                sai.append(("may lam nguon", x["tu"]))
            if x["loai"] == "equipment" and (
                    x["tu"][0] != "work_station" or x["tu"] not in truoc or (x["rel"], x["chieu"], x["do_chac"])
                    != (bc.KG_TREE_REL, "xuoi", "thang") or (f, x["tu"][1], x["id"]) not in canh
                    or (f, x["id"]) == (F, 83)):
                sai.append(("may sai", x["id"], x["tu"], x["rel"]))
        truoc |= {(x["loai"], x["id"]) for x in b["nut"]}
    return sai


def ca_may():
    k = kho_mau()
    for bu in (2, 3, 4):
        o = ln.lan(F, k.run, cum=CUM, nhanh=10, buoc=bu)
        check("buoc %d: moi may tu tram da quet qua 'chua' xuoi, khong may lam nguon %s" % (bu, sai_may(o, k, F)),
              sai_may(o, k, F) == [])
    b2 = {x["id"]: x for x in o["buoc"][1]["nut"] if x["loai"] == "equipment"}
    check("may 81 / 82 cua tram 11 o buoc 2, ma FAC01, tram 12 (0 may) khong ra gi %s" % sorted(b2),
          sorted(b2) == [81, 82] and [b2[i]["ma"] for i in (81, 82)] == ["TEQ81", "TEQ82"]
          and {b2[i]["tu"] for i in b2} == {("work_station", 11)})
    check("buoc 4: tram 13 toi qua hien tuong (PO khong quet) -> khong ra may 83, bi_cat tram_khong_quet [13]",
          ("work_station", 13) in nut(o, 3) and ("equipment", 83) not in nut(o, 4)
          and [(x["buoc"], x["ids"]) for x in o["bi_cat"] if x["ly_do"] == "tram_khong_quet"] == [(4, [13])])
    check("may la (khong bao gio la nguon): buoc 3 khong co nut nao tu may",
          not any(x["tu"][0] == "equipment" for x in o["buoc"][2]["nut"]))
    o = ln.lan(F, k.run, cum=CUM, nhanh=10)
    check("FAC01 khong bao gio ra may / ma DJVN", "DEQ" not in str(o))
    # Tram nhieu may (trai luat 1 tram = 1 may, H25 c): canh may khong dem hub -> nhanh hay nhanh + 1 may deu ra het,
    # tram khong thanh hub; chi tran tong cat
    for so in (10, 11):
        k3 = kho_mau()
        for j in range(so):
            k3.ndm(F, "equipment", 900 + j, "TEQ%d" % (900 + j))
            k3.edm(F, "work_station", 12, bc.KG_TREE_REL, "equipment", 900 + j)
        o = ln.lan(F, k3.run, cum=CUM, nhanh=10, buoc=2)
        m12 = [x["id"] for x in o["buoc"][1]["nut"] if x["tu"] == ("work_station", 12)]
        check("tram 12 co %d may, nhanh 10 -> khong hub, ra du %s" % (so, m12),
              ("work_station", 12) not in hubs(o) and sorted(m12) == list(range(900, 900 + so))
              and sorted(x["id"] for x in o["buoc"][1]["nut"] if x["tu"] == ("work_station", 11)
                         and x["loai"] == "equipment") == [81, 82])
        if so == 11:
            # 2 nut dau + 6 buoc 1 = 8; tran 12 -> buoc 2 chi con 4 cho -> cat may, ghi bi_cat tran
            o = ln.lan(F, k3.run, cum=CUM, nhanh=10, buoc=2, tran=12)
            check("tram 12 co 11 may, tran 12 -> cat, bi_cat tran %s" % nut(o, 2), o["so_nut"] == 12
                  and len(nut(o, 2)) == 4 and any(x["ly_do"] == "tran" and x["buoc"] == 2 for x in o["bi_cat"]))
    # Tram hub vi nhieu PO (khac laser): khong lan sang PO khac, khong ra hien tuong, nhung VAN ra may cua no
    k4 = kho_mau()
    for j in range(15):
        k4.edm(F, "po", 2000 + j, "po_quet_tram", "work_station", 11, 1, "1")
    o = ln.lan(F, k4.run, cum=CUM, nhanh=10, buoc=2)
    tu11 = sorted((x["loai"], x["id"]) for x in o["buoc"][1]["nut"] if x["tu"] == ("work_station", 11))
    check("tram 11 hub (16 PO khac > nhanh 10) -> chi ra may 81 / 82, khong PO / hien tuong %s" % tu11,
          ("work_station", 11) in hubs(o) and tu11 == [("equipment", 81), ("equipment", 82)]
          and [x["so_canh_moi_toi_thieu"] for x in o["bi_cat"] if x["ly_do"] == "hub"
               and x["loai"] == "work_station"] == [11])
    # Tram hub khong co may -> khong ra gi
    k5 = kho_mau()
    for j in range(15):
        k5.edm(F, "po", 2000 + j, "po_quet_tram", "work_station", 12, 1, "1")
    o = ln.lan(F, k5.run, cum=CUM, nhanh=10, buoc=2)
    check("tram 12 hub, khong may -> khong ra gi",
          ("work_station", 12) in hubs(o) and not any(x["tu"] == ("work_station", 12) for x in o["buoc"][1]["nut"]))
    # Tran: may chiem tran nhu nut khac -> cat, ghi bi_cat tran (2 nut dau + 6 buoc 1 + 1)
    o = ln.lan(F, k.run, cum=CUM, nhanh=10, tran=9)
    check("tran 9: buoc 2 chi 1 nut, bi_cat tran %s" % nut(o, 2), o["so_nut"] == 9 and len(nut(o, 2)) == 1
          and any(x["ly_do"] == "tran" and x["buoc"] == 2 for x in o["bi_cat"]))


# ----------------------------------------------------------------------------- dot bien
def ca_dot_bien():
    k = kho_mau()
    goc_tach, goc_di, goc_lb, goc_dc = ln._tach, ln.DI_TIEP, ln.LOAI_BIEN, ln.DO_CHAC
    goc_mnh = ln.MAY_NGOAI_HUB
    try:
        ln._tach = lambda rows, nhanh: goc_tach(rows, nhanh + 1)
        o = ln.lan(F, k.run, cum=CUM, nhanh=2)
        dem = {}
        for b in o["buoc"]:
            for x in b["nut"]:
                dem[(b["buoc"],) + x["tu"]] = dem.get((b["buoc"],) + x["tu"], 0) + 1
        check("dot bien nhanh + 1 -> co nut > nhanh canh (bat)", max(dem.values()) > 2)
        ln._tach = goc_tach
        ln.DI_TIEP = goc_di + ((ln.DM, "po", "po_tren_line", "line", "xuoi"),
                               (ln.DM, "po", "po_tren_line", "line", "nguoc"))
        ln.LOAI_BIEN = goc_lb + ("line",)
        ln.DO_CHAC = dict(goc_dc, po_tren_line="thang")
        o = ln.lan(F, k.run, cum=CUM, nhanh=50)
        check("dot bien cho line di tiep -> line thanh nut / PO cua line lan vao (bat)",
              any(x["loai"] == "line" for b in o["buoc"] for x in b["nut"]))
        # (a) 'chua' nguoc (may lam nguon) -> luat bat
        sai = sai_di_tiep(goc_di + ((ln.DM, "work_station", bc.KG_TREE_REL, "equipment", "nguoc"),),
                          goc_lb + ("equipment",), goc_dc)
        check("dot bien 'chua' nguoc / may vao LOAI_BIEN -> bat %s" % sai, "'chua' khac tram -> may xuoi" in sai
              and "may lam nguon" in sai)
        check("dot bien 'chua' tu process -> bat", sai_di_tiep(
            goc_di + ((ln.DM, "process", bc.KG_TREE_REL, "work_station", "xuoi"),), goc_lb, goc_dc) != [])
        # (b) nguon la line -> may ca line (ca may 83 cua tram PO khong qua)
        ln.DI_TIEP = tuple(x for x in goc_di if x != CHUA_MAY) + (
            (ln.DM, "po", "po_tren_line", "line", "xuoi"), (ln.DM, "line", "may_dung", "equipment", "xuoi"))
        ln.LOAI_BIEN = goc_lb + ("line",)
        ln.DO_CHAC = dict(goc_dc, po_tren_line="thang", may_dung="thang")
        o = ln.lan(F, k.run, cum=CUM, nhanh=10)
        check("dot bien may tu line -> may 83 / may khong tu tram (bat) %s" % sai_may(o, k, F), sai_may(o, k, F) != [])
        # (c) bo luat tram -> may -> buoc 2 thieu may
        ln.DI_TIEP, ln.LOAI_BIEN, ln.DO_CHAC = tuple(x for x in goc_di if x != CHUA_MAY), goc_lb, goc_dc
        o = ln.lan(F, k.run, cum=CUM, nhanh=10)
        check("dot bien bo luat tram -> may -> buoc 2 thieu may 81 / 82 (bat)",
              not any(t == "equipment" for t, _i in nut(o, 2)))
        # (d) bo ngoai le hub cho may (H25 c) -> tram 11 hub (nhieu PO) mat may 81 / 82; tram 12 nhieu may thanh hub
        ln.DI_TIEP = goc_di
        ln.MAY_NGOAI_HUB = None
        k4 = kho_mau()
        for j in range(15):
            k4.edm(F, "po", 2000 + j, "po_quet_tram", "work_station", 11, 1, "1")
        o = ln.lan(F, k4.run, cum=CUM, nhanh=10, buoc=2)
        check("dot bien bo ngoai le hub -> tram 11 hub ra 0 may (bat)",
              ("work_station", 11) in hubs(o) and not any(t == "equipment" for t, _i in nut(o, 2)))
        k3 = kho_mau()
        for j in range(11):
            k3.edm(F, "work_station", 12, bc.KG_TREE_REL, "equipment", 900 + j)
        o = ln.lan(F, k3.run, cum=CUM, nhanh=10, buoc=2)
        check("dot bien bo ngoai le hub -> tram 12 (11 may) thanh hub (bat)", ("work_station", 12) in hubs(o))
    finally:
        ln._tach, ln.DI_TIEP, ln.LOAI_BIEN, ln.DO_CHAC = goc_tach, goc_di, goc_lb, goc_dc
        ln.MAY_NGOAI_HUB = goc_mnh
    o = ln.lan(F, k.run, cum=CUM, nhanh=10)
    check("tra lai -> dung lai", hubs(o) == [("material", 31)] and o["so_nut"] == 17)


ca_kiem()
ca_lan()
ca_sql()
ca_may()
ca_dot_bien()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
