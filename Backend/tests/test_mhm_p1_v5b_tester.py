# -*- coding: utf-8 -*-
"""MHM-P1 vong 5b — sun-tester (23/10). ten_chuan sau khi _BO_VO_HINH doi thanh luat (Cf + U+034F).
  1. Cf ngoai 4 diem ma cu (U+00AD, 2060, 200E, 202A, 2066, 061C...) o dau/giua/cuoi: bi bo.
  2. Dau tieng Viet / Han Quoc (Mn, jamo) KHONG bi bo; ten khac that van khac.
  3. THU TU chuan hoa: ky tu vo hinh chen giua chu cai va dau ket hop / giua jamo -> van ra cung dang voi ten sach (idempotent).
  4. Dot bien: tra ve dict 4 diem ma cu / bo U+034F / bo NFKC -> do.
  5. Dau-cuoi: B co ten trung chi khac SHY / WJ -> app khong len; B ten khac that -> /analyze 200.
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
from app.dw import mo_hinh_mien as mhm  # noqa: E402

fails = 0
total = 0


def check(name, cond, chi_tiet=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, chi_tiet)


tmp = tempfile.mkdtemp(prefix="mhm_v5b_")
VB = open(mhm.DUONG_B, encoding="utf-8").read()
B0 = yaml.safe_load(VB)
t = mhm.ten_chuan
NFD = lambda s: unicodedata.normalize("NFD", s)  # noqa: E731

# ---- 1. Cf ngoai 4 diem ma cu, dau / giua / cuoi
CF = [0xAD, 0x2060, 0x200E, 0x200F, 0x202A, 0x202E, 0x2066, 0x2069, 0x061C, 0x2061, 0x180E, 0x00AD, 0xE0001, 0xFEFF, 0x206A, 0x110BD]
for cp in CF:
    c = chr(cp)
    check("Cf cat=%s U+%04X: dau" % (unicodedata.category(c), cp), t(c + "nhà máy") == t("nhà máy"))
    check("Cf U+%04X: giua tu" % cp, t("nh" + c + "à máy") == t("nhà máy"))
    check("Cf U+%04X: giua hai tu (canh space)" % cp, t("nhà " + c + " máy") == t("nhà máy"))
    check("Cf U+%04X: cuoi" % cp, t("nhà máy" + c) == t("nhà máy"))
    check("Cf U+%04X: Han Quoc giua" % cp, t("공" + c + "장") == t("공장"))
check("CGJ U+034F bi bo (giua tu, dau, cuoi)", t("a͏b") == t("ab") and t("͏ab") == t("ab") and t("ab͏") == t("ab"))
check("chuoi toan Cf -> rong", t("⁠­‎") == "")
check("ten chi co Cf + space gop thanh rong, khong lam hong tach tu", t("a ⁠ b") == "a b")
# ---- 2. giu dau
GIU = [("to != tổ", "to", "tổ"), ("ma != má", "ma", "má"), ("má != mà", "má", "mà"), ("tổ != tố (hoi/sac)", "tổ", "tố"), ("u != ư", "u", "ư"),
       ("d != đ", "d", "đ"), ("공장 != 공강", "공장", "공강"), ("한 != 하", "한", "하"), ("가 != 각", "가", "각"), ("e+0301 != e", "é", "e"),
       ("a + U+0301 != a + U+0300", "á", "à"), ("jamo cuoi (한) != (하)", NFD("한"), NFD("하")),
       ("SHY khong lam 2 ten khac thanh 1: 'ab' != 'a b'", "ab", "a­b c")]
for ten, a, b in GIU:
    check("giu khac biet [%s]" % ten, t(a) != t(b), (t(a), t(b)))
for ten, a in (("tieng Viet day du", "Nguyễn Thị Hồng Ánh"), ("Han Quoc", "플랜트 공정"), ("Mn ket hop NFD", NFD("tổ")), ("Han Quoc NFD", NFD("작업장"))):
    out = t(a)
    check("khong mat ky tu co nghia [%s]: do dai chuan hoa >= so chu cai" % ten, sum(1 for c in unicodedata.normalize("NFC", a) if c.isalpha()) == sum(1 for c in unicodedata.normalize("NFC", out) if c.isalpha()), (a, out))
check("U+0301 sau NFKC giu nghia: t('tổ') == t(NFD('tổ'))", t("tổ") == t(NFD("tổ")))
check("Mn khong nam trong Cf (khong bi bo nham): U+0301, U+0323, U+1161", all(unicodedata.category(chr(c)) != "Cf" for c in (0x301, 0x323, 0x1161)))
# ---- 3. thu tu chuan hoa
THU_TU = [
    ("a ZWSP U+0301", "a​́", "á"), ("a SHY U+0301", "a­́", "á"), ("a WJ U+0301", "a⁠́", "á"),
    ("a CGJ U+0301", "a͏́", "á"), ("e U+0302 ZWSP U+0323", "ê​̣", "ệ"),
    ("jamo ZWSP", "ᄒ​ᅡᆫ", "한"), ("jamo WJ", "ᄒ⁠ᅡ", "하"), ("jamo LRM", "ᄀ‎ᅡᆨ", "각"),
    ("hoa + Cf + dau", "A​́", "á"), ("full-width + Cf + dau", "ａ⁠́", "á"),
]
for ten, a, b in THU_TU:
    check("thu tu chuan hoa [%s]: bang ten sach" % ten, t(a) == t(b), ([hex(ord(c)) for c in t(a)], [hex(ord(c)) for c in t(b)]))
    check("idempotent [%s]" % ten, t(t(a)) == t(a), ([hex(ord(c)) for c in t(a)], [hex(ord(c)) for c in t(t(a))]))
# quet: moi cap (Cf) giua chu cai + dau ket hop
bad = [hex(c) for c in range(0x110000) if not 0xD800 <= c < 0xE000 and unicodedata.category(chr(c)) == "Cf" and t("a" + chr(c) + "́") != t("á")]
check("quet moi Cf giua 'a' va U+0301 -> == 'á'", not bad, "%d lot, vd %s" % (len(bad), bad[:6]))
bad = [hex(c) for c in range(0x110000) if not 0xD800 <= c < 0xE000 and t(t("a" + chr(c) + "b")) != t("a" + chr(c) + "b")]
check("quet: ten_chuan idempotent tren moi code point", not bad, bad[:8])

# ---- 4. dot bien
G_BO, G_T = mhm._BO_VO_HINH, mhm.ten_chuan


def so_bat():
    return sum(t2 for t2 in (t(chr(c) + "ab") == t("ab") for c in CF)) + int(t("a" + chr(0x34f) + "b") == t("ab"))


nen = so_bat()
check("nen: so ca bat tren ma that = %d" % (len(CF) + 1), nen == len(CF) + 1, nen)
try:
    mhm._BO_VO_HINH = dict.fromkeys((0x200B, 0x200C, 0x200D, 0xFEFF))
    check("DOT BIEN dict 4 diem ma cu: Cf khac lot -> do", so_bat() < nen, so_bat())

    class _KhongCGJ:
        def __getitem__(self, cp):
            if unicodedata.category(chr(cp)) == "Cf":
                return None
            raise LookupError(cp)
    mhm._BO_VO_HINH = _KhongCGJ()
    check("DOT BIEN bo U+034F: CGJ lot -> do", so_bat() < nen, so_bat())

    mhm._BO_VO_HINH = G_BO
    mhm.ten_chuan = lambda x: " ".join(x.translate(G_BO).split()).casefold()
    check("DOT BIEN bo NFKC: NFD/full-width lot -> do", mhm.ten_chuan(NFD("tổ")) != mhm.ten_chuan("tổ"))
finally:
    mhm._BO_VO_HINH, mhm.ten_chuan = G_BO, G_T
check("hoan nguyen sau dot bien", so_bat() == nen)

# ---- 5. nap_b + dau-cuoi
for ten, v in (("SHY", "xư­ởng 2"), ("WJ", "nhà⁠ máy"), ("LRM", "‎nhà máy"), ("CGJ", "nhà͏ máy")):
    b = copy.deepcopy(B0)
    b["ten_loai"]["plant"]["ten_vi"].append(v)
    p = os.path.join(tmp, "n.yaml")
    open(p, "w", encoding="utf-8").write(yaml.safe_dump(b, allow_unicode=True))
    try:
        mhm.nap_b(p)
        check("nap_b ten %s" % ten, ten == "SHY")   # 'xư­ởng 2' khong trung ai -> ok; con lai trung 'nhà máy'
    except mhm.MoHinhMienLoi as e:
        check("nap_b ten %s -> trung" % ten, ten != "SHY" and "trung" in str(e), str(e)[:150])
b = copy.deepcopy(B0)
b["ten_loai"]["team"]["ten_vi"].append("x⁠ưởng")
b["ten_loai"]["plant"]["ten_vi"].append("xưởng­")
p = os.path.join(tmp, "n2.yaml")
open(p, "w", encoding="utf-8").write(yaml.safe_dump(b, allow_unicode=True))
try:
    mhm.nap_b(p)
    check("nap_b: ten 'x WJ ưởng' (team) trung 'xưởng' (plant) chi khac WJ/SHY", False)
except mhm.MoHinhMienLoi as e:
    check("nap_b: ten trung chi khac WJ/SHY -> MoHinhMienLoi", "trung" in str(e), str(e)[:150])

probe = os.path.join(tmp, "probe.py")
with open(probe, "w", encoding="utf-8") as f:
    f.write(r'''# -*- coding: utf-8 -*-
import json, os, sys
BACKEND = os.path.abspath(sys.argv[1])
for k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")]:
    os.environ.pop(k, None)
os.environ.update({"EXTERNAL_API_BASE_URL": "http://mes-gia.invalid", "EXTERNAL_API_TOKEN": "x", "OEE_API_TOKEN": "x",
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "API_KEYS": "khoa-probe-v5b", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "false",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b:x@127.0.0.1:1/khong_co"})
sys.path.insert(0, BACKEND)
os.chdir(BACKEND)
from fastapi.testclient import TestClient
import app.app as A
c = TestClient(A.app)
out = []
for loc, q in json.loads(sys.argv[2]):
    r = c.post("/analyze", json={"input": q, "context": {"locale": loc}}, headers={"Authorization": "Bearer khoa-probe-v5b"})
    j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    out.append({"q": q, "http": r.status_code, "intent": (j.get("intent") or {}).get("intent")})
print("KQ=" + json.dumps(out, ensure_ascii=False))
''')
CAU = [("vi", "dữ liệu của DJVN được cập nhật tới ngày nào"), ("en", "how fresh is the TMS data?")]


def sao(ten, sua):
    dst = os.path.join(tmp, ten)
    shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("tests", "__pycache__", ".venv", "*.log", "*.pyc"))
    p = os.path.join(dst, "app", "config", "mo_hinh_mien.yaml")
    s = sua(open(p, encoding="utf-8").read())
    open(p, "w", encoding="utf-8").write(s)
    return dst


dirs = {
    "ok": sao("ok", lambda s: s.replace("plant: {ten_vi: [xưởng]", "plant: {ten_vi: [xưởng, tổ hợp⁠ mới]")),
    "shy": sao("shy", lambda s: s.replace("team: {ten_vi: [tổ, team]", "team: {ten_vi: [tổ, team, x­ưởng]")),
    "wj_dau": sao("wj", lambda s: s.replace("team: {ten_vi: [tổ, team]", "team: {ten_vi: [tổ, team, ⁠xưởng]")),
}
pr = {k: subprocess.Popen([sys.executable, probe, d, json.dumps(CAU)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          cwd=d, env=dict(os.environ, PYTHONPATH=d)) for k, d in dirs.items()}
for k, p in pr.items():
    try:
        o, e = p.communicate(timeout=290)
    except subprocess.TimeoutExpired:
        p.kill()
        o, e = p.communicate()
    dd = [x for x in o.splitlines() if x.startswith("KQ=")]
    if k == "ok":
        r = json.loads(dd[-1][3:]) if p.returncode == 0 and dd else None
        check("e2e [ok] chat -> /analyze 200 + data_freshness (B co ten chua Cf nhung khong trung)",
              r is not None and all(x["http"] == 200 and x["intent"] == "data_freshness" for x in r), e[-300:] if r is None else r)
    else:
        check("e2e [%s] ten trung chi khac ky tu vo hinh -> fail-closed (app khong len hoac moi /analyze khac 200), MoHinhMienLoi 'trung'" % k,
              "MoHinhMienLoi" in e and "trung" in e and (p.returncode != 0 or all(x["http"] != 200 for x in json.loads(dd[-1][3:]))), e[-200:])

shutil.rmtree(tmp, ignore_errors=True)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
