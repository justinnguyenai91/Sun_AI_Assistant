# -*- coding: utf-8 -*-
"""B09d2c — tester vong 1: ca pha cho group_by chuoi mot chieu cua /productionOrder/search.

- Hoi quy co "nhan chung": nap planner.py cua commit truoc B09d2c (7652d91) vao thu muc tam (tempfile.mkdtemp),
  chay cung du lieu qua ban cu va ban moi: moi template KHONG phai /productionOrder/search, va moi template lenh SX
  group_by "line" / list, phai ra JSON giong het. Template lenh SX chuoi khac "line" phai KHAC ban cu (dot bien:
  bo cho sua thi bo nay do).
- Ranh gioi nam 31/12 - 01/01 (thang, tuan ISO, ngay), dien thang thieu vat nam, mui gio trong planDate.
- Chuoi la: tieng Han / Anh hoa / so nhieu / dau phay thua -> chuoi == list cung gia tri.
- pareto "line": sap xep + limit 10 giu nguyen khi chuoi thanh list.
- So am / so dang chuoi "1,000" khong lam vo, chuoi == list.

Khong goi Groq / MES / sun_dw. Chay:  python tests/test_planner_gb_chuoi_b09d2c_tester.py  (tu thu muc Backend)
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import test_planner_gb_chuoi_b09d2c as C  # noqa: E402  (bo gia + du lieu cua coder; main() khong chay)
from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
from app.planner.query_builder import QueryBuilder  # noqa: E402

H = C.H
PO = C.PO
OLD_COMMIT = "7652d91"

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def _khong_tact(x):
    """B09d4b (doi co chu dich): avgTactTime doi dinh nghia (tong / so lenh CO tact; lenh khong tact khong tinh 0) nen
    ban cu khac o dung cot nay. Che RIENG avgTactTime khi so nhan chung, moi cot khac van phai giong het; tact moi do
    test_b09d4b.py kiem."""
    if isinstance(x, dict):
        return {k: ("<tact B09d4b>" if k == "avgTactTime" else _khong_tact(v)) for k, v in x.items()}
    if isinstance(x, list):
        return [_khong_tact(v) for v in x]
    return x


def _tact_khong_0(x):
    """B09d4b: avgTactTime moi khong bao gio la 0 (None khi khong lenh nao co tact)."""
    if isinstance(x, dict):
        return all((v is None or v > 0) if k == "avgTactTime" else _tact_khong_0(v) for k, v in x.items())
    if isinstance(x, list):
        return all(_tact_khong_0(v) for v in x)
    return True


def run_with(cls, p, rows):
    pl = cls(None, None, maa.ApiDataAdapter())
    return pl._fill_missing_periods(pl._response_phase([dict(r) if isinstance(r, dict) else r for r in rows], p),
                                    p)["data"]


def new(p, rows):
    return run_with(Planner, p, rows)


def _moi_ve_cu(x):
    """chu SP 24/10: thieu -> None / chi_so.so (MUSE-C34). Ban moi dong tong thieu la None (ban cu 0.0) va them khoa
    thieu_du_lieu o cap ket qua; dua ban moi ve dang cu DE SO SANH phan con lai van giong het (du lieu day du: khong doi)."""
    if isinstance(x, dict):
        return {k: (0.0 if (k in ("totalPlanQty", "totalActualQty", "totalDefectQty") and v is None) else _moi_ve_cu(v))
                for k, v in x.items() if k != "thieu_du_lieu"}
    if isinstance(x, list):
        return [_moi_ve_cu(v) for v in x]
    return x


def resp_only(cls, p, rows):
    """B09d2d: chi _response_phase (noi chuan hoa group_by). _fill_missing_periods da sua co chu dich o B09d2d
    (dong dien khong chep line, ty le None, sap duoc month None) nen so ca pipeline voi 7652d91 se luon khac."""
    pl = cls(None, None, maa.ApiDataAdapter())
    return pl._response_phase([dict(r) if isinstance(r, dict) else r for r in rows], p)["data"]


def plan(tid, gb, **kw):
    return C.plan(tid, gb, **kw)


def load_old_planner():
    """Planner cua commit truoc B09d2c, nap tu file trong thu muc tam (None neu khong co git / commit)."""
    tmp = tempfile.mkdtemp(prefix="b09d2c_old_")
    try:
        src = subprocess.run(["git", "show", OLD_COMMIT + ":Backend/app/planner/planner.py"], cwd=BACKEND,
                             capture_output=True, timeout=60)
        if src.returncode != 0 or not src.stdout:
            return None
        path = os.path.join(tmp, "planner_old_b09d2c.py")
        with open(path, "wb") as fh:
            fh.write(src.stdout)
        spec = importlib.util.spec_from_file_location("app.planner.planner_old_b09d2c", path)
        mod = importlib.util.module_from_spec(spec)
        mod.__package__ = "app.planner"
        spec.loader.exec_module(mod)
        return mod.Planner
    except Exception as e:  # noqa: BLE001
        print("  [bo qua] khong nap duoc planner cu: %r" % (e,))
        return None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- (A) hoi quy co nhan chung (ban cu vs moi)
def case_oracle():
    Old = load_old_planner()
    if Old is None:
        print("  [bo qua] (A) khong co planner cu %s" % OLD_COMMIT)
        return
    qb = QueryBuilder()
    tpls = [t for t in (qb.templates if isinstance(getattr(qb, "templates", None), list) else []) if isinstance(t, dict)]
    if not tpls:
        import yaml
        with open(os.path.join(BACKEND, "app", "config", "templates.yaml"), encoding="utf-8") as fh:
            doc = yaml.safe_load(fh)
        tpls = doc.get("templates") if isinstance(doc, dict) else doc
    n_same = n_diff = 0
    for t in tpls:
        tid, ep, gb = t.get("id"), t.get("endpoint"), t.get("group_by")
        if not tid or not ep or gb is None or t.get("type") == "computed":
            continue
        try:
            p = plan(tid, gb)
        except Exception:  # noqa: BLE001
            continue
        if p.get("endpoint") != ep:
            continue
        rows = C.DEF if "defect" in ep else C.API
        try:
            a, b = run_with(Old, p, rows), new(p, rows)
        except Exception as e:  # noqa: BLE001
            check("(A) %s: khong vo %r" % (tid, e), False)
            continue
        doi = ep == PO and isinstance(p.get("group_by"), str) and p["group_by"].strip() not in ("", "line") \
            and "," not in p["group_by"]
        if doi:
            n_diff += 1
            check("(A) %s %r: ban moi KHAC ban cu (dot bien: bo sua thi do)" % (tid, gb), a != b)
            check("(A) %s: ban cu ra dong tho, ban moi ra dong gop" % tid,
                  any("poId" in r for r in a) and not any("poId" in r for r in b))
        else:
            n_same += 1
            b = resp_only(Planner, p, rows)
            # chu SP 24/10: thieu -> None / chi_so.so (b chuan ve dang cu o tong thieu)
            check("(A) %s %s %r: giong het ban cu (response_phase, tru avgTactTime B09d4b)" % (tid, ep, gb),
                  repr(_khong_tact(resp_only(Old, p, rows))) == repr(_khong_tact(_moi_ve_cu(b))) and _tact_khong_0(b))
    check("(A) da so >= 20 template giong het (%d) va dung 5 template doi (%d)" % (n_same, n_diff),
          n_same >= 20 and n_diff == 5)
    # process-defect voi moi chieu chuoi: giong het ban cu (khong chi month)
    for gb in ("month", "week", "date", "model", "processType", "line", "symptom", "Month", "월"):
        p = {"endpoint": C.DEF_EP, "group_by": gb, "from": "2026-08-01", "to": "2026-08-31"}
        b = resp_only(Planner, p, C.DEF)
        # chu SP 24/10: thieu -> None / chi_so.so (process-defect khong co planQty/actualQty: tong None, khong 0.0)
        check("(A) process-defect %r giong het ban cu (tru avgTactTime B09d4b)" % gb,
              repr(_khong_tact(resp_only(Old, p, C.DEF))) == repr(_khong_tact(_moi_ve_cu(b))) and _tact_khong_0(b))
    # Plan ep template_id nhung thieu endpoint: giong het ban cu
    for gb in ("month", "week", "date"):
        p = {"group_by": gb, "from": "2026-08-01", "to": "2026-08-31"}
        b = resp_only(Planner, p, C.API)
        check("(A) khong endpoint %r giong het ban cu (tru avgTactTime B09d4b)" % gb,
              repr(_khong_tact(resp_only(Old, p, C.API))) == repr(_khong_tact(b)) and _tact_khong_0(b))


# ---------------------------------------------------------------- (B) ranh gioi nam
def case_year():
    rows = [C.po(1, "L1", "M1", "2025-12-31", 10, 9, 1), C.po(2, "L1", "M2", "2026-01-01", 20, 10, 1)]
    m = {r.get("month"): r for r in new(plan("prod.achievement.month", "month", frm="2025-11-01", to="2026-02-28"),
                                        rows)}
    check("(B) month vat nam: 2025-11..2026-02 du 4 thang dung thu tu %r" % sorted(m),
          sorted(m) == ["2025-11", "2025-12", "2026-01", "2026-02"])
    check("(B) 2025-12 = 10/9, 2026-01 = 20/10",
          m["2025-12"].get("totalPlanQty") == 10.0 and m["2026-01"].get("totalActualQty") == 10.0)
    check("(B) thang thieu 2025-11 = 0", m["2025-11"].get("totalPlanQty") == 0 and m["2025-11"].get("totalActualQty") == 0)
    w = new(plan("prod.summary.week", "week", frm="2025-12-01", to="2026-01-31"), rows)
    check("(B) tuan ISO: 31/12/2025 va 01/01/2026 cung 2026-W01, 1 dong 30/19 %r" % w,
          len(w) == 1 and w[0].get("week") == "2026-W01" and w[0].get("totalPlanQty") == 30.0)
    d = new(plan("prod.trend.daily", "date", frm="2025-12-01", to="2026-01-31"), rows)
    check("(B) ngay: 2 dong 2025-12-31 / 2026-01-01 %r" % [r.get("date") for r in d],
          sorted(r.get("date") for r in d) == ["2025-12-31", "2026-01-01"])
    # Kho thieu han thang 12 (giong sun_core FAC01 thang 12/2025 khong co dong): dien 0, khong chep so thang khac
    kho = [C.krow("2025-10-15", "L1", "M1", 3.0, 300, 270), C.krow("2025-11-03", "L1", "M1", 2.0, 200, 150),
           C.krow("2026-01-05", "L2", "M1", 1.0, 100, 99)]
    m = {r.get("month"): r for r in new(plan("prod.achievement.month", "month", frm="2025-10-01", to="2026-01-31"),
                                        kho)}
    check("(B) kho 10..01: du 4 thang %r" % sorted(m), sorted(m) == ["2025-10", "2025-11", "2025-12", "2026-01"])
    check("(B) kho 12 thieu = 0, khong chep 300/200",
          m.get("2025-12", {}).get("totalPlanQty") == 0 and m.get("2025-12", {}).get("totalActualQty") == 0)
    check("(B) kho 11: %% dat = 150/200 = 75 %r" % m["2025-11"].get("plan_attainment_percent"),
          m["2025-11"].get("plan_attainment_percent") == 75.0)
    # B09d2d (truoc la [do]): dong dien thang 12 mang % dat / hieu suat / tact = None, khong phai 0
    z = m.get("2025-12", {})
    check("(B) dong dien 12: ty le None %r" % ((z.get("plan_attainment_percent"), z.get("yield_percent"),
                                                z.get("avgTactTime")),),
          all(z.get(k, 0) is None for k in ("plan_attainment_percent", "yield_percent", "avgTactTime")))
    # B09d2d (truoc la [do]): dong planDate hong (month None) khong con lam vo buoc sap -> thang tang dan, None cuoi
    bad = C.API + [dict(C.API[0], planDate=""), dict(C.API[1], planDate="Invalid Date")]
    out = new(plan("prod.achievement.month", "month", frm="2026-06-01", to="2026-09-30"), bad)
    check("(B) planDate hong + dien thang: thu tu %r" % [r.get("month") for r in out],
          [r.get("month") for r in out] == ["2026-06", "2026-07", "2026-08", "2026-09", None])
    check("(B) planDate hong: thang 08 van 160, du 06..09", {r.get("month"): r.get("totalPlanQty") for r in out}.get(
        "2026-08") == 160.0 and {"2026-06", "2026-07", "2026-08", "2026-09"} <= {r.get("month") for r in out})
    # Mui gio trong planDate: lay thang theo chuoi (nhu nhanh list tu truoc), chuoi == list
    rows = [C.po(1, "L1", "M1", "2026-08-31T23:30:00+07:00", 10, 9, 1),
            C.po(2, "L1", "M1", "2026-07-31T20:00:00Z", 5, 5, 1)]
    for gb in ("month",):
        s = new(plan("prod.achievement.month", gb, frm="2026-07-01", to="2026-08-31"), rows)
        lst = new(plan("prod.achievement.month", [gb], frm="2026-07-01", to="2026-08-31"), rows)
        check("(B) planDate co mui gio: chuoi == list", repr(s) == repr(lst))
        check("(B) planDate co mui gio: 2 thang 07/08 %r" % [r.get("month") for r in s],
              sorted(r.get("month") for r in s) == ["2026-07", "2026-08"])


# ---------------------------------------------------------------- (C) chuoi la / Anh / Han / dau phay thua
def case_strange():
    for gb in ("월", "MONTH", "months", "Week", "날짜", "line,", ",month", "month,,", " line ", "line\xa0"):
        for tid in ("prod.achievement.month", "prod.summary.week"):
            p_s = plan(tid, gb)
            g = p_s.get("group_by")
            if isinstance(g, str) and "," not in g:
                ref = [g.strip()]
            elif isinstance(g, str):
                ref = [x.strip() for x in g.split(",") if x.strip()]
            else:
                ref = g
            try:
                s = new(p_s, C.API)
                lst = new(dict(p_s, group_by=ref), C.API)
            except Exception as e:  # noqa: BLE001
                check("(C) %s %r: khong vo %r" % (tid, gb, e), False)
                continue
            check("(C) %s %r: chuoi == list %r" % (tid, gb, ref), repr(s) == repr(lst))
            check("(C) %s %r: khong lo __*/sumTactTime/poId" % (tid, gb),
                  C.clean(s) and not any("poId" in r for r in s))
            check("(C) %s %r: tong plan giu 200" % (tid, gb),
                  abs(sum(float(r.get("totalPlanQty") or 0) for r in s) - 200.0) < 1e-9)


# ---------------------------------------------------------------- (D) line: pareto sap xep + limit, yield, achievement
def case_line():
    rows = [C.po(i, "L%02d" % i, "M1", "2026-08-%02d" % (i + 1), 100, i * 7, 10) for i in range(1, 13)]
    p_s, p_l = plan("prod.achievement.pareto", "line"), plan("prod.achievement.pareto", ["line"])
    # Ghi nhan (co tu truoc, ngoai viec nay): QueryBuilder khong mang order_by/limit cua template sang plan
    print("  [do] pareto plan tu QueryBuilder: order_by=%r limit=%r" % (p_s.get("order_by"), p_s.get("limit")))
    s, lst = new(p_s, rows), new(p_l, rows)
    check("(D) pareto: chuoi == list", repr(s) == repr(lst))
    ob = {"field": "plan_attainment_percent", "direction": "desc"}
    p_s, p_l = dict(p_s, order_by=ob, limit=10), dict(p_l, order_by=ob, limit=10)
    s, lst = new(p_s, rows), new(p_l, rows)
    check("(D) pareto co order_by/limit: chuoi == list", repr(s) == repr(lst))
    # Ghi nhan (co tu truoc, ban cu y het): sap theo cot tinh sau (plan_attainment_percent) khong co tac dung vi
    # order_by/limit chay truoc enrich_rows -> limit 10 cat 10 line DAU, khong phai top 10
    print("  [do] pareto sap theo %% dat roi limit 10: %r" % [r.get("lineCode") for r in s])
    ob = {"field": "totalActualQty", "direction": "desc"}
    p_s, p_l = dict(p_s, order_by=ob), dict(p_l, order_by=ob)
    s, lst = new(p_s, rows), new(p_l, rows)
    pc = [r.get("totalActualQty") for r in s]
    check("(D) pareto: limit 10, sap giam theo actual, chuoi == list %r" % pc,
          repr(s) == repr(lst) and len(s) == 10 and pc == sorted(pc, reverse=True) and s[0].get("lineCode") == "L12")
    # order_by + limit tren chuoi thang (nhanh list moi): sap theo tong plan, limit 1, chuoi == list
    ob = {"field": "totalPlanQty", "direction": "desc"}
    p_s = dict(plan("prod.compare.models", "model"), order_by=ob, limit=1)
    s, lst = new(p_s, C.API), new(dict(p_s, group_by=["model"]), C.API)
    check("(D) model order_by totalPlanQty desc limit 1: M1 150 %r" % s,
          repr(s) == repr(lst) and len(s) == 1 and s[0].get("modelCode") == "M1" and s[0].get("totalPlanQty") == 150.0)
    for tid in ("prod.yield.line", "prod.achievement.line", "prod.stat.line"):
        s, lst = new(plan(tid, "line"), C.API), new(plan(tid, ["line"]), C.API)
        check("(D) %s 'line' == ['line'], co orderCount" % tid,
              repr(s) == repr(lst) and s and all("orderCount" in r for r in s))


# ---------------------------------------------------------------- (E) so la: am, chuoi "1,000", None
def case_numbers():
    rows = [dict(C.API[0], planQty=-50), dict(C.API[1], planQty="1,000"), dict(C.API[2], actualQty=None)]
    for tid, gb in (("prod.achievement.month", "month"), ("prod.compare.models", "model"),
                    ("prod.stat.process", "processType"), ("prod.trend.daily", "date"), ("prod.summary.week", "week")):
        try:
            s, lst = new(plan(tid, gb, to="2026-08-31"), rows), new(plan(tid, [gb], to="2026-08-31"), rows)
        except Exception as e:  # noqa: BLE001
            check("(E) %s: khong vo %r" % (tid, e), False)
            continue
        check("(E) %s: so am / '1,000' / None khong vo, chuoi == list" % tid, repr(s) == repr(lst) and C.clean(s))
        # so am bao dung so (khong giau): tong plan = -50 + 1000 + 10 = 960
        # chu SP 24/10: thieu -> None / chi_so.so ("1,000" doc thanh 1000, truoc day bi coi la 0 -> -40)
        check("(E) %s: tong plan = 960 (so am giu nguyen, '1,000' = 1000) %r" % (tid, [r.get("totalPlanQty") for r in s]),
              abs(sum(float(r.get("totalPlanQty") or 0) for r in s) - 960.0) < 1e-9)
    # plan am -> % dat khong duoc la so duong vo nghia lon hon tong actual/plan cua dong
    a = new(plan("prod.achievement.month", "month", to="2026-08-31"), [dict(C.API[0], planQty=-50)])
    print("  [do] plan -50 actual 90: plan_attainment_percent=%r" % (a[0].get("plan_attainment_percent") if a else None))
    # Tat ca plan = 0: % None o moi template chuoi
    rows0 = [dict(r, planQty=0) for r in C.API[:3]]
    for tid, gb in (("prod.achievement.month", "month"), ("prod.compare.models", "model"),
                    ("prod.trend.daily", "date"), ("prod.summary.week", "week"), ("prod.stat.process", "processType")):
        s = new(plan(tid, gb, to="2026-08-31"), rows0)
        check("(E) %s plan 0: %% dat None moi dong %r" % (tid, [r.get("plan_attainment_percent") for r in s]),
              s and all(r.get("plan_attainment_percent") is None for r in s))


def main():
    try:
        case_oracle()
        case_year()
        case_strange()
        case_line()
        case_numbers()
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        check("khong vo: %r" % (e,), False)
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
