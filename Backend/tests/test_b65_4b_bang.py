# -*- coding: utf-8 -*-
"""B65-4b luot 2 — bang (A): bo gac thoi gian CU (regex rieng a2bc113, chep DONG BANG duoi day, chi de so sanh)
so voi bo gac MOI trong app.py (doc span cua time_expressions.hieu_thoi_gian / _bo_cum_va_noi).

Hom nay co dinh 13/10/2026. 0 Groq, 0 MES, 0 Redis / DB that.
Nguon cau: moi `question` / `cau_hoi` trong tests/eval/cases_*.yaml + moi `input` trong tests/*user_style*.yaml,
moi cau x 4 kieu LLM viet lai gia (them nha may / doi ky sang thang 1/2026 / bo ky / doi ky sang khoang ngay).
Bon bang so cu == moi:
  chuoi    : find() (tu/den + co cum hoi_lai) cua cau sau chuoi bo gac nhu /analyze (factory -> time -> period ->
             dates -> central)
  co_tg    : _has_time_phrase(cau goc)   (cong hoi kha nang :348, cong bieu do :1709)
  khong_llm: _followup_without_llm(cau)  (nhanh m_time cu)
  hoi_tiep : dau hieu hoi tiep yeu cua _data_request_strength (followup_patt cu)
Ca lech phai nam trong LECH_CO_LY_DO (kem ly do); muc thua (khong con lech) cung SAI de dict khong cu.

Chay:  python tests/test_b65_4b_bang.py            (tu thu muc Backend)
       ... | python tests/test_b65_4b_bang.py --stdin   (moi dong mot cau that; chi in SO lech + mau da an danh)
"""
import glob
import inspect
import io
import json
import logging
import os
import re
import sys
import unicodedata
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

ENV = {
    "BACKEND": "groq", "API_KEYS": "khoa-thu-b65-4b", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "DW_READ_ENABLED": "false", "DATABASE_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1", "DJVN": "http://127.0.0.1:1"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_TOKEN": "tokB654b",
    "DATABASE_URL": "postgresql://b654b:x@127.0.0.1:1/khong_co",
}
os.environ.update(ENV)

import yaml  # noqa: E402

from app import app as appmod  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

logging.disable(logging.CRITICAL)
TODAY = date(2026, 10, 13)

# =====================================================================================================
# DONG BANG a2bc113 (app.py :925-936, :1187-1299, :1530) — KHONG sua, chi de so sanh.
# =====================================================================================================
_TIME_PHRASE_CU = (
    r"(h[oô]m\s*(nay|qua)|ng[aà]y\s*mai|tu[aầ]n\s*(n[aà]y|tr[uư][oớ]c|r[oồ]i)|"
    r"th[aá]ng\s*(n[aà]y|tr[uư][oớ]c|\d{1,2})(\s*[/-]\s*\d{4})?|"
    r"qu[yý]\s*(n[aà]y|tr[uư][oớ]c|[1-4])|n[aă]m\s*(nay|ngo[aá]i|\d{4})|"
    r"th[uứ]\s*[2-7]|ch[uủ]\s*nh[aậ]t|\d{1,2}\s*[/-]\s*\d{1,2}\s*[/-]\s*\d{4}|"
    r"\d{4}-\d{2}-\d{2}|t[uừ]\s*ng[aà]y|[đd][eế]n\s*ng[aà]y|"
    r"today|yesterday|tomorrow|this\s+(week|month|quarter|year)|"
    r"last\s+(week|month|quarter|year)|ytd|mtd|"
    r"t[uừ]\s*[đd][aầ]u\s*(n[aă]m|th[aá]ng|tu[aầ]n|qu[yý])|"
    r"[đd][eế]n\s*(gi[oờ]|nay|hi[eệ]n\s*t[aạ]i|b[aâ]y\s*gi[oờ])|"
    r"\d+\s*(ng[aà]y|tu[aầ]n|th[aá]ng|n[aă]m)\s*(g[aầ]n\s*nh[aấ]t|qua|tr[uư][oớ]c)|"
    r"g[aầ]n\s*[đd][aâ]y|d[aạ]o\s*n[aà]y|v[uừ]a\s*qua|so\s*v[oớ]i\s*(tu[aầ]n|th[aá]ng|n[aă]m)|"
    r"[đd][aầ]u\s*n[aă]m|cu[oố]i\s*(th[aá]ng|n[aă]m|tu[aầ]n)|since|so\s*far|"
    r"year[\s-]*to[\s-]*date|month[\s-]*to[\s-]*date)"
)


def has_cu(text):
    return bool(re.search(_TIME_PHRASE_CU, str(text or ""), re.IGNORECASE))


def keep_time_cu(original, rewritten):
    if has_cu(original):
        return rewritten
    if not has_cu(rewritten):
        return rewritten
    cleaned = re.sub(_TIME_PHRASE_CU, " ", str(rewritten), flags=re.IGNORECASE)
    cleaned = re.sub(r"(?:t[uừ]|[đd][eế]n|trong|v[aà]o)\s+(?=,|$|\s)", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[ ]{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+,", ",", cleaned).strip(" ,")
    if len(cleaned.split()) < 2:
        return rewritten
    return cleaned


_ABS_RANGE_CU = (
    r"(?:t[ừu]\s*(?:ng[àa]y\s*)?)?\d{1,2}\s*/\s*\d{1,2}(?:\s*/\s*\d{4})?"
    r"\s*(?:[đd][ếe]n|-|~|to)\s*(?:ng[àa]y\s*)?\d{1,2}\s*/\s*\d{1,2}(?:\s*/\s*\d{4})?"
)
_ABS_ONE_CU = r"ng[àa]y\s*\d{1,2}\s*/\s*\d{1,2}(?:\s*/\s*\d{4})?"


def day_tokens_cu(text):
    out = set()
    for d, m in re.findall(r"(?<![\d/])(\d{1,2})\s*/\s*(\d{1,2})(?!\d)", str(text or "")):
        di, mi = int(d), int(m)
        if 1 <= di <= 31 and 1 <= mi <= 12:
            out.add((di, mi))
    return out


def keep_dates_cu(original, rewritten):
    m = re.search(_ABS_RANGE_CU, str(original or ""), re.IGNORECASE) or \
        re.search(_ABS_ONE_CU, str(original or ""), re.IGNORECASE)
    if not m:
        return rewritten
    want = day_tokens_cu(m.group(0))
    if want and want <= day_tokens_cu(rewritten):
        return rewritten
    phrase = m.group(0).strip()
    cleaned = re.sub(_TIME_PHRASE_CU, " ", str(rewritten), flags=re.IGNORECASE)
    cleaned = re.sub(_ABS_RANGE_CU, " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(?:t[uừ]|[đd][eế]n|trong|v[aà]o)\s+(?=,|$|\s)", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[ ]{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+,", ",", cleaned).strip(" ,")
    if len(cleaned.split()) < 2:
        return rewritten
    m_fac = re.search(r",\s*nh[àa]\s*m[áa]y\s+\S+\s*$", cleaned, re.IGNORECASE)
    return (cleaned[:m_fac.start()] + " " + phrase + cleaned[m_fac.start():]) if m_fac else f"{cleaned} {phrase}"


_REL_CU = (
    r"(h[oô]m\s*nay|h[oô]m\s*qua|tu[aầ]n\s*n[aà]y|tu[aầ]n\s*tr[uư][oớ]c|"
    r"th[aá]ng\s*n[aà]y|th[aá]ng\s*tr[uư][oớ]c|qu[yý]\s*n[aà]y|qu[yý]\s*tr[uư][oớ]c|"
    r"n[aă]m\s*nay|n[aă]m\s*ngo[aá]i|"
    r"today|yesterday|this\s+(?:week|month|quarter|year)|last\s+(?:week|month|quarter|year))"
)


def keep_period_cu(original, rewritten):
    m = re.search(_REL_CU, str(original or ""), re.IGNORECASE)
    if not m:
        return rewritten
    phrase = m.group(0)
    if re.search(re.escape(phrase), str(rewritten or ""), re.IGNORECASE):
        return rewritten
    cleaned = re.sub(_TIME_PHRASE_CU, " ", str(rewritten), flags=re.IGNORECASE)
    cleaned = re.sub(r"(?:t[uừ]|[đd][eế]n|trong|v[aà]o)\s+(?=,|$|\s)", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[ ]{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+,", ",", cleaned).strip(" ,")
    if len(cleaned.split()) < 2:
        return rewritten
    return f"{cleaned} {phrase}"


def khong_llm_cu(text):
    """_followup_without_llm a2bc113 (nguyen ham)."""
    t = str(text or "").strip().lower()
    if not t:
        return False
    try:
        _nfd = unicodedata.normalize("NFD", t)
        t_ascii = "".join(ch for ch in _nfd if unicodedata.category(ch) != "Mn")
    except Exception:
        t_ascii = t
    try:
        from app.planner.domain_registry import get_registry
        reg = get_registry()
        if reg.canonical_entity(t, fallback=None) or reg.parse_group_by(t) or reg.parse_metrics(t):
            return True
    except Exception:
        pass
    _marker = (r"(the\s*con|con\s+.{0,20}\s*thi\s*sao|con\s+.{0,25}\s*the\s*nao|"
               r"how\s+about|what\s+about|con\s+[a-z0-9_]{2,16}\s*\?)")
    if re.search(_marker, t) or re.search(_marker, t_ascii):
        return True
    m_time = re.search(r"(hôm\s*nay|hôm\s*qua|hom\s*nay|hom\s*qua|tuần\s*(này|trước)|tuan\s*(nay|truoc)|"
                       r"tháng\s*(này|trước|\d{1,2})|thang\s*(nay|truoc|\d{1,2})|quý\s*(này|trước)|"
                       r"năm\s*(nay|ngoái)|thứ\s*[2-7]|chủ\s*nhật|today|yesterday|this\s+week|last\s+week)", t)
    if m_time:
        rest = (t[:m_time.start()] + " " + t[m_time.end():])
        rest = re.sub(r"[^\w\s]", " ", rest)
        rest_tokens = [w for w in rest.split() if w not in
                       ("nhé", "nhe", "đi", "di", "thì", "thi", "sao", "vậy", "vay", "à", "a",
                        "cho", "mình", "minh", "xem", "với", "voi", "ạ", "the", "thế")]
        if len(rest_tokens) <= 2:
            return True
    return False


_FOLLOWUP_PATT_CU = r"(thế\s*còn|the\s*con|còn\s.*\s*thì\s*sao|con\s.*\s*thi\s*sao|còn\s.*\s*thế\s*nào|con\s.*\s*the\s*nao|còn\s+tháng|con\s+thang|tháng\s+\d{1,2}(?:\s*/\s*\d{4})?|thang\s+\d{1,2}(?:\s*/\s*\d{4})?|năm\s+\d{4}|nam\s+\d{4}|tuần\s*(này|trước|rồi)|tuan\s*(nay|truoc|roi)|hôm\s*(nay|qua)|hom\s*(nay|qua)|quý\s*(này|trước)|quy\s*(nay|truoc)|năm\s*(nay|ngoái)|nam\s*(nay|ngoai)|this\s+(week|month|year)|last\s+(week|month|year)|today|yesterday|how\s+about|what\s+about)"


def _ascii(t):
    try:
        return "".join(ch for ch in unicodedata.normalize("NFD", t) if unicodedata.category(ch) != "Mn")
    except Exception:
        return t


def hoi_tiep_cu(text):
    t = str(text or "").strip().lower()
    return bool(t) and bool(re.search(_FOLLOWUP_PATT_CU, t) or re.search(_FOLLOWUP_PATT_CU, _ascii(t)))


# =====================================================================================================
# MOI (app.py hien tai)
# =====================================================================================================
def _goi(f, o, r):
    # truoc khi doi, ham cu chi nhan (original, rewritten); sau khi doi nhan them today
    if "today" in inspect.signature(f).parameters:
        return f(o, r, today=TODAY)
    return f(o, r)


def has_moi(text):
    f = appmod._has_time_phrase
    if "today" in inspect.signature(f).parameters:
        return f(text, today=TODAY)
    return f(text)


def hoi_tiep_moi(text):
    f = getattr(appmod, "_dau_hieu_hoi_tiep", None)
    if f is None:                                     # chua doi: followup_patt con nam trong app.py
        return hoi_tiep_cu(text)
    t = str(text or "").strip().lower()
    return bool(t) and f(t, today=TODAY)


def _patt_manh():
    """patt / patt_ascii (tu khoa du lieu "strong") cua _data_request_strength — KHONG doi o B65-4b (chuyen
    B65-5), doc nguyen van tu app.py de bang hoi_tiep so KET QUA cua cong (strong / followup / "")."""
    import ast
    src = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
    out = []
    for ten in ("patt", "patt_ascii"):
        m = re.search(r"^\s+%s = (r\".*\")\s*$" % ten, src, re.M)
        out.append(ast.literal_eval(m.group(1)))
    return out


PATT, PATT_ASCII = _patt_manh()


def cuong_do(text, hoi_tiep):
    """Mo phong _data_request_strength (bo nhanh lenh ve bieu do / lenh bang — khong lien quan thoi gian)."""
    t = str(text or "").strip().lower()
    if not t:
        return ""
    if re.search(PATT, t) or re.search(PATT_ASCII, _ascii(t)):
        return "strong"
    try:
        from app.planner.domain_registry import get_registry
        if get_registry().priority_entity(t):
            return "strong"
    except Exception:
        pass
    return "followup" if hoi_tiep(text) else ""


def chuoi_cu(o, r):
    e = appmod._keep_user_factory(o, r)
    e = keep_time_cu(o, e)
    e = keep_period_cu(o, e)
    e = keep_dates_cu(o, e)
    return appmod._keep_user_central_time(o, e, TODAY)


def chuoi_moi(o, r):
    e = appmod._keep_user_factory(o, r)
    e = _goi(appmod._keep_user_time, o, e)
    e = _goi(appmod._keep_user_period, o, e)
    e = _goi(appmod._keep_user_dates, o, e)
    return appmod._keep_user_central_time(o, e, TODAY)


def ky(cau):
    f = te.find(cau, TODAY)
    hl = any(x["loai"] == "hoi_lai" for x in te.hieu_thoi_gian(cau, TODAY))
    return ((f["from"], f["to"]) if f else None, hl)


def viet_lai(o):
    """4 kieu LLM viet lai gia (dung bo doc trung tam de bo ky, khong regex rieng)."""
    goc = te.bo_cum_thoi_gian(o, TODAY) or o
    return [o + ", nhà máy FAC01",
            goc + " tháng 1/2026",
            goc,
            goc + " từ 01/10/2026 đến 13/10/2026, nhà máy FAC01"]


def nguon_cau():
    out = []
    files = sorted(glob.glob(os.path.join(BACKEND, "tests", "eval", "cases_*.yaml"))) + \
        sorted(glob.glob(os.path.join(BACKEND, "tests", "*user_style*.yaml")))

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("question", "input", "cau_hoi") and isinstance(v, str) and v.strip():
                    out.append(v.strip())
                else:
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    for f in files:
        with open(f, encoding="utf-8") as fh:
            walk(yaml.safe_load(fh))
    seen, uniq = set(), []
    for c in out:
        if c not in seen:
            seen.add(c)
            uniq.append(c)
    return uniq


def find_khong_mo_ho(cau):
    """find() khi bo cac muc YAML luot 2 them (ky_mo_ho) = find() cua a2bc113 tren cau nay."""
    goc = te._load
    cfg = dict(goc())
    cfg["entries"] = [e for e in cfg["entries"] if e["key"] != "ky_mo_ho"]
    te._load = lambda: cfg
    try:
        return ky(cau)[0]
    finally:
        te._load = goc


def so_sanh(caus):
    """{khoa: (cu, moi)} cho moi ca lech. khoa = 'bang|cau|kieu'."""
    lech = {}
    for o in caus:
        # muc ky_mo_ho yeu: khong duoc doi ky cua cau da co moc
        a, b = find_khong_mo_ho(o), ky(o)[0]
        if a != b:
            lech["find_goc|%s|-" % o] = (a, b)
        a, b = has_cu(o), has_moi(o)
        if a != b:
            lech["co_tg|%s|-" % o] = (a, b)
        a, b = khong_llm_cu(o), appmod._followup_without_llm(o)
        if a != b:
            lech["khong_llm|%s|-" % o] = (a, b)
        a, b = cuong_do(o, hoi_tiep_cu), cuong_do(o, hoi_tiep_moi)
        if a != b:
            lech["hoi_tiep|%s|-" % o] = (a, b)
        for i, r in enumerate(viet_lai(o)):
            a, b = ky(chuoi_cu(o, r)), ky(chuoi_moi(o, r))
            if a != b:
                lech["chuoi|%s|%d" % (o, i)] = (a, b)
    return lech


# Ca lech DA GIAI THICH: khoa -> ly do. Them ca moi chi khi hieu vi sao va cach moi khong te hon.
_LD_EN = ("ky viet tieng Anh ('in August 2026'): regex cu khong biet ten thang Anh nen coi cau goc KHONG co ky "
          "va cat ky LLM viet; bo doc trung tam doc duoc -> xu ly nhu cau Viet 'thang 8/2026' (a2bc113 voi cau Viet "
          "cung giu cau LLM). LLM that chep 'August 2026'; kieu 1/3 la LLM gia doi sang ky khac.")
_LD_DEN_NGAY = ("'so lieu den ngay nao?' la hoi ve do moi du lieu, khong noi ky: regex cu bat 'den ngay' nhu cum "
                "thoi gian nen GIU ky LLM tu bia; nay cat ky bia (dung muc dich _keep_user_time).")
_LD_HOM_NGAY = ("ngay d/m/yyyy khong co chu 'ngay' ('hom 20/08/2026'): regex cu (_ABS_DATE_ONE can 'ngay') khong "
                "giu nen LLM doi sang thang 1 / bo ky / khoang khac van lot; nay giu dung ngay 20/08/2026.")
_LD_HOI_TIEP = ("cau co moc ngay ro (05/08/2026, 'tu 5/9 den 20/9/2026') nhung khong tu khoa 'strong': regex cu "
                "khong thay ngay -> '' (coi nhu xa giao); nay la tin hieu YEU 'followup' (van phai duoc rewriter "
                "xac nhan truoc khi goi planner), chi o nhanh du phong khi bo chon tra None.")
_LD_TUONG_DOI_VA_NGAY = ("cau vua co tu tuong doi ('hom nay') vua co ngay tuyet doi ('15/10/2026'): regex cu chi "
                         "giu 'hom nay' (= TODAY 13/10) va cat mat ngay nguoi dung ghi -> ky sai 13/10; span bo doc "
                         "trung tam gop ca cum thanh mot ky = ngay tuyet doi 15/10 (ngay ghi ro thang tu tuong doi).")
_LD_HOI_TIEP_KHUNG_GIO = (_LD_HOI_TIEP + " Cung lop voi cau co khung gio 'tu luc HHhMM den HHhMM ngay d/m/yyyy': "
                          "'followup' o day KHONG phai hoi tiep bang cu ma la 'co the la cau du lieu' -> qua rewriter; "
                          "'' cu day cau tu du (may + thuoc do + ngay) sang chat LLM tu bia.")
_LD_NAY_GIUA_CAU = ("B65-8 L2: 'nay' dung rieng GIUA cau co dau ('san luong TMS nay the nao') = hom nay (eval H1859: "
                    "cu hoi lai ky du nguoi dung da noi). 'nay' dau cau (loi chao) va cau khong dau giu nhu cu.")
_LD_KHUNG_GIO_HOM_NAY = ("B65-8 L2: khung gio 'tu luc 19h04 den 20h04' khong kem ngay = hom nay + gio_tu/gio_den (cu "
                         "khong thay ky -> coi nhu khong co thoi gian / xa giao); co ky thi la tin hieu YEU 'followup' "
                         "nhu cac cau co ngay ro (_LD_HOI_TIEP).")

_LD_LATEST_DATE = ("'What is the latest date in the data?' hoi ve do moi du lieu: 'latest' khop muc "
                   "latest_day_with_data cua bo doc trung tam (GAN-NHAT, GS E249) nen co_tg=True (regex cu "
                   "khong biet 'latest' nen coi nhu khong co ky). Cung cum do lam _dau_hieu_hoi_tiep tra True "
                   "(tin hieu YEU: moi cau co cum thoi gian trung tam deu la 'followup', khong chi cau co "
                   "dau hieu hoi tiep 'the con / what about') -> cuong_do='followup', nghia la 'co the la cau "
                   "du lieu, rewriter phai xac nhan truoc khi goi planner', khong phai 'cau nay phu thuoc "
                   "ngu canh luot truoc' (cung lop _LD_HOI_TIEP).")



_LD_THANG_SAU = ("B65-8b: 'thang sau' / 'tuan sau' / 'ngay mai' nay la ky TUONG LAI doc duoc (next_month...), regex cu khong "
                 "biet nen coi cau goc la KHONG co ky. Co ky thi cong cu chon theo ky va bao 'chua toi' (khong goi MES).")
LECH_CO_LY_DO = {
    "co_tg|dự báo sản lượng tháng sau là bao nhiêu|-": _LD_THANG_SAU,
    "co_tg|production by line in August 2026|-": _LD_EN,
    "chuoi|production by line in August 2026|1": _LD_EN,
    "chuoi|production by line in August 2026|3": _LD_EN,
    "co_tg|production output of TMS in August 2026 by line|-": _LD_EN,
    "chuoi|production output of TMS in August 2026 by line|1": _LD_EN,
    "chuoi|production output of TMS in August 2026 by line|3": _LD_EN,
    "co_tg|số liệu đến ngày nào?|-": _LD_DEN_NGAY,
    "chuoi|số liệu đến ngày nào?|1": _LD_DEN_NGAY,
    "chuoi|số liệu đến ngày nào?|3": _LD_DEN_NGAY,
    "chuoi|Con hàng khách trả về hôm 20/08/2026 dùng lô vật tư nào, chạy máy nào, ca nào?|1": _LD_HOM_NGAY,
    "chuoi|Con hàng khách trả về hôm 20/08/2026 dùng lô vật tư nào, chạy máy nào, ca nào?|2": _LD_HOM_NGAY,
    "chuoi|Con hàng khách trả về hôm 20/08/2026 dùng lô vật tư nào, chạy máy nào, ca nào?|3": _LD_HOM_NGAY,
    "hoi_tiep|Con hàng khách trả về hôm 20/08/2026 dùng lô vật tư nào, chạy máy nào, ca nào?|-": _LD_HOI_TIEP,
    "hoi_tiep|Lô vật tư NCC giao ngày 05/08/2026 đã vào những sản phẩm nào rồi, đã xuất cho khách chưa?|-":
        _LD_HOI_TIEP,
    "hoi_tiep|Tra trong kho dữ liệu: từ 5/9 đến 20/9/2026 mỗi ca quét|-": _LD_HOI_TIEP,
    "hoi_tiep|Tra trong kho dữ liệu: từ 5/9 đến 20/9/2026 mỗi ca quét bao nhiêu lượt?|-": _LD_HOI_TIEP,
    "chuoi|ngày hôm nay 15/10/2026|3": _LD_TUONG_DOI_VA_NGAY,
    "hoi_tiep|kiểm tra giúp a máy airleak test 1 từ lúc 19h04 đến 20h04 ngày 15/10/2026 có bao nhiêu số serial "
    "lên hệ thống|-": _LD_HOI_TIEP_KHUNG_GIO,
    # B65-8 L2 (dieu phoi 17/10, eval H1859): hai lop cau moi co ky
    "co_tg|Bạn thấy sản lượng TMS nay thế nào ?|-": _LD_NAY_GIUA_CAU,
    "co_tg|kiểm tra giúp a máy airleak test 1 từ lúc 19h04 đến 20h04 có bao nhiêu số serial lên hệ thống|-":
        _LD_KHUNG_GIO_HOM_NAY,
    "hoi_tiep|kiểm tra giúp a máy airleak test 1 từ lúc 19h04 đến 20h04 có bao nhiêu số serial lên hệ thống|-":
        _LD_KHUNG_GIO_HOM_NAY,
    "co_tg|What is the latest date in the data?|-": _LD_LATEST_DATE,
    "hoi_tiep|What is the latest date in the data?|-": _LD_LATEST_DATE,
}


def _an_danh(cau):
    """Chi giu cac cum thoi gian bo doc trung tam thay + so tu (khong lo noi dung cau that)."""
    cum = ["%s:%s" % (x["loai"], x.get("key")) for x in te.hieu_thoi_gian(cau, TODAY)]
    return "%d tu, cum=%s" % (len(cau.split()), ",".join(cum) or "-")


def chay_stdin():
    caus = []
    for ln in sys.stdin.read().splitlines():
        ln = ln.strip()
        if ln and ln not in caus:
            caus.append(ln)
    lech = so_sanh(caus)
    print("CAU THAT: %d cau (khong trung), %d ca lech" % (len(caus), len(lech)))
    dem = {}
    for k, (a, b) in lech.items():
        bang, cau, kieu = k.split("|", 2)
        mau = "%s kieu=%s %s cu=%s moi=%s" % (bang, kieu, _an_danh(cau), a, b)
        dem[mau] = dem.get(mau, 0) + 1
    for mau, n in sorted(dem.items(), key=lambda kv: -kv[1]):
        print("  %3d x %s" % (n, mau))
    return 0


def main():
    caus = nguon_cau()
    lech = so_sanh(caus)
    fails = 0
    chua = [k for k in lech if k not in LECH_CO_LY_DO]
    thua = [k for k in LECH_CO_LY_DO if k not in lech]
    for k in chua:
        fails += 1
        print("SAI  lech chua giai thich: %r cu=%r moi=%r" % (k, lech[k][0], lech[k][1]))
    for k in thua:
        fails += 1
        print("SAI  muc LECH_CO_LY_DO khong con lech (xoa di): %r" % k)
    print("Bang (A): %d cau x (3 + 4 viet lai), %d ca lech (%d da giai thich)"
          % (len(caus), len(lech), len(lech) - len(chua)))
    check_nguon = len(caus) >= 200
    if not check_nguon:
        fails += 1
        print("SAI  nguon cau qua it (%d) — doc yaml hong?" % len(caus))
    print("DAT — 0 loi" if fails == 0 else "HONG — %d loi" % fails)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(chay_stdin() if "--stdin" in sys.argv else main())
