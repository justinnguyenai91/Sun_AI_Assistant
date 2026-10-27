"""MUSE-C15: cau neu >= 2 line."""
from __future__ import annotations
import re
import unicodedata
from typing import Any, Dict, List, Optional
from . import thuc_the
from . import factory_registry
from .factory_registry import api_code
SQL_DANH_MUC_LINE_PK = ("SELECT DISTINCT line_code, line_id, line_state FROM core.dim_org WHERE factory = $1 AND line_code IS NOT NULL AND line_id IS NOT NULL")
def _khoa(s: Any) -> str:
    try:
        return thuc_the._khoa_ma(s)
    except Exception:
        return re.sub(r"[^A-Za-z0-9]", "", str(s or "")).upper()


def _sach(v: Any) -> str:
    try:
        t = unicodedata.normalize("NFKC", v if isinstance(v, str) else "")
    except Exception:
        return ""
    out: List[str] = []
    for c in t:
        cat = unicodedata.category(c)
        if cat in ("Cc", "Cf"):
            if c.isspace():
                out.append(" ")
            continue
        out.append(c)
    return "".join(out)
def _lm(chi_muc: Any) -> Dict[str, str]:
    out: Dict[str, str] = {}
    try:
        theo = (chi_muc or {}).get("theo_khoa") or {}
    except Exception:
        return out
    if not isinstance(theo, dict):
        return out
    for khoa, d in theo.items():
        if not isinstance(d, dict):
            continue
        mas = d.get("line")
        if isinstance(mas, (list, tuple)) and mas and isinstance(mas[0], str) and mas[0].strip():
            out.setdefault(str(khoa), mas[0].strip())
    return out


def _norm_fold(t: str) -> str:
    try:
        from .scope_filters import _fold as _f
        return _f(t)
    except Exception:
        import unicodedata as _u
        tt = _u.normalize("NFD", t.lower())
        return "".join(c for c in tt if _u.category(c) != "Mn")




def _bien_ma(s: str, j: int, n: int) -> bool:
    from .scope_filters import bien_chung

    if j < 0 or j + n > len(s):
        return False
    if j > 0 and s[j - 1] == "_":
        return False
    if j + n < len(s) and s[j + n] == "_":
        return False
    return bien_chung(s, j, j + n)


_SENT_LINE = 'ZZZNAME9'


def _tu_line():
    try:
        from .scope_filters import _tu_loai_han

        han_ds = _tu_loai_han().get('lineCode', [])
    except Exception:
        han_ds = []
    pats = [r'line|day\s*chuyen|d[\u00e2a]y\s*chuy[\u1ec1e]n']
    for _w in han_ds:
        pats.append(_w)
        try:
            han_fold = _norm_fold(_w)
        except Exception:
            han_fold = ''
        if han_fold and han_fold not in pats:
            pats.append(han_fold)
    return [(p, 'line') for p in pats]


def _cap_line_ke(probe, a_sen, b_sen):
    # B110: kiem mot cap (tu loai line, ten cam) qua ham chung; chi tinh cap co ten dung la cam.
    try:
        from .thuc_the import tim_cap_tu_loai
    except Exception:
        return False
    mau = re.escape(_SENT_LINE) + r'(?![0-9A-Za-z_])'
    for _loai, _ten, a, b, _ka, _kb in tim_cap_tu_loai(probe, _tu_line(), mau, phan_cach_sau=r'\s*[,;:]?\s*', co=re.IGNORECASE):
        if (a, b) == (a_sen, b_sen):
            return True
    return False


def _truoc_line(s: str, j: int) -> bool:
    from .scope_filters import _tu_loai_han, la_latin_hoac_so

    win = s[max(0, j - 24):j]
    w = _norm_fold(win).strip().rstrip(":=")
    for cum in ("day chuyen", "line", "chuyen"):
        if w.endswith(cum):
            dau = len(w) - len(cum)
            if dau == 0 or not la_latin_hoac_so(w[dau - 1]):
                return True
    try:
        han_ds = _tu_loai_han().get('lineCode', [])
    except Exception:
        han_ds = []
    if any(w and w in s[max(0, j - 8):j] for w in han_ds):
        return True
    return False


def _sau_line(s: str, j: int, n: int) -> bool:
    if j < 0 or j + n > len(s):
        return False
    return _cap_line_ke(_SENT_LINE + s[j + n:], 0, len(_SENT_LINE))


def _gan_line(s: str, tok: str) -> bool:
    if not isinstance(s, str) or not isinstance(tok, str) or not tok:
        return False
    low = s.lower()
    tl = tok.lower()
    n = len(tok)
    start = 0
    while True:
        j = low.find(tl, start)
        if j < 0:
            return False
        if _bien_ma(low, j, n) and (_truoc_line(s, j) or _sau_line(s, j, n)):
            return True
        start = j + 1
        if start >= len(low):
            return False



def _quet_gach(s: str, lm: Any) -> List[str]:
    if not isinstance(lm, dict) or not lm:
        return []
    out: List[str] = []
    for m in re.finditer(r"[A-Za-z0-9_-]{1,64}", s):
        tok = m.group(0)
        if "-" not in tok and "_" not in tok:
            continue
        if _khoa(tok) in lm:
            continue
        ps = [p for p in re.split(r"[-_]", tok) if p.strip()]
        if len(ps) >= 2 and all(_khoa(p) in lm for p in ps) and tok not in out:
            out.append(tok)
    return out
def tim_cac_line(text: Any, factory: Any, chi_muc: Any, chi_muc_khac: Any = None) -> Dict[str, Any]:
    """Cau neu >= 2 line -> danh sach ma line + hoi lai.

    Khi ``hoi_lai`` khac rong thi ben goi PHAI hoi lai, khong chay
    voi danh sach ``lines`` thieu.
    """
    if not isinstance(text, str) or not text:
        return {"lines": [], "hoi_lai": []}
    if not isinstance(chi_muc, dict) or not chi_muc.get("theo_khoa"):
        return {"lines": [], "hoi_lai": []}
    s = _sach(text)
    if not s:
        return {"lines": [], "hoi_lai": []}
    try:
        kq = thuc_the.phan_loai_ma_go(text, factory, chi_muc, chi_muc_khac)
    except Exception:
        return {"lines": [], "hoi_lai": []}
    if not isinstance(kq, dict):
        return {"lines": [], "hoi_lai": []}
    lines: List[str] = []
    seen = set()
    for c in kq.get("chon") or []:
        if not isinstance(c, dict):
            continue
        if c.get("khoa") != "lineCode" or c.get("loai") != "line":
            continue
        ma = c.get("ma")
        if not isinstance(ma, str) or not ma.strip():
            continue
        k = _khoa(ma)
        if k and k not in seen:
            seen.add(k)
            lines.append(ma.strip())
    hoi: List[Dict[str, Any]] = []
    for m in kq.get("mo_ho") or []:
        if not isinstance(m, dict):
            continue
        lua = [u for u in (m.get("lua_chon") or []) if isinstance(u, dict) and u.get("loai") == "line"]
        if lua:
            hoi.append({"ma_go": str(m.get("ma_go") or ""), "ly_do": "mo_ho", "lua_chon": lua})
    for n in kq.get("nha_may_khac") or []:
        if not isinstance(n, dict) or n.get("loai") != "line":
            continue
        hoi.append({"ma_go": str(n.get("ma_go") or ""), "ly_do": "nha_may_khac",
                    "lua_chon": [{"nha_may": n.get("nha_may"), "loai": n.get("loai")}]})
    kt = [t for t in (kq.get("khong_thay") or []) if isinstance(t, str) and t]
    lm = _lm(chi_muc)
    for tok in kt:
        ps = [p for p in re.split(r"[-_]", tok) if p.strip()]
        if ("-" in tok or "_" in tok) and len(ps) >= 2 and ps and all(_khoa(p) in lm for p in ps):
            hoi.append({"ma_go": tok, "ly_do": "ghep_gach", "lua_chon": []})
        elif _gan_line(s, tok):
            hoi.append({"ma_go": tok, "ly_do": "khong_thay", "lua_chon": []})
    if not any(h.get("ly_do") == "ghep_gach" for h in hoi):
        for tok in _quet_gach(s, lm):
            if tok not in kt and all(h.get("ma_go") != tok for h in hoi):
                hoi.append({"ma_go": tok, "ly_do": "ghep_gach", "lua_chon": []})
    try:
        from .ten_goi_map import tim_ten_goi as _tim_ten_goi

        rt = _tim_ten_goi(text, factory) or {}
    except Exception:
        rt = {}
    if isinstance(rt, dict):
        for ma_ten in (rt.get("bo") or {}).get("lineCode") or []:
            kk = _khoa(ma_ten)
            if kk and kk not in seen:
                seen.add(kk)
                lines.append(ma_ten)
        if rt.get("filters", {}).get("lineCode"):
            ma_ten = rt["filters"]["lineCode"]
            kk = _khoa(ma_ten)
            if kk and kk not in seen:
                seen.add(kk)
                lines.append(ma_ten)
        for muc in rt.get("khong_thay") or []:
            ten_la = str((muc or {}).get("ten") or "")
            if ten_la and all(h.get("ma_go") != ten_la for h in hoi):
                hoi.append({"ma_go": ten_la, "ly_do": "khong_thay", "lua_chon": []})
        if rt.get("mo_ho"):
            lua = [u for u in rt["mo_ho"] if isinstance(u, dict) and u.get("loai") == "line"]
            if lua and all(h.get("ly_do") != "mo_ho" for h in hoi):
                hoi.append({"ma_go": "", "ly_do": "mo_ho", "lua_chon": lua})
    return {"lines": lines, "hoi_lai": hoi}

def _cid(v: Any) -> Optional[int]:
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v if v > 0 else None
    if isinstance(v, str):
        t = v.strip()
        if t and re.fullmatch(r"[0-9]+", t):
            try:
                n = int(t)
            except Exception:
                return None
            return n if n > 0 else None
    return None


def _nha_may_biet() -> set:
    try:
        codes = factory_registry._codes()
        if isinstance(codes, dict):
            return {str(v).strip().upper() for v in codes.values() if isinstance(v, str) and v.strip()} | set(factory_registry.live_factories())
    except Exception:
        pass
    return set(factory_registry.live_factories())


def anh_xa_pk(lines: Any, factory: Any, dong_danh_muc: Any) -> Dict[str, Any]:
    if not isinstance(lines, (list, tuple)) or not lines:
        return {"pk": {}, "hoi_lai": []}
    try:
        fac = api_code(str(factory).strip() if isinstance(factory, str) else "")
    except Exception:
        fac = ""
    if fac and fac.strip().upper() not in _nha_may_biet():
        fac = ""
    canon: Dict[str, str] = {}
    ids: Dict[str, set] = {}
    for ln in lines:
        if not isinstance(ln, str) or not ln.strip():
            continue
        k = _khoa(ln)
        if k and k not in canon:
            canon[k] = ln.strip()
            ids[k] = set()
    if not canon:
        return {"pk": {}, "hoi_lai": []}
    rows = dong_danh_muc if isinstance(dong_danh_muc, (list, tuple)) else []
    for d in rows:
        if not isinstance(d, dict):
            continue
        code = d.get("line_code")
        if not isinstance(code, str) or not code.strip():
            continue
        k = _khoa(code)
        if k not in ids:
            continue
        st = d.get("line_state")
        if isinstance(st, str) and st.strip().upper() == "DELETED":
            continue
        i = _cid(d.get("line_id"))
        if i is not None:
            ids[k].add(i)
    pk: Dict[str, str] = {}
    hoi: List[Dict[str, Any]] = []
    for k, ma in canon.items():
        got = sorted(ids.get(k) or [])
        if not fac:
            hoi.append({"ma": ma, "ly_do": "khong_co_pk", "ids": []})
        elif len(got) == 1:
            pk[ma] = "%s-%d" % (fac, got[0])
        elif not got:
            hoi.append({"ma": ma, "ly_do": "khong_co_pk", "ids": []})
        else:
            hoi.append({"ma": ma, "ly_do": "nhieu_pk", "ids": got[:10]})
    return {"pk": pk, "hoi_lai": hoi}
def _ma_row(r: Any) -> Optional[str]:
    if not isinstance(r, dict):
        return None
    v = r.get("lineCode")
    if isinstance(v, str) and v.strip():
        return v.strip()
    v = r.get("line")
    if isinstance(v, str) and v.strip():
        return v.strip()
    if isinstance(v, dict):
        c = v.get("code")
        if isinstance(c, str) and c.strip():
            return c.strip()
    v = r.get("line_code")
    if isinstance(v, str) and v.strip():
        return v.strip()
    return None


def _id_row(r: Any) -> Optional[int]:
    if not isinstance(r, dict):
        return None
    for k in ("lineId", "line_pk"):
        v = r.get(k)
        i = _cid(v)
        if i is not None:
            return i
    lo = r.get("line")
    if isinstance(lo, dict):
        i = _cid(lo.get("id"))
        if i is not None:
            return i
        pkd = lo.get("pk")
        if isinstance(pkd, dict):
            i = _cid(pkd.get("id"))
            if i is not None:
                return i
    return None


def bang_tung_line(rows: Any, lines: Any, pk: Any = None) -> Dict[str, Any]:
    cls: List[str] = []
    seen = set()
    ll = lines if isinstance(lines, (list, tuple)) else []
    for ln in ll:
        if not isinstance(ln, str) or not ln.strip():
            continue
        k = _khoa(ln)
        if k and k not in seen:
            seen.add(k)
            cls.append(ln.strip())
    data = rows if isinstance(rows, (list, tuple)) else []
    pkd = pk if isinstance(pk, dict) else {}
    idc: Dict[str, Optional[int]] = {}
    dem_id: Dict[int, int] = {}
    for ln in cls:
        v = pkd.get(ln)
        iid: Optional[int] = None
        if isinstance(v, str) and "-" in v:
            tail = v.rsplit("-", 1)[-1].strip()
            if re.fullmatch(r"[0-9]+", tail or ""):
                try:
                    iid = int(tail)
                except Exception:
                    iid = None
        idc[_khoa(ln)] = iid
        if iid is not None:
            dem_id[iid] = dem_id.get(iid, 0) + 1
    trung_id = {i for i, c in dem_id.items() if c >= 2}
    id_line: Dict[int, str] = {}
    for ln in cls:
        k = _khoa(ln)
        iid = idc.get(k)
        if iid is not None and iid not in trung_id and iid not in id_line:
            id_line[iid] = k
    theo = [{"line": ln, "dong": []} for ln in cls]
    idx = {_khoa(ln): i for i, ln in enumerate(cls)}
    ngoai = 0
    khong = 0
    for r in data:
        if not isinstance(r, dict):
            khong += 1
            continue
        code = _ma_row(r)
        if code is not None:
            k = _khoa(code)
            if k in idx:
                theo[idx[k]]["dong"].append(r)
            elif k:
                ngoai += 1
            else:
                khong += 1
            continue
        iid = _id_row(r)
        if iid is not None:
            hit = id_line.get(iid)
            if hit is not None and hit in idx:
                theo[idx[hit]]["dong"].append(r)
            else:
                khong += 1
            continue
        khong += 1
    kd = [t["line"] for t in theo if not t["dong"]]
    return {"theo_line": theo, "khong_dong": kd, "ngoai": ngoai, "khong_ma": khong}


def ghi_chu_khong_dong(khong_dong: Any, locale: Any) -> str:
    if not isinstance(khong_dong, (list, tuple)) or not khong_dong:
        return ""
    mas: List[str] = []
    seen = set()
    for m in (khong_dong if isinstance(khong_dong, (list, tuple)) else []):
        if not isinstance(m, str) or not m.strip():
            continue
        try:
            t = unicodedata.normalize("NFKC", m)
        except Exception:
            t = m
        t = "".join(c for c in t if unicodedata.category(c) not in ("Cc", "Cf"))
        t = t.strip()[:40]
        if t and t not in seen:
            seen.add(t)
            mas.append(t)
    if not mas:
        return ""
    from app.ai import khung_tra_loi as ktl  # cau nguoi dung chi dung o khung_tra_loi
    if len(mas) > 8:
        s = ", ".join(mas[:8] + [ktl.cau("nl_khong_dong_them", locale, n=len(mas) - 8)])
    else:
        s = ", ".join(mas)
    return ktl.cau("nl_khong_dong", locale, ds=s)