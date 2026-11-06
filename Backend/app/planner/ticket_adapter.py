"""Adapter from the unified understanding ticket to the legacy select shape.

The ticket (ticket_schema.build_ticket_schema, SCHEMA-TONG-0611) is the one
flat contract the LLM fills in spec mode: every field present, one type per
field, empty shown as "" or []. The rest of the selector still reads the
PR-SCHEMA shape {loai_cau, tool, args, missing, phep_tinh, khung}, so this
module converts one into the other deterministically:

- loai_cau / tool / missing / phep_tinh are carried or renamed;
- args are rebuilt from the ticket plus tools.yaml (the tool's allowed
  group_by, the common arg keys and the per-tool extras), never copied
  blindly, so a ticket can never smuggle another tool's argument;
- khung is rebuilt field by field into the frame shape hieu_cau validates.

Scope keys that only exist on the ticket (huong_truy_vet, cung_lo) have no
legacy frame slot; the trace direction is re-derived from the question by
the existing rule path, so they are dropped here on purpose.
"""
from typing import Any, Dict, List, Optional

_TICKET_MARKERS = ("cong_cu", "chi_so", "doi_tuong", "pham_vi")
_THIEU_TO_MISSING = {"nha_may": "factory", "chu_de": "topic"}


def _first_number_text(text: str) -> str:
    """First run of digits in text, keeping one decimal separator
    ('.' or ','); '' when the text carries no digits."""
    out: List[str] = []
    seen_sep = False
    for ch in text:
        if ch.isdigit():
            out.append(ch)
        elif ch in ".," and out and not seen_sep:
            out.append(ch)
            seen_sep = True
        elif out:
            break
    return "".join(out).rstrip(".,")


def is_ticket(obj: Any) -> bool:
    """True for a raw ticket: it has loai_cau plus ticket-only fields and
    none of the legacy shape's tool/kind keys."""
    if not isinstance(obj, dict):
        return False
    if "tool" in obj or "kind" in obj:
        return False
    if not isinstance(obj.get("loai_cau"), str):
        return False
    return any(k in obj for k in _TICKET_MARKERS)


def _str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _str_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [x for x in value if isinstance(x, str) and x]
    return []


def _tools_doc() -> dict:
    try:
        from . import tool_selector
        return tool_selector._doc() or {}
    except Exception:
        return {}


def _ontology_doc() -> dict:
    try:
        from .domain_registry import get_registry
        return get_registry()._doc or {}
    except Exception:
        return {}


def _allowed_arg_keys(tools_doc: dict, tool_name: str) -> set:
    keys = set((tools_doc.get("common_args") or {}).keys())
    for tool in tools_doc.get("tools") or []:
        if isinstance(tool, dict) and tool.get("name") == tool_name:
            keys.update((tool.get("extra") or {}).keys())
    keys.add("group_by")
    return keys


_MOC_FIELDS = ("don_vi", "vi_tri", "so_nguyen_van", "ngay_nguyen_van",
               "thang_nguyen_van", "nam_nguyen_van")


def _legacy_thoi_gian(thoi_gian: dict) -> Dict[str, Any]:
    """Rebuild the legacy time frame from the ticket's flat time fields.

    The legacy frame nests three things the flat ticket cannot nest:
    trong_ngay/ca carry ngay as {vi_tri}; tu_moc_den_nay carries its
    start point as a moc sub-frame built from the flat descriptor
    fields; khoang carries tu/den as ngay_ten sub-frames built from
    tu_nguyen_van/den_nguyen_van. A field left flat where the kind does
    not own it makes hieu_cau drop the whole thoi_gian, so fields are
    moved into the sub-frames, not copied. A ky_lich moc has no verbatim
    of its own on the ticket, so it borrows the whole phrase (still a
    substring of the question, which is what the checker requires)."""
    tg = {k: v for k, v in thoi_gian.items() if isinstance(v, str) and v}
    kieu = tg.get("kieu", "")
    if kieu in ("trong_ngay", "ca") and tg.get("vi_tri"):
        tg["ngay"] = {"vi_tri": tg.pop("vi_tri")}
    elif kieu == "tu_moc_den_nay":
        moc: Dict[str, Any] = {}
        if any(tg.get(k) for k in ("ngay_nguyen_van", "thang_nguyen_van", "nam_nguyen_van")):
            moc["kieu"] = "ngay_ten"
            moc["nguyen_van"] = (tg.get("ngay_nguyen_van") or tg.get("thang_nguyen_van")
                                 or tg.get("nam_nguyen_van") or "")
            for k in ("ngay_nguyen_van", "thang_nguyen_van", "nam_nguyen_van"):
                if tg.get(k):
                    moc[k] = tg[k]
        elif tg.get("don_vi") or tg.get("vi_tri"):
            moc["kieu"] = "ky_lich"
            moc["nguyen_van"] = tg.get("nguyen_van", "")
            for k in ("don_vi", "vi_tri", "so_nguyen_van"):
                if tg.get(k):
                    moc[k] = tg[k]
        if moc:
            tg["moc"] = moc
            for k in _MOC_FIELDS:
                tg.pop(k, None)
    elif kieu == "khoang":
        for side in ("tu", "den"):
            text = tg.pop(side + "_nguyen_van", "")
            if text:
                sub: Dict[str, Any] = {"kieu": "ngay_ten", "nguyen_van": text}
                if any(ch.isdigit() for ch in text):
                    sub["ngay_nguyen_van"] = text
                else:
                    sub["thang_nguyen_van"] = text
                tg[side] = sub
    return tg


def _build_args(ticket: dict, tools_doc: dict, ontology_doc: dict) -> Dict[str, Any]:
    tool_name = _str(ticket.get("cong_cu"))
    allowed = _allowed_arg_keys(tools_doc, tool_name)
    khung = ontology_doc.get("khung") if isinstance(ontology_doc.get("khung"), dict) else {}
    loai_map = khung.get("doi_tuong_loai") if isinstance(khung.get("doi_tuong_loai"), dict) else {}
    loc_map = khung.get("loc_theo_cap") if isinstance(khung.get("loc_theo_cap"), dict) else {}
    args: Dict[str, Any] = {}
    factory = _str(ticket.get("nha_may"))
    if factory and "factory" in allowed:
        args["factory"] = factory
    for item in ticket.get("doi_tuong") or []:
        if not isinstance(item, dict):
            continue
        loai, nguyen_van = _str(item.get("loai")), _str(item.get("nguyen_van"))
        if not nguyen_van:
            continue
        if loai in ("nhan", "lo", "serial"):
            continue  # codes are re-read from the question by the rule path
        dest = loai_map.get(loai)
        key = None
        if isinstance(dest, str):
            # The legacy arg key is the destination field itself (line,
            # model), its bare form (equipment_id -> equipment) or, last,
            # the MES filter key from loc_theo_cap when that is an arg key.
            candidates = [dest, dest.removesuffix("_id"), dest.removesuffix("_code"),
                          loc_map.get(dest)]
            for cand in candidates:
                if isinstance(cand, str) and cand in allowed:
                    key = cand
                    break
        if key:
            args[key] = nguyen_van
    group_by: List[str] = []
    tool_entry = next((t for t in tools_doc.get("tools") or []
                       if isinstance(t, dict) and t.get("name") == tool_name), {})
    tool_dims = tool_entry.get("group_by") or []
    for dim in _str_list(ticket.get("chia_theo")):
        if dim in tool_dims and dim not in group_by:
            group_by.append(dim)
    if group_by:
        args["group_by"] = group_by
    sap_xep = ticket.get("sap_xep") if isinstance(ticket.get("sap_xep"), dict) else {}
    num = _first_number_text(_str(sap_xep.get("so_luong_nguyen_van")))
    if num and "top" in allowed:
        args["top"] = int(float(num.replace(",", ".")))
    return args


def _build_frame(ticket: dict, ontology_doc: dict) -> Dict[str, Any]:
    khung_cfg = ontology_doc.get("khung") if isinstance(ontology_doc.get("khung"), dict) else {}
    scope_keys = set((khung_cfg.get("pham_vi") or {}).keys())
    frame: Dict[str, Any] = {}
    chi_so = _str_list(ticket.get("chi_so"))
    if chi_so:
        frame["chi_so"] = chi_so
    chia_theo = _str_list(ticket.get("chia_theo"))
    if chia_theo:
        frame["chieu"] = chia_theo
    thoi_gian = ticket.get("thoi_gian") if isinstance(ticket.get("thoi_gian"), dict) else {}
    if _str(thoi_gian.get("nguyen_van")):
        frame["cum_ky_nguyen_van"] = _str(thoi_gian.get("nguyen_van"))
    if _str(ticket.get("nha_may_nguyen_van")):
        frame["nha_may_nguyen_van"] = _str(ticket.get("nha_may_nguyen_van"))
    if _str(ticket.get("tham_chieu")) in ("cau_truoc", "ket_qua_tren_man"):
        frame["tham_chieu_cau_truoc"] = True
    doi_tuong = [{"nguyen_van": _str(i.get("nguyen_van")), "loai": _str(i.get("loai"))}
                 for i in (ticket.get("doi_tuong") or []) if isinstance(i, dict)]
    if doi_tuong:
        frame["doi_tuong"] = doi_tuong
    pham_vi: Dict[str, Any] = {}
    for item in ticket.get("pham_vi") or []:
        if not isinstance(item, dict):
            continue
        khoa = _str(item.get("khoa"))
        if khoa in scope_keys:
            pham_vi[khoa] = {"gia_tri": _str(item.get("gia_tri")),
                             "nguyen_van": _str(item.get("nguyen_van"))}
    if pham_vi:
        frame["pham_vi"] = pham_vi
    hien_thi = ticket.get("hien_thi") if isinstance(ticket.get("hien_thi"), dict) else {}
    if _str(hien_thi.get("ten_ma")) or _str(hien_thi.get("bieu_do")) or _str_list(hien_thi.get("an_cot")):
        frame["hien_thi"] = {"ten_ma": _str(hien_thi.get("ten_ma")),
                              "bieu_do": _str(hien_thi.get("bieu_do")),
                              "cot": [], "an_cot": _str_list(hien_thi.get("an_cot"))}
    sap_xep = ticket.get("sap_xep") if isinstance(ticket.get("sap_xep"), dict) else {}
    if _str(sap_xep.get("chieu")):
        frame["sap_xep"] = {"chieu": _str(sap_xep.get("chieu")),
                             "nguyen_van": _str(sap_xep.get("so_luong_nguyen_van"))}
    nguong = ticket.get("nguong") if isinstance(ticket.get("nguong"), dict) else {}
    if _str(nguong.get("che_do")):
        parts = _str_list(nguong.get("nguyen_van"))
        frame["lenh_nguong"] = {"che_do": _str(nguong.get("che_do")),
                                 "nguyen_van": " ".join(parts),
                                 "nguong": [{"nguyen_van": p} for p in parts]}
    chua_hieu = [{"nguyen_van": _str(i.get("nguyen_van")), "loai": _str(i.get("loai"))}
                 for i in (ticket.get("chua_hieu") or []) if isinstance(i, dict)]
    if chua_hieu:
        frame["chua_hieu"] = chua_hieu
    tg = _legacy_thoi_gian(thoi_gian)
    if tg:
        frame["thoi_gian"] = tg
    return frame


def to_legacy_obj(ticket: dict, tools_doc: Optional[dict] = None,
                  ontology_doc: Optional[dict] = None) -> Dict[str, Any]:
    """Convert one ticket into the PR-SCHEMA select shape. A ticket whose
    loai_cau is unknown to sentence_kind passes through unchanged, so the
    existing validator rejects it exactly like a bad legacy answer."""
    from .sentence_kind import resolve_sentence_kind
    if resolve_sentence_kind(ticket.get("loai_cau")) is None:
        return ticket
    tools_doc = _tools_doc() if tools_doc is None else tools_doc
    ontology_doc = _ontology_doc() if ontology_doc is None else ontology_doc
    out: Dict[str, Any] = {"loai_cau": _str(ticket.get("loai_cau"))}
    tool_name = _str(ticket.get("cong_cu"))
    out["tool"] = tool_name or None
    out["args"] = _build_args(ticket, tools_doc, ontology_doc) if tool_name else None
    missing: List[str] = []
    for item in _str_list(ticket.get("thieu")):
        mapped = _THIEU_TO_MISSING.get(item)
        if mapped and mapped not in missing:
            missing.append(mapped)
    if out["loai_cau"] == "du_lieu" and not tool_name and "topic" not in missing:
        missing.append("topic")
    out["missing"] = missing
    phep_tinh = ticket.get("phep_tinh") if isinstance(ticket.get("phep_tinh"), dict) else {}
    if _str(phep_tinh.get("loai")):
        num = _first_number_text(_str(phep_tinh.get("muc_tieu_nguyen_van")))
        out["phep_tinh"] = {"loai": _str(phep_tinh.get("loai")), "cot": "",
                             "dong": [],
                             "muc_tieu": float(num.replace(",", ".")) if num else None}
    out["khung"] = _build_frame(ticket, ontology_doc)
    return out

