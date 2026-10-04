# -*- coding: utf-8 -*-
"""B42b — kiem thu doc lap (tester), ca co tinh lam hong.

  T1 job_dem: dong KG_QUALITY la JSON dict hop le nhung SAI DANG (so thay dict, mang thieu phan tu, chuoi thay so,
     nha may null) -> kg_quality_warn / _kg_quality_lines khong duoc nem; job.run that van ghi ban ghi tong + bao cao,
     va dem SAU (so voi dem sai dang) van chay.
  T2 job_dem: nguong ty le dung 2 diem (vd 300 nut, mo coi 8 -> 14 = 2,667% -> 4,667%) khong canh bao (> 2, khong >=);
     sai so float khong duoc day dung-nguong thanh canh bao.
  T3 job_dem: dong KG_QUALITY in o buoc KHAC (build_core) khong duoc lay; nha may moi xuat hien dem nay khong canh bao.
  T4 build_sun_core.kg_quality tren DB tam (container sun_test_*): so tinh tay (nut theo loai, canh co ngay voi
     first NULL / last co, mo coi ghep theo (nha may, loai, id) — canh nha may kia trung id khong cuu nut mo coi,
     trung tam thu tu bac/ma '|'/ma rong cho nut treo, bom bo dich treo); > 15 nut -> dung 15 dong.
  T5 B40h(1): bad_type theo bang khong doi; cot lech kieu o bang PHU (fact_production_order.po_id) chan rel dung _KG_PO.
Thu muc tam bang tempfile.mkdtemp, xoa qua chinh bien do; container tu `docker rm -f -v`.
Chay: python tests/test_b42b_tester.py (tu Backend).
"""
import io
import json
import logging
import os
import secrets
import shutil
import sys
import tempfile
from datetime import datetime

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import build_sun_core as bsc  # noqa: E402
from app.dw import job_dem as jd  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
import _fact_base as fb  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    print(("  DAT  " if cond else "  HONG ") + name)
    if not cond:
        fails += 1


def safe(fn):
    try:
        fn()
        return "ok"
    except Exception as e:  # noqa: BLE001 — ca nay do chinh viec nem
        return "%s: %s" % (type(e).__name__, e)


BASE = {"nut": {"FAC01": {"material": 1000}}, "canh": {"FAC01": {"chua": [2000, 100]}},
        "mo_coi": {"FAC01": {"material": [1000, 300]}}, "bom": {"FAC01": [1000, 70]}, "trung_tam": []}
BAD = {
    "nut la so": {"nut": {"FAC01": 5}},
    "canh mang 1 phan tu": {"nut": {"FAC01": {"m": 1}}, "canh": {"FAC01": {"x": [3]}}},
    "bom mang 1 phan tu": {"nut": {"FAC01": {"m": 1}}, "bom": {"FAC01": [5]}},
    "nut la list": {"nut": [1, 2]},
    "so la chuoi": {"nut": {"FAC01": {"m": "5"}}},
    "nha may null": {"nut": {"FAC01": None}},
    "trung_tam la so": {"nut": {"FAC01": {"m": 1}}, "trung_tam": 5},
}
# --------------------------------------------------------------------------- T1
for k, q in BAD.items():
    r = [safe(lambda: jd.kg_quality_warn(q, BASE)), safe(lambda: jd.kg_quality_warn(BASE, q)),
         safe(lambda: jd._kg_quality_lines(q, BASE)), safe(lambda: jd._kg_quality_lines(BASE, q))]
    check("T1 KG_QUALITY sai dang '%s' -> warn/lines (dem nay, dem truoc) khong nem %s" % (k, r),
          r == ["ok"] * 4)

FAKE = r'''import json, os, sys
cfg = json.loads(os.environ["B42B_T_GIA"])
mod = sys.argv[2].rsplit(".", 1)[-1]
if mod == "build_sun_core" and "--check" in sys.argv:
    if cfg.get("raw") is not None:
        print("2026-10-04 INFO KG_QUALITY: " + cfg["raw"])
    print("2026-10-04 INFO KIEM: DAT")
else:
    if cfg.get("core_line"):
        print("2026-10-04 INFO KG_QUALITY: " + json.dumps(cfg["core_line"]))
    print("2026-10-04 INFO KET QUA: gia")
'''
root = tempfile.mkdtemp(prefix="sun_test_b42b_tester_")
saved = os.environ.get("B42B_T_GIA")
try:
    dest = os.path.join(root, "backups")
    logs_dir = os.path.join(root, "job_dem")
    os.makedirs(dest)
    fake = os.path.join(root, "gia.py")
    with open(fake, "w", encoding="utf-8") as f:
        f.write(FAKE)
    py = os.path.join(root, "python_gia")
    with open(py, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\nexec %s %s \"$@\"\n" % (sys.executable, fake))
    os.chmod(py, 0o755)
    steps = (jd.Buoc("build_core", "build_core", ()), jd.Buoc("build_sun_core --check", "build_sun_core", ("--check",)))

    def job(day, raw=None, core_line=None):
        os.environ["B42B_T_GIA"] = json.dumps({"raw": raw, "core_line": core_line})
        out = []
        try:
            rc = jd.run(logs_dir, dest, False, os.path.join(root, "khong_co_reader"), python=py, steps=steps,
                        out=out.append, now=datetime(2026, 10, day, 1, 30, tzinfo=jd.VN))
        except Exception as e:  # noqa: BLE001
            return "NEM %s: %s" % (type(e).__name__, e), out
        return rc, out

    def recs(day):
        p = os.path.join(logs_dir, "2026-10-%02d.jsonl" % day)
        if not os.path.exists(p):
            return []
        with open(p, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]

    rc, _o = job(5, raw=json.dumps(BASE))
    check("T1 dem 05 dung dang -> rc 0 %s" % (rc,), rc == 0)
    rc, _o = job(6, raw=json.dumps({"nut": {"FAC01": 5}}))
    tot = [r for r in recs(6) if r.get("buoc") == "(tong)"]
    check("T1 dem 06 KG_QUALITY sai dang (nut la so) -> job khong nem, co ban ghi tong %s" % (rc,),
          not str(rc).startswith("NEM") and len(tot) == 1)
    rc, _o = job(7, raw=json.dumps(BASE))
    tot = [r for r in recs(7) if r.get("buoc") == "(tong)"]
    check("T1 dem 07 dung dang SAU dem sai dang -> job khong nem (dem truoc sai dang khong lam hong mai) %s" % (rc,),
          not str(rc).startswith("NEM") and len(tot) == 1)
    rep = os.path.join(logs_dir, jd.REPORT_NAME)
    check("T1 bao-cao.md van viet duoc sau dem sai dang %s" % safe(lambda: jd.write_report(logs_dir)),
          safe(lambda: jd.write_report(logs_dir)) == "ok" and os.path.exists(rep))
    # T3: dong KG_QUALITY o buoc khac khong duoc lay; buoc --check khong in -> khong co so do
    rc, _o = job(8, raw=None, core_line={"nut": {"FAC01": {"m": 1}}})
    st = [r for r in recs(8) if r.get("buoc") == "build_sun_core --check"]
    check("T3 KG_QUALITY in o buoc build_core -> buoc --check khong co kg_quality %s" % (st[:1],),
          rc == 0 and len(st) == 1 and "kg_quality" not in st[0])
    rc, _o = job(9, raw="{\"nut\": {\"FAC01\": {\"m\": 1}}")
    st = [r for r in recs(9) if r.get("buoc") == "build_sun_core --check"]
    check("T3 KG_QUALITY JSON cat cut -> khong co kg_quality, rc 0 %s" % (rc,),
          rc == 0 and len(st) == 1 and "kg_quality" not in st[0])
    # Dang lot qua kg_quality_warn nhung hong _kg_quality_lines -> ban ghi luu vao jsonl, bao cao cac dem sau
    tq = dict(BASE, trung_tam=5)
    rc, _o = job(10, raw=json.dumps(tq))
    check("T1 dem 10 trung_tam la so -> job khong nem %s" % (rc,), not str(rc).startswith("NEM"))
    rc, _o = job(11, raw=json.dumps(BASE))
    check("T1 dem 11 dung dang sau dem 10 -> job khong nem, bao cao viet duoc %s / %s"
          % (rc, safe(lambda: jd.write_report(logs_dir))),
          not str(rc).startswith("NEM") and safe(lambda: jd.write_report(logs_dir)) == "ok")
finally:
    if saved is None:
        os.environ.pop("B42B_T_GIA", None)
    else:
        os.environ["B42B_T_GIA"] = saved
    shutil.rmtree(root, ignore_errors=True)

# --------------------------------------------------------------------------- T2
def mk(orph, nodes=300, fac="FAC01"):
    return {"nut": {fac: {"m": nodes}}, "mo_coi": {fac: {"m": [nodes, orph]}}}


exact = [(nn, o) for nn in (300, 700, 900, 1100, 3000) for o in range(0, nn // 2)
         if jd.kg_quality_warn(mk(o + nn * 2 // 100, nn), mk(o, nn))]
check("T2 mo coi tang DUNG 2 diem khong canh bao (nguong > 2) — so ca float day thanh canh bao: %d, vd %s"
      % (len(exact), exact[:4]), exact == [])
check("T2 2,01 diem -> canh bao", bool(jd.kg_quality_warn(mk(30 + 201, 10000), mk(30, 10000))))
check("T2 nha may moi chi co o dem nay -> khong canh bao",
      jd.kg_quality_warn({"nut": {"FAC01": {"m": 1}, "DJVN1": {"m": 1}}}, {"nut": {"FAC01": {"m": 1}}}) == [])
check("T2 dem truoc nut 0 -> khong chia 0, khong canh bao %s" % safe(lambda: jd.kg_quality_warn(mk(0, 10), mk(0, 0))),
      safe(lambda: jd.kg_quality_warn(mk(0, 10), mk(0, 0))) == "ok" and jd.kg_quality_warn(mk(0, 10), mk(0, 0)) == [])

# --------------------------------------------------------------------------- T5 (khong DB)
_po = [r for r in bc.KG_EDGE_SUM if r[0] == "po_quet_tram"][0]
cols = bc._kg_rel_cols(_po[1], _po[2], _po[3])
check("T5 po_quet_tram doc fact_production_order.po_id (bang phu) va fact_production_scan.date %s" % sorted(cols),
      "fact_production_order.po_id" in cols and "fact_production_scan.date" in cols)
_lt = [r for r in bc.KG_EDGE_SUM if r[0] == "line_nhan_vat_tu"][0]
check("T5 line_nhan_vat_tu KHONG doc qty (qty text khong chan cong nguoc rel nay) %s"
      % sorted(bc._kg_rel_cols(*_lt[1:])), "fact_stock_move.qty" not in bc._kg_rel_cols(*_lt[1:]))
for rel, fact, pairs, where in bc.KG_EDGE_SUM:
    c = bc._kg_rel_cols(fact, pairs, where)
    # moi {a}.x trong khoa / dieu kien phai co trong tap (khong bo sot cot -> khong lot EXCEPT vang loi)
    import re
    want = {"%s.%s" % (fact, x) for s in [where] + [f for _e, f in pairs] for x in re.findall(r"\{a\}\.(\w+)", s)}
    want |= {"%s.%s" % (fact, f) for _e, f in pairs if "{a}" not in f}
    if not want <= c:
        check("T5 %s bo sot cot %s" % (rel, sorted(want - c)), False)
check("T5 moi rel: tap cot chua moi {a}.cot + cot tran cua khoa", True)


# --------------------------------------------------------------------------- T4 DB
def db_part():
    if not fb.docker_ok():
        print("  BO QUA phan DB: khong co docker / image")
        return
    cname = "sun_test_" + secrets.token_hex(5)
    saved_env = {k: os.environ.get(k) for k in fb.ENV_KEYS}
    try:
        if not fb.start_db(cname, check):
            return
        lr.psql("CREATE DATABASE %s" % bsc.CORE_DB)

        def q(sql):
            return lr.psql(sql, bsc.CORE_DB)
        v = bsc.VIEW
        q("CREATE SCHEMA %s" % v)
        q("CREATE TABLE %s.kg_node (factory text, node_type text, node_id bigint, code text)" % v)
        q("CREATE TABLE %s.kg_edge (factory text, src_type text, src_id bigint, rel text, dst_type text, "
          "dst_id bigint, first_date date, last_date date)" % v)
        nodes = [("FAC01", "material", 1, "M1"), ("FAC01", "material", 2, "M|2"), ("FAC01", "material", 3, "M3"),
                 ("FAC01", "material", 4, "M4"), ("FAC01", "po", 1, "P1"), ("FAC01", "work_station", 1, "WS1"),
                 ("FAC01", "equipment", 9, "EQ9"),
                 ("DJVN1", "material", 1, "D1"), ("DJVN1", "material", 2, "D2"), ("DJVN1", "po", 1, "DP1"),
                 ("DJVN1", "line", 5, "L5")]
        q("INSERT INTO %s.kg_node VALUES %s" % (v, ", ".join("('%s', '%s', %d, '%s')" % x for x in nodes)))
        E = "INSERT INTO %s.kg_edge VALUES ('%s', '%s', %d, '%s', '%s', %d, %s, %s)"
        for x in [("FAC01", "material", 1, "bom_con", "material", 2, "NULL", "NULL"),
                  ("FAC01", "po", 1, "po_quet_tram", "work_station", 1, "'2026-12-31'", "'2026-12-31'"),
                  ("FAC01", "po", 1, "po_quet_tram", "work_station", 1, "'2027-01-01'", "'2027-01-01'"),
                  ("FAC01", "po", 1, "po_nhan_vat_tu", "material", 3, "NULL", "'2027-01-01'"),
                  ("DJVN1", "material", 1, "bom_con", "material", 2, "NULL", "NULL"),
                  ("DJVN1", "material", 2, "bom_con", "material", 3, "NULL", "NULL"),
                  ("DJVN1", "material", 1, "x_rel", "equipment", 9, "NULL", "NULL")]:
            q(E % ((v,) + x))
        got = bsc.kg_quality()
        want = {
            "nut": {"FAC01": {"material": 4, "po": 1, "work_station": 1, "equipment": 1},
                    "DJVN1": {"material": 2, "po": 1, "line": 1}},
            "canh": {"FAC01": {"bom_con": [1, 0], "po_quet_tram": [2, 2], "po_nhan_vat_tu": [1, 1]},
                     "DJVN1": {"bom_con": [2, 0], "x_rel": [1, 0]}},
            "mo_coi": {"FAC01": {"material": [4, 1], "po": [1, 0], "work_station": [1, 0], "equipment": [1, 1]},
                       "DJVN1": {"material": [2, 0], "po": [1, 1], "line": [1, 1]}},
            "trung_tam": [["FAC01", "po", 1, 3, "P1"], ["DJVN1", "material", 1, 2, "D1"],
                          ["DJVN1", "material", 2, 2, "D2"], ["FAC01", "work_station", 1, 2, "WS1"],
                          ["DJVN1", "equipment", 9, 1, ""], ["DJVN1", "material", 3, 1, ""],
                          ["FAC01", "material", 1, 1, "M1"], ["FAC01", "material", 2, 1, "M|2"],
                          ["FAC01", "material", 3, 1, "M3"]],
            "bom": {"FAC01": [4, 2], "DJVN1": [2, 2]}}
        for k in want:
            check("T4 kg_quality %s tinh tay %s" % (k, (got or {}).get(k)), (got or {}).get(k) == want[k])
        # Dong JSON ma job_dem doc lai = dict do (ma '|' giu nguyen)
        line = bsc.KG_QUALITY_TAG + " " + json.dumps(got, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        check("T4 job_dem doc lai dung dict (ma 'M|2' giu nguyen)", jd._kg_quality("x INFO " + line) == got)
        tot = jd._kg_tot(got)
        check("T4 _kg_tot FAC01: 7 nut, 4 canh, mo coi 2/7, canh co ngay 3/4, bom 2/4 %s" % (tot.get("FAC01"),),
              tot.get("FAC01") == (7, 4, 100.0 * 2 / 7, 75.0, 50.0))
        # > 15 nut co canh -> dung KG_QUALITY_TOP dong, bac giam dan
        q("INSERT INTO %s.kg_edge SELECT 'DJVN1', 'po', 100 + g, 'x_rel', 'line', 5, NULL, NULL "
          "FROM generate_series(1, 20) g" % v)
        got2 = bsc.kg_quality() or {}
        tt = got2.get("trung_tam") or []
        check("T4 > 15 nut -> %d dong trung tam, dau la DJVN1 line:5 bac 20 %s" % (len(tt), tt[:1]),
              len(tt) == bsc.KG_QUALITY_TOP == 15 and tt[0][:4] == ["DJVN1", "line", 5, 20]
              and all(tt[i][3] >= tt[i + 1][3] for i in range(len(tt) - 1)))
        check("T4 line 5 DJVN1 het mo coi sau khi co canh %s" % (got2.get("mo_coi", {}).get("DJVN1"),),
              got2.get("mo_coi", {}).get("DJVN1", {}).get("line") == [1, 0])
        # Bang trong -> rong, khong nem
        q("TRUNCATE %s.kg_edge; TRUNCATE %s.kg_node" % (v, v))
        got3 = bsc.kg_quality()
        check("T4 graph trong -> dict rong tung muc, khong None %s" % (got3,),
              got3 == {"nut": {}, "canh": {}, "mo_coi": {}, "trung_tam": [], "bom": {}})
        check("T4 graph trong -> job_dem warn so voi dem truoc co so: mat het nha may %s"
              % jd.kg_quality_warn(got3, got), any("mat het" in w for w in jd.kg_quality_warn(got3, got)))
        # Thieu view -> None (WARNING), khong nem
        q("DROP TABLE %s.kg_edge" % v)
        check("T4 thieu kg_edge -> None", bsc.kg_quality() is None)
    finally:
        fb.sh(["docker", "rm", "-f", "-v", cname])
        fb.restore_env(saved_env)


db_part()
print("\n%s — %d loi (%d ca)" % ("DAT" if not fails else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
