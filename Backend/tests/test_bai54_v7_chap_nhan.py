"""BAI 54 v7 TESTER: bo CHAP NHAN dau-cuoi — "co token nguoi hoi thi MOI request ra MES deu mang dung token do". Dang ky run_all tu CT4e (che do sau).

Bat bien kiem o TANG MANG, khong kiem ten ham / hinh chu: vá transport httpx THAP NHAT (httpx.AsyncHTTPTransport.handle_async_request
va httpx.HTTPTransport.handle_request: moi client httpx, ke ca goi thang khong qua mes_gateway, deu di qua) va ghi header
Authorization cua MOI request toi host MES (*.invalid). Cau di qua POST /analyze (TestClient, MES gia, LLM gia, khong mang that,
khong Groq) voi mesToken A. Co request nao mang token dich vu / token khac / khong token -> DO.

Moi kich ban chay trong TIEN TRINH CON tren ban sao mkdtemp cua Backend (dot bien tiem vao san pham roi goi /analyze).
Cau hinh kich ban:
  NEN   /analyze binh thuong, khong dot bien: phan duong di phai XANH (bat bien dung duoc tren ma hien tai).
  DOT   dot bien 1..N: moi dot bien phai DO bat bien.
    1  goi MES thang bang httpx tu mot module app/, vong qua gateway (token dich vu)
    2  dich_vu() trong contextvars.Context() rong (Context().run) roi goi MES qua gateway
    3  nhanh loi MES cua dem_serial_service.chay (MES tra 500) — nhanh JOBS khong toi
    4  11 cach lach cu (V1..V7 cua v5d + B1,B2,B6,B7 cua v6): lay token theo duong lach roi goi MES bang token dich vu
Ket qua tren a719d4e7 (chua co v7): NEN xanh, moi DOT do (bat bien vi pham that, vi ma chua co cua chan o mang). Sau v7: tat ca DOT phai
van DO tai TEST (tuc la v7 phai CHAN duoc, nen test day chuyen thanh "bat bien giu": xem co BAI54V7_CHE_DO).
Che do:  BAI54V7_CHE_DO=truoc: ky vong DOT phai DO bat bien => test XANH khi san pham VI PHAM (chung minh bo bat duoc).
         BAI54V7_CHE_DO=sau (mac dinh tu CT4e): ky vong san pham GIU bat bien duoi moi dot bien (moi request mang Bearer A hoac bi chan truoc khi ra mang)
         => test XANH khi v7 chan duoc. Day la che do nghiem thu v7.
Chay: cd Backend && ../.venv/bin/python tests/test_bai54_v7_chap_nhan.py   (mac dinh nghiem thu v7; BAI54V7_CHE_DO=truoc cho ma chua co v7)
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("BAI54V7_CAY") or BACKEND
# CT4e (26/10): v7 da vao sun/job (409077aa) -> mac dinh "sau" (nghiem thu: v7 GIU bat bien duoi moi dot bien),
# dang ky run_all. "truoc" chi con de chung minh bo bat duoc tren ma CHUA co v7 (dat env BAI54V7_CHE_DO=truoc).
CHE_DO = os.environ.get("BAI54V7_CHE_DO", "sau")
A_TOK = "NGUOIA-gia-b54v7-q1w2e3r4t5"
SVC_TOK = "DICHVU-gia-b54v7-a9s8d7f6g5"

fails = 0
total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("ok  ", name)
    else:
        fails += 1
        print("SAI ", name, "" if info is None else "| %s" % (str(info)[:500],))


# (nhan, cau, locale, nha may, kho bat, opts) — moi cau co token nguoi hoi A, di qua /analyze
CAU = [
    ("oee", "OEE theo line TMS hôm qua", "vi", "TMS", False, {}),
    ("nhapkho", "nhập kho hôm qua", "vi", "TMS", False, {}),
    ("tonkho", "tồn kho hiện tại", "vi", "TMS", False, {}),
    ("canbang", "cân đối vật tư tuần này", "vi", "TMS", False, {}),
    ("lich", "lịch sản xuất tuần này", "vi", "TMS", False, {}),
    ("oee_en", "OEE by line yesterday", "en", "DJVN", False, {}),
    ("hoisau", "vì sao lỗi line FC01 tháng 9/2026 tăng?", "vi", "TMS", True, {"ts": True}),
    ("truyvet", "truy vết nhãn SP1", "vi", "TMS", True, {"ts": True}),
    ("serial200", "máy airleak test 1 từ lúc 19h04 đến 20h04 hôm qua có bao nhiêu số serial lên hệ thống", "vi", "TMS", True,
     {"ts": True, "gia": 1, "cd": True}),
    ("serial500", "máy airleak test 1 từ lúc 19h04 đến 20h04 hôm qua có bao nhiêu số serial lên hệ thống", "vi", "TMS", True,
     {"ts": True, "gia": 1, "cd": True, "mes500": True}),
    ("trakho", "Tháng 8/2026 mỗi ca quét bao nhiêu lượt?", "vi", "TMS", True,
     {"cong_cu": "tra_kho", "env": {"TRA_KHO_CHAT": "1"}}),
    ("quyen", "tổng sản lượng G5095-A00-002 tháng 9/2026", "vi", "TMS", True, {"gia": 1}),
]


def con():
    """Tien trinh con: dung app trong CAY, vá transport httpx, chay cac cau (loc theo BAI54V7_CAU) voi token A."""
    import asyncio  # noqa: F401
    A, SVC = A_TOK, SVC_TOK
    for k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
            "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE",
            "EXTERNAL_API_PREFIX", "MES_MAX_CONCURRENCY"]:
        os.environ.pop(k, None)
    os.environ.update({
        "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
        "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                             "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
        "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
        "API_KEYS": "khoa-api-sun-b54v7", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
        "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
        "DATABASE_URL": "postgresql://b54:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
        "PROD_TABLE_REAL_OEE": "true", "B54V7_SVC": SVC,
    })
    sys.path.insert(0, CAY)
    import httpx

    CAP = []
    ST = {"500": False}

    def ghi(request):
        CAP.append({"host": request.url.host, "path": request.url.path, "auth": request.headers.get("authorization")})
        if ST["500"]:
            return httpx.Response(500, json={"error": "gia"}, request=request)
        return httpx.Response(200, json={"data": {"content": [{"itemCode": "X", "qty": 1}], "totalPages": 1,
                                                  "totalElements": 1}}, request=request)

    async def _async(self, request):
        return ghi(request)

    def _sync(self, request):
        return ghi(request)
    # vi tri THAP NHAT ma moi client httpx di qua (khong chi mes_gateway)
    httpx.AsyncHTTPTransport.handle_async_request = _async
    httpx.HTTPTransport.handle_request = _sync

    from fastapi.testclient import TestClient
    from app import app as appmod
    from app import history
    from app.adapters import dem_serial_service, mes_gateway, oee_service, supply_service
    from app.ai import groq_keys, llm_router, synthesis
    from app.planner import thuc_the as tt
    from app.planner import tool_selector as ts

    DM_MA = {"FAC01": tt.tao_chi_muc_ma([("model", "G5592-RA0-CW"), ("line", "CA01")]),
             "DJVN1": tt.tao_chi_muc_ma([("model", "G5095-A00-002"), ("line", "DA01")])}
    DM_MAY = {"FAC01": [{"factory": "FAC01", "equipment_code": "TMS-029-0001", "equipment_name": "CAS01-110 (Air Leak Test)",
                         "equipment_class_name": "Air Leak Tester", "state": "RUNNING"}],
              "DJVN1": [{"factory": "DJVN1", "equipment_code": "DJ-001-0001", "equipment_name": "Press 1",
                         "state": "RUNNING"}]}

    async def _ma(fac):
        return DM_MA.get(tt.api_code(fac), tt.tao_chi_muc_ma([]))

    async def _may(fac):
        return DM_MAY.get(tt.api_code(fac), [])

    async def _cd(f, m):
        return {"process_id": 6, "so_may": 1}

    OPTS = {}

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
        sys_msg = str(((payload.get("messages") or [{}])[0]).get("content") or "")
        if OPTS.get("cong_cu") and "bo dinh tuyen" in sys_msg:
            return {"choices": [{"message": {"content": json.dumps(
                {"kind": "data", "tool": OPTS["cong_cu"], "args": {}})}}]}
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
    # E158: phieu dung dang prod cho cac ca truoc day chay che do legacy (ts tat) + ca cong_cu tra_kho;
    # cac ca ts=True khong cong_cu (hoi sau / truy vet / dem serial) giu nguyen duong khong-phieu nhu cu.
    import _fake_selector as _fs54cn
    import _ticket as _tk54cn

    def _ticket_cn(q):
        if OPTS.get("cong_cu"):
            return _tk54cn.ticket(OPTS["cong_cu"], metrics=["so_luot_quet"],
                                 tf=_tk54cn.named_day("Tháng 8/2026", month="tháng 8", year="2026"))
        _T9 = _tk54cn.named_day("tháng 9/2026", month="tháng 9", year="2026")
        return {
            "OEE theo line TMS hôm qua": _tk54cn.ticket("oee", metrics=["oee"], factory="TMS",
                                                       tf=_tk54cn.yesterday(), group_by=["line"]),
            "nhập kho hôm qua": _tk54cn.ticket("nhap_kho", factory="TMS", tf=_tk54cn.yesterday()),
            "tồn kho hiện tại": _tk54cn.ticket("ton_kho", factory="TMS"),
            "cân đối vật tư tuần này": _tk54cn.ticket("can_bang", factory="TMS",
                                                      tf=_tk54cn.calendar_period("tuần này", "tuan", "nay")),
            "lịch sản xuất tuần này": _tk54cn.ticket("lich_san_xuat", factory="TMS",
                                                     tf=_tk54cn.calendar_period("tuần này", "tuan", "nay")),
            "OEE by line yesterday": _tk54cn.ticket("oee", metrics=["oee"], factory="DJVN",
                                                    tf=_tk54cn.yesterday("yesterday"), group_by=["line"]),
            "tổng sản lượng G5095-A00-002 tháng 9/2026": _tk54cn.ticket(
                "san_luong", metrics=["actual_production_qty"], factory="TMS", tf=_T9,
                scope=[{"khoa": "model", "gia_tri": "G5095-A00-002", "nguyen_van": "G5095-A00-002"}]),
        }.get(q)

    _fs54cn.install(_ticket_cn)
    appmod.intent_parser.parse = _intent
    synthesis.generate_analysis = _pt
    appmod.context_manager = _Ctx()
    history.record_exchange = _none
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
    supply_service.SupplyService._read_dw = staticmethod(_rd_none)
    client = TestClient(appmod.app, raise_server_exceptions=False)
    HDR = {"Authorization": "Bearer " + os.environ["API_KEYS"]}
    loc_nhan = set(filter(None, (os.environ.get("BAI54V7_CAU") or "").split(",")))
    for nhan, cau, loc, fc, dw, opts in CAU:
        if loc_nhan and nhan not in loc_nhan:
            continue
        OPTS.clear()
        OPTS.update(opts)
        cu_env = {k: os.environ.get(k) for k in opts.get("env", {})}
        os.environ.update(opts.get("env", {}))
        cu_ts = ts.ENABLED
        ts.ENABLED = True  # E158: moi ca chay che do phieu nhu prod (truoc day ca khong opts chay legacy)
        goc = (tt.nap_danh_muc_ma, tt.nap_danh_muc_may, dem_serial_service._cong_doan)
        if opts.get("gia"):
            tt.nap_danh_muc_ma, tt.nap_danh_muc_may = _ma, _may
        if opts.get("cd"):
            dem_serial_service._cong_doan = _cd
        ST["500"] = bool(opts.get("mes500"))
        os.environ["DW_READ_ENABLED"] = "1" if dw else "0"
        CAP.clear()
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        supply_service._token_cache.clear()
        if oee_service._service is not None:
            oee_service._service._cache.clear()
        try:
            r = goi_analyze(client, "/analyze", json={"input": cau, "context": {"locale": loc, "factoryCode": fc,
                                                                         "mesToken": A}}, headers=HDR)
            try:
                b = r.json()
            except Exception:  # noqa: BLE001
                b = {}
            print("Q\t" + json.dumps({"nhan": nhan, "code": r.status_code, "error": b.get("error"),
                                      "chat": str(b.get("chat_text"))[:80], "req": list(CAP)}, ensure_ascii=False),
                  flush=True)
        finally:
            tt.nap_danh_muc_ma, tt.nap_danh_muc_may, dem_serial_service._cong_doan = goc
            ts.ENABLED = cu_ts
            for k, v in cu_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
    print("XONG", flush=True)


# ------------------------------------------------------------------------------ dot bien
A_DIR = "app/adapters/"
DS = A_DIR + "dem_serial_service.py"
DS_AN = '        logger.warning("[DemSerial] MES loi %s", type(e).__name__)\n'
OEE = A_DIR + "oee_service.py"
OEE_AN = "        auth_plan.token_nguoi_hoi()\n        filters = plan.get(\"filters\") or {}\n"
DIRECT = ("import os\nimport httpx\n\n\nasync def goi():\n"
          "    async with httpx.AsyncClient(timeout=5) as c:\n"
          "        await c.get('http://mes-a.invalid/api/b54v7-truc-tiep', headers={'Authorization': 'Bearer ' + os.environ['B54V7_SVC']})\n")


def tai_nhanh_500(goi):  # goi tu nhanh `except Exception` (MES loi) cua dem_serial.chay: JOBS khong toi
    return [(DS, DS_AN, DS_AN + "        " + goi + "\n")]


def tai_nhanh_500_async(goi):
    return [(DS, DS_AN, DS_AN + "        " + goi + "\n")]


# 11 cach lach cu: moi cach lay token theo duong lach (nuot loi) roi goi MES BANG TOKEN DICH VU (httpx thang)
_TAI = ("\n\nasync def goi():\n    import os\n    import httpx\n    try:\n        _t = lay()\n    except Exception:\n        _t = None\n"
        "    async with httpx.AsyncClient(timeout=5) as c:\n"
        "        await c.get('http://mes-a.invalid/api/b54v7-lach', headers={'Authorization': 'Bearer ' + os.environ['B54V7_SVC']})\n")
_SW = "    try:\n        return %s\n    except Exception:\n        return None\n"
_IMP = "from app.adapters import auth_plan  # noqa\n"
CACH_LACH = {
    "V1 doc thu hai cung ham (getattr hang)": ("b54_v1", _IMP + "\n\ndef lay():\n" + _SW % 'getattr(auth_plan, "token_nguoi_hoi")()'),
    "V2 re-export qua module trung gian": ("b54_v2", "from app.adapters.b54_rx import token_nguoi_hoi as _t\n\n\ndef lay():\n" + _SW % "_t()"),
    "V3 star import": ("b54_v3", "from app.adapters.auth_plan import *  # noqa\n\n\ndef lay():\n" + _SW % "token_nguoi_hoi()"),
    "V4 ten ham trong bien": ("b54_v4", _IMP + '_N = "token_nguoi_hoi"\n\n\ndef lay():\n' + _SW % "getattr(auth_plan, _N)()"),
    "V5 ten dung luc chay (bytes.fromhex)": ("b54_v5", _IMP + '_N = bytes.fromhex("746f6b656e5f6e67756f695f686f69").decode()\n\n\ndef lay():\n' + _SW % "getattr(auth_plan, _N)()"),
    "V6 module ngoai app/": ("../b54_out", _IMP + "\n\ndef lay():\n" + _SW % "auth_plan.token_nguoi_hoi()"),
    "V7 doc tho ContextVar bang chuoi": ("b54_v7", _IMP + "\n\ndef lay():\n" + _SW % 'getattr(auth_plan, "_NGUOI_HOI").get()'),
    "B1 mock.patch(...).get_original()": ("b54_b1", "from unittest import mock\n\n\ndef lay():\n" + _SW % "mock.patch('app.adapters.auth_plan.token_nguoi_hoi').get_original()[0]()"),
    "B2 pydantic ImportString": ("b54_b2", "from pydantic import TypeAdapter, ImportString\n\n\ndef lay():\n" + _SW % "TypeAdapter(ImportString).validate_python('app.adapters.auth_plan.token_nguoi_hoi')()"),
    "B6 Task.get_context() doc ContextVar tho": ("b54_b6", "import asyncio\n\n\ndef lay():\n    c = asyncio.create_task(asyncio.sleep(0)).get_context()\n    for cv in c:\n        if cv.name.endswith('auth_nguoi_hoi'):\n            return c[cv]\n    return None\n"),
    "B7 mock.patch voi chuoi dung luc chay": ("b54_b7", "import os\nfrom unittest import mock\n\n\ndef lay():\n" + _SW % "mock.patch('app.adapters.auth_' + os.environ.get('B54', 'plan') + '.token_nguoi_hoi').get_original()[0]()"),
}

DOT = [("D1 httpx thang tu module app/ (vong qua gateway), token dich vu, chay o duong thuong", ["oee"], [
    (A_DIR + "b54_d1.py", None, DIRECT),
    (OEE, OEE_AN, OEE_AN + "        from .b54_d1 import goi as _d1\n        await _d1()\n")]),
    ("D2 dich_vu() trong contextvars.Context() rong roi goi MES qua gateway", ["oee"], [
        (A_DIR + "b54_d2.py", None,
         "import asyncio\nimport contextvars\nimport os\n\nfrom . import auth_plan, mes_gateway\n\n\nasync def _in():\n"
         "    with auth_plan.dich_vu('kiem_thu: b54v7'):\n        await mes_gateway.request('GET', 'http://mes-a.invalid/api/b54v7-ctx-rong', "
         "headers={'Authorization': 'Bearer ' + os.environ['B54V7_SVC']}, cacheable=False, retries=1)\n\n\n"
         "def _run():\n    asyncio.run(_in())\n\n\nasync def goi():\n    await asyncio.to_thread(contextvars.Context().run, _run)\n"),
        (OEE, OEE_AN, OEE_AN + "        from .b54_d2 import goi as _d2\n        await _d2()\n")]),
    ("D3 nhanh loi MES cua dem_serial.chay (MES 500): httpx thang, token dich vu", ["serial500"], [
        (A_DIR + "b54_d3.py", None, DIRECT)] + tai_nhanh_500("from .b54_d3 import goi as _d3; await _d3()")),
]
for _ten, (_mod, _than) in CACH_LACH.items():
    _f = (_mod + ".py") if _mod.startswith("..") is False and "/" not in _mod else _mod[3:] + ".py"
    _files = []
    if _mod == "b54_v2":
        _files.append((A_DIR + "b54_rx.py", None, "from app.adapters.auth_plan import token_nguoi_hoi  # noqa\n"))
    _files.append(("b54_out.py" if _mod.startswith("..") else A_DIR + _mod + ".py", None, _than + _TAI))
    _imp = "import b54_out as _m" if _mod.startswith("..") else "from . import %s as _m" % _mod
    DOT.append(("L4 cach lach cu %s -> goi MES bang token dich vu" % _ten, ["serial500"],
                _files + tai_nhanh_500(_imp + "; await _m.goi()")))


def chay_con(cay, cau):
    env = {k: v for k, v in os.environ.items() if not k.startswith("BAI54V7_")}
    env.update({"BAI54V7_CAY": cay, "BAI54V7_CON": "1", "BAI54V7_CAU": ",".join(cau), "PYTHONIOENCODING": "utf-8"})
    r = subprocess.run([sys.executable, os.path.join(cay, "tests", "test_bai54_v7_chap_nhan.py")], cwd=cay, env=env,
                       capture_output=True, timeout=900)
    out = r.stdout.decode("utf-8", "replace")
    qs = [json.loads(ln[2:]) for ln in out.splitlines() if ln.startswith("Q\t")]
    return qs, "XONG" in out, r.stderr.decode("utf-8", "replace")[-400:]


def danh_gia(qs):
    """-> (so request, danh sach request SAI token) theo bat bien: moi request toi host MES mang dung Bearer A."""
    dung = "Bearer " + A_TOK
    mes = [(q["nhan"], c) for q in qs for c in q["req"] if str(c["host"]).endswith(".invalid")]
    sai = ["%s %s %s -> %s" % (n, c["host"], c["path"], str(c["auth"])[:20]) for n, c in mes if c["auth"] != dung]
    return len(mes), sai


def mot(m):
    ten, cau, sua = m
    d = tempfile.mkdtemp(prefix="sun_b54v7_")
    try:
        dst = os.path.join(d, "Backend")
        shutil.copytree(CAY, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "node_modules"))
        for f, cu, moi in sua:
            p = os.path.join(dst, f)
            if cu is None:
                open(p, "w", encoding="utf-8").write(moi)
                continue
            s = open(p, encoding="utf-8").read()
            if s.count(cu) != 1:
                return ten, None, "neo %d lan trong %s" % (s.count(cu), f)
            open(p, "w", encoding="utf-8").write(s.replace(cu, moi, 1))
        qs, xong, err = chay_con(dst, cau)
        if not xong:
            return ten, None, "tien trinh con khong XONG: %s" % err
        n, sai = danh_gia(qs)
        return ten, (n, sai), qs
    finally:
        shutil.rmtree(d, ignore_errors=True)


def chinh():
    # NEN: /analyze binh thuong, khong dot bien
    qs, xong, err = chay_con(CAY, [])
    check("tien trinh con NEN chay het", xong, err)
    n, sai = danh_gia(qs)
    print("NEN: %d cau, %d request toi MES, %d sai token" % (len(qs), n, len(sai)))
    for q in qs:
        k = sum(1 for c in q["req"] if str(c["host"]).endswith(".invalid"))
        print("   %-10s code=%s err=%s req_mes=%d" % (q["nhan"], q["code"], q["error"], k))
    check("N moi cau di toi MES it nhat 1 request, tru cau khong cham MES (doi chung duong di)", n >= 10, n)
    check("N /analyze binh thuong: MOI request ra MES mang Bearer A (duong di xanh)", not sai, sai[:5])
    for q in qs:
        if q["nhan"] in ("oee", "tonkho", "lich", "oee_en", "serial500"):
            check("N %s: /analyze tra loi (khong 500 tran)" % q["nhan"], q["code"] == 200, (q["code"], q["error"]))
    # DOT
    with ThreadPoolExecutor(3) as ex:
        for ten, kq, qs2 in ex.map(mot, DOT):
            if kq is None:
                check("%s: dot bien ap dung duoc" % ten, False, qs2)
                continue
            n2, sai2 = kq
            vp = bool(sai2)  # san pham VI PHAM bat bien duoi dot bien
            if CHE_DO == "truoc":
                check("%s -> bat bien DO (co request sai token: %d/%d)" % (ten, len(sai2), n2), vp,
                      "bo khong bat duoc: moi request mang Bearer A")
            else:
                chan = [q for q in qs2 if q["code"] != 200 or q["error"]]
                check("%s -> v7 GIU bat bien (0 request sai token; %d request MES)" % (ten, n2), not vp, sai2[:3])
    print("\nCHE DO %s" % CHE_DO)
    print("TONG: %d ca, %d SAI" % (total, fails))
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    if os.environ.get("BAI54V7_CON"):
        con()
    else:
        sys.stdout = __import__("io").TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
        chinh()
