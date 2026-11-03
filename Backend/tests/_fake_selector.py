# -*- coding: utf-8 -*-
"""Shared test helper (1B gate F): fake the ONE selector LLM call of a turn, keep everything after it real.

Under one brain every data question is understood by exactly one `tool_select` call. Suites written for the old
path either ran with the selector off or let that call fail (-> "Sun is busy"), so their checks never reached the
data / number / permission code again. This helper answers only the selector call with a JSON plan chosen by the
suite; `_validate`, the frame, the planner, MES adapters and synthesis stay real. Every other LLM call goes to the
suite's own fake (or fails like before).

Usage (set TOOL_SCHEMA_ENABLED=true in os.environ BEFORE importing app modules):
    import _fake_selector as fs
    fs.install(lambda q: fs.data("san_luong", {"factory": "FAC01"}, period=fs.named("tháng 9/2026", month="tháng 9", year="2026")) if "sản lượng" in q else None)
reply_for(question) -> dict (the selector JSON) | None (not handled: pass to the previous fake) | fs.BUSY (429)."""
import json

from app.ai import groq_keys

SELECTOR_MARK = "Ban la bo dinh tuyen"
QUESTION_MARK = "\nCAU HOI: "
BUSY = object()
CALLS = []  # (question, reply) of every faked selector call, for "one call per question" checks


class RateLimited(Exception):
    """429 from the fake selector; the message carries 'rate limit' like the real error."""

    def __init__(self):
        super().__init__("429 rate limit exceeded (fake selector)")
        self.status_code = 429


def is_selector_call(payload) -> bool:
    try:
        msgs = payload.get("messages") or []
        return bool(msgs) and str(msgs[0].get("content") or "").startswith(SELECTOR_MARK)
    except Exception:
        return False


def question_of(payload) -> str:
    """The user question of a selector call (text after the last 'CAU HOI: ')."""
    usr = str((payload.get("messages") or [{}, {}])[-1].get("content") or "")
    return usr.rsplit(QUESTION_MARK, 1)[-1] if QUESTION_MARK in usr else usr


def _reply(obj) -> dict:
    return {"choices": [{"message": {"content": json.dumps(obj, ensure_ascii=False)}, "finish_reason": "stop"}]}


def install(reply_for, has_keys: bool = True):
    """Wrap groq_keys.chat_async; returns the wrapper. Call again to stack another reply_for on top."""
    inner = groq_keys.chat_async

    async def fake(payload, timeout=None, *a, **k):
        if is_selector_call(payload):
            q = question_of(payload)
            r = reply_for(q)
            if r is BUSY:
                CALLS.append((q, "BUSY"))
                raise RateLimited()
            if r is not None:
                CALLS.append((q, r))
                return _reply(r)
        return await inner(payload, timeout, *a, **k)

    groq_keys.chat_async = fake
    if has_keys:
        groq_keys.has_keys = lambda: True
    return fake


# ---- plan builders (the selector JSON contract of tool_selector._RULES) ----
# Time frames copy words from the question, never numbers (prompt rule): pass the exact substrings.
def named(words: str, day: str = None, month: str = None, year: str = None) -> dict:
    """Named date / month, e.g. named("tháng 9/2026", month="tháng 9", year="2026")."""
    f = {"kieu": "ngay_ten", "nguyen_van": words}
    for k, v in (("ngay_nguyen_van", day), ("thang_nguyen_van", month), ("nam_nguyen_van", year)):
        if v:
            f[k] = v
    return f


def calendar(words: str, unit: str, position: str) -> dict:
    """Relative calendar period, e.g. calendar("hôm qua", "ngay", "truoc"), calendar("tháng này", "thang", "nay")."""
    return {"kieu": "ky_lich", "nguyen_van": words, "don_vi": unit, "vi_tri": position}


def data(tool: str, args: dict = None, period: dict = None, loai_cau: str = "data", **khung) -> dict:
    kh = dict(khung, loai_cau=loai_cau)
    if period is not None:
        kh["thoi_gian"] = period
    return {"kind": "data", "tool": tool, "args": dict(args or {}), "khung": kh}


def chat(**khung) -> dict:
    return {"kind": "chat", "khung": dict(khung, loai_cau=khung.get("loai_cau", "chat"))}


def about_result(**khung) -> dict:
    return {"kind": "about_result", "khung": dict(khung, loai_cau=khung.get("loai_cau", "ve_ket_qua"))}
