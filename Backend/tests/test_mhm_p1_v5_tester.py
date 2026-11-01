# -*- coding: utf-8 -*-
"""MHM-P1 vong 5 — sun-tester (23/10). Doc lap voi test_mhm_p1_v5 (coder) va cac bo tester truoc.
  1. yaml_chat: merge long, nguon merge co khoa trung, hai `<<`, anchor dung lai, `<<: [*a, *b]`, BOM, khong-UTF-8, loi cu phap -> MOT hop dong YamlChatLoi.
  2. ten_chuan: khoang trang kep, NBSP, ZWSP o dau/giua/cuoi, moi ky tu vo hinh loai Cf, Unicode da co o v4.
  3. Mot hop dong loi: nap_b bat YamlChatLoi; app/ khong bat yaml.YAMLError rieng.
  4. Dot bien + dau-cuoi cau chat -> /analyze.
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
from app import yaml_chat as yc  # noqa: E402
from app.dw import mo_hinh_mien as mhm  # noqa: E402

fails = 0
total = 0


def check(name, cond, chi_tiet=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, chi_tiet)


tmp = tempfile.mkdtemp(prefix="mhm_v5t_")
VB = open(mhm.DUONG_B, encoding="utf-8").read()
B0 = yaml.safe_load(VB)


def nap(doc):
    try:
        return "ok", yc.nap_chat(doc)
    except yc.YamlTrungKhoa as e:
        return "trung", str(e)
    except yc.YamlCuPhap as e:
        return "cuphap", str(e)
    except BaseException as e:  # noqa: BLE001
        return "KHAC", "%s: %s" % (type(e).__name__, e)


# ---------------------------------------------------------------- 1. merge key
check("lop: YamlTrungKhoa/YamlCuPhap la YamlChatLoi, YamlChatLoi la ValueError",
      issubclass(yc.YamlTrungKhoa, yc.YamlChatLoi) and issubclass(yc.YamlCuPhap, yc.YamlChatLoi) and issubclass(yc.YamlChatLoi, ValueError))
MERGE_OK = [
    ("merge long 3 tang", "a: &a {p: 1}\nb: &b\n  <<: *a\n  q: 2\nc:\n  <<: *b\n  r: 3\n", lambda d: d["c"] == {"p": 1, "q": 2, "r": 3}),
    ("ghi de cuc bo tren merge long", "a: &a {p: 1}\nb: &b\n  <<: *a\n  p: 2\nc:\n  <<: *b\n  p: 3\n", lambda d: d["c"] == {"p": 3} and d["b"] == {"p": 2}),
    ("anchor dung lai nhieu lan", "a: &a {p: 1}\nb: {<<: *a}\nc: {<<: *a}\nd: {<<: *a, p: 5}\ne: [*a, *a]\n",
     lambda d: d["b"] == d["c"] == {"p": 1} and d["d"] == {"p": 5} and d["e"] == [{"p": 1}, {"p": 1}]),
    ("chuoi <<: [*a, *b] cung khoa -> phan tu dau thang", "a: &a {p: 1, q: 1}\nb: &b {p: 2, r: 2}\nc:\n  <<: [*a, *b]\n",
     lambda d: d["c"] == {"p": 1, "q": 1, "r": 2}),
    ("chuoi + ghi de cuc bo", "a: &a {p: 1}\nb: &b {p: 2}\nc:\n  <<: [*b, *a]\n  p: 9\n", lambda d: d["c"] == {"p": 9}),
    ("merge nguon viet thang (khong anchor)", "c:\n  <<: {p: 1, q: 2}\n  p: 7\n", lambda d: d["c"] == {"p": 7, "q": 2}),
    ("anchor nguon merge cung la mot gia tri thuong", "a: &a {p: 1}\nb:\n  <<: *a\nc: *a\n", lambda d: d["c"] == {"p": 1} and d["b"] == {"p": 1}),
    ("list-of-dict dung merge", "x: &x {k: 1}\nl:\n  - {<<: *x, k: 2}\n  - {<<: *x}\n", lambda d: d["l"] == [{"k": 2}, {"k": 1}]),
]
for ten, doc, ok in MERGE_OK:
    kq, v = nap(doc)
    check("merge hop le [%s]" % ten, kq == "ok" and ok(v), (kq, str(v)[:120]))
MERGE_TRUNG = [
    ("nguon merge viet thang co khoa trung", "c:\n  <<: {p: 1, p: 2}\n"),
    ("nguon merge la anchor co khoa trung", "a: &a {p: 1, p: 2}\nb:\n  <<: *a\n"),
    ("nguon trong chuoi co khoa trung", "a: &a {p: 1}\nb: &b {q: 1, q: 2}\nc:\n  <<: [*a, *b]\n"),
    ("nguon merge long trong nguon co khoa trung", "a: &a {p: 1, p: 2}\nb: &b {<<: *a}\nc: {<<: *b}\n"),
    ("hai << cung mot mapping", "a: &a {p: 1}\nb: &b {q: 1}\nc:\n  <<: *a\n  <<: *b\n"),
    ("khoa thuong trung canh merge", "a: &a {p: 1}\nc:\n  <<: *a\n  z: 1\n  z: 2\n"),
    ("\"<<\" trong nhay kep la khoa chuoi thuong, trung -> bao", 'c:\n  "<<": 1\n  "<<": 2\n'),
    ("khoa trung o chinh anchor dung lai (bao dung 1 lan, khong nuot)", "a: &a {p: 1, p: 2}\nb: [*a, *a]\n"),
    ("trung o mapping sau cung cua tai lieu dai", "".join("k%d: {v: %d}\n" % (i, i) for i in range(200)) + "z: {w: 1, w: 2}\n"),
]
for ten, doc in MERGE_TRUNG:
    kq, v = nap(doc)
    check("merge/khoa trung [%s] -> YamlTrungKhoa" % ten, kq == "trung", (kq, str(v)[:140]))
    if kq == "trung":
        check("thong bao trung [%s] co dong" % ten, "line" in v, v[:140])
CUPHAP = [
    ("<<: 5", "c:\n  <<: 5\n"), ("<<: [1]", "c:\n  <<: [1]\n"), ("<<: [[...]]", "c:\n  <<: [[{p: 1}]]\n"),
    ("alias la", "c: *khong_co\n"), ("ngoac mo", "c: [\n"), ("tab thut le", "a:\n\tb: 1\n"), ("khoa phuc hop trung", "? [a]\n: 1\n? [a]\n: 2\n"),
    ("tag khong an toan", "c: !!python/object/apply:os.getcwd []\n"), ("NUL trong van ban", "a: 1\x00\n"),
    ("hai tai lieu", "a: 1\n---\nb: 2\n"),
]
for ten, doc in CUPHAP:
    kq, v = nap(doc)
    check("cu phap [%s] -> YamlCuPhap (khong ngoai le tho)" % ten, kq == "cuphap", (kq, str(v)[:140]))
# file: BOM, khong UTF-8, UTF-16, cat cut giua ky tu
f_bom = os.path.join(tmp, "bom.yaml")
open(f_bom, "wb").write(b"\xef\xbb\xbf" + VB.encode("utf-8"))
with open(f_bom, encoding="utf-8") as f:
    kq, v = nap(f)
check("tep BOM (mo utf-8) nap duoc, == B", kq == "ok" and v == B0, (kq, str(v)[:100]))
with open(f_bom, "rb") as f:
    kq, v = nap(f)
check("tep BOM (mo nhi phan) nap duoc, == B", kq == "ok" and v == B0, (kq, str(v)[:100]))
KHONG_UTF8 = [("latin-1 'é'", "a: caf\xe9\n".encode("latin-1")), ("utf-8 cat giua ky tu", "a: nhà\n".encode("utf-8")[:-2]),
              ("byte 0xff", b"a: \xff\xfe\n"), ("cp1258/ANSI giua tep dai", (VB[:3000].encode("utf-8") + b"\xe0\xe1" + VB[3000:].encode("utf-8")))]
for ten, bs in KHONG_UTF8:
    p = os.path.join(tmp, "k%d.yaml" % (len(ten)))
    open(p, "wb").write(bs)
    with open(p, encoding="utf-8") as f:
        kq, v = nap(f)
    check("khong-UTF-8 [%s] qua nap_chat -> YamlCuPhap" % ten, kq == "cuphap", (kq, str(v)[:120]))
    check("khong-UTF-8 [%s]: thong bao co ten tep" % ten, kq != "cuphap" or os.path.basename(p) in v or "UTF-8" in v, v[:140])
    # qua nap_b: MoHinhMienLoi
    try:
        mhm.nap_b(p)
        check("khong-UTF-8 [%s] qua nap_b phai nem MoHinhMienLoi" % ten, False, "khong loi")
    except mhm.MoHinhMienLoi:
        check("khong-UTF-8 [%s] qua nap_b -> MoHinhMienLoi" % ten, True)
    except BaseException as e:  # noqa: BLE001
        check("khong-UTF-8 [%s] qua nap_b -> MoHinhMienLoi" % ten, False, "%s: %s" % (type(e).__name__, str(e)[:100]))
p = os.path.join(tmp, "utf16.yaml")
open(p, "wb").write(VB.encode("utf-16"))
try:
    mhm.nap_b(p)
    check("B UTF-16 qua nap_b phai loi", False)
except mhm.MoHinhMienLoi:
    check("B UTF-16 qua nap_b -> MoHinhMienLoi", True)
except BaseException as e:  # noqa: BLE001
    check("B UTF-16 qua nap_b -> MoHinhMienLoi", False, "%s: %s" % (type(e).__name__, str(e)[:100]))
# nap_b: BOM that
p = os.path.join(tmp, "bom_b.yaml")
open(p, "wb").write(b"\xef\xbb\xbf" + VB.encode("utf-8"))
try:
    b = mhm.nap_b(p)
    check("nap_b nap B co BOM duoc", b["hq"]["ma"] == "HQ")
except BaseException as e:  # noqa: BLE001
    check("nap_b nap B co BOM duoc", False, "%s: %s" % (type(e).__name__, str(e)[:100]))
# nap_b: loi cu phap + trung khoa + merge hop le o B
for ten, raw, tu in (("cu phap", "vai_tro_canh: [\n", "mo_hinh_mien.yaml"), ("trung khoa", VB.replace("  so_dem: cong\n", "  so_dem: cong\n  so_dem: cong\n"), "trung khoa"),
                     ("tag nguy hiem", "a: !!python/object/apply:os.getcwd []\n", "mo_hinh_mien.yaml")):
    p = os.path.join(tmp, "nb.yaml")
    open(p, "w", encoding="utf-8").write(raw)
    try:
        mhm.nap_b(p)
        check("nap_b [%s] phai loi" % ten, False)
    except mhm.MoHinhMienLoi as e:
        check("nap_b [%s] -> MoHinhMienLoi nhac %r, co ten tep" % (ten, tu), tu in str(e) and "nb.yaml" in str(e), str(e)[:200])
    except BaseException as e:  # noqa: BLE001
        check("nap_b [%s] -> MoHinhMienLoi" % ten, False, "%s: %s" % (type(e).__name__, str(e)[:100]))
# B dung merge: chi so dung chung nguon khong bi tu choi o tang YAML (con tang schema/ngu nghia quyet)
raw_m = VB.replace("  luot_quet_nguon_1_san_luong:\n", "  luot_quet_nguon_1_san_luong:\n    <<: &chung {cap_thap_nhat: [work_station], cap_loc_api: [process]}\n", 1)
p = os.path.join(tmp, "nm.yaml")
open(p, "w", encoding="utf-8").write(raw_m)
try:
    mhm.nap_b(p)
    check("B co merge key + khoa cuc bo ghi de: khong bi tang YAML chan (loi chi duoc den tu tang khac)", True)
except mhm.MoHinhMienLoi as e:
    check("B co merge key + ghi de: khong bi bao 'trung khoa'", "trung khoa" not in str(e), str(e)[:200])

# ---------------------------------------------------------------- 2. ten_chuan
t = mhm.ten_chuan
ZW = "\u200b"
TUONG_DUONG = [
    ("khoang trang kep giua", "work  form", "work form"), ("khoang trang 5 giua", "work     form", "work form"),
    ("tab giua", "work\tform", "work form"), ("xuong dong giua", "work\nform", "work form"),
    ("NBSP giua", "work\u00a0form", "work form"), ("NBSP dau/cuoi", "\u00a0work form\u00a0", "work form"),
    ("NBSP + space xen ke", "work \u00a0 form", "work form"), ("U+3000 giua", "작업\u3000장", "작업 장"),
    ("ZWSP dau", ZW + "work form", "work form"), ("ZWSP giua tu", "wo" + ZW + "rk form", "work form"),
    ("ZWSP cuoi", "work form" + ZW, "work form"), ("ZWSP canh space: 'work ZW form'", "work " + ZW + " form", "work form"),
    ("ZWSP dau+giua+cuoi", ZW + "wo" + ZW + "rk" + ZW + " form" + ZW, "work form"),
    ("ZWSP trong tieng Viet", "nh" + ZW + "à má" + ZW + "y", "nhà máy"), ("ZWSP trong Han Quoc", "공" + ZW + "장", "공장"),
    ("ZWNJ", "wo\u200crk form", "work form"), ("ZWJ", "wo\u200drk form", "work form"), ("BOM giua", "wo\ufeffrk form", "work form"),
    ("hoa + NFD + ZWSP + kep", "  NH" + unicodedata.normalize("NFD", "À") + ZW + " MÁY ", "nhà máy"),
    ("full-width + khoang kep", "ｗｏｒｋ　　ｆｏｒｍ", "work form"),
]
for ten, a, b in TUONG_DUONG:
    check("ten_chuan bang nhau [%s]" % ten, t(a) == t(b), (t(a), t(b)))
KHAC = [("work form vs workform", "work form", "workform"), ("nhà máy vs nhàmáy", "nhà máy", "nhàmáy"),
        ("to vs tổ (dau)", "to", "tổ"), ("a-b vs a b (gach noi)", "a-b", "a b"), ("a.b vs ab", "a.b", "ab"),
        ("공장 vs 공 장", "공장", "공 장"), ("ZWSP khong gop hai tu: 'a ZW b' != 'ab'", "a" + ZW + " b", "ab")]
for ten, a, b in KHAC:
    check("ten_chuan KHAC nhau [%s]" % ten, t(a) != t(b), (t(a), t(b)))
check("ten_chuan idempotent", all(t(t(x)) == t(x) for _t, x, _b in TUONG_DUONG))
# moi ky tu loai Cf (vo hinh/dinh dang) la ky tu vo hinh: ten chi khac o do la MOT ten
VO_HINH = [0xAD, 0x34F, 0x61C, 0x180E, 0x200E, 0x200F, 0x2060, 0x2061, 0x2062, 0x2063, 0x2064, 0x202A, 0x202C, 0x2066, 0x2069]
cf_lo = [hex(c) for c in VO_HINH if t("ab") != t("a" + chr(c) + "b")]
check("ten_chuan: ky tu HOAN TOAN vo hinh (SHY, WJ, LRM/RLM, CGJ, isolate...) bi bo - comment ten_chuan: 'khac nhau o ky tu vo hinh la MOT ten'",
      not cf_lo, "%d/%d ky tu vo hinh con lot: %s (hang cu chi liet ke 4 diem ma)" % (len(cf_lo), len(VO_HINH), cf_lo))
print("INFO tong so ky tu Cf con lot ten_chuan:", sum(1 for c in range(0x110000) if not 0xD800 <= c < 0xE000 and unicodedata.category(chr(c)) == "Cf" and t("ab") != t("a" + chr(c) + "b")))
# 'Ten khac nhau do khoang trang' thanh loi o nap_b
for ten, v in (("khoang kep", "nhà  máy"), ("ZWSP", "nh" + ZW + "à máy"), ("NBSP", "nhà\u00a0máy")):
    b = copy.deepcopy(B0)
    b["ten_loai"]["plant"]["ten_vi"].append(v)
    p = os.path.join(tmp, "tn.yaml")
    open(p, "w", encoding="utf-8").write(yaml.safe_dump(b, allow_unicode=True))
    try:
        mhm.nap_b(p)
        check("nap_b: ten trung chi khac %s -> loi" % ten, False)
    except mhm.MoHinhMienLoi as e:
        check("nap_b: ten trung chi khac %s -> MoHinhMienLoi 'trung'" % ten, "trung" in str(e), str(e)[:150])
# ca Unicode cua v4 con bat
for ten, v in (("NFD vi", unicodedata.normalize("NFD", "nhà máy")), ("full-width", "ｆａｃｔｏｒｙ"), ("jamo", unicodedata.normalize("NFD", "플랜트"))):
    check("v4 con bat: %s" % ten, t(v) in (t("nhà máy"), t("factory"), t("플랜트")))
check("sweep: moi code point NFC==NFD sau ten_chuan",
      all(t(unicodedata.normalize("NFC", "a" + chr(c))) == t(unicodedata.normalize("NFD", "a" + chr(c)))
          for c in range(0x110000) if not 0xD800 <= c < 0xE000))

# ---------------------------------------------------------------- 3. mot hop dong loi (grep)
tat_ca_py = []
for r, _d, fs in os.walk(os.path.join(BACKEND, "app")):
    for fn in fs:
        if fn.endswith(".py"):
            tat_ca_py.append((os.path.join(r, fn), open(os.path.join(r, fn), encoding="utf-8", errors="replace").read()))
rieng = [os.path.relpath(p, BACKEND) for p, s in tat_ca_py if ("YAMLError" in s or "yaml.scanner" in s or "yaml.parser" in s) and not p.endswith("yaml_chat.py")]
check("khong noi nao ngoai yaml_chat.py bat yaml.YAMLError rieng", not rieng, rieng)
nb = open(os.path.join(BACKEND, "app", "dw", "mo_hinh_mien.py"), encoding="utf-8").read()
check("nap_b chi bat YamlChatLoi (khong liet ke YamlTrungKhoa/YamlCuPhap)", "except YamlChatLoi" in nb and "except YamlTrungKhoa" not in nb and "except YamlCuPhap" not in nb)
ycs = open(os.path.join(BACKEND, "app", "yaml_chat.py"), encoding="utf-8").read()
check("yaml_chat: chi mot cho bat yaml.YAMLError", ycs.count("except yaml.YAMLError") == 1)
check("yaml_chat: khong con bat Exception tran / except: tran", "except Exception" not in ycs and "except:" not in ycs)

# ---------------------------------------------------------------- 4. dot bien
G_NAP, G_TEN, G_KIEM = yc._Chat.flatten_mapping, mhm.ten_chuan, yc._Chat._kiem_trung


def so_bat():
    bat = 0
    for _t, doc in MERGE_TRUNG[:6]:
        bat += nap(doc)[0] == "trung"
    bat += sum(t2 in ("cuphap",) for t2 in (nap("c: [\n")[0], nap("c:\n  <<: 5\n")[0]))
    return bat   # tren ma that: 8


check("nen: ca phá merge/trung bat 8/8 tren ma that", so_bat() == 8, so_bat())
try:
    # D1: dem trung SAU flatten (cach v3/v4): ghi de cuc bo phai bi bao nham
    def flat_sau(self, node):
        yaml.SafeLoader.flatten_mapping(self, node)
        self._kiem_trung(node)
    yc._Chat.flatten_mapping = flat_sau
    kq, _ = nap("a: &a {p: 1}\nc:\n  <<: *a\n  p: 9\n")
    check("DOT BIEN dem-sau-flatten: ghi de hop le bi bao nham -> bo ca merge do", kq != "ok", kq)
    # D2: khong kiem nguon merge (chi mapping ngoai cung): nguon trung lot
    yc._Chat.flatten_mapping = G_NAP
    cu = yc._Chat._kiem_trung

    def chi_ngoai(self, node):
        if node.start_mark.column == 0 and node.start_mark.line == 0:
            return cu(self, node)
    yc._Chat._kiem_trung = chi_ngoai
    check("DOT BIEN khong-kiem-nguon-merge: bo ca phá do", so_bat() < 8, so_bat())
    # D3: bo kiem hai <<
    yc._Chat._kiem_trung = G_KIEM
    # D4: ten_chuan hang cu
    mhm.ten_chuan = lambda x: unicodedata.normalize("NFKC", x).strip().casefold()
    kq_ten = [mhm.ten_chuan(a) == mhm.ten_chuan(b) for _t, a, b in TUONG_DUONG]
    check("DOT BIEN ten_chuan v4 (khong gop trang/ZWSP): >=10 ca tuong duong do", kq_ten.count(False) >= 10, kq_ten.count(False))
    mhm.ten_chuan = lambda x: x
    check("DOT BIEN ten_chuan = identity: nhieu ca do", [mhm.ten_chuan(a) == mhm.ten_chuan(b) for _t, a, b in TUONG_DUONG].count(False) >= 15)
finally:
    yc._Chat.flatten_mapping, yc._Chat._kiem_trung, mhm.ten_chuan = G_NAP, G_KIEM, G_TEN
check("hoan nguyen sau dot bien: 8/8", so_bat() == 8, so_bat())

# ---------------------------------------------------------------- 5. dau-cuoi
probe = os.path.join(tmp, "probe.py")
with open(probe, "w", encoding="utf-8") as f:
    f.write(r'''# -*- coding: utf-8 -*-
import json, os, sys
BACKEND = os.path.abspath(sys.argv[1])
for k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")]:
    os.environ.pop(k, None)
os.environ.update({"EXTERNAL_API_BASE_URL": "http://mes-gia.invalid", "EXTERNAL_API_TOKEN": "x", "OEE_API_TOKEN": "x",
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "API_KEYS": "khoa-probe-v5", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "false",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b:x@127.0.0.1:1/khong_co"})
sys.path.insert(0, BACKEND)
os.chdir(BACKEND)
from fastapi.testclient import TestClient
import app.app as A
c = TestClient(A.app)
out = []
for loc, q in json.loads(sys.argv[2]):
    r = c.post("/analyze", json={"input": q, "context": {"locale": loc}}, headers={"Authorization": "Bearer khoa-probe-v5"})
    j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    out.append({"q": q, "http": r.status_code, "intent": (j.get("intent") or {}).get("intent"), "chat": (j.get("chat_text") or "")})
from app.dw import build_core as bc
print("KQ=" + json.dumps({"kq": out, "tree": len(bc.KG_TREE)}, ensure_ascii=False))
''')
CAU = [("vi", "dữ liệu của DJVN được cập nhật tới ngày nào"), ("en", "how fresh is the TMS data?")]


def sao(ten, sua_y=None, bs=None):
    dst = os.path.join(tmp, ten)
    shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("tests", "__pycache__", ".venv", "*.log", "*.pyc"))
    p = os.path.join(dst, "app", "config", "mo_hinh_mien.yaml")
    if sua_y:
        s = sua_y(open(p, encoding="utf-8").read())
        open(p, "w", encoding="utf-8").write(s)
    if bs is not None:
        open(p, "wb").write(bs)
    return dst


dirs = {
    "ok_bom": sao("ok_bom", bs=b"\xef\xbb\xbf" + VB.encode("utf-8")),
    "ok_ten": sao("ok_ten", lambda s: s.replace("plant: {ten_vi: [xưởng]", "plant: {ten_vi: [xưởng, xưởng  sản xuất]")),
    "ten_zwsp": sao("ten_zwsp", lambda s: s.replace("team: {ten_vi: [tổ, team]", "team: {ten_vi: [tổ, team, xư\u200bởng]")),
    "nguon_trung": sao("nguon_trung", lambda s: "_x: &x {p: 1, p: 2}\n_y: {<<: *x}\n" + s),
    "khong_utf8": sao("khong_utf8", bs=VB.encode("utf-8")[:3000] + b"\xe9\xff" + VB.encode("utf-8")[3000:]),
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
    kq[k] = (json.loads(dd[-1][3:]), "") if p.returncode == 0 and dd else (None, e[-700:])
for k in ("ok_bom", "ok_ten"):
    r, e = kq[k]
    check("e2e [%s] probe chay duoc (B hop le)" % k, r is not None, e[-300:])
    if r:
        for x in r["kq"]:
            check("e2e [%s] %r: HTTP 200 + data_freshness" % (k, x["q"][:25]), x["http"] == 200 and x["intent"] == "data_freshness", (x["http"], x["intent"]))
        check("e2e [%s] KG_TREE = moi canh cay KG cua B (to chuc 8 + cay moi MHM-P2b1)" % k, r["tree"] == len(mhm.canh_kg(mhm.nap_b())) > 8, r["tree"])
for k, tu in (("ten_zwsp", "trung"), ("nguon_trung", "trung khoa"), ("khong_utf8", "MoHinhMienLoi")):
    r, e = kq[k]
    if r is None:
        check("e2e [%s] fail-closed bang MoHinhMienLoi, nhac %r" % (k, tu), "MoHinhMienLoi" in e and tu in e, e[-300:])
    else:
        check("e2e [%s] app len duoc voi B hong -> LO" % k, False, [x["http"] for x in r["kq"]])

shutil.rmtree(tmp, ignore_errors=True)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
