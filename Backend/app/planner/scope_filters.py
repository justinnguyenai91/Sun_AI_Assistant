"""Entity-scope helpers shared by the resolver, planner and adapters.

- known_factory_codes(): factory codes configured in MES_FACTORY_BASE_URLS.
  Line/model/machine codes (CA01, MO01, BA00 ...) look exactly like factory
  codes, so any regex-detected code MUST be validated against this set.
- extract_scope_filters(): "line CA01", "máy TMS-023-0001", "công đoạn X"
  -> {"lineCode": ..., "equipmentCode": ..., "processCode": ...}
- apply_scope_filters(): post-filter result rows on those keys (MES endpoints
  do not all support them as query params; the template mapping drops them).
"""
from __future__ import annotations

import itertools
import json
import os
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Tuple

_FACTORY_CACHE: Optional[set] = None


def known_factory_codes() -> set:
    global _FACTORY_CACHE
    if _FACTORY_CACHE is None:
        codes: set = set()
        try:
            # BAI 54 v7: URL MES doc o MOT noi (mes_cau_hinh, chung voi adapter + chot mang)
            from app.adapters import mes_cau_hinh
            codes = set(mes_cau_hinh.ban_do_url_nha_may(os.environ))
        except Exception:
            codes = set()
        _FACTORY_CACHE = codes
    return _FACTORY_CACHE


def is_factory_code(code: Any) -> bool:
    known = known_factory_codes()
    s = str(code or "").strip().upper()
    if not s:
        return False
    return (s in known) if known else bool(re.fullmatch(r"[A-Z]{2,6}\d{1,4}", s))


def resolve_turn_factory(candidate, span_present, known):
    """E138-R1 V3: the ONE factory rule for a turn.

    Both factory gates call this single function, so they can never drift
    apart again: the ticket check in hieu_cau._args and the turn gate in
    app._resolve_turn_factory.

    The ticket factory counts when the frame carries a factory span, or the
    factory is already known this turn (session / request); otherwise the
    first known factory wins, else None. `candidate` and `known` are factory
    codes (upper case); an unknown candidate never counts.
    """
    code = str(candidate or "").strip().upper()
    if code and not is_factory_code(code):
        code = ""
    known_codes = []
    for item in known or []:
        item_code = str(item or "").strip().upper()
        if item_code and is_factory_code(item_code) and item_code not in known_codes:
            known_codes.append(item_code)
    if code and (span_present or code in known_codes):
        return code
    return known_codes[0] if known_codes else None


def factory_from_llm(raw: Any) -> Tuple[str, bool]:
    """Factory the model wrote -> (configured key, unknown).

    A configured key is kept as written. A factory NAME ("DJVN", "nhà máy TMS") goes through the one
    factory source (thuc_the / factory_registry, MUSE-BAI57): the routing key this deployment is
    configured with first, its API code only when that is the configured key (a deployment without
    the name keys). Never maps between a production key and a test key on its own: both candidates
    come from the same name and only a configured one is taken. A non-empty value that resolves to
    no configured key -> ("", True), the caller asks back instead of using the session factory.
    """
    fac = str(raw or "").strip().upper() if isinstance(raw, str) else ""
    if not fac:
        return "", False
    if "+" in fac:
        # Combined scope value the ticket schema offers (factory_registry.scope_values):
        # resolve each part by the single-value rule and rejoin the configured keys in
        # the model's order. A part resolving to nothing keeps the several-factories
        # behaviour below ("", False); an unknown part asks back like a single value.
        parts = [p.strip() for p in fac.split("+") if p.strip()]
        if len(parts) > 1:
            keys: List[str] = []
            for part in parts:
                key, part_unknown = factory_from_llm(part)
                if part_unknown:
                    return "", True
                if not key:
                    return "", False
                if key not in keys:
                    keys.append(key)
            return "+".join(keys), False
    if is_factory_code(fac):
        return fac, False
    try:
        from . import thuc_the

        found = thuc_the.nha_may_trong_cau(str(raw))
    except Exception:  # noqa: BLE001 - registry broken: treat as unknown, ask back
        found = {}
    names = [str(x).strip().upper() for x in (found.get("ten") or [])]
    codes = [str(x).strip().upper() for x in (found.get("ma") or [])]
    if len(set(codes)) > 1 or found.get("tat_ca"):
        # Several factories in one value: never pick one; the frame's multi-factory branch decides (as before).
        return "", False
    for cand in names + codes:
        if cand and is_factory_code(cand):
            return cand, False
    return "", True


def la_latin_hoac_so(ch):
    if not isinstance(ch, str) or len(ch) != 1:
        return False
    if ("0" <= ch <= "9") or ("a" <= ch <= "z") or ("A" <= ch <= "Z"):
        return True
    if ch.isdigit():
        return True
    return unicodedata.name(ch, "").startswith("LATIN")


def bien_chung(s, a, b):
    if a < 0 or b < a or b > len(s):
        return False
    if a > 0 and la_latin_hoac_so(s[a - 1]):
        return False
    if b < len(s) and la_latin_hoac_so(s[b]):
        return False
    return True


def ma_khong_bi_cat(s, end):
    if end >= len(s):
        return True
    nxt = s[end]
    if nxt == "_" or la_latin_hoac_so(nxt):
        return False
    if nxt == "-" and end + 1 < len(s) and s[end + 1].isdigit():
        return False
    return True


# \b cuoi cu (Unicode) chan ma dinh tro tu Han (ma + tro tu Han: so voi chu Han deu la \w nen khong co \b). Bo \b cuoi; ranh gioi ma do ma_khong_bi_cat kiem (bien_chung + gach duoi / gach ngang + so). Ma line them hau to -so (CA01-2 la mot ma, CA01_2 / CA01X khong phai: ma_khong_bi_cat loai).
_LINE_RE = re.compile(r"\b(?:line|d[âa]y\s*chuy[ềe]n)\s*(?:code\s*|m[ãa]\s*)?[:=]?\s*([A-Z]{2,6}\d{1,4})", re.IGNORECASE)
_EQUIP_RE = re.compile(r"\b(?:m[áa]y|machine|equipment|thi[ếe]t\s*b[ịi])\s*[:=]?\s*([A-Z]{2,5}-\d{2,4}-\d{2,5}|[A-Z]{2,5}\d{3,6})", re.IGNORECASE)
_PROCESS_RE = re.compile(r"\b(?:c[ôo]ng\s*[đd]o[ạa]n|process)\s*[:=]?\s*([A-Z]{2,8}[-_]?\d{1,4})", re.IGNORECASE)

# B07f: tu loai + dang ma CUNG voi ba regex tren (test_b07f kiem chung nam trong .pattern) de mau noi tiep
# ("line CA01 va MO01", "may A, may B") khong bat ma khac dang voi ma extract_scope_filters lay.
# Ranh gioi ma noi tiep KHONG nam trong regex (lookahead ASCII cu da bo): vong noi tiep kiem
# ma_khong_bi_cat — cung ham bien ma chung voi ma dau — sau khi regex khop. Nhu vay mot dinh
# nghia bien duy nhat cho ca ma dau va ma noi tiep; ma dinh chu Latin co dau (CA02é), gach
# duoi (CA02_3) hay hau to -so (CA02-3) deu cat chuoi, giong G7 cua ma dau.
_TU_MA = (
    ("lineCode", _LINE_RE, r"(?:line|d[âa]y\s*chuy[ềe]n)\s*(?:code\s*|m[ãa]\s*)?", r"[A-Z]{2,6}\d{1,4}"),
    ("equipmentCode", _EQUIP_RE, r"(?:m[áa]y|machine|equipment|thi[ếe]t\s*b[ịi])\s*",
     r"[A-Z]{2,5}-\d{2,4}-\d{2,5}|[A-Z]{2,5}\d{3,6}"),
    ("processCode", _PROCESS_RE, r"(?:c[ôo]ng\s*[đd]o[ạa]n|process)\s*", r"[A-Z]{2,8}[-_]?\d{1,4}"),
)
# Tu noi chi nhan khi dung rieng: "vang"/"android" khong phai "va"/"and".
_NOI_TOKEN = r"(?:[,&/]|(?:và|va|and|với|voi)(?!\w)|와|과)"
# Mot cho noi = 1..3 token LIEN NHAU (", va" / ", and" / ",," go nham): nguoi dung hay dat phay roi moi "va" truoc
# ma cuoi; chi khop 1 token thi vong noi tiep dung ngay va mat ma sau im lang (BUG-C). Chan tren huu han, moi token
# an it nhat 1 ky tu -> khong co luong tu long, khong ReDoS. Chu khac chen giua van lam hong khop -> khong gop.
_NOI = r"\s*" + _NOI_TOKEN + r"(?:\s*" + _NOI_TOKEN + r"){0,2}\s*"
_NOI_TIEP = {
    khoa: re.compile(_NOI + r"(?P<tu>%s[:=]?\s*)?(?P<ma>%s)" % (tu, ma), re.IGNORECASE)
    for khoa, _r, tu, ma in _TU_MA
}




# (nha may) -> {ma line: ten line}, hoc tu chinh du lieu MES tra ve.
_LINE_NAMES: Dict[str, Dict[str, str]] = {}


def _fold(s: str) -> str:
    import unicodedata

    t = unicodedata.normalize("NFKD", str(s or "")).replace("\u0111", "d").replace("\u0110", "D")
    return "".join(ch for ch in t if unicodedata.category(ch) != "Mn").lower()


def learn_line_names(rows: Any, factory: Any) -> None:
    """Ghi nho cap (ma line, ten line) tu bat ky bang nao co ca hai."""
    if not isinstance(rows, list):
        return
    book = _LINE_NAMES.setdefault(str(factory or "").upper(), {})
    for r in rows:
        if not isinstance(r, dict):
            continue
        code, name = r.get("lineCode"), r.get("lineName")
        ln = r.get("line")
        if isinstance(ln, dict):
            code, name = code or ln.get("code"), name or ln.get("name")
        if code and name:
            book[str(code).upper()] = str(name)


def resolve_line_name(word: str, factory: Any) -> List[str]:
    """Ten line nguoi dung goi -> cac ma line co ten chua tu do."""
    w = _fold(word)
    book = _LINE_NAMES.get(str(factory or "").upper(), {})
    return sorted(c for c, n in book.items() if w and w in _fold(n))


def _ma_dau_tien(rx, s: str):
    for m in rx.finditer(s):
        if ma_khong_bi_cat(s, m.end()):
            return m.group(1)
    return None


_TU_LOAI_HAN_CACHE = None


def _tu_loai_han():
    """{lineCode/processCode: [tu loai tieng Han]} tu ontology.yaml khung.tu_loai_han, cache 1 lan.
    Dung registry neu da nap (ton trong doc cua no); khong thi doc truc tiep file yaml mac dinh
    de tranh nap toan bo registry (nang) chi cho cac tu loai nay. Hong / thieu -> {} (khong khop Han)."""
    global _TU_LOAI_HAN_CACHE
    if _TU_LOAI_HAN_CACHE is not None:
        return _TU_LOAI_HAN_CACHE
    raw = {}
    try:
        from . import domain_registry as _dr

        _reg = getattr(_dr, "_registry_singleton", None)
        if _reg is not None:
            raw = ((getattr(_reg, "_doc", None) or {}).get("khung") or {}).get("tu_loai_han") or {}
    except Exception:
        raw = {}
    if not raw:
        try:
            from app.yaml_chat import nap_chat

            _p = os.path.join(os.path.dirname(__file__), "..", "config", "ontology.yaml")
            with open(_p, "r", encoding="utf-8") as _f:
                _doc = nap_chat(_f) or {}
            raw = ((_doc.get("khung") or {}).get("tu_loai_han") or {})
        except OSError:
            raw = {}
    out = {}
    if isinstance(raw, dict):
        for _k, _v in raw.items():
            if isinstance(_v, list):
                _ds = [str(x) for x in _v if str(x)]
                if _ds:
                    out[str(_k)] = _ds
    _TU_LOAI_HAN_CACHE = out
    return out


def _cap_scope(s, loai):
    # B110: huong ma-truoc-tu-loai (vd LA01 lineHan, PRC01 congHan) qua ham chung thuc_the.tim_cap_tu_loai.
    # Lazy import: thuc_the nap scope_filters o tang tren nen khong import vong o luc nap module.
    try:
        from .thuc_the import tim_cap_tu_loai
    except Exception:
        return []
    han = _tu_loai_han()
    if loai == 'line':
        tu = [(r'(?:line|d[\u00e2a]y\s*chuy[\u1ec1e]n)\s*(?:code\s*|m[\u00e3a]\s*)?', 'lineCode')]
        tu += [(re.escape(w), 'lineCode') for w in han.get('lineCode', [])]
        # B110-V2: bo \b cuoi (that bai truoc tro tu Han dinh lien ma + tu loai); ranh gioi ma
        # do ma_khong_bi_cat kiem (luat chung B102c1, nhu _ma_dau_tien), tim_cap tach tro tu.
        mau = r'[A-Z]{2,6}\d{1,4}'
        hop = lambda ten, a, b: not is_factory_code(ten) and ma_khong_bi_cat(s, b)
    else:
        tu = [(r'(?:c[\u00f4o]ng\s*[\u0111d]o[\u1ea1a]n|process)', 'processCode')]
        tu += [(re.escape(w), 'processCode') for w in han.get('processCode', [])]
        mau = r'[A-Z]{2,8}[-_]?\d{1,4}'
        hop = lambda ten, a, b: ma_khong_bi_cat(s, b)
    return tim_cap_tu_loai(s, tu, mau, hop_le=hop, phan_cach_sau=r'\s*[:=]?\s*', co=re.IGNORECASE)


def extract_scope_filters(text: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    s = str(text or "")
    code = _ma_dau_tien(_LINE_RE, s)
    if code and not is_factory_code(code):
        out["lineCode"] = code.upper()
    code = _ma_dau_tien(_EQUIP_RE, s)
    if code:
        out["equipmentCode"] = code.upper()
    code = _ma_dau_tien(_PROCESS_RE, s)
    if code:
        out["processCode"] = code.upper()
    # B110: ma-truoc-tu-loai (vd LA01 lineHan) qua ham chung, chi khi regex tu-loai-truoc khong ra.
    if "lineCode" not in out:
        for _loai, ten, _a, _b, _ka, _kb in _cap_scope(s, 'line'):
            out["lineCode"] = ten.upper()
            break
    if "processCode" not in out:
        for _loai, ten, _a, _b, _ka, _kb in _cap_scope(s, 'process'):
            out["processCode"] = ten.upper()
            break
    return out


def _la_ma_nha_may(khoa: str, code: str) -> bool:
    # line: cung luat voi extract_scope_filters (khong biet nha may nao -> moi ma dang line deu coi la nha may, nen
    # hai ham cung bo qua). May/cong doan: chi so voi danh sach nha may that, khong luat du phong theo dang ma.
    if khoa == "lineCode":
        return is_factory_code(code)
    return str(code).upper() in known_factory_codes()


def _dang_ma(code: str) -> str:
    # "CA01" -> "AA99", "TMS-013-0001" -> "AAA-999-9999": FY2026 / OEE85 khac dang CA01 nen khong bi coi la line.
    return re.sub(r"\d", "9", re.sub(r"[A-Za-z]", "A", str(code)))


def _ma_tran_hop_le(khoa: str, code: str, mau: Optional[str]) -> bool:
    """Ma tran (khong tu loai) sau tu noi chi nhan khi co bang chung la cung loai: cung dang voi ma dau, hoac co
    trong danh muc da biet (nha may cau hinh; line hoc tu du lieu MES). Khong chac -> khong nhan."""
    c = str(code).upper()
    if c in known_factory_codes():
        return True
    if khoa == "lineCode" and any(c in book for book in _LINE_NAMES.values()):
        return True
    return mau is not None and _dang_ma(c) == _dang_ma(mau)


def extract_multi_codes(text: str, toi_thieu: int = 2) -> Dict[str, List[str]]:
    """B07f: {khoa: [ma...]} cac ma GO THANG trong cau, theo thu tu xuat hien, viet hoa, bo trung.
    Mac dinh chi tra khoa co >= 2 ma khac nhau (cau neu nhieu ma -> planner bo loc khoa do + ghi chu du ma).
    Chi gop chuoi LIET KE lien mach bat dau tu lan nhac dau: giua hai ma chi duoc co tu noi (, & / va and voi) +
    tu loai tuy chon. Lan nhac sau bi chen chu khac ("hoac", "khong phai", "thay vi", "so voi", "thang 8 va"...)
    khong gop — nghia co the la loai tru/lua chon, gop nham thi bo loc va so thanh toan nha may.
    Ma tran sau tu noi: xem _ma_tran_hop_le; them nua chi nhan khi viet hoa — hoac ma dau cung viet thuong."""
    s = str(text or "")
    out: Dict[str, List[str]] = {}
    for khoa, rx, _tu, _ma in _TU_MA:
        seen: List[str] = []

        def _them(c: str) -> None:
            c = c.upper()
            if c not in seen and not _la_ma_nha_may(khoa, c):
                seen.append(c)

        tiep = _NOI_TIEP[khoa]
        for m in itertools.islice(rx.finditer(s), 1):
            _them(m.group(1))
            goc_hoa = m.group(1).isupper()
            mau = seen[0] if seen else None
            pos = m.end()
            while True:
                n = tiep.match(s, pos)
                if not n:
                    break
                ma = n.group("ma")
                if not ma_khong_bi_cat(s, n.end("ma")):
                    break
                if not n.group("tu") and goc_hoa and not ma.isupper():
                    break
                if not n.group("tu") and not _ma_tran_hop_le(khoa, ma, mau):
                    break
                _them(ma)
                mau = mau or (seen[0] if seen else None)
                pos = n.end()
        if len(seen) >= max(1, toi_thieu):
            out[khoa] = seen
    return out


_ROW_KEYS = {
    "lineCode": ("line", "lineCode", "line_code", "lineName", "line_name"),
    "equipmentCode": ("equipment", "equipmentCode", "equipment_code", "machine", "machineCode"),
    "processCode": ("process", "processCode", "process_code", "processType"),
    # B07b: ten goi vat tu / NCC / model -> ma. Chi cot mang MA (wh_service: material/partner/model = code);
    # cot ten (supplier, material_name) so voi ma se loai sach bang.
    "materialCode": ("material", "materialCode", "material_code"),
    "partnerCode": ("partner", "partnerCode", "partner_code"),
    "modelCode": ("model", "modelCode", "model_code"),
}

# So NGUYEN ma (khong tien to): ma vat tu / model / NCC / may co bien the noi duoi — 10101-R01 vs 10101-R01-BTP,
# 4407-C04-F-002 vs 4407-C04-F-002-P la hai ma that khac nhau; khop tien to se gop hai ma ma khong ai biet.
# lineCode / processCode giu luat tien to nhu truoc.
_EXACT_KEYS = {"materialCode", "partnerCode", "modelCode", "equipmentCode"}

# Khoa ma bang khong co cot tuong ung thi KHONG loc duoc -> phai noi ra, khong am tham tra ca bang
# ("san luong cong doan 1457" ma bang theo line = so toan nha may). lineCode khong o day: line da co luong rieng.
# Nhan ten bo loc nam trong khung_tra_loi (sf_k_<filterKey>): chi giu tap khoa o day
_NOTE_KEYS = ("processCode", "equipmentCode", "materialCode", "partnerCode", "modelCode")


def _note_scope(filters: Dict[str, Any], active: Dict[str, str], rows: List[Dict[str, Any]]):
    """Pham vi THAT cua so lieu khi mot bo loc khong ap duoc: bo loc line con ap duoc thi la line do, khong thi ca
    nha may — noi dung pham vi chu khong chi 'toan bo'. Tra ve ham(ngon_ngu) -> cau (cau nam trong khung_tra_loi)."""
    from app.ai import khung_tra_loi as ktl

    lines = filters.get("lineCodes") or ([active["lineCode"]] if "lineCode" in active
                                         and any(_row_value(r, _ROW_KEYS["lineCode"]) for r in rows) else [])
    if lines:
        s = ", ".join(str(x) for x in lines)
        return lambda lg: ktl.cau("sf_pv_line", lg, s=s)
    fc = str(filters.get("factoryCode") or "").strip()
    if fc:
        return lambda lg: ktl.cau("sf_pv_nm", lg, s=fc)
    return lambda lg: ktl.cau("sf_pv_bang", lg)


def _row_value(row: Dict[str, Any], keys: Iterable[str]) -> str:
    for k in keys:
        v = row.get(k)
        if isinstance(v, dict):
            v = v.get("code") or v.get("name")
        if v not in (None, ""):
            return str(v).strip().upper()
    return ""


def apply_scope_filters(rows: List[Dict[str, Any]], filters: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not isinstance(rows, list) or not isinstance(filters, dict):
        return rows
    learn_line_names(rows, filters.get("factoryCode"))
    # Ten line ("Motor") -> ma line. Khong khop gi thi bo qua bo loc, KHONG
    # tra bang rong chi vi mot tu khong nhan ra.
    if filters.get("lineName") and not filters.get("lineCode"):
        word = str(filters.get("lineName"))
        codes = set(resolve_line_name(word, filters.get("factoryCode")))
        wf = _fold(word)
        kept = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            code = str(_row_value(r, ("lineCode", "line", "line_code")) or "")
            name = r.get("lineName") or r.get("line_name") or ""
            if (code and code in codes) or (name and wf in _fold(name)):
                kept.append(r)
        if kept:
            filters["lineCodes"] = sorted({str(_row_value(r, ("lineCode", "line", "line_code")))
                                          for r in kept if _row_value(r, ("lineCode", "line", "line_code"))})
            rows = kept
        else:
            import logging

            logging.getLogger(__name__).warning(
                "Khong khop ten line %r voi du lieu (%s) -> giu nguyen bang",
                word, filters.get("factoryCode"))
    active = {k: str(filters.get(k)).strip().upper() for k in _ROW_KEYS if filters.get(k)}
    if not active:
        return rows
    dicts = [r for r in rows if isinstance(r, dict)]
    missing = [fk for fk in _NOTE_KEYS if fk in active and dicts
               and not any(_row_value(r, _ROW_KEYS[fk]) for r in dicts)]
    if missing:
        from app.adapters import data_notes

        from app.ai import khung_tra_loi as ktl

        pv = _note_scope(filters, active, dicts)
        for fk in missing:
            data_notes.ghi_cau("sf_khong_cot", k=lambda lg, fk=fk: ktl.cau("sf_k_" + fk, lg), code=active[fk], pv=pv)
    out: List[Dict[str, Any]] = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        ok = True
        for fk, want in active.items():
            have = _row_value(r, _ROW_KEYS[fk])
            if not have:
                # Row has no such dimension (e.g. grouped without line) -> cannot
                # assert a mismatch; keep it only when nothing else filters it.
                continue
            if have != want and (fk in _EXACT_KEYS or not have.startswith(want)):
                ok = False
                break
        if ok:
            out.append(r)
    # So nguyen ma ma cot co du lieu nhung KHONG dong nao mang ma do: noi ra. Bang rong im lang doc nhu "khong co du
    # lieu" trong khi co the la ma sai (vd LLM dua ten "ROTOR BELL" vao modelCode).
    for fk in _EXACT_KEYS:
        if fk not in active or fk in missing:
            continue
        have_any = [_row_value(r, _ROW_KEYS[fk]) for r in dicts]
        if any(have_any) and active[fk] not in have_any:
            from app.adapters import data_notes

            from app.ai import khung_tra_loi as ktl

            ma_k = "sf_k_" + fk if fk in _NOTE_KEYS else "sf_k_ma"
            data_notes.ghi_cau("sf_khong_dong", k=lambda lg: ktl.cau(ma_k, lg), code=active[fk])
    return out
