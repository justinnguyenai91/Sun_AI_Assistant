# -*- coding: utf-8 -*-
"""BAI56 vong 3 - ca pha cua TESTER (doc lap voi test_bai56.py cua coder).
A. oracle C24L rieng cua tester (khong goi ktl.ngon_ngu de tinh ky vong) x 9 locale x 6 loai cau tra loi
B. E2E: cau chat -> /analyze (TestClient, Groq/MES/DB gia) cho cau hoi dau hieu ca x 9 locale (ke ca khong phai chuoi)
C. dot bien: dua 1 quyet dinh ngon ngu / 1 cau ra ngoai ktl trong ban sao tam -> bo ratchet cua coder phai DO
D. lo cua ratchet (ghi nhan, in "LO:" - khong lam do bo, chi la bang chung cho bao cao)
Dong cuoi: DAT/HONG. Khong goi Groq/MES/DB; thu muc tam do mkdtemp, xoa dung bien do.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import ast
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
PY = sys.executable

for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid"}),
    "EXTERNAL_API_TOKEN": "TOK-OK-v3t", "OEE_API_TOKEN": "TOK-OK-v3t", "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-v3t", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost", "BACKEND": "groq",
    "PORT": "8000", "TOOL_SCHEMA_ENABLED": "false", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://v3t:x@127.0.0.1:1/khong_co", "KIEM_SO_CHAN": "1",
})

total = 0
fails = 0


def check(name, cond, chi_tiet=""):
    global total, fails
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, str(chi_tiet)[:300])


HAN = re.compile("[가-힣]")
VI = re.compile("[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.I)


def oracle(loc):
    """C24L viet lai doc lap: True=vi/False=en; None/rong/vi* -> vi; ko* -> ko; chuoi khac -> en; khong phai chuoi -> vi."""
    if loc is True:
        return "vi"
    if loc is False:
        return "en"
    if not isinstance(loc, str):
        return "vi"
    s = loc.strip().lower()
    if not s or s.startswith("vi"):
        return "vi"
    return "ko" if s.startswith("ko") else "en"


def ngon_cua(text):
    if HAN.search(text):
        return "ko"
    if VI.search(text):
        return "vi"
    return "en"


# locale gui qua /analyze la JSON -> chi co chuoi / null / bool / so
LOCS = ["vi", "en", "ko", "ko-KR", "en-US", "fr", None, True, 123]
LOCS_HAM = LOCS + [False, "", "  ", " ko-KR ", "KO_kr", "ja", [], {}]

# ============================================================================ A. 6 loai cau tra loi x locale
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.ai import phep_tinh as pt  # noqa: E402
from app.planner import dau_hieu_ca as dh  # noqa: E402
from app.planner import ten_goi_map as tgm  # noqa: E402
from app import chong_gui_dup as cgd  # noqa: E402
from app.adapters import data_notes as dn  # noqa: E402

check("A0 ktl.ngon_ngu khop oracle tester tren %d gia tri" % len(LOCS_HAM),
      all(ktl.MA_NGON_NGU[ktl.ngon_ngu(x)] == oracle(x) for x in LOCS_HAM),
      [(x, ktl.ngon_ngu(x), oracle(x)) for x in LOCS_HAM if ktl.MA_NGON_NGU[ktl.ngon_ngu(x)] != oracle(x)])

rows = [{"line": "L1", "sl": 10, "ke_hoach": 12}, {"line": "L2", "sl": 20, "ke_hoach": 18}]
for loc in LOCS_HAM:
    ky = oracle(loc)
    ten = repr(loc)
    # A1 phep tinh (thanh cong + ly do khong tinh duoc)
    for nhom, spec in (("tong", {"loai": "tong", "cot": "sl"}), ("loi", {"loai": "tong", "cot": "khong_co"}),
                       ("rong", {"loai": "tong", "cot": "sl"})):
        r = pt.tinh(spec, [] if nhom == "rong" else rows, lang=loc)
        s = json.dumps(r, ensure_ascii=False)
        # nhan "L1"/"sl" la du lieu - bo di; kiem chu Han / Viet
        sd = re.sub(r"\b(L1|L2|sl|ke_hoach|khong_co)\b", "", s)
        check("A1 phep_tinh %s lang=%s -> %s" % (nhom, ten, ky), ngon_cua(sd) == ky if ky != "en" else not HAN.search(sd) and not VI.search(sd), sd[:160])
    # A2 OEE ghi chu (so vo ly + so am)
    dn.begin()
    dn.ghi_cau("oee_vo_ly_am", x="L1 OA 120,00%")
    wl = "\n".join(dn.warnings(ky == "vi", False, lang=loc))
    check("A2 oee ghi_cau lang=%s -> %s" % (ten, ky), bool(wl) and (ngon_cua(re.sub(r"L1 OA 120,00%", "", wl)) == ky if ky != "en" else not HAN.search(wl) and not VI.search(wl)), wl[:160])
    # A3 hoi sau (dw): ghi chu cau
    cau_hs = ktl.cau("hs_walk_cat", loc, n=3, loai="x")
    check("A3 hoi_sau hs_walk_cat lang=%s -> %s" % (ten, ky), (bool(HAN.search(cau_hs)) == (ky == "ko")), cau_hs[:120])
    # A4 chong dup
    ct = cgd._notice_payload(loc, None, None)["chat_text"]
    check("A4 chong_dup lang=%s -> %s" % (ten, ky), ngon_cua(ct) == ky, ct)
    ct_b = cgd._notice_payload(loc, None, None)["blocks"]
    check("A4b chong_dup blocks cung ngon ngu voi chat_text lang=%s" % ten, ngon_cua(json.dumps(ct_b, ensure_ascii=False)) == ky, str(ct_b)[:160])
    # A5 ten goi
    sl = {"ten_goi": "ABC", "khoa": "model", "lua_chon": [{"ma": "M1", "khoa": "model", "loai": "model", "ten_danh_muc": "", "ten_goi": "ABC"}]}
    cs = tgm.cau_hoi_sai_loai(sl, "TMS", lang=loc)
    cs2 = tgm.cau_hoi_sai_loai({"ten_goi": "ABC", "khoa": "model", "lua_chon": []}, "TMS", lang=loc)
    for nh, c in (("1 ma", cs), ("khong tim", cs2)):
        c0 = re.sub(r"\b(ABC|M1|TMS|model)\b", "", c)
        check("A5 ten_goi %s lang=%s -> %s" % (nh, ten, ky), (bool(HAN.search(c0)) == (ky == "ko")) and (bool(VI.search(c0)) == (ky == "vi")), c[:160])
    nl = tgm.nhan_loai("vật tư", loc)
    check("A5b ten_goi.nhan_loai lang=%s -> %s" % (ten, ky), (bool(HAN.search(nl)) == (ky == "ko")) and (bool(VI.search(nl)) == (ky == "vi")), nl)
    # A6 dau hieu ca
    for nh, c in (("khung_gio", dh.cau_khung_gio(loc)), ("huong_dan", dh.cau_huong_dan(loc))):
        check("A6 dau_hieu_ca %s lang=%s -> %s" % (nh, ten, ky), ngon_cua(c) == ky, c[:120])
    cc = dh.cau_khung_chua_toi("sản lượng hôm nay từ 23h đến 23:59", loc)
    if cc:
        check("A6b dau_hieu_ca khung_chua_toi lang=%s -> %s" % (ten, ky), ngon_cua(cc) == ky, cc[:120])

# ============================================================================ B. E2E chat -> /analyze
KQ = {}


def e2e():
    import httpx
    from fastapi.testclient import TestClient
    from app import app as appmod
    from app import history
    from app.ai import groq_keys, llm_router, synthesis

    def _xu_ly(req):
        return httpx.Response(500, text="<html>loi</html>")
    _goc = httpx.AsyncClient.__init__

    def _init(self, *a, **kw):
        kw["transport"] = httpx.MockTransport(_xu_ly)
        _goc(self, *a, **kw)
    httpx.AsyncClient.__init__ = _init

    class _Ctx:
        async def get_or_create_conversation(self, **kw):
            return None

        async def save_message(self, **kw):
            return None

        async def get_context(self, s):
            return {}

        async def update_context(self, *a, **k):
            return None

        async def merge_context_with_request(self, s, r):
            return r

        async def extract_and_save_context(self, *a, **k):
            return None

    async def _cam(*a, **k):
        raise RuntimeError("v3t: khong duoc goi Groq")

    async def _intent(q):
        return {"intent": "statistic", "source": "v3t"}

    async def _rong(**kw):
        return None
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _cam
    synthesis._groq_chat = _cam
    appmod.intent_parser.parse = _intent
    appmod.context_manager = _Ctx()
    history.record_exchange = _rong
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
    cli = TestClient(appmod.app, raise_server_exceptions=False)
    cau = {  # cung lop "dau hieu ca / khung gio" nhung KHAC ca coder (3h-5h, 14:00-16:00, cuoi ca...)
        "khung": "sản lượng TMS hôm qua từ 3h đến 5h",
        "khung2": "sản lượng TMS hôm qua từ 14:00 đến 16:00",
        "ca_chua_toi": "sản lượng TMS ca đêm ngày mai",
        "huong_dan_ca": "sản lượng TMS theo ca hôm qua",
    }
    out = {}
    for k, q in cau.items():
        for i, loc in enumerate(LOCS):
            r = goi_analyze(cli, "/analyze", json={"input": q, "context": {"locale": loc, "factoryCode": "TMS", "mesToken": "TOK-GIA-v3t"},
                                           "session_id": "v3t-%s-%d" % (k, i)}, headers={"Authorization": "Bearer khoa-api-v3t"})
            try:
                b = r.json()
            except Exception:
                b = {}
            out["%s|%d" % (k, i)] = {"http": r.status_code, "chat_text": b.get("chat_text") or "", "err": b.get("error"),
                                      "blocks": json.dumps(b.get("blocks") or [], ensure_ascii=False)}
    return out


_log = io.StringIO()
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(_log):
    KQ = e2e()
for k, v in sorted(KQ.items()):
    q, i = k.split("|")
    loc = LOCS[int(i)]
    ky = oracle(loc)
    ct = v["chat_text"]
    check("B1 %s locale=%r http 200 va co chat_text" % (q, loc), v["http"] == 200 and bool(ct), (v["http"], v["err"], ct[:80]))
    if v["http"] == 200 and ct:
        # cau hoi tieng Viet co dau -> effective_locale co the doi sang vi (theo noi dung cau hoi); chi kiem: neu client = ko thi
        # tra loi phai la ko hoac vi (khong bao gio en); mac dinh: khong duoc tron hai ngon ngu trong 1 cau tra loi
        l1 = ngon_cua(ct)
        trong = bool(HAN.search(ct)) and bool(VI.search(ct))
        check("B2 %s locale=%r khong tron Han+Viet trong 1 cau tra loi" % (q, loc), not trong, ct[:200])
        if ky == "ko" and q in ("khung", "khung2", "huong_dan_ca", "ca_chua_toi"):
            check("B3 %s locale=%r (ko) tra loi khong phai tieng Anh tran" % (q, loc), l1 in ("ko", "vi"), ct[:160])

# ============================================================================ C. dot bien trong ban sao tam
tmp = tempfile.mkdtemp(prefix="v3t_mut_")
try:
    dst = os.path.join(tmp, "Backend")
    shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "temp_*", "data"))

    def chay_bai56():
        p = subprocess.run([PY, "-I", os.path.join(dst, "tests", "test_bai56.py")], cwd=dst, capture_output=True, text=True, timeout=900)
        out = (p.stdout or "") + (p.stderr or "")
        return p.returncode, [l for l in out.splitlines() if l.startswith("SAI")]

    def doi(rel, f):
        p = os.path.join(dst, rel)
        goc = open(p, encoding="utf-8").read()
        open(p, "w", encoding="utf-8").write(f(goc))
        return goc

    def phuc(rel, goc):
        open(os.path.join(dst, rel), "w", encoding="utf-8").write(goc)

    rc0, sai0 = chay_bai56()
    check("C0 nen: test_bai56 xanh tren ban sao", rc0 == 0, sai0[:3])
    muts = {
        "M1 quyet dinh ngon ngu ngoai ktl (startswith ko, bien locale)": (
            "app/chong_gui_dup.py", lambda s: s + '\n\ndef _mut(locale):\n    return str(locale).lower().startswith("ko")\n', "H1"),
        "M2 quyet dinh ngon ngu ngoai ktl (locale == 'en' trong ham co san)": (
            "app/planner/dau_hieu_ca.py", lambda s: s.replace("def cau_khung_gio(locale: str = \"vi\") -> str:",
                                                              "def cau_khung_gio(locale: str = \"vi\") -> str:\n    if locale == \"en\":\n        return \"x\"", 1), "H1"),
        "M3 cau Viet moi ngoai ktl (ham moi)": (
            "app/chong_gui_dup.py", lambda s: s + '\n\ndef _mut2():\n    return "Không có dữ liệu cho kỳ này nhé bạn"\n', "I1"),
        "M4 cau Viet moi trong ham da co trong danh sach NO": (
            "app/adapters/dem_serial_service.py", lambda s: s.replace("def soan_tra_loi", "_MUT3 = None\n\n\ndef _mut_dummy():\n    return None\n\n\ndef soan_tra_loi", 1).replace(
                "def soan_tra_loi(", "def soan_tra_loi(", 1), None),
    }
    for ten_m, (rel, f, mong) in muts.items():
        if mong is None:
            continue
        goc = doi(rel, f)
        try:
            rc, sai = chay_bai56()
        finally:
            phuc(rel, goc)
        check("C %s -> test_bai56 phai DO (%s)" % (ten_m, mong), rc != 0 and any(mong in x for x in sai), (rc, sai[:3]))

    # lo cua ratchet - ghi nhan bang chung (khong lam do bo nay)
    lo = {
        "L1 bien khac ten (ui, accept_language) + dict.get(str(ui)[:2])": (
            "app/chong_gui_dup.py", '\n\ndef _lo1(ui):\n    return {"ko": 1}.get(str(ui)[:2], 0)\n\ndef _lo1b(accept_language):\n    return accept_language == "ko"\n'),
        "L2 cau Viet khong dau ('Khong co du lieu cho ky nay')": (
            "app/chong_gui_dup.py", '\n\ndef _lo2(x):\n    return "Khong co du lieu cho ky nay nhe"\n'),
        "L3 f-string manh ngan ('{x} không có')": (
            "app/chong_gui_dup.py", '\n\ndef _lo3(x):\n    return f"{x} không có"\n'),
        "L4 cau tieng Anh dung ngoai ktl": (
            "app/chong_gui_dup.py", '\n\ndef _lo4(x):\n    return "There is no data for this period, please try again"\n'),
        "L5 bien ten 'vi' (nhu moc_noi_tai._la_vi): vi.startswith('vi')": (
            "app/chong_gui_dup.py", '\n\ndef _lo5(vi):\n    return vi.strip().lower().startswith("vi")\n'),
    }
    for ten_l, (rel, them) in lo.items():
        goc = doi(rel, lambda s, them=them: s + them)
        try:
            rc, sai = chay_bai56()
        finally:
            phuc(rel, goc)
        print("LO: %s -> ratchet %s" % (ten_l, "BAT (do)" if rc != 0 else "KHONG BAT (xanh)"))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ============================================================================ D. quet doc lap: quyet dinh ngon ngu ngoai ktl, MOI ten bien
def quet_doc_lap():
    kq = []
    for dp, _dn, fns in os.walk(os.path.join(BACKEND, "app")):
        for fn in fns:
            p = os.path.join(dp, fn)
            if not fn.endswith(".py") or p.endswith("khung_tra_loi.py"):
                continue
            t = ast.parse(open(p, encoding="utf-8").read())
            for n in ast.walk(t):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "startswith" and n.args \
                        and isinstance(n.args[0], ast.Constant) and n.args[0].value in ("vi", "ko", "en"):
                    kq.append((os.path.relpath(p, BACKEND), n.lineno))
    return kq


_dl = quet_doc_lap()
print("LO: startswith('vi'|'ko'|'en') bat ke ten bien ngoai ktl: %s" % _dl)
check("D1 khong con startswith('vi'/'ko'/'en') ngoai ktl, tru locale_detect (ngoai le H)",
      [x for x in _dl if x[0] != "app/locale_detect.py"] == [], _dl)

print("DAT — 0 loi (%d ca)" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
