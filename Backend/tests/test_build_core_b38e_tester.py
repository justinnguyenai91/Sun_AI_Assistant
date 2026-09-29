"""B38e — kiem thu doc lap (sun-tester): CATALOG_ROW_FILTER, `fl IS DISTINCT FROM pl`.

(Vong 3: bo T1-T3 — phep kiem tinh S4 bang regex da bo, thay bang D10/D11 cua test_build_core_b39b_tester.py so
so dong moi bang mes_core: JOIN uom quen loc dong chet lo ra qua nhan dong that.)

Tinh (khong docker):
  T4 CATALOG_ROW_FILTER dung bang STATE_LIVE (cung dieu kien JOIN core)

Docker (container tam sun_test_<ngau nhien>, DB tam TEMPLATE):
  E1 hai ban chep DELETED + dong RUNNING (3 dong 1 khoa)            -> khong SAI, fact_stock_move/onhand khong doi
  E2 DELETED + RUNNING + RUNNING                                       -> SAI dung t_md_uom 1 khoa, 1/FAC01
  E3 chi toan dong chet: RUNNING doi DELETED + ban chep DELETED       -> khong SAI danh muc, fact khong doi
  E4 ban chep i_state 'deleted' (chu thuong: JOIN `<> 'DELETED'` giu) -> SAI (JOIN core that su nhan dong)
  E5 ban chep i_state '' (rong)                                       -> SAI
  E6 ban chep DELETED o nha may khac (DJVN1) + RUNNING o FAC01 trung -> SAI chi FAC01
  E7 fl NULL: vi du cua kg_edge van co du 7 truong (concat_ws bo NULL -> truong lech vi tri)
"""
import io
import os
import re
import secrets
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _core_base import IMAGE, load_fixture, seed, sh, start_container  # noqa: E402
from _fact_base import ENV_KEYS, docker_ok, restore_env  # noqa: E402

import logging  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout)
fails = 0
n_checks = 0
FAC = "FAC01"
BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SQL_DIR = os.path.join(BACKEND, "app", "dw", "sql")


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    print(("DAT  " if cond else "SAI  ") + name)
    if not cond:
        fails += 1


def static():
    # T4
    check("T4 CATALOG_ROW_FILTER[t_md_uom] == STATE_LIVE (%r)" % bc.CATALOG_ROW_FILTER.get("t_md_uom"),
          bc.CATALOG_ROW_FILTER.get("t_md_uom") == bc.STATE_LIVE == "i_state <> 'DELETED'")


def cat_errs(e):
    return [x for x in e if x.startswith("danh muc raw")]


def docker_cases():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    base = "raw_tms_20260901"
    n = [1]

    def fresh():
        n[0] += 1
        db = "raw_tms_202609%02d" % (n[0] + 1)
        lr.psql("CREATE DATABASE %s TEMPLATE %s" % (db, base))
        return db

    try:
        if not start_container(cname, check):
            return
        lr.psql("CREATE DATABASE %s" % base)
        load_fixture(cname, base, check)
        seed(base, FAC)
        q = lr.psql
        db0 = fresh()
        bc.build_db(db0, FAC)
        e0 = bc.check_db(db0, FAC, {})
        check("E0 DB sach -> --check DAT %s" % e0, e0 == [])
        cnt = lambda db, t: int(q("SELECT count(*) FROM mes_core.%s" % t, db)[0])  # noqa: E731
        facts = ("fact_stock_move", "fact_stock_onhand", "fact_stock_month")
        base_n = {t: cnt(db0, t) for t in facts}
        live = "i_state = 'RUNNING' AND i_uom_id = 1"

        def run(tag, sqls, want_dup, want_same, pre=None):
            db = fresh()
            if pre:
                q(pre, db)
            for s in sqls:
                q(s, db)
            try:
                bc.build_db(db, FAC)
            except bc.CoreError:
                pass
            st = {}
            e = bc.check_db(db, FAC, st)
            ce = cat_errs(e)
            got = {t: cnt(db, t) for t in facts}
            if want_dup:
                check("%s -> SAI danh muc dung t_md_uom 1 khoa 1/FAC01 %s %s" % (tag, ce, st.get("catalog_dup")),
                      len(ce) == 1 and ce[0].startswith("danh muc raw t_md_uom: 1 khoa") and "1/FAC01" in ce[0]
                      and st.get("catalog_dup") == {"t_md_uom": (1, 1)})
            else:
                check("%s -> khong SAI danh muc %s %s" % (tag, ce, st.get("catalog_dup")),
                      ce == [] and st.get("catalog_dup") == {})
            if want_same:
                check("%s fact khong doi %s == %s" % (tag, got, base_n), got == base_n)
            else:
                print("     (thong tin) %s fact %s (goc %s)" % (tag, got, base_n))
            return e, got

        ins = "INSERT INTO public.t_md_uom SELECT * FROM public.t_md_uom WHERE %s" % live
        last = ("UPDATE public.t_md_uom SET i_state = %s WHERE ctid = (SELECT max(ctid) FROM public.t_md_uom "
                "WHERE i_uom_id = 1 AND i_state = 'RUNNING')")
        run("E1 RUNNING + DELETED + DELETED", [ins, last % "'DELETED'", ins, last % "'DELETED'"], False, True)
        run("E2 DELETED + RUNNING + RUNNING", [ins, last % "'DELETED'", ins], True, False)
        # E3: uom 1 chet het -> fact noi uom bang LEFT JOIN (JOIN trong CTE don vi danh muc cung duoc LEFT JOIN vao
        # fact) nen don vi mat nhung so dong giu nguyen; JOIN uom nao lam roi dong fact se lo o day
        run("E3 chi dong chet (DELETED + DELETED)", [ins, "UPDATE public.t_md_uom SET i_state = 'DELETED' "
                                                           "WHERE i_uom_id = 1"], False, True)
        e, got = run("E4 RUNNING + 'deleted' chu thuong", [ins, last % "'deleted'"], True, False)
        run("E5 RUNNING + '' rong", [ins, last % "''"], True, False)
        # E6: ban chep DELETED o DJVN1 khong lien quan; ban chep RUNNING o FAC01 thi SAI chi FAC01
        run("E6 DELETED o DJVN1 + RUNNING trung o FAC01",
            [ins, "UPDATE public.t_md_uom SET i_state = 'DELETED', i_factory_code = 'DJVN1' WHERE ctid = "
                  "(SELECT max(ctid) FROM public.t_md_uom WHERE i_uom_id = 1)", ins], True, False)

        # E7 fl NULL -> vi du kg_edge co du 7 truong (concat_ws bo NULL). Fixture goc: xoa chuyen moi dong loi
        db = fresh()
        bc.build_db(db, FAC)
        q("UPDATE mes_core.fact_defect SET line_code = NULL", db)
        ek = [x for x in bc.check_db(db, FAC) if x.startswith("kg_edge: ")]
        vd = re.search(r"\(vd ([^)]*)\)", ek[0]) if ek else None
        ex = vd.group(1).split(", ") if vd else []
        check("E7 fl NULL: kg_edge SAI co vi du %s" % ek, ex != [])
        check("E7 fl NULL: moi vi du co 7 truong (source:id:level:fl:pt:pi:pl) de biet fl rong %s" % ex,
              ex != [] and all(len(x.split(":")) == 7 for x in ex))
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])


static()
if docker_ok():
    docker_cases()
else:
    print("BO QUA phan docker — khong co docker (hoac khong co image %s)" % IMAGE)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
