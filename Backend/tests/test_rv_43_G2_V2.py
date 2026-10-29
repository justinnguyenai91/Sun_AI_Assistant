# -*- coding: utf-8 -*-
"""Cross-review round 3 for MUSE-43-G2-V2 (design 4.3 section 7).
No database, no MES, no network. Fake warehouse filters nodes by the
node_type list and edges by rel, as the SQL WHERE clauses do.
Probes are the same layer as the fixed errors (cache, aliases, edges)
but use cases the article did not list, with real catalogue codes
from Backend/app/config/ten_goi.yaml: BA00/BASE, MO01/MOTOR,
TMS-030-0001/CAS01-110, and process code 1457 with several names.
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
fails = 0
n = 0
def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)
NODES = [
    {"node_type": "line", "node_id": 1, "code": "BA00", "name": "BASE", "state": "RUNNING"},
    {"node_type": "line", "node_id": 2, "code": "MO01", "name": "MOTOR", "state": "RUNNING"},
    {"node_type": "equipment_group", "node_id": 20, "code": "GRP-1", "name": "Group 1", "state": "RUNNING"},
    {"node_type": "equipment_class", "node_id": 21, "code": "CLS-1", "name": "Class 1", "state": "RUNNING"},
    {"node_type": "equipment", "node_id": 10, "code": "TMS-030-0001", "name": "CAS01-110 (Air leak test 2)", "state": "RUNNING"},
    {"node_type": "material_group", "node_id": 30, "code": "MAT-GRP", "name": "Material group", "state": "RUNNING"},
    {"node_type": "material", "node_id": 31, "code": "MAT-1", "name": "Material 1", "state": "RUNNING"},
    {"node_type": "process", "node_id": 40, "code": "1457", "name": "D016057", "state": "RUNNING"},
]
EDGES = [
    {"src_type": "line", "src_id": 1, "rel": "chua", "dst_type": "equipment", "dst_id": 10},
    {"src_type": "equipment_group", "src_id": 20, "rel": "phan_loai", "dst_type": "equipment_class", "dst_id": 21},
    {"src_type": "equipment_class", "src_id": 21, "rel": "phan_loai", "dst_type": "equipment", "dst_id": 10},
    {"src_type": "material_group", "src_id": 30, "rel": "phan_loai", "dst_type": "material", "dst_id": 31},
]
ALIAS_YAML = """ten_goi:
- nha_may: FAC01
  loai: line
  ten_goi: BASE
  ma: BA00
  ten_danh_muc: BASE
- nha_may: FAC01
  loai: line
  ten_goi: MOTOR
  ma: MO01
  ten_danh_muc: MOTOR
- nha_may: FAC01
  loai: máy
  ten_goi: CAS01-110
  ma: TMS-030-0001
  ten_danh_muc: CAS01-110 (Air leak test 2)
- nha_may: FAC01
  loai: công đoạn
  ten_goi: công đoạn rotor balance
  ma: '1457'
  ten_danh_muc: D016057
- nha_may: FAC01
  loai: công đoạn
  ten_goi: công đoạn balance 126a
  ma: '1457'
  ten_danh_muc: D016057
- nha_may: FAC01
  loai: công đoạn
  ten_goi: công đoạn 1457
  ma: '1457'
  ten_danh_muc: D016057
- nha_may: FAC01
  loai: công đoạn
  ten_goi: công đoạn 1457
  ma: '1457'
  ten_danh_muc: D016057
- nha_may: DJVN1
  loai: line
  ten_goi: Other Line
  ma: BA00
  ten_danh_muc: BASE
- nha_may: FAC01
  loai: line
  ten_goi: Phantom
  ma: NOT-IN-INDEX
  ten_danh_muc: Phantom
"""
class FakeWarehouse:
    def __init__(self):
        self.reset()
    def reset(self):
        self.nodes = [dict(r) for r in NODES]
        self.edges = [dict(r) for r in EDGES]
        self.version = "raw_tms_20260918"
        self.calls = 0
    async def connect(self, dsn, **kw):
        return FakeConn(self)
class FakeConn:
    def __init__(self, warehouse):
        self.warehouse = warehouse
    async def fetch(self, sql, *args):
        w = self.warehouse
        if sql == dw_reader.SQL_KG_NODES:
            w.calls += 1
            wanted = set(args[1]) if len(args) > 1 else set()
            return [dict(r) for r in w.nodes if r["node_type"] in wanted]
        if sql == dw_reader.SQL_KG_EDGES:
            return [dict(r) for r in w.edges if r["rel"] == args[1]]
        if sql == dw_reader.SQL_SNAPSHOT:
            return [(w.version,)]
        raise ValueError("unexpected SQL")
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
        WAREHOUSE.reset()
        dw_reader._kg_index_cache.clear()
        dw_reader._sem = None
        run(dw_reader.kg_index("FAC01", ["line", "equipment"], alias_path=tmp.name))
        narrow = run(dw_reader.kg_index("FAC01", ["line"], alias_path=tmp.name))
        check("wider-then-narrower cache does not leak equipment nodes", not any(r["code"] == "TMS-030-0001" for r in narrow["nodes"]) and WAREHOUSE.calls == 2)
        WAREHOUSE.reset()
        dw_reader._kg_index_cache.clear()
        dw_reader._sem = None
        run(dw_reader.kg_index("FAC01", ["equipment", "line"], alias_path=tmp.name))
        run(dw_reader.kg_index("FAC01", ["line", "equipment", "line"], alias_path=tmp.name))
        check("node_types order and duplicates share one cache entry", WAREHOUSE.calls == 1)
        WAREHOUSE.reset()
        dw_reader._kg_index_cache.clear()
        dw_reader._sem = None
        a = run(dw_reader.kg_index("TMS", ["line"], alias_path=tmp.name))
        run(dw_reader.kg_index("FAC01", ["line"], alias_path=tmp.name))
        check("factory code form TMS and FAC01 share one cache entry", a["factory"] == "FAC01" and WAREHOUSE.calls == 1)
        WAREHOUSE.reset()
        dw_reader._kg_index_cache.clear()
        dw_reader._sem = None
        all_types = ["line", "equipment", "equipment_group", "equipment_class", "material_group", "material", "process"]
        index = run(dw_reader.kg_index("FAC01", all_types, alias_path=tmp.name))
        by_code = {r["code"]: r for r in index["nodes"]}
        check("aliases for real code 1457 are deduplicated in order", by_code["1457"].get("aliases", []) == ["công đoạn rotor balance", "công đoạn balance 126a", "công đoạn 1457"])
        check("other-factory alias for the same code does not leak", by_code["BA00"].get("aliases", []) == ["BASE"])
        check("phantom alias creates no node", "NOT-IN-INDEX" not in by_code)
        check("every node has exactly the contract keys", all(set(r) == {"node_type", "node_id", "code", "name", "state", "aliases"} for r in index["nodes"]) and "aliases" not in index)
        WAREHOUSE.reset()
        dw_reader._kg_index_cache.clear()
        dw_reader._sem = None
        edges_only = run(dw_reader.kg_index("FAC01", ["line"], alias_path=tmp.name))
        edge_set = {(e["src_type"], e["rel"], e["dst_type"]) for e in edges_only["edges"]}
        check("edges cover every rel even when node_types is only line", ("material_group", "phan_loai", "material") in edge_set and ("equipment_group", "phan_loai", "equipment_class") in edge_set)
        WAREHOUSE.reset()
        dw_reader._kg_index_cache.clear()
        dw_reader._sem = None
        run(dw_reader.kg_index("FAC01", ["line"], alias_path=tmp.name))
        WAREHOUSE.version = "raw_tms_20260919"
        WAREHOUSE.nodes.append({"node_type": "equipment", "node_id": 11, "code": "EQ-2", "name": "Air Leak 2", "state": "RUNNING"})
        wider = run(dw_reader.kg_index("FAC01", ["line", "equipment"], alias_path=tmp.name))
        check("version change plus wider request reloads and finds the new node", wider["version"] == "raw_tms_20260919" and any(r["code"] == "EQ-2" for r in wider["nodes"]) and any(r["code"] == "TMS-030-0001" for r in wider["nodes"]))
        try:
            run(dw_reader.kg_index("FAC01", [], alias_path=tmp.name))
            check("empty explicit node_types raises DwUnavailable", False)
        except dw_reader.DwUnavailable:
            check("empty explicit node_types raises DwUnavailable", True)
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
if __name__ == "__main__":
    main()
