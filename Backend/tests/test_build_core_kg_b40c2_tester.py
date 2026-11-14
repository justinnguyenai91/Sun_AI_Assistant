# -*- coding: utf-8 -*-
"""B40c2 — kiem thu doc lap (tester): canh khieu_nai iqc tro vao LINH KIEN (part_id) theo luat chu SP 30/09.

Nen: _core_base.seed + seed_x duoi day (ids 15200..). Container tam sun_test_<ngau nhien>, thu muc mkdtemp xoa qua dung
bien do. Khong dung sun_dw, khong goi Groq / MES.
Ca pha:
  X1 linh kien thuoc nha may khac (44 chi co o FAC02 trong danh muc) -> noi duoc theo (id, nha may) nhu doi tac 63
     FAC02 cua B40c T7 (dim_material giu moi dong danh muc) -> canh + nut 44 ton tai, khong canh treo, --check sach.
  X2 linh kien DELETED (45) -> van la canh (nut giu moi trang thai), nut 45 ton tai state DELETED.
  X3 hai linh kien trung ma (40, 41 cung M1) cung NCC cung ngay -> hai canh theo id.
  X4 iqc part NULL, vat tu noi duoc -> KHONG canh (khong lui ve material).
  X5 part_factory_code NULL / 'FAC01 ' (dau cach) / part_id am -> khong canh, dem no_material.
  X6 hai phieu cung (NCC, linh kien, ngay), vat tu khac nhau -> MOT canh n_rows 2.
  X7 iqc co linh kien nhung vat tu NULL -> VAN la canh (dich la linh kien).
  X8 ranh 31/12 / 01/01 -> ca hai la canh (khieu nai khong co luat tuong lai).
  M  sua tay fact (market co part_id, iqc mat part_id) -> --check SAI.
  S  dot bien SQL: n6 coalesce(part_id, material_id); core_93 noi linh kien bo dieu kien nha may -> --check SAI.
  R  hoi quy so voi 0f0ffac (B40c truoc B40c2): md5 moi bang (cot cu), kg_edge tru khieu_nai (ca may_bao_tri), va
     khieu_nai pqc/market trung het; SQL bao tri / _pm_keys_sql cua module cu va moi trung tung byte.
Chay: python tests/test_build_core_kg_b40c2_tester.py (tu Backend).
"""
import io
import json
import logging
import os
import re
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
BASE_COMMIT = "0f0ffac"


def check(name, cond, detail=None):
    global fails, n
    n += 1
    print(("DAT  " if cond else "SAI  ") + name + ("" if cond or detail is None else " | %s" % (detail,)))
    if not cond:
        fails += 1


# ---- R (khong can DB): SQL bao tri / pm keys cua module cu vs moi trung tung byte
# MUSE-42-FIX round 3: the probe returns one SQL string PER rel name, plus the
# KG tree pairs, so the tester can compare byte-for-byte per rel that the old
# build already had. A single 'other' string cannot do that: 'chua' is one rel
# name shared by the old org tree and the new 4.2 trees, so its branches must
# be compared per tree edge (see the R check in docker_part), not as a whole.
# B40d1: ncc_dat_mua la rel moi (khong co o 0f0ffac) -> ngoai phep so tung byte, kiem o test_build_core_kg_b40d1
# B42b (B37b): po_quet_tram co y bo luot quet ngay NULL -> ngoai phep so tung byte, kiem o test_build_core_golive_hong
# phan_loai is a new tree rel, absent from the old build; covered by
# test_mo_hinh_mien and test_mhm_p2a_v2, so it is out of this comparison like
# ncc_dat_mua. core_97_workforce.sql creates only fact_line_workforce and no kg_edge rel.
_PROBE = (
    "import sys, json; sys.path.insert(0, sys.argv[1]); from app.dw import build_core as b; "
    "out = {}\n"
    "for f in ('FAC01', 'DJVN1'):\n"
    "    _rels = sorted({x[1] for x in b.KG_RELS} - {'khieu_nai', 'ncc_dat_mua', 'po_quet_tram', 'phan_loai'})\n"
    "    out[f] = {'pm_edge': b._kg_edge_src_sql(f, ('may_bao_tri',), as_of='2026-12-31'), "
    "'pm_keys': b._pm_keys_sql(f, '2026-12-31'), "
    "'other': {r: b._kg_edge_src_sql(f, (r,), as_of='2026-12-31') for r in _rels}, "
    "'tree': [[row[5], row[0]] for row in b.KG_TREE]}\n"
    "print(json.dumps(out, sort_keys=True))\n")


def probe(root):
    r = subprocess.run([sys.executable, "-c", _PROBE, root], capture_output=True, text=True, cwd=root)
    return r.returncode, r.stdout, r.stderr[-400:]


def seed_x(db, fac):
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731
    # 44 chi ton tai o FAC02; 45 DELETED o nha may nay
    ins("t_md_material_master", i_material_master_id=44, i_material_group_id=1, i_code="M44", i_name="m44 fac02",
        i_state="RUNNING", i_factory_code="FAC02")
    ins("t_md_material_master", i_material_master_id=45, i_material_group_id=1, i_code="M45", i_name="m45 xoa",
        i_state="DELETED")
    cl = dict(i_state="RUNNING", supplier_id=60)

    def iqc(i, d, part, mat=40, **kw):
        ins("t_iqc_defect_report", **dict(dict(iqc_defect_report_id=i, open_claim_date=d, material_id=mat,
                                               part_id=part, ng_qty=1, **cl), **kw))
    iqc(15200, "2026-09-20", 44, part_factory_code="FAC02")      # X1
    iqc(15201, "2026-09-20", 45)                                 # X2
    iqc(15202, "2026-09-21", 40)                                 # X3
    iqc(15203, "2026-09-21", 41)                                 # X3
    iqc(15204, "2026-09-22", None)                               # X4
    iqc(15205, "2026-09-23", 41, part_factory_code=None)         # X5
    iqc(15206, "2026-09-23", 41, part_factory_code="FAC01 " if fac == "FAC01" else "DJVN1 ")  # X5
    iqc(15207, "2026-09-23", -41)                                # X5
    iqc(15208, "2026-09-24", 43, mat=40)                         # X6
    iqc(15209, "2026-09-24", 43, mat=41)                         # X6
    iqc(15210, "2026-09-25", 42, mat=None)                       # X7
    iqc(15211, "2026-12-31", 41)                                 # X8
    iqc(15212, "2027-01-01", 41)                                 # X8
    # R: market / pqc de so khieu_nai khac iqc voi 0f0ffac khong rong
    ins("t_market_defect", market_defect_id=15213, open_claim_date="2026-09-26", material_master_id=41,
        partner_code_id=60, i_state="RUNNING")
    ins("t_pqc_defect", i_pqc_defect_id=15214, i_defect_date="2026-09-26", i_material_defect_id=43, i_supplier_id=60,
        i_state="RUNNING")


WANT = sorted(["partner|60|material|44|2026-09-20|1|iqc",
               "partner|60|material|45|2026-09-20|1|iqc",
               "partner|60|material|40|2026-09-21|1|iqc",
               "partner|60|material|41|2026-09-21|1|iqc",
               "partner|60|material|43|2026-09-24|2|iqc",
               "partner|60|material|42|2026-09-25|1|iqc",
               "partner|60|material|41|2026-12-31|1|iqc",
               "partner|60|material|41|2027-01-01|1|iqc"])


def edges(q):
    return sorted(q("SELECT concat_ws('|', src_type, src_id, dst_type, dst_id, first_date, n_rows, level) "
                    "FROM mes_core.kg_edge WHERE rel = 'khieu_nai' AND level = 'iqc' AND first_date >= '2026-09-20'"))


# MUSE-42-FIX round 3: kg_node / kg_edge are compared ONLY on what the old
# build already had, taken from the old build's own rows (never a handwritten
# list). The 4.2 trees add both phan_loai edges and new chua edges, so
# filtering by one rel name or one tree role is not enough. A node type that
# appears only in the new build must still be a KG tree type, i.e. an endpoint
# of a chua/phan_loai pair in KG_TREE_RELS, otherwise the check below fails.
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


def mutate(sql_dir, name, old, new):
    p = os.path.join(sql_dir, name)
    with open(p, encoding="utf-8") as f:
        s = f.read()
    k = s.count(old)
    with open(p, "w", encoding="utf-8") as f:
        f.write(s.replace(old, new))
    return k


def build_db_old(root, db, fac, sql_dir):
    # Build with build_core from the old commit checkout (root), not this
    # checkout's build_core: old SQL has no @@SINH markers and the current
    # loader requires exactly one of each, so current loader + old SQL
    # fails with marker count=0. Same subprocess pattern as probe().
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
    old_dir = tempfile.mkdtemp(prefix="sun_test_b40c2_old_")
    try:
        arc = subprocess.run(["git", "-C", BACKEND, "archive", BASE_COMMIT, "app"], capture_output=True)
        check("git archive %s app" % BASE_COMMIT, arc.returncode == 0)
        subprocess.run(["tar", "-x", "-C", old_dir], input=arc.stdout, check=True)
        old_sql = os.path.join(old_dir, "app", "dw", "sql")

        # R: module cu vs moi (khong DB), so tung rel co o cu
        ro, so, eo = probe(old_dir)
        rn, sn, en = probe(BACKEND)
        check("R probe module cu/moi chay duoc %s %s" % (eo, en), ro == 0 and rn == 0)

        def _adjust(sql):
            # B09c2b6 doi CO Y INSP_FILTER (bo lan kiem theo nhan cua nhan / dot in DELETED). Canh kiem nhap cua graph chi
            # lay lan kiem CO dong ke hoach nen dieu kien them khong doi so -> thay lai bo loc cu roi so tung byte
            s = sql.replace(bc.INSP_FILTER, "i." + bc.STATE_LIVE)
            # ... va move_filter (ca ba nhanh them bo nhan / dot in DELETED)
            for _a in ("r", "g", "h"):
                s = s.replace(" AND " + bc.label_live(_a), "")
            # B36d doi CO Y last cua canh cay = least(ngay xoa con, ngay xoa cha) (chu SP H12=a) -> bo phan ngay cha roi so
            for _c, _ct, _ci, _pid, _pfc, _p, _ptab, _ppk in bc.KG_TREE:
                s = s.replace(
                    ", (SELECT max(y.i_dte_log_u) FROM public.%s y WHERE (y.%s, y.i_factory_code) = (x.%s, x.%s) "
                    "AND y.i_state = 'DELETED' AND y.i_dte_log_u > y.i_dte_log_i)::date)" % (_ptab, _ppk, _pid, _pfc), "")
            # MHM-B1-LOC (6e709053) INTENTIONALLY scopes every tree edge, org tree included, to the DB factory
            s = re.sub(r" AND \(x\.\w+, x\.\w+\) = \('\w+', '\w+'\)", "", s)
            return s.replace("least(CASE WHEN x.i_state = 'DELETED'", "CASE WHEN x.i_state = 'DELETED'")

        def _branch_pair(branch):
            # One chua branch starts with its parent type and names its child
            # type; both are SQL string literals in the generated SELECT.
            st = re.search(r"'([^']+)'::text AS st", branch)
            dt = re.search(r"'([^']+)'::text AS dt", branch)
            return (st.group(1), dt.group(1)) if st and dt else None

        _r_ok, _r_detail = True, []
        try:
            _so, _sn = json.loads(so), json.loads(sn)
        except ValueError:
            _so = _sn = None
        if _so is None or _sn is None:
            _r_ok, _r_detail = False, ["probe JSON khong doc duoc"]
        else:
            for _fac in ("FAC01", "DJVN1"):
                _o, _n = _so[_fac], _sn[_fac]
                # may_bao_tri / _pm_keys_sql must keep their bytes exactly:
                # a mismatch here is a product regression, never loosened.
                if _o["pm_edge"] != _n["pm_edge"]:
                    _r_ok, _r_detail = False, _r_detail + [_fac + " pm_edge lech"]
                if _o["pm_keys"] != _n["pm_keys"]:
                    _r_ok, _r_detail = False, _r_detail + [_fac + " pm_keys lech"]
                if set(_o["other"]) != set(_n["other"]):
                    _r_ok, _r_detail = False, _r_detail + [_fac + " rel moi/mat: %s" % sorted(set(_n["other"]) ^ set(_o["other"]))]
                    continue
                for _rel, _old_sql in _o["other"].items():
                    _new_sql = _adjust(_n["other"][_rel])
                    if _rel != "chua":
                        if _new_sql != _old_sql:
                            _r_ok, _r_detail = False, _r_detail + [_fac + " " + _rel + " lech"]
                        continue
                    _old_br = _old_sql.split(" UNION ALL ") if _old_sql else []
                    _new_br = _new_sql.split(" UNION ALL ") if _new_sql else []
                    _idx, _extra = 0, []
                    for _br in _new_br:
                        if _idx < len(_old_br) and _br == _old_br[_idx]:
                            _idx += 1
                        else:
                            _extra.append(_br)
                    if _idx != len(_old_br):
                        _miss = _old_br[_idx]
                        _twin = next((b for b in _extra if _branch_pair(b) == _branch_pair(_miss)), "")
                        _k = next((i for i, (a, b) in enumerate(zip(_miss, _twin)) if a != b), min(len(_miss), len(_twin)))
                        _r_ok, _r_detail = False, _r_detail + [_fac + " chua: nhanh cu mat/thu tu doi %s: cu ...%s | moi ...%s" % (
                            _branch_pair(_miss), _miss[max(0, _k - 60):_k + 120], _twin[max(0, _k - 60):_k + 120])]
                    _new_edges = set(tuple(x) for x in _n["tree"]) - set(tuple(x) for x in _o["tree"])
                    for _br in _extra:
                        if _branch_pair(_br) not in _new_edges:
                            _r_ok, _r_detail = False, _r_detail + [_fac + " chua: nhanh moi khong thuoc canh cay moi: %s" % (_branch_pair(_br),)]
        check("R SQL tinh lai may_bao_tri / _pm_keys_sql / moi rel tru khieu_nai: cu == moi tung byte",
              ro == 0 and rn == 0 and _r_ok, _r_detail[:1])

        if not start_container(cname, check):
            return
        dbs = {"FAC01": "raw_tms_20261231", "DJVN1": "raw_djvn_20261231"}
        for fac, db in dbs.items():
            lr.psql("CREATE DATABASE %s" % db)
            load_fixture(cname, db, check)
            seed(db, fac)
            seed_x(db, fac)

        for fac, db in dbs.items():
            q = lambda s, db=db: lr.psql(s, db)  # noqa: E731
            # ---- R: SQL 0f0ffac vs moi tren cung DB
            build_db_old(old_dir, db, fac, old_sql)
            cold = columns(q)
            # B40g3 doi CO Y luat fact_inspection.first_ng (ng_qty > 0, luat chu SP 30/09) -> bo rieng cot do khoi
            # phep so md5; moi cot / bang khac van phai trung 0f0ffac
            # B09c2b2 doi CO Y ma ton kho / bao tri sang ma danh muc qua material_id -> bo cot
            # fact_stock_month.material_code (gop nhom doi theo thi cac cot con lai van lech -> van bat)
            bo = (("fact_inspection", "first_ng"), ("fact_stock_month", "material_code"))
            cmp = {t: [c for c in v if (t, c) not in bo] for t, v in cold.items()}
            old_types = set(q("SELECT DISTINCT node_type FROM mes_core.kg_node ORDER BY 1"))
            old_triples = set(tuple(r.split("|")) for r in q("SELECT DISTINCT src_type || '|' || rel || '|' || dst_type FROM mes_core.kg_edge ORDER BY 1"))
            old_node_filter = _node_filter(old_types)
            old_triple = _triple_clause(old_triples)
            m_old = table_md5(q, cmp, {"kg_node": old_node_filter, "kg_edge": "WHERE " + old_triple})
            k_old = q("SELECT concat_ws('|', src_id, dst_id, first_date, n_rows, level) FROM mes_core.kg_edge "
                      "WHERE rel = 'khieu_nai' AND level <> 'iqc' ORDER BY 1")
            bc.build_db(db, fac)
            # B09c2a them CO Y bang fact_stock_period (ton theo ky) — ngoai pham vi phep so SQL 0f0ffac / moi nay
            # B10b-0c them CO Y bang fact_serial_verification (xac nhan lap rap) — cung ngoai pham vi phep so nay
            # B10b-1a them CO Y hai bang kg_tt_node / kg_tt_edge (graph thuc the) — cung ngoai pham vi phep so nay
            # LEAD-44 them CO Y bang fact_scan_all_process (quet moi cong doan) — cung ngoai pham vi phep so nay
            # KHOAN-412 / KHOAN-76 add new tables fact_shift_workforce, fact_serial_lot, fact_serial_defect on purpose — also out of scope
            cnew = {t: v for t, v in columns(q).items()
                    if t not in (bc.STOCK_PERIOD_TABLE, bc.SV_TABLE, bc.SW_TABLE, bc.LOT_TABLE, bc.SERIAL_DEFECT_TABLE)
                    + bc.KG_TT_TABLES + bc.SCAN_ALL_TABLES}
            added = {t: [c for c in cnew.get(t, []) if c not in cold.get(t, [])] for t in cnew}
            added = {t: v for t, v in added.items() if v}
            check("R %s chi them fact_quality_claim.part_id o cuoi %s" % (fac, added),
                  # B08b them CO Y tact_sec + 2 tu so OP (o cuoi bang, cot cu md5 van phai trung)
                  set(cnew) == set(cold) and added == {"fact_quality_claim": ["part_id"],
                                                       "fact_production_order": ["tact_sec"],
                                                       "facts_daily_line_oee": ["ideal_minutes", "no_tact_qty"],
                                                       # B09d4b them CO Y tu / mau avgTactTime (o cuoi bang)
                                                       "facts_daily_po": ["tact_sum", "tact_po_count"]}
                  and all(cnew[t][:len(cold[t])] == cold[t] for t in cold))
            # MUSE-42-FIX round 3: the new build is compared on the old types /
            # old triples only (same filters as m_old); new tree edges are
            # covered by test_mo_hinh_mien and test_mhm_p2a_v2, not here.
            m_new = table_md5(q, cmp, {"kg_edge": "WHERE rel NOT IN ('khieu_nai', 'phan_loai') AND " + old_triple,
                                   "kg_node": old_node_filter})
            new_types = set(q("SELECT DISTINCT node_type FROM mes_core.kg_node ORDER BY 1"))
            check("R %s: new kg_node types only KG tree types %s" % (fac, sorted(new_types - old_types)),
                  bool(old_types) and bool(old_triples) and (new_types - old_types) <= _TREE_NODE_TYPES,
                  sorted(new_types - old_types))
            diff = sorted(t for t in cold if t != "kg_edge" and m_old[t] != m_new[t])
            check("R %s md5 moi bang (cot cu) trung 0f0ffac, tru kg_edge %s" % (fac, diff),
                  diff == [] and len(cold) > 20 and bool(old_types))
            k_new = q("SELECT concat_ws('|', src_id, dst_id, first_date, n_rows, level) FROM mes_core.kg_edge "
                      "WHERE rel = 'khieu_nai' AND level <> 'iqc' ORDER BY 1")
            check("R %s khieu_nai pqc/market trung 0f0ffac (%d canh)" % (fac, len(k_new)), k_old == k_new and len(k_new) == 2)
            # kg_edge rel khac: dung lai SQL cu de lay md5 tru khieu_nai (md5 m_old tren da gom khieu_nai)
            build_db_old(old_dir, db, fac, old_sql)
            # MUSE-42-FIX round 3: same old-triple filter on the old-build side
            # (identity there) so the comparison is old triples only on both sides.
            e_old = table_md5(q, {"kg_edge": cold["kg_edge"]}, {"kg_edge": "WHERE rel NOT IN ('khieu_nai', 'phan_loai') AND " + old_triple})["kg_edge"]
            mb_old = q("SELECT count(*) FROM mes_core.kg_edge WHERE rel = 'may_bao_tri'")
            bc.build_db(db, fac)
            mb_new = q("SELECT count(*) FROM mes_core.kg_edge WHERE rel = 'may_bao_tri'")
            check("R %s kg_edge tru khieu_nai (gom may_bao_tri %s) trung 0f0ffac %s / %s"
                  % (fac, mb_new, e_old, m_new["kg_edge"]), e_old == m_new["kg_edge"] and mb_old == mb_new)

            # ---- canh
            st = {}
            e = bc.check_db(db, fac, st)
            check("%s --check sach %s" % (fac, [x[:200] for x in e][:3]), e == [])
            got = edges(q)
            check("X1-X8 %s canh iqc %s" % (fac, got), got == WANT)
            n44 = q("SELECT count(*) FROM mes_core.kg_node WHERE node_type = 'material' AND node_id = 44")
            check("X1 %s linh kien FAC02 (44): canh + nut ton tai, khong canh treo (kg_dangling %s)"
                  % (fac, st.get("kg_dangling")), n44 == ["1"] and st.get("kg_dangling") == 0)
            pk = q("SELECT string_agg(src_id || ':' || coalesce(part_id::text, '-'), ',' ORDER BY src_id) "
                   "FROM mes_core.fact_quality_claim WHERE src_id BETWEEN 15200 AND 15212")
            check("X %s fact part_id %s" % (fac, pk),
                  pk == ["15200:44,15201:45,15202:40,15203:41,15204:-,15205:-,15206:-,15207:-,15208:43,15209:43,"
                         "15210:42,15211:41,15212:41"])
            nd = q("SELECT coalesce(state, '-') FROM mes_core.kg_node WHERE node_type = 'material' AND node_id = 45")
            check("X2 %s nut linh kien DELETED 45 ton tai %s" % (fac, nd), nd == ["DELETED"])
            cl = ((st.get("kg_claim_maint") or {}).get("claim") or {}).get("%s|iqc" % fac, {})
            check("X4/X5 %s no_material iqc dem >= 4 (15204-15207) %s" % (fac, cl), cl.get("no_material", 0) >= 4)
            ks = st.get("kg_sum") or {}
            check("%s cong nguoc khieu_nai 0/0 + tinh lai doc lap 0/0 %s %s"
                  % (fac, ks.get("khieu_nai"), st.get("kg_edge_diff")),
                  (ks.get("khieu_nai") or (1, 1))[:2] == (0, 0) and st.get("kg_edge_diff") == (0, 0)
                  and st.get("claim_key_diff") == (0, 0))

        T = dbs["FAC01"]
        q = lambda s: lr.psql(s, T)  # noqa: E731

        # ---- M: sua tay fact
        for tag, bad, good in (
                ("market 14003 co part_id 40", "UPDATE mes_core.fact_quality_claim SET part_id = 40 WHERE src_id = 14003",
                 "UPDATE mes_core.fact_quality_claim SET part_id = NULL WHERE src_id = 14003"),
                ("iqc 15210 mat part_id (vat tu NULL)",
                 "UPDATE mes_core.fact_quality_claim SET part_id = NULL WHERE src_id = 15210",
                 "UPDATE mes_core.fact_quality_claim SET part_id = 42 WHERE src_id = 15210"),
                ("iqc 15204 part NULL -> 40 (lui ve vat tu)",
                 "UPDATE mes_core.fact_quality_claim SET part_id = 40 WHERE src_id = 15204",
                 "UPDATE mes_core.fact_quality_claim SET part_id = NULL WHERE src_id = 15204")):
            q(bad)
            try:
                e = bc.check_db(T, "FAC01")
            finally:
                q(good)
            check("M %s -> --check SAI %s" % (tag, [x[:160] for x in e][:2]), e != [])
        check("M tra lai -> sach", bc.check_db(T, "FAC01") == [])

        # ---- S: dot bien SQL
        for tag, fname, old, new, times in (
                ("n6 coalesce(part_id, material_id) (lui ve vat tu khi part NULL)", "core_98_kg_n6.sql",
                 "THEN c.part_id ELSE", "THEN coalesce(c.part_id, c.material_id) ELSE", 3),
                ("core_93 noi linh kien bo dieu kien nha may", "core_93_quality_claim.sql",
                 "ON mp.i_material_master_id = iq.part_id AND mp.i_factory_code = iq.part_factory_code",
                 "ON mp.i_material_master_id = iq.part_id", 1),
                ("core_93 part_id lui ve vat tu khi linh kien NULL", "core_93_quality_claim.sql",
                 "mp.i_material_master_id         AS part_id",
                 "coalesce(mp.i_material_master_id, m.i_material_master_id) AS part_id", 1)):
            sd = tempfile.mkdtemp(prefix="sun_test_b40c2_sql_")
            try:
                sub = os.path.join(sd, "sql")
                shutil.copytree(bc.SQL_DIR, sub)
                check("S %s: tim thay cho sua" % tag, mutate(sub, fname, old, new) == times)
                try:
                    bc.build_db(T, "FAC01", sql_dir=sub)
                    e = bc.check_db(T, "FAC01")
                except bc.CoreError as ex:
                    e = ["loi dung: %s" % str(ex)[-200:]]
                check("S %s -> --check SAI %s" % (tag, [x[:160] for x in e][:2]), e != [])
            finally:
                shutil.rmtree(sd, ignore_errors=True)
        bc.build_db(T, "FAC01")
        check("S dung lai -> sach", bc.check_db(T, "FAC01") == [])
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
