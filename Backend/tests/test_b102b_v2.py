# -*- coding: utf-8 -*-
"""B102b vong 2 — MOT co che "cho lam ro" cho moi cong hoi lai truoc planner + ngu canh luu CA yeu cau nhieu nha may.

Lop loi: Sun hoi lai (thieu ky / thieu nha may) thi phan DA HIEU cua cau (ky, nha may...) bi mat; cau nhieu nha may thi
ngu canh chi nho mot nha may. Test E2E: TestClient /analyze nhieu luot cung phien (probe tests/_b102b_v2_probe.py, MES gia,
Planner + ContextManager that), ban goc 61f4bd48 phai DO, dot bien phai bi bat, don vi cho cac ham dung chung.

Chay: python tests/test_b102b_v2.py (tu Backend). Ban goc doi bang B102B_V2_GOC (mac dinh 61f4bd48).
"""
import asyncio
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
PROBE = os.path.join(HERE, "_b102b_v2_probe.py")
SHARED = os.path.join(HERE, "_b102b_tester_probe.py")
GOC = os.environ.get("B102B_V2_GOC", "61f4bd48")
fails = total = 0


def check(name, cond, extra=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, ("| %s" % (extra,) if extra is not None else ""))


def chay_probe(backend, chon):
    r = subprocess.run([sys.executable, PROBE, backend, ",".join(chon)], cwd=backend, capture_output=True,
                       text=True, timeout=1500)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])["kq"]
    except Exception:  # noqa: BLE001
        print("GHI CHU probe %s loi: %s" % (backend, (r.stderr or "")[-1500:]))
        return {}


NAY = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
HQ = (NAY - timedelta(days=1)).isoformat()
T9, T8 = "2026-09-01", "2026-08-01"
CA_HAI = ["DJVN", "TMS"]
CHUOI = ["v2_nm_giu_ky", "v2_nm_giu_ky_dj", "v2_ky_giu_nm", "v2_hai_cong", "v2_tra_loi_khac", "v2_mf_pham_vi",
         "v2_mf_ca_hai_loi", "v2_mf_roi_mot", "v2_mf_roi_mot_ro", "v2_mf_roi_mot_lai_mf"]


def L(kq, ten, i):
    try:
        return kq[ten][i]
    except Exception:  # noqa: BLE001
        return {}


def hosts(l):
    return sorted({g[0] for g in l.get("goi") or []})


def tu(l):
    return sorted({g[2] for g in l.get("goi") or [] if g[2]})


def fcs(l):
    return (l.get("ctx") or {}).get("factory_codes")


# Moi ky vong la (ten, ham kiem) de dot bien biet chuoi nao phai do
def kiem(kq, p=""):
    r = {}

    def c(ten, chuoi, cond, extra=None):
        check(p + ten, cond, extra)
        r.setdefault(chuoi, []).append(bool(cond))
    # A. cong hoi lai NHA MAY giu ky da hieu
    c("A1 hoi nha may: luot 1 chua goi MES", "v2_nm_giu_ky", L(kq, "v2_nm_giu_ky", 0).get("goi") == [])
    c("A1 'TMS' sau 'san luong thang 9/2026' -> TMS thang 9", "v2_nm_giu_ky",
      hosts(L(kq, "v2_nm_giu_ky", 1)) == ["TMS"] and tu(L(kq, "v2_nm_giu_ky", 1)) == [T9], L(kq, "v2_nm_giu_ky", 1).get("goi"))
    c("A2 'nha may DJVN nhe' sau 'san luong hom qua' -> DJVN hom qua", "v2_nm_giu_ky_dj",
      hosts(L(kq, "v2_nm_giu_ky_dj", 1)) == ["DJVN"] and tu(L(kq, "v2_nm_giu_ky_dj", 1)) == [HQ], L(kq, "v2_nm_giu_ky_dj", 1).get("goi"))
    # B. cong hoi lai KY giu nha may da hieu
    c("B1 'thang 8/2026' sau 'san luong DJVN' -> DJVN thang 8", "v2_ky_giu_nm",
      hosts(L(kq, "v2_ky_giu_nm", 1)) == ["DJVN"] and tu(L(kq, "v2_ky_giu_nm", 1)) == [T8], L(kq, "v2_ky_giu_nm", 1).get("goi"))
    # C. hai cong lien tiep
    h = "v2_hai_cong"
    c("C1 thieu ca hai: luot 1 va 2 deu hoi lai, chua goi MES", h, L(kq, h, 0).get("goi") == [] and L(kq, h, 1).get("goi") == [])
    c("C1 luot 3 'thang 9/2026' -> TMS thang 9 (nha may tu luot 2 con)", h,
      hosts(L(kq, h, 2)) == ["TMS"] and tu(L(kq, h, 2)) == [T9], L(kq, h, 2).get("goi"))
    # D. tra loi khong dung o con thieu -> khong ghep cau cu
    h = "v2_tra_loi_khac"
    c("D1 'hom qua' khi dang hoi nha may: khong ghep ky thang 9; 'TMS' luot 3 la hom qua", h,
      T9 not in tu(L(kq, h, 2)) and hosts(L(kq, h, 2)) == ["TMS"] and tu(L(kq, h, 2)) == [HQ], L(kq, h, 2).get("goi"))
    # E. nhieu nha may
    h = "v2_mf_pham_vi"
    c("E1 mot nua loi: ngu canh nho CA hai nha may", h, fcs(L(kq, h, 0)) == ["TMS", "DJVN"] and L(kq, h, 0).get("ctx", {}).get("factory_code") == "TMS",
      L(kq, h, 0).get("ctx"))
    c("E1 'theo line thi sao?' goi CA hai nha may", h, hosts(L(kq, h, 1)) == CA_HAI, hosts(L(kq, h, 1)))
    h = "v2_mf_ca_hai_loi"
    c("E2 ca hai loi (500): ngu canh van nho CA hai nha may", h, L(kq, h, 0).get("http") == 500 and fcs(L(kq, h, 0)) == ["TMS", "DJVN"],
      (L(kq, h, 0).get("http"), L(kq, h, 0).get("ctx")))
    c("E2 'theo line thi sao?' goi CA hai nha may", h, hosts(L(kq, h, 1)) == CA_HAI, hosts(L(kq, h, 1)))
    h = "v2_mf_roi_mot"
    c("E3 'the con DJVN?' (khong ro o ngu canh yeu cau) -> chi DJVN, pham vi nhieu nha may bi xoa", h,
      hosts(L(kq, h, 1)) == ["DJVN"] and fcs(L(kq, h, 1)) == [], (L(kq, h, 1).get("goi"), fcs(L(kq, h, 1))))
    h = "v2_mf_roi_mot_ro"
    c("E4 'the con DJVN?' voi factoryCode=DJVN trong yeu cau -> chi DJVN (khong keo ve ca hai)", h,
      hosts(L(kq, h, 1)) == ["DJVN"] and fcs(L(kq, h, 1)) == [], (hosts(L(kq, h, 1)), fcs(L(kq, h, 1))))
    h = "v2_mf_roi_mot_lai_mf"
    c("E5 hai nha may -> chi DJVN -> 'theo line?' giu DJVN (khong quay ve hai nha may)", h,
      hosts(L(kq, h, 2)) == ["DJVN"] and fcs(L(kq, h, 2)) == [], (hosts(L(kq, h, 2)), fcs(L(kq, h, 2))))
    return r


kq_moi = chay_probe(BACKEND, CHUOI)
check("probe cay hien tai chay duoc", bool(kq_moi))
kiem(kq_moi)

# ---------------------------------------------------------------- don vi: bo doc o thieu + ham dung chung
sys.path.insert(0, BACKEND)
os.environ.setdefault("BACKEND", "groq")
os.environ.setdefault("PORT", "8000")
os.environ.setdefault("RATE_LIMIT", "100000")
os.environ.setdefault("ALLOW_ORIGINS", "http://localhost")
os.environ.setdefault("API_KEYS", "khoa-b102b-v2")
os.environ.setdefault("MES_FACTORY_BASE_URLS", json.dumps({"TMS": "http://a.invalid", "FAC01": "http://a.invalid",
                                                         "DJVN": "http://b.invalid", "DJVN1": "http://b.invalid"}))
os.environ.setdefault("REDIS_ENABLED", "false")
os.environ.setdefault("DATABASE_ENABLED", "false")
from app import app as appmod  # noqa: E402


class _Kho:
    def __init__(self):
        self.d = {}

    async def get(self, k):
        return self.d.get(k)

    async def set(self, k, v, ttl=None):
        self.d[k] = v

    async def delete(self, k):
        self.d.pop(k, None)


def chay(co):
    return asyncio.new_event_loop().run_until_complete(co)


f = appmod._chi_co_nha_may
check("U1 'TMS' la cau chi co nha may", (f("TMS") or {}).get("text") == "TMS")
check("U1 'nha may DJVN nhe' la cau chi co nha may", (f("nhà máy DJVN nhé") or {}).get("text") == "DJVN")
check("U1 'TMS va DJVN' -> hai ma", (f("TMS và DJVN") or {}).get("text") == "TMS DJVN")
for xau in ("sản lượng TMS", "", "hôm qua", "TMS " + "x" * 300, "cho tôi xem TMS", None, 5):
    check("U2 %r KHONG phai cau chi co nha may" % (xau,), f(xau) is None)
K = appmod._cho_ky_key("s1", "u1")
kho = _Kho()
chay(appmod._cho_lam_ro_luu("s1", "sản lượng tháng 9/2026", kho, "u1", ("nha_may",)))
check("U3 luu JSON {cau, thieu}", json.loads(kho.d[K]) == {"cau": "sản lượng tháng 9/2026", "thieu": ["nha_may"]})
check("U3 o thieu nha_may: tra loi 'TMS' -> ghep", chay(appmod._cho_lam_ro_ghep("s1", "TMS", kho, "u1")) == "sản lượng tháng 9/2026 TMS")
check("U3 doc xong xoa khoa", K not in kho.d)
chay(appmod._cho_lam_ro_luu("s1", "sản lượng tháng 9/2026", kho, "u1", ("nha_may",)))
check("U4 o thieu nha_may: tra loi 'thang 8/2026' (la ky) -> KHONG ghep, xoa khoa",
      chay(appmod._cho_lam_ro_ghep("s1", "tháng 8/2026", kho, "u1")) is None and K not in kho.d)
chay(appmod._cho_lam_ro_luu("s1", "sản lượng TMS", kho, "u1", ("ky",)))
check("U5 o thieu ky: 'TMS' -> khong ghep", chay(appmod._cho_lam_ro_ghep("s1", "DJVN", kho, "u1")) is None)
kho.d[K] = "sản lượng theo line"  # khoa dang cu (B53b1) = chuoi tron, thieu ky
check("U6 khoa dang cu (chuoi tron) van ghep voi ky", chay(appmod._cho_lam_ro_ghep("s1", "tháng 8/2026", kho, "u1")) == "sản lượng theo line tháng 8/2026")
kho.d[K] = "{hong json"
check("U7 JSON hong -> None, khong no", chay(appmod._cho_lam_ro_ghep("s1", "TMS", kho, "u1")) is None)

# ---------------------------------------------------------------- tinh: MOI cong hoi lai truoc planner khai bao o thieu
src = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
for m in re.finditer(r'"needs_(factory|period)": True', src):
    truoc = src[max(0, m.start() - 1800):m.start()]
    check("S1 cong needs_%s o vi tri %d goi _cho_lam_ro_luu truoc khi tra" % (m.group(1), m.start()), "_cho_lam_ro_luu(" in truoc)
# 3.2-R intraday and LEAD-44 scan_count each add a factory gate; both call _cho_lam_ro_luu first (S1)
check("S2 co du 7 cong (6 nha may, incl. 3.2-R intraday + LEAD-44 scan_count, + 1 ky)", len(re.findall(r'"needs_(?:factory|period)": True', src)) == 7)
check("S3 khong con noi nao goi _cho_ky_luu ngoai dinh nghia", src.count("_cho_ky_luu(") == 1)

# ---------------------------------------------------------------- ban goc 61f4bd48 phai DO
tmp = tempfile.mkdtemp(prefix="b102bv2_goc_")
try:
    g = subprocess.run(["git", "-C", os.path.dirname(BACKEND), "archive", GOC, "Backend"], capture_output=True, timeout=120)
    if g.returncode == 0 and g.stdout:
        with tarfile.open(fileobj=io.BytesIO(g.stdout)) as tf:
            tf.extractall(tmp)
        for ten in (PROBE, SHARED):
            shutil.copy(ten, os.path.join(tmp, "Backend", "tests", os.path.basename(ten)))
        kq_goc = chay_probe(os.path.join(tmp, "Backend"), CHUOI)
        n0, f0 = total, fails
        fails_truoc = fails
        _in = sys.stdout
        sys.stdout = io.StringIO()  # cac SAI cua ban goc la DUNG KY VONG, khong in
        kiem(kq_goc, "GOC ")
        sys.stdout = _in
        do = fails - fails_truoc
        fails = fails_truoc  # cac SAI cua ban goc la DUNG KY VONG (phai do)
        total = n0
        check("ban goc %s DO o >= 6 kiem tra (do %d)" % (GOC, do), do >= 6)
    else:
        check("git archive %s" % GOC, False)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ---------------------------------------------------------------- dot bien (ban sao trong mkdtemp)
CTXM, PL = "app/planner/context_manager.py", "app/planner/planner.py"
GATE = 'await _cho_lam_ro_luu(session_id, user_input, _rc_ck, user_id, ("nha_may",))  # B102b v2: giu phan da hieu'
DOT_BIEN = {
    "cong nha may khong luu cau cho": ([("app/app.py", GATE, "pass", 4)], ["v2_nm_giu_ky", "v2_nm_giu_ky_dj", "v2_hai_cong"]),
    "bo doc o thieu nha_may": ([("app/app.py", '"nha_may": _chi_co_nha_may}', "}")], ["v2_nm_giu_ky", "v2_hai_cong"]),
    "khong chot ke hoach ca yeu cau": ([(PL, "            _chot_ke_hoach_nhieu_nha_may(codes)\n", "")], ["v2_mf_pham_vi", "v2_mf_ca_hai_loi"]),
    "khong xoa pham vi nhieu nha may o cau mot nha may": ([(CTXM, '        updates["factory_codes"] = [str(x)', '        _bo = [str(x)')],
                                                          ["v2_mf_roi_mot", "v2_mf_roi_mot_lai_mf"]),
    "ke thua pham vi nhieu nha may du da nem ro mot nha may": ([(CTXM, "if not _nem_ro and not req_context", "if not req_context")],
                                                               ["v2_mf_roi_mot_ro"]),
}
for ten_db, (sua, chon) in DOT_BIEN.items():
    d = tempfile.mkdtemp(prefix="b102bv2_db_")
    try:
        ban = os.path.join(d, "Backend")
        shutil.copytree(BACKEND, ban, ignore=shutil.ignore_patterns(".env*", "__pycache__", "*.pyc"))
        ok = True
        for (fl, a, b, *n) in sua:
            pth = os.path.join(ban, fl)
            s = open(pth, encoding="utf-8").read()
            ok = ok and s.count(a) == (n[0] if n else 1)
            open(pth, "w", encoding="utf-8").write(s.replace(a, b))
        check("dot bien %r: chuoi goc co dung 1 lan" % ten_db, ok)
        kq_db = chay_probe(ban, chon)
        # chay lai bo kiem tren ket qua dot bien, im lang; chuoi nao do thi tinh
        _in = sys.stdout
        sys.stdout = io.StringIO()
        f_truoc = fails
        res = kiem(kq_db, "DB ")
        sys.stdout = _in
        do = [c for c in chon if not all(res.get(c, [False]))]
        fails = f_truoc
        total -= sum(len(v) for v in res.values())
        check("dot bien %r bi bat (do %s)" % (ten_db, do), bool(do) and len(kq_db) == len(chon))
    finally:
        shutil.rmtree(d, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
