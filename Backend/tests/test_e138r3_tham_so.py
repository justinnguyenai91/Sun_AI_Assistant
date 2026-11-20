"""E138-R3: danh_muc / dem_serial parameters from the LLM frame.

Hand-written fake KG (two factories sharing one line code, a repeated
line code inside one factory, dead nodes). Expectations come from the
brief, not from the product: in framed mode the services match ONLY
the object phrases the LLM extracted (khung.doi_tuong) and the
list / parent contract args; the question text is never matched, so
(a) a nameless listing question lists lines with their stations,
live nodes only, one entry per code; (b) an object phrase that is a
station answers with its line, narrowed by parent when both are
given; (c) ordinary words / codes / typed names sitting in the
question text with an empty object phrase change nothing; (d) the
dem_serial machine comes from the phrase, other words of the
question do not change it.
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app.adapters import danh_muc_service as dms  # noqa: E402
from app.adapters import dem_serial_service as dss  # noqa: E402
from app.adapters import dw_reader  # noqa: E402
from app.planner import hieu_cau, tool_selector as ts  # noqa: E402

fails = 0
n = 0


def check(ten, cond, info=""):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", ten, info)


def run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def _node(ntype, code, name, nid, state="RUNNING"):
    return {"node_type": ntype, "node_id": nid, "code": code, "name": name,
            "state": state, "aliases": []}


def _edge(parent, child):
    return {"rel": "chua", "src_type": parent["node_type"], "src_id": parent["node_id"],
            "dst_type": child["node_type"], "dst_id": child["node_id"]}


_LA = _node("line", "FC01", "Line One", "FC01-A")
_LB = _node("line", "FC01", "Line One", "FC01-B")
_L2 = _node("line", "LA02", "Line Two", "LA02")
_LD = _node("line", "LD99", "Line Dead", "LD99", state="DELETED")
_S1 = _node("work_station", "STF1", "Final", "STF1")
_S2 = _node("work_station", "STP2", "Pack", "STP2")
_S3 = _node("work_station", "STF2", "Final", "STF2")
_S4 = _node("work_station", "STO1", "Old", "STO1", state="DELETED")
_SD = _node("work_station", "STD1", "Dead Station", "STD1")
_M1 = _node("equipment_id", "EQA1", "May Alpha", "EQA1")
_M2 = _node("equipment_id", "EQB2", "May Beta", "EQB2")
_INDEX_A = {"factory": "FAKEA", "version": 1,
            "nodes": [_LA, _LB, _L2, _LD, _S1, _S2, _S3, _S4, _SD, _M1, _M2],
            "edges": [_edge(_LA, _S1), _edge(_LA, _S4), _edge(_L2, _S2), _edge(_L2, _S3),
                      _edge(_LD, _SD), _edge(_S1, _M1), _edge(_S2, _M2)]}
_LX = _node("line", "FC01", "Line Mot", "FC01-X")
_SX = _node("work_station", "STB1", "Final", "STB1")
_INDEX_B = {"factory": "FAKEB", "version": 1, "nodes": [_LX, _SX], "edges": [_edge(_LX, _SX)]}


async def _loader(factory):
    return _INDEX_B if str(factory).upper() == "FAKEB" else _INDEX_A


def _dm(text, args=None, objs=None, factory="FAKEA"):
    plan = {"filters": {"factoryCode": factory}, "args": args or {}, "text": text,
            "locale": "vi", "khung": {"doi_tuong": objs or []}}
    return run(dms.chay(plan, index_loader=_loader))


# (a) no object phrase + list=line: lines with their stations, live only, deduped
_r = _dm("liet ke cac line, tram Final co nhung tram nao", args={"list": "line"})
_line_rows = [x for x in _r["rows"] if x.get("kind") == "line"]
check("a: line rows deduped", sorted(x["code"] for x in _line_rows) == ["FC01", "LA02"], _line_rows)
check("a: lines carry their stations", "STF1" in _r["chat_text"] and "STP2" in _r["chat_text"], _r["chat_text"])
check("a: dead nodes absent", all(x not in _r["chat_text"] for x in ("LD99", "STO1", "STD1")), _r["chat_text"])
check("a: result is the factory listing", _r["result"].get("kind") == "factory_lines", _r["result"])

# (b) object phrase = a station -> its line; parent narrows same-name stations
_r = _dm("tram Final thuoc line nao", objs=[{"nguyen_van": "Final", "loai": "tram"}])
check("b: same-name stations grouped", sorted(x["code"] for x in _r["rows"]) == ["STF1", "STF2"], _r["rows"])
_r = _dm("tram Final thuoc line nao", args={"parent": "LA02"},
         objs=[{"nguyen_van": "Final", "loai": "tram"}])
check("b: parent narrows to its station", [x["code"] for x in _r["rows"]] == ["STF2"]
      and _r["rows"][0].get("line_code") == "LA02", _r["rows"])

# (c) words / codes / typed names in the TEXT with an empty object phrase match nothing
_r = _dm("tram Final thuoc line LA02 phai khong")
check("c: text name+code ignored -> listing", _r["result"].get("kind") == "factory_lines", _r["result"])
_r = _dm("tram Khong Ton Tai thuoc line nao")
check("c: text typed name ignored -> listing, no clarify", _r["result"].get("kind") == "factory_lines", _r["result"])

# list levels and parent-only listing
_r = _dm("liet ke tram", args={"list": "tram"})
check("list=tram: live stations", sorted(x["code"] for x in _r["rows"]) == ["STF1", "STF2", "STP2"], _r["rows"])
_r = _dm("liet ke may", args={"list": "may"})
check("list=may: machines", sorted(x["code"] for x in _r["rows"]) == ["EQA1", "EQB2"], _r["rows"])
_r = _dm("cac tram cua line nay", args={"list": "tram", "parent": "LA02"})
check("parent+list=tram: stations of the parent", sorted(x["code"] for x in _r["rows"]) == ["STF2", "STP2"], _r["rows"])

# second factory sharing the FC01 code resolves inside its own index
_r = _dm("liet ke", args={"list": "line"}, factory="FAKEB")
check("factory B: own FC01 only", [x["code"] for x in _r["rows"] if x.get("kind") == "line"] == ["FC01"]
      and "STB1" in _r["chat_text"], _r)

# (d) dem_serial: the machine comes from the phrase; other question words do not change it
_goc_kg = dw_reader.kg_index
_goc_cd = dss._cong_doan


async def _kg_gia(factory):
    return _INDEX_A


async def _cd_gia(fac_api, ma_may):
    return {"process_id": "P1", "so_may": 1}


dw_reader.kg_index = _kg_gia
dss._cong_doan = _cd_gia
try:
    _may = run(dss.giai_may("dem serial cua may Beta, nhan tien hoi may Alpha", "TMS", ["May Alpha"]))
    check("d: phrase picks Alpha despite Beta in text", _may.get("ma") == "EQA1", _may)
    _may = run(dss.giai_may("dem serial cua may Beta, nhan tien hoi may Alpha", "TMS", ["May Beta"]))
    check("d: phrase picks Beta despite Alpha in text", _may.get("ma") == "EQB2", _may)
finally:
    dw_reader.kg_index = _goc_kg
    dss._cong_doan = _goc_cd

# (e) args plumbing: hieu_cau keeps the keys, _validate passes them only to a tool declaring them
# d0616685 (KHOAN-PARENT-SPAN-SUA-V1, E138-R3 law 5, GS E501): parent is kept only when it
# is a span of the user's question, as written there; the real path always passes the
# question (tool_selector -> kiem_khung -> _args), so the check goes through kiem_yeu_cau.
_sach = hieu_cau.kiem_yeu_cau({"kind": "data", "args": {"list": "line", "parent": "LA02"}},
                              "các line thuộc LA02", None)["args"]
check("e: hieu_cau keeps list+parent", _sach.get("list") == "line" and _sach.get("parent") == "LA02", _sach)
_sach = hieu_cau.kiem_yeu_cau({"kind": "data", "args": {"list": "line", "parent": "LA02"}},
                              "liệt kê các line", None)["args"]
check("e: hieu_cau drops a parent the question never names", "parent" not in _sach, _sach)
_sach = hieu_cau._args({"list": "ca"}, set(), set())
check("e: hieu_cau drops a bad list value", "list" not in _sach, _sach)
_khung0 = {"doi_tuong": [], "chi_so": []}
_out = ts._validate({"kind": "data", "tool": "danh_muc", "missing": [],
                     "args": {"factory": "TMS", "list": "tram", "parent": "LA02"}},
                    {"factory_code": "TMS"}, _khung0, "liet ke tram cua line")
check("e: validate passes list+parent to danh_muc", bool(_out) and _out["args"].get("list") == "tram"
      and _out["args"].get("parent") == "LA02", _out)
_out = ts._validate({"kind": "data", "tool": "san_luong", "missing": [],
                     "args": {"factory": "TMS", "list": "tram", "parent": "LA02"}},
                    {"factory_code": "TMS"}, _khung0, "san luong hom nay")
check("e: validate does not pass them to san_luong", bool(_out) and "list" not in _out["args"]
      and "parent" not in _out["args"], _out)

# (f) V4 contract wording (brief E151): the listing level is written into
# chia_theo and the parent node is the doi_tuong; the old extra list /
# parent args are gone. Expectations come from the brief, not the product.
_dm_tool = next(t for t in ts.tools() if t.get("name") == "danh_muc")
_contract = str(_dm_tool.get("contract") or "").lower()
_extra = _dm_tool.get("extra") or {}
check("f: contract writes the listed level into chia_theo", "chia_theo" in _contract, _contract[-200:])
check("f: contract names the three chia_theo levels",
      all(w in _contract for w in ("line", "work_station", "equipment")), _contract[-200:])
check("f: lines+stations together map to the line level",
      "line when lines and stations are both asked" in _contract, _contract[-200:])
check("f: parent node is the doi_tuong, never a factory",
      "doi_tuong" in _contract and "never a factory" in _contract, _contract[-200:])
check("f: extra list/parent removed", "list" not in _extra and "parent" not in _extra, _extra)
check("f: group_by carries the three levels",
      list(_dm_tool.get("group_by") or []) == ["line", "work_station", "equipment"], _dm_tool.get("group_by"))
_block = ts.tool_contract_block()
_dm_line = next((ln for ln in _block.splitlines() if ln.startswith("- danh_muc:")), "")
check("f: rendered prompt line carries the chia_theo instruction", "chia_theo" in _dm_line.lower(), _dm_line[:120])

# (g) V4 ticket chain (brief E151) as superseded by E158-D-V2
# (ticket_adapter.py:779): a fake ticket's chia_theo becomes args.list
# only for danh_muc (priority line > work_station > equipment, mapped
# line->line, work_station->tram, equipment->may); a named line /
# station object becomes args.parent. Other tools keep EVERY dimension
# the ticket asks for in group_by (no filtering against the tool's own
# group_by list), so a work_station split rides along in their plan.
from app.planner import ticket_adapter as _ta  # noqa: E402
from app.planner import ticket_schema as _tsch  # noqa: E402


def _tk(tool, chia, objs=None):
    return {"loai_cau": "du_lieu", "cong_cu": tool, "nha_may": "TMS", "chia_theo": chia,
            "doi_tuong": [{"loai": l, "nguyen_van": v} for l, v in (objs or [])]}


def _a(tk):
    return _ta.to_legacy_obj(tk).get("args") or {}


_r = _a(_tk("danh_muc", ["line"]))
check("g: chia [line] -> list line, no group_by", _r.get("list") == "line" and "group_by" not in _r, _r)
_r = _a(_tk("danh_muc", ["line", "work_station"]))
check("g: chia [line, work_station] -> list line (priority)", _r.get("list") == "line", _r)
_r = _a(_tk("danh_muc", ["equipment"]))
check("g: chia [equipment] -> list may", _r.get("list") == "may", _r)
_r = _a(_tk("danh_muc", ["work_station"]))
check("g: chia [work_station] -> list tram", _r.get("list") == "tram", _r)
_r = _a(_tk("danh_muc", ["work_station"], [("line", "LX01")]))
check("g: station listing under a named line -> list tram + parent",
      _r.get("list") == "tram" and _r.get("parent") == "LX01" and "line" not in _r, _r)
_r = _a(_tk("danh_muc", ["equipment"], [("tram", "ST01")]))
check("g: machine listing under a named station -> list may + parent",
      _r.get("list") == "may" and _r.get("parent") == "ST01", _r)
_r = _a(_tk("san_luong", ["work_station", "line"]))
check("g: san_luong keeps every group_by dimension (E158-D-V2), no list/parent",
      _r.get("group_by") == ["work_station", "line"] and "list" not in _r and "parent" not in _r, _r)
_r = _a(_tk("dem_serial", ["work_station"]))
check("g: dem_serial keeps work_station in group_by (E158-D-V2)",
      _r.get("group_by") == ["work_station"] and "list" not in _r and "parent" not in _r, _r)
_r = _a(_tk("loi", ["work_station", "line"]))
check("g: loi keeps every group_by dimension (E158-D-V2)",
      _r.get("group_by") == ["work_station", "line"] and "list" not in _r, _r)
_enums = _tsch._collect_enums(_ta._tools_doc(), _ta._ontology_doc(), False)
check("g: chia_theo enum gains work_station from group_by", "work_station" in _enums["chia_theo"], _enums["chia_theo"])

# (h) E138-R3-V5: a danh_muc parent phrase drops the type name of its own
# level (labels from ontology / domain model, any language, before or
# after the name); a bare type name leaves no parent; other tools keep
# the phrase exactly as the ticket carries it.
_r = _a(_tk("danh_muc", ["work_station"], [("line", "LX01 라인")]))
check("h: Korean line label after the name is stripped", _r.get("parent") == "LX01" and _r.get("list") == "tram", _r)
_r = _a(_tk("danh_muc", ["work_station"], [("line", "line LX02")]))
check("h: English line label before the name is stripped", _r.get("parent") == "LX02", _r)
_r = _a(_tk("danh_muc", ["work_station"], [("line", "dây chuyền LX03")]))
check("h: Vietnamese line label before the name is stripped", _r.get("parent") == "LX03", _r)
_r = _a(_tk("danh_muc", ["equipment"], [("tram", "trạm ST09")]))
check("h: Vietnamese station label before the name is stripped", _r.get("parent") == "ST09" and _r.get("list") == "may", _r)
_r = _a(_tk("danh_muc", ["equipment"], [("tram", "ST09 작업장")]))
check("h: Korean station label after the name is stripped", _r.get("parent") == "ST09", _r)
_r = _a(_tk("danh_muc", ["work_station"], [("line", "LX01")]))
check("h: a name with no type label is kept as is", _r.get("parent") == "LX01", _r)
_r = _a(_tk("danh_muc", ["work_station"], [("line", "라인")]))
check("h: a bare type label leaves no parent, listing stays", "parent" not in _r and _r.get("list") == "tram", _r)
_r = _a(_tk("san_luong", ["line"], [("line", "LX01 라인")]))
check("h: another tool keeps the phrase unstripped, no parent", _r.get("line") == "LX01 라인" and "parent" not in _r, _r)

print("Passed: %d/%d" % (n - fails, n))
sys.exit(1 if fails else 0)
