"""Chon ngon ngu tra loi theo CAU HOI (vi / en / ko).

Tach khoi app.py de kiem thu khong can cai du thu vien web.
Kiem thu: python tests/test_locale.py
"""
import re

_VI_MARK_RE = re.compile(
    r"[àáạảãâầấậẩẫăằắặẳẵ"
    r"èéẹẻẽêềếệểễìíịỉĩ"
    r"òóọỏõôồốộổỗơờớợởỡ"
    r"ùúụủũưừứựửữỳýỵỷỹđ]",
    re.IGNORECASE,
)
_HANGUL_RE = re.compile(r"[가-힣]")
# Khong dua cac tu trung voi tieng Viet khong dau ("top", "do", "can", "line").
_EN_FUNCTION_WORDS = {"the", "is", "are", "what", "which", "how", "show", "me", "by", "in", "of", "for",
                      "and", "list", "give", "last", "this", "today", "yesterday", "why", "many",
                      "much", "per", "each", "running", "month", "week", "year", "please", "was", "were"}


_LOCALE_HOP_LE = ("vi", "en", "ko")

# Am tiet tieng Viet khong dau: phu am dau + am dem + am chinh + am cuoi.
# Van = am dem + am chinh + am cuoi, SINH tu cau truc chu khong chep tay tung
# van: am dem (khong / o / u), am chinh don (a, e, i, o, u, y), doi (ia, ie,
# oa, oe, ua, uo, uy, oo cho oong), ba (ieu, oai, oay, uoi, uya, uye, uyu,
# uou); am cuoi la ban nguyen am (i, y, o, u), phu am (c, ch, m, n, ng, nh,
# p, t) hoac khong co. Bang duoi chi ghi am cuoi HOP LE cho tung am chinh
# theo ngu phap tieng Viet; moi to hop khac deu khong sinh van.
_ONSET = ("ngh", "gh", "ch", "kh", "ng", "nh", "ph", "qu", "th", "tr", "gi",
          "b", "c", "d", "g", "h", "k", "l", "m", "n", "p", "r", "s", "t", "v", "x", "y")
_AM_CUOI_THEO_AM_CHINH = {
    "a": ("", "c", "ch", "i", "m", "n", "ng", "nh", "o", "p", "t", "u", "y"),
    "e": ("", "c", "ch", "m", "n", "ng", "nh", "o", "p", "t", "u"),
    "i": ("", "c", "ch", "m", "n", "nh", "p", "t", "u"),
    "o": ("", "c", "ch", "i", "m", "n", "ng", "p", "t"),
    "u": ("", "c", "i", "m", "n", "ng", "p", "t", "u", "y"),
    "y": ("", "nh", "t", "ch"),
    "ia": ("", "c", "m", "n", "ng", "p", "t"),
    "ie": ("c", "m", "n", "ng", "p", "t", "u"),
    "oa": ("", "c", "ch", "i", "m", "n", "ng", "nh", "p", "t", "y"),
    "oe": ("", "c", "ch", "m", "n", "nh", "p", "t"),
    "ua": ("", "c", "ch", "m", "n", "ng", "nh", "p", "t", "y"),
    "uo": ("", "c", "i", "m", "n", "ng", "p", "t"),
    "uy": ("", "nh", "t", "ch"),
    "oo": ("ng",),
    "ieu": ("",),
    "oai": ("",),
    "oay": ("",),
    "uoi": ("",),
    "uya": ("",),
    "uye": ("n", "t"),
    "uyu": ("",),
    "uou": ("",),
}
# Am dem sinh them van chi khi am dem + am chinh tao thanh van chua co trong
# bang am chinh o tren. 'o' + a/e/o trung lap voi van oa/oe/oo (dedup, khong
# them chuoi moi); 'u' + a/i/o trung lap voi van ua/ui/uo (ui = am chinh u +
# am cuoi i) nen khong sinh lai. Chi 'u' + e va 'u' + y la van moi:
#   ue = am dem u + am chinh e (tue, due, hue); chi am cuoi phu am, khong
#        ng/nh (hueng/huenh khong phai van Viet; uen/uet/uech la huen/huet/huech).
#   uy = am dem u + am chinh y (thuy, tuy); am cuoi nh/t/ch (huynh, huyt, huych).
# Van 'uy' cung sinh tu bang am chinh o tren (dedup) — hai duong sinh doc lap
# cung cho mot tap van, chu khong phai them le tung van.
_AM_DEM = {
    "u": (("e", ("", "c", "ch", "m", "n", "p", "t")),
         ("y", ("", "nh", "t", "ch"))),
    "o": (("a", _AM_CUOI_THEO_AM_CHINH["oa"]),
         ("e", _AM_CUOI_THEO_AM_CHINH["oe"]),
         ("o", ("ng",))),
}


def _sinh_van():
    van = set()
    for am, cac_cuoi in _AM_CUOI_THEO_AM_CHINH.items():
        for cuoi in cac_cuoi:
            van.add(am + cuoi)
    for dem, cac_am in _AM_DEM.items():
        for am, cac_cuoi in cac_am:
            for cuoi in cac_cuoi:
                van.add(dem + am + cuoi)
    return tuple(sorted(van, key=lambda v: (-len(v), v)))


_VAN = _sinh_van()
_MOT_AM_TIET_RE = re.compile(
    "(?:" + "|".join(_ONSET) + ")?(?:" + "|".join(_VAN) + ")")
# Shared factory loanwords, like line: target is used in Vietnamese threshold commands.
# serial / trace / model are the same class: one loanword alone never decides "en".
_TU_VAY_CHUNG = {"line", "target", "serial", "trace", "model"}
# Token TRUNG TINH (khong phai tu cua cau, khong duoc tinh vao luat en-cut).
# Vong 3 liet ke tung dang (co dau gach cheo dau, co chu cai o dia, co
# www., co scheme) nen dang nao chua nghi toi lai rot. Vong 4 thay bang
# MOT phan loai khoi theo cau truc ky tu, ap o tang tach token, khong
# phan biet hoa thuong, khong danh sach duoi, khong regex (khong backtrack):
# mot khoi khong khoang trang la trung tinh neu no mang 1 trong 3 cau truc:
# (a) chua @ noi cac doan chu/so (email, dang @);
# (b) chua gach cheo hoac gach nguoc noi it nhat 2 doan co chu/so
# (duong dan, URL, moi dang dan, tuong doi, UNC);
# (c) chua dau cham noi it nhat 2 doan, doan cuoi (phan chu/so dau) la
# chu cai, dai khong qua 4, va khong co doan sau-dot viet hoa dau cau
# kieu cau ghep (guard: doan sau-dot viet hoa chu cai dau, con lai thuong,
# trong khoi khong viet hoa toan bo, thi doc la hai cau dinh nhau, khong
# phai ten mien/tep).
# Khoi chi co so + dau cham (so thap phan, phien ban) khong roi vao (c)
# vi doan cuoi la so: no roi ve tach token thuong (so bi bo qua nhu cu).
# Khoi trung tinh bi LOAI HOAN TOAN (tinh bang 0 token), khong tinh la ma:
# neu tinh la ma, mot tu don le + email/tep se thanh en sai, trong khi
# dung ra phai roi ve locale_truoc.
def _la_chu_so(c):
    return ('a' <= c <= 'z') or ('A' <= c <= 'Z') or ('0' <= c <= '9')
def _la_chu(c):
    return ('a' <= c <= 'z') or ('A' <= c <= 'Z')
def _phan_chu_so_dau(doan):
    i = 0
    while i < len(doan) and _la_chu_so(doan[i]):
        i += 1
    return doan[:i]
def _phan_chu_dau(doan):
    i = 0
    while i < len(doan) and _la_chu(doan[i]):
        i += 1
    return doan[:i]
def _khoi_trung_tinh(khoi):
    # Tra ve phan giu lai cua khoi: '' neu khoi la trung tinh (loai),
    # tien to truoc scheme/email neu khoi dinh kem tien to tu, khoi goc
    # neu khoi la tu thuong.
    if '://' in khoi:
        i = khoi.index('://')
        j = i
        while j > 0 and _la_chu_so(khoi[j - 1]):
            j -= 1
        tien = khoi[:j]
        while tien and not _la_chu_so(tien[-1]):
            tien = tien[:-1]
        return tien
    if '@' in khoi:
        i = khoi.index('@')
        j = i
        while j > 0 and (_la_chu_so(khoi[j - 1]) or khoi[j - 1] in '._%+-'):
            j -= 1
        if j > 0 and khoi[j - 1] == ':':
            k = j - 1
            while k > 0 and _la_chu(khoi[k - 1]):
                k -= 1
            j = k
        tien = khoi[:j]
        while tien and not _la_chu_so(tien[-1]):
            tien = tien[:-1]
        return tien
    # (d) code block (see _la_khoi_ma): not a word of the sentence.
    if _la_khoi_ma(khoi):
        return ''
    gach = chr(92)
    if '/' in khoi or gach in khoi:
        doan = khoi.replace(gach, '/').split('/')
        dem = 0
        for d in doan:
            if any(_la_chu_so(c) for c in d):
                dem += 1
        return '' if dem >= 2 else khoi
    if '.' in khoi:
        doan = khoi.split('.')
        dem = 0
        for d in doan:
            if any(_la_chu_so(c) for c in d):
                dem += 1
        if dem < 2:
            return khoi
        cuoi = ''
        for d in reversed(doan):
            cuoi = _phan_chu_so_dau(d)
            if cuoi:
                break
        if not cuoi or cuoi.isdigit():
            return khoi
        if len(cuoi) > 4:
            return khoi
        if not khoi.isupper():
            for d in doan[1:]:
                tu = _phan_chu_dau(d)
                if len(tu) >= 2 and tu[0].isupper() and tu[1:].islower():
                    return khoi
        return ''
    return khoi
def _la_khoi_ma(khoi):
    """A code block: letters mixed with digits (serial / lot / label codes,
    hyphenated or not), or a hyphenated block of length >= 6 carrying an
    uppercase letter. A code is neutral: it counts neither as an English
    word nor as a Vietnamese syllable."""
    dau, cuoi = 0, len(khoi)
    while dau < cuoi and not (_la_chu_so(khoi[dau]) or khoi[dau] == '-'):
        dau += 1
    while cuoi > dau and not (_la_chu_so(khoi[cuoi - 1]) or khoi[cuoi - 1] == '-'):
        cuoi -= 1
    loi = khoi[dau:cuoi]
    if loi and any('0' <= c <= '9' for c in loi) and any(_la_chu(c) for c in loi):
        return True
    if '-' in loi and len(loi) >= 6 and any('A' <= c <= 'Z' for c in loi):
        doan_loi = loi.split('-')
        if all(d and all(_la_chu_so(c) for c in d) for d in doan_loi):
            return True
    return False


def _loai_token_trung_tinh(t):
    giu = []
    for k in t.split():
        g = _khoi_trung_tinh(k)
        if g:
            giu.append(g)
    return ' '.join(giu)


def _la_cau_tieng_anh_cut(tokens) -> bool:
    """Cau cut tieng Anh theo cau truc am tiet, khong theo danh sach tu.

    Moi cum chi co chu cai (tu 2 ky tu tro len, tru tu chuc nang va tu vay
    chung) duoc xep loai: mot am tiet tieng Viet, hoac khong tach duoc.
    Cum chu-so (ma) tinh ben khong tach duoc nhung khong du mot minh:
    can it nhat mot tu chu khong tach duoc thi cau moi dat. Cum chi co so
    (nam, so thu tu) khong tinh. Tu thang dung ngay truoc nam thi tinh
    ben khong tach duoc (moc thang-nam cua cau cut).
    Cau la tieng Anh cut khi co it nhat mot tu chu khong tach duoc, tong
    so tu khong tach duoc khong it hon so tu Viet, va tong so tu co nghia
    tu 2 tro len.
    """
    viet = khong_tach_chu = khong_tach_ma = 0
    for i, tok in enumerate(tokens):
        if tok.isdigit():
            continue
        if not tok.isalpha():
            khong_tach_ma += 1
            continue
        if len(tok) < 2:
            continue
        if tok in _EN_FUNCTION_WORDS or tok in _TU_VAY_CHUNG:
            continue
        # B112-FIX (B64-0): a calendar name before a 4-digit number is not a
        # Vietnamese syllable. This is a plain digit check, not a time pattern:
        # period parsing stays in time_expressions, and no time regex is added
        # here. A lone number alone is not a period, so it cannot replace this.
        if tok == "may" and i + 1 < len(tokens):
            nxt = tokens[i + 1]
            if len(nxt) == 4 and nxt.isdigit() and nxt[:2] in ("19", "20"):
                khong_tach_chu += 1
                continue
        if _MOT_AM_TIET_RE.fullmatch(tok):
            viet += 1
        else:
            khong_tach_chu += 1
    khong_tach = khong_tach_chu + khong_tach_ma
    return khong_tach_chu >= 1 and khong_tach >= viet and khong_tach + viet >= 2


def _da_so_am_tiet_viet(tokens) -> bool:
    """Unaccented sentence whose remaining words are mostly valid Vietnamese
    syllables (the _ONSET / rhyme tables above) -> Vietnamese, even when the
    previous turn was English. The caller applies this only to sentences
    carrying a code token: an unaccented Vietnamese sentence WITHOUT a code
    keeps the older law (it follows the previous turn's locale, B112).
    English function words and shared loanwords
    are skipped (they are not Vietnamese evidence); code tokens never reach
    this list (neutral class in _khoi_trung_tinh). A single loanword does
    not decide "en"; a short / ambiguous sentence (fewer than 2 syllables,
    or no majority) returns False and keeps the old fallback law."""
    viet = other = 0
    for tok in tokens:
        if not tok.isalpha():
            continue
        if tok in _EN_FUNCTION_WORDS or tok in _TU_VAY_CHUNG:
            continue
        if _MOT_AM_TIET_RE.fullmatch(tok):
            viet += 1
        elif len(tok) >= 2:
            other += 1
    return viet >= 2 and viet > other


def effective_locale(text: str, client_locale: str, locale_truoc: str | None = None) -> str:
    """Tra loi theo NGON NGU CAU HOI, khong theo ngon ngu giao dien.

    Giao dien tieng Viet ma go tieng Anh / tieng Han -> tra loi tieng Anh / Han.
    Cau ngan khong ro ngon ngu ('Hi', 'asd', 'TMS line 2') giu locale giao dien,
    rieng giao dien en thi ha ve vi nhu truoc (frontend doan theo tung tin).
    B53e4 (H08.4): cau mo ho giua hoi thoai ("why?", "ok?") giu ngon ngu luot truoc (locale_truoc) — dang noi
    tieng Anh ma "why?" bi ha ve vi la doi giong giua chung. Khong co / la -> nhu cu.
    """
    loc = str(client_locale or "vi").lower()
    t = str(text or "").strip()
    if _HANGUL_RE.search(t):
        return "ko"
    if _VI_MARK_RE.search(t):
        return "vi"
    # Tach token o tang nay, sau khi loai token trung tinh: URL/email/duong dan
    # khong duoc tinh la tu tieng Anh, cung khong duoc tinh la tu tieng Viet.
    # Sau khi loai, neu khong con tu co nghia thi roi ve locale_truoc o duoi.
    t_sach = _loai_token_trung_tinh(t)
    words = [w.lower() for w in re.findall(r"[A-Za-z]+", t_sach)]
    if len(words) >= 3 and sum(w in _EN_FUNCTION_WORDS for w in words) >= 2:
        return "en"
    tokens = [w.lower() for w in re.findall(r"[A-Za-z0-9]+", t_sach)]
    if _la_cau_tieng_anh_cut(tokens):
        return "en"
    if _da_so_am_tiet_viet(tokens) and any(_la_khoi_ma(k) for k in t.split()):
        return "vi"
    lt = str(locale_truoc or "").strip().lower()
    if lt in _LOCALE_HOP_LE:
        return lt
    if loc.startswith("en"):
        return "vi"
    return client_locale or "vi"
