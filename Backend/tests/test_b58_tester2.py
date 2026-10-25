# -*- coding: utf-8 -*-
"""B58 tester vong 2 (mien KHONG Groq/MES) — ca moi khong trung ma trai coder/tester vong 1.

Nhom:
  F. Moc TUONG LAI gan voi do moi du lieu ("tuan sau", "tomorrow", "next week", 다음 주/다음달) KHONG duoc
     _REL_STRONG/_REL_WEAK nhan dien -> loi lot nguyen van qua guard_chat_reply o nhanh chinh (_chat_via_llm).
     Day la PHAI SUA (cung loai "bo loc dau ra LLM chi bat mot chieu thoi gian" da ghi trong ca-bien-thuong-gap,
     nhung la moc TUONG LAI chu khong phai moc QUA KHU ma vong 1 da bat).
  D. Cau tra loi THAT tu bang (answer_about_result co ngay/so thuc) KHONG duoc guard rutit hay thay the, va
     KHONG di qua LLM chat khi da co cau tra loi that (route_llm khong goi); khi ca cong thuc offline va LLM-bang
     deu khong tra loi duoc, nhanh du phong CUNG goi _chat_via_llm nen van di qua guard — bao dam sua guard
     khong lam mat so thuc o nhanh thanh cong, ma van canh nhanh du phong.
  X. Tinh (regex) moi noi THUC SU GOI route_llm trong app.py chi nam trong _chat_via_llm hoac proxy tho
     /v1/chat/completions — khong co nhanh moi nao goi LLM roi tra thang cho nguoi dung ma khong qua guard.
  G. Vong 3 (sau khi coder sua mocdiv tuong lai cua nhom F): cac dang MOC TUONG LAI pho bien khac van LOT qua
     guard_chat_reply o nhanh chinh — "sang tuan"/"sang nam" (noi thuong ngay thay cho "tuan sau"/"nam sau"),
     va "next <thu trong tuan>" / "thu Hai...tro/chu nhat toi" (EN/VI). PHAI SUA.
Chay: python tests/test_b58_tester2.py (tu Backend). Khong Groq/MES/Redis thuc.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-b58t2"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false",
    "DW_READ_ENABLED": "false", "DW_READ_DSN": "postgresql://sun_reader@kho-b58t2.invalid:5432/sun_core",
    "DW_READER_PASSWORD": "Pw!b58t2#Bi",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1", "DJVN": "http://127.0.0.1:1"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-b58t2",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b58t2:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from app.services import data_freshness as fr  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, ("— " + str(info)[:300]) if info else "")


# ============================================================================ F. moc TUONG LAI bia (PHAI SUA)
# LLM co the hua hen cap nhat trong tuong lai (vi pham luat 5 giong het "cap nhat den thang 6/2024" nhung
# chieu nguoc lai) — guard_chat_reply hien KHONG bat duoc vi _REL_STRONG/_REL_WEAK thieu "sau"/"next"/"tomorrow"/
# "다음". Neu coder da sua, cac dong duoi se PASS; hien tai (b86e701) se LOT (SAI) — dung lam bang chung PHAI SUA.
FUTURE_LEAK = [
    "Dữ liệu sẽ được cập nhật vào tuần sau.",
    "Số liệu sẽ cập nhật tháng sau.",
    "Data will be updated tomorrow.",
    "Data will be refreshed next week.",
    "My data covers through next month.",
    "데이터는 다음 주에 업데이트됩니다.",
    "데이터는 다음달까지 반영됩니다.",
]
for s in FUTURE_LEAK:
    check("F thay %r (moc tuong lai bia, hien PHAI SUA)" % s,
          fr.guard_chat_reply(s, "vi") == fr._FIXED["vi"], fr._has_unsourced_fact(s))
# Doi chung: cau tuong lai KHONG lien quan do moi du lieu (khong co chu the) van phai giu nguyen — tranh sua qua tay.
for s in ("Hẹn gặp bạn tuần sau nhé!", "Tuần sau mình rảnh hơn.", "See you next week!"):
    check("F giu nguyen (khong chu the do moi) %r" % s, fr.guard_chat_reply(s, "vi") == s)

# ============================================================================ D. khong lam mat so / ngay THAT tu bang
from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.ai import llm_router  # noqa: E402
from app.ai import synthesis  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.planner import tool_selector  # noqa: E402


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


ROUTE, SAVED_MSG = [], []


def fake_route(messages, *a, **kw):
    ROUTE.append(messages)
    return "Chào bạn! Dữ liệu được cập nhật đến tháng 6/2024."  # neu lo goi toi day thi phai bi guard thay


async def fake_record(**kw):
    return None


TS_REAL = (tool_selector.ENABLED, tool_selector.select)
GLR_REAL = redis_cache.cache.get_last_result
AAR_REAL = synthesis.answer_about_result
APP_REAL = {"ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm}
client = TestClient(appmod.app, raise_server_exceptions=False)


def ask(text, locale="vi"):
    ROUTE.clear()
    SAVED_MSG.clear()
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": locale, "session_id": "b58t2"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


REAL_ANSWER = "Sản lượng TMS ngày 05/10/2026 đạt 1.200 sản phẩm, tăng so với 950 sản phẩm hôm trước."
appmod.context_manager = Ctx()
history.record_exchange = fake_record
llm_router.route_llm = fake_route
try:
    async def sel_about(*a, **kw):
        return {"kind": "about_result"}
    tool_selector.ENABLED = True
    tool_selector.select = sel_about

    async def has_rows(session_id):
        return [{"factoryCode": "FAC01", "date": "2026-10-05", "qty": 1200}]
    redis_cache.cache.get_last_result = has_rows

    async def fake_aar(question, rows, locale="vi", source=None):
        return REAL_ANSWER
    synthesis.answer_about_result = fake_aar

    code, body = ask("vì sao sản lượng hôm nay vậy?")
    check("D cau tra loi THAT (co ngay/so) giu nguyen, khong bi guard thay",
          body.get("chat_text") == REAL_ANSWER, body.get("chat_text"))
    check("D khong di qua LLM chat khi da co cau tra loi THAT tu bang (route_llm khong goi)",
          ROUTE == [], ROUTE)
    check("D lich su luu dung cau tra loi THAT (khong bi rong hoa)",
          any(m.get("content") == REAL_ANSWER for m in SAVED_MSG), SAVED_MSG)

    # D2. answer_about_result THAT BAI (None) va cong thuc offline cung khong tra loi duoc (cau hoi khong
    # khop cot nao trong rows gia) -> nhanh du phong goi _chat_via_llm — van phai di qua guard (khong lo "6/2024").
    async def fake_aar_none(question, rows, locale="vi", source=None):
        return None
    synthesis.answer_about_result = fake_aar_none
    code, body = ask("vì sao sản lượng hôm nay vậy, giải thích nguyên nhân sâu xa?")
    check("D2 nhanh du phong co goi LLM (cong thuc offline khong khop cau hoi nay)", len(ROUTE) >= 1, ROUTE)
    check("D2 nhanh du phong van di qua guard (khong lo 6/2024 that ra tu LLM)",
          "6/2024" not in (body.get("chat_text") or "") and body.get("chat_text") == fr._FIXED["vi"],
          body.get("chat_text"))
finally:
    tool_selector.ENABLED, tool_selector.select = TS_REAL
    redis_cache.cache.get_last_result = GLR_REAL
    synthesis.answer_about_result = AAR_REAL
    appmod.context_manager = APP_REAL["ctx"]
    history.record_exchange = APP_REAL["record"]
    llm_router.route_llm = APP_REAL["route"]

# ============================================================================ G. moc TUONG LAI pho bien khac
# (vong 3) van LOT guard — "sang tuan/sang nam" (noi thuong ngay thay "tuan sau"/"nam sau"), va
# "next <thu>"/"thu ...toi"/"chu nhat toi" (chi co "tuan/thang/nam/quy sau|toi" trong _REL_STRONG, khong co
# "sang" hay ten thu trong tuan). PHAI SUA — cung loai "bo loc chi bat mot phan dang cau" da ghi nhan.
G_FUTURE_LEAK = [
    "Dữ liệu sẽ đồng bộ sang tuần.",
    "Số liệu sẽ cập nhật sang năm.",
    "Dữ liệu sẽ cập nhật vào thứ Hai tới.",
    "Dữ liệu sẽ cập nhật chủ nhật tới.",
    "Data will be updated next Monday.",
    "Data will be refreshed by next Tuesday.",
]
for s in G_FUTURE_LEAK:
    check("G thay %r (moc tuong lai pho bien khac, PHAI SUA)" % s,
          fr.guard_chat_reply(s, "vi") == fr._FIXED["vi"], fr._has_unsourced_fact(s))
# Doi chung: cau khong co chu the do moi van phai giu nguyen du co "sang tuan/nam" / "next Monday".
for s in ("Sang tuần mình họp lại nhé.", "Sang năm công ty sẽ mở rộng thêm line.",
          "See you next Monday!"):
    check("G giu nguyen (khong chu the do moi) %r" % s, fr.guard_chat_reply(s, "vi") == s)

# ============================================================================ X. tinh: moi noi THUC SU GOI
# route_llm trong app.py chi nam trong _chat_via_llm hoac proxy /v1/chat/completions tho (khong phai duong
# chat cua FE). Bo qua dong import / dong comment (chi nhac ten ham, khong goi).
APP_SRC = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()


def _line_of(src, i):
    start = src.rfind("\n", 0, i) + 1
    end = src.find("\n", i)
    return src[start:end if end != -1 else len(src)]


def _span_skip_own_def(start_pat, end_pat, src):
    """Vung tu dong co start_pat den dong KE TIEP khop end_pat SAU dong dinh nghia chinh ham/route do
    (bo qua lan khop dau tien, vi dong dau tien sau decorator/ten ham thuong chinh la dong dinh nghia do)."""
    m = re.search(start_pat, src)
    if not m:
        return None
    rest = src[m.end():]
    matches = list(re.finditer(end_pat, rest))
    if len(matches) >= 2:
        end = m.end() + matches[1].start()
    elif matches:
        end = m.end() + matches[0].start()
    else:
        end = len(src)
    return m.start(), end


chat_span = _span_skip_own_def(r"async def _chat_via_llm\(", r"\n        async def ", APP_SRC)
proxy_span = _span_skip_own_def(r"@app\.post\(\"/v1/chat/completions\"\)",
                                 r"\n(?:@app\.|async def |def |class )", APP_SRC)
calls = []
for m in re.finditer(r"\broute_llm\b", APP_SRC):
    ln = _line_of(APP_SRC, m.start()).strip()
    if ln.startswith(("from ", "import ", "#")):
        continue  # chi nhac ten (import / comment), khong phai loi goi thuc
    calls.append(m.start())

check("X tim duoc than ham _chat_via_llm", chat_span is not None)
check("X tim duoc proxy /v1/chat/completions", proxy_span is not None)
check("X co it nhat 1 loi goi route_llm THUC SU trong _chat_via_llm (con dung ham cu, khong bi xoa nham)",
      chat_span is not None and any(chat_span[0] <= c < chat_span[1] for c in calls), calls)
check("X proxy tho co loi goi route_llm rieng (khong dung chung _chat_via_llm)",
      proxy_span is not None and any(proxy_span[0] <= c < proxy_span[1] for c in calls), calls)
if chat_span and proxy_span:
    outside = [c for c in calls
               if not (chat_span[0] <= c < chat_span[1]) and not (proxy_span[0] <= c < proxy_span[1])]
    check("X khong co nhanh moi nao goi route_llm THUC SU ngoai _chat_via_llm / proxy tho (bo qua guard luat 5)",
          outside == [], [( c, _line_of(APP_SRC, c)) for c in outside])

for k, v in SAVED.items():
    if v is None:
        os.environ.pop(k, None)
    else:
        os.environ[k] = v

print("%d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi" if fails == 0 else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
