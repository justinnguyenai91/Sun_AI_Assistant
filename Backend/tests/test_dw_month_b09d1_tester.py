# -*- coding: utf-8 -*-
"""B09d1 — ca kiem thu doc lap (tester): co tinh lam hong luat thang lich da dong / doc loi tu kho.

Dung lai bo gia cua tests/test_dw_month_b09d1.py (MES gia, kho gia, enrich gia). Khong goi Groq / MES / sun_dw. Ca PG-ten (vong 2) dung container Postgres tam sun_test_*.
Chay:  python tests/test_dw_month_b09d1_tester.py   (tu thu muc Backend).
"""
import asyncio
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
import test_dw_month_b09d1 as B  # noqa: E402  (boc lai sys.stdout utf-8)

from app.adapters import data_notes, dw_reader, mes_gateway  # noqa: E402
from app.adapters import mes_api_adapter as maa  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
from app.planner.query_builder import QueryBuilder  # noqa: E402

fails = 0
total = 0
VN = timezone(timedelta(hours=7))
TID = "quality.defect.symptom.line"
GB = ["line", "symptom"]


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def is_dw(res):
    rows, checks, fetches, dcalls, notes = res
    return isinstance(rows, list) and bool(rows) and fetches == [] and bool(dcalls)


def is_api(res):
    rows, checks, fetches, dcalls, notes = res
    return isinstance(rows, list) and len(fetches) == 1 and all(r.get("defectQty") is None for r in rows)


def case_rule_edges():
    mc = dw_reader.month_closed
    # Ranh nam: thang 12 dong dung 00:00 VN 01/01 khi ban sao 01/01
    check("T1 31/12 23:59:59 VN + ban sao 01/01 -> thang 12 con mo",
          not mc("2026-12", datetime(2026, 12, 31, 23, 59, 59, tzinfo=VN), date(2027, 1, 1)))
    check("T2 01/01 00:00 VN + ban sao 01/01 -> thang 12 dong",
          mc("2026-12", datetime(2027, 1, 1, 0, 0, tzinfo=VN), date(2027, 1, 1)))
    check("T3 31/12 17:00 UTC (= 01/01 00:00 VN) -> thang 12 dong",
          mc("2026-12", datetime(2026, 12, 31, 17, 0, tzinfo=timezone.utc), date(2027, 1, 1)))
    check("T4 31/12 16:59:59 UTC (= 31/12 23:59:59 VN) -> mo",
          not mc("2026-12", datetime(2026, 12, 31, 16, 59, 59, tzinfo=timezone.utc), date(2027, 1, 1)))
    check("T5 gio tran (khong mui gio) coi la gio VN",
          mc("2026-09", datetime(2026, 10, 1, 0, 0), date(2026, 10, 1))
          and not mc("2026-09", datetime(2026, 9, 30, 23, 59), date(2026, 10, 1)))
    check("T6 now la date (khong phai datetime) -> mo (khong doan)",
          not mc("2026-08", date(2026, 10, 2), date(2026, 10, 1)))
    check("T7 thang dang chay (10) + ban sao 01/10 -> mo",
          not mc("2026-10", datetime(2026, 10, 2, tzinfo=VN), date(2026, 10, 1)))
    for bad in ("", None, "2026-9", "2026-00", "2026-09-01", " 2026-08x", "2026/08"):
        check("T8 thang hong %r -> mo" % (bad,), not mc(bad, datetime(2027, 1, 2, tzinfo=VN), date(2027, 1, 1)))
    check("T9 thang co khoang trang hai dau van hieu",
          mc(" 2026-08 ", datetime(2026, 10, 2, tzinfo=VN), date(2026, 10, 1)))
    sd = dw_reader._snapshot_date
    check("T10 comment ngay 29/02 nam khong nhuan -> None", sd("raw_tms_20270229") is None)
    check("T11 comment 29/02 nam nhuan -> date", sd("raw_tms_20280229") == date(2028, 2, 29))
    check("T12 comment co duoi la (raw_tms_20261003_v2) -> None", sd("raw_tms_20261003_v2") is None)
    check("T13 comment so (khong phai chuoi) -> None", sd(20261003) is None)
    mb = dw_reader.months_between
    check("T14 months_between 31/12..01/01", mb(date(2026, 12, 31), date(2027, 1, 1)) == ["2026-12", "2027-01"])
    check("T15 months_between cung ngay", mb(date(2026, 8, 15), date(2026, 8, 15)) == ["2026-08"])
    check("T16 months_between nguoc -> rong", mb(date(2026, 9, 1), date(2026, 8, 31)) == [])
    # calendar_range_closed khong nhan kieu sai
    now = datetime(2026, 10, 2, tzinfo=VN)
    B.KHO.reset(snap="raw_tms_20261001")
    check("T17 calendar_range_closed tham so chuoi -> None, khong doc kho",
          asyncio.run(dw_reader.calendar_range_closed("FAC01", "2026-08-01", "2026-08-31", now)) is None
          and not B.KHO.calls)
    got = asyncio.run(dw_reader.calendar_range_closed("FAC01", date(2025, 12, 31), date(2026, 1, 1), now))
    check("T18 calendar_range_closed vat nam (da dong) -> 2 thang %r" % (got,),
          got and got["months"] == ["2025-12", "2026-01"] and got["snapshot"] == "01/10")
    B.KHO.reset(snap="raw_djvn_20261001")
    check("T19 DJVN1 doc schema core_djvn",
          asyncio.run(dw_reader.calendar_month_closed("DJVN1", "2026-08", now)) is True
          and B.KHO.calls[0] == (dw_reader.SQL_SNAPSHOT, ("core_djvn",)))
    B.KHO.reset()
    check("T20 routing key (TMS) dua thang vao snapshot_date -> None (chi nhan ma goc), khong doc kho",
          asyncio.run(dw_reader.snapshot_date("TMS")) is None and not B.KHO.calls)


def case_adapter():
    sp = B.splan
    # Gio may that (10/2026): thang 10 chua qua -> khong kiem token, khong mo ket noi kho
    today = datetime.now(VN).date()
    res = B.run(sp(TID, GB, frm=(today.replace(day=1) - timedelta(days=5)).isoformat(), to=today.isoformat()),
                snap="raw_tms_20990101")
    check("A1 vat sang thang dang chay -> API, 0 kiem token, 0 ket noi kho %r" % (B.KHO.calls,),
          is_api(res) and res[1] == [] and B.KHO.calls == [])
    # Ranh nam 31/12/2025..01/01/2026 (da dong, ban sao 02/09/2026)
    # Vong sua 1: kho phai co dong o MOI thang trong khoang (do phu) -> dong gia o ca 12/2025 va 01/2026
    res = B.run(sp(TID, GB, frm="2025-12-31", to="2026-01-01"),
                rows=[B.drow(date(2025, 12, 31), "MO01", "MDL1", "S1", "Tray xuoc", 5),
                      B.drow(date(2026, 1, 1), "MO01", "MDL1", "S1", "Tray xuoc", 2)])
    check("A2 vat nam 31/12..01/01 da dong -> kho, dung khoang %r" % (res[3],),
          is_dw(res) and res[3] == [("FAC01", date(2025, 12, 31), date(2026, 1, 1))]
          and res[1] and res[1][0][1].get("month") == "2026-01")
    # Ban sao dung ngay 1 thang sau
    res = B.run(sp(TID, GB), snap="raw_tms_20260901")
    check("A3 thang 08 + ban sao dung 01/09 -> kho", is_dw(res))
    # from/to co phan gio
    res = B.run(sp(TID, GB, frm="2026-08-01T00:00:00", to="2026-08-31 23:59:59"))
    check("A4 from/to co gio -> kho theo ngay %r" % (res[3],),
          is_dw(res) and res[3] == [("FAC01", date(2026, 8, 1), date(2026, 8, 31))])
    # Ngay dang dd/mm/yyyy -> khong doan, API
    res = B.run(sp(TID, GB, frm="01/08/2026", to="31/08/2026"))
    check("A5 ngay dd/mm/yyyy -> API, khong mo kho", is_api(res) and B.KHO.calls == [])
    # to vuot thang (01/09 = to exclusive kieu khac) ma thang 9 chua dong theo ban sao -> API
    res = B.run(sp(TID, GB, frm="2026-08-01", to="2026-09-01"), snap="raw_tms_20260902")
    check("A6 08-01..09-01, ban sao 02/09 -> thang 9 mo -> API", is_api(res) and not res[3])
    # group_by dang chuoi / sai hoa thuong / chieu la
    p = sp("quality.process_defect.raw", ["symptom"])
    p["group_by"] = "symptom"
    check("A7 group_by chuoi 'symptom' -> kho", is_dw(B.run(p)))
    p = sp("quality.process_defect.raw", ["symptom"])
    p["group_by"] = ["Line"]
    check("A8 group_by 'Line' (khong chuan) -> API (khong doan)", is_api(B.run(p)))
    check("A9 group_by line + process -> API",
          is_api(B.run(sp("quality.process_defect.raw", ["line", "process"]))))
    p = sp("quality.process_defect.raw", ["symptom"])
    p["group_by"] = ["  "]
    check("A10 group_by toan khoang trang -> API", is_api(B.run(p)))
    # Tham so pham vi rong / co gia tri
    check("A11 modelId rong '' -> van kho", is_dw(B.run(sp(TID, GB, extra={"modelId": ""}))))
    check("A12 modelId 'MDL1' -> API (kho khong loc model)",
          is_api(B.run(sp(TID, GB, extra={"modelId": "MDL1"}))))
    check("A13 processPks list -> API", is_api(B.run(sp(TID, GB, extra={"processPks": ["FAC01-3"]}))))
    check("A14 teamPks chuoi co gia tri -> API", is_api(B.run(sp(TID, GB, extra={"teamPks": "FAC01-9"}))))
    # DJVN production: kho khong co loi thanh pham DJVN (0 dong) -> API
    res = B.run(sp(TID, GB, factory="DJVN"), snap="raw_djvn_20260902", rows=[])
    check("A15 DJVN prod, kho 0 dong -> API, kho doc bang DJVN1 %r" % (res[3],),
          is_api(res) and res[3] and res[3][0][0] == "DJVN1")
    # Nha may la
    res = B.run(sp(TID, GB, factory="XYZ9"))
    check("A16 nha may la -> API, khong kiem token, khong doc loi kho", is_api(res) and res[1] == [] and not res[3])
    # Template provides defect_percent khac (pareto) khong bao gio doc kho
    res = B.run(sp("quality.defect.symptom.pareto", ["symptom"]))
    check("A17 quality.defect.symptom.pareto (defect_percent) -> khong doc loi kho", not res[3])
    for tid in ("quality.defect_rate.month.line", "quality.defect_rate.model"):
        res = B.run(sp(tid, ["line"]))
        check("A18 %s -> khong doc loi kho" % tid, not res[3])
    # Ghi chu nguon khi comment ban sao co ngay nhung kho tra snapshot rong
    res = B.run(sp(TID, GB))
    check("A19 mot cau kho -> dung mot ghi chu nguon", is_dw(res) and len(res[4]) == 1)
    # Ke hoach ban (khong co filters) khong lam vo
    p = sp(TID, GB)
    p["filters"] = None
    res = B.run(p)
    # B10g: filters None = khong co nha may -> ThieuNhaMay (app hoi lai), khong doc kho; truoc day lui ve MES test
    check("A20 filters None -> ThieuNhaMay, khong doc kho %r" % (res[0] if not isinstance(res[0], list) else "",),
          type(res[0]).__name__ == "ThieuNhaMay" and not res[3])


def case_planner_scope():
    async def go(gb, extra):
        ss._token_cache.clear()
        B.MES.reset()
        B.KHO.reset()
        B.ENRICH.clear()
        data_notes.begin()
        f = {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-31"}
        f.update(extra)
        plan = QueryBuilder().build({"entity": "defect", "action": "statistic", "group_by": gb, "metrics": None,
                                     "filters": f, "auth": {"mes_token": B.TOKEN}})
        pl = Planner(None, None, maa.ApiDataAdapter())
        # BAI 54: token nguoi hoi di theo ngu canh yeu cau (cua vao app._analyze_chinh), khong chep vao plan con
        from app.adapters import auth_plan
        _t = auth_plan.gan_nguoi_hoi({"mesToken": B.TOKEN})
        try:
            data = await pl._data_phase(plan)
        finally:
            auth_plan.ha_nguoi_hoi(_t)
        return plan, pl._response_phase(data, plan)

    plan, resp = asyncio.run(go(["symptom"], {"lineCode": "MO01"}))
    got = {r.get("symptom"): r.get("defect_count") for r in resp.get("data") or []}
    check("P1 'line MO01' theo trieu chung: so kho loc theo line %r" % got,
          got == {"S1 - Tray xuoc": 12.0, "S2 - Lech tam": 3.0} and B.MES.fetches == [])
    plan, resp = asyncio.run(go(["symptom"], {"lineCode": "ZZ99"}))
    got = {r.get("symptom"): r.get("defect_count") for r in resp.get("data") or []}
    check("P2 line khong co trong kho -> bang rong (khong tra so ca nha may) %r" % got, got == {})


def case_symptom_name():
    # Kho that (FAC01): dim_defect_symptom co 25 ma lap ten (dong DELETED + RUNNING). max(symptom_name) chon ten
    # theo thu tu chu cai, vd AE00006 -> ten DELETED "Ngoai quan sau khi insert..." thay vi ten RUNNING
    # "NG_Magnet pull-out test OOS" ma API tra. SQL phai uu tien dong khong DELETED.
    s = dw_reader.SQL_DEFECT_RANGE
    sub = s[s.find("dim_defect_symptom") - 120:s.find("ON n.symptom_code")]
    check("N1 ten trieu chung uu tien dong RUNNING / khong DELETED (khong lay max theo chu cai) %r" % sub,
          "state" in sub.lower())


def case_name_sql_pg():
    # Vong 2 (N1 da sua): chay THAT SQL_DEFECT_RANGE / SQL_STOCK_PERIOD tren Postgres tam (container sun_test_*,
    # khong dung sun_dw). Danh muc lap ma co tinh lam kho: RUNNING+DELETED, nhieu RUNNING khac ten, chi DELETED,
    # ten NULL, state NULL / HIDDEN, ma chi co o nha may khac. Ten phai chon dung; so (qty / 10 cot ton) khong doi
    # va khong nhan doi dong khi danh muc lap ma.
    import secrets
    import _fact_base as fb
    if not fb.docker_ok():
        print("BO QUA PG-ten: khong co docker / image %s" % fb.IMAGE)
        return
    cname = "sun_test_b09d1n_" + secrets.token_hex(4)
    try:
        r = fb.sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw",
                   "-e", "POSTGRES_PASSWORD=" + secrets.token_hex(12), "-e", "POSTGRES_DB=sun_dw", fb.IMAGE])
        if r.returncode != 0 or not fb.wait_container(cname):
            check("PG-ten: container tam khong san sang %s" % r.stderr.strip(), False)
            return
        num = dw_reader.STOCK_PERIOD_NUM
        ddl = [
            "CREATE SCHEMA core",
            "CREATE TABLE core.dim_defect_symptom (factory text, symptom_id bigint, symptom_code varchar, "
            "symptom_name varchar, state varchar)",
            "CREATE TABLE core.facts_daily_defect (factory text, date date, level text, input_type text, "
            "line_code varchar, model_code varchar, symptom_code varchar, qty numeric)",
            "CREATE TABLE core.dim_material (factory text, material_id bigint, material_code varchar, "
            "material_name varchar, state varchar)",
            "CREATE TABLE core.fact_stock_period (factory text, month varchar, end_utc timestamp, material_code varchar, "
            + ", ".join("%s numeric" % c for c in num) + ", start_known boolean)",
        ]
        dim = [  # (ma, id, ten, state) — FAC01
            ("S1", 5, "A chay", "RUNNING"), ("S1", 9, "Z da xoa", "DELETED"),        # DELETED id lon hon + max chu cai
            ("S2", 3, "Z cu", "RUNNING"), ("S2", 7, "A moi", "RUNNING"),              # nhieu RUNNING -> id moi nhat
            ("S3", 2, "D hai", "DELETED"), ("S3", 4, "D bon", "DELETED"),             # chi DELETED -> id moi nhat
            ("S4", 10, None, "RUNNING"), ("S4", 1, "Ten xoa", "DELETED"),            # ten NULL bi bo -> lui ve DELETED
            ("S5", 3, "Khong state", None), ("S5", 8, "Xoa", "DELETED"),             # state NULL = khong DELETED
            ("S6", 2, "Chay", "RUNNING"), ("S6", 6, "An", "HIDDEN"),                 # HIDDEN moi hon RUNNING
            ("S8", 1, None, "RUNNING"),                                              # chi ten NULL -> NULL, van giu so
            ("S9", 1, "Cung ten", "RUNNING"), ("S9", 2, "Cung ten", "RUNNING"), ("S9", 3, "Cung ten", "DELETED"),
        ]
        want = {"S1": "A chay", "S2": "A moi", "S3": "D bon", "S4": "Ten xoa", "S5": "Khong state", "S6": "An",
                "S7": None, "S8": None, "S9": "Cung ten"}

        def lit(v):
            return "NULL" if v is None else "'%s'" % str(v).replace("'", "''")

        ins = []
        for code, i, nm, st in dim:
            ins.append("INSERT INTO core.dim_defect_symptom VALUES ('FAC01', %d, %s, %s, %s)" % (i, lit(code), lit(nm), lit(st)))
            ins.append("INSERT INTO core.dim_material VALUES ('FAC01', %d, %s, %s, %s)" % (i, lit(code), lit(nm), lit(st)))
        # S7: chi co ten o DJVN1 -> FAC01 ra NULL (loc nha may truoc khi noi); DJVN1 S1 ten RUNNING khac khong lan sang
        for t, c in (("dim_defect_symptom", "symptom"), ("dim_material", "material")):
            ins.append("INSERT INTO core.%s VALUES ('DJVN1', 99, 'S7', 'Ten DJVN', 'RUNNING')" % t)
            ins.append("INSERT INTO core.%s VALUES ('DJVN1', 98, 'S1', 'S1 cua DJVN', 'RUNNING')" % t)
        codes = sorted(want)
        for k, code in enumerate(codes, 1):
            ins.append("INSERT INTO core.facts_daily_defect VALUES ('FAC01', '2026-12-31', 'product', 'MANUAL', 'L1', "
                       "'M1', '%s', %d)" % (code, k))
            ins.append("INSERT INTO core.facts_daily_defect VALUES ('FAC01', '2027-01-01', 'product', 'MANUAL', 'L1', "
                       "'M1', '%s', 1000)" % code)  # ngoai khoang (ranh 31/12-01/01)
            ins.append("INSERT INTO core.fact_stock_period VALUES ('FAC01', '2026-12', '2026-12-31 17:00', '%s', %s, true)"
                       % (code, ", ".join(str(k * 10 + j) for j in range(len(num)))))
            ins.append("INSERT INTO core.fact_stock_period VALUES ('FAC01', '2026-12', '2026-12-15 17:00', '%s', %s, true)"
                       % (code, ", ".join("777" for _ in num)))  # ky som hon cung thang -> bo
        q_def = ("PREPARE qd(text, date, date) AS " + dw_reader.SQL_DEFECT_RANGE + ";\n"
                 "EXECUTE qd('FAC01', '2026-12-01', '2026-12-31');\n")
        q_stk = ("PREPARE qs(text, text) AS " + dw_reader.SQL_STOCK_PERIOD + ";\n"
                 "EXECUTE qs('FAC01', '2026-12');\n")
        sql = ";\n".join(ddl + ins) + ";\n\\echo ==D\n" + q_def + "\\echo ==S\n" + q_stk
        r = fb.sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", "sun_dw", "-XAtq", "-F", "\t",
                   "-v", "ON_ERROR_STOP=1"], input=sql, stdin=None)
        check("PG-ten: SQL chay duoc tren Postgres %s" % r.stderr.strip()[:300], r.returncode == 0)
        if r.returncode != 0:
            return
        out = r.stdout.split("==S\n")
        drows = [x.split("\t") for x in out[0].split("==D\n")[1].splitlines() if x]
        srows = [x.split("\t") for x in out[1].splitlines() if x]
        dname = {x[3]: (x[4] or None) for x in drows}
        sname = {x[0]: (x[1] or None) for x in srows}
        for code in codes:
            check("PG-ten loi %s -> %r (duoc %r)" % (code, want[code], dname.get(code, "<mat dong>")),
                  dname.get(code, "<mat dong>") == want[code])
            check("PG-ten ton %s -> %r (duoc %r)" % (code, want[code], sname.get(code, "<mat dong>")),
                  sname.get(code, "<mat dong>") == want[code])
        check("PG-so loi: moi ma 1 dong, qty dung, khong lay 01/01 %r" % drows,
              len(drows) == len(codes) and all(float(x[5]) == codes.index(x[3]) + 1 for x in drows))
        check("PG-so ton: moi ma 1 dong, 10 cot dung, chi ky muon nhat (khong nhan doi khi lap ma) %r" % srows[:3],
              len(srows) == len(codes) and all(
                  [float(v) for v in x[2:2 + len(num)]] == [(codes.index(x[0]) + 1) * 10 + j for j in range(len(num))]
                  and x[-1] == "t" for x in srows))
    finally:
        fb.sh(["docker", "rm", "-f", "-v", cname])


def case_permission_note():
    # Quyen: lan kiem token goi /stock-closing-report (ScreenId PP05010103). Nguoi co quyen ton nhung KHONG co quyen
    # man hinh loi van nhan so loi tu kho. Ghi lai hanh vi hien tai (khong tinh SAI) — xem CAN HOI trong bao cao.
    res = B.run(B.splan(TID, GB))
    if is_dw(res):
        print("GHI CHU P-quyen: token chi dat /stock-closing-report van mo so loi tu kho (khong kiem quyen man loi)")


def main():
    mes_gateway.request = B.MES.request
    dw_reader._run = B.KHO.run
    maa.ApiDataAdapter._enrich_defect_with_line_info = B.fake_enrich
    try:
        B.env()
        case_rule_edges()
        case_adapter()
        case_planner_scope()
        case_symptom_name()
        case_name_sql_pg()
        case_permission_note()
    finally:
        mes_gateway.request = B.REAL["request"]
        dw_reader._run = B.REAL["_run"]
        maa.ApiDataAdapter._enrich_defect_with_line_info = B.REAL["enrich"]
        for k, v in B.SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
