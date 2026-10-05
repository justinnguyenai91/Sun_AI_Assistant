# -*- coding: utf-8 -*-
"""B11a tester vong 1 — co pha hoi_sau (thuan, run gia, khong DB / Groq / MES).

Chay: python tests/test_hoi_sau_pha.py (tu thu muc Backend).
"""
import datetime as dt
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import hoi_sau as hs  # noqa: E402

D = dt.date
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def raises_hs(fn, *a):
    try:
        fn(*a)
    except hs.HoiSauError:
        return True
    except Exception as e:  # loi khac HoiSauError = loi lot (vd OverflowError)
        print("     (loi khac HoiSauError: %s: %s)" % (type(e).__name__, e))
        return False
    return False


class Run:
    """run gia: tra dong theo loai cau SQL, ghi lai (sql, params)."""

    def __init__(self, cham=(), lich=(), model=(), bang=()):
        self.cham, self.lich, self.model, self.bang = list(cham), list(lich), list(model), list(bang)
        self.calls = []

    def __call__(self, sql, params):
        self.calls.append((sql, list(params)))
        if sql.startswith("WITH den"):
            return self.cham
        if "generate_series" in sql:
            return self.lich
        if "n.node_type = 'material' AND n.code" in sql:
            return self.model
        if sql.startswith("WITH wk"):
            return self.bang
        raise AssertionError("SQL la: " + sql[:80])


def mau(ky, so, ngay, sp=None):
    return ("mau", None, None, ky, so, ngay, so if sp is None else sp)


def tu(loai, ma, ky, so, rows=1):
    return ("tu", loai, ma, ky, so, rows, None)


def main():
    F, K0, K1 = "FAC01", D(2026, 6, 1), D(2026, 6, 7)

    # ---------------------------------------------------------------- dau vao
    for bad in ("fac01", " FAC01", "FAC02", "TEST", "", None, b"FAC01", "FAC01;--"):
        check("factory la %r -> HoiSauError" % (bad,), raises_hs(hs.kiem, bad, "loi", 3, None, K0, K1))
    for bad in ("LOI", "oee", None, ""):
        check("chi_so la %r" % (bad,), raises_hs(hs.kiem, F, bad, 3, None, K0, K1))
    for bad in (True, 3.0, "3", None, 2 ** 63, -(2 ** 63) - 1):
        check("line_id la %r" % (bad,), raises_hs(hs.kiem, F, "loi", bad, None, K0, K1))
    # Vong 1 sua (dieu phoi quyet): model chi qua $n -> chi chan rong / > 100 ky tu / ky tu dieu khien Cc
    for bad in ("", "A\x00B", "A\nB", "A\tB", "A\x7fB", "A" * 101, 5, b"M1"):
        check("model la %r" % (bad,), raises_hs(hs.kiem, F, "loi", 3, bad, K0, K1))
    for good in ("A'; DROP TABLE x; --", "모델", "Mẫu", " ", "$1", "A;B", "A" * 100, "\u00a0T66484C"):
        check("model %r hop le (di qua $n)" % (good,), hs.kiem(F, "loi", 3, good, K0, K1) == (K0, K1))
    check("date_from datetime -> loi", raises_hs(hs.kiem, F, "loi", 3, None, dt.datetime(2026, 6, 1), K1))
    check("date_to chuoi -> loi", raises_hs(hs.kiem, F, "loi", 3, None, K0, "2026-06-07"))
    check("khoang dao -> loi", raises_hs(hs.kiem, F, "loi", 3, None, K1, K0))
    check("thieu date_to -> loi", raises_hs(hs.kiem, F, "loi", 3, None, K0, None))
    check("366 ngay nam nhuan 2028 qua", hs.kiem(F, "loi", 3, None, D(2028, 1, 1), D(2028, 12, 31)) is not None)
    check("367 ngay -> loi", raises_hs(hs.kiem, F, "loi", 3, None, D(2027, 1, 1), D(2028, 1, 2)))
    check("mot ngay qua", hs.kiem(F, "loi", 3, None, K0, K0) == (K0, K0))
    # Ngay sat date.min: nen_tu tran -> phai la HoiSauError, khong OverflowError
    check("date_from 0001-01-05 -> HoiSauError (khong OverflowError)",
          raises_hs(hs.phan_tich, F, "loi", 3, None, D(1, 1, 5), D(1, 1, 6), Run()))
    check("run khong goi duoc -> HoiSauError", raises_hs(hs.phan_tich, F, "loi", 3, None, K0, K1, None))
    # Ma model THAT trong sun_core FAC01: ' T66484C' (U+00A0 o dau, 888 sp, 21 dong loi) — di qua $3, phai hoi duoc
    try:
        r = Run()
        hs.phan_tich(F, "loi", 3, " T66484C", K0, K1, r)
        check("model that NBSP di qua $3", r.calls[0][1][2] == " T66484C")
    except hs.HoiSauError as e:
        check("model that '\\u00a0T66484C' (co trong facts_daily_output FAC01) bi tu choi: %s" % e, False)

    # ---------------------------------------------------------------- ranh gioi nam / nen
    r = Run()
    out = hs.phan_tich("DJVN1", "loi", 41, None, D(2027, 1, 1), D(2027, 1, 1), r)
    check("nen 01/01/2027 = 04/12/2026..31/12/2026", out["nen"] == [D(2026, 12, 4), D(2026, 12, 31)])
    check("param $6 = nen_tu", r.calls[0][1][5] == D(2026, 12, 4))
    check("bang rong -> 0 nghi pham, lich_nhan_luc van co",
          out["nghi_pham"] == [] and out["so_nghi_pham"] == 0 and out["lich_nhan_luc"]["loai"] == "lich_nhan_luc")
    check("bang rong -> khong goi walk", not any(c[0].startswith("WITH wk") for c in r.calls))
    check("bang rong -> du_mau False, ty le None", out["mau_so"]["du_mau"] is False)
    check("lich rong -> do phu None (khong chia 0)", out["lich_nhan_luc"]["ky"]["do_phu_nguoi_truc"] is None)

    # ---------------------------------------------------------------- khong tron nha may / khong noi chuoi nguoi dung
    r = Run(cham=[mau(True, 100, 7), mau(False, 400, 28), tu("symptom", "S1", True, 5)],
            model=[(11,), (12,)], bang=[("symptom", 99, "S1", True, None, None, None, None, None, None)])
    m = "AB(1)+#/x.y-z"
    out = hs.phan_tich("DJVN1", "loi", 41, m, K0, K1, r)
    for sql, p in r.calls:
        check("moi cau: factory DJVN1 la $1", p[0] == "DJVN1")
        check("khong co FAC01 trong SQL", "FAC01" not in sql)
        check("model khong noi vao SQL", m not in sql)
    wk = [c for c in r.calls if c[0].startswith("WITH wk")]
    check("walk tu line + 2 nut model", len(wk) == 1 and out["walk"]["nut_dau"] == ["line:41", "material:11",
                                                                                      "material:12"])
    check("bang chung id lay tu kg_node", out["nghi_pham"][0]["id"] == [99])

    # ---------------------------------------------------------------- cham diem
    # Nguong dung bien: 30 sp / 5 ngay -> du; 29 hoac 4 -> khong
    for sp, ng, ok in ((30, 5, True), (29, 5, False), (30, 4, False), (29.999, 5, False), (None, 5, False)):
        mm, ds, _ = hs.cham_diem([mau(True, sp, ng), mau(False, 100, 10), tu("symptom", "A", True, 1)])
        check("nguong ky sp=%r ngay=%r -> %s" % (sp, ng, ok), mm["du_mau"] is ok)
        mm, ds, _ = hs.cham_diem([mau(True, 100, 10), mau(False, sp, ng), tu("symptom", "A", True, 1)])
        check("nguong nen sp=%r ngay=%r -> %s" % (sp, ng, ok), mm["du_mau"] is ok)
    # mau 0 / am -> None, xep cuoi; khong ZeroDivision
    mm, ds, _ = hs.cham_diem([mau(True, 0, 0), mau(False, -5, 3), tu("symptom", "A", True, 3), tu("symptom", "A", False, 1)])
    check("mau 0 -> ty_le_ky None", ds[0]["ty_le_ky"] is None and ds[0]["ty_le_nen"] is None)
    check("mau 0 -> chenh None, he_so None", ds[0]["chenh_lech"] is None and ds[0]["he_so"] is None)
    # nen co mau nhung tu nen 0 -> he_so None (khong chia 0), chenh = ty_le_ky
    mm, ds, _ = hs.cham_diem([mau(True, 100, 7), mau(False, 200, 20), tu("symptom", "A", True, 4)])
    check("tu nen 0 -> chenh = 0.04", abs(ds[0]["chenh_lech"] - 0.04) < 1e-12 and ds[0]["he_so"] is None)
    check("tu nen 0 -> so_nen 0, ty_le_nen 0", ds[0]["so_nen"] == 0.0 and ds[0]["ty_le_nen"] == 0.0)
    # cong tu-mau roi chia: ky 10/1000 nen 30/2000 -> 0.01 - 0.015
    mm, ds, _ = hs.cham_diem([mau(True, "1000", "7"), mau(False, "2000", "20"),
                              tu("part_material", "P", True, "10.5"), tu("part_material", "P", False, "30")])
    check("chuoi so psql -A doc dung", abs(ds[0]["chenh_lech"] - (10.5 / 1000 - 30 / 2000)) < 1e-12)
    # thu tu: du mau -> chenh giam -> None cuoi -> tu ky -> (loai, ma)
    rows = [mau(True, 100, 7), mau(False, 100, 7), tu("symptom", "B", True, 2), tu("symptom", "A", True, 2),
            tu("symptom", "C", True, 5), tu("symptom", "Z", False, 9), tu("work_station", None, True, 2)]
    mm, ds, tot = hs.cham_diem(rows)
    check("thu tu xep", [x["ma"] for x in ds][:3] == ["C", "A", "B"] and ds[-1]["ma"] == "Z")
    check("ma NULL van la nghi pham", any(x["ma"] is None for x in ds) and tot == 5)
    # Hon 20 nghi pham: cat 20, tong dung
    rows = [mau(True, 100, 7), mau(False, 100, 7)] + [tu("symptom", "S%02d" % i, True, i) for i in range(25)]
    mm, ds, tot = hs.cham_diem(rows)
    check("cat 20, tong 25", len(ds) == 20 and tot == 25 and ds[0]["ma"] == "S24")
    # Ma rong '' va NULL la HAI nhom trong SQL; neu run tra ca hai, khong duoc mat tu (ghi de)
    mm, ds, tot = hs.cham_diem([mau(True, 100, 7), mau(False, 100, 7), tu("symptom", None, True, 3),
                                tu("symptom", "", True, 4)])
    check("ma '' + NULL khong ghi de nhau (so_ky 7 hoac 2 dong)",
          tot == 2 or (tot == 1 and ds[0]["so_ky"] == 7.0))

    # ---------------------------------------------------------------- chi so dung + model
    r = Run(cham=[mau(True, 3000, 7, 500), mau(False, 12000, 28, 2000), tu("equipment", "E1", True, 60)])
    out = hs.phan_tich(F, "dung", 3, "M1", K0, K1, r)
    check("dung + model: ghi chu xet ca line", any("ca line" in g for g in out["ghi_chu"]))
    check("dung + model: khoa model None", out["nghi_pham"][0]["bang_chung"]["khoa"]["model_code"] is None)
    check("dung: mau so = work_minutes", "work_minutes" in out["mau_so"]["nguon"])
    check("dung: ty le = 60/3000", abs(out["nghi_pham"][0]["ty_le_ky"] - 0.02) < 1e-12)

    # ---------------------------------------------------------------- lich_nhan_luc qua nam
    lich = [(D(2026, 12, 31), True, 480, "D", 60, 3, 3, 10, "D", 100),
            (D(2027, 1, 1), False, None, None, None, 0, 0, None, None, 0),
            (D(2027, 1, 2), True, 480, "D,N", 0, 3, 4, 8, "D", 200)]
    t = hs.tong_lich(lich, D(2027, 1, 1))
    check("lich: ngay ky chi 2027", [x["ngay"] for x in t["ngay"]] == [D(2027, 1, 1), D(2027, 1, 2)])
    check("lich: ngay khong lich 01/01", t["ky"]["ngay_khong_lich"] == [D(2027, 1, 1)])
    check("lich: phut tb ngay co lich 480", t["ky"]["phut_tb_ngay_co_lich"] == 480)
    check("lich: ca moi N", t["chenh"]["ca_moi"] == ["N"])
    check("lich: do phu 100%", t["ky"]["do_phu_nguoi_truc"] == 1.0)

    # ---------------------------------------------------------------- cat 5000 nut phai bao ro
    r = Run(cham=[mau(True, 100, 7), mau(False, 100, 7), tu("symptom", "S1", True, 5)],
            bang=[("symptom", 7, "S1", False, None, None, None, None, None, None)])
    out = hs.phan_tich(F, "loi", 3, None, K0, K1, r)
    keys = set(out["walk"]) - {"nut_dau", "buoc", "tu", "den", "stop_types", "gioi_han_nut", "ms"}
    check("walk co truong bao so nut / bi cat 5000 (hien chi co gioi_han_nut tinh)", bool(keys))
    # run gia khong tra cot so nut -> khong biet, khong khang dinh cat
    check("dong 10 cot: so_nut None, bi_cat False", out["walk"]["so_nut"] is None and out["walk"]["bi_cat"] is False)
    r = Run(cham=[mau(True, 100, 7), mau(False, 100, 7), tu("symptom", "S1", True, 5)],
            bang=[("symptom", 7, "S1", False, None, None, None, None, None, None, hs.WALK_NUT_TOI_DA + 1)])
    out = hs.phan_tich(F, "loi", 3, None, K0, K1, r)
    bc_ = out["nghi_pham"][0]["bang_chung"]
    check("5001 nut -> so_nut 5000, bi_cat True", out["walk"]["so_nut"] == hs.WALK_NUT_TOI_DA and out["walk"]["bi_cat"])
    check("bi cat + toi False -> ghi chu co the do cat", "co the do cat" in bc_["ghi_chu"])
    r = Run(cham=[mau(True, 100, 7), mau(False, 100, 7), tu("symptom", "S1", True, 5)],
            bang=[(None, None, None, None, None, None, None, None, None, None, 12)])
    out = hs.phan_tich(F, "loi", 3, None, K0, K1, r)
    check("dong chi mang so nut (khong nut khop) -> so_nut 12, khong nghi pham id",
          out["walk"]["so_nut"] == 12 and not out["walk"]["bi_cat"] and out["nghi_pham"][0]["id"] == [])
    # model: dong part khong model bi loai -> ghi chu so dong
    r = Run(cham=[mau(True, 100, 7), mau(False, 100, 7), ("bo", "part_material", None, True, 2.5, 3, None),
                  ("bo", "part_material", None, False, 4, 2, None)])
    out = hs.phan_tich(F, "loi", 3, "M1", K0, K1, r)
    check("ghi chu 5 dong part khong model bi loai (khong vao nghi pham)",
          any(g.startswith("Loc model_code: 5 dong") for g in out["ghi_chu"]) and out["so_nghi_pham"] == 0)

    b11b1(F, K0, K1)
    b11b1_tester(F, K0, K1)
    print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n))
    return 1 if fails else 0


def _lich_lech(mod):
    """(a) ky: 01/06 co lich 600 phut, 02/06 KHONG lich nhung oee van 400 phut -> tb ngay co lich = 600 (khong 1000)."""
    lich = [(D(2026, 6, 1), True, 600, "D", 0, 1, 1, None, None, 10),
            (D(2026, 6, 2), False, 400, None, None, 0, 0, None, None, 5),
            (D(2026, 5, 31), True, 500, "D", 0, 1, 1, None, None, 0)]
    t = mod.tong_lich(lich, D(2026, 6, 1))
    return (t["ky"]["phut_tb_ngay_co_lich"] == 600 and t["ky"]["phut_ke_hoach"] == 1000
            and t["chenh"]["phut_tb_ngay_co_lich"] == 100)


def b11b1(F, K0, K1):
    import types

    # ---------------------------------------------------------------- (a) tu / mau cung tap ngay co lich
    check("(a) phut tb ngay co lich chi cong phut ngay co lich (600, tong van 1000)", _lich_lech(hs))
    # Dot bien: bo loc tap ngay (tu cong moi ngay) -> ca tren phai hong, neu khong ca (a) khong bat gi
    src = open(hs.__file__, encoding="utf-8").read()
    goc = "(sum(phut_lich) / len(co_lich)) if phut_lich and co_lich"
    check("(a) dot bien: tim thay bieu thuc tu so trong nguon", src.count(goc) == 1)
    mut = types.ModuleType("hoi_sau_dot_bien")
    exec(compile(src.replace(goc, "(sum(phut) / len(co_lich)) if phut and co_lich"), "dot_bien", "exec"),
         mut.__dict__)
    check("(a) dot bien bo loc tap ngay -> ca (a) hong", not _lich_lech(mut))
    # khong co ngay co lich -> None (khong chia 0) du oee co phut
    t = hs.tong_lich([(D(2026, 6, 1), False, 400, None, None, 0, 0, None, None, 5)], D(2026, 6, 1))
    check("(a) khong ngay co lich -> tb None", t["ky"]["phut_tb_ngay_co_lich"] is None and t["ky"]["phut_ke_hoach"] == 400)

    # ---------------------------------------------------------------- (b) ghi chu dong goc MES
    r = Run(cham=[mau(True, 100, 7), mau(False, 100, 7), ("bo", "part_material", None, True, 2.5, 3, None)])
    out = hs.phan_tich(F, "loi", 3, "M1", K0, K1, r)
    g = [x for x in out["ghi_chu"] if x.startswith("Loc model_code")]
    check("(b) ghi chu part khong model ghi 'dong goc MES (sum rows)': %s" % g,
          len(g) == 1 and g[0].startswith("Loc model_code: 3 dong goc MES (sum rows) loi linh kien"))
    check("(b) comment sql_cham_diem khong con dan count(*) 959 / 1.011", "959 / DJVN 1.011" not in src)

    # ---------------------------------------------------------------- (c) surrogate le Cs
    for bad in ("M\ud800", "\udfff", "A\udc00B", "\ud83d"):
        r = Run()
        check("(c) model surrogate %r -> HoiSauError" % (bad,), raises_hs(hs.kiem, F, "loi", 3, bad, K0, K1))
        check("(c) model surrogate %r -> 0 cau SQL" % (bad,),
              raises_hs(hs.phan_tich, F, "loi", 3, bad, K0, K1, r) and r.calls == [])
    check("(c) cap surrogate hop le (emoji that) van qua", hs.kiem(F, "loi", 3, "M\U0001F600", K0, K1) == (K0, K1))

    # ---------------------------------------------------------------- (d) thu tu cat walk
    w = hs.sql_walk(F, [("line", 3)], K0, K1)
    hang = ("CASE split_part(k, ':', 1) WHEN 'symptom' THEN 0 WHEN 'work_station' THEN 1 WHEN 'equipment' THEN 2 "
            "WHEN 'material' THEN 3 ELSE 4 END")
    check("(d) sql_walk ORDER BY hang loai, k truoc LIMIT", w.endswith("ORDER BY %s, k LIMIT %d" % (hang, hs.WALK_NUT_TOI_DA)))
    b = hs.sql_bang_chung(F, [("line", 3)], K0, K1)
    check("(d) sql_bang_chung: walk lay 5001 theo hang", ("ORDER BY %s, k LIMIT %d" % (hang, hs.WALK_NUT_TOI_DA + 1)) in b)
    check("(d) sql_bang_chung: wk giu 5000 theo hang", ("wk AS (SELECT k FROM wk1 ORDER BY %s, k LIMIT %d)"
                                                        % (hang, hs.WALK_NUT_TOI_DA)) in b)
    check("(d) sql_bang_chung: dong ra theo hang loai nut",
          b.endswith("ORDER BY CASE s.node_type WHEN 'symptom' THEN 0 WHEN 'work_station' THEN 1 WHEN 'equipment' "
                     "THEN 2 WHEN 'material' THEN 3 ELSE 4 END, 1, 2, 5, 6, 7"))
    check("(d) SQL xac dinh giua cac lan sinh", b == hs.sql_bang_chung(F, [("line", 3)], K0, K1))
    # Mo phong ORDER BY bang Python: nghi pham truoc, roi loai khac, roi ma
    ks = ["line:3", "process:9", "material:12", "symptom:7", "equipment:1", "work_station:5", "material:011", "team:2"]
    hg = {t: i for i, t in enumerate(hs.LOAI_UU_TIEN)}
    check("(d) thu tu hang loai",
          sorted(ks, key=lambda k: (hg.get(k.split(":")[0], 4), k))[:4]
          == ["symptom:7", "work_station:5", "equipment:1", "material:011"])

    # ---------------------------------------------------------------- (e) hai bang khi chi_so=loi
    rows = [mau(True, 100, 7), mau(False, 100, 7)]
    rows += [tu("symptom", "S%02d" % i, True, i) for i in range(25)]
    rows += [tu("part_material", "P%02d" % i, True, 100 + i) for i in range(23)]
    r = Run(cham=rows, bang=[("material", 40, "P22", True, None, None, None, None, None, None, 9),
                             ("symptom", 70, "S24", True, None, None, None, None, None, None, 9)])
    out = hs.phan_tich(F, "loi", 3, None, K0, K1, r)
    np_, lk = out["nghi_pham"], out["nghi_pham_linh_kien"]
    check("(e) nghi_pham chi symptom, 20 dong, tong 25",
          len(np_) == 20 and all(x["loai"] == "symptom" for x in np_) and out["so_nghi_pham"] == 25
          and np_[0]["ma"] == "S24")
    check("(e) nghi_pham_linh_kien chi part_material, 20 dong, tong 23 (khong bi symptom chiem cho)",
          len(lk) == 20 and all(x["loai"] == "part_material" for x in lk) and out["so_nghi_pham_linh_kien"] == 23
          and lk[0]["ma"] == "P22")
    wk = [c for c in r.calls if c[0].startswith("WITH wk")]
    check("(e) mot lan walk cho ca hai bang (40 ma)", len(wk) == 1 and len(wk[0][1][2]) == 40
          and wk[0][1][1].count("material") == 20 and wk[0][1][1].count("symptom") == 20)
    check("(e) bang chung gan dung bang", lk[0]["id"] == [40] and np_[0]["id"] == [70]
          and lk[0]["bang_chung"]["walk"][0]["nut"] == "material:40")
    # chi part, khong symptom -> nghi_pham rong, linh kien van co
    r = Run(cham=[mau(True, 100, 7), mau(False, 100, 7), tu("part_material", "P1", True, 3)])
    out = hs.phan_tich(F, "loi", 3, None, K0, K1, r)
    check("(e) chi part: nghi_pham [] tong 0, linh kien 1",
          out["nghi_pham"] == [] and out["so_nghi_pham"] == 0 and out["so_nghi_pham_linh_kien"] == 1)
    # dung: mot bang (equipment + work_station chung phut), khong khoa linh kien
    rows = [mau(True, 3000, 7, 500), mau(False, 12000, 28, 2000)]
    rows += [tu("equipment", "E%02d" % i, True, 10 + i) for i in range(15)]
    rows += [tu("work_station", "W%02d" % i, True, 50 + i) for i in range(15)]
    out = hs.phan_tich(F, "dung", 3, None, K0, K1, Run(cham=rows))
    check("(e) dung: mot bang 20 dong tron loai, tong 30, khong nghi_pham_linh_kien",
          len(out["nghi_pham"]) == 20 and out["so_nghi_pham"] == 30 and "nghi_pham_linh_kien" not in out
          and {x["loai"] for x in out["nghi_pham"]} == {"equipment", "work_station"})

    # ---------------------------------------------------------------- sql_line_nut
    s = hs.sql_line_nut()
    check("sql_line_nut: chi $1 / $2, node_type line, co LIMIT",
          "$1::text" in s and "$2::text" in s and "n.node_type = 'line'" in s and "$3" not in s
          and s.endswith("LIMIT %d" % hs.LINE_NUT_TOI_DA))


def b11b1_tester(F, K0, K1):
    """B11b1 tester (05/10): ca co tinh lam hong (e) hai bang, (a) lich, cham_diem loc loai."""
    M = [mau(True, 100, 7), mau(False, 400, 28)]
    # E1. cung ma 'X1' o symptom va part_material -> hai bang, bang chung gan dung loai nut (symptom:300 / material:500)
    r = Run(cham=M + [tu("symptom", "X1", True, 5), tu("part_material", "X1", True, 9)],
            bang=[("symptom", 300, "X1", True, "loi_hien_tuong", "work_station", 200, 2, None, None, 7),
                  ("material", 500, "X1", True, "dung_vat_tu", "po", 9, 1, None, None, 7)])
    o = hs.phan_tich(F, "loi", 3, None, K0, K1, r)
    s_, p_ = o["nghi_pham"], o["nghi_pham_linh_kien"]
    check("E1 cung ma X1: moi bang 1 dong, so dung loai",
          len(s_) == 1 and len(p_) == 1 and s_[0]["so_ky"] == 5 and p_[0]["so_ky"] == 9
          and s_[0]["loai"] == "symptom" and p_[0]["loai"] == "part_material")
    check("E1 bang chung khong lan: symptom id [300], linh kien id [500]: %r / %r" % (s_[0]["id"], p_[0]["id"]),
          s_[0]["id"] == [300] and p_[0]["id"] == [500])
    # E2. chi symptom -> khoa linh kien van co, rong, tong 0
    o = hs.phan_tich(F, "loi", 3, None, K0, K1, Run(cham=M + [tu("symptom", "S1", True, 5)]))
    check("E2 chi symptom: nghi_pham_linh_kien [] / 0",
          o.get("nghi_pham_linh_kien") == [] and o.get("so_nghi_pham_linh_kien") == 0 and o["so_nghi_pham"] == 1)
    # E3. 3 symptom + 25 part: tong rieng, part cat 20, symptom khong bi part chiem cho
    rows = M + [tu("symptom", "S%d" % i, True, 1) for i in range(3)] + \
        [tu("part_material", "P%02d" % i, True, 1000 + i) for i in range(25)]
    o = hs.phan_tich(F, "loi", 3, None, K0, K1, Run(cham=rows))
    check("E3 tong rieng 3 / 25, dai 3 / 20",
          (o["so_nghi_pham"], o["so_nghi_pham_linh_kien"], len(o["nghi_pham"]), len(o["nghi_pham_linh_kien"]))
          == (3, 25, 3, 20))
    # E4. cham_diem loc loai rong / loai la -> 0 nghi pham, mau van doc
    m4, ds, tg = hs.cham_diem(M + [tu("symptom", "S1", True, 5)], ())
    check("E4 cham_diem loai=() -> [] / 0, mau giu", ds == [] and tg == 0 and m4["ky"]["so"] == 100)
    # A1. moi ngay co lich deu thieu phut (None) -> tb None, khong 0
    t = hs.tong_lich([(D(2026, 6, 1), True, None, "A", None, 1, 1, None, None, 5),
                      (D(2026, 6, 2), True, None, "A", None, 1, 1, None, None, 5)], D(2026, 6, 1))
    check("A1 ngay co lich khong co phut -> tb None (khong 0): %r" % t["ky"]["phut_tb_ngay_co_lich"],
          t["ky"]["phut_tb_ngay_co_lich"] is None and t["ky"]["phut_ke_hoach"] is None)
    # A2. 31/12 -> 01/01: ngay khong lich 01/01 co phut 999 -> khong vao tb, van vao tong
    t = hs.tong_lich([(D(2025, 12, 31), True, 480, "A", None, 1, 1, None, None, 5),
                      (D(2026, 1, 1), False, 999, None, None, 0, 0, None, None, 0)], D(2025, 12, 31))
    check("A2 qua nam: tb 480, tong 1479", t["ky"]["phut_tb_ngay_co_lich"] == 480 and t["ky"]["phut_ke_hoach"] == 1479)
    # A3. phut am (du lieu hong) khong bi doi dau / bo — in dung so (luat 5: khong giau)
    t = hs.tong_lich([(D(2026, 6, 1), True, -60, "A", None, 1, 1, None, None, 5)], D(2026, 6, 1))
    check("A3 phut am in dung so -60", t["ky"]["phut_tb_ngay_co_lich"] == -60)


if __name__ == "__main__":
    sys.exit(main())
