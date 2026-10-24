# -*- coding: utf-8 -*-
"""MUSE-C9 v3 tester (S3): so voi goc cd2b886 + khoa tho + ca pha. Offline.
Goc: dat bien SUN_GOC_PHEP_TINH = duong dan worktree goc (co Backend/app); khong co thi bo qua phan so goc."""
import importlib.util
import io
import itertools
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import phep_tinh as P  # noqa: E402
from app import response_blocks as RB  # noqa: E402

fails = 0
n = 0


def check(ten, ok, extra=""):
    global fails, n
    n += 1
    if not ok:
        fails += 1
        print("SAI ", ten, str(extra)[:200])


SX = [{"lineCode": "FC01", "totalPlanQty": 1000, "totalActualQty": 950, "plan_attainment_percent": 95.0},
      {"lineCode": "FC02", "totalPlanQty": 500, "totalActualQty": 400, "plan_attainment_percent": 80.0}]
LOI = [{"symptom": "Short", "defect_count": 30, "totalActualQty": 10000, "defect_percent": 0.3},
       {"symptom": "Open", "defect_count": "12", "totalActualQty": 8000, "defect_percent": 0.15}]
DUNG = [{"line": "L1", "loss_minutes": 120}, {"line": "L2", "loss_minutes": "95,5"}]
OEE = [{"line": "L1", "oee_pct": 72.0, "actualQty": 1000, "defectQty": 10}, {"line": "L2", "oee_pct": 40.0, "actualQty": 400, "defectQty": 40}]
BANG = {"sx": SX, "loi": LOI, "dung": DUNG, "oee": OEE, "rong": [], "la": [{"x": 1}, {"x": None}], "am": [{"totalActualQty": -5, "lineCode": "A"}, {"totalActualQty": 3, "lineCode": "B"}]}
COTS = ["totalActualQty", "totalPlanQty", "plan_attainment_percent", "defect_count", "loss_minutes", "oee_pct", "actualQty",
        "lineCode", "mystery", "wip_qty", "", None, 5, "x'y", "a\\1b", "%s"]
LOAIS = list(P.LOAI) + ["la", None, 3]
LANGS = ["vi", "en", "en-US", "ko", None, ""]

# ---------- so voi goc
goc = os.environ.get("SUN_GOC_PHEP_TINH", "")
G = None
if goc and os.path.exists(os.path.join(goc, "Backend/app/ai/phep_tinh.py")):
    # nap ban goc nhu module rieng, cung package app (chi doi file phep_tinh)
    spec = importlib.util.spec_from_file_location("app.ai.phep_tinh_goc", os.path.join(goc, "Backend/app/ai/phep_tinh.py"))
    G = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(G)


def gtri(kq):
    return [(k.get("gia_tri"), k.get("don_vi")) for k in kq.get("ket_qua", [])], bool(kq.get("khong_tinh_duoc")), kq.get("loai")


so_dau_vao = 0
if G is not None:
    rnd = random.Random(9)
    for i in range(900):
        sp = {"loai": rnd.choice(LOAIS)}
        if rnd.random() < .8:
            sp["cot"] = rnd.choice(COTS)
        if rnd.random() < .2:
            sp["dong"] = rnd.choice(["FC01", "FC02", "Short", "L1", "zz", None, {"a": 1}])
        if rnd.random() < .2:
            sp["muc_tieu"] = rnd.choice([100, 0, -5, "abc", 1e9, None])
        rows = BANG[rnd.choice(list(BANG))]
        lg = rnd.choice(LANGS)
        try:
            a = G.tinh(sp, rows, lang=lg)
            ea = None
        except Exception as e:  # noqa: BLE001
            a, ea = None, type(e).__name__
        try:
            b = P.tinh(sp, rows, lang=lg)
            eb = None
        except Exception as e:  # noqa: BLE001
            b, eb = None, type(e).__name__
        so_dau_vao += 1
        if ea or eb:
            check("goc-so %d exception goc=%s moi=%s %r" % (i, ea, eb, sp), ea == eb)
            continue
        check("goc-so %d %r %r" % (i, sp, lg), gtri(a) == gtri(b), (gtri(a), gtri(b)))
        # kiem_spec cong khai: y het tung byte
        cot_co = set(rows[0]) if rows else set()
        check("goc-kiem_spec %d %r" % (i, sp), repr(G.kiem_spec(sp, cot_co)) == repr(P.kiem_spec(sp, cot_co)))
    for bad in (None, 5, "", [], {}, {"loai": "tong", "cot": 5}, {"loai": "tong", "cot": "zz"}, {"loai": "x"},
                {"loai": "chenh_lech", "dong": {"a": 1}}, {"loai": "chenh_lech", "dong": "x" * 500},
                {"loai": "con_thieu_ke_hoach", "muc_tieu": -3}, {"loai": "con_thieu_ke_hoach", "muc_tieu": "rac"}):
        check("goc-kiem_spec-cung %r" % (bad,), repr(G.kiem_spec(bad, {"a"})) == repr(P.kiem_spec(bad, {"a"})))
        check("goc-kiem_spec-none %r" % (bad,), repr(G.kiem_spec(bad)) == repr(P.kiem_spec(bad)))
else:
    print("INFO khong co goc, bo qua so goc")

# ---------- khoa tho khong lot ra
THO = ["totalActualQty", "totalPlanQty", "defect_count", "loss_minutes", "oee_pct", "plan_attainment_percent", "actualQty", "defectQty"]
CASES = [("tong", {"cot": "totalActualQty"}, SX), ("trung_binh", {"cot": "oee_pct"}, OEE), ("trung_binh", {"cot": "defect_percent"}, LOI),
         ("tong", {"cot": "loss_minutes"}, DUNG), ("ty_trong", {"cot": "totalActualQty"}, SX), ("ppm", {}, LOI),
         ("tren_1000", {}, LOI), ("chenh_lech", {"cot": "totalActualQty", "dong": ["FC01", "FC02"]}, SX),
         ("dem", {"cot": "lineCode"}, SX), ("dem", {}, SX), ("tong", {"cot": "plan_attainment_percent"}, SX),
         ("tong", {"cot": "zz_no"}, SX), ("trung_binh", {"cot": "totalActualQty"}, SX)]
for loai, kw, rows in CASES:
    for lg in ("vi", "en"):
        sp = dict(kw, loai=loai)
        if "dong" in sp:
            sp["dong"] = sp["dong"]
        r = P.tinh(sp, rows, lang=lg)
        v = P.khoi_van_ban(r, lg)
        tho_kq = " | ".join([str(k.get("nhan")) for k in r.get("ket_qua", [])] + [str(r.get("cong_thuc"))] + [str(g) for g in r.get("ghi_chu", [])]
                            + [str(r.get("khong_tinh_duoc"))])
        for t in THO:
            check("tho-truong %s %s %s co %s" % (loai, kw, lg, t), t not in tho_kq or t in str(kw.get("cot")) and "khong_tinh" in tho_kq and False, tho_kq)
        for t in THO:
            check("tho %s %s %s co %s" % (loai, kw, lg, t), t not in v or t in str(kw) and False, v)
        if lg == "en":
            v2 = v.replace(" phút", "")  # don_vi giu nguyen theo de (goc cung vay)
            check("en %s %s co chu Viet" % (loai, kw), not re.search(r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", v2), v)

# ---------- ca pha: nhan loi, lang la, cot rac
orig = RB.column_label
for ten, fn in (("None", lambda c, l="vi": None), ("rong", lambda c, l="vi": ""), ("nem", lambda c, l="vi": 1 / 0),
                ("bs", lambda c, l="vi": "Tỷ lệ \\1 %s %"), ("so", lambda c, l="vi": 7)):
    RB.column_label = fn
    try:
        for loai, kw, rows in CASES:
            for lg in LANGS:
                try:
                    r = P.tinh(dict(kw, loai=loai), rows, lang=lg)
                    v = P.khoi_van_ban(r, lg)
                    check("pha %s %s %s None" % (ten, loai, lg), "None" not in v, v)
                except Exception as e:  # noqa: BLE001
                    check("pha %s %s %s NEM %s" % (ten, loai, lg, e), False)
        for m in ("không có dòng", "dòng 3 thiếu cột a/b", None, 5, "", "tổng sl không hữu hạn", "OA: dòng 1 thiếu cột x; OP: không có dòng"):
            try:
                P._ly_do_gop(m, "en"); P._ly_do_gop(m, "vi")
                check("pha ly_do_gop %s %r" % (ten, m), True)
            except Exception as e:  # noqa: BLE001
                check("pha ly_do_gop %s %r NEM %s" % (ten, m, e), False)
    finally:
        RB.column_label = orig

# trung nhan / ds_nhan
check("ds_nhan trung", P._ds_nhan(["actualQty", "actual_qty", "actualQty"], "vi", "/").count("/") == 0 or P._ds_nhan(["actualQty", "actual_qty"], "vi", "/") == P._ten_cot("actualQty", "vi"))
check("ds_nhan list rong", P._ds_nhan([], "vi") == "")
check("ds_nhan khong list", P._ds_nhan(None, "vi") == "None")
check("mong _nhieu_cot==ds_nhan", P._nhieu_cot(["a", "b"], "vi") == "a, b" and P._ds_gach(["a", "b"], "en") == "a/b")
# BAI56 v5 (tester sua, chi doi dau vao): ly do gop la MA + tham so (g["ly_do_ma"]), khong con la cau Viet
_g7 = {"ly_do_ma": [{"ma": "thieu_cot", "dong": 7, "cot": ["sl", "work"]}]}
check("ly_do_gop giu so dong", "7" in str(P._ly_do_gop(_g7, "en")), P._ly_do_gop(_g7, "en"))
# ma la -> khong in lai chuoi tho; cau chung cua ktl (khong nem)
_gl = {"ly_do_ma": [{"ma": "mau la khong biet"}]}
check("ly_do_gop mau la", P._ly_do_gop(_gl, "en") == "cannot be combined" and "mau la" not in P._ly_do_gop(_gl, "en"),
      P._ly_do_gop(_gl, "en"))
# BAI56 vong 3: lang ko nay ra cau tieng Han (truoc do roi ve vi); cot thieu -> "열"
check("ngay ranh gioi/lang ko = ko", "열" in (P.tinh({"loai": "tong", "cot": "zz"}, SX, lang="ko").get("khong_tinh_duoc") or ""))
check("spec cot sai kieu khong in rac", "12345" not in (P.tinh({"loai": "tong", "cot": 12345}, SX, lang="en").get("khong_tinh_duoc") or ""))
check("kiem_spec cong khai giu khoa tho", "zz_no" in P.kiem_spec({"loai": "tong", "cot": "zz_no"}, {"a"})[1], P.kiem_spec({"loai": "tong", "cot": "zz_no"}, {"a"}))

print("so dau vao so goc:", so_dau_vao)
print(("DAT — 0 loi / %d ca" % n) if not fails else ("HONG — %d loi / %d ca" % (fails, n)))
sys.exit(1 if fails else 0)
