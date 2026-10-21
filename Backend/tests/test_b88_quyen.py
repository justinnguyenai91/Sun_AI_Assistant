# -*- coding: utf-8 -*-
"""B88 quyen (NEN tester 0fdd440): lich su chat chi lay hoi thoai CUA nguoi hoi — session_id khong UNIQUE.
recent_messages loc Conversation.user_id khop chinh xac (an danh = IS NULL, nhu history.phien_hop_le);
app.py truyen user_id vao. DB gia (bat cau SQL), 0 Groq / MES / DB that.
Chay: python tests/test_b88_quyen.py (tu Backend)."""
import asyncio
import contextlib
import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.setdefault("DATABASE_ENABLED", "false")
os.environ.setdefault("REDIS_ENABLED", "false")

from sqlalchemy.dialects import postgresql  # noqa: E402

from app.planner import context_manager as cm_mod  # noqa: E402

DAT, HONG = [], []


def check(ten, ok, chi_tiet=""):
    (DAT if ok else HONG).append(ten)
    if not ok:
        print("HONG:", ten, chi_tiet)


CAP = {}


class _Res:
    def all(self):
        return [("user", "hoi 1", None)]


class _Db:
    async def execute(self, q):
        CAP["q"] = q
        return _Res()


@contextlib.asynccontextmanager
async def _s():
    yield _Db()


def _sql():
    return str(CAP["q"].compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


REAL = cm_mod.get_db_session
cm_mod.get_db_session = _s
try:
    cm = cm_mod.context_manager
    asyncio.run(cm.recent_messages("sid-A", "u-A", limit=4))
    sql = _sql()
    check("loc session_id", "conversations.session_id = 'sid-A'" in sql, sql)
    check("loc user_id dung nguoi hoi", "conversations.user_id = 'u-A'" in sql, sql)

    asyncio.run(cm.recent_messages("sid-A", None, limit=4))
    check("an danh -> user_id IS NULL (khong lay hoi thoai co chu)", "conversations.user_id IS NULL" in _sql(), _sql())

    asyncio.run(cm.recent_messages("sid-A", limit=4))
    check("thieu user_id -> mac dinh an danh, khong bo loc", "conversations.user_id IS NULL" in _sql(), _sql())

    asyncio.run(cm.recent_messages("sid-A", "x' OR '1'='1", limit=4))
    sql_tham_so = str(CAP["q"].compile(dialect=postgresql.dialect()))
    check("user_id tham so hoa", "OR '1'='1" not in sql_tham_so, sql_tham_so)
finally:
    cm_mod.get_db_session = REAL

# app.py: loi goi lich su chat phai truyen user_id (cung bien da qua phien_hop_le)
with open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8") as f:
    src = f.read()
goi = re.findall(r"context_manager\.recent_messages\(\s*([^)]*)\)", src)
check("app.py co goi recent_messages", bool(goi), goi)
check("moi loi goi trong app.py truyen user_id", goi and all(re.match(r"session_id,\s*user_id\b", g) for g in goi), goi)

print("%s — %d loi / %d ca" % ("HONG" if HONG else "DAT", len(HONG), len(DAT) + len(HONG)))
sys.exit(1 if HONG else 0)
