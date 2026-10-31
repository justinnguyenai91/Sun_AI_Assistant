# -*- coding: utf-8 -*-
"""MUSE-B108 — retry and correction of the immediately previous data question.

Pure module, like cho_bo_sung.py: no LLM, no state outside the arguments passed in.
The previous question is stored by the caller in the session context under the key
"cau_truoc" as ghi() returns it: {"cau": "<verbatim question>", "luc": "<ISO8601>"}.

Recognition:
- Retry is the single closed set in config/thu_lai.yaml (de B108 item 3 exception:
  a retry phrase carries no data content for the shared understanding layer to parse).
- A correction is recognised only through the shared readers: factory names from
  thuc_the.ten_nha_may_go, periods from time_expressions.hieu_thoi_gian, line codes
  from tool_selector._ma_line_trong_cau. No phrase list of its own. A correction
  that names a metric/entity is left alone: it is a self-contained question and the
  normal pipeline (with context inheritance) handles it.
- Anything else (no dimension, several values for one dimension, several periods in
  the previous question) returns None: the caller must not guess (hard rule 6).
"""
import logging
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.dw import gio_vn
from app.yaml_chat import nap_chat

logger = logging.getLogger(__name__)

VN = gio_vn.VN
_CONFIG = Path(__file__).resolve().parents[1] / "config" / "thu_lai.yaml"
_CACHE: Dict[str, Any] = {"stamp": None, "doc": None}


def _doc() -> Dict[str, Any]:
    """Config document from thu_lai.yaml, re-read when the file changes."""
    st = _CONFIG.stat()
    stamp = (st.st_mtime, st.st_size)
    if _CACHE["stamp"] == stamp and _CACHE["doc"] is not None:
        return _CACHE["doc"]
    with _CONFIG.open("r", encoding="utf-8") as f:
        doc = nap_chat(f) or {}
    if not isinstance(doc, dict):
        raise ValueError("thu_lai.yaml: document must be a mapping")
    _CACHE["stamp"], _CACHE["doc"] = stamp, doc
    return doc


def het_han_phut() -> float:
    """Expiry in minutes for the stored previous question (config, not code)."""
    han = _doc().get("het_han_phut")
    if isinstance(han, bool) or not isinstance(han, (int, float)) or han <= 0:
        raise ValueError("thu_lai.yaml: het_han_phut must be a positive number")
    return float(han)


def _chuan(text: Any) -> str:
    """Normalise for closed-set matching: NFC, lower, collapse space, drop final punctuation."""
    t = unicodedata.normalize("NFC", str(text or "")).strip().lower()
    t = re.sub(r"\s+", " ", t)
    return t.strip(" .!?\u2026")


def _tap_thu_lai() -> List[str]:
    raw = _doc().get("thu_lai")
    if not isinstance(raw, list) or not raw:
        raise ValueError("thu_lai.yaml: thu_lai must be a non-empty list")
    out = []
    for item in raw:
        if not isinstance(item, str) or not _chuan(item):
            raise ValueError("thu_lai.yaml: thu_lai entries must be non-empty strings")
        out.append(_chuan(item))
    return out


def la_thu_lai(text: Any) -> bool:
    """True when the whole turn is exactly a retry phrase from the config."""
    try:
        return _chuan(text) in _tap_thu_lai()
    except Exception:
        return False


def _bay_gio_mac_dinh() -> datetime:
    return gio_vn.bay_gio()


def _parse_luc(raw: Any) -> Optional[datetime]:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=VN)
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=VN)


def ghi(cau: str, luc: Any = None) -> Dict[str, Any]:
    """Stored previous-question entry {cau, luc}."""
    if luc is None:
        luc_iso = _bay_gio_mac_dinh().isoformat()
    elif isinstance(luc, datetime):
        luc_iso = (luc if luc.tzinfo is not None else luc.replace(tzinfo=VN)).isoformat()
    else:
        luc_iso = str(luc)
    return {"cau": str(cau or "").strip(), "luc": luc_iso}


def _con_han(muc: Any, bay_gio: Any = None) -> Optional[str]:
    """Stored question text when the entry is well formed and not expired, else None."""
    if not isinstance(muc, dict):
        return None
    cau = str(muc.get("cau") or "").strip()
    if not cau:
        return None
    luc = _parse_luc(muc.get("luc"))
    if luc is None:
        return None
    now = _parse_luc(bay_gio) if bay_gio is not None else _bay_gio_mac_dinh()
    if now is None:
        return None
    try:
        han = het_han_phut()
    except Exception:
        return None
    if (now - luc).total_seconds() / 60.0 > han:
        return None
    return cau


def cau_muc_tieu(ngu_canh: Any, muc_cho: Any = None, bay_gio: Any = None) -> Optional[str]:
    """Question a retry / correction must run: the pending supplemented question
    first (it is the immediately previous turn), otherwise the stored data question."""
    if isinstance(muc_cho, dict):
        cau_cho = _con_han({"cau": muc_cho.get("cau_goc"), "luc": muc_cho.get("luc")}, bay_gio)
        if cau_cho:
            return cau_cho
    if isinstance(ngu_canh, dict):
        return _con_han(ngu_canh.get("cau_truoc"), bay_gio)
    return None
def _ngay_hom_nay(bay_gio: Any):
    dt = _parse_luc(bay_gio) if bay_gio is not None else _bay_gio_mac_dinh()
    if dt is None:
        dt = _bay_gio_mac_dinh()
    return dt.astimezone(VN).date()


def _co_chi_so(text: str) -> bool:
    """Shared ontology signal: the turn names a metric or an entity itself."""
    try:
        from app.planner.domain_registry import get_registry
        reg = get_registry()
        return bool(reg.canonical_entity(text, fallback=None) or reg.parse_metrics(text))
    except Exception:
        return False


def _moc_thoi_gian(text: str, today: Any) -> List[Dict[str, Any]]:
    """Period frames from the shared time reader (loai moc with a date range)."""
    try:
        from app.planner import time_expressions as _te
        items = _te.hieu_thoi_gian(text, today) or []
    except Exception:
        return []
    return [x for x in items if isinstance(x, dict) and x.get("loai") == "moc"
            and x.get("from") and x.get("to") and isinstance(x.get("span"), (list, tuple))]


def _nha_may(text: str) -> List[str]:
    """Factory codes named in the turn, via the shared factory reader; [] on all-factories."""
    try:
        from app.planner import thuc_the as _tt
        if _tt.nha_may_trong_cau(text).get("tat_ca"):
            return []
        return [str(x) for x in _tt.ten_nha_may_go(text) if str(x).strip()]
    except Exception:
        return []


def _line(text: str) -> List[str]:
    """Line codes named in the turn, via the shared line-code reader."""
    try:
        from app.planner import tool_selector as _ts
        codes = _ts._ma_line_trong_cau(text) or []
        return [str(c) for c in codes if _ts._ma_line_chu_va_so(str(c))]
    except Exception:
        return []


def _thay_token(text: str, cu: str, moi: str) -> str:
    pat = re.compile(r"(?<![A-Za-z0-9])" + re.escape(cu) + r"(?![A-Za-z0-9])", re.IGNORECASE)
    return pat.sub(moi, text, count=1)


def sua_cau(cau_truoc: Any, loi_sua: Any, bay_gio: Any = None) -> Optional[str]:
    """Previous question with exactly the corrected parts replaced, else None.

    Returns None when the correction names no dimension, names several values for
    one dimension, the previous question already carries several values for a
    dimension being corrected, or the turn itself names a metric/entity (then it
    is a question in its own right, not a fragment correction)."""
    prev = str(cau_truoc or "").strip()
    sua = str(loi_sua or "").strip()
    if not prev or not sua or la_thu_lai(sua) or _co_chi_so(sua):
        return None
    today = _ngay_hom_nay(bay_gio)
    nm_moi = _nha_may(sua)
    nm_cu = _nha_may(prev)
    line_moi = _line(sua)
    line_cu = _line(prev)
    moc_moi = _moc_thoi_gian(sua, today)
    moc_cu = _moc_thoi_gian(prev, today)
    if len(nm_moi) > 1 or len(line_moi) > 1 or len(moc_moi) > 1:
        return None
    if not nm_moi and not line_moi and not moc_moi:
        return None
    out = prev
    doi = False
    if moc_moi:
        item = moc_moi[0]
        van = str(sua[item["span"][0]:item["span"][1]]).strip()
        if not van:
            return None
        if len(moc_cu) == 1:
            a, b = moc_cu[0]["span"]
            if str(prev[a:b]).strip() != van:
                out = prev[:a] + van + prev[b:]
                doi = True
        elif len(moc_cu) == 0:
            out = out + " " + van
            doi = True
        else:
            return None
    if nm_moi:
        moi = nm_moi[0]
        if len(nm_cu) == 1:
            if nm_cu[0] != moi:
                moi_out = _thay_token(out, nm_cu[0], moi)
                out = moi_out if moi_out != out else out + " " + moi
                doi = True
        elif len(nm_cu) == 0:
            out = out + " " + moi
            doi = True
        else:
            return None
    if line_moi:
        moi = line_moi[0]
        if len(line_cu) == 1:
            if line_cu[0] != moi:
                moi_out = _thay_token(out, line_cu[0], moi)
                out = moi_out if moi_out != out else out + " line " + moi
                doi = True
        elif len(line_cu) == 0:
            out = out + " line " + moi
            doi = True
        else:
            return None
    return out.strip() if doi else None
