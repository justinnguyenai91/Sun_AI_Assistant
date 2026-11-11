# -*- coding: utf-8 -*-
"""B102b tester (sun-tester, doc lap voi coder) — E2E /analyze (TestClient + AsyncClient) nhieu luot cung phien.
Probe: tests/_b102b_tester_probe.py (MES gia o mes_gateway.request, Planner + ContextManager THAT, 0 Groq/MES/DB).

Lop dau vao KHAC ca cua coder (tests/test_b102b.py):
  A. cong hoi lai ky ("san luong TMS" -> "thang 9"), cong hoi lai nha may, cong "ky tuong lai" giua chuoi
  B. nhieu nha may (context.factoryCodes) mot nua loi / ca hai loi: ngu canh phai la cua phan DAU nhu luot thanh cong
  C. 401 roi CUNG phien (cung user = ke thua; user khac = phien moi, khong ke thua) — ban goc 04530792 do o cung user
  D. 4 phien dong thoi (asyncio.gather) khong lan ngu canh
  E. loi roi loi, thanh cong -> loi -> cau tiep, hoi lai "hom qua" sau loi
  F. luot rong roi ve bieu do: khong ve bang ky cu, cau tra loi khong bia so

Chay: python tests/test_b102b_tester.py (tu Backend). Ban goc doi bang B102B_GOC (mac dinh 04530792).
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
PROBE = os.path.join(HERE, "_b102b_tester_probe.py")
GOC = os.environ.get("B102B_GOC", "04530792")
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
T9 = "2026-09-01"
T8 = "2026-08-01"
T2 = NAY - timedelta(days=NAY.weekday())

CHUOI = ["t_hoi_ky", "t_hoi_ky_dj", "t_hoi_ky_loi", "t_hoi_lai_hq", "t_gate_giua", "t_gate_giua_loi", "t_tuong_lai",
         "t_mf_tms_loi", "t_mf_dj_loi", "t_mf_hai_loi", "t_mf_hai_loi_dj", "t_mf_ok", "t_401_cung", "t_401_khac",
         "t_loi_roi_hq", "t_loi_loi", "t_ok_loi_dj", "t_rong_bd", "t_rong_bang", "t_thieu_nm", "t_thieu_nm2", "par"]


def L(kq, ten, i):
    try:
        return kq[ten][i]
    except Exception:  # noqa: BLE001
        return {}


def hosts(l):
    return sorted({g[0] for g in l.get("goi") or []})


def tu(l):
    return sorted({g[2] for g in l.get("goi") or [] if g[2]})


def kiem(kq, nhan):
    p = nhan
    # A. cong hoi lai ky: luot 2 chi co ky -> ghep voi cau cho, goi MES dung nha may + ky
    check(p + "A hoi_ky: luot 1 hoi lai, chua goi MES", L(kq, "t_hoi_ky", 0).get("goi") == [])
    check(p + "A hoi_ky: 'thang 9' -> TMS thang 9", hosts(L(kq, "t_hoi_ky", 1)) == ["TMS"] and tu(L(kq, "t_hoi_ky", 1)) == [T9])
    # A hoi_ky_dj, rewritten E138-R1 V2: the old check assumed code merged turn 1
    # into the selector question. Now (a) the selector is asked exactly the typed
    # "thang 9", (b) its HISTORY window holds turn 1, (c) with the merged plan a
    # real LLM returns from that window the run is DJVN Sep.
    _dj = L(kq, "t_hoi_ky_dj", 1)
    check(p + "A hoi_ky_dj (a) selector asked exactly 'thang 9'", _dj.get("chon") == ["tháng 9"], _dj.get("chon"))
    check(p + "A hoi_ky_dj (b) selector history holds turn 1 'san luong DJVN'",
          any("Q: sản lượng DJVN" in (x or "") for x in (_dj.get("nhan") or [])),
          (_dj.get("nhan") or [""])[0][:200])
    check(p + "A hoi_ky_dj (c) merged plan runs DJVN Sep",
          hosts(_dj) == ["DJVN"] and tu(_dj) == [T9])
    check(p + "A hoi_lai_hq: 'hom qua' sau hoi lai -> hom qua", tu(L(kq, "t_hoi_lai_hq", 1)) == [HQ])
    # luot giua cong hoi lai/tuong lai khong lam hong ngu canh: 'hom qua' sau do
    check(p + "A tuong_lai: ngay mai (cong) khong ghi de ngu canh DJVN thang 9",
          L(kq, "t_tuong_lai", 1).get("ctx", {}).get("factory_code") == "DJVN"
          and L(kq, "t_tuong_lai", 1).get("ctx", {}).get("last_time_from") == T9 and L(kq, "t_tuong_lai", 1).get("goi") == [])
    check(p + "A gate_giua_loi: luot loi roi luot khac, 'hom qua' van dung", tu(L(kq, "t_gate_giua_loi", 2)) == [HQ])
    # B. nhieu nha may: factoryCodes [TMS, DJVN] (hoac [DJVN, TMS]) -> ngu canh la nha may DAU, du loi mot nua hay ca hai
    for ten in ("t_mf_ok", "t_mf_hai_loi"):
        c = L(kq, ten, 0).get("ctx", {})
        check(p + "B %s: ngu canh luot = nha may DAU (TMS), ky thang 9" % ten,
              c.get("factory_code") == "TMS" and c.get("last_time_from") == T9, c)
    c = L(kq, "t_mf_hai_loi_dj", 0).get("ctx", {})
    check(p + "B mf_hai_loi_dj: factoryCodes [DJVN,TMS] ca hai loi -> ngu canh la DJVN (dau), khong phai TMS (cuoi)",
          c.get("factory_code") == "DJVN" and c.get("last_time_from") == T9, c)
    check(p + "B mf_hai_loi: 500 internal_error co dau chua co so + chu phien",
          L(kq, "t_mf_hai_loi", 0).get("http") == 500 and bool(L(kq, "t_mf_hai_loi", 0).get("chua_co_so"))
          and L(kq, "t_mf_hai_loi", 0).get("chu") is True)
    check(p + "B mf_tms_loi/dj_loi: phan con lai thanh cong -> co bang, khong dau",
          all(L(kq, t, 0).get("bang") and not L(kq, t, 0).get("chua_co_so") for t in ("t_mf_tms_loi", "t_mf_dj_loi")))
    # C. 401 cung phien
    a, b = L(kq, "t_401_cung", 0), L(kq, "t_401_cung", 1)
    # B111: probe gui token nguoi hoi -> MES 401 = no_permission (truoc B111 khong token = dich vu -> mes_unauthorized)
    check(p + "C 401 cung user: luot 1 co chu phien", a.get("chu") is True and a.get("error") == "no_permission")
    check(p + "C 401 cung user: 'the con DJVN?' ke thua thang 9 va goi DJVN",
          hosts(b) == ["DJVN"] and tu(b) == [T9] and b.get("sid_tra") is True, b.get("goi"))
    b2 = L(kq, "t_401_khac", 1)
    check(p + "C 401 user khac cung sid: KHONG ke thua (phien moi), khong goi DJVN thang 9",
          b2.get("sid_tra") is False and T9 not in tu(b2), (b2.get("sid_tra"), b2.get("goi")))
    # E. loi roi loi
    check(p + "E loi_loi: luot 3 ke thua luot 2 (DJVN thang 8), khong phai luot 1",
          hosts(L(kq, "t_loi_loi", 2)) == ["DJVN"] and tu(L(kq, "t_loi_loi", 2)) == [T8])
    check(p + "E loi_roi_hq: 'hom qua thi sao?' sau luot loi -> TMS hom qua", tu(L(kq, "t_loi_roi_hq", 1)) == [HQ])
    check(p + "E ok_loi_dj: loi o DJVN, 'theo line?' ke thua ngu canh luot loi (DJVN) nhung request TMS -> goi TMS thang 9",
          tu(L(kq, "t_ok_loi_dj", 2)) == [T9])
    # F. luot rong roi ve bieu do / hoi tren bang
    c = L(kq, "t_rong_bd", 2)
    check(p + "F rong_bd: sau luot rong KHONG ve bieu do tren bang thang 9 cu", c.get("http") == 200 and c.get("chart") is False)
    check(p + "F rong_bd: cau tra loi khong bia bang (khong chua ten line cu L0/L1)",
          "L0" not in (c.get("chat_text") or "") and "L1" not in (c.get("chat_text") or ""))
    check(p + "F rong_bang: 'line nao cao nhat?' sau luot rong -> hoi lai MES ky moi (khong doc bang cu)",
          tu(L(kq, "t_rong_bang", 2)) == [NAY.isoformat()] and "L2" not in (L(kq, "t_rong_bang", 2).get("chat_text") or ""))
    # A2. cong hoi lai NHA MAY: ky da hieu o luot 1 khong duoc mat
    for ten in ("t_thieu_nm",):
        l1 = L(kq, ten, 1)
        check(p + "A2 thieu_nm: luot 1 hoi nha may; tra loi 'TMS' phai giu ky thang 9/2026 da hieu",
              hosts(l1) and T9 in tu(l1) or l1.get("ctx", {}).get("last_time_from") == T9,
              (l1.get("goi"), l1.get("ctx"), (l1.get("chat_text") or "")[:60]))
    # D. 4 phien dong thoi
    par = kq.get("par") or {}
    ky_vong = {"par-A": ("TMS", "2026-09-01"), "par-B": ("DJVN", "2026-08-01"),
               "par-C": ("TMS", T2.isoformat()), "par-D": ("DJVN", NAY.isoformat())}
    for sid, (nm, ky) in ky_vong.items():
        c = (par.get("lt1") or {}).get(sid) or {}
        check(p + "D %s luot 1 song song: ngu canh %s %s" % (sid, nm, ky), c.get("factory_code") == nm and c.get("last_time_from") == ky, c)
    doi = {"par-A": "DJVN", "par-B": "TMS", "par-C": "DJVN", "par-D": "TMS"}
    for sid, nm in doi.items():
        c = (par.get("lt2") or {}).get(sid) or {}
        check(p + "D %s luot 2 song song: doi nha may %s, GIU ky luot 1" % (sid, nm),
              c.get("factory_code") == nm and c.get("last_time_from") == ky_vong[sid][1], c)
    check(p + "D song song: session_id tra ve dung phien", par.get("lt2_sid") == ["par-A", "par-B", "par-C", "par-D"])


# ---------------------------------------------------------------- 1. cay hien tai
kq_moi = chay_probe(BACKEND, CHUOI)
check("probe cay hien tai chay duoc", bool(kq_moi))
kiem(kq_moi, "")

# ---------------------------------------------------------------- 2. ban goc 04530792 phai DO o ca 401 cung phien
tmp = tempfile.mkdtemp(prefix="b102bt_goc_")
try:
    g = subprocess.run(["git", "-C", os.path.dirname(BACKEND), "archive", GOC, "Backend"], capture_output=True, timeout=120)
    if g.returncode == 0 and g.stdout:
        with tarfile.open(fileobj=io.BytesIO(g.stdout)) as tf:
            tf.extractall(tmp)
        shutil.copy(PROBE, os.path.join(tmp, "Backend", "tests", "_b102b_tester_probe.py"))
        kq_goc = chay_probe(os.path.join(tmp, "Backend"), ["t_401_cung", "t_mf_hai_loi"])
        b = L(kq_goc, "t_401_cung", 1)
        check("ban goc %s tai hien loi: 401 cung phien -> luot 2 mat phien / ky (khong goi DJVN thang 9)" % GOC,
              not (hosts(b) == ["DJVN"] and tu(b) == [T9]))
        check("ban goc %s tai hien loi: nhieu nha may ca hai loi khong luu ngu canh" % GOC,
              not L(kq_goc, "t_mf_hai_loi", 0).get("ctx", {}).get("factory_code"))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
