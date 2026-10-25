# -*- coding: utf-8 -*-
"""B09d2d tester vong 1 — pha _fill_missing_periods / _normalize_group_by / loc dict (khong Groq / MES / sun_dw).

  (1) cot ty le ten la (yield_rate, defect_ppm, OEE %, oee_pct, Achievement %) -> None; cot dem (orderCount,
      poCount, good_qty, variance_qty) -> 0; cot chieu so (year) KHONG duoc thanh 0
  (2) group_by khong phan biet hoa/thuong khong pha camelCase: PROCESSTYPE / processtype / PRODSTATUS + ZWSP,
      ["Month","LINE"], "month,PROCESSTYPE" == dang chuan (lenh SX)
  (3) nhan chung e915a24 (goc B09d2d): moi template + /process-defect (moi chieu, "Month"/"MONTH") + nhanh line:
      khi khong thieu thang -> ca pipeline (response + fill) giong het ban cu; /process-defect thieu thang: moi dong
      that giong het, chi dong dien khac
  (4) limit chuoi / 0 / am / "abc", order_by "month desc" / dict month desc / cot khac: khong vo, khong vuot limit,
      thang co du lieu khong bao gio ra 0, order_by month desc giu thu tu giam
  (5) ky vat nam thieu 12 + 01, thang tuong lai, khoang nguoc, ngay hong
  (6) _attach_real_oee sau khi dien: khong vo, dong that van co OEE
  (7) dot bien nguon (nap planner.py da sua vao tempfile.mkdtemp): bo dat None / bo so tap / bo loc dict /
      bo _norm_dim / sap cu -> bo kiem phai do

Chay:  python tests/test_fill_thang_b09d2d_tester.py   (tu thu muc Backend)
"""
import asyncio
import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import date

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import test_planner_gb_chuoi_b09d2c as C  # noqa: E402  (bo gia + du lieu; main() khong chay)
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.dw import gio_vn  # noqa: E402  (B61: 'hom nay' cua app la ngay VN)
from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.planner.planner import Planner  # noqa: E402

H = C.H
BASE_COMMIT = "e915a24"
PLANNER_PY = os.path.join(BACKEND, "app", "planner", "planner.py")
RATE = ("plan_attainment_percent", "defect_percent", "yield_percent", "avgTactTime")
CUR = gio_vn.hom_nay().strftime("%Y-%m")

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
    ban goc e915a24 khac o dung cot nay. Che RIENG avgTactTime khi so nhan chung, moi cot khac van phai giong het;
    tact moi do test_b09d4b.py kiem."""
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




def _moi_ve_cu(x):
    """chu SP 24/10: thieu -> None / chi_so.so (MUSE-C34). Ban moi dong tong thieu la None (ban cu 0.0) va them khoa
    thieu_du_lieu o cap ket qua; dua ban moi ve dang cu DE SO SANH phan con lai van giong het (du lieu day du: khong doi)."""
    if isinstance(x, dict):
        return {k: (0.0 if (k in ("totalPlanQty", "totalActualQty", "totalDefectQty") and v is None) else _moi_ve_cu(v))
                for k, v in x.items() if k != "thieu_du_lieu"}
    if isinstance(x, list):
        return [_moi_ve_cu(v) for v in x]
    return x


def full(P, p, rows):
    x = P(None, None, maa.ApiDataAdapter())
    return x._fill_missing_periods(x._response_phase([dict(r) if isinstance(r, dict) else r for r in rows], p), p)


def resp(P, p, rows):
    return P(None, None, maa.ApiDataAdapter())._response_phase(
        [dict(r) if isinstance(r, dict) else r for r in rows], p)["data"]


def plan(gb, frm, to, tid="prod.achievement.month", **kw):
    p = C.plan(tid, gb, frm=frm, to=to)
    p.update(kw)
    return p


def months(rows):
    return [r.get("month") for r in rows if isinstance(r, dict)]


# 10/2025..01/2026 thieu thang 12
API = [C.po(1, "L1", "M1", "2025-10-15", 300, 270, 30), C.po(2, "L1", "M1", "2025-11-03", 200, 150, 20),
       C.po(3, "L2", "M1", "2026-01-05", 100, 99, 10)]
KHO = [C.krow("2025-10-15", "L1", "M1", 3.0, 300, 270), C.krow("2025-11-03", "L1", "M1", 2.0, 200, 150),
       C.krow("2026-01-05", "L2", "M1", 1.0, 100, 99)]


# ---------------------------------------------------------------- (1) ten cot la
def case_cols(P=Planner):
    x = P(None, None, maa.ApiDataAdapter())
    khuon = {"month": "2025-10", "factoryCode": "FAC01", "totalPlanQty": 5.0, "orderCount": 3, "poCount": 2.0,
             "good_qty": 4.0, "variance_qty": -1.0, "yield_rate": 80.0, "defect_ppm": 12.0, "OEE %": 50.0,
             "oee_pct": 50.0, "Achievement %": 90.0, "plan_attainment_percent": 90.0, "avgTactTime": 30.0,
             "Lỗi %": 1.0}
    p = {"endpoint": C.PO, "group_by": "month", "filters": {"from": "2025-10-01", "to": "2025-11-30"}}
    out = x._fill_missing_periods({"data": [dict(khuon)], "count": 1}, p)["data"]
    z = [r for r in out if r.get("month") == "2025-11"]
    check("(1) 1 dong dien 11 %r" % z, len(z) == 1)
    z = z[0] if z else {}
    for k in ("yield_rate", "defect_ppm", "OEE %", "oee_pct", "Achievement %", "plan_attainment_percent",
              "avgTactTime", "Lỗi %"):
        check("(1) cot ty le %r -> None (%r)" % (k, z.get(k, "THIEU")), k in z and z[k] is None)
    for k in ("totalPlanQty", "orderCount", "poCount", "good_qty", "variance_qty"):
        check("(1) cot dem %r -> 0 (%r)" % (k, z.get(k, "THIEU")), z.get(k) == 0)
    # Chieu SO (year tu extract_year la int): dong dien khong duoc mang year = 0 (so bia). None hoac dung nam.
    for gb in (["year", "month"], ["month", "year"]):
        out = full(P, plan(gb, "2025-10-01", "2026-01-31"), API)["data"]
        z = [r for r in out if r.get("month") == "2025-12"]
        y = z[0].get("year", "THIEU") if z else "THIEU"
        check("(1) group_by %r: dong dien 12 year khong phai 0 (%r)" % (gb, y), y in (None, 2025, "THIEU"))
        check("(1) group_by %r: thang that giu nam" % (gb,),
              {r.get("month"): r.get("year") for r in out}.get("2026-01") == 2026)


# ---------------------------------------------------------------- (2) hoa / thuong / camelCase
def case_case(P=Planner):
    for raw, chuan in (("PROCESSTYPE", "processType"), ("processtype", "processType"),
                       ("ProcessType​", "processType"), ("PRODSTATUS", "prodStatus"),
                       ("prodstatus﻿", "prodStatus"), ("\xa0Model ", "model"), ("LINE", "line"),
                       ("Month", "month"), (["Month", "LINE"], ["month", "line"]),
                       ("month,PROCESSTYPE", ["month", "processType"]), ([" MONTH​", "ProdStatus"],
                                                                         ["month", "prodStatus"])):
        for ten, rows in (("API", API), ("kho", KHO)):
            a = full(P, plan(raw, "2025-10-01", "2026-01-31"), rows)["data"]
            b = full(P, plan(chuan, "2025-10-01", "2026-01-31"), rows)["data"]
            check("(2) %s %r == %r" % (ten, raw, chuan), repr(a) == repr(b))
    # ten la ngoai danh sach giu nguyen chu (khong lower)
    nm = getattr(sys.modules[P.__module__], "_norm_dim", None)
    if nm:
        check("(2) ten la giu chu: 'FooBar' %r" % nm("FooBar"), nm("FooBar") == "FooBar")
        check("(2) 'processTypes' (so nhieu) khong thanh processType %r" % nm("processTypes"),
              nm("processTypes") == "processTypes")


# ---------------------------------------------------------------- (3) nhan chung e915a24
def load_from_source(src: bytes, name: str):
    """Nap planner tu chuoi nguon vao file trong mkdtemp rieng; xoa dung thu muc do."""
    tmp = tempfile.mkdtemp(prefix="b09d2d_tester_")
    try:
        path = os.path.join(tmp, name + ".py")
        with open(path, "wb") as fh:
            fh.write(src)
        spec = importlib.util.spec_from_file_location("app.planner." + name, path)
        mod = importlib.util.module_from_spec(spec)
        mod.__package__ = "app.planner"
        sys.modules["app.planner." + name] = mod
        spec.loader.exec_module(mod)
        return mod.Planner
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def load_base():
    try:
        src = subprocess.run(["git", "show", BASE_COMMIT + ":Backend/app/planner/planner.py"], cwd=BACKEND,
                             capture_output=True, timeout=60)
        if src.returncode != 0 or not src.stdout:
            return None
        return load_from_source(src.stdout, "planner_base_b09d2d")
    except Exception as e:  # noqa: BLE001
        print("  [bo qua] khong nap duoc planner goc: %r" % (e,))
        return None


def case_oracle():
    Old = load_base()
    if Old is None:
        print("  [bo qua] (3) khong co planner %s" % BASE_COMMIT)
        return
    import yaml
    with open(os.path.join(BACKEND, "app", "config", "templates.yaml"), encoding="utf-8") as fh:
        tpls = yaml.safe_load(fh)["templates"]
    n = 0
    for t in tpls:
        tid, ep, gb = t.get("id"), t.get("endpoint"), t.get("group_by")
        if not tid or not ep or gb is None or t.get("type") == "computed":
            continue
        dfx = "defect" in ep
        try:
            # du lieu phu kin khoang (API: 08 + 09; loi: 08) -> fill khong them dong
            p = C.plan(tid, gb, frm="2026-08-01", to="2026-08-31" if dfx else "2026-09-30")
        except Exception:  # noqa: BLE001
            continue
        if p.get("endpoint") != ep:
            continue
        rows = DEF if dfx else C.API
        try:
            a, b = full(Old, p, rows), full(Planner, p, rows)
        except Exception as e:  # noqa: BLE001
            check("(3) %s: khong vo %r" % (tid, e), False)
            continue
        if dfx and _has_month(p.get("group_by")):
            check_defect_month("(3) %s %r" % (tid, gb), b["data"], 2)
            continue
        n += 1
        # B09d4b: so nhan chung tru cot avgTactTime (doi dinh nghia co chu dich), tact moi khong bao gio 0
        # chu SP 24/10: thieu -> None / chi_so.so (b chuan ve dang cu o tong thieu)
        check("(3) %s %s %r: ca pipeline giong het %s (tru avgTactTime)" % (tid, ep, gb, BASE_COMMIT),
              repr(_khong_tact(a)) == repr(_khong_tact(_moi_ve_cu(b))) and _tact_khong_0(b))
    check("(3) da so >= 20 template (%d)" % n, n >= 20)
    for gb in ("month", "Month", "MONTH", "week", "date", "model", "processType", "line", "symptom", "월",
               ["month"], ["month", "line"], ["Month"]):
        p = {"endpoint": C.DEF_EP, "group_by": gb, "from": "2026-08-01", "to": "2026-08-31"}
        a, b = full(Old, p, DEF), full(Planner, p, DEF)
        if gb in ("month", ["month"], ["month", "line"]):
            # ca ban cu lan moi deu bia dong 0 (loi co tu truoc: dong loi khong co thang) -> kiem bat bien
            check_defect_month("(3) process-defect %r" % (gb,), b["data"], 2)
        else:
            # chu SP 24/10: thieu -> None / chi_so.so (process-defect khong co planQty/actualQty: tong None, khong 0.0)
            check("(3) process-defect %r: giong het (tru avgTactTime, B09d4b)" % (gb,),
                  repr(_khong_tact(a)) == repr(_khong_tact(_moi_ve_cu(b))) and _tact_khong_0(b))

    for gb in ("line", ["line"]):
        for rows in (C.API, C.KHO):
            p = C.plan("prod.stat.line", gb)
            b = full(Planner, p, rows)
            check("(3) nhanh line %r giong het (tru avgTactTime, B09d4b)" % (gb,),
                  repr(_khong_tact(full(Old, p, rows))) == repr(_khong_tact(b)) and _tact_khong_0(b))


def _has_month(gb):
    if isinstance(gb, str):
        return gb.strip().lower() == "month"
    return isinstance(gb, list) and "month" in gb


def check_defect_month(ten, out, n_that):
    """Bat bien: du lieu loi THAT co trong thang 08 -> khong duoc co dong thang 08 so 0 bia ra, va dong that
    khong bi day xuong duoi dong bia."""
    bia = [r for r in out if isinstance(r, dict) and r.get("month") == "2026-08"
           and not any(r.get(k) for k in ("defectQty", "totalDefectQty", "inputQty"))]
    check("%s: khong bia dong 0 cho thang 08 dang co loi that %r" % (ten, bia), not bia)
    check("%s: du %d dong that" % (ten, n_that),
          sum(1 for r in out if isinstance(r, dict) and any(r.get(k) for k in ("defectQty", "totalDefectQty"))) >= 1)


# Dong loi giong API that: ngay la defectDate (mes_api_adapter.py:1043 map kho cung ten nay)
DEF = [dict(r, defectDate=r["workDate"]) for r in C.DEF]


# ---------------------------------------------------------------- (4) limit / order_by
def case_limit(P=Planner):
    co = {"2025-10", "2025-11", "2026-01"}
    for lim in ("3", "2", 2, "0", 0, None, -1, "abc", "", 3.5, "3.0"):
        try:
            out = full(P, plan("month", "2025-10-01", "2026-01-31", limit=lim), API)["data"]
        except Exception as e:  # noqa: BLE001
            check("(4) limit %r khong vo %r" % (lim, e), False)
            continue
        zero = {r.get("month") for r in out if r.get("totalPlanQty") == 0}
        check("(4) limit %r: thang co du lieu khong ra 0 %r" % (lim, sorted(zero)), not (zero & co))
        try:
            n = int(lim)
        except (TypeError, ValueError):
            n = 0
        if n > 0:
            # B09d2g (luat 5): plan nay khong co order_by -> khong cat limit, tra du 3 thang that (truoc day cat
            # N thang dau = bia "top N"); van khong duoc vuot so thang that (khong dien them).
            check("(4) limit %r: khong cat khi chua sap, du 3 thang that (%d dong)" % (lim, len(out)),
                  sorted(months(out)) == sorted(co))
            check("(4) limit %r: khong co dong dien" % (lim,), "2025-12" not in months(out))
        if lim in (0, "0", None):
            check("(4) limit %r: van dien 12" % (lim,), "2025-12" in months(out))
    for ob, want in (({"field": "month", "direction": "desc"}, "desc"), ({"field": "Month", "direction": "DESC"}, "desc"),
                     ({"field": "month", "direction": "asc"}, "asc"), ("month", "asc"), ("month desc", None),
                     ({"field": "plan_attainment_percent", "direction": "desc"}, None),
                     ({"field": None}, "asc"), (["month"], None)):
        try:
            out = full(P, plan("month", "2025-10-01", "2026-01-31", order_by=ob), API)["data"]
        except Exception as e:  # noqa: BLE001
            check("(4) order_by %r khong vo %r" % (ob, e), False)
            continue
        ms = [m for m in months(out) if m]
        zero = {r.get("month") for r in out if r.get("totalPlanQty") == 0}
        check("(4) order_by %r: thang co du lieu khong ra 0" % (ob,), not (zero & co))
        check("(4) order_by %r: moi thang 1 dong %r" % (ob, ms), len(ms) == len(set(ms)))
        if want == "desc":
            check("(4) order_by %r: giu thu tu giam (moi nhat truoc) %r" % (ob, ms), ms == sorted(ms, reverse=True))
        elif want == "asc":
            check("(4) order_by %r: thu tu tang %r" % (ob, ms), ms == sorted(ms))


# ---------------------------------------------------------------- (5) vat nam / tuong lai / khoang nguoc
def case_ranges(P=Planner):
    rows = [C.po(1, "L1", "M1", "2025-11-03", 10, 9, 1), C.po(2, "L1", "M1", "2026-02-03", 10, 5, 1)]
    out = full(P, plan("month", "2025-11-01", "2026-02-28"), rows)["data"]
    check("(5) vat nam thieu 12 + 01: du 4 thang dung thu tu %r" % months(out),
          months(out) == ["2025-11", "2025-12", "2026-01", "2026-02"])
    z = {r["month"]: r for r in out}
    check("(5) 12 va 01 la dong dien (0 / None)",
          all(z[m]["totalPlanQty"] == 0 and z[m]["plan_attainment_percent"] is None for m in ("2025-12", "2026-01")))
    check("(5) 02: 10/5 -> 50%%", z["2026-02"]["plan_attainment_percent"] == 50.0)
    # thang tuong lai: khong dien thang > hien tai
    y, m = int(CUR[:4]), int(CUR[5:])
    nxt = "%04d-%02d" % (y + m // 12, m % 12 + 1)
    out = full(P, plan("month", CUR + "-01", "%04d-12-31" % (y + 1)), API)["data"]
    check("(5) tuong lai: khong thang > %s %r" % (CUR, months(out)), all((mm or "") <= CUR for mm in months(out)))
    check("(5) tuong lai: khong co %s" % nxt, nxt not in months(out))
    # khoang nguoc / ngay hong / thieu to: khong vo, khong dien
    for frm, to in (("2026-01-31", "2025-10-01"), ("abc", "2026-01-31"), ("2025", "2026-01-31"), ("", "2026-01-31"),
                    ("2025-13-01", "2026-01-31")):
        try:
            out = full(P, plan("month", frm, to), API)["data"]
            check("(5) khoang %r..%r: khong dien %r" % (frm, to, months(out)), "2025-12" not in months(out))
        except Exception as e:  # noqa: BLE001
            check("(5) khoang %r..%r: khong vo %r" % (frm, to, e), False)
    # mot thang duy nhat, 31/12 -> 01/01
    out = full(P, plan("month", "2025-12-31", "2026-01-01"), [C.po(1, "L1", "M1", "2026-01-01", 10, 10, 1)])["data"]
    check("(5) 31/12..01/01: 12 dien, 01 that %r" % months(out), months(out) == ["2025-12", "2026-01"])


# ---------------------------------------------------------------- (6) OEE ghep sau khi dien
def case_oee(P=Planner):
    from app.adapters import oee_service

    class FakeOee:
        async def execute(self, plan):
            return [{"line": "L1", "month": "2025-10", "oa_pct": 90.0, "op_pct": 80.0, "oq_pct": 99.0, "oee_pct": 71.3},
                    {"line": "L2", "month": "2026-01", "oa_pct": 50.0, "op_pct": None, "oq_pct": 99.0, "oee_pct": None}]

    real = oee_service.get_oee_service
    oee_service.get_oee_service = lambda: FakeOee()
    try:
        for gb in (["month", "line"], ["line", "month"], "Month,LINE"):
            p = plan(gb, "2025-10-01", "2026-01-31")
            p["filters"]["factoryCode"] = "FAC01"
            x = P(None, None, maa.ApiDataAdapter())
            for first_bad in (False, True):
                rows = ([dict(KHO[0], planDate="Invalid Date")] if first_bad else []) + [dict(r) for r in KHO]
                try:
                    r1 = x._fill_missing_periods(x._response_phase(rows, p), p)
                    out = asyncio.run(x._attach_real_oee(r1, p))["data"]
                except Exception as e:  # noqa: BLE001
                    check("(6) %r bad=%s: khong vo %r" % (gb, first_bad, e), False)
                    continue
                z = [r for r in out if r.get("month") == "2025-12"]
                check("(6) %r bad=%s: 1 dong 12, khong OEE" % (gb, first_bad),
                      len(z) == 1 and z[0].get("OEE %") is None and z[0].get("OA %") is None)
                check("(6) %r bad=%s: 10/L1 co OEE 71.3" % (gb, first_bad),
                      any(r.get("month") == "2025-10" and r.get("OEE %") == 71.3 for r in out))
                check("(6) %r bad=%s: 01/L2 OA 50, OEE None" % (gb, first_bad),
                      any(r.get("month") == "2026-01" and r.get("OA %") == 50.0 and r.get("OEE %") is None
                          for r in out))
                if first_bad:
                    check("(6) %r: dong month None nam cuoi %r" % (gb, months(out)), months(out)[-1] is None)
    finally:
        oee_service.get_oee_service = real


# ---------------------------------------------------------------- (7) data ban + dot bien
def case_dirty(P=Planner):
    for gb in ("month", ["month", "line"], "line"):
        rows = [None, "x", 5, [1], {}] + [dict(r) for r in API]
        try:
            out = full(P, plan(gb, "2025-10-01", "2026-01-31"), rows)["data"]
            ok = sum(r.get("totalPlanQty") or 0 for r in out if isinstance(r, dict))
            check("(7) data ban %r: tong ke hoach 600 (%r)" % (gb, ok), ok == 600.0)
        except Exception as e:  # noqa: BLE001
            check("(7) data ban %r: khong vo %r" % (gb, e), False)
    # thang lech UTC ngoai khoang: so dong thang bang nhau nhung van thieu 12
    rows = [C.po(9, "L1", "M1", "2025-09-30", 7, 7, 1)] + list(API)
    out = full(P, plan("month", "2025-10-01", "2026-01-31"), rows)["data"]
    check("(7) lech UTC: van dien 12 %r" % months(out), "2025-12" in months(out))
    # month None giua chung: sap khong vo
    rows = list(API) + [dict(API[0], planDate=None), dict(API[1], planDate="")]
    out = full(P, plan("month", "2025-10-01", "2026-01-31"), rows)["data"]
    ms = months(out)
    check("(7) month None cuoi, thang tang %r" % ms,
          ms[-1] is None and [m for m in ms if m] == ["2025-10", "2025-11", "2025-12", "2026-01"])


MUTANTS = (
    ("bo dat None cho ty le",
     "        elif _RATE_KEY_RE.search(str(k)):\n            out[k] = None\n",
     "        elif False:\n            out[k] = None\n", (case_cols,)),
    ("so dem thang thay vi so tap",
     "if m <= current_month and m not in existing_months]",
     "if m <= current_month and m not in existing_months] if len(existing_months) < len(all_months) else []",
     (case_dirty,)),
    ("bo loc dict o nhanh list + line",
     "data = [r for r in data if isinstance(r, dict)] if isinstance(data, list) else data",
     "data = data", (case_dirty,)),
    ("bo _norm_dim o _normalize_group_by",
     "parts = [p for p in (_norm_dim(x) for x in gb) if p]",
     "parts = [p for p in (str(x).strip() for x in gb) if p]", (case_case,)),
    ("sap theo x.get('month','') nhu cu",
     # coder2: nguon sap doi sang 2 luot (_mval + reverse=_desc), dot bien thay ca 2 luot bang sap cu
     "rows.sort(key=_mval, reverse=_desc)\n                rows.sort(key=lambda x: not _mval(x))",
     "rows.sort(key=lambda x: x.get(\"month\", \"\"))", (case_dirty,)),
)


def case_mutants():
    global fails, total
    with open(PLANNER_PY, "rb") as fh:
        src = fh.read().decode("utf-8")
    for i, (ten, old, new, cases) in enumerate(MUTANTS):
        if old not in src:
            check("(dot bien) %s: tim thay doan nguon" % ten, False)
            continue
        try:
            P = load_from_source(src.replace(old, new).encode("utf-8"), "planner_mut_b09d2d_%d" % i)
        except Exception as e:  # noqa: BLE001
            check("(dot bien) %s: nap duoc %r" % (ten, e), False)
            continue
        saved = (fails, total)
        with contextlib.redirect_stdout(io.StringIO()):
            for fn in cases:
                try:
                    fn(P)
                except Exception:  # noqa: BLE001
                    fails += 1
        bat = fails > saved[0]
        fails, total = saved
        check("(dot bien) %s -> bo kiem do" % ten, bat)


def main():
    mes_gateway.request = H.MES.request
    dw_reader._run = H.KHO.run
    try:
        H.env()
        case_cols()
        case_case()
        case_oracle()
        case_limit()
        case_ranges()
        case_oee()
        case_dirty()
        case_mutants()
    finally:
        mes_gateway.request = H.REAL["request"]
        dw_reader._run = H.REAL["_run"]
        for k, v in H.SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
