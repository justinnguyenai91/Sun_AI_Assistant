# -*- coding: utf-8 -*-
"""B70a — cau co NEU CA LAM VIEC (ca dem, ca 1, night shift, 야간, 교대...) hay khong.

Vi sao can: Sun chua loc duoc so theo khung ca (luat H59: khung ca lay tu lich dang ky ca cua line ngay do —
phan 2 cua B70). Bo doc thoi gian chi doc phan NGAY ("ca dem hom qua" -> hom qua) nen cong cu tra SO CA NGAY
cho cau hoi mot ca: sai im lang (MUSE-Q3 0012, 0061, 0093, 0107, 0120, 0388, 0395). app.py dung module nay de
CHAN: cau neu ca ma chua tach duoc -> hoi lai, khong tra so.

Hai lop:
  CA_CU_THE    — mot ca / mot khoanh ca cu the: "ca đêm", "ca 2", "night shift", "야간", "1조", "giao ca",
                 "3 ca gần nhất". Chua co duong tra loi -> luon chan.
  CHIA_THEO_CA — chia so theo ca: "theo ca", "từng ca", "by shift", "교대별". Cong cu nao co chieu shift
                 (tools.yaml) thi tra dung so tung ca -> app.py chi chan khi ke hoach cuoi KHONG co chieu shift.

Nguyen tac: KHONG CHAC thi tinh la ca (hoi lai thua an toan hon so sai). Ngoai le co ly do du lieu:
  - "ca" phai la tu rieng, KHONG DAU: "các", "cá", "cà", "cả" la tu khac. Cau go khong dau thi "ca ngay" co the
    la "cả ngày" -> van tinh la ca (khong phan biet duoc).
  - "ca hai / ca ba" KHONG tinh: bo cau MUSE-Q3 co 9 cau "ca hai nha may" (= cả hai) — ca thu hai nguoi ta viet "ca 2".
  - Ma line / may: chu HOA dinh so ("CA01", "CA3", "CAS01-110") la ma, khong phai ca. "ca3" chu thuong = ca 3.
  - "shift" dong tu ("shift the plan to next week", "shift by 2 days") khong tinh; "shift" danh tu con lai tinh.
  - "주간" = ban ngay HOAC hang tuan: chi bo khi chac la tuan ("2주간", "주간 보고", "주간 평균"...).
Chi dung stdlib. Dau vao khong phai chuoi -> None, khong nem loi.
"""
import re
import unicodedata
from typing import Optional

CA_CU_THE = "ca_cu_the"
CHIA_THEO_CA = "chia_theo_ca"

_KHONG_DAU = {"đ": "d"}
# Ky tu vo hinh hay dinh khi copy (ZWSP, ZWNJ, ZWJ, WJ, BOM, soft hyphen) -> bo; trang la (NBSP, tab, xuong dong) -> " "
_AN = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"), None)


def _goc(c: str) -> str:
    if c in _KHONG_DAU:
        return _KHONG_DAU[c]
    return "".join(x for x in unicodedata.normalize("NFD", c) if not unicodedata.combining(x))


def _cum(cau: str) -> str:
    """Cum co dau -> regex nhan ban co dau VA khong dau tung ky tu ("đêm" -> [đd][êe]m). Khong bo dau ca cau roi so:
    "cả" bo dau thanh "ca" -> "cả ngày" (ca ngay hom) bi nhan nham la ca ngay."""
    out = []
    for w in cau.split():
        p = []
        for c in w:
            g = _goc(c)
            p.append(re.escape(c) if g == c else "[%s%s]" % (c, g))
        out.append("".join(p))
    return r"\s{1,3}".join(out)


def _nhom(cums) -> str:
    return "(?:%s)" % "|".join(_cum(c) for c in cums)


_B = r"(?<![\w])"      # ranh gioi tu Unicode: "các" / "cascade" / "CAS01" khong khop "ca"
_E = r"(?![\w])"
_CA = _B + r"ca"       # "ca" luon khong dau (chu thuong hoa truoc khi so)

# ---- tieng Viet
# Tu dung SAU "ca" -> mot ca cu the. So / chu cai / so La Ma de rieng (khong qua _cum).
# "ca một / hai / ba" khong tinh: bo dau trung "cả một tháng", "cả hai nhà máy". "ca làm / ca kíp" la noi chung -> lop chia.
_SAU_CA = _nhom(["đêm", "ngày", "sáng", "chiều", "tối", "khuya", "trưa", "trực", "này", "trước", "trc",
                 "sau", "hiện tại", "vừa rồi", "kế tiếp", "tiếp theo"])
# Sau "trong ca" / "3 ca": don vi thoi gian / so luong -> la "cả" go khong dau ("trong ca thang", "thang 9 ca hai").
# Tu thoi gian chi loai ban KHONG DAU: nguoi go "hôm" co dau thi da go "cả" co dau -> "trong ca hôm qua" la ca.
_KHONG_SAU = (r"(?!\s{1,3}(?:thang|tuan|nam|quy|ngay|hom|ky|" + _nhom(["nhà", "hai", "ba", "line", "lô"])[3:-1]
              + r")" + _E + r")")
_VI_CU_THE = re.compile(
    _CA + r"\s{1,3}(?:" + _SAU_CA + r"|0?[1-4]|[a-d]|i{1,3}|iv)" + _E
    # "giao ca", "trong ca", "3 ca gần nhất": tu dung TRUOC "ca". "trong/đầu/giữa ca" bo dau trung "trong cả tháng"
    # -> loai khi ngay sau la don vi thoi gian / so luong ("cả tuần", "cả hai", "cả nhà máy").
    + r"|" + _B + _nhom(["đổi", "giao", "chuyển", "nhận", "tăng", "bàn giao"]) + r"\s{1,3}ca" + _E
    + r"|" + _B + _nhom(["trong", "đầu", "giữa", "cuối", "hết"]) + r"\s{1,3}ca" + _E + _KHONG_SAU
    + r"|(?<![\w.,/:])\d{1,2}\s{0,2}ca" + _E + _KHONG_SAU
    + r"|" + _B + _cum("lịch ca") + _E + r"(?!\s{1,3}" + _nhom(["tháng", "tuần", "năm"]) + _E + r")",
    re.IGNORECASE)
_VI_THEO_CA = re.compile(
    _B + _nhom(["theo", "mỗi", "từng", "các", "mọi", "giữa các"]) + r"\s{1,3}ca" + _E
    # "theo cả line và model" / "các cả hai" go khong dau -> khong phai ca
    + r"(?!\s{1,3}" + _nhom(["line", "model", "máy", "nhà", "hai", "ba", "lô"]) + _E + r")"
    + r"|" + _B + _nhom(["ca làm", "ca kíp"]) + _E,
    re.IGNORECASE)
# "ca1".."ca4" dinh so: chu thuong = ca; "CA1" chu hoa = ma line / may. Xet tren cau GOC (giu hoa thuong).
_CA_DINH_SO = re.compile(r"(?<![\w-])(ca)([1-4])(?![\w-])", re.IGNORECASE)
# "line CA 1" (ma co khoang trang, chu hoa) — chi bo khi co tu loai doi tuong dung truoc
# hoac "CA 01" chu hoa + so co so 0 dau (ca thi viet "ca 1", khong ai viet "ca 01" chu hoa)
_MA_CO_CACH = re.compile(r"(?:line|máy|may|machine|equipment|thiết bị|thiet bi|라인|설비)\s{1,3}CA\s{1,3}\d"
                         r"|(?<![\w])CA\s{1,3}0\d")

# ---- tieng Anh
_EN_TRUOC = (r"night|day|morning|afternoon|evening|graveyard|swing|early|late|first|second|third|1st|2nd|3rd|"
             r"current|previous|prior|last|next|this|that|same|which|whole|full|overtime|a|b|c|one|my|our")
_EN_THEO = re.compile(r"\b(?:per|by|each|every|all|across|between)\s{1,3}shifts?\b|\bshift[-\s]?wise\b|\bshifts\b")
_EN_CU_THE = re.compile(
    r"\b(?:" + _EN_TRUOC + r")[-\s]{1,3}shifts?\b|\b(?:night|day)shifts?\b"
    r"|\bshifts?\s{0,2}(?:[1-4]|[abc]|i{1,3})\b")
_EN_SHIFT = re.compile(r"\bshifts?\b")
# "shift" dong tu: dung sau to/please/can you... hoac theo sau la tan ngu / huong / "by <so>"
_EN_DONG_TU = re.compile(
    r"\b(?:to|please|pls|can\s+you|could\s+you|let'?s|let\s+us|need\s+to|want\s+to|will|should|must|don'?t)"
    r"\s{1,3}shift\b"
    r"|\bshift\s{1,3}(?:the|this|that|these|those|it|them|my|our|your|all|forward|back|backward|earlier|later)\b"
    r"|\bshift\s{1,3}(?:by|to|from)\s{1,3}(?:\d|next|last|tomorrow|monday|tuesday|wednesday|thursday|friday)")

# ---- tieng Han
_KO_THEO = re.compile(r"교대\s?(?:별|마다)|조별|근무조\s?별")
_KO_CU_THE = re.compile(r"야간|교대(?!\s?(?:별|마다))|근무조(?!\s?별)|(?:주간|오전|오후|새벽|심야)\s?조(?![가-힣])")
_KO_TRO = r"(?:에서|에|의|는|은|가|이|별|만|로|와|과|랑|도|부터|까지)"
_KO_SO_CHU = re.compile(r"(?<![\w.,])([1-4]|[a-d])\s?조")          # 1조 / a조 (cau da chu thuong)
_KO_TIEN = re.compile(r"\s{0,2}(?:원|달러|억|천억|위안|엔|규모)")      # "1조 원" = nghin ty, khong phai to ca
_KO_JUGAN = re.compile(r"주간")
_KO_TUAN_SAU = re.compile(
    r"\s{0,2}(?:보고|리포트|평균|추이|단위|별|계획|회의|합계|누적|동향|일정|요약|트렌드|브리핑|report|평균치|통계)")
_KO_TUAN_TRUOC = re.compile(r"(?:\d|한|두|세|네|몇|이번|지난|다음|금|전)\s{0,2}$")


def _chuan(text: str) -> str:
    # NFKC: chu toan kho ("ｃａ đêm", go tu ban phim CJK) ve chu thuong; chu Viet / Han giu nguyen nhu NFC
    t = unicodedata.normalize("NFKC", text).translate(_AN)
    return re.sub(r"\s", " ", t)


def _ko_so_chu(low: str) -> bool:
    for m in _KO_SO_CHU.finditer(low):
        sau = low[m.end():m.end() + 6]
        if _KO_TIEN.match(sau):
            continue
        if not sau or not ("가" <= sau[0] <= "힣"):
            return True
        tro = re.match(_KO_TRO + r"(?![가-힣])", sau)
        if tro:
            return True
    return False


def _ko_jugan(low: str) -> bool:
    """주간 = ca ngay, tru khi chac la 'tuan' (2주간, 이번 주간, 주간 보고 / 평균...)."""
    for m in _KO_JUGAN.finditer(low):
        if _KO_TUAN_TRUOC.search(low[max(0, m.start() - 6):m.start()]):
            continue
        if _KO_TUAN_SAU.match(low[m.end():m.end() + 8]):
            continue
        return True
    return False


def _vi_dinh_so(goc: str) -> bool:
    for m in _CA_DINH_SO.finditer(goc):
        if m.group(1) != "CA":      # CA1 chu hoa = ma; ca1 / Ca1 = ca
            return True
    return False


def loai_ca(text) -> Optional[str]:
    """CA_CU_THE / CHIA_THEO_CA / None. Cau vua co ca cu the vua chia theo ca -> CA_CU_THE (chat hon)."""
    if not isinstance(text, str) or not text.strip():
        return None
    goc = _chuan(text)
    low = goc.lower()
    cu_the = False
    m = _VI_CU_THE.search(low)
    while m is not None:
        # "line CA 1" -> ma line co khoang trang, bo dung lan khop do
        if re.match(r"ca\s{1,3}\d", m.group(0), re.IGNORECASE) and _MA_CO_CACH.search(goc[max(0, m.start() - 16):m.end()]):
            m = _VI_CU_THE.search(low, m.end())
            continue
        cu_the = True
        break
    if not cu_the:
        cu_the = (_vi_dinh_so(goc) or bool(_EN_CU_THE.search(low)) or bool(_KO_CU_THE.search(low))
                  or _ko_so_chu(low) or _ko_jugan(low))
    if not cu_the and _EN_SHIFT.search(low) and not _EN_THEO.search(low) and not _EN_DONG_TU.search(low):
        cu_the = True        # "shift" danh tu khong ro loai ("output of the shift") -> khong chac thi tinh
    if cu_the:
        return CA_CU_THE
    if _VI_THEO_CA.search(low) or _EN_THEO.search(low) or _KO_THEO.search(low):
        return CHIA_THEO_CA
    return None


def co_neu_ca(text) -> bool:
    return loai_ca(text) is not None


# Ca DANG CHAY ma phep du bao cuoi ca (B65-3, lich_ca.py) tu tinh theo lich ca: "cuối ca", "ca này", "end of shift".
_CA_HIEN_TAI = re.compile(
    _B + _nhom(["cuối", "hết"]) + r"\s{1,3}ca" + _E
    + r"|" + _CA + r"\s{1,3}" + _nhom(["này", "hiện tại", "đang chạy"]) + _E
    + r"|\b(?:end\s+of\s+(?:the\s+|this\s+)?|this\s+|current\s+)shift\b",
    re.IGNORECASE)


# Tu DU BAO ro rang: "cuối ca" mot minh khong du ("sản lượng cuối ca hôm qua" la so da qua, khong phai du bao)
_DU_BAO = re.compile(
    _B + _nhom(["dự báo", "ước tính", "dự kiến"]) + _E
    + r"|" + _B + _nhom(["đến", "tới"]) + r"\s{1,3}" + _nhom(["cuối", "hết"]) + r"\s{1,3}ca" + _E
    + r"|\b(?:forecast\w*|project(?:ed|ion)?|by\s+(?:the\s+)?end\s+of\s+(?:the\s+|this\s+)?shift)\b",
    re.IGNORECASE)


def chi_ca_hien_tai(text) -> bool:
    """Cau DU BAO va moi lan nhac ca deu la ca DANG CHAY (bo cac cum do di thi khong con dau hieu ca). Nguoi goi
    van phai hoi tang phep tinh (phep_tinh.la_du_bao_ca) — "dự báo sản lượng ca đêm" khong phai ca dang chay."""
    if not isinstance(text, str):
        return False
    t = _chuan(text)
    if not _CA_HIEN_TAI.search(t) or not _DU_BAO.search(t):
        return False
    return loai_ca(_CA_HIEN_TAI.sub(" ", t)) is None


def cau_huong_dan(locale: str = "vi") -> str:
    """Cau hoi lai co huong dan (co dinh, khong qua LLM). Khong noi so cua ca nao — chi chi cach hoi."""
    lc = str(locale or "vi").lower()
    if lc.startswith("ko"):
        return ("Sun은 아직 교대(근무조)별로 수치를 나누지 못해서, 하루 전체 수치로 대신 답하지 않습니다.\n"
                "• 시간대로 물어봐 주세요. 예: *어제 22시부터 오늘 6시까지*\n"
                "• 또는 하루 단위로 물어봐 주세요. 예: *어제 생산량*")
    if lc.startswith("en"):
        return ("Sun cannot split figures by shift yet, so it will not give whole-day figures in place of a shift.\n"
                "• Ask by time window, e.g. *from 22:00 yesterday to 06:00 today*\n"
                "• Or ask for the whole day, e.g. *output yesterday*")
    return ("Sun chưa tách được số theo ca, nên không trả số cả ngày thay cho ca.\n"
            "• Anh/chị hỏi theo khung giờ, ví dụ *từ 22h hôm qua đến 6h sáng nay*\n"
            "• Hoặc hỏi số cả ngày, ví dụ *sản lượng hôm qua*")
