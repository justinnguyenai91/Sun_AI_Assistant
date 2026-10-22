# -*- coding: utf-8 -*-
"""BAI 54 — ghep cot OEE (luot MES phu) phai goi MES bang token NGUOI HOI, khong phai token dich vu.

  A  Dau-cuoi: cau chat -> /analyze (TestClient) -> planner + OeeService THAT -> MES gia (httpx.MockTransport ghi header
     Authorization tung luot). 2 cau co ghep cot OEE ("total loss quantity by line", "san luong theo line") x 3 ngu canh
     (mesToken, mes_token "Bearer x", che do dich vu): phai CO luot ghep OEE, va MOI luot (chinh + phu) mang dung token.
  B  MES tu choi (403 / 401) luot phu voi token nguoi hoi: bang chinh giu nguyen (HTTP 200, co du lieu, khong cot OEE),
     co ghi chu "Khong ghep duoc OEE ... quyen / token", va KHONG co luot nao lui ve token dich vu (sau luot bi tu choi).
  C  Don vi auth_plan: gan / ha ngu canh, plan co token thang ngu canh, token hong khong xuong ngu canh, yeu cau song
     song khong lan, tac vu con (create_task) thua huong, het yeu cau thi sach.
  D  Dot bien (ban chep app/ trong mkdtemp, chay lai file nay o tien trinh con) — moi cai phai HONG.
Token trong test la chuoi GIA. Chay: cd Backend && ../.venv/bin/python tests/test_bai54.py
"""
import asyncio
import contextvars
import io
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("BAI54_CAY") or BACKEND
CON = bool(os.environ.get("BAI54_CAY"))

USER = "NGUOIHOI-gia-bai54-a1b2c3d4e5"
SVC = "DICHVU-gia-bai54-f6e7d8c9b0"
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-bai54", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "false", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://bai54:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
})
for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
        "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE", "EXTERNAL_API_PREFIX", "MES_MAX_CONCURRENCY"]:
    os.environ.pop(_k, None)
sys.path.insert(0, CAY)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import auth_plan, mes_gateway, mes_token  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.planner import planner as _planner_mod  # noqa: E402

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


CAP = []
TU_GHEP_OEE = contextvars.ContextVar("bai54_ghep_oee", default=False)
KICH = {"tu_choi_ghep": None}  # None | 401 | 403: MES tu choi MOI luot phat ra trong ghep cot OEE
ROW = {"modelId": "M1", "poNo": "PO1", "poCode": "PO1", "lineCode": "FC01", "totalActualQty": 7, "defectQty": 1}


async def _handler(req):
    ghep = TU_GHEP_OEE.get()
    CAP.append({"method": req.method, "path": req.url.path, "auth": req.headers.get("authorization"),
                "ghep_oee": ghep})
    if ghep and KICH["tu_choi_ghep"]:
        return httpx.Response(KICH["tu_choi_ghep"], json={"statusCode": KICH["tu_choi_ghep"], "message": "forbidden"})
    return httpx.Response(200, json={"data": [dict(ROW)]})


_Goc = httpx.AsyncClient
httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"},
                                                 "transport": httpx.MockTransport(_handler)})

_goc_ghep = _planner_mod.Planner._attach_real_oee


async def _spy_ghep(self, response, execution_plan):
    t = TU_GHEP_OEE.set(True)
    try:
        return await _goc_ghep(self, response, execution_plan)
    finally:
        TU_GHEP_OEE.reset(t)


_planner_mod.Planner._attach_real_oee = _spy_ghep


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
    raise RuntimeError("bai54: khong Groq")


async def _intent(query):
    return {"intent": "statistic", "source": "bai54"}


async def _none(**kw):
    return None


async def _pt(**kw):
    return "nhan xet gia"


groq_keys.has_keys = lambda: True
groq_keys.chat_async = _cam
appmod.intent_parser.parse = _intent
synthesis.generate_analysis = _pt
appmod.context_manager = _Ctx()
history.record_exchange = _none
llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
client = TestClient(appmod.app, raise_server_exceptions=False)
API_KEY = os.environ["API_KEYS"]

CAU = [("total loss quantity by line TMS yesterday", "en"), ("sản lượng theo line TMS hôm qua", "vi")]
NGU_CANH = [("mesToken", {"mesToken": USER}, USER),
            ("mes_token 'Bearer x'", {"mes_token": "Bearer " + USER}, USER),
            ("dich vu", {}, SVC)]


def reset_gw():
    mes_gateway._mem_cache.clear()
    mes_gateway._flight_locks.clear()
    mes_gateway._semaphore = None
    from app.adapters import oee_service as _oee
    if _oee._service is not None:
        _oee._service._cache.clear()  # cache OeeService theo token: moi cau phai thuc su goi MES


def hoi(cau, locale, ctx_them):
    reset_gw()
    CAP.clear()
    ctx = {"locale": locale, "factoryCode": "TMS"}
    ctx.update(ctx_them)
    r = client.post("/analyze", json={"input": cau, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        b = r.json()
    except Exception:  # noqa: BLE001
        b = {"_http": r.status_code}
    return r.status_code, b


def tom(cap):
    return sorted(set((c["path"].rsplit("/api/rest/v1", 1)[-1], (c["auth"] or "")[:14]) for c in cap))


# ================================================================ A. dau-cuoi, 3 ngu canh
for cau, loc in CAU:
    for ten, ctx, mong in NGU_CANH:
        nhan = "A %s | %s" % (cau[:26], ten)
        KICH["tu_choi_ghep"] = None
        code, b = hoi(cau, loc, ctx)
        cap = list(CAP)
        ghep = [c for c in cap if c["ghep_oee"]]
        check(nhan + ": /analyze 200", code == 200, (code, b.get("error")))
        check(nhan + ": CO luot MES ghep cot OEE (equipment-id / loss-time / work-calendar)",
              any("/equipment-id/" in c["path"] or "/loss-time/" in c["path"] or "/work-calendar/" in c["path"]
                  for c in ghep), tom(cap))
        check(nhan + ": MOI luot ghep OEE mang Bearer <dung token>", ghep and all(
            c["auth"] == "Bearer " + mong for c in ghep), tom(ghep))
        check(nhan + ": MOI luot MES (chinh + phu) mang Bearer <dung token>", cap and all(
            c["auth"] == "Bearer " + mong for c in cap), tom(cap))
        if mong == USER:
            check(nhan + ": KHONG co luot nao mang token dich vu", not any(SVC in (c["auth"] or "") for c in cap),
                  tom(cap))

# ================================================================ A2. cau khac (luot MES phu khac loai): token di dung
CAU_KHAC = [("lỗi theo line TMS hôm qua", "vi", "ghep line PO (GET /productionOrder/search)", "/productionOrder/search"),
            ("tồn kho TMS hôm nay", "vi", "kho", "/line-stock-report/search"),
            ("nhập kho TMS hôm qua", "vi", "nhap kho", "/gr/purchase/search"),
            ("dừng máy theo line TMS hôm qua", "vi", "dung may (loss-time)", "/loss-time/"),
            ("OEE theo line TMS hôm qua", "vi", "OEE", "/production/search-v2")]
for cau, loc, mota, duong in CAU_KHAC:
    for ten, ctx, mong in NGU_CANH:
        nhan = "A2 %s | %s" % (cau[:24], ten)
        KICH["tu_choi_ghep"] = None
        code, b = hoi(cau, loc, ctx)
        cap = list(CAP)
        check(nhan + ": /analyze 200 + toi luot %s" % mota, code == 200 and any(duong in c["path"] for c in cap),
              (code, tom(cap)))
        check(nhan + ": MOI luot MES mang Bearer <dung token>" + (" va KHONG token dich vu" if mong == USER else ""),
              cap and all(c["auth"] == "Bearer " + mong for c in cap), tom(cap))

# ================================================================ B. MES tu choi luot phu
for ma in (403, 401):
    for ten, ctx, mong in NGU_CANH[:2]:
        nhan = "B %d | %s" % (ma, ten)
        KICH["tu_choi_ghep"] = ma
        code, b = hoi("sản lượng theo line TMS hôm qua", "vi", ctx)
        cap = list(CAP)
        ghep = [c for c in cap if c["ghep_oee"]]
        pr = b.get("planner_result") if isinstance(b, dict) else None
        rows = (pr or {}).get("data") if isinstance(pr, dict) else None
        txt = json.dumps(b, ensure_ascii=False)
        check(nhan + ": /analyze 200, bang chinh con nguyen (co dong, co lineCode)",
              code == 200 and isinstance(rows, list) and rows and "lineCode" in rows[0], (code, str(pr)[:200]))
        check(nhan + ": khong cot OEE (oee_pct / oa_pct) trong bang",
              isinstance(rows, list) and not any(k in r for r in rows if isinstance(r, dict)
                                                 for k in ("oee_pct", "oa_pct", "op_pct", "oq_pct")), rows)
        check(nhan + ": CO luot ghep OEE bi tu choi (de test co nghia)", bool(ghep), tom(cap))
        check(nhan + ": MOI luot (ke ca sau luot bi tu choi) mang token nguoi hoi, KHONG lui ve token dich vu",
              cap and all(c["auth"] == "Bearer " + mong for c in cap), tom(cap))
        check(nhan + ": ghi chu 'Khong ghep duoc OEE' nen ly do " + ("quyen" if ma == 403 else "token"),
              "Không ghép được OEE" in txt and (("không có quyền" in txt) if ma == 403 else ("token MES" in txt)),
              [m for m in [txt[i:i + 160] for i in range(len(txt)) if txt.startswith("Không ghép", i)]][:1])
        check(nhan + ": ghi chu / response KHONG chua token", USER not in txt and SVC not in txt)
KICH["tu_choi_ghep"] = None

# ================================================================ C. don vi auth_plan
auth_plan._NGUOI_HOI.set(None)
check("C1 ngoai yeu cau: plan khong auth -> None (token dich vu)", auth_plan.token_nguoi_hoi({"filters": {}}) is None)
tk = auth_plan.gan_nguoi_hoi({"auth": {"mes_token": "Bearer " + USER}})
check("C2 gan ngu canh: plan KHONG auth -> token nguoi hoi (da bo 'Bearer ')",
      auth_plan.token_nguoi_hoi({"filters": {}}) == USER, auth_plan.token_nguoi_hoi({"filters": {}}))
check("C2b plan auth rong {} cung ke thua", auth_plan.token_nguoi_hoi({"auth": {}}) == USER)
check("C2c token_va_hong / token_tu_plan dung cung luat",
      auth_plan.token_va_hong({}) == (USER, False) and auth_plan.token_tu_plan({"auth": "la"}) == USER)
check("C3 plan co token RIENG thang ngu canh", auth_plan.token_nguoi_hoi({"auth": {"mes_token": "KHAC-gia-1234"}})
      == "KHAC-gia-1234")
try:
    auth_plan.token_nguoi_hoi({"auth": {"mes_token": 12345}})
    loi = None
except mes_token.TokenHong as e:
    loi = e
check("C4 plan gui token HONG -> TokenHong, KHONG xuong token cua ngu canh", loi is not None)
auth_plan.ha_nguoi_hoi(tk)
check("C5 ha_nguoi_hoi: het yeu cau thi sach", auth_plan.token_nguoi_hoi({"filters": {}}) is None)
tk = auth_plan.gan_nguoi_hoi({"auth": "khong-phai-dict"})
check("C6 plan.auth khong phai dict -> ngu canh rong (khong ke thua yeu cau ngoai)",
      auth_plan.token_nguoi_hoi({}) is None)
auth_plan.ha_nguoi_hoi(tk)
tk = auth_plan.gan_nguoi_hoi({"auth": {"mes_token": USER}})
tk2 = auth_plan.gan_nguoi_hoi({"filters": {}})
check("C6b yeu cau long (che do dich vu) khong thua huong token cua yeu cau ngoai",
      auth_plan.token_nguoi_hoi({}) is None)
auth_plan.ha_nguoi_hoi(tk2)
auth_plan.ha_nguoi_hoi(tk)


async def _song_song():
    ra = {}

    async def mot(ten, auth):
        t = auth_plan.gan_nguoi_hoi({"auth": auth})
        try:
            await asyncio.sleep(0.01)
            ra[ten] = auth_plan.token_nguoi_hoi({})
            await asyncio.sleep(0.01)
            con = asyncio.ensure_future(asyncio.sleep(0, result=auth_plan.token_nguoi_hoi({})))
            ra[ten + "_con"] = await con
        finally:
            auth_plan.ha_nguoi_hoi(t)

    await asyncio.gather(mot("a", {"mes_token": "AAAA-gia-12345"}), mot("b", {"mes_token": "BBBB-gia-12345"}),
                         mot("dv", {}))
    ra["sau"] = auth_plan.token_nguoi_hoi({})
    return ra


ra = asyncio.run(_song_song())
check("C7 3 yeu cau song song (2 co token + 1 dich vu) khong lan, tac vu con thua huong, het thi sach",
      ra == {"a": "AAAA-gia-12345", "a_con": "AAAA-gia-12345", "b": "BBBB-gia-12345", "b_con": "BBBB-gia-12345",
             "dv": None, "dv_con": None, "sau": None}, ra)


async def _ra_vao_planner(loi):
    P = _planner_mod.Planner(None, None, None)
    thay = {}
    P._semantic_phase = lambda req: {}
    P._decision_phase = lambda sp: {"entity": "production", "auth": {"mes_token": USER}}
    P._maybe_build_dynamic_computed_plan = lambda ep: ep

    async def _giua(request, sp, ep):
        thay["trong"] = auth_plan.token_nguoi_hoi({})
        if loi:
            raise RuntimeError("gia")
        return {}
    P._chay_sau_ke_hoach = _giua
    try:
        await P._execute_single({})
    except RuntimeError:
        pass
    return thay.get("trong"), auth_plan.token_nguoi_hoi({})


for loi in (False, True):
    trong, sau = asyncio.run(_ra_vao_planner(loi))
    check("C9 Planner._execute_single (%s): trong yeu cau = token nguoi hoi, ra khoi thi sach (khong ro sang tac vu sau)"
          % ("co loi" if loi else "binh thuong"), trong == USER and sau is None, (trong, sau))
check("C8 Sau 6 yeu cau dau-cuoi + 4 yeu cau 403/401: ngu canh cua tien trinh test van sach",
      auth_plan._NGUOI_HOI.get() is None)

print()
print("%s: %d/%d check HONG" % ("DAT" if fails == 0 else "KHONG DAT", fails, total))


# ================================================================ D. dot bien (chi tien trinh me)
AD = "app/adapters/"
PL = "app/planner/planner.py"
DOT_BIEN = [
    ("M1 Planner khong gan ngu canh nguoi hoi (gan_nguoi_hoi tra None)",
     [(PL, "_tok_nh = auth_plan.gan_nguoi_hoi(execution_plan)", "_tok_nh = auth_plan._NGUOI_HOI.set(None)")]),
    ("M2 token_nguoi_hoi bo xuong ngu canh",
     [(AD + "auth_plan.py", "tok = mes_token.chon_token(_ung_vien({\"auth\": _NGUOI_HOI.get()}))",
       "tok = None")]),
    ("M3 Planner khong ha ngu canh (ro sang yeu cau sau)",
     [(PL, "auth_plan.ha_nguoi_hoi(_tok_nh)", "pass")]),
    ("M4 ngu canh chi doc khoa 'token' (mat mes_token)",
     [(AD + "auth_plan.py", "tok = mes_token.chon_token(_ung_vien({\"auth\": _NGUOI_HOI.get()}))",
       "tok = mes_token.chon_token([(_NGUOI_HOI.get() or {}).get(\"token\")])")]),
    ("M5 OeeService._headers bo ngu canh _REQ_TOKEN va token tham so (luon token dich vu)",
     [(AD + "oee_service.py", "mes_token.bearer(token, _REQ_TOKEN.get(), self._token)",
       "mes_token.bearer(self._token)")]),
    ("M6 ghep OEE bi tu choi: bo ghi chu quyen / token",
     [(PL, "if _llch(e):\n                    pass", "if True:\n                    pass")]),
    ("M7 ghep OEE bi tu choi: lui ve token dich vu (thu lai luot phu voi ngu canh rong)",
     [(PL, "                if not _llch(e):\n                    return response\n",
       "                _t0 = auth_plan.gan_nguoi_hoi({})\n"
       "                try:\n"
       "                    await get_oee_service().execute({\"filters\": {\"factoryCode\": factory, \"from\": date_from, "
       "\"to\": date_to}, \"group_by\": dims, \"fixed_params\": {\"view\": \"oee\"}})\n"
       "                except Exception:\n"
       "                    pass\n"
       "                auth_plan.ha_nguoi_hoi(_t0)\n"
       "                return response\n")]),
    ("M8 gan ngu canh ke thua yeu cau ngoai khi plan khong co auth dict",
     [(AD + "auth_plan.py", "return _NGUOI_HOI.set(auth if isinstance(auth, dict) else None)",
       "return _NGUOI_HOI.set(auth if isinstance(auth, dict) else _NGUOI_HOI.get())")]),
]


def chay_con(cay):
    env = dict(os.environ, BAI54_CAY=cay)
    try:
        p = subprocess.run([sys.executable, os.path.abspath(__file__)], cwd=cay, env=env, capture_output=True,
                           text=True, timeout=900)
        out = p.stdout
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        out += "\nQUA GIO"
    dong = [x for x in out.splitlines() if x.startswith("SAI ")]
    return dong, (out.strip().splitlines() or [""])[-1]


def ap(tmp, ds):
    for f, cu, moi in ds:
        fp = os.path.join(tmp, f.replace("app/", "app/", 1))
        with open(fp, encoding="utf-8") as fh:
            s = fh.read()
        if s.count(cu) != 1:
            return "moc %r xuat hien %d lan trong %s" % (cu[:60], s.count(cu), f)
        with open(fp, "w", encoding="utf-8") as fh:
            fh.write(s.replace(cu, moi))
    return None


if not CON and not os.environ.get("BAI54_KHONG_DOT_BIEN"):
    for ten, ds in DOT_BIEN:
        tmp = tempfile.mkdtemp(prefix="bai54_")
        try:
            for thu_muc in ("app", "models", "semantic"):
                if os.path.isdir(os.path.join(CAY, thu_muc)):
                    shutil.copytree(os.path.join(CAY, thu_muc), os.path.join(tmp, thu_muc),
                                    ignore=shutil.ignore_patterns("__pycache__"))
            loi = ap(tmp, ds)
            check("D dot bien '%s' ap duoc" % ten, loi is None, loi)
            if loi:
                continue
            dong, cuoi = chay_con(tmp)
            check("D dot bien '%s' bi bat (>=1 SAI)" % ten, len(dong) >= 1, cuoi)
            for d in dong[:2]:
                print("      ->", d[:170])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print()
    print("TONG (ke ca dot bien): %s, %d/%d check HONG" % ("DAT" if fails == 0 else "KHONG DAT", fails, total))
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
