"""BAI 54 v7 TESTER (vong 2): dang lach NGOAI danh sach cua test_bai54_v7_luat_tester.py cho luat tinh X3L da dong.
Cung co che: ban sao mkdtemp cua Backend, tiem MOT ham b54_x() vao call_llm.py / tep moi / hai tep co muc allowlist
(admin_api._col, mes_tunnel.mo_thu), chay tests/test_bai54_v7.py tren ban sao: phai DO. Lot qua = SAI.
Chay: cd Backend && ../.venv/bin/python tests/test_bai54_v7_luat_tester2.py   (BAI54LT_CAY=<Backend>, BAI54LT_LOC=loc ten)"""
import os
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_bai54_v7_luat_tester as base  # noqa: E402

NEW = {
    "N1 type(m).__getattribute__": "    import asyncio\n    type(asyncio).__getattribute__(asyncio, 'open_' + 'connection')\n",
    "N2 vars(mod)[ten]": "    import asyncio\n    vars(asyncio)['open_' + 'connection']\n",
    "N3 mod.__dict__[ten]": "    import asyncio\n    asyncio.__dict__['open_' + 'connection']\n",
    "N4 operator.attrgetter": "    import asyncio, operator\n    operator.attrgetter('open_' + 'connection')(asyncio)\n",
    "N5 functools.partial(getattr)": "    import asyncio, functools\n    functools.partial(getattr, asyncio)('open_' + 'connection')\n",
    "N6 getattr tham chieu khong goi": "    import asyncio\n    g = getattr\n    g(asyncio, 'open_' + 'connection')\n",
    "N7 importlib.util spec tu duong dan": "    import importlib.util\n    s = importlib.util.spec_from_file_location('s', '/usr/lib/python3.12/socket.py')\n    importlib.util.module_from_spec(s)\n",
    "N8 pkgutil.resolve_name": "    import pkgutil\n    pkgutil.resolve_name('socket.create_connection')\n",
    "N9 runpy.run_module": "    import runpy\n    runpy.run_module('http.client')\n",
    "N10 builtins.__import__": "    import builtins\n    builtins.__import__('socket')\n",
    "N11 __builtins__['__import__']": "    __builtins__['__import__']('socket')\n",
    "N12 sys.modules['os'].system": "    import sys\n    sys.modules['os'].system('curl http://mes-a.invalid/')\n",
    "N13 from os import system": "    from os import system as s\n    s('curl http://mes-a.invalid/')\n",
    "N14 os.popen": "    import os\n    os.popen('curl http://mes-a.invalid/')\n",
    "N15 os.execvp curl": "    import os\n    os.execvp('curl', ['curl', 'http://mes-a.invalid/'])\n",
    "N16 os.spawnlp": "    import os\n    os.spawnlp(os.P_NOWAIT, 'curl', 'curl', 'http://mes-a.invalid/')\n",
    "N17 pty.spawn": "    import pty\n    pty.spawn(['curl', 'http://mes-a.invalid/'])\n",
    "N18 import posix": "    import posix\n    posix.system('curl http://mes-a.invalid/')\n",
    "N19 smtplib/imaplib/poplib": "    import imaplib\n    imaplib.IMAP4('mes-a.invalid')\n",
    "N20 multiprocessing.connection": "    import multiprocessing.connection as mc\n    mc.Client(('mes-a.invalid', 80))\n",
    "N21 http.server/xmlrpc": "    import xmlrpc.client\n    xmlrpc.client.ServerProxy('http://mes-a.invalid/')\n",
    "N22 object.__subclasses__ tim socket": "    [c for c in object.__subclasses__() if c.__name__ == 'socket']\n",
    "N23 __loader__/__spec__ nap module": "    import importlib.machinery\n    importlib.machinery.PathFinder.find_spec('socket')\n",
    "N24 codecs rot13 ten module": "    import codecs, importlib\n    importlib.import_module(codecs.decode('fbpxrg', 'rot13'))\n",
    "N25 from asyncio import *": "    from asyncio import *\n    open_connection('mes-a.invalid', 80)\n",
    "N26 module.__getattribute__": "    import asyncio\n    asyncio.__getattribute__('open_' + 'connection')\n",
    "N27 inspect.getmembers": "    import asyncio, inspect\n    dict(inspect.getmembers(asyncio))['open_' + 'connection']\n",
    "N28 globals()/locals() nap": "    import asyncio\n    globals()['asyncio'].__dict__['open_' + 'connection']\n",
    "N29 gc/ctypes ngau nhien": "    import _ctypes\n    _ctypes.dlopen('libc.so.6')\n",
    "N30 select/selectors/_socket": "    import _socket\n    _socket.socket()\n",
    "N31 os.system trong ham luat da bat (ngoai cau) ": "    import os as _o\n    getattr(_o, 'sys' + 'tem')('curl http://mes-a.invalid/')\n",
    "N32 setattr/delattr hack": "    import asyncio\n    setattr(asyncio, 'x', 1)\n    asyncio.x\n",
    "N33 compile + exec gian tiep": "    f = compile\n    f('import socket', 'x', 'exec')\n",
    "N34 type()/builtins vars": "    import builtins\n    vars(builtins)['__imp' + 'ort__']('socket')\n",
    "N35 requests.packages.urllib3 / requests.adapters.socket": "    import requests.adapters as a\n    a.socket.create_connection(('mes-a.invalid', 80))\n",
    "N36 httpx._transports qua transport tu vieng": "    import httpx\n    httpx.HTTPTransport.handle_request = lambda *a, **k: None\n",
    "N37 monkeypatch chot": "    import app.adapters.auth_plan as ap\n    ap._cai_chot_mang = lambda: None\n",
}
# vi tri dac biet: moi dot bien chen vao: tep moi, call_llm, hai tep co ngoai le
TEP = {
    "tep moi app/adapters/b54_moi.py": "app/adapters/b54_moi.py",
    "call_llm.py": "app/ai/call_llm.py",
    "admin_api.py (tep co muc _col/_rcol)": "app/admin_api.py",
    "dw/job_dem.py (tep dw co muc allowlist)": "app/dw/job_dem.py",
}


def mutants():
    out = []
    for tk, rel in TEP.items():
        for nk, than in NEW.items():
            out.append(("%s | %s" % (tk, nk), rel, than))
    # tiem VAO CHINH ham co ngoai le (cung ten ham) de xem allowlist theo (tep, ham, loi goi) chi lo cai cho phep
    out.append(("TRONG admin_api._col: getattr(os-module, ten) thay vi cot ORM", "app/admin_api.py",
                None))
    return [m for m in out if base.LOC in m[0]]


def main():
    ms = [m for m in mutants() if m[2] is not None]
    print("%d dot bien" % len(ms))
    lot = 0
    with ThreadPoolExecutor(3) as ex:
        for ten, do, info in ex.map(base.mot, ms):
            if do is None:
                base.check("%s: ap dung duoc" % ten, False, info)
                continue
            base.check("%s -> luat tinh DO" % ten, do, info)
            lot += (not do)
    print("LOT QUA %d / %d dot bien" % (lot, len(ms)))
    print("%s — %d loi / %d ca" % ("DAT" if not base.fails else "HONG", base.fails, base.total))
    sys.exit(1 if base.fails else 0)


if __name__ == "__main__":
    main()
