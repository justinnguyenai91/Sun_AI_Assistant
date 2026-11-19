# -*- coding: utf-8 -*-
"""BAI 49 (G4, tang 6 lap cau) — MOT bo dung cau khong qua LLM cho ban nhan dinh (khung_tra_loi.dong_nhan_dinh /
cau_du_phong), dung chung cho app (LLM chet — Groq 429) va chan_so.cau_mau (cau LLM co so la, viet lai khong sach).

Truoc BAI 49 co HAI bo: app._tom_tat_du_phong chi in tong (bo trang thai nguong + xep hang ma nhan_dinh da tinh —
H7383.3), chan_so._dong_mau khong phan biet "nguong anh dat" / "nguong da duyet" (H53). 0 Groq / 0 MES / 0 DB.

A. Bo dung (vi / en / ko): nguon nguong doc tu nhan_dinh (nguoi dung dat / da duyet, kem gia tri nguong), hai nguon
   cung chi so -> hai dong, xep hang, ky mo "tinh den HH:MM" (khong dong dat), so dong + tong cot so luong theo dinh
   dang locale, nd rac / None / so tran khong nem loi.
B. Hai noi goi dung CUNG bo: chan_so.cau_mau = dau cau + dong_nhan_dinh (moi dong qua kiem_so); cau_du_phong = dong bang
   + dong_nhan_dinh + dong "AI tam khong kha dung".
C. /analyze that (khung test_dinh_tuyen_chung): phien da dat nguong OEE 95% (H7383), LLM chet -> cau du phong co dong
   "theo nguong anh dat (≥ 95%)" + xep hang, ko bang tieng Han; KIEM_SO_CHAN=1 + LLM viet so la -> cau mau cung dong.
   E633: phieu that co khung thoi_gian (phieu_hq); phieu cu khong khung van hoi lai ky (ca nguoc).
D. Dot bien (ban sao Backend trong mkdtemp) — moi dot bien phai lam bo nay do.
Chay tu Backend: python tests/test_b49.py. B49_CON=1 -> chi A-C (dung cho dot bien), khong de quy.
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import copy
import datetime as dt
import logging
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
LA_CON = os.environ.get("B49_CON") == "1"
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
CUT = SRC.index("logging.disable(logging.NOTSET)")
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102
os.environ.pop("KIEM_SO_CHAN", None)
install, restore, TestClient, appmod, Planner, Groq, FC, Ctx = (NS[k] for k in (
    "install", "restore", "TestClient", "appmod", "Planner", "Groq", "FC", "Ctx"))
API_KEY = NS["API_KEY"]

from app.ai import chan_so, groq_keys, kiem_so, synthesis  # noqa: E402
from app.ai import khung_tra_loi as K  # noqa: E402
from app.ai import nhan_dinh as N  # noqa: E402
from app.dw import gio_vn  # noqa: E402
from app.planner.metrics_insights import MetricsComputer  # noqa: E402

logging.disable(logging.CRITICAL)
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


LANG = ("vi", "en", "ko")
DAT = {"vi": ("ngưỡng anh đặt", "ngưỡng đã duyệt"), "en": ("the threshold you set", "the approved threshold"),
       "ko": ("설정하신 기준", "승인된 기준")}
LINE = MetricsComputer.enrich_rows([
    {"lineCode": "L1", "totalPlanQty": 200, "totalActualQty": 190, "totalDefectQty": 19},
    {"lineCode": "L2", "totalPlanQty": 1000, "totalActualQty": 500, "totalDefectQty": 5},
    {"lineCode": "L3", "totalPlanQty": 300, "totalActualQty": 330, "totalDefectQty": 0},
])
KY_DONG = ("2026-09-01", "2026-09-30")
KY_MO = ("2026-10-01", "2026-10-14")
GIO_GOC = gio_vn.bay_gio


def nd_cua(nguong, gia_dinh, ky=KY_DONG):
    return N.nhan_dinh([dict(r) for r in LINE], "production", ky=ky, nguong=nguong, nguong_gia_dinh=gia_dinh)


ND_GD = nd_cua({}, {"plan_attainment": {"min": 95}})                     # nguong nguoi dung dat
ND_CT = nd_cua({"*": {"plan_attainment": {"min": 90}}}, {})                # nguong da duyet (YAML)
ND_KHONG = nd_cua({}, {})
check("chuan bi: nd co nguong + xep hang", ND_GD.get("co_nguong") and ND_CT.get("co_nguong")
      and ND_GD.get("xep_hang") and not ND_KHONG.get("co_nguong"), (ND_GD.get("co_nguong"), ND_CT.get("co_nguong")))

# ================================================================ A. bo dung
NGUONG_TXT = {"vi": ("(≥ 95%)", "(≥ 90%)"), "en": ("(≥ 95%)", "(≥ 90%)"), "ko": ("(≥ 95%)", "(≥ 90%)")}
DONG_DAT = {"vi": "2 dòng đạt, 1 dòng không đạt", "en": "2 rows meet it, 1 rows do not", "ko": "달성 2행, 미달 1행"}
XH = {"vi": "cao nhất: L3 (110%); thấp nhất: L2 (50%)", "en": "highest: L3 (110%); lowest: L2 (50%)",
      "ko": "최고: L3 (110%); 최저: L2 (50%)"}
for lg in LANG:
    gd, ct = K.dong_nhan_dinh(copy.deepcopy(ND_GD), lg), K.dong_nhan_dinh(copy.deepcopy(ND_CT), lg)
    dg = [d for d in gd if DONG_DAT[lg] in d]
    dc = [d for d in ct if DONG_DAT[lg] in d]
    check("A %s nguoi dung dat: mot dong dat, nguon 'dat' + gia tri nguong" % lg,
          len(dg) == 1 and DAT[lg][0] in dg[0] and DAT[lg][1] not in dg[0] and NGUONG_TXT[lg][0] in dg[0], gd)
    check("A %s da duyet: mot dong dat, nguon 'da duyet' + gia tri nguong" % lg,
          len(dc) == 1 and DAT[lg][1] in dc[0] and DAT[lg][0] not in dc[0] and NGUONG_TXT[lg][1] in dc[0], ct)
    check("A %s xep hang co mat (cao / thap nhat)" % lg, any(XH[lg] in d for d in gd), gd)
    check("A %s khong nguong: khong dong dat" % lg,
          not any(DONG_DAT[lg].split(",")[0][:3] in d and (DAT[lg][0] in d or DAT[lg][1] in d)
                  for d in K.dong_nhan_dinh(copy.deepcopy(ND_KHONG), lg)))
    check("A %s moi dong mot dong that, khong dau hieu noi bo" % lg,
          all(len(d.splitlines()) == 1 and not any(k in d for k in chan_so._NOI_BO) for d in gd + ct), gd + ct)

# hai nguon / hai muc nguong cua CUNG chi so -> hai dong (khong gop dem, khong lay nguong dau)
ND_HAI = copy.deepcopy(ND_GD)
_tt = [x for x in ND_HAI["trang_thai"] if x.get("chi_so") == "plan_attainment"]
_tt[0]["nguong"] = {"min": 90.0, "nguon": N.NGUON_CHINH_THUC}
for lg in LANG:
    dd = [d for d in K.dong_nhan_dinh(ND_HAI, lg) if DAT[lg][0] in d or DAT[lg][1] in d]
    check("A %s hai nguon cung chi so -> hai dong dat" % lg, len(dd) == 2
          and any(DAT[lg][0] in d for d in dd) and any(DAT[lg][1] in d for d in dd), dd)

# khoang min..max (ty le loi da duyet)
ND_KH = nd_cua({"*": {"defect": {"max": 3}}}, {})
for lg, mong in (("vi", "ngưỡng đã duyệt (≤ 3%)"), ("en", "the approved threshold (≤ 3%)"), ("ko", "승인된 기준(≤ 3%)")):
    check("A %s nguong max: '%s'" % (lg, mong), any(mong in d for d in K.dong_nhan_dinh(ND_KH, lg)),
          K.dong_nhan_dinh(ND_KH, lg))

# ky mo: "tinh den HH:MM" tu nhan dinh, khong dong dat
try:
    _moc = dt.datetime(2026, 10, 10, 10, 15, tzinfo=gio_vn.VN)
    gio_vn.bay_gio = lambda now=None: GIO_GOC(now if now is not None else _moc)
    ND_MO = nd_cua({}, {"plan_attainment": {"min": 95}}, ky=KY_MO)
finally:
    gio_vn.bay_gio = GIO_GOC
for lg, mong in (("vi", "tính đến 10:15"), ("en", "up to 10:15"), ("ko", "10:15까지")):
    dm = K.dong_nhan_dinh(copy.deepcopy(ND_MO), lg)
    check("A %s ky mo: '%s', khong dong dat" % (lg, mong), ND_MO.get("ky_mo") and any(mong in d for d in dm)
          and not any(DAT[lg][0] in d for d in dm), (ND_MO.get("ky_mo"), ND_MO.get("tinh_den"), dm))

# dong bang + dinh dang so theo locale (BAI 56 v5: nhan cot ko tu columns.NHAN, truoc v5 ko dung nhan en)
for lg, dau, tong in (("vi", "Đã lấy 3 dòng dữ liệu — tổng: ", "Thực tế = 1.020"),
                      ("en", "Fetched 3 rows — totals: ", "Actual = 1,020"),
                      ("ko", "데이터 3행을 가져왔습니다 — 합계: ", "실적 = 1,020")):
    t = K.cau_du_phong([dict(r) for r in LINE], copy.deepcopy(ND_GD), lg)
    check("A %s cau du phong: dong bang '%s' + '%s', khong cong cot %%" % (lg, dau, tong),
          t.startswith(dau) and tong in t.splitlines()[0] and "percent" not in t and "totalActualQty" not in t, t)
check("A vi khong con '1,020' (doc nhu 1,02)", "1,020" not in K.cau_du_phong([dict(r) for r in LINE], ND_GD, "vi"))

# rac / None / so tran: khong nem loi
RAC = [None, {}, [], "x", 123, {"tong": "x"}, {"tong": {"oee": {"gop": True, "gia_tri": float("inf")}}},
       {"co_nguong": True, "trang_thai": [None, {"trang_thai": N.TT_DAT, "chi_so": "oee", "nguong": "x"}]},
       {"xep_hang": [None, {"chi_so": "oee", "cao_nhat": [["a\nb", 1]], "thap_nhat": "x"}]},
       {"ky_mo": True, "tinh_den": "10:15\n- Giả"}]
for lg in LANG:
    for x in RAC:
        try:
            dd = K.dong_nhan_dinh(copy.deepcopy(x), lg)
            t = K.cau_du_phong([{"qty": 10 ** 400}, {"qty": 5}, {"qty": float("inf")}, {"big": 1e308},
                                {"big": 1e308}, "rac", None], copy.deepcopy(x), lg)
            ok = isinstance(dd, list) and all(len(d.splitlines()) == 1 for d in dd) and isinstance(t, str) and t
        except Exception as e:  # noqa: BLE001
            ok, t = False, repr(e)
        check("A %s rac %r: khong nem loi, moi dong mot dong" % (lg, str(x)[:40]), ok, t)
check("A nd None: chi dong bang + 'AI khong kha dung'",
      K.cau_du_phong([dict(r) for r in LINE], None, "en").splitlines()[1:] == ["(AI commentary temporarily unavailable.)"])

# ================================================================ B. hai noi goi, MOT bo
BANG = [dict(r) for r in LINE]


def nguon_cua(nd):
    kiem_so.begin()
    kiem_so.ghi_nguon(rows=copy.deepcopy(BANG), nhan_dinh=[nd, None])
    return kiem_so.nguon_payload({"planner_result": {"data": copy.deepcopy(BANG)}})


for ten, nd in (("dat", ND_GD), ("da_duyet", ND_CT), ("khoang", ND_KH)):
    for lg in LANG:
        dong = K.dong_nhan_dinh(copy.deepcopy(nd), lg)
        cau, loai = chan_so.cau_mau(nguon_cua(copy.deepcopy(nd)), "san luong", lg, True)
        check("B %s/%s chan_so.cau_mau = dau cau + dong_nhan_dinh (moi dong qua kiem_so)" % (ten, lg),
              loai == "cau_mau" and cau.splitlines() == [chan_so._DAU_MAU[lg]] + dong, (loai, cau, dong))
        t = K.cau_du_phong(copy.deepcopy(BANG), copy.deepcopy(nd), lg)
        check("B %s/%s cau_du_phong = dong bang + dong_nhan_dinh + dong AI" % (ten, lg),
              t.splitlines()[1:-1] == dong, (t, dong))
check("B chan_so._dong_mau la CUNG ham (ten cu tro bo dung, khong phai ban thu hai)",
      chan_so._dong_mau is K.dong_nhan_dinh)
check("B app khong con bo dung rieng", not hasattr(appmod, "_tom_tat_du_phong"))

# ================================================================ C. /analyze that
ROWS_OEE = [{"line": "RA01", "oa_pct": 90.0, "op_pct": 95.0, "oq_pct": 99.0, "oee_pct": 84.65},
            {"line": "BA00", "oa_pct": 98.0, "op_pct": 99.0, "oq_pct": 99.0, "oee_pct": 96.05},
            {"line": "CA02", "oa_pct": 97.0, "op_pct": 99.0, "oq_pct": 99.5, "oee_pct": 95.55}]
HQ = "2026-10-20"
NOW = dt.datetime(2026, 10, 21, 14, 37, tzinfo=gio_vn.VN)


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
        raise RuntimeError("Groq 429 gia")
    return {"choices": [{"message": {"content": LLM.cau or "OEE ổn."}}]}


async def planner_gia(request):
    dec = {"entity": "oee", "action": "statistic", "group_by": ["line"], "order_by": None, "limit": None,
           "metrics": None, "template_id": "x", "adapter": "oee", "viz": "table",
           "filters": {"factoryCode": "TMS", "from": HQ, "to": HQ}}
    return {"data": [dict(r) for r in ROWS_OEE], "count": len(ROWS_OEE), "_execution_plan": dec,
            "_semantic_plan": None}


SID = [0]


def hoi(client, cau, lg, saved, phieu=None):
    SID[0] += 1
    sid = "b49-%d" % SID[0]
    Groq.plan = phieu if phieu is not None else phieu_hq(lg)
    for k in [k for k in FC.store if k.startswith("toolsel:") or k.startswith("session:")]:
        FC.store.pop(k, None)
    Ctx.saved = dict(saved)
    r = goi_analyze(client, "/analyze", json={"input": cau, "context": {"mesToken": "token-test-b111-gia", "locale": lg, "session_id": sid, "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + API_KEY})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


CAU = {"vi": "OEE hôm qua TMS theo line", "en": "OEE yesterday TMS by line", "ko": "어제 TMS 라인별 OEE"}
DAU_DP = {"vi": "Đã lấy 3 dòng dữ liệu", "en": "Fetched 3 rows", "ko": "데이터 3행을 가져왔습니다"}
DAT_OEE = {"vi": "theo ngưỡng anh đặt (≥ 95%): 2 dòng đạt, 1 dòng không đạt",
           "en": "against the threshold you set (≥ 95%): 2 rows meet it, 1 rows do not",
           "ko": "설정하신 기준(≥ 95%) 대비: 달성 2행, 미달 1행"}
XH_OEE = {"vi": "OEE cao nhất: BA00", "en": "OEE highest: BA00", "ko": "OEE 최고: BA00"}
SAVED = {"nguong_gia_dinh": {"oee": {"min": 95}}}

# E633 (E300/E312): the fake LLM returns a real ticket whose thoi_gian names
# yesterday in the question's own language (like test_b98_synthesis.phieu_hq).
# A scripted old plan carries no frame, so _validate drops its args.from/to
# and the app asks the period back; the period must come from the ticket.
TG_HQ = {"vi": "hôm qua", "en": "yesterday", "ko": "\uc5b4\uc81c"}


def phieu_hq(locale):
    return {"loai_cau": "du_lieu", "cong_cu": "oee", "chi_so": ["oee"],
            "thoi_gian": {"kieu": "ky_lich", "nguyen_van": TG_HQ[locale],
                          "don_vi": "ngay", "vi_tri": "truoc"}}


_goc = (groq_keys.chat_async, synthesis.generate_analysis, appmod.planner, gio_vn.bay_gio)
install()
try:
    groq_keys.chat_async = chat_gia
    synthesis.generate_analysis = NS["REAL"]["analysis"]
    appmod.planner = type("P", (), {"execute": staticmethod(planner_gia)})
    gio_vn.bay_gio = lambda now=None: NOW if now is None else GIO_GOC(now)
    client = TestClient(appmod.app, raise_server_exceptions=False)
    for lg in LANG:
        LLM.chet, LLM.cau, LLM.viet_lai = True, None, None
        code, b = hoi(client, CAU[lg], lg, SAVED)
        txt = str(b.get("chat_text") or "")
        check("C %s LLM chet: 200 + dong bang theo ngon ngu" % lg, code == 200 and DAU_DP[lg] in txt, (code, txt))
        check("C %s LLM chet: dat / khong dat theo NGUONG ANH DAT (H7383.3)" % lg, DAT_OEE[lg] in txt, txt)
        check("C %s LLM chet: xep hang co mat" % lg, XH_OEE[lg] in txt, txt)
        check("C %s LLM chet: ko khong roi ve tieng Anh" % lg, lg != "ko" or "Fetched" not in txt, txt)
    os.environ["KIEM_SO_CHAN"] = "1"
    try:
        for lg in LANG:
            LLM.chet, LLM.cau, LLM.viet_lai = False, "OEE trung bình 77,7% (777 pcs).", "OEE 77,7%."
            code, b = hoi(client, CAU[lg], lg, SAVED)
            txt = str(b.get("chat_text") or "")
            check("C %s KIEM_SO_CHAN + so la: cau mau (dau cau chan_so)" % lg,
                  code == 200 and chan_so._DAU_MAU[lg] in txt and "777" not in txt, (code, txt))
            check("C %s cau mau: CUNG dong dat theo nguong anh dat" % lg, DAT_OEE[lg] in txt, txt)
    finally:
        os.environ.pop("KIEM_SO_CHAN", None)
    # E633 nguoc: phieu cu (args from/to, khong khung) -> _validate bo ky -> van hoi lai ky.
    _cu = {"kind": "data", "tool": "oee", "entity": "oee", "args": {"factory": "TMS", "from": HQ, "to": HQ}}
    _code, _b = hoi(client, CAU["vi"], "vi", SAVED, _cu)
    check("C nguoc phieu cu khong khung -> van hoi lai ky", _code == 200
          and "Bạn muốn xem số liệu của khoảng thời gian nào?" in str(_b.get("chat_text") or ""), (_code, _b))
finally:
    groq_keys.chat_async, synthesis.generate_analysis, appmod.planner, gio_vn.bay_gio = _goc
    restore()

# ================================================================ D. dot bien
if not LA_CON:
    KTL, CS, APP = "app/ai/khung_tra_loi.py", "app/ai/chan_so.py", "app/app.py"
    DOT_BIEN = {
        "app goi bo dung khong co nhan dinh (tom tat chi in tong nhu cu)":
            (APP, "analysis_text = cau_du_phong(result, _nd, locale)", "analysis_text = cau_du_phong(result, None, locale)"),
        "bo nguon nguong (luon 'da duyet')":
            (KTL, '_NHAN_NGUON[lang][0 if n.get("nguon") == _nd.NGUON_GIA_DINH else 1]', "_NHAN_NGUON[lang][1]"),
        "chan_so khong qua bo dung (roi cau co dinh)":
            (CS, "for d in dong_nhan_dinh(nd, lang):", "for d in dong_nhan_dinh(None, lang):"),
        "ko roi ve en o duong du phong":
            (KTL, "def cau_du_phong(rows: Any, nd: Any, locale: Any) -> str:\n    \"\"\"",
             "def cau_du_phong(rows: Any, nd: Any, locale: Any) -> str:\n    locale = \"en\" if _lang(locale) == \"ko\" "
             "else locale\n    \"\"\""),
        "tong cot dinh dang en cho moi locale":
            (KTL, '_nd._fmt(float(round(tot)), lang == "vi")', '"{:,.0f}".format(tot)'),
        "ky mo bo 'tinh den'": (KTL, 'out.append(m["ky_mo_den"] % den if den else m["ky_mo"])', 'out.append(m["ky_mo"])'),
        "gop dem theo chi so (nguong dau thang)":
            (KTL, 'd = dem.setdefault((t, _nhan_nguong(x.get("nguong"), t, lang)), [0, 0])',
             'd = dem.setdefault((t, _nhan_nguong(next(y.get("nguong") for y in nd["trang_thai"] if y.get("chi_so") == '
             't), t, lang)), [0, 0])'),
    }
    for ten, (f, a, b) in DOT_BIEN.items():
        d = tempfile.mkdtemp(prefix="sun_b49_db_")
        try:
            dst = os.path.join(d, "Backend")
            shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", ".env*", "docs"))
            p = os.path.join(dst, f)
            src = open(p, encoding="utf-8").read()
            if src.count(a) != 1:
                check("D dot bien %s: moc dung 1 lan" % ten, False, src.count(a))
                continue
            open(p, "w", encoding="utf-8").write(src.replace(a, b))
            r = subprocess.run([sys.executable, os.path.join(dst, "tests", "test_b49.py")], cwd=dst,
                               env=dict(os.environ, B49_CON="1"), capture_output=True, text=True, timeout=900)
            check("D dot bien %s -> test do" % ten, r.returncode != 0 and "SAI " in r.stdout,
                  (r.returncode, r.stdout[-300:], r.stderr[-300:]))
        finally:
            shutil.rmtree(d, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
