# -*- coding: utf-8 -*-
"""E138-R5C V3 — khi KHONG co phieu (tool_plan khong phai dict, bo chon tat) thi
giu dung hanh vi truoc V1 (c1202a66~1): doc lai cau tho o 5 cho. Khi CO phieu
(tool_plan la dict) thi D1-D3/D5 chi doc phieu nhu V1/V2.

0 Groq / 0 MES. Hom nay co dinh 21/10/2026. Ky vong viet tay tu de V3 + hanh vi
truoc V1 (kiem bang tham do chay that, khong sao code san pham).

Chay:  python tests/test_e138_r5c_v3_no_plan.py   (tu thu muc Backend)
"""
import os
import sys
import types as _types
from datetime import date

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

TODAY = date(2026, 10, 21)
SC = {"last_time_from": "2026-09-01", "last_time_to": "2026-09-30"}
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
    # (1) _needs_period_question, khong phieu: doc cau tho nhu truoc V1.
    check("V3a phieu None + cau co ky ro -> khong hoi ky",
          g(None, SC, text="sản lượng tháng 8/2026") is False)
    check("V3b phieu None + cau khong ky, co entity -> hoi ky",
          g(None, {}, text="sản lượng") is True)
    check("V3c phieu None + cau khong ky, co entity, co ky cu -> ke thua, khong hoi",
          g(None, SC, text="sản lượng") is False)
    check("V3d phieu None + cum hoi_lai -> hoi ky ke ca co ky cu",
          g(None, SC, text="lỗi tuần 3") is True)
    check("V3e phieu None + ban viet lai hoi_lai -> hoi ky",
          g(None, SC, text="còn lỗi thì sao", rw="lỗi tuần 3") is True)
    check("V3f phieu None + chu de chi kho khong ky -> hoi ky",
          g(None, {}, text="Thống kê số lượt quét mỗi ca") is True)
    check("V3g phieu None + cau khong ky, khong entity -> khong hoi",
          g(None, {}, text="xin chào") is False)
    check("V3h phieu None + cau khong text -> khong hoi",
          g(None, SC) is False)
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
    # (2) _cau_ky_tuong_lai, khong phieu: doc cau tho nhu truoc V1.
    tl = lambda t, loc="vi": appmod._cau_ky_tuong_lai(locale=loc, today=TODAY, tool_plan=None, text=t)  # noqa: E731
    m = tl("sản lượng năm sau")
    check("V3m phieu None + ky tuong lai -> bao chua toi", m is not None and "chưa" in m, m)
    check("V3n phieu None + ky da qua -> None", tl("sản lượng tháng 9/2026") is None)
    check("V3o phieu None + cau ke hoach tuong lai -> None", tl("kế hoạch sản lượng tháng sau") is None)
    check("V3p phieu None + khong text -> None", tl("") is None)
    # (3) _chan_bang_cu_vi_tu_ky, khong phieu: doc cau tho nhu truoc V1.
    c = lambda t: appmod._chan_bang_cu_vi_tu_ky(None, t)  # noqa: E731
    check("V3q phieu None + tu chi ky ma bo doc khong ra moc -> chan",
          c("sản lượng hôm qua và tuần 3") is True)
    check("V3r phieu None + cau co moc doc duoc -> khong chan",
          c("sản lượng tháng 8/2026") is False)
    check("V3s phieu None + khong text -> khong chan", c("") is False)
    check("V3t phieu dict co cum ky -> chan (D3 giu)",
          appmod._chan_bang_cu_vi_tu_ky({"kind": "data", "khung": {"cum_ky_nguyen_van": "hôm qua"}}) is True)
    # (4) filters hoi lai, khong phieu: ky doc tu cau tho nhu truoc V1.
    check("V3u bo_loc khong phieu doc ky tu cau",
          appmod.legacy_clarify_filters("FAC01", "sản lượng tháng 8/2026")
          == {"factoryCode": "FAC01", "from": "2026-08-01", "to": "2026-08-31"})
    check("V3v bo_loc khong phieu, cau khong ky -> chi nha may",
          appmod.legacy_clarify_filters("FAC01", "sản lượng") == {"factoryCode": "FAC01"})
    print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
