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

import math
import re
import unicodedata
from datetime import date
from typing import Any, Dict, Iterable, List, Optional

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
    """vi / en / ko; locale la / rong -> vi (mac dinh cua app)."""
    l_ = str(locale or "vi").strip().lower()
    return "ko" if l_.startswith("ko") else ("en" if l_.startswith("en") else "vi")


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
            # B95: nhan cot theo ngon ngu (ko chua co nhan rieng -> en), khong in khoa tho totalPlanQty. So cung dinh
            # dang voi cac dong nhan dinh ben duoi (vi "1.500", en "1,500") — truoc day luon "1,500", doc nhu 1,5
            bits.append("%s = %s" % (column_label(str(c), "vi" if lang == "vi" else "en"),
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
