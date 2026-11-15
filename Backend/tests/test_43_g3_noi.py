# -*- coding: utf-8 -*-
"""MUSE-43-G3: frame objects -> filters in app._kiem_ma_go.

Expectations come from design 4.3 section 8, not from product tables:
flag off leaves the old path untouched; flag on with a frame uses the
resolver output; a mappable item that yields no filter never answers
with a silent factory-wide figure; two line items give one plan with
both items; a warehouse miss goes to the catalogue adapter, and a
catalogue miss or error answers clearly instead of calling data.
Run: python tests/test_43_g3_noi.py (from Backend).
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
from app.adapters import mes_catalog as mc  # noqa: E402
from app.adapters import mes_gateway as gw  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.planner import node_filters as nf  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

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


FILTERS = {"line": "lineCode", "equipment_id": "equipmentCode", "equipment": "equipmentCode",
           "equipment_group": None, "equipment_code": "equipmentCode", "process": "processCode",
           "work_station": None, "model": "modelCode", "material": "materialCode",
           "partner": "partnerCode", "stock": None, "zone": None, "bin": None, "shift_info": None}
B_MIN = {"kg": {"ten_loai_kg": {"equipment_id": "equipment", "material_master": "material"}},
         "doi_tuong_loai": {"line": "line", "nhom_may": "equipment_group", "may": "equipment_id"}}


def node(node_type, node_id, code, name, aliases=None):
    return {"node_type": node_type, "node_id": node_id, "code": code, "name": name, "aliases": aliases or []}


def index(nodes, edges=None, factory="FAC01"):
    return {"factory": factory, "version": "v1", "nodes": nodes, "edges": edges or []}


def cfg(**extra):
    base = {"filter_keys": FILTERS, "b": B_MIN, "locale": "vi", "factory_name": "TMS"}
    base.update(extra)
    return base


def pure_cases():
    r = nf.to_filters({"resolved": [{"nguyen_van": "FC01", "node_type": "line", "node_id": 1, "code": "FC01",
                                     "leaves": [{"node_type": "line", "node_id": 1, "code": "FC01"}]}],
                       "ambiguous": [], "not_found": []}, cfg())
    check("pure single item -> filter", r.get("ma_go") == {"FC01": "lineCode"}, str(r))
    r = nf.to_filters({"resolved": [{"nguyen_van": "group", "node_type": "equipment_group", "node_id": 1, "code": "AIR",
                                     "leaves": [{"node_type": "equipment_id", "node_id": 3, "code": "AL01"},
                                                {"node_type": "equipment_id", "node_id": 4, "code": "AL02"}]}],
                       "ambiguous": [], "not_found": []}, cfg())
    check("pure group -> leaves", r.get("ma_go") == {"AL01": "equipmentCode", "AL02": "equipmentCode"}, str(r))
    two = [{"nguyen_van": "FC01", "node_type": "line", "node_id": 1, "code": "FC01",
            "leaves": [{"node_type": "line", "node_id": 1, "code": "FC01"}]},
           {"nguyen_van": "FC02", "node_type": "line", "node_id": 2, "code": "FC02",
            "leaves": [{"node_type": "line", "node_id": 2, "code": "FC02"}]}]
    r = nf.to_filters({"resolved": two, "ambiguous": [], "not_found": []}, cfg(group_by=["line", "model"]))
    check("pure two items -> one multi list", r.get("nhieu_line", {}).get("lines") == ["FC01", "FC02"]
          and r.get("ma_go") == {"FC01": "lineCode", "FC02": "lineCode"}, str(r))
    r = nf.to_filters({"resolved": two, "ambiguous": [], "not_found": []}, cfg(group_by=["model"]))
    check("pure two items without dimension -> no multi list", "nhieu_line" not in r, str(r))
    r = nf.to_filters({"resolved": [], "ambiguous": [{"nguyen_van": "Line X", "candidates": [
        {"node_type": "line", "node_id": 1, "code": "LX1", "name": "Line X"},
        {"node_type": "line", "node_id": 2, "code": "LX2", "name": "Line X"}]}], "not_found": []}, cfg())
    check("pure ambiguous -> ask again", r.get("hoi", (None,))[0] == "ma_go_mo_ho"
          and len((r.get("hoi") or (None, None, []))[2]) == 2, str(r))
    r = nf.to_filters({"resolved": [], "ambiguous": [],
                       "not_found": [{"nguyen_van": "FC99", "other_factory": ["DJVN1"]}]}, cfg())
    check("pure other factory -> ask again", r.get("hoi", (None,))[0] == "ma_go_nha_may_khac"
          and "DJVN" in (r.get("hoi") or (None, ""))[1], str(r))
    r = nf.to_filters({"resolved": [{"nguyen_van": "bin X", "node_type": "bin", "node_id": 32, "code": "X",
                                     "leaves": [{"node_type": "bin", "node_id": 32, "code": "X"}]}],
                       "ambiguous": [], "not_found": []}, cfg())
    check("pure null key -> fallback", r.get("fallback") == "chua_loc", str(r))
    r = nf.to_filters({"resolved": [{"nguyen_van": "AL01", "node_type": "equipment", "node_id": 3, "code": "AL01",
                                     "leaves": [{"node_type": "equipment", "node_id": 3, "code": "AL01"}]}],
                       "ambiguous": [], "not_found": []}, cfg())
    check("pure kg spelling -> same key", r.get("ma_go") == {"AL01": "equipmentCode"}, str(r))
    r = nf.to_filters({"resolved": two[:1], "ambiguous": [], "not_found": [{"nguyen_van": "missing"}]}, cfg())
    check("pure unresolved passes through for catalogue", r.get("ma_go") == {"FC01": "lineCode"}
          and r.get("not_found") == [{"nguyen_van": "missing"}], str(r))



class FakeResponse:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body

    def json(self):
        return self._body


def catalog_cases():
    calls = []
    old_request = gw.request
    old_headers = ss.SupplyService._headers

    async def fake_request(method, url, params=None, headers=None, **kw):
        calls.append((method, url, params, headers))
        code = (params or {}).get("code")
        if "process" in url:
            body = {"data": {"content": [{"code": code, "name": {"code": code, "name": "Proc Name"}}]}}
        elif "partner" in url:
            body = {"data": {"content": [{"code": code, "englishName": "Partner Name"}]}}
        elif code == "FOUND1":
            body = {"data": {"content": [{"code": "OTHER", "name": "Other"}, {"code": "FOUND1", "name": "Found One"}]}}
        else:
            body = {"data": {"content": []}}
        return FakeResponse(200, body)

    gw.request = fake_request
    ss.SupplyService._headers = lambda self, path: {"Authorization": "Bearer t", "FeatureCode": "user.get", "ScreenId": "PP01010101"}
    try:
        check("catalog exact match wins over contains", run(mc.lookup_code("FAC01", "FOUND1", "line")) == {"code": "FOUND1", "name": "Found One"})
        url = calls[-1][1]
        check("catalog url from config + params", url.startswith("http://example.invalid/api/rest/v1/operation/line/search-v2")
              and calls[-1][2] == {"page": 0, "size": 5, "factoryCode": "FAC01", "code": "FOUND1"}
              and calls[-1][3]["FeatureCode"] == "user.get", str(calls[-1]))
        check("catalog object name", run(mc.lookup_code("FAC01", "PR1", "process")) == {"code": "PR1", "name": "Proc Name"})
        check("catalog partner name field", run(mc.lookup_code("FAC01", "PT1", "partner")) == {"code": "PT1", "name": "Partner Name"})
        check("catalog miss -> None", run(mc.lookup_code("FAC01", "ABSENT", "line")) is None)
        before = len(calls)
        check("catalog no endpoint -> None without call", run(mc.lookup_code("FAC01", "X", "shift_info")) is None and len(calls) == before)
        check("catalog has endpoint", mc.has_endpoint("line") and not mc.has_endpoint("shift_info"))
    finally:
        gw.request = old_request
        ss.SupplyService._headers = old_headers


def fill_cases():
    from app.planner import nhieu_line as nl
    from app.planner import nhieu_line_noi as nl_noi
    from app.planner import thuc_the as tt
    old_load = nl_noi.nap_danh_muc_line_pk
    old_map = nl.anh_xa_pk
    old_list = nl_noi._ma_line_danh_muc

    async def fake_load(factory):
        return [{"line_code": "FC01"}, {"line_code": "FC02"}]

    nl_noi.nap_danh_muc_line_pk = fake_load
    nl.anh_xa_pk = lambda lines, factory, rows: {"pk": {"FC01": 11, "FC02": 22}}
    nl_noi._ma_line_danh_muc = lambda rows: ["FC01", "FC02"]
    try:
        out = run(nf.fill_multi_line({"lines": ["FC01", "FC02"], "pk": {}, "danh_muc": []}, "FAC01"))
        check("fill multi uses old helpers", out == {"lines": ["FC01", "FC02"], "pk": {"FC01": 11, "FC02": 22}, "danh_muc": ["FC01", "FC02"]}, str(out))
    finally:
        nl_noi.nap_danh_muc_line_pk = old_load
        nl.anh_xa_pk = old_map
        nl_noi._ma_line_danh_muc = old_list



def kiem_cases():
    from app.adapters import dw_reader as dw
    from app.planner import thuc_the as tt
    old_frame = ts.khung_luot
    old_indexes = nf.load_indexes
    old_tool = ts.tool_by_name
    old_fill = nf.fill_multi_line
    old_may = tt.nap_danh_muc_may
    old_code = tt.ma_go_trong_cau
    old_tu = tt.co_tu_loai_may
    old_quyen = appmod._nha_may_co_quyen
    old_lookup = dw.lookup_catalog_element
    state = {}

    async def fake_may(factory):
        return []

    async def fake_fill(result, factory):
        out = dict(result)
        out["pk"] = {"FC01": 11, "FC02": 22}
        out["danh_muc"] = ["FC01", "FC02"]
        return out

    def mock_old():
        tt.nap_danh_muc_may = fake_may
        tt.ma_go_trong_cau = lambda text: False
        tt.co_tu_loai_may = lambda text: False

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

    def call(text, plan=None):
        return run(appmod._kiem_ma_go(text, "TMS", plan, None, "vi"))

    try:
        mock_old()
        ts.tool_by_name = lambda name: {"group_by": ["line", "model"]}
        nf.fill_multi_line = fake_fill
        # Flag off: the new path is never entered, even with a frame present.
        os.environ["HIEU_CAU_KHUNG"] = "tat"
        set_frame([{"nguyen_van": "FC01", "loai": "line"}])

        async def boom(factory, extras=()):
            raise AssertionError("new path called while flag off")
        nf.load_indexes = boom
        check("flag off -> old path only", call("san luong hom nay") == {}, "")
        # Two codes, every separator the contract lists, via the frame.
        os.environ["HIEU_CAU_KHUNG"] = "bat"
        fac_index = index([node("line", 1, "FC01", "FC01"), node("line", 2, "FC02", "FC02")])
        set_indexes({"FAC01": fac_index})
        frame_two = [{"nguyen_van": "FC02", "loai": "line"}, {"nguyen_van": "FC01", "loai": "line"}]
        for text in ("san luong FC01 va FC02", "san luong FC01, FC02", "san luong FC01/FC02",
                     "output FC01 and FC02", "FC01\uacfc FC02 \uc0dd\uc591\ub7c9"):
            set_frame(frame_two)
            plan = {"kind": "data", "tool": "san_luong", "args": {"group_by": ["model"]}}
            r = call(text, plan)
            check("flag on two codes %r -> both, one plan" % text, r.get("nhieu_line", {}).get("lines") == ["FC01", "FC02"]
                  and r.get("ma_go") == {"FC01": "lineCode", "FC02": "lineCode"}
                  and r.get("nhieu_line", {}).get("pk") == {"FC01": 11, "FC02": 22}
                  and plan["args"]["group_by"] == ["line", "model"], str(r))
        # Group -> leaves.
        group_index = index([node("equipment_group", 10, "AIR", "air leak", ["c\u00e1c m\u00e1y air leak"]),
                             node("equipment_id", 3, "AL01", "AL01"), node("equipment_id", 4, "AL02", "AL02")],
                            [{"rel": "chua", "src_type": "equipment_group", "src_id": 10, "dst_type": "equipment_id", "dst_id": 3},
                             {"rel": "chua", "src_type": "equipment_group", "src_id": 10, "dst_type": "equipment_id", "dst_id": 4}])
        set_indexes({"FAC01": group_index})
        set_frame([{"nguyen_van": "c\u00e1c m\u00e1y air leak", "loai": "nhom_may"}])
        r = call("dung may air leak hom qua")
        check("flag on group -> leaves", r.get("ma_go") == {"AL01": "equipmentCode", "AL02": "equipmentCode"}, str(r))
        # C2 (v2): the same group through a known tool that cannot filter
        # by machine goes through the shared machine block, not to a
        # silent factory-wide plan: it asks again, naming both machines.
        set_frame([{"nguyen_van": "c\u00e1c m\u00e1y air leak", "loai": "nhom_may"}])
        r = call("san luong cac may air leak hom nay", {"kind": "data", "tool": "san_luong", "args": {"group_by": ["model"]}})
        check("C2 group via unsupported tool -> machine question, no data filter", r.get("hoi", (None,))[0] == "may_chua_ho_tro"
              and "AL01" in (r.get("hoi") or (None, ""))[1] and "AL02" in (r.get("hoi") or (None, ""))[1]
              and "ma_go" not in r, str(r))
        # Ambiguous -> ask again.
        amb_index = index([node("line", 1, "LX1", "Line X"), node("line", 2, "LX2", "Line X")])
        set_indexes({"FAC01": amb_index})
        set_frame([{"nguyen_van": "Line X", "loai": "line"}])
        r = call("san luong Line X")
        check("flag on ambiguous -> ask again", r.get("hoi", (None,))[0] == "ma_go_mo_ho", str(r))

        # Other factory: permitted -> suggestion, not permitted -> catalogue sentence.
        set_indexes({"FAC01": index([]), "DJVN1": index([node("line", 9, "FC99", "FC99")], factory="DJVN1")})

        async def quyen_co(fac_api, tool_plan):
            return ["DJVN1"]

        async def quyen_khong(fac_api, tool_plan):
            return []
        appmod._nha_may_co_quyen = quyen_co
        set_frame([{"nguyen_van": "FC99", "loai": "line"}])
        r = call("san luong FC99")
        check("other factory permitted -> suggestion", r.get("hoi", (None,))[0] == "ma_go_nha_may_khac"
              and "DJVN" in (r.get("hoi") or (None, ""))[1], str(r))

        async def cat_miss(factory, code, adapter=None, timeout_s=30):
            return {"found": False, "available": True, "source": "mes_api", "code": code, "name": None, "reason": ""}
        dw.lookup_catalog_element = cat_miss
        appmod._nha_may_co_quyen = quyen_khong
        set_frame([{"nguyen_van": "FC99", "loai": "line"}])
        r = call("san luong FC99")
        check("other factory not permitted -> catalogue sentence", r.get("hoi", (None,))[0] == "ma_go_khong_danh_muc"
              and ktl.cau("kg_catalog_not_found", "vi", typed="FC99") == (r.get("hoi") or (None, ""))[1], str(r))
        # Catalogue found / unavailable / invariant.
        set_indexes({"FAC01": index([node("line", 1, "FC01", "FC01")])})

        async def cat_found(factory, code, adapter=None, timeout_s=30):
            return {"found": True, "available": True, "source": "mes_api", "code": "NEW9", "name": "New", "reason": ""}
        dw.lookup_catalog_element = cat_found
        set_frame([{"nguyen_van": "FC01", "loai": "line"}, {"nguyen_van": "NEW9", "loai": "line"}])
        r = call("san luong FC01 va NEW9")
        check("catalogue found -> filter with source", r.get("ma_go", {}).get("NEW9") == "lineCode"
              and r.get("ma_go_nguon") == {"NEW9": "mes_api"}, str(r))

        async def cat_down(factory, code, adapter=None, timeout_s=30):
            return {"found": False, "available": False, "source": "unavailable", "code": code, "name": None, "reason": "boom"}
        dw.lookup_catalog_element = cat_down
        set_frame([{"nguyen_van": "MISSING", "loai": "line"}])
        r = call("san luong MISSING")
        check("catalogue error -> clear answer, no data", r.get("hoi", (None,))[0] == "ma_go_khong_kiem_duoc", str(r))
        dw.lookup_catalog_element = cat_miss
        set_frame([{"nguyen_van": "FC01", "loai": "line"}, {"nguyen_van": "MISSING", "loai": "line"}])
        r = call("san luong FC01 va MISSING")
        check("invariant: partial filter never answers alone", "hoi" in r and "ma_go" not in r, str(r))
        # Null key and warehouse failure fall back to the old path.
        set_indexes({"FAC01": index([node("bin", 32, "X", "X", ["bin X"])])})
        before = nf.DEM_G3["chua_loc"]
        set_frame([{"nguyen_van": "bin X", "loai": "bin"}])
        r = call("ton kho bin X")
        check("null key -> old path", r == {} and nf.DEM_G3["chua_loc"] > before, str(r))

        async def dw_down(factory, extras=()):
            raise dw.DwUnavailable("down")
        nf.load_indexes = dw_down
        set_frame([{"nguyen_van": "FC01", "loai": "line"}])
        r = call("san luong FC01")
        check("warehouse down -> old path", r == {}, str(r))
        # 1B.5 (commit fdaecb82): HIEU_CAU_KHUNG is no longer read, so "bong" behaves exactly
        # like "bat": the new path runs, both codes resolve and the plan dimensions are
        # rewritten (the pre-1B.5 shadow pin was replaced under KHOAN-MHM-P1-NO-V2, S2 (C)).
        os.environ["HIEU_CAU_KHUNG"] = "bong"
        nf.load_indexes = old_indexes
        set_indexes({"FAC01": fac_index})
        set_frame([{"nguyen_van": "FC01", "loai": "line"}, {"nguyen_van": "FC02", "loai": "line"}])
        plan = {"kind": "data", "tool": "san_luong", "args": {"group_by": ["model"]}}
        r = call("san luong FC01 va FC02", plan)
        check("1B.5: flag bong -> same as bat, new path runs and dimensions are rewritten",
              r.get("ma_go") == {"FC01": "lineCode", "FC02": "lineCode"}
              and r.get("nhieu_line", {}).get("lines") == ["FC01", "FC02"]
              and plan["args"]["group_by"] == ["line", "model"], str(r))
    finally:
        ts.khung_luot = old_frame
        nf.load_indexes = old_indexes
        ts.tool_by_name = old_tool
        nf.fill_multi_line = old_fill
        tt.nap_danh_muc_may = old_may
        tt.ma_go_trong_cau = old_code
        tt.co_tu_loai_may = old_tu
        appmod._nha_may_co_quyen = old_quyen
        dw.lookup_catalog_element = old_lookup
        os.environ.pop("HIEU_CAU_KHUNG", None)


def main():
    pure_cases()
    catalog_cases()
    fill_cases()
    kiem_cases()
    print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

