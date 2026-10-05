# -*- coding: utf-8 -*-
"""Nap ban ghi MES con thieu tu missing.log (B53a5).

Vi sao can: phat lai eval ma thieu ban ghi -> luot SAI vi moi truong, khong phai vi Sun. Thay vi chay lai ca
eval (ton Groq) de proxy ghi bat duoc, ta doc missing.log, loc dung cac GET can, roi goi lai MOT LAN qua proxy ghi.

Cach dung (tu Backend/tests/eval):
  python nap_thieu.py [--log a/missing.log --log b/missing.log ...]        # chi liet ke, khong goi gi
  python nap_thieu.py --ghi --log ...                                     # goi qua proxy ghi (trong container tam)

Chi giu:
  - GET duoi /api/ (POST khong co body trong missing.log -> khong tai tao duoc khoa, bao rieng; chi thu duoc khi
    Sun goi lai o lan phat lai/ghi sau).
  - factoryPks la pk HIEN HANH (FAC01-6 / DJVN1-13); DJVN1-6 la cua anh cu, Sun khong con gui.
    GET khong pk chi qua neu duong thuoc KHONG_PK_DUOC (productionOrder/search, B53a6) VA co du from+to ngay.
  - url chi gom ASCII in duoc (0x21-0x7e), khong co #fragment.
  - dong co ky tu dieu khien (NUL...) bi bo.
  - duong dan qua duoc duong_an_toan / trong_api cua proxy (khong "..", ";", ky tu ma hoa).
  - chua co ban ghi khop _key trong thu muc snapshots.

--ghi: Authorization lay qua app.adapters.mes_token.bearer tu env cua container (EXTERNAL_API_TOKEN), KHONG in
token. Tran SUN_MES_GHI_TOI_DA (mac dinh 20, cung luat voi proxy). Status != 200 -> in canh bao; proxy chay voi
SUN_GHI_CHI_200=1 de khong luu phan hoi do (thieu featureCode -> 4xx khong phai du lieu).
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import unicodedata
from urllib.parse import parse_qsl

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import mes_recorder as rec  # noqa: E402

PK_HIEN_HANH = {"TMS": "FAC01-6", "DJVN": "DJVN1-13"}
PROXY_MAC_DINH = {"TMS": "http://172.17.0.1:8093", "DJVN": "http://172.17.0.1:8094"}
# GET duoc phep khong co pk (B53a6): Sun goi productionOrder theo nha may cua cong proxy, khong gui factoryPk
# (cau TG46). Nha may lay tu tien to dong log = cong proxy da nhan -> khong gan nham sang nha may kia.
# Duong khac khong pk van bo: khong biet MES tra pk nao.
KHONG_PK_DUOC = {"/api/rest/v1/productionOrder/search"}
# Tham so in ra khi liet ke: chi khoang ngay + pk. Gia tri khac (featureCode, ma nguoi dung...) khong in.
_IN_GIA_TRI = ("from", "to", "factoryPk", "factoryPks")
# Ten tham so in duoc khi liet ke (B53a6 tester v2): danh sach TRANG cac ten Sun that su gui (rut tu missing.log
# + mes_api_adapter). Doan theo dang (chu+so) khong du: token hex 40 ky tu khong co tien to eyJ/gsk_ van lot.
_TEN_BIET = frozenset((
    "factoryPk", "factoryPks", "factoryCode", "from", "to", "page", "size", "pageNumber", "pageSize",
    "featureCode", "lineCode", "modelCode", "processCode", "displayType", "finalYn", "grStatuses",
    "approvalStatuses", "month", "reflect", "searchType", "skipMap", "state", "status", "poType", "poCodes",
))
# Doan duong in duoc: ten endpoint ngan (dai nhat that su la "supplier-stock-report", 21) hoac id so.
# Doan khac (co the la token chep nham vao duong) in "***". Dung [0-9] thay \d de khong khop so Unicode.
_DOAN_IN = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,29}|[0-9]{1,12}")
_TIEN_TO_BI_MAT = ("eyj", "gsk_", "bearer")
# Request line Sun gui qua httpx luon la ASCII in duoc (khong ASCII da ma hoa %XX) -> url ngoai \x21-\x7e la
# log hong (U+FFFD tu byte UTF-8 hong, Cf vo hinh ZWJ/RLO..., chu toan khoang) -> khong gui toi MES that.
_URL_ASCII = re.compile(r"[\x21-\x7e]+")
_NGAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}([T ][0-9:.]+)?")
_PK = re.compile(r"[A-Z0-9]+-[0-9]+")
# NBSP / BOM / zero-width hay dinh khi chep log qua clipboard -> coi nhu khoang trang
_VO_HINH = " ﻿​"


def _lam_sach(ln: str) -> str:
    for c in _VO_HINH:
        ln = ln.replace(c, " ")
    return " ".join(ln.split())


def phan_tich(ln: str):
    """(factory, method, path, query) hoac None neu dong khong dung dang 'FACTORY METHOD /duong?query'."""
    ln = _lam_sach(ln)
    if not ln:
        return None
    # Bat buoc dung 3 truong: khoang trang chen GIUA url (B53a6 tester) thi tach ra >3 phan -> bo, khong gop
    # thanh "/inspec tion/search" roi gui URL hong toi MES.
    parts = ln.split()
    if len(parts) != 3 or parts[0] not in PK_HIEN_HANH:
        return None
    factory, method, url = parts
    path, _, query = url.partition("?")
    return factory, method.upper(), path, query


def _co_ban_ghi(snap_dir: str, factory: str, key: str) -> bool:
    return os.path.exists(os.path.join(snap_dir, factory, key + ".json.gz"))


def _co_khoang_ngay(params) -> bool:
    for ten in ("from", "to"):
        vals = [v for k, v in params if k == ten]
        if len(vals) != 1 or not _NGAY.fullmatch(vals[0]):
            return False
    return True


def loc(lines, snap_dir: str) -> dict:
    """Phan loai cac dong missing.log. Tra dict: can (list GET can nap, da khu trung), post, da_co, bo (ly do)."""
    out = {"can": [], "post": [], "da_co": 0, "bo": {}}
    seen = set()

    def bo(ly_do):
        out["bo"][ly_do] = out["bo"].get(ly_do, 0) + 1

    for raw in lines:
        # NUL / byte dieu khien = log hong (ghi do, chep loi) -> khong dung lam khoa, khong chiem o tran.
        # Chi mien tab / CR / LF o HAI DAU dong (chep qua clipboard, B53a5 T4.3). Khong dung isspace(): no
        # cung dung voi \x0b \x0c \x1c-\x1f \x85 -> lot vao giua url (B53a6 tester).
        # Surrogate le (Cs) lam _key no UnicodeEncodeError khi sha1 -> bo cung luc.
        if any(unicodedata.category(c) in ("Cc", "Cs") for c in raw.strip("\t\r\n")):
            bo("ky tu dieu khien")
            continue
        p = phan_tich(raw)
        if p is None:
            bo("dong rong / sai dang")
            continue
        factory, method, path, query = p
        # Kiem SAU phan_tich: NBSP/BOM/U+3000 o ranh gioi truong da thanh dau cach va bi tach ra (T2.3 van dat);
        # con lai trong method/url la ky tu nam GIUA truong.
        if not (_URL_ASCII.fullmatch(method) and _URL_ASCII.fullmatch(path + query)):
            bo("ky tu la trong url")
            continue
        # httpx bo "#frag" khi gui -> ban ghi luu khoa khac khoa tinh o day, dong se "can" mai. Sun khong gui '#'.
        if "#" in path or "#" in query:
            bo("url co #")
            continue
        if not path.startswith("/api/"):
            bo("ngoai /api/")
            continue
        duong = rec.duong_an_toan(path)
        if duong is None or not rec.trong_api(duong):
            bo("duong xau (.. ; ma hoa)")
            continue
        if method not in ("GET", "POST"):
            bo("method khac")
            continue
        params = parse_qsl(query, keep_blank_values=True)
        # productionOrder dung factoryPk (so it), cac endpoint khac factoryPks -> xet ca hai
        pks = [v for k, v in params if k in ("factoryPks", "factoryPk")]
        # POST search-v2 cua TMS khong mang pk -> van bao (rieng); co pk thi phai la pk hien hanh
        # Mien tru khong pk chi khi co DU from va to dung dang ngay (moi ten dung 1 lan): thieu mot trong hai
        # thi MES tra ca bang productionOrder cua nha may -> trai "MES chi goi nhanh/hep" (B53a6 tester v2).
        khong_pk_xau = not pks and method == "GET" and not (duong in KHONG_PK_DUOC and _co_khoang_ngay(params))
        if khong_pk_xau or any(v != PK_HIEN_HANH[factory] for v in pks):
            bo("pk khong hien hanh")
            continue
        key = rec._key(factory, duong, params, method, b"")
        if (method, key) in seen:
            continue
        seen.add((method, key))
        item = {"factory": factory, "method": method, "path": duong, "query": query, "key": key}
        if method == "POST":
            # Khoa POST gom sha1(body); body khong co trong log -> khong biet ban ghi da co hay chua
            out["post"].append(item)
            continue
        if _co_ban_ghi(snap_dir, factory, key):
            out["da_co"] += 1
            continue
        out["can"].append(item)
    return out


def _ten_in(k: str) -> str:
    # Ten tham so cung co the la token ("?from=...&eyJhbGci..." khi chep log hong) -> chi in ten Sun that su gui.
    return k if k in _TEN_BIET else "***"


def _duong_in(path: str) -> str:
    # Duong cung co the mang token (/api/rest/v1/<token>?...) -> che tung doan la, giu khung de con doc duoc.
    return "/".join(d if not d or (_DOAN_IN.fullmatch(d) and not d.lower().startswith(_TIEN_TO_BI_MAT))
                    else "***" for d in path.split("/"))


def _gia_tri_in(k: str, v: str) -> str:
    # Chi in gia tri dung dang ngay / pk; "to=Bearer_eyJ..." thi che.
    mau = _NGAY if k in ("from", "to") else _PK
    return v if mau.fullmatch(v) else "***"


def tom_tat(it: dict) -> str:
    """Mo ta dong can nap ma khong in nguyen query: duong + ten tham so + gia tri ngay/pk.
    Query co the mang featureCode / ma nguoi dung -> bao cao chep ra ngoai khong duoc lo."""
    params = parse_qsl(it["query"], keep_blank_values=True)
    ten = ",".join(_ten_in(k) for k, _ in params)
    gia_tri = " ".join("%s=%s" % (k, _gia_tri_in(k, v)) for k, v in params if k in _IN_GIA_TRI)
    return ("%s %s [%s] %s" % (it["factory"], _duong_in(it["path"]), ten, gia_tri)).rstrip()


def doc_log(paths) -> list:
    lines = []
    for p in paths:
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                lines.extend(f.read().splitlines())
        except OSError as e:
            print("canh bao: khong doc duoc %s (%s)" % (p, e.__class__.__name__))
    return lines


def _auth_header() -> str:
    # Import muon: che do liet ke / test khong can app; trong container tam app nam o thu muc lam viec.
    sys.path.insert(0, os.getcwd())
    from app.adapters import mes_token
    return mes_token.bearer(os.getenv("EXTERNAL_API_TOKEN"), os.getenv("MES_API_TOKEN"))


def ghi(items: list, proxy: dict, tran: int, auth: str, get=None) -> dict:
    """Goi tung GET qua proxy ghi (proxy goi MES that + luu). Khong in header; chi in status + duong."""
    if get is None:
        import httpx
        get = httpx.get
    headers = {"Authorization": auth, "Accept": "application/json"}
    fc = (os.getenv("EXTERNAL_API_FEATURE_CODE") or "").strip()
    if fc:
        headers.update({"Feature-Code": fc, "FeatureCode": fc, "X-Feature-Code": fc})
    kq = {"ghi": 0, "canh_bao": 0, "bo_qua_tran": 0}
    for it in items:
        if kq["ghi"] + kq["canh_bao"] >= tran:
            kq["bo_qua_tran"] += 1
            continue
        url = proxy[it["factory"]] + it["path"] + ("?" + it["query"] if it["query"] else "")
        try:
            r = get(url, headers=headers, timeout=180)
            st = r.status_code
        except Exception as e:                      # chi in ten loi: thong diep httpx khong chua header
            st = "loi %s" % e.__class__.__name__
        if st == 200:
            kq["ghi"] += 1
            print("  ghi  %s %s (200)" % (it["factory"], _duong_in(it["path"])))
        else:
            kq["canh_bao"] += 1
            print("  CANH BAO %s %s -> %s, khong luu" % (it["factory"], _duong_in(it["path"]), st))
    return kq


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", action="append", default=None, help="missing.log (lap lai duoc)")
    ap.add_argument("--snap-dir", default=rec.SNAP_DIR)
    ap.add_argument("--ghi", action="store_true", help="goi MES that qua proxy ghi (ton luot MES)")
    ap.add_argument("--proxy-tms", default=PROXY_MAC_DINH["TMS"])
    ap.add_argument("--proxy-djvn", default=PROXY_MAC_DINH["DJVN"])
    args = ap.parse_args(argv)
    logs = args.log or [os.path.join(args.snap_dir, "missing.log")]

    kq = loc(doc_log(logs), args.snap_dir)
    print("GET can nap: %d · POST (bo, khong co body): %d · da co ban ghi: %d · bo: %s"
          % (len(kq["can"]), len(kq["post"]), kq["da_co"],
             ", ".join("%s %d" % kv for kv in sorted(kq["bo"].items())) or "0"))
    for it in kq["can"]:
        print("  GET  " + tom_tat(it))
    for it in kq["post"]:
        print("  POST %s (chi thu duoc khi Sun goi lai)" % tom_tat(it))
    if not args.ghi:
        return 0

    # Hai nha may chung mot proxy -> ban ghi DJVN se nam duoi khoa / thu muc TMS (hoac nguoc lai): dung han
    if args.proxy_tms.strip().rstrip("/").lower() == args.proxy_djvn.strip().rstrip("/").lower():
        print("DUNG: --proxy-tms trung --proxy-djvn — ban ghi se gan nham nha may, khong goi gi")
        return 2

    tran = rec._doc_tran(os.getenv("SUN_MES_GHI_TOI_DA"))
    auth = _auth_header()
    if auth.strip() == "Bearer":
        print("DUNG: khong co token MES trong env (EXTERNAL_API_TOKEN) — khong goi gi")
        return 2
    r = ghi(kq["can"], {"TMS": args.proxy_tms, "DJVN": args.proxy_djvn}, tran, auth)
    print("KET QUA --ghi: ghi %d · canh bao %d · bo qua vi tran %d (tran %d)"
          % (r["ghi"], r["canh_bao"], r["bo_qua_tran"], tran))
    return 0 if not r["canh_bao"] else 1


if __name__ == "__main__":
    sys.exit(main())
