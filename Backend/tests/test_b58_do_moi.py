# -*- coding: utf-8 -*-
"""B58 — cau hoi do moi / pham vi du lieu tra loi TU DU LIEU; chat xa giao khong duoc tu neu ngay / con so.

Nhom dau vao:
  A. nhan dien: vi co dau / khong dau / viet tat "dl", en, ko; co / khong nha may (TMS, DJVN, FAC01, DJVN1,
     "nha may 1"); ca am: tu khoa so lieu ("so lieu san luong den ngay 15", "ton kho cap nhat den hom nay chua?"),
     "sl" (= san luong trong ontology), cau co so ("du lieu thang 9"), chao hoi vi / en / ko, cau dai, ReDoS.
  B. loc dau ra chat: nam, dd/mm, "thang N", Q3 / quy 3, so chu + don vi ("ba line"), %, so le; GIU ma nha may /
     model / may (TMS, DJVN, FAC01, CA01, TMS-023-0001) va cau chao khong so.
  C. answer(): kho bat (doc dung SQL hang, dung ma), kho tat, DwUnavailable, loi la, thieu mot nha may, ban sao None,
     min/max None, GO_LIVE_MONTH doc luc goi (khong viet cung), thang dang mo theo ban sao, locale vi/en/ko/la,
     cache 1 gio (loi khong cache).
  D. muc app: POST /analyze qua TestClient — cau do moi -> intent data_freshness, 0 lan route_llm; "Hi" ma LLM
     bia "6/2024" -> thay cau co dinh; cau chao sach giu nguyen; prompt chat co luat "Never state dates".
  E. dot bien: bo guard, bo ca am tu khoa so lieu, viet cung GO_LIVE, bo loc so -> bo test phai bat.
Chay:  python tests/test_b58_do_moi.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw / Redis / DB.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import contextlib
import io
import json
import os
import sys
import time
from datetime import date, datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b58"
BASES = {"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084",
         "FAC01": "http://113.test:9082", "DJVN1": "http://113.test:9083"}
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@sun_dw:5432/sun_core",
    "DW_READER_PASSWORD": "Pw!b58#x", "MES_FACTORY_BASE_URLS": json.dumps(BASES),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-b58",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b58:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from app.adapters import dw_reader  # noqa: E402
from app.dw import build_core  # noqa: E402
from app.services import data_freshness as fr  # noqa: E402
from app.adapters.dw_reader import VN_TZ  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ----------------------------------------------------------------------------- A. nhan dien
POS_VI = ["Số liệu đến ngày nào?", "so lieu den ngay nao", "dữ liệu cập nhật khi nào", "du lieu cap nhat khi nao",
          "dl cap nhat luc nao", "có dữ liệu từ tháng mấy", "Sun có dữ liệu từ khi nào?", "dữ liệu mới nhất là ngày nào",
          "dữ liệu cũ nhất là ngày nào", "cập nhật đến ngày nào rồi", "dữ liệu được cập nhật lần cuối khi nào",
          "phạm vi dữ liệu của Sun", "SỐ LIỆU ĐẾN NGÀY NÀO"]
POS_EN = ["data up to when", "When was the data last updated?", "How far back does the data go?",
          "What is the latest date in the data?"]
POS_KO = ["데이터 언제까지 있어요?", "데이터는 몇 월부터 있나요?", "최신 데이터 날짜가 언제예요?", "데이터 마지막 업데이트 언제?"]
POS_FAC = {"số liệu TMS đến ngày nào": ["FAC01"], "dữ liệu DJVN cập nhật đến đâu": ["DJVN1"],
           "dl FAC01 den ngay nao": ["FAC01"], "DJVN1 데이터 언제까지": ["DJVN1"],
           "data of TMS and DJVN up to when": ["FAC01", "DJVN1"], "TMS 공장 데이터 언제까지": ["FAC01"],
           "dữ liệu đến ngày nào": ["FAC01", "DJVN1"]}
NEG = ["sản lượng TMS tháng 8/2026", "Hi", "Hello", "bạn là ai", "dữ liệu tồn kho DJVN tháng 9",
       "số liệu sản lượng đến ngày 15", "tồn kho cập nhật đến hôm nay chưa?", "ton kho cap nhat den hom nay chua",
       "sl đến ngày nào", "cho mình xem số liệu", "dữ liệu tháng 9 có chưa", "số liệu đến ngày 15 chưa",
       "production data up to when", "생산 데이터 언제까지", "재고 데이터 언제까지", "OEE cập nhật khi nào",
       "số liệu lỗi đến ngày nào", "cảm ơn bạn", "tại sao Sun trả lời lỗi?", "dữ liệu tuần này",
       "data of line CA01", "show me the data", "mất dữ liệu rồi", "안녕하세요", "dữ liệu tồn kho cập nhật khi nào",
       "dữ liệu kế hoạch đến ngày nào", "", None, "dữ liệu đến ngày nào " + "x" * 300]

for q in POS_VI + POS_EN + POS_KO + list(POS_FAC):
    check("A do moi %r" % q, fr.is_freshness_question(q))
for q in NEG:
    check("A khong phai do moi %r" % (q if q is None else q[:60]), not fr.is_freshness_question(q))
for q, want in POS_FAC.items():
    got, unk = fr.factories_in(q)
    check("A nha may %r -> %s (%s)" % (q, want, got), got == want and unk is None)
got, unk = fr.factories_in("nhà máy 1 số liệu đến ngày nào")
check("A 'nha may 1' -> ca hai + bao la (%s, %s)" % (got, unk),
      fr.is_freshness_question("nhà máy 1 số liệu đến ngày nào") and got == ["FAC01", "DJVN1"] and unk == "1")
got, unk = fr.factories_in("2공장 데이터 언제까지")
check("A '2공장' -> ca hai + bao la (%s, %s)" % (got, unk),
      fr.is_freshness_question("2공장 데이터 언제까지") and got == ["FAC01", "DJVN1"] and unk == "2")
got, unk = fr.factories_in("FAC01_CLOUD dữ liệu đến ngày nào")
check("A FAC01_CLOUD -> FAC01 (%s)" % got, got == ["FAC01"])
# ky tu la: NBSP / tab / hoa giu nhan; ZWSP chen giua tu -> khong chac -> khong nhan (di luong thuong);
# surrogate le / NUL khong lam vang loi.
check("A NBSP + tab", fr.is_freshness_question("số\xa0liệu\tđến ngày nào"))
check("A ZWSP giua tu -> khong nhan", not fr.is_freshness_question("số​liệu đến ngày nào"))
for q in ("dữ liệu đến ngày nào \ud800", "dữ liệu\x00 đến ngày nào", "​​", "   "):
    try:
        fr.is_freshness_question(q)
        fr.factories_in(q)
        fr.guard_chat_reply(q, "vi")
        ok = True
    except Exception:
        ok = False
    check("A ky tu la khong vang %r" % q, ok)
check("A cau '   ' khong nhan", not fr.is_freshness_question("   "))
for long_q in ("dữ liệu " + "cập nhật " * 25, "so lieu den " * 18, "데이터 " * 40 + "언제까지"):
    t0 = time.process_time()
    fr.is_freshness_question(long_q)
    fr._has_unsourced_fact(long_q * 20)
    check("A ReDoS %d ky tu < 0.3 s" % len(long_q), time.process_time() - t0 < 0.3)

# ----------------------------------------------------------------------------- B. loc dau ra chat
BAD = ["Dữ liệu được cập nhật đến tháng 6/2024.", "Mình có dữ liệu từ 2024", "Hiện có 3 line đang chạy", "Có ba line",
       "Dữ liệu quý 3", "Báo cáo Q3", "OEE thường đạt 85%", "data through June", "three months of data",
       "데이터는 6월까지", "3개 라인", "the 3rd shift", "updated 15/08", "dữ liệu đến tháng bảy", "２０２４年"]
GOOD = ["Xin chào, mình là Sun", "Chào bạn! Mình có thể giúp gì về TMS/DJVN/FAC01?", "Máy TMS-023-0001 và model CA01",
        "Chúc bạn một ngày tốt lành!", "I am Sun. Hello!", "저는 Sun입니다", "Việt Nam ngày nay", "quy trình ISO",
        "Mình đang bận xử lý, bạn hỏi lại giúp mình nhé. Nếu cần số liệu, bạn nêu rõ nhà máy (TMS/DJVN) và mốc "
        "thời gian giúp mình.", "DJVN1 và FAC01_CLOUD"]
for s in BAD:
    out = fr.guard_chat_reply(s, "vi")
    check("B thay %r" % s, out == fr._FIXED["vi"])
for s in GOOD:
    check("B giu %r" % s, fr.guard_chat_reply(s, "vi") == s)
check("B en / ko / la", fr.guard_chat_reply("since 2024", "en") == fr._FIXED["en"]
      and fr.guard_chat_reply("2024년", "ko") == fr._FIXED["ko"] and fr.guard_chat_reply("2024", "ja") == fr._FIXED["en"]
      and fr.guard_chat_reply("2024", None) == fr._FIXED["vi"])
check("B None / rong giu", fr.guard_chat_reply(None, "vi") is None and fr.guard_chat_reply("", "vi") == "")
for loc in ("vi", "en", "ko"):
    check("B cau co dinh %s khong tu neu so" % loc, fr._has_unsourced_fact(fr._FIXED[loc]) is None)


# ----------------------------------------------------------------------------- C. answer()
class Kho:
    snap = {"FAC01": date(2026, 10, 3), "DJVN1": date(2026, 10, 3)}
    span = {"FAC01": (date(2025, 1, 1), date(2026, 10, 2)), "DJVN1": (date(2026, 6, 1), date(2026, 10, 2))}
    exc = {}            # ma -> ngoai le
    calls = []


async def fake_snapshot(code):
    Kho.calls.append(("snap", code))
    if code in Kho.exc:
        raise Kho.exc[code]
    return Kho.snap.get(code)


class Conn:
    async def fetch(self, sql, *args):
        Kho.calls.append(("sql", sql, args))
        first, last = Kho.span.get(args[0], (None, None))
        return [{"first_date": first, "last_date": last}]


@contextlib.asynccontextmanager
async def fake_ket_noi():
    yield Conn()


REAL = {"snap": dw_reader.snapshot_date, "kn": dw_reader._ket_noi, "gl": dict(build_core.GO_LIVE_MONTH)}
NOW = datetime(2026, 10, 6, 14, 5, tzinfo=VN_TZ)


def reset_kho():
    Kho.snap = {"FAC01": date(2026, 10, 3), "DJVN1": date(2026, 10, 3)}
    Kho.span = {"FAC01": (date(2025, 1, 1), date(2026, 10, 2)), "DJVN1": (date(2026, 6, 1), date(2026, 10, 2))}
    Kho.exc = {}
    Kho.calls = []
    fr._cache.clear()
    os.environ["DW_READ_ENABLED"] = "true"


def run(facs, loc="vi", now=NOW, unknown=None):
    return asyncio.run(fr.answer(facs, loc, now, unknown=unknown))


def test_golive_doc_luc_goi():
    """GO_LIVE_MONTH doi -> cau tra loi doi theo (khong viet cung 06/2026)."""
    reset_kho()
    build_core.GO_LIVE_MONTH["DJVN1"] = "2026-07"
    try:
        t = run(["DJVN1"])
        return "07/2026" in t and "06/2026" not in t.split("DJVN dùng MES")[1]
    finally:
        build_core.GO_LIVE_MONTH.clear()
        build_core.GO_LIVE_MONTH.update(REAL["gl"])


dw_reader.snapshot_date = fake_snapshot
dw_reader._ket_noi = fake_ket_noi
try:
    reset_kho()
    t = run(["FAC01", "DJVN1"])
    sqls = [c for c in Kho.calls if c[0] == "sql"]
    check("C kho bat: SQL hang + dung ma (%s)" % sqls,
          [c[2] for c in sqls] == [("FAC01",), ("DJVN1",)] and all(c[1] == fr.SQL_OUTPUT_SPAN for c in sqls))
    check("C kho bat: ngay ban sao / dau / cuoi tu kho (%r)" % t[:300],
          "**TMS**" in t and "**DJVN**" in t and "03/10/2026" in t and "01/01/2025" in t and "02/10/2026" in t
          and "01/06/2026" in t)
    check("C thang mo 10/2026 + gio VN 14:05", "Từ tháng 10/2026" in t and "14:05 giờ VN" in t)
    check("C DJVN dung MES that tu GO_LIVE_MONTH", "DJVN dùng MES thật từ tháng 06/2026" in t
          and t.count("DJVN dùng MES") == 1)
    check("C GO_LIVE doc luc goi (patch 2026-07)", test_golive_doc_luc_goi())
    reset_kho()
    build_core.GO_LIVE_MONTH.clear()
    try:
        t = run(["DJVN1"])
        check("C GO_LIVE rong -> khong noi moc (%r)" % t[-120:], "MES thật từ" not in t)
    finally:
        build_core.GO_LIVE_MONTH.update(REAL["gl"])
    # ban sao 30/09 -> thang 9 chua dong (ban sao chua co ca ngay 30)
    reset_kho()
    Kho.snap["FAC01"] = date(2026, 9, 30)
    t = run(["FAC01"])
    check("C ban sao 30/09 -> mo tu 09/2026 (%r)" % t, "Từ tháng 09/2026" in t and "30/09/2026" in t)
    reset_kho()
    Kho.snap["FAC01"] = date(2026, 10, 1)
    t = run(["FAC01"], now=datetime(2026, 11, 2, 8, 0, tzinfo=VN_TZ))
    check("C ban sao 01/10, hoi 02/11 -> mo tu 10/2026 (%r)" % t, "Từ tháng 10/2026" in t and "08:00" in t)
    # kho tat
    reset_kho()
    os.environ["DW_READ_ENABLED"] = "false"
    t = run(["FAC01", "DJVN1"])
    check("C kho tat: noi thang, 0 lan doc kho (%r)" % t[:200],
          Kho.calls == [] and t.count("đang tắt") == 2 and "03/10" not in t and "2025" not in t
          and "14:05 giờ VN" in t)
    # DwUnavailable ca hai
    reset_kho()
    Kho.exc = {"FAC01": dw_reader.DwUnavailable("qua thoi gian"), "DJVN1": dw_reader.DwUnavailable("x")}
    t = run([])
    check("C DwUnavailable: 'Chưa đọc được kho', khong ngay kho (%r)" % t[:200],
          t.count("Chưa đọc được kho") == 2 and "03/10" not in t and "2025" not in t)
    check("C loi khong cache", fr._cache == {})
    # loi la (khong phai DwUnavailable) -> van tra loi, khong 500
    reset_kho()
    Kho.exc = {"DJVN1": RuntimeError("bat ngo")}
    t = run([])
    check("C thieu mot nha may: TMS co ngay, DJVN noi chua doc (%r)" % t,
          "01/01/2025" in t and t.split("**DJVN**")[1].count("Chưa đọc được kho") == 1
          and "01/06/2026" not in t)
    check("C cache chi giu nha may doc duoc", list(fr._cache) == ["FAC01"])
    # ban sao None / min-max None
    reset_kho()
    Kho.snap["FAC01"] = None
    Kho.span["FAC01"] = (None, None)
    t = run(["FAC01"])
    check("C ban sao None + kho rong (%r)" % t,
          "Chưa đọc được ngày bản sao" in t and "chưa có dòng sản lượng" in t and "Mọi câu hỏi số liệu" in t)
    reset_kho()
    Kho.span["FAC01"] = (date(2025, 1, 1), None)
    t = run(["FAC01"])
    check("C max None -> khong nua khoang (%r)" % t, "chưa có dòng sản lượng" in t and "01/01/2025" not in t)
    # cache 1 gio
    reset_kho()
    run(["FAC01"])
    n = len(Kho.calls)
    run(["FAC01"])
    check("C cache: lan hai 0 lan doc kho", len(Kho.calls) == n == 2)
    k = "FAC01"
    fr._cache[k] = (fr._cache[k][0] - fr.CACHE_S - 1, fr._cache[k][1])
    run(["FAC01"])
    check("C cache het han -> doc lai", len(Kho.calls) == 4)
    # locale
    reset_kho()
    te, tk, tj, tn = run(["DJVN1"], "en"), run(["DJVN1"], "ko"), run(["DJVN1"], "ja-JP"), run(["DJVN1"], None)
    check("C en", "The MES copy" in te and "since 06/2026" in te and "Vietnam time" in te)
    check("C ko", "사본" in tk and "06/2026" in tk and "베트남" in tk)
    check("C locale la -> en, None -> vi", "The MES copy" in tj and "Bản sao MES" in tn)
    t = run(["FAC01", "DJVN1"], unknown="1")
    check("C nha may la -> bao ro + ca hai", t.startswith("Mình không rõ \"nhà máy 1\"") and "**TMS**" in t
          and "**DJVN**" in t)
    t = run(["XYZ9"])
    check("C ma la -> ca hai nha may", "**TMS**" in t and "**DJVN**" in t)
    # gio UTC (113) -> doi gio VN: 31/10 17:30 UTC = 01/11 00:30 VN; ban sao 01/11 -> thang 10 da dong
    from datetime import timezone as _tz
    reset_kho()
    Kho.snap["FAC01"] = date(2026, 11, 1)
    t = run(["FAC01"], now=datetime(2026, 10, 31, 17, 30, tzinfo=_tz.utc))
    check("C gio UTC -> 00:30 VN, mo tu 11/2026 (%r)" % t, "00:30 giờ VN" in t and "Từ tháng 11/2026" in t)
    reset_kho()
    Kho.snap["FAC01"] = date(2025, 12, 31)
    t = run(["FAC01"], now=datetime(2026, 1, 1, 0, 30, tzinfo=VN_TZ))
    check("C ranh nam: ban sao 31/12 -> mo tu 12/2025 (%r)" % t, "Từ tháng 12/2025" in t)
    reset_kho()
    Kho.snap["FAC01"] = date(2026, 1, 1)
    t = run(["FAC01"], now=datetime(2026, 1, 1, 0, 30, tzinfo=VN_TZ))
    check("C ranh nam: ban sao 01/01 -> mo tu 01/2026 (%r)" % t, "Từ tháng 01/2026" in t)
    # cờ DW_READ_ENABLED=0 / no la TAT; loi kho khong lo ra cau tra loi
    for v in ("0", "no", ""):
        reset_kho()
        os.environ["DW_READ_ENABLED"] = v
        t = run(["FAC01"])
        check("C DW_READ_ENABLED=%r -> tat, 0 doc kho" % v, "đang tắt" in t and Kho.calls == [])
    reset_kho()
    Kho.exc = {"FAC01": dw_reader.DwUnavailable("ConnectionError: host 172.16.9.9:5432 qua thoi gian")}
    t = run(["FAC01"])
    check("C loi kho khong lo host / thong diep (%r)" % t, "172.16" not in t and "qua thoi gian" not in t)
finally:
    dw_reader.snapshot_date = REAL["snap"]
    dw_reader._ket_noi = REAL["kn"]
    build_core.GO_LIVE_MONTH.clear()
    build_core.GO_LIVE_MONTH.update(REAL["gl"])

# ----------------------------------------------------------------------------- D. muc app
from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.ai import llm_router  # noqa: E402


class Ctx:
    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        SAVED_MSG.append(kw)

    async def get_context(self, session_id):
        return {}

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


ROUTE = []
SAVED_MSG = []
LLM_REPLY = ["Xin chào, mình là Sun"]


def fake_route(messages, *a, **kw):
    ROUTE.append(messages)
    return LLM_REPLY[0]


async def fake_record(**kw):
    return None


APP_REAL = {"ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm}
client = TestClient(appmod.app, raise_server_exceptions=False)


def ask(text, locale="vi", factory=None):
    ROUTE.clear()
    SAVED_MSG.clear()
    reset_kho()
    ctx = {"locale": locale, "session_id": "b58"}
    if factory:
        ctx["factoryCode"] = factory
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", **(ctx or {})}}, headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def app_guard_ok():
    """'Hi' + LLM bia 6/2024 -> cau co dinh; True neu dung."""
    LLM_REPLY[0] = "Chào bạn! Dữ liệu được cập nhật đến tháng 6/2024."
    code, body = ask("Hi")
    return code == 200 and body.get("chat_text") == fr._FIXED["vi"] and len(ROUTE) == 1


appmod.context_manager = Ctx()
history.record_exchange = fake_record
llm_router.route_llm = fake_route
dw_reader.snapshot_date = fake_snapshot
dw_reader._ket_noi = fake_ket_noi
try:
    for q, loc in (("Số liệu đến ngày nào?", "vi"), ("so lieu TMS den ngay nao", "vi"),
                   ("What is the latest date in the data?", "en"), ("데이터 언제까지 있어요?", "vi")):
        code, body = ask(q, loc)
        t = body.get("chat_text") or ""
        check("D %r -> data_freshness, 0 route_llm (%s, %r)" % (q, body.get("intent"), t[:80]),
              code == 200 and body.get("intent") == {"intent": "data_freshness", "source": "data"}
              and ROUTE == [] and "03/10/2026" in t and body.get("planner_result") == {"data": [], "count": 0})
        check("D %r luu lich su" % q, any(m.get("role") == "assistant" and m.get("content") == t for m in SAVED_MSG))
    code, body = ask("데이터 언제까지 있어요?", "vi")
    check("D cau Han -> tra loi tieng Han", "사본" in (body.get("chat_text") or ""))
    code, body = ask("số liệu TMS đến ngày nào", "vi")
    check("D chi TMS", "**TMS**" in body.get("chat_text", "") and "**DJVN**" not in body.get("chat_text", ""))
    os.environ["DW_READ_ENABLED"] = "false"
    ROUTE.clear()
    r = goi_analyze(client, "/analyze", json={"input": "dữ liệu đến ngày nào", "context": {"mesToken": "token-test-b111-gia", "locale": "vi", "session_id": "b58"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    check("D kho tat qua app: noi thang, 0 route_llm", r.status_code == 200 and "đang tắt" in r.json().get("chat_text", "")
          and ROUTE == [])
    check("D 'Hi' + LLM bia 6/2024 -> cau co dinh", app_guard_ok())
    LLM_REPLY[0] = "Xin chào, mình là Sun — trợ lý MES."
    code, body = ask("Hi")
    check("D 'Hi' cau sach giu nguyen", body.get("chat_text") == LLM_REPLY[0] and body.get("intent", {}).get("intent") == "chat")
    sys_prompt = ROUTE[0][0]["content"] if ROUTE else ""
    check("D prompt chat co luat khong neu ngay / so", "Never state dates" in sys_prompt)
    LLM_REPLY[0] = "I'm Sun. Data is available up to Q3 2024."
    code, body = ask("Hello, what is your name?", "en")
    check("D en: LLM bia Q3 -> cau co dinh en (%s, %r)" % (body.get("intent"), body.get("chat_text", "")[:80]),
          body.get("chat_text") == fr._FIXED["en"])

    # ------------------------------------------------------------------------- E. dot bien
    def mutant_detected(name, apply, undo, probe):
        apply()
        try:
            ok = probe()
        finally:
            undo()
        check("E dot bien '%s' bi bat" % name, not ok)

    real_guard = fr.guard_chat_reply
    mutant_detected("bo guard", lambda: setattr(fr, "guard_chat_reply", lambda r, l: r),
                    lambda: setattr(fr, "guard_chat_reply", real_guard), app_guard_ok)
    real_dw, real_ent = fr._DATA_WORD, fr._entity_in
    import re as _re

    def _bo_am():
        fr._DATA_WORD = _re.compile(r"(?!x)x")
        fr._entity_in = lambda t: None

    def _tra_am():
        fr._DATA_WORD, fr._entity_in = real_dw, real_ent

    mutant_detected("bo ca am tu khoa so lieu", _bo_am, _tra_am,
                    lambda: not fr.is_freshness_question("dữ liệu tồn kho cập nhật khi nào"))
    real_gl = fr._go_live
    dw_reader.snapshot_date = fake_snapshot
    dw_reader._ket_noi = fake_ket_noi
    mutant_detected("viet cung GO_LIVE", lambda: setattr(fr, "_go_live", lambda c: "06/2026" if c == "DJVN1" else None),
                    lambda: setattr(fr, "_go_live", real_gl), test_golive_doc_luc_goi)
    real_has = fr._has_unsourced_fact
    mutant_detected("bo loc so trong guard", lambda: setattr(fr, "_has_unsourced_fact", lambda r: None),
                    lambda: setattr(fr, "_has_unsourced_fact", real_has),
                    lambda: fr.guard_chat_reply("Có 3 line", "vi") == fr._FIXED["vi"])
finally:
    appmod.context_manager = APP_REAL["ctx"]
    history.record_exchange = APP_REAL["record"]
    llm_router.route_llm = APP_REAL["route"]
    dw_reader.snapshot_date = REAL["snap"]
    dw_reader._ket_noi = REAL["kn"]
    for k, v in SAVED.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v

print("%d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi" if fails == 0 else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
