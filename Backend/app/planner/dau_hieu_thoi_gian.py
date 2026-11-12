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

from app.planner.domain_registry import chu_de_chi_kho  # re-exported for app._needs_period_question (E138-R5C V5)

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
# B69b — "N <don vi> qua <may/cong doan/kiem tra...>" CO THE la "di qua" ("2 ca qua kiem tra") nhung cung
# la cach hoi ky rat thuong ("3 ngay qua may ep dung bao lau"): khong tach duoc bang chu -> LUON tinh.
# Bao nham chi lam Sun hoi lai thua; bo sot thi Sun dung ky CU -> so sai im lang (3 vong loai tru deu lot).
_SO_VI = ["một", "hai", "ba", "bốn", "tư", "năm", "sáu", "bảy", "bẩy", "tám", "chín", "mười", "mươi", "lăm",
          "chục", "vài", "dăm", "mấy"]
_DV_VI = ["ngày", "hôm", "bữa", "tuần", "wk", "tháng", "năm", "quý", "giờ", "tiếng", "ca"]
# (?<!\w) o ngoai bao ca cau nen "A3 ngày trước" (so dinh trong ma) khong khop: so phai la mot tu rieng
_SO_DV_VI = r"(?:\d{1,4}|%s)%s%s%s%s" % ("|".join(_cum(c, _S1) for c in _SO_VI), _S0, _nhom(_DV_VI), _S1,
                                         _nhom(["trước", "trc", "qua"]))
# "hum_wa"/"hôm_qua": "_" khi copy tu ten file/tieu de bao cao. Khong them "-" (chua thay ca that).
_NOI_HUM = r"[\s_]{0,3}"

# "mới đây nhất" = moi nhat nhu "gần đây nhất"
_MOI_DAY = _cum("mới đây", _S1) + r"(?!\s{0,3}" + _cum("nhất", "") + ")"

_VI = [
    "hqua", "hnay", _cum("dạo này", _S1), _GAN_DAY, _MOI_DAY, _cum("hồi hôm", _S1), _SO_DV_VI,
    # "wa" = "qua" go tat; chi tinh sau hum/hôm/bữa ("wa" dung mot minh: wafer, ten rieng)
    _ghep(["hum"], ["qua", "wa", "nay"], _NOI_HUM),
    # "vừa rồi"/"vừa qua" chi tinh SAU don vi: dung mot minh "vừa rồi" co the la "bang vua roi", "vừa qua QC"
    _ghep(["hôm"], ["qua", "nay", "kia", "wa", "trước", "trc", "bữa", "vừa rồi", "vừa qua"], _NOI_HUM),
    _ghep(["bữa"], ["qua", "wa", "nay", "trước", "hổm"], _NOI_HUM),
    _ghep(["sáng", "trưa", "chiều", "tối", "đêm"], ["nay", "qua", "mai", "hôm qua"], _S1),
    # "wk" = tuan (viet tat: "wk trc")
    _ghep(["tuần", "wk", "tháng", "năm", "quý"],
          ["trước", "trc", "rồi", "này", "sau", "tới", "ngoái", "kia", "qua", "vừa rồi", "vừa qua"], _S1),
    _ghep(["ngày"], ["mai", "kia", "mốt"], _S1),
    _ghep(["mấy hôm", "mấy ngày", "mấy tuần", "mấy bữa"], ["nay", "qua", "trước"], _S1),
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
       # (2b) "last 3 days", "past two weeks", "prev_3_days" (them "_" nhu _NOI; gach "-" giu nhu goc)
       r"(?:previous|prior|prev|past|last|next)[\s_]{1,3}" + _SO_EN + r"[\s_]{1,3}" + _DV_EN]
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


# ---------------------------------------------------------------------------
# Legacy path when there is NO ticket (E138-R5C V3, S2 ruling).
# D1-D3/D5 "read only the ticket" apply when a ticket exists (tool_plan is a dict).
# With the selector off (tool_plan not a dict) the 5 call sites in app.py use the
# 4 functions below to keep the pre-V1 behaviour (c1202a66~1): read the raw
# question. No tool / entity / factory selection branch is added. Lazy imports
# from app.app (run only at call time, app already loaded) avoid an import cycle
# and keep a single copy of the logic.
# ---------------------------------------------------------------------------


def legacy_old_table_block(text) -> bool:
    """Pre-V1 _chan_bang_cu_vi_tu_ky(text): a question about the old table that has a
    period word which cannot be read -> the old table is for ANOTHER period, do not answer from it."""
    from app.app import _has_period

    t = str(text or "")
    return co_tu_chi_ky(t) and not _has_period(t)


def legacy_needs_period_question(text, rewritten, saved_ctx, time_result=None, chi_kho=None) -> bool:
    """Pre-V1 _needs_period_question(text, None, saved_ctx, rewritten, time_result)
    with tool_plan=None: time_result with a range -> do not ask; original or rewritten
    question has an ask-back phrase -> ask; readable period -> do not ask; period word
    without a range -> ask; then inherit the saved period, then the entity read from
    the question (no entity -> do not ask, except warehouse-only topics). chi_kho is the
    caller's warehouse-only flag (shared chu_de_chi_kho); None recomputes it here."""
    from app.app import _PERIOD_OPTIONAL_ENTITIES, _co_hoi_lai_tg, _has_period
    from app.planner.domain_registry import get_registry as _greg

    if isinstance(time_result, dict) and time_result.get("hoi_lai"):
        return True
    if isinstance(time_result, dict) and time_result.get("from") and time_result.get("to") \
            and not time_result.get("hoi_lai"):
        return False
    t = str(text or "")
    # B64-5 v3: an ask-back phrase in the question (or its rewrite) -> the resolver drops the
    # period and does NOT inherit the old one; without asking here MES is called with no from/to.
    if _co_hoi_lai_tg(t, str(rewritten or "")):
        return True
    if _has_period(t):
        return False
    # B69: a period word the parser cannot resolve -> the user asks about ANOTHER period;
    # inheriting the saved period below would answer the wrong one. Ask, even if the session has a period.
    if co_tu_chi_ky(t):
        return True
    sc = saved_ctx or {}
    if sc.get("last_time_from") and sc.get("last_time_to"):
        return False                       # follow-up question: inherit the period being viewed
    try:
        ent = _greg().canonical_entity(t, fallback=None)
    except Exception:  # noqa: BLE001 - broken registry -> treat as no entity
        ent = None
    if chi_kho is None:
        chi_kho = chu_de_chi_kho(t)
    if not ent:
        # B10s2b2g (T07): warehouse-only topics still need a period like any figure.
        if chi_kho:
            return True
    if not ent or ent in _PERIOD_OPTIONAL_ENTITIES:
        return False
    return True


def legacy_future_period_sentence(text, locale=None, today=None):
    """Pre-V1 _cau_ky_tuong_lai(text, locale, today): a period ENTIRELY in the future ->
    fixed "not yet" sentence (no LLM, no MES call). Partly-future period has no
    tuong_lai flag -> None. Plan questions -> None. Parse errors -> None (the call
    site in app.py already wraps this in try/except)."""
    from app.ai import khung_tra_loi as ktl
    from app.app import _HOI_KE_HOACH, _nhan_ky
    from app.planner import time_expressions as _te

    # Compat: _cau_ky_tuong_lai's pre-V1 positional order (text, locale) is still used
    # by test_b65_8_l2_tester; the V1 signature binds it as (locale=question,
    # today=locale, text=None), so the no-ticket branch forwards (None, question,
    # locale) here. A real locale code never looks like a question, so rebind it.
    if not text and locale not in (None, "vi", "en", "ko"):
        text, locale, today = locale, today, None

    t = str(text or "")
    if not t.strip() or _HOI_KE_HOACH.search(t):
        return None
    f = _te.find(t, today)
    if not f or not f.get("tuong_lai"):
        return None
    # Say "not yet" only when EVERY time phrase is entirely in the future; a question
    # mixing past / current periods takes the normal path.
    cum = _te.hieu_thoi_gian(t, today)
    if any(x["loai"] != "moc" or not x.get("tuong_lai") for x in cum if x["loai"] != "chia_nhom"):
        return None
    tu = "/".join(reversed(str(f["from"]).split("-")))
    den = "/".join(reversed(str(f["to"]).split("-")))
    khoang = tu if tu == den else "%s–%s" % (tu, den)
    k_ng = 2 if re.search(r"[\uac00-\ud7a3]", t) else ktl.ngon_ngu(locale)  # 0 vi / 1 en / 2 ko
    ma_ng = ktl.MA_NGON_NGU[k_ng]
    # vi keeps the user's own words; en/ko use a label translated from from/to
    nhan = (str(f.get("text") or "").strip() if k_ng == 0 else "") or _nhan_ky(f["from"], f["to"], ma_ng)
    ky = ("%s(%s)" if k_ng == 2 else "%s (%s)") % (nhan, khoang) if nhan and nhan != khoang else khoang
    return ktl.cau("ky_tuong_lai", ma_ng, ky=ky)


def legacy_clarify_filters(factory, text):
    """Pre-V1 ask-back filters without a ticket: the period is read from the raw
    question (_time_expressions_find), not from a ticket. Called only when tool_plan
    is not a dict (no ticket args exist then)."""
    from app.app import _bo_loc_quyet_dinh, _time_expressions_find

    p = _time_expressions_find(text) or {}
    return _bo_loc_quyet_dinh(factory, p.get("from"), p.get("to"))

