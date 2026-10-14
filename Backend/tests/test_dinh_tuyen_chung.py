# -*- coding: utf-8 -*-
"""B65-4 luot 1 — mot ham dinh tuyen (planner/dinh_tuyen.py): bo chon da quyet thi regex khong duoc de.

A. dinh_tuyen thuan: kind hop le -> tuyen = kind, KHONG goi du_phong; None / kind la / JSON la -> du_phong;
   du_phong thieu / nem loi / tra rac -> tuyen None, khong nem loi; cau rong / ky tu dac biet / surrogate.
   gop_y chi khi about_result + cau khong hoi so. BANG_UU_TIEN co R0/E1/E2, moi muc co ly do + viec goc.
B. chon=None: _dinh_tuyen_du_phong ra DUNG tuyen + nguon nhu ba cong regex cua 12273de (ban chep lai o day)
   tren luoi cau x rewrite_meta x needs_rewriter_ok x strength.
C. E2 thu hep (tool_selector.select, Groq gia): about_result chi bi ha khi cau neu thuc the khac last_entity hoac
   moc thoi gian (khac 'now') khac ky ngu canh. _RULES co dong gop y / phan bien.
D. Qua /analyze (Groq / planner / Redis gia): 3 tin 13/10 + "theo model thi sao?" (E1) + "cam on nhe" + chon None;
   chat -> 0 luot planner; about_result -> bang cu (khong bang -> chat); log [GopY]; intent.tuyen.
E. Grep gac: regex cu chi trong ham du phong; _names_data( chi o E2; ep_doi_chieu( mot cho.

Chay:  python tests/test_dinh_tuyen_chung.py   (tu thu muc Backend). Khong goi Groq / MES / Redis / DB that.
"""
import asyncio
import copy
import io
import json
import logging
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b65-4"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB65-4-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b654:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import dinh_tuyen as dt  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


TIN_1 = "tình hình sản xuất hôm nay"
TIN_2 = "Sao bạn lại phán định KPI khi đang diễn ra sản xuất ?"
TIN_3 = "Thống kê theo model đi"


# ============================================================================ A. dinh_tuyen thuan
def phan_a():
    goi = []

    def dp(cau, nc):
        goi.append(cau)
        return {"tuyen": "data", "ly_do": "x"}

    for k in ("data", "about_result", "chat", " CHAT ", "About_Result"):
        goi.clear()
        r = dt.dinh_tuyen(TIN_2, {"kind": k}, {}, dp)
        check("A1 kind %r -> tuyen %s, khong goi du phong" % (k, k.strip().lower()),
              r["tuyen"] == k.strip().lower() and not goi and r["ly_do"].startswith("bo_chon"))
    for chon in (None, {}, {"kind": None}, {"kind": "query"}, {"kind": 3}, {"kind": ["chat"]}, "chat", 5, [],
                 {"tool": "san_luong"}):
        goi.clear()
        r = dt.dinh_tuyen(TIN_2, chon, {}, dp)
        check("A2 chon %r -> du phong" % (chon,), r["tuyen"] == "data" and goi == [TIN_2]
              and r["ly_do"].startswith("du_phong"))

    def dp_loi(cau, nc):
        raise ValueError("hong")

    for f, ten in ((None, "thieu"), (dp_loi, "loi"), (lambda c, n: "data", "chuoi"),
                   (lambda c, n: {"tuyen": "planner"}, "tuyen la"), (lambda c, n: None, "None"), ("x", "khong goi duoc")):
        r = dt.dinh_tuyen("abc", None, None, f)
        check("A3 du phong %s -> tuyen None, khong nem loi" % ten, isinstance(r, dict) and r["tuyen"] is None)
    for cau in ("", "   ", "???!!!", "\x00\x07", "\ud800abc", None, 123, "a" * 20000, "🙂🙂"):
        try:
            r = dt.dinh_tuyen(cau, None, None, appmod._dinh_tuyen_du_phong)
            r2 = dt.dinh_tuyen(cau, {"kind": "about_result"}, None, None)
            check("A4 cau %r -> khong nem loi" % (str(cau)[:12],), r["tuyen"] in dt.TUYEN + (None,)
                  and r2["tuyen"] == "about_result")
        except Exception as e:  # noqa: BLE001
            check("A4 cau %r nem %s" % (str(cau)[:12], type(e).__name__), False)
    # ngu canh thieu khoa / None / sai kieu
    for nc in (None, {}, {"rewrite_meta": "x"}, {"rewrite_meta": {"kind": None}}, [], "abc"):
        r = dt.dinh_tuyen("cảm ơn nhé", None, nc, appmod._dinh_tuyen_du_phong)
        check("A5 ngu canh %r -> khong nem loi" % (nc,), r["tuyen"] in dt.TUYEN + (None,))
    # gop y: about_result tu cau khong hoi so
    check("A6 tin 13/10 la gop y", dt.dinh_tuyen(TIN_2, {"kind": "about_result"})["gop_y"] is True)
    for c in ("bao nhiêu % là lỗi?", "line nào thấp nhất?", "tính giúp tỷ trọng", "how many lines?",
              "có 3 line thôi à", "tổng là bao nhiêu"):
        check("A7 hoi so khong phai gop y: %s" % c, dt.dinh_tuyen(c, {"kind": "about_result"})["gop_y"] is False)
    check("A8 chat khong gop y", dt.dinh_tuyen(TIN_2, {"kind": "chat"})["gop_y"] is False)
    check("A9 hoi_so cau rong / None -> True (khong ghi)", dt.hoi_so("") and dt.hoi_so(None))
    # ReDoS: regex hoi so / tro bang cu tren chuoi ~2000-20000 ky tu
    import time as _time
    for xau in ("bao " * 3000, "may " * 3000, "ty " * 3000 + "!", "bảng " * 2000 + "vừa", "a​" * 5000,
                "tinh" * 4000, " " * 20000 + "x"):
        t0 = _time.perf_counter()
        dt.dinh_tuyen(xau, {"kind": "about_result"})
        dt.dinh_tuyen(xau, None, {"needs_rewriter_ok": True}, appmod._dinh_tuyen_du_phong)
        check("A15 ReDoS %r... < 1s" % xau[:12], _time.perf_counter() - t0 < 1.0)
    # ky tu trang la / hoa thuong / khong dau
    check("A16 ZWSP / NBSP / hoa thuong khong doi gop y",
          dt.dinh_tuyen("SAO\xa0BẠN​ LẠI phán định", {"kind": "about_result"})["gop_y"] is True
          and dt.dinh_tuyen("BAO NHIÊU line", {"kind": "about_result"})["gop_y"] is False
          and dt.dinh_tuyen("bao nhieu line", {"kind": "about_result"})["gop_y"] is False)
    # bang uu tien
    ma = [m.get("ma") for m in dt.BANG_UU_TIEN]
    check("A10 BANG_UU_TIEN = R0, E1, E2, E3", ma == ["R0", "E1", "E2", "E3"])
    check("A11 moi muc co ly do + viec goc + o dau",
          all(str(m.get(k) or "").strip() for m in dt.BANG_UU_TIEN for k in ("ly_do", "viec_goc", "o_dau", "ten")))
    # E3: chat + chu de chi kho (luot quet) -> du phong (khoi B10s2b2g); chi True dung kieu moi tinh
    goi.clear()
    r = dt.dinh_tuyen("số lượt quét tháng 9 theo line", {"kind": "chat"}, {"chu_de_chi_kho": True}, dp)
    check("A12 E3 chat + chi kho -> du phong", r["tuyen"] == "data" and goi and r["ly_do"].startswith("du_phong"))
    for v in (False, None, 1, "true", [True]):
        goi.clear()
        r = dt.dinh_tuyen("cảm ơn nhé", {"kind": "chat"}, {"chu_de_chi_kho": v}, dp)
        check("A13 E3 co %r (khong phai True) -> chat" % (v,), r["tuyen"] == "chat" and not goi)
    for k in ("data", "about_result"):
        r = dt.dinh_tuyen("số lượt quét", {"kind": k}, {"chu_de_chi_kho": True}, dp)
        check("A14 E3 chi ap cho chat (%s giu)" % k, r["tuyen"] == k)


# ============================================================================ B. chon=None == 12273de
_CU_RE = re.compile(
    r"(bảng|kết\s*quả|số\s*liệu|dữ\s*liệu|danh\s*sách|list|table|result)\s*"
    r"(vừa\s*(rồi|xem|nãy)|trên|ở\s*trên|này|đó|above|previous)"
    r"|(vừa\s*rồi|vừa\s*xem|ở\s*trên|bên\s*trên|table\s+above)")


def _cu(cau, rewrite_meta, needs, strength):
    """Chep y nguyen ba cong app.py:1885-1951 cua 12273de -> (tuyen, source)."""
    if _CU_RE.search(str(cau).lower()):
        rewrite_meta = dict(rewrite_meta or {})
        rewrite_meta["kind"] = "question_about_result"
    struct = appmod._followup_without_llm(cau)
    if needs and struct:
        needs = False
    if needs and (not rewrite_meta or str(rewrite_meta.get("kind") or "") not in
                  ("data_query", "question_about_result")):
        return "chat", "gate"
    if rewrite_meta and rewrite_meta.get("kind") == "other" and not struct and strength != "strong":
        return "chat", "rewriter"
    if rewrite_meta and rewrite_meta.get("kind") == "question_about_result":
        return "about_result", None
    return "data", None


def phan_b():
    caus = [TIN_1, TIN_2, TIN_3, "theo model thì sao?", "Liệt kê PO đang chạy hôm qua", "cảm ơn nhé",
            "trong bảng vừa rồi line nào cao nhất", "kết quả trên có đúng không", "tuần này nhé",
            "thế còn TMS?", "con chat luong thi sao?", "xin chào", "vì sao lỗi line FC01 tháng 9 tăng?",
            "tại sao máy chủ lỗi", "dữ liệu mới nhất là ngày nào?",
            "từ 5/9 đến 20/9 mỗi ca quét bao nhiêu lượt", "lượt quét tháng 9 theo PO", "", "???"]
    rms = [None, {"kind": "data_query"}, {"kind": "question_about_result"}, {"kind": "other"},
           {"kind": "other", "rewritten": "x", "is_followup": True}, {}]
    n = 0
    for c in caus:
        for rm in rms:
            for needs in (True, False):
                for st in ("strong", "weak", "followup", ""):
                    r = dt.dinh_tuyen(c, None, {"rewrite_meta": copy.deepcopy(rm), "needs_rewriter_ok": needs,
                                                "strength": st}, appmod._dinh_tuyen_du_phong)
                    cu = _cu(c, copy.deepcopy(rm), needs, st)
                    moi = (r["tuyen"], r.get("nguon"))
                    n += 1
                    check("B chon=None giong 12273de: %r rm=%r needs=%s st=%s -> %r (cu %r)"
                          % (c[:30], rm, needs, st, moi, cu), moi == cu)
    check("B luoi du lon (%d ca)" % n, n >= 800)


# ============================================================================ C. E2 thu hep
class FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return copy.deepcopy(self.store.get(key))

    async def set(self, key, value, ttl=3600):
        self.store[key] = json.loads(json.dumps(value, ensure_ascii=False))

    async def delete(self, key):
        self.store.pop(key, None)


class Groq:
    plan = None
    goi = 0

    @staticmethod
    async def chat_async(payload, timeout):
        msgs = payload.get("messages") or []
        if msgs and "CONG CU:" in str(msgs[0].get("content")):
            Groq.goi += 1
            if isinstance(Groq.plan, str):
                return {"choices": [{"message": {"content": Groq.plan}}]}
            if Groq.plan is None:
                raise RuntimeError("Groq 429 gia")
            return {"choices": [{"message": {"content": json.dumps(Groq.plan)}}]}
        raise RuntimeError("b65-4: khong goi LLM ngoai chon cong cu")


HOM_NAY = te.today_vn().isoformat()
NC_SX = {"factory_code": "TMS", "last_entity": "production", "last_time_from": HOM_NAY, "last_time_to": HOM_NAY}


def _sel(cau, ctx, plan):
    Groq.plan = plan
    for k in [k for k in FC.store if k.startswith("toolsel:")]:
        FC.store.pop(k, None)
    return asyncio.new_event_loop().run_until_complete(ts.select(cau, copy.deepcopy(ctx), "vi"))


def phan_c():
    ab = {"kind": "about_result"}
    r = _sel(TIN_2, NC_SX, ab)
    check("C1 tin 13/10 (thuc the production, 'dang'=now) -> giu about_result", (r or {}).get("kind") == "about_result")
    check("C2 'PO dang chay hom qua' -> ha ve None (thuc the khac)", _sel("Liệt kê PO đang chạy hôm qua", NC_SX, ab) is None)
    check("C3 'san luong hom qua' (ky khac) -> ha", _sel("sản lượng hôm qua thấp vậy sao?", NC_SX, ab) is None)
    check("C4 'san luong hom nay thap vay sao' (dung bang) -> giu",
          (_sel("sản lượng hôm nay thấp vậy sao?", NC_SX, ab) or {}).get("kind") == "about_result")
    check("C5 'loi hom nay' (thuc the khac) -> ha", _sel("lỗi hôm nay thì sao, có cao không", NC_SX, ab) is None)
    check("C6 ngu canh ky dang ISO co gio van so khop 10 ky tu",
          (_sel("sản lượng hôm nay thấp vậy sao?", dict(NC_SX, last_time_from=HOM_NAY + "T00:00:00",
                                                         last_time_to=HOM_NAY + " 23:59"), ab) or {}).get("kind")
          == "about_result")
    check("C7 thieu last_entity (con ky) + neu thuc the -> ha",
          _sel(TIN_2, {"last_time_from": HOM_NAY, "last_time_to": HOM_NAY}, ab) is None)
    check("C8 ngu canh rong -> about_result bi ha nhu cu", _sel(TIN_2, {}, ab) is None)
    check("C9 Groq tra JSON hong -> None", _sel(TIN_2, NC_SX, "khong phai json") is None)
    check("C10 Groq tra kind la -> None", _sel(TIN_2, NC_SX, {"kind": "hoi_lai"}) is None)
    check("C11 _khac_ngu_canh ctx None / rac khong nem loi",
          ts._khac_ngu_canh(TIN_2, None) is True and ts._khac_ngu_canh(None, "x") in (True, False))
    check("C12 _RULES co dong gop y / phan bien -> about_result",
          re.search(r"gop\s*y.*phan\s*bien.*about_result", ts._RULES, re.I) is not None)
    check("C13 _names_data giu nguyen (test_reconcile)",
          not ts._names_data("đang fail như vậy thì mình nên làm gì") and ts._names_data("còn hôm qua thì sao"))


# ============================================================================ D. qua /analyze
class Ctx:
    saved = {}

    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        return None

    async def get_context(self, session_id):
        return dict(Ctx.saved)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


class Planner:
    requests = []

    @staticmethod
    async def execute(request):
        Planner.requests.append(request)
        dec = {"entity": "production", "action": "statistic", "group_by": ["line"], "order_by": None,
               "limit": None, "metrics": None, "template_id": "x", "adapter": "oee", "viz": "table",
               "filters": {"factoryCode": "TMS", "from": HOM_NAY, "to": HOM_NAY}}
        return {"data": [{"lineCode": "L1", "qty": 5}], "count": 1, "_execution_plan": dec, "_semantic_plan": None}


class Dem:
    route = 0
    about = 0
    mes = 0


async def fake_request(method, url, **kw):
    Dem.mes += 1
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


async def fake_intent(query):
    return {"intent": "statistic", "source": "b65-4"}


async def fake_none(*a, **kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


async def fake_about(*a, **kw):
    Dem.about += 1
    return "tra loi bang cu gia"


def fake_route(messages, *a, **kw):
    Dem.route += 1
    return "TRA LOI GIA"


class BatLog(logging.Handler):
    dong = []

    def emit(self, record):
        try:
            BatLog.dong.append(record.getMessage())
        except Exception:  # noqa: BLE001
            pass


FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
        "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
        "analysis": synthesis.generate_analysis, "about": synthesis.answer_about_result,
        "request": mes_gateway.request, "planner": appmod.planner}


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = Groq.chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    appmod.context_manager = Ctx()
    history.record_exchange = fake_none
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    synthesis.answer_about_result = fake_about
    mes_gateway.request = fake_request
    appmod.planner = Planner
    RC.get, RC.set, RC.delete = FC.get, FC.set, FC.delete


def restore():
    RC.get, RC.set, RC.delete = REAL["get"], REAL["set"], REAL["delete"]
    groq_keys.has_keys = REAL["has_keys"]
    groq_keys.chat_async = REAL["chat_async"]
    ts.ENABLED = REAL["ENABLED"]
    appmod.intent_parser.parse = REAL["parse"]
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]
    synthesis.generate_analysis = REAL["analysis"]
    synthesis.answer_about_result = REAL["about"]
    mes_gateway.request = REAL["request"]
    appmod.planner = REAL["planner"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def ask(client, text, plan, sid, saved=None, bang=None):
    Groq.plan = plan
    for k in [k for k in FC.store if k.startswith("toolsel:") or k.startswith("session:")]:
        FC.store.pop(k, None)
    if bang is not None:
        FC.store["session:%s:last_result" % sid] = copy.deepcopy(bang)
    Ctx.saved = dict(saved or {})
    Planner.requests = []
    Dem.route = Dem.about = Dem.mes = 0
    BatLog.dong = []
    r = client.post("/analyze", json={"input": text, "context": {"locale": "vi", "session_id": sid,
                                                                    "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def _intent(b):
    return (b or {}).get("intent") or {}


def phan_d():
    client = TestClient(appmod.app, raise_server_exceptions=False)
    bang = [{"lineCode": "L1", "qty": 100}, {"lineCode": "L2", "qty": 80}]
    nc_model = dict(NC_SX, last_group_by=["line"])
    # Tin 1: cau du lieu moi -> planner
    code, b = ask(client, TIN_1, {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}, "d1")
    check("D1 tin 1 -> planner (%s)" % code, code == 200 and len(Planner.requests) >= 1)
    # Tin 2: selector chat -> 0 planner, 0 MES (loi 13/10 duong a)
    code, b = ask(client, TIN_2, {"kind": "chat"}, "d2", saved=NC_SX, bang=bang)
    check("D2 tin 2 chon chat -> chat, 0 planner / MES (%s %s)" % (code, _intent(b)),
          code == 200 and not Planner.requests and Dem.mes == 0 and _intent(b).get("tuyen") == "chat"
          and b.get("chat_text") == "TRA LOI GIA")
    # Tin 2: selector about_result -> bang cu (loi 13/10 duong b), log [GopY]
    code, b = ask(client, TIN_2, {"kind": "about_result"}, "d3", saved=NC_SX, bang=bang)
    check("D3 tin 2 chon about_result -> bang cu, 0 planner (%s %s)" % (code, _intent(b)),
          code == 200 and not Planner.requests and Dem.about == 1 and _intent(b).get("tuyen") == "about_result"
          and b.get("chat_text") == "tra loi bang cu gia")
    check("D4 tin 2 -> log [GopY]", any(m.startswith("[GopY]") for m in BatLog.dong))
    # about_result khong bang cu -> giu hanh vi cu: tra loi hoi thoai, khong planner
    code, b = ask(client, TIN_2, {"kind": "about_result"}, "d5", saved=NC_SX)
    check("D5 about_result khong bang -> chat, 0 planner (%s)" % _intent(b),
          code == 200 and not Planner.requests and b.get("chat_text") == "TRA LOI GIA")
    # Tin 3: theo model, bang moi -> planner
    code, b = ask(client, TIN_3, {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS", "group_by": ["model"]}},
                  "d6", saved=nc_model, bang=bang)
    check("D6 tin 3 -> planner (%s)" % code, code == 200 and len(Planner.requests) >= 1)
    # E1: "theo model thi sao?" LLM xep about_result -> ep data
    code, b = ask(client, "theo model thì sao?", {"kind": "about_result"}, "d7", saved=nc_model, bang=bang)
    check("D7 E1 'theo model thi sao?' about_result -> planner (%s)" % code,
          code == 200 and len(Planner.requests) >= 1 and Dem.about == 0)
    # cam on -> chat
    code, b = ask(client, "cảm ơn nhé", {"kind": "chat"}, "d8", saved=NC_SX, bang=bang)
    check("D8 cam on -> chat (%s)" % _intent(b), code == 200 and not Planner.requests
          and _intent(b).get("tuyen") == "chat" and not any(m.startswith("[GopY]") for m in BatLog.dong))
    # Chon None (Groq 429): du phong cu — cam on trong phien co ngu canh -> chat nguon gate
    code, b = ask(client, "cảm ơn nhé", None, "d9", saved=NC_SX, bang=bang)
    check("D9 chon None + cam on -> chat gate nhu cu (%s)" % _intent(b),
          code == 200 and not Planner.requests and _intent(b).get("source") == "gate"
          and _intent(b).get("tuyen") == "chat")
    # Chon None + "bang vua roi" -> bang cu (cong regex cu van chay o du phong)
    code, b = ask(client, "trong bảng vừa rồi line nào ổn định", None, "d10", saved=NC_SX, bang=bang)
    check("D10 chon None + 'bang vua roi' -> bang cu (%s)" % _intent(b),
          code == 200 and not Planner.requests and _intent(b).get("tuyen") == "about_result")
    # Chon None + tin 2: du phong cu (struct follow-up) -> planner nhu 12273de
    code, b = ask(client, TIN_2, None, "d11", saved=NC_SX, bang=bang)
    check("D11 chon None + tin 2 -> planner nhu 12273de (%s)" % code, code == 200 and len(Planner.requests) >= 1)
    # Chon data + 'bang vua roi': bo chon da quyet -> regex khong de
    code, b = ask(client, "liệt kê bảng vừa rồi theo model", {"kind": "data", "tool": "san_luong",
                                                              "args": {"factory": "TMS", "group_by": ["model"]}},
                  "d12", saved=nc_model, bang=bang)
    check("D12 chon data + 'bang vua roi' -> van data (%s)" % code, code == 200 and len(Planner.requests) >= 1)
    # Selector JSON hong / kind la -> nhu None
    code, b = ask(client, "cảm ơn nhé", "{khong json", "d13", saved=NC_SX, bang=bang)
    check("D13 JSON hong -> du phong, khong 500 (%s)" % code, code == 200 and _intent(b).get("source") == "gate")
    for cau in ("???", "!!!", "​"):
        code, b = ask(client, cau, {"kind": "chat"}, "d14", saved=NC_SX)
        check("D14 cau %r -> khong 500 (%s)" % (cau, code), code in (200, 400, 422))


# ============================================================================ E. grep gac
def _than_ham(src, ten):
    m = re.search(r"^def %s\(.*?(?=^\S)" % re.escape(ten), src, re.S | re.M)
    return m.group(0) if m else ""


def phan_e():
    goc = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
    app_src = open(os.path.join(goc, "app.py"), encoding="utf-8").read()
    ts_src = open(os.path.join(goc, "planner", "tool_selector.py"), encoding="utf-8").read()
    dt_src = open(os.path.join(goc, "planner", "dinh_tuyen.py"), encoding="utf-8").read()
    dp = _than_ham(app_src, "_dinh_tuyen_du_phong")
    ngoai = app_src.replace(dp, "")
    check("E1 ham du phong ton tai", "_followup_without_llm(" in dp and "_refers_to_last_table" in dp)
    check("E2 _refers_to_last_table chi trong du phong", "_refers_to_last_table" not in ngoai)
    goi_fw = [ln for ln in ngoai.splitlines() if "_followup_without_llm(" in ln and "def _followup_without_llm" not in ln]
    # Ngoai le duy nhat: rewriter quyet dinh co cho model local khong (khong phai cong dinh tuyen)
    check("E3 _followup_without_llm( ngoai du phong chi o allow_local cua rewriter (%d)" % len(goi_fw),
          len(goi_fw) == 1 and "allow_local" in goi_fw[0])
    check("E4 khong con _struct_followup / cong 'other' trong app.py",
          "_struct_followup" not in app_src and 'rewrite_meta.get("kind") == "other"' not in app_src)
    goi_nd = [ln for ln in ts_src.splitlines() if "_names_data(" in ln and "def _names_data" not in ln]
    check("E5 _names_data( chi o E2", len(goi_nd) == 1 and 'plan.get("kind") == "about_result"' in goi_nd[0])
    goi_ep = [ln for ln in app_src.splitlines() if "ep_doi_chieu(" in ln]
    check("E6 ep_doi_chieu( mot cho trong app.py", len(goi_ep) == 1)
    check("E7 dinh_tuyen goi mot lan trong app.py", app_src.count("_dinh_tuyen(user_input, tool_plan") == 1)
    check("E8 dinh_tuyen.py thuan (khong I/O / mang / LLM)",
          not re.search(r"^\s*(import|from)\s+(os|httpx|requests|asyncio|socket|app\.|\.\.?\w)", dt_src, re.M)
          and "open(" not in dt_src)
    _i = app_src.find("[GopY]")
    _quanh = "\n".join(ln for ln in app_src[_i - 600:_i + 400].splitlines() if not ln.strip().startswith("#"))
    check("E9 [GopY] chi ghi log, khong ghi message_feedback / DB",
          _i > 0 and not re.search(r"message_feedback|INSERT|execute\(|record_feedback", _quanh))


logging.disable(logging.NOTSET)
_h = BatLog()
logging.getLogger().addHandler(_h)
logging.getLogger().setLevel(logging.INFO)
install()
try:
    phan_a()
    phan_b()
    phan_c()
    phan_d()
    phan_e()
finally:
    restore()
    logging.getLogger().removeHandler(_h)

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
