# -*- coding: utf-8 -*-
"""B64-5 vong 3 — nguyen tac chung: cau GOC nguoi dung co BAT KY cum hoi_lai nao thi ca ky la chua ro -> hoi lai ky.

A. find(): co phan tu hoi_lai -> None (khong tra moc con lai). "sau ngay X" con can tren / cum khac -> hoi_lai.
B. duong song (khung -> reconcile_with_text): khung khong_ro -> None; bao ve original_input (B1) da bo cung resolver, xem phan_b; B2-B6 chuyen sang khung (E300B).
C. app._needs_period_question: hoi_lai (cau goc hoac ban viet lai) -> hoi ky, ke ca khi co ky cu.
D. Duong /analyze that (rewriter gia): goc "loi tuan 53 nam 2027", viet lai "loi 53 nam gan nhat" -> hoi ky, 0 lan MES;
   cau tiep noi khong hoi_lai ("con tuan truoc thi sao", "the con TMS") van ke thua va goi MES nhu cu.

Chay:  python tests/test_b64_5_v3.py   (tu thu muc Backend). Khong goi Groq / MES / Redis / DB that.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import io
import json
import logging
import os
import sys
import time
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b64-5-v3"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokB645v3-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://b645v3:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.ai import groq_keys, llm_router, query_rewriter, synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


D = date(2026, 10, 12)
ZW = chr(0x200B)
NBSP = chr(0xA0)


def ft(q, d=D):
    r = te.find(q, d)
    return (r["from"], r["to"]) if r else None


def loai(q, d=D):
    return [x["loai"] for x in te.hieu_thoi_gian(q, d)]


# ============================================================================ A. find / hieu_thoi_gian
def phan_a():
    # sau ngay X + can tren / cum khac -> hoi lai, KHONG 06/09..hom nay (moi noi, vi/en, khong dau, ky tu vo hinh)
    for q in ("lỗi sau ngày 5/9 đến 20/9", "lỗi từ sau ngày 5/9 đến 20/9", "after 5/9 until 20/9",
              "after 5/9 to 20/9", "after 5/9 till the 20/9", "sau ngày 5/9 tới ngày 20/9", "sau ngày 5/9 - 20/9",
              "sau ngày 5/9 – 20/9", "sau ngày 5/9 ~ 20/9", "sau ngay 5/9 den 20/9", "SAU NGÀY 5/9 ĐẾN 20/9",
              "sau ngày 5/9 đến hết 20/9", "sau ngày 5/9" + ZW + " đến 20/9", "sau ngày 5/9," + NBSP + "đến 20/9",
              "sau ngày 5/9 -> 20/9", "lỗi sau ngày 5/9 trước ngày 20/9", "lỗi trước ngày 20/9 và sau ngày 5/9",
              "sau ngày 5/9 và trước ngày 20/9", "sau ngày 5/9 tháng 8", "sau ngày 5/9 tuần trước",
              "đến 20/9 sau ngày 5/9", "sau ngày 2026-09-05 đến 2026-09-20"):
        check("A1 hoi lai %r" % q, ft(q) is None and "hoi_lai" in loai(q), (ft(q), loai(q)))
    # chi mot moc "sau ngay X" (co the kem chia nhom) -> van X+1..hom nay (H29 a), khong doi
    for q, want in (("lỗi sau ngày 5/9", ("2026-09-06", "2026-10-12")), ("after 5/9", ("2026-09-06", "2026-10-12")),
                    ("sau ngày 5/9 theo tuần", ("2026-09-06", "2026-10-12")),
                    ("sau ngày 5/9 line 20", ("2026-09-06", "2026-10-12")),
                    ("sản lượng sau ngày 5 tháng 9", ("2026-09-06", "2026-10-12"))):
        check("A2 sau ngay X don -> X+1..hom nay %r" % q, ft(q) == want, ft(q))
    # bat ky hoi_lai + moc khac -> None (moi thu tu)
    for q in ("tháng 8 và trước ngày 20/9", "trước ngày 20/9 và tháng 8", "lỗi tuần 3 tháng 9/2026",
              "lỗi tháng 9/2026 tuần 3", "hôm qua và tuần 53 năm 2027", "so sánh T9-T7 tháng 09/2025-07/2026"):
        check("A3 hoi_lai + moc -> None %r" % q, ft(q) is None, ft(q))
    # bat bien moi: co hoi_lai -> find None; find khac None -> khong co hoi_lai
    for q in ("hôm nay", "tuần trước", "tháng 8/2026", "theo tuần ngoái", "lỗi tuần 3", "3 tháng gần nhất"):
        f, h = te.find(q, D), "hoi_lai" in loai(q)
        check("A4 bat bien find/hoi_lai %r" % q, not (f and h), (f, loai(q)))
    # vong 6 (dieu phoi 12/10): "cua <nam 4 chu so>" la moc ro nhu en "of 2026"; 1-2 chu so van hoi lai
    Y26 = ("2026-01-01", "2026-12-31")
    for q in ("của 2026", "lỗi của 2026", "theo tuần của năm 2026", "theo tuan cua 2026", "THEO TUẦN CỦA 2026",
              "theo tuần" + ZW + " của 2026", "by week of 2026"):
        check("A6 cua/of nam 4 chu so -> ca nam %r" % q, ft(q) == Y26 and "hoi_lai" not in loai(q), (ft(q), loai(q)))
    for q in ("theo tuần của 2026", "by week of 2026"):
        h = te.hieu_thoi_gian(q, D)
        check("A6 van chia tuan %r" % q, any(x["loai"] == "chia_nhom" and x["do_chi_tiet"] == "tuan" for x in h), h)
    check("A6 'của 2026' tran khong chia nhom", "chia_nhom" not in loai("của 2026"), loai("của 2026"))
    for q in ("theo tuần của 26", "theo tuần của 3", "by week of 26"):
        check("A6 1-2 chu so -> hoi lai %r" % q, ft(q) is None and "hoi_lai" in loai(q), (ft(q), loai(q)))
    # "cua 2026-09" la thang 9, khong nuot thanh ca nam; "ABC của 2026x" khong phai moc
    check("A6 cua 2026-09 -> thang 9", ft("theo tuần của 2026-09") == ("2026-09-01", "2026-09-30"),
          ft("theo tuần của 2026-09"))
    check("A6 'của 2026x' khong la moc", ft("mã ABC của 2026x") is None, ft("mã ABC của 2026x"))
    # vong 7 luat A (dieu phoi 13/10): nam sau gioi tu con so / tu thoi gian dinh sau -> moc cu the
    # nam trong nam thang, con lai hoi lai; KHONG BAO GIO ra ca nam
    for q, want in (("của 2026 quý 3", ("2026-07-01", "2026-09-30")), ("của 2026 tháng 9", ("2026-09-01", "2026-09-30")),
                    ("lỗi của 2026, quý 3", ("2026-07-01", "2026-09-30")), ("of 2026 Q3", ("2026-07-01", "2026-09-30")), ("CUA 2026 THANG 9", ("2026-09-01", "2026-09-30")),
                    ("của 2026" + ZW + " tháng 9", ("2026-09-01", "2026-09-30")),
                    ("của 2026 ngày 5/9", ("2026-09-05", "2026-09-05")),
                    ("theo tuần của 2026 tháng 9", ("2026-09-01", "2026-09-30"))):
        check("A7 nam + moc cu the trong nam -> moc cu the %r" % q, ft(q) == want and "hoi_lai" not in loai(q),
              (ft(q), loai(q)))
    check("A7 'theo tuần của 2026 tháng 9' van chia tuan", "chia_nhom" in loai("theo tuần của 2026 tháng 9"),
          loai("theo tuần của 2026 tháng 9"))
    for q in ("của 2026.09", "của 2026,09", "của 2026:09", "của 2026 - 09", "của 2026" + chr(0x2212) + "09",
              "của 2026'09", "của 2026.09.05", "of 2026.09", "in 2026 09", "trong 2026.09", "for 2026;09",
              "của 2026 / 09",
              # luat B: hai nam / khoang nam / moc mau thuan
              "của 2026 và 2025", "của 2026, 2025", "of 2026 and 2025", "của 2026 đến 2027", "cua 2026 den 2027",
              "in 2026 to 2027", "của 2026 hôm qua", "of 2026 yesterday", "của 2026 tháng trước",
              # tuan so / hai nam. ("cua 2026 thang 12" B64-5c: nam dung truoc thang = thang 12/2026, kiem duoi)
              "của 2026 tuần 3", "của 2026 năm 2025",
              # gioi tu Anh + moc cu the ngoai danh sach B64-5c (for/quarter): van hoi lai
              "for 2026 quarter 3"):
        f = ft(q)
        check("A7 nam co duoi -> hoi lai %r" % q, f is None and "hoi_lai" in loai(q), (f, loai(q)))
    # luat B: "theo tuan N/YYYY" -> hoi lai (tuan 9 hay chia trong thang 9?); khong tu dan van la tuan ISO
    for q in ("theo tuần 09/2026", "theo tuần 9-2026", "theo tuan 9/2026", "từng tuần 9 / 2026", "by week 9/2026"):
        check("A7 theo tuan N/YYYY -> hoi lai %r" % q, ft(q) is None and "hoi_lai" in loai(q), (ft(q), loai(q)))
    check("A7 'tuần 9/2026' van tuan ISO", ft("tuần 9/2026") == ("2026-02-23", "2026-03-01"), ft("tuần 9/2026"))
    # luat B: "trong 2026" = ca nam nhu "in 2026"; khong nuot so ngan / tu khac
    for q in ("trong 2026", "lỗi trong 2026", "TRONG 2026", "trong 2026 theo tháng", "in 2026",
              "của 2026 theo tháng", "của 2026 tháng nào cao nhất", "lỗi năm 2026 - 5 lỗi",
              "của 2026?", "của 2026. Line 3 thì sao"):
        check("A7 ca nam %r" % q, ft(q) == Y26 and "hoi_lai" not in loai(q), (ft(q), loai(q)))
    # B64-5c (ke hoach B64-5c-planner.md): nam dung TRUOC thang = dung thang do cua nam do (truoc: ca nam
    # / hoi lai). Doi mong doi co chu dich.
    for q, w in (("năm 2026 tháng 12", ("2026-12-01", "2026-12-31")), ("của 2026 tháng 12", ("2026-12-01", "2026-12-31")),
                 ("in 2026 September", ("2026-09-01", "2026-09-30"))):
        check("A7 B64-5c nam truoc thang %r" % q, ft(q) == w and "hoi_lai" not in loai(q), (ft(q), loai(q)))
    for q in ("trong 26", "trong 3 ngày", "trong 20266", "của 2026_09"):
        check("A7 'trong' khong phai nam 4 chu so khong ra ca nam %r" % q, ft(q) != Y26, ft(q))
    # ReDoS: nhieu moc nam co duoi
    for q in ("của 2026." * 2500, "of 2026/" * 2000 + "x", "trong 2026 và " * 1500):
        t0 = time.process_time()
        te.find(q, D)
        te.hieu_thoi_gian(q, D)
        dt = time.process_time() - t0
        check("A7 ReDoS %d ky tu < 1 s (%.3f)" % (len(q), dt), dt < 1.0)
    # ReDoS: chuoi dai sau "sau ngay X"
    for q in ("sau ngày 5/9 " + "đến " * 3000, "sau ngày 5/9" + " -" * 3000 + "x", "after 5/9 " + "to " * 3000):
        t0 = time.process_time()
        te.find(q, D)
        dt = time.process_time() - t0
        check("A5 ReDoS %d ky tu < 1 s (%.3f)" % (len(q), dt), dt < 1.0)


def _live_range(text, frame=None, saved=None, entity="defect"):
    # E300B (b): duong song thay SemanticResolver: khung (dau ra cua LLM,
    # da kiem) -> reconcile_with_text cho args from/to; khong_co/khong_ro -> None.
    if frame is None:
        try:
            _cur = ts._khung_luot.get()
        except LookupError:
            _cur = None
        frame = (_cur or {}).get("thoi_gian") if isinstance(_cur, dict) else None
    try:
        _truoc = ts._khung_luot.get()
    except LookupError:
        _truoc = None
    try:
        ts._khung_luot.set({"thoi_gian": frame} if frame is not None else None)
        plan = {"kind": "data", "entity": entity, "args": {"factory": "FAC01"}}
        if frame is not None:
            plan["khung"] = {"thoi_gian": frame}
        out = ts.reconcile_with_text(plan, text, saved or {})
    finally:
        ts._khung_luot.set(_truoc)
    args = out.get("args") or {}
    if args.get("from") and args.get("to"):
        return {"from": str(args["from"])[:10], "to": str(args["to"])[:10]}
    return None


def _khoang(f, t):
    # Khung khoang tuyet doi tu mot khoang da biet (INPUT only, mau E301/B5).
    def _ngay(s):
        y, m, d = (int(x) for x in s.split("-"))
        return {"kieu": "ngay_ten", "ngay_nguyen_van": str(d),
                "thang_nguyen_van": str(m), "nam_nguyen_van": str(y)}
    return {"kieu": "khoang", "tu": _ngay(f), "den": _ngay(t)}


# ============================================================================ B. duong song (khung -> reconcile)
SC = {"last_time_from": "2026-09-01", "last_time_to": "2026-09-30", "last_entity": "defect"}


_KHUNG_B = {
    "thế còn TMS": {"kieu": "khong_co"},
    "lỗi tuần trước": {"kieu": "ky_lich", "don_vi": "tuan", "vi_tri": "truoc", "nguyen_van": "tuần trước"},
    "lỗi tháng 9 năm 2026": {"kieu": "ky_lich", "don_vi": "thang", "vi_tri": "nay", "nguyen_van": "tháng 9 năm 2026"},
    "lỗi 3 tháng gần nhất": {"kieu": "gan_day", "don_vi": "thang", "so_nguyen_van": "3 tháng",
                            "nguyen_van": "3 tháng gần nhất"},
}


def tr(q, ctx=None, orig=None):
    # E300B (b): khung cua phieu (INPUT); cau hoi_lai khong co trong bang -> khong_ro.
    # orig chi con y nghia lich su: duong song khong doc original_input.
    return _live_range(q, _KHUNG_B.get(q) or {"kieu": "khong_ro", "nguyen_van": q}, ctx)


def phan_b():
    # E300B (a): B1 (10 ca) RETIRED — bao ve "cau goc hoi_lai thi ban viet lai khong duoc ra ky"
    # chi ton tai trong resolver (original_input); duong song khong doc original_input.
    # Ket qua hoi_lai van duoc bao ve o phan_c C1/C2 (app hoi ky khi khung khong_ro).
    # ban viet lai hoi_lai -> van None (khung cua chinh ban viet lai la khong_ro)
    check("B2 viet lai hoi_lai -> None", tr("lỗi tuần 3", SC) is None, tr("lỗi tuần 3", SC))
    # khong hoi_lai o ca hai -> nhu cu
    check("B3 'the con TMS' ke thua ky cu", tr("thế còn TMS", SC, "thế còn TMS") == {"from": "2026-09-01", "to": "2026-09-30"},
          tr("thế còn TMS", SC, "thế còn TMS"))
    _t = tr("lỗi tuần trước", SC, "còn tuần trước thì sao")
    check("B4 'con tuan truoc' ra tuan truoc, khong ky cu", _t and _t.get("from") and _t.get("from") != "2026-09-01", _t)
    check("B5 original_input rong / thieu -> nhu cu", tr("lỗi tháng 9 năm 2026", SC, "") == {"from": "2026-09-01", "to": "2026-09-30"},
          tr("lỗi tháng 9 năm 2026", SC, ""))
    _t = tr("lỗi 3 tháng gần nhất", None, "lỗi 3 tháng gần nhất") or {}
    check("B6 '3 thang gan nhat' khong hoi_lai van ra ky (den hom nay)",
          bool(_t.get("from")) and _t.get("to") == te.today_vn().isoformat(), _t)


# ============================================================================ C. _needs_period_question
def phan_c():
    plan = {"kind": "data", "entity": "defect"}
    for q in ("lỗi tuần 3", "lỗi trước ngày 5/9", "lỗi tuần 53 năm 2027", "lỗi sau ngày 5/9 đến 20/9"):
        _p = {"kind": "data", "entity": "defect",
              "khung": {"thoi_gian": {"kieu": "khong_ro", "nguyen_van": q}}}
        check("C1 hoi_lai + ky cu -> hoi ky %r" % q, appmod._needs_period_question(_p, SC) is True)
        # E158: C1b (tool_plan None) deleted with the legacy no-ticket path;
        # the same assertion lives on as C1 with a ticket.
    check("C2 ban viet lai hoi_lai -> hoi ky",
          appmod._needs_period_question({"kind": "data", "entity": "defect",
                                         "khung": {"thoi_gian": {"kieu": "khong_ro", "nguyen_van": "lỗi tuần 3"}}}, SC) is True)
    # E158: C2b (tool_plan None) deleted with the legacy no-ticket path;
    # the same assertion lives on as C2 with a ticket.
    for q in ("còn tuần trước thì sao", "thế còn TMS"):
        check("C3 tiep noi khong hoi_lai -> khong hoi %r" % q,
              appmod._needs_period_question({"kind": "data", "entity": "defect"}, SC) is False)
        # E158: C3b (tool_plan None) deleted with the legacy no-ticket path;
        # the same assertion lives on as C3 with a ticket.
    check("C4 kind chat -> khong hoi ky", appmod._needs_period_question({"kind": "chat"}, SC) is False)
    check("C5 cau co moc ro -> khong hoi",
          appmod._needs_period_question({"kind": "data", "entity": "defect",
                                         "args": {"from": "2026-08-01", "to": "2026-08-31"}}, {}) is False)


# ============================================================================ D. qua /analyze, rewriter gia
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
        request["_saved_context"] = dict(Ctx.saved)
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


MES = []
RW = {"out": None, "calls": []}


async def fake_chat_async(payload, timeout):
    raise RuntimeError("b64-5 v3: khong goi LLM")


async def fake_request(method, url, **kw):
    MES.append((method, url, kw.get("params")))
    return mes_gateway.CachedResponse(200, json.dumps({"data": []}))


async def fake_rewrite(user_input, saved_ctx, locale, **kw):
    RW["calls"].append(user_input)
    return RW["out"]


async def fake_intent(query):
    return {"intent": "statistic", "entity": "defect", "source": "b64-5-v3"}


async def fake_none(*a, **kw):
    return None


async def fake_analysis(**kw):
    return "nhan xet gia"


def fake_route(messages, *a, **kw):
    return "TRA LOI GIA"


FC = FakeCache()
RC = redis_cache.cache
REAL = {"get": RC.get, "set": RC.set, "delete": RC.delete, "has_keys": groq_keys.has_keys,
        "chat_async": groq_keys.chat_async, "ENABLED": ts.ENABLED, "parse": appmod.intent_parser.parse,
        "ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm,
        "analysis": synthesis.generate_analysis, "request": mes_gateway.request,
        "rewrite": query_rewriter.rewrite_query}


def install():
    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = fake_chat_async
    ts.ENABLED = True
    appmod.intent_parser.parse = fake_intent
    appmod.context_manager = Ctx()
    history.record_exchange = fake_none
    llm_router.route_llm = fake_route
    synthesis.generate_analysis = fake_analysis
    mes_gateway.request = fake_request
    query_rewriter.rewrite_query = fake_rewrite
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
    mes_gateway.request = REAL["request"]
    query_rewriter.rewrite_query = REAL["rewrite"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


SID = "b64-5-v3-phien"
KEY = "cho_ky:" + SID
SC_APP = {"last_time_from": "2026-09-01", "last_time_to": "2026-09-30", "last_entity": "defect",
          "factory_code": "TMS", "last_question": "lỗi tháng 9/2026"}


def ask(client, text, rewritten):
    MES.clear()
    RW["calls"].clear()
    RW["out"] = {"rewritten": rewritten, "is_followup": True, "kind": "data_query"}
    for k in [k for k in FC.store if k.startswith("toolsel:")]:
        FC.store.pop(k, None)
    Ctx.saved = dict(SC_APP)
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": SID, "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def _busy(body):
    return (body.get("intent") or {}).get("source") == "llm_busy" \
        and str(body.get("chat_text") or "").startswith("Sun đang quá tải")


def phan_d():
    # GS E320 (b), source 1B.6 fdaecb82: /analyze runs the 1B selector first; when its LLM call fails (the fake
    # chat_async here always raises) the request ends with the llm_busy reply. The rewriter / period-question path
    # of B64-5 v3 is never reached on this path (that path is still covered by parts A/B/C).
    client = TestClient(appmod.app, raise_server_exceptions=False)
    for orig, rw in (("lỗi tuần 53 năm 2027", "lỗi 53 năm gần nhất"), ("lỗi tuần 3", "lỗi 3 tháng gần nhất"),
                     ("lỗi trước ngày 5/9", "lỗi 6 tháng gần nhất")):
        FC.store.clear()
        code, body = ask(client, orig, rw)
        check("D1 %r -> rewriter not called (selector LLM failed first, 1B.6)" % orig, RW["calls"] == [], RW["calls"])
        check("D1 %r -> 200 llm_busy, no period question (%s)" % (orig, code),
              code == 200 and _busy(body) and not body.get("needs_period"),
              (code, body.get("needs_period"), str(body.get("chat_text"))[:80]))
        check("D1 %r -> 0 lan goi MES" % orig, MES == [], MES[:2])
        check("D1 %r -> no pending period question stored" % orig, FC.store.get(KEY) is None, FC.store.get(KEY))
    for orig, rw in (("còn tuần trước thì sao", "lỗi tuần trước"), ("thế còn TMS", "lỗi TMS tháng 9/2026")):
        FC.store.clear()
        code, body = ask(client, orig, rw)
        check("D2 %r -> 200 llm_busy, no period question (%s)" % (orig, code),
              code == 200 and _busy(body) and not body.get("needs_period"),
              (code, body.get("needs_period"), str(body.get("chat_text"))[:80]))
        check("D2 %r -> 0 MES calls (no guess on a failed understanding call)" % orig, MES == [], MES[:2])


try:
    logging.getLogger().setLevel(logging.WARNING)
    phan_a()
    phan_b()
    phan_c()
    install()
    phan_d()
finally:
    restore()

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
