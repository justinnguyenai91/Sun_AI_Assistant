# -*- coding: utf-8 -*-
"""B09d4b — avgTactTime doc tu kho (facts_daily_po.tact_sum / tact_po_count) va mot dinh nghia chung cho API lan kho:
avgTactTime = tong tact / so lenh CO tact (tact > 0, huu han), chia tai nhom cuoi (Sigma / Sigma, khong trung binh cua
trung binh); nhom khong lenh nao co tact -> None. Khong Groq / MES / sun_dw (dung bo gia test_dw_month_b09d2).

  (a) SQL_PO_RANGE: hang so trong ALL_SQL, cong tact_sum / tact_po_count, factory = $1, khong ';' / SELECT *;
      core_98 va build_core.FACTS_DAILY cung dieu kien "co tact" (> 0 AND < 'Infinity'), EXPECTED_TYPES
  (b) po_range: Decimal -> float; tact NULL / NaN / Infinity / am / chuoi / mau > po_count / tu > 0 ma mau 0 ->
      DwUnavailable; kho thieu cot -> DwUnavailable + log rieng
  (c) planner (nhanh "line" + nhanh nhieu chieu): 3 x 10 s + 1 x 40 s -> 17,5 (khong 25); nhom toan khong tact -> None;
      dong API tact None / 0 / am / NaN / Infinity / chu / bool khong vao mau, chuoi so "30" vao; tactCount None /
      chuoi / bool / le -> bo; tron kho + API cong chung; lenh API lap khoa chi tinh mot lan
  (d) top-N theo avgTactTime asc / desc: None cuoi, limit cat dung
  (e) adapter: cau tact thang dong doc kho (0 luot MES), avgTactTime tu kho; loc theo tact -> API; kho thieu cot -> API
  (f) dot bien planner (ban chep trong tempfile.mkdtemp): chia so lenh, trung binh cua trung binh, lenh khong tact tinh
      0 -> bo kiem phai do

Chay:  python tests/test_b09d4b.py   (tu thu muc Backend)
"""
import asyncio
import importlib.util
import contextlib
import io
import logging
import os
import shutil
import sys
import tempfile
from datetime import date
from decimal import Decimal

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import test_dw_month_b09d2 as H  # noqa: E402  (bo gia MES / kho; boc sys.stdout utf-8)
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.dw import build_core as bc  # noqa: E402
from app.planner.planner import Planner  # noqa: E402

fails = 0
total = 0
SNAP = "raw_tms_20261004"
PLANNER_PY = os.path.join(BACKEND, "app", "planner", "planner.py")


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ---------------------------------------------------------------- (a) SQL
def case_sql():
    s = dw_reader.SQL_PO_RANGE
    check("(a) SQL_PO_RANGE trong ALL_SQL", s in dw_reader.ALL_SQL)
    check("(a) cong tu / mau tact", "sum(tact_sum) AS tact_sum" in s and "sum(tact_po_count) AS tact_po_count" in s)
    check("(a) factory = $1, ngay $2..$3", "factory = $1 AND plan_date BETWEEN $2 AND $3" in s)
    check("(a) khong ';' / SELECT * / ghep chuoi", ";" not in s and "*" not in s.replace("count(*)", "")
          and "%" not in s and "{" not in s)
    core = open(os.path.join(bc.SQL_DIR, "core_98_facts_daily.sql"), encoding="utf-8").read()
    dk = "o.tact_sec > 0 AND o.tact_sec < 'Infinity'"
    check("(a) core_98 tact_sum / tact_po_count cung dieu kien co tact voi ideal_minutes",
          "coalesce(sum(o.tact_sec::numeric) FILTER (WHERE %s), 0) AS tact_sum" % dk in core
          and "count(*) FILTER (WHERE %s) AS tact_po_count" % dk in core
          and "CASE WHEN %s THEN s.qty * o.tact_sec::numeric END" % dk in core)
    m = bc.FACTS_DAILY["facts_daily_po"][4]
    check("(a) build_core --check tinh lai cung dieu kien (doc lap, khong doc core_98) %r" % m,
          m.get("tact_sum") == "coalesce(sum(tact_sec::numeric) FILTER (WHERE tact_sec > 0 AND tact_sec < "
                               "'Infinity'), 0)"
          and m.get("tact_po_count") == "count(*) FILTER (WHERE tact_sec > 0 AND tact_sec < 'Infinity')")
    check("(a) EXPECTED_TYPES + not-null", bc.EXPECTED_TYPES.get("facts_daily_po.tact_sum") == frozenset({"numeric"})
          and bc.EXPECTED_TYPES.get("facts_daily_po.tact_po_count") == frozenset({"bigint"}))
    nn = [v for k, v in vars(bc).items() if isinstance(v, dict) and "facts_daily_po" in v
          and isinstance(v.get("facts_daily_po"), tuple) and "po_count" in v["facts_daily_po"]]
    check("(a) tact_sum / tact_po_count trong danh sach not-null", any(
        "tact_sum" in v["facts_daily_po"] and "tact_po_count" in v["facts_daily_po"] for v in nn))


# ---------------------------------------------------------------- (b) po_range
def _po(rows, fail=None, factory="FAC01", frm=date(2026, 8, 1), to=date(2026, 8, 31)):
    async def fake(*queries):
        if fail is not None:
            raise dw_reader.DwUnavailable(fail)
        out = []
        for sql, _args in queries:
            out.append([(SNAP,)] if sql == dw_reader.SQL_SNAPSHOT else list(rows))
        return out
    goc = dw_reader._run
    dw_reader._run = fake
    try:
        return asyncio.run(dw_reader.po_range(factory, frm, to))
    except dw_reader.DwUnavailable as e:
        return e
    finally:
        dw_reader._run = goc


def case_po_range():
    r = _po([H.prow(date(2026, 8, 3), "L1", "M1", 4, 10, 10, 0, Decimal("70.5"), 4)])
    rec = r["rows"][0] if isinstance(r, dict) else {}
    check("(b) Decimal -> float %r" % rec, rec.get("tact_sum") == 70.5 and isinstance(rec.get("tact_sum"), float)
          and rec.get("tact_po_count") == 4.0)
    r = _po([H.prow(date(2026, 8, 3), "L1", "M1", 4, 10, 10, 0)])
    check("(b) nhom khong tact 0 / 0 giu %r" % r, isinstance(r, dict) and r["rows"][0]["tact_po_count"] == 0.0)
    for ten, ts, tc in (("tact_sum NULL", None, 1), ("tact_po_count NULL", 1, None), ("NaN", "NaN", 1),
                        ("Infinity", "Infinity", 1), ("-Infinity", "-Infinity", 1), ("tu am", -5, 1),
                        ("mau am", 5, -1), ("chu", "abc", 1), ("mau > po_count", 50, 5), ("tu > 0 mau 0", 5, 0)):
        row = H.prow(date(2026, 8, 3), "L1", "M1", 4, 10, 10, 0)
        row["tact_sum"] = Decimal(ts) if isinstance(ts, str) and ts != "abc" else ts
        row["tact_po_count"] = tc
        r = _po([row])
        check("(b) %s -> DwUnavailable %r" % (ten, r), isinstance(r, dw_reader.DwUnavailable))
    lg = logging.getLogger("app.adapters.dw_reader")
    seen = []

    class Cap(logging.Handler):
        def emit(self, rec):
            seen.append(rec.getMessage())
    h = Cap()
    lg.addHandler(h)
    lv = lg.level
    lg.setLevel(logging.WARNING)
    try:
        r = _po([], fail='UndefinedColumnError: column "tact_sum" does not exist')
        check("(b) kho thieu cot -> DwUnavailable %r" % r, isinstance(r, dw_reader.DwUnavailable))
        check("(b) ... log rieng 'chua dung lai B09d4b' %r" % seen, any("B09d4b" in m for m in seen))
        seen.clear()
        r = _po([], fail="ConnectionRefusedError")
        check("(b) loi ket noi khong ghi nham log thieu cot", isinstance(r, dw_reader.DwUnavailable) and not seen)
    finally:
        lg.removeHandler(h)
        lg.setLevel(lv)
    # (tester1 B09d4b) bang gop rong (khong lenh nao trong ky) -> rows = [], khong vo, khong DwUnavailable
    r = _po([])
    check("(b) [tester1] bang gop rong -> rows [] %r" % r, isinstance(r, dict) and r["rows"] == [])
    # (tester1) ranh nam 31/12 -> 01/01: tact cong binh thuong, khong dat biet theo nam
    r = _po([H.prow(date(2026, 12, 31), "L1", "M1", 2, 20, 20, 0, Decimal("60"), 2)],
            frm=date(2026, 12, 31), to=date(2027, 1, 1))
    check("(b) [tester1] ranh 31/12->01/01: tact_sum/tact_po_count qua nam dung %r" % r,
          isinstance(r, dict) and r["rows"][0]["tact_sum"] == 60.0 and r["rows"][0]["tact_po_count"] == 2.0)
    # (tester1) nha may la (khong kiem tra trong po_range — tach lop o B09d1): van chia dung, khong vo
    r = _po([H.prow(date(2026, 8, 3), "L1", "M1", 1, 10, 10, 0, Decimal("30"), 1)], factory="XXXX_LA")
    check("(b) [tester1] nha may la truyen qua $1, khong vo %r" % r,
          isinstance(r, dict) and r["rows"][0]["tact_sum"] == 30.0)
    # (tester1) tact_sum = 0 nhung tact_po_count > 0 (toan hoc khong the: tong >=1 so > 0 phai > 0) — po_range
    # CHUA bat ca nay (chi bat chieu nguoc "tu > 0 ma mau 0"); ghi lai hanh vi hien tai de bat hoi quy — lop planner
    # (_tact_pos yeu cau tu > 0) se tu bo nhom nay (khong tinh vao tu/mau) nen KHONG ra so sai, chi mat du lieu nhom
    # nay. NEN SUA SAU: them chieu kiem doi xung trong po_range (xem CA BIEN "phong thu mot phia tu/mau").
    row = H.prow(date(2026, 8, 3), "L1", "M1", 4, 10, 10, 0)
    row["tact_sum"] = Decimal("0")
    row["tact_po_count"] = 3
    r = _po([row])
    check("(b) [tester1] tu=0 mau=3 (toan hoc khong the) -> po_range hien KHONG bat (ghi nhan hanh vi, NEN SUA SAU) %r"
          % r, isinstance(r, dict) and r["rows"][0]["tact_sum"] == 0.0 and r["rows"][0]["tact_po_count"] == 3.0)


# ---------------------------------------------------------------- (c) planner
def kho(line, model, n, ts, tc, d="2026-08-03", **kw):
    r = {"planDate": d, "lineCode": line, "modelCode": model, "planQty": 1.0, "actualQty": 1.0, "defectQty": 0.0,
         "poCount": float(n), "tactSum": ts, "tactCount": tc}
    r.update(kw)
    return r


def api(pid, line, tact, model="M1", d="2026-08-03"):
    return H.api_po(pid, line, model, d, 1, 1, 0, tact)


def resp(P, gb, rows, **plan):
    p = {"group_by": gb, "endpoint": "/productionOrder/search"}
    p.update(plan)
    return P(None, None, maa.ApiDataAdapter())._response_phase([dict(r) for r in rows], p)["data"]


def tact_of(out, line):
    for r in out:
        if r.get("lineCode") == line:
            return r.get("avgTactTime", "THIEU")
    return "KHONG CO DONG"


def case_planner(P=Planner, tag="(c)"):
    """Tra so loi cua ca nay (de dot bien (f) dung lai)."""
    f0 = fails
    for gb in ("line", ["line"], ["line", "model"]):
        # Sigma / Sigma: 3 lenh 10 s (mot dong kho) + 1 lenh 40 s -> 70 / 4 = 17,5; TB cua TB = 25
        rows = [kho("L1", "M1", 3, 30.0, 3.0), kho("L1", "M1", 2, 40.0, 1.0, d="2026-08-04")]
        v = tact_of(resp(P, gb, rows), "L1")
        check("%s %r Sigma/Sigma 3x10 + 1x40 -> 17,5 %r" % (tag, gb, v), v == 17.5)
        # nhom toan khong tact -> None (khong 0); nhom khac co tact khong lan
        rows = [kho("L1", "M1", 3, 0.0, 0.0), kho("L2", "M1", 1, 20.0, 1.0)]
        out = resp(P, gb, rows)
        check("%s %r nhom khong tact -> None, L2 = 20 %r" % (tag, gb, (tact_of(out, "L1"), tact_of(out, "L2"))),
              tact_of(out, "L1") is None and tact_of(out, "L2") == 20.0)
        # dong API: chi lenh co tact (> 0 huu han) vao mau
        rows = [api(1, "L1", 30), api(2, "L1", None), api(3, "L1", 0), api(4, "L1", -5), api(5, "L1", float("nan")),
                api(6, "L1", float("inf")), api(7, "L1", "abc"), api(8, "L1", True), api(9, "L1", "60"),
                api(10, "L1", float("-inf"))]
        v = tact_of(resp(P, gb, rows), "L1")
        check("%s %r API: (30 + '60') / 2 = 45, bo None/0/am/NaN/Inf/chu/bool %r" % (tag, gb, v), v == 45.0)
        rows = [api(1, "L1", None), api(2, "L1", 0)]
        v = tact_of(resp(P, gb, rows), "L1")
        check("%s %r API toan khong tact -> None %r" % (tag, gb, v), v is None)
        # chuoi phay thap phan VN "30,5" khong doc duoc -> khong vao mau (khong thanh 305); -0.0 khong phai tact
        rows = [api(1, "L1", "30,5"), api(2, "L1", -0.0), api(3, "L1", 10)]
        v = tact_of(resp(P, gb, rows), "L1")
        check("%s %r API '30,5' / -0.0 bo, con 10 %r" % (tag, gb, v), v == 10.0)
        # tong vuot float -> inf: de trong, khong hien inf
        rows = [api(1, "L1", 1.7e308), api(2, "L1", 1.7e308)]
        v = tact_of(resp(P, gb, rows), "L1")
        check("%s %r tong vuot float -> None %r" % (tag, gb, v), v is None)
        # tron kho + API: (30 + 20 + 40) / (2 + 1)
        rows = [kho("L1", "M1", 5, 50.0, 2.0), api(1, "L1", 40), api(2, "L1", None)]
        out = resp(P, gb, rows)
        v = tact_of(out, "L1")
        check("%s %r tron kho + API: 90 / 3 = 30 %r" % (tag, gb, v), v == 30.0)
        # tactCount hong (None / chuoi / bool / le / am) hoac tactSum hong -> dong do khong vao tact
        for ten, ts, tc in (("tactCount None", 99.0, None), ("tactCount chuoi", 99.0, "3"),
                            ("tactCount True", 99.0, True), ("tactCount 1.5", 99.0, 1.5), ("tactCount am", 99.0, -1.0),
                            ("tactSum None", None, 2.0), ("tactSum chuoi", "99", 2.0), ("tactSum NaN", float("nan"), 2.0),
                            ("tactSum 0 mau 2", 0.0, 2.0)):
            rows = [kho("L1", "M1", 3, ts, tc), kho("L1", "M1", 1, 20.0, 1.0, d="2026-08-04")]
            v = tact_of(resp(P, gb, rows), "L1")
            check("%s %r %s -> bo dong hong, con 20 %r" % (tag, gb, ten, v), v == 20.0)
    # lenh API lap khoa (nhanh "line" khu trung) -> tact chi tinh mot lan
    rows = [api(1, "L1", 30), api(1, "L1", 30), api(2, "L1", 60)]
    v = tact_of(resp(P, "line", rows), "L1")
    check("%s line: lenh lap khoa tinh mot lan -> 45 %r" % (tag, v), v == 45.0)
    # nhom thang: 2 thang, moi thang Sigma / Sigma rieng
    rows = [kho("L1", "M1", 3, 30.0, 3.0, d="2026-08-03"), kho("L1", "M1", 1, 40.0, 1.0, d="2026-08-20"),
            kho("L1", "M1", 2, 0.0, 0.0, d="2026-09-02")]
    out = {r.get("month"): r.get("avgTactTime", "THIEU") for r in resp(P, ["month"], rows)}
    check("%s month: 08 = 17,5, 09 khong tact -> None %r" % (tag, out), out == {"2026-08": 17.5, "2026-09": None})
    out = resp(P, "line", [kho("L1", "M1", 3, 30.0, 3.0)])
    check("%s khong lo khoa noi bo / tactSum ra ket qua" % tag,
          all(not any(str(k).startswith("__") or k in ("sumTactTime", "tactSum", "tactCount") for k in r) for r in out))
    return fails - f0


# ---------------------------------------------------------------- (d) top-N
def case_topn():
    rows = [kho("L1", "M1", 1, 10.0, 1.0), kho("L2", "M1", 1, 0.0, 0.0), kho("L3", "M1", 2, 60.0, 2.0),
            kho("L4", "M1", 1, 50.0, 1.0)]
    for d, want in (("desc", ["L4", "L3", "L1", "L2"]), ("asc", ["L1", "L3", "L4", "L2"])):
        out = resp(Planner, "line", rows, order_by={"field": "avgTactTime", "direction": d})
        got = [r.get("lineCode") for r in out]
        check("(d) order_by avgTactTime %s: None cuoi %r" % (d, got), got == want)
    out = resp(Planner, "line", rows, order_by={"field": "avgTactTime", "direction": "desc"}, limit=2)
    got = [(r.get("lineCode"), r.get("avgTactTime")) for r in out]
    check("(d) top 2 tact cao nhat %r" % got, got == [("L4", 50.0), ("L3", 30.0)])


# ---------------------------------------------------------------- (e) adapter
def is_kho(res):
    rows, checks, fetches, pcalls, notes = res
    return isinstance(rows, list) and not fetches and len(pcalls) == 1 and all("poCount" in r for r in rows)


def is_api(res):
    rows, checks, fetches, pcalls, notes = res
    return isinstance(rows, list) and len(fetches) == 1 and all("poCount" not in r for r in rows)


def case_adapter():
    rows = [H.prow(date(2026, 8, 3), "L1", "M1", 3, 300, 270, 4, 30, 3),
            H.prow(date(2026, 8, 31), "L1", "M2", 2, 200, 210, 1, 40, 1),
            H.prow(date(2026, 8, 31), "L2", "M1", 4, 400, 380, 5, 0, 0)]
    for q in ("line nào tact cao nhất tháng 8/2026", "takt time by line August 2026", "8월 라인별 택트타임"):
        p = H.splan("prod.stat.line", "line")
        p["raw_query"] = q
        p["order_by"] = {"field": "avgTactTime", "direction": "desc"}
        res = H.run(p, snap=SNAP, rows=rows)
        check("(e) '%s' -> kho, 0 luot MES lay so" % q, is_kho(res))
        out = H.respond(p, res[0])["data"] if is_kho(res) else []
        got = [(r.get("lineCode"), r.get("avgTactTime")) for r in out]
        check("(e) '%s' avgTactTime tu kho 70/4, L2 None, None cuoi %r" % (q, got),
              got == [("L1", 17.5), ("L2", None)])
        check("(e) kho doc ma goc FAC01 ($1)", res[3] and res[3][0][0] == "FAC01")
    notes = res[4]
    vi = notes[0][0] if notes else ""
    check("(e) ghi chu noi ro dinh nghia tact %r" % vi, "số lệnh có tact time" in vi and "không có tact time" not in vi)
    p = H.splan("prod.stat.line", "line", extra={"tactTimeMin": 30})
    check("(e) loc theo tact (filters tactTimeMin) -> API", is_api(H.run(p, snap=SNAP, rows=rows)))
    p = H.splan("prod.stat.line", "line")
    p["having"] = {"avgTactTime": {">": 20}}
    check("(e) loc having avgTactTime -> API", is_api(H.run(p, snap=SNAP, rows=rows)))
    # Kho chua dung lai B09d4b: SQL_PO_RANGE bao thieu cot -> API, khong vo
    goc = H.KHO.run

    async def thieu_cot(*queries):
        for sql, _a in queries:
            if sql == dw_reader.SQL_PO_RANGE:
                H.KHO.calls.append((sql, _a))
                raise dw_reader.DwUnavailable('UndefinedColumnError: column "tact_sum" does not exist')
        return await goc(*queries)
    dw_reader._run = thieu_cot
    try:
        res = H.run(H.splan("prod.stat.line", "line"), snap=SNAP, rows=rows)
        check("(e) kho thieu cot -> API (1 luot MES), khong vo %r" % (type(res[0]).__name__,),
              isinstance(res[0], list) and len(res[2]) == 1 and all("poCount" not in r for r in res[0]))
    finally:
        dw_reader._run = H.KHO.run


# ---------------------------------------------------------------- (f) dot bien
def load_mutant(name, pairs):
    src = open(PLANNER_PY, encoding="utf-8").read()
    for a, b in pairs:
        check("(f) dot bien %s: tim thay %r" % (name, a[:60]), a in src)
        src = src.replace(a, b)
    tmp = tempfile.mkdtemp(prefix="b09d4b_dotbien_")
    try:
        path = os.path.join(tmp, "planner_b09d4b_%s.py" % name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(src)
        spec = importlib.util.spec_from_file_location("app.planner.planner_b09d4b_%s" % name, path)
        mod = importlib.util.module_from_spec(spec)
        mod.__package__ = "app.planner"
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        return mod.Planner
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def case_mutants():
    global fails, total
    muts = (
        # chia so lenh (po_count) thay so lenh co tact
        ("chia_po_count", [('avg_tact = v["sumTactTime"] / v["__tactCount"] if v["__tactCount"] else None',
                            'avg_tact = v["sumTactTime"] / v["orderCount"] if v["orderCount"] else None'),
                           ('avg_tact = v["sumTactTime"] / cnt if cnt else None',
                            'avg_tact = v["sumTactTime"] / v["__orderCount"] if v["__orderCount"] else None')]),
        # trung binh cua trung binh: moi dong kho dem la 1
        ("tb_cua_tb", [("            return (s, int(c))", "            return (s / c, 1)")]),
        # lenh API khong tact tinh 0 va van vao mau (cong thuc cu)
        ("khong_tact_tinh_0", [("                return (t, 1) if t is not None else (0.0, 0)",
                                "                return (t, 1) if t is not None else (0.0, 1)")]),
    )
    for name, pairs in muts:
        P = load_mutant(name, pairs)
        f0, t0 = fails, total
        with contextlib.redirect_stdout(io.StringIO()):
            n = case_planner(P, "  [dot bien %s]" % name)
        # loi cua ban dot bien la mong doi: tra lai bo dem, chi ghi mot ca "bo kiem do"
        fails, total = f0, t0
        check("(f) dot bien %s -> (c) phai do (%d loi)" % (name, n), n > 0)


def main():
    mes_gateway.request = H.MES.request
    dw_reader._run = H.KHO.run
    try:
        H.env()
        for fn in (case_sql, case_po_range, case_planner, case_topn, case_adapter):
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                check("%s nem loi %r" % (fn.__name__, e), False)
        try:
            case_mutants()
        except Exception as e:  # noqa: BLE001
            check("case_mutants nem loi %r" % (e,), False)
    finally:
        mes_gateway.request = H.REAL["request"]
        dw_reader._run = H.REAL["_run"]
        for k, v in H.SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("%d/%d ca dung" % (total - fails, total))
    if fails:
        print("HONG — %d loi" % fails)
        sys.exit(1)
    print("DAT — 0 loi")


if __name__ == "__main__":
    logging.basicConfig(level=logging.CRITICAL)
    main()
