# -*- coding: utf-8 -*-
"""B42b — bo do chat luong graph (B42) + vun B36c / B37b / B40f / B40h / B40g6, phan Python thuan (khong DB / MES).

  K1 build_sun_core.kg_quality: _psql gia -> dict 5 muc dung (nut / canh co ngay / mo coi / trung tam / bom); loi doc
     view -> None + WARNING, khong nem.
  K2 build_sun_core.check(): co stats kg_quality -> dong cuoi `KG_QUALITY: <json>` (JSON doc lai duoc, tung byte giong
     dict); khong co -> khong in.
  K3 job_dem._kg_quality: lay dong KG_QUALITY CUOI, JSON hong / khong phai dict -> None.
  K4 job_dem.kg_quality_warn: nguong so nut/canh giam > 5%, ty le xau > 2 diem; dung nguong khong canh bao; nha may
     mat; khong co dem truoc -> rong.
  K5 job_dem.run that (python gia in KG_QUALITY o buoc build_sun_core --check) hai lan: jsonl co kg_quality, lan hai
     tut -> canh bao "graph: ..." trong ban ghi tong; bao-cao.md co muc "Chat luong graph" kem thay doi + CANH BAO;
     buoc khong in dong -> "Khong co so do".
  K6 B37b: KG_EDGE_SUM po_quet_tram co src_id trong khoa + date IS NOT NULL; core_98_kg_n1.sql cung dieu kien.
  K7 B36c: ALL_TABLES co dau cach; core_98_kg.sql khong con dong chu thich ~200 ky tu; chu thich B36c-1 co mat.
  K8 B40h: _kg_rel_cols doc cot tu khoa / dieu kien / bang phu; _insp_keys_sql so them cot date bang AT TIME ZONE.
  K9 B40g6(1): truy van "nha may khac" hong -> log claim / maint / do phu van co (try rieng); (2) SQL cross co nhom
     lech dang (upper(btrim)).
  K10 B40f(3): _check_walk do them walk loc on_date (stats kg_walk_date), loi do chi WARNING, khong SAI.
Thu muc tam bang tempfile.mkdtemp, xoa qua chinh bien do. Chay: python tests/test_b42b.py (tu Backend).
"""
import io
import json
import logging
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import build_sun_core as bsc  # noqa: E402
from app.dw import job_dem as jd  # noqa: E402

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


def grab(logger, fn):
    g, lv0, pr0 = _Grab(), logger.level, logger.propagate
    logger.addHandler(g)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    try:
        r = fn()
    finally:
        logger.removeHandler(g)
        logger.setLevel(lv0)
        logger.propagate = pr0
    return r, [(x.levelno, x.getMessage()) for x in g.recs]


# --------------------------------------------------------------------------- K1
SQLS = []


def fake_q(sql, *a, **k):
    SQLS.append(sql)
    if "'n', factory, node_type" in sql:
        return ["n|FAC01|material|100", "n|FAC01|line|2", "n|DJVN1|material|50", "e|FAC01|bom_con|10|0",
                "e|FAC01|po_quet_tram|30|30", "e|DJVN1|chua|5|5"]
    if "AS t, src_id AS i FROM" in sql and "LEFT JOIN d" in sql:
        return ["FAC01|material|100|91", "FAC01|line|2|0", "DJVN1|material|50|33"]
    if "LIMIT 15" in sql:
        return ["DJVN1|line|42|2097|PR|01", "FAC01|work_station|53|900|"]
    if "rel = 'bom_con'" in sql:
        return ["FAC01|100|7", "DJVN1|50|17"]
    raise AssertionError("truy van la: " + sql[:80])


p0 = bsc._psql
bsc._psql = fake_q
try:
    Q = bsc.kg_quality()
finally:
    bsc._psql = p0
check("K1 nut theo loai + nha may %s" % (Q or {}).get("nut"),
      Q["nut"] == {"FAC01": {"material": 100, "line": 2}, "DJVN1": {"material": 50}})
check("K1 canh theo rel [so, co ngay] %s" % Q.get("canh"),
      Q["canh"] == {"FAC01": {"bom_con": [10, 0], "po_quet_tram": [30, 30]}, "DJVN1": {"chua": [5, 5]}})
check("K1 mo coi [nut, mo coi] %s" % Q.get("mo_coi"),
      Q["mo_coi"]["FAC01"]["material"] == [100, 91] and Q["mo_coi"]["DJVN1"]["material"] == [50, 33])
check("K1 trung tam: ma co '|' giu nguyen, ma rong -> '' %s" % Q.get("trung_tam"),
      Q["trung_tam"] == [["DJVN1", "line", 42, 2097, "PR|01"], ["FAC01", "work_station", 53, 900, ""]])
check("K1 bom [vat tu, trong bom_con] %s" % Q.get("bom"), Q["bom"] == {"FAC01": [100, 7], "DJVN1": [50, 17]})


def bad_q(sql, *a, **k):
    raise bc.CoreError("relation core.kg_node does not exist")


bsc._psql = bad_q
try:
    Qb, logs = grab(bsc.log, bsc.kg_quality)
finally:
    bsc._psql = p0
check("K1 loi doc view -> None + WARNING (khong nem) %s" % logs,
      Qb is None and any(lv == logging.WARNING and "chat luong graph" in m for lv, m in logs))
_src = " ".join(SQLS)
check("K1 SQL do tren view core (ca hai nha may), id ghep kem factory",
      '"core"."kg_node"' in _src and '"core"."kg_edge"' in _src
      and "d.factory = x.factory AND d.t = x.node_type AND d.i = x.node_id" in _src
      and "b.factory = x.factory AND b.i = x.node_id" in _src)


# --------------------------------------------------------------------------- K2
def run_check(q):
    old = bsc.check_errs

    def fake(stats=None):
        if q is not None:
            stats["kg_quality"] = q
        return []
    bsc.check_errs = fake
    try:
        return grab(bsc.log, bsc.check)
    finally:
        bsc.check_errs = old


ok, logs = run_check(Q)
kl = [m for _lv, m in logs if m.startswith(bsc.KG_QUALITY_TAG)]
check("K2 check() in dung 1 dong KG_QUALITY, la dong cuoi %s" % [m[:60] for _l, m in logs[-2:]],
      ok and len(kl) == 1 and logs[-1][1] == kl[0])
check("K2 JSON doc lai = dict do, mot dong", json.loads(kl[0][len(bsc.KG_QUALITY_TAG):]) == Q and "\n" not in kl[0])
check("K2 job_dem doc dung dong do (tag hai noi giong nhau)",
      jd.KG_QUALITY_TAG == bsc.KG_QUALITY_TAG and jd._kg_quality("2026 INFO " + kl[0]) == Q)
ok, logs = run_check(None)
check("K2 khong co kg_quality -> khong in dong", not any(bsc.KG_QUALITY_TAG in m for _l, m in logs))

# --------------------------------------------------------------------------- K3
check("K3 lay dong CUOI", jd._kg_quality('x KG_QUALITY: {"a":1}\ny KG_QUALITY: {"a":2}\nKIEM: DAT') == {"a": 2})
check("K3 JSON hong -> None", jd._kg_quality("KG_QUALITY: {hong") is None)
check("K3 khong phai dict -> None", jd._kg_quality("KG_QUALITY: [1,2]") is None)
check("K3 khong co dong -> None", jd._kg_quality("KIEM: DAT") is None)
# vong 4: int khong doi ra float huu han duoc -> sai dang (truoc day OverflowError lam job chet)
check("K3 int 10**400 -> None, khong nem",
      jd._kg_quality('KG_QUALITY: {"nut": {"FAC01": {"m": 1%s}}}' % ("0" * 400)) is None)
check("K3 int 10**300 van nhan", jd._kg_quality('KG_QUALITY: {"nut": {"FAC01": {"m": 1%s}}}' % ("0" * 300))
      == {"nut": {"FAC01": {"m": 10 ** 300}}})
_tt = '{"nut": {"FAC01": {"m": 1}}, "trung_tam": [["FAC01", "m", 1, %s, "X"]]}'
check("K3 trung_tam bac NaN/Infinity/10**400/chuoi -> None",
      all(jd._kg_quality("KG_QUALITY: " + _tt % t) is None for t in ("NaN", "Infinity", "1" + "0" * 400, '"7"')))
check("K3 trung_tam bac so huu han -> nhan", jd._kg_quality("KG_QUALITY: " + _tt % "7") is not None
      and jd._kg_quality('KG_QUALITY: {"trung_tam": [["FAC01", "m", 1]]}') is not None)


# --------------------------------------------------------------------------- K4
def mk(nodes=1000, edges=2000, orphan=300, timed=100, mat=500, bom=50, fac="FAC01"):
    return {"nut": {fac: {"material": nodes}}, "canh": {fac: {"chua": [edges, timed]}},
            "mo_coi": {fac: {"material": [nodes, orphan]}}, "trung_tam": [], "bom": {fac: [mat, bom]}}


base = mk()
check("K4 khong co dem truoc -> rong", jd.kg_quality_warn(base, None) == [])
check("K4 giong het -> rong", jd.kg_quality_warn(base, mk()) == [])
check("K4 nut giam 6% -> canh bao", any("so nut giam 1000 -> 940" in w for w in jd.kg_quality_warn(
    mk(nodes=940, orphan=282), base)))
check("K4 nut giam dung 5% -> khong (nguong la > 5%)", jd.kg_quality_warn(mk(nodes=950, orphan=285), base) == [])
check("K4 canh giam 10% -> canh bao", any("so canh" in w for w in jd.kg_quality_warn(mk(edges=1800, timed=90), base)))
check("K4 nut TANG -> khong", jd.kg_quality_warn(mk(nodes=2000, orphan=600), base) == [])
w = jd.kg_quality_warn(mk(orphan=330), base)
check("K4 mo coi 30 -> 33 pct (+3 diem) -> canh bao %s" % w, any("% nut mo coi 30.0 -> 33.0" in x for x in w))
check("K4 mo coi +2 diem dung nguong -> khong", jd.kg_quality_warn(mk(orphan=320), base) == [])
check("K4 mo coi GIAM -> khong (tot len)", jd.kg_quality_warn(mk(orphan=100), base) == [])
w = jd.kg_quality_warn(mk(timed=0), base)
check("K4 canh co ngay 5 -> 0 pct -> canh bao %s" % w, any("% canh co ngay" in x for x in w))
w = jd.kg_quality_warn(mk(bom=30), base)
check("K4 vat tu trong bom_con 10 -> 6 pct -> canh bao %s" % w, any("% vat tu trong bom_con" in x for x in w))
w = jd.kg_quality_warn(mk(), {**base, "nut": {"FAC01": {"material": 1000}, "DJVN1": {"line": 5}},
                                "canh": {"FAC01": {"chua": [2000, 100]}, "DJVN1": {"chua": [9, 0]}}})
check("K4 nha may mat het nut/canh -> canh bao %s" % w, any("DJVN1 mat het" in x for x in w))
check("K4 nguong la hang so ghi ro lua chon ky thuat", jd.KG_Q_COUNT_DROP_WARN == 0.05 and jd.KG_Q_PCT_WARN == 2.0)

# --------------------------------------------------------------------------- K5
FAKE = r'''import json, os, sys
cfg = json.loads(os.environ["B42B_GIA"])
mod = sys.argv[2].rsplit(".", 1)[-1]
if mod == "build_sun_core" and "--check" in sys.argv:
    q = cfg.get("q")
    if q is not None:
        print("2026-10-04 INFO sun_core: DAT")
        print("2026-10-04 INFO KG_QUALITY: " + json.dumps(q))
    print("2026-10-04 INFO KIEM: DAT")
else:
    print("2026-10-04 INFO KET QUA: gia")
'''
root = tempfile.mkdtemp(prefix="sun_test_b42b_")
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
    saved = os.environ.get("B42B_GIA")

    def job(q, day):
        os.environ["B42B_GIA"] = json.dumps({"q": q})
        out = []
        rc = jd.run(logs_dir, dest, False, os.path.join(root, "khong_co_reader"), python=py, steps=steps,
                    out=out.append, now=datetime(2026, 10, day, 1, 30, tzinfo=jd.VN))
        return rc, out

    def recs(day):
        with open(os.path.join(logs_dir, "2026-10-%02d.jsonl" % day), encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]

    try:
        q1 = {"nut": {"FAC01": {"material": 1000, "line": 3}}, "canh": {"FAC01": {"chua": [2000, 100]}},
              "mo_coi": {"FAC01": {"material": [1000, 300], "line": [3, 0]}},
              "trung_tam": [["FAC01", "line", 3, 1820, "L|03"]], "bom": {"FAC01": [1000, 70]}}
        rc1, out1 = job(q1, 2)
        r1 = recs(2)
        st1 = [r for r in r1 if r.get("buoc") == "build_sun_core --check"]
        check("K5 dem 1: rc 0, ban ghi buoc co kg_quality = dong log %s" % out1[-1:],
              rc1 == 0 and len(st1) == 1 and st1[0].get("kg_quality") == q1)
        t1 = [r for r in r1 if r.get("buoc") == "(tong)"][0]
        check("K5 dem 1 (khong co dem truoc): khong canh bao graph %s" % t1.get("canh_bao"),
              not any(w.startswith("graph:") for w in t1.get("canh_bao") or []))
        q2 = json.loads(json.dumps(q1))
        q2["nut"]["FAC01"]["material"] = 900
        q2["mo_coi"]["FAC01"]["material"] = [900, 400]
        rc2, out2 = job(q2, 3)
        t2 = [r for r in recs(3) if r.get("buoc") == "(tong)"][0]
        gw = [w for w in t2.get("canh_bao") or [] if w.startswith("graph:")]
        check("K5 dem 2 tut: canh bao graph trong ban ghi tong (so nut giam, mo coi tang) %s" % gw,
              any("so nut giam 1003 -> 903" in w for w in gw) and any("% nut mo coi" in w for w in gw))
        check("K5 dem 2 van DU (canh bao khong lam dem HONG) rc %s" % rc2, rc2 == 0)
        with open(os.path.join(logs_dir, jd.REPORT_NAME), encoding="utf-8") as f:
            rep = f.read()
        secs = rep.split("\n## ")
        check("K5 bao cao: moi lan chay mot muc 'Chat luong graph'", rep.count("### Chất lượng graph") == 2)
        # loc theo "903 (-100)" chu khong theo "903" tran: thoi gian chay buoc (vd 0.903s) lam ca nay chap chon
        s2 = [s for s in secs if s.startswith("2026") and "903 (-100)" in s]
        check("K5 bao cao dem 2: so nut 903 (-100), mo coi 44,3% (+14,4), CANH BAO graph",
              len(s2) == 1 and "903 (-100)" in s2[0] and "44,3% (+14,4)" in s2[0] and "**CANH BAO graph**" in s2[0])
        check("K5 bao cao dem 1: ghi chua co lan truoc", any("chưa lần chạy nào trước đó có số đo" in s for s in secs))
        check("K5 bao cao: bang loai nut, quan he, top nut (ma '|' doi '/')",
              "| material | 900 (44,4%) |" in rep and "| chua | 2.000 (5,0%) |" in rep and "| FAC01 | line:3 | L/03 | 1.820 |"
              in rep)
        check("K5 bao cao: % vat tu trong bom_con khong doi 7,0% (+0,0)", "7,0% (+0,0)" in rep)
        rc3, _o = job(None, 4)
        st3 = [r for r in recs(4) if r.get("buoc") == "build_sun_core --check"][0]
        with open(os.path.join(logs_dir, jd.REPORT_NAME), encoding="utf-8") as f:
            rep = f.read()
        check("K5 buoc khong in KG_QUALITY -> ban ghi khong co kg_quality, bao cao 'Khong co so do'",
              "kg_quality" not in st3 and "Không có số đo" in rep)
        check("K5 so voi dem truoc bo qua dem khong co so do: _prev_kg_quality(dem 4) = dem 3",
              jd._prev_kg_quality(logs_dir, "9999") == q2)
    finally:
        if saved is None:
            os.environ.pop("B42B_GIA", None)
        else:
            os.environ["B42B_GIA"] = saved
finally:
    shutil.rmtree(root, ignore_errors=True)

# --------------------------------------------------------------------------- K6 B37b
_qt = [x for x in bc.KG_EDGE_SUM if x[0] == "po_quet_tram"][0]
check("K6 po_quet_tram: src_id (po_id) trong khoa cong nguoc %s" % (_qt[2],), ("src_id", "po_id") in _qt[2])
check("K6 po_quet_tram: dieu kien co date IS NOT NULL", "{a}.date IS NOT NULL" in _qt[3])
_n1 = re.sub(r"--[^\n]*", "", open(os.path.join(bc.SQL_DIR, "core_98_kg_n1.sql"), encoding="utf-8").read())
_w = " ".join(_n1.split("WHERE", 1)[1].split("GROUP BY")[0].split())
check("K6 core_98_kg_n1 WHERE giong het KG_EDGE_SUM (thay {a}=s, {s}=mes_core_new) %s" % _w,
      _w == " ".join(_qt[3].replace("{a}", "s").replace("{s}", "mes_core_new").split()))
_tsrc = open(bc.__file__, encoding="utf-8").read()
check("K6 B37b(3): rel muc ngay khong con ghi '(nguon co ngay)' khi chua tinh lai nguon",
      "rel muc ngay: canh bat buoc co ngay" in _tsrc)

# --------------------------------------------------------------------------- K7 B36c
check("K7 ALL_TABLES = DIM_TABLES (co dau cach)", "ALL_TABLES = DIM_TABLES + " in _tsrc
      and "ALL_TABLES =DIM_TABLES" not in _tsrc)
# MHM-P2b1: canh cay KG SINH ghep vao dong danh dau -> kiem SQL chay that (doan core_98_kg.sql cua load_sql())
_k98 = bc.load_sql().split("-- >>> core_98_kg.sql\n", 1)[1].split("\n-- >>> ", 1)[0]
check("K7 core_98_kg.sql moi dong <= 125 ky tu", max(len(x) for x in _k98.splitlines()) <= 125)
# B36d: chu san pham chot B36c-1 = a, H12 = a -> chu thich ghi luat moi, last = least(ngay xoa con, ngay xoa cha)
check("K7 chu thich B36c-1 / H12 (B36d: least(ngay xoa con, ngay xoa cha))", "B36c-1=a" in _k98
      and "H12=a" in _k98 and "least(ngay xoa con, ngay xoa cha)" in _k98)
check("K7 last = least(ngay xoa con, ngay xoa cha)",
      "least(CASE WHEN c.i_state = 'DELETED' AND c.i_dte_log_u > c.i_dte_log_i THEN c.i_dte_log_u::date END," in _k98
      and "CASE WHEN p.i_state = 'DELETED' AND p.i_dte_log_u > p.i_dte_log_i THEN p.i_dte_log_u::date END)" in _k98)

# --------------------------------------------------------------------------- K8 B40h
_rc = {r: bc._kg_rel_cols(f, p, w) for r, f, p, w in bc.KG_EDGE_SUM}
check("K8 ncc_giao_vat_tu doc partner_id, KHONG doc line_id", "fact_stock_move.partner_id" in _rc["ncc_giao_vat_tu"]
      and "fact_stock_move.line_id" not in _rc["ncc_giao_vat_tu"])
check("K8 line_nhan_vat_tu doc line_id", "fact_stock_move.line_id" in _rc["line_nhan_vat_tu"])
check("K8 po_quet_tram doc bang phu PO (fact_production_order.po_id) qua _KG_PO",
      "fact_production_order.po_id" in _rc["po_quet_tram"] and "fact_production_scan.workstation_id" in _rc["po_quet_tram"])
check("K8 khieu_nai doc cot trong bieu thuc dich (source, part_id, material_id)",
      {"fact_quality_claim.source", "fact_quality_claim.part_id", "fact_quality_claim.material_id"}
      <= _rc["khieu_nai"])
check("K8 moi cot doc duoc la bang.cot khong rong",
      all(re.match(r"^\w+\.\w+$", c) for s in _rc.values() for c in s))
_ik = bc._insp_keys_sql("FAC01")
check("K8 _insp_keys_sql so them cot date: AT TIME ZONE (khong +7 gio), co trong c va k",
      "CAST(w.ts AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Ho_Chi_Minh' AS date) AS dt" in _ik
      and "first_ng AS ng, date AS dt FROM" in _ik)
check("K8 _check_db_all truyen bad_col; bad_type theo bang van giu",
      "_check_kg(db, stats, factory, bad_type, bad_col)" in _tsrc and "bad_type.add(c.split(\".\", 1)[0])" in _tsrc)


def daily_with(bad_type, bad_col):
    # _psql gia: rows rong cho truy van tong hop; cong nguoc tra 0/0 -> chi con loi bo cong nguoc
    calls = []

    def q(sql, db):
        calls.append(sql)
        if sql.startswith("WITH e AS"):
            return ["n|0|0|0|0|0"]
        return []
    old = bc._psql
    olds = {k: getattr(bc, k) for k in ("_check_kg_defect", "_check_kg_loss", "_check_kg_move", "_check_kg_receipt",
                                        "_check_kg_claim_maint", "_check_kg_pur")}
    bc._psql = q
    for k in olds:
        setattr(bc, k, lambda *a, **kw: [])
    try:
        e = bc._check_kg_daily("raw_tms_20261003", {}, bad_type, "FAC01", bad_col)
    finally:
        bc._psql = old
        for k, v in olds.items():
            setattr(bc, k, v)
    return e, sum(1 for s in calls if s.startswith("WITH e AS"))


e, nq = daily_with({"fact_stock_move"}, {"fact_stock_move.line_id"})
check("K8 cot lech kieu line_id: chi rel doc line_id bi bo cong nguoc, SAI ghi ro %s" % e,
      e == ["kg_edge rel line_nhan_vat_tu bo cong nguoc ve fact_stock_move: cot lech kieu fact_stock_move.line_id"])
check("K8 cot lech kieu khong thuoc rel (ncc_giao_vat_tu, po_nhan_vat_tu) VAN cong nguoc: %d/%d truy van" %
      (nq, len(bc.KG_EDGE_SUM)), nq == len(bc.KG_EDGE_SUM) - 1)
e, nq = daily_with({"fact_stock_move"}, None)
check("K8 goi cu khong co bad_col -> ca bang coi la lech (3 rel fact_stock_move bo, SAI) %s" % e,
      len(e) == 3 and all("bo cong nguoc ve fact_stock_move: cot lech kieu fact_stock_move" in x for x in e))

# --------------------------------------------------------------------------- K9 B40g6
_cx = bc._kg_claim_cross_sql("FAC01", "true")
check("K9 cross: nhom lech dang bang upper(btrim), khac loai chuoi rong",
      "AS lech" in _cx and "upper(btrim(r.tf)) IN (upper(btrim(r.fac)), '')" in _cx
      and "upper(btrim(r.tf)) NOT IN (upper(btrim(r.fac)), '')" in _cx)


def cm_with_cross_error():
    seq = [["FAC01|iqc|2|0|0|0|0|2|0"], ["FAC01|3|0|0|0|0|0|3"], []]

    def q(sql, db):
        if "AS khac" in sql:
            raise bc.CoreError("invalid input syntax for type bigint")
        return seq.pop(0)
    old = bc._psql
    bc._psql = q
    st = {}
    try:
        _r, logs = grab(bc.log, lambda: bc._check_kg_claim_maint("raw_tms_20261003", st, "FAC01"))
    finally:
        bc._psql = old
    return st.get("kg_claim_maint") or {}, logs


cm, logs = cm_with_cross_error()
check("K9 cross hong -> claim / maint / do phu van co %s" % cm.get("cover"),
      cm.get("claim", {}).get("FAC01|iqc", {}).get("ok") == 2 and cm.get("maint", {}).get("FAC01", {}).get("ok") == 3
      and cm.get("cover", {}).get("FAC01|khieu_nai") == (2, 2) and cm.get("cross") == {})
check("K9 cross hong -> WARNING rieng ghi phan mat", any(lv == logging.WARNING and "nha may khac" in m
                                                          for lv, m in logs))
check("K9 log claim van in", any("khieu nai -> graph FAC01 iqc: 2/2" in m for _lv, m in logs))


# --------------------------------------------------------------------------- K10 B40f(3)
def walk(date_rows, reader_fail=False):
    def q(sql, *a, **k):
        return date_rows if "max(first_date)" in sql else ["line|4"]

    def rd(sql, what):
        if reader_fail and "ngay" in what:
            raise bc.CoreError("loi gia")
        return "7" if sql.startswith("SELECT count(*)") else "Execution Time: 12.500 ms"
    p, r = bsc._psql, bsc._reader
    bsc._psql, bsc._reader = q, rd
    st = {}
    try:
        e, logs = grab(bsc.log, lambda: bsc._check_walk(st))
    finally:
        bsc._psql, bsc._reader = p, r
    return e, st, logs


e, st, logs = walk(["2026-09-30"])
check("K10 walk loc on_date: stats kg_walk_date moi nha may (ngay, nut, ms) %s" % st.get("kg_walk_date"),
      e == [] and st.get("kg_walk_date") == {f: ("2026-09-30", 7, 12.5) for f in ("FAC01", "DJVN1")})
check("K10 log ms walk loc ngay", sum(1 for _lv, m in logs if "on_date 2026-09-30 -> 7 nut, 12.5 ms" in m) == 2)
e, st, logs = walk([""])
check("K10 nut khong co canh su kien -> khong do, khong loi", e == [] and st.get("kg_walk_date") == {})
e, st, logs = walk(["2026-09-30"], reader_fail=True)
check("K10 do loc ngay hong -> WARNING, KHONG SAI (walk khong loc van do) %s" % e,
      e == [] and set(st.get("kg_walk")) == {"FAC01", "DJVN1"} and st.get("kg_walk_date") == {}
      and any(lv == logging.WARNING and "walk loc ngay" in m for lv, m in logs))
_doc = open(os.path.join(BACKEND, "..", "docs", "kho-du-lieu-MES.md"), encoding="utf-8").read()
check("K10 B40f(4)(5) docs: 4 bo chuoi vang trong test, 'Mac dinh 1' la mac dinh ky thuat",
      "**4 bộ chuỗi vàng**" in _doc and "mặc định kỹ thuật do agent chọn ở B40e" in _doc)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n))
sys.exit(1 if fails else 0)
