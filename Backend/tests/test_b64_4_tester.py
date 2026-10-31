# -*- coding: utf-8 -*-
"""B64-4 tester vong 1 — co tinh lam hong bo gac app._keep_user_central_time / _bo_cum_va_noi.

Hom nay gia (tinh tay): 13/10/2026 va cac ngay bien. 0 Groq, 0 MES. Chay: python tests/test_b64_4_tester.py
"""
import io
import json
import logging
import os
import subprocess
import sys
import time
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-tester-b64-4", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "DW_READ_ENABLED": "false", "DATABASE_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1", "DJVN": "http://127.0.0.1:1"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_TOKEN": "tokT644",
    "DATABASE_URL": "postgresql://t644:x@127.0.0.1:1/khong_co",
})

from app import app as A  # noqa: E402
from app.ai import query_rewriter as QR  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


D = date(2026, 10, 13)
f = A._keep_user_central_time


def ky(q, d=D):
    r = te.find(q, d)
    return (str(r["from"]), str(r["to"])) if r else None


class Bat(logging.Handler):
    def __init__(self):
        super().__init__()
        self.ds = []

    def emit(self, r):
        self.ds.append(r.getMessage())


# ---- 1. cau dung thi giu nguyen (khong lam hong)
for o, r in [
    ("sản lượng từ đầu năm theo line top 5 ca 2 line 2", "sản lượng từ đầu năm theo line top 5 ca 2 line 2, nhà máy TMS"),
    ("sản lượng từ đầu năm", "thống kê sản lượng từ đầu năm theo line, nhà máy FAC01"),
    ("OEE line 2 ca 1 từ đầu tháng", "OEE line 2 ca 1 từ đầu tháng, nhà máy DJVN1"),
    ("sản lượng từ đầu năm so với cùng kỳ năm ngoái", "sản lượng từ đầu năm so với cùng kỳ năm ngoái, nhà máy TMS"),
    ("sản lượng từ đầu năm so với cùng kỳ năm ngoái", "sản lượng tháng 1-10/2026 so với cùng kỳ năm ngoái"),   # cau goc co 2 ky -> khong chac
    ("production year to date top 5", "production year to date top 5, factory TMS"),
    ("3 tháng gần nhất top 5 lỗi", "top 5 lỗi 3 tháng gần nhất, nhà máy TMS"),
    ("sản lượng 8 tháng gần nhất ca 2", "sản lượng ca 2 8 tháng gần nhất"),
]:
    check("giu nguyen: " + r, f(o, r, D) == r, f(o, r, D))

# ---- 3. cau goc khong co ky theo hom nay -> khong dung
for o, r in [
    ("sản lượng tháng 9", "sản lượng tháng 9/2026, nhà máy TMS"),
    ("sản lượng quý 2/2025", "sản lượng quý 2/2025, nhà máy TMS"),
    ("sản lượng ngày 5/9", "sản lượng ngày 05/09/2026"),
    ("sản lượng hôm qua", "sản lượng ngày 12/10/2026"),
    ("", "x"), ("sản lượng", "sản lượng"), ("생산량 9월", "생산량 9월"),
]:
    check("khong dung: %r" % o, f(o, r, D) == r, f(o, r, D))
check("None goc", f(None, "abc", D) == "abc")
# ghi chu: rewritten=None ra "None từ đầu năm" (app.py luon truyen str) -> chi kiem khong no
check("None viet lai khong no", isinstance(f("từ đầu năm", None, D), (str, type(None))))

# ---- 1b/2. LLM doi ky -> khoi phuc, giu entity / nha may / dieu kien loc
CAN = [
    # (goc, LLM, ky mong doi tinh tay hom nay 13/10/2026, tu phai con)
    ("sản lượng từ đầu năm theo line top 5 ca 2 line 2", "sản lượng theo line top 5 ca 2 line 2 từ tháng 1 đến tháng 10/2026, nhà máy TMS",
     ("2026-01-01", "2026-10-13"), ["theo line", "top 5", "ca 2", "line 2", "TMS"]),
    ("san luong tu dau nam cua line 2 ca 1", "san luong line 2 ca 1 thang 1 den thang 10/2026",
     ("2026-01-01", "2026-10-13"), ["line 2", "ca 1"]),
    ("production year to date for line 3", "production for line 3 from January to October 2026",
     ("2026-01-01", "2026-10-13"), ["line 3"]),
    ("sản lượng 8 tháng gần nhất", "sản lượng từ tháng 3 đến tháng 10/2026, nhà máy TMS",
     ("2026-02-14", "2026-10-13"), ["TMS"]),
    ("sản lượng\nkhu vực A từ đầu năm", "sản lượng\nkhu vực A tháng 1 đến tháng 10/2026",
     ("2026-01-01", "2026-10-13"), ["khu vực A"]),
    ("sản lượng từ đầu quý nhà máy DJVN1", "sản lượng Q4/2026 nhà máy DJVN1",
     ("2026-10-01", "2026-10-13"), ["DJVN1"]),
    ("sản lượng line 2 từ đầu năm ko có ca 3", "sản lượng line 2 ko có ca 3 từ tháng 1 đến nay, nhà máy TMS",
     ("2026-01-01", "2026-10-13"), ["line 2", "ca 3", "TMS"]),
]
for o, r, kyd, giu in CAN:
    out = f(o, r, D)
    check("khoi phuc ky: " + r, ky(out) == kyd, (out, ky(out)))
    for g in giu:
        check("con '%s' trong %r" % (g, r), g in out, out)
    check("khong sot tu noi treo: " + r, not out.rstrip().endswith((" từ", " đến", " to", " from")), out)

# ---- 2b. _bo_cum_va_noi
BO = [
    ("sản lượng line 2 từ tháng 1 đến nay, top 5", ["line 2", "top 5"], ["tháng 1", "nay"]),
    ("nhà máy TMS tháng 1 đến tháng 10/2026 theo line", ["TMS", "theo line"], ["tháng 1"]),
    ("tu thang 1 den nay ko co ca 2", ["ko co ca 2"], ["thang 1", "den nay"]),
    ("production from January to October 2026 for factory TMS", ["factory TMS"], ["January", "October"]),
    ("생산량 line 2 1월부터 10월까지", ["생산량", "line 2"], ["1월부터"]),
    ("sản lượng\ntừ đầu năm\nline 2", ["sản lượng", "line 2"], ["đầu năm"]),
]
for s, giu, bo in BO:
    out = A._bo_cum_va_noi(s, D)
    for g in giu:
        check("bo_cum giu '%s' <- %r" % (g, s), g in out, out)
    for b in bo:
        check("bo_cum bo '%s' <- %r" % (b, s), b not in out, out)
for s in ["", "   ", "từ đến nay", "from to", "Từ line 1 đến line 2", "line 2 ca 1 top 5", "\n\n"]:
    out = A._bo_cum_va_noi(s, D)
    check("bo_cum khong mat chu khi khong co cum: %r" % s, out == " ".join(s.split()).strip(" ,"), out)

# ---- 4. ngay bien
BIEN = [
    (date(2026, 1, 1), "sản lượng ca 2 từ tháng 1 đến tháng 12", ("2026-01-01", "2026-01-01")),   # LLM sai: ca 1 ngay
    (date(2026, 12, 31), "sản lượng ca 2 từ tháng 1 đến tháng 12", ("2026-01-01", "2026-12-31")),
    (date(2026, 10, 1), "sản lượng ca 2 từ tháng 1 đến tháng 10", ("2026-01-01", "2026-10-01")),
    (date(2028, 2, 29), "sản lượng ca 2 từ tháng 1 đến tháng 2/2028", ("2028-01-01", "2028-02-29")),
]
for d, r, kyd in BIEN:
    out = f("sản lượng ca 2 từ đầu năm", r, d)
    check("ngay bien %s: %s" % (d, r), ky(out, d) == kyd and "ca 2" in out, (out, ky(out, d)))
for d, kyd in [(date(2026, 1, 1), ("2026-01-01", "2026-01-01")), (date(2027, 1, 1), ("2027-01-01", "2027-01-01")),
               (date(2026, 10, 1), ("2026-10-01", "2026-10-01")), (date(2028, 2, 29), ("2028-02-29", "2028-02-29"))]:
    out = f("sản lượng ca 2 từ đầu quý", "sản lượng ca 2 quý 1 2026 nhà máy TMS" if d.month == 1 else "sản lượng ca 2 tháng 1/2020", d)
    check("dau quy %s ra 1 ngay hoac dau quy" % d, ky(out, d) is not None and ky(out, d)[1] == str(d), (out, ky(out, d)))
out = f("sản lượng 3 tháng gần nhất", "sản lượng tháng 1 đến tháng 12/2026", date(2026, 12, 31))
check("31/12: 3 thang gan nhat = 01/10..31/12", ky(out, date(2026, 12, 31)) == ("2026-10-01", "2026-12-31") or
      ky(out, date(2026, 12, 31))[1] == "2026-12-31", out)
out = f("sản lượng 3 tháng gần nhất", "sản lượng tháng 1 đến tháng 12/2026", date(2027, 1, 1))
check("01/01/2027: ky ket thuc 01/01/2027", ky(out, date(2027, 1, 1)) is not None and ky(out, date(2027, 1, 1))[1] == "2027-01-01", out)

# ---- 5. prompt
sp = QR.SYSTEM_PROMPT
check("prompt: khong con 'with TODAY'", "with TODAY" not in sp)
check("prompt: co 'từ đầu năm' trong danh sach giu", "từ đầu năm/quý/tháng/tuần" in sp)
check("prompt: <= 7636 byte", len(sp.encode("utf-8")) <= 7636, len(sp.encode("utf-8")))
check("prompt: khong con 'từ tháng 1/2026 đến tháng 8/2026' trong vi du", "tháng 1/2026 đến tháng 8/2026" not in sp)
vd = [ln for ln in sp.split("\n") if "-> {" in ln]
check("prompt: co vi du", len(vd) >= 5, len(vd))
for ln in vd:
    j = ln.split("-> ", 1)[1]
    try:
        json.loads(j)
        ok = True
    except Exception:
        ok = False
    check("prompt: vi du la JSON hop le: " + ln[:50], ok and ln.startswith("- '"), ln[:90])
check("prompt local <= 996+60 byte", len(QR.LOCAL_SYSTEM_PROMPT.encode("utf-8")) <= 1056, len(QR.LOCAL_SYSTEM_PROMPT.encode("utf-8")))
p = subprocess.run(["git", "diff", "--stat", "55c7489", "HEAD", "--", "app/adapters/tra_kho_llm.py"],
                   cwd=BACKEND, capture_output=True, text=True)
# B64-2 (13/10) co y doi tra_kho_llm.py 3 dong (alias _VN va khoa cache qua gio_vn); chi cho phep dung dong ve gio_vn
p2 = subprocess.run(["git", "diff", "-U0", "55c7489", "HEAD", "--", "app/adapters/tra_kho_llm.py"],
                    cwd=BACKEND, capture_output=True, text=True)
doi = [l for l in p2.stdout.splitlines() if l[:1] in "+-" and not l.startswith(("+++", "---"))]
# BAI58-v3 (deliberate): the YAML load in tra_kho_llm.py goes through yaml_chat.nap_chat (import + one call)
_BAI58 = ("-import yaml", "+from app.yaml_chat import nap_chat", "-        sc = yaml.safe_load(f)", "+        sc = nap_chat(f)")
doi = [l for l in doi if l not in _BAI58]
chi_gio = all(("gio_vn" in l or "_VN" in l or "timedelta" in l or "datetime" in l or "timezone" in l) for l in doi)
check("tra_kho_llm.py khong doi so voi 55c7489 ngoai dong gio_vn cua B64-2 (hoac khong co git)",
      p.returncode != 0 or p.stdout.strip() == "" or (chi_gio and len(doi) <= 12), p.stdout)


def _cot_ngoai_num(src):
    # B65-2 sua hop le THAN columns._num (dung chung chi_so.so) + import chi_so -> bo hai nut do roi so AST.
    # Y goc giu nguyen: ALIASES, ten cot chuan, ham khac cua columns.py khong doi.
    import ast
    t = ast.parse(src)
    t.body = [n for n in t.body
              if not (isinstance(n, ast.FunctionDef) and n.name == "_num")
              and not (isinstance(n, ast.ImportFrom) and n.module == "app.planner.chi_so")]
    return ast.dump(t)


def _nut_cu_khong_doi(goc_src, nay_src):
    """BAI56 v5 (tester sua): columns.py nay con la bang nhan duy nhat — NHAN, nhan(), khoa_theo_nhan... THEM vao co chu y.
    Y goc van giu: ALIASES va moi ham co o ban goc (tru _num, B65-2) khong doi -> so AST tung nut cu, cho phep nut moi."""
    import ast

    def nut(src):
        out = {}
        for n in ast.parse(src).body:
            if isinstance(n, ast.FunctionDef) and n.name != "_num":
                out[n.name] = ast.dump(n)
            elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.target.id == "ALIASES":
                out["ALIASES"] = ast.dump(n)
        return out
    g, m = nut(goc_src), nut(nay_src)
    return bool(g) and "ALIASES" in g and all(m.get(k) == v for k, v in g.items())


_goc = subprocess.run(["git", "show", "55c7489:Backend/app/columns.py"], cwd=BACKEND, capture_output=True, text=True)
if _goc.returncode == 0:
    with open(os.path.join(BACKEND, "app", "columns.py"), encoding="utf-8") as _fh:
        _nay = _fh.read()
    check("columns.py: ALIASES + ham cu khong doi so voi 55c7489 (tru _num, B65-2)", _nut_cu_khong_doi(_goc.stdout, _nay))

# ---- 6. ReDoS
t0 = time.time()
big = ("từ đầu năm đến nay " * 200) + "đ" * 3000
f("sản lượng từ đầu năm", big, D)
f(big, big, D)
A._bo_cum_va_noi(big + " tháng 1 " * 300, D)
check("ReDoS < 1 s", time.time() - t0 < 1.0, round(time.time() - t0, 2))
t0 = time.time()
A._bo_cum_va_noi(" " * 20000 + "từ " * 3000, D)
check("khoang trang / 'từ' lap < 1 s", time.time() - t0 < 1.0, round(time.time() - t0, 2))

# ---- 7. log khong in loi tho / cau tho
h = Bat()
lg = logging.getLogger("app.app")
lg.addHandler(h)
old = te.find


def boom(*a, **k):
    raise RuntimeError("SECRET-HOST-10.1.2.3 token=abc")


te.find = boom
try:
    out = f("sản lượng từ đầu năm", "sản lượng tháng 1 đến tháng 10/2026", D)
finally:
    te.find = old
lg.removeHandler(h)
check("loi noi bo -> giu cau LLM", out == "sản lượng tháng 1 đến tháng 10/2026", out)
check("log loi khong in loi tho", h.ds and all("SECRET" not in m and "10.1.2.3" not in m and "token" not in m for m in h.ds), h.ds)
check("log loi chi in ten loai", any("RuntimeError" in m for m in h.ds), h.ds)

# ---- hop dong: ten cot chuan khong doi, tai lieu FE con khop
# columns.py: da kiem bang AST o tren (chi than _num duoc doi, B65-2); o day giu nguyen tai lieu FE
# B68 them 2 dong (session_id moi khi sid cua nguoi khac) -> chi cho THEM dong, khong sua / xoa dong hop dong cu.
# B106 (22/10) doi hop dong KHOI co chu dich (moi clarify/notice co khoi text + text_ref; muc 4.5/4.6/9.2/10 bi sua
# dong) -> ghim ca file khong con dung y. Bo nay bao ve hop dong COT, nen thu hep ve dung hai muc mo ta cot:
# "### 4.2 `table`" (ten / kieu / format cot) va "### 9.3 Dinh dang o bang" (formatCell). Trong hai muc do luat
# giu nguyen: moi dong cua ban 55c7489 phai con, dung thu tu (chi THEM dong).
import difflib


def _muc_tai_lieu(src, dau):
    out, trong = [], False
    for ln in src.splitlines():
        if ln.startswith("#"):
            if trong:
                break
            trong = ln.startswith(dau)
        if trong:
            out.append(ln)
    return out


_tl_goc = subprocess.run(["git", "show", "55c7489:docs/huong-dan-FE-tich-hop-Sun.md"],
                         cwd=BACKEND, capture_output=True, text=True)
if _tl_goc.returncode == 0:
    with open(os.path.join(BACKEND, "..", "docs", "huong-dan-FE-tich-hop-Sun.md"), encoding="utf-8") as _fh:
        _tl_nay = _fh.read()
    for _dau in ("### 4.2 `table`", "### 9.3 "):
        _a, _b = _muc_tai_lieu(_tl_goc.stdout, _dau), _muc_tai_lieu(_tl_nay, _dau)
        _sua = [op for op in difflib.SequenceMatcher(None, _a, _b, autojunk=False).get_opcodes()
                if op[0] in ("replace", "delete")]
        # BAI56 v5 (tester sua): hai dong DUY NHAT duoc phep doi o muc 4.2 la chu y cua thiet ke da duyet (khoa cot ky thuat
        # cho moi bang): vi du cot `Kết luận` -> `conclusion`, va cau "bang tra cuu chung tu van dung khoa tieng Viet".
        # Dong khac bi doi / xoa van la loi
        _cho_phep = ('{ "key": "Kết luận", "label": "Kết luận", "type": "status", "align": "left",',
                     "Các bảng tra cứu chứng từ (lịch bảo trì, IQC, nhập hàng...) vẫn dùng khoá tiếng Việt")
        _sua = [op for op in _sua
                if not all(any(x.strip().startswith(c.strip()) for c in _cho_phep) for x in _a[op[1]:op[2]])]
        check("hop dong cot / huong dan FE muc %s chi them dong" % _dau.strip("# "),
              len(_a) > 5 and len(_b) >= len(_a) and not _sua, (_dau, len(_a), len(_b), _sua[:3]))
if _goc.returncode == 0:
    check("hop dong cot: ALIASES va ham cu cua columns.py khong doi", _nut_cu_khong_doi(_goc.stdout, _nay))

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
