# -*- coding: utf-8 -*-
"""Dong co thoi gian GHEP (MHM P4) — MOT cho doc 'tu sang toi gio' va cac bien the.

Moi cum trong `config/thoi_gian_ghep.yaml` -> mot khung:
  neo_dau: 'dau_ca' (dau ca dau tien theo lich MES, do dem_serial_service giai) | 'HH:MM' cu the
  moc_cuoi: 'bay_gio' | 'HH:MM' cu the
  ngay: hom nay (mac dinh) | hom qua (khi dau hieu hom qua dung ngay truoc cum)

Khong dat cung cum tu trong code: them mot cach noi = them mot dong o yaml. Ham nay
KHONG goi lich MES, KHONG dem so: gio cua dau_ca chi duoc giai o dem_serial_service
(qua moc_tu_sang); lop ngay (time_expressions) chi lay phan ngay cua khung.

Tra ve cua parse(): dict {text, span, lang, ngay (date), neo_dau, moc_cuoi,
  gio_dau (HH:MM hoac None), gio_cuoi (HH:MM hoac None)} hoac None.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Optional

from app.yaml_chat import nap_chat

from app.dw import gio_vn

logger = logging.getLogger(__name__)

_CONFIG = Path(__file__).resolve().parents[1] / "config" / "thoi_gian_ghep.yaml"
_LANGS = ("vi", "en", "ko")
_CACHE: Dict[str, Any] = {"stamp": None, "doc": None}


def _load() -> Dict[str, Any]:
    try:
        st = _CONFIG.stat()
        stamp = (st.st_mtime, st.st_size)
    except OSError:
        return _CACHE["doc"] or {"gio_mac_dinh": None, "ngay_hom_qua": [], "mau": []}
    if _CACHE["stamp"] == stamp and _CACHE["doc"] is not None:
        return _CACHE["doc"]
    with _CONFIG.open("r", encoding="utf-8") as f:
        doc = nap_chat(f) or {}
    hau: Dict[str, Any] = {}
    for _kind, _mac in (("am", ["am"]), ("pm", ["pm"])):
        _vals = [str(v).strip().lower() for v in ((doc.get("hau_to_gio") or {}).get(_kind) or []) if str(v).strip()]
        hau[_kind] = _vals or _mac
    out: Dict[str, Any] = {"gio_mac_dinh": str(doc.get("gio_mac_dinh") or ""),
                            "bo_nhan_cau_yaml": doc.get("bo_nhan_cau_yaml") is True,
                            "hau_to_gio": hau,
                            "ngay_hom_qua": [], "mau": []}
    for lang in _LANGS:
        for p in ((doc.get("ngay_hom_qua") or {}).get(lang) or []):
            try:
                out["ngay_hom_qua"].append((lang, re.compile(p, re.IGNORECASE)))
            except re.error as ex:
                logger.error("[ThoiGianGhep] regex hom qua sai (%s): %s", lang, ex)
    for mau in doc.get("mau") or []:
        pats = []
        for lang in _LANGS:
            for p in ((mau.get("patterns") or {}).get(lang) or []):
                try:
                    pats.append((lang, re.compile(p, re.IGNORECASE)))
                except re.error as ex:
                    logger.error("[ThoiGianGhep] regex sai o mau %s (%s): %s", mau.get("id"), lang, ex)
        out["mau"].append({"id": mau.get("id"), "neo_dau": mau.get("neo_dau"),
                           "moc_cuoi": mau.get("moc_cuoi"), "patterns": pats})
    _CACHE["stamp"], _CACHE["doc"] = stamp, out
    return out


def bat() -> bool:
    """Co bo_nhan_cau_yaml trong yaml (mac dinh tat). Tat -> khong ai goi parse() nhan cau."""
    try:
        return bool(_load().get("bo_nhan_cau_yaml"))
    except Exception:
        return False


def gio_mac_dinh() -> str:
    """Gio mac dinh khi khong co lich MES — lay tu yaml, khong cung trong code."""
    return str(_load().get("gio_mac_dinh") or "")

def _gio_tu_chuoi(s: str) -> Optional[str]:
    """'8h', '8h30', '08:00', '8am' -> 'HH:MM'; sai gio -> None."""
    t = str(s or "").strip().lower()
    ap = None
    hau = _load().get("hau_to_gio") or {"am": ["am"], "pm": ["pm"]}
    for _suf, _kind in sorted(((str(v).strip().lower(), k) for k, vs in hau.items() for v in vs if str(v).strip()), key=lambda x: -len(x[0])):
        if t.endswith(_suf):
            ap, t = _kind, t[:-len(_suf)].strip()
            break
    nums = re.findall(r"\d+", t)
    if not nums:
        return None
    try:
        h, mi = int(nums[0]), int(nums[1]) if len(nums) > 1 else 0
    except ValueError:
        return None
    if ap == "pm" and h < 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    return "%02d:%02d" % (h, mi)


def parse(text: str, today: Optional[date] = None) -> Optional[Dict[str, Any]]:
    """Cum ghep dau tien trong cau, hoac None. today mac dinh = hom nay VN (gio_vn)."""
    t = str(text or "")
    if not t.strip():
        return None
    today = today or gio_vn.hom_nay()
    cfg = _load()
    for mau in cfg["mau"]:
        for lang, pat in mau["patterns"]:
            m = pat.search(t)
            if not m:
                continue
            gio_dau = gio_cuoi = None
            gd = m.groupdict()
            if gd.get("gio"):
                gio = _gio_tu_chuoi(gd["gio"])
                if gio is None:
                    continue
                if mau["moc_cuoi"] == "gio":
                    gio_cuoi = gio
                elif mau["neo_dau"] == "gio":
                    gio_dau = gio
                else:
                    continue
            ngay = today
            vung = t[max(0, m.start() - 30):m.start()] + m.group(0)
            if any(p.search(vung) for _lg, p in cfg["ngay_hom_qua"]):
                ngay = today - timedelta(days=1)
            neo_dau = "dau_ca" if mau["neo_dau"] == "dau_ca" else gio_dau
            moc_cuoi = "bay_gio" if mau["moc_cuoi"] == "bay_gio" else gio_cuoi
            if neo_dau is None or moc_cuoi is None:
                continue
            return {"text": m.group(0), "span": m.span(), "lang": lang, "ngay": ngay,
                    "neo_dau": neo_dau, "moc_cuoi": moc_cuoi,
                    "gio_dau": gio_dau, "gio_cuoi": gio_cuoi}
    return None


def to_args(frame: Dict[str, Any]) -> Dict[str, str]:
    """Khung ghep -> args kieu khung tang 1 (bat_dau / ket_thuc) ma dem_serial_service da hieu.

    bat_dau = 'dau_ca' | 'YYYY-MM-DDTHH:MM'; ket_thuc = 'bay_gio' | 'YYYY-MM-DDTHH:MM'.
    """
    ngay = frame["ngay"].isoformat() if isinstance(frame.get("ngay"), date) else str(frame.get("ngay"))
    bat_dau = "dau_ca" if frame.get("neo_dau") == "dau_ca" else "%sT%s" % (ngay, frame.get("gio_dau"))
    ket_thuc = "bay_gio" if frame.get("moc_cuoi") == "bay_gio" else "%sT%s" % (ngay, frame.get("gio_cuoi"))
    return {"bat_dau": bat_dau, "ket_thuc": ket_thuc}


def _is_iso_datetime(v: Any) -> bool:
    """True for an ISO datetime carrying both date and time ("2026-11-12T06:00", optional zone)."""
    if not isinstance(v, str):
        return False
    s = v.strip()
    if len(s) < 16 or s[10:11] not in ("T", " "):
        return False
    try:
        datetime.fromisoformat(s[:-1] + "+00:00" if s.endswith("Z") else s)
    except ValueError:
        return False
    return True


def _window_start(v: Any) -> Optional[Any]:
    """time_window start -> tier-1 bat_dau: dau_ca / current_shift and ISO / datetime pass
    through for giai_khung; het_ca or anything unknown -> None."""
    if isinstance(v, datetime):
        return v
    s = str(v or "").strip().lower()
    if s in ("dau_ca", "current_shift"):
        return s
    if _is_iso_datetime(v):
        return str(v).strip()
    return None


def _window_end(v: Any) -> Optional[Any]:
    """time_window end -> tier-1 ket_thuc: bay_gio, het_ca and ISO / datetime
    pass through; anything unknown -> None (old path handles it, no guessing).
    GS E828 (C): het_ca is a real tier-1 end symbol (the shift's own calendar
    end, resolved by dem_serial_service.giai_khung from the MES calendar),
    so it travels the same shared path as the other symbols instead of
    dropping the whole frame to thieu_khung."""
    if isinstance(v, datetime):
        return v
    s = str(v or "").strip().lower()
    if s == "bay_gio":
        return "bay_gio"
    if s == "het_ca":
        return "het_ca"
    if _is_iso_datetime(v):
        return str(v).strip()
    return None


def khung_tu_args(args: Any) -> Optional[Dict[str, Any]]:
    """args da co khung tang 1 (bat_dau, khong gio_tu/gio_den) -> {bat_dau, ket_thuc} chuan hoa.

    Cung mo hinh khung nhu to_args, dung cho ca duong args lan duong cau chu: mot bo doc,
    khong hai cach giai khac nhau. Khong phai khung tang 1 -> None (lop goi di duong cu).
    E159-B1: args.time_window (the selector's tier-1 frame: start dau_ca / current_shift /
    ISO, end bay_gio / ISO) is read here too: start -> bat_dau, end -> ket_thuc.
    A missing or unknown end (e.g. a malformed ISO value) -> None.
    """
    a = args if isinstance(args, dict) else {}
    if a.get("gio_tu") or a.get("gio_den"):
        return None
    if a.get("bat_dau"):
        kt = a.get("ket_thuc")
        return {"bat_dau": a["bat_dau"], "ket_thuc": kt if kt not in (None, "") else "bay_gio"}
    win = a.get("time_window")
    if not isinstance(win, dict):
        return None
    bat_dau = _window_start(win.get("start"))
    ket_thuc = _window_end(win.get("end"))
    if bat_dau is None or ket_thuc is None:
        return None
    return {"bat_dau": bat_dau, "ket_thuc": ket_thuc}
