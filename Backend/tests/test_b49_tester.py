# -*- coding: utf-8 -*-
"""BAI 49 — tester doc lap (S1T). Doc lap voi tests/test_b49.py cua coder: du lieu, nguong, dong ho, cau hoi rieng.

Bai: hai bo dung cau khong qua LLM (app._tom_tat_du_phong — LLM chet; chan_so._dong_mau — cau mau khi cau LLM co so
la) gop thanh MOT bo o tang 6: khung_tra_loi.dong_nhan_dinh / cau_du_phong.

G. Mot noi dung dong nhan dinh: AST toan app/ (khong con ham dung song song, chuoi mau cau tra loi chi o khung_tra_loi,
   app.py khong in van_ban (loi dan cho LLM) ra nguoi dung); chan_so._dong_mau la CUNG doi tuong ham.
N. Nguon nguong + gia tri nguong dung theo nhan_dinh (anh dat / da duyet, >= / <= / min..max, hai nguon cung chi so),
   so dong dat / khong dat va xep hang tinh DOC LAP tu bang.
L. vi / en / ko (+ bien the ko-KR, EN-us, " KO ") khong roi ngon ngu; so theo locale (vi "5.050" / "95,45%").
K. Ky mo: "tinh den HH:MM" dung dong ho gia, khong dong dat; ky dong khong co "tinh den"; cau_mau ko giu dong gio.
B. Bat bien: moi so trong cau = so trong du lieu / phep tinh tat dinh cua nhan_dinh / nguong / dem dong / dong ho
   (luoi ngau nhien co dinh hat giong + cac ca tren).
A. /analyze that (khung test_dinh_tuyen_chung, LLM gia o groq_keys): LLM 429; KIEM_SO_CHAN=1 + so la (cau mau = CUNG
   cac dong voi duong 429); ky mo ca hai duong; hoi ve bang cu khi LLM rong (duong du phong thu ba).
   E633: phieu that co khung thoi_gian (phieu_hq/phieu_hn); phieu cu khong khung van hoi lai ky (ca nguoc).
D. Dot bien (ban sao Backend trong tempfile.mkdtemp): moi dot bien phai sinh it nhat mot ca SAI MOI so voi ban goc.

0 Groq / 0 MES / 0 DB. Chay tu Backend: python tests/test_b49_tester.py. B49T_CON=1 -> bo D (dung cho dot bien).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import ast
import copy
import datetime as dt
import logging
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
LA_CON = os.environ.get("B49T_CON") == "1"
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
CUT = SRC.index("logging.disable(logging.NOTSET)")
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102
os.environ.pop("KIEM_SO_CHAN", None)
install, restore, TestClient, appmod, Groq, FC, Ctx = (NS[k] for k in (
    "install", "restore", "TestClient", "appmod", "Groq", "FC", "Ctx"))
API_KEY = NS["API_KEY"]

from app.ai import chan_so, groq_keys, kiem_so, llm_router, synthesis  # noqa: E402
from app.ai import khung_tra_loi as K  # noqa: E402
from app.ai import nhan_dinh as N  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner import chi_so  # noqa: E402
from app.planner.metrics_insights import MetricsComputer  # noqa: E402

logging.disable(logging.CRITICAL)

# ---------------------------------------------------------------- gac mang: 0 Groq / 0 MES / 0 DB that
MANG = []
_CONNECT_GOC = socket.socket.connect


def _connect_chan(self, addr):
    MANG.append(addr)
    raise OSError("b49t: khong duoc ket noi mang (%r)" % (addr,))


socket.socket.connect = _connect_chan

fails = 0
total = 0
SAI = []


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        SAI.append(name)
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


LANG = ("vi", "en", "ko")
NGUON_NHAN = {"vi": ("ngưỡng anh đặt", "ngưỡng đã duyệt"), "en": ("the threshold you set", "the approved threshold"),
              "ko": ("설정하신 기준", "승인된 기준")}
TEN_KO = {"plan_attainment": "계획 달성률", "defect": "불량률", "yield": "수율", "oee": "OEE", "oa": "OA"}


def ten(t, lg):
    return TEN_KO[t] if lg == "ko" else chi_so.SO[t]["ten_vi" if lg == "vi" else "ten_en"]


def dem_txt(a, b, lg):
    return {"vi": "%d dòng đạt, %d dòng không đạt" % (a, b), "en": "%d rows meet it, %d rows do not" % (a, b),
            "ko": "달성 %d행, 미달 %d행" % (a, b)}[lg]


def so_vn(x, lg):
    """Dinh dang so theo locale, viet DOC LAP: nguyen -> khong phan thap phan; con lai 2 chu so; vi doi . va ,"""
    s = "{:,.0f}".format(x) if abs(x - round(x)) < 1e-9 else "{:,.2f}".format(x)
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".") if lg == "vi" else s


# Tu chi co trong mot ngon ngu (danh sach CUA TEST, khong phai cua app)
TU_EN = ("Fetched", " rows", "totals", "whole table", "threshold", "highest", "lowest", "Period", "AI commentary",
         "meet it", "INTERNAL", "pass", "fail", "busy")
TU_VI = ("Đã lấy", "dòng", "tổng", "toàn bảng", "ngưỡng", "cao nhất", "thấp nhất", "Kỳ đang mở", "nhận xét", "đạt",
         "thiếu cột", "MỐC", "Bảng gần nhất")
RE_HAN = re.compile("[가-힣]")


def roi_ngon_ngu(txt, lg):
    """Danh sach dau hieu ngon ngu khac trong txt."""
    la = []
    if lg != "en":
        la += [w for w in TU_EN if w in txt]
    if lg != "vi":
        la += [w for w in TU_VI if w in txt]
    if lg != "ko" and RE_HAN.search(txt):
        la.append("hangul")
    if lg == "ko" and not RE_HAN.search(txt):
        la.append("khong co hangul")
    return la


# ---------------------------------------------------------------- bat bien so
RE_GIO = re.compile(r"(?<!\d)(\d{2}):(\d{2})(?!\d)")
RE_SO = re.compile(r"\d+(?:[.,]\d+)*")


def _cac_so(obj, out, sau=0):
    if sau > 12:
        return
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        try:
            out.append(float(obj))
        except OverflowError:
            pass
    elif isinstance(obj, dict):
        for v in obj.values():
            _cac_so(v, out, sau + 1)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _cac_so(v, out, sau + 1)


def tap_cho_phep(rows, nd, them=()):
    """So hop le = o trong bang, tong tung cot, so cua ban nhan dinh (phep tinh tat dinh tren bang), nguong, dem dong."""
    out = []
    _cac_so(rows, out)
    tong = {}
    for r in rows:
        for k, v in r.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                tong[k] = tong.get(k, 0) + v
    out += list(tong.values())
    _cac_so(nd, out)
    out += [float(x) for x in them]
    out += [float(i) for i in range(len(rows) + 1)]
    return out


def so_la(txt, lg, rows, nd, gio=None, them=()):
    """Cac so trong txt khong khop so hop le. gio = 'HH:MM' cua dong ho gia (moi HH:MM khac la so la)."""
    la = []
    for m in RE_GIO.finditer(txt):
        if m.group(0) != gio:
            la.append(m.group(0))
    t = RE_GIO.sub(" ", txt)
    for r in rows:
        for v in r.values():
            if isinstance(v, str) and v:
                t = t.replace(v, " ")
    hop_le = tap_cho_phep(rows, nd, them)
    ngan, tp = (".", ",") if lg == "vi" else (",", ".")
    for tok in RE_SO.findall(t):
        s = tok.replace(ngan, "").replace(tp, ".")
        try:
            x = float(s)
        except ValueError:
            la.append(tok)
            continue
        le = len(s.split(".")[1]) if "." in s else 0
        dung_sai = 0.5 * 10 ** (-le) + 1e-9
        if not any(abs(x - v) <= dung_sai for v in hop_le):
            la.append(tok)
    return la


# ================================================================ G. MOT noi dung dong nhan dinh (AST)
APP_DIR = os.path.join(BACKEND, "app")
DAU_HIEU = ("dòng đạt", "rows meet it", "달성 %d행", "AI commentary temporarily unavailable", "nhận xét bằng AI",
            "AI 해설", "Fetched %d rows", "Fetched {", "Đã lấy %d dòng", "가져왔습니다", "미달 %d행")
# (nhan nguon "ngưỡng anh đặt"... con o nguong_gia_dinh.py: hoi thoai dat / bo nguong — viec khac, khong dung dong nd)
# nhan_dinh.van_ban la LOI DAN CHO LLM (prompt), khong phai cau tra loi: chuoi mau o day duoc phep
CHO_PHEP = {("app/ai/nhan_dinh.py", "_van_ban"), ("app/ai/nhan_dinh.py", "_nhan_nguong")}
# Noi duoc goi nhan_dinh.van_ban: chi cac ham dung PROMPT
GOI_VAN_BAN_DUOC = {("app/ai/synthesis.py", None), ("app/ai/chan_so.py", "_du_lieu_prompt"),
                    ("app/ai/nhan_dinh.py", None)}


def _ham_bao(cay):
    """node -> ten ham ngoai cung chua no."""
    cha = {}
    for f in [n for n in ast.walk(cay) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        for n in ast.walk(f):
            cha.setdefault(n, f.name) if n is not f else None
    # ast.walk tu ngoai vao: ham ngoai cung gan truoc (setdefault)
    return cha


def quet_app():
    ham_dung, chuoi_la, goi_vb, dong_mau_def = [], [], [], []
    for goc, _d, files in os.walk(APP_DIR):
        for fn in files:
            if not fn.endswith(".py"):
                continue
            p = os.path.join(goc, fn)
            rel = os.path.relpath(p, BACKEND).replace(os.sep, "/")
            try:
                cay = ast.parse(open(p, encoding="utf-8").read())
            except SyntaxError as e:
                chuoi_la.append((rel, "SyntaxError", str(e)))
                continue
            cha = _ham_bao(cay)
            for n in ast.walk(cay):
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if n.name in ("_tom_tat_du_phong", "_dong_mau", "dong_nhan_dinh", "cau_du_phong"):
                        ham_dung.append((rel, n.name))
                elif isinstance(n, ast.Assign) and rel == "app/ai/chan_so.py":
                    for tg in n.targets:
                        if isinstance(tg, ast.Name) and tg.id == "_dong_mau":
                            dong_mau_def.append(rel)
                elif isinstance(n, ast.Constant) and isinstance(n.value, str):
                    if rel != "app/ai/khung_tra_loi.py" and any(k in n.value for k in DAU_HIEU):
                        if (rel, cha.get(n)) not in CHO_PHEP:
                            chuoi_la.append((rel, cha.get(n), n.value[:60]))
                elif isinstance(n, ast.Call):
                    f = n.func
                    ten_f = f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else None)
                    if ten_f == "van_ban":
                        if (rel, None) not in GOI_VAN_BAN_DUOC and (rel, cha.get(n)) not in GOI_VAN_BAN_DUOC:
                            goi_vb.append((rel, cha.get(n), n.lineno))
    return ham_dung, chuoi_la, goi_vb, dong_mau_def


HAM_DUNG, CHUOI_LA, GOI_VB, DONG_MAU_DEF = quet_app()
check("G AST: dong_nhan_dinh + cau_du_phong dinh nghia DUNG MOT lan, o khung_tra_loi; khong con _tom_tat_du_phong / "
      "_dong_mau dinh nghia o dau", sorted(HAM_DUNG) == [("app/ai/khung_tra_loi.py", "cau_du_phong"),
                                                         ("app/ai/khung_tra_loi.py", "dong_nhan_dinh")], HAM_DUNG)
check("G AST: chuoi mau cau tra loi (dat / nguon nguong / du phong) chi o khung_tra_loi", not CHUOI_LA, CHUOI_LA)
check("G AST: chan_so khong gan lai _dong_mau (khong ban sao / wrapper)", not DONG_MAU_DEF, DONG_MAU_DEF)
check("G AST: app/ khong in nhan_dinh.van_ban (loi dan LLM) ra nguoi dung — khong co bo dung dong nhan dinh thu ba",
      not GOI_VB, GOI_VB)

_cs_cay = ast.parse(open(os.path.join(APP_DIR, "ai", "chan_so.py"), encoding="utf-8").read())
_imp = [(n.module, a.name, a.asname) for n in ast.walk(_cs_cay) if isinstance(n, ast.ImportFrom)
        for a in n.names if (a.asname or a.name) in ("_dong_mau", "dong_nhan_dinh")]
check("G chan_so: _dong_mau / dong_nhan_dinh nhap tu app.ai.khung_tra_loi", sorted(_imp, key=str) == sorted([
    ("app.ai.khung_tra_loi", "dong_nhan_dinh", None), ("app.ai.khung_tra_loi", "dong_nhan_dinh", "_dong_mau")],
    key=str), _imp)
check("G runtime: chan_so._dong_mau is khung_tra_loi.dong_nhan_dinh", chan_so._dong_mau is K.dong_nhan_dinh)
check("G runtime: chan_so.dong_nhan_dinh is khung_tra_loi.dong_nhan_dinh", chan_so.dong_nhan_dinh is K.dong_nhan_dinh)
check("G runtime: app khong con _tom_tat_du_phong / _la_cot_ty_le", not hasattr(appmod, "_tom_tat_du_phong")
      and not hasattr(appmod, "_la_cot_ty_le"))
_app_src = open(os.path.join(APP_DIR, "app.py"), encoding="utf-8").read()
_goi_cdp = [n for n in ast.walk(ast.parse(_app_src)) if isinstance(n, ast.Call)
            and getattr(n.func, "id", getattr(n.func, "attr", None)) == "cau_du_phong"]
check("G app goi cau_du_phong DUNG mot lan, truyen nd + locale (khong hang so)",
      len(_goi_cdp) == 1 and [getattr(a, "id", None) for a in _goi_cdp[0].args] == ["result", "_nd", "locale"],
      [ast.dump(n) for n in _goi_cdp])

# ================================================================ du lieu rieng cua tester
BANG = MetricsComputer.enrich_rows([
    {"lineCode": "RA07", "totalPlanQty": 4000, "totalActualQty": 3960, "totalDefectQty": 4},
    {"lineCode": "BA02", "totalPlanQty": 800, "totalActualQty": 600, "totalDefectQty": 9},
    {"lineCode": "CA05", "totalPlanQty": 250, "totalActualQty": 260, "totalDefectQty": 1},
])
KY_DONG = ("2026-08-01", "2026-08-31")
KY_MO = ("2026-10-01", "2026-10-14")
GIO_GOC = gio_vn.bay_gio
MOC_MO = dt.datetime(2026, 10, 10, 16, 41, tzinfo=gio_vn.VN)
GIO_MO = "16:41"
NG_GD = {"plan_attainment": {"min": 97}}                                   # anh dat
NG_CT = {"*": {"yield": {"min": 99.5}, "defect": {"max": 1.2}}}            # da duyet


def nd_cua(rows, nguong, gd, ky=KY_DONG):
    if ky == KY_MO:
        gio_vn.bay_gio = lambda now=None: GIO_GOC(now if now is not None else MOC_MO)
    try:
        return N.nhan_dinh([dict(r) for r in rows], "production", ky=ky, nguong=nguong, nguong_gia_dinh=gd)
    finally:
        gio_vn.bay_gio = GIO_GOC


ND = nd_cua(BANG, NG_CT, NG_GD)
ND_MO = nd_cua(BANG, NG_CT, NG_GD, KY_MO)
ND_0 = nd_cua(BANG, {}, {})
check("chuan bi: nd co nguong, ky dong; nd mo ky_mo + tinh_den", ND.get("co_nguong") and not ND.get("ky_mo")
      and ND_MO.get("ky_mo") and ND_MO.get("tinh_den") == GIO_MO, (ND.get("co_nguong"), ND_MO.get("tinh_den")))


def dem_doc_lap(rows, cot, dat):
    a = sum(1 for r in rows if dat(r[cot]))
    return a, len(rows) - a


# Dem DOC LAP tu cot du lieu (khong doc trang_thai cua nhan_dinh)
MONG = [  # (chi so, nguon 0=anh dat / 1=da duyet, chuoi nguong(lg), (dat, khong dat))
    ("plan_attainment", 0, lambda lg: "≥ 97%", dem_doc_lap(BANG, "plan_attainment_percent", lambda v: v >= 97)),
    ("yield", 1, lambda lg: "≥ " + so_vn(99.5, lg) + "%", dem_doc_lap(BANG, "yield_percent", lambda v: v >= 99.5)),
    ("defect", 1, lambda lg: "≤ " + so_vn(1.2, lg) + "%", dem_doc_lap(BANG, "defect_percent", lambda v: v <= 1.2)),
]
check("chuan bi: dem doc lap khong tam thuong", [m[3] for m in MONG] == [(2, 1), (2, 1), (2, 1)], [m[3] for m in MONG])


def dong_cua(dong, t, lg):
    return [d for d in dong if d.startswith("- " + ten(t, lg) + " ") and any(x in d for x in NGUON_NHAN[lg])]


# ================================================================ N. nguon nguong + gia tri + dem + xep hang
for lg in LANG:
    dong = K.dong_nhan_dinh(copy.deepcopy(ND), lg)
    for t, ng, nguong_txt, (a, b) in MONG:
        dd = dong_cua(dong, t, lg)
        ok = (len(dd) == 1 and NGUON_NHAN[lg][ng] in dd[0] and NGUON_NHAN[lg][1 - ng] not in dd[0]
              and nguong_txt(lg) in dd[0] and dem_txt(a, b, lg) in dd[0])
        check("N %s %s: MOT dong, nguon '%s', nguong '%s', dem %d/%d" % (lg, t, NGUON_NHAN[lg][ng], nguong_txt(lg), a, b),
              ok, dong)
    # gia tri nguong in ra = gia tri trong nhan_dinh (khong phai hang so)
    for x in ND["trang_thai"]:
        n = x.get("nguong") or {}
        if x.get("trang_thai") in (N.TT_DAT, N.TT_KHONG_DAT):
            v = n.get("min", n.get("max"))
            check("N %s %s: gia tri nguong %s cua nhan_dinh co trong dong" % (lg, x["chi_so"], v),
                  any(so_vn(v, lg) + "%" in d for d in dong_cua(dong, x["chi_so"], lg)), dong)
    # xep hang: cao / thap nhat tinh doc lap
    pa = sorted(BANG, key=lambda r: r["plan_attainment_percent"])
    cao = "%s (%s%%)" % (pa[-1]["lineCode"], so_vn(pa[-1]["plan_attainment_percent"], lg))
    thap = "%s (%s%%)" % (pa[0]["lineCode"], so_vn(pa[0]["plan_attainment_percent"], lg))
    xh = [d for d in dong if d.startswith("- " + ten("plan_attainment", lg) + " ") and cao in d and thap in d]
    check("N %s xep hang dat ke hoach: cao %s, thap %s" % (lg, cao, thap), len(xh) == 1, dong)
    # khong nguong -> khong dong nguon nao
    d0 = K.dong_nhan_dinh(copy.deepcopy(ND_0), lg)
    check("N %s khong nguong: khong dong dat / nguon" % lg,
          not any(x in d for d in d0 for x in NGUON_NHAN[lg]), d0)

# anh dat ghi de da duyet tren CUNG chi so (nhan_dinh H53) -> chi nhan "anh dat"
ND_DE = nd_cua(BANG, {"*": {"plan_attainment": {"min": 50}}}, {"plan_attainment": {"min": 97}})
for lg in LANG:
    dd = dong_cua(K.dong_nhan_dinh(copy.deepcopy(ND_DE), lg), "plan_attainment", lg)
    check("N %s anh dat ghi de da duyet: chi nhan anh dat (≥ 97%%), khong ≥ 50%%" % lg, len(dd) == 1
          and NGUON_NHAN[lg][0] in dd[0] and "≥ 50%" not in dd[0] and "≥ 97%" in dd[0], dd)

# hai nguon / hai muc cung chi so (ban nhan dinh chinh tay) -> hai dong, moi dong dung dem
ND_HAI = copy.deepcopy(ND)
_pa = [x for x in ND_HAI["trang_thai"] if x.get("chi_so") == "plan_attainment"]
_pa[-1]["nguong"] = {"min": 80.0, "max": 90.0, "nguon": N.NGUON_CHINH_THUC}
for lg in LANG:
    dd = dong_cua(K.dong_nhan_dinh(copy.deepcopy(ND_HAI), lg), "plan_attainment", lg)
    tt_cuoi = 1 if _pa[-1]["trang_thai"] == N.TT_DAT else 0
    con_lai = [x for x in _pa[:-1]]
    a_gd = sum(1 for x in con_lai if x["trang_thai"] == N.TT_DAT)
    gd = [d for d in dd if NGUON_NHAN[lg][0] in d]
    ct = [d for d in dd if NGUON_NHAN[lg][1] in d]
    check("N %s hai nguon cung chi so -> hai dong, dem tach rieng" % lg, len(dd) == 2 and len(gd) == 1 and len(ct) == 1
          and dem_txt(a_gd, len(con_lai) - a_gd, lg) in gd[0] and dem_txt(tt_cuoi, 1 - tt_cuoi, lg) in ct[0], dd)
    check("N %s khoang min..max: '80%%..90%%'" % lg, len(ct) == 1 and "80%..90%" in ct[0], ct)

# ================================================================ L. ngon ngu + so theo locale
SUM_PLAN = sum(r["totalPlanQty"] for r in BANG)
SUM_ACT = sum(r["totalActualQty"] for r in BANG)
TY_LE = SUM_ACT * 100.0 / SUM_PLAN
for lg, bien_the in (("vi", ("vi", "vi-VN", " VI ")), ("en", ("en", "en-US", "EN-us")), ("ko", ("ko", "ko-KR", " KO "))):
    for loc in bien_the:
        for nhan, nd in (("dong", ND), ("mo", ND_MO)):
            t = K.cau_du_phong([dict(r) for r in BANG], copy.deepcopy(nd), loc)
            check("L %s/%s/%s cau du phong khong roi ngon ngu" % (lg, repr(loc), nhan), not roi_ngon_ngu(t, lg),
                  (roi_ngon_ngu(t, lg), t))
            d = "\n".join(K.dong_nhan_dinh(copy.deepcopy(nd), loc))
            check("L %s/%s/%s dong_nhan_dinh khong roi ngon ngu" % (lg, repr(loc), nhan), not roi_ngon_ngu(d, lg),
                  (roi_ngon_ngu(d, lg), d))
    t = K.cau_du_phong([dict(r) for r in BANG], copy.deepcopy(ND), lg)
    check("L %s tong ke hoach '%s' + thuc te '%s' theo locale" % (lg, so_vn(SUM_PLAN, lg), so_vn(SUM_ACT, lg)),
          "= " + so_vn(SUM_PLAN, lg) in t.splitlines()[0] and "= " + so_vn(SUM_ACT, lg) in t.splitlines()[0], t)
    check("L %s ty le toan bang %s%% theo locale" % (lg, so_vn(round(TY_LE, 2), lg)),
          so_vn(round(TY_LE, 2), lg) + "%" in t, t)
    sai_dang = so_vn(SUM_PLAN, "en" if lg == "vi" else "vi")
    check("L %s khong co so dinh dang locale khac (%s)" % (lg, sai_dang), sai_dang not in t, t)
    check("L %s dong cuoi la dong 'AI khong kha dung' cua ngon ngu" % lg, not roi_ngon_ngu(t.splitlines()[-1], lg)
          and "AI" in t.splitlines()[-1], t.splitlines()[-1])

# ================================================================ K. ky mo
GIO_TXT = {"vi": "tính đến " + GIO_MO, "en": "up to " + GIO_MO, "ko": GIO_MO + "까지"}


def nguon_cua(rows, nd):
    kiem_so.begin()
    kiem_so.ghi_nguon(rows=[dict(r) for r in rows], nhan_dinh=[nd, None])
    return kiem_so.nguon_payload({"planner_result": {"data": [dict(r) for r in rows]}})


for lg in LANG:
    dm = K.dong_nhan_dinh(copy.deepcopy(ND_MO), lg)
    check("K %s ky mo: dong DAU co '%s'" % (lg, GIO_TXT[lg]), bool(dm) and GIO_TXT[lg] in dm[0], dm)
    check("K %s ky mo: khong dong dat / nguon" % lg, not any(x in d for d in dm for x in NGUON_NHAN[lg]), dm)
    dd = K.dong_nhan_dinh(copy.deepcopy(ND), lg)
    check("K %s ky dong: khong co gio 'tinh den'" % lg, not RE_GIO.search("\n".join(dd)), dd)
    cau, loai = chan_so.cau_mau(nguon_cua(BANG, copy.deepcopy(ND_MO)), "x", lg, True)
    check("K %s cau_mau ky mo: dong gio KHONG bi kiem_so loai (gio la cua dong ho)" % lg,
          loai == "cau_mau" and GIO_TXT[lg] in cau, (loai, cau))
    for nhan, nd in (("dong", ND), ("mo", ND_MO), ("hai nguon", ND_HAI)):
        cau, loai = chan_so.cau_mau(nguon_cua(BANG, copy.deepcopy(nd)), "x", lg, True)
        t = K.cau_du_phong([dict(r) for r in BANG], copy.deepcopy(nd), lg)
        check("K/G %s %s: cau_mau va cau_du_phong in CUNG cac dong nhan dinh" % (lg, nhan),
              cau.splitlines()[1:] == t.splitlines()[1:-1] == K.dong_nhan_dinh(copy.deepcopy(nd), lg),
              (cau, t))

# ================================================================ B. bat bien so
for lg in LANG:
    for nhan, nd, gio in (("dong", ND, None), ("mo", ND_MO, GIO_MO), ("hai nguon", ND_HAI, None)):
        t = K.cau_du_phong([dict(r) for r in BANG], copy.deepcopy(nd), lg)
        la = so_la(t, lg, BANG, nd, gio)
        check("B %s %s: moi so tu du lieu / dong ho" % (lg, nhan), not la, (la, t))
rnd = random.Random(4949)
for i in range(30):
    n = rnd.randint(2, 6)
    rows = MetricsComputer.enrich_rows([
        {"lineCode": "L%s" % chr(65 + j), "totalPlanQty": rnd.randint(50, 9000),
         "totalActualQty": rnd.randint(0, 9500), "totalDefectQty": rnd.randint(0, 40)} for j in range(n)])
    ng_gd = {"plan_attainment": {"min": rnd.choice((80, 92.5, 95, 101))}}
    ng_ct = {"*": {"yield": {"min": rnd.choice((97, 98.25, 99.9))}, "defect": {"max": rnd.choice((0.5, 1, 2.75))}}}
    nd = nd_cua(rows, ng_ct, ng_gd, KY_MO if i % 5 == 0 else KY_DONG)
    them = [ng_gd["plan_attainment"]["min"], ng_ct["*"]["yield"]["min"], ng_ct["*"]["defect"]["max"]]
    for lg in LANG:
        t = K.cau_du_phong([dict(r) for r in rows], copy.deepcopy(nd), lg)
        la = so_la(t, lg, rows, nd, GIO_MO if i % 5 == 0 else None, them)
        la2 = []
        if i < 6:   # cau_mau qua kiem_so ~1 s / lan -> chi 6 bang dau (du chay trong dot bien)
            cau, _l = chan_so.cau_mau(nguon_cua(rows, copy.deepcopy(nd)), "x", lg, True)
            la2 = so_la(cau, lg, rows, nd, GIO_MO if i % 5 == 0 else None, them)
        check("B ngau nhien #%d %s: so trong cau du phong / cau mau tu du lieu" % (i, lg), not la and not la2,
              (la, la2, t))

# ================================================================ A. /analyze that
ROWS_OEE = [{"line": "RA07", "oa_pct": 96.0, "op_pct": 97.0, "oq_pct": 99.0, "oee_pct": 92.18},
            {"line": "BA02", "oa_pct": 91.0, "op_pct": 98.0, "oq_pct": 99.5, "oee_pct": 88.74},
            {"line": "CA05", "oa_pct": 97.5, "op_pct": 96.0, "oq_pct": 98.0, "oee_pct": 91.73},
            {"line": "DA01", "oa_pct": 99.0, "op_pct": 99.0, "oq_pct": 99.0, "oee_pct": 97.03}]
NOW = dt.datetime(2026, 10, 21, 16, 41, tzinfo=gio_vn.VN)
HQ, HN = "2026-10-20", "2026-10-21"
SAVED = {"nguong_gia_dinh": {"oee": {"min": 90}}}
MONG_OEE = [("oee", 0, "≥ 90%", dem_doc_lap(ROWS_OEE, "oee_pct", lambda v: v >= 90)),
            ("oa", 1, "≥ 97%", dem_doc_lap(ROWS_OEE, "oa_pct", lambda v: v >= 97))]
check("chuan bi A: dem OEE / OA doc lap", [m[3] for m in MONG_OEE] == [(3, 1), (2, 2)], [m[3] for m in MONG_OEE])


class LLM:
    chet = False
    cau = None
    viet_lai = None


async def chat_gia(payload, timeout=None):
    msgs = payload.get("messages") or []
    he = str(msgs[0].get("content")) if msgs else ""
    if "CONG CU:" in he:
        return await Groq.chat_async(payload, timeout)
    if "You correct a factory-data answer" in he:
        return {"choices": [{"message": {"content": LLM.viet_lai or ""}}]}
    if LLM.chet:
        raise RuntimeError("Groq 429 gia (b49t)")
    return {"choices": [{"message": {"content": LLM.cau or "OEE ổn định."}}]}


class P:
    ngay = HQ


async def planner_gia(request):
    dec = {"entity": "oee", "action": "statistic", "group_by": ["line"], "order_by": None, "limit": None,
           "metrics": None, "template_id": "x", "adapter": "oee", "viz": "table",
           "filters": {"factoryCode": "TMS", "from": P.ngay, "to": P.ngay}}
    return {"data": [dict(r) for r in ROWS_OEE], "count": len(ROWS_OEE), "_execution_plan": dec,
            "_semantic_plan": None}


SID = [0]


def hoi(client, cau, lg, plan, saved, bang=None):
    SID[0] += 1
    sid = "b49t-%d" % SID[0]
    Groq.plan = plan
    for k in [k for k in FC.store if k.startswith("toolsel:") or k.startswith("session:")]:
        FC.store.pop(k, None)
    if bang is not None:
        FC.store["session:%s:last_result" % sid] = [dict(r) for r in bang]
    Ctx.saved = dict(saved)
    r = goi_analyze(client, "/analyze", json={"input": cau, "context": {"mesToken": "token-test-b111-gia", "locale": lg, "session_id": sid, "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, str(r.json().get("chat_text") or "")
    except Exception:  # noqa: BLE001
        return r.status_code, ""


def than(txt, dau):
    """Doan chua cau dung bang ma (dau cau du phong / cau mau)."""
    return next((p for p in txt.split("\n\n") if dau in p), "")


CAU = {"vi": "OEE %s TMS theo line", "en": "OEE %s TMS by line", "ko": "%s TMS 라인별 OEE"}
NGAY_TXT = {"vi": ("hôm qua", "hôm nay"), "en": ("yesterday", "today"), "ko": ("어제", "오늘")}
DAU_DP = {"vi": "Đã lấy 4 dòng dữ liệu", "en": "Fetched 4 rows", "ko": "데이터 4행을 가져왔습니다"}
DAU_MAU = chan_so._DAU_MAU
# E633 (E300/E312): the fake LLM returns a real ticket whose thoi_gian names the
# period in the question's own language (like test_b98_synthesis.phieu_hq).
# A scripted old plan carries no frame, so _validate drops its args.from/to
# and the app asks the period back; the period must come from the ticket.
TG_HQ = {"vi": "hôm qua", "en": "yesterday", "ko": "\uc5b4\uc81c"}
TG_HN = {"vi": "hôm nay", "en": "today", "ko": "\uc624\ub298"}


def phieu_hq(lg):
    return {"loai_cau": "du_lieu", "cong_cu": "oee", "chi_so": ["oee"],
            "thoi_gian": {"kieu": "ky_lich", "nguyen_van": TG_HQ[lg], "don_vi": "ngay", "vi_tri": "truoc"}}


def phieu_hn(lg):
    return {"loai_cau": "du_lieu", "cong_cu": "oee", "chi_so": ["oee"],
            "thoi_gian": {"kieu": "ky_lich", "nguyen_van": TG_HN[lg], "don_vi": "ngay", "vi_tri": "nay"}}
CT_DIR = tempfile.mkdtemp(prefix="sun_b49t_nguong_")
_goc = (groq_keys.chat_async, synthesis.generate_analysis, synthesis.answer_about_result, appmod.planner,
        gio_vn.bay_gio, N._DUONG_DAN_NGUONG, llm_router.route_llm)
try:
    p_ct = os.path.join(CT_DIR, "danh_gia.yaml")
    with open(p_ct, "w", encoding="utf-8") as fh:
        fh.write('nguong:\n  "*":\n    oa: {min: 97}\n')
    install()
    groq_keys.chat_async = chat_gia
    synthesis.generate_analysis = NS["REAL"]["analysis"]
    appmod.planner = type("P", (), {"execute": staticmethod(planner_gia)})
    gio_vn.bay_gio = lambda now=None: NOW if now is None else GIO_GOC(now)
    N._DUONG_DAN_NGUONG = p_ct
    client = TestClient(appmod.app, raise_server_exceptions=False)
    gio_vn.bay_gio = lambda now=None: GIO_GOC(now if now is not None else NOW)
    nd_hq = N.nhan_dinh([dict(r) for r in ROWS_OEE], "oee", ky=(HQ, HQ), nguon={"factory": "TMS"},
                        nguong_gia_dinh=SAVED["nguong_gia_dinh"])
    check("chuan bi A: nhan_dinh doc nguong da duyet tu yaml tam (OA)", any(
        x.get("chi_so") == "oa" and (x.get("nguong") or {}).get("nguon") == N.NGUON_CHINH_THUC
        for x in nd_hq.get("trang_thai") or []), nd_hq.get("trang_thai"))
    DONG_429 = {}
    for lg in LANG:
        P.ngay = HQ
        # --- A1: LLM 429
        LLM.chet, LLM.cau, LLM.viet_lai = True, None, None
        code, txt = hoi(client, CAU[lg] % NGAY_TXT[lg][0], lg, phieu_hq(lg), SAVED)
        b = than(txt, DAU_DP[lg])
        check("A1 %s LLM 429: 200 + cau du phong theo ngon ngu" % lg, code == 200 and bool(b), (code, txt))
        dong = b.splitlines()
        for t, ng, nguong_txt, (a, bb) in MONG_OEE:
            dd = dong_cua(dong, t, lg)
            check("A1 %s %s: nguon '%s' (%s), dem %d/%d doc lap" % (lg, t, NGUON_NHAN[lg][ng], nguong_txt, a, bb),
                  len(dd) == 1 and NGUON_NHAN[lg][ng] in dd[0] and nguong_txt in dd[0] and dem_txt(a, bb, lg) in dd[0],
                  b)
        check("A1 %s xep hang OEE: cao DA01, thap BA02" % lg, any(
            d.startswith("- OEE ") and "DA01 (97" in d and "BA02 (88" in d for d in dong), b)
        check("A1 %s khong roi ngon ngu" % lg, not roi_ngon_ngu(b, lg), (roi_ngon_ngu(b, lg), b))
        check("A1 %s bat bien so" % lg, not so_la(b, lg, ROWS_OEE, nd_hq, None, (90, 97)),
              (so_la(b, lg, ROWS_OEE, nd_hq, None, (90, 97)), b))
        DONG_429[lg] = [d for d in dong if d.startswith("- ")]
        # --- A2: KIEM_SO_CHAN=1 + LLM viet so la, viet lai van ban
        os.environ["KIEM_SO_CHAN"] = "1"
        try:
            LLM.chet, LLM.cau, LLM.viet_lai = False, "OEE trung bình 81,3%, đạt 913 sản phẩm.", "OEE 81,3%."
            code, txt = hoi(client, CAU[lg] % NGAY_TXT[lg][0], lg, phieu_hq(lg), SAVED)
        finally:
            os.environ.pop("KIEM_SO_CHAN", None)
        b = than(txt, DAU_MAU[lg])
        check("A2 %s KIEM_SO_CHAN + so la: cau mau, khong 81,3 / 913" % lg,
              code == 200 and bool(b) and "913" not in txt and "81,3" not in txt and "81.3" not in txt, (code, txt))
        m_dong = [d for d in b.splitlines() if d.startswith("- ")]
        check("A2 %s cau mau = CUNG cac dong nhan dinh voi duong LLM 429" % lg, m_dong == DONG_429[lg] and m_dong,
              (m_dong, DONG_429[lg]))
        check("A2 %s cau mau khong roi ngon ngu" % lg, not roi_ngon_ngu(b, lg), (roi_ngon_ngu(b, lg), b))
        # --- A3: ky mo (hom nay, dong ho 16:41), ca hai duong
        P.ngay = HN
        gio = {"vi": "tính đến 16:41", "en": "up to 16:41", "ko": "16:41까지"}[lg]
        nd_hn = N.nhan_dinh([dict(r) for r in ROWS_OEE], "oee", ky=(HN, HN), nguon={"factory": "TMS"},
                            nguong_gia_dinh=SAVED["nguong_gia_dinh"])
        LLM.chet, LLM.cau, LLM.viet_lai = True, None, None
        code, txt = hoi(client, CAU[lg] % NGAY_TXT[lg][1], lg, phieu_hn(lg), SAVED)
        b = than(txt, DAU_DP[lg])
        check("A3 %s ky mo / LLM 429: '%s', khong dong dat" % (lg, gio), code == 200 and gio in b
              and not any(x in b for x in NGUON_NHAN[lg]), (code, txt))
        check("A3 %s ky mo / LLM 429: bat bien so + ngon ngu" % lg,
              not so_la(b, lg, ROWS_OEE, nd_hn, "16:41", (90, 97)) and not roi_ngon_ngu(b, lg),
              (so_la(b, lg, ROWS_OEE, nd_hn, "16:41", (90, 97)), roi_ngon_ngu(b, lg), b))
        os.environ["KIEM_SO_CHAN"] = "1"
        try:
            LLM.chet, LLM.cau, LLM.viet_lai = False, "OEE trung bình 81,3%, đạt 913 sản phẩm.", "OEE 81,3%."
            code, txt = hoi(client, CAU[lg] % NGAY_TXT[lg][1], lg, phieu_hn(lg), SAVED)
        finally:
            os.environ.pop("KIEM_SO_CHAN", None)
        b = than(txt, DAU_MAU[lg])
        check("A3 %s ky mo / cau mau: '%s' con (gio dong ho khong bi loai), khong dong dat" % (lg, gio),
              code == 200 and gio in b and not any(x in b for x in NGUON_NHAN[lg]), (code, txt))
    # E633 nguoc: phieu cu (args from/to, khong khung) -> _validate bo ky -> van hoi lai ky.
    _cu = {"kind": "data", "tool": "oee", "entity": "oee", "args": {"factory": "TMS", "from": HQ, "to": HQ}}
    _code, _txt = hoi(client, CAU["vi"] % NGAY_TXT["vi"][0], "vi", _cu, SAVED)
    check("A nguoc phieu cu khong khung -> van hoi lai ky", _code == 200
          and "Bạn muốn xem số liệu của khoảng thời gian nào?" in _txt, (_code, _txt))
    # --- A4: hoi ve BANG CU khi LLM tra rong -> dong nhan dinh phai tu CUNG bo, dung ngon ngu, khong lo loi dan LLM
    BANG_CU = [{"line": "RA07", "oee_pct": 92.18}, {"line": "BA02", "oee_pct": 88.74}, {"line": "CA05", "oee_pct": 91.73}]
    CAU_CU = {"vi": "nhận xét giúp mình bảng vừa rồi", "en": "comment on that table for me please",
              "ko": "방금 표에 대해 의견을 주세요"}
    synthesis.answer_about_result = NS["REAL"]["about"]
    llm_router.route_llm = lambda *a, **k: ""
    gio_vn.bay_gio = lambda now=None: NOW if now is None else GIO_GOC(now)
    for lg in LANG:
        LLM.chet = True
        code, txt = hoi(client, CAU_CU[lg], lg, {"kind": "about_result"},
                        {"factory_code": "TMS", "last_entity": "oee", "last_time_from": HQ, "last_time_to": HQ,
                         "nguong_gia_dinh": {"oee": {"min": 90}}}, bang=BANG_CU)
        than_cu = "\n\n".join(txt.split("\n\n")[1:])
        nd_cu = N.nhan_dinh([dict(r) for r in BANG_CU], "oee", ky=(HQ, HQ), nguong_gia_dinh={"oee": {"min": 90}})
        mong = K.dong_nhan_dinh(nd_cu, lg)
        co = [d for d in than_cu.splitlines() if d.startswith("- ")]
        check("A4 %s bang cu + LLM rong: dong nhan dinh = dong_nhan_dinh (MOT bo), khong ban van_ban rieng" % lg,
              code == 200 and co == mong, (co, mong))
        # Chi xet phan DONG NHAN DINH (cau "Bang gan nhat co N dong..." truoc do la cau co dinh khac, vi/en — ngoai bai)
        check("A4 %s bang cu + LLM rong: dong nhan dinh khong lo loi dan LLM (Σ, MỐC NỘI TẠI, INTERNAL, ten cot tho)"
              % lg, bool(co) and not any(k in than_cu for k in ("Σ", "MỐC NỘI TẠI", "INTERNAL REFERENCE", "work_minutes"))
              and not any(k in d for d in co for k in ("oee_pct", "_")), than_cu)
        check("A4 %s bang cu + LLM rong: dong nhan dinh khong roi ngon ngu" % lg, bool(co)
              and not roi_ngon_ngu("\n".join(co), lg), (roi_ngon_ngu("\n".join(co), lg), co))
finally:
    LLM.chet = False
    (groq_keys.chat_async, synthesis.generate_analysis, synthesis.answer_about_result, appmod.planner,
     gio_vn.bay_gio, N._DUONG_DAN_NGUONG, llm_router.route_llm) = _goc
    restore()
    shutil.rmtree(CT_DIR, ignore_errors=True)

check("0 ket noi mang (0 Groq / MES / DB that)", not MANG, MANG[:5])

# ================================================================ D. dot bien
if not LA_CON:
    KTL, CS, APP = "app/ai/khung_tra_loi.py", "app/ai/chan_so.py", "app/app.py"
    SAI_GOC = set(SAI)
    DOT_BIEN = {
        "M1 dao nguon nguong (anh dat <-> da duyet)":
            (KTL, '_NHAN_NGUON[lang][0 if n.get("nguon") == _nd.NGUON_GIA_DINH else 1]',
             '_NHAN_NGUON[lang][1 if n.get("nguon") == _nd.NGUON_GIA_DINH else 0]'),
        "M2 bo gia tri nguong (chi con nhan nguon)":
            (KTL, "    if not txt:\n        return nhan", "    if True:\n        return nhan"),
        "M3 _lang: ko -> vi":
            (KTL, 'else (2 if loc.startswith("ko") else 1)', 'else (0 if loc.startswith("ko") else 1)'),  # BAI56: _lang nay di qua ktl.ngon_ngu
        "M4 gia tri chi so: ko dinh dang kieu vi":
            (KTL, '    s = _nd._fmt(x, lang == "vi")', '    s = _nd._fmt(x, lang != "en")'),
        "M5 ky mo lay gio may (khong phai dong ho cua nhan_dinh)":
            (KTL, 'den = _sach_ten(nd.get("tinh_den")) if nd.get("tinh_den") is not None else ""',
             'den = __import__("time").strftime("%H:%M") if nd.get("tinh_den") is not None else ""'),
        "M6 hoi sinh bo dung song song trong app":
            (APP, "def _empty_result_message(execution_plan: dict, locale: str) -> str:",
             "def _tom_tat_du_phong(result, nd, locale):\n    return \"Fetched %d rows\" % len(result)\n\n\n"
             "def _empty_result_message(execution_plan: dict, locale: str) -> str:"),
        "M7 chan_so boc _dong_mau thanh ham rieng":
            (CS, "from app.ai.khung_tra_loi import dong_nhan_dinh as _dong_mau  # noqa: F401",
             "def _dong_mau(nd, lang):  # noqa: E302\n    return dong_nhan_dinh(nd, lang)"),
        "M8 xep hang in so lech du lieu (+0,37)":
            (KTL, "gt = _gia_tri(it[1], t, lang)",
             "gt = _gia_tri((it[1] + 0.37) if isinstance(it[1], (int, float)) else it[1], t, lang)"),
        "M9 dao dem dat / khong dat":
            (KTL, 'd[0 if x["trang_thai"] == _nd.TT_DAT else 1] += 1', 'd[1 if x["trang_thai"] == _nd.TT_DAT else 0] += 1'),
        "M10 app goi du phong voi locale co dinh en":
            (APP, "analysis_text = cau_du_phong(result, _nd, locale)", 'analysis_text = cau_du_phong(result, _nd, "en")'),
        "M11 cau_mau dung dong en cho moi ngon ngu":
            (CS, "for d in dong_nhan_dinh(nd, lang):", 'for d in dong_nhan_dinh(nd, "en"):'),
        # --- BAI 49 SUA (5fd31dc): nhanh about_result + LLM rong ---
        "M12 app goi lai van_ban (loi dan LLM) de in ra nguoi dung o nhanh bang cu":
            (APP, '                    _vb_nd = "\\n".join(dong_nhan_dinh(\n'
                  '                        _nd_mod.nhan_dinh(last_rows, _ent_nd, ky=(_s_nd.get("from"), _s_nd.get("to")), '
                  'nguon=_src),\n'
                  '                        locale))\n',
             '                    _vb_nd = _nd_mod.van_ban(\n'
             '                        _nd_mod.nhan_dinh(last_rows, _ent_nd, ky=(_s_nd.get("from"), _s_nd.get("to")), '
             'nguon=_src),\n'
             '                        str(locale).startswith("vi"))\n'
             '                    _vb_nd = _vb_nd.split("\\n", 1)[1].strip() if "\\n" in _vb_nd else ""\n'),
        "M13 nhanh bang cu + LLM rong bo dong nhan dinh":
            (APP, "                    if _vb_nd:\n", "                    if False:\n"),
        "M14 nhanh bang cu + LLM rong dung locale co dinh en":
            (APP, '                    _vb_nd = "\\n".join(dong_nhan_dinh(\n'
                  '                        _nd_mod.nhan_dinh(last_rows, _ent_nd, ky=(_s_nd.get("from"), _s_nd.get("to")), '
                  'nguon=_src),\n'
                  '                        locale))\n',
             '                    _vb_nd = "\\n".join(dong_nhan_dinh(\n'
             '                        _nd_mod.nhan_dinh(last_rows, _ent_nd, ky=(_s_nd.get("from"), _s_nd.get("to")), '
             'nguon=_src),\n'
             '                        "en"))\n'),
    }
    RE_SAI = re.compile(r"^SAI  (.*?)(?: -> .*)?$", re.M)
    for ten_db, (f, a, b) in DOT_BIEN.items():
        d = tempfile.mkdtemp(prefix="sun_b49t_db_")
        try:
            dst = os.path.join(d, "Backend")
            shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", ".env*", "docs"))
            p = os.path.join(dst, f)
            src = open(p, encoding="utf-8").read()
            if src.count(a) != 1:
                check("D %s: moc xuat hien dung 1 lan" % ten_db, False, src.count(a))
                continue
            open(p, "w", encoding="utf-8").write(src.replace(a, b))
            r = subprocess.run([sys.executable, os.path.join(dst, "tests", "test_b49_tester.py")], cwd=dst,
                               env=dict(os.environ, B49T_CON="1"), capture_output=True, text=True, timeout=900)
            moi = sorted({m.group(1) for m in RE_SAI.finditer(r.stdout)} - SAI_GOC)
            check("D %s -> bi bat (ca SAI moi so voi ban goc)" % ten_db, r.returncode != 0 and bool(moi),
                  (r.returncode, r.stdout[-400:], r.stderr[-400:]))
            print("ok   %s -> %d ca SAI moi, vd: %s" % (ten_db, len(moi), moi[:1]) if moi else "     %s: KHONG BAT" % ten_db)
        finally:
            shutil.rmtree(d, ignore_errors=True)

socket.socket.connect = _CONNECT_GOC
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
