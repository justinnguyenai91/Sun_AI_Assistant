# -*- coding: utf-8 -*-
"""B65-3b luot 1 — ca CO TINH LAM HONG cua tester (doc lap voi test_so_chi_so_chung.py). 0 Groq / MES / DB.
Dot bien dung mkdtemp (xoa dung bien do)."""
import copy
import datetime as dt
import io
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import gio_vn  # noqa: E402
from app.ai import nhan_dinh as N  # noqa: E402
from app.planner import chi_so as C  # noqa: E402
from app.yaml_chat import YamlChatLoi  # noqa: E402  # BAI58 policy (a): broken config YAML raises, it does not fall back
from app import response_blocks as RB  # noqa: E402

fails = 0
n_ca = 0
_ORIG = gio_vn.bay_gio


def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def dat_gio(y, m, d, hh, mm):
    moc = dt.datetime(y, m, d, hh, mm, tzinfo=gio_vn.VN)
    gio_vn.bay_gio = lambda now=None: _ORIG(now if now is not None else moc)


dat_gio(2026, 10, 15, 14, 0)
DONG = ("2026-09-01", "2026-09-30")
MO = ("2026-10-01", "2026-10-31")
CAM = ("không đạt", "dòng đạt", "vẫn tính là đạt", "đạt ngưỡng", "đã đạt", "fail", "pass")


def tts(nd, cs):
    return [s["trang_thai"] for s in nd["trang_thai"] if s["chi_so"] == cs]


def L(line, kh=None, tt=None, loi=None, **kw):
    r = {"lineCode": line}
    if kh is not None:
        r["totalPlanQty"] = kh
    if tt is not None:
        r["totalActualQty"] = tt
    if loi is not None:
        r["totalDefectQty"] = loi
    r.update(kw)
    return r


# ---- 1. khong nguong: 0 loi dat / khong dat, ca ky dong + ky mo, moi chi so trong so
ROWS = [L("A", 100, 120, 0), L("B", 100, 50, 1), L("C", 100, 100, 5)]
for ky in (DONG, MO):
    nd = N.nhan_dinh(copy.deepcopy(ROWS), ky=ky, nguong={})
    vt = N.van_ban(nd)
    check("1 khong nguong ky=%s: khong co dat/khong dat" % (ky[0],),
          not any(s in (N.TT_DAT, N.TT_KHONG_DAT) for s in [x["trang_thai"] for x in nd["trang_thai"]]))
    check("1 khong nguong ky=%s: co_nguong False" % (ky[0],), nd["co_nguong"] is False)
    check("1 khong nguong ky=%s: van ban khong co loi cham (%s)" % (ky[0], [c for c in CAM if c in vt]),
          not any(c in vt for c in CAM), vt)
    check("1 khong nguong: ky_mo_nguong rong", nd["ky_mo_nguong"] == {}, nd["ky_mo_nguong"])

# ---- 2. TB cong % bi cam: gop = tong tu / tong mau
g = C.gop([L("A", 1, 1, 0), L("B", 1000, 10, 0)], "plan_attainment")
check("2 gop dat KH = 11/1001 khong phai TB 50.5", g["gia_tri"] == round(11 / 1001 * 100, 2), g)
g = C.gop([{"oee_pct": 90}, {"oee_pct": 50}], "oee")
check("2 bang chi co cot % -> khong gop", g["gop"] is False and g["gia_tri"] is None, g)

# ---- 3. chieu sai: thap_tot chi nhan max, cao_tot chi min
for cs, ok, sai in (("oee", {"min": 95}, {"max": 95}), ("defect", {"max": 1.5}, {"min": 1.5}),
                    ("op", {"min": 95}, {"max": 95}), ("yield", {"min": 98}, {"max": 98})):
    nd_sai = N.nhan_dinh([L("A", 100, 90, 1, oee_pct=50, oa_pct=80, op_pct=80, oq_pct=90)], ky=DONG,
                         nguong={}, nguong_gia_dinh={cs: sai})
    check("3 nguong lech chieu %s %s -> khong cham" % (cs, sai), not nd_sai["co_nguong"], nd_sai["trang_thai"])
    nd_ok = N.nhan_dinh([L("A", 100, 90, 1, oee_pct=50, oa_pct=80, op_pct=80, oq_pct=90)], ky=DONG,
                        nguong={}, nguong_gia_dinh={cs: ok})
    check("3 nguong dung chieu %s %s -> co cham" % (cs, ok), nd_ok["co_nguong"], nd_ok["trang_thai"])
    nd_both = N.nhan_dinh([L("A", 100, 90, 1, oee_pct=50)], ky=DONG, nguong={}, nguong_gia_dinh={cs: {"min": 1, "max": 99}})
    check("3 min+max cho chi so %s mot chieu -> khong cham" % cs, not nd_both["co_nguong"])

# ---- 4. tran 100: OA / OQ / OEE > 100 -> bat thuong, khong 'vuot ke hoach'; OP > 100 bat thuong
for cs, col in (("oa", "oa_pct"), ("oq", "oq_pct"), ("oee", "oee_pct"), ("op", "op_pct")):
    nd = N.nhan_dinh([L("A", 100, 90, 0, **{col: 101.5}), L("B", 100, 90, 0, **{col: 80})], ky=DONG, nguong={},
                     nguong_gia_dinh={cs: {"min": 70}})
    check("4 %s 101.5 -> bat thuong" % cs, tts(nd, cs)[:1] == [N.TT_BAT_THUONG], tts(nd, cs))
    check("4 %s 101.5 khong 'vuot ke hoach'" % cs, not any(v["chi_so"] == cs for v in nd["vuot_ke_hoach"]), nd["vuot_ke_hoach"])
    nd = N.nhan_dinh([L("A", 100, 90, 0, **{col: 100.004})], ky=DONG, nguong={}, nguong_gia_dinh={cs: {"min": 70}})
    check("4 %s 100.004 lam tron 100.0 khong bat thuong" % cs, tts(nd, cs) == [N.TT_DAT], tts(nd, cs))
    nd = N.nhan_dinh([L("A", 100, 90, 0, **{col: -0.5})], ky=DONG, nguong={}, nguong_gia_dinh={cs: {"min": 70}})
    check("4 %s -0.5 -> bat thuong (so am)" % cs, tts(nd, cs) == [N.TT_BAT_THUONG], tts(nd, cs))

# ---- 5. plan_attainment > 100: dat + ghi chu vuot; defect > 100? (khong tran) ; PO tien do
nd = N.nhan_dinh([L("A", 100, 250, 0)], ky=DONG, nguong={}, nguong_gia_dinh={"plan_attainment": {"min": 95}})
check("5 dat KH 250% voi nguong min 95 -> dat + vuot 150", tts(nd, "plan_attainment") == [N.TT_DAT]
      and nd["vuot_ke_hoach"] and nd["vuot_ke_hoach"][0]["vuot"] == 150.0, nd["vuot_ke_hoach"])

# ---- 6. dong khong san luong
dat_gio(2026, 10, 15, 14, 0)
r7383 = [
    {"lineCode": "ARMC", "totalPlanQty": 1000, "totalActualQty": 500, "totalDefectQty": 0, "work_minutes": 1980,
     "loss_minutes": 0, "operating_minutes": 1980, "ideal_minutes": 526.7, "oee_pct": 26.6, "op_pct": 26.6,
     "oa_pct": 100, "oq_pct": 100},
    {"lineCode": "ARMA", "totalPlanQty": 0, "totalActualQty": 0, "totalDefectQty": 0, "oee_pct": None},
    {"lineCode": "PR01", "totalPlanQty": 10, "totalActualQty": 10, "totalDefectQty": 0, "oee_pct": 2319.91,
     "op_pct": 2319.91, "oa_pct": 100, "oq_pct": 100},
    {"lineCode": "X1", "totalPlanQty": 100, "totalActualQty": 70, "totalDefectQty": 0, "oee_pct": 70, "oa_pct": 100,
     "op_pct": 70, "oq_pct": 100},
]
nd = N.nhan_dinh(copy.deepcopy(r7383), ky=MO, nguong={}, nguong_gia_dinh={"oee": {"min": 95}})
k = nd["ky_mo_nguong"].get("oee")
check("6 ky mo oee>=95: co muc ky_mo_nguong", bool(k), nd["ky_mo_nguong"])
if k:
    check("6 N duoi = 2 (ARMC, X1)", sorted(x["ten"] for x in k["duoi"]) == ["ARMC", "X1"], k["duoi"])
    check("6 khoang cach ARMC = 68.4", next(x for x in k["duoi"] if x["ten"] == "ARMC")["khoang_cach"] == 68.4, k["duoi"])
    check("6 PR01 bat thuong rieng", any(b["ten"] == "PR01" for b in k["bat_thuong"]), k["bat_thuong"])
    check("6 ARMA khong san luong rieng", k["khong_san_luong"] == ["ARMA"], k["khong_san_luong"])
    check("6 ky mo trang thai khong co dat/khong dat", all(s["trang_thai"] in (N.TT_KY_MO, N.TT_BAT_THUONG) for s in nd["trang_thai"]),
          [s["trang_thai"] for s in nd["trang_thai"]])
vt = N.van_ban(nd)
check("6 van ban: 'đến giờ có 2 line dưới 95%'", "đến giờ có 2 line dưới 95%" in vt, vt)
check("6 van ban: 68,4 điểm", "68,4 điểm" in vt, vt)
check("6 van ban ky mo khong 'dong khong dat' / 'fail'", "dòng không đạt" not in vt and " fail" not in vt.replace("không gọi", ""), vt)
vte = N.van_ban(nd, False)
check("6 tieng Anh: khong lot tieng Viet 'đến giờ'", "đến giờ" not in vte and "so far 2 lines below 95%" in vte, vte)

# dong ARMA khong nam trong tong 'duoi' ngay ca khi ky DONG khong anh huong (ky dong: cham binh thuong)
nd = N.nhan_dinh(copy.deepcopy(r7383), ky=DONG, nguong={}, nguong_gia_dinh={"oee": {"min": 95}})
check("6 ky dong: khong co ky_mo_nguong", nd["ky_mo_nguong"] == {})
check("6 ky dong: ARMC khong dat", [s["trang_thai"] for s in nd["trang_thai"] if s["ten"] == "ARMC" and s["chi_so"] == "oee"] == [N.TT_KHONG_DAT])

# ---- 7. dat KH ky mo them pcs dung + ranh gioi lam tron
nd = N.nhan_dinh([L("A", 1000, 949), L("B", 1000, 950), L("C", 3, 1)], ky=MO, nguong={},
                 nguong_gia_dinh={"plan_attainment": {"min": 95}})
k = nd["ky_mo_nguong"]["plan_attainment"]
d = {x["ten"]: x for x in k["duoi"]}
check("7 A 949/1000 duoi, them 1 pcs", "A" in d and d["A"]["them_pcs"] == 1, k)
check("7 B 950/1000 dat (khong duoi)", "B" not in d and k["so_dat"] == 1, k)
check("7 C 1/3: 33.33% them 2 pcs (ceil(2.85-1)=2)", d.get("C", {}).get("them_pcs") == 2, d.get("C"))
check("7 can_them_de_dat 95%% x 1000 - 950 = None (da dat)", C.can_them_de_dat(950, 1000, 95) is None)
check("7 can_them_de_dat KH 0 -> None", C.can_them_de_dat(0, 0, 95) is None)
check("7 can_them_de_dat KH am -> None", C.can_them_de_dat(0, -5, 95) is None)
check("7 can_them_de_dat nan -> None", C.can_them_de_dat(float("nan"), 100, 95) is None and C.can_them_de_dat(0, float("inf"), 95) is None)

# ---- 8. rac: NaN / inf / None / chuoi / bool
for bad in (float("nan"), float("inf"), float("-inf"), None, "", "abc", True, [], {}, "1,2,3", "9,5,5"):
    try:
        nd = N.nhan_dinh([L("A", 100, 90, 0, oee_pct=bad, oa_pct=bad)], ky=MO, nguong={}, nguong_gia_dinh={"oee": {"min": 95}})
        vt = N.van_ban(nd)
        ok = not any(s["trang_thai"] == N.TT_DAT for s in nd["trang_thai"] if s["chi_so"] == "oee")
        check("8 oee_pct=%r khong ra 'dat', khong nem loi" % (bad,), ok, nd["trang_thai"])
    except Exception as e:  # noqa: BLE001
        check("8 oee_pct=%r ném lỗi %r" % (bad, e), False)
nd = N.nhan_dinh([L("A", 100, 90, 0, oee_pct="95,5")], ky=DONG, nguong={}, nguong_gia_dinh={"oee": {"min": 95}})
check("8 oee_pct '95,5' doc = 95.5 dat", tts(nd, "oee") == [N.TT_DAT], tts(nd, "oee"))
nd = N.nhan_dinh([L("A", 100, 90, 0, oee_pct=50)], ky=DONG, nguong={}, nguong_gia_dinh={"oee": {"min": "95,5"}})
check("8 nguong chuoi '95,5' -> 95.5 khong dat", tts(nd, "oee") == [N.TT_KHONG_DAT], tts(nd, "oee"))
for bad in (float("nan"), float("inf"), True, None, "x", -5, {}, []):
    nd = N.nhan_dinh([L("A", 100, 90, 0, oee_pct=50)], ky=DONG, nguong={}, nguong_gia_dinh={"oee": {"min": bad}})
    check("8 nguong min=%r -> khong cham (tru -5 hop le)" % (bad,),
          (nd["co_nguong"] is True) if bad == -5 else (nd["co_nguong"] is False), nd["trang_thai"])
nd = N.nhan_dinh([L("A", 100, 90, 0, oee_pct=50)], ky=DONG, nguong={}, nguong_gia_dinh="oee>=95")
check("8 nguong_gia_dinh la chuoi -> bo qua", nd["co_nguong"] is False)
nd = N.nhan_dinh([L("A", 100, 90, 0, oee_pct=50)], ky=DONG, nguong="x", nguong_gia_dinh=None)
check("8 nguong la chuoi -> khong cham", nd["co_nguong"] is False)
nd = N.nhan_dinh(None, ky=DONG)
check("8 rows None -> rong", nd["so_dong"] == 0 and N.van_ban(nd) == "")
nd = N.nhan_dinh([None, 3, "x", {}], ky=DONG)
check("8 rows rac -> rong an toan", N.van_ban(nd) == "")

# ---- 9. ten cot la / trung ten / tieng Anh
nd = N.nhan_dinh([{"lineCode": "A", "OEE %": 50, "oee_pct": 99}], ky=DONG, nguong={}, nguong_gia_dinh={"oee": {"min": 95}})
check("9 hai cot cung chi so: lay cot uu tien oee_pct 99 (dat)", tts(nd, "oee") == [N.TT_DAT], nd["trang_thai"])
nd = N.nhan_dinh([{"lineCode": "A", "oee_pct": 50}], ky=DONG, nguong={}, nguong_gia_dinh={"OEE %": {"min": 95}})
check("9 khoa nguong bang ten cot 'OEE %' -> nhan", tts(nd, "oee") == [N.TT_KHONG_DAT], nd["trang_thai"])
nd = N.nhan_dinh([{"lineCode": "A", "oee_pct": 50}], ky=DONG, nguong={}, nguong_gia_dinh={"tact": {"min": 1}, "ton_kho": {"min": 1}, "xyz": {"min": 1}})
check("9 nguong cho chi so khong_cham / la -> khong cham", nd["co_nguong"] is False)

# ---- 10. H49 / H50: ton kho khong cham; so tuyet doi chi voi nguong gia dinh
rows = [{"lineCode": "A", "stock_qty": 5, "actual_qty": 10}, {"lineCode": "B", "stock_qty": 0, "actual_qty": 0}]
nd = N.nhan_dinh(rows, ky=DONG, nguong={"*": {"san_luong": {"min": 5}}})
check("10 san_luong ngưỡng YAML bi bo (H50 gia_dinh) -> khong cham", nd["co_nguong"] is False, nd["trang_thai"])
nd = N.nhan_dinh(rows, ky=DONG, nguong={}, nguong_gia_dinh={"san_luong": {"min": 5}})
check("10 san_luong ngưỡng gia dinh min 5 -> A dat, B khong", [s["trang_thai"] for s in nd["trang_thai"] if s["chi_so"] == "san_luong"] == [N.TT_DAT, N.TT_KHONG_DAT],
      nd["trang_thai"])
nd = N.nhan_dinh(rows, ky=DONG, nguong={}, nguong_gia_dinh={"ton_kho": {"min": 5}, "stock_qty": {"min": 1}})
check("10 ton kho khong cham du co nguong", not any(s["chi_so"] == "ton_kho" for s in nd["trang_thai"]), nd["trang_thai"])
# nguong gia dinh de len chinh thuc
nd = N.nhan_dinh([L("A", 100, 90, 0)], ky=DONG, nguong={"*": {"plan_attainment": {"min": 95}}}, nguong_gia_dinh={"plan_attainment": {"min": 80}})
check("10 gia dinh 80 de len YAML 95 -> dat, nguon gia_dinh", tts(nd, "plan_attainment") == [N.TT_DAT]
      and nd["trang_thai"][0]["nguong"]["nguon"] == N.NGUON_GIA_DINH, nd["trang_thai"])
nd = N.nhan_dinh([L("A", 100, 90, 0)], ky=DONG, nguong={"FAC01": {"plan_attainment": {"min": 95}}}, nguong_gia_dinh=None, nha_may="DJVN1")
check("10 nguong YAML FAC01 khong ap cho DJVN1 (nha may la)", nd["co_nguong"] is False)
nd = N.nhan_dinh([L("A", 100, 90, 0)], ky=DONG, nguong={"FAC01": {"plan_attainment": {"min": 95}}}, nha_may="FAC01")
check("10 nguong YAML FAC01 ap cho FAC01", tts(nd, "plan_attainment") == [N.TT_KHONG_DAT])
nd = N.nhan_dinh([L("A", 100, 90, 0)], ky=DONG, nguong={"FAC01": {"plan_attainment": {"min": 95}}}, nha_may=None)
check("10 nha may None + nguong rieng FAC01 -> khong cham", nd["co_nguong"] is False)
# H53: ngưỡng gia dinh ap moi nha may
for nm in ("FAC01", "DJVN1", "ZZZ", None):
    nd = N.nhan_dinh([L("A", 100, 90, 0)], ky=DONG, nguong={}, nguong_gia_dinh={"plan_attainment": {"min": 95}}, nha_may=nm)
    check("10 H53 gia dinh ap nha may %r" % (nm,), tts(nd, "plan_attainment") == [N.TT_KHONG_DAT])

# ---- 11. gioi han 31/12 - 01/01 cho ky dang mo
dat_gio(2027, 1, 1, 0, 30)
nd = N.nhan_dinh([L("A", 100, 50)], ky=("2026-12-01", "2026-12-31"), nguong={}, nguong_gia_dinh={"plan_attainment": {"min": 95}})
# L2 v2: 00:30 01/01 van la ngay SX 31/12 (06:00->06:00) -> T12 CON MO (luat cu theo ngay lich coi la dong)
check("11 01/01 00:30: ky T12 con mo (ngay SX 31/12)", nd["ky_mo"] is True, nd["ky_mo"])
nd = N.nhan_dinh([L("A", 100, 50)], ky=("2027-01-01", "2027-01-31"), nguong={}, nguong_gia_dinh={"plan_attainment": {"min": 95}})
check("11 01/01: ky T1/2027 mo", nd["ky_mo"] is True)
dat_gio(2026, 12, 31, 23, 59)
nd = N.nhan_dinh([L("A", 100, 50)], ky=("2026-12-01", "2026-12-31"), nguong={}, nguong_gia_dinh={"plan_attainment": {"min": 95}})
check("11 31/12 23:59: ky T12 con mo", nd["ky_mo"] is True)
dat_gio(2026, 10, 15, 14, 0)

# ---- 12. so YAML hong -> nem YamlChatLoi (BAI58 policy (a)); thieu khoa / sai kieu -> khong cham, khong nem loi
tmp = tempfile.mkdtemp()
try:
    def so_tu(noi_dung):
        p = os.path.join(tmp, "x.yaml")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(noi_dung)
        return C.so_chi_so(p)

    check("12 file khong ton tai -> {}", C.so_chi_so(os.path.join(tmp, "khongco.yaml")) == {})
    # BAI58 policy (a): YAML hong khong con "-> {}" ma nem YamlChatLoi kem ten tep + dong.
    _hong = os.path.join(tmp, "hong.yaml")
    with open(_hong, "w", encoding="utf-8") as _fh:
        _fh.write("chi_so: [\n  : :")
    try:
        C.so_chi_so(_hong)
        err_hong = None
    except YamlChatLoi as e:
        err_hong = e
    check("12 YAML hong -> nem YamlChatLoi kem ten tep + dong", isinstance(err_hong, YamlChatLoi) and "hong.yaml" in str(err_hong) and ("dong" in str(err_hong) or "line" in str(err_hong)), err_hong)
    check("12 chi_so la list -> {}", so_tu("chi_so: [1,2]") == {})
    check("12 file rong -> {}", so_tu("") == {})
    check("12 YAML la scalar -> {}", so_tu("abc") == {})
    check("12 muc thieu chieu -> bo", so_tu("chi_so:\n  a: {ten_vi: A, ten_en: A}") == {})
    check("12 chieu la -> bo", so_tu("chi_so:\n  a: {ten_vi: A, ten_en: A, chieu: xyz}") == {})
    check("12 thieu ten_en -> bo", so_tu("chi_so:\n  a: {ten_vi: A, chieu: cao_tot}") == {})
    check("12 gop la -> bo", so_tu("chi_so:\n  a: {ten_vi: A, ten_en: A, chieu: cao_tot, gop: zzz}") == {})
    check("12 cot la so (khong phai list chuoi) -> bo", so_tu("chi_so:\n  a: {ten_vi: A, ten_en: A, chieu: cao_tot, cot: 5}") == {})
    check("12 cham la -> bo", so_tu("chi_so:\n  a: {ten_vi: A, ten_en: A, chieu: cao_tot, cham: la}") == {})
    ok = so_tu("chi_so:\n  a: {ten_vi: A, ten_en: A, chieu: cao_tot}\n  b: 3\n  1: {ten_vi: A, ten_en: A, chieu: cao_tot}")
    check("12 muc dung giu, muc xau bo rieng", list(ok) == ["a"], list(ok))
    check("12 muc dung: cham mac dinh luon", ok.get("a", {}).get("cham") == "luon", ok)
    ok = so_tu("chi_so:\n  oee: {ten_vi: O, ten_en: O, chieu: cao_tot, gop: nhan_thanh_phan, thanh_phan: [oa, op, oq]}")
    check("12 thanh phan tro toi chi so thieu -> bo thanh phan", ok["oee"]["thanh_phan"] == [], ok)
    # trung ten goi
    t = C._tao_ten(so_tu("chi_so:\n  a: {ten_vi: A, ten_en: A, chieu: cao_tot, ten_goi: [x]}\n  b: {ten_vi: B, ten_en: B, chieu: cao_tot, ten_goi: [x]}"))
    check("12 ten goi trung -> bo ten mo ho, giu ten chuan", "x" not in t and t.get("a") == "a" and t.get("b") == "b", t)
    # nhan_dinh khi so rong (mo phong): thay N.chi_so.SO tam
    luu = dict(C.SO)
    try:
        C.SO.clear()
        nd = N.nhan_dinh([L("A", 100, 90, 0, oee_pct=50)], ky=DONG, nguong={}, nguong_gia_dinh={"oee": {"min": 95}})
        check("12 so rong -> khong trang thai, khong co_nguong, khong nem loi", nd["trang_thai"] == [] and not nd["co_nguong"] and N.van_ban(nd) == "", nd)
        check("12 so rong -> gop 'khong gop'", C.gop([L("A", 1, 1)], "plan_attainment")["gop"] is False)
        check("12 so rong -> chieu_cot None", C.chieu_cot("oee_pct") is None)
    finally:
        C.SO.update(luu)
    # ---- 13. DOT BIEN: sao chep ma, sua, kiem test co bat khong (qua so YAML tam)
    # 13a: dao chieu defect trong so -> chap nhan min thay vi max
    raw = open(C._DUONG_DAN_SO, encoding="utf-8").read()
    dao = re.sub(r"(  defect:\n(?:    .*\n)*?    chieu: )thap_tot", r"\1cao_tot", raw, count=1)
    check("13a dot bien tao duoc", dao != raw)
    p = os.path.join(tmp, "dao.yaml")
    open(p, "w", encoding="utf-8").write(dao)
    so_dao = C.so_chi_so(p)
    check("13a so dao: defect cao_tot (test so phai bat)", so_dao["defect"]["chieu"] == "cao_tot")
    luu = dict(C.SO)
    try:
        C.SO.clear(); C.SO.update(so_dao)
        nd = N.nhan_dinh([L("A", 100, 100, 5)], ky=DONG, nguong={}, nguong_gia_dinh={"defect": {"max": 1.5}})
        check("13a dot bien dao chieu: nguong max bi tu choi -> khong cham (bat duoc)", nd["co_nguong"] is False)
    finally:
        C.SO.clear(); C.SO.update(luu)
    # 13b: bo tran_100 cua oa
    bo = re.sub(r"(  oa:\n(?:    .*\n)*?)    tran_100: true\n", r"\1", raw, count=1)
    check("13b dot bien bo tran_100 tao duoc", bo != raw)
    p = os.path.join(tmp, "bo.yaml")
    open(p, "w", encoding="utf-8").write(bo)
    luu = dict(C.SO)
    try:
        C.SO.clear(); C.SO.update(C.so_chi_so(p))
        nd = N.nhan_dinh([L("A", 100, 90, 0, oa_pct=130)], ky=DONG, nguong={}, nguong_gia_dinh={"oa": {"min": 90}})
        check("13b bo tran_100: OA 130 khong con bat thuong (test A4 phai bat)", tts(nd, "oa") != [N.TT_BAT_THUONG])
    finally:
        C.SO.clear(); C.SO.update(luu)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ---- 13c. vuot ke hoach: "van tinh la dat" chi khi co nguong va da cham dat (H36=c); ky mo / khong nguong -> chi su that
_r = [{"lineCode": "A", "totalPlanQty": 100, "totalActualQty": 120}]
for _vi in (True, False):
    _vb = N.van_ban(N.nhan_dinh(_r, ky=DONG, nguong={}), _vi)
    check("13c khong nguong vi=%s: neu vuot, khong noi dat" % _vi,
          ("vượt kế hoạch 20%" in _vb if _vi else "20% above plan" in _vb)
          and "vẫn tính là đạt" not in _vb and "still counted as met" not in _vb, _vb)
    _vb = N.van_ban(N.nhan_dinh(_r, ky=DONG, nguong={"*": {"plan_attainment": {"min": 95}}}), _vi)
    check("13c co nguong + dat vi=%s: van tinh la dat" % _vi,
          ("Vượt kế hoạch (vẫn tính là đạt): A" in _vb) if _vi else ("Above plan (still counted as met): A" in _vb), _vb)
    _vb = N.van_ban(N.nhan_dinh(_r, ky=MO, nguong={"*": {"plan_attainment": {"min": 95}}}), _vi)
    check("13c ky mo co nguong vi=%s: khong noi dat" % _vi,
          "vẫn tính là đạt" not in _vb and "still counted as met" not in _vb
          and ("vượt kế hoạch 20%" in _vb if _vi else "20% above plan" in _vb), _vb)
check("13c fulfillment khong nguong: chi su that", "vẫn tính là đạt" not in
      N.van_ban(N.nhan_dinh([{"lineCode": "A", "fulfillment_pct": 110}], ky=DONG, nguong={}), True))

# ---- 14. heatmap: chieu tot theo so. So voi regex cu: cac khoa that cua MES
def hm(key, ptype="number"):
    cols = [{"key": "lineCode", "type": "text"}, {"key": "date", "type": "date"}, {"key": key, "type": ptype}]
    rows = [{"lineCode": a, "date": d, key: 1} for a in ("A", "B") for d in ("2026-10-01", "2026-10-02")]
    b = RB._heatmap_block({"rows": rows, "columns": cols})
    return None if b is None else b["lower_is_better"]


cu = lambda k: bool(re.search(r"defect|loss|lỗi|dừng", k, re.I))  # noqa: E731
for key in ("defect_percent", "lossMinutes", "lossCount", "defectCount", "loss_minutes", "totalDefectQty", "defectQty",
            "loss_count", "defect_count", "line_loss_minutes", "loss_productive_minutes", "defect_qty",
            "defect_qty_manual", "lossTime", "defect_ppm", "Defect %", "Số lỗi"):
    # BAI56 v5 (tester sua): "Tỷ lệ lỗi %", "Phút dừng", "Số lần dừng", "Thời gian dừng (phút)" la NHAN, khong nguon nao
    # phat lam khoa hang (khoa that: defect_percent, loss_minutes, loss_count, line_loss_minutes — da co o tren)
    r = hm(key, "percent" if key.endswith("percent") else "number")
    check("14 heatmap %s: thap_tot nhu regex cu (%s)" % (key, cu(key)), r == cu(key), r)
for key in ("oee_pct", "OEE %", "totalActualQty", "plan_attainment_percent", "yield_percent"):
    check("14 heatmap %s khong dao" % key, hm(key, "percent") is False)
check("14 heatmap cot la 'Cột lạ' khong doan chieu (None -> False)", hm("Cột lạ") is False)

gio_vn.bay_gio = _ORIG
print("%d/%d ca dung" % (n_ca - fails, n_ca))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
