"""B07b: ten goi chu SP da duyet (config/ten_goi.yaml) -> bo loc theo ma.

  tim_ten_goi("san luong line rotor a thang 8/2026", "TMS")
      -> {"filters": {"lineCode": "RA01"}, "mo_ho": []}
  tim_ten_goi("san luong main box thang 8/2026", "TMS")
      -> {"filters": {}, "mo_ho": [{"ma": "T695201-PB1-A", ...}, ... 5 lua chon]}

Luat (chu SP duyet B07):
  * Mot ten -> mot ma: loc theo ma do. Ten -> nhieu ma cung nha may: KHONG doan, tra mo_ho de Sun hoi lai.
  * Cung ma tren nhieu dong (cong doan 1457 o ARMA/B/C/D): mot ma -> mot processCode, khong them lineCode (ma cong
    doan dung chung nhieu line, docs/kho-du-lieu-MES.md muc "Ma cong doan").
  * Ten trung giua hai loai (SHAFT model / cong doan): tu dung ngay truoc ("line", "may", "model", "cong doan",
    "ncc", "vat tu") chon loai. Khong co tu do -> hoi lai.
  * Ten la tu thong dung (MOTOR, press...) chi khop khi co tu loai dung truoc: "bao cao motor thang 8" khong phai
    line MO01. Ngoai le: ten do thuoc hai loai tro len (SHAFT, BASE cua TMS) -> van hoi lai.
  * Khop cum dai nhat truoc, theo ranh gioi tu: "ROTOR BELL-BTP" khong bi "ROTOR BELL" an mat.
File YAML nap mot lan (nhu planner/lookup.py); sinh lai bang `python -m app.dw.ten_goi --sinh-alias`.
"""
from __future__ import annotations

import logging
import os
import re
import unicodedata
from typing import Any, Dict, List, Optional

from app.yaml_chat import nap_chat

from app.ai import khung_tra_loi as ktl  # cau nguoi dung chi dung o khung_tra_loi (BAI56)
from . import lookup as _lookup_mod
from . import time_expressions as _te
from .domain_registry import get_registry
from .factory_registry import api_code
from .scope_filters import _fold, bien_chung

logger = logging.getLogger(__name__)

_PATH = os.path.join(os.path.dirname(__file__), "..", "config", "ten_goi.yaml")

# loai trong CSV -> khoa bo loc cua planner / scope_filters._ROW_KEYS
KHOA_LOC = {
    "line": "lineCode",
    "máy": "equipmentCode",
    "model": "modelCode",
    "vật tư": "materialCode",
    "công đoạn": "processCode",
    "NCC": "partnerCode",
}

def _han(*tu: str) -> str:
    # Chu Han qua _fold (NFKD) tach thanh jamo -> mau phai qua cung _fold moi khop chuoi da chuan
    return "|".join(re.escape(_fold(t)) for t in tu)


# Tu dung truoc ten -> loai. Da _fold (khong dau, chu thuong).
_TU_LOAI = [
    (r"line|chuyen|day chuyen|" + _han("라인"), "line"),
    (r"may|machine|thiet bi|equipment|" + _han("설비", "머신", "기계"), "máy"),
    (r"model|ma model|" + _han("모델"), "model"),
    (r"vat tu|material|linh kien|nguyen lieu", "vật tư"),
    # "tram" / "station": ten danh muc cong doan ghi "tram: FUSING" -> nguoi dung goi cong doan la tram
    (r"cong doan|process|tram|station|workstation|" + _han("공정"), "công đoạn"),
    (r"ncc|nha cung cap|supplier", "NCC"),
]
# "mấy" (bao nhieu) qua _fold cung thanh "may" -> chi coi la tu loai may khi cau goc khong co "mấy" ma khong co "máy"
_MAY_BAO_NHIEU_RE = re.compile(r"(?<!\w)mấy(?!\w)")
_MAY_THAT_RE = re.compile(r"(?<!\w)(?:máy|may|machine|thiết bị|thiet bi|equipment|설비|머신|기계)(?!\w)")


def _chi_la_may_bao_nhieu(text: Any) -> bool:
    import unicodedata

    t = unicodedata.normalize("NFC", str(text or "")).lower()[:MAX_KY_TU]
    return bool(_MAY_BAO_NHIEU_RE.search(t)) and not _MAY_THAT_RE.search(t)
_SENT_TEN = 'ZZZNAME9'

# Ten chi la mot tu thong dung (co trong cau binh thuong / ten bo phan): bat buoc co tu loai dung truoc.
# Do tren cau doi chung B07b: "bao cao motor thang 8 co gi" khop nham line MO01.
TEN_CAN_TU_TRUOC = {"motor", "base", "press", "magnet", "cover", "shaft"}

_data: Optional[Dict[str, Any]] = None


# Ky tu vo hinh (Cf) hay lot vao cau dan tu Excel / Zalo / web. KHONG bo han (b07g: "ROTOR<ZWSP>A" khong duoc dinh
# thanh ROTORA mà doan). Chi khi no dung NGAY SAU mot tu loai ("process<ZWSP>X") moi doi thanh dau cach: o do no luon
# la dau tach tu loai khoi ten, bo di thi dinh ("processfusing") va tu loai mat -> loc lang le sai loai (B65-7c P3 c).
# Lop "vo hinh" theo Unicode, khong liet ke tay (danh sach tay tung sot U+00AD, U+2061-2064, LRM/RLM): moi ky tu Cf
# (dinh dang) hoac Zs khac dau cach thuong. Dung 1 lan luc nap module, khong goi unicodedata tren chuoi nguoi dung.
def _lop_vo_hinh() -> str:
    import unicodedata

    cac = []
    for cp in list(range(0x30000)) + list(range(0xE0000, 0xE1000)):
        ch = chr(cp)
        cat = unicodedata.category(ch)
        if cat == "Cf" or (cat == "Zs" and ch != " "):
            cac.append("\\U%08x" % cp)
    return "".join(cac)


_VO_HINH = _lop_vo_hinh()
_TU_LOAI_VO_HINH_RE = re.compile(r"(?<!\w)((?:%s))[\s%s]*[%s][\s%s]*" % ("|".join(p for p, _ in _TU_LOAI), _VO_HINH, _VO_HINH, _VO_HINH))


# B65-7c P3 (d): danh sach hoi lai toi da bay nhieu dong; con lai gom thanh "va M muc khac" (M dem tu du lieu).
# Danh muc lon (hang tram ma cho mot ten) khong duoc do het vao mot cau hoi.
HOI_LAI_TOI_DA = 8


def rut_gon_dong(dong: Any, locale: Any = "vi", toi_da: int = HOI_LAI_TOI_DA) -> str:
    """Noi cac dong gach dau dong thanh mot khoi, cat o `toi_da` dong + "và M mục khác" / "and M more" / "외 M개".
    M = so dong that bi cat (len(dong) - toi_da), khong phai hang so. Du `toi_da` dong thi khong them dong nao."""
    ds = [str(d) for d in (dong or [])]
    if len(ds) <= toi_da:
        return "\n".join(ds)
    return "\n".join(ds[:toi_da] + [cau_muc_khac(len(ds) - toi_da, locale)])


def cau_muc_khac(m: int, locale: Any = "vi") -> str:
    """Duoi danh sach bi cat (luat B65-7c P3(d)): "và M mục khác" / "and M more" / "외 M개". MOT nguon cho rut_gon_dong
    va bat bien clarify cua response_blocks (B106)."""
    return ktl.cau("muc_khac", locale, n=m)


def chuan(s: Any) -> str:
    """Khoa so khop: bo dau, chu thuong, bo nhay don (ASS'Y = ASSY), gop khoang trang."""
    t = _fold(str(s or "")).replace("'", "").replace("’", "")
    t = _TU_LOAI_VO_HINH_RE.sub(r"\1 ", t)
    return re.sub(r"\s+", " ", t).strip()


def _load() -> Dict[str, Any]:
    """{nha_may: [(khoa_ten, [muc...])]} — ten dai truoc de khop cum dai nhat."""
    global _data
    if _data is not None:
        return _data
    items: List[Dict[str, Any]] = []
    try:
        with open(_PATH, "r", encoding="utf-8") as f:
            items = (nap_chat(f) or {}).get("ten_goi") or []
    except OSError as e:
        logger.exception("Khong nap duoc ten_goi.yaml: %s", e)
        items = []
    by_fac: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    for it in items:
        if not isinstance(it, dict) or it.get("loai") not in KHOA_LOC:
            continue
        # ma luon la chuoi: YAML co the doc "1457" thanh so neu ai sua tay bo nhay
        m = {k: str(it.get(k) if it.get(k) is not None else "").strip()
             for k in ("nha_may", "loai", "ten_goi", "ma", "ten_danh_muc")}
        m["dong"] = it.get("dong")
        k = chuan(m["ten_goi"])
        if k and m["ma"]:
            by_fac.setdefault(m["nha_may"].upper(), {}).setdefault(k, []).append(m)
    _data = {fac: sorted(d.items(), key=lambda kv: (-len(kv[0]), kv[0])) for fac, d in by_fac.items()}
    return _data


def _loai_truoc(prefix: str, suffix: str = '') -> Optional[str]:
    # B110: tu loai ke truoc HOAC sau ten, qua ham chung thuc_the.tim_cap_tu_loai (cam = ten dang xet).
    # prefix chi (cach cu) van dung: cam chi xuat hien sau prefix nen chi cap tu-loai-truoc-ten moi khop.
    # _TU_TRUOC_RE cu da bo (chi con _TU_LOAI lam nguon duy nhat) de khong ton tai ban viet cung thu hai.
    try:
        from .thuc_the import tim_cap_tu_loai
    except Exception:
        return None
    probe = (prefix or '') + ' ' + _SENT_TEN + (suffix or '')
    a_sen = len(prefix or '') + 1
    b_sen = a_sen + len(_SENT_TEN)
    mau = re.escape(_SENT_TEN) + r'(?![0-9A-Za-z_])'
    for loai, _ten, a, b, _ka, _kb in tim_cap_tu_loai(probe, list(_TU_LOAI), mau, phan_cach_sau=r'\s*[:=]?\s*', co=re.IGNORECASE, chi_han_truoc=True):
        if (a, b) == (a_sen, b_sen):
            return loai
    return None


def _lua_chon(muc: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Gop theo (loai, ma): 1457 bon dong -> mot lua chon."""
    out, seen = [], set()
    for m in muc:
        key = (m["loai"], m["ma"])
        if key in seen:
            continue
        seen.add(key)
        out.append({"ma": m["ma"], "loai": m["loai"], "khoa": KHOA_LOC[m["loai"]], "ten_goi": m["ten_goi"],
                    "ten_danh_muc": m["ten_danh_muc"], "dong": m["dong"]})
    return out


# Chi do ten tren ngan nay ky tu dau cau. Cau dai bat thuong (dan ca bang vao o chat, 45k ky tu) tung mat 25 s vi
# moi lan khop lai quet ca phan dau cau -> chan worker. Cau hoi that ngan hon nhieu.
MAX_KY_TU = 500
# Tu chi loai chi xet trong cua so ngay truoc ten ("cong doan" + khoang trang + ":" deu ngan hon)
_CUA_SO_TU_LOAI = 40


def _ds_chon(chon: Any) -> List[str]:
    """context.ten_goi: danh sach ma FE noi dan sau moi lan bam; chuoi don (FE cu) van nhan. Kieu khac -> bo."""
    if isinstance(chon, str):
        chon = [chon]
    if not isinstance(chon, (list, tuple)):
        return []
    return [str(c).strip().upper() for c in chon if isinstance(c, (str, int)) and str(c).strip()]


def _tim_ten(s: str, k: str):
    # Khop danh muc truoc: tim thang chuoi ten da chuan trong cau, khong dung
    # regex bien. Bien do bien_chung (scope_filters) quyet: chi Latin/so chan.
    if not k:
        return
    start = 0
    while True:
        j = s.find(k, start)
        if j < 0:
            return
        if bien_chung(s, j, j + len(k)):
            yield (j, j + len(k))
        start = j + 1


def _co_trong_cau(ma: str, s: str) -> bool:
    k = chuan(ma)
    return bool(k) and any(True for _ in _tim_ten(s, k))


def tim_ten_goi(text: Any, factory: Any, chon: Any = None) -> Dict[str, Any]:
    """{filters: {khoa: ma}, mo_ho: [lua chon]} cho ten goi dau tien CON mo ho.

    chon = danh sach ma nguoi dung da bam o khoi clarify (field "ten_goi"). Moi ten mo ho tu tim ma cua no trong
    danh sach — cau co hai ten mo ho thi bam hai lan la xong, khong hoi lai ten da chot. Ma go thang trong cau
    ("main box T695201-PB1-A") cung tinh la da chon.
    Them khoa CHI khi co: bo = {khoa: [ma...]} (cau neu >= 2 ma cung khoa -> khoa do khong loc), cau_dai = True (cau bi
    cat ma phan cat co ten), ghi_chu = [(vi, en)] uoc theo bo loc cua rieng ten goi. Ghi chu THAT (pham vi theo bo loc
    cuoi cung) do planner._merge_ten_goi tao.
    sai_loai = {"ten_goi", "loai", "khoa", "lua_chon": [lua chon]} khi cau noi ro loai ("model front flange") ma ten
    goi chi co ung vien loai khac (tru "may": tim_may lo) -> filters rong, noi goi hoi lai; lua_chon rong = khong thay.
    """
    out: Dict[str, Any] = {"filters": {}, "mo_ho": []}
    fac = api_code(str(factory or ""))
    names = _load().get(fac)
    if not names:
        return out
    full = chuan(text)
    s = full[:MAX_KY_TU]
    if not s:
        return out
    taken: List[tuple] = []
    found = []
    may_bao_nhieu = None
    sai_loai: List[tuple] = []
    # Thu thap moi lan khop roi chon tham lam theo (do dai giam, vi tri tang): cum dai
    # truoc, cung do dai thi lan khop bat dau som nhat thang. Thu tu abc cua danh muc
    # khong duoc quyet dinh ket qua. Cung (do dai, vi tri) la cung chuoi gap -> ung vien
    # cung khoa, duong mo_ho san co se xu ly (khong chon bua).
    ung_vien = []
    for k, muc in names:
        for a, b in _tim_ten(s, k):
            ung_vien.append((b - a, a, k, muc, b))
    ung_vien.sort(key=lambda x: (-x[0], x[1], x[2]))
    for _dai, a, k, muc, b in ung_vien:
            if any(a < y and x < b for x, y in taken):
                continue
            loai = _loai_truoc(s[max(0, a - _CUA_SO_TU_LOAI):a], s[b:b + _CUA_SO_TU_LOAI])
            if loai == "máy" and not any(c["loai"] == loai for c in muc):
                if may_bao_nhieu is None:
                    may_bao_nhieu = _chi_la_may_bao_nhieu(text)
                if may_bao_nhieu:
                    loai = None     # "mấy main box" la hoi so luong, khong phai "may main box"
            cands = muc
            if loai and any(c["loai"] == loai for c in muc):
                cands = [c for c in muc if c["loai"] == loai]
            elif loai:
                # B65-7 luot 4: nguoi dung noi ro loai ma ten goi khong co ung vien loai do -> khong lay ung vien sai
                # loai lang le. Khong chiem cho: ten ngan hon DUNG loai trong cung cum van duoc xet.
                # Rieng "may": tim_may co duong bao "khong thay may" (may_khong_thay) -> bo qua de duong do lo.
                # Loai khac (line / model / cong doan / vat tu / NCC) khong co duong bao rieng: bo qua = tra so toan
                # nha may cho cau hoi ve mot ten (reviewer L4: "model front flange" ra {} im lang) -> ghi lai de hoi.
                if loai != "máy":
                    sai_loai.append((a, b, loai, _lua_chon(muc)))
                continue
            elif _can_tu_truoc(k, muc):
                # tu thong dung, khong co tu loai -> coi la chu thuong, khong loc. Rieng ten cua hai loai tro len
                # (SHAFT, BASE TMS) van hoi lai (ke hoach B07b: trung loai ma khong noi loai thi hoi) — hoi thua
                # mot lan con hon loc nham.
                continue
            taken.append((a, b))
            found.append((a, _lua_chon(cands)))
    want = set(_ds_chon(chon))
    hoi_sai_loai = None
    giu: List[tuple] = []
    for a, b, loai, opts in sai_loai:
        # cum da co ten dung loai / ten sai loai dai hon trong cung cho -> khong hoi them
        if any(a < y and x < b for x, y in taken) or any(a < y and x < b for x, y, _, _ in giu):
            continue
        giu.append((a, b, loai, opts))
        # nguoi dung da bam (hoac go thang ma) mot ung vien -> lay dung ung vien do, khong hoi lai
        hit = [o for o in opts if o["ma"].upper() in want]
        if len(hit) != 1:
            hit = [o for o in opts if _co_trong_cau(o["ma"], s)]
        if len(hit) == 1:
            found.append((a, hit))
        elif hoi_sai_loai is None or a < hoi_sai_loai["vi_tri"]:
            hoi_sai_loai = {"ten_goi": opts[0]["ten_goi"] if opts else s[a:b], "loai": loai, "khoa": KHOA_LOC[loai],
                            "lua_chon": opts, "vi_tri": a}
    found.sort(key=lambda x: x[0])
    theo_khoa: Dict[str, List[Dict[str, Any]]] = {}
    for _, opts in found:
        if len(opts) > 1:
            hit = [o for o in opts if o["ma"].upper() in want]
            if len(hit) != 1:
                hit = [o for o in opts if _co_trong_cau(o["ma"], s)]
            if len(hit) == 1:
                opts = hit
        if len(opts) == 1:
            o = opts[0]
            lst = theo_khoa.setdefault(o["khoa"], [])
            if all(x["ma"] != o["ma"] for x in lst):
                lst.append(o)
        elif not out["mo_ho"]:
            out["mo_ho"] = opts
    khong_thay = _tim_khong_thay(s, names)
    if out["mo_ho"]:
        if khong_thay:
            out["khong_thay"] = khong_thay
        return out
    if hoi_sai_loai is not None:
        hoi_sai_loai.pop("vi_tri", None)
        out["sai_loai"] = hoi_sai_loai
        if khong_thay:
            out["khong_thay"] = khong_thay
        return out
    # Hai ten cung mot khoa ("line rotor a va line stator a"): bo loc chi nhan MOT ma moi khoa (scope_filters chua loc
    # danh sach ma) -> giu ma dau la tra so cua mot thu cho cau hoi hai thu. Khong loc khoa do va noi ro (luat "khong
    # giau", dieu phoi B07b vong 4); khong hoi lai vi nguoi dung da noi ro ca hai.
    if khong_thay:
        out["khong_thay"] = khong_thay
        bo = {}
    else:
        for khoa, lst in theo_khoa.items():
            if len(lst) == 1:
                out["filters"][khoa] = lst[0]["ma"]
        bo = {khoa: [o["ma"] for o in lst] for khoa, lst in theo_khoa.items() if len(lst) > 1}
    ghi_chu = ghi_chu_nhieu_ma(bo, out["filters"], fac)
    cau_dai = len(full) > MAX_KY_TU and _con_ten_bi_cat(full, names)
    if cau_dai:
        ghi_chu.append(GHI_CHU_CAU_DAI)
    # chi them khoa khi co: ket qua khong co gi van dung bang {filters: {}, mo_ho: []}
    if bo:
        out["bo"] = bo          # planner._merge_ten_goi go khoa nay khoi bo loc resolver tu dat
    if cau_dai:
        out["cau_dai"] = True
    if ghi_chu:
        out["ghi_chu"] = ghi_chu
    return out


GHI_CHU_CAU_DAI = tuple(ktl.cau("tg_cau_dai", lg, n=MAX_KY_TU) for lg in ("vi", "en", "ko"))  # BAI56: vi/en/ko


def _can_tu_truoc(k: str, muc) -> bool:
    loai_set = {c["loai"] for c in muc}
    if len(loai_set) >= 2:
        return False
    if k in TEN_CAN_TU_TRUOC:
        return True
    if loai_set != {"line"}:
        return False
    return bool(re.fullmatch(r"[a-z]+", k or ""))


def _goi_y(ung: str, loai: str, names) -> List[str]:
    import difflib

    seen = {}
    for k, muc in names:
        for it in muc:
            seen.setdefault(it["ten_goi"], (k, it["loai"]))
    tok_u = set(re.findall(r"[a-z0-9]+", ung))
    scored = []
    for ten_goc, (k, loai_muc) in seen.items():
        tok_k = set(re.findall(r"[a-z0-9]+", k))
        diem = 2 * len(tok_u & tok_k) + difflib.SequenceMatcher(None, ung, k).ratio()
        if loai_muc == loai:
            diem += 0.5
        scored.append((-diem, k, ten_goc))
    scored.sort()
    return [t for _d, _k, t in scored[:3]]


def _la_dang_ma(tu):
    # MOT dinh nghia "dang ma": cua thuc_the (tang bao ma la). Token khong phai dang ma theo thuc_the
    # thi la ung vien TEN, ten_goi_map tu bao khong_thay: khong con khe giua hai dinh nghia
    # (truoc day scope_filters._TU_MA nhan xyz2 la ma, thuc_the thi khong -> khong tang nao bao).
    try:
        from .thuc_the import _co_the_la_ma
        return bool(_co_the_la_ma(tu))
    except Exception:
        return False


def _token_da_biet(goc, fold_tok, tu_danh_muc, tu_lookup, mau_cot, registry):
    # True neu token la tu vung Sun da biet (khong phai ten la).
    if fold_tok in tu_danh_muc or fold_tok in tu_lookup or goc in tu_lookup:
        return True
    if goc in _te._DUOI_DEM or goc in _te._DAU_DEM:
        return True
    if registry is not None:
        try:
            if (registry.parse_metrics(goc)
                    or registry.canonical_entity(goc, None) is not None
                    or registry.canonical_action(goc, None) is not None
                    or registry.parse_group_by(goc)
                    or registry.priority_entity(goc) is not None):
                return True
        except Exception:
            pass
    for mau in mau_cot:
        try:
            if mau.search(goc) or mau.search(fold_tok):
                return True
        except Exception:
            continue
    return False


def _ung_vien_da_biet(tokens, ma_model, tu_danh_muc, tu_lookup, mau_cot, registry):
    # True neu ung vien KHONG phai ten la: moi token deu giai thich duoc
    # bang tu vung Sun da biet / dang ma / ma model. Moc thoi gian va gioi tu
    # moc da bi cat khoi ung vien o MOT cho (_cat_ung_vien), nen day khong
    # xu ly thoi gian nua. Dang ma (chu+so) la viec cua thuc_the.phan_loai_ma_go
    # (bao "khong tim thay ..." nhat quan moi ngon ngu): day coi token dang ma
    # la da duoc giai thich, KHONG co ngoai le "ma gia + moc cuoi cau".
    for tok in tokens:
        nfc_tok = unicodedata.normalize('NFC', tok)
        try:
            goc = _te._bo_tro_ko(nfc_tok)
        except Exception:
            goc = nfc_tok
        if not (goc in ma_model or _la_dang_ma(goc) or _la_dang_ma(tok)
                or _token_da_biet(goc, tok, tu_danh_muc, tu_lookup, mau_cot, registry)):
            return False
    return True


def _tu_ngung_ten() -> frozenset:
    # Tu chuc nang cua ontology.khung.tu_ngung_ten (vi + en), da _fold. Thieu / hong -> tap rong.
    try:
        from .hieu_cau import _khung_ontology
        kv = _khung_ontology().get("tu_ngung_ten") or {}
        return frozenset(_fold(str(w)) for ds in kv.values() for w in (ds or []))
    except Exception:
        return frozenset()


def _la_tu_ngung(tok, registry, ngung, gioi_tu):
    # Token khong the la mot phan cua ten la: gioi tu moc, tu dem/hoi, tu chuc nang (YAML), don vi nhom /
    # chi so (registry). Moi nhom lay tu nguon co san, khong danh sach viet tay trong ma.
    try:
        goc = _te._bo_tro_ko(unicodedata.normalize('NFC', tok))
    except Exception:
        goc = tok
    if tok in gioi_tu or goc in gioi_tu or tok in ngung or goc in ngung:
        return True
    if goc in _te._DUOI_DEM or goc in _te._DAU_DEM or tok in _te._DUOI_DEM or tok in _te._DAU_DEM:
        return True
    if registry is not None:
        try:
            if registry.parse_group_by(goc) or registry.parse_metrics(goc):
                return True
        except Exception:
            pass
    return False


def _cat_ung_vien(doan, registry, ngung, gioi_tu, ranh_toi=None):
    # MOT cho chung cho moi ngon ngu: cat doan chu sau tu loai thanh cac token ung vien.
    # Cat tai (1) cum thoi gian dau tien (hieu_thoi_gian) va bo gioi tu moc dung ngay truoc no,
    # (2) tu loai ke tiep (ranh_toi), (3) tu ngung dau tien. Ten khong bao gio chua moc thoi gian,
    # nen truong `ten` hien thi cung sach o moi ngon ngu.
    # _fold co the tach Hangul thanh jamo; hieu_thoi_gian can NFC (nhu v8) nen cat tren ban NFC
    ke_toi = ranh_toi
    doan = unicodedata.normalize('NFC', doan)
    cat = len(doan) if ke_toi is None else min(len(doan), ke_toi)
    try:
        for sp in _te.hieu_thoi_gian(doan) or []:
            if sp.get('loai') in ('moc', 'hoi_lai', 'chia_nhom') and sp.get('span'):
                cat = min(cat, sp['span'][0])
    except Exception:
        pass
    tokens = []
    for tok in doan[:cat].split():
        if tok == '-':
            continue
        if _la_tu_ngung(tok, registry, ngung, gioi_tu):
            break
        tokens.append(tok)
        if len(tokens) >= 5:
            break
    # tu ngung sau token cuoi da cat o tren; gioi tu moc ngay truoc moc thoi gian
    # cung la tu ngung nen khong con sot lai trong tokens.
    return tokens


def _tim_khong_thay(s: str, names) -> List[Dict[str, Any]]:
    cum = [("day chuyen", "line"), ("line", "line"), ("chuyen", "line"),
           (_fold("라인"), "line"), ("model", "model"), (_fold("모델"), "model")]
    cum.sort(key=lambda x: -len(x[0]))
    vi_tri = []
    for cum_tu, loai in cum:
        start = 0
        while True:
            j = s.find(cum_tu, start)
            if j < 0:
                break
            if bien_chung(s, j, j + len(cum_tu)):
                vi_tri.append((j, j + len(cum_tu), loai))
            start = j + 1
    vi_tri.sort()
    ma_set = set()
    tu_danh_muc = set()
    for _k, muc in names:
        tu_danh_muc.update(str(_k).split())
        for it in muc:
            ma_set.add(str(it['ma']).strip().upper())
    # Tu vung Sun da biet (S2, v7): chi dung lai cac lop co san, khong
    # chep danh sach moi. Lop nao nap loi thi rong (khong vo ham).
    try:
        tu_lookup = set()
        for _phan in (_lookup_mod._load() or {}).values():
            if isinstance(_phan, dict):
                for _gia_tri in _phan.values():
                    if isinstance(_gia_tri, str):
                        tu_lookup.add(_gia_tri.casefold())
    except Exception:
        tu_lookup = set()
    try:
        from app.ai.phep_tinh import _phu as _nap_phu
        mau_cot = [mau for _cot, _ds in ((_nap_phu(None) or {}).get('cot') or []) for mau in _ds]
    except Exception:
        mau_cot = []
    try:
        registry = get_registry()
    except Exception:
        registry = None
    try:
        from app.planner.tool_selector import _model_trong_cau
        ma_model = {m.rstrip('.').casefold() for m in _model_trong_cau(s) or []}
    except Exception:
        ma_model = set()
    ngung = _tu_ngung_ten()
    gioi_tu = _te.gioi_tu_moc()
    out = []
    da_thay = set()
    cuoi = -1
    # B110-V2: _tim_khong_thay khong tu doc ten sau tu loai nua ma dung luat chung
    # thuc_the.tim_cap_tu_loai / tro tu Han (khong them danh sach tro tu o day).
    try:
        from .thuc_the import _co_chu_han as _co_han, _do_dai_tro_tu_han_ranh as _do_dai_tro_tu_han, tim_cap_tu_loai as _tim_cap
    except Exception:
        _co_han = _do_dai_tro_tu_han = _tim_cap = None
    for a, b, loai in vi_tri:
        if a < cuoi:
            continue
        cuoi = b
        pos = b
        while pos < len(s) and s[pos] in " :=":
            pos += 1
        if pos >= len(s):
            continue
        # (B) Token dau sau tu loai la tro tu Han ('라인의', '라인에서', '라인 의'):
        # cum tu loai da ket thuc, token sau khong phai ten -> khong co ten la o day.
        if _do_dai_tro_tu_han is not None and _do_dai_tro_tu_han(s, pos) > 0:
            continue
        # (A) Tu loai Han da co ten dung TRUOC no ('LA01 라인', 'LA01의 라인'): cap
        # (tu loai, ten) da du, token sau tu loai khong phai ten cua no nua.
        if _tim_cap is not None and _co_han is not None:
            cum_tu = s[a:b]
            if _co_han(cum_tu):
                try:
                    cap_truoc = any(
                        ka == a and kb == b and b_ten <= a
                        for _l, _t, _a_ten, b_ten, ka, kb in _tim_cap(
                            s, [(re.escape(cum_tu), loai)], r'[^\W_]+'))
                except Exception:
                    cap_truoc = False
                if cap_truoc:
                    continue
        biet = False
        for k, _muc in names:
            if s.startswith(k, pos) and bien_chung(s, pos, pos + len(k)):
                biet = True
                break
            # Ten danh muc co the chua chinh tu loai ("line rotor a"): ung vien
            # sau tu loai nam trong mot ten da khop thi khong phai ten la.
            for a2, b2 in _tim_ten(s, k):
                if a2 <= pos < b2:
                    biet = True
                    break
            if biet:
                break
        if biet:
            continue
        # Quet token theo lop ky tu Unicode (chu cai / chu so o moi script), khong chi
        # [a-z0-9]: ten la phi Latin (Han, Cyrillic, Kana...) cung phai ra khong_thay.
        end = pos
        while end < len(s) and (s[end].isalpha() or s[end].isdigit() or s[end] in " -"):
            end += 1
        # tu loai ke tiep (vd "라인" thu hai) la ranh: ten khong chua tu loai khac.
        ke = [a2 - pos for a2, _b2, _l2 in vi_tri if a2 > pos]
        tokens = _cat_ung_vien(s[pos:end], registry, ngung, gioi_tu, ke[0] if ke else None)
        if not tokens:
            continue
        ung = " ".join(tokens)
        if re.fullmatch(r"[0-9]+", ung):
            continue
        # S2 (v7): bo _GIOI_TU va regex ma cua v6; ung vien duoc giai thich
        # het bang tu vung / dang ma / moc thoi gian thi khong phai ten la.
        if _ung_vien_da_biet(tokens, ma_model, tu_danh_muc, tu_lookup, mau_cot, registry):
            continue
        if ung.upper() in ma_set:
            continue
        if ung in da_thay:
            continue
        da_thay.add(ung)
        out.append({"ten": ung, "goi_y": _goi_y(ung, loai, names)})
    return out


def co_ma(khoa: str, ma: Any, factory: Any) -> bool:
    if not khoa or ma is None:
        return False
    m = str(ma).strip().upper()
    if not m:
        return False
    fac = api_code(str(factory or ""))
    if not fac:
        return False
    for _ten, muc in _load().get(fac) or []:
        for it in muc:
            if KHOA_LOC.get(it["loai"]) != khoa:
                continue
            if str(it["ma"]).strip().upper() == m or _gon(it["ma"]) == _gon(m):
                return True
    return False


def _con_ten_bi_cat(full: str, names) -> bool:
    """Phan bi cat co ten goi nao tron tu khong. `in` loc truoc (C, tuyen tinh) roi moi regex ranh gioi tu:
    "database" sau ky tu 500 khong phai ten "base"."""
    tail = full[MAX_KY_TU - _CUA_SO_TU_LOAI:]
    return any(k in tail and any(True for _ in _tim_ten(tail, k)) for k, _ in names)


# Filter key -> khung_tra_loi key of its name-kind label: the (vi, en, ko) triple
# lives in khung_tra_loi under name_kind_* (one shared source for user-visible
# words); this map only names the key per filter key. The English plural is used
# only inside English sentences, so it stays here as an English-only table.
_TEN_KHOA = {
    "lineCode": "name_kind_line",
    "equipmentCode": "name_kind_equipment",
    "modelCode": "name_kind_model",
    "materialCode": "name_kind_material",
    "processCode": "name_kind_process",
    "partnerCode": "name_kind_partner",
}
_TEN_KHOA_EN_PLURAL = {
    "lineCode": "lines",
    "equipmentCode": "machines",
    "modelCode": "models",
    "materialCode": "materials",
    "processCode": "processes",
    "partnerCode": "suppliers",
}

# Khoa ten goi bo (>= 2 ma) -> moi khoa cung chieu ma resolver / lop schema co the tu dat tu cau
KHOA_ANH_EM = {
    "lineCode": ("lineCode", "lineName", "lineCodes"),
    "equipmentCode": ("equipmentCode", "equipment"),
    "modelCode": ("modelCode", "modelCodes"),
    "materialCode": ("materialCode",),
    "processCode": ("processCode",),
    "partnerCode": ("partnerCode",),
}


def ghi_chu_nhieu_ma(bo: Dict[str, List[str]], filters: Dict[str, Any], factory: Any, co_ko: bool = False) -> List[tuple]:
    """Ghi chu cho khoa khong loc vi cau neu >= 2 ma. Pham vi doc tu `filters` dua vao — planner goi lai voi bo loc
    CUOI CUNG (sau resolver), khong doan. co_ko=True -> bo ba (vi, en, ko).

    Chu SP 19/10 (H74): cau DAU phai noi ro "day la so toan <pham vi>, chua tach theo <cac ma> ban hoi" — nguoi doc
    luot qua cau dau van khong tuong so do la cua tung line."""
    out = []
    if not bo:
        return out
    f = filters if isinstance(filters, dict) else {}
    lines = [str(x) for x in (f.get("lineCodes") or []) if x] or ([str(f["lineCode"])] if f.get("lineCode") else [])
    if not lines and f.get("lineName"):
        lines = [str(f["lineName"])]
    fac = api_code(str(f.get("factoryCode") or factory or "")) or str(factory or "")
    ds = ", ".join(lines) if lines else fac
    pv_k = "nhm_pv_line" if lines else "nhm_pv_nm"
    pv = [ktl.cau(pv_k, lg, ds=ds) for lg in ("vi", "en", "ko")]
    for khoa, codes in bo.items():
        _khoa_key = _TEN_KHOA.get(khoa)
        if _khoa_key:
            vi, en, ko = ktl.cau(_khoa_key, "vi"), ktl.cau(_khoa_key, "en"), ktl.cau(_khoa_key, "ko")
            ens = _TEN_KHOA_EN_PLURAL[khoa]
        else:
            vi = en = ens = ko = khoa
        ma = ", ".join(codes)
        g = tuple(ktl.cau("nhm_ghi", lg, pv=pv[i], ma=ma, n=len(codes), tp=tp, t=t)
                  for i, (lg, tp, t) in enumerate((("vi", vi, vi), ("en", ens, en))))
        if co_ko:
            g += (ktl.cau("nhm_ghi", "ko", pv=pv[2], ma=ma, n=len(codes), tp=ko, t=ko),)
        out.append(g)
    return out


# Tu chi loai o DAU gia tri, theo dung loai cua muc: LLM dat line="ROTOR A" trong khi ten goi duyet la "line rotor a"
# (B07g2) -> so khop sau khi bo tu nay o ca hai phia. Chi bo theo loai cua muc nen "model rotor a" khong thanh line.
_TU_LOAI_DAU = {loai: re.compile(r"^(?:%s)(?!\w)\s*[:=]?\s*" % p) for p, loai in _TU_LOAI}


def _bo_tu_loai(k: str, loai: str) -> str:
    rx = _TU_LOAI_DAU.get(loai)
    con = rx.sub("", k, count=1).strip() if rx else k
    # chi con tu loai ("line") -> giu nguyen, khong de chuoi rong khop nham
    return con or k


def la_ten_cua_ma(gia_tri: Any, khoa: str, ma: Any, factory: Any = None) -> bool:
    """gia_tri (LLM / resolver dat vao params) co phai TEN cua `ma` khong — trung mot ten goi da duyet hoac ten danh
    muc cua ma do. Lop schema tung dua model="ROTOR BELL" thay vi 10101-R01 -> loc nguyen ma ra 0 dong.

    factory: chi xet muc cua nha may do (cung mot ma co the la hai thu o TMS va DJVN). None / rong = moi nha may."""
    k = chuan(gia_tri)
    m = str(ma or "").strip().upper()
    if not k or not m or k == chuan(m):
        return False
    fac = api_code(str(factory or ""))
    for nha_may, names in _load().items():
        if fac and nha_may != fac:
            continue
        for ten, muc in names:
            for it in muc:
                if it["ma"].upper() != m or KHOA_LOC.get(it["loai"]) != khoa:
                    continue
                dm = chuan(it["ten_danh_muc"])
                if k == ten or k == dm:
                    return True
                # chi nhan khi phan con lai khop NGUYEN cum ten cua dung ma nay ("rotor ab", "rotor" van la khong)
                kb, tb = _bo_tu_loai(k, it["loai"]), _bo_tu_loai(ten, it["loai"])
                if kb == tb or kb == dm:
                    return True
    return False


def _gon(s: Any) -> str:
    """chuan() roi bo moi ky tu khong phai chu/so: "ASS B" / "ass-b" / "ＡＳＳＢ" deu thanh "assb"."""
    return re.sub(r"[\W_]+", "", chuan(s))


def _ma_cua_khoa(khoa: str, fac: str) -> set:
    """Ma (da _gon) cua khoa o nha may fac trong ten_goi.yaml — cung nguon voi tim_ten_goi / la_ten_cua_ma."""
    out = set()
    for _ten, muc in _load().get(fac) or []:
        for it in muc:
            if KHOA_LOC.get(it["loai"]) == khoa:
                out.add(_gon(it["ma"]))
    return out


def la_ma_bi_cat(gia_tri: Any, khoa: str, ma: Any, factory: Any = None) -> bool:
    """B07c1: LLM chep ma ten goi bi cat duoi ("line ass b" -> line='ASS' trong khi ten goi ra ASSB) hoac viet khac
    hoa/khoang trang ("assb", "ASS B"). Loc theo 'ASS' ra 0 dong ma khong bao loi.

    Chi True khi CHAC: biet nha may va danh muc cua no; `ma` la ma cua khoa o nha may do; gia_tri (da _gon) la tien to
    cua ma (hoac bang ma) va KHONG phai ma nao khac trong danh muc. Danh muc YAML chi gom ma co ten goi -> khong dung
    "khong co trong danh muc" de thay gia tri bat ky (ARMA that nhung khong co ten goi); chi nhan dang cat duoi."""
    if not isinstance(gia_tri, str):
        return False
    fac = api_code(str(factory or ""))
    if not fac:
        return False
    g, m = _gon(gia_tri), _gon(ma)
    if not g or not m:
        return False
    ds = _ma_cua_khoa(khoa, fac)
    if m not in ds:
        return False
    if g == m:
        return True
    return g not in ds and m.startswith(g)


def nhan_lua_chon(o: Dict[str, Any]) -> str:
    """'ma — ten danh muc' cho nut hoi lai (main box: 5 nut cung ten danh muc, ma moi phan biet duoc)."""
    return "%s — %s" % (o["ma"], o["ten_danh_muc"] or o["ten_goi"])


def nhan_loai(loai: Any, lang: Any = "vi") -> str:
    """Nhan loai ("vật tư", "máy"...) theo locale cho cau hoi lai; bang duy nhat o thuc_the.ten_loai."""
    from . import thuc_the
    return thuc_the.ten_loai(str(loai or ""), lang)  # lang giu nguyen gia tri tho: ktl.ngon_ngu quyet


def cau_hoi_sai_loai(sl: Dict[str, Any], nha_may: Any, lang: Any = "vi") -> str:
    """Cau hoi lai cho tim_ten_goi(...)["sai_loai"]: noi ro loai nguoi dung neu KHONG co ten do, ten do la gi, roi hoi
    (B65-7 L4 reviewer: ten nguoi dung neu khong bao gio bi bo ma cau tra loi khong nhac). Ham thuan, khong I/O."""
    ngon = ("vi", "en", "ko")[ktl.ngon_ngu(lang)]
    ten = str(sl.get("ten_goi") or "")
    nm = str(nha_may or "")
    khoa = sl.get("khoa") or ""
    opts = [o for o in (sl.get("lua_chon") or []) if isinstance(o, dict) and o.get("ma")]
    _l_key = _TEN_KHOA.get(khoa)
    l = ktl.cau(_l_key, ngon) if _l_key else khoa
    if not opts:
        return ktl.cau("tsl_khong_tim", ngon, l=l, ten=ten, nm=nm)
    khoa_c = {o.get("khoa") for o in opts}
    k_c = next(iter(khoa_c)) if len(khoa_c) == 1 else ""
    _c_key = _TEN_KHOA.get(k_c) or "name_kind_code"
    if len(opts) == 1:
        c = ktl.cau(_c_key, ngon)
        cau = ktl.cau("tsl_mot", ngon, l=l, ten=ten, nm=nm, c=c, ma=opts[0]["ma"])
    else:
        c = _TEN_KHOA_EN_PLURAL.get(k_c, "codes") if ngon == "en" else ktl.cau(_c_key, ngon)
        cau = ktl.cau("tsl_nhieu", ngon, l=l, ten=ten, nm=nm, c=c, n=len(opts))
    return cau + "\n" + rut_gon_dong(["• **%s** (%s)" % (nhan_lua_chon(o), nhan_loai(o.get("loai"), ngon)) for o in opts], ngon)
