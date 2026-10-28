# -*- coding: utf-8 -*-
"""MHM P4/P5 ATDD — helper DUNG CHUNG cua cac bo test_mhm_p4_* / test_mhm_p5_* chap nhan (S2 giu, Muse KHONG sua).

Dung: POST /analyze (TestClient) voi moi diem ra ngoai bi thay: Groq (LLM tool_select) = KICH BAN theo cau, MES =
may chu gia o muc dem_serial_service / oee_service._fetch_all, gio hien tai co dinh. 0 Groq / 0 MES / 0 DB / 0 Docker.

Quy uoc kich ban LLM: `LLM.dat(cau_con, json_tra)` — khi cau hoi chua `cau_con`, luot tool_select tra `json_tra`.
Day la GIA DINH ve "LLM that dien khung dung theo schema _RULES_KHUNG", khong phai oracle cua ket qua: ket qua duoc
do o ngoai quan sat (luot MES, tham so, chat_text) — xem GIOI HAN o tung bo test.
"""
import asyncio
import io
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-mhm-p4p5"
os.environ.update({
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokMhmP4P5-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://mhm:x@127.0.0.1:1/khong_co",
})

import logging  # noqa: E402

logging.disable(logging.WARNING)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import dem_serial_service as D  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.adapters.oee_service import _Rows, get_oee_service  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import thuc_the  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from _goi_analyze import TOKEN_TEST, goi_analyze  # noqa: E402

VN = timezone(timedelta(hours=7))
HOM_NAY = date(2026, 10, 21)          # thu Tu
BAY_GIO = datetime(2026, 10, 21, 15, 20, 40, tzinfo=VN)
LICH_PATH = "/work-calendar/search"

# may EOLE 1 (ten chung, khong phai du lieu that)
DM = [{"equipment_code": "TMS-050-0001", "equipment_name": "EOLE 1", "equipment_class_name": "EOL Tester",
       "line_id": 1, "state": "RUNNING"}]
CONG_DOAN = {"TMS-050-0001": {"process_id": 90, "so_may": 1}}
PROC_THEO_PK = {"FAC01-90": "EOLE1"}

DAT = 0
HONG = 0
LOI = []


def check(ten, dieu_kien, got=None):
    global DAT, HONG
    if dieu_kien:
        DAT += 1
    else:
        HONG += 1
        LOI.append(ten)
        print("SAI ", ten, "" if got is None else "-> %r" % (str(got)[:600],))


def ket(ten_bo):
    """Dong cuoi mau: DAT|HONG — n loi. Thoat != 0 khi co loi."""
    print("%s — %d loi (%d ca)" % ("DAT" if not HONG else "HONG", HONG, DAT + HONG))
    sys.exit(1 if HONG else 0)


def vn_dt(hhmm, ngay=HOM_NAY, giay=0):
    return datetime(ngay.year, ngay.month, ngay.day, int(hhmm[:2]), int(hhmm[3:5]), giay, tzinfo=VN)


def utc_str(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000Z")


def hang_quet(dt, serial, proc="EOLE1"):
    """Mot dong production-result (gio quet) — serial la ma gia."""
    return {"factoryCode": "FAC01", "process": proc, "serialQty": 1, "productionTime": utc_str(dt),
            "actualDate": dt.date().isoformat(), "serialNo": serial}


def lich_hang(ca, tu, den, ngay=HOM_NAY, line="L01"):
    """Mot dong /work-calendar/search gia (cung dang test_b99_tester.seg)."""
    bd, kt = vn_dt(tu, ngay).astimezone(timezone.utc), vn_dt(den, ngay).astimezone(timezone.utc)
    if kt <= bd:
        kt += timedelta(days=1)
    return {"workDate": ngay.isoformat(), "state": "RUNNING",
            "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}},
            "shift": {"code": "D00" + ca[-1], "name": ca},
            "startDateTime": bd.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "endDateTime": kt.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": bd.strftime("%H:%M:%S"), "endTime": kt.strftime("%H:%M:%S"),
            "workTime": (kt - bd).total_seconds() / 60}


class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))

    async def delete(self, key):
        self.store.pop(key, None)


class Ctx:
    """Ngu canh phien co trang thai: get_context tra ban sao kho theo session_id; update_context gop vao kho va ghi lai
    (CAP). Ngu canh luot truoc (last_tool, last_time_from...) do test gan bang Ctx.gan — he thong that luu qua
    extract_and_save_context (can DB) nen khong mo phong o day; moi khoa HE THONG TU GHI qua update_context thi duoc giu."""
    KHO = {}
    CAP = []

    @classmethod
    def gan(cls, sid, d):
        cls.KHO[sid] = dict(d)

    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return json.loads(json.dumps(Ctx.KHO.get(session_id, {}), default=str))

    async def update_context(self, session_id, updates=None, *a, **kw):
        Ctx.CAP.append((session_id, json.loads(json.dumps(updates or {}, default=str))))
        Ctx.KHO.setdefault(session_id, {}).update(updates or {})
        return True

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


class LLM:
    """Kich ban cho luot tool_select. Khong khop kich ban nao -> nem loi (he thong ro duong du phong, nhu LLM chet)."""
    KB = []
    LUOT = []

    @classmethod
    def dat(cls, cau_con, json_tra):
        cls.KB.append((cau_con.lower(), json_tra))

    @classmethod
    def xoa(cls):
        cls.KB.clear()
        cls.LUOT.clear()

    @classmethod
    async def chat(cls, payload, timeout=None, *a, **kw):
        txt = json.dumps(payload, ensure_ascii=False).lower()
        cls.LUOT.append(txt[:80])
        for cau_con, tra in cls.KB:
            if cau_con in txt:
                # Wrap the scripted tool JSON as a real Groq envelope, so
                # product code only ever parses choices[0].message.content.
                content = tra if isinstance(tra, str) else json.dumps(tra, ensure_ascii=False)
                return {"choices": [{"message": {"content": content}}]}
        raise RuntimeError("mhm-p4p5: khong co kich ban LLM cho luot nay")


class Mes:
    """MES gia: ghi moi luot qua _fetch_all (lich ca + quet). lich = list dong /work-calendar/search; quet = list dong."""
    calls = []
    lich = []
    quet = []
    lich_loi = None
    now = BAY_GIO


async def _fetch(self_unused, factory, path, params, token=None):
    Mes.calls.append((path, dict(params)))
    if path == LICH_PATH:
        if Mes.lich_loi:
            raise Mes.lich_loi
        return _Rows(r for r in Mes.lich if params["from"] <= r["workDate"] <= params["to"])
    proc = PROC_THEO_PK.get(params.get("processPks"))
    return _Rows(r for r in Mes.quet
                 if (proc is None or r["process"] == proc) and params["from"] <= r.get("actualDate", params["to"]) <= params["to"])


async def _mes_request(method, url, **kw):
    path = str(url).split("/api/rest/v1/")[-1]
    Mes.calls.append((path, dict(kw.get("params") or {})))
    return mes_gateway.CachedResponse(200, json.dumps({"data": {"content": [], "totalPages": 1, "totalElements": 0}}))


async def _dm(fac):
    return [dict(x, factory="FAC01") for x in DM]


async def _cd(fac, ma):
    return CONG_DOAN.get(ma)


async def _quyen(fac, args=None):
    return []


async def _ng(*a, **kw):
    return None


def khoi_tao():
    svc = get_oee_service()
    svc._fetch_all = lambda factory, path, params, token=None: _fetch(None, factory, path, params, token)
    D._cong_doan = _cd
    thuc_the.nap_danh_muc_may, thuc_the.nha_may_co_quyen = _dm, _quyen
    gio_vn.bay_gio = lambda now=None: Mes.now
    gio_vn.hom_nay = lambda *a, **k: Mes.now.astimezone(VN).date()
    mes_gateway.request = _mes_request
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = LLM.chat
    ts.ENABLED = True

    async def intent(query):
        return {"intent": "statistic", "source": "mhm-p4p5"}

    async def pt(**kw):
        return "nhan xet gia"

    appmod.intent_parser.parse = intent
    appmod.context_manager = Ctx()
    history.record_exchange = _ng
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
    synthesis.generate_analysis = pt
    fc = FakeCache()
    redis_cache.cache.get, redis_cache.cache.set, redis_cache.cache.delete = fc.get, fc.set, fc.delete
    return TestClient(appmod.app, raise_server_exceptions=False), fc


_CLIENT = [None, None]
_SID = [0]


def hoi(cau, loc="vi", fac="TMS", khung=None, ngu_canh=None, sid=None):
    """POST /analyze mot cau. khung: gia tri HIEU_CAU_KHUNG (None = de nguyen = tat). Tra dict: status, body, text,
    mes (list (path, params)), llm (so luot LLM)."""
    if _CLIENT[0] is None:
        _CLIENT[0], _CLIENT[1] = khoi_tao()
    client, fc = _CLIENT
    fc.store.clear()
    Mes.calls.clear()
    LLM.LUOT.clear()
    Ctx.CAP.clear()
    _SID[0] += 1
    sid = sid or "mhm-p4p5-%d" % _SID[0]
    ctx = {"locale": loc, "session_id": sid, "factoryCode": fac, "mesToken": TOKEN_TEST}
    ctx.update(ngu_canh or {})
    if khung is None:
        os.environ.pop("HIEU_CAU_KHUNG", None)
    else:
        os.environ["HIEU_CAU_KHUNG"] = khung
    r = goi_analyze(client, "/analyze", json={"input": cau, "context": ctx}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        body = r.json()
    except Exception:
        body = {}
    text = " ".join(str(body.get(k) or "") for k in ("chat_text", "analysis_text", "answer", "message"))
    return {"status": r.status_code, "body": body, "text": text, "mes": list(Mes.calls), "llm": len(LLM.LUOT), "sid": sid,
            "luu": [u for s_, u in Ctx.CAP if s_ == sid]}


def luot_quet(res):
    return [(p, q) for p, q in res["mes"] if p != LICH_PATH]


def luot_lich(res):
    return [(p, q) for p, q in res["mes"] if p == LICH_PATH]


def dat_mes(lich=None, quet=None, now=BAY_GIO, lich_loi=None):
    Mes.lich, Mes.quet, Mes.now, Mes.lich_loi = list(lich or []), list(quet or []), now, lich_loi
