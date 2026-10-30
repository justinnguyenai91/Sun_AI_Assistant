from __future__ import annotations

import os
from typing import Any, Dict, List, Optional


def _config_path() -> str:
    return os.path.join(os.path.dirname(__file__), "..", "config", "mes_catalog.yaml")


def _load_endpoints() -> Dict[str, str]:
    """Endpoint path per catalogue type, read from configuration only.

    The mapping lives in the yaml file next to the other configuration
    files; no endpoint path is written in code, and a type with no entry
    simply has no catalogue endpoint.
    """
    try:
        import yaml
    except Exception:
        return {}
    try:
        with open(_config_path(), encoding="utf-8") as handle:
            doc = yaml.safe_load(handle) or {}
    except Exception:
        return {}
    raw = doc.get("mes_catalog") if isinstance(doc, dict) else None
    out: Dict[str, str] = {}
    if isinstance(raw, dict):
        for key, entry in raw.items():
            path = entry.get("path") if isinstance(entry, dict) else None
            if isinstance(key, str) and isinstance(path, str) and path:
                out[key] = path
    return out


def _display_name(item: Dict[str, Any]) -> str:
    """Display name of one catalogue item.

    The name field may be a plain string or an object carrying its own
    name; when there is no name field, the alternate name fields of the
    response are used, in order.
    """
    name = item.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    if isinstance(name, dict):
        for field in ("name", "code"):
            value = name.get(field)
            if isinstance(value, str) and value.strip():
                return value.strip()
    for field in ("englishName", "nationalName"):
        value = item.get(field)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _items_from_body(body: Any) -> List[Dict[str, Any]]:
    data = body.get("data") if isinstance(body, dict) else None
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if isinstance(data, dict):
        content = data.get("content")
        if isinstance(content, list):
            return [row for row in content if isinstance(row, dict)]
    return []


class MesCatalogAdapter:
    """Catalogue lookup for one catalogue type, or for any type.

    The warehouse catalogue helper calls ``lookup_code(factory, code)``
    with two arguments only, so the type is bound at construction time:
    the caller creates one adapter per frame item, keyed by that item's
    node type. With no type bound, every configured endpoint is tried
    in configuration order until one returns an exact code match.

    Returns the matching row as ``{"code", "name"}`` or ``None`` when
    the catalogue answered but holds no such code. Transport and
    protocol errors propagate, so the caller reports them as
    unavailable rather than as absence.
    """

    def __init__(self, node_type: Optional[str] = None) -> None:
        self.node_type = node_type

    async def lookup_code(self, factory: Any, code: Any) -> Optional[Dict[str, Any]]:
        from app.adapters import mes_cau_hinh, mes_gateway
        from app.adapters.supply_service import SupplyService
        from app.planner.factory_registry import api_code

        code_str = str(code or "").strip()
        if not code_str:
            return None
        api_factory = api_code(factory)
        bases = mes_cau_hinh.ban_do_url_nha_may(os.environ)
        base = bases.get(api_factory) or ""
        if not base:
            for key, url in bases.items():
                if api_code(key) == api_factory and url:
                    base = url
                    break
        base = (base or os.getenv("EXTERNAL_API_BASE_URL") or "").rstrip("/")
        if not base:
            raise RuntimeError("catalogue: factory base missing")
        prefix = (os.getenv("EXTERNAL_API_PREFIX") or "").rstrip("/")
        endpoints = _load_endpoints()
        if self.node_type is not None:
            paths = [endpoints[self.node_type]] if self.node_type in endpoints else []
        else:
            paths = list(endpoints.values())
        headers = SupplyService()._headers(paths[0] if paths else "") if paths else SupplyService()._headers("")
        for path in paths:
            url = base + prefix + path
            response = await mes_gateway.request(
                "GET", url,
                params={"page": 0, "size": 5, "factoryCode": api_factory, "code": code_str},
                headers=headers,
            )
            if getattr(response, "status_code", None) != 200:
                raise RuntimeError("catalogue: unexpected status %s" % (getattr(response, "status_code", None),))
            for item in _items_from_body(response.json()):
                if str(item.get("code") or "").strip() == code_str:
                    return {"code": code_str, "name": _display_name(item)}
        return None


def has_endpoint(node_type: Optional[str]) -> bool:
    """Whether configuration offers a catalogue endpoint for this type."""
    if not isinstance(node_type, str) or not node_type:
        return False
    return node_type in _load_endpoints()


def adapter_for(node_type: Optional[str] = None) -> MesCatalogAdapter:
    """One catalogue adapter bound to the given catalogue type."""
    return MesCatalogAdapter(node_type)


async def lookup_code(factory: Any, code: Any, node_type: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Look one code up in the catalogue, optionally for one type."""
    return await MesCatalogAdapter(node_type).lookup_code(factory, code)
