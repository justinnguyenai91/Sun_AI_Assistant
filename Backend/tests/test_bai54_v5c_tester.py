"""BAI 54 v5c TESTER: quet dong co PHU het cac diem doc khai bao trong app/ khong? (khong dang ky run_all)

Quet dong chi tiem vao cac vi tri doc ma 15 cau JOBS cham toi ("diem doc da tiem == diem thay" chi so sanh voi cai THAY).
Test nay lay TAP DIEM DOC TINH bang AST (ham trong app/ goi token_nguoi_hoi / authorization, tru auth_plan) va so voi tap
vi tri ma quet dong in ra o muc "DO PHU". Vi tri co trong ma ma quet dong khong bao gio cham toi = lo: mot nuot loi khai bao
viet o do (getattr / partial / lambda / dict + except Exception) khong bi quet dong bat.
Chay: cd Backend && ../.venv/bin/python tests/test_bai54_v5c_tester.py
"""
import ast
import os
import re
import subprocess
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
fails = 0
total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("ok  ", name)
    else:
        fails += 1
        print("SAI ", name, "" if info is None else "| %s" % (str(info)[:400],))


DOC = {"token_nguoi_hoi", "authorization"}


def diem_doc_tinh():
    out = set()
    app = os.path.join(BACKEND, "app")
    for dp, _, fs in os.walk(app):
        for f in fs:
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, BACKEND).replace(os.sep, "/")
            if not f.endswith(".py") or rel == "app/adapters/auth_plan.py":
                continue
            t = ast.parse(open(p, encoding="utf-8").read())
            for fn in ast.walk(t):
                if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for n in ast.walk(fn):
                        if isinstance(n, ast.Call):
                            ten = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", None)
                            if ten in DOC:
                                out.add("%s:%s" % (rel, fn.name))
    return out


tinh = diem_doc_tinh()
env = {k: v for k, v in os.environ.items() if not k.startswith("BAI54QD_")}
r = subprocess.run([sys.executable, os.path.join(BACKEND, "tests", "test_bai54_quet_dong.py")], cwd=BACKEND, env=env,
                   capture_output=True, timeout=2400)
txt = r.stdout.decode("utf-8", "replace")
quet = set()
for ln in txt.splitlines():
    m = re.match(r"\s+(app/\S+?:\S+)\s+nen\s+\d+\s+tiem\s+(\d+)", ln)
    if m and int(m.group(2)) > 0:
        quet.add(m.group(1))
check("quet dong tren cay that DAT (nen)", r.returncode == 0, txt[-200:])
check("tim thay diem doc tinh trong app/ (>= 5)", len(tinh) >= 5, sorted(tinh))
# diem doc tinh la ham CHA cua loi goi; vi tri quet dong la khung app/ gan nhat -> so sanh theo (file, ham) co the lech khi
# quet dong ghi ham lan can. Neu ten ham khong khop, van tinh la CHUA PHU (bao thua con hon la sot).


def _mien_phu_quet_dong():
    """B111: mien phu KHAI BAO trong test_bai54_quet_dong.MIEN_PHU (moi dong co ly do, khong nam tren /analyze - vd
    /files/mes) -> doc bang AST (khong import test), chi nhan khoa "file:ham" / "file:ham@dong" co ly do khong rong."""
    t = ast.parse(open(os.path.join(BACKEND, "tests", "test_bai54_quet_dong.py"), encoding="utf-8").read())
    for n in t.body:
        if isinstance(n, ast.Assign) and any(getattr(x, "id", None) == "MIEN_PHU" for x in n.targets):
            d = ast.literal_eval(n.value)
            return {k.rsplit("@", 1)[0] for k, v in d.items() if str(v or "").strip()}
    return set()


MIEN = _mien_phu_quet_dong()
chua = sorted(x for x in tinh if x not in quet and x not in MIEN)
print("\nDiem doc tinh:", len(tinh), "| quet dong cham toi:", len(quet), "| CHUA PHU:", len(chua))
for x in chua:
    print("   chua phu:", x)
check("moi ham doc khai bao trong app/ deu duoc quet dong cham toi va tiem (khong ham nao nam ngoai JOBS)", not chua, chua)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
