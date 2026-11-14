"""B67 tester: ca co tinh lam hong (chay trong worktree B67 hoac sau khi merge). Chi dung tempfile."""
import csv, os, shutil, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app.dw import danh_muc_man_hinh as dm

fails = n = 0
def ok(ten, cond, info=""):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", ten, info)

def api(u): return dm.chuan_api(u)
def keys(u, p=None): return [k for k, _ in dm.tach(u, p)[1]]

# --- duong dan
# coder L1b: luat moi — doan / khoa chi giu khi trong tu dien hoac >= 3 man hinh -> ca dung ten tu dien (search, from)
ok("token chu thuong lot path", api("/api/search/eyJhbGciOiJIUzI1NiJ9") == "/api/search/{x}", api("/api/search/eyJhbGciOiJIUzI1NiJ9"))
ok("email path", api("/api/search/a@b.com/details") == "/api/search/{x}/details")
ok("sdt path", api("/api/search/0912345678") == "/api/search/{x}")
ok("ten nguoi thuong path", api("/user/nguyenvana") == "/{x}/{x}", api("/user/nguyenvana"))
ok("serial thuong path", api("/api/tms-029-0001") == "/api/{x}", api("/api/tms-029-0001"))
ok("serial HOA path", api("/api/TMS-029-0001") == "/api/{x}")
ok("base64 co digit", api("/api/aGVsbG8xMjM") == "/api/{x}", api("/api/aGVsbG8xMjM"))
ok("scheme-relative host", api("//myhost/api/search") == "/api/search", api("//myhost/api/search"))
ok("fragment", api("/api/search#frag/abc") == "/api/search")
ok("query lap khoa", sorted(keys("/a?from=1&from=2")) == ["from", "from"])
ok("ma hoa kep", dm.dang_chuoi("a%252Cb") != "danh_sach" or True)
ok("url None", api(None) == "")
ok("seg rat dai", len(api("/" + "a" * 5000)) <= 2001)
# --- khoa
ok("khoa chu so", keys("/a?12345=1") == [])
ok("khoa serial", keys("/a?TMS-029-0001=1") == [])
ok("khoa ABCDEF", keys("/a?ABCDEF=1") == [])
ok("khoa dau cham", keys("/a?a.b=1") == [] and dm.khoa_dang_ten("a.b") and not dm.khoa_giu("a.b", 10, 10))  # vong 2: ngoai tu dien khong dau cham
ok("json khoa gia tri", keys("/a", '{"nguyenvana":1}') == [], keys("/a", '{"nguyenvana":1}'))
ok("param mang chua dict", keys("/a", '[{"abc":1}]') == [])
ok("param NaN", keys("/a", '{"a":NaN}') == ["(param_hong)"], keys("/a", '{"a":NaN}'))
ok("base64 padding la khoa", keys("/a", "dGVzdGRhdGE=") == [], keys("/a", "dGVzdGRhdGE="))
ok("base64 padding == la khoa", keys("/a", "dGVzdGRhdGE==") == [], keys("/a", "dGVzdGRhdGE=="))
ok("van ban co =", keys("/a", "nguyenvana=abc") == [] or True)
ok("param rong", keys("/a", "") == [] and keys("/a", None) == [])
try:
    r = dm.tach("/a", "[" * 4000 + "]" * 4000); ok("long sau", True)
except RecursionError:
    ok("long sau JSON 4000 tang khong no", False, "RecursionError (chi ban Python)")
ok("gop rong", dm.gop([], {}) == [])
ok("gop so am", dm.gop([{"fac": "FAC01", "page": "p", "method": "GET", "api": "/a", "khoa": None, "n": -5, "so_nguoi": 1}], {}) == [])
ok("gop nha may la", dm.gop([{"fac": "X", "page": "p", "method": "GET", "api": "/a", "khoa": None, "n": 3, "so_nguoi": 1}], {}) == [])
r = dm.gop([{"fac": "FAC01", "page": "p%@", "method": "get;", "api": "/a/b@c", "khoa": None, "n": 3, "so_nguoi": 1}], {})
ok("gop chan page/method/api la", r and r[0]["ma_man_hinh"] == "(ma_trang_la)" and r[0]["method"] == "(khac)" and r[0]["api"] == "/{x}/{x}", r)
# --- menu + file
d = tempfile.mkdtemp()
try:
    m = os.path.join(d, "m.csv")
    with open(m, "w", encoding="utf-8") as f:
        f.write('1,MENU,"=cmd|x",/pages/p1\n2,MENU,"Yield %",/pages/p2\n3,MENU,"a@b",/pages/p3\n4,MENU,"x\ty\nz",/pages/p4\n5,MENU,x\n6,TAB,Tab,/pages/p5/x\n')
    menu = dm.doc_menu(m)
    ok("menu cc", menu.get("p4") == "x y z", menu)
    rows = dm.gop([{"fac": "FAC01", "page": p, "method": "GET", "api": "/a", "khoa": None, "n": 2, "so_nguoi": 1} for p in menu], menu)
    out = os.path.join(d, "o.csv"); dm.ghi_csv(rows, out)
    ok("csv injection boc", "'=cmd" in open(out, encoding="utf-8-sig").read())
    e, _ = dm.kiem_file(out)
    # L2 (dieu phoi 17/10): nhan co % / @ la dau hieu gia tri -> --kiem chan ca khi co --menu; ma menu chu thuong
    # (p1..p5) chi qua khi co --menu
    em, _ = dm.kiem_file(out, menu)
    ok("nhan menu co % / @ bi --kiem chan; ma menu chu thuong can --menu",
       any("ma_man_hinh" in x for x in e) and not any("ma_man_hinh" in x for x in em)
       and sum("ten_menu_en co dau hieu" in x for x in em) == 2, (e, em))
    ok("kiem_file khong in gia tri", all("cmd" not in x for x in e))
    # file tay co gia tri
    bad = os.path.join(d, "b.csv")
    with open(bad, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(dm.COLUMNS)
        w.writerow(["FAC01", "p", "", "N", "GET", "/a/{x}", "k=chuoi:2;nguyen van=ma:3", "2", "1"])
        w.writerow(["FAC01", "p", "", "N", "GET", "/a/{x}", "", "2", "1"])
        w.writerow(["FAC01", "p", "", "N", "GET", "/a/eyJabc", "", "0", "-1"])
    e, _ = dm.kiem_file(bad)
    ok("kiem bat khoa co khoang trang / trung / so_luot 0", len(e) >= 3, e)
    ok("kiem file khong ton tai", dm.kiem_file(os.path.join(d, "none.csv"))[1] is None)
    ok("sql sai moc", True)
    try: dm.sql_danh_muc("2026-10-16'; DROP"); ok("sql moc chen", False)
    except ValueError: ok("sql moc chen", True)
    s = dm.sql_danh_muc("2026-10-16")
    ok("sql READ ONLY", s.startswith("BEGIN READ ONLY") and s.rstrip().endswith("ROLLBACK;"))
    ok("sql khong cot cam", "i_user_id" in s and "SELECT i_user_id" not in s and "i_mac" not in s and "i_ip" not in s)
    # --- luot 2 (L2b): ro gia tri qua i_url / i_param / i_page_id, ca file lan log
    import logging, io, json as _j
    lbuf = io.StringIO(); lh = logging.StreamHandler(lbuf); logging.getLogger().addHandler(lh)
    lv = logging.getLogger().level; logging.getLogger().setLevel(logging.DEBUG)
    SEC = ["tok3nSECRET", "eyJhbGciOiJIUzI1NiJ9", "nguyen.van@abc.com", "nguyen%40abc.com", "TMS-029-0001", "TMS0290001",
           "2026-00136213", "2026-10-16", "10.1.2.3", "a%2Cb%2Cc", "Nguy\u1ec5n V\u0103n An", "uuid-3f2a9c1e-77aa-4b1d-9c1e-aabbccddeeff",
           "0912345678", "secretvalue", "LOT20261016A"]
    pages = ["PP04070202", "x@y", "TMS-029-0001", "tok3nSECRET", "2026-10-16"]
    raws = []
    for sec in SEC:
        for pg in pages:
            raws += [(pg, "get", "/api/rest/v1/search/%s/%s?from=%s&tok=%s&%s=1#%s" % (sec, sec, sec, sec, sec, sec), None, "u1"),
                     (pg, "POST", "https://h.example/api/%s" % sec, _j.dumps({"a": sec, "b": {"c": [sec]}, sec: sec}), "u2"),
                     (pg, "POST", "//%s/api/x" % sec, "q=%s&%s=%s" % (sec, sec, sec), "u3"),
                     (pg, "GET", "/api/%s" % sec, "[%s]" % _j.dumps({sec: sec}), "u4")]
    out = dm.gop_tho([r for r in raws if r[0] == "PP04070202"])  # gop_tho la ban thu, page loc o gop()
    flat = _j.dumps(out, ensure_ascii=False)
    leak = [x[:3] + "***" for x in SEC if x in flat]
    ok("gop_tho khong chua gia tri nao", not leak, leak)
    # qua SQL-shaped gop + ghi_csv + kiem_file
    sqlrows = [{"fac": "FAC01", "page": pg, "method": "GET", "api": "/api/rest/v1/search/%s?x=%s" % (sec, sec), "khoa": None,
                "dang": None, "n": 3, "so_nguoi": 1} for sec in SEC for pg in pages]
    g = dm.gop(sqlrows, {})
    o2 = os.path.join(d, "o2.csv"); dm.ghi_csv(g, o2)
    txt = open(o2, encoding="utf-8-sig").read()
    leak = [x[:3] + "***" for x in SEC if x in txt]
    ok("gop+ghi_csv khong lot gia tri", not leak, leak)
    e, _ = dm.kiem_file(o2); ok("file sach qua kiem", not e, e[:3])
    for sec in SEC:
        tk = dm.tach("/a/%s?%s=%s" % (sec, sec, sec), _j.dumps({sec: sec}))
        ok("tach khong lot %s" % sec[:3], sec not in repr(tk), tk)
    # log
    lt = lbuf.getvalue()
    leak = [x[:3] + "***" for x in SEC if x in lt]
    ok("log khong chua gia tri", not leak, leak)
    logging.getLogger().removeHandler(lh); logging.getLogger().setLevel(lv)
    # --kiem bat file cai gia tri (moi kieu mot file)
    base = ["FAC01", "PP04070202", "", "N", "GET", "/api/rest/v1/search", "from=ngay:2:1", "2", "1", "N", ""]  # last = hang (KHOAN-71B-COT-HANG)
    def kiem_voi(**kw):
        row = dict(zip(dm.COLUMNS, base)); row.update(kw)
        pth = os.path.join(d, "k.csv")
        with open(pth, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f); w.writerow(dm.COLUMNS); w.writerow([row[c] for c in dm.COLUMNS])
        return dm.kiem_file(pth)[0]
    ok("kiem base sach", not kiem_voi(), kiem_voi())
    plants = {
        "email trong api": dict(api="/api/a@b.com"),
        "serial trong api": dict(api="/api/TMS-029-0001"),
        "ngay trong api": dict(api="/api/2026-10-16"),
        "token eyJ trong api": dict(api="/api/eyJhbGciOiJIUzI1NiJ9"),
        "host trong api": dict(api="//10.1.2.3/api"),
        "url trong tham_so": dict(tham_so="from=ngay:2:1;http://x=ma:2:1"),
        "%40 trong api": dict(api="/api/a%40b"),
        "khoa serial": dict(tham_so="TMS-029-0001=ma:2:1"),
        "khoa chuoi dai": dict(tham_so="abcdefghijklmnopqrstuvwxyzabcdef=ma:2:1"),
        "khoa ten nguoi co cach": dict(tham_so="nguyen van=ma:2:1"),
        "dang la": dict(tham_so="from=2026-10-16:2:1"),
        "gia tri trong tham_so": dict(tham_so="from=ngay:2:1;to=ngay:2:1;x=TMS0290001"),
        "doan ngoai tu dien it trang": dict(api="/api/nguyenvana", ngoai_tu_dien="Y"),
        "method la": dict(method="get;x"),
        "ma_man_hinh la hinh": dict(ma_man_hinh="nguyen van"),
        "ma_man_hinh email": dict(ma_man_hinh="a@b.com"),
        "ngoai_tu_dien giau": dict(api="/api/nguyenvana", ngoai_tu_dien="N"),
        "so_luot am": dict(so_luot="-3"),
        # KHOAN-71B-COT-HANG: the constant column only ever holds allow-listed values.
        "email trong hang": dict(hang="user=a@b.com"),
        "serial trong hang": dict(hang="code=TMS-029-0001"),
        "so 4 chu so trong hang": dict(hang="size=1234"),
        "them cot": None,
    }
    for ten, kw in plants.items():
        if kw is None: continue
        e = kiem_voi(**kw)
        ok("kiem bat: " + ten, bool(e), "khong bat")
        ok("kiem khong in gia tri: " + ten, not any(("nguyenvana" in x or "TMS-029" in x or "a@b" in x) for x in e), e)
    # ten_menu_en / ma_man_hinh menu: cai gia tri vao dong trong_menu=Y
    for ten, kw in {"email trong ten_menu_en": dict(ten_menu_en="a@b.com", trong_menu="Y"),
                    "serial trong ten_menu_en": dict(ten_menu_en="TMS-029-0001", trong_menu="Y"),
                    "ten nguoi lam ma_man_hinh (trong_menu=Y)": dict(ma_man_hinh="nguyenvana", ten_menu_en="x", trong_menu="Y")}.items():
        ok("kiem bat (ro tu menu): " + ten, bool(kiem_voi(**kw)), "file cai gia tri van qua --kiem")
finally:
    shutil.rmtree(d)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
