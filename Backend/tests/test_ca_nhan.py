# -*- coding: utf-8 -*-
"""B55a — ho so ca nhan tu khai (chuyen / model / nha may mac dinh), "chuyen toi" trong cau hoi.

A. Thuan (khong DB): tim_cum_ca_nhan (dau / khong dau / NFD / hoa thuong / vo hinh / "cua minh" / en / am tinh
   "toi muon xem line CA01", "chuyen toi" bo dau, "line toi vua hoi", rong / dai), tach_khai_bao (khai / quen / xem,
   cau hoi so lieu KHONG phai khai), kiem_ma (sai nha may, mo ho, khong co, khop nguyen cum), gop_ho_so, khoi
   clarify needs_profile. DB tat (get_db_session -> None): cau khai / "chuyen toi" -> 200 bao nhe, /profile 503.
B. Docker: Postgres tam sun_test_<hex> (khong publish cong; IP lay bang `hostname -i` trong chinh container tam),
   init_db 2 lan, /analyze THAT (LLM / MES gia, 0 Groq / 0 MES that): khai roi hoi -> loc RA01 + ghi chu; B khong
   thay ho so A; line tuong minh thang; chua khai -> needs_profile, 0 luot MES; quen / xoa; nha may mac dinh; ho so
   DJVN + token chi TMS -> van bi MES chan nhu hoi thang DJVN (khong noi quyen); /profile 401/403/422/503.
M. Dot bien tren ban chep tempfile.mkdtemp: bo setdefault, bo loc user_id, bo kiem nha may, regex khop moi "toi".
E158: chay voi TOOL_SCHEMA_ENABLED=true; bo chon gia phat PHIEU (cong cu + ky thang trong cau, line neu thang
trong cau, nha may chi khi cau neu) thay vi duong khong phieu da bo. Cau khai bao (khai/quen/xem) khong qua
bo chon: app.py xu ly truoc tren cau tho (tach_khai_bao); ho so ap vao cau hoi so lieu tu cau tho (ap_dung).

Chay: python tests/test_ca_nhan.py (tu thu muc Backend). finally `docker rm -f -v` dung ten container da tao.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import importlib.util
import io
import json
import logging
import os
import secrets
import sys
import tempfile
import time
import unicodedata

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from _fact_base import IMAGE, sh, wait_pg_ready  # noqa: E402
import _fake_selector as fs  # noqa: E402
import _ticket as tk  # noqa: E402

API_KEY = "khoa-thu-b55a"
PROD_TMS = "http://172.17.0.1:19083"
PROD_DJVN = "http://172.17.0.1:19084"
TEST_FAC = "http://113.test:9082"
TEST_DJVN = "http://113.test:9083"
BASES = {"TMS": PROD_TMS, "DJVN": PROD_DJVN, "FAC01_CLOUD": TEST_FAC, "DJVN1_CLOUD": TEST_DJVN}
TOK_DV = "tok-dich-vu-b55a"
TOK_CHI_TMS = "tok-chi-tms-b55a"
ENV = {"BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
       "MES_FACTORY_BASE_URLS": json.dumps(BASES), "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1",
       "EXTERNAL_API_PREFIX": "/api/rest/v1", "EXTERNAL_API_TOKEN": TOK_DV, "DATABASE_ENABLED": "true"}
POP = ("DATABASE_URL", "MES_FACTORY_DEFAULT_PARAMS", "MES_API_TOKEN", "OEE_API_TOKEN", "MES_FACTORY_API_CODES",
       "ADMIN_API_KEY")
SAVED = {k: os.environ.get(k) for k in list(ENV) + list(POP)}

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def restore_env():
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def docker_ok():
    try:
        if sh(["docker", "version", "--format", "{{.Server.Version}}"], timeout=20).returncode != 0:
            return False
        r = sh(["docker", "image", "ls", "-q", IMAGE], timeout=20)
        return r.returncode == 0 and bool(r.stdout.strip())
    except Exception:  # noqa: BLE001
        return False


def _ask_pg(cname):
    st = sh(["docker", "ps", "-q", "--filter", "name=^/%s$" % cname, "--filter", "status=running"])
    if st.returncode != 0 or not st.stdout.strip():
        return ("dead", st.stderr.strip())
    if sh(["docker", "exec", cname, "pg_isready", "-h", "127.0.0.1", "-U", "sun_dw"]).returncode != 0:
        return ("err", "pg_isready")
    r = sh(["docker", "exec", cname, "psql", "-U", "sun_dw", "-d", "sun_dw", "-XAtqc", "SELECT 1"])
    return ("ok", "") if r.returncode == 0 and r.stdout.strip() == "1" else ("err", r.stderr.strip())


# ============================================================================ A. thuan
def part_a():
    from app import ca_nhan as cn
    from app.response_blocks import answer_kind, build_blocks

    nfd = unicodedata.normalize("NFD", "sản lượng chuyền của tôi tháng 8/2026")
    duong = [
        ("sản lượng chuyền tôi tháng 8/2026", ["line"]),
        ("san luong chuyen cua toi thang 8/2026", ["line"]),
        (nfd, ["line"]),
        ("SẢN LƯỢNG CHUYỀN CỦA TÔI", ["line"]),
        ("lỗi line của mình tuần này", ["line"]),
        ("dây chuyền của em hôm qua", ["line"]),
        ("line\u200b của\u00a0tôi hôm nay", ["line"]),
        ("output of my line in August 2026", ["line"]),
        ("tồn kho model của tôi", ["model"]),
        ("mã model tôi tháng 8", ["model"]),
        ("sản lượng nhà máy tôi tháng 8/2026", ["factory"]),
        ("my plant output", ["factory"]),
        ("chuyền tôi và model của tôi ở nhà máy mình", ["line", "model", "factory"]),
    ]
    for t, mong in duong:
        check("A1 %r -> %s (%s)" % (t[:40], mong, cn.tim_cum_ca_nhan(t)), cn.tim_cum_ca_nhan(t) == mong)
    am = ["tôi muốn xem line CA01 tháng 8/2026", "chuyển tôi sang trang khác", "chuyen toi trang sau",
          "line tôi vừa hỏi tháng 8", "line tôi muốn xem là CA01", "chuyền em hôm qua", "sản lượng line CA01",
          "tôi là quản lý chuyền", "nhà máy tới tháng 8", "", "   ", "\u200b\u200b", None, 12345,
          "mình xem model nào", "toi muon xem chuyen RA01", "my linear model", "online của tôi",
          "line CA01 của tôi tháng 8"]
    for t in am:
        check("A1 am tinh %r -> [] (%s)" % (str(t)[:40], cn.tim_cum_ca_nhan(t)), cn.tim_cum_ca_nhan(t) == [])
    dai = "sản lượng " * 20000 + "chuyền tôi"
    t0 = time.time()
    kq = cn.tim_cum_ca_nhan(dai)
    check("A1 cau 200k ky tu < 0.5 s, cum o duoi bi cat (%.3f s, %s)" % (time.time() - t0, kq),
          time.time() - t0 < 0.5 and kq == [])
    t0 = time.time()
    kb = cn.tach_khai_bao("chuyền của tôi là " + "." * 250 + "x")
    check("A1 cau khai bao ky tu lap khong treo (%.3f s)" % (time.time() - t0), time.time() - t0 < 0.5)

    # A2 tach_khai_bao
    kb_dung = [
        ("chuyền của tôi là line rotor a", {"hanh_dong": "khai", "loai": "line", "x": "line rotor a", "nha_may": None}),
        ("Chuyền của tôi là RA01 ở TMS nhé.", {"hanh_dong": "khai", "loai": "line", "x": "ra01", "nha_may": "TMS"}),
        (unicodedata.normalize("NFD", "tôi phụ trách line CA01"),
         {"hanh_dong": "khai", "loai": "line", "x": "ca01", "nha_may": None}),
        ("line của mình: ass b (DJVN)", {"hanh_dong": "khai", "loai": "line", "x": "ass b", "nha_may": "DJVN"}),
        ("model của tôi là rotor bell", {"hanh_dong": "khai", "loai": "model", "x": "rotor bell", "nha_may": None}),
        ("nhà máy của tôi là DJVN", {"hanh_dong": "khai", "loai": "factory", "x": "djvn", "nha_may": "DJVN"}),
        ("nhà máy của tôi là ABC", {"hanh_dong": "khai", "loai": "factory", "x": "abc", "nha_may": None}),
        ("my line is RA01", {"hanh_dong": "khai", "loai": "line", "x": "ra01", "nha_may": None}),
        ("quên chuyền của tôi", {"hanh_dong": "quen", "loai": "line"}),
        ("xoá hồ sơ của tôi", {"hanh_dong": "quen", "loai": None}),
        ("forget my profile", {"hanh_dong": "quen", "loai": None}),
        ("chuyền của tôi là gì?", {"hanh_dong": "xem", "loai": "line"}),
        ("hồ sơ của tôi", {"hanh_dong": "xem", "loai": None}),
        ("what is my factory?", {"hanh_dong": "xem", "loai": "factory"}),
        ("line của tôi là ?", {"hanh_dong": "xem", "loai": "line"}),
    ]
    for t, mong in kb_dung:
        got = cn.tach_khai_bao(t)
        check("A2 %r -> %s (%s)" % (t, mong, got), got == mong)
    for t in ("sản lượng chuyền của tôi là bao nhiêu tháng 8", "chuyền của tôi là bao nhiêu sản phẩm",
              "chuyền của tôi là CA01 tháng 8/2026 thế nào", "tôi phụ trách line CA01 thì tháng 8 ra sao",
              "sản lượng chuyền tôi tháng 8/2026", "tôi muốn xem line CA01", "chuyền của tôi là " + "a " * 30,
              "chuyền của tôi là " + "x" * 400, "", None):
        check("A2 khong phai cau khai %r (%s)" % (str(t)[:50], cn.tach_khai_bao(t)), cn.tach_khai_bao(t) is None)

    # A3 kiem_ma
    check("A3 rotor a @TMS -> RA01", cn.kiem_ma("line", "rotor a", "TMS") == {"ma": "RA01", "factory": "TMS"})
    check("A3 'line rotor a' khong nha may -> RA01 TMS",
          cn.kiem_ma("line", "line rotor a", None) == {"ma": "RA01", "factory": "TMS"})
    check("A3 ma go thang ra01 @FAC01_CLOUD giu routing key",
          cn.kiem_ma("line", "ra01", "FAC01_CLOUD") == {"ma": "RA01", "factory": "FAC01_CLOUD"})
    check("A3 ASSB @TMS -> khong (sai nha may), goi y DJVN (%s)" % cn.kiem_ma("line", "ASSB", "TMS"),
          cn.kiem_ma("line", "ASSB", "TMS") == {"nha_may_khac": ["DJVN"]})
    r = cn.kiem_ma("line", "base", "DJVN")
    check("A3 base @DJVN -> mo ho BA01/BA02 (%s)" % r, [m for m, _ in r.get("mo_ho", [])] == ["BA01", "BA02"]
          and "ma" not in r)
    check("A3 base khong nha may -> nhieu nha may", cn.kiem_ma("line", "base", None) == {
        "nhieu_nha_may": ["DJVN", "TMS"]})
    check("A3 xyz -> {}", cn.kiem_ma("line", "xyz", "TMS") == {})
    check("A3 'rotor a xyz' khong khop chuoi con", cn.kiem_ma("line", "rotor a xyz", "TMS") == {})
    check("A3 'rotor' khong khop chuoi con", cn.kiem_ma("line", "rotor", "TMS") == {})
    check("A3 model rotor bell @TMS -> 10101-R01",
          cn.kiem_ma("model", "rotor bell", "TMS") == {"ma": "10101-R01", "factory": "TMS"})
    check("A3 model la ma line -> {}", cn.kiem_ma("model", "RA01", "TMS") == {})
    check("A3 loai la -> {}", cn.kiem_ma("factory", "TMS", None) == {} and cn.kiem_ma("may", "x", "TMS") == {})
    check("A3 rong / None -> {}", cn.kiem_ma("line", "", "TMS") == {} and cn.kiem_ma("line", None, "TMS") == {})
    # Khai NHIEU ma mot luc: tu choi ca cum (hoi lai), khong lang le lay ma dau
    for s in ("chuyền của tôi là RA01 và RA02", "chuyền của tôi là RA01, RA02", "line của tôi là RA01/RA02"):
        kb = cn.tach_khai_bao(s)
        check("A3 liet ke '%s' -> khong luu ma nao (%s)" % (s, kb),
              kb is not None and cn.kiem_ma("line", kb["x"], "TMS") == {})

    # A4 gop_ho_so
    hs, bo = cn.gop_ho_so({"factory_code": "TMS", "line_code": "RA01", "model_code": "10101-R01"}, "factory", "DJVN",
                          None)
    check("A4 doi nha may -> bo line/model (%s %s)" % (hs, bo),
          hs == {"factory_code": "DJVN", "line_code": None, "model_code": None} and bo == ["line", "model"])
    hs, bo = cn.gop_ho_so({"factory_code": "TMS", "line_code": "RA01"}, "factory", "FAC01_CLOUD", None)
    check("A4 cung ma API (TMS -> FAC01_CLOUD) giu line", hs["line_code"] == "RA01" and bo == [])
    hs, bo = cn.gop_ho_so({"factory_code": "TMS", "line_code": "RA01", "model_code": "10101-R01"}, "line", "ASSB",
                          "DJVN")
    check("A4 line nha may khac -> bo model cu", hs == {"factory_code": "DJVN", "line_code": "ASSB",
                                                        "model_code": None} and bo == ["model"])
    hs, bo = cn.gop_ho_so(None, "line", None, None)
    check("A4 quen tren ho so rong", hs == {"factory_code": None, "line_code": None, "model_code": None})

    # A5 user_id
    for u, ok in (("a@x", True), ("x" * 100, True), ("x" * 101, False), ("a\x00", False), ("\ud800", False),
                  ("  ", False), ("\u200b", False), (None, False), (5, False), ("Ủy ban 😀", True)):
        check("A5 user_id %r -> %s" % (str(u)[:12], ok), bool(cn.hop_le_user_id(u)) == ok)

    # A6 khoi clarify
    resp = {"needs_profile": True, "profile_field": "line", "chat_text": "Sun chưa biết chuyền của bạn."}
    bl = build_blocks(resp)
    # B106: text (cau hoi) + clarify tro lai bang text_ref
    check("A6 needs_profile -> text = cau hoi, clarify text_ref (%s)" % bl,
          [b["type"] for b in bl] == ["text", "clarify"] and bl[0]["content"] == resp["chat_text"]
          and bl[1]["text_ref"] == bl[0]["id"])
    bl = bl[1:]
    check("A6 needs_profile -> 1 khoi clarify field profile (%s)" % bl,
          len(bl) == 1 and bl[0]["type"] == "clarify" and bl[0]["field"] == "profile"
          and bl[0]["profile_field"] == "line" and bl[0]["question"] == resp["chat_text"] and bl[0]["options"] == [])
    check("A6 answer_kind clarify", answer_kind(resp) == "clarify")


# ============================================================================ fakes cho /analyze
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


class Mes:
    def __init__(self):
        self.calls = []

    async def request(self, method, url, *a, **kw):
        from app.adapters import mes_gateway

        h = dict(kw.get("headers") or {})
        self.calls.append((url, h.get("Authorization")))
        if url.startswith(PROD_DJVN) and h.get("Authorization") == "Bearer " + TOK_CHI_TMS:
            return mes_gateway.CachedResponse(403, json.dumps({"statusCode": "forbidden"}))
        if self.rows and "productionOrder/search" in url:
            return mes_gateway.CachedResponse(200, json.dumps({"data": [
                {"prodOrderNo": "PO1", "line": {"code": "RA01"}, "lineCode": "RA01", "planDate": "2026-08-05",
                 "planQty": 100, "actualQty": 90}]}))
        return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


MES = Mes()
MES.rows = False
PLANS = []
GROQ = {"n": 0}


def _ticket_for(q):
    """Ticket a correct selector emits for the data questions in A7/B/M:
    the tool + the named month from the question; the explicitly named line
    as doi_tuong (the profile fills the rest from the question text itself,
    via ca_nhan.ap_dung); factory only when the question names one.
    Declaration turns never reach the selector (app.py handles them first,
    on the raw text)."""
    if not isinstance(q, str):
        return None
    tool = "ton_kho" if "tồn kho" in q else "san_luong"
    tf = (tk.named_day("tháng 8/2026", month="tháng 8", year="2026")
          if "8/2026" in q else
          tk.named_day("tháng 9/2026", month="tháng 9", year="2026"))
    factory = "DJVN" if " DJVN" in q else ""
    objects = []
    if "line CA01" in q:
        objects = [{"loai": "line", "nguyen_van": "CA01"}]
    elif "line stator a" in q:
        objects = [{"loai": "line", "nguyen_van": "stator a"}]
    return tk.ticket(tool, factory=factory, tf=tf, objects=objects)


class Harness:
    def __init__(self):
        from app import app as appmod
        from app import history
        from app.adapters import mes_gateway
        from app.ai import groq_keys, llm_router, synthesis

        self.appmod, self.history, self.mg = appmod, history, mes_gateway
        self.groq_keys, self.llm_router, self.synthesis = groq_keys, llm_router, synthesis
        self.real = {"req": mes_gateway.request, "has_keys": groq_keys.has_keys, "chat_async": groq_keys.chat_async,
                     "parse": appmod.intent_parser.parse, "analysis": synthesis.generate_analysis,
                     "ctx": appmod.context_manager, "record": history.record_exchange,
                     "route": llm_router.route_llm, "data_phase": appmod.planner._data_phase}

    def install(self):
        real_dp = self.real["data_phase"]

        async def spy(execution_plan):
            PLANS.append(json.loads(json.dumps(execution_plan, default=str)))
            return await real_dp(execution_plan)

        async def chat_async(payload, timeout):
            GROQ["n"] += 1
            raise RuntimeError("b55a: khong duoc goi Groq")

        def route(messages, *a, **kw):
            GROQ["n"] += 1
            return "TRA LOI GIA"

        async def intent(q):
            return {"intent": "statistic", "source": "b55a"}

        async def analysis(**kw):
            return "nhan xet gia"

        async def record(**kw):
            return None

        self.mg.request = MES.request
        self.groq_keys.has_keys = lambda: True
        self.groq_keys.chat_async = chat_async
        fs.install(_ticket_for)  # E158: the selector answers with a ticket, never with a legacy plan
        self.appmod.intent_parser.parse = intent
        self.synthesis.generate_analysis = analysis
        self.appmod.context_manager = Ctx()
        self.history.record_exchange = record
        self.llm_router.route_llm = route
        self.appmod.planner._data_phase = spy

    def restore(self):
        self.mg.request = self.real["req"]
        self.groq_keys.has_keys = self.real["has_keys"]
        self.groq_keys.chat_async = self.real["chat_async"]
        self.appmod.intent_parser.parse = self.real["parse"]
        self.synthesis.generate_analysis = self.real["analysis"]
        self.appmod.context_manager = self.real["ctx"]
        self.history.record_exchange = self.real["record"]
        self.llm_router.route_llm = self.real["route"]
        try:
            del self.appmod.planner._data_phase
        except AttributeError:
            pass


def H(key=API_KEY):
    return {"Authorization": "Bearer " + key}


def ask(c, text, user=None, fac=None, token=None, locale="vi", saved=None):
    MES.calls = []
    PLANS.clear()
    Ctx.saved = dict(saved or {})
    ctx = {"locale": locale, "session_id": "b55a-" + secrets.token_hex(3)}
    if user is not None:
        ctx["userId"] = user
    if fac:
        ctx["factoryCode"] = fac
    if token:
        ctx["mesToken"] = token
    # B111-t1: token=None = khong dat token rieng (truoc dua che do dich vu) -> helper gop token test
    r = goi_analyze(c, "/analyze", json={"input": text, "context": ctx}, headers=H())
    try:
        body = r.json()
    except Exception:  # noqa: BLE001
        body = {}
    return r.status_code, body


def _f(key):
    return [((p.get("filters") or {}).get(key)) for p in PLANS]


def _txt(body):
    return json.dumps(body, ensure_ascii=False)


# ============================================================================ A7. DB tat
def part_db_tat(c):
    from app.models import database

    old = database.DATABASE_ENABLED
    database.DATABASE_ENABLED = False
    try:
        code, b = ask(c, "chuyền của tôi là line rotor a", user="a@x", fac="TMS")
        check("A7 DB tat: cau khai -> 200 bao chua luu (%s %s)" % (code, b.get("chat_text")),
              code == 200 and "chưa đọc/ghi" in (b.get("chat_text") or "") and not MES.calls)
        code, b = ask(c, "sản lượng chuyền tôi tháng 8/2026", user="a@x", fac="TMS")
        check("A7 DB tat: 'chuyen toi' -> 200 needs_profile ly do DB, 0 MES (%s %s)" % (code, b.get("chat_text")),
              code == 200 and b.get("needs_profile") is True and "chưa đọc được hồ sơ" in b.get("chat_text", "")
              and not MES.calls)
        code, b = ask(c, "sản lượng theo line tháng 9/2026", user="a@x")
        check("A7 DB tat: khong nha may -> needs_factory nhu cu (%s)" % b.get("needs_factory"),
              code == 200 and b.get("needs_factory") is True and not MES.calls)
        r = c.get("/profile", params={"user_id": "a@x"}, headers=H())
        check("A7 DB tat: GET /profile -> 503 (%s)" % r.status_code, r.status_code == 503)
        r = c.put("/profile", json={"user_id": "a@x", "line_code": "RA01"}, headers=H())
        check("A7 DB tat: PUT /profile -> 503 (%s)" % r.status_code, r.status_code == 503)
        code, b = ask(c, "chuyền của tôi là line rotor a", fac="TMS")
        check("A7 khong userId: cau khai -> bao thieu userId", code == 200 and "thiếu userId" in b.get("chat_text", ""))
        code, b = ask(c, "sản lượng chuyền tôi tháng 8/2026", fac="TMS")
        check("A7 khong userId: 'chuyen toi' -> needs_profile (%s)" % b.get("chat_text"),
              b.get("needs_profile") is True and "thiếu userId" in b.get("chat_text", "") and not MES.calls)
    finally:
        database.DATABASE_ENABLED = old


# ============================================================================ B. Docker
def part_b(c, dsn):
    import psycopg2
    from app.models import database

    cap = []

    class _Cap(logging.Handler):
        def emit(self, record):
            if record.levelno >= logging.WARNING:
                cap.append(record.getMessage())

    hd = _Cap()
    logging.getLogger("app.models.database").addHandler(hd)
    c.portal.call(database.init_db)
    c.portal.call(database.init_db)
    check("B0 init_db them 2 lan khong canh bao (%s)" % cap, cap == [])
    logging.getLogger("app.models.database").removeHandler(hd)
    conn = psycopg2.connect(dsn)
    conn.autocommit = True

    def q(sql, args=()):
        with conn.cursor() as cur:
            cur.execute(sql, args)
            return cur.fetchall() if cur.description else None

    check("B0 co bang user_profile", q("SELECT to_regclass('public.user_profile') IS NOT NULL")[0][0])
    check("B0 khoa chinh user_id", q("SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid "
                                     "AND a.attnum = ANY(i.indkey) WHERE i.indrelid = 'user_profile'::regclass "
                                     "AND i.indisprimary") == [("user_id",)])
    check("B0 khong FK", q("SELECT count(*) FROM pg_constraint WHERE conrelid = 'user_profile'::regclass "
                           "AND contype = 'f'")[0][0] == 0)

    def row(u):
        r = q("SELECT factory_code, line_code, model_code FROM user_profile WHERE user_id = %s", (u,))
        return r[0] if r else None

    # 1. khai roi hoi
    code, b = ask(c, "chuyền của tôi là line rotor a", user="a@x", fac="TMS")
    check("B1 khai -> 200, luu RA01 TMS (%s %s)" % (code, row("a@x")), code == 200 and row("a@x") == ("TMS", "RA01", None))
    check("B1 khai tra loi co dinh, intent ca_nhan, 0 MES, 0 Groq (%s)" % b.get("chat_text"),
          "RA01" in b.get("chat_text", "") and (b.get("intent") or {}).get("source") == "ca_nhan"
          and not MES.calls and GROQ["n"] == 0)
    code, b = ask(c, "sản lượng chuyền tôi tháng 8/2026", user="a@x")
    check("B1 hoi 'chuyen toi' (khong nha may) -> 200 (%s)" % code, code == 200 and not b.get("needs_profile"))
    check("B1 ke hoach loc lineCode RA01 (%s)" % _f("lineCode"), bool(PLANS) and all(x == "RA01" for x in _f("lineCode")))
    check("B1 ke hoach nha may TMS (%s)" % _f("factoryCode"),
          bool(PLANS) and all(str(x or "").upper() in ("TMS", "FAC01") for x in _f("factoryCode")))
    check("B1 MES chi TMS (%s)" % [u for u, _ in MES.calls][:2],
          bool(MES.calls) and all(u.startswith(PROD_TMS + "/") for u, _ in MES.calls))
    check("B1 bang rong van co ghi chu 'Chuyền của bạn: RA01' (%s)" % b.get("chat_text"),
          "ℹ️ Chuyền của bạn: RA01" in b.get("chat_text", ""))
    MES.rows = True
    try:
        code, b = ask(c, "sản lượng chuyền tôi tháng 8/2026", user="a@x")
    finally:
        MES.rows = False
    check("B1 co dong: ghi chu ho so qua canh bao du lieu, 1 lan (%s)" % b.get("chat_text"),
          (b.get("planner_result") or {}).get("count") and b.get("chat_text", "").count("Chuyền của bạn: RA01") == 1)
    check("B1 khong lineName ('tôi') trong ke hoach (%s)" % _f("lineName"), all(not x for x in _f("lineName")))
    check("B1 0 Groq (%d)" % GROQ["n"], GROQ["n"] == 0)

    # 2. B khong thay ho so A
    code, b = ask(c, "sản lượng chuyền tôi tháng 8/2026", user="b@x", fac="TMS")
    check("B2 B chua khai -> needs_profile, field line (%s)" % b.get("chat_text"),
          code == 200 and b.get("needs_profile") is True and b.get("profile_field") == "line"
          and "chuyền của tôi là" in b.get("chat_text", ""))
    check("B2 B: 0 luot MES, khong ke hoach", not MES.calls and not PLANS)
    check("B2 B: khoi clarify field profile", any(x.get("type") == "clarify" and x.get("field") == "profile"
                                                  for x in b.get("blocks") or []))
    r = c.get("/profile", params={"user_id": "b@x"}, headers=H())
    check("B2 GET /profile B -> null (%s)" % r.text[:200], r.status_code == 200 and r.json()["line_code"] is None
          and r.json()["user_id"] == "b@x")
    r = c.get("/profile", params={"user_id": "a@x"}, headers=H())
    check("B2 GET /profile A -> RA01 TMS (%s)" % r.text[:200], r.status_code == 200 and r.json()["line_code"] == "RA01"
          and r.json()["factory_code"] == "TMS" and r.json()["updated_at"])
    code, b = ask(c, "chuyền của tôi là gì?", user="b@x")
    check("B2 B hoi 'chuyen cua toi la gi' -> chua khai, khong lo RA01", "RA01" not in b.get("chat_text", "")
          and "chưa khai" in b.get("chat_text", ""))

    # 3. line tuong minh thang ho so
    code, b = ask(c, "sản lượng line CA01 thay cho chuyền tôi tháng 8/2026", user="a@x")
    check("B3 ma go thang CA01 thang ho so (%s)" % _f("lineCode"), bool(PLANS) and all(x == "CA01" for x in _f("lineCode")))
    check("B3 ghi chu dung CA01 thay RA01", "Câu nêu line CA01" in _txt(b))
    code, b = ask(c, "sản lượng line stator a thay cho chuyền tôi tháng 8/2026", user="a@x")
    check("B3 ten goi 'line stator a' thang ho so (%s)" % _f("lineCode"),
          bool(PLANS) and all(x == "SA01" for x in _f("lineCode")))
    code, b = ask(c, "sản lượng line CA01 tháng 8/2026", user="a@x", fac="TMS")
    check("B3 khong cum ca nhan -> CA01, khong ghi chu ho so", bool(PLANS) and all(x == "CA01" for x in _f("lineCode"))
          and "hồ sơ" not in _txt(b))

    # 4. lech nha may: ho so TMS, phien DJVN
    code, b = ask(c, "sản lượng chuyền tôi tháng 8/2026", user="a@x", fac="DJVN")
    check("B4 ho so TMS + hoi DJVN -> hoi lai, 0 MES (%s)" % b.get("chat_text"),
          b.get("needs_profile") is True and "thuộc nhà máy TMS" in b.get("chat_text", "") and not MES.calls)

    # 5. nha may mac dinh
    code, b = ask(c, "sản lượng theo line tháng 9/2026", user="a@x")
    check("B5 khong nha may + ho so TMS -> dung TMS (%s)" % [u for u, _ in MES.calls][:1],
          code == 200 and not b.get("needs_factory") and bool(MES.calls)
          and all(u.startswith(PROD_TMS + "/") for u, _ in MES.calls))
    check("B5 ghi chu nha may mac dinh", "nhà máy mặc định trong hồ sơ của bạn: TMS" in _txt(b))
    check("B5 khong loc line khi khong co cum ca nhan (%s)" % _f("lineCode"), all(not x for x in _f("lineCode")))
    code, b = ask(c, "sản lượng theo line tháng 9/2026", user="khong-ho-so@x")
    check("B5 khong ho so -> needs_factory nhu cu", b.get("needs_factory") is True and not MES.calls)
    code, b = ask(c, "sản lượng theo line DJVN tháng 9/2026", user="a@x")
    check("B5 cau neu DJVN thang nha may ho so", bool(MES.calls) and all(u.startswith(PROD_DJVN + "/")
                                                                         for u, _ in MES.calls))
    code, b = ask(c, "sản lượng theo line tháng 9/2026", user="a@x", saved={"factory_code": "DJVN"})
    check("B5 phien DJVN thang nha may ho so (khong ghi chu ho so)", "hồ sơ" not in _txt(b))

    # 6. khong noi quyen: ho so DJVN, token chi TMS
    r = c.put("/profile", json={"user_id": "d@x", "factory_code": "DJVN"}, headers=H())
    check("B6 PUT factory DJVN -> 200 (%s)" % r.text[:200], r.status_code == 200 and r.json()["factory_code"] == "DJVN")
    code, b1 = ask(c, "sản lượng theo line tháng 9/2026", user="d@x", token=TOK_CHI_TMS)
    calls1 = list(MES.calls)
    code2, b2 = ask(c, "sản lượng theo line DJVN tháng 9/2026", user="khong-ho-so@x", token=TOK_CHI_TMS)
    check("B6 ho so DJVN + token chi TMS -> bi chan (%s / %s)" % (b1.get("error"), b2.get("error")),
          bool(b1.get("error")) and b1.get("error") == b2.get("error") and not (b1.get("planner_result") or {}).get("data"))
    check("B6 goi DJVN bang token NGUOI HOI, khong token dich vu (%s)" % calls1[:2],
          bool(calls1) and all(a == "Bearer " + TOK_CHI_TMS for _, a in calls1)
          and all(u.startswith(PROD_DJVN + "/") for u, _ in calls1))
    check("B6 khong lo token trong response", TOK_CHI_TMS not in _txt(b1) and TOK_DV not in _txt(b1))
    code, b = ask(c, "sản lượng nhà máy tôi tháng 9/2026", user="d@x", fac="TMS", token=TOK_CHI_TMS)
    check("B6 'nha may toi' -> nha may ho so DJVN, van bi chan (%s)" % b.get("error"),
          bool(MES.calls) and all(u.startswith(PROD_DJVN + "/") for u, _ in MES.calls) and b.get("error") == b2.get("error"))

    # 7. khai sai / mo ho / khong userId -> khong luu
    code, b = ask(c, "chuyền của tôi là ASSB", user="e@x", fac="TMS")
    # B65-7 luot 2b (chu SP 16/10): goi y nha may khac chi khi token co quyen o do (ca co quyen: test_b65_7_luot2b)
    check("B7 ASSB @TMS khong token -> tu choi, KHONG neu DJVN, khong luu (%s)" % b.get("chat_text"),
          row("e@x") is None and "không tìm thấy" in b.get("chat_text", "") and "DJVN" not in b.get("chat_text", ""))
    code, b = ask(c, "chuyền của tôi là ASSB", user="e@x", fac="TMS", token=TOK_CHI_TMS)
    check("B7 ASSB @TMS token chi TMS (DJVN 403) -> KHONG neu DJVN (%s)" % b.get("chat_text"),
          row("e@x") is None and "không tìm thấy" in b.get("chat_text", "") and "DJVN" not in b.get("chat_text", ""))
    code, b = ask(c, "chuyền của tôi là base ở DJVN", user="e@x")
    check("B7 base @DJVN -> hoi lai 2 ma, khong luu", row("e@x") is None and "BA01" in b.get("chat_text", "")
          and "BA02" in b.get("chat_text", ""))
    code, b = ask(c, "chuyền của tôi là xyz", user="e@x", fac="TMS")
    check("B7 xyz -> tu choi", row("e@x") is None and "không tìm thấy" in b.get("chat_text", ""))
    code, b = ask(c, "nhà máy của tôi là ABC", user="e@x")
    check("B7 nha may la -> tu choi", row("e@x") is None and "không biết nhà máy" in b.get("chat_text", ""))
    code, b = ask(c, "line của tôi: ass b (DJVN)", user="e@x", fac="TMS")
    check("B7 nha may trong cau thang phien (%s)" % (row("e@x"),), row("e@x") == ("DJVN", "ASSB", None))
    code, b = ask(c, "model của tôi là rotor bell ở TMS", user="e@x")
    check("B7 model TMS -> bo line DJVN cu (%s)" % (row("e@x"),), row("e@x") == ("TMS", None, "10101-R01")
          and "Bỏ chuyền cũ" in b.get("chat_text", ""))
    code, b = ask(c, "tồn kho model của tôi tháng 9/2026", user="e@x")
    check("B7 'model cua toi' -> loc modelCode 10101-R01 (%s)" % _f("modelCode"),
          bool(PLANS) and all(x == "10101-R01" for x in _f("modelCode")))

    # 8. quen / xoa
    code, b = ask(c, "quên chuyền của tôi", user="a@x")
    check("B8 quen chuyen -> line null, giu nha may (%s)" % (row("a@x"),), row("a@x") == ("TMS", None, None))
    code, b = ask(c, "sản lượng chuyền tôi tháng 8/2026", user="a@x")
    check("B8 sau quen -> needs_profile, 0 MES", b.get("needs_profile") is True and not MES.calls)
    code, b = ask(c, "xoá hồ sơ của tôi", user="a@x")
    check("B8 xoa ho so -> mat dong", row("a@x") is None and "Đã xoá" in b.get("chat_text", ""))
    code, b = ask(c, "xoá hồ sơ của tôi", user="a@x")
    check("B8 xoa lan 2 -> van 200", code == 200)

    # 9. /profile
    r = c.get("/profile", params={"user_id": "a@x"})
    check("B9 GET khong key -> 401 (%s)" % r.status_code, r.status_code == 401)
    r = c.put("/profile", json={"user_id": "a@x", "line_code": "RA01"}, headers=H("sai"))
    check("B9 PUT sai key -> 403 (%s)" % r.status_code, r.status_code == 403)
    r = c.put("/profile", content=b"{hong")
    check("B9 PUT khong key + JSON hong -> 401", r.status_code == 401)
    for ten, body in (("NUL user_id", {"user_id": "a\x00", "line_code": "RA01"}),
                      ("user_id 101", {"user_id": "x" * 101, "line_code": "RA01"}),
                      ("surrogate", {"user_id": "\ud800", "line_code": "RA01"}),
                      ("thieu user_id", {"line_code": "RA01"}),
                      ("khong truong nao", {"user_id": "a@x"}),
                      ("line NUL", {"user_id": "a@x", "line_code": "RA\x00"}),
                      ("line la so", {"user_id": "a@x", "line_code": 5}),
                      ("nha may la", {"user_id": "a@x", "factory_code": "ABC"}),
                      ("line khong co", {"user_id": "a@x", "factory_code": "TMS", "line_code": "XYZ9"}),
                      ("line sai nha may", {"user_id": "a@x", "factory_code": "TMS", "line_code": "ASSB"}),
                      ("line mo ho", {"user_id": "a@x", "factory_code": "DJVN", "line_code": "base"}),
                      ("line 61 ky tu", {"user_id": "a@x", "line_code": "x" * 61}),
                      ("body list", ["a@x"])):
        r = c.put("/profile", json=body, headers=H())
        check("B9 PUT %s -> 422 (%s)" % (ten, r.status_code), r.status_code == 422)
    check("B9 cac lan 422 khong ghi dong", row("a@x") is None)
    for raw in (b"{hong", b"", b"[" * 50000 + b"]" * 50000):
        r = c.put("/profile", content=raw, headers=dict(H(), **{"Content-Type": "application/json"}))
        check("B9 PUT body hong -> 422 (%s)" % r.status_code, r.status_code == 422)
    r = c.get("/profile", params={"user_id": "x" * 101}, headers=H())
    check("B9 GET user_id 101 -> 422 (%s)" % r.status_code, r.status_code == 422)
    r = c.put("/profile", json={"user_id": "a@x", "line_code": "line rotor a"}, headers=H())
    check("B9 PUT line ten goi khong nha may -> RA01 TMS (%s)" % r.text[:200],
          r.status_code == 200 and r.json()["line_code"] == "RA01" and r.json()["factory_code"] == "TMS")
    r = c.put("/profile", json={"user_id": "a@x", "factory_code": "djvn"}, headers=H())
    check("B9 PUT doi nha may -> bo line (%s)" % r.text[:200], r.status_code == 200
          and r.json()["factory_code"] == "DJVN" and r.json()["line_code"] is None)
    r = c.put("/profile", json={"user_id": "a@x", "factory_code": None}, headers=H())
    check("B9 PUT factory null -> xoa", r.status_code == 200 and r.json()["factory_code"] is None)
    r = c.delete("/profile", params={"user_id": "a@x"}, headers=H())
    check("B9 DELETE -> 200, mat dong", r.status_code == 200 and row("a@x") is None)
    r = c.delete("/profile", params={"user_id": "a@x"})
    check("B9 DELETE khong key -> 401", r.status_code == 401)
    r = c.put("/profile", json={"user_id": "Ủy ban 😀", "factory_code": "TMS"}, headers=H())
    check("B9 user_id Unicode/emoji -> 200, luu dung", r.status_code == 200 and row("Ủy ban 😀") == ("TMS", None, None))
    q("INSERT INTO user_profile (user_id, factory_code, line_code, updated_at) VALUES ('c@x', 'TMS', 'RA01', now())")
    r = c.delete("/profile", params={"user_id": "b@x"}, headers=H())
    check("B9 B xoa ho so B khong dong toi ho so C", row("c@x") == ("TMS", "RA01", None))
    return q, row, conn


# ============================================================================ M. dot bien
def _load_mut(tmpdir, src, i):
    p = os.path.join(tmpdir, "ca_nhan_mut_%d.py" % i)
    with open(p, "w", encoding="utf-8") as f:
        f.write(src)
    spec = importlib.util.spec_from_file_location("ca_nhan_mut_%d" % i, p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def part_m(c, q, row):
    import app as app_pkg
    from app import ca_nhan as goc

    src = open(os.path.join(BACKEND, "app", "ca_nhan.py"), encoding="utf-8").read()
    dot = [
        ("bo setdefault", "        tg.setdefault(k, v)\n", "        tg[k] = v\n"),
        ("bo loc user_id", ".where(UserProfile.user_id == user_id))).scalars().first()", ")).scalars().first()"),
        ("bo kiem nha may", "    cac_nm = [fac_api] if fac_api else sorted(data)\n", "    cac_nm = sorted(data)\n"),
        ("regex khop moi 'toi'", "        if any(_so_huu_hop_le(m) for m in _CUM_RE[loai].finditer(s)):\n",
         "        if re.search(r\"(?<!\\w)(?:tôi|toi|mình|minh)(?!\\w)\", s) and re.search(_N[loai], s):\n"),
    ]
    tmpdir = tempfile.mkdtemp(prefix="b55a_mut_")
    try:
        for i, (ten, cu, moi) in enumerate(dot):
            check("M%d mau dot bien co trong ma (%s)" % (i, ten), src.count(cu) == 1)
            mut = _load_mut(tmpdir, src.replace(cu, moi), i)
            app_pkg.ca_nhan = mut
            sys.modules["app.ca_nhan"] = mut
            try:
                if ten == "bo setdefault":
                    q("DELETE FROM user_profile")
                    q("INSERT INTO user_profile (user_id, factory_code, line_code, updated_at) "
                      "VALUES ('m@x', 'TMS', 'RA01', now())")
                    ask(c, "sản lượng line stator a thay cho chuyền tôi tháng 8/2026", user="m@x")
                    bat = not (PLANS and all(x == "SA01" for x in _f("lineCode")))
                elif ten == "bo loc user_id":
                    q("DELETE FROM user_profile")
                    q("INSERT INTO user_profile (user_id, factory_code, line_code, updated_at) "
                      "VALUES ('m@x', 'TMS', 'RA01', now())")
                    _, b = ask(c, "sản lượng chuyền tôi tháng 8/2026", user="khac@x", fac="TMS")
                    bat = not (b.get("needs_profile") is True and not MES.calls)
                elif ten == "bo kiem nha may":
                    bat = mut.kiem_ma("line", "ASSB", "TMS") != {"nha_may_khac": ["DJVN"]}
                else:
                    bat = mut.tim_cum_ca_nhan("tôi muốn xem line CA01 tháng 8/2026") != []
                check("M%d dot bien '%s' bi bat" % (i, ten), bat)
            finally:
                app_pkg.ca_nhan = goc
                sys.modules["app.ca_nhan"] = goc
        # ban goc qua lai cung kich ban -> dung (dot bien bi bat la nho mau, khong phai kich ban luon hong)
        q("DELETE FROM user_profile")
        q("INSERT INTO user_profile (user_id, factory_code, line_code, updated_at) VALUES ('m@x', 'TMS', 'RA01', now())")
        ask(c, "sản lượng line stator a thay cho chuyền tôi tháng 8/2026", user="m@x")
        check("M ban goc: stator a giu SA01", PLANS and all(x == "SA01" for x in _f("lineCode")))
        _, b = ask(c, "sản lượng chuyền tôi tháng 8/2026", user="khac@x", fac="TMS")
        check("M ban goc: user khac -> needs_profile", b.get("needs_profile") is True and not MES.calls)
    finally:
        import shutil

        shutil.rmtree(tmpdir, ignore_errors=True)


def main():
    os.environ.update(ENV)
    for k in POP:
        os.environ.pop(k, None)
    cname = None
    dsn = None
    h = None
    try:
        if docker_ok():
            cname = "sun_test_" + secrets.token_hex(5)
            pw = secrets.token_hex(12)
            r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw",
                    "-e", "POSTGRES_PASSWORD=" + pw, "-e", "POSTGRES_DB=sun_dw", IMAGE])
            if r.returncode != 0:
                check("docker run: " + r.stderr.strip(), False)
                return
            if not wait_pg_ready(lambda: _ask_pg(cname)):
                check("postgres trong %s khong san sang" % cname, False)
                return
            # IP bridge hoi tu chinh container tam (khong docker inspect)
            ip = sh(["docker", "exec", cname, "hostname", "-i"]).stdout.strip().split()
            ip = ip[0] if ip else ""
            check("co IP bridge cua container tam", bool(ip))
            dsn = "postgresql://sun_dw:%s@%s:5432/sun_dw" % (pw, ip)
            os.environ["DATABASE_URL"] = dsn
        else:
            print("BO QUA phan B/M — khong co docker (hoac khong co image %s)" % IMAGE)
            os.environ["DATABASE_URL"] = "postgresql://b55a:x@127.0.0.1:1/khong_co"

        part_a()
        from fastapi.testclient import TestClient

        from app.models import database

        check("engine tro dung DSN dat cho test", database.DATABASE_URL == os.environ["DATABASE_URL"])
        h = Harness()
        h.install()
        with TestClient(h.appmod.app, raise_server_exceptions=False) as c:
            part_db_tat(c)
            if dsn:
                q, row, conn = part_b(c, dsn)
                part_m(c, q, row)
                conn.close()
            check("toan bo: 0 luot Groq (%d)" % GROQ["n"], GROQ["n"] == 0)
    finally:
        if h is not None:
            h.restore()
        if cname:
            sh(["docker", "rm", "-f", "-v", cname])
        restore_env()


main()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
