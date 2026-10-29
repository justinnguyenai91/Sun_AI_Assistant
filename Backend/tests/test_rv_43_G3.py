# -*- coding: utf-8 -*-
"""MUSE-R-43-G3-V2 cross-review (reviewer M3, round 2 of G3).

Expectations are hand-written from design 4.3 section 8 and its round-2
rulings C1-C3 (kem/PHAN-HOI-v2.md, kem/thiet-ke-4.3-phan-giai-nut.md
section 8), never derived from the code under test and never copied from
product tables or expressions:
  A. C1 pure cases (the round-1 review cases, kept): a node whose own
     type has a filter key contributes its own code; only a keyless group
     expands to its leaves; two lines survive in one multi-line result.
  B. Warehouse switch: DW_READ_ENABLED off means the warehouse is not
     read at all (every other warehouse reader in the repository checks
     the same switch before connecting). In bong/bat mode the new G3
     path must therefore not call the KG index loader, and bat must fall
     back to the old path, which itself returns nothing while disabled.
  C. C2 e2e (the coverage the round-2 note asked for): two codes under
     one non-line, non-machine key (process / model / material /
     partner), in vi/en/ko, ask again with the ambiguous-code question
     naming both codes; no silent filter is produced.
  D. nhieu_line is for line codes only (acceptance contract): two
     machine codes, or a machine group, through a real tool that groups
     by both equipment and line must never come back as a multi-LINE
     result carrying machine codes; two processes with no known tool
     must not either.
  E. Mixed and single-item controls.
Run: python3 tests/test_rv_43_G3.py (from Backend).
"""
import asyncio
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "true",
    "MES_FACTORY_BASE_URLS": '{"FAC01": "http://example.invalid", "DJVN1": "http://example.invalid"}',
    "EXTERNAL_API_BASE_URL": "http://example.invalid", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokTester", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"})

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


async def _coro(v):
    return v


def pure_cases():
    try:
        from app.planner import node_filters as nf
        from app.planner import node_resolver as nr
    except Exception as exc:  # noqa: BLE001
        check("A pure: node_filters importable", False, "%s: %s" % (type(exc).__name__, exc))
        return

    def node(t, i, c, n):
        return {"node_type": t, "node_id": i, "code": c, "name": n, "aliases": []}

    def edge(rel, st, si, dt, di):
        return {"rel": rel, "src_type": st, "src_id": si, "dst_type": dt, "dst_id": di}

    index = {"factory": "FAC01", "version": "review-handwritten", "nodes": [
        node("line", 101, "FC01", "Alpha Line"), node("line", 102, "FC02", "Beta Line"),
        node("process", 110, "PR-A", "Process A"), node("process", 111, "PR-B", "Process B"),
        node("work_station", 201, "WS-A1", "Station A1"),
        node("equipment_group", 401, "AIRG", "Air Leak"),
        node("equipment_code", 411, "ALT", "Air Leak Tester"),
        node("equipment_id", 301, "AL-01", "Air Leak Tester 1"),
        node("equipment_id", 302, "AL-02", "Air Leak Tester 2")],
        "edges": [edge("chua", "line", 101, "process", 110), edge("chua", "process", 110, "work_station", 201),
                  edge("phan_loai", "equipment_group", 401, "equipment_code", 411),
                  edge("phan_loai", "equipment_code", 411, "equipment_id", 301),
                  edge("phan_loai", "equipment_code", 411, "equipment_id", 302)]}

    def tf(items, group_by):
        resolved = nr.resolve(items, {"FAC01": index}, "FAC01", nf.load_b())
        cfg = {"filter_keys": nf.load_filter_keys(), "b": nf.load_b(),
               "doi_tuong_loai": nf.load_frame_mapping(), "locale": "vi",
               "factory_name": "TMS", "group_by": group_by, "multi_line_filter_key": "lineCode"}
        return nf.to_filters(resolved, cfg)

    out = tf([{"loai": "line", "nguyen_van": "FC01"}], ["line", "model"])
    check("A1 one line FC01 (linked onward) -> its own lineCode", out.get("ma_go") == {"FC01": "lineCode"}, str(out))
    out = tf([{"loai": "line", "nguyen_van": "FC01"}, {"loai": "line", "nguyen_van": "FC02"}], ["line", "model"])
    check("A2 two lines -> both lineCodes, one multi-line list in order",
          out.get("ma_go") == {"FC01": "lineCode", "FC02": "lineCode"}
          and (out.get("nhieu_line") or {}).get("lines") == ["FC01", "FC02"], str(out))
    out = tf([{"loai": "cong_doan", "nguyen_van": "Process A"}], ["line", "model"])
    check("A3 one process PR-A (linked onward) -> its own processCode", out.get("ma_go") == {"PR-A": "processCode"}, str(out))
    out = tf([{"loai": "line", "nguyen_van": "FC02"}], ["line", "model"])
    check("A4 control: one line FC02 -> its own lineCode", out.get("ma_go") == {"FC02": "lineCode"}, str(out))
    out = tf([{"loai": "may", "nguyen_van": "air leak"}], ["line", "model"])
    check("A5 machine group air leak -> every leaf equipment code",
          out.get("ma_go") == {"AL-01": "equipmentCode", "AL-02": "equipmentCode"}, str(out))
    out = tf([{"loai": "cong_doan", "nguyen_van": "Process A"}, {"loai": "cong_doan", "nguyen_van": "Process B"}], [])
    check("D4 two processes, tool dimensions unknown -> no multi-line result (lines are lines only)",
          "nhieu_line" not in out and out.get("ma_go") == {"PR-A": "processCode", "PR-B": "processCode"}, str(out))



def kiem_cases():
    try:
        from app import app as appmod
        from app.adapters import dw_reader as dw
        from app.planner import node_filters as nf
        from app.planner import tool_selector as ts
        from app.planner import thuc_the as tt
    except Exception as exc:  # noqa: BLE001
        check("B/C/D/E wiring: app modules importable", False, "%s: %s" % (type(exc).__name__, exc))
        return

    def node(t, i, c, n):
        return {"node_type": t, "node_id": i, "code": c, "name": n, "aliases": []}

    def edge(rel, st, si, dt, di):
        return {"rel": rel, "src_type": st, "src_id": si, "dst_type": dt, "dst_id": di}

    idx = {"factory": "FAC01", "version": "v1", "nodes": [
        node("line", 1, "FC01", "Alpha Line"), node("line", 2, "FC02", "Beta Line"),
        node("process", 110, "PR-A", "Process A"), node("process", 111, "PR-B", "Process B"),
        node("model", 210, "MD-1", "Model One"), node("model", 211, "MD-2", "Model Two"),
        node("material", 310, "MT-1", "Material One"), node("material", 311, "MT-2", "Material Two"),
        node("partner", 410, "PT-1", "Partner One"), node("partner", 411, "PT-2", "Partner Two"),
        node("equipment_code", 510, "ALT", "Air Leak Tester"),
        node("equipment_id", 301, "AL-01", "Air Leak Tester 1"),
        node("equipment_id", 302, "AL-02", "Air Leak Tester 2"),
        node("equipment_group", 401, "AIRG", "Air Leak"),
        node("work_station", 610, "WS-A1", "Station A1")],
        "edges": [edge("phan_loai", "equipment_group", 401, "equipment_id", 301),
                  edge("phan_loai", "equipment_group", 401, "equipment_id", 302)]}
    saved = {"frame": ts.khung_luot, "indexes": nf.load_indexes, "tool": ts.tool_by_name,
             "fill": nf.fill_multi_line, "may": tt.nap_danh_muc_may, "code": tt.ma_go_trong_cau,
             "tu": tt.co_tu_loai_may, "quyen": appmod._nha_may_co_quyen, "lookup": dw.lookup_catalog_element,
             "kg": dw.kg_index}
    kg_calls = []

    async def fake_kg(factory, *a, **kw):
        kg_calls.append(str(factory))
        return idx

    async def fake_indexes(factory, extras=()):
        kg_calls.append(str(factory))
        return {factory: idx}

    async def fake_fill(result, factory):
        out = dict(result)
        out["pk"] = {}
        out["danh_muc"] = ["FC01", "FC02"]
        return out

    async def cat_miss(factory, code, adapter=None, timeout_s=30):
        return {"found": False, "available": True, "source": "mes_api", "code": code, "name": None, "reason": ""}

    tt.nap_danh_muc_may = lambda factory: _coro([])
    tt.ma_go_trong_cau = lambda text: False
    tt.co_tu_loai_may = lambda text: False
    nf.fill_multi_line = fake_fill
    dw.lookup_catalog_element = cat_miss
    appmod._nha_may_co_quyen = lambda fac, plan: _coro([])

    def call(text, items, plan, locale="vi"):
        ts.khung_luot = lambda: {"doi_tuong": items}
        return run(appmod._kiem_ma_go(text, "TMS", plan, None, locale))

    def data_plan():
        return {"kind": "data", "tool": "san_luong", "args": {"group_by": ["model"]}}

    # B uses the REAL index loader and the REAL kg_index; only the
    # connection opener is intercepted and counted, so the check is
    # neutral about where the switch is enforced (app gate, loader or
    # kg_index itself): with the switch off, no connection may be
    # attempted at all, exactly like every other warehouse reader.
    import contextlib

    conn_attempts = []
    real_ket_noi = dw._ket_noi

    @contextlib.asynccontextmanager
    async def counting_ket_noi():
        conn_attempts.append(1)
        raise dw.DwUnavailable("review probe: connection attempt intercepted")
        yield None

    try:
        nf.load_indexes = saved["indexes"]
        dw._ket_noi = counting_ket_noi
        os.environ["DW_READ_ENABLED"] = "true"
        os.environ["HIEU_CAU_KHUNG"] = "bat"
        del conn_attempts[:]
        r = call("san luong FC01 hom nay", [{"nguyen_van": "FC01", "loai": "line"}], data_plan())
        check("B0 control: warehouse ON, bat -> connection attempted, warehouse failure falls back (empty)",
              len(conn_attempts) >= 1 and r == {}, "conn=%s r=%s" % (len(conn_attempts), r))
        os.environ["DW_READ_ENABLED"] = "false"
        del conn_attempts[:]
        r = call("san luong FC01 hom nay", [{"nguyen_van": "FC01", "loai": "line"}], data_plan())
        check("B1 warehouse OFF, bat -> no connection attempted, old path answers (empty)",
              conn_attempts == [] and r == {}, "conn=%s r=%s" % (len(conn_attempts), r))
        os.environ["HIEU_CAU_KHUNG"] = "bong"
        del conn_attempts[:]
        r = call("san luong FC01 hom nay", [{"nguyen_van": "FC01", "loai": "line"}], data_plan())
        check("B2 warehouse OFF, bong -> no connection attempted", conn_attempts == [], "conn=%s r=%s" % (len(conn_attempts), r))
        os.environ["DW_READ_ENABLED"] = "true"
        os.environ["HIEU_CAU_KHUNG"] = "bat"
        dw._ket_noi = real_ket_noi
        nf.load_indexes = fake_indexes
        ts.tool_by_name = lambda name: {"group_by": ["line", "model"]}

        def mo_ho(name, text, items, codes, locale="vi"):
            r = call(text, items, data_plan(), locale=locale)
            cau = (r.get("hoi") or (None, ""))[1]
            check(name, (r.get("hoi") or (None,))[0] == "ma_go_mo_ho" and "ma_go" not in r
                  and all(c in cau for c in codes), str(r))

        mo_ho("C1 two processes (vi) -> ambiguous question naming both",
              "san luong Process A va Process B hom nay",
              [{"nguyen_van": "Process A", "loai": "cong_doan"}, {"nguyen_van": "Process B", "loai": "cong_doan"}], ["PR-A", "PR-B"])
        mo_ho("C2 two models (vi) -> ambiguous question naming both",
              "san luong Model One va Model Two hom nay",
              [{"nguyen_van": "Model One", "loai": "model"}, {"nguyen_van": "Model Two", "loai": "model"}], ["MD-1", "MD-2"])
        mo_ho("C3 two materials (vi) -> ambiguous question naming both",
              "ton kho Material One va Material Two",
              [{"nguyen_van": "Material One", "loai": "vat_tu"}, {"nguyen_van": "Material Two", "loai": "vat_tu"}], ["MT-1", "MT-2"])
        mo_ho("C4 two partners (vi) -> ambiguous question naming both",
              "nhap kho Partner One va Partner Two hom nay",
              [{"nguyen_van": "Partner One", "loai": "ncc"}, {"nguyen_van": "Partner Two", "loai": "ncc"}], ["PT-1", "PT-2"])
        mo_ho("C5 two processes (en) -> ambiguous question naming both",
              "output of Process A and Process B today",
              [{"nguyen_van": "Process A", "loai": "cong_doan"}, {"nguyen_van": "Process B", "loai": "cong_doan"}], ["PR-A", "PR-B"], locale="en")
        mo_ho("C6 two models (ko) -> ambiguous question naming both",
              "Model One Model Two \uc0dd\uc0b0\ub7c9",
              [{"nguyen_van": "Model One", "loai": "model"}, {"nguyen_van": "Model Two", "loai": "model"}], ["MD-1", "MD-2"], locale="ko")

        ts.tool_by_name = saved["tool"]
        plan = {"kind": "data", "tool": "dung_may", "args": {"group_by": ["equipment"]}}
        r = call("thoi gian dung may AL-01 va AL-02 hom nay",
                 [{"nguyen_van": "AL-01", "loai": "may"}, {"nguyen_van": "AL-02", "loai": "may"}], dict(plan))
        check("D1 two machines via dung_may -> no multi-line result, both machine filters kept",
              "nhieu_line" not in r and r.get("ma_go") == {"AL-01": "equipmentCode", "AL-02": "equipmentCode"}, str(r))
        r = call("thoi gian dung may cac may air leak hom nay",
                 [{"nguyen_van": "air leak", "loai": "nhom_may"}], dict(plan))
        check("D2 machine group via dung_may -> no multi-line result carrying machine codes",
              "nhieu_line" not in r, str(r))
        r = call("thoi gian dung line FC01 va FC02 hom nay",
                 [{"nguyen_van": "FC01", "loai": "line"}, {"nguyen_van": "FC02", "loai": "line"}], dict(plan))
        check("D3 control: two lines via dung_may -> multi-line result with both lines",
              (r.get("nhieu_line") or {}).get("lines") == ["FC01", "FC02"], str(r))
        ts.tool_by_name = lambda name: {"group_by": ["line", "model"]}
        r = call("san luong FC01 Process A hom nay",
                 [{"nguyen_van": "FC01", "loai": "line"}, {"nguyen_van": "Process A", "loai": "cong_doan"}], data_plan())
        check("E1 mixed line + process -> both filters, different keys",
              r.get("ma_go") == {"FC01": "lineCode", "PR-A": "processCode"}, str(r))
        r = call("san luong Air Leak Tester hom nay", [{"nguyen_van": "Air Leak Tester", "loai": "loai_may"}], data_plan())
        check("E2 single machine class -> its own equipment code", r.get("ma_go") == {"ALT": "equipmentCode"}, str(r))
        r = call("san luong Station A1 hom nay", [{"nguyen_van": "Station A1", "loai": "tram"}], data_plan())
        check("E3 single work station (no filter key) -> old path (empty here)", r == {}, str(r))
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
        dw.kg_index = saved["kg"]
        dw._ket_noi = real_ket_noi
        os.environ["DW_READ_ENABLED"] = "true"
        os.environ.pop("HIEU_CAU_KHUNG", None)


def v3_probes():
    """MUSE-R-43-G3-V3 cross-review probes (reviewer M2, round 3 of G3).

    The 21 cases above are kept unchanged. These 7 cases cover only
    classes the round-2 suite does not list, with expectations written
    from design 4.3 section 8 and the round-3 rulings, never from the
    code under test: three lines in one multi-line result; two
    processes in ko, two materials in en and two partners in ko asking
    again naming both codes; a tool with no line dimension keeps both
    line filters in ma_go without a multi-line result (section 8 only
    promises nhieu_line for tools with a line dimension); and the
    warehouse switch off in bat mode with two lines attempts no
    connection and falls back to the old path.
    """
    try:
        from app import app as appmod
        from app.adapters import dw_reader as dw
        from app.planner import node_filters as nf
        from app.planner import tool_selector as ts
        from app.planner import thuc_the as tt
        from app.planner import node_resolver as nr
    except Exception as exc:  # noqa: BLE001
        check("V3 wiring: app modules importable", False, "%s: %s" % (type(exc).__name__, exc))
        return

    def node(t, i, c, n):
        return {"node_type": t, "node_id": i, "code": c, "name": n, "aliases": []}

    idx = {"factory": "FAC01", "version": "v1", "nodes": [
        node("line", 1, "FC01", "Alpha Line"), node("line", 2, "FC02", "Beta Line"),
        node("line", 3, "FC03", "Gamma Line"), node("process", 110, "PR-A", "Process A"),
        node("process", 111, "PR-B", "Process B"), node("model", 210, "MD-1", "Model One"),
        node("model", 211, "MD-2", "Model Two"), node("material", 310, "MT-1", "Material One"),
        node("material", 311, "MT-2", "Material Two"), node("partner", 410, "PT-1", "Partner One"),
        node("partner", 411, "PT-2", "Partner Two")], "edges": []}
    saved = {"frame": ts.khung_luot, "indexes": nf.load_indexes, "tool": ts.tool_by_name,
             "fill": nf.fill_multi_line, "may": tt.nap_danh_muc_may, "code": tt.ma_go_trong_cau,
             "tu": tt.co_tu_loai_may, "quyen": appmod._nha_may_co_quyen, "lookup": dw.lookup_catalog_element}

    async def fake_indexes(factory, extras=()):
        return {factory: idx}

    async def fake_fill(result, factory):
        out = dict(result)
        out["pk"] = {}
        out["danh_muc"] = ["FC01", "FC02", "FC03"]
        return out

    async def cat_miss(factory, code, adapter=None, timeout_s=30):
        return {"found": False, "available": True, "source": "mes_api", "code": code, "name": None, "reason": ""}

    tt.nap_danh_muc_may = lambda factory: _coro([])
    tt.ma_go_trong_cau = lambda text: False
    tt.co_tu_loai_may = lambda text: False
    nf.fill_multi_line = fake_fill
    dw.lookup_catalog_element = cat_miss
    appmod._nha_may_co_quyen = lambda fac, plan: _coro([])
    os.environ["HIEU_CAU_KHUNG"] = "bat"
    os.environ["DW_READ_ENABLED"] = "true"

    def call(text, items, plan, locale="vi"):
        ts.khung_luot = lambda: {"doi_tuong": items}
        return run(appmod._kiem_ma_go(text, "TMS", plan, None, locale))

    def data_plan():
        return {"kind": "data", "tool": "san_luong", "args": {"group_by": ["model"]}}

    try:
        nf.load_indexes = fake_indexes
        ts.tool_by_name = lambda name: {"group_by": ["line", "model"]}
        resolved = nr.resolve([{"loai": "line", "nguyen_van": "FC01"}, {"loai": "line", "nguyen_van": "FC02"}, {"loai": "line", "nguyen_van": "FC03"}], {"FAC01": idx}, "FAC01", nf.load_b())
        cfg = {"filter_keys": nf.load_filter_keys(), "b": nf.load_b(), "doi_tuong_loai": nf.load_frame_mapping(), "locale": "vi", "factory_name": "TMS", "group_by": ["line", "model"], "multi_line_filter_key": "lineCode"}
        out = nf.to_filters(resolved, cfg)
        check("V3 three lines -> one multi-line list of three", (out.get("nhieu_line") or {}).get("lines") == ["FC01", "FC02", "FC03"], str(out))

        def ask_again(name, text, items, codes, locale):
            r = call(text, items, data_plan(), locale=locale)
            cau = (r.get("hoi") or (None, ""))[1]
            check(name, (r.get("hoi") or (None,))[0] == "ma_go_mo_ho" and "ma_go" not in r and all(c in cau for c in codes), str(r))

        ask_again("V3 two processes (ko) -> ambiguous question naming both", "Process A \uc640 Process B \uc0dd\uc0b0\ub7c9", [{"nguyen_van": "Process A", "loai": "cong_doan"}, {"nguyen_van": "Process B", "loai": "cong_doan"}], ["PR-A", "PR-B"], "ko")
        ask_again("V3 two materials (en) -> ambiguous question naming both", "inventory of Material One and Material Two", [{"nguyen_van": "Material One", "loai": "vat_tu"}, {"nguyen_van": "Material Two", "loai": "vat_tu"}], ["MT-1", "MT-2"], "en")
        ask_again("V3 two partners (ko) -> ambiguous question naming both", "Partner One \uc640 Partner Two \uc785\uace0", [{"nguyen_van": "Partner One", "loai": "ncc"}, {"nguyen_van": "Partner Two", "loai": "ncc"}], ["PT-1", "PT-2"], "ko")
        r = call("san luong FC01 va FC02 va FC03 hom nay", [{"nguyen_van": "FC01", "loai": "line"}, {"nguyen_van": "FC02", "loai": "line"}, {"nguyen_van": "FC03", "loai": "line"}], data_plan())
        check("V3 three lines via _kiem_ma_go -> multi-line list of three", (r.get("nhieu_line") or {}).get("lines") == ["FC01", "FC02", "FC03"], str(r))
        ts.tool_by_name = lambda name: {"group_by": []}
        r = call("lich san xuat FC01 va FC02 hom nay", [{"nguyen_van": "FC01", "loai": "line"}, {"nguyen_van": "FC02", "loai": "line"}], {"kind": "data", "tool": "lich_san_xuat", "args": {}})
        check("V3 tool with no line dimension, two lines -> no multi-line, both line filters kept", "nhieu_line" not in r and r.get("ma_go") == {"FC01": "lineCode", "FC02": "lineCode"}, str(r))
        import contextlib
        nf.load_indexes = saved["indexes"]
        conn_attempts = []
        real_ket_noi = dw._ket_noi

        @contextlib.asynccontextmanager
        async def counting_ket_noi():
            conn_attempts.append(1)
            raise dw.DwUnavailable("review probe: connection attempt intercepted")
            yield None

        dw._ket_noi = counting_ket_noi
        os.environ["DW_READ_ENABLED"] = "false"
        ts.tool_by_name = lambda name: {"group_by": ["line", "model"]}
        r = call("san luong FC01 va FC02 hom nay", [{"nguyen_van": "FC01", "loai": "line"}, {"nguyen_van": "FC02", "loai": "line"}], data_plan())
        check("V3 warehouse OFF, bat, two lines -> no connection attempted, old path answers (empty)", conn_attempts == [] and r == {}, "conn=%s r=%s" % (len(conn_attempts), r))
        dw._ket_noi = real_ket_noi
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
        os.environ["DW_READ_ENABLED"] = "true"
        os.environ.pop("HIEU_CAU_KHUNG", None)



def main():
    pure_cases()
    kiem_cases()
    v3_probes()
    print("DAT - 0 loi / %d ca" % total if fails == 0 else "HONG - %d loi / %d ca" % (fails, total))
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

