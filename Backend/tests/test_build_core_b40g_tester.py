# -*- coding: utf-8 -*-
"""B40g — kiem thu doc lap (tester): co lam hong lan kiem dau cua fact_inspection.

Ca: action co ma qc_result NULL; i_dte_log_i NULL (raw that NOT NULL — go rang buoc trong container tam de thu);
sorted_qty > qty / am; GR DELETED toan bo, GR nha may khac; nhieu dong plan_result cho mot lan kiem; kiem theo nhan;
ranh gioi UTC+7 (31/12 16:59:59 / 17:00:00 UTC); DJVN quanh moc go-live (31/05 16:59:59 / 17:00 UTC); nhieu lan kiem
chung mot ke hoach (GR cong theo ke hoach). Cot moi khong doi so / canh ncc_kiem_nhap: dung core_60 cu (20de70d) va
moi tren cung du lieu, so md5 moi bang mes_core (fact_inspection bo 6 cot moi).

Container tam sun_test_<ngau nhien>, thu muc mkdtemp xoa qua dung bien do. Khong dung sun_dw, khong goi Groq / MES.
Chay: python tests/test_build_core_b40g_tester.py (tu Backend).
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
from _core_base import insert, load_fixture, seed, seed_b40g, sh, start_container  # noqa: E402
from _fact_base import ENV_KEYS, docker_ok, restore_env  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0
NEW_COLS = ("first_time", "first_date", "action", "app_status", "sorted_qty", "first_ng")
OLD_REV = "20de70d"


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


def snap(db, drop_new):
    """md5 tung bang mes_core; fact_inspection bo 6 cot moi khi drop_new."""
    out = {}
    for t in bc.ALL_TABLES:
        j = "(row_to_json(t)::jsonb%s)::text" % ("".join(" - '%s'" % c for c in NEW_COLS)
                                                 if drop_new and t == bc.INSP_TABLE else "")
        out[t] = lr.psql("SELECT count(*) || ':' || md5(coalesce(string_agg(%s, '|' ORDER BY %s), '')) "
                         "FROM mes_core.%s t" % (j, j, t), db)[0]
    return out


def extra(db, fac):
    """Dong phu cua tester (id 6200+, ke hoach 6930+). Moi lan kiem mot ke hoach mua rieng tru 6209/6210."""
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731

    def plan(gid):
        ins("t_md_good_receipt_plan", i_gr_plan_id=gid, gr_no="GR%d" % gid, gr_type="D020001", material_id=40,
            i_state="RUNNING")
        ins("t_md_purchase_gr_plan", i_gr_plan_id=gid, supplier_id=60, pur_order_no="PUR%d" % gid)

    def lot(iid, gid, action, app, qc, sq=None, qty=100, ts="2026-09-17 03:00", first="2026-09-17 01:00", mk=True):
        if mk:
            plan(gid)
        ins("t_inspection_gr_result", inspection_id=iid, inspection_time=ts, i_dte_log_i=first, qty=qty, sample_qty=5,
            ng_qty=1, qc_result=qc, i_state="RUNNING")
        ins("t_inspection_gr_plan_result", inspection_id=iid, i_gr_plan_id=gid, action=action, app_status=app,
            sorted_qty=sq)

    def gr(rid, gid, q, **kw):
        ins("t_good_receipt_result", **dict(dict(gr_result_id=rid, i_gr_plan_id=gid, label_id=rid, label_no="LB%d" % rid,
                                                 bin_id=1, i_good_receipt_qty=q, i_good_receipt_date="2026-09-18",
                                                 i_state="RUNNING"), **kw))
    # action co ma qc_result NULL -> first_ng true, khong vao mau so, bang ket qua cuoi: khac
    lot(6200, 6930, "D047001", "D018003", None)
    # sorted_qty am (so MES vo ly) -> giu lo, B40g6(3): khong cong vao tong hao hut (truoc +105), dem rieng
    lot(6202, 6932, "D047001", "D018003", "D024002", sq=-5)
    # ranh gioi UTC+7 cuoi nam
    lot(6204, 6934, None, None, "D024002", ts="2026-01-02 03:00", first="2025-12-31 16:59:59")
    lot(6205, 6935, None, None, "D024002", ts="2026-01-02 03:00", first="2025-12-31 17:00:00")
    # GR toan bo DELETED (qua sorted) -> khong WARNING; 6212 khong co GR -> khong WARNING
    lot(6211, 6941, "D047001", "D018003", "D024002", sq=10)
    gr(8200, 6941, 500, i_state="DELETED")
    lot(6212, 6942, "D047001", "D018003", "D024002", sq=10)
    # hai lan kiem chung mot ke hoach, moi lan sorted 50, GR tong 100 = 50 + 50 -> khong nhap vuot
    lot(6209, 6939, "D047001", "D018003", "D024002", sq=50, qty=60)
    lot(6210, 6939, "D047001", "D018003", "D024002", sq=50, qty=60, mk=False)
    gr(8202, 6939, 50)
    gr(8203, 6939, 50)
    if fac == "DJVN1":
        # moc 01/06 VN = 31/05 17:00 UTC
        lot(6206, 6936, None, None, "D024002", ts="2026-06-01 03:00", first="2026-05-31 16:59:59")  # giu, som
        lot(6207, 6937, None, None, "D024002", ts="2026-06-01 03:00", first="2026-05-31 17:00:00")  # giu, khong som
        lot(6208, 6938, None, None, "D024002", ts="2026-05-31 16:59:59", first="2026-05-31 17:00:00")  # cat, muon
        lot(6213, 6943, None, None, "D024002", ts="2026-05-31 17:00:00", first="2026-05-31 16:00:00")  # giu, som


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    sd = tempfile.mkdtemp(prefix="sun_test_b40g_tester_")
    try:
        if not start_container(cname, check):
            return
        dbs = {"FAC01": "raw_tms_20260918", "DJVN1": "raw_djvn_20260918"}
        for fac, db in dbs.items():
            lr.psql("CREATE DATABASE %s" % db)
            load_fixture(cname, db, check)
            seed(db, fac)
            seed_b40g(db, fac)
            extra(db, fac)
        T, D = dbs["FAC01"], dbs["DJVN1"]
        q = lambda s, db=T: lr.psql(s, db)  # noqa: E731

        # ---- cot moi khong doi so: core_60 cu vs moi, cung du lieu
        old_sql = os.path.join(sd, "sql_old")
        shutil.copytree(bc.SQL_DIR, old_sql)
        r = subprocess.run(["git", "show", "%s:Backend/app/dw/sql/core_60_inspection.sql" % OLD_REV], cwd=BACKEND,
                           capture_output=True, text=True, encoding="utf-8")
        check("lay core_60 cu tu %s" % OLD_REV, r.returncode == 0 and "first_ng" not in r.stdout)
        with open(os.path.join(old_sql, "core_60_inspection.sql"), "w", encoding="utf-8") as f:
            f.write(r.stdout)
        for fac, db in dbs.items():
            bc.build_db(db, fac, sql_dir=old_sql)
            before = snap(db, False)
            bc.build_db(db, fac)
            after = snap(db, True)
            diff = sorted(t for t in bc.ALL_TABLES if before[t] != after[t])
            check("%s cot moi khong doi bang nao / dong nao (kg_edge, fact_inspection bo cot moi) %s" % (fac, diff),
                  diff == [])
            edge = q("SELECT count(*) || ':' || coalesce(sum(n_rows), 0) FROM mes_core.kg_edge "
                     "WHERE rel = 'ncc_kiem_nhap'", db)[0]
            check("%s canh ncc_kiem_nhap co dong (%s)" % (fac, edge), not edge.startswith("0:"))

        # ---- gia tri cot moi
        got = dict(x.split("|", 1) for x in q(
            "SELECT src_id || '|' || concat_ws(':', coalesce(first_date::text, '-'), first_ng, coalesce(qc_result, '-'))"
            " FROM mes_core.fact_inspection WHERE src_id >= 6200"))
        check("action co, qc_result NULL -> first_ng true %s" % got.get("6200"), got.get("6200") == "2026-09-17:t:-")
        # B40g3: 6204 / 6205 khong action nhung ng 1 -> first_ng true (luat 30/09: theo ng_qty)
        check("UTC+7 31/12 16:59:59 UTC -> 31/12 %s" % got.get("6204"), got.get("6204") == "2025-12-31:t:D024002")
        check("UTC+7 31/12 17:00:00 UTC -> 01/01 nam sau %s" % got.get("6205"),
              got.get("6205") == "2026-01-01:t:D024002")

        e, st, logs = check_logged(T, "FAC01")
        check("TMS --check sach %s" % e, e == [])
        check("TMS doc lap 0/0 %s" % (st.get("inspection_key_diff"),), st.get("inspection_key_diff") == (0, 0))
        # coder: 9/10; them 6202, 6211, 6212, 6209, 6210, 6204, 6205 (ng 1 + ket qua). B40g3: 6200 (ng, qc NULL) KHONG
        # vao tu so (ty le luon <= 100%) — log rieng
        check("TMS lan dau NG 16 / 17 (6200 qc NULL khong vao tu lan mau) %s" % (st.get("inspection_first_ng"),),
              st.get("inspection_first_ng") == (16, 17))
        check("TMS 6200 log rieng: lan dau NG chua co qc_result %s" % st.get("inspection_ng_no_result"),
              st.get("inspection_ng_no_result") == ["6200"]
              and any("1 lo lan dau NG (ng_qty > 0) chua co qc_result" in m and "6200" in m
                      for lv, m in logs if lv == logging.INFO))
        oc = st.get("inspection_outcome") or {}
        # khac: 6200 (qc NULL); pass (B40g4): 6000, 6204, 6205 (PASS khong action); pass_sau_sorting: 3 + 6202/6211/6212/6209/6210
        check("TMS 6200 (qc NULL) roi vao khac, pass_sau_sorting them 5 %s" % oc,
              oc.get("khac") == 1 and oc.get("pass") == 3 and oc.get("pass_sau_sorting") == 8)
        check("TMS hao hut: 3 + 5 lo sorted; 11 + 90 + 90 + 10 + 10 = 211 (B40g6: bo 6202 sorted < 0); 1 lo > qty %s"
              % (st.get("inspection_sorted"),), st.get("inspection_sorted") == (8, "211", 1))
        over = st.get("inspection_gr_over")
        check("GR DELETED / khong GR khong WARNING (6211, 6212) %s" % over,
              "6211" not in (over or []) and "6212" not in (over or []))
        # Tester B40g ghi nhan WARNING gia khi ke hoach co >1 lan kiem; B40g3 so theo ke hoach -> nay la ca kiem
        check("hai lan kiem chung ke hoach (sorted 50 + 50, GR 100) -> khong WARNING %s" % over,
              "6209" not in (over or []) and "6210" not in (over or []))
        check("6104 van WARNING nhu coder %s" % over, "6104" in (over or []))

        # ---- DJVN quanh moc
        got = dict(x.split("|", 1) for x in q(
            "SELECT src_id || '|' || coalesce(first_date::text, '-') FROM mes_core.fact_inspection "
            "WHERE src_id IN (6206, 6207, 6208, 6213)", D))
        check("DJVN moc theo inspection_time: 6206/6207/6213 giu, 6208 cat %s" % got,
              sorted(got) == ["6206", "6207", "6213"])
        check("DJVN first_date 6206 31/05, 6207 01/06 %s" % got,
              got.get("6206") == "2026-05-31" and got.get("6207") == "2026-06-01")
        e, st, logs = check_logged(D, "DJVN1")
        check("DJVN --check sach %s" % e, e == [])
        check("DJVN doc lap 0/0 %s" % (st.get("inspection_key_diff"),), st.get("inspection_key_diff") == (0, 0))
        # coder (1, 1) + som 6206, 6213; muon 6208
        check("DJVN lech moc (som, muon) = (3, 2) %s" % (st.get("inspection_first_golive"),),
              st.get("inspection_first_golive") == (3, 2))

        # ---- i_dte_log_i NULL (raw that NOT NULL — go rang buoc trong DB tam)
        q("ALTER TABLE public.t_inspection_gr_result ALTER COLUMN i_dte_log_i DROP NOT NULL")
        q("UPDATE public.t_inspection_gr_result SET i_dte_log_i = NULL WHERE inspection_id = 6202")
        bc.build_db(T, "FAC01")
        e, st, _ = check_logged(T, "FAC01")
        check("i_dte_log_i NULL: first_time/first_date NULL %s" % q(
            "SELECT concat_ws(':', coalesce(first_time::text, '-'), coalesce(first_date::text, '-'), first_ng) "
            "FROM mes_core.fact_inspection WHERE src_id = 6202"),
              q("SELECT concat_ws(':', coalesce(first_time::text, '-'), coalesce(first_date::text, '-'), first_ng) "
                "FROM mes_core.fact_inspection WHERE src_id = 6202") == ["-:-:t"])
        check("i_dte_log_i NULL: --check sach, doc lap 0/0 %s %s" % (e, st.get("inspection_key_diff")),
              e == [] and st.get("inspection_key_diff") == (0, 0))

        # ---- nhieu dong plan_result cho mot lan kiem -> --check phai bao (trung src_id), khong vang loi
        insert(T, "t_inspection_gr_plan_result", "FAC01", inspection_id=6211, i_gr_plan_id=6942, action="D047002",
               app_status="D018003", sorted_qty=None)
        bc.build_db(T, "FAC01")
        try:
            e, st, _ = check_logged(T, "FAC01")
            ok = any("trung src_id" in x for x in e)
        except Exception as ex:  # noqa: BLE001
            e, ok = ["EXC %r" % ex], False
        check("hai plan_result cho 6211 -> --check SAI trung src_id %s" % [x[:120] for x in e][:3], ok)
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(sd, ignore_errors=True)


if __name__ == "__main__":
    if docker_ok():
        docker_part()
    else:
        check("docker co san", False)
    print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n))
    sys.exit(1 if fails else 0)
