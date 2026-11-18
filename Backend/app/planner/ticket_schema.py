"""Ticket schema: the shared "phieu hieu cau" (M3G-PHIEU1).

One flat ticket the LLM fills with what it understood (sentence kind,
tool, metrics, verbatim spans); code builds per-tool arguments from the
ticket plus tools.yaml. Every enum is generated from the live
configuration (tools.yaml through tool_selector, ontology.yaml through
domain_registry, sentence_kind, factory_registry, phep_tinh) - no
catalogue value is typed here; the ticket-only scope keys declare
their values in ontology khung.phieu.pham_vi_them_gia_tri (see
_collect_enums). Every field is required and has exactly
one type; empty means "" or [], never null. No anyOf/oneOf/allOf/$ref.
"""
import json
from typing import Any, Dict, List

from .factory_registry import LIVE_MAP, scope_values
from .select_schema import (
    _enum,
    _keys,
    _live_tool_entries,
    _obj,
    _real_ontology_doc,
    _real_tools_doc,
    _str_list,
    _string,
    _string_array,
    _string_array_items,
)
from .sentence_kind import SENTENCE_KINDS

_TIME_FIELDS = (
    "kieu", "nguyen_van", "don_vi", "vi_tri", "ngay_tuan", "so_nguyen_van",
    "ngay_nguyen_van", "thang_nguyen_van", "nam_nguyen_van", "chot", "bat_dau",
    "ket_thuc", "gio_bat_dau_nguyen_van", "gio_ket_thuc_nguyen_van",
    "ca_nguyen_van", "tu_nguyen_van", "den_nguyen_van",
)

_ENUM_KEYS = (
    "loai_cau", "cong_cu", "chi_so", "y_dinh", "nha_may", "thoi_gian_kieu",
    "doi_tuong_loai", "pham_vi_khoa", "chia_theo", "sap_xep_chieu",
    "phep_tinh_loai", "hien_thi_ten_ma", "hien_thi_bieu_do", "tham_chieu",
    "thieu", "nguong_che_do", "chua_hieu_loai",
)


def _dedupe(values: Any) -> List[str]:
    return list(dict.fromkeys(str(v) for v in values))


def _resolve_docs(tools_doc: Any, ontology_doc: Any):
    live = tools_doc is None
    if live:
        tools_doc = _real_tools_doc()
    if ontology_doc is None:
        ontology_doc = _real_ontology_doc()
    if not isinstance(tools_doc, dict):
        tools_doc = {}
    if not isinstance(ontology_doc, dict):
        ontology_doc = {}
    return tools_doc, ontology_doc, live


def _collect_enums(tools_doc: dict, ontology_doc: dict, live: bool) -> Dict[str, List[str]]:
    """Every ticket enum, in schema order, from the config docs."""
    from app.ai import phep_tinh as _calc

    khung = ontology_doc.get("khung") if isinstance(ontology_doc.get("khung"), dict) else {}
    phieu = khung.get("phieu") if isinstance(khung.get("phieu"), dict) else {}
    hien_thi_cfg = khung.get("hien_thi") if isinstance(khung.get("hien_thi"), dict) else {}
    nguong_cfg = khung.get("lenh_nguong") if isinstance(khung.get("lenh_nguong"), dict) else {}
    bang_tg = khung.get("thoi_gian_kieu") if isinstance(khung.get("thoi_gian_kieu"), dict) else {}

    def _tg_fields(kind: str, key: str) -> List[str]:
        dac = bang_tg.get(kind) if isinstance(bang_tg.get(kind), dict) else {}
        return _str_list(dac.get(key))

    def _tg_day_positions(kind: str) -> List[str]:
        dac = bang_tg.get(kind) if isinstance(bang_tg.get(kind), dict) else {}
        ngay = dac.get("ngay") if isinstance(dac.get("ngay"), dict) else {}
        return _str_list(ngay.get("vi_tri"))

    entries = _live_tool_entries(tools_doc, live)
    # chia_theo unions group_by of EVERY tool in tools.yaml (not the
    # live-filtered list cong_cu uses): the spec names tools.yaml here.
    all_entries = [t for t in (tools_doc.get("tools") or []) if isinstance(t, dict) and t.get("name")]
    chia_theo: List[str] = []
    for tool in all_entries:
        for dim in _str_list(tool.get("group_by")):
            if dim not in chia_theo:
                chia_theo.append(dim)
    for dim in _keys(ontology_doc.get("dimensions")):
        if dim not in chia_theo:
            chia_theo.append(dim)
    # Union of every ontology scope value code, in ontology order: the
    # ticket's pham_vi items share one gia_tri field, so one enum must
    # cover every key's catalogue. Ticket-only scope keys (khung.phieu
    # .pham_vi_them: huong_truy_vet, cung_lo) declare their values in
    # khung.phieu.pham_vi_them_gia_tri, in the same order as the V3
    # hand-written tail, so the enum keeps the same values and order.
    # They join the enum so spec-mode structured output still accepts
    # a trace ticket; every value above comes from the ontology, none
    # is typed in code.
    pham_vi_cfg = khung.get("pham_vi") if isinstance(khung.get("pham_vi"), dict) else {}
    pham_vi_gia_tri: List[str] = [""]
    for entry in pham_vi_cfg.values():
        for code in _keys(entry.get("gia_tri") if isinstance(entry, dict) else None):
            if code not in pham_vi_gia_tri:
                pham_vi_gia_tri.append(code)
    them_gia_tri = phieu.get("pham_vi_them_gia_tri") if isinstance(phieu.get("pham_vi_them_gia_tri"), dict) else {}
    for values in them_gia_tri.values():
        for value in _str_list(values):
            if value not in pham_vi_gia_tri:
                pham_vi_gia_tri.append(value)
    return {
        "loai_cau": list(SENTENCE_KINDS),
        "cong_cu": _dedupe([""] + [str(t["name"]) for t in entries] + _str_list(phieu.get("cong_cu_them"))),
        "chi_so": _dedupe(_keys(ontology_doc.get("metrics")) + _str_list(khung.get("chi_so_them"))),
        "y_dinh": _dedupe([""] + _str_list(phieu.get("y_dinh"))),
        "nha_may": _dedupe(scope_values()),
        "thoi_gian_kieu": _keys(khung.get("thoi_gian_kieu")),
        "doi_tuong_loai": _dedupe(_keys(khung.get("doi_tuong_loai")) + _str_list(phieu.get("doi_tuong_loai_them"))),
        "pham_vi_khoa": _dedupe(_keys(khung.get("pham_vi")) + _str_list(phieu.get("pham_vi_them"))),
        "pham_vi_gia_tri": pham_vi_gia_tri,
        "chia_theo": chia_theo,
        "sap_xep_chieu": _dedupe([""] + _str_list(khung.get("sap_xep"))),
        "phep_tinh_loai": _dedupe([""] + [str(x) for x in _calc.LOAI]),
        "hien_thi_ten_ma": _dedupe([""] + _str_list(hien_thi_cfg.get("ten_ma"))),
        "hien_thi_bieu_do": _dedupe([""] + _str_list(hien_thi_cfg.get("bieu_do"))),
        "tham_chieu": _str_list(phieu.get("tham_chieu")),
        "thieu": _str_list(phieu.get("thieu")),
        "thoi_gian_don_vi": _dedupe(_tg_fields("ky_lich", "don_vi") + _tg_fields("gan_day", "don_vi")),
        "thoi_gian_vi_tri": _dedupe(_tg_fields("ky_lich", "vi_tri") + _tg_day_positions("trong_ngay")
                                    + _tg_day_positions("ca")),
        "thoi_gian_bat_dau": _tg_fields("trong_ngay", "bat_dau"),
        "thoi_gian_ket_thuc": _tg_fields("trong_ngay", "ket_thuc"),
        "thoi_gian_chot": _tg_fields("ngay_ten", "chot"),
        "thoi_gian_ngay_tuan": _tg_fields("ky_lich", "ngay_tuan"),
        "nguong_che_do": _dedupe([""] + _str_list(nguong_cfg.get("che_do"))),
        "chua_hieu_loai": _str_list(khung.get("chua_hieu_loai")),
    }

def _apply_descriptions(schema: Dict[str, Any], ontology_doc: Any) -> Dict[str, Any]:
    """Set a short description on every ticket field (top-level and nested)
    from the single config source, ontology khung.phieu.mo_ta, keyed by
    dotted field path. No description text is typed here: a doc without
    mo_ta simply leaves the fields undescribed."""
    khung = ontology_doc.get("khung") if isinstance(ontology_doc, dict) else {}
    phieu = khung.get("phieu") if isinstance(khung, dict) else {}
    mo_ta = phieu.get("mo_ta") if isinstance(phieu, dict) else {}
    if not isinstance(mo_ta, dict):
        return schema
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    for path, text in mo_ta.items():
        if not isinstance(text, str) or not text.strip():
            continue
        parts = str(path).split(".")
        node: Any = props.get(parts[0])
        for part in parts[1:]:
            if not isinstance(node, dict):
                node = None
                break
            if node.get("type") == "array":
                node = (node.get("items") or {}).get("properties", {}).get(part)
            else:
                node = (node.get("properties") or {}).get(part)
        if isinstance(node, dict):
            node["description"] = text.strip()
    return schema


def build_ticket_schema(tools_doc: Any = None, ontology_doc: Any = None) -> Dict[str, Any]:
    """Build the ticket JSON schema from config docs.

    None arguments read the live configuration through the existing
    readers (tool_selector._doc()/tools(), domain_registry), exactly
    like select_schema.build_select_schema. Passed docs must have the
    tools.yaml / ontology.yaml shapes.
    """
    tools_doc, ontology_doc, live = _resolve_docs(tools_doc, ontology_doc)
    e = _collect_enums(tools_doc, ontology_doc, live)
    _time_enum_keys = {"don_vi": "thoi_gian_don_vi", "vi_tri": "thoi_gian_vi_tri",
                       "bat_dau": "thoi_gian_bat_dau", "ket_thuc": "thoi_gian_ket_thuc",
                       "chot": "thoi_gian_chot", "ngay_tuan": "thoi_gian_ngay_tuan"}
    time_props = {}
    for field in _TIME_FIELDS:
        if field == "kieu":
            time_props[field] = _enum(e["thoi_gian_kieu"])
        elif field in _time_enum_keys:
            time_props[field] = _enum([""] + e[_time_enum_keys[field]])
        else:
            time_props[field] = _string()
    props: Dict[str, Any] = {
        "loai_cau": _enum(e["loai_cau"]),
        "cong_cu": _enum(e["cong_cu"]),
        "chi_so": _string_array(_enum(e["chi_so"])),
        "y_dinh": _enum(e["y_dinh"]),
        "nha_may": _enum(e["nha_may"]),
        "nha_may_nguyen_van": _string(),
        "thoi_gian": _obj(time_props, required=list(_TIME_FIELDS)),
        "doi_tuong": _string_array_items(_obj({"loai": _enum(e["doi_tuong_loai"]), "nguyen_van": _string()}, required=["loai", "nguyen_van"])),
        "pham_vi": _string_array_items(_obj({"khoa": _enum(e["pham_vi_khoa"]), "gia_tri": _enum(e["pham_vi_gia_tri"]), "nguyen_van": _string()}, required=["khoa", "gia_tri", "nguyen_van"])),
        "chia_theo": _string_array(_enum(e["chia_theo"])),
        # dims_mode values are prompt-defined (R3.3), not an ontology catalogue.
        "dims_mode": _enum(["", "add", "replace"]),
        # detail is prompt-defined (R2.1, 4206): True when a follow-up after
        # a serial count asks for the serials themselves. ticket_adapter
        # copies it into the legacy args, hieu_cau keeps it via _KHOA_ARGS,
        # and dem_serial_service lists the rows.
        "detail": {"type": "boolean"},
        "sap_xep": _obj({"chieu": _enum(e["sap_xep_chieu"]), "so_luong_nguyen_van": _string()}, required=["chieu", "so_luong_nguyen_van"]),
        "phep_tinh": _obj({"loai": _enum(e["phep_tinh_loai"]), "muc_tieu_nguyen_van": _string()}, required=["loai", "muc_tieu_nguyen_van"]),
        "hien_thi": _obj({"ten_ma": _enum(e["hien_thi_ten_ma"]), "bieu_do": _enum(e["hien_thi_bieu_do"]), "an_cot": _string_array()}, required=["ten_ma", "bieu_do", "an_cot"]),
        "tham_chieu": _enum(e["tham_chieu"]),
        "thieu": _string_array(_enum(e["thieu"])),
        "nguong": _obj({"che_do": _enum(e["nguong_che_do"]), "nguyen_van": _string_array()}, required=["che_do", "nguyen_van"]),
        "chua_hieu": _string_array_items(_obj({"nguyen_van": _string(), "loai": _enum(e["chua_hieu_loai"])}, required=["nguyen_van", "loai"])),
    }
    return _apply_descriptions(_obj(props, required=list(props)), ontology_doc)


def ticket_enums(tools_doc: Any = None, ontology_doc: Any = None) -> Dict[str, List[str]]:
    """Every ticket enum by key, with the same lists as in the schema
    (including the leading "" where the schema has one)."""
    tools_doc, ontology_doc, live = _resolve_docs(tools_doc, ontology_doc)
    enums = _collect_enums(tools_doc, ontology_doc, live)
    return {key: list(enums[key]) for key in _ENUM_KEYS}


def ticket_stats(schema: Any) -> Dict[str, Any]:
    """Size/shape of a ticket schema: compact JSON chars, or-branch count
    (anyOf + oneOf), optional-field count (properties missing from their
    object's required), maximum container nesting depth (root counts
    as 1), and whether any $ref occurs."""
    text = json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
    stats: Dict[str, Any] = {"chars": len(text), "or_count": 0, "optional_count": 0, "max_depth": 0, "has_ref": False}

    def walk(node: Any, depth: int) -> None:
        if isinstance(node, (dict, list)):
            stats["max_depth"] = max(stats["max_depth"], depth)
        if isinstance(node, dict):
            if "anyOf" in node:
                stats["or_count"] += 1
            if "oneOf" in node:
                stats["or_count"] += 1
            if "$ref" in node:
                stats["has_ref"] = True
            if node.get("type") == "object" and isinstance(node.get("properties"), dict):
                required = set(node.get("required") or [])
                stats["optional_count"] += sum(1 for k in node["properties"] if k not in required)
            for value in node.values():
                walk(value, depth + 1)
        elif isinstance(node, list):
            for value in node:
                walk(value, depth + 1)

    walk(schema, 1)
    return stats

def _fmt_enum(values: Any) -> str:
    """Every enum value, in schema order. A channel without schema
    enforcement needs the full list to choose correctly; a truncated
    list ("+N more") hides values the model may need."""
    shown = ['""' if v == "" else str(v) for v in values]
    return ", ".join(shown)


def _describe_field(field: Any) -> str:
    """One field's shape, read off its own schema node: enum values
    (long enums: count + first 3 in schema order), nested object
    sub-fields, or the plain type. No field or enum list is typed here."""
    if not isinstance(field, dict):
        return "?"
    if "enum" in field:
        values = field["enum"] if isinstance(field["enum"], list) else []
        return "enum(%d): %s" % (len(values), _fmt_enum(values))
    kind = field.get("type")
    if kind == "array":
        items = field.get("items") if isinstance(field.get("items"), dict) else {}
        return "array of " + _describe_field(items)
    if kind == "object":
        props = field.get("properties") if isinstance(field.get("properties"), dict) else {}
        parts: List[str] = []
        others: List[Any] = []
        for name, sub in props.items():
            if isinstance(sub, dict) and "enum" in sub:
                values = sub["enum"] if isinstance(sub["enum"], list) else []
                parts.append("%s enum(%d): %s" % (name, len(values), _fmt_enum(values)))
            else:
                others.append((name, sub.get("type") if isinstance(sub, dict) else None))
        if others:
            if len(others) > 3 and all(t == "string" for _, t in others):
                parts.append("other %d string fields" % len(others))
            else:
                parts.extend("%s: %s" % (name, t or "?") for name, t in others)
        return "object: " + "; ".join(parts) if parts else "object"
    return str(kind or "?")


def _format_header() -> str:
    """Header line of the format description, read from the same config
    source as the field descriptions (ontology khung.phieu.dinh_dang);
    a doc without it leaves the bare ticket name as the header."""
    ontology_doc = _real_ontology_doc()
    khung = ontology_doc.get("khung") if isinstance(ontology_doc, dict) else {}
    phieu = khung.get("phieu") if isinstance(khung, dict) else {}
    text = phieu.get("dinh_dang") if isinstance(phieu, dict) else None
    return text.strip() if isinstance(text, str) and text.strip() else "Ticket:"


def describe_ticket_format(schema: Any = None) -> str:
    """Format description generated by walking the schema (same schema
    the Claude channel enforces, for channels that cannot enforce it).
    One line per top-level field: name, type, enum values. Deterministic:
    same schema gives the same string."""
    if schema is None:
        schema = build_ticket_schema()
    props = schema.get("properties") if isinstance(schema, dict) else {}
    if not isinstance(props, dict):
        props = {}
    lines = [_format_header()]
    for name, field in props.items():
        lines.append("%s: %s" % (name, _describe_field(field)))
    return "\n".join(lines)
