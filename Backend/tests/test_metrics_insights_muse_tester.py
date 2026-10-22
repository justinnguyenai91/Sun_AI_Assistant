# -*- coding: utf-8 -*-
"""Tester MUSE-C4: so cu/moi tu_nhan_dinh (cu = git show 8a61f62 vao mkdtemp) + ca pha."""
import importlib.util
import os
import random
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from app.planner import metrics_insights as NEW  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI  " + name)


repo = os.path.abspath(os.path.join(HERE, "..", ".."))
tmp = tempfile.mkdtemp()
try:
    src = subprocess.run(["git", "-C", repo, "show", "8a61f62:Backend/app/planner/metrics_insights.py"],
                         capture_output=True, text=True, check=True).stdout
    f = os.path.join(tmp, "mi_old.py")
    with open(f, "w", encoding="utf-8") as fh:
        fh.write(src)
    sp = importlib.util.spec_from_file_location("app.planner.mi_old", f)
    OLD = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(OLD)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

TN_OLD = OLD.InsightsGenerator.tu_nhan_dinh
TN = NEW.InsightsGenerator.tu_nhan_dinh
rnd = random.Random(1018)
NUM = [0, 1.5, 99.99, -3, 100, "95,5", "1.234", None, "x", float("nan"), float("inf"), 12345678901234567890]
NAMES = ["L1", "Line ΔΣ", 7, "A" * 400, "đ%s%%", ""]


def num():
    return rnd.choice(NUM)


def hop_le():
    nd = {}
    if rnd.random() < .7:
        nd["xu_huong"] = {"chi_so": "plan_attainment", "huong": rnd.choice(["tăng", "giảm", "đi ngang", "lạ"]),
                          "dau": num(), "cuoi": num()}
    if rnd.random() < .7:
        nd["lech"] = [{"ten": rnd.choice(NAMES), "z": rnd.choice([2.5, -3, "2"]), "gia_tri": num()}
                      for _ in range(rnd.randint(0, 4))]
    if rnd.random() < .7:
        nd["xep_hang"] = [{"chi_so": rnd.choice(["plan_attainment", "defect"]),
                           "cao_nhat": [[rnd.choice(NAMES), num()] for _ in range(rnd.randint(0, 3))],
                           "thap_nhat": [(rnd.choice(NAMES), num()) for _ in range(rnd.randint(0, 3))]}
                          for _ in range(rnd.randint(0, 2))]
    if rnd.random() < .7:
        nd["tong"] = {"plan_attainment": {"gop": rnd.choice([True, False, 1, 0, None]), "gia_tri": num()}}
    return nd


kh = 0
for i in range(700):
    nd = hop_le()
    # BAI56 vong 2 ("ban dich ko day du"): ko khong con = en cua ban cu -> khong so voi ban cu; ko duoc kiem rieng o test_bai56
    for loc in ("vi", "en", None, "VI-vn"):
        try:
            a = TN_OLD(nd, loc)
        except Exception:  # noqa: BLE001
            continue  # cu van thi khong so duoc
        b = TN(nd, loc)
        if str(a) != str(b):
            kh += 1
            check("rand %d loc=%r khac: %r\n  cu=%r\n  moi=%r" % (i, loc, nd, a, b), False)
check("so sanh 700 x 4 locale 0 khac", kh == 0)

# rac: khong van, khong crash
GARB = [None, 0, 1, "s", [], {}, [None], [[]], [1, 2], {"a": 1}, ("x",), True, float("nan"), [[1]], [["a", "b", "c"]],
        [{"ten": "a"}], {"huong": []}, [{}]]
for i in range(1500):
    nd = {}
    for k in ("xu_huong", "lech", "xep_hang", "tong"):
        if rnd.random() < .8:
            nd[k] = rnd.choice(GARB + [hop_le().get(k)])
    if isinstance(nd.get("xu_huong"), dict) is False and rnd.random() < .3:
        nd["xu_huong"] = {"chi_so": "plan_attainment", "huong": rnd.choice(GARB), "dau": rnd.choice(GARB), "cuoi": rnd.choice(GARB)}
    if rnd.random() < .3:
        nd["xep_hang"] = [{"chi_so": "plan_attainment", "cao_nhat": rnd.choice(GARB), "thap_nhat": rnd.choice(GARB)}
                          for _ in range(2)]
    if rnd.random() < .3:
        nd["tong"] = {"plan_attainment": rnd.choice(GARB + [{"gop": 1}, {"gop": 1, "gia_tri": "x"}])}
    try:
        r = TN(nd, "vi")
        ok = isinstance(r, dict) and set(r) == {"insights", "suggestions"} and all(
            set(x) == {"type", "sentiment", "message"} and isinstance(x["message"], str) for x in r["insights"])
        check("rac %d: dang tra %r" % (i, nd), ok)
    except Exception as e:  # noqa: BLE001
        check("rac %d van %s %r" % (i, type(e).__name__, nd), False)

for x in (None, [], "s", 5, True, [{"xu_huong": 1}]):
    check("nd %r khong dict" % (x,), TN(x, "vi") == {"insights": [], "suggestions": []})

OK_XH = {"chi_so": "plan_attainment", "huong": "tăng", "dau": 50, "cuoi": 60}
OK_LECH = [{"ten": "A", "z": 2.5, "gia_tri": 40}, {"ten": "B", "z": -3, "gia_tri": 41}, {"ten": "C", "z": 9, "gia_tri": 1}]
OK_XEP = [{"chi_so": "plan_attainment", "cao_nhat": [["A", 99], ["B", 98]], "thap_nhat": [["C", 1], ["D", 2]]}]
OK_TONG = {"plan_attainment": {"gop": True, "gia_tri": 77}}
base = {"xu_huong": OK_XH, "lech": OK_LECH, "xep_hang": OK_XEP, "tong": OK_TONG}
full = TN(base, "vi")["insights"]
check("day du: 1 + 2 + 2 + 1 = 6 muc, duoc %d" % len(full), len(full) == 6)
# mot muc hong, cac muc khac y nguyen
for k, bad in (("xu_huong", {"chi_so": "plan_attainment", "huong": ["x"], "dau": 1, "cuoi": 2}),
               ("xu_huong", {"chi_so": "plan_attainment", "dau": 1, "cuoi": 2}),
               ("lech", "xx"), ("lech", {"ten": 1}), ("xep_hang", "xx"),
               ("xep_hang", [{"chi_so": "plan_attainment", "cao_nhat": 3, "thap_nhat": []}]),
               ("tong", 5), ("tong", {"plan_attainment": 3})):
    nd = dict(base)
    nd[k] = bad
    r = TN(nd, "vi")["insights"]
    cac_khac = TN({kk: vv for kk, vv in base.items() if kk != k}, "vi")["insights"]
    check("hong %s=%r: cac muc khac van ra y nguyen" % (k, bad), r == cac_khac)
# lech: phan tu hong trong 2 dau KHONG keo phan tu 3 len
nd = {"lech": [OK_LECH[0], "xx", OK_LECH[2]]}
r = TN(nd, "vi")["insights"]
check("lech 2 dau, phan tu 2 hong: chi 1 muc (A), khong keo C: %r" % r, len(r) == 1 and r[0]["message"].startswith("A:"))
nd = {"lech": [OK_LECH[0], OK_LECH[1], "xx", None]}
check("lech phan tu 3+ hong khong anh huong", len(TN(nd, "vi")["insights"]) == 2)
# xep hang: nua cao/thap hong -> bo ca
r = TN({"xep_hang": [{"chi_so": "plan_attainment", "cao_nhat": [["A", 1]], "thap_nhat": [["C"]]}]}, "vi")["insights"]
check("xep_hang thap hong -> bo ca hai dong: %r" % r, r == [])
r = TN({"xep_hang": [{"chi_so": "plan_attainment", "cao_nhat": [["A", 1]], "thap_nhat": "ab"}]}, "vi")["insights"]
check("xep_hang thap la chuoi -> bo ca", r == [])
# xep hang: cap hong o vi tri thu 3 (khong duoc xet) -> van ra (hanh vi cu)
r = TN({"xep_hang": [{"chi_so": "plan_attainment", "cao_nhat": [["A", 1], ["B", 2], "zz"], "thap_nhat": [["C", 1]]}]}, "vi")["insights"]
check("xep_hang cap thu 3 hong khong anh huong (cu): %r" % r, len(r) == 2)
# xep hang pha tung phan tu: phan tu hong thu nhat, phan tu 2 hop le
r = TN({"xep_hang": ["xx", OK_XEP[0]]}, "vi")["insights"]
check("xep_hang phan tu 1 hong, 2 hop le -> van ra", len(r) == 2)
# huong la / en
r = TN({"xu_huong": dict(OK_XH, huong="khác")}, "en")["insights"]
check("huong la giu nguyen EN: %r" % r, r and "khác" in r[0]["message"])
r = TN({"xu_huong": dict(OK_XH, huong="tăng")}, "en")["insights"]
check("EN tang -> up", r and "up" in r[0]["message"])
# gia tri xau -> '?'
r = TN({"xu_huong": dict(OK_XH, dau=None, cuoi="x")}, "vi")["insights"]
check("None/chu -> '?': %r" % r, r and "? " not in r[0]["message"] and r[0]["message"].count("?") == 2)
r = TN({"tong": {"plan_attainment": {"gop": True, "gia_tri": float("nan")}}}, "vi")["insights"]
check("tong nan -> '?'", r and "?" in r[0]["message"])
r = TN({"tong": {"plan_attainment": {"gop": True}}}, "vi")["insights"]
check("tong thieu gia_tri -> bo", r == [])
r = TN({"tong": {"plan_attainment": {"gia_tri": 1}}}, "vi")["insights"]
check("tong khong gop -> bo (cu)", r == [])
# 'chi_so' la khong hash duoc
r = TN({"xu_huong": {"chi_so": ["a"], "huong": "x"}, "xep_hang": [{"chi_so": {"a": 1}}]}, "vi")
check("chi_so la list/dict khong van", r["insights"] == [])
# ten la so / unicode / dai -> str nguyen
r = TN({"lech": [{"ten": 7, "z": 1, "gia_tri": 5}, {"ten": "Đ" * 3000, "z": 1, "gia_tri": 5}]}, "vi")["insights"]
check("ten so/dai: nguyen", r[0]["message"].startswith("7:") and len(r[1]["message"]) > 3000)
# lech phan tu la dict nhung 'ten' khong in-able
r = TN({"lech": [{"ten": object, "z": 1, "gia_tri": 5}]}, "vi")
check("ten object khong van", isinstance(r, dict))
# generate_insights khong doi
import inspect  # noqa: E402
check("chu ky generate_insights", str(inspect.signature(NEW.InsightsGenerator.generate_insights)) ==
      str(inspect.signature(OLD.InsightsGenerator.generate_insights)))
check("chu ky tu_nhan_dinh", str(inspect.signature(TN)) == str(inspect.signature(TN_OLD)))
for loc in ("vi", "en", None):
    rows = [{"lineCode": "L1", "plan_attainment_percent": 90, "totalActualQty": 90, "totalPlanQty": 100},
            {"lineCode": "L2", "plan_attainment_percent": 40, "totalActualQty": 40, "totalPlanQty": 100}]
    check("generate_insights cu==moi (%r)" % loc, str(NEW.insights_generator.generate_insights(rows, locale=loc)) ==
          str(OLD.insights_generator.generate_insights(rows, locale=loc)))
check("generate_insights rong", isinstance(NEW.insights_generator.generate_insights([], locale="vi"), (dict, list)))
for t in ("detect_trends", "detect_anomalies", "find_top_performers", "find_bottom_performers"):
    check("%s da xoa" % t, not hasattr(NEW.InsightsGenerator, t))
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
