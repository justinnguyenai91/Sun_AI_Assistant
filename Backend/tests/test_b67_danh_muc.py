# -*- coding: utf-8 -*-
"""Kiem thu B67 — danh muc man hinh -> API -> ten tham so (app/dw/danh_muc_man_hinh.py) tren du lieu GIA.
Khong Postgres / MES / Groq: SQL kiem qua chuoi, duong du lieu chay qua tach()/gop_tho() (ban Python cua cung luat).

Chay:  python tests/test_b67_danh_muc.py      (tu thu muc Backend)
"""
import csv
import importlib.util
import io
import logging
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import danh_muc_man_hinh as dm  # noqa: E402

# co handler -> logging.lastResort khong in WARNING ra stderr, main() basicConfig thanh no-op
logging.getLogger().addHandler(logging.NullHandler())

SRC = dm.__file__

# Gia tri nhay cam — khong mot chuoi nao duoc xuat hien trong file ra / log
TOKEN = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ0dWFuIn0.c2lnbmF0dXJl"
EMAIL = "tuan.nguyen@dongjin.vn"
MAT_KHAU = "Matkhau#2026xyz"
SERIAL = "SN99887766"
MA_MAY = "TMS-029-0001"
UNI = "Khách hàng bí mật"
UUID = "3f2b8c1e-9a4d-4e7b-8c2f-1a2b3c4d5e6f"
NHAY = [TOKEN, "eyJ", EMAIL, "tuan.nguyen", "dongjin.vn", MAT_KHAU, "Matkhau", SERIAL, MA_MAY, UNI, "Khách",
        "Kh%C3%A1ch", UUID, "3f2b8c1e", "10.0.0.5", "mes.local", "Bearer", "a%2Cb", "%40", "998877", "secret-sess",
        "chuoi-bi-mat"]

MENU_CSV = "\n".join([
    "root,ROOT,,",
    "menu.prod,MENU,PRODUCTION,",
    "menu.raw,MENU,PRODUCTION > Equipment Raw Datas,/pages/PP04070202",
    "menu.prod.result,MENU,PRODUCTION > Production Result,/pages/PP02030101/FAC01",
    "menu.def.a,TAB,QUALITY > Defect > Tab A,/pages/PP03020304",
    "menu.def.b,TAB,QUALITY > Defect > Tab B,/pages/PP03020304",
    "menu.dup.tab,TAB,DUP > Tab truoc,/pages/MD01010101",
    "menu.dup.menu,MENU,DUP > Menu,/pages/MD01010101",
    "menu.dup.menu2,MENU,DUP > Menu thu hai,/pages/MD01010101",
    "menu.thieu,MENU,Thieu cot",
    "menu.tab,TAB,\tSYSTEM > UI Access\t,/pages/SY01010101",
    "menu.la,MENU,La,/khong-phai-pages/XX",
])

U = "http://10.0.0.5:8080"
RAW = [
    # (page, method, url, param, user)
    ("PP04070202", "GET", U + "/api/equipment-raw-data/search-v2?equipCode=" + MA_MAY + "&parameter=a%2Cb"
     "&serialNo=" + SERIAL + "&modelCode=10101-RA1&from=2026-10-01&to=2026-10-02T00%3A00&access_token=" + TOKEN,
     None, EMAIL),
    ("PP04070202", "get", "https://mes.local/api/equipment-raw-data/search-v2?equipCode=TMS-030-0002&from=2026-09-01"
     "&to=2026-09-02&parameter=x&serialNo=S2&modelCode=M1#token=" + TOKEN, "", "b@x.vn"),
    ("PP02030101", "POST", "/api/production/search-v2", '{"from": "2026-10-01", "to": "2026-10-01 07:00:00", '
     '"password": "' + MAT_KHAU + '", "email": "' + EMAIL + '", "lineCodes": ["CA01"], "page": 1, '
     '"active": true, "filter": {"x": 1}, "note": "' + UNI + '", "TMS-029-0001": "x", "12345": 1}', EMAIL),
    ("PP02030101", "POST", "/api/production/search-v2", '{"from": "2026-09-01", "to": "2026-09-02", "password": '
     '"' + MAT_KHAU + '2", "email": "z@y.vn", "lineCodes": [], "page": 2, "active": false, "filter": {}, '
     '"note": "' + UNI + '", "TMS-029-0001": "y", "12345": 2}', "c@x.vn"),
    ("PP03020304", "GET", "/api/process-defect/search-v2?from=2026-10-01&to=2026-10-02&token=" + TOKEN
     + "&keyword=Kh%C3%A1ch%40x&" + "a" * 50 + "=1", "lineCode=CA01&secret=" + MAT_KHAU + "&x%40y=1", EMAIL),
    ("PP03020304", "GET", "/api/process-defect/search-v2?from=2026-09-01&to=2026-09-02&token=secret-sess"
     "&keyword=abc&" + "a" * 50 + "=2", "lineCode=CA02&secret=chuoi-bi-mat&x%40y=2", EMAIL),
    # path chua id / uuid / email / ma -> {x}
    ("MD01010101", "DELETE", "/api/material/" + UUID, None, EMAIL),
    ("MD01010101", "DELETE", "/api/material/998877", None, EMAIL),
    ("MD01010101", "GET", "/api/user/" + EMAIL + "/profile", None, EMAIL),
    ("MD01010101", "GET", "/api/equipment/" + MA_MAY + "/detail;jsessionid=secret-sess", None, EMAIL),
    ("MD01010101", "GET", "/api/khách/x", None, EMAIL),
    # URL / JSON hong, rong
    ("ZZ09090909", "GET", "", None, EMAIL),
    ("ZZ09090909", "GET", "?", "", EMAIL),
    ("ZZ09090909", "GET", None, "{hong: " + MAT_KHAU, EMAIL),
    ("ZZ09090909", "GET", None, "{hong: " + MAT_KHAU, EMAIL),
    ("ZZ09090909", "GET", None, '{"v": NaN}', EMAIL),
    ("ZZ09090909", "POST", "/api/big", '{"x": "' + "y" * (dm.PARAM_MAX + 10) + '"}', EMAIL),
    ("ZZ09090909", "POST", "/api/big", "[" + "1," * 3000 + "1]", EMAIL),
    ("ZZ09090909", "POST", "/api/arr", '[{"secret": "' + MAT_KHAU + '"}]', EMAIL),
    ("", "GET", "/api/khong-trang?token=" + TOKEN, None, EMAIL),
    (None, "GET", "/api/khong-trang", None, EMAIL),
]


def chay(mod, in_ra=True) -> tuple:
    """Chay moi kiem tra tren mot ban module (that hoac dot bien). Tra (so loi, so ca)."""
    st = {"f": 0, "n": 0}

    def check(name, cond):
        st["n"] += 1
        if not cond:
            st["f"] += 1
            if in_ra:
                print("SAI ", name)

    t = tempfile.mkdtemp(prefix="sun_b67_test_")
    try:
        # ---------------------------------------------------------------- 1. menu
        mp = os.path.join(t, "menu.csv")
        with open(mp, "w", encoding="utf-8-sig") as f:
            f.write(MENU_CSV)
        menu = mod.doc_menu(mp)
        check("menu PP04070202", menu.get("PP04070202") == "PRODUCTION > Equipment Raw Datas")
        check("menu /pages/<ma>/FAC01 -> ma", menu.get("PP02030101") == "PRODUCTION > Production Result")
        check("menu chi TAB -> TAB dau", menu.get("PP03020304") == "QUALITY > Defect > Tab A")
        check("menu trung MENU+TAB -> MENU dau", menu.get("MD01010101") == "DUP > Menu")
        check("menu nhan bo tab/khoang dau cuoi", menu.get("SY01010101") == "SYSTEM > UI Access")
        check("menu bo dong thieu cot / khong /pages", len(menu) == 5)

        # ---------------------------------------------------------------- 2. luat tung request
        api, ks = mod.tach(U + "/api/v1/equipment-raw-data/search-v2?equipCode=" + MA_MAY + "&from=2026-10-01", None)
        check("bo scheme+host, giu search-v2 / v1", api == "/api/v1/equipment-raw-data/search-v2")
        check("dang ma / ngay", ("equipCode", "ma") in ks and ("from", "ngay") in ks)
        check("uuid -> {x}", mod.chuan_api("/api/material/" + UUID) == "/api/material/{x}")
        check("so -> {x}", mod.chuan_api("/api/material/998877/") == "/api/material/{x}/")
        check("email -> {x}", mod.chuan_api("/api/user/" + EMAIL + "/profile") == "/api/user/{x}/profile")
        check("ma may -> {x}", mod.chuan_api("/api/equipment/" + MA_MAY) == "/api/equipment/{x}")
        check("%xx / ; / Unicode / toan kho -> {x}", all(mod.chuan_api("/api/" + s) == "/api/{x}" for s in (
            "a%2Fb", "detail;jsessionid=1", "khách", "ａpi", "api​", "api\x00", "API", "..", "%2e",
            "a b", "v123", "-a", "a--b", "a-")))
        check("url rong / ? / None", mod.chuan_api("") == "" and mod.chuan_api("?") == "" and mod.chuan_api(None) == "")
        check("fragment bo", mod.chuan_api("/api/x#/" + TOKEN) == "/api/x")
        check("userinfo trong host bo", mod.chuan_api("http://u:p4ss@h/api/x") == "/api/x"
              and MAT_KHAU[:7] not in mod.chuan_api("http://u:" + MAT_KHAU + "@h/api/x"))
        check("ReDoS doan dai", mod.chuan_api("/" + "a-" * 900 + "!") == "/{x}"
              and mod.chuan_api("/" + "a" * 1500 + "-") == "/{x}")
        check("dang chuoi", [mod.dang_chuoi(v) for v in ("", "2026-10-01", "2026-10-01T07:00", "2026-10-01+07%3A00",
                                                         "-1.5", "TRUE", "a,b", "x%2Cy", "TMS-029-0001", "abc",
                                                         "2026-10-01x", "1e5", "NaN")]
              == ["rong", "ngay", "ngay_gio", "ngay_gio", "so", "co_khong", "danh_sach", "danh_sach", "ma", "chuoi",
                  "chuoi", "chuoi", "chuoi"])
        _, ks = mod.tach(None, '{"a": null, "b": 1.5, "c": false, "d": [1], "e": {}, "f": "2026-01-01"}')
        check("dang json", ks == [("a", "rong"), ("b", "so"), ("c", "co_khong"), ("d", "danh_sach"),
                                  ("e", "doi_tuong"), ("f", "ngay")])
        check("json hong / NaN -> (param_hong)", mod.tach(None, "{x")[1] == [("(param_hong)", "chuoi")]
              and mod.tach(None, '{"v": NaN}')[1] == [("(param_hong)", "chuoi")])
        check("param qua dai", mod.tach(None, "a=" + "1" * dm.PARAM_MAX)[1] == [("(param_qua_dai)", "chuoi")])
        check("param rong / mang", mod.tach(None, "")[1] == [] and mod.tach(None, "[1,2]")[1] == [])
        check("khoa la bi bo o tach", mod.tach("/x?TMS-029-0001=1&12345=2&ABC=3&a%40b=4&" + "k" * 42 + "=5", None)[1]
              == [])
        check("khoa hop le", all(mod.khoa_hop_le(k) for k in ("from", "equipCode", "serialNo", "page.size", "_q",
                                                             "(param_hong)")))
        check("khoa khong hop le", not any(mod.khoa_hop_le(k) for k in (
            "TMS-029-0001", "12345", "ABC", "a@b", "x y", "k" * 42, "", None, "(khac)", "abá", "a\n")))

        # ---------------------------------------------------------------- 3. gop + file ra
        rows = mod.gop_tho(RAW)
        for r in rows:
            r["fac"] = "FAC01"
        # khoa / dang / dem bi cai (SQL sai, VALUES gia): lop gop phai bo
        rows += [
            {"fac": "FAC01", "page": "PP04070202", "method": "GET", "api": "/api/equipment-raw-data/search-v2",
             "khoa": MA_MAY, "dang": "ma", "n": 9, "so_nguoi": None},
            {"fac": "FAC01", "page": "PP04070202", "method": "GET", "api": "/api/equipment-raw-data/search-v2",
             "khoa": TOKEN, "dang": "chuoi", "n": 9, "so_nguoi": None},
            {"fac": "FAC01", "page": "PP04070202", "method": "GET", "api": "/api/equipment-raw-data/search-v2",
             "khoa": "from", "dang": SERIAL, "n": 9, "so_nguoi": None},
            {"fac": "FAC01", "page": "PP04070202", "method": "GET", "api": "/api/equipment-raw-data/search-v2",
             "khoa": "from", "dang": "ngay", "n": True, "so_nguoi": None},
            {"fac": "DJVN1", "page": "PP04070202", "method": "GET", "api": "/api/equipment/" + MA_MAY + "/" + UUID,
             "khoa": None, "dang": None, "n": 4, "so_nguoi": 2},
            {"fac": "DJVN1", "page": "PP04070202", "method": "GET", "api": "/api/equipment/" + SERIAL + "/" + EMAIL,
             "khoa": None, "dang": None, "n": 3, "so_nguoi": 3},
            {"fac": "DJVN1", "page": EMAIL, "method": "GET; DROP", "api": "/api/u/" + EMAIL, "khoa": None,
             "dang": None, "n": 1, "so_nguoi": 1},
            {"fac": "TEST", "page": "PP04070202", "method": "GET", "api": "/api/" + UNI, "khoa": None, "dang": None,
             "n": 5, "so_nguoi": 1},
            {"fac": "DJVN1", "page": "PP09", "method": "GET", "api": "/api/x", "khoa": None, "dang": None, "n": -1,
             "so_nguoi": 1},
        ]
        out = mod.gop(rows, menu)
        by = {(r["nha_may"], r["ma_man_hinh"], r["method"], r["api"]): r for r in out}
        raw_r = by.get(("FAC01", "PP04070202", "GET", "/api/equipment-raw-data/search-v2"))
        check("PP04070202 -> equipment-raw-data/search-v2", raw_r is not None)
        ts = raw_r["tham_so"] if raw_r else ""
        names = {x.split("=")[0] for x in ts.split(";") if x}
        check("PP04070202 du 6 tham so", {"equipCode", "parameter", "serialNo", "modelCode", "from", "to"} <= names)
        check("method get -> GET, gop 2 luot, 2 nguoi", raw_r and raw_r["so_luot"] == 2 and raw_r["so_nguoi"] == 2)
        check("from=ngay:2", "from=ngay:2" in ts)
        check("to hai dang", "to=ngay:1" in ts and "to=ngay_gio:1" in ts)
        check("khoa 1 luot bo (access_token, khoa fragment)", "access_token" not in ts and "token" not in names)
        check("khoa / dang / dem cai bi bo", MA_MAY not in ts and SERIAL not in ts and "from=ngay:2" in ts)
        pr = by.get(("FAC01", "PP02030101", "POST", "/api/production/search-v2"))
        pts = pr["tham_so"] if pr else ""
        check("PP02030101 -> production/search-v2", pr is not None and pr["trong_menu"] == "Y")
        check("json: ten tham so giu, gia tri khong", all(x in pts for x in (
            "from=ngay:2", "to=ngay:1", "to=ngay_gio:1", "password=chuoi:2", "email=chuoi:2", "lineCodes=danh_sach:2",
            "page=so:2", "active=co_khong:2", "filter=doi_tuong:2", "note=chuoi:2")))
        check("json: khoa ma / so bo", "TMS-029" not in pts and "12345" not in pts)
        dr = by.get(("FAC01", "PP03020304", "GET", "/api/process-defect/search-v2"))
        dts = dr["tham_so"] if dr else ""
        check("PP03020304 -> process-defect/search-v2, query + i_param query", all(x in dts for x in (
            "from=ngay:2", "token=chuoi:2", "keyword=chuoi:2", "lineCode=ma:2", "secret=chuoi:2")))
        check("khoa > 40 / %40 bo", "aaaa" not in dts and "x%40y" not in dts)
        check("{x} gop uuid + so", by.get(("FAC01", "MD01010101", "DELETE", "/api/material/{x}"), {}).get("so_luot")
              == 2)
        check("{x} email / ma / ;", ("FAC01", "MD01010101", "GET", "/api/user/{x}/profile") in by
              and ("FAC01", "MD01010101", "GET", "/api/equipment/{x}/{x}") in by
              and ("FAC01", "MD01010101", "GET", "/api/{x}/x") in by)
        check("gop chay lai {x} tren api SQL", by.get(("DJVN1", "PP04070202", "GET", "/api/equipment/{x}/{x}"), {})
              .get("so_luot") == 7 and by[("DJVN1", "PP04070202", "GET", "/api/equipment/{x}/{x}")]["so_nguoi"] == 3)
        check("page / method la", ("DJVN1", dm.PAGE_LA, dm.METHOD_LA, "/api/u/{x}") in by)
        check("nha may la / dem am bo", not any(r["nha_may"] == "TEST" for r in out)
              and ("DJVN1", "PP09", "GET", "/api/x") not in by)
        zr = by.get(("FAC01", "ZZ09090909", "GET", ""), {})
        check("url rong/? va json hong", zr.get("so_luot") == 5 and "(param_hong)=chuoi:3" in zr.get("tham_so", ""))
        big = by.get(("FAC01", "ZZ09090909", "POST", "/api/big"), {})
        check("param qua dai (json + mang dai)", big.get("so_luot") == 2 and big.get("tham_so") == "(param_qua_dai)=chuoi:2")
        arr = by.get(("FAC01", "ZZ09090909", "POST", "/api/arr"), {})
        check("i_param mang: khong khoa, khoa 1 luot bo", arr.get("so_luot") == 1 and arr.get("tham_so") == "")
        check("page ngoai menu -> trong_menu N", zr.get("trong_menu") == "N" and zr.get("ten_menu_en") == "")
        check("page rong / None bo", not any("khong-trang" in r["api"] for r in out))
        check("xep so_luot giam trong nha may", [r["so_luot"] for r in out if r["nha_may"] == "FAC01"]
              == sorted((r["so_luot"] for r in out if r["nha_may"] == "FAC01"), reverse=True))

        op = os.path.join(t, "ra.csv")
        mod.ghi_csv(out, op)
        txt = open(op, encoding="utf-8-sig").read()
        lo = [s for s in NHAY if s in txt]
        check("file ra khong chua gia tri nhay cam %s" % lo, not lo)
        check("file ra khong co @ / :// / %", not any(x in txt for x in ("@", "://", "%")))
        errs, back = mod.kiem_file(op)
        check("--kiem file vua ghi sach %s" % errs[:3], errs == [] and back is not None and len(back) == len(out))

        # ---------------------------------------------------------------- 4. --kiem tu choi file bi cai gia tri
        good = [dict(r) for r in out]

        def cai(fn, ten):
            rr = [dict(r) for r in good]
            fn(rr)
            p = os.path.join(t, "cai.csv")
            mod.ghi_csv(rr, p)
            e, _ = mod.kiem_file(p)
            check("--kiem tu choi: %s" % ten, len(e) > 0)
            return e

        cai(lambda rr: rr[0].update(tham_so="token=" + TOKEN[:10] + ":3"), "gia tri o tham_so")
        cai(lambda rr: rr[0].update(tham_so="TMS-029-0001=ma:3"), "khoa la")
        cai(lambda rr: rr[0].update(api="/api/equipment/" + MA_MAY), "ma trong api")
        cai(lambda rr: rr[0].update(api="/api/user/x.y"), "doan co dau cham")
        cai(lambda rr: rr[0].update(ten_menu_en=EMAIL), "email o ten menu")
        cai(lambda rr: rr[0].update(ten_menu_en="a\x00b"), "Cc o ten menu")
        cai(lambda rr: rr[0].update(nha_may="TEST"), "nha may")
        cai(lambda rr: rr[0].update(trong_menu="Yes"), "trong_menu")
        cai(lambda rr: rr[0].update(so_luot="0"), "so_luot 0")
        cai(lambda rr: rr[0].update(so_nguoi="-1"), "so_nguoi am")
        cai(lambda rr: rr.append(dict(rr[0])), "dong trung")
        cai(lambda rr: rr[0].update(api="/api/ａ"), "Unicode trong api")
        e = cai(lambda rr: rr[0].update(tham_so="from=ngay:2;" + EMAIL + "=chuoi:2"), "email lam khoa")
        check("loi --kiem khong chep gia tri", not any(EMAIL in x or "tuan" in x for x in e))
        for bad, ten in (("", "file rong"), ("a,b\n", "header sai"), ("\xff\xfe", "khong phai utf-8")):
            p = os.path.join(t, "hong.csv")
            with open(p, "wb") as f:
                f.write(bad.encode("latin-1"))
            e2, _ = mod.kiem_file(p)
            check("--kiem tu choi %s" % ten, len(e2) > 0)
        e3, r3 = mod.kiem_file(os.path.join(t, "khong-co.csv"))
        check("--kiem file khong co -> loi, None", e3 and r3 is None)
        # CSV injection: o bat dau = + - @ duoc boc, doc lai dung
        inj = [dict(good[0], ten_menu_en=s) for s in ("=1+1", "+x", "-x", "'x")]
        for i, r in enumerate(inj):
            r["api"] = "/api/inj" + "abcd"[i]
        p = os.path.join(t, "inj.csv")
        mod.ghi_csv(inj, p)
        with open(p, encoding="utf-8-sig", newline="") as f:
            cells = [r[2] for r in list(csv.reader(f))[1:]]
        check("CSV injection boc '", all(c.startswith("'") for c in cells))
        e4, r4 = mod.kiem_file(p)
        check("CSV injection doc lai dung", e4 == [] and [r["ten_menu_en"] for r in r4] == ["=1+1", "+x", "-x", "'x"])

        # ---------------------------------------------------------------- 5. SQL (chuoi)
        s = mod.sql_danh_muc("2026-10-01")
        low = s.lower()
        check("sql read only + rollback", s.startswith("BEGIN READ ONLY;") and s.rstrip().endswith("ROLLBACK;"))
        check("sql timeout 1200", "statement_timeout = '1200s'" in s)
        check("sql moc 365 ngay", "DATE '2026-10-01' - 365" in s)
        check("sql khong cot cam", not any(c in low for c in ("remote", "additional", "mac", "i_description",
                                                             "i_request_id", "select *", "u.*")))
        check("sql i_user_id chi count(DISTINCT)", low.count("i_user_id") == low.count("count(distinct i_user_id)") == 1)
        check("sql khong tra gia tri: ket qua chi 7 cot dem", re.search(
            r"SELECT page, method, api, NULL::text AS khoa, NULL::text AS dang, n, so_nguoi FROM tong", s)
            and "SELECT page, method, api, k, d, count(*), NULL::bigint FROM kv" in s
            and "m[2] AS" not in s and "j.value AS" not in s and "AS p\n" not in s.split("SELECT coalesce")[1])
        check("sql gop trong DB", "group by 1, 2, 3, 4, 5" in low and "group by 1, 2, 3)" in low)
        check("sql cung regex doan / khoa voi Python", dm.SEG in s and dm.KEY in s)
        check("sql gioi han do dai", "length(i_param) <= %d" % dm.PARAM_MAX in s and "left(coalesce(i_url" in s)
        check("sql json kiem pg_input_is_valid", "pg_input_is_valid(src.p, 'jsonb')" in s)
        check("sql khong co ; giua cau", s.count(";") == 4)
        check("sql khong byte dieu khien", not any(ord(c) < 32 and c != "\n" for c in s))
        for bad in ("2026-10-01'; DROP", "", None, "01/10/2026"):
            try:
                mod.sql_danh_muc(bad)
                check("moc la phai ValueError %r" % bad, False)
            except ValueError:
                pass
        check("rel thay duoc", "FROM (VALUES (1)) v(x) WHERE" in mod.sql_danh_muc("2026-10-01", "(VALUES (1)) v(x)"))

        # ---------------------------------------------------------------- 6. main --xuat (doc_raw gia) + log
        cu = mod.doc_raw
        da_goi = {}

        def raw_gia(dbs):
            da_goi.update(dbs)
            rr = mod.gop_tho(RAW)
            for r in rr:
                r["fac"] = "FAC01"
            return rr

        buf = io.StringIO()
        h = logging.StreamHandler(buf)
        lg = logging.getLogger()
        lg.addHandler(h)
        lv = lg.level
        lg.setLevel(logging.DEBUG)
        try:
            mod.doc_raw = raw_gia
            xp = os.path.join(t, "xuat.csv")
            rc = mod.main(["--xuat", xp, "--menu", mp, "--raw", "FAC01=raw_tms_20261001,DJVN1=raw_djvn_20261001"])
            check("main --xuat rc 0", rc == 0 and os.path.exists(xp))
            check("main dung DB --raw", da_goi == {"FAC01": "raw_tms_20261001", "DJVN1": "raw_djvn_20261001"})
            check("main --kiem rc 0", mod.main(["--kiem", xp]) == 0)
            check("main --raw sai -> 2", mod.main(["--xuat", xp, "--menu", mp, "--raw", "FAC01=a,FAC01=b"]) == 2)
            check("main menu khong co -> 2", mod.main(["--xuat", xp, "--menu", os.path.join(t, "khong.csv"),
                                                       "--raw", "FAC01=raw_tms_20261001"]) == 2)
            mod.ghi_csv([dict(good[0], tham_so="pw=" + MAT_KHAU + ":2")], os.path.join(t, "cai2.csv"))
            check("main --kiem file cai -> 1", mod.main(["--kiem", os.path.join(t, "cai2.csv")]) == 1)
        finally:
            mod.doc_raw = cu
            lg.removeHandler(h)
            lg.setLevel(lv)
        logtxt = buf.getvalue()
        lo = [x for x in NHAY if x in logtxt]
        check("log khong chua gia tri nhay cam %s" % lo, not lo)
        xt = open(os.path.join(t, "xuat.csv"), encoding="utf-8-sig").read() if os.path.exists(xp) else ""
        check("file --xuat khong chua gia tri", xt and not any(x in xt for x in NHAY))
        try:
            mod.doc_raw({"FAC01": "raw_tms_2026; rm"})
            check("doc_raw ten DB la phai ValueError", False)
        except ValueError:
            pass
    finally:
        shutil.rmtree(t)
    return st["f"], st["n"]


def dot_bien(ten, cu, moi) -> int:
    """Nap ban sao module da sua mot cho (trong mkdtemp) va chay lai bo kiem; tra so loi (phai > 0)."""
    src = open(SRC, encoding="utf-8").read()
    if src.count(cu) != 1:
        print("SAI  dot bien %s: khong tim thay dung 1 cho de sua" % ten)
        return -1
    d = tempfile.mkdtemp(prefix="sun_b67_db_")
    try:
        p = os.path.join(d, "dm_dot_bien.py")
        with open(p, "w", encoding="utf-8") as f:
            f.write(src.replace(cu, moi))
        spec = importlib.util.spec_from_file_location("dm_dot_bien_%d" % abs(hash(ten)), p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        lg = logging.getLogger()
        lv = lg.level
        try:
            f_, _ = chay(m, in_ra=False)
        except Exception:  # dot bien lam vo code cung la "test bat duoc"
            f_ = 1
        lg.setLevel(lv)
        return f_
    finally:
        shutil.rmtree(d)


fails, n = chay(dm)
DOT_BIEN = [
    ("bo loc khoa o gop", "        if not khoa_hop_le(k) or d not in DANG:", "        if d not in DANG:"),
    ("bo thay {x}", "s if s == \"\" or re.fullmatch(\"(?:%s)\" % SEG, s) else \"{x}\" for s in u.split", "s for s in u.split"),
    ("bo kiem_file", "        errs += kiem_dong(d, i)\n", "        pass\n"),
    ("bo loc khoa o tach (_qs)", "if re.fullmatch(KEY, m.group(1)) and re.search(\"[a-z]\", m.group(1))]", "]"),
    ("bo nguong 2 luot", "if sum(ds.values()) >= KHOA_MIN_LUOT}", "}"),
    ("bo dau hieu gia tri toan van", "errs = [\"file co dau hieu gia tri %r\" % x for x in _DAU_GIA_TRI if x in text]",
     "errs = []"),
]
for ten, cu, moi in DOT_BIEN:
    n += 1
    k = dot_bien(ten, cu, moi)
    if k <= 0:
        fails += 1
        print("SAI  dot bien '%s' khong lam test HONG (%d loi)" % (ten, k))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
