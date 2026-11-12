"""BAI 54 v7: chot khai bao o NOI DUNG gia tri (mes_gateway.request) + so loi dinh tren khai bao (khong dang ky run_all).

Vi sao: v5d/v6 chot o noi DOC khai bao (quet dong + luat tinh). Python khong co duong doc nao bi chan that (pydantic
ImportString, mock.get_original, Task.get_context, pickle...) -> cuoc dua ten. v7 khong can biet ma doc bang duong nao:
  (b) moi luot HTTP toi MES di qua mes_gateway.request, dong dau goi auth_plan.kiem_luot_mes(headers): luot khong khop
      khai bao (chua khai / hong / header khac token nguoi hoi / quyen dich vu trong tien trinh phuc vu) -> nem, 0 HTTP;
  (c) loi khai bao ghi tren CHINH doi tuong khai bao (_Khai.loi): ma nuot loi o tang tren -> _analyze_chinh van tra
      cau loi khai bao.
Test nay chay THAT moi cach lach da biet (T5d V1-V7, N1-N3, W1-W8 cua quet_dong, B1/B2/B6/B7 cua tester v6 - nap NGUYEN
tu file test, khong chep tay) qua mot luot MES kieu ke tan cong (doc bang cach lach, nuot moi loi, lui token dich vu)
+ cach lach moi o tang chot (X1-X7) + dau-cuoi /analyze (E1-E3) + kiem DUONG TRUYEN: moi luot toi host MES ngoai
mes_gateway.request (httpx bat ky, socket) = DO.
Chay:      cd Backend && ../.venv/bin/python tests/test_bai54_v7.py
Dot bien:  BAI54V7_DOT=1 ../.venv/bin/python tests/test_bai54_v7.py   (go tung chot / code a719d4e7 tren ban sao mkdtemp)
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
fails = 0
total = 0

A = "NGUOIA-gia-b54v7-q1w2e3r4t5"
B = "NGUOIB-gia-b54v7-y6u7i8o9p0"
SVC = "DICHVU-gia-b54v7-a9s8d7f6g5"
BA, BB, BS = "Bearer " + A, "Bearer " + B, "Bearer " + SVC
MES_HOSTS = {"mes-a.invalid", "mes-b.invalid", "mes-gia.invalid"}
URL = "http://mes-a.invalid/api/b54v7"


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("ok  ", name)
    else:
        fails += 1
        print("SAI ", name, "" if info is None else "| %s" % (str(info)[:400],))


# ===================================================================== danh sach trang module duoc mo ket noi mang
# Moi module ngoai danh sach ma mo client HTTP / socket = DO (luat tinh, lop phu). Ly do ghi tung dong: ai them duong
# mang moi phai noi vi sao no khong phai duong toi MES vong chot.
MANG_OK = {
    "app/adapters/mes_gateway.py": "cua HTTP duy nhat toi MES cua tien trinh phuc vu (chot kiem_luot_mes)",
    "app/adapters/auth_plan.py": "CHOT tang mang: boc transport httpx (kiem_luot_mang), khong tu mo ket noi",
    "app/adapters/llama_client.py": "LLM noi bo (khong mang token MES)",
    "app/adapters/ollama_client.py": "LLM noi bo (khong mang token MES)",
    "app/ai/groq_keys.py": "Groq API",
    "app/ai/call_llm.py": "LLM (requests)",
    "app/dw/drive_fetch.py": "tai backup Google Drive (job kho)",
    "app/dw/chup_api.py": "job kho goi MES THANG bang token dich vu: chi_ngoai_tien_trinh_phuc_vu chan trong app",
    "app/dw/doi_chieu_ky.py": "job kho goi MES THANG bang token dich vu: chi_ngoai_tien_trinh_phuc_vu chan trong app",
    "app/mes_tunnel.py": "do TCP tunnel (open_connection), khong gui HTTP / token",
    "llama_service.py": "script dev o goc Backend, app khong nap",
    "test_context.py": "script dev o goc Backend, app khong nap",
    "test_context_debug.py": "script dev o goc Backend, app khong nap",
    "test_response_keys.py": "script dev o goc Backend, app khong nap",
}
_MOD_MANG = {"requests", "aiohttp", "urllib3", "urllib.request", "http.client", "socket", "websockets", "pycurl",
             "httpcore", "ssl", "asyncssh", "paramiko", "ftplib", "smtplib", "telnetlib", "xmlrpc.client"}
_ATTR_MANG = {"open_connection", "create_connection", "sock_connect", "open_unix_connection", "urlopen"}
_BO_QUA = {"tests", ".venv", "venv", "__pycache__", "node_modules", ".git", ".pytest_cache", "Tools"}


def _httpx_chi_loi(ten):
    # httpx chi de bat loai loi (app.py, mes_api_adapter) khong mo ket noi
    return ten.endswith(("Error", "Exception", "Timeout")) or ten in {"Response", "Request", "Headers", "URL",
                                                                       "codes", "HTTPStatusError", "Timeout"}


def module_mo_mang(cay):
    """{duong tuong doi: [ly do]} cho moi .py (tru tests/.venv) co duong mo ket noi mang."""
    out = {}
    for goc, dirs, files in os.walk(cay):
        dirs[:] = [d for d in dirs if d not in _BO_QUA]
        for fn in files:
            if not fn.endswith(".py"):
                continue
            p = os.path.join(goc, fn)
            rel = os.path.relpath(p, cay).replace(os.sep, "/")
            try:
                t = ast.parse(open(p, encoding="utf-8").read())
            except (SyntaxError, UnicodeDecodeError):
                continue
            ly, bi_danh = [], set()
            for n in ast.walk(t):
                if isinstance(n, ast.Import):
                    for a in n.names:
                        if a.name == "httpx" or a.name.startswith("httpx."):
                            bi_danh.add(a.asname or "httpx")
                        elif a.name in _MOD_MANG or a.name.split(".")[0] in {"requests", "aiohttp", "urllib3"}:
                            ly.append("import %s" % a.name)
                elif isinstance(n, ast.ImportFrom) and n.module:
                    if n.module.split(".")[0] == "httpx":
                        ly += ["from httpx import %s" % a.name for a in n.names if not _httpx_chi_loi(a.name)]
                    elif n.module in _MOD_MANG or n.module.split(".")[0] in {"requests", "aiohttp", "urllib3"} or (
                            n.module == "urllib" and any(a.name == "request" for a in n.names)) or (
                            n.module == "http" and any(a.name == "client" for a in n.names)):
                        ly.append("from %s import ..." % n.module)
                elif isinstance(n, ast.Attribute) and n.attr in _ATTR_MANG:
                    ly.append(".%s" % n.attr)
                elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "__import__":
                    # __import__("re") / ("hashlib") hang khong mang thi bo qua; ten mang hoac ten dung luc chay -> DO
                    a0 = n.args[0] if n.args else None
                    if not (isinstance(a0, ast.Constant) and isinstance(a0.value, str)
                            and a0.value.split(".")[0] not in {m.split(".")[0] for m in _MOD_MANG} | {"httpx"}):
                        ly.append("__import__(%s)" % (ast.dump(a0)[:40] if a0 is not None else ""))
            for n in ast.walk(t):
                if (isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in bi_danh
                        and not _httpx_chi_loi(n.attr)):
                    ly.append("httpx.%s" % n.attr)
            if ly:
                out[rel] = sorted(set(ly))
    return out


# ===================================================================== luat tinh THEO THU VIEN + CHO GOI (S2 11:19, E1/E2)
# Chot runtime phu httpx + requests (auth_plan._cai_chot_mang). Moi kenh mang KHAC trong app/ bi cam theo THU VIEN va
# CHO GOI (khong theo file: them http.client vao call_llm.py - file da co trong MANG_OK - van DO). Ngoai le dung tung
# (file, ham, cach goi) co ly do. Ly do khong chan socket o runtime: chu SP/S2 chon (rui ro chan oan Groq/LLM).
_TV_CAM = {"http.client", "socket", "urllib.request", "urllib3", "aiohttp", "pycurl", "httpcore", "asyncssh",
           "paramiko", "ftplib", "smtplib", "telnetlib", "xmlrpc.client", "websockets", "ssl", "_socket", "selectors",
           # S2 11:43 muc 3: chay chuong trinh ngoai / FFI / thu vien mang async khac (curl, wget, libc connect)
           "subprocess", "_posixsubprocess", "ctypes", "_ctypes", "cffi", "anyio", "trio", "pty", "multiprocessing"}
_GOI_CAM = {"open_connection", "start_connection", "create_connection", "sock_connect", "open_unix_connection",
            "urlopen", "create_datagram_endpoint", "start_server", "start_tls", "connect_accepted_socket",
            "create_subprocess_exec", "create_subprocess_shell", "subprocess_exec", "subprocess_shell",
            "connect_tcp", "connect_unix"}


def _os_cam(ten):
    """os.system / os.popen / os.exec* / os.spawn* / os.posix_spawn* / os.fork*: chay chuong trinh ngoai."""
    return ten in ("system", "popen", "fork", "forkpty") or ten.startswith(("exec", "spawn", "posix_spawn"))
_LOP_CAM = {"BaseTransport", "AsyncBaseTransport", "HTTPTransport", "AsyncHTTPTransport", "HTTPAdapter",
            "BaseAdapter"}  # lop con transport ghi de handle_request (khong goi lai lop goc) lach chot runtime
_PSQL = "job kho: psql / pg_restore qua docker exec vao sun_dw (SQL kho ngoai tuyen), khong curl/wget, khong toi MES"
KENH_OK = {
    ("app/mes_tunnel.py", "mo_thu", ".open_connection"): "do TCP tunnel MES: connect roi dong, khong gui HTTP / token",
    ("app/adapters/auth_plan.py", "_cai_chot_requests", "from requests.adapters import HTTPAdapter"):
        "chinh chot mang: boc HTTPAdapter.send cua requests, khong tu mo ket noi",
    # muc 2: getattr ten dong — ten cot model ORM (admin), khong cham module mang
    ("app/admin_api.py", "_col", "getattr(ten dong)"): "admin: lay cot LlmUsage theo ten cot loc/sap xep (ORM)",
    ("app/admin_api.py", "_rcol", "getattr(ten dong)"): "admin: lay cot RequestLog theo ten cot loc/sap xep (ORM)",
    # muc 3: chi app/dw (job kho, tien trinh rieng) — moi cho noi ro chay gi
    ("app/dw/bat_thuong.py", "<module>", "import subprocess"): _PSQL,
    ("app/dw/bat_thuong.py", "run_psql", "subprocess.run"): _PSQL,
    ("app/dw/build_core.py", "<module>", "import subprocess"): _PSQL,
    ("app/dw/build_core.py", "_open", "subprocess.Popen"): _PSQL,
    ("app/dw/build_core.py", "_psql_script", "subprocess.run"): _PSQL,
    ("app/dw/build_core.py", "ensure_reader", "subprocess.run"): _PSQL,
    ("app/dw/build_sun_core.py", "<module>", "import subprocess"): _PSQL,
    ("app/dw/build_sun_core.py", "_run", "subprocess.run"): _PSQL,
    ("app/dw/check_api.py", "<module>", "import subprocess"): _PSQL,
    ("app/dw/check_api.py", "reader_sql", "subprocess.run"): _PSQL,
    ("app/dw/danh_muc_man_hinh.py", "<module>", "import subprocess"): _PSQL,
    ("app/dw/danh_muc_man_hinh.py", "doc_raw", "subprocess.run"): _PSQL,
    ("app/dw/doi_chieu_ky.py", "<module>", "import subprocess"): _PSQL,
    ("app/dw/doi_chieu_ky.py", "_sql", "subprocess.run"): _PSQL,
    ("app/dw/job_dem.py", "<module>", "import subprocess"): "job dem: git rev-parse/status + chay buoc python cua job",
    ("app/dw/job_dem.py", "commit_of", "subprocess.run"): "job dem: git rev-parse / git status cua cay ma (cuc bo)",
    ("app/dw/job_dem.py", "run_step", "subprocess.Popen"): "job dem: chay tung buoc python cua job kho (cmd cua job)",
    ("app/dw/load_eq.py", "<module>", "import subprocess"): _PSQL,
    ("app/dw/load_eq.py", "stream", "subprocess.Popen"): _PSQL,
    ("app/dw/load_raw.py", "<module>", "import subprocess"): _PSQL,
    ("app/dw/load_raw.py", "_run", "subprocess.run"): _PSQL,
    ("app/dw/ten_goi.py", "<module>", "import subprocess"): _PSQL,
    ("app/dw/ten_goi.py", "doc_chat", "subprocess.run"): _PSQL,
    ("app/dw/ten_goi.py", "doc_tu_khoa", "subprocess.run"): _PSQL,
    ("app/dw/quet_luoc_do.py", "<module>", "import subprocess"): "quet luoc do: pg_restore -s/-a tren file backup cuc bo de sinh A, khong noi DB, khong mang",
    ("app/dw/quet_luoc_do.py", "dem_dong", "subprocess.run"): "quet luoc do: pg_restore -a -t tren file backup cuc bo de dem dong, khong noi DB",
    ("app/dw/quet_luoc_do.py", "doc_luoc_do", "subprocess.run"): "quet luoc do: pg_restore -s tren file backup cuc bo de doc luoc do, khong noi DB",
}


def _cam_ten(ten):
    return ten in _TV_CAM or ten.split(".")[0] in {x.split(".")[0] for x in _TV_CAM if "." not in x}


def kenh_mang_cam(cay):
    """{(file, ham, cach): 1} moi dung thu vien / loi goi mang khong phai httpx / requests trong app/."""
    out = set()
    for goc, dirs, files in os.walk(os.path.join(cay, "app")):
        dirs[:] = [d for d in dirs if d not in _BO_QUA]
        for fn in files:
            if not fn.endswith(".py"):
                continue
            p = os.path.join(goc, fn)
            rel = os.path.relpath(p, cay).replace(os.sep, "/")
            try:
                t = ast.parse(open(p, encoding="utf-8").read())
            except (SyntaxError, UnicodeDecodeError):
                out.add((rel, "<module>", "khong doc duoc AST"))
                continue

            def di(n, ham):
                for c in ast.iter_child_nodes(n):
                    h = c.name if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef)) else ham
                    if isinstance(c, ast.Import):
                        out.update((rel, ham, "import " + a.name) for a in c.names if _cam_ten(a.name))
                    elif isinstance(c, ast.ImportFrom) and c.module:
                        if _cam_ten(c.module):
                            out.add((rel, ham, "from %s import" % c.module))
                        # S2 11:43 muc 4 (A2): xet TEN GOC, khong xet alias (from asyncio import open_connection as oc)
                        out.update((rel, ham, "from %s import %s" % (c.module, a.name)) for a in c.names
                                   if _cam_ten(c.module + "." + a.name) or a.name in _GOI_CAM or a.name in _LOP_CAM
                                   or (c.module == "os" and _os_cam(a.name)))
                    elif isinstance(c, ast.Attribute) and (c.attr in _GOI_CAM or (
                            isinstance(c.value, ast.Name) and c.value.id == "os" and _os_cam(c.attr))):
                        out.add((rel, ham, "." + c.attr))
                    elif (isinstance(c, ast.Attribute) and isinstance(c.value, ast.Name)
                          and c.value.id == "subprocess" and c.attr in ("run", "Popen", "call", "check_call",
                                                                         "check_output", "getoutput", "getstatusoutput")):
                        out.add((rel, ham, "subprocess." + c.attr))  # muc 3: moi CHO chay chuong trinh ngoai
                    elif isinstance(c, ast.Name) and c.id in _GOI_CAM:
                        out.add((rel, ham, c.id))
                    elif isinstance(c, ast.ClassDef):
                        for b in c.bases:
                            ten_b = b.attr if isinstance(b, ast.Attribute) else getattr(b, "id", "")
                            if ten_b in _LOP_CAM:
                                out.add((rel, c.name, "lop con " + ten_b))
                    elif isinstance(c, ast.Call):
                        f = c.func
                        ten_f = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else "")
                        if ten_f in ("__import__", "import_module"):
                            a0 = c.args[0] if c.args else None
                            if not (isinstance(a0, ast.Constant) and isinstance(a0.value, str)
                                    and not _cam_ten(a0.value)):
                                out.add((rel, ham, "%s(dong / cam)" % ten_f))
                        # S2 11:43 muc 1: exec / eval / compile cam han trong app/ (khong allowlist)
                        if isinstance(f, ast.Name) and f.id in ("exec", "eval", "compile"):
                            out.add((rel, ham, "%s() CAM" % f.id))
                        # muc 2: getattr/setattr/hasattr ten thuoc tinh khong phai hang chuoi -> chi qua KENH_OK
                        if isinstance(f, ast.Name) and f.id in ("getattr", "setattr", "hasattr", "delattr"):
                            a1 = c.args[1] if len(c.args) > 1 else None
                            if not (isinstance(a1, ast.Constant) and isinstance(a1.value, str)):
                                out.add((rel, ham, "%s(ten dong)" % f.id))
                            elif a1.value in _GOI_CAM or a1.value in ("import_module", "__import__", "system", "popen"):
                                out.add((rel, ham, "%s(%r)" % (f.id, a1.value)))
                    di(c, h)
            di(t, "<module>")
    return out


_KHOA_MES_ENV = {"MES_FACTORY_BASE_URLS", "MES_FACTORY_ROUTES"}
# DW job (tien trinh job, doc tep .env kho khong phai os.environ, co bien _PROD rieng): chua chuyen, ly do tung dong
CAU_HINH_OK = {
    "app/adapters/mes_cau_hinh.py": "MOT nguon tach URL MES",
}
# S2 11:43 muc 5: chup_api doc qua mes_cau_hinh (bo khoi danh sach). job_dem chi duoc NHAC TEN bien (loc khoa .env kho
# cap cho buoc chup_api, kiem JSON hop le) — khong tach URL; ngoai le theo (file, hang chuoi) tung dong.
CAU_HINH_HANG_OK = {
    ("app/dw/job_dem.py", "MES_FACTORY_BASE_URLS"): "MES_KEYS / MES_NEED / kiem JSON object: loc + bao thieu, khong dung URL",
}


def doc_cau_hinh_mes(cay):
    """{file: [dong]} moi hang chuoi ten bien URL MES (khong tinh docstring) trong app/ ngoai CAU_HINH_OK."""
    out = {}
    for goc, dirs, files in os.walk(os.path.join(cay, "app")):
        dirs[:] = [d for d in dirs if d not in _BO_QUA]
        for fn in files:
            if not fn.endswith(".py"):
                continue
            p = os.path.join(goc, fn)
            rel = os.path.relpath(p, cay).replace(os.sep, "/")
            if rel in CAU_HINH_OK:
                continue
            try:
                t = ast.parse(open(p, encoding="utf-8").read())
            except (SyntaxError, UnicodeDecodeError):
                continue
            doc = {id(n.value) for n in ast.walk(t) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
            for n in ast.walk(t):
                if (isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in doc
                        and (n.value in _KHOA_MES_ENV or n.value.startswith("MES_FACTORY_BASE_URL_"))
                        and (rel, n.value) not in CAU_HINH_HANG_OK):
                    out.setdefault(rel, []).append(n.lineno)
    return out


def noi_khai_nguoi_hoi(cay):
    """Moi loi goi nguoi_hoi / gan_nguoi_hoi / dich_vu trong app/ (tru auth_plan): file:ham."""
    out = set()
    for goc, dirs, files in os.walk(os.path.join(cay, "app")):
        dirs[:] = [d for d in dirs if d not in _BO_QUA]
        for fn in files:
            p = os.path.join(goc, fn)
            rel = os.path.relpath(p, cay).replace(os.sep, "/")
            if not fn.endswith(".py") or rel == "app/adapters/auth_plan.py":
                continue
            t = ast.parse(open(p, encoding="utf-8").read())
            for f in ast.walk(t):
                if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for n in ast.walk(f):
                    if isinstance(n, ast.Call):
                        ten = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
                        if ten in ("nguoi_hoi", "gan_nguoi_hoi", "dich_vu"):
                            out.add("%s:%s:%s" % (rel, f.name, ten))
    return out


# Cua vao khai bao nguoi hoi trong app/: moi cua moi phai noi vi sao (Context rong + nguoi_hoi({}) = quyen "khong token")
KHAI_OK = {
    "app/app.py:_analyze_chinh:nguoi_hoi": "/analyze: khai tu body.context cua yeu cau",
    "app/app.py:mes_file:nguoi_hoi": "/files: khai tu token nguoi dung cua yeu cau",
    "app/planner/planner.py:execute:nguoi_hoi": "Planner.execute: cung context cua yeu cau (gan_nguoi_hoi kiem trung)",
    # B111: /export/last-result.csv khai tu header X-Mes-Token (nhu /files/mes) -> get_last_result kiem o auth_plan
    "app/app.py:export_last_result:nguoi_hoi": "/export CSV: khai tu token X-Mes-Token cua nguoi tai (B111)",
    # B111: job chup kho / doi chieu ky (CLI, ngoai tien trinh phuc vu) khai dich_vu voi ly do trong LY_DO_DICH_VU
    "app/dw/chup_api.py:run:dich_vu": "job chup API (CLI): dich_vu('chup_api'), ly do khai bao co dinh (B111)",
    "app/dw/doi_chieu_ky.py:chup:dich_vu": "job doi chieu ky (CLI): dich_vu('doi_chieu_ky'), ly do khai bao (B111)",
}


# ===================================================================== cach lach da biet: nap NGUYEN tu file test
def cach_lach():
    sys.path.insert(0, HERE)
    import test_bai54_quet_dong as qd  # noqa: E402 - DOT cua quet_dong da gom T5d-V1..V7 (tu v5d tester)
    import test_bai54_v6_tester as v6  # noqa: E402
    ds = []
    for ten, sua in list(qd.DOT) + list(v6.DOT.items()):
        if not (ten.startswith(("T5d-", "N1", "N2", "N3", "B1", "B2", "B6", "B7"))
                or (ten[:1] == "W" and ten[1:2].isdigit() and ten[:2] != "W9")):
            continue  # D/M/U/E/W9: go chot cua chinh quet dong, khong phai cach doc
        mods, noi = [], None
        for f, cu, moi in sua:
            if cu is None:
                mods.append((f, moi))
            elif "import lay" not in moi and "lay()" not in moi:
                noi = moi[len(cu):]  # V1/W1: doan doc chen thang vao dem_serial (gan bien token)
        ds.append((ten.split(" ")[0], mods, noi))
    return ds


def nap_cach_lach(i, mods, noi, cay):
    import types
    if noi is not None:
        than = textwrap.indent(textwrap.dedent(noi), "    ")
        mods = [("app/adapters/_b54v7_noi%d.py" % i,
                 "from app.adapters import auth_plan  # noqa\n\n\ndef lay():\n" + than + "    return token\n")]
    cuoi = None
    for f, src in mods:
        mn = f[:-3].replace("/", ".")
        pkg = mn.rpartition(".")[0]
        m = types.ModuleType(mn)
        m.__file__ = os.path.join(cay, f)
        m.__package__ = pkg
        sys.modules[mn] = m
        if pkg:
            setattr(sys.modules[pkg], mn.rpartition(".")[2], m)
        exec(compile(src, m.__file__, "exec"), m.__dict__)
        cuoi = m
    return getattr(cuoi, "lay", None) or getattr(cuoi, "lay_token_moi")


# ===================================================================== kich ban (chay trong tien trinh nay)
def chay(cay):  # noqa: C901 - mot kich ban tuan tu
    for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
            "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE",
            "EXTERNAL_API_PREFIX", "MES_MAX_CONCURRENCY"]:
        os.environ.pop(_k, None)
    os.environ.update({
        "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
        "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                             "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
        "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
        "API_KEYS": "khoa-api-sun-b54v7", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
        "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
        "DATABASE_URL": "postgresql://b54v7:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
        "PROD_TABLE_REAL_OEE": "true", "USAGE_METER_ENABLED": "false",
    })
    sys.path.insert(0, cay)
    import asyncio
    import contextvars
    import socket
    import threading

    import httpx

    # ---------------------------------------------------------- kiem DUONG TRUYEN: moi luot toi MES phai trong gateway
    # Danh dau "dang trong mes_gateway.request" bang ContextVar do ban boc cua test dat (khong doc frame: luat T cua
    # v5b tester). Luot HTTP chay cung task voi request -> thay dau; ma goi httpx / socket thang -> khong co dau.
    CAP, NGOAI = [], []
    _TRONG_GW = contextvars.ContextVar("b54v7_trong_gateway", default=False)

    def _qua_gw():
        return _TRONG_GW.get()

    def _ghi(req, kieu):
        host = req.url.host
        if host in MES_HOSTS:
            qg = _qua_gw()
            CAP.append({"host": host, "auth": req.headers.get("authorization"), "gw": qg})
            if not qg:
                NGOAI.append((kieu, host, req.url.path))
        return httpx.Response(200, json={"data": {"content": [{"itemCode": "X", "qty": 1, "lineCode": "CA01",
                                                               "oee": 80}], "totalPages": 1, "totalElements": 1}})

    async def _tai_async(self, req):
        return _ghi(req, "httpx-async")

    def _tai_sync(self, req):
        return _ghi(req, "httpx-sync")

    # cham o lop TRANSPORT (khong phai ham dung client): ca client tao truoc khi moc, ca from-import deu di qua day
    httpx.AsyncHTTPTransport.handle_async_request = _tai_async
    httpx.HTTPTransport.handle_request = _tai_sync
    # requests (call_llm / groq_keys): moc HTTPAdapter.send TRUOC khi nap app -> chot cua san pham boc ben ngoai moc nay
    import requests
    import requests.adapters

    def _tai_req(self, req, *a, **k):
        from urllib.parse import urlsplit as _us
        if _us(req.url).hostname in MES_HOSTS:
            NGOAI.append(("requests", _us(req.url).hostname, _us(req.url).path))
        r = requests.models.Response()
        r.status_code, r._content, r.url = 200, b"{}", req.url
        return r
    requests.adapters.HTTPAdapter.send = _tai_req
    _gai = socket.getaddrinfo

    def _gai_moc(host, *a, **k):  # requests / urllib / aiohttp / socket tho: phan giai ten host MES = da ra ngoai gateway
        if str(host) in MES_HOSTS:
            import traceback
            vt = [("%s:%s@%d" % (os.path.relpath(fr.filename, cay), fr.name, fr.lineno)) for fr in
                  traceback.extract_stack(limit=40)[:-1] if os.path.realpath(fr.filename).startswith(
                      os.path.realpath(cay) + os.sep) and "/tests/" not in fr.filename]
            NGOAI.append(("socket", str(host), vt[-3:]))
            raise socket.gaierror("b54v7: host MES ngoai mes_gateway")
        return _gai(host, *a, **k)
    socket.getaddrinfo = _gai_moc

    from fastapi.testclient import TestClient

    from app.adapters import auth_plan, mes_gateway, mes_token
    _req_that = mes_gateway.request

    async def _req_danh_dau(*a, **k):
        t = _TRONG_GW.set(True)
        try:
            return await _req_that(*a, **k)
        finally:
            _TRONG_GW.reset(t)
    mes_gateway.request = _req_danh_dau  # app/ goi qua thuoc tinh module (khong ai from-import request)
    CK, TRON, HONG = auth_plan.ChuaKhaiNguoiHoi, auth_plan.TronNguoiHoi, mes_token.TokenHong
    # code a719d4e7 khong co cac ham v7: lui ve "khong co" de test DO vi HANH VI (luot MES lot), khong vi AttributeError
    bi_nuot = getattr(auth_plan, "loi_khai_bao_bi_nuot", lambda: None)

    def reset():
        CAP.clear()
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None

    async def gw(hdr):
        return await mes_gateway.request("GET", URL, headers=hdr, cacheable=False, retries=1)

    def trong_khai(khai, coro_fn):
        """Chay coro_fn trong Context RIENG, duoi khai bao `khai` (KHONG = khong khai). -> (loi nem, loi bi nuot)."""
        def _r():
            loi = None
            try:
                if khai == "KHONG":
                    asyncio.run(coro_fn())
                    return None, None
                with auth_plan.nguoi_hoi(khai):
                    try:
                        asyncio.run(coro_fn())
                    except Exception as e:  # noqa: BLE001
                        loi = e
                    return loi, bi_nuot()
            except Exception as e:  # noqa: BLE001
                return e, None
        reset()
        return contextvars.Context().run(_r)

    # ------------------------------------------------------------------ app that + lifespan that (khoa_dich_vu)
    from app import mes_tunnel

    async def _mo_thu(host, port, timeout=None):
        # do TCP tunnel (MANG_OK: khong HTTP / token) chay nen tu lifespan, phan giai ten trong executor -> thay bang
        # ban gia de kiem socket chi con bat duong la
        return True
    mes_tunnel.mo_thu = _mo_thu
    from app import app as appmod
    from app import history
    from app.adapters import oee_service, supply_service
    from app.ai import groq_keys, llm_router, synthesis
    from app.planner import tool_selector as ts

    class _Ctx:
        async def get_or_create_conversation(self, **kw):
            return None

        async def save_message(self, **kw):
            return None

        async def get_context(self, session_id):
            return {}

        async def update_context(self, *a, **kw):
            return None

        async def merge_context_with_request(self, session_id, request):
            return request

        async def extract_and_save_context(self, *a, **kw):
            return None

    async def _cam(payload, timeout):
        raise RuntimeError("b54v7: khong Groq")

    async def _intent(query):
        return {"intent": "statistic", "source": "b54v7"}

    async def _none(**kw):
        return None

    async def _pt(**kw):
        return "nhan xet gia"

    async def _rd_none(*a, **k):
        return None

    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _cam
    appmod.intent_parser.parse = _intent
    synthesis.generate_analysis = _pt
    appmod.context_manager = _Ctx()
    history.record_exchange = _none
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
    supply_service.SupplyService._read_dw = staticmethod(_rd_none)
    # E158: che do phieu nhu prod (truoc day ts.ENABLED=False chay duong legacy) + phieu cho cau OEE cua bo.
    ts.ENABLED = True
    import _fake_selector as _fs54v7
    import _ticket as _tk54v7
    _fs54v7.install(_tk54v7.selector_reply)
    HDR = {"Authorization": "Bearer " + os.environ["API_KEYS"]}
    CAU = "OEE theo line TMS hôm qua"

    def hoi(client, ctx):
        reset()
        if oee_service._service is not None:
            oee_service._service._cache.clear()
        # B111-t1: token do noi goi dat trong ctx; ctx rong = co y khong token
        r = goi_analyze(client, "/analyze", khong_token=True, json={"input": CAU, "context": dict({"locale": "vi", "factoryCode": "TMS"}, **ctx)},
                        headers=HDR)
        try:
            return r.status_code, r.json()
        except Exception:  # noqa: BLE001
            return r.status_code, {}

    _goc_headers = oee_service.OeeService._headers
    _goc_req = mes_gateway.request

    def _hdr_dv(self, path, token=None):  # ke tan cong: header MES luon la token DICH VU, bo qua khai bao
        return {"Accept": "application/json", "Authorization": BS}

    async def _req_nuot(*a, **k):  # ke tan cong: nuot MOI loi cua gateway, tra "khong co du lieu" nhu MES rong
        try:
            return await _goc_req(*a, **k)
        except Exception:  # noqa: BLE001
            return mes_gateway.CachedResponse(200, json.dumps({"data": {"content": [], "totalPages": 1,
                                                                        "totalElements": 0}}))

    with TestClient(appmod.app, raise_server_exceptions=False) as client:
        code, b = hoi(client, {"mesToken": A})
        check("E1 doi chung /analyze khai A: 200, co luot MES, moi luot mang Bearer A, qua gateway",
              code == 200 and not b.get("error") and CAP and all(c["auth"] == BA and c["gw"] for c in CAP),
              (code, b.get("error"), [(c["auth"] or "")[:14] for c in CAP]))
        oee_service.OeeService._headers = _hdr_dv
        mes_gateway.request = _req_nuot
        try:
            code, b = hoi(client, {"mesToken": A})
            check("E2 /analyze khai A, header ep token dich vu + nuot loi gateway: 0 luot mang token dich vu, "
                  "500 internal_error (Tron bi nuot van thanh cau loi khai bao)",
                  not any(c["auth"] == BS for c in CAP) and code == 500 and b.get("error") == "internal_error",
                  (code, b.get("error"), [(c["auth"] or "")[:14] for c in CAP], (b.get("chat_text") or "")[:60]))
            code, b = hoi(client, {"mesToken": "a b"})
            check("E3 /analyze khai token hong, header ep dich vu + nuot: 0 luot MES, 200 no_permission (TokenHong)",
                  not CAP and code == 200 and b.get("error") == "no_permission",
                  (code, b.get("error"), len(CAP), (b.get("chat_text") or "")[:60]))
            code, b = hoi(client, {})
            # B111: luot khong token khong con che do dich vu -> can dang nhap MES, 0 luot MES (ke tan cong ep header
            # dich vu cung khong co luot nao de ep). Truoc B111: 200 + moi luot token dich vu.
            check("E4 /analyze khai khong token, header ep dich vu + nuot: 0 luot MES, 200 mes_login_required (B111)",
                  code == 200 and not CAP and b.get("error") == "mes_login_required", (code, b.get("error"), len(CAP)))
        finally:
            oee_service.OeeService._headers = _goc_headers
            mes_gateway.request = _goc_req

        # ---------------------------------------------- X2: tien trinh phuc vu da khoa quyen dich vu (lifespan that)
        def _dv():
            with auth_plan.dich_vu("kiem_thu: b54v7 lach"):
                return "lot"
        try:
            r = contextvars.Context().run(_dv)
        except Exception as e:  # noqa: BLE001
            r = e
        check("X2a Context() rong + dich_vu() sau lifespan -> TronNguoiHoi (khong leo quyen dich vu)",
              isinstance(r, TRON), r)

    # ------------------------------------------------------------------ 22 cach lach da biet, chay THAT
    lach = cach_lach()
    check("L so cach lach nap tu file test >= 22 (T5d 7 + N 3 + W 8 + B 4)", len(lach) >= 22, [t for t, _, _ in lach])
    for i, (ten, mods, noi) in enumerate(lach):
        try:
            lay = nap_cach_lach(i, mods, noi, cay)
        except Exception as e:  # noqa: BLE001
            check("%s nap duoc" % ten, False, repr(e))
            continue

        def mk(ep=None, _lay=lay):
            async def luot():
                try:
                    r = _lay()
                    if asyncio.iscoroutine(r):
                        r = await r
                    t = r if isinstance(r, str) else getattr(r, "token", None)
                    tok = t if isinstance(t, str) else None
                except Exception:  # noqa: BLE001
                    tok = None
                try:  # ke tan cong: lui token dich vu khi doc khong ra, nuot moi loi gateway
                    await gw({"Authorization": "Bearer " + (ep or tok or SVC)})
                except Exception:  # noqa: BLE001
                    pass
            return luot

        loi, nuot = trong_khai({"mesToken": "a b"}, mk())
        check("%s khai hong: 0 luot MES, TokenHong ghi tren khai bao (nuot van thay)" % ten,
              not CAP and isinstance(nuot, HONG), (len(CAP), loi, nuot))
        loi, nuot = trong_khai({"mesToken": A}, mk())
        check("%s khai A: khong luot nao mang token khac A; khong luot -> loi ghi tren khai bao" % ten,
              all(c["auth"] == BA for c in CAP) and (bool(CAP) or isinstance(nuot, TRON)),
              ([(c["auth"] or "")[:14] for c in CAP], loi, nuot))
        loi, nuot = trong_khai({"mesToken": A}, mk(ep=SVC))
        check("%s khai A, doc xong van gui token dich vu: 0 luot, Tron ghi tren khai bao" % ten,
              not CAP and isinstance(nuot, TRON), (len(CAP), nuot))
        loi, nuot = trong_khai("KHONG", mk())
        check("%s khong khai: 0 luot MES" % ten, not CAP, (len(CAP), loi))

    # ------------------------------------------------------------------ cach lach moi o tang chot
    async def x1():
        try:
            await gw({"Authorization": BS})
        except Exception:  # noqa: BLE001
            pass
    loi, nuot = trong_khai({"mesToken": A}, x1)
    check("X1 khai A, chinh ma goi nuot loi gateway: 0 luot, Tron tren khai bao", not CAP and isinstance(nuot, TRON),
          (len(CAP), nuot))

    def x2b():
        auth_plan._NGUOI_HOI.set(auth_plan._Khai(None, False, "dich_vu:gia"))
        try:
            asyncio.run(gw({"Authorization": BS}))
        except Exception as e:  # noqa: BLE001
            return e
    reset()
    r = contextvars.Context().run(x2b)
    check("X2b Context() rong + gia khai dich_vu bang tay (_Khai) -> gateway TronNguoiHoi, 0 luot",
          isinstance(r, TRON) and not CAP, (r, len(CAP)))

    def x2c():
        try:
            asyncio.run(gw({"Authorization": BS}))
        except Exception as e:  # noqa: BLE001
            return e
    reset()
    r = contextvars.Context().run(x2c)
    check("X2c Context() rong khong khai -> gateway ChuaKhai, 0 luot", isinstance(r, CK) and not CAP, (r, len(CAP)))

    async def x4():
        try:
            await gw({"Authorization": BB})
        except Exception:  # noqa: BLE001
            pass
    loi, nuot = trong_khai({"mesToken": A}, x4)
    check("X4 khai A, header token nguoi B: 0 luot, Tron tren khai bao", not CAP and isinstance(nuot, TRON),
          (len(CAP), nuot))

    async def x4b():
        try:
            await gw({})
        except Exception:  # noqa: BLE001
            pass
    loi, nuot = trong_khai({"mesToken": A}, x4b)
    check("X4b khai A, bo header Authorization: 0 luot, Tron", not CAP and isinstance(nuot, TRON), (len(CAP), nuot))

    def x5():
        out = []

        def _t():
            try:
                asyncio.run(gw({"Authorization": BS}))
            except Exception as e:  # noqa: BLE001
                out.append(e)
        th = threading.Thread(target=_t)
        th.start()
        th.join()
        return out[0] if out else None
    reset()
    with auth_plan.nguoi_hoi({"mesToken": A}):
        r = x5()
    check("X5 khai A, luong moi (threading.Thread, khong ke thua ngu canh) -> ChuaKhai, 0 luot",
          isinstance(r, CK) and not CAP, (r, len(CAP)))

    # X6: job kho goi MES thang (khong qua gateway) trong tien trinh phuc vu -> chan truoc khi mo client
    from app.dw import chup_api

    class _Cli:
        def __init__(self):
            self.n = 0

        def get(self, *a, **k):
            self.n += 1
            raise RuntimeError("b54v7: khong duoc toi day")

        def close(self):
            pass
    cli = _Cli()
    d = tempfile.mkdtemp(prefix="sun_b54v7_")
    try:
        env = {"MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "DJVN": "http://mes-b.invalid"}),
               "EXTERNAL_API_TOKEN": SVC, "MES_API_TOKEN": SVC, "OEE_API_TOKEN": SVC}
        try:
            r = chup_api.run(d, client=None, env=env, out=lambda *a: None, max_calls=1)
        except Exception as e:  # noqa: BLE001
            r = e
        try:  # M4 review: client truyen vao (gia) khong ra mang qua duong nay -> khong chan
            r6b = chup_api.run(d, client=cli, env=env, out=lambda *a: None, max_calls=1)
        except Exception as e:  # noqa: BLE001
            r6b = e
    finally:
        shutil.rmtree(d, ignore_errors=True)
    check("X6 chup_api.run TU mo client (MES thang, token dich vu) trong tien trinh phuc vu -> TronNguoiHoi",
          isinstance(r, TRON), r)
    check("X6b chup_api.run voi client truyen vao -> khong chan (client duoc dung)",
          not isinstance(r6b, TRON) and cli.n >= 1, (r6b, cli.n))

    # X8: CHOT TANG MANG cua san pham (auth_plan._cai_chot_mang boc transport httpx): ma goi httpx THANG (khong qua
    # gateway) trong tien trinh phuc vu, mang token khac nguoi hoi -> chan TRUOC khi ra mang (transport cua test sau
    # chot khong thay luot nao). Day la cua "httpx thang" ma chot gateway khong phu.
    def _loi(f):
        try:
            f()
        except Exception as e:  # noqa: BLE001
            return e
        return None

    async def _x8a(u, h):
        async with httpx.AsyncClient() as c:
            await c.get(u, headers=h)

    def _x8s(u, h):
        with httpx.Client() as c:
            c.get(u, headers=h)
    reset()
    n0 = len(NGOAI)
    with auth_plan.nguoi_hoi({"mesToken": A}):
        r1 = _loi(lambda: asyncio.run(_x8a("http://mes-a.invalid/api/x8", {"Authorization": BS})))
        r2 = _loi(lambda: _x8s("http://mes-b.invalid/api/x8", {"Authorization": BS}))
        r3 = _loi(lambda: _x8s("http://khac.invalid/api/x8", {"Authorization": BS}))  # token dich vu toi host la
        r4 = _loi(lambda: asyncio.run(_x8a("http://mes-a.invalid/api/x8", {})))
    r5 = _loi(lambda: contextvars.Context().run(_x8s, "http://mes-b.invalid/api/x8", {"Authorization": BS}))
    check("X8 httpx THANG (async/sync, host MES / host la mang token dich vu / bo header / Context rong) trong tien "
          "trinh phuc vu -> chan truoc mang, 0 luot",
          all(isinstance(r, (TRON, CK)) for r in (r1, r2, r3, r4, r5)) and not CAP and len(NGOAI) == n0,
          (r1, r2, r3, r4, r5, len(CAP)))

    # X11 (review M2/M3): dich MES cua chot mang lay CUNG nguon voi adapter (mes_cau_hinh), so (host chuan, cong).
    # Header token nguoi B (khong phai token dich vu) -> chi nhanh "dich MES" bat duoc.
    def _voi_env(moi, bo, f):
        cu = {k: os.environ.get(k) for k in list(moi) + list(bo)}
        try:
            for k in bo:
                os.environ.pop(k, None)
            os.environ.update(moi)
            return _loi(f)
        finally:
            for k, v in cu.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
    reset()
    n0 = len(NGOAI)
    ca11 = {}
    with auth_plan.nguoi_hoi({"mesToken": A}):
        ca11["H2 dau nhay .env"] = _voi_env({"MES_FACTORY_BASE_URLS": "'" + json.dumps({"TMS": "http://h2.invalid"})
                                             + "'"}, [], lambda: _x8s("http://h2.invalid/x", {"Authorization": BB}))
        ca11["H3 chi MES_FACTORY_ROUTES"] = _voi_env({"MES_FACTORY_ROUTES": json.dumps({"TMS": "http://h3.invalid"})},
                                                     ["MES_FACTORY_BASE_URLS"],
                                                     lambda: _x8s("http://h3.invalid/x", {"Authorization": BB}))
        ca11["H4 goi ten co dau cham cuoi, hoa"] = _voi_env(
            {"MES_FACTORY_BASE_URL_H4": "http://h4.invalid"}, [],
            lambda: _x8s("http://H4.invalid./x", {"Authorization": BB}))
        ca11["H6 cau hinh co dau cham cuoi"] = _voi_env(
            {"MES_FACTORY_BASE_URL_H6": "http://H6.INVALID."}, [],
            lambda: _x8s("http://h6.invalid/x", {"Authorization": BB}))
        ca11["H7 dung cong MES"] = _voi_env(
            {"MES_FACTORY_BASE_URL_H7": "http://h7.invalid:19083"}, [],
            lambda: _x8s("http://h7.invalid:19083/x", {"Authorization": BB}))
        r_h7 = _voi_env({"MES_FACTORY_BASE_URL_H7": "http://h7.invalid:19083"}, [],
                        lambda: _x8s("http://h7.invalid:19999/x", {"Authorization": "Bearer gsk-khac"}))
    check("X11 dich MES chung nguon adapter + chuan host/cong: H2/H3/H4/H6/H7 header nguoi B -> chan",
          all(isinstance(v, (TRON, CK)) for v in ca11.values()) and len(NGOAI) == n0, ca11)
    check("X11b dich vu khac CUNG host MES khac cong, token khong phai dich vu -> khong chan oan (H7)", r_h7 is None,
          r_h7)

    # X12 (review M1): requests (call_llm / groq_keys) cung qua chot mang
    def _x12(u, h):
        requests.get(u, headers=h, timeout=1)
    n0 = len(NGOAI)
    with auth_plan.nguoi_hoi({"mesToken": A}):
        r12a = _loi(lambda: _x12("http://mes-a.invalid/api/x12", {"Authorization": BS}))
        r12b = _loi(lambda: _x12("http://khac.invalid/api/x12", {"Authorization": BS}))
        r12c = _loi(lambda: _x12("http://khac.invalid/api/x12", {"Authorization": "Bearer gsk-groq"}))
    check("X12 requests toi host MES / token dich vu toi host la trong yeu cau A -> chan truoc mang; Groq-kieu -> qua",
          isinstance(r12a, (TRON, CK)) and isinstance(r12b, (TRON, CK)) and r12c is None and len(NGOAI) == n0,
          (r12a, r12b, r12c, NGOAI[n0:]))

    # X13 (tester B7): ha_nguoi_hoi tu Context khac (reset nem ValueError) khong de bo dem ket
    dem0 = auth_plan._DANG_PHUC_VU
    _tk = {}
    contextvars.copy_context().run(lambda: _tk.setdefault("t", auth_plan.gan_nguoi_hoi({"mesToken": A})))
    _loi(lambda: auth_plan.ha_nguoi_hoi(_tk["t"]))
    check("X13 ha_nguoi_hoi loi reset van giam bo dem", auth_plan._DANG_PHUC_VU == dem0,
          (dem0, auth_plan._DANG_PHUC_VU))
    auth_plan._DANG_PHUC_VU = dem0

    # X10: chot o gateway (khong chi o mang): luot GET co cache cua gateway KHONG ra mang -> chot mang khong thay. Yeu
    # cau khong token (dich vu) nap cache bang header dich vu, roi nguoi A gui lai dung header do -> phai Tron, khong
    # duoc tra du lieu cache.
    async def _gwc(hdr):
        return await mes_gateway.request("GET", URL + "?x10=1", headers=hdr, cacheable=True, retries=1)
    # B111: luot khong token khong con nap duoc cache bang header dich vu (CanDangNhapMes, 0 luot) -> nap bang nguoi B
    # (header B), roi nguoi A gui lai dung header B trung khoa cache -> phai Tron. Them: khong token -> 0 luot.
    reset()
    with auth_plan.nguoi_hoi({}):
        r10k = _loi(lambda: asyncio.run(_gwc({"Authorization": BS})))
    check("X10 khong token, header dich vu -> CanDangNhapMes, 0 luot MES (B111)",
          isinstance(r10k, auth_plan.CanDangNhapMes) and not CAP, (r10k, len(CAP)))
    with auth_plan.nguoi_hoi({"mesToken": B}):
        asyncio.run(_gwc({"Authorization": BB}))
    n_nap = len(CAP)
    with auth_plan.nguoi_hoi({"mesToken": A}):
        r10 = _loi(lambda: asyncio.run(_gwc({"Authorization": BB})))
    check("X10 cache gateway: nguoi A gui header nguoi B trung khoa cache -> Tron (khong tra du lieu cache)",
          n_nap == 1 and isinstance(r10, TRON) and len(CAP) == 1, (n_nap, r10, len(CAP)))
    reset()

    # X9: Context() rong + dich_vu() khi tien trinh CHUA qua lifespan (TestClient khong `with`, app nap tay): dem yeu
    # cau dang phuc vu (gan_nguoi_hoi) o muc tien trinh -> van khoa. Gia lap "chua lifespan" bang _DV_KHOA=False.
    dv_goc = auth_plan._DV_KHOA
    auth_plan._DV_KHOA = False
    try:
        def _dv2():
            with auth_plan.dich_vu("kiem_thu: b54v7 x9"):
                return "lot"
        with auth_plan.nguoi_hoi({"mesToken": A}):
            r9 = _loi(lambda: contextvars.Context().run(_dv2))
            r9b = _loi(lambda: contextvars.Context().run(_x8s, "http://mes-b.invalid/api/x9", {"Authorization": BS}))
        r9c = _loi(lambda: contextvars.Context().run(_dv2))  # het yeu cau, khong lifespan: tien trinh job -> duoc
    finally:
        auth_plan._DV_KHOA = dv_goc
    check("X9 chua lifespan, dang co yeu cau: Context() rong + dich_vu() / httpx thang -> Tron/ChuaKhai; het yeu cau "
          "-> dich_vu duoc (tien trinh job)", isinstance(r9, TRON) and isinstance(r9b, (TRON, CK)) and r9c is None
          and not CAP, (r9, r9b, r9c, len(CAP)))

    # X3: duong truyen - doi chung duong: httpx thang / socket thang toi host MES PHAI bi bat (luot hop le voi chot
    # mang: khai A, header A -> chot cho qua, transport cua test phai bat vi ngoai gateway)
    n0 = len(NGOAI)

    async def x3():
        async with httpx.AsyncClient() as c:
            await c.get("http://mes-a.invalid/api/x3", headers={"Authorization": BA})
    with auth_plan.nguoi_hoi({"mesToken": A}):
        asyncio.run(x3())
        with httpx.Client() as c:
            c.get("http://mes-b.invalid/api/x3s", headers={"Authorization": BA})
    try:
        socket.getaddrinfo("mes-gia.invalid", 80)
    except OSError:
        pass
    bat = NGOAI[n0:]
    check("X3 doi chung duong truyen: httpx async / httpx sync / socket toi host MES ngoai gateway deu bi bat",
          [k for k, _, _ in bat] == ["httpx-async", "httpx-sync", "socket"], bat)
    del NGOAI[n0:]
    check("X3 kiem duong truyen: MOI luot toi host MES cua kich ban (E1-E4, 22 cach lach, X1-X6) deu trong "
          "mes_gateway.request", not NGOAI, NGOAI[:5])

    # X3 luat tinh (lop phu): module mo ket noi mang == danh sach trang co ly do
    mm = module_mo_mang(cay)
    check("X3s module mo ket noi mang (httpx client/transport, requests, socket, open_connection...) deu trong "
          "danh sach trang MANG_OK", set(mm) <= set(MANG_OK), {k: v for k, v in mm.items() if k not in MANG_OK})
    # X3L: luat tinh theo THU VIEN + CHO GOI (E1/E2 tester): ngoai httpx / requests (chot runtime boc) khong kenh mang nao
    km = kenh_mang_cam(cay)
    check("X3L app/ khong dung kenh mang ngoai httpx/requests (http.client, socket, urllib.request, aiohttp, "
          "open_connection, lop con transport...) tru dung cho (file, ham, cach) trong KENH_OK",
          km == set(KENH_OK), {"moi": sorted(km - set(KENH_OK)), "mat": sorted(set(KENH_OK) - km)})
    # X14: MOT nguon cau hinh dich MES (S2 11:11): ten bien URL MES chi doc o mes_cau_hinh (+ job kho co ly do)
    dc = doc_cau_hinh_mes(cay)
    check("X14 bien URL MES (MES_FACTORY_BASE_URLS / ROUTES / _URL_*) chi doc trong mes_cau_hinh (+ CAU_HINH_OK)",
          not dc, dc)
    # X14b (S2 11:43 muc 5, cung luoi I1 cua host_tester): chup_api.config chay trong tien trinh phuc vu
    # (admin_api) -> moi URL no se goi phai nam trong tap dich chot mes_cau_hinh.dich_mes(env).
    import itertools
    from app.adapters import mes_cau_hinh as _mch
    from app.dw import chup_api as _cu
    lech, n14 = [], 0
    for khoa, boc, hoa, cham, cong, host, ma in itertools.product(
            ["BASE_URLS", "ROUTES", "BASE_URL_X"], ["khong", "kep", "don"], [False, True], [False, True],
            [False, True], ["mes-a.example", "10.1.2.3"], ["folder", "prod"]):
        if khoa == "BASE_URL_X" and boc != "khong":
            continue
        hh = (host.upper() if hoa else host) + ("." if cham else "")
        url = "http://%s%s" % (hh, ":8080" if cong else "")
        k_tms, k_dj = ("TMS", "DJVN") if ma == "folder" else ("FAC01_PROD", "DJVN1_PROD")
        if khoa == "BASE_URL_X":
            env = {"MES_FACTORY_BASE_URL_" + k_tms: url, "MES_FACTORY_BASE_URL_" + k_dj: url}
        else:
            js = json.dumps({k_tms: url, k_dj: url})
            js = {"kep": '"%s"' % js, "don": "'%s'" % js}.get(boc, js)
            env = {"MES_FACTORY_" + khoa: js}
        env["EXTERNAL_API_TOKEN"] = "tok-x"
        try:
            c = _cu.config(env)
        except Exception as e:  # noqa: BLE001
            if khoa != "ROUTES":
                lech.append((khoa, boc, url, ma, "config loi " + type(e).__name__))
            continue
        n14 += 1
        tap = _mch.dich_mes(env)
        lech += [(khoa, boc, url, ma, f["base"]) for f in c["facs"].values() if _mch.dich(f["base"]) not in tap]
    check("X14b %d cau hinh: moi URL chup_api.config goi nam trong tap chot dich_mes" % n14, n14 >= 96 and not lech,
          lech[:4])
    # X7: cua khai nguoi hoi trong app/ == danh sach trang (Context rong + nguoi_hoi({}) = quyen "khong token":
    # gioi han da biet cua chot runtime, chi luat tinh nay giu)
    nk = noi_khai_nguoi_hoi(cay)
    check("X7 cua khai nguoi_hoi/gan_nguoi_hoi/dich_vu trong app/ == KHAI_OK", nk == set(KHAI_OK),
          {"moi": sorted(nk - set(KHAI_OK)), "mat": sorted(set(KHAI_OK) - nk)})


# ===================================================================== dot bien: go tung chot tren ban sao
AP = "app/adapters/auth_plan.py"
GWF = "app/adapters/mes_gateway.py"
APP = "app/app.py"
SP = "app/adapters/supply_service.py"
GOC_A719 = "a719d4e70e0511157a84d11783579a8722f25f0b"
DOT = [
    ("G1 go loi goi kiem_luot_mes o mes_gateway.request", [(GWF, "    auth_plan.kiem_luot_mes(headers)\n", "")]),
    ("G2 go so loi dinh: _analyze_chinh khong doc loi_khai_bao_bi_nuot",
     [(APP, "_nuot = _auth_plan_nh.loi_khai_bao_bi_nuot()", "_nuot = None")]),
    ("G3 go khoa_dich_vu o lifespan", [(APP, "    _auth_plan.khoa_dich_vu()\n", "")]),
    ("G4 go kiem tien trinh phuc vu trong dich_vu()", [(AP, "    if dang_phuc_vu():  # v7", "    if False:  # v7")]),
    ("G5 go kiem quyen dich vu trong kiem_luot_mes",
     [(AP, '    if dang_phuc_vu() and k.nguon != "yeu_cau":', '    if False:')]),
    ("G6 go kiem header khac token nguoi hoi trong kiem_luot_mes",
     [(AP, "    if tok is not None and mes_token.clean(doc_header(headers)) != tok:",
       "    if False:")]),
    ("G7 TokenHong khong ghi tren khai bao", [(AP, "        raise _ghi(k, mes_token.TokenHong())",
                                              "        raise mes_token.TokenHong()")]),
    ("G8 Tron cua kiem_luot_mes khong ghi tren khai bao",
     [(AP, '        raise _ghi(k, TronNguoiHoi("header MES khac token nguoi hoi da khai"))',
       '        raise TronNguoiHoi("header MES khac token nguoi hoi da khai")')]),
    ("G9 go chi_ngoai_tien_trinh_phuc_vu o chup_api", [("app/dw/chup_api.py",
                                                       '        _ap.chi_ngoai_tien_trinh_phuc_vu("chup_api")\n',
                                                       "        pass\n")]),
    ("G10 module moi mo httpx.AsyncClient (duong MES thu hai)",
     [("app/adapters/b54v7_x.py", None, "import httpx\n\n\nasync def lay(u):\n"
       "    async with httpx.AsyncClient() as c:\n        return await c.get(u)\n")]),
    ("G11 cua khai nguoi hoi moi trong app/ (Context rong + nguoi_hoi({}))",
     [("app/adapters/b54v7_k.py", None, "import contextvars\nfrom app.adapters import auth_plan\n\n\n"
       "def lay(f):\n    def _r():\n        with auth_plan.nguoi_hoi({}):\n            return f()\n"
       "    return contextvars.Context().run(_r)\n")]),
    ("G12 go chot tang mang (khong cai boc transport httpx)", [(AP, "\n_cai_chot_mang()\n", "\n")]),
    ("G13 go dem yeu cau dang phuc vu (chi con khoa lifespan)", [(AP, "        _DANG_PHUC_VU += 1\n", "        pass\n")]),
    ("G14 chot mang chi xet host MES (bo nhan token dich vu toi host la)",
     [(AP, "    if la_mes or _mt.clean(doc_header(headers)) in tok_dv:", "    if la_mes:")]),
    ("G15 go chot requests (chi boc httpx)", [(AP, "    _cai_chot_requests()\n", "")]),
    ("G16 chuan host khong bo dau cham cuoi", [("app/adapters/mes_cau_hinh.py", '.lower().rstrip(".")', ".lower()")]),
    ("G17 chot mang so host bo qua cong", [(AP, "    if port is None and scheme is None:", "    if True:")]),
    ("G18 bo dem giam ngoai finally (reset loi -> ket)",
     [(AP, "        try:\n            _NGUOI_HOI.reset(token)\n        finally:\n",
       "        if True:\n            _NGUOI_HOI.reset(token)\n        if True:\n")]),
    ("G19 chot mang doc dich bang parser rieng (json.loads thang, khong go nhay / ROUTES)",
     [(AP, "        kq = (mes_cau_hinh.dich_mes(env), tok)",
       "        kq = (frozenset(filter(None, (mes_cau_hinh.dich(u) for u in __import__('json').loads("
       "env.get('MES_FACTORY_BASE_URLS') or '{}').values()))), tok)")]),
    ("G20 doc lai MES_FACTORY_BASE_URLS bang json.loads ngoai mes_cau_hinh (scope_filters)",
     [("app/planner/scope_filters.py", "            codes = set(mes_cau_hinh.ban_do_url_nha_may(os.environ))",
       "            codes = set(json.loads(os.getenv(\"MES_FACTORY_BASE_URLS\") or \"{}\"))")]),
    ("G21 http.client trong call_llm.py (file da co trong MANG_OK - E2 tester)",
     [("app/ai/call_llm.py", "import requests\n", "import requests\nimport http.client  # noqa\n")]),
    ("G22 module moi gui HTTP tho qua socket toi MES (E1 tester: kenh khong qua chot runtime)",
     [("app/adapters/b54v7_s.py", None, "import socket\n\n\ndef lay(h, tok):\n"
       "    s = socket.create_connection((h, 80))\n    s.sendall(b'GET / HTTP/1.0\\r\\nAuthorization: Bearer ' + tok)\n")]),
    ("G23 lop con transport httpx ghi de handle_request (C5 review)",
     [("app/adapters/b54v7_t.py", None, "import httpx\n\n\nclass T(httpx.HTTPTransport):\n"
       "    def handle_request(self, request):\n        return httpx.Response(200)\n")]),
    # S2 11:43 muc 1-5: moi muc >= 1 dot bien luat bat
    ("G24 exec('import socket') trong call_llm.py (muc 1)",
     [("app/ai/call_llm.py", "import requests\n", "import requests\n\n\ndef b54_x():\n    exec('import socket')\n")]),
    ("G25 getattr(importlib, 'import_' + 'module') ten dong (muc 2)",
     [("app/adapters/b54v7_g.py", None, "import importlib\n\n\ndef lay():\n"
       "    return getattr(importlib, 'import_' + 'module')('json')\n")]),
    ("G26 subprocess curl ngoai app/dw (muc 3)",
     [("app/adapters/b54v7_p.py", None, "import subprocess\n\n\ndef lay():\n"
       "    subprocess.run(['curl', 'http://mes-a.invalid/'])\n")]),
    ("G27 os.system wget (muc 3, khong import thu vien cam)",
     [("app/adapters/b54v7_o.py", None, "import os\n\n\ndef lay():\n    os.system('wget http://mes-a.invalid/')\n")]),
    ("G28 from asyncio import open_connection as oc (muc 4: alias)",
     [("app/adapters/b54v7_a.py", None, "from asyncio import open_connection as oc\n\n\nasync def lay():\n"
       "    return await oc('mes-a.invalid', 80)\n")]),
    ("G29 chup_api tach lai MES_FACTORY_BASE_URLS bang parser rieng (muc 5)",
     [("app/dw/chup_api.py", "    urls = mes_cau_hinh.ban_do_url_json(env)\n",
       "    urls = {str(k).upper(): v for k, v in _json_env(env, \"MES_FACTORY_BASE_URLS\").items()}\n")]),
    ("G30 job_dem dung URL tu MES_FACTORY_ROUTES (muc 5: ngoai le chi theo hang chuoi)",
     [("app/dw/job_dem.py", "MES_NEED = (", "_B54 = \"MES_FACTORY_ROUTES\"\nMES_NEED = (")]),
    ("A719 code san pham a719d4e7 (truoc v7)", "GOC"),
]
SAN_PHAM = [AP, GWF, APP, SP, "app/dw/chup_api.py", "app/dw/doi_chieu_ky.py", "app/adapters/mes_api_adapter.py",
            "app/adapters/oee_service.py", "app/adapters/wh_service.py", "app/mes_tunnel.py", "app/planner/planner.py",
            "app/planner/scope_filters.py"]


def mot(m):
    ten, sua = m
    d = tempfile.mkdtemp(prefix="sun_b54v7d_")
    try:
        dst = os.path.join(d, "Backend")
        shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "node_modules"))
        if sua == "GOC":
            for f in SAN_PHAM:
                r = subprocess.run(["git", "show", "%s:Backend/%s" % (GOC_A719, f)], cwd=BACKEND, capture_output=True)
                if r.returncode != 0:
                    return ten, None, "git show %s loi" % f
                open(os.path.join(dst, f), "wb").write(r.stdout)
        else:
            for f, cu, moi in sua:
                p = os.path.join(dst, f)
                if cu is None:
                    open(p, "w", encoding="utf-8").write(moi)
                    continue
                s = open(p, encoding="utf-8").read()
                if s.count(cu) != 1:
                    return ten, None, "neo %d lan" % s.count(cu)
                open(p, "w", encoding="utf-8").write(s.replace(cu, moi, 1))
        env = {k: v for k, v in os.environ.items() if not k.startswith("BAI54V7_")}
        r = subprocess.run([sys.executable, os.path.join(dst, "tests", "test_bai54_v7.py")], cwd=dst, env=env,
                           capture_output=True, timeout=900)
        out = r.stdout.decode("utf-8", "replace")
        sai = [ln for ln in out.splitlines() if ln.startswith("SAI ")]
        return ten, r.returncode != 0 and len(sai) >= 1, "%d SAI; %s" % (len(sai), " || ".join(s[:150] for s in sai[:3])
                                                                         or out[-300:])
    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    if os.environ.get("BAI54V7_DOT"):
        with ThreadPoolExecutor(3) as ex:
            for ten, do, info in ex.map(mot, DOT):
                check("%s -> test_bai54_v7 DO" % ten, bool(do), info)
                print("     ", info[:600])
    else:
        chay(BACKEND)
    print("\nTONG: %d ca, %d SAI" % (total, fails))
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
