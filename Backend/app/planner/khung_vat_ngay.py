"""B70b (MUSE-C16) — doc KHUNG VAT NGAY "tu 22h hom qua den 6h sang nay".

Bo doc RIENG (app.py se noi sau). KHONG sua time_expressions.py — chi DUNG LAI:
  - ngay: phan tu loai == "moc", from == to, key != "time_window" cua
    time_expressions.hieu_thoi_gian(cau, today) + cum ngay_buoi o yaml moi.
  - moc gio: regex muc time_window_gio_le (tu thay macro @KT@/@KT1@ nhu _load).
  - gio/phut/buoi: time_expressions._gio_phut, _lop_buoi, _theo_buoi.
  - tu noi khoang giua hai moc: yaml moi time_window_vat_ngay.noi.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.yaml_chat import nap_chat

from app.dw import gio_vn
from app.planner import time_expressions as te

_CONFIG = Path(__file__).resolve().parents[1] / "config" / "time_expressions.yaml"
_CACHE: Dict[str, Any] = {"stamp": None, "noi": [], "ngay_buoi": []}
_GAN = 14

_BUOI_NGOAI = {"sang": "sang", "trua": "trua", "chieu": "chieu", "toi": "toi",
    "dem": "dem", "khuya": "khuya", "morning": "morning",
    "afternoon": "afternoon", "evening": "evening", "night": "night",
    "am": "am", "pm": "pm"}
_BUOI_HAN = {"오전": "han_sang", "오후": "han_chieu",
    "아침": "han_sang", "저녁": "han_toi",
    "밤": "han_dem", "새벽": "han_sang"}

def _bo_dau(s):
    s = unicodedata.normalize("NFD", (s or "").replace("đ", "d"))
    return "".join(c for c in s if not unicodedata.combining(c)).lower()

def _macros(doc):
    return {str(k): str(v) for k, v in (doc.get("macros") or {}).items()}

def _thay(p, macros):
    for k, v in macros.items():
        p = p.replace("@%s@" % k, v)
    return p

def _load_moi():
    try:
        st = _CONFIG.stat()
        stamp = (st.st_mtime, st.st_size)
    except OSError:
        return _CACHE
    if _CACHE["stamp"] == stamp:
        return _CACHE
    try:
        with _CONFIG.open("r", encoding="utf-8") as f:
            doc = nap_chat(f) or {}
    except OSError:
        return _CACHE
    macros = _macros(doc)
    vat = doc.get("time_window_vat_ngay") or {}
    noi = []
    for lang in ("vi", "en", "ko"):
        for p in ((vat.get("noi") or {}).get(lang) or []):
            try:
                noi.append(re.compile(_thay(str(p), macros), re.IGNORECASE))
            except re.error:
                pass
    nb = []
    for e in vat.get("ngay_buoi") or []:
        if not isinstance(e, dict):
            continue
        try:
            rx = re.compile(_thay(str(e.get("mau") or ""), macros), re.IGNORECASE)
        except re.error:
            continue
        try:
            lech = int(e.get("lech_ngay", 0))
        except (TypeError, ValueError):
            continue
        if lech not in (0, -1):
            continue
        if str(e.get("buoi") or "") not in ("a", "t"):
            continue
        nb.append((rx, lech, str(e.get("buoi"))))
    _CACHE.update(stamp=stamp, noi=noi, ngay_buoi=nb)
    return _CACHE

_MAU_GIO_CACHE = {"stamp": None, "out": []}

def _mau_gio_le():
    try:
        st = _CONFIG.stat()
        stamp = (st.st_mtime, st.st_size)
    except OSError:
        return []
    if _MAU_GIO_CACHE["stamp"] == stamp:
        return _MAU_GIO_CACHE["out"]
    try:
        with _CONFIG.open("r", encoding="utf-8") as f:
            doc = nap_chat(f) or {}
    except OSError:
        return []
    macros = _macros(doc)
    out = []
    for lang in ("vi", "en", "ko"):
        for p in ((doc.get("time_window_gio_le") or {}).get(lang) or []):
            try:
                out.append((lang, re.compile(_thay(str(p), macros), re.IGNORECASE)))
            except re.error:
                pass
    _MAU_GIO_CACHE["stamp"] = stamp
    _MAU_GIO_CACHE["out"] = out
    return out

_RE_AP = re.compile(r"^\s*(오전|오후)\s*(.*)$")
_RE_AP2 = re.compile(r"^(.*?\S)\s+(오전|오후)\s*$")
_RE_HM = re.compile(r"^\s*(\d{1,2})(?::(\d{2}))?\s*([ap]\.?m\.?)?"
    r"\s*(?:h|giờ|gio|g|시)?\s*(\d{1,2})?\s*"
    r"(?:분|phút|phut|p)?\s*$", re.IGNORECASE)

def _khop_gio_le(text):
    out = []
    for _lang, pat in _mau_gio_le():
        for m in pat.finditer(text):
            s, e = m.span()
            if e <= s:
                continue
            g = m.groupdict()
            raw = m.group(0)
            inner = raw
            ap = g.get("ap") or g.get("ap1") or g.get("ap2") or ""
            b = g.get("b1") or g.get("b2") or ""
            mm = _RE_AP.match(inner)
            if mm:
                b = mm.group(1); inner = mm.group(2)
            else:
                mm = _RE_AP2.match(inner)
                if mm:
                    inner = mm.group(1); b = mm.group(2)
            if not b:
                (w_tr0, _pp0), (_w_sa0, _pp1) = _tu_pos(text, s, e)
                if w_tr0 in _BUOI_HAN or _w_sa0 in _BUOI_HAN:
                    cand = w_tr0 if w_tr0 in _BUOI_HAN else _w_sa0
                    # khong lay ngay (hom qua/hom nay) lam buoi
                    b = cand
            mc = _RE_HM.match(inner)
            if not mc:
                continue
            hm = te._gio_phut(mc.group(1), mc.group(2) or mc.group(4), mc.group(3) or ap, b or "")
            if hm is None:
                continue
            out.append({"span": (s, e), "gio": hm[0], "phut": hm[1],
                "ap": (mc.group(3) or ap or ""), "b_trong": b, "text": raw.strip()})
    out.sort(key=lambda d: (d["span"][0], d["span"][1]))
    hop = []
    for d in out:
        if hop and d["span"][0] < hop[-1]["span"][1]:
            if d["span"][1] - d["span"][0] <= hop[-1]["span"][1] - hop[-1]["span"][0]:
                continue
            hop[-1] = d
        else:
            hop.append(d)
    return hop

_RE_WTR = re.compile(r"([\wÀ-ỹ가-힣.]+)\s*$")
_RE_WSA = re.compile(r"^\s*([\wÀ-ỹ가-힣.]+)")
_RE_BUOI = re.compile(r"([\wÀ-ỹ가-힣.]+)\s+bu[ổo]i\s*$", re.IGNORECASE)
_RE_GAP_OK = re.compile(r"^[\s​‌‍⁠﻿­" + r"a-zà-ỹđ]*$", re.IGNORECASE)
_RE_GAP_KO = re.compile(r"^[\s​‌‍⁠﻿­]*$")
_RE_GAP_KO2 = re.compile(r"^[\s​‌‍⁠﻿­a-zà-ỹđ가-힣]*$", re.IGNORECASE)

def _mot_tu(w):
    w = (w or "").strip().lower().rstrip(".")
    if not w:
        return ""
    if w in _BUOI_HAN:
        return _BUOI_HAN[w]
    b = _bo_dau(w).replace(".", "")
    return _BUOI_NGOAI.get(b, _BUOI_NGOAI.get(w, ""))

def _tu_pos(text, s, e):
    truoc = text[max(0, s - 16):s]
    sau = text[e:e + 16]
    m = _RE_WTR.search(truoc)
    w_tr, p_tr = (m.group(1) if m else ""), (max(0, s - 16) + m.start(1) if m else s)
    m0 = _RE_BUOI.search(truoc)
    if m0:
        w_tr, p_tr = m0.group(1), max(0, s - 16) + m0.start(1)
    m2 = _RE_WSA.match(sau)
    if m2:
        w_sa = m2.group(1)
        p_sa = e + (m2.end() - len(w_sa))
    else:
        w_sa, p_sa = "", e
    return (w_tr, p_tr), (w_sa, p_sa)


_NOI_TRUOC = frozenset(["den", "toi", "to", "until", "till", "tu", "from"])


def _buoi_ke(text, s, e, h_truoc_end=None):
    (w_tr, p_tr), (w_sa, p_sa) = _tu_pos(text, s, e)
    if _bo_dau(w_tr).strip() in _NOI_TRUOC:
        w_tr = ""
    return _mot_tu(w_tr), _mot_tu(w_sa)

_TOK_OK = frozenset(["", "ngay", "luc", "at", "on", "buoi", "sang", "trua", "chieu", "toi", "dem", "khuya", "morning", "afternoon", "evening", "night", "am", "pm"])


def _gap_ngay_ok(gap):
    if not _RE_GAP_OK.match(gap):
        return False
    return all(_bo_dau(t).strip() in _TOK_OK for t in gap.split())

def _gap_truoc_ok(gap):
    if _RE_GAP_KO.match(gap):
        return True
    w = gap.strip()
    return w in _BUOI_HAN


def _gap_ko_ok(gap):
    if not _RE_GAP_KO2.match(gap):
        return False
    toks = []
    for t in gap.split():
        t = t.strip()
        if t in _BUOI_HAN:
            toks.append(t)
            continue
        if t and t[0] in _BUOI_HAN:
            toks.append(t[0])
            t = t[1:]
            if not t:
                continue
        if "부터" in t or "에서" in t:
            toks.append("buteo")
            continue
        bb = _bo_dau(t).strip()
        if not bb:
            continue
        if bb[0].isdigit():
            toks.append("buteo")
            continue
        toks.append(bb)
    ok = _TOK_OK | frozenset(["buteo", "eseo", "e", "ngay", "luc", "at", "on"]) | frozenset(_BUOI_HAN.keys())
    return all(t in ok for t in toks)

def _ap_dung(gio, phut, base, ap="", b_trong=""):
    if base in ("", "sang", "morning", "han_sang", "am"):
        if not base:
            return (gio, phut)
        if ap or b_trong:
            return (gio, phut)
        if base == "am":
            return None if not 1 <= gio <= 12 else te._theo_buoi((gio, phut), "a")
        return te._theo_buoi((gio, phut), "a")
    if base in ("chieu", "afternoon", "han_chieu", "pm"):
        if ap or b_trong:
            co = (ap or "").lower().replace(".", "")[:1] or {"오후": "p", "오전": "a"}.get(b_trong or "", "")
            if co == "a":
                return None
            return (gio + 12 if 1 <= gio <= 11 else gio, phut)
        if base == "pm":
            return None if not 1 <= gio <= 12 else te._theo_buoi((gio, phut), "p")
        return te._theo_buoi((gio, phut), "p")
    if base in ("toi", "evening", "han_toi"):
        if ap or b_trong:
            co = (ap or "").lower().replace(".", "")[:1] or {"오후": "p", "오전": "a"}.get(b_trong or "", "")
            if co == "a":
                return None
            return (gio + 12 if 1 <= gio <= 11 else gio, phut)
        return te._theo_buoi((gio, phut), "t")
    if base == "trua":
        if ap or b_trong:
            return (gio, phut)
        return te._theo_buoi((gio, phut), "tr")
    return "?"

def _hoi(span, ly_do):
    return {"loai": "hoi_lai", "ly_do": ly_do, "span": (span[0], span[1])}

def doc_khung_vat_ngay(cau, today=None, bay_gio=None):
    if not isinstance(cau, str):
        return None
    if not cau.strip():
        return None
    if len(cau) > 1000:
        return None
    today = today or gio_vn.hom_nay()
    if bay_gio is None:
        bay_gio = datetime.combine(today, datetime.min.time()).replace(tzinfo=gio_vn.VN)
    elif bay_gio.tzinfo is None:
        bay_gio = bay_gio.replace(tzinfo=gio_vn.VN)
    else:
        bay_gio = bay_gio.astimezone(gio_vn.VN)
    text = cau.strip()
    base = len(cau) - len(cau.lstrip())
    try:
        elems = te.hieu_thoi_gian(cau, today)
    except Exception:
        return None
    ngay = [x for x in elems if x.get("loai") == "moc" and x.get("from") == x.get("to")
        and x.get("key") != "time_window"]
    moc_gio = _khop_gio_le(text)
    vung = []
    for x in elems:
        if x.get("key") == "time_window" and x.get("loai") == "moc":
            vung.append((x["span"][0] - base, x["span"][1] - base))
    ngoai = [d for d in moc_gio if not any(a <= d["span"][0] and d["span"][1] <= b for a, b in vung)]
    tat = list(ngoai)
    for x in elems:
        if x.get("key") == "time_window" and x.get("loai") == "moc":
            a, b = x["span"][0] - base, x["span"][1] - base
            g = re.match(r"\s*(\d{1,2})(?::(\d{2}))?", text[a:b])
            if g:
                hm = te._gio_phut(g.group(1), g.group(2), "", "")
                if hm is not None:
                    tat.append({"span": (a, b), "gio": hm[0], "phut": hm[1],
                        "ap": "", "b_trong": "", "text": text[a:b]})
    nb_ngay = []
    for rx, lech, buoi in _load_moi()["ngay_buoi"]:
        for m in rx.finditer(text):
            a, b = m.span()
            if b > a:
                d = (today + timedelta(days=lech)).isoformat()
                nb_ngay.append({"span": (a + base, b + base), "text": m.group(0),
                    "from": d, "to": d, "key": "ngay_buoi", "loai": "moc", "buoi": buoi})
    if len(tat) > 2:
        s = min(d["span"][0] for d in tat) + base
        e = max(d["span"][1] for d in tat) + base
        return _hoi((s, e), "nhieu_khung")
    if len(ngoai) < 2:
        return None
    ngoai.sort(key=lambda d: (d["span"][0], d["span"][1]))
    h1, h2 = ngoai[0], ngoai[1]
    giua = text[h1["span"][1]:h2["span"][0]]
    if not any(p.search(giua) for p in _load_moi()["noi"]):
        return None
    span = (h1["span"][0] + base, h2["span"][1] + base)
    gan1 = gan2 = None
    nb1 = nb2 = None
    for x in ngay:
        a, b = x["span"][0] - base, x["span"][1] - base
        if a >= h1["span"][1] and a - h1["span"][1] <= _GAN and b <= h2["span"][0] + 1:
            if gan1 is None and _gap_ngay_ok(text[h1["span"][1]:a]):
                gan1 = x
        if a >= h2["span"][1] and a - h2["span"][1] <= _GAN:
            if gan2 is None and _gap_ngay_ok(text[h2["span"][1]:a]):
                gan2 = x
        if b <= h1["span"][0] and h1["span"][0] - b <= _GAN:
            if gan1 is None and _gap_truoc_ok(text[b:h1["span"][0]]):
                gan1 = x
        if b <= h2["span"][0] and h2["span"][0] - b <= _GAN and a >= h1["span"][1] - 1:
            if gan2 is None and gan1 is not x and _gap_ko_ok(text[b:h2["span"][0]]):
                gan2 = x
    for nb in nb_ngay:
        a, b = nb["span"][0] - base, nb["span"][1] - base
        if a >= h1["span"][1] and a - h1["span"][1] <= _GAN and b <= h2["span"][0] + 2:
            if nb1 is None:
                nb1 = (nb, a, b)
        if a >= h2["span"][1] and a - h2["span"][1] <= _GAN:
            if nb2 is None:
                nb2 = (nb, a, b)
        if b <= h1["span"][0] and h1["span"][0] - b <= _GAN and nb1 is None:
            nb1 = (nb, a, b)
        if b <= h2["span"][0] and h2["span"][0] - b <= _GAN and a >= h1["span"][1] - 1 and nb2 is None:
            nb2 = (nb, a, b)
    if nb1 is not None:
        nb, a, b = nb1
        if gan1 is not None and not (gan1["span"][1] - base <= a or gan1["span"][0] - base >= b):
            gan1 = None
        span = (min(span[0], a + base), span[1])
    if nb2 is not None:
        nb, a, b = nb2
        if gan2 is not None and not (gan2["span"][1] - base <= a or gan2["span"][0] - base >= b):
            gan2 = None
        span = (span[0], max(span[1], b + base))
    for g in (gan1, gan2):
        if g is not None:
            span = (min(span[0], g["span"][0]), max(span[1], g["span"][1]))
    if gan1 is not None and gan2 is not None and gan1 is gan2:
        return _hoi(span, "nhieu_khung")
    (w1_tr0, p1_tr0), (w1_sa0, p1_sa0) = _tu_pos(text, h1["span"][0], h1["span"][1])
    (w2_tr0, p2_tr0), (w2_sa0, p2_sa0) = _tu_pos(text, h2["span"][0], h2["span"][1])
    for (_w, _pp), (_hs, _he) in (((w1_tr0, p1_tr0), h1["span"]), ((w1_sa0, p1_sa0), h1["span"]), ((w2_tr0, p2_tr0), h2["span"]), ((w2_sa0, p2_sa0), h2["span"])):
        if _mot_tu(_w) in ("dem", "khuya", "night", "han_dem") and (_pp + len(_w) == _hs or _pp == _he or _pp == _he + 1):
            return _hoi(span, "buoi_mau_thuan")
    d1 = gan1["from"] if gan1 is not None else None
    d2 = gan2["from"] if gan2 is not None else None
    bb1 = bb2 = None
    if d1 is None and nb1 is not None:
        d1 = nb1[0]["from"]; bb1 = nb1[0]["buoi"]
    if d2 is None and nb2 is not None:
        d2 = nb2[0]["from"]; bb2 = nb2[0]["buoi"]
    if d1 is None or d2 is None:
        return _hoi(span, "thieu_ngay")
    (w1_tr, p1_tr), (w1_sa, p1_sa) = _tu_pos(text, h1["span"][0], h1["span"][1])
    (w2_tr, p2_tr), (w2_sa, p2_sa) = _tu_pos(text, h2["span"][0], h2["span"][1])
    giua_low = text[h1["span"][1]:h2["span"][0]].lower()
    w1_tr_c = "" if _bo_dau(w1_tr).strip() in _NOI_TRUOC else w1_tr
    w2_tr_c = "" if _bo_dau(w2_tr).strip() in _NOI_TRUOC else w2_tr
    t1, s1 = _mot_tu(w1_tr_c), _mot_tu(w1_sa)
    t2, s2 = _mot_tu(w2_tr_c), _mot_tu(w2_sa)
    buoi1 = t1 or s1
    buoi2 = t2 or s2
    if bb1 == "a" and buoi1 in ("", "sang", "morning", "han_sang", "am"):
        buoi1 = "sang"
    if bb1 == "t" and buoi1 in ("", "toi", "evening", "han_toi"):
        buoi1 = "toi"
    if bb2 == "a" and buoi2 in ("", "sang", "morning", "han_sang", "am"):
        buoi2 = "sang"
    if bb2 == "t" and buoi2 in ("", "toi", "evening", "han_toi"):
        buoi2 = "toi"
    for buoi in (buoi1, buoi2):
        if buoi in ("dem", "khuya", "night", "han_dem"):
            return _hoi(span, "buoi_mau_thuan")
    r1 = _ap_dung(h1["gio"], h1["phut"], buoi1, h1["ap"], h1["b_trong"])
    r2 = _ap_dung(h2["gio"], h2["phut"], buoi2, h2["ap"], h2["b_trong"])
    if r1 == "?" or r2 == "?":
        return _hoi(span, "buoi_mau_thuan")
    if r1 is None or r2 is None:
        return _hoi(span, "buoi_mau_thuan")
    try:
        y1, m1, dd1 = (int(v) for v in str(d1).split("-"))
        y2, m2, dd2 = (int(v) for v in str(d2).split("-"))
        ngay1 = date(y1, m1, dd1)
        ngay2 = date(y2, m2, dd2)
    except (TypeError, ValueError):
        return _hoi(span, "thieu_ngay")
    try:
        tu = datetime(ngay1.year, ngay1.month, ngay1.day, r1[0], r1[1], tzinfo=gio_vn.VN)
        den = datetime(ngay2.year, ngay2.month, ngay2.day, r2[0], r2[1], tzinfo=gio_vn.VN)
    except ValueError:
        return _hoi(span, "khoang_khong_hop_le")
    if ngay1 == ngay2:
        return None
    if ngay2 != ngay1 + timedelta(days=1):
        return _hoi(span, "khoang_khong_hop_le")
    if not den > tu:
        return _hoi(span, "khoang_khong_hop_le")
    if (den - tu) > timedelta(days=1):
        return _hoi(span, "khoang_khong_hop_le")
    if tu > bay_gio:
        return _hoi(span, "gio_chua_toi")
    return {"loai": "moc", "tu": tu, "den": den,
        "from": ngay1.isoformat(), "to": ngay2.isoformat(),
        "gio_tu": "%02d:%02d" % (r1[0], r1[1]),
        "gio_den": "%02d:%02d" % (r2[0], r2[1]),
        "span": (span[0], span[1]), "text": cau[span[0]:span[1]],
        "den_chua_toi": bool(den > bay_gio)}

