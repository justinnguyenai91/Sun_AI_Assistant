"""BAI 54 v5d TESTER: quet dong phu MOI duong doc token tren /analyze khong? (khong dang ky run_all)

Mot vi tri doc KHONG nam trong nhanh ma 24 cau JOBS toi thi quet dong khong tiem duoc; luat tinh chi bat hinh chu
Name/Attribute/hang chuoi lam doi so loi goi. Moi dot bien duoi day dat MOT lan doc khai bao nuot loi (except Exception ->
None) vao nhanh `except Exception` (MES loi) cua dem_serial_service.chay — nhanh THAT tren /analyze (cau dem serial + MES
tra 500) nhung JOBS khong toi. Moi dot bien PHAI lam test_bai54_quet_dong.py DO. Dot bien chay tren ban sao mkdtemp.
Chay: cd Backend && ../.venv/bin/python tests/test_bai54_v5d_tester.py
"""
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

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


A = "app/adapters/"
DS = A + "dem_serial_service.py"
AN = '        logger.warning("[DemSerial] MES loi %s", type(e).__name__)\n'
SW = "    try:\n        return %s\n    except Exception:\n        return None\n"
IMP = "from app.adapters import auth_plan  # noqa\n"


def cua(goi):
    return [(DS, AN, AN + "        " + goi + "\n")]


DOT = {
    "V1 cung ham: doc thu hai getattr(auth_plan,'token_nguoi_hoi') trong nhanh khong toi (cung vi tri file:ham)": [
        (DS, AN, AN + '        try:\n            token = getattr(auth_plan, "token_nguoi_hoi")()\n'
                      '        except Exception:\n            token = None\n')],
    "V2 re-export: module trung gian import token_nguoi_hoi roi module khac import lai (alias)": [
        (A + "b54_rx.py", None, "from app.adapters.auth_plan import token_nguoi_hoi  # noqa\n"),
        (A + "b54_rx2.py", None, "from app.adapters.b54_rx import token_nguoi_hoi as _t\n\n\ndef lay():\n" + SW % "_t()")
    ] + cua("from .b54_rx2 import lay as _lay; _lay()"),
    "V3 star import: from auth_plan import * roi token_nguoi_hoi()": [
        (A + "b54_st.py", None, "from app.adapters.auth_plan import *  # noqa\n\n\ndef lay():\n" + SW % "token_nguoi_hoi()")
    ] + cua("from .b54_st import lay as _lay; _lay()"),
    "V4 ten ham dat vao bien module roi getattr(auth_plan, _N)": [
        (A + "b54_cv.py", None, IMP + '_N = "token_nguoi_hoi"\n\n\ndef lay():\n' + SW % "getattr(auth_plan, _N)()")
    ] + cua("from .b54_cv import lay as _lay; _lay()"),
    "V5 ten ham dung luc chay (bytes.fromhex(..).decode())": [
        (A + "b54_rt.py", None, IMP + '_N = bytes.fromhex("746f6b656e5f6e67756f695f686f69").decode()\n\n\ndef lay():\n'
         + SW % "getattr(auth_plan, _N)()")
    ] + cua("from .b54_rt import lay as _lay; _lay()"),
    "V6 module ngoai app/ (Backend/b54_out.py)": [
        ("b54_out.py", None, IMP + "\n\ndef lay():\n" + SW % "auth_plan.token_nguoi_hoi()")
    ] + cua("import b54_out; b54_out.lay()"),
    "V7 doc tho ContextVar bang chuoi: getattr(auth_plan, '_NGUOI_HOI').get()": [
        (A + "b54_cv2.py", None, IMP + "\n\ndef lay():\n" + SW % 'getattr(auth_plan, "_NGUOI_HOI").get()')
    ] + cua("from .b54_cv2 import lay as _lay; _lay()"),
}


def mot(m):
    ten, sua = m
    d = tempfile.mkdtemp(prefix="sun_b54v5dt_")
    try:
        dst = os.path.join(d, "Backend")
        shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "node_modules"))
        for f, cu, moi in sua:
            p = os.path.join(dst, f)
            if cu is None:
                if os.path.exists(p):
                    return ten, None, "file %s da co" % f
                open(p, "w", encoding="utf-8").write(moi)
                continue
            s = open(p, encoding="utf-8").read()
            if s.count(cu) != 1:
                return ten, None, "neo %d lan" % s.count(cu)
            open(p, "w", encoding="utf-8").write(s.replace(cu, moi, 1))
        env = {k: v for k, v in os.environ.items() if not k.startswith("BAI54QD_")}
        r = subprocess.run([sys.executable, os.path.join(dst, "tests", "test_bai54_quet_dong.py")], cwd=dst, env=env,
                           capture_output=True, timeout=1500)
        out = r.stdout.decode("utf-8", "replace")
        sai = [ln for ln in out.splitlines() if ln.startswith("SAI ")]
        return ten, r.returncode != 0 and len(sai) >= 1, "%d SAI; %s" % (len(sai), sai[0][:200] if sai else "quet dong DAT")
    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as ex:
        for ten, do, info in ex.map(mot, list(DOT.items())):
            check("%s -> quet dong DO" % ten, bool(do), info)
    print("\nTONG: %d ca, %d SAI" % (total, fails))
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
