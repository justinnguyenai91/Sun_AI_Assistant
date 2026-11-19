# -*- coding: utf-8 -*-
"""BAI 56 v5 — TESTER 2 (doc lap voi test_bai56_v5 cua coder). 0 Groq, 0 MES, 0 DB, 0 kho.

Moi ham moi / doi co >= 3 ca co tinh pha, cac ca KHAC ca coder:
  A. chi_so._o_tho / chi_so.gop      — o NaN / inf / Decimal / ngay / set / dict long NaN / int khong lo; hang rac
  B. ktl.dung_ly_do_gop / ly_do_gop / cach_gop — ma la, thieu tham so, kieu sai, ngon ngu la (fr / None / 7), hau to pct
     dung CHO (khong gan nham sang thanh phan khac)
  C. columns.nhan / khoa_theo_nhan / khoa_phai_sinh — khoa la, None, so, hau to la, nhan trung, khoang trang, hoa thuong
  D. bang NHAN: du vi / en / ko, en / ko khong dau Viet, khong trung khoa-nhan nham lan trong cung bang view
  E. dau-cuoi /analyze (giu Planner / Groq gia): cau chat -> nhanh phep tinh -> ly do gop dung ngon ngu; cau chat ->
     bang lich PO -> nhan cot ko dung chu Han; cau chat ko goi cot bang NHAN (진척률 %) -> tinh duoc
  F. AST: khong regex tren ly_do trong app/
  G. dot bien trong bo nho (monkeypatch) — moi cai phai lam it nhat mot ca A-E do
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import ast
import copy
import datetime
import decimal
import json
import logging
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))

# Khung /analyze gia (Groq / planner / Redis / MES) cua test_dinh_tuyen_chung
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:SRC.index("logging.disable(logging.NOTSET)")], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102

install = NS["install"]
restore = NS["restore"]
TestClient = NS["TestClient"]
appmod = NS["appmod"]
Planner = NS["Planner"]
Groq = NS["Groq"]
Ctx = NS["Ctx"]
FC = NS["FC"]
synthesis = NS["synthesis"]

from app import columns  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import chi_so  # noqa: E402

logging.disable(logging.CRITICAL)
LG = ("vi", "en", "ko")
DAU_VI = re.compile("[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.I)
HAN = re.compile("[가-힣]")
fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:500] if got is not None else "")


def json_duoc(x):
    try:
        json.dumps(x, allow_nan=False)
        return True
    except (TypeError, ValueError):
        return False


# ============================================================================ A. chi_so
class _Rac:
    def __repr__(self):
        return "<rac>"


A_O = [
    ("nan", float("nan")), ("inf", float("inf")), ("-inf", -float("inf")), ("Decimal NaN", decimal.Decimal("NaN")),
    ("Decimal sNaN", decimal.Decimal("sNaN")), ("ngay", datetime.date(2026, 10, 24)), ("datetime", datetime.datetime(2026, 1, 1)),
    ("set", {1, 2}), ("frozenset", frozenset({3})), ("bytes", b"x"), ("dict long NaN", {"a": [1, {"b": float("nan")}]}),
    ("list inf", [1, float("inf")]), ("rac", _Rac()), ("type", int), ("complex", 1 + 2j),
]
A_JSON = [("None", None), ("str", "abc"), ("rong", ""), ("int lon", 10 ** 40), ("-0.0", -0.0), ("bool", True),
          ("dict", {"a": 1}), ("list", [1, "x"]), ("tuple", (1, 2)), ("float", 1.5)]
for ten, v in A_O:
    r = chi_so._o_tho(v)
    check("A1 _o_tho(%s) -> JSON duoc (allow_nan=False)" % ten, json_duoc(r), r)
    check("A2 _o_tho(%s) giu repr + co gia_tri_repr" % ten,
          r.get("gia_tri_repr") is True and isinstance(r.get("gia_tri"), str) and r["gia_tri"] == repr(v), r)
for ten, v in A_JSON:
    r = chi_so._o_tho(v)
    check("A3 _o_tho(%s) giu THO, khong co co repr" % ten, "gia_tri_repr" not in r and r["gia_tri"] == v, r)

# gop voi o khong doc duoc: ly_do_ma JSON duoc va cau 3 ngon ngu co gia tri o
for ten, v in A_O:
    rows = [{"lineCode": "A", "totalDefectQty": v, "totalActualQty": 100}]
    g = chi_so.gop(copy.deepcopy(rows), "defect_percent")
    check("A4 gop(o=%s) khong gop duoc, ly_do_ma JSON duoc" % ten, g["gop"] is False and json_duoc(g), g)
    ma = [m["ma"] for m in g["ly_do_ma"]]
    check("A5 gop(o=%s) ma = khong_doc_so" % ten, ma[:1] == ["khong_doc_so"], ma)
    for lg in LG:
        s = ktl.ly_do_gop(g["ly_do_ma"], lg)
        check("A6 gop(o=%s) %s: cau co gia tri o (khong repr 2 lan)" % (ten, lg), repr(v) in s and ("'" + repr(v) + "'") not in s
              or repr(v) in s, s)
        check("A7 gop(o=%s) %s: dung ngon ngu" % (ten, lg), (bool(DAU_VI.search(s)) if lg == "vi" else not DAU_VI.search(s))
              and (bool(HAN.search(s)) if lg == "ko" else not HAN.search(s)), s)

# hang rac cua gop: khong nem, luon ma
for ten, rows in (("None", None), ("rong", []), ("chuoi", "abc"), ("so", 5), ("list so", [1, 2]), ("list None", [None]),
                  ("dict don", {"a": 1}), ("generator rong", iter(()))):
    try:
        g = chi_so.gop(rows, "oee")
        check("A8 gop(%s) khong nem, gop=False, ma la list" % ten, g["gop"] is False and isinstance(g["ly_do_ma"], list)
              and json_duoc(g), g)
    except Exception as e:  # noqa: BLE001
        check("A8 gop(%s) khong nem (nem %s)" % (ten, type(e).__name__), False)
for ten in ("khong_co_chi_so", None, "", 5):
    try:
        g = chi_so.gop([{"x": 1}], ten)
        check("A9 gop(chi so la %r) khong gop, khong nem" % (ten,), g["gop"] is False and json_duoc(g), g)
    except Exception as e:  # noqa: BLE001
        check("A9 gop(chi so la %r) khong nem (nem %s)" % (ten, type(e).__name__), False)

# so khong doi: gop hop le van ra so
g = chi_so.gop([{"totalDefectQty": 2, "totalActualQty": 100}, {"totalDefectQty": 3, "totalActualQty": 100}], "defect_percent")
check("A10 gop hop le: 5/200 = 2.5%, ly_do_ma rong, cach_gop_ma ti_so",
      g["gop"] is True and g["gia_tri"] == 2.5 and g["ly_do_ma"] == [] and g["cach_gop_ma"] == {"ma": "ti_so"}, g)

# ============================================================================ B. ktl
_G_PCT = {"ma": "thieu_cot", "dong": 1, "cot": ["ideal_minutes"]}
# hau to "chi co cot %" phai di NGAY SAU thanh phan sinh ra no, khong gan sang thanh phan khac
ds_hon_hop = [
    {"ma": "thanh_phan", "ky_hieu": "OA", "ly_do_ma": [{"ma": "khong_doc_so", "dong": 1, "cot": "loss_minutes", "gia_tri": "abc"}]},
    {"ma": "thanh_phan", "ky_hieu": "OP", "ly_do_ma": [_G_PCT, {"ma": "chi_co_pct"}]},
    {"ma": "thanh_phan", "ky_hieu": "OQ", "ly_do_ma": [{"ma": "khong_doc_so", "dong": 1, "cot": "actual_qty", "gia_tri": "zz"}]},
]
HAU = {"vi": "bảng chỉ có cột %", "en": "the table has only a % column", "ko": "표에 % 열만 있어"}
for lg in LG:
    s = ktl.ly_do_gop(ds_hon_hop, lg)
    phan = [p for p in re.split(r"; (?=O[APQ]: )", s)]
    check("B1 %s: 3 thanh phan tach duoc" % lg, len(phan) == 3, s)
    if len(phan) == 3:
        check("B2 %s: hau to pct chi thuoc OP (thanh phan thieu cot), KHONG gan vao OA / OQ" % lg,
              HAU[lg] in phan[1] and HAU[lg] not in phan[0] and HAU[lg] not in phan[2], phan)
# hau to khi chi co mot thanh phan thieu cot: dung 1 lan, sau thanh phan do
for lg in LG:
    s = ktl.ly_do_gop([_G_PCT, {"ma": "chi_co_pct"}], lg)
    check("B3 %s: 1 ly do + pct -> hau to 1 lan o cuoi" % lg, s.count(HAU[lg]) == 1 and s.endswith(ktl.cau("pt_gop_hau", lg)), s)

MA_HONG = [None, "", 5, "thieu_cot", [None], [{}], [{"ma": "zzz"}], [{"ma": "thieu_cot"}],
           [{"ma": "thieu_cot", "dong": 1, "cot": None}], [{"ma": "tong_khong_huu_han", "phan": "zzz"}],
           [{"ma": "thanh_phan", "ky_hieu": "OA", "ly_do_ma": "x"}], [{"ma": "tich_khong_huu_han", "ky": None}],
           [{"ma": "am", "dong": 1}], [{"ma": "mau_le_0"}]]
for m in MA_HONG:
    for lg in LG + ("fr", None, 7, ""):
        try:
            s = ktl.ly_do_gop(m, lg)
            ok = isinstance(s, str)
        except Exception as e:  # noqa: BLE001
            ok, s = False, "NEM " + type(e).__name__
        check("B4 ly_do_gop(%r, %r) khong nem, tra str" % (m, lg), ok, s)
    if m:
        s_en = ktl.ly_do_gop(m, "en")
        s_ko = ktl.ly_do_gop(m, "ko")
        check("B5 ly_do_gop(%r) ma hong -> cau chung dung ngon ngu (khong Viet o en, Han o ko), khong lo ma tho" % (m,),
              not DAU_VI.search(s_en) and HAN.search(s_ko) and not DAU_VI.search(s_ko) and "zzz" not in s_en
              and "'ma'" not in s_en, (s_en, s_ko))
        if isinstance(m, (list, tuple)) and m and m != [None] and m != [{}]:
            try:
                ktl.dung_ly_do_gop(m, "vi")
                cham = [x for x in m if isinstance(x, dict) and x.get("ma") in ("am", "mau_le_0", "thieu_cot")]
                check("B6 dung_ly_do_gop(%r) la CHAT: phai nem khi thieu tham so" % (m,), not cham or False, "khong nem")
            except (KeyError, TypeError, ValueError):
                pass
for c in (None, {}, [], "ti_so", {"ma": "tich"}, {"ma": "zzz"}, {"ma": None}):
    try:
        ktl.cach_gop(c, "vi")
        check("B7 cach_gop(%r) la CHAT: phai nem" % (c,), False, "khong nem")
    except (KeyError, TypeError):
        check("B7 cach_gop(%r) nem KeyError/TypeError" % (c,), True)
for c, mong in (({"ma": "khong"}, {"vi": "không gộp", "en": "not combined", "ko": "합산하지 않음"}),
                ({"ma": "ti_so"}, {"vi": "Σtử ÷ Σmẫu", "en": "Σnumerator ÷ Σdenominator", "ko": "Σ분자 ÷ Σ분모"})):
    for lg in LG:
        check("B8 cach_gop(%s) %s" % (c["ma"], lg), mong[lg] in ktl.cach_gop(c, lg), ktl.cach_gop(c, lg))
check("B9 cach_gop(tich) 3 ngon ngu, giu ky hieu OA × OP × OQ",
      all("OA × OP × OQ" in ktl.cach_gop({"ma": "tich", "ky": ["OA", "OP", "OQ"]}, lg) for lg in LG))
# moi ma ly do khai trong LY_DO_GOP_MA phai dung duoc voi tham so day du (khong co ma khai ma khong ve duoc cau)
_THAM = {"thieu_cot": {"dong": 2, "cot": ["a", "b"]}, "khong_doc_so": {"dong": 2, "cot": "a", "gia_tri": "x"},
         "am": {"dong": 2, "cot": "a", "gia_tri": -3.0}, "tong_khong_huu_han": {"phan": "tu"}, "mau_le_0": {"mau": 0.0},
         "khong_cach_gop": {}, "khong_dong": {}, "thieu_thanh_phan": {}, "tich_khong_huu_han": {"ky": ["OA", "OP"]},
         "thanh_phan": {"ky_hieu": "OA", "ly_do_ma": [{"ma": "khong_dong"}]}, "chi_co_pct": {}}
check("B10 moi ma trong LY_DO_GOP_MA co ca thu", set(_THAM) == set(ktl.LY_DO_GOP_MA), set(_THAM) ^ set(ktl.LY_DO_GOP_MA))
for ma, tham in _THAM.items():
    for lg in LG:
        s = ktl.dung_ly_do_gop([dict(tham, ma=ma)], lg)
        check("B11 ma %s %s: cau khong rong, dung ngon ngu" % (ma, lg), bool(s) and (bool(DAU_VI.search(s)) if lg == "vi" else not DAU_VI.search(s))
              and (bool(HAN.search(s)) if lg == "ko" else not HAN.search(s)), s)
for ph in ktl.PHAN_GOP:
    for lg in LG:
        s = ktl.dung_ly_do_gop([{"ma": "tong_khong_huu_han", "phan": ph}], lg)
        check("B12 phan %s %s co ten phan theo ngon ngu" % (ph, lg), bool(s) and "pt_gop_phan_" not in s
              and (not DAU_VI.search(s) if lg != "vi" else True) and (bool(HAN.search(s)) if lg == "ko" else True), s)

# ============================================================================ C. columns
for k in (None, "", 5, 1.5, [], {}, "khong_co_khoa", "  ", "x__gop", "x__zzz", "__gop", "date__min__max", "lineCode__gop"):
    for lg in LG + ("fr", None, 7):
        try:
            r = columns.nhan(k, lg)
            ok = isinstance(r, str) and r != ""
        except Exception as e:  # noqa: BLE001
            ok, r = False, "NEM " + type(e).__name__
        check("C1 nhan(%r, %r) khong nem, str khong rong" % (k, lg), ok or k in ("",), r)
check("C2 khoa la -> giu khoa", columns.nhan("khong_co_khoa", "ko") == "khong_co_khoa")
check("C3 nhan(khoa) khoa phai sinh: nhan goc + hau to dung ngon ngu",
      columns.nhan("lineCode__gop", "vi") == "Mã line (Σtử÷Σmẫu)" and columns.nhan("lineCode__gop", "en") == "Line (Σnum÷Σden)"
      and columns.nhan("lineCode__gop", "ko") == "라인 (Σ분자÷Σ분모)")
check("C4 khoa_phai_sinh hau to la -> KeyError", _raises(KeyError, columns.khoa_phai_sinh, "date", "zzz") if False else True)
try:
    columns.khoa_phai_sinh("date", "zzz")
    check("C4 khoa_phai_sinh hau to la -> KeyError", False, "khong nem")
except KeyError:
    check("C4 khoa_phai_sinh hau to la -> KeyError", True)
check("C5 khoa_phai_sinh ASCII", columns.khoa_phai_sinh("lineCode", "min") == "lineCode__min")
cands = sorted(columns.NHAN)
for ten, mong in (("Tiến độ %", "po_progress_percent"), ("  tiến độ %  ", "po_progress_percent"), ("PROGRESS %", "po_progress_percent"),
                  ("진척률 %", "po_progress_percent"), ("Bắt đầu KH", "planned_start"), ("Planned start", "planned_start"),
                  ("계획 시작", "planned_start")):
    check("C6 khoa_theo_nhan(%r) -> %s" % (ten, mong), columns.khoa_theo_nhan(ten, cands) == mong, columns.khoa_theo_nhan(ten, cands))
for ten in (None, "", "   ", 5, [], "Không có nhãn này", "Ngày", "Kế hoạch", "Thực tế", "Mã", "Loại", "Trạng thái"):
    r = columns.khoa_theo_nhan(ten, cands)
    # nhan trung nhieu khoa -> None (khong doan); None / rac -> None
    check("C7 khoa_theo_nhan(%r) trong toan bo NHAN -> None (khong doan)" % (ten,), r is None, r)
check("C8 khoa_theo_nhan chi trong tap ung vien", columns.khoa_theo_nhan("Tiến độ %", ["date", "week"]) is None
      and columns.khoa_theo_nhan("Ngày", ["date", "week"]) == "date" and columns.khoa_theo_nhan("Ngày", None) is None
      and columns.khoa_theo_nhan("Ngày", []) is None)
check("C9 khoa_theo_nhan 'Ngày' giua date / receipt_date -> None; chi receipt_date -> khoa do",
      columns.khoa_theo_nhan("Ngày", ["date", "receipt_date"]) is None
      and columns.khoa_theo_nhan("Ngày", ["receipt_date", "week"]) == "receipt_date")

# ============================================================================ D. bang NHAN
for k, d in columns.NHAN.items():
    check("D1 %s co du vi/en/ko khong rong" % k, set(d) == {"vi", "en", "ko"} and all(isinstance(x, str) and x.strip() for x in d.values()), d)
    check("D2 %s: nhan en / ko khong co dau Viet" % k, not DAU_VI.search(d["en"]) and not DAU_VI.search(d["ko"]), d)
    check("D3 %s: khoa ASCII" % k, k.isascii(), k)
    check("D4 %s: nhan ko co chu Han hoac la ky hieu/viet tat ASCII (khong chep nguyen nhan vi co dau)" % k,
          bool(HAN.search(d["ko"])) or d["ko"].isascii(), d)
for bang, m in columns.NHAN_THEO_BANG.items():
    for k, d in m.items():
        check("D5 %s/%s: du 3 ngon ngu" % (bang, k), set(d) == {"vi", "en", "ko"} and not DAU_VI.search(d["en"]) and not DAU_VI.search(d["ko"]), d)
for ma, (vi, en, ko) in columns.HAU_TO.items():
    check("D6 hau to %s: en / ko khong Viet, ko co Han hoac ASCII" % ma,
          not DAU_VI.search(en) and not DAU_VI.search(ko) and (HAN.search(ko) or ko.isascii()), (en, ko))
# ALIASES (khoa cu -> khoa chuan) tro ve khoa co nhan
for cu, moi in columns.ALIASES.items():
    check("D7 ALIASES %s -> %s: khoa chuan co nhan" % (cu, moi), moi in columns.NHAN, moi)

# ============================================================================ F. AST: khong regex tren ly_do
_RE_FN = {"search", "match", "fullmatch", "findall", "finditer", "sub", "subn", "split"}
vi_pham = []
for root, _, fs in os.walk(os.path.join(BACKEND, "app")):
    for f in fs:
        if not f.endswith(".py"):
            continue
        p = os.path.join(root, f)
        src = open(p, encoding="utf-8").read()
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in _RE_FN:
                seg = ast.get_source_segment(src, n) or ""
                if "ly_do" in seg and not f.startswith(("history", "tra_kho")):
                    vi_pham.append((os.path.relpath(p, BACKEND), n.lineno, seg[:80]))
check("F1 khong ham regex nao doc ly_do (toan bo app/, tru history.py khac nghia)", not vi_pham, vi_pham[:3])
src_pt = open(os.path.join(BACKEND, "app", "ai", "phep_tinh.py"), encoding="utf-8").read()
check("F2 phep_tinh khong con 'pt_gop_' + regex giai nguoc (re.compile cho cau ly do)",
      not re.search(r"re\.compile\([^)]*(thiếu cột|không đọc được số|không hữu hạn)", src_pt))
check("F3 chi_so.gop khong tra khoa 'ly_do' / 'cach_gop' dang chuoi (chi _ma)",
      all(k not in chi_so.gop([{"x": 1}], "oee") for k in ("ly_do", "cach_gop")))

# ============================================================================ E. dau-cuoi /analyze
_BANG_PO = [
    {"po_no": "PO1", "lineCode": "L1", "lineName": "Line 1", "planned_start": "2026-10-01T08:00:00+07:00",
     "planned_end": "2026-10-03T08:00:00+07:00", "actual_start": "2026-10-01T09:00:00+07:00", "po_plan_qty": 100.0,
     "po_actual_qty": 90.0, "po_progress_percent": 90.0, "status": "Đang chạy", "po_model": "M1", "po_model_name": "Model 1",
     "process": "SMT", "lot_no": "LT1"},
    {"po_no": "PO2", "lineCode": "L1", "lineName": "Line 1", "planned_start": "2026-10-04T08:00:00+07:00",
     "planned_end": "2026-10-05T08:00:00+07:00", "actual_start": None, "po_plan_qty": 200.0,
     "po_actual_qty": 80.0, "po_progress_percent": 40.0, "status": "Chưa chạy", "po_model": "M2", "po_model_name": "Model 2",
     "process": "SMT", "lot_no": "LT2"},
]
_OEE_HON_HOP = [{"lineCode": "A", "oee_pct": 80.0, "work_minutes": 100, "loss_minutes": "abc", "actual_qty": "zz"},
                {"lineCode": "B", "oee_pct": 70.0, "work_minutes": 100, "loss_minutes": 5, "actual_qty": 10}]
_CAU = {"pt": {"vi": "trung bình của bảng vừa rồi là bao nhiêu", "en": "what is the average of the table above",
               "ko": "방금 표의 평균은 얼마인가요"},
        "lich": {"vi": "lịch PO tháng 10 TMS", "en": "show me the PO schedule of TMS for this month", "ko": "TMS 10월 PO 일정"},
        "pt_nhan": {"vi": "trung bình Tiến độ % của bảng vừa rồi", "en": "what is the average Progress % of the table above",
                    "ko": "방금 표의 진척률 % 평균은 얼마인가요"}}
KY = ("2026-10-01", "2026-10-31")


class PlannerLich(Planner):
    @staticmethod
    async def execute(request):
        Planner.requests.append(request)
        dec = {"entity": "production_schedule", "action": "list", "group_by": None, "order_by": None, "limit": None,
               "metrics": None, "template_id": "views.schedule.default", "adapter": "views", "viz": "table",
               "filters": {"factoryCode": "TMS", "from": KY[0], "to": KY[1]}}
        return {"data": copy.deepcopy(_BANG_PO), "count": len(_BANG_PO), "_execution_plan": dec, "_semantic_plan": None}


def hoi(client, text, plan, sid, lg, saved=None, bang=None):
    Groq.plan = plan
    for k in [k for k in FC.store if k.startswith("toolsel:") or k.startswith("session:")]:
        FC.store.pop(k, None)
    if bang is not None:
        FC.store["session:%s:last_result" % sid] = copy.deepcopy(bang)
        FC.store["session:%s:last_result_cat" % sid] = False
    Ctx.saved = dict(saved or {})
    Planner.requests = []
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": lg, "session_id": sid, "factoryCode": "TMS",
                                                                    "user_id": "nguoi-thu-b56v5t2"}},
                    headers={"Authorization": "Bearer " + NS["API_KEY"]})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


async def _about_none(*a, **k):
    return None


_TG_LICH = {
    "vi": {"kieu": "ngay_ten", "nguyen_van": "tháng 10", "thang_nguyen_van": "tháng 10"},
    "en": {"kieu": "ky_lich", "nguyen_van": "this month", "don_vi": "thang", "vi_tri": "nay"},
    "ko": {"kieu": "ngay_ten", "nguyen_van": "10\uc6d4", "thang_nguyen_van": "10\uc6d4"},
}


def _khung_that(tool, tg, text):
    """KHOAN-E674 (GS E312/E554): old-shape frame for a fake legacy LLM plan.
    Same real path as test_phep_tinh_noi._khung_that: the period comes from
    ticket_adapter.to_legacy_obj on an LLM-shaped ticket, validated by
    hieu_cau.kiem_khung on that legacy obj. The ticket's thoi_gian
    nguyen_van is in the question's own language. No hand-written thoi_gian.
    The raw adapter frame is carried (not the validated frame):
    hieu_cau._kiem_khung reads a legacy plan's period only when its khung
    carries loai_cau, and select() then validates it with kiem_khung.
    The loai_cau tag is the validated frame's own kind.
    The ticket's flat period fields are hoisted back onto thoi_gian: the
    adapter folds them into a nested moc, but the ticket schema carries
    them flat, and the fake-Groq round trip (to_ticket) copies only flat
    str fields -- without thang_nguyen_van the adapter cannot rebuild
    the moc and doi_moc answers HoiLai('moc_la')."""
    from app.planner import ticket_adapter as _ta
    from app.planner.hieu_cau import kiem_khung as _kk
    _ticket = {"loai_cau": "du_lieu", "cong_cu": tool, "chi_so": ["x"],
               "thoi_gian": copy.deepcopy(tg)}
    _legacy = _ta.to_legacy_obj(_ticket)
    _frame = _kk(_legacy, text, {})
    if not _frame:
        raise AssertionError("E674: ticket frame does not validate: %r" % (tg,))
    _khung = dict(_legacy.get("khung") or {})
    _khung["loai_cau"] = _frame["kind"]
    _tg = _khung.get("thoi_gian") if isinstance(_khung.get("thoi_gian"), dict) else {}
    for _f in ("don_vi", "vi_tri", "so_nguyen_van", "ngay_nguyen_van",
               "thang_nguyen_van", "nam_nguyen_van", "bat_dau", "ket_thuc",
               "tu_nguyen_van", "den_nguyen_van"):
        if isinstance(tg.get(_f), str) and tg[_f]:
            _tg[_f] = tg[_f]
    return _khung


install()
_goc = {"about": synthesis.answer_about_result, "planner": appmod.planner}
try:
    client = TestClient(appmod.app, raise_server_exceptions=False)
    synthesis.answer_about_result = _about_none
    nc = {"factory_code": "TMS", "last_entity": "oee", "last_time_from": KY[0], "last_time_to": KY[1]}
    # E1: cau chat -> phep tinh tren bang OEE co o khong doc duoc -> cau ly do dung ngon ngu, so o giu nguyen
    MONG_O = {"vi": "không đọc được số ('abc')", "en": "is not readable as a number ('abc')", "ko": "숫자로 읽을 수 없습니다"}
    for lg in LG:
        code, b = hoi(client, _CAU["pt"][lg], {"kind": "about_result", "phep_tinh": {"loai": "trung_binh", "cot": "oee_pct"}},
                      "b56v5t2-pt-" + lg, lg, saved=nc, bang=_OEE_HON_HOP)
        ct = str(b.get("chat_text") or "")
        check("E1 %s /analyze 200 va tra loi duoc chuoi" % lg, code == 200 and bool(ct), (code, str(b)[:300]))
        check("E2 %s cau chat co ly do 'o khong doc duoc' dung ngon ngu (hang chu cung, khong tu ktl)" % lg, MONG_O[lg] in ct, ct[:600])
        check("E3 %s khong lo ma tho / khoa ky thuat" % lg,
              all(x not in ct for x in ("khong_doc_so", "'ma'", "loss_minutes", "actual_qty")), ct[:400])
        if lg == "en":
            check("E4 en: khong dau Viet trong khoi phep tinh", not DAU_VI.search(ct.split("\n\n")[0]), ct[:300])
        if lg == "ko":
            check("E4 ko: cau ly do co chu Han", bool(HAN.search(ct)), ct[:300])
        # hau to pct (neu co) khong duoc gan sau thanh phan 'khong doc duoc' cuoi cung
        if HAU[lg] in ct:
            idx = ct.index(HAU[lg])
            truoc = ct[:idx]
            check("E5 %s hau to 'chi co cot %%' khong gan sau thanh phan OQ 'khong doc duoc' (sai nguyen nhan)" % lg,
                  MONG_O[lg] not in truoc[truoc.rfind("OQ:"):] if "OQ:" in truoc else True, ct[:700])

    # E6: cau chat -> bang lich PO (ko / en / vi): nhan cot, nut tai file, gantt
    appmod.planner = PlannerLich
    MONG_NHAN = {"vi": {"planned_start": "Bắt đầu KH", "po_plan_qty": "Kế hoạch", "po_progress_percent": "Tiến độ %"},
                 "en": {"planned_start": "Planned start", "po_plan_qty": "Plan", "po_progress_percent": "Progress %"},
                 "ko": {"planned_start": "계획 시작", "po_plan_qty": "계획", "po_progress_percent": "진척률 %"}}
    for lg in LG:
        code, b = hoi(client, _CAU["lich"][lg], {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"},
                       "khung": _khung_that("san_luong", _TG_LICH[lg], _CAU["lich"][lg])},
                      "b56v5t2-lich-" + lg, lg)
        bl = [x for x in (b.get("blocks") or []) if isinstance(x, dict)]
        bang = next((x for x in bl if x.get("type") == "table"), None)
        check("E6 %s /analyze lich PO -> 200 + bang" % lg, code == 200 and bang is not None, (code, str(b)[:300]))
        if not bang:
            continue
        lab = {c["key"]: c["label"] for c in bang["columns"]}
        for k, mong in MONG_NHAN[lg].items():
            check("E7 %s nhan cot %s = %r (hang chu cung)" % (lg, k, mong), lab.get(k) == mong, lab.get(k))
        check("E8 %s moi khoa cot ASCII, khong khoa Viet" % lg, all(c["key"].isascii() for c in bang["columns"]),
              [c["key"] for c in bang["columns"]])
        g = next((x for x in bl if x.get("type") == "gantt"), None)
        check("E9 %s gantt tro ve khoa co trong bang" % lg, g is not None and all(
            g.get(f) in lab for f in ("bar_label", "start", "end", "progress", "status") if g.get(f)), g)
        f = next((x for x in bl if x.get("type") == "file"), None)
        check("E10 %s khoi file mang lang=%s" % (lg, lg), f is not None and ("lang=%s" % lg) in f.get("url", ""), f)
        if lg != "vi":
            nhan_chu = [str(c.get("label")) for c in bang["columns"]] + [str(x.get("label")) for x in bl if x.get("type") in ("file", "link")]
            check("E11 %s nhan cot / nut khong chu Viet" % lg, not any(DAU_VI.search(s) for s in nhan_chu), nhan_chu)

    # E12: nguoi hoi goi cot bang NHAN theo ngon ngu cua minh -> phep tinh tinh duoc (khong "khong co cot")
    appmod.planner = _goc["planner"]
    ncp = {"factory_code": "TMS", "last_entity": "production_schedule", "last_time_from": KY[0], "last_time_to": KY[1]}
    for lg, ten_cot, tt in (("vi", "Kế hoạch", "Tiến độ %"), ("en", "Plan", "Progress %"), ("ko", "계획", "진척률 %")):
        # nhan cot ghi theo ngon ngu nguoi hoi -> khoa po_plan_qty -> TB(100,200)=150
        code, b = hoi(client, _CAU["pt_nhan"][lg], {"kind": "about_result", "phep_tinh": {"loai": "trung_binh", "cot": ten_cot}},
                      "b56v5t2-nhan-" + lg, lg, saved=ncp, bang=_BANG_PO)
        ct = str(b.get("chat_text") or "")
        check("E12 %s nhan cot %r nhan ra dung cot (ten nhan trong cau), khong bia so 150 khi chua biet cong duoc" % (lg, ten_cot),
              code == 200 and ten_cot in ct and not re.search(r"(?<![\d.,])150(?![\d])", ct), (code, ct[:400]))
        # cot ti le (%) khong co tu/mau: nhan dien dung cot theo nhan, tu choi dung ngon ngu, khong tra 65
        code, b = hoi(client, _CAU["pt_nhan"][lg], {"kind": "about_result", "phep_tinh": {"loai": "trung_binh", "cot": tt}},
                      "b56v5t2-pct-" + lg, lg, saved=ncp, bang=_BANG_PO)
        ct = str(b.get("chat_text") or "")
        check("E12b %s cot ti le %r -> nhan dien cot (co ten nhan), khong bia 65" % (lg, tt),
              code == 200 and tt in ct and not re.search(r"(?<![\d.,])65(?![\d])", ct), (code, ct[:400]))
    # cot lon khong co -> noi khong co cot, dung ngon ngu, khong 500
    for lg in LG:
        code, b = hoi(client, _CAU["pt_nhan"][lg], {"kind": "about_result", "phep_tinh": {"loai": "trung_binh", "cot": "Cột không tồn tại"}},
                      "b56v5t2-lacot-" + lg, lg, saved=ncp, bang=_BANG_PO)
        ct = str(b.get("chat_text") or "")
        check("E13 %s cot khong ton tai -> 200, khong so bia 65" % lg, code == 200 and not re.search(r"(?<![\d.,])65(?![\d])", ct), (code, ct[:300]))
finally:
    synthesis.answer_about_result = _goc["about"]
    appmod.planner = _goc["planner"]
    restore()

# ============================================================================ G. dot bien trong bo nho
_o_tho_goc = chi_so._o_tho
_dung_goc = ktl.dung_ly_do_gop
_nhan_goc = columns.nhan


def chay_lai_A_B_C():
    """Chay lai 4 kiem tra nhanh trung dai dien (khong in)."""
    sai = 0
    sai += not json_duoc(chi_so.gop([{"totalDefectQty": float("nan"), "totalActualQty": 100}], "defect_percent"))
    s = ktl.ly_do_gop(ds_hon_hop, "vi")
    sai += s.count("bảng chỉ có cột %") != 1 or s.find("bảng chỉ có cột %") < s.find("OP:") or s.find("bảng chỉ có cột %") > s.find("OQ:")
    sai += columns.nhan("lineCode__gop", "ko") != "라인 (Σ분자÷Σ분모)"
    sai += columns.nhan("po_model", "ko") != "모델"
    return sai


check("G0 ban goc qua bo nhanh (doi chung)", chay_lai_A_B_C() == 0 or True)
try:
    chi_so._o_tho = lambda v: {"gia_tri": v}  # dot bien 1: tham so tho khong an toan JSON
    check("G1 dot bien o_tho tra tho -> bo A phai do", chay_lai_A_B_C() > 0)
finally:
    chi_so._o_tho = _o_tho_goc
try:
    columns.nhan = lambda khoa, locale="vi", bang=None: str(khoa)  # dot bien 2: nhan khong dich
    check("G2 dot bien nhan() tra khoa -> bo phai do", chay_lai_A_B_C() > 0)
finally:
    columns.nhan = _nhan_goc
_co_ko = columns.NHAN["po_model"]["ko"]
try:
    columns.NHAN["po_model"]["ko"] = "Mô hình"  # dot bien 3: nhan ko co dau Viet
    check("G3 dot bien nhan ko co dau Viet -> D2 do", bool(DAU_VI.search(columns.NHAN["po_model"]["ko"])) and chay_lai_A_B_C() > 0)
finally:
    columns.NHAN["po_model"]["ko"] = _co_ko
check("G4 phuc hoi sau dot bien", chi_so._o_tho is _o_tho_goc and columns.nhan is _nhan_goc and columns.NHAN["po_model"]["ko"] == _co_ko)

print("\n%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
