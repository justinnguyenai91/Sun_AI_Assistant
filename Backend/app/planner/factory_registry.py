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
"""
from __future__ import annotations

import json
import os
from typing import Dict, Optional

_DEFAULT_API_CODES: Dict[str, str] = {
    "TMS": "FAC01",
    "FAC01_PROD": "FAC01",
    "FAC01_CLOUD": "FAC01",
    "FAC01_TEST": "FAC01",
    "DJVN": "DJVN1",
    "DJVN1_PROD": "DJVN1",
    "DJVN1_CLOUD": "DJVN1",
    "DJVN1_TEST": "DJVN1",
}

_cache: Optional[Dict[str, str]] = None


def _codes() -> Dict[str, str]:
    global _cache
    if _cache is None:
        codes = dict(_DEFAULT_API_CODES)
        try:
            extra = json.loads(os.getenv("MES_FACTORY_API_CODES") or "{}")
            if isinstance(extra, dict):
                for k, v in extra.items():
                    if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip():
                        codes[k.strip().upper()] = v.strip().upper()
        except Exception:
            pass
        _cache = codes
    return _cache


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
    return key in ("TMS", "DJVN", "FAC01_PROD", "DJVN1_PROD")


def display_name(routing_key: str | None) -> str:
    """Tên hiển thị cho người dùng: production = TMS/DJVN, test = ... (CLOUD)."""
    key = str(routing_key or "").strip().upper()
    if key in ("TMS", "FAC01_PROD"):
        return "TMS"
    if key in ("DJVN", "DJVN1_PROD"):
        return "DJVN"
    if key in ("FAC01", "FAC01_CLOUD", "FAC01_TEST"):
        return "FAC01 (Cloud/Test)"
    if key in ("DJVN1", "DJVN1_CLOUD", "DJVN1_TEST"):
        return "DJVN1 (Cloud/Test)"
    return key
