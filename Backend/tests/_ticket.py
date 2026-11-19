# -*- coding: utf-8 -*-
"""Shared ticket builder for the E158 migration: a fake selector answers with a production-shaped
TICKET (the JSON the selection LLM returns under TOOL_SCHEMA_ENABLED=true), never with a legacy
plan. The ticket runs through the real select() path (ticket_adapter -> normalize -> validate ->
rule params), exactly like the converted suites of E138-R5B (test_truy_vet_chat, test_b09d2h).

Usage: import _ticket as tk; fs.install(lambda q: tk.ticket("san_luong", metrics=["oee"], ...))
Time words are copied verbatim from the question, never invented numbers (prompt rule)."""


def time_frame(**kw):
    """A ticket time frame with every field present (empty unless given)."""
    t = {"kieu": "khong_co", "nguyen_van": "", "don_vi": "", "vi_tri": "",
         "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "",
         "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "",
         "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
         "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""}
    t.update(kw)
    return t


def named_day(verbatim, day="", month="", year=""):
    """Named date / month frame, e.g. named_day('thang 8/2026', month='thang 8', year='2026')."""
    return time_frame(kieu="ngay_ten", nguyen_van=verbatim, ngay_nguyen_van=day,
                      thang_nguyen_van=month, nam_nguyen_van=year)


def today(verbatim="hôm nay"):
    """Today as a ky_lich frame (don_vi ngay, vi_tri nay)."""
    return time_frame(kieu="ky_lich", nguyen_van=verbatim, don_vi="ngay", vi_tri="nay")


def yesterday(verbatim="hôm qua"):
    """Yesterday as a ky_lich frame (don_vi ngay, vi_tri truoc)."""
    return time_frame(kieu="ky_lich", nguyen_van=verbatim, don_vi="ngay", vi_tri="truoc")


def range_(start, end):
    """Absolute range frame; endpoints are verbatim date words parsed by the adapter's time engine."""
    return time_frame(kieu="khoang", nguyen_van="từ %s đến %s" % (start, end),
                      tu_nguyen_van=start, den_nguyen_van=end)


def calendar_period(verbatim, unit, position):
    """Relative calendar frame, e.g. calendar_period('thang nay', 'thang', 'nay')."""
    return time_frame(kieu="ky_lich", nguyen_van=verbatim, don_vi=unit, vi_tri=position)


def ticket(tool=None, sentence_kind="du_lieu", metrics=(), objects=(), factory="",
           tf=None, group_by=(), sort=None, scope=(), reference="khong",
           calculation=None, display=None, missing=(), unclear=()):
    """One full ticket. objects entries: {'loai': ..., 'nguyen_van': ...}; scope entries:
    {'khoa': ..., 'gia_tri': ..., 'nguyen_van': ...}; sort: {'chieu': 'tang'|'giam', ...}."""
    return {"loai_cau": sentence_kind, "cong_cu": tool or "", "chi_so": list(metrics),
            "y_dinh": "", "nha_may": factory, "nha_may_nguyen_van": factory,
            "thoi_gian": tf if tf is not None else time_frame(),
            "doi_tuong": [dict(d) for d in objects], "pham_vi": [dict(p) for p in scope],
            "chia_theo": list(group_by),
            "sap_xep": dict(sort) if sort else {"chieu": "", "so_luong_nguyen_van": ""},
            "phep_tinh": calculation if calculation is not None else {"loai": "", "muc_tieu_nguyen_van": ""},
            "hien_thi": display if display is not None else {"ten_ma": "", "bieu_do": "", "an_cot": []},
            "tham_chieu": reference, "thieu": list(missing),
            "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": list(unclear)}

def render_result(metrics=(), sort=None, tf=None, calculation=None):
    """An about-the-previous-table ticket (loai_cau ve_ket_qua, refers to the previous turn)."""
    return ticket(None, sentence_kind="ve_ket_qua", metrics=metrics, tf=tf, sort=sort,
                  reference="cau_truoc", calculation=calculation)


def selector_reply(q):
    """Generic fake-selector reply for the BAI54-family suites (E158): map a question to the
    production-shaped ticket the real selector would emit for it. Returns None for anything else
    (the suite's own no-LLM guard then applies, as before). Test input building only."""
    import re
    if not isinstance(q, str):
        return None
    fc = "TMS" if "TMS" in q else ("DJVN" if "DJVN" in q else "")  # empty: factory comes from request context
    yd = yesterday("yesterday" if "yesterday" in q else "hôm qua")
    m = re.search(r"truy vết serial (\S+)", q)
    if m:
        return ticket("truy_vet", objects=[{"loai": "serial", "nguyen_van": m.group(1)}])
    m = re.search(r"lot (\S+) đi qua", q)
    if m:
        return ticket("truy_vet", objects=[{"loai": "lo", "nguyen_van": m.group(1)}])
    m = re.search(r"truy vết nhãn (\S+)", q)
    if m:
        return ticket("truy_vet", objects=[{"loai": "nhan", "nguyen_van": m.group(1)}])
    if "total loss" in q:
        return ticket("loi", metrics=["total_loss_qty"], factory=fc, tf=yd, group_by=["line"])
    if "sản lượng" in q or "production quantity" in q:
        return ticket("san_luong", metrics=["actual_production_qty"], factory=fc, tf=yd, group_by=["line"])
    if "lỗi theo line" in q:
        return ticket("loi", metrics=["defect_count"], factory=fc, tf=yd, group_by=["line"])
    if "tồn kho" in q:
        # GS E680(5) / owner E430: stock with no period is CURRENT stock and the real LLM does not
        # invent a period, so a today frame is set only when the question states a period word
        # (copied verbatim); otherwise the ticket carries no time frame.
        word = next((w for w in ("hôm nay", "hom nay", "hiện tại", "hien tai", "today", "current",
                                 "오늘", "현재") if w in q), "")
        return ticket("ton_kho", factory=fc, tf=today(word) if word else None)
    if "nhập kho" in q:
        return ticket("nhap_kho", factory=fc, tf=yd)
    if "dừng máy" in q:
        return ticket("dung_may", metrics=["loss_minutes"], factory=fc, tf=yd, group_by=["line"])
    if "OEE theo line" in q or "OEE by line" in q:
        return ticket("oee", metrics=["oee"], factory=fc, tf=yd, group_by=["line"])
    if q.strip() == "hôm qua thì sao?":
        # Follow-up turn: the selector re-emits the previous data tool with the new (yesterday)
        # time frame and the follow-up reference set.
        return ticket("san_luong", metrics=["actual_production_qty"], tf=yesterday(), reference="cau_truoc")
    if "goods receipt" in q:  # English: goods receipt yesterday -> nhap_kho
        return ticket("nhap_kho", factory=fc, tf=yesterday("yesterday"))
    if "inventory by line" in q:  # English: stock by line now -> ton_kho
        return ticket("ton_kho", factory=fc)
    if "OEE" in q and "라인별" in q:  # Korean: OEE by line yesterday
        return ticket("oee", metrics=["oee"], factory=fc, tf=yesterday("어제"), group_by=["line"])
    if "생산량" in q:  # Korean: production quantity by line yesterday
        return ticket("san_luong", metrics=["actual_production_qty"], factory=fc,
                      tf=yesterday("어제"), group_by=["line"])
    m = re.search(r"시리얼 (\S+) 추적", q)  # Korean: trace serial <code>
    if m:
        return ticket("truy_vet", objects=[{"loai": "serial", "nguyen_van": m.group(1)}])
    if "đếm serial" in q:  # serial count, no machine named -> the service asks back; no MES call either way
        return ticket("dem_serial", metrics=["so_serial"], factory=fc, tf=yd)
    if "시리얼 몇 개" in q:  # Korean: how many serials yesterday
        return ticket("dem_serial", metrics=["so_serial"], factory=fc, tf=yesterday("어제"))
    return None


def chitchat(sentence_kind="chao_hoi"):
    """A non-data ticket (greeting / general chat)."""
    return ticket(None, sentence_kind=sentence_kind)

