# -*- coding: utf-8 -*-
"""KHOAN-NGUON-LECH (S2 14/11, luat chu SP E237 (B)): a production-number answer states its source, and a
next production-number turn from a DIFFERENT source in the same session, same factory and same production
day, adds one note giving both turns' numbers, both sources and the shared reason.

Sources follow the ACTUAL run path, never the question wording and never the LLM:
- intraday branch (args.time_window) -> "dem luot quet final" (final-scan counting);
- template prod.stat.* (/productionOrder/search) for tool san_luong -> "thuc te theo lenh san xuat".
The previous turn's numbers live under the session's OWN cache key (production_source), never
last_result: a serial-count turn in between overwrites last_result and must not erase the note.

Zero Groq / MES / DB / real Redis: tool_selector.select, production_intraday.run and planner.execute are
fakes; the session cache is an in-memory RedisCache subclass (its real get/set_production_source run
on a dict store). Run: python tests/test_production_source_diff_3228.py (from Backend). Last line "DAT - 0 loi / N ca"."""
import asyncio
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
        "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN"]:
    os.environ.pop(_k, None)
os.environ.update({
    "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                         "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
    "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "API_KEYS": "khoa-thu-nguon-lech", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true",
    "DATABASE_ENABLED": "false", "DATABASE_URL": "postgresql://t:x@127.0.0.1:1/khong_co",
    "GROQ_API_KEYS": "gsk_fake_production_source_diff",
})

from fastapi.testclient import TestClient  # noqa: E402
from _goi_analyze import goi_analyze  # noqa: E402
import app.app as appmod  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402
from app.adapters import production_intraday as pi  # noqa: E402
from app.ai import groq_keys  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.cache import redis_cache as rcmod  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

LOI = []
CA = [0]


def check(name, ok, detail=""):
    CA[0] += 1
    if not ok:
        LOI.append(name)
        print("SAI %s %s" % (name, detail))


DAY = "2026-11-13"
DAY2 = "2026-11-14"
WINDOW = {"start": "dau_ca", "end": "bay_gio", "day": DAY, "detail": "trong_ngay:dau_ca", "phrase": "sang gio"}
INTRADAY_LINES = {"SA01": 626, "MO01": 387, "CA01": 391, "BA00": 504, "RA01": 23}
ORDER_LINES = {"SA01": 630, "MO01": 0, "CA01": 236, "BA00": 504, "RA01": 23}


class FakeCache(rcmod.RedisCache):
    """In-memory RedisCache: the real get/set_production_source (incl. shape checks) run on a dict."""

    def __init__(self):
        super().__init__()
        self.enabled = True
        self.store = {}

    async def get(self, key):
        raw = self.store.get(key)
        return json.loads(raw) if raw is not None else None

    async def set(self, key, value, ttl=300):
        self.store[key] = json.dumps(value, ensure_ascii=False)

    async def delete(self, key):
        self.store.pop(key, None)


FAKE_CACHE = FakeCache()
REAL_CACHE = rcmod.cache
rcmod.cache = FAKE_CACHE

MODE = {"kind": "intraday", "factory": "TMS", "day": DAY, "order_lines": dict(ORDER_LINES)}


def _order_rows(lines, day=DAY, factory="TMS"):
    return [{"lineCode": ln, "totalActualQty": v, "totalPlanQty": 900} for ln, v in lines.items()]


async def fake_select(user_input, ctx, locale="vi", *a, **k):
    if MODE["kind"] == "intraday":
        return {"kind": "data", "tool": "san_luong", "args": {"factory": MODE["factory"], "time_window": WINDOW}}
    return {"kind": "data", "tool": "san_luong",
            "args": {"factory": MODE["factory"], "from": MODE["day"], "to": MODE["day"]}}


async def fake_pi_run(plan):
    return {"chat_text": ", ".join("%s: %s" % (ln, v) for ln, v in INTRADAY_LINES.items()),
            "rows": [{"factory": MODE["factory"], "day": MODE["day"], "total": sum(INTRADAY_LINES.values()),
                      "groups": dict(INTRADAY_LINES)}]}


async def fake_planner_execute(req):
    return {"data": _order_rows(MODE["order_lines"], MODE["day"]), "count": len(MODE["order_lines"]),
            "_execution_plan": {"template_id": "prod.stat.line", "entity": "production", "mode": "table",
                                "viz": "table", "target": None,
                                "filters": {"factoryCode": MODE["factory"], "from": MODE["day"], "to": MODE["day"]}},
            "_semantic_plan": {}}


async def _no_mes(*a, **k):
    raise AssertionError("MES called")


ts.select = fake_select
pi.run = fake_pi_run
appmod.planner.execute = fake_planner_execute  # app.py:160 planner is a Planner instance, not the module
mes_gateway.request = _no_mes
groq_keys.has_keys = lambda: False
client = TestClient(appmod.app)
KEY = os.environ["API_KEYS"]


def ask(text, session, locale="vi"):
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"locale": locale, "factoryCode": "TMS",
                                                                          "session_id": session}},
                    headers={"Authorization": "Bearer " + KEY})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {"raw": r.text[:300]}


def text_of(js):
    return str(js.get("chat_text") or "")

# K1: khung_tra_loi keys exist in vi/en/ko and carry the required wording.
for _loc in ("vi", "en", "ko"):
    check("K1_source_final_%s" % _loc, ktl.cau("production_source_final_scan", _loc).strip() != "", _loc)
    check("K1_source_order_%s" % _loc, ktl.cau("production_source_order", _loc).strip() != "", _loc)
check("K1_vi_final_wording", "quét final" in ktl.cau("production_source_final_scan", "vi"))
check("K1_vi_order_wording", "theo lệnh" in ktl.cau("production_source_order", "vi"))
check("K1_en_final_wording", "final scan" in ktl.cau("production_source_final_scan", "en").lower())
check("K1_en_order_wording", "production order" in ktl.cau("production_source_order", "en").lower())
check("K1_ko_final_wording", "최종 스캔" in ktl.cau("production_source_final_scan", "ko"))
check("K1_ko_order_wording", "생산 지시" in ktl.cau("production_source_order", "ko"))
_note = ktl.cau("production_source_diff", "vi", prev_source="đếm lượt quét final", prev="MO01: 387",
                 this_source="thực tế theo lệnh sản xuất", this="MO01: 0")
check("K1_diff_note_shape", "MO01: 387" in _note and "MO01: 0" in _note and "quét" in _note, _note)

# K2: helper on line-grouped rows (line+model rows sum per line) and on intraday groups rows.
check("K2_grouped_rows_sum", appmod._lines_by_code(
    [{"lineCode": "SA01", "totalActualQty": 100}, {"lineCode": "SA01", "totalActualQty": 30},
     {"lineCode": "MO01", "actualQty": 5}]) == {"SA01": 130, "MO01": 5})
check("K2_groups_shape", appmod._lines_by_code(
    [{"factory": "TMS", "day": DAY, "groups": {"SA01": 626, "MO01": 387}}]) == {"SA01": 626, "MO01": 387})

# K3: helper diff logic directly — previous snapshot, poisoned last_result, same-source, equal numbers.
async def _helper_cases():
    fake = FakeCache()
    rcmod.cache = fake
    try:
        src, note = await appmod._production_source_note("s-h1", "TMS", DAY, "final_scan", dict(INTRADAY_LINES), "vi")
        check("K3_first_turn_source", src is not None and "quét final" in src, str(src))
        check("K3_first_turn_no_note", note is None)
        # #3227 in between overwrites last_result with serial rows — the note must survive it.
        await fake.set_last_result("s-h1", [{"serial": "ABC123"}])
        src, note = await appmod._production_source_note("s-h1", "TMS", DAY, "production_order", dict(ORDER_LINES), "vi")
        check("K3_chain_source", src is not None and "theo lệnh" in src, str(src))
        check("K3_chain_mo01", note is not None and "MO01: 387" in note and "MO01: 0" in note, str(note))
        check("K3_chain_ca01", note is not None and "CA01: 391" in note and "CA01: 236" in note, str(note))
        check("K3_chain_sa01", note is not None and "SA01: 626" in note and "SA01: 630" in note, str(note))
        check("K3_chain_equal_line_absent", note is not None and "BA00" not in note and "RA01" not in note, str(note))
        # Same source twice -> no note, even with different numbers.
        src, note = await appmod._production_source_note("s-h1", "TMS", DAY, "production_order",
                                                          {"SA01": 1, "MO01": 2}, "vi")
        check("K3_same_source_no_note", note is None)
        # Different day / different factory -> no note.
        await appmod._production_source_note("s-h2", "TMS", DAY, "final_scan", dict(INTRADAY_LINES), "vi")
        _, note = await appmod._production_source_note("s-h2", "TMS", DAY2, "production_order", dict(ORDER_LINES), "vi")
        check("K3_other_day_no_note", note is None)
        await appmod._production_source_note("s-h3", "TMS", DAY, "final_scan", dict(INTRADAY_LINES), "vi")
        _, note = await appmod._production_source_note("s-h3", "DJVN", DAY, "production_order", dict(ORDER_LINES), "vi")
        check("K3_other_factory_no_note", note is None)
        # Same factory under two names (routing key TMS vs API code FAC01) -> note.
        await appmod._production_source_note("s-h5", "TMS", DAY, "final_scan", dict(INTRADAY_LINES), "vi")
        _, note = await appmod._production_source_note("s-h5", "FAC01", DAY, "production_order", dict(ORDER_LINES), "vi")
        check("K3_alias_factory_note", note is not None and "MO01: 387" in note and "MO01: 0" in note, str(note))
        # TMS vs DJVN1 are different factories -> no note.
        await appmod._production_source_note("s-h6", "TMS", DAY, "final_scan", dict(INTRADAY_LINES), "vi")
        _, note = await appmod._production_source_note("s-h6", "DJVN1", DAY, "production_order", dict(ORDER_LINES), "vi")
        check("K3_other_api_factory_no_note", note is None)

        # Equal numbers -> no note.
        await appmod._production_source_note("s-h4", "TMS", DAY, "final_scan", dict(INTRADAY_LINES), "vi")
        _, note = await appmod._production_source_note("s-h4", "TMS", DAY, "production_order", dict(INTRADAY_LINES), "vi")
        check("K3_equal_no_note", note is None)
    finally:
        rcmod.cache = FAKE_CACHE


asyncio.run(_helper_cases())


# K4: intraday turn alone states its source and adds no diff note.
MODE.update(kind="intraday", factory="TMS", day=DAY)
code, js = ask("sáng giờ nhà máy TMS sản xuất thế nào", "s-k4")
check("K4_intraday_200", code == 200, "%s %s" % (code, str(js)[:300]))
check("K4_intraday_source", "quét final" in text_of(js), text_of(js)[:400])
check("K4_intraday_no_note", "khác số lượt này" not in text_of(js), text_of(js)[:400])

# K5: full chain #3224 -> #3227 (last_result overwritten) -> #3228 on one session.
MODE.update(kind="intraday", factory="TMS", day=DAY)
code, js = ask("sáng giờ nhà máy TMS sản xuất thế nào", "s-k5")
check("K5_turn1_source", "quét final" in text_of(js), text_of(js)[:400])
asyncio.run(FAKE_CACHE.set_last_result("s-k5", [{"serial": "XYZ999"}]))
MODE.update(kind="order", factory="TMS", day=DAY)
code, js = ask("kế hoạch sản xuất TMS hôm nay thì thế nào", "s-k5")
check("K5_turn3_200", code == 200, "%s %s" % (code, str(js)[:300]))
check("K5_turn3_source", "theo lệnh" in text_of(js), text_of(js)[:600])
check("K5_turn3_mo01", "MO01: 387" in text_of(js) and "MO01: 0" in text_of(js), text_of(js)[:600])
check("K5_turn3_ca01", "CA01: 391" in text_of(js) and "CA01: 236" in text_of(js), text_of(js)[:600])
check("K5_turn3_sa01", "SA01: 626" in text_of(js) and "SA01: 630" in text_of(js), text_of(js)[:600])

# K6: reversed order (#3228 first, #3224 after) -> the note still appears.
MODE.update(kind="order", factory="TMS", day=DAY)
code, js = ask("kế hoạch sản xuất TMS hôm nay thì thế nào", "s-k6")
check("K6_first_no_note", "khác số lượt này" not in text_of(js), text_of(js)[:400])
MODE.update(kind="intraday", factory="TMS", day=DAY)
code, js = ask("sáng giờ nhà máy TMS sản xuất thế nào", "s-k6")
check("K6_reversed_note", "MO01: 0" in text_of(js) and "MO01: 387" in text_of(js), text_of(js)[:600])
check("K6_reversed_source", "quét final" in text_of(js), text_of(js)[:600])

# K7: same source twice, other day -> no note (e2e, intraday + order branches).
MODE.update(kind="intraday", factory="TMS", day=DAY)
ask("sáng giờ nhà máy TMS sản xuất thế nào", "s-k7")
code, js = ask("sáng giờ nhà máy TMS sản xuất thế nào", "s-k7")
check("K7_same_source_no_note", "khác số lượt này" not in text_of(js), text_of(js)[:400])
MODE.update(kind="order", factory="TMS", day=DAY2)
code, js = ask("kế hoạch sản xuất TMS hôm nay thì thế nào", "s-k7")
check("K7_other_day_no_note", "khác số lượt này" not in text_of(js), text_of(js)[:400])

# K8: cache disabled (the real cache, REDIS_ENABLED=false) -> source sentence still present, no note, no error.
rcmod.cache = REAL_CACHE
try:
    MODE.update(kind="intraday", factory="TMS", day=DAY)
    code, js = ask("sáng giờ nhà máy TMS sản xuất thế nào", "s-k8")
    check("K8_disabled_intraday_200", code == 200, "%s %s" % (code, str(js)[:300]))
    check("K8_disabled_source", "quét final" in text_of(js), text_of(js)[:400])
    MODE.update(kind="order", factory="TMS", day=DAY)
    code, js = ask("kế hoạch sản xuất TMS hôm nay thì thế nào", "s-k8")
    check("K8_disabled_order_200", code == 200, "%s %s" % (code, str(js)[:300]))
    check("K8_disabled_order_source", "theo lệnh" in text_of(js), text_of(js)[:400])
    check("K8_disabled_no_note", "khác số lượt này" not in text_of(js), text_of(js)[:400])
finally:
    rcmod.cache = FAKE_CACHE

# K9: en/ko productionOrder turn states its source in that language.
MODE.update(kind="order", factory="TMS", day=DAY)
code, js = ask("production plan TMS today", "s-k9-en", locale="en")
check("K9_en_source", "production order" in text_of(js).lower(), text_of(js)[:400])
code, js = ask("오늘 TMS 생산 계획", "s-k9-ko", locale="ko")
check("K9_ko_source", "생산 지시" in text_of(js), text_of(js)[:400])

# K10: factory under two names across branches (intraday TMS, order FAC01) -> note; TMS vs DJVN1 -> no note.
MODE.update(kind="intraday", factory="TMS", day=DAY)
ask("sáng giờ nhà máy TMS sản xuất thế nào", "s-k10a")
MODE.update(kind="order", factory="FAC01", day=DAY)
code, js = ask("kế hoạch sản xuất TMS hôm nay thì thế nào", "s-k10a")
check("K10_alias_factory_note", "MO01: 387" in text_of(js) and "MO01: 0" in text_of(js), text_of(js)[:600])
MODE.update(kind="intraday", factory="TMS", day=DAY)
ask("sáng giờ nhà máy TMS sản xuất thế nào", "s-k10b")
MODE.update(kind="order", factory="DJVN1", day=DAY)
code, js = ask("kế hoạch sản xuất TMS hôm nay thì thế nào", "s-k10b")
check("K10_other_factory_no_note", "khác số lượt này" not in text_of(js), text_of(js)[:400])

print("DAT — 0 loi / %d ca" % CA[0] if not LOI else "HONG — %d loi / %d ca: %s" % (len(LOI), CA[0], ", ".join(LOI)))
sys.exit(1 if LOI else 0)
