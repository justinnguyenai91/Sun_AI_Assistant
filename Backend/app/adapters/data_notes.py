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
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

_state: contextvars.ContextVar[Optional[Dict[str, Any]]] = contextvars.ContextVar("sun_data_notes", default=None)
_TZ = timezone(timedelta(hours=7))


def begin() -> None:
    """Goi o dau moi cau hoi."""
    _state.set({"truncated": [], "oldest_fetch": None, "notes": []})


def mark_note(vi: str, en: str) -> None:
    """Ghi chu ve cach tinh (B08d: OP de trong vi thieu tact, pham vi luot quet). Trung lap chi giu mot."""
    st = _state.get()
    if st is not None:
        notes = st.setdefault("notes", [])
        if (vi, en) not in notes:
            notes.append((vi, en))


def mark_truncated(path: str, pages_read: int, total_pages: Optional[int] = None) -> None:
    st = _state.get()
    if st is not None:
        st["truncated"].append({"path": str(path), "pages": int(pages_read),
                                "total_pages": int(total_pages) if total_pages else None})


def mark_fetch(fetched_at: float) -> None:
    """Thoi diem (epoch) MES thuc su tra ve du lieu dang dung."""
    st = _state.get()
    if st is not None and fetched_at:
        cur = st.get("oldest_fetch")
        st["oldest_fetch"] = fetched_at if cur is None else min(cur, fetched_at)


def snapshot() -> Dict[str, Any]:
    st = _state.get() or {}
    return {"truncated": list(st.get("truncated") or []), "oldest_fetch": st.get("oldest_fetch"),
            "notes": list(st.get("notes") or [])}


def warnings(is_vi: bool, period_open: bool, now: Optional[float] = None) -> List[str]:
    """Cac dong canh bao gan vao dau cau tra loi."""
    snap = snapshot()
    out: List[str] = []
    if snap["truncated"]:
        t = snap["truncated"][0]
        of = (" / %d" % t["total_pages"]) if t.get("total_pages") else ""
        out.append(
            "⚠️ Dữ liệu chưa đầy đủ: MES trả về quá nhiều trang, mình mới đọc %d%s trang nên số liệu "
            "bên dưới có thể thấp hơn thực tế. Bạn thu hẹp kỳ hoặc chọn nhà máy / line để có số đầy đủ." % (t["pages"], of)
            if is_vi else
            "⚠️ Incomplete data: the MES returned too many pages; only %d%s were read, so figures below "
            "may be understated. Narrow the period or pick a factory / line for complete numbers." % (t["pages"], of))
    fetched = snap["oldest_fetch"]
    fresh = int(os.getenv("MES_FRESH_SECONDS", "120"))
    if period_open and fetched and (now or time.time()) - fetched > fresh:
        hhmm = datetime.fromtimestamp(fetched, _TZ).strftime("%H:%M")
        out.append("🕒 Dữ liệu MES lấy lúc %s." % hhmm if is_vi else "🕒 MES data as of %s." % hhmm)
    for vi, en in snap["notes"]:
        out.append("ℹ️ " + (vi if is_vi else en))
    return out
