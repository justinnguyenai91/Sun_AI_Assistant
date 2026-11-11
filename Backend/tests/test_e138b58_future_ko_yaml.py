# -*- coding: utf-8 -*-
"""E138 B58 V2 — Korean future markers come from the shared time config
(thoi_gian_ghep.yaml, key b58_future_ko), not from a Hangul literal in
services/data_freshness.py. Markers named in the task text: tomorrow,
the day after, next week. A chat reply that promises a future update is
replaced; a bare following noun phrase stays allowed, as before.
Run: python tests/test_e138b58_future_ko_yaml.py (from Backend).
"""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.services import data_freshness as DF  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("  SAI: %s%s" % (name, "" if got is None else " -> %r" % (got,)))


# Loader returns the shared fragments (no Hangul literal in this module).
check("loader returns non-empty fragments", bool(DF._b58_future_ko()))
check("loader is cached", DF._b58_future_ko() == DF._b58_future_ko())

# The compiled future pattern still matches the markers named in the task.
for word in ("내일", "모레", "다음 주에", "다음 달부터", "향후"):
    check("future pattern matches %s" % word, bool(DF._REL_FUTURE_RX.search(word)), word)

# Bare following noun phrase stays allowed (lookahead rule preserved).
check("bare following noun phrase not a marker", not DF._REL_FUTURE_RX.search("다음 주요 데이터"))

# A Korean reply promising a future update is replaced by the fixed reply.
reply = "데이터는 다음 주에 업데이트됩니다"
check("ko future promise is replaced", DF.guard_chat_reply(reply, "ko") != reply, DF.guard_chat_reply(reply, "ko"))
check("ko future promise has no future marker left", "다음" not in str(DF.guard_chat_reply(reply, "ko")))

# English future promise still replaced; a plain question is kept.
check("en future promise is replaced", DF.guard_chat_reply("data will be updated tomorrow", "en") != "data will be updated tomorrow")
check("plain question kept", DF.guard_chat_reply("OEE là gì?", "vi") == "OEE là gì?")

print("DAT %d/%d ca" % (total - fails, total))
print("DAT — 0 loi" if fails == 0 else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
