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
Chi dung stdlib (+ tro tu Han tu ontology.khung.tro_tu_han qua hieu_cau, BAI 45). Dau vao khong phai chuoi -> None,
khong nem loi.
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
                 "sau", "hiện tại", "vừa rồi", "kế tiếp", "tiếp theo",
                 # B70a v2: tro mot ca ("ca đó thì sao", "ca ấy") van la mot ca cu the
                 "đó", "kia", "ấy"])
# "ca thứ 2 / thứ ba": chi khi sau "thứ" la so thu tu — "ca thu muc / ca thu tu" go khong dau la "cả thư mục / thứ tự"
_CA_THU = _cum("thứ") + r"\s{1,3}(?:\d|" + _nhom(["hai", "ba", "nhất"]) + r"|tư)" + _E
# Gio tu do / ca dinh gio: "ca 8h tối", "ca 22:00" (so 5-24 khong qua nhanh 0?[1-4] vi vuong _E sau so)
_CA_GIO = r"\d{1,2}\s{0,2}(?:h|g|gi[ờo]|:\d{2})(?![^\W\d_])"
# "ca hôm qua / hôm nay" chi tinh ban CO DAU: go khong dau "ca hom qua" thuong la "cả hôm qua"
_CA_HQ = r"h[ôố]m\s{1,3}(?:qua|nay|kia|trước)"
# "ca sản xuất đêm", "ca làm việc 2": ten chung cua ca + ten ca -> mot ca cu the (khong phai chia theo ca)
_CA_TEN_CHUNG = _nhom(["sản xuất", "làm việc", "làm", "kíp"]) + r"\s{1,3}(?:" + _SAU_CA + r"|0?[1-4]|[a-d])" + _E
# Sau "trong ca" / "3 ca": don vi thoi gian / so luong -> la "cả" go khong dau ("trong ca thang", "thang 9 ca hai").
# Tu thoi gian chi loai ban KHONG DAU: nguoi go "hôm" co dau thi da go "cả" co dau -> "trong ca hôm qua" la ca.
_DV_KY_KD = r"thang|tuan|nam|quy|ngay|hom|ky"
_KHONG_SAU = (r"(?!\s{1,3}(?:" + _DV_KY_KD + "|" + _nhom(["nhà", "hai", "ba", "line", "lô"])[3:-1]
              + r")" + _E + r")")
# "ca cuối / ca đầu" = mot ca; ban khong dau "ca cuoi tuan / ca dau thang" la "cả cuối tuần" -> bo khi sau la don vi ky.
# ("ca cuối line MO01" van la ca: chi loai don vi ky, khong loai "line / nhà / hai" nhu _KHONG_SAU)
_SAU_CA_KY = _nhom(["cuối", "đầu"]) + _E + r"(?!\s{1,3}(?:" + _DV_KY_KD + r")" + _E + r")"
# "theo / mỗi / từng / các / mọi ca hôm qua", "mỗi ca 8h": chia theo ca hoac do dai ca, khong phai mot ca -> lop chia
_KHONG_TRUOC_CHIA = "".join(r"(?<!%s\s)" % w for w in ("theo", "mỗi", "moi", "từng", "tung", "các", "cac", "mọi"))
_VI_CU_THE = re.compile(
    _CA + r"\s{1,3}(?:" + _SAU_CA + r"|0?[1-4]|[a-d]|i{1,3}|iv)" + _E
    + r"|" + _CA + r"\s{1,3}(?:" + _SAU_CA_KY + r"|" + _CA_TEN_CHUNG + r"|" + _CA_THU + r")"
    + r"|" + _KHONG_TRUOC_CHIA + _CA + r"\s{1,3}(?:" + _CA_GIO + r"|" + _CA_HQ + r")"
    # "giao ca", "trong ca", "3 ca gần nhất": tu dung TRUOC "ca". "trong/đầu/giữa ca" bo dau trung "trong cả tháng"
    # -> loai khi ngay sau la don vi thoi gian / so luong ("cả tuần", "cả hai", "cả nhà máy").
    + r"|" + _B + _nhom(["đổi", "giao", "chuyển", "nhận", "tăng", "bàn giao"]) + r"\s{1,3}ca" + _E
    + r"|" + _B + _nhom(["trong", "đầu", "giữa", "cuối", "hết"]) + r"\s{1,3}ca" + _E + _KHONG_SAU
    + r"|(?<![\w.,/:])\d{1,2}\s{0,2}ca" + _E + _KHONG_SAU
    + r"|" + _B + _cum("lịch ca") + _E + r"(?!\s{1,3}" + _nhom(["tháng", "tuần", "năm"]) + _E + r")",
    re.IGNORECASE)
_VI_THEO_CA = re.compile(
    # B70a v2: "ca nào cao nhất" = so sanh GIUA cac ca -> can so tung ca (cong cu co chieu shift / bang da chia ca)
    _CA + r"\s{1,3}" + _cum("nào") + _E + r"|"
    + _B + _nhom(["theo", "mỗi", "từng", "các", "mọi", "giữa các"]) + r"\s{1,3}ca" + _E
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
             r"current|previous|prior|last|next|this|that|same|whole|full|overtime|a|b|c|one|my|our")
# B70a v3: "which shift" cung lop voi "ca nào" (so sanh giua cac ca / hoi thuoc tinh) — truoc day nam trong _EN_TRUOC
# nen luon thanh ca cu the va chan ca cau co chieu shift lan cau truy vet "which machine and which shift produced lot X"
_EN_THEO = re.compile(r"\b(?:per|by|each|every|all|across|between|which)\s{1,3}shifts?\b|\bshift[-\s]?wise\b"
                      r"|\bshifts\b")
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
_KO_THEO = re.compile(r"교대\s?(?:별|마다)|조별|근무조\s?별|어느\s?(?:교대|근무조)")
# "어느 교대" = "ca nào" -> lop chia (khong phai mot ca cu the)
_KO_CU_THE = re.compile(r"야간|야근|(?<!어느)(?<!어느\s)교대(?!\s?(?:별|마다))|(?<!어느)(?<!어느\s)근무조(?!\s?별)|(?:주간|오전|오후|새벽|심야)\s?조(?![가-힣])")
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


def _ko_tro() -> str:
    """Duoi hop le sau "1조": chuoi tro tu (BAI 45: MOT nguon ontology.khung.tro_tu_han, truoc day danh sach rieng o
    day) + hau to "별" ("1조별" = theo to 1; la hau to, khong phai tro tu nen khong nam trong tro_tu_han)."""
    from app.planner.hieu_cau import tro_tu_han_nhom
    return r"(?:별)?" + tro_tu_han_nhom()


def _ko_so_chu(low: str) -> bool:
    for m in _KO_SO_CHU.finditer(low):
        sau = low[m.end():m.end() + 6]
        if _KO_TIEN.match(sau):
            continue
        if not sau or not ("가" <= sau[0] <= "힣"):
            return True
        tro = re.match(_ko_tro() + r"(?![가-힣])", sau)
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


# B70a v3: "ca nào" hoi nhu THUOC TINH cua lo / serial / lenh (truy vet: "lô LOT9 chạy máy nào, ca nào?") khong phai
# chia so theo ca -> app.py khong chan ca_chua_tach, de roi ve duong san co (truy vet / chua co du lieu serial). Chan
# nham thi cau truy vet (eval D16 / QA-01) nhan cau "chua tach theo ca" sai chu de.
_CA_NAO = re.compile(_CA + r"\s{1,3}" + _cum("nào") + _E + r"|\bwhich\s{1,3}shifts?\b|어느\s?(?:교대|근무조)",
                     re.IGNORECASE)
_TRUY_VET = re.compile(
    _B + _cum("lô") + r"\s{1,3}(?:" + _nhom(["vật tư", "nào", "hàng"]) + r"|[\w-]{0,20}\d)"
    + r"|" + _B + _nhom(["dùng lô", "máy nào", "ai trực", "truy vết", "số seri"]) + _E
    + r"|" + _B + _cum("lệnh") + r"\s{1,3}(?:" + _cum("sản xuất") + r"\s{1,3})?[\w-]{0,20}\d"
    + r"|\b(?:lots?|po|wo)\s{0,2}[-#:]?\s{0,2}[\w-]{0,20}\d|\b(?:serial|seri)s?\b|\bs/?n\s{0,2}[-#:]?\s{0,2}[\w-]{0,20}\d"
    + r"|\bwhich\s{1,3}(?:machine|equipment|lot|serial|operator|line)s?\b|\bwork\s{1,3}orders?\b|\btrac(?:e|ing)\b"
    + r"|로트|시리얼|어느\s?설비",
    re.IGNORECASE)
# Co so sanh / xep hang ("ca nào cao nhất", "tụt ở ca nào", "which shift had the most") -> can so tung ca -> van chan.
# Danh sach rong tay: thua chu so sanh chi lam mat mien (chan = an toan), thieu thi tra so ca ngay.
_SO_SANH = re.compile(
    _B + _nhom(["cao", "thấp", "tệ", "tốt", "nhiều", "ít", "lâu", "nhất", "tụt", "giảm", "tăng", "kém", "hơn", "xấu",
                "so với", "mạnh", "yếu", "chậm", "nhanh", "vượt", "đứng đầu", "xếp hạng",
                # B70a v3 (S1): hoi CHI SO theo ca ("ca nào lỗi", "ca nào sản lượng bao nhiêu") cung la chia theo ca
                "lỗi", "sản lượng", "năng suất", "bao nhiêu"]) + _E
    + r"|\b(?:best|worst|most|least|highest|lowest|top|more|less|higher|lower|better|worse|drop\w*|fell|fall\w*"
    + r"|decreas\w*|increas\w*|declin\w*|compar\w*|vs"
    + r"|fewe(?:r|st)|bigge(?:r|st)|larg(?:er|est)|smalle(?:r|st)|slow\w*|fast\w*|beat\w*|max\w*|min|minimum"
    + r"|rank\w*|exceed\w*|defect\w*|output|yield|ng|how\s{1,3}(?:many|much))\b"
    + r"|가장|제일|최고|최저|많|적|높|낮|떨어|감소|증가|불량|생산량|빠르|느리",
    re.IGNORECASE)


def hoi_ca_truy_vet(text) -> bool:
    """Cau hoi "ca nào / which shift" la thuoc tinh cua doi tuong truy vet (lo / serial / lenh / may nao), KHONG co tu
    so sanh, va bo cum "ca nào" di thi khong con dau hieu ca nao khac (con "ca đêm" -> van la ca cu the -> chan)."""
    if not isinstance(text, str) or not text.strip():
        return False
    goc = _chuan(text)
    low = goc.lower()
    if not _CA_NAO.search(low) or not _TRUY_VET.search(low) or _SO_SANH.search(low):
        return False
    # Thay bang khoang trang cung do dai: loai_ca dung chi so vi tri tren ban goc (ma line "CA 1")
    return loai_ca(_CA_NAO.sub(lambda m: " " * len(m.group(0)), goc)) is None


# Ca DANG CHAY ma phep du bao cuoi ca (B65-3, lich_ca.py) tu tinh theo lich ca: "cuối ca", "ca này", "end of shift".
# "cuối ca đêm / cuối ca 2 / hết ca A": ca CO TEN thi khong chac la ca dang chay -> khong khop o day (cau con dau hieu
# ca sau khi bo cum -> chan). "cuối ca hôm nay" giu: "hôm" khong phai ten ca.
_TEN_CA_SAU = (r"(?!\s{1,3}(?:" + _SAU_CA + r"|" + _nhom(["cuối", "đầu", "sản xuất", "làm", "kíp", "thứ"])
               + r"|0?[1-4]|[a-d]|i{1,3}|iv|\d{1,2}\s{0,2}(?:h|g|gi[ờo]|:\d{2}))" + _E + r")")
_CA_HIEN_TAI = re.compile(
    _B + _nhom(["cuối", "hết"]) + r"\s{1,3}ca" + _E + _TEN_CA_SAU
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


# B70a v2: khung GIO trong cau ("từ 22h hôm qua đến 6h sáng nay", "22:00 yesterday to 06:00 today", "22시부터 6시까지").
# Bo doc thoi gian chi ra ngay va ontology khung_gio chi khop hai moc gio LIEN nhau -> moc vat ngay lot thanh so CA
# NGAY. Day chi NHAN BIET de chan (khong doc moc): doc that su la viec B70b. Hai moc gio + tu noi khoang, cach nhau
# toi da vai tu ("hôm qua", "yesterday"). Xet tren chu thuong bo dau.
_GIO = r"(?<![\w.,/:])\d{1,2}\s{0,2}(?:h(?:\s{0,2}\d{2})?|g|gio(?:\s{0,2}\d{2})?|:\d{2}|시|am|pm)(?![a-z0-9])"
# B70a v3: moc gio TRAN (0-24, co the :mm da nam trong _GIO) — chi duoc o MOT dau, dau kia phai co don vi: "7-9h",
# "7:30~9", "7-9am". Hai dau tran ("15-20", "ca 1 - ca 2") khong phai khung gio.
# So tran ngay sau ten doi tuong ("line 2 - 3h", "ca 1 - 2h") la ma / so thu tu; ngay truoc don vi dem / ky
# ("3h - 2 lần", "7h - 9 ngày") la so luong -> khong phai moc gio.
_GIO_TRAN = (r"".join(r"(?<!%s\s)" % w for w in ("line", "ca", "may", "lo", "lot", "thu", "so", "no"))
             + r"(?<![\w.,/:#])(?:[01]?\d|2[0-4])(?![\w.,/:%])"
             + r"(?!\s{0,2}(?:ngay|thang|tuan|nam|lan|cai|ca|line|phut|days?|weeks?|months?|times?|pcs)(?![a-z]))")
# Moi bien the gach noi (en / em dash, figure dash U+2012, dau tru U+2212), khong chi "-"
def _xay_noi(dau_noi: str) -> str:
    return (r"(?:(?<![a-z])(?:den|toi|to|until|till|through|thru)(?![a-z])|[" + dau_noi + r"]|부터|에서)")


# B65-8c: dau noi gom ca "~" va "～" (toan kho); "에서" (7시에서 9시) la tu noi cua tieng Han
_DAU_NOI = "-‒–—−~～"
_NOI = _xay_noi(_DAU_NOI)
# Khoang giua moc va tu noi duoc chua chu so (ngay kem moc: "7h ngày 15/10/2026 đến 9h ngày 16/10/2026") — luong tu co
# can tren, khong long nhau -> khong ReDoS. Gioi han do dai giu cau "8h hôm qua ... đến 10 cái" xa nhau khong khop.
_GIUA = r"[^\n]{0,30}?"


def _xay_khung_gio(noi: str):
    return re.compile(
        _GIO + _GIUA + noi + _GIUA + _GIO
        # Mot dau tran: hai moc phai sat nhau — "dừng 3h hôm qua - 2 lần" (gio + "- so" o xa) khong phai khung
        + r"|" + _GIO + r"\s{0,3}" + noi + r"\s{0,3}" + _GIO_TRAN
        + r"|" + _GIO_TRAN + r"\s{0,3}" + noi + r"\s{0,3}" + _GIO)


_KHUNG_GIO = _xay_khung_gio(_NOI)

# B65-8c: ba lop khung gio ma _KHUNG_GIO (can moc co don vi) bo sot. Van chi NHAN BIET de hoi lai, khong doc gio.
# (1) en "between 7 and 9 am", "from 7 to 9 yesterday": hai dau co the tran, nhung phai co am/pm/o'clock/h HOAC mot tu
#     chi ngay-gio ngay canh ("yesterday", "today", "tonight", "this morning"...). "from 7 to 9 October" (khoang NGAY),
#     "between 7 and 9 lines", "top 7 to 9" khong co tin hieu do -> khong chan.
_SO_H = r"(?:[01]?\d|2[0-4])"
_SO_G = _SO_H + r"(?::[0-5]\d)?"
_DV_G = r"(?:am|pm|a\.m\.|p\.m\.|h|o'?clock)"
_KHUNG_EN = re.compile(
    r"(?<![\w.,/:#-])(?:between|from)\s{1,3}(" + _SO_G + r")\s{0,2}(" + _DV_G + r")?(?![a-z0-9])\s{1,3}"
    r"(?:and|to|until|till|through)\s{1,3}(" + _SO_G + r")\s{0,2}(" + _DV_G + r")?(?![a-z0-9:/%]|[.,]\d)")
_NGAY_GIO_EN = re.compile(r"\b(?:yesterday|today|tonight|tomorrow|last\s+night|this\s+(?:morning|afternoon|evening))\b")
# Tu ngay-gio phai SAT khung ("... 7 to 9 yesterday" / "yesterday from 7 to 9"): "between 3 and 5 defects yesterday" thi khong
_NGAY_GIO_EN_SAU = re.compile(r"\s{1,3}" + _NGAY_GIO_EN.pattern)
_NGAY_GIO_EN_TRUOC = re.compile(_NGAY_GIO_EN.pattern + r"[\s,]{1,3}$")
# (2) "T7-9h hôm qua": T7 = thu 7 HOAC ten ma; sau do "-9h" -> khong chac la khung gio hay "thu 7 den 9h" -> hoi lai.
#     Can don vi gio o dau sau ("9h") de "T7-9" (thu 7 den thu 9?) / ma vat tu "T7-91" khong bi chan.
_THU_NOI_GIO = re.compile(r"(?<![\w.,/:#-])t\s?[2-7]\s{0,3}" + _NOI + r"\s{0,3}" + _SO_G + r"\s{0,2}(?:h|g|gio)(?![a-z0-9])")
# (3) "7.10-9.10 hôm qua": dau cham co the la gio (7h10) HOAC ngay (7/10) -> mo ho; chi chan khi co tu ngay tuong doi
#     canh ("hôm qua", "yesterday", "어제"): khoang ngay co ngay cu the khong co tu do thi de bo doc ky lo.
_CHAM_CHAM = re.compile(r"(?<![\w.,/:#-])" + _SO_H + r"\.[0-5]\d\s{0,3}" + _NOI + r"\s{0,3}" + _SO_H
                        + r"\.[0-5]\d(?![\w.,/:%-])")
_NGAY_TUONG_DOI = re.compile(r"hom\s{1,3}(?:qua|nay|kia)|\b(?:yesterday|today|tonight)\b|어제|오늘|그제")


def _gan(t: str, m, mau, rong: int = 30) -> bool:
    return mau.search(t[max(0, m.start() - rong):m.end() + rong]) is not None


def _khung_phu(t: str) -> bool:
    for m in _KHUNG_EN.finditer(t):
        # Cua so co dinh cho tien to: search ca tien to moi lan khop -> O(n^2) tren chuoi lap (ReDoS).
        # Gio co ":mm" ("7:00") tu no da la gio -> chan, giong "7:00 to 9:00".
        if (m.group(2) or m.group(4) or ":" in m.group(0) or _NGAY_GIO_EN_SAU.match(t, m.end())
                or _NGAY_GIO_EN_TRUOC.search(t[max(0, m.start() - 30):m.start()])):
            return True
    if _THU_NOI_GIO.search(t):
        return True
    for m in _CHAM_CHAM.finditer(t):
        if _gan(t, m, _NGAY_TUONG_DOI):
            return True
    return False


# "từ 5g đến 10g trọng lượng" (g = gram), "mất / kéo dài 1h-2h" (thoi luong) -> khong phai khung gio
_KHONG_SAU_KHUNG = re.compile(r"\s{0,3}(?:trong\s{1,3}luong|khoi\s{1,3}luong|can\s{1,3}nang|gram|weight)\b")
_KHONG_TRUOC_KHUNG = re.compile(r"(?:\bmat|\bkeo\s{1,3}dai|\blasted|\btook|\btakes?)\s{0,3}(?:tu\s{1,3}|khoang\s{1,3})?$")


def co_khung_gio(text) -> bool:
    """Cau co khung GIO (hai moc gio + tu noi khoang, it nhat mot moc co don vi). Khong phai chuoi -> False."""
    if not isinstance(text, str) or not text.strip():
        return False
    # Chi bo dau chu Latin / Viet: NFD tach chu Han thanh jamo -> "시" khong con khop
    t = "".join(_goc(c) if c < "ɐ" or "Ḁ" <= c <= "ỿ" else c for c in _chuan(text).lower())
    vt = 0
    for _ in range(200):          # tran vong: cau rat dai toan khop bi loai -> dung, khong chac thi tinh khong co
        m = _KHUNG_GIO.search(t, vt)
        if m is None:
            return _khung_phu(t)
        if not _KHONG_SAU_KHUNG.match(t, m.end()) and not _KHONG_TRUOC_KHUNG.search(t[max(0, m.start() - 16):m.start()]):
            return True
        vt = m.start() + 1
    return _khung_phu(t)


def cau_huong_dan(locale: str = "vi") -> str:
    """Cau hoi lai co huong dan (co dinh, khong qua LLM). Khong noi so cua ca nao — chi chi cach hoi.

    Vi du phai la cau Sun TRA DUNG khi gui lai: v1 goi y "từ 22h hôm qua đến 6h sáng nay" nhung khung gio chua doc
    duoc (vat ngay -> so ca ngay; trong ngay -> "chua ho tro") -> doi sang so CHIA THEO CA (cong cu co chieu shift
    tra tung ca; ke hoach mat chieu shift thi cong lai hoi) va so ca ngay noi ro la ca ngay."""
    lc = str(locale or "vi").lower()
    if lc.startswith("ko"):
        return ("Sun은 아직 한 교대(근무조)만의 수치나 시간대별 수치를 나누지 못해서, 하루 전체 수치로 대신 답하지 않습니다.\n"
                "• 하루를 교대별로 나눠 물어봐 주세요. 예: *어제 교대별 생산량*\n"
                "• 또는 하루 단위로 물어봐 주세요. 예: *어제 생산량*")
    if lc.startswith("en"):
        return ("Sun cannot split figures by shift for a single shift or a clock-time window yet, so it will not give "
                "whole-day figures in place of a shift.\n"
                "• Ask for the day broken down by shift, e.g. *output by shift yesterday*\n"
                "• Or ask for the whole day, e.g. *output yesterday*")
    return ("Sun chưa tách được số theo ca cho riêng một ca hay theo khung giờ, nên không trả số cả ngày thay cho ca.\n"
            "• Anh/chị hỏi số cả ngày chia theo từng ca, ví dụ *sản lượng theo ca hôm qua*\n"
            "• Hoặc hỏi số cả ngày, ví dụ *sản lượng hôm qua*")


def cau_khung_chua_toi(text, locale: str = "vi") -> Optional[str]:
    """B76: cau co khung gio ma bo doc chung danh dau khung CHUA TOI (chua_toi: hom nay chua toi gio dau; tuong_lai: ngay
    chua toi) -> mot cau noi ro ly do, dat TRUOC cau_khung_gio (khong thay; van khong dua so). Khong co -> None."""
    try:
        from app.dw import gio_vn
        from app.planner import time_expressions
        ks = [x for x in time_expressions.hieu_thoi_gian(str(text or "")[:2000], gio_vn.hom_nay())
              if x.get("key") == "time_window" and (x.get("chua_toi") or x.get("tuong_lai"))]
    except Exception:  # noqa: BLE001 — doc hong = khong noi them, giu cau chung
        return None
    if not ks:
        return None
    k = "%s–%s" % (ks[0].get("gio_tu"), ks[0].get("gio_den"))
    hom_nay = bool(ks[0].get("chua_toi"))
    lc = str(locale or "vi").lower()
    if lc.startswith("ko"):
        return ("오늘 *%s* 시간대는 아직 오지 않아 수치가 없습니다." if hom_nay else
                "*%s* 시간대는 아직 오지 않은 날이라 수치가 없습니다.") % k
    if lc.startswith("en"):
        return ("The window *%s* has not happened yet today, so there is no data." if hom_nay else
                "The window *%s* is on a day that has not come yet, so there is no data.") % k
    return ("Khung *%s* hôm nay chưa tới nên chưa có số." if hom_nay else
            "Khung *%s* ở ngày chưa tới nên chưa có số.") % k


def cau_khung_gio(locale: str = "vi") -> str:
    """Cau tra loi khi cau co khung gio ma bo doc chua doc duoc (co dinh, khong qua LLM)."""
    lc = str(locale or "vi").lower()
    if lc.startswith("ko"):
        return ("Sun은 아직 시간대(몇 시부터 몇 시까지)로 수치를 거르지 못해서, 하루 전체 수치로 대신 답하지 않습니다.\n"
                "• 하루를 교대별로 나눠 물어봐 주세요. 예: *어제 교대별 생산량*\n"
                "• 또는 하루 단위로 물어봐 주세요. 예: *어제 생산량*")
    if lc.startswith("en"):
        return ("Sun cannot filter figures by a clock-time window yet, so it will not give whole-day figures instead.\n"
                "• Ask for the day broken down by shift, e.g. *output by shift yesterday*\n"
                "• Or ask for the whole day, e.g. *output yesterday*")
    return ("Sun chưa lọc được số theo khung giờ (từ giờ này đến giờ kia), nên không trả số cả ngày thay thế.\n"
            "• Anh/chị hỏi số cả ngày chia theo từng ca, ví dụ *sản lượng theo ca hôm qua*\n"
            "• Hoặc hỏi số cả ngày, ví dụ *sản lượng hôm qua*")
