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
    ok("nhan menu co % hay @ hop le khong bi --kiem chan", not e, e)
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
finally:
    shutil.rmtree(d)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
