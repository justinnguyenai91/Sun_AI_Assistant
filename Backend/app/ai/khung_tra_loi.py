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

import logging
import math
import re
import unicodedata
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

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


MA_NGON_NGU = ("vi", "en", "ko")  # chi so cua ngon_ngu() -> ma ngon ngu


def ngon_ngu(locale: Any) -> int:
    """0 = vi, 1 = en, 2 = ko. MOT cho duy nhat chuan hoa locale (luat C24L): rong / None / khoang trang -> vi (mac dinh
    cua app); tien to vi -> vi, ko -> ko; MOI locale khac ("fr", "ja", ...) -> en. Moi noi trong module va moi noi goi
    (response_blocks, chan_so, nhieu_line, ...) di qua day."""
    if isinstance(locale, bool):  # tang duoi (nguong_gia_dinh ...) con truyen co is_vi: True = vi, False = en
        return 0 if locale else 1
    if locale is not None and not isinstance(locale, str):  # khong phai chuoi locale (so, doi tuong...) -> mac dinh vi
        return 0
    # bo ky tu rong (Unicode nhom Cf: zero-width, BOM...) va khoang trang truoc khi doc tien to
    loc = "".join(c for c in locale if unicodedata.category(c) != "Cf").strip().lower() if locale else ""
    loc = loc or "vi"
    return 0 if loc.startswith("vi") else (2 if loc.startswith("ko") else 1)


def ngon_tu(is_vi: Any, lang: Any = None) -> str:
    """Tang duoi con mang co is_vi (+ locale goc `lang`): is_vi -> "vi"; khong thi locale goc neu la ko, con lai "en"
    (luat C24L qua ngon_ngu; "vi..." ma is_vi sai van ra en nhu cu). MOT cho doi (is_vi, lang) -> ma ngon ngu."""
    if is_vi:
        return "vi"
    return "ko" if ngon_ngu(lang) == 2 else "en"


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


# Frame-line labels (E799): ONE source for the label opening the frame line,
# per entity and locale (vi, en, ko). Vietnamese / English are the exact bare
# labels the frame line used before (no "data" word); Korean is the label the
# product already served for the same entity. app.py reads this table only:
# it keeps no local (vi, en) pair and strips no locale prefix or suffix.
FRAME_LABELS = {
    "production": ("sản lượng", "production", "\uc0dd\uc0b0\ub7c9"),
    "oee": ("OEE", "OEE", "OEE"),
    "serial_count": ("số serial", "serial count", "\uc2dc\ub9ac\uc5bc \uc218"),
    "trace": ("truy vết", "trace", "\ucd94\uc801"),
    "loss_time": ("loss time (thời gian dừng máy)", "downtime (loss time)",
                  "\uc124\ube44 \uc815\uc9c0 \uc2dc\uac04"),
    "defect": ("lỗi", "defects", "\ud488\uc9c8 \ubd88\ub7c9"),
    "maintenance": ("lượt bảo trì", "maintenance records", "\ubcf4\uc804"),
    "inspection": ("phiếu kiểm tra chất lượng", "inspection records",
                   "\ud488\uc9c8 \uac80\uc0ac"),
    "goods_receipt": ("phiếu nhập kho", "goods receipts", "\uc785\uace0"),
    "goods_issue": ("phiếu xuất kho", "goods issues", "\ucd9c\uace0"),
}


def frame_label(entity: Any, locale: Any = "vi") -> Optional[str]:
    """Bare frame-line label for an entity in the reply locale, or None for an
    unknown entity (the frame line then opens with the factory / period)."""
    trip = FRAME_LABELS.get(str(entity or ""))
    if not trip:
        return None
    return trip[ngon_ngu(locale)]


def dong_khung(chi_so: Optional[str], nha_may: Optional[str], d_from: Any, d_to: Any, locale: Any = "vi",
               now: Any = None, today: Optional[date] = None) -> str:
    """Dong 1 (khung): "**Sản lượng** · TMS · hôm nay 21/10/2026, tính đến 21:37 — kỳ đang mở".
    Khong co from/to (bang ton hien tai...) -> "hiện tại lúc HH:MM ngày dd/mm". Khong bao gio rong."""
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
        # GS E367: no from/to = current stock -> stamp the day as well, so the
        # reader knows Sun means the stock right now (HH:MM on dd/mm, VN time).
        ddmm = today.strftime("%d/%m")
        ky = ("hiện tại lúc %s ngày %s" % (hhmm, ddmm), "current, as of %s on %s" % (hhmm, ddmm),
              "현재, %s %s 기준" % (ddmm, hhmm))[ng]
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


def dong_khoang_het_ca(d_from: Any, gio_tu: Any, d_to: Any, gio_den: Any, locale: Any = "vi") -> str:
    """GS E889 item 3: the line stating the actual window of a het_ca
    answer, both ends as 'HH:MM dd/mm/yyyy' taken from the resolved
    frame. The frame line (dong_khung) names only the days, so a window
    crossing midnight would otherwise never state its real hours.
    Empty when any end is missing or unreadable."""
    f, t = _ngay(d_from), _ngay(d_to)
    gt, gd = str(gio_tu or "").strip()[:5], str(gio_den or "").strip()[:5]
    if not f or not t or len(gt) != 5 or len(gd) != 5 or gt[2] != ":" or gd[2] != ":":
        return ""
    return cau("khoang_het_ca", locale,
               tu="%s %s" % (gt, f.strftime("%d/%m/%Y")),
               den="%s %s" % (gd, t.strftime("%d/%m/%Y")))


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


# ---------------------------------------------------------------- BAI 49 (G4): MOT bo dung cau khong qua LLM
# Hai noi can cau tra loi khong qua LLM cho CUNG mot ban nhan dinh: app (LLM chet — Groq 429 / quota) va chan_so (cau
# LLM co so la, viet lai khong sach). Truoc day moi noi tu dung cau rieng va lech nhau: app chi in tong (bo trang thai
# nguong + xep hang, H7383.3), chan_so khong phan biet "nguong anh dat" / "nguong da duyet" (H53). Ca hai goi bo nay;
# moi dong dung tu so lieu co cau truc cua nhan_dinh (khong tai dung nhan_dinh.van_ban: do la loi dan cho LLM, co
# "Σ ÷", "chi neu so, khong ket luan", va chi co vi/en).
_TEN_KO = {"plan_attainment": "계획 달성률", "defect": "불량률", "yield": "수율", "oee": "OEE", "oa": "OA",
           "op": "OP(성능)", "oq": "OQ", "defect_ppm": "불량 ppm", "tien_do_po": "생산지시 진척률",
           "fulfillment": "충족률", "ng_iqc": "IQC 불량률", "pass_rate": "IQC 합격률", "pm_hoan_thanh": "PM 완료율",
           "pm_dung_han": "PM 적기 완료율", "phut_dung": "정지 시간", "so_lan_dung": "정지 횟수",
           "gio_dung": "정지 시간(시간)", "giay_dung": "정지 시간(초)", "scrap": "폐기품", "san_luong": "생산량",
           "so_loi": "불량 수", "nang_suat": "생산성", "cycle": "Cycle time", "tact": "Tact time",
           "chenh_ke_hoach": "계획 대비 차이", "ton_kho": "재고", "thieu_vat_tu": "부족 수량", "cham_po": "PO 지연"}
_DON_VI = {"en": {"phút": "min", "lần": "times", "giờ": "h", "giây": "s", "ngày": "days", "pcs/giờ": "pcs/h"},
           "ko": {"phút": "분", "lần": "회", "giờ": "시간", "giây": "초", "ngày": "일", "pcs/giờ": "pcs/시간"}}
_MAU = {
    "vi": {"tong": "- %s toàn bảng: %s.", "dat": "- %s theo %s: %d dòng đạt, %d dòng không đạt.",
           "xh": "- %s cao nhất: %s; thấp nhất: %s.", "ky_mo": "- Kỳ đang mở: số liệu là tiến độ tính đến hiện tại.",
           "ky_mo_den": "- Kỳ đang mở: số liệu là tiến độ tính đến %s.",
           "bang": "Đã lấy %d dòng dữ liệu", "bang_tong": " — tổng: ",
           "khong_ai": "(Phần nhận xét bằng AI tạm thời không khả dụng.)",
           "toi_thieu": "Đã lấy %d dòng dữ liệu.", "khong_dong": "Không có dòng dữ liệu nào cho câu hỏi này."},
    "en": {"tong": "- %s, whole table: %s.", "dat": "- %s against %s: %d rows meet it, %d rows do not.",
           "xh": "- %s highest: %s; lowest: %s.", "ky_mo": "- Period still running: figures are progress so far.",
           "ky_mo_den": "- Period still running: figures are progress up to %s.",
           "bang": "Fetched %d rows", "bang_tong": " — totals: ",
           "khong_ai": "(AI commentary temporarily unavailable.)",
           "toi_thieu": "Fetched %d rows of data.", "khong_dong": "No data rows for this question."},
    "ko": {"tong": "- %s (전체): %s.", "dat": "- %s %s 대비: 달성 %d행, 미달 %d행.",
           "xh": "- %s 최고: %s; 최저: %s.", "ky_mo": "- 기간 진행 중: 현재까지의 진행 수치입니다.",
           "ky_mo_den": "- 기간 진행 중: %s까지의 진행 수치입니다.",
           "bang": "데이터 %d행을 가져왔습니다", "bang_tong": " — 합계: ",
           "khong_ai": "(AI 해설을 일시적으로 사용할 수 없습니다.)",
           "toi_thieu": "데이터 %d행을 가져왔습니다.", "khong_dong": "이 질문에 해당하는 데이터 행이 없습니다."},
}
# Nguon nguong doc tu nhan_dinh (muc trang_thai["nguong"]["nguon"]): (nguoi dung dat, da duyet) — H53
_NHAN_NGUON = {"vi": ("ngưỡng anh đặt", "ngưỡng đã duyệt"), "en": ("the threshold you set", "the approved threshold"),
               "ko": ("설정하신 기준", "승인된 기준")}

# Ten lay tu du lieu (ten line/may/model/chi so) ghep thang vao cau: bo ky tu vo hinh (loai Cf/Cs, vd ZWSP/RLO/
# surrogate le), thay moi khoang trang/ky tu dieu khien bang mot dau cach, gop, bo dau cuoi, cat 40 ky tu roi bo
# khoang trang cuoi lan nua.
_RE_SACH_TEN = re.compile(r"[\s\x00-\x1f\x7f]+")


def _lang(locale: Any) -> str:
    """vi / en / ko theo ngon_ngu (C24L: locale la -> en; rong -> vi)."""
    return ("vi", "en", "ko")[ngon_ngu(locale)]


def _sach_ten(v: Any) -> str:
    if v is None:
        return ""
    if not isinstance(v, str):
        v = str(v)
    v = "".join(c for c in v if unicodedata.category(c) not in ("Cf", "Cs"))
    return _RE_SACH_TEN.sub(" ", v).strip()[:40].strip()


def _ten(t: str, lang: str) -> Optional[str]:
    from app.planner import chi_so
    m = chi_so.SO.get(t) or {}
    if lang == "ko":
        v = _TEN_KO.get(t)
    else:
        v = m.get("ten_vi" if lang == "vi" else "ten_en")
    if not (isinstance(v, str) and v.strip()):
        return None
    return _sach_ten(v) or None


def _gia_tri(v: Any, t: str, lang: str) -> Optional[str]:
    from app.ai import nhan_dinh as _nd
    from app.planner import chi_so
    x = chi_so.so(v)
    if x is None or x != x or x in (float("inf"), float("-inf")):
        return None
    s = _nd._fmt(x, lang == "vi")
    dv = (chi_so.SO.get(t) or {}).get("don_vi", "") or ""
    if dv == "%":
        return s + "%"
    dv = _DON_VI.get(lang, {}).get(dv, dv)
    return (s + " " + dv) if dv else s


def _nhan_nguong(n: Any, t: str, lang: str) -> str:
    """'ngưỡng anh đặt (≥ 95%)' / 'the approved threshold (≤ 2%)' / '승인된 기준(80%..90%)'. Gia tri nguong la ->
    chi nhan nguon."""
    from app.ai import nhan_dinh as _nd
    n = n if isinstance(n, dict) else {}
    nhan = _NHAN_NGUON[lang][0 if n.get("nguon") == _nd.NGUON_GIA_DINH else 1]
    lo, hi = (_gia_tri(n["min"], t, lang) if "min" in n else None), (_gia_tri(n["max"], t, lang) if "max" in n else None)
    txt = ("%s..%s" % (lo, hi)) if lo and hi else (("≥ " + lo) if lo and "max" not in n else
                                                   (("≤ " + hi) if hi and "min" not in n else ""))
    if not txt:
        return nhan
    return (nhan + "(%s)" if lang == "ko" else nhan + " (%s)") % txt


def dong_nhan_dinh(nd: Any, locale: Any) -> List[str]:
    """Cac dong cau tu ban nhan dinh, theo trinh tu: ky mo, ty le toan bang (Σ/Σ), dat / khong dat theo NGUON nguong
    (ky dong), xep hang cao / thap nhat. nd khong phai dict -> []. Moi dong mot dong that (ten da sach)."""
    if not isinstance(nd, dict):
        return []
    from app.ai import nhan_dinh as _nd
    lang = _lang(locale)
    m = _MAU[lang]
    out: List[str] = []
    if nd.get("ky_mo"):
        den = _sach_ten(nd.get("tinh_den")) if nd.get("tinh_den") is not None else ""
        out.append(m["ky_mo_den"] % den if den else m["ky_mo"])
    for t, g in (nd.get("tong") or {}).items() if isinstance(nd.get("tong"), dict) else []:
        if not (isinstance(g, dict) and g.get("gop")):
            continue
        ten, gt = _ten(str(t), lang), _gia_tri(g.get("gia_tri"), str(t), lang)
        if ten and gt:
            out.append(m["tong"] % (ten, gt))
    if not nd.get("ky_mo") and nd.get("co_nguong"):
        # dem theo (chi so, nguong): hai nguon / hai muc nguong cua cung chi so la hai dong, khong gop
        dem: Dict[tuple, List[int]] = {}
        for x in nd.get("trang_thai") or []:
            if isinstance(x, dict) and x.get("trang_thai") in (_nd.TT_DAT, _nd.TT_KHONG_DAT):
                t = str(x.get("chi_so"))
                d = dem.setdefault((t, _nhan_nguong(x.get("nguong"), t, lang)), [0, 0])
                d[0 if x["trang_thai"] == _nd.TT_DAT else 1] += 1
        for (t, nhan), (a, b) in dem.items():
            ten = _ten(t, lang)
            if ten:
                out.append(m["dat"] % (ten, nhan, a, b))
    for x in (nd.get("xep_hang") or [])[:3]:
        if not isinstance(x, dict):
            continue
        t = str(x.get("chi_so"))
        ten = _ten(t, lang)

        def _ds(ds):
            ps = []
            for it in (ds or [])[:3]:
                if isinstance(it, (list, tuple)) and len(it) == 2:
                    gt = _gia_tri(it[1], t, lang)
                    nm = _sach_ten(it[0])
                    if gt and nm:
                        ps.append("%s (%s)" % (nm, gt))
            return ", ".join(ps)
        cao, thap = _ds(x.get("cao_nhat")), _ds(x.get("thap_nhat"))
        if ten and cao and thap:
            out.append(m["xh"] % (ten, cao, thap))
    return out


def la_cot_ty_le(c: Any) -> bool:
    """Cot ty le / trung binh: khong bao gio cong (B65-1: 30 dong plan_attainment_percent cong thanh 2.700)."""
    c = str(c)
    return ("%" in c or c.endswith("_pct") or c.endswith("_percent") or c.lower().startswith("avg")
            or "Tact" in c)


def _dong_bang(rows: List[dict], lang: str) -> str:
    """'Đã lấy N dòng dữ liệu — tổng: <cot so luong> = X; ...' — tong 3 cot SO LUONG dau tien (cot ty le khong cong;
    ty le toan bang lay tu nhan dinh, dong_nhan_dinh)."""
    from app.ai import nhan_dinh as _nd
    from app.planner import chi_so as _chi_so
    from app.response_blocks import column_label
    cols: List[Any] = []
    for r in rows:
        for c in r.keys():
            if c not in cols:
                cols.append(c)
    so = [c for c in cols
          if any(isinstance(r.get(c), (int, float)) and not isinstance(r.get(c), bool) for r in rows)
          and str(c).lower() not in ("version", "ordercount") and not la_cot_ty_le(c)]
    bits = []
    for c in so[:3]:
        # chi_so.so: int qua lon (10**400) / NaN / inf -> None (float() tran se nem OverflowError, vo ca cau)
        vals = [_chi_so.so(r.get(c)) for r in rows
                if isinstance(r.get(c), (int, float)) and not isinstance(r.get(c), bool)]
        tot = sum(v for v in vals if v is not None)  # sum (khong fsum): tran ra inf, fsum nem OverflowError
        if math.isfinite(tot):
            # B95: nhan cot theo ngon ngu (BAI 56 v5: ko co nhan ko rieng), khong in khoa tho totalPlanQty. So cung
            # dinh dang voi cac dong nhan dinh ben duoi (vi "1.500", en "1,500") — truoc day luon "1,500", doc nhu 1,5
            bits.append("%s = %s" % (column_label(str(c), lang),
                                     _nd._fmt(float(round(tot)), lang == "vi")))
    m = _MAU[lang]
    return (m["bang"] % len(rows)) + ((m["bang_tong"] + "; ".join(bits)) if bits else "") + "."


def cau_du_phong(rows: Any, nd: Any, locale: Any) -> str:
    """Cau tra loi khi LLM chet (Groq 429 / quota) ma bang co so: dong bang (so dong + tong cot so luong), cac dong
    cua ban nhan dinh (dong_nhan_dinh — cung bo dung voi chan_so.cau_mau), dong 'nhan xet AI tam khong kha dung'."""
    lang = _lang(locale)
    ds = [r for r in (rows if isinstance(rows, list) else []) if isinstance(r, dict)]
    return "\n".join([_dong_bang(ds, lang)] + dong_nhan_dinh(nd, lang) + [_MAU[lang]["khong_ai"]])


def cau_toi_thieu(so_dong: Any, locale: Any) -> str:
    """B106 sua 3 (bao_dam_co_chu): cau toi thieu khi phan hoi co khoi du lieu ma KHONG co chu nao ("Đã lấy N dòng dữ
    liệu." / "Không có dòng dữ liệu nào cho câu hỏi này."), cau theo ngon ngu nguoi hoi. BAI 49: cau tra loi cho nguoi
    dung chi dung o day (response_blocks goi ham nay, khong giu chuoi mau rieng). Chieu phu thuoc: response_blocks ->
    khung_tra_loi (nhap dau file); khung_tra_loi chi nhap response_blocks tre (trong ham, _dong_bang) nen khong vong."""
    m = _MAU[_lang(locale)]
    return (m["toi_thieu"] % so_dong) if so_dong else m["khong_dong"]


# ---------------------------------------------------------------- KHOAN-411C (7.3): MES screen answers (layer C)
# The app.py screen branch calls these builders with the structured
# result of screen_service.answer_screen_question. Every user-facing
# sentence comes from _CAU (ontology.yaml khung.cau_chung); the builders
# only pick the sentence and fill it with data values (screen name/code,
# path, parameter names + values, VN period). No numbers are computed
# here: row totals come from _dong_bang, which reads the rows.

def dong_bang_man_hinh(rows, locale):
    """Table line for screen rows: row count + totals of quantity columns."""
    ds = [r for r in (rows if isinstance(rows, list) else []) if isinstance(r, dict)]
    return _dong_bang(ds, _lang(locale))


def cau_man_hinh_chan(reason, screen, locale, detail=""):
    """Fixed blocked sentence for a screen read; reason is the service reason."""
    name = str(screen or "").strip()
    det = str(detail or "").strip()
    if reason == "no_permission":
        return cau("screen_no_permission", locale, screen=name)
    if reason == "role_unknown":
        return cau("screen_role_unknown", locale)
    if reason == "data_api_masked":
        return cau("screen_blocked_masked", locale, screen=name)
    if reason == "period_not_supported":
        return cau("screen_blocked_period", locale, screen=name, detail=det)
    if reason == "filter_not_supported":
        return cau("screen_blocked_filter", locale, screen=name, detail=det)
    return cau("screen_blocked_other", locale, screen=name, detail=det or str(reason or ""))


def cau_man_hinh_hoi(reason, screen, locale, candidates=(), example="", missing=()):
    """Ask-back sentence for a screen read. candidates are 'Name (CODE)'
    suggestions; example is a suggested date/month from the clock."""
    name = str(screen or "").strip()
    sugg = ", ".join(str(c).strip() for c in (candidates or []) if str(c).strip())
    if reason == "unknown_screen":
        return cau("screen_unknown", locale, screen=name, screens=sugg)
    if reason == "ambiguous_screen":
        return cau("screen_ambiguous", locale, screen=name, screens=sugg)
    if reason == "missing_params":
        miss = [str(m).strip() for m in (missing or [])]
        if miss == ["month"]:
            return cau("screen_missing_month", locale, screen=name, example=example)
        return cau("screen_missing_period", locale, screen=name, example=example)
    return cau("screen_pick_api", locale, screen=name)


def khoi_nguon_man_hinh(name, code, path, params, period, locale):
    """B54 source note for a screen read: screen code + name, path template
    without host, names + values of the parameters actually sent, VN period."""
    if period:
        return cau("screen_source", locale, name=name, code=code, path=path,
                   params=params, period=period)
    return cau("screen_source_no_period", locale, name=name, code=code,
               path=path, params=params)


def cau_man_hinh_ly_do(fields, screen, params, locale):
    """Field/param-level why: which data fields the numbers come from, and
    with which parameters. fields/params are already formatted strings."""
    return cau("screen_why", locale, fields=fields, screen=screen, params=params)


# ---------------------------------------------------------------- KHOAN-MAN-HINH-DUOC-XEM-SUA-V1: viewable-screen list (layer C)
# The app.py danh_sach_man_hinh branch calls these builders with the
# structured result of screen_service.list_viewable_screens /
# check_one_screen. Every user-facing sentence lives in _CAU below (vi/en/ko
# triples in this file, following the pattern of the other _CAU entries);
# the builders only pick the sentence and fill it with data values (screen
# name/code, role path). Menu names come from menu_en as-is; a missing
# menu_en shows the code plus the role path, never an invented name.

def dong_bang_man_hinh_duoc_xem(entries, locale):
    """List text for viewable screens: lead sentence, grouped Name (CODE) lines.

    Entries are already sorted by (group, name, code). A group header is the
    group's first menu segment; an entry without a name shows CODE (role path).
    """
    lines = [cau("danh_sach_man_hinh", locale)]
    group = None
    for e in (entries or []):
        if not isinstance(e, dict):
            continue
        g = str(e.get("group") or "").strip()
        if g != group:
            group = g
            if g:
                lines.append(g + ":")
        name = str(e.get("name") or "").strip()
        code = str(e.get("code") or "").strip()
        path = str(e.get("role_path") or "").strip()
        if name:
            lines.append("%s (%s)" % (name, code))
        elif path:
            lines.append("%s (%s)" % (code, path))
        else:
            lines.append(code)
    return "\n".join(lines)


def cau_man_hinh_duoc_xem_chan(reason, locale):
    """Fixed sentence when the screen list could not be retrieved."""
    return cau("danh_sach_man_hinh_loi", locale)


def cau_man_hinh_duoc_xem_rong(locale):
    """Fixed sentence when the role grants no viewable screen."""
    return cau("danh_sach_man_hinh_rong", locale)


def cau_man_hinh_duoc_xem_quyen(screen, allowed, locale):
    """Yes/no sentence for one screen; screen is 'Name (CODE)' or a code."""
    if allowed:
        return cau("man_hinh_duoc_xem", locale, screen=screen)
    return cau("man_hinh_khong_duoc_xem", locale, screen=screen)


def cau_man_hinh_duoc_xem_khong_ro(screen, locale):
    """Fixed sentence when the named screen is not in the catalog."""
    return cau("man_hinh_khong_co", locale, screen=screen)


# ---------------------------------------------------------------- BAI 56: MOT noi dung cau cho nguoi dung, du vi/en/ko
# BAI 49 moi gom cau tra loi KHONG qua LLM ve hai noi; con lai app.py / chan_so / response_blocks / nguong_gia_dinh
# van tu chon cau theo `is_vi` (ko lui im lang ve tieng Anh) va cau loi MES viet tay trung CAU_THEO_MA. Tu nay:
#  - moi cau co mau (vi, en, ko) o day, goi bang cau(ma, locale, **tham_so); ko khong con lui ve en;
#  - cau theo MA LOI khoa bang hang cua app.adapters.errors (khong bang chuoi tran);
#  - tests/test_bai56.py (AST) quet app/ va that bai neu mot cho moi chon cau-theo-ngon-ngu ngoai file nay, tru
#    danh sach ngoai le co ly do.
# Mau dung %(ten)s; ky tu % that viet %%. Mau khong tham so duoc dung nguyen (khong qua toan tu %).
from app.adapters import errors  # noqa: E402  — errors khong import gi -> khong vong


def chon_cap(vi: Any, en: Any, locale: Any) -> Any:
    """Cap (vi, en) do tang duoi (adapter / ngoai le mang theo e.vi, e.en) dang dung: ko lui ve en — MOT cho duy nhat
    cho chuyen lui nay (tang duoi chua co ban ko)."""
    return vi if ngon_ngu(locale) == 0 else en


_LOAI_BIEU_DO = {"bar": ("cột", "bar", "막대"), "line": ("đường", "line", "선"), "pie": ("tròn", "pie", "원형")}


def ten_loai_bieu_do(loai: Any, locale: Any) -> str:
    """Ten loai bieu do theo ngon ngu; loai la thi tra nguyen van."""
    b = _LOAI_BIEU_DO.get(str(loai))
    return b[ngon_ngu(locale)] if b else str(loai)


def _cau_chung(ma: str) -> tuple:
    """Cau (vi, en, ko) doc tu nguon chu chung: ontology.yaml, muc khung.cau_chung.

    MUSE-43-FIX-L2 item 2: the Korean text of a shared sentence lives in the
    common text source, not as a literal in this module (BAI 59 ratchet).
    """
    import os

    from ..yaml_chat import nap_chat  # BAI58: every config YAML loads through yaml_chat

    path = os.path.join(os.path.dirname(__file__), "..", "config", "ontology.yaml")
    with open(path, encoding="utf-8") as handle:
        doc = nap_chat(handle) or {}
    entry = (((doc.get("khung") or {}).get("cau_chung") or {}).get(ma)) or {}
    return (str(entry["vi"]), str(entry["en"]), str(entry["ko"]))


# ---- E882 (GS E882, phuong an A cua BAO-KHOANH-E880B): goi y cat_pham_vi co moc cu the.
_THANG_EN = ("January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December")


def khoang_ke_tiep(tu_ap: Any, yeu_cau: Any, thang: Any) -> Optional[tuple]:
    """Khoang lien truoc khoang da ap dung (cat_pham_vi): cung do dai `thang`
    thang, ket thuc ngay truoc `tu_ap` (applied_from), khong lui qua `yeu_cau`
    (requested_from). Tra (tu, den) dang date, hoac None khi thieu du lieu
    (tu_ap / yeu_cau khong doc duoc, thang khong phai so duong, khoang rong).
    THUAN: khong doc trang thai, khong goi ngoai."""
    a, r = _ngay(tu_ap), _ngay(yeu_cau)
    try:
        m = int(thang)
    except (TypeError, ValueError):
        return None
    if a is None or r is None or m <= 0:
        return None
    # B64-8: month arithmetic lives in time_expressions only (dot14 merge).
    from app.planner import time_expressions as _te
    bat_dau = _te._shift_months(a, -m)
    ket_thuc = a - timedelta(days=1)
    if bat_dau < r:
        bat_dau = r
    if bat_dau > ket_thuc:
        return None
    return (bat_dau, ket_thuc)


def _moc_hien_thi(d_from: date, d_to: date, locale: Any) -> str:
    """Chuoi moc nguoi dung go lai duoc: tron thang -> thang/nam o ca hai dau;
    lech ngay -> ngay day du. Cac dang nay doi_moc doc duoc (kiem o test_e882)."""
    idx = ngon_ngu(locale)
    from app.planner import time_expressions as _te  # B64-8: month end from one place
    tron = d_from.day == 1 and d_to == _te._month_range(d_to.year, d_to.month)[1]
    if tron:
        if idx == 0:
            return "từ tháng %d/%d đến tháng %d/%d" % (d_from.month, d_from.year, d_to.month, d_to.year)
        if idx == 2:
            return "%d\ub144 %d\uc6d4\ubd80\ud130 %d\ub144 %d\uc6d4\uae4c\uc9c0" % (d_from.year, d_from.month, d_to.year, d_to.month)
        return "from %s %d to %s %d" % (_THANG_EN[d_from.month - 1], d_from.year, _THANG_EN[d_to.month - 1], d_to.year)
    if idx == 0:
        return "từ %s đến %s" % (d_from.strftime("%d/%m/%Y"), d_to.strftime("%d/%m/%Y"))
    if idx == 2:
        return "%d\ub144 %d\uc6d4 %d\uc77c\ubd80\ud130 %d\ub144 %d\uc6d4 %d\uc77c\uae4c\uc9c0" % (d_from.year, d_from.month, d_from.day, d_to.year, d_to.month, d_to.day)
    return "from %s to %s" % (d_from.isoformat(), d_to.isoformat())


_GOI_Y_CAT_CU = ("Cần xa hơn, bạn hỏi theo từng giai đoạn nhé.",
                 "Ask per-period for older history.",
                 "\ub354 \uc774\uc804 \uae30\ub85d\uc740 \uae30\uac04\ubcc4\ub85c \uc9c8\ubb38\ud574 \uc8fc\uc138\uc694.")


def _goi_y_cat(locale: Any, tu_ap: Any, yeu_cau: Any, thang: Any) -> str:
    """Cau goi y cua cat_pham_vi: moc cu the cua khoang ke tiep khi tinh duoc
    tu (tu, yeu_cau, thang); thieu du lieu -> cau goi y cu."""
    idx = ngon_ngu(locale)
    kt = khoang_ke_tiep(tu_ap, yeu_cau, thang)
    if kt is None:
        return _GOI_Y_CAT_CU[idx]
    moc = _moc_hien_thi(kt[0], kt[1], locale)
    if idx == 0:
        return "Cần xa hơn, bạn hỏi *%s* nhé." % moc
    if idx == 2:
        return "\ub354 \uc774\uc804 \uae30\ub85d\uc740 *%s* \uc9c8\ubb38\ud574 \uc8fc\uc138\uc694." % moc
    return "For older history, ask *%s*." % moc


_CAU: Dict[str, tuple] = {
    # ---- tra loi khong qua LLM trong app.py
    "xep_hang_thap": ("**%(ten)s** có **%(chi_so)s = %(gt)s** — thấp nhất trong %(n)d dòng của bảng vừa xem.",
                      "**%(ten)s** has **%(chi_so)s = %(gt)s** — lowest of %(n)d rows in the table above.",
                      "**%(ten)s**의 **%(chi_so)s = %(gt)s** — 방금 본 표의 %(n)d개 행 중 가장 낮습니다."),
    "xep_hang_cao": ("**%(ten)s** có **%(chi_so)s = %(gt)s** — cao nhất trong %(n)d dòng của bảng vừa xem.",
                     "**%(ten)s** has **%(chi_so)s = %(gt)s** — highest of %(n)d rows in the table above.",
                     "**%(ten)s**의 **%(chi_so)s = %(gt)s** — 방금 본 표의 %(n)d개 행 중 가장 높습니다."),
    "ke_tiep": ("Kế tiếp:", "Next:", "다음:"),
    "bo_dong_dien": ("Không xếp hạng %(n)d dòng toàn 0 / trống (tháng %(ds)s — có thể là tháng không có dữ liệu).",
                     "%(n)d all-zero / empty row(s) not ranked (month %(ds)s — likely no data).",
                     "값이 모두 0이거나 비어 있는 %(n)d개 행은 순위에서 제외했습니다 (월 %(ds)s — 데이터가 없는 달일 수 있음)."),
    "tinh_tu_bang": ("_(Trả lời tính trực tiếp từ bảng; phần bình luận bằng AI đang tạm bận.)_",
                     "_(Computed directly from the table; AI commentary is busy.)_",
                     "_(표에서 직접 계산한 답변입니다. AI 해설은 현재 사용할 수 없습니다.)_"),
    "bang_gan_nhat_ai_ban": (
        "Bảng gần nhất có %(n)d dòng với các cột: %(cot)s. Hiện phần phân tích bằng AI đang bận nên mình chưa diễn giải "
        "được — bạn thử lại sau ít phút, hoặc hỏi kèm chiều cần xem (ví dụ 'theo line').",
        "The last table has %(n)d rows with columns: %(cot)s. AI analysis is busy right now — retry shortly, or ask "
        "with a dimension (e.g. 'by line').",
        "가장 최근 표에는 %(n)d개 행과 다음 열이 있습니다: %(cot)s. 지금은 AI 분석이 바빠 해석해 드리지 못했습니다 — "
        "잠시 후 다시 시도하시거나 보고 싶은 기준(예: 'line별')을 함께 질문해 주세요."),
    "chat_ban": (
        "Mình đang bận xử lý, bạn hỏi lại giúp mình nhé. Nếu cần số liệu, bạn nêu rõ nhà máy (TMS/DJVN) và mốc thời gian "
        "giúp mình.",
        "I'm busy at the moment — please try again. For data, tell me the factory (TMS/DJVN) and the period.",
        "지금 처리 중이라 바쁩니다. 다시 질문해 주세요. 데이터가 필요하시면 공장(TMS/DJVN)과 기간을 알려 주세요."),
    "token_hong": (
        "Token MES gửi kèm không hợp lệ nên Sun không truy vấn MES thay bạn. Bạn đăng nhập lại MES rồi hỏi lại.",
        "The MES token sent with this request is invalid, so Sun did not query the MES on your behalf. Please sign in "
        "to the MES again and retry.",
        "함께 전송된 MES 토큰이 유효하지 않아 Sun은 사용자 대신 MES를 조회하지 않았습니다. "
        "MES에 다시 로그인한 후 다시 질문해 주세요."),
    # HF-B1: MES rejected the asker's own token (401/601, expired or invalid) -> whole turn stopped, no numbers
    # Text lives in ontology.yaml khung.cau_chung (BAI 59 ratchet: no new Hangul literals here)
    "token_het_han": _cau_chung("token_het_han"),
    # 7.2 slice C: per-question MES call limit reached -> screen read stopped (text in ontology.yaml)
    "screen_call_limit": _cau_chung("screen_call_limit"),
    # KHOAN-411C (7.3): MES screen answers (layer C) — text in ontology.yaml khung.cau_chung (BAI 59 ratchet).
    "screen_no_permission": _cau_chung("screen_no_permission"),
    "screen_role_unknown": _cau_chung("screen_role_unknown"),
    "screen_unknown": _cau_chung("screen_unknown"),
    "screen_ambiguous": _cau_chung("screen_ambiguous"),
    "screen_missing_period": _cau_chung("screen_missing_period"),
    "screen_missing_month": _cau_chung("screen_missing_month"),
    "screen_pick_api": _cau_chung("screen_pick_api"),
    "screen_blocked_masked": _cau_chung("screen_blocked_masked"),
    "screen_blocked_period": _cau_chung("screen_blocked_period"),
    "screen_blocked_filter": _cau_chung("screen_blocked_filter"),
    "screen_blocked_other": _cau_chung("screen_blocked_other"),
    "screen_source": _cau_chung("screen_source"),
    "screen_source_no_period": _cau_chung("screen_source_no_period"),
    "screen_why": _cau_chung("screen_why"),
    # KHOAN-MAN-HINH-DUOC-XEM-SUA-V1: viewable-screen list answers (layer C).
    # Korean is written with \u escapes (no literal Hangul in this file).
    "danh_sach_man_hinh": ("Bạn được xem các màn hình sau:",
                           "You can view the following screens:",
                           "\ub2e4\uc74c \ud654\uba74\uc744 \ubcfc \uc218 \uc788\uc2b5\ub2c8\ub2e4:"),
    "danh_sach_man_hinh_rong": ("Bạn chưa được cấp quyền xem màn hình nào.",
                                "You have not been granted permission to view any screen.",
                                "\ubcfc \uc218 \uc788\ub3c4\ub85d \ud5c8\uc6a9\ub41c \ud654\uba74\uc774 \uc5c6\uc2b5\ub2c8\ub2e4."),
    "danh_sach_man_hinh_loi": ("Không lấy được danh sách màn hình.",
                              "The screen list could not be retrieved.",
                              "\ud654\uba74 \ubaa9\ub85d\uc744 \uac00\uc838\uc62c \uc218 \uc5c6\uc2b5\ub2c8\ub2e4."),
    "man_hinh_duoc_xem": ("Bạn được xem màn hình %(screen)s.",
                          "You can view screen %(screen)s.",
                          "%(screen)s \ud654\uba74\uc744 \ubcfc \uc218 \uc788\uc2b5\ub2c8\ub2e4."),
    "man_hinh_khong_duoc_xem": ("Bạn không được xem màn hình %(screen)s.",
                                "You cannot view screen %(screen)s.",
                                "%(screen)s \ud654\uba74\uc744 \ubcfc \uc218 \uc5c6\uc2b5\ub2c8\ub2e4."),
    "man_hinh_khong_co": ("Không tìm thấy màn hình %(screen)s trong danh mục.",
                          "Screen %(screen)s was not found in the catalog.",
                          "\uce74\ud0c8\ub85c\uadf8\uc5d0\uc11c %(screen)s \ud654\uba74\uc744 \ucc3e\uc744 \uc218 \uc5c6\uc2b5\ub2c8\ub2e4."),
    # KHOAN-410A (4.10a): how-to question, no knowledge source yet (text in ontology.yaml khung.cau_chung)
    "chua_co_tri_thuc": _cau_chung("chua_co_tri_thuc"),
    # KHOAN-GAN-NHAT (GS E249): nearest day with data / empty over 90 days (text in ontology.yaml)
    "nearest_day_with_data": _cau_chung("nearest_day_with_data"),
    "no_matching_data_in_90_days": _cau_chung("no_matching_data_in_90_days"),
    # KHOAN-GAN-NHAT-V4 (GS E266): latest trong ky ghi ro ma trong ky rong (text in ontology.yaml)
    "no_matching_data_in_period": _cau_chung("no_matching_data_in_period"),
    # BAI 54 (gop sun/job e4f9f174): ghi chu luot OEE phu bi MES tu choi token / quyen nguoi hoi (planner ghep OEE)
    "oee_ghep_token": (
        "Không ghép được OEE: token MES của bạn hết hạn hoặc không hợp lệ; bảng chỉ có sản lượng.",
        "Could not attach OEE: your MES token expired or is invalid; the table shows output only.",
        "OEE를 결합하지 못했습니다: MES 토큰이 만료되었거나 유효하지 않아 표에는 생산량만 표시됩니다."),
    "oee_ghep_quyen": (
        "Không ghép được OEE: tài khoản của bạn không có quyền xem dữ liệu OEE / dừng máy trên MES; bảng chỉ có sản "
        "lượng.",
        "Could not attach OEE: your account has no permission to view OEE / downtime data in MES; the table shows "
        "output only.",
        "OEE를 결합하지 못했습니다: 계정에 MES의 OEE / 설비 정지 데이터 조회 권한이 없어 표에는 생산량만 표시됩니다."),
    # MUSE-35-G2: multi-metric answer parts (design section 6). One line names every unsupported item; each item
    # carries its own reason phrase, so a mixed list still fits on one line. Clarify lines ask again per plan code.
    # Design 4.3 law 6: an element missing from the warehouse and not found in
    # the MES catalogue (or with no catalogue endpoint available at all).
    "kg_not_in_catalog": _cau_chung("kg_not_in_catalog"),
    # KHOAN-DANHMUC-TEN: named variants for the G3 catalogue step only (text in ontology.yaml).
    "kg_catalog_not_found": _cau_chung("kg_catalog_not_found"),
    "kg_catalog_unchecked": _cau_chung("kg_catalog_unchecked"),
    # GS E249 (3): unchecked-filter answer sentences (text in ontology.yaml, next to kg_catalog_unchecked).
    "unchecked_filter_no_data": _cau_chung("unchecked_filter_no_data"),
    "unchecked_filter_unverified": _cau_chung("unchecked_filter_unverified"),
    "unchecked_filter_direct_note": _cau_chung("unchecked_filter_direct_note"),
    # E50: shared KG resolver sentences (text lives in ontology.yaml khung.cau_chung).
    "kg_station_suggest": _cau_chung("kg_station_suggest"),
    "kg_ask_choose": _cau_chung("kg_ask_choose"),
    # KHOAN-DANH-MUC: catalogue answers + grouped scan counts (text lives in ontology.yaml khung.cau_chung).
    "dm_station_line": _cau_chung("dm_station_line"),
    "dm_station_line_grouped": _cau_chung("dm_station_line_grouped"),
    "dm_line_stations": _cau_chung("dm_line_stations"),
    "dm_line_empty": _cau_chung("dm_line_empty"),
    "dm_machine_station": _cau_chung("dm_machine_station"),
    "dm_machine_station_noline": _cau_chung("dm_machine_station_noline"),
    "dm_process_stations": _cau_chung("dm_process_stations"),
    "dm_factory_lines": _cau_chung("dm_factory_lines"),
    "dm_no_lines": _cau_chung("dm_no_lines"),
    "dm_warehouse_unavailable": _cau_chung("dm_warehouse_unavailable"),
    "dm_missing_factory": _cau_chung("dm_missing_factory"),
    # E312: frameless danh_muc plan naming no ticket object asks back (one code).
    "dm_missing_object": ("B\u1ea1n cho m\u00ecnh bi\u1ebft t\u00ean tr\u1ea1m, line hay m\u00e1y c\u1ea7n h\u1ecfi nh\u00e9.",
                          "Please tell me the name of the station, line or machine you want to ask about.",
                          "\uc54c\uc544\ubcf4\uace0 \uc2f6\uc740 \uc2a4\ud14c\uc774\uc158, \ub77c\uc778 \ub610\ub294 \uc124\ube44\uc758 \uc774\ub984\uc744 \uc54c\ub824 \uc8fc\uc138\uc694."),
    "dm_station_noline": _cau_chung("dm_station_noline"),
    "dm_machine_nostation": _cau_chung("dm_machine_nostation"),
    "dm_process_empty": _cau_chung("dm_process_empty"),
    # MUSE-B108: rerun / corrected-question note, via the shared text source.
    "rerun_previous": _cau_chung("rerun_previous"),
    "rerun_clarify_prefix": _cau_chung("rerun_clarify_prefix"),
    "multi_unsupported": ("Chưa trả được: %(names)s.",
                          "Not covered yet: %(names)s.",
                          "아직 답변할 수 없습니다: %(names)s."),
    "multi_reason_no_tool": ("chưa có công cụ", "no tool yet", "도구 없음"),
    "multi_reason_not_recognized": ("chưa nhận ra chỉ số này", "metric not recognised", "지표를 인식하지 못함"),
    "multi_reason_ask_separately": ("cần hỏi riêng", "ask separately", "별도 질문 필요"),
    "wh_unreceived_docs": ("Có %(n)s kế hoạch chưa nhập kho lần nào.",
                           "There are %(n)s planned documents not yet received even once.",
                           "아직 한 번도 입고되지 않은 계획 문서가 %(n)s건 있습니다."),
    # E312-A1: gr/gi without a scope type asks back (one code for both views).
    "wh_hoi_loai": ("Chưa rõ loại nhập / xuất kho cần xem: nhập kho thì cho mình biết mua hàng hay sản xuất, "
                    "xuất kho thì cho mình biết đối tác là nhà cung cấp, khách hàng hay nội bộ nhé.",
                    "It is not clear which receipt / issue type to show: for goods receipt, tell me purchase "
                    "or production; for goods issue, tell me whether the partner is a vendor, a customer or internal.",
                    "\uc5b4\ub5a4 \uc785\uace0 / \ucd9c\uace0 \uc720\ud615\uc744 \ubcf4\uc5ec\ub4dc\ub9b4\uc9c0 \uc54c \uc218 \uc5c6\uc2b5\ub2c8\ub2e4. \uc785\uace0\ub294 \uad6c\ub9e4 \uc785\uace0\uc778\uc9c0 \uc0dd\uc0b0 \uc785\uace0\uc778\uc9c0, \ucd9c\uace0\ub294 \uac70\ub798\ucc98\uac00 \ud611\ub825\uc0ac, \uace0\uac1d\uc0ac, \ub0b4\ubd80 \uc911 \uc5b4\ub514\uc778\uc9c0 \uc54c\ub824 \uc8fc\uc138\uc694."),
    "multi_clarify_no_period": (
        "Bạn cho mình mốc thời gian của câu này nhé (ví dụ hôm nay, tuần này, ngày 20/10).",
        "Please tell me the period for this question (for example today, this week, 20/10).",
        "이 질문의 기간을 알려 주세요 (예: 오늘, 이번 주, 10/20)."),
    "multi_clarify_mixed_periods": (
        "Câu này có nhiều mốc thời gian khác nhau cho từng chỉ số, mình chưa trả chung được. Bạn hỏi từng chỉ số "
        "với một mốc thời gian, hoặc cho mình một mốc chung nhé.",
        "This question uses different periods for different metrics, so I cannot answer them together. Please ask "
        "each metric with one period, or give me a single shared period.",
        "이 질문은 지표마다 기간이 달라 함께 답변할 수 없습니다. 지표마다 하나의 기간으로 따로 질문해 주시거나, "
        "공통 기간 하나를 알려 주세요."),
    "multi_clarify_too_many_metrics": (
        "Câu này có quá nhiều chỉ số, mình chưa trả hết trong một lần được. Bạn tách thành từng câu ít chỉ số hơn nhé.",
        "This question has too many metrics for one answer. Please split it into questions with fewer metrics.",
        "이 질문은 한 번에 답변하기에는 지표가 너무 많습니다. 지표를 줄여 나눠서 질문해 주세요."),
    "multi_run_error": ("%(ten)s: %(loi)s.", "%(ten)s: %(loi)s.", "%(ten)s: %(loi)s."),
    # MUSE-51-G3-FIX N4: generic detail for the multi_run_error fallback,
    # used instead of the exception class name (which goes to the log only).
    "multi_run_error_detail": ("chưa trả được dữ liệu, bạn thử lại sau ít phút",
                               "the data could not be returned; please try again in a few minutes",
                               "데이터를 가져오지 못했습니다. 잠시 후 다시 시도해 주세요"),
    # MUSE-51-G3: frame scope wiring (design 5.1 section 3.5). Blocked metric:
    # metric key, lowest level key, parent node name from the KG index.
    "frame_51_blocked": ("%(metric)s chỉ có tới cấp %(level)s (%(parent)s).",
                         "%(metric)s only reaches the %(level)s level (%(parent)s).",
                         "%(metric)s은(는) %(level)s 수준까지만 있습니다 (%(parent)s)."),
    "frame_51_no_permission": ("Bạn không có quyền xem dữ liệu của nhà máy %(factory)s nên mình không truy vấn nhà máy đó.",
                               "You do not have permission to view %(factory)s data, so that factory was not queried.",
                               "%(factory)s 데이터에 대한 권한이 없습니다. 해당 공장은 조회하지 않았습니다."),
    "frame_51_factory_title": ("Nhà máy %(factory)s", "Factory %(factory)s", "%(factory)s 공장"),
    "frame_51_note": ("%(lines)s", "%(lines)s", "%(lines)s"),
    "frame_51_no_total": ("Chưa cộng tổng vì chưa khai báo loại chỉ số trong cấu hình.",
                            "No cross-factory total was added because the metric kind is not declared in the configuration.",
                            "지표 종류가 설정에 선언되어 있지 않아 공장 합계를 추가하지 않았습니다."),
    # MUSE-51-G5: a factory left out of the cross-factory total, with the reason.
    "frame_51_total_missing": ("Nhà máy %(factory)s không có trong dòng tổng: %(reason)s",
                               "Factory %(factory)s is not in the total: %(reason)s",
                               "%(factory)s 공장은 합계에 포함되지 않았습니다: %(reason)s"),
    "frame_51_total_missing_error": ("không lấy được dữ liệu từ MES.",
                                     "its data could not be read from MES.",
                                     "MES에서 데이터를 가져오지 못했습니다."),
    "frame_51_total_missing_empty": ("không có dữ liệu trong kỳ này.",
                                     "it has no data for this period.",
                                     "이 기간에 데이터가 없습니다."),
    "frame_51_total_missing_no_numbers": ("có dòng dữ liệu nhưng không có số cộng được.",
                                          "it returned rows but no number that can be added up.",
                                          "데이터 행은 있지만 합산할 수 있는 숫자가 없습니다."),
    "frame_51_total_missing_metric": ("Nhà máy %(factory)s không có trong dòng tổng %(metric)s: %(reason)s",
                                      "Factory %(factory)s is not in the %(metric)s total: %(reason)s",
                                      "%(factory)s 공장은 %(metric)s 합계에 포함되지 않았습니다: %(reason)s"),
    # R4 resolved ticket summary (BAI 56): wording of the analysis prompt's
    # ticket block. Vietnamese / English keep the exact wording
    # resolved_ticket_summary used to build inline; Korean is new.
    "resolved_ticket_tool": ("công cụ (tên nội bộ, không in cho người dùng) %(tool)s",
                             "tool (internal name, do not show to the user) %(tool)s",
                             "도구 (내부 이름, 사용자에게 표시하지 않음) %(tool)s"),
    "resolved_ticket_factory": ("nhà máy %(factory)s",
                                "factory %(factory)s",
                                "공장 %(factory)s"),
    "resolved_ticket_period": ("kỳ %(period)s",
                               "period %(period)s",
                               "기간 %(period)s"),
    "resolved_ticket_group_by": ("nhóm theo %(group_by)s",
                                 "group by %(group_by)s",
                                 "그룹 기준 %(group_by)s"),
    "resolved_ticket_header": ("TÓM TẮT PHIẾU ĐÃ GIẢI (chỉ dùng các giá trị này, không suy thêm): %(bits)s.",
                               "RESOLVED TICKET SUMMARY (use only these values, do not infer more): %(bits)s.",
                               "해결된 티켓 요약 (이 값들만 사용하고 추가로 추론하지 마세요): %(bits)s."),
    "resolved_ticket_previous": ("\nCâu hỏi trước đó (câu nối tiếp, chỉ dùng nguyên văn): %(question)s",
                                 "\nPrevious question (follow-up, use verbatim): %(question)s",
                                 "\n이전 질문 (후속 질문, 원문 그대로 사용): %(question)s"),

    "ve_bieu_do": ("Biểu đồ %(loai)s theo **%(x)s** cho bảng bạn vừa xem (%(y)s).",
                   "%(loai)s chart by **%(x)s** for the table you just viewed (%(y)s).",
                   "방금 보신 표를 **%(x)s** 기준 %(loai)s 차트로 그렸습니다 (%(y)s)."),
    "ve_bieu_do_duoc": ("Được. ", "Yes. ", "네. "),
    # 1B.6: the understanding call failed (Groq rate limit / network): never a period menu, never a guess
    "llm_busy": ("Sun đang quá tải, bạn gửi lại câu hỏi sau %(n)d giây nhé.",
                 "Sun is overloaded right now; please send your question again in %(n)d seconds.",
                 "Sun이 지금 과부하 상태입니다. %(n)d초 후에 질문을 다시 보내 주세요."),
    # 1B.6: the LLM answered but its plan was unusable: ask the user to restate, do not route by regex
    "llm_unclear": ("Mình chưa hiểu rõ câu hỏi. Bạn nói rõ giúp mình cần xem số liệu gì (ví dụ sản lượng, lỗi, OEE), "
                    "ở nhà máy nào và trong khoảng thời gian nào nhé.",
                    "I did not quite understand the question. Please say which data you need (e.g. output, defects, "
                    "OEE), for which factory and which period.",
                    "질문을 정확히 이해하지 못했습니다. 어떤 데이터(예: 생산량, 불량, OEE)를 어느 공장, 어느 기간으로 "
                    "보실지 알려 주세요."),
    # 1B-G1: ask-back replies built from data (previous turn / frame / same-day tools), never a fixed menu
    "ask_back_nhac": ("Bạn vừa hỏi: “%(cau)s”. Mình vẫn cần %(thieu)s, bạn nói rõ giúp mình nhé.",
                     "You just asked: “%(cau)s”. I still need %(thieu)s — could you tell me?",
                     "방금 질문하신 내용: “%(cau)s”. 아직 %(thieu)s이(가) 필요합니다. 알려 주세요."),
    "ask_back_loi": ("Lúc nãy bạn hỏi: “%(cau)s” nhưng mình chưa trả lời được (%(ly_do)s). Bạn nói rõ thêm giúp mình nhé.",
                    "You just asked: “%(cau)s”, but I could not answer it (%(ly_do)s). Could you say a bit more?",
                    "방금 질문하신 “%(cau)s”에 답하지 못했습니다 (%(ly_do)s). 조금 더 자세히 알려 주세요."),
    "ask_back_chua_hieu": ("Mình chưa hiểu rõ “%(cum)s”. ",
                           "I did not quite understand “%(cum)s”. ",
                           "“%(cum)s”을(를) 정확히 이해하지 못했습니다. "),
    "ask_back_nha_may": ("Nhà máy bạn đang xem là %(nha_may)s. ",
                         "The factory you are looking at is %(nha_may)s. ",
                         "보고 계신 공장은 %(nha_may)s입니다. "),
    "ask_back_goi_y": ("Hôm nay bạn đã xem %(cong_cu)s, bạn muốn xem tiếp gì?",
                       "Today you already looked at %(cong_cu)s — what would you like to see next?",
                       "오늘 이미 %(cong_cu)s을(를) 보셨습니다. 다음으로 무엇을 보시겠습니까?"),
    "ask_back_mo": ("Bạn nói rõ giúp mình cần xem số liệu gì nhé.",
                    "Please tell me which data you would like to see.",
                    "어떤 데이터를 보시고 싶은지 알려 주세요."),
    # 1B-G1: labels for the still-missing slot, and reasons a question failed
    "ask_back_thieu_factory": ("nhà máy", "the factory", "공장"),
    "ask_back_thieu_may": ("máy", "the machine", "설비"),
    "ask_back_thieu_khung_gio": ("khung giờ", "the time window", "시간대"),
    "ask_back_thieu_topic": ("chủ đề cần xem", "the topic", "주제"),
    "ask_back_thieu_table": ("bảng dữ liệu", "the data table", "데이터 표"),
    "ask_back_thieu_period": ("kỳ", "the period", "기간"),
    "ask_back_thieu_line": ("line", "the line", "라인"),
    "ask_back_thieu_ma": ("mã", "the code", "코드"),
    "ask_back_thieu_tram": ("trạm", "the station", "워크스테이션"),
    "ask_back_thieu_loai_so_lieu": ("loại số liệu", "the kind of data", "데이터 종류"),
    # 1B-G1 (S2): a phrase naming several tools (ontology.ambiguous_phrases) -> list them, ask the period too
    "ask_back_nhap_nhang": ("“%(cum)s” có thể là %(lua_chon)s. Bạn muốn xem loại nào, trong khoảng thời gian nào?",
                            "“%(cum)s” could mean %(lua_chon)s. Which one would you like, and for which period?",
                            "“%(cum)s”은(는) %(lua_chon)s 중 하나일 수 있습니다. 어느 것을, 어떤 기간으로 보시겠습니까?"),
    "ask_back_hoac": (" hoặc ", " or ", " 또는 "),
    "ask_back_cong_cu_nhap_kho": ("nhập kho hàng mua", "purchase receipts", "구매 입고"),
    "ask_back_cong_cu_hang_dang_ve": ("hàng đang về theo PO", "incoming deliveries on purchase orders", "입고 예정 발주"),
    # 1B-G1-v2: a requires_one object named in the frame but not found in the catalogue
    "ask_back_khong_tim_thay": ("Mình không tìm thấy “%(cum)s” trong danh mục, bạn kiểm tra lại tên giúp mình nhé.",
                                "I could not find “%(cum)s” in the catalogue — could you check the name?",
                                "“%(cum)s”을(를) 목록에서 찾을 수 없습니다. 이름을 다시 확인해 주세요."), 
    "ask_back_lydo_busy": ("Sun đang quá tải", "Sun is overloaded", "Sun 과부하"),
    "ask_back_lydo_no_data": ("không có số liệu", "there was no data", "데이터 없음"),
    "ask_back_lydo_error": ("đã xảy ra lỗi", "an error occurred", "오류 발생"),
    "ve_bieu_do_chua_co_bang": (
        "Mình vẽ được biểu đồ cột / đường / tròn từ bảng dữ liệu. Bạn hỏi số liệu trước (ví dụ “sản lượng hôm nay theo "
        "line”), rồi bảo “vẽ biểu đồ cột” là mình dựng ngay trên bảng đó.",
        "I can draw bar / line / pie charts from a data table. Ask for the data first (e.g. \"production today by "
        "line\"), then say \"draw a bar chart\".",
        "데이터 표로 막대 / 선 / 원형 차트를 그릴 수 있습니다. 먼저 데이터를 질문해 주세요 (예: “오늘 line별 생산량”). "
        "그런 다음 “막대 차트 그려줘”라고 하시면 바로 그려 드립니다."),
    "ngoai_pham_vi_duoi": (
        "\n\nMình trả lời được: sản lượng, kế hoạch vs thực tế, OEE, lỗi, dừng máy, nhập/xuất kho, tồn kho, cân đối vật "
        "tư, kiểm tra chất lượng, bảo trì, lịch sản xuất và hàng đang về.",
        "\n\nI can answer: output, plan vs actual, OEE, defects, downtime, goods receipt/issue, inventory, material "
        "coverage, quality inspection, maintenance, production schedule and inbound deliveries.",
        "\n\n답변 가능한 항목: 생산량, 계획 대비 실적, OEE, 불량, 설비 정지, 입고/출고, 재고, 자재 충족, 품질 검사, "
        "보전, 생산 일정, 입고 예정."),
    "nha_may_la": (
        "Mình không biết nhà máy \"%(ten)s\". Hiện Sun đọc được dữ liệu của TMS và DJVN (và hai môi trường thử "
        "FAC01_CLOUD, DJVN1_CLOUD). Bạn muốn xem nhà máy nào?",
        "I do not know factory \"%(ten)s\". Sun covers TMS and DJVN (plus test environments FAC01_CLOUD and "
        "DJVN1_CLOUD). Which factory do you mean?",
        "\"%(ten)s\" 공장은 알 수 없습니다. 현재 Sun은 TMS와 DJVN(그리고 테스트 환경 FAC01_CLOUD, DJVN1_CLOUD)의 "
        "데이터를 조회할 수 있습니다. 어느 공장을 보시겠습니까?"),
    "cdk_co_tat": (
        "Số lượt quét chỉ có trong kho bản sao (kỳ đã đóng sổ); MES API không có chỉ số này và Sun chưa mở tra kho trong "
        "chat.",
        "Scan counts only exist in the warehouse copy (closed periods); the MES API has no such metric and Sun has not "
        "enabled warehouse lookup in chat yet.",
        "스캔 횟수는 사본 창고(마감된 기간)에만 있으며 MES API에는 이 지표가 없고, Sun은 아직 채팅에서 창고 조회를 "
        "열지 않았습니다."),
    "truy_vet_nhieu_ma": ("Bạn muốn truy vết mã nào? Mỗi lần mình truy một mã:",
                          "Which code should I trace? I trace one code at a time:",
                          "어느 코드를 추적하시겠습니까? 한 번에 하나의 코드만 추적합니다:"),
    "truy_vet_ma_loi": (
        "Mã cần truy vết không hợp lệ (quá 100 ký tự, có ký tự điều khiển / vô hình hoặc là danh sách). Bạn gõ lại đúng "
        "một mã nhé, ví dụ *truy vết nhãn ABC123*.",
        "The code to trace is invalid (over 100 characters, contains control / invisible characters or is a list). "
        "Please retype one code, e.g. *trace label ABC123*.",
        "추적할 코드가 올바르지 않습니다 (100자 초과, 제어 / 보이지 않는 문자 포함 또는 목록). 코드 하나만 다시 "
        "입력해 주세요. 예: *라벨 ABC123 추적*."),
    "truy_vet_thieu_ma": (
        "Bạn muốn truy vết mã nào? Ghi rõ mã, ví dụ *truy vết nhãn ABC123* (nhãn sản phẩm → PO → lô vật tư → NCC) hoặc "
        "*lô L123 đã dùng cho sản phẩm nào*.",
        "Which code should I trace? Name it, e.g. *trace label ABC123* (product label → PO → material lots → supplier) "
        "or *which products used lot L123*.",
        "어느 코드를 추적하시겠습니까? 코드를 명확히 적어 주세요. 예: *라벨 ABC123 추적* (제품 라벨 → PO → 자재 로트 → "
        "공급사) 또는 *로트 L123을 사용한 제품은?*"),
    "ten_goi_mo_ho": ("“%(ten)s” ứng với %(n)d mã khác nhau — bạn muốn xem mã nào?\n",
                      "“%(ten)s” matches %(n)d different codes — which one do you mean?\n",
                      "“%(ten)s”에 해당하는 코드가 %(n)d개 있습니다 — 어느 코드를 보시겠습니까?\n"),
    "hoi_sau_thieu_line": (
        "Bạn muốn tìm nguyên nhân cho line nào? Ghi rõ mã line, ví dụ *vì sao lỗi line FC01 tháng 9/2026 tăng*.",
        "Which line should I analyse? Name the line code, e.g. *why did defects rise on line FC01 in September 2026*.",
        "어느 line의 원인을 찾아볼까요? line 코드를 명확히 적어 주세요. 예: *line FC01의 2026년 9월 불량이 늘어난 이유*."),
    "ky_tuong_lai": (
        "Kỳ %(ky)s chưa tới nên chưa có dữ liệu thực tế. Bạn có thể xem một kỳ đã qua (ví dụ *năm nay*, *tháng trước*) "
        "hoặc hỏi **kế hoạch** cho kỳ này.",
        "The period %(ky)s has not started yet, so there is no actual data. You can look at a past period (e.g. *this "
        "year*, *last month*) or ask for the **plan** for this period.",
        "%(ky)s은(는) 아직 오지 않아 실제 데이터가 없습니다. 지난 기간(예: 올해, 지난달)을 보시거나, "
        "이 기간의 계획을 물어보세요."),
    "ky_tuong_lai_hour": (
        "Khung giờ từ %(hour)s hôm nay chưa tới nên chưa có dữ liệu thực tế. Bạn có thể xem *từ %(hour)s hôm qua*.",
        "The window from %(hour)s today has not started yet, so there is no actual data. You can look at *from %(hour)s yesterday* instead.",
        "오늘 %(hour)s부터의 시간대는 아직 오지 않아 실제 데이터가 없습니다. *어제 %(hour)s부터*의 데이터를 보실 수 있습니다."),
    # GS E889 item 2: the closed form of the ky_tuong_lai_hour hint. The
    # window it names is one working day: from the hour yesterday to the
    # working-day start (day_end) this morning. app.py picks this key only
    # when the hour is at or after the day start; an earlier hour keeps
    # the open ky_tuong_lai_hour sentence above.
    "ky_tuong_lai_hour_khep": (
        "Khung giờ từ %(hour)s hôm nay chưa tới nên chưa có dữ liệu thực tế. Bạn có thể xem *từ %(hour)s hôm qua đến %(day_end)s sáng nay*.",
        "The window from %(hour)s today has not started yet, so there is no actual data. You can look at *from %(hour)s yesterday to %(day_end)s this morning* instead.",
        "\uc624\ub298 %(hour)s\ubd80\ud130\uc758 \uc2dc\uac04\ub300\ub294 \uc544\uc9c1 \uc624\uc9c0 \uc54a\uc544 \uc2e4\uc81c \ub370\uc774\ud130\uac00 \uc5c6\uc2b5\ub2c8\ub2e4. *\uc5b4\uc81c %(hour)s\ubd80\ud130 \uc624\ub298 %(day_end)s\uae4c\uc9c0*\uc758 \ub370\uc774\ud130\ub97c \ubcf4\uc2e4 \uc218 \uc788\uc2b5\ub2c8\ub2e4."),
    # GS E889 item 3: one line stating the actual window a het_ca answer
    # ran on (both ends as hour + day, values from the resolved frame).
    "khoang_het_ca": (
        "Khoảng đã dùng: từ %(tu)s đến %(den)s.",
        "Window used: from %(tu)s to %(den)s.",
        "\uc0ac\uc6a9\ud55c \uad6c\uac04: %(tu)s\ubd80\ud130 %(den)s\uae4c\uc9c0."),
    "ky_tuong_lai_day": (
        "Khung giờ từ %(hour)s ngày %(day)s chưa tới nên chưa có dữ liệu thực tế. Bạn có thể hỏi **kế hoạch** sản xuất cho ngày này.",
        "The window from %(hour)s on %(day)s has not started yet, so there is no actual data. You can ask for the production **plan** for that day.",
        "%(day)s %(hour)s부터의 시간대는 아직 오지 않아 실제 데이터가 없습니다. 해당 날짜의 생산 **계획**을 물어보실 수 있습니다."),
    "mac_dinh_ky": ("ℹ️ Câu hỏi không nêu mốc thời gian nên mình lấy tháng này (%(tu)s → %(den)s).",
                    "ℹ️ No period was given, so I used this month (%(tu)s → %(den)s).",
                    "ℹ️ 기간이 지정되지 않아 이번 달(%(tu)s → %(den)s)을 사용했습니다."),
    "cat_pham_vi": (
        "⚠️ Phạm vi truy vấn tối đa %(thang)s tháng/lần — mình lấy dữ liệu từ %(tu)s đến %(den)s thay vì %(yeu_cau)s. %(goi_y)s",
        "⚠️ Query window capped at %(thang)s months — data from %(tu)s to %(den)s instead of %(yeu_cau)s. %(goi_y)s",
        "⚠️ \uc870\ud68c \ubc94\uc704\ub294 \ud55c \ubc88\uc5d0 \ucd5c\ub300 %(thang)s\uac1c\uc6d4\uc785\ub2c8\ub2e4 — %(yeu_cau)s \ub300\uc2e0 %(tu)s\ubd80\ud130 %(den)s\uae4c\uc9c0\uc758 \ub370\uc774\ud130\ub97c \uac00\uc838\uc654\uc2b5\ub2c8\ub2e4. %(goi_y)s"),
    # B107 (GS E816/E817): the one common reconcile line and its clauses.
    # The line states only the mismatch part, with names taken from the
    # data (object code, real end date, factory name); the period clause
    # is neutral by rule (never "cut" / "missing").
    "lech_doi_chieu": ("%(ds)s.", "%(ds)s.", "%(ds)s."),
    "lech_khong_dong": ("không có dữ liệu cho %(ma)s", "no data for %(ma)s",
                        "%(ma)s\uc5d0 \ub300\ud55c \ub370\uc774\ud130\uac00 \uc5c6\uc2b5\ub2c8\ub2e4"),
    "lech_ky_mo": ("số thực tế tính đến %(ngay)s", "actual figures are through %(ngay)s",
                   "\uc2e4\uc81c \uc218\uce58\ub294 %(ngay)s\uae4c\uc9c0\uc785\ub2c8\ub2e4"),
    "lech_nha_may": ("nhà máy của số liệu là %(nhan)s (phiếu ghi %(yeu_cau)s)",
                     "the figures are for factory %(nhan)s (the ticket says %(yeu_cau)s)",
                     "\uc218\uce58\ub294 %(nhan)s \uacf5\uc7a5 \uae30\uc900\uc785\ub2c8\ub2e4 (\ud45c\uc5d0\ub294 %(yeu_cau)s)"),
    # E920: a requested breakdown the executed plan dropped (s4). The
    # dimension name comes from unsupported_reason.label, never hard-coded.
    "lech_chua_chia": ("Số liệu chưa chia theo %(chieu)s được", "The figures are not split by %(chieu)s",
                      "수치는 %(chieu)s 기준으로 나누어지지 않았습니다"),
    "ngay_lich": ("số ngày còn lại tính theo ngày lịch (gồm hôm nay), chưa trừ ngày nghỉ",
                  "days left are calendar days (incl. today), holidays not excluded",
                  "남은 일수는 달력 기준(오늘 포함)이며 휴일은 제외하지 않았습니다"),
    # ---- bang rong (app._empty_result_core) + dong bo loc
    "rong_chua_den": ("Kỳ %(ky)s chưa đến nên chưa thể có %(nhan)s%(noi)s.",
                      "The period %(ky)s is in the future, so there is no %(nhan)s%(noi)s yet.",
                      "%(ky)s 기간은 아직 오지 않아 %(nhan)s%(noi)s 기록이 아직 없습니다."),
    "rong_su_kien": ("**Không có %(nhan)s nào** được ghi nhận%(noi)s%(luc)s.",
                     "**No %(nhan)s** were recorded%(noi)s%(luc)s.",
                     "**%(nhan)s 기록이 없습니다**%(noi)s%(luc)s."),
    "rong_du_lieu": ("Chưa có %(nhan)s%(noi)s%(luc)s.", "No %(nhan)s%(noi)s%(luc)s.",
                     "%(nhan)s%(noi)s%(luc)s 데이터가 아직 없습니다."),
    "rong_noi": (" tại nhà máy %(ten)s", " at %(ten)s", " (%(ten)s 공장)"),
    "rong_luc": (" %(ky)s", " %(ky)s", " (%(ky)s)"),
    "ky_mo_rong": (" Kỳ này chưa kết thúc, số liệu tính đến thời điểm truy vấn.",
                   " This period is still open; figures are as of the query time.",
                   " 이 기간은 아직 끝나지 않았으며, 수치는 조회 시점 기준입니다."),
    "rong_loc_theo": (" (Truy vấn đang lọc theo %(ds)s; bỏ bớt điều kiện sẽ thấy phạm vi rộng hơn.)",
                      " (Filtered by %(ds)s; drop it for a wider view.)",
                      " (%(ds)s(으)로 필터링된 조회입니다. 조건을 줄이면 더 넓은 범위를 볼 수 있습니다.)"),
    "rong_nhan_mac_dinh": ("dữ liệu phù hợp", "matching data", "해당 데이터"),
    "ky_ngay": ("ngày %(d)s", "on %(d)s", "%(d)s"),
    "ky_thang": ("tháng %(m)d/%(y)d", "in %(m02)s/%(y)d", "%(y)d년 %(m)d월"),
    "ky_nam": ("năm %(y)d", "in %(y)d", "%(y)d년"),
    "ky_tu_thang": ("từ tháng %(m1)d/%(y1)d đến tháng %(m2)d/%(y2)d", "from %(m1_02)s/%(y1)d to %(m2_02)s/%(y2)d",
                    "%(y1)d년 %(m1)d월 ~ %(y2)d년 %(m2)d월"),
    "ky_tu_ngay": ("từ %(d1)s đến %(d2)s", "from %(d1)s to %(d2)s", "%(d1)s ~ %(d2)s"),
    "loc_nha_may": ("nhà máy %(v)s", "factory %(v)s", "%(v)s 공장"),
    "loc_ky": ("kỳ %(v)s", "period %(v)s", "기간 %(v)s"),
    "loc_chi_so": ("chỉ số: %(v)s", "metric: %(v)s", "지표: %(v)s"),
    "loc_dong": ("\n\nBộ lọc đã dùng: %(ds)s.", "\n\nFilters used: %(ds)s.", "\n\n사용한 필터: %(ds)s."),
    # ---- hoi lai ma / ten may (app._kiem_ma_go) + cau hoi lai nha may / ky (app._hoi_nha_may, app._hoi_ky)
    "ma_nhieu_danh_muc": (
        "Mã “%(ma)s” có trong nhiều danh mục của nhà máy %(nm)s (%(ds)s) — bạn muốn xem theo loại nào?",
        "Code “%(ma)s” is in several lists of factory %(nm)s (%(ds)s) — which one do you mean?",
        "코드 “%(ma)s”은(는) %(nm)s 공장의 여러 목록에 있습니다 (%(ds)s) — 어느 항목으로 보시겠습니까?"),
    "may_mo_ho": ("Tên máy này ứng với %(n)d máy ở nhà máy %(nm)s — bạn muốn xem máy nào?",
                  "This machine name matches %(n)d machines at factory %(nm)s — which one?",
                  "이 설비 이름은 %(nm)s 공장의 설비 %(n)d대와 일치합니다 — 어느 설비를 보시겠습니까?"),
    "may_khong_thay": ("Mình không tìm thấy máy đó trong danh mục máy của nhà máy %(nm)s.",
                       "I could not find that machine in the machine list of factory %(nm)s.",
                       "%(nm)s 공장의 설비 목록에서 해당 설비를 찾을 수 없습니다."),
    "may_khong_thay_goi_y": (
        " Có máy trùng tên ở nhà máy %(ds)s — bạn muốn xem nhà máy đó không? (Mình không tự đổi nhà máy.)",
        " A machine with that name exists at %(ds)s — do you want that factory? (I will not switch on my own.)",
        " 같은 이름의 설비가 %(ds)s 공장에 있습니다 — 해당 공장을 보시겠습니까? (공장은 임의로 바꾸지 않습니다.)"),
    "may_khong_thay_hoi": (" Bạn ghi rõ tên hoặc mã máy giúp mình.", " Please give the exact machine name or code.",
                           " 설비 이름이나 코드를 정확히 적어 주세요."),
    "ten_nhieu_loai": ("“%(ten)s” vừa là %(loai)s, vừa trùng tên máy ở nhà máy %(nm)s — bạn muốn xem theo cái nào?",
                       "“%(ten)s” is both a %(loai)s and a machine name at factory %(nm)s — which one do you mean?",
                       "“%(ten)s”은(는) %(loai)s이면서 %(nm)s 공장의 설비 이름이기도 합니다 — 어느 쪽으로 보시겠습니까?"),
    "may_chua_ho_tro": (
        "Sun đã nhận ra máy %(ten)s, nhưng công cụ dữ liệu cho câu này chưa hỗ trợ lọc theo máy — mình không đưa số tổng "
        "nhà máy thay thế.",
        "Sun recognised machine %(ten)s, but the data tool for this question cannot filter by machine yet — no "
        "factory-wide figure is given instead.",
        "Sun이 설비 %(ten)s을(를) 인식했지만, 이 질문의 데이터 도구는 아직 설비별 필터링을 지원하지 않습니다 — "
        "대신 공장 전체 수치를 제공하지 않습니다."),
    "may_duoc_theo_may": (" Theo máy mình xem được: %(ds)s.", " Per machine I can show: %(ds)s.",
                          " 설비별로 볼 수 있는 항목: %(ds)s."),
    "hoac": ("hoặc", "or", "또는"),
    "nhom_production": ("hệ thống production", "production", "production 시스템"),
    "nhom_test": ("hệ thống test trên cloud", "cloud test", "클라우드 test 시스템"),
    "goi_y_ky": ("hoặc ghi rõ, ví dụ *tháng 8/2026*", "or name it, e.g. *August 2026*", "또는 직접 적어 주세요, 예: *2026년 8월*"),
    # 3.2-R: one period question per tier-2 HoiLai reason, used by app._hoi_ky.
    "hoi_ky_gio_la": ("Giờ đó là mấy giờ? Bạn ghi rõ giờ giúp mình, ví dụ 8 giờ sáng.",
                     "What time is that? Please name the hour, e.g. 8 in the morning.",
                     "그 시간이 몇 시인가요? 시간을 적어 주세요, 예: 오전 8시."),
    "hoi_ky_khung_dao": ("Khoảng thời gian bị đảo (mốc sau trước mốc trước) — bạn ghi lại thứ tự giúp mình nhé, ví dụ từ tháng 8 đến tháng 9/2026.",
                        "That period is reversed (the end comes before the start) — please name it again in order, e.g. from August to September 2026.",
                        "기간 순서가 뒤바뀌었습니다 (끝이 시작보다 앞섭니다) — 순서대로 다시 적어 주세요, 예: 2026년 8월부터 9월까지."),
    "hoi_ky_ca_chua_co_lich": ("Ca này chưa có lịch ca — bạn cho mình biết ca nào và ngày nào giúp mình nhé?",
                               "No shift calendar is available for this shift — please tell me which shift and which day.",
                               "이 교대에 대한 근무 달력이 없습니다 — 어느 교대, 어느 날짜인지 알려 주세요."),
    "hoi_ky_khong_ro": ("Mình chưa hiểu rõ mốc thời gian “%(phrase)s” — bạn ghi rõ lại giúp mình nhé, ví dụ tháng 8/2026.",
                        "I could not pin down the period “%(phrase)s” — please name it again, e.g. August 2026.",
                        "기간 “%(phrase)s”을(를) 정확히 이해하지 못했습니다 — 다시 적어 주세요, 예: 2026년 8월."),
    # GS E994: the two periods of a comparison resolve to the same window
    # (E984 duplicate pair); the question names that fact and the phrase.
    "hoi_ky_hai_ky_trung": ("Hai kỳ bạn nói đang trùng nhau (%(phrase)s), cho mình mốc riêng của từng kỳ nhé.",
                        "The two periods you mentioned are the same (%(phrase)s); please give a separate time for each.",
                        "말씀하신 두 기간이 같습니다 (%(phrase)s). 기간마다 시간을 따로 알려 주세요."),
    # 3.2-R v2: one question per user-understandable tier-2 HoiLai reason (ontology khung.thoi_gian_hoi_lai).
    "hoi_ky_bat_dau_la": ("Mốc bắt đầu chưa rõ — bạn ghi rõ bắt đầu từ đâu giúp mình nhé, ví dụ từ đầu ca hoặc từ 8 giờ sáng.",
                          "The start is unclear — please name where it starts, e.g. from shift start or from 8 in the morning.",
                          "시작 시점이 불분명합니다 — 교대 시작부터 또는 오전 8시부터처럼 시작 시점을 적어 주세요."),
    "hoi_ky_het_ca_la": ("Mốc hết ca chưa rõ — bạn ghi rõ ca nào giúp mình nhé, ví dụ ca 1 hôm nay, và xác nhận muốn xem tới hết ca đó.",
                         "The shift end is unclear — please name the shift, e.g. shift 1 today, and confirm you want up to its end.",
                         "교대 종료 시점이 불분명합니다 — 오늘 1교대처럼 어느 교대인지 적어 주세요."),
    "hoi_ky_ket_thuc_la": ("Mốc kết thúc chưa rõ — bạn ghi rõ kết thúc lúc nào giúp mình nhé, ví dụ tới 12 giờ trưa hoặc tới hết ca.",
                           "The end is unclear — please name when it ends, e.g. until noon or until the end of the shift.",
                           "종료 시점이 불분명합니다 — 정오까지 또는 교대 끝까지처럼 종료 시점을 적어 주세요."),
    "hoi_ky_chua_vao_ca": ("Hôm nay chưa vào ca — bạn muốn xem ca hôm qua không?",
                            "Today's shift has not started yet — do you want yesterday's shift instead?",
                            "오늘 교대가 아직 시작되지 않았습니다 — 어제 교대를 보시겠습니까?"),
    "hoi_ky_khung_nhieu_ngay": ("Khung giờ trong ngày chỉ tính trong một ngày sản xuất — bạn muốn xem ngày nào?",
                                "An intraday window covers only one production day — which day do you want?",
                                "하루 중 시간 범위는 하나의 생산일에만 해당합니다 — 어느 날짜를 보시겠습니까?"),
    "hoi_ky_tuong_lai": ("Mốc đó nằm ở tương lai nên chưa có số thực tế — bạn muốn xem ngày đã qua nào?",
                         "That period is in the future, so there are no actual figures yet — which past day do you want?",
                         "해당 기간은 미래라 실제 수치가 아직 없습니다 — 어느 지난 날짜를 보시겠습니까?"),
    "hoi_ky_nam_mo_ho": ("Năm chưa rõ (có hai năm gần hôm nay ngang nhau) — bạn ghi rõ năm giúp mình nhé, ví dụ 2025 hay 2026.",
                         "The year is ambiguous (two years are equally near today) — please name the year, e.g. 2025 or 2026.",
                         "연도가 모호합니다 (오늘에서 같은 거리의 두 연도) — 2025년 또는 2026년처럼 연도를 적어 주세요."),
    "hoi_ky_ca_la": ("Ca chưa rõ — bạn ghi rõ ca nào giúp mình nhé, ví dụ ca 1, ca 2 hay ca đêm.",
                     "The shift is unclear — please name the shift, e.g. shift 1, shift 2, or the night shift.",
                     "교대가 불분명합니다 — 1교대, 2교대, 야간 교대처럼 교대를 적어 주세요."),
    "hoi_ky_ngay_la": ("Ngày chưa rõ — bạn ghi rõ ngày nào giúp mình nhé, ví dụ hôm nay hay hôm qua.",
                       "The day is unclear — please name the day, e.g. today or yesterday.",
                       "날짜가 불분명합니다 — 오늘 또는 어제처럼 날짜를 적어 주세요."),
    "hoi_ky_ngay_ten_la": ("Ngày tháng chưa rõ — bạn ghi rõ ngày tháng giúp mình nhé, ví dụ ngày 3 tháng 4.",
                           "The calendar date is unclear — please name it, e.g. April 3.",
                           "날짜가 불분명합니다 — 4월 3일처럼 날짜를 적어 주세요."),
    "hoi_ky_khoang_la": ("Khoảng thời gian chưa rõ ở một đầu — bạn ghi rõ cả hai đầu giúp mình nhé, ví dụ từ tháng 8 đến tháng 9/2026.",
                         "One end of the range is unclear — please name both ends, e.g. from August to September 2026.",
                         "기간의 한쪽 끝이 불분명합니다 — 2026년 8월부터 9월까지처럼 양쪽 끝을 적어 주세요."),
    # ---- out of scope (oos_* replies keyed by rule code; app._OUT_OF_SCOPE_RULES was removed in HAM-CHET V3A, GS E516)
    "oos_hr_data": ("Sun không có dữ liệu nhân sự (lương, chấm công, nghỉ phép) — MES không cung cấp phần này.",
                    "Sun has no HR data (salary, attendance, leave); the MES does not expose it.",
                    "Sun에는 인사 데이터(급여, 근태, 휴가)가 없습니다 — MES가 이 부분을 제공하지 않습니다."),
    "oos_forecast": ("Sun chỉ trả số liệu đã ghi nhận trong MES, chưa dự báo. Phần mô phỏng và dự báo nằm ở giai đoạn sau.",
                     "Sun only reports figures already recorded in the MES; forecasting is planned for a later version.",
                     "Sun은 MES에 기록된 수치만 제공하며 아직 예측은 하지 않습니다. 시뮬레이션과 예측은 이후 단계에서 "
                     "제공될 예정입니다."),
    "oos_write_action": ("Sun chỉ đọc dữ liệu MES, không tạo hay sửa bất cứ thứ gì. Thao tác này cần làm trên màn hình MES.",
                         "Sun is read-only: it never creates or edits MES data. Please do this on the MES screen.",
                         "Sun은 읽기 전용이라 MES 데이터를 생성하거나 수정하지 않습니다. 이 작업은 MES 화면에서 "
                         "진행해 주세요."),
    "oos_sop": ("Sun chưa đọc tài liệu quy trình / thông số kỹ thuật, chỉ trả lời từ số liệu MES.",
                "Sun does not read SOP or technical documents; it answers from MES data only.",
                "Sun은 절차 / 기술 사양 문서를 읽지 않으며 MES 데이터로만 답변합니다."),
    "oos_cost": ("Sun chưa có dữ liệu giá và chi phí — phần này nằm ở hệ thống kế toán, không phải MES.",
                 "Sun has no pricing or cost data; that lives in the accounting system, not the MES.",
                 "Sun에는 가격 및 비용 데이터가 없습니다 — 이 부분은 MES가 아니라 회계 시스템에 있습니다."),
    # ---- chan so (kiem soat so la)
    "nl_khong_dong": ("Line %(ds)s: không có dòng dữ liệu nào trong kết quả (không có số).",
                      "Line %(ds)s: no rows in the result (no figures).",
                      "라인 %(ds)s: 결과에 데이터가 없습니다 (수치 없음)."),
    "nl_khong_dong_them": ("và %(n)d line khác", "and %(n)d more", "외 %(n)d개"),
    # ---- truy vet nhan / lo (adapters/truy_vet_service) — vong 2 BAI56
    "tv_kho_hong": (
        "Không đọc được kho dữ liệu lúc này nên chưa truy vết được. Mình không đoán chuỗi truy vết khi chưa có dữ liệu; "
        "bạn thử lại sau nhé.",
        "The trace cannot be run right now because the data warehouse is unreadable. I will not guess a trace "
        "chain without data; please try again later.",
        "데이터 웨어하우스를 읽을 수 없어 지금은 추적할 수 없습니다. 데이터 없이 추적 경로를 추측하지 않습니다. "
        "잠시 후 다시 시도해 주세요."),
    "tv_dc_thang": ("chắc chắn (nối thẳng)", "certain (direct link)", "확실함 (직접 연결)"),
    "tv_dc_qua_po": (
        "có thể đã dùng (đã xuất cho PO, không chắc lắp vào đúng sản phẩm)",
        "may have been used (issued to the PO, not proven to be in this exact product)",
        "사용되었을 수 있음 (PO에 출고됨, 이 제품에 정확히 들어갔는지는 확인되지 않음)"),
    "tv_dc_theo_vat_tu": (
        "NCC giao vật tư này, không biết lô nào",
        "the supplier delivers this material; which lot is unknown",
        "이 자재를 공급하는 업체이며, 어느 로트인지는 알 수 없음"),
    "tv_ngay_khong_ro": ("ngày không rõ", "unknown date", "날짜 불명"),
    "tv_them_muc": (" … và %(n)d mục khác (xem bảng)", " … and %(n)d more (see table)", " … 외 %(n)d개 항목 (표 참조)"),
    "tv_cat": (
        " — **đã cắt**: chỉ lấy %(n)d mục đầu, kho có nhiều hơn",
        " — **truncated**: only the first %(n)d items, the warehouse has more",
        " — **잘림**: 처음 %(n)d개 항목만 가져왔으며 웨어하우스에는 더 있습니다"),
    "tv_nguon": (
        "_Nguồn: kho bản sao %(ngay)s (%(code)s), có thể lệch MES nếu dữ liệu được sửa sau ngày đó._",
        "_Source: warehouse copy of %(ngay)s (%(code)s); may differ from the MES if data was edited after that date._",
        "_출처: %(ngay)s 웨어하우스 사본 (%(code)s); 그 날짜 이후 데이터가 수정되었다면 MES와 다를 수 있습니다._"),
    "tv_nguoc_tieu_de": (
        "**Truy vết ngược nhãn sản phẩm `%(ma)s` (%(code)s):**",
        "**Backward trace of product label `%(ma)s` (%(code)s):**",
        "**제품 라벨 `%(ma)s` 역추적 (%(code)s):**"),
    "tv_nguoc_nhan_sp": ("- Nhãn SP: %(n)d nút%(cat)s", "- Product label: %(n)d node(s)%(cat)s",
                         "- 제품 라벨: 노드 %(n)d개%(cat)s"),
    "tv_nguoc_po": ("- PO: %(ds)s — %(dc)s%(cat)s", "- PO: %(ds)s — %(dc)s%(cat)s", "- PO: %(ds)s — %(dc)s%(cat)s"),
    "tv_nguoc_vt": (
        "- Nhãn vật tư / lô đã xuất cho PO: %(n)d nhãn, %(nlo)d lô (%(ds)s) — **%(dc)s**%(cat)s",
        "- Material labels / lots issued to the PO: %(n)d label(s), %(nlo)d lot(s) (%(ds)s) — **%(dc)s**%(cat)s",
        "- PO에 출고된 자재 라벨 / 로트: 라벨 %(n)d개, 로트 %(nlo)d개 (%(ds)s) — **%(dc)s**%(cat)s"),
    "tv_nguoc_vt_khong": ("- Nhãn vật tư / lô: không có trong kho", "- Material labels / lots: none in warehouse",
                          "- 자재 라벨 / 로트: 웨어하우스에 없음"),
    "tv_nguoc_vat_tu": ("- Vật tư: %(n)d mã (%(ds)s)%(cat)s", "- Materials: %(n)d code(s) (%(ds)s)%(cat)s",
                        "- 자재: 코드 %(n)d개 (%(ds)s)%(cat)s"),
    "tv_nguoc_ncc": ("- NCC: %(n)d (%(ds)s) — %(dc)s%(cat)s", "- Suppliers: %(n)d (%(ds)s) — %(dc)s%(cat)s",
                     "- 공급업체: %(n)d (%(ds)s) — %(dc)s%(cat)s"),
    "tv_nguoc_ncc_khong": (
        "- NCC: kho không có nhập mua cho các vật tư này",
        "- Suppliers: no purchase receipts for these materials in the warehouse",
        "- 공급업체: 웨어하우스에 이 자재의 구매 입고 내역이 없음"),
    "tv_loai_lo": ("lô", "lot", "로트"),
    "tv_loai_nhan_vt": ("nhãn vật tư", "material label", "자재 라벨"),
    "tv_xuoi_tieu_de": (
        "**Truy vết xuôi %(loai)s `%(ma)s` (%(code)s):**",
        "**Forward trace of %(loai)s `%(ma)s` (%(code)s):**",
        "**%(loai)s `%(ma)s` 순추적 (%(code)s):**"),
    "tv_xuoi_nhan_vt": ("- Nhãn vật tư khớp: %(n)d (%(ds)s)%(cat)s", "- Matching material labels: %(n)d (%(ds)s)%(cat)s",
                        "- 일치하는 자재 라벨: %(n)d (%(ds)s)%(cat)s"),
    "tv_xuoi_po": ("- PO đã nhận xuất: %(ds)s — **%(dc)s**%(cat)s", "- POs it was issued to: %(ds)s — **%(dc)s**%(cat)s",
                   "- 출고된 PO: %(ds)s — **%(dc)s**%(cat)s"),
    "tv_xuoi_nhan_sp": (
        "- Nhãn SP của các PO đó: %(n)d nhãn (%(ds)s) — mọi nhãn SP của PO, **%(dc)s**%(cat)s",
        "- Product labels of those POs: %(n)d label(s) (%(ds)s) — every product label of the PO, **%(dc)s**%(cat)s",
        "- 해당 PO의 제품 라벨: %(n)d개 (%(ds)s) — PO의 모든 제품 라벨, **%(dc)s**%(cat)s"),
    "tv_ghi_chu": ("_Ghi chú: %(g)s_", "_Note: %(g)s_", "_참고: %(g)s_"),
    "tv_vi_ma_lo": ("lô '%(ma)s'", "lot '%(ma)s'", "로트 '%(ma)s'"),
    "tv_vi_ma_nhan": ("nhãn '%(ma)s'", "label '%(ma)s'", "라벨 '%(ma)s'"),
    "tv_khong_tim_thay": (
        "Không truy vết được %(loai)s: %(ly)s.",
        "Could not trace %(loai)s (warehouse reason): %(ly)s.",
        "%(loai)s 을(를) 추적할 수 없습니다 (웨어하우스 사유): %(ly)s."),
    "tv_khong_noi_duoc": (
        "Không nối được chuỗi truy vết cho %(loai)s: %(ly)s.",
        "Could not link the trace chain for %(loai)s (warehouse reason): %(ly)s.",
        "%(loai)s 의 추적 경로를 연결할 수 없습니다 (웨어하우스 사유): %(ly)s."),
    "tv_goi_y_xuoi": (
        " Bạn có thể hỏi: *nhãn VT %(ma)s dùng vào đâu*.",
        " You can ask: *where was material label %(ma)s used*.",
        " 다음과 같이 질문할 수 있습니다: *자재 라벨 %(ma)s 은(는) 어디에 사용되었나*."),
    "tv_goi_y_nguoc": (
        " Bạn có thể hỏi: *truy vết nhãn SP %(ma)s*.",
        " You can ask: *trace product label %(ma)s*.",
        " 다음과 같이 질문할 수 있습니다: *제품 라벨 %(ma)s 추적*."),
    "tv_thieu_nha_may": (
        "Chưa rõ nhà máy nên chưa truy vết trên kho.",
        "The factory is unknown, so the trace was not run.",
        "공장을 알 수 없어 웨어하우스 추적을 실행하지 않았습니다."),
    "tv_tham_so": (
        "Câu truy vết thiếu chiều / loại mã hợp lệ nên chưa đọc kho.",
        "The trace request lacks a valid direction / code type.",
        "추적 요청에 유효한 방향 / 코드 유형이 없어 웨어하우스를 읽지 않았습니다."),
    "tv_ma_hong": (
        "Mã cần truy vết không hợp lệ (rỗng, quá %(n)d ký tự hoặc có ký tự điều khiển). Bạn gõ lại đúng mã nhãn / lô nhé.",
        "The code to trace is invalid (empty, over %(n)d characters or containing control characters). "
        "Please retype the label / lot code.",
        "추적할 코드가 올바르지 않습니다 (비어 있거나 %(n)d자를 초과하거나 제어 문자가 포함됨). "
        "라벨 / 로트 코드를 다시 입력해 주세요."),
    "tv_kho_tat": (
        "Truy vết nhãn / lô cần kho dữ liệu, kho đang tắt.",
        "Label / lot tracing needs the data warehouse, which is turned off.",
        "라벨 / 로트 추적에는 데이터 웨어하우스가 필요하지만 꺼져 있습니다."),
    "tv_routing_test": (
        "Truy vết chỉ chạy trên kho bản sao MES production (TMS / DJVN), không chạy cho %(routing)s.",
        "Tracing only runs on the MES production copy (TMS / DJVN), not %(routing)s.",
        "추적은 MES 운영 사본 (TMS / DJVN)에서만 실행되며 %(routing)s 에서는 실행되지 않습니다."),
    "tv_khong_token": (
        "Truy vết cần token MES của người hỏi để xác nhận quyền xem dữ liệu.",
        "Tracing needs the asker's MES token to confirm access.",
        "추적하려면 질문한 사용자의 MES 토큰으로 데이터 열람 권한을 확인해야 합니다."),
    "tv_token_tu_choi": (
        "MES không xác nhận quyền xem dữ liệu của token này nên chưa đọc kho để truy vết.",
        "The MES did not confirm this token's access, so the warehouse was not read.",
        "MES가 이 토큰의 데이터 열람 권한을 확인하지 않아 추적을 위해 웨어하우스를 읽지 않았습니다."),
    "tv_kho_loi": (
        "Không đọc được kho dữ liệu lúc này nên chưa truy vết được.",
        "The data warehouse could not be read right now, so no trace.",
        "지금은 데이터 웨어하우스를 읽을 수 없어 추적하지 못했습니다."),
    "tv_kho_cham": (
        "Kho dữ liệu phản hồi chậm nên chưa truy vết được. Bạn thử lại sau nhé.",
        "The data warehouse is responding slowly, so the trace could not be run yet. Please try again later.",
        "\ub370\uc774\ud130 \uc6e8\uc5b4\ud558\uc6b0\uc2a4\uac00 \ub290\ub9ac\uac8c \uc751\ub2f5\ud558\uace0 \uc788\uc5b4 \ucd94\uc801\ud558\uc9c0 \ubabb\ud588\uc2b5\ub2c8\ub2e4. \ub098\uc911\uc5d0 \ub2e4\uc2dc \uc2dc\ub3c4\ud574 \uc8fc\uc138\uc694."),
    "tv_ket_qua_la": (
        "Kết quả truy vết từ kho không đọc được.",
        "The warehouse trace result was unreadable.",
        "웨어하우스의 추적 결과를 읽을 수 없습니다."),
    # ---- KHOAN-412 (7.5): serial production-chain trace (tvs_*, own block) ----
    "tvs_title": ("Truy vết serial **%(serial)s** (%(code)s):", "Serial trace **%(serial)s** (%(code)s):",
                    "시리얼 **%(serial)s** (%(code)s) 추적:"),
    "tvs_header": ("- Line %(line)s · PO %(po)s · Mã hàng %(model)s · Lô %(lot)s",
                "- Line %(line)s · PO %(po)s · Model %(model)s · Lot %(lot)s",
                "- 라인 %(line)s · PO %(po)s · 품목 %(model)s · 로트 %(lot)s"),
    "tvs_lot_mismatch": ("- Lô %(lot)s: số thứ tự %(seq)d không khớp số PO trong ngày của mã hàng (%(n)d PO) — trả nguyên lô như MES ghi, có thể đã sửa tay.",
                    "- Lot %(lot)s: its sequence %(seq)d does not match the number of POs of the model that day (%(n)d POs) — the lot is shown exactly as MES records it; it may have been edited by hand.",
                    "- 로트 %(lot)s: 순서 %(seq)d가 해당일 품목 PO 수(%(n)d개)와 맞지 않습니다 — 로트는 MES 기록 그대로 표시되며 수작업 수정되었을 수 있습니다."),
    "tvs_step": ("- %(time)s — trạm %(station)s (%(process)s)%(equipment)s%(shift)s%(workers)s",
                 "- %(time)s — station %(station)s (%(process)s)%(equipment)s%(shift)s%(workers)s",
                 "- %(time)s — 스테이션 %(station)s (%(process)s)%(equipment)s%(shift)s%(workers)s"),
    "tvs_equipment": (" · máy %(equipment)s", " · equipment %(equipment)s", " · 설비 %(equipment)s"),
    "tvs_no_equipment": (" · trạm chưa gắn máy trong MES", " · station has no equipment attached in MES",
                      " · MES에 설비가 연결되지 않은 스테이션"),
    "tvs_shift": (" · ca %(shift)s (%(date)s)", " · shift %(shift)s (%(date)s)", " · 근무조 %(shift)s (%(date)s)"),
    "tvs_no_calendar": (" · line %(line)s không có lịch ca quanh lúc quét",
                       " · line %(line)s has no shift calendar around the scan time",
                       " · 라인 %(line)s에 스캔 시점 전후의 근무 일정이 없습니다"),
    "tvs_workers": (" · người được phân công vào công đoạn trong ca: %(names)s",
                  " · workers assigned to the process in the shift: %(names)s",
                  " · 해당 근무조 공정에 배정된 작업자: %(names)s"),
    "tvs_no_workers": (" · MES chưa ghi người làm ca đó", " · MES has no worker recorded for that shift",
                        " · MES에 해당 근무조의 작업자가 기록되어 있지 않습니다"),
    "tvs_workers_code_mismatch": (" · có phân công trong ngày nhưng khác hệ mã ca nên không nêu người",
                          " · workers are assigned that day but under a different shift-code system, so none are named",
                          " · 해당일 배정은 있으나 근무조 코드 체계가 달라 작업자를 표시하지 않습니다"),
    "tvs_unsupported": ("Line %(line)s chưa hỗ trợ truy vết serial: chỉ có tem box ở Final, không có mapping box ↔ serial.",
                        "Line %(line)s does not support serial tracing yet: only box labels exist at Final, with no box ↔ serial mapping.",
                        "라인 %(line)s는 아직 시리얼 추적을 지원하지 않습니다: Final에 박스 라벨만 있고 박스 ↔ 시리얼 매핑이 없습니다."),
    "tvs_not_found": ("Không tìm thấy lượt quét nào của serial '%(serial)s' ở %(factory)s.",
                           "No scan of serial '%(serial)s' was found at %(factory)s.",
                           "%(factory)s에서 시리얼 '%(serial)s'의 스캔을 찾을 수 없습니다."),
    "tvs_no_po": ("Chưa có PO cho serial này trong MES.",
                   "No PO for this serial in MES yet.",
                   "이 시리얼에 대한 PO가 MES에 아직 없습니다."),
    "tvs_nhieu_nha_may": ("Serial '%(serial)s' có ở các nhà máy %(factories)s. Bạn muốn xem nhà máy nào?",
                   "Serial '%(serial)s' is in factories %(factories)s. Which factory do you want to see?",
                   "시리얼 '%(serial)s'은(는) %(factories)s 공장에 있습니다. 어느 공장을 보시겠습니까?"),
    "tvs_not_found_both": ("Không tìm thấy lượt quét nào của serial '%(serial)s' ở nhà máy %(factories)s.",
                   "No scan of serial '%(serial)s' was found at factories %(factories)s.",
                   "%(factories)s 공장에서 시리얼 '%(serial)s'의 스캔을 찾을 수 없습니다."),

    "tvs_nha_may_chua_kiem": ("Nhà máy %(factories)s chưa kiểm được lúc này nên kết quả trên chỉ gồm nhà máy đã kiểm được.",
                    "Factory %(factories)s could not be checked yet, so the result above only covers the factory that was checked.",
                    "%(factories)s \uacf5\uc7a5\uc740 \uc544\uc9c1 \ud655\uc778\ud558\uc9c0 \ubabb\ud588\uc2b5\ub2c8\ub2e4. \uc704 \uacb0\uacfc\ub294 \ud655\uc778\ub41c \uacf5\uc7a5\uc758 \uacb0\uacfc\ub9cc \ud3ec\ud568\ud569\ub2c8\ub2e4."),

    # ---- KHOAN-76 V4 (7.6): serials of the same lot (tvl_*, own block) ----
    "tvl_title": ("Các serial cùng lô với **%(serial)s** — lô %(lot)s · mã hàng %(model)s · %(factory)s:",
                  "Serials in the same lot as **%(serial)s** — lot %(lot)s · model %(model)s · %(factory)s:",
                  "시리얼 **%(serial)s**와 같은 로트의 시리얼 — 로트 %(lot)s · 품목 %(model)s · %(factory)s:"),
    "tvl_counts": ("Tổng %(total)d serial trong lô: %(defect)d có lỗi, %(unknown)d chưa xác định, %(clean)d không lỗi.",
                   "Total %(total)d serials in the lot: %(defect)d defective, %(unknown)d unknown, %(clean)d clean.",
                   "로트 내 시리얼 총 %(total)d개: 불량 %(defect)d개, 미확인 %(unknown)d개, 정상 %(clean)d개."),
    "tvl_shown": ("Hiển thị %(shown)d/%(total)d serial.",
                  "Showing %(shown)d of %(total)d serials.",
                  "%(total)d개 중 %(shown)d개 표시."),
    "tvl_item": ("- %(serial)s — trạm %(station)s · %(time)s · %(defect)s",
                 "- %(serial)s — station %(station)s · %(time)s · %(defect)s",
                 "- %(serial)s — 스테이션 %(station)s · %(time)s · %(defect)s"),
    "tvl_defect_true": ("có lỗi", "defective", "불량"),
    "tvl_defect_unknown": ("chưa xác định lỗi", "defect unknown", "불량 여부 미확인"),
    "tvl_defect_false": ("không lỗi", "clean", "정상"),
    "tvl_note_unsupported": ("Line %(line)s chưa hỗ trợ kiểm tra lỗi serial: chỉ có tem box ở Final, không có mapping box ↔ serial.",
                             "Line %(line)s does not support serial defect checks yet: only box labels exist at Final, with no box ↔ serial mapping.",
                             "라인 %(line)s는 아직 시리얼 불량 검사를 지원하지 않습니다: Final에 박스 라벨만 있고 박스 ↔ 시리얼 매핑이 없습니다."),
    "tvl_note_model": ("PO %(po)s có %(n)d lỗi đăng ký theo mã hàng (số lượng %(qty)s), không gắn cho từng serial.",
                       "PO %(po)s has %(n)d model-registered defects (qty %(qty)s), not attributable to a serial.",
                       "PO %(po)s에 품목 기준 등록 불량 %(n)d건(수량 %(qty)s)이 있어 개별 시리얼에 귀속되지 않습니다."),
    "tvl_no_lot": ("Serial '%(serial)s' ở %(factory)s không có lô để tìm các serial cùng lô.",
                   "Serial '%(serial)s' at %(factory)s has no lot to find same-lot serials.",
                   "%(factory)s의 시리얼 '%(serial)s'에 로트가 없어 같은 로트의 시리얼을 찾을 수 없습니다."),
    "tvl_malformed": ("Lô %(lot)s của serial '%(serial)s' không đúng định dạng nên chưa liệt kê các serial cùng lô.",
                      "Lot %(lot)s of serial '%(serial)s' is malformed, so the same-lot serials are not listed.",
                      "시리얼 '%(serial)s'의 로트 %(lot)s 형식이 올바르지 않아 같은 로트의 시리얼을 나열하지 않습니다."),
    # ---- tra loi tat dinh "line/may nao ... nhat" (ai/chi_ra_top) — vong 2 BAI56
    "cr_bo_qua": (" (Bỏ qua %(n)d dòng: %(ly)s.)", " (Skipped %(n)d row%(s)s: %(ly)s.)", " (%(n)d행 건너뜀: %(ly)s.)"),
    "cr_ly_kh": ("kế hoạch ≤ 0 hoặc số không hợp lệ", "plan ≤ 0 or invalid numbers",
                 "계획이 0 이하이거나 유효하지 않은 숫자"),
    "cr_ly_so": ("số không hợp lệ", "invalid numbers", "유효하지 않은 숫자"),
    "cr_ly_thieu": ("thiếu số hoặc số không hợp lệ", "missing or invalid numbers", "수치가 없거나 유효하지 않음"),
    "cr_mo_ta_kh": ("%(nhan)s: thực tế %(tt)s / kế hoạch %(kh)s = %(pct)s",
                    "%(nhan)s: actual %(tt)s / plan %(kh)s = %(pct)s",
                    "%(nhan)s: 실적 %(tt)s / 계획 %(kh)s = %(pct)s"),
    "cr_tong_kh_asc": ("đạt kế hoạch thấp nhất", "the lowest plan achievement", "계획 달성률이 가장 낮은"),
    "cr_tong_kh_desc": ("đạt kế hoạch cao nhất", "the highest plan achievement", "계획 달성률이 가장 높은"),
    "cr_tong_sl_asc": ("có sản lượng thực tế thấp nhất", "the lowest actual output", "실제 생산량이 가장 낮은"),
    "cr_tong_sl_desc": ("có sản lượng thực tế cao nhất", "the highest actual output", "실제 생산량이 가장 높은"),
    "cr_tong_mot": ("Line %(cs)s là %(mt)s.%(du)s", "The line with %(cs)s is %(mt)s.%(du)s",
                    "%(cs)s line은 %(mt)s입니다.%(du)s"),
    "cr_tong_nhieu": ("Có %(n)d line cùng %(cs)s: %(ds)s.%(du)s", "%(n)d lines tie for %(cs)s: %(ds)s.%(du)s",
                      "%(cs)s line이 %(n)d개 동률입니다: %(ds)s.%(du)s"),
    "cr_giam_asc": ("giảm ít nhất", "the smallest drop", "감소폭이 가장 작은"),
    "cr_giam_desc": ("giảm nhiều nhất", "the largest drop", "감소폭이 가장 큰"),
    "cr_giam_mot": ("Line %(cs)s từ %(tu)s sang %(den)s là %(mt)s.%(du)s",
                    "The line with %(cs)s from %(tu)s to %(den)s is %(mt)s.%(du)s",
                    "%(tu)s에서 %(den)s까지 %(cs)s line은 %(mt)s입니다.%(du)s"),
    "cr_giam_nhieu": ("Có %(n)d line cùng %(cs)s từ %(tu)s sang %(den)s: %(ds)s.%(du)s",
                      "%(n)d lines tie for %(cs)s from %(tu)s to %(den)s: %(ds)s.%(du)s",
                      "%(tu)s에서 %(den)s까지 %(cs)s line이 %(n)d개 동률입니다: %(ds)s.%(du)s"),
    "cr_giam_mo_ta": ("%(nhan)s: %(dau)s → %(cuoi)s, giảm %(giam)s", "%(nhan)s: %(dau)s → %(cuoi)s, down %(giam)s",
                      "%(nhan)s: %(dau)s → %(cuoi)s, %(giam)s 감소"),
    "cr_giam_mot_thang": (
        "Kỳ đang xem chỉ có tháng %(m)s nên chưa so được mức giảm giữa hai tháng; "
        "hãy nêu hai tháng cần so (ví dụ tháng 7 và tháng 8/2026).",
        "The period only covers %(m)s, so there is no month-to-month drop to compare; "
        "please name the two months to compare.",
        "현재 기간은 %(m)s 뿐이라 두 달 사이의 감소폭을 비교할 수 없습니다. "
        "비교할 두 달을 알려 주세요 (예: 2026년 7월과 8월)."),
    "cr_giam_thieu_thang": (
        "Dữ liệu không có số của tháng %(ds)s nên chưa tính được line nào giảm nhiều nhất.",
        "There is no data for %(ds)s, so the line with the largest drop cannot be computed.",
        "%(ds)s 의 데이터가 없어 감소폭이 가장 큰 line을 계산할 수 없습니다."),
    "cr_giam_rong": (
        "Tháng %(ds)s không có sản lượng thực tế nào (toàn 0 hoặc thiếu số) nên chưa so được "
        "line nào giảm nhiều nhất.%(du)s",
        "%(ds)s has no actual output at all (all zero or missing), so the drop cannot be compared.%(du)s",
        "%(ds)s 에는 실제 생산량이 전혀 없어 (모두 0이거나 수치 없음) 감소폭을 비교할 수 없습니다.%(du)s"),
    "cr_giam_khong": (
        "Không có line nào giảm sản lượng thực tế từ %(tu)s sang %(den)s.%(du)s",
        "No line's actual output dropped from %(tu)s to %(den)s.%(du)s",
        "%(tu)s에서 %(den)s까지 실제 생산량이 감소한 line이 없습니다.%(du)s"),
    "cr_dt_equipment": ("Máy", "machine", "기계"),
    "cr_dt_line": ("Line", "line", "line"),
    "cr_cum_loss_minutes": ("dừng lâu nhất", "the longest downtime", "가장 오래 정지한"),
    "cr_cum_loss_count": ("dừng nhiều lần nhất", "the most stops", "정지 횟수가 가장 많은"),
    "cr_cum_defect_count": ("bị lỗi nhiều nhất", "the most defects", "불량이 가장 많은"),
    "cr_cum_oee_asc": ("có OEE thấp nhất", "the lowest OEE", "OEE가 가장 낮은"),
    "cr_cum_oee_desc": ("có OEE cao nhất", "the highest OEE", "OEE가 가장 높은"),
    "cr_cum_oee_asc_n": ("OEE thấp nhất", "the lowest OEE", "OEE가 가장 낮은"),
    "cr_cum_oee_desc_n": ("OEE cao nhất", "the highest OEE", "OEE가 가장 높은"),
    "cr_dv_loss_minutes": ("phút", "min", "분"),
    "cr_dv_loss_count": ("lần", "stops", "회"),
    "cr_dv_defect_count": ("lỗi", "defects", "건"),
    "cr_dv_oee_pct": ("%", "%", "%"),
    "cr_cs_mot": ("%(dt)s %(cum)s là %(nhan)s: %(so)s.%(du)s", "The %(dt)s with %(cum)s is %(nhan)s: %(so)s.%(du)s",
                  "%(cum)s %(dt)s은(는) %(nhan)s입니다: %(so)s.%(du)s"),
    "cr_cs_nhieu": ("Có %(n)d %(dt_l)s cùng %(cum)s: %(ds)s.%(du)s", "%(n)d %(dt)ss tie for %(cum)s: %(ds)s.%(du)s",
                    "%(cum)s %(dt)s이(가) %(n)d개 동률입니다: %(ds)s.%(du)s"),
    "cr_cs_khong_du_lieu": ("Không có dữ liệu để xác định %(dt_l)s %(cum)s.",
                            "There is no data to determine the %(dt)s with %(cum)s.",
                            "%(cum)s %(dt)s을(를) 확인할 데이터가 없습니다."),
    "cr_cs_khong_so": ("Chưa xác định được %(dt_l)s %(cum)s: không dòng nào có số hợp lệ.%(du)s",
                       "Cannot determine the %(dt)s with %(cum)s: no row has a valid number.%(du)s",
                       "%(cum)s %(dt)s을(를) 확인할 수 없습니다: 유효한 수치가 있는 행이 없습니다.%(du)s"),
    "dn_cat_trang": (
        "⚠️ Dữ liệu chưa đầy đủ: MES trả về quá nhiều trang, mình mới đọc %(pages)s%(of)s trang nên số liệu "
        "bên dưới có thể thấp hơn thực tế. Bạn thu hẹp kỳ hoặc chọn nhà máy / line để có số đầy đủ.",
        "⚠️ Incomplete data: the MES returned too many pages; only %(pages)s%(of)s were read, so figures below "
        "may be understated. Narrow the period or pick a factory / line for complete numbers.",
        "⚠️ 데이터가 불완전합니다: MES가 너무 많은 페이지를 반환하여 %(pages)s%(of)s 페이지만 읽었으므로 아래 수치가 "
        "실제보다 낮을 수 있습니다. 기간을 좁히거나 공장 / line을 선택하면 전체 수치를 볼 수 있습니다."),
    "dn_why_loi": ("MES lỗi giữa chừng", "the MES failed mid-way", "MES가 도중에 오류를 냈습니다"),
    "dn_why_khong_doc": ("MES trả dữ liệu không đọc được", "the MES returned unreadable data",
                         "MES가 읽을 수 없는 데이터를 반환했습니다"),
    "dn_dut_giua": (
        "⚠️ Dữ liệu chưa đầy đủ: %(why)s, mình mới đọc %(pages)s%(of)s trang nên số liệu bên dưới có thể thấp hơn "
        "thực tế. Bạn thử hỏi lại sau ít phút.",
        "⚠️ Incomplete data: %(why)s; only %(pages)s%(of)s pages were read, so figures below may be understated. "
        "Please retry in a few minutes.",
        "⚠️ 데이터가 불완전합니다: %(why)s. %(pages)s%(of)s 페이지만 읽었으므로 아래 수치가 실제보다 낮을 수 있습니다. "
        "몇 분 후 다시 질문해 주세요."),
    "dn_tuoi": ("🕒 Dữ liệu MES lấy lúc %(hhmm)s.", "🕒 MES data as of %(hhmm)s.", "🕒 MES 데이터 조회 시각 %(hhmm)s."),
    "dn_so_giu_nguyen": (" Số giữ nguyên.", " Figures kept as is.", " 수치는 그대로입니다."),
    "ten_loc_line": ("line", "line", "line"), "ten_loc_lines": ("line", "lines", "line"),
    "ten_loc_line_name": ("tên line", "line name", "line 이름"),
    "ten_loc_model": ("model", "model", "model"), "ten_loc_models": ("model", "models", "model"),
    "ten_loc_may": ("máy", "machine", "설비"), "ten_loc_cong_doan": ("công đoạn", "process", "공정"),
    "ten_loc_vat_tu": ("vật tư", "material", "자재"), "ten_loc_ncc": ("nhà cung cấp", "supplier", "공급사"),
    # ---- ngưỡng giả định (nguong_gia_dinh)
    "ng_chua_luu_dat": (
        "Chưa lưu được ngưỡng vào hội thoại (lỗi lưu trữ) — ngưỡng anh đặt chỉ áp dụng cho câu này: %(ds)s.",
        "Could not save the threshold to this conversation (storage error) — the threshold you set applies to this "
        "question only: %(ds)s.",
        "대화에 기준을 저장하지 못했습니다(저장소 오류) — 설정하신 기준은 이번 질문에만 적용됩니다: %(ds)s."),
    "ng_chua_bo": (
        "Chưa bỏ được ngưỡng đã lưu (lỗi lưu trữ) — ngưỡng chỉ không dùng cho câu này; câu sau có thể vẫn dùng ngưỡng cũ.",
        "Could not remove the saved threshold (storage error) — it is skipped for this question only; later questions "
        "may still use the old threshold.",
        "저장된 기준을 삭제하지 못했습니다(저장소 오류) — 이번 질문에서만 사용하지 않으며, 이후 질문에는 이전 기준이 "
        "계속 쓰일 수 있습니다."),
    "ng_doi_tu": ("%(ten)s từ %(cu)s thành %(moi)s", "%(ten)s from %(cu)s to %(moi)s", "%(ten)s: %(cu)s → %(moi)s"),
    "ng_hanh_doi": ("đổi", "Changed", "변경했습니다"), "ng_hanh_luu": ("lưu", "Saved", "저장했습니다"),
    "ng_da_luu": (
        "Đã %(hanh)s ngưỡng anh đặt cho hội thoại này: %(bits)s (áp cho mọi nhà máy, chỉ trong hội thoại này; nói “bỏ "
        "ngưỡng” để bỏ).",
        "%(hanh)s the threshold you set for this conversation: %(bits)s (applies to every factory, this conversation "
        "only; say “remove threshold” to drop it).",
        "이 대화에 설정하신 기준을 %(hanh)s: %(bits)s (모든 공장에 적용, 이 대화에서만 유효하며, “기준 삭제”라고 "
        "말씀하시면 해제됩니다)."),
    "ng_khong_co": ("Hội thoại này chưa có ngưỡng anh đặt%(cho)s.",
                    "There is no threshold you set in this conversation%(cho)s.",
                    "이 대화에는 설정하신 기준이 없습니다%(cho)s."),
    "ng_cho": (" cho %(ds)s", " for %(ds)s", " (%(ds)s)"),
    "ng_con_giu": (" Còn giữ: %(ds)s.", " Still kept: %(ds)s.", " 유지 중: %(ds)s."),
    "ng_da_bo": (
        "Đã bỏ ngưỡng anh đặt: %(bo)s. Chỉ số không còn ngưỡng thì Sun chỉ nêu số (hoặc theo ngưỡng đã duyệt nếu "
        "có).%(con)s",
        "Removed the threshold you set: %(bo)s. Metrics without a threshold are only reported as figures (or scored "
        "against an approved threshold, if any).%(con)s",
        "설정하신 기준을 삭제했습니다: %(bo)s. 기준이 없는 지표는 수치만 안내합니다(승인된 기준이 있으면 그 기준으로 "
        "평가합니다).%(con)s"),
    "ng_xem_trong": (
        "Hội thoại này chưa có ngưỡng anh đặt. Anh có thể nói, ví dụ, “đặt target OEE 95%”; nói “bỏ ngưỡng” để bỏ.",
        "No threshold set in this conversation. You can say e.g. “set OEE target 95%”; say “remove threshold” to drop "
        "it.",
        "이 대화에는 설정하신 기준이 없습니다. 예를 들어 “OEE 목표 95% 설정”이라고 말씀해 보세요. “기준 삭제”라고 "
        "하시면 해제됩니다."),
    "ng_xem": ("Ngưỡng anh đặt trong hội thoại này (áp cho mọi nhà máy): %(ds)s. Nói “bỏ ngưỡng” để bỏ.",
               "Thresholds you set in this conversation (all factories): %(ds)s. Say “remove threshold” to drop them.",
               "이 대화에서 설정하신 기준(모든 공장 적용): %(ds)s. “기준 삭제”라고 말씀하시면 해제됩니다."),
    "ng_khong_cham": (
        "%(ten)s không chấm đạt/không đạt (tồn kho chỉ mô tả, tact là chuẩn, chênh kế hoạch chưa có chiều được duyệt) "
        "nên Sun không lưu ngưỡng này. Anh muốn đặt ngưỡng cho chỉ số khác không?",
        "%(ten)s is not scored (stock is only described, tact is a standard, plan variance has no approved "
        "direction), so this threshold is not saved. Would you like a threshold for another metric?",
        "%(ten)s은(는) 달성/미달 평가 대상이 아니므로(재고는 설명만, tact는 표준값, 계획 대비 차이는 승인된 방향이 "
        "없음) 이 기준은 저장하지 않았습니다. 다른 지표에 기준을 설정하시겠습니까?"),
    "ng_hl_chi_so": (
        "Anh muốn đặt ngưỡng cho chỉ số nào? Ví dụ: “đặt target OEE 95%”, “target tỷ lệ lỗi 1,5%”.",
        "Which metric is the threshold for? E.g. “set OEE target 95%”, “defect rate target 1.5%”.",
        "어떤 지표의 기준을 설정하시겠습니까? 예: “OEE 목표 95% 설정”, “불량률 목표 1.5%”."),
    "ng_hl_gia_tri": ("Anh muốn đặt ngưỡng %(ten)s là bao nhiêu%(dv)s?",
                      "What value should the %(ten)s threshold be%(dv)s?",
                      "%(ten)s 기준을 얼마로 설정하시겠습니까%(dv)s?"),
    "ng_don_vi_loi": (
        "“lỗi %(vs)s” là tỷ lệ lỗi %(vs)s%% hay số lỗi %(vs)s pcs? Anh ghi rõ giúp em, ví dụ “target tỷ lệ lỗi %(vs)s%%” "
        "hoặc “target số lỗi %(vs)s pcs”.",
        "Is “defect %(vs)s” a defect rate of %(vs)s%% or %(vs)s defects (pcs)? Please say e.g. “defect rate target "
        "%(vs)s%%” or “defect count target %(vs)s pcs”.",
        "“불량 %(vs)s”은(는) 불량률 %(vs)s%%입니까, 아니면 불량 수 %(vs)s pcs입니까? 예를 들어 “불량률 목표 %(vs)s%%” "
        "또는 “불량 수 목표 %(vs)s pcs”처럼 명확히 말씀해 주세요."),
    "ng_don_vi_lech": (
        "%(ten)s tính bằng %(dv)s, không khớp đơn vị anh ghi (%(ghi)s). Anh muốn ngưỡng bao nhiêu %(dv)s?",
        "%(ten)s is measured in %(dv)s, not %(ghi)s. What threshold in %(dv)s?",
        "%(ten)s의 단위는 %(dv)s이며, 말씀하신 단위(%(ghi)s)와 맞지 않습니다. 기준을 %(dv)s 단위로 얼마로 "
        "설정하시겠습니까?"),
    "ng_phan_so": (
        "Ngưỡng %(ten)s anh ghi %(vs)s, không có dấu %% — ý anh là %(vs)s%% hay một mức %% khác? Anh ghi lại kèm dấu %% "
        "giúp em.",
        "The %(ten)s threshold you wrote is %(vs)s without a %% sign — do you mean %(vs)s%% or another percentage? "
        "Please write it again with the %% sign.",
        "%(ten)s 기준을 %(vs)s(으)로 쓰셨는데 %% 기호가 없습니다 — %(vs)s%%를 의미하시나요, 아니면 다른 비율인가요? "
        "%% 기호를 붙여 다시 입력해 주세요."),
    "ng_am": ("Ngưỡng %(ten)s không thể âm (%(vs)s). Anh muốn đặt bao nhiêu?",
              "The %(ten)s threshold cannot be negative (%(vs)s). What value?",
              "%(ten)s 기준은 음수일 수 없습니다 (%(vs)s). 얼마로 설정하시겠습니까?"),
    "ng_bang_0": ("Ngưỡng %(ten)s ≥ 0 thì dòng nào cũng đạt. Anh muốn đặt bao nhiêu?",
                  "A %(ten)s threshold of ≥ 0 is met by every row. What value?",
                  "%(ten)s 기준이 ≥ 0이면 모든 행이 달성으로 판정됩니다. 얼마로 설정하시겠습니까?"),
    "ng_tren_100": ("%(ten)s không thể vượt 100%% (anh ghi %(vs)s%%). Anh muốn đặt bao nhiêu (≤ 100%%)?",
                    "%(ten)s cannot exceed 100%% (you wrote %(vs)s%%). What value (≤ 100%%)?",
                    "%(ten)s은(는) 100%%를 초과할 수 없습니다 (입력: %(vs)s%%). 얼마로 설정하시겠습니까 (≤ 100%%)?"),
    "ng_hai_so": ("Câu có hai mức ngưỡng khác nhau cho %(ten)s — anh chọn một mức giúp em.",
                  "There are two different %(ten)s thresholds in the question — please pick one.",
                  "질문에 %(ten)s에 대한 서로 다른 기준이 두 개 있습니다 — 하나를 선택해 주세요."),
    "ng_khong_ro": ("Em chưa rõ ngưỡng anh muốn đặt. Anh ghi rõ chỉ số và số, ví dụ “đặt target OEE 95%”.",
                    "I could not read the threshold. Please name the metric and value, e.g. “set OEE target 95%”.",
                    "설정하려는 기준을 이해하지 못했습니다. 지표와 수치를 명확히 적어 주세요. 예: “OEE 목표 95% 설정”."),
    "ng_den_gio": ("đến giờ", "so far", "현재까지"),
    "ng_bang_vua_xem": ("bảng vừa xem", "in the table just shown", "방금 본 표에서"),
    "ng_moc_duoi": ("dưới %(g)s", "below %(g)s", "%(g)s 미만"),
    "ng_moc_tren": ("trên %(g)s", "above %(g)s", "%(g)s 초과"),
    "ng_dong_mo": (
        "%(dau)s: %(den)s có %(n)d %(dv_n)s %(moc)s%(ds)s; %(dat)d %(dv_d)s đang ở mức ngưỡng trở lên.",
        "%(dau)s: %(den)s %(n)d %(dv_n)s %(moc)s%(ds)s; %(dat)d %(dv_d)s at or past the threshold.",
        "%(dau)s: %(den)s %(moc)s %(dv_n)s %(n)d개%(ds)s; 기준 이상 %(dv_d)s %(dat)d개."),
    "ng_dong_mo_ky_mo": ("Kỳ đang mở nên chưa chấm, chỉ là tiến độ đến giờ.",
                         "The period is still running, so this is progress so far, not a final score.",
                         "기간이 진행 중이므로 평가하지 않았으며, 현재까지의 진행 상황입니다."),
    "ng_dong_mo_ky_la": ("Chưa rõ kỳ của bảng nên chỉ nêu số so với ngưỡng, chưa chấm.",
                         "The table's period is unknown, so this only compares figures with the threshold.",
                         "표의 기간을 알 수 없어 기준과의 수치 비교만 보여 드리며 평가하지 않았습니다."),
    "ng_dong_chot": ("%(dau)s: %(n)d %(dv_n)s không đạt%(ds)s; %(dat)d %(dv_d)s đạt.",
                     "%(dau)s: %(n)d %(dv_n)s fail%(ds)s; %(dat)d %(dv_d)s pass.",
                     "%(dau)s: 미달 %(dv_n)s %(n)d개%(ds)s; 달성 %(dv_d)s %(dat)d개."),
    "ng_dau_dong": ("%(ten)s theo %(nhan)s (%(nguong)s)", "%(ten)s against %(nhan)s (%(nguong)s)",
                    "%(ten)s, %(nhan)s(%(nguong)s) 기준"),
    "ng_bat_thuong": ("bất thường, cần kiểm tra dữ liệu — ", "anomalous, data needs checking — ",
                      "이상치, 데이터 확인 필요 — "),
    "ng_khong_sl": ("không có sản lượng — ", "no output — ", "생산량 없음 — "),
    "ng_khong_so": ("không có số %(ten)s — ", "no %(ten)s figure — ", "%(ten)s 수치 없음 — "),
    "ng_rieng": ("Nêu riêng, không đếm vào số trên: ", "Listed separately, not counted above: ",
                 "별도 표기, 위 집계에는 포함하지 않음: "),
    "ng_ky_mo": ("Kỳ đang mở — số liệu tính đến %(den)s ngày %(ngay)s%(nm)s.",
                 "Period still running — figures up to %(den)s on %(ngay)s%(nm)s.",
                 "진행 중인 기간 — %(ngay)s %(den)s 기준 수치%(nm)s."),
    "ng_bang": ("Bảng: %(nm)s%(f)s..%(t)s.", "Table: %(nm)s%(f)s..%(t)s.", "표: %(nm)s%(f)s..%(t)s."),
    "ng_vuot_dau": ("Vượt kế hoạch: ", "Above plan: ", "계획 초과: "),
    "ng_vuot_muc": ("%(ten)s %(gt)s — vượt kế hoạch %(vuot)s%%%(dat)s", "%(ten)s %(gt)s — %(vuot)s%% above plan%(dat)s",
                    "%(ten)s %(gt)s — 계획 대비 %(vuot)s%% 초과%(dat)s"),
    "ng_van_dat": (" (vẫn tính là đạt)", " (still counted as met)", " (달성으로 계산)"),
    "ng_thieu_so": ("Bảng vừa xem không có số %(ds)s để so với ngưỡng.",
                    "The table has no %(ds)s figures to compare with the threshold.",
                    "방금 본 표에는 기준과 비교할 %(ds)s 수치가 없습니다."),
    "ng_bang_cat": ("Lưu ý: bảng vừa xem đã bị cắt bớt, số trên chỉ tính trên %(n)d dòng đang có.",
                    "Note: the table was truncated; the counts cover only the %(n)d rows shown.",
                    "참고: 방금 본 표는 일부가 잘렸으며, 위 수치는 현재 있는 %(n)d개 행만 기준으로 합니다."),
    "ng_goi_y": ("%(co_bang)sAnh muốn xem %(ten)s của nhà máy nào, kỳ nào để em so với ngưỡng?",
                 "%(co_bang)sWhich factory and period should I compare against the threshold?",
                 "%(co_bang)s%(ten)s을(를) 어느 공장, 어느 기간으로 기준과 비교할까요?"),
    "ng_can_tang": ("cần thêm %(so)s", "needs + %(so)s", "%(so)s 더 필요"),
    "ng_can_giam": ("cần giảm %(so)s", "needs − %(so)s", "%(so)s 감소 필요"),
    "ng_diem": (" điểm %", " pct points", "%p"),
    "ng_them_pcs": (" (thêm %(n)s pcs)", " (+%(n)s pcs)", " (+%(n)s pcs 추가)"),
    "ng_goi_y_bang": ("Bảng vừa xem không có số %(ten)s. ", "The table just shown has no %(ten)s figures. ",
                      "방금 본 표에는 %(ten)s 수치가 없습니다. "),
    # --- BAI56 vong 2: nhieu_line_noi / ten_goi_map / thuc_the (cau hoi lai, ghi chu) ---
    "muc_khac": ("và %(n)d mục khác", "and %(n)d more", "외 %(n)d개"),
    "tsl_khong_tim": ("Mình không tìm thấy %(l)s “%(ten)s” ở nhà máy %(nm)s. Bạn ghi rõ tên hoặc mã giúp mình.",
                      "I could not find %(l)s “%(ten)s” at factory %(nm)s. Please give the exact name or code.",
                      "%(nm)s 공장에서 %(l)s “%(ten)s”을(를) 찾지 못했습니다. 정확한 이름이나 코드를 알려 주세요."),
    "tsl_mot": ("Không có %(l)s “%(ten)s” ở nhà máy %(nm)s; “%(ten)s” là %(c)s %(ma)s — ý bạn là %(c)s này?",
                "There is no %(l)s “%(ten)s” at factory %(nm)s; “%(ten)s” is %(c)s %(ma)s — did you mean this %(c)s?",
                "%(nm)s 공장에 %(l)s “%(ten)s”이(가) 없습니다. “%(ten)s”은(는) %(c)s %(ma)s입니다 — 이것을 말씀하신 건가요?"),
    "tsl_nhieu": ("Không có %(l)s “%(ten)s” ở nhà máy %(nm)s; “%(ten)s” ứng với %(n)d %(c)s khác nhau — ý bạn là mã nào?",
                  "There is no %(l)s “%(ten)s” at factory %(nm)s; “%(ten)s” matches %(n)d different %(c)s — which one do you mean?",
                  "%(nm)s 공장에 %(l)s “%(ten)s”이(가) 없습니다. “%(ten)s”은(는) 서로 다른 %(c)s %(n)d개에 해당합니다 — 어느 것을 말씀하시나요?"),
    "nlc_ghep_gach": ("“%(ma)s” trông như hai line viết liền bằng dấu gạch — bạn ghi từng line, cách nhau bằng “và” giúp mình.",
                      "“%(ma)s” looks like two lines joined by a dash — please write each line, separated by “and”.",
                      "“%(ma)s”은(는) 대시로 이어 쓴 두 개의 line으로 보입니다 — 각 line을 “및”으로 구분하여 적어 주세요."),
    "nlc_nhieu_pk": ("Line “%(ma)s” ứng với nhiều mã nội bộ ở nhà máy %(nm)s (id %(ids)s) — bạn muốn id nào?",
                     "Line “%(ma)s” has several internal ids at factory %(nm)s (id %(ids)s) — which one do you mean?",
                     "%(nm)s 공장에서 line “%(ma)s”에는 내부 코드가 여러 개 있습니다 (id %(ids)s) — 어느 id를 원하시나요?"),
    "nlc_khong_thay": ("Mình không tìm thấy line “%(ma)s” trong danh mục line của nhà máy %(nm)s — bạn kiểm lại mã giúp mình.",
                       "I could not find line “%(ma)s” in the line list of factory %(nm)s — please check the code.",
                       "%(nm)s 공장의 line 목록에서 line “%(ma)s”을(를) 찾지 못했습니다 — 코드를 다시 확인해 주세요."),
    "nlc_id_khac": ("và %(n)d id khác", "and %(n)d more", "외 id %(n)d개"),
    "nlc_khong_ma": ("Có %(n)d dòng trong kết quả không ghi rõ line nên không xếp vào line nào (không đưa vào số từng line).",
                     "%(n)d rows in the result do not state a line, so they are not assigned to any line (left out of the per-line figures).",
                     "결과의 %(n)d개 행에는 라인 정보가 없어 어느 라인에도 넣지 않았습니다 (라인별 수치에서 제외)."),
    "nlc_ngoai_dm": ("Có %(n)d dòng mã line không có trong danh mục, chưa tính.",
                     "%(n)d rows have a line code that is not in the line list, so they are not counted.",
                     "라인 코드가 목록에 없는 행이 %(n)d개 있어 집계에 포함하지 않았습니다."),
    "nlc_gom_line": ("Kết quả gom theo line và %(giu)s; chiều %(mat)s không còn được gom trong bảng này.",
                    "Results are grouped by line and %(giu)s; the %(mat)s dimension is not grouped in this table.",
                    "결과는 라인과 %(giu)s 기준으로 그룹화됩니다. %(mat)s 차원은 이 표에 그룹화되지 않았습니다."),
    "nlc_khong_nap_dm": ("Không nạp được danh mục line lúc này nên chưa đối chiếu mã line với danh mục.",
                         "Could not load the line list right now, so line codes have not been checked against the list.",
                         "라인 목록을 지금 불러오지 못해 라인 코드를 목록과 대조하지 못했습니다."),

    "tt_khong_thay_ma": ("Mã %(xs)s không có trong danh mục %(ds)s của nhà máy %(nm)s (danh mục lấy từ kho dữ liệu).",
                         "Code %(xs)s is not in the %(ds)s lists of factory %(nm)s (lists taken from the data warehouse).",
                         "코드 %(xs)s은(는) %(nm)s 공장의 %(ds)s 목록에 없습니다 (목록은 데이터 웨어하우스에서 가져옴)."),
    "tt_nmk_phan": ("**%(ma)s** là %(loai)s của nhà máy **%(nm)s**", "**%(ma)s** is a %(loai)s of factory **%(nm)s**",
                    "**%(ma)s**은(는) **%(nm)s** 공장의 %(loai)s입니다"),
    "tt_ma_nha_may_khac": ("Không thấy %(xs)s trong danh mục của nhà máy %(nm)s; %(phan)s. Bạn muốn xem nhà máy đó không? "
                           "(Mình không tự đổi nhà máy.)",
                           "%(xs)s not found in the lists of factory %(nm)s; %(phan)s. Do you want that factory instead? "
                           "(I will not switch factories on my own.)",
                           "%(xs)s은(는) %(nm)s 공장의 목록에서 찾을 수 없습니다. %(phan)s. 해당 공장을 보시겠습니까? "
                           "(공장을 임의로 바꾸지 않습니다.)"),
    "nhm_pv_line": ("toàn line %(ds)s", "the whole line %(ds)s", "라인 %(ds)s 전체"),
    "nhm_pv_nm": ("toàn nhà máy %(ds)s", "the whole factory %(ds)s", "공장 %(ds)s 전체"),
    "nhm_ghi": ("Đây là số %(pv)s, chưa tách theo %(ma)s bạn hỏi. Câu có %(n)d %(tp)s (%(ma)s) — Sun chưa tách được theo từng "
                "%(t)s, số là %(pv)s, không riêng %(t)s nào.",
                "These figures are for %(pv)s, not split by %(ma)s as you asked. The question names %(n)d %(tp)s (%(ma)s) — Sun "
                "cannot split by %(t)s yet; figures cover %(pv)s, not each %(t)s.",
                "이 수치는 %(pv)s 기준이며, 질문하신 %(ma)s별로 나누지 않았습니다. 질문에 %(t)s %(n)d개(%(ma)s)가 있지만 Sun은 아직 "
                "%(t)s별로 나누지 못합니다."),
    "cccc": ("Sun chưa hỗ trợ %(ten)s — hiện chưa có công cụ đọc phần này từ MES, nên mình không đưa số thay thế. "
             "Mình xem được: %(goi_y)s.",
             "Sun does not support %(ten)s yet — there is no tool that reads this from the MES, so no substitute "
             "figure is given. I can show: %(goi_y)s.",
             "Sun은 아직 %(ten)s을(를) 지원하지 않습니다 — MES에서 이 항목을 읽는 도구가 아직 없어 대체 수치를 제공하지 않습니다. "
             "확인 가능한 항목: %(goi_y)s."),
    "mi_nhan_pa": ("Tỷ lệ đạt kế hoạch", "Plan attainment", "계획 달성률"),
    "mi_huong_tang": ("tăng", "up", "증가"),
    "mi_huong_giam": ("giảm", "down", "감소"),
    "mi_huong_ngang": ("đi ngang", "flat", "보합"),
    "mi_xu_huong": ("%(nhan)s %(h)s: %(a)s%% → %(b)s%%", "%(nhan)s %(h)s: %(a)s%% → %(b)s%%",
                    "%(nhan)s %(h)s: %(a)s%% → %(b)s%%"),
    "mi_lech": ("%(ten)s: Tỷ lệ đạt lệch bất thường (z=%(z)s, %(v)s%%)",
                "%(ten)s: Plan attainment deviates unusually (z=%(z)s, %(v)s%%)",
                "%(ten)s: 계획 달성률이 비정상적으로 벗어남 (z=%(z)s, %(v)s%%)"),
    "mi_cao": ("Tỷ lệ đạt cao nhất: %(ds)s", "Highest attainment: %(ds)s", "달성률 최고: %(ds)s"),
    "mi_thap": ("Tỷ lệ đạt thấp nhất: %(ds)s", "Lowest attainment: %(ds)s", "달성률 최저: %(ds)s"),
    "mi_tong": ("%(nhan)s toàn bảng (Σthực tế ÷ Σkế hoạch): %(v)s%%", "%(nhan)s, whole table (Σactual ÷ Σplan): %(v)s%%",
                "%(nhan)s, 표 전체 (Σ실적 ÷ Σ계획): %(v)s%%"),
    # --- BAI56 vong 2: ca_nhan (ho so ca nhan: khai / quen / xem / hoi lai / ghi chu) ---
    "cn_ten_line": ("chuyền", "line", "라인"),
    "cn_ten_model": ("model", "model", "모델"),
    "cn_ten_factory": ("nhà máy", "factory", "공장"),
    "cn_chua_khai": ("(chưa khai)", "(not set)", "(미설정)"),
    "cn_vd_line": ("“chuyền của tôi là line rotor a” (hoặc mã, ví dụ “chuyền của tôi là RA01 ở TMS”)",
                   "\"my line is line rotor a\" (or a code, e.g. \"my line is RA01 at TMS\")",
                   "“내 라인은 line rotor a입니다” (또는 코드, 예: “내 라인은 TMS의 RA01입니다”)"),
    "cn_vd_model": ("“model của tôi là ROTOR BELL” (hoặc mã, ví dụ “model của tôi là 10101-R01 ở TMS”)",
                    "\"my model is ROTOR BELL\" (or a code, e.g. \"my model is 10101-R01 at TMS\")",
                    "“내 모델은 ROTOR BELL입니다” (또는 코드, 예: “내 모델은 TMS의 10101-R01입니다”)"),
    "cn_vd_factory": ("“nhà máy của tôi là TMS”", "\"my factory is TMS\"", "“내 공장은 TMS입니다”"),
    "cn_ho_so": ("nhà máy **%(fac)s** · chuyền **%(line)s** · model **%(model)s**",
                 "factory **%(fac)s** · line **%(line)s** · model **%(model)s**",
                 "공장 **%(fac)s** · 라인 **%(line)s** · 모델 **%(model)s**"),
    "cn_khong_user": ("Sun chưa biết bạn là ai (thiếu userId) nên chưa lưu/đọc được hồ sơ cá nhân. Bạn cứ ghi rõ mã line / "
                      "model / nhà máy ngay trong câu hỏi nhé.",
                      "Sun does not know who you are (no userId), so it cannot save or read your profile. Please name the "
                      "line / model / factory in your question.",
                      "Sun이 사용자를 알 수 없어(userId 없음) 개인 프로필을 저장/읽을 수 없습니다. 질문에 line / 모델 / 공장 "
                      "코드를 직접 적어 주세요."),
    "cn_khong_doc_ghi": ("Sun chưa đọc/ghi được hồ sơ cá nhân lúc này. Bạn thử lại sau, hoặc ghi rõ mã line / model / nhà máy "
                         "ngay trong câu hỏi.",
                         "Sun cannot read or save your profile right now. Try again later, or name the line / model / factory "
                         "in your question.",
                         "지금은 Sun이 개인 프로필을 읽거나 저장할 수 없습니다. 나중에 다시 시도하거나 질문에 line / 모델 / 공장 "
                         "코드를 직접 적어 주세요."),
    "cn_xem": ("Hồ sơ của bạn: %(mo)s", "Your profile: %(mo)s", "내 프로필: %(mo)s"),
    "cn_khong_xoa": ("Sun chưa xoá được hồ sơ lúc này, bạn thử lại sau.",
                     "Sun could not delete your profile right now; try again later.",
                     "지금은 프로필을 삭제할 수 없습니다. 나중에 다시 시도해 주세요."),
    "cn_da_xoa": ("Đã xoá hồ sơ cá nhân của bạn.", "Your profile was deleted.", "개인 프로필을 삭제했습니다."),
    "cn_khong_luu": ("Sun chưa lưu được lúc này, bạn thử lại sau.", "Sun could not save right now; try again later.",
                     "지금은 저장할 수 없습니다. 나중에 다시 시도해 주세요."),
    "cn_da_quen": ("Đã quên %(ten)s của bạn.", "Forgot your %(ten)s.", "내 %(ten)s을(를) 삭제했습니다."),
    "cn_bo_luon": (" Bỏ luôn %(ds)s vì thuộc nhà máy cũ.", " Also cleared %(ds)s (it belonged to that factory).",
                   " 이전 공장에 속하므로 %(ds)s도 함께 삭제했습니다."),
    "cn_ho_so_hien_tai": ("\nHồ sơ hiện tại: %(mo)s", "\nCurrent profile: %(mo)s", "\n현재 프로필: %(mo)s"),
    "cn_nm_la": ("Mình không biết nhà máy “%(x)s”. Sun đọc được TMS và DJVN (và FAC01_CLOUD, DJVN1_CLOUD). Bạn khai lại, ví dụ %(vd)s.",
                 "Unknown factory \"%(x)s\". Sun covers TMS and DJVN (plus FAC01_CLOUD, DJVN1_CLOUD). Try %(vd)s.",
                 "“%(x)s”은(는) 알 수 없는 공장입니다. Sun은 TMS와 DJVN(및 FAC01_CLOUD, DJVN1_CLOUD)을 읽을 수 있습니다. "
                 "다시 등록해 주세요. 예: %(vd)s."),
    "cn_mo_ho": ("“%(x)s” ứng với %(n)d mã ở %(nm)s — bạn khai lại bằng đúng mã, ví dụ “%(ten)s của tôi là %(ma)s”:\n%(lst)s",
                 "\"%(x)s\" matches %(n)d codes at %(nm)s — declare the exact code, e.g. \"my %(ten)s is %(ma)s\":\n%(lst)s",
                 "“%(x)s”은(는) %(nm)s에서 %(n)d개의 코드에 해당합니다 — 정확한 코드로 다시 등록해 주세요. "
                 "예: “내 %(ten)s은(는) %(ma)s입니다”:\n%(lst)s"),
    "cn_nhieu_nm": ("“%(x)s” có ở cả %(nm)s — bạn khai kèm nhà máy, ví dụ “%(ten)s của tôi là %(x)s ở %(f1)s”.",
                    "\"%(x)s\" exists at %(nm)s — add the factory, e.g. \"my %(ten)s is %(x)s at %(f1)s\".",
                    "“%(x)s”은(는) %(nm)s 모두에 있습니다 — 공장을 함께 적어 주세요. 예: “내 %(ten)s은(는) %(f1)s의 %(x)s입니다”."),
    "cn_khong_thay": ("Sun không tìm thấy %(ten)s “%(x)s” trong danh mục tên gọi đã duyệt nên chưa lưu.",
                      "Sun cannot find %(ten)s \"%(x)s\" in the approved name list, so nothing was saved.",
                      "Sun이 승인된 이름 목록에서 %(ten)s “%(x)s”을(를) 찾지 못해 저장하지 않았습니다."),
    "cn_khong_thay_nm": ("Sun không tìm thấy %(ten)s “%(x)s” ở %(nm)s trong danh mục tên gọi đã duyệt nên chưa lưu.",
                         "Sun cannot find %(ten)s \"%(x)s\" at %(nm)s in the approved name list, so nothing was saved.",
                         "Sun이 승인된 이름 목록의 %(nm)s에서 %(ten)s “%(x)s”을(를) 찾지 못해 저장하지 않았습니다."),
    "cn_co_o_khac": (" Tên này có ở %(ds)s — nếu bạn thuộc nhà máy đó, thêm “ở %(f1)s” vào câu khai.",
                     " It exists at %(ds)s — if that is your factory, add \"at %(f1)s\".",
                     " 이 이름은 %(ds)s에 있습니다 — 해당 공장 소속이라면 등록 문장에 “%(f1)s의”를 추가해 주세요."),
    "cn_da_luu": ("Đã lưu %(ten)s của bạn: **%(ma)s**.", "Saved your %(ten)s: **%(ma)s**.", "내 %(ten)s을(를) 저장했습니다: **%(ma)s**."),
    "cn_bo_cu": (" Bỏ %(ds)s cũ vì thuộc nhà máy khác.", " Cleared the old %(ds)s (other factory).",
                 " 다른 공장에 속하므로 이전 %(ds)s을(를) 삭제했습니다."),
    "cn_ho_so_dong": ("\nHồ sơ: %(mo)s", "\nProfile: %(mo)s", "\n프로필: %(mo)s"),
    "cn_tu_gio": ("\nTừ giờ hỏi “sản lượng %(ten)s tôi tháng 8/2026” là Sun lọc theo %(ma)s. Câu nêu rõ mã khác thì Sun dùng mã "
                  "trong câu.",
                  "\nNow \"my %(ten)s output in August 2026\" filters by %(ma)s. A code named in the question wins.",
                  "\n이제 “내 %(ten)s 2026년 8월 생산량”을 물으면 Sun이 %(ma)s 기준으로 필터링합니다. 질문에 다른 코드를 명시하면 "
                  "그 코드를 사용합니다."),
    "cn_hl_khong_user": ("Sun chưa biết bạn là ai (thiếu userId) nên chưa hiểu “%(ten)s của tôi”. Bạn ghi rõ trong câu, ví dụ "
                         "“sản lượng %(vd)s tháng 8/2026”.",
                         "Sun does not know who you are (no userId), so \"my %(ten)s\" is unknown. Name it, e.g. \"output of %(vd)s "
                         "in August 2026\".",
                         "Sun이 사용자를 알 수 없어(userId 없음) “내 %(ten)s”을(를) 이해할 수 없습니다. 질문에 직접 적어 주세요. "
                         "예: “%(vd)s 2026년 8월 생산량”."),
    "cn_hl_db": ("Sun chưa đọc được hồ sơ cá nhân lúc này nên chưa biết %(ten)s của bạn. Bạn ghi rõ trong câu, ví dụ "
                 "“sản lượng %(vd)s tháng 8/2026”.",
                 "Sun cannot read your profile right now, so \"my %(ten)s\" is unknown. Name it, e.g. \"output of %(vd)s in "
                 "August 2026\".",
                 "지금은 Sun이 개인 프로필을 읽을 수 없어 내 %(ten)s을(를) 알 수 없습니다. 질문에 직접 적어 주세요. "
                 "예: “%(vd)s 2026년 8월 생산량”."),
    "cn_hl_lech": ("%(Ten)s của bạn (%(v)s) thuộc nhà máy %(nm)s, còn câu đang hỏi %(nm2)s. Bạn ghi rõ %(ten)s hoặc nhà máy giúp mình.",
                   "Your %(ten)s (%(v)s) belongs to %(nm)s but the question is about %(nm2)s. Please name the %(ten)s or the factory.",
                   "내 %(ten)s(%(v)s)은(는) %(nm)s 소속인데 질문은 %(nm2)s에 관한 것입니다. %(ten)s 또는 공장을 직접 적어 주세요."),
    "cn_hl_chua_khai": ("Sun chưa biết %(ten)s của bạn. Bạn khai một lần bằng câu %(vd)s, rồi hỏi lại.",
                        "Sun does not know your %(ten)s yet. Declare it once with %(vd)s, then ask again.",
                        "Sun은 아직 내 %(ten)s을(를) 모릅니다. %(vd)s 문장으로 한 번 등록한 후 다시 질문해 주세요."),
    "cn_gc_nm_mac_dinh": ("Câu không nêu nhà máy — Sun dùng nhà máy mặc định trong hồ sơ của bạn: %(nm)s.",
                          "No factory in the question — Sun used the default factory from your profile: %(nm)s.",
                          "질문에 공장이 없어 Sun이 프로필의 기본 공장을 사용했습니다: %(nm)s."),
    "cn_gc_nm_cua_ban": ("Nhà máy của bạn: %(nm)s (theo hồ sơ cá nhân).", "Your factory: %(nm)s (from your profile).",
                         "내 공장: %(nm)s (개인 프로필 기준)."),
    "cn_gc_dung_ma_cau": ("Câu nêu %(ten_a)s %(go)s — Sun dùng mã này, không dùng %(ten_b)s trong hồ sơ (%(v)s).",
                          "The question names %(ten_a)s %(go)s — Sun used it instead of your profile %(ten_b)s (%(v)s).",
                          "질문에 %(ten_a)s %(go)s이(가) 명시되어 있어 이 코드를 사용하며, 프로필의 %(ten_b)s(%(v)s)은(는) "
                          "사용하지 않습니다."),
    "cn_gc_cua_ban": ("%(Ten)s của bạn: %(v)s (theo hồ sơ cá nhân).", "Your %(ten)s: %(v)s (from your profile).",
                      "내 %(ten)s: %(v)s (개인 프로필 기준)."),
    # --- BAI56 vong 2: cau tra loi "Sun lam duoc gi" (danh muc kha nang) ---
    "cap_dau": ("Sun tra cứu được các loại dữ liệu sau từ MES:", "Sun can look up these kinds of MES data:",
                "Sun은 MES에서 다음 종류의 데이터를 조회할 수 있습니다:"),
    "cap_dau_ngoai": ("Ngoài những gì bạn đã xem, Sun tra cứu được các loại dữ liệu sau từ MES:",
                      "Sun can look up these kinds of MES data:",
                      "Sun은 MES에서 다음 종류의 데이터를 조회할 수 있습니다:"),
    "cap_dong": ("- **%(ten)s**%(tag)s — %(gi)s. Ví dụ: _“%(vd)s”_", "- **%(ten)s** — %(gi)s.", "- **%(ten)s** — %(gi)s."),
    "cap_duoi": ("Mỗi loại đều xem được theo **nhà máy** (TMS, DJVN, FAC01_CLOUD, DJVN1_CLOUD), "
                 "theo **ngày / tuần / tháng / khoảng thời gian**, và nhóm theo **line, model, ca, máy** khi dữ liệu có chiều đó. "
                 "Sau khi có bảng, bạn có thể hỏi tiếp: vì sao thấp, nên làm gì, cần bao nhiêu mỗi ngày để đạt kế hoạch.",
                 "Each is available per factory (TMS, DJVN, FAC01_CLOUD, DJVN1_CLOUD), by day / week / month / range, "
                 "grouped by line, model, shift or machine where the data has that dimension.",
                 "각 항목은 공장(TMS, DJVN, FAC01_CLOUD, DJVN1_CLOUD)별, 일 / 주 / 월 / 기간별로 조회할 수 있으며, "
                 "데이터에 해당 차원이 있으면 line, 모델, 교대, 설비별로 묶어 볼 수 있습니다."),
    # --- BAI56 vong 2: hoi_sau_service + tra_kho_service (loi mang cau, nhan bang, ghi chu) ---
    "hs_loai_symptom": ("Lỗi sản phẩm", "Product defect", "제품 불량"),
    "hs_loai_part_material": ("Linh kiện", "Part / material", "부품 / 자재"),
    "hs_loai_equipment": ("Máy", "Machine", "설비"),
    "hs_loai_work_station": ("Trạm", "Work station", "작업장"),
    "hs_dv_symptom": ("sp lỗi / sp", "defective pcs / pcs", "불량품 / 생산품"),
    "hs_dv_part_material": ("lượng vật tư (m/kg/cái) / sp", "material qty (m/kg/pcs) / pcs", "자재량 (m/kg/개) / 생산품"),
    "hs_dv_equipment": ("phút dừng / phút KH", "stop min / planned min", "정지 시간(분) / 계획 시간(분)"),
    "hs_dv_work_station": ("phút dừng / phút KH", "stop min / planned min", "정지 시간(분) / 계획 시간(분)"),
    "hs_khong_ma": ("(không ghi mã)", "(no code)", "(코드 없음)"),
    "hs_ky_xet": ("Kỳ xét", "Period", "검토 기간"),
    "hs_nen28": ("Nền 28 ngày", "28-day baseline", "28일 기준"),
    "hs_thieu_nm": ("Chưa rõ nhà máy nên chưa phân tích nguyên nhân trên kho.",
                    "The factory is unknown, so the root-cause analysis was not run.",
                    "공장을 알 수 없어 창고에서 원인 분석을 하지 않았습니다."),
    "hs_tham_so": ("Câu hỏi nguyên nhân thiếu chỉ số, line hoặc kỳ hợp lệ nên chưa phân tích trên kho.",
                   "The root-cause question lacks a valid metric, line or period.",
                   "원인 질문에 유효한 지표, line 또는 기간이 없어 창고에서 분석하지 않았습니다."),
    "hs_ky_qua_dai": ("Kỳ hỏi %(d0)s–%(d1)s dài %(n)d ngày, quá dài để phân tích nguyên nhân (tối đa %(max)d ngày). "
                      "Bạn hỏi kỳ ngắn hơn nhé.",
                      "The period %(d0)s–%(d1)s is %(n)d days, too long for root-cause analysis (maximum %(max)d days). "
                      "Please ask for a shorter period.",
                      "조회 기간 %(d0)s–%(d1)s은(는) %(n)d일로 원인 분석에는 너무 깁니다 (최대 %(max)d일). 더 짧은 기간으로 질문해 주세요."),
    "hs_kho_tat": ("Phân tích nguyên nhân cần kho dữ liệu, kho đang tắt.",
                   "Root-cause analysis needs the data warehouse, which is turned off.",
                   "원인 분석에는 데이터 웨어하우스가 필요하지만 현재 꺼져 있습니다."),
    "hs_routing_test": ("Phân tích nguyên nhân chỉ chạy trên kho bản sao MES production (TMS / DJVN), không chạy cho %(nm)s.",
                        "Root-cause analysis only runs on the MES production copy (TMS / DJVN), not %(nm)s.",
                        "원인 분석은 MES production 사본(TMS / DJVN)에서만 실행되며 %(nm)s에서는 실행되지 않습니다."),
    "hs_khong_token": ("Phân tích nguyên nhân cần token MES của người hỏi để xác nhận quyền xem dữ liệu.",
                       "Root-cause analysis needs the asker's MES token to confirm access.",
                       "원인 분석에는 데이터 열람 권한을 확인하기 위해 질문자의 MES 토큰이 필요합니다."),
    "hs_token_tu_choi": ("MES không xác nhận quyền xem dữ liệu của token này nên chưa đọc kho để phân tích nguyên nhân.",
                         "The MES did not confirm this token's access, so the warehouse was not read.",
                         "MES가 이 토큰의 열람 권한을 확인하지 않아 원인 분석을 위해 창고를 읽지 않았습니다."),
    "hs_kho_loi": ("Không đọc được kho dữ liệu lúc này nên chưa phân tích được nguyên nhân.",
                   "The data warehouse could not be read right now, so no root-cause analysis.",
                   "지금은 데이터 웨어하우스를 읽을 수 없어 원인 분석을 하지 못했습니다."),
    "hs_khong_ro_ban_sao": ("Không xác định được ngày bản sao kho %(code)s nên chưa cắt được kỳ hỏi.",
                            "The warehouse copy date of %(code)s is unknown, so the period cannot be checked.",
                            "창고 %(code)s의 사본 날짜를 알 수 없어 조회 기간을 확인할 수 없습니다."),
    "hs_sau_ban_sao": ("Kỳ hỏi %(d0)s–%(d1)s nằm sau ngày bản sao kho %(code)s (%(nm)s, chụp ngày %(snap)s): kho chỉ có số tới hết "
                       "%(han)s. Bạn hỏi kỳ kết thúc trước hoặc bằng %(han)s nhé.",
                       "The period %(d0)s–%(d1)s is after the warehouse copy date of %(code)s (%(nm)s, taken %(snap)s): data only "
                       "runs through %(han)s. Please ask for a period ending on or before %(han)s.",
                       "조회 기간 %(d0)s–%(d1)s은(는) 창고 %(code)s의 사본 날짜(%(nm)s, %(snap)s 촬영) 이후입니다. 창고에는 %(han)s까지의 "
                       "수치만 있습니다. %(han)s 이전 또는 같은 날에 끝나는 기간으로 질문해 주세요."),
    "hs_line_0_nut": ("Không tìm thấy line %(line)s (đang dùng) trong đồ thị kho %(code)s — kiểm tra lại mã line.",
                      "Line %(line)s (active) was not found in the %(code)s warehouse graph — please check the line code.",
                      "창고 %(code)s의 그래프에서 line %(line)s(사용 중)을(를) 찾지 못했습니다 — line 코드를 확인해 주세요."),
    "hs_line_nhieu_nut": ("Line %(line)s ứng với %(n)d nút line đang dùng trong kho %(code)s: %(ids)s — chưa chọn được nút nào, "
                          "không đoán. Báo quản trị Sun kiểm tra mã trùng.",
                          "Line %(line)s matches %(n)d active line nodes in the %(code)s warehouse: %(ids)s — not guessing. Please "
                          "ask the Sun administrator to check the duplicate code.",
                          "line %(line)s이(가) 창고 %(code)s에서 사용 중인 line 노드 %(n)d개와 일치합니다: %(ids)s — 추측하지 않고 "
                          "선택하지 않았습니다. Sun 관리자에게 중복 코드 확인을 요청해 주세요."),
    "hs_nguon": ("Nguồn: kho bản sao %(snap)s (%(code)s), có thể lệch MES nếu dữ liệu được sửa sau ngày đó. Kỳ xét %(d0)s–%(d1)s so "
                 "với nền 28 ngày liền trước.",
                 "Source: warehouse copy of %(snap)s (%(code)s); may differ from the MES if data was edited after that date. Period "
                 "%(d0)s–%(d1)s vs the preceding 28-day baseline.",
                 "출처: %(snap)s 창고 사본(%(code)s). 그 날짜 이후 데이터가 수정되면 MES와 다를 수 있습니다. 검토 기간 %(d0)s–%(d1)s을 "
                 "직전 28일 기준과 비교했습니다."),
    "hs_cat_ky": ("Kỳ hỏi tới %(d1)s vượt ngày bản sao kho %(snap)s → chỉ tính tới %(that)s (ngày bản sao − 1).",
                  "The period runs to %(d1)s, past the warehouse copy date %(snap)s → computed only through %(that)s (copy date − 1).",
                  "조회 기간이 %(d1)s까지로 창고 사본 날짜 %(snap)s을(를) 넘어 %(that)s(사본 날짜 − 1)까지만 계산했습니다."),
    "hs_hai_bang": ("Lỗi sản phẩm (số sp lỗi) và linh kiện (lượng vật tư m/kg/cái) khác đơn vị → hai bảng xếp hạng riêng, không cộng chung.",
                    "Product defects (defective pcs) and parts (material qty m/kg/pcs) use different units → two separate "
                    "rankings, never added together.",
                    "제품 불량(불량품 수)과 부품(자재량 m/kg/개)은 단위가 달라 두 개의 순위표로 나누며 합산하지 않습니다."),
    "hs_khong_nghi_pham": ("Không có nghi phạm %(ten)s nào trong kỳ (kho không có dòng %(ten)s cho line %(line)s).",
                           "No %(ten)s suspects in the period (no %(ten)s rows in the warehouse for line %(line)s).",
                           "해당 기간에 %(ten)s 용의 항목이 없습니다 (창고에 line %(line)s의 %(ten)s 행이 없음)."),
    "hs_ten_loi": ("lỗi sản phẩm", "product defect", "제품 불량"),
    "hs_ten_dung": ("dừng máy", "downtime", "설비 정지"),
    "hs_ten_linh_kien": ("linh kiện", "part", "부품"),
    "tk_co_tat": ("Tra cứu kho tự do đang tắt.", "Free-form warehouse lookup is turned off.", "자유 형식 창고 조회가 꺼져 있습니다."),
    "tk_ky_khong_ro": ("Chưa xác định được kỳ đã đóng sổ trong kho %(code)s nên không tra kho cho kỳ %(d0)s–%(d1)s.",
                       "The closed periods of the %(code)s warehouse are unknown, so the warehouse was not used for %(d0)s–%(d1)s.",
                       "창고 %(code)s의 마감된 기간을 알 수 없어 %(d0)s–%(d1)s 기간은 창고를 조회하지 않았습니다."),
    "tk_tach_ky": (" Muốn số phần đã đóng sổ từ kho thì bạn hỏi tách: tới hết tháng %(hm)s/%(hy)s, và phần sau hỏi riêng.",
                   " For the closed part from the warehouse, ask separately: up to the end of %(hm)s/%(hy)s, then the rest on its own.",
                   " 마감된 부분의 수치를 창고에서 보려면 %(hy)s년 %(hm)s월 말까지와 그 이후를 나누어 질문해 주세요."),
    "tk_ky_mo": ("Kỳ %(d0)s–%(d1)s chưa đóng sổ trong kho %(code)s (kho mới có số tới hết tháng %(hm)s/%(hy)s) nên không tra kho; số kỳ "
                 "đang chạy lấy trực tiếp từ MES — bạn hỏi theo chỉ số cụ thể (sản lượng, lỗi, dừng máy, tồn kho...).%(tach)s",
                 "The period %(d0)s–%(d1)s is not closed in the %(code)s warehouse (closed through %(hm)s/%(hy)s), so the warehouse was "
                 "not used; open-period figures come straight from the MES — ask for a specific metric (output, defects, downtime, "
                 "stock...).%(tach)s",
                 "기간 %(d0)s–%(d1)s은(는) 창고 %(code)s에서 아직 마감되지 않아(%(hy)s년 %(hm)s월까지만 있음) 창고를 조회하지 않았습니다. "
                 "진행 중인 기간의 수치는 MES에서 직접 가져옵니다 — 구체적인 지표(생산량, 불량, 설비 정지, 재고...)로 질문해 주세요.%(tach)s"),
    "tk_sql_vuot_ky": ("Câu hỏi chạm tới kỳ chưa đóng sổ trong kho %(code)s (kho mới có số tới hết tháng %(hm)s/%(hy)s) nên không tra "
                       "kho; số kỳ đang chạy lấy trực tiếp từ MES.",
                       "The question reaches a period not yet closed in the %(code)s warehouse (closed through %(hm)s/%(hy)s), so the "
                       "warehouse was not used; open-period figures come straight from the MES.",
                       "질문이 창고 %(code)s에서 아직 마감되지 않은 기간(%(hy)s년 %(hm)s월까지만 있음)에 해당하여 창고를 조회하지 않았습니다. "
                       "진행 중인 기간의 수치는 MES에서 직접 가져옵니다."),
    "tk_ky_lech": ("Mình hiểu kỳ bạn hỏi là từ %(d0)s đến %(d1)s nhưng chưa viết được truy vấn kho khớp đúng kỳ này nên chưa trả số. "
                   "Bạn ghi rõ lại kỳ (từ ngày … đến ngày …, hoặc tháng …) giúp mình.",
                   "I understood the period as %(d0)s to %(d1)s but could not write a warehouse query matching exactly that period, so "
                   "no figures are shown. Please restate the period (from … to …, or a month).",
                   "질문하신 기간을 %(d0)s부터 %(d1)s까지로 이해했지만 정확히 그 기간에 맞는 창고 쿼리를 작성하지 못해 수치를 표시하지 "
                   "않았습니다. 기간(○일부터 ○일까지, 또는 ○월)을 다시 명확히 알려 주세요."),
    "tk_khong_ra_so": ("Chưa tra được kho cho câu này (không viết được truy vấn hợp lệ hoặc kho không đọc được). Bạn thử hỏi rõ hơn: số "
                       "liệu gì, kỳ nào.",
                       "Could not look this up in the warehouse (no valid query, or the warehouse could not be read). Please ask more "
                       "precisely: which figure, which period.",
                       "이 질문은 창고에서 조회하지 못했습니다 (유효한 쿼리를 만들 수 없거나 창고를 읽을 수 없음). 어떤 수치인지, 어느 "
                       "기간인지 더 구체적으로 질문해 주세요."),
    "tk_dong_sai_dang": ("Kết quả kho có dạng không đọc được nên không hiển thị (không đoán số).",
                         "The warehouse result had an unreadable shape, so nothing is shown (no guessing).",
                         "창고 결과의 형식을 읽을 수 없어 표시하지 않습니다 (수치를 추측하지 않음)."),
    "tk_0_dong": ("Kho %(code)s (%(nm)s) không có dòng nào khớp câu hỏi. Bản sao kho có thể lệch MES nếu dữ liệu được sửa sau ngày chụp.",
                  "The %(code)s warehouse (%(nm)s) has no rows matching the question. The warehouse copy may differ from the MES if data "
                  "was edited later.",
                  "창고 %(code)s(%(nm)s)에 질문과 일치하는 행이 없습니다. 촬영일 이후 데이터가 수정되면 창고 사본이 MES와 다를 수 있습니다."),
    "tk_nguon": ("Nguồn: kho bản sao MES %(code)s (%(nm)s); truy vấn do Sun viết từ câu hỏi, mọi số lấy nguyên từ kho. Có thể lệch MES nếu "
                 "dữ liệu được sửa sau ngày chụp.",
                 "Source: MES warehouse copy %(code)s (%(nm)s); the query was written by Sun from the question and every figure comes "
                 "straight from the warehouse. May differ from the MES if data was edited later.",
                 "출처: MES 창고 사본 %(code)s(%(nm)s). 쿼리는 Sun이 질문으로부터 작성했으며 모든 수치는 창고에서 그대로 가져왔습니다. "
                 "촬영일 이후 데이터가 수정되면 MES와 다를 수 있습니다."),
    "tk_bi_cat": ("Kết quả có thể bị cắt ở %(n)d dòng đầu.", "The result may be truncated to the first %(n)d rows.",
                  "결과가 처음 %(n)d행까지만 표시될 수 있습니다."),
    "tk_cach_tinh": ("Cách tính: %(gt)s", "Method: %(gt)s", "계산 방법: %(gt)s"),
    "tk_theo_thang": ("Số tồn kho theo tháng (cả tháng), không tách theo ngày: kỳ %(d0)s–%(d1)s không trọn tháng.",
                      "Stock figures are per whole month, not per day: the period %(d0)s–%(d1)s is not whole months.",
                      "재고 수치는 일별이 아닌 월 전체 기준입니다: 기간 %(d0)s–%(d1)s은(는) 월 전체가 아닙니다."),
    "tk_thieu_ky": ("Bạn muốn tra kho cho kỳ nào? Ghi rõ tháng hoặc khoảng ngày đã đóng sổ, ví dụ *tháng 8/2026*.",
                    "Which period should I look up in the warehouse? Name a closed month or date range, e.g. *August 2026*.",
                    "창고에서 어느 기간을 조회할까요? 마감된 월 또는 날짜 범위를 알려 주세요. 예: *2026년 8월*"),
    "tk_routing_test": ("Tra cứu kho chỉ chạy trên bản sao MES production (TMS / DJVN), không chạy cho %(nm)s.",
                        "Warehouse lookup only runs on the MES production copy (TMS / DJVN), not %(nm)s.",
                        "창고 조회는 MES production 사본(TMS / DJVN)에서만 실행되며 %(nm)s에서는 실행되지 않습니다."),
    "tk_kho_tat": ("Tra cứu kho cần kho dữ liệu, kho đang tắt.",
                   "Warehouse lookup needs the data warehouse, which is turned off.",
                   "창고 조회에는 데이터 웨어하우스가 필요하지만 현재 꺼져 있습니다."),
    "tk_khong_token": ("Tra cứu kho cần token MES của người hỏi để xác nhận quyền xem dữ liệu.",
                       "Warehouse lookup needs the asker's MES token to confirm access.",
                       "창고 조회에는 데이터 열람 권한을 확인하기 위해 질문자의 MES 토큰이 필요합니다."),
    "tk_token_tu_choi": ("MES không xác nhận quyền xem dữ liệu của token này nên chưa đọc kho.",
                         "The MES did not confirm this token's access, so the warehouse was not read.",
                         "MES가 이 토큰의 열람 권한을 확인하지 않아 창고를 읽지 않았습니다."),
    # --- BAI56 vong 2: ghi chu planner / app (khong con cap vi-en viet tay)
    "tk_ky_mo_ghi": ("Kỳ hỏi chưa đóng sổ trong kho nên số lấy trực tiếp từ MES (không lấy từ kho).",
                     "The period is not closed in the warehouse, so figures come straight from the MES (not from the warehouse).",
                     "질문한 기간은 창고에서 아직 마감되지 않아 수치를 창고가 아닌 MES에서 직접 가져왔습니다."),
    "pl_oee_loi": ("Không ghép được OEE: MES lỗi khi lấy dữ liệu OEE, bảng chỉ có sản lượng.",
                   "Could not attach OEE: the MES failed while fetching OEE data; the table shows output only.",
                   "OEE를 결합하지 못했습니다: OEE 데이터를 가져오는 중 MES 오류가 발생하여 표에는 생산량만 표시됩니다."),
    "pl_thang_trong_pad": ("Tháng %(ds)s không có dữ liệu — dòng chỉ điền cho đủ khoảng, không phải số đo.",
                           "No data for month(s) %(ds)s — those rows only pad the range, they are not measurements.",
                           "해당 월(%(ds)s)에 데이터가 없습니다 — 이 행들은 범위를 채우기 위한 것일 뿐 측정값이 아닙니다."),
    "pl_thang_trong_xh": ("Tháng %(ds)s không có dữ liệu — không tham gia xếp hạng (không phải bằng 0).",
                          "No data for month(s) %(ds)s — not included in the ranking (not zero).",
                          "해당 월(%(ds)s)에 데이터가 없어 순위에서 제외했습니다 (0이 아님)."),
    # --- BAI56 vong 2: scope_filters (ghi chu bo loc khong ap duoc)
    "sf_k_processCode": ("công đoạn", "process", "공정"),
    "sf_k_equipmentCode": ("máy", "machine", "설비"),
    "sf_k_materialCode": ("vật tư", "material", "자재"),
    "sf_k_partnerCode": ("nhà cung cấp", "supplier", "공급업체"),
    "sf_k_modelCode": ("model", "model", "모델"),
    "sf_k_ma": ("mã", "code", "대상"),
    "sf_pv_line": ("toàn line %(s)s", "the whole line %(s)s", "line %(s)s 전체"),
    "sf_pv_nm": ("toàn nhà máy %(s)s", "the whole factory %(s)s", "공장 %(s)s 전체"),
    "sf_pv_bang": ("toàn bảng", "the whole table", "표 전체"),
    "sf_khong_cot": ("Bảng này không có cột %(k)s nên chưa lọc được theo %(k)s %(code)s — số là %(pv)s, không riêng mã đó.",
                     "This table has no %(k)s column, so it could not be filtered to %(k)s %(code)s — figures cover %(pv)s, not just that code.",
                     "이 표에는 %(k)s 열이 없어 %(k)s %(code)s 기준으로 필터링하지 못했습니다 — 수치는 %(pv)s 기준이며 해당 코드만의 수치가 아닙니다."),
    "sf_khong_dong": ("Không có dòng nào mang mã %(k)s %(code)s trong dữ liệu trả về — kiểm lại mã, hoặc kỳ này không phát sinh.",
                      "No row carries %(k)s code %(code)s in the returned data — check the code, or nothing happened in this period.",
                      "반환된 데이터에 %(k)s 코드 %(code)s의 행이 없습니다 — 코드를 확인하거나 이 기간에 발생한 내역이 없는지 확인해 주세요."),
    # --- BAI56 vong 2: ghi chu mes_api_adapter + supply_service (ton kho / loi thanh pham / lenh SX)
    "mes_ngay_khong_ro": ("không rõ ngày", "unknown date", "날짜 불명"),
    "loi_line_khong_ro": ("Có %(n)s lỗi chưa rõ line (bản ghi lỗi không ghi line) nên gộp vào nhóm không rõ line; tổng số lỗi vẫn đủ, không bỏ dòng nào.",
                          "%(n)s defects have no line recorded (the defect record carries no line), so they are grouped under unknown line; the defect total is still complete, no row is dropped.",
                          "라인이 기록되지 않은 불량 %(n)s건이 있어 알 수 없는 라인 그룹으로 묶었습니다. 불량 총합은 그대로이며 행이 누락되지 않았습니다."),
    "mes_loi_tp_chua_khai": ("%(nm)s: chưa khai báo lỗi thành phẩm (process defect) trên MES nên kết quả rỗng/0 này KHÔNG có nghĩa là không có lỗi; lỗi linh kiện của %(nm)s thì có dữ liệu.",
                             "%(nm)s: finished-product defects (process defect) are not declared on the MES, so this empty/0 result does NOT mean there were no defects; part defects of %(nm)s do have data.",
                             "%(nm)s: MES에 완제품 불량(process defect)이 등록되어 있지 않아 이 빈 결과/0은 불량이 없다는 뜻이 아닙니다. %(nm)s의 부품 불량은 데이터가 있습니다."),
    "mes_defect_no_measure": ("%(nm)s: kế hoạch không khai đo lỗi nên không tính được tỉ lệ lỗi; kết quả này KHÔNG có nghĩa là không có lỗi.",
                              "%(nm)s: the plan does not declare a defect measure, so the defect rate cannot be calculated; this result does NOT mean there were no defects.",
                              "%(nm)s: 계획이 불량 측정 항목을 선언하지 않아 불량률을 계산할 수 없습니다. 이 결과는 불량이 없다는 뜻이 아닙니다."),
    "mes_loi_ngay_ghi_nhan": ("Số lỗi tính theo ngày ghi nhận %(ngay)s; phần ca đêm sau 00:00 không tách được theo giờ nên chưa gồm.",
                               "Defect counts are by record date %(ngay)s; the night-shift part after 00:00 cannot be split by hour, so it is not included yet.",
                               "\ubd88\ub7c9 \uc218\ub294 \uae30\ub85d\uc77c %(ngay)s \uae30\uc900\uc73c\ub85c \uc9d1\uacc4\ub429\ub2c8\ub2e4; 00:00 \uc774\ud6c4 \uc57c\uac04 \ubd80\ubd84\uc740 \uc2dc\uac04\ubcc4\ub85c \ubd84\ub9ac\ud560 \uc218 \uc5c6\uc5b4 \ud3ec\ud568\ub418\uc9c0 \uc54a\uc558\uc2b5\ub2c8\ub2e4."),

    "mes_loi_kho": ("Lỗi thành phẩm từ %(d0)s đến %(d1)s (ngày lịch, các tháng đã đóng), chỉ lỗi nhập tay (MANUAL) như màn hình MES. Nguồn: kho bản sao %(snap)s (%(code)s, MES production).",
                    "Finished-product defects from %(d0)s to %(d1)s (calendar days, closed months), manual entries (MANUAL) only, as on the MES screen. Source: data warehouse copy of %(snap)s (%(code)s, MES production).",
                    "%(d0)s부터 %(d1)s까지의 완제품 불량 (달력 기준 일, 마감된 월), MES 화면과 같이 수기 입력(MANUAL) 불량만 포함합니다. 출처: %(snap)s 데이터 웨어하우스 사본(%(code)s, MES production)."),
    "mes_lenh_kho": ("Lệnh sản xuất có ngày kế hoạch từ %(d0)s đến %(d1)s (ngày lịch, các tháng đã đóng), mọi trạng thái. Nguồn: kho bản sao %(snap)s (%(code)s, MES production) — chỉ có mã line/model. Tact TB = tổng tact time / số lệnh có tact time (lệnh không có tact không tính); nhóm không lệnh nào có tact: để trống.",
                     "Production orders with plan date from %(d0)s to %(d1)s (calendar days, closed months), all statuses. Source: data warehouse copy of %(snap)s (%(code)s, MES production) — line/model codes only. Avg tact = total tact time / orders that have a tact time (orders without tact excluded); blank when no order in the group has one.",
                     "계획일이 %(d0)s부터 %(d1)s까지인 생산 오더 (달력 기준 일, 마감된 월), 모든 상태. 출처: %(snap)s 데이터 웨어하우스 사본(%(code)s, MES production) — line/model 코드만 있음. 평균 tact = tact time 합계 / tact time이 있는 오더 수 (tact가 없는 오더는 제외), tact가 있는 오더가 없는 그룹은 공란."),
    "sup_gap": (" Cột Chênh lệch = tồn chốt − tồn tính theo nhập/xuất (MES ghi như vậy).",
                " Difference = closing stock − stock computed from in/out (as recorded by MES).",
                " 차이 열 = 마감 재고 − 입고/출고로 계산한 재고 (MES 기록 기준)."),
    "sup_ton_chot": ("Tồn kho tháng %(m)s là số chốt kỳ (closing_qty) của kỳ kho đã đóng, từ %(s)s đến %(e)s (giờ VN); tách theo đơn vị, không cộng giữa kho / line / NCC. Nguồn: kho %(code)s (MES production), bản sao %(snap)s.",
                     "Stock for %(m)s is the period-closing figure (closing_qty) of the closed inventory period, %(s)s to %(e)s (Vietnam time); split by unit, warehouse / line / supplier not added together. Source: data warehouse %(code)s (MES production), copy of %(snap)s.",
                     "%(m)s 재고는 마감된 재고 기간 %(s)s부터 %(e)s까지(베트남 시간)의 기간 마감 수치(closing_qty)입니다. 단위별로 나누며 창고 / line / 공급업체 간에는 합산하지 않습니다. 출처: 데이터 웨어하우스 %(code)s (MES production), %(snap)s 사본."),
    "sup_ton_thang_mac_dinh": ("Tồn kho tháng %(m)s là tháng hiện tại, tính đến hôm nay — kỳ đang mở, số còn thay đổi tới khi đóng kỳ. Nguồn: API MES, gộp theo vật tư.",
                     "Stock for %(m)s is the current month, as of today — the period is still open, so figures may change until it closes. Source: MES API, grouped by material.",
                     "%(m)s월 재고는 현재 월 기준이며 오늘까지의 수치입니다 — 기간이 아직 마감되지 않아 마감될 때까지 수치가 바뀔 수 있습니다. 출처: MES API, 자재별 합산."),
    "sup_nxt_kho": ("Nhập/xuất/tồn tháng %(m)s theo kỳ kho đã đóng, từ %(s)s đến %(e)s (giờ VN); Tồn cuối kỳ là tồn chốt (closingQty), gộp theo vật tư.%(gap)s Nguồn: kho %(code)s (MES production), bản sao %(snap)s.",
                    "Stock in/out for %(m)s by the closed inventory period, %(s)s to %(e)s (Vietnam time); ending stock is the closing figure (closingQty), grouped by material.%(gap)s Source: data warehouse %(code)s (MES production), copy of %(snap)s.",
                    "%(m)s 입고/출고/재고를 마감된 재고 기간 %(s)s부터 %(e)s까지(베트남 시간) 기준으로 표시합니다. 기말 재고는 마감 수치(closingQty)이며 자재별로 합산했습니다.%(gap)s 출처: 데이터 웨어하우스 %(code)s (MES production), %(snap)s 사본."),
    "sup_nxt_ton_dau0": ("Kỳ %(m)s không có tồn đầu kỳ trong kho (không có tồn chốt tháng trước) cho %(n)d vật tư: cột Tồn đầu kỳ ghi 0, số trên MES có thể khác.",
                         "Period %(m)s has no opening stock in the data warehouse (no closing stock of the previous month) for %(n)d materials: opening stock shows 0, MES may differ.",
                         "%(m)s 기간에는 자재 %(n)d개의 기초 재고가 웨어하우스에 없습니다 (전월 마감 재고 없음): 기초 재고 열은 0으로 표시되며 MES의 수치는 다를 수 있습니다."),
    "sup_nxt_ky_trung": ("Kho có %(n)d vật tư ghi ở hai kỳ cùng thời điểm đóng (dữ liệu kỳ trùng, đã cộng): số của các vật tư này là tổng hai kỳ, nên đối chiếu với MES.",
                         "%(n)d materials appear in two periods with the same closing time (duplicate period data, summed): their figures are the total of both periods, check against MES.",
                         "웨어하우스에서 자재 %(n)d개가 마감 시각이 같은 두 기간에 기록되어 있습니다 (기간 데이터 중복, 합산함): 이 자재의 수치는 두 기간의 합계이므로 MES와 대조해 주세요."),
    "sup_nxt_api_hien_tai": ("Kỳ %(m)s chưa chốt: Tồn cuối kỳ là tồn hiện tại (currentQty = tồn đầu kỳ + nhập − xuất), chưa phải số chốt. Nguồn: API MES, gộp theo vật tư.",
                             "Period %(m)s is not closed yet: ending stock is the current stock (currentQty = opening + in − out), not the closing figure. Source: MES API, grouped by material.",
                             "%(m)s 기간은 아직 마감되지 않았습니다: 기말 재고는 현재 재고(currentQty = 기초 + 입고 − 출고)이며 마감 수치가 아닙니다. 출처: MES API, 자재별 합산."),
    "sup_nxt_api_chua_chot": ("Kỳ %(m)s chưa chốt: số còn thay đổi tới khi đóng kỳ. Nguồn: API MES, gộp theo vật tư.",
                              "Period %(m)s is not closed yet: figures may change until the period closes. Source: MES API, grouped by material.",
                              "%(m)s 기간은 아직 마감되지 않았습니다: 기간이 마감될 때까지 수치가 바뀔 수 있습니다. 출처: MES API, 자재별 합산."),
    "sup_nxt_api_mot_phan": ("Kỳ %(m)s MES mới chốt tồn một phần: %(n)d vật tư chưa có tồn chốt. Tồn cuối kỳ 0 ở dòng chưa chốt = MES chưa chốt, không phải hết hàng.",
                             "Period %(m)s is only partly closed in MES: %(n)d materials have no closing stock yet. Ending stock 0 on those rows = not closed in MES yet, not out of stock.",
                             "%(m)s 기간은 MES에서 재고가 일부만 마감되었습니다: 자재 %(n)d개는 아직 마감 재고가 없습니다. 마감되지 않은 행의 기말 재고 0은 MES에서 아직 마감하지 않았다는 뜻이며 재고 소진이 아닙니다."),
    "sup_nxt_api": ("Nhập/xuất/tồn tháng %(m)s từ API MES (báo cáo chốt tồn kho), gộp theo vật tư; Tồn cuối kỳ là tồn chốt (closingQty).%(gap)s",
                    "Stock in/out for %(m)s from the MES API (stock closing report), grouped by material; ending stock is the closing figure (closingQty).%(gap)s",
                    "%(m)s 입고/출고/재고는 MES API(재고 마감 보고서) 기준이며 자재별로 합산했습니다. 기말 재고는 마감 수치(closingQty)입니다.%(gap)s"),
    # --- BAI56 vong 3: dau_hieu_ca (cau co dinh khi cau hoi co khung gio / ca)
    "dh_huong_dan": ("Sun chưa tách được số theo ca cho riêng một ca hay theo khung giờ, nên không trả số cả ngày thay cho ca.\n"
                     "• Anh/chị hỏi số cả ngày chia theo từng ca, ví dụ *sản lượng theo ca hôm qua*\n"
                     "• Hoặc hỏi số cả ngày, ví dụ *sản lượng hôm qua*",
                     "Sun cannot split figures by shift for a single shift or a clock-time window yet, so it will not give "
                     "whole-day figures in place of a shift.\n"
                     "• Ask for the day broken down by shift, e.g. *output by shift yesterday*\n"
                     "• Or ask for the whole day, e.g. *output yesterday*",
                     "Sun은 아직 한 교대(근무조)만의 수치나 시간대별 수치를 나누지 못해서, 하루 전체 수치로 대신 답하지 않습니다.\n"
                     "• 하루를 교대별로 나눠 물어봐 주세요. 예: *어제 교대별 생산량*\n"
                     "• 또는 하루 단위로 물어봐 주세요. 예: *어제 생산량*"),
    "dh_khung_chua_toi_hn": ("Khung *%(k)s* hôm nay chưa tới nên chưa có số.",
                             "The window *%(k)s* has not happened yet today, so there is no data.",
                             "오늘 *%(k)s* 시간대는 아직 오지 않아 수치가 없습니다."),
    "dh_khung_chua_toi_tl": ("Khung *%(k)s* ở ngày chưa tới nên chưa có số.",
                             "The window *%(k)s* is on a day that has not come yet, so there is no data.",
                             "*%(k)s* 시간대는 아직 오지 않은 날이라 수치가 없습니다."),
    "dh_khung_gio": ("Sun chưa lọc được số theo khung giờ (từ giờ này đến giờ kia), nên không trả số cả ngày thay thế.\n"
                     "• Anh/chị hỏi số cả ngày chia theo từng ca, ví dụ *sản lượng theo ca hôm qua*\n"
                     "• Hoặc hỏi số cả ngày, ví dụ *sản lượng hôm qua*",
                     "Sun cannot filter figures by a clock-time window yet, so it will not give whole-day figures instead.\n"
                     "• Ask for the day broken down by shift, e.g. *output by shift yesterday*\n"
                     "• Or ask for the whole day, e.g. *output yesterday*",
                     "Sun은 아직 시간대(몇 시부터 몇 시까지)로 수치를 거르지 못해서, 하루 전체 수치로 대신 답하지 않습니다.\n"
                     "• 하루를 교대별로 나눠 물어봐 주세요. 예: *어제 교대별 생산량*\n"
                     "• 또는 하루 단위로 물어봐 주세요. 예: *어제 생산량*"),
    # --- 4.5 G3: shift frame notes (shared source, no hardcoding in app.py)
    "shift_frame_note": ("Số dưới đây chỉ tính trong ca %(shift)s, khung %(start)s–%(end)s, ngày làm việc %(work)s.",
                         "Figures below cover only shift %(shift)s, frame %(start)s–%(end)s, workday %(work)s.",
                         "아래 수치는 %(shift)s 교대, %(start)s–%(end)s 시간대, 작업일 %(work)s에 대해서만 계산한 것입니다."),
    "shift_no_calendar": ("Không có lịch ca cho line %(line)s ngày làm việc %(work)s nên Sun không trả số cả ngày thay cho ca.",
                          "There is no shift calendar for line %(line)s on workday %(work)s, so Sun will not give whole-day figures in place of a shift.",
                          "%(work)s 작업일 %(line)s 라인에 대한 교대 일정이 없어 하루 전체 수치로 대신 답하지 않습니다."),
    "shift_ambiguous": ("Ca hỏi cho line %(line)s ngày làm việc %(work)s mơ hồ, không xác định được duy nhất một khung ca nên Sun không trả số cả ngày thay cho ca.",
                        "The shift asked for line %(line)s on workday %(work)s is ambiguous and does not identify a single frame, so Sun will not give whole-day figures in place of a shift.",
                        "%(work)s 작업일 %(line)s 라인에 대해 물은 교대가 모호해 단일 시간대를 특정할 수 없어 하루 전체 수치로 대신 답하지 않습니다."),
    # --- BAI56 vong 3: phep_tinh (cau ket qua / ly do / ghi chu), pN = tham so vi tri cu
    'pt_01': ('dòng %(p0)d',
          'row %(p0)d',
          '%(p0)d행'),
    'pt_02': ('dòng %(p0)d (%(p1)s) thiếu số ở cột %(p2)s',
          'row %(p0)d (%(p1)s) has no value in column %(p2)s',
          '%(p0)d행(%(p1)s): %(p2)s 열에 값이 없습니다'),
    'pt_03': ('dòng %(p0)d (%(p1)s) cột %(p2)s không đọc được số (%(p3)r)',
          'row %(p0)d (%(p1)s) column %(p2)s is not a readable number (%(p3)r)',
          '%(p0)d행(%(p1)s): %(p2)s 열의 값을 숫자로 읽을 수 없습니다 (%(p3)r)'),
    'pt_04': ("cột %(p0)s là tỷ lệ (%%) — không cộng/chia tỷ lệ theo dòng; hỏi 'trung bình' để gộp Σtử ÷ Σmẫu",
          "column %(p0)s is a rate (%%) — rates are not added; ask for the 'average' to pool Σnumerator ÷ Σdenominator",
          "%(p0)s 열은 비율(%%)이므로 행 단위로 더하거나 나눌 수 없습니다 — '평균'을 물으시면 Σ분자 ÷ Σ분모로 합산해 드립니다"),
    'pt_05': ('cột %(p0)s đã là trung bình của nhóm — không cộng/lấy trung bình lại',
          'column %(p0)s is already a group average — not summed or re-averaged',
          '%(p0)s 열은 이미 그룹 평균이므로 합산하거나 다시 평균을 내지 않습니다'),
    'pt_06': ('chưa biết cột %(p0)s có cộng được không — không tính',
          'not sure column %(p0)s can be added — not computed',
          '%(p0)s 열을 더해도 되는지 알 수 없어 계산하지 않습니다'),
    'pt_07': ('bảng không có cột %(p0)s',
          'the table has no column %(p0)s',
          '표에 %(p0)s 열이 없습니다'),
    'pt_08': ('bảng không có cột số cộng được',
          'the table has no additive numeric column',
          '표에 합산할 수 있는 숫자 열이 없습니다'),
    'pt_09': ('chưa rõ tính trên cột nào (%(p0)s)',
          'unclear which column to use (%(p0)s)',
          '어느 열로 계산할지 불분명합니다 (%(p0)s)'),
    'pt_10': ("không thấy dòng '%(p0)s' trong bảng",
          "row '%(p0)s' is not in the table",
          "표에서 '%(p0)s' 행을 찾을 수 없습니다"),
    'pt_11': ('bảng chỉ có %(p0)d dòng đầu (bị cắt) — tính trên cả bảng sẽ sai, cần lấy đủ dữ liệu',
          'the table holds only the first %(p0)d rows (truncated) — a whole-table result would be wrong',
          '표에는 처음 %(p0)d행만 있습니다(잘림) — 전체 표 기준으로 계산하면 틀리므로 데이터를 모두 가져와야 합니다'),
    'pt_12': ('tổng không hữu hạn',
          'the total is not finite',
          '합계가 유한하지 않습니다'),
    'pt_13': ('có số âm ở dòng %(p0)s — số bất thường, vẫn cộng đúng như dữ liệu',
          'negative values in rows %(p0)s — abnormal, summed as given',
          '%(p0)s행에 음수 값이 있습니다 — 비정상 수치이지만 데이터 그대로 합산했습니다'),
    'pt_14': ('tổng %(p0)s (%(p1)d dòng)',
          'total %(p0)s (%(p1)d rows)',
          '%(p0)s 합계 (%(p1)d행)'),
    'pt_15': ('cột %(p0)s là tỷ lệ không có tử/mẫu trong bảng — không lấy trung bình cộng %%',
          'column %(p0)s is a rate without numerator/denominator — no plain average of %%',
          '%(p0)s 열은 표에 분자/분모가 없는 비율이므로 단순 평균(%%)을 내지 않습니다'),
    'pt_16': ('không gộp được %(p0)s: %(p1)s',
          'cannot pool %(p0)s: %(p1)s',
          '%(p0)s 합산 불가: %(p1)s'),
    'pt_17': ('%(p0)s gộp %(p1)d dòng',
          '%(p0)s pooled over %(p1)d rows',
          '%(p0)s 합산 (%(p1)d행)'),
    'pt_18': ('gộp Σtử ÷ Σmẫu, không lấy trung bình cộng các %',
          'pooled Σnumerator ÷ Σdenominator, not a plain average of %',
          'Σ분자 ÷ Σ분모로 합산, %의 단순 평균은 사용하지 않음'),
    'pt_19': ('trung bình %(p0)s mỗi dòng (%(p1)d dòng)',
          'average %(p0)s per row (%(p1)d rows)',
          '행당 %(p0)s 평균 (%(p1)d행)'),
    'pt_20': ('cột %(p0)s có số âm — tỷ trọng không có nghĩa',
          'column %(p0)s has negative values — share is meaningless',
          '%(p0)s 열에 음수 값이 있어 비중이 의미가 없습니다'),
    'pt_21': ('tổng %(p0)s = %(p1)s — không chia được',
          'total %(p0)s = %(p1)s — cannot divide',
          '%(p0)s 합계 = %(p1)s — 나눌 수 없습니다'),
    'pt_22': ('bảng thiếu cột số lỗi (%(p0)s) hoặc sản lượng (%(p1)s)',
          'the table lacks a defect column (%(p0)s) or an output column (%(p1)s)',
          '표에 불량 열(%(p0)s) 또는 생산량 열(%(p1)s)이 없습니다'),
    'pt_23': ('%(p0)s: %(p1)s = %(p2)r — không tính được',
          '%(p0)s: %(p1)s = %(p2)r — not computable',
          '%(p0)s: %(p1)s = %(p2)r — 계산할 수 없습니다'),
    'pt_24': ('gộp %(p0)d dòng',
          'pooled %(p0)d rows',
          '%(p0)d행 합산'),
    'pt_25': ('không gộp được: %(p0)s',
          'cannot pool: %(p0)s',
          '합산 불가: %(p0)s'),
    'pt_26': ('chưa rõ so cột nào',
          'unclear which column to compare',
          '어느 열을 비교할지 불분명합니다'),
    'pt_27': ("không thấy dòng '%(p0)s'",
          "row '%(p0)s' not found",
          "'%(p0)s' 행을 찾을 수 없습니다"),
    'pt_28': ("'%(p0)s' khớp %(p1)d dòng — không đoán",
          "'%(p0)s' matches %(p1)d rows — not guessing",
          "'%(p0)s'이(가) %(p1)d행과 일치합니다 — 추측하지 않습니다"),
    'pt_29': ('cần đúng 2 dòng để so (đang có %(p0)d)',
          'exactly 2 rows are needed (got %(p0)d)',
          '비교하려면 정확히 2행이 필요합니다 (현재 %(p0)d행)'),
    'pt_30': ('cột %(p0)s không đọc được số ở một trong hai dòng (%(p1)r, %(p2)r)',
          'column %(p0)s is unreadable in one of the rows (%(p1)r, %(p2)r)',
          '두 행 중 한 곳에서 %(p0)s 열의 값을 숫자로 읽을 수 없습니다 (%(p1)r, %(p2)r)'),
    'pt_31': ('hiệu không hữu hạn',
          'the difference is not finite',
          '차이가 유한하지 않습니다'),
    'pt_32': ('điểm %',
          'pct points',
          '%p'),
    'pt_33': ('%(p0)s − %(p1)s (%(p2)s)',
          '%(p0)s − %(p1)s (%(p2)s)',
          '%(p0)s − %(p1)s (%(p2)s)'),
    'pt_34': ('bảng không có cột kỳ (tháng/tuần/ngày) ở mọi dòng — không so giữa các kỳ',
          'the table has no period column (month/week/date) on every row',
          '모든 행에 기간 열(월/주/일)이 없어 기간 간 비교를 하지 않습니다'),
    'pt_35': ('chưa biết cột %(p0)s có so được không — không tính',
          'not sure column %(p0)s can be compared — not computed',
          '%(p0)s 열을 비교해도 되는지 알 수 없어 계산하지 않습니다'),
    'pt_36': ('bảng chỉ có 1 kỳ — không có gì để so',
          'only one period in the table',
          '표에 기간이 1개뿐이라 비교할 대상이 없습니다'),
    'pt_37': ('cần đúng 2 kỳ để so (đang có %(p0)d)',
          'exactly 2 periods are needed (got %(p0)d)',
          '비교하려면 정확히 2개 기간이 필요합니다 (현재 %(p0)d개)'),
    'pt_38': ("không thấy kỳ '%(p0)s' trong bảng",
          "period '%(p0)s' is not in the table",
          "표에서 '%(p0)s' 기간을 찾을 수 없습니다"),
    'pt_39': ('hai kỳ trùng nhau',
          'the two periods are the same',
          '두 기간이 같습니다'),
    'pt_40': ('bảng có %(p0)d kỳ — so kỳ cuối (%(p1)s) với kỳ liền trước (%(p2)s); muốn so hai kỳ khác thì nêu tên kỳ',
          '%(p0)d periods in the table — comparing the last (%(p1)s) with the one before (%(p2)s)',
          '표에 기간이 %(p0)d개 있어 마지막 기간(%(p1)s)과 바로 앞 기간(%(p2)s)을 비교합니다. 다른 두 기간을 비교하려면 기간 이름을 알려 주세요'),
    'pt_41': ('giảm',
          'down',
          '감소'),
    'pt_42': ('tăng',
          'up',
          '증가'),
    'pt_43': ('không đổi',
          'unchanged',
          '변화 없음'),
    'pt_44': ('%(p0)s → %(p1)s (%(p2)s, %(p3)s)',
          '%(p0)s → %(p1)s (%(p2)s, %(p3)s)',
          '%(p0)s → %(p1)s (%(p2)s, %(p3)s)'),
    'pt_45': ('cột tỷ lệ: hiệu tính bằng điểm %, không phải % thay đổi',
          'rate column: difference in percentage points, not a % change',
          '비율 열: 차이는 변화율(%)이 아니라 퍼센트포인트로 계산'),
    'pt_46': ('%% thay đổi so với %(p0)s',
          '%% change vs %(p0)s',
          '%(p0)s 대비 변화율(%%)'),
    'pt_47': ('kỳ %(p0)s = %(p1)s — không tính được %% thay đổi',
          'period %(p0)s = %(p1)s — no %% change',
          '%(p0)s 기간 = %(p1)s — 변화율(%%)을 계산할 수 없습니다'),
    'pt_48': ('mỗi kỳ cộng các dòng cùng kỳ',
          'rows of the same period are summed',
          '같은 기간의 행은 합산합니다'),
    'pt_49': ('câu không nêu chỉ số — dùng cột %(p0)s (thực tế); muốn chỉ số khác thì nêu tên',
          'no metric named — used column %(p0)s (actual); name another metric if needed',
          '지표가 지정되지 않아 %(p0)s 열(실적)을 사용했습니다. 다른 지표는 이름을 알려 주세요'),
    'pt_50': ('số giá trị khác nhau của %(p0)s',
          'distinct values of %(p0)s',
          '%(p0)s의 고유 값 개수'),
    'pt_51': ('đếm khác nhau(%(p0)s)',
          'distinct count(%(p0)s)',
          '고유 개수(%(p0)s)'),
    'pt_52': ('số dòng',
          'row count',
          '행 수'),
    'pt_53': ('đếm dòng',
          'row count',
          '행 수 세기'),
    'pt_54': ('bảng thiếu cột sản lượng (%(p0)s)',
          'the table lacks an output column (%(p0)s)',
          '표에 생산량 열(%(p0)s)이 없습니다'),
    'pt_55': ('bảng không có cột kế hoạch và người dùng không nêu mục tiêu',
          'the table has no plan column and no target was given',
          '표에 계획 열이 없고 목표도 지정되지 않았습니다'),
    'pt_56': ('kế hoạch = %(p0)s — không tính phần còn thiếu',
          'plan = %(p0)s — remaining not computed',
          '계획 = %(p0)s — 부족분을 계산하지 않습니다'),
    'pt_57': ('mục tiêu người dùng nêu',
          'user target',
          '사용자 지정 목표'),
    'pt_58': ('kế hoạch',
          'plan',
          '계획'),
    'pt_59': ('thực tế',
          'actual',
          '실적'),
    'pt_60': ('còn thiếu',
          'remaining',
          '부족분'),
    'pt_61': ('vượt',
          'above by',
          '초과'),
    'pt_62': ('kỳ chưa kết thúc — số tính đến lúc lấy dữ liệu',
          'the period is still open — figures are as of data time',
          '기간이 아직 끝나지 않았습니다 — 데이터를 가져온 시점까지의 수치입니다'),
    'pt_63': ('kỳ đã đóng — không còn ngày để chia',
          'the period is closed — no days left',
          '기간이 이미 마감되어 나눌 남은 일수가 없습니다'),
    'pt_64': ('chưa rõ còn bao nhiêu ngày làm việc (%(p0)r)',
          'unknown number of working days left (%(p0)r)',
          '남은 근무일 수를 알 수 없습니다 (%(p0)r)'),
    'pt_65': ('đã đạt/vượt — không cần thêm mỗi ngày',
          'already reached — nothing needed per day',
          '이미 달성/초과하여 매일 추가로 필요한 양이 없습니다'),
    'pt_66': ('cần mỗi ngày (%(p0)d ngày còn lại)',
          'needed per day (%(p0)d days left)',
          '하루 필요량 (남은 %(p0)d일)'),
    'pt_67': ('⌈còn thiếu ÷ %(p0)d ngày⌉',
          '⌈remaining ÷ %(p0)d days⌉',
          '⌈부족분 ÷ %(p0)d일⌉'),
    'pt_68': ('dự báo cuối ca chỉ làm cho TMS (nhà máy %(p0)s chưa có)',
          'end-of-shift forecast is TMS only (factory %(p0)s not covered)',
          '교대 종료 예측은 TMS만 지원합니다 (공장 %(p0)s은(는) 미지원)'),
    'pt_69': ('dự báo chỉ cho ngày SX đang chạy — kỳ này không phải hôm nay',
          'forecast only for the running production day — this period is not today',
          '예측은 진행 중인 생산일에만 제공됩니다 — 이 기간은 오늘이 아닙니다'),
    'pt_70': ('không có lịch ca hôm nay (thiếu quyền MD01010203 hoặc MES không trả)',
          'no shift calendar for today (no MD01010203 access or MES returned none)',
          '오늘 교대 일정이 없습니다 (MD01010203 권한이 없거나 MES가 응답하지 않음)'),
    'pt_71': ('đang ngoài ca — không dự báo',
          'outside shift hours — no forecast',
          '근무 시간 외이므로 예측하지 않습니다'),
    'pt_72': ('chưa có phút làm việc nào trôi qua (%(p0)s/%(p1)s phút) — không dự báo',
          'no working minutes elapsed yet (%(p0)s/%(p1)s min) — no forecast',
          '경과한 근무 시간이 아직 없습니다 (%(p0)s/%(p1)s분) — 예측하지 않습니다'),
    'pt_73': ('tổng phút (%(p0)s) nhỏ hơn phút đã qua (%(p1)s) — lịch lạ, không dự báo',
          'total minutes (%(p0)s) below elapsed (%(p1)s) — odd calendar, no forecast',
          '총 시간(%(p0)s분)이 경과 시간(%(p1)s분)보다 적습니다 — 비정상 일정이므로 예측하지 않습니다'),
    'pt_74': ('sản lượng âm (%(p0)s) — không dự báo',
          'negative output (%(p0)s) — no forecast',
          '생산량이 음수(%(p0)s)입니다 — 예측하지 않습니다'),
    'pt_75': ('thực tế đến giờ',
          'actual so far',
          '현재까지 실적'),
    'pt_76': ('%(p0)s đến cuối ca %(p1)s',
          '%(p0)s to end of %(p1)s',
          '%(p0)s, 교대 %(p1)s 종료까지'),
    'pt_77': ('%(p0)s: thực tế × tổng phút ÷ phút đã qua; đã qua %(p1)s/%(p2)s phút làm việc',
          '%(p0)s: actual × total minutes ÷ elapsed minutes; elapsed %(p1)s/%(p2)s working minutes',
          '%(p0)s: 실적 × 총 시간 ÷ 경과 시간; 경과 %(p1)s/%(p2)s분 근무'),
    'pt_78': ('chưa tính được: phép này chưa có. Các phép có: %(p0)s',
          'not computed yet: this operation is not supported. Available: %(p0)s',
          '아직 계산할 수 없습니다: 지원하지 않는 계산입니다. 지원 항목: %(p0)s'),
    'pt_79': ('chưa tính được: %(p0)s',
          'not computed: %(p0)s',
          '계산할 수 없습니다: %(p0)s'),
    'pt_80': ('bảng rỗng — không có gì để tính',
          'the table is empty — nothing to compute',
          '표가 비어 있어 계산할 것이 없습니다'),
    'pt_81': ('lỗi khi tính — không đưa số',
          'error while computing — no figure given',
          '계산 중 오류가 발생하여 수치를 제공하지 않습니다'),
    'pt_86': ('chưa rõ so cột nào (%(p0)s)',
          'unclear which column to compare (%(p0)s)',
          '어느 열을 비교할지 불분명합니다 (%(p0)s)'),
    'pt_87': ('không có cột số',
          'no numeric column',
          '숫자 열 없음'),
    'pt_88': ('mỗi kỳ có nhiều dòng%(p0)s — không gộp được để so giữa các kỳ',
          'several rows per period%(p0)s — cannot pool to compare periods',
          '기간마다 행이 여러 개%(p0)s — 기간 간 비교를 위해 합산할 수 없습니다'),
    'pt_89': (' và bảng bị cắt',
          ' and the table is truncated',
          ' 이며 표가 잘렸습니다'),
    'pt_90': (' (cột tỷ lệ)',
          ' (rate column)',
          ' (비율 열)'),
    'pt_91': ('đạt % mục tiêu',
          '% of target',
          '목표 대비 달성 %'),
    'pt_92': ('đạt % KH',
          '% of plan',
          '계획 대비 달성 %'),
    'pt_du_bao': ('dự báo (tuyến tính theo phút làm việc của lịch ca)',
          'forecast (linear by working minutes of the shift calendar)',
          '예측 (교대 일정의 근무 시간 기준 선형)'),
    'pt_cach_gop': ('Σtử ÷ Σmẫu',
          'Σnumerator ÷ Σdenominator',
          'Σ분자 ÷ Σ분모'),
    'pt_moi_phan': (', mỗi phần ',
          ', each part ',
          ', 각 항목은 '),
    'pt_gop_hau': (' — bảng chỉ có cột %, không lấy trung bình cộng %',
          ' — the table has only a % column; do not take the average of %',
          ' — 표에 % 열만 있어 %의 단순 평균을 내지 않습니다'),
    'pt_gop_thieu_cot': ('dòng %(p0)s thiếu cột %(p1)s',
          'row %(p0)s is missing column(s) %(p1)s',
          '%(p0)s행에 %(p1)s 열이 없습니다'),
    'pt_gop_khong_doc': ('dòng %(p0)s cột %(p1)s không đọc được số (%(p2)s)',
          'row %(p0)s, column %(p1)s is not readable as a number (%(p2)s)',
          '%(p0)s행 %(p1)s 열의 값을 숫자로 읽을 수 없습니다 (%(p2)s)'),
    'pt_gop_am': ('dòng %(p0)s cột %(p1)s âm (%(p2)s)',
          'row %(p0)s, column %(p1)s is negative (%(p2)s)',
          '%(p0)s행 %(p1)s 열이 음수입니다 (%(p2)s)'),
    'pt_gop_mau_0': ('tổng mẫu ≤ 0 (%(p0)s)',
          'total denominator ≤ 0 (%(p0)s)',
          '분모 합계 ≤ 0 (%(p0)s)'),
    'pt_gop_tong_khong_hh': ('tổng không hữu hạn',
          'total is not finite',
          '합계가 유한하지 않습니다'),
    'pt_gop_tong_x_khong_hh': ('tổng %(p0)s không hữu hạn',
          'total %(p0)s is not finite',
          '%(p0)s 합계가 유한하지 않습니다'),
    'pt_gop_x_khong_hh': ('%(p0)s không hữu hạn',
          '%(p0)s is not finite',
          '%(p0)s이(가) 유한하지 않습니다'),
    'pt_gop_khong_dong': ('không có dòng',
          'no rows',
          '행이 없습니다'),
    'pt_gop_khong_cach': ('chỉ số không biết cách gộp',
          'the metric has no aggregation rule',
          '이 지표는 합산 방법을 알 수 없습니다'),
    'pt_gop_thieu_oee': ('sổ chỉ số thiếu thành phần OEE',
          'the metric registry is missing OEE parts',
          '지표 목록에 OEE 구성 요소가 없습니다'),
    # BAI 56 v5: ten phan cua tong trong "tổng X không hữu hạn" (chi_so._CONG_THUC: tu/mau/sl/loi/work/loss/ideal/oper)
    'pt_gop_phan_tu': ('tử', 'numerator', '분자'),
    'pt_gop_phan_mau': ('mẫu', 'denominator', '분모'),
    'pt_gop_phan_sl': ('sản lượng', 'output', '생산량'),
    'pt_gop_phan_loi': ('số lỗi', 'defects', '불량 수'),
    'pt_gop_phan_work': ('phút làm việc', 'working minutes', '근무 시간(분)'),
    'pt_gop_phan_loss': ('phút dừng', 'downtime minutes', '정지 시간(분)'),
    'pt_gop_phan_ideal': ('phút chuẩn', 'standard minutes', '표준 시간(분)'),
    'pt_gop_phan_oper': ('phút vận hành', 'operating minutes', '가동 시간(분)'),
    'pt_gop_khong_ro': ('không gộp được',
          'cannot be combined',
          '합산할 수 없습니다'),
    'pt_khong_gop': ('không gộp',
          'not combined',
          '합산하지 않음'),
    'pt_sp_khong_dict': ('spec không phải dict',
          'spec is not a dict',
          'spec이 dict가 아닙니다'),
    'pt_sp_loai': ('loại phép ngoài danh mục',
          'operation type is not supported',
          '지원하지 않는 계산 유형입니다'),
    'pt_sp_cot_kieu': ('tên cột sai kiểu',
          'column name has the wrong type',
          '열 이름의 형식이 잘못되었습니다'),
    'pt_sp_cot_khong_co': ('cột %(p0)s không có trong bảng',
          'column %(p0)s is not in the table',
          '표에 %(p0)s 열이 없습니다'),
    'pt_sp_dong_kieu': ('dòng sai kiểu hoặc quá nhiều',
          'row filter has the wrong type or too many rows',
          '행의 형식이 잘못되었거나 너무 많습니다'),
    'pt_sp_ten_dong_kieu': ('tên dòng sai kiểu',
          'row name has the wrong type',
          '행 이름의 형식이 잘못되었습니다'),
    'pt_sp_ten_dong_dai': ('tên dòng rỗng hoặc quá dài',
          'row name is empty or too long',
          '행 이름이 비어 있거나 너무 깁니다'),
    'pt_sp_muc_tieu': ('mục tiêu không hợp lệ',
          'target is not valid',
          '목표가 올바르지 않습니다'),
    'pt_loai_tong': ('tổng',
          'total',
          '합계'),
    'pt_loai_trung_binh': ('trung bình',
          'average',
          '평균'),
    'pt_loai_ty_trong': ('tỷ trọng',
          'share',
          '비중'),
    'pt_loai_tren_1000': ('trên 1000',
          'per 1000',
          '1000당'),
    'pt_loai_ppm': ('ppm',
          'ppm',
          'ppm'),
    'pt_loai_chenh_lech': ('chênh lệch',
          'difference',
          '차이'),
    'pt_loai_chenh_ky': ('thay đổi giữa các kỳ',
          'change between periods',
          '기간 간 변화'),
    'pt_loai_dem': ('đếm',
          'count',
          '개수'),
    'pt_loai_con_thieu_ke_hoach': ('còn thiếu kế hoạch',
          'remaining to plan',
          '계획 대비 부족분'),
    'pt_loai_can_moi_ngay': ('cần mỗi ngày',
          'needed per day',
          '일일 필요량'),
    'pt_loai_du_bao_cuoi_ca': ('dự báo cuối ca',
          'end-of-shift forecast',
          '교대 종료 예측'),
    "pt_cot_nay": ("cột này", "this column", "이 열"),
    'oee_them_line': (' … (+%(n)d line)',
          ' … (+%(n)d line)',  # en cung chu "line" nhu vi (cau cu dung chung ban vi cho en)
          ' … (+%(n)d 라인)'),
    'oee_them_nhom': (' … (+%(n)d nhóm)',
          ' … (+%(n)d groups)',
          ' … (+%(n)d개 그룹)'),
    'oee_sat': ('%(f)s: line %(l)s có OP vượt 100 %% — hiếm gặp ở line này, có thể do sự cố hệ thống khiến người dùng dồn quét kết quả vào một lúc. Số giữ nguyên.',
          '%(f)s: line %(l)s has OP above 100 %% — rare on this line, possibly a system incident that made users scan results all at once. Figures kept as is.',
          '%(f)s: 라인 %(l)s OP 100%% 초과 — 이 라인에서는 드문 경우로, 시스템 장애로 사용자가 실적을 한꺼번에 스캔했을 수 있습니다. 수치는 그대로 유지합니다.'),
    'oee_gop_sat': ('hiếm gặp ở line này, có thể do sự cố hệ thống khiến người dùng dồn quét kết quả vào một lúc',
          'rare on this line, possibly a system incident that made users scan results all at once',
          '이 라인에서는 드문 경우로, 시스템 장애로 사용자가 실적을 한꺼번에 스캔했을 수 있습니다'),
    'oee_khac': ('%(f)s: %(x)s vượt 100 %% — sản lượng có thể lệch giờ do in tem / quét kết quả trước hoặc sau giờ sản xuất thật. Số giữ nguyên.',
          '%(f)s: %(x)s above 100 %% — output may be time-shifted because labels are printed / results scanned before or after the actual production time. Figures kept as is.',
          '%(f)s: %(x)s 100%% 초과 — 라벨 출력 / 실적 스캔을 실제 생산 시간 전후에 하여 생산량 시간이 어긋났을 수 있습니다. 수치는 그대로 유지합니다.'),
    'oee_gop_khac': ('sản lượng có thể lệch giờ do in tem / quét kết quả trước hoặc sau giờ sản xuất thật',
          'output may be time-shifted because labels are printed / results scanned before or after the actual production time',
          '라벨 출력 / 실적 스캔을 실제 생산 시간 전후에 하여 생산량 시간이 어긋났을 수 있습니다'),
    'oee_khac_line': ('line %(l)s có OP',
          'line %(l)s has OP',
          '라인 %(l)s에 OP 초과 있음'),
    'oee_khac_dong': ('có dòng OP',
          'some rows have OP',
          'OP 초과 행 있음'),
    'oee_vo_ly_am': ('Số vô lý: %(x)s; số giữ nguyên, kiểm tra lịch làm việc / dữ liệu dừng, sản lượng.',
          'Implausible figure: %(x)s; figures kept as is, check the work calendar / stop and output data.',
          '비정상 수치: %(x)s; 수치는 그대로 유지하며 근무 일정 / 정지 데이터, 생산량을 확인하세요.'),
    'oee_vo_ly': ('Số vô lý: %(x)s; kiểm tra %(ck)s.',
          'Implausible figure: %(x)s; check %(ck)s.',
          '비정상 수치: %(x)s; %(ck)s을(를) 확인하세요.'),
    'oee_vo_ly_dau': ('Số vô lý: ',
          'Implausible figure: ',
          '비정상 수치: '),
    'oee_vo_ly_duoi': ('kiểm tra %(ck)s.',
          'check %(ck)s.',
          '%(ck)s을(를) 확인하세요.'),
    'oee_ck_lich': ('lịch làm việc',
          'the work calendar',
          '근무 일정'),
    'oee_ck_loss': ('dữ liệu dừng máy',
          'the stop-time data',
          '설비 정지 데이터'),
    'oee_ck_loi': ('dữ liệu lỗi',
          'the defect data',
          '불량 데이터'),
    'oee_va': (' và ',
          ' and ',
          ' 및 '),
    'oee_dung_may': ('dừng máy',
          'machine stops',
          '설비 정지'),
    'oee_dung_line': ('dừng line (sản xuất)',
          'line (production) stops',
          'line(생산) 정지'),
    'oee_dung_khong_hl': ('%(f)s: %(kind)s — Đã loại %(n)d đoạn dừng không hợp lệ (âm hoặc dài hơn 24 giờ, %(m)s phút).',
          '%(f)s: %(kind)s — Excluded %(n)d invalid stop segment(s) (negative or longer than 24 hours, %(m)s min).',
          '%(f)s: %(kind)s — 유효하지 않은 정지 구간 %(n)d건을 제외했습니다 (음수이거나 24시간 초과, %(m)s분).'),
    'oee_scan_ngoai_ky': ('%(f)s: Đã bỏ %(a)d/%(b)d lượt quét có ngày quét ngoài kỳ hỏi (MES có thể không lọc theo ngày quét).',
          '%(f)s: Dropped %(a)d/%(b)d scans dated outside the requested period (the MES may not be filtering by scan date).',
          '%(f)s: 조회 기간 밖의 스캔일을 가진 스캔 %(a)d/%(b)d건을 제외했습니다 (MES가 스캔일로 필터링하지 않을 수 있습니다).'),
    'oee_scan_qty_hong': ('%(f)s: %(n)d lượt quét có số lượng không đọc được, không tính.',
          '%(f)s: %(n)d scans have an unreadable quantity and were not counted.',
          '%(f)s: 수량을 읽을 수 없는 스캔 %(n)d건은 계산하지 않았습니다.'),
    # MUSE-C35 (gop-2610-fix): thieu N/M cua lich lam viec / ke hoach lenh — oee_service chi dem va dua ma + so
    'oee_lich_thieu_tg': ('%(f)s: %(n)d/%(m)d đoạn lịch làm việc không có thời lượng đọc được, không tính.',
          '%(f)s: %(n)d/%(m)d work calendar segments have no readable duration and were not counted.',
          '%(f)s: 근무 일정 구간 %(n)d/%(m)d건은 읽을 수 있는 근무 시간이 없어 계산하지 않았습니다.'),
    'oee_lenh_thieu_kh': ('%(f)s: %(n)d/%(m)d lệnh sản xuất thiếu số kế hoạch, không tính.',
          '%(f)s: %(n)d/%(m)d production orders lack a readable plan quantity and were not counted.',
          '%(f)s: 생산 오더 %(n)d/%(m)d건은 읽을 수 있는 계획 수량이 없어 계산하지 않았습니다.'),
    'oee_kho_dung': ('%(f)s: %(kind)s từ %(a)s đến %(b)s (ngày lịch, các tháng đã đóng). Nguồn: kho bản sao %(snap)s (%(code)s, MES production); không cộng dừng máy với dừng line. Đã loại %(bad)d đoạn dừng không hợp lệ (âm hoặc dài hơn 24 giờ, %(m)s phút) và %(cal)d đoạn lịch làm việc không hợp lệ.',
          '%(f)s: %(kind)s from %(a)s to %(b)s (calendar days, closed months). Source: data warehouse copy of %(snap)s (%(code)s, MES production); machine and line stops are never added together. Excluded %(bad)d invalid stop segment(s) (negative or longer than 24 hours, %(m)s min) and %(cal)d invalid work-calendar segment(s).',
          '%(f)s: %(kind)s %(a)s부터 %(b)s까지 (달력 기준 일, 마감된 월). 출처: %(snap)s 데이터 웨어하우스 사본(%(code)s, MES production); 설비 정지와 line 정지는 합산하지 않습니다. 유효하지 않은 정지 구간 %(bad)d건(음수이거나 24시간 초과, %(m)s분)과 유효하지 않은 근무 일정 구간 %(cal)d건을 제외했습니다.'),
    'oee_kho_oee': ('%(f)s: OEE từ %(a)s đến %(b)s (ngày lịch, các tháng đã đóng). Nguồn: kho bản sao %(snap)s (%(code)s, MES production). OP theo tact time của lệnh sản xuất (giây/sản phẩm) trong bản sao; lịch làm việc theo process cuối của line, dừng line chỉ tính dừng hợp lệ có tính năng suất — có thể lệch nhẹ với MES trực tiếp (MES sửa tact sau, lịch nhiều process). Kế hoạch (plan) không đọc từ kho.',
          "%(f)s: OEE from %(a)s to %(b)s (calendar days, closed months). Source: data warehouse copy of %(snap)s (%(code)s, MES production). OP uses the production order's tact time (seconds/unit) in the copy; work calendar of the line's last process, line stops only valid productive stops — may differ slightly from live MES (tact edited later, multi-process calendars). Plan quantity is not read from the warehouse.",
          '%(f)s: OEE %(a)s부터 %(b)s까지 (달력 기준 일, 마감된 월). 출처: %(snap)s 데이터 웨어하우스 사본(%(code)s, MES production). OP는 사본의 생산 오더 tact time(초/제품) 기준이며, 근무 일정은 line의 마지막 process 기준, line 정지는 유효한 생산성 정지만 반영합니다 — 실시간 MES와 약간 다를 수 있습니다 (tact가 나중에 수정되거나 process가 여러 개인 일정). 계획(plan) 수량은 웨어하우스에서 읽지 않습니다.'),
    'oee_kho_no_tact': ('%(f)s: %(n)s sp không có tact time (lệnh thiếu tact hoặc không nối được lệnh) — OP để trống ở nhóm có sản phẩm này, không đoán tact.',
          '%(f)s: %(n)s units have no tact time (order without tact or not linked to an order) — OP left blank for the groups containing them; tact is not guessed.',
          '%(f)s: tact time이 없는 제품 %(n)s개 (tact가 없는 오더이거나 오더와 연결되지 않음) — 해당 제품이 있는 그룹의 OP는 비워 두며 tact를 추정하지 않습니다.'),
    'oee_item_op': ('%(g)s OP %(v)s%%',
          '%(g)s OP %(v)s%%',
          '%(g)s OP %(v)s%%'),
    'oee_kho_op_vuot': ('%(f)s: %(x)s%(more)s — số giữ nguyên, bất thường theo số liệu (tact × sản lượng > thời gian vận hành); tact time MES tính bằng giây, không tự đổi đơn vị.',
          '%(f)s: %(x)s%(more)s — figure kept as is, abnormal per the data (tact × output > operating time); MES tact time is in seconds, units are not changed.',
          '%(f)s: %(x)s%(more)s — 수치는 그대로 유지하며, 데이터상 비정상입니다 (tact × 생산량 > 가동 시간); MES tact time은 초 단위이며 단위를 임의로 바꾸지 않습니다.'),
    'oee_gop_kho': ('bất thường theo số liệu: tact × sản lượng > thời gian vận hành; tact time MES tính bằng giây, không tự đổi đơn vị',
          'abnormal per the data: tact × output > operating time; MES tact time is in seconds, units are not changed',
          '데이터상 비정상: tact × 생산량 > 가동 시간; MES tact time은 초 단위이며 단위를 임의로 바꾸지 않습니다'),
    'oee_scan_cut': ('OP/OQ để trống vì dữ liệu lượt quét từ MES bị cắt.',
          'OP/OQ left blank because the MES scan data was cut off.',
          'MES 스캔 데이터가 잘려 OP/OQ를 비워 두었습니다.'),
    'oee_defect_cut': ('OQ để trống vì dữ liệu lỗi từ MES bị cắt.',
          'OQ left blank because the MES defect data was cut off.',
          'MES 불량 데이터가 잘려 OQ를 비워 두었습니다.'),
    'oee_no_scan': ('OP/OEE để trống: không đọc được sản lượng (có thể thiếu quyền PP01010101 hoặc chưa có lượt quét).',
          'OP/OEE left blank: could not read output (possibly missing permission PP01010101 or no scans yet).',
          'OP/OEE를 비워 두었습니다: 생산량을 읽을 수 없습니다 (PP01010101 권한이 없거나 아직 스캔이 없을 수 있습니다).'),
    'oee_by_shift': ('Sản lượng/kế hoạch/lỗi MES không tách theo ca: dòng theo ca chỉ có OA.',
          'MES output/plan/defects are not split by shift: shift rows only show OA.',
          'MES 생산량/계획/불량은 교대별로 나뉘지 않아 교대별 행에는 OA만 표시됩니다.'),
    # PR-SCOPE: a figure asked by shift that no adapter can split by shift.
    # Text lives in ontology.yaml khung.cau_chung (BAI 59 ratchet: no new Hangul literals here)
    'scope_ca_chua_loc': _cau_chung("scope_ca_chua_loc"),
    'scope_tram_chua_loc': _cau_chung("scope_tram_chua_loc"),
    'oee_op_trong_nhom': ('OP để trống ở %(n)d nhóm (%(g)s): có sản phẩm quét của lệnh không có tact time.',
          'OP left blank for %(n)d groups (%(g)s): some scanned units have no tact time.',
          'tact time이 없는 오더의 스캔 제품이 있어 %(n)d개 그룹(%(g)s)의 OP를 비워 두었습니다.'),
    'oee_nhom_loss': ('%(g)s %(m)s > 100%% — OA %(v)s%% > 100%% vì tổng phút dừng âm (%(x)s phút)',
          '%(g)s %(m)s > 100%% — OA %(v)s%% > 100%% because total stop minutes are negative (%(x)s min)',
          '%(g)s %(m)s > 100%% — 총 정지 시간이 음수여서 OA %(v)s%% > 100%% (%(x)s분)'),
    'oee_nhom_loi': ('%(g)s %(m)s > 100%% — OQ %(v)s%% > 100%% vì số lỗi âm (%(x)s)',
          '%(g)s %(m)s > 100%% — OQ %(v)s%% > 100%% because the defect count is negative (%(x)s)',
          '%(g)s %(m)s > 100%% — 불량 수가 음수여서 OQ %(v)s%% > 100%% (%(x)s)'),
    'oee_nhom_lich': ('%(g)s %(m)s > 100%% — lịch làm việc MES có %(nd)d ngày (%(w)s phút)%(lien)s lượt quét có ở %(ns)d ngày',
          '%(g)s %(m)s > 100%% — MES work calendar has %(nd)d day(s) (%(w)s min)%(lien)s scans on %(ns)d day(s)',
          '%(g)s %(m)s > 100%% — MES 근무 일정은 %(nd)d일(%(w)s분)%(lien)s 스캔은 %(ns)d일에 있습니다'),
    'oee_lien_nhung': (' nhưng',
          ' but',
          '이지만'),
    'oee_lien_phay': (',',
          ',',
          '이고'),
    'oee_am_dong': ('%(g)s %(chi)s %(v)s%% — %(ds)s',
          '%(g)s %(chi)s %(v)s%% — %(ds)s',
          '%(g)s %(chi)s %(v)s%% — %(ds)s'),
    'oee_am_phan': ('%(t)s âm (%(x)s)',
          'negative %(t)s (%(x)s)',
          '%(t)s 음수 (%(x)s)'),
    'oee_p_lich': ('phút lịch',
          'calendar minutes',
          '근무 일정 분'),
    'oee_p_dung': ('tổng phút dừng',
          'total stop minutes',
          '총 정지 분'),
    'oee_p_sl': ('sản lượng',
          'output',
          '생산량'),
    'oee_p_loi': ('số lỗi',
          'defect count',
          '불량 수'),
    'hs_loc_model': ("Loc model_code: %(a)d dong goc MES (sum rows) loi linh kien (level='part') khong ghi model bi loai (ky %(b)d dong / qty %(c)g, nen %(d)d dong / qty %(e)g) — khong vao tu so cua nghi pham part_material.",
          "Filter model_code: %(a)d raw MES rows (sum rows) of component defects (level='part') with no model recorded were excluded (period %(b)d rows / qty %(c)g, so %(d)d rows / qty %(e)g) — they are not part of the numerator of the part_material suspects.",
          "model_code 필터: model이 기록되지 않은 부품 불량(level='part') MES 원본 %(a)d행(sum rows)을 제외했습니다 (기간 %(b)d행 / qty %(c)g, 따라서 %(d)d행 / qty %(e)g) — part_material 의심 항목의 분자에는 포함되지 않습니다."),
    'hs_model_khong_nut': ('Model %(m)s khong co nut dang dung trong do thi (chi ban DELETED hoac khong co) -> bang chung chi theo line.',
          'Model %(m)s has no active node in the graph (only DELETED versions or none) -> the evidence is by line only.',
          '모델 %(m)s은(는) 그래프에 사용 중인 노드가 없습니다 (DELETED 버전만 있거나 없음) -> 근거는 line 기준으로만 제공됩니다.'),
    'hs_walk_cat': ('Walk bi cat o %(n)d nut (giu nut %(loai)s truoc, roi loai khac, roi theo ma nut): nghi pham toi_tu_nut_dau=False co the do cat.',
          'Walk was truncated at %(n)d nodes (kept nodes %(loai)s first, then other types, then by node code): suspects with toi_tu_nut_dau=False may be due to the truncation.',
          'Walk가 %(n)d개 노드에서 잘렸습니다 (%(loai)s 노드를 먼저, 그다음 다른 유형, 그다음 노드 코드 순으로 유지): toi_tu_nut_dau=False인 의심 항목은 잘림 때문일 수 있습니다.'),
    'tg_cau_dai': ('Câu dài, Sun chỉ đọc %(n)d ký tự đầu để tìm tên gọi — tên gọi ở phần sau không được dùng để lọc.',
          'Long question: Sun only reads the first %(n)d characters for entity names — names after that are not used as filters.',
          '긴 질문입니다. Sun은 처음 %(n)d자만 읽고 이름을 찾으므로, 그 뒤에 나오는 이름은 필터로 사용되지 않습니다.'),
    'dup_dang_xu_ly': ('Sun đang xử lý câu này, vui lòng chờ một chút rồi hỏi lại.',
          'Sun is still working on this question, please wait a moment and ask again.',
          'Sun이 이 질문을 처리 중입니다. 잠시 기다린 후 다시 질문해 주세요.'),
    'ds_khung_dao': ('Giờ kết thúc phải sau giờ bắt đầu trong cùng một ngày. Bạn cho lại khung giờ nhé.',
          'The end time must be after the start time within the same day. Please give the window again.',
          '종료 시각은 같은 날 시작 시각보다 늦어야 합니다. 시간대를 다시 알려 주세요.'),
    'ds_khung_qua_nua_dem': ('Khung *%(k)s* vắt qua nửa đêm; mình chỉ đếm trong một ngày. Bạn tách thành hai khung, ví dụ *%(a)s–23:59* và *00:00–%(b)s*, kèm ngày nhé.',
          'The window *%(k)s* crosses midnight; I can only count within one day. Please split it, e.g. *%(a)s–23:59* and *00:00–%(b)s*, with the day.',
          '*%(k)s* 시간대는 자정을 넘습니다. 하루 안에서만 집계할 수 있으니 *%(a)s–23:59*, *00:00–%(b)s*처럼 날짜와 함께 나눠 주세요.'),
    'ds_khung_tuong_lai': ('Khung *%(k)s* ở ngày chưa tới nên chưa có số. Bạn muốn đếm ngày nào đã qua? Ví dụ *hôm qua* hoặc *15/10*.',
          'The window *%(k)s* is on a day that has not come yet, so there is no data. Which past day should I count? E.g. *yesterday* or *15/10*.',
          '*%(k)s* 시간대는 아직 오지 않은 날입니다. 지난 날짜 중 어느 날로 집계할까요? 예: *어제* 또는 *15/10*.'),
    'ds_hoi_ngay': ('Khung *%(k)s* hôm nay chưa tới nên chưa có số. Bạn muốn đếm ngày nào? Ví dụ *hôm qua* hoặc *15/10*.',
          'The window *%(k)s* has not happened yet today, so there is no data. Which day should I count? E.g. *yesterday* or *15/10*.',
          '오늘 *%(k)s* 시간대는 아직 오지 않았습니다. 어느 날짜로 집계할까요? 예: *어제* 또는 *15/10*.'),
    'ds_thieu_khung': ('Cho mình khung giờ cần đếm, ví dụ *từ 19h04 đến 20h04* (trong cùng một ngày).',
          'Please give the time window to count, e.g. *from 19:04 to 20:04* (within one day).',
          '집계할 시간대를 알려 주세요. 예: *19:04부터 20:04까지* (같은 날 안).'),
    'ds_ngay_hong': ('Mình không đọc được ngày *%(x)s*. Bạn cho lại ngày dạng 2026-10-19 hoặc nói "hôm nay" / "hôm qua" nhé.',
          'I could not read the date *%(x)s*. Please give it like 2026-10-19, or say "today" / "yesterday".',
          '날짜 *%(x)s*를 읽을 수 없습니다. 2026-10-19 형식이나 "오늘"/"어제"로 알려 주세요.'),
    'ds_khung_nhieu_ngay': ('Mình chỉ đếm trong một ngày. Bạn chọn một ngày và khung giờ nhé.',
          'I can only count within a single day. Please pick one day and a time window.',
          '하루 안에서만 집계할 수 있습니다. 날짜 하나와 시간대를 알려 주세요.'),
    'ds_khung_hong': ('Mình không đọc được mốc thời gian *%(x)s*. Bạn cho lại khung giờ, ví dụ *từ 19h04 đến 20h04* nhé.',
          'I could not read the time *%(x)s*. Please give the window again, e.g. *from 19:04 to 20:04*.',
          '시각 *%(x)s*를 읽을 수 없습니다. 시간대를 다시 알려 주세요. 예: *19:04부터 20:04까지*.'),
    'ds_ghi_ngay_lich': (' Hôm nay tính theo ngày lịch %(d)s (00:00–05:59 không lùi về hôm trước).',
          ' Today means calendar day %(d)s (00:00–05:59 is not counted as the previous day).',
          ' 오늘은 달력 날짜 %(d)s 기준입니다(00:00–05:59도 전날로 보지 않음).'),
    'ds_khung_lich': ('Khung đã dùng: từ %(tu)s (đầu ca đầu tiên hôm nay%(ca)s theo lịch MES) đến %(den)s.',
          "Window used: from %(tu)s (start of today's first shift%(ca)s per the MES work calendar) to %(den)s.",
          '사용한 시간대: %(tu)s(MES 근무 달력 기준 오늘 첫 교대%(ca)s 시작)부터 %(den)s까지.'),
    'ds_khung_loi_lich': ('Khung đã dùng: từ %(tu)s (mặc định, không lấy được lịch MES hôm nay) đến %(den)s.',
          "Window used: from %(tu)s (default; today's MES work calendar could not be read) to %(den)s.",
          '사용한 시간대: %(tu)s(기본값, 오늘 MES 근무 달력을 읽지 못함)부터 %(den)s까지.'),
    'ds_khung_mac_dinh': ('Khung đã dùng: từ %(tu)s (mặc định, không có lịch MES hôm nay) đến %(den)s.',
          'Window used: from %(tu)s (default; no MES work calendar for today) to %(den)s.',
          '사용한 시간대: %(tu)s(기본값, 오늘 MES 근무 달력 없음)부터 %(den)s까지.'),
    'ds_khung_factory_config': ('Khung đã dùng: từ %(tu)s (đầu ca 1 — K1, không có lịch ca nên dùng giờ bắt đầu ngày từ cấu hình nhà máy) đến %(den)s.',
          'Window used: from %(tu)s (start of shift 1 — K1; no work calendar, so the day-start hour comes from the factory configuration) to %(den)s.',
          '사용한 시간대: %(tu)s(1교대 — K1 시작, 근무 달력이 없어 공장 설정의 하루 시작 시각 사용)부터 %(den)s까지.'),
    'ds_khung_theo_line': ('Giờ đầu ca theo từng line: %(chi_tiet)s.',
          'Shift start by line: %(chi_tiet)s.',
          '라인별 교대 시작: %(chi_tiet)s.'),
    'ds_line_unknown': ('Không rõ line',
          'Unknown line',
          '\uC54C \uC218 \uC5C6\uB294 \uB77C\uC778'),
    'ds_line_row': ('\u2022 %(line)s: %(so)s serial',
          '\u2022 %(line)s: %(so)s serials',
          '\u2022 %(line)s: %(so)s\uAC1C \uC2DC\uB9AC\uC5BC'),
    # E935 V2: shift-split sentences for dem_serial; text lives in
    # ontology.yaml khung.cau_chung (BAI 59 ratchet: no new Hangul here).
    'ds_outside_shift_label': _cau_chung("ds_outside_shift_label"),
    'ds_shift_split_no_calendar': _cau_chung("ds_shift_split_no_calendar"),
    'ds_shift_rows_overlap': _cau_chung("ds_shift_rows_overlap"),
    # GS E993B (2): ask-back when dem_serial cannot split by the asked
    # dimension; the dimension name comes from the ticket, never hard-coded.
    'ds_chua_chia_theo': _cau_chung("ds_chua_chia_theo"),
    # E937 V2: station total + overlap note for dem_serial.
    'ds_tl_station': _cau_chung("ds_tl_station"),
    'ds_station_overlap': _cau_chung("ds_station_overlap"),
    'oee_tram_thieu_may': _cau_chung("oee_tram_thieu_may"),
    'pi_window': ('Từ %(tu)s đến %(den)s: %(tong)s sản phẩm.',
          'From %(tu)s to %(den)s: %(tong)s products.',
          '%(tu)s부터 %(den)s까지 %(tong)s개 제품입니다.'),
    'pi_window_calendar': ('Từ đầu ca %(tu)s (theo lịch ca MES%(ca)s) đến %(den)s: %(tong)s sản phẩm.',
          'From the start of shift %(tu)s (per the MES work calendar%(ca)s) to %(den)s: %(tong)s products.',
          ''),
    'pi_window_calendar_error': ('Từ đầu ca %(tu)s (mặc định — không đọc được lịch ca) đến %(den)s: %(tong)s sản phẩm.',
          'From the start of shift %(tu)s (default — the work calendar could not be read) to %(den)s: %(tong)s products.',
          ''),
    'pi_window_no_calendar': ('Từ đầu ca %(tu)s (ca 1 — SHIFT 1, không có lịch ca, giờ bắt đầu ngày từ cấu hình nhà máy) đến %(den)s: %(tong)s sản phẩm.',
          'From the start of shift %(tu)s (shift 1 — SHIFT 1; no work calendar, day-start hour from the factory configuration) to %(den)s: %(tong)s products.',
          ''),
    'pi_window_no_calendar_default': ('Từ đầu ca %(tu)s (ca 1 — SHIFT 1, không có lịch ca, dùng giờ bắt đầu ngày mặc định) đến %(den)s: %(tong)s sản phẩm.',
          'From the start of shift %(tu)s (shift 1 — SHIFT 1; no work calendar, using the default day-start hour) to %(den)s: %(tong)s products.',
          ''),
    'pi_line_starts': ('Giờ đầu ca theo từng line: %(chi_tiet)s.',
          'Shift start by line: %(chi_tiet)s.',
          ''),
    'pi_window_running': ('Số lấy lúc %(lay)s, ca còn đang chạy.',
          'Figures taken at %(lay)s; the shift is still running.',
          '%(lay)s에 집계한 수치이며, 교대는 아직 진행 중입니다.'),
    'pi_window_truncated': ('Dữ liệu bị cắt nên số có thể chưa đủ.',
          'The data was truncated, so the figure may be incomplete.',
          '데이터가 잘려서 수치가 부족할 수 있습니다.'),
    # KHOAN-NGUON-LECH: source of the production numbers, following the ACTUAL run path (never the question wording).
    'production_source_final_scan': ('Số liệu đếm lượt quét final.',
          'Figures count final scans.',
          '수치는 최종 스캔 집계입니다.'),
    'production_source_order': ('Số liệu thực tế theo lệnh sản xuất.',
          'Figures are actuals per production order.',
          '수치는 생산 지시 기준 실적입니다.'),
    'production_source_name_final_scan': ('đếm lượt quét final',
          'final-scan counting',
          '최종 스캔 집계'),
    'production_source_name_order': ('thực tế theo lệnh sản xuất',
          'actuals per production order',
          '생산 지시 기준 실적'),
    'production_source_diff': ('Số lượt trước (%(prev_source)s: %(prev)s) khác số lượt này (%(this_source)s: %(this)s) vì hai nguồn '
          'đếm khác nhau: đếm lượt quét final tính mỗi lần in/quét tem, còn thực tế theo lệnh sản xuất chỉ tính '
          'khi lệnh được báo cáo/ghi nhận nên có thể trễ hoặc bằng 0.',
          'The previous turn (%(prev_source)s: %(prev)s) differs from this turn (%(this_source)s: %(this)s) because '
          'the two sources count differently: final-scan counting counts each label print/scan, while actuals per '
          'production order only count when an order is reported/recorded, so they can lag or be 0.',
          '이전 차례(%(prev_source)s: %(prev)s)와 이번 차례(%(this_source)s: %(this)s)의 수치가 다릅니다. 두 출처의 집계 방식이 '
          '다르기 때문입니다. 최종 스캔 집계는 라벨을 인쇄/스캔할 때마다 세고, 생산 지시 기준 실적은 지시가 보고/기록될 때만 '
          '세므로 늦어지거나 0이 될 수 있습니다.'),

    'ds_pi_chi_line_model': ('Trong ngày chỉ tách theo line hoặc model, bạn muốn tách theo line hay model?',
          'Within a day I can only split by line or model — line or model?',
          '하루 내에서는 라인 또는 모델로만 나눌 수 있습니다. 라인으로 나눌까요, 모델로 나눌까요?'),
    'ds_nguon_lich': ('đầu ca đầu tiên theo lịch MES',
          'start of the first shift per the MES calendar',
          'MES 근무 달력의 첫 교대 시작'),
    'ds_nguon_mac_dinh': ('mốc mặc định',
          'default start',
          '기본 시작 시각'),
    'ds_chua_vao_ca': ('Bây giờ mới %(den)s, chưa vào ca hôm nay (%(nguon)s là %(tu)s) nên chưa có số serial để đếm.',
          "It is only %(den)s; today's shift has not started yet (%(nguon)s is %(tu)s), so there are no serials to count.",
          '지금은 %(den)s로 아직 오늘 교대가 시작되지 않았습니다(%(nguon)s: %(tu)s). 집계할 시리얼이 없습니다.'),
    'ds_dm_rong': ('Mình chưa đọc được danh mục máy của nhà máy này nên chưa xác định được máy. Bạn thử lại sau nhé.',
          "I could not read this factory's machine list, so I cannot identify the machine. Please retry later.",
          '이 공장의 설비 목록을 읽지 못해 설비를 특정할 수 없습니다. 잠시 후 다시 시도해 주세요.'),
    'ds_hoi_may': ('Bạn muốn đếm serial cho máy nào? Bạn cho mình tên máy nhé.',
          'Which machine do you want to count serials for? Please give me the machine name.',
          '어느 설비의 시리얼을 집계할까요? 설비 이름을 알려 주세요.'),
    'ds_nhieu_may': ('Có nhiều máy khớp, bạn chọn một máy:\n%(ten)s',
          'Several machines match, please pick one:\n%(ten)s',
          '일치하는 설비가 여러 대입니다. 하나를 선택해 주세요:\n%(ten)s'),
    'ds_multiple_stations': ('Có nhiều trạm khớp, bạn chọn một trạm:\n%(ten)s',
          'Several stations match, please pick one:\n%(ten)s',
          '일치하는 스테이션이 여러 개입니다. 하나를 선택해 주세요:\n%(ten)s'),
    'ds_tram_khong_thay': ('Mình không thấy trạm/máy "%(cum)s" ở %(nha_may)s. Các trạm có thật để bạn chọn:\n%(ten)s',
          'I cannot find a station or machine "%(cum)s" in %(nha_may)s. Here are the real stations to pick from:\n%(ten)s',
          '"%(cum)s"라는 스테이션/설비를 %(nha_may)s에서 찾지 못했습니다. 선택할 수 있는 실제 스테이션은 다음과 같습니다:\n%(ten)s'),
    'ds_tram_con_lai': ('Còn %(n)d trạm khác.',
          'There are %(n)d more stations.',
          '스테이션이 %(n)d개 더 있습니다.'),
    'ds_khong_thay_may': ('Mình không thấy máy bạn nhắc trong nhà máy này.%(goi_y)s',
          'I cannot find the machine you mentioned in this factory.%(goi_y)s',
          '이 공장에서 언급하신 설비를 찾지 못했습니다.%(goi_y)s'),
    'ds_goi_y_nha_may': (' Máy tên này có ở: %(ds)s.',
          ' A machine with this name exists in: %(ds)s.',
          ' 같은 이름의 설비가 있는 곳: %(ds)s.'),
    'ds_khong_process': ('Máy **%(ma)s** chưa nối được với công đoạn trong dữ liệu nên mình chưa đếm được serial.',
          'Machine **%(ma)s** is not linked to a process in the data, so I cannot count serials.',
          '설비 **%(ma)s**가 데이터에서 공정과 연결되지 않아 시리얼을 집계할 수 없습니다.'),
    'ds_thieu_nha_may': ('Bạn muốn xem nhà máy nào?',
          'Which factory?',
          '어느 공장인가요?'),
    'ds_tuong_lai': ('Khung giờ %(tu)s–%(den)s ngày %(ngay_vi)s chưa tới nên chưa có dữ liệu.',
          'The window %(tu)s-%(den)s on %(ngay_iso)s has not started yet, so there is no data.',
          '%(ngay_iso)s %(tu)s~%(den)s 시간대는 아직 시작되지 않아 데이터가 없습니다.'),
    'ds_loi_mes': ('Không lấy được dữ liệu từ MES nên mình chưa đếm được serial, không đưa số.',
          'I could not get data from MES, so no serial count is given.',
          'MES에서 데이터를 가져오지 못해 시리얼 수를 제공하지 않습니다.'),
    'ds_khong_quyen': ('Tài khoản hiện tại chưa có quyền xem kết quả sản xuất (MES từ chối) nên mình không đếm được serial, không đưa số.',
          'Your account has no permission to view production results (MES refused), so no serial count is given.',
          '현재 계정에는 생산 실적 조회 권한이 없어(MES 거부) 시리얼 수를 제공하지 않습니다.'),
    'ds_nguon': ('Nguồn: theo kết quả sản xuất ghi nhận (có thể lệch số máy đếm).',
          "Source: per recorded production results (may differ from the machine's own count).",
          '출처: 기록된 생산 실적 기준 (설비 자체 집계와 다를 수 있음).'),
    'ds_ap_it': ('Ít nhất',
          'At least',
          '최소 '),
    'ds_ap_co': ('Có',
          'There are',
          '총 '),
    'ds_tl_dau': ('%(ap)s **%(n)d** serial lên hệ thống trên máy **%(may)s**, từ %(tu)s đến %(den)s ngày %(ngay)s (không tính đúng %(den)s).',
          '%(ap)s **%(n)d** serials registered on machine **%(may)s**, %(tu)s to %(den)s on %(ngay)s (excluding exactly %(den)s).',
          '설비 **%(may)s**에서 %(ngay)s일 %(tu)s~%(den)s(%(den)s 제외) 동안 시스템에 올라간 시리얼: %(ap)s**%(n)d**개.'),
    # GS E994: multi-day first sentence: production-day range instead of
    # the single-day window wording; hours come from the result itself.
    'ds_tl_dau_nhieu_ngay': ('%(ap)s **%(n)d** serial lên hệ thống trên máy **%(may)s**, ngày SX %(ngay)s (mỗi ngày từ %(tu)s đến %(den)s hôm sau).',
          '%(ap)s **%(n)d** serials registered on machine **%(may)s**, production days %(ngay)s (each day from %(tu)s to %(den)s the next day).',
          '설비 **%(may)s**에서 생산일 %(ngay)s (매일 %(tu)s부터 다음 날 %(den)s까지) 시스템에 올라간 시리얼: %(ap)s**%(n)d**개.'),
    'ds_tl_rong': ('MES không trả dòng nào cho khung giờ này (không có dòng dữ liệu), nên số 0 này có thể là chưa có dữ liệu chứ chưa chắc máy không chạy.',
          'MES returned no rows at all (no data) for this window, so this 0 may mean missing data rather than an idle machine.',
          'MES가 이 시간대에 대해 행을 하나도 돌려주지 않았습니다(데이터 없음). 이 0은 설비가 멈췄다는 뜻이 아닐 수 있습니다.'),
    'ds_cach_dem': ('Cách đếm: %(b)s',
          'Counting: %(b)s',
          '집계 방식: %(b)s'),
    'ds_dem_nhan': ('số nhãn serial khác nhau%(t)s',
          'distinct serial labels%(t)s',
          '서로 다른 시리얼 라벨 수%(t)s'),
    'ds_dem_nhan_trung': (' (%(n)d lượt quét trùng nhãn chỉ tính một lần)',
          ' (%(n)d repeated scans of the same label counted once)',
          ' (같은 라벨의 중복 스캔 %(n)d건은 1회로 계산)'),
    'ds_dem_luot': ('số lượt quét mỗi lượt một sản phẩm (MES không trả nhãn serial riêng nên chưa loại được lượt trùng)',
          'scans, one product each (MES returns no separate serial label, so repeats cannot be removed)',
          '스캔 1회당 제품 1개 (MES가 별도 시리얼 라벨을 주지 않아 중복 제거 불가)'),
    'ds_khong_nhan': ('Có %(n)d lượt quét không kèm nhãn, tính mỗi lượt một serial.',
          '%(n)d scans came without a label; each counted as one serial.',
          '라벨 없는 스캔 %(n)d건은 각각 1개로 계산했습니다.'),
    'ds_manual': ('Ngoài ra có %(d)d dòng nhập tay (MANUAL) tổng %(q)s sản phẩm, KHÔNG cộng vào số serial.',
          'Also %(d)d manual (MANUAL) rows totalling %(q)s units, NOT added to the serial count.',
          '수기 입력(MANUAL) %(d)d행, 합계 %(q)s개는 시리얼 수에 포함하지 않았습니다.'),
    'ds_cat': ('⚠️ Dữ liệu MES bị cắt trang nên số thật có thể lớn hơn.',
          '⚠️ MES data was truncated, so the true number may be higher.',
          '⚠️ MES 데이터가 잘려 실제 수는 더 클 수 있습니다.'),
    'ds_nhieu_may_cd': ('Công đoạn của máy này có %(n)d máy; số trên là của cả công đoạn, MES không tách theo từng máy.',
          "This machine's process has %(n)d machines; the number covers the whole process (MES does not split by machine).",
          '이 설비의 공정에는 설비가 %(n)d대 있으며, 위 수는 공정 전체 기준입니다.'),
    'ds_chua_het': ('Khung giờ chưa kết thúc, số có thể tăng thêm.',
          'The window has not ended yet; the number may still grow.',
          '시간대가 아직 끝나지 않아 수가 늘어날 수 있습니다.'),
    'ds_bo_dong': ('Bỏ qua %(n)d dòng thiếu giờ / số lượng hợp lệ.',
          'Skipped %(n)d rows without a valid time / quantity.',
          '시간/수량이 올바르지 않은 %(n)d행은 제외했습니다.'),
    'ds_lay_luc': ('Lấy từ MES lúc %(t)s (bộ nhớ đệm tối đa vài phút).',
          'Fetched from MES at %(t)s (cached for a few minutes at most).',
          'MES에서 %(t)s에 조회했습니다 (캐시는 최대 몇 분).'),
    'df_off': ('Kho dữ liệu của Sun đang tắt nên mình chưa đọc được ngày bản sao và phạm vi dữ liệu trong kho — không đoán.',
          "Sun's data warehouse is switched off, so I could not read the snapshot date or the data range — not guessing.",
          'Sun 데이터 창고가 꺼져 있어 사본 날짜와 데이터 범위를 읽지 못했습니다 — 추측하지 않습니다.'),
    'df_err': ('Chưa đọc được kho dữ liệu lúc này nên mình không nêu ngày bản sao và phạm vi — không đoán.',
          'I could not read the data warehouse right now, so I am not stating a snapshot date or range — not guessing.',
          '지금 데이터 창고를 읽지 못해 사본 날짜와 범위를 말씀드리지 않습니다 — 추측하지 않습니다.'),
    'df_snap': ('Bản sao MES trong kho chụp ngày %(d)s.',
          'The MES copy in the warehouse was taken on %(d)s.',
          '창고의 MES 사본 생성일: %(d)s.'),
    'df_nosnap': ('Chưa đọc được ngày bản sao của kho.',
          'Could not read the warehouse snapshot date.',
          '창고 사본 날짜를 읽지 못했습니다.'),
    'df_span': ('Dữ liệu sản lượng trong kho: từ %(a)s đến %(b)s.',
          'Output data in the warehouse: from %(a)s to %(b)s.',
          '창고의 생산 실적 데이터: %(a)s ~ %(b)s.'),
    'df_nospan': ('Kho chưa có dòng sản lượng nào của nhà máy này.',
          'The warehouse has no output rows for this factory yet.',
          '창고에 이 공장의 생산 실적 데이터가 아직 없습니다.'),
    'df_open': ('Từ tháng %(m)s (tháng còn mở) Sun hỏi thẳng MES mỗi câu — số tính đến %(h)s giờ VN lúc hỏi.',
          'From %(m)s (the month still open) Sun queries MES directly for every question — figures as of %(h)s Vietnam time when asked.',
          '%(m)s(아직 마감되지 않은 달)부터는 Sun이 질문마다 MES에 직접 조회합니다 — 수치는 질문 시점 %(h)s(베트남 시간) 기준입니다.'),
    'df_open_all': ('Mọi câu hỏi số liệu Sun đang hỏi thẳng MES — số tính đến %(h)s giờ VN lúc hỏi.',
          'Sun queries MES directly for every data question — figures as of %(h)s Vietnam time when asked.',
          '모든 수치 질문은 Sun이 MES에 직접 조회합니다 — 수치는 질문 시점 %(h)s(베트남 시간) 기준입니다.'),
    'sp_nc_chua_duyet': ('Tháng %(m)s có %(n)s dòng nhu cầu nhưng **chưa dòng nào được duyệt** (đang ở trạng thái nháp), nên chưa cân đối vật tư được. Duyệt bản nhu cầu rồi hỏi lại giúp mình, hoặc hỏi theo kế hoạch giao hàng ("đủ hàng để giao cho khách tháng này không") vì bảng giao hàng không cần duyệt.',
          'Month %(m)s has %(n)s demand rows but **none of them is approved yet** (still drafts), so materials cannot be balanced. Approve the demand plan and ask again, or ask by the shipping plan ("is there enough to ship to customers this month") since the shipping table needs no approval.',
          '%(m)s에 수요 행이 %(n)s개 있지만 **아직 승인된 행이 없어** (초안 상태) 자재 수급을 맞출 수 없습니다. 수요 계획을 승인한 후 다시 질문하시거나, 승인이 필요 없는 납품 계획 기준으로 질문해 주세요 ("이번 달 고객 납품에 충분한가요").'),
    'sp_nc_trong': ('Chưa có nhu cầu nào cho tháng %(m)s tại nhà máy này, nên chưa có gì để cân đối.',
          'There is no demand for %(m)s at this factory yet, so there is nothing to balance.',
          '이 공장에는 %(m)s 수요가 아직 없어 수급을 맞출 대상이 없습니다.'),
    'df_golive': ('DJVN dùng MES thật từ tháng %(m)s — số trước tháng này không tính.',
          'DJVN has used MES for real since %(m)s — earlier figures are not counted.',
          'DJVN은 %(m)s부터 MES를 실제로 사용 — 그 이전 수치는 집계하지 않습니다.'),
    'df_unknown': ('Mình không rõ "nhà máy %(x)s" là nhà máy nào nên nêu cả TMS và DJVN:',
          'I do not know which factory "%(x)s" is, so here are both TMS and DJVN:',
          '"%(x)s 공장"이 어느 공장인지 몰라 TMS와 DJVN을 모두 안내합니다:'),
    'df_co_dinh': ('Mình là Sun, trợ lý dữ liệu MES. Mình chỉ nêu ngày và con số khi đọc được từ dữ liệu — bạn hỏi kèm nhà máy (TMS/DJVN), loại số liệu và mốc thời gian giúp mình nhé. Muốn biết dữ liệu cập nhật đến đâu, bạn hỏi "số liệu đến ngày nào?".',
          'I am Sun, the MES data assistant. I only state dates and figures read from the data — please ask with the factory (TMS/DJVN), the kind of data and the period. To see how fresh the data is, ask "data up to when?".',
          '저는 MES 데이터 도우미 Sun입니다. 날짜와 수치는 데이터에서 읽은 것만 말씀드립니다 — 공장(TMS/DJVN), 데이터 종류, 기간을 함께 물어봐 주세요. 데이터가 언제까지 반영됐는지는 "데이터 언제까지?"라고 물어보세요.'),
    # B04g: check_api._defect_note warning for rows with an unusual column value.
    "defect_note_unusual_column_value": (
        "CANH BAO: %(la)s dong co %(cot)s la (khong phai MANUAL/AUTO sau khi chuan hoa, ke ca NULL) \u2014 da nam trong so 'bo' o tren, can kiem tra dinh nghia",
        "WARNING: %(la)s rows have an unusual %(cot)s (not MANUAL/AUTO after normalization, including NULL) \u2014 already counted in the 'bo' (discarded) figure above, check the definition",
        "\uacbd\uace0: %(la)s\uac1c \ud589\uc758 %(cot)s \uac12\uc774 \ube44\uc815\uc0c1\uc785\ub2c8\ub2e4 (\uc815\uaddc\ud654 \ud6c4 MANUAL/AUTO\uac00 \uc544\ub2c8\uba70 NULL \ud3ec\ud568) \u2014 \uc704 'bo'(\uc81c\uc678) \uc218\uce58\uc5d0 \uc774\ubbf8 \ud3ec\ud568\ub418\uc5b4 \uc788\uc73c\ub2c8 \uc815\uc758\ub97c \ud655\uc778\ud558\uc138\uc694"),

    # MUSE-44V2 (4.4 round 2, G3): scan_count two-source answer + clarify texts (sc_*).
    'sc_head': ('Lượt quét tại %(code)s từ %(t0)s đến %(t1)s (ngày sản xuất tính từ %(axis)02d:00 đến %(axis)02d:00 hôm sau):',
          'Scan count at %(code)s from %(t0)s to %(t1)s (production day runs %(axis)02d:00 to %(axis)02d:00 next day):',
          '%(code)s 스캔 횟수, %(t0)s부터 %(t1)s까지 (생산일은 %(axis)02d:00부터 다음 날 %(axis)02d:00까지입니다):'),
    'sc_s1': ('- Nguồn (i) kết quả sản xuất: %(n)d serial khác nhau.',
          '- Source (i) production result: %(n)d distinct serials.',
          '- 출처 (i) 생산 결과: 서로 다른 시리얼 %(n)d개.'),
    'sc_s1_none': ('- Nguồn (i) kết quả sản xuất: không có số (nguồn này hiện không trả lời được cho kỳ này).',
          '- Source (i) production result: no figure (this source cannot answer for this period).',
          '- 출처 (i) 생산 결과: 수치 없음 (이 기간에는 이 출처가 응답할 수 없습니다).'),
    'sc_s2': ('- Nguồn (ii) dữ liệu thô từ máy: %(n)d serial khác nhau.',
          '- Source (ii) equipment raw data: %(n)d distinct serials.',
          '- 출처 (ii) 장비 원시 데이터: 서로 다른 시리얼 %(n)d개.'),
    'sc_s2_no_machine': ('- Nguồn (ii) dữ liệu thô từ máy: nút này không có máy nên chỉ có nguồn (i).',
          '- Source (ii) equipment raw data: this node has no machine, so only source (i) applies.',
          '- 출처 (ii) 장비 원시 데이터: 이 노드에는 장비가 없어 출처 (i)만 있습니다.'),
    'sc_s2_none': ('- Nguồn (ii) dữ liệu thô từ máy: không có số (nguồn này hiện không trả lời được cho kỳ này).',
          '- Source (ii) equipment raw data: no figure (this source cannot answer for this period).',
          '- 출처 (ii) 장비 원시 데이터: 수치 없음 (이 기간에는 이 출처가 응답할 수 없습니다).'),
    'sc_gap': ('- Mức lệch: nguồn (ii) %(sign)s%(gap)d serial so với nguồn (i)%(pct)s.',
          '- Gap: source (ii) is %(sign)s%(gap)d serials versus source (i)%(pct)s.',
          '- 차이: 출처 (ii)가 출처 (i)보다 %(sign)s%(gap)d개%(pct)s.'),
    'sc_gap_pct': (' (%(pct)s%% so với nguồn (i))',
          ' (%(pct)s%% versus source (i))',
          ' (출처 (i) 대비 %(pct)s%%)'),
    # E794: MANUAL rows of source (i) are printed on their own line, never
    # added to the serial count; a machine-less node with no scans at all
    # says so instead of printing a zero (i) line.
    'sc_manual': ('- Nhập tay (MANUAL): %(d)d dòng, tổng %(q)s sản phẩm, KHÔNG cộng vào nguồn (i).',
          '- Manual entries (MANUAL): %(d)d rows totalling %(q)s units, NOT added to source (i).',
          '- \uc218\uae30 \uc785\ub825(MANUAL): %(d)d\ud589, \ud569\uacc4 %(q)s\uac1c, \ucd9c\ucc98 (i)\uc5d0 \ud3ec\ud568\ud558\uc9c0 \uc54a\uc558\uc2b5\ub2c8\ub2e4.'),
    'sc_empty': ('- Không có dữ liệu quét trong kỳ này.',
          '- No scan data in this period.',
          '- \uc774 \uae30\uac04\uc5d0\ub294 \uc2a4\uce94 \ub370\uc774\ud130\uac00 \uc5c6\uc2b5\ub2c8\ub2e4.'),
    'sc_boundary': ('- Kỳ cắt ngang mốc kho tại %(when)s: số đã ghép hai phần trước và sau mốc, serial quét ở cả hai phía mốc được tính ở mỗi phía.',
          '- The period straddles the warehouse cutoff at %(when)s: the figure merges the parts before and after the cutoff, and a serial scanned on both sides is counted on each side.',
          '- 기간이 %(when)s의 창고 기준점을 가로지릅니다: 수치는 기준점 전후 두 부분을 합친 것이며, 양쪽에서 모두 스캔된 시리얼은 각 쪽에서 셉니다.'),
    'sc_partial': ('- Các trạm không có máy trong nút (chỉ có trong nguồn (i)): %(codes)s.',
          '- Stations without a machine inside this node (present only in source (i)): %(codes)s.',
          '- 이 노드 안에서 장비가 없는 작업장 (출처 (i)에만 있음): %(codes)s.'),
    'sc_missing_period': ('Bạn muốn xem lượt quét của ngày nào? Hãy cho tôi biết ngày (ngày sản xuất tính từ 06:00 đến 06:00 hôm sau).',
          'Which day should I count scans for? Please give me the date (the production day runs 06:00 to 06:00 next day).',
          '어느 날짜의 스캔 횟수를 볼까요? 날짜를 알려 주세요 (생산일은 06:00부터 다음 날 06:00까지입니다).'),
    'sc_node_not_found': ('Tôi không tìm thấy nút (line / công đoạn / trạm / máy) này trong danh mục của nhà máy. Bạn kiểm tra lại mã giúp tôi.',
          'I cannot find this node (line / process / station / machine) in the factory catalogue. Please check the code.',
          '공장 카탈로그에서 이 노드(라인 / 공정 / 작업장 / 장비)를 찾을 수 없습니다. 코드를 확인해 주세요.'),
    'sc_node_ambiguous': ('Mã này khớp nhiều nút trong nhà máy. Bạn nói rõ line / công đoạn / trạm / máy giúp tôi.',
          'This code matches several nodes in the factory. Please say which line / process / station / machine you mean.',
          '이 코드와 일치하는 노드가 여러 개입니다. 라인 / 공정 / 작업장 / 장비 중 어느 것인지 알려 주세요.'),
    'sc_warehouse_unavailable': ('Kho dữ liệu hiện không truy cập được nên tôi chưa đếm được lượt quét. Bạn thử lại sau giúp tôi.',
          'The data warehouse is not reachable right now, so I cannot count scans yet. Please try again later.',
          '지금은 데이터 웨어하우스에 연결할 수 없어 스캔 횟수를 셀 수 없습니다. 나중에 다시 시도해 주세요.'),

    # KHOAN-E864: equipment-found ask-back (ex scan_count_service._EQUIPMENT_FOUND_TEXT, 9b94da25
    # KHOAN-E797-M4-V2) and no-IQC-report note (ex views_service.mark_note, 6e5dcdd1 KHOAN-E773-M3).
    # Both live here now (BAI 56 single home); the adapters call ktl.cau.
    'sc_equipment_found': ('M\u00e1y %(code)s (%(name)s) c\u00f3 trong danh m\u1ee5c MES, nh\u01b0ng m\u00ecnh ch\u01b0a c\u00f3 s\u1ed1 qu\u00e9t theo tr\u1ea1m cho m\u00e1y n\u00e0y. B\u1ea1n cho m\u00ecnh bi\u1ebft tr\u1ea1m ho\u1eb7c line c\u1ee7a m\u00e1y nh\u00e9.',
          'Machine %(code)s (%(name)s) is in the MES catalogue, but I have no per-station scan count for this machine. Please tell me its station or line.',
          '\uc124\ube44 %(code)s (%(name)s)\uc740(\ub294) MES \ubaa9\ub85d\uc5d0 \uc788\uc2b5\ub2c8\ub2e4. \uc774 \uc124\ube44\uc5d0 \ub300\ud55c \uc2a4\ud14c\uc774\uc158\ubcc4 \uc2a4\uce94 \uc218\ub294 \uc544\uc9c1 \uc5c6\uc2b5\ub2c8\ub2e4. \uc2a4\ud14c\uc774\uc158 \ub610\ub294 \ub77c\uc778\uc744 \uc54c\ub824 \uc8fc\uc138\uc694.'),
    'vw_iqc_no_report': ('Không có biên bản IQC của mã %(wanted)s trong kỳ.',
          'There is no IQC inspection report for material %(wanted)s in the period.',
          '%(wanted)s \uc790\uc7ac\uc758 IQC \uac80\uc0ac \ubcf4\uace0\uc11c\uac00 \ud574\ub2f9 \uae30\uac04\uc5d0 \uc5c6\uc2b5\ub2c8\ub2e4.'),

}


# 3.2-R pi_* Korean forms: the bare pi_window sentence and the short
# pi_* notes now carry real Korean in the main table above (pinned by
# the BASELINE_BO_SUNG_32R_B block in test_bai59_chap_nhan.py). Only
# the two calendar window sentences below still reuse the
# baseline-approved ds_khung_* templates (same placeholders) with the
# total appended.
_CAU["pi_window_calendar"] = (_CAU["pi_window_calendar"][0], _CAU["pi_window_calendar"][1], _CAU["ds_khung_lich"][2] + " %(tong)s")
_CAU["pi_window_calendar_error"] = (_CAU["pi_window_calendar_error"][0], _CAU["pi_window_calendar_error"][1], _CAU["ds_khung_loi_lich"][2] + " %(tong)s")
_CAU["pi_window_no_calendar"] = (_CAU["pi_window_no_calendar"][0], _CAU["pi_window_no_calendar"][1], _CAU["ds_khung_factory_config"][2] + " %(tong)s")
_CAU["pi_window_no_calendar_default"] = (_CAU["pi_window_no_calendar_default"][0], _CAU["pi_window_no_calendar_default"][1], _CAU["ds_khung_mac_dinh"][2] + " %(tong)s")
_CAU["pi_line_starts"] = (_CAU["pi_line_starts"][0], _CAU["pi_line_starts"][1], _CAU["ds_khung_theo_line"][2])
# KHOAN-PHAMVI-PHRASE (GS E240): a scope value that is neither a catalogue code nor a phrase of its own key
# is dropped; hieu_cau records this note (data_notes.ghi_cau) instead of guessing.
_CAU["scope_value_dropped"] = (
    "Phạm vi câu hỏi có giá trị không nằm trong danh mục nên đã bỏ qua.",
    "A scope value in the question is not in the catalogue, so it was ignored.",
    "질문의 범위 값이 목록에 없어 무시했습니다.")
# Tier-4 het_ca ask-back renders through dem_serial_service HoiLai,
# which looks up "ds_" + reason, so reuse the existing tier-2
# question text here. No new Korean literal is added (bai59 ratchet).
_CAU["ds_ca_chua_co_lich"] = _CAU["hoi_ky_ca_chua_co_lich"]
# GS E668 (2) + E673: the no-shift-running ask-back renders through
# dem_serial_service HoiLai, which looks up "ds_" + reason, so reuse the
# existing tier-2 question text here. No new sentence is added.
_CAU["ds_no_shift_running"] = _CAU["hoi_ky_chua_vao_ca"]
# GS E441: label of the total row in a per-group table.
_CAU["table_total_row"] = ("Tổng", "Total", "\ud569\uacc4")


# E933: no-parameter variants for templates that dem_serial_service can raise
# without parameters (see _CAU_NO_PARAM below). The variant text lives in the
# common source (ontology.yaml, khung.cau_chung) via _cau_chung, never here.
_CAU_NO_PARAM = {
    "ds_khung_tuong_lai": "no_param_window_future",
    "ds_khung_qua_nua_dem": "no_param_window_midnight",
    "ds_khung_hong": "no_param_time_unreadable",
    "ds_chua_vao_ca": "no_param_shift_not_started",
}
_CAU_NO_PARAM_TEXT = {ma: _cau_chung(khoa) for ma, khoa in _CAU_NO_PARAM.items()}


def cau(ma: str, locale: Any, /, **tham_so: Any) -> str:
    """Cau theo ma x ngon ngu (vi/en/ko). Ma khong co trong _CAU -> KeyError (loi lap trinh, khong nuot).

    E933: a template never returns a raw placeholder. The new branch only
    runs when the template holds a '%(name)s' / '%(name)d' placeholder:
    a template without one is returned verbatim (a bare '%' such as in
    'OEE 95%' is literal text, not a format), and a template with one is
    formatted only when every named key is present. A missing key (or any
    other format failure) falls back to the registered no-parameter variant
    for that key, else to the existing generic ask-back 'llm_unclear'.
    Full parameters keep the byte-identical old behaviour.
    """
    idx = ngon_ngu(locale)
    mau = _CAU[ma][idx]
    if ma == "cat_pham_vi" and "goi_y" not in tham_so:
        # E882: goi y tinh ben trong khung_tra_loi tu tham so co san (tu / yeu_cau / thang);
        # app.py khong truyen them tham so nao.
        tham_so["goi_y"] = _goi_y_cat(locale, tham_so.get("tu"), tham_so.get("yeu_cau"), tham_so.get("thang"))
    if "%(" not in mau:
        return mau
    try:
        return mau % tham_so
    except (KeyError, TypeError, ValueError):
        pass
    thieu = sorted(set(re.findall(r"%\(([A-Za-z_][A-Za-z0-9_]*)\)", mau)) - set(tham_so))
    logger.warning("[khung_tra_loi] cau %s thieu tham so: %s", ma, ",".join(thieu) if thieu else "format")
    bien_the = _CAU_NO_PARAM_TEXT.get(ma)
    if bien_the is not None:
        return bien_the[idx]
    return _CAU["llm_unclear"][idx]


# ---- ly do / cach gop cua chi_so.gop (BAI 56 v5). chi_so tra MA + tham so THO (`ly_do_ma`: list dict {"ma": ...},
# `cach_gop_ma`: dict {"ma": ...}); MOT noi dung cau o day, theo ngon ngu. Truoc day chi_so ghep cau tieng Viet va
# phep_tinh giai nguoc bang regex. Tham so giu gia tri tho (so dong, gia tri o, tong mau) — kiem_so._duyet lay so co
# nguon tu chung; repr / doi nhan cot chi luc dung cau (cau vi giu dung chu cu).
LY_DO_GOP_MA = ("thieu_cot", "khong_doc_so", "am", "tong_khong_huu_han", "mau_le_0", "khong_cach_gop",
                "khong_dong", "thieu_thanh_phan", "tich_khong_huu_han", "thanh_phan", "chi_co_pct")
PHAN_GOP = ("tu", "mau", "sl", "loi", "work", "loss", "ideal", "oper")
CACH_GOP_MA = ("ti_so", "tich", "khong")


def _nhan_cot(cot: Any, locale: Any) -> str:
    from app.columns import nhan  # tre: columns -> chi_so; ktl duoc import som hon
    n = nhan(str(cot), locale)
    return n if isinstance(n, str) and n else str(cot)  # bang nhan hong -> giu ten cot, khong sap cau


def _ds_nhan_cot(cots: Iterable[Any], locale: Any) -> str:
    """Nhan cac cot noi '/', bo trung giu thu tu (ba ten API cung nghia -> mot nhan)."""
    ra: List[str] = []
    for c in cots:
        n = _nhan_cot(c, locale)
        if n not in ra:
            ra.append(n)
    return "/".join(ra)


def dung_ly_do_gop(ly_do_ma: Any, locale: Any) -> str:
    """Cau ly do khong gop tu ly_do_ma — CHAT: ma la / thieu tham so -> KeyError / TypeError (loi lap trinh, test bat).
    Hau to "chi co cot %" (ma chi_co_pct) thuoc DANH SACH ly_do_ma chua no (cua ca cau, hoac cua mot thanh phan OEE)
    -> di ngay sau phan cua danh sach do, khong gom thanh co chung cua ca cau (v5 tung gan nham sau OQ)."""

    def mot(m: Dict[str, Any]) -> str:
        ma = m["ma"]
        if ma == "thieu_cot":
            return cau("pt_gop_thieu_cot", locale, p0=m["dong"], p1=_ds_nhan_cot(m["cot"], locale))
        if ma == "khong_doc_so":
            # gia_tri_repr: chi_so da giu repr() cua o khong JSON duoc (NaN / inf / Decimal...) -> khong repr lan hai
            v = m["gia_tri"] if m.get("gia_tri_repr") else repr(m["gia_tri"])
            return cau("pt_gop_khong_doc", locale, p0=m["dong"], p1=_nhan_cot(m["cot"], locale), p2=v)
        if ma == "am":
            return cau("pt_gop_am", locale, p0=m["dong"], p1=_nhan_cot(m["cot"], locale), p2=m["gia_tri"])
        if ma == "tong_khong_huu_han":
            if m["phan"] not in PHAN_GOP:
                raise KeyError(m["phan"])
            return cau("pt_gop_tong_x_khong_hh", locale, p0=cau("pt_gop_phan_" + m["phan"], locale))
        if ma == "mau_le_0":
            return cau("pt_gop_mau_0", locale, p0=m["mau"])
        if ma == "khong_cach_gop":
            return cau("pt_gop_khong_cach", locale)
        if ma == "khong_dong":
            return cau("pt_gop_khong_dong", locale)
        if ma == "thieu_thanh_phan":
            return cau("pt_gop_thieu_oee", locale)
        if ma == "tich_khong_huu_han":
            return cau("pt_gop_x_khong_hh", locale, p0=" × ".join(m["ky"]))
        if ma == "thanh_phan":
            return "%s: %s" % (m["ky_hieu"], ds(m["ly_do_ma"]))
        raise KeyError(ma)

    def ds(lst: Any) -> str:
        if not isinstance(lst, (list, tuple)):
            raise TypeError("ly_do_ma phai la list, gap %s" % type(lst).__name__)
        phan: List[str] = []
        pct = False
        for m in lst:
            if m["ma"] == "chi_co_pct":
                pct = True
                continue
            phan.append(mot(m))
        s = "; ".join(phan)
        return s + cau("pt_gop_hau", locale) if pct else s

    return ds(ly_do_ma)


def ly_do_gop(ly_do_ma: Any, locale: Any) -> str:
    """Nhu dung_ly_do_gop cho duong tra loi: rong / None -> ""; ma la -> GHI LOG + cau chung "không gộp được" DUNG
    ngon ngu (khong lui ve cau tieng Viet, khong in ma tho)."""
    if not ly_do_ma:
        return ""
    try:
        return dung_ly_do_gop(ly_do_ma, locale)
    except (KeyError, TypeError, ValueError) as e:
        logger.error("[BAI56] ly_do_ma chi_so.gop la (%s: %s) -> cau chung", type(e).__name__, str(e)[:60])
        return cau("pt_gop_khong_ro", locale)


def cach_gop(cach_gop_ma: Any, locale: Any) -> str:
    """Cong thuc gop theo ngon ngu: ti_so = Σtu ÷ Σmau; tich = "OA × OP × OQ, moi phan Σtu ÷ Σmau"; khong = khong gop.
    Ma la -> KeyError (loi lap trinh)."""
    ma = cach_gop_ma["ma"]
    if ma == "ti_so":
        return cau("pt_cach_gop", locale)
    if ma == "tich":
        return " × ".join(cach_gop_ma["ky"]) + cau("pt_moi_phan", locale) + cau("pt_cach_gop", locale)
    if ma == "khong":
        return cau("pt_khong_gop", locale)
    raise KeyError(ma)


# Loai du lieu Sun THAT SU tra cuu duoc (khop entities trong ontology.yaml): (khoa, ten, mo ta) moi cai (vi, en, ko) va
# vi du cau hoi (chi ban vi hien). Tra loi cau "ban cung cap duoc gi" tu bang nay, khong de LLM tu ke (LLM tung bia
# "MES co 10 module").
_KHA_NANG = [
    ("production", ("Sản lượng & kế hoạch sản xuất", "Production & plan", "생산량 및 생산 계획"),
     ("kế hoạch, thực tế, tỷ lệ đạt, tact time, lệnh sản xuất", "plan, actual, attainment, tact time, production orders",
      "계획, 실적, 달성률, tact time, 생산 오더"), "sản lượng TMS tháng này theo line"),
    ("production_schedule", ("Lịch sản xuất (Gantt)", "Production schedule (Gantt)", "생산 일정 (Gantt)"),
     ("các lệnh theo line, giờ bắt đầu / kết thúc, lệnh trễ", "orders per line, start / end time, late orders",
      "line별 오더, 시작 / 종료 시간, 지연 오더"), "lịch sản xuất tuần này của TMS"),
    ("defect", ("Chất lượng — lỗi sản phẩm", "Quality - defects", "품질 — 제품 불량"),
     ("số lỗi, tỷ lệ lỗi %, ppm, top dạng lỗi", "defect count, defect %, ppm, top defect types",
      "불량 수, 불량률 %, ppm, 상위 불량 유형"), "top 5 lỗi của DJVN tháng trước"),
    ("oee", ("OEE", "OEE", "OEE"),
     ("OA, OP, OQ, OEE, thời gian làm việc / vận hành / dừng", "OA, OP, OQ, OEE, working / operating / down time",
      "OA, OP, OQ, OEE, 작업 / 가동 / 정지 시간"), "OEE theo line tháng 8 của TMS"),
    ("loss_time", ("Thời gian dừng máy (loss time)", "Machine downtime (loss time)", "설비 정지 시간 (loss time)"),
     ("phút dừng, số lần dừng, theo máy / line / ca", "minutes, stop count, by machine / line / shift",
      "정지 시간(분), 정지 횟수, 설비 / line / 교대별"), "loss time từng máy theo ca tháng 3 bên TMS"),
    ("inspection", ("Kiểm tra chất lượng IQC / PQC / OQC", "IQC / PQC / OQC inspection", "IQC / PQC / OQC 품질 검사"),
     ("số lô kiểm, đạt / không đạt", "lots inspected, pass / fail", "검사 로트 수, 합격 / 불합격"),
     "kết quả IQC từ tháng 4 đến tháng 8 của TMS"),
    ("inspection_report", ("Biên bản kiểm tra (PDF)", "Inspection reports (PDF)", "검사 성적서 (PDF)"),
     ("tải file biên bản IQC / OQC đính kèm", "download attached IQC / OQC report files",
      "첨부된 IQC / OQC 성적서 파일 다운로드"), "biên bản kiểm tra IQC tháng 6 của TMS"),
    ("inventory", ("Tồn kho", "Inventory", "재고"),
     ("tồn trong kho, trên line, ở nhà cung cấp theo vật tư", "stock in warehouse, on line and at suppliers by material",
      "창고, line, 공급사별 자재 재고"), "tồn kho tháng 9 của TMS"),
    ("material_coverage", ("Cân đối vật tư", "Material coverage", "자재 수급 균형"),
     ("với tồn + hàng đang về có đủ cho nhu cầu không, mã nào thiếu",
      "whether stock + inbound covers demand, which items are short", "재고 + 입고 예정으로 수요를 충족하는지, 부족한 품목"),
     "với lượng hàng còn lại tháng 9 có đủ không, nhà máy TMS"),
    ("inbound_delivery", ("Hàng đang về", "Inbound deliveries", "입고 예정"),
     ("lô hàng đang trên đường, ETA, quá hạn — xem dạng dòng thời gian",
      "shipments in transit, ETA, overdue — as a timeline", "운송 중인 로트, ETA, 지연 — 타임라인으로 표시"),
     "hàng đang về của TMS"),
    ("goods_receipt", ("Nhập kho", "Goods receipt", "입고"),
     ("số lượng nhập theo ngày / tháng / vật tư", "received qty by day / month / material", "일 / 월 / 자재별 입고 수량"),
     "nhập kho tháng 8 của TMS"),
    ("goods_issue", ("Xuất kho", "Goods issue", "출고"),
     ("số lượng xuất theo đối tác / loại đối tác", "issued qty by partner / partner type", "거래처 / 거래처 유형별 출고 수량"),
     "xuất kho tháng 8 theo loại đối tác"),
    ("maintenance", ("Bảo trì", "Maintenance", "정비"),
     ("kế hoạch bảo trì, đã làm, tỷ lệ đúng hạn", "planned, done, on-time rate", "정비 계획, 실시, 기한 준수율"),
     "tỷ lệ bảo trì đúng hạn tháng 7 và 8 của TMS"),
    ("maintenance_schedule", ("Lịch bảo trì", "Maintenance schedule", "정비 일정"),
     ("từng máy: ngày kế hoạch, ngày làm, quá hạn chưa làm", "per machine: plan date, done date, overdue",
      "설비별: 계획일, 실시일, 지연 미실시"), "lịch bảo trì tháng 7 của TMS"),
]


def cau_kha_nang(seen: Iterable[str], locale: Any) -> str:
    """Cau liet ke loai du lieu Sun tra cuu duoc. `seen`: khoa nguoi dung vua noi 'ngoai ... ra' -> dua xuong cuoi
    (vi them dau 'ban da xem'; en / ko khong co dau do, giu y het hanh vi cu)."""
    seen = set(seen or ())
    ng = ngon_ngu(locale)
    ordered = [c for c in _KHA_NANG if c[0] not in seen] + [c for c in _KHA_NANG if c[0] in seen]
    dong = [cau("cap_dau_ngoai" if seen else "cap_dau", locale), ""]
    for khoa, ten, gi, vd in ordered:
        dong.append(cau("cap_dong", locale, ten=ten[ng], gi=gi[ng], vd=vd,
                        tag=" _(bạn đã xem)_" if (ng == 0 and khoa in seen) else ""))
    dong += ["", cau("cap_duoi", locale)]
    return "\n".join(dong)


def dv_hang(don_vi: str, locale: Any, so: int = 0) -> str:
    """Don vi dem dong cua cau ngưỡng: vi giu nguyen ("dòng" / "line"), en "row(s)" / "line(s)" theo so luong, ko
    "행" / "line". Mot cho cho viec chia so it / nhieu cua en."""
    ng = ngon_ngu(locale)
    if ng == 0:
        return don_vi
    if ng == 2:
        return "line" if don_vi == "line" else "행"
    goc = "line" if don_vi == "line" else "row"
    return goc + ("" if so == 1 else "s")


def khoi_phep_tinh_nhan(locale: Any) -> Dict[str, str]:
    """Nhan khung cua khoi KET QUA PHEP TINH (tieu de / chua tinh duoc / cach tinh / ghi chu) theo ngon ngu."""
    return {"tieu_de": ("KẾT QUẢ PHÉP TÍNH (%s):", "CALCULATION RESULT (%s):", "계산 결과 (%s):")[ngon_ngu(locale)],
            "khong_tinh": ("- chưa tính được: %s", "- not computed: %s", "- 계산할 수 없음: %s")[ngon_ngu(locale)],
            "cong_thuc": ("- cách tính: %s", "- method: %s", "- 계산 방법: %s")[ngon_ngu(locale)],
            "ghi_chu": ("- ghi chú: %s", "- note: %s", "- 비고: %s")[ngon_ngu(locale)]}


# ---- cau theo MA LOI (khoa bang hang cua errors.*)
def cau_loi_mes(ma: str, locale: Any, nhan: str = "", ma_http: Optional[int] = None) -> str:
    """errors.MES_HTTP_ERROR / errors.MES_DU_LIEU_HONG. `nhan` = ten nghiep vu cua endpoint (rong = bo), `ma_http` =
    ma HTTP that (None = bo, khong doan). Khong nhan, khong ma -> cau chung cua CAU_THEO_MA."""
    ng = ngon_ngu(locale)
    if ma == errors.MES_DU_LIEU_HONG:
        return ("MES đã trả lời nhưng dữ liệu%s không đọc được, bạn thử lại sau ít phút." % ((" " + nhan) if nhan else ""),
                "The MES responded but the%s data could not be read; please try again in a few minutes."
                % ((" " + nhan) if nhan else ""),
                "MES가 응답했지만 %s데이터를 읽을 수 없습니다. 잠시 후 다시 시도해 주세요." % ((nhan + " ") if nhan else ""))[ng]
    if ma == errors.MES_HTTP_ERROR:
        return ("MES chưa trả được dữ liệu%s%s, bạn thử lại sau ít phút."
                % ((" " + nhan) if nhan else "", (" (lỗi %d)" % ma_http) if ma_http else ""),
                "The MES did not return the%s data%s; please try again in a few minutes."
                % ((" " + nhan) if nhan else "", " (error %d)" % ma_http if ma_http else ""),
                "MES에서 %s데이터를 받지 못했습니다%s. 잠시 후 다시 시도해 주세요."
                % ((nhan + " ") if nhan else "", (" (오류 %d)" % ma_http) if ma_http else ""))[ng]
    raise KeyError(ma)


def cau_loi_mes_unreachable(locale: Any, nha_may: Optional[str] = None) -> str:
    """errors.MES_UNREACHABLE. nha_may None = cau chung (CAU_THEO_MA); chuoi (ke ca rong) = cau day du cua app ke
    ma nha may dang hoi + huong dan kenh production."""
    ng = ngon_ngu(locale)
    if nha_may is None:
        return ("Sun chưa kết nối được máy chủ MES, bạn thử lại sau ít phút.",
                "Sun cannot reach the MES server right now; please try again in a few minutes.",
                "Sun이 지금 MES 서버에 연결할 수 없습니다. 몇 분 후 다시 시도해 주세요.")[ng]
    fc = (" " + nha_may) if nha_may else ""
    return ("Không kết nối được tới hệ thống MES%s lúc này. "
            "Nếu đây là nhà máy production (TMS/DJVN) thì kênh kết nối tới máy chủ nhà máy có thể đang tắt — "
            "bạn kiểm tra giúp, hoặc thử lại với FAC01_CLOUD/DJVN1_CLOUD." % fc,
            "Cannot reach the MES%s right now. "
            "For production (TMS/DJVN) the link to the factory server may be down; "
            "check it or try FAC01_CLOUD/DJVN1_CLOUD." % fc,
            "지금 MES%s에 연결할 수 없습니다. production 공장(TMS/DJVN)이라면 공장 서버로 가는 연결 채널이 꺼져 있을 수 "
            "있습니다 — 확인해 주시거나 FAC01_CLOUD/DJVN1_CLOUD로 다시 시도해 주세요." % fc)[ng]


def cau_loi_quyen(kieu: str, locale: Any, nhan: str = "", endpoint: str = "", chi_tiet: str = "") -> str:
    """Cau khi MES tu choi (MesAuthError). kieu: "cau_hinh" (601 FeatureCode — loi cua Sun, ma mes_unauthorized),
    "user" (token RIENG cua nguoi hoi bi tu choi — errors.NO_PERMISSION), "token" (token tich hop — errors.
    MES_UNAUTHORIZED). `nhan` = ten nghiep vu endpoint; endpoint / chi_tiet chi dung cho kieu "token"."""
    ng = ngon_ngu(locale)
    if kieu == "cau_hinh":
        return (f"Sun đang gọi MES sai cấu hình FeatureCode ({nhan}), "
                f"không phải do quyền của bạn. Đã ghi nhận để quản trị Sun sửa; bạn thử lại sau.",
                f"Sun called the MES with a wrong FeatureCode configuration "
                f"({nhan}); this is not about your permissions. "
                "It has been logged for the Sun administrator; please retry later.",
                f"Sun이 잘못된 FeatureCode 설정으로 MES를 호출했습니다 ({nhan}). 사용자 권한 문제가 아닙니다. "
                "Sun 관리자가 수정할 수 있도록 기록해 두었으니 나중에 다시 시도해 주세요.")[ng]
    if kieu == "user":
        return (f"Tài khoản của bạn không có quyền xem dữ liệu này trên MES "
                f"({nhan}). Nếu cần, đề nghị quản trị MES "
                f"cấp thêm quyền rồi thử lại.",
                f"Your MES account is not allowed to view this data "
                f"({nhan}). Ask your MES administrator for access.",
                f"회원님의 계정에는 MES에서 이 데이터를 볼 권한이 없습니다 ({nhan}). "
                "필요하시면 MES 관리자에게 권한을 요청한 후 다시 시도해 주세요.")[ng]
    if kieu == "token":
        return (f"Không truy cập được MES ({endpoint}): token tích hợp bị từ chối "
                f"({chi_tiet}). Cần cấp lại token (OEE_API_TOKEN) rồi thử lại.",
                f"MES rejected the integration token for {endpoint} ({chi_tiet}). "
                "Please renew OEE_API_TOKEN and retry.",
                f"MES에 접근할 수 없습니다 ({endpoint}): 연동 토큰이 거부되었습니다 ({chi_tiet}). "
                "토큰(OEE_API_TOKEN)을 다시 발급한 후 다시 시도해 주세요.")[ng]
    raise KeyError(kieu)


# Cau theo ma: MOT bang, khoa bang hang errors.* (BAI 56). Ban vi cua internal_error / llm_unavailable /
# upstream_timeout CHINH LA detail 5xx (response_blocks.PUBLIC_ERROR_DETAIL lay lai tu day, tai lieu FE muc 6).
def _ba(vi: str, en: str, ko: str) -> Dict[str, str]:
    return {"vi": vi, "en": en, "ko": ko}


CAU_THEO_MA: Dict[str, Dict[str, str]] = {
    errors.INTERNAL_ERROR: _ba(
        "Có lỗi khi xử lý câu hỏi. Gửi mã request_id cho bộ phận hỗ trợ nếu lỗi lặp lại.",
        "Something went wrong while processing your question. Send the request_id to support if this keeps happening.",
        "질문을 처리하는 중 오류가 발생했습니다. 계속 발생하면 request_id를 지원 담당자에게 보내 주세요."),
    errors.LLM_UNAVAILABLE: _ba(
        "Dịch vụ AI tạm thời không sẵn sàng, vui lòng thử lại sau ít giây.",
        "The AI service is temporarily unavailable; please try again in a few seconds.",
        "AI 서비스를 일시적으로 사용할 수 없습니다. 잠시 후 다시 시도해 주세요."),
    errors.UPSTREAM_TIMEOUT: _ba(
        "Hệ thống nguồn phản hồi quá chậm, vui lòng thử lại.",
        "The source system is responding too slowly; please try again.",
        "원본 시스템의 응답이 너무 느립니다. 다시 시도해 주세요."),
    errors.NO_PERMISSION: _ba(
        "Tài khoản của bạn không có quyền xem dữ liệu này trên MES.",
        "Your account does not have permission to view this data in MES.",
        "회원님의 계정에는 MES에서 이 데이터를 볼 권한이 없습니다."),
    errors.MES_UNAUTHORIZED: _ba(
        "MES từ chối token tích hợp của Sun — cần quản trị cấp lại token.",
        "MES rejected Sun's integration token — an administrator needs to renew it.",
        "MES가 Sun의 연동 토큰을 거부했습니다 — 관리자가 토큰을 다시 발급해야 합니다."),
    errors.MES_MISSING_ACCESS_TOKEN: _ba(
        "Sun chưa có token tích hợp MES — cần quản trị cấu hình token.",
        "Sun has no MES integration token — an administrator needs to configure it.",
        "Sun에 MES 연동 토큰이 없습니다 — 관리자가 토큰을 설정해야 합니다."),
    # B111 (luat B1): luot hoi khong token MES cua nguoi hoi -> Sun khong goi MES thay ai ca.
    errors.MES_CAN_DANG_NHAP: _ba(
        "Bạn cần đăng nhập MES để Sun lấy dữ liệu. Vui lòng đăng nhập MES rồi hỏi lại.",
        "You need to sign in to the MES for Sun to fetch data. Please sign in to the MES and ask again.",
        "Sun이 데이터를 조회하려면 MES에 로그인해야 합니다. MES에 로그인한 후 다시 질문해 주세요."),
    # BAI 55: ke hoach khong khop API MES nao -> Sun khong goi MES. Khong phai MES loi, thu lai cung khong khac.
    errors.MES_CHUA_CO_API: _ba(
        "Sun chưa có API MES để lấy dữ liệu cho câu hỏi này. Bạn thử hỏi cách khác hoặc báo quản trị Sun.",
        "Sun does not have an MES API for this question yet. Try asking it another way or tell the Sun administrator.",
        "Sun에는 아직 이 질문에 대한 MES API가 없습니다. 다른 방식으로 질문하거나 Sun 관리자에게 알려 주세요."),
    errors.MES_UNREACHABLE: _ba(*(cau_loi_mes_unreachable(l) for l in ("vi", "en", "ko"))),
    errors.MES_HTTP_ERROR: _ba(*(cau_loi_mes(errors.MES_HTTP_ERROR, l) for l in ("vi", "en", "ko"))),
    errors.MES_DU_LIEU_HONG: _ba(*(cau_loi_mes(errors.MES_DU_LIEU_HONG, l) for l in ("vi", "en", "ko"))),
}
# Ma chua co cau rieng: van giu ma, noi ro ma (khong doan nghia).
CAU_MA_KHAC = _ba("Sun không trả lời được câu hỏi này (mã: %s).", "Sun could not answer this question (code: %s).",
                  "Sun이 이 질문에 답하지 못했습니다 (코드: %s).")


def cau_theo_ma(code: Any, locale: Any = "vi") -> str:
    lg = ("vi", "en", "ko")[ngon_ngu(locale)]
    m = CAU_THEO_MA.get(str(code or ""))
    return m[lg] if m else CAU_MA_KHAC[lg] % str(code or "?")


# C-4: turn-level MES errors of a multi-tool turn merge into ONE sentence.
# Kinds whose sentence does not depend on the tool/endpoint merge; kinds
# that name a specific endpoint or plan (cau_hinh, chua_co_api) and mixed
# kinds keep one sentence per run, as before. Kind is one string;
# "http:<status>" carries the HTTP status for kind http.
_MERGEABLE_ERROR_KINDS = ("token", "integration_token", "quyen", "khong_toi", "http", "du_lieu_hong", "chung")


def run_error_sentence(e: Any, ten: str, locale: Any, has_user_token: bool,
                       config_label: str = "", factory: Any = None) -> tuple:
    """One failed run's sentence + its turn-level kind (C-4).

    Same classification as the single-tool auth handler: a 401/403/601 on
    one run is the turn's token/permission/config failure (every tool uses
    the same token), not a per-tool error. Returns (sentence, kind).
    """
    import httpx as _httpx
    from app.adapters import mes_gateway as _mg
    _display_name = (str(ten) + ": ") if str(ten or "").strip() else ""
    if isinstance(e, errors.MesAuthError):
        if errors.la_loi_cau_hinh(e):
            return _display_name + cau_loi_quyen("cau_hinh", locale, nhan=config_label), "cau_hinh"
        if has_user_token and errors.la_loi_token(e):
            return _display_name + cau("token_het_han", locale), "token"
        if has_user_token:
            return _display_name + cau_theo_ma(errors.NO_PERMISSION, locale), "quyen"
        return (_display_name + cau_loi_quyen("token", locale, endpoint=str(getattr(e, "endpoint", "") or ""),
                                     chi_tiet=str(getattr(e, "detail", "") or "")), "integration_token")
    if isinstance(e, _httpx.HTTPStatusError) or isinstance(e, _mg.MesKhongDocDuoc):
        if isinstance(e, _mg.MesKhongDocDuoc):
            return _display_name + cau_loi_mes(errors.MES_DU_LIEU_HONG, locale), "du_lieu_hong"
        _response = getattr(e, "response", None)
        _status = getattr(_response, "status_code", None) if _response is not None else None
        _status = _status if isinstance(_status, int) else None
        return (_display_name + cau_loi_mes(errors.MES_HTTP_ERROR, locale, ma_http=_status),
                "http:%d" % _status if _status is not None else "http")
    if isinstance(e, _httpx.TransportError):
        # Same MES-unreachable sentence as the outer handler; subclasses included.
        from app.planner.factory_registry import user_facing_factories as _uff
        _factory_names = _uff([factory])
        return _display_name + cau_loi_mes_unreachable(locale, _factory_names[0] if _factory_names else None), "khong_toi"
    # The exception class name goes to the log only, never to the user sentence.
    return cau("multi_run_error", locale, ten=str(ten or ""), loi=cau("multi_run_error_detail", locale)), "chung"


def merge_turn_mes_errors(parts: Any, locale: Any = "vi") -> tuple:
    """Merge per-run MES errors into one turn-level sentence.

    parts: per-run dicts with "error" (per-run sentence), "error_kind"
    (one string from run_error_sentence) and "factory". Returns
    (text, error, error_ly_do): text is ONE sentence when every failed run
    shares one mergeable cause, else the old per-run join; error/error_ly_do
    are set only for the merged case, so answer_kind reads "error" instead
    of "empty" for a wholly failed turn.
    """
    if not isinstance(parts, list):
        return "", None, None
    failed = [p for p in parts if isinstance(p, dict) and str(p.get("error") or "").strip()]
    if not failed:
        return "", None, None
    kinds = {str(p.get("error_kind") or "") for p in failed}
    if len(kinds) != 1:
        return "\n\n".join(str(p["error"]) for p in failed), None, None
    kind, = kinds
    base, _, code = kind.partition(":")
    if base not in _MERGEABLE_ERROR_KINDS:
        return "\n\n".join(str(p["error"]) for p in failed), None, None
    # Per-factory MES errors (http / du_lieu_hong / chung) spread over more
    # than one factory stay per-factory: the merged sentence names no
    # factory, so a wholly failed turn would blame no factory at all.
    # Shared causes (token / quyen / integration_token) still merge into
    # one sentence — every tool uses the same token — and khong_toi
    # already lists the factories in its merged sentence.
    if base in ("http", "du_lieu_hong", "chung"):
        _factories = {str(p.get("factory")).strip() for p in failed
                      if p.get("factory") is not None and str(p.get("factory")).strip()}
        if len(_factories) > 1:
            return "\n\n".join(str(p["error"]) for p in failed), None, None
    if base == "token":
        return cau("token_het_han", locale), errors.NO_PERMISSION, "token_het_han"
    if base == "integration_token":
        return cau_theo_ma(errors.MES_UNAUTHORIZED, locale), errors.MES_UNAUTHORIZED, None
    if base == "quyen":
        return cau_theo_ma(errors.NO_PERMISSION, locale), errors.NO_PERMISSION, None
    if base == "khong_toi":
        from app.planner.factory_registry import user_facing_factories as _uff
        _factory_names = ", ".join(_uff([p.get("factory") for p in failed]))
        return cau_loi_mes_unreachable(locale, _factory_names or None), errors.MES_UNREACHABLE, None
    if base == "http":
        try:
            _status = int(code) if code else None
        except ValueError:
            _status = None
        return cau_loi_mes(errors.MES_HTTP_ERROR, locale, ma_http=_status), errors.MES_HTTP_ERROR, None
    if base == "du_lieu_hong":
        return cau_loi_mes(errors.MES_DU_LIEU_HONG, locale), errors.MES_DU_LIEU_HONG, None
    return cau("multi_run_error_detail", locale) + ".", None, None


# ---- cau chan so (kiem soat so la): chan_so giu ten cu (_DAU_MAU ...) tro ve cac dict nay
DAU_MAU = {
    "vi": "Tóm tắt từ dữ liệu (hệ thống tự tính; xem bảng để biết chi tiết):",
    "en": "Summary from the data (computed by the system; see the table for details):",
    "ko": "데이터 요약 (시스템이 직접 계산함, 자세한 내용은 표를 확인하세요):",
}
CO_DINH_BANG = {
    "vi": "Phần diễn giải tự động có số chưa khớp dữ liệu nên Sun không hiển thị; bạn xem số liệu trong bảng bên dưới.",
    "en": "The automatic write-up had figures that did not match the data, so Sun is not showing it; please see the "
          "figures in the table below.",
    "ko": "자동 설명에 데이터와 맞지 않는 숫자가 있어 표시하지 않았습니다. 아래 표의 수치를 확인해 주세요.",
}
CO_DINH_KHONG_BANG = {
    "vi": "Phần diễn giải tự động có số chưa khớp dữ liệu nên Sun không hiển thị; bạn hỏi lại cụ thể hơn giúp Sun nhé.",
    "en": "The automatic write-up had figures that did not match the data, so Sun is not showing it; please ask again "
          "more specifically.",
    "ko": "자동 설명에 데이터와 맞지 않는 숫자가 있어 표시하지 않았습니다. 좀 더 구체적으로 다시 질문해 주세요.",
}

# ---- chu giao dien cua khoi (BAI 56 v5 muc 3): response_blocks giu ten cu tro ve cac dict nay. vi / en giu nguyen van
# truoc khi doi; ko moi (truoc day ko lui ve en, hoac chi co vi).
# Cau hoi lai theo field cua khoi clarify (B106 sua 3: dong dau cau hoi lai cua app._hoi_nha_may / app._hoi_ky)
CAU_HOI_MAC_DINH: Dict[str, Dict[str, str]] = {
    "factoryCode": _ba("Bạn muốn xem dữ liệu nhà máy nào?", "Which factory should I query?",
                       "어느 공장의 데이터를 볼까요?"),
    "period": _ba("Bạn muốn xem khoảng thời gian nào?", "Which period should I look at?", "어느 기간의 데이터를 볼까요?"),
    "ten_goi": _ba("Bạn muốn xem mã nào?", "Which code do you mean?", "어느 코드를 말씀하시나요?"),
    "profile": _ba("Sun chưa biết hồ sơ cá nhân của bạn.", "Sun does not know your profile yet.",
                   "Sun은 아직 회원님의 프로필을 모릅니다."),
}
# Dong dau cau hoi lai DAY DU (menu) chi khac cau mac dinh o ban vi cua period ("số liệu của"); en / ko = cau mac dinh.
CAU_HOI_MENU: Dict[str, Dict[str, str]] = {
    "period": _ba("Bạn muốn xem số liệu của khoảng thời gian nào?", CAU_HOI_MAC_DINH["period"]["en"],
                  CAU_HOI_MAC_DINH["period"]["ko"]),
}
# ui_command khong ve gi -> mo ta lenh thanh chu (khong noi "da lam")
MO_TA_UI: Dict[str, Dict[str, str]] = {
    "hide_column": _ba("Ẩn cột “%s” trong bảng gần nhất.", "Hide column “%s” in the latest table.",
                       "최근 표에서 “%s” 열 숨기기."),
    "show_column": _ba("Hiện cột “%s” trong bảng gần nhất.", "Show column “%s” in the latest table.",
                       "최근 표에서 “%s” 열 표시."),
}
# Tieu de bang hoi sau (B11b2) va truy vet (B10b-2c), theo section
TIEU_DE_HOI_SAU: Dict[str, Dict[str, str]] = {
    "nghi_pham_loi": _ba("Nghi phạm lỗi sản phẩm", "Product defect suspects", "제품 불량 의심 요인"),
    "nghi_pham_linh_kien": _ba("Nghi phạm linh kiện (đơn vị vật tư, xếp riêng)",
                               "Part / material suspects (material units, ranked separately)",
                               "부품 / 자재 의심 요인 (자재 단위, 별도 순위)"),
    "nghi_pham_dung": _ba("Nghi phạm dừng máy", "Downtime suspects", "설비 정지 의심 요인"),
    "lich_nhan_luc": _ba("Lịch làm việc / nhân lực (kỳ xét so với nền)", "Work calendar / workforce (period vs baseline)",
                         "근무 일정 / 인력 (대상 기간 대비 기준 기간)"),
}
TIEU_DE_TRUY_VET: Dict[str, Dict[str, str]] = {
    "truy_vet_nhan_sp": _ba("Nhãn sản phẩm", "Product labels", "제품 라벨"),
    "truy_vet_po": _ba("Lệnh sản xuất (PO)", "Production orders (PO)", "생산 지시 (PO)"),
    "truy_vet_line_model": _ba("Line / model của PO", "Line / model of the PO", "PO의 라인 / 모델"),
    "truy_vet_nhan_vt": _ba("Nhãn vật tư / lô đã xuất cho PO (có thể đã dùng)",
                            "Material labels / lots issued to the PO (may have been used)",
                            "PO에 출고된 자재 라벨 / 로트 (이미 사용되었을 수 있음)"),
    "truy_vet_vat_tu": _ba("Vật tư", "Materials", "자재"),
    "truy_vet_ncc": _ba("NCC theo vật tư (không biết lô nào)", "Suppliers by material (lot unknown)",
                        "자재별 협력사 (로트 불명)"),
}
# MUSE-C5: tieu de trung tinh cho bang nhan VT chieu XUOI
TIEU_DE_TRUY_VET_NHAN_VT_TRUNG_TINH = _ba("Nhãn vật tư / lô", "Material labels / lots", "자재 라벨 / 로트")
# Ten man hinh MES (khoi link) theo ma man hinh; MES_SCREEN_LINKS (env) ghi de thi giu nhan cua env
TEN_MAN_HINH_MES: Dict[str, Dict[str, str]] = {
    "PP01010101": _ba("Lệnh sản xuất", "Production orders", "생산 지시"),
    "PP03020304": _ba("Lỗi công đoạn", "Process defects", "공정 불량"),
    "PP01020101": _ba("Kế hoạch nhu cầu", "Demand plan", "수요 계획"),
    "PP01020103": _ba("Nhập kho", "Goods receipt", "입고"),
    "PP01020104": _ba("Xuất kho", "Goods issue", "출고"),
    "PP04010201": _ba("Dừng máy", "Downtime", "설비 정지"),
    "PP02030101": _ba("Kết quả sản xuất theo line", "Production results by line", "라인별 생산 실적"),
    "MD01010203": _ba("Lịch làm việc", "Work calendar", "근무 일정"),
    "PP03010101": _ba("Kiểm tra chất lượng", "Quality inspection", "품질 검사"),
    "PP04040102": _ba("Kết quả bảo trì", "Maintenance results", "보전 실적"),
    "PP05010103": _ba("Báo cáo tồn kho", "Stock report", "재고 보고서"),
    "PP05010102": _ba("Tồn trên line", "Line stock", "라인 재고"),
    "PP05010106": _ba("Tồn ở nhà cung cấp", "Supplier stock", "협력사 재고"),
    "MM01010601": _ba("Hàng đang về (Inbound)", "Inbound deliveries", "입고 예정 (Inbound)"),
}
NHAN_MO_MES = _ba("Mở trên MES: %s", "Open in MES: %s", "MES에서 열기: %s")
NHAN_TAI_BANG = _ba("Tải bảng (CSV / Excel)", "Download table (CSV / Excel)", "표 다운로드 (CSV / Excel)")
# KPI do phu vat tu: khoa = gia tri cot conclusion (o du lieu, U2: giu chu Viet) hoac "tong"; nhan + don vi theo ngon ngu
KPI_DO_PHU: Dict[str, Dict[str, str]] = {
    "tong": _ba("Tổng mã vật tư", "Total material codes", "전체 자재 코드"),
    "du": _ba("Đủ", "Sufficient", "충분"),
    "du_neu_ve": _ba("Đủ nếu hàng về đúng hẹn", "Sufficient if deliveries arrive on time", "납기대로 입고되면 충분"),
    "thieu": _ba("Thiếu, phải mua thêm", "Short, must buy more", "부족, 추가 구매 필요"),
}
DON_VI_MA = _ba("mã", "codes", "개")


class CauLoi(Exception):
    """Loi mang cau nguoi dung: cau lay tu catalog theo MA (tu_ma) — hoac cap (vi, en[, ko]) viet san (test).
    cau(locale) chon dung ngon ngu qua MOT ham; cau ko chua co (cap viet san) lui ve en nhu cu."""

    def __init__(self, vi: str, en: str, ly_do: str = "", ko: Optional[str] = None):
        self.vi, self.en, self.ko, self.ly_do = vi, en, ko, ly_do
        super().__init__(ly_do or vi)

    @classmethod
    def tu_ma(cls, ma: str, ly_do: str = "", **tham_so: Any) -> "CauLoi":
        def tp(lg: str) -> Dict[str, Any]:  # gia tri la ham(lg) -> tinh theo tung ngon ngu
            return {k: (v(lg) if callable(v) else v) for k, v in tham_so.items()}

        return cls(cau(ma, "vi", **tp("vi")), cau(ma, "en", **tp("en")), ly_do, cau(ma, "ko", **tp("ko")))

    def cau(self, locale: Any) -> str:
        if ngon_ngu(locale) == 2 and self.ko:
            return self.ko
        return chon_cap(self.vi, self.en, locale)
