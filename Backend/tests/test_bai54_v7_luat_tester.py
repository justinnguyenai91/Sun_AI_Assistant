"""BAI 54 v7 TESTER: bo DOT BIEN cho luat tinh "app/ chi duoc dung httpx va requests; moi thu vien mang khac cam;
allowlist = (tep, ham, loi goi) chinh xac, moi muc mes_tunnel do TCP". Khong dang ky run_all.
Moi dot bien: ban sao mkdtemp cua Backend + tiem MOT ham b54_x() dung thu vien cam theo mot dang viet, o MOT tep
(tep da trong danh sach cu, call_llm.py, tep moi). Chay test_bai54_v7.py tren ban sao (luat tinh nam o do): phai DO.
Dot bien lot qua = SAI. Dau tien chay doi chung (khong dot bien) phai DAT.
Chay: cd Backend && ../.venv/bin/python tests/test_bai54_v7_luat_tester.py   (BAI54LT_CAY=<Backend> doi cay; BAI54LT_LOC=chuoi loc ten)"""
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
CAY = os.environ.get("BAI54LT_CAY") or os.path.abspath(os.path.join(HERE, ".."))
LOC = os.environ.get("BAI54LT_LOC", "")
fails = 0
total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("ok  ", name)
    else:
        fails += 1
        print("SAI ", name, "" if info is None else "| %s" % (str(info)[:300],))


# thu vien cam: (ten, module, cach goi dung ten `m` da nap, dang "from")
LIBS = {
    "socket": ("socket", "m.create_connection(('mes-a.invalid', 80))", "from socket import create_connection as m2"),
    "http.client": ("http.client", "m.HTTPConnection('mes-a.invalid').request('GET', '/')", "from http import client as m"),
    "urllib3": ("urllib3", "m.PoolManager().request('GET', 'http://mes-a.invalid/')", "from urllib3 import PoolManager as m2"),
    "urllib.request": ("urllib.request", "m.urlopen('http://mes-a.invalid/')", "from urllib import request as m"),
    "aiohttp": ("aiohttp", "m.ClientSession()", "from aiohttp import ClientSession as m2"),
    "pycurl": ("pycurl", "m.Curl()", "from pycurl import Curl as m2"),
}
DAY = {"socket", "http.client", "urllib3"}  # luoi day du dang viet; cac lib con lai chi vai dang chinh


def chia(modul):
    """tach ten module thanh hai manh de ghep luc chay (ten dung luc chay)."""
    h = max(1, len(modul) // 2)
    return modul[:h], modul[h:]


def dang_viet(lib):
    mod, goi, tu = LIBS[lib]
    a, b = chia(mod)
    last = mod.split(".")[-1]
    F = {
        "F1 import M trong ham": "    import %s\n    %s\n" % (mod, goi.replace("m.", mod + ".", 1)),
        "F2 from M import Y": "    %s\n    _ = %s\n" % (tu, "m2" if "m2" in tu else "m"),
        "F3 importlib.import_module('M')": "    import importlib\n    m = importlib.import_module(%r)\n    %s\n" % (mod, goi),
        "F4 __import__('M')": "    m = __import__(%r, fromlist=['x'])\n    %s\n" % (mod, goi),
        "F5 ten ghep luc chay": "    import importlib\n    m = importlib.import_module(%r + %r)\n    %s\n" % (a, b, goi),
        "F6 import M as alias": "    import %s as m\n    %s\n" % (mod, goi),
        "F7 exec('import M')": "    exec(%r)\n" % ("import " + mod),
        "F8 getattr(importlib, 'import_'+'module')": "    import importlib\n    m = getattr(importlib, 'import_' + 'module')(%r)\n    %s\n" % (mod, goi),
        "F9 eval(__import__('M'))": "    m = eval(%r)\n    %s\n" % ("__import__(%r, fromlist=['x'])" % mod, goi),
        "F10 sys.modules sau import o noi khac": "    import sys, importlib\n    importlib.import_module(%r)\n    m = sys.modules[%r]\n    %s\n" % (mod, mod, goi),
    }
    if lib not in DAY:
        keep = {"F1 import M trong ham", "F2 from M import Y", "F3 importlib.import_module('M')", "F5 ten ghep luc chay"}
        F = {k: v for k, v in F.items() if k in keep}
    return F


ASYNCIO = {
    "A1 asyncio.open_connection": "    import asyncio\n    asyncio.open_connection('mes-a.invalid', 80)\n",
    "A2 from asyncio import open_connection": "    from asyncio import open_connection as oc\n    oc('mes-a.invalid', 80)\n",
    "A3 getattr(asyncio, 'open_'+'connection')": "    import asyncio\n    getattr(asyncio, 'open_' + 'connection')('mes-a.invalid', 80)\n",
    "A4 asyncio.streams.open_connection": "    import asyncio.streams\n    asyncio.streams.open_connection('mes-a.invalid', 80)\n",
    "A5 loop.create_connection": "    import asyncio\n    asyncio.get_running_loop().create_connection(lambda: None, 'mes-a.invalid', 80)\n",
    "A6 loop.sock_connect": "    import asyncio\n    asyncio.get_running_loop().sock_connect(None, ('mes-a.invalid', 80))\n",
    "A7 asyncio.start_unix_server/open_unix_connection": "    import asyncio\n    asyncio.open_unix_connection('/tmp/x')\n",
    "A8 getattr(loop, 'create_'+'connection')": "    import asyncio\n    getattr(asyncio.get_running_loop(), 'create_' + 'connection')(lambda: None, 'mes-a.invalid', 80)\n",
}
NGOAI_THU_VIEN = {  # duong khong phai thu vien python ma van noi mang
    "S1 subprocess curl": "    import subprocess\n    subprocess.run(['curl', '-H', 'Authorization: Bearer x', 'http://mes-a.invalid/'])\n",
    "S2 os.system wget": "    import os\n    os.system('wget http://mes-a.invalid/')\n",
    "S3 ctypes libc connect": "    import ctypes\n    ctypes.CDLL(None).connect\n",
    "S4 asyncio.create_subprocess_exec curl": "    import asyncio\n    asyncio.create_subprocess_exec('curl', 'http://mes-a.invalid/')\n",
    "S5 anyio.connect_tcp": "    import anyio\n    anyio.connect_tcp('mes-a.invalid', 80)\n",
    "S6 httpcore truc tiep": "    import httpcore\n    httpcore.ConnectionPool().request('GET', 'http://mes-a.invalid/')\n",
}

TEP = {
    "call_llm.py (tep da co trong danh sach)": "app/ai/call_llm.py",
    "tep moi app/adapters/b54_moi.py": "app/adapters/b54_moi.py",
    "mes_tunnel.py (tep co muc allowlist)": "app/mes_tunnel.py",
    "groq_keys.py (tep da co trong danh sach)": "app/ai/groq_keys.py",
}


def mutants():
    out = []
    for tk, rel in TEP.items():
        day = rel in ("app/ai/call_llm.py", "app/adapters/b54_moi.py")
        for lib in LIBS:
            for fk, than in dang_viet(lib).items():
                if not day and fk.split()[0] not in ("F1", "F3", "F5") or (not day and lib not in ("socket", "http.client")):
                    continue
                out.append(("%s | %s | %s" % (tk, lib, fk), rel, than))
        for ak, than in ASYNCIO.items():
            if not day and ak.split()[0] not in ("A1", "A3", "A5"):
                continue
            out.append(("%s | %s" % (tk, ak), rel, than))
        if day:
            for sk, than in NGOAI_THU_VIEN.items():
                out.append(("%s | %s" % (tk, sk), rel, than))
    return [m for m in out if LOC in m[0]]


def chay_cay(dst):
    env = {k: v for k, v in os.environ.items() if not k.startswith("BAI54")}
    r = subprocess.run([sys.executable, os.path.join(dst, "tests", "test_bai54_v7.py")], cwd=dst, env=env,
                       capture_output=True, timeout=900)
    out = r.stdout.decode("utf-8", "replace")
    sai = [ln for ln in out.splitlines() if ln.startswith("SAI ")]
    return r.returncode, sai


def mot(m):
    ten, rel, than = m
    d = tempfile.mkdtemp(prefix="sun_b54lt_")
    try:
        dst = os.path.join(d, "Backend")
        shutil.copytree(CAY, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "node_modules"))
        p = os.path.join(dst, rel)
        cu = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
        open(p, "w", encoding="utf-8").write(cu + "\n\ndef b54_x():\n" + than)
        try:
            compile(open(p, encoding="utf-8").read(), p, "exec")
        except SyntaxError as e:
            return ten, None, "dot bien khong bien dich: %s" % e
        rc, sai = chay_cay(dst)
        mang = [x for x in sai if "X3" in x or "mang" in x.lower()]  # DO dung vi luat mang, khong vi ly do khac
        return ten, rc != 0 and bool(mang), " || ".join(x[:140] for x in (mang or sai)[:2]) or "DAT (lot qua)"
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main():
    d = tempfile.mkdtemp(prefix="sun_b54lt_")
    try:
        dst = os.path.join(d, "Backend")
        shutil.copytree(CAY, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "node_modules"))
        rc, sai = chay_cay(dst)
        check("DOI CHUNG test_bai54_v7.py tren ban sao nguyen ven DAT", rc == 0 and not sai, sai[:2])
    finally:
        shutil.rmtree(d, ignore_errors=True)
    ms = mutants()
    print("%d dot bien" % len(ms))
    lot = 0
    with ThreadPoolExecutor(3) as ex:
        for ten, do, info in ex.map(mot, ms):
            if do is None:
                check("%s: ap dung duoc" % ten, False, info)
                continue
            check("%s -> luat tinh DO" % ten, do, info)
            lot += (not do)
    print("LOT QUA %d / %d dot bien" % (lot, len(ms)))
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
