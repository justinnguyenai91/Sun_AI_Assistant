# -*- coding: utf-8 -*-
"""B10b-3a2 tester — luat tram -> may (H23 b + H25 c) tren SQL THAT, do thi gia NHO viet tay (khong dung build sun_core,
chi tao bang kg_* toi thieu trong schema `core` cua container tam). Ca co tinh lam hong:
  may keo tram khac vao (chieu nguoc), may cua line / process, may cua tram khong quet (toi qua hien tuong),
  canh equipment -> tram, id TRUNG FAC01 / DJVN1 (may 81 vs 90), tram hub (> nhanh PO) khong cho PO khac lot
  nhung van ra may, tram hub khong may -> 0, tran cat may, tham so SQL (PREPARE/EXECUTE kieu driver: Postgres bao
  'could not determine data type' neu lech), hieu nang: tram 30.000 PO + 3.000 may < 5 s, dot bien MAY_NGOAI_HUB=None.
Chay: python tests/test_lan_nghi_pham_tester_db.py (tu Backend). Khong goi Groq / MES.
Container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; khong xoa gi khac.
"""
import io
import os
import secrets
import sys
import time

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import lan_nghi_pham as ln  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from _core_base import sh, start_container  # noqa: E402
from _fact_base import docker_ok  # noqa: E402

fails = 0
n = 0
F, J = "FAC01", "DJVN1"
DB = "sun_dw"
V = bc.SUN_CORE_VIEW


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def _lit(v):
    if v is None:
        return "NULL"
    if isinstance(v, (list, tuple)):
        if any(isinstance(x, str) for x in v):
            return "ARRAY[%s]::text[]" % ", ".join(lr._lit(x) for x in v)
        return "ARRAY[%s]::bigint[]" % ", ".join(str(int(x)) for x in v) if v else "'{}'"
    if isinstance(v, int) and not isinstance(v, bool):
        return str(v)
    return lr._lit(str(v))


def run(sql, params):
    """Nhu driver that: $n qua PREPARE / EXECUTE, khong noi chuoi."""
    return [tuple(x.split("|")) for x in lr.psql("PREPARE p AS %s; EXECUTE p(%s)" % (
        sql, ", ".join(_lit(x) for x in params)), DB)]


def q(sql):
    return lr.psql(sql, DB)


def tao_bang():
    q("CREATE SCHEMA %s" % V)
    for t in ("kg_node", "kg_tt_node"):
        q("CREATE TABLE %s.%s (factory text, layer text, node_type text, node_id bigint, code text, name text, "
          "state text)" % (V, t))
        q("CREATE INDEX ON %s.%s (factory, node_type, node_id)" % (V, t))
    for t in ("kg_edge", "kg_tt_edge"):
        q("CREATE TABLE %s.%s (factory text, layer text, src_type text, src_id bigint, rel text, dst_type text, "
          "dst_id bigint, n_rows bigint, first_date date, last_date date, time_kind text, shift text)" % (V, t))
        q("CREATE INDEX ON %s.%s (src_type, src_id)" % (V, t))
        q("CREATE INDEX ON %s.%s (dst_type, dst_id)" % (V, t))


def nodes(f, loai, ids, pre):
    q("INSERT INTO %s.kg_node (factory, layer, node_type, node_id, code) VALUES %s" % (V, ", ".join(
        "(%s, 'danh_muc', '%s', %d, '%s%d')" % (lr._lit(f), loai, i, pre, i) for i in ids)))


def edge(f, s, si, rel, d, di, nr=1, ca="1"):
    q("INSERT INTO %s.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date, "
      "time_kind, shift) VALUES (%s, 'danh_muc', '%s', %d, '%s', '%s', %d, %d, '2026-12-31', '2027-01-01', 'su_kien', "
      "%s)" % (V, lr._lit(f), s, si, rel, d, di, nr, lr._lit(ca)))


def seed():
    for f, p in ((F, "T"), (J, "D")):
        nodes(f, "po", (1, 2) + tuple(range(100, 130)), p + "PO")
        nodes(f, "work_station", (11, 12, 13, 14, 15), p + "WS")
        nodes(f, "equipment", (81, 82, 83, 84, 90), p + "EQ")
        nodes(f, "line", (61,), p + "LN")
        nodes(f, "process", (31,), p + "PR")
        nodes(f, "symptom", (21,), p + "SY")
    # --- FAC01
    edge(F, "po", 1, "po_quet_tram", "work_station", 11, 3)
    edge(F, "po", 1, "po_quet_tram", "work_station", 15, 2)          # tram 15: hub khong may
    edge(F, "work_station", 11, "chua", "equipment", 81)
    edge(F, "work_station", 11, "chua", "equipment", 82)
    edge(F, "work_station", 12, "chua", "equipment", 81)             # may 81 cua CA tram 12 (khong quet) -> khong keo 12
    edge(F, "work_station", 12, "chua", "equipment", 83)             # may 83 chi cua tram 12 (toi qua hien tuong)
    edge(F, "work_station", 11, "loi_hien_tuong", "symptom", 21)
    edge(F, "work_station", 12, "loi_hien_tuong", "symptom", 21)
    edge(F, "line", 61, "chua", "equipment", 84)                      # may cua line
    edge(F, "process", 31, "chua", "equipment", 84)                   # may cua process
    edge(F, "po", 1, "po_tren_line", "line", 61)
    edge(F, "po", 1, "po_co_loi", "process", 31)
    edge(F, "equipment", 82, "chua", "work_station", 14)              # canh nguoc kieu: may -> tram (khong ton tai that)
    edge(F, "work_station", 14, "chua", "equipment", 84)              # tram 14 khong ai quet
    # tram 11 hub: 20 PO khac cung quet (nhanh=10 -> hub); tram 15 hub 12 PO khac
    for p_ in range(100, 120):
        edge(F, "po", p_, "po_quet_tram", "work_station", 11)
    for p_ in range(100, 112):
        edge(F, "po", p_, "po_quet_tram", "work_station", 15)
    # --- DJVN1: cung id, khac y: PO 1 quet tram 12 -> may 90 (khong 81 / 83); tram 11 cua DJVN khong may
    edge(J, "po", 1, "po_quet_tram", "work_station", 12, 1)
    edge(J, "work_station", 12, "chua", "equipment", 90)
    edge(J, "work_station", 11, "chua", "equipment", 82)


def ds(o, b):
    return sorted((x["loai"], x["id"]) for x in o["buoc"][b - 1]["nut"])


def hub(o):
    return sorted((x["loai"], x["id"]) for s in o["buoc"] for x in s["bi_cat"] if x["ly_do"] == "hub")


def ca_tay():
    # 1. nhanh lon (khong hub): buoc 2 may chi cua tram 11 (PO 1 quet), tram 15 hub nhung 0 may
    o = ln.lan(F, run, po_ids=[1], buoc=2, nhanh=50)
    mays = [x for x in ds(o, 2) if x[0] == "equipment"]
    check("(1) buoc 2: dung may 81, 82 cua tram 11 %s" % mays, mays == [("equipment", 81), ("equipment", 82)])
    check("(1) buoc 2: khong may 83 (tram 12), 84 (line / process / tram 14), khong tram 12 / 14 (may keo tram)",
          not any(x[1] in (83, 84) for x in mays) and ("work_station", 12) not in ds(o, 2)
          and ("work_station", 14) not in ds(o, 2))
    mm = [x for x in o["buoc"][1]["nut"] if x["loai"] == "equipment"]
    check("(1) may: tu tram 11, chua xuoi thang, ma that T..", all(x["tu"] == ("work_station", 11) and x["rel"] == "chua"
                                                                   and x["chieu"] == "xuoi" and x["do_chac"] == "thang"
                                                                   and x["ma"] == "TEQ%d" % x["id"] for x in mm))
    # 2. buoc 3 voi hien tuong: tram 12 toi qua hien tuong -> may 83 KHONG ra, bi_cat tram_khong_quet ghi tram 12
    o = ln.lan(F, run, po_ids=[1], buoc=4, nhanh=50)
    tat = {(x["loai"], x["id"]) for s in o["buoc"] for x in s["nut"]}
    check("(2) buoc 4: tram 12 co (qua hien tuong) nhung may 83 / 84 khong %s" % sorted(tat),
          ("work_station", 12) in tat and ("equipment", 83) not in tat and ("equipment", 84) not in tat)
    kq = [x for x in o["bi_cat"] if x["ly_do"] == "tram_khong_quet"]
    check("(2) bi_cat tram_khong_quet ghi tram 12 %s" % kq, any(12 in x["ids"] for x in kq))
    check("(2) may khong lam nguon, khong tram nao ngoai 11/12/15 tu may (tram 14 vang)",
          ("work_station", 14) not in tat)
    # 3. hub nhanh=10: tram 11 (21 PO) hub -> 0 PO khac; van ra 81/82; tram 15 hub khong may -> khong ra gi
    o = ln.lan(F, run, po_ids=[1], buoc=2, nhanh=10)
    b2 = ds(o, 2)
    check("(3) hub: buoc 2 = dung 2 may 81 / 82, khong PO 100.. %s" % b2, b2 == [("equipment", 81), ("equipment", 82)])
    check("(3) hub: tram 11 va 15 ghi hub %s" % hub(o), hub(o) == [("work_station", 11), ("work_station", 15)])
    # 4. tran 5: po 1 + process 31 + tram 11, 15 + 1 may
    o = ln.lan(F, run, po_ids=[1], buoc=2, nhanh=10, tran=5)
    check("(4) tran 5: so_nut == 5 (1 may), bi_cat tran bo 1 %s" % o["so_nut"], o["so_nut"] == 5
          and [x["bo"] for x in o["bi_cat"] if x["ly_do"] == "tran"] == [1])
    # 5. id trung: DJVN PO 1 quet tram 12 DJVN -> may 90 (khong 81, 83 cua FAC01), tram 11 DJVN (may 82) khong quet
    o = ln.lan(J, run, po_ids=[1], buoc=3, nhanh=50)
    tat = {(x["loai"], x["id"]) for s in o["buoc"] for x in s["nut"]}
    check("(5) DJVN: chi may 90 %s" % sorted(tat), tat == {("work_station", 12), ("equipment", 90)})
    check("(5) DJVN: ma DJVN (DEQ90)", [x["ma"] for s in o["buoc"] for x in s["nut"] if x["loai"] == "equipment"]
          == ["DEQ90"])
    # 6. nhanh=3 (ranh: PO 1 co dung 3 canh moi -> khong hub), tram 11 hub, may van ra
    o = ln.lan(F, run, po_ids=[1], buoc=2, nhanh=3)
    check("(6) nhanh 3: may 81/82 van ra, tram 11 hub %s %s" % (ds(o, 2), hub(o)),
          {("equipment", 81), ("equipment", 82)} <= set(ds(o, 2)) and ("work_station", 11) in hub(o))
    # 7. dot bien: bo ngoai le hub cho may -> 0 may o tram hub 11 (bat)
    goc = ln.MAY_NGOAI_HUB
    try:
        ln.MAY_NGOAI_HUB = None
        o = ln.lan(F, run, po_ids=[1], buoc=2, nhanh=10)
        check("(7) dot bien MAY_NGOAI_HUB=None: tram hub 11 mat may (bat) %s" % ds(o, 2),
              not any(x[0] == "equipment" for x in ds(o, 2)))
    finally:
        ln.MAY_NGOAI_HUB = goc
    # 8. 31/12 -> 01/01: canh ngay ranh khong anh huong (khong loc ngay tren canh)
    o = ln.lan(F, run, po_ids=[1], buoc=2)
    check("(8) canh ngay 31/12-01/01 van di (khong loc ngay)", ("equipment", 81) in ds(o, 2))
    # 9. PO khac lot (PO 100.. quet tram 11): PO 100 khong tro thanh nut dau, khong lot khi tram 11 KHONG hub
    o = ln.lan(F, run, po_ids=[1], buoc=3, nhanh=50)
    check("(9) nhanh lon: tram 11 co 20 PO khac khong hub nhung PO 100.. vao theo luat cu (21 canh <= 50)",
          sum(1 for s in o["buoc"] for x in s["nut"] if x["loai"] == "po") >= 20)


def ca_nang():
    """Tram 500: 30.000 PO quet + 3.000 may; 40.000 canh nhieu. < 5 s, ra du 3.000 may, 0 PO khac."""
    q("INSERT INTO {v}.kg_node (factory, layer, node_type, node_id, code) SELECT 'FAC01', 'danh_muc', 'po', k, 'P' || k "
      "FROM generate_series(900000, 930000) k".format(v=V))
    q("INSERT INTO {v}.kg_node (factory, layer, node_type, node_id, code) VALUES ('FAC01', 'danh_muc', 'work_station', "
      "500, 'WS500')".format(v=V))
    q("INSERT INTO {v}.kg_node (factory, layer, node_type, node_id, code) SELECT 'FAC01', 'danh_muc', 'equipment', k, "
      "'E' || k FROM generate_series(700000, 702999) k".format(v=V))
    q("INSERT INTO {v}.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date, "
      "time_kind, shift) SELECT 'FAC01', 'danh_muc', 'po', k, 'po_quet_tram', 'work_station', 500, 1, '2026-12-31', "
      "'2027-01-01', 'su_kien', '1' FROM generate_series(900000, 930000) k".format(v=V))
    q("INSERT INTO {v}.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date, "
      "time_kind) SELECT 'FAC01', 'danh_muc', 'work_station', 500, 'chua', 'equipment', k, 1, '2026-12-31', '2027-01-01', "
      "'su_kien' FROM generate_series(700000, 702999) k".format(v=V))
    q("ANALYZE")
    t0 = time.monotonic()
    o = ln.lan(F, run, po_ids=[900000], buoc=2, nhanh=50, tran=5000)
    giay = time.monotonic() - t0
    may = [x for x in o["buoc"][1]["nut"] if x["loai"] == "equipment"]
    check("(10) tram hub 30.001 PO + 3.000 may: %.2f s < 5, du 3.000 may, 0 PO khac" % giay,
          giay < 5 and len(may) == 3000 and not any(x["loai"] == "po" for x in o["buoc"][1]["nut"])
          and hub(o) == [("work_station", 500)])
    t0 = time.monotonic()
    o = ln.lan(F, run, po_ids=[900000], buoc=2, nhanh=50, tran=1000)
    check("(10) tran 1000: so_nut <= 1000, bi_cat tran (%.2f s)" % (time.monotonic() - t0),
          o["so_nut"] <= 1000 and any(x["ly_do"] == "tran" for x in o["bi_cat"]))


def main():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ("DW_PG_EXEC", "DW_PG_USER")}
    try:
        if not start_container(cname, check):
            return
        tao_bang()
        seed()
        q("ANALYZE")
        ca_tay()
        ca_nang()
    finally:
        sh(["docker", "rm", "-f", "-v", cname])
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


if docker_ok():
    main()
else:
    print("BO QUA phan docker — khong co docker")
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
