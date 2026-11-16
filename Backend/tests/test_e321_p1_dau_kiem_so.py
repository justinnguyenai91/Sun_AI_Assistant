# -*- coding: utf-8 -*-
"""E321-P1 — chat history must not carry an assistant number the number gate never checked.

With with_number_check=True, recent_messages marks each assistant row number_checked
(True only when the stored response_json has kiem_so.chan with hanh_dong); with the
default False it returns exactly {"role", "content"} as before. _chat_lich_su drops assistant rows
marked False and keeps user rows (numbers in a user question are the user's own
words). Fake DB session / rows, no real DB, no LLM, no network.
Run (cut package): python3 /tmp/run_stub_groq.py tests/test_e321_p1_dau_kiem_so.py
Run (full env): python tests/test_e321_p1_dau_kiem_so.py (from Backend).
"""
import asyncio
import contextlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu-e321", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
    "TOOL_SCHEMA_ENABLED": "false", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1", "DJVN": "http://127.0.0.1:1"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tok-e321", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://e321:x@127.0.0.1:1/khong_co",
})

from app import app as appmod  # noqa: E402
from app.planner import context_manager as cm_mod  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


L = appmod._chat_lich_su
CHECKED = {"kiem_so": {"chan": {"hanh_dong": "giu", "so_la_truoc": 0}}}
NO_CHAN = {"kiem_so": {"request_id": "r1", "so_cau": 1}}
NO_ACTION = {"kiem_so": {"chan": {"so_la_truoc": 1}}}
BROKEN = {"kiem_so": "broken"}
ROWS = [None]  # newest first, as the DB returns them (id desc)
DB_OFF = [False]


class _Res:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return list(self._rows)


class _Db:
    async def execute(self, q):
        return _Res(ROWS[0])


@contextlib.asynccontextmanager
async def _s():
    yield None if DB_OFF[0] else _Db()


REAL = cm_mod.get_db_session
cm_mod.get_db_session = _s


def recent(rows, **kw):
    ROWS[0] = rows
    return asyncio.run(cm_mod.context_manager.recent_messages("sid-e321", None, limit=12, **kw))


try:
    ROWS_IN = [
        ("assistant", "Checked: 1234 products.", "r2", CHECKED),
        ("user", "how many 9 999?", "ru", None),
        ("assistant", "Unchecked: 9 999 products.", "r1", NO_CHAN),
        ("assistant", "No record: 9 999 products.", "r0", None),
        ("assistant", "Broken record: 9 999 products.", "r3", BROKEN),
        ("assistant", "Chan without action: 9 999 products.", "r4", NO_ACTION),
    ]
    got = recent(ROWS_IN, with_number_check=True)
    got_def = recent(ROWS_IN)
    check("a0 default returns exactly role/content, no mark", all(set(m) == {"role", "content"} for m in got_def) and all("number_checked" not in m for m in got_def), got_def)
    check("a0 default keeps same contents/order as True", [m["content"] for m in got_def] == [m["content"] for m in got], got_def)
    check("a user row carries no mark", all("number_checked" not in m for m in got if m["role"] == "user"), got)
    marks = {m["content"]: m.get("number_checked") for m in got if m["role"] == "assistant"}
    check("a checked assistant is True", marks.get("Checked: 1234 products.") is True, marks)
    check("a no-chan assistant is False", marks.get("Unchecked: 9 999 products.") is False, marks)
    check("a None response_json is False", marks.get("No record: 9 999 products.") is False, marks)
    check("a malformed response_json is False", marks.get("Broken record: 9 999 products.") is False, marks)
    check("a chan without hanh_dong is False", marks.get("Chan without action: 9 999 products.") is False, marks)
    check("a order is oldest first", [m["content"] for m in got][0].startswith("Chan without"), got)
    out = L(got)
    check("b no unchecked number reaches the LLM", not any("9 999" in m["content"] for m in out if m["role"] == "assistant"), out)
    check("b checked assistant kept", [m["content"] for m in out] == ["how many 9 999?", "Checked: 1234 products."], out)
    check("b output has only role/content", all(set(m) == {"role", "content"} for m in out), out)
    check("c user number kept", any(m["role"] == "user" and "9 999" in m["content"] for m in out), out)
    check("d None -> []", L(None) == [])
    check("d string -> []", L("abc") == [])
    check("d junk rows dropped", L([None, 3, {"role": "assistant"}, {"role": "user", "content": "hi"}]) == [{"role": "user", "content": "hi"}])
    DB_OFF[0] = True
    check("d DB off -> []", recent(ROWS_IN) == [])
    DB_OFF[0] = False
    check("e exclude_request_id drops that turn", all(m["content"] != "Checked: 1234 products." for m in recent(ROWS_IN, exclude_request_id="r2", with_number_check=True)))
    check("f plain assistant row kept", L([{"role": "assistant", "content": "Plain: 9 999."}]) == [{"role": "assistant", "content": "Plain: 9 999."}])
    got_short = recent([("assistant", "Short: 9 999.", "r9")], with_number_check=True)
    check("g short row is unchecked", got_short and got_short[0].get("number_checked") is False, got_short)
    check("g short row dropped from messages", L(got_short) == [])
    check("h JSON string form reads", cm_mod._number_checked(json.dumps(CHECKED)) is True)
    check("h non-dict reads False", cm_mod._number_checked("not json") is False)
finally:
    cm_mod.get_db_session = REAL

print("%s — %d loi / %d ca" % ("HONG" if fails else "DAT", fails, total))
sys.exit(1 if fails else 0)
