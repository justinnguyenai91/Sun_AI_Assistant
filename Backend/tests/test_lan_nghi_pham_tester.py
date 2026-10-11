# -*- coding: utf-8 -*-
"""B10b-3a — kiem thu DOC LAP cua tester cho app/dw/lan_nghi_pham.py (thuan, khong DB / Groq / MES).
Khac bo cua coder: (1) so sanh lan() voi mot BFS DOC LAP viet lai tu dau tren 300 do thi ngau nhien (hat co dinh) co id
trung FAC01/DJVN1, hub, vong, nut khong co ma (kho lech); (2) tran: so nut <= tran, ket qua tran nho la tap con cua ket
qua tran lon; (3) dau vao xau nhieu kieu hon -> LanError va run KHONG duoc goi; (4) SQL hang (khong chua id), chi
$n; (5) do chac / hub khong lot vao bien.
Chay: python tests/test_lan_nghi_pham_tester.py (tu Backend).
"""
import datetime as dt
import io
import os
import random
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import lan_nghi_pham as ln  # noqa: E402
from app.dw import truy_vet as tv  # noqa: E402

fails = 0
n = 0
F, J = "FAC01", "DJVN1"


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def loi(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except ln.LanError:
        return True
    except Exception as e:  # noqa: BLE001
        print("   (loi khac %s: %s)" % (type(e).__name__, e))
    return False


# ----------------------------------------------------------------------------- kho gia ngau nhien
LOAI = {"po": range(1, 7), "work_station": range(11, 15), "process": range(21, 23), "symptom": range(31, 33),
        "material": range(41, 47), "partner": range(51, 53), "nhan_vt": range(61, 65),
        "equipment": range(71, 75)}  # B10b-3a2: may (la, chi toi tu tram qua 'chua' xuoi)


class Kho:
    def __init__(self, rng, hub_p=0.0):
        self.nodes = {}   # (f, t, i) -> code | None
        self.edges = []   # (bang, f, s, si, rel, d, di, n)
        self.calls = []
        for f in (F, J):
            for t, ids in LOAI.items():
                for i in ids:
                    self.nodes[(f, t, i)] = None if rng.random() < 0.08 else "%s-%s-%d" % (f[:1], t, i)
        for f in (F, J):
            for bang, s, rel, d, _ch in {x[:4]: x for x in ln.DI_TIEP}.values() if False else ln.DI_TIEP:
                pass
            seen = set()
            for bang, s, rel, d, _ch in ln.DI_TIEP:
                if (bang, s, rel, d) in seen:
                    continue
                seen.add((bang, s, rel, d))
                for _ in range(rng.randint(2, 9)):
                    si, di = rng.choice(list(LOAI[s])), rng.choice(list(LOAI[d]))
                    self.edges.append((bang, f, s, si, rel, d, di, rng.randint(1, 5)))

    def run(self, sql, params):
        self.calls.append((sql, list(params)))
        if sql == ln.sql_buoc():
            return self._buoc(*params)
        if sql == ln.sql_thuoc_tinh():
            return []
        if sql == tv.sql_po_info():
            f, ids = params
            return [(str(i), self.nodes[(f, "po", i)] or "", "", "") for i in ids if (f, "po", i) in self.nodes]
        raise AssertionError("SQL la: %s" % sql[:100])

    def _buoc(self, f, *p):
        L = len(ln.LOAI_BIEN)
        bien = dict(zip(ln.LOAI_BIEN, p[:L]))
        vis = set(zip(p[L], p[L + 1]))
        k = p[L + 2]
        g = {}
        for (bang, s, rel, d, ch) in ln.DI_TIEP:
            for (b, ff, es, si, erel, ed, di, nr) in self.edges:
                if ff != f or b != bang or es != s or erel != rel or ed != d:
                    continue
                nt, ni, ot, oi = (s, si, d, di) if ch == "xuoi" else (d, di, s, si)
                if ni not in bien[nt] or (ot, oi) in vis:
                    continue
                key = (nt, ni, rel, ch, ot, oi)
                g[key] = g.get(key, 0) + nr
        # Canh may (ln.MAY_NGOAI_HUB) dem hang rieng, khong cat theo hang (H25 c) — nhu SQL
        theo = {}
        for key, nn in g.items():
            la_may = bool(ln.MAY_NGOAI_HUB) and (key[2], key[4]) == ln.MAY_NGOAI_HUB
            theo.setdefault(key[:2] + (la_may,), []).append((key, nn))
        out = []
        for src in theo:
            rs = sorted(theo[src], key=lambda x: (-x[1], x[0][2], x[0][3], x[0][4], x[0][5]))
            for rn, (key, nn) in enumerate(rs, 1):
                if rn <= k or src[2]:
                    out.append((key[0], str(key[1]), key[2], key[3], key[4], str(key[5]), str(nn), str(rn),
                                self.nodes.get((f, key[4], key[5])) or ""))
        out.sort(key=lambda r: (r[0], int(r[1]), int(r[7]), r[2], r[3], r[4], int(r[5])))
        return out


def tham_chieu(kho, f, dau, buoc, nhanh):
    """BFS doc lap: tra ve (list tap nut moi moi buoc, tap hub (loai, id) moi buoc)."""
    tham = {("po", i) for i in dau}
    bien = set(tham)
    kq, hubs = [], []
    quet = set()  # tram co PO di toi qua po_quet_tram / po_co_loi (canh khong hub) -> moi duoc ra may
    for _ in range(buoc):
        cand = {}
        for (bang, s, rel, d, ch) in ln.DI_TIEP:
            for (b, ff, es, si, erel, ed, di, nr) in kho.edges:
                if ff != f or b != bang or es != s or erel != rel or ed != d:
                    continue
                src, dst = ((s, si), (d, di)) if ch == "xuoi" else ((d, di), (s, si))
                if src in bien and dst not in tham:
                    cand.setdefault(src, set()).add((rel, ch, dst))
        moi, hub, quet_moi = set(), set(), set()
        for src, cs in cand.items():
            # H25 c: tram -> may khong dem hub, tram hub van ra may (neu tram da duoc PO quet)
            may = {c for c in cs if c[0] == "chua" and c[2][0] == "equipment"}
            if src in quet:
                moi |= {dst for _r, _c, dst in may}
            cs = cs - may
            if len(cs) > nhanh:
                hub.add(src)
                continue
            for rel, _ch, dst in cs:
                if rel == "chua" and src not in quet:
                    continue
                moi.add(dst)
                if src[0] == "po" and rel in ("po_quet_tram", "po_co_loi"):
                    quet_moi.add(dst)
        quet |= quet_moi
        moi -= tham
        kq.append(moi)
        hubs.append(hub)
        tham |= moi
        bien = {x for x in moi if kho.nodes.get((f, x[0], x[1])) is not None}
    return kq, hubs


def phan_ngau_nhien():
    rng = random.Random(20261010)
    sai = 0
    for it in range(300):
        kho = Kho(rng)
        f = rng.choice((F, J))
        dau = sorted(rng.sample(range(1, 7), rng.randint(1, 3)))
        dau = [i for i in dau if kho.nodes.get((f, "po", i)) is not None]
        if not dau:
            continue
        buoc, nhanh = rng.choice((2, 3, 4)), rng.choice((1, 2, 3, 5, 50))
        o = ln.lan(f, kho.run, po_ids=dau, buoc=buoc, nhanh=nhanh, tran=500)
        ref, hubs = tham_chieu(kho, f, dau, buoc, nhanh)
        got = [{(x["loai"], x["id"]) for x in s["nut"]} for s in o["buoc"]]
        got_hub = [{(x["loai"], x["id"]) for x in s["bi_cat"] if x["ly_do"] == "hub"} for s in o["buoc"]]
        for b in range(len(ref)):
            if b < len(got) and got[b] != ref[b] or (b < len(got_hub) and got_hub[b] != hubs[b]):
                sai += 1
                print("   lech it=%d f=%s dau=%s buoc=%d nhanh=%d: got %s ref %s" % (it, f, dau, b + 1, nhanh, got[b],
                                                                                   ref[b]))
                break
        # nut moi khong bao gio lap, khong lot sang nha may kia, nut hub khong nam trong buoc sau
        tat = [x for s in got for x in s]
        if len(tat) != len(set(tat)) or any(t == "po" and i in dau for t, i in tat):
            sai += 1
            print("   lap nut it=%d" % it)
        for sql, params in kho.calls:
            if params[0] != f:
                sai += 1
        # may chi toi tu tram da quet (nut cua buoc truoc) qua canh 'chua' co that cua nha may nay
        truoc = {("po", i) for i in dau}
        for s in o["buoc"]:
            for x in s["nut"]:
                if x["loai"] == "equipment" and not (
                        x["tu"] in truoc and x["tu"][0] == "work_station" and (x["rel"], x["chieu"]) == ("chua", "xuoi")
                        and (ln.DM, f, "work_station", x["tu"][1], "chua", "equipment", x["id"]) in
                        {e[:7] for e in kho.edges}):
                    sai += 1
                    print("   may sai nguon it=%d %s" % (it, x))
            truoc |= {(x["loai"], x["id"]) for x in s["nut"]}
        if any(x["tu"][0] == "equipment" for s in o["buoc"] for x in s["nut"]):
            sai += 1
            print("   may lam nguon it=%d" % it)
        # do chac moi nut thuoc bang DO_CHAC, khong None
        if any(x["do_chac"] not in ("thang", "qua_po", "theo_vat_tu", "dinh_muc") for s in o["buoc"] for x in s["nut"]):
            sai += 1
            print("   do chac la it=%d" % it)
    check("(1) 300 do thi ngau nhien: lan() == BFS doc lap (nut moi buoc + hub), khong lap, dung nha may (%d lech)" % sai,
          sai == 0)


def phan_tran():
    rng = random.Random(7)
    sai = 0
    for it in range(100):
        kho = Kho(rng)
        f = rng.choice((F, J))
        dau = [i for i in (1, 2, 3) if kho.nodes[(f, "po", i)] is not None]
        if not dau:
            continue
        lon = ln.lan(f, kho.run, po_ids=dau, buoc=3, nhanh=50, tran=500)
        tr = rng.randint(len(dau), 12)
        nho = ln.lan(f, kho.run, po_ids=dau, buoc=3, nhanh=50, tran=tr)
        sn = {(x["loai"], x["id"]) for s in nho["buoc"] for x in s["nut"]}
        sl = {(x["loai"], x["id"]) for s in lon["buoc"] for x in s["nut"]}
        if nho["so_nut"] > max(tr, len(dau)) or not sn <= sl:
            sai += 1
            print("   tran sai it=%d tran=%d so_nut=%d" % (it, tr, nho["so_nut"]))
    check("(2) tran nho: so_nut <= tran (hoac so nut dau), ket qua la tap con cua ket qua tran lon (%d sai)" % sai,
          sai == 0)
    # tran < so PO dau
    kho = Kho(random.Random(1))
    kho.calls = []
    check("(2) tran 2 < 4 PO dau -> LanError truoc SQL", loi(ln.lan, F, kho.run, po_ids=[1, 2, 3, 4], tran=2)
          and not kho.calls)
    # nhan + PO: tong nut dau vuot tran -> cat co bi_cat (khong loi)
    kho.edges.append(("tt", F, "nhan_sp", 1, ln.REL_SP_PO, "po", 5, 1))


def phan_dau_vao_xau():
    class Run:
        n = 0

        def __call__(self, sql, params):
            Run.n += 1
            return []

    r = Run()
    xau = [
        ("nha may None", dict(factory=None, po_ids=[1])),
        ("nha may chu thuong", dict(factory="fac01", po_ids=[1])),
        ("nha may co khoang trang", dict(factory="FAC01 ", po_ids=[1])),
        ("nha may NBSP", dict(factory="FAC01 ", po_ids=[1])),
        ("nha may Han", dict(factory="공장", po_ids=[1])),
        ("nha may bytes", dict(factory=b"FAC01", po_ids=[1])),
        ("nha may rong", dict(factory="", po_ids=[1])),
        ("khong nut dau", dict(factory=F)),
        ("po_ids rong", dict(factory=F, po_ids=[])),
        ("label_nos rong", dict(factory=F, label_nos=[])),
        ("po_ids str", dict(factory=F, po_ids="123")),
        ("po_ids set", dict(factory=F, po_ids={1, 2})),
        ("po_ids dict", dict(factory=F, po_ids={1: 2})),
        ("po_ids bool", dict(factory=F, po_ids=[True])),
        ("po_ids str so", dict(factory=F, po_ids=["1"])),
        ("po_ids float", dict(factory=F, po_ids=[1.0])),
        ("po_ids am", dict(factory=F, po_ids=[-1])),
        ("po_ids 0", dict(factory=F, po_ids=[0])),
        ("po_ids 2**63", dict(factory=F, po_ids=[2 ** 63])),
        ("po_ids None phan tu", dict(factory=F, po_ids=[None])),
        ("po_ids long lon", dict(factory=F, po_ids=[[1]])),
        ("label NUL", dict(factory=F, label_nos=["AB\x00C"])),
        ("label xuong dong", dict(factory=F, label_nos=["AB\nC"])),
        ("label rong", dict(factory=F, label_nos=[""])),
        ("label chi trang", dict(factory=F, label_nos=["   "])),
        ("label int", dict(factory=F, label_nos=[123])),
        ("label None", dict(factory=F, label_nos=[None])),
        ("label str thay list", dict(factory=F, label_nos="ABC")),
        ("label qua dai", dict(factory=F, label_nos=["A" * 5000])),
        ("label surrogate", dict(factory=F, label_nos=["A\ud800B"])),
        ("buoc 1", dict(factory=F, po_ids=[1], buoc=1)),
        ("buoc 5", dict(factory=F, po_ids=[1], buoc=5)),
        ("buoc bool", dict(factory=F, po_ids=[1], buoc=True)),
        ("buoc str", dict(factory=F, po_ids=[1], buoc="3")),
        ("buoc float", dict(factory=F, po_ids=[1], buoc=3.0)),
        ("buoc None", dict(factory=F, po_ids=[1], buoc=None)),
        ("nhanh 0", dict(factory=F, po_ids=[1], nhanh=0)),
        ("nhanh am", dict(factory=F, po_ids=[1], nhanh=-5)),
        ("nhanh 201", dict(factory=F, po_ids=[1], nhanh=201)),
        ("nhanh bool", dict(factory=F, po_ids=[1], nhanh=True)),
        ("nhanh nan", dict(factory=F, po_ids=[1], nhanh=float("nan"))),
        ("tran 0", dict(factory=F, po_ids=[1], tran=0)),
        ("tran am", dict(factory=F, po_ids=[1], tran=-1)),
        ("tran qua toi da", dict(factory=F, po_ids=[1], tran=tv.TRAN_TOI_DA + 1)),
        ("tran str", dict(factory=F, po_ids=[1], tran="50")),
        ("cum str", dict(factory=F, cum="x")),
        ("cum rong dict", dict(factory=F, cum={})),
        ("cum thieu date_to", dict(factory=F, cum={"line_id": 1, "date_from": dt.date(2026, 1, 1)})),
        ("cum khoa la", dict(factory=F, cum={"line_id": 1, "date_from": dt.date(2026, 1, 1),
                                             "date_to": dt.date(2026, 1, 2), "x": 1})),
        ("cum line am", dict(factory=F, cum={"line_id": -1, "date_from": dt.date(2026, 1, 1),
                                             "date_to": dt.date(2026, 1, 2)})),
        ("cum line bool", dict(factory=F, cum={"line_id": True, "date_from": dt.date(2026, 1, 1),
                                               "date_to": dt.date(2026, 1, 2)})),
        ("cum ngay str", dict(factory=F, cum={"line_id": 1, "date_from": "2026-01-01", "date_to": "2026-01-02"})),
        ("cum datetime", dict(factory=F, cum={"line_id": 1, "date_from": dt.datetime(2026, 1, 1),
                                              "date_to": dt.datetime(2026, 1, 2)})),
        ("cum tu > den 31/12-01/01", dict(factory=F, cum={"line_id": 1, "date_from": dt.date(2027, 1, 1),
                                                          "date_to": dt.date(2026, 12, 31)})),
        ("cum symptom 0", dict(factory=F, cum={"line_id": 1, "date_from": dt.date(2026, 1, 1),
                                               "date_to": dt.date(2026, 1, 2), "symptom_id": 0})),
        ("cum symptom str", dict(factory=F, cum={"line_id": 1, "date_from": dt.date(2026, 1, 1),
                                                 "date_to": dt.date(2026, 1, 2), "symptom_id": "1"})),
    ]
    sai = [ten for ten, kw in xau if not loi(ln.lan, run=r, **kw)]
    check("(3) %d dau vao xau -> LanError (sai: %s)" % (len(xau), sai), not sai)
    check("(3) dau vao xau KHONG chay SQL nao (run goi %d lan)" % Run.n, Run.n == 0)
    # NBSP / zero-width / BOM trong ma nhan: giong truy_vet._kiem_ma -> khong loi, khong khop gi (ma di qua $n)
    for ma in ("AB\u00a0C", "AB\u200bC", "\ufeffABC"):
        calls = []
        o = ln.lan(F, lambda s_, p_: calls.append(p_) or [], label_nos=[ma])
        check("(3) ma %r: khong loi, 0 khop, nhan_khong_noi giu nguyen, ma chi trong tham so" % ma,
              o["nut_dau"]["nhan_khong_noi"] == [ma] and calls and calls[0][1] == [ma])
    # ranh hop le khong loi
    ok = [dict(factory=J, po_ids=[1], buoc=2, nhanh=1, tran=1), dict(factory=F, po_ids=[2 ** 63 - 1], buoc=4, nhanh=200),
          dict(factory=F, cum={"line_id": 1, "date_from": dt.date(2026, 12, 31), "date_to": dt.date(2027, 1, 1)}),
          dict(factory=F, po_ids=(1, 1, 1)), dict(factory=F, label_nos=["AB", "AB"])]
    for kw in ok:
        try:
            ln.lan(run=lambda s, p: [], **kw)
            check("(3) bien hop le khong loi %s" % list(kw)[1:], True)
        except Exception as e:  # noqa: BLE001
            check("(3) bien hop le %s loi %s" % (kw, e), False)
    # nhan tinh khac dau vao: cum 0 PO -> khong_co_nut_dau, khong "0"
    o = ln.lan(F, lambda s, p: [], cum={"line_id": 1, "date_from": dt.date(2026, 12, 31), "date_to": dt.date(2027, 1, 1)})
    check("(3) cum 0 PO -> khong_co_nut_dau, khong buoc nao", o["trang_thai"] == "khong_co_nut_dau" and not o["buoc"])
    o = ln.lan(F, lambda s, p: [], po_ids=[5])
    check("(3) PO khong co trong kg_node -> khong_co_nut_dau + khong_co_po", o["trang_thai"] == "khong_co_nut_dau"
          and o["nut_dau"]["khong_co_po"] == [5])


def phan_sql():
    sqls = {"buoc": ln.sql_buoc(), "cum": ln.sql_po_cum_loi(), "nhan": ln.sql_po_cua_nhan(), "tt": ln.sql_thuoc_tinh()}
    check("(4) khong ';' va khong chuoi nguoi dung trong SQL", all(";" not in s and "'" + "FAC" not in s
                                                                    for s in sqls.values()))
    check("(4) SQL doc lap id: goi lai cho cung chuoi (hang)", sqls["buoc"] == ln.sql_buoc())
    for ten, s in sqls.items():
        bang = re.findall(r"(?:FROM|JOIN)\s+\S+\.(\w+)\s+(\w+)", s)
        sai = [(b, a) for b, a in bang if not re.search(r"%s\.factory\s*=\s*\$1" % a, s)]
        check("(4) %s: moi bang kg_* / fact co loc factory = $1 %s" % (ten, sai), not sai)
    check("(4) SQL buoc chi SELECT/WITH (chi doc)", not re.search(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE)\b",
                                                                  " ".join(sqls.values()), re.I))
    # rel / loai bien chi tu hang; hub / thuoc tinh khong lot vao DI_TIEP
    cam = set(ln.THUOC_TINH_LOAI) | {"factory"}
    check("(5) DI_TIEP khong co line/model/nha may/ca/team o nguon hoac dich",
          not any(s in cam or d in cam for _b, s, _r, d, _c in ln.DI_TIEP))
    check("(5) DI_TIEP khong co po_tren_line / po_lam_model / nhan_sp_thuoc_po / may_dung",
          not any(r in ("po_tren_line", "po_lam_model", "nhan_sp_thuoc_po", "may_dung", "may_bao_tri", "line_dung")
                  for _b, _s, r, _d, _c in ln.DI_TIEP))
    check("(5) moi nut nguon cua DI_TIEP nam trong LOAI_BIEN (neu khong khong bao gio duoc mo)",
          all(s in ln.LOAI_BIEN for _b, s, _r, _d, ch in ln.DI_TIEP if ch == "xuoi")
          and all(d in ln.LOAI_BIEN for _b, _s, _r, d, ch in ln.DI_TIEP if ch == "nguoc"))
    check("(5) may khong bao gio lam nguon (khong trong LOAI_BIEN, khong la nguon xuoi / dich nguoc cua luat nao)",
          "equipment" not in ln.LOAI_BIEN
          and not any((s if ch == "xuoi" else d) == "equipment" for _b, s, _r, d, ch in ln.DI_TIEP))
    check("(5) 'chua' chi dung mot luat: tram -> may xuoi (H23 b)",
          [x for x in ln.DI_TIEP if x[2] == bc.KG_TREE_REL] == [(ln.DM, "work_station", "chua", "equipment", "xuoi")])
    rels = {r for _b, _s, r, _d, _c in ln.DI_TIEP}
    check("(5) moi rel co do chac ('thang'/'qua_po'/'theo_vat_tu'/'dinh_muc')",
          all(ln.DO_CHAC.get(r) in ("thang", "qua_po", "theo_vat_tu", "dinh_muc") for r in rels))
    check("(5) do chac kg_tt khong bi doi: %s" % bc.KG_TT_REL_DO_CHAC, bc.KG_TT_REL_DO_CHAC["po_xuat_nhan_vt"] == "qua_po"
          and ln.DO_CHAC["po_xuat_nhan_vt"] == "qua_po" and ln.DO_CHAC["nhan_vt_la"] == "thang")
    check("(5) rel (nguon, rel, dich) cua DI_TIEP co that trong build_core",
          all((s, r, d) in set(bc.KG_RELS) | set(bc.KG_TT_RELS) for _b, s, r, d, _c in ln.DI_TIEP))


def phan_may_tay():
    """B10b-3a2 tester: ca viet tay tren Kho gia (khong ngau nhien): may keo tram khac, tram khong quet, hub, tran, DJVN."""
    def kho_tay(canh, f=F):
        k = Kho(random.Random(0))
        k.edges = [("dm", f) + c for c in canh]
        for key in list(k.nodes):
            k.nodes[key] = "%s-%s-%d" % (key[0][:1], key[1], key[2])
        return k

    def tat(o):
        return {(x["loai"], x["id"]) for s_ in o["buoc"] for x in s_["nut"]}

    # (a) may dung chung giua 2 tram: tram 11 quet, tram 12 khong -> may 71 vao, tram 12 KHONG vao (may khong keo tram)
    k = kho_tay([("po", 1, "po_quet_tram", "work_station", 11, 1), ("work_station", 11, "chua", "equipment", 71, 1),
                 ("work_station", 12, "chua", "equipment", 71, 1)])
    t = tat(ln.lan(F, k.run, po_ids=[1], buoc=4))
    check("(6) may dung chung: 71 vao, tram 12 khong vao (chieu nguoc khong ton tai)",
          t == {("work_station", 11), ("equipment", 71)})
    # (b) tram 12 toi qua hien tuong -> may cua tram 12 khong ra, bi_cat tram_khong_quet
    k = kho_tay([("po", 1, "po_quet_tram", "work_station", 11, 1), ("work_station", 11, "loi_hien_tuong", "symptom", 31, 1),
                 ("work_station", 12, "loi_hien_tuong", "symptom", 31, 1), ("work_station", 12, "chua", "equipment", 72, 1)])
    o = ln.lan(F, k.run, po_ids=[1], buoc=4)
    check("(6) tram chi toi qua hien tuong: khong may 72, co tram 12, bi_cat tram_khong_quet",
          ("equipment", 72) not in tat(o) and ("work_station", 12) in tat(o)
          and any(x["ly_do"] == "tram_khong_quet" and 12 in x["ids"] for x in o["bi_cat"]))
    # (c) po_co_loi cung la quet; process co loi khong cho may
    k = kho_tay([("po", 1, "po_co_loi", "work_station", 11, 1), ("work_station", 11, "chua", "equipment", 73, 1),
                 ("po", 1, "po_co_loi", "process", 21, 1), ("process", 21, "chua", "equipment", 74, 1)])
    t = tat(ln.lan(F, k.run, po_ids=[1], buoc=3))
    check("(6) po_co_loi tram -> may 73; process -> may 74 khong ra", ("equipment", 73) in t and ("equipment", 74) not in t)
    # (d) tram hub (6 PO > nhanh 3) khong cho PO khac lot, van ra 2 may; tram hub khong may -> 0
    canh = [("po", 1, "po_quet_tram", "work_station", 11, 1), ("po", 1, "po_quet_tram", "work_station", 12, 1)]
    k = kho_tay(canh + [("po", p, "po_quet_tram", "work_station", w, 1) for p in (2, 3, 4, 5, 6) for w in (11, 12)]
                + [("work_station", 11, "chua", "equipment", 71, 1), ("work_station", 11, "chua", "equipment", 72, 1)])
    o = ln.lan(F, k.run, po_ids=[1], buoc=3, nhanh=3)
    check("(6) hub: chi 2 may cua tram 11, khong PO 2..6, tram 12 hub khong may -> khong ra gi %s" % tat(o),
          tat(o) == {("work_station", 11), ("work_station", 12), ("equipment", 71), ("equipment", 72)})
    # (e) tran: 5 may, tran 3 (PO + tram + 1 may) -> cat, bi_cat tran bo 4
    k = kho_tay([("po", 1, "po_quet_tram", "work_station", 11, 1)] + [("work_station", 11, "chua", "equipment", m, 1)
                                                                    for m in range(71, 76)])
    o = ln.lan(F, k.run, po_ids=[1], buoc=2, tran=3)
    check("(6) tran 3 cat may: so_nut 3, bi_cat tran bo 4", o["so_nut"] == 3
          and [x["bo"] for x in o["bi_cat"] if x["ly_do"] == "tran"] == [4])
    # (f) may khong co ma (kho lech): van la nut la, ghi khong_co_nut, khong loi
    k = kho_tay([("po", 1, "po_quet_tram", "work_station", 11, 1), ("work_station", 11, "chua", "equipment", 71, 1)])
    k.nodes[(F, "equipment", 71)] = None
    o = ln.lan(F, k.run, po_ids=[1], buoc=3)
    check("(6) may mat ma: van ra, bi_cat khong_co_nut", ("equipment", 71) in tat(o)
          and any(x["ly_do"] == "khong_co_nut" and x["loai"] == "equipment" for x in o["bi_cat"]))
    # (g) canh chua o nha may kia (DJVN1) khong lot vao FAC01 du trung id
    k = kho_tay([("po", 1, "po_quet_tram", "work_station", 11, 1), ("work_station", 11, "chua", "equipment", 71, 1)], J)
    check("(6) canh chi o DJVN1: lan FAC01 khong ra gi, lan DJVN1 ra may 71",
          tat(ln.lan(F, k.run, po_ids=[1], buoc=3)) == set()
          and ("equipment", 71) in tat(ln.lan(J, k.run, po_ids=[1], buoc=3)))


phan_ngau_nhien()
phan_tran()
phan_may_tay()
phan_dau_vao_xau()
phan_sql()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
