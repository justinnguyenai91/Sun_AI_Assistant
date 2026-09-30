# -*- coding: utf-8 -*-
"""B40c — canh khieu_nai (doi tac -> vat tu, level = source) va may_bao_tri (chuyen -> may, level = ma app_status)
trong kg_edge; cot moi fact_quality_claim.partner_id / fact_maintenance.line_id (cuoi bang).

Nen: _core_base.seed + seed_b40c duoi day, hai DB raw (TMS / DJVN, anh chup 18/09 -> is_future = ngay > 18/09).
Container tam sun_test_<ngau nhien>, thu muc mkdtemp xoa qua dung bien do. Khong dung sun_dw, khong goi Groq / MES.
Them (ca hai nha may, cung id):
  doi tac 62 (TRUNG ma PT60 cua 60); may 32 o chuyen 2, TRUNG ma EQ30 cua may 30; may 34 gan chuyen (1, FAC02) -> khong
  noi duoc chuyen. Bang noi 32 -> may 30 (BAY: id bang noi 32 = id may 32 o chuyen 2 — noi thang se ra sai may / sai
  chuyen), 40 -> may 32, 41 -> may 34.
  bao tri: 12100 + 12101 (bang noi 32, 15/09, D018003) -> MOT canh n_rows 2; 12102 cung ngay D018001 -> canh rieng;
     12103 (bang noi 40, 16/09, D018002) -> chuyen 2 -> may 32; 12104 ngay 2027 (tuong lai) -> khong canh; 12105 may 34
     khong chuyen; 12106 khong ngay; 12107 app_status la D018009; 12108 app_status NULL; 12109 bang noi 31 (DELETED van
     dung) 17/09 D018004. DJVN them 12110 ngay 20/05 (truoc moc -> cat khoi fact).
  khieu nai: iqc 15000 + 15001 (ngay kiem thay ngay khieu nai rong) 60 -> linh kien 41 10/09 -> MOT canh n2; iqc 15002
     62 -> linh kien 40 (trung ma, rieng id); pqc 15003 60 -> 40 10/09 -> canh RIENG level pqc; pqc 15004 khong vat tu; market 15005 61 ->
     40 15/03 (DJVN: claim_before_go_live, VAN thanh canh); market 15006 ngay rac; market 15007 doi tac (60, FAC02);
     iqc 15008 DELETED; iqc 15009 NCC (62, FAC02) khong noi duoc.
  B40c2 (luat chu SP 30/09: iqc -> LINH KIEN part_id, market / pqc -> material_id): iqc 15000/15001 vat tu 40 linh kien
     41 -> canh 60 -> 41; 15002 vat tu 41 linh kien 40 -> canh 62 -> 40; 15010 linh kien NULL, 15011 linh kien (41, FAC02)
     -> khong canh, dem no_material.
Dot bien du lieu (sua tay mes_core roi tra lai) va dot bien SQL (core_65 noi may thang bang maintenance_equipment_id,
n6 bo is_future / partner_id IS NOT NULL / iqc quay lai material_id, core_93 lay supplier_id tho / part_id = vat tu)
-> --check SAI.
Chay: python tests/test_build_core_kg_b40c.py (tu Backend).
"""
import io
import logging
import os
import secrets
import shutil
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


def check(name, cond):
    global fails, n
    n += 1
    print(("DAT  " if cond else "SAI  ") + name)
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


def _code(name):
    with open(os.path.join(bc.SQL_DIR, name), encoding="utf-8") as f:
        return " ".join(" ".join(ln.split("--", 1)[0] for ln in f.read().splitlines()).split())


# ---- phan thuan
_n6 = _code("core_98_kg_n6.sql")
_ins6 = _n6.split("INSERT INTO mes_core_new.kg_edge")[1:]
check("core_98_kg_n6 dung 2 INSERT, khong nhac ng_qty / ma (partner_code / equipment_code chi o dieu kien)",
      len(_ins6) == 2 and "ng_qty" not in _n6 and "partner_code" not in _n6 and "line_code" not in _n6)
for _rel, _a, _fact, _grp, _lv, _src in (
        ("khieu_nai", "c", "fact_quality_claim",
         "GROUP BY c.partner_id, (CASE WHEN c.source = 'iqc' THEN c.part_id ELSE c.material_id END), c.date, c.source;",
         "c.source::text", "'partner'::text, c.partner_id::bigint"),
        ("may_bao_tri", "p", "fact_maintenance", "GROUP BY p.line_id, p.equipment_id, p.date, p.app_status;",
         "p.app_status::text", "'line'::text, p.line_id::bigint")):
    _s = [x for x in bc.KG_EDGE_SUM if x[0] == _rel]
    _i = [x for x in _ins6 if "'%s'::text" % _rel in x]
    check("KG_EDGE_SUM %s: WHERE giong tung byte core_98_kg_n6, khoa (ngay, level, hai dau), khong ca" % _rel,
          len(_s) == 1 and len(_i) == 1 and _s[0][1] == _fact
          and _i[0].split(" WHERE ", 1)[1].split(" GROUP BY", 1)[0] == _s[0][3].replace("{a}", _a)
          and "FROM mes_core_new.%s %s WHERE" % (_fact, _a) in _i[0] and _grp in _i[0] and _src in _i[0]
          and ("count(*)::bigint, %s.date, %s.date, 'su_kien'::text, NULL::integer, NULL::text, false, %s FROM"
               % (_a, _a, _lv)) in _i[0]
          and [e for e, _f in _s[0][2]] == ["first_date", "level", "src_id", "dst_id"])
# B40c2 (luat chu SP 30/09): dich khieu_nai iqc = linh kien (part_id), pqc / market = material_id — MOT bieu thuc
# dung chung cho SELECT / WHERE / GROUP BY cua n6, khoa cong nguoc va dem no_material
_dst = bc.KG_CLAIM_DST.replace("{a}", "c")
_ik = [x for x in _ins6 if "'khieu_nai'::text" in x]
check("B40c2 KG_CLAIM_DST: iqc -> part_id, con lai material_id; n6 dung dung bieu thuc o SELECT + WHERE + GROUP BY",
      bc.KG_CLAIM_DST == "(CASE WHEN {a}.source = 'iqc' THEN {a}.part_id ELSE {a}.material_id END)"
      and len(_ik) == 1 and _ik[0].count(_dst) == 3 and "'material'::text, %s::bigint," % _dst in _ik[0]
      and "WHERE c.date IS NOT NULL AND %s IS NOT NULL AND" % _dst in _ik[0]
      and "c.material_id IS NOT NULL" not in _ik[0] and "GROUP BY c.partner_id, c.material_id" not in _ik[0])
check("B40c2 KG_EDGE_SUM khieu_nai: dst_id = KG_CLAIM_DST, _KG_CLAIM_OK loc KG_CLAIM_DST IS NOT NULL",
      dict([x for x in bc.KG_EDGE_SUM if x[0] == "khieu_nai"][0][2]).get("dst_id") == bc.KG_CLAIM_DST
      and (bc.KG_CLAIM_DST + " IS NOT NULL") in bc._KG_CLAIM_OK and "{a}.material_id IS NOT NULL" not in bc._KG_CLAIM_OK)
_ck = bc._kg_edge_src_sql("FAC01", ("khieu_nai",))
_br = {b.split("::text AS s", 1)[0].split("SELECT ")[-1]: b for b in _ck.split(" UNION ALL ")}
check("B40c2 tinh lai doc lap: nhanh iqc lay linh kien (part_id, part_factory_code), pqc / market lay vat tu; khong "
      "doc part_id cua core, khong CASE source %s" % sorted(_br),
      "(part_id, part_factory_code) IN" in _br.get("'iqc'", "")
      and "(material_id, material_factory_code) IN" not in _br.get("'iqc'", "")
      and "(i_material_defect_id, i_material_defect_factory_code) IN" in _br.get("'pqc'", "")
      and "(material_master_id, material_factory_code) IN" in _br.get("'market'", "")
      and "part_id" not in _br.get("'pqc'", "") + _br.get("'market'", "") and "source = 'iqc'" not in _ck)
check("B40c2 chi khieu_nai: khong dung truy van bao tri (khong ngay gia 1970-01-01)",
      "t_pm_result" not in _ck and "1970" not in _ck
      and bc._kg_claim_maint_src_sql("FAC01", None)[1] is None
      and "DATE '2026-09-18'" in bc._kg_claim_maint_src_sql("FAC01", "2026-09-18")[1])
_cmsrc = __import__("inspect").getsource(bc._check_kg_claim_maint)
check("B40c2 _check_kg_claim_maint: no_material dem theo KG_CLAIM_DST (khong con material_id IS NULL)",
      "dst=_kg_sub(KG_CLAIM_DST, \"f\")" in _cmsrc and "f.material_id IS NULL" not in _cmsrc)
check("khai bao: KG_RELS / TIME / DAILY / NO_SHIFT / N_ROWS / LEVEL cho hai rel moi",
      ("partner", "khieu_nai", "material") in bc.KG_RELS and ("line", "may_bao_tri", "equipment") in bc.KG_RELS
      and bc.KG_REL_CLAIM_MAINT == ("khieu_nai", "may_bao_tri")
      and all(bc.KG_REL_TIME.get(r) == "su_kien" and r in bc.KG_REL_DAILY and r in bc.KG_REL_NO_SHIFT
              and r not in bc.KG_REL_SHIFT_OPTIONAL and bc.KG_REL_N_ROWS.get(r) for r in bc.KG_REL_CLAIM_MAINT)
      and bc.KG_REL_N_ROWS["khieu_nai"].startswith("so phieu khieu nai") and "CUNG source" in bc.KG_REL_N_ROWS["khieu_nai"]
      and bc.KG_REL_N_ROWS["may_bao_tri"].startswith("so phieu bao tri")
      and bc.KG_REL_LEVEL["khieu_nai"] == ("iqc", "pqc", "market")
      and bc.KG_REL_LEVEL["may_bao_tri"] == ("D018001", "D018002", "D018003", "D018004"))
check("level cua moi rel khong giao nhau (source / app_status / ma QC / muc loi khong lan nghia)",
      len(set(bc.KG_REL_LEVEL["khieu_nai"]) | set(bc.KG_REL_LEVEL["may_bao_tri"]))
      == 7 and not (set(bc.KG_REL_LEVEL["khieu_nai"]) | set(bc.KG_REL_LEVEL["may_bao_tri"]))
      & {v for r, vs in bc.KG_REL_LEVEL.items() if r not in bc.KG_REL_CLAIM_MAINT for v in vs})
check("dieu kien canh: khieu nai KHONG loc claim_before_go_live; bao tri is_future = false + equipment_code (khong "
      "equipment_id cua bang noi)",
      "claim_before_go_live" not in bc._KG_CLAIM_OK and "{a}.is_future = false" in bc._KG_MAINT_OK
      and "{a}.equipment_code IS NOT NULL" in bc._KG_MAINT_OK and "equipment_id" not in bc._KG_MAINT_OK
      and bc._KG_MAINT_OK.endswith("{a}.app_status IN (%s)" % bc._lits(bc.KG_REL_LEVEL["may_bao_tri"]))
      and bc._KG_CLAIM_OK.endswith("{a}.source IN (%s)" % bc._lits(bc.KG_REL_LEVEL["khieu_nai"])))
for _fac in ("FAC01", "DJVN1"):
    _k = bc._kg_edge_src_sql(_fac, bc.KG_REL_CLAIM_MAINT, as_of="2026-09-18")
    check("%s: tinh lai doc raw (ba bang khieu nai + t_pm_result qua bang noi), khong doc fact cua core" % _fac,
          "public.\"t_iqc_defect_report\"" in _k and "public.\"t_market_defect\"" in _k
          and "public.t_pm_result" in _k and "public.t_maintenance_equipment me" in _k
          and "fact_quality_claim" not in _k and "fact_maintenance" not in _k and "partner_id" not in _k
          and "is_future" not in _k and "DATE '2026-09-18'" in _k
          and ("DATE '2026-06-01'" in _k) == (_fac == "DJVN1"))
# Vong 2 (tester): as_of rong / rac / dung dang ma khong co that tung sinh DATE '' -> loi psql giua --check
for _bad in (None, "", "rac", "2026-9-18", "2026-02-30", " 2026-09-18", 20260918):
    try:
        bc._kg_edge_src_sql("FAC01", ("may_bao_tri",), as_of=_bad)
        check("may_bao_tri as_of %r -> CoreError" % (_bad,), False)
    except bc.CoreError:
        check("may_bao_tri as_of %r -> CoreError" % (_bad,), True)
check("khieu_nai khong can as_of (khong co luat is_future)",
      "khieu_nai" in bc._kg_edge_src_sql("FAC01", ("khieu_nai",), as_of=""))
check("kieu cot moi", bc.EXPECTED_TYPES.get("fact_quality_claim.partner_id") == frozenset({"bigint"})
      and bc.EXPECTED_TYPES.get("fact_quality_claim.part_id") == frozenset({"bigint"})
      and bc.EXPECTED_TYPES.get("fact_maintenance.line_id") == frozenset({"bigint"}))
check("phep tinh lai fact so ca cot moi",
      "li.lid AS ln FROM w" in bc._pm_keys_sql("FAC01", "2026-09-18") and "line_id AS ln FROM" in
      bc._pm_keys_sql("FAC01", "2026-09-18") and "pt.pid AS pa, mk.mid AS pk FROM x" in bc._claim_keys_sql("FAC01")
      and "partner_id AS pa, part_id AS pk FROM" in bc._claim_keys_sql("FAC01")
      and "(part_id, part_factory_code)" not in bc._claim_keys_sql("FAC01")
      and "part_id AS kid, part_factory_code AS kf" in bc._claim_keys_sql("FAC01"))


def seed_b40c(db, fac):
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731
    ins("t_partner_code", i_partner_code_id=62, i_code="PT60", i_national_name="Cong ty A trung ma", i_state="RUNNING")
    ins("t_md_equipment_id", i_equipment_id_id=32, i_equipment_code_id=20, i_equipment_group_id=1, i_code="EQ30",
        i_name="may 32 trung ma", i_state="RUNNING", i_equipment_line_id=2)
    ins("t_md_equipment_id", i_equipment_id_id=34, i_equipment_code_id=20, i_equipment_group_id=1, i_code="EQ34",
        i_name="may 34", i_state="RUNNING", i_equipment_line_id=1, line_i_factory_code="FAC02")
    ins("t_maintenance_equipment", maintenance_equipment_id=32, equipment_id=30, pm_schedule_id=50, i_state="RUNNING")
    ins("t_maintenance_equipment", maintenance_equipment_id=40, equipment_id=32, pm_schedule_id=50, i_state="RUNNING")
    ins("t_maintenance_equipment", maintenance_equipment_id=41, equipment_id=34, pm_schedule_id=50, i_state="RUNNING")

    def pm(pid, mid, d, st="D018003", **kw):
        ins("t_pm_result", **dict(dict(pm_result_id=pid, pm_no="PM%d" % pid, maintenance_equipment_id=mid,
                                       actual_pm_date=d, pm_plan_date=d, app_status=st, i_state="RUNNING"), **kw))
    pm(12100, 32, "2026-09-15")
    pm(12101, 32, "2026-09-15")
    pm(12102, 32, "2026-09-15", "D018001")
    pm(12103, 40, "2026-09-16", "D018002")
    pm(12104, 32, "2027-01-10", "D018001")
    pm(12105, 41, "2026-09-15")
    pm(12106, 32, None, pm_plan_date="2026-09-15")
    pm(12107, 32, "2026-09-15", "D018009")
    pm(12108, 32, "2026-09-15", None)
    pm(12109, 31, "2026-09-17", "D018004")
    if fac == "DJVN1":
        pm(12110, 32, "2026-05-20")
    cl = dict(i_state="RUNNING")
    # B40c2: iqc tro vao LINH KIEN (part_id) — material / part khac nhau de canh lech neu ai quay lai material_id
    ins("t_iqc_defect_report", iqc_defect_report_id=15000, open_claim_date="2026-09-10", material_id=40, part_id=41,
        supplier_id=60, ng_qty=1, **cl)
    ins("t_iqc_defect_report", iqc_defect_report_id=15001, open_claim_date=" ", checking_date="2026-09-10",
        material_id=40, part_id=41, supplier_id=60, ng_qty=2, **cl)
    ins("t_iqc_defect_report", iqc_defect_report_id=15002, open_claim_date="2026-09-10", material_id=41, part_id=40,
        supplier_id=62, **cl)
    ins("t_iqc_defect_report", iqc_defect_report_id=15008, open_claim_date="2026-09-10", material_id=40, part_id=41,
        supplier_id=60, i_state="DELETED")
    ins("t_iqc_defect_report", iqc_defect_report_id=15009, open_claim_date="2026-09-11", material_id=40, part_id=41,
        supplier_id=62, supplier_factory_code="FAC02", **cl)
    # vat tu noi duoc nhung linh kien NULL / (41, FAC02) khong noi duoc -> khong canh, dem no_material
    ins("t_iqc_defect_report", iqc_defect_report_id=15010, open_claim_date="2026-09-10", material_id=40, part_id=None,
        supplier_id=60, **cl)
    ins("t_iqc_defect_report", iqc_defect_report_id=15011, open_claim_date="2026-09-10", material_id=40, part_id=41,
        part_factory_code="FAC02", supplier_id=60, **cl)
    ins("t_pqc_defect", i_pqc_defect_id=15003, i_defect_date="2026-09-10", i_material_defect_id=40, i_supplier_id=60,
        i_defect_qty=5, **cl)
    ins("t_pqc_defect", i_pqc_defect_id=15004, i_defect_date="2026-09-10", i_supplier_id=60, **cl)
    ins("t_market_defect", market_defect_id=15005, open_claim_date="2026-03-15", material_master_id=40,
        partner_code_id=61, **cl)
    ins("t_market_defect", market_defect_id=15006, open_claim_date="abc", material_master_id=40, partner_code_id=61, **cl)
    ins("t_market_defect", market_defect_id=15007, open_claim_date="2026-09-12", material_master_id=40,
        partner_code_id=60, partner_factory_code="FAC02", **cl)


def edges(q, rel):
    return sorted(q("SELECT concat_ws('|', src_type, src_id, dst_type, dst_id, first_date, last_date, n_rows, "
                    "coalesce(shift, '-'), shift_defaulted, coalesce(level, '-')) FROM mes_core.kg_edge "
                    "WHERE rel = '%s'" % rel))


MAINT_EDGES = sorted(["line|1|equipment|30|2026-09-15|2026-09-15|2|-|f|D018003",
                      "line|1|equipment|30|2026-09-15|2026-09-15|1|-|f|D018001",
                      "line|2|equipment|32|2026-09-16|2026-09-16|1|-|f|D018002",
                      "line|1|equipment|30|2026-09-17|2026-09-17|1|-|f|D018004"])
# iqc -> linh kien (15000/15001 vat tu 40 linh kien 41; 15002 vat tu 41 linh kien 40); pqc / market -> vat tu
CLAIM_EDGES = sorted(["partner|60|material|41|2026-09-10|2026-09-10|2|-|f|iqc",
                      "partner|62|material|40|2026-09-10|2026-09-10|1|-|f|iqc",
                      "partner|60|material|40|2026-09-10|2026-09-10|1|-|f|pqc",
                      "partner|61|material|40|2026-03-15|2026-03-15|1|-|f|market"])


def mutate(sql_dir, name, old, new, times=1):
    p = os.path.join(sql_dir, name)
    with open(p, encoding="utf-8") as f:
        s = f.read()
    ok = s.count(old) == times
    with open(p, "w", encoding="utf-8") as f:
        f.write(s.replace(old, new))
    return ok


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_container(cname, check):
            return
        dbs = {"FAC01": "raw_tms_20260918", "DJVN1": "raw_djvn_20260918"}
        for fac, db in dbs.items():
            lr.psql("CREATE DATABASE %s" % db)
            load_fixture(cname, db, check)
            seed(db, fac)
            seed_b40c(db, fac)
            bc.build_db(db, fac)
        T, D = dbs["FAC01"], dbs["DJVN1"]
        q = lambda s, db=T: lr.psql(s, db)  # noqa: E731

        for t, tail in (("fact_quality_claim", ",state,partner_id,part_id"), ("fact_maintenance", ",state,line_id")):
            cols = q("SELECT string_agg(column_name, ',' ORDER BY ordinal_position) FROM information_schema.columns "
                     "WHERE table_schema='mes_core' AND table_name='%s'" % t)[0]
            check("%s: cot moi o CUOI bang (...%s)" % (t, cols[-40:]), cols.endswith(tail))
        pa = q("SELECT string_agg(source || ':' || src_id || ':' || coalesce(partner_id::text, '-') || ':' "
               "|| coalesce(partner_code, '-'), ',' ORDER BY source, src_id) FROM mes_core.fact_quality_claim "
               "WHERE src_id >= 15000")
        check("fact_quality_claim.partner_id theo (id, nha may): 62 trung ma PT60 giu id 62, (62, FAC02) / (60, FAC02) "
              "-> NULL %s" % pa,
              pa == ["iqc:15000:60:PT60,iqc:15001:60:PT60,iqc:15002:62:PT60,iqc:15009:-:-,iqc:15010:60:PT60,"
                     "iqc:15011:60:PT60,market:15005:61:PT61,market:15006:61:PT61,market:15007:-:-,pqc:15003:60:PT60,"
                     "pqc:15004:60:PT60"])
        pk = q("SELECT string_agg(source || ':' || src_id || ':' || coalesce(material_id::text, '-') || ':' "
               "|| coalesce(part_id::text, '-'), ',' ORDER BY source, src_id) FROM mes_core.fact_quality_claim "
               "WHERE src_id >= 15000")
        check("B40c2 fact_quality_claim.part_id = linh kien iqc noi duoc (15010 NULL, 15011 (41, FAC02) -> NULL), "
              "pqc / market luon NULL %s" % pk,
              pk == ["iqc:15000:40:41,iqc:15001:40:41,iqc:15002:41:40,iqc:15009:40:41,iqc:15010:40:-,iqc:15011:40:-,"
                     "market:15005:40:-,market:15006:40:-,market:15007:40:-,pqc:15003:40:-,pqc:15004:-:-"])
        ml = q("SELECT string_agg(src_id || ':' || coalesce(equipment_id::text, '-') || ':' || coalesce(line_id::text, '-'),"
               " ',' ORDER BY src_id) FROM mes_core.fact_maintenance WHERE src_id >= 12100")
        check("fact_maintenance.line_id = chuyen cua may qua bang noi (32 -> may 30 chuyen 1, 40 -> may 32 chuyen 2, "
              "may 34 chuyen FAC02 -> NULL) %s" % ml,
              ml == ["12100:30:1,12101:30:1,12102:30:1,12103:32:2,12104:30:1,12105:34:-,12106:30:1,12107:30:1,"
                     "12108:30:1,12109:30:1"])

        e, st, logs = check_logged(T, "FAC01")
        check("TMS --check sach %s" % e, e == [])
        check("TMS may_bao_tri: line -> equipment, gop (ngay, app_status), khong tuong lai / khong chuyen / khong ngay "
              "/ ma la / NULL %s" % edges(q, "may_bao_tri"), edges(q, "may_bao_tri") == MAINT_EDGES)
        check("TMS khieu_nai: partner -> material, level = source, 62 rieng 60 du trung ma %s" % edges(q, "khieu_nai"),
              edges(q, "khieu_nai") == CLAIM_EDGES)
        _ke = edges(q, "khieu_nai")
        check("B40c2 iqc part != material -> canh tro vao LINH KIEN (60 -> 41, 62 -> 40), khong co 60 -> 40 iqc",
              "partner|60|material|41|2026-09-10|2026-09-10|2|-|f|iqc" in _ke
              and "partner|62|material|40|2026-09-10|2026-09-10|1|-|f|iqc" in _ke
              and not [x for x in _ke if x.startswith("partner|60|material|40|") and x.endswith("|iqc")])
        check("B40c2 market van tro model (material_master_id 40), pqc van material_id 40",
              "partner|61|material|40|2026-03-15|2026-03-15|1|-|f|market" in _ke
              and "partner|60|material|40|2026-09-10|2026-09-10|1|-|f|pqc" in _ke)
        ks = st.get("kg_sum") or {}
        check("TMS cong nguoc 0/0 (khieu_nai 5/5, may_bao_tri 5/5) + tinh lai doc lap 0/0 %s %s"
              % ({r: ks.get(r) for r in bc.KG_REL_CLAIM_MAINT}, st.get("kg_edge_diff")),
              ks.get("khieu_nai", (1,))[:4] == (0, 0, 5, 5) and ks.get("may_bao_tri", (1,))[:4] == (0, 0, 5, 5)
              and st.get("kg_edge_diff") == (0, 0)
              and st.get("kg_edges", {}).get("partner|khieu_nai|material") == 4
              and st.get("kg_edges_src", {}).get("partner|khieu_nai|material") == 4
              and st.get("kg_edges_src", {}).get("line|may_bao_tri|equipment") == 4
              and st.get("claim_key_diff") == (0, 0) and st.get("pm_key_diff") == (0, 0))
        cm = st.get("kg_claim_maint") or {}
        check("TMS do phu khieu nai theo source: iqc 3/7 (NCC khong noi 2; linh kien khong noi 3 = 14000, 15010 NULL, "
              "15011 FAC02 — B40c2 dem theo part), pqc 1/3 (khong vat tu 2), market 1/4 (ngay rac 1, doi tac FAC02) %s"
              % cm.get("claim"),
              cm.get("claim") == {
                  "FAC01|iqc": dict(n=7, no_date=0, no_material=3, no_partner=2, before_go_live=0, ok=3, ok_before=0),
                  "FAC01|pqc": dict(n=3, no_date=0, no_material=2, no_partner=1, before_go_live=0, ok=1, ok_before=0),
                  "FAC01|market": dict(n=4, no_date=1, no_material=1, no_partner=2, before_go_live=0, ok=1,
                                       ok_before=0)})
        check("TMS do phu bao tri: 5/19, khong ngay 3, tuong lai 3, khong may 2, khong chuyen 7, NULL 1, la D018009 %s"
              % cm.get("maint"),
              cm.get("maint") == {"FAC01": dict(n=19, no_date=3, future=3, no_equipment=2, no_line=7, status_null=1,
                                                status_odd={"D018009": 1}, ok=5)}
              and cm.get("cover") == {"FAC01|khieu_nai": (5, 14), "FAC01|may_bao_tri": (5, 19)})
        wn = [m for lv, m in logs if lv == logging.WARNING]
        check("TMS WARNING (khong SAI): do phu thap hai rel + ma app_status la %s"
              % [m for m in wn if "khieu_nai" in m or "may_bao_tri" in m],
              any("FAC01 khieu_nai do phu thap: 5/14" in m for m in wn)
              and any("FAC01 may_bao_tri do phu thap: 5/19" in m for m in wn)
              and any("may_bao_tri: app_status ngoai" in m and "D018009 1 phieu" in m for m in wn))
        check("TMS kg_level hai rel moi %s" % {k: v for k, v in (st.get("kg_level") or {}).items()
                                              if "khieu" in k or "bao_tri" in k},
              {k: v for k, v in (st.get("kg_level") or {}).items() if "khieu" in k or "bao_tri" in k} == {
                  "FAC01|khieu_nai|iqc": (2, 3), "FAC01|khieu_nai|pqc": (1, 1), "FAC01|khieu_nai|market": (1, 1),
                  "FAC01|may_bao_tri|D018001": (1, 1), "FAC01|may_bao_tri|D018002": (1, 1),
                  "FAC01|may_bao_tri|D018003": (1, 2), "FAC01|may_bao_tri|D018004": (1, 1)})

        e, st, logs = check_logged(D, "DJVN1")
        qd = lambda s: lr.psql(s, D)  # noqa: E731
        check("DJVN --check sach %s" % e, e == [])
        check("DJVN cung canh; 12110 truoc moc khong vao fact nen khong canh %s" % edges(qd, "may_bao_tri"),
              edges(qd, "may_bao_tri") == MAINT_EDGES and edges(qd, "khieu_nai") == CLAIM_EDGES
              and qd("SELECT count(*) FROM mes_core.fact_maintenance WHERE src_id = 12110") == ["0"])
        cm = st.get("kg_claim_maint") or {}
        check("DJVN claim_before_go_live 15005 (15/03) VAN thanh canh market (luat C) %s" % cm.get("claim"),
              (cm.get("claim") or {}).get("DJVN1|market", {}).get("before_go_live") == 2
              and (cm.get("claim") or {}).get("DJVN1|market", {}).get("ok_before") == 1
              and "partner|61|material|40|2026-03-15|2026-03-15|1|-|f|market" in edges(qd, "khieu_nai")
              and qd("SELECT claim_before_go_live FROM mes_core.fact_quality_claim WHERE src_id = 15005") == ["t"])
        check("DJVN bao tri 18 phieu (12003 + 12110 truoc moc bi cat) %s" % cm.get("maint"),
              (cm.get("maint") or {}).get("DJVN1", {}).get("n") == 18
              and (st.get("kg_sum") or {}).get("may_bao_tri", (1,))[:4] == (0, 0, 5, 5))

        # ---- dot bien du lieu: sua tay mes_core roi tra lai
        def mut(tag, bad, undo, want):
            q(bad)
            try:
                e = bc.check_db(T, "FAC01")
            finally:
                q(undo)
            check("%s -> --check SAI %s" % (tag, [x[:180] for x in e][:3]), any(want in x for x in e))
        E = "UPDATE mes_core.kg_edge SET "
        mut("kg_edge may_bao_tri n_rows + 1", E + "n_rows = n_rows + 1 WHERE rel = 'may_bao_tri' AND src_id = 2",
            E + "n_rows = n_rows - 1 WHERE rel = 'may_bao_tri' AND src_id = 2", "cong nguoc")
        mut("kg_edge khieu_nai 62 doi level iqc -> market", E + "level = 'market' WHERE rel = 'khieu_nai' AND src_id = 62",
            E + "level = 'iqc' WHERE rel = 'khieu_nai' AND src_id = 62", "cong nguoc")
        mut("kg_edge khieu_nai level 'product' (nghia rel loi)",
            E + "level = 'product' WHERE rel = 'khieu_nai' AND src_id = 62",
            E + "level = 'iqc' WHERE rel = 'khieu_nai' AND src_id = 62", "level ngoai")
        mut("kg_edge may_bao_tri mang ca", E + "shift = 'D001001' WHERE rel = 'may_bao_tri' AND src_id = 2",
            E + "shift = NULL WHERE rel = 'may_bao_tri' AND src_id = 2", "mang ca")
        mut("kg_edge may_bao_tri doi dich sang may 32 (sai may)",
            E + "dst_id = 32 WHERE rel = 'may_bao_tri' AND level = 'D018004'",
            E + "dst_id = 30 WHERE rel = 'may_bao_tri' AND level = 'D018004'", "cong nguoc")
        mut("xoa canh khieu_nai 62", "DELETE FROM mes_core.kg_edge WHERE rel = 'khieu_nai' AND src_id = 62",
            "INSERT INTO mes_core.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, "
            "last_date, time_kind, bom_level, shift, shift_defaulted, level) VALUES ('FAC01', 'danh_muc', 'partner', 62, "
            "'khieu_nai', 'material', 40, 1, '2026-09-10', '2026-09-10', 'su_kien', NULL, NULL, false, 'iqc')",
            "cong nguoc")
        mut("fact_quality_claim 15002 partner_id 62 -> 60 (nhu noi theo ma PT60)",
            "UPDATE mes_core.fact_quality_claim SET partner_id = 60 WHERE src_id = 15002",
            "UPDATE mes_core.fact_quality_claim SET partner_id = 62 WHERE src_id = 15002", "fact_quality_claim lech")
        mut("B40c2 kg_edge khieu_nai iqc 60 dich 41 -> 40 (nhu tro vat tu thay linh kien)",
            E + "dst_id = 40 WHERE rel = 'khieu_nai' AND level = 'iqc' AND src_id = 60",
            E + "dst_id = 41 WHERE rel = 'khieu_nai' AND level = 'iqc' AND src_id = 60", "cong nguoc")
        mut("B40c2 fact_quality_claim 15002 part_id 40 -> 41",
            "UPDATE mes_core.fact_quality_claim SET part_id = 41 WHERE src_id = 15002",
            "UPDATE mes_core.fact_quality_claim SET part_id = 40 WHERE src_id = 15002", "fact_quality_claim lech")
        mut("fact_maintenance 12103 line_id 2 -> 1",
            "UPDATE mes_core.fact_maintenance SET line_id = 1 WHERE src_id = 12103",
            "UPDATE mes_core.fact_maintenance SET line_id = 2 WHERE src_id = 12103", "fact_maintenance lech")
        mut("fact_maintenance 12104 is_future true -> false (ke hoach thanh da lam)",
            "UPDATE mes_core.fact_maintenance SET is_future = false WHERE src_id = 12104",
            "UPDATE mes_core.fact_maintenance SET is_future = true WHERE src_id = 12104", "cong nguoc")
        e = bc.check_db(T, "FAC01")
        check("tra lai sau dot bien du lieu -> sach %s" % [x[:200] for x in e][:3], e == [])

        # Vong 2 (tester): tap goc rong -> do phu van in 0/0 + WARNING (truoc day GROUP BY khong ra dong, mat khoa)
        # (bang trong DB tam cua container test; dung lai ngay sau)
        for tbl, rel in (("fact_quality_claim", "khieu_nai"), ("fact_maintenance", "may_bao_tri")):
            q("DELETE FROM mes_core.%s" % tbl)
            _e, st, logs = check_logged(T, "FAC01")
            cv = (st.get("kg_claim_maint") or {}).get("cover")
            other = "may_bao_tri" if rel == "khieu_nai" else "khieu_nai"
            check("%s rong -> cover FAC01|%s = (0, 0), rel kia van dem %s" % (tbl, rel, cv),
                  cv is not None and cv.get("FAC01|%s" % rel) == (0, 0) and cv.get("FAC01|%s" % other, (0, 0))[1] > 0)
            check("%s rong -> WARNING do phu 0/0 %s" % (tbl, [m for lv, m in logs if rel in m and "do phu" in m]),
                  any(lv == logging.WARNING and "FAC01 %s do phu thap: 0/0 phieu" % rel in m for lv, m in logs))
            bc.build_db(T, "FAC01")
        check("dung lai sau tap goc rong -> sach", bc.check_db(T, "FAC01") == [])

        # ---- dot bien SQL (thu muc tam chep tu app/dw/sql)
        for tag, fname, old, new, want, *times in (
                # B40c2: quay lai luat cu (iqc -> vat tu) o ca SELECT / WHERE / GROUP BY cua n6
                ("n6 iqc quay lai material_id (bo luat linh kien 30/09)", "core_98_kg_n6.sql",
                 "THEN c.part_id ELSE", "THEN c.material_id ELSE", "cong nguoc", 3),
                ("core_93 part_id = vat tu (m thay mp)", "core_93_quality_claim.sql",
                 "mp.i_material_master_id         AS part_id", "m.i_material_master_id          AS part_id",
                 "fact_quality_claim lech"),
                ("core_65 noi may thang maintenance_equipment_id = id may (sai may / sai chuyen)",
                 "core_65_maintenance.sql",
                 "ON eq.i_equipment_id_id = me.equipment_id AND eq.i_factory_code = me.equipment_factory_code",
                 "ON eq.i_equipment_id_id = p.maintenance_equipment_id AND eq.i_factory_code = p.equipment_factory_code",
                 "fact_maintenance lech"),
                ("n6 bo is_future = false (phieu tuong lai thanh canh)", "core_98_kg_n6.sql",
                 "p.is_future = false AND ", "", "cong nguoc"),
                ("n6 bo partner_id IS NOT NULL (canh doi tac NULL)", "core_98_kg_n6.sql",
                 "c.partner_id IS NOT NULL AND ", "", "kg_edge"),
                ("core_93 iqc partner_id = supplier_id tho (khong qua danh muc)", "core_93_quality_claim.sql",
                 "pt.i_partner_code_id            AS partner_id", "iq.supplier_id                 AS partner_id",
                 "fact_quality_claim lech")):
            sd = tempfile.mkdtemp(prefix="sun_test_b40c_sql_")
            try:
                sub = os.path.join(sd, "sql")
                shutil.copytree(bc.SQL_DIR, sub)
                check("%s: tim thay cho sua" % tag, mutate(sub, fname, old, new, *times))
                try:
                    bc.build_db(T, "FAC01", sql_dir=sub)
                    e = bc.check_db(T, "FAC01")
                except bc.CoreError as ex:
                    e = ["loi dung: %s" % str(ex)[-200:]]
                check("%s -> --check SAI %s" % (tag, [x[:200] for x in e][:3]), any(want in x for x in e))
                if fname == "core_65_maintenance.sql":
                    check("  ... va canh may_bao_tri lech tinh lai doc lap / cong nguoc",
                          any("kg_edge" in x and ("cong nguoc" in x or "tinh lai doc lap" in x) for x in e))
            finally:
                shutil.rmtree(sd, ignore_errors=True)
        bc.build_db(T, "FAC01")
        check("dung lai sach sau dot bien SQL", bc.check_db(T, "FAC01") == [])
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])


if __name__ == "__main__":
    if docker_ok():
        docker_part()
    else:
        check("docker co san", False)
    print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n))
    sys.exit(1 if fails else 0)
