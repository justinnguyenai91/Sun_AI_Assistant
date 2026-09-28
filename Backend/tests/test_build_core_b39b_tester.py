# -*- coding: utf-8 -*-
"""B39b + B38d — sun-tester (doc lap): co tinh lam hong _KG_PO / KG_REL_N_ROWS / CATALOG_UNIQUE / _check_catalog_unique.

Tinh (khong docker):
  S1 WHERE cua 8 rel KG_EDGE_SUM (thay {a}/{s}) == WHERE cua INSERT tuong ung trong core_98_kg_n1/n2/n3.sql
  S2 moi JOIN public.t_md_* cua core_*.sql + nguon nut KG_NODE_SOURCE phai nam trong CATALOG_UNIQUE; bang khac JOIN
     theo khoa chinh (t_label, ...) chi ghi chu (D6-D9 kiem --check van bat)
  S3 KG_REL_N_ROWS dung bang tap KG_REL_DAILY (khong thua, khong thieu); docs nhac du bon rel dung
  S4 (B38e) moi cho doc public.<bang> cua CATALOG_ROW_FILTER (JOIN / FROM / dau phay) trong core_*.sql va build_core.py
     phai loc dong chet cua chinh bang do — neu khong, bo loc o phep kiem khoa se giau lap ma JOIN van nhan dong

Docker (container tam sun_test_<ngau nhien>; moi ca mot DB tao tu DB mau bang CREATE DATABASE ... TEMPLATE):
  D1 id NULL lap / nha may NULL lap (bo NOT NULL trong DB tam)       -> khong SAI danh muc (JOIN = khong khop NULL)
  D2 lap chi khac hoa thuong nha may ('fac01')                       -> khong SAI danh muc (JOIN = phan biet hoa thuong)
  D3 ban DELETED trung (id, nha may) voi dong RUNNING (t_md_process 12) -> SAI; va JOIN core that su nhan dong
  D4 hai bang lap cung luc, 6 khoa lap o mot bang                    -> 2 dong SAI, stats dung, vi du toi da STOCK_KEY_SHOW
  D5 bang danh muc thieu (doi ten t_md_shipping_gi_plan)             -> khong nem, khong dong SAI danh muc
  D6 t_label 9001 lap (id, nha may)       -> --check phai SAI (ton kho theo nhan nhan dong)
  D7 t_maintenance_equipment 30 lap       -> --check phai SAI (phieu bao tri nhan dong)
  D8 t_label_detail 9101 lap              -> --check phai SAI
  D9 t_pm_schedule 50 lap                 -> --check phai SAI
  D10 (B38e) ban chep t_md_uom DELETED trung (id, nha may) dong RUNNING -> khong SAI; fact_stock_move/onhand khong doi
  D11 (B38e) ban chep t_md_uom i_state NULL (bo NOT NULL trong DB tam)  -> khong SAI (JOIN `<>` cung loai NULL)

Chay: python tests/test_build_core_b39b_tester.py (tu Backend). Container tam xoa dung ten.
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
DOCS = os.path.join(BACKEND, "..", "docs", "kho-du-lieu-MES.md")


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    print(("DAT  " if cond else "SAI  ") + name)
    if not cond:
        fails += 1


def _sql(names):
    out = ""
    for n in names:
        with open(os.path.join(SQL_DIR, n), encoding="utf-8") as f:
            out += f.read() + "\n"
    return re.sub(r"--[^\n]*", "", out)


def static():
    # S1
    sql = _sql("core_98_kg_n%d.sql" % i for i in (1, 2, 3))
    found = {}
    for b in sql.split("INSERT INTO"):
        if "kg_edge" not in b:
            continue
        rels = [r for r, _f, _p, _w in bc.KG_EDGE_SUM if "'%s'::text" % r in b]
        m = re.search(r"FROM mes_core_new\.(\w+) (\w)\s+WHERE (.*?)\s+GROUP BY", b, re.S)
        if len(rels) == 1 and m:
            found[rels[0]] = (m.group(1), m.group(2), " ".join(m.group(3).split()))
    for rel, fact, _p, w in bc.KG_EDGE_SUM:
        tbl, a, ws = found.get(rel, (None, "x", None))
        exp = " ".join(w.replace("{a}", a).replace("{s}", "mes_core_new").split())
        check("S1 %s: WHERE sinh tu KG_EDGE_SUM == core_98_kg_n*.sql (bang %s)" % (rel, tbl),
              tbl == fact and exp == ws)
    check("S1 moi rel KG_EDGE_SUM co INSERT trong n1/n2/n3 %s" % sorted(set(r[0] for r in bc.KG_EDGE_SUM) - set(found)),
          set(r[0] for r in bc.KG_EDGE_SUM) <= set(found))

    # S2
    cat = {t for t, _i, _f in bc.CATALOG_UNIQUE}
    core = _sql(sorted(n for n in os.listdir(SQL_DIR) if n.startswith("core_") and n.endswith(".sql")))
    need = set()
    for t, a, col in re.findall(r"JOIN\s+public\.(\w+)\s+(\w+)\s+ON\s+(\w+\.\w+)\s*=", core, re.I):
        al, c = col.split(".")
        # JOIN theo khoa chinh cua chinh bang (t_md_* dat ten khong deu -> moi JOIN t_md_* deu tinh)
        if al == a and (t.startswith("t_md_") or c == t[2:] + "_id"):
            need.add(t)
    need |= {s[1].split(".", 1)[1] for s in bc.KG_NODE_SOURCE if s[1].startswith("public.")}
    md = {t for t in need if t.startswith("t_md_")} | {s[1].split(".", 1)[1] for s in bc.KG_NODE_SOURCE
                                                         if s[1].startswith("public.")}
    check("S2 CATALOG_UNIQUE phu moi JOIN public.t_md_* + nguon nut graph (thieu %s)" % sorted(md - cat), md <= cat)
    # Bang khong phai t_md_* ma van JOIN theo khoa chinh: ngoai hop dong B38d; D6-D9 chung minh --check van SAI qua
    # phep dem fact (khong phai qua phep kiem danh muc) -> chi ghi chu, khong do
    print("GHI CHU S2: JOIN theo khoa chinh ngoai CATALOG_UNIQUE (bat qua dem fact, D6-D9): %s" % sorted(need - cat))

    # S3
    check("S3 KG_REL_N_ROWS == tap KG_REL_DAILY (thua %s, thieu %s)"
          % (sorted(set(bc.KG_REL_N_ROWS) - set(bc.KG_REL_DAILY)), sorted(set(bc.KG_REL_DAILY) - set(bc.KG_REL_N_ROWS))),
          set(bc.KG_REL_N_ROWS) == set(bc.KG_REL_DAILY))
    with open(DOCS, encoding="utf-8") as f:
        doc = f.read()
    check("S3 docs: B39b nhac KG_REL_N_ROWS + bon rel dung + sum(minutes) FILTER (WHERE is_valid)",
          "KG_REL_N_ROWS" in doc and all("`%s`" % r in doc for r in bc.KG_REL_LOSS)
          and "sum(minutes) FILTER (WHERE is_valid)" in doc)

    # S4 — cua so = tu cho doc bang toi JOIN ke tiep (dieu kien nam o ON hoac WHERE ngay sau); ma Python giu nguyen
    # dau nhay / xuong dong giua cac chuoi noi nhau, regex van khop qua do
    # build_core.py bo chu thich `#` (giu so dong) de chu thich nhac ten bang khong bi tinh la cho doc
    with open(os.path.join(BACKEND, "app", "dw", "build_core.py"), encoding="utf-8") as f:
        srcs = {"build_core.py": "\n".join("" if ln.lstrip().startswith("#") else re.sub(r"#[^\n]*$", "", ln)
                                           for ln in f.read().split("\n"))}
    # tung file rieng de bao dung so dong (bo chu thich `--` khong doi so dong)
    srcs.update((n, _sql([n])) for n in sorted(os.listdir(SQL_DIR)) if n.startswith("core_") and n.endswith(".sql"))
    kw = {"ON", "WHERE", "GROUP", "ORDER", "LEFT", "RIGHT", "INNER", "FULL", "CROSS", "NATURAL", "JOIN", "USING",
          "AS", "LIMIT", "HAVING", "UNION"}
    # doc bang sau JOIN / FROM / dau phay / `(`: co ONLY, co hoac khong schema, ten co ngoac kep; hang Python
    # "t_md_uom" dung mot minh (khong kem alias) khong phai cho doc. `AS u` -> alias u; `(public.t) u` -> alias u
    rx_read = r"(?:\bJOIN\b|\bFROM\b|,|\()\s*(?:ONLY\s+)?(?:\"?public\"?\s*\.\s*\"?%s\b\"?|%s\b|\"%s\"(?=\s*\w))[\s\"]*\)?\s*(?:AS\s+)?(\w+)?"
    # ten cot / NOT IN khong phan biet hoa thuong, gia tri trang thai PHAN BIET ('deleted' khong loc gi o JOIN `<>`)
    rx_ok = r"(?i:%s%s)\s*(?:<>\s*'%s'|(?i:NOT\s+IN)\s*\(\s*'%s'\s*\))"
    for t, filt in bc.CATALOG_ROW_FILTER.items():
        fm = re.match(r"(\w+) <> '(\w+)'$", filt)
        check("S4 %s: dieu kien CATALOG_ROW_FILTER dang `cot <> 'GIA_TRI'` (%r)" % (t, filt), fm is not None)
        if not fm:
            continue
        col, val = fm.groups()
        seen, bad, lech = 0, [], []
        for src, txt in srcs.items():
            n_src = 0
            for m in re.finditer(rx_read % (t, t, t), txt, re.I):
                al = m.group(1) if m.group(1) and m.group(1).upper() not in kw else None
                rest = txt[m.end():m.end() + 600]
                nj = re.search(r"\bJOIN\b", rest, re.I)
                win = txt[m.start():m.end() + (nj.start() if nj else len(rest))]
                pre = re.escape(al) + r"\." if al else r"(?<![\w.])"
                ok = re.search(rx_ok % (pre, col, val, val), win)
                n_src += 1
                if not ok:
                    bad.append("%s:%d" % (src, txt.count("\n", 0, m.start()) + 1))
            seen += n_src
            # chot: moi lan nhac ten bang trong ma (tru hang Python dung mot minh) phai la cho doc regex tren thay —
            # cach viet regex chua biet thi so lan nhac > so cho doc
            mention = (len(re.findall(r"\b%s\b" % t, txt, re.I))
                       - len(re.findall(r"(?<![.\w])[\"']%s[\"'](?!\s*\w)" % t, txt, re.I)))
            if mention != n_src:
                lech.append("%s: nhac %d, doc %d" % (src, mention, n_src))
        check("S4 %s: moi cho doc (%d) loc %s (thieu o %s)" % (t, seen, filt, bad), seen >= 5 and not bad)
        check("S4 %s: moi lan nhac ten bang trong ma deu la cho doc S4 nhan ra (lech %s)" % (t, lech), not lech)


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

        # D0 DB sach (dung de so dong sau)
        db0 = fresh()
        bc.build_db(db0, FAC)
        st = {}
        e0 = bc.check_db(db0, FAC, st)
        check("D0 DB sach -> --check DAT, catalog_dup rong %s" % e0, e0 == [] and st.get("catalog_dup") == {})
        cnt = lambda db, t: int(q("SELECT count(*) FROM mes_core.%s" % t, db)[0])  # noqa: E731
        base_n = {t: cnt(db0, t) for t in ("fact_stock_onhand", "fact_maintenance", "dim_org", "fact_defect",
                                           "fact_stock_move")}

        # D1 NULL
        db = fresh()
        q("ALTER TABLE public.t_md_line ALTER COLUMN i_factory_code DROP NOT NULL, ALTER COLUMN line_id DROP NOT NULL", db)
        q("INSERT INTO public.t_md_line SELECT * FROM public.t_md_line WHERE line_id = 1", db)
        q("UPDATE public.t_md_line SET i_factory_code = NULL WHERE ctid = (SELECT max(ctid) FROM public.t_md_line "
          "WHERE line_id = 1)", db)
        q("INSERT INTO public.t_md_line SELECT * FROM public.t_md_line WHERE line_id = 2", db)
        q("INSERT INTO public.t_md_line SELECT * FROM public.t_md_line WHERE line_id = 2", db)
        q("UPDATE public.t_md_line SET line_id = NULL WHERE line_id = 2 AND ctid <> (SELECT min(ctid) FROM "
          "public.t_md_line WHERE line_id = 2)", db)
        st = {}
        e = bc._check_catalog_unique(db, FAC, st)
        check("D1 id NULL lap 2 dong + nha may NULL -> khong SAI danh muc %s %s" % (e, st), e == []
              and st.get("catalog_dup") == {})

        # D2 hoa thuong
        db = fresh()
        q("INSERT INTO public.t_md_process SELECT * FROM public.t_md_process WHERE process_id = 12", db)
        q("UPDATE public.t_md_process SET i_factory_code = 'fac01' WHERE ctid = (SELECT max(ctid) FROM "
          "public.t_md_process WHERE process_id = 12)", db)
        e = bc._check_catalog_unique(db, FAC, {})
        check("D2 (12, 'fac01') canh (12, 'FAC01') -> khong SAI danh muc %s" % e, e == [])

        # D3 DELETED trung RUNNING
        db = fresh()
        q("INSERT INTO public.t_md_process SELECT * FROM public.t_md_process WHERE process_id = 12", db)
        q("UPDATE public.t_md_process SET i_state = 'DELETED' WHERE ctid = (SELECT max(ctid) FROM "
          "public.t_md_process WHERE process_id = 12)", db)
        try:
            bc.build_db(db, FAC)
        except bc.CoreError:
            pass
        st = {}
        e = bc.check_db(db, FAC, st)
        check("D3 t_md_process 12 DELETED trung RUNNING -> SAI danh muc 1 khoa %s" % cat_errs(e),
              len(cat_errs(e)) == 1 and "t_md_process: 1 khoa" in cat_errs(e)[0] and "12/FAC01" in cat_errs(e)[0])
        n_org = cnt(db, "dim_org")
        check("D3 va JOIN core that su nhan dong (dim_org %d -> %d) — SAI hop ly" % (base_n["dim_org"], n_org),
              n_org > base_n["dim_org"])

        # D4 nhieu khoa + hai bang
        db = fresh()
        q("INSERT INTO public.t_md_work_station SELECT * FROM public.t_md_work_station", db)
        # nhan doi lan nua roi doi id nua moi (ban chep cua 3 khoa x 2) -> 6 khoa lap, 6 dong thua (> STOCK_KEY_SHOW)
        q("INSERT INTO public.t_md_work_station SELECT * FROM public.t_md_work_station", db)
        q("UPDATE public.t_md_work_station SET workstation_id = workstation_id + 1000 WHERE ctid IN (SELECT ctid FROM "
          "public.t_md_work_station ORDER BY ctid DESC LIMIT (SELECT count(*) / 2 FROM public.t_md_work_station))", db)
        q("INSERT INTO public.t_md_uom SELECT * FROM public.t_md_uom", db)
        n_ws = int(q("SELECT count(DISTINCT workstation_id) FROM public.t_md_work_station", db)[0])
        st = {}
        e = bc._check_catalog_unique(db, FAC, st)
        ce = cat_errs(e)
        ws = [x for x in ce if x.startswith("danh muc raw t_md_work_station: %d khoa" % n_ws)]
        ex = re.search(r"\(vd (.*)\)$", ws[0]).group(1).split(",") if ws else []
        check("D4 hai bang lap -> 2 dong SAI, stats {ws: (%d,%d), uom: (1,1)} %s %s" % (n_ws, n_ws, ce, st),
              len(ce) == 2 and st.get("catalog_dup") == {"t_md_work_station": (n_ws, n_ws), "t_md_uom": (1, 1)})
        check("D4 vi du khoa <= STOCK_KEY_SHOW (%d) va co nha may %s" % (bc.STOCK_KEY_SHOW, ex),
              n_ws > bc.STOCK_KEY_SHOW and len(ex) == bc.STOCK_KEY_SHOW and all(k.endswith("/FAC01") for k in ex))

        # D5 thieu bang
        db = fresh()
        q("ALTER TABLE public.t_md_shipping_gi_plan RENAME TO zz_shipping_gi_plan_doi_ten", db)
        try:
            e = bc._check_catalog_unique(db, FAC, {})
            ok = e == []
        except Exception as x:  # noqa: BLE001
            e, ok = repr(x), False
        check("D5 thieu t_md_shipping_gi_plan -> khong nem, khong SAI danh muc %s" % e, ok)

        # D6 / D7 bang JOIN theo khoa chinh ngoai CATALOG_UNIQUE
        for tag, tbl, where, fact in (("D6", "t_label", "label_id = 9001", "fact_stock_onhand"),
                                      ("D7", "t_maintenance_equipment", "maintenance_equipment_id = 30",
                                       "fact_maintenance"),
                                      ("D8", "t_label_detail", "label_detail_id = 9101", "fact_stock_onhand"),
                                      ("D9", "t_pm_schedule", "pm_schedule_id = 50", "fact_maintenance")):
            db = fresh()
            q("INSERT INTO public.%s SELECT * FROM public.%s WHERE %s" % (tbl, tbl, where), db)
            try:
                bc.build_db(db, FAC)
            except bc.CoreError:
                pass
            e = bc.check_db(db, FAC, {})
            nf = cnt(db, fact)
            check("%s %s lap (%s): %s %d -> %d dong; --check phai SAI: %s"
                  % (tag, tbl, where, fact, base_n[fact], nf, e), e != [])

        # D10 / D11 (B38e) dong uom chet trung khoa dong song: JOIN core bo dong chet -> khong nhan dong, khong SAI
        n_uom = int(q("SELECT count(*) FROM public.t_md_uom WHERE i_state <> 'DELETED'", db0)[0])
        check("D10/D11 fixture co dong t_md_uom song (%d)" % n_uom, n_uom > 0)
        for tag, st_sql, pre in (("D10", "'DELETED'", None),
                                 ("D11", "NULL", "ALTER TABLE public.t_md_uom ALTER COLUMN i_state DROP NOT NULL")):
            db = fresh()
            if pre:
                q(pre, db)
            q("INSERT INTO public.t_md_uom SELECT * FROM public.t_md_uom WHERE i_state <> 'DELETED'", db)
            q("UPDATE public.t_md_uom SET i_state = %s WHERE ctid IN (SELECT ctid FROM public.t_md_uom "
              "ORDER BY ctid DESC LIMIT %d)" % (st_sql, n_uom), db)
            try:
                bc.build_db(db, FAC)
            except bc.CoreError:
                pass
            st = {}
            e = bc.check_db(db, FAC, st)
            got = {t: cnt(db, t) for t in ("fact_stock_move", "fact_stock_onhand")}
            exp = {t: base_n[t] for t in got}
            check("%s t_md_uom ban chep i_state=%s -> --check khong SAI danh muc, catalog_dup rong %s %s"
                  % (tag, st_sql, cat_errs(e), st.get("catalog_dup")),
                  cat_errs(e) == [] and st.get("catalog_dup") == {})
            check("%s --check DAT toan bo %s" % (tag, e), e == [])
            check("%s fact_stock_move / onhand khong doi %s == %s" % (tag, got, exp), got == exp)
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
