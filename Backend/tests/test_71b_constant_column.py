"""KHOAN-71B-COT-HANG (GS E236): cot `hang` luu GIA TRI CO DINH cua tham so.

Luat (chu SP 14/11): ghi gia tri khi >= 95% luot cua dong (man, method, api) gui cung MOT gia tri
VA gia tri qua bo loc allow-list: (1) 'true'/'false'; (2) so nguyen khong dau 1-3 chu so;
(3) tu dang ten (chu cai, gach noi giua chu, khong chu so) do >= 10 nguoi KHAC NHAU gui.
Khong bao gio ghi ten nguoi / email / ma / serial. Ky vong viet tu de bai; du lieu la log GIA
tu viet tay (khong du lieu that, khong ten that). Chay: python tests/test_71b_constant_column.py
(tu thu muc Backend). Khong Postgres / MES / Groq: chay qua gop_tho (ban Python cua SQL) + gop + kiem.
"""
import importlib.util
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app.dw import danh_muc_man_hinh as dm  # noqa: E402

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "dw", "danh_muc_man_hinh.py")
PAGE = "PP01010101"
USERS12 = ["u%02d" % i for i in range(1, 13)]


def chay(mod, in_ra=True) -> tuple:
    st = {"f": 0, "n": 0}

    def check(name, cond):
        st["n"] += 1
        if not cond:
            st["f"] += 1
            if in_ra:
                print("SAI ", name)

    def hang_of(rows):
        tho = mod.gop_tho(rows)
        for r in tho:
            r["fac"] = "FAC01"
        out = mod.gop(tho, {})
        return {(r["ma_man_hinh"], r["api"]): r.get("hang", "<thieu cot>") for r in out}

    def hits(api, qs, users, n, param=None):
        return [(PAGE, "GET", api + ("?" + qs if qs else ""), param, users[i % len(users)])
                for i in range(n)]

    check("hang so ti le = 0.95", mod.CONSTANT_SHARE_MIN == 0.95)
    check("hang so so chu so toi da = 3", mod.CONSTANT_NUMBER_DIGITS_MAX == 3)
    check("cot hang o cuoi, thu tu cot cu giu nguyen",
          mod.COLUMNS[-1] == "hang" and mod.COLUMNS[:3] == ["nha_may", "ma_man_hinh", "ten_menu_en"])
    cv = mod.constant_value
    check("true/false qua loc khong can nguoi", cv("true", 0) == "true" and cv("false", 0) == "false")
    check("so 1-3 chu so qua loc", cv("0", 0) == "0" and cv("20", 0) == "20" and cv("999", 0) == "999")
    check("so 4 chu so bi chan", cv("1234", 12) is None)
    check("so am / so thap phan bi chan", cv("-1", 12) is None and cv("1.5", 12) is None)
    check("email bi chan", cv("a@b.com", 12) is None)
    check("ma co chu so bi chan", cv("ABC123", 12) is None and cv("A-1001", 12) is None)
    check("serial dang ma dai bi chan", cv("SN2026ABCD1234", 12) is None)
    check("tu dang ten: 9 nguoi chan, 10 nguoi qua",
          cv("dailyreport", 9) is None and cv("dailyreport", 10) == "dailyreport")
    check("tu dang ten co gach noi qua, co chu so chan",
          cv("daily-report", 10) == "daily-report" and cv("daily2report", 10) is None)
    check("gia tri rong bi chan", cv("", 12) is None and cv(None, 12) is None)
    api = "/api/rest/v1/production/search-v2"
    h = hang_of(hits(api, "binDisplay=true&page=0&size=20", USERS12, 20))
    check("binDisplay=true 100% + page=0 + size=20 -> hang day du, sap theo khoa",
          h.get((PAGE, api)) == "binDisplay=true;page=0;size=20")
    api_j = "/api/rest/v1/production/detail"
    h = hang_of(hits(api_j, None, USERS12, 20, param='{"binDisplay": true, "size": 20}'))
    check("JSON: true / so nguyen -> hang", h.get((PAGE, api_j)) == "binDisplay=true;size=20")
    api = "/api/equipment/search"
    h = hang_of(hits(api, "modelCode=ABC123&lotNo=A-1001&serialNo=SN2026ABCD1234&contact=a@b.com", USERS12, 20))
    check("ma / serial / email 100% luot -> hang rong", h.get((PAGE, api)) == "")
    api = "/api/equipment/detail"
    h = hang_of(hits(api, "size=1234", USERS12, 24) + hits(api, "size=20", USERS12, 1))
    check("so 4 chu so 96% luot -> khong ghi", h.get((PAGE, api)) == "")
    api = "/api/report/search"
    h = hang_of(hits(api, "view=dailyreport", USERS12[:9], 20))
    check("tu dang ten do 9 nguoi gui (100% luot) -> khong ghi", h.get((PAGE, api)) == "")
    api = "/api/report/detail"
    h = hang_of(hits(api, "view=dailyreport", USERS12[:1], 50))
    check("cung 1 nguoi gui tu dang ten 50 lan -> khong ghi", h.get((PAGE, api)) == "")
    api = "/api/files/search"
    h = hang_of(hits(api, "view=dailyreport", USERS12[:10], 20))
    check("tu dang ten do 10 nguoi gui 100% -> ghi", h.get((PAGE, api)) == "view=dailyreport")
    api = "/api/files/detail"
    h = hang_of(hits(api, "page=-1&size=20.5", USERS12, 20))
    check("so am / so thap phan 100% -> hang rong", h.get((PAGE, api)) == "")
    api = "/api/mes/search"
    h = hang_of(hits(api, "page=0", USERS12, 19) + hits(api, "page=1", USERS12, 1))
    check("95% luot cung gia tri -> ghi", h.get((PAGE, api)) == "page=0")
    api = "/api/mes/detail"
    h = hang_of(hits(api, "page=0", USERS12, 47) + hits(api, "page=1", USERS12, 3))
    check("94% luot cung gia tri -> khong ghi", h.get((PAGE, api)) == "")
    good = {"nha_may": "FAC01", "ma_man_hinh": PAGE, "ten_menu_en": "", "trong_menu": "N",
            "method": "GET", "api": "/api/rest/v1/production/search-v2",
            "tham_so": "page=so:20:12;view=chuoi:20:12", "so_luot": "20", "so_nguoi": "12",
            "ngoai_tu_dien": "N", "hang": "page=0;view=dailyreport"}
    check("kiem_dong: hang hop le -> khong loi", mod.kiem_dong(dict(good), 2) == [])
    check("kiem_dong: hang chua so 4 chu so -> loi",
          len(mod.kiem_dong(dict(good, hang="page=1234"), 2)) == 1)
    check("kiem_dong: hang chua email -> loi",
          len(mod.kiem_dong(dict(good, hang="contact=a@b.com"), 2)) == 1)
    check("kiem_dong: hang chua ma co chu so -> loi",
          len(mod.kiem_dong(dict(good, hang="modelCode=ABC123"), 2)) == 1)
    check("kiem_dong: hang rong -> khong loi", mod.kiem_dong(dict(good, hang=""), 2) == [])
    check("kiem_bang: tu dang ten trong hang nhung dong chi 9 nguoi -> loi",
          len(mod.kiem_bang([dict(good, so_nguoi="9", tham_so="view=chuoi:20:9")])) == 1)
    check("kiem_bang: tu dang ten trong hang, dong 12 nguoi -> khong loi",
          mod.kiem_bang([dict(good)]) == [])
    d = tempfile.mkdtemp(prefix="sun_71bhang_")
    try:
        import csv as _csv
        p_old = os.path.join(d, "cu.csv")
        with open(p_old, "w", encoding="utf-8-sig", newline="") as f:
            w = _csv.writer(f)
            w.writerow(mod.COLUMNS[:-1])
            w.writerow([good[c] for c in mod.COLUMNS[:-1]])
        errs, rows = mod.kiem_file(p_old)
        check("kiem_file: CSV cu thieu cot hang van doc duoc, hang rong",
              errs == [] and rows and rows[0].get("hang") == "")
        p_bad = os.path.join(d, "xau.csv")
        with open(p_bad, "w", encoding="utf-8-sig", newline="") as f:
            w = _csv.writer(f)
            w.writerow(mod.COLUMNS)
            w.writerow([dict(good, hang="page=1234")[c] for c in mod.COLUMNS])
        check("kiem_file: file moi co gia tri hang sai loc -> loi", mod.kiem_file(p_bad)[0] != [])
    finally:
        shutil.rmtree(d)
    return st["f"], st["n"]


def dot_bien(ten, pairs) -> int:
    src = open(SRC, encoding="utf-8").read()
    for cu, _moi in pairs:
        if src.count(cu) != 1:
            print("SAI  dot bien %s: khong tim thay dung 1 cho de sua: %r" % (ten, cu[:40]))
            return -1
    for cu, moi in pairs:
        src = src.replace(cu, moi)
    d = tempfile.mkdtemp(prefix="sun_71bhang_db_")
    try:
        p = os.path.join(d, "dm_dot_bien.py")
        with open(p, "w", encoding="utf-8") as f:
            f.write(src)
        spec = importlib.util.spec_from_file_location("dm_dot_bien_%d" % abs(hash(ten)), p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        try:
            f_, _ = chay(m, in_ra=False)
        except Exception:
            f_ = 1
        return f_
    finally:
        shutil.rmtree(d)


fails, n = chay(dm)
DOT_BIEN = [
    ("ha nguong ti le 0.95 -> 0.94", [("CONSTANT_SHARE_MIN = 0.95", "CONSTANT_SHARE_MIN = 0.94")]),
    ("tang so chu so 3 -> 4", [("CONSTANT_NUMBER_DIGITS_MAX = 3", "CONSTANT_NUMBER_DIGITS_MAX = 4")]),
    ("bo dieu kien >= 10 nguoi cho tu dang ten",
     [("if distinct_users >= SEGMENT_MIN_DISTINCT_USERS and re.fullmatch(SEG_NGOAI, v):",
       "if re.fullmatch(SEG_NGOAI, v):")]),
    ("dem luot thay nguoi khac nhau o gop_tho",
     [("value_users.setdefault(hkey, set()).add(us)", "value_users.setdefault(hkey, set()).add(idx)")]),
]
for ten, pairs in DOT_BIEN:
    n += 1
    k = dot_bien(ten, pairs)
    if k <= 0:
        fails += 1
        print("SAI  dot bien '%s' khong lam test HONG (%d loi)" % (ten, k))
    else:
        print("dot bien '%s': do %d ca" % (ten, k))
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
