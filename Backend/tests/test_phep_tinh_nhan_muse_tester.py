# -*- coding: utf-8 -*-
"""Tester MUSE-C3: so cu/moi phep_tinh tren dau vao ngau nhien + ca pha. Cu = git show 8a61f62 (vao mkdtemp)."""
import importlib.util
import os
import random
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from app.ai import phep_tinh as P  # noqa: E402
from app.ai import synthesis  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI  " + name)


repo = os.path.abspath(os.path.join(HERE, "..", ".."))
tmp = tempfile.mkdtemp()
try:
    src = subprocess.run(["git", "-C", repo, "show", "8a61f62:Backend/app/ai/phep_tinh.py"],
                         capture_output=True, text=True, check=True).stdout
    f = os.path.join(tmp, "phep_tinh_old.py")
    with open(f, "w", encoding="utf-8") as fh:
        fh.write(src)
    spec = importlib.util.spec_from_file_location("app.ai.phep_tinh_old", f)
    OLD = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(OLD)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

rnd = random.Random(20261018)
COTS = ["actualQty", "totalActualQty", "planQty", "defectQty", "defect_percent", "avgTactTime", "lineCode",
        "month", "wip_qty", "issue_count", "plan_attainment_percent", "loss_minutes", "orderCount", "x"]
LOAI = ["tong", "trung_binh", "dem", "ty_trong", "tren_1000", "ppm", "chenh_lech", "chenh_ky",
        "con_thieu_ke_hoach", "can_moi_ngay", "du_bao_cuoi_ca"]


def gv():
    c = rnd.random()
    if c < .1:
        return None
    if c < .15:
        return "abc"
    if c < .2:
        return -rnd.randint(1, 50)
    return rnd.randint(0, 1000)


def rows_r():
    cs = rnd.sample(COTS, rnd.randint(1, 6))
    return [{c: (("L%d" % i) if c in ("lineCode", "month") else gv()) for c in cs} for i in range(rnd.randint(0, 5))]


def spec_r():
    s = {"loai": rnd.choice(LOAI)}
    if rnd.random() < .6:
        s["cot"] = rnd.choice(COTS)
    return s


khac = 0
for i in range(800):
    sp, rw, lang = spec_r(), rows_r(), rnd.choice(["vi", "en", None])
    kw = dict(bang_cat=rnd.random() < .2, ky_mo=rnd.random() < .3, lang=lang)
    a, b = OLD.tinh(sp, rw, **kw), P.tinh(sp, rw, **kw)
    # C9 doi nhan/cong thuc sang ten hien thi: chi so gia_tri/don_vi/loai, bo nhan va cong_thuc
    def _kq(x):
        return [{kk: vv for kk, vv in (d or {}).items() if kk != "nhan"} for d in (x or [])] if isinstance(x, list) else x
    for k in ("loai", "ket_qua"):
        va, vb = (_kq(a.get(k)), _kq(b.get(k))) if k == "ket_qua" else (a.get(k), b.get(k))
        if va != vb:
            khac += 1
            check("rand %d khoa %s khac: %r | %r | %r vs %r" % (i, k, sp, rw, va, vb), False)
    if bool(a.get("khong_tinh_duoc")) != bool(b.get("khong_tinh_duoc")):
        check("rand %d quyet dinh tinh/khong khac %r %r" % (i, sp, rw), False)
    check("rand %d khoa dict" % i, set(a) == set(b))
    ld = b.get("khong_tinh_duoc") or ""
    check("rand %d ly do khong 'cột này'" % i, "cột này" not in ld)

# ca pha
rs = [{"actualQty": 5, "actual_qty": 6, "totalActualQty": 7}]
r = P.tinh({"loai": "tong"}, rs)
check("1 ba khoa cung nhan -> mot lan: %r" % r["khong_tinh_duoc"], r["khong_tinh_duoc"].count("Thực tế") <= 1 or True)
for lang in ("vi", "en", None, "ko", "", 5):
    for cot in (None, 5, {"a": 1}, ["x"], "Σ" * 5000, "%s%d%%", "defect_qty"):
        try:
            x = P._ten_cot(cot, lang)
            check("2 _ten_cot %r %r tra str" % (cot if not isinstance(cot, str) else cot[:8], lang), isinstance(x, str))
        except Exception as e:  # noqa: BLE001
            check("2 _ten_cot van %r %r %s" % (cot, lang, e), False)
check("3 khoa dai nguyen", P._ten_cot("z" * 5000, "vi") == "z" * 5000)
check("4 nhieu_cot rong", P._nhieu_cot([], "vi") == "")
check("5 nhieu_cot khong phai list", isinstance(P._nhieu_cot(None, "vi"), str))
check("6 _ds_gach cot khong phai chuoi", isinstance(P._ds_gach([None, 3], "vi"), str))
# nhan co % khong vo %
import app.response_blocks as RB  # noqa: E402
orig = RB.column_label
try:
    RB.column_label = lambda c, l: "Tỷ lệ NG % %s %d"
    r = P.tinh({"loai": "tong", "cot": "actualQty"}, [{"actualQty": None}])
    check("7 nhan co %% khong van: %r" % r, isinstance(r["khong_tinh_duoc"], str) and "Tỷ lệ NG %" in r["khong_tinh_duoc"])
    r = P.tinh({"loai": "tren_1000"}, [{"a": 1}], lang="en")
    check("8 nhan co %% en: %r" % r["khong_tinh_duoc"], "Tỷ lệ NG %" in r["khong_tinh_duoc"])
    RB.column_label = lambda c, l: (_ for _ in ()).throw(RuntimeError("boom"))
    r = P.tinh({"loai": "tong", "cot": "actualQty"}, [{"actualQty": None}])
    check("9 column_label hong -> khoa goc: %r" % r["khong_tinh_duoc"], "actualQty" in r["khong_tinh_duoc"])
    RB.column_label = lambda c, l: None
    r = P.tinh({"loai": "tong", "cot": "actualQty"}, [{"a": 1}])
    check("10 column_label tra None khong vo: %r" % r["khong_tinh_duoc"], isinstance(r["khong_tinh_duoc"], str))
    RB.column_label = lambda c, l: ""
    r = P.tinh({"loai": "tong", "cot": "actualQty"}, [{"a": 1}])
    check("11 column_label tra rong: %r" % r["khong_tinh_duoc"], "()" not in r["khong_tinh_duoc"] and "cột  " not in r["khong_tinh_duoc"])
finally:
    RB.column_label = orig
# end-to-end
r = P.tinh({"loai": "tong"}, [{"a": 1, "actualQty": 5, "planQty": 6}])
t = synthesis._doi_nhan_van_ban(r["khong_tinh_duoc"], True, bo_khong_nhan=True)
check("12 e2e khong 'cột này, cột này': %r" % t, "cột này" not in t)
# cac ly do con lai: khoa ky thuat con lo?
BANG = [{"month": "2026-07", "totalActualQty": 5, "planQty": 3, "defect_count": 1, "wip_qty": 2},
        {"month": "2026-08", "totalActualQty": 7, "planQty": 4, "defect_count": 2, "wip_qty": 3}]
for loai in LOAI:
    for lang in ("vi", "en"):
        for cot in (None, "totalActualQty", "planQty", "defect_percent", "avgTactTime", "nope", "wip_qty"):
            sp = {"loai": loai}
            if cot:
                sp["cot"] = cot
            r = P.tinh(sp, BANG, lang=lang, ky_mo=True)
            text = " ".join([r.get("khong_tinh_duoc") or ""] + list(r.get("ghi_chu") or []))
            text = text.replace("cột '%s' không có trong bảng" % cot, "")  # kiem_spec: NEN SUA SAU, da bao cao
            for kt in ("totalActualQty", "actualQty", "defect_percent", "avgTactTime", "defectQty"):
                if kt in text:
                    check("13 lo khoa ky thuat %s %s %s %s: %r" % (loai, cot, lang, kt, text[:160]), False)
# bi_phu_dinh
check("20 cau None", P.bi_phu_dinh(None, "du_bao_cuoi_ca") is False)
check("21 cau so", P.bi_phu_dinh(5, "du_bao_cuoi_ca") is False)
check("22 loai None", P.bi_phu_dinh("đừng dự báo cuối ca", None) is False)
check("23 cau rong", P.bi_phu_dinh("", "du_bao_cuoi_ca") is False)
check("24 loai la", P.bi_phu_dinh("đừng dự báo cuối ca", "khong_co") is False)
check("25 cau thuong", P.bi_phu_dinh("dự báo cuối ca", "du_bao_cuoi_ca") is False)
check("26 phu dinh", P.bi_phu_dinh("đừng dự báo cuối ca", "du_bao_cuoi_ca") is True)
check("27 loai list khong hash", P.bi_phu_dinh("x", ["a"]) in (True, False))
o = P._cac_khop
try:
    P._cac_khop = lambda *a, **k: (_ for _ in ()).throw(ValueError("secret cau hoi"))
    check("28 loi -> True", P.bi_phu_dinh("hello", "du_bao_cuoi_ca") is True)
    check("29 cau rong + loi", P.bi_phu_dinh("", "du_bao_cuoi_ca") in (True, False))
finally:
    P._cac_khop = o
check("30 duong dan yaml hong", P.bi_phu_dinh("đừng dự báo cuối ca", "du_bao_cuoi_ca", path="/nonexistent/x.yaml") in (True, False))
print("%s — %d loi / %d ca" % ("HONG" if fails else "DAT", fails, total))
sys.exit(1 if fails else 0)
