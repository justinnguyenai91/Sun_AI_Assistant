"""E312: danh_muc answers from the ticket only, never the question text.

Hand-written fake KG copied from the fixture in test_e138r3_tham_so.py
(two lines sharing one code, a repeated line code, dead nodes).
Expectations come from the brief, not from the product:
- a framed plan answers exactly as before (object phrase, parent,
  list level; an empty frame lists);
- a frameless plan is answered as an empty frame: only the ticket
  fields (args parent / list / node code) and the filters decide it;
- a frameless plan naming no ticket object at all asks back with
  DmClarify reason "missing_object" (vi/en/ko via the DmClarify
  mechanism), whatever the question text says;
- the same ticket with a changed (or absent) question text gives
  the identical answer: the text is never read.
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from app.adapters import danh_muc_service as dms  # noqa: E402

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
_INDEX = {"factory": "FAKEA", "version": 1,
           "nodes": [_LA, _LB, _L2, _LD, _S1, _S2, _S3, _S4, _SD, _M1, _M2],
           "edges": [_edge(_LA, _S1), _edge(_LA, _S4), _edge(_L2, _S2), _edge(_L2, _S3),
                     _edge(_LD, _SD), _edge(_S1, _M1), _edge(_S2, _M2)]}


async def _loader(factory):
    return _INDEX


_NO_TEXT = object()  # sentinel: leave the "text" key out of the plan entirely
_NO_KHUNG = object()  # sentinel: leave the "khung" key out of the plan entirely


def _dm(text=_NO_TEXT, args=None, objs=_NO_KHUNG, factory="FAKEA"):
    plan = {"filters": {"factoryCode": factory}, "args": args or {}, "locale": "vi"}
    if text is not _NO_TEXT:
        plan["text"] = text
    if objs is not _NO_KHUNG:
        plan["khung"] = {"doi_tuong": objs}
    return run(dms.chay(plan, index_loader=_loader))


def _dm_raises(text=_NO_TEXT, args=None, objs=_NO_KHUNG, factory="FAKEA"):
    try:
        _dm(text, args, objs, factory)
    except dms.DmClarify as e:
        return e
    return None


def _obj(loai, ten):
    return [{"loai": loai, "nguyen_van": ten}]

# Framed plans: behaviour unchanged from before the fix.
_r = _dm("tram Final thuoc line nao", objs=_obj("tram", "Final"))
check("framed: station phrase groups same-name stations",
      sorted(x["code"] for x in _r["rows"]) == ["STF1", "STF2"], _r["rows"])
_r = _dm("line LA02 co nhung tram nao", objs=_obj("line", "LA02"))
check("framed: line phrase lists its stations",
      sorted(x["code"] for x in _r["rows"]) == ["STF2", "STP2"], _r["rows"])
_r = _dm("may May Alpha dat o tram nao", objs=_obj("may", "May Alpha"))
check("framed: machine phrase answers with its station and line",
      [x["code"] for x in _r["rows"]] == ["EQA1"] and _r["rows"][0].get("line_code") == "FC01"
      and "STF1" in _r["chat_text"], _r["rows"])
_r = _dm("liet ke cac line", objs=[])
check("framed: empty frame lists the factory lines",
      _r["result"].get("kind") == "factory_lines"
      and sorted(x["code"] for x in _r["rows"] if x.get("kind") == "line") == ["FC01", "LA02"], _r["result"])
_e = _dm_raises("tram Tram Khong Co thuoc line nao", objs=_obj("tram", "Tram Khong Co"))
check("framed: unknown typed phrase -> clarify node_not_found",
      _e is not None and _e.reason == "node_not_found", _e)

# Frameless plans: answered from the ticket fields only.
_r = _dm("tram Final thuoc line nao", args={"list": "line"})
check("frameless: list=line lists the factory lines",
      _r["result"].get("kind") == "factory_lines"
      and sorted(x["code"] for x in _r["rows"] if x.get("kind") == "line") == ["FC01", "LA02"], _r["result"])
_r = _dm("may Beta o dau", args={"list": "tram"})
check("frameless: list=tram lists the live stations",
      sorted(x["code"] for x in _r["rows"]) == ["STF1", "STF2", "STP2"], _r["rows"])
_r = _dm("tram Final", args={"list": "may"})
check("frameless: list=may lists the machines",
      sorted(x["code"] for x in _r["rows"]) == ["EQA1", "EQB2"], _r["rows"])
_r = _dm("cac tram cua line nay", args={"list": "tram", "parent": "LA02"})
check("frameless: parent+list=tram lists the parent stations",
      sorted(x["code"] for x in _r["rows"]) == ["STF2", "STP2"], _r["rows"])
_r = _dm("tram Khong Ton Tai thuoc line nao", args={"node_code": "STF1"})
check("frameless: node_code answers with that station, text ignored",
      [x["code"] for x in _r["rows"]] == ["STF1"] and _r["rows"][0].get("line_code") == "FC01", _r["rows"])

# Frameless plans naming no ticket object: ask back, whatever the text says.
_e = _dm_raises("tram Final thuoc line nao")
check("frameless: no args -> clarify missing_object",
      _e is not None and _e.reason == "missing_object", _e)
check("frameless: missing_object asks in vi/en/ko",
      _e is not None and _e.text("vi") and _e.text("en") == "Please tell me the name of the station, "
      "line or machine you want to ask about."
      and _e.text("ko") and _e.text("ko") != _e.text("vi") and _e.text("ko") != _e.text("en"), _e)
_e = _dm_raises("")
check("frameless: empty text, no args -> clarify missing_object",
      _e is not None and _e.reason == "missing_object", _e)
_e = _dm_raises()
check("frameless: no text key, no args -> clarify missing_object",
      _e is not None and _e.reason == "missing_object", _e)
_e = _dm_raises("liet ke", args={"list": "ca"})
check("frameless: unknown list level names no object -> clarify missing_object",
      _e is not None and _e.reason == "missing_object", _e)

# Text invariance: the same ticket, three different question texts -> one answer.
_a = _dm("tram Final thuoc line nao", args={"list": "line"})
_b = _dm("may Beta o dau", args={"list": "line"})
_c = _dm(args={"list": "line"})
check("invariance x3: frameless list=line, text changed/absent -> same result",
      _a == _b == _c, (_a, _b, _c))
_a = _dm("tram Khong Ton Tai thuoc line nao", objs=_obj("tram", "Final"))
_b = _dm("", objs=_obj("tram", "Final"))
check("invariance: framed station phrase, text changed -> same result", _a == _b, (_a, _b))
_a = _dm("cac tram cua line nay", args={"list": "tram", "parent": "LA02"})
_b = _dm("may Alpha", args={"list": "tram", "parent": "LA02"})
check("invariance: frameless parent+list, text changed -> same result", _a == _b, (_a, _b))
_a = _dm_raises("tram Final thuoc line nao")
_b = _dm_raises("")
check("invariance: frameless no args, text changed -> same ask-back",
      _a is not None and _b is not None and _a.reason == _b.reason == "missing_object"
      and _a.text("vi") == _b.text("vi"), (_a, _b))

print(("DAT — 0 loi / %d ca" % n) if not fails else ("HONG — %d loi / %d ca" % (fails, n)))
sys.exit(1 if fails else 0)

