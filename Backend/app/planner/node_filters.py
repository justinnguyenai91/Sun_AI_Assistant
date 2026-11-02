from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional, Tuple

from app.adapters import auth_plan as _ap_kb  # BAI 54 v5b (R4): LOI_KHAI_BAO propagates
from app.ai import khung_tra_loi as ktl

logger = logging.getLogger(__name__)

DEM_G3: Dict[str, int] = {
    "khong_khung": 0,
    "chua_loc": 0,
    "duong_cu": 0,
    "duong_moi": 0,
    "bong": 0,
}


def _ontology_path() -> str:
    return os.path.join(os.path.dirname(__file__), "..", "config", "ontology.yaml")


def _ontology_khung() -> Dict[str, Any]:
    """The frame section of the ontology, from the registry when available."""
    try:
        from app.planner.domain_registry import get_registry

        doc = getattr(get_registry(), "_doc", None) or {}
        khung = doc.get("khung") if isinstance(doc, dict) else None
        if isinstance(khung, dict) and khung:
            return khung
    except Exception:
        pass
    try:
        from app.yaml_chat import nap_chat

        with open(_ontology_path(), encoding="utf-8") as handle:
            doc = nap_chat(handle) or {}
    except OSError:
        return {}
    khung = doc.get("khung") if isinstance(doc, dict) else None
    return khung if isinstance(khung, dict) else {}


def load_filter_keys() -> Dict[str, Optional[str]]:
    """Filter key per node type, from configuration (None = no key below)."""
    raw = _ontology_khung().get("loc_theo_cap")
    if not isinstance(raw, dict):
        return {}
    return {str(k): (v if isinstance(v, str) and v else None) for k, v in raw.items()}


def load_frame_mapping() -> Dict[str, Optional[str]]:
    """Frame kind per node type, from the ontology frame section."""
    raw = _ontology_khung().get("doi_tuong_loai")
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, Optional[str]] = {}
    for kind, value in raw.items():
        if isinstance(value, (list, tuple)):
            out[str(kind)] = str(value[0]) if value else None
        elif isinstance(value, str) and value:
            out[str(kind)] = value
        else:
            out[str(kind)] = None
    return out


def load_b() -> Dict[str, Any]:
    """The model object the resolver expects, with the frame mapping attached."""
    from app.dw import mo_hinh_mien

    model = mo_hinh_mien.nap_b()
    if not isinstance(model, dict):
        return {"doi_tuong_loai": load_frame_mapping()}
    out = dict(model)
    out["doi_tuong_loai"] = load_frame_mapping()
    return out


_HQ_CACHE: Optional[Tuple[str, Tuple[str, ...]]] = None


def headquarters() -> Tuple[str, Tuple[str, ...]]:
    """(headquarters code, headquarters names) of B, cached after the first successful load.

    A failed load is not cached and yields ("", ()): no element can then match a headquarters name.
    Moved here from hieu_cau (MUSE-51-T1): B access and B name comparison belong with the
    other B loading in this module, and the name comparison itself uses the single
    normalizer of the domain model.
    """
    global _HQ_CACHE
    if _HQ_CACHE is not None:
        return _HQ_CACHE
    try:
        from app.dw import mo_hinh_mien

        b = mo_hinh_mien.nap_b()
        hq = b.get("hq") if isinstance(b, dict) else None
        if not isinstance(hq, dict):
            return "", ()
        names: List[str] = []
        for key in ("ten_vi", "ten_en", "ten_ko"):
            value = hq.get(key)
            names.extend(str(x) for x in value if isinstance(value, list))
        code = hq.get("ma")
        out = (code if isinstance(code, str) and code else "", tuple(names))
    except Exception:
        logger.exception("[NodeFilters] could not read the headquarters entry of the domain model")
        return "", ()
    _HQ_CACHE = out
    return out


def is_headquarters_name(verbatim: str, names: Tuple[str, ...]) -> bool:
    """True when the verbatim element is a headquarters name of B.

    The comparison is the domain model's single name comparison in its
    diacritic-insensitive form, so a headquarters name typed without
    diacritics still matches; this module builds no normalizer of its own.
    """
    if not names:
        return False
    from app.dw.mo_hinh_mien import ten_chuan

    return any(ten_chuan(verbatim, strip_diacritics=True) == ten_chuan(name, strip_diacritics=True) for name in names)


async def load_indexes(factory: str, extra_factories: Any = ()) -> Dict[str, Any]:
    """Knowledge-graph indexes for one factory plus permitted others.

    A missing index for the sentence factory propagates, so the caller
    falls back to the old path; a missing index for another factory is
    simply not offered, never a reason to lose the sentence factory.
    """
    from app.adapters import dw_reader

    indexes: Dict[str, Any] = {factory: await dw_reader.kg_index(factory)}
    for other in (extra_factories or []):
        if not isinstance(other, str) or not other or other in indexes:
            continue
        try:
            indexes[other] = await dw_reader.kg_index(other)
        except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): declaration errors propagate, never swallowed
            raise
        except Exception:
            continue
    return indexes


def _cfg_filter_keys(cfg: Any) -> Dict[str, Optional[str]]:
    if isinstance(cfg, dict):
        for key in ("filter_keys", "loc_theo_cap"):
            raw = cfg.get(key)
            if isinstance(raw, dict) and raw:
                return {str(k): (v if isinstance(v, str) and v else None) for k, v in raw.items()}
        if cfg and all(isinstance(v, (str, type(None))) for v in cfg.values()):
            return {str(k): (v if isinstance(v, str) and v else None) for k, v in cfg.items()}
    return load_filter_keys()


def _cfg_value(cfg: Any, *names: str) -> Any:
    if not isinstance(cfg, dict):
        return None
    for name in names:
        if cfg.get(name) is not None:
            return cfg.get(name)
    return None


def _type_aliases(cfg: Any) -> Dict[str, str]:
    """Both spellings of a node type, from the model configuration."""
    model = cfg.get("b") if isinstance(cfg, dict) else None
    mapping = (model or {}).get("kg") or {}
    names = mapping.get("ten_loai_kg") if isinstance(mapping, dict) else None
    out: Dict[str, str] = {}
    if isinstance(names, dict):
        for level_name, kg_name in names.items():
            if isinstance(level_name, str) and isinstance(kg_name, str):
                out[level_name] = kg_name
                out[kg_name] = level_name
    return out


def _filter_key(node_type: Any, filter_keys: Dict[str, Optional[str]], aliases: Dict[str, str]) -> Optional[str]:
    if not isinstance(node_type, str) or not node_type:
        return None
    if node_type in filter_keys:
        return filter_keys[node_type]
    alias = aliases.get(node_type)
    if alias is not None and alias in filter_keys:
        return filter_keys[alias]
    return None


def _frame_kind(node_type: Any, cfg: Any) -> Optional[str]:
    mapping = _cfg_value(cfg, "doi_tuong_loai")
    if not isinstance(mapping, dict):
        model = cfg.get("b") if isinstance(cfg, dict) else None
        mapping = (model or {}).get("doi_tuong_loai")
    if isinstance(mapping, dict):
        for kind, value in mapping.items():
            values = value if isinstance(value, (list, tuple)) else [value]
            if node_type in values:
                return str(kind)
    return None


def _label(node_type: Any, cfg: Any, locale: Any) -> str:
    from app.planner import thuc_the as tt

    kind = _frame_kind(node_type, cfg)
    if kind is not None:
        return tt.ten_loai(kind, locale)
    return str(node_type)


def _dimension(filter_key: str) -> str:
    suffix = "Code"
    if filter_key.endswith(suffix):
        return filter_key[: -len(suffix)]
    return filter_key


def _multi_line_key(multi: Dict[str, List[str]], group_by: Any, cfg: Any) -> Optional[str]:
    """The only key that may become a multi-line result.

    When the caller declares the multi-line filter key (the app path
    sets it from the configured line filter key), only that key may
    produce a multi-line result: a tool grouping by equipment, or by
    nothing known, must not turn machine, process, or any other
    multi-code key into lines. Other multi-code keys stay in ``ma_go``
    for the caller, which routes machines through the shared machine
    block and asks again for the rest. Without a declared key, the
    legacy dimension rule applies: a key whose dimension the tool
    groups by, or the sole key when no dimensions are known.
    """
    explicit = _cfg_value(cfg, "multi_line_filter_key")
    if isinstance(explicit, str) and explicit:
        return explicit if explicit in multi else None
    dimensions = {str(g) for g in (group_by or []) if isinstance(g, str)}
    if not dimensions:
        if len(multi) == 1:
            return next(iter(multi))
        return None
    candidates = [key for key in multi if _dimension(key) in dimensions]
    if len(candidates) == 1:
        return candidates[0]
    if candidates:
        return max(candidates, key=lambda key: len(multi[key]))
    return None



def to_filters(result: Any, cfg: Any = None) -> Dict[str, Any]:
    """Resolver output -> the same shape the old code path returns.

    ``cfg`` carries the filter-key configuration, the tool dimensions,
    the locale and the factory display name, each under the names the
    caller uses (``filter_keys`` or ``loc_theo_cap``, ``group_by``,
    ``locale``, ``factory_name``). Leaves of a resolved node become
    filter entries keyed by the leaf node type. A leaf type with no
    filter key below makes the whole sentence fall back, reported as
    ``fallback`` with reason ``chua_loc``; ambiguous and other-factory
    items become the same ask-again tuples the old path returns; items
    still unresolved are passed through under ``not_found`` for the
    catalogue step, which the caller runs before anything reaches the
    planner. Only two or more line codes are additionally reported as
    ``nhieu_line``; other multi-code keys stay in ``ma_go`` for the
    caller (shared machine block, or ask-again), and are never
    rewritten as lines. The caller fills the multi-line catalogue and
    primary-key fields with the old helpers and rewrites the tool
    dimensions with the shared helper.
    """
    if not isinstance(result, dict):
        return {"fallback": "chua_loc"}
    locale = _cfg_value(cfg, "locale") or "vi"
    factory_name = _cfg_value(cfg, "factory_name") or ""
    filter_keys = _cfg_filter_keys(cfg)
    aliases = _type_aliases(cfg)
    group_by = _cfg_value(cfg, "group_by")
    ambiguous = result.get("ambiguous") if isinstance(result.get("ambiguous"), list) else []
    if ambiguous:
        first = ambiguous[0] if isinstance(ambiguous[0], dict) else {}
        candidates = first.get("candidates") if isinstance(first.get("candidates"), list) else []
        choices = []
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            key = _filter_key(candidate.get("node_type"), filter_keys, aliases)
            code = str(candidate.get("code") or "")
            if not code:
                continue
            label = _label(candidate.get("node_type"), cfg, locale)
            choices.append({"value": ("%s=%s" % (key, code)) if key else code,
                            "label": "%s (%s)" % (code, label),
                            "group": _label(candidate.get("node_type"), cfg, True)})
        if choices:
            from app.planner.ten_goi_map import rut_gon_dong

            text = str(first.get("nguyen_van") or "")
            kinds = ", ".join(dict.fromkeys(c["label"].rsplit(" (", 1)[-1].rstrip(")") for c in choices))
            lines = ["\u2022 **%s** (%s)" % (c["label"].rsplit(" (", 1)[0], c["label"].rsplit(" (", 1)[-1].rstrip(")")) for c in choices]
            sentence = ktl.cau("ma_nhieu_danh_muc", locale, ma=text, nm=factory_name, ds=kinds)
            sentence += "\n" + rut_gon_dong(lines, locale)
            return {"hoi": ("ma_go_mo_ho", sentence, choices)}
    not_found = result.get("not_found") if isinstance(result.get("not_found"), list) else []
    for entry in not_found:
        if not isinstance(entry, dict):
            continue
        factories = entry.get("other_factory")
        if isinstance(factories, list) and factories:
            from app.planner import thuc_the as tt

            text = str(entry.get("nguyen_van") or "")
            others = [{"ma_go": text, "nha_may": tt.ten_hien_thi(str(f)), "loai": ""} for f in factories]
            sentence = tt.cau_ma_nha_may_khac({"nha_may_khac": others, "factory": factory_name}, locale)
            return {"hoi": ("ma_go_nha_may_khac", sentence, None), "not_found": not_found}

    resolved = result.get("resolved") if isinstance(result.get("resolved"), list) else []
    filters: Dict[str, str] = {}
    by_key: Dict[str, List[str]] = {}
    for entry in resolved:
        if not isinstance(entry, dict):
            continue
        # C1: a node whose own type has a filter key uses its own code
        # with that key and does not expand. Only a node type without
        # a key expands to its leaves; a leaf without a key, or a node
        # without a key and without leaves, cannot be filtered.
        own_key = _filter_key(entry.get("node_type"), filter_keys, aliases)
        own_code = str(entry.get("code") or "").strip()
        if own_key is not None and own_code:
            filters[own_code] = own_key
            if own_code not in by_key.setdefault(own_key, []):
                by_key[own_key].append(own_code)
            continue
        leaves = entry.get("leaves") if isinstance(entry.get("leaves"), list) else []
        if not leaves:
            return {"fallback": "chua_loc"}
        for leaf in leaves:
            if not isinstance(leaf, dict):
                continue
            code = str(leaf.get("code") or "").strip()
            if not code:
                continue
            key = _filter_key(leaf.get("node_type"), filter_keys, aliases)
            if key is None:
                return {"fallback": "chua_loc"}
            filters[code] = key
            if code not in by_key.setdefault(key, []):
                by_key[key].append(code)
    out: Dict[str, Any] = {}
    if filters:
        out["ma_go"] = filters
    multi = {key: codes for key, codes in by_key.items() if len(codes) >= 2}
    if multi:
        chosen = _multi_line_key(multi, group_by, cfg)
        if chosen is not None:
            out["nhieu_line"] = {"lines": list(multi[chosen]), "pk": {}, "danh_muc": []}
    if not_found:
        out["not_found"] = not_found
    return out


async def fill_multi_line(nhieu_line: Any, factory: Any) -> Dict[str, Any]:
    """Fill a multi-item result with the old primary-key helpers.

    Primary keys come from the exact old helpers: the line catalogue
    loader plus the primary-key mapper, and the line catalogue list.
    A missing catalogue leaves the fields empty, exactly as before.
    """
    from app.planner import nhieu_line as nl
    from app.planner import nhieu_line_noi as nl_noi

    if not isinstance(nhieu_line, dict):
        return {}
    lines = nhieu_line.get("lines") if isinstance(nhieu_line.get("lines"), list) else []
    if len(lines) < 2:
        return dict(nhieu_line)
    catalogue = await nl_noi.nap_danh_muc_line_pk(factory)
    mapping = nl.anh_xa_pk(lines, factory, catalogue)
    danh_muc = nl_noi._ma_line_danh_muc(catalogue) if catalogue else []
    if not danh_muc:
        from app.planner import thuc_the as tt

        try:
            danh_muc = nl_noi._ma_line_danh_muc(await tt.nap_danh_muc_ma(factory))
        except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): declaration errors propagate, never swallowed
            raise
        except Exception:
            danh_muc = []
    out = dict(nhieu_line)
    out["pk"] = dict(mapping.get("pk") or {})
    out["danh_muc"] = danh_muc
    return out

