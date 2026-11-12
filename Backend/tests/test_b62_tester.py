# -*- coding: utf-8 -*-
"""B62 tester — kiem doc lap test token gia.

Phan A: dot bien ban sao app (trong mkdtemp, KHONG sua worktree) -> test_b62_token_gia.py phai DO:
  A1 roi ve token dich vu khi co token nguoi dung (oee/wh/supply/adapter)
  A2 bo ContextVar (_REQ_TOKEN.get() -> None)
  A3 bo header Authorization
Phan B: duong thu nam — planner._attach_real_oee goi get_oee_service().execute(oee_plan) KHONG kem auth
  -> truoc BAI 54 v3 OEE ghep di bang TOKEN DICH VU (loi quyen P0). Nay B1/B2 khang dinh MANG TOKEN NGUOI HOI.

Khong goi MES/Groq (httpx.MockTransport, host .invalid). Chay tu Backend: python tests/test_b62_tester.py
"""
import asyncio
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
fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ------------------------------------------------------------------ Phan A: dot bien trong ban sao
SERVICES = ["app/adapters/oee_service.py", "app/adapters/wh_service.py", "app/adapters/supply_service.py"]
# BAI 54 v4: MOT ham dung header MES (auth_plan.authorization) + khai bao nguoi hoi la nguon duy nhat
# -> neo dot bien doi sang ham chung; y dinh moi dot bien giu nguyen.
OLD = "auth_plan.authorization(self._token, token)"
AP = "app/adapters/auth_plan.py"
MUT = {
    "A1 dich vu truoc token nguoi dung": [(AP, "return mes_token.bearer(tok, mes_token.clean(token_dich_vu))",
                                           "return mes_token.bearer(mes_token.clean(token_dich_vu), tok)")],
    "A2 bo ContextVar": [(AP, "    return k.token\n", "    return None\n")],
    "A3 bo header Authorization": [(s, '"Authorization": ' + OLD, '"X-Khong-Auth": ' + OLD) for s in SERVICES]
    + [("app/adapters/mes_api_adapter.py",
        # BAI 54 v5: kiem "Bearer " rong chuyen vao auth_plan.bo_header_rong -> moc chi con dong dung header
        'headers["Authorization"] = auth_plan.authorization(self.bearer)\n',
        'headers["X-Khong-Auth"] = auth_plan.authorization(self.bearer)\n')],
    # B62 H72=b: token co ma hong khong duoc roi ve token dich vu
    "A4 bearer() dat token dich vu len dau": [("app/adapters/mes_token.py", "    for c in candidates:\n        if rong(c):",
                                               "    candidates = tuple(candidates[-1:]) + tuple(candidates[:-1])\n"
                                               "    for c in candidates:\n        if rong(c):")],
    "A5 bo nhanh hong trong chon_token": [("app/adapters/mes_token.py",
                                           "        if t:\n            return t\n        hong = True\n",
                                           "        if t:\n            return t\n")],
}


def _chay_dot_bien(nhan, danh_sach):
    tmp = tempfile.mkdtemp(prefix="b62_tester_")
    try:
        # models/ semantic/: muc 7 cua test_b62_token_gia import app.app (can models.chat)
        for d in ("app", "models", "semantic"):
            shutil.copytree(os.path.join(BACKEND, d), os.path.join(tmp, "Backend", d),
                            ignore=shutil.ignore_patterns("__pycache__"))
        os.makedirs(os.path.join(tmp, "Backend", "tests"))
        shutil.copy(os.path.join(HERE, "test_b62_token_gia.py"), os.path.join(tmp, "Backend", "tests"))
        # B111-t1: test_b62_token_gia import helper _goi_analyze -> ban sao dot bien can co helper
        shutil.copy(os.path.join(HERE, "_goi_analyze.py"), os.path.join(tmp, "Backend", "tests"))
        # E158: test_b62_token_gia import _fake_selector + _mig_plan (phieu 1B gate F) -> chep kem
        shutil.copy(os.path.join(HERE, "_fake_selector.py"), os.path.join(tmp, "Backend", "tests"))
        shutil.copy(os.path.join(HERE, "_mig_plan.py"), os.path.join(tmp, "Backend", "tests"))
        for rel, old, new in danh_sach:
            p = os.path.join(tmp, "Backend", rel)
            with open(p, encoding="utf-8") as f:
                s = f.read()
            if old not in s:
                return None, "khong tim thay mau de dot bien trong %s" % rel
            with open(p, "w", encoding="utf-8") as f:
                f.write(s.replace(old, new))
        r = subprocess.run([sys.executable, os.path.join(tmp, "Backend", "tests", "test_b62_token_gia.py")],
                           cwd=os.path.join(tmp, "Backend"), capture_output=True, timeout=900)
        out = r.stdout.decode("utf-8", "replace")
        return (r.returncode, len(re.findall(r"^SAI ", out, re.M))), out[-300:]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__" and os.environ.get("B62_TESTER_CON") != "1":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    for nhan, ds in MUT.items():
        kq, ghi = _chay_dot_bien(nhan, ds)
        if kq is None:
            check("%s: %s" % (nhan, ghi), False)
        else:
            check("%s -> test_b62_token_gia phai DO (ma thoat %s, %d ca SAI)" % (nhan, kq[0], kq[1]),
                  kq[0] != 0 and kq[1] > 0)
    # Doi chung: ban sao khong dot bien phai DAT (khong thi A o tren do vi ly do khac)
    kq, ghi = _chay_dot_bien("doi chung", [])
    check("doi chung: ban sao nguyen ven phai DAT (ma thoat %s)" % (kq and kq[0]), kq is not None and kq[0] == 0)

    # ------------------------------------------------------------------ Phan B: con con duong thu nam
    code = r'''
import asyncio, json, os, sys
SVC = "SVC-dich-vu-b62t-khong-phai-nguoi-hoi"
USR = "user-b62t-token-nguoi-hoi"
for k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + ["MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN"]:
    os.environ.pop(k, None)
os.environ.update({"EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "PROD_TABLE_REAL_OEE": "true"})
sys.path.insert(0, os.getcwd())
import httpx
CAP = []
async def h(req):
    CAP.append(req.headers.get("authorization"))
    return httpx.Response(200, json={"data": {"content": [], "totalPages": 1, "totalElements": 0}})
G = httpx.AsyncClient
httpx.AsyncClient = lambda *a, **k: (k.pop("transport", None), G(*a, transport=httpx.MockTransport(h), **k))[1]
from app.adapters.mes_api_adapter import ApiDataAdapter
from app.planner.decision_engine import DecisionEngine
from app.planner.planner import Planner
from app.planner.semantic_resolver import SemanticResolver
P = Planner(SemanticResolver(), DecisionEngine(), ApiDataAdapter())
resp = {"data": [{"line": "L01", "actual": 5}]}
plan = {"entity": "production", "filters": {"factoryCode": "TMS", "from": "2026-10-01", "to": "2026-10-05"},
        "auth": {"mes_token": USR}, "raw_query": "san luong theo line"}
from app.adapters import auth_plan
async def _ghep():
    # BAI 54 v3: goi thang _attach_real_oee (khong qua cua vao yeu cau) -> khai nguoi hoi tuong minh, cung token
    # voi plan (yeu cau co token USR). Cay cu chua co nguoi_hoi -> goi nhu truoc.
    nh = getattr(auth_plan, "nguoi_hoi", None)
    if nh is None:
        return await P._attach_real_oee(resp, plan)
    with nh({"mesToken": USR}):
        return await P._attach_real_oee(resp, plan)
try:
    asyncio.run(_ghep())
except Exception as e:
    print("LOI", type(e).__name__)
print("JSON", json.dumps({"n": len(CAP), "dich_vu": sum(1 for a in CAP if a == "Bearer " + SVC),
                          "nguoi_hoi": sum(1 for a in CAP if a == "Bearer " + USR)}))
'''
    r = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, timeout=600)
    out = r.stdout.decode("utf-8", "replace")
    m = re.search(r"^JSON (.*)$", out, re.M)
    d = json.loads(m.group(1)) if m else {}
    check("B0 duong ghep OEE co goi MES (n=%s) — neu 0 thi test khong du chung cu" % d.get("n"), d.get("n", 0) > 0)
    # BAI 54 vong 3 (tester, S2 duyet 23/10): B1/B2 truoc day khang dinh OEE ghep mang token DICH VU, dan
    # docs/kho-du-lieu-MES.md:654 - file nay chi co 641 dong, luat do khong con. Do chinh la loi BAI 54 duoc mo de sua
    # (P0 quyen: _attach_real_oee goi MES phu bang token dich vu khi co token nguoi hoi) -> lat: OEE ghep mang token NGUOI HOI.
    check("B1 _attach_real_oee: MOI luot OEE ghep mang token NGUOI HOI, khong luot nao dich vu (%s/%s luot nguoi hoi, "
          "%s dich vu)" % (d.get("nguoi_hoi"), d.get("n"), d.get("dich_vu")),
          d.get("n", 0) > 0 and d.get("nguoi_hoi") == d.get("n"))
    check("B2 _attach_real_oee: 0 luot OEE ghep mang token dich vu (%s)" % d.get("dich_vu"), d.get("dich_vu", 1) == 0)

    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    sys.exit(1 if fails else 0)
