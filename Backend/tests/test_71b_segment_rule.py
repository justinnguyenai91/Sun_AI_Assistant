"""KHOAN-71B: luat GIU doan B67 theo NGUOI DUNG KHAC NHAU (GS E235, muc 4).

De bai: mot doan duong dan ngoai tu dien chi duoc giu khi duoc >= 10 nguoi dung KHAC NHAU dung;
duoi nguong thi bo thanh {x} (khong gop vao doan khac) va dem so doan bi bo. Khong dem luot,
khong dem man hinh. Ky vong viet tu de bai, du lieu la log GIA tu viet tay (khong du lieu that,
khong ten that). Chay: python tests/test_71b_segment_rule.py (tu thu muc Backend).
Khong Postgres / MES / Groq: chay qua gop_tho (ban Python cua SQL), gop, kiem_bang va chuoi SQL.
"""
import importlib.util
import logging
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from app.dw import danh_muc_man_hinh as dm  # noqa: E402

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "dw", "danh_muc_man_hinh.py")
PAGE = "PP01010101"
USERS10 = ["u%02d" % i for i in range(1, 11)]


def chay(mod, in_ra=True) -> tuple:
    """Moi kiem tra tren mot ban module (that hoac dot bien). Tra (so loi, so ca)."""
    st = {"f": 0, "n": 0}

    def check(name, cond):
        st["n"] += 1
        if not cond:
            st["f"] += 1
            if in_ra:
                print("SAI ", name)

    def totals(rows):
        return {r["api"] for r in mod.gop_tho(rows) if r["khoa"] is None}

    def log_rows(seg, users, page=PAGE, hits=1, tail="search"):
        return [(page, "GET", "/api/%s/%s" % (seg, tail), None, u) for u in users for _ in range(hits)]

    # --- nguong nguoi khac nhau qua gop_tho (log gia)
    check("hang so nguong = 10 nguoi khac nhau", mod.SEGMENT_MIN_DISTINCT_USERS == 10)
    check("doan_giu: 10 nguoi giu, 9 nguoi bo, 0 nguoi bo",
          mod.doan_giu("someseg", 10) and not mod.doan_giu("someseg", 9) and not mod.doan_giu("someseg", 0))
    check("10 nguoi khac nhau -> giu doan", totals(log_rows("alphaone", USERS10)) == {"/api/alphaone/search"})
    check("10 nguoi trai 10 man hinh -> giu doan",
          totals([("SCR%02d" % i, "GET", "/api/spreadseg/search", None, u)
                  for i, u in enumerate(USERS10)]) == {"/api/spreadseg/search"})
    check("9 nguoi khac nhau -> bo doan", totals(log_rows("betaone", USERS10[:9])) == {"/api/{x}/search"})
    check("1 nguoi lap 20 luot -> bo (dem nguoi, khong dem luot)",
          totals(log_rows("gammaone", ["u01"], hits=20)) == {"/api/{x}/search"})
    check("12 man hinh nhung chi 3 nguoi -> bo (khong dem man hinh)",
          totals([("SCR%02d" % i, "GET", "/api/deltaone/search", None, USERS10[i % 3])
                  for i in range(12)]) == {"/api/{x}/search"})
    # --- hai doan sat nhau khong bi gop dau/cuoi: dem rieng tung doan, giu / bo rieng theo vi tri
    rows = ([(PAGE, "GET", "/api/combohead/combotail", None, u) for u in USERS10[:3]]
            + [(PAGE, "GET", "/api/combohead/search", None, u) for u in USERS10[3:]])
    tt = totals(rows)
    check("doan dau du 10 nguoi giu, doan cuoi sat no chi 3 nguoi -> {x} dung vi tri",
          tt == {"/api/combohead/{x}", "/api/combohead/search"})
    # --- dem so doan bi bo (log canh bao cua gop_tho)
    class _Cap(logging.Handler):
        def __init__(self):
            super().__init__()
            self.msgs = []

        def emit(self, rec):
            self.msgs.append(rec.getMessage())

    lg = logging.getLogger("danh_muc_man_hinh")
    cap = _Cap()
    lg.addHandler(cap)
    try:
        mod.gop_tho(log_rows("dropaa", USERS10[:2]) + log_rows("dropbb", USERS10[:3]))
        bo = [int(m.group(1)) for m in (re.search(r"bo (\d+) doan", x) for x in cap.msgs) if m]
        check("dem so doan bi bo = 2", bo == [2])
        cap.msgs.clear()
        mod.gop_tho(log_rows("alphaone", USERS10))
        check("khong doan nao bi bo -> khong bao bo", not any("doan" in x for x in cap.msgs))
    finally:
        lg.removeHandler(cap)
    # --- cung luat trong SQL (lop 1): CTE doan dem nguoi khac nhau tren dong co trang, khong dem trang
    cte = mod.sql_danh_muc("2026-01-01").split("x AS NOT MATERIALIZED")[0]
    check("sql doan: dem nguoi dung khac nhau voi nguong cua hang so",
          "i_user_id" in cte and (">= %d" % mod.SEGMENT_MIN_DISTINCT_USERS) in cte)
    check("sql doan: khong con dem so trang cho doan", "count(DISTINCT nullif" not in cte)
    # --- lop 2 gop(): so_nguoi cua dong SQL quyet dinh doan (can duoi = so_nguoi lon nhat cua dong)
    def gop_api(so_nguoi):
        out = mod.gop([{"fac": "FAC01", "page": PAGE, "method": "GET", "api": "/api/layerseg/search",
                        "khoa": None, "dang": None, "n": 5, "so_nguoi": so_nguoi}], {})
        return {r["api"] for r in out}

    check("gop: dong co 10 nguoi -> giu doan", gop_api(10) == {"/api/layerseg/search"})
    check("gop: dong co 9 nguoi -> bo doan", gop_api(9) == {"/api/{x}/search"})
    # --- lop 3 kiem_bang(): tren file CSV, doan phai du nguong nguoi (so_nguoi cua dong chua doan)
    def kiem_api(so_nguoi):
        return mod.kiem_bang([{"nha_may": "FAC01", "ma_man_hinh": PAGE, "api": "/api/fileseg/search",
                                "tham_so": "", "so_nguoi": so_nguoi}])

    check("kiem_bang: doan 10 nguoi -> khong loi", kiem_api("10") == [])
    check("kiem_bang: doan 9 nguoi -> loi", len(kiem_api("9")) == 1)
    return st["f"], st["n"]


def dot_bien(ten, pairs) -> int:
    """Nap ban sao module da sua cac cho pairs va chay lai bo kiem; tra so loi (phai > 0)."""
    src = open(SRC, encoding="utf-8").read()
    for cu, _moi in pairs:
        if src.count(cu) != 1:
            print("SAI  dot bien %s: khong tim thay dung 1 cho de sua: %r" % (ten, cu[:40]))
            return -1
    for cu, moi in pairs:
        src = src.replace(cu, moi)
    d = tempfile.mkdtemp(prefix="sun_71b_db_")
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
    ("ha nguong 10 -> 9", [("SEGMENT_MIN_DISTINCT_USERS = 10", "SEGMENT_MIN_DISTINCT_USERS = 9")]),
    ("dem luot thay nguoi khac nhau",
     [("segment_users.setdefault(s, set()).add(us)", "segment_users.setdefault(s, list()).append(us)")]),
    ("dem man hinh thay nguoi khac nhau",
     [("segment_users.setdefault(s, set()).add(us)", "segment_users.setdefault(s, set()).add(page)")]),
    ("gop so nguoi cua moi doan thanh mot muc chung (dinh nham giua cac doan)",
     [("giu = {s for s in seen_segments if doan_giu(s, len(segment_users.get(s, ())))}",
       "giu = {s for s in seen_segments if doan_giu(s, max((len(v) for v in segment_users.values()), default=0))}")]),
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
