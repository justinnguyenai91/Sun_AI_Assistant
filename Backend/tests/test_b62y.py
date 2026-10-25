# -*- coding: utf-8 -*-
"""B62y (BAI 45) — MOT luat token nguoi hoi cho moi cua + MOT nguon tro tu Han + canh tu so sanh khong cat cua so.

A. Ma tran dang token x cua (probe tests/_b62y_cua.py, tien trinh con, 0 MES / kho / Groq / DB): 4 execute, dem_serial,
   hoi_sau, truy_vet, tra_kho, supply._dw_checked, context /analyze (pick_user_token), header (_headers), khoa cache —
   cung mot dang token thi MOI cua ra cung mot ket qua: token MES that gui / "hong" (TokenHong) / "none".
   BAI 54 v5 (S2 muc 1): _dw_checked het ngoai le — hong -> TokenHong noi len nhu moi cua (truoc day token_tu_plan
   nuot thanh "khong token" roi lui ve API im lang).
B. Tro tu Han: moi tro tu trong ontology.khung.tro_tu_han duoc ca ba noi chap nhan (ranh tu hieu_cau, "1조는" o
   dau_hieu_ca, "라인은" o time_expressions); duoi khong phai tro tu ("량") bi ca ba tu choi; chuoi ghep ("에서는").
C. NEN (tester5 muc W): "line 2 dưới" + k tu dem + " 80%" — nguyen van 'line 2' bi bo voi moi k (truoc day k >= 16
   vuot cua so _CUA_SO ra [2.0]).
D. Tai hien tren 16eff9e (goc nhanh, git archive): cung mot dang token, cac cua ra ket qua KHAC nhau.
E. Dot bien (ban sao Backend tru tests/docs trong mkdtemp): moi dot bien phai lam bo nay do.
Chay:  python tests/test_b62y.py   (tu thu muc Backend).
"""
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CAY = os.environ.get("B62Y_CAY") or BACKEND
DOT_BIEN_CON = bool(os.environ.get("B62Y_CAY"))
sys.path.insert(0, CAY)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
PY = sys.executable
PROBE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_b62y_cua.py")
GOC = "16eff9e"   # goc nhanh sun/B62y-s3 (sun/job), truoc moi thay doi B62y

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:400])


# ================================================================ A. ma tran token x cua
TA, TB = "TOK-a1B2.c3", "TOK-b9"
DON = {  # mot gia tri o auth.mes_token -> ket qua mong doi (TA / "hong" / "none")
    "tran": (TA, TA), "bearer": ("Bearer " + TA, TA), "bearer_tab": ("bearer\t" + TA, TA),
    "bearer_lap": ("Bearer Bearer " + TA, TA), "khoang_mep": ("  " + TA + " ", TA),
    "u3000": ("\u3000" + TA, TA), "nel": (TA + "\u0085", TA), "u2028": ("\u2028" + TA + "\u2029", TA),
    "zw_bom": ("\u200b" + TA + "\ufeff", TA), "nbsp": ("\u00a0" + TA, TA),
    "rong": ("", "none"), "khoang": ("   ", "none"), "null": (None, "none"), "u3000_tron": ("\u3000", "none"),
    "zw_tron": ("\u200b", "hong"), "bearer_tron": ("Bearer ", "hong"), "khoang_giua": ("TOK A", "hong"),
    "unicode": ("TÀ", "hong"), "nul": (TA + "\x00", "hong"), "surrogate": ("TA\ud800", "hong"),
    "so": (12345, "hong"), "dict": ({}, "hong"), "list": ([TA], "hong"), "khong": (0, "hong"),
    "false": (False, "hong"), "true": (True, "hong"),
}
NHIEU = {  # auth nhieu khoa / auth la -> ket qua
    "bearer_rong_va_token": ({"auth": {"mes_token": "Bearer ", "token": TA}}, TA),
    "so_va_token": ({"auth": {"mes_token": 123, "token": TA}}, TA),
    "rong_va_token": ({"auth": {"mes_token": "", "token": TA}}, TA),
    "hai_token": ({"auth": {"mes_token": TA, "token": TB}}, TA),
    "khoang_va_so": ({"auth": {"mes_token": "   ", "token": 5}}, "hong"),
    "zw_va_rong": ({"auth": {"mes_token": "\u200b", "token": ""}}, "hong"),
    "chi_token_u3000": ({"auth": {"token": "\u3000" + TA}}, TA),
    # B62y SUA (S1 08:57): vi du cua tester fb63103 — mes_token chi U+3000 (rong) thi xet token
    "u3000_tron_va_token": ({"auth": {"mes_token": "\u3000", "token": TB}}, TB),
    "bearer_rong_va_tb": ({"auth": {"mes_token": "Bearer ", "token": TB}}, TB),
    "auth_chuoi": ({"auth_tho": "Bearer " + TA}, "none"),
    "auth_list": ({"auth_tho": [TA]}, "none"),
    "khong_auth": ({"khong_auth": 1}, "none"),
}
KY = {k: v[1] for k, v in DON.items()}
KY.update({k: v[1] for k, v in NHIEU.items()})
CUA_PLAN = ("mes_api._execute_api", "views.execute", "oee.execute", "wh.execute", "supply.execute", "supply._dw_checked", "hoi_sau",
            "truy_vet", "tra_kho", "dem_serial")


def _vao():
    d = {k: {"auth": {"mes_token": v[0]}, "mot_gia_tri": True} for k, v in DON.items()}
    d.update({k: v[0] for k, v in NHIEU.items()})
    return d


def probe(cay):
    try:
        r = subprocess.run([PY, PROBE, cay], cwd=cay, input=json.dumps(_vao()), capture_output=True, text=True,
                           timeout=600, encoding="utf-8", errors="surrogatepass")
    except subprocess.TimeoutExpired:
        return None, "timeout"
    for ln in r.stdout.splitlines():
        if ln.startswith("KQ="):
            return json.loads(ln[3:]), None
    return None, (r.returncode, r.stdout[-300:], r.stderr[-600:])


def mong(ten, cua):
    k = KY[ten]
    # BAI 54 v5: bo ngoai le "_dw_checked hong -> none" (S2 muc 1: token hong phai noi len o moi cua)
    # B111 (doi ky vong, chu SP 25/10): khong token -> moi cua goi MES nem CanDangNhapMes ("can_dang_nhap", truoc:
    # "none" = token dich vu); rieng pick_user_token (ham thuan doc context, khong goi MES) van tra None ("none").
    if k == "none" and cua != "pick_user_token":
        return "can_dang_nhap"
    return "tok:" + k if k not in ("hong", "none") else k


def khoa_mong(ten):
    k = KY[ten]
    return hashlib.sha256(k.encode()).hexdigest()[:12] if k not in ("hong", "none") else "-"


kq, loi = probe(CAY)
check("A probe chay duoc", kq is not None, loi)
if kq:
    for ten in KY:
        for cua in CUA_PLAN:
            got = (kq["plan"].get(ten) or {}).get(cua)
            check("A %s / %s" % (ten, cua), got == mong(ten, cua), got)
    for ten in DON:
        for cua in ("pick_user_token", "oee._headers"):
            got = (kq["gia_tri"].get(ten) or {}).get(cua)
            check("A %s / %s" % (ten, cua), got == mong(ten, cua), got)
        check("A %s / khoa_token" % ten, kq["khoa"].get(ten) == khoa_mong(ten), kq["khoa"].get(ten))

# ================================================================ B. tro tu Han: mot nguon, ba noi
import logging  # noqa: E402

logging.disable(logging.CRITICAL)
from app.planner import dau_hieu_ca as dhc  # noqa: E402
from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402
from app.planner.domain_registry import get_registry  # noqa: E402

TRO = [str(x) for x in (((get_registry()._doc.get("khung") or {}).get("tro_tu_han")) or [])]
check("B ontology co tro_tu_han", len(TRO) >= 20, TRO)


def ba_noi(duoi):
    return (bool(hc._cac_khop_ranh_tu("어제", "어제" + duoi)), dhc._ko_so_chu("1조" + duoi),
            te._bo_tro_ko("라인" + duoi) == "라인")


for p in TRO + ["에서는", "까지도", "부터는"]:
    check("B tro tu %r: ca ba noi nhan" % p, ba_noi(p) == (True, True, True), ba_noi(p))
for p in ("량", "님", "장"):
    check("B duoi %r khong la tro tu: ca ba noi tu choi" % p, ba_noi(p) == (False, False, False), ba_noi(p))
check("B 1조별 van la to ca (hau to, khong phai tro tu)", dhc._ko_so_chu("1조별") is True)
check("B 1조별로 (hau to + tro tu)", dhc._ko_so_chu("1조별로") is True)
check("B 1조 원 = tien, khong phai to ca", dhc._ko_so_chu("1조 원") is False)
check("B tu khong Hangul giu nguyen", te._bo_tro_ko("line2") == "line2")


# ================================================================ C. NEN: tu so sanh cach so boi chuoi tu dem dai
def ng(cau, nv, lenh=None):
    r = hc.kiem_khung({"kind": "data", "tool": "oee", "args": {}, "khung": {
        "loai_cau": "lenh_nguong", "lenh_nguong": {"che_do": "ra_lenh", "nguyen_van": lenh or cau,
                                                  "nguong": [{"nguyen_van": nv, "gia_tri": 999}]}}}, cau, {}) or {}
    return [x.get("gia_tri") for x in (r.get("lenh_nguong") or {}).get("nguong") or []]


for k in (1, 14, 16, 40):
    cau = "line 2 dưới" + " mức" * k + " 80%"
    check("C %d tu dem: nv 'line 2' bi bo" % k, ng(cau, "line 2", "line 2") == [], ng(cau, "line 2", "line 2"))
    nv = "dưới" + " mức" * k + " 80%"
    check("C %d tu dem: nv '%s...' giu 80" % (k, nv[:12]), ng(cau, nv) == [80.0], ng(cau, nv))

# ================================================================ D. tai hien tren goc
if not DOT_BIEN_CON:
    tmp = tempfile.mkdtemp(prefix="sun_b62y_goc_")
    try:
        ar = subprocess.run("git archive %s Backend | tar -x -C %s" % (GOC, tmp), shell=True, cwd=os.path.dirname(BACKEND),
                            capture_output=True, text=True)
        cay_goc = os.path.join(tmp, "Backend")
        check("D git archive %s" % GOC, ar.returncode == 0 and os.path.isdir(cay_goc), ar.stderr[-300:])
        kg, lg = probe(cay_goc)
        check("D probe chay tren goc", kg is not None, lg)
        if kg:
            lech = {}
            for ten in DON:
                o = dict(kg["plan"][ten])
                o.pop("supply._dw_checked")
                o.update(kg["gia_tri"][ten])
                if len(set(o.values())) > 1:
                    lech[ten] = o
            print("GHI CHU  D goc %s: %d dang token lech giua cac cua: %s" % (GOC, len(lech), sorted(lech)))
            check("D goc: u3000 — execute nhan, header tu choi", "u3000" in lech, lech.get("u3000"))
            # Quan sat 03:2x 22/10: cung "\u200b" — dem_serial TokenHong, 3 cua kho coi la khong gui (khong_token),
            # 4 execute dua nguyen "\u200b" vao _REQ_TOKEN (khong sach duoc, toi header moi nem)
            zw = kg["plan"]["zw_tron"]
            check("D goc: token hong — dem_serial hong, cua kho none, execute giu gia tri khong sach",
                  zw["dem_serial"] == "hong" and all(zw[c] == "none" for c in ("hoi_sau", "truy_vet", "tra_kho"))
                  and all(zw[c].startswith("loi:token_khong_sach") for c in CUA_PLAN if c.endswith(".execute")), zw)
            check("D goc lech it nhat 3 dang", len(lech) >= 3, sorted(lech))
            # B62y SUA: cua san luong / loi (_execute_api) tren goc tu doc `mes_token or token` -> 0 / False / [] / {}
            # xuong token dich vu ("none") thay vi TokenHong; "\u3000" + TB bo TB
            # ("list" = [TA] khac rong -> goc da TokenHong; ca [] cua tester trung "{}" o day: falsy -> dich vu)
            ea = {t: kg["plan"][t]["mes_api._execute_api"] for t in ("khong", "false", "dict", "u3000_tron_va_token")}
            check("D goc: _execute_api 0/False/{} xuong token dich vu, U+3000 + TB bo TB",
                  all(ea[t] == "none" for t in ("khong", "false", "dict"))
                  and ea["u3000_tron_va_token"] != "tok:" + TB, ea)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

# ================================================================ E. dot bien
if not DOT_BIEN_CON:
    AP, MT = "app/adapters/auth_plan.py", "app/adapters/mes_token.py"
    # BAI 54 v4: token_va_hong(plan) / token_nguoi_hoi(plan) / _KHOA da bo — khai bao la nguon duy nhat, header MES
    # dung o MOT ham auth_plan.authorization. Neo doi sang code moi; y nghia moi dot bien giu nguyen ("cua tu luat
    # rieng" = cua tu dung header / tu doc auth cua plan; "nuot token hong" = token_tu_plan nuot hong thanh None).
    HDR_MOI = "auth_plan.authorization(self._token, token)"
    HDR_RIENG = "mes_token.bearer(token, self._token)"
    EA_MOI = "auth_plan.authorization(self.bearer)"
    EA_CU = ('mes_token.bearer(((execution_plan.get("auth") or {}).get("mes_token") or '
             '(execution_plan.get("auth") or {}).get("token")) if isinstance(execution_plan.get("auth"), dict) '
             'else None, self.bearer)')
    VIEWS_MOI = "        auth_plan.token_nguoi_hoi()\n        f = plan.get(\"filters\") or {}\n"
    VIEWS_CU = ('        auth_plan._NGUOI_HOI.set(auth_plan._Khai((plan.get("auth") or {}).get("mes_token") '
                'if isinstance(plan.get("auth"), dict) else None, False, "yeu_cau"))\n'
                '        f = plan.get("filters") or {}\n')
    DOT_BIEN = {
        # BAI 54 v5: token_tu_plan da xoa -> dot bien "nuot hong" viet bang auth_plan.token_va_hong()[0] (cung hanh vi)
        "_execute_api tu luat rieng": ("app/adapters/mes_api_adapter.py", EA_MOI, EA_CU),
        "_execute_api nuot token hong": ("app/adapters/mes_api_adapter.py", EA_MOI,
                                         "mes_token.bearer(auth_plan.token_va_hong()[0], self.bearer)"),
        "views tu luat rieng": ("app/adapters/views_service.py", VIEWS_MOI, VIEWS_CU),
        "oee tu luat rieng": ("app/adapters/oee_service.py", HDR_MOI, HDR_RIENG),
        "wh tu luat rieng": ("app/adapters/wh_service.py", HDR_MOI, HDR_RIENG),
        "supply tu luat rieng": ("app/adapters/supply_service.py", HDR_MOI, HDR_RIENG),
        "hoi_sau nuot token hong": ("app/adapters/hoi_sau_service.py", "    token = auth_plan.token_nguoi_hoi()",
                                    "    token = auth_plan.token_va_hong()[0]"),
        "truy_vet nuot token hong": ("app/adapters/truy_vet_service.py", "    token = auth_plan.token_nguoi_hoi()",
                                     "    token = auth_plan.token_va_hong()[0]"),
        "tra_kho nuot token hong": ("app/adapters/tra_kho_service.py", "    token = auth_plan.token_nguoi_hoi()",
                                    "    token = auth_plan.token_va_hong()[0]"),
        "dem_serial nuot token hong": ("app/adapters/dem_serial_service.py",
                                       "    token = auth_plan.token_nguoi_hoi()",
                                       "    token = auth_plan.token_va_hong()[0]"),
        "_dw_checked doc auth tho": ("app/adapters/supply_service.py",
                                     '        token = auth_plan.token_nguoi_hoi() or ""',
                                     '        token = ((plan.get("auth") or {}).get("mes_token") or "") '
                                     'if isinstance(plan.get("auth"), dict) else ""'),
        "_EDGE cu": (MT, r'_EDGE = "".join(chr(i) for i in range(0x3001) if chr(i).isspace()) + "\u200b\u200c\u200d\u2060\ufeff"',
                     r'_EDGE = " \t\r\n\v\f\u00a0\u200b\u200c\u200d\u2060\ufeff"'),
        "dao thu tu khoa auth": (MT, 'USER_TOKEN_KEYS = ("mesToken", "mes_token", "externalApiToken"',
                                 'USER_TOKEN_KEYS = ("mesToken", "externalApiToken", "mes_token"'),
        "khoa cache strip rieng": (AP, "        s = mes_token.clean(token)",
                                   "        s = token.strip() if isinstance(token, str) else None"),
        "context chi doc mesToken": (MT, "    return chon_token([ctx.get(k) for k in USER_TOKEN_KEYS])",
                                     '    v = ctx.get("mesToken")\n    return clean(v) if isinstance(v, str) else None'),
        "dau_hieu_ca danh sach rieng": ("app/planner/dau_hieu_ca.py", '    return r"(?:별)?" + tro_tu_han_nhom()',
                                        '    return r"(?:별)?(?:에서|에|의|는|은|가|이|만|로|와|과|랑|도|부터|까지)*"'),
        "time_expressions danh sach rieng": ("app/planner/time_expressions.py", "    g = tro_tu_han_nhom()",
                                             '    g = r"(?:은|는|이|가|을|를|의|도|만|요|에서|에)"'),
        "nhom tro tu cat ngan": ("app/planner/hieu_cau.py",
                                 '    return _tro_tu_han(tuple(_chuoi_list(_khung_ontology().get("tro_tu_han"))))',
                                 '    return _tro_tu_han(("은", "는", "이", "가"))'),
        "canh so sanh lai cat cua so": ("app/planner/hieu_cau.py", "    j = _lui_tu_dem(n, m.start(), dem)\n",
                                        "    j = max(_lui_tu_dem(n, m.start(), dem), m.start() - _CUA_SO)\n"),
    }
    for ten, (f, a, b) in DOT_BIEN.items():
        d = tempfile.mkdtemp(prefix="sun_b62y_db_")
        try:
            shutil.copytree(BACKEND, d, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("tests", "docs", "__pycache__", ".env*"))
            p = os.path.join(d, f)
            src = open(p, encoding="utf-8").read()
            if src.count(a) != 1:
                check("E dot bien %s: chuoi goc co dung 1 lan" % ten, False, src.count(a))
                continue
            open(p, "w", encoding="utf-8").write(src.replace(a, b))
            r = subprocess.run([PY, os.path.abspath(__file__)], cwd=d, env=dict(os.environ, B62Y_CAY=d),
                               capture_output=True, text=True, timeout=900)
            check("E dot bien %s -> test do" % ten, r.returncode != 0 and "SAI " in r.stdout,
                  (r.returncode, r.stdout[-300:], r.stderr[-300:]))
        finally:
            shutil.rmtree(d, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
