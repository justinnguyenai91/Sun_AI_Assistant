# -*- coding: utf-8 -*-
"""B53a6 — kiem thu doc lap vong 3 (tester): xac nhan 2 loi vong 2 da het (ky tu ngoai ASCII in duoc trong url;
mien tru khong pk phai co du from+to), soi _co_khoang_ngay, _TEN_BIET, _duong_in, url co '#'.

Khong goi Sun / Groq / MES. Moi file ghi nam trong tempfile.mkdtemp(), xoa dung bien do o cuoi.
Ky tu ngoai ASCII viet bang chr() (khong viet escape trong chuoi).
Muc "GHI NHAN" chi in hanh vi hien tai (nen sua sau), khong tinh la SAI.
Chay: python tests/test_b53a6_tester3.py (tu thu muc Backend).
"""
import contextlib
import io
import os
import shutil
import sys
import tempfile

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(BACKEND, "tests", "eval"))

import mes_recorder as mr  # noqa: E402
import nap_thieu as nap  # noqa: E402

PO = "/api/rest/v1/productionOrder/search"
IN = "/api/rest/v1/inspection/search"
Q46 = "from=2026-08-01&to=2026-08-31&featureCode=user.create"
KHOA_TG46 = "f2d059f66cac03b7657f"
fails = 0
cases = 0


def check(name, cond):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name)
    else:
        print("DUNG", name)


def ghi_nhan(name, val):
    print("GHI NHAN", name, "->", val)


def chay(fn, *a, **kw):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rv = fn(*a, **kw)
    return rv, buf.getvalue()


def can_cua(lines, snap):
    return nap.loc(lines, snap)["can"]


tmp = tempfile.mkdtemp(prefix="b53a6t3_")
try:
    snap = os.path.join(tmp, "snap")
    os.makedirs(os.path.join(snap, "DJVN"))
    os.makedirs(os.path.join(snap, "TMS"))

    # --- 1. Loi 1 vong 2: ky tu ngoai 0x21-0x7e GIUA path / query / method / nha may khong vao 'can' ---
    la = {
        "ZWJ": 0x200D, "ZWNJ": 0x200C, "WJ": 0x2060, "SHY": 0xAD, "RLO": 0x202E, "LRM": 0x200E,
        "FFFD": 0xFFFD, "slash toan khoang": 0xFF0F, "LS U+2028": 0x2028, "PS U+2029": 0x2029,
        "MVS U+180E": 0x180E, "tag U+E0001 (astral Cf)": 0xE0001, "Cf astral U+1D173": 0x1D173,
        "division slash U+2215": 0x2215, "a Kirin U+0430": 0x430, "so toan khoang U+FF11": 0xFF11,
        "BOM giua": 0xFEFF, "ZWSP giua": 0x200B, "NBSP giua": 0xA0, "U+3000 giua": 0x3000,
    }
    for ten, cp in la.items():
        c = chr(cp)
        dong_path = "DJVN GET /api/rest/v1/inspec%stion/search?factoryPks=DJVN1-13" % c
        dong_query = "DJVN GET %s?factoryPks=DJVN1-1%s3" % (IN, c)
        dong_po = "DJVN GET %s?from=2026-08-01&to=2026-08-3%s1" % (PO, c)
        check("1 %s giua path -> khong can" % ten, can_cua([dong_path], snap) == [])
        check("1 %s giua query -> khong can" % ten, can_cua([dong_query], snap) == [])
        check("1 %s trong ngay productionOrder khong pk -> khong can" % ten, can_cua([dong_po], snap) == [])
    # method / nha may la
    check("1 method G+E Kirin+T -> khong can",
          can_cua(["DJVN G%sT %s?factoryPks=DJVN1-13" % (chr(0x415), IN)], snap) == [])
    check("1 nha may DJVN co a Kirin -> khong can",
          can_cua(["DJV%s GET %s?factoryPks=DJVN1-13" % (chr(0x41D), IN)], snap) == [])
    # byte UTF-8 hong qua doc_log -> U+FFFD giua path -> bo
    p = os.path.join(tmp, "hong.log")
    with open(p, "wb") as f:
        f.write(b"DJVN GET /api/rest/v1/insp\xe2\x80ection/search?factoryPks=DJVN1-13\n")
        f.write(("DJVN GET %s?%s\n" % (PO, Q46)).encode())
    kq = nap.loc(nap.doc_log([p]), snap)
    check("1 byte hong -> chi TG46 vao can", [it["key"] for it in kq["can"]] == [KHOA_TG46])
    check("1 byte hong -> ly do 'ky tu la trong url'", kq["bo"].get("ky tu la trong url") == 1)
    # ranh gioi: NBSP / BOM / U+3000 o dau dong / giua truong van nhan (khong hoi quy T2.3)
    for ten, cp in (("NBSP", 0xA0), ("BOM", 0xFEFF), ("U+3000", 0x3000)):
        dong = "%sDJVN%sGET %s?%s" % (chr(cp), chr(cp), PO, Q46)
        check("1 %s o ranh gioi truong -> TG46 van can" % ten,
              [it["key"] for it in can_cua([dong], snap)] == [KHOA_TG46])
    # %XX trong query la ASCII -> duoc (Sun ma hoa tieng Viet); in tom_tat khong lo gia tri
    kq = can_cua(["DJVN GET %s?factoryPks=DJVN1-13&featureCode=%%E2%%80%%AE" % IN], snap)
    check("1 %E2%80%AE (RLO ma hoa) trong query -> van can (ASCII)", len(kq) == 1)
    check("1 tom_tat khong chua ky tu RLO", chr(0x202E) not in nap.tom_tat(kq[0]))

    # --- 2. Loi 2 vong 2: productionOrder khong pk phai co du from+to dung dang ---
    xau = {
        "khong query": "", "chi ?": "?", "chi featureCode": "?featureCode=user.create",
        "thieu to": "?from=2026-08-01", "thieu from": "?to=2026-08-31", "from rong": "?from=&to=2026-08-31",
        "to rong": "?from=2026-08-01&to=", "from trung": "?from=2026-08-01&from=2026-08-01&to=2026-08-31",
        "From hoa": "?From=2026-08-01&to=2026-08-31", "to la chu": "?from=2026-08-01&to=today",
        "ngay 1 chu so": "?from=2026-8-1&to=2026-8-31", "so A-rap ma hoa":
            "?from=%D9%A2%D9%A0%D9%A2%D9%A6-08-01&to=2026-08-31",
        "NUL ma hoa trong to": "?from=2026-08-01&to=2026-08-31%00", "to cat cut": "?from=2026-08-01&to=2026-08-3",
        "to co Z": "?from=2026-08-01&to=2026-08-31T00:00:00Z", "from= dai khong '='": "?from&to=2026-08-31",
        "fromx": "?fromx=2026-08-01&to=2026-08-31",
    }
    for ten, q in xau.items():
        check("2 PO khong pk %s -> khong can" % ten, can_cua(["DJVN GET %s%s" % (PO, q)], snap) == [])
    check("2 PO khong pk khoang ngay du nhung duong co / cuoi -> khong can",
          can_cua(["DJVN GET %s/?%s" % (PO, Q46)], snap) == [])
    check("2 PO khong pk duong chu thuong -> khong can",
          can_cua(["DJVN GET /api/rest/v1/productionorder/search?%s" % Q46], snap) == [])
    check("2 inspection khong pk du ngay -> khong can (mien tru chi cho PO)",
          can_cua(["DJVN GET %s?from=2026-08-01&to=2026-08-31" % IN], snap) == [])
    check("2 PO factoryPk rong -> khong can", can_cua(["DJVN GET %s?%s&factoryPk=" % (PO, Q46)], snap) == [])
    check("2 PO factoryPk cheo nha may -> khong can",
          can_cua(["TMS GET %s?%s&factoryPk=DJVN1-13" % (PO, Q46)], snap) == [])

    # --- 3. TG46 dung khoa; _co_khoang_ngay cac ca bien ---
    kq = can_cua(["DJVN GET %s?%s" % (PO, Q46)], snap)
    check("3 TG46 -> dung 1 can, khoa %s" % KHOA_TG46, [it["key"] for it in kq] == [KHOA_TG46])
    check("3 TG46 khoa = mr._key tinh doc lap",
          mr._key("DJVN", PO, [("from", "2026-08-01"), ("to", "2026-08-31"), ("featureCode", "user.create")])
          == KHOA_TG46)
    check("3 TG46 dong TMS -> khoa khac, nha may TMS",
          [(it["factory"], it["key"] != KHOA_TG46) for it in can_cua(["TMS GET %s?%s" % (PO, Q46)], snap)]
          == [("TMS", True)])
    check("3 from == to -> can", len(can_cua(["DJVN GET %s?from=2026-08-01&to=2026-08-01" % PO], snap)) == 1)
    enc = "DJVN GET %s?from=2026%%2D08%%2D01&to=2026%%2D08%%2D31&featureCode=user.create" % PO
    kq = can_cua([enc], snap)
    check("3 %2D -> can, cung khoa TG46 (proxy cung parse_qsl)", [it["key"] for it in kq] == [KHOA_TG46])
    check("3 %2D + ban thuong -> khu trung con 1",
          len(can_cua([enc, "DJVN GET %s?%s" % (PO, Q46)], snap)) == 1)
    check("3 thu tu tham so dao -> cung khoa TG46",
          [it["key"] for it in can_cua(["DJVN GET %s?featureCode=user.create&to=2026-08-31&from=2026-08-01"
                                        % PO], snap)] == [KHOA_TG46])
    check("3 ranh gioi nam 2026-12-31..2027-01-01 -> can",
          len(can_cua(["DJVN GET %s?from=2026-12-31&to=2027-01-01" % PO], snap)) == 1)
    check("3 '+' (dau cach) + gio -> can",
          len(can_cua(["DJVN GET %s?from=2026-08-01+00:00:00&to=2026-08-31+23:59:59" % PO], snap)) == 1)
    # Nen sua sau: chi kiem DANG, khong kiem ngay co that / thu tu / do dai
    ghi_nhan("3 ngay khong co that 2026-02-30 vao can",
             len(can_cua(["DJVN GET %s?from=2026-02-01&to=2026-02-30" % PO], snap)))
    ghi_nhan("3 ngay 9999-99-99 vao can", len(can_cua(["DJVN GET %s?from=9999-99-99&to=9999-99-99" % PO], snap)))
    ghi_nhan("3 from > to vao can", len(can_cua(["DJVN GET %s?from=2026-08-31&to=2026-08-01" % PO], snap)))
    ghi_nhan("3 khoang 1900..2999 vao can",
             len(can_cua(["DJVN GET %s?from=1900-01-01&to=2999-12-31" % PO], snap)))
    ghi_nhan("3 PO CO pk nhung KHONG ngay vao can (hanh vi B53a5, ngoai mien tru)",
             len(can_cua(["DJVN GET %s?factoryPk=DJVN1-13" % PO], snap)))
    # Da co ban ghi -> da_co, khong can
    da = os.path.join(snap, "DJVN", KHOA_TG46 + ".json.gz")
    open(da, "wb").close()
    kq = nap.loc(["DJVN GET %s?%s" % (PO, Q46), enc], snap)
    check("3 TG46 da co ban ghi -> da_co 1, can 0", kq["da_co"] == 1 and kq["can"] == [])
    os.remove(da)

    # --- 4. _TEN_BIET / _duong_in / tom_tat / ghi khong lo ---
    hex40 = "0123456789abcdef" * 2 + "01234567"
    it = {"factory": "DJVN", "path": IN, "key": "x",
          "query": "factoryPks=DJVN1-13&%s=1&from=2026-08-01&to=2026-08-31&featureCode=u.secret" % hex40}
    s = nap.tom_tat(it)
    check("4 ten hex40 bi che", hex40 not in s and "***" in s)
    check("4 gia tri featureCode khong in", "u.secret" not in s)
    check("4 from/to/pk van in", "from=2026-08-01" in s and "factoryPks=DJVN1-13" in s)
    for doan in ("eyJhbGciOiJIUzI1NiJ9", "gsk_abc123", "Bearer_x", "BEARERabc", "a" * 31, "x.y", "%41"):
        s = nap._duong_in("/api/rest/v1/%s/search" % doan)
        check("4 _duong_in che doan %r" % doan[:12], doan not in s and "/api/rest/v1/***/search" == s)
    check("4 _duong_in giu duong that", nap._duong_in(PO) == PO)
    check("4 _duong_in giu supplier-stock-report",
          nap._duong_in("/api/rest/v1/supplier-stock-report") == "/api/rest/v1/supplier-stock-report")
    tok30 = "a" + "0123456789abcdef0123456789abc"
    ghi_nhan("4 doan duong 30 ky tu khong tien to (token ngan) van in", tok30 in nap._duong_in("/a/" + tok30))
    # ten Sun that su gui (templates.yaml / mes_api_adapter) nhung khong trong _TEN_BIET -> in *** (an toan)
    thieu = [t for t in ("linePks", "modelId", "prodStatus", "processType", "plantPks", "processPks", "teamPks",
                         "groupPks", "partPks", "poNo", "serialLabelNo", "modelName", "view", "prodOrderNo",
                         "statusCode", "materialType", "grStatus", "giStatuses") if t not in nap._TEN_BIET]
    ghi_nhan("4 ten Sun gui nhung thieu trong _TEN_BIET (in ***)", ",".join(thieu))
    for t in thieu:
        check("4 ten thieu %s -> in *** chu khong in ten la" % t, nap._ten_in(t) == "***")
    # ghi: khong in query / header; url gui di = proxy + path + ? + query nguyen van
    goi = []

    class R:
        status_code = 200

    def get(url, headers=None, timeout=None):
        goi.append((url, headers))
        return R()

    item = {"factory": "DJVN", "method": "GET", "path": PO, "query": Q46 + "&x=Bearer_eyJsecret", "key": "k"}
    (kq, out) = chay(nap.ghi, [item], {"DJVN": "http://p:1", "TMS": "http://q:2"}, 20, "Bearer eyJTOKEN", get)
    check("4 ghi gui dung url", goi and goi[0][0] == "http://p:1" + PO + "?" + Q46 + "&x=Bearer_eyJsecret")
    check("4 ghi khong in token / query", "eyJ" not in out and "user.create" not in out and "Bearer" not in out)
    # url co '#'
    check("4 url co # -> khong can", can_cua(["DJVN GET %s?%s#x" % (PO, Q46)], snap) == [])
    check("4 # ma hoa %23 trong gia tri -> van can (ASCII, khong la fragment)",
          len(can_cua(["DJVN GET %s?factoryPks=DJVN1-13&featureCode=a%%23b" % IN], snap)) == 1)

    # --- 5. Tran: nhieu dong hop le -> ghi khong vuot tran ---
    nhieu = ["DJVN GET %s?from=2026-08-%02d&to=2026-08-%02d" % (PO, d, d) for d in range(1, 29)]
    kq = nap.loc(nhieu, snap)
    goi.clear()
    (r, _) = chay(nap.ghi, kq["can"], {"DJVN": "http://p:1", "TMS": "http://q:2"}, 20, "Bearer x", get)
    check("5 28 dong can, tran 20 -> goi 20, bo 8", len(goi) == 20 and r["bo_qua_tran"] == 8)
finally:
    shutil.rmtree(tmp)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, cases))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
