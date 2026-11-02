# -*- coding: utf-8 -*-
"""MHM-P1 vong 4 — sun-tester (23/10). Doc lap voi test_mo_hinh_mien / tester / tester2 / tester3.
  1. Khoa YAML trung o nhieu do sau (goc, long, flow-map, list-of-dict, nhay kep/khong) -> MoHinhMienLoi 'trung khoa'; hop le (merge key) khong bi nham.
  2. ten_chuan: NFC/NFD, full-width, chu Han Quoc (jamo tach), ligature, hoa/thuong, khoang trang bao quanh -> bi bat; ten KHAC that khong bi nham.
  3. Canh 'chua' thieu / vong / tu tro / nhieu cha / canh lap; canh_to_chuc phai ket thuc tren do thi co vong.
  4. Mot cho: khong con cay_to_chuc, khong hq.nha_may, khong loai dung viet tay trong app/.
  5. Dot bien: quay ve viet tay / bo kiem trung PHAI lam do bo ca phá.
  6. Dau-cuoi: cau chat -> /analyze voi B hop le; B trung khoa / ten trung NFD -> fail-closed.
Moi file ghi vao mkdtemp cua chinh test."""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unicodedata

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
from app import yaml_chat  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from app.dw import mo_hinh_mien as mhm  # noqa: E402

fails = 0
total = 0


def check(name, cond, chi_tiet=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, chi_tiet)


tmp = tempfile.mkdtemp(prefix="mhm_v4_")
VB = open(mhm.DUONG_B, encoding="utf-8").read()
B0 = yaml.safe_load(VB)
A0 = json.load(open(mhm.DUONG_A, encoding="utf-8"))
_n = [0]


def thu(sua_b=None, sua_a=None, raw=None):
    """-> ('ok', b) | ('loi', msg) | ('KHAC', repr)."""
    _n[0] += 1
    b, a = copy.deepcopy(B0), copy.deepcopy(A0)
    if sua_b:
        sua_b(b)
    if sua_a:
        sua_a(a)
    jb, ja = os.path.join(tmp, "b%d.yaml" % _n[0]), os.path.join(tmp, "a%d.json" % _n[0])
    with open(jb, "w", encoding="utf-8") as f:
        f.write(raw if raw is not None else yaml.safe_dump(b, allow_unicode=True))
    with open(ja, "w", encoding="utf-8") as f:
        json.dump(a, f)
    try:
        return "ok", mhm.nap_b(jb, ja)
    except mhm.MoHinhMienLoi as e:
        return "loi", str(e)
    except BaseException as e:  # noqa: BLE001
        return "KHAC", "%s: %s" % (type(e).__name__, e)


def sua_van_ban(cu, moi):
    assert VB.count(cu) == 1, cu
    return VB.replace(cu, moi)


# ---------------------------------------------------------------- 1. khoa trung
KHOA_TRUNG = [
    ("goc: gop_len_cha hai lan", sua_van_ban("\ngop_len_cha:\n", "\ngop_len_cha:\n  so_dem: cong\ngop_len_cha:\n")),
    ("do 2: gop_len_cha.so_dem hai lan", sua_van_ban("  so_dem: cong\n", "  so_dem: cong\n  so_dem: cong\n")),
    ("do 3 trong chi_so.ton_kho.can_kiem", sua_van_ban("    can_kiem: true\n", "    can_kiem: true\n    can_kiem: false\n")),
    ("do 4 trong luat[L4].truc: san_xuat hai lan", sua_van_ban("      lich:       # ngay lich", "      san_xuat: {chi_so: [loi]}\n      lich:       # ngay lich")),
    ("flow-map trong list-of-dict: con hai lan", sua_van_ban("{cha: stock, con: zone}", "{cha: stock, con: zone, con: bin}")),
    ("flow-map long: ten_loai.factory.ten_vi hai lan", sua_van_ban("factory: {ten_vi: [nhà máy]", "factory: {ten_vi: [x], ten_vi: [nhà máy]")),
    ("nhay kep vs khong nhay kep: \"hq\" va hq", sua_van_ban("\nhq:\n", "\n\"hq\": {}\nhq:\n")),
]
for ten, raw in KHOA_TRUNG:
    kq, msg = thu(raw=raw)
    check("khoa trung [%s] -> MoHinhMienLoi" % ten, kq == "loi", (kq, str(msg)[:150]))
    if kq == "loi":
        check("khoa trung [%s]: thong bao 'trung khoa' + dong" % ten, "trung khoa" in msg and "line" in msg, msg[:200])

# yaml_chat truc tiep
for ten, doc in (("so nguyen", "1: a\n1: b\n"), ("bool true/True", "true: a\nTrue: b\n"), ("cung gia tri", "a: 1\na: 1\n"),
                 ("trong sequence long 3 tang", "a:\n  - b:\n      - c: 1\n        c: 2\n")):
    try:
        yaml_chat.nap_chat(doc)
        check("yaml_chat [%s] phai nem YamlTrungKhoa" % ten, False)
    except yaml_chat.YamlTrungKhoa:
        check("yaml_chat [%s] nem YamlTrungKhoa" % ten, True)
try:
    _mk = yaml_chat.nap_chat("a: &x {p: 1, q: 2}\nb:\n  <<: *x\n  p: 9\n")["b"] == {"p": 9, "q": 2}
except Exception as _e:  # noqa: BLE001
    _mk = repr(_e)[:100]
check("yaml_chat: merge key + ghi de cuc bo (hop le theo YAML spec) KHONG phai trung", _mk is True, _mk)
check("yaml_chat: tai lieu hop le == safe_load (B that)", yaml_chat.nap_chat(VB) == B0)
check("yaml_chat: chuoi rong/None giong safe_load", yaml_chat.nap_chat("") is None and yaml_chat.nap_chat("# c\n") is None)
kq, msg = thu(raw="vai_tro_canh: [\n")
check("YAML sai cu phap -> MoHinhMienLoi (khong lo yaml.YAMLError)", kq == "loi", (kq, str(msg)[:120]))

# ---------------------------------------------------------------- 2. ten_chuan / Unicode
NFD = lambda s: unicodedata.normalize("NFD", s)  # noqa: E731
FW = lambda s: "".join(chr(ord(c) + 0xFEE0) if "a" <= c <= "z" else c for c in s)  # noqa: E731
CA = [
    ("vi NFD (nhà máy)", "ten_vi", "plant", NFD("nhà máy")),
    ("vi NFD + HOA + trang", "ten_vi", "plant", "  " + NFD("NHÀ MÁY") + " "),
    ("vi NBSP bao quanh", "ten_vi", "plant", "\u00a0nhà máy\u00a0"),
    ("en full-width", "ten_en", "plant", FW("factory")),
    ("en chu tron ⓕactory", "ten_en", "plant", "ⓕactory"),
    ("en ligature ﬂoor-like: ﬁrst->first khong co; dung ß~ss: 'proceß' ", "ten_en", "line", "proceß"),
    ("ko jamo tach (플랜트 -> NFD)", "ten_ko", "group", NFD("플랜트")),
    ("ko full-width space bao quanh", "ten_ko", "group", "\u3000플랜트\u3000"),
    ("ko NFD cua 공장", "ten_ko", "team", NFD("공장")),
    ("ko jamo tuong thich (ㄱ) khong phai ten khac: 그룹 NFD", "ten_ko", "plant", NFD("그룹")),
]
for ten, ng, vao, gia_tri in CA:
    if "ß" in gia_tri:
        # 'process' ~ 'proceß' chi trung khi casefold ss; ten_en cua process la 'process'
        kq, msg = thu(lambda d, gt=gia_tri: d["ten_loai"]["line"]["ten_en"].append(gt.replace("ß", "ss").upper().replace("SS", "ß") if False else "proceß"))
        # 'proceß' casefold = 'proces' + 'ss'? ß->ss => 'process' trung ten_en cua loai process
    else:
        kq, msg = thu(lambda d, ng=ng, vao=vao, gt=gia_tri: d["ten_loai"][vao][ng].append(gt))
    check("Unicode trung [%s] -> MoHinhMienLoi" % ten, kq == "loi" and "trung" in msg, (kq, str(msg)[:160]))
# KHAC that thi khong bi nham (chong bao nham)
KHONG_TRUNG = [("vi bo dau (to != tổ)", "ten_vi", "plant", "to"), ("vi 'nhóm máy' != 'nhóm'", "ten_vi", "plant", "nhóm máy 2"),
               ("en 'workstation 2'", "ten_en", "plant", "workstation 2"), ("ko khac nghia", "ten_ko", "plant", "공장장"),
               ("dau cau tinh la phan biet (ra_soat.chuan_hoa se gop nham)", "ten_vi", "plant", "nhà-máy")]
for ten, ng, vao, gt in KHONG_TRUNG:
    kq, msg = thu(lambda d, ng=ng, vao=vao, gt=gt: d["ten_loai"][vao][ng].append(gt))
    check("Unicode KHAC that [%s] khong bi bao trung" % ten, kq == "ok", (kq, str(msg)[:160]))
check("ten_chuan: NFC == NFD", mhm.ten_chuan("nhà") == mhm.ten_chuan(NFD("nhà")))
check("ten_chuan: Han Quoc jamo tach ==音tiet gop", mhm.ten_chuan("플랜트") == mhm.ten_chuan(NFD("플랜트")))
check("ten_chuan: idempotent", all(mhm.ten_chuan(mhm.ten_chuan(x)) == mhm.ten_chuan(x) for x in ("NHÀ ", "ｆａｃ", NFD("공장"), "Straße")))
# INFO: khoang trang BEN TRONG (khong thuoc yeu cau) — ghi nhan
print("INFO ten_chuan('work  form') == ten_chuan('work form')?", mhm.ten_chuan("work  form") == mhm.ten_chuan("work form"),
      "| zero-width '\\u200b' bi bo?", mhm.ten_chuan("may\u200b") == mhm.ten_chuan("may"))

# ---------------------------------------------------------------- T1B: ten_chuan strip_diacritics variant (the single B-name comparison)
try:
    check("T1B ten_chuan strip_diacritics: unaccented equals accented headquarters name",
          mhm.ten_chuan("toan cong ty", strip_diacritics=True) == mhm.ten_chuan("toàn công ty", strip_diacritics=True))
    check("T1B ten_chuan strip_diacritics: upper-case unaccented equals accented",
          mhm.ten_chuan("TOAN CONG TY", strip_diacritics=True) == mhm.ten_chuan("toàn công ty", strip_diacritics=True))
    check("T1B ten_chuan strip_diacritics: partially accented equals accented",
          mhm.ten_chuan("toàn cong ty", strip_diacritics=True) == mhm.ten_chuan("toàn công ty", strip_diacritics=True))
    check("T1B ten_chuan default still distinguishes accents",
          mhm.ten_chuan("toan cong ty") != mhm.ten_chuan("toàn công ty"))
    check("T1B ten_chuan strip_diacritics: different names stay different",
          mhm.ten_chuan("toan cong tys", strip_diacritics=True) != mhm.ten_chuan("toàn công ty", strip_diacritics=True)
          and mhm.ten_chuan("cong ty", strip_diacritics=True) != mhm.ten_chuan("toàn công ty", strip_diacritics=True))
    check("T1B ten_chuan strip_diacritics: idempotent",
          all(mhm.ten_chuan(mhm.ten_chuan(x, strip_diacritics=True), strip_diacritics=True) == mhm.ten_chuan(x, strip_diacritics=True)
              for x in ("toàn công ty", "TOAN CONG TY", "전사", "company-wide")))
    check("T1B ten_chuan strip_diacritics: Korean and English headquarters names still match themselves",
          mhm.ten_chuan("전사", strip_diacritics=True) == mhm.ten_chuan("전사")
          and mhm.ten_chuan("COMPANY-WIDE", strip_diacritics=True) == mhm.ten_chuan("company-wide", strip_diacritics=True))
except TypeError as _e_t1b:
    check("T1B ten_chuan accepts the strip_diacritics parameter", False, _e_t1b)

# ---------------------------------------------------------------- 3. canh chua
THEM_A = lambda cha, con: (lambda a: [a["nha_may"][nm]["canh"].append(  # noqa: E731
    {"cha": "t_md_" + cha, "con": "t_md_" + con, "cot": ["x_id"]}) for nm in a["nha_may"]])
chua = lambda d: d["vai_tro_canh"]["chua"]  # noqa: E731
KQ_CHUA = [
    ("thieu canh giua cay (bo process->work_station)", dict(sua_b=lambda d: chua(d).pop(6)), None),
    ("thieu canh dau cay (bo factory->plant)", dict(sua_b=lambda d: chua(d).pop(0)), None),
    ("thieu canh cuoi (bo work_station->equipment_id)", dict(sua_b=lambda d: chua(d).pop(7)), None),
    ("vong: equipment_id->factory (co trong A)", dict(sua_b=lambda d: chua(d).append({"cha": "equipment_id", "con": "factory"}),
                                                       sua_a=THEM_A("equipment_id", "factory")), None),
    ("vong ngan: plant->factory (co trong A)", dict(sua_b=lambda d: chua(d).append({"cha": "plant", "con": "factory"}),
                                                    sua_a=THEM_A("plant", "factory")), None),
    ("vong ngoai goc: bin->zone (co trong A)", dict(sua_b=lambda d: chua(d).append({"cha": "bin", "con": "zone"}),
                                                    sua_a=THEM_A("bin", "zone")), None),
    ("tu tro: line->line (co trong A)", dict(sua_b=lambda d: chua(d).append({"cha": "line", "con": "line"}),
                                             sua_a=THEM_A("line", "line")), None),
    ("tu tro: stock->stock", dict(sua_b=lambda d: chua(d).append({"cha": "stock", "con": "stock"}),
                                  sua_a=THEM_A("stock", "stock")), None),
    ("tu tro khong co trong A", dict(sua_b=lambda d: chua(d).append({"cha": "line", "con": "line"})), "line -> line"),
    ("canh lap hai lan", dict(sua_b=lambda d: chua(d).append(dict(chua(d)[3]))), "twice"), 
    ("hai cha chua", dict(sua_b=lambda d: chua(d).append({"cha": "team", "con": "line"}), sua_a=THEM_A("team", "line")), "x2"), 
    ("chua rong", dict(sua_b=lambda d: d["vai_tro_canh"].update(chua=[])), None),
    ("goc to chuc ghi nham (zone)", dict(sua_b=lambda d: d["kg"]["to_chuc"].update(goc="zone")), None),
]
for ten, kw, tu in KQ_CHUA:
    kq, msg = thu(**kw)
    check("chua [%s] -> MoHinhMienLoi (khong KeyError/treo)" % ten, kq == "loi", (kq, str(msg)[:200]))
    if kq == "loi" and tu:
        check("chua [%s] nhac %r" % (ten, tu), tu in msg, msg[:200])
# canh_to_chuc tren do thi co vong: phai ket thuc, khong lap canh
import threading  # noqa: E402
kq_vong = []


def _chay_vong():
    b = {"vai_tro_canh": {"chua": [{"cha": "A", "con": "B"}, {"cha": "B", "con": "C"}, {"cha": "C", "con": "A"},
                                   {"cha": "A", "con": "A"}]},
         "kg": {"to_chuc": {"goc": "A", "cot_nha_may_cha": {"A": "a", "B": "b", "C": "c"}}}}
    kq_vong.append(mhm.canh_to_chuc(b))


th = threading.Thread(target=_chay_vong, daemon=True)
th.start()
th.join(10)
check("canh_to_chuc tren do thi co vong ket thuc", not th.is_alive())
if kq_vong:
    ps = [(e["cha"], e["con"]) for e in kq_vong[0]]
    check("canh_to_chuc co vong: moi canh dung 1 lan", len(ps) == len(set(ps)), ps)

# ---------------------------------------------------------------- 4. mot cho (grep)
src = []
for r, _d, fs in os.walk(os.path.join(BACKEND, "app")):
    for f in fs:
        if f.endswith((".py", ".yaml", ".json")) and "luoc_do" not in f:
            src.append((os.path.join(r, f), open(os.path.join(r, f), encoding="utf-8", errors="replace").read()))
check("khong file nao trong app/ con nhac 'cay_to_chuc' ngoai tai lieu/ghi chu",
      all("cay_to_chuc" not in t for p, t in src if not p.endswith("yaml_chat.py")), [p for p, t in src if "cay_to_chuc" in t])
kq, msg = thu(sua_b=lambda d: d["kg"].update(cay_to_chuc=[{"cha": "factory", "con": "plant", "cot_nha_may_cha": "x"}]))
check("khoa cu kg.cay_to_chuc bi tu choi (khong con duong doc)", kq == "loi" and "cay_to_chuc" in msg, (kq, str(msg)[:150]))
kq, msg = thu(sua_b=lambda d: d["hq"].update(nha_may={"TMS": "FAC01"}))
check("hq.nha_may viet tay bi tu choi", kq == "loi" and "nha_may" in msg, (kq, str(msg)[:150]))
kq, msg = thu(sua_b=lambda d: d["ten_loai"].update(loai_ma_khong_ai_dung={"ten_vi": ["x"], "ten_en": ["x"], "ten_ko": ["x"]}))
check("ten_loai thua (loai khong dung o dau) bi bao", kq == "loi", (kq, str(msg)[:150]))
# detail_time khong con la loai B (chu SP chot Q3=b 24/10 (MHM-P2b1): detail_time KHONG vao KG, gio nghi la thuoc tinh cua ca) -> thu bang work_form
kq, msg = thu(sua_b=lambda d: d["ten_loai"].pop("work_form"))
check("loai dung thieu ten bi bao", kq == "loi" and "work_form" in msg, (kq, str(msg)[:150]))
mon = [p for p, t in src if "unicodedata.normalize" in t or ".casefold()" in t]
check("chuan hoa Unicode/casefold chi o mo_hinh_mien.py + yaml-free (khong noi nao khac trong app/dw/mo_hinh_mien-lien-quan)",
      all(os.path.basename(p) in ("mo_hinh_mien.py",) or "mo_hinh_mien" not in open(p, encoding="utf-8", errors="replace").read()
          for p in mon), [os.path.basename(p) for p in mon])
check("ten_chuan duoc goi dung 1 cho (trong nap_b) trong mo_hinh_mien.py",
      sum(1 for p, t in src if p.endswith("mo_hinh_mien.py") for ln in t.splitlines() if "ten_chuan(" in ln and "def " not in ln) == 1)
check("yaml.safe_load KHONG dung trong mo_hinh_mien.py",
      all("safe_load" not in t.replace("yaml.safe_load: response_blocks", "") for p, t in src if p.endswith("dw/mo_hinh_mien.py")))
# KHAI B khong con bat ky danh sach nha may nao
check("B khong khai ma nha may FAC01/DJVN1 (ngoai comment)", not any(("FAC01" in l or "DJVN1" in l) for l in VB.splitlines() if not l.lstrip().startswith("#")))


# ---------------------------------------------------------------- 5. dot bien
def bo_ca(mod):
    """Chay tap ca phá ngan tren module `mod`; -> so ca bat."""
    bat = 0
    cu = mhm.nap_chat if hasattr(mhm, "nap_chat") else None
    for _t, raw in KHOA_TRUNG[:4]:
        jb = os.path.join(tmp, "m.yaml")
        open(jb, "w", encoding="utf-8").write(raw)
        try:
            mod.nap_b(jb, mhm.DUONG_A)
        except mhm.MoHinhMienLoi:
            bat += 1
        except BaseException:  # noqa: BLE001
            pass
    for vao, ng, v in (("plant", "ten_vi", NFD("nhà máy")), ("plant", "ten_en", FW("factory")), ("group", "ten_ko", NFD("플랜트"))):
        b = copy.deepcopy(B0)
        b["ten_loai"][vao][ng].append(v)
        jb = os.path.join(tmp, "m2.yaml")
        open(jb, "w", encoding="utf-8").write(yaml.safe_dump(b, allow_unicode=True))
        try:
            mod.nap_b(jb, mhm.DUONG_A)
        except mhm.MoHinhMienLoi:
            bat += 1
        except BaseException:  # noqa: BLE001
            pass
    del cu
    return bat


check("nen: bo ca phá bat du 7/7 tren ma that", bo_ca(mhm) == 7, bo_ca(mhm))
g_nap, g_ten = mhm.nap_chat, mhm.ten_chuan
try:
    mhm.nap_chat = yaml.safe_load           # quay ve loader thuong
    check("DOT BIEN safe_load: bo ca phai do (khoa trung lot)", bo_ca(mhm) < 7, bo_ca(mhm))
    mhm.nap_chat = g_nap

    class _ChiGoc(yaml.SafeLoader):         # chi kiem khoa trung o goc: loader "vua thieu"
        def construct_mapping(self, node, deep=False):
            if node.start_mark.column == 0:
                seen = set()
                for k, _ in node.value:
                    if k.value in seen:
                        raise yaml_chat.YamlTrungKhoa("goc")
                    seen.add(k.value)
            return super().construct_mapping(node, deep=deep)
    mhm.nap_chat = lambda f: yaml.load(f, Loader=_ChiGoc)
    check("DOT BIEN chi-kiem-o-goc: ca long sau phai lot -> bo ca do", bo_ca(mhm) < 7 and bo_ca(mhm) >= 3, bo_ca(mhm))
    mhm.nap_chat = g_nap
    mhm.ten_chuan = lambda x: x.strip().lower()   # viet tay cu
    check("DOT BIEN strip().lower(): ca Unicode lot -> bo ca do", bo_ca(mhm) <= 4, bo_ca(mhm))
    mhm.ten_chuan = lambda x: unicodedata.normalize("NFC", x).strip().casefold()
    check("DOT BIEN NFC (khong NFKC): ca full-width lot -> bo ca do", bo_ca(mhm) <= 6, bo_ca(mhm))
    mhm.ten_chuan = lambda x: x     # bo kiem trung
    check("DOT BIEN bo kiem trung ten: ca Unicode do", bo_ca(mhm) <= 4, bo_ca(mhm))
finally:
    mhm.nap_chat, mhm.ten_chuan = g_nap, g_ten
check("hoan nguyen sau dot bien: 7/7", bo_ca(mhm) == 7)

# ---------------------------------------------------------------- 6. dau-cuoi
probe = os.path.join(tmp, "probe.py")
with open(probe, "w", encoding="utf-8") as f:
    f.write(r'''# -*- coding: utf-8 -*-
import json, os, sys
BACKEND = os.path.abspath(sys.argv[1])
for k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")]:
    os.environ.pop(k, None)
os.environ.update({"EXTERNAL_API_BASE_URL": "http://mes-gia.invalid", "EXTERNAL_API_TOKEN": "x", "OEE_API_TOKEN": "x",
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "API_KEYS": "khoa-probe-v4", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "false",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b:x@127.0.0.1:1/khong_co"})
sys.path.insert(0, BACKEND)
os.chdir(BACKEND)
from fastapi.testclient import TestClient
import app.app as A
c = TestClient(A.app)
out = []
for loc, q in json.loads(sys.argv[2]):
    r = c.post("/analyze", json={"input": q, "context": {"locale": loc}}, headers={"Authorization": "Bearer khoa-probe-v4"})
    j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    out.append({"q": q, "http": r.status_code, "intent": (j.get("intent") or {}).get("intent"), "chat": (j.get("chat_text") or "")})
from app.dw import build_core as bc
print("KQ=" + json.dumps({"kq": out, "tree": len(bc.KG_TREE)}, ensure_ascii=False))
''')
CAU = [("vi", "dữ liệu của DJVN được cập nhật tới ngày nào"), ("en", "how fresh is the TMS data?")]


def sao(ten, sua_y=None):
    dst = os.path.join(tmp, ten)
    shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("tests", "__pycache__", ".venv", "*.log", "*.pyc"))
    if sua_y:
        p = os.path.join(dst, "app", "config", "mo_hinh_mien.yaml")
        _t = sua_y(open(p, encoding="utf-8").read())
        open(p, "w", encoding="utf-8").write(_t)
    return dst


dirs = {
    "ok": sao("ok", lambda t: t.replace("plant: {ten_vi: [xưởng]", "plant: {ten_vi: [xưởng, xưởng sản xuất]")),
    "trung_khoa": sao("tk", lambda t: t.replace("  so_dem: cong\n", "  so_dem: cong\n  so_dem: cong\n")),
    "ten_nfd": sao("nfd", lambda t: t.replace("team: {ten_vi: [tổ, team]", "team: {ten_vi: [tổ, team, %s]" % NFD("xưởng"))),
    "vong": sao("vong", lambda t: t.replace("    - {cha: work_form, con: shift_info}", "    - {cha: work_form, con: shift_info}\n    - {cha: shift_info, con: work_form}")),
}
pr = {k: subprocess.Popen([sys.executable, probe, d, json.dumps(CAU)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          cwd=d, env=dict(os.environ, PYTHONPATH=d)) for k, d in dirs.items()}
kq = {}
for k, p in pr.items():
    try:
        o, e = p.communicate(timeout=290)
    except subprocess.TimeoutExpired:
        p.kill()
        o, e = p.communicate()
    dd = [x for x in o.splitlines() if x.startswith("KQ=")]
    kq[k] = (json.loads(dd[-1][3:]), "") if p.returncode == 0 and dd else (None, e[-600:])
r, e = kq["ok"]
check("e2e [ok] probe chay duoc", r is not None, e)
if r:
    for x in r["kq"]:
        check("e2e [ok] %r: HTTP 200 + data_freshness" % x["q"][:25], x["http"] == 200 and x["intent"] == "data_freshness", (x["http"], x["intent"]))
    check("e2e [ok] KG_TREE = moi canh cay KG cua B (to chuc 8 + cay moi MHM-P2b1)", r["tree"] == len(mhm.canh_kg(mhm.nap_b())) > 8, r["tree"])
for k, tu in (("trung_khoa", "trung"), ("ten_nfd", "trung"), ("vong", "")):
    r, e = kq[k]
    if r is None:
        check("e2e [%s] fail-closed (app khong len), loi %r" % (k, tu), tu in e and "MoHinhMienLoi" in e, e[-300:])
    else:
        check("e2e [%s] app len duoc voi B hong -> LO" % k, False, [x["http"] for x in r["kq"]])

shutil.rmtree(tmp, ignore_errors=True)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
