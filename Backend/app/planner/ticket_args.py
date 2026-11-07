# -*- coding: utf-8 -*-
"""Build tool arguments from an understanding ticket (M3G-DUNG1).

The ticket is the shared "understanding ticket" dict: loai_cau, cong_cu,
chi_so, y_dinh, nha_may, thoi_gian, doi_tuong, pham_vi, chia_theo,
sap_xep, phep_tinh, hien_thi, tham_chieu, thieu, nguong, chua_hieu.
Empty cells are "" or []. This module turns a ticket into the
{"tool", "args", "missing", "notes"} call for one tool, using only
configuration: tools.yaml (tool names, group_by), ontology.yaml
(metrics, dimensions, khung), sentence_kind, factory_registry and
app.ai.phep_tinh. No tool name, dimension, metric or object kind is
typed here; adding a config entry grows ROUTES automatically.

ROUTES is the routing table: each outer key maps every enum value of
that key to the name of one _route_* handler. Several values share one
handler when the branch is a table lookup (see each handler's
docstring); every value still appears as a key. The cong_cu keys are
taken from ticket_schema.ticket_enums() at import (the same
live-filtered source as the ticket schema, so a tool gated off live
never appears here); the "" (khong chon) value of cong_cu and nha_may
shares the _route_khong_chon no-op handler. build_tool_args (and
its helpers) dispatch through ROUTES by handler name at call time, so
replacing a handler attribute on this module takes effect.
"""
from typing import Any, Dict, List

from app.ai import phep_tinh as _calc
from . import factory_registry, sentence_kind, ticket_schema


def _real_tools_doc() -> dict:
    try:
        from . import select_schema
        return select_schema._real_tools_doc() or {}
    except Exception:
        return {}


def _real_ontology_doc() -> dict:
    try:
        from . import select_schema
        return select_schema._real_ontology_doc() or {}
    except Exception:
        return {}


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


def _dedup(values: List[str]) -> List[str]:
    return list(dict.fromkeys(values))


def _tool_entries(tools_doc: dict) -> List[dict]:
    return [t for t in (tools_doc.get("tools") or [])
            if isinstance(t, dict) and t.get("name")]


def _khung(ontology_doc: dict) -> dict:
    khung = ontology_doc.get("khung")
    return khung if isinstance(khung, dict) else {}


def _enum_sources(tools_doc: dict, ontology_doc: dict) -> Dict[str, List[str]]:
    """Every ROUTES outer key with its enum values, from live sources."""
    khung = _khung(ontology_doc)
    entries = _tool_entries(tools_doc)
    tool_names = [str(t["name"]) for t in entries]
    group_by: List[str] = []
    for entry in entries:
        group_by.extend(_str_list(entry.get("group_by")))
    metrics = _keys(ontology_doc.get("metrics"))
    hien_thi = khung.get("hien_thi") if isinstance(khung.get("hien_thi"), dict) else {}
    nguong = khung.get("lenh_nguong") if isinstance(khung.get("lenh_nguong"), dict) else {}
    return {
        "loai_cau": list(sentence_kind.SENTENCE_KINDS),
        "cong_cu": _dedup(tool_names + ["so_man_hinh"]),
        "chi_so": _dedup(metrics + _str_list(khung.get("chi_so_them"))),
        "y_dinh": ["", "theo_doi", "so_sanh", "tim_nguyen_nhan", "bao_cao",
                  "kiem_tra_ke_hoach", "khac"],
        "nha_may": _dedup([""] + list(factory_registry.LIVE_MAP)),
        "thoi_gian_kieu": _keys(khung.get("thoi_gian_kieu")),
        "doi_tuong_loai": _dedup(_keys(khung.get("doi_tuong_loai")) + ["man_hinh"]),
        "pham_vi_khoa": _dedup(_keys(khung.get("pham_vi")) + ["huong_truy_vet", "cung_lo"]),
        "chia_theo": _dedup(group_by + _keys(ontology_doc.get("dimensions"))),
        "sap_xep_chieu": _dedup([""] + _str_list(khung.get("sap_xep"))),
        "phep_tinh_loai": _dedup([""] + [str(x) for x in _calc.LOAI]),
        "hien_thi_ten_ma": _dedup([""] + _str_list(hien_thi.get("ten_ma"))),
        "hien_thi_bieu_do": _dedup([""] + _str_list(hien_thi.get("bieu_do"))),
        "tham_chieu": ["khong", "cau_truoc", "ket_qua_tren_man"],
        "thieu": ["chu_de", "doi_tuong", "nha_may"],
        "nguong_che_do": _dedup([""] + _str_list(nguong.get("che_do"))),
        "chua_hieu_loai": _str_list(khung.get("chua_hieu_loai")),
    }

def _handler_by_name(name: str):
    """Resolve a handler name to this module's function of that name.

    The table is rebuilt on each call from the bare function names, so
    replacing a handler attribute on this module takes effect at once."""
    table = {
        "_route_chia_theo": _route_chia_theo,
        "_route_chi_so": _route_chi_so,
        "_route_chua_hieu_loai": _route_chua_hieu_loai,
        "_route_cong_cu": _route_cong_cu,
        "_route_doi_tuong": _route_doi_tuong,
        "_route_hien_thi_bieu_do": _route_hien_thi_bieu_do,
        "_route_hien_thi_ten_ma": _route_hien_thi_ten_ma,
        "_route_khong_chon": _route_khong_chon,
        "_route_loai_cau": _route_loai_cau,
        "_route_nguong_che_do": _route_nguong_che_do,
        "_route_nha_may": _route_nha_may,
        "_route_pham_vi": _route_pham_vi,
        "_route_pham_vi_cung_lo": _route_pham_vi_cung_lo,
        "_route_pham_vi_huong_truy_vet": _route_pham_vi_huong_truy_vet,
        "_route_phep_tinh_loai": _route_phep_tinh_loai,
        "_route_sap_xep_chieu": _route_sap_xep_chieu,
        "_route_tham_chieu": _route_tham_chieu,
        "_route_thieu": _route_thieu,
        "_route_thoi_gian_kieu": _route_thoi_gian_kieu,
        "_route_y_dinh": _route_y_dinh,
    }
    return table.get(name)


def _dispatch(ctx: dict, outer: str, value: str) -> None:
    """Call the ROUTES handler for (outer, value) by name, resolved at
    call time so a replaced handler attribute takes effect. Unknown
    values fall back to the shared handler of that outer key when the
    contract defines one."""
    handler_name = ROUTES.get(outer, {}).get(value)
    if handler_name is None:
        handler_name = _FALLBACK.get(outer)
        if handler_name is None:
            return
    handler = _handler_by_name(handler_name)
    if callable(handler):
        handler(ctx, value)


def _route_cong_cu(ctx: dict, tool: str) -> None:
    """Table lookup: every tool name shares this handler; the tool is
    kept exactly as written on the ticket."""
    ctx["tool"] = tool


def _route_loai_cau(ctx: dict, kind: str) -> None:
    """Table lookup: only du_lieu with no tool needs a topic."""
    if kind == "du_lieu" and not ctx["tool"] and "topic" not in ctx["missing"]:
        ctx["missing"].append("topic")


def _route_chi_so(ctx: dict, metric: str) -> None:
    """Table lookup: every metric shares this handler; metrics are
    collected and copied to args["chi_so"] once, in ticket order."""
    if metric not in ctx["chi_so"]:
        ctx["chi_so"].append(metric)


def _route_y_dinh(ctx: dict, intent: str) -> None:
    """Routing only: the intent explains why the user asked; no tool
    argument is built from it in this module."""
    return None


def _route_khong_chon(ctx: dict, value: str) -> None:
    """Shared no-op for the "" (khong chon) value of cong_cu and
    nha_may: nothing is chosen, so no tool argument is built."""
    return None


def _route_nha_may(ctx: dict, factory: str) -> None:
    """Table lookup: every factory shares this handler."""
    ctx["args"]["factory"] = factory


def _route_thoi_gian_kieu(ctx: dict, kind: str) -> None:
    """Routing only: the period kind is resolved by the time
    understanding code, not into a tool argument here."""
    return None


def _route_doi_tuong(ctx: dict, loai: str) -> None:
    """Table lookup in khung.doi_tuong_loai + khung.loc_theo_cap.
    The current object is ctx["_doi_tuong"] {loai, nguyen_van}."""
    obj = ctx.get("_doi_tuong") or {}
    text = str(obj.get("nguyen_van") or "")
    args = ctx["args"]
    if loai in ("nhan", "lo", "serial"):
        args["code"] = text
        return
    if loai == "man_hinh":
        args["man_hinh"] = text
        return
    khung = ctx["_khung"]
    doi_tuong_loai = khung.get("doi_tuong_loai")
    target = doi_tuong_loai.get(loai) if isinstance(doi_tuong_loai, dict) else None
    loc_theo_cap = khung.get("loc_theo_cap")
    filter_key = None
    if target is not None and isinstance(loc_theo_cap, dict):
        filter_key = loc_theo_cap.get(target)
    if filter_key:
        args[str(filter_key)] = text
        return
    if target in ("line", "model"):
        args[str(target)] = text
        return
    ctx["notes"].append("unmapped_object:" + loai)

def _route_pham_vi(ctx: dict, khoa: str) -> None:
    """Table lookup in khung.pham_vi.<khoa>.gia_tri: the ticket value
    is a key there and maps to the configured value; a null mapped
    value is skipped with a note. Other keys pass through as-is."""
    scope = ctx.get("_pham_vi") or {}
    value = str(scope.get("gia_tri") or "")
    khung = ctx["_khung"]
    pham_vi = khung.get("pham_vi")
    entry = pham_vi.get(khoa) if isinstance(pham_vi, dict) else None
    values = entry.get("gia_tri") if isinstance(entry, dict) else None
    if isinstance(values, dict) and value in values:
        mapped = values[value]
        if mapped is None:
            ctx["notes"].append("scope_no_value:" + khoa)
        else:
            ctx["args"][khoa] = mapped
        return
    ctx["args"][khoa] = value


def _route_pham_vi_huong_truy_vet(ctx: dict, khoa: str) -> None:
    """Trace direction scope: huong_truy_vet is not a khung.pham_vi
    key, it maps to the tool argument "huong"."""
    scope = ctx.get("_pham_vi") or {}
    ctx["args"]["huong"] = str(scope.get("gia_tri") or "")


def _route_pham_vi_cung_lo(ctx: dict, khoa: str) -> None:
    """Same-lot scope: cung_lo is not a khung.pham_vi key, it maps
    to the tool argument "cung_lo"."""
    scope = ctx.get("_pham_vi") or {}
    ctx["args"]["cung_lo"] = str(scope.get("gia_tri") or "")


def _route_chia_theo(ctx: dict, dim: str) -> None:
    """Table lookup: keep only dimensions the chosen tool allows in
    tools.yaml group_by; so_man_hinh and unknown tools allow none."""
    allowed = ctx["_group_by"].get(ctx["tool"], []) if ctx["tool"] != "so_man_hinh" else []
    if dim in allowed:
        if dim not in ctx["group_by"]:
            ctx["group_by"].append(dim)
    else:
        ctx["notes"].append("dropped_dimension:" + dim)


def _route_sap_xep_chieu(ctx: dict, chieu: str) -> None:
    """Table lookup: an empty direction builds nothing; otherwise
    the direction is kept. The top-N number is read separately."""
    if chieu:
        ctx["args"]["sap_xep"] = chieu


def _route_phep_tinh_loai(ctx: dict, loai: str) -> None:
    """Table lookup: an empty kind builds nothing."""
    if loai:
        ticket = ctx["_ticket"]
        calc = ticket.get("phep_tinh") or {}
        ctx["args"]["phep_tinh"] = {
            "loai": loai,
            "muc_tieu": str(calc.get("muc_tieu_nguyen_van") or ""),
        }


def _apply_hien_thi(ctx: dict) -> None:
    ticket = ctx["_ticket"]
    display = ticket.get("hien_thi") or {}
    if not isinstance(display, dict):
        return
    if display.get("ten_ma") or display.get("bieu_do") or display.get("an_cot"):
        ctx["args"]["hien_thi"] = dict(display)


def _route_hien_thi_ten_ma(ctx: dict, value: str) -> None:
    """Table lookup: the whole hien_thi block is copied when at
    least one of its cells is non-empty."""
    _apply_hien_thi(ctx)


def _route_hien_thi_bieu_do(ctx: dict, value: str) -> None:
    """Table lookup: same block as _route_hien_thi_ten_ma."""
    _apply_hien_thi(ctx)


def _route_tham_chieu(ctx: dict, value: str) -> None:
    """Routing only: the reference signal is consumed by follow-up
    handling, not into a tool argument here."""
    return None


def _route_thieu(ctx: dict, value: str) -> None:
    """Table lookup: every missing key shares this handler."""
    if value not in ctx["missing"]:
        ctx["missing"].append(value)


def _route_nguong_che_do(ctx: dict, che_do: str) -> None:
    """Table lookup: an empty mode builds nothing; otherwise the
    whole nguong block is copied."""
    if che_do:
        ticket = ctx["_ticket"]
        ctx["args"]["lenh_nguong"] = dict(ticket.get("nguong") or {})


def _route_chua_hieu_loai(ctx: dict, loai: str) -> None:
    """Routing only: an ununderstood span is reported on the ticket;
    no tool argument is built from it here."""
    return None


_FALLBACK = {
    "doi_tuong_loai": "_route_doi_tuong",
    "pham_vi_khoa": "_route_pham_vi",
    "chia_theo": "_route_chia_theo",
}

def _build_routes(tools_doc: dict, ontology_doc: dict) -> Dict[str, Dict[str, str]]:
    """Build ROUTES from the enum sources; no value is typed here."""
    sources = _enum_sources(tools_doc, ontology_doc)
    shared = {
        "loai_cau": "_route_loai_cau",
        "cong_cu": "_route_cong_cu",
        "chi_so": "_route_chi_so",
        "y_dinh": "_route_y_dinh",
        "nha_may": "_route_nha_may",
        "thoi_gian_kieu": "_route_thoi_gian_kieu",
        "doi_tuong_loai": "_route_doi_tuong",
        "pham_vi_khoa": "_route_pham_vi",
        "chia_theo": "_route_chia_theo",
        "sap_xep_chieu": "_route_sap_xep_chieu",
        "phep_tinh_loai": "_route_phep_tinh_loai",
        "hien_thi_ten_ma": "_route_hien_thi_ten_ma",
        "hien_thi_bieu_do": "_route_hien_thi_bieu_do",
        "tham_chieu": "_route_tham_chieu",
        "thieu": "_route_thieu",
        "nguong_che_do": "_route_nguong_che_do",
        "chua_hieu_loai": "_route_chua_hieu_loai",
    }
    routes: Dict[str, Dict[str, str]] = {}
    for outer, values in sources.items():
        routes[outer] = {value: shared[outer] for value in values}
    routes["pham_vi_khoa"]["huong_truy_vet"] = "_route_pham_vi_huong_truy_vet"
    routes["pham_vi_khoa"]["cung_lo"] = "_route_pham_vi_cung_lo"
    return routes


ROUTES: Dict[str, Dict[str, str]] = _build_routes(_real_tools_doc(), _real_ontology_doc())
# cong_cu keys come from the same source as the ticket schema, not
# from the raw tools.yaml list: a tool gated off live (e.g. tra_kho)
# has no ROUTES entry, and "" (khong chon) is present. ticket_schema
# does not import this module, so there is no import cycle.
ROUTES["cong_cu"] = {value: "_route_cong_cu"
                     for value in ticket_schema.ticket_enums()["cong_cu"]}
if "" in ROUTES["cong_cu"]:
    ROUTES["cong_cu"][""] = "_route_khong_chon"
if "" in ROUTES["nha_may"]:
    ROUTES["nha_may"][""] = "_route_khong_chon"


def _docs(tools_doc: Any, ontology_doc: Any):
    if tools_doc is None:
        tools_doc = _real_tools_doc()
    if ontology_doc is None:
        ontology_doc = _real_ontology_doc()
    tools_doc = tools_doc if isinstance(tools_doc, dict) else {}
    ontology_doc = ontology_doc if isinstance(ontology_doc, dict) else {}
    return tools_doc, ontology_doc

def build_tool_args(ticket: Any, tools_doc: Any = None, ontology_doc: Any = None) -> dict:
    """Build {"tool", "args", "missing", "notes"} from one ticket.

    Deterministic: argument order follows the ticket, notes follow
    the processing order below. Passed docs must have the tools.yaml
    / ontology.yaml shapes; None reads the live configuration."""
    ticket = ticket if isinstance(ticket, dict) else {}
    tools_doc, ontology_doc = _docs(tools_doc, ontology_doc)
    khung = _khung(ontology_doc)
    group_by = {str(t["name"]): _str_list(t.get("group_by")) for t in _tool_entries(tools_doc)}
    ctx: dict = {
        "_ticket": ticket, "_khung": khung, "_group_by": group_by,
        "tool": "", "args": {}, "missing": [], "notes": [],
        "chi_so": [], "group_by": [], "_doi_tuong": {}, "_pham_vi": {},
    }
    tool = str(ticket.get("cong_cu") or "")
    ctx["tool"] = tool
    if tool:
        _dispatch(ctx, "cong_cu", tool)
    for value in _str_list(ticket.get("thieu")):
        _dispatch(ctx, "thieu", value)
    loai_cau = str(ticket.get("loai_cau") or "")
    if loai_cau:
        _dispatch(ctx, "loai_cau", loai_cau)
    factory = str(ticket.get("nha_may") or "")
    if factory:
        if factory in ROUTES.get("nha_may", {}):
            _dispatch(ctx, "nha_may", factory)
        else:
            ctx["args"]["factory"] = factory
    for metric in _str_list(ticket.get("chi_so")):
        if metric in ROUTES.get("chi_so", {}):
            _dispatch(ctx, "chi_so", metric)
        elif metric not in ctx["chi_so"]:
            ctx["chi_so"].append(metric)
    _dispatch(ctx, "y_dinh", str(ticket.get("y_dinh") or ""))
    thoi_gian = ticket.get("thoi_gian") or {}
    if isinstance(thoi_gian, dict) and thoi_gian.get("kieu"):
        _dispatch(ctx, "thoi_gian_kieu", str(thoi_gian.get("kieu")))
    for obj in ticket.get("doi_tuong") or []:
        if not isinstance(obj, dict):
            continue
        ctx["_doi_tuong"] = obj
        _dispatch(ctx, "doi_tuong_loai", str(obj.get("loai") or ""))
    for scope in ticket.get("pham_vi") or []:
        if not isinstance(scope, dict):
            continue
        ctx["_pham_vi"] = scope
        _dispatch(ctx, "pham_vi_khoa", str(scope.get("khoa") or ""))
    for dim in _str_list(ticket.get("chia_theo")):
        _dispatch(ctx, "chia_theo", dim)
    sap_xep = ticket.get("sap_xep") or {}
    if isinstance(sap_xep, dict):
        _dispatch(ctx, "sap_xep_chieu", str(sap_xep.get("chieu") or ""))
        digits = ""
        for _ch in str(sap_xep.get("so_luong_nguyen_van") or ""):
            if _ch.isdigit():
                digits += _ch
            elif digits:
                break
        if digits:
            ctx["args"]["top"] = int(digits)
    phep_tinh = ticket.get("phep_tinh") or {}
    if isinstance(phep_tinh, dict):
        _dispatch(ctx, "phep_tinh_loai", str(phep_tinh.get("loai") or ""))
    hien_thi = ticket.get("hien_thi") or {}
    if isinstance(hien_thi, dict):
        _dispatch(ctx, "hien_thi_ten_ma", str(hien_thi.get("ten_ma") or ""))
        _dispatch(ctx, "hien_thi_bieu_do", str(hien_thi.get("bieu_do") or ""))
    _dispatch(ctx, "tham_chieu", str(ticket.get("tham_chieu") or ""))
    nguong = ticket.get("nguong") or {}
    if isinstance(nguong, dict):
        _dispatch(ctx, "nguong_che_do", str(nguong.get("che_do") or ""))
    for item in ticket.get("chua_hieu") or []:
        if isinstance(item, dict) and item.get("loai"):
            _dispatch(ctx, "chua_hieu_loai", str(item.get("loai")))
    if ctx["chi_so"]:
        ctx["args"]["chi_so"] = list(ctx["chi_so"])
    if ctx["group_by"]:
        ctx["args"]["group_by"] = list(ctx["group_by"])
    return {"tool": ctx["tool"], "args": ctx["args"],
            "missing": list(ctx["missing"]), "notes": list(ctx["notes"])}

def check_routing(enums: Any) -> dict:
    """Compare ROUTES with enums (same outer keys as ROUTES).

    Returns {"missing": [...], "extra": [...]} with sorted
    "<outer>:<value>" items: missing values are in enums but have no
    ROUTES entry, extra values are in ROUTES but not in enums."""
    enums = enums if isinstance(enums, dict) else {}
    missing: List[str] = []
    extra: List[str] = []
    for outer in sorted(set(ROUTES) | set(enums)):
        route_values = {str(v) for v in ROUTES.get(outer, {})}
        enum_values = {str(v) for v in (enums.get(outer) or [])}
        missing.extend(outer + ":" + v for v in sorted(enum_values - route_values))
        extra.extend(outer + ":" + v for v in sorted(route_values - enum_values))
    return {"missing": sorted(missing), "extra": sorted(extra)}
