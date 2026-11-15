# -*- coding: utf-8 -*-
"""KHOAN-LOC-CHUA-KIEM-V1 (GS E249 (3)): a filter key with no catalogue
endpoint runs as an UNCHECKED filter instead of stopping the turn.

Expectations come from the brief (chat-that #3174), not from product
tables: the typed model value goes into the query as a filter, and the
answer is verified against the turn's own rows:
  - rows all match the typed value -> figures plus the short direct-filter
    note naming the value;
  - no rows -> the no-data sentence naming the value and the period;
  - a row with a different value (the API ignored the parameter), or no
    response column to check against -> the unverified-filter sentence
    and NO figure from the result anywhere in the answer;
  - the request sent for the turn carries the filter parameter = CMP.
Types WITH a catalogue endpoint (found / not found / MES error) and a
null filter key keep the old behaviour exactly.

Run: python tests/test_g3_unchecked_filter.py (from Backend).
"""
import asyncio
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu-mhm-p4p5", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokMhmP4P5-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://mhm:x@127.0.0.1:1/khong_co"})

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


def cau_or(key, loc, **kw):
    from app.ai import khung_tra_loi as ktl
    try:
        return ktl.cau(key, loc, **kw)
    except Exception:  # noqa: BLE001 - a missing new key is a failed check, not a crash
        return ""


# ---------------------------------------------------------------- unit: row check
def unit_cases():
    from app import app as appmod
    from app.adapters import mes_catalog

    response_columns = getattr(mes_catalog, "response_columns", None)
    status = getattr(appmod, "_unchecked_filter_status", None)
    if response_columns is None or status is None:
        for name in ("response_columns: modelCode maps to response columns from config",
                     "response_columns: an unconfigured filter key has no column",
                     "row check: every row matching -> matched",
                     "row check: a differing SECOND row -> mismatch (every row is checked)",
                     "row check: no response column -> no_column",
                     "row check: object cell carrying the code -> matched",
                     "row check: the first configured column present decides the row"):
            check(name, False, "the unchecked-filter helpers do not exist yet")
        return
    cols = response_columns("modelCode")
    check("response_columns: modelCode maps to response columns from config",
          "modelCode" in cols and "model" in cols, str(cols))
    check("response_columns: an unconfigured filter key has no column",
          response_columns("no_such_key") == [], str(response_columns("no_such_key")))
    check("row check: every row matching -> matched",
          status([{"modelCode": "CMP"}, {"modelCode": "cmp "}], "CMP", cols) == "matched")
    check("row check: a differing SECOND row -> mismatch (every row is checked)",
          status([{"modelCode": "CMP"}, {"modelCode": "XYZ"}], "CMP", cols) == "mismatch")
    check("row check: no response column -> no_column",
          status([{"qty": 5}], "CMP", cols) == "no_column")
    check("row check: object cell carrying the code -> matched",
          status([{"model": {"code": "CMP"}}], "CMP", cols) == "matched")
    check("row check: the first configured column present decides the row",
          status([{"modelCode": "XYZ", "modelName": "CMP"}], "CMP", cols) == "mismatch")


# ------------------------------------------------- level 1: _kiem_ma_go (catalogue step)
def level1_cases():
    from app import app as appmod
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

    def node(node_type, node_id, code, name):
        return {"node_type": node_type, "node_id": node_id, "code": code, "name": name, "aliases": []}

    def set_frame(items):
        ts.khung_luot = lambda: {"doi_tuong": items}

    async def fake_indexes(factory, extras=()):
        return {"FAC01": {"factory": "FAC01", "version": "v1",
                          "nodes": [node("line", 1, "FC01", "FC01")], "edges": []}}

    async def cat_miss(factory, code, adapter=None, timeout_s=30):
        state["calls"] += 1
        return {"found": False, "available": True, "source": "mes_api", "code": code, "name": None, "reason": ""}

    async def cat_found(factory, code, adapter=None, timeout_s=30):
        state["calls"] += 1
        return {"found": True, "available": True, "source": "mes_api", "code": "CMP", "name": "CMP line", "reason": ""}

    async def cat_down(factory, code, adapter=None, timeout_s=30):
        state["calls"] += 1
        return {"found": False, "available": False, "source": "unavailable", "code": code, "name": None, "reason": "boom"}

    def call(text, loc="vi"):
        return run(appmod._kiem_ma_go(text, "TMS", None, None, loc))

    try:
        tt.nap_danh_muc_may = fake_may
        tt.ma_go_trong_cau = lambda text: False
        tt.co_tu_loai_may = lambda text: False
        ts.tool_by_name = lambda name: {"group_by": ["line", "model"]}
        nf.load_indexes = fake_indexes
        nf.fill_multi_line = fake_fill
        appmod._nha_may_co_quyen = no_rights
        os.environ["HIEU_CAU_KHUNG"] = "bat"

        # No-endpoint type (model) with a filter key: unchecked filter, no ask-back.
        dw.lookup_catalog_element = cat_miss
        state["calls"] = 0
        set_frame([{"nguyen_van": "CMP", "loai": "model"}])
        r = call("san luong model CMP")
        check("no-endpoint model: no ask-back", "hoi" not in r, str(r))
        check("no-endpoint model: typed value becomes the filter",
              r.get("ma_go") == {"CMP": "modelCode"}, str(r))
        check("no-endpoint model: filter source is marked unchecked",
              r.get("ma_go_nguon") == {"CMP": "unchecked"}, str(r))
        check("no-endpoint model: the live catalogue lookup is never called",
              state["calls"] == 0, str(state))

        # Endpoint type, not found: the named not-found sentence, unchanged.
        set_frame([{"nguyen_van": "CMP", "loai": "line"}])
        r = call("san luong CMP")
        hoi = r.get("hoi") or (None, "")
        check("endpoint type not found: ask-back code kept", hoi[0] == "ma_go_khong_danh_muc", str(r))
        check("endpoint type not found: named not-found sentence kept",
              hoi[1] == cau_or("kg_catalog_not_found", "vi", typed="CMP"), hoi[1])

        # Endpoint type, found: filter by the found code, source mes_api.
        dw.lookup_catalog_element = cat_found
        set_frame([{"nguyen_van": "CMP", "loai": "line"}])
        r = call("san luong CMP")
        check("endpoint type found: filter by the found code, source mes_api",
              r.get("ma_go") == {"CMP": "lineCode"} and r.get("ma_go_nguon") == {"CMP": "mes_api"}
              and "hoi" not in r, str(r))

        # Endpoint type, MES error: the old MES-error sentence, unchanged.
        from app.ai import khung_tra_loi as ktl
        dw.lookup_catalog_element = cat_down
        set_frame([{"nguyen_van": "CMP", "loai": "line"}])
        r = call("san luong CMP")
        hoi = r.get("hoi") or (None, "")
        check("endpoint type MES error: old MES-error sentence kept",
              hoi[0] == "ma_go_khong_kiem_duoc" and hoi[1] == ktl.cau_loi_mes_unreachable("vi"), str(r))

        # Null filter key (bin): the old path takes the turn (DEM_G3 chua_loc grows).
        dw.lookup_catalog_element = cat_miss
        before = nf.DEM_G3["chua_loc"]
        set_frame([{"nguyen_van": "ZZ-99", "loai": "bin"}])
        r = call("san luong bin ZZ-99")
        check("null filter key: no G3 filter is produced",
              "ZZ-99" not in (r.get("ma_go") or {}), str(r))
        check("null filter key: DEM_G3 chua_loc grows (old path)",
              nf.DEM_G3["chua_loc"] > before, str(dict(nf.DEM_G3)))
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


# ------------------------------------------------------------- level 2: /analyze e2e
def e2e_cases():
    import _mhm_p4p5_lib as L  # noqa: F401  (sets the environment + fakes)
    from _mhm_p4p5_lib import LLM, appmod, hoi
    from app.adapters import dw_reader, mes_gateway
    from app.planner import thuc_the

    with open(os.path.join(HERE, "fixtures", "kg_gia_43_g3.json"), encoding="utf-8") as f:
        indexes = json.load(f)
    plans = []
    rows_box = [[]]

    async def fake_kg(factory, *a, **kw):
        idx = indexes.get({"TMS": "FAC01", "DJVN": "DJVN1"}.get(str(factory), str(factory)))
        if idx is None:
            raise dw_reader.DwUnavailable("fake kg index: unknown factory")
        return copy.deepcopy(idx)

    async def fake_adapter(plan):
        plans.append(copy.deepcopy(plan))
        return copy.deepcopy(rows_box[0])

    async def fake_gateway(method, url, **kw):
        return mes_gateway.CachedResponse(200, json.dumps({"data": {"content": [], "totalPages": 1, "totalElements": 0}}))

    async def fake_rights(fac, args=None):
        return []

    hoi("khoi tao")
    dw_reader.kg_index = fake_kg
    appmod.planner.data_adapter.execute = fake_adapter
    mes_gateway.request = fake_gateway
    thuc_the.nha_may_co_quyen = fake_rights

    def frame(items):
        return {"kind": "data", "tool": "kiem_tra", "args": {"from": "2026-06-23", "to": "2026-11-13"},
                "khung": {"loai_cau": "data", "doi_tuong": items, "cum_ky_nguyen_van": "23/06-13/11",
                          "thoi_gian": {"kieu": "ky_lich", "nguyen_van": "23/06-13/11",
                                        "don_vi": "ngay", "vi_tri": "nay"}}}

    question = "K\u1ebft qu\u1ea3 PQC TMS 23/06-13/11 model CMP"
    items = [{"loai": "model", "nguyen_van": "CMP"}]

    def ask(rows, loc="vi", q=None):
        rows_box[0] = rows
        LLM.xoa()
        LLM.dat("cmp", frame(items))
        del plans[:]
        return hoi(q or question, loc=loc, fac="TMS", khung="bat")

    def filters_of():
        return [dict(p.get("filters") or {}) for p in plans]

    def body_text(res):
        return json.dumps(res["body"], ensure_ascii=False, default=str)

    def has_sentence(res, key, loc, **kw):
        s = cau_or(key, loc, **kw)
        return bool(s) and s in res["text"]

    # 1) Every row is CMP -> figures plus the direct-filter note; the request
    #    sent for the turn carries the filter parameter = CMP.
    res = ask([{"modelCode": "CMP", "qty": 777001, "ngQty": 3}, {"modelCode": "cmp", "qty": 10, "ngQty": 0}])
    fs = filters_of()
    data = (res["body"].get("planner_result") or {}).get("data") or []
    check("#3174 all-CMP rows: one data plan runs", res["status"] == 200 and len(plans) == 1, str(fs))
    check("#3174 all-CMP rows: the request carries the filter parameter modelCode=CMP",
          bool(fs) and fs[0].get("modelCode") == "CMP", str(fs))
    check("#3174 all-CMP rows: figures are returned", any(r.get("qty") == 777001 for r in data), str(data))
    check("#3174 all-CMP rows: the direct-filter note names CMP",
          has_sentence(res, "unchecked_filter_direct_note", "vi", typed="CMP"), res["text"][:300])

    # 2) No rows -> the no-data sentence for CMP in the period, no figures.
    res = ask([])
    expect = cau_or("unchecked_filter_no_data", "vi", typed="CMP", period="ng\u00e0y 23/06/2026")
    check("#3174 empty: the no-data sentence names CMP and the period",
          bool(expect) and expect in res["text"], res["text"][:300])
    check("#3174 empty: no data rows are returned",
          ((res["body"].get("planner_result") or {}).get("data") or []) == [], body_text(res)[:200])

    # 3) A row with another model (API ignored the parameter) -> unverified
    #    sentence, and no figure from the result anywhere in the answer.
    #    The foreign row carries its model in the name column: the planner's
    #    row scope filter only reads code columns, so this row reaches the
    #    answer phase unchecked -- exactly the gap law (B) guards.
    res = ask([{"modelCode": "CMP", "qty": 777001}, {"modelName": "XYZ", "qty": 555002}])
    check("#3174 mixed rows: the unverified-filter sentence names CMP",
          has_sentence(res, "unchecked_filter_unverified", "vi", typed="CMP"), res["text"][:300])
    check("#3174 mixed rows: no result figure appears anywhere in the body",
          "555002" not in body_text(res) and "777001" not in body_text(res), body_text(res)[:300])
    check("#3174 mixed rows: no data rows are returned",
          ((res["body"].get("planner_result") or {}).get("data") or []) == [], body_text(res)[:200])

    # 4) Rows without a model column -> same unverified answer, no figures.
    res = ask([{"qty": 777001, "ngQty": 3}])
    check("#3174 no model column: the unverified-filter sentence names CMP",
          has_sentence(res, "unchecked_filter_unverified", "vi", typed="CMP"), res["text"][:300])
    check("#3174 no model column: no result figure appears anywhere in the body",
          "777001" not in body_text(res), body_text(res)[:300])

    # 5) English question -> the English direct-filter note.
    res = ask([{"modelCode": "CMP", "qty": 777001}], loc="en", q="PQC results TMS 23/06-13/11 model CMP")
    check("#3174 en: the direct-filter note is the English key and names CMP",
          has_sentence(res, "unchecked_filter_direct_note", "en", typed="CMP"), res["text"][:300])


# ---------------------------------------------------------------- sentence keys
def sentence_cases():
    for key, kw in (("unchecked_filter_no_data", {"typed": "CMP", "period": "X"}),
                    ("unchecked_filter_unverified", {"typed": "CMP"}),
                    ("unchecked_filter_direct_note", {"typed": "CMP"})):
        for loc in ("vi", "en", "ko"):
            s = cau_or(key, loc, **kw)
            check("new key %s in %s names CMP" % (key, loc), "CMP" in s, s)
    check("no-data vi wording: no data for CMP in the period",
          "Kh\u00f4ng c\u00f3 d\u1eef li\u1ec7u cho CMP trong k\u1ef3" in cau_or(
              "unchecked_filter_no_data", "vi", typed="CMP", period="X"))
    check("unverified vi wording: filter could not be verified, no figure",
          "ch\u01b0a ki\u1ec3m \u0111\u01b0\u1ee3c b\u1ed9 l\u1ecdc CMP" in cau_or(
              "unchecked_filter_unverified", "vi", typed="CMP"))
    check("direct-note vi wording: filtered directly on MES",
          "l\u1ecdc tr\u1ef1c ti\u1ebfp theo MES" in cau_or(
              "unchecked_filter_direct_note", "vi", typed="CMP"))
    with open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8") as f:
        lines = [ln.strip() for ln in f]
    pos = next((i for i, ln in enumerate(lines) if ln.startswith("kg_catalog_unchecked:")), -1)
    following = [ln.split(":", 1)[0] for ln in lines[pos + 1:pos + 5] if ln and not ln.startswith("#")]
    check("new keys sit directly under kg_catalog_unchecked in ontology.yaml",
          pos >= 0 and following[:3] == ["unchecked_filter_no_data", "unchecked_filter_unverified",
                                         "unchecked_filter_direct_note"], str(following))


if __name__ == "__main__":
    unit_cases()
    level1_cases()
    e2e_cases()
    sentence_cases()
    print("test_g3_unchecked_filter: DAT — 0 loi / %d ca" % total if fails == 0
          else "test_g3_unchecked_filter: HONG — %d loi / %d ca" % (fails, total))
    sys.exit(1 if fails else 0)
