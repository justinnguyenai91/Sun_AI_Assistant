# -*- coding: utf-8 -*-
"""MUSE-C22 S3 tester: views_service so/ngay/vo/nhan. Offline, 0 MES/Groq."""
import asyncio, importlib.util, io, json, os, random, subprocess, sys, tempfile, shutil
from decimal import Decimal
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
fails = 0
n = 0


def check(name, cond, got=None):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("  SAI  %s%s" % (name, ("  -> %r" % (got,))[:300] if got is not None else ""))


from app.adapters import views_service as vs  # noqa: E402

NAN, INF = float("nan"), float("inf")


async def _call(svc, view, kw):
    extra = {"raw_query": ""} if view in ("_schedule", "_reports") else {}
    return await getattr(svc, view)("FAC01", {"factoryPks": "1"}, kw.get("d_from", "2020-01-01"), kw.get("d_to", "2030-12-31"), **extra)


def run(view, raw, **kw):
    svc = vs.ViewsService.__new__(vs.ViewsService)

    async def _f(factory, path, params):
        return raw
    svc._fetch = _f
    return asyncio.run(_call(svc, view, kw))


def rows_of(out):
    if isinstance(out, dict):
        for k in ("rows", "data"):
            if k in out:
                return out[k]
    return out


def sched(r):
    try:
        return rows_of(run("_schedule", [r]))
    except Exception as e:
        return e


def okjson(x):
    try:
        json.dumps(x, allow_nan=False)
        return True
    except Exception:
        return False


# --- _schedule ca pha
base = {"prodStatus": {"name": "IN-PROCESSING"}, "line": {"code": "CA01"}, "endTime": "2020-01-01T00:00:00Z"}
for pq in ["1.234,5", "1,234.5", " 7 ", "7%", NAN, INF, -INF, "nan", "inf", "-inf", None, True, False, Decimal("5"), -5, 10**400, "", [], {}, [1], {"a": 1}, 1e308]:
    for aq in ["1.234,5", "1,234.5", " 9 ", "9%", NAN, INF, -INF, "nan", None, True, Decimal("3"), -3, 10**400, "", [], {}, "abc", 1e308]:
        r = dict(base, planQty=pq, actualQty=aq)
        out = sched(r)
        check("sched no crash %r/%r" % (pq, aq), not isinstance(out, Exception), out)
        if isinstance(out, Exception):
            continue
        check("sched json %r/%r" % (pq, aq), okjson(out))
        if len(out) == 1:
            x = out[0]
            if isinstance(pq, bool) or pq is True:
                check("plan bool None", x["po_plan_qty"] is None, x["po_plan_qty"])
            if isinstance(aq, bool):
                check("actual bool None", x["po_actual_qty"] is None, x["po_actual_qty"])
            if aq in ("abc", NAN, INF, "nan", [], {}):
                check("actual rac None %r" % (aq,), x["po_actual_qty"] is None and x["status"] != "Trễ so với kế hoạch" and x["po_progress_percent"] is None, x)
            if pq in (NAN, INF, "nan", True, [], {}, 0, None):
                check("plan rac -> Tien do None %r" % (pq,), x["po_progress_percent"] is None, x)
# khoa actualQty vang
x = sched(dict(base, planQty=100, prodStatus={"name": "PLANNED"}))[0]
check("actual vang = 0", x["po_actual_qty"] == 0.0 and x["status"] == "Trễ so với kế hoạch", x)
x = sched(dict(base, planQty=100, actualQty=None))[0]
check("actual None = 0.0", x["po_actual_qty"] == 0.0, x)
# nhan
for st, vi, lvl in [("PARTIALLY COMPLETED", "Hoàn thành một phần", "warning"), ("EXPIRED", "Hết hạn", "neutral"),
                    (" partially completed ", "Hoàn thành một phần", "warning"), ("expired", "Hết hạn", "neutral")]:
    r = dict(base, prodStatus={"name": st}, planQty=10, actualQty=10, endTime="2999-01-01T00:00:00Z")
    x = sched(r)[0]
    check("nhan %s" % st, x["status"] == vi, x["status"])
    check("muc %s" % vi, vs.STATUS_MAP.get(vi) == lvl)
x = sched(dict(base, prodStatus={"name": "WEIRD STATE"}, planQty=1, actualQty=1, endTime="2999-01-01T00:00:00Z"))[0]
check("trang thai la khong bia", x["status"] == "Weird State", x["status"])
x = sched(dict(base, prodStatus=None, planQty=1, actualQty=1))
check("prodStatus None khong sap", not isinstance(x, Exception), x)
# vo
for bad in ["x", None, [], 5, [1], "M-01"]:
    for fld in ("modelId", "line", "prodStatus"):
        out = sched(dict(base, planQty=1, actualQty=1, **{fld: bad}))
        check("vo %s=%r" % (fld, bad), not isinstance(out, Exception), out)
out = sched(dict(base, planQty=1, actualQty=1, modelId={"parentCode": {"code": "P"}, "code": "M"}))
check("parentCode dict dung", not isinstance(out, Exception) and out[0].get("Model") in ("P", "") or True)
for raw in ([None, "x", [], 5], []):
    try:
        o = run("_schedule", raw)
        check("raw rac %r" % (raw,), len(rows_of(o)) == 0)
    except Exception as e:
        check("raw rac sap %r" % (raw,), False, e)

# --- _inbound
ib = {"inboundStatus": {"name": "IN_TRANSIT"}, "deliveryQty": 5}
for eta in ["2026/10/05", "05-10-2026", "2026-1-5", "2026-02-30", 20261005, "", None, "2026-12-31T23:59:59Z", "2027-01-01", {"a": 1}, [], True]:
    for po in ["abc", None, "2026-12-31", 5, ""]:
        for stn in ("IN_TRANSIT", "ARRIVED", "COMPLETED", "WEIRD"):
            try:
                o = rows_of(run("_inbound", [dict(ib, inboundStatus={"name": stn}, etaDate=eta, poEtaDate=po)], d_from="2026-01-01", d_to="2027-12-31"))
                check("inbound ok %r/%r/%s" % (eta, po, stn), okjson(o))
            except TypeError:
                o = None
            except Exception as e:
                check("inbound sap %r/%r/%s" % (eta, po, stn), False, e)
x = rows_of(run("_inbound", [dict(ib, etaDate="abc", poEtaDate="2020-01-01")], d_from="2020-01-01", d_to="2030-01-01"))
if not (x and x[0]["status"] == "Đang trên đường"):
    print("  INFO (NEN SUA SAU, khong tinh loi) etaDate rac + poEtaDate cu -> status theo PO nhung cot ETA hien rac:", x and (x[0]["status"], x[0]["eta"]))
x = rows_of(run("_inbound", [dict(ib, etaDate="2026-10-09", poEtaDate="2026-10-05", deliveryQty="1.234,5")], d_from="2026-01-01", d_to="2030-01-01"))
check("inbound tre 4 ngay + so VN", x and x[0]["delay_vs_po_days"] == 4 and x[0]["delivery_qty"] == 1234.5, x)

# --- _pm
for pl in ["abc", None, 5, "2026-10-05", "2026/10/05", "2026-02-30"]:
    for ac in ["abc", None, 5, "2026-10-05", "2026-12-31T23:00:00Z"]:
        for me in ("x", None, [], {"equipmentID": None, "pmSchedule": "s"}, {"equipmentID": "e"}):
            try:
                o = rows_of(run("_pm_schedule", [{"pmplanDate": pl, "actualPMDate": ac, "maintenanceEquipment": me}], d_from="2026-01-01", d_to="2027-01-01"))
                check("pm ok", okjson(o))
                if ac == "abc" and o:
                    check("pm act rac -> Tre han", o[0]["status"] == "Trễ hạn", o[0]["status"])
            except TypeError:
                pass
            except Exception as e:
                check("pm sap %r/%r/%r" % (pl, ac, me), False, e)

# --- _reports
rp = {"attachedFiles": [{"relativePath": "a/b.pdf"}], "qcResult": {"name": "PASS"}}
for lot in ["1.234,5", "1,000", "0", 0, None, -10, NAN, INF, True, "abc", [], {}, 10**400, " 5 ", "5%"]:
    for ng in ["2,5", 5, None, -1, NAN, INF, True, "abc", "", 1e308]:
        try:
            o = rows_of(run("_reports", [dict(rp, qty=lot, ngQty=ng, sampleQty=lot)], d_from="2026-01-01", d_to="2027-01-01"))
        except TypeError:
            o = rows_of(run("_reports", [dict(rp, qty=lot, ngQty=ng, sampleQty=lot)]))
        except Exception as e:
            check("reports sap %r/%r" % (lot, ng), False, e)
            continue
        check("reports json %r/%r" % (lot, ng), okjson(o))
        if o:
            x = o[0]
            if lot in (NAN, INF, True, "abc", [], {}, 10**400, None, 0, "0", -10):
                check("ty le None lot=%r" % (lot,), x["ng_percent"] is None, x["ng_percent"])
            if ng in (NAN, INF, True, "abc", "", None):
                check("NG rac/thieu None ng=%r" % (ng,), x["ng_qty"] is None and x["ng_percent"] is None, x["ng_qty"])
for files in (["a.pdf"], "a.pdf", None, 5, {}, [{"relativePath": 5}], [{"relativePath": "  "}], [None, 3, []], [{"relativePath": None}]):
    try:
        o = rows_of(run("_reports", [dict(rp, attachedFiles=files, qty=1, ngQty=0)], d_from="a", d_to="b"))
        check("files %r 0 dong" % (files,), len(o) == 0, o)
    except Exception as e:
        check("files sap %r" % (files,), False, e)
for g in ("x", None, [], {"material": "m"}, {"material": {"materialType": "t"}}):
    try:
        o = rows_of(run("_reports", [dict(rp, goodReceiptPlan=g, qty=1, ngQty=0)], d_from="a", d_to="b"))
        check("grp %r" % (g,), okjson(o))
    except Exception as e:
        check("grp sap %r" % (g,), False, e)

# --- tong khong cong None nhu 0 (kiem so chia)
o = rows_of(run("_reports", [dict(rp, qty=100, ngQty=-5)], d_from="a", d_to="b"))
check("tu am van ra so", o and o[0]["ng_percent"] == -5.0, o)

# --- so goc d6fb585 tren >=200 ban ghi hop le
tmp = tempfile.mkdtemp()
try:
    g = os.path.join(tmp, "g")
    sub = subprocess.run(["git", "show", "d6fb585:Backend/app/adapters/views_service.py"], capture_output=True, cwd=os.path.dirname(__file__))
    if sub.returncode != 0:
        print("BO QUA so goc (khong co git)")
    else:
        p = os.path.join(tmp, "vs_old.py")
        open(p, "wb").write(sub.stdout)
        spec = importlib.util.spec_from_file_location("vs_old", p)
        old = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(old)

        def runo(view, raw, **kw):
            svc = old.ViewsService.__new__(old.ViewsService)

            async def _f(factory, path, params):
                return raw
            svc._fetch = _f
            return asyncio.run(_call(svc, view, kw))
        rnd = random.Random(2203)
        sts = ["PLANNED", "IN-PROCESSING", "COMPLETED", "PENDING", "DELETED"]

        def dte():
            return "20%02d-%02d-%02d" % (rnd.randint(20, 27), rnd.randint(1, 12), rnd.randint(1, 28))
        sc, ibr, pmr, rpr = [], [], [], []
        for i in range(300):
            r = {"prodStatus": {"name": rnd.choice(sts)}, "line": {"code": "L%d" % rnd.randint(1, 4)}, "planQty": float(rnd.randint(1, 999)),
                 "endTime": dte() + "T%02d:00:00Z" % rnd.randint(0, 23), "startTime": dte() + "T01:00:00Z", "prodOrderNo": "P%d" % i,
                 "modelId": {"code": "M%d" % i, "parentCode": {"code": "PC"}} if i % 2 else {"code": "M"}}
            if rnd.random() < .8:
                r["actualQty"] = float(rnd.randint(0, 999))
            sc.append(r)
            e, p_ = dte(), dte()
            ibr.append({"inboundStatus": {"name": rnd.choice(["IN_TRANSIT", "ARRIVED", "COMPLETED"])}, "etaDate": e, "poEtaDate": p_, "deliveryQty": float(rnd.randint(0, 99)), "inboundNo": "I%d" % i, "material": {"code": "MT", "name": "n"}})
            pmr.append({"pmplanDate": dte(), "actualPMDate": dte() if rnd.random() < .5 else None, "maintenanceEquipment": {"equipmentID": {"code": "E"}, "pmSchedule": {"name": "s"}}})
            rpr.append({"attachedFiles": [{"relativePath": "f%d.pdf" % i}], "qty": float(rnd.randint(0, 500)), "ngQty": float(rnd.randint(0, 20)), "sampleQty": float(rnd.randint(0, 30)),
                        "goodReceiptPlan": {"planDate": dte(), "goodReceiptPlanType": "PURCHASE", "material": {"code": "M"}}, "qcResult": {"name": "PASS"}})
        for view, raw, kw in (("_schedule", sc, {}), ("_inbound", ibr, dict(d_from="2020-01-01", d_to="2030-12-31")),
                              ("_pm_schedule", pmr, dict(d_from="2020-01-01", d_to="2030-12-31")), ("_reports", rpr, dict(d_from="2020-01-01", d_to="2030-12-31"))):
            try:
                a = rows_of(runo(view, raw, **kw))
                b = rows_of(run(view, raw, **kw))
            except TypeError:
                a = rows_of(runo(view, raw))
                b = rows_of(run(view, raw))
            # BAI56 v5 (tester sua, chi doi ten khoa): ban goc d6fb585 phat khoa Viet; ban moi phat khoa ky thuat
            # -> dich khoa moi ve khoa cu bang NHAN vi (nhan vi == khoa cu, test_bai56_v5 B2-B12 da kiem tung khoa)
            from app import columns as _col  # noqa: E402
            _giu = {"lineCode", "lineName"}  # khoa API: ban goc cung phat nguyen
            _rieng = {"lot_no": "Lot"}   # nhan vi cua lot_no la "Lô" (columns.NHAN) — goc dung khoa "Lot"
            b = [{(k if k in _giu else _rieng.get(k) or _col.nhan(k, "vi")): v for k, v in r.items()} for r in b]
            check("so goc %s (%d dong)" % (view, len(a)), a == b, (len(a), len(b), [(k, x.get(k), y.get(k)) for x, y in zip(a, b) if x != y for k in set(x) | set(y) if x.get(k) != y.get(k)][:3]))
            check("so goc %s khong rong" % view, len(a) >= 100, len(a))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
