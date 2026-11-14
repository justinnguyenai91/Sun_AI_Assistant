"""B67: danh muc NOI BO man hinh MES -> API -> TEN tham so (+ dang gia tri, so luot, so nguoi).

  python -m app.dw.danh_muc_man_hinh --xuat ../docs/danh-muc-man-hinh-api.csv --menu <menu.csv>
  python -m app.dw.danh_muc_man_hinh --xuat <csv> --menu <menu.csv> --raw FAC01=raw_tms_YYYYMMDD,DJVN1=raw_djvn_YYYYMMDD
  python -m app.dw.danh_muc_man_hinh --kiem ../docs/danh-muc-man-hinh-api.csv

Nguon: t_user_action_log cua ban sao raw (i_page_id, i_method, i_url, i_param, i_user_id), MOT cau SQL moi DB trong
BEGIN READ ONLY ... ROLLBACK, 365 ngay tinh tu ngay ban sao (ten DB). Chu SP duyet 15/10; gioi han cua dieu phoi:
chi giu TEN tham so + DANG gia tri, khong giu gia tri (i_param co du lieu nhap, i_url co token), khong giu nguoi dung,
MAC, may, IP; file nay khong dua vao cau tra loi cua chatbot.
  * Gia tri khong roi DB: SQL tra (trang, method, api, khoa, dang, n, so_nguoi) da GROUP BY; nguoi dung chi qua
    count(DISTINCT ...).
  * Doan duong dan / ten khoa chi duoc GIU khi la "ten chung" (tester B67 L1: "/user/nguyenvana", {"nguyenvana": 1}
    trong dang ten API van la gia tri): nam trong tu dien (TU_DIEN_DOAN / TU_DIEN_KHOA, rut tu templates.yaml, adapters,
    docs/api-mes-da-cung-cap.md) HOAC duoc >= SEGMENT_MIN_DISTINCT_USERS nguoi dung KHAC NHAU dung tren cac dong co
    trang (KHOAN-71B, GS E235: doan dem NGUOI KHAC NHAU, khong dem man hinh / luot; khoa: xuat hien o >= NGUONG_TRANG
    ma man hinh khac nhau hoac >= NGUONG_NGUOI nguoi). Doan duoi nguong bi bo thanh {x} (khong gop vao doan khac) va
    duoc dem so doan bi bo. Doan dai > DOAN_MAX, khoa dai > KHOA_DAI ngoai tu dien -> bo. Con lai: doan -> {x}, khoa -> bo.
    Ngoai tu dien con siet dang (tester vong 2): doan khong co chu so (SEG_NGOAI — loai serial "tms-029-0001"), khoa
    khong co dau cham (KEY_NGOAI). Dong co doan / khoa giu nho nguong -> cot ngoai_tu_dien = Y: dieu phoi ra tay o L2
    truoc khi commit CSV.
  * gop() la lop chan thu hai (dem lai so nguoi cua tung doan tren chinh ket qua SQL); kiem_file() la lop thu ba
    tren file da ghi (--kiem chay ca tren file sua tay, cung luat dem nguoi). Lop 2/3 chi thay so nguoi TOI DA tung
    dong (can duoi cua so nguoi rieng biet cua doan) nen co the bo bot doan SQL da giu (an toan, mat it thong tin).
  * so_nguoi (dong va trong tham_so ten=dang:luot:nguoi) la CAN DUOI: hai nhom SQL gop lai sau chuan hoa lay max,
    khong cong duoc so nguoi rieng biet. Ghi chu nay chep vao tai lieu L2 (kho-du-lieu-MES.md).
  * Dong khong co i_page_id: nhom "(khong_trang)" theo method + api (chi dem, cung luat doan / khoa; khong tinh vao
    nguong nguoi cua doan — nhu nguong so trang truoc day).
  * Luot cua chinh tai khoan Sun KHONG loai (dieu phoi 17/10): cot so_nguoi cho thay API chi mot nguoi goi.
  * Cot hang (KHOAN-71B, GS E236): gia tri CHI duoc ghi khi la hang so cua dong — >= CONSTANT_SHARE_MIN luot
    cua dong gui cung MOT gia tri VA gia tri qua constant_value() (allow-list: true/false; so nguyen khong dau
    <= CONSTANT_NUMBER_DIGITS_MAX chu so; tu dang ten do >= SEGMENT_MIN_DISTINCT_USERS nguoi khac nhau gui).
    SQL chi tra ung vien da qua dang loc (cot const_value: khoa, dang, so luot cua gia tri, so nguoi cua gia tri);
    gop_tho la ban Python cua cung luat; gop() kiem lai ti le + bo loc truoc khi ghi; --kiem kiem lai tung gia tri.
tach() / gop_tho() la ban Python cua CUNG luat SQL (dung chung hang so) — de test khong can Postgres.
"""
import argparse
import csv
import io
import json
import logging
import os
import re
import subprocess
import sys

from app.dw.ten_goi import boc_o, mo_o
from app.planner.factory_registry import live_display_map, live_factories  # MUSE-BAI57: nguon duy nhat

log = logging.getLogger("danh_muc_man_hinh")

# MUSE-BAI57: doc tu factory_registry; noi dung ham dung live_factories() luc chay.
FACTORIES = live_factories()
NGAY = 365
TIMEOUT = 1200
# i_param dai toi 29 MB (phieu, danh sach nhan): khong phan tich, chi danh dau khoa gia (param_qua_dai)
PARAM_MAX = 4000
URL_MAX = 2000
# nguong cho ten NGOAI tu dien (tester vong 2: 3 qua thap — ten nguoi dung chung vai man hinh van lot)
NGUONG_TRANG = 10
NGUONG_NGUOI = 10
# KHOAN-71B (GS E235): an out-of-dictionary path segment is kept only when at least this many DISTINCT
# users name it (hits and screens do not count). Single source for the Python rule, the SQL text and
# the file check.
SEGMENT_MIN_DISTINCT_USERS = 10
# KHOAN-71B hang column (GS E236): a parameter value is recorded only when at least this share of a
# row's hits send the SAME value, and the value passes constant_value().
CONSTANT_SHARE_MIN = 0.95
CONSTANT_NUMBER_DIGITS_MAX = 3
DOAN_MAX = 30
KHOA_DAI = 20

# Doan duong dan dang ten: chu thuong dau, ghep '-' (search-v2, equipment-raw-data) hoac phien ban v1..v99. Chi ASCII.
SEG = r"[a-z][a-zA-Z]*(-[a-zA-Z0-9]+)*|v[0-9]{1,2}"
# Ten khoa tham so: dang dinh danh, phai co chu thuong (TMS-029-0001, 12345, ABCDEF la gia tri)
KEY = r"[A-Za-z_][A-Za-z0-9_.]{0,40}"
# Dang chat hon cho ten NGOAI tu dien: doan khong chu so, khoa khong dau cham ("nguyen.van")
SEG_NGOAI = r"[a-z][a-zA-Z]*(-[a-zA-Z]+)*"
KEY_NGOAI = r"[A-Za-z_][A-Za-z0-9_]*"
KHOA_GIA = ("(param_qua_dai)", "(param_hong)")
DANG = ("rong", "ngay", "ngay_gio", "so", "co_khong", "danh_sach", "doi_tuong", "ma", "chuoi")
PAGE = r"[A-Za-z0-9_-]{1,40}"
PAGE_LA = "(ma_trang_la)"
# Dang ma man hinh MES (dieu phoi L2 17/10): chu hoa/so, co >= 1 chu va >= 5 chu so, khong gach, dai 6-14. Ban chay
# that 16/10 cho thay i_page_id con chua so chung tu ("2026-00136213"), cong ("8080"), ten tai khoan / trang dang
# nhap ("sun", "login") — gia tri lot vao cot ma man hinh. Moi ma trong menu-mes-TMS-20261014.csv deu khop.
MA_TRANG = r"(?=[A-Z0-9]{6,14}\Z)(?=[0-9]*[A-Z])(?=(?:[A-Z]*[0-9]){5})[A-Z0-9]+"
# Dau hieu gia tri trong ten_menu_en (tester B67 L2: email / serial cai vao dong trong_menu=Y qua --kiem khong menu):
# @, %, ma co gach + so (serial "TMS-029-0001"), ngay, >= 5 chu so lien tiep, token JWT, URL, IP. Menu 14/10 khong co nhan nao dinh.
_NHAN_GIA_TRI = r"@|%|\b[A-Za-z0-9]+-[0-9]+(-[A-Za-z0-9]+)*\b|[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}|[0-9]{5}|eyJ|://|www\.|\b[0-9]{1,3}(\.[0-9]{1,3}){3}\b"
KHONG_TRANG = "(khong_trang)"
METHOD = r"[A-Z]{3,7}"
METHOD_LA = "(khac)"
KHOA_MIN_LUOT = 2

# Tu dien doan duong dan: endpoint MES Sun dang goi (app/config/templates.yaml, app/adapters, app/dw/check_api.py) va
# docs/api-mes-da-cung-cap.md (test kiem moi doan cua cac nguon do co mat o day). Them ten khi nguon them endpoint.
TU_DIEN_DOAN = frozenset("""
api rest v1 v2 search search-v2 detail details bom flatting-bom demand equipment-id equipment-raw-data gi gr shipping
production purchase inbound-delivery inspection line-stock-report loss-time machine pm-result process-defect
processDefect productionOrder production-result stock-closing-report stock-movement search-adjustment
supplier-stock-report work-calendar detail-stock file-storage factory-configuration static download period-closing get-final-closing-month
files mes report
""".split())
# Tu dien ten tham so: query_params / fixed_params cua templates.yaml (ca ten Sun lan ten MES), tham so adapters goi,
# tham so request trong docs/api-mes-da-cung-cap.md (PP04070202: equipCode / parameter / serialNo / modelCode / from / to).
TU_DIEN_KHOA = frozenset("""
from to page size pageNumber pageSize state view displayType finalYn reflect searchType searchBy month week
oldDemandVersion pageName filePath bomStatus factoryCode factoryPk factoryPks plantPks groupPks teamPks linePks
partPks processPks lineCode lineName modelCode modelId modelID modelName poNo poCode poCodes poType prodStatus
processType processTypeCode serialNo serialLabelNo equipCode parameter materialCode materialType partnerCode
supplierCode giNo grNo lotNo pmNo pmType inboundNo inboundDocNo planId planDate actualDate defectDate lossDate
productionDate workDate etaDate etaDateFrom etaDateTo expiryDateFrom expiryDateTo topCode parentCode childCode
giStatus giStatuses grStatus inboundStatus approvalStatus goodReceiptPlanType statusCode featureCode prodOrderNo
""".split())

# Dang gia tri (thu tu = thu tu CASE trong SQL). Query string chua giai ma nen nhan ca %20 / %3A / %2C.
_D_NGAY = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_D_NGAY_GIO = r"[0-9]{4}-[0-9]{2}-[0-9]{2}(T|\+|%20| )[0-9]{2}(:|%3A|%3a)[0-9]{2}"  # khop dau chuoi
_D_SO = r"-?[0-9]+(\.[0-9]+)?"
_D_DS = r",|%2C|%2c"  # co o bat ky dau
_D_MA = r"[A-Z0-9][A-Z0-9_.-]{0,59}"
_AUTH = r"([A-Za-z][A-Za-z0-9+.-]*:)?//[^/]*"  # scheme://host va //host (scheme-relative)

COLUMNS = ["nha_may", "ma_man_hinh", "ten_menu_en", "trong_menu", "method", "api", "tham_so", "so_luot", "so_nguoi",
           "ngoai_tu_dien", "hang"]
# Dau hieu gia tri / bi mat — chi quet cot api / tham_so (nhan menu "Yield %" la hop le)
_DAU_GIA_TRI = ("@", "://", "%", "eyJ", "Bearer", " ")


# ------------------------------------------------------------------------------------------------- luat chung
def doan_ten(s: str) -> bool:
    """Doan co DANG ten (chua xet tu dien / so trang)."""
    return len(s) <= DOAN_MAX and bool(re.fullmatch("(?:%s)" % SEG, s))


def doan_giu(s: str, so_nguoi: int = 0) -> bool:
    """Giu doan khi trong tu dien, hoac duoc >= SEGMENT_MIN_DISTINCT_USERS nguoi dung khac nhau dung."""
    return doan_ten(s) and (s in TU_DIEN_DOAN or (so_nguoi >= SEGMENT_MIN_DISTINCT_USERS and bool(re.fullmatch(SEG_NGOAI, s))))


def khoa_dang_ten(k) -> bool:
    """Khoa co DANG ten (chua xet tu dien / so trang / so nguoi). Khoa dai ngoai tu dien thuong la base64 / token."""
    k = str(k or "")
    if k in KHOA_GIA:
        return True
    return (bool(re.fullmatch(KEY, k)) and bool(re.search("[a-z]", k))
            and (len(k) <= KHOA_DAI or k in TU_DIEN_KHOA))


def khoa_giu(k, so_trang: int = 0, so_nguoi: int = 0) -> bool:
    return khoa_dang_ten(k) and (k in KHOA_GIA or k in TU_DIEN_KHOA or (
        (so_trang >= NGUONG_TRANG or so_nguoi >= NGUONG_NGUOI) and bool(re.fullmatch(KEY_NGOAI, k))))


def constant_value(value, distinct_users: int = 0):
    """Allow-list for the hang column (GS E236): the ONLY values that may leave the warehouse.
    Returns the canonical value to record, or None. Accepted: 'true'/'false'; an unsigned integer
    of at most CONSTANT_NUMBER_DIGITS_MAX digits; or a name-shaped word (letters, hyphens between
    letters, no digits - SEG_NGOAI, the segment name shape) sent by at least
    SEGMENT_MIN_DISTINCT_USERS distinct users. Everything else (names of people, emails, codes,
    serials, signed / decimal numbers) returns None."""
    if value is None:
        return None
    v = str(value)
    if v.lower() in ("true", "false"):
        return v.lower()
    if re.fullmatch(r"[0-9]{1,%d}" % CONSTANT_NUMBER_DIGITS_MAX, v):
        return v
    if distinct_users >= SEGMENT_MIN_DISTINCT_USERS and re.fullmatch(SEG_NGOAI, v):
        return v
    return None


def ngoai_tu_dien(api: str, khoas) -> bool:
    """Dong co doan / khoa giu nho nguong (khong trong tu dien) -> can nguoi ra tay."""
    return (any(s not in ("", "{x}") and s not in TU_DIEN_DOAN for s in (api or "").split("/"))
            or any(k not in TU_DIEN_KHOA and k not in KHOA_GIA for k in khoas))


def duong_tho(url) -> str:
    """i_url -> duong dan bo host / query / fragment (CHUA thay doan). Cung luat voi _sql_duong()."""
    u = str(url or "")[:URL_MAX].split("?", 1)[0].split("#", 1)[0]
    return re.sub(r"\A" + _AUTH, "", u)


def chuan_api(url, giu=frozenset()) -> str:
    """Doan ngoai tu dien / ngoai `giu` (doan da dem du so trang) -> {x}."""
    return "/".join(s if s in ("", "{x}") or (doan_ten(s) and (s in TU_DIEN_DOAN or (
                        s in giu and re.fullmatch(SEG_NGOAI, s)))) else "{x}"
                    for s in duong_tho(url).split("/"))


def dang_chuoi(v) -> str:
    """Dang cua mot gia tri chuoi (query string chua giai ma / chuoi JSON). Cung thu tu voi _sql_dang()."""
    if v is None or v == "":
        return "rong"
    if re.fullmatch(_D_NGAY, v):
        return "ngay"
    if re.match(_D_NGAY_GIO, v):
        return "ngay_gio"
    if re.fullmatch(_D_SO, v):
        return "so"
    if v.lower() in ("true", "false"):
        return "co_khong"
    if re.search(_D_DS, v):
        return "danh_sach"
    if re.fullmatch(_D_MA, v):
        return "ma"
    return "chuoi"


def _dang_json(v) -> str:
    if v is None:
        return "rong"
    if isinstance(v, bool):
        return "co_khong"
    if isinstance(v, (int, float)):
        return "so"
    if isinstance(v, list):
        return "danh_sach"
    if isinstance(v, dict):
        return "doi_tuong"
    return dang_chuoi(str(v))


_QS = r"(?:^|&)([^=&]*)=([^&]*)"


def _qs(s: str) -> list:
    # base64 co '=' dem ("dGVzdA==") tach thanh khoa + gia tri "=" / "": gia tri bat dau '=' -> bo; gia tri rong chi
    # nhan khi khoa trong tu dien (from= rong la that, "dGVzdA=" thi khong)
    out = []
    for m in re.finditer(_QS, s):
        k, v = m.group(1), m.group(2)
        if v.startswith("=") or (v == "" and k not in TU_DIEN_KHOA) or not khoa_dang_ten(k) or k in KHOA_GIA:
            continue
        out.append((k, dang_chuoi(v)))
    return out


def _json_chat(s: str):
    # jsonb cua Postgres tu choi NaN / Infinity, Python thi nhan -> coi la hong cho giong SQL
    def cam(x):
        raise ValueError(x)
    return json.loads(s, parse_constant=cam)


def _cap(url, param) -> list:
    """Mot request -> [(khoa, dang)] da qua luat DANG ten (chua xet tu dien / so trang). Ban Python cua nhanh kv SQL."""
    out = []
    u = str(url or "")[:URL_MAX]
    if "?" in u:
        out += _qs(u.split("?", 1)[1].split("#", 1)[0])
    p = None if param is None else str(param)
    if p is not None and len(p) > PARAM_MAX:
        out.append(("(param_qua_dai)", "chuoi"))
    elif p:
        if re.match(r"\s*[\[{]", p):
            try:
                d = _json_chat(p)
            except ValueError:
                out.append(("(param_hong)", "chuoi"))
            except RecursionError:
                # long qua sau voi Python; Postgres doc duoc nhung JSON long sau chi co khoa cap 1 la ten -> bo qua
                pass
            else:
                if isinstance(d, dict):
                    out += [(k, _dang_json(v)) for k, v in d.items() if khoa_dang_ten(k) and k not in KHOA_GIA]
        else:
            out += _qs(p)
    return out


def _qs_values(s: str) -> list:
    # nhu _qs nhung GIU gia tri tho (chi de xet hang so; gia tri chi roi kho khi qua constant_value())
    out = []
    for m in re.finditer(_QS, s):
        k, v = m.group(1), m.group(2)
        if v.startswith("=") or v == "" or not khoa_dang_ten(k) or k in KHOA_GIA:
            continue
        out.append((k, v))
    return out


def _json_value_text(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, str):
        return v
    return None


def _cap_values(url, param) -> list:
    """Mot request -> [(khoa, gia tri tho)] cho gia tri vo huong; cung luat khoa voi _cap()."""
    out = []
    u = str(url or "")[:URL_MAX]
    if "?" in u:
        out += _qs_values(u.split("?", 1)[1].split("#", 1)[0])
    p = None if param is None else str(param)
    if p is not None and len(p) > PARAM_MAX:
        return out
    if p:
        if re.match(r"\s*[\[{]", p):
            try:
                d = _json_chat(p)
            except (ValueError, RecursionError):
                return out
            if isinstance(d, dict):
                for k, v in d.items():
                    t = _json_value_text(v)
                    if t is not None and khoa_dang_ten(k) and k not in KHOA_GIA:
                        out.append((k, t))
        else:
            out += _qs_values(p)
    return out


def tach(url, param) -> tuple:
    """Mot request rieng le -> (api, [(khoa, dang)]): chi tu dien (mot request khong co so trang de dem)."""
    return chuan_api(url), [(k, d) for k, d in _cap(url, param) if khoa_giu(k)]


def gop_tho(rows: list) -> list:
    """[(page, method, url, param, user)] -> dong cung dang SQL tra (tong + dem theo khoa). Ban Python cua SQL."""
    rows = [(str(p) if p else None, str(m or "").upper(), duong_tho(u), u, prm, us) for p, m, u, prm, us in rows]
    seen_segments, segment_users, trang_khoa, nguoi_khoa = set(), {}, {}, {}
    caps = []
    for page, _m, duong, u, prm, us in rows:
        for s in set(duong.split("/")):
            if doan_ten(s) and page:
                seen_segments.add(s)
                if us is not None:
                    segment_users.setdefault(s, set()).add(us)
        c = _cap(u, prm)
        caps.append(c)
        for k, _d in c:
            if page:
                trang_khoa.setdefault(k, set()).add(page)
            nguoi_khoa.setdefault(k, set()).add(us)
    giu = {s for s in seen_segments if doan_giu(s, len(segment_users.get(s, ())))}
    dropped_segments = {s for s in seen_segments if s not in giu and s not in TU_DIEN_DOAN}
    if dropped_segments:
        log.warning("gop_tho: bo %d doan duoi nguong %d nguoi dung khac nhau", len(dropped_segments),
                    SEGMENT_MIN_DISTINCT_USERS)
    kgiu = {k for k in nguoi_khoa if khoa_giu(k, len(trang_khoa.get(k, ())), len(nguoi_khoa[k]))}
    caps_values = [_cap_values(u, prm) for _pg, _m, _d, u, prm, _us in rows]
    value_hits, value_users = {}, {}
    for idx, ((page, method, duong, _u, _p, us), c) in enumerate(zip(rows, caps_values)):
        g = (page or KHONG_TRANG, method, chuan_api(duong, giu))
        for k, v in c:
            if k not in kgiu:
                continue
            hkey = (g, k, v)
            value_hits[hkey] = value_hits.get(hkey, 0) + 1
            if us is not None:
                value_users.setdefault(hkey, set()).add(us)
    tot, keys = {}, {}
    for (page, method, duong, _u, _p, us), c in zip(rows, caps):
        g = (page or KHONG_TRANG, method, chuan_api(duong, giu))
        t = tot.setdefault(g, [0, set()])
        t[0] += 1
        t[1].add(us)
        for k, d in c:
            if k in kgiu:
                e = keys.setdefault(g + (k, d), [0, set()])
                e[0] += 1
                e[1].add(us)
    out = [{"page": g[0], "method": g[1], "api": g[2], "khoa": None, "dang": None, "n": n, "so_nguoi": len(u)}
           for g, (n, u) in tot.items()]
    out += [{"page": g[0], "method": g[1], "api": g[2], "khoa": g[3], "dang": g[4], "n": n, "so_nguoi": len(u)}
            for g, (n, u) in keys.items()]
    # hang candidates (same shape as the SQL hang branch): only values passing constant_value()
    # whose share of the row's hits reaches CONSTANT_SHARE_MIN ever get a const_value field.
    for (g, k, v), n_v in value_hits.items():
        users_v = len(value_users.get((g, k, v), ()))
        canon = constant_value(v, users_v)
        if canon is None or n_v / tot[g][0] < CONSTANT_SHARE_MIN:
            continue
        out.append({"page": g[0], "method": g[1], "api": g[2], "khoa": k, "dang": dang_chuoi(canon),
                    "n": n_v, "so_nguoi": users_v, "const_value": canon})
    return out


# ------------------------------------------------------------------------------------------------------- SQL
def _sql_list(xs) -> str:
    # moi ten trong tu dien da khop SEG / KEY (test kiem) -> khong co dau nhay
    return ", ".join("'%s'" % x for x in sorted(xs))


def _sql_duong(col: str) -> str:
    return ("regexp_replace(split_part(split_part(left(coalesce(" + col + ", ''), " + str(URL_MAX)
            + "), '?', 1), '#', 1), '^" + _AUTH + "', '')")


def _sql_dang(v: str) -> str:
    return ("CASE WHEN " + v + " IS NULL OR " + v + " = '' THEN 'rong' "
            "WHEN " + v + " ~ '^" + _D_NGAY + "$' THEN 'ngay' "
            "WHEN " + v + " ~ '^" + _D_NGAY_GIO + "' THEN 'ngay_gio' "
            "WHEN " + v + " ~ '^" + _D_SO + "$' THEN 'so' "
            "WHEN lower(" + v + ") IN ('true', 'false') THEN 'co_khong' "
            "WHEN " + v + " ~ '" + _D_DS + "' THEN 'danh_sach' "
            "WHEN " + v + " ~ '^" + _D_MA + "$' THEN 'ma' ELSE 'chuoi' END")


def sql_danh_muc(moc: str, rel: str = "t_user_action_log", ngay: int = NGAY, timeout: int = TIMEOUT) -> str:
    """Mot cau, gop dem ngay trong DB, doc rel HAI lan: (1) dem so nguoi dung khac nhau cua tung doan duong dan
    (chi i_url; nguoi chi qua count(DISTINCT ...) tren cac dong co i_page_id, nhu (2) dem so trang / nguoi cua khoa),
    (2) mot lan quet tinh api + tach khoa cho tung dong, gop hai buoc (bo dem nguoi trung truoc) bang GROUPING SETS.
    Khong MATERIALIZED dong tho (tester vong 2: i_param 11,6 trieu dong -> hang chuc GB dia tam tren server dung
    chung); chi doan (vai nghin dong) va agg (da gop) duoc giu tam. Nguoi dung chi di qua count(DISTINCT): khong co cot
    nguoi dung nao trong ket qua. rel thay duoc de chay tren VALUES gia (doi chieu voi gop_tho). Khong doc cot dia chi
    may / thong tin them."""
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", moc or ""):
        raise ValueError("moc la: %r" % moc)
    if not (isinstance(timeout, int) and not isinstance(timeout, bool) and timeout > 0):
        raise ValueError("timeout la: %r" % timeout)
    s = """BEGIN READ ONLY;
SET LOCAL statement_timeout = '@TO@s';
WITH doan AS MATERIALIZED (
  SELECT g.s FROM @REL@ CROSS JOIN LATERAL unnest(string_to_array(@DUONG@, '/')) AS g(s)
  WHERE @DK@ AND g.s ~ '^(?:@SEG@)$' AND length(g.s) <= @DMAX@
  GROUP BY g.s
  HAVING g.s IN (@TD_DOAN@)
      OR (count(DISTINCT CASE WHEN nullif(i_page_id::text, '') IS NOT NULL THEN i_user_id END) >= @SEG_MIN_USERS@
          AND g.s ~ '^(?:@SEG_NGOAI@)$')),
x AS NOT MATERIALIZED (
  SELECT u.page, u.method, u.api, u.nguoi, kv.k, kv.d, kv.v
  FROM (
    SELECT nullif(i_page_id::text, '') AS page, upper(coalesce(i_method::text, '')) AS method,
           coalesce(array_to_string(ARRAY(
             SELECT CASE WHEN g.s = '' OR g.s IN (SELECT doan.s FROM doan) THEN g.s ELSE '{x}' END
             FROM unnest(string_to_array(@DUONG@, '/')) WITH ORDINALITY AS g(s, o) ORDER BY g.o), '/'), '') AS api,
           CASE WHEN strpos(left(coalesce(i_url, ''), @UMAX@), '?') > 0
                THEN split_part(substr(left(i_url, @UMAX@), strpos(left(i_url, @UMAX@), '?') + 1), '#', 1) END AS q,
           CASE WHEN length(i_param) <= @PMAX@ THEN i_param END AS p,
           coalesce(length(i_param), 0) > @PMAX@ AS dai,
           i_user_id AS nguoi
    FROM @REL@ WHERE @DK@) u
  CROSS JOIN LATERAL (
    SELECT NULL::text AS k, NULL::text AS d, NULL::text AS v
    UNION ALL
    SELECT m[1], @DANG_M@, m[2] FROM regexp_matches(u.q, '(?:^|&)([^=&]*)=([^&]*)', 'g') m
    WHERE m[2] !~ '^=' AND (m[2] <> '' OR m[1] IN (@TD_KHOA@))
    UNION ALL
    SELECT m[1], @DANG_M@, m[2] FROM regexp_matches(u.p, '(?:^|&)([^=&]*)=([^&]*)', 'g') m
    WHERE u.p !~ '^\\s*[\\[{]' AND m[2] !~ '^=' AND (m[2] <> '' OR m[1] IN (@TD_KHOA@))
    UNION ALL
    SELECT j.key, CASE jsonb_typeof(j.value) WHEN 'string' THEN @DANG_J@ WHEN 'number' THEN 'so'
                  WHEN 'boolean' THEN 'co_khong' WHEN 'array' THEN 'danh_sach' WHEN 'object' THEN 'doi_tuong'
                  ELSE 'rong' END, (j.value #>> '{}')
    FROM jsonb_each(CASE WHEN u.p ~ '^\\s*[{]' AND pg_input_is_valid(u.p, 'jsonb') THEN u.p::jsonb
                         ELSE '{}'::jsonb END) j
    WHERE j.key !~ '^[(]'
    UNION ALL
    SELECT '(param_hong)', 'chuoi', NULL WHERE u.p ~ '^\\s*[\\[{]' AND NOT pg_input_is_valid(u.p, 'jsonb')
    UNION ALL
    SELECT '(param_qua_dai)', 'chuoi', NULL WHERE u.dai) kv
  WHERE kv.k IS NULL OR kv.k IN ('(param_qua_dai)', '(param_hong)')
     OR (kv.k ~ '^(?:@KEY@)$' AND kv.k ~ '[a-z]' AND (length(kv.k) <= @KDAI@ OR kv.k IN (@TD_KHOA@)))),
y AS NOT MATERIALIZED (
  SELECT x.page, x.method, x.api, x.k, x.d, x.v, x.nguoi, count(*) AS c FROM x GROUP BY 1, 2, 3, 4, 5, 6, 7),
agg AS (
  SELECT y.page, y.method, y.api, y.k, y.d, GROUPING(y.page) AS chi_khoa, sum(y.c)::bigint AS n,
         count(DISTINCT y.nguoi) AS so_nguoi, count(DISTINCT y.page) AS so_trang
  FROM y GROUP BY GROUPING SETS ((y.page, y.method, y.api, y.k, y.d), (y.k))),
khoa AS (
  SELECT agg.k FROM agg
  WHERE agg.chi_khoa = 1 AND agg.k IS NOT NULL
    AND (agg.k IN ('(param_qua_dai)', '(param_hong)') OR agg.k IN (@TD_KHOA@)
         OR ((agg.so_trang >= @NTRANG@ OR agg.so_nguoi >= @NNGUOI@) AND agg.k ~ '^(?:@KEY_NGOAI@)$'))),
hang AS (
  SELECT y.page, y.method, y.api, y.k, y.d, y.v, sum(y.c)::bigint AS n_v, count(*)::bigint AS u_v
  FROM y
  WHERE y.k IN (SELECT khoa.k FROM khoa) AND y.v IS NOT NULL
    AND (lower(y.v) IN ('true', 'false') OR y.v ~ '^[0-9]{1,@CDIG@}$' OR y.v ~ '^(?:@SEG_NGOAI@)$')
  GROUP BY y.page, y.method, y.api, y.k, y.d, y.v
  HAVING lower(y.v) IN ('true', 'false') OR y.v ~ '^[0-9]{1,@CDIG@}$' OR count(*) >= @SEG_MIN_USERS@)
SELECT coalesce(json_agg(t), '[]') FROM (
  SELECT coalesce(page, '@KT@') AS page, method, api, NULL::text AS khoa, NULL::text AS dang, n, so_nguoi
       , NULL::text AS const_value
  FROM agg WHERE chi_khoa = 0 AND k IS NULL
  UNION ALL
  SELECT coalesce(page, '@KT@'), method, api, k, d, n, so_nguoi
       , NULL::text
  FROM agg WHERE chi_khoa = 0 AND k IN (SELECT khoa.k FROM khoa)
  UNION ALL
  SELECT coalesce(page, '@KT@'), method, api, k, d, n_v, u_v
       , v
  FROM hang) t;
ROLLBACK;
"""
    dk = "i_start_time_request > DATE '%s' - %d" % (moc, int(ngay))
    for a, b in (("@TO@", str(timeout)), ("@UMAX@", str(URL_MAX)), ("@PMAX@", str(PARAM_MAX)),
                 ("@DUONG@", _sql_duong("i_url")), ("@DANG_M@", _sql_dang("m[2]")),
                 ("@DANG_J@", _sql_dang("(j.value #>> '{}')")), ("@SEG@", SEG), ("@KEY@", KEY),
                 ("@DMAX@", str(DOAN_MAX)), ("@KDAI@", str(KHOA_DAI)), ("@NTRANG@", str(NGUONG_TRANG)),
                 ("@NNGUOI@", str(NGUONG_NGUOI)), ("@SEG_MIN_USERS@", str(SEGMENT_MIN_DISTINCT_USERS)),
                 ("@CDIG@", str(CONSTANT_NUMBER_DIGITS_MAX)),
                 ("@TD_DOAN@", _sql_list(TU_DIEN_DOAN)),
                 ("@TD_KHOA@", _sql_list(TU_DIEN_KHOA)), ("@KT@", KHONG_TRANG), ("@REL@", rel),
                 ("@SEG_NGOAI@", SEG_NGOAI), ("@KEY_NGOAI@", KEY_NGOAI), ("@DK@", dk)):
        s = s.replace(a, b)
    return s


# ------------------------------------------------------------------------------------------------------ menu
def doc_menu(path: str) -> dict:
    """CSV khong header key,type,label,path -> {ma man hinh: nhan EN}. Ma lay tu /pages/<ma>[/...]; nhan = MENU, khong
    co MENU thi TAB dau tien. Dong thieu cot / khong co /pages/ bi bo."""
    menu, tab, bo = {}, {}, 0
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.reader(f):
            if len(r) < 4:
                bo += 1
                continue
            loai, nhan, duong = r[1].strip(), r[2], r[3].strip()
            m = re.fullmatch(r"/pages/(%s)(?:/.*)?" % PAGE, duong)
            # nhan tu file ngoai: bo Cc, gop khoang — khong de tab / xuong dong lot vao CSV ra
            nhan = re.sub(r"\s+", " ", "".join(c for c in nhan if c.isprintable() or c.isspace())).strip()
            if not m or not nhan or loai not in ("MENU", "TAB"):
                continue
            (menu if loai == "MENU" else tab).setdefault(m.group(1), nhan)
    out = dict(tab)
    out.update(menu)
    log.info("menu: %d ma man hinh (%d dong thieu cot)", len(out), bo)
    return out


# ------------------------------------------------------------------------------------------------------- gop
def _dem(n):
    return n if isinstance(n, int) and not isinstance(n, bool) and n >= 0 else None


def _trang_that(p: str) -> bool:
    return p not in (PAGE_LA, KHONG_TRANG)


def ma_trang(p, menu: dict) -> str:
    """i_page_id -> ma giu nguyen khi khop MA_TRANG hoac co trong menu (dung dang PAGE); con lai -> (ma_trang_la).
    Ma menu ngoai MA_TRANG chi qua --kiem khi co --menu (kiem_dong). Khong chac -> la."""
    p = str(p or "")
    if p == KHONG_TRANG or re.fullmatch(MA_TRANG, p) or (p in menu and re.fullmatch(PAGE, p)):
        return p
    return PAGE_LA


def gop(rows: list, menu: dict) -> list:
    """Dong SQL (fac, page, method, api, khoa, dang, n, so_nguoi) -> dong CSV. Lop chan thu hai: dem LAI so nguoi
    cua tung doan (so_nguoi TOI DA tung dong — can duoi) va so trang cua khoa tren chinh ket qua SQL (khong tin
    SQL), khoa duoi KHOA_MIN_LUOT luot (ca nha may) bi bo.
    Khoa da giu thi ghi o MOI dong co no (ca dong 1 luot): kiem_file dem lai so trang tren file phai ra cung so."""
    sach, bo, cands = [], 0, []
    for r in rows:
        fac, n = r.get("fac"), _dem(r.get("n"))
        k, d = r.get("khoa"), r.get("dang")
        if fac not in live_factories() or n is None or (k is not None and (not khoa_dang_ten(k) or d not in DANG)):
            bo += 1
            continue
        # ma la doi sang (ma_trang_la) TRUOC khi dem / gom: cac dong trung sau khi doi cong luot o buoc gom duoi,
        # va trang gia khong duoc tinh vao nguong so trang cua doan / khoa
        page = ma_trang(r.get("page"), menu)
        method = str(r.get("method") or "")
        method = method if re.fullmatch(METHOD, method) else METHOD_LA
        if r.get("const_value") is not None:
            # hang candidate row (SQL hang branch / gop_tho): not a tham_so row; re-checked below
            cands.append((fac, page, method, duong_tho(r.get("api")), k, str(r.get("const_value")), n,
                          _dem(r.get("so_nguoi")) or 0))
            continue
        sach.append((fac, page, method, duong_tho(r.get("api")), k, d, n, _dem(r.get("so_nguoi")) or 0))
    segment_users, trang_khoa, nguoi_khoa = {}, {}, {}
    for fac, page, _m, duong, k, _d, _n, ng in sach:
        if not _trang_that(page):
            continue
        if k is None:
            for s in set(duong.split("/")):
                if ng > segment_users.get((fac, s), 0):
                    segment_users[(fac, s)] = ng
        else:
            trang_khoa.setdefault((fac, k), set()).add(page)
    luot_khoa = {}
    for fac, _p, _m, _a, k, _d, n, ng in sach:
        if k is not None:
            nguoi_khoa[(fac, k)] = max(nguoi_khoa.get((fac, k), 0), ng)
            luot_khoa[(fac, k)] = luot_khoa.get((fac, k), 0) + n
    tong, khoa = {}, {}
    dropped_segments = set()
    for fac, page, method, duong, k, d, n, ng in sach:
        giu = {s for s in duong.split("/") if doan_giu(s, segment_users.get((fac, s), 0))}
        dropped_segments.update((fac, s) for s in set(duong.split("/"))
                                if s not in giu and s not in TU_DIEN_DOAN and doan_ten(s))
        g = (fac, page, method, chuan_api(duong, giu))
        if k is None:
            t = tong.setdefault(g, [0, 0])
            t[0] += n
            t[1] = max(t[1], ng)  # can duoi: khong cong duoc nguoi rieng biet cua hai nhom
            continue
        if (luot_khoa[(fac, k)] < KHOA_MIN_LUOT
                or not khoa_giu(k, len(trang_khoa.get((fac, k), ())), nguoi_khoa.get((fac, k), 0))):
            bo += 1
            continue
        e = khoa.setdefault(g, {}).setdefault(k, {}).setdefault(d, [0, 0])
        e[0] += n
        e[1] = max(e[1], ng)
    cand_by_group = {}
    for cfac, cpage, cmethod, cduong, ck, cv, cn, cng in cands:
        cgiu = {s for s in cduong.split("/") if doan_giu(s, segment_users.get((cfac, s), 0))}
        cg = (cfac, cpage, cmethod, chuan_api(cduong, cgiu))
        cand_by_group.setdefault(cg, {}).setdefault(ck, []).append((cv, cn, cng))
    out = []
    for g, (n, nguoi) in tong.items():
        if n < 1:
            continue
        ks = khoa.get(g, {})
        items = sorted(((k, d, c[0], c[1]) for k, ds in ks.items() for d, c in ds.items()),
                       key=lambda x: (x[0], -x[2], x[1]))
        hang_items = {}
        for ck, lst in cand_by_group.get(g, {}).items():
            if ck not in ks:
                continue
            cv, cn, cng = max(lst, key=lambda x: x[1])
            canon = constant_value(cv, cng)
            if canon is not None and cn / n >= CONSTANT_SHARE_MIN:
                hang_items[ck] = canon
        out.append({"nha_may": g[0], "ma_man_hinh": g[1], "ten_menu_en": menu.get(g[1], ""),
                    "trong_menu": "Y" if g[1] in menu else "N", "method": g[2], "api": g[3],
                    "tham_so": ";".join("%s=%s:%d:%d" % x for x in items), "so_luot": n, "so_nguoi": nguoi,
                    "ngoai_tu_dien": "Y" if ngoai_tu_dien(g[3], ks) else "N",
                    "hang": ";".join("%s=%s" % (k2, hang_items[k2]) for k2 in sorted(hang_items))})
    mo_coi = sum(1 for g in khoa if g not in tong)
    if bo or mo_coi:
        log.warning("gop: bo %d dong SQL sai dang / khoa khong du dieu kien, %d nhom khoa khong co dong tong", bo, mo_coi)
    if dropped_segments:
        log.warning("gop: bo %d doan duoi nguong %d nguoi dung khac nhau", len(dropped_segments),
                    SEGMENT_MIN_DISTINCT_USERS)
    out.sort(key=lambda x: (x["nha_may"], -x["so_luot"], x["ma_man_hinh"], x["method"], x["api"]))
    return out


# ------------------------------------------------------------------------------------------------- file ra
def ghi_csv(rows: list, path: str) -> None:
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({c: boc_o(r.get(c, "")) for c in COLUMNS})


_ITEM = r"(.+)=([a-z_]+):([0-9]{1,12}):([0-9]{1,12})"


def kiem_dong(r: dict, i: int, menu: dict = None) -> list:
    """Kiem hinh dang mot dong (khong can dong khac). Luat dem trang nam o kiem_bang()."""
    e = []
    if r.get("nha_may") not in live_factories():
        e.append("dong %d: nha_may la" % i)
    p = r.get("ma_man_hinh", "")
    # ma ngoai MA_TRANG chi qua khi doi chieu duoc voi menu that (tester L2: "nguyenvana" gan trong_menu=Y)
    if p not in (PAGE_LA, KHONG_TRANG) and not re.fullmatch(MA_TRANG, p) and not (menu and p in menu):
        e.append("dong %d: ma_man_hinh khong dung dang ma man hinh MES" % i)
    m = r.get("method", "")
    if m != METHOD_LA and not re.fullmatch(METHOD, m):
        e.append("dong %d: method la" % i)
    a = r.get("api", "")
    if len(a) > URL_MAX or not all(s in ("", "{x}") or doan_ten(s) for s in a.split("/")):
        e.append("dong %d: api co doan khong phai ten (gia tri?)" % i)
    if any(x in a or x in r.get("tham_so", "") for x in _DAU_GIA_TRI):
        e.append("dong %d: api / tham_so co dau hieu gia tri" % i)
    if r.get("trong_menu") not in ("Y", "N"):
        e.append("dong %d: trong_menu phai Y/N" % i)
    khoas = [it.partition("=")[0] for it in (r.get("tham_so") or "").split(";") if it]
    if r.get("ngoai_tu_dien") != ("Y" if ngoai_tu_dien(r.get("api", ""), khoas) else "N"):
        # sua tay thanh N de lot ra tay -> chan
        e.append("dong %d: ngoai_tu_dien phai Y khi co doan / khoa ngoai tu dien, N khi khong" % i)
    ten = r.get("ten_menu_en", "")
    if len(ten) > 300 or any(not c.isprintable() for c in ten):
        e.append("dong %d: ten_menu_en qua dai / co ky tu dieu khien" % i)
    if re.search(_NHAN_GIA_TRI, ten):
        e.append("dong %d: ten_menu_en co dau hieu gia tri" % i)
    if (r.get("trong_menu") == "N") != (ten == ""):
        e.append("dong %d: ten_menu_en phai rong khi trong_menu=N, co khi Y" % i)
    ts = r.get("tham_so", "")
    for it in (ts.split(";") if ts else []):
        m2 = re.fullmatch(_ITEM, it)
        if not m2 or not khoa_dang_ten(m2.group(1)) or m2.group(2) not in DANG:
            e.append("dong %d: tham_so sai dang ten=dang:luot:nguoi (%d ky tu)" % (i, len(it)))
    hang = r.get("hang") or ""
    seen_hang = set()
    for it in (hang.split(";") if hang else []):
        k_h, sep, v_h = it.partition("=")
        if (not sep or not khoa_dang_ten(k_h) or k_h in seen_hang
                or constant_value(v_h, SEGMENT_MIN_DISTINCT_USERS) is None):
            e.append("row %d: hang is not key=value or the value fails the constant filter" % i)
        seen_hang.add(k_h)
    if not re.fullmatch(r"[1-9][0-9]{0,12}", r.get("so_luot", "")):
        e.append("dong %d: so_luot phai nguyen >= 1" % i)
    if not re.fullmatch(r"[0-9]{1,12}", r.get("so_nguoi", "")):
        e.append("dong %d: so_nguoi phai nguyen >= 0" % i)
    return e


def kiem_bang(rows: list) -> list:
    """Luat dem tren ca file: doan ngoai tu dien phai duoc >= SEGMENT_MIN_DISTINCT_USERS nguoi dung khac nhau dung
    (so_nguoi TOI DA cua mot dong chua doan, cung nha may — can duoi); khoa ngoai tu dien phai co o >= NGUONG_TRANG
    ma man hinh hoac >= NGUONG_NGUOI nguoi (mot muc). Loi khong chep ten doan/khoa."""
    segment_users, trang_khoa, nguoi_khoa = {}, {}, {}
    for r in rows:
        fac, p = r.get("nha_may"), r.get("ma_man_hinh", "")
        items = [re.fullmatch(_ITEM, it) for it in (r.get("tham_so") or "").split(";") if it]
        for m in items:
            if m:
                nguoi_khoa[(fac, m.group(1))] = max(nguoi_khoa.get((fac, m.group(1)), 0), int(m.group(4)))
        if not _trang_that(p):
            continue
        ng = r.get("so_nguoi") or ""
        ng = int(ng) if re.fullmatch(r"[0-9]+", ng) else 0
        for s in set(r.get("api", "").split("/")):
            if ng > segment_users.get((fac, s), 0):
                segment_users[(fac, s)] = ng
        for m in items:
            if m:
                trang_khoa.setdefault((fac, m.group(1)), set()).add(p)
    e = []
    for i, r in enumerate(rows, 2):
        fac = r.get("nha_may")
        for s in r.get("api", "").split("/"):
            if s not in ("", "{x}") and not doan_giu(s, segment_users.get((fac, s), 0)):
                e.append("row %d: api has an out-of-dictionary segment used by fewer than %d distinct users"
                         % (i, SEGMENT_MIN_DISTINCT_USERS))
        for it in (r.get("tham_so") or "").split(";"):
            m = re.fullmatch(_ITEM, it) if it else None
            if m and not khoa_giu(m.group(1), len(trang_khoa.get((fac, m.group(1)), ())),
                                  nguoi_khoa.get((fac, m.group(1)), 0)):
                e.append("dong %d: khoa ngoai tu dien, it hon %d man hinh / %d nguoi" % (i, NGUONG_TRANG,
                                                                                         NGUONG_NGUOI))
        # hang: a name-shaped constant needs >= SEGMENT_MIN_DISTINCT_USERS distinct users; the row's
        # so_nguoi is a necessary bound (those hits are part of the row), so a smaller row count fails.
        ng_r = r.get("so_nguoi") or ""
        ng_r = int(ng_r) if re.fullmatch(r"[0-9]+", ng_r) else 0
        for it in (r.get("hang") or "").split(";"):
            if not it:
                continue
            _k_h, _sep, v_h = it.partition("=")
            if (constant_value(v_h, SEGMENT_MIN_DISTINCT_USERS) is not None
                    and v_h.lower() not in ("true", "false")
                    and not re.fullmatch(r"[0-9]{1,%d}" % CONSTANT_NUMBER_DIGITS_MAX, v_h)
                    and ng_r < SEGMENT_MIN_DISTINCT_USERS):
                e.append("row %d: hang holds a name-like word but the row has fewer than %d users" % (i, SEGMENT_MIN_DISTINCT_USERS))
    return e


def kiem_menu(r: dict, i: int, menu: dict) -> list:
    """Doi chieu voi menu that (--kiem --menu): trong_menu=Y thi ma + nhan phai dung menu; N thi ma khong co trong menu."""
    p, y = r.get("ma_man_hinh", ""), r.get("trong_menu") == "Y"
    if y and (p not in menu or r.get("ten_menu_en") != menu[p]):
        return ["dong %d: trong_menu=Y nhung ma / nhan khong khop menu" % i]
    if not y and p in menu:
        return ["dong %d: ma co trong menu nhung trong_menu=N" % i]
    return []


def kiem_file(path: str, menu: dict = None) -> tuple:
    """(loi, dong). Khong doc duoc -> (loi, None). Thong bao loi chi neu so dong / cot, khong chep noi dung o.
    menu (tu doc_menu) -> them doi chieu kiem_menu tung dong."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            text = f.read()
        raw = list(csv.reader(io.StringIO(text, newline="")))
    except (OSError, UnicodeError, csv.Error) as e:
        return ["khong doc duoc %s: %s" % (path, type(e).__name__)], None
    if not raw or raw[0] not in (COLUMNS, COLUMNS[:-1]):
        return ["header phai la %s" % ",".join(COLUMNS)], []
    cols = raw[0]  # old files without the hang column still read (hang = "")
    errs, rows, seen = [], [], set()
    for i, r in enumerate(raw[1:], 2):
        if len(r) != len(cols):
            errs.append("dong %d: %d cot" % (i, len(r)))
            continue
        d = {c: mo_o(v) for c, v in zip(cols, r)}
        d.setdefault("hang", "")
        errs += kiem_dong(d, i, menu)
        if menu is not None:
            errs += kiem_menu(d, i, menu)
        g = (d["nha_may"], d["ma_man_hinh"], d["method"], d["api"])
        if g in seen:
            errs.append("dong %d: trung (nha_may, ma_man_hinh, method, api)" % i)
        seen.add(g)
        rows.append(d)
    if len(rows) == len(raw) - 1:
        errs += kiem_bang(rows)
    return errs, rows


# --------------------------------------------------------------------------------------------------- doc raw
def doc_raw(raw_dbs: dict, timeout: int = TIMEOUT) -> list:
    """{nha may: ten DB raw} -> dong SQL kem fac. Role chu kho (sun_reader khong doc duoc public cua raw), READ ONLY."""
    from app.dw import load_raw as lr
    out = []
    for fac, db in raw_dbs.items():
        m = re.fullmatch(r"raw_[a-z]+_(\d{4})(\d{2})(\d{2})", db or "")
        if not m:
            raise ValueError("ten DB raw la: %r" % db)
        # moc = ngay ban sao (ten DB): khong max() tren bang, do them mot lan quet 12 trieu dong
        args = lr._exec_prefix() + ["psql", "-U", lr._pg_user(), "-d", db, "-X", "-q", "-A", "-t", "-v",
                                    "ON_ERROR_STOP=1", "-v", "VERBOSITY=verbose", "-f", "-"]
        p = subprocess.run(args, input=sql_danh_muc("%s-%s-%s" % m.groups(), timeout=timeout), capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=timeout + 60)
        if p.returncode != 0:
            # stderr cua psql trich nguyen dong / gia tri loi (i_param, token) -> KHONG ghi; chi ma thoat + SQLSTATE
            # (VERBOSITY=verbose in "ERROR:  57014: ..."; 57014 = het statement_timeout)
            st = re.search(r"\b(?:ERROR|FATAL|PANIC):\s+([0-9A-Z]{5}):", p.stderr or "")
            raise RuntimeError("doc %s thoat %d, SQLSTATE %s" % (db, p.returncode, st.group(1) if st else "?"))
        rows = json.loads((p.stdout or "").strip() or "[]")
        for r in rows:
            r["fac"] = fac
        out += rows
        log.info("%s (%s): %d nhom (trang, api, khoa, dang)", fac, db, len(rows))
    return out


def phan_tich_raw(s: str) -> dict:
    out = {}
    for part in (s or "").split(","):
        fac, _, db = part.partition("=")
        fac, db = fac.strip(), db.strip()
        if fac not in live_factories() or not db or fac in out:
            raise ValueError("--raw: can FAC01=raw_tms_YYYYMMDD,DJVN1=raw_djvn_YYYYMMDD (khong lap nha may)")
        out[fac] = db
    return out


def raw_mac_dinh() -> dict:
    from app.dw import load_raw as lr
    names = lr.list_dbs()
    out = {}
    # MUSE-BAI57v2: suy tu live_display_map() luc goi, khong lap cung tuple long.
    # Ten nguon raw = ten hien thi viet thuong (TMS -> tms, DJVN -> djvn, nha may
    # moi -> ten hien thi cua no viet thuong); newest_db() tu doi ve thuong nua.
    for fac, hien_thi in live_display_map().items():
        db = lr.newest_db(names, hien_thi.lower())
        if db:
            out[fac] = db
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--xuat", metavar="CSV")
    g.add_argument("--kiem", metavar="CSV")
    ap.add_argument("--menu", metavar="CSV", help="cay menu key,type,label,path (bat buoc voi --xuat; kem --kiem: doi chieu)")
    ap.add_argument("--raw", metavar="FAC01=raw_tms_YYYYMMDD,DJVN1=raw_djvn_YYYYMMDD")
    # mot cau / DB, count(DISTINCT) tren ca 365 ngay nen khong chia thang duoc; quet cham thi tang han
    ap.add_argument("--timeout", type=int, default=TIMEOUT, metavar="GIAY",
                    help="statement_timeout moi DB (mac dinh %d)" % TIMEOUT)
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if a.timeout <= 0:
        ap.error("--timeout phai > 0")
    if a.xuat:
        if not a.menu:
            ap.error("--xuat can --menu")
        try:
            menu = doc_menu(a.menu)
            raw_dbs = phan_tich_raw(a.raw) if a.raw else raw_mac_dinh()
        except (OSError, UnicodeError, ValueError) as e:
            log.error("%s", e)
            return 2
        if not menu or not raw_dbs:
            log.error("menu rong hoac khong co DB raw")
            return 2
        try:
            tho = doc_raw(raw_dbs, timeout=a.timeout)
        except (RuntimeError, ValueError, subprocess.TimeoutExpired) as e:
            # RuntimeError cua doc_raw chi co ma thoat + SQLSTATE; TimeoutExpired chi ghi ten loi (khong in lenh)
            log.error("%s", e if not isinstance(e, subprocess.TimeoutExpired) else "psql qua han %d s" % e.timeout)
            return 1
        rows = gop(tho, menu)
        sr = [{c: str(r.get(c, "")) for c in COLUMNS} for r in rows]
        errs = ([e for i, r in enumerate(sr, 2) for e in kiem_dong(r, i, menu) + kiem_menu(r, i, menu)]
                + kiem_bang(sr))
        if errs:
            for e in errs[:50]:
                log.error(e)
            return 1
        ghi_csv(rows, a.xuat)
        log.info("ghi %d dong (%d ngoai menu, %d can ra tay ngoai_tu_dien=Y) -> %s", len(rows),
                 sum(r["trong_menu"] == "N" for r in rows), sum(r["ngoai_tu_dien"] == "Y" for r in rows), a.xuat)
        path = a.xuat
        menu_k = menu
    else:
        path = a.kiem
        try:
            menu_k = doc_menu(a.menu) if a.menu else None
        except (OSError, UnicodeError) as e:
            log.error("doc menu: %s", type(e).__name__)
            return 2
    errs, rows = kiem_file(path, menu_k)
    for e in errs[:50]:
        log.error(e)
    # chi so dong — ten doan / khoa ngoai tu dien xem trong file (cot ngoai_tu_dien), khong in ra log
    log.info("kiem %s: %d dong, %d loi, %d dong ngoai_tu_dien=Y can ra tay", path, len(rows or []), len(errs),
             sum(r.get("ngoai_tu_dien") == "Y" for r in rows or []))
    return 1 if errs or rows is None else 0


if __name__ == "__main__":
    sys.exit(main())
