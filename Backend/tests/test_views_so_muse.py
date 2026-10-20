# -*- coding: utf-8 -*-
"""MUSE-C22 - views_service doc so/ngay/vo bang luat chung (chi_so.so)."""
import asyncio
import io
import json
import os
import random
import subprocess
import sys
from decimal import Decimal
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
fails = 0
n_ca = 0
def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("  SAI  %s%s" % (name, (("  -> %r" % (got,))[:300] if got is not None else "")))
from app.adapters import views_service as vs  # noqa: E402
_so = vs._so
_ngay = vs._ngay
_dict = vs._dict
_chia = vs._chia_duoc
_hh = vs._huu_han
check("_so None -> None", _so(None) is None)
check("_so None thieu 0.0", _so(None, 0.0) == 0.0)
check("_so '' -> None", _so("") is None)
check("_so '' thieu 0.0", _so("", 0.0) == 0.0)
check("_so '  ' -> None", _so("  ") is None)
check("_so '  ' thieu 0.0", _so("  ", 0.0) == 0.0)
for _s, _v in (("1,234", 1234.0), ("1.234,5", 1234.5), ("95,5", 95.5), ("1.200", 1.2), ("12.5", 12.5), ("-3", -3.0), ("1,200", 1200.0), ("600", 600.0), ("1,000", 1000.0), ("2,5", 2.5)):
    check("_so %r -> %r" % (_s, _v), _so(_s) == _v, _so(_s))
check("_so 7 -> 7.0", _so(7) == 7.0)
check("_so Decimal 2.5", _so(Decimal("2.5")) == 2.5)
for _bad in ("abc", "nan", "inf", "-inf", "NaN", "INF", float("nan"), float("inf"), float("-inf"), True, False, 10**400, {}, {"a": 1}, [1], "1,2,3,45"):
    check("_so %r -> None" % (_bad,), _so(_bad) is None, _so(_bad))
check("_so 'nan' thieu 0 van None", _so("nan", 0.0) is None, _so("nan", 0.0))
check("_so True thieu 0 van None", _so(True, 0.0) is None, _so(True, 0.0))
check("_chia 1/2", _chia(1, 2) is True)
check("_chia mau 0", _chia(1, 0) is False)
check("_chia mau am", _chia(1, -2) is False)
check("_chia None", _chia(None, 2) is False and _chia(1, None) is False)
check("_chia 1e308/1e-300 vo han", _chia(1e308, 1e-300) is False)
check("_hh 1.5", _hh(1.5) == 1.5)
check("_hh inf -> None", _hh(float("inf")) is None)
check("_hh nan -> None", _hh(float("nan")) is None)
check("_ngay hop le", _ngay("2026-10-05") == "2026-10-05")
check("_ngay '2026/10/05' -> None", _ngay("2026/10/05") is None)
check("_ngay '05-10-2026' -> None", _ngay("05-10-2026") is None)
check("_ngay '2026-1-5' -> None", _ngay("2026-1-5") is None)
check("_ngay '2026-02-30' -> None", _ngay("2026-02-30") is None)
check("_ngay int -> None", _ngay(20261005) is None)
check("_ngay '' -> None", _ngay("") is None)
check("_ngay 'abc' -> None", _ngay("abc") is None)
check("_ngay None -> None", _ngay(None) is None)
check("_dict dict", _dict({"a": 1}) == {"a": 1})
for _bad in ("x", None, [1], 5):
    check("_dict %r -> {}" % (_bad,), _dict(_bad) == {}, _dict(_bad))
check("khong con _f", not hasattr(vs, "_f"))
def run_view(coro):
    try:
        return asyncio.run(coro)
    except Exception as e:
        check("view khong vang", False, "%s: %s" % (type(e).__name__, str(e)[:120]))
        raise SystemExit(1)
def mk_sched(raw, q=""):
    svc = vs.ViewsService.__new__(vs.ViewsService)
    async def _f(*a, **k):
        return raw
    svc._fetch = _f
    return run_view(svc._schedule("TMS", {"factoryCode": "F", "factoryPks": "F-6"}, "2026-10-01", "2026-10-31", q))
def mk_inbound(raw):
    svc = vs.ViewsService.__new__(vs.ViewsService)
    async def _f(*a, **k):
        return raw
    svc._fetch = _f
    return run_view(svc._inbound("TMS", {"factoryCode": "F", "factoryPks": "F-6"}, "2026-10-01", "2026-10-31"))
def mk_pm(raw):
    svc = vs.ViewsService.__new__(vs.ViewsService)
    async def _f(*a, **k):
        return raw
    svc._fetch = _f
    return run_view(svc._pm_schedule("TMS", {"factoryCode": "F", "factoryPks": "F-6"}, "2026-10-01", "2026-10-31"))
def mk_rep(raw, q=""):
    svc = vs.ViewsService.__new__(vs.ViewsService)
    async def _f(*a, **k):
        return raw
    svc._fetch = _f
    return run_view(svc._reports("TMS", {"factoryCode": "F", "factoryPks": "F-6"}, "2026-10-01", "2026-10-31", q))
def js_ok(rows, tag):
    try:
        json.dumps(rows, allow_nan=False)
        check(tag + " json allow_nan=False", True)
    except ValueError as e:
        check(tag + " json allow_nan=False", False, str(e)[:100])
def sched_row(**kw):
    r = {"prodStatus": {"name": "IN-PROCESSING"}, "line": {"code": "CA01"}, "planQty": 1200, "actualQty": 600, "endTime": "2099-10-06T00:00:00Z"}
    r.update(kw)
    return r
rows = mk_sched([sched_row(planQty="1,200", actualQty="600")])
check("sched 1200/600 ke hoach", rows[0]["K\u1ebf ho\u1ea1ch"] == 1200, rows[0]["K\u1ebf ho\u1ea1ch"])
check("sched 1200/600 thuc te", rows[0]["Th\u1ef1c t\u1ebf"] == 600, rows[0]["Th\u1ef1c t\u1ebf"])
check("sched 1200/600 tien do", rows[0]["Ti\u1ebfn \u0111\u1ed9 %"] == 50.0, rows[0]["Ti\u1ebfn \u0111\u1ed9 %"])
js_ok(rows, "sched chuoi")
rows = mk_sched([sched_row(planQty=1200, actualQty="1,234", endTime="2020-10-06T00:00:00Z")])
check("sched tai hien thuc te", rows[0]["Th\u1ef1c t\u1ebf"] == 1234, rows[0]["Th\u1ef1c t\u1ebf"])
check("sched tai hien tien do", rows[0]["Ti\u1ebfn \u0111\u1ed9 %"] == 102.8, rows[0]["Ti\u1ebfn \u0111\u1ed9 %"])
check("sched tai hien khong tre", rows[0]["T\u00ecnh tr\u1ea1ng"] == "\u0110ang ch\u1ea1y", rows[0]["T\u00ecnh tr\u1ea1ng"])
rows = mk_sched([sched_row(planQty=None, actualQty=5)])
check("sched plan None -> None", rows[0]["K\u1ebf ho\u1ea1ch"] is None, rows[0]["K\u1ebf ho\u1ea1ch"])
check("sched plan None tien do None", rows[0]["Ti\u1ebfn \u0111\u1ed9 %"] is None)
rows = mk_sched([sched_row(planQty=0, actualQty=5)])
check("sched plan 0 tien do None", rows[0]["Ti\u1ebfn \u0111\u1ed9 %"] is None)
rows = mk_sched([sched_row(planQty=-100, actualQty=50, endTime="2099-01-01T00:00:00Z")])
check("sched plan -100 tien do None", rows[0]["Ti\u1ebfn \u0111\u1ed9 %"] is None)
rows = mk_sched([sched_row(planQty=100, actualQty=-5)])
check("sched actual -5 tien do -5.0", rows[0]["Ti\u1ebfn \u0111\u1ed9 %"] == -5.0, rows[0]["Ti\u1ebfn \u0111\u1ed9 %"])
rows = mk_sched([sched_row(planQty=100, actualQty="abc", endTime="2020-01-01T00:00:00Z")])
check("sched actual rac -> None", rows[0]["Th\u1ef1c t\u1ebf"] is None, rows[0]["Th\u1ef1c t\u1ebf"])
check("sched actual rac khong tre", rows[0]["T\u00ecnh tr\u1ea1ng"] != "Tr\u1ec5 so v\u1edbi k\u1ebf ho\u1ea1ch", rows[0]["T\u00ecnh tr\u1ea1ng"])
r_noact = {"prodStatus": {"name": "PLANNED"}, "line": {"code": "CA01"}, "planQty": 100, "endTime": "2020-01-01T00:00:00Z"}
rows = mk_sched([dict(r_noact)])
check("sched actual vang khoa -> 0.0", rows[0]["Th\u1ef1c t\u1ebf"] == 0.0, rows[0]["Th\u1ef1c t\u1ebf"])
check("sched actual vang tien do 0.0", rows[0]["Ti\u1ebfn \u0111\u1ed9 %"] == 0.0, rows[0]["Ti\u1ebfn \u0111\u1ed9 %"])
check("sched actual vang van tre", rows[0]["T\u00ecnh tr\u1ea1ng"] == "Tr\u1ec5 so v\u1edbi k\u1ebf ho\u1ea1ch", rows[0]["T\u00ecnh tr\u1ea1ng"])
rows = mk_sched([sched_row(planQty=1e-300, actualQty=1e308)])
check("sched tran so tien do None", rows[0]["Ti\u1ebfn \u0111\u1ed9 %"] is None, rows[0]["Ti\u1ebfn \u0111\u1ed9 %"])
js_ok(rows, "sched tran so")
rows = mk_sched([sched_row(planQty="nan", actualQty=5)])
check("sched plan nan -> None", rows[0]["K\u1ebf ho\u1ea1ch"] is None, rows[0]["K\u1ebf ho\u1ea1ch"])
rows = mk_sched([sched_row(planQty=100, actualQty="nan")])
check("sched actual nan -> None", rows[0]["Th\u1ef1c t\u1ebf"] is None, rows[0]["Th\u1ef1c t\u1ebf"])
js_ok(rows, "sched nan")
rows = mk_sched([sched_row(planQty=True, actualQty=1)])
check("sched plan True -> None", rows[0]["K\u1ebf ho\u1ea1ch"] is None)
rows = mk_sched([sched_row(prodStatus={"name": "PARTIALLY COMPLETED"}, endTime="2099-01-01T00:00:00Z")])
check("sched PARTIALLY nhan Viet", rows[0]["T\u00ecnh tr\u1ea1ng"] == "Ho\u00e0n th\u00e0nh m\u1ed9t ph\u1ea7n", rows[0]["T\u00ecnh tr\u1ea1ng"])
rows = mk_sched([sched_row(prodStatus={"name": "EXPIRED"}, endTime="2099-01-01T00:00:00Z")])
check("sched EXPIRED nhan Viet", rows[0]["T\u00ecnh tr\u1ea1ng"] == "H\u1ebft h\u1ea1n", rows[0]["T\u00ecnh tr\u1ea1ng"])
rows = mk_sched([sched_row(prodStatus={"name": " completed "}, endTime="2099-01-01T00:00:00Z")])
check("sched completed strip -> Hoan thanh", rows[0]["T\u00ecnh tr\u1ea1ng"] == "Ho\u00e0n th\u00e0nh", rows[0]["T\u00ecnh tr\u1ea1ng"])
for _mid in ("M-01", None, []):
    _rr = mk_sched([sched_row(modelId=_mid)])
    check("sched modelId %r Model ''" % (_mid,), _rr[0]["Model"] == "", _rr[0]["Model"])
check("nhan PARTIALLY trong bang", vs._PO_STATUS_VI.get("PARTIALLY COMPLETED") == "Ho\u00e0n th\u00e0nh m\u1ed9t ph\u1ea7n")
check("nhan EXPIRED trong bang", vs._PO_STATUS_VI.get("EXPIRED") == "H\u1ebft h\u1ea1n")
check("mau PARTIALLY", vs.STATUS_MAP.get("Ho\u00e0n th\u00e0nh m\u1ed9t ph\u1ea7n") == "warning")
check("mau EXPIRED", vs.STATUS_MAP.get("H\u1ebft h\u1ea1n") == "neutral")
rows = mk_sched([None, "x", [], sched_row(planQty=10, actualQty=5)])
check("sched bo dong rac", len(rows) == 1, len(rows))
def ib_row(**kw):
    r = {"inboundStatus": {"name": "IN_TRANSIT"}, "etaDate": "2026-10-05", "deliveryQty": 10}
    r.update(kw)
    return r
for _be in ("2026/10/05", "05-10-2026", "2026-1-5", "2026-02-30", 20261005, ""):
    _rr = mk_inbound([ib_row(etaDate=_be)])
    check("inbound eta %r IN_TRANSIT" % (_be,), len(_rr) == 1 and _rr[0]["T\u00ecnh tr\u1ea1ng"] == "\u0110ang tr\u00ean \u0111\u01b0\u1eddng", [x.get("T\u00ecnh tr\u1ea1ng") for x in _rr])
    _rr2 = mk_inbound([ib_row(etaDate=_be, inboundStatus={"name": "ARRIVED"})])
    check("inbound eta %r ARRIVED bo" % (_be,), _rr2 == [], _rr2)
js_ok(mk_inbound([ib_row(etaDate="2026/10/05")]), "inbound eta xau")
_rr = mk_inbound([ib_row(etaDate="2026-10-05", poEtaDate="abc")])
check("inbound po abc khong vang", len(_rr) == 1, len(_rr))
check("inbound po abc cham None", _rr[0]["Ch\u1eadm so v\u1edbi PO (ng\u00e0y)"] is None)
_rr = mk_inbound([ib_row(etaDate="2026-10-05", poEtaDate="2026-10-01")])
check("inbound cham 4 ngay", _rr[0]["Ch\u1eadm so v\u1edbi PO (ng\u00e0y)"] == 4, _rr[0]["Ch\u1eadm so v\u1edbi PO (ng\u00e0y)"])
_rr = mk_inbound([ib_row(deliveryQty="1,234")])
check("inbound 1234 -> 1234", _rr[0]["S\u1ed1 l\u01b0\u1ee3ng"] == 1234, _rr[0]["S\u1ed1 l\u01b0\u1ee3ng"])
_rr = mk_inbound([ib_row(deliveryQty="nan")])
check("inbound nan -> None", _rr[0]["S\u1ed1 l\u01b0\u1ee3ng"] is None)
js_ok(_rr, "inbound nan")
_rr = mk_inbound([ib_row(deliveryQty=None)])
check("inbound None -> None", _rr[0]["S\u1ed1 l\u01b0\u1ee3ng"] is None)
_rr = mk_inbound([None, "x", [], ib_row()])
check("inbound bo dong rac", len(_rr) == 1, len(_rr))
def pm_row(**kw):
    r = {"pmplanDate": "2026-10-05", "actualPMDate": "2026-10-04", "maintenanceEquipment": {"equipmentID": {"code": "M1"}, "pmSchedule": {"pmType": {"name": "T"}}}}
    r.update(kw)
    return r
_rr = mk_pm([pm_row(pmplanDate="abc", actualPMDate="2026-10-05")])
check("pm plan abc -> Tre han", _rr[0]["T\u00ecnh tr\u1ea1ng"] == "Tr\u1ec5 h\u1ea1n", _rr[0]["T\u00ecnh tr\u1ea1ng"])
_rr = mk_pm([pm_row(pmplanDate="2026-10-05", actualPMDate="abc")])
check("pm act abc -> Tre han", _rr[0]["T\u00ecnh tr\u1ea1ng"] == "Tr\u1ec5 h\u1ea1n", _rr[0]["T\u00ecnh tr\u1ea1ng"])
_rr = mk_pm([pm_row(pmplanDate="2026-10-05", actualPMDate="2026-10-04")])
check("pm som -> Dung han", _rr[0]["T\u00ecnh tr\u1ea1ng"] == "\u0110\u00fang h\u1ea1n", _rr[0]["T\u00ecnh tr\u1ea1ng"])
_rr = mk_pm([{"pmplanDate": "2020-01-01", "maintenanceEquipment": {"equipmentID": {"code": "M1"}, "pmSchedule": {}}}])
check("pm qua han chua lam", _rr[0]["T\u00ecnh tr\u1ea1ng"] == "Qu\u00e1 h\u1ea1n ch\u01b0a l\u00e0m", _rr[0]["T\u00ecnh tr\u1ea1ng"])
_rr = mk_pm([pm_row(maintenanceEquipment="x")])
check("pm me x khong vang", len(_rr) == 1, len(_rr))
_rr = mk_pm([{"pmplanDate": "2026-10-05", "maintenanceEquipment": {"pmSchedule": {}}}])
check("pm eq vang khong vang", len(_rr) == 1, len(_rr))
_rr = mk_pm([None, "x", [], pm_row()])
check("pm bo dong rac", len(_rr) == 1, len(_rr))
def rep_row(**kw):
    r = {"qty": 1000, "ngQty": 5, "sampleQty": 10, "goodReceiptPlan": {"goodReceiptPlanType": "PURCHASE", "material": {"code": "M", "materialType": {"name": "X"}}}, "attachedFiles": [{"relativePath": "a/b.pdf"}]}
    r.update(kw)
    return r
_rr = mk_rep([rep_row(qty="1,000", ngQty=5)])
check("rep 1000 -> 1000", _rr[0]["SL l\u00f4"] == 1000, _rr[0]["SL l\u00f4"])
check("rep ty le 0.5", _rr[0]["T\u1ef7 l\u1ec7 NG %"] == 0.5, _rr[0]["T\u1ef7 l\u1ec7 NG %"])
_rr = mk_rep([rep_row(qty=1000, ngQty="2,5")])
check("rep ng 2,5 -> 2.5", _rr[0]["NG"] == 2.5, _rr[0]["NG"])
_rr = mk_rep([rep_row(qty=-10, ngQty=5)])
check("rep lot -10 ty le None", _rr[0]["T\u1ef7 l\u1ec7 NG %"] is None)
_rr = mk_rep([rep_row(qty=0, ngQty=5)])
check("rep lot 0 ty le None", _rr[0]["T\u1ef7 l\u1ec7 NG %"] is None)
_rr = mk_rep([rep_row(qty=None, ngQty=5)])
check("rep lot None ty le None", _rr[0]["T\u1ef7 l\u1ec7 NG %"] is None)
_rr = mk_rep([rep_row(qty=1000, ngQty=None)])
check("rep ng None -> None", _rr[0]["NG"] is None)
check("rep ng None ty le None", _rr[0]["T\u1ef7 l\u1ec7 NG %"] is None)
js_ok(_rr, "rep ng None")
for _bf in (["a.pdf"], "a.pdf", None, [{"relativePath": 5}], [{"relativePath": "  "}], ["x", 5, None]):
    _rr = mk_rep([rep_row(attachedFiles=_bf)])
    check("rep files %r -> 0 dong" % (_bf,), _rr == [], _rr)
_rr = mk_rep([rep_row(goodReceiptPlan="x")])
check("rep grp x khong vang", len(_rr) == 1, len(_rr))
_rr = mk_rep([None, "x", [], rep_row()])
check("rep bo dong rac", len(_rr) == 1, len(_rr))
js_ok(mk_rep([rep_row(qty="nan", ngQty=5)]), "rep nan")
old = None
try:
    _src = subprocess.run(["git", "show", "077b2e3:Backend/app/adapters/views_service.py"], capture_output=True, text=True, timeout=30, cwd=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")).stdout
    if _src and "def _schedule" in _src:
        import types
        old = types.ModuleType("views_cu")
        exec(compile(_src, "views_cu", "exec"), old.__dict__)
except Exception:
    old = None
if old is None:
    print("BO QUA so cu/moi")
else:
    _rnd = random.Random(20261020)
    _STS = ["PLANNED", "IN-PROCESSING", "COMPLETED", "PENDING", "DELETED"]
    _cpo, _cib, _cpm, _crp = [], [], [], []
    for _i in range(2000):
        _d = "2026-%02d-%02d" % (_rnd.randint(1, 12), _rnd.randint(1, 28))
        _po = {"prodStatus": {"name": _rnd.choice(_STS)}, "line": {"code": "L%02d" % _rnd.randint(1, 5)}, "process": {"name": "P"}, "planQty": round(_rnd.uniform(0, 5000), 1), "modelId": {"code": "M%d" % _i, "name": "N%d" % _i, "parentCode": {"code": "P%d" % _i, "name": "Q%d" % _i}}, "lotNo": "L%d" % _i, "startTime": _d + "T01:00:00Z", "endTime": _d + "T02:00:00Z", "prodOrderNo": "PO%d" % _i}
        if _rnd.random() < 0.8:
            _po["actualQty"] = round(_rnd.uniform(0, 5000), 1)
        _cpo.append(_po)
        _cib.append({"inboundStatus": {"name": _rnd.choice(["IN_TRANSIT", "ARRIVED"])}, "etaDate": _d, "poEtaDate": _d, "deliveryQty": round(_rnd.uniform(0, 1000), 1), "material": {"code": "M", "name": "N"}, "purchaseOrderDetail": {"material": {"code": "X", "name": "Y"}}, "partnerCode": {"code": "S"}, "inboundNo": "I%d" % _i, "inboundDocNo": "D%d" % _i})
        _cpm.append({"pmplanDate": _d, "actualPMDate": _d if _rnd.random() < 0.5 else "", "maintenanceEquipment": {"equipmentID": {"code": "E", "name": "N"}, "pmSchedule": {"pmType": {"name": "T"}, "pmCycle": {"name": "C"}}}, "pmNo": "PM%d" % _i})
        _crp.append({"qty": round(_rnd.uniform(0, 1000), 1), "ngQty": round(_rnd.uniform(0, 100), 1), "sampleQty": round(_rnd.uniform(0, 100), 1), "qcResult": {"name": "PASS"}, "action": {"name": "A"}, "productionDate": _d, "goodReceiptPlan": {"goodReceiptPlanType": "PURCHASE", "planDate": _d, "grNo": "G%d" % _i, "material": {"code": "M", "name": "N", "materialType": {"name": "X"}}}, "attachedFiles": [{"relativePath": "f/%d.pdf" % _i, "fileName": "%d.pdf" % _i, "contentType": "application/pdf"}]})
    def old_run(meth, raw, *a):
        _svc = old.ViewsService.__new__(old.ViewsService)
        async def _f(*aa, **k):
            return raw
        _svc._fetch = _f
        return asyncio.run(getattr(_svc, meth)(*a))
    def new_run(meth, raw, *a):
        _svc = vs.ViewsService.__new__(vs.ViewsService)
        async def _f(*aa, **k):
            return raw
        _svc._fetch = _f
        return asyncio.run(getattr(_svc, meth)(*a))
    _C = {"factoryCode": "F", "factoryPks": "F-6"}
    for _tag, _m, _raw, _a in (("sched", "_schedule", _cpo, ("TMS", _C, "2026-01-01", "2026-12-31", "")), ("inbound", "_inbound", _cib, ("TMS", _C, "2026-01-01", "2026-12-31")), ("pm", "_pm_schedule", _cpm, ("TMS", _C, "2026-01-01", "2026-12-31")), ("rep", "_reports", _crp, ("TMS", _C, "2026-01-01", "2026-12-31", ""))):
        _ro = old_run(_m, _raw, *_a)
        _rn = new_run(_m, _raw, *_a)
        check("cu==moi %s (%d dong)" % (_tag, len(_ro)), _ro == _rn, ([(i, o, n) for i, (o, n) in enumerate(zip(_ro, _rn)) if o != n][:1] or (len(_ro), len(_rn))))
    _has_snap = False
    for _d2 in (os.path.join(os.path.dirname(os.path.abspath(__file__)), "eval", "snapshots"), "/home/sun_agent/sun/Backend/tests/eval/snapshots"):
        if os.path.isdir(os.path.join(_d2, "TMS")):
            _has_snap = True
    if not _has_snap:
        print("BO QUA snapshot")
print("DAT \u2014 0 loi / %d ca" % n_ca if not fails else "HONG \u2014 %d loi / %d ca" % (fails, n_ca))
sys.exit(1 if fails else 0)
