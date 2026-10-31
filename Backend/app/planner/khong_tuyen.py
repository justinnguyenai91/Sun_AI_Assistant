# -*- coding: utf-8 -*-
"""B105 — the single answer builder for a plan with NO data route.

The mismatch kind is decided ONLY by QueryBuilder.chan_doan and carried with the
error (MesChuaCoApi.khong_khop); this module only reads that list to pick a
sentence, never re-derives a reason from text, from an empty group_by, or from a
metric name. That is what kept the old answer wrong: it blamed the dimensions
(line + month) when the real mismatch was the metric (takt_time).

  - "chieu"     -> unsupported for this entity by the requested dimensions
  - "chi_tieu"  -> the requested figure is unsupported for this entity
  - "hanh_dong" -> this request is unsupported for this entity
  - anything else (empty / unknown) -> None: the caller must use the generic
    sentence, and must not claim anything about a dimension or a metric.

Every user-visible word comes from the shared source (ontology.yaml: the `nhan`
labels and the `khung.cau_chung` sentences, loaded through yaml_chat.nap_chat).
A missing label falls back to the shared generic phrase, never to a technical key.
No numbers are produced here: the only numbers that can appear are the ones
inside a label, and labels contain none. No LLM / MES / DB calls."""
import logging
import os
from typing import Dict, List, Optional, Tuple

from app.yaml_chat import nap_chat

logger = logging.getLogger(__name__)

_LOC = ("vi", "en", "ko")
KHONG_KHOP = ("hanh_dong", "chi_tieu", "chieu")
# Suggestion examples when the metric itself is unclear: only entities that
# actually have templates and labels.
_GOI_Y = ("production", "defect", "oee", "loss_time")

_doc = None


def _ontology() -> Dict:
    global _doc
    if _doc is None:
        try:
            path = os.path.join(os.path.dirname(__file__), "..", "config", "ontology.yaml")
            with open(path, encoding="utf-8") as handle:
                doc = nap_chat(handle)
            _doc = doc if isinstance(doc, dict) else {}
        except Exception:
            logger.exception("[KhongTuyen] cannot load ontology")
            _doc = {}
    return _doc


def _cau_chung(ma: str) -> Dict[str, str]:
    entry = (((_ontology().get("khung") or {}).get("cau_chung") or {}).get(ma)) or {}
    return entry if isinstance(entry, dict) else {}


def _bang_nhan(nhom: str) -> Dict[str, dict]:
    n = _ontology().get("nhan") or {}
    b = n.get(nhom) if isinstance(n, dict) else None
    return b if isinstance(b, dict) else {}


def nhan(nhom: str, khoa, i: int) -> Optional[str]:
    """Locale-i label of a key in ontology.nhan.<nhom>; missing -> None."""
    v = _bang_nhan(nhom).get(str(khoa)) if khoa else None
    t = v.get(_LOC[i]) if isinstance(v, dict) else None
    return str(t) if t and str(t).strip() else None


def _loc(locale) -> int:
    from app.ai import khung_tra_loi as _ktl
    return _ktl.ngon_ngu(locale)


def _get(e, key):
    if isinstance(e, dict):
        return e.get(key)
    return getattr(e, key, None)


def _gb(x) -> Optional[Tuple[str, ...]]:
    if isinstance(x, list):
        parts = tuple(str(v).strip() for v in x if str(v).strip())
        return parts or None
    if isinstance(x, str) and x.strip():
        return tuple(p.strip() for p in x.split(",") if p.strip()) or None
    return None


def _mau() -> List[dict]:
    from app.planner.query_builder import QueryBuilder

    QueryBuilder()  # load templates.yaml once
    return [t for t in QueryBuilder._mau() if isinstance(t, dict)]


def chieu_co_tuyen(chi_so: str) -> List[Tuple[str, ...]]:
    """Group-by sets (in templates.yaml order, deduplicated) that have a template
    for this entity."""
    out: List[Tuple[str, ...]] = []
    for t in _mau():
        if str(t.get("entity") or "") != str(chi_so):
            continue
        g = _gb(t.get("group_by"))
        if g and g not in out:
            out.append(g)
    return out


def _chieu_txt(g, i: int, chung: str) -> str:
    """"line + month"; a dimension without a label uses the generic phrase."""
    return " + ".join(nhan("chieu", c, i) or chung for c in g)


def cau_tra_loi(e, locale) -> Optional[str]:
    """One fixed sentence in the request locale for a no-route plan, or None when
    the reason is unknown (caller uses the generic sentence). Never a number, never
    a technical key."""
    i = _loc(locale)
    lg = _LOC[i]
    ly_do = _get(e, "ly_do")
    if ly_do == "thieu_chi_so":
        co = {str(t.get("entity")) for t in _mau()}
        goi_y = ", ".join(x for x in (nhan("chi_so", k, i) for k in _GOI_Y if k in co) if x)
        tmpl = _cau_chung("b105_thieu_chi_so").get(lg)
        if not tmpl:
            return None
        return tmpl % {"goi_y": goi_y}
    chi_so = _get(e, "chi_so") or _get(e, "entity")
    kk = [k for k in (_get(e, "khong_khop") or []) if k in KHONG_KHOP]
    if not kk:
        return None
    ten = nhan("chi_so", chi_so, i) or _cau_chung("b105_chi_so_chung").get(lg) or ""
    if not ten:
        return None
    chieu = _get(e, "chieu") or []
    if isinstance(chieu, str):
        chieu = [c.strip() for c in chieu.split(",") if c.strip()]
    chung_chieu = _cau_chung("b105_chieu_chung").get(lg) or ""
    if "chieu" in kk and chieu:
        ma = "b105_chieu"
        args = {"ten": ten, "chieu": _chieu_txt(chieu, i, chung_chieu)}
    elif "chi_tieu" in kk:
        ma = "b105_chi_tieu"
        args = {"ten": ten}
    else:
        ma = "b105_hanh_dong"
        args = {"ten": ten}
    tmpl = _cau_chung(ma).get(lg)
    if not tmpl:
        return None
    cau = tmpl % args
    duoc = [x for x in (_chieu_txt(g, i, chung_chieu) for g in chieu_co_tuyen(str(chi_so or ""))) if x]
    if duoc:
        tmpl_duoc = _cau_chung("b105_duoc").get(lg)
        if tmpl_duoc:
            cau += tmpl_duoc % {"ten": ten, "ten_cap": ten[:1].upper() + ten[1:], "duoc": ", ".join(duoc)}
    return cau
