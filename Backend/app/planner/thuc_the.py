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

try:
    import yaml
except Exception:  # pragma: no cover
    yaml = None

from .factory_registry import api_code
from .scope_filters import _fold

logger = logging.getLogger(__name__)

_PATH = os.path.join(os.path.dirname(__file__), "..", "config", "chuan_hoa_ten.yaml")

KHOA_MAY = "equipmentCode"

# Doc truoc khi chay: chi tham so $1. DISTINCT ON + uu tien RUNNING nhu dw_reader (mot ma co the co ca dong DELETED
# lan RUNNING; ten lay theo ban RUNNING).
SQL_DANH_MUC_MAY = (
    "SELECT DISTINCT ON (equipment_code) equipment_code, equipment_name, equipment_class_name, line_id, state "
    "FROM core.dim_equipment WHERE factory = $1 AND equipment_code IS NOT NULL "
    "ORDER BY equipment_code, state IS DISTINCT FROM 'RUNNING', equipment_id DESC NULLS LAST"
)

_cfg: Optional[Dict[str, Any]] = None


def _cfg_load() -> Dict[str, Any]:
    """yaml hong / thieu -> luat rong (khong khop gi them), khong nem loi: thieu luat thi hoi lai con hon doan."""
    global _cfg
    if _cfg is not None:
        return _cfg
    raw: Dict[str, Any] = {}
    if yaml is None:
        logger.warning("PyYAML chua cai; thuc_the khong co luat chuan hoa ten")
    else:
        try:
            with open(_PATH, "r", encoding="utf-8") as f:
                raw = yaml.safe_load(f) or {}
        except Exception as e:  # noqa: BLE001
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
            out["ten"].append(t)
    s = "".join(c.lower() if len(c.lower()) == 1 else c for c in goc)
    tu_nm = _cum_re(cfg["nm_tu_loai"])
    if not tu_nm:
        return out
    tu_all = _cum_re(cfg["nm_tu_tat_ca"])
    if tu_all and re.search(r"(?<![^\W_])(?:%s)\s+(?:%s)(?![^\W_])" % (tu_all, tu_nm), s):
        out["tat_ca"] = True
    for m in re.finditer(r"(?<![^\W_])(?:%s)\s+([^\W_]+)" % tu_nm, s):
        a, b = m.span(1)
        if any(x <= a < y for x, y in vung) or _la_ma_gach_so(s, b):
            continue
        tok_goc = goc[a:b]
        if m.group(1) in cfg["nm_tu_bo_qua"] or len(tok_goc) < 2:
            continue
        if cfg["ten_la_can_hoa_hoac_so"] and not (sum(c.isupper() for c in tok_goc) >= 2
                                                   or any(c.isdigit() for c in tok_goc)):
            continue
        cand = tok_goc.upper()
        # go thieu / go sai (thieu ky tu cuoi): de resolver tu sua, khong tu choi (giong app._unknown_factory_in_text)
        if cand in ten or (len(cand) >= 3 and any(k.startswith(cand) or cand.startswith(k) for k in ten)):
            continue
        if cand not in out["la"]:
            out["la"].append(cand)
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
                    "khoa": KHOA_MAY, "loai": "máy"})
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
        if k + 1 < len(T) and T[k + 1] in don_vi:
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


def _ket_qua() -> Dict[str, Any]:
    return {"chon": None, "mo_ho": [], "nhieu": [], "khong_thay": False, "goi_y_nha_may": []}


def _ds_chon(chon: Any) -> set:
    if isinstance(chon, str):
        chon = [chon]
    if not isinstance(chon, (list, tuple)):
        return set()
    return {str(c).strip().upper() for c in chon if isinstance(c, (str, int))}


def _tim_trong(T: List[str], s: str, rows: List[Dict[str, Any]], cfg: Dict[str, Any], chon: Any,
               khong_so: set):
    """Tim trong mot tap dong -> (loai, [lua chon]) voi loai: "chon" (1 may), "nhieu" (cau neu >= 2 may khac nhau),
    "mo_ho" (mot ten ung nhieu may), "sai_so" (ten dung, so may khong co); khong nhac may -> None."""
    if not rows:
        return None
    theo_khoa, theo_ma, so = _chi_muc(rows, cfg)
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

def tim_may(text: Any, factory: Any, danh_muc: Any, chon: Any = None) -> Dict[str, Any]:
    """Ham thuan: {"chon": lua chon | None, "mo_ho": [lua chon], "nhieu": [lua chon], "khong_thay": bool,
    "goi_y_nha_may": [ten]}. nhieu = cau neu >= 2 may khac nhau (noi goi so sanh / hoi lai, khong lay mot).

    danh_muc: list dong {"factory", "equipment_code", "equipment_name", "equipment_class_name", ...} (nap_danh_muc_may);
    dong khong co "factory" coi la cua `factory`. factory rong -> tim tren moi nha may.
    khong_thay = cau CO nhac mot may nhung khong chot duoc: so may khong ton tai, hoac may chi co o nha may khac
    (goi_y_nha_may = nha may do; khong tu doi nha may). Cau khong nhac may: ca bon truong rong / False.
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
    trong, ngoai = [], []
    for r in danh_muc:
        if not isinstance(r, dict) or not str(r.get("equipment_code") or "").strip():
            continue
        rf = api_code(str(r.get("factory") or fac or ""))
        r2 = dict(r)
        r2["_fac"] = rf
        (trong if (not fac or rf == fac) else ngoai).append(r2)
    kq = _tim_trong(T, s, trong, cfg, chon, khong_so)
    if kq is None:
        kq2 = _tim_trong(T, s, ngoai, cfg, chon, khong_so) if fac else None
        if kq2 is not None and kq2[1]:
            out["khong_thay"] = True
            out["goi_y_nha_may"] = sorted({ten_hien_thi(o["nha_may"]) for o in kq2[1] if o["nha_may"]})
        return out
    loai, opts = kq
    if loai == "sai_so":
        out["khong_thay"] = True
    elif loai == "chon":
        out["chon"] = opts[0]
    else:
        out[loai] = opts
    return out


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
    except Exception as e:  # noqa: BLE001 — kho tat / mat ket noi / qua gio: khong nhan ten may, khong vo cau hoi
        logger.warning("thuc_the: khong nap duoc danh muc may %s: %s", fac, type(e).__name__)
        _DM_CACHE[fac] = (now + cfg["cache_loi_s"], [])
        return []


# ---------------------------------------------------------------- gop

def nhan_dien(text: Any, factory_ctx: Any, danh_muc: Any = None, chon: Any = None) -> Dict[str, Any]:
    """Mot cua: {"nha_may": nha_may_trong_cau, "factory": nha may dung de tra, "may": tim_may, "ten_goi": tim_ten_goi}.

    factory = nha may DUY NHAT cau neu; cau khong neu -> nha may ngu canh; cau neu >= 2 nha may -> rong (tra may tren
    moi nha may, ten goi khong loc) — noi goi quyet so sanh / hoi lai.
    """
    from .ten_goi_map import tim_ten_goi

    nm = nha_may_trong_cau(text)
    if len(nm["ma"]) == 1:
        fac = nm["ma"][0]
    elif not nm["ma"] and _sach(factory_ctx).strip():
        fac = api_code(_sach(factory_ctx).strip())
    else:
        fac = ""
    may = tim_may(text, fac, danh_muc, chon) if danh_muc else _ket_qua()
    try:
        tg = tim_ten_goi(text if isinstance(text, str) else "", fac, chon) if fac else {"filters": {}, "mo_ho": []}
    except Exception as e:  # noqa: BLE001 — ten goi hong khong lam vo nhan dien nha may / may
        logger.warning("thuc_the: tim_ten_goi loi: %s", type(e).__name__)
        tg = {"filters": {}, "mo_ho": []}
    return {"nha_may": nm, "factory": fac, "may": may, "ten_goi": tg}
