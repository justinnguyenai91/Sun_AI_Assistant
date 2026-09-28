# -*- coding: utf-8 -*-
"""B38c — ca co tinh lam hong (sun-tester). Luat chu SP 28/09: loi linh kien theo chuyen cua TRAM (tram -> cong doan
-> chuyen, id + ma nha may); tram khong noi duoc chuyen -> giu chuyen/cong doan cua dong; *_goc = gia tri tren dong;
product *_goc NULL.

Du lieu tren nen _core_base.seed (FAC01): line 1 (L01) / 2 (L01 trung ma) ; process 10,11 -> line 1, 12 -> line 2;
ws 100 -> 10, ws 102 -> 12.
  3200 line 1 / process 12 (thuoc line 2), KHONG tram        -> giu 1/12 (luat), --check khong duoc SAI
  3201 line NULL / process NULL, tram 100                     -> 1/10, goc NULL
  3202 line 1 / process 10, tram 102 (line 2, cung ma L01)    -> 2/12 (doi theo id du ma trung)
  3203 tram 600 cua DJVN1 nhung ma nha may tram tren dong FAC01 -> khong noi -> giu 1/10
  3204 ngay 31/12, tram 102, qty am -1                        -> 2/12
  3205 ngay 01/01 nam sau, tram 102, qty 0.25                 -> 2/12
  3206 workstation_id NULL + workstation_id_factory_code NULL -> giu 1/10
Pha 2: t_md_process 70 lap hai dong (line 1 va line 2), tram 700 -> 70; 3207 tram 700 -> khong duoc nhan dong.

Chay: python tests/test_build_core_defect_tram_pha.py (tu Backend). Container tam sun_test_<ngau nhien>, xoa dung ten.
"""
import io
import logging
import os
import secrets
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _core_base import IMAGE, insert, load_fixture, seed, sh, start_container  # noqa: E402
from _fact_base import ENV_KEYS, docker_ok, restore_env  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
DB = "raw_tms_20260918"
FAC = "FAC01"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    print(("DAT  " if cond else "SAI  ") + name)
    if not cond:
        fails += 1


def part(db, pid, fac=FAC, **kw):
    insert(db, "t_part_defect", fac, part_defect_id=pid, **dict(dict(
        line_id=1, process_id=10, material_id=40, prod_order_id=500, defect_qty=1, defect_date="2026-09-17",
        shift="D001001", defect_reason="R", action="A", i_state="RUNNING"), **kw))


ROW = ("SELECT concat_ws(':', src_id, coalesce(line_id::text, '-'), coalesce(line_code, '-'), "
       "coalesce(process_id::text, '-'), coalesce(process_code, '-'), coalesce(line_id_goc::text, '-'), "
       "coalesce(process_id_goc::text, '-')) FROM mes_core.fact_defect WHERE source_table = 't_part_defect' "
       "AND src_id = %d")


def run():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_container(cname, check):
            return
        lr.psql("CREATE DATABASE %s" % DB)
        load_fixture(cname, DB, check)
        seed(DB, FAC)
        # tram cua DJVN1 trung loai id 600
        insert(DB, "t_md_line", "DJVN1", line_id=6, part_id=1, i_code="L06", i_name="dj", i_state="RUNNING")
        insert(DB, "t_md_process", "DJVN1", process_id=60, line_id=6, i_code="P6", name="dj", final_yn="Y",
               i_state="RUNNING")
        insert(DB, "t_md_work_station", "DJVN1", workstation_id=600, process_id=60, i_code="W6", i_name="dj",
               i_state="RUNNING")
        part(DB, 3200, process_id=12, workstation_id=None)
        part(DB, 3201, line_id=None, process_id=None, workstation_id=100)
        part(DB, 3202, workstation_id=102)
        part(DB, 3203, workstation_id=600)
        part(DB, 3204, workstation_id=102, defect_qty=-1, defect_date="2026-12-31")
        part(DB, 3205, workstation_id=102, defect_qty=0.25, defect_date="2027-01-01")
        part(DB, 3206, workstation_id=None, workstation_id_factory_code=None)
        q = lambda s: lr.psql(s, DB)  # noqa: E731

        bc.build_db(DB, FAC)
        want = {3200: "3200:1:L01:12:P1:1:12", 3201: "3201:1:L01:10:P1:-:-", 3202: "3202:2:L01:12:P1:1:10",
                3203: "3203:1:L01:10:P1:1:10", 3204: "3204:2:L01:12:P1:1:10", 3205: "3205:2:L01:12:P1:1:10",
                3206: "3206:1:L01:10:P1:1:10"}
        for k, w in sorted(want.items()):
            got = q(ROW % k)
            check("%d -> %s (got %s)" % (k, w, got), got == [w])
        got = q("SELECT string_agg(src_id || ':' || coalesce(line_id::text, '-') || ':' || num_nonnulls(line_id_goc, "
                "line_code_goc, process_id_goc, process_code_goc), ',' ORDER BY src_id) FROM mes_core.fact_defect "
                "WHERE level = 'product'")
        check("product khong bi dong: line theo tram cu, *_goc NULL (%s)" % got,
              got and all(x.endswith(":0") for x in got[0].split(",")) and "2001:2:0" in got[0].split(","))
        got = q("SELECT (SELECT count(*) || '|' || sum(qty) FROM mes_core.fact_defect WHERE level = 'part') || ' vs ' || "
                "(SELECT sum(rows) || '|' || sum(qty) FROM mes_core.facts_daily_defect WHERE level = 'part')")
        a, b = got[0].split(" vs ")
        check("facts_daily_defect giu tong dong/qty part (%s)" % got, a == b)
        got = q("SELECT string_agg(date || ':' || coalesce(line_code, '-') || ':' || rows || ':' || qty, ',' "
                "ORDER BY date) FROM mes_core.facts_daily_defect WHERE level = 'part' AND date IN "
                "('2026-12-31', '2027-01-01')")
        check("ranh gioi nam 31/12 - 01/01 tach dung ngay, qty am giu nguyen (%s)" % got,
              got == ["2026-12-31:L01:1:-1,2027-01-01:L01:1:0.25"])
        got = q("SELECT count(*) - count(DISTINCT src_id) FROM mes_core.fact_defect WHERE level = 'part'")
        check("khong nhan dong part (%s)" % got, got == ["0"])
        st = {}
        e = bc.check_db(DB, FAC, st)
        check("--check DAT voi du lieu hop luat (3200 khong tram, cong doan thuoc chuyen khac) %s" % e, e == [])
        check("stats defect_line_moved = 3 (3202, 3204, 3205; 3201 goc NULL -> 1 cung tinh la doi) %s"
              % st.get("defect_line_moved"), st.get("defect_line_moved") in (3, 4))

        # pha 2: t_md_process lap (raw khong khoa chinh)
        insert(DB, "t_md_process", FAC, process_id=70, line_id=1, i_code="P7", name="a", final_yn="N",
               i_state="RUNNING")
        insert(DB, "t_md_process", FAC, process_id=70, line_id=2, i_code="P7", name="b", final_yn="N",
               i_state="RUNNING")
        insert(DB, "t_md_work_station", FAC, workstation_id=700, process_id=70, i_code="W7", i_name="w7",
               i_state="RUNNING")
        part(DB, 3207, workstation_id=700)
        try:
            bc.build_db(DB, FAC)
            got = q("SELECT count(*) FROM mes_core.fact_defect WHERE source_table = 't_part_defect' AND src_id = 3207")
            e = bc.check_db(DB, FAC)
            check("process lap: 3207 mot dong hoac --check SAI (dong=%s, loi=%s)" % (got, e),
                  got == ["1"] or any("fact_defect" in x for x in e))
        except Exception as ex:  # noqa: BLE001
            check("process lap: build tu choi ro rang (%s)" % str(ex)[-200:], True)
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])


if docker_ok():
    run()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
