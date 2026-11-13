# -*- coding: utf-8 -*-
"""E201-3: normalized start hour of a future intraday frame.

Pure helper for app._cau_ky_tuong_lai. When the ticket's intraday frame
for TODAY carries a start hour, the fixed future-period sentence names
that normalized HH:MM instead of repeating the user's raw phrase as the
period label. Where the hour lives on a real ticket (measured on the
selector's output):
- a future intraday frame makes tier 2 raise HoiLai('tuong_lai'), so
  time_result carries only {hoi_lai, nguyen_van, phrase} and args gets
  no time_window; the normalized hour is recovered from the frame
  (khung.thoi_gian.gio_bat_dau_nguyen_van) with the same parser
  kieu_thoi_gian.doi_moc uses;
- when tier 2 does resolve a window, the HH:MM sits in
  time_result.gio_tu / args.gio_tu (do_chi_tiet 'trong_ngay:...').
Anything that is not a today intraday frame returns None and the caller
keeps the generic period sentence.
"""
import re

_HHMM = re.compile(r"^([01]\d|2[0-4]):[0-5]\d$")


def _hhmm(value):
    s = str(value or "").strip()[:5]
    return s if _HHMM.match(s) else None


def _day_position(tg):
    if not isinstance(tg, dict):
        return ""
    pos = tg.get("vi_tri")
    if not pos and isinstance(tg.get("ngay"), dict):
        pos = tg["ngay"].get("vi_tri")
    return str(pos or "").strip().lower()


def future_start_hour(tool_plan, today):
    """Normalized 'HH:MM' start of the ticket's future intraday frame for
    `today` (ISO date string), else None."""
    if not isinstance(tool_plan, dict):
        return None
    today_s = str(today or "")[:10]
    if not today_s:
        return None
    khung = tool_plan.get("khung") if isinstance(tool_plan.get("khung"), dict) else {}
    tg = khung.get("thoi_gian") if isinstance(khung.get("thoi_gian"), dict) else {}
    tr = tool_plan.get("time_result") if isinstance(tool_plan.get("time_result"), dict) else {}
    args = tool_plan.get("args") if isinstance(tool_plan.get("args"), dict) else {}
    frm = str(args.get("from") or tr.get("from") or "")[:10]
    if frm and frm != today_s:
        return None  # a future day is not 'today', hour or not
    if _day_position(tg) not in ("", "nay"):
        return None
    hour = _hhmm(tr.get("gio_tu")) or _hhmm(args.get("gio_tu")) or _hhmm(tg.get("gio_tu"))
    if hour:
        detail = str(tr.get("do_chi_tiet") or "")
        if detail.startswith("trong_ngay") or str(tg.get("kieu") or "") in ("", "trong_ngay"):
            return hour
        return None
    if str(tg.get("kieu") or "") != "trong_ngay":
        return None
    if str(tg.get("bat_dau") or "") not in ("", "gio"):
        return None
    from .kieu_thoi_gian import _gio_khung
    return _hhmm(_gio_khung(tg.get("gio_bat_dau_nguyen_van"), tg.get("nguyen_van")))


def future_start(tool_plan, today):
    """(normalized 'HH:MM', ISO day) of the ticket's future hour frame,
    else None (E216b). Today's intraday frame -> (hour, today); a single
    FUTURE day carrying a start hour -> (hour, that day from the ticket's
    from/to); anything else (no hour, a multi-day period) -> None."""
    if not isinstance(tool_plan, dict):
        return None
    today_s = str(today or "")[:10]
    if not today_s:
        return None
    hour = future_start_hour(tool_plan, today_s)
    if hour:
        return (hour, today_s)
    khung = tool_plan.get("khung") if isinstance(tool_plan.get("khung"), dict) else {}
    tg = khung.get("thoi_gian") if isinstance(khung.get("thoi_gian"), dict) else {}
    tr = tool_plan.get("time_result") if isinstance(tool_plan.get("time_result"), dict) else {}
    args = tool_plan.get("args") if isinstance(tool_plan.get("args"), dict) else {}
    frm = str(args.get("from") or tr.get("from") or "")[:10]
    to = str(args.get("to") or tr.get("to") or "")[:10]
    if not frm or frm != to or frm <= today_s:
        return None  # only a single future day; month/year spans keep the old sentence
    hour = _hhmm(tr.get("gio_tu")) or _hhmm(args.get("gio_tu")) or _hhmm(tg.get("gio_tu"))
    if not hour:
        if str(tg.get("kieu") or "") != "trong_ngay" or str(tg.get("bat_dau") or "") not in ("", "gio"):
            return None
        from .kieu_thoi_gian import _gio_khung
        hour = _hhmm(_gio_khung(tg.get("gio_bat_dau_nguyen_van"), tg.get("nguyen_van")))
    return (hour, frm) if hour else None
