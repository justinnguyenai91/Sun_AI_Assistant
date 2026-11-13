# -*- coding: utf-8 -*-
"""B40c — kiem thu doc lap (tester): co lam hong canh khieu_nai / may_bao_tri.

Nen: _core_base.seed + seed_t duoi day. Ten DB mang ngay anh chup 31/12 (raw_*_20261231) -> is_future = ngay > 31/12,
ranh gioi nam 31/12 -> 01/01. Container tam sun_test_<ngau nhien>, thu muc mkdtemp xoa qua dung bien do. Khong dung
sun_dw, khong goi Groq / MES.
Ca phá:
  T1 as_of thieu / rong: _kg_edge_src_sql (moi rel) va _kg_edge_keys_sql -> CoreError; chi khieu_nai thi khong can.
  T2 bao tri ngay DUNG ngay anh chup (31/12) -> la canh; 01/01 nam sau -> tuong lai, khong canh.
  T3 phieu DELETED cung ngay -> khong vao fact, khong vao canh; HIDDEN cung ngay -> gop n_rows 2.
  T4 ngay co khoang trang dau/cuoi -> van la canh (core trim / tinh lai btrim cung nghia).
  T5 app_status chu thuong / co dau cach -> ma la, khong canh, WARNING in dung ma.
  T6 moc go-live DJVN 31/05 vs 01/06 (bao tri bi cat / giu; khieu nai GIU ca hai, co claim_before_go_live dung).
  T7 doi tac thi truong thuoc nha may khac (63, FAC02) CO trong danh muc -> canh + nut ton tai, --check sach.
  T8 cung (doi tac, vat tu, ngay) hai source iqc / market -> hai canh (level trong khoa).
  T9 khieu nai DELETED -> khong canh; vat tu nha may khac khong co -> khong canh.
  T10 cot moi o cuoi bang khong doi bang / rel cu: dung bang SQL cu (f6c3493, git archive vao mkdtemp) va SQL moi tren
      cung DB, md5 moi bang (tru cot moi) va kg_edge (tru hai rel moi) phai trung.
  T11 may trung (id, nha may) hai chuyen -> --check SAI (khong im lang nhan doi canh).
Chay: python tests/test_build_core_kg_b40c_tester.py (tu Backend).
"""
import io
import logging
import os
import secrets
import shutil
import subprocess
import sys
import tempfile

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from _core_base import insert, load_fixture, seed, sh, start_container  # noqa: E402
from _fact_base import ENV_KEYS, docker_ok, restore_env  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0
BASE_COMMIT = "f6c3493"


def check(name, cond, detail=None):
    global fails, n
    n += 1
    print(("DAT  " if cond else "SAI  ") + name + ("" if cond or detail is None else " | %s" % (detail,)))
    if not cond:
        fails += 1


class _Grab(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.recs = []

    def emit(self, record):
        self.recs.append(record)


def check_logged(db, fac):
    st, g = {}, _Grab()
    lv0, pr0 = bc.log.level, bc.log.propagate
    bc.log.addHandler(g)
    bc.log.setLevel(logging.DEBUG)
    bc.log.propagate = False
    try:
        e = bc.check_db(db, fac, st)
    finally:
        bc.log.removeHandler(g)
        bc.log.setLevel(lv0)
        bc.log.propagate = pr0
    return e, st, [(r.levelno, r.getMessage()) for r in g.recs]


def raises(fn):
    try:
        fn()
    except bc.CoreError:
        return True
    except Exception:  # noqa: BLE001
        return False
    return False


# ---- T1: as_of
check("T1 _kg_edge_src_sql moi rel, thieu as_of -> CoreError", raises(lambda: bc._kg_edge_src_sql("FAC01")))
check("T1 _kg_edge_keys_sql thieu as_of -> CoreError", raises(lambda: bc._kg_edge_keys_sql("DJVN1")))
check("T1 chi khieu_nai, thieu as_of -> khong loi, khong doc t_pm_result",
      "t_pm_result" not in bc._kg_edge_src_sql("FAC01", ("khieu_nai",)))
check("T1 as_of rong '' -> CoreError (khong de SQL vang loi DATE '')",
      raises(lambda: bc._kg_edge_src_sql("FAC01", ("may_bao_tri",), as_of="")))
check("T1 nha may la -> CoreError", raises(lambda: bc._kg_edge_src_sql("FAC02", ("khieu_nai",), as_of="2026-12-31")))

# ---- Vong 2 (tester 2): pha cach sua as_of / do phu tap goc rong
import datetime as _dt  # noqa: E402
check("V2 as_of datetime.date (khong phai chuoi) -> CoreError, khong vang loi khac",
      raises(lambda: bc._kg_edge_src_sql("FAC01", ("may_bao_tri",), as_of=_dt.date(2026, 12, 31))))
for _ok in ("2028-02-29", "2026-12-31", "2027-01-01", "2024-02-29"):
    _s = bc._kg_edge_src_sql("DJVN1", ("may_bao_tri",), as_of=_ok)
    check("V2 as_of hop le %s (nhuan / ranh nam) -> DATE '%s' trong SQL" % (_ok, _ok), "DATE '%s'" % _ok in _s)
for _bad in ("2027-02-29", "2100-02-29", "2026-12-32", "2026-00-10", "0000-01-01", "2026-09-18\n", "2026-09-18 ",
             "2026-09-18T00:00", "20260918", "２０２６-09-18", b"2026-09-18", "2026-09-18' OR 'a'='a"):
    check("V2 as_of rac %r -> CoreError" % (_bad,),
          raises(lambda b=_bad: bc._kg_edge_src_sql("FAC01", ("may_bao_tri",), as_of=b)))
check("V2 rels=None (moi rel) + as_of rac -> CoreError",
      raises(lambda: bc._kg_edge_src_sql("FAC01", None, as_of="2026-02-30")))
_s = bc._kg_edge_src_sql("FAC01", ("khieu_nai",), as_of="x' OR 'a'='a")
check("V2 chi khieu_nai + as_of rac: SQL khong mang as_of, khong doc t_pm_result",
      "x'" not in _s and "OR 'a'" not in _s and "t_pm_result" not in _s)
check("V2 factory None -> CoreError (khong AttributeError)",
      raises(lambda: bc._kg_edge_src_sql(None, ("khieu_nai",), as_of="2026-12-31")))
check("V2 _kg_edge_keys_sql as_of rac -> CoreError", raises(lambda: bc._kg_edge_keys_sql("FAC01", "2026-13-01")))
check("V2 _kg_edge_keys_sql as_of_date(raw_tms_20280229) -> SQL co DATE '2028-02-29'",
      "DATE '2028-02-29'" in bc._kg_edge_keys_sql("FAC01", bc.as_of_date("raw_tms_20280229")))


def _cm_fake(rows_c, rows_m, rows_o, fac):
    # _psql gia: tra lan luot cac truy van cua _check_kg_claim_maint (khong can DB); B40c3 them truy van thu 4 (phieu
    # khac nha may) -> rong
    seq = [rows_c, rows_m, rows_o, []]
    old, g = bc._psql, _Grab()
    lv0, pr0 = bc.log.level, bc.log.propagate
    bc._psql = lambda sql, db: seq.pop(0)
    bc.log.addHandler(g)
    bc.log.setLevel(logging.DEBUG)
    bc.log.propagate = False
    st = {}
    try:
        bc._check_kg_claim_maint("raw_djvn_20261231", st, fac)
    finally:
        bc._psql = old
        bc.log.removeHandler(g)
        bc.log.setLevel(lv0)
        bc.log.propagate = pr0
    return st.get("kg_claim_maint") or {}, [r.getMessage() for r in g.recs if r.levelno == logging.WARNING]


_cm, _wn = _cm_fake([], [], [], "DJVN1")
check("V2 DJVN1 ca hai tap goc rong -> cover DJVN1 hai rel (0, 0) + 2 WARNING %s" % _cm.get("cover"),
      _cm.get("cover") == {"DJVN1|khieu_nai": (0, 0), "DJVN1|may_bao_tri": (0, 0)}
      and sum("do phu thap: 0/0" in m for m in _wn) == 2)
_cm, _wn = _cm_fake(["FAC01|iqc|4|0|0|0|0|4|0", "FAC01|market|6|0|0|0|0|1|0"], [], [], "FAC01")
check("V2 khieu nai 5/10 (=50%%, khong duoi nguong) + bao tri rong -> chi WARNING bao tri %s" % _cm.get("cover"),
      _cm.get("cover") == {"FAC01|khieu_nai": (5, 10), "FAC01|may_bao_tri": (0, 0)}
      and [m for m in _wn if "do phu" in m] and all("may_bao_tri" in m for m in _wn if "do phu" in m))
_cm, _wn = _cm_fake(["DJVN1|iqc|2|0|0|0|0|2|0"], ["DJVN1|3|0|0|0|0|0|3"], [], "FAC01")
check("V2 goi voi nha may khac hang (FAC01) -> van giu so DJVN1, FAC01 0/0 canh bao %s" % _cm.get("cover"),
      _cm.get("cover", {}).get("DJVN1|khieu_nai") == (2, 2) and _cm.get("cover", {}).get("DJVN1|may_bao_tri") == (3, 3)
      and _cm.get("cover", {}).get("FAC01|khieu_nai") == (0, 0))
import inspect  # noqa: E402
check("V2 tham so factory truyen het chuoi goi: check_db -> _check_db_all -> _check_kg -> _check_kg_daily -> _check_kg_claim_maint",
      "_check_db_all(db, factory, stats)" in inspect.getsource(bc.check_db)
      # B40h: + bad_col (cot lech kieu) o cuoi chuoi goi
      and "_check_kg(db, stats, factory, bad_type, bad_col)" in inspect.getsource(bc._check_db_all)
      and "_check_kg_daily(db, stats, bad_type, factory, bad_col)" in inspect.getsource(bc._check_kg)
      and "_check_kg_claim_maint(db, stats, factory)" in inspect.getsource(bc._check_kg_daily))


def seed_t(db, fac):
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731
    ins("t_partner_code", i_partner_code_id=63, i_code="PT63", i_national_name="Khach FAC02", i_state="RUNNING",
        i_factory_code="FAC02")
    ins("t_maintenance_equipment", maintenance_equipment_id=50, equipment_id=30, pm_schedule_id=50, i_state="RUNNING")

    def pm(pid, d, st="D018003", **kw):
        ins("t_pm_result", **dict(dict(pm_result_id=pid, pm_no="PM%d" % pid, maintenance_equipment_id=50,
                                       actual_pm_date=d, pm_plan_date=None, app_status=st, i_state="RUNNING"), **kw))
    pm(12200, "2026-12-31")
    pm(12201, "2027-01-01")
    pm(12202, "2026-12-31", i_state="DELETED")
    pm(12203, "2026-12-31", i_state="HIDDEN")
    pm(12204, " 2026-12-30 ", "D018002")
    pm(12205, "2026-12-30", "d018001")
    pm(12206, "2026-12-30", "D018001 ")
    pm(12207, "2026-05-31")
    pm(12208, "2026-06-01")
    cl = dict(i_state="RUNNING")
    ins("t_market_defect", market_defect_id=15100, open_claim_date="2026-12-31", material_master_id=40,
        partner_code_id=63, partner_factory_code="FAC02", **cl)
    ins("t_market_defect", market_defect_id=15101, open_claim_date="2027-01-01", material_master_id=40,
        partner_code_id=60, **cl)
    ins("t_market_defect", market_defect_id=15102, open_claim_date="2026-05-31", material_master_id=41,
        partner_code_id=60, **cl)
    ins("t_market_defect", market_defect_id=15103, open_claim_date="2026-06-01", material_master_id=41,
        partner_code_id=60, **cl)
    # B40c2: iqc tro vao linh kien (part_id) — dat linh kien 41 de giu canh 60 -> 41 cua ca T8
    ins("t_iqc_defect_report", iqc_defect_report_id=15104, open_claim_date=None, checking_date="2026-05-31",
        material_id=41, part_id=41, supplier_id=60, **cl)
    ins("t_pqc_defect", i_pqc_defect_id=15105, i_defect_date="2026-12-31", i_material_defect_id=40, i_supplier_id=None,
        **cl)
    ins("t_iqc_defect_report", iqc_defect_report_id=15106, open_claim_date="2026-12-31", material_id=40, supplier_id=60,
        i_state="DELETED")
    ins("t_market_defect", market_defect_id=15107, open_claim_date="2026-12-31", material_master_id=40,
        material_factory_code="FAC02", partner_code_id=60, **cl)


def edges(q, rel):
    return sorted(q("SELECT concat_ws('|', src_type, src_id, dst_type, dst_id, first_date, n_rows, "
                    "coalesce(shift, '-'), shift_defaulted, coalesce(level, '-')) FROM mes_core.kg_edge "
                    "WHERE rel = '%s' AND first_date >= '2026-05-01'" % rel))


CLAIM = sorted(["partner|60|material|40|2027-01-01|1|-|f|market",
                "partner|60|material|41|2026-05-31|1|-|f|iqc",
                "partner|60|material|41|2026-05-31|1|-|f|market",
                "partner|60|material|41|2026-06-01|1|-|f|market",
                "partner|63|material|40|2026-12-31|1|-|f|market"])
MAINT_T = sorted(["line|1|equipment|30|2026-12-31|2|-|f|D018003",
                  "line|1|equipment|30|2026-12-30|1|-|f|D018002",
                  "line|1|equipment|30|2026-05-31|1|-|f|D018003",
                  "line|1|equipment|30|2026-06-01|1|-|f|D018003"])
MAINT_D = [x for x in MAINT_T if "2026-05-31" not in x]


# MUSE-42-FIX round 3: kg_node / kg_edge are compared ONLY on what the old
# build already had, taken from the old build's own rows (never a handwritten
# list). The 4.2 trees add both phan_loai edges and new chua edges
# (stock>zone>bin, work_form>shift_info, work_station>equipment), so filtering
# by one rel name or one tree role is not enough. A node type that appears
# only in the new build must still be a KG tree type, i.e. an endpoint of a
# chua/phan_loai pair in KG_TREE_RELS, otherwise the check below fails.
_TREE_NODE_TYPES = {t for (p, c) in bc.KG_TREE_RELS for t in (p, c)}


def _node_filter(types):
    return "WHERE node_type IN (%s)" % ", ".join("'%s'" % t.replace("'", "''") for t in sorted(types))


def _triple_clause(triples):
    return "(src_type, rel, dst_type) IN (%s)" % ", ".join(
        "('%s', '%s', '%s')" % tuple(x.replace("'", "''") for x in tr) for tr in sorted(triples))


def table_md5(q, cols_by_table, extra_where=None):
    out = {}
    for t, cols in sorted(cols_by_table.items()):
        w = (extra_where or {}).get(t, "")
        out[t] = q("SELECT count(*) || ':' || coalesce(md5(string_agg(x, E'\\n' ORDER BY x)), '-') FROM "
                   "(SELECT concat_ws('|', %s) AS x FROM mes_core.%s %s) z"
                   % (", ".join("coalesce(%s::text, '<N>')" % lr._q(c) for c in cols), t, w))[0]
    return out


def columns(q):
    rows = q("SELECT table_name || '|' || string_agg(column_name, ',' ORDER BY ordinal_position) FROM "
             "information_schema.columns WHERE table_schema = 'mes_core' GROUP BY table_name")
    return {r.split("|")[0]: r.split("|")[1].split(",") for r in rows}


def build_db_old(root, db, fac, sql_dir):
    # Build with build_core from the old commit checkout (root), not this
    # checkout's build_core: old SQL has no @@SINH markers and the current
    # loader requires exactly one of each, so current loader + old SQL
    # fails with marker count=0.
    code = ("import sys; sys.path.insert(0, sys.argv[1]); "
            "from app.dw import build_core as _bc; "
            "_bc.build_db(sys.argv[2], sys.argv[3], sql_dir=sys.argv[4])")
    r = subprocess.run([sys.executable, "-c", code, root, db, fac, sql_dir],
                       capture_output=True, text=True, cwd=root)
    check("build_db old commit %s %s: %s" % (db, fac, r.stderr[-200:]),
          r.returncode == 0)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    old_dir = tempfile.mkdtemp(prefix="sun_test_b40c_old_")
    try:
        # SQL cua commit nen (truoc B40c) -> thu muc tam
        arc = subprocess.run(["git", "-C", BACKEND, "archive", BASE_COMMIT, "app"], capture_output=True)
        check("git archive %s app" % BASE_COMMIT, arc.returncode == 0)
        subprocess.run(["tar", "-x", "-C", old_dir], input=arc.stdout, check=True)
        old_sql = os.path.join(old_dir, "app", "dw", "sql")
        check("SQL cu khong co core_98_kg_n6", not os.path.exists(os.path.join(old_sql, "core_98_kg_n6.sql")))

        if not start_container(cname, check):
            return
        dbs = {"FAC01": "raw_tms_20261231", "DJVN1": "raw_djvn_20261231"}
        for fac, db in dbs.items():
            lr.psql("CREATE DATABASE %s" % db)
            load_fixture(cname, db, check)
            seed(db, fac)
            seed_t(db, fac)
        T, D = dbs["FAC01"], dbs["DJVN1"]

        # ---- T10: SQL cu vs SQL moi, cung DB
        for fac, db in dbs.items():
            q = lambda s, db=db: lr.psql(s, db)  # noqa: E731
            build_db_old(old_dir, db, fac, old_sql)
            cold = columns(q)
            # B40g3 doi CO Y luat fact_inspection.first_ng (ng_qty > 0, luat chu SP 30/09) -> bo rieng cot do khoi
            # phep so md5; moi cot / bang khac van phai trung SQL cu
            # B09c2b2 doi CO Y ma ton kho / bao tri sang ma danh muc qua material_id -> bo cot
            # fact_stock_month.material_code (gop nhom doi theo thi cac cot con lai van lech -> van bat)
            bo = (("fact_inspection", "first_ng"), ("fact_stock_month", "material_code"))
            cmp = {t: [c for c in v if (t, c) not in bo] for t, v in cold.items()}
            old_types = set(q("SELECT DISTINCT node_type FROM mes_core.kg_node ORDER BY 1"))
            old_triples = set(tuple(r.split("|")) for r in q("SELECT DISTINCT src_type || '|' || rel || '|' || dst_type FROM mes_core.kg_edge ORDER BY 1"))
            old_node_filter = _node_filter(old_types)
            old_triple = _triple_clause(old_triples)
            m_old = table_md5(q, cmp, {"kg_node": old_node_filter, "kg_edge": "WHERE " + old_triple})
            bc.build_db(db, fac)
            # B09c2a them CO Y bang fact_stock_period (ton theo ky) — ngoai pham vi phep so SQL cu / moi nay
            # B10b-0c them CO Y bang fact_serial_verification (xac nhan lap rap) — cung ngoai pham vi phep so nay
            # B10b-1a them CO Y hai bang kg_tt_node / kg_tt_edge (graph thuc the) — cung ngoai pham vi phep so nay
            # LEAD-44 them CO Y bang fact_scan_all_process (quet moi cong doan) — cung ngoai pham vi phep so nay
            # KHOAN-412 / KHOAN-76 add new tables fact_shift_workforce, fact_serial_lot, fact_serial_defect on purpose — also out of scope
            cnew = {t: v for t, v in columns(q).items()
                    if t not in (bc.STOCK_PERIOD_TABLE, bc.SV_TABLE, bc.SW_TABLE, bc.LOT_TABLE, bc.SERIAL_DEFECT_TABLE)
                    + bc.KG_TT_TABLES + bc.SCAN_ALL_TABLES}
            added = {t: [c for c in cnew.get(t, []) if c not in cold.get(t, [])] for t in cnew}
            added = {t: v for t, v in added.items() if v}
            check("T10 %s: chi them cot partner_id + part_id (B40c2) / line_id, o CUOI bang, khong bang moi / mat bang %s"
                  % (fac, added),
                  # B08b them CO Y tact_sec + 2 tu so OP (o cuoi bang, cot cu md5 van phai trung)
                  set(cnew) == set(cold) and added == {"fact_quality_claim": ["partner_id", "part_id"],
                                                       "fact_maintenance": ["line_id"],
                                                       "fact_production_order": ["tact_sec"],
                                                       "facts_daily_line_oee": ["ideal_minutes", "no_tact_qty"],
                                                       # B09d4b them CO Y tu / mau avgTactTime (o cuoi bang)
                                                       "facts_daily_po": ["tact_sum", "tact_po_count"]}
                  and all(cnew[t][:len(cold[t])] == cold[t] for t in cold))
            # MUSE-42-FIX round 3: the new build is compared on the old types /
            # old triples only (same filters as m_old); new tree edges are
            # covered by test_mo_hinh_mien and test_mhm_p2a_v2, not here.
            m_new = table_md5(q, cmp, {"kg_edge": "WHERE rel NOT IN ('khieu_nai', 'may_bao_tri', 'phan_loai') AND " + old_triple,
                                   "kg_node": old_node_filter})
            new_types = set(q("SELECT DISTINCT node_type FROM mes_core.kg_node ORDER BY 1"))
            check("T10 %s: new kg_node types only KG tree types %s" % (fac, sorted(new_types - old_types)),
                  bool(old_types) and bool(old_triples) and (new_types - old_types) <= _TREE_NODE_TYPES,
                  sorted(new_types - old_types))
            m_old_kg = m_old.get("kg_edge")
            diff = sorted(t for t in cold if m_old[t] != m_new[t])
            check("T10 %s: md5 moi bang (cot cu) trung SQL cu; kg_edge tru rel moi trung (%s -> %s) %s"
                  % (fac, m_old_kg, m_new.get("kg_edge"), diff), diff == [] and len(cold) > 20 and bool(old_types))

        # ---- canh
        for fac, db, maint in (("FAC01", T, MAINT_T), ("DJVN1", D, MAINT_D)):
            q = lambda s, db=db: lr.psql(s, db)  # noqa: E731
            e, st, logs = check_logged(db, fac)
            check("%s --check sach %s" % (fac, [x[:200] for x in e][:3]), e == [])
            got = edges(q, "may_bao_tri")
            check("T2/T3/T4/T5/T6 %s may_bao_tri: 31/12 la canh (n2 gop HIDDEN, bo DELETED), 01/01 tuong lai, trim, "
                  "ma la bo; DJVN cat 31/05 giu 01/06 %s" % (fac, got), got == maint)
            fm = q("SELECT string_agg(src_id || ':' || coalesce(is_future::text, '-'), ',' ORDER BY src_id) "
                   "FROM mes_core.fact_maintenance WHERE src_id BETWEEN 12200 AND 12206")
            check("T2/T3 %s fact_maintenance is_future: 31/12 false, 01/01 true, DELETED vang %s" % (fac, fm),
                  fm == ["12200:false,12201:true,12203:false,12204:false,12205:false,12206:false"])
            got = edges(q, "khieu_nai")
            check("T6/T7/T8/T9 %s khieu_nai: (63,FAC02) thanh canh, iqc + market cung ngay la hai canh, 31/05 + 01/06 "
                  "deu giu %s" % (fac, got), got == CLAIM)
            check("T7 %s nut partner 63 ton tai, khong canh treo (kg_dangling 0)" % fac,
                  q("SELECT count(*) FROM mes_core.kg_node WHERE node_type = 'partner' AND node_id = 63") == ["1"]
                  and st.get("kg_dangling") == 0)
            gl = q("SELECT string_agg(source || ':' || src_id || ':' || claim_before_go_live, ',' ORDER BY src_id) "
                   "FROM mes_core.fact_quality_claim WHERE src_id IN (15102, 15103, 15104)")
            want = ("market:15102:true,market:15103:false,iqc:15104:true" if fac == "DJVN1"
                    else "market:15102:false,market:15103:false,iqc:15104:false")
            check("T6 %s claim_before_go_live ranh 31/05 / 01/06 %s" % (fac, gl), gl == [want])
            cm = st.get("kg_claim_maint") or {}
            mt = (cm.get("maint") or {}).get(fac, {})
            check("T5 %s status_odd dem dung tung ma (chu thuong, dau cach) %s" % (fac, mt.get("status_odd")),
                  mt.get("status_odd") == {"d018001": 1, "D018001 ": 1})
            wn = [m for lv, m in logs if lv == logging.WARNING]
            check("T5 %s WARNING ma la" % fac, any("app_status ngoai" in m and "d018001 1 phieu" in m for m in wn))
            ks = st.get("kg_sum") or {}
            check("%s cong nguoc 0/0 hai rel %s" % (fac, {r: ks.get(r) for r in bc.KG_REL_CLAIM_MAINT}),
                  all((ks.get(r) or (1, 1))[:2] == (0, 0) for r in bc.KG_REL_CLAIM_MAINT)
                  and st.get("kg_edge_diff") == (0, 0))
            cl = cm.get("claim") or {}
            check("T9 %s pqc 15105 khong doi tac -> no_partner; market 15107 vat tu FAC02 -> no_material %s"
                  % (fac, {k: v for k, v in cl.items() if "pqc" in k or "market" in k}),
                  cl.get("%s|pqc" % fac, {}).get("no_partner", 0) >= 1
                  and cl.get("%s|market" % fac, {}).get("no_material", 0) >= 1
                  and q("SELECT count(*) FROM mes_core.fact_quality_claim WHERE src_id = 15106") == ["0"])

        # ---- bang khieu nai rong (sua tay mes_core roi tra lai): khong vang loi, do phu bao tri van in
        q = lambda s: lr.psql(s, T)  # noqa: E731
        q("CREATE TABLE public.zz_claim_bak AS SELECT * FROM mes_core.fact_quality_claim")
        q("DELETE FROM mes_core.fact_quality_claim")
        try:
            e, st, logs = check_logged(T, "FAC01")
        finally:
            q("INSERT INTO mes_core.fact_quality_claim SELECT * FROM public.zz_claim_bak")
            q("DROP TABLE public.zz_claim_bak")
        cm = st.get("kg_claim_maint") or {}
        check("bang khieu nai rong: _check_kg_claim_maint khong vang, claim rong, bao tri van dem %s"
              % {k: v for k, v in cm.items() if k != "maint"},
              cm.get("claim") == {} and "FAC01" in (cm.get("maint") or {}))
        wn = [m for lv, m in logs if lv == logging.WARNING]
        check("bang khieu nai rong -> co WARNING do phu khieu_nai (docstring: tap goc rong -> WARNING)",
              any("khieu_nai do phu" in m for m in wn))
        check("tra lai -> sach", bc.check_db(T, "FAC01") == [])

        # ---- V2: DJVN1 bang bao tri rong qua check_db that -> factory DJVN1 di het chuoi goi, 0/0 + WARNING
        qd = lambda s: lr.psql(s, D)  # noqa: E731
        qd("CREATE TABLE public.zz_pm_bak AS SELECT * FROM mes_core.fact_maintenance")
        qd("DELETE FROM mes_core.kg_edge WHERE rel = 'may_bao_tri'")
        qd("DELETE FROM mes_core.fact_maintenance")
        try:
            e, st, logs = check_logged(D, "DJVN1")
        finally:
            qd("INSERT INTO mes_core.fact_maintenance SELECT * FROM public.zz_pm_bak")
            qd("DROP TABLE public.zz_pm_bak")
        cv = (st.get("kg_claim_maint") or {}).get("cover") or {}
        check("V2 DJVN1 fact_maintenance rong -> cover DJVN1|may_bao_tri (0, 0), khieu_nai van dem %s" % cv,
              cv.get("DJVN1|may_bao_tri") == (0, 0) and (cv.get("DJVN1|khieu_nai") or (0, 0))[1] > 0
              and not any(k.startswith("FAC01|") or k.startswith("|") for k in cv))
        check("V2 DJVN1 bao tri rong -> WARNING 'DJVN1 may_bao_tri do phu thap: 0/0'",
              any(lv == logging.WARNING and "DJVN1 may_bao_tri do phu thap: 0/0" in m for lv, m in logs))
        bc.build_db(D, "DJVN1")
        check("V2 DJVN1 dung lai -> sach", bc.check_db(D, "DJVN1") == [])

        # ---- T11: may 30 trung (id, nha may) voi chuyen 2 -> phai SAI, khong im lang nhan canh
        insert(T, "t_md_equipment_id", "FAC01", i_equipment_id_id=30, i_equipment_code_id=20, i_equipment_group_id=1,
               i_code="EQ30", i_name="may 30 ban lap", i_state="RUNNING", i_equipment_line_id=2)
        try:
            bc.build_db(T, "FAC01")
            e = bc.check_db(T, "FAC01")
        except bc.CoreError as ex:
            e = ["loi dung: %s" % str(ex)[-200:]]
        check("T11 may trung (id, nha may) hai chuyen -> --check SAI %s" % [x[:160] for x in e][:3], e != [])
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(old_dir, ignore_errors=True)


if __name__ == "__main__":
    if docker_ok():
        docker_part()
    else:
        check("docker co san", False)
    print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n))
    sys.exit(1 if fails else 0)
