"""JSON schema generator for the tool-selection turn (1B-SCHEMA).

Builds the structured-output schema for the single selection turn from the
live configuration only: tools.yaml (read through tool_selector's own
reader) and ontology.yaml (read through domain_registry). No tool name,
dimension, time kind or object kind is typed here; catalogues come from
the config docs or from the validator constants in hieu_cau / phep_tinh
that the prompt rules (_RULES / _RULES_KHUNG in tool_selector) mirror.

Design choices:
- args is an anyOf with one object branch per tool (only that tool's
  common_args + extra keys, and a group_by whose items enum is that
  tool's own group_by list). A single merged args object would let the
  model emit another tool's extra key or dimension and only fail later
  in the validator; the anyOf costs more characters (see schema_stats)
  but rejects cross-tool keys at decode time.
- khung.thoi_gian is an anyOf with one branch per kind in
  ontology khung.thoi_gian_kieu. Sub-frames (khung_con kinds) are
  generated one level deep with the same per-kind builder, so the schema
  has no $ref and no recursion; validator-accepted sub-frame kinds have
  no sub-frames of their own, so one level is exact for them.
- Structured-output limits: every object has additionalProperties: false,
  no $ref, no minimum/maximum/minLength/maxLength/minItems/maxItems/
  pattern/format, optional fields are simply absent from required, and
  no default values anywhere.
"""
import json
from typing import Any, Dict, List

_METADATA_KEYS = ("khung_con", "examples", "nguyen_van_cho_phep")
# Top-level kind values of the selection contract (tool_selector._RULES).
# The frame loai_cau catalogue is wider: hieu_cau.KIND plus the ontology
# khung.loai_cau_them list (see _frame_schema).
_TOP_KINDS = ("data", "about_result", "chat", "clarify")


def _real_tools_doc() -> dict:
    from . import tool_selector
    return tool_selector._doc() or {}


def _real_ontology_doc() -> dict:
    from .domain_registry import get_registry
    return getattr(get_registry(), "_doc", None) or {}


def _live_tool_entries(tools_doc: dict, live: bool) -> List[dict]:
    """Tool entries of a tools doc; for the real doc, the live tools()
    view decides which tools exist (e.g. the warehouse tool gate)."""
    entries = [t for t in (tools_doc.get("tools") or []) if isinstance(t, dict) and t.get("name")]
    if live:
        try:
            from . import tool_selector
            live_names = {str(t["name"]) for t in tool_selector.tools()}
            entries = [t for t in entries if str(t["name"]) in live_names]
        except Exception:
            pass
    return entries


def _keys(container: Any) -> List[str]:
    if isinstance(container, dict):
        return [str(k) for k in container]
    if isinstance(container, list):
        return [str(x) for x in container if isinstance(x, str)]
    return []


def _str_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [x for x in value if isinstance(x, str)]
    return []


def _obj(properties: Dict[str, Any], required: Any = ()) -> Dict[str, Any]:
    out: Dict[str, Any] = {"type": "object", "properties": properties, "additionalProperties": False}
    req = [r for r in required if r in properties]
    if req:
        out["required"] = req
    return out


def _enum(values: List[str]) -> Dict[str, Any]:
    return {"type": "string", "enum": list(values)}


def _string() -> Dict[str, Any]:
    return {"type": "string"}


def _string_array(item: Any = None) -> Dict[str, Any]:
    return {"type": "array", "items": item if item is not None else {"type": "string"}}


def _arg_schema(key: str, desc: Any) -> Dict[str, Any]:
    """Schema for one arg, from its key and its config description text.

    The validator (hieu_cau._args) reads top as a number and detail as a
    boolean; every other arg is a string, except an extra whose description
    is an explicit 'a | b - ...' choice list, which becomes an enum."""
    if key == "top":
        return {"type": "integer"}
    if key == "detail":
        return {"type": "boolean"}
    if isinstance(desc, str) and "|" in desc:
        head = desc.split("\u2014")[0].split(" - ")[0]
        tokens = [t.strip() for t in head.split("|")]
        if tokens and all(t and " " not in t and len(t) <= 24 for t in tokens):
            return _enum(tokens)
    return _string()


def _args_schema(tools_doc: dict, entries: List[dict]) -> Dict[str, Any]:
    common = tools_doc.get("common_args") if isinstance(tools_doc.get("common_args"), dict) else {}
    branches = []
    for tool in entries:
        props: Dict[str, Any] = {}
        for key, desc in common.items():
            props[str(key)] = _arg_schema(str(key), desc)
        extra = tool.get("extra") if isinstance(tool.get("extra"), dict) else {}
        for key, desc in extra.items():
            props[str(key)] = _arg_schema(str(key), desc)
        group_by = _str_list(tool.get("group_by"))
        if group_by:
            props["group_by"] = _string_array(_enum(group_by))
        branches.append(_obj(props))
    if not branches:
        return _obj({})
    return {"anyOf": branches}


def _enum_field(value: Any) -> Dict[str, Any]:
    if isinstance(value, list):
        return _enum(_str_list(value))
    if isinstance(value, dict):
        nested = {str(k): _enum_field(v) for k, v in value.items()}
        return _obj(nested, required=list(nested))
    return _string()


def _time_branch(kind: str, spec: Any, kinds: Dict[str, Any], depth: int) -> Dict[str, Any]:
    from . import hieu_cau
    spec = spec if isinstance(spec, dict) else {}
    props: Dict[str, Any] = {"kieu": _enum([kind])}
    if depth == 0:
        sub_kinds = [k for k in _str_list(spec.get("khung_con")) if k in kinds]
        for sub_key in hieu_cau._TG_CON.get(kind, ()):
            if sub_kinds:
                props[sub_key] = {"anyOf": [_time_branch(k, kinds[k], kinds, 1) for k in sub_kinds]}
    for field, value in spec.items():
        if field in _METADATA_KEYS:
            continue
        if field == "ngay" and isinstance(value, dict) and "ngay_ten" in kinds:
            plain = _enum_field(value)
            props[field] = {"anyOf": [plain, _time_branch("ngay_ten", kinds["ngay_ten"], kinds, 1)]}
        else:
            props[field] = _enum_field(value)
    for verbatim in _str_list(spec.get("nguyen_van_cho_phep")):
        props[verbatim] = _string()
    return _obj(props, required=["kieu"])


def _time_schema(khung: dict) -> Dict[str, Any]:
    kinds = khung.get("thoi_gian_kieu") if isinstance(khung.get("thoi_gian_kieu"), dict) else {}
    branches = [_time_branch(str(k), v, kinds, 0) for k, v in kinds.items()]
    if not branches:
        return _obj({"kieu": _string()}, required=["kieu"])
    return {"anyOf": branches}


def _frame_schema(ontology_doc: dict) -> Dict[str, Any]:
    from . import hieu_cau
    khung = ontology_doc.get("khung") if isinstance(ontology_doc.get("khung"), dict) else {}
    metrics = _keys(ontology_doc.get("metrics"))
    dimensions = _keys(ontology_doc.get("dimensions"))
    chi_so = list(dict.fromkeys(metrics + _str_list(khung.get("chi_so_them"))))
    loai_cau = list(dict.fromkeys(list(hieu_cau.KIND) + _str_list(khung.get("loai_cau_them"))))
    doi_tuong_loai = _keys(khung.get("doi_tuong_loai"))
    chua_hieu_loai = _str_list(khung.get("chua_hieu_loai")) or ["khac"]
    pham_vi_props: Dict[str, Any] = {}
    pham_vi = khung.get("pham_vi") if isinstance(khung.get("pham_vi"), dict) else {}
    for key, entry in pham_vi.items():
        values = _keys((entry or {}).get("gia_tri")) if isinstance(entry, dict) else []
        value_schema = _enum(values) if values else _string()
        if isinstance(entry, dict) and bool(entry.get("multi_value")) and values:
            value_schema = {"anyOf": [value_schema, _string_array(value_schema)]}
        pham_vi_props[str(key)] = _obj({"gia_tri": value_schema, "nguyen_van": _string()}, required=["gia_tri"])
    hien_thi_cfg = khung.get("hien_thi") if isinstance(khung.get("hien_thi"), dict) else {}
    cot_schema = _string_array(_enum(list(dict.fromkeys(dimensions + metrics)))) if (dimensions or metrics) else _string_array()
    hien_thi = _obj({
        "ten_ma": _enum(_str_list(hien_thi_cfg.get("ten_ma"))) if hien_thi_cfg.get("ten_ma") else _string(),
        "bieu_do": _enum(_str_list(hien_thi_cfg.get("bieu_do"))) if hien_thi_cfg.get("bieu_do") else _string(),
        "cot": cot_schema, "an_cot": cot_schema,
    })
    nguong_cfg = khung.get("lenh_nguong") if isinstance(khung.get("lenh_nguong"), dict) else {}
    che_do = _str_list(nguong_cfg.get("che_do"))
    sap_xep_values = _str_list(khung.get("sap_xep"))
    props: Dict[str, Any] = {
        "loai_cau": _enum(loai_cau),
        "chu_the": _enum(list(hieu_cau.CHU_THE)),
        "chi_so": _string_array(_enum(chi_so)) if chi_so else _string_array(),
        "chieu": _string_array(_enum(dimensions)) if dimensions else _string_array(),
        "cum_ky_nguyen_van": _string(),
        "nha_may_nguyen_van": {"anyOf": [_string(), _string_array()]},
        "tham_chieu_cau_truoc": {"type": "boolean"},
        "doi_tuong": _string_array_items(_obj({"nguyen_van": _string(), "loai": _enum(doi_tuong_loai) if doi_tuong_loai else _string()}, required=["nguyen_van", "loai"])),
        "pham_vi": _obj(pham_vi_props),
        "hien_thi": hien_thi,
        "sap_xep": _obj({"chieu": _enum(sap_xep_values) if sap_xep_values else _string(), "nguyen_van": _string()}, required=["chieu", "nguyen_van"]),
        "lenh_nguong": _obj({
            "che_do": _enum(che_do) if che_do else _string(), "nguyen_van": _string(),
            "nguong": _string_array_items(_obj({"nguyen_van": _string()}, required=["nguyen_van"])),
        }, required=["che_do", "nguyen_van"]),
        "chua_hieu": _string_array_items(_obj({"nguyen_van": _string(), "loai": _enum(chua_hieu_loai)}, required=["nguyen_van", "loai"])),
        "thoi_gian": _time_schema(khung),
    }
    return _obj(props)


def _string_array_items(item_schema: Dict[str, Any]) -> Dict[str, Any]:
    return {"type": "array", "items": item_schema}


def build_select_schema(tools_doc: Any = None, ontology_doc: Any = None) -> Dict[str, Any]:
    """Build the tool-selection JSON schema from config docs.

    None arguments read the live configuration through the existing
    readers (tool_selector._doc()/tools(), domain_registry). Passed docs
    must have the tools.yaml / ontology.yaml shapes."""
    from app.ai import phep_tinh as _calc
    live = tools_doc is None
    if live:
        tools_doc = _real_tools_doc()
    if ontology_doc is None:
        ontology_doc = _real_ontology_doc()
    tools_doc = tools_doc if isinstance(tools_doc, dict) else {}
    ontology_doc = ontology_doc if isinstance(ontology_doc, dict) else {}
    entries = _live_tool_entries(tools_doc, live)
    tool_names = [str(t["name"]) for t in entries]
    calc_kinds = list(dict.fromkeys([str(x) for x in _calc.LOAI] + ["khac"]))
    # 1B-G1: missing items are the fixed clarify keys plus every tool's
    # requires_one from tools.yaml, generated here, never typed per tool.
    missing_keys = ["factory", "topic", "table"]
    for _t in entries:
        for _k in (_t.get("requires_one") or []):
            if isinstance(_k, str) and _k.strip() and _k.strip() not in missing_keys:
                missing_keys.append(_k.strip())
    props: Dict[str, Any] = {
        "kind": _enum(list(_TOP_KINDS)),
        "tool": _enum(tool_names) if tool_names else _string(),
        "args": _args_schema(tools_doc, entries),
        "missing": _string_array(_enum(missing_keys)),
        "phep_tinh": _obj({
            "loai": _enum(calc_kinds), "cot": _string(),
            "dong": _string_array(), "muc_tieu": {"type": "number"},
        }, required=["loai"]),
        "khung": _frame_schema(ontology_doc),
    }
    return _obj(props, required=["kind"])


def schema_stats(schema: Any) -> Dict[str, int]:
    """Size/shape of a schema: compact JSON chars, object count, enum
    count, and maximum container nesting depth (root counts as 1)."""
    text = json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
    stats = {"chars": len(text), "objects": 0, "enums": 0, "depth": 0}

    def walk(node: Any, depth: int) -> None:
        stats["depth"] = max(stats["depth"], depth)
        if isinstance(node, dict):
            if node.get("type") == "object":
                stats["objects"] += 1
            if "enum" in node:
                stats["enums"] += 1
            for value in node.values():
                walk(value, depth + 1)
        elif isinstance(node, list):
            for value in node:
                walk(value, depth + 1)

    walk(schema, 1)
    return stats


def _nullable(schema: Dict[str, Any]) -> Dict[str, Any]:
    """Field schema that also accepts null, written as an anyOf null branch."""
    if isinstance(schema, dict) and "anyOf" in schema:
        if any(isinstance(b, dict) and b.get("type") == "null" for b in schema["anyOf"]):
            return schema
    return {"anyOf": [schema, {"type": "null"}]}


def _require_all_nullable(schema: Any) -> Any:
    """In place: every object requires all its properties, and every property
    accepts null. Applied only to the single-kind schema; the legacy builder
    above is untouched."""
    if isinstance(schema, dict):
        if schema.get("type") == "object" and isinstance(schema.get("properties"), dict):
            props = schema["properties"]
            for key in list(props):
                props[key] = _nullable(props[key])
            if props:
                schema["required"] = list(props)
            else:
                schema.pop("required", None)
        for value in list(schema.values()):
            _require_all_nullable(value)
    elif isinstance(schema, list):
        for value in schema:
            _require_all_nullable(value)
    return schema


def count_optional_params(schema: Any) -> int:
    """Number of optional parameters in a schema: properties of any object
    that are not listed in that object's required. The single-kind schema
    requires every field, so it counts 0; the bound is 24."""
    count = [0]

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object" and isinstance(node.get("properties"), dict):
                required = set(node.get("required") or [])
                count[0] += sum(1 for k in node["properties"] if k not in required)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(schema)
    return count[0]


# Date-like arg keys the LLM must never fill (PROMPT-LOI A13): code computes
# dates from khung.thoi_gian (_validate / reconcile_with_text). Verified
# against config: common_args holds only from/to as dates, and no tool extra
# holds a date key (extras are chi_so, detail).
_DATE_ARG_KEYS = ("from", "to")

# Short English field descriptions (PROMPT-LOI section A: lines 27-28, 35,
# 37, 43-47) live in the config, ontology khung.chon.mo_ta, keyed by
# dotted field path - no description text is typed here (BAI 56 I1).
# Set on the inner schema so _require_all_nullable keeps them.
def _descriptions(ontology_doc: Any = None) -> Dict[str, str]:
    if ontology_doc is None:
        ontology_doc = _real_ontology_doc()
    khung = ontology_doc.get("khung") if isinstance(ontology_doc, dict) else {}
    chon = khung.get("chon") if isinstance(khung, dict) else {}
    mo_ta = chon.get("mo_ta") if isinstance(chon, dict) else {}
    if not isinstance(mo_ta, dict):
        return {}
    return {str(k): v for k, v in mo_ta.items() if isinstance(v, str) and v.strip()}


def _strip_date_args(schema):
    args = (schema.get("properties") or {}).get("args")
    if not isinstance(args, dict):
        return schema
    for branch in args.get("anyOf") or []:
        if not isinstance(branch, dict) or branch.get("type") != "object":
            continue
        props = branch.get("properties") or {}
        for key in _DATE_ARG_KEYS:
            props.pop(key, None)
        if isinstance(branch.get("required"), list):
            branch["required"] = [r for r in branch["required"] if r not in _DATE_ARG_KEYS]
    return schema


def _dedupe_args_branches(schema):
    args = (schema.get("properties") or {}).get("args")
    if not isinstance(args, dict) or not isinstance(args.get("anyOf"), list):
        return schema
    seen = set()
    kept = []
    for branch in args["anyOf"]:
        key = json.dumps(branch, ensure_ascii=False, sort_keys=True)
        if key not in seen:
            seen.add(key)
            kept.append(branch)
    args["anyOf"] = kept
    return schema


def _apply_descriptions(schema, ontology_doc: Any = None):
    props = schema.get("properties") or {}
    for name, text in _descriptions(ontology_doc).items():
        parts = name.split(".")
        node = props.get(parts[0])
        for part in parts[1:]:
            if not isinstance(node, dict):
                node = None
                break
            if node.get("type") == "array":
                node = (node.get("items") or {}).get("properties", {}).get(part)
            else:
                node = (node.get("properties") or {}).get(part)
        if isinstance(node, dict):
            node["description"] = text
    return schema



def build_single_kind_schema(tools_doc: Any = None, ontology_doc: Any = None) -> Dict[str, Any]:
    """Single-kind tool-selection schema (PR-SCHEMA).

    Same generated content as build_select_schema, except the LLM writes one
    top-level loai_cau (sentence_kind.SENTENCE_KINDS) instead of kind plus
    khung.loai_cau / chu_the, and every field is required and nullable. The
    legacy builder is kept byte-identical for its existing tests.

    Round 2 slimming, applied before the nullable wrapping and all
    meaning preserving: date-like args (from/to) are dropped, identical
    args branches are merged, and short English descriptions (PROMPT-LOI
    section A) are added. The per-kind time branches are kept as
    generated: each time kind allows only its own listed fields, and the
    validator drops a whole time frame on a foreign field, so flattening
    them would let the model emit a field of another kind."""
    from .sentence_kind import SENTENCE_KINDS

    schema = build_select_schema(tools_doc, ontology_doc)
    props = schema.get("properties") or {}
    props.pop("kind", None)
    props["loai_cau"] = _enum(list(SENTENCE_KINDS))
    schema["properties"] = {"loai_cau": props.pop("loai_cau"), **props}
    khung = schema["properties"].get("khung")
    if isinstance(khung, dict) and isinstance(khung.get("properties"), dict):
        khung["properties"].pop("loai_cau", None)
        khung["properties"].pop("chu_the", None)
    _strip_date_args(schema)
    _dedupe_args_branches(schema)
    _apply_descriptions(schema, ontology_doc)
    return _require_all_nullable(schema)

