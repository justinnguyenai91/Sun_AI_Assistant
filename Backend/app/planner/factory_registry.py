"""Factory routing keys vs. MES factory codes.

Người dùng gọi tên thân thiện; MES chỉ hiểu mã gốc:

    routing key (người dùng gõ / hiển thị)   ->   mã gửi MES   |  hệ thống
    TMS,  FAC01_PROD                              FAC01           production (qua tunnel)
    DJVN, DJVN1_PROD                              DJVN1           production (qua tunnel)
    FAC01_CLOUD, FAC01, FAC01_TEST                FAC01           test trên 113
    DJVN1_CLOUD, DJVN1, DJVN1_TEST                DJVN1           test trên 113

Routing key quyết định base URL (MES_FACTORY_BASE_URLS) và default params
(MES_FACTORY_DEFAULT_PARAMS). `api_code()` cho ra mã thật đặt vào query param
factoryCode — MES production và test đều dùng FAC01/DJVN1, khác nhau ở endpoint.

Ghi đè bằng env MES_FACTORY_API_CODES (JSON: {"TMS": "FAC01", ...}).

NGUON DUY NHAT cho danh sach nha may song (MUSE-BAI57): LIVE_MAP (ten hien thi -> ma API,
theo dung thu tu tra loi). Moi noi khac doc danh sach qua live_factories() / live_display_map(),
khong khai lai tuple ("FAC01", "DJVN1") hay dict {"FAC01": "TMS", ...}. Anh xa theo nha may cu the
(vd schema snapshot, ten hien thi) giu dict khoa = ma API va phai qua validate_factory_mapping().
"""
from __future__ import annotations

import json
import os
from typing import Dict, List, Optional, Tuple

# NGUON DUY NHAT. Them nha may = them 1 cap vao day (va anh xa theo nha may tuong ung).
LIVE_MAP: Dict[str, str] = {"TMS": "FAC01", "DJVN": "DJVN1"}


def live_factories() -> Tuple[str, ...]:
    """Ma API cua cac nha may song, theo thu tu LIVE_MAP (doc luc goi, khong dong bang)."""
    return tuple(LIVE_MAP.values())


def live_display_map() -> Dict[str, str]:
    """{ma API: ten hien thi} suy tu LIVE_MAP, theo dung thu tu LIVE_MAP."""
    return {v: k for k, v in LIVE_MAP.items()}

def scope_values() -> List[str]:
    """Ticket factory-scope values: "" (none), each live routing key, then every
    combination of two or more keys joined by '+' in LIVE_MAP order.

    A question can scope several factories at once (owner rule H62: one figure
    per factory, never a merged figure), so the ticket's factory field offers
    the combined scope as a value of its own instead of forcing a single pick.
    """
    from itertools import combinations

    keys = list(LIVE_MAP)
    out = [""] + keys
    for size in range(2, len(keys) + 1):
        out.extend("+".join(combo) for combo in combinations(keys, size))
    return out



def validate_factory_mapping(mapping: object, ten: str) -> None:
    """Factory mapping keys must equal the set of live factories; missing or extra keys raise a clear ValueError.

    Called at module load for a mapping defined there, so a missing key is not silently answered with a wrong default.
    """
    if not isinstance(mapping, dict):
        raise ValueError("%s: FACTORY_MAPPING_NOT_DICT: %r" % (ten, type(mapping).__name__))
    song = set(live_factories())
    khoa = {str(k).strip().upper() for k in mapping.keys()}
    thieu = sorted(song - khoa)
    thua = sorted(khoa - song)
    if thieu or thua:
        raise ValueError("%s: FACTORY_KEYS_MISMATCH: KEYS=%s LIVE=%s MISSING=%s EXTRA=%s"
                         % (ten, sorted(khoa), sorted(song), thieu, thua))


def validate_source_mapping(mapping: object, ten: str) -> None:
    """Source mapping keys (source names, TMS/DJVN) must equal the LIVE_MAP key set; missing or extra keys raise ValueError."""
    if not isinstance(mapping, dict):
        raise ValueError("%s: SOURCE_MAPPING_NOT_DICT: %r" % (ten, type(mapping).__name__))
    song = set(LIVE_MAP.keys())
    khoa = {str(k).strip().upper() for k in mapping.keys()}
    if khoa != song:
        raise ValueError("%s: SOURCE_KEYS_MISMATCH: KEYS=%s LIVE_SOURCES=%s MISSING=%s EXTRA=%s"
                         % (ten, sorted(khoa), sorted(song), sorted(song - khoa), sorted(khoa - song)))


def _alias_codes() -> Dict[str, str]:
    """Routing key alias suy tu LIVE_MAP: ten hien thi + <ma>_PROD/_CLOUD/_TEST -> ma API."""
    codes = dict(LIVE_MAP)
    for api in LIVE_MAP.values():
        codes[api + "_PROD"] = api
        codes[api + "_CLOUD"] = api
        codes[api + "_TEST"] = api
    return codes


_DEFAULT_API_CODES: Dict[str, str] = _alias_codes()

_cache: Optional[Dict[str, str]] = None


def _codes() -> Dict[str, str]:
    # Doc LIVE_MAP luc goi (khong dung _cache dong bang): them nha may vao LIVE_MAP thi
    # routing thay ngay; env MES_FACTORY_API_CODES van duoc ghi de len tren nhu cu.
    codes = _alias_codes()
    try:
        extra = json.loads(os.getenv("MES_FACTORY_API_CODES") or "{}")
        if isinstance(extra, dict):
            for k, v in extra.items():
                if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip():
                    codes[k.strip().upper()] = v.strip().upper()
    except Exception:
        pass
    return codes


def api_code(routing_key: str | None) -> str:
    """Mã factoryCode thật gửi cho MES (TMS -> FAC01); không map thì giữ nguyên."""
    key = str(routing_key or "").strip().upper()
    if not key:
        return ""
    return _codes().get(key, key)


def routing_key_bat_buoc(*ung_vien: object) -> str:
    """Routing key dau tien co mat (strip + upper); khong co thi raise ThieuNhaMay.

    B10g: thay cho mac dinh FAC01 cu o cac dich vu — doan mac dinh = tra du lieu MES TEST cho cau hoi production.
    Gia tri khong phai chuoi (0, [], {}, None...) coi la THIEU: str(0) = "0" se thanh ma nha may gia.
    """
    from app.adapters.errors import ThieuNhaMay

    for v in ung_vien:
        if isinstance(v, str) and v.strip():
            return v.strip().upper()
    raise ThieuNhaMay("routing_key_bat_buoc")


def is_production(routing_key: str | None) -> bool:
    key = str(routing_key or "").strip().upper()
    # Production = ten hien thi trong LIVE_MAP, hoac <ma API>_PROD suy tu LIVE_MAP.
    return key in LIVE_MAP or key in {api + "_PROD" for api in LIVE_MAP.values()}


def display_name(routing_key: str | None) -> str:
    """Tên hiển thị cho người dùng: production = ten trong LIVE_MAP, test = ... (CLOUD)."""
    key = str(routing_key or "").strip().upper()
    if key in LIVE_MAP:
        return key
    for display, api in LIVE_MAP.items():
        if key == api + "_PROD":
            return display
        if key in (api, api + "_CLOUD", api + "_TEST"):
            return api + " (Cloud/Test)"
    return key


def user_facing_factories(codes) -> List[str]:
    """Display names for factories shown to users (error sentences, source
    block, chat sentences). Single source: LIVE_MAP via live_display_map().

    An MES API code maps to its display name; a display name maps to itself;
    anything else (test envs like FAC01_CLOUD, unknown codes) passes through
    unchanged. Order is kept, duplicates are dropped. No new hardcoded
    mapping: a third live factory appears here as soon as it is in LIVE_MAP.
    """
    if isinstance(codes, str):
        codes = [codes]
    out: List[str] = []
    mapping = live_display_map()
    for code in codes or []:
        key = str(code or "").strip()
        if not key:
            continue
        disp = mapping.get(key.upper())
        if disp is None:
            disp = key.upper() if key.upper() in LIVE_MAP else key
        if disp not in out:
            out.append(disp)
    return out
