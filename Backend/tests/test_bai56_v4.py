# -*- coding: utf-8 -*-
"""BAI 56 vong 4 — dau-cuoi qua /analyze (0 Groq, 0 MES, DB tat, LLM gia) + cac kiem mot cho quyet ngon ngu.

Yeu cau coordinator (xong can test dau-cuoi): cau chat -> /analyze -> nhanh moi, vi / en / ko:
  A. chat xa giao co con so/ngay bia -> guard thay cau co dinh df_co_dinh (nay nam o khung_tra_loi), dung ngon ngu, ca khi locale la
     gia tri la: 'ko-KR', '  KO  ', 'ko​' (ky tu do rong), 'fr' (-> en), 'ja' (-> en), 123 (-> vi), '' (-> vi).
  B. hoi 'so lieu den ngay nao' (nhanh data_freshness) trong 3 ngon ngu: cau tra loi lay tu ktl df_*.
  C. locale tho vao ktl.ngon_ngu, khong qua str() truoc: ten_goi_map.nhan_loai, truy_vet ghi chu kho hong, moc_noi_tai.
Chay: python tests/test_bai56_v4.py (tu Backend)."""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-bai56v4"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1", "DJVN": "http://127.0.0.1:1"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-bai56v4",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://b56:x@127.0.0.1:1/khong_co",
}
os.environ.update(ENV)
import logging  # noqa: E402

logging.disable(logging.CRITICAL)

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.ai import llm_router  # noqa: E402
from app.services import data_freshness as fr  # noqa: E402

ROUTE = []
TRA_LOI = {"v": "Như mình nói, sản lượng là 12.345 cái."}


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

    async def recent_messages(self, session_id, user_id=None, limit=12, exclude_request_id=None, with_number_check=False):
        return []


def fake_route(messages, *a, **kw):
    ROUTE.append(messages)
    return TRA_LOI["v"]


async def fake_record(**kw):
    return None


REAL = {"ctx": appmod.context_manager, "record": history.record_exchange, "route": llm_router.route_llm}
client = TestClient(appmod.app, raise_server_exceptions=False)


def ask(text, locale):
    ROUTE.clear()
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": locale, "session_id": "bai56v4"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


appmod.context_manager = Ctx()
history.record_exchange = fake_record
llm_router.route_llm = fake_route
try:
    # A. guard thay cau co dinh theo ngon ngu, locale tho di thang vao ktl.ngon_ngu
    CA = [("vi", 0), ("en", 1), ("ko", 2), ("ko-KR", 2), ("  KO  ", 2), ("ko​", 2), ("​vi", 0), ("fr", 1), ("ja", 1),
          ("zh-CN", 1), ("", 0), (123, 0), ("vi-VN", 0), ("EN-us", 1)]
    for loc, i in CA:
        cau_hoi = ("nhắc lại giúp mình", "please repeat that for me", "다시 한번 말해 주세요")[i]  # chu cua cau cung ngon ngu locale
        code, body = ask(cau_hoi, loc)
        mong = ktl.cau("df_co_dinh", ("vi", "en", "ko")[i])
        check("A locale %r -> cau co dinh %s" % (loc, ("vi", "en", "ko")[i]),
              code == 200 and body.get("chat_text") == mong, (code, (body.get("chat_text") or "")[:60]))
    # B. khac nhau that su giua 3 ngon ngu (khong roi ve 1 ban)
    ba = {ktl.cau("df_co_dinh", lg) for lg in ("vi", "en", "ko")}
    check("B 3 ban cau co dinh khac nhau", len(ba) == 3)
    check("B ban ko co chu Han", any("가" <= c <= "힣" for c in ktl.cau("df_co_dinh", "ko")))
    check("B fr._FIXED lay tu ktl", all(fr._FIXED[lg] == ktl.cau("df_co_dinh", lg) for lg in ("vi", "en", "ko")))
finally:
    appmod.context_manager = REAL["ctx"]
    history.record_exchange = REAL["record"]
    llm_router.route_llm = REAL["route"]

# B2. nhanh data_freshness (khong can LLM): cau tra loi 3 ngon ngu tu df_*
import asyncio  # noqa: E402
from datetime import datetime  # noqa: E402

for loc, i in (("vi", 0), ("en", 1), ("ko", 2), ("ko-KR", 2), ("fr", 1)):
    t = asyncio.run(fr.answer(["TMS"], loc, datetime(2026, 10, 23, 12, 0), unknown="XYZ"))
    lg = ("vi", "en", "ko")[i]
    check("B2 answer %r mo dau bang df_unknown %s" % (loc, lg), t.startswith(ktl.cau("df_unknown", lg, x="XYZ")), t[:80])
    check("B2 answer %r co df_off %s (kho tat)" % (loc, lg), ktl.cau("df_off", lg) in t, t[:200])

# C. locale tho vao ktl (khong str() truoc)
from app.planner import ten_goi_map as tgm  # noqa: E402

for loc in ("ko", "ko-KR", "  KO ", "ko​"):
    a = tgm.nhan_loai("lines", loc) if hasattr(tgm, "nhan_loai") else None
    check("C nhan_loai(%r) = ban ko" % loc, a == tgm.nhan_loai("lines", "ko"), a)
for loc, mong in ((True, "vi"), (False, "en"), (1, "vi"), (None, "vi"), ("", "vi")):
    check("C ktl.ngon_ngu(%r)" % (loc,), ("vi", "en", "ko")[ktl.ngon_ngu(loc)] == mong)

print("DAT — 0 loi (%d ca)" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
