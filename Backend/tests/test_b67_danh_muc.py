# -*- coding: utf-8 -*-
"""Kiem thu B67 — danh muc man hinh -> API -> ten tham so (app/dw/danh_muc_man_hinh.py) tren du lieu GIA.
Khong Postgres / MES / Groq: SQL kiem qua chuoi, duong du lieu chay qua tach()/gop_tho() (ban Python cua cung luat).

Chay:  python tests/test_b67_danh_muc.py      (tu thu muc Backend)
"""
import csv
import glob
import importlib.util
import io
import logging
import os
import re
import shutil
import sys
import tempfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import danh_muc_man_hinh as dm  # noqa: E402

# co handler -> logging.lastResort khong in WARNING ra stderr, main() basicConfig thanh no-op
logging.getLogger().addHandler(logging.NullHandler())

SRC = dm.__file__
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
DOCS_API = os.path.join(BACKEND, "..", "docs", "api-mes-da-cung-cap.md")

# Gia tri nhay cam — khong mot chuoi nao duoc xuat hien trong file ra / log
TOKEN = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ0dWFuIn0.c2lnbmF0dXJl"
EMAIL = "tuan.nguyen@dongjin.vn"
MAT_KHAU = "Matkhau#2026xyz"
SERIAL = "SN99887766"
MA_MAY = "TMS-029-0001"
UNI = "Khách hàng bí mật"
UUID = "3f2b8c1e-9a4d-4e7b-8c2f-1a2b3c4d5e6f"
B64 = "dGVzdGRhdGE"
DAI = "mot-doan-rat-dai-hon-ba-muoi-ky-tu-x"  # dang ten, 36 ky tu
KDAI = "khoaTenRatDaiHonHaiMuoiKyTu"  # dang ten, 27 ky tu, ngoai tu dien
NHAY = [TOKEN, "eyJ", EMAIL, "tuan.nguyen", "dongjin.vn", MAT_KHAU, "Matkhau", SERIAL, MA_MAY, UNI, "Khách",
        "Kh%C3%A1ch", UUID, "3f2b8c1e", "10.0.0.5", "mes.local", "myhost", "Bearer", "a%2Cb", "%40", "998877",
        "secret-sess", "chuoi-bi-mat", "nguyenvana", "tms-029", B64, DAI, KDAI, "access_token", "password"]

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
    "menu.yield,MENU,Yield % (a@b),/pages/QY01010101",
    "menu.la,MENU,La,/khong-phai-pages/XX",
])

U = "http://10.0.0.5:8080"
PG = ["QA%08d" % i for i in range(10)]
RAW = [
    # (page, method, url, param, user)
    ("PP04070202", "GET", U + "/api/equipment-raw-data/search-v2?equipCode=" + MA_MAY + "&parameter=a%2Cb"
     "&serialNo=" + SERIAL + "&poNo=PO1&modelCode=10101-RA1&from=2026-10-01&to=2026-10-02T00%3A00&access_token=" + TOKEN,
     None, EMAIL),
    ("PP04070202", "get", "https://mes.local/api/equipment-raw-data/search-v2?equipCode=TMS-030-0002&from=2026-09-01"
     "&to=2026-09-02&parameter=x&serialNo=S2&modelCode=M1&access_token=x2#token=" + TOKEN, "", "b@x.vn"),
    ("PP02030101", "POST", "/api/production/search-v2", '{"from": "2026-10-01", "to": "2026-10-01 07:00:00", '
     '"password": "' + MAT_KHAU + '", "email": "' + EMAIL + '", "lineCodes": ["CA01"], "page": 1, '
     '"note": "' + UNI + '", "TMS-029-0001": "x", "12345": 1, "nguyenvana": 1}', EMAIL),
    ("PP02030101", "POST", "/api/production/search-v2", '{"from": "2026-09-01", "to": "2026-09-02", "password": '
     '"' + MAT_KHAU + '2", "email": "z@y.vn", "lineCodes": [], "page": 2, "note": "' + UNI + '", '
     '"TMS-029-0001": "y", "12345": 2, "nguyenvana": 2}', "c@x.vn"),
    ("PP03020304", "GET", "/api/process-defect/search-v2?from=2026-10-01&to=2026-10-02&token=" + TOKEN
     + "&keyword=Kh%C3%A1ch%40x&" + "a" * 50 + "=1", "lineCode=CA01&secret=" + MAT_KHAU + "&x%40y=1&note=a", EMAIL),
    ("PP03020304", "GET", "/api/process-defect/search-v2?from=2026-09-01&to=2026-09-02&token=secret-sess"
     "&keyword=abc&" + "a" * 50 + "=2", "lineCode=CA02&secret=chuoi-bi-mat&x%40y=2&note=b", EMAIL),
] + [
    # note / doan "material" (ngoai tu dien) o 10 man hinh -> giu, cot ngoai_tu_dien = Y
    (p, "GET", "/api/material/search", "note=x", EMAIL) for p in PG] + [
    # lotFilter o 1 man hinh nhung 10 nguoi -> giu; nguyen.van 10 nguoi nhung co dau cham -> bo
    ("MD01010101", "GET", "/api/material/search", "lotFilter=%d&nguyen.van=1" % i, "u%d" % i) for i in range(10)] + [
    # serial chu thuong / doan qua dai o 10 man hinh -> {x}; base64 '=' / khoa dai o 10 man hinh -> bo
    (p, "GET", "/api/tms-029-0001/" + DAI, None, EMAIL) for p in PG] + [
    (p, "POST", "/api/report", B64 + ("==" if i % 2 else "=") + "&" + KDAI + "=1", EMAIL) for i, p in enumerate(PG)] + [
    # 9 man hinh (duoi nguong 10): doan "nine" -> {x}, khoa "few" bo
    (p, "GET", "/api/nine/search", "few=1&few=2", EMAIL) for p in PG[:9]] + [
    # path chua ten nguoi / id / uuid / email / ma -> {x}
    ("MD01010101", "DELETE", "/api/material/" + UUID, None, EMAIL),
    ("MD01010101", "DELETE", "/api/material/998877", None, EMAIL),
    ("MD01010101", "GET", "/api/user/nguyenvana", None, EMAIL),
    ("MD01010101", "GET", "/api/user/" + EMAIL + "/profile", None, EMAIL),
    ("MD01010101", "GET", "/api/tms-029-0001/detail;jsessionid=secret-sess", None, EMAIL),
    ("MD01010101", "GET", "//myhost/api/khách/x", None, EMAIL),
    # URL / JSON hong, rong
    ("ZZ09090909", "GET", "", None, EMAIL),
    ("ZZ09090909", "GET", "?", "", EMAIL),
    ("ZZ09090909", "GET", None, "{hong: " + MAT_KHAU, EMAIL),
    ("ZZ09090909", "GET", None, "{hong: " + MAT_KHAU, EMAIL),
    ("ZZ09090909", "GET", None, '{"v": NaN}', EMAIL),
    ("ZZ09090909", "POST", "/api/big", '{"x": "' + "y" * (dm.PARAM_MAX + 10) + '"}', EMAIL),
    ("ZZ09090909", "POST", "/api/big", "[" + "1," * 3000 + "1]", EMAIL),
    ("ZZ09090909", "POST", "/api/arr", '[{"secret": "' + MAT_KHAU + '"}]', EMAIL),
    # khong co i_page_id -> nhom (khong_trang), cung luat doan / khoa
    ("", "GET", "/api/khong-trang/" + MA_MAY + "?token=" + TOKEN + "&from=2026-01-01", None, EMAIL),
    (None, "GET", "/api/khong-trang/nguyenvana?from=2026-01-02", None, EMAIL),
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
        check("menu bo dong thieu cot / khong /pages", len(menu) == 6)

        # ---------------------------------------------------------------- 2. tu dien rut tu nguon
        check("tu dien doan dung dang ten", all(mod.doan_ten(s) for s in mod.TU_DIEN_DOAN))
        check("tu dien khoa dung dang ten", all(mod.khoa_dang_ten(k) for k in mod.TU_DIEN_KHOA))
        tpl = yaml.safe_load(open(os.path.join(BACKEND, "app", "config", "templates.yaml"), encoding="utf-8"))
        eps, ks = set(), set()

        def walk(x):
            if isinstance(x, dict):
                for k, v in x.items():
                    if k == "endpoint" and isinstance(v, str):
                        eps.add(v)
                    if k in ("query_params", "fixed_params") and isinstance(v, dict):
                        ks.update(str(a) for a in v)
                        ks.update(str(b) for b in v.values() if isinstance(b, str) and re.fullmatch(r"\w+", b)
                                  and k == "query_params")
                    walk(v)
            elif isinstance(x, list):
                for i in x:
                    walk(i)
        walk(tpl)
        src_ad = "".join(open(f, encoding="utf-8").read() for f in glob.glob(os.path.join(
            BACKEND, "app", "adapters", "*.py")) + [os.path.join(BACKEND, "app", "dw", "check_api.py")])
        eps |= set(re.findall(r"[\"'](/[a-z][A-Za-z-]*(?:/[A-Za-z0-9-]+)*)[\"'?]", src_ad))
        if os.path.exists(DOCS_API):
            eps |= set(re.findall(r"(?<![\w/.])(/[a-z][A-Za-z-]*(?:/[A-Za-z0-9-]+)+)",
                                  open(DOCS_API, encoding="utf-8").read()))
        thieu = sorted({s for e in eps for s in e.split("/") if s} - mod.TU_DIEN_DOAN)
        check("moi doan endpoint (templates/adapters/docs) co trong tu dien: thieu %s" % thieu, len(eps) > 10
              and not thieu)
        thieu_k = sorted(ks - mod.TU_DIEN_KHOA)
        check("moi tham so templates.yaml co trong tu dien: thieu %s" % thieu_k, len(ks) > 10 and not thieu_k)
        check("tham so docs PP04070202 trong tu dien", {"equipCode", "parameter", "serialNo", "modelCode", "from",
                                                       "to"} <= mod.TU_DIEN_KHOA)

        # ---------------------------------------------------------------- 3. luat tung request (chi tu dien)
        api, ks2 = mod.tach(U + "/api/v1/equipment-raw-data/search-v2?equipCode=" + MA_MAY + "&from=2026-10-01", None)
        check("bo scheme+host, giu search-v2 / v1", api == "/api/v1/equipment-raw-data/search-v2")
        check("dang ma / ngay", ("equipCode", "ma") in ks2 and ("from", "ngay") in ks2)
        check("uuid -> {x}", mod.chuan_api("/api/process-defect/" + UUID) == "/api/process-defect/{x}")
        check("so -> {x}", mod.chuan_api("/api/production/998877/") == "/api/production/{x}/")
        check("email -> {x}", mod.chuan_api("/api/production/" + EMAIL + "/search") == "/api/production/{x}/search")
        check("ten nguoi chu thuong -> {x}", mod.chuan_api("/user/nguyenvana") == "/{x}/{x}")
        check("serial chu thuong -> {x}", mod.chuan_api("/api/tms-029-0001") == "/api/{x}")
        check("%xx / ; / Unicode / toan kho -> {x}", all(mod.chuan_api("/api/" + s) == "/api/{x}" for s in (
            "a%2Fb", "detail;jsessionid=1", "khách", "ａpi", "api​", "api\x00", "API", "..", "%2e",
            "a b", "v123", "-a", "a--b", "a-", "search\xa0", "search-v2­")))
        check("doan dang ten > 30 ky tu -> {x} ca khi giu", mod.chuan_api("/api/" + DAI, {DAI}) == "/api/{x}")
        check("doan trong giu -> giu", mod.chuan_api("/api/material", {"material"}) == "/api/material")
        check("url rong / ? / None", mod.chuan_api("") == "" and mod.chuan_api("?") == "" and mod.chuan_api(None) == "")
        check("fragment bo", mod.chuan_api("/api/search#/" + TOKEN) == "/api/search")
        check("userinfo trong host bo", mod.chuan_api("http://u:p4ss@h/api/search") == "/api/search"
              and "Matkhau" not in mod.chuan_api("http://u:" + MAT_KHAU + "@h/api/search"))
        check("//host (scheme-relative) bo", mod.chuan_api("//myhost/api/search") == "/api/search")
        check("ReDoS doan dai", mod.chuan_api("/" + "a-" * 900 + "!") == "/{x}"
              and mod.chuan_api("/" + "a" * 5000) == "/{x}")
        check("dang chuoi", [mod.dang_chuoi(v) for v in ("", "2026-10-01", "2026-10-01T07:00", "2026-10-01+07%3A00",
                                                         "-1.5", "TRUE", "a,b", "x%2Cy", "TMS-029-0001", "abc",
                                                         "2026-10-01x", "1e5", "NaN")]
              == ["rong", "ngay", "ngay_gio", "ngay_gio", "so", "co_khong", "danh_sach", "danh_sach", "ma", "chuoi",
                  "chuoi", "chuoi", "chuoi"])
        _, k3 = mod.tach(None, '{"from": null, "page": 1.5, "finalYn": false, "linePks": [1], "view": {}, '
                               '"to": "2026-01-01"}')
        check("dang json", k3 == [("from", "rong"), ("page", "so"), ("finalYn", "co_khong"), ("linePks", "danh_sach"),
                                  ("view", "doi_tuong"), ("to", "ngay")])
        check("json hong / NaN -> (param_hong)", mod.tach(None, "{x")[1] == [("(param_hong)", "chuoi")]
              and mod.tach(None, '{"v": NaN}')[1] == [("(param_hong)", "chuoi")])
        check("json long sau khong no", mod.tach(None, "[" * 1900 + "]" * 1900)[1] == []
              and mod.tach(None, '{"a": ' + "[" * 1900 + "]" * 1900 + "}")[1] == [])
        check("param qua dai", mod.tach(None, "a=" + "1" * dm.PARAM_MAX)[1] == [("(param_qua_dai)", "chuoi")])
        check("param rong / mang", mod.tach(None, "")[1] == [] and mod.tach(None, "[1,2]")[1] == [])
        check("json khoa la gia tri bo", mod.tach(None, '{"nguyenvana": 1, "from": "2026-01-01"}')[1]
              == [("from", "ngay")])
        check("base64 '=' dem khong la khoa", mod.tach(None, B64 + "=")[1] == [] and mod.tach(None, B64 + "==")[1] == []
              and mod._cap(None, B64 + "==") == [] and mod._cap(None, B64 + "=") == [])
        check("gia tri rong: khoa tu dien giu, khoa la bo", mod._cap("/x?from=&abc=", None) == [("from", "rong")])
        check("khoa la bi bo o tach", mod.tach("/x?TMS-029-0001=1&12345=2&ABC=3&a%40b=4&" + "k" * 42 + "=5", None)[1]
              == [])
        check("khoa dai ngoai tu dien bo du dang ten", mod._cap("/x?" + KDAI + "=1", None) == []
              and not mod.khoa_giu(KDAI, 9, 9) and mod.khoa_giu("goodReceiptPlanType"))
        check("khoa giu theo nguong 10", mod.khoa_giu("note", 10) and mod.khoa_giu("note", 0, 10)
              and not mod.khoa_giu("note", 9, 9) and mod.khoa_giu("from") and mod.khoa_giu("(param_hong)"))
        check("khoa ngoai tu dien: dau cham / duoi nguong bo", not mod.khoa_giu("nguyen.van", 1, 10)
              and not mod.khoa_giu("nguyen.van", 10, 10) and not mod.khoa_giu("nguyenvana", 3, 1))
        check("doan ngoai tu dien: chu so / duoi nguong bo", not mod.doan_giu("tms-029-0001", 3)
              and not mod.doan_giu("tms-029-0001", 10) and not mod.doan_giu("foo-v2", 10)
              and not mod.doan_giu("ab9c", 10) and not mod.doan_giu("material", 9) and mod.doan_giu("material", 10)
              and mod.doan_giu("search-v2", 0) and mod.doan_giu("v1", 0))
        check("chuan_api: giu khong cuu doan co chu so", mod.chuan_api("/api/tms-029-0001", {"tms-029-0001"})
              == "/api/{x}")
        check("khoa khong hop le", not any(mod.khoa_dang_ten(k) for k in (
            "TMS-029-0001", "12345", "ABC", "a@b", "x y", "k" * 42, "", None, "(khac)", "abá", "a\n")))

        # ---------------------------------------------------------------- 4. gop + file ra
        rows = mod.gop_tho(RAW)
        for r in rows:
            r["fac"] = "FAC01"
        sql_gia = [  # khoa / dang / dem / doan bi cai (SQL sai, VALUES gia): lop gop phai bo / thay
            {"fac": "FAC01", "page": "PP04070202", "method": "GET", "api": "/api/equipment-raw-data/search-v2",
             "khoa": k, "dang": d, "n": n, "so_nguoi": 1}
            for k, d, n in ((MA_MAY, "ma", 9), (TOKEN, "chuoi", 9), ("from", SERIAL, 9), ("from", "ngay", True),
                            ("nguyenvana", "chuoi", 9), (KDAI, "so", 9))] + [
            {"fac": "DJVN1", "page": "PP04070202", "method": "GET", "api": "/api/equipment/" + MA_MAY + "/" + UUID,
             "khoa": None, "dang": None, "n": 4, "so_nguoi": 2},
            {"fac": "DJVN1", "page": "PP04070202", "method": "GET", "api": "/api/equipment/" + SERIAL + "/" + EMAIL,
             "khoa": None, "dang": None, "n": 3, "so_nguoi": 3},
            {"fac": "DJVN1", "page": "PP04070202", "method": "GET", "api": "/api/user/nguyenvana", "khoa": None,
             "dang": None, "n": 3, "so_nguoi": 3},
            {"fac": "DJVN1", "page": EMAIL, "method": "GET; DROP", "api": "/api/u/" + EMAIL, "khoa": None,
             "dang": None, "n": 1, "so_nguoi": 1},
            {"fac": "TEST", "page": "PP04070202", "method": "GET", "api": "/api/" + UNI, "khoa": None, "dang": None,
             "n": 5, "so_nguoi": 1},
            {"fac": "DJVN1", "page": "PP09", "method": "GET", "api": "/api/x", "khoa": None, "dang": None, "n": -1,
             "so_nguoi": 1},
        ]
        out = mod.gop(rows + sql_gia, menu)
        by = {(r["nha_may"], r["ma_man_hinh"], r["method"], r["api"]): r for r in out}
        raw_r = by.get(("FAC01", "PP04070202", "GET", "/api/equipment-raw-data/search-v2"))
        check("PP04070202 -> equipment-raw-data/search-v2", raw_r is not None)
        ts = raw_r["tham_so"] if raw_r else ""
        names = {x.split("=")[0] for x in ts.split(";") if x}
        check("PP04070202 du 6 tham so", {"equipCode", "parameter", "serialNo", "modelCode", "from", "to"} <= names)
        check("method get -> GET, gop 2 luot, 2 nguoi", raw_r and raw_r["so_luot"] == 2 and raw_r["so_nguoi"] == 2)
        check("from=ngay:2:2", "from=ngay:2:2" in ts)
        check("to hai dang", "to=ngay:1:1" in ts and "to=ngay_gio:1:1" in ts)
        check("khoa ngoai tu dien 1 trang 2 nguoi bo (access_token), khoa fragment bo",
              "access_token" not in ts and "token" not in names)
        check("khoa / dang / dem SQL cai bi bo", names <= {"equipCode", "parameter", "serialNo", "modelCode", "from",
                                                            "to"} and "from=ngay:2:2" in ts)
        pr = by.get(("FAC01", "PP02030101", "POST", "/api/production/search-v2"))
        pts = pr["tham_so"] if pr else ""
        check("PP02030101 -> production/search-v2", pr is not None and pr["trong_menu"] == "Y")
        check("json: ten tu dien / du nguong giu, gia tri khong", all(x in pts for x in (
            "from=ngay:2:2", "to=ngay:1:1", "to=ngay_gio:1:1", "page=so:2:2", "note=chuoi:2:2")))
        check("json: password/email/lineCodes (1 trang, 2 nguoi) bo; khoa ma / so / ten nguoi bo",
              not any(x in pts for x in ("password", "email", "lineCodes", "TMS-029", "12345", "nguyenvana")))
        dr = by.get(("FAC01", "PP03020304", "GET", "/api/process-defect/search-v2"))
        dts = dr["tham_so"] if dr else ""
        check("PP03020304 -> process-defect/search-v2, query + i_param query", all(x in dts for x in (
            "from=ngay:2:1", "lineCode=ma:2:1", "note=chuoi:2:1")))
        check("token/keyword/secret (1 trang 1 nguoi) bo, khoa > 40 / %40 bo",
              not any(x in dts for x in ("token", "keyword", "secret", "aaaa", "x%40y")))
        mr = by.get(("FAC01", "MD01010101", "GET", "/api/material/search"), {})
        qa = by.get(("FAC01", PG[0], "GET", "/api/material/search"), {})
        check("doan ngoai tu dien o 10 man hinh giu (material)", mr.get("so_luot") == 10 and qa.get("so_luot") == 1)
        check("khoa 1 man hinh 10 nguoi giu (lotFilter), dau cham bo", "lotFilter=so:10:10" in mr.get("tham_so", "")
              and "nguyen" not in mr.get("tham_so", ""))
        check("ngoai_tu_dien Y khi giu nho nguong", mr.get("ngoai_tu_dien") == "Y" and qa.get("ngoai_tu_dien") == "Y")
        check("ngoai_tu_dien N khi toan tu dien", raw_r and raw_r["ngoai_tu_dien"] == "N"
              and pr and pr["ngoai_tu_dien"] == "Y"
              and by.get(("FAC01", "ZZ09090909", "GET", ""), {}).get("ngoai_tu_dien") == "N")
        check("serial chu thuong / doan > 30 o 10 man hinh van {x}", ("FAC01", PG[0], "GET", "/api/{x}/{x}") in by)
        rp = [r for r in out if r["api"] == "/api/report"]
        check("base64 '=' / khoa dai o 10 man hinh van bo", len(rp) == 10 and all(r["tham_so"] == "" for r in rp))
        nr = by.get(("FAC01", PG[0], "GET", "/api/{x}/search"), {})
        check("9 man hinh: doan {x}, khoa bo", nr.get("so_luot") == 1 and nr.get("tham_so") == ""
              and not any("nine" in r["api"] or "few" in r["tham_so"] for r in out))
        check("{x} gop uuid + so", by.get(("FAC01", "MD01010101", "DELETE", "/api/material/{x}"), {}).get("so_luot")
              == 2)
        check("{x} ten nguoi / email / ma / ; / //host", all(("FAC01", "MD01010101", "GET", a) in by for a in (
            "/api/{x}/{x}", "/api/{x}/{x}/{x}")))
        check("gop chay lai {x} tren api SQL", by.get(("DJVN1", "PP04070202", "GET", "/api/{x}/{x}/{x}"), {})
              .get("so_luot") == 7 and by[("DJVN1", "PP04070202", "GET", "/api/{x}/{x}/{x}")]["so_nguoi"] == 3)
        check("gop: doan SQL 1 man hinh -> {x}", ("DJVN1", "PP04070202", "GET", "/api/{x}/{x}") in by)
        check("page / method la", ("DJVN1", dm.PAGE_LA, dm.METHOD_LA, "/api/{x}/{x}") in by)
        check("nha may la / dem am bo", not any(r["nha_may"] == "TEST" for r in out)
              and not any(r["ma_man_hinh"] == "PP09" for r in out))
        zr = by.get(("FAC01", "ZZ09090909", "GET", ""), {})
        check("url rong/? va json hong", zr.get("so_luot") == 5 and "(param_hong)=chuoi:3:1" in zr.get("tham_so", ""))
        big = by.get(("FAC01", "ZZ09090909", "POST", "/api/{x}"), {})
        check("param qua dai (json + mang dai)", "(param_qua_dai)=chuoi:2:1" in big.get("tham_so", ""))
        check("page ngoai menu -> trong_menu N", zr.get("trong_menu") == "N" and zr.get("ten_menu_en") == "")
        kt = by.get(("FAC01", dm.KHONG_TRANG, "GET", "/api/{x}/{x}"), {})
        check("khong page -> (khong_trang), cung luat doan / khoa", kt.get("so_luot") == 2
              and kt.get("tham_so") == "from=ngay:2:1" and kt.get("trong_menu") == "N")
        check("xep so_luot giam trong nha may", [r["so_luot"] for r in out if r["nha_may"] == "FAC01"]
              == sorted((r["so_luot"] for r in out if r["nha_may"] == "FAC01"), reverse=True))

        op = os.path.join(t, "ra.csv")
        mod.ghi_csv(out, op)
        txt = open(op, encoding="utf-8-sig").read()
        lo = [s for s in NHAY if s in txt]
        check("file ra khong chua gia tri nhay cam %s" % lo, not lo)
        errs, back = mod.kiem_file(op)
        check("--kiem file vua ghi sach %s" % errs[:3], errs == [] and back is not None and len(back) == len(out))

        # ---------------------------------------------------------------- 5. --kiem tu choi file bi cai gia tri
        good = [dict(r) for r in out]
        i0 = next(i for i, r in enumerate(good) if r["ma_man_hinh"] == "PP04070202")

        def cai(fn, ten):
            rr = [dict(r) for r in good]
            fn(rr[i0], rr)
            p = os.path.join(t, "cai.csv")
            mod.ghi_csv(rr, p)
            e, _ = mod.kiem_file(p)
            check("--kiem tu choi: %s" % ten, len(e) > 0)
            return e

        cai(lambda r, rr: r.update(tham_so="token=" + TOKEN[:10] + ":3:1"), "gia tri o tham_so")
        cai(lambda r, rr: r.update(tham_so="TMS-029-0001=ma:3:1"), "khoa la")
        cai(lambda r, rr: r.update(tham_so="nguyenvana=chuoi:3:1"), "khoa ngoai tu dien 1 man hinh")
        cai(lambda r, rr: r.update(tham_so="from=ngay:3"), "tham_so thieu so nguoi")
        cai(lambda r, rr: [x.update(ngoai_tu_dien="N") for x in rr if x["ngoai_tu_dien"] == "Y"], "Y sua thanh N")
        cai(lambda r, rr: r.update(ngoai_tu_dien="Y"), "N sua thanh Y")
        cai(lambda r, rr: r.update(ngoai_tu_dien=""), "ngoai_tu_dien rong")
        # co ca co Y dung (kiem_dong qua) — chi kiem_bang (dem trang tren file) bat duoc
        cai(lambda r, rr: r.update(tham_so="nguyenvana=chuoi:3:1", ngoai_tu_dien="Y"), "khoa 1 man hinh, co Y")
        cai(lambda r, rr: r.update(api="/api/user/nguyenvana", ngoai_tu_dien="Y"), "doan 1 man hinh, co Y")
        cai(lambda r, rr: r.update(api="/api/equipment/" + MA_MAY), "ma trong api")
        cai(lambda r, rr: r.update(api="/api/user/nguyenvana"), "ten nguoi trong api (1 man hinh)")
        cai(lambda r, rr: r.update(api="/api/user/x.y"), "doan co dau cham")
        cai(lambda r, rr: r.update(api="/api/" + DAI), "doan > 30 ky tu")
        cai(lambda r, rr: r.update(ten_menu_en="a\x00b"), "Cc o ten menu")
        cai(lambda r, rr: r.update(nha_may="TEST"), "nha may")
        cai(lambda r, rr: r.update(trong_menu="Yes"), "trong_menu")
        cai(lambda r, rr: r.update(so_luot="0"), "so_luot 0")
        cai(lambda r, rr: r.update(so_nguoi="-1"), "so_nguoi am")
        cai(lambda r, rr: rr.append(dict(r)), "dong trung")
        cai(lambda r, rr: r.update(api="/api/ａ"), "Unicode trong api")
        e = cai(lambda r, rr: r.update(tham_so="from=ngay:2:2;" + EMAIL + "=chuoi:2:2"), "email lam khoa")
        check("loi --kiem khong chep gia tri", not any(EMAIL in x or "tuan" in x or "nguyenvana" in x for x in e))
        # tester L2: nhan menu la cho cai gia tri -> --kiem chan @ % ngay >= 5 so eyJ URL IP du khong co --menu
        for v in ("Yield % (a@b) = x", "a@b.com", "TMS-029-0001 12345", "2026-10-16", "eyJhbGci", "http://x",
                  "10.1.2.3", "www.x"):
            cai(lambda r, rr, v=v: r.update(ten_menu_en=v), "nhan gia tri %r" % v[:8])
        ok_menu = [dict(r) for r in good]
        ok_menu[i0]["ten_menu_en"] = "PRODUCTION > Yield (A/B) = x & G/R 1234"
        p = os.path.join(t, "menu-ok.csv")
        mod.ghi_csv(ok_menu, p)
        check("nhan menu binh thuong (= & / 4 so) --kiem khong chan", mod.kiem_file(p)[0] == [])
        cai(lambda r, rr: r.update(ten_menu_en=""), "trong_menu=Y nhan rong")
        cai(lambda r, rr: r.update(trong_menu="N"), "trong_menu=N co nhan")
        # --kiem --menu: doi chieu ma + nhan voi menu that
        mk = {"PP04070202": good[i0]["ten_menu_en"]}
        p = os.path.join(t, "kmenu.csv")
        mod.ghi_csv(good, p)
        e0 = mod.kiem_file(p, mod.doc_menu(mp))[0]
        check("--kiem --menu file sach 0 loi %s" % e0[:2], e0 == [])
        for kw, ten in ((dict(ten_menu_en="PRODUCTION > Khac"), "nhan khac menu"),
                        (dict(ma_man_hinh="PP09090909"), "ma Y khong co trong menu"),
                        (dict(trong_menu="N", ten_menu_en=""), "ma trong menu ghi N")):
            rr = [dict(r) for r in good]
            rr[i0].update(kw)
            mod.ghi_csv(rr, p)
            check("--kiem --menu chan: %s" % ten, len(mod.kiem_file(p, mk)[0]) > 0
                  and mod.kiem_file(p)[0] == [] if ten != "ma Y khong co trong menu" else len(mod.kiem_file(p, mk)[0]) > 0)
        for bad, ten in (("", "file rong"), ("a,b\n", "header sai"), ("\xff\xfe", "khong phai utf-8")):
            p = os.path.join(t, "hong.csv")
            with open(p, "wb") as f:
                f.write(bad.encode("latin-1"))
            e2, _ = mod.kiem_file(p)
            check("--kiem tu choi %s" % ten, len(e2) > 0)
        e3, r3 = mod.kiem_file(os.path.join(t, "khong-co.csv"))
        check("--kiem file khong co -> loi, None", e3 and r3 is None)
        # CSV injection: o bat dau = + - @ duoc boc, doc lai dung
        inj = [dict(good[i0], ten_menu_en=s) for s in ("=1+1", "+x", "-x", "'x")]
        for i, r in enumerate(inj):
            r["method"] = ("GET", "PUT", "POST", "PATCH")[i]
        p = os.path.join(t, "inj.csv")
        mod.ghi_csv(inj, p)
        with open(p, encoding="utf-8-sig", newline="") as f:
            cells = [r[2] for r in list(csv.reader(f))[1:]]
        check("CSV injection boc '", all(c.startswith("'") for c in cells))
        e4, r4 = mod.kiem_file(p)
        check("CSV injection doc lai dung", e4 == [] and [r["ten_menu_en"] for r in r4] == ["=1+1", "+x", "-x", "'x"])

        # ---------------------------------------------------------------- 5b. ma man hinh (dieu phoi L2 17/10)
        # chay that 16/10: i_page_id co so chung tu / cong / ten tai khoan / trang dang nhap -> (ma_trang_la)
        mn = {"PP04070202": "x", "C002000": "Dashboard"}
        for p in ("PP04070202", "C002000", "F01010101", "PP02070403", "4PP03030101", "ZZ09090909", "AB12345",
                  "12345A", "A1234567890123"):
            check("ma hop le giu: %s" % p, mod.ma_trang(p, mn) == p)
        for p in ("2026-00136213", "8080", "login", "dashboard", "404", "FAC01", "DJVN1", "pages", "forgot-password",
                  "reset-password", "profile", "register", "nguyenvana", "PP0407", "ABCDEFGH", "1234567",
                  "pp04070202", "PP04070202 ", " PP04070202", "PP 4070202", "PP0407 0202", "PP０４070202",
                  "ĐP04070202", "PP04070202\n", "A12345678901234", "PP_4070202", "TMS-029-0001", "", None,
                  "(ma_trang_la)", "a" * 50):
            check("ma la -> (ma_trang_la): %r" % (p if p is None or len(p) < 20 else p[:20]),
                  mod.ma_trang(p, mn) == mod.PAGE_LA)
        check("(khong_trang) giu", mod.ma_trang(mod.KHONG_TRANG, mn) == mod.KHONG_TRANG)
        check("ma trong menu sai dang PAGE van la", all(mod.ma_trang(x, {x: "x"}) == mod.PAGE_LA for x in (
            "a b", "a@b", "x" * 41)))
        rr = [{"fac": "FAC01", "page": p, "method": "GET", "api": "/api/rest/v1/production/search-v2", "khoa": k,
               "dang": d, "n": 3, "so_nguoi": 2}
              for p in ("2026-00136213", "8080", "sun", "login") for k, d in ((None, None), ("from", "ngay"))]
        rr.append({"fac": "FAC01", "page": "PP02030101", "method": "GET", "api": "/api/rest/v1/production/search-v2",
                   "khoa": None, "dang": None, "n": 4, "so_nguoi": 1})
        og = mod.gop(rr, mn)
        la = [r for r in og if r["ma_man_hinh"] == mod.PAGE_LA]
        check("gop: ma la doi + gop luot dong trung", len(la) == 1 and la[0]["so_luot"] == 12
              and la[0]["so_nguoi"] == 2 and la[0]["tham_so"] == "from=ngay:12:2" and la[0]["trong_menu"] == "N")
        check("gop: ma la khong con trong file", not any(r["ma_man_hinh"] in ("2026-00136213", "8080", "sun", "login")
                                                        for r in og))
        check("gop: ma hop le ngoai menu giu, trong_menu N",
              any(r["ma_man_hinh"] == "PP02030101" and r["trong_menu"] == "N" and r["so_luot"] == 4 for r in og))
        check("ma co trong menu giu du ngoai MA_TRANG; khong co trong menu -> la",
              mod.ma_trang("sun", {"sun": "x"}) == "sun" and mod.ma_trang("nguyenvana", mn) == mod.PAGE_LA)
        rs = [dict(good[i0], ma_man_hinh="sun", ten_menu_en="Sun", trong_menu="Y")]
        p = os.path.join(t, "sun.csv")
        mod.ghi_csv(rs, p)
        check("ma menu ngoai MA_TRANG: --kiem khong menu chan, co menu qua",
              mod.kiem_file(p)[0] != [] and not any("ma_man_hinh" in x for x in mod.kiem_file(p, {"sun": "Sun"})[0]))
        for p in ("2026-00136213", "8080", "sun", "login", "FAC01", "PP 4070202", "PP０４070202"):
            cai(lambda r, rr, p=p: r.update(ma_man_hinh=p, trong_menu="N", ten_menu_en=""), "ma trang la %r" % p)
        cai(lambda r, rr: r.update(ma_man_hinh="2026-00136213", trong_menu="Y", ten_menu_en="x"),
            "so chung tu gia trong_menu=Y")
        ok2 = [dict(r) for r in good]
        ok2[i0].update(ma_man_hinh="F01010101", trong_menu="N", ten_menu_en="")
        p = os.path.join(t, "ma-ok.csv")
        mod.ghi_csv(ok2, p)
        check("--kiem nhan ma hop le ngoai menu", mod.kiem_file(p)[0] == [])
        # menu that (neu co tren may): moi ma phai khop MA_TRANG de --kiem (khong co menu) nhan duoc
        mt = "/home/sun_agent/sun/_data/bao_cao/menu-mes-TMS-20261014.csv"
        if os.path.exists(mt):
            logging.disable(logging.INFO)
            mm = mod.doc_menu(mt)
            logging.disable(logging.NOTSET)
            check("menu that: moi ma khop MA_TRANG", len(mm) > 200
                  and all(re.fullmatch(mod.MA_TRANG, k) for k in mm))

        # ---------------------------------------------------------------- 6. SQL (chuoi)
        s = mod.sql_danh_muc("2026-10-01")
        low = s.lower()
        check("sql read only + rollback", s.startswith("BEGIN READ ONLY;") and s.rstrip().endswith("ROLLBACK;"))
        check("sql timeout 1200", "statement_timeout = '1200s'" in s)
        check("sql moc 365 ngay", "DATE '2026-10-01' - 365" in s)
        check("sql khong cot cam", not any(c in low for c in ("remote", "additional", "i_description", "i_request_id",
                                                             "select *", ".*", "mac_", "i_mac"))
              and not re.search(r"\bmac\b", low))
        # KHOAN-71B: the segment CTE counts distinct users, so i_user_id appears twice, never outside count(DISTINCT)
        check("sql i_user_id hai lan: dem nguoi cua doan + dat ten nguoi", low.count("i_user_id") == 2
              and "i_user_id as nguoi" in low
              and low.count("count(distinct case when nullif(i_page_id::text, '') is not null then i_user_id end)") == 1)
        bo_dem = re.sub(r"count\(distinct y\.nguoi\)|so_nguoi", "", low)
        check("sql nguoi chi trong count(DISTINCT) sau buoc agg", "nguoi" not in bo_dem.split("agg as (")[1]
              and low.count("count(distinct y.nguoi)") == 1)
        check("sql khong MATERIALIZED dong tho (chi doan)", s.count(" AS MATERIALIZED") == 1
              and "doan AS MATERIALIZED" in s and "x AS NOT MATERIALIZED" in s and "y AS NOT MATERIALIZED" in s)
        check("sql doc rel hai lan", s.count("FROM t_user_action_log") == 2)
        cuoi = s.split("SELECT coalesce(json_agg")[1]
        check("sql ket qua chi 7 cot dem", "NULL::text AS khoa, NULL::text AS dang, n, so_nguoi" in cuoi
              and "SELECT coalesce(page, '(khong_trang)'), method, api, k, d, n, so_nguoi" in cuoi
              and not any(x in cuoi for x in ("duong", " q", " p,", "m[2]", "j.value", "nguoi,")))
        check("sql nguong trang / nguoi / do dai / dang ngoai tu dien trong DB",
              "count(DISTINCT CASE WHEN nullif(i_page_id::text, '') IS NOT NULL THEN i_user_id END) >= 10" in s
              and "agg.so_trang >= 10" in s
              and "agg.so_nguoi >= 10" in s and "length(g.s) <= 30" in s and "length(kv.k) <= 20" in s
              and "'^(?:%s)$'" % dm.SEG_NGOAI in s and "'^(?:%s)$'" % dm.KEY_NGOAI in s)
        check("sql luat '=' dem / gia tri rong", s.count("m[2] !~ '^='") == 2 and s.count("m[2] <> '' OR m[1] IN (") == 2)
        check("sql tu dien nhung du", all("'%s'" % x in s for x in list(dm.TU_DIEN_DOAN) + list(dm.TU_DIEN_KHOA)))
        check("sql cung regex doan / khoa voi Python", dm.SEG in s and dm.KEY in s)
        check("sql bo //host", "'^([A-Za-z][A-Za-z0-9+.-]*:)?//[^/]*'" in s)
        check("sql gioi han do dai", "length(i_param) <= %d" % dm.PARAM_MAX in s and "left(coalesce(i_url" in s)
        check("sql json kiem pg_input_is_valid", "pg_input_is_valid(u.p, 'jsonb')" in s)
        check("sql khong co ; giua cau", s.count(";") == 4)
        check("sql khong byte dieu khien", not any(ord(c) < 32 and c != "\n" for c in s))
        for bad in ("2026-10-01'; DROP", "", None, "01/10/2026"):
            try:
                mod.sql_danh_muc(bad)
                check("moc la phai ValueError %r" % bad, False)
            except ValueError:
                pass
        check("rel thay duoc", "FROM (VALUES (1)) v(x) WHERE" in mod.sql_danh_muc("2026-10-01", "(VALUES (1)) v(x)"))

        # ---------------------------------------------------------------- 7. main --xuat (doc_raw gia) + log
        cu = mod.doc_raw
        da_goi = {}

        def raw_gia(dbs, timeout=None):
            da_goi.update(dbs)
            da_goi["_timeout"] = timeout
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
        xp = os.path.join(t, "xuat.csv")
        try:
            mod.doc_raw = raw_gia
            rc = mod.main(["--xuat", xp, "--menu", mp, "--raw", "FAC01=raw_tms_20261001,DJVN1=raw_djvn_20261001"])
            check("main --xuat rc 0", rc == 0 and os.path.exists(xp))
            check("main dung DB --raw, timeout mac dinh 1200", da_goi == {
                "FAC01": "raw_tms_20261001", "DJVN1": "raw_djvn_20261001", "_timeout": 1200})
            mod.main(["--xuat", xp, "--menu", mp, "--raw", "FAC01=raw_tms_20261001", "--timeout", "3000"])
            check("main --timeout 3000 chuyen xuong doc_raw", da_goi["_timeout"] == 3000)
            for bad in ("0", "-5", "abc"):
                try:
                    mod.main(["--xuat", xp, "--menu", mp, "--timeout", bad])
                    check("--timeout %s phai bi tu choi" % bad, False)
                except SystemExit as ex:
                    check("--timeout %s -> thoat 2" % bad, ex.code == 2)
            check("main --kiem rc 0", mod.main(["--kiem", xp]) == 0)
            check("main --raw sai -> 2", mod.main(["--xuat", xp, "--menu", mp, "--raw", "FAC01=a,FAC01=b"]) == 2)
            check("main menu khong co -> 2", mod.main(["--xuat", xp, "--menu", os.path.join(t, "khong.csv"),
                                                       "--raw", "FAC01=raw_tms_20261001"]) == 2)
            mod.ghi_csv([dict(good[i0], tham_so="pw=" + MAT_KHAU + ":2:1")], os.path.join(t, "cai2.csv"))
            check("main --kiem file cai -> 1", mod.main(["--kiem", os.path.join(t, "cai2.csv")]) == 1)
            # doc_raw that voi psql gia: stderr co gia tri -> chi ma thoat + SQLSTATE ra ngoai
            mod.doc_raw = cu
            chay_cu = mod.subprocess.run
            goi = {}

            class P:
                returncode = 3
                stdout = ""
                stderr = ("ERROR:  22P02: invalid input syntax for type json\nDETAIL:  Token \"" + MAT_KHAU + "\" "
                          + EMAIL + " " + TOKEN + "\nCONTEXT:  JSON data, line 1: {\"x\":\"" + SERIAL + "\nLOCATION: x")

            def run_gia(args, **kw):
                goi.update(args=args, kw=kw)
                return P()
            try:
                mod.subprocess.run = run_gia
                try:
                    mod.doc_raw({"FAC01": "raw_tms_20261001"}, timeout=77)
                    check("doc_raw psql loi phai RuntimeError", False)
                except RuntimeError as ex:
                    msg = str(ex)
                    check("doc_raw loi: chi ma thoat + SQLSTATE (%s)" % msg,
                          msg == "doc raw_tms_20261001 thoat 3, SQLSTATE 22P02")
                check("doc_raw: VERBOSITY verbose, han = timeout + 60, SQL dung timeout",
                      "VERBOSITY=verbose" in goi["args"] and goi["kw"].get("timeout") == 137
                      and "statement_timeout = '77s'" in goi["kw"].get("input", ""))
                P.stderr = "psql: error: " + EMAIL + " " + TOKEN
                try:
                    mod.doc_raw({"FAC01": "raw_tms_20261001"})
                except RuntimeError as ex:
                    check("doc_raw loi khong SQLSTATE -> ?", str(ex).endswith("SQLSTATE ?")
                          and not any(x in str(ex) for x in NHAY))
                rc = mod.main(["--xuat", xp, "--menu", mp, "--raw", "FAC01=raw_tms_20261001"])
                check("main: psql loi -> rc 1, khong traceback", rc == 1)
            finally:
                mod.subprocess.run = chay_cu
        finally:
            mod.doc_raw = cu
            lg.removeHandler(h)
            lg.setLevel(lv)
        logtxt = buf.getvalue()
        lo = [x for x in NHAY if x in logtxt]
        check("log khong chua gia tri nhay cam %s" % lo, not lo)
        xt = open(xp, encoding="utf-8-sig").read() if os.path.exists(xp) else ""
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
    ("bo loc khoa o gop", "or not khoa_giu(k, len(trang_khoa.get((fac, k), ())), nguoi_khoa.get((fac, k), 0))):",
     "or False):"),
    ("bo thay {x}", "(doan_ten(s) and (s in TU_DIEN_DOAN or (\n                        s in giu and re.fullmatch(SEG_NGOAI, s))))", "True"),
    ("bo kiem_file", "        errs += kiem_dong(d, i, menu)\n", "        pass\n"),
    ("bo kiem_bang", "        errs += kiem_bang(rows)\n", "        pass\n"),
    ("ha nguong trang ve 3", "NGUONG_TRANG = 10\n", "NGUONG_TRANG = 3\n"),
    ("ha nguong nguoi ve 3", "NGUONG_NGUOI = 10\n", "NGUONG_NGUOI = 3\n"),
    ("bo chan chu so doan ngoai tu dien", 'SEG_NGOAI = r"[a-z][a-zA-Z]*(-[a-zA-Z]+)*"', 'SEG_NGOAI = SEG'),
    ("bo chan dau cham khoa ngoai tu dien", 'KEY_NGOAI = r"[A-Za-z_][A-Za-z0-9_]*"', 'KEY_NGOAI = KEY'),
    ("bo cot ngoai_tu_dien o kiem", "        e.append(\"dong %d: ngoai_tu_dien phai Y", "        0 and e.append(\"dong %d: ngoai_tu_dien phai Y"),
    ("bo cap do dai doan", "return len(s) <= DOAN_MAX and bool(", "return bool("),
    ("bo cap do dai khoa", "and (len(k) <= KHOA_DAI or k in TU_DIEN_KHOA))", ")"),
    ("ghi lai duoi stderr psql", 'st.group(1) if st else "?"))', 'p.stderr))'),
    ("bo luat '=' dem / gia tri rong", "if v.startswith(\"=\") or (v == \"\" and k not in TU_DIEN_KHOA) or ", "if "),
    ("gop giu moi ma dang PAGE", "or re.fullmatch(MA_TRANG, p) or (p in menu", "or re.fullmatch(PAGE, p) or (p in menu"),
    ("kiem nhan moi ma dang PAGE", "and not re.fullmatch(MA_TRANG, p) and not (menu", "and not re.fullmatch(PAGE, p) and not (menu"),
    ("MA_TRANG bo dieu kien 5 chu so", "(?=(?:[A-Z]*[0-9]){5})", ""),
    ("bo chan nhan gia tri", "    if re.search(_NHAN_GIA_TRI, ten):\n", "    if False:\n"),
    ("bo kiem_menu", "            errs += kiem_menu(d, i, menu)\n", "            pass\n"),
    ("bo nguong 2 luot", "if (luot_khoa[(fac, k)] < KHOA_MIN_LUOT\n                or not", "if (False\n                or not"),
]
for ten, cu, moi in DOT_BIEN:
    n += 1
    k = dot_bien(ten, cu, moi)
    if k <= 0:
        fails += 1
        print("SAI  dot bien '%s' khong lam test HONG (%d loi)" % (ten, k))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
