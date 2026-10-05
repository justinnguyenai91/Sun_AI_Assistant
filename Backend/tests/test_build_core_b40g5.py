# -*- coding: utf-8 -*-
"""B40g5 — ng_qty / qty / sorted_qty NaN va +-Infinity o lan kiem dau:
  * first_ng = ng_qty > 0 AND ng_qty < 'Infinity' (core_60 va phep tinh lai doc lap _insp_keys_sql cung doi) -> +Infinity
    va NaN deu false; log dem ng_qty >= 'Infinity' (bat ca NaN).
  * hao hut sau sorting chi cong lo co qty VA sorted_qty huu han; lo bi bo dem rieng; log khong bao gio in NaN/Infinity.

Nen: _core_base.seed + seed_b40g5 (lan kiem 6700+, ke hoach 7200+). Chi TMS (FAC01). Container tam sun_test_<ngau
nhien>, thu muc mkdtemp xoa qua dung bien do. Khong dung sun_dw, khong goi Groq / MES.
Ca pha: core_60 bo `< 'Infinity'`; _insp_keys_sql bo `< 'Infinity'`; tong hao hut bo FILTER huu han.
Chay: python tests/test_build_core_b40g5.py (tu Backend).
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
SORTING = "D047001"
APPROVED = "D018003"
PASS = "D024002"
CORE_NG = "coalesce(i.ng_qty > 0 AND i.ng_qty < 'Infinity', false) AS first_ng"
KEYS_NG = "CASE WHEN w.nq > 0 AND w.nq < 'Infinity' THEN true ELSE false END AS ng"
FIN = "qty > '-Infinity' AND qty < 'Infinity' AND sorted_qty > '-Infinity' AND sorted_qty < 'Infinity'"
LOSS_SUM = "sum(qty - sorted_qty) FILTER (WHERE %s AND sorted_qty >= 0)" % FIN  # B40g6(3): bo lo sorted_qty < 0
BAD = ["6711", "6712", "6713", "6714", "6715", "6716"]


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


def with_sql(sub_from, sub_to, fn):
    """Boc bc._psql: cat / thay dung chuoi trong SQL gui di, tra (so lan gap, ket qua fn())."""
    hit, orig = [], bc._psql

    def cut(sql, db):
        if sub_from in sql:
            hit.append(1)
            sql = sql.replace(sub_from, sub_to)
        return orig(sql, db)
    bc._psql = cut
    try:
        r = fn()  # goi truoc khi dem: len(hit) trong cung bieu thuc tuple se doc 0
        return len(hit), r
    finally:
        bc._psql = orig


# ---- phan thuan
_sql = open(os.path.join(bc.SQL_DIR, "core_60_inspection.sql"), encoding="utf-8").read()
check("core_60: first_ng loai NaN va +Infinity bang `< 'Infinity'`", _sql.count(CORE_NG) == 1)
check("_insp_keys_sql: CASE rieng cung dieu kien", bc._insp_keys_sql("FAC01").count(KEYS_NG) == 1)
_src = __import__("inspect").getsource(bc._check_insp_first)
check("_check_insp_first: dem ng_qty >= 'Infinity', tong hao hut co FILTER huu han",
      "ng_qty >= 'Infinity'" in _src and FIN in _src and "FILTER (WHERE {f})" in _src)


def seed_b40g5(db, fac):
    """Goi SAU seed(). Lan kiem 6700+, ke hoach 7200+.
      6700 ng +Infinity PASS -> first_ng false     6701 ng NaN -> false     6702 ng -Infinity -> false
      6703 ng 3 PASS -> true (doi chung)
      6710 qty 100 sorted 90 -> hao hut 10          6717 qty 100 sorted 120 -> hao hut -20, sorted > qty
      6711/6712/6713 qty NaN / +Infinity / -Infinity sorted 50 -> bo
      6714/6715/6716 sorted NaN / +Infinity / -Infinity qty 100 -> bo"""
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731

    def lot(iid, gid, action=None, app=None, sq=None, ng=0, qty=100):
        ins("t_md_good_receipt_plan", i_gr_plan_id=gid, gr_no="GR%d" % gid, gr_type="D020001", material_id=40,
            i_state="RUNNING")
        ins("t_md_purchase_gr_plan", i_gr_plan_id=gid, supplier_id=60, pur_order_no="PUR%d" % gid)
        ins("t_inspection_gr_result", inspection_id=iid, inspection_time="2026-09-17 03:00",
            i_dte_log_i="2026-09-17 01:00", qty=qty, sample_qty=5, ng_qty=ng, qc_result=PASS, i_state="RUNNING")
        ins("t_inspection_gr_plan_result", inspection_id=iid, i_gr_plan_id=gid, action=action, app_status=app,
            sorted_qty=sq)
    lot(6700, 7200, ng="Infinity")
    lot(6701, 7201, ng="NaN")
    lot(6702, 7202, ng="-Infinity")
    lot(6703, 7203, ng=3)
    for iid, qty, sq in ((6710, 100, 90), (6711, "NaN", 50), (6712, "Infinity", 50), (6713, "-Infinity", 50),
                         (6714, 100, "NaN"), (6715, 100, "Infinity"), (6716, 100, "-Infinity"), (6717, 100, 120)):
        lot(iid, iid + 500, SORTING, APPROVED, sq=sq, qty=qty)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_container(cname, check):
            return
        T = "raw_tms_20260918"
        lr.psql("CREATE DATABASE %s" % T)
        load_fixture(cname, T, check)
        seed(T, "FAC01")
        seed_b40g5(T, "FAC01")
        bc.build_db(T, "FAC01")
        q = lambda s: lr.psql(s, T)  # noqa: E731

        got = q("SELECT string_agg(src_id || ':' || first_ng::text, ',' ORDER BY src_id) FROM mes_core.fact_inspection "
                "WHERE src_id BETWEEN 6700 AND 6703")
        check("first_ng: +Infinity / NaN / -Infinity false, 3 true %s" % got,
              got == ["6700:false,6701:false,6702:false,6703:true"])
        check("so MES giu nguyen trong kho (ng / qty / sorted)",
              q("SELECT string_agg(src_id || ':' || ng_qty::text || ':' || qty::text || ':' || "
                "coalesce(sorted_qty::text, '-'), ',' ORDER BY src_id) FROM mes_core.fact_inspection "
                "WHERE src_id IN (6700, 6701, 6711, 6715)")
              == ["6700:Infinity:100:-,6701:NaN:100:-,6711:0:NaN:50,6715:0:100:Infinity"])

        # Nen seed khong co so vo han -> tinh tay phan nen roi cong phan 67xx (6710: 10, 6717: -20)
        base = q("SELECT count(*) || '|' || coalesce(sum(qty - sorted_qty), 0) || '|' || "
                 "count(*) FILTER (WHERE sorted_qty > qty) FROM mes_core.fact_inspection "
                 "WHERE sorted_qty IS NOT NULL AND src_id < 6700")[0].split("|")
        want_loss = int(float(base[1])) - 10
        want = (int(base[0]) + 8, int(base[2]) + 1)

        e, st, logs = check_logged(T, "FAC01")
        check("--check sach %s" % [x[:200] for x in e][:3], e == [])
        check("phep tinh lai doc lap 0/0 %s" % (st.get("inspection_key_diff"),), st.get("inspection_key_diff") == (0, 0))
        check("inspection_ng_nan = ng_qty >= 'Infinity': 6700 6701 (khong 6702) %s" % st.get("inspection_ng_nan"),
              st.get("inspection_ng_nan") == ["6700", "6701"])
        srt = st.get("inspection_sorted") or (None, "x", None)
        check("hao hut: %s lo sorted, tong %s, %s lo sorted > qty (mong %s, %s) %s"
              % (want[0], want_loss, want[1], want, want_loss, srt),
              srt[0] == want[0] and srt[2] == want[1] and float(srt[1]) == want_loss)
        check("lo bi bo khoi hao hut %s" % st.get("inspection_sorted_bad"), st.get("inspection_sorted_bad") == BAD)
        hl = [m for _lv, m in logs if "hao hut sau sorting" in m]
        check("log hao hut dung 1 dong, co so lo bo va id %s" % hl,
              len(hl) == 1 and "bo 6 lo qty / sorted_qty khong huu han: %s" % ", ".join(BAD) in hl[0])
        check("log hao hut khong in NaN / Infinity",
              len(hl) == 1 and not any(w in hl[0].lower() for w in ("nan", "infinity", "inf ")))
        check("khong log WARNING+ nao chua NaN / Infinity",
              not any(("NaN" in m or "Infinity" in m) for lv, m in logs if lv >= logging.WARNING))

        # ---- ca pha 1: core_60 bo `< 'Infinity'` -> 6700 (va 6701 NaN) thanh first_ng true -> --check SAI
        sd = tempfile.mkdtemp(prefix="sun_test_b40g5_sql_")
        try:
            sub = os.path.join(sd, "sql")
            shutil.copytree(bc.SQL_DIR, sub)
            p = os.path.join(sub, "core_60_inspection.sql")
            with open(p, encoding="utf-8") as f:
                s = f.read()
            check("dot bien core_60: tim thay cho sua", s.count(CORE_NG) == 1)
            with open(p, "w", encoding="utf-8") as f:
                f.write(s.replace(CORE_NG, "coalesce(i.ng_qty > 0, false) AS first_ng"))
            bc.build_db(T, "FAC01", sql_dir=sub)
            check("core_60 bo < 'Infinity': 6700 first_ng true",
                  q("SELECT first_ng::text FROM mes_core.fact_inspection WHERE src_id = 6700") == ["true"])
            e = bc.check_db(T, "FAC01")
            check("core_60 bo < 'Infinity' -> --check SAI (6700) %s" % [x[:200] for x in e][:2],
                  any("fact_inspection lech phep tinh lai doc lap" in x and "6700" in x for x in e))
        finally:
            shutil.rmtree(sd, ignore_errors=True)
        bc.build_db(T, "FAC01")
        check("dung lai sach", bc.check_db(T, "FAC01") == [])

        # ---- ca pha 2: _insp_keys_sql bo `< 'Infinity'` (chi phia tinh lai) -> EXCEPT lech 6700
        k, e = with_sql("AND w.nq < 'Infinity'", "", lambda: bc.check_db(T, "FAC01"))
        check("dot bien _insp_keys_sql: tim thay (%d)" % k, k == 1)
        check("_insp_keys_sql bo < 'Infinity' -> --check SAI (6700) %s" % [x[:200] for x in e][:2],
              any("fact_inspection lech phep tinh lai doc lap" in x and "6700" in x for x in e))

        # ---- ca pha 3: tong hao hut bo FILTER huu han -> tong thanh NaN, ca so va log hong
        k, (_e, st3, logs3) = with_sql(LOSS_SUM, "sum(qty - sorted_qty)", lambda: check_logged(T, "FAC01"))
        check("dot bien tong hao hut: tim thay (%d)" % k, k == 1)
        srt3 = st3.get("inspection_sorted") or (None, "x", None)
        hl3 = [m for _lv, m in logs3 if "hao hut sau sorting" in m]
        check("bo FILTER -> tong khong con dung %s (ca nay phai lech)" % (srt3,), str(srt3[1]) != str(srt[1]))
        check("bo FILTER -> log in NaN (bat duoc) %s" % hl3[:1], any("NaN" in m for m in hl3))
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
