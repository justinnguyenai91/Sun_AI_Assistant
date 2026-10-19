"""Canh bao chat luong du lieu cua MOT cau hoi (G3.4, G3.5).

Adapter / gateway ghi vao, app.py doc ra va gan mot dong canh bao vao cau tra
loi — khong qua LLM, de nguoi dung luon thay:

- "du lieu chua day du": cham tran MES_MAX_PAGES trang, bang bi cat.
- "du lieu lay luc hh:mm": so lay tu cache da qua nguong tuoi (MES_FRESH_SECONDS)
  cho ky dang chay. Ky da dong so khong doi nen khong bao.

Trang thai giu trong contextvar: moi request mot ban rieng. Gia tri la dict co
the sua tai cho, nen cac task con (asyncio.gather) ghi vao van ve toi request.
"""
from __future__ import annotations

import contextvars
import os
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.dw import gio_vn

_state: contextvars.ContextVar[Optional[Dict[str, Any]]] = contextvars.ContextVar("sun_data_notes", default=None)
_TZ = gio_vn.VN


def begin() -> None:
    """Goi o dau moi cau hoi."""
    _state.set({"truncated": [], "oldest_fetch": None, "notes": [], "origins": [], "snapshot_date": None})


# B54a1: nguon so lieu cua cau tra loi, de block source noi ro "kho ban sao ngay nao" hay "API luc may gio".
ORIGIN_KHO = "kho"
ORIGIN_API = "mes_api"


def mark_origin(origin: str, snapshot: Optional[str] = None) -> None:
    """Ghi nguon da doc. Sua list tai cho (khong set dict moi) de task con trong asyncio.gather van ghi ve request.
    snapshot: ngay ban sao kho ("dd/mm"); rong / khong doc duoc -> giu None, khong bia ngay."""
    st = _state.get()
    if st is None or origin not in (ORIGIN_KHO, ORIGIN_API):
        return
    origins = st.setdefault("origins", [])
    if origin not in origins:
        origins.append(origin)
    snap = snapshot.strip() if isinstance(snapshot, str) else ""
    if origin == ORIGIN_KHO and snap and not st.get("snapshot_date"):
        st["snapshot_date"] = snap


def mark_note(vi: str, en: str, ko: Optional[str] = None, dau: bool = False) -> None:
    """Ghi chu ve cach tinh (B08d: OP de trong vi thieu tact, pham vi luot quet). Trung lap chi giu mot.
    ko (B60) luu rieng theo cap (vi, en): snapshot()["notes"] van la list cap 2 phan tu vi nhieu cho tach
    `for vi, en in ...`; ghi chu khong co ban ko thi nguoi dung Han doc ban en nhu truoc."""
    st = _state.get()
    if st is not None:
        notes = st.setdefault("notes", [])
        if (vi, en) not in notes:
            notes.append((vi, en))
        if dau:
            # Chu SP 19/10 (H74): ghi chu doi nghia ca con so ("so toan nha may, chua tach theo line ban hoi") phai
            # la cau DAU cua tra loi -> warnings() dua len truoc moi canh bao khac.
            dl = st.setdefault("notes_dau", [])
            if (vi, en) not in dl:
                dl.append((vi, en))
        if isinstance(ko, str) and ko.strip():
            st.setdefault("notes_ko", {}).setdefault((vi, en), ko)


# Ly do bang bi cat (B10f vong 3). Mac dinh "cap" = cham tran MES_MAX_PAGES nhu truoc.
REASON_CAP = "cap"
REASON_ERROR = "error"            # MES loi giua chung (trang sau tra ma khac 200)
REASON_UNREADABLE = "unreadable"  # trang sau tra 200 nhung than khong doc duoc (HTML, khong phai JSON)


def mark_truncated(path: str, pages_read: int, total_pages: Optional[int] = None,
                   reason: str = REASON_CAP) -> None:
    st = _state.get()
    if st is None:
        return
    # Cung mot url bi danh dau hai lan (cham tran 5/100 roi dut o trang 3): giu MOT muc voi so trang THAT da doc
    # (nho hon) va ly do cua lan dut — truoc day muc dau "5 / 100, qua nhieu trang" thang, noi sai ca hai.
    for t in st["truncated"]:
        if t.get("path") == str(path):
            if int(pages_read) < int(t.get("pages") or 0):
                t["pages"] = int(pages_read)
                t["reason"] = reason
            elif reason != REASON_CAP:
                t["reason"] = reason
            if total_pages and not t.get("total_pages"):
                t["total_pages"] = int(total_pages)
            return
    st["truncated"].append({"path": str(path), "pages": int(pages_read),
                            "total_pages": int(total_pages) if total_pages else None, "reason": reason})


def mark_fetch(fetched_at: float) -> None:
    """Thoi diem (epoch) MES thuc su tra ve du lieu dang dung."""
    st = _state.get()
    if st is not None and fetched_at:
        cur = st.get("oldest_fetch")
        st["oldest_fetch"] = fetched_at if cur is None else min(cur, fetched_at)


def snapshot() -> Dict[str, Any]:
    st = _state.get() or {}
    return {"truncated": list(st.get("truncated") or []), "oldest_fetch": st.get("oldest_fetch"),
            "notes": list(st.get("notes") or []), "origins": list(st.get("origins") or []),
            "snapshot_date": st.get("snapshot_date") or None}


def warnings(is_vi: bool, period_open: bool, now: Optional[float] = None, lang: Optional[str] = None) -> List[str]:
    """Cac dong canh bao gan vao dau cau tra loi. lang bat dau "ko" -> ghi chu co ban ko dung ban ko, con lai en
    (chi ap cho ghi chu; canh bao cat trang / gio lay van theo is_vi nhu cu)."""
    snap = snapshot()
    is_ko = (not is_vi) and str(lang or "").strip().lower().startswith("ko")
    ko_map = (_state.get() or {}).get("notes_ko") or {}
    dau = list((_state.get() or {}).get("notes_dau") or [])
    out: List[str] = []
    for vi, en in dau:
        out.append("ℹ️ " + (ko_map[(vi, en)] if is_ko and ko_map.get((vi, en)) else (vi if is_vi else en)))
    if snap["truncated"]:
        t = snap["truncated"][0]
        of = (" / %d" % t["total_pages"]) if t.get("total_pages") else ""
        reason = t.get("reason") or REASON_CAP
        if reason == REASON_CAP:
            out.append(
                "⚠️ Dữ liệu chưa đầy đủ: MES trả về quá nhiều trang, mình mới đọc %d%s trang nên số liệu "
                "bên dưới có thể thấp hơn thực tế. Bạn thu hẹp kỳ hoặc chọn nhà máy / line để có số đầy đủ."
                % (t["pages"], of)
                if is_vi else
                "⚠️ Incomplete data: the MES returned too many pages; only %d%s were read, so figures below "
                "may be understated. Narrow the period or pick a factory / line for complete numbers." % (t["pages"], of))
        else:
            # Dut giua chung khong phai do cau hoi qua rong -> khong khuyen thu hep ky, khuyen hoi lai
            why_vi = "MES lỗi giữa chừng" if reason == REASON_ERROR else "MES trả dữ liệu không đọc được"
            why_en = "the MES failed mid-way" if reason == REASON_ERROR else "the MES returned unreadable data"
            out.append(
                "⚠️ Dữ liệu chưa đầy đủ: %s, mình mới đọc %d%s trang nên số liệu bên dưới có thể thấp hơn "
                "thực tế. Bạn thử hỏi lại sau ít phút." % (why_vi, t["pages"], of)
                if is_vi else
                "⚠️ Incomplete data: %s; only %d%s pages were read, so figures below may be understated. "
                "Please retry in a few minutes." % (why_en, t["pages"], of))
    fetched = snap["oldest_fetch"]
    fresh = int(os.getenv("MES_FRESH_SECONDS", "120"))
    if period_open and fetched and (now or time.time()) - fetched > fresh:
        hhmm = datetime.fromtimestamp(fetched, _TZ).strftime("%H:%M")
        out.append("🕒 Dữ liệu MES lấy lúc %s." % hhmm if is_vi else "🕒 MES data as of %s." % hhmm)
    for vi, en in snap["notes"]:
        if (vi, en) in dau:
            continue
        if is_ko and ko_map.get((vi, en)):
            out.append("ℹ️ " + ko_map[(vi, en)])
        else:
            out.append("ℹ️ " + (vi if is_vi else en))
    return out
