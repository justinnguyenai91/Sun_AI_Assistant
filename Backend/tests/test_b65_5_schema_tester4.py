# -*- coding: utf-8 -*-
"""B65-5 schema (BAI 40 SUA 3, _neo) — tester S1t lan 4 doc lap cho sun/B65-5-schema-s3 @ d5f474a (tang 1, LLM gia,
0 Groq / MES / DB that).

L. nv lap nhieu cho nhung cho so khac nhau -> bo (khong doan); cung so -> giu.
D. nv khac cau goc ve dau / hoa-thuong / khoang trang kep / NBSP / zero-width -> van neo dung.
H. Don vi nhan tieng Han 만 / 천 / 억 (ke ca tach khoang trang), "1.5k", "2,5 triệu", "80%".
C. Tu so sanh nam NGOAI nv nhung sat nv: mot cum -> giu; nv chua HAI nguong (mot cum co tu so sanh ngay ngoai nv)
   -> bo (khong chon mot trong hai).
T. cua_toi trong cau dai nhieu "toi" / "minh" (khong dau).
R. Cau rat dai: thoi gian kiem khung tuyen tinh (ban 02cbba0 < 0,2 s o cung dau vao).
O. Dot bien CU tren ma moi: moc bo_chuoi_con / T14 do S3 doi -> y nghia dot bien con giu khong.
E. Dot bien moi (ban sao Backend/app trong mkdtemp, chay lai L/D/H/C/T o tien trinh con) -> moi dot bien lam do
   >= 1 ca DANG DAT o ban goc.
Ca ghi "PHAI SUA" la loi (HONG o d5f474a). Dong "NEN" in ra, khong tinh diem.
Chay: python tests/test_b65_5_schema_tester4.py (tu Backend)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("B655S1T4_CAY") or BACKEND
CON = bool(os.environ.get("B655S1T4_CAY"))
sys.path.insert(0, CAY)
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false",
                   "TRA_KHO_CHAT": ""})
os.environ.pop("HIEU_CAU_KHUNG", None)
import logging  # noqa: E402

logging.disable(logging.CRITICAL)
from app.planner import hieu_cau as hc  # noqa: E402

fails = total = 0
DAT_TEN = []
NEN = []


def check(name, cond, got=None):
    global fails, total
    total += 1
    if cond:
        DAT_TEN.append(name)
    else:
        fails += 1
        if not CON:
            print("SAI ", name, "->", repr(got)[:300])


def nen(name, cond, got=None):
    if not cond:
        NEN.append("%s -> %r" % (name, got))


def kk(khung, cau, tool="san_luong"):
    try:
        return hc.kiem_khung({"kind": "data", "tool": tool, "args": {}, "khung": khung}, cau, {}) or {}
    except Exception as e:  # noqa: BLE001
        return {"LOI": repr(e)}


def ng(cau, nv):
    r = kk({"loai_cau": "lenh_nguong", "lenh_nguong": {"che_do": "ra_lenh", "nguyen_van": cau,
                                                      "nguong": [{"nguyen_van": nv, "gia_tri": 999}]}}, cau, "oee")
    return [x.get("gia_tri") for x in (r.get("lenh_nguong") or {}).get("nguong") or []]


def dt(loai, nv, cau, tool="truy_vet"):
    return kk({"loai_cau": "data", "doi_tuong": [{"loai": loai, "nguyen_van": nv}]}, cau, tool).get("doi_tuong") or []


def ng_l(cau, nv, nv_lenh):
    # lenh_nguong.nguyen_van ngan (cau dai vuot _CUM_TOI_DA thi ca lenh bi bo)
    r = kk({"loai_cau": "lenh_nguong", "lenh_nguong": {"che_do": "ra_lenh", "nguyen_van": nv_lenh,
                                                      "nguong": [{"nguyen_van": nv, "gia_tri": 999}]}}, cau, "oee")
    return [x.get("gia_tri") for x in (r.get("lenh_nguong") or {}).get("nguong") or []]


def ct(nv, cau):
    return dt("cua_toi", nv, cau, "san_luong")


# ================================================================ L. nv lap, so khac nhau
for cau, nv, kv in (
        ("dưới 80 line 1 rồi dưới 80.5 line 2", "dưới 80", []),
        ("dưới 80 line 1 rồi dưới 80 nghìn line 2", "dưới 80", []),
        ("dưới 80 line 1 rồi dưới 80.000 line 2", "dưới 80", []),
        ("dưới 80 line 1 rồi dưới 80,5 line 2", "dưới 80", []),
        ("dưới 80 line 1 rồi dưới 1 800 line 2", "dưới 1 800", [1800.0]),
        ("dưới 1 800 line 1 rồi dưới 800 line 2", "800", []),
        ("dưới 80 ca 1 và dưới 90 ca 2 và lại dưới 80", "dưới 80", [80.0]),
        ("báo khi dưới 80 line 1, dưới 90 line 2", "dưới 90", [90.0]),
        ("dưới 2 nghìn hoặc dưới 2", "dưới 2", []),
        ("dưới 2 hoặc dưới 2k", "dưới 2", [2.0]),
        ("dưới 2 hoặc dưới 2 k", "dưới 2", []),
):
    got = ng(cau, nv)
    check("L nguong %r nv %r -> %r" % (cau, nv, kv), got == kv, got)
nen("L 'dưới 80' lap: mot cho 80, mot cho 80%% -> nen bo (don vi khac)",
    ng("dưới 80 line 1 rồi dưới 80% line 2", "dưới 80") == [], ng("dưới 80 line 1 rồi dưới 80% line 2", "dưới 80"))
for cau, nv, giu in (
        ("lô 24100 và lô 24100-00012", "24100", False),
        ("lô 24100-00012 và lô 24100", "24100", False),
        ("lô 24100 và 1.24100", "24100", False),
        ("lô 24100 và lô 24100 nữa", "24100", True),
        ("lô 24100 ở line 2", "24100", True),
):
    got = dt("lo", nv, cau)
    check("L lo %r nv %r -> %s" % (cau, nv, "giu" if giu else "bo"), bool(got) == giu, got)

# ================================================================ D. dau / hoa / khoang trang / NBSP / zero-width
for cau, nv in (
        ("báo khi OEE dưới 80%", "duoi 80%"),
        ("báo khi OEE duoi 80%", "dưới 80%"),
        ("báo khi OEE DƯỚI 80%", "dưới 80%"),
        ("báo khi OEE dưới 80%", "  DƯỚI 80% "),
        ("báo khi OEE dưới  80%", "dưới 80%"),
        ("báo khi OEE dưới 80%", "dưới   80%"),
        ("báo khi OEE dưới\u00a080%", "dưới 80%"),
        ("báo khi OEE dưới 80%", "dưới\u00a080%"),
        ("báo khi OEE dư\u200bới 80%", "dưới 80%"),
        ("báo khi OEE dưới 80%", "dư\u200bới 80%"),
        ("báo khi OEE du\u031bo\u031b\u0301i 80%", "dưới 80%"),
        ("báo khi OEE dưới 80%", "du\u031bo\u031b\u0301i 80%"),
        ("báo khi OEE dưới\t80%", "dưới 80%"),
):
    got = ng(cau, nv)
    check("D nguong %r nv %r -> [80]" % (cau, nv), got == [80.0], got)
# nhom nghin: NBSP / khoang trang hep giua "1" va "500" = mot so khi canh tu so sanh
for sep in (" ", "\u00a0", "\u202f"):
    cau = "báo khi dưới 1%s500 cái" % sep
    check("D nhom nghin sep %r -> [1500]" % sep, ng(cau, "dưới 1 500") == [1500.0], ng(cau, "dưới 1 500"))
check("D cua_toi 'LINE CỦA TÔI' (hoa) -> giu", len(ct("line của tôi", "xem LINE CỦA TÔI")) == 1,
      ct("line của tôi", "xem LINE CỦA TÔI"))
check("D cua_toi zero-width trong cau -> giu", len(ct("line cua toi", "xem line cu\u200ba toi")) == 1,
      ct("line cua toi", "xem line cu\u200ba toi"))
check("D lo zero-width giua so (an, _chuan bo) -> giu", len(dt("lo", "24100", "lô 24\u200b100")) == 1,
      dt("lo", "24100", "lô 24\u200b100"))

# ================================================================ H. don vi nhan / phan tram
for cau, nv in (
        ("불량 2만 미만", "2만 미만"), ("불량 2만 미만", "2 미만"), ("불량 2 만 미만", "만 미만"),
        ("불량 2 만 미만", "2 만 미만"), ("불량 3천 미만", "3천 미만"), ("불량 3 천 이하", "3 천 이하"),
        ("불량 5억 초과", "5억 초과"), ("불량 5 억 초과", "5 억 초과"), ("불량 1 500 만 미만", "500 만 미만"),
        ("불량 1 500 만 미만", "1 500 만 미만"),
        ("dưới 1.5k cái", "dưới 1.5k"), ("dưới 1.5k cái", "dưới 1.5"), ("dưới 1.5 k cái", "dưới 1.5"),
        ("dưới 1,5k cái", "dưới 1,5"), ("dưới 2,5 triệu", "dưới 2,5"), ("dưới 2,5 triệu", "dưới 2,5 triệu"),
):
    got = ng(cau, nv)
    check("H nguong %r nv %r -> bo (khong ra so sai)" % (cau, nv), got == [], got)
for cau, nv, kv in (
        ("OEE dưới 80%", "dưới 80%", [80.0]), ("OEE dưới 80%", "dưới 80", [80.0]),
        ("OEE dưới 80 %", "dưới 80", [80.0]), ("OEE 80% 미만", "80% 미만", [80.0]), ("OEE 80 % 미만", "80 % 미만", [80.0]),
        ("OEE dưới 80% line 2", "80%", [80.0]), ("OEE dưới 8%", "8%", [8.0]),
):
    got = ng(cau, nv)
    check("H nguong %r nv %r -> %r" % (cau, nv, kv), got == kv, got)

nen("H 'dưới 2.5 tr' (tr = triệu) -> nen bo; can S1 quyet them 'tr' vao don_vi_nhan",
    ng("dưới 2.5 tr cái", "dưới 2.5") == [], ng("dưới 2.5 tr cái", "dưới 2.5"))

# ================================================================ C. tu so sanh ngoai nv, sat nv
for cau, nv, kv in (
        ("OEE dưới 80%", "80%", [80.0]),
        ("OEE dưới mức 80%", "80%", [80.0]),
        ("OEE dưới mức 80%", "mức 80%", [80.0]),
        ("OEE <80%", "80%", [80.0]),
        ("OEE < 80%", "80%", [80.0]),
        ("OEE below 80%", "80%", [80.0]),
        ("OEE dưới-80%", "80%", []),
        ("line 2 dưới 80%", "line 2 dưới", []),
        ("line 2 dưới 80%", "line 2", []),
        ("line 2 dưới 80%", "2 dưới 80%", [80.0]),
        ("line 80 OEE dưới 80%", "line 80", []),
        ("OEE dưới 80% hoặc trên 95%", "dưới 80% hoặc trên 95%", []),
):
    got = ng(cau, nv)
    check("C nguong %r nv %r -> %r" % (cau, nv, kv), got == kv, got)
# nv chua HAI nguong; nguong dau co tu so sanh ngay NGOAI nv -> van la hai nguong -> bo, khong chon mot
for cau, nv in (("OEE dưới 80% hoặc trên 95%", "80% hoặc trên 95%"),
                ("line 2 dưới 80%, line 3 dưới 70%", "80%, line 3 dưới 70%"),
                ("OEE 80% 미만 또는 95% 초과", "80% 미만 또는 95%")):
    got = ng(cau, nv)
    check("C PHAI SUA nv %r chua hai nguong (tu so sanh sat ngoai nv) -> bo" % nv, got == [], got)

# ================================================================ T. cua_toi cau dai nhieu toi / minh
CT = "cho toi xem line cua toi va line cua minh tuan toi"
check("T 'line cua toi' giu", len(ct("line cua toi", CT)) == 1, ct("line cua toi", CT))
check("T 'line cua minh' giu", len(ct("line cua minh", CT)) == 1, ct("line cua minh", CT))
check("T 'minh' (chi o 'cua minh') giu", len(ct("minh", CT)) == 1, ct("minh", CT))
check("T 'toi' (co mot cho 'tuan toi') -> bo, khong doan", not ct("toi", CT), ct("toi", CT))
check("T 'tuan toi' -> bo", not ct("tuan toi", CT), ct("tuan toi", CT))
CT2 = "tuan toi anh minh va chi minh nho toi xem line cua toi, ca toi cung vay"
check("T2 'cua toi' giu", len(ct("cua toi", CT2)) == 1, ct("cua toi", CT2))
check("T2 'anh minh' bo", not ct("anh minh", CT2), ct("anh minh", CT2))
check("T2 'chi minh' bo", not ct("chi minh", CT2), ct("chi minh", CT2))
check("T2 'minh' (anh minh, chi minh) bo", not ct("minh", CT2), ct("minh", CT2))
check("T2 'ca toi' bo", not ct("ca toi", CT2), ct("ca toi", CT2))
check("T2 'nho toi xem' giu", len(ct("nho toi xem", CT2)) == 1, ct("nho toi xem", CT2))
check("T2 'toi xem line cua toi' giu", len(ct("toi xem line cua toi", CT2)) == 1, ct("toi xem line cua toi", CT2))
check("T2 'tuan toi anh minh' bo", not ct("tuan toi anh minh", CT2), ct("tuan toi anh minh", CT2))
CT3 = "cho toi xem tuan toi"
check("T3 'toi xem tuan toi' (mot toi that) giu", len(ct("toi xem tuan toi", CT3)) == 1, ct("toi xem tuan toi", CT3))
check("T3 co dau 'tuần tới của tôi': 'của tôi' giu", len(ct("của tôi", "line tuần tới của tôi")) == 1,
      ct("của tôi", "line tuần tới của tôi"))

# ================================================================ R. cau rat dai (thoi gian tuyen tinh)
if not CON:
    def thoi_gian(f):
        t = time.time()
        r = f()
        return time.time() - t, r

    for ten, f, kv in (
            ("R PHAI SUA cua_toi nv 'toi' lap 4000 lan (36k ky tu) < 2s",
             lambda: ct("toi", "toi minh " * 4000 + "line cua toi"), None),
            ("R PHAI SUA lo nv '24100' lap 10000 lan (60k ky tu) < 2s",
             lambda: dt("lo", "24100", "24100 " * 10000), None),
            ("R PHAI SUA nguong nv 'dưới 80%' + 20000 so khac (60k ky tu) < 2s",
             lambda: ng_l("1, " * 20000 + "báo khi dưới 80%", "dưới 80%", "báo khi dưới 80%"), [80.0]),
            ("R PHAI SUA nguong nv 'dưới 80' lap 1000 lan (8k ky tu) < 2s",
             lambda: ng_l("dưới 80 " * 1000, "dưới 80", "dưới 80"), [80.0]),
            ("R nguong ky tu lap 'dưới ' * 20000 < 2s", lambda: ng_l("dưới " * 20000 + "80%", "dưới 80%", "dưới 80%"), [80.0]),
            ("R nguong '1.' * 30000 < 2s", lambda: ng_l("1." * 30000 + " dưới 80%", "dưới 80%", "dưới 80%"), [80.0]),
    ):
        s, r = thoi_gian(f)
        check("%s (%.2fs)" % (ten, s), s < 2 and (kv is None or r == kv), (round(s, 2), r if kv else ""))

if CON:
    print(json.dumps(DAT_TEN, ensure_ascii=False))
    sys.exit(0)

HC = "app/planner/hieu_cau.py"

# ================================================================ O. dot bien CU (moc S3 doi) tren ma moi
PROBE = r'''
import os, sys, json
sys.path.insert(0, os.getcwd())
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false",
                   "TRA_KHO_CHAT": ""})
os.environ.pop("HIEU_CAU_KHUNG", None)
import logging; logging.disable(logging.CRITICAL)
from app.planner import hieu_cau as hc
def kk(khung, cau, tool):
    try:
        return hc.kiem_khung({"kind": "data", "tool": tool, "args": {}, "khung": khung}, cau, {}) or {}
    except Exception as e:
        return {"LOI": repr(e)}
dt = kk({"loai_cau": "data", "doi_tuong": [{"loai": "line", "nguyen_van": "line bịa"}]}, "sản lượng line 3", "truy_vet")
ck = hc.kiem_yeu_cau({"kind": "data", "tool": "san_luong", "args": {}, "cum_ky_nguyen_van": "thang truoc"},
                     "san luong thang nay")
# tester5 22/10: them cua_toi bia (cua_toi goi thang _neo, cung cong voi doi_tuong / cum_ky)
ct = kk({"loai_cau": "data", "doi_tuong": [{"loai": "cua_toi", "nguyen_van": "line của tôi"}]}, "sản lượng line 3",
        "san_luong")
print(json.dumps({"doi_tuong_bia": bool(dt.get("doi_tuong")), "cum_ky_bia": "cum_ky_nguyen_van" in (ck or {}),
                  "cua_toi_bia": bool(ct.get("doi_tuong"))}))
'''
# (ten, cu, moi, truong ma ban 02cbba0 voi dot bien cu se nhan bia)
DOT_CU = [
    # tester5 22/10: dời móc theo một cổng _neo — moi kiem chuoi con (cum_ky qua _la_chuoi_con, doi_tuong / cua_toi /
    # nguong goi thang _neo) di qua nhanh KHONG KHOP cua _neo; dot bien o day phai lo bia o CA BA noi
    ("bo_chuoi_con (moc mot cong: nhanh khong khop cua _neo)",
     "    if not ms:\n        return None\n    nv = _doan_that(ms[0], cau_chuan, cau_bo_dau)",
     "    if not ms:\n        return _Neo(g, ())\n    nv = _doan_that(ms[0], cau_chuan, cau_bo_dau)",
     ("doi_tuong_bia", "cum_ky_bia", "cua_toi_bia")),
    ("T14 (moc S3 trong _doi_tuong)",
     "        nv = neo.nv if neo else None\n        # Toan so",
     '        nv = x.get("nguyen_van") if isinstance(x.get("nguyen_van"), str) else None\n        # Toan so',
     ("doi_tuong_bia",)),
]


def chay_probe(d):
    r = subprocess.run([sys.executable, "-c", PROBE], cwd=d, capture_output=True, text=True, timeout=120)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        return {"loi": r.stderr[-300:]}


tmp = tempfile.mkdtemp(prefix="sun_b655s1t4_cu_")
try:
    goc = chay_probe(BACKEND)
    check("O ban goc tu choi doi_tuong / cum_ky / cua_toi bia",
          goc == {"doi_tuong_bia": False, "cum_ky_bia": False, "cua_toi_bia": False}, goc)
    for ten, cu, moi, truong in DOT_CU:
        d = os.path.join(tmp, "c")
        if os.path.exists(d):
            shutil.rmtree(d)
        shutil.copytree(os.path.join(BACKEND, "app"), os.path.join(d, "app"))
        p = os.path.join(d, HC)
        with open(p, encoding="utf-8") as fh:
            s = fh.read()
        if s.count(cu) != 1:
            check("O %s: moc khong duy nhat (%d)" % (ten, s.count(cu)), False, cu)
            continue
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(s.replace(cu, moi, 1))
        r = chay_probe(d)
        for t in truong:
            # dot bien cu (02cbba0) bo kiem chuoi con o MOI noi goi _la_chuoi_con, ke ca doi_tuong; moc moi phai giu
            # dung pham vi do, khong chi con mot nhanh
            check("O dot bien '%s' tren ma moi van bo kiem chuoi con o %s" % (ten, t), r.get(t) is True, r)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ================================================================ E. dot bien moi
DOT_BIEN = [
    ("_neo chi giu vi tri dau", HC, "    return _Neo(nv, tuple((m.start(), m.end()) for m in ms)) if nv else None",
     "    return _Neo(nv, ((ms[0].start(), ms[0].end()),)) if nv else None"),
    ("nguong lay so lon nhat khi cac vi tri lech", HC, "        t = doc.pop() if len(doc) == 1 else \"\"",
     "        t = sorted(doc)[-1] if doc else \"\""),
    ("_neo bo khop ban bo dau", HC, "    if not ms and len(g) >= _CUM_NGAN:", "    if False:"),
    ("_chuan khong doi NBSP", HC, '_AN_CACH = {ord(c): " " for c in "\\u00a0', '_AN_CACH = {ord(c): " " for c in "'),
    ("_chuan khong bo zero-width", HC, '_AN_BO = dict.fromkeys(map(ord, "\\u200b', '_AN_BO = dict.fromkeys(map(ord, "'),
    ("_ten_hay_moc all -> any", HC, "        if cac and all(_tu_truoc(cau_bo_dau, i) in truoc for i in cac):",
     "        if cac and any(_tu_truoc(cau_bo_dau, i) in truoc for i in cac):"),
    ("_ten_hay_moc chi xet vi tri dau", HC, "    for dau, cuoi in neo.vi_tri:", "    for dau, cuoi in neo.vi_tri[:1]:"),
    ("_so_tron bo kiem chu ngay sau so", HC, '    if "%" not in m.group(0) and sau[:1].isalpha():', "    if False:"),
    ("_ma_toan_so bo yeu cau moi vi tri tron", HC,
     "    if not neo.vi_tri or any(vt not in tron for vt in neo.vi_tri):", "    if not tron:"),
    ("_mot_cum_nguong bo kiem cat cut", HC, '        return ""  # nv cat cut mot cum so cua cau', "        pass"),
]
GOC = set(DAT_TEN)
tmp = tempfile.mkdtemp(prefix="sun_b655s1t4_db_")
try:
    for ten, f, cu, moi in DOT_BIEN:
        d = os.path.join(tmp, "c")
        if os.path.exists(d):
            shutil.rmtree(d)
        shutil.copytree(os.path.join(BACKEND, "app"), os.path.join(d, "app"))
        p = os.path.join(d, f)
        with open(p, encoding="utf-8") as fh:
            s = fh.read()
        if s.count(cu) != 1:
            check("E dot bien %r: moc khong duy nhat (%d)" % (ten, s.count(cu)), False, cu)
            continue
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(s.replace(cu, moi, 1))
        env = dict(os.environ, B655S1T4_CAY=d)
        r = subprocess.run([sys.executable, os.path.abspath(__file__)], cwd=d, capture_output=True, text=True,
                           timeout=300, env=env)
        try:
            dat = set(json.loads(r.stdout.strip().splitlines()[-1]))
        except Exception:  # noqa: BLE001
            dat = set()
        do = sorted(GOC - dat)
        check("E dot bien %r bi bat (%d ca do%s)" % (ten, len(do), (": " + do[0][:60]) if do else ""), len(do) >= 1,
              r.stderr[-300:])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

for x in NEN:
    print("NEN ", x)
print("GHI CHU  E dot bien bi bat %d/%d, NEN %d (khong tinh diem)" % (
    sum(1 for t in DAT_TEN if t.startswith("E dot bien")), len(DOT_BIEN), len(NEN)))
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
