"""B67: danh muc NOI BO man hinh MES -> API -> TEN tham so (+ dang gia tri, so luot, so nguoi).

  python -m app.dw.danh_muc_man_hinh --xuat ../docs/danh-muc-man-hinh-api.csv --menu <menu.csv>
  python -m app.dw.danh_muc_man_hinh --xuat <csv> --menu <menu.csv> --raw FAC01=raw_tms_YYYYMMDD,DJVN1=raw_djvn_YYYYMMDD
  python -m app.dw.danh_muc_man_hinh --kiem ../docs/danh-muc-man-hinh-api.csv

Nguon: t_user_action_log cua ban sao raw (i_page_id, i_method, i_url, i_param, i_user_id), MOT cau SQL moi DB trong
BEGIN READ ONLY ... ROLLBACK, 365 ngay tinh tu ngay ban sao (ten DB). Chu SP duyet 15/10; gioi han cua dieu phoi:
chi giu TEN tham so + DANG gia tri, khong giu gia tri (i_param co du lieu nhap, i_url co token), khong giu nguoi dung,
MAC, may, IP; file nay khong dua vao cau tra loi cua chatbot.
  * Gia tri khong roi DB: SQL tra (trang, method, api, khoa, dang, n, so_nguoi) da GROUP BY; nguoi dung chi qua
    count(DISTINCT ...). Doan duong dan khong giong ten API (id, uuid, ma, email...) -> {x}.
  * gop() la lop chan thu hai o Python (chay lai luat khoa / doan duong dan tren ket qua SQL); kiem_file() la lop
    thu ba tren file da ghi (--kiem chay ca tren file sua tay).
  * Luot cua chinh tai khoan Sun KHONG loai (dieu phoi 17/10): cot so_nguoi cho thay API chi mot nguoi goi.
tach() / gop_tho() la ban Python cua CUNG luat SQL (dung chung hang so regex) — de test khong can Postgres.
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

log = logging.getLogger("danh_muc_man_hinh")

FACTORIES = ("FAC01", "DJVN1")
NGAY = 365
TIMEOUT = 1200
# i_param dai toi 29 MB (phieu, danh sach nhan): khong phan tich, chi danh dau khoa gia (param_qua_dai)
PARAM_MAX = 4000
URL_MAX = 2000

# Doan duong dan giu nguyen: chu thuong dau, ghep '-' (search-v2, equipment-raw-data) hoac phien ban v1..v99.
# Moi doan khac (so, uuid, ma hoa, email, %xx, Unicode) -> {x}. Chi ASCII: Unicode/toan kho khong bao gio lot.
SEG = r"[a-z][a-zA-Z]*(-[a-zA-Z0-9]+)*|v[0-9]{1,2}"
# Ten khoa tham so: dang dinh danh, toi da 41 ky tu, phai co chu thuong (TMS-029-0001, 12345, ABCDEF la gia tri)
KEY = r"[A-Za-z_][A-Za-z0-9_.]{0,40}"
KHOA_GIA = ("(param_qua_dai)", "(param_hong)")
DANG = ("rong", "ngay", "ngay_gio", "so", "co_khong", "danh_sach", "doi_tuong", "ma", "chuoi")
PAGE = r"[A-Za-z0-9_-]{1,40}"
PAGE_LA = "(ma_trang_la)"
METHOD = r"[A-Z]{3,7}"
METHOD_LA = "(khac)"
KHOA_MIN_LUOT = 2

# Dang gia tri (thu tu = thu tu CASE trong SQL). Query string chua giai ma nen nhan ca %20 / %3A / %2C.
_D_NGAY = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_D_NGAY_GIO = r"[0-9]{4}-[0-9]{2}-[0-9]{2}(T|\+|%20| )[0-9]{2}(:|%3A|%3a)[0-9]{2}"  # khop dau chuoi
_D_SO = r"-?[0-9]+(\.[0-9]+)?"
_D_DS = r",|%2C|%2c"  # co o bat ky dau
_D_MA = r"[A-Z0-9][A-Z0-9_.-]{0,59}"

COLUMNS = ["nha_may", "ma_man_hinh", "ten_menu_en", "trong_menu", "method", "api", "tham_so", "so_luot", "so_nguoi"]
# Dau hieu gia tri / bi mat trong file ra (toan van): email, URL day du, %xx, JWT, Bearer
_DAU_GIA_TRI = ("@", "://", "%", "eyJ", "Bearer")


# ------------------------------------------------------------------------------------------------- luat chung
def la_doan(s: str) -> bool:
    return s == "" or s == "{x}" or bool(re.fullmatch("(?:%s)" % SEG, s))


def chuan_api(url) -> str:
    """i_url -> duong dan khong host, khong query/fragment, doan gia tri -> {x}. Cung luat voi _sql_api()."""
    u = str(url or "")[:URL_MAX].split("?", 1)[0].split("#", 1)[0]
    u = re.sub(r"\A[A-Za-z][A-Za-z0-9+.-]*://[^/]*", "", u)
    return "/".join(s if s == "" or re.fullmatch("(?:%s)" % SEG, s) else "{x}" for s in u.split("/"))


def khoa_hop_le(k) -> bool:
    k = str(k or "")
    return k in KHOA_GIA or (bool(re.fullmatch(KEY, k)) and bool(re.search("[a-z]", k)))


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
    return [(m.group(1), dang_chuoi(m.group(2))) for m in re.finditer(_QS, s)
            if re.fullmatch(KEY, m.group(1)) and re.search("[a-z]", m.group(1))]


def _json_chat(s: str):
    # jsonb cua Postgres tu choi NaN / Infinity, Python thi nhan -> coi la hong cho giong SQL
    def cam(x):
        raise ValueError(x)
    return json.loads(s, parse_constant=cam)


def tach(url, param) -> tuple:
    """Mot request -> (api, [(khoa, dang)...]). Ban Python cua sql_danh_muc (test / doi chieu, khong chay o L2)."""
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
            else:
                if isinstance(d, dict):
                    out += [(k, _dang_json(v)) for k, v in d.items() if re.fullmatch(KEY, k) and re.search("[a-z]", k)]
        else:
            out += _qs(p)
    return chuan_api(url), out


def gop_tho(rows: list) -> list:
    """[(page, method, url, param, user)] -> dong cung dang SQL tra: tong (khoa None, so_nguoi) + dem theo khoa."""
    tot, keys = {}, {}
    for page, method, url, param, user in rows:
        if not page:
            continue
        api, ks = tach(url, param)
        g = (str(page), str(method or "").upper(), api)
        t = tot.setdefault(g, [0, set()])
        t[0] += 1
        t[1].add(user)
        for k, d in ks:
            keys[g + (k, d)] = keys.get(g + (k, d), 0) + 1
    out = [{"page": g[0], "method": g[1], "api": g[2], "khoa": None, "dang": None, "n": n, "so_nguoi": len(u)}
           for g, (n, u) in tot.items()]
    out += [{"page": g[0], "method": g[1], "api": g[2], "khoa": g[3], "dang": g[4], "n": n, "so_nguoi": None}
            for g, n in keys.items()]
    return out


# ------------------------------------------------------------------------------------------------------- SQL
def _sql_api(col: str) -> str:
    return ("coalesce(array_to_string(ARRAY(SELECT CASE WHEN g.s = '' OR g.s ~ '^(?:" + SEG + ")$' THEN g.s "
            "ELSE '{x}' END FROM unnest(string_to_array(regexp_replace(split_part(split_part(left(coalesce("
            + col + ", ''), " + str(URL_MAX) + "), '?', 1), '#', 1), '^[A-Za-z][A-Za-z0-9+.-]*://[^/]*', ''), '/')) "
            "WITH ORDINALITY AS g(s, o) ORDER BY g.o), '/'), '')")


def _sql_dang(v: str) -> str:
    return ("CASE WHEN " + v + " IS NULL OR " + v + " = '' THEN 'rong' "
            "WHEN " + v + " ~ '^" + _D_NGAY + "$' THEN 'ngay' "
            "WHEN " + v + " ~ '^" + _D_NGAY_GIO + "' THEN 'ngay_gio' "
            "WHEN " + v + " ~ '^" + _D_SO + "$' THEN 'so' "
            "WHEN lower(" + v + ") IN ('true', 'false') THEN 'co_khong' "
            "WHEN " + v + " ~ '" + _D_DS + "' THEN 'danh_sach' "
            "WHEN " + v + " ~ '^" + _D_MA + "$' THEN 'ma' ELSE 'chuoi' END")


def sql_danh_muc(moc: str, rel: str = "t_user_action_log", ngay: int = NGAY) -> str:
    """Hai lan doc rel trong MOT cau (tong theo api + dem theo khoa), gop dem ngay trong DB. Nguoi dung chi qua
    count(DISTINCT): khong co cot nguoi dung nao trong ket qua. rel thay duoc de chay tren VALUES gia (doi chieu
    voi gop_tho). Khong doc cot dia chi may / thong tin them."""
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", moc or ""):
        raise ValueError("moc la: %r" % moc)
    dk = ("i_start_time_request > DATE '%s' - %d AND i_page_id IS NOT NULL AND i_page_id::text <> ''"
          % (moc, int(ngay)))
    key = "'^(?:" + KEY + ")$'"
    s = """BEGIN READ ONLY;
SET LOCAL statement_timeout = '@TO@s';
WITH src AS (
  SELECT i_page_id::text AS page, upper(coalesce(i_method::text, '')) AS method, @API@ AS api,
         CASE WHEN strpos(coalesce(i_url, ''), '?') > 0
              THEN split_part(substr(left(i_url, @UMAX@), strpos(i_url, '?') + 1), '#', 1) END AS q,
         CASE WHEN length(i_param) <= @PMAX@ THEN i_param END AS p,
         coalesce(length(i_param), 0) > @PMAX@ AS dai
  FROM @REL@ WHERE @DK@),
kv AS (
  SELECT page, method, api, m[1] AS k, @DANG_M@ AS d
  FROM src CROSS JOIN LATERAL regexp_matches(src.q, '(?:^|&)([^=&]*)=([^&]*)', 'g') m
  WHERE src.q <> ''
  UNION ALL
  SELECT page, method, api, m[1], @DANG_M@
  FROM src CROSS JOIN LATERAL regexp_matches(src.p, '(?:^|&)([^=&]*)=([^&]*)', 'g') m
  WHERE src.p <> '' AND src.p !~ '^\\s*[\\[{]'
  UNION ALL
  SELECT page, method, api, j.key,
         CASE jsonb_typeof(j.value) WHEN 'string' THEN @DANG_J@ WHEN 'number' THEN 'so'
              WHEN 'boolean' THEN 'co_khong' WHEN 'array' THEN 'danh_sach' WHEN 'object' THEN 'doi_tuong'
              ELSE 'rong' END
  FROM src CROSS JOIN LATERAL jsonb_each(
         CASE WHEN src.p ~ '^\\s*[{]' AND pg_input_is_valid(src.p, 'jsonb') THEN src.p::jsonb
              ELSE '{}'::jsonb END) j
  UNION ALL
  SELECT page, method, api, '(param_hong)', 'chuoi' FROM src
  WHERE src.p ~ '^\\s*[\\[{]' AND NOT pg_input_is_valid(src.p, 'jsonb')
  UNION ALL
  SELECT page, method, api, '(param_qua_dai)', 'chuoi' FROM src WHERE src.dai),
tong AS (
  SELECT i_page_id::text AS page, upper(coalesce(i_method::text, '')) AS method, @API@ AS api,
         count(*) AS n, count(DISTINCT i_user_id) AS so_nguoi
  FROM @REL@ WHERE @DK@ GROUP BY 1, 2, 3)
SELECT coalesce(json_agg(t), '[]') FROM (
  SELECT page, method, api, NULL::text AS khoa, NULL::text AS dang, n, so_nguoi FROM tong
  UNION ALL
  SELECT page, method, api, k, d, count(*), NULL::bigint FROM kv
  WHERE k IN ('(param_qua_dai)', '(param_hong)') OR (k ~ @KEY@ AND k ~ '[a-z]')
  GROUP BY 1, 2, 3, 4, 5) t;
ROLLBACK;
"""
    for a, b in (("@TO@", str(TIMEOUT)), ("@UMAX@", str(URL_MAX)), ("@PMAX@", str(PARAM_MAX)),
                 ("@API@", _sql_api("i_url")), ("@DANG_M@", _sql_dang("m[2]")),
                 ("@DANG_J@", _sql_dang("(j.value #>> '{}')")), ("@KEY@", key), ("@REL@", rel), ("@DK@", dk)):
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


def gop(rows: list, menu: dict) -> list:
    """Dong SQL (fac, page, method, api, khoa, dang, n, so_nguoi) -> dong CSV. Lop chan thu hai: chay lai luat doan
    duong dan, luat khoa, dang hop le; khoa duoi KHOA_MIN_LUOT luot bi bo (khoa la mot lan thuong la gia tri)."""
    tong, khoa = {}, {}
    bo = 0
    for r in rows:
        fac = r.get("fac")
        n = _dem(r.get("n"))
        if fac not in FACTORIES or n is None:
            bo += 1
            continue
        page = str(r.get("page") or "")
        page = page if re.fullmatch(PAGE, page) else PAGE_LA
        method = str(r.get("method") or "")
        method = method if re.fullmatch(METHOD, method) else METHOD_LA
        g = (fac, page, method, chuan_api(r.get("api")))
        k = r.get("khoa")
        if k is None:
            t = tong.setdefault(g, [0, 0])
            t[0] += n
            # hai nhom SQL gop lai sau chuan hoa: khong cong duoc so nguoi khac nhau -> lay max (can duoi)
            t[1] = max(t[1], _dem(r.get("so_nguoi")) or 0)
            continue
        d = r.get("dang")
        if not khoa_hop_le(k) or d not in DANG:
            bo += 1
            continue
        e = khoa.setdefault(g, {}).setdefault(k, {})
        e[d] = e.get(d, 0) + n
    out = []
    for g, (n, nguoi) in tong.items():
        if n < 1:
            continue
        ks = {k: ds for k, ds in khoa.get(g, {}).items() if sum(ds.values()) >= KHOA_MIN_LUOT}
        items = sorted(((k, d, c) for k, ds in ks.items() for d, c in ds.items()), key=lambda x: (x[0], -x[2], x[1]))
        out.append({"nha_may": g[0], "ma_man_hinh": g[1], "ten_menu_en": menu.get(g[1], ""),
                    "trong_menu": "Y" if g[1] in menu else "N", "method": g[2], "api": g[3],
                    "tham_so": ";".join("%s=%s:%d" % x for x in items), "so_luot": n, "so_nguoi": nguoi})
    mo_coi = sum(1 for g in khoa if g not in tong)
    if bo or mo_coi:
        log.warning("gop: bo %d dong SQL sai dang/khoa la, %d nhom khoa khong co dong tong", bo, mo_coi)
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


def la_api_sach(a: str) -> bool:
    return len(a) <= URL_MAX and all(la_doan(s) for s in a.split("/"))


def kiem_dong(r: dict, i: int) -> list:
    e = []
    if r.get("nha_may") not in FACTORIES:
        e.append("dong %d: nha_may la" % i)
    p = r.get("ma_man_hinh", "")
    if p != PAGE_LA and not re.fullmatch(PAGE, p):
        e.append("dong %d: ma_man_hinh la" % i)
    m = r.get("method", "")
    if m != METHOD_LA and not re.fullmatch(METHOD, m):
        e.append("dong %d: method la" % i)
    if not la_api_sach(r.get("api", "")):
        e.append("dong %d: api co doan khong phai ten (gia tri?)" % i)
    if r.get("trong_menu") not in ("Y", "N"):
        e.append("dong %d: trong_menu phai Y/N" % i)
    ten = r.get("ten_menu_en", "")
    if len(ten) > 300 or any(not c.isprintable() for c in ten):
        e.append("dong %d: ten_menu_en qua dai / co ky tu dieu khien" % i)
    ts = r.get("tham_so", "")
    for it in (ts.split(";") if ts else []):
        m2 = re.fullmatch(r"(.+)=([a-z_]+):([0-9]{1,12})", it)
        if not m2 or not khoa_hop_le(m2.group(1)) or m2.group(2) not in DANG:
            e.append("dong %d: tham_so sai dang ten=dang:luot (%d ky tu)" % (i, len(it)))
    if not re.fullmatch(r"[1-9][0-9]{0,12}", r.get("so_luot", "")):
        e.append("dong %d: so_luot phai nguyen >= 1" % i)
    if not re.fullmatch(r"[0-9]{1,12}", r.get("so_nguoi", "")):
        e.append("dong %d: so_nguoi phai nguyen >= 0" % i)
    return e


def kiem_file(path: str) -> tuple:
    """(loi, dong). Khong doc duoc -> (loi, None). Thong bao loi chi neu so dong / cot, khong chep noi dung o."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            text = f.read()
        raw = list(csv.reader(io.StringIO(text, newline="")))
    except (OSError, UnicodeError, csv.Error) as e:
        return ["khong doc duoc %s: %s" % (path, type(e).__name__)], None
    if not raw or raw[0] != COLUMNS:
        return ["header phai la %s" % ",".join(COLUMNS)], []
    errs = ["file co dau hieu gia tri %r" % x for x in _DAU_GIA_TRI if x in text]
    rows, seen = [], set()
    for i, r in enumerate(raw[1:], 2):
        if len(r) != len(COLUMNS):
            errs.append("dong %d: %d cot" % (i, len(r)))
            continue
        d = {c: mo_o(v) for c, v in zip(COLUMNS, r)}
        errs += kiem_dong(d, i)
        g = (d["nha_may"], d["ma_man_hinh"], d["method"], d["api"])
        if g in seen:
            errs.append("dong %d: trung (nha_may, ma_man_hinh, method, api)" % i)
        seen.add(g)
        rows.append(d)
    return errs, rows


# --------------------------------------------------------------------------------------------------- doc raw
def doc_raw(raw_dbs: dict) -> list:
    """{nha may: ten DB raw} -> dong SQL kem fac. Role chu kho (sun_reader khong doc duoc public cua raw), READ ONLY."""
    from app.dw import load_raw as lr
    out = []
    for fac, db in raw_dbs.items():
        m = re.fullmatch(r"raw_[a-z]+_(\d{4})(\d{2})(\d{2})", db or "")
        if not m:
            raise ValueError("ten DB raw la: %r" % db)
        # moc = ngay ban sao (ten DB): khong max() tren bang, do them mot lan quet 12 trieu dong
        args = lr._exec_prefix() + ["psql", "-U", lr._pg_user(), "-d", db, "-X", "-q", "-A", "-t", "-v",
                                    "ON_ERROR_STOP=1", "-f", "-"]
        p = subprocess.run(args, input=sql_danh_muc("%s-%s-%s" % m.groups()), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=TIMEOUT + 60)
        if p.returncode != 0:
            # stderr cua psql co the trich dong loi (gia tri) -> chi ghi ma thoat + 200 ky tu cuoi da bo '@'/'?'
            tail = re.sub(r"[@?=&]", "_", (p.stderr or "").strip()[-200:])
            raise RuntimeError("doc %s thoat %d: %s" % (db, p.returncode, tail))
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
        if fac not in FACTORIES or not db or fac in out:
            raise ValueError("--raw: can FAC01=raw_tms_YYYYMMDD,DJVN1=raw_djvn_YYYYMMDD (khong lap nha may)")
        out[fac] = db
    return out


def raw_mac_dinh() -> dict:
    from app.dw import load_raw as lr
    names = lr.list_dbs()
    out = {}
    for fac, src in (("FAC01", "tms"), ("DJVN1", "djvn")):
        db = lr.newest_db(names, src)
        if db:
            out[fac] = db
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--xuat", metavar="CSV")
    g.add_argument("--kiem", metavar="CSV")
    ap.add_argument("--menu", metavar="CSV", help="kem --xuat: cay menu key,type,label,path")
    ap.add_argument("--raw", metavar="FAC01=raw_tms_YYYYMMDD,DJVN1=raw_djvn_YYYYMMDD")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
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
        rows = gop(doc_raw(raw_dbs), menu)
        errs = [e for i, r in enumerate(rows, 2)
                for e in kiem_dong({c: str(r.get(c, "")) for c in COLUMNS}, i)]
        if errs:
            for e in errs[:50]:
                log.error(e)
            return 1
        ghi_csv(rows, a.xuat)
        log.info("ghi %d dong (%d ngoai menu) -> %s", len(rows), sum(r["trong_menu"] == "N" for r in rows), a.xuat)
        path = a.xuat
    else:
        path = a.kiem
    errs, rows = kiem_file(path)
    for e in errs[:50]:
        log.error(e)
    log.info("kiem %s: %d dong, %d loi", path, len(rows or []), len(errs))
    return 1 if errs or rows is None else 0


if __name__ == "__main__":
    sys.exit(main())
