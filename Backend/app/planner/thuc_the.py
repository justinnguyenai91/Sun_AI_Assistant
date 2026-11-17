"""B65-7: bo tra thuc the MOT CUA — nha may, may, ten goi (line / model / vat tu / cong doan / NCC).

Truoc day moi noi tu do nha may / may bang regex rieng (app.py, semantic_resolver, data_freshness, tool_selector,
ca_nhan...), moi noi mot kieu sai: hoi thoai 1860 ten may viet bang chu bi bo lang le vi _EQUIP_RE chi nhan ma; 1859
"the con <nha may> ?" khong ra nha may. Module nay gom luat ve mot cho; luot 2 moi noi cac cho goi cu vao day.

Nguyen tac:
  * Danh muc may sinh tu DU LIEU (core.dim_equipment qua dw_reader), khong co danh sach ten may trong ma / yaml.
  * Ten nha may chi lay tu factory_registry + env MES_FACTORY_BASE_URLS; khong luat lui regex (RA01 khong phai
    nha may chi vi trong giong ma).
  * Ten may viet lien / tach roi / gach noi nhu nhau (so khop tren khoa chi chu + so).
  * May KHONG danh so trong danh muc = may so 1 (luat chu SP 15/10).
  * Khong chac -> khong khop, khong doan: nhieu may khop -> mo_ho (hoi lai); sai so / may cua nha may khac ->
    khong_thay (+ goi y nha may), khong tu doi nha may.
  * Chi doc MAX_KY_TU ky tu dau cau; dau vao rac (None, so, surrogate le) khong nem loi.
Luat (tu loai, tu chi so, nguong) o config/chuan_hoa_ten.yaml.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from app.yaml_chat import nap_chat

from .factory_registry import api_code
from .scope_filters import _fold
from app.adapters import auth_plan as _ap_kb  # BAI 54 v5b (R4): LOI_KHAI_BAO noi len

logger = logging.getLogger(__name__)

_PATH = os.path.join(os.path.dirname(__file__), "..", "config", "chuan_hoa_ten.yaml")

KHOA_MAY = "equipmentCode"

# Doc truoc khi chay: chi tham so $1. DISTINCT ON + uu tien RUNNING nhu dw_reader (mot ma co the co ca dong DELETED
# lan RUNNING; ten lay theo ban RUNNING).
# 3.1e: the station name (core.dim_org) rides along so a machine choice list can show
# which station each code belongs to; no station -> NULL, the list keeps the code alone.
SQL_DANH_MUC_MAY = (
    "SELECT DISTINCT ON (equipment_code) equipment_code, equipment_name, equipment_class_name, line_id, state, "
    "(SELECT max(o.workstation_name) FROM core.dim_org o WHERE o.factory = d.factory "
    "AND o.workstation_id = d.workstation_id) AS workstation_name "
    "FROM core.dim_equipment d WHERE factory = $1 AND equipment_code IS NOT NULL "
    "ORDER BY equipment_code, state IS DISTINCT FROM 'RUNNING', equipment_id DESC NULLS LAST"
)

_cfg: Optional[Dict[str, Any]] = None


def _cfg_load() -> Dict[str, Any]:
    """Missing file -> empty rules (no extra match). A syntax error or
    duplicate key raises YamlChatLoi (fail fast, checked at startup)."""
    global _cfg
    if _cfg is not None:
        return _cfg
    raw: Dict[str, Any] = {}
    try:
        with open(_PATH, "r", encoding="utf-8") as f:
            raw = nap_chat(f) or {}
    except OSError as e:  # noqa: BLE001
        logger.exception("Khong nap duoc chuan_hoa_ten.yaml: %s", e)
        raw = {}
    may = raw.get("may") if isinstance(raw.get("may"), dict) else {}
    nm = raw.get("nha_may") if isinstance(raw.get("nha_may"), dict) else {}

    def _ds(d: Dict[str, Any], k: str) -> List[Tuple[str, ...]]:
        # moi tu -> tuple token da chuan: "thiet bi" la 2 token, so khop theo token khong theo chuoi con
        out = []
        for w in d.get(k) or []:
            toks = tuple(_tok_chuoi(chuan(str(w))))
            if toks and toks not in out:
                out.append(toks)
        return out

    def _so(d: Dict[str, Any], k: str, mac_dinh: int) -> int:
        try:
            return int(d.get(k, mac_dinh))
        except (TypeError, ValueError):
            return mac_dinh

    _cfg = {
        "may_tu_loai": _ds(may, "tu_loai"),
        "may_tu_chi_so": {t[0] for t in _ds(may, "tu_chi_so") if len(t) == 1},
        "may_tu_don_vi": {t[0] for t in _ds(may, "tu_don_vi") if len(t) == 1},
        "may_tu_noi": {t[0] for t in _ds(may, "tu_noi") if len(t) == 1},
        "may_khong_so": _so(may, "may_khong_so", 1),
        "so_toi_da_chu_so": max(1, _so(may, "so_toi_da_chu_so", 2)),
        "token_toi_da": max(1, _so(may, "token_toi_da", 6)),
        "tien_to_toi_thieu": max(1, _so(may, "tien_to_toi_thieu", 5)),
        "khoa_toi_thieu": max(1, _so(may, "khoa_toi_thieu", 3)),
        "cache_ttl_s": max(0, _so(may, "cache_ttl_s", 3600)),
        "cache_loi_s": max(0, _so(may, "cache_loi_s", 300)),
        "nm_tu_loai": _ds(nm, "tu_loai"),
        "nm_tu_bo_qua": {t[0] for t in _ds(nm, "tu_bo_qua") if len(t) == 1},
        "nm_tu_tat_ca": _ds(nm, "tu_tat_ca"),
        "ten_la_can_hoa_hoac_so": bool(nm.get("ten_la_can_hoa_hoac_so", True)),
        "ma_gach_so": bool(raw.get("ma_gach_so", True)),
        "ten_tran_trung_may": bool(raw.get("ten_tran_trung_may", True)),
        "max_ky_tu": max(1, _so(raw, "max_ky_tu", 500)),
    }
    return _cfg


# ---------------------------------------------------------------- chuan hoa

def _sach(s: Any) -> str:
    """NFC, bo Cf (ZWSP dinh sau ma: "FC01<ZWSP>" phai van la FC01 — B11b2v2(1)), Cc / surrogate le / U+FFFD thanh
    dau cach (cat token chu khong dan hai token lam mot). Khong phai chuoi -> rong."""
    if not isinstance(s, str) or not s:
        return ""
    out = []
    for ch in unicodedata.normalize("NFC", s):
        cat = unicodedata.category(ch)
        if cat == "Cf":
            continue
        out.append(" " if cat in ("Cc", "Cs", "Co", "Cn") or ch == "�" else ch)
    return "".join(out)


def _bo_dau_giu_hoa(s: str) -> str:
    """Nhu scope_filters._fold nhung GIU hoa / thuong (can de biet nguoi dung co go chu hoa ten nha may la)."""
    t = unicodedata.normalize("NFKD", s).replace("đ", "d").replace("Đ", "D")
    return "".join(ch for ch in t if unicodedata.category(ch) != "Mn")


def chuan(s: Any) -> str:
    """Khoa so khop: NFC, bo Cf, bo dau (_fold, ca chu toan khoang qua NFKD), chu thuong, gop khoang trang."""
    t = _fold(_sach(s))
    return re.sub(r"\s+", " ", t).strip()


_TOKEN_RE = re.compile(r"[^\W_]+")


def _tok_chuoi(s: str) -> List[str]:
    return _TOKEN_RE.findall(s)


def khoa_gon(s: Any) -> str:
    """Chi giu chu + so: "Ab-Cd  ef" = "abcd ef" = "ABCDEF" (luat chu SP: viet lien / tach nhu nhau)."""
    return "".join(_tok_chuoi(chuan(s)))


def _cat(text: Any) -> str:
    return text[:_cfg_load()["max_ky_tu"]] if isinstance(text, str) else ""


# Moi noi goi da gop khoang trang thanh mot dau cach -> " ?" du, va khong quet lai chuoi dau cach dai (\s* quet
# lai tu moi vi tri = binh phuong tren cau toan khoang trang).
_MA_GACH_SO_RE = re.compile(r" ?- ?\d")


def _la_ma_gach_so(s: str, end: int) -> bool:
    """Token ket thuc o `end` co "-<so>" theo sau -> la ma ("<CHU>-01"), khong phai tu / ten nha may (B09c2b5a)."""
    return _cfg_load()["ma_gach_so"] and _MA_GACH_SO_RE.match(s, end) is not None


def co_tu(text: Any, tu: Any) -> bool:
    """`tu` dung rieng thanh tu trong cau (ranh chu + so), KHONG tinh khi theo sau la "-<so>" (do la ma)."""
    k = chuan(tu)
    s = chuan(_cat(text))
    if not k or not s:
        return False
    for m in re.finditer(r"(?<![^\W_])" + re.escape(k) + r"(?![^\W_])", s):
        if not _la_ma_gach_so(s, m.end()):
            return True
    return False


def _cum_re(ds: List[Tuple[str, ...]]) -> str:
    """Danh sach tu (tuple token) -> mau regex; token noi bang khoang trang. Dai truoc."""
    cac = sorted({r"\s+".join(re.escape(t) for t in tu) for tu in ds}, key=len, reverse=True)
    return "|".join(cac)


# ---------------------------------------------------------------- nha may

_NM_CACHE: Dict[str, Any] = {}


def _ten_nha_may() -> Dict[str, str]:
    """{ten da biet (HOA): ma API}: khoa env MES_FACTORY_BASE_URLS + khoa va ma API cua factory_registry."""
    from . import factory_registry as fr
    from .scope_filters import known_factory_codes

    ten = {str(x).strip().upper() for x in (known_factory_codes() or set()) if str(x).strip()}
    try:
        ma = fr._codes()
        ten |= {str(x).strip().upper() for x in list(ma.keys()) + list(ma.values()) if str(x).strip()}
    except Exception:  # noqa: BLE001 — bang ma hong thi chi dung khoa env
        pass
    return {t: api_code(t) for t in ten}


def _nm_re(ten: Dict[str, str]):
    """Mau nhan moi ten nha may da biet, cho phep cach / gach giua ky tu ("dj vn 1"); nhu tool_selector._ten_nha_may_re.
    Cache theo bo ten: env doi (test) thi dung lai mau."""
    khoa = "|".join(sorted(ten))
    if _NM_CACHE.get("khoa") != khoa:
        ds = sorted(ten, key=len, reverse=True)
        mau = "|".join(r"[\s\-]*".join(re.escape(ch) for ch in x) for x in ds)
        _NM_CACHE["khoa"] = khoa
        _NM_CACHE["re"] = re.compile(r"(?<![A-Z0-9])(?:%s)(?![A-Z0-9])" % mau) if mau else None
    return _NM_CACHE.get("re")


def ten_hien_thi(ma: Any) -> str:
    """Ma API -> ten nguoi dung goi (-> khoa ngan khong gach duoi cua factory_registry). Khong co -> giu ma."""
    from . import factory_registry as fr

    a = api_code(str(ma or ""))
    try:
        for k, v in fr._codes().items():
            if v == a and k != a and "_" not in k:
                return k
    except Exception:  # noqa: BLE001
        pass
    return a


def la_ma_nha_may(code: Any) -> bool:
    """Ma / ten nha may da cau hinh (khong phan biet hoa thuong, bo Cf). Khong co luat lui regex: env rong -> chi
    ten cua factory_registry."""
    if not isinstance(code, str):
        return False
    k = _sach(code).strip().upper()
    return bool(k) and k in _ten_nha_may()


def ten_nha_may_go(text: Any) -> List[str]:
    """Ten nha may nguoi dung go (gon, HOA, dang routing key cua env / registry), theo thu tu xuat hien.

    Vo cho cac cho goi cu (app._first_factory_code, tool_selector, semantic_resolver, data_freshness) truoc day
    tu quet moi chuoi chu HOA + kiem ma nha may: noi goi van loc lai bang ham kiem cua minh nen tap
    nha may hop le KHONG doi (env co khoa nao thi chi khoa do), chi bo luat lui regex ("RA01" khong la nha may)."""
    try:
        return list(nha_may_trong_cau(text)["ten"])
    except Exception as e:  # noqa: BLE001 — dau vao rac / registry hong: coi nhu cau khong neu nha may
        logger.warning("thuc_the: ten_nha_may_go loi: %s", type(e).__name__)
        return []


_HAN_RE = re.compile(r'[\u1100-\u11ff\u3130-\u318f\uac00-\ud7a3]')


def _co_chu_han(s):
    return _HAN_RE.search(s) is not None


def _la_ky_tu_tu(ch):
    return ch == '_' or ch.isalnum()


# ---------------------------------------------------------------- tro tu Han (luat chung B110-V2)
# MOT nguon: ontology.khung.tro_tu_han (qua hieu_cau, nhu time_expressions._bo_tro_ko).
# Chuoi goi ham chung co hai dang: dang da chuan (_fold: Hangul tach thanh jamo) o
# thuc_the/ten_goi_map va dang goc (NFC) o scope_filters/nhieu_line, nen giu ca hai
# ban cua moi tro tu; chi ban khop voi dang cua chuoi moi duoc dung. Khong them danh
# sach viet tay o day hay o noi goi: them tro tu thi sua ontology.yaml.
_TRO_TU_HAN_CACHE = None


def _la_chu_han(ch):
    # Same five Hangul ranges as hieu_cau._la_ky_tu_hangul (shared definition
    # DE-KO-TACH-TOKEN-LATIN-HAN): syllables, Jamo, compatibility Jamo,
    # Jamo Ext-A, Jamo Ext-B.
    o = ord(ch)
    return (0x1100 <= o <= 0x11FF or 0x3130 <= o <= 0x318F or 0xAC00 <= o <= 0xD7A3
            or 0xA960 <= o <= 0xA97F or 0xD7B0 <= o <= 0xD7FF)


def _tro_tu_han_chi_muc():
    """(tuple tro tu, index theo ky tu dau, index theo ky tu cuoi), cache theo noi dung."""
    global _TRO_TU_HAN_CACHE
    try:
        from .hieu_cau import _khung_ontology

        khoa = tuple(str(w) for w in _khung_ontology().get('tro_tu_han') or [])
    except Exception:
        khoa = ()
    if _TRO_TU_HAN_CACHE is not None and _TRO_TU_HAN_CACHE[0] == khoa:
        return _TRO_TU_HAN_CACHE[1:]
    cac = []
    for w in khoa:
        if w:
            cac.append(w)
            f = _fold(w)
            if f and f != w:
                cac.append(f)
    cac = tuple(sorted(set(cac), key=len, reverse=True))
    theo_dau = {}
    theo_cuoi = {}
    for p in cac:
        theo_dau.setdefault(p[0], []).append(p)
        theo_cuoi.setdefault(p[-1], []).append(p)
    _TRO_TU_HAN_CACHE = (khoa, cac, theo_dau, theo_cuoi)
    return cac, theo_dau, theo_cuoi


def _tro_tu_han_tat_ca():
    """Tuple cac tro tu Han (NFC + _fold), dai truoc, de khop dai nhat truoc."""
    return _tro_tu_han_chi_muc()[0]


def _do_dai_tro_tu_han(s, pos):
    """Do dai chuoi tro tu Han (ghep duoc) bat dau o pos; 0 neu khong co."""
    if not isinstance(s, str) or pos < 0 or pos >= len(s) or not _la_chu_han(s[pos]):
        return 0
    _cac, theo_dau, _theo_cuoi = _tro_tu_han_chi_muc()
    tong = 0
    while True:
        if pos + tong >= len(s):
            return tong
        dai = 0
        for p in theo_dau.get(s[pos + tong], ()):
            if s.startswith(p, pos + tong):
                dai = len(p)
                break
        if not dai:
            return tong
        tong += dai


def _do_dai_tro_tu_han_ranh(s, pos):
    """Do dai tro tu Han o pos, chi khi no la mot token tron (sau no la het chuoi /
    khoang / dau cau, khong phai chu cai tiep noi mot tu Han khac: mot am tiet Han
    dung dau mot tu khac khong phai tro tu, B102c1-dong ko-jinanju)."""
    dai = _do_dai_tro_tu_han(s, pos)
    if not dai:
        return 0
    sau = pos + dai
    if sau < len(s) and (s[sau].isalpha() or s[sau].isdigit() or s[sau] == '_'):
        return 0
    return dai


def _bo_tro_tu_cuoi(s, end):
    """Vi tri ket thuc sau khi bo chuoi tro tu Han dinh o cuoi s[:end]; bang end neu khong co."""
    if not isinstance(s, str) or end <= 0 or not _la_chu_han(s[end - 1]):
        return end
    _cac, _theo_dau, theo_cuoi = _tro_tu_han_chi_muc()
    j = end
    while j > 0:
        dai = 0
        for p in theo_cuoi.get(s[j - 1], ()):
            if j >= len(p) and s[j - len(p):j] == p:
                dai = len(p)
                break
        if not dai:
            return j
        j -= dai
    return j


def _mau_khong_b_cuoi(mau_ten):
    """Mau ten bo \\b cuoi (neu co): \\b that bai truoc chu Han (ca ma va tro tu deu la \\w)."""
    return mau_ten[:-2] if mau_ten.endswith(r'\b') else mau_ten


def _token_truoc(s, ks, mau_ten):
    j = ks
    while j > 0 and s[j - 1].isspace():
        j -= 1
    if j <= 0:
        return None
    # Ten dinh tro tu (ma + tro tu): bo tro tu o cuoi truoc khi khop, ten tra ve
    # sach va ket thuc truoc tro tu. Token chi la tro tu thi khong co ten.
    j = _bo_tro_tu_cuoi(s, j)
    if j <= 0:
        return None
    m = re.search('(?:' + mau_ten + r')\s*$', s[:j])
    if not m or not m.group(0):
        m = re.search('(?:' + _mau_khong_b_cuoi(mau_ten) + r')\s*$', s[:j])
    if not m or not m.group(0):
        return None
    a = m.start()
    if a > 0 and _la_ky_tu_tu(s[a - 1]):
        return None
    return (m.group(0), a, j)


def _token_sau(s, ke, mau_ten, phan_cach):
    m_sep = re.match(phan_cach, s[ke:])
    if not m_sep:
        return None
    pos = ke + m_sep.end()
    # Tu loai bi tro tu dong kin ngay sau no (tu loai + tro tu): cum tu loai da
    # ket thuc, token sau tro tu khong phai ten cua tu loai nay -> khong co ten sau.
    if _do_dai_tro_tu_han_ranh(s, pos) > 0:
        return None
    m = re.match(mau_ten, s[pos:])
    if m and m.group(0):
        tok, b = m.group(0), pos + m.end()
        b2 = _bo_tro_tu_cuoi(s, b) if b > pos else b
        if b2 > pos:
            return (s[pos:b2], pos, b2)
        if b2 == pos:
            return None
        return (tok, pos, b)
    # Mau ket thuc bang \b khong khop truoc tro tu: thu lai khong \b, chi nhan khi
    # ky tu tiep theo la ranh (het chuoi / khoang / dau cau) hoac tro tu, khong phai
    # chu/so Latin tiep noi (ma bi cat doi, vd 'LA01' trong 'LA012').
    mau2 = _mau_khong_b_cuoi(mau_ten)
    if mau2 == mau_ten:
        return None
    m = re.match(mau2, s[pos:])
    if not m or not m.group(0):
        return None
    b = pos + m.end()
    if b < len(s) and (_la_ky_tu_tu(s[b]) or s[b] == '_') and not _do_dai_tro_tu_han(s, b):
        return None
    return (m.group(0), pos, b)


def tim_cap_tu_loai(s, tu_loai, mau_ten, hop_le=None, da_biet=None, phan_cach_sau=r'\s+', co=0,
                    chi_han_truoc=False):
    '''Doc cap (tu loai, ten) hai chieu, dung chung cho moi bo doc (B110).

    s: chuoi da chuan hoa theo cach cua noi goi (thuc_the: NFKD/jamo; data_freshness: NFC/ghep;
    scope_filters/nhieu_line/ten_goi_map: dang cua rieng chung). tu_loai: [(mau_regex_tu_loai, loai)].
    mau_ten: regex cho token ten (khong gom nhom dat ten). Tra ve [(loai, ten, a, b, ka, kb)] theo thu
    tu xuat hien cua tu loai; moi lan xuat hien tu loai chi cho toi da mot cap.

    Luat huong: he chu cua TU LOAI quyet dinh huong chuan — tu loai Han (gom jamo) thi ten TRUOC
    tu loai, tu loai khac thi ten SAU tu loai. Neu phia chuan khong co token khop mau_ten, hoac token
    do khong hop le (hop_le tra False) va khong phai ten da biet (da_biet tra True), thi thu phia con lai:
    cau Han viet ten sau tu loai va cau en viet ten truoc tu loai (ABC factory) van doc duoc, con token
    da biet o phia chuan se giu cho (khong roi sang phia kia lay token khac, vd 2026nyeon sau congjang).
    Giua ten va tu loai cho khoang trang tuy y (ke ca dinh lien); phia sau tu loai theo phan_cach_sau
    cua noi goi. Tro tu Han (ontology.khung.tro_tu_han, B110-V2): tro tu dinh vao ten (ma + tro tu)
    bi tach khoi ten, tro tu dinh vao tu loai (tu loai + tro tu) dong kin cum tu
    loai (khong co ten sau), token chi la tro tu khong phai ten. Mau tu loai khong duoc chua
    nhom dat ten. chi_han_truoc=True (ten_goi_map): tu loai
    khong phai Han chi doc ten SAU no, khong roi ve phia truoc — tu loai Latin dung sau ung vien (vd
    'main box line ...') thuoc ve ten dung sau no, khong phai ung vien dung truoc no.'''
    if not isinstance(s, str) or not s or not tu_loai:
        return []
    thu_tu = sorted(range(len(tu_loai)), key=lambda i: -len(tu_loai[i][0]))
    mau = '|'.join('(?P<g%d>%s)' % (gi, tu_loai[i][0]) for gi, i in enumerate(thu_tu))
    try:
        rx = re.compile(mau, co)
    except re.error:
        return []
    out = []
    thay = set()
    for m in rx.finditer(s):
        gi = int(m.lastgroup[1:])
        _pat, loai = tu_loai[thu_tu[gi]]
        ka, kb = m.span()
        han = _co_chu_han(m.group(0))
        truoc = _token_truoc(s, ka, mau_ten)
        if chi_han_truoc and not han:
            truoc = None
        sau = None
        if ka == 0 or not _la_ky_tu_tu(s[ka - 1]):
            sau = _token_sau(s, kb, mau_ten, phan_cach_sau)
        ung = (truoc, sau) if han else (sau, truoc)
        chon = None
        for cand in ung:
            if cand is None:
                continue
            ten, a, b = cand
            if da_biet is not None and da_biet(ten, a, b):
                chon = cand
                break
            if hop_le is None or hop_le(ten, a, b):
                chon = cand
                break
        if chon is not None:
            ten, a, b = chon
            khoa = (loai, a, b)
            if khoa in thay:
                continue
            thay.add(khoa)
            out.append((loai, ten, a, b, ka, kb))
    return out


def nha_may_trong_cau(text: Any) -> Dict[str, Any]:
    """{"ma": [ma API theo thu tu xuat hien], "ten": [ten nguoi dung go, gon HOA], "tat_ca": bool, "la": [ten la]}.

    la = "nha may X" ma X khong phai nha may da biet -> noi goi hoi lai, khong lay nha may ngu canh tra so nha may
    khac. tat_ca = "tat ca / ca hai nha may", "all factories".
    """
    out: Dict[str, Any] = {"ma": [], "ten": [], "tat_ca": False, "la": []}
    cfg = _cfg_load()
    goc = re.sub(r"\s+", " ", _bo_dau_giu_hoa(_sach(_cat(text))))
    if not goc.strip():
        return out
    # doi hoa / thuong TUNG ky tu giu nguyen do dai ("ß".upper() = "SS") -> vi tri hai ban khop nhau
    hoa = "".join(c.upper() if len(c.upper()) == 1 else c for c in goc)
    ten = _ten_nha_may()
    mau = _nm_re(ten)
    vung: List[Tuple[int, int]] = []
    for m in (mau.finditer(hoa) if mau else ()):
        if _la_ma_gach_so(hoa, m.end()):
            continue
        t = re.sub(r"[\s\-]", "", m.group(0))
        if t not in ten:
            continue
        vung.append(m.span())
        if ten[t] not in out["ma"]:
            out["ma"].append(ten[t])
        # ten giu MOI ten khac nhau (ten prod va ten test co the cung ma API): noi goi cu (_keep_user_factory) can
        # biet bo viet lai doi ten nay sang ten kia
        if t not in out["ten"]:
            out["ten"].append(t)
    s = "".join(c.lower() if len(c.lower()) == 1 else c for c in goc)
    tu_nm = _cum_re(cfg["nm_tu_loai"])
    if not tu_nm:
        return out
    tu_all = _cum_re(cfg["nm_tu_tat_ca"])
    if tu_all and re.search(r"(?<![^\W_])(?:%s)\s+(?:%s)(?![^\W_])" % (tu_all, tu_nm), s):
        out["tat_ca"] = True
    tu_han = [tup for tup in cfg['nm_tu_loai'] if any(_co_chu_han(tok) for tok in tup)]
    tu_khac = [tup for tup in cfg['nm_tu_loai'] if not any(_co_chu_han(tok) for tok in tup)]
    ds_cap = [(p, 'nha_may') for p in (_cum_re(tu_khac), _cum_re(tu_han)) if p]

    def _hop_le_la(ten_tok, a, b):
        if any(x <= a < y for x, y in vung) or _la_ma_gach_so(s, b):
            return False
        tok_goc = goc[a:b]
        if ten_tok in cfg['nm_tu_bo_qua'] or len(tok_goc) < 2:
            return False
        if cfg['ten_la_can_hoa_hoac_so'] and not (sum(c.isupper() for c in tok_goc) >= 2 or any(c.isdigit() for c in tok_goc)):
            return False
        return True

    def _da_biet_la(ten_tok, a, b):
        cand = goc[a:b].upper()
        return cand in ten or (len(cand) >= 3 and any(k.startswith(cand) or cand.startswith(k) for k in ten))

    for _loai, _ten_tok, a, b, _ka, _kb in tim_cap_tu_loai(s, ds_cap, r'[^\W_]+', hop_le=_hop_le_la, da_biet=_da_biet_la):
        cand = goc[a:b].upper()
        if cand in ten or (len(cand) >= 3 and any(k.startswith(cand) or cand.startswith(k) for k in ten)):
            continue
        if cand not in out['la']:
            out['la'].append(cand)
    return out


# ---------------------------------------------------------------- may

def _bien_the(ten: str) -> List[str]:
    """Ten day du, phan trong ngoac, phan ngoai ngoac. Ngoac long nhau: lay tu "(" dau toi ")" cuoi."""
    out = [ten]
    a, b = ten.find("("), ten.rfind(")")
    if a >= 0:
        out.append(ten[:a])
        if b > a:
            out.append(ten[a + 1:b])
    return out


def _tach_so(toks: List[str], so_cs: int) -> Tuple[List[str], Optional[int]]:
    """Token roi cuoi gom 1..so_cs chu so -> so may. "-110" (3 chu so) la mot phan ten, khong phai so may."""
    if len(toks) >= 2 and toks[-1].isdigit() and len(toks[-1]) <= so_cs:
        return toks[:-1], int(toks[-1])
    return toks, None


def _chi_muc(rows: List[Dict[str, Any]], cfg: Dict[str, Any]):
    """(khoa ten -> [chi so dong], ma may (chuan) -> chi so dong, so may cua tung dong)."""
    theo_khoa: Dict[str, List[int]] = {}
    theo_ma: Dict[str, int] = {}
    so: List[int] = []
    for i, r in enumerate(rows):
        ma = str(r.get("equipment_code") or "").strip()
        theo_ma.setdefault(chuan(ma), i)
        ten = r.get("equipment_name")
        ten = ten if isinstance(ten, str) else ""
        so_may = None
        bt = _bien_the(ten)
        # so may: uu tien phan trong ngoac (ten mo ta), roi ten day du, roi phan ngoai ngoac
        for v in (bt[2:] + bt[:2]):
            _, n = _tach_so(_tok_chuoi(chuan(v)), cfg["so_toi_da_chu_so"])
            if n is not None:
                so_may = n
                break
        so.append(so_may if so_may is not None else cfg["may_khong_so"])
        lop = r.get("equipment_class_name")
        for v in bt + ([lop] if isinstance(lop, str) else []):
            base, _ = _tach_so(_tok_chuoi(chuan(v)), cfg["so_toi_da_chu_so"])
            k = "".join(base)
            if len(k) < cfg["khoa_toi_thieu"] or k.isdigit():
                continue
            lst = theo_khoa.setdefault(k, [])
            if i not in lst:
                lst.append(i)
    return theo_khoa, theo_ma, so


def _lua_chon(rows: List[Dict[str, Any]], idx: List[int]) -> List[Dict[str, Any]]:
    out, seen = [], set()
    for i in sorted(idx, key=lambda j: str(rows[j].get("equipment_code") or "")):
        r = rows[i]
        ma = str(r.get("equipment_code") or "").strip()
        if ma in seen:
            continue
        seen.add(ma)
        out.append({"ma": ma, "ten": str(r.get("equipment_name") or ""), "nha_may": r.get("_fac") or "",
                    "khoa": KHOA_MAY, "loai": "máy", "station": str(r.get("workstation_name") or "").strip()})
    return out


def _co_tu_loai_may(T: List[str], i: int, cfg: Dict[str, Any]) -> bool:
    for tu in cfg["may_tu_loai"]:
        n = len(tu)
        if i >= n and tuple(T[i - n:i]) == tu:
            return True
    return False


def _khong_phai_so_may(s: str, spans: List[Any], T: List[str], cfg: Dict[str, Any]) -> set:
    """Chi so token so KHONG duoc doc la so may: so dung truoc tu don vi ("2 ngay", "3 ca", "12 gio qua" = so luong /
    thoi gian), so am / gach dau ("test -1"). Doc nham thanh so may = chon may anh em sai mot cach lang le."""
    don_vi = cfg["may_tu_don_vi"]
    out = set()
    for k, m in enumerate(spans):
        if not T[k].isdigit():
            continue
        # "<CHU01>-040 thang 8": "040" dinh gach vao chu/so truoc la doan cua ten / ma may — so luong khong viet nhu
        # vay. Coi la so luong thi cum ten bi cat con "<chu01>" roi khop tien to ra moi may cung dau ten (eval H05.1:
        # 6 may thay vi 2). So 0 dau ("<chu01> 040") chi mien khi token lien truoc tron chu + so: "test 05 ngay",
        # "line 07 ngay", "line 1 02 ngay" van la so luong (nguoi ta van go "05 ngay") — doc thanh so may la tu chon
        # sai may, con giu so luong thi xau nhat la hoi lai. "<chu01>-010 08 gio": 08 dung sau mot so -> so luong.
        a = m.start()
        dinh_gach = a >= 2 and s[a - 1] == "-" and s[a - 2].isalnum()
        truoc = T[k - 1] if k > 0 else ""
        tron = any(c.isdigit() for c in truoc) and any(c.isalpha() for c in truoc)
        if dinh_gach or (len(T[k]) > 1 and T[k][0] == "0" and tron):
            pass
        elif k + 1 < len(T) and T[k + 1] in don_vi:
            out.add(k)
            continue
        # "-" (co the cach mot dau cach) dung truoc so ma truoc "-" khong phai chu / so: dau am, khong phai gach noi
        # trong ten ("test-1" van la so may 1)
        p = m.start() - 1
        if p >= 0 and s[p] == " ":
            p -= 1
        if p >= 0 and s[p] == "-" and (p == 0 or not s[p - 1].isalnum()):
            out.add(k)
    return out


def _do_ten(T: List[str], theo_khoa: Dict[str, List[int]], cfg: Dict[str, Any],
            khong_so: set) -> List[Tuple[List[int], List[int]]]:
    """Moi cum khop ten may, khong chong nhau (trai nhat, dai nhat truoc) -> [(chi so dong, [so nguoi dung neu])]."""
    out: List[Tuple[List[int], List[int]]] = []
    if not theo_khoa:
        return out
    n = len(T)
    i = 0
    while i < n:
        kq = None
        if not T[i].isdigit():
            kq = _khop_tai(T, i, theo_khoa, cfg, khong_so)
        if kq is None:
            i += 1
            continue
        idx, ds_so, het = kq
        out.append((idx, ds_so))
        i = het
    return out


def _la_so_may(T: List[str], j: int, so_cs: int, khong_so: set) -> bool:
    return j < len(T) and T[j].isdigit() and len(T[j]) <= so_cs and j not in khong_so


def _khop_tai(T, i, theo_khoa, cfg, khong_so):
    """Cum dai nhat bat dau o token i khop ten may -> (chi so dong, [so], token ke tiep sau cum); khong -> None."""
    n = len(T)
    so_cs = cfg["so_toi_da_chu_so"]
    tien_to = cfg["tien_to_toi_thieu"]
    chi_so = cfg["may_tu_chi_so"]
    noi = cfg["may_tu_noi"]
    tu_loai = _co_tu_loai_may(T, i, cfg)
    for L in range(min(cfg["token_toi_da"], n - i), 0, -1):
        span = T[i:i + L]
        if span[-1].isdigit() and (i + L - 1) in khong_so:
            continue    # "... test 2 ngay": cum co "2" khong phai ten may; cum ngan hon (bo "2") se thu sau
        base, so = _tach_so(span, so_cs)
        if so is not None and len(base) >= 2 and base[-1] in chi_so:
            base = base[:-1]          # "test so 2"
        if not base:
            continue
        k = "".join(base)
        thu: List[Tuple[str, Optional[int], bool]] = [(k, so, False)]
        if so is None:
            g = re.fullmatch(r"(.*\D)(\d{1,%d})" % so_cs, k)   # viet dinh "...test1"
            if g:
                # "...test2 ngay": so dinh truoc don vi cung la so luong
                dv = i + L < n and T[i + L] in cfg["may_tu_don_vi"]
                thu.append((g.group(1), None if dv else int(g.group(2)), False))
            thu.append((k, None, True))   # tien to
        for kk, ss, la_tien_to in thu:
            if (len(base) == 1 or la_tien_to) and not tu_loai:
                continue
            if la_tien_to:
                if len(kk) < tien_to:
                    continue
                idx = sorted({j for key, lst in theo_khoa.items() if key.startswith(kk) for j in lst})
            else:
                idx = list(theo_khoa.get(kk) or [])
            if not idx:
                continue
            het = i + L
            ds_so = [ss] if ss is not None else []
            if ss is None:
                # so dung sau ten: "... test so 2" (cum dai da thu truoc nen chi con dang co tu chi so)
                j = het
                if j < n and T[j] in chi_so:
                    j += 1
                if _la_so_may(T, j, so_cs, khong_so):
                    ds_so = [int(T[j])]
                    het = j + 1
            # "... test 1 va 2", "... test 1, 2": moi so noi tiep la mot may (khong bo "2" lang le)
            while ds_so:
                j = het
                if j < n and T[j] in noi:
                    j += 1
                if not _la_so_may(T, j, so_cs, khong_so):
                    break
                if int(T[j]) not in ds_so:
                    ds_so.append(int(T[j]))
                het = j + 1
            return idx, ds_so, het
    return None


def co_tu_loai_may(text: Any) -> bool:
    """Cau co tu loai may ("may", "machine", ... trong yaml) dung rieng. Noi goi chi mo danh muc nha may khac (de goi
    y) khi cau that su nhac mot may."""
    T = _tok_chuoi(chuan(_cat(text)))
    for tu in _cfg_load()["may_tu_loai"]:
        n = len(tu)
        if any(tuple(T[i:i + n]) == tu for i in range(len(T) - n + 1)):
            return True
    return False


def _ket_qua() -> Dict[str, Any]:
    return {"chon": None, "mo_ho": [], "nhieu": [], "khong_thay": False, "goi_y_nha_may": []}


def _ds_chon(chon: Any) -> set:
    if isinstance(chon, str):
        chon = [chon]
    if not isinstance(chon, (list, tuple)):
        return set()
    return {str(c).strip().upper() for c in chon if isinstance(c, (str, int))}


def _tim_trong(T: List[str], s: str, rows: List[Dict[str, Any]], cfg: Dict[str, Any], chon: Any,
               khong_so: set, ci: Any = None):
    """Tim trong mot tap dong -> (loai, [lua chon]) voi loai: "chon" (1 may), "nhieu" (cau neu >= 2 may khac nhau),
    "mo_ho" (mot ten ung nhieu may), "sai_so" (ten dung, so may khong co); khong nhac may -> None."""
    if not rows:
        return None
    theo_khoa, theo_ma, so = ci if ci is not None else _chi_muc(rows, cfg)
    nhac: List[List[Dict[str, Any]]] = []
    # 1) ma go thang ("<CHU>-<so>-<so>"): token roi hoac chuoi token noi bang gach
    for m in re.finditer(r"[^\W_]+(?:-[^\W_]+)*", s):
        for c in [m.group(0)] + m.group(0).split("-"):
            if c in theo_ma:
                nhac.append(_lua_chon(rows, [theo_ma[c]]))
                break
    # 2) ten
    sai_so = False
    for idx, ds_so in _do_ten(T, theo_khoa, cfg, khong_so):
        for ss in (ds_so or [None]):
            ung = idx if ss is None else [j for j in idx if so[j] == ss]
            if not ung:
                sai_so = True       # ten dung, so khong co -> khong doan may anh em
                continue
            # ban DELETED cung ten voi may con chay (ma cu cua may da thay): khong dua vao lua chon
            song = [j for j in ung if str(rows[j].get("state") or "").upper() != "DELETED"]
            nhac.append(_lua_chon(rows, song or ung))
    if sai_so:
        # mot so may nguoi dung neu khong ton tai: tra lai may con lai = lang le bo mot may -> hoi lai ca cau
        return "sai_so", []
    if not nhac:
        return None
    want = _ds_chon(chon)
    don: List[Dict[str, Any]] = []
    mo_ho: List[List[Dict[str, Any]]] = []
    for opts in nhac:
        if len(opts) > 1:
            hit = [o for o in opts if o["ma"].upper() in want]
            if len(hit) == 1:
                opts = hit
        if len(opts) == 1:
            if all(o["ma"] != opts[0]["ma"] for o in don):
                don.append(opts[0])
        else:
            mo_ho.append(opts)
    # ten mo ho ma cau da neu ro mot may trong do (ten + ma) -> da chot, khong hoi lai
    ma_don = {o["ma"] for o in don}
    mo_ho = [opts for opts in mo_ho if not any(o["ma"] in ma_don for o in opts)]
    if len(don) >= 2:
        return "nhieu", don         # liet ke >= 2 may: khong lang le lay mot
    if mo_ho:
        return "mo_ho", mo_ho[0]
    return "chon", don

_CI_CACHE: Dict[Tuple[int, str], Tuple[float, Any, Any]] = {}
_CI_TOI_DA = 16


def _chia_danh_muc(danh_muc: Any, fac: str, cfg: Dict[str, Any]):
    """(dong cua fac, dong nha may khac, chi muc hai ben). Cache theo (doi tuong danh muc, nha may), cung TTL
    _DM_CACHE: danh muc ~300 may, dung lai chi muc moi cau hoi thay vi tinh lai bien the ten (reviewer luot 1).
    Giu tham chieu danh muc trong cache va so `is`: id() co the bi tai dung sau khi danh muc cu bi thu hoi."""
    now = time.monotonic()
    k = (id(danh_muc), fac)
    hit = _CI_CACHE.get(k)
    if hit and hit[0] > now and hit[1] is danh_muc:
        return hit[2]
    trong, ngoai = [], []
    for r in danh_muc:
        if not isinstance(r, dict) or not str(r.get("equipment_code") or "").strip():
            continue
        rf = api_code(str(r.get("factory") or fac or ""))
        r2 = dict(r)
        r2["_fac"] = rf
        (trong if (not fac or rf == fac) else ngoai).append(r2)
    kq = (trong, ngoai, _chi_muc(trong, cfg) if trong else None, _chi_muc(ngoai, cfg) if ngoai else None)
    if len(_CI_CACHE) >= _CI_TOI_DA:
        _CI_CACHE.clear()
    _CI_CACHE[k] = (now + cfg["cache_ttl_s"], danh_muc, kq)
    return kq


def _ds_nha_may(ds: Any) -> set:
    """Tap ma API tu danh sach nha may co quyen (chuoi le / list). Gia tri khong phai chuoi bo qua: khong chac la
    co quyen thi coi nhu khong."""
    if isinstance(ds, str):
        ds = [ds]
    if not isinstance(ds, (list, tuple, set, frozenset)):
        return set()
    return {api_code(_sach(x).strip()) for x in ds if isinstance(x, str) and _sach(x).strip()}


def tim_may(text: Any, factory: Any, danh_muc: Any, chon: Any = None,
            nha_may_co_quyen: Any = None) -> Dict[str, Any]:
    """Ham thuan: {"chon": lua chon | None, "mo_ho": [lua chon], "nhieu": [lua chon], "khong_thay": bool,
    "goi_y_nha_may": [ten]}. nhieu = cau neu >= 2 may khac nhau (noi goi so sanh / hoi lai, khong lay mot).

    danh_muc: list dong {"factory", "equipment_code", "equipment_name", "equipment_class_name", ...} (nap_danh_muc_may);
    dong khong co "factory" coi la cua `factory`. factory rong -> tim tren moi nha may.
    khong_thay = cau CO nhac mot may nhung khong chot duoc: so may khong ton tai, hoac may chi co o nha may khac
    (goi_y_nha_may = nha may do; khong tu doi nha may). Cau khong nhac may: ca bon truong rong / False.
    nha_may_co_quyen: ma nha may nguoi hoi CO QUYEN (token MES da duoc MES xac nhan, noi goi kiem). Luat chu SP
    16/10: chi goi y nha may khac khi co quyen o do — ten nha may khong quyen la lo thong tin. None / rong = khong
    biet quyen = coi nhu khong quyen: van khong_thay nhung goi_y_nha_may rong.
    """
    out = _ket_qua()
    if not isinstance(danh_muc, (list, tuple)) or not danh_muc:
        return out
    cfg = _cfg_load()
    s = chuan(_cat(text))
    if not s:
        return out
    spans = list(_TOKEN_RE.finditer(s))
    T = [m.group(0) for m in spans]
    khong_so = _khong_phai_so_may(s, spans, T, cfg)
    fac = api_code(_sach(factory).strip())
    trong, ngoai, ci_t, ci_n = _chia_danh_muc(danh_muc, fac, cfg)
    kq = _tim_trong(T, s, trong, cfg, chon, khong_so, ci_t)
    if kq is None:
        kq2 = _tim_trong(T, s, ngoai, cfg, chon, khong_so, ci_n) if fac else None
        if kq2 is not None and kq2[1]:
            out["khong_thay"] = True
            duoc = _ds_nha_may(nha_may_co_quyen)
            out["goi_y_nha_may"] = sorted({ten_hien_thi(o["nha_may"]) for o in kq2[1]
                                           if o["nha_may"] and api_code(o["nha_may"]) in duoc})
        return out
    loai, opts = kq
    if loai == "sai_so":
        out["khong_thay"] = True
    elif loai == "chon":
        out["chon"] = opts[0]
    else:
        out[loai] = opts
    return out


# ---------------------------------------------------------------- ten goi tran trung ten may (B65-7 luot 4)

def _token_dau_may(ten: str) -> List[List[str]]:
    """Token cua tung bien the ten may, bo token dau co chu so (ma / so hieu dung truoc ten: "<ma> Abc B" ->
    [abc, b]) — so khop theo TOKEN DAU, khong theo chuoi con ("Xabc", "Abcx" khong phai "abc")."""
    out: List[List[str]] = []
    for v in _bien_the(ten):
        toks = _tok_chuoi(chuan(v))
        while toks and any(c.isdigit() for c in toks[0]):
            toks = toks[1:]
        if toks and toks not in out:
            out.append(toks)
    return out


def ten_tran_trung_may(text: Any, factory: Any, danh_muc: Any, chon: Any = None) -> Dict[str, Any]:
    """Ten goi da duyet (loai khong phai may) khop TRAN trong cau ma danh muc may co may cung ten o token dau
    ("<ten>" la ma cong doan nhung cung la dau ten may "<ten> A" / "<ten> B") -> chua biet nguoi dung noi gi.
    Luat cung "hoi lai khi thieu du kien": khong lay ten goi lang le.

    Tra {"hoi": [lua chon {"ma", "khoa", "loai", "ten"}]} (ma ten goi truoc, roi cac may) | {"bo_ten_goi": {khoa: ma},
    "may": [lua chon may da chon]} khi `chon` co ma may | {} (khong trung, da chon ma ten goi, tat luat, dau vao rac).
    Bat chuoc dung luat khop cua ten_goi_map.tim_ten_goi (cum dai truoc, tu loai, tu thong dung) de chi xet ten
    ma tim_ten_goi THAT SU se dat khoa."""
    cfg = _cfg_load()
    if not cfg["ten_tran_trung_may"] or not isinstance(text, str) or not isinstance(danh_muc, (list, tuple)) \
            or not danh_muc:
        return {}
    from . import ten_goi_map as tgm

    fac = api_code(_sach(factory).strip())
    names = tgm._load().get(fac) if fac else None
    s = tgm.chuan(text)[:tgm.MAX_KY_TU]
    if not names or not s:
        return {}
    trong = _chia_danh_muc(danh_muc, fac, cfg)[0]
    if not trong:
        return {}
    may_tok = [(i, _token_dau_may(str(r.get("equipment_name") or ""))) for i, r in enumerate(trong)]
    want = _ds_chon(chon)
    taken: List[Tuple[int, int]] = []
    for k, muc in names:
        lc = tgm._lua_chon(muc)
        loai_muc = {c["loai"] for c in lc}
        for m in re.finditer(r"(?<!\w)" + re.escape(k) + r"(?!\w)", s):
            a, b = m.span()
            if any(a < y and x < b for x, y in taken):
                continue
            loai = tgm._loai_truoc(s[max(0, a - tgm._CUA_SO_TU_LOAI):a], s[b:b + tgm._CUA_SO_TU_LOAI])
            if loai == "máy" and loai not in loai_muc and tgm._chi_la_may_bao_nhieu(text):
                loai = None
            if loai and loai not in loai_muc:
                continue            # khong chiem cho; tim_ten_goi hoi lai (sai_loai) / tim_may lo (may)
            if not loai and k in tgm.TEN_CAN_TU_TRUOC and len(loai_muc) < 2:
                continue
            taken.append((a, b))
            if loai or len(lc) != 1 or lc[0]["loai"] == "máy":
                continue            # co tu loai / ten mo ho (tim_ten_goi tu hoi) / ten goi da la may
            kt = _tok_chuoi(k)
            idx = [i for i, ds in may_tok if kt and any(t[:len(kt)] == kt for t in ds)]
            song = [i for i in idx if str(trong[i].get("state") or "").upper() != "DELETED"]
            if not idx:
                continue
            o = lc[0]
            opts = _lua_chon(trong, song or idx)
            if o["ma"].upper() in want:
                return {}
            hit = [x for x in opts if x["ma"].upper() in want]
            if hit:
                return {"bo_ten_goi": {o["khoa"]: o["ma"]}, "may": hit}
            return {"hoi": [{"ma": o["ma"], "khoa": o["khoa"], "loai": o["loai"], "ten_goi": o["ten_goi"],
                             "ten": o["ten_danh_muc"] or o["ten_goi"]}]
                    + [{"ma": x["ma"], "khoa": x["khoa"], "loai": x["loai"], "ten": x["ten"]} for x in opts]}
    return {}


def ma_nhieu_cung_khoa(kq: Any) -> Dict[str, List[str]]:
    """{khoa: [ma]} cho khoa co >= 2 ma DA KIEM trong danh muc (kq["chon"] cua phan_loai_ma_go). Moi tu noi ("hoac",
    "so voi", "vs", "과") deu tinh: ma da kiem cung loai la nguoi dung neu that, khong phai doan theo hinh dang —
    luat B07b vong 4: >= 2 ma -> khong loc khoa do, so toan pham vi + ghi chu, khong giu mot ma lang le."""
    ds = kq.get("chon") if isinstance(kq, dict) else None
    if not isinstance(ds, (list, tuple)):
        return {}
    theo: Dict[str, Dict[str, str]] = {}
    for c in ds:
        if not isinstance(c, dict):
            continue
        ma, khoa = c.get("ma"), c.get("khoa")
        if isinstance(ma, str) and ma.strip() and _khoa_ma(ma) and isinstance(khoa, str) and khoa:
            theo.setdefault(khoa, {}).setdefault(_khoa_ma(ma), ma.strip())
    return {k: list(d.values()) for k, d in theo.items() if len(d) >= 2}


# ---------------------------------------------------------------- danh muc tu kho

_DM_CACHE: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}


async def nap_danh_muc_may(factory: Any) -> List[Dict[str, Any]]:
    """Danh muc may cua mot nha may tu kho (core.dim_equipment), cache theo nha may. Kho loi -> [] + log: hanh vi nhu
    truoc B65-7 (khong nhan ten may), khong doan."""
    from app.adapters import dw_reader

    fac = api_code(_sach(factory).strip())
    if not fac:
        return []
    cfg = _cfg_load()
    now = time.monotonic()
    hit = _DM_CACHE.get(fac)
    if hit and hit[0] > now:
        return hit[1]
    try:
        async with dw_reader._ket_noi() as conn:
            rec = await asyncio.wait_for(conn.fetch(SQL_DANH_MUC_MAY, fac), dw_reader.COMMAND_TIMEOUT_S + 1)
        rows = []
        for r in rec or []:
            d = dict(r)
            d["factory"] = fac
            rows.append(d)
        _DM_CACHE[fac] = (now + cfg["cache_ttl_s"], rows)
        return rows
    except asyncio.CancelledError:
        raise
    except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
        raise
    except Exception as e:  # noqa: BLE001 — kho tat / mat ket noi / qua gio: khong nhan ten may, khong vo cau hoi
        logger.warning("thuc_the: khong nap duoc danh muc may %s: %s", fac, type(e).__name__)
        _DM_CACHE[fac] = (now + cfg["cache_loi_s"], [])
        return []


# ---------------------------------------------------------------- quyen nha may khac (luat chu SP 16/10)

# Ket qua "KHONG quyen" cua _token_ok khong duoc supply_service cache (no chi nho lan dat, 600 s) -> moi cau co ma
# la lai goi MES mot luot / nha may (tran 15 s). Nho ket qua am ngan han theo (sha256 token, routing): token vua
# duoc cap quyen chi cho toi da _QUYEN_AM_S giay.
_QUYEN_AM_S = 120.0
_QUYEN_AM: Dict[Tuple[str, str], float] = {}
_QUYEN_AM_TOI_DA = 256


async def nha_may_co_quyen(fac_api: Any, args: Any = None) -> List[str]:
    """Ma API cac nha may KHAC fac_api ma token MES nguoi hoi duoc MES xac nhan co quyen. Chi goi y "ma / ten nay
    co o nha may X" khi X nam trong day (luat chu SP 16/10) — app._kiem_ma_go va ca_nhan dung chung.

    Dung dung co che quyen doc kho: supply_service._token_ok voi routing key production cua nha may (luat "Backend
    doc kho: chi khi token MES hop le cho dung nha may"); thang kiem = ky cau hoi (args.to) nhu tra_kho. Khong token
    / token rong / MES tu choi / khong co base production / loi bat ky / tra khac True -> khong quyen. Khong tu dat
    danh sach quyen.

    BAI 54 v5: ai hoi = KHAI BAO (auth_plan.token_nguoi_hoi), khong con tham so token: truoc day kiem rong, khoa
    _QUYEN_AM va token gui _token_ok deu lay tu tham so -> nguoi goi truyen token khac khai bao (hoac "") la doi nguoi
    hoi. Chua khai / tron / token hong noi len (LOI_KHAI_BAO dung TRUOC MesAuthError: TokenHong la MesAuthError)."""
    import hashlib

    from app.adapters import auth_plan as _ap
    from app.adapters.errors import MesAuthError, la_loi_token
    from app.adapters.supply_service import get_supply_service
    from app.adapters.tra_kho_service import _thang_kiem
    from .factory_registry import is_production

    # B111: buoc goi y (khong phai cau tra loi so) -> luot khong token chi la "khong goi y nha may khac", khong nem
    # CanDangNhapMes (cau khai ho so / chao van tra loi). _token_ok goi MES van qua auth_plan.authorization.
    tok = _ap.token_neu_co()
    if not tok:
        return []  # khai khong token / dich_vu: khong co token nguoi hoi de MES xac nhan quyen
    fac = api_code(_sach(fac_api).strip())
    thang = _thang_kiem(args if isinstance(args, dict) else {})
    h = hashlib.sha256(tok.encode("utf-8")).hexdigest()
    out: List[str] = []
    for f in sorted(set(_ten_nha_may().values()) - {fac}):
        routing = ten_hien_thi(f)
        if not is_production(routing):
            continue           # kho chi la ban sao production: nha may khong co routing production thi khong kiem
        now = time.monotonic()
        if _QUYEN_AM.get((h, routing), 0.0) > now:
            continue
        try:
            ok = await get_supply_service()._token_ok(routing, tok, thang)
        except asyncio.CancelledError:
            raise
        except _ap.LOI_KHAI_BAO:
            raise  # BAI 54 v4/v5: chua khai / tron / token hong = loi khai bao, khong phai "khong quyen" (dung TRUOC MesAuthError)
        except MesAuthError as e:
            # B62d: chi them log nhan token/quyen; logic giu (luong phu, khong chan cau tra loi chinh)
            logger.info("thuc_the: kiem quyen nha may %s: MES tu choi (%s)", routing,
                        "token" if la_loi_token(e) else "quyen")
            ok = False
        except Exception as e:  # noqa: BLE001 — khong chung minh duoc quyen = khong quyen
            logger.warning("thuc_the: kiem quyen nha may %s loi %s", routing, type(e).__name__)
            ok = False
        if ok is True:
            _QUYEN_AM.pop((h, routing), None)
            out.append(f)
        else:
            if len(_QUYEN_AM) >= _QUYEN_AM_TOI_DA:
                _QUYEN_AM.clear()
            _QUYEN_AM[(h, routing)] = now + _QUYEN_AM_S
    return out


# ---------------------------------------------------------------- gop

def nhan_dien(text: Any, factory_ctx: Any, danh_muc: Any = None, chon: Any = None,
              nha_may_co_quyen: Any = None) -> Dict[str, Any]:
    """Mot cua: {"nha_may": nha_may_trong_cau, "factory": nha may dung de tra, "may": tim_may, "ten_goi": tim_ten_goi}.

    factory = nha may DUY NHAT cau neu; cau khong neu -> nha may ngu canh; cau neu >= 2 nha may -> rong (tra may tren
    moi nha may, ten goi khong loc) — noi goi quyet so sanh / hoi lai.
    """
    from .ten_goi_map import tim_ten_goi

    nm = nha_may_trong_cau(text)
    if len(nm["ma"]) == 1:
        fac = nm["ma"][0]
    elif not nm["ma"] and nm["la"]:
        # "nha may ABC" khong co trong registry: lang le dung nha may ngu canh = tra so nha may KHAC voi cai nguoi
        # dung hoi (reviewer luot 1). fac rong + hoi_lai_nha_may -> noi goi hoi lai.
        fac = ""
    elif not nm["ma"] and _sach(factory_ctx).strip():
        fac = api_code(_sach(factory_ctx).strip())
    else:
        fac = ""
    may = tim_may(text, fac, danh_muc, chon, nha_may_co_quyen) if danh_muc else _ket_qua()
    try:
        tg = tim_ten_goi(text if isinstance(text, str) else "", fac, chon) if fac else {"filters": {}, "mo_ho": []}
    except Exception as e:  # noqa: BLE001 — ten goi hong khong lam vo nhan dien nha may / may
        logger.warning("thuc_the: tim_ten_goi loi: %s", type(e).__name__)
        tg = {"filters": {}, "mo_ho": []}
    return {"nha_may": nm, "factory": fac, "may": may, "ten_goi": tg,
            "hoi_lai_nha_may": list(nm["la"]) if (not nm["ma"] and nm["la"]) else []}


# ---------------------------------------------------------------- ma go trong cau (luot 2, hoi thoai 1861)
# Luat chu SP 16/10: ma nguoi dung go phai KIEM trong danh muc tung loai roi moi chon bo loc; khong doan loai theo
# hinh dang ma (1861: ma model nguoi dung go bo chon xep LINE -> 0 dong). Khop >= 2 loai -> hoi lai; khong thay
# -> noi ro da tim o danh muc nao, nha may nao.

# loai danh muc -> (ten vi, ten en, khoa bo loc planner | None). None = danh muc chi de BIET ma (khong co bo loc
# tuong ung): ma nam o day thi khong bao "khong thay", cung khong tu dat bo loc.
LOAI_MA: Dict[str, Tuple[str, str, Optional[str]]] = {
    "line": ("line", "line", "lineCode"),
    "model": ("model", "model", "modelCode"),
    "vat_tu": ("vật tư", "material", "materialCode"),
    "may": ("máy", "machine", "equipmentCode"),
    "cong_doan": ("công đoạn", "process", "processCode"),
    "tram": ("trạm", "workstation", None),
    "loi": ("mã lỗi", "defect code", None),
}
# model va vat tu: ma thanh pham thuong co ca o model_code lan material_code -> cung mot ma la MOT thu (model thang),
# khong phai "trung hai loai".
_GOP_LOAI = {"vat_tu": "model"}

# Moi danh muc mot cau rieng: cot sai / bang thieu o mot danh muc khong lam mat ca bon danh muc con lai.
# Chi tham so $1 (ma API nha may), giong SQL_DANH_MUC_MAY.
SQL_DANH_MUC_MA: List[Tuple[str, str]] = [
    ("line", "SELECT DISTINCT line_code FROM core.dim_org WHERE factory = $1 AND line_code IS NOT NULL"),
    ("line", "SELECT DISTINCT line_code FROM core.facts_daily_po WHERE factory = $1 AND line_code IS NOT NULL"),
    ("cong_doan", "SELECT DISTINCT process_code FROM core.dim_org WHERE factory = $1 AND process_code IS NOT NULL"),
    ("tram", "SELECT DISTINCT workstation_code FROM core.dim_org WHERE factory = $1 AND workstation_code IS NOT NULL"),
    ("model", "SELECT DISTINCT model_code FROM core.dim_material WHERE factory = $1 AND model_code IS NOT NULL"),
    ("model", "SELECT DISTINCT model_code FROM core.facts_daily_po WHERE factory = $1 AND model_code IS NOT NULL"),
    ("vat_tu", "SELECT DISTINCT material_code FROM core.dim_material WHERE factory = $1 AND material_code IS NOT NULL"),
    ("may", "SELECT DISTINCT equipment_code FROM core.dim_equipment WHERE factory = $1 AND equipment_code IS NOT NULL"),
    ("loi", "SELECT DISTINCT symptom_code FROM core.dim_defect_symptom WHERE factory = $1 AND symptom_code IS NOT NULL"),
]

# Ung vien ma: chuoi ASCII chu/so noi bang "-" / "_", khong dinh chu/so ASCII hai ben (cho phep dinh chu Han / Viet:
# ma + tro tu Han dinh lien). "/" va "." KHONG noi (8/2026, 1.5 la so / ngay). Chuoi mot ky tu
# lap ([A-Za-z0-9]+) khong long nhau -> tuyen tinh.
_MA_GO_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*(?![A-Za-z0-9])")


def _khoa_ma(s: Any) -> str:
    """Khoa so khop ma: chi chu + so, HOA ("ab12-cd3" = "AB12CD3" = "AB12-CD3")."""
    return re.sub(r"[^A-Za-z0-9]", "", str(s or "")).upper()


def ma_go_trong_cau(text: Any) -> List[str]:
    """Ma nguoi dung go trong cau (nguyen van, theo thu tu, khong trung khoa): co CA chu va so, khoa >= 3 ky tu,
    khong phai ten nha may. Chi la UNG VIEN — loai cua ma chi biet sau khi kiem danh muc (phan_loai_ma_go)."""
    # NFKC: ma go bang chu toan khoang (bo go IME Han / Nhat) ve ASCII
    s = unicodedata.normalize("NFKC", _sach(_cat(text)))
    if not s:
        return []
    out: List[str] = []
    seen = set()
    for m in _MA_GO_RE.finditer(s):
        tok = m.group(0)
        k = _khoa_ma(tok)
        if len(k) < 3 or k in seen or not re.search(r"[A-Z]", k) or not re.search(r"\d", k):
            continue
        if la_ma_nha_may(tok):
            continue
        seen.add(k)
        out.append(tok)
    return out


def _co_the_la_ma(tok: str) -> bool:
    """Chi bao "khong thay ma X" khi X that su trong giong ma: bat dau bang chu, >= 4 ky tu, va co gach noi hoac
    >= 2 chu + >= 2 so. "19h04", "q3", "t10" (gio / quy / thang) khong bao — khong chac thi im lang."""
    k = _khoa_ma(tok)
    if len(k) < 4 or not k[0].isalpha():
        return False
    if not ("-" in tok or "_" in tok or (sum(c.isalpha() for c in k) >= 2 and sum(c.isdigit() for c in k) >= 2)):
        return False
    # "Q3-2026", "2026-W42": bo doc thoi gian san co nhan ca token la moc -> la ky, khong bao "khong thay ma".
    # Dung lai time_expressions (khong them danh sach rieng): cach viet nao bo doc chua biet thi van coi la ma.
    return not _la_moc_thoi_gian(tok)


def _la_moc_thoi_gian(tok: str) -> bool:
    """Token NGUYEN VEN la mot cum thoi gian theo time_expressions.hieu_thoi_gian (moc / hoi lai deu tinh: ca hai
    deu la ky, khong phai ma). Bo doc loi -> False (giu duong cu: van coi la ung vien ma)."""
    t = str(tok or "").strip()
    if not t:
        return False
    try:
        from . import time_expressions as te

        return any(tuple(x.get("span") or ()) == (0, len(t)) for x in te.hieu_thoi_gian(t))
    except Exception as e:  # noqa: BLE001
        logger.warning("thuc_the: doc thoi gian loi: %s", type(e).__name__)
        return False


def tao_chi_muc_ma(rows: Any) -> Dict[str, Any]:
    """[(loai, ma)] -> {"theo_khoa": {khoa: {loai: [ma goc]}}, "da_tim": [loai co trong danh muc]}. Ham thuan
    (test dung danh muc gia)."""
    theo: Dict[str, Dict[str, List[str]]] = {}
    da_tim: List[str] = []
    for it in rows or []:
        if not isinstance(it, (list, tuple)) or len(it) != 2:
            continue
        loai, ma = it
        if loai not in LOAI_MA or not isinstance(ma, str) or not ma.strip():
            continue
        if loai not in da_tim:
            da_tim.append(loai)
        k = _khoa_ma(ma)
        if not k:
            continue
        lst = theo.setdefault(k, {}).setdefault(loai, [])
        if ma.strip() not in lst:
            lst.append(ma.strip())
    return {"theo_khoa": theo, "da_tim": da_tim}


_MA_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}


async def nap_danh_muc_ma(factory: Any) -> Dict[str, Any]:
    """Danh muc ma tung loai cua mot nha may tu kho, cache cung TTL voi danh muc may. Moi danh muc doc rieng: danh
    muc loi -> khong vao da_tim (thong diep "da tim o ..." chi ke danh muc that su da doc) + log. Kho tat -> chi muc
    rong: noi goi giu hanh vi cu (khong chan cau hoi)."""
    from app.adapters import dw_reader

    fac = api_code(_sach(factory).strip())
    if not fac:
        return tao_chi_muc_ma([])
    cfg = _cfg_load()
    now = time.monotonic()
    hit = _MA_CACHE.get(fac)
    if hit and hit[0] > now:
        return hit[1]
    rows: List[Tuple[str, str]] = []
    loi = 0
    try:
        async with dw_reader._ket_noi() as conn:
            for loai, sql in SQL_DANH_MUC_MA:
                try:
                    rec = await asyncio.wait_for(conn.fetch(sql, fac), dw_reader.COMMAND_TIMEOUT_S + 1)
                except asyncio.CancelledError:
                    raise
                except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
                    raise
                except Exception as e:  # noqa: BLE001 — mot danh muc hong khong lam mat danh muc khac
                    loi += 1
                    logger.warning("thuc_the: khong doc duoc danh muc %s %s: %s", loai, fac, type(e).__name__)
                    continue
                for r in rec or []:
                    v = list(dict(r).values())[0] if r is not None else None
                    if isinstance(v, str):
                        rows.append((loai, v))
    except asyncio.CancelledError:
        raise
    except _ap_kb.LOI_KHAI_BAO:  # BAI 54 v5b (R4): loi khai bao noi len, khong nuot
        raise
    except Exception as e:  # noqa: BLE001 — kho tat / mat ket noi
        logger.warning("thuc_the: khong nap duoc danh muc ma %s: %s", fac, type(e).__name__)
        kq = tao_chi_muc_ma([])
        _MA_CACHE[fac] = (now + cfg["cache_loi_s"], kq)
        return kq
    kq = tao_chi_muc_ma(rows)
    _MA_CACHE[fac] = (now + (cfg["cache_loi_s"] if loi else cfg["cache_ttl_s"]), kq)
    return kq


def _loai_cua(khoa: str, cm: Any) -> Dict[str, List[str]]:
    """{loai sau gop (model/vat tu = model): [ma goc]} cua mot khoa trong chi muc; chi loai co khoa bo loc."""
    d = ((cm or {}).get("theo_khoa") or {}).get(khoa) or {}
    out: Dict[str, List[str]] = {}
    for loai, ma in d.items():
        if LOAI_MA.get(loai, (None, None, None))[2] is None:
            continue
        if _GOP_LOAI.get(loai, loai) in d and _GOP_LOAI.get(loai, loai) != loai:
            continue           # co ca model lan vat tu -> la model
        lst = out.setdefault(loai, [])
        for x in ma:
            if x not in lst:
                lst.append(x)
    return out


def _co_trong_danh_muc_khong_loc(khoa: str, cm: Any) -> bool:
    d = ((cm or {}).get("theo_khoa") or {}).get(khoa) or {}
    return any(LOAI_MA.get(l, (None, None, None))[2] is None for l in d)


# Ma model go bang dau cach thay gach noi ("<doan1> <doan2> <doan3>"). Ghep toi da 4 manh lien nhau (ma nhieu doan
# nhat trong kho co 3 gach noi).
_CUM_TOI_DA = 4


def _tu_mien() -> set:
    """Tu thuong cua mien (da chuan: bo dau, chu thuong) lay tu nguon co san, khong go danh sach moi:
    chuan_hoa_ten.yaml (tu loai may / nha may, tu chi so, tu don vi: ca, kip, shift, tuan, week, thang...) va
    ten_goi_map._TU_LOAI (line / chuyen / day chuyen, model, ma model, vat tu, cong doan...)."""
    cfg = _cfg_load()
    out: set = set(cfg["may_tu_chi_so"]) | set(cfg["may_tu_don_vi"])
    for ds in (cfg["may_tu_loai"], cfg["nm_tu_loai"]):
        for t in ds:
            out.update(t)
    try:
        from .ten_goi_map import _TU_LOAI

        for mau, _loai in _TU_LOAI:
            for cum in str(mau).split("|"):
                out.update(_tok_chuoi(chuan(cum)))
    except Exception as e:  # noqa: BLE001 — thieu nguon thi chi dung chuan_hoa_ten (luat "manh dau co so" van giu)
        logger.warning("thuc_the: khong doc duoc tu loai ten_goi_map: %s", type(e).__name__)
    return {w for w in out if w}


def _ma_cach_khoang(text: Any, chi_muc: Any) -> List[Tuple[Dict[str, Any], List[str]]]:
    """[(lua chon {"ma", "loai", "khoa", "ma_go"}, [manh go])] cho cum 2..4 manh ASCII cach nhau CHI bang khoang
    trang, ghep lai khop DUNG MOT ma trong danh muc. Khong chac thi bo (giu duong cu): manh nao tu no da co trong
    danh muc (manh co nghia rieng), hoac ghep ra >= 2 ma / 2 loai. Cum dai uu tien, khong chong nhau."""
    s = unicodedata.normalize("NFKC", _sach(_cat(text)))
    if not s or not isinstance(chi_muc, dict) or not chi_muc.get("theo_khoa"):
        return []
    toks = list(_MA_GO_RE.finditer(s))
    tu_mien = _tu_mien()
    out: List[Tuple[Dict[str, Any], List[str]]] = []
    i = 0
    while i < len(toks):
        buoc = 1
        # "ca 01", "line 1 2", "shift 01": manh dau la tu thuong cua mien, khong phai doan ma — ghep ra ma ca
        # lam viec / line co that trong kho = loc sai im lang (tester luot 2b). Manh dau phai co chu so (doan dau
        # cua ma model / vat tu) va khong manh nao la tu mien; khong chac thi khong ghep.
        if not re.search(r"\d", toks[i].group(0)):
            i += 1
            continue
        for n in range(min(_CUM_TOI_DA, len(toks) - i), 1, -1):
            nhom = toks[i:i + n]
            if any(not s[nhom[j].end():nhom[j + 1].start()].isspace() for j in range(n - 1)):
                continue
            if any(chuan(m.group(0)) in tu_mien for m in nhom):
                continue
            k = "".join(_khoa_ma(m.group(0)) for m in nhom)
            if len(k) < 4 or not re.search(r"[A-Z]", k) or not re.search(r"\d", k):
                continue
            if any(((chi_muc.get("theo_khoa") or {}).get(_khoa_ma(m.group(0)))) for m in nhom):
                continue
            ung = [(l, x) for l, ma in _loai_cua(k, chi_muc).items() for x in ma]
            if len(ung) != 1:
                continue
            l, x = ung[0]
            manh = [m.group(0) for m in nhom]
            out.append(({"ma": x, "loai": l, "khoa": LOAI_MA[l][2], "ma_go": " ".join(manh)}, manh))
            buoc = n
            break
        i += buoc
    return out


# B65-7c: MOT bang nhan loai cho moi cau hoi lai (vi / en / ko). Khoa = khoa LOAI_MA, hoac ten loai tieng Viet cua
# ten_goi_map.KHOA_LOC ("vật tư", "máy"...) qua _LOAI_VI_VE_KHOA. Them loai moi thi them mot dong o day, khong va tung cho.
_NHAN_LOAI_KO = {"line": "라인", "model": "모델", "vat_tu": "자재", "may": "설비", "cong_doan": "공정", "tram": "작업장",
                 "loi": "불량 코드", "ncc": "공급사"}
_NHAN_LOAI_THEM = {"ncc": ("nhà cung cấp", "supplier")}
_LOAI_VI_VE_KHOA = {"line": "line", "model": "model", "vật tư": "vat_tu", "máy": "may", "công đoạn": "cong_doan",
                    "trạm": "tram", "mã lỗi": "loi", "NCC": "ncc"}


def ten_loai(loai: str, vi: Any = True) -> str:
    """Nhan loai theo ngon ngu. vi: True/False (cu: vi / en) hoac chuoi locale ("vi", "en", "ko", "ko-KR")."""
    from app.ai import khung_tra_loi as ktl  # MOT cho quyet ngon ngu (C24L: rong -> vi, la -> en)

    ngon = ktl.ngon_ngu(vi)  # 0 vi / 1 en / 2 ko; bool True/False = vi/en
    k = _LOAI_VI_VE_KHOA.get(loai, loai) if isinstance(loai, str) else loai
    t = LOAI_MA.get(k) or _NHAN_LOAI_THEM.get(k)
    if not t:
        return str(loai)
    if ngon == 2:
        return _NHAN_LOAI_KO.get(k) or t[1]
    return t[0] if ngon == 0 else t[1]


def phan_loai_ma_go(text: Any, factory: Any, chi_muc: Any, chi_muc_khac: Any = None,
                    chon: Any = None) -> Dict[str, Any]:
    """Kiem tung ma nguoi dung go trong danh muc tung loai cua nha may `factory`. Ham thuan.

    Tra {"chon": [{"ma", "loai", "khoa"}], "mo_ho": [{"ma_go", "lua_chon": [{"ma", "loai", "khoa"}]}],
         "khong_thay": [ma go], "nha_may_khac": [{"ma_go", "nha_may", "loai"}], "da_tim": [loai], "factory": ma API}.
    chi_muc_khac: {ma API nha may khac: chi muc} — ma chi co o do -> nha_may_khac (goi y, KHONG tu doi nha may).
    Noi goi CHI dua chi muc cua nha may nguoi hoi CO QUYEN (luat chu SP 16/10): nha may khong quyen khong duoc
    nap, ma chi co o do roi vao khong_thay ("khong thay trong danh muc nha may dang dung"), khong lo ten nha may.
    chon: lua chon nguoi dung bam o lan hoi lai ("modelCode=<ma>").
    Chi muc rong (kho loi / chua nap) -> ket qua rong: noi goi giu hanh vi cu."""
    out: Dict[str, Any] = {"chon": [], "mo_ho": [], "khong_thay": [], "nha_may_khac": [], "da_tim": [],
                           "factory": api_code(_sach(factory).strip())}
    if not isinstance(chi_muc, dict) or not chi_muc.get("theo_khoa"):
        return out
    out["da_tim"] = [l for l in LOAI_MA if l in (chi_muc.get("da_tim") or [])]
    da_chon = set()
    for c in (chon if isinstance(chon, (list, tuple)) else [chon]):
        if isinstance(c, str) and "=" in c:
            k, v = c.split("=", 1)
            da_chon.add((k.strip(), _khoa_ma(v)))
    da_ghep = set()
    for c, manh in _ma_cach_khoang(text, chi_muc):
        out["chon"].append(c)
        da_ghep.update(_khoa_ma(m) for m in manh)
    for tok in ma_go_trong_cau(text):
        k = _khoa_ma(tok)
        if k in da_ghep:
            continue           # manh cua ma go cach khoang da ghep -> khong bao "khong thay" tung manh
        loai = _loai_cua(k, chi_muc)
        ung = []
        for l, ma in loai.items():
            for x in ma:
                ung.append({"ma": x, "loai": l, "khoa": LOAI_MA[l][2]})
        if len(ung) > 1:
            # ma go dung nguyen van (ke ca hoa / thuong) mot ung vien thi uu tien ma cung loai do? Khong: cung khoa
            # o hai loai la hai thu khac nhau -> chi lua chon nguoi dung bam moi chot.
            hit = [u for u in ung if (u["khoa"], _khoa_ma(u["ma"])) in da_chon]
            if len(hit) == 1:
                ung = hit
        if len(ung) == 1:
            out["chon"].append(ung[0])
        elif ung:
            out["mo_ho"].append({"ma_go": tok, "lua_chon": ung})
        elif _co_trong_danh_muc_khong_loc(k, chi_muc):
            continue           # ma tram / ma loi: biet ma, nhung khong co bo loc tuong ung -> khong lam gi
        elif _co_the_la_ma(tok):
            khac = []
            for f, cm in (chi_muc_khac or {}).items():
                for l in _loai_cua(k, cm):
                    khac.append({"ma_go": tok, "nha_may": ten_hien_thi(f), "loai": l})
            if khac:
                out["nha_may_khac"].extend(khac)
            else:
                out["khong_thay"].append(tok)
    return out


def cau_khong_thay_ma(kq: Dict[str, Any], vi: Any = True) -> str:
    """Cau "da tim ma X o danh muc ... cua nha may ..." tu ket qua phan_loai_ma_go (rong neu khong co gi).
    `vi`: locale (hoac bool cu: True = vi, False = en)."""
    from app.ai import khung_tra_loi as ktl  # cau nguoi dung chi dung o khung_tra_loi (BAI56)
    ma = kq.get("khong_thay") or []
    if not ma:
        return ""
    ds = ", ".join(ten_loai(l, vi) for l in kq.get("da_tim") or [] if LOAI_MA.get(l, (0, 0, None))[2])
    nm = ten_hien_thi(kq.get("factory") or "")
    xs = ", ".join("**%s**" % m for m in ma)
    return ktl.cau("tt_khong_thay_ma", vi, xs=xs, ds=ds, nm=nm)


def cau_ma_nha_may_khac(kq: Dict[str, Any], vi: Any = True) -> str:
    """Ma khong co o nha may dang hoi nhung co o nha may khac -> goi y, khong tu doi. `vi`: locale hoac bool cu."""
    from app.ai import khung_tra_loi as ktl  # cau nguoi dung chi dung o khung_tra_loi (BAI56)
    ds = kq.get("nha_may_khac") or []
    if not ds:
        return ""
    nm = ten_hien_thi(kq.get("factory") or "")
    phan = [ktl.cau("tt_nmk_phan", vi, ma=d["ma_go"], loai=ten_loai(d["loai"], vi), nm=d["nha_may"]) for d in ds]
    return ktl.cau("tt_ma_nha_may_khac", vi, xs=", ".join("**%s**" % d["ma_go"] for d in ds), nm=nm, phan="; ".join(phan))
