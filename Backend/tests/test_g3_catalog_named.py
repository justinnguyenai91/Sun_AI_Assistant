# -*- coding: utf-8 -*-
"""KHOAN-DANHMUC-TEN-V1: the G3 catalogue step names the typed element.

Expectations come from the brief (chat-that #3174), not from product
tables: when the warehouse index misses an element, the old answer used
one shared sentence ("not in the catalogue as of last night") for two
different situations, so the user could not tell which element was
meant, nor whether Sun had actually checked the live MES catalogue.

Cases (all through app._kiem_ma_go, the noi G3 harness shape, with a
fake KG index and a fake catalogue lookup):
  - a type WITH a catalogue endpoint (line), live lookup available but
    not found -> the not-found sentence names the typed text ("CMP"),
    in vi/en/ko, and never says "as of last night";
  - a type WITHOUT a catalogue endpoint (model: it has a filter key but
    mes_catalog.yaml lists no endpoint for it) -> a DIFFERENT sentence
    saying Sun could not check the element, naming it, and the live
    lookup is never called;
  - lookup not available (MES error) -> the old MES-error sentence,
    unchanged;
  - lookup found -> the flow continues with the found code as before;
  - a very long typed name / one with control or invisible characters
    -> the sentence carries the cleaned name only (the shared name
    cleaning: invisible characters dropped, whitespace/control runs
    become one space, capped length), never the raw text;
  - the old kg_not_in_catalog sentence itself is unchanged in vi/en/ko,
    and the two new keys sit in ontology.yaml directly under it.
Run: python tests/test_g3_catalog_named.py (from Backend).
"""
import asyncio
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "true",
    "MES_FACTORY_BASE_URLS": '{"FAC01": "http://example.invalid", "DJVN1": "http://example.invalid"}',
    "EXTERNAL_API_BASE_URL": "http://example.invalid", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokTester", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"})

from app import app as appmod  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if cond:
        print("  OK: %s" % name)
    else:
        fails += 1
        print("  SAI: %s %s" % (name, info))


def run(coro):
    return asyncio.get_event_loop_policy().new_event_loop().run_until_complete(coro)


def node(node_type, node_id, code, name):
    return {"node_type": node_type, "node_id": node_id, "code": code, "name": name, "aliases": []}


def index(nodes, factory="FAC01"):
    return {"factory": factory, "version": "v1", "nodes": nodes, "edges": []}


def sentence_of(result):
    hoi = result.get("hoi") if isinstance(result, dict) else None
    return hoi[1] if isinstance(hoi, tuple) and len(hoi) > 1 else ""


def code_of(result):
    hoi = result.get("hoi") if isinstance(result, dict) else None
    return hoi[0] if isinstance(hoi, tuple) and hoi else None

def cau_or(key, loc, **kw):
    try:
        return ktl.cau(key, loc, **kw)
    except Exception:  # noqa: BLE001 - a missing new key is a failed check, not a crash
        return ""



def named_cases():
    from app.adapters import dw_reader as dw
    from app.planner import node_filters as nf
    from app.planner import thuc_the as tt
    from app.planner import tool_selector as ts
    saved = {"frame": ts.khung_luot, "indexes": nf.load_indexes, "tool": ts.tool_by_name,
             "fill": nf.fill_multi_line, "may": tt.nap_danh_muc_may, "code": tt.ma_go_trong_cau,
             "tu": tt.co_tu_loai_may, "quyen": appmod._nha_may_co_quyen, "lookup": dw.lookup_catalog_element}
    state = {"calls": 0}

    async def fake_may(factory):
        return []

    async def fake_fill(result, factory):
        out = dict(result)
        out["pk"] = {}
        out["danh_muc"] = []
        return out

    async def no_rights(fac_api, tool_plan):
        return []

    def set_frame(items):
        ts.khung_luot = lambda: {"doi_tuong": items}

    def set_indexes(mapping):
        async def fake(factory, extras=()):
            out = {}
            if factory in mapping:
                out[factory] = mapping[factory]
            for other in (extras or []):
                if other in mapping:
                    out[other] = mapping[other]
            return out
        nf.load_indexes = fake

    async def cat_miss(factory, code, adapter=None, timeout_s=30):
        state["calls"] += 1
        return {"found": False, "available": True, "source": "mes_api", "code": code, "name": None, "reason": ""}

    async def cat_down(factory, code, adapter=None, timeout_s=30):
        state["calls"] += 1
        return {"found": False, "available": False, "source": "unavailable", "code": code, "name": None, "reason": "boom"}

    async def cat_found(factory, code, adapter=None, timeout_s=30):
        state["calls"] += 1
        return {"found": True, "available": True, "source": "mes_api", "code": "CMP", "name": "CMP line", "reason": ""}

    def call(text, loc="vi"):
        return run(appmod._kiem_ma_go(text, "TMS", None, None, loc))

    try:
        tt.nap_danh_muc_may = fake_may
        tt.ma_go_trong_cau = lambda text: False
        tt.co_tu_loai_may = lambda text: False
        ts.tool_by_name = lambda name: {"group_by": ["line", "model"]}
        nf.fill_multi_line = fake_fill
        appmod._nha_may_co_quyen = no_rights
        os.environ["HIEU_CAU_KHUNG"] = "bat"
        set_indexes({"FAC01": index([node("line", 1, "FC01", "FC01")])})
        # 1) Endpoint type, live lookup available + not found: named sentence.
        dw.lookup_catalog_element = cat_miss
        set_frame([{"nguyen_van": "CMP", "loai": "line"}])
        r = call("san luong CMP")
        s = sentence_of(r)
        check("catalog miss (endpoint type) keeps the ask-back code", code_of(r) == "ma_go_khong_danh_muc", str(r))
        check("catalog miss sentence names the typed element", "CMP" in s, s)
        check("catalog miss sentence is the new not-found sentence",
              s == cau_or("kg_catalog_not_found", "vi", typed="CMP"), s)
        check("catalog miss sentence drops the old 'as of last night' claim",
              "t\u1ed1i qua" not in s and s != ktl.cau("kg_not_in_catalog", "vi"), s)
        for loc in ("en", "ko"):
            set_frame([{"nguyen_van": "CMP", "loai": "line"}])
            s_loc = sentence_of(call("san luong CMP", loc=loc))
            check("catalog miss sentence in %s names CMP and uses the new key" % loc,
                  "CMP" in s_loc and s_loc == cau_or("kg_catalog_not_found", loc, typed="CMP"), s_loc)

        # 2) No-endpoint type (model) with a filter key: GS E249 (3) runs the query with the
        # filter unchecked instead of asking back (answer-side checks: test_g3_unchecked_filter).
        state["calls"] = 0
        set_frame([{"nguyen_van": "CMP", "loai": "model"}])
        r = call("san luong model CMP")
        s = sentence_of(r)
        check("no-endpoint type with a filter key no longer asks back", code_of(r) != "ma_go_khong_danh_muc", str(r))
        check("no-endpoint type carries CMP as an unchecked filter",
              (r.get("ma_go") or {}).get("CMP") == "modelCode" and (r.get("ma_go_nguon") or {}).get("CMP") == "unchecked", str(r))
        check("no-endpoint sentence is not the old unchecked ask-back",
              s != cau_or("kg_catalog_unchecked", "vi", typed="CMP"), s)
        check("no-endpoint sentence differs from the not-found sentence",
              s != cau_or("kg_catalog_not_found", "vi", typed="CMP"), s)
        check("no-endpoint branch never calls the live lookup", state["calls"] == 0, str(state))

        # 3) Lookup not available: the old MES-error sentence, unchanged.
        dw.lookup_catalog_element = cat_down
        set_frame([{"nguyen_van": "CMP", "loai": "line"}])
        r = call("san luong CMP")
        s = sentence_of(r)
        check("catalog unavailable keeps the MES-error code", code_of(r) == "ma_go_khong_kiem_duoc", str(r))
        check("catalog unavailable keeps the old MES-error sentence",
              s == ktl.cau_loi_mes_unreachable("vi") and s != cau_or("kg_catalog_not_found", "vi", typed="CMP"), s)
        # 4) Lookup found: the flow continues with the found code.
        dw.lookup_catalog_element = cat_found
        set_frame([{"nguyen_van": "CMP", "loai": "line"}])
        r = call("san luong CMP")
        check("catalog found -> filter by the found code, no ask-back",
              r.get("ma_go") == {"CMP": "lineCode"} and "hoi" not in r, str(r))

        # 5) Very long typed name: only the cleaned name reaches the sentence.
        dw.lookup_catalog_element = cat_miss
        long_name = "CMP" + "Z" * 120
        set_frame([{"nguyen_van": long_name, "loai": "line"}])
        s = sentence_of(call("san luong " + long_name))
        check("very long typed name is capped by the shared cleaning",
              long_name not in s and s == cau_or("kg_catalog_not_found", "vi", typed=long_name[:40]), s[:120])

        # 6) Control / invisible characters in the typed name are cleaned out.
        weird = "CM\u200bP\nX"
        set_frame([{"nguyen_van": weird, "loai": "line"}])
        s = sentence_of(call("san luong CMP X"))
        check("control/invisible characters never reach the sentence",
              "\n" not in s and "\u200b" not in s
              and s == cau_or("kg_catalog_not_found", "vi", typed="CMP X"), repr(s))
    finally:
        ts.khung_luot = saved["frame"]
        nf.load_indexes = saved["indexes"]
        ts.tool_by_name = saved["tool"]
        nf.fill_multi_line = saved["fill"]
        tt.nap_danh_muc_may = saved["may"]
        tt.ma_go_trong_cau = saved["code"]
        tt.co_tu_loai_may = saved["tu"]
        appmod._nha_may_co_quyen = saved["quyen"]
        dw.lookup_catalog_element = saved["lookup"]


def sentence_cases():
    # The old shared sentence is untouched (approved BAI 59 text).
    check("kg_not_in_catalog vi unchanged",
          ktl.cau("kg_not_in_catalog", "vi") == "Ph\u1ea7n t\u1eed n\u00e0y ch\u01b0a c\u00f3 trong danh m\u1ee5c t\u1edbi t\u1ed1i qua.",
          ktl.cau("kg_not_in_catalog", "vi"))
    check("kg_not_in_catalog en unchanged",
          ktl.cau("kg_not_in_catalog", "en") == "This item was not in the catalogue as of last night.",
          ktl.cau("kg_not_in_catalog", "en"))
    check("kg_not_in_catalog ko unchanged",
          ktl.cau("kg_not_in_catalog", "ko") == "\uc774 \ud56d\ubaa9\uc740 \uc5b4\uc82f\ubc24 \uae30\uc900\uc73c\ub85c \ubaa9\ub85d\uc5d0 \uc5c6\uc5c8\uc2b5\ub2c8\ub2e4.",
          ktl.cau("kg_not_in_catalog", "ko"))
    # The new keys exist in all three languages and name the element.
    for key in ("kg_catalog_not_found", "kg_catalog_unchecked"):
        for loc in ("vi", "en", "ko"):
            try:
                s = ktl.cau(key, loc, typed="CMP")
                ok = "CMP" in s
            except Exception as ex:  # noqa: BLE001
                s, ok = "%s: %s" % (type(ex).__name__, ex), False
            check("new key %s in %s names the element" % (key, loc), ok, s)
    check("the two new vi sentences differ",
          cau_or("kg_catalog_not_found", "vi", typed="CMP") != cau_or("kg_catalog_unchecked", "vi", typed="CMP"))
    # Placement: both new keys sit in ontology.yaml directly under kg_not_in_catalog.
    with open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8") as f:
        lines = [ln.strip() for ln in f]
    pos = next((i for i, ln in enumerate(lines) if ln.startswith("kg_not_in_catalog:")), -1)
    following = [ln.split(":", 1)[0] for ln in lines[pos + 1:pos + 4] if ln and not ln.startswith("#")]
    check("new keys sit directly under kg_not_in_catalog in ontology.yaml",
          pos >= 0 and following[:2] == ["kg_catalog_not_found", "kg_catalog_unchecked"], str(following))


if __name__ == "__main__":
    named_cases()
    sentence_cases()
    print("test_g3_catalog_named: DAT — 0 loi / %d ca" % total if fails == 0
          else "test_g3_catalog_named: HONG — %d loi / %d ca" % (fails, total))
    sys.exit(1 if fails else 0)
