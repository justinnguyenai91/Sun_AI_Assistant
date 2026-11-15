# -*- coding: utf-8 -*-
"""BAI 56 v5 — chay MOI view qua bang dieu phoi `execute` (views / supply / oee) voi `_fetch` / `_load` gia, roi tinh
nhan_dinh va co "bang san luong" (app.py: cot chi_so._SL co mat) cho tung view. In 1 dong JSON.

Doi so 1 = thu muc Backend can chay: cay hien tai, hoac ban truoc khi doi khoa (git archive 3fa43aae vao thu muc tam)
de test_bai56_v5 so bat bien. Chi dung API co o ca hai ban (execute, _view_stock_dw, _view_inout_dw, nhan_dinh).
0 Groq, 0 MES, 0 DB, 0 kho.
"""
import asyncio
import contextlib
import copy
import io
import json
import os
import random
import sys

def _moi_truong():
    """Chi khi chay thanh tien trinh rieng: test_bai56_v5 import tep nay (lay CA_GOP) thi khong doi env / sys.path."""
    backend = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else \
        os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
            "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "MES_FACTORY_DEFAULT_PARAMS"]:
        os.environ.pop(_k, None)
    os.environ.update({
        "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid", "EXTERNAL_API_TOKEN": "tok-bai56v5-dich-vu",
        "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid"}),
        "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false",
        "DATABASE_URL": "postgresql://b56v5:x@127.0.0.1:1/khong_co",
    })
    sys.path.insert(0, backend)

KY = ("2026-09-01", "2026-09-30")
# Nguong gia dinh cho moi chi so tuyet doi / ty le cua cac view nay: co nguong thi nhan_dinh CHAM -> bat bien so ca
# viec nhan cot (danh_gia.yaml `cot`) lan ket qua cham, khong chi "khong co gi".
NGUONG = {"thieu_vat_tu": {"max": 0}, "tien_do_po": {"min": 90}, "cham_po": {"max": 0}, "ng_iqc": {"max": 5},
          "pass_rate": {"min": 95}, "pm_hoan_thanh": {"min": 90}, "pm_dung_han": {"min": 90},
          "phut_dung": {"max": 30}, "so_lan_dung": {"max": 2}, "san_luong": {"min": 100}, "fulfillment": {"min": 95}}


def raw_views():
    rnd = random.Random(20261024)
    sts = ["PLANNED", "IN-PROCESSING", "COMPLETED", "PENDING", "DELETED"]
    po, ib, pm, rp = [], [], [], []
    for i in range(60):
        d = "2026-09-%02d" % rnd.randint(1, 28)
        x = {"prodStatus": {"name": rnd.choice(sts)}, "line": {"code": "L%02d" % rnd.randint(1, 4)},
             "process": {"name": "P"}, "planQty": round(rnd.uniform(0, 5000), 1),
             "modelId": {"code": "M%d" % i, "name": "N%d" % i, "parentCode": {"code": "P%d" % i, "name": "Q%d" % i}},
             "lotNo": "L%d" % i, "startTime": d + "T01:00:00Z", "endTime": d + "T02:00:00Z", "prodOrderNo": "PO%d" % i}
        if rnd.random() < 0.8:
            x["actualQty"] = round(rnd.uniform(0, 5000), 1)
        po.append(x)
        ib.append({"inboundStatus": {"name": rnd.choice(["IN_TRANSIT", "ARRIVED"])}, "etaDate": d, "poEtaDate": d,
                   "deliveryQty": round(rnd.uniform(0, 1000), 1), "material": {"code": "MV%d" % (i % 7), "name": "VT"},
                   "purchaseOrderDetail": {"material": {"code": "X", "name": "Y"}}, "partnerCode": {"code": "S"},
                   "inboundNo": "I%d" % i, "inboundDocNo": "D%d" % i})
        pm.append({"pmplanDate": d, "actualPMDate": d if rnd.random() < 0.5 else "",
                   "maintenanceEquipment": {"equipmentID": {"code": "E%d" % (i % 5), "name": "May %d" % (i % 5)},
                                            "pmSchedule": {"pmType": {"name": "T"}, "pmCycle": {"name": "C"}}},
                   "pmNo": "PM%d" % i})
        rp.append({"qty": round(rnd.uniform(1, 1000), 1), "ngQty": round(rnd.uniform(0, 100), 1),
                   "sampleQty": round(rnd.uniform(1, 100), 1), "qcResult": {"name": rnd.choice(["PASS", "FAIL"])},
                   "action": {"name": "A"}, "productionDate": d,
                   "goodReceiptPlan": {"goodReceiptPlanType": "PURCHASE", "planDate": d, "grNo": "G%d" % i,
                                       "material": {"code": "MR%d" % (i % 6), "name": "N", "materialType": {"name": "X"}}},
                   "attachedFiles": [{"relativePath": "f/%d.pdf" % i, "fileName": "%d.pdf" % i,
                                      "contentType": "application/pdf"}]})
    return {"schedule": po, "inbound": ib, "pm_schedule": pm, "reports": rp}


def _kho_ton(code, name, cur, start, gr, gi, closing, gap):
    return {"material": {"code": code, "name": name}, "currentQty": cur, "monthStartQty": start, "grToWH": gr,
            "exceptGR": 1.0, "adjustIncrease": 0.5, "giToLine": gi, "exceptGI": 0.0, "adjustDecrease": 0.25,
            "closingQty": closing, "gap": gap}


SUPPLY = {
    "/demand/detail/search-v2": [
        {"aprStatus": {"name": "APPROVED"}, "bom": {"parentCode": {"code": "FG1", "name": "TP 1"}}, "qty": 100},
        {"aprStatus": {"name": "APPROVED"}, "bom": {"parentCode": {"code": "FG2", "name": "TP 2"}}, "qty": 40},
        {"aprStatus": {"name": "DRAFT"}, "bom": {"parentCode": {"code": "FG3"}}, "qty": 999}],
    "/shipping/search-v2": [
        {"bom": {"parentCode": {"code": "FG1", "name": "TP 1"}}, "qty": 70},
        {"bom": {"parentCode": {"code": "FG2", "name": "TP 2"}}, "qty": 10}],
    "/bom/flatting-bom/search": [
        {"topCode": {"code": "FG1"}, "childCode": {"code": "M1", "name": "VT 1", "materialType": {"name": "RAW"}}, "standQty": 2},
        {"topCode": {"code": "FG1"}, "childCode": {"code": "M2", "name": "VT 2"}, "standQty": 0.5},
        {"topCode": {"code": "FG2"}, "childCode": {"code": "M1"}, "standQty": 1},
        {"topCode": {"code": "FG2"}, "childCode": {"code": "M3", "name": "VT 3"}, "standQty": 3}],
    "/stock-closing-report/search": [
        _kho_ton("M1", "VT 1", 50, 10, 5, 3, 13, 2), _kho_ton("M2", "VT 2", 80, 20, 0, 4, 16.5, 0),
        _kho_ton("FG1", "TP 1", 30, 5, 2, 1, 6, 0), _kho_ton("M4", "VT 4", 0, 0, 0, 0, 0, 0)],
    "/line-stock-report/search": [{"material": {"code": "M1", "name": "VT 1"}, "currentQty": 20},
                                  {"material": {"code": "M3", "name": "VT 3"}, "currentQty": 5}],
    "/supplier-stock-report/search": [{"material": {"code": "M3", "name": "VT 3"}, "currentQty": 7}],
    "/gr/purchase/search": [{"grStatus": {"name": "IN_PROGRESS"}, "material": {"code": "M3", "name": "VT 3"},
                             "planQty": 60, "actualQty": 20}],
    "/gr/production/search": [],
    "/inbound-delivery/search": [
        {"inboundStatus": {"name": "IN_TRANSIT"}, "material": {"code": "M3", "name": "VT 3"}, "deliveryQty": 30,
         "etaDate": "2026-09-10"},
        {"inboundStatus": {"name": "IN_TRANSIT"}, "material": {"code": "M1", "name": "VT 1"}, "deliveryQty": 50,
         "etaDate": "2026-12-01"}],
}
SUPPLY_PLAN = {
    "stock": ("stock", "tồn kho TMS tháng 9/2026"),
    "stock_line_ncc": ("stock", "tồn trên line và nhà cung cấp TMS tháng 9/2026"),
    "inout_api": ("stock", "nhập xuất tồn TMS tháng 9/2026"),
    "coverage": ("coverage", "vật tư tháng 9/2026 có đủ không"),
    "coverage_giao": ("coverage", "đủ hàng giao cho khách tháng 9/2026 không"),
    "demand": ("demand", "nhu cầu thành phẩm tháng 9/2026"),
}

# PR-SCOPE (KHOAN-BAI56-NO-CU-V1): scope comes from the frame only, never from raw. The 'giao cho khach'
# question matches exactly one pham_vi.nguon_nhu_cau value, giao_hang (API code 'shipping',
# ontology.yaml:1570-1577), so the planner passes this scope — without it coverage answers the approved
# demand question instead of the shipping question. The 'tren line va NCC' question matches 2 nguon_ton
# values, so the scope is empty per the _pham_vi rule (hieu_cau.py: take exactly one, drop when more than
# one matches), and stock_line_ncc carries no scope here. NOTE (KHOAN-BAI56-NO-CU-V2, type L): the empty
# scope makes the service return all 5 rows, including warehouse-only and empty rows the question did not
# ask for; no approved rule blesses that answer — see CAN-S2-TRA-LOI, do not re-pin B3/B4/B5 here.
SUPPLY_SCOPE = {"coverage_giao": {"nguon_nhu_cau": "shipping"}}


def du_lieu_oee():
    cal, pl, loss, scans, po, de = {}, {}, [], [], [], []
    for ln, w, qty, plan, dl, dq in (("L1", (480, 600), (300, 420), (320, 400), (30, 60), (2, 0)),
                                     ("L2", (450, 500), (100, 390), (200, 400), (0, 20), (5, 7))):
        pc = ln + "-P9"
        pl[pc] = ln
        for i, day in enumerate(("2026-08-01", "2026-08-02")):
            cal[(pc, day, "SHIFT 1")] = w[i]
            loss.append({"line": ln, "date": day, "shift": "SHIFT 1", "minutes": dl[i], "productive": True})
            scans.append({"line": ln, "date": day, "po": "", "qty": qty[i], "ideal_minutes": qty[i] * 1.0,
                          "no_tact_qty": 0.0})
            po.append({"line": ln, "date": day, "plan": plan[i]})
            de.append({"line": ln, "date": day, "qty": dq[i]})
    mc = [{"equipment": "E%d" % j, "equipment_name": "May %d" % j, "line": ln, "process": ln + "-P9",
           "shift": "SHIFT 1", "date": "2026-08-01", "minutes": 15.0 * (j + 1)} for j, ln in enumerate(("L1", "L2", "L1"))]
    return {"cal_proc": cal, "proc_line": pl, "line_loss": loss, "scans": scans, "po": po, "defects": de,
            "scan_rows": len(scans), "scan_truncated": False, "defect_truncated": False, "mc_loss": mc}


OEE_PLAN = {
    "oee_line": ("oee", ["line"], "OEE TMS theo line"),
    "oee_ngay": ("oee", ["line", "date"], "OEE TMS theo line theo ngày"),
    "loss_line": ("loss_line", ["line"], "loss time line TMS"),
    "loss_machine": ("loss_machine", ["equipment"], "loss time theo máy TMS"),
}


_INF = 1e308
_OEE_DU = {"work_minutes": 100, "loss_minutes": 10, "ideal_minutes": 50, "operating_minutes": 90, "actual_qty": 10,
           "defect_qty": 1}
# (ma ly do mong, chi so, rows) — >= 3 ca moi ma chi_so.gop phat ra duoc; "tong_khong_huu_han" du 8 phan
CA_GOP = [
    ("thieu_cot", "plan_attainment", [{"totalActualQty": 5, "totalPlanQty": 10}, {"totalActualQty": 3}]),
    ("thieu_cot", "defect", [{"x": 1}]),
    ("thieu_cot", "oa", [{"work_minutes": 100, "loss_minutes": 5}, {"work_minutes": 50, "loss_minutes": 1},
                         {"work_minutes": 10}]),
    ("chi_co_pct", "plan_attainment", [{"plan_attainment_percent": 90}, {"plan_attainment_percent": 80}]),
    ("chi_co_pct", "oee", [{"oee_pct": 80}, {"oee_pct": 70}]),
    ("chi_co_pct", "defect", [{"line": "L1", "defect_percent": 1.5}]),
    ("khong_doc_so", "plan_attainment", [{"totalActualQty": "abc", "totalPlanQty": 1}]),
    ("khong_doc_so", "defect", [{"totalDefectQty": 1, "totalActualQty": 5}, {"totalDefectQty": "x1", "totalActualQty": 5}]),
    ("khong_doc_so", "oa", [{"work_minutes": 100, "loss_minutes": [1, 2]}]),
    ("am", "plan_attainment", [{"totalActualQty": -5, "totalPlanQty": 10}]),
    ("am", "yield", [{"totalActualQty": 10, "totalDefectQty": 1}, {"totalActualQty": 10, "totalDefectQty": -2.5}]),
    ("am", "op", [{"ideal_minutes": 10, "operating_minutes": -7.25}]),
    ("tong_khong_huu_han", "plan_attainment", [{"totalActualQty": _INF, "totalPlanQty": 1}] * 2),       # tu
    ("tong_khong_huu_han", "plan_attainment", [{"totalActualQty": 1, "totalPlanQty": _INF}] * 2),       # mau
    ("tong_khong_huu_han", "yield", [{"totalActualQty": _INF, "totalDefectQty": 1}] * 2),               # sl
    ("tong_khong_huu_han", "yield", [{"totalActualQty": 1, "totalDefectQty": _INF}] * 2),               # loi
    ("tong_khong_huu_han", "oa", [{"work_minutes": _INF, "loss_minutes": 1}] * 2),                       # work
    ("tong_khong_huu_han", "oa", [{"work_minutes": 1, "loss_minutes": _INF}] * 2),                       # loss
    ("tong_khong_huu_han", "op", [{"ideal_minutes": _INF, "operating_minutes": 1}] * 2),                 # ideal
    ("tong_khong_huu_han", "op", [{"ideal_minutes": 1, "operating_minutes": _INF}] * 2),                 # oper
    ("mau_le_0", "plan_attainment", [{"totalActualQty": 5, "totalPlanQty": 0}]),
    ("mau_le_0", "defect", [{"totalDefectQty": 0, "totalActualQty": 0}]),
    ("mau_le_0", "oa", [{"work_minutes": 0, "loss_minutes": 0}]),
    ("khong_cach_gop", "san_luong", [{"actual_qty": 1}]),
    ("khong_cach_gop", "ton_kho", [{"stock_qty": 3}]),
    ("khong_cach_gop", "tien_do_po", [{"po_progress_percent": 50}]),
    ("khong_dong", "oee", []),
    ("khong_dong", "defect", None),
    ("khong_dong", "yield", ["x", 1]),
    ("tich_khong_huu_han", "oee", [dict(_OEE_DU, ideal_minutes=1e306, operating_minutes=1)]),
    ("tich_khong_huu_han", "oee", [dict(_OEE_DU, ideal_minutes=1e306, operating_minutes=2)]),
    ("tich_khong_huu_han", "oee", [dict(_OEE_DU, ideal_minutes=5e305, operating_minutes=0.5), dict(_OEE_DU)]),
    ("thanh_phan", "oee", [dict(_OEE_DU), {k: v for k, v in _OEE_DU.items() if k != "ideal_minutes"}]),
    ("thanh_phan", "oee", [dict(_OEE_DU, defect_qty=-3)]),
    ("thanh_phan", "oee", [dict(_OEE_DU, operating_minutes=0, work_minutes=0, loss_minutes=0)]),
    ("gop", "plan_attainment", [{"totalActualQty": 5, "totalPlanQty": 10}, {"totalActualQty": 7, "totalPlanQty": 7}]),
    ("gop", "oee", [dict(_OEE_DU), dict(_OEE_DU, defect_qty=0)]),
    ("gop", "defect", [{"totalDefectQty": 2, "totalActualQty": 50}]),
]


def gop_ca():
    from app.planner import chi_so
    return [{"ma_mong": ma, "chi_so": ten,
             "g": json.loads(json.dumps(chi_so.gop(copy.deepcopy(rows), ten), ensure_ascii=False, default=str))}
            for ma, ten, rows in CA_GOP]


def main():
    from app.adapters import data_notes, oee_service, supply_service, views_service
    from app.ai import nhan_dinh as nd_mod
    from app.planner import chi_so

    def bang(rows, entity):
        rows = copy.deepcopy(rows)
        return {"rows": rows,
                "nd": json.loads(json.dumps(nd_mod.nhan_dinh(copy.deepcopy(rows), entity, ky=KY, nguong_gia_dinh={}),
                                            ensure_ascii=False, default=str)),
                "nd_nguong": json.loads(json.dumps(nd_mod.nhan_dinh(copy.deepcopy(rows), entity, ky=KY,
                                                                    nguong_gia_dinh=copy.deepcopy(NGUONG)),
                                                   ensure_ascii=False, default=str)),
                "bang_sl": any(isinstance(r, dict) and any(c in r for c in chi_so._SL) for r in rows[:50])}

    out = {}

    def chay(ten, fn, entity):
        """Moi view rieng: view nao no thi ghi loi cho view do (test do dung view), cac view khac van chay."""
        try:
            # gop BAI 54 v5+: goi thang execute phai KHAI nguoi hoi (nhu cua vao that); ban goc cu (3fa43aae, chua co
            # auth_plan.nguoi_hoi) chay nhu truoc. B111: khai rong = can dang nhap MES (het che do dich vu) -> probe
            # khai mot token nguoi hoi GIA ro rang (MES da gia lap trong probe, token khong di dau).
            from app.adapters import auth_plan as _ap
            if hasattr(_ap, "nguoi_hoi"):
                with _ap.nguoi_hoi({"mes_token": "token-test-probe-gia"}):
                    out[ten] = bang(fn(), entity)
            else:
                out[ten] = bang(fn(), entity)
        except Exception as e:  # noqa: BLE001
            out[ten] = {"loi": "%s: %s" % (type(e).__name__, str(e)[:200]), "rows": [], "nd": None, "nd_nguong": None,
                        "bang_sl": None}

    rv = raw_views()
    ent_v = {"schedule": "production_schedule", "inbound": "inbound_delivery", "pm_schedule": "maintenance_schedule",
             "reports": "inspection_report"}
    for view, raw in rv.items():
        svc = views_service.ViewsService.__new__(views_service.ViewsService)

        async def _f(*a, _raw=raw, **k):
            return copy.deepcopy(_raw)

        svc._fetch = _f
        data_notes.begin()
        chay("views." + view, lambda svc=svc, view=view: asyncio.run(svc.execute(
            {"filters": {"factoryCode": "TMS", "from": KY[0], "to": KY[1]}, "fixed_params": {"view": view},
             "raw_query": ""})), ent_v[view])

    for ten, (view, raw_q) in SUPPLY_PLAN.items():
        svc = supply_service.SupplyService()

        async def _f(factory, path, params, token=None):
            return copy.deepcopy(SUPPLY.get(path, []))

        svc._fetch = _f
        data_notes.begin()
        chay("supply." + ten, lambda svc=svc, view=view, raw_q=raw_q, ten=ten: asyncio.run(svc.execute(
            {"filters": {"factoryCode": "TMS", "from": KY[0], "to": KY[1]}, "fixed_params": {"view": view},
             "raw_query": raw_q, **({"_scope": SUPPLY_SCOPE[ten]} if ten in SUPPLY_SCOPE else {})})),
            "material_coverage" if view != "stock" else "stock")

    # Duong kho (goi thang ham dung bang — khong ket noi kho)
    from app.dw.check_api import STOCK_PERIOD_COLS
    svc = supply_service.SupplyService()
    dw_ton = [{"scope": sc, "material_code": mc, "material_name": "VT " + mc, "unit": u, "closing_qty": q}
              for sc, mc, u, q in (("warehouse", "M1", "EA", 10.0), ("line", "M1", "EA", 4.0), ("supplier", "M2", "KG", 2.5),
                                   ("warehouse", "M2", "KG", 1.0), ("warehouse", "M1", "KG", 3.0))]
    chay("supply.stock_dw", lambda: svc._view_stock_dw(copy.deepcopy(dw_ton), "TMS", "tồn kho tháng 9"), "stock")
    dw_nxt = []
    for i, mc in enumerate(("M1", "M2", "M3")):
        r = {"material_code": mc, "material_name": "VT " + mc, "start_known": i != 2}
        for j, kho in enumerate(STOCK_PERIOD_COLS.values()):
            r[kho] = float(i * 10 + j)
        dw_nxt.append(r)
    data_notes.begin()
    chay("supply.inout_dw", lambda: svc._view_inout_dw(copy.deepcopy(dw_nxt), "TMS")[0], "stock")

    for ten, (view, dims, raw_q) in OEE_PLAN.items():
        svc = oee_service.OeeService()

        async def _load(*a, **k):
            return du_lieu_oee()

        svc._load = _load
        data_notes.begin()
        chay("oee." + ten, lambda svc=svc, view=view, dims=dims, raw_q=raw_q: asyncio.run(svc.execute(
            {"filters": {"factoryCode": "TMS"}, "fixed_params": {"view": view}, "group_by": dims,
             "raw_query": raw_q})), "oee" if view == "oee" else "loss_time")
    return out


if __name__ == "__main__":
    _moi_truong()
    _log = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(_log):
        import logging
        logging.basicConfig(stream=_log, level=logging.WARNING, force=True)
        kq = main()
        kq["_gop"] = gop_ca()
    print("KQ=" + json.dumps({"kq": kq, "log": _log.getvalue()[-20000:]}, ensure_ascii=False, default=str))
