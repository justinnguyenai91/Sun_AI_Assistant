# -*- coding: utf-8 -*-
"""B43 — kiểm thử độc lập (tester) cho trang xem graph (app.dw.xem_graph). Python thuần, mkdtemp, không DB/MES.
Ca thêm ngoài test_xem_graph.py của coder: ranh 31/12-01/01, n_rows âm, tiếng Anh/Hàn qua JSON round-trip, chặn
cột cấm trên TOÀN FILE nguồn (không chỉ chuỗi SQL), ghi tệp hỏng giữa chừng giữ file cũ (mô phỏng mkstemp lỗi),
rò dữ liệu / tham chiếu ngoài trên file HTML mẫu thật (nếu có), nhà máy lạ qua toàn luồng main().
Chạy: python tests/test_xem_graph_tester.py (từ Backend). Thư mục tạm bằng tempfile.mkdtemp, xoá qua chính biến.
"""
import contextlib
import io
import json as _json
import os
import re
import shutil
import sys
import tempfile

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import xem_graph as xg  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    print(("DAT  " if cond else "SAI  ") + name)
    if not cond:
        fails += 1


# ----------------------------------------------------------------------------- T1 ranh 31/12 - 01/01
d = xg.dung_du_lieu([], [
    ["FAC01", "line", 1, "chua", "process", 2, 3, "2026-12-31", "2026-12-31"],
    ["FAC01", "line", 1, "chua", "process", 2, 2, "2027-01-01", "2027-01-01"],
])
e = d["nm"]["FAC01"]["e"][0]
check("T1 canh qua ranh 31/12-01/01: cong n, giu dau 31/12, cuoi 01/01", e[3:] == [5, "2026-12-31", "2027-01-01"])

# dong gui nguoc (01/01 truoc, 31/12 sau trong du lieu tho) van ra dung min/max, khong theo thu tu dong vao
d2 = xg.dung_du_lieu([], [
    ["FAC01", "line", 1, "chua", "process", 2, 1, "2027-01-01", "2027-01-01"],
    ["FAC01", "line", 1, "chua", "process", 2, 1, "2026-12-31", "2026-12-31"],
])
check("T1 thu tu dong vao nguoc van ra dung min/max",
      d2["nm"]["FAC01"]["e"][0][3:] == [2, "2026-12-31", "2027-01-01"])

# ----------------------------------------------------------------------------- T2 n_rows am
d3 = xg.dung_du_lieu([], [["FAC01", "line", 1, "chua", "process", 2, -7, None, None]])
check("T2 n_rows am: khong vo (chi hien so am, khong loi)", d3["nm"]["FAC01"]["e"][0][3] == -7)
# n_rows am gop voi n_rows duong khac dong cung khoa van cong dung (khong bi coi la "thieu" / bi loai)
d4 = xg.dung_du_lieu([], [
    ["FAC01", "line", 1, "chua", "process", 2, -7, None, None],
    ["FAC01", "line", 1, "chua", "process", 2, 10, None, None],
])
check("T2 n_rows am gop voi duong: tong dung (3)", d4["nm"]["FAC01"]["e"][0][3] == 3)
# mot canh am + mot canh khac co NaN van phai loi ro o buoc dung_html (khong de NaN lot qua chi vi co canh am)
d5 = xg.dung_du_lieu([], [
    ["FAC01", "line", 1, "chua", "process", 2, -7, None, None],
    ["FAC01", "line", 1, "chua", "process", 3, float("nan"), None, None],
])
try:
    xg.dung_html(d5, None)
    nan_loi = False
except ValueError:
    nan_loi = True
check("T2 canh am khong lam an NaN o canh khac", nan_loi)

# ----------------------------------------------------------------------------- T3 tieng Anh / Han qua JSON round-trip
ten_hon = ["Line ABC", "라인 1", "ライン A", "混合 mixed 혼합", "ＡＢＣ full-width", "ABC-한글-xyz"]
nut_hon = [["FAC01", "line", i + 1, "L%d" % i, t] for i, t in enumerate(ten_hon)]
dh = xg.dung_du_lieu(nut_hon, [])
page = xg.dung_html(dh, None)
m = re.search(r'<script type="application/json" id="du-lieu">(.*?)</script>', page, re.S)
back = _json.loads(m.group(1))
ten_ve = [x[3] for x in back["nm"]["FAC01"]["n"]]
check("T3 ten Anh/Han/toan kho giu nguyen qua JSON round-trip", ten_ve == ten_hon)
check("T3 phan JSON nhung la ASCII thuan (ensure_ascii=True, an toan moi trinh doc)",
      all(ord(c) < 128 for c in m.group(1)))

# ----------------------------------------------------------------------------- T4 cot cam tren TOAN FILE nguon
src_path = os.path.join(BACKEND, "app", "dw", "xem_graph.py")
with open(src_path, encoding="utf-8") as fh:
    src = fh.read()
# bo noi dung sau "#" tren moi dong truoc khi quet, tranh bao gia vi ten cot xuat hien trong chu thich
src_khong_cmt = "\n".join(l.split("#", 1)[0] for l in src.splitlines())
hit = [c for c in bc.FORBIDDEN_COLUMNS if re.search(r"\b%s\b" % re.escape(c), src_khong_cmt, re.I)]
check("T4 toan bo module khong nhac ten cot cam (ngoai chu thich): %r" % (hit,), hit == [])

# ----------------------------------------------------------------------------- T5 ghi tep: loi giua chung giu file cu
t = tempfile.mkdtemp(prefix="test_xem_graph_tester_")
try:
    ra = os.path.join(t, "xem.html")
    with open(ra, "w", encoding="utf-8") as fh:
        fh.write("BAN CU")
    _old_fdopen = os.fdopen

    def fdopen_hong(fd, *a, **kw):
        os.close(fd)
        raise OSError("dia day (gia)")

    os.fdopen = fdopen_hong
    try:
        loi_ghi = False
        try:
            xg.ghi(ra, "BAN MOI")
        except OSError:
            loi_ghi = True
    finally:
        os.fdopen = _old_fdopen
    con_tmp = [x for x in os.listdir(t) if x.endswith(".tmp")]
    with open(ra, encoding="utf-8") as fh:
        noi_dung_sau = fh.read()
    check("T5 ghi loi giua chung: nem OSError", loi_ghi)
    check("T5 ghi loi giua chung: file cu giu nguyen", noi_dung_sau == "BAN CU")
    check("T5 ghi loi giua chung: khong de tep .tmp sot lai", con_tmp == [])

    def run_hong(sql):
        raise bc.CoreError("mat ket noi (gia)")

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = xg.main(["--ra", ra, "--log-dir", t], run=run_hong)
    with open(ra, encoding="utf-8") as fh:
        check("T5b main loi DB: file cu nguyen", rc == 1 and fh.read() == "BAN CU")
    check("T5b main loi DB: khong con tep .tmp",
          not [x for x in os.listdir(t) if x.endswith(".tmp")])
finally:
    shutil.rmtree(t)

# ----------------------------------------------------------------------------- T6 nha may la qua CLI / toan luong main
rows_la = {"n": ['[["FAC99", "line", 1, "X", "Y"]]'], "e": ["[]"]}


def run_la(sql):
    return rows_la["n"] if "kg_node" in sql else rows_la["e"]


t2 = tempfile.mkdtemp(prefix="test_xem_graph_tester2_")
try:
    ra2 = os.path.join(t2, "xem.html")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = xg.main(["--ra", ra2, "--log-dir", t2], run=run_la)
    check("T6 nha may la tu DB -> main loi ro, ma 1", rc == 1 and "HONG" in buf.getvalue())
    check("T6 nha may la: khong ghi file ra", not os.path.exists(ra2))
finally:
    shutil.rmtree(t2)

# ----------------------------------------------------------------------------- T7 file HTML mau thuc (neu co) — chi doc
mau = os.path.abspath(os.path.join(BACKEND, "..", "_data", "bao_cao", "xem-graph.html"))
if os.path.isfile(mau):
    with open(mau, encoding="utf-8") as fh:
        thuc = fh.read()
    check("T7 file mau: khong tham chieu ngoai (http/src=/href=/@import/url()",
          not re.search(r"https?://|<link|@import|url\(|\bsrc\s*=\s*[\"']|\bhref\s*=", thuc, re.I))
    check("T7 file mau: khong <!--", "<!--" not in thuc)
    check("T7 file mau: dung 2 the <script / </script", thuc.lower().count("<script") == 2
          and thuc.lower().count("</script") == 2)
    check("T7 file mau: khong co email ro", not re.search(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", thuc))
    hit_cot = [c for c in bc.FORBIDDEN_COLUMNS if re.search(r"\b%s\b" % re.escape(c), thuc, re.I)]
    check("T7 file mau: khong nhac ten cot cam: %r" % (hit_cot,), hit_cot == [])
    check("T7 file mau: khong co NUL / surrogate", "\x00" not in thuc and "\ud800" not in thuc)
else:
    print("BO QUA file mau _data/bao_cao/xem-graph.html khong co (binh thuong — _data khong commit)")

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n))
sys.exit(1 if fails else 0)
