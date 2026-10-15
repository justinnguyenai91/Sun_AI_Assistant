# -*- coding: utf-8 -*-
"""B65-2 luot 2 — mot bo doc so, offline bo dong dien 0, "efficiency" (H40 a), tong hop log [KiemSo].

A. Bo doc so: app._num, app._chart_num, columns._num, chi_ra_top._so cung luat chi_so.so tren moi lop dau vao
   (VN / EN / mo ho / None / NaN / inf / bool / Decimal / rong / ky tu an / kieu la); "95,5" = 95.5 (truoc: 955).
   chi_ra_top giu luat "1.234" -> None (_SO_CHAM_MO_HO dung truoc). columns giu chuoi goc khi khong doc duoc.
B. Grep gac: than _num / _chart_num / _so khong con replace(",", ""), co goi chi_so.so.
C. _answer_from_rows_offline: dong planner dien cho thang trong (toan 0 / None) khong la "thap nhat", co ghi chu;
   moi dong deu dang dien / dong that co so 0 kem chu -> giu hanh vi cu; dau vao rac khong nem loi.
D. ontology: efficiency / efficiency rate / operational efficiency -> performance_rate, entity oee; "OEE" khong doi.
E. tests/eval/kiem_so_tong_hop.py tren log gia: dong hong, trung request_id, so_cau la, so la bi cat, nhan co dau.

Chay:  python tests/test_b65_2_luot2.py   (tu Backend). 0 Groq / MES / Redis / DB.
"""
import ast
import csv
import io
import json
import math
import os
import sys
import tempfile
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "eval")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

ENV = {"BACKEND": "groq", "API_KEYS": "khoa-thu-b65-2b", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
       "PORT": "8000", "REDIS_ENABLED": "false", "DW_READ_ENABLED": "false", "DATABASE_ENABLED": "false",
       "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_TOKEN": "tok-b65-2",
       "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://127.0.0.1:1"})}
for _k, _v in ENV.items():
    os.environ.setdefault(_k, _v)

from app import app as appmod  # noqa: E402
from app import columns  # noqa: E402
from app.ai import chi_ra_top  # noqa: E402
from app.planner import chi_so  # noqa: E402
from app.planner.domain_registry import DomainRegistry  # noqa: E402

import kiem_so_tong_hop as KT  # noqa: E402

fails = 0
n_ca = 0


def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def _bang(a, b):
    if a is None or b is None:
        return a is b
    if isinstance(a, float) and isinstance(b, float):
        return a == b or (math.isnan(a) and math.isnan(b))
    return a == b and type(a) is type(b)


# ------------------------------------------------------------------ A. bo doc so
DAU_VAO = [95, 95.5, 0, -3, "95", "95,5", "95,5%", "95.5", "95.2%", " 95,5 ", "​95,5", "95 ", "1,234",
           "1.234", "1.234.567", "1.234,5", "1,234.5", "-1,234", "0,125", "1e5", "12.345,6%", "1.23.4", "1,23,4",
           "1.234,5,6", None, "", "   ", "%", "-", "abc", "N/A", "nan", "inf", True, False, float("nan"),
           float("inf"), [1], {"a": 1}, Decimal("2.5"), Decimal("NaN"), Decimal("sNaN"), 10 ** 400, "1" * 5000,
           "\ud800", "95,5​%", "1 234", "−5"]

for v in DAU_VAO:
    want = chi_so.so(v)
    for ten, fn in (("app._num", appmod._num), ("app._chart_num", appmod._chart_num)):
        try:
            got = fn(v)
        except Exception as e:  # noqa: BLE001
            got = "NEM %s" % type(e).__name__
        check("A %s(%r) == chi_so.so" % (ten, str(v)[:20]), _bang(got, want), got)
    # columns: doc duoc -> float; khong doc duoc -> giu nguyen gia tri goc (khong doan)
    try:
        got = columns._num(v)
    except Exception as e:  # noqa: BLE001
        got = "NEM %s" % type(e).__name__
    mong = (want if want is not None else v) if isinstance(v, str) else v
    check("A columns._num(%r)" % (str(v)[:20],), got is mong or _bang(got, mong), got)
    # chi_ra_top: nhu chi_so tru "1.234" / "1.234.567" (mo ho VN / EN -> None, giu luat cu)
    try:
        got = chi_ra_top._so(v)
    except Exception as e:  # noqa: BLE001
        got = "NEM %s" % type(e).__name__
    mo_ho = isinstance(v, str) and chi_ra_top._SO_CHAM_MO_HO.match(v.strip().replace(" ", ""))
    check("A chi_ra_top._so(%r)" % (str(v)[:20],), _bang(got, None if mo_ho else want), got)

# Ca bo sung: "95,5" truoc day thanh 955
for ten, fn in (("app._num", appmod._num), ("app._chart_num", appmod._chart_num), ("columns._num", columns._num),
                ("chi_ra_top._so", chi_ra_top._so)):
    check("A %s('95,5') = 95.5 (khong phai 955)" % ten, fn("95,5") == 95.5, fn("95,5"))
    check("A %s('95,5%%') = 95.5" % ten, fn("95,5%") == 95.5, fn("95,5%"))
    check("A %s('1,234') = 1234" % ten, fn("1,234") == 1234.0, fn("1,234"))
check("A chi_ra_top giu '1.234' -> None", chi_ra_top._so("1.234") is None and chi_ra_top._so("-1.234") is None)
check("A chi_ra_top int giu nguyen, bool -> None", chi_ra_top._so(5) == 5.0 and chi_ra_top._so(True) is None)
check("A columns giu so goc (khong ep float)", columns._num(7) == 7 and type(columns._num(7)) is int)
std = columns.standardize([{"Tỷ lệ đạt": "95,5%", "line": "L1"}, {"Tỷ lệ đạt": "N/A", "line": "L2"}])
check("A standardize 'Tỷ lệ đạt' '95,5%%' -> 95.5, 'N/A' giu", std[0].get("plan_attainment_percent") == 95.5
      and std[1].get("plan_attainment_percent") == "N/A", std)
# Bieu do: cot "95,5%" van la cot % doc duoc
spec = appmod._build_chart_spec([{"lineCode": "L1", "Tỷ lệ đạt": "95,5%"}, {"lineCode": "L2", "Tỷ lệ đạt": "100%"}],
                                "vẽ biểu đồ tỷ lệ đạt")
check("A chart: cot '95,5%%' duoc ve nhu cot %%", isinstance(spec, dict) and "Tỷ lệ đạt" in json.dumps(
    spec, ensure_ascii=False) and spec.get("value_type") in (None, "percent"), spec)

# ------------------------------------------------------------------ B. grep gac
GOC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app"))
for rel, ten_ham in (("app.py", "_num"), ("app.py", "_chart_num"), ("columns.py", "_num"),
                     (os.path.join("ai", "chi_ra_top.py"), "_so")):
    src = open(os.path.join(GOC, rel), encoding="utf-8").read()
    fn = next((n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == ten_ham), None)
    than = ast.get_source_segment(src, fn) if fn else ""
    check("B %s:%s ton tai" % (rel, ten_ham), bool(than))
    check("B %s:%s khong con replace(\",\", \"\")" % (rel, ten_ham),
          'replace(",", "")' not in than and "replace(',', '')" not in than)
    check("B %s:%s goi chi_so.so" % (rel, ten_ham), "_so_chung(" in than or "_chi_so.so(" in than)
    check("B %s:%s khong float() tu doc" % (rel, ten_ham), "float(" not in than)

# ------------------------------------------------------------------ C. offline bo dong dien 0
f_off = appmod._answer_from_rows_offline
THANG = [{"month": "2026-07", "totalPlanQty": 100, "totalActualQty": 90},
         {"month": "2026-08", "totalPlanQty": 0, "totalActualQty": 0},
         {"month": "2026-09", "totalPlanQty": 200, "totalActualQty": 150}]
out = f_off("tháng nào thấp nhất", THANG) or ""
check("C thap nhat khong chon thang dien 0", out.startswith("**2026-07**") and "2026-08: " not in out, out)
check("C co ghi chu thang khong xep hang", "Không xếp hạng 1 dòng" in out and "2026-08" in out, out)
check("C dem tren dong that (2 dong)", "trong 2 dòng" in out, out)
out = f_off("lowest month", THANG, "en") or ""
check("C en: ghi chu tieng Anh", "not ranked" in out and "2026-08" in out and out.startswith("**2026-07**"), out)
out = f_off("tháng nào cao nhất", THANG) or ""
check("C cao nhat: van ra 2026-09 + ghi chu", out.startswith("**2026-09**") and "2026-08" in out, out)
# Dong dien kem cot ty le None (planner._zero_month_row) + cot % dang chuoi
TL = [{"month": "2026-07", "Tỷ lệ đạt": "95,5%", "qty": 10}, {"month": "2026-08", "Tỷ lệ đạt": None, "qty": 0},
      {"month": "2026-09", "Tỷ lệ đạt": "100%", "qty": 20}]
out = f_off("tháng nào thấp nhất", TL) or ""
check("C '95,5%%' doc 95.50 (khong 955), thang 7 thap nhat", out.startswith("**2026-07**") and "95.50" in out, out)
# Moi dong deu dang dien -> khong chac -> giu hanh vi cu
ZERO = [dict(THANG[1]), dict(THANG[1], month="2026-10")]
out = f_off("tháng nào thấp nhất", ZERO) or ""
check("C moi dong toan 0 -> giu cu (chon 0, khong ghi chu)", out.startswith("**2026-08**") and "Không xếp hạng"
      not in out, out)
# Dong that co so 0 kem chu (line) / so am / NaN / bool -> khong phai dong dien
for ten, r in (("chu", {"month": "2026-08", "totalPlanQty": 0, "totalActualQty": 0, "lineCode": "L9"}),
               ("am", {"month": "2026-08", "totalPlanQty": 0, "totalActualQty": -1, "lineCode": None}),
               ("nan", {"month": "2026-08", "totalPlanQty": float("nan"), "totalActualQty": 0, "lineCode": None}),
               ("bool", {"month": "2026-08", "totalPlanQty": 0, "totalActualQty": False, "lineCode": None}),
               ("khong_thang", {"month": None, "totalPlanQty": 0, "totalActualQty": 0, "lineCode": None})):
    check("C dong '%s' khong phai dong dien" % ten, not appmod._dong_dien_thang(r))
check("C dong dien chuan", appmod._dong_dien_thang(THANG[1]))
check("C dong toan None (khong so 0) khong tinh dien", not appmod._dong_dien_thang(
    {"month": "2026-08", "a": None, "b": None}))
# Dau vao rac khong nem
RAC = [None, [], [None], ["x"], [{}], [{"month": "2026-08"}], THANG + [None, "rac", 5],
       [{"month": "​", "qty": "95,5"}, {"month": "2026-08", "qty": 0}],
       [{"month": "2026-07", "qty": float("nan")}, {"month": "2026-08", "qty": 0}],
       [{"month": "2026-07", "qty": "1" * 3000}, {"month": "2026-08", "qty": 0}]]
for i, rows in enumerate(RAC):
    for q in ("thấp nhất", "cao nhất", "", None, "\ud800 min"):
        try:
            r = f_off(q, rows)
            ok = r is None or isinstance(r, str)
        except Exception as e:  # noqa: BLE001
            ok, r = False, type(e).__name__
        check("C rac #%d q=%r khong nem" % (i, q), ok, r)

# ------------------------------------------------------------------ D. ontology efficiency (H40 a)
reg = DomainRegistry()
for q in ("efficiency of line FC01 in September", "operational efficiency tháng 9", "efficiency rate by line",
          "Efficiency line BA00 hôm nay"):
    check("D %r -> entity oee" % q, reg.canonical_entity(q) == "oee" and reg.priority_entity(q) == "oee",
          (reg.canonical_entity(q), reg.priority_entity(q)))
    check("D %r -> metric performance_rate" % q, (reg.parse_metrics(q) or [None])[0] == "performance_rate",
          reg.parse_metrics(q))
for q, ent, met in (("OEE line FC01 tháng 9", "oee", ["oee"]), ("overall equipment effectiveness", "oee", ["oee"]),
                    ("sản lượng tháng 9", "production", []), ("production output this month", "production", []),
                    ("hiệu suất tháng 8", "oee", ["performance_rate"])):
    check("D khong doi: %r" % q, reg.canonical_entity(q) == ent and reg.parse_metrics(q) == met,
          (reg.canonical_entity(q), reg.parse_metrics(q)))
for q in ("inefficiency", "efficient line"):
    check("D bien tu: %r khong khop efficiency" % q, "performance_rate" not in reg.parse_metrics(q)
          and reg.priority_entity(q) is None, (reg.parse_metrics(q), reg.priority_entity(q)))
ONT = (reg._doc.get("metrics") or {})
syn = [str(s).lower() for s in (ONT.get("performance_rate") or {}).get("synonyms") or []]
check("D performance_rate co 3 tu efficiency", {"efficiency", "efficiency rate", "operational efficiency"} <= set(syn),
      syn)
check("D efficiency_rate van da xoa", "efficiency_rate" not in ONT)
pri = [str(s).lower() for s in ((reg._doc.get("entities") or {}).get("oee") or {}).get("priority_synonyms") or []]
check("D oee priority co 'efficiency'", "efficiency" in pri, pri)
# Khong metric nao khac giu "efficiency" (tranh hai chi so cung khop)
khac = [k for k, v in ONT.items() if k != "performance_rate" and isinstance(v, dict)
        and any("efficiency" == str(s).lower() for s in v.get("synonyms") or [])]
check("D 'efficiency' chi o performance_rate", not khac, khac)

# ------------------------------------------------------------------ E. kiem_so_tong_hop
def _dong(rec, tien_to="2026-10-15T01:02:03Z INFO app.ai.kiem_so: "):
    return tien_to + "[KiemSo] " + json.dumps(rec, ensure_ascii=False)


SO_LA_10 = [{"gia_tri": str(100 + i), "doan": "x %d" % i} for i in range(10)]
LOG = [
    "dong khong lien quan",
    _dong({"request_id": "a", "nguon": "b65", "cau_hoi": "sản lượng\thôm nay\n", "so_cau": 3, "so_la_tong": 0,
           "so_la": []}),
    _dong({"request_id": "b", "nguon": "rewriter", "cau_hoi": "line nào", "so_cau": 2, "so_la_tong": 2,
           "so_la": [{"gia_tri": "65%", "doan": "trung bình, \"đạt\"\n65%"}, {"gia_tri": "20", "doan": "chênh 20 sp"}]}),
    _dong({"request_id": "c", "cau_hoi": "L1", "so_cau": 1, "so_la_tong": 1, "so_la": [{"gia_tri": "130"}]}) + " rac",
    _dong({"request_id": "d", "so_cau": 0, "so_la_tong": 0, "so_la": []}),
    _dong({"request_id": "a", "so_cau": 9, "so_la_tong": 9, "so_la": [{"gia_tri": "9"}]}),  # trung -> bo
    _dong({"request_id": None, "cau_hoi": "dài", "so_cau": 12, "so_la_tong": 11, "so_la": SO_LA_10}),
    "x [KiemSo] {hong json",
    "x [KiemSo] [1, 2]",
    _dong({"request_id": "e", "so_cau": "3", "so_la_tong": True, "so_la": "rac"}),
    _dong({"request_id": "f", "so_cau": float("nan"), "so_la": [None, 5]}).replace("NaN", "NaN"),
    None, 12,
]
recs, hong = KT.doc_log(LOG)
check("E doc_log: 7 ban ghi (bo trung a), 2 dong hong", len(recs) == 7 and hong == 2,
      (len(recs), hong, [r.get("request_id") for r in recs]))
t = KT.ty_le(recs)
check("E ty le so la = 3/4", t["co_so"] == 4 and t["co_so_la"] == 3 and abs(t["ty_le_so_la"] - 0.75) < 1e-9, t)
check("E chua nhan -> ty le bao nham None", t["ty_le_bao_nham"] is None, t)
b = KT.bang(recs)
check("E bang: 13 dong so la (2 + 1 + 10), cot nhan trong", len(b) == 13 and all(r["nhan"] == "" for r in b), len(b))
check("E bang: cau hoi khong tab / xuong dong", all("\t" not in r["cau_hoi"] and "\n" not in r["cau_hoi"]
                                                    for r in b))
check("E bang: request_id None -> #stt", any(r["request_id"].startswith("#") for r in b), [r["request_id"] for r in b])
check("E rong: 0 cau -> ty le None", KT.ty_le([])["ty_le_so_la"] is None)
with tempfile.TemporaryDirectory() as d:
    p_log = os.path.join(d, "x.log")
    with open(p_log, "w", encoding="utf-8") as f:
        f.write("\n".join(x for x in LOG if isinstance(x, str)))
    p_csv = os.path.join(d, "bang.csv")
    o = io.StringIO()
    rc = KT.main([p_log, "--csv", p_csv], out=o)
    check("E main --csv ma 0 + ghi file", rc == 0 and os.path.exists(p_csv) and "75.0%" in o.getvalue(), o.getvalue())
    with open(p_csv, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        if r["request_id"] == "b":
            r["nhan"] = "Nhầm" if r["gia_tri"] == "65%" else " nham "
        elif r["request_id"] == "c":
            r["nhan"] = "ĐÚNG"
        elif r["request_id"].startswith("#"):
            r["nhan"] = "nhầm"
    rows[0]["nhan"] = rows[0]["nhan"] or "?"
    with open(p_csv, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(KT.COT))
        w.writeheader()
        w.writerows(rows)
    o = io.StringIO()
    rc = KT.main([p_log, "--nhan", p_csv], out=o)
    s = o.getvalue()
    # b: moi so nham -> bao nham; c: dung; cau None: 10/11 so co nhan (1 so bi cat khoi log) -> chua du
    check("E ty le bao nham = 1/4 = 25.0%, 1 cau chua du", rc == 0 and "= 1 / 4 = 25.0%" in s
          and "chua du nhan: 1" in s, s)
    o = io.StringIO()
    check("E thieu file log -> ma 2, khong nem", KT.main([os.path.join(d, "khong_co.log")], out=o) == 2)
    o = io.StringIO()
    check("E thieu file nhan -> ma 2", KT.main([p_log, "--nhan", os.path.join(d, "k.csv")], out=o) == 2)
    o = io.StringIO()
    rc = KT.main([p_log], out=o)
    check("E khong --csv -> in bang TSV co tieu de", rc == 0 and o.getvalue().startswith("\t".join(KT.COT)),
          o.getvalue()[:80])
nhan, la = KT.doc_nhan([{"request_id": "b", "gia_tri": "65%", "nhan": "nhầm"}, {"nhan": "??"}, None, "x",
                        {"request_id": "c", "gia_tri": "130", "nhan": None}])
check("E doc_nhan: 1 nhan, 1 nhan la", nhan == {("b", "65%"): ["nham"]} and la == 1, (nhan, la))

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, n_ca))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
