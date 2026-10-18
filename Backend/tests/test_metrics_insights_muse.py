# -*- coding: utf-8 -*-
"""MUSE-C4: tu_nhan_dinh chiu duoc ban nhan dinh thieu khoa / sai kieu; 4 ham chet da xoa.

Chay:  python tests/test_metrics_insights_muse.py   (tu thu muc Backend)
Chi stdlib, in DAT/LOI, exit 1 khi co LOI.
"""
import copy
import os
import random
import sys
from typing import Any, Dict, List

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)

from app.planner import chi_so  # noqa: E402
from app.planner.metrics_insights import InsightsGenerator  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if cond:
        print("DAT %s" % name)
    else:
        fails += 1
        print("LOI %s%s" % (name, ("" if got is None else " -> %r" % (got,))))


# -------------------------------- ham cu lam moc
def cu_tu_nhan_dinh(nd, locale="vi"):
    """Ban chep NGUYEN VAN than tu_nhan_dinh truoc MUSE-C4 (dung so sanh)."""
    vi = str(locale or "vi").lower().startswith("vi")
    insights: List[Dict[str, Any]] = []
    if not isinstance(nd, dict):
        return {"insights": insights, "suggestions": []}

    def f(v: Any) -> str:
        x = chi_so.so(v)
        return "?" if x is None else ("%.1f" % x)

    ten = {"plan_attainment": ("Tỷ lệ đạt kế hoạch", "Plan attainment")}
    xh = nd.get("xu_huong")
    if isinstance(xh, dict) and xh.get("chi_so") == "plan_attainment":
        en = {"tăng": "up", "giảm": "down", "đi ngang": "flat"}.get(xh["huong"], xh["huong"])
        insights.append({"type": "trend", "sentiment": "neutral", "message": (
            "Tỷ lệ đạt kế hoạch %s: %s%% → %s%%" % (xh["huong"], f(xh["dau"]), f(xh["cuoi"])) if vi else
            "Plan attainment %s: %s%% → %s%%" % (en, f(xh["dau"]), f(xh["cuoi"])))})
    for l_ in (nd.get("lech") or [])[:2]:
        insights.append({"type": "anomaly", "sentiment": "warning", "message": (
            "%s: Tỷ lệ đạt lệch bất thường (z=%s, %s%%)" % (l_["ten"], l_["z"], f(l_["gia_tri"])) if vi else
            "%s: Plan attainment deviates unusually (z=%s, %s%%)" % (l_["ten"], l_["z"], f(l_["gia_tri"])))})
    for x in nd.get("xep_hang") or []:
        if x.get("chi_so") != "plan_attainment":
            continue
        cao = ", ".join(str(n) for n, _ in x["cao_nhat"][:2])
        thap = ", ".join(str(n) for n, _ in x["thap_nhat"][:2])
        insights.append({"type": "ranking", "sentiment": "neutral",
                         "message": ("Tỷ lệ đạt cao nhất: %s" % cao) if vi else ("Highest attainment: %s" % cao)})
        insights.append({"type": "ranking", "sentiment": "neutral",
                         "message": ("Tỷ lệ đạt thấp nhất: %s" % thap) if vi else ("Lowest attainment: %s" % thap)})
    g = (nd.get("tong") or {}).get("plan_attainment")
    if isinstance(g, dict) and g.get("gop"):
        nhan = ten["plan_attainment"][0 if vi else 1]
        insights.append({"type": "summary", "sentiment": "neutral", "message": (
            "%s toàn bảng (Σthực tế ÷ Σkế hoạch): %s%%" % (nhan, f(g["gia_tri"])) if vi else
            "%s, whole table (Σactual ÷ Σplan): %s%%" % (nhan, f(g["gia_tri"])))})
    return {"insights": insights, "suggestions": []}
MOI = InsightsGenerator.tu_nhan_dinh


def goi_moi(nd, locale="vi"):
    try:
        return MOI(copy.deepcopy(nd), locale)
    except Exception as e:  # noqa: BLE001
        return e


def nd_day_du():
    return {
        "xu_huong": {"chi_so": "plan_attainment", "huong": "t\u0103ng",
                     "dau": 80.0, "cuoi": 90.0},
        "lech": [{"ten": "L1", "chi_so": "plan_attainment",
                  "gia_tri": 50.0, "z": 2.5, "chieu": "th\u1ea5p"}],
        "xep_hang": [{"chi_so": "plan_attainment", "khoa": "line",
                      "cao_nhat": [("L3", 95.0)],
                      "thap_nhat": [("L2", 60.0)]}],
        "tong": {"plan_attainment": {"gop": "dat_ke_hoach",
                                     "gia_tri": 82.5}},
    }


def loai(out):
    return [i["type"] for i in out["insights"]] if isinstance(out, dict) else None


def case_nd_rac():
    for nd in (None, [1], "x", 5):
        r = goi_moi(nd)
        check("nd rac %r -> rong" % (nd,),
              r == {"insights": [], "suggestions": []}, r)


def case_xh_thieu_khoa():
    base = nd_day_du()
    for khoa in ("huong", "dau", "cuoi"):
        nd = copy.deepcopy(base)
        del nd["xu_huong"][khoa]
        r = goi_moi(nd)
        check("thieu xu_huong.%s: bo trend" % khoa,
              isinstance(r, dict)
              and loai(r) == ["anomaly", "ranking", "ranking", "summary"], r)


def case_xh_huong_sai_kieu():
    base = nd_day_du()
    for huong in (None, 5, 2.5, ["t"], {"h": 1}):
        nd = copy.deepcopy(base)
        nd["xu_huong"]["huong"] = huong
        r = goi_moi(nd)
        check("huong sai kieu: bo trend",
              isinstance(r, dict)
              and loai(r) == ["anomaly", "ranking", "ranking", "summary"], r)


def case_xh_huong_tuple_bo():
    nd = nd_day_du()
    nd["xu_huong"]["huong"] = ("t",)
    r = goi_moi(nd)
    check("huong tuple: bo trend",
          isinstance(r, dict)
          and loai(r) == ["anomaly", "ranking", "ranking", "summary"], r)


def case_xh_tuple_hop_le_giu():
    nd = nd_day_du()
    nd["xep_hang"][0]["cao_nhat"] = (("L3", 95.0), ("L4", 94.0))
    nd["xep_hang"][0]["thap_nhat"] = (("L2", 60.0),)
    r = goi_moi(nd)
    cu = cu_tu_nhan_dinh(nd, "vi")
    check("xep_hang tuple hop le: giu y nhu cu", r == cu, (r, cu))


def case_xh_huong_la_giu():
    nd = nd_day_du()
    nd["xu_huong"]["huong"] = "sideways"
    r_vi = goi_moi(nd, "vi")
    r_en = goi_moi(nd, "en")
    check("huong la vi: giu chuoi",
          isinstance(r_vi, dict) and "sideways" in r_vi["insights"][0]["message"], r_vi)
    check("huong la en: giu chuoi",
          isinstance(r_en, dict) and "sideways" in r_en["insights"][0]["message"], r_en)


def case_lech_khong_list():
    base = nd_day_du()
    for lech in ({"ten": "L1"}, "L1", None):
        nd = copy.deepcopy(base)
        nd["lech"] = lech
        r = goi_moi(nd)
        check("lech rac: bo lech",
              isinstance(r, dict)
              and loai(r) == ["trend", "ranking", "ranking", "summary"], r)


def case_lech_hong():
    base = nd_day_du()
    for hong in ("x", None, 5, {"ten": "L1"}, {"ten": "L1", "z": 2.5},
                 {"z": 2.5, "gia_tri": 50.0}, {"ten": "L1", "gia_tri": 50.0}):
        nd = copy.deepcopy(base)
        tot = {"ten": "L9", "chi_so": "plan_attainment",
               "gia_tri": 40.0, "z": 3.0, "chieu": "t"}
        nd["lech"] = [hong, tot]
        r = goi_moi(nd)
        an = [i["message"] for i in r["insights"] if i["type"] == "anomaly"] \
            if isinstance(r, dict) else []
        check("lech[0] hong: bo no, giu lech[1]",
              len(an) == 1 and "L9" in an[0], r)


def case_lech_2_dau():
    nd = nd_day_du()
    nd["lech"] = ["hong",
                  {"ten": "L2", "chi_so": "plan_attainment",
                   "gia_tri": 40.0, "z": 3.0, "chieu": "t"},
                  {"ten": "L3", "chi_so": "plan_attainment",
                   "gia_tri": 30.0, "z": 4.0, "chieu": "t"}]
    r = goi_moi(nd)
    msgs = [i["message"] for i in r["insights"] if i["type"] == "anomaly"] \
        if isinstance(r, dict) else []
    check("lech: khong keo thu 3 len",
          len(msgs) == 1 and "L2" in msgs[0] and "L3" not in msgs[0], r)


def case_xh_list_hong():
    base = nd_day_du()
    for xh in ({"chi_so": "x"}, "L1"):
        nd = copy.deepcopy(base)
        nd["xep_hang"] = xh
        r = goi_moi(nd)
        check("xep_hang rac: bo",
              isinstance(r, dict) and loai(r) == ["trend", "anomaly", "summary"], r)


def case_xh_phan_tu_hong():
    base = nd_day_du()
    for hong in ("x", None, 5, ["cao_nhat"]):
        nd = copy.deepcopy(base)
        nd["xep_hang"] = [hong]
        r = goi_moi(nd)
        check("xep_hang hong: bo",
              isinstance(r, dict) and loai(r) == ["trend", "anomaly", "summary"], r)


def case_xephang_thieu_khoa():
    base = nd_day_du()
    for khoa in ("cao_nhat", "thap_nhat"):
        nd = copy.deepcopy(base)
        del nd["xep_hang"][0][khoa]
        r = goi_moi(nd)
        check("xep_hang thieu %s: bo ca muc" % khoa,
              isinstance(r, dict) and loai(r) == ["trend", "anomaly", "summary"], r)

def case_xh_con_hong():
    base = nd_day_du()
    for cao, thap in ((["L3"], [("L2", 60.0)]),
                      ([("L3", 95.0, 1)], [("L2", 60.0)]),
                      ("L3", [("L2", 60.0)]),
                      ([("L3", 95.0)], None),
                      ([("L3", 95.0)], "hong")):
        nd = copy.deepcopy(base)
        nd["xep_hang"][0]["cao_nhat"] = cao
        nd["xep_hang"][0]["thap_nhat"] = thap
        r = goi_moi(nd)
        check("xep_hang con hong: bo ca muc",
              isinstance(r, dict) and loai(r) == ["trend", "anomaly", "summary"], r)


def case_xh_nua_van_bo():
    nd = nd_day_du()
    nd["xep_hang"][0]["thap_nhat"] = "hong"
    r = goi_moi(nd)
    check("thap hong cao dung: van bo ca muc",
          isinstance(r, dict) and loai(r) == ["trend", "anomaly", "summary"], r)


def case_tong_hong():
    base = nd_day_du()
    for tong in ("x", None, ["plan_attainment"],
                 {"plan_attainment": "x"},
                 {"plan_attainment": {"gop": "", "gia_tri": 80.0}},
                 {"plan_attainment": {"gop": "dat_ke_hoach"}},
                 {"plan_attainment": {"gia_tri": 80.0}},
                 {"plan_attainment": {"gop": None, "gia_tri": 80.0}}):
        nd = copy.deepcopy(base)
        nd["tong"] = tong
        r = goi_moi(nd)
        check("tong hong: bo summary",
              isinstance(r, dict)
              and loai(r) == ["trend", "anomaly", "ranking", "ranking"], r)


def case_so_rac_dau_hoi():
    base = nd_day_du()
    for rac in (None, float("nan"), float("inf"), "rac"):
        nd = copy.deepcopy(base)
        nd["tong"]["plan_attainment"]["gia_tri"] = rac
        nd["lech"][0]["gia_tri"] = rac
        r = goi_moi(nd)
        check("gia_tri rac: giu muc, hien '?'",
              isinstance(r, dict) and "?" in r["insights"][1]["message"]
              and r["insights"][-1]["message"].endswith("?%"), r)


def case_ten_dac_biet():
    base = nd_day_du()
    dai = "L" + "\u00ea" * 5000
    nd = copy.deepcopy(base)
    nd["lech"][0]["ten"] = 123
    nd["xep_hang"][0]["cao_nhat"] = [(dai, 95.0)]
    r = goi_moi(nd)
    check("ten so/unicode/dai: str() nhu cu",
          isinstance(r, dict) and r["insights"][1]["message"].startswith("123:")
          and dai in r["insights"][2]["message"], r)


def case_locale():
    nd = nd_day_du()
    for loc in (None, "xx", "", "EN"):
        r = goi_moi(nd, loc)
        check("locale %r: du 5 muc" % (loc,),
              isinstance(r, dict) and len(r["insights"]) == 5, r)
    r = goi_moi(nd, "VI")
    check("locale VI: tieng Viet",
          isinstance(r, dict) and r["insights"][0]["message"].startswith("T"), r)


def case_mot_hong():
    base = nd_day_du()
    for khoa, gia in (("xu_huong", {"huong": 5}),
                      ("lech", "rac"),
                      ("xep_hang", [{"cao_nhat": "rac"}]),
                      ("tong", {"plan_attainment": {}})):
        nd = copy.deepcopy(base)
        nd[khoa] = gia
        r = goi_moi(nd)
        cu = cu_tu_nhan_dinh({k: v for k, v in base.items() if k != khoa}, "vi")
        check("hong %s: cac muc khac dung" % khoa,
              isinstance(r, dict) and r == {"insights": cu["insights"],
                                            "suggestions": []}
              and len(r["insights"]) > 0, r)


def case_chi_so_la():
    nd = nd_day_du()
    nd["xu_huong"]["chi_so"] = "oa"
    nd["xep_hang"][0]["chi_so"] = "oa"
    r = goi_moi(nd)
    check("chi_so la: bo trend/ranking",
          isinstance(r, dict) and loai(r) == ["anomaly", "summary"], r)


def case_ham_chet():
    for t in ("detect_trends", "detect_anomalies",
              "find_top_performers", "find_bottom_performers"):
        check("da xoa %s" % t, not hasattr(InsightsGenerator, t))


def case_api():
    import inspect
    import app.planner.metrics_insights as MI
    check("chu ky generate_insights",
          list(inspect.signature(InsightsGenerator.generate_insights).parameters)
          == ["rows", "entity", "locale", "nd"])
    check("chu ky tu_nhan_dinh",
          list(inspect.signature(InsightsGenerator.tu_nhan_dinh).parameters)
          == ["nd", "locale"])
    check("MetricsComputer con", hasattr(MI, "MetricsComputer"))
    check("bien toan cuc con",
          hasattr(MI, "metrics_computer") and hasattr(MI, "insights_generator"))
    r = goi_moi(nd_day_du())
    check("khoa type/sentiment/message",
          isinstance(r, dict) and set(r) == {"insights", "suggestions"}
          and all(set(i) == {"type", "sentiment", "message"} for i in r["insights"]), r)


def nd_ngau_nhien(rng):
    nd = {}
    if rng.random() < 0.8:
        nd["xu_huong"] = {"chi_so": "plan_attainment",
                          "huong": rng.choice(["t", "g", "n"]),
                          "dau": round(rng.uniform(0, 150), 2),
                          "cuoi": round(rng.uniform(0, 150), 2)}
    n = rng.randint(0, 3)
    if n:
        nd["lech"] = [{"ten": rng.choice(["L1", "L2", "LX", "42"]),
                       "chi_so": "plan_attainment",
                       "gia_tri": round(rng.uniform(0, 150), 2),
                       "z": round(rng.uniform(2.01, 5), 2),
                       "chieu": "cao"} for _ in range(n)]
    if rng.random() < 0.8:
        ts = rng.sample(["L%d" % i for i in range(1, 9)], rng.randint(2, 4))
        nd["xep_hang"] = [{"chi_so": "plan_attainment", "khoa": "line",
                           "cao_nhat": [(t, 95.0) for t in ts[:1]],
                           "thap_nhat": [(t, 60.0) for t in ts[-1:]]}]
    if rng.random() < 0.8:
        nd["tong"] = {"plan_attainment": {"gop": "dat_ke_hoach",
                                          "gia_tri": round(rng.uniform(0, 150), 2)}}
    return nd


def case_so_cu_moi():
    rng = random.Random(20261018)
    khac = 0
    n = 250
    for i in range(n):
        nd = nd_ngau_nhien(rng)
        for loc in ("vi", "en"):
            cu = cu_tu_nhan_dinh(copy.deepcopy(nd), loc)
            moi = goi_moi(nd, loc)
            if moi != cu:
                khac += 1
                if khac <= 3:
                    print("LOI ban %d %s: cu=%r moi=%r" % (i, loc, cu, moi))
    check("so cu/moi: 0 khac (%d ban x 2 locale)" % n, khac == 0, "%d khac" % khac)


def main():
    for fn in (case_nd_rac, case_xh_thieu_khoa, case_xh_huong_sai_kieu, case_xh_huong_tuple_bo,
               case_xh_tuple_hop_le_giu, case_xh_huong_la_giu, case_lech_khong_list, case_lech_hong,
               case_lech_2_dau, case_xh_list_hong, case_xh_phan_tu_hong,
               case_xephang_thieu_khoa, case_xh_con_hong, case_xh_nua_van_bo,
               case_tong_hong, case_so_rac_dau_hoi, case_ten_dac_biet,
               case_locale, case_mot_hong, case_chi_so_la,
               case_ham_chet, case_api, case_so_cu_moi):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            check("%s nem %s: %s" % (fn.__name__, type(e).__name__, e), False)
    print("%s -- %d loi / %d kiem" % ("DAT" if fails == 0 else "HONG", fails, total))
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
