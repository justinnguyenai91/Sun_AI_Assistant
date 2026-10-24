# -*- coding: utf-8 -*-
"""MUSE-C8 - dong_oee_kho + lich_su line_khong_gop (app/ai/moc_noi_tai.py).

0 Groq/MES/kho. Chay: python tests/test_moc_kho_muse.py (tu Backend).
"""
import io
import logging
import math
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import kiem_so as K  # noqa: E402
from app.ai import moc_noi_tai as M  # noqa: E402
from app.planner import chi_so  # noqa: E402

fails = 0
n_ca = 0
NAN, INF = float("nan"), float("inf")
ZWSP = "\u200b"


def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def kho(line="SA01", date="2026-09-01", work=480.0, loss=30.0, out=1000.0,
        loi=10.0, ideal=400.0, tact=0, **kw):
    d = {"date": date, "line_code": line, "work_minutes": work,
         "line_loss_minutes": loss, "out_qty": out, "defect_qty_manual": loi,
         "ideal_minutes": ideal, "no_tact_qty": tact}
    d.update(kw)
    return d


def so_la(moc, vi):
    t = M.van_ban_moc(moc, vi)
    return t, K.kiem(t, nguon={"nhan_dinh": [moc]})["so_la"]


def gop_ok(rows, t):
    g = chi_so.gop(rows, t)
    return g if g.get("gop") else None


# ---- 1. dau vao rac
check("rac None -> []", M.dong_oee_kho(None) == [])
check("rac [] -> []", M.dong_oee_kho([]) == [])
check("rac dict -> []", M.dong_oee_kho({"a": 1}) == [])
check("rac chuoi -> []", M.dong_oee_kho("SA01") == [])
check("rac so -> []", M.dong_oee_kho(5) == [])
check("rac generator", M.dong_oee_kho(x for x in [kho()])[0]["line_code"] == "SA01",
      M.dong_oee_kho(x for x in [kho()]))
check("bo phan tu khong dict", M.dong_oee_kho([None, 5, "x", kho()])[0]["actual_qty"] == 1000.0,
      M.dong_oee_kho([None, 5, "x", kho()]))

# ---- 2. gop co ban + thu tu + nhan dau
r = M.dong_oee_kho([kho(line="B"), kho(line="A")])
check("moi line mot dong", len(r) == 2, r)
check("sap xep theo khoa", [d.get("line_code") for d in r] == ["A", "B"], r)
check("khong khoa %", all(all("%" not in k and "_pct" not in k and "_percent" not in k
      for k in d) for d in r), r)
check("khong khoa thua", all(set(d) <= {"line_code", "work_minutes", "loss_minutes",
      "operating_minutes", "ideal_minutes", "actual_qty", "defect_count"} for d in r), r)
d = M.dong_oee_kho([kho(line="SA01"), kho(line=" sa01" + ZWSP)])[0]
check("trung khoa chuan hoa -> 1 dong", M.dong_oee_kho([kho(line="SA01"), kho(line=" sa01" + ZWSP)])
      and len(M.dong_oee_kho([kho(line="SA01"), kho(line=" sa01" + ZWSP)])) == 1, d)
check("trung thi cong ca hai", d["actual_qty"] == 2000.0, d)
check("nhan giu dong dau", d["line_code"] == "SA01", d)

# ---- 3. ngay khong lich
r = M.dong_oee_kho([kho(work=480.0, loss=30.0, out=1000.0, ideal=400.0),
                    kho(work=None, loss=5.0, out=100.0, ideal=50.0)])
check("ngay None: work chi 480", r[0].get("work_minutes") == 480.0, r)
check("ngay None: loss van cong", r[0].get("loss_minutes") == 35.0, r)
check("ngay None: sl van cong (H15a)", r[0].get("actual_qty") == 1100.0, r)
check("ngay None: ideal van cong", r[0].get("ideal_minutes") == 450.0, r)
check("operating = work-loss", r[0].get("operating_minutes") == 445.0, r)
r = M.dong_oee_kho([kho(work=None), kho(work=None)])
# (a): ngay khong lich dem work=0 thay vi bo -> phai HONG.
check("moi ngay None -> bo work", "work_minutes" not in r[0], r)
check("moi ngay None -> bo loss", "loss_minutes" not in r[0], r)
check("moi ngay None -> bo operating", "operating_minutes" not in r[0], r)
r = M.dong_oee_kho([kho(work=0, loss=0, out=0, loi=0, ideal=0)])
check("work 0 giu 0 (khac None)", r[0].get("work_minutes") == 0, r)
check("work 0 thi gop bao mau<=0", [m["ma"] for m in chi_so.gop(r, "oa").get("ly_do_ma") or []] == ["mau_le_0"]
      and "m\u1eabu" in __import__("app.ai.khung_tra_loi", fromlist=["x"]).ly_do_gop(chi_so.gop(r, "oa")["ly_do_ma"], "vi"),
      chi_so.gop(r, "oa"))

# ---- 4. no_tact
r = M.dong_oee_kho([kho(line="A", ideal=400.0, tact=0), kho(line="A", ideal=50.0, tact=3)])
check("no_tact>0 -> bo ideal A", "ideal_minutes" not in r[0], r)
r = M.dong_oee_kho([kho(line="A", ideal=400.0, tact=0), kho(line="B", ideal=50.0, tact=0)])
check("B van co ideal", [d for d in r if d.get("line_code") == "B"][0]["ideal_minutes"] == 50.0, r)
r = M.dong_oee_kho([dict(kho(), no_tact_qty=None)])
check("no_tact None (co khoa) -> bo ideal", "ideal_minutes" not in r[0], r)
d = dict(kho())
del d["no_tact_qty"]
r = M.dong_oee_kho([d])
check("no_tact thieu khoa -> bo ideal (khong doan)", "ideal_minutes" not in r[0], r)
check("no_tact 0 -> giu ideal", M.dong_oee_kho([kho(tact=0)])[0]["ideal_minutes"] == 400.0)

# ---- 5. ma line
check("so 101 -> '101'", M.dong_oee_kho([kho(line=101)])[0]["line_code"] == "101",
      M.dong_oee_kho([kho(line=101)]))
for bad in (None, "", "   ", [], {}, ZWSP):
    r = M.dong_oee_kho([kho(line=bad)])
    check("ma rac %r -> dong khong line_code" % (bad,), "line_code" not in r[0], r)
r = M.dong_oee_kho([kho(line=None), kho(line="")])
check("dong khong ma gom 1 dong", len(r) == 1, r)
check("dong khong ma o cuoi", M.dong_oee_kho([kho(line=None), kho(line="B")])[-1].get("line_code") is None,
      M.dong_oee_kho([kho(line=None), kho(line="B")]))

# ---- 6. o hong: bo khoa phu thuoc
r = M.dong_oee_kho([kho(out="abc")])
check("out hong -> bo actual", "actual_qty" not in r[0], r)
check("out hong -> loi van giu", r[0]["defect_count"] == 10.0, r)
r = M.dong_oee_kho([kho(loss="abc")])
check("loss hong -> bo loss", "loss_minutes" not in r[0], r)
check("loss hong -> bo operating", "operating_minutes" not in r[0], r)
check("loss hong -> work van giu", r[0]["work_minutes"] == 480.0, r)
r = M.dong_oee_kho([kho(work="abc", loss=5.0)])
check("work hong -> bo work", "work_minutes" not in r[0], r)
r = M.dong_oee_kho([kho(ideal=NAN)])
check("ideal NaN -> bo ideal", "ideal_minutes" not in r[0], r)
r = M.dong_oee_kho([kho(loss=INF)])
check("loss inf -> bo loss", "loss_minutes" not in r[0], r)
r = M.dong_oee_kho([kho(out=True)])
check("bool -> bo actual", "actual_qty" not in r[0], r)
r = M.dong_oee_kho([kho(work=1e308), kho(work=1e308)])
check("tran inf -> bo work", "work_minutes" not in r[0], r)
r = M.dong_oee_kho([kho(loss=-5.0)])
check("so am GIU trong tong", r[0]["loss_minutes"] == -5.0, r)
check("so am thi gop tu choi", not chi_so.gop(r, "oa").get("gop"), chi_so.gop(r, "oa"))
check("'1.234' la so", M.dong_oee_kho([kho(out="1.234")])[0]["actual_qty"] == 1.234)

# ---- 7. tich hop gop khop tay (>=3 bo, co ngay None + no_tact)
bo1 = [kho(line="A", work=480.0, loss=30.0, out=1000.0, loi=10.0, ideal=400.0, tact=0),
       kho(line="A", work=None, loss=5.0, out=100.0, loi=1.0, ideal=50.0, tact=0),
       kho(line="B", work=240.0, loss=240.0, out=500.0, loi=50.0, ideal=100.0, tact=0)]
bo2 = [kho(line="A", work=100.0, loss=10.0, out=200.0, loi=4.0, ideal=80.0, tact=0),
       kho(line="A", work=100.0, loss=10.0, out=200.0, loi=4.0, ideal=80.0, tact=5),
       kho(line="C", work=50.0, loss=5.0, out=50.0, loi=5.0, ideal=10.0, tact=0),
       kho(line="C", work=None, loss=2.0, out=5.0, loi=0.0, ideal=1.0, tact=0)]
bo3 = [kho(line="X", work=60.0, loss=6.0, out=90.0, loi=9.0, ideal=54.0, tact=0),
       kho(line="X", work=None, loss=1.0, out=9.0, loi=1.0, ideal=5.0, tact=0),
       kho(line="Y", work=120.0, loss=12.0, out=180.0, loi=0.0, ideal=108.0, tact=0),
       kho(line="Z", work=30.0, loss=3.0, out=40.0, loi=2.0, ideal=27.0, tact=0)]
for bi, bos in enumerate((bo1, bo2, bo3)):
    out = M.dong_oee_kho(bos)
    tw = sum(chi_so.so(x["work_minutes"]) for x in bos if x["work_minutes"] is not None)
    tl = sum(chi_so.so(x["line_loss_minutes"]) for x in bos)
    to = sum(chi_so.so(x["out_qty"]) for x in bos)
    td = sum(chi_so.so(x["defect_qty_manual"]) for x in bos)
    ti = sum(chi_so.so(x["ideal_minutes"]) for x in bos
             if chi_so.so(x.get("no_tact_qty")) == 0)
    co_ideal = all(chi_so.so(x.get("no_tact_qty")) == 0 for x in bos)
    for t in ("oa", "oq", "defect"):
        g = gop_ok(out, t)
        check("bo%d %s gop duoc" % (bi, t), g is not None, (bi, t, chi_so.gop(out, t)))
    check("bo%d oa tay" % bi, abs(gop_ok(out, "oa")["gia_tri"] - round((tw - tl) / tw * 100, 2)) < 1e-9,
          (chi_so.gop(out, "oa"), tw, tl))
    check("bo%d oq tay" % bi, abs(gop_ok(out, "oq")["gia_tri"] - round((to - td) / to * 100, 2)) < 1e-9)
    check("bo%d defect tay" % bi,
          abs(gop_ok(out, "defect")["gia_tri"] - round(td / to * 100, 2)) < 1e-9)
    if co_ideal:
        check("bo%d op tay" % bi,
              abs(gop_ok(out, "op")["gia_tri"] - round(ti / (tw - tl) * 100, 2)) < 1e-9,
              (chi_so.gop(out, "op"), ti, tw, tl))
        check("bo%d oee tay" % bi, gop_ok(out, "oee") is not None)
    else:
        check("bo%d co no_tact -> op khong gop" % bi, not chi_so.gop(out, "op").get("gop"))

# dot bien (c): ghi 0 thay vi bo khoa khi o hong -> phai HONG (o hong moi dong -> mat cot -> khong gop)
r = M.dong_oee_kho([kho(out="abc"), kho(line="B", out="xyz")])
check("(c) o hong het -> oq khong gop", not chi_so.gop(r, "oq").get("gop"), chi_so.gop(r, "oq"))
check("(c) o hong het -> defect khong gop", not chi_so.gop(r, "defect").get("gop"))
# dot bien (d): TB cong % theo dong thay vi SS (bo1: oa TB=(92.71+0)/2=46.36 khac SS 61.81)
_d1 = M.dong_oee_kho(bo1)
_ss = chi_so.gop(_d1, "oa")["gia_tri"]
_tb = round(sum(chi_so.gop([x], "oa")["gia_tri"] for x in _d1) / len(_d1), 2)
check("(d) SS khac TB cong (bat duoc dot bien)", abs(_ss - _tb) > 1.0, (_ss, _tb))
check("(d) oa dung SS 61.81", _ss == 61.81, _ss)

# van_ban so_la cho ca 3 bo tich hop (moi so in ra co nguon)
for bi, bos in enumerate((bo1, bo2, bo3)):
    out = M.dong_oee_kho(bos)
    for t in ("oee", "oa", "op", "oq", "defect"):
        m = M.tinh_moc(out, {"so_dong": len(out)}, None, M.lich_su(out, out, None, t))
        for vi in ("vi", "en"):
            _t, _la = so_la(m, vi)
            check("van bo%d %s %s so la rong" % (bi, t, vi), not _la, (_la, _t))

# lich_su hien MES + cu kho
hien = [{"line": "A", "work_minutes": 480.0, "loss_minutes": 35.0, "operating_minutes": 445.0,
         "ideal_minutes": 450.0, "actual_qty": 1100.0, "defect_count": 11.0},
        {"line": "B", "work_minutes": 240.0, "loss_minutes": 24.0, "operating_minutes": 216.0,
         "ideal_minutes": 200.0, "actual_qty": 500.0, "defect_count": 5.0}]
cu1 = [kho(line="A", work=400.0, loss=40.0, out=900.0, loi=9.0, ideal=360.0, tact=0),
       kho(line="B", work=200.0, loss=20.0, out=400.0, loi=4.0, ideal=180.0, tact=0)]
cu2 = [kho(line="A", work=300.0, loss=30.0, out=800.0, loi=8.0, ideal=270.0, tact=0)]
ls = M.lich_su(hien, M.dong_oee_kho(cu1), M.dong_oee_kho(cu2), "oee")
check("lich_su kho: co + theo line", ls["co"] and ls["theo"] == "line", ls)
check("lich_su kho: 2 line", len(ls["line"]) == 2, ls.get("line"))
# dot bien (d): TB cong % trong _gop_ls thay vi SS -> phai HONG.
# hien oa SS=(445+216)/720*100=91.81, TB cong=(92.71+90.0)/2=91.35/91.36.
ls_oa = M.lich_su(hien, M.dong_oee_kho(cu1), M.dong_oee_kho(cu2), "oa")
check("(d) lich_su hien oa SS 91.81", (ls_oa.get("hien") or {}).get("gia_tri") == 91.81,
      ls_oa.get("hien"))
check("(d) lich_su cu oa 90.0", [x.get("gia_tri") for x in ls_oa.get("so") or []] == [90.0, 90.0],
      ls_oa.get("so"))

# ---- 8. muc 2: line khop nhung khong gop
# B ky truoc: operating = 0 (work == loss) -> OP tung line khong gop (mau <= 0)
# nhung ca bang van gop (tong mau > 0) nen phia cu van duoc so theo luat cu.
cu_op = [kho(line="A", work=100.0, loss=10.0, out=200.0, loi=2.0, ideal=80.0, tact=0),
         kho(line="B", work=100.0, loss=100.0, out=200.0, loi=2.0, ideal=80.0, tact=0)]
hien_op = [{"lineCode": "A", "work_minutes": 100.0, "loss_minutes": 10.0, "operating_minutes": 90.0,
            "ideal_minutes": 85.0},
           {"lineCode": "B", "work_minutes": 100.0, "loss_minutes": 10.0, "operating_minutes": 90.0,
            "ideal_minutes": 85.0}]
ls = M.lich_su(hien_op, M.dong_oee_kho(cu_op), M.dong_oee_kho([kho(line="A", work=100.0, loss=10.0, out=200.0, loi=2.0, ideal=80.0, tact=0)]), "op")
bo = [b for b in ls.get("bo") or [] if b.get("ly_do") == "line_khong_gop"]
_bk = bo[0]["so"] if bo else None
check("line_khong_gop co bo", len(bo) == 1, ls.get("bo"))
check("line_khong_gop so=1", _bk == 1, bo)
check("so line van 1", len(ls["line"]) == 1, ls.get("line"))
check("ghi chu vi co so 1", any("1 line" in g and "kh\u00f4ng g\u1ed9p" in g
      for g in ls.get("ghi_chu") or []), ls.get("ghi_chu"))
m = M.tinh_moc(hien_op, {"so_dong": 2}, None, ls)
t, la = so_la(m, "vi")
check("van vi: so la rong", not la, (la, t))
t_en, la_en = so_la(m, "en")
check("van en: so la rong", not la_en, (la_en, t_en))
check("van en co cau EN", "cannot be aggregated" in t_en, t_en)
check("van en khong chu Viet", not re.search("[ạảã\u00e0\u00e1\u00e2\u1ea5\u1ea7\u1ea9\u1eab\u1ead\u0103\u1eaf\u1eb1\u1eb3\u1eb5\u1eb7\u0111\u01a1\u1edb\u1edd\u1edf\u1ee1\u1ee3\u01b0\u1ee9\u1eeb\u1eed\u1eef\u1ef1\u1ef3\u00fd\u1ef7\u1ef9\u1ef5\u1ef5\u1ef5\u1ef5\u1ef5]" + "|[\\u1ef3\\u1ef5\\u1ef7\\u1ef9\\u1ef5]", t_en.split("History by")[-1] if "History by" in t_en else t_en), t_en)
# khong khop + khong gop dem rieng (B cu operating=0 nhu tren)
cu_mix = [kho(line="A", work=100.0, loss=10.0, out=200.0, loi=2.0, ideal=80.0, tact=0),
          kho(line="B", work=100.0, loss=100.0, out=200.0, loi=2.0, ideal=80.0, tact=0),
          kho(line="ZZZ", work=50.0, loss=5.0, out=100.0, loi=1.0, ideal=40.0, tact=0)]
hien_mix = hien_op + [{"lineCode": "QQQ", "work_minutes": 50.0, "loss_minutes": 5.0,
                       "operating_minutes": 45.0, "ideal_minutes": 40.0}]
ls2 = M.lich_su(hien_mix, M.dong_oee_kho(cu_mix), M.dong_oee_kho([kho(line="A", work=100.0, loss=10.0, out=200.0, loi=2.0, ideal=80.0, tact=0)]), "op")
b1 = [b for b in ls2.get("bo") or [] if b.get("ly_do") == "line_khong_gop"]
b2 = [b for b in ls2.get("bo") or [] if b.get("ly_do") == "line_thieu"]
_kg = b1[0]["so"] if b1 else None
_th = b2[0]["so"] if b2 else None
check("mix: khong_gop=1", _kg == 1, ls2.get("bo"))
check("mix: thieu=1 (QQQ)", _th == 1, ls2.get("bo"))
# (f): dem line KHONG khop vao line_khong_gop -> phai HONG.
# hien QQQ khong khop ky so: dung phai line_thieu=1, line_khong_gop van 1 (B).
check("(f) QQQ khong dem vao khong_gop", _kg == 1 and _th == 1,
      ls2.get("bo"))
check("(f) tong khop: khong_gop + thieu = 2", _kg is not None and _th is not None and _kg + _th == 2,
      ls2.get("bo"))

# ---- 9. loi bat ngo -> [] + warning, khong in du lieu
class X(dict):
    @property
    def get(self):  # type: ignore[override]
        raise RuntimeError("boom-x")

h = logging.getLogger(M.__name__)
rec = []
class H(logging.Handler):
    def emit(self, record):
        rec.append(record.getMessage())
hd = H()
h.addHandler(hd)
try:
    r = M.dong_oee_kho([X(a=1)])
    check("loi bat ngo -> []", r == [], r)
    check("warning ten loi", any("RuntimeError" in m for m in rec), rec)
    check("khong in du lieu", not any("boom-x" in m for m in rec), rec)
finally:
    h.removeHandler(hd)

print("%s \u2014 %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, n_ca))
sys.exit(1 if fails else 0)
