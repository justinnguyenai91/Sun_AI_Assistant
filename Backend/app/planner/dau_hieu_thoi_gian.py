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
_TOI_DA = 4000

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


def _ghep(daus, duois, cach) -> list:
    return ["%s%s%s" % (_cum(d, _S1), cach, _cum(x, _S1)) for d in daus for x in duois]


# "gần đây nhất" = moi nhat (truy vet: "gần đây nhất là lô nào"), khong phai ky -> khong tinh (ca bien B65-4b)
_GAN_DAY = _cum("gần đây", _S1) + r"(?!\s{0,3}" + _cum("nhất", "") + ")"

_VI = (
    ["hqua", "hnay", _cum("dạo này", _S1), _GAN_DAY]
    + _ghep(["hum"], ["qua", "nay"], _S0)
    + _ghep(["hôm"], ["qua", "nay", "kia", "wa", "trước", "trc"], _S0)
    + _ghep(["bữa"], ["qua", "nay", "trước", "hổm"], _S0)
    + _ghep(["sáng", "trưa", "chiều", "tối", "đêm"], ["nay", "qua", "mai", "hôm qua"], _S1)
    + _ghep(["tuần", "tháng", "năm", "quý"],
            ["trước", "trc", "rồi", "này", "sau", "tới", "ngoái", "kia", "qua"], _S1)
    + _ghep(["ngày"], ["mai", "kia", "mốt"], _S1)
    + _ghep(["mấy hôm", "mấy ngày", "mấy tuần", "mấy bữa"], ["nay", "qua", "trước"], _S1)
)
# "most recently" = moi nhat, khong phai ky
_EN = [r"yesterday", r"today", r"tonight", r"tomorrow", r"(?<!most\s)recently", r"lately", r"so\s{1,3}far",
       r"(?:this|last|next|past)\s{1,3}(?:week|month|year|quarter|morning|night)"]
# Chu Latin: ranh gioi tu Unicode (\w gom ca chu co dau, chu so) -> "hnay" trong ma may "MAYHNAY01" khong khop
_LATIN_RE = re.compile(r"(?<!\w)(?:%s)(?!\w)" % "|".join(_VI + _EN))

# Tieng Han: tro tu dinh lien sau ("어제는", "지난주에") nen chi chan PHIA TRUOC (khong lien sau mot am tiet khac).
# "해"/"달" chi tinh khi khong phai dau mot tu khac ("이번 해결", "다음 달러").
_KO_RE = re.compile(
    r"(?<![가-힣])(?:어제|오늘|그저께|그제|내일|모레|작년|올해|금년|최근|요즘|"
    r"(?:지난|이번|다음)\s?(?:주|분기|달(?!러)|해(?![결석당외서])))")


def co_tu_chi_ky(text) -> bool:
    """True khi cau co mot tu / cum chi ky (vi / en / ko, co dau hoac khong dau, hoa thuong bat ky)."""
    if not isinstance(text, str) or not text.strip():
        return False
    t = unicodedata.normalize("NFC", text[:_TOI_DA]).lower()
    # Ky tu dinh dang vo hinh (ZWSP, BOM, ZWJ...) chen giua cum ("hôm<ZWSP>qua") -> coi la khoang trang,
    # khong thi cum lot va cau lai ke thua ky cu
    t = "".join(" " if unicodedata.category(c) == "Cf" else c for c in t)
    return bool(_LATIN_RE.search(t) or _KO_RE.search(t))
