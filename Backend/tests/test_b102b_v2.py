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
sys.path.insert(0, BACKEND)

from app.adapters.dem_serial_service import FACTORY_CONFIG_PATH  # noqa: E402
PROBE = os.path.join(HERE, "_b102b_v2_probe.py")
SHARED = os.path.join(HERE, "_b102b_tester_probe.py")
GOC = os.environ.get("B102B_V2_GOC", "61f4bd48")
fails = total = 0


def _is_config_call(call):
    """True when a recorded MES call is the day-start Factory Configuration read (E904)."""
    path = call[1] if isinstance(call, (list, tuple)) and len(call) > 1 else None
    return isinstance(path, str) and path.endswith(FACTORY_CONFIG_PATH)


def _mes_data_calls(calls):
    """Recorded MES calls except the day-start Factory Configuration read."""
    return [c for c in calls if not _is_config_call(c)]


def _mes_config_calls(calls):
    """Day-start Factory Configuration reads within the recorded calls (E913: at most one per turn)."""
    return [c for c in calls if _is_config_call(c)]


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
    return sorted({g[0] for g in _mes_data_calls(l.get("goi") or [])})


def tu(l):
    return sorted({g[2] for g in _mes_data_calls(l.get("goi") or []) if g[2]})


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
    c("A1 hoi nha may: luot 1 khong goi config", "v2_nm_giu_ky",
      not _mes_config_calls(L(kq, "v2_nm_giu_ky", 0).get("goi") or []), L(kq, "v2_nm_giu_ky", 0).get("goi"))
    c("A1 'TMS' sau 'san luong thang 9/2026' -> TMS thang 9", "v2_nm_giu_ky",
      hosts(L(kq, "v2_nm_giu_ky", 1)) == ["TMS"] and tu(L(kq, "v2_nm_giu_ky", 1)) == [T9], L(kq, "v2_nm_giu_ky", 1).get("goi"))
    c("A2 'nha may DJVN nhe' sau 'san luong hom qua' -> DJVN hom qua", "v2_nm_giu_ky_dj",
      hosts(L(kq, "v2_nm_giu_ky_dj", 1)) == ["DJVN"] and tu(L(kq, "v2_nm_giu_ky_dj", 1)) == [HQ], L(kq, "v2_nm_giu_ky_dj", 1).get("goi"))
    # B. cong hoi lai KY giu nha may da hieu — rewritten E138-R1 V2: no code merge;
    # (a) selector asked exactly the typed question, (b) its HISTORY window holds
    # turn 1, (c) the merged plan a real LLM returns from that window runs DJVN Aug.
    _b1 = L(kq, "v2_ky_giu_nm", 1)
    c("B1 (a) selector asked exactly 'thang 8/2026'", "v2_ky_giu_nm", _b1.get("chon") == ["tháng 8/2026"], _b1.get("chon"))
    c("B1 (b) selector history holds turn 1 'san luong DJVN'", "v2_ky_giu_nm",
      any("Q: sản lượng DJVN" in (x or "") for x in (_b1.get("nhan") or [])), (_b1.get("nhan") or [""])[0][:200])
    c("B1 (c) merged plan runs DJVN Aug", "v2_ky_giu_nm",
      hosts(_b1) == ["DJVN"] and tu(_b1) == [T8], _b1.get("goi"))
    c("B1 (c) merged plan: at most 1 factory config read", "v2_ky_giu_nm",
      len(_mes_config_calls(_b1.get("goi") or [])) <= 1, _b1.get("goi"))
    # C. hai cong lien tiep
    h = "v2_hai_cong"
    c("C1 thieu ca hai: luot 1 va 2 deu hoi lai, chua goi MES", h, L(kq, h, 0).get("goi") == [] and L(kq, h, 1).get("goi") == [])
    c("C1 thieu ca hai: luot 1 va 2 khong goi config", h,
      not _mes_config_calls(L(kq, h, 0).get("goi") or []) and not _mes_config_calls(L(kq, h, 1).get("goi") or []),
      (L(kq, h, 0).get("goi"), L(kq, h, 1).get("goi")))
    _c1 = L(kq, h, 2)
    c("C1 (a) luot 3 selector asked exactly 'thang 9/2026'", h, _c1.get("chon") == ["tháng 9/2026"], _c1.get("chon"))
    c("C1 (b) luot 3 selector history holds luot 2 'TMS'", h,
      any("Q: TMS" in (x or "") for x in (_c1.get("nhan") or [])), (_c1.get("nhan") or [""])[0][:200])
    c("C1 (c) luot 3 merged plan runs TMS Sep (nha may tu luot 2)", h,
      hosts(_c1) == ["TMS"] and tu(_c1) == [T9], _c1.get("goi"))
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

# retired 1B: U1-U7 (unit checks of _chi_co_nha_may / _cho_lam_ro_luu / _cho_lam_ro_ghep, 12 checks) and S1-S3 (static
# checks that every needs_* gate stores the pending question, 3 checks): the pending-question regex readers and writes
# are removed; the selector answers the ask_back turn from its HISTORY window (chains A, C, D below cover the behaviour).
sys.path.insert(0, BACKEND)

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
DOT_BIEN = {
    # retired 1B: mutants 'cong nha may khong luu cau cho' and 'bo doc o thieu nha_may' (their targets were removed)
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
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
