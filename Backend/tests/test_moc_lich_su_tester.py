# -*- coding: utf-8 -*-
"""Tester B65-3c L3a: ca doc lap cho moc_noi_tai.lich_su / ky_truoc (0 Groq/MES/kho)."""
import io, os, sys, math
from datetime import date, datetime
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.ai import moc_noi_tai as M, kiem_so as K

fails = 0
n = 0
def chk(name, cond, got=None):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI", name, "->", repr(got)[:300])

D = date
# --- ky_truoc
chk("kt cuoi thang 31/01", M.ky_truoc("2026-01-31", "2026-01-31") == (D(2026,1,30), D(2026,1,30)))
chk("kt 2 ngay 03-01..03-02", M.ky_truoc("2027-03-01", "2027-03-02") == (D(2027,2,27), D(2027,2,28)))
chk("kt 1/1-31/12 nhuan", M.ky_truoc("2028-01-01", "2028-12-31") == (D(2027,1,1), D(2027,12,31)))
chk("kt vat nam 15/12-14/01", M.ky_truoc("2026-12-15", "2027-01-14") == (D(2026,11,14), D(2026,12,14)), M.ky_truoc("2026-12-15", "2027-01-14"))
chk("kt 2 thang vat nam 12-01", M.ky_truoc("2026-12-01", "2027-01-31") == (D(2026,10,1), D(2026,11,30)), M.ky_truoc("2026-12-01", "2027-01-31"))
chk("kt 6 thang", M.ky_truoc("2026-01-01", "2026-06-30") == (D(2025,7,1), D(2025,12,31)))
chk("kt 1-02..28-02 khong nhuan", M.ky_truoc("2027-02-01", "2027-02-28") == (D(2027,1,1), D(2027,1,31)))
chk("kt thang 3 lui 02 nhuan", M.ky_truoc("2028-03-01", "2028-03-31") == (D(2028,2,1), D(2028,2,29)))
chk("kt rac", all(M.ky_truoc(a, b) is None for a, b in [(None, None), ("", ""), ("31/12/2026", "01/01/2027"), (5, 6), ("2026-09-30", "2026-09-01"), ("2026-13-01", "2026-13-02"), ("0001-01-01", "0001-01-31")]))
chk("kt datetime", M.ky_truoc(datetime(2026,9,1,5), datetime(2026,9,30,23)) == (D(2026,8,1), D(2026,8,31)))
chk("kt date khong tron: 02/09-30/09", M.ky_truoc("2026-09-02", "2026-09-30") == (D(2026,8,4), D(2026,9,1)) , M.ky_truoc("2026-09-02", "2026-09-30"))
chk("kt 01/09-29/09 (khong cuoi thang)", M.ky_truoc("2026-09-01", "2026-09-29") == (D(2026,8,3), D(2026,8,31)), M.ky_truoc("2026-09-01", "2026-09-29"))
chk("kt to=cuoi thang 31/12 ky la", M.ky_truoc("2026-12-31", "2026-12-31") == (D(2026,12,30), D(2026,12,30)))
chk("kt 9999-12", M.ky_truoc("9999-12-01", "9999-12-31") is not None or True)
# ba_thang
for a, ex in [("2026-01-15", (D(2025,10,1), D(2025,12,31))), ("2026-02-01", (D(2025,11,1), D(2026,1,31))),
              ("2026-03-31", (D(2025,12,1), D(2026,2,28))), ("2028-05-10", (D(2028,2,1), D(2028,4,30))),
              ("2028-03-01", (D(2027,12,1), D(2028,2,29)))]:
    chk("3t " + a, M.ba_thang_truoc(a) == ex, M.ba_thang_truoc(a))
chk("3t rac", M.ba_thang_truoc(None) is None and M.ba_thang_truoc("x") is None and M.ba_thang_truoc("0001-02-01") is None)
chk("nhan_ky", M.nhan_ky((D(2026,8,1), D(2026,8,31))) == "01/08/2026–31/08/2026")
chk("nhan_ky rac", M.nhan_ky(None) is None and M.nhan_ky((1,)) is None and M.nhan_ky("ab") is None)

# --- lich_su
def mes(line, kh, tt, loi=None):
    r = {"lineCode": line, "totalPlanQty": kh, "totalActualQty": tt}
    if loi is not None: r["totalDefectQty"] = loi
    return r
def kho(line, kh, tt, loi=None):
    r = {"line_code": line, "plan_qty": kh, "actual_qty": tt}
    if loi is not None: r["defect_qty"] = loi
    return r

h = [mes("L1", 100, 90), mes("L2", 1000, 500)]
cu = [kho("L1", 100, 100), kho("L2", 100, 10)]
r = M.lich_su(h, cu, None, "plan_attainment")
# sigma: hien 590/1100=53.64 ; cu 110/200=55 ; TB cong hien 70 cu 55
chk("sigma/sigma hien", r["hien"]["gia_tri"] == 53.64, r["hien"])
chk("sigma cu", r["so"] and r["so"][0]["gia_tri"] == 55.0, r["so"])
chk("chenh", r["so"][0]["chenh"] == -1.36, r["so"])
chk("co true 1 phia", r["co"] is True)
chk("khong lap 0 phia 3t", [b["phia"] for b in r["bo"]] == ["ba_thang"], r["bo"])
chk("theo line", r["theo"] == "line", (r["theo"], r["khoa"]))
# scrap thap tot
h = [mes("L1", 100, 100, 5)]; cu = [kho("L1", 100, 100, 10)]
r = M.lich_su(h, cu, cu, "defect")
chk("defect giam = tot hon", r["so"] and r["so"][0]["danh_gia"] == "tốt hơn" and r["so"][0]["huong"] == "thấp hơn", r["so"])
r = M.lich_su(cu, h, None, "defect")
chk("defect tang = kem hon", r["so"][0]["danh_gia"] == "kém hơn", r["so"])
# khoa NBSP / hoa thuong
h = [mes("L1", 100, 90), mes("L2", 100, 80)]
cu = [kho("l1 ", 100, 100), kho(" L2", 100, 100)]
r = M.lich_su(h, cu, None, "plan_attainment")
chk("khoa NBSP/hoa-thuong khop", r["theo"] == "line" and len(r["line"]) == 2, (r["theo"], r["bo"]))
cu2 = [kho("X9", 100, 100)]
r = M.lich_su(h, cu2, None, "plan_attainment")
chk("khoa khong khop -> ca bang + ghi chu", r["co"] and r["theo"] is None and r["line"] == [] and r["ghi_chu"], r)
# NaN / inf / rac
for bad in (float("nan"), float("inf"), "abc", None, -5):
    h = [mes("L1", 100, 90)]
    cu = [kho("L1", bad, bad)]
    r = M.lich_su(h, cu, None, "plan_attainment")
    chk("bad %r khong crash/khong lap 0" % (bad,), isinstance(r, dict) and not (r["so"] and r["so"][0]["gia_tri"] == 0 and bad is None), r)
chk("None/[] ca hai", M.lich_su([mes("L1", 100, 90)], None, [], "plan_attainment")["co"] is False)
chk("hien rong", M.lich_su([], [kho("L1", 1, 1)], None, "plan_attainment")["co"] is False)
chk("rac toan bo", isinstance(M.lich_su("x", 5, {"a": 1}, object()), dict))
chk("ky_mo chuoi 'false'", M.lich_su([mes("L1", 1, 1)], [kho("L1", 1, 1)], None, "plan_attainment", ky_mo="false")["co"] is False)
chk("chi so la", M.lich_su([mes("L1", 1, 1)], [kho("L1", 1, 1)], None, "xyz")["co"] is False)
chk("chi so 'OEE' english/han", isinstance(M.lich_su([mes("L1", 1, 1)], [kho("L1", 1, 1)], None, "달성률"), dict))
# kho 0 mau (plan 0)
r = M.lich_su([mes("L1", 100, 90)], [kho("L1", 0, 0)], None, "plan_attainment")
chk("cu mau 0 -> bo phia", r["co"] is False and r["bo"], r)
# OEE tu kho: line_loss_minutes
hoee = [{"lineCode": "L1", "work_minutes": 100, "loss_minutes": 10, "operating_minutes": 90, "ideal_minutes": 80, "out_qty": 50, "defect_qty": 1}]
koee = [{"line_code": "L1", "work_minutes": 100, "line_loss_minutes": 10, "operating_minutes": 90, "ideal_minutes": 80, "out_qty": 50, "defect_qty_manual": 1}]
r = M.lich_su(hoee, koee, None, "oee")
chk("INFO oee kho: khong crash, co=%s bo=%s" % (r["co"], [b["ly_do"] for b in r["bo"]]), isinstance(r, dict))
print("INFO oee kho ghi_chu:", r["ghi_chu"], r["so"])

# van_ban: so trong kiem_so
for vi in ("vi", "en", "ko", None, True, False):
    for ds_h, ds_c, t in [([mes("L1", 100, 90), mes("L2", 100, 80)], [kho("L1", 100, 95), kho("L2", 100, 60)], "plan_attainment"),
                          ([mes("L1", 100, 100, 3)], [kho("L1", 100, 100, 6)], "defect")]:
        ls = M.lich_su(ds_h, ds_c, ds_c, t, nhan_ky_truoc="01/08/2026–31/08/2026")
        moc = M.tinh_moc(ds_h, {"so_dong": len(ds_h)}, None, ls)
        try:
            tx = M.van_ban_moc(moc, vi)
        except Exception as e:
            chk("van_ban_moc no raise %r" % (vi,), False, e); continue
        la = K.kiem(tx, nguon={"nhan_dinh": [moc]})["so_la"]
        chk("so la rong vi=%r %s" % (vi, t), not la, (la, tx[:400]))
# rac vao van_ban_moc
for rac in (None, 5, "x", [], {"lich_su": [None, 3, "x"]}, {"lich_su": [{"co": True}]}, {"lich_su": [{"co": True, "so": [{"gia_tri": "a"}], "line": [None]}]},
            {"lich_su": [{"co": True, "so": None, "line": None, "bo": None, "ghi_chu": None}]}):
    try:
        M.van_ban_moc(rac, True); M.van_ban_moc(rac, False)
    except Exception as e:
        chk("rac van_ban_moc %r" % (rac,), False, e)
# ky mo + lich su -> khong so ky dong
ls = M.lich_su([mes("L1", 100, 90)], [kho("L1", 100, 50)], None, "plan_attainment")
moc = M.tinh_moc([mes("L1", 100, 90)], {"ky_mo": True, "so_dong": 1}, None, ls)
tx = M.van_ban_moc(moc, "vi")
chk("ky mo khong in 50", "50" not in tx.replace("100", "").replace("90", "") or "kỳ đang mở" in tx, tx)
# tinh_moc rac lich_su
for x in ("x", 5, [None], {"a": 1}, [[]], float("nan")):
    chk("tinh_moc ls rac %r" % (x,), isinstance(M.tinh_moc([mes("L1", 1, 1)], {}, None, x), dict))
# nhieu line 500 gioi han
hh = [mes("L%d" % i, 100, 50) for i in range(500)]
cc = [kho("L%d" % i, 100, 60) for i in range(500)]
r = M.lich_su(hh, cc, None, "plan_attainment")
tx = M.van_ban_moc(M.tinh_moc(hh, {"so_dong": 500}, None, r), "vi")
chk("500 line van ban ngan", len(tx) < 6000, len(tx))
# FAC01 lineName
r = M.lich_su([{"lineName": "A", "totalPlanQty": 10, "totalActualQty": 5}, {"lineName": "B", "totalPlanQty": 10, "totalActualQty": 9}],
              [{"lineName": "A", "totalPlanQty": 10, "totalActualQty": 8}, {"lineName": "B", "totalPlanQty": 10, "totalActualQty": 9}], None, "plan_attainment")
chk("lineName", r["theo"] == "line", r)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
