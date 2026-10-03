# -*- coding: utf-8 -*-
"""Ca co tinh lam hong fact_stock_month (B03e1) — bo sung cua nguoi kiem thu (sun-tester, 21/09):
ranh gioi moc go-live DJVN (2026-05/2026-06, thang NULL), nhan trung qua hai kho, suy don vi khi vat tu
doi don vi giua cac thang / don vi chi thay truoc moc, bang ton trong, TMS khong bi moc.

Chay:  python tests/test_build_core_stock_hong.py   (tu thu muc Backend). Khong goi Groq / MES.
Tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp
xoa qua dung bien do. Khong dung toi sun_dw, sun_postgres hay _data.
"""
import io
import logging
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
IMAGE = "dthausdockerhub/aichatbox:sun-postgres"
ENV_KEYS = ("DW_PG_EXEC", "DW_PG_USER")
FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "raw_dim_schema.sql")


n_checks = 0  # so check() thuc chay, in o dong cuoi (B03z: doi chieu khi tach/doi bo, khong mat ca)


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def note(msg):
    print("GHI NHAN", msg)


def sh(args, **kw):
    kw.setdefault("stdin", subprocess.DEVNULL)
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


_COLS = {}


def insert(db, table, factory, **vals):
    key = (db, table)
    if key not in _COLS:
        _COLS[key] = lr.psql("SELECT column_name || '|' || data_type || '|' || is_nullable FROM "
                             "information_schema.columns WHERE table_schema='public' AND table_name=%s "
                             "ORDER BY ordinal_position" % lr._lit(table), db)
    names, values = [], []
    for row in _COLS[key]:
        c, typ, nullable = row.split("|")
        if c in vals:
            v = vals[c]
            v = "NULL" if v is None else (lr._lit(v) if isinstance(v, str) else str(v))
        elif c == "i_factory_code" or c.endswith("factory_code"):
            v = lr._lit(factory)
        elif nullable == "YES":
            continue
        elif typ in ("character varying", "text"):
            v = "'x'"
        elif typ.startswith("timestamp"):
            v = "now()"
        elif typ == "boolean":
            v = "false"
        else:
            v = "0"
        names.append(c)
        values.append(v)
    lr.psql("INSERT INTO public.%s (%s) VALUES (%s)" % (lr._q(table), ", ".join(names), ", ".join(values)), db)


def stock_errs(db, fac, stats=None):
    """Chi loi cua fact_stock_month (fixture trong co the lam cac bang khac bao loi khong lien quan)."""
    return [e for e in bc.check_db(db, fac, stats) if "stock" in e]


# Bo SQL chi du dung fact_stock_month (B03z): dot bien core_70 va thang rac chi can nhanh ton -> khong dung lai
# ca sau fact moi lan. mes_core sau lan dung nay THIEU cac bang khac -> ai dung no phai run() day du ngay sau.
STOCK_ONLY_SQL = ("core_00_begin.sql", "core_05_util.sql", "core_70_stock.sql", "core_99_swap.sql")


def stock_sql_dir(tmp, name, pairs=(), label="(n5)"):
    """Chep STOCK_ONLY_SQL vao thu muc con cua `tmp` (mkdtemp cua bo nay), thay tung cap (a, b) trong core_70."""
    d = os.path.join(tmp, "sql_" + name)
    os.makedirs(d)
    for f in bc.sql_files():
        if os.path.basename(f) in STOCK_ONLY_SQL:
            shutil.copy(f, d)
    check("%s %s: du %d file SQL ton" % (label, name, len(STOCK_ONLY_SQL)), sorted(os.listdir(d)) == list(STOCK_ONLY_SQL))
    p = os.path.join(d, "core_70_stock.sql")
    with open(p, encoding="utf-8") as fh:
        s = fh.read()
    for a, b in pairs:
        check("%s %s: tim thay %r" % (label, name, a), a in s)
        s = s.replace(a, b)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(s)
    return d


def block_n(db, stk, tmp):
    """(n) B03e1 — chuyen tu test_build_core_fact_hong.py (B03z): ton cuoi ky tren DB TMS chi co bang ton.
    Trong tam: moi tong ton theo scope x thang phai bang raw, don vi nam trong khoa, thang rac lam ca lan dung
    dung lai. current_qty 777 o moi dong: lay nham cot la tong lech ngay."""
    q = lambda s: lr.psql(s, db)  # noqa: E731
    run = lambda *a: bc.main(["--dest", tmp, "--source", "TMS"] + list(a))  # noqa: E731
    chk = lambda: bc.main(["--check", "--source", "TMS"])  # noqa: E731
    errs = lambda: bc.check_db(db, "FAC01")  # noqa: E731
    # Chi phan ton cua --check: (n4)/(n5) chi sua fact_stock_month, cac phep kiem bang khac khong lien quan
    serrs = lambda: bc._check_stock(db, set(), None, "FAC01")  # noqa: E731
    only_core = lambda: q("SELECT string_agg(nspname, ',') FROM pg_namespace "  # noqa: E731
                          "WHERE nspname LIKE 'mes_core%'") == ["mes_core"]
    ns = lambda: int(q("SELECT count(*) FROM mes_core.fact_stock_month")[0])  # noqa: E731
    sq = lambda cond: q("SELECT coalesce(sum(closing_qty)::text, '-') FROM mes_core.fact_stock_month "  # noqa: E731
                        "WHERE %s" % cond)[0]
    wh, ln, sp, mt = (bc.STOCK_SOURCE[s] for s in ("warehouse", "line", "supplier", "maintenance"))
    stk(wh, 7000, stock="WH1", closing_qty=10)
    stk(wh, 7001, stock="WH1", unit_id="", closing_qty=3)
    stk(wh, 7002, stock="WH1", month="2026-07", closing_qty=7)
    stk(wh, 7003, stock="WH1", material_code="M2", unit_id="Pcs", closing_qty=2)
    stk(wh, 7004, stock="WH1", material_code="M2", unit_id="PCS", closing_qty=4)
    stk(wh, 7005, stock="WH1", closing_qty=999, i_state="DELETED")
    # 7006 + 7007 cung nhan LB9 cung thang, noi dung y het -> chi giu 7006 (nhan khong the trung)
    stk(wh, 7006, stock="WH1", closing_qty=10, label_no="LB9")
    stk(wh, 7007, stock="WH1", closing_qty=10, label_no="LB9")
    stk(ln, 7100, line="L01", closing_qty=20)
    # 7101 don vi rong -> lay EA (don vi duy nhat cua M1 tren line) -> cung nhom voi 7100
    stk(ln, 7101, line="L01", unit_id="", closing_qty=5)
    stk(sp, 7200, supplier="PT60", unit_id="KG", closing_qty=1.5)
    stk(mt, 7300, stock="MT1", month="2026-07", material_code="M3", closing_qty=4)
    ok = (run() == 0 and chk() == 0 and ns() == 7 and sq("scope='warehouse'") == "36" and sq("scope='line'") == "25"
          and q("SELECT unit||':'||unit_filled||':'||src_rows FROM mes_core.fact_stock_month WHERE scope='line'")
          == ["EA:true:2"])
    check("(n) co ban ton -> dung 0, --check 0, 7 dong %s" % ("" if ok else errs()), ok)
    # (n1) thang rac -> ROLLBACK, ban cu nguyen, loi chi lenh tim dong hong. '2026-8' va ' 2026-08'
    # Postgres tu doc duoc thanh ngay -> chi regex moi chan duoc; '2026-13' phai hien trong lenh tim.
    # main() chi thu voi gia tri dau (duong main -> 1); cac gia tri sau goi thang build_db voi bo SQL chi co
    # nhanh ton (lan dung nao cung ROLLBACK -> mes_core day du cu van nguyen, khong can dung lai)
    d_n1 = stock_sql_dir(tmp, "n1", label="(n1)")
    for i, v in enumerate(("2026/08", "2026-8", " 2026-08", "2026-08 ", "2026-13", "", "abc", "08/2026")):
        stk(wh, 7009, stock="WH1", month=v)
        if i == 0:
            check("(n1) month %r -> main dung 1" % v, run() == 1)
        try:
            bc.build_db(db, "FAC01", sql_dir=d_n1)
            check("(n1) month %r -> build_db phai loi" % v, False)
        except bc.CoreError as ex:
            check("(n1) month %r -> loi co DATE_HINT + ten bang ton (%s)" % (v, str(ex)[:120]),
                  bc.DATE_HINT in str(ex) and "thang-sai:" in str(ex)
                  and ("public.%s WHERE month !~ '%s'" % (wh, bc.MONTH_RX)) in str(ex))
        # ban cu la ban DAY DU (con fact_production_scan), khong phai ban chi co ton
        check("(n1) month %r -> ban cu nguyen" % v, ns() == 7 and only_core()
              and q("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'mes_core' "
                    "AND table_name = 'fact_production_scan'") == ["1"])
        q("DELETE FROM public.%s WHERE %s_id=7009" % (wh, wh[2:]))
    # Dong DELETED mang thang rac khong duoc lam hong lan dung (loc truoc khi ::date)
    stk(wh, 7010, stock="WH1", month="rac", i_state="DELETED")
    check("(n1) thang rac o dong DELETED -> dung 0, --check 0", run() == 0 and errs() == [] and ns() == 7)
    q("DELETE FROM public.%s WHERE %s_id=7010" % (wh, wh[2:]))
    # month NULL -> dong van vao (month_start/is_latest NULL) -> --check bat
    stk(wh, 7011, stock="WH1", month=None)
    run()
    e = errs()
    check("(n1) month NULL -> --check bat month_start + is_latest NULL %s" % e,
          any("fact_stock_month.month_start NULL 1" in x for x in e)
          and any("fact_stock_month.is_latest NULL 1" in x for x in e))
    q("DELETE FROM public.%s WHERE %s_id=7011" % (wh, wh[2:]))
    check("sau (n1) sach", run() == 0 and errs() == [] and ns() == 7)

    # (n2) raw doi kieu closing_qty sang chuoi: so thi van numeric, chu rac thi ROLLBACK
    q("ALTER TABLE public.%s ALTER COLUMN closing_qty TYPE varchar(255)" % wh)
    q("UPDATE public.%s SET closing_qty='12.5' WHERE %s_id=7000" % (wh, wh[2:]))
    check("(n2) closing_qty chuoi '12.5' -> dung 0, --check 0, van numeric",
          run() == 0 and errs() == [] and sq("scope='warehouse' AND month='2026-08' AND unit='EA'") == "22.5")
    q("UPDATE public.%s SET closing_qty='abc' WHERE %s_id=7000" % (wh, wh[2:]))
    check("(n2) closing_qty 'abc' -> dung 1, ban cu nguyen",
          run() == 1 and sq("scope='warehouse' AND month='2026-08' AND unit='EA'") == "22.5" and only_core())
    q("UPDATE public.%s SET closing_qty='10' WHERE %s_id=7000" % (wh, wh[2:]))
    q("ALTER TABLE public.%s ALTER COLUMN closing_qty TYPE double precision USING closing_qty::double precision" % wh)
    check("sau (n2) sach", run() == 0 and errs() == [] and sq("scope='warehouse'") == "36")
    # (n2b) NaN trong raw -> --check SAI
    q("UPDATE public.%s SET closing_qty='NaN' WHERE %s_id=7100" % (ln, ln[2:]))
    run()
    e = errs()
    check("(n2b) closing_qty NaN -> --check bat %s" % e,
          any("fact_stock_month.closing_qty NaN/Infinity 1 dong" in x for x in e))
    q("UPDATE public.%s SET closing_qty=20 WHERE %s_id=7100" % (ln, ln[2:]))
    check("sau (n2b) sach", run() == 0 and errs() == [])

    # (n3) cot cua mes_core bi doi kieu -> --check (day du: kiem kieu nam o check_db) bao kieu, khong no giua chung
    for col in ("closing_qty", "is_latest", "src_rows", "month_start", "unit_filled"):
        q("ALTER TABLE mes_core.fact_stock_month ALTER COLUMN %s TYPE text" % col)
        try:
            e = errs()
        except bc.CoreError as ex:
            e = ["NO: %s" % ex]
        check("(n3) fact_stock_month.%s thanh text -> --check bao kieu %s" % (col, e),
              any(("fact_stock_month.%s kieu text" % col) in x for x in e) and not any(x.startswith("NO:") for x in e))
        run()

    # (n4) mes_core bi sua tay / SQL sai -> phan ton cua --check bat tung loai
    def broken(sql, want, label):
        q(sql)
        e = serrs()
        check("(n4) %s -> --check bat %r %s" % (label, want, e), any(want in x for x in e))
        run()
    broken("DELETE FROM mes_core.fact_stock_month WHERE scope='supplier'", "thieu scope supplier", "mat scope")
    broken("DELETE FROM mes_core.fact_stock_month WHERE scope='warehouse' AND unit=''",
           "scope=warehouse lech raw o 1 thang: 2026-08 src_rows 4 != raw 5 dong", "mat mot nhom")
    broken("UPDATE mes_core.fact_stock_month SET closing_qty = closing_qty + 0.001 WHERE scope='line'",
           "scope=line lech raw o 1 thang: 2026-08 closing_qty 25.001 != raw 25", "lech tong 0.001")
    broken("UPDATE mes_core.fact_stock_month SET is_latest = false WHERE scope='maintenance'",
           "scope=maintenance is_latest sai: 0 thang", "scope mat thang moi nhat")
    broken("UPDATE mes_core.fact_stock_month SET is_latest = true WHERE scope='warehouse'",
           "scope=warehouse is_latest sai: 2 thang", "hai thang is_latest")
    broken("UPDATE mes_core.fact_stock_month SET scope='kho' WHERE scope='warehouse'", "scope la: kho", "scope la")
    broken("INSERT INTO mes_core.fact_stock_month SELECT * FROM mes_core.fact_stock_month WHERE scope='line'",
           "trung (scope, month, material_code, location, unit): 1 dong thua", "trung khoa")
    # Lech duoi nguong 1e-6 (thu tu cong double -> numeric) khong phai loi
    q("UPDATE mes_core.fact_stock_month SET closing_qty = closing_qty + 0.0000001 WHERE scope='line'")
    e = errs()
    check("(n4) lech 1e-7 -> van DAT %s" % e, e == [])
    # mot lan qua main --check: loi o tren thuc su lam thoat 1
    q("DELETE FROM mes_core.fact_stock_month WHERE scope='supplier'")
    check("(n4) mat scope -> main --check 1", chk() == 1)
    check("sau (n4) sach", run() == 0 and chk() == 0 and ns() == 7)

    # (n5) DOT BIEN core_70 (ban sao trong thu muc tam, file that khong doi) -> --check phai bat. Chi dung nhanh
    # ton (STOCK_ONLY_SQL) va chi goi phan ton cua --check; hoan tac bang run() day du ngay sau moi dot bien.
    unit_expr = "upper(trim(coalesce(k.unit_id, '')))"
    mutants = (
        # bo don vi khoi khoa: tong src_rows/closing_qty VAN khop -> chi so nhom bat duoc
        ("bo_unit", [("GROUP BY scope, month, material_code, location, unit\n",
                      "GROUP BY scope, month, material_code, location\n"),
                     ("           location,\n           unit,\n", "           location,\n           max(unit) AS unit,\n")],
         "scope=warehouse lech raw o 1 thang: 2026-08 2 nhom != raw 3 khoa"),
        # bo upper(): 'Pcs' va 'PCS' thanh hai dong
        ("bo_upper", [(unit_expr, "trim(coalesce(k.unit_id, ''))")],
         "scope=warehouse lech raw o 1 thang: 2026-08 4 nhom != raw 3 khoa"),
        # quen loc DELETED o nhanh kho: +999
        ("bo_loc", [("FROM public.%s k\n    WHERE :stock_filter" % wh, "FROM public.%s k\n    WHERE true" % wh)],
         "scope=warehouse lech raw o 1 thang: 2026-08 src_rows 6 != raw 5 dong"),
        # bo khu nhan trung: 7007 (cung nhan LB9 voi 7006) vao lai
        ("bo_khu_nhan", [("WHERE k.rn = 1 OR nullif(trim(k.label_no), '') IS NULL", "WHERE true")],
         "scope=warehouse lech raw o 1 thang: 2026-08 src_rows 6 != raw 5 dong"),
        # lay current_qty thay closing_qty (nhanh line)
        ("current_qty", [("k.line, %s, k.closing_qty::numeric" % unit_expr, "k.line, %s, k.current_qty::numeric" % unit_expr)],
         "scope=line lech raw o 1 thang: 2026-08 closing_qty 1554 != raw 25"),
        # bo suy don vi: 7101 tach thanh nhom '' rieng
        # (B03y: bieu thuc co them buoc danh muc cu)
        ("bo_suy_don_vi", [("coalesce(cu.unit, lu.unit, k.unit)           AS unit", "k.unit AS unit")],
         "scope=line lech raw o 1 thang: 2026-08 2 nhom != raw 1 khoa"),
        # suy don vi ca o scope khac line: kho 7001 (rong) bi gan EA
        ("suy_khac_scope", [("LEFT JOIN lu ON k.scope = 'line' AND", "LEFT JOIN lu ON")],
         "scope=warehouse lech raw o 1 thang: 2026-08 2 nhom != raw 3 khoa"),
        # is_latest tren ca bang thay vi tung scope: bao tri (2026-07) mat thang moi nhat
        ("latest_ca_bang", [("OVER (PARTITION BY scope)", "OVER ()")],
         "scope=maintenance is_latest sai: 0 thang"),
    )
    for name, pairs, want in mutants:
        d = stock_sql_dir(tmp, name, pairs)
        try:
            bc.build_db(db, "FAC01", sql_dir=d)
            e = serrs()
        except bc.CoreError as ex:
            e = ["DUNG LOI: %s" % ex]
        check("(n5) dot bien %s -> --check bat %r %s" % (name, want, e), any(want in x for x in e))
        # B03z: dot bien nao doi nhom thi phep tinh lai doc lap cung phai bat (khong chi phep dem theo thang)
        if name != "latest_ca_bang":
            check("(n5) dot bien %s -> phep doc lap cung bat %s" % (name, e),
                  any("lech phep tinh lai doc lap" in x for x in e))
        # hoan tac: dung lai tu SQL that (file that khong he bi sua) — mes_core lai du bang
        check("(n5) hoan tac %s -> dung lai 0" % name, run() == 0 and ns() == 7)
    check("sau (n5) sach", errs() == [])


def main():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_stk_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw",
                "-e", "POSTGRES_PASSWORD=" + secrets.token_hex(12), "-e", "POSTGRES_DB=sun_dw", IMAGE])
        if r.returncode != 0:
            check("docker run: " + r.stderr.strip(), False)
            return
        # B03f2c: initdb khoi dong lai server -> cho N lan SELECT 1 lien tiep, khong tin mot lan pg_isready
        from _fact_base import wait_container
        if not wait_container(cname):
            check("postgres trong %s khong san sang" % cname, False)
            return  # finally van don container
        time.sleep(2)
        os.environ.update({"DW_PG_EXEC": "docker exec -i " + cname, "DW_PG_USER": "sun_dw"})
        with open(FIXTURE, "r", encoding="utf-8") as f:
            schema = f.read()
        dbs = {"DJVN1": "raw_djvn_20260918", "FAC01": "raw_tms_20260918"}
        for db in dbs.values():
            lr.psql("CREATE DATABASE %s" % db)
            r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", db, "-X", "-q", "-v", "ON_ERROR_STOP=1",
                    "-f", "-"], input=schema, stdin=None)
            check("nap fixture %s: %s" % (db, r.stderr.strip()[-300:]), r.returncode == 0)
        wh, ln, sp, mt = (bc.STOCK_SOURCE[s] for s in ("warehouse", "line", "supplier", "maintenance"))

        cat_ids = {}

        def mk(db, fac):
            def stk(tbl, sid, **kw):
                base = {tbl[2:] + "_id": sid, "month": "2026-08", "material_id": "40", "material_code": "M1",
                        "material_desc": "m1", "unit_id": "EA", "closing_qty": 1, "current_qty": 777,
                        "i_state": "RUNNING"}
                base.update(kw)
                code = base["material_code"]
                if tbl in (wh, mt) and "material_id" not in kw and code is not None:
                    # B09c2b2: kho / bao tri lay ma DANH MUC qua material_id -> moi chuoi ma cua ca la mot vat tu
                    # danh muc rieng (khong don vi: buoc don vi danh muc cua line can i_main_unit -> khong anh huong)
                    if (db, code) not in cat_ids:
                        cat_ids[(db, code)] = "R:" + code
                        insert(db, "t_md_material_master", fac, i_material_master_id=90000 + len(cat_ids),
                               i_code=code, i_name=code, i_state="RUNNING", i_material_id="R:" + code)
                    base["material_id"] = cat_ids[(db, code)]
                insert(db, tbl, fac, **base)
            return stk

        dj, tm = dbs["DJVN1"], dbs["FAC01"]
        q = lambda s, db=dj: lr.psql(s, db)  # noqa: E731
        rows = lambda db, cond="true": q("SELECT string_agg(scope||':'||month||':'||material_code||':'||location||':'||unit"  # noqa: E731
                                         "||':'||unit_filled||':'||closing_qty||':'||src_rows||':'||is_latest, ',' ORDER BY "
                                         "scope COLLATE \"C\", month, material_code COLLATE \"C\", location COLLATE \"C\", "
                                         "unit COLLATE \"C\") FROM mes_core.fact_stock_month WHERE %s" % cond, db)[0]

        # (s0) bon bang ton trong -> dung duoc, 0 dong, --check khong loi ton
        bc.build_db(dj, "DJVN1")
        check("(s0) bang ton trong -> 0 dong", q("SELECT count(*) FROM mes_core.fact_stock_month") == ["0"])
        e = stock_errs(dj, "DJVN1")
        check("(s0) bang ton trong -> --check khong loi ton %s" % e, e == [])

        # (s1) ranh gioi moc go-live DJVN: 2026-05 bo, 2026-06 giu, 2025-12 bo, 2027-01 giu (va la is_latest)
        s = mk(dj, "DJVN1")
        s(wh, 1, stock="WH1", month="2026-05", closing_qty=5)
        s(wh, 2, stock="WH1", month="2026-06", closing_qty=6)
        s(wh, 3, stock="WH1", month="2025-12", closing_qty=12)
        s(wh, 4, stock="WH1", month="2027-01", closing_qty=1)
        s(wh, 5, stock="WH1", month="2026-05", closing_qty=500, i_state="DELETED")
        # (s2) nhan trung qua HAI kho khac nhau cung thang -> chi giu id nho nhat (nhan la duy nhat trong nha may)
        s(wh, 10, stock="WHA", closing_qty=3, label_no="LBX")
        s(wh, 11, stock="WHB", closing_qty=4, label_no="LBX")
        # nhan trung nhung dong id nho la DELETED -> dong RUNNING (id lon) phai duoc giu
        s(wh, 12, stock="WHA", closing_qty=900, label_no="LBY", i_state="DELETED")
        s(wh, 13, stock="WHA", closing_qty=9, label_no="LBY")
        # nhan trung cung chuoi nhung dong id nho nam TRUOC moc (khac thang) -> khong lien quan, giu ca hai
        s(wh, 14, stock="WHA", month="2026-05", closing_qty=70, label_no="LBZ")
        s(wh, 15, stock="WHA", month="2026-06", closing_qty=7, label_no="LBZ")
        # vong 2: ' LBX ' (khoang trang thua) la cung nhan LBX -> bo (id lon hon)
        s(wh, 16, stock="WHB", closing_qty=5, label_no=" LBX ")
        # (s3) suy don vi line:
        #  M7: EA chi o 2026-06, dong rong 2026-08 -> EA (don vi duy nhat tren toan lich su da loc)
        s(ln, 100, line="L1", material_code="M7", month="2026-06", unit_id="EA", closing_qty=1)
        s(ln, 101, line="L1", material_code="M7", month="2026-08", unit_id="", closing_qty=2)
        #  M8: KG chi o 2026-05 (truoc moc, bi loai) -> khong duoc dung de suy; dong rong 2026-08 giu ''
        s(ln, 102, line="L1", material_code="M8", month="2026-05", unit_id="KG", closing_qty=1)
        s(ln, 103, line="L1", material_code="M8", month="2026-08", unit_id=None, closing_qty=3)
        #  M9: EA thang 06, PCS thang 08 (doi don vi giua thang) -> dong rong 08 KHONG doan
        s(ln, 104, line="L1", material_code="M9", month="2026-06", unit_id="EA", closing_qty=1)
        s(ln, 105, line="L1", material_code="M9", month="2026-08", unit_id="PCS", closing_qty=1)
        s(ln, 106, line="L1", material_code="M9", month="2026-08", unit_id=" ", closing_qty=4)
        #  M10: line chi 'ea' (thuong), kho ghi KG -> line rong lay EA (chi dung don vi line); kho khong bi suy
        s(ln, 107, line="L1", material_code="M10", month="2026-07", unit_id="ea", closing_qty=1)
        s(ln, 108, line="L2", material_code="M10", month="2026-08", unit_id="", closing_qty=5)
        s(wh, 20, stock="WH1", material_code="M10", unit_id="KG", closing_qty=2)
        s(wh, 21, stock="WH1", material_code="M10", unit_id="", closing_qty=8)
        #  M11: dong rong o NCC va bao tri -> khong suy du line co don vi
        s(ln, 109, line="L1", material_code="M11", unit_id="SET", closing_qty=1)
        s(sp, 200, supplier="P1", material_code="M11", unit_id="", closing_qty=2)
        s(mt, 300, stock="MT1", material_code="M11", month="2026-07", unit_id=None, closing_qty=3)
        bc.build_db(dj, "DJVN1")
        st = {}
        e = stock_errs(dj, "DJVN1", st)
        check("(s1) DJVN --check khong loi ton %s" % e, e == [])
        check("(s1) ranh gioi: 2026-05/2025-12 bo, 2026-06/2027-01 giu %s" % rows(dj, "scope='warehouse' AND location='WH1' "
                                                                                    "AND material_code='M1'"),
              rows(dj, "scope='warehouse' AND location='WH1' AND material_code='M1'")
              == "warehouse:2026-06:M1:WH1:EA:false:6:1:false,warehouse:2027-01:M1:WH1:EA:false:1:1:true")
        check("(s1) dem dong truoc moc (khong tinh DELETED) %s" % st.get("stock_before_go_live"),
              st.get("stock_before_go_live") == {"warehouse": {"2025-12": 1, "2026-05": 2}, "line": {"2026-05": 1}})
        check("(s1) is_latest kho = 2027-01, line = 2026-08, bao tri = 2026-07 %s" % st.get("stock_latest"),
              st.get("stock_latest") == {"warehouse": "2027-01", "line": "2026-08", "supplier": "2026-08",
                                         "maintenance": "2026-07"})
        got = rows(dj, "scope='warehouse' AND location IN ('WHA','WHB')")
        check("(s2) nhan trung qua hai kho -> giu id nho nhat (WHA 3), khong co WHB; LBY giu 9; LBZ 06 giu %s" % got,
              got == "warehouse:2026-06:M1:WHA:EA:false:7:1:false,warehouse:2026-08:M1:WHA:EA:false:12:2:false")
        check("(s2) stats nhan trung (trim): 1 nhan, bo 2 dong, 1 nhan khac noi dung %s" % st.get("stock_label_dup"),
              st.get("stock_label_dup") == {"warehouse": (1, 2, 1)})
        got = rows(dj, "scope='line'")
        check("(s3) suy don vi line (M7 EA, M8 rong vi KG truoc moc, M9 rong vi doi don vi, M10 EA) %s" % got,
              got == "line:2026-06:M7:L1:EA:false:1:1:false,line:2026-06:M9:L1:EA:false:1:1:false,"
                     "line:2026-07:M10:L1:EA:false:1:1:false,line:2026-08:M10:L2:EA:true:5:1:true,"
                     "line:2026-08:M11:L1:SET:false:1:1:true,line:2026-08:M7:L1:EA:true:2:1:true,"
                     "line:2026-08:M8:L1::false:3:1:true,line:2026-08:M9:L1::false:4:1:true,"
                     "line:2026-08:M9:L1:PCS:false:1:1:true")
        got = rows(dj, "material_code IN ('M10','M11') AND scope <> 'line'")
        check("(s3) khong suy o kho/NCC/bao tri %s" % got,
              got == "maintenance:2026-07:M11:MT1::false:3:1:true,supplier:2026-08:M11:P1::false:2:1:true,"
                     "warehouse:2026-08:M10:WH1::false:8:1:false,warehouse:2026-08:M10:WH1:KG:false:2:1:false")

        # (s4) thang NULL o DJVN: bo loc moc `NOT (month ~ rx AND month < moc)` = NULL -> dong bi loai AM THAM
        # (khong vao core, khong vao so dem --check, khong vao so dem truoc moc). O TMS cung dong do lam
        # --check SAI (month_start NULL). Mong doi: DJVN cung phai bi bat (loi dung hoac --check SAI).
        s(wh, 30, stock="WH1", month=None, closing_qty=1000)
        failed_build = False
        try:
            bc.build_db(dj, "DJVN1")
        except bc.CoreError:
            failed_build = True
        e = stock_errs(dj, "DJVN1")
        check("(s4) DJVN thang NULL (1000 ton) khong duoc bien mat am tham: build loi hoac --check bat; build loi=%s, "
              "--check=%s" % (failed_build, e), failed_build or e != [])
        q("DELETE FROM public.%s WHERE %s_id=30" % (wh, wh[2:]))
        bc.build_db(dj, "DJVN1")

        # (s6) vong 2 — LUAT MOI ton gia cong: moi (month, material_code, supplier, production_supplier,
        # trim(lot_no), upper(trim(unit_id))) giu dong ghi SAU CUNG (i_dte_log_i, hoa -> id lon), sau loc
        # DELETED/moc, truoc GROUP BY.
        def g(sid, mc, t, **kw):
            s(sp, sid, supplier="P9", material_code=mc, i_dte_log_i=t, **kw)
        g(400, "S1", "2026-09-01 10:00:00", closing_qty=1)            # hoa thoi diem -> id lon (401) thang
        g(401, "S1", "2026-09-01 10:00:00", closing_qty=2)
        g(402, "S2", "2026-09-02 10:00:00", closing_qty=3)            # dong ghi sau la DELETED -> giu 402
        g(403, "S2", "2026-09-03 10:00:00", closing_qty=300, i_state="DELETED")
        g(404, "S3", "2026-09-10 10:00:00", month="2026-05", closing_qty=50)  # truoc moc, ghi sau hon
        g(405, "S3", "2026-07-01 10:00:00", month="2026-06", closing_qty=5)
        g(406, "S3", "2026-06-01 10:00:00", month="2026-06", closing_qty=6)   # cung thang 06, ghi truoc -> bo
        g(407, "S4", "2026-09-01 10:00:00", unit_id="Pcs", closing_qty=7)     # Pcs / 'PCS ' cung khoa
        g(408, "S4", "2026-09-02 10:00:00", unit_id="PCS ", closing_qty=8)
        g(409, "S5", "2026-09-01 10:00:00", lot_no="A", closing_qty=1)        # lo khac nhau -> giu ca hai
        g(410, "S5", "2026-09-01 10:00:00", lot_no="B", closing_qty=2)
        g(411, "S5", "2026-09-02 10:00:00", lot_no=" A ", closing_qty=4)      # trim -> cung lo A, ghi sau
        g(412, "S6", "2026-09-01 10:00:00", production_supplier="X", closing_qty=1)  # NCC san xuat khac
        g(413, "S6", "2026-09-01 10:00:00", production_supplier="Y", closing_qty=2)
        g(414, "S7", "2026-09-01 10:00:00", unit_id="EA", closing_qty=1)      # don vi khac -> hai nhom
        g(415, "S7", "2026-09-02 10:00:00", unit_id="KG", closing_qty=2)
        g(416, "S8", "2026-09-01 10:00:00", lot_no=None, closing_qty=1)       # lo NULL x2 -> coi nhu bang nhau
        g(417, "S8", "2026-09-02 10:00:00", lot_no=None, closing_qty=2)
        g(418, "S9", "2026-09-01 10:00:00", unit_id=None, closing_qty=1)      # don vi NULL vs '' (ca hai ra '')
        g(419, "S9", "2026-09-02 10:00:00", unit_id="", closing_qty=2)
        g(420, "SA", "2026-09-01 10:00:00", lot_no=None, closing_qty=1)       # lo NULL vs ''
        g(421, "SA", "2026-09-02 10:00:00", lot_no="", closing_qty=2)
        # NCC san xuat NULL vs '': chu san pham CHUA chot (raw 20/09: NULL 100%, '' 0 dong) -> chi ghi nhan
        g(422, "SB", "2026-09-01 10:00:00", production_supplier=None, closing_qty=1)
        g(423, "SB", "2026-09-02 10:00:00", production_supplier="", closing_qty=2)
        bc.build_db(dj, "DJVN1")
        st = {}
        e = stock_errs(dj, "DJVN1", st)
        check("(s6) --check khong loi ton sau khu gia cong %s" % e, e == [])
        got = rows(dj, "scope='supplier' AND location='P9' AND material_code IN ('S1','S2','S3','S4','S5','S6','S7','S8')")
        check("(s6) khu gia cong: S1 hoa->401, S2 DELETED khong gianh, S3 06 giu 405, S4 PCS 8, S5 lo A(4)+B(2), "
              "S6 hai NCC sx, S7 EA/KG tach, S8 lo NULL khu %s" % got,
              got == "supplier:2026-06:S3:P9:EA:false:5:1:false,"
                     "supplier:2026-08:S1:P9:EA:false:2:1:true,supplier:2026-08:S2:P9:EA:false:3:1:true,"
                     "supplier:2026-08:S4:P9:PCS:false:8:1:true,supplier:2026-08:S5:P9:EA:false:6:2:true,"
                     "supplier:2026-08:S6:P9:EA:false:3:2:true,supplier:2026-08:S7:P9:EA:false:1:1:true,"
                     "supplier:2026-08:S7:P9:KG:false:2:1:true,supplier:2026-08:S8:P9:EA:false:2:1:true")
        # B03z: khoa khu trung gom lo/don vi NULL va '' nhu cot unit cua core -> giu dong ghi sau (qty 2)
        for mc, what in (("S9", "don vi NULL vs ''"), ("SA", "lo NULL vs ''")):
            got = rows(dj, "scope='supplier' AND material_code='%s'" % mc)
            check("(s6) %s -> khu, giu dong ghi sau: %s" % (what, got),
                  got == "supplier:2026-08:%s:P9:%s:false:2:1:true" % (mc, "" if mc == "S9" else "EA"))
        check("(s6) stats gia cong: S1, S3 (06), S4, S5 lo A, S8, S9, SA = 7 nhom trung %s"
              % (st.get("stock_supplier_dup"),), (st.get("stock_supplier_dup") or (0,))[0] == 7)
        got = rows(dj, "scope='supplier' AND material_code='SB'")
        note("(s6) NCC san xuat NULL vs '' (chua chot) -> %s" % got)
        q("DELETE FROM public.%s WHERE %s_id BETWEEN 400 AND 423" % (sp, sp[2:]))
        bc.build_db(dj, "DJVN1")

        # (s7) B03y — don vi danh muc cho ton line rong (chu san pham 21/09): danh muc -> don vi duy nhat
        # tren line -> rong. Danh muc = master.i_main_unit -> t_md_uom (i_uom_id, i_factory_code). Dong
        # co don vi dat o L1, dong rong o L2 de moi dong mot nhom (thay ro dong nao duoc suy gi).
        def uom(uid, code, **kw):
            insert(dj, "t_md_uom", "DJVN1", i_uom_id=uid, i_code=code, i_name=code, i_state="RUNNING", **kw)

        def mm(mid, code, unit, **kw):
            kw.setdefault("i_state", "RUNNING")
            insert(dj, "t_md_material_master", "DJVN1", i_material_master_id=mid, i_code=code, i_name=code,
                   i_main_unit=unit, **kw)
        uom(11, "PCS")
        uom(12, "EA")
        uom(13, "SET", i_factory_code="FAC01")   # chi co o nha may khac
        uom(14, "ea ")                           # khac id, cung ten voi 12 sau upper/trim
        uom(15, "Kg")
        # (a) danh muc PCS thang line EA; dong da co don vi (EA) giu nguyen so MES
        mm(501, "C1", 11)
        s(ln, 501, line="L1", material_code="C1", unit_id="EA", closing_qty=1)
        s(ln, 502, line="L2", material_code="C1", unit_id="", closing_qty=2)
        # (b) mot ma hai dong danh muc hai don vi -> bo danh muc, roi ve luat line (KG); khong co line -> ''
        mm(503, "C2", 11)
        mm(504, "C2", 12)
        s(ln, 503, line="L1", material_code="C2", unit_id="KG", closing_qty=1)
        s(ln, 504, line="L2", material_code="C2", unit_id=None, closing_qty=2)
        mm(505, "C2b", 11)
        mm(506, "C2b", 12)
        s(ln, 505, line="L2", material_code="C2b", unit_id="", closing_qty=2)
        # (c) danh muc DELETED (PCS) bo, HIDDEN (EA) dung; line KG thua (DELETED lot vao -> hai don vi -> KG)
        mm(507, "C3", 11, i_state="DELETED")
        mm(508, "C3", 12, i_state="HIDDEN")
        s(ln, 507, line="L1", material_code="C3", unit_id="KG", closing_qty=1)
        s(ln, 508, line="L2", material_code="C3", unit_id="", closing_qty=2)
        # (d) uom 13 chi co o FAC01 trong khi master tro (13, DJVN1) -> khong noi -> luat line KG;
        #     uom thieu (99) / i_main_unit NULL, khong co line -> ''
        mm(509, "C4", 13)
        s(ln, 509, line="L1", material_code="C4", unit_id="KG", closing_qty=1)
        s(ln, 510, line="L2", material_code="C4", unit_id="", closing_qty=2)
        mm(511, "C5", 99)
        s(ln, 511, line="L2", material_code="C5", unit_id="", closing_qty=2)
        mm(512, "C5b", None)
        s(ln, 512, line="L2", material_code="C5b", unit_id="", closing_qty=2)
        # (e) ba dong danh muc cung mot don vi (12 'EA', 14 'ea ') -> EA, KHONG nhan dong ton
        mm(513, "C6", 12)
        mm(514, "C6", 12, i_state="HIDDEN")
        mm(515, "C6", 14)
        s(ln, 513, line="L2", material_code="C6", unit_id="", closing_qty=2)
        # (f) 'Kg' -> 'KG'
        mm(516, "C7", 15)
        s(ln, 516, line="L2", material_code="C7", unit_id=" ", closing_qty=2)
        # (g) danh muc co don vi nhung kho/NCC/bao tri rong -> khong suy (chi line)
        mm(517, "C8", 11)
        s(ln, 517, line="L2", material_code="C8", unit_id="", closing_qty=2)
        s(wh, 517, stock="WH1", material_code="C8", unit_id="", closing_qty=3)
        s(sp, 517, supplier="P1", material_code="C8", unit_id=None, closing_qty=4)
        s(mt, 517, stock="MT1", material_code="C8", unit_id="", closing_qty=5)
        bc.build_db(dj, "DJVN1")
        st = {}
        e = stock_errs(dj, "DJVN1", st)
        check("(s7) --check khong loi ton voi don vi danh muc %s" % e, e == [])
        got = rows(dj, "scope='line' AND material_code LIKE 'C%'")
        check("(s7) a/b/c/d/e/f don vi danh muc -> line -> rong %s" % got,
              got == "line:2026-08:C1:L1:EA:false:1:1:true,line:2026-08:C1:L2:PCS:true:2:1:true,"
                     "line:2026-08:C2:L1:KG:false:1:1:true,line:2026-08:C2:L2:KG:true:2:1:true,"
                     "line:2026-08:C2b:L2::false:2:1:true,"
                     "line:2026-08:C3:L1:KG:false:1:1:true,line:2026-08:C3:L2:EA:true:2:1:true,"
                     "line:2026-08:C4:L1:KG:false:1:1:true,line:2026-08:C4:L2:KG:true:2:1:true,"
                     "line:2026-08:C5:L2::false:2:1:true,line:2026-08:C5b:L2::false:2:1:true,"
                     "line:2026-08:C6:L2:EA:true:2:1:true,line:2026-08:C7:L2:KG:true:2:1:true,"
                     "line:2026-08:C8:L2:PCS:true:2:1:true")
        got = rows(dj, "scope <> 'line' AND material_code = 'C8'")
        check("(s7g) kho/NCC/bao tri khong lay don vi danh muc %s" % got,
              got == "maintenance:2026-08:C8:MT1::false:5:1:true,supplier:2026-08:C8:P1::false:4:1:true,"
                     "warehouse:2026-08:C8:WH1::false:3:1:false")
        # line cu (s3): M7, M10 suy tu line, M8, M9 rong. Moi: danh muc C1 C3 C6 C7 C8; line C2 C4;
        # rong C2b C5 C5b
        check("(s7) stats nguon suy line: danh muc 5, line 4, rong 5 %s" % {
                  k: st.get(k) for k in ("stock_unit_filled_catalog", "stock_unit_filled_line", "stock_unit_empty_rows")},
              (st.get("stock_unit_filled_catalog") or {}).get("line") == 5
              and (st.get("stock_unit_filled_line") or {}).get("line") == 4
              and (st.get("stock_unit_filled_rows") or {}).get("line") == 9
              and (st.get("stock_unit_empty_rows") or {}).get("line") == 5
              and (st.get("stock_unit_filled_catalog") or {}).get("warehouse") == 0)
        q("DELETE FROM public.%s WHERE %s_id BETWEEN 501 AND 517" % (ln, ln[2:]))
        for tb in (wh, sp, mt):
            q("DELETE FROM public.%s WHERE %s_id = 517" % (tb, tb[2:]))
        bc.build_db(dj, "DJVN1")

        # (s8) B03y — nguoi kiem thu doc lap: ten don vi chi toan khoang trang, co khoang trang cuoi/ky tu
        # Unicode, dong suy gop vao nhom da co cung don vi, moc go-live, ma lech khoang trang, uom DELETED.
        uom(21, "   ")                           # ten don vi chi toan khoang trang -> coi nhu khong co
        uom(22, "Vrms/rpm ")                     # co that trong raw 20/09 (TMS 43, DJVN 101)
        uom(23, "mΩ")                            # ky tu khong ASCII -> upper() on dinh
        insert(dj, "t_md_uom", "DJVN1", i_uom_id=24, i_code="BOX", i_name="BOX", i_state="DELETED")  # load_raw khong bo dong DELETED cua t_md_uom
        # (a) ten uom rong -> bo danh muc, roi ve luat line (KG)
        mm(601, "D1", 21)
        s(ln, 601, line="L1", material_code="D1", unit_id="KG", closing_qty=1)
        s(ln, 602, line="L2", material_code="D1", unit_id="", closing_qty=2)
        # (b) 'Vrms/rpm ' -> 'VRMS/RPM'; (c) 'mΩ' -> 'MΩ'
        mm(603, "D2", 22)
        s(ln, 603, line="L2", material_code="D2", unit_id="", closing_qty=2)
        mm(604, "D3", 23)
        s(ln, 604, line="L2", material_code="D3", unit_id=None, closing_qty=2)
        # (d) dong suy PCS gop vao nhom PCS da co cung line -> MOT nhom, src_rows 2, unit_filled true
        mm(605, "D4", 11)
        s(ln, 605, line="L1", material_code="D4", unit_id="Pcs", closing_qty=1)
        s(ln, 606, line="L1", material_code="D4", unit_id="", closing_qty=2)
        # (e) moc go-live: dong KG thang 2026-05 (bi loai) KHONG duoc dung lam don vi line; dong rong 2026-05
        #     co danh muc cung bi loai han (khong vao core)
        s(ln, 607, line="L1", material_code="D5", month="2026-05", unit_id="KG", closing_qty=1)
        s(ln, 608, line="L2", material_code="D5", unit_id="", closing_qty=2)
        mm(609, "D6", 11)
        s(ln, 609, line="L2", material_code="D6", month="2026-05", unit_id="", closing_qty=2)
        # (f) ma ton co khoang trang cuoi ('D7 ') khong khop i_code 'D7' -> khong lay danh muc (noi dung ma)
        mm(610, "D7", 11)
        s(ln, 610, line="L2", material_code="D7 ", unit_id="", closing_qty=2)
        # (g) uom DELETED: danh muc tro vao uom DELETED
        mm(611, "D8", 24)
        s(ln, 611, line="L2", material_code="D8", unit_id="", closing_qty=2)
        # (h) hai thang cung rong, cung danh muc EA -> ca hai suy EA, is_latest dung
        mm(612, "D9", 12)
        s(ln, 612, line="L2", material_code="D9", month="2026-07", unit_id="", closing_qty=1)
        s(ln, 613, line="L2", material_code="D9", unit_id="", closing_qty=2)
        # (j) B03z: i_state NULL o danh muc (raw 20/09: 0 dong ca hai nha may, fixture NOT NULL -> bo rang buoc
        #     trong container tam). `<>` nhu STATE_LIVE: NULL khong phai "song" -> khong dung, roi ve '' (khong co line)
        for tb in ("t_md_material_master", "t_md_uom"):
            q("ALTER TABLE public.%s ALTER COLUMN i_state DROP NOT NULL" % tb)
        mm(614, "DA", 11, i_state=None)
        s(ln, 614, line="L2", material_code="DA", unit_id="", closing_qty=2)
        insert(dj, "t_md_uom", "DJVN1", i_uom_id=25, i_code="BAG", i_name="BAG", i_state=None)
        mm(615, "DB", 25)
        s(ln, 615, line="L2", material_code="DB", unit_id="", closing_qty=2)
        bc.build_db(dj, "DJVN1")
        st = {}
        e = stock_errs(dj, "DJVN1", st)
        check("(s8) --check khong loi ton %s" % e, e == [])
        got = rows(dj, "scope='line' AND material_code LIKE 'D%' AND material_code NOT IN ('D8', 'DA', 'DB')")
        check("(s8) a..f,h don vi danh muc bien %s" % got,
              got == "line:2026-07:D9:L2:EA:true:1:1:false,"
                     "line:2026-08:D1:L1:KG:false:1:1:true,line:2026-08:D1:L2:KG:true:2:1:true,"
                     "line:2026-08:D2:L2:VRMS/RPM:true:2:1:true,line:2026-08:D3:L2:MΩ:true:2:1:true,"
                     "line:2026-08:D4:L1:PCS:true:3:2:true,line:2026-08:D5:L2::false:2:1:true,"
                     "line:2026-08:D7 :L2::false:2:1:true,line:2026-08:D9:L2:EA:true:2:1:true")
        got = rows(dj, "scope='line' AND material_code = 'D8'")
        # B03z: cu + --check bo uom DELETED (raw 20/09 uom 100% RUNNING -> khong doi so that)
        check("(s8g) danh muc tro vao t_md_uom DELETED -> khong dung, roi ve '' %s" % got,
              got == "line:2026-08:D8:L2::false:2:1:true")
        got = rows(dj, "scope='line' AND material_code IN ('DA', 'DB')")
        check("(s8j) danh muc / uom i_state NULL -> khong dung (nhu DELETED) %s" % got,
              got == "line:2026-08:DA:L2::false:2:1:true,line:2026-08:DB:L2::false:2:1:true")
        check("(s8) --check doc lap khop core 0/0 %s" % (st.get("stock_key_diff"),), st.get("stock_key_diff") == (0, 0))
        # (s8i) sua tay core ma TONG theo thang khong doi: chi phep tinh lai doc lap (EXCEPT hai chieu) bat duoc.
        # Truoc B03z ca ba deu --check DAT.
        indep = lambda e: [x for x in e if "lech phep tinh lai doc lap" in x]  # noqa: E731
        q("UPDATE mes_core.fact_stock_month SET unit = 'KG' WHERE scope = 'line' AND material_code = 'D2'")
        e = stock_errs(dj, "DJVN1")
        check("(s8i) doi don vi da suy (D2 VRMS/RPM -> KG) -> --check SAI, in ca hai chieu %s" % e,
              len(indep(e)) == 1 and "1 nhom chi co o core (line:2026-08:D2:L2:KG:1:2.000000:true)" in indep(e)[0]
              and "1 nhom chi co o raw (line:2026-08:D2:L2:VRMS/RPM:1:2.000000:true)" in indep(e)[0])
        bc.build_db(dj, "DJVN1")
        # doi src_rows giua hai nhom cung scope x thang: tong src_rows / closing_qty / so nhom deu khong doi
        q("UPDATE mes_core.fact_stock_month SET src_rows = CASE material_code WHEN 'D1' THEN 2 ELSE 1 END "
          "WHERE scope = 'line' AND location = 'L1' AND month = '2026-08' AND material_code IN ('D1', 'D4')")
        e = stock_errs(dj, "DJVN1")
        check("(s8i) doi src_rows giua hai nhom -> --check SAI (chi phep doc lap) %s" % e,
              len(e) == 1 and len(indep(e)) == 1 and "2 nhom chi co o core" in e[0])
        bc.build_db(dj, "DJVN1")
        # unit_filled sai chieu (nhom da suy ghi false): phep cu chi bat true o cho khong duoc suy
        q("UPDATE mes_core.fact_stock_month SET unit_filled = false WHERE scope = 'line' AND material_code = 'D1' "
          "AND location = 'L2'")
        e = stock_errs(dj, "DJVN1")
        check("(s8i) unit_filled true -> false -> --check SAI (chi phep doc lap) %s" % e,
              len(e) == 1 and "line:2026-08:D1:L2:KG:1:2.000000:false" in e[0])
        for i in range(601, 616):
            q("DELETE FROM public.%s WHERE %s_id = %d" % (ln, ln[2:], i))
        bc.build_db(dj, "DJVN1")

        # (s5) TMS khong moc: cung du lieu thang 2025-12/2026-05 van vao
        t = mk(tm, "FAC01")
        t(wh, 1, stock="WH1", month="2020-01", closing_qty=5)
        t(wh, 2, stock="WH1", month="2026-05", closing_qty=6)
        t(ln, 100, line="L1", material_code="M8", month="2026-05", unit_id="KG", closing_qty=1)
        t(ln, 103, line="L1", material_code="M8", month="2026-08", unit_id=None, closing_qty=3)
        bc.build_db(tm, "FAC01")
        st = {}
        e = stock_errs(tm, "FAC01", st)
        check("(s5) TMS --check khong loi ton %s" % e, e == [])
        got = rows(tm)
        check("(s5) TMS giu 2020-01, 2026-05; M8 suy KG tu thang 05 %s" % got,
              got == "line:2026-05:M8:L1:KG:false:1:1:false,line:2026-08:M8:L1:KG:true:3:1:true,"
                     "warehouse:2020-01:M1:WH1:EA:false:5:1:false,warehouse:2026-05:M1:WH1:EA:false:6:1:true")
        check("(s5) TMS khong dem dong truoc moc %s" % st.get("stock_before_go_live"), st.get("stock_before_go_live") == {})
        for tb, ids_ in ((wh, "1, 2"), (ln, "100, 103")):
            q("DELETE FROM public.%s WHERE %s_id IN (%s)" % (tb, tb[2:], ids_), tm)
        block_n(tm, t, tmp)
    finally:
        sh(["docker", "rm", "-f", "-v", cname])
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(tmp, ignore_errors=True)


main()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
