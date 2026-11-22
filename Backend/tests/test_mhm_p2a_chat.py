# -*- coding: utf-8 -*-
"""MHM-P2a (22/10) — luat H: viec KHONG doi duong chat -> test dau-cuoi chung minh duong chat KHONG doi.

P2a doi NGUON cot ma nha may cua cha + cot final_yn (B khai tay -> A sinh tu backup); build_core import luc chat (qua
dw_reader -> hoi_sau / truy_vet -> build_core -> mo_hinh_mien.nap_b) nen moi cau chat cham KG di qua A + B moi.

  1. POST /analyze THAT qua TestClient (app.app): "vì sao lỗi line FC01 tháng 9/2026 tăng?" -> hoi sau bang luat ->
     dw_reader.hoi_sau THAT -> hs.phan_tich THAT -> SQL walk / bang chung tren kg_edge. Chi thay ket noi kho
     (dw_reader._ket_noi -> ket noi gia ghi lai MOI cau SQL + tham so), mes_gateway.request (kiem token 200),
     dw_reader.snapshot_date, LLM / intent / bo nho. Kiem: dung 1 lan hoi_sau toi kho, co cau bang chung KG
     (kg_edge + WITH RECURSIVE), nghi pham ra bang; dau van tay (sha256) cua day cau SQL + tham so == ban do tren
     ad542f73 (truoc P2a).
  2. SQL dung canh cay KG (build_core._kg_edge_src_sql, rel 'chua') cua FAC01 / DJVN1 == ad542f73 (dau van tay).
Dau van tay chuan do bang CHINH file nay chay tren worktree ad542f73 (in ra khi IN_DAU=1).
Chay:  python tests/test_mhm_p2a_chat.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw / Redis / DB.
"""
import contextlib
import hashlib
import io
import json
import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import os as _os_ga, sys as _sys_ga  # B111-t1: helper for calling /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import _fake_selector as fs  # noqa: E402  (1B gate F: the ONE selector call of a turn is faked, the rest stays real)

PROD_TMS = "http://172.17.0.1:19083"
PROD_DJVN = "http://172.17.0.1:19084"
BASES = {"TMS": PROD_TMS, "FAC01_PROD": PROD_TMS, "DJVN": PROD_DJVN, "DJVN1_PROD": PROD_DJVN}
USER_TOK = "tokP2a-Nguoi-Hoi-41ab"
API_KEY = "khoa-thu-p2a"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
    "DW_READER_PASSWORD": "Pw!p2a#x", "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokP2a-DichVu-0000",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://p2a:x@127.0.0.1:1/khong_co",
}
POP = ("DW_READ_TIMEOUT_S", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}
os.environ.update(ENV)
for _k in POP:
    os.environ.pop(_k, None)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.adapters.dem_serial_service import FACTORY_CONFIG_PATH  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.dw import build_core as bc  # noqa: E402
from app.dw import hoi_sau as hs  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

# Dau van tay do tren ad542f73 (sun/MHM-P1-s2, truoc P2a) bang chinh file nay, IN_DAU=1
# 3.1e (CO CHU Y): re-measured with this file after the equipment catalogue SQL (thuc_the) started
# carrying workstation_name (dim_org subquery, alias d); the other 13 chat SQL are byte-identical to
# b69acb58 (diffed statement by statement), only that catalogue statement changed.
DAU_CHAT_GOC = "04e7195086ada47972a8516c38a82fa6428aaa7c4f874efebb5a19e7889dce2d"
# MHM-B1-LOC (CO CHU Y): DAU_CAY_GOC doi so voi ad542f73 vi SQL canh cay KG phan cay to chuc
# nay loc nha may (AND (x.<cot nha may con>, x.<cot nha may cha>) = (factory, factory) o moi canh,
# ke ca cay to chuc) — truoc day phan nay khong loc. Do lai bang chinh file nay, IN_DAU=1, sau sua.
# Hai nha may khac nhau vi SQL nay mang literal nha may cua DB.
DAU_CAY_GOC = {"FAC01": "9b604559038f5d03af1b6e5ef44793db69a4f972c9cda76c46b1d3558395d8ad",
               "DJVN1": "64103f492479e8df57166ea49e7024014cda264f4e3da43aed904248181995f2"}

fails = 0
total = 0


def check(name, cond, chi_tiet=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, chi_tiet)


def _is_config_call(call):
    """True when a recorded MES call is the day-start Factory Configuration read (E904).

    Entries here are plain URL strings (fake Mes.request appends the url); tuples
    (url, params, js) are accepted too."""
    if isinstance(call, str):
        url = call
    elif isinstance(call, (list, tuple)) and len(call) > 0:
        url = call[0] if isinstance(call[0], str) else (call[1] if len(call) > 1 else None)
    else:
        url = None
    return isinstance(url, str) and url.endswith(FACTORY_CONFIG_PATH)


def _mes_data_calls(calls):
    """Recorded MES calls except the day-start Factory Configuration read."""
    return [c for c in calls if not _is_config_call(c)]


def _mes_config_calls(calls):
    """Day-start Factory Configuration reads within the recorded calls (E913: at most one per turn)."""
    return [c for c in calls if _is_config_call(c)]


def dau(x):
    return hashlib.sha256(json.dumps(x, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


# ----------------------------------------------------------------------------- gia lap
class Mes:
    checks = []
    fetches = []

    @staticmethod
    async def request(method, url, *, params=None, headers=None, timeout=60, retries=3, cacheable=True, **kw):
        if url.endswith(ss.TOKEN_CHECK_PATH) and (params or {}).get("size") == 1:
            Mes.checks.append(url)
            return mes_gateway.CachedResponse(200, json.dumps(
                {"data": [{"material": {"code": "M1", "name": "m1"}, "currentQty": 1}]}))
        Mes.fetches.append(url)
        return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


class KetNoi:
    """Ket noi kho gia: ghi (sql, tham so) moi cau; tra dong theo dung cau hoi_sau sinh ra."""
    cau = []

    async def fetch(self, sql, *args):
        KetNoi.cau.append((sql, list(args)))
        if sql == hs.sql_line_nut():
            return [(50,)]
        if sql == hs.sql_cham_diem("loi"):
            return [("mau", None, None, True, 1000, 10, 1000), ("mau", None, None, False, 4000, 28, 4000),
                    ("tu", "symptom", "S1", True, 50, 5, None), ("tu", "symptom", "S1", False, 40, 4, None)]
        if sql == hs.sql_lich():
            return [(date(2026, 9, 1), True, 480, "A,B", 30, 2, 3, 12, "A", 500)]
        return []


@contextlib.asynccontextmanager
async def ket_noi_gia():
    yield KetNoi()


async def snapshot_gia(factory):
    return date(2026, 10, 3)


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


GROQ = []


async def groq_cam(payload, timeout):
    GROQ.append(payload)
    raise RuntimeError("p2a: hoi sau khong duoc goi LLM")




async def fake_none(**kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


HS_GOI = []
_HS_THAT = dw_reader.hoi_sau


async def hoi_sau_dem(*a, **kw):
    HS_GOI.append(a)
    return await _HS_THAT(*a, **kw)


REAL = {"request": mes_gateway.request, "snap": dw_reader.snapshot_date, "kn": dw_reader._ket_noi,
        "hs": dw_reader.hoi_sau, "has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async,
        "ENABLED": ts.ENABLED, "analysis": synthesis.generate_analysis,
        "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm}

try:
    mes_gateway.request = Mes.request
    dw_reader.snapshot_date = snapshot_gia
    dw_reader._ket_noi = ket_noi_gia
    dw_reader.hoi_sau = hoi_sau_dem
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = groq_cam
    # 1B: a deep-why question is routed to hoi_sau by the selector's plan (the regex route is gone); the plan a correct
    # LLM returns for this question. Everything after the call (hoi_sau_plan args, dw_reader.hoi_sau, SQL) is real.
    fs.install(lambda q: fs.data("hoi_sau", {"chi_so": "loi", "line": "FC01"},
                                 period=fs.named("tháng 9/2026", month="tháng 9", year="2026"),
                                 chi_so=["defect_count"]) if "line FC01" in q else None)
    ts.ENABLED = True
    synthesis.generate_analysis = fake_analysis
    appmod.context_manager = Ctx()
    history.record_exchange = fake_none
    llm_router.route_llm = lambda *a, **kw: "TRA LOI BANG CU GIA"

    client = TestClient(appmod.app, raise_server_exceptions=False)
    r = goi_analyze(client, json={"input": "vì sao lỗi line FC01 tháng 9/2026 tăng?",
                                  "context": {"locale": "vi", "session_id": "p2a", "factoryCode": "TMS",
                                              "mesToken": USER_TOK}},
                    headers={"Authorization": "Bearer " + API_KEY})
    body = r.json() if r.status_code == 200 else {}

    # ---- 1. duong chat toi dung nhanh KG ------------------------------------------------------------------------
    check("1 HTTP 200 (%s)" % r.status_code, r.status_code == 200)
    check("1 exactly one selector call, no other LLM call (%d)" % len(fs.CALLS), len(fs.CALLS) == 1 and not GROQ)
    check("1 dung 1 lan dw_reader.hoi_sau (FAC01, loi, FC01, 2026-09) (%s)" % HS_GOI,
          HS_GOI == [("FAC01", "loi", "FC01", None, date(2026, 9, 1), date(2026, 9, 30))])
    check("1 1 lan kiem token MES, 0 goi MES khac", len(Mes.checks) == 1 and not _mes_data_calls(Mes.fetches), (Mes.checks, Mes.fetches))
    check("1 at most 1 factory config read (%d)" % len(_mes_config_calls(Mes.fetches)),
          len(_mes_config_calls(Mes.fetches)) <= 1)
    cau = KetNoi.cau
    sqls = [c[0] for c in cau]
    check("1 dung 1 cau tim nut line trong kg_node (FAC01, FC01)",
          [c for c in cau if c[0] == hs.sql_line_nut()] == [(hs.sql_line_nut(), ["FAC01", "FC01"])])
    kg = [c for c in cau if "kg_edge" in c[0] and "WITH RECURSIVE" in c[0]]
    check("1 co dung 1 cau bang chung di tren kg_edge (walk WITH RECURSIVE) (%d)" % len(kg), len(kg) == 1)
    check("1 cau KG = hs.sql_bang_chung tu nut line 50, ky 2026-09",
          bool(kg) and kg[0][0] == hs.sql_bang_chung("FAC01", [("line", 50)], date(2026, 9, 1), date(2026, 9, 30)))
    sp = [b for b in (body.get("blocks") or []) if b.get("type") == "table" and b.get("role") == "suspects"]
    check("1 nghi pham ra bang (S1)", bool(sp) and [x["code"] for x in sp[0]["rows"]] == ["S1"],
          [b.get("title") for b in sp])
    d_chat = dau(cau)
    # MHM-P2b1 (cay Thiet bi, rel phan_loai di_walk false — S2 Q8=a): walk bang chung them DUNG MOT doan
    # " AND e.rel NOT IN ('phan_loai')" o hai nhanh de quy (xuoi / nguoc) cua cau walk; moi cau khac va moi tham so
    # y het. Doan them SINH tu B (bc.KG_WALK_BO_REL) -> bo doan do phai ra dung dau van tay ad542f73.
    loc = " AND e.rel NOT IN (%s)" % ", ".join("'%s'" % x for x in bc.KG_WALK_BO_REL) if bc.KG_WALK_BO_REL else None
    # MHM-P2b1: oracle doc thang yaml B (khong qua mo_hinh_mien / build_core): rel khai di_walk: false -> walk PHAI loc
    import yaml  # noqa: E402
    _rel_b = (yaml.safe_load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "config",
                                           "mo_hinh_mien.yaml"), encoding="utf-8"))
              .get("kg", {}).get("rel", {}))
    _bo_b = sorted(k for k, v in _rel_b.items() if (v or {}).get("di_walk") is False)
    check("1 walk loc dung rel di_walk: false cua B %s (doc thang yaml)" % _bo_b,
          _bo_b and sorted(bc.KG_WALK_BO_REL) == _bo_b and loc is not None, bc.KG_WALK_BO_REL)
    khac = [c for c in cau if loc and loc in c[0]]
    check("1 cau chat chi khac ad542f73 o loc rel walk %r: dung 1 cau (walk), 2 cho" % loc,
          loc is None or (len(khac) == 1 and khac[0][0].count(loc) == 2 and khac[0] == kg[0]), [c[0][:80] for c in khac])
    d_chat_bo_loc = dau([[c[0].replace(loc, "") if loc else c[0], c[1]] for c in cau])
    check("1 SQL kho cua cau chat (%d cau), bo loc rel walk == ad542f73 (%s)" % (len(cau), d_chat_bo_loc),
          d_chat_bo_loc == DAU_CHAT_GOC)

    # ---- 2. SQL dung canh cay KG ---------------------------------------------------------------------------------
    # MHM-P2b1: rel 'chua' nay gom ca cay Kho / Ca (B kg.rel) -> dau van tay do tren PHAN cay to chuc (8 hang dau
    # KG_TREE); MHM-B1-LOC doi co chu y dau nay (xem DAU_CAY_GOC): phan to chuc nay loc nha may, khong con
    # giong ad542f73 tung byte. SQL day du = dung phan do o DAU + canh cay moi phia sau (cay moi kiem o test_mhm_p2b1).
    _tree = bc.KG_TREE
    try:
        bc.KG_TREE = _tree[:8]
        s_tc = {f: bc._kg_edge_src_sql(f, [bc.KG_TREE_REL]) for f in ("FAC01", "DJVN1")}
    finally:
        bc.KG_TREE = _tree
    d_cay = {f: dau(s_tc[f]) for f in s_tc}
    for f in ("FAC01", "DJVN1"):
        check("2 SQL canh cay KG %s, phan cay to chuc == DAU_CAY_GOC (MHM-B1-LOC) (%s)" % (f, d_cay[f]), d_cay[f] == DAU_CAY_GOC[f])
        s_du = bc._kg_edge_src_sql(f, [bc.KG_TREE_REL])
        check("2 SQL canh cay KG %s day du = phan to chuc o dau + canh cay moi" % f,
              s_du.startswith(s_tc[f]) and len(s_du) > len(s_tc[f]) and _tree[:8] == tuple(
                  x for x in _tree if bc.KG_TREE_RELS[(x[5], x[0])] == "chua" and x[0] in {
                      "plant", "team", "group", "part", "line", "process", "work_station", "equipment"}))
    if os.environ.get("IN_DAU") == "1":
        print("DAU_CHAT", d_chat)
        print("DAU_CAY", json.dumps(d_cay))
finally:
    mes_gateway.request = REAL["request"]
    dw_reader.snapshot_date = REAL["snap"]
    dw_reader._ket_noi = REAL["kn"]
    dw_reader.hoi_sau = REAL["hs"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    synthesis.generate_analysis = REAL["analysis"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

# KHOAN-E982 V2: dong cuoi phai la verdict DAT/HONG (run_all._verdict) vi kiem E o
# tester cha doc dong cuoi va doi no bat dau bang "DAT"; khong in them dong "Passed:".
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
