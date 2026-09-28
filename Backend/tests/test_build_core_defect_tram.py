# -*- coding: utf-8 -*-
"""B38c (chu san pham 28/09: loi linh kien tinh theo TRAM): dong fact_defect level='part' co tram noi duoc chuyen
(tram -> cong doan -> chuyen, theo id + ma nha may) thi line_id/line_code + process_id/process_code lay theo tram;
khong noi duoc thi giu gia tri tren dong. line_id_goc / line_code_goc / process_id_goc / process_code_goc = gia tri MES
ghi tren dong (product NULL). facts_daily_defect gop theo chuyen moi. --check tinh lai doc lap (_check_defect_line)
va so chuyen fact voi graph (_check_kg_defect) — lech la SAI.

Du lieu (tren nen _core_base.seed, FAC01): chuyen 5 (L05) / cong doan 50 (P5) / tram 500. Loi linh kien:
  3100 dong ghi chuyen 1 / cong doan 10, tram 500 (chuyen 5)   -> theo tram 5/50, goc 1/10;
  3103 khong tram, cong doan 11                                 -> giu 1/11;
  3104 tram 500 nhung ma nha may cua tram la DJVN1              -> khong noi -> giu 1/10.
Pha cuoi (tram mo coi: --check dim_org SAI "workstation != t_md_work_station" la dung luat cu, nen tach rieng va chi
doi loi do): tram 501 tro cong doan khong co, tram 502 thuoc cong doan 51 tro chuyen khong co; 3101 (tram 501), 3102
(tram 502) -> giu 1/10, khong loi fact_defect / kg_edge nao (graph khong cho ra chuyen -> khong so).
Dot bien core_30 (ban sao): line_id ve d.line_id, process_id ve d.process_id, line_id_goc lay tu tram -> SAI; sua
tay bang ket qua (product co *_goc, fact lech graph) -> SAI.

Chay:  python tests/test_build_core_defect_tram.py   (tu thu muc Backend). Khong goi Groq / MES.
Tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung bien
do. Khong dung toi sun_dw, sun_postgres hay _data.
"""
import io
import logging
import os
import secrets
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _core_base import IMAGE, insert, load_fixture, seed, sh, start_container  # noqa: E402
from _fact_base import ENV_KEYS, docker_ok, restore_env  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
CORE30 = "core_30_defect.sql"
DB = "raw_tms_20260918"
FAC = "FAC01"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def sql_dir(tmp, name, pairs):
    """Chep moi core_*.sql vao thu muc con cua `tmp` (mkdtemp cua bo), thay tung cap (a, b) trong core_30."""
    d = os.path.join(tmp, "sql_" + name)
    os.makedirs(d)
    for f in bc.sql_files():
        shutil.copy(f, d)
    p = os.path.join(d, CORE30)
    with open(p, encoding="utf-8") as fh:
        s = fh.read()
    for a, b in pairs:
        check("dot bien %s: tim thay %r" % (name, a), s.count(a) == 1)
        s = s.replace(a, b)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(s)
    return d


# ---------------------------------------------------------------------------- tinh (khong can docker)
_src = open(os.path.join(bc.SQL_DIR, CORE30), encoding="utf-8").read()
_code = " ".join("\n".join(ln.split("--", 1)[0] for ln in _src.lower().splitlines()).split())
check("core_30 nhanh part: chuyen / cong doan theo tram khi tram noi duoc chuyen",
      "case when wl.line_id is not null then wl.line_id else d.line_id end as line_id" in _code
      and "case when wl.line_id is not null then wp.process_id else d.process_id end as process_id" in _code
      and "on wp.process_id = w.process_id and wp.i_factory_code = w.pr_i_factory_code" in _code
      and "on wl.line_id = wp.line_id and wl.i_factory_code = wp.line_i_factory_code" in _code)
check("core_30: *_goc = gia tri tren dong (part), NULL (product)",
      "d.line_id as line_id_goc" in _code and "d.process_id as process_id_goc" in _code
      and "null::bigint as line_id_goc" in _code and "null::varchar as process_code_goc" in _code)
check("EXPECTED_TYPES co 4 cot *_goc",
      all("fact_defect.%s" % c in bc.EXPECTED_TYPES for c in ("line_id_goc", "line_code_goc", "process_id_goc",
                                                               "process_code_goc")))
_raw = bc._defect_line_raw_sql(FAC)
check("--check tinh lai tu raw, khong doc fact_defect / mes_core",
      "public.t_part_defect" in _raw and "fact_defect" not in _raw and "mes_core" not in _raw
      and "w.pr_i_factory_code" in _raw and "p.line_i_factory_code" in _raw)


def seed_tram(db):
    ins = lambda t, **kw: insert(db, t, FAC, **kw)  # noqa: E731
    ins("t_md_line", line_id=5, part_id=1, i_code="L05", i_name="Line 5", i_state="RUNNING")
    ins("t_md_process", process_id=50, line_id=5, i_code="P5", name="Proc 5", final_yn="Y", i_state="RUNNING")
    ins("t_md_work_station", workstation_id=500, process_id=50, i_code="W50", i_name="ws500", i_state="RUNNING")
    pa = part_ins(db)
    pa(3100, workstation_id=500)
    pa(3103, process_id=11, workstation_id=None)
    pa(3104, workstation_id=500, workstation_id_factory_code="DJVN1")


def part_ins(db):
    return lambda pid, **kw: insert(db, "t_part_defect", FAC, part_defect_id=pid, **dict(dict(
        line_id=1, process_id=10, material_id=40, prod_order_id=500, defect_qty=1.5, defect_date="2026-09-17",
        shift="D001001", defect_reason="R", action="A", i_state="RUNNING"), **kw))


def seed_mo_coi(db):
    ins = lambda t, **kw: insert(db, t, FAC, **kw)  # noqa: E731
    ins("t_md_process", process_id=51, line_id=77, i_code="P51", name="mo coi", final_yn="N", i_state="RUNNING")
    ins("t_md_work_station", workstation_id=501, process_id=99, i_code="W51", i_name="ws501", i_state="RUNNING")
    ins("t_md_work_station", workstation_id=502, process_id=51, i_code="W52", i_name="ws502", i_state="RUNNING")
    pa = part_ins(db)
    pa(3101, workstation_id=501)
    pa(3102, workstation_id=502)


ROWS_SQL = ("SELECT string_agg(concat_ws(':', src_id, coalesce(line_id::text, '-'), coalesce(line_code, '-'), "
            "coalesce(process_id::text, '-'), coalesce(process_code, '-'), coalesce(line_id_goc::text, '-'), "
            "coalesce(line_code_goc, '-'), coalesce(process_id_goc::text, '-'), coalesce(process_code_goc, '-')), ',' "
            "ORDER BY src_id) FROM mes_core.fact_defect WHERE source_table = 't_part_defect'")
ROWS_WANT = ("3000:1:L01:10:P1:1:L01:10:P1,3001:-:-:-:-:-:-:-:-,3100:5:L05:50:P5:1:L01:10:P1,"
             "3103:1:L01:11:P2:1:L01:11:P2,3104:1:L01:10:P1:1:L01:10:P1")


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_defect_tram_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_container(cname, check):
            return
        lr.psql("CREATE DATABASE %s" % DB)
        load_fixture(cname, DB, check)
        seed(DB, FAC)
        seed_tram(DB)
        q = lambda s: lr.psql(s, DB)  # noqa: E731

        bc.build_db(DB, FAC)
        got = q(ROWS_SQL)
        check("part: 3100 theo tram (5/L05, 50/P5), goc 1/10; khong tram / tram nha may khac -> giu; 3001 khong chuyen "
              "van NULL %s" % got, got == [ROWS_WANT])
        got = q("SELECT count(*) FILTER (WHERE num_nonnulls(line_id_goc, line_code_goc, process_id_goc, "
                "process_code_goc) > 0) || '/' || count(*) FROM mes_core.fact_defect WHERE level = 'product'")
        check("product: *_goc NULL ca 4 cot %s" % got, got[0].startswith("0/") and got[0] != "0/0")
        got = q("SELECT string_agg(column_name || ':' || data_type, ',' ORDER BY column_name) FROM "
                "information_schema.columns WHERE table_schema = 'mes_core' AND table_name = 'fact_defect' "
                "AND column_name LIKE '%\\_goc'")
        check("kieu cot *_goc %s" % got, got == ["line_code_goc:character varying,line_id_goc:bigint,"
                                                 "process_code_goc:character varying,process_id_goc:bigint"])
        got = q("SELECT string_agg(coalesce(line_code, '-') || ':' || rows || ':' || qty, ',' ORDER BY line_code) "
                "FROM mes_core.facts_daily_defect WHERE level = 'part' AND date = '2026-09-17'")
        check("facts_daily_defect gop theo chuyen moi: L05 1 dong 1.5 %s" % got,
              got and "L05:1:1.5" in got[0].split(","))

        st = {}
        e = bc.check_db(DB, FAC, st)
        check("--check DAT %s" % e, e == [])
        check("stats: 1 dong doi chuyen, 1 doi cong doan, lech 0/0 %s"
              % {k: st.get(k) for k in ("defect_line_moved", "defect_process_moved", "defect_line_diff")},
              st.get("defect_line_moved") == 1 and st.get("defect_process_moved") == 1
              and st.get("defect_line_diff") == (0, 0))
        kd = st.get("kg_defect") or {}
        check("kg_defect: 0 dong lech chuyen, gop lech 0/0 %s" % kd,
              kd.get("line_mismatch") == 0 and kd.get("ml_diff") == (0, 0))

        # ---- sua tay bang ket qua: --check phai SAI
        def tampered(name, sql, want):
            q(sql)
            e = bc.check_db(DB, FAC)
            check("%s -> --check SAI %s" % (name, e), any(x.startswith(want) for x in e))
            bc.build_db(DB, FAC)
        tampered("product co line_id_goc",
                 "UPDATE mes_core.fact_defect SET line_id_goc = 1 WHERE source_table = 't_process_defect' "
                 "AND src_id = (SELECT min(src_id) FROM mes_core.fact_defect WHERE source_table = 't_process_defect')",
                 "fact_defect 1 dong product co *_goc")
        tampered("3100 ve chuyen tren dong", "UPDATE mes_core.fact_defect SET line_id = 1, line_code = 'L01' "
                 "WHERE source_table = 't_part_defect' AND src_id = 3100", "fact_defect part lech phep tinh lai")
        tampered("3100 ve chuyen tren dong -> graph", "UPDATE mes_core.fact_defect SET line_id = 1, line_code = 'L01' "
                 "WHERE source_table = 't_part_defect' AND src_id = 3100", "kg_edge: 1 dong fact_defect co chuyen KHAC")

        # ---- dot bien core_30 tren ban sao: dung van qua, --check phai SAI
        def mutant(name, pairs, want_rows):
            d = sql_dir(tmp, name, pairs)
            bc.build_db(DB, FAC, sql_dir=d)
            got = q("SELECT string_agg(concat_ws(':', src_id, line_id, process_id, line_id_goc, process_id_goc), ',' "
                    "ORDER BY src_id) FROM mes_core.fact_defect WHERE source_table = 't_part_defect' AND src_id = 3100")
            e = bc.check_db(DB, FAC)
            check("dot bien %s: %s, --check SAI %s" % (name, got, e),
                  got == [want_rows] and any(x.startswith("fact_defect part lech phep tinh lai") for x in e))
        mutant("line_theo_dong",
               [("CASE WHEN wl.line_id IS NOT NULL THEN wl.line_id ELSE d.line_id END      AS line_id",
                 "d.line_id AS line_id")], "3100:1:50:1:10")
        mutant("process_theo_dong",
               [("CASE WHEN wl.line_id IS NOT NULL THEN wp.process_id ELSE d.process_id END AS process_id",
                 "d.process_id AS process_id")], "3100:5:10:1:10")
        mutant("goc_theo_tram",
               [("d.line_id                       AS line_id_goc",
                 "coalesce(wl.line_id, d.line_id) AS line_id_goc")], "3100:5:50:5:10")
        bc.build_db(DB, FAC)
        check("dung lai ban that -> --check DAT", bc.check_db(DB, FAC) == [] and q(ROWS_SQL) == [ROWS_WANT])

        # ---- pha cuoi: tram khong noi duoc chuyen -> giu chuyen / cong doan cua dong
        seed_mo_coi(DB)
        bc.build_db(DB, FAC)
        got = q(ROWS_SQL.replace("WHERE source_table", "WHERE src_id IN (3101, 3102) AND source_table"))
        check("tram 501 (cong doan khong co) / 502 (cong doan khong chuyen) -> giu 1/10, goc 1/10 %s" % got,
              got == ["3101:1:L01:10:P1:1:L01:10:P1,3102:1:L01:10:P1:1:L01:10:P1"])
        st = {}
        e = bc.check_db(DB, FAC, st)
        check("--check chi con loi dim_org cua tram mo coi (khong loi fact_defect / kg_edge) %s" % e,
              e == ["dim_org 4 workstation != t_md_work_station 6"])
        check("stats tram mo coi: van 1 dong doi chuyen, lech 0/0, graph 0 lech %s" % st.get("kg_defect"),
              st.get("defect_line_moved") == 1 and st.get("defect_line_diff") == (0, 0)
              and (st.get("kg_defect") or {}).get("line_mismatch") == 0
              and (st.get("kg_defect") or {}).get("ml_diff") == (0, 0))
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
