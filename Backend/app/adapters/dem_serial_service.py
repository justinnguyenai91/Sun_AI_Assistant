# -*- coding: utf-8 -*-
"""B66 (chu SP H73 = c, 19/10) — dem SO SERIAL len he thong cua MOT may trong MOT khung gio (cau 1860: "may airleak
test 1 tu luc 19h04 den 20h04 co bao nhieu so serial len he thong").

Nguon so lieu: /production-result/details/search (ket qua san xuat). Moi dong = MOT luot quet cua cong doan; serialQty
= 1 voi SERIAL, > 1 voi MANUAL (kho-du-lieu-MES.md: tram cuoi nhap tay so luong). Vi vay:
  * so serial = so luot quet serialQty == 1 nam trong khung [gio_tu, gio_den) theo gio VN; neu dong co NHAN serial
    rieng (serialNo ...) thi dem nhan KHAC NHAU (DISTINCT), khong dem luot quet lap;
  * dong MANUAL (serialQty > 1) tach rieng, KHONG cong vao so serial;
  * cau tra loi luon ghi nguon "theo ket qua san xuat ghi nhan, co the lech so may dem" (chu SP H73 = c).

Khong gui finalYn (airleak la cong doan GIUA chuyen; finalYn=Y chi giu tram cuoi) va khong gui reflect.
Dong khong mang ma may, chi mang cong doan -> loc bang processPks cua may (core.dim_equipment.process_id); neu cong
doan co nhieu may thi noi ro con so la cua ca cong doan. KHONG doan gio: thieu khung -> hoi lai.
So chi do ham `dem` (thuan) tinh; chat_text chi in lai so do.
"""
import logging
import math
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.dw import gio_vn

from .errors import MesAuthError, la_loi_token

logger = logging.getLogger(__name__)

VN = gio_vn.VN
# gio_tu < moc nay -> luot quet co the thuoc ngay san xuat HOM TRUOC (actualDate) -> from lui 1 ngay
MOC_NGAY_SX_GIO = 6
# Ten truong nhan serial MES co the tra (fixture B08d da cat bo serialNo): lay truong dau tien co gia tri
TRUONG_NHAN = ("serialNo", "serialLabelNo", "serial_no", "serialNumber")

NGUON = {
    "vi": "Nguồn: theo kết quả sản xuất ghi nhận (có thể lệch số máy đếm).",
    "en": "Source: per recorded production results (may differ from the machine's own count).",
    "ko": "출처: 기록된 생산 실적 기준 (설비 자체 집계와 다를 수 있음).",
}
_GIO_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


class _CauCoDinh(Exception):
    """Cau tra loi co dinh (vi, en, ko), khong qua LLM."""

    def __init__(self, vi: str, en: str, ko: str = "", ly_do: str = ""):
        self.vi, self.en, self.ko, self.ly_do = vi, en, ko or en, ly_do
        super().__init__(ly_do or vi)

    def text(self, locale: Any) -> str:
        return _ngon(locale, self.vi, self.en, self.ko)


class HoiLai(_CauCoDinh):
    """Thieu / mo ho khung gio hoac may -> hoi lai, 0 luot MES."""


class KhongThay(_CauCoDinh):
    """Khong thay may / chua co du lieu / chua noi duoc cong doan."""


def _ngon(locale: Any, vi: str, en: str, ko: str) -> str:
    s = str(locale or "vi").lower()
    return en if s.startswith("en") else (ko or en) if s.startswith("ko") else vi


def _lang(locale: Any) -> str:
    s = str(locale or "vi").lower()
    return "en" if s.startswith("en") else "ko" if s.startswith("ko") else "vi"


# ----------------------------------------------------------------------------- khung gio
def _chuan_gio(s: Any) -> Optional[str]:
    m = _GIO_RE.match(str(s or "").strip())
    return "%02d:%s" % (int(m.group(1)), m.group(2)) if m else None


def _ngay(s: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(s or "").strip()[:10]) if s else None
    except ValueError:
        return None


def _hoi_ngay_khung_chua_toi(text: Any) -> Optional[HoiLai]:
    """Co khung gio nhung bo doc chung danh dau ly do khong dung duoc -> hoi lai DUNG ly do (khong "thieu khung gio";
    khong doan ngay). B74 chua_toi: gio dau HOM NAY chua toi -> hoi NGAY. B76 tuong_lai: khung o ngay chua toi
    ("ngay mai") -> hoi ngay da qua. B76 qua_nua_dem: "22:00-02:00" -> tach hai khung trong mot ngay.
    Khung da qua -> find ra hom nay nhu cu, khong vao day."""
    try:
        from app.planner import time_expressions
        ks = [x for x in time_expressions.hieu_thoi_gian(str(text or ""), gio_vn.hom_nay())
              if x.get("key") == "time_window"
              and (x.get("chua_toi") or x.get("tuong_lai") or x.get("qua_nua_dem") or x.get("dao"))]
    except Exception as e:  # noqa: BLE001
        logger.info("[DemSerial] hieu_thoi_gian loi %s", type(e).__name__)
        return None
    if not ks:
        return None
    x = ks[0]
    k = "%s–%s" % (x.get("gio_tu"), x.get("gio_den"))
    if x.get("dao"):
        return HoiLai("Giờ kết thúc phải sau giờ bắt đầu trong cùng một ngày. Bạn cho lại khung giờ nhé.",
                      "The end time must be after the start time within the same day. Please give the window again.",
                      "종료 시각은 같은 날 시작 시각보다 늦어야 합니다. 시간대를 다시 알려 주세요.", "khung_dao")
    if x.get("qua_nua_dem"):
        return HoiLai("Khung *%s* vắt qua nửa đêm; mình chỉ đếm trong một ngày. Bạn tách thành hai khung, ví dụ "
                      "*%s–23:59* và *00:00–%s*, kèm ngày nhé." % (k, x.get("gio_tu"), x.get("gio_den")),
                      "The window *%s* crosses midnight; I can only count within one day. Please split it, e.g. "
                      "*%s–23:59* and *00:00–%s*, with the day." % (k, x.get("gio_tu"), x.get("gio_den")),
                      "*%s* 시간대는 자정을 넘습니다. 하루 안에서만 집계할 수 있으니 *%s–23:59*, *00:00–%s*처럼 날짜와 함께 "
                      "나눠 주세요." % (k, x.get("gio_tu"), x.get("gio_den")), "khung_qua_nua_dem")
    if x.get("tuong_lai"):
        return HoiLai("Khung *%s* ở ngày chưa tới nên chưa có số. Bạn muốn đếm ngày nào đã qua? Ví dụ *hôm qua* hoặc "
                      "*15/10*." % k,
                      "The window *%s* is on a day that has not come yet, so there is no data. Which past day should "
                      "I count? E.g. *yesterday* or *15/10*." % k,
                      "*%s* 시간대는 아직 오지 않은 날입니다. 지난 날짜 중 어느 날로 집계할까요? 예: *어제* 또는 *15/10*." % k,
                      "khung_tuong_lai")
    return HoiLai("Khung *%s* hôm nay chưa tới nên chưa có số. Bạn muốn đếm ngày nào? Ví dụ *hôm qua* hoặc *15/10*." % k,
                  "The window *%s* has not happened yet today, so there is no data. Which day should I count? "
                  "E.g. *yesterday* or *15/10*." % k,
                  "오늘 *%s* 시간대는 아직 오지 않았습니다. 어느 날짜로 집계할까요? 예: *어제* 또는 *15/10*." % k,
                  "hoi_ngay")


def _hoi_khung() -> HoiLai:
    return HoiLai("Cho mình khung giờ cần đếm, ví dụ *từ 19h04 đến 20h04* (trong cùng một ngày).",
                  "Please give the time window to count, e.g. *from 19:04 to 20:04* (within one day).",
                  "집계할 시간대를 알려 주세요. 예: *19:04부터 20:04까지* (같은 날 안).", "thieu_khung")


def kiem_ngay_args(args: Any) -> None:
    """args.ngay co nhung khong doc duoc ("31/02") -> HoiLai, khong im lang doi thanh hom nay. Tach khoi doc_khung_gio
    de ham do giu hop dong cu (tra bo ba, khong nem loi cho ngay hong)."""
    a = args if isinstance(args, dict) else {}
    if a.get("ngay") and _ngay(a.get("ngay")) is None:
        x = str(a.get("ngay"))[:20]
        raise HoiLai("Mình không đọc được ngày *%s*. Bạn cho lại ngày dạng 2026-10-19 hoặc nói \"hôm nay\" / \"hôm qua\" nhé." % x,
                     "I could not read the date *%s*. Please give it like 2026-10-19, or say \"today\" / \"yesterday\"." % x,
                     "날짜 *%s*를 읽을 수 없습니다. 2026-10-19 형식이나 \"오늘\"/\"어제\"로 알려 주세요." % x, "ngay_hong")


def doc_khung_gio(text: Any, args: Optional[dict] = None) -> Tuple[date, str, str]:
    """(ngay, gio_tu 'HH:MM', gio_den 'HH:MM'). Uu tien args.gio_tu / gio_den (+ args.ngay, mac dinh hom nay VN); khong
    co thi time_expressions.find, chi nhan key == "time_window" co du hai dau. Thieu mot dau / khac ngay / vat nua dem
    / khong doc duoc -> HoiLai. KHONG doan gio."""
    a = args if isinstance(args, dict) else {}
    tu, den = _chuan_gio(a.get("gio_tu")), _chuan_gio(a.get("gio_den"))
    ngay = _ngay(a.get("ngay")) if a.get("ngay") else None
    if not (tu and den):
        if a.get("gio_tu") or a.get("gio_den"):
            raise _hoi_khung()                      # moi co mot dau hoac dinh dang hong
        try:
            from app.planner import time_expressions
            f = time_expressions.find(str(text or ""), gio_vn.hom_nay())
        except Exception as e:  # noqa: BLE001 — khong doc duoc moc thoi gian = hoi lai, khong doan
            logger.info("[DemSerial] find loi %s", type(e).__name__)
            f = None
        if not isinstance(f, dict) or f.get("key") != "time_window":
            raise _hoi_ngay_khung_chua_toi(text) or _hoi_khung()  # bo doc chung (B64-0) khong ra khung -> hoi lai
        tu, den = _chuan_gio(f.get("gio_tu")), _chuan_gio(f.get("gio_den"))
        d1, d2 = _ngay(f.get("from")), _ngay(f.get("to"))
        if not (tu and den and d1 and d2):
            raise _hoi_khung()
        if d1 != d2:
            raise HoiLai("Mình chỉ đếm trong một ngày. Bạn chọn một ngày và khung giờ nhé.",
                         "I can only count within a single day. Please pick one day and a time window.",
                         "하루 안에서만 집계할 수 있습니다. 날짜 하나와 시간대를 알려 주세요.", "khung_nhieu_ngay")
        ngay = d1
    if ngay is None:
        ngay = gio_vn.hom_nay()
    if den <= tu:
        raise HoiLai("Giờ kết thúc phải sau giờ bắt đầu trong cùng một ngày. Bạn cho lại khung giờ nhé.",
                     "The end time must be after the start time within the same day. Please give the window again.",
                     "종료 시각은 같은 날 시작 시각보다 늦어야 합니다. 시간대를 다시 알려 주세요.", "khung_dao")
    return ngay, tu, den


# ----------------------------------------------------------------------------- B99: khung giai san + "dau ca"
# Chu SP chot 21:58 21/10: "tu sang" = gio bat dau ca DAU TIEN hom nay theo lich lam viec MES cua nha may
# (/work-calendar/search qua oee_service.lich_hom_nay); khong co lich -> 06:00. Moc cuoi = bay gio.
# Phan NHAN DIEN cum tu ("tu sang toi gio", "sang nay", "since this morning", "오늘 아침부터"...) KHONG o day (S1 chot
# 22:10: khong va regex) — khung hieu cau tang 1 dien args:
#   bat_dau : "dau_ca" (ky hieu: dau ca dau tien hom nay) | datetime ISO ("2026-10-21T08:00", thieu mui gio = gio VN)
#   ket_thuc: "bay_gio" | datetime ISO | bo trong (= bay gio)
# args.gio_tu / gio_den (cach cu) van uu tien khi co.
GIO_SANG_MAC_DINH = "06:00"
BAT_DAU_DAU_CA = "dau_ca"
KET_THUC_BAY_GIO = "bay_gio"
_DT_RE = re.compile(r"^([0-9]{4})-([0-9]{2})-([0-9]{2})[T ]([0-9]{2}):([0-9]{2})(?::[0-9]{2}(?:\.[0-9]+)?)?"
                    r"(Z|[+-][0-9]{2}:?[0-9]{2})?$")


def _doc_dt_vn(v: Any) -> Optional[datetime]:
    """Datetime ISO (str) hoac datetime -> gio VN. Thieu mui gio = gio VN (khung tang 1 noi theo gio nha may)."""
    if isinstance(v, datetime):
        return v.astimezone(VN) if v.tzinfo is not None else v.replace(tzinfo=VN)
    s = str(v or "").strip()
    if not _DT_RE.match(s):
        return None
    try:
        d = datetime.fromisoformat(s[:-1] + "+00:00" if s.endswith("Z") else s)
    except ValueError:
        return None
    return d.astimezone(VN) if d.tzinfo is not None else d.replace(tzinfo=VN)


def co_khung_giai_san(args: Any) -> bool:
    """args co bat_dau (khung tang 1) va KHONG co gio_tu / gio_den (cach cu uu tien)."""
    a = args if isinstance(args, dict) else {}
    return bool(a.get("bat_dau")) and not (a.get("gio_tu") or a.get("gio_den"))


def _hoi_nhieu_ngay() -> HoiLai:
    return HoiLai("Mình chỉ đếm trong một ngày. Bạn chọn một ngày và khung giờ nhé.",
                  "I can only count within a single day. Please pick one day and a time window.",
                  "하루 안에서만 집계할 수 있습니다. 날짜 하나와 시간대를 알려 주세요.", "khung_nhieu_ngay")


def _hoi_khung_hong(v: Any) -> HoiLai:
    x = str(v)[:40]
    return HoiLai("Mình không đọc được mốc thời gian *%s*. Bạn cho lại khung giờ, ví dụ *từ 19h04 đến 20h04* nhé." % x,
                  "I could not read the time *%s*. Please give the window again, e.g. *from 19:04 to 20:04*." % x,
                  "시각 *%s*를 읽을 수 없습니다. 시간대를 다시 알려 주세요. 예: *19:04부터 20:04까지*." % x, "khung_hong")


def moc_tu_sang(lich: Any, ngay: date, bay_gio: datetime) -> Dict[str, Any]:
    """Ham thuan. lich = ket qua lich_ca.doan_tu_api (hoac None / {"_loi": ...}). Tra {gio_tu 'HH:MM', gio_den 'HH:MM',
    nguon 'lich' | 'mac_dinh' | 'loi_lich', ten_ca, chua_vao_ca, ngay, rang_sang}. Ca dau tien = ca co gio bat dau
    (gio VN) SOM NHAT trong NGAY LICH `ngay`; khong co ca nao -> 06:00. chua_vao_ca = bay gio chua qua moc dau.
    Nguon ca: khoa "dau_ca_ngay_lich" (lich_ca.dau_ca_ngay_lich — theo ngay LICH, khong cat cua so ngay SX 06:00, nen
    ca 1 bat dau 05:00 van giu); khong co khoa do (dict tu dung tay) -> "doan". rang_sang = bay gio 00:00-05:59: van
    la ngay lich hom nay (S1 chot), cau khung ghi ro."""
    if isinstance(lich, dict) and isinstance(lich.get("dau_ca_ngay_lich"), list):
        doan = lich.get("dau_ca_ngay_lich")
    else:
        doan = lich.get("doan") if isinstance(lich, dict) else None
    loi = isinstance(lich, dict) and bool(lich.get("_loi"))
    ung = []
    for x in doan if isinstance(doan, list) else []:
        bd = x.get("bat_dau") if isinstance(x, dict) else None
        if isinstance(bd, datetime) and bd.tzinfo is not None:
            v = bd.astimezone(VN)
            if v.date() == ngay:
                ung.append((v, str(x.get("ten_ca") or x.get("ca") or "")))
    if ung:
        v, ten = min(ung, key=lambda z: z[0])
        gio_tu, nguon = v.strftime("%H:%M"), "lich"
    else:
        gio_tu, nguon, ten = GIO_SANG_MAC_DINH, ("loi_lich" if loi or lich is None else "mac_dinh"), ""
    bg = bay_gio.astimezone(VN)
    gio_den = bg.strftime("%H:%M") if bg.date() == ngay else "23:59"
    return {"gio_tu": gio_tu, "gio_den": gio_den, "nguon": nguon, "ten_ca": ten,
            "chua_vao_ca": bg.date() == ngay and gio_den <= gio_tu,
            "ngay": ngay, "rang_sang": bg.date() == ngay and bg.hour < MOC_NGAY_SX_GIO}


def _ghi_ngay_lich(m: Dict[str, Any], locale: Any) -> str:
    """00:00-05:59: noi ro "hom nay" la ngay LICH (khong lui ve ngay SX hom truoc)."""
    if not m.get("rang_sang") or not isinstance(m.get("ngay"), date):
        return ""
    d = m["ngay"].strftime("%d/%m/%Y")
    return _ngon(locale, " Hôm nay tính theo ngày lịch %s (00:00–05:59 không lùi về hôm trước)." % d,
                 " Today means calendar day %s (00:00–05:59 is not counted as the previous day)." % d,
                 " 오늘은 달력 날짜 %s 기준입니다(00:00–05:59도 전날로 보지 않음)." % d)


def mo_ta_khung_sang(m: Dict[str, Any], locale: Any = "vi") -> str:
    """Cau noi ro khung da dung, theo ngon ngu nguoi hoi (+ ghi ngay lich khi 00:00-05:59)."""
    return _mo_ta_khung(m, locale) + _ghi_ngay_lich(m, locale)


def _mo_ta_khung(m: Dict[str, Any], locale: Any) -> str:
    ten = m.get("ten_ca") or ""
    if m.get("nguon") == "lich":
        return _ngon(locale,
                     "Khung đã dùng: từ %s (đầu ca đầu tiên hôm nay%s theo lịch MES) đến %s." % (
                         m["gio_tu"], " — %s" % ten if ten else "", m["gio_den"]),
                     "Window used: from %s (start of today's first shift%s per the MES work calendar) to %s." % (
                         m["gio_tu"], " — %s" % ten if ten else "", m["gio_den"]),
                     "사용한 시간대: %s(MES 근무 달력 기준 오늘 첫 교대%s 시작)부터 %s까지." % (
                         m["gio_tu"], " — %s" % ten if ten else "", m["gio_den"]))
    if m.get("nguon") == "loi_lich":
        return _ngon(locale,
                     "Khung đã dùng: từ %s (mặc định, không lấy được lịch MES hôm nay) đến %s." % (m["gio_tu"], m["gio_den"]),
                     "Window used: from %s (default; today's MES work calendar could not be read) to %s." % (
                         m["gio_tu"], m["gio_den"]),
                     "사용한 시간대: %s(기본값, 오늘 MES 근무 달력을 읽지 못함)부터 %s까지." % (m["gio_tu"], m["gio_den"]))
    return _ngon(locale,
                 "Khung đã dùng: từ %s (mặc định, không có lịch MES hôm nay) đến %s." % (m["gio_tu"], m["gio_den"]),
                 "Window used: from %s (default; no MES work calendar for today) to %s." % (m["gio_tu"], m["gio_den"]),
                 "사용한 시간대: %s(기본값, 오늘 MES 근무 달력 없음)부터 %s까지." % (m["gio_tu"], m["gio_den"]))


def chua_vao_ca(m: Dict[str, Any]) -> KhongThay:
    nguon_vi = "đầu ca đầu tiên theo lịch MES" if m.get("nguon") == "lich" else "mốc mặc định"
    nguon_en = "start of the first shift per the MES calendar" if m.get("nguon") == "lich" else "default start"
    nguon_ko = "MES 근무 달력의 첫 교대 시작" if m.get("nguon") == "lich" else "기본 시작 시각"
    e = KhongThay("Bây giờ mới %s, chưa vào ca hôm nay (%s là %s) nên chưa có số serial để đếm." % (
                         m["gio_den"], nguon_vi, m["gio_tu"]),
                     "It is only %s; today's shift has not started yet (%s is %s), so there are no serials to count." % (
                         m["gio_den"], nguon_en, m["gio_tu"]),
                     "지금은 %s로 아직 오늘 교대가 시작되지 않았습니다(%s: %s). 집계할 시리얼이 없습니다." % (
                         m["gio_den"], nguon_ko, m["gio_tu"]), "chua_vao_ca")
    e.vi += _ghi_ngay_lich(m, "vi")
    e.en += _ghi_ngay_lich(m, "en")
    e.ko += _ghi_ngay_lich(m, "ko")
    return e


def _mo_cua_so(ngay: date, gio_tu: str, gio_den: str) -> Tuple[datetime, datetime]:
    def _dt(g: str) -> datetime:
        return datetime(ngay.year, ngay.month, ngay.day, int(g[:2]), int(g[3:5]), tzinfo=VN)
    return _dt(gio_tu), _dt(gio_den)


# ----------------------------------------------------------------------------- dem (ham thuan)
# Ngay + gio bat buoc, mot regex neo ^...$ (so [0-9] ASCII, khong lap long nhau);
# khong phu thuoc fromisoformat de quyet dinh dang.
_GIO_RE2 = re.compile(
    r"^([0-9]{4})-([0-9]{2})-([0-9]{2})[T ]"
    r"([0-9]{2}):([0-9]{2})(:[0-9]{2})?(\.[0-9]+)?"
    r"(Z|[+-]([0-9]{2}):?([0-9]{2}))?$"
)


def _gio_vn(v: Any) -> Optional[datetime]:
    """productionTime MES (UTC, '...Z') -> gio VN. Khong mui gio coi la UTC (MES ghi UTC)."""
    if not isinstance(v, str):
        return None
    s = v.strip()
    if not s:
        return None
    m = _GIO_RE2.match(s)
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    hh, mi = int(m.group(4)), int(m.group(5))
    sss = m.group(6)
    ss = int(sss[1:]) if sss else 0
    frac = m.group(7)
    if sss is None and frac is not None:
        return None
    fdig = frac[1:] if frac else ""
    if not (1 <= mo <= 12 and 1 <= d <= 31 and hh <= 23 and mi <= 59 and ss <= 59):
        return None
    try:
        # ngay that (29/02 ...) hay khong: de datetime quyet dinh
        datetime(y, mo, d)
    except ValueError:
        return None
    us = int((fdig[:6] + "000000")[:6]) if fdig else 0
    tz: Optional[timezone]
    z = m.group(8)
    if z is None:
        tz = timezone.utc
    elif z == "Z":
        tz = timezone.utc
    else:
        oh, om = int(m.group(9)), int(m.group(10))
        if oh > 23 or om > 59:
            return None
        off = timedelta(minutes=oh * 60 + om)
        if z[0] == "-":
            off = -off
        tz = timezone(off)
    try:
        dd = datetime(y, mo, d, hh, mi, ss, us, tzinfo=tz)
    except ValueError:
        return None
    try:
        return dd.astimezone(VN)
    except (OverflowError, ValueError):
        # nam 0001 / 9999 + lech mui gio tran khoi datetime: coi nhu gio khong doc duoc (vao bo_dong), khong lam sap dem
        return None


def _nhan(v: Any) -> str:
    """Nhan serial chuan hoa ('' = khong co nhan)."""
    if isinstance(v, bool) or v is None:
        return ""
    if isinstance(v, int):
        try:
            return str(v)
        except ValueError:
            return ""  # so nguyen > 4300 chu so: khong phai nhan
    if isinstance(v, float):
        if not math.isfinite(v):
            return ""
        if v.is_integer():
            return str(int(v))
        return str(v)
    if isinstance(v, str):
        t = "".join(c for c in v if unicodedata.category(c) not in ("Cc", "Cf"))
        return t.strip()
    return ""


def _so(v: Any) -> Optional[float]:
    try:
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    # "nan" / "inf" khong phai so luong: bo dong (tinh vao bo_dong) thay vi lam sap int() / so sanh
    return x if math.isfinite(x) else None


def dem(rows: Any, ngay: date, gio_tu: str, gio_den: str) -> Dict[str, Any]:
    """Dem trong [gio_tu, gio_den) gio VN cua `ngay`. Tra {so_serial, so_luot, co_nhan, trung, khong_nhan, manual_dong,
    manual_qty, bo_dong (khong doc duoc gio / so luong)}. serialQty == 1 -> luot SERIAL; > 1 -> MANUAL (tach rieng)."""
    t0, t1 = _mo_cua_so(ngay, gio_tu, gio_den)
    nhan, khong_nhan, so_luot, md, mq, bo = set(), 0, 0, 0, 0.0, 0
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        t = _gio_vn(r.get("productionTime"))
        if t is None:
            bo += 1
            continue
        if not (t0 <= t < t1):
            continue
        q = _so(r.get("serialQty"))
        if q is None or q <= 0:
            bo += 1
            continue
        if q == 1:
            so_luot += 1
            ma = ""
            for k in TRUONG_NHAN:
                t2 = _nhan(r.get(k))
                if t2:
                    ma = t2
                    break
            if ma:
                nhan.add(ma)
            else:
                khong_nhan += 1
        else:
            md += 1
            mq += q
    co_nhan = bool(nhan)
    return {"so_serial": len(nhan) + khong_nhan if co_nhan else so_luot, "so_luot": so_luot, "co_nhan": co_nhan,
            "trung": (so_luot - khong_nhan - len(nhan)) if co_nhan else 0, "khong_nhan": khong_nhan if co_nhan else 0,
            "manual_dong": md, "manual_qty": int(mq) if mq == int(mq) else mq, "bo_dong": bo}


# ----------------------------------------------------------------------------- cau tra loi
def soan_tra_loi(kq: Dict[str, Any], locale: Any = "vi") -> str:
    """Soan cau tra loi tu ket qua `dem` + thong tin may / khung. Chi in lai so da co trong kq."""
    L = _lang(locale)
    n, d = kq["so_serial"], kq["ngay"]
    ngay_s = "%02d/%02d/%04d" % (d.day, d.month, d.year)
    may = "%s (%s)" % (kq.get("may_ten") or kq["may_ma"], kq["may_ma"]) if kq.get("may_ten") else kq["may_ma"]
    cat = bool(kq.get("bi_cat"))
    if L == "vi":
        dong = ["%s **%d** serial lên hệ thống trên máy **%s**, từ %s đến %s ngày %s (không tính đúng %s)." % (
            "Ít nhất" if cat else "Có", n, may, kq["gio_tu"], kq["gio_den"], ngay_s, kq["gio_den"])]
        if kq.get("rong"):
            dong.append("MES không trả dòng nào cho khung giờ này (không có dòng dữ liệu), nên số 0 này có thể là chưa có dữ liệu chứ chưa chắc máy không chạy.")
        dong.append("Cách đếm: " + ("số nhãn serial khác nhau" + (" (%d lượt quét trùng nhãn chỉ tính một lần)" % kq["trung"]
                                                                  if kq["trung"] else "")
                                    if kq["co_nhan"] else
                                    "số lượt quét mỗi lượt một sản phẩm (MES không trả nhãn serial riêng nên chưa loại được lượt trùng)"))
        if kq.get("khong_nhan"):
            dong.append("Có %d lượt quét không kèm nhãn, tính mỗi lượt một serial." % kq["khong_nhan"])
        if kq["manual_dong"]:
            dong.append("Ngoài ra có %d dòng nhập tay (MANUAL) tổng %s sản phẩm, KHÔNG cộng vào số serial." % (
                kq["manual_dong"], kq["manual_qty"]))
        if cat:
            dong.append("⚠️ Dữ liệu MES bị cắt trang nên số thật có thể lớn hơn.")
        if kq.get("so_may", 1) > 1:
            dong.append("Công đoạn của máy này có %d máy; số trên là của cả công đoạn, MES không tách theo từng máy." % kq["so_may"])
        if kq.get("chua_het_khung"):
            dong.append("Khung giờ chưa kết thúc, số có thể tăng thêm.")
        if kq.get("bo_dong"):
            dong.append("Bỏ qua %d dòng thiếu giờ / số lượng hợp lệ." % kq["bo_dong"])
        dong.append("Lấy từ MES lúc %s (bộ nhớ đệm tối đa vài phút)." % kq["lay_luc"])
    elif L == "en":
        dong = ["%s **%d** serials registered on machine **%s**, %s to %s on %s (excluding exactly %s)." % (
            "At least" if cat else "There are", n, may, kq["gio_tu"], kq["gio_den"], ngay_s, kq["gio_den"])]
        if kq.get("rong"):
            dong.append("MES returned no rows at all (no data) for this window, so this 0 may mean missing data rather than an idle machine.")
        dong.append("Counting: " + ("distinct serial labels" + (" (%d repeated scans of the same label counted once)" % kq["trung"]
                                                                if kq["trung"] else "")
                                    if kq["co_nhan"] else
                                    "scans, one product each (MES returns no separate serial label, so repeats cannot be removed)"))
        if kq.get("khong_nhan"):
            dong.append("%d scans came without a label; each counted as one serial." % kq["khong_nhan"])
        if kq["manual_dong"]:
            dong.append("Also %d manual (MANUAL) rows totalling %s units, NOT added to the serial count." % (
                kq["manual_dong"], kq["manual_qty"]))
        if cat:
            dong.append("⚠️ MES data was truncated, so the true number may be higher.")
        if kq.get("so_may", 1) > 1:
            dong.append("This machine's process has %d machines; the number covers the whole process (MES does not split by machine)." % kq["so_may"])
        if kq.get("chua_het_khung"):
            dong.append("The window has not ended yet; the number may still grow.")
        if kq.get("bo_dong"):
            dong.append("Skipped %d rows without a valid time / quantity." % kq["bo_dong"])
        dong.append("Fetched from MES at %s (cached for a few minutes at most)." % kq["lay_luc"])
    else:
        dong = ["%s설비 **%s**에서 %s일 %s~%s(%s 제외) 동안 시스템에 올라간 시리얼: **%d**개." % (
            "최소 " if cat else "", may, ngay_s, kq["gio_tu"], kq["gio_den"], kq["gio_den"], n)]
        if kq.get("rong"):
            dong.append("MES가 이 시간대에 대해 행을 하나도 돌려주지 않았습니다(데이터 없음). 이 0은 설비가 멈췄다는 뜻이 아닐 수 있습니다.")
        dong.append("집계 방식: " + ("서로 다른 시리얼 라벨 수" + (" (같은 라벨의 중복 스캔 %d건은 1회로 계산)" % kq["trung"]
                                                          if kq["trung"] else "")
                                  if kq["co_nhan"] else
                                  "스캔 1회당 제품 1개 (MES가 별도 시리얼 라벨을 주지 않아 중복 제거 불가)"))
        if kq.get("khong_nhan"):
            dong.append("라벨 없는 스캔 %d건은 각각 1개로 계산했습니다." % kq["khong_nhan"])
        if kq["manual_dong"]:
            dong.append("수기 입력(MANUAL) %d행, 합계 %s개는 시리얼 수에 포함하지 않았습니다." % (kq["manual_dong"], kq["manual_qty"]))
        if cat:
            dong.append("⚠️ MES 데이터가 잘려 실제 수는 더 클 수 있습니다.")
        if kq.get("so_may", 1) > 1:
            dong.append("이 설비의 공정에는 설비가 %d대 있으며, 위 수는 공정 전체 기준입니다." % kq["so_may"])
        if kq.get("chua_het_khung"):
            dong.append("시간대가 아직 끝나지 않아 수가 늘어날 수 있습니다.")
        if kq.get("bo_dong"):
            dong.append("시간/수량이 올바르지 않은 %d행은 제외했습니다." % kq["bo_dong"])
        dong.append("MES에서 %s에 조회했습니다 (캐시는 최대 몇 분)." % kq["lay_luc"])
    dong.append(NGUON[L])
    return "\n".join(dong)


# ----------------------------------------------------------------------------- may -> cong doan
SQL_CONG_DOAN = (
    "SELECT DISTINCT ON (e.equipment_code) e.equipment_code, e.equipment_name, e.process_id, "
    "(SELECT count(DISTINCT d.equipment_code) FROM core.dim_equipment d "
    " WHERE d.factory = $1 AND d.process_id = e.process_id AND d.state = 'RUNNING') AS so_may "
    "FROM core.dim_equipment e WHERE e.factory = $1 AND e.equipment_code = $2 "
    "ORDER BY e.equipment_code, e.state IS DISTINCT FROM 'RUNNING', e.equipment_id DESC NULLS LAST"
)


async def _cong_doan(fac_api: str, ma_may: str) -> Optional[Dict[str, Any]]:
    """process_id + so may cung cong doan cua mot may (SQL tham so hoa, doc kho nhu thuc_the.nap_danh_muc_may)."""
    import asyncio

    from . import dw_reader

    async with dw_reader._ket_noi() as conn:
        rec = await asyncio.wait_for(conn.fetchrow(SQL_CONG_DOAN, fac_api, ma_may), dw_reader.COMMAND_TIMEOUT_S + 1)
    return dict(rec) if rec else None


def _process_pk(fac_api: str, process_id: Any) -> str:
    """Khoa PK cua MES co dang '<nha may>-<id>' (nhu factoryPks 'FAC01-6')."""
    return "%s-%s" % (fac_api, process_id)


async def giai_may(text: Any, fac: str) -> Dict[str, Any]:
    """Cau -> {ma, ten, process_id, so_may}. Mo ho / nhieu may -> HoiLai liet ke; khong thay -> KhongThay (goi y nha
    may khac CHI khi token co quyen o do, luat chu SP 16/10); khong co process_id -> KhongThay (khong doan).
    BAI 54 v5: khong con tham so token — nha_may_co_quyen doc khai bao (khong token nguoi hoi -> [], 0 luot MES)."""
    from app.planner import thuc_the

    from . import auth_plan
    from app.planner.factory_registry import api_code

    fac_api = api_code(fac)
    dm = await thuc_the.nap_danh_muc_may(fac)
    if not dm:
        raise KhongThay("Mình chưa đọc được danh mục máy của nhà máy này nên chưa xác định được máy. Bạn thử lại sau nhé.",
                        "I could not read this factory's machine list, so I cannot identify the machine. Please retry later.",
                        "이 공장의 설비 목록을 읽지 못해 설비를 특정할 수 없습니다. 잠시 후 다시 시도해 주세요.", "dm_rong")
    kq = thuc_the.tim_may(text, fac, dm)
    if kq["chon"] is None and kq["khong_thay"]:
        try:
            quyen = await thuc_the.nha_may_co_quyen(fac_api)
        except auth_plan.LOI_KHAI_BAO:
            raise  # BAI 54 v5: chua khai / tron / token hong khong phai "khong chung minh duoc quyen"
        except Exception as e:  # noqa: BLE001 — khong chung minh duoc quyen = khong goi y
            logger.info("[DemSerial] kiem quyen loi %s", type(e).__name__)
            quyen = []
        kq = thuc_the.tim_may(text, fac, dm, nha_may_co_quyen=quyen)
    if kq["chon"] is None:
        ds = kq["mo_ho"] or kq["nhieu"]
        if ds:
            ten = "\n".join("• **%s** — %s" % (x["ma"], x["ten"]) for x in ds[:10])
            raise HoiLai("Có nhiều máy khớp, bạn chọn một máy:\n" + ten, "Several machines match, please pick one:\n" + ten,
                         "일치하는 설비가 여러 대입니다. 하나를 선택해 주세요:\n" + ten, "nhieu_may")
        goi_y = ", ".join(kq["goi_y_nha_may"])
        raise KhongThay("Mình không thấy máy bạn nhắc trong nhà máy này." + (" Máy tên này có ở: %s." % goi_y if goi_y else ""),
                        "I cannot find the machine you mentioned in this factory." + (" A machine with this name exists in: %s." % goi_y if goi_y else ""),
                        "이 공장에서 언급하신 설비를 찾지 못했습니다." + (" 같은 이름의 설비가 있는 곳: %s." % goi_y if goi_y else ""),
                        "khong_thay_may")
    ma, ten = kq["chon"]["ma"], kq["chon"]["ten"]
    try:
        cd = await _cong_doan(fac_api, ma)
    except Exception as e:  # noqa: BLE001
        logger.warning("[DemSerial] doc cong doan loi %s", type(e).__name__)
        cd = None
    if not cd or cd.get("process_id") in (None, ""):
        raise KhongThay("Máy **%s** chưa nối được với công đoạn trong dữ liệu nên mình chưa đếm được serial." % ma,
                        "Machine **%s** is not linked to a process in the data, so I cannot count serials." % ma,
                        "설비 **%s**가 데이터에서 공정과 연결되지 않아 시리얼을 집계할 수 없습니다." % ma, "khong_process")
    return {"ma": ma, "ten": ten, "process_id": cd["process_id"], "so_may": int(cd.get("so_may") or 1)}


# ----------------------------------------------------------------------------- chay
async def chay(plan: Dict[str, Any]) -> Dict[str, Any]:
    """plan {'filters': {'factoryCode': routing}, 'args': {...}, 'text', 'locale'} (token = khai bao nguoi hoi) ->
    {'chat_text', 'rows'}. HoiLai / KhongThay -> app.py in nguyen van. MES loi -> chat_text bao loi, KHONG co so."""
    from app.planner.factory_registry import api_code

    from . import auth_plan, mes_token
    from .oee_service import SCAN_PATH, get_oee_service

    f = plan.get("filters") if isinstance(plan.get("filters"), dict) else {}
    args = plan.get("args") if isinstance(plan.get("args"), dict) else {}
    locale, text = plan.get("locale"), plan.get("text") or ""
    routing = str(f.get("factoryCode") or "").strip().upper()
    if not routing:
        raise HoiLai("Bạn muốn xem nhà máy nào?", "Which factory?", "어느 공장인가요?", "thieu_nha_may")
    # Khung gio TRUOC may / MES: thieu khung thi khong ton luot kho nao
    kiem_ngay_args(args)
    # BAI 41 SUA: nhu 4 execute — co gui token ma hong -> TokenHong, khong xuong token dich vu.
    # Gop voi B99 (S1 21/10): dat TRUOC luot lich ca vi lich_hom_nay da dung token.
    token = auth_plan.token_nguoi_hoi()  # B62y: mot luat token moi cua (hong -> TokenHong)
    svc = get_oee_service()
    khung_sang: Optional[Dict[str, Any]] = None
    if co_khung_giai_san(args):
        # B99: khung tang 1 da giai san (bat_dau / ket_thuc); bat_dau="dau_ca" -> dau ca dau tien hom nay theo lich MES
        bay_gio = gio_vn.bay_gio()
        bd, kt = args.get("bat_dau"), args.get("ket_thuc")
        if kt in (None, "") or str(kt).strip().lower() == KET_THUC_BAY_GIO:
            t_den = bay_gio.astimezone(VN)
        else:
            t_den = _doc_dt_vn(kt)
            if t_den is None:
                raise _hoi_khung_hong(kt)
        if str(bd).strip().lower() == BAT_DAU_DAU_CA:
            ngay = bay_gio.astimezone(VN).date()
            # ket_thuc ISO khac ngay hom nay -> hoi lai TRUOC luot /work-calendar/search (khong ton luot MES)
            if ngay != t_den.date():
                raise _hoi_nhieu_ngay()
            try:
                lich = await svc.lich_hom_nay(routing, ngay, token, bao_loi=True)
            except auth_plan.LOI_KHAI_BAO:
                raise  # BAI 54 v5: loi khai bao noi len, khong doi thanh "lich loi -> 06:00"
            except Exception as e:  # noqa: BLE001 — lich la phan phu: loi -> 06:00 kem ghi ro
                logger.info("[DemSerial] lich ca loi %s", type(e).__name__)
                lich = {"_loi": "mes"}
            khung_sang = moc_tu_sang(lich, ngay, bay_gio)
            logger.info("[DemSerial] dau ca: %s nguon=%s", khung_sang["gio_tu"], khung_sang["nguon"])
            if khung_sang["chua_vao_ca"]:
                raise chua_vao_ca(khung_sang)
            gio_tu = khung_sang["gio_tu"]
        else:
            t_tu = _doc_dt_vn(bd)
            if t_tu is None:
                raise _hoi_khung_hong(bd)
            ngay, gio_tu = t_tu.date(), t_tu.strftime("%H:%M")
        if t_den.date() != ngay:
            raise _hoi_nhieu_ngay()
        gio_den = t_den.strftime("%H:%M")
        if khung_sang:
            khung_sang["gio_den"] = gio_den
        if gio_den <= gio_tu:
            raise HoiLai("Giờ kết thúc phải sau giờ bắt đầu trong cùng một ngày. Bạn cho lại khung giờ nhé.",
                         "The end time must be after the start time within the same day. Please give the window again.",
                         "종료 시각은 같은 날 시작 시각보다 늦어야 합니다. 시간대를 다시 알려 주세요.", "khung_dao")
    else:
        ngay, gio_tu, gio_den = doc_khung_gio(text, args)
    t0, t1 = _mo_cua_so(ngay, gio_tu, gio_den)
    bay_gio = gio_vn.bay_gio()
    if t0 >= bay_gio:
        raise KhongThay("Khung giờ %s–%s ngày %s chưa tới nên chưa có dữ liệu." % (gio_tu, gio_den, ngay.strftime("%d/%m/%Y")),
                        "The window %s-%s on %s has not started yet, so there is no data." % (gio_tu, gio_den, ngay.isoformat()),
                        "%s %s~%s 시간대는 아직 시작되지 않아 데이터가 없습니다." % (ngay.isoformat(), gio_tu, gio_den), "tuong_lai")
    may = await giai_may(text, routing)
    fac_api = api_code(routing)
    fdef = (getattr(svc, "_defaults", {}) or {}).get(routing) or {}
    d_from = ngay - timedelta(days=1) if int(gio_tu[:2]) < MOC_NGAY_SX_GIO else ngay
    params = {"factoryCode": fac_api, "factoryPks": fdef.get("factoryPks") or "%s-6" % fac_api,
              "from": d_from.isoformat(), "to": ngay.isoformat(), "displayType": "actual",
              "processPks": _process_pk(fac_api, may["process_id"])}
    loi = {"vi": "Không lấy được dữ liệu từ MES nên mình chưa đếm được serial, không đưa số.",
           "en": "I could not get data from MES, so no serial count is given.",
           "ko": "MES에서 데이터를 가져오지 못해 시리얼 수를 제공하지 않습니다."}
    try:
        items = await svc._fetch_all(routing, SCAN_PATH, params, token)
    except auth_plan.LOI_KHAI_BAO:
        raise  # BAI 54 v5: chua khai / tron / token hong khong phai "MES loi / khong co so" (dung TRUOC MesAuthError)
    except MesAuthError as e:
        if la_loi_token(e):  # B62d: token het han/hong -> nem lai (app.py gan nhan); 403 giu cach cu
            raise
        return {"chat_text": _ngon(locale, "Tài khoản hiện tại chưa có quyền xem kết quả sản xuất (MES từ chối) nên mình không đếm được serial, không đưa số.",
                                   "Your account has no permission to view production results (MES refused), so no serial count is given.",
                                   "현재 계정에는 생산 실적 조회 권한이 없어(MES 거부) 시리얼 수를 제공하지 않습니다."), "rows": []}
    except Exception as e:  # noqa: BLE001 — 5xx / mang: khong co so
        logger.warning("[DemSerial] MES loi %s", type(e).__name__)
        return {"chat_text": loi[_lang(locale)], "rows": []}
    # MES khong loc duoc theo processPks (tra nhieu cong doan) -> khong the dem cho MOT may: khong dua so
    qs = {str(r.get("process")) for r in items if isinstance(r, dict) and r.get("process")}
    if len(qs) > 1:
        logger.warning("[DemSerial] processPks khong loc: %d cong doan", len(qs))
        return {"chat_text": loi[_lang(locale)], "rows": []}
    kq = dem(items, ngay, gio_tu, gio_den)
    kq.update(may_ma=may["ma"], may_ten=may["ten"], so_may=may["so_may"], ngay=ngay, gio_tu=gio_tu, gio_den=gio_den,
              bi_cat=bool(getattr(items, "truncated", 0)), rong=not items, chua_het_khung=t1 > bay_gio,
              lay_luc=bay_gio.strftime("%H:%M"))
    chat = soan_tra_loi(kq, locale)
    if khung_sang:
        chat = mo_ta_khung_sang(khung_sang, locale) + "\n" + chat
    return {"chat_text": chat,
            "rows": [{"may": may["ma"], "ngay": ngay.isoformat(), "gio_tu": gio_tu, "gio_den": gio_den,
                      "so_serial": kq["so_serial"], "so_luot": kq["so_luot"], "manual_dong": kq["manual_dong"],
                      "manual_qty": kq["manual_qty"]}]}
