# -*- coding: utf-8 -*-
"""Design 4.3 (MUSE-43-G2): KG index reader with a fake warehouse connection.

No database, no MES, no network. The fake connection answers the three fixed
SQL statements only; any other SQL raises, so building a query by string
concatenation fails instead of silently passing.
"""
import asyncio
import io
import os
import sys
import tempfile

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
# These suites test kg_index on a fake warehouse; since G3 round 3 kg_index refuses to read
# when the warehouse switch is off, so the suite turns it on itself (S2 29/10).
os.environ["DW_READ_ENABLED"] = "true"
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import dw_reader  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


NODES_V1 = [
    {"node_type": "line", "node_id": 1, "code": "LINE-A", "name": "Line A", "state": "RUNNING"},
    {"node_type": "equipment", "node_id": 10, "code": "EQ-1", "name": "Air Leak 1", "state": "RUNNING"},
    {"node_type": "zone", "node_id": 2, "code": "ZONE-1", "name": "Zone 1", "state": "RUNNING"},
    {"node_type": "bin", "node_id": 3, "code": "BIN-1", "name": "Bin 1", "state": "RUNNING"},
    {"node_type": "equipment_group", "node_id": 20, "code": "GRP-1", "name": "Group 1", "state": "RUNNING"},
]
EDGES_V1 = [
    {"src_type": "stock", "src_id": 1, "rel": "chua", "dst_type": "zone", "dst_id": 2},
    {"src_type": "zone", "src_id": 2, "rel": "chua", "dst_type": "bin", "dst_id": 3},
    {"src_type": "equipment_group", "src_id": 20, "rel": "phan_loai", "dst_type": "equipment", "dst_id": 10},
]
ALIAS_YAML = """ten_goi:
- nha_may: FAC01
  loai: line
  ten_goi: Line A
  ma: LINE-A
  ten_danh_muc: Line A
- nha_may: FAC01
  loai: line
  ten_goi: Air Leak 1
  ma: EQ-1
  ten_danh_muc: Air Leak 1
- nha_may: DJVN1
  loai: line
  ten_goi: Other Line
  ma: OTHER-1
  ten_danh_muc: Other Line
"""


class FakeWarehouse:
    def __init__(self):
        self.reset()

    def reset(self):
        self.nodes = [dict(r) for r in NODES_V1]
        self.edges = [dict(r) for r in EDGES_V1]
        self.version = "raw_tms_20260918"
        self.fetch_exc = None
        self.calls = {"nodes": 0, "edges": 0, "snapshot": 0}
        self.last_node_types = None

    async def connect(self, dsn, **kw):
        return FakeConn(self)


class FakeConn:
    def __init__(self, warehouse):
        self.warehouse = warehouse

    async def fetch(self, sql, *args):
        w = self.warehouse
        if w.fetch_exc is not None:
            raise w.fetch_exc
        if sql == dw_reader.SQL_KG_NODES:
            w.calls["nodes"] += 1
            w.last_node_types = list(args[1]) if len(args) > 1 else None
            if args[0] != "FAC01":
                raise ValueError("nodes factory must be a parameter, got %r" % (args,))
            return [dict(r) for r in w.nodes]
        if sql == dw_reader.SQL_KG_EDGES:
            w.calls["edges"] += 1
            if args[0] != "FAC01":
                raise ValueError("edges factory must be a parameter, got %r" % (args,))
            return [dict(r) for r in w.edges if r["rel"] == args[1]]
        if sql == dw_reader.SQL_SNAPSHOT:
            w.calls["snapshot"] += 1
            return [(w.version,)]
        raise ValueError("unexpected SQL (not a fixed statement): %r" % (sql,))

    async def close(self):
        return None

    def terminate(self):
        return None


WAREHOUSE = FakeWarehouse()
REAL_CONNECT = dw_reader.asyncpg.connect


def run(coro):
    return asyncio.run(coro)


def main():
    saved = {k: os.environ.get(k) for k in ("DW_READ_DSN", "DW_READ_TIMEOUT_S")}
    os.environ["DW_READ_DSN"] = "postgresql://sun_reader@sun_dw:5432/sun_core"
    os.environ["DW_READ_TIMEOUT_S"] = "3"
    dw_reader.asyncpg.connect = WAREHOUSE.connect
    tmp = tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8")
    tmp.write(ALIAS_YAML)
    tmp.close()
    try:
        shape_cases(tmp.name)
        cache_cases(tmp.name)
        wider_cache_cases(tmp.name)
        error_cases(tmp.name)
        catalog_cases()
    finally:
        dw_reader.asyncpg.connect = REAL_CONNECT
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        os.unlink(tmp.name)
    print("%d/%d cases correct" % (n - fails, n))
    print("Passed: %d/%d" % (n - fails, n))
    sys.exit(1 if fails else 0)


def shape_cases(alias_path):
    WAREHOUSE.reset()
    dw_reader._kg_index_cache.clear()
    dw_reader._sem = None
    index = run(dw_reader.kg_index("TMS", ["line", "equipment", "zone", "bin"], alias_path=alias_path))
    check("index factory is the warehouse code", index["factory"] == "FAC01")
    check("index version is the schema comment", index["version"] == "raw_tms_20260918")
    check("index node keys are exactly the contract", all(set(r) == {"node_type", "node_id", "code", "name", "state", "aliases"} for r in index["nodes"]))
    check("index contains the fake line and equipment nodes", {(r["node_type"], r["code"]) for r in index["nodes"]} >= {("line", "LINE-A"), ("equipment", "EQ-1")})
    check("index edge keys are exactly the contract", all(set(r) == {"src_type", "src_id", "rel", "dst_type", "dst_id"} for r in index["edges"]))
    check("index edges cover every rel declared in B", {r["rel"] for r in index["edges"]} == {"chua", "phan_loai"} and len(index["edges"]) == 3)
    check("index phan_loai edge is present with its rel", ("equipment_group", "phan_loai", "equipment") in {(r["src_type"], r["rel"], r["dst_type"]) for r in index["edges"]})
    check("index has no separate top-level aliases list", "aliases" not in index)
    by_code = {r["code"]: r for r in index["nodes"]}
    check("index aliases live inside their node", by_code["LINE-A"]["aliases"] == ["Line A"] and by_code["EQ-1"]["aliases"] == ["Air Leak 1"])
    check("index SQL statements are registered", dw_reader.SQL_KG_NODES in dw_reader.ALL_SQL and dw_reader.SQL_KG_EDGES in dw_reader.ALL_SQL)
    check("index SQL carries no factory or code literal", "FAC01" not in dw_reader.SQL_KG_NODES and "LINE-A" not in dw_reader.SQL_KG_NODES and "$1" in dw_reader.SQL_KG_NODES and "$2" in dw_reader.SQL_KG_NODES)
    dw_reader._kg_index_cache.clear()
    index_b = run(dw_reader.kg_index("FAC01", None, alias_path=alias_path))
    check("node types without an explicit list come from B", "equipment" in (WAREHOUSE.last_node_types or []) and "line" in (WAREHOUSE.last_node_types or []) and "equipment_class" in (WAREHOUSE.last_node_types or []))
    check("B-derived index still has the same nodes", {(r["node_type"], r["code"]) for r in index_b["nodes"]} >= {("line", "LINE-A"), ("equipment", "EQ-1")})


def cache_cases(alias_path):
    WAREHOUSE.reset()
    dw_reader._kg_index_cache.clear()
    dw_reader._sem = None
    run(dw_reader.kg_index("FAC01", ["line", "equipment", "zone", "bin"], alias_path=alias_path))
    check("same version does not reload nodes", WAREHOUSE.calls["nodes"] == 1)
    run(dw_reader.kg_index("FAC01", ["line", "equipment", "zone", "bin"], alias_path=alias_path))
    check("second call at the same version still does not reload nodes", WAREHOUSE.calls["nodes"] == 1)
    WAREHOUSE.version = "raw_tms_20260919"
    WAREHOUSE.nodes.append({"node_type": "equipment", "node_id": 11, "code": "EQ-2", "name": "Air Leak 2", "state": "RUNNING"})
    index = run(dw_reader.kg_index("FAC01", ["line", "equipment", "zone", "bin"], alias_path=alias_path))
    check("changed version reloads nodes", WAREHOUSE.calls["nodes"] == 2)
    check("reloaded index has the new node and the new version", index["version"] == "raw_tms_20260919" and any(r["code"] == "EQ-2" for r in index["nodes"]))
    WAREHOUSE.version = ""
    run(dw_reader.kg_index("FAC01", ["line", "equipment", "zone", "bin"], alias_path=alias_path))
    calls_before = WAREHOUSE.calls["nodes"]
    run(dw_reader.kg_index("FAC01", ["line", "equipment", "zone", "bin"], alias_path=alias_path))
    check("empty version is never cached", WAREHOUSE.calls["nodes"] == calls_before + 1)


def wider_cache_cases(alias_path):
    WAREHOUSE.reset()
    dw_reader._kg_index_cache.clear()
    dw_reader._sem = None
    run(dw_reader.kg_index("FAC01", ["line"], alias_path=alias_path))
    check("narrow request loads nodes once", WAREHOUSE.calls["nodes"] == 1)
    index = run(dw_reader.kg_index("FAC01", ["line", "equipment"], alias_path=alias_path))
    check("wider node_types request is not served from the narrow cache", WAREHOUSE.calls["nodes"] == 2)
    check("wider index contains the equipment node", any(r["code"] == "EQ-1" for r in index["nodes"]))


def error_cases(alias_path):
    WAREHOUSE.reset()
    dw_reader._kg_index_cache.clear()
    dw_reader._sem = None
    try:
        run(dw_reader.kg_index("XXX", ["line"], alias_path=alias_path))
        check("unknown factory raises DwUnavailable", False)
    except dw_reader.DwUnavailable:
        check("unknown factory raises DwUnavailable", True)
    WAREHOUSE.fetch_exc = RuntimeError("boom")
    try:
        run(dw_reader.kg_index("FAC01", ["line"], alias_path=alias_path))
        check("warehouse error raises DwUnavailable", False)
    except dw_reader.DwUnavailable:
        check("warehouse error raises DwUnavailable", True)
    finally:
        WAREHOUSE.fetch_exc = None


def catalog_cases():
    result = run(dw_reader.lookup_catalog_element("FAC01", "NEW-1"))
    check("no adapter means no catalogue endpoint", result["available"] is False and result["found"] is False and result["reason"] == "no_catalog_endpoint")
    check("law-6 sentence in Vietnamese", "chưa có trong danh mục tới tối qua" in ktl.cau("kg_not_in_catalog", "vi"))
    check("law-6 sentence in English", "last night" in ktl.cau("kg_not_in_catalog", "en"))
    check("law-6 sentence in Korean is present and distinct", ktl.cau("kg_not_in_catalog", "ko") and ktl.cau("kg_not_in_catalog", "ko") != ktl.cau("kg_not_in_catalog", "en"))

    class FakeAdapter:
        async def lookup_code(self, factory, code):
            return {"code": code, "name": "New One"} if code == "NEW-1" else None

    found = run(dw_reader.lookup_catalog_element("FAC01", "NEW-1", FakeAdapter()))
    check("adapter hit returns source mes_api", found["found"] is True and found["source"] == "mes_api" and found["name"] == "New One")
    missing = run(dw_reader.lookup_catalog_element("FAC01", "ABSENT-9", FakeAdapter()))
    check("adapter miss is available but not found", missing["found"] is False and missing["available"] is True)

    class BrokenAdapter:
        async def lookup_code(self, factory, code):
            raise RuntimeError("mes down")

    broken = run(dw_reader.lookup_catalog_element("FAC01", "NEW-1", BrokenAdapter()))
    check("adapter error is unavailable, not not-found", broken["available"] is False and broken["found"] is False)


if __name__ == "__main__":
    main()

