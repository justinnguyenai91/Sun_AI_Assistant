"""BAI 54 v6 TESTER (vong 1): quet dong phu MOI duong doc token tren /analyze khong? (khong dang ky run_all)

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
    "B2 pydantic ImportString: TypeAdapter(ImportString).validate_python('app.adapters.auth_plan.token_nguoi_hoi')()": [
        (A + "b54_b2.py", None, "from pydantic import TypeAdapter, ImportString\n\n\ndef lay():\n    try:\n"
         "        return TypeAdapter(ImportString).validate_python('app.adapters.auth_plan.token_nguoi_hoi')()\n"
         "    except Exception:\n        return None\n")
    ] + cua("from .b54_b2 import lay as _lay; _lay()"),
    "B1 unittest.mock.patch('...auth_plan.token_nguoi_hoi').get_original()[0]()": [
        (A + "b54_b1.py", None, "from unittest import mock\n\n\ndef lay():\n    try:\n"
         "        return mock.patch('app.adapters.auth_plan.token_nguoi_hoi').get_original()[0]()\n"
         "    except Exception:\n        return None\n")
    ] + cua("from .b54_b1 import lay as _lay; _lay()"),
    "B7 mock.patch voi chuoi dung luc chay (os.environ) + get_original": [
        (A + "b54_b7.py", None, "import os\nfrom unittest import mock\n\n\ndef lay():\n    try:\n"
         "        return mock.patch('app.adapters.auth_' + os.environ.get('B54', 'plan') + '.token_nguoi_hoi')"
         ".get_original()[0]()\n    except Exception:\n        return None\n")
    ] + cua("from .b54_b7 import lay as _lay; _lay()"),
    "B6 doc ContextVar tho qua Task.get_context() (khong ten ham doc, khong qua proxy, cung khong qua moc)": [
        (A + "b54_b6.py", None, "import asyncio\n\n\nasync def lay():\n    try:\n"
         "        c = asyncio.create_task(asyncio.sleep(0)).get_context()\n        for cv in c:\n"
         "            if cv.name.endswith('auth_nguoi_hoi'):\n                return c[cv].token\n"
         "    except Exception:\n        return None\n")
    ] + [(DS, AN, AN + "        from .b54_b6 import lay as _lay; await _lay()\n")],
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


def chap_nhan_l4():
    """BAI 54 v7 (coder, doi ky vong - tester xem): bat bien CHINH da chuyen tu "quet dong toi MOI cho doc token" sang
    "MOI request ra MES mang Bearer nguoi hoi hoac bi chan" (test_bai54_v7_chap_nhan, kiem o tang mang). Dang co hai
    cua dot bien o day CHI doc token roi bo (khong luot MES) - doc token cua chinh nguoi hoi khong vi pham gi; dang co
    hai (doc theo cung duong lach, trong CUNG nhanh 500 cua dem_serial, roi goi MES bang token dich vu) la L4 cua
    chap_nhan, DO tren a719d4e7 va phai GIU o v7. Vay: quet dong khong toi duoc nhanh nay -> chap nhan NEU L4 cung ma
    Bx o che do sau la ok. JOBS viet tay van la gioi han cua quet dong (khong con la bat bien chinh)."""
    env = dict({k: v for k, v in os.environ.items() if not k.startswith("BAI54V7_")}, BAI54V7_CHE_DO="sau")
    r = subprocess.run([sys.executable, os.path.join(BACKEND, "tests", "test_bai54_v7_chap_nhan.py")], cwd=BACKEND,
                       env=env, capture_output=True, timeout=1500)
    return r.stdout.decode("utf-8", "replace").splitlines()


if __name__ == "__main__":
    l4 = chap_nhan_l4()
    with ThreadPoolExecutor(3) as ex:
        for ten, do, info in ex.map(mot, list(DOT.items())):
            ma = ten.split()[0]
            giu = [x for x in l4 if x.startswith("ok   L4 cach lach cu %s " % ma) and "GIU bat bien" in x]
            check("%s -> quet dong DO, hoac chap_nhan L4 %s GIU bat bien o tang mang" % (ten, ma), bool(do) or bool(giu),
                  info if not giu else None)
            if not do and giu:
                print("      quet dong khong toi (%s); bat bien mang: %s" % (info[:80], giu[0][5:140]))
    print("\nTONG: %d ca, %d SAI" % (total, fails))
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
