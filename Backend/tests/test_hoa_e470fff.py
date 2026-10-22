# -*- coding: utf-8 -*-
"""HOA-e470fff — hoa giai hai bat bien va nhau khi gop sun/job e470fff (sua MA, khong chi sua test).

  A. BAI 49 x B106: "cau tra loi cho nguoi dung chi dung o khung_tra_loi" (BAI 49, test_b49_tester muc G) va "FE chi ve
     text van du y" (B106 sua 3: response_blocks.bao_dam_co_chu them MOT cau toi thieu khi co khoi du lieu ma khong
     co chu). Truoc: response_blocks.py giu `_CAU_TOI_THIEU` ("Đã lấy %d dòng dữ liệu." vi/en/ko) trung mau cau o
     khung_tra_loi. Sau: khung_tra_loi.cau_toi_thieu la MOT nguon, response_blocks chi goi.
  B. Eval B104: tap ma `error` "MES khong tra duoc du lieu" khai MOT cho (app/adapters/errors.py), app.py tra bang hang
     do va bo cham run_eval.MES_LOI lay chinh tap do (truoc: run_eval tu khai {http_error, unreachable}, thieu
     mes_du_lieu_hong cua B93c -> luot eval gap MES tra 200 nhung du lieu hong khong bi loai khoi diem).
  Ca duong dau-cuoi (/analyze that qua TestClient, MES + LLM gia) cho cau toi thieu nam o test_b106_tester3.py muc H.
0 Groq / MES / DB. Chay tu Backend: ../.venv/bin/python tests/test_hoa_e470fff.py
"""
import ast
import io
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(HERE, "eval"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

fails = total = 0


def check(name, cond, info=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if info is None else repr(info)[:600])


def an_toan(name, fn):
    """Chay fn(); ngoai le = ca SAI (khong nuot: in ra ten loi)."""
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        check(name, False, "%s: %s" % (type(e).__name__, e))
        return None


# ------------------------------------------------------------------ A. cau toi thieu
from app import response_blocks as RB  # noqa: E402
from app.ai import khung_tra_loi as KTL  # noqa: E402

# Oracle tu viet (khong doc ham cua coder): cau B106 sua 3 giu nguyen tung chu
DA_LAY = {"vi": "Đã lấy 3 dòng dữ liệu.", "en": "Fetched 3 rows of data.", "ko": "데이터 3행을 가져왔습니다."}
KHONG_DONG = {"vi": "Không có dòng dữ liệu nào cho câu hỏi này.", "en": "No data rows for this question.",
              "ko": "이 질문에 해당하는 데이터 행이 없습니다."}
BANG3 = [{"type": "table", "columns": ["a"], "rows": [{"a": 1}, {"a": 2}, {"a": 3}]}]
BANG0 = [{"type": "table", "columns": ["a"], "rows": []}]


def chu_dau(bl):
    t = [b for b in bl if b.get("type") == "text"]
    return t[0].get("content") if t else None


for loc in ("vi", "en", "ko"):
    check("A bang 3 dong [%s]: cau toi thieu dung chu B106" % loc,
          chu_dau(RB.bao_dam_co_chu([dict(b) for b in BANG3], "", loc)) == DA_LAY[loc],
          chu_dau(RB.bao_dam_co_chu([dict(b) for b in BANG3], "", loc)))
    check("A bang 0 dong co cot [%s]: 'khong co dong'" % loc,
          chu_dau(RB.bao_dam_co_chu([dict(b) for b in BANG0], "", loc)) == KHONG_DONG[loc])
for loc, mong in (("ko-KR", "ko"), ("en-US", "en"), ("fr", "en"), (None, "vi"), ("", "vi"), (" VI ", "vi")):
    got = chu_dau(RB.bao_dam_co_chu([dict(b) for b in BANG3], "", loc))
    # khung_tra_loi._lang: la -> vi/en/ko; response_blocks._ngon quyet ngon ngu truoc khi goi -> hai ham cung bang nhau
    check("A locale %r: cau toi thieu = cau cua ngon %s" % (loc, RB._ngon(loc)), got == DA_LAY[RB._ngon(loc)], got)

# A: NGUON la khung_tra_loi (BAI 49), khong chi "trung chu"
def _co_ham():
    return KTL.cau_toi_thieu
check("A khung_tra_loi.cau_toi_thieu ton tai", an_toan("A khung_tra_loi.cau_toi_thieu", _co_ham) is not None)
for loc in ("vi", "en", "ko"):
    check("A khung_tra_loi.cau_toi_thieu(3, %s) = oracle" % loc,
          an_toan("A cau_toi_thieu", lambda: KTL.cau_toi_thieu(3, loc)) == DA_LAY[loc])
    check("A khung_tra_loi.cau_toi_thieu(0, %s) = khong co dong" % loc,
          an_toan("A cau_toi_thieu0", lambda: KTL.cau_toi_thieu(0, loc)) == KHONG_DONG[loc])

_THAT = getattr(KTL, "cau_toi_thieu", None)
try:
    KTL.cau_toi_thieu = lambda n, loc: "SENTINEL-%s-%s" % (n, loc)
    got = chu_dau(RB.bao_dam_co_chu([dict(b) for b in BANG3], "", "en"))
    check("A bao_dam_co_chu LAY cau tu khung_tra_loi.cau_toi_thieu (thay ham -> cau doi theo)",
          got == "SENTINEL-3-en", got)
finally:
    if _THAT is not None:
        KTL.cau_toi_thieu = _THAT
    elif hasattr(KTL, "cau_toi_thieu"):
        del KTL.cau_toi_thieu

# A: AST — response_blocks khong con chuoi mau cau tra loi (cung dau hieu voi test_b49_tester muc G)
DAU_HIEU = ("Đã lấy", "Fetched", "가져왔습니다", "Không có dòng dữ liệu nào", "No data rows", "해당하는 데이터 행이 없습니다")
cay = ast.parse(open(os.path.join(BACKEND, "app", "response_blocks.py"), encoding="utf-8").read())
la = [n.value[:40] for n in ast.walk(cay) if isinstance(n, ast.Constant) and isinstance(n.value, str)
      and any(k in n.value for k in DAU_HIEU)]
check("A AST: response_blocks.py khong con chuoi mau 'da lay N dong' / 'khong co dong'", not la, la)
check("A response_blocks khong con _CAU_TOI_THIEU", not hasattr(RB, "_CAU_TOI_THIEU"))

# A: chieu phu thuoc khong vong — nap rieng tung module trong tien trinh sach, theo ca hai thu tu
for thu_tu in ("import app.ai.khung_tra_loi, app.response_blocks", "import app.response_blocks, app.ai.khung_tra_loi"):
    r = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, %r); %s" % (BACKEND, thu_tu)],
                       capture_output=True, text=True)
    check("A nap sach (%s) khong vong" % thu_tu, r.returncode == 0, r.stderr[-300:])

# ------------------------------------------------------------------ B. tap ma loi MES cho bo cham eval
import run_eval as RE  # noqa: E402
from app.adapters import errors as ERR  # noqa: E402

TAP = an_toan("B errors.MA_MES_KHONG_TRA_DU_LIEU", lambda: ERR.MA_MES_KHONG_TRA_DU_LIEU)
check("B errors.MA_MES_KHONG_TRA_DU_LIEU = {http_error, unreachable, du_lieu_hong}",
      TAP == frozenset({"mes_http_error", "mes_unreachable", "mes_du_lieu_hong"}), TAP)
check("B run_eval.MES_LOI la CHINH tap cua app (mot nguon)", RE.MES_LOI == TAP and TAP is not None, RE.MES_LOI)
check("B loi_mes: mes_du_lieu_hong (MES 200 nhung du lieu hong) la loi moi truong",
      RE.loi_mes({"error": ERR.MES_DU_LIEU_HONG}) == {"error": ERR.MES_DU_LIEU_HONG, "mes_status": None},
      RE.loi_mes({"error": ERR.MES_DU_LIEU_HONG}))
check("B loi_mes: no_permission / mes_unauthorized KHONG la loi moi truong (token / quyen)",
      RE.loi_mes({"error": "no_permission"}) is None and RE.loi_mes({"error": "mes_unauthorized"}) is None)
# luot loi MES hong du lieu khong nam trong diem: phan_loai_thieu co gan co, khong nham thanh 599 cua proxy
pl = RE.phan_loai_thieu({"error": ERR.MES_DU_LIEU_HONG, "chat_text": "x"}, [], [])
check("B phan_loai_thieu(mes_du_lieu_hong) khong bao missing/proxy_chan (khong phai 599)",
      isinstance(pl, dict) and not pl.get("missing") and not pl.get("proxy_chan"), pl)

# BO CHAM + CONG CU: moi cho SO / KHAI ma loi MES phai dung hang errors.X, khong chuoi tho (doi gia tri hang o errors.py
# thi cho viet tay im lang ngung khop: vd run_eval.phan_loai_thieu van so "mes_http_error" -> khong nhan 599 cua proxy).
# Quet AST (chuoi BANG ma, bo qua docstring/comment): tests/eval/*.py va Tools/*.py. Test hop dong gia tri hang (dong
# `TAP == frozenset({...})` o tren) la cho DUY NHAT duoc viet chuoi tho, vi no kiem chinh GIA TRI cua hang.
def _tho_ma_mes(duong_dan):
    ra = []
    for f in sorted(duong_dan):
        for n in ast.walk(ast.parse(open(f, encoding="utf-8").read())):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value in ERR.MA_MES_KHONG_TRA_DU_LIEU:
                ra.append("%s:%d" % (os.path.relpath(f, BACKEND), n.lineno))
    return ra


import glob  # noqa: E402
_QUET = glob.glob(os.path.join(BACKEND, "tests", "eval", "*.py")) + glob.glob(os.path.join(BACKEND, "..", "Tools", "*.py"))
check("B bo cham (tests/eval) + Tools khong viet chuoi tho ma loi MES (dung errors.X)", len(_QUET) >= 3 and not _tho_ma_mes(_QUET),
      _tho_ma_mes(_QUET))
_B104 = glob.glob(os.path.join(BACKEND, "tests", "test_b104*.py"))
check("B test_b104* khong viet chuoi tho ma loi MES (dung errors.X)", len(_B104) >= 2 and not _tho_ma_mes(_B104), _tho_ma_mes(_B104))

# app.py: moi noi tra ma loi MES "khong tra duoc du lieu" di qua hang cua errors (khong chuoi tho)
src = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
cay_app = ast.parse(src)
tho = []
dung = set()
for n in ast.walk(cay_app):
    if isinstance(n, ast.Dict):
        for k, v in zip(n.keys, n.values):
            if isinstance(k, ast.Constant) and k.value == "error":
                for x in ast.walk(v):
                    if isinstance(x, ast.Constant) and isinstance(x.value, str) and x.value in (TAP or ()):
                        tho.append((x.lineno, x.value))
                    if isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) and x.value.id in ("errors", "ERR"):
                        dung.add(x.attr)
check("B app.py khong tra ma loi MES bang chuoi tho (dung hang cua errors)", not tho, tho)
check("B app.py tra du ba ma bang hang errors.MES_HTTP_ERROR / MES_UNREACHABLE / MES_DU_LIEU_HONG",
      dung >= {"MES_HTTP_ERROR", "MES_UNREACHABLE", "MES_DU_LIEU_HONG"}, dung)

# ------------------------------------------------------------------ dot bien (ban sao trong mkdtemp)
def chay_con(rel_sua, tim, thay):
    d = tempfile.mkdtemp(prefix="hoa_db_")
    try:
        dst = os.path.join(d, "Backend")
        shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", ".env*", "docs", "*.pyc"))
        p = os.path.join(dst, rel_sua)
        s = open(p, encoding="utf-8").read()
        if tim not in s:
            return None
        open(p, "w", encoding="utf-8").write(s.replace(tim, thay, 1))
        r = subprocess.run([sys.executable, os.path.join(dst, "tests", "test_hoa_e470fff.py")],
                           capture_output=True, text=True, env=dict(os.environ, HOA_CON="1"), cwd=dst)
        return r.stdout.count("SAI ")
    finally:
        shutil.rmtree(d, ignore_errors=True)


DOT_BIEN = [
    ("cau toi thieu luon tieng Viet", "app/ai/khung_tra_loi.py",
     'm = _MAU[_lang(locale)]\n    return (m["toi_thieu"]', 'm = _MAU["vi"]\n    return (m["toi_thieu"]'),
    ("cau toi thieu khong dem dong (luon 'khong co dong')", "app/ai/khung_tra_loi.py",
     'return (m["toi_thieu"] % so_dong) if so_dong else', 'return (m["toi_thieu"] % 0) if False else'),
    ("response_blocks tu dung lai chuoi cau (ban sao)", "app/response_blocks.py",
     "return khung_tra_loi.cau_toi_thieu(n, ngon)", 'return ("Đã lấy %d dòng dữ liệu." % n) if n else "x"'),
    ("MES_LOI tu khai lai (thieu du_lieu_hong)", "tests/eval/run_eval.py",
     "MES_LOI = ERR.MA_MES_KHONG_TRA_DU_LIEU", 'MES_LOI = frozenset({"mes_http_error", "mes_unreachable"})'),
    ("phan_loai_thieu so chuoi tho thay vi errors.MES_HTTP_ERROR", "tests/eval/run_eval.py",
     "lm[\"error\"] == ERR.MES_HTTP_ERROR", "lm[\"error\"] == \"mes_http_error\""),
    ("doi gia tri hang MES_HTTP_ERROR (hop dong gia tri)", "app/adapters/errors.py",
     'MES_HTTP_ERROR = "mes_http_error"', 'MES_HTTP_ERROR = "mes_http_loi"'),
    ("errors bo mes_du_lieu_hong khoi tap", "app/adapters/errors.py",
     "MES_DU_LIEU_HONG})", "})"),
    ("app.py tra chuoi tho", "app/app.py",
     '"error": errors.MES_UNREACHABLE', '"error": "mes_unreachable"'),
]
if os.environ.get("HOA_CON") != "1":
    for ten, rel, tim, thay in DOT_BIEN:
        so = chay_con(rel, tim, thay)
        check("dot bien %r bi bat (%s)" % (ten, "khong tim thay doan sua" if so is None else "%d ca SAI" % so),
              bool(so))

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
