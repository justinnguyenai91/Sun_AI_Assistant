# -*- coding: utf-8 -*-
"""KHOAN-B16-V1/V2: B1-B6 prompt checks on the real generated prompt.
V2 adds the equipmentCodes dimension (S2 07/11) and the shortened-description
schema target (~7050 chars; ceiling raised 7000 -> 7050 by GS E108 because
the E107 pointer sentence for thoi_gian.kieu brought the schema to 7047).
E699 re-pins B1 dem_serial to the shortened contract (GS E606; e28c98e/818baa0)
and B3 R2.10 to 'no object at all' (GS E496/E498; 137facd).
E700 re-pins B4 to the approved dot-10 schema (8182 chars; thoi_gian.chot
exempted by name, GS E606).

Expectations come from de-bai.md T1 and kem/SOAT-TEST-PROMPT-0711.md B:
the prompt is the one _select_messages builds in spec mode with the
target env (LLM_PROVIDER=claude, PROMPT_BUILD=spec, CLAUDE_MODEL=
claude-haiku-5-5, CLAUDE_EFFORT=medium); the Groq / schema-rejected
variants use the same builder with the provider or flag changed.
Field names and enum values below are recomputed by walking the live
ticket schema, never copied from the product code's own lists.
Run: python tests/test_b16_prompt.py (from Backend). Last line
"DAT - 0 loi / N ca"."""
import io
import os
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
os.environ.update({"DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false",
                   "REDIS_ENABLED": "false"})

import yaml  # noqa: E402
from app.planner import prompt_build as pb  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.ticket_schema import build_ticket_schema, describe_ticket_format, ticket_stats  # noqa: E402

LOI = []
CA = [0]


def check(name, cond, extra=""):
    CA[0] += 1
    if not cond:
        LOI.append(name)
        print("SAI:", name, extra)


def _env(**kw):
    saved = {k: os.environ.get(k) for k in kw}
    for k, v in kw.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    return saved


def _restore(saved):
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def _messages(provider, tra_kho=None, schema_rejected=False):
    saved = _env(LLM_PROVIDER=provider, PROMPT_BUILD="spec",
                 CLAUDE_MODEL="claude-haiku-5-5", CLAUDE_EFFORT="medium",
                 TRA_KHO_CHAT=tra_kho)
    try:
        return ts._select_messages("san luong hom nay?", {}, "vi",
                                   schema_rejected=schema_rejected)
    finally:
        _restore(saved)


def _contract_line(prompt, tool):
    for line in prompt.splitlines():
        if line.startswith("- %s:" % tool):
            return line
    return ""


CLAUDE = _messages("claude", tra_kho="")
SYSTEM = CLAUDE[0]["content"]
print("spec system chars:", len(SYSTEM))
print("ticket schema chars:", ticket_stats(build_ticket_schema())["chars"])

# ---------------------------------------------------------------- B1 contracts
for _tool in ("san_luong", "truy_vet", "dem_serial"):
    _line = _contract_line(SYSTEM, _tool)
    check("B1 %s contract is present" % _tool, bool(_line))
    check("B1 %s contract has no 'per machine'" % _tool, "per machine" not in _line.lower())
    if _tool != "dem_serial":
        check("B1 %s contract has no 'for one machine'" % _tool, "for one machine" not in _line.lower())
_dem = _contract_line(SYSTEM, "dem_serial")
_scan = _contract_line(SYSTEM, "scan_count")
check("B1 whole prompt has no 'per machine'", "per machine" not in SYSTEM.lower())
# GS E606; e28c98e (V1+V2, 818baa0 V1): the shortened dem_serial contract says
# "for one machine or station ... from production results", so the phrase now
# occurs exactly once in the prompt, in that contract.
check("B1 'for one machine' occurs only in the dem_serial contract", SYSTEM.lower().count("for one machine") == 1 and "for one machine" in _dem.lower())
check("B1 dem_serial contract says 'for one machine or station'", "for one machine or station" in _dem and "from production results" in _dem)
# GS E606; e28c98e (V1+V2, 818baa0 V1): the two-source scan sentences moved out
# of dem_serial into the scan_count contract; the shortened dem_serial contract
# keeps one machine/station + production results and routes scans to scan_count.
check("B1 scan_count counts at one named node; dem_serial no longer counts by station or by machine", "at one named node" in _scan and "by station or by machine" not in _dem)
check("B1 scan_count names both sources", "from station scans and raw device data" in _scan and "how far apart they are" in _scan and "raw device data" not in _dem)
# GS E838 V2: 8520851b (GS E598) + 2836dc29 (KHOAN-E796): old 'Do not use it for scan counts, defects, OEE, downtime or production quantity' -> new 'Do not use it for scan counts, defects, OEE, downtime, production quantity or output at a station, because scan_count, loi, oee, dung_may and san_luong answer those.'
check("B1 dem_serial excludes scan counts, defects, OEE, downtime, production quantity or output at a station", "Do not use it for scan counts, defects, OEE, downtime, production quantity or output at a station, because scan_count, loi, oee, dung_may and san_luong answer those." in _dem)
check("B1 dem_serial no longer routes multi-station names by process", "by process, when the name matches several stations" not in _dem)

# ---------------------------------------------------------------- B2 Q5 + B3
check("B2 no 'lone question mark' sentence left", "lone question mark" not in SYSTEM)
check("B2 no lone-'what' is hoi_lai sentence", "'what' on its own, is `hoi_lai`" not in SYSTEM)
check("B2 Q5: bare mark follows the previous same-day turn", "follows the previous turn of the same day and the same topic" in SYSTEM)
check("B2 Q5: ask back only with two or three readings", "offering two or three readings" in SYSTEM)
check("B2 Q5: after a failed turn restate the failure", "After a turn that failed, restate what failed" in SYSTEM)
check("B2 Q5: a new day starts without the previous day", "A new day starts without the previous day's turns" in SYSTEM)
# GS E496/E498; 137facd (KHOAN-TRAM-CHUNG-PROMPT-SUA-V1): R2.10 now speaks only
# when no object at all is named, so a bare station-type word is an object (R3.9).
# GS E838 V2: dd682ec0 (GS E751(A)): old 'A question that names a period but no object at all asks about the whole factory' -> new 'A question naming a period but no object asks about the whole factory, not a missing object.'
check("B3 R2.10 asks about the whole factory with no object, not a missing object", "A question naming a period but no object asks about the whole factory, not a missing object." in SYSTEM)
# ---------------------------------------------------------------- B2 v3: Q5 only for bare questions
check("B2 v3 Q5: bare question follows the previous turn", "A bare question with no content, such as a bare question mark or interrogative word, follows the previous turn" in SYSTEM)
check("B2 v3 Q5: bare-question bullet only", "it is a bare question with no content to continue from" in SYSTEM)
# GS E838 V2: de9465c6 (GS E239/E257): old 'An acknowledgement alone is not a question: `chao_hoi` (R2.4), never `hoi_lai`' -> new 'A plain acknowledgement or thanks, with no request, is `chao_hoi` (R2.4), never `hoi_lai`; a confirmation asking to go ahead after a data turn follows R4.4.'
check("B2 v3 Q5: plain acknowledgement is chao_hoi, never hoi_lai; go-ahead confirmation follows R4.4", "A plain acknowledgement or thanks, with no request, is `chao_hoi` (R2.4), never `hoi_lai`; a confirmation asking to go ahead after a data turn follows R4.4." in SYSTEM)
check("B2 v3 Q5: R2.4 only bare mark/interrogative goes to R2.10", "Only a bare question mark or interrogative word on its own is not decided here" in SYSTEM)
check("B2 v3 Q5: no 'single word' sweep into R2.10", "single word" not in SYSTEM)

# ---------------------------------------------------------------- B4 schema descriptions + prompt field names
# GS E606/E700 (dot-10 prompt fingerprint 4011b08d89e0, approved GS E606/E629):
# B4 is pinned to the approved schema, not to the ~7050-char GS E108 target.
# GS E838: van tay 2fdbf504d03c (cay dot13): approved schema size 8182 -> 8610 (exact size measured on this tree).
_B4_APPROVED_SCHEMA_CHARS = 8610  # ticket_stats(build_ticket_schema())["chars"] on the approved schema.
# thoi_gian.chot is an optional end-of-month marker (ontology ngay_ten chot:
# [cuoi]; only present when the question says the end of month N), and
# ontology mo_ta has no entry for it, so build_ticket_schema gives it no
# description. It is exempted here by name; any other undescribed field
# still fails B4.
_B4_DESC_EXCEPTIONS = frozenset({"thoi_gian.chot"})
SCHEMA = build_ticket_schema()


def _walk_fields(node, path, fields, enums):
    if not isinstance(node, dict):
        return
    if isinstance(node.get("enum"), list):
        enums.update(str(v) for v in node["enum"])
    if node.get("type") == "object" and isinstance(node.get("properties"), dict):
        for name, sub in node["properties"].items():
            fields.add(name)
            fields.add(".".join(path + [name]))
            _walk_fields(sub, path + [name], fields, enums)
    if node.get("type") == "array" and isinstance(node.get("items"), dict):
        _walk_fields(node["items"], path, fields, enums)


FIELDS, ENUMS = set(), set()
_walk_fields(SCHEMA, [], FIELDS, ENUMS)


def _missing_desc(node, path):
    bad = []
    if isinstance(node, dict):
        if node.get("type") in ("object", "array", "string") and node.get("type") == "object":
            pass
        if isinstance(node.get("properties"), dict):
            for name, sub in node["properties"].items():
                if not isinstance(sub, dict) or not str(sub.get("description") or "").strip():
                    bad.append(".".join(path + [name]))
                bad += _missing_desc(sub, path + [name])
        if isinstance(node.get("items"), dict):
            bad += _missing_desc(node["items"], path)
    return bad


_missing = [f for f in _missing_desc(SCHEMA, []) if f not in _B4_DESC_EXCEPTIONS]
check("B4 every ticket field (top and nested) has a non-empty description", not _missing, str(_missing[:5]))
with open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8") as _f:
    _mo_ta = ((yaml.safe_load(_f).get("khung") or {}).get("phieu") or {}).get("mo_ta") or {}


def _desc_at(node, parts):
    cur = node
    for part in parts:
        if not isinstance(cur, dict):
            return None
        if cur.get("type") == "array":
            cur = (cur.get("items") or {}).get("properties", {}).get(part)
        else:
            cur = (cur.get("properties") or {}).get(part)
    return cur.get("description") if isinstance(cur, dict) else None


_bad_src = [p for p, t in _mo_ta.items() if _desc_at(SCHEMA, p.split(".")) != t]
check("B4 every description comes from the single config source (ontology mo_ta)", not _bad_src, str(_bad_src[:5]))
check("B4 descriptions cover the whole schema (no field left out)", set(_mo_ta) >= {f for f in FIELDS if "." in f or f in SCHEMA["properties"]} - _B4_DESC_EXCEPTIONS)
for _name in ("tham_chieu", "thieu", "y_dinh", "sap_xep", "nguong"):
    check("B4 prompt has a rule for `%s`" % _name, ("`%s`" % _name) in SYSTEM)
_bad_tick = []
for _tok in sorted(set(re.findall(r"`([^`]+)`", SYSTEM))):
    _parts = _tok.split(".")
    if len(_parts) > 1:
        if _tok not in FIELDS:
            _bad_tick.append(_tok)
    elif _tok not in FIELDS and _tok not in ENUMS:
        _bad_tick.append(_tok)
check("B4 every backticked name in the prompt is a schema field or enum value", not _bad_tick, str(_bad_tick))
_stats = ticket_stats(SCHEMA)
check("B4 described schema stays in shape (3000-9000 chars, no unions)", 3000 <= _stats["chars"] <= 9000 and _stats["or_count"] == 0, str(_stats))
check("B4 described schema stays at the approved 8610-char size (GS E606/E700, GS E838)", _stats["chars"] == _B4_APPROVED_SCHEMA_CHARS, str(_stats))

# ---------------------------------------------------------------- B5 format description routing
DESC = describe_ticket_format()
check("B5 full enum lists: no '+N more' truncation", "more)" not in DESC)
check("B5 Claude channel carries no format description", DESC not in SYSTEM)
GROQ = _messages("groq", tra_kho="")[0]["content"]
check("B5 Groq payload carries the format description", DESC in GROQ)
check("B5 Groq description has no truncated enum", "more)" not in GROQ)
RETRY = _messages("claude", tra_kho="", schema_rejected=True)[0]["content"]
check("B5 Claude retry after a 400 carries the format description", DESC in RETRY)
from app.ai import claude_client as _cc  # noqa: E402
_payload = {"messages": CLAUDE, "response_format": {"type": "json_schema", "json_schema": {"name": "tool_select", "schema": SCHEMA}}}
_req = _cc.request_of(_payload)
_retry = _cc._retry_req_with_format(_req, _payload)
check("B5 Claude retry drops the rejected schema format", "format" not in (_retry.get("output_config") or {}))
check("B5 Claude retry system text carries the format description", DESC in "\n".join(str(p.get("text") or "") for p in _retry.get("system") or []))
_other = {"messages": CLAUDE, "response_format": {"type": "json_object"}}
_retry2 = _cc._retry_req_with_format(_cc.request_of(_other), _other)
check("B5 non-ticket retry gets no format description", DESC not in "\n".join(str(p.get("text") or "") for p in _retry2.get("system") or []))

# ---------------------------------------------------------------- B6 tra_kho gate
check("B6 tra_kho absent when the gate is off", "tra_kho" not in SYSTEM)
ON = _messages("claude", tra_kho="1")[0]["content"]
check("B6 tra_kho present when the gate is on", "tra_kho" in ON)
check("B6 tra_kho contract says when to use it", "only when the question asks for a closed period" in _contract_line(ON, "tra_kho"))

# ---------------------------------------------------------------- equipmentCodes (V2 dimension, S2 07/11)
for _tool in ("bao_tri", "lich_bao_tri"):
    _line = _contract_line(SYSTEM, _tool)
    check("EQ %s contract names filters.equipmentCodes" % _tool, "filters.equipmentCodes" in _line)
    check("EQ %s limits to the named machine or station" % _tool, "names a machine or a station" in _line and "limited to filters.equipmentCodes" in _line)
    check("EQ %s station gives all its machines" % _tool, "a station gives all its machines" in _line)
    check("EQ %s whole factory when none named" % _tool, "whole factory" in _line)

print(("DAT — 0 loi / %d ca" % CA[0]) if not LOI else ("HONG — %d loi / %d ca: %s" % (len(LOI), CA[0], LOI[:8])))
sys.exit(1 if LOI else 0)

