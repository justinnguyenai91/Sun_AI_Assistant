# -*- coding: utf-8 -*-
"""MHM P5-CHO — trang thai CHO BO SUNG cua khung tang 1 (B100).

Hop dong (test_mhm_p5_cho_bo_sung_chap_nhan.py): khi mot luot tra cau hoi lai vi
THIEU THAM SO cua mot cong cu du lieu, he thong ghi vao ngu canh phien, qua
context_manager.update_context(session_id, {...}), khoa "cho_bo_sung" =
    {"tool": ..., "cau_goc": "<cau goc>", "thieu": ..., "luc": "<ISO8601 co mui gio>"}

Luot ke tiep CUNG phien, trong het_han_phut (config/cho_bo_sung.yaml), ma loi dap HOP LE cho tham so thieu
-> ghep voi cau goc va chay cong cu do; xong thi xoa khoa (dat null).
Loi dap KHONG phai cau tra loi cho tham so thieu (doi chu de, cam on, cau
moi du y) -> KHONG ghep, xu ly nhu cau moi, va khoa bi xoa o luot ke.
Qua han (> 10 phut) hoac khac nha may phien -> khong ghep.

Ham thuan, khong LLM, khong luu trang thai ngoai muc cho duoc truyen vao.
Loi dap hop le cho "khung_gio" chi duoc quyet dinh boi bo doc thoi gian
CHUNG (time_expressions.hieu_thoi_gian) — khong so chuoi "sang"/"gio" rieng.
Tham so thieu khac "khung_gio" khong duoc doan bang gio o day: tra None,
cong cu tuong lai can bo doc rieng cho tham so do.
"""
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from app.yaml_chat import nap_chat

logger = logging.getLogger(__name__)

VN = timezone(timedelta(hours=7))
_CONFIG = Path(__file__).resolve().parents[1] / "config" / "cho_bo_sung.yaml"
_CACHE: Dict[str, Any] = {"stamp": None, "han": None}


def het_han_phut() -> float:
    """Expiry in minutes, read from config/cho_bo_sung.yaml (chu SP 27/10: a parameter).

    A missing or invalid value raises: a silent default would hide a broken config,
    and the caller in app.py already turns any exception into a logged no-merge.
    """
    st = _CONFIG.stat()
    stamp = (st.st_mtime, st.st_size)
    if _CACHE["stamp"] == stamp and _CACHE["han"] is not None:
        return _CACHE["han"]
    with _CONFIG.open("r", encoding="utf-8") as f:
        doc = nap_chat(f) or {}
    han = doc.get("het_han_phut")
    if isinstance(han, bool) or not isinstance(han, (int, float)) or han <= 0:
        raise ValueError("cho_bo_sung.yaml: het_han_phut must be a positive number")
    _CACHE["stamp"], _CACHE["han"] = stamp, han
    return han


def _bay_gio_mac_dinh() -> datetime:
    """Gio hien tai theo dong ho cua he thong (gio_vn, de test gia duoc)."""
    try:
        from app.dw import gio_vn

        now = gio_vn.bay_gio()
    except Exception:  # noqa: BLE001 — khong co gio_vn thi gio he thong
        now = datetime.now(VN)
    if not isinstance(now, datetime):
        return datetime.now(VN)
    return now if now.tzinfo is not None else now.replace(tzinfo=VN)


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


def ghi(tool: str, cau_goc: str, thieu: str, luc: Any = None) -> Dict[str, Any]:
    """Tao muc cho bo sung {tool, cau_goc, thieu, luc}.

    `luc`: datetime hoac chuoi ISO; None = bay gio (gio_vn.bay_gio).
    """
    if luc is None:
        luc_iso = _bay_gio_mac_dinh().isoformat()
    elif isinstance(luc, datetime):
        luc_iso = (luc if luc.tzinfo is not None else luc.replace(tzinfo=VN)).isoformat()
    else:
        luc_iso = str(luc)
    return {"tool": str(tool or "").strip(), "cau_goc": str(cau_goc or "").strip(),
            "thieu": str(thieu or "").strip(), "luc": luc_iso}


def _co_khung_gio(loi_dap: str, today) -> bool:
    """Loi dap co khung gio ma bo doc chung hieu duoc (item time_window, loai moc).

    Item hoi_lai (cum mo ho, chua doc chac) khong tinh: dem_serial khong
    doc duoc gio tu no nen khong duoc ghep.
    """
    try:
        from app.planner import time_expressions

        items = time_expressions.hieu_thoi_gian(str(loi_dap or ""), today)
    except Exception:  # noqa: BLE001 — doc hong = khong chac co khung gio
        return False
    # key "ghep" = the composite reader (thoi_gian_ghep, "tu sang toi gio"); it marks
    # its item with ghep=True and a from/to, so it is a clear frame like time_window.
    return any(isinstance(x, dict) and x.get("loai") == "moc"
               and (x.get("key") == "time_window" or (x.get("ghep") is True and x.get("from") and x.get("to")))
               for x in items or [])


def _la_cau_moi_du_y(tool: str, loi_dap: str) -> bool:
    """Loi dap tu no da la cau day du cho cong cu dang cho.

    Chi ap dung khi khoa tool chi ro cong cu: dem_serial co luat nhan dien
    rieng (tool_selector.dem_serial_plan). Cong cu khac: khong co luat rieng
    o day, khong tu quyet cau moi — loi dap co khung gio thi ghep.
    """
    if tool != "dem_serial":
        return False
    try:
        from app.planner import tool_selector

        return tool_selector.dem_serial_plan(str(loi_dap or ""), {}) is not None
    except Exception:  # noqa: BLE001 — luat hong = khong chac la cau moi
        return False


def thu_ghep(muc: Any, loi_dap: str, bay_gio: Any = None,
             nha_may: Any = None, nha_may_goc: Any = None) -> Optional[str]:
    """Quyet dinh ghep loi dap vao cau goc dang cho.

    Tra cau da ghep "<cau_goc> <loi_dap>" khi tat ca dung, neu khong tra None:
    - muc phai la dict co tool, cau_goc, thieu, luc;
    - thieu == "khung_gio" (tham so khac khong doan bang gio);
    - luc doc duoc va tuoi <= het_han_phut (luc tuong lai = chua het han);
    - nha_may va nha_may_goc deu co va khac nhau -> khong ghep;
    - loi dap co khung gio theo bo doc chung;
    - loi dap khong phai cau moi du y cho chinh cong cu do.
    Ham nay chi QUYET DINH; viec xoa khoa o luot ke do lop goi lam
    (app.py goi update_context {"cho_bo_sung": None} moi luot co muc cho).
    """
    if not isinstance(muc, dict):
        return None
    tool = str(muc.get("tool") or "").strip()
    cau_goc = str(muc.get("cau_goc") or "").strip()
    thieu = str(muc.get("thieu") or "").strip()
    if not tool or not cau_goc or thieu != "khung_gio":
        return None
    luc = _parse_luc(muc.get("luc"))
    if luc is None:
        return None
    now = _parse_luc(bay_gio) if bay_gio is not None else _bay_gio_mac_dinh()
    if now is None:
        return None
    han = het_han_phut()
    tuoi_phut = (now - luc).total_seconds() / 60.0
    if tuoi_phut > han:
        # Expiry is only observable at the next turn (no timer), so both events are
        # logged here: the wait expired, and a reply arrived after it (+ whether that
        # reply carried a frame, i.e. would have merged had it come in time).
        dap_muon = str(loi_dap or "").strip()
        logger.info("[ChoBoSung] het han cho: tool=%s tuoi=%.1f phut han=%s phut", tool, tuoi_phut, han)
        logger.info("[ChoBoSung] tra loi sau het han -> xu ly nhu cau moi: co_khung_gio=%s loi_dap=%s",
                    _co_khung_gio(dap_muon, now.astimezone(VN).date()) if dap_muon else False,
                    dap_muon[:120])
        return None
    fm = str(nha_may or "").strip().upper()
    fg = str(nha_may_goc or "").strip().upper()
    if fm and fg and fm != fg:
        return None
    dap = str(loi_dap or "").strip()
    if not dap:
        return None
    today = now.astimezone(VN).date()
    if not _co_khung_gio(dap, today):
        return None
    if _la_cau_moi_du_y(tool, dap):
        return None
    return "%s %s" % (cau_goc, dap)
