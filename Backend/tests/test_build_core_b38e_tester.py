"""B38e — kiem thu doc lap (sun-tester): CATALOG_ROW_FILTER, test tinh S4, `fl IS DISTINCT FROM pl`.

Tinh (khong docker):
  T1 ban chep ham quet S4 phai trung tung byte regex trong test_build_core_b39b_tester.py (lech -> sua ca hai)
  T2 S4 phai bao (SAI hoac khong thay) moi cach doc t_md_uom KHONG loc dong chet: alias, AS alias, xuong dong, chu hoa,
     subquery, USING, LATERAL, public."t_md_uom", "public"."t_md_uom", khong schema, ONLY, FROM(, `'deleted'` chu
     thuong; va KHONG bao oan cach viet `AS u ... u.i_state <> 'DELETED'`
  T3 moi lan nhac ten bang CATALOG_ROW_FILTER trong ma (khong chu thich) cua build_core.py + core_*.sql deu la
     cho doc S4 dem duoc — neu co cach viet S4 khong thay thi so lan nhac > so cho S4 dem
  T4 CATALOG_ROW_FILTER dung bang STATE_LIVE (cung dieu kien JOIN core)

Docker (container tam sun_test_<ngau nhien>, DB tam TEMPLATE):
  E1 hai ban chep DELETED + dong RUNNING (3 dong 1 khoa)            -> khong SAI, fact_stock_move/onhand khong doi
  E2 DELETED + RUNNING + RUNNING                                       -> SAI dung t_md_uom 1 khoa, 1/FAC01
  E3 chi toan dong chet: RUNNING doi DELETED + ban chep DELETED       -> khong SAI danh muc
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

# Ban chep dung nguyen van ba regex cua S4 (T1 do trung voi file goc)
RX_READ = r"(?:\bJOIN\b|\bFROM\b|,|\()\s*(?:ONLY\s+)?(?:\"?public\"?\s*\.\s*\"?%s\b\"?|%s\b|\"%s\"(?=\s*\w))[\s\"]*\)?\s*(?:AS\s+)?(\w+)?"
RX_OK = r"(?i:%s%s)\s*(?:<>\s*'%s'|(?i:NOT\s+IN)\s*\(\s*'%s'\s*\))"
KW_SRC = ('kw = {"ON", "WHERE", "GROUP", "ORDER", "LEFT", "RIGHT", "INNER", "FULL", "CROSS", "NATURAL", "JOIN", "USING",\n'
          '          "AS", "LIMIT", "HAVING", "UNION"}')
KW = {"ON", "WHERE", "GROUP", "ORDER", "LEFT", "RIGHT", "INNER", "FULL", "CROSS", "NATURAL", "JOIN", "USING",
      "AS", "LIMIT", "HAVING", "UNION"}


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    print(("DAT  " if cond else "SAI  ") + name)
    if not cond:
        fails += 1


def s4_scan(txt, t, col, val):
    seen, bad = 0, []
    for m in re.finditer(RX_READ % (t, t, t), txt, re.I):
        al = m.group(1) if m.group(1) and m.group(1).upper() not in KW else None
        rest = txt[m.end():m.end() + 600]
        nj = re.search(r"\bJOIN\b", rest, re.I)
        win = txt[m.start():m.end() + (nj.start() if nj else len(rest))]
        pre = re.escape(al) + r"\." if al else r"(?<![\w.])"
        ok = re.search(RX_OK % (pre, col, val, val), win)
        seen += 1
        if not ok:
            bad.append(txt.count("\n", 0, m.start()) + 1)
    return seen, bad


def static():
    with open(os.path.join(BACKEND, "tests", "test_build_core_b39b_tester.py"), encoding="utf-8") as f:
        src = f.read()
    # T1
    # so tung byte: dong gan regex trong b39b_tester phai la dung chuoi raw chep o day
    for name, rx in (("doc", 'rx_read = r"%s"' % RX_READ),
                     ("loc", 'rx_ok = r"%s"' % RX_OK),
                     ("kw", KW_SRC)):
        check("T1 regex %s cua S4 con nguyen van trong b39b_tester" % name, rx in src)

    t, col, val = "t_md_uom", "i_state", "DELETED"
    # T2: (ten, sql) — deu KHONG loc dong chet that su -> S4 phai khong DAT (seen > 0 va bad rong = lot)
    bad_reads = [
        ("alias khong loc", "LEFT JOIN public.t_md_uom u ON u.i_uom_id = m.x"),
        ("AS alias, loc khong tien to", "LEFT JOIN public.t_md_uom AS u ON u.i_uom_id = m.x AND i_state <> 'DELETED'"),
        ("xuong dong", "LEFT JOIN\n   public.t_md_uom\n   u\n ON u.i_uom_id = m.x"),
        ("chu hoa", "LEFT JOIN PUBLIC.T_MD_UOM U ON U.I_UOM_ID = M.X"),
        ("gia tri chu thuong 'deleted'", "LEFT JOIN public.t_md_uom u ON u.i_uom_id = m.x AND u.i_state <> 'deleted'"),
        ("public.\"t_md_uom\"", "LEFT JOIN public.\"t_md_uom\" u ON u.i_uom_id = m.x"),
        ("\"public\".\"t_md_uom\"", "LEFT JOIN \"public\".\"t_md_uom\" u ON u.i_uom_id = m.x"),
        ("khong schema", "LEFT JOIN t_md_uom u ON u.i_uom_id = m.x"),
        ("ONLY", "LEFT JOIN ONLY public.t_md_uom u ON u.i_uom_id = m.x"),
        ("subquery", "LEFT JOIN (SELECT * FROM public.t_md_uom) u ON u.i_uom_id = m.x"),
        ("FROM(public...)", "SELECT * FROM(public.t_md_uom) u"),
        ("USING", "JOIN public.t_md_uom USING (i_uom_id)"),
        ("LATERAL", "JOIN LATERAL (SELECT * FROM public.t_md_uom x WHERE x.a = m.a) u ON true"),
        ("IS DISTINCT FROM (giu NULL)", "LEFT JOIN public.t_md_uom u ON u.a = m.x AND u.i_state IS DISTINCT FROM 'DELETED'"),
        ("loc alias khac", "LEFT JOIN public.t_md_uom u ON u.a = m.x AND m.i_state <> 'DELETED'"),
    ]
    for name, sql in bad_reads:
        seen, bad = s4_scan(sql, t, col, val)
        check("T2 S4 bat cach doc KHONG loc: %s (seen=%d, bad=%s)" % (name, seen, bad), seen > 0 and bad != [])
    good_reads = [
        ("alias co loc", "LEFT JOIN public.t_md_uom u ON u.i_uom_id = m.x AND u.i_state <> 'DELETED'"),
        ("CTE NOT IN", "uo AS (SELECT i_uom_id FROM public.t_md_uom WHERE i_state NOT IN ('DELETED'))"),
        ("dau phay alias", "FROM public.t_md_material_master m, public.t_md_uom uo WHERE uo.i_state <> 'DELETED'"),
        ("AS alias co loc", "LEFT JOIN public.t_md_uom AS u ON u.i_uom_id = m.x AND u.i_state <> 'DELETED'"),
    ]
    for name, sql in good_reads:
        seen, bad = s4_scan(sql, t, col, val)
        check("T2 S4 DAT cach doc co loc: %s (seen=%d, bad=%s)" % (name, seen, bad), seen == 1 and bad == [])

    # T3: so lan nhac ten bang trong ma (bo chu thich) == so cho S4 dem duoc
    with open(os.path.join(BACKEND, "app", "dw", "build_core.py"), encoding="utf-8") as f:
        py = f.read()
    py_code = "\n".join(re.sub(r"#[^\n]*$", "", ln) if not ln.lstrip().startswith("#") else ""
                        for ln in py.split("\n"))
    srcs = {"build_core.py": py_code}
    for n in sorted(os.listdir(SQL_DIR)):
        if n.startswith("core_") and n.endswith(".sql"):
            with open(os.path.join(SQL_DIR, n), encoding="utf-8") as f:
                srcs[n] = re.sub(r"--[^\n]*", "", f.read())
    for tb in bc.CATALOG_ROW_FILTER:
        fm = re.match(r"(\w+) <> '(\w+)'$", bc.CATALOG_ROW_FILTER[tb])
        for name, txt in srcs.items():
            # tru hang Python "t_md_uom" dung mot minh (CATALOG_UNIQUE / CATALOG_ROW_FILTER), con lai phai la cho doc
            mention = (len(re.findall(r"\b%s\b" % tb, txt, re.I))
                       - len(re.findall(r"(?<![.\w])[\"']%s[\"'](?!\s*\w)" % tb, txt, re.I)))
            seen, bad = s4_scan(txt, tb, fm.group(1), fm.group(2))
            check("T3 %s %s: moi lan nhac trong ma (%d) deu la cho doc S4 dem (%d), khong cho nao thieu loc %s"
                  % (name, tb, mention, seen, bad), mention == seen and bad == [])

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
        run("E3 chi dong chet (DELETED + DELETED)", [ins, "UPDATE public.t_md_uom SET i_state = 'DELETED' "
                                                           "WHERE i_uom_id = 1"], False, False)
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
