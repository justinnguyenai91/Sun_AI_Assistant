"""B98 + B101 (chat that chu SP 21/10): khung va TRINH TU co dinh cua moi cau tra loi co du lieu.

Chu SP: "hoi san luong thi phai tra loi san luong theo ky nao TRUOC roi moi nhan xet" — truoc day cau tra loi mo dau
bang "ℹ️ Số vô lý…" / "ℹ️ TMS: line … OP vượt 100%…", nhan ky do LLM tu viet (thieu moc dau, "(không phải hôm qua)").

MOT ham lap (`lap`), goi tu MOT cho (`lap_payload`, trong app._analyze_chinh SAU tang chan so chan_so — chan / viet
lai chi ap len CAU CHINH) cho moi duong /analyze co du lieu (LLM, tat dinh, du phong, bang rong, hoi tiep ve bang,
truy vet, dem serial, nguong gia dinh). Duong do dat cac phan vao payload["_phan_tl"], chat_text = cau chinh:
  1) dong KHUNG do ma dung (khong LLM): chi so · nha may · ky = nhan tinh tu from/to da chay (+ "tinh den HH:MM — ky
     dang mo")
  2) cau mac dinh ky (time_defaulted, neu co) — giai thich ky nen dung ngay sau khung
  3) ghi chu doi NGHIA con so (notes_dau H74, pham vi bi gioi han, duong du phong ve bang cu)
  4) cau tra loi chinh (so)
  5) khoi ghi chu ℹ️ / ⚠️ (so vo ly, ghi chu line da gop — data_notes.warnings_phan)
  6) 🕒 do tuoi MES + "Bộ lọc đã dùng"
"""
from __future__ import annotations

from datetime import date
from typing import Any, Iterable, List, Optional

_REL = {
    "hom_nay": ("hôm nay", "today", "오늘"),
    "hom_qua": ("hôm qua", "yesterday", "어제"),
    "thang_nay": ("tháng này", "this month", "이번 달"),
    "thang_truoc": ("tháng trước", "last month", "지난달"),
    "tuan_nay": ("tuần này", "this week", "이번 주"),
    "tuan_truoc": ("tuần trước", "last week", "지난주"),
}
# nhan tuong doi <- ten moc trong time_expressions.fixed_range (thu tu: ngay truoc tuan truoc thang)
_MOC = (("hom_nay", "today"), ("hom_qua", "yesterday"), ("tuan_nay", "this_week"), ("tuan_truoc", "last_week"),
        ("thang_nay", "this_month"), ("thang_truoc", "last_month"))


def ngon_ngu(locale: Any) -> int:
    """0 = vi, 1 = en, 2 = ko (dung chung cho moi chuoi trong module)."""
    loc = str(locale or "vi").strip().lower()
    return 0 if loc.startswith("vi") else (2 if loc.startswith("ko") else 1)


def _ngay(v: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(v or "")[:10])
    except (TypeError, ValueError):
        return None


def nhan_ky(d_from: Any, d_to: Any, locale: Any = "vi", today: Optional[date] = None) -> Optional[str]:
    """Nhan ky tu from/to DA CHAY so voi hom nay (gio VN): "hôm qua 20/10/2026", "tháng này 01/10/2026 – 31/10/2026",
    khong khop nhan tuong doi -> chi ngay ("19/10/2026", "05/10/2026 – 07/10/2026"). Luon co moc dau + moc cuoi.
    from/to hong hoac from > to -> None.

    Thang / tuan chi gan nhan tuong doi khi ky la TRON thang / tuan: kiem_so (B87) doc "tháng này" = 01..31; ky cat
    toi hom nay (01..21) ma ghi "tháng này" se bi gan co ngoai_ky."""
    f, t = _ngay(d_from), _ngay(d_to)
    if not f or not t or f > t:
        return None
    from app.planner import time_expressions as te  # MOT nguon ky: cung bang ky planner dung de chay truy van
    if today is None:
        today = te.today_vn()  # cung "hom nay" voi kiem_so (B87)
    fmt = (lambda d: d.strftime("%d/%m/%Y"))
    so = fmt(f) if f == t else "%s – %s" % (fmt(f), fmt(t))
    for rel, ten in _MOC:
        if te.fixed_range(ten, today) == (f, t):
            return "%s %s" % (_REL[rel][ngon_ngu(locale)], so)
    return so


def _ky_mo(d_to: Any, now: Any) -> bool:
    try:
        from app.ai import lich_ca
        return bool(_ngay(d_to)) and lich_ca.ky_con_chay_sx(str(d_to)[:10], now)
    except Exception:  # noqa: BLE001 — khong chac ky mo -> khong noi "dang mo"
        return False


def dong_khung(chi_so: Optional[str], nha_may: Optional[str], d_from: Any, d_to: Any, locale: Any = "vi",
               now: Any = None, today: Optional[date] = None) -> str:
    """Dong 1 (khung): "**Sản lượng** · TMS · hôm nay 21/10/2026, tính đến 21:37 — kỳ đang mở".
    Khong co from/to (bang ton hien tai...) -> "hiện tại, tính đến HH:MM". Khong bao gio rong."""
    from app.dw import gio_vn
    ng = ngon_ngu(locale)
    co_now = now is not None
    now = gio_vn.bay_gio(now)
    if today is None:
        from app.planner.time_expressions import today_vn
        today = now.date() if co_now else today_vn()
    hhmm = now.strftime("%H:%M")
    nk = nhan_ky(d_from, d_to, locale, today)
    if nk is None:
        ky = ("hiện tại, tính đến %s" % hhmm, "current, as of %s" % hhmm, "현재, %s 기준" % hhmm)[ng]
    else:
        ky = nk
        if _ky_mo(d_to, now):
            hn = today.strftime("%d/%m/%Y")
            cung_ngay = _ngay(d_from) == _ngay(d_to) == today
            ky += ((", tính đến %s — kỳ đang mở" % hhmm, ", as of %s — period still open" % hhmm,
                    ", %s 기준 — 진행 중인 기간" % hhmm) if cung_ngay else
                   (", tính đến %s ngày %s — kỳ đang mở" % (hhmm, hn), ", as of %s on %s — period still open" % (hhmm, hn),
                    ", %s %s 기준 — 진행 중인 기간" % (hn, hhmm)))[ng]
    phan = []
    if chi_so and str(chi_so).strip():
        cs = str(chi_so).strip()
        phan.append("**%s**" % (cs[:1].upper() + cs[1:]))
    if nha_may and str(nha_may).strip():
        phan.append(str(nha_may).strip())
    phan.append(ky)
    return " · ".join(phan)


def _sach(ds: Iterable[Any]) -> List[str]:
    return [str(x).strip() for x in (ds or []) if isinstance(x, str) and x.strip()]


def lap(chinh: Any, khung: Optional[str] = None, mac_dinh_ky: Optional[str] = None,
        truoc_chinh: Iterable[Any] = (), ghi_chu: Iterable[Any] = (), cuoi: Iterable[Any] = ()) -> str:
    """Lap cau tra loi theo trinh tu co dinh (xem docstring module). Phan rong bi bo; khoi ghi chu / cuoi moi dong mot
    muc, cac phan cach nhau mot dong trong. Khong doi chu nao trong tung phan (so giu nguyen)."""
    khoi = []
    if isinstance(khung, str) and khung.strip():
        khoi.append(khung.strip())
    # S1 22/10: cau mac dinh ky giai thich KY -> dung NGAY SAU dong khung (khong co khung thi dung dau nhu cu)
    if isinstance(mac_dinh_ky, str) and mac_dinh_ky.strip():
        khoi.append(mac_dinh_ky.strip())
    tc = _sach(truoc_chinh)
    if tc:
        khoi.append("\n".join(tc))
    if isinstance(chinh, str) and chinh.strip():
        khoi.append(chinh.strip())
    gc = _sach(ghi_chu)
    if gc:
        khoi.append("\n".join(gc))
    cu = _sach(cuoi)
    if cu:
        khoi.append("\n".join(cu))
    return "\n\n".join(khoi)


KHOA_PHAN = "_phan_tl"   # khoa noi bo trong payload /analyze (lap_payload pop truoc khi tra / luu)
_TRUONG = ("khung", "mac_dinh_ky", "truoc_chinh", "ghi_chu", "cuoi")


def lap_payload(payload: Any) -> bool:
    """Lap chat_text cua payload /analyze tu payload[KHOA_PHAN] (+ chat_text = cau chinh). Luon bo khoa noi bo
    (KHOA_PHAN, "_time_note"). time_note_first (co cho response_blocks tach notice) = cau mac dinh ky con dung dau van
    ban hay khong — co dong khung thi khong (khoi text giu dung thu tu khung -> cau mac dinh ky). Tra True neu da lap."""
    if not isinstance(payload, dict):
        return False
    phan = payload.pop(KHOA_PHAN, None)
    tn = payload.pop("_time_note", None)
    if not isinstance(phan, dict):
        return False
    txt = lap(payload.get("chat_text") or "", **{k: phan.get(k) for k in _TRUONG if phan.get(k) is not None})
    payload["chat_text"] = txt
    if "time_note_first" in payload:
        payload["time_note_first"] = bool(isinstance(tn, str) and tn and txt.startswith(tn))
    return True
