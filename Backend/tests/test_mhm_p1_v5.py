# -*- coding: utf-8 -*-
"""MHM-P1 vong 5 — coder (23/10). Ba lop loi cua co che v4:
  1. yaml_chat dem khoa trung SAU flatten_mapping -> khoa merge + ghi de cuc bo bi bao trung (false positive);
     moi MappingNode phai duoc kiem MOT lan tren value GOC; hai khoa `<<` cung mapping la loi.
  2. Hop dong loi loader: moi loi nap YAML (cu phap, constructor, tep khong UTF-8, trung khoa) -> yaml_chat.YamlChatLoi
     co ten tep + dong; nap_b doi dung lop do -> MoHinhMienLoi.
  3. ten_chuan: bo U+200B..U+200D/U+FEFF, gop khoang trang -> ten chi khac khoang trang / ky tu vo hinh la MOT ten.
  + dot bien (dem sau flatten, nap_b chi bat YamlTrungKhoa, ten_chuan bo gop khoang trang) va dau-cuoi /analyze.
Moi file ghi vao mkdtemp cua chinh test."""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
from app import yaml_chat  # noqa: E402
from app.dw import mo_hinh_mien as mhm  # noqa: E402

fails = 0
total = 0


def check(name, cond, chi_tiet=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, chi_tiet)


tmp = tempfile.mkdtemp(prefix="mhm_v5_")
VB = open(mhm.DUONG_B, encoding="utf-8").read()
B0 = yaml.safe_load(VB)
_n = [0]
LOI_GOC = getattr(yaml_chat, "YamlChatLoi", None)
check("yaml_chat co lop loi goc YamlChatLoi", isinstance(LOI_GOC, type), LOI_GOC)
if not isinstance(LOI_GOC, type):
    LOI_GOC = yaml_chat.YamlTrungKhoa


def nap(doc):
    """-> ('ok', du_lieu) | ('loi', YamlChatLoi) | ('KHAC', repr)."""
    try:
        return "ok", yaml_chat.nap_chat(doc)
    except LOI_GOC as e:
        return "loi", e
    except BaseException as e:  # noqa: BLE001
        return "KHAC", "%s: %s" % (type(e).__name__, e)


def thu_b(raw, nhi_phan=False):
    """Ghi B tho vao tep tam, goi nap_b -> ('ok', b) | ('loi', msg, duong) | ('KHAC', repr, duong)."""
    _n[0] += 1
    jb = os.path.join(tmp, "b%d.yaml" % _n[0])
    with open(jb, "wb" if nhi_phan else "w", **({} if nhi_phan else {"encoding": "utf-8"})) as f:
        f.write(raw)
    try:
        return "ok", mhm.nap_b(jb), jb
    except mhm.MoHinhMienLoi as e:
        return "loi", str(e), jb
    except BaseException as e:  # noqa: BLE001
        return "KHAC", "%s: %s" % (type(e).__name__, e), jb


def sua_van_ban(cu, moi):
    assert VB.count(cu) == 1, cu
    return VB.replace(cu, moi)


# ---------------------------------------------------------------- 1. merge key hop le (khong phai trung) == safe_load
MERGE_HOP_LE = [
    ("mot tang: <<: *x + ghi de p", "a: &x {p: 1, q: 2}\nb:\n  <<: *x\n  p: 9\n"),
    ("mot tang, ghi de dung truoc <<", "a: &x {p: 1, q: 2}\nb:\n  p: 9\n  <<: *x\n"),
    ("nhieu tang: b merge a (ghi de), c merge b (ghi de) — b da flatten truoc khi lam nguon",
     "a: &a {p: 1, q: 1}\nb: &b\n  <<: *a\n  q: 2\n  r: 2\nc:\n  <<: *b\n  r: 3\n  p: 3\n"),
    ("nhieu tang long: nguon merge chinh no co <<", "a: &a {p: 1}\nb: &b {<<: *a, p: 2, s: 2}\nc: {<<: *b, s: 3}\nd: {<<: *b}\n"),
    ("danh sach <<: [*a, *b] + ghi de", "a: &a {p: 1, q: 1}\nb: &b {q: 2, r: 2}\nc:\n  <<: [*a, *b]\n  r: 9\n"),
    ("danh sach <<: [*a, *b] trung khoa giua nguon (theo spec: nguon truoc thang)", "a: &a {p: 1}\nb: &b {p: 2}\nc: {<<: [*a, *b]}\n"),
    ("nguon merge viet tai cho + ghi de", "b:\n  <<: {p: 1, q: 2}\n  p: 9\n"),
    ("merge trong list-of-dict", "a: &x {cha: f, con: p}\nds:\n  - {<<: *x, con: t}\n  - {<<: *x}\n"),
]
for ten, doc in MERGE_HOP_LE:
    kq, v = nap(doc)
    check("merge hop le [%s] -> nap duoc" % ten, kq == "ok", (kq, str(v)[:160]))
    if kq == "ok":
        check("merge hop le [%s] == yaml.safe_load" % ten, v == yaml.safe_load(doc), (v, yaml.safe_load(doc)))

# ---------------------------------------------------------------- 1b. khoa trung that quanh merge van bi bat
MERGE_TRUNG = [
    ("ghi de cuc bo khai 2 lan", "a: &x {p: 1}\nb:\n  <<: *x\n  p: 9\n  p: 8\n", "'p'"),
    ("hai khoa << cung mapping", "a: &x {p: 1}\nc: &y {q: 1}\nb:\n  <<: *x\n  <<: *y\n", "<<"),
    ("hai khoa << (mot danh sach, mot alias)", "a: &x {p: 1}\nb:\n  <<: [*x]\n  <<: *x\n", "<<"),
    ("nguon merge viet tai cho co khoa trung", "b:\n  <<: {p: 1, p: 2}\n  q: 9\n", "'p'"),
    ("nguon merge trong danh sach co khoa trung", "a: &a {r: 1}\nb:\n  <<: [*a, {p: 1, p: 2}]\n", "'p'"),
    ("node co anchor trung khoa, dung lam nguon merge sau", "a: &x {p: 1, p: 2}\nb: {<<: *x}\n", "'p'"),
    ("anchor khai ngay trong << co khoa trung", "b:\n  <<: &x {p: 1, p: 2}\nc: {<<: *x}\n", "'p'"),
]
for ten, doc, khoa in MERGE_TRUNG:
    kq, v = nap(doc)
    check("trung quanh merge [%s] -> YamlTrungKhoa" % ten, kq == "loi" and isinstance(v, yaml_chat.YamlTrungKhoa), (kq, str(v)[:160]))
    if kq == "loi":
        check("trung quanh merge [%s]: thong bao co khoa %s + dong" % (ten, khoa), khoa in str(v) and "line" in str(v), str(v)[:200])

# ---------------------------------------------------------------- 2. hop dong loi: moi loi nap -> YamlChatLoi (ten tep + dong)
CU_PHAP = [
    ("ngoac [ mo", "vai_tro_canh: [\n"),
    ("ngoac { mo", "a: {p: 1, q: 2\nb: 3\n"),
    ("tab thut le", "a:\n\tb: 1\n"),
    ("sai thut le (khoa lui sai cot)", "a:\n  b: 1\n c: 2\n"),
    ("nhay kep khong dong", "a: \"abc\nb: 1\n"),
    ("alias khong co anchor", "a: *khong_co\n"),
    ("<<: gia tri khong phai mapping (ConstructorError)", "a:\n  <<: 5\n  p: 1\n"),
    ("tag python (SafeLoader tu choi)", "a: !!python/object:os.system {}\n"),
]
for ten, doc in CU_PHAP:
    kq, v = nap(doc)
    check("yaml_chat loi [%s] -> YamlChatLoi" % ten, kq == "loi", (kq, str(v)[:160]))
    if kq == "loi":
        check("yaml_chat loi [%s]: khong phai YamlTrungKhoa" % ten, not isinstance(v, yaml_chat.YamlTrungKhoa), type(v))
        check("yaml_chat loi [%s]: co dong" % ten, "line" in str(v) or "dong" in str(v), str(v)[:200])
check("YamlTrungKhoa la con cua YamlChatLoi", issubclass(yaml_chat.YamlTrungKhoa, LOI_GOC))
# tep that: thong bao co ten tep
_p = os.path.join(tmp, "ten_tep_rieng.yaml")
for ten, doc in (("trung khoa", "a: 1\na: 2\n"), ("cu phap", "a: [\n")):
    with open(_p, "w", encoding="utf-8") as f:
        f.write(doc)
    with open(_p, encoding="utf-8") as f:
        kq, v = nap(f)
    check("yaml_chat tep [%s]: thong bao co ten tep" % ten, kq == "loi" and "ten_tep_rieng.yaml" in str(v), (kq, str(v)[:200]))
with open(_p, "wb") as f:
    f.write(b"a: \xff\xfe\n")
with open(_p, encoding="utf-8") as f:
    kq, v = nap(f)
check("yaml_chat tep khong UTF-8 -> YamlChatLoi co ten tep", kq == "loi" and "ten_tep_rieng.yaml" in str(v), (kq, str(v)[:200]))

# qua nap_b: moi loi B -> MoHinhMienLoi kem ten tep va dong
B_HONG = [
    ("ngoac [ mo", sua_van_ban("vai_tro_canh:\n  chua:", "vai_tro_canh: [\n  chua:")),
    ("ngoac { mo trong flow-map", sua_van_ban("{cha: stock, con: zone}", "{cha: stock, con: zone")),
    ("tab thut le", sua_van_ban("  so_dem: cong\n", "\tso_dem: cong\n")),
    ("sai thut le", sua_van_ban("  so_dem: cong\n", " so_dem: cong\n")),
    ("<<: 5 (constructor)", sua_van_ban("  so_dem: cong\n", "  <<: 5\n  so_dem: cong\n")),
]
for ten, raw in B_HONG:
    kq, msg, jb = thu_b(raw)
    check("nap_b B hong [%s] -> MoHinhMienLoi" % ten, kq == "loi", (kq, str(msg)[:160]))
    if kq == "loi":
        check("nap_b B hong [%s]: co ten tep + dong" % ten, os.path.basename(jb) in msg and ("line" in msg or "dong" in msg), msg[:250])
kq, msg, jb = thu_b(VB.encode("utf-8").replace(b"x\xc6\xb0\xe1\xbb\x9fng", b"x\xff\xfeng"), nhi_phan=True)
check("nap_b B khong UTF-8 -> MoHinhMienLoi co ten tep", kq == "loi" and os.path.basename(jb) in msg, (kq, str(msg)[:200]))
kq, msg, jb = thu_b(sua_van_ban("  so_dem: cong\n", "  so_dem: cong\n  so_dem: cong\n"))
check("nap_b trung khoa -> MoHinhMienLoi 'trung khoa' + ten tep + dong",
      kq == "loi" and "trung khoa" in msg and os.path.basename(jb) in msg and "line" in msg, (kq, str(msg)[:200]))
_mb = sua_van_ban("  factory: {ten_vi: [nhà máy], ten_en: [factory], ten_ko: [공장]}\n",
                  "  factory: &tl {ten_vi: [nhà máy], ten_en: [factory], ten_ko: [공장]}\n")
_mb = _mb.replace("  plant: {ten_vi: [xưởng], ten_en: [plant], ten_ko: [플랜트]}\n",
                  "  plant: {<<: *tl, ten_vi: [xưởng], ten_en: [plant], ten_ko: [플랜트]}\n")
kq, v, _ = thu_b(_mb)
check("nap_b B hop le co anchor/merge + ghi de -> nap duoc, == B goc", kq == "ok" and v == mhm.nap_b(), (kq, str(v)[:200]))

# ---------------------------------------------------------------- 3. ten_chuan: khoang trang / ky tu vo hinh
TEN = [
    ("khoang trang kep giua", "work  form", "work form"),
    ("ba khoang trang + tab giua", "work \t form", "work form"),
    ("NBSP dau", "\u00a0work form", "work form"),
    ("NBSP giua", "work\u00a0form", "work form"),
    ("NBSP cuoi", "work form\u00a0", "work form"),
    ("ZWSP dau", "\u200bwork form", "work form"),
    ("ZWSP giua (dinh sat chu)", "nh\u200bóm", "nhóm"),
    ("ZWSP cuoi", "work form\u200b", "work form"),
    ("ZWSP canh khoang trang", "work \u200b form", "work form"),
    ("ZWNJ / ZWJ", "\u200cwork\u200d form", "work form"),
    ("BOM U+FEFF dau", "\ufeffnhóm", "nhóm"),
    ("U+3000 giua (ko)", "설비\u3000그룹", "설비 그룹"),
]
for ten, a, b in TEN:
    check("ten_chuan [%s]: %r == %r" % (ten, a, b), mhm.ten_chuan(a) == mhm.ten_chuan(b), (mhm.ten_chuan(a), mhm.ten_chuan(b)))
for a, b in (("work form", "workform"), ("nhóm máy", "nhóm"), ("line", "lines"), ("bộ phận", "bộ phân")):
    check("ten_chuan KHAC that %r != %r" % (a, b), mhm.ten_chuan(a) != mhm.ten_chuan(b))
B_TEN = [
    ("vi khoang trang kep", "ten_vi", "team", "nhóm  máy"),
    ("vi ZWSP giua", "ten_vi", "team", "nh\u200bóm máy"),
    ("en NBSP + kep", "ten_en", "part", "work\u00a0 form"),
    ("en ZWSP cuoi", "ten_en", "part", "material group\u200b"),
    ("ko BOM dau", "ten_ko", "line", "\ufeff자재"),
]
for ten, ng, loai, x in B_TEN:
    def _s(b, ng=ng, loai=loai, x=x):
        b["ten_loai"][loai][ng] = b["ten_loai"][loai][ng] + [x]
    b = copy.deepcopy(B0)
    _s(b)
    kq, msg, _ = thu_b(yaml.safe_dump(b, allow_unicode=True))
    check("nap_b ten trung [%s] -> MoHinhMienLoi trung" % ten, kq == "loi" and "trung" in msg, (kq, str(msg)[:200]))


# ---------------------------------------------------------------- 4. dot bien
def bo_merge():
    return sum(nap(d)[0] == "ok" and nap(d)[1] == yaml.safe_load(d) for _t, d in MERGE_HOP_LE)


def bo_cu_phap():
    return sum(thu_b(r)[0] == "loi" for _t, r in B_HONG)


def bo_ten():
    return sum(mhm.ten_chuan(a) == mhm.ten_chuan(b) for _t, a, b in TEN)


check("nen: merge 8/8, cu phap B 5/5, ten 12/12", (bo_merge(), bo_cu_phap(), bo_ten()) == (8, 5, 12), (bo_merge(), bo_cu_phap(), bo_ten()))
_goc_fm = yaml_chat._Chat.__dict__.get("flatten_mapping")
_goc_loi, _goc_ten = mhm.__dict__.get("YamlChatLoi"), mhm.ten_chuan
try:
    if _goc_fm is not None and hasattr(yaml_chat._Chat, "_kiem_trung"):
        def _sau_flatten(self, node):     # dot bien: dem SAU flatten (loi v4)
            yaml.SafeLoader.flatten_mapping(self, node)
            self._kiem_trung(node)
        yaml_chat._Chat.flatten_mapping = _sau_flatten
        check("DOT BIEN dem sau flatten: ca merge hop le phai do", bo_merge() <= 2, bo_merge())
        yaml_chat._Chat.flatten_mapping = _goc_fm
    else:
        check("DOT BIEN dem sau flatten: loader co flatten_mapping + _kiem_trung de dot bien", False)
    if _goc_loi is not None:
        mhm.YamlChatLoi = yaml_chat.YamlTrungKhoa   # dot bien: nap_b chi bat YamlTrungKhoa (loi v4)
        check("DOT BIEN nap_b chi bat YamlTrungKhoa: ca cu phap phai do", bo_cu_phap() == 0, bo_cu_phap())
        mhm.YamlChatLoi = _goc_loi
    else:
        check("DOT BIEN nap_b: mo_hinh_mien bat YamlChatLoi theo ten module", False)
    _nfkc = __import__("unicodedata").normalize

    def _khong_gop(x):                            # dot bien: bo phan gop khoang trang
        return _nfkc("NFKC", x).translate({0x200B: None, 0x200C: None, 0x200D: None, 0xFEFF: None}).strip().casefold()
    mhm.ten_chuan = _khong_gop
    check("DOT BIEN ten_chuan bo gop khoang trang: ca khoang trang giua phai do", bo_ten() <= 9, bo_ten())
    _s0 = sum(thu_b(yaml.safe_dump(dict(B0, ten_loai=dict(B0["ten_loai"], team=dict(B0["ten_loai"]["team"],
              ten_vi=B0["ten_loai"]["team"]["ten_vi"] + ["nhóm  máy"]))), allow_unicode=True))[0] == "loi" for _ in (0,))
    check("DOT BIEN ten_chuan bo gop: nap_b 'nhóm  máy' lot", _s0 == 0, _s0)
finally:
    if _goc_fm is not None:
        yaml_chat._Chat.flatten_mapping = _goc_fm
    if _goc_loi is not None:
        mhm.YamlChatLoi = _goc_loi
    mhm.ten_chuan = _goc_ten
check("hoan nguyen sau dot bien", (bo_merge(), bo_cu_phap(), bo_ten()) == (8, 5, 12), (bo_merge(), bo_cu_phap(), bo_ten()))

# ---------------------------------------------------------------- 5. dau-cuoi: cau chat -> /analyze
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
    out.append({"q": q, "http": r.status_code, "intent": (j.get("intent") or {}).get("intent")})
from app.dw import build_core as bc
print("KQ=" + json.dumps({"kq": out, "tree": len(bc.KG_TREE), "ten_plant": bc.MO_HINH_MIEN["ten_loai"]["plant"]}, ensure_ascii=False))
''')
CAU = [("vi", "dữ liệu của DJVN được cập nhật tới ngày nào"), ("en", "how fresh is the TMS data?")]


def sao(ten, sua_y):
    dst = os.path.join(tmp, ten)
    shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("tests", "__pycache__", ".venv", "*.log", "*.pyc"))
    p = os.path.join(dst, "app", "config", "mo_hinh_mien.yaml")
    t = open(p, encoding="utf-8").read()
    t2 = sua_y(t)
    assert t2 != t, ten
    open(p, "w", encoding="utf-8").write(t2)
    return dst


def _anchor(t):
    t = t.replace("  factory: {ten_vi: [nhà máy], ten_en: [factory], ten_ko: [공장]}\n",
                  "  factory: &tl {ten_vi: [nhà máy], ten_en: [factory], ten_ko: [공장]}\n")
    return t.replace("  plant: {ten_vi: [xưởng], ten_en: [plant], ten_ko: [플랜트]}\n",
                     "  plant:\n    <<: *tl\n    ten_vi: [xưởng]\n    ten_en: [plant]\n    ten_ko: [플랜트]\n")


dirs = {
    "merge": sao("merge", _anchor),
    "cu_phap": sao("cp", lambda t: t.replace("vai_tro_canh:\n  chua:", "vai_tro_canh: [\n  chua:")),
    "tab": sao("tab", lambda t: t.replace("  so_dem: cong\n", "\tso_dem: cong\n")),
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
    kq[k] = (json.loads(dd[-1][3:]), "") if p.returncode == 0 and dd else (None, e[-1500:])
r, e = kq["merge"]
check("e2e [B anchor/merge] app len", r is not None, e[-400:])
if r:
    for x in r["kq"]:
        check("e2e [B anchor/merge] %r: HTTP 200 + data_freshness" % x["q"][:25], x["http"] == 200 and x["intent"] == "data_freshness",
              (x["http"], x["intent"]))
    check("e2e [B anchor/merge] KG_TREE = moi canh cay KG cua B (to chuc 8 + cay moi MHM-P2b1)", r["tree"] == len(mhm.canh_kg(mhm.nap_b())) > 8, r["tree"])
    check("e2e [B anchor/merge] ghi de cuc bo thang merge", r["ten_plant"] == B0["ten_loai"]["plant"], r["ten_plant"])
for k in ("cu_phap", "tab"):
    r, e = kq[k]
    check("e2e [B %s] fail-closed: MoHinhMienLoi + ten tep + dong (khong lo yaml.YAMLError)" % k,
          r is None and "MoHinhMienLoi" in e and "mo_hinh_mien.yaml" in e and "line" in e
          and not any(ln.startswith(("yaml.", "yaml.scanner", "yaml.parser")) for ln in e.splitlines()[-2:]), e[-400:])

shutil.rmtree(tmp, ignore_errors=True)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
