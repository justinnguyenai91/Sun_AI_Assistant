# -*- coding: utf-8 -*-
"""E138-R5C V3 (E158) — chi duong CO phieu (tool_plan la dict): D1-D3/D5 chi
doc phieu nhu V1/V2. Cac ca khong-phieu cua V3 (V3a-h, V3m-s, V3u-v) da xoa
cung 4 ham legacy (E158): khong phieu thi _needs hoi ky, _chan khong chan,
_cau tra None, filters chi mang nha may.

0 Groq / 0 MES. Ky vong viet tay tu de V3 (chi phan co phieu).

Chay:  python tests/test_e138_r5c_v3_no_plan.py   (tu thu muc Backend)
"""
import os
import sys
import types as _types

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
for k, v in (("BACKEND", "groq"), ("API_KEYS", "x"), ("RATE_LIMIT", "10"), ("ALLOW_ORIGINS", "x"), ("PORT", "1"),
             ("GROQ_API_KEY", ""), ("MES_BASE_URL", "http://127.0.0.1:9"), ("TOOL_SCHEMA_ENABLED", "true")):
    os.environ.setdefault(k, v)

# groq_keys.py thieu trong goi cat: stub chi de import duoc; moi cuoc goi Groq that se no.
_stub = _types.ModuleType("app.ai.groq_keys")
_stub.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
_stub.has_keys = lambda: False


async def _nope(*a, **k):
    raise RuntimeError("r5c-v3: Groq must not be called")


def _nope_sync(*a, **k):
    raise RuntimeError("r5c-v3: Groq must not be called")


_stub.chat_async = _nope
_stub.chat_sync = _nope_sync
_stub.soonest_wait = lambda: 0.0
_stub.status = lambda: {}
_stub.keys_overview = lambda: []
sys.modules["app.ai.groq_keys"] = _stub

from app import app as appmod  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def main():
    g = lambda p, sc=None, tr=None, text="", rw="": appmod._needs_period_question(  # noqa: E731
        p, sc if sc is not None else {}, time_result=tr, text=text, rewritten=rw)
    # (1b) Co phieu: D2 giu nguyen — phieu thieu truong -> hoi lai, khong doc cau.
    check("V3i phieu dict thieu truong -> hoi lai (D2 giu)",
          g({"kind": "data", "entity": "production"}, {}) is True)
    check("V3j phieu dict co args from/to -> khong hoi",
          g({"kind": "data", "entity": "production",
             "args": {"from": "2026-09-01", "to": "2026-09-30"}}, {}) is False)
    check("V3k phieu dict time_window bieu tuong -> khong hoi",
          g({"kind": "data", "entity": "production",
             "args": {"time_window": {"start": "dau_ca"}}}, {}) is False)
    check("V3l phieu dict + cau co ky ro van hoi khi phieu thieu (khong doc cau)",
          g({"kind": "data", "entity": "production"}, {}, text="sản lượng tháng 8/2026") is True)
    check("V3t phieu dict co cum ky -> chan (D3 giu)",
          appmod._chan_bang_cu_vi_tu_ky({"kind": "data", "khung": {"cum_ky_nguyen_van": "hôm qua"}}) is True)
    # (2) E158: no ticket -> the raw question is never read; ask the period, no future-period verdict.
    sc = {"last_time_from": "2026-09-01", "last_time_to": "2026-09-30"}
    check("E158a phieu None + cau co ky ro + ky cu -> van hoi ky (khong doc cau)",
          g(None, sc, text="sản lượng tháng 8/2026") is True)
    check("E158b phieu None + cau khong text -> hoi ky", g(None, {}) is True)
    check("E158c phieu None + ky tuong lai -> None (khong doc cau)",
          appmod._cau_ky_tuong_lai(locale="vi", tool_plan=None, text="sản lượng năm sau") is None)
    check("E158d khong con ham legacy tren app",
          not any(hasattr(appmod, n) for n in ("legacy_clarify_filters", "legacy_needs_period_question",
                                               "legacy_future_period_sentence", "legacy_old_table_block")))
    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
