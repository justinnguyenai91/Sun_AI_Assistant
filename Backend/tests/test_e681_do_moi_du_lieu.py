# -*- coding: utf-8 -*-
"""E681 — freshness questions answered from the LLM ticket (loai_cau), not regex.

A ticket filing the turn as do_moi_du_lieu must reach data_freshness.answer
with the factories the ticket names, and must never reach LLM chat. A normal
data ticket is not stolen, a normal chat ticket still goes to LLM chat, and
an unknown loai_cau is still rejected by kiem_khung exactly as before.

Groups: (i) fake do_moi ticket for the B58 A1 phrasing the regex gate misses
-> intent data_freshness, fixed warehouse answer, 0 LLM chat calls;
(ii) vi / en / ko tickets naming one factory in the ticket only -> only that
factory answered; (iii) a normal du_lieu ticket is not stolen, a normal
chao_hoi ticket still goes to LLM chat; (iv) unknown loai_cau still rejected;
(M) mutation: dropping the map entry makes (i) fail.

Run: python tests/test_e681_do_moi_du_lieu.py (from Backend).
No Groq / MES / sun_dw / Redis / DB: selector LLM call, warehouse reads and
chat LLM call are all faked (the chat call is faked and counted).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper to call /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import asyncio
import contextlib
import io
import json
import os
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

API_KEY = "khoa-thu-e681"
ENV = {
    "BACKEND": "groq", "API_KEYS": API_KEY, "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DW_READ_ENABLED": "true", "DW_READ_DSN": "postgresql://sun_reader@kho-e681.invalid:5432/sun_core",
    "DW_READER_PASSWORD": "Pw!e681#x",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1", "DJVN": "http://127.0.0.1:1"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-e681",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://e681:x@127.0.0.1:1/khong_co",
}
SAVED = {k: os.environ.get(k) for k in ENV}
os.environ.update(ENV)

from app.adapters import dw_reader  # noqa: E402
from app.planner import tool_selector  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402
from app.planner import sentence_kind as _sk  # noqa: E402
from app.planner.ticket_adapter import to_legacy_obj  # noqa: E402
from app.planner.tool_selector import _normalize_llm_obj  # noqa: E402
from app.services import data_freshness as fr  # noqa: E402

fails = 0
total = 0


def check(name, cond, extra=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra if extra is not None else "")


# ------------------------------------------------------------------ fake warehouse
class Kho:
    snap = {"FAC01": date(2026, 10, 3), "DJVN1": date(2026, 10, 3)}
    span = {"FAC01": (date(2025, 1, 1), date(2026, 10, 2)), "DJVN1": (date(2026, 6, 1), date(2026, 10, 2))}


async def fake_snapshot(code):
    return Kho.snap.get(code)


class Conn:
    async def fetch(self, sql, *args):
        first, last = Kho.span.get(args[0], (None, None))
        return [{"first_date": first, "last_date": last}]


@contextlib.asynccontextmanager
async def fake_ket_noi():
    yield Conn()


dw_reader.snapshot_date = fake_snapshot
dw_reader._ket_noi = fake_ket_noi
fr._cache.clear()


# ------------------------------------------------------------------ fake selector LLM call
# The ticket the LLM would have written for this turn. The fake stands in for
# goi_tool_select only: the ticket then runs the real path
# to_legacy_obj -> kiem_khung -> _normalize_llm_obj -> _validate -> select,
# and the real app routing reads the validated frame.
CURRENT = {"ticket": None}


async def fake_goi_tool_select(user_input, ctx, locale="vi"):
    ticket = CURRENT["ticket"]
    leg = to_legacy_obj(ticket)
    kh = kiem_khung(leg, user_input, ctx if isinstance(ctx, dict) else {}, None)
    if kh is not None:
        tool_selector._khung_luot.set(kh)
    return {"obj": _normalize_llm_obj(leg), "khung": kh}


def ticket(loai_cau, nha_may="", nha_may_nguyen_van="", cong_cu="", chi_so=None, thoi_gian_kieu="khong_co",
           thoi_gian_nguyen_van=""):
    return {
        "loai_cau": loai_cau, "cong_cu": cong_cu, "chi_so": list(chi_so or []), "y_dinh": "",
        "nha_may": nha_may, "nha_may_nguyen_van": nha_may_nguyen_van,
        "thoi_gian": {"kieu": thoi_gian_kieu, "nguyen_van": thoi_gian_nguyen_van, "don_vi": "",
                      "vi_tri": "", "ngay_tuan": "", "so_nguyen_van": "", "ngay_nguyen_van": "",
                      "thang_nguyen_van": "", "nam_nguyen_van": "", "chot": "", "bat_dau": "",
                      "ket_thuc": "", "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
                      "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""},
        "doi_tuong": [], "pham_vi": [], "chia_theo": [],
        "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
        "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
        "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
        "tham_chieu": "khong", "thieu": [],
        "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": [],
    }

# ------------------------------------------------------------------ app level (B58 tester pattern)
from fastapi.testclient import TestClient  # noqa: E402

from app import app as appmod  # noqa: E402
from app import history  # noqa: E402
from app.ai import llm_router  # noqa: E402


class Ctx:
    ctx = {}

    async def get_or_create_conversation(self, **kw):
        return None

    async def save_message(self, **kw):
        SAVED_MSG.append(kw)

    async def get_context(self, session_id):
        return dict(Ctx.ctx)

    async def update_context(self, *a, **kw):
        return None

    async def merge_context_with_request(self, session_id, request):
        return request

    async def extract_and_save_context(self, *a, **kw):
        return None


ROUTE, SAVED_MSG = [], []


def fake_route(messages, *a, **kw):
    ROUTE.append(messages)
    return "Xin ch\u00e0o, m\u00ecnh l\u00e0 Sun"


async def fake_record(**kw):
    return None


GOI_REAL = tool_selector.goi_tool_select
appmod.context_manager = Ctx()
history.record_exchange = fake_record
llm_router.route_llm = fake_route
tool_selector.ENABLED = True
tool_selector.goi_tool_select = fake_goi_tool_select
client = TestClient(appmod.app, raise_server_exceptions=False)


def ask(text, locale="vi"):
    ROUTE.clear()
    SAVED_MSG.clear()
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-e681", "locale": locale, "session_id": "e681"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {}


def intent_of(body):
    return (body.get("intent") or {}).get("intent")


try:
    # (i) B58 A1 phrasing, no factory in the text or the ticket.
    CURRENT["ticket"] = ticket("do_moi_du_lieu")
    code, body = ask("s\u1ed1 li\u1ec7u \u0111\u1ebfn h\u00f4m nay ch\u01b0a")
    check("(i) ticket do_moi -> intent data_freshness", intent_of(body) == "data_freshness", (code, body))
    check("(i) 0 LLM chat calls", len(ROUTE) == 0, len(ROUTE))
    check("(i) warehouse answer for both factories",
          "**TMS**" in (body.get("chat_text") or "") and "**DJVN**" in (body.get("chat_text") or "")
          and "03/10/2026" in (body.get("chat_text") or ""), (body.get("chat_text") or "")[:300])

    # (ii) vi / en / ko: the ticket names one factory, the text names no other.
    cases = [
        ("vi", "d\u1eef li\u1ec7u TMS m\u1edbi \u0111\u1ebfn h\u00f4m nay ch\u01b0a",
         ticket("do_moi_du_lieu", "FAC01", "TMS"), "**TMS**", "**DJVN**"),
        ("en", "Is the TMS data up to today yet?",
         ticket("do_moi_du_lieu", "FAC01", "TMS"), "**TMS**", "**DJVN**"),
        ("ko", "TMS \ub370\uc774\ud130 \uc624\ub298\uae4c\uc9c0 \uc654\ub098\uc694?",
         ticket("do_moi_du_lieu", "FAC01", "TMS"), "**TMS**", "**DJVN**"),
        ("vi", "d\u1eef li\u1ec7u DJVN m\u1edbi \u0111\u1ebfn h\u00f4m nay ch\u01b0a",
         ticket("do_moi_du_lieu", "DJVN1", "DJVN"), "**DJVN**", "**TMS**"),
    ]
    for loc, text, tk, want, ban in cases:
        CURRENT["ticket"] = tk
        code, body = ask(text, locale=loc)
        check("(ii) %s ticket -> intent data_freshness" % loc, intent_of(body) == "data_freshness", (code, body))
        check("(ii) %s 0 LLM chat calls" % loc, len(ROUTE) == 0, len(ROUTE))
        check("(ii) %s only the ticket factory is answered" % loc,
              want in (body.get("chat_text") or "") and ban not in (body.get("chat_text") or ""),
              (body.get("chat_text") or "")[:300])

    # (iii) a normal data ticket is not stolen; a normal chat ticket still chats.
    CURRENT["ticket"] = ticket("du_lieu", cong_cu="san_luong", chi_so=["actual_production_qty"],
                               thoi_gian_kieu="ngay", thoi_gian_nguyen_van="h\u00f4m nay")
    plan = asyncio.run(tool_selector.select("s\u1ea3n l\u01b0\u1ee3ng h\u00f4m nay", {}, "vi"))
    check("(iii) du_lieu ticket still plans data",
          isinstance(plan, dict) and plan.get("kind") == "data", plan)
    check("(iii) du_lieu frame kind is not do_moi_du_lieu",
          (plan.get("khung") or {}).get("kind") == "data", plan.get("khung"))
    CURRENT["ticket"] = ticket("chao_hoi")
    code, body = ask("Xin ch\u00e0o")
    check("(iii) chao_hoi ticket still goes to LLM chat", intent_of(body) == "chat" and len(ROUTE) == 1,
          (code, body, len(ROUTE)))

    # (iv) an unknown loai_cau is still rejected by kiem_khung, as before.
    weird = {"loai_cau": "khong_co", "khung": {"loai_cau": "khong_co"}}
    check("(iv) unknown loai_cau -> kiem_khung rejects", kiem_khung(weird, "x", {}, None) is None)
    CURRENT["ticket"] = ticket("khong_co")
    code, body = ask("s\u1ed1 li\u1ec7u \u0111\u1ebfn h\u00f4m nay ch\u01b0a")
    check("(iv) unknown ticket never answers data_freshness", intent_of(body) != "data_freshness", (code, body))
    check("(iv) unknown ticket makes 0 LLM chat calls", len(ROUTE) == 0, len(ROUTE))

    # (M) mutation: dropping the map entry makes (i) fail.
    saved_entry = _sk.SENTENCE_KIND_MAP.pop("do_moi_du_lieu")
    try:
        CURRENT["ticket"] = ticket("do_moi_du_lieu")
        code, body = ask("s\u1ed1 li\u1ec7u \u0111\u1ebfn h\u00f4m nay ch\u01b0a")
        check("(M) without the map entry (i) is no longer data_freshness",
              intent_of(body) != "data_freshness", (code, body))
    finally:
        _sk.SENTENCE_KIND_MAP["do_moi_du_lieu"] = saved_entry
finally:
    tool_selector.goi_tool_select = GOI_REAL

print("%d/%d ca dung" % (total - fails, total))
if fails:
    print("HONG — %d loi" % fails)
    sys.exit(1)
print("DAT — 0 loi")
