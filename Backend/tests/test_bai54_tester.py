# -*- coding: utf-8 -*-
"""BAI 54 TESTER doc lap — (xem dau file test_bai54t) ghep cot OEE (luot MES phu) phai goi MES bang token NGUOI HOI, khong phai token dich vu.

  A  Dau-cuoi: cau chat -> /analyze (TestClient) -> planner + OeeService THAT -> MES gia (httpx.MockTransport ghi header
     Authorization tung luot). 2 cau co ghep cot OEE ("total loss quantity by line", "san luong theo line") x 3 ngu canh
     (mesToken, mes_token "Bearer x", che do dich vu): phai CO luot ghep OEE, va MOI luot (chinh + phu) mang dung token.
  B  MES tu choi (403 / 401) luot phu voi token nguoi hoi: bang chinh giu nguyen (HTTP 200, co du lieu, khong cot OEE),
     co ghi chu "Khong ghep duoc OEE ... quyen / token", va KHONG co luot nao lui ve token dich vu (sau luot bi tu choi).
  C  Don vi auth_plan: gan / ha ngu canh, plan co token thang ngu canh, token hong khong xuong ngu canh, yeu cau song
     song khong lan, tac vu con (create_task) thua huong, het yeu cau thi sach.
  D  Dot bien (ban chep app/ trong mkdtemp, chay lai file nay o tien trinh con) — moi cai phai HONG.
Token trong test la chuoi GIA. Chay: cd Backend && ../.venv/bin/python tests/test_bai54t.py
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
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
CAY = os.environ.get("BAI54T_CAY") or BACKEND
CON = bool(os.environ.get("BAI54T_CAY"))

USER = "NGUOIHOI-gia-bai54t-a1b2c3d4e5"
SVC = "DICHVU-gia-bai54t-f6e7d8c9b0"
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
    "API_KEYS": "khoa-api-sun-bai54t", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://bai54t:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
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
TU_GHEP_OEE = contextvars.ContextVar("bai54t_ghep_oee", default=False)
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
    raise RuntimeError("bai54t: khong Groq")


async def _intent(query):
    return {"intent": "statistic", "source": "bai54t"}


async def _none(**kw):
    return None


async def _pt(**kw):
    return "nhan xet gia"


groq_keys.has_keys = lambda: True
groq_keys.chat_async = _cam
# E158: phieu dung dang prod cho cac cau du lieu cua bo (bo chon gia dung chung _ticket.selector_reply).
import _fake_selector as _fs54t  # noqa: E402
import _ticket as _tk54t  # noqa: E402
_fs54t.install(_tk54t.selector_reply)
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
            ("khong token", {}, "DANG_NHAP")]
# B111 (doi ky vong, chu SP 25/10): context khong token -> mes_login_required, 0 luot MES (truoc: token dich vu)
DN = "DANG_NHAP"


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
    # B111-t1: token do noi goi dat trong ctx_them; ctx_them rong = co y khong token
    r = goi_analyze(client, "/analyze", khong_token=True, json={"input": cau, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        b = r.json()
    except Exception:  # noqa: BLE001
        b = {"_http": r.status_code}
    return r.status_code, b


def tom(cap):
    return sorted(set((c["path"].rsplit("/api/rest/v1", 1)[-1], (c["auth"] or "")[:14]) for c in cap))


# ================================================================ BAI54 TESTER doc lap (S-tester)
# E. dau-cuoi: lop "luot MES trong 1 yeu cau phai mang token nguoi hoi" voi dau vao KHAC coder: cau truy vet
#    (E166: duong phieu + DW tat -> ghi chu kho, 0 luot ra ngoai), cau hoi sau, tieng Han, tieng Anh, DJVN.
CAU_T = [
    ("truy vết serial ABC123 TMS", "vi", "truy vet serial (DW tat -> ghi chu kho)"),
    ("lot ABC123 đi qua công đoạn nào TMS", "vi", "truy vet lot"),
    ("hôm qua thì sao?", "vi", "cau hoi sau"),
    ("TMS 어제 라인별 생산량", "ko", "tieng Han + ghep OEE"),
    ("OEE by line DJVN yesterday", "en", "tieng Anh DJVN + OEE"),
    ("sản lượng theo line DJVN hôm qua", "vi", "DJVN ghep OEE"),
    ("TMS 시리얼 ABC123 추적", "ko", "VONG 2: truy vet tieng Han"),
    ("truy vết serial ABC123 DJVN", "vi", "VONG 2: truy vet DJVN"),
    ("đếm serial DJVN hôm qua", "vi", "VONG 2: dem serial"),
    ("TMS 시리얼 몇 개 어제", "ko", "VONG 2: dem serial tieng Han"),
]
for cau, loc, mota in CAU_T:
    for ten, ctx, mong in NGU_CANH:
        nhan = "E %s | %s" % (cau[:28], ten)
        KICH["tu_choi_ghep"] = None
        code, b = hoi(cau, loc, ctx)
        cap = list(CAP)
        check(nhan + ": /analyze 200 (%s)" % mota, code == 200, code)
        if mong == DN:
            if "dem serial" in mota:
                # dem serial can Groq chon cong cu -> khong Groq = tra loi "chua co cong cu" (khong buoc MES nao) -> chi
                # bat bien B111: 0 luot MES
                check(nhan + ": B111 khong token -> 0 luot MES", not cap, (b.get("error"), tom(cap)))
                continue
            check(nhan + ": B111 khong token -> mes_login_required, 0 luot MES", b.get("error") == "mes_login_required"
                  and not cap, (b.get("error"), tom(cap)))
            continue
        if "truy vet" in mota:
            # E166 (GS): duong phieu + DW tat (DW_READ_ENABLED=0) -> GHI CHU KHO co dinh (intent chat, source
            # truy_vet_ve_duong_cu, KHONG loi), 0 luot ra ngoai; khong con mes_chua_co_api / POST /report.
            s = json.dumps(b, ensure_ascii=False)
            check(nhan + ": ghi chu kho DW tat (khong loi, source truy_vet_ve_duong_cu, co chat_text)",
                  b.get("error") is None and (b.get("intent") or {}).get("source") == "truy_vet_ve_duong_cu"
                  and bool(b.get("chat_text")), (b.get("error"), b.get("intent")))
            check(nhan + ": 0 luot MES / ra ngoai (ke ca token dich vu)", not cap, tom(cap))
            check(nhan + ": response khong lo token", USER not in s and SVC not in s)
        elif "dem serial" not in mota:  # dem serial can Groq chon cong cu -> khong co luot MES khi khong Groq
            check(nhan + ": CO it nhat 1 luot MES (khong rong gia tao)", len(cap) >= 1, tom(cap))
        check(nhan + ": MOI luot MES (%d luot) mang Bearer <dung token>" % len(cap), all(
            c["auth"] == "Bearer " + mong for c in cap), tom(cap))
        if mong == USER:
            check(nhan + ": KHONG luot nao mang token dich vu", not any(SVC in (c["auth"] or "") for c in cap), tom(cap))

# F. luot phu bi 401 / 403 -> bo cot + notice, khong lo token, khong lui token dich vu (cau DJVN / Han)
from app.adapters import data_notes  # noqa: E402
for cau, loc in [("TMS 어제 라인별 생산량", "ko"), ("sản lượng theo line TMS hôm qua", "vi")]:
    for st in (401, 403):
        KICH["tu_choi_ghep"] = st
        code, b = hoi(cau, loc, {"mesToken": USER})
        KICH["tu_choi_ghep"] = None
        s = json.dumps(b, ensure_ascii=False)
        check("F %s | %d: 200, khong lo token, khong token dich vu" % (cau[:20], st),
              code == 200 and USER not in s and SVC not in s and not any(SVC in (c["auth"] or "") for c in CAP),
              (code, tom(CAP)))

# F2. VONG 2: token hong -> 0 luot MES; roi cau che do dich vu ngay sau khong thua huong token nguoi truoc
for cau in ("truy vết serial ABC123 TMS", "sản lượng theo line TMS hôm qua"):
    code, b = hoi(cau, "vi", {"mesToken": "hong\u200btoken"})
    check("F2 token hong | %s: 0 luot MES, khong token dich vu" % cau[:20], not CAP, tom(CAP))
    code, b = hoi(cau, "vi", {"mesToken": USER})
    code, b = hoi(cau, "vi", {})
    # B111 (doi ky vong): yeu cau khong token ngay sau yeu cau co token -> mes_login_required, 0 luot MES, khong thua
    # huong USER (truoc: truy vet mes_chua_co_api / san luong toan token dich vu)
    check("F2 sau yeu cau co token, yeu cau khong token | %s: mes_login_required, 0 luot, khong USER" % cau[:20],
          b.get("error") == "mes_login_required" and not CAP and USER not in json.dumps(b, ensure_ascii=False),
          (b.get("error"), tom(CAP)))

# G. ngu canh: yeu cau song song khong lan; het yeu cau sach; loi giua chung van ha
# BAI 54 v3 (co chu y, S2 07:31 "chua gan thi nem"): het yeu cau = CHUA KHAI -> token_nguoi_hoi nem ChuaKhaiNguoiHoi
# (v2 tra None = lui im lang ve token dich vu). "Sach" doc qua _ngoai(): "CHUA_KHAI" khi nem, gia tri khi khong.
def _ngoai(plan):
    try:
        return auth_plan.token_nguoi_hoi()
    except auth_plan.ChuaKhaiNguoiHoi:
        return "CHUA_KHAI"


async def _song_song():
    ra = {}

    async def mot(ten, tok):
        t = auth_plan.gan_nguoi_hoi({"mesToken": tok})
        try:
            await asyncio.sleep(0.01 * (3 if ten == "a" else 1))
            ra[ten] = auth_plan.token_nguoi_hoi()
        finally:
            auth_plan.ha_nguoi_hoi(t)
    await asyncio.gather(mot("a", "TOKEN-A-giaaaaaaaaaaaa"), mot("b", "TOKEN-B-giaaaaaaaaaaaa"))
    return ra, _ngoai({"filters": {}})
ra, sau = asyncio.run(_song_song())
check("G song song: a/b khong lan, sau cung sach", ra == {"a": "TOKEN-A-giaaaaaaaaaaaa", "b": "TOKEN-B-giaaaaaaaaaaaa"}
      and sau == "CHUA_KHAI", (ra, sau))
async def _task_sau_ha():
    t = auth_plan.gan_nguoi_hoi({"mesToken": "TOKEN-A-giaaaaaaaaaaaa"})
    async def con():
        await asyncio.sleep(0.05)
        return auth_plan.token_nguoi_hoi()
    task = asyncio.create_task(con())
    auth_plan.ha_nguoi_hoi(t)
    return await task, _ngoai({})
tsk, ngoai = asyncio.run(_task_sau_ha())
check("G task tao khi con ngu canh thua huong ban chup (khong doi theo luc ha)", tsk == "TOKEN-A-giaaaaaaaaaaaa" and ngoai == "CHUA_KHAI", (tsk, ngoai))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
