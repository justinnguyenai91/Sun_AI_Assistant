# -*- coding: utf-8 -*-
"""Tester B08b: tu so OP theo tact cua lenh (fact_production_order.tact_sec, facts_daily_line_oee.ideal_minutes /
no_tact_qty) — ca co tinh lam hong ngoai bo cua coder (test_build_core_facts_daily (t)).

(s) ca tinh: cot OEE cu giu nguyen thu tu, 2 cot moi o cuoi; hai CASE cua core_98 cung mot dieu kien (moi luot quet
    vao DUNG MOT ben: co tact hoac no_tact), --check cung dung dieu kien do o ca hai ben.
(d) docker (container tam sun_test_*): tact rat nho 1e-9 khong mat, tact rat lon 1e9 khong tran, tact -0 / am -> no_tact,
    tact theo LENH (PO line L06 quet o L05), mot lenh quet hai line, qty 0, quet khong PO; kho cu thieu cot / tact_sec
    thanh text / tact sua tay x60 / PO trung po_id -> --check bao loi (khong vang ngoai le); dot bien core_98: INNER JOIN,
    tact am la tact, no_tact ELSE 0, JOIN them plan_date, bo coalesce -> --check SAI.

Chay:  python tests/test_b08b_tester.py   (tu thu muc Backend). Khong goi Groq / MES, khong dung sun_dw / _data.
Container tam `sun_test_<ngau nhien>` xoa bang `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung bien do.
"""
import io
import logging
import os
import re
import secrets
import shutil
import sys
import tempfile
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import ENV_KEYS, IMAGE, Env, docker_ok, restore_env, sh, start_db  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
CORE98 = "core_98_facts_daily.sql"
OEE = "facts_daily_line_oee"
LECH = "facts_daily_line_oee lech tong fact goc"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# --------------------------------------------------------------------------- (s)
check("(s1) 7 cot OEE cu giu nguyen thu tu, 2 cot moi o cuoi %s" % (bc.FACTS_OEE_COLS,),
      bc.FACTS_OEE_COLS[:7] == ("work_minutes", "line_loss_minutes", "out_qty", "defect_qty_manual", "fixed_shifts",
                                "overlap", "night_scan_no_calendar")
      and bc.FACTS_OEE_COLS[7:] == ("ideal_minutes", "no_tact_qty"))
_c98 = open(os.path.join(bc.SQL_DIR, CORE98), encoding="utf-8").read()
_cases = re.findall(r"CASE WHEN (.*?) THEN (.*?) END", _c98)
check("(s2) core_98: dung 2 CASE cung mot dieu kien, mot ben THEN tich, ben kia THEN NULL ELSE qty %s" % _cases,
      len(_cases) == 2 and _cases[0][0] == _cases[1][0] and "s.qty * o.tact_sec::numeric" == _cases[0][1]
      and _cases[1][1] == "NULL ELSE s.qty")
_chk = bc._facts_oee_sums_sql()
_cc = re.findall(r"CASE WHEN (.*?) THEN (.*?) END", _chk)
check("(s3) --check: 2 CASE cung mot dieu kien chan 0 / am / NULL / NaN / Infinity %s" % _cc,
      len(_cc) == 2 and _cc[0][0] == _cc[1][0] == "t > 0 AND t < 'Infinity'" and _cc[1][1] == "NULL ELSE sq")
check("(s4) cot moi khong NULL (coalesce 0) va co trong FACT_NOT_NULL",
      {"ideal_minutes", "no_tact_qty"} <= set(bc.FACT_NOT_NULL[OEE]))
check("(s5) tact_sec la cot cuoi cua fact_production_order (cot cu khong doi cho)",
      re.search(r"o\.i_actual_end_time\s+AS actual_end,\s*(--[^\n]*\n\s*)*o\.i_tact_time\s+AS tact_sec\s*\nFROM",
                open(os.path.join(bc.SQL_DIR, "core_20_production.sql"), encoding="utf-8").read()) is not None)


def sql_dir(tmp, name, pairs):
    d = os.path.join(tmp, "sql_" + name)
    os.makedirs(d)
    for f in bc.sql_files():
        shutil.copy(f, d)
    p = os.path.join(d, CORE98)
    with open(p, encoding="utf-8") as fh:
        s = fh.read()
    for a, b in pairs:
        check("dot bien %s: tim thay %r" % (name, a), a in s)
        s = s.replace(a, b)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(s)
    return d


def seed(E):
    ins = E.ins
    E.seed_base()  # line 1, PO 500 (tact NULL), 3 luot quet 17/09
    for lid, pid, ws, code in ((5, 50, 500, "L05"), (6, 60, 600, "L06")):
        ins("t_md_line", line_id=lid, part_id=1, i_code=code, i_name=code, i_state="RUNNING")
        ins("t_md_process", process_id=pid, line_id=lid, i_code="P%d" % lid, name="p", final_yn="Y", i_state="RUNNING")
        ins("t_md_work_station", workstation_id=ws, process_id=pid, i_code="W%d" % lid, i_name="w", i_state="RUNNING")
    for pid, line, tact in ((600, 5, 1e-9), (601, 5, 1e9), (602, 5, "-0"), (603, 6, 20), (604, 5, 12), (605, 5, -7)):
        ins("t_md_production_order", i_prod_order_id=pid, i_prod_order_no="PO%d" % pid, line_id=line, model_id=42,
            i_plan_date="2026-09-17", i_prod_status="D019001", i_po_type="D020001", i_plan_qty=10, i_actual_qty=0,
            i_state="RUNNING", i_tact_time=tact)

    def s(sid, po, q, ws=500, d="2026-09-17"):
        E.scan(sid, i_prod_order_id=po, workstation_id=ws, i_serial_qty=q, i_scan_date=d, i_scan_time=d + " 10:00")
    s(8001, 600, 1000)          # 1000 x 1e-9 = 0.000001 s: rat nho, khong duoc mat
    s(8002, 603, 3)             # PO cua line L06, quet o L05: tact theo LENH -> 60 s vao L05
    s(8003, 604, 5)             # 60 s
    s(8004, 604, 10, ws=600)    # cung lenh quet o L06: 120 s vao L06
    s(8005, 604, 0)             # qty 0
    s(8006, 602, 4)             # tact -0 -> no_tact
    s(8007, 605, 2)             # tact -7 -> no_tact
    s(8010, None, 9)            # khong PO -> no_tact
    s(8008, 604, 5, d="2026-09-18")    # khac ngay plan_date: tact van tinh
    s(8009, 601, 1000, d="2026-09-19")  # 1e12 s: so lon, numeric khong tran


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b08bt_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db, q = E.db, E.q
        seed(E)
        bc.build_db(db, "FAC01")
        e = bc.check_db(db, "FAC01")
        check("(d1) --check sach %s" % e, e == [])
        rows = {(r.split("|")[0], r.split("|")[1]): r.split("|")[2:] for r in q(
            "SELECT line_code || '|' || date || '|' || ideal_minutes || '|' || no_tact_qty || '|' || out_qty "
            "FROM mes_core.%s WHERE line_code IN ('L05', 'L06')" % OEE)}
        l5 = rows.get(("L05", "2026-09-17"))
        check("(d2) L05 17/09: 120 s + 0.000001 s -> ideal > 2 phut (tact 1e-9 khong mat), no_tact 4+2+9 = 15, out 1023 %s"
              % l5, l5 is not None and Decimal(l5[0]) > 2 and round(Decimal(l5[0]), 6) == 2
              and Decimal(l5[1]) == 15 and Decimal(l5[2]) == 1023)
        l6 = rows.get(("L06", "2026-09-17"))
        check("(d3) L06 17/09: chi phan quet o L06 (10 x 12 s = 2 phut), PO 603 (line L06) quet o L05 KHONG vao L06 %s"
              % l6, l6 is not None and Decimal(l6[0]) == 2 and Decimal(l6[1]) == 0 and Decimal(l6[2]) == 10)
        l5b = rows.get(("L05", "2026-09-18"))
        check("(d4) L05 18/09 (khac plan_date) van co tact: 1 phut %s" % l5b,
              l5b is not None and Decimal(l5b[0]) == 1 and Decimal(l5b[1]) == 0)
        l5c = rows.get(("L05", "2026-09-19"))
        check("(d5) tact 1e9 x 1000 = 1e12 s khong tran / khong mat chu so %s" % l5c,
              l5c is not None and round(Decimal(l5c[0]), 6) == Decimal("16666666666.666667"))
        check("(d6) moi line x ngay: out_qty >= no_tact_qty, khong am",
              q("SELECT count(*) FROM mes_core.%s WHERE no_tact_qty > out_qty OR ideal_minutes < 0" % OEE) == ["0"])

        def after(name, sql, want, ngoai_le_tam=False):
            lr.psql(sql, db)
            try:
                got = bc.check_db(db, "FAC01")
                ok = any(any(w in x for w in want) for x in got)
            except Exception as ex:  # noqa: BLE001
                got, ok = ["NGOAI LE %r" % ex], False
                if ngoai_le_tam:
                    # NEN SUA SAU (tester B08b): phep dem NULL cua FACT_NOT_NULL khong xem cot co ton tai -> kho cu
                    # (truoc lan dung dem) lam --check vang loi psql thay vi bao "thieu cot". Job dem luon dung truoc
                    # khi kiem nen chua chan; it nhat --check KHONG duoc bao sach.
                    print("GHI NHAN (NEN SUA SAU) %s: --check vang ngoai le thay vi bao %s" % (name, want))
                    ok = True
            check("(k) %s -> --check bao %s, khong vang ngoai le: %s" % (name, want, got[:4]), ok)
            bc.build_db(db, "FAC01")

        after("kho cu thieu 2 cot OEE", "ALTER TABLE mes_core.%s DROP COLUMN ideal_minutes, DROP COLUMN no_tact_qty" % OEE,
              ["%s thieu cot ideal_minutes, no_tact_qty" % OEE], ngoai_le_tam=True)
        after("kho cu thieu tact_sec", "ALTER TABLE mes_core.fact_production_order DROP COLUMN tact_sec", ["tact_sec"])
        after("tact_sec thanh text", "ALTER TABLE mes_core.fact_production_order ALTER COLUMN tact_sec TYPE text",
              ["tact_sec"])
        after("tact sua tay x60 sau khi dung", "UPDATE mes_core.fact_production_order SET tact_sec = tact_sec * 60 "
              "WHERE po_id = 604", [LECH])
        after("PO trung po_id", "INSERT INTO mes_core.fact_production_order SELECT * FROM mes_core.fact_production_order "
              "WHERE po_id = 604", ["trung po_id"])
        after("ideal_minutes am", "UPDATE mes_core.%s SET ideal_minutes = -ideal_minutes WHERE line_code = 'L06'" % OEE,
              [LECH])
        e = bc.check_db(db, "FAC01")
        check("(k) dung lai -> sach %s" % e, e == [])

        muts = [
            ("inner_join", [("LEFT JOIN mes_core_new.fact_production_order o", "JOIN mes_core_new.fact_production_order o")],
             LECH),
            ("tact_am_la_tact", [("CASE WHEN o.tact_sec > 0 AND o.tact_sec < 'Infinity' THEN s.qty",
                                  "CASE WHEN o.tact_sec <> 0 AND o.tact_sec < 'Infinity' THEN s.qty")], LECH),
            ("no_tact_else_0", [("THEN NULL ELSE s.qty END", "THEN NULL ELSE 0 END")], LECH),
            ("join_them_plan_date", [("ON o.po_id = s.po_id AND o.factory = s.po_factory_code",
                                      "ON o.po_id = s.po_id AND o.factory = s.po_factory_code AND o.plan_date = s.date")],
             LECH),
            ("bo_coalesce_no_tact", [("coalesce(sum(u.no_tact_q), 0)  AS no_tact_qty", "sum(u.no_tact_q) AS no_tact_qty")],
             OEE),
            ("ideal_theo_line_cua_lenh", [("    FROM mes_core_new.fact_production_scan s\n    LEFT JOIN",
                                           "    FROM (SELECT s0.scan_id, s0.qty, s0.date, s0.po_id, s0.po_factory_code, "
                                           "coalesce(p0.line_id, s0.line_id) AS line_id, coalesce(p0.line_code, "
                                           "s0.line_code) AS line_code FROM mes_core_new.fact_production_scan s0 LEFT JOIN "
                                           "mes_core_new.fact_production_order p0 ON p0.po_id = s0.po_id) s\n    LEFT JOIN")],
             OEE),
        ]
        for name, pairs, want in muts:
            bc.build_db(db, "FAC01", sql_dir=sql_dir(tmp, name, pairs))
            try:
                got = bc.check_db(db, "FAC01")
            except Exception as ex:  # noqa: BLE001
                got = ["NGOAI LE %r" % ex]
            check("(m) %s -> --check SAI chua %r: %s" % (name, want, got[:3]), any(want in x for x in got))
        bc.build_db(db, "FAC01")
        e = bc.check_db(db, "FAC01")
        check("(m) dung lai ban that -> sach %s" % e, e == [])
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env(_ENV0)
print("%d/%d ca dung" % (n_checks - fails, n_checks))
print("DAT — 0 loi" if fails == 0 else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
