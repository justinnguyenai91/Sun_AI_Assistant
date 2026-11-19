# -*- coding: utf-8 -*-
"""HOA-e470fff — sun-tester (doc lap). Ca KHAC ca coder (test_hoa_e470fff.py): 1 dong / 0 dong x vi/en/ko/ngon la,
mes_du_lieu_hong + mes_http_error + mes_unreachable di tu /analyze that vao bo cham run_eval, vong import 2 chieu,
quet moi chuoi cau "da lay N dong" ngoai khung_tra_loi, e2e: cau chat -> /analyze -> cau toi thieu / ma loi.
Khung /analyze (TestClient, Groq / MES / DB gia, SQLite bo nho) lay NGUYEN VAN tu test_b106_tester3.py.
0 Groq / 0 MES. Chay tu Backend: ../.venv/bin/python tests/test_hoa_e470fff_tester.py
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import copy
import io
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import asynccontextmanager

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
LA_CON = os.environ.get("HOAT_CON") == "1"

API_KEY = "khoa-b106-tester3"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1", "DJVN": "http://127.0.0.1:1",
                                         "FAC01_CLOUD": "http://127.0.0.1:1", "DJVN1_CLOUD": "http://127.0.0.1:1"}),
    "EXTERNAL_API_BASE_URL": "http://127.0.0.1:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-hoat-DICHVU", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://hoat:x@127.0.0.1:1/khong_co",
}
os.environ.update(ENV)
for _k in ("MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN", "MES_FACTORY_API_CODES",
           "KIEM_SO_CHAN"):
    os.environ.pop(_k, None)
logging.disable(logging.CRITICAL)

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app import app as A  # noqa: E402
from app import chong_gui_dup as CGD  # noqa: E402
from app import history as H  # noqa: E402
from app import response_blocks as RB  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.adapters import mes_token as MT  # noqa: E402
from app.ai import groq_keys, llm_router, query_rewriter, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.models import database as DBMOD  # noqa: E402
from app.models.conversation import Base, Conversation, Message  # noqa: E402
from app.planner import time_expressions as TE  # noqa: E402
from app.planner import tool_selector as TS  # noqa: E402

fails, total = 0, 0
SAI_DS = []


def check(ten, ok, got=None):
    global fails, total
    total += 1
    if not ok:
        fails += 1
        SAI_DS.append(ten)
        print("SAI " + ten + ("" if got is None else " =>> %s" % (repr(got)[:400],)))


# ================================================================== DB SQLite trong bo nho (SQL that)
ENGINE = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
Base.metadata.create_all(ENGINE)


class PhienAsync:
    """Lop async mong quanh Session dong bo: history.* chi dung execute / add / flush / commit / rollback / delete."""

    def __init__(self, s):
        self.s = s

    async def execute(self, stmt, *a, **k):
        return self.s.execute(stmt, *a, **k)

    def add(self, o):
        self.s.add(o)

    async def flush(self):
        self.s.flush()

    async def commit(self):
        self.s.commit()

    async def rollback(self):
        self.s.rollback()

    async def delete(self, o):
        self.s.delete(o)

    async def close(self):
        self.s.close()


@asynccontextmanager
async def phien_db():
    s = Session(ENGINE, expire_on_commit=False)
    try:
        yield PhienAsync(s)
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def tin_assistant(sid):
    with Session(ENGINE) as s:
        c = s.query(Conversation).filter(Conversation.session_id == sid).first()
        if c is None:
            return []
        return [(m.content, m.response_json) for m in
                s.query(Message).filter(Message.conversation_id == c.id, Message.role == "assistant")
                .order_by(Message.id).all()]


def luu_tin_cu(sid, user, conv_loc, content, response_json):
    """Mot cuoc tro chuyen co SAN mot cap tin (luu truoc ban sua)."""
    with Session(ENGINE) as s:
        c = Conversation(session_id=sid, user_id=user, factory_code="TMS", locale=conv_loc)
        s.add(c)
        s.flush()
        s.add(Message(conversation_id=c.id, role="user", content="câu cũ", request_id="rq-" + sid))
        s.add(Message(conversation_id=c.id, role="assistant", content=content, response_json=response_json,
                      request_id="rq-" + sid))
        s.commit()


# ================================================================== gia
HOM_NAY = TE.today_vn().isoformat()
DEM = {"groq_khac": 0, "mes": 0, "route": 0, "planner": 0}
CAU_HINH = {"plan": None, "chon_429": False, "llm": "Xin chào, mình là Sun.", "planner": "rows", "rows": None,
            "tom_tat_hong": False}


class Qua429(RuntimeError):
    pass


async def groq_chat_async(payload, timeout=None):
    msgs = payload.get("messages") or []
    if msgs and "CONG CU:" in str(msgs[0].get("content")):
        if CAU_HINH["chon_429"] or CAU_HINH["plan"] is None:
            raise Qua429("Groq that bai tren moi key: Groq HTTP 429: rate_limit_exceeded")
        return {"choices": [{"message": {"content": json.dumps(CAU_HINH["plan"])}}]}
    DEM["groq_khac"] += 1
    raise Qua429("Groq that bai tren moi key: Groq HTTP 429: rate_limit_exceeded")


def groq_chat_sync(payload, timeout=60.0):
    DEM["groq_khac"] += 1
    raise Qua429("Groq that bai tren moi key: Groq HTTP 429: rate_limit_exceeded")


def fake_route(messages, *a, **k):
    DEM["route"] += 1
    v = CAU_HINH["llm"]
    if isinstance(v, BaseException):
        raise v
    return v


async def fake_analysis(**kw):
    return ""


async def fake_about(*a, **kw):
    return ""


async def fake_intent(q):
    return {"intent": "statistic", "source": "hoat"}


async def fake_rewrite(user_input, saved_ctx, locale="vi", **kw):
    return {"rewritten": user_input, "is_followup": False, "kind": "data_query"}


async def fake_mes(method, url, *a, **kw):
    DEM["mes"] += 1
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


class Ctx:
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

    async def recent_messages(self, *a, **kw):
        return []


ROWS_MAC_DINH = [{"lineCode": "L1", "totalActualQty": 120}, {"lineCode": "L2", "totalActualQty": 80},
                 {"lineCode": "L3", "totalActualQty": 999999}]


class Planner:
    @staticmethod
    async def execute(request):
        if CAU_HINH["planner"] == "loi":
            raise httpx.ConnectError("hoat: MES gia khong toi duoc")
        dec = {"entity": "production", "action": "statistic", "group_by": ["line"], "order_by": None, "limit": None,
               "metrics": None, "template_id": "x", "adapter": "x", "viz": "table",
               "filters": {"factoryCode": "TMS", "from": HOM_NAY, "to": HOM_NAY}}
        data = [] if CAU_HINH["planner"] == "rong" else copy.deepcopy(CAU_HINH["rows"] or ROWS_MAC_DINH)
        return {"data": data, "count": len(data), "_execution_plan": dec, "_semantic_plan": None}


class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return copy.deepcopy(self.store.get(key))

    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False, default=str))

    async def delete(self, key):
        self.store.pop(key, None)


FC = FakeCache()
RC = redis_cache.cache
# HOA-e470fff: diem bom loi "tom tat du phong hong" doi sang diem TUONG UNG moi. Truoc: app._tom_tat_du_phong (bi BAI 49
# e2fa59c3 xoa: `git show e2fa59c3 -- Backend/app/app.py` co `-def _tom_tat_du_phong`). Nay app.py goi
# khung_tra_loi.cau_du_phong (import tai cho goi, app.py ~4503: `from app.ai.khung_tra_loi import cau_du_phong`) nen
# thay thuoc tinh cua module khung_tra_loi la bom dung diem do. Hanh vi giu nguyen: tom tat hong -> app nuot loi, de
# analysis_text rong -> response_blocks.bao_dam_co_chu dung cau toi thieu.
from app.ai import khung_tra_loi as KTL  # noqa: E402

_TOM_TAT_THAT = KTL.cau_du_phong


def _tom_tat(*a, **k):
    if CAU_HINH["tom_tat_hong"]:
        raise ValueError("hoat: tom tat du phong hong")
    return _TOM_TAT_THAT(*a, **k)


def cai_gia():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = groq_chat_async
    groq_keys.chat_sync = groq_chat_sync
    TS.ENABLED = True
    A.intent_parser.parse = fake_intent
    A.context_manager = Ctx()
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    synthesis.answer_about_result = fake_about
    query_rewriter.rewrite_query = fake_rewrite
    mes_gateway.request = fake_mes
    A.planner = Planner
    KTL.cau_du_phong = _tom_tat
    DBMOD.get_db_session = phien_db
    RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete


cai_gia()
CL = TestClient(A.app, raise_server_exceptions=False)
_SO = [0]
LOCS = ("vi", "en", "ko")


def hoi(cau, loc, plan=None, nha_may="TMS", llm="Xin chào, mình là Sun.", planner="rows", chon_429=False,
        tom_tat_hong=False, user=None, them=None):
    _SO[0] += 1
    sid = "hoat-%d" % _SO[0]
    user = user or "u%d@hoat" % _SO[0]
    CAU_HINH.update(plan=plan, llm=llm, planner=planner, chon_429=chon_429, tom_tat_hong=tom_tat_hong)
    DEM.update(mes=0, route=0, planner=0)
    FC.store.clear()
    ctx = {"locale": loc, "session_id": sid, "userId": user}
    if nha_may:
        ctx["factoryCode"] = nha_may
    ctx.update(them or {})
    r = goi_analyze(CL, "/analyze", json={"input": cau, "context": {"mesToken": "token-test-b111-gia", **(ctx or {})}}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        j = r.json()
    except Exception:  # noqa: BLE001
        j = {}
    return r.status_code, j, sid, user

def fe_chi_text(bl):
    """FE MES hien tai: chi ve `text`, bo qua moi khoi khac."""
    return "\n".join(str(b.get("content") or "").strip() for b in (bl or [])
                     if isinstance(b, dict) and b.get("type") == "text" and str(b.get("content") or "").strip())



def gon(s):
    return " ".join(str(s or "").split())


def bang_cua(bl):
    return [b for b in (bl or []) if isinstance(b, dict) and b.get("type") == "table"]


def so_dong_bang(bl):
    return sum(len(b.get("rows") or []) for b in bang_cua(bl))





# ================================================================== phan them cua sun-tester
import ast  # noqa: E402
from app.adapters import errors as ERR  # noqa: E402
from app.ai import khung_tra_loi as KTL  # noqa: E402

sys.path.insert(0, os.path.join(HERE, "eval"))
import run_eval as RE  # noqa: E402

_PLANNER_THAT = Planner


class PlannerMoRong:
    """Them 3 kieu loi MES ma khung tester3 chua co: MES 200 nhung du lieu hong, MES 500, MES 599 (proxy)."""

    @staticmethod
    async def execute(request):
        DEM["planner"] += 1
        kieu = CAU_HINH["planner"]
        if kieu == "mes_hong":
            raise mes_gateway.loi_khong_doc_duoc("http://127.0.0.1:1/api/x?token=BIMAT", "GET", 200)
        if kieu == "mes_500":
            raise mes_gateway.loi_http(500, "http://127.0.0.1:1/api/x?token=BIMAT", "GET")
        if kieu == "mes_599":
            raise mes_gateway.loi_http(599, "http://127.0.0.1:1/api/x", "GET")
        return await _PLANNER_THAT.execute(request)


A.planner = PlannerMoRong

# oracle tu viet (khong doc bang mau cua coder)
MAU_1 = {"vi": "Đã lấy 1 dòng dữ liệu.", "en": "Fetched 1 rows of data.", "ko": "데이터 1행을 가져왔습니다."}
MAU_0 = {"vi": "Không có dòng dữ liệu nào cho câu hỏi này.", "en": "No data rows for this question.",
         "ko": "이 질문에 해당하는 데이터 행이 없습니다."}
ROW1 = [{"lineCode": "L9", "totalActualQty": 7}]
# E637: the old plan below (SL_T, kept only for the T5 reverse case) is a legacy
# plan with no khung: kiem_khung returns None for it, so /analyze asks the
# period back and the planner (fake MES) is never called. The fake LLM answer
# must instead be a REAL ticket with a stated period IN THE QUESTION, the
# plan_ton_ky9 pattern: _check_time_frame drops a bare "hom nay/today" ngay_ten
# but keeps a named month, so the stated period is September in each locale.
SL_T = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}
KY = {"vi": "tháng 9", "en": "September", "ko": "9\uc6d4", "fr": "September", "ja": "September"}
CAU = {"vi": "sản lượng tháng 9 theo line ở TMS", "en": "show me the output in September by line at TMS",
       "ko": "9\uc6d4 TMS \ub77c\uc778\ubcc4 \uc0dd\uc0b0\ub7c9\uc744 \ubcf4\uc5ec4 \uc8fc\uc138\uc694", "fr": "show me the output in September by line at TMS",
       "ja": "show me the output in September by line at TMS"}


def ticket_that(loc):
    """Real ticket for one locale: san_luong + the stated September period."""
    ky = KY[loc]
    return {"loai_cau": "du_lieu", "cong_cu": "san_luong", "chi_so": [],
            "thoi_gian": {"kieu": "ngay_ten", "nguyen_van": ky, "thang_nguyen_van": ky}}

# ---- T1 e2e: cau chat -> /analyze -> cau toi thieu, 1 dong (HOA viet 3 dong), 3 ngon
_lap_that, _ct_that = KTL.lap_payload, KTL.cau_toi_thieu


def _lap_hong(payload):
    raise ValueError("hoat: khung hong")


KTL.lap_payload = _lap_hong
try:
    for loc in ("vi", "en", "ko"):
        ma, j, sid, u = hoi(CAU[loc], loc, plan=ticket_that(loc), tom_tat_hong=True, llm="", planner="rows")
        # planner "rows" dung ROWS_MAC_DINH; ep 1 dong qua CAU_HINH["rows"]
        CAU_HINH["rows"] = ROW1
        ma, j, sid, u = hoi(CAU[loc], loc, plan=ticket_that(loc), tom_tat_hong=True, llm="", planner="rows")
        CAU_HINH["rows"] = ROW1
        ma, j, sid, u = hoi(CAU[loc], loc, plan=ticket_that(loc), tom_tat_hong=True, llm="", planner="rows")
        bl = j.get("blocks")
        check("T1 e2e 1 dong [%s]: 200" % loc, ma == 200, ma)
        check("T1 e2e 1 dong [%s]: chu = %r" % (loc, MAU_1[loc]), fe_chi_text(bl) == MAU_1[loc], fe_chi_text(bl))
        check("T1 e2e 1 dong [%s]: bang con 1 dong (khong giau so)" % loc, so_dong_bang(bl) == 1, so_dong_bang(bl))
    CAU_HINH["rows"] = None
    # ---- T2 0 dong: planner tra rong
    for loc in ("vi", "en", "ko"):
        ma, j, sid, u = hoi(CAU[loc], loc, plan=ticket_that(loc), tom_tat_hong=True, llm="", planner="rong")
        t = fe_chi_text(j.get("blocks"))
        check("T2 e2e 0 dong [%s]: 200 va co chu" % loc, ma == 200 and bool(t.strip()), (ma, t))
        check("T2 e2e 0 dong [%s]: khong noi 'da lay N dong' sai (N>0)" % loc,
              MAU_1[loc].split("1")[0] not in t or "0" in t or t == MAU_0[loc], t)
    # ---- T3 ngon la (fr, ja) -> luat C24L: en
    for loc in ("fr", "ja"):
        CAU_HINH["rows"] = ROW1
        ma, j, sid, u = hoi(CAU[loc], loc, plan=ticket_that(loc), tom_tat_hong=True, llm="", planner="rows")
        t = fe_chi_text(j.get("blocks"))
        check("T3 e2e ngon la [%s] -> cau toi thieu tieng Anh" % loc, ma == 200 and t == MAU_1["en"], t)
    CAU_HINH["rows"] = None
finally:
    KTL.lap_payload, KTL.cau_toi_thieu = _lap_that, _ct_that

# ---- T4 ham truc tiep: dau vao la cua so_dong (khong phai int hop le)
for loc in ("vi", "en", "ko"):
    check("T4 cau_toi_thieu(None,%s) = khong co dong" % loc, KTL.cau_toi_thieu(None, loc) == MAU_0[loc], KTL.cau_toi_thieu(None, loc))
    check("T4 cau_toi_thieu(0,%s) = khong co dong" % loc, KTL.cau_toi_thieu(0, loc) == MAU_0[loc])
    check("T4 cau_toi_thieu(1,%s)" % loc, KTL.cau_toi_thieu(1, loc) == MAU_1[loc], KTL.cau_toi_thieu(1, loc))
    check("T4 cau_toi_thieu(100000,%s) co so day du" % loc, "100000" in KTL.cau_toi_thieu(100000, loc))
for loc, mong in ((None, "vi"), (123, "vi"), ("ko_KR", "ko"), ("EN-us", "en")):
    got = an = None
    try:
        got = KTL.cau_toi_thieu(2, loc)
    except Exception as e:  # noqa: BLE001
        got = "NEM %s" % type(e).__name__
    check("T4 locale %r khong nem, ngon dung" % (loc,), got == KTL.cau_toi_thieu(2, mong), got)

# ---- T5 e2e: ba ma loi MES di tu /analyze that vao bo cham run_eval
for kieu, mong_ma in (("mes_hong", ERR.MES_DU_LIEU_HONG), ("mes_500", ERR.MES_HTTP_ERROR),
                      ("loi", ERR.MES_UNREACHABLE), ("mes_599", ERR.MES_HTTP_ERROR)):
    for loc in ("vi", "en", "ko"):
        ma, j, sid, u = hoi(CAU[loc], loc, plan=ticket_that(loc), planner=kieu)
        check("T5 %s [%s]: 200 va error=%s" % (kieu, loc, mong_ma), ma == 200 and j.get("error") == mong_ma, (ma, j.get("error")))
        check("T5 %s [%s]: planner (MES gia) duoc goi dung 1 lan" % (kieu, loc), DEM["planner"] == 1, DEM["planner"])
        lm = RE.loi_mes(j)
        check("T5 %s [%s]: bo cham run_eval.loi_mes nhan ra loi MES" % (kieu, loc), lm is not None and lm["error"] == mong_ma, lm)
        raw = json.dumps(j, ensure_ascii=False)
        check("T5 %s [%s]: khong lo token / URL" % (kieu, loc), "BIMAT" not in raw and "127.0.0.1" not in raw, raw[:200])
        check("T5 %s [%s]: payload co chu cho nguoi dung" % (kieu, loc), bool(fe_chi_text(j.get("blocks")).strip()), j.get("blocks"))
        if kieu == "mes_599":
            pl = RE.phan_loai_thieu(j, [], [])
            check("T5 599 proxy -> co missing (bo cham van nhan 599 sau khi doi nguon)", pl["missing"] is True, pl)
        if kieu == "mes_hong":
            pl = RE.phan_loai_thieu(j, [], [])
            check("T5 du lieu hong KHONG bi coi la missing 599", pl["missing"] is False and pl["mes_loi"] is not None, pl)

# ---- T5 nguoc: phieu khong ky (ke hoach cu SL_T, khong khung) -> hoi lai ky, KHONG goi MES, error None
for loc in ("vi", "en", "ko"):
    ma, j, sid, u = hoi(CAU[loc], loc, plan=SL_T, planner="mes_500")
    check("T5 nguoc khong ky [%s]: 200, hoi lai ky" % loc, ma == 200 and j.get("needs_period") is True, (ma, j.get("needs_period")))
    check("T5 nguoc khong ky [%s]: khong goi MES" % loc, DEM["planner"] == 0, DEM["planner"])
    check("T5 nguoc khong ky [%s]: error None" % loc, j.get("error") is None, j.get("error"))

# ---- T6 moi ma `error` app.py co the tra voi tien to mes_ thuoc tap chung HOAC la loi token / cau hinh da biet
src = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
ma_app = set()
for n in ast.walk(ast.parse(src)):
    if isinstance(n, ast.Dict):
        for k, v in zip(n.keys, n.values):
            if isinstance(k, ast.Constant) and k.value == "error":
                for x in ast.walk(v):
                    if isinstance(x, ast.Constant) and isinstance(x.value, str) and x.value.startswith("mes_"):
                        ma_app.add(x.value)
                    # BAI 56 v5 (gop): app.py dung hang errors.* (ke ca NO_PERMISSION) — gom theo GIA TRI tien to mes_,
                    # dung pham vi ten test "ma mes_*", khong them tay ma ngoai tien to
                    if isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) and x.value.id == "errors":
                        v_ = getattr(ERR, x.attr)
                        if isinstance(v_, str) and v_.startswith("mes_"):
                            ma_app.add(v_)
khong_thuoc = ma_app - ERR.MA_MES_KHONG_TRA_DU_LIEU
# tap "khong phai loi moi truong" khai MOT cho o errors.py (token / cau hinh / Sun chua co API) — khong viet tay o day
check("T6 ma mes_* app.py tra ngoai tap chung chi thuoc errors.MA_MES_KHONG_PHAI_LOI_MOI_TRUONG",
      khong_thuoc <= set(ERR.MA_MES_KHONG_PHAI_LOI_MOI_TRUONG), khong_thuoc)

# ---- T7 cham eval khong con danh sach ma lieu viet tay: moi dau hieu "mes_*" trong run_eval.py chi o chu thich / docstring
sr = open(os.path.join(HERE, "eval", "run_eval.py"), encoding="utf-8").read()
tho = [(n.lineno, n.value) for n in ast.walk(ast.parse(sr)) if isinstance(n, ast.Constant) and isinstance(n.value, str)
       and n.value in ("mes_http_error", "mes_unreachable", "mes_du_lieu_hong")]
check("T7 run_eval.py khong so sanh voi chuoi ma loi MES viet tay (dung ERR.MES_*)", not tho, tho)

# ---- T8 moi noi trong app/ dung cau "Da lay N dong" cho nguoi dung: chi khung_tra_loi
DAU = ("Đã lấy %d", "Fetched %d", "데이터 %d행")
lac = []
for goc, _d, fs in os.walk(os.path.join(BACKEND, "app")):
    for fn in fs:
        if fn.endswith(".py"):
            p = os.path.join(goc, fn)
            for n in ast.walk(ast.parse(open(p, encoding="utf-8").read())):
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and any(k in n.value for k in DAU):
                    lac.append((os.path.relpath(p, BACKEND), n.lineno))
check("T8 cau 'da lay N dong' chi nam o khung_tra_loi", all(f.endswith("khung_tra_loi.py") for f, _ in lac), lac)

# ---- T9 vong import 2 chieu, tien trinh sach, ca khi nap truoc app.app
for thu_tu in ("import app.response_blocks", "import app.ai.khung_tra_loi", "import app.ai.khung_tra_loi as k; k.cau_du_phong([{'a': 1}], None, 'en')",
               "import app.app"):
    r = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, %r); %s" % (BACKEND, thu_tu)],
                       capture_output=True, text=True, env=dict(os.environ))
    check("T9 nap sach %r khong vong" % thu_tu[:50], r.returncode == 0, r.stderr[-200:])

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
