# -*- coding: utf-8 -*-
"""B69 — cau co TU CHI KY (hom qua, tuan truoc, 어제, this morning...) du bo doc time_expressions co hieu hay khong.

Vi sao tach rieng voi time_expressions: bo doc chi nhan cum no TINH DUOC ky; cum viet tat / sai chinh ta
("hqua", "tuần trc", "hôm wa") lot qua -> cau bi coi la cau noi khong neu thoi gian va KE THUA ky cu cua phien
-> tra so thang 9 cho cau hoi hom qua (vi pham luat "so luon tu du lieu", "hoi lai khi thieu du kien").
Module nay chi tra loi CO/KHONG: nguoi dung co noi den mot ky hay khong. Co ma khong doc duoc -> app hoi lai.

Chu y khi them cum: KHONG dua tu don ngay/thang/nam/일/주, theo/moi/per/별 (chieu nhom, khong phai ky),
"ca sáng"/"ca đêm" (ca lam viec), "mai"/"nay"/"nãy" dung mot minh (qua nhieu nghia).
"""
import re
import unicodedata

# Cau dai hon the nay chi xet phan dau: du cho moi cau hoi that, chan chi phi regex tren chuoi khong lo

_KHONG_DAU = {"đ": "d", "Đ": "D"}


def _goc(c: str) -> str:
    if c in _KHONG_DAU:
        return _KHONG_DAU[c]
    return "".join(x for x in unicodedata.normalize("NFD", c) if not unicodedata.combining(x))


def _cum(cau: str, cach: str) -> str:
    """Cum chuan co dau -> regex nhan ca ban co dau dung VA ban khong dau (tung ky tu: dung dau hoac khong dau).

    Khong strip dau ca cau roi so: "gắn dây" (gan day) se trung "gần đây". O day "ắ" khong thuoc [ầa] nen khong khop.
    """
    tu = []
    for w in cau.split():
        p = []
        for c in w:
            g = _goc(c)
            p.append(re.escape(c) if g == c else "[%s%s]" % (c, g))
        tu.append("".join(p))
    return cach.join(tu)


_S0 = r"\s{0,3}"   # "hôm nay" / "hômnay" (go dinh pho bien)
_S1 = r"\s{1,3}"


# "gần đây nhất" = moi nhat (truy vet: "gần đây nhất là lô nào"), khong phai ky -> khong tinh (ca bien B65-4b)
_GAN_DAY = _cum("gần đây", _S1) + r"(?!\s{0,3}" + _cum("nhất", "") + ")"

def _nhom(cums, cach=_S1) -> str:
    """Danh sach cum -> MOT nhom (?:a|b|c). Gom nhom thay vi nhan cheo dau x duoi thanh hang tram nhanh:
    regex chay tren ca cau dai (khong cat 4000) nen moi vi tri phai thu it nhanh nhat co the."""
    return "(?:%s)" % "|".join(_cum(c, cach) for c in cums)


def _ghep(daus, duois, cach) -> str:
    return _nhom(daus) + cach + _nhom(duois)


# Lop B69 v2 — xep theo CAU TRUC, khong theo tung chu nguoi dung tung go:
#   (1) so + don vi + trước/qua/ago/전   (2) previous/last/this/next + don vi/buoi (cach, "-" hoac dinh lien)
#   (3) viet tat pho bien                (4) tieng Han                (5) cum chi ky khau ngu vi
# Nguyen tac: khong chac la tu ky -> KHONG tinh (chan nham tu choi cau hop le, te hon). So tron canh ma line
# ("line A3 2 ngày") khong co trước/qua/ago -> khong tinh.
# C14 — rieng "qua" trong "N don vi qua" con la gioi tu/dong tu ("2 ca qua kiem tra", "5 ngay qua may",
# "3 tuan qua cong doan"): MAC DINH "N <don vi> qua" VAN LA KY (nhu cu) de tranh LOT (True -> False):
# LOT lam Sun dung ky CU cho cau hoi ky khac -> SO SAI im lang, nang hon bao nham. Chi KHONG tinh khi
# ngay sau "qua" la mot tu trong _QUA_DI_QUA — tap NHO (<= 15 muc) danh tu/dong tu chi viec di qua /
# qua thiet bi: kiem tra, kiem, may, cong doan, tram, cong, khau, buoc, lo (_cum nhan ca ban co dau va
# khong dau). Ngoai le: "may" + tu hoi de tai (nao/gi/hong/dung) la cau hoi ("3 ngay qua may nao hong")
# -> van tinh; chi "qua may <ten/ma>" ("5 ngay qua may ep") moi loai. Neu kho phan biet, uu tien True.
# "truoc"/"trc" giu nhu cu. "tuan/thang/... qua" va "may ... qua" cung giu nhu cu (luon tinh).
_SO_VI = ["một", "hai", "ba", "bốn", "tư", "năm", "sáu", "bảy", "bẩy", "tám", "chín", "mười", "mươi", "lăm",
          "chục", "vài", "dăm", "mấy"]
_DV_VI = ["ngày", "hôm", "bữa", "tuần", "wk", "tháng", "năm", "quý", "giờ", "tiếng", "ca"]
# (?<!\w) o ngoai bao ca cau nen "A3 ngày trước" (so dinh trong ma) khong khop: so phai la mot tu rieng
# _QUA_DI_QUA: tap NHO (9 muc, <= 15) chi viec di qua / qua thiet bi. _cum nhan ca ban co dau va
# khong dau (co the go "kiểm tra" hay "kiem tra", "công đoạn" hay "cong doan").
# Ngoai le duy nhat: "máy" + từ hỏi đề tài (nào/gì/hỏng/dừng) là câu hỏi về kỳ
# ("3 ngày qua máy nào hỏng") -> vẫn tinh; chỉ "qua máy <tên/mã>" mới loại.
# Mọi trường hợp khác (hết câu, dấu câu, từ đề tài, dấu CJK) đều True.
_QUA_DI_QUA = ["kiểm tra", "kiểm", "máy", "công đoạn", "trạm", "cổng", "khâu", "bước", "lò"]
_QUA_MAY_HOI = ["nào", "gì", "hỏng", "dừng"]
_QUA_MAY_TRU = _cum("máy", "") + r"(?!\s{1,3}(?:%s)(?!\w))" % (
    "|".join(_cum(c, _S1) for c in _QUA_MAY_HOI))
# Nhìn từ vị trí ngay sau "qua": chỉ LOẠI (không khớp) khi gặp "\s + từ đi qua".
# Mọi trường hợp khác đều khớp như cũ. (?!\w) sau từ chặn ma máy.
_SAU_QUA_XAU_RE = r"(?!\s{1,3}(?:%s)(?!\w))" % ("|".join(
    [_cum("kiểm tra", _S1), _cum("kiểm", ""), _QUA_MAY_TRU] +
    [_cum(c, _S1) for c in _QUA_DI_QUA if c not in ("kiểm tra", "kiểm", "máy")]))
_SO_DV_TRUOC = r"(?:\d{1,4}|%s)%s%s%s%s" % ("|".join(_cum(c, _S1) for c in _SO_VI), _S0, _nhom(_DV_VI), _S1,
                                           _nhom(["trước", "trc"]))
_SO_DV_QUA = r"(?:\d{1,4}|%s)%s%s%s%s%s" % ("|".join(_cum(c, _S1) for c in _SO_VI), _S0, _nhom(_DV_VI), _S1,
                                           _cum("qua", ""), _SAU_QUA_XAU_RE)

# "mới đây nhất" = moi nhat nhu "gần đây nhất"
_MOI_DAY = _cum("mới đây", _S1) + r"(?!\s{0,3}" + _cum("nhất", "") + ")"

_VI = [
    "hqua", "hnay", _cum("dạo này", _S1), _GAN_DAY, _MOI_DAY, _cum("hồi hôm", _S1), _SO_DV_TRUOC, _SO_DV_QUA,
    _ghep(["hum"], ["qua", "wa", "nay"], r"[\s\-_]{0,3}"),
    # "vừa rồi"/"vừa qua" chi tinh SAU don vi: dung mot minh "vừa rồi" co the la "bang vua roi", "vừa qua QC"
    _ghep(["hôm"], ["qua", "nay", "kia", "wa", "trước", "trc", "bữa", "vừa rồi", "vừa qua"], r"[\s\-_]{0,3}"),
    _ghep(["bữa"], ["qua", "wa", "nay", "trước", "hổm"], r"[\s\-_]{0,3}"),
    _ghep(["sáng", "trưa", "chiều", "tối", "đêm"], ["nay", "qua", "mai", "hôm qua"], _S1),
    # "wk" = tuan (viet tat: "wk trc")
    _ghep(["tuần", "wk", "tháng", "năm", "quý"],
          ["trước", "trc", "rồi", "này", "sau", "tới", "ngoái", "kia", "vừa rồi", "vừa qua"], _S1),
    _ghep(["tuần", "wk", "tháng", "năm", "quý"], ["qua"], _S1) + _SAU_QUA_XAU_RE,
    _ghep(["ngày"], ["mai", "kia", "mốt"], _S1),
    _ghep(["mấy hôm", "mấy ngày", "mấy tuần", "mấy bữa"], ["nay", "trước"], _S1),
    _ghep(["mấy hôm", "mấy ngày", "mấy tuần", "mấy bữa"], ["qua"], _S1) + _SAU_QUA_XAU_RE,
]

_SO_EN = r"(?:\d{1,4}|an?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|few|several|couple)"
_DV_EN = r"(?:days?|weeks?|wks?|months?|years?|yrs?|hours?|hrs?|shifts?|quarters?)"
# Gach noi: ASCII "-", gach Unicode U+2010..U+2015 (hyphen, en/em dash...) va dau tru U+2212 go tu dien thoai,
# va "_" khi copy tu tieu de bao cao ("Last_Week"). "_" van la ky tu tu (\w) nen ranh gioi ngoai
# (?<!\w)/(?!\w) tu loai "line_A3"/"ma_last" (khong khop "last" dinh lien chu cai/so/_); chi cho phep
# "_" o VI TRI noi giua cac tu trong cum en (thay doi pham vi _NOI chu khong giam ranh gioi ngoai).
_NOI = "[\\s\\-‐-―−_]{0,3}"
# "most recently" = moi nhat, khong phai ky
_EN = [r"yesterday", r"yday", r"today", r"tonight", r"tomorrow", r"tmrw?", r"(?<!most\s)recently", r"lately",
       r"so\s{1,3}far", r"the\s{1,3}other\s{1,3}day",
       # (1) "2 weeks ago", "a couple of days ago", "3-day ago"
       _SO_EN + r"(?:\s{1,3}of)?" + _NOI + _DV_EN + r"\s{1,3}ago",
       # (2) "last week", "last-week", "lastnight", "this evening", "previous month"; "weekend" truoc "week"
       r"(?:previous|prior|prev|past|last|this|next)" + _NOI
       + r"(?:weekend|week|wk|month|year|quarter|day|hour|shift|morning|afternoon|evening|night)",
       # (2b) "last 3 days", "past two weeks", "prev_3_days" (khoang cach nhan ca "_" nhu _NOI)
       r"(?:previous|prior|prev|past|last|next)[\s\-‐-―−_]{1,3}" + _SO_EN + r"[\s\-‐-―−_]{1,3}" + _DV_EN]
# Chu Latin: ranh gioi tu Unicode (\w gom ca chu co dau, chu so) -> "hnay" trong ma may "MAYHNAY01" khong khop.
# (?=\w) / (?=[가-힣\d]): loc vi tri truoc khi thu ca chuoi nhanh -> chuoi dai khoang trang / ky tu la di nhanh
_LATIN_RE = re.compile(r"(?<!\w)(?=\w)(?:%s)(?!\w)" % "|".join(_VI + _EN))

# Tieng Han: tro tu dinh lien sau ("어제는", "지난주에") nen chi chan PHIA TRUOC (khong lien sau mot am tiet khac).
# "해"/"달" chi tinh khi khong phai dau mot tu khac ("이번 해결", "다음 달러"). "올 해" co cach phai chan "올 해결"
# (올 = se den); "올해" dinh lien giu nhu cu ("올해결산" = quyet toan nam nay).
# "N일 전": "전체"/"전부" (toan bo) khong phai "truoc".
_KO_RE = re.compile(
    r"(?<![가-힣\d])(?=[가-힣\d])(?:어제|어젯밤|어저께|오늘|금일|그저께|그제|내일|모레|작년|올해|올\s해(?![결석당외서])|금년|최근|요즘|"
    r"지난밤|며칠\s?전|일주일\s?전|"
    r"(?:지난|이번|다음)\s?(?:주|분기|달(?!러)|해(?![결석당외서]))|"
    r"지난\s?\d{1,4}\s?(?:일|주|개월|달(?!러)|년|시간)|"
    r"(?:\d{1,4}|한|두|세|네|몇)\s?(?:일|주일?|개월|달(?!러)|년|시간)\s?전(?!체|부))")


def _bo_vo_hinh(t: str) -> str:
    """Ky tu dinh dang vo hinh (ZWSP, BOM, ZWJ...) chen giua cum ("hôm<ZWSP>qua") -> khoang trang, khong thi
    cum lot va cau lai ke thua ky cu. Chi xet tap ky tu RIENG cua cau (it) roi translate: duyet tung ky tu
    bang Python ton ~13 ms / 100k ky tu."""
    if t.isascii():
        return t
    bang = {ord(c): " " for c in set(t) if unicodedata.category(c) == "Cf"}
    return t.translate(bang) if bang else t


def co_tu_chi_ky(text) -> bool:
    """True khi cau co mot tu / cum chi ky (vi / en / ko, co dau hoac khong dau, hoa thuong bat ky).

    Quet CA cau (khong cat): tu ky dat sau mot doan dan dai van phai nhan, khong thi ro ky cu. Regex khong
    long luong tu (tuyen tinh), 100k ky tu < 50 ms (test_b69_v2)."""
    if not isinstance(text, str) or not text.strip():
        return False
    t = _bo_vo_hinh(unicodedata.normalize("NFC", text).lower())
    return bool(_LATIN_RE.search(t) or _KO_RE.search(t))
