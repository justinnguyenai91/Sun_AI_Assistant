# -*- coding: utf-8 -*-
"""B65-5 schema (BAI 40 SUA 4) — tester S1t lan 5 doc lap cho sun/B65-5-schema-s3 @ 23e92d0 (tang 1, LLM gia,
0 Groq / MES / DB that).

R. Thoi gian tuyen tinh: cung mot dang cau o 30k / 60k / 120k ky tu, ty le t(120k)/t(30k) < 8
   (tuyen tinh ~4, bac hai ~16) va t(120k) < 2 s. Moi lan do xoa bo nho dem _cum_cau (khong do nham ket qua da dem).
C. Luat nguong thong nhat: CUNG mot cau, nv khac nhau (co / khong tu so sanh, rong / hep) -> ket qua nhat quan
   theo vi tri cum tren cau, khong theo viec tu so sanh nam trong hay ngoai nv.
K. Bo nho dem (_cum_cau / _don_vi_nhan / _tro_tu_han / _tu_chuan) khong ro khi doi cau hinh: goi A, B, A xen ke
   phai bang ket qua tinh lai sau cache_clear.
H. Tro tu tieng Han (ontology.khung.tro_tu_han) — luat chung: "어제는", "어제부터는", "어제에서는", "어제는요" giu;
   "그어제는", "어제다", "생산" cua "생산량" bo; vi / en khong doi.
W. Ca bien cua so _CUA_SO (in "NEN", khong tinh diem).
E. Dot bien (ban sao Backend/app trong mkdtemp, chay lai file nay o tien trinh con) -> moi dot bien lam do >= 1 ca.
Chay: python tests/test_b65_5_schema_tester5.py (tu Backend)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("B655S1T5_CAY") or BACKEND
CON = bool(os.environ.get("B655S1T5_CAY"))
sys.path.insert(0, CAY)
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false",
                   "TRA_KHO_CHAT": ""})
os.environ.pop("HIEU_CAU_KHUNG", None)
import logging  # noqa: E402

logging.disable(logging.CRITICAL)
from app.planner import hieu_cau as hc  # noqa: E402

fails = total = 0
DAT_TEN = []
TAT_CA = []
NEN = []


def check(name, cond, got=None):
    global fails, total
    total += 1
    TAT_CA.append(name)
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


def ng(cau, nv, lenh=None):
    r = kk({"loai_cau": "lenh_nguong", "lenh_nguong": {"che_do": "ra_lenh", "nguyen_van": lenh or cau,
                                                      "nguong": [{"nguyen_van": nv, "gia_tri": 999}]}}, cau, "oee")
    return [x.get("gia_tri") for x in (r.get("lenh_nguong") or {}).get("nguong") or []]


def dt(loai, nv, cau, tool="truy_vet"):
    return kk({"loai_cau": "data", "doi_tuong": [{"loai": loai, "nguyen_van": nv}]}, cau, tool).get("doi_tuong") or []


def ck(nv, cau):
    try:
        r = hc.kiem_yeu_cau({"kind": "data", "tool": "san_luong", "args": {}, "cum_ky_nguyen_van": nv}, cau) or {}
    except Exception as e:  # noqa: BLE001
        return "LOI " + repr(e)
    return r.get("cum_ky_nguyen_van")


def xoa_dem():
    for f in ("_cum_cau", "_tu_chuan", "_don_vi_nhan", "_tro_tu_han"):
        c = getattr(getattr(hc, f, None), "cache_clear", None)
        if c:
            c()


# ================================================================ C. luat nguong thong nhat trong mot cau
# (cau, {nv: ket qua}) — moi nv cung tro vao cung cum so thi cung ket qua
C_CA = [
    ("báo khi OEE dưới 80% nhé", {"dưới 80%": [80.0], "80%": [80.0], "OEE dưới 80%": [80.0], "80": [80.0],
                                  "khi OEE dưới 80% nhé": [80.0]}),
    ("dưới 80% hoặc trên 95%", {"dưới 80%": [80.0], "80%": [80.0], "trên 95%": [95.0], "95%": [95.0],
                                "hoặc trên 95%": [95.0], "80% hoặc trên 95%": [], "dưới 80% hoặc trên 95%": []}),
    ("line 2 dưới 80%", {"line 2": [], "2": [], "line 2 dưới 80%": [80.0], "2 dưới 80%": [80.0],
                         "dưới 80%": [80.0], "80%": [80.0]}),
    ("OEE 80% 미만 또는 95% 초과", {"80% 미만": [80.0], "80%": [80.0], "95% 초과": [95.0], "95%": [95.0],
                                 "미만 또는 95% 초과": [95.0], "80% 미만 또는 95%": [],
                                 "OEE 80% 미만 또는 95% 초과": []}),
    ("báo khi dưới 80 90", {"dưới 80": [], "80": [], "80 90": [], "dưới 80 90": [], "90": []}),
    ("alert when below the 80% target", {"80%": [80.0], "the 80%": [80.0], "below the 80%": [80.0],
                                         "below the 80% target": [80.0]}),
    ("dưới 80 line 1 rồi dưới 80% line 2", {"dưới 80": [], "80": [], "dưới 80%": [80.0], "80%": [80.0]}),
    ("line 3 dưới mức 70 nhé", {"line 3": [], "3": [], "mức 70": [70.0], "70": [70.0], "dưới mức 70": [70.0],
                                "line 3 dưới mức 70": [70.0]}),
]
for cau, bang in C_CA:
    for nv, kv in bang.items():
        got = ng(cau, nv)
        check("C %r nv %r -> %r" % (cau, nv, kv), got == kv, got)
    # nhat quan: nv co tu so sanh va nv chi la so cua cung cum -> cung ket qua
    for a, b in (("dưới 80%", "80%"), ("trên 95%", "95%"), ("80% 미만", "80%"), ("95% 초과", "95%"),
                 ("below the 80%", "80%"), ("dưới mức 70", "70"), ("dưới 80", "80")):
        if a in bang and b in bang:
            check("C nhat quan %r: %r == %r" % (cau, a, b), ng(cau, a) == ng(cau, b), (ng(cau, a), ng(cau, b)))
# thu tu goi khong doi ket qua (bo nho dem theo cau dung chung moi nv)
xoa_dem()
lan1 = [ng("dưới 80% hoặc trên 95%", nv) for nv in ("80% hoặc trên 95%", "trên 95%", "dưới 80%")]
xoa_dem()
lan2 = [ng("dưới 80% hoặc trên 95%", nv) for nv in ("dưới 80%", "trên 95%", "80% hoặc trên 95%")][::-1]
check("C thu tu nv khong doi ket qua", lan1 == lan2 == [[], [95.0], [80.0]], (lan1, lan2))

# ================================================================ K. bo nho dem khong ro khi doi cau hinh
SS = ["dưới", "duoi", "trên"]
K_CA = [
    # (ten, cau, cfg A, ss A, cfg B, ss B)
    ("so_sanh", "line 2 dưới 80%", {}, SS, {}, []),
    ("tu_dem", "line 2 dưới mức 80%", {"tu_dem": ["mức"]}, SS, {"tu_dem": []}, SS),
    ("don_vi_nhan", "dưới 2 nghìn", {"don_vi_nhan": ["nghìn"]}, SS, {"don_vi_nhan": []}, SS),
    # "1천" sat -> chu ngay sau so da bo o _so_tron du don_vi_nhan rong; tach khoang trang moi phu thuoc don_vi_nhan
    ("don_vi_nhan han", "1 천 미만", {"don_vi_nhan": ["천"]}, ["미만"], {"don_vi_nhan": []}, ["미만"]),
]
for ten, cau, ca, sa, cb, sb in K_CA:
    xoa_dem()
    tuoi_a = hc._mot_cum_nguong(cau, sa, ca)
    xoa_dem()
    tuoi_b = hc._mot_cum_nguong(cau, sb, cb)
    check("K %s: hai cau hinh cho ket qua khac (ca co nghia)" % ten, tuoi_a != tuoi_b, (tuoi_a, tuoi_b))
    xoa_dem()
    xen = [hc._mot_cum_nguong(cau, s, c) for s, c in ((sa, ca), (sb, cb), (sa, ca), (sb, cb))]
    check("K %s: goi xen A,B,A,B khong ro dem" % ten, xen == [tuoi_a, tuoi_b, tuoi_a, tuoi_b], (xen, tuoi_a, tuoi_b))

# tro_tu_han doc tu ontology moi lan: doi ontology (A -> B -> A) thi ket qua theo dung ontology hien hanh
_goc_ko = hc._khung_ontology
try:
    ko_a = dict(_goc_ko())
    ko_b = dict(ko_a, tro_tu_han=[])
    kq = []
    for ko in (ko_a, ko_b, ko_a):
        hc._khung_ontology = lambda ko=ko: ko
        kq.append(ck("어제", "어제는 생산량"))
    check("K tro_tu_han: ontology A,B,A -> giu, bo, giu (khong ro dem)", kq == ["어제", None, "어제"], kq)
finally:
    hc._khung_ontology = _goc_ko

# ================================================================ H. tro tu tieng Han — luat chung tu ontology
for nv, cau, kv in (
        ("어제", "어제는 생산량", "어제"),
        ("어제", "어제부터는 생산량", "어제"),
        ("어제", "어제에서는 생산량", "어제"),
        ("어제", "어제까지도 생산량", "어제"),
        ("어제", "어제는요", "어제"),
        ("어제", "어제 생산량", "어제"),
        ("오늘", "오늘은 OEE", "오늘"),
        ("어제", "그어제는 생산량", None),       # phu dinh: dau eojeol khong phai "어제"
        ("어제", "어제다 생산량", None),          # "다" khong la tro tu
        ("어제", "어제는생산량", None),           # duoi eojeol khong toan tro tu
        ("생산", "생산량 어제", None),            # "량" khong la tro tu
        ("hôm qua", "sản lượng hôm qua nhé", "hôm qua"),
        ("hôm qua", "sản lượng hôm quanh", None),
        ("yesterday", "output yesterday", "yesterday"),
        ("yesterday", "output yesterdays", None),
):
    got = ck(nv, cau)
    check("H cum_ky %r trong %r -> %r" % (nv, cau, kv), got == kv, got)
check("H doi_tuong ko: '라인' trong '라인은 3번' giu (cung luat)", len(dt("line", "라인", "라인은 3번 생산량")) == 1,
      dt("line", "라인", "라인은 3번 생산량"))
check("H doi_tuong ko: '라인' trong '그라인은' bo", not dt("line", "라인", "그라인은 3번"), dt("line", "라인", "그라인은 3번"))

# ================================================================ W. ca bien cua so _CUA_SO (khong tinh diem)
for k in (14, 16):
    cau = "line 2 dưới" + " mức" * k + " 80%"
    got = ng(cau, "line 2", "line 2")
    nen("W tu so sanh cach so %d tu dem (%d ky tu > _CUA_SO?): nv 'line 2' phai bo" % (
        k, len("dưới" + " mức" * k + " ")), got == [], got)

# ================================================================ R. thoi gian tuyen tinh
DANG = [
    ("cua_toi 'toi' lap", lambda k: dt("cua_toi", "toi", "toi minh " * (k // 9) + "line cua toi", "san_luong")),
    ("lo '24100' lap", lambda k: dt("lo", "24100", "24100 " * (k // 6))),
    ("nguong + nhieu so khac", lambda k: ng("1, " * (k // 3) + "báo khi dưới 80%", "dưới 80%", "báo khi dưới 80%")),
    ("nguong nv lap", lambda k: ng("dưới 80 " * (k // 8), "dưới 80", "dưới 80")),
    ("nguong 'dưới ' lap", lambda k: ng("dưới " * (k // 6) + "80%", "dưới 80%", "dưới 80%")),
    ("nguong tu dem lap", lambda k: ng("dưới mức " * (k // 10) + "80%", "dưới mức 80%", "dưới mức 80%")),
    ("cum_ky han lap", lambda k: ck("어제", "어제는 " * (k // 4))),
]


def do(f, k):
    best = None
    for _ in range(1 if CON else 3):
        xoa_dem()
        t = time.perf_counter()
        f(k)
        s = time.perf_counter() - t
        best = s if best is None else min(best, s)
    return best


ng("dưới 80%", "dưới 80%")  # nap ontology truoc khi do
# tien trinh con chi do thoi gian khi dot bien nham do phuc tap (B655S1T5_DO=1) — cac dot bien khac khong cham R
if not CON or os.environ.get("B655S1T5_DO"):
    for ten, f in DANG:
        t = []
        for k in (30000, 60000, 120000):
            t.append(do(f, k))
            if t[-1] > 5:  # da qua xa nguong (dot bien bac hai) -> khong do co lon hon
                t += [t[-1] * 16] * (3 - len(t))
                break
        tl = t[2] / max(t[0], 0.005)
        # ten ca KHONG chua so do (doi chieu ten giua ban goc va tien trinh con); so do nam o got
        check("R %s: ty le t(120k)/t(30k) < 8, t(120k) < 2 s" % ten, tl < 8 and t[2] < 2,
              "30k/60k/120k = %.3f/%.3f/%.3f s, ty le %.1f" % (t[0], t[1], t[2], tl))
        if not CON:
            print("DO  %s: 30k/60k/120k = %.3f/%.3f/%.3f s, ty le %.1f" % (ten, t[0], t[1], t[2], tl))

if CON:
    print(json.dumps({"dat": DAT_TEN, "tat_ca": TAT_CA}, ensure_ascii=False))
    sys.exit(0)

# ================================================================ E. dot bien
HC = "app/planner/hieu_cau.py"
_GOI_CC = "cc = _cum_cau(n, _tu_chuan(tuple(_chuoi_list(so_sanh))), _tu_chuan(tuple(_chuoi_list(cfg.get(\"tu_dem\")))))"
_GOI_DV = "han, latin = _don_vi_nhan(tuple(_chuoi_list(cfg.get(\"don_vi_nhan\"))))"
DOT_BIEN = [
    ("dem _cum_cau chi theo cau (bo khoa cau hinh)", HC, _GOI_CC,
     "cc = globals().setdefault(\"_DEM_T5\", {}).setdefault(n, " + _GOI_CC[5:] + ")"),
    ("dem don_vi_nhan dung chung moi cau hinh", HC, _GOI_DV,
     "han, latin = globals().setdefault(\"_DV_T5\", _don_vi_nhan(tuple(_chuoi_list(cfg.get(\"don_vi_nhan\")))))"),
    ("dem tro_tu_han dung chung moi ontology", HC,
     "tro = _tro_tu_han(tuple(_chuoi_list(_khung_ontology().get(\"tro_tu_han\"))))",
     "tro = globals().setdefault(\"_TT_T5\", _tro_tu_han(tuple(_chuoi_list(_khung_ontology().get(\"tro_tu_han\")))))"),
    ("bo lru_cache _cum_cau (moi vi tri neo tach lai ca cau)", HC,
     "@functools.lru_cache(maxsize=32)\ndef _cum_cau(", "def _cum_cau("),
    # BAI 45 NEN (S1t 22/10): _bo_tu_dem + cua so _CUA_SO da bo, thay bang _lui_tu_dem lui tai cho tren cau. Dot bien
    # tuong duong "doc ca tien to cau": moi buoc lui tach lai CA tien to n[:j] (bac hai) -> R phai do.
    ("canh tu so sanh doc ca tien to cau", HC, "        while j > 0 and n[j - 1].isspace():",
     "        while j > 0 and n[j - 1].isspace() and n[:j].split() is not None:"),
    ("_CUA_SO = 4", HC, "_CUA_SO = 64", "_CUA_SO = 4"),
    ("nguong: chi xet canh trong nv (bo co_canh ca cau)", HC, "    if canh or cc.co_canh:", "    if canh:"),
    ("nguong: bo mo ho cum sat nhau", HC, "    if len(chon) == 1 and cc.mo_ho[chon[0]]:", "    if False:"),
    ("nguong: bo don vi % khi doi chieu vi tri", HC, 'return _so_cum(cum[0]) if len(cum) == 1 else ""',
     'return cum[0].group(1) if len(cum) == 1 else ""'),
    ("tro tu: bo nhanh tro_tu_han", HC, '    phai = r"(?=%s(?!\\w))" % tro if tro else phai', "    pass"),
    ("tro tu: chi mot tro tu (khong ghep)", HC, 'return "(?:%s)*" % "|".join', 'return "(?:%s)?" % "|".join'),
    ("tro tu: bo ranh trai cum 2 ky tu", HC, 'trai = "" if _KHONG_CACH.match(g[0]) and not hai else r"(?<!\\w)"',
     'trai = ""'),
    ("ontology: bo '는' khoi tro_tu_han", "app/config/ontology.yaml", "tro_tu_han: [은, 는, ", "tro_tu_han: [은, "),
]
DOT_BIEN_DO = {"bo lru_cache _cum_cau (moi vi tri neo tach lai ca cau)", "canh tu so sanh doc ca tien to cau"}
GOC = set(DAT_TEN)
tmp =tempfile.mkdtemp(prefix="sun_b655s1t5_db_")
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
        env = dict(os.environ, B655S1T5_CAY=d)
        if ten in DOT_BIEN_DO:
            env["B655S1T5_DO"] = "1"
        try:
            r = subprocess.run([sys.executable, os.path.abspath(__file__)], cwd=d, capture_output=True, text=True,
                               timeout=300, env=env)
            out, err = r.stdout, r.stderr
        except subprocess.TimeoutExpired:
            out, err = "", "TIMEOUT (qua 300 s — coi nhu bat)"
        try:
            kq = json.loads(out.strip().splitlines()[-1])
            dat, chay = set(kq["dat"]), set(kq["tat_ca"])
        except Exception:  # noqa: BLE001
            dat, chay = set(), set(GOC)  # tien trinh con vo / qua gio -> moi ca coi nhu do
        do_ = sorted((GOC & chay) - dat)
        print("DB  %-55s do %d ca%s" % (ten, len(do_), (" — vd: " + do_[0][:80]) if do_ else ""))
        check("E dot bien %r bi bat (%d ca do%s)" % (ten, len(do_), (": " + do_[0][:70]) if do_ else ""),
              len(do_) >= 1, err[-300:])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

for x in NEN:
    print("NEN ", x)
print("GHI CHU  E dot bien bi bat %d/%d, NEN %d (khong tinh diem)" % (
    sum(1 for t in DAT_TEN if t.startswith("E dot bien")), len(DOT_BIEN), len(NEN)))
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
