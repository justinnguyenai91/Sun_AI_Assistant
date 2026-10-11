# -*- coding: utf-8 -*-
"""B10b-3a — lan_nghi_pham tren SQL THAT: container tam, hai DB raw fixture dung mes_core roi sun_core; them do thi
gia (id CO Y trung FAC01 / DJVN1, ma khac) thang vao core_tms / core_djvn: cum loi (luat core_35), 3 hub — line 20.000
PO (po_tren_line), model 20.000 PO (po_lam_model), vat tu dung chung 50.000 nhan VT + 20.000 PO — vong BOM, NCC, hien
tuong. Lan 3 buoc qua PREPARE / EXECUTE ($n nhu driver): < 5 s (time.monotonic), moi nut <= nhanh canh moi / buoc,
tong nut <= tran, line / model / nha may / ca chi la thuoc tinh co so dem, hub vao bi_cat; doi chieu tinh tay + truy van
DOC LAP. Dot bien bo loc nha may / bo tran nhanh / cho line di tiep / nhanh + 1 -> bi bat.

Chay:  python tests/test_lan_nghi_pham_db.py   (tu thu muc Backend). Khong goi Groq / MES.
Container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung bien do.
"""
import datetime as dt
import io
import logging
import os
import secrets
import shutil
import sys
import tempfile
import time

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import build_sun_core as bsc  # noqa: E402
from app.dw import lan_nghi_pham as ln  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from _core_base import load_fixture, seed, sh, start_container  # noqa: E402
from _fact_base import ENV_KEYS, docker_ok, restore_env  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n = 0
T, D = "raw_tms_20260918", "raw_djvn_20260918"
SAVED = ENV_KEYS + (bc.READER_PW_ENV, "DW_BUILD_LOCK_TIMEOUT")
CORE = bsc.CORE_DB
F, J = "FAC01", "DJVN1"
SCH = {F: bc.SUN_CORE_SRC["TMS"], J: bc.SUN_CORE_SRC["DJVN"]}
B = 9000000                       # id gia, xa id cua seed
N_PO_HUB, N_VT_HUB = 20000, 50000
MX, LINE, MODEL = B + 31, B + 61, B + 71
CUM = {"line_id": LINE, "date_from": dt.date(2026, 9, 10), "date_to": dt.date(2026, 9, 12)}


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# --------------------------------------------------------------------------- run qua PREPARE / EXECUTE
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
    """Nhu driver that: $n la tham so (PREPARE / EXECUTE), khong noi chuoi vao SQL."""
    return [tuple(x.split("|")) for x in lr.psql("PREPARE p AS %s; EXECUTE p(%s)" % (
        sql, ", ".join(_lit(x) for x in params)), CORE)]


def dong_moi_nguon(sql, params):
    """run + ghi so dong SQL tra cho moi nguon o cau buoc (hop dong: <= nhanh + 1 dong / nguon, khong keo ca hub)."""
    t0 = time.monotonic()
    rows = run(sql, params)
    dong_moi_nguon.giay.append(round(time.monotonic() - t0, 2))
    if sql.startswith("WITH c AS"):
        for r in rows:
            dong_moi_nguon.dem[r[:2]] = dong_moi_nguon.dem.get(r[:2], 0) + 1
    return rows


dong_moi_nguon.dem = {}
dong_moi_nguon.giay = []


def q(sql):
    return lr.psql(sql, CORE)


# --------------------------------------------------------------------------- do thi gia (cung hinh test thuan)
def _ma(p, t, i):
    return "%s%s%d" % (p, t[:2].upper(), i - B)


def seed_do_thi():
    sql = []
    for f, p in ((F, "T"), (J, "D")):
        s = SCH[f]
        nodes = [(t, B + i) for t, ids in (("po", (1, 2, 3)), ("work_station", (11, 12, 13)), ("symptom", (21,)),
                                            ("material", (31, 32, 33, 34, 35, 71)), ("partner", (41,)), ("line", (61,)),
                                            ("equipment", (81, 82, 83)))
                 for i in ids]
        sql.append("INSERT INTO %s.kg_node (factory, layer, node_type, node_id, code) VALUES %s" % (s, ", ".join(
            "(%s, 'danh_muc', '%s', %d, %s)" % (lr._lit(f), t, i, lr._lit(_ma(p, t, i))) for t, i in nodes)))
        sql.append("INSERT INTO %s.kg_tt_node (factory, layer, node_type, node_id, code) VALUES %s" % (s, ", ".join(
            "(%s, 'thuc_the', 'nhan_vt', %d, %s)" % (lr._lit(f), B + i, lr._lit("%sV%d" % (p, i))) for i in (51, 52))))
    dm, tt = [], []

    def e(f, s, si, rel, d, di, nr=1, ca=None, ngay="2026-09-10"):
        dm.append((f, s, B + si, rel, d, B + di, nr, ca, ngay))

    e(F, "po", 1, "po_quet_tram", "work_station", 11, 5, "1")
    e(F, "po", 1, "po_quet_tram", "work_station", 11, 2, "1", "2026-09-11")
    e(F, "po", 1, "po_quet_tram", "work_station", 12, 2, "1")
    e(F, "po", 1, "po_co_loi", "work_station", 11, 1, "1")
    e(F, "po", 1, "po_co_loi", "line", 61, 1, "1")
    e(F, "po", 1, "po_nhan_vat_tu", "material", 31)
    e(F, "po", 1, "po_nhan_vat_tu", "material", 32)
    tt.append((F, "po", B + 1, ln.REL_PO_VT, "nhan_vt", B + 51, 2))
    e(F, "po", 2, "po_quet_tram", "work_station", 11, 1, "2")
    e(F, "po", 2, "po_nhan_vat_tu", "material", 31)
    tt.append((F, "po", B + 2, ln.REL_PO_VT, "nhan_vt", B + 52, 1))
    tt.append((F, "nhan_vt", B + 51, ln.REL_VT_LA, "material", B + 32, 1))
    tt.append((F, "nhan_vt", B + 52, ln.REL_VT_LA, "material", MX, 1))
    e(F, "work_station", 11, "loi_hien_tuong", "symptom", 21)
    e(F, "work_station", 13, "loi_hien_tuong", "symptom", 21)
    e(F, "po", 3, "po_quet_tram", "work_station", 11, 1, "2")
    e(F, "po", 3, "po_nhan_vat_tu", "material", 33)
    e(F, "partner", 41, "ncc_giao_vat_tu", "material", 32, 3)
    e(F, "partner", 41, "ncc_giao_vat_tu", "material", 34)
    e(F, "material", 32, "bom_con", "material", 35)
    e(F, "material", 35, "bom_con", "material", 32)
    for p_ in (1, 2, 3):
        e(F, "po", p_, "po_tren_line", "line", 61)
        e(F, "po", p_, "po_lam_model", "material", 71)
    # May (B10b-3a2): tram 11 may 81 / 82, tram 12 khong may, tram 13 (PO cum khong quet) may 83; line 61 'may_dung'
    # ca ba chi cho dot bien "nguon la line"
    for t_, m_ in ((11, 81), (11, 82), (13, 83)):
        e(F, "work_station", t_, bc.KG_TREE_REL, "equipment", m_)
        e(F, "line", 61, "may_dung", "equipment", m_)
    # DJVN: CUNG id PO 1 / tram 13 / line 61 / may 81 (o tram 13 DJVN); PO 9 chi o DJVN
    e(J, "po", 1, "po_quet_tram", "work_station", 13, 1, "1")
    e(J, "work_station", 13, bc.KG_TREE_REL, "equipment", 81)
    e(J, "po", 1, "po_tren_line", "line", 61)
    for f, rows in ((F, [x for x in dm if x[0] == F]), (J, [x for x in dm if x[0] == J])):
        sql.append("INSERT INTO %s.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, "
                   "last_date, time_kind, shift) VALUES %s" % (SCH[f], ", ".join(
                       "(%s, 'danh_muc', '%s', %d, '%s', '%s', %d, %d, '%s', '%s', 'su_kien', %s)" % (
                           lr._lit(x[0]), x[1], x[2], x[3], x[4], x[5], x[6], x[8], x[8],
                           "NULL" if x[7] is None else lr._lit(x[7])) for x in rows)))
    sql.append("INSERT INTO %s.kg_tt_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date) "
               "VALUES %s" % (SCH[F], ", ".join("(%s, 'thuc_the', '%s', %d, '%s', '%s', %d, %d, '2026-09-10')" % (
                   lr._lit(x[0]), x[1], x[2], x[3], x[4], x[5], x[6]) for x in tt)))
    sql.append("INSERT INTO %s.kg_node (factory, layer, node_type, node_id, code) VALUES ('DJVN1', 'danh_muc', 'po', %d, "
               "'DPO9')" % (SCH[J], B + 9))
    # ---- 3 hub (FAC01): 20.000 PO tren line / lam model / nhan MX; 50.000 nhan VT cua MX
    s = SCH[F]
    g = "generate_series(%d, %d) k" % (B + 100000, B + 100000 + N_PO_HUB - 1)
    sql.append("INSERT INTO %s.kg_node (factory, layer, node_type, node_id, code) SELECT 'FAC01', 'danh_muc', 'po', k, "
               "'HP' || k FROM %s" % (s, g))
    for rel, d, di in (("po_tren_line", "line", LINE), ("po_lam_model", "material", MODEL),
                       ("po_nhan_vat_tu", "material", MX)):
        sql.append("INSERT INTO %s.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, "
                   "last_date, time_kind) SELECT 'FAC01', 'danh_muc', 'po', k, '%s', '%s', %d, 1, '2026-09-10', "
                   "'2026-09-10', 'su_kien' FROM %s" % (s, rel, d, di, g))
    g = "generate_series(%d, %d) k" % (B + 200000, B + 200000 + N_VT_HUB - 1)
    sql.append("INSERT INTO %s.kg_tt_node (factory, layer, node_type, node_id, code) SELECT 'FAC01', 'thuc_the', "
               "'nhan_vt', k, 'HV' || k FROM %s" % (s, g))
    sql.append("INSERT INTO %s.kg_tt_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date) "
               "SELECT 'FAC01', 'thuc_the', 'nhan_vt', k, '%s', 'material', %d, 1, '2026-09-10' FROM %s"
               % (s, ln.REL_VT_LA, MX, g))
    # ---- loi (factory, level, input, po_factory, po, line, ngay, hien tuong, qty)
    loi = ((F, "product", "MANUAL", F, 1, 61, "2026-09-10", 21, 3), (F, "product", "MANUAL", F, 2, 61, "2026-09-12", 22, 1),
           (F, "product", "AUTO", F, 4, 61, "2026-09-10", 21, 9), (F, "part", "MANUAL", F, 5, 61, "2026-09-10", 21, 9),
           (F, "product", "MANUAL", J, 6, 61, "2026-09-10", 21, 9),
           (F, "product", "MANUAL", F, 7, 61, "2026-09-13", 21, 9),
           (F, "product", "MANUAL", F, 8, 62, "2026-09-10", 21, 9),
           (J, "product", "MANUAL", J, 3, 61, "2026-09-10", 21, 9))
    for f in (F, J):
        sql.append("INSERT INTO %s.fact_defect (factory, level, input_type, po_factory_code, po_id, line_id, date, "
                   "symptom_id, qty) VALUES %s" % (SCH[f], ", ".join(
                       "(%s, '%s', '%s', %s, %d, %d, '%s', %d, %d)" % (lr._lit(x[0]), x[1], x[2], lr._lit(x[3]), B + x[4],
                                                                       B + x[5], x[6], B + x[7], x[8])
                       for x in loi if x[0] == f)))
    q("; ".join(sql))


# --------------------------------------------------------------------------- doc lap
def doc_lap_cum(f):
    return [int(x) for x in q(
        "SELECT DISTINCT po_id FROM core.fact_defect WHERE factory = %s AND po_factory_code = factory AND "
        "level = 'product' AND input_type = 'MANUAL' AND line_id = %d AND date >= '2026-09-10' AND date <= '2026-09-12' "
        "ORDER BY 1" % (lr._lit(f), LINE))]


def doc_lap_ke(f, pos):
    """Hang xom buoc 1 cua tap PO: JOIN thang tren hai bang canh, rel go tay (khong dung DI_TIEP)."""
    ids = ", ".join(str(x) for x in pos)
    return sorted((t, int(i)) for t, i in (x.split("|") for x in q(
        "SELECT DISTINCT dst_type, dst_id FROM core.kg_edge WHERE factory = %s AND src_type = 'po' AND src_id IN (%s) "
        "AND rel IN ('po_quet_tram', 'po_nhan_vat_tu') OR factory = %s AND src_type = 'po' AND src_id IN (%s) "
        "AND rel = 'po_co_loi' AND dst_type IN ('work_station', 'process') UNION SELECT dst_type, dst_id "
        "FROM core.kg_tt_edge WHERE factory = %s AND src_type = 'po' AND rel = 'po_xuat_nhan_vt' AND src_id IN (%s)"
        % (lr._lit(f), ids, lr._lit(f), ids, lr._lit(f), ids))))


def doc_lap_may(f, pos):
    """Buoc 2 phan may, doc lap: may (rel 'chua' go tay) cua tram ma tap PO da quet / ghi loi — JOIN tay hai canh."""
    return sorted(int(x) for x in q(
        "SELECT DISTINCT m.dst_id FROM core.kg_edge p JOIN core.kg_edge m ON m.factory = p.factory "
        "AND m.src_type = 'work_station' AND m.src_id = p.dst_id AND m.rel = 'chua' AND m.dst_type = 'equipment' "
        "WHERE p.factory = %s AND p.src_type = 'po' AND p.rel IN ('po_quet_tram', 'po_co_loi') "
        "AND p.dst_type = 'work_station' AND p.src_id IN (%s)" % (lr._lit(f), ", ".join(str(x) for x in pos))))


def doc_lap_line(f, pos):
    return int(q("SELECT count(DISTINCT src_id) FROM core.kg_edge WHERE factory = %s AND rel = 'po_tren_line' "
                 "AND dst_id = %d AND src_id IN (%s)" % (lr._lit(f), LINE, ", ".join(str(x) for x in pos)))[0])


def nut(o, b):
    return sorted((x["loai"], x["id"] - B) for x in o["buoc"][b - 1]["nut"])


def hubs(o):
    return sorted((x["loai"], x["id"]) for x in o["bi_cat"] if x["ly_do"] == "hub")


def nhanh_max(o):
    # Canh tram -> may khong chiu nhanh (H25 c, chi chiu tran) -> khong dem
    dem = {}
    for b in o["buoc"]:
        for x in b["nut"]:
            if x["loai"] == "equipment":
                continue
            dem[(b["buoc"],) + x["tu"]] = dem.get((b["buoc"],) + x["tu"], 0) + 1
    return max(dem.values(), default=0)


def ok_chuan(o, nhanh=ln.NHANH_MAC_DINH):
    return (nut(o, 1) == [("material", 31), ("material", 32), ("nhan_vt", 51), ("nhan_vt", 52), ("work_station", 11),
                          ("work_station", 12)]
            and nut(o, 2) == [("equipment", 81), ("equipment", 82), ("material", 35), ("partner", 41), ("po", 3),
                              ("symptom", 21)]
            and nut(o, 3) == [("material", 33), ("material", 34), ("work_station", 13)]
            and hubs(o) == [("material", MX)] and o["so_nut"] == 17 and nhanh_max(o) <= nhanh)


# --------------------------------------------------------------------------- ca
def ca_chinh():
    dong_moi_nguon.dem, dong_moi_nguon.giay = {}, []
    t0 = time.monotonic()
    o = ln.lan(F, dong_moi_nguon, cum=CUM)
    giay = time.monotonic() - t0
    check("(a) SQL buoc tra <= nhanh + 1 dong / nguon (hub MX khong bi keo het)",
          max(dong_moi_nguon.dem.values()) == ln.NHANH_MAC_DINH + 1)
    print("     lan 3 buoc FAC01 (3 hub): %.2f s, tung cau (gom docker exec): %s" % (giay, dong_moi_nguon.giay))
    check("(a) 3 buoc co hub < 5 s (%.2f s)" % giay, giay < 5)
    check("(a) cum = PO 1, 2 = doc lap (bo AUTO / part / PO nha may kia / ngoai ngay / line khac)",
          [x["id"] for x in o["nut_dau"]["po"]] == [B + 1, B + 2] == doc_lap_cum(F)
          and o["nut_dau"]["cum"]["so_loi"] == {B + 1: "3", B + 2: "1"})
    check("(a) buoc 1 = doc lap", sorted((x["loai"], x["id"]) for x in o["buoc"][0]["nut"])
          == doc_lap_ke(F, [B + 1, B + 2]))
    check("(a) 3 buoc = tinh tay; hub MX trong bi_cat kem ma; moi nut <= nhanh; tong <= tran %s %s %s %s" % (
        nut(o, 1), nut(o, 2), nut(o, 3), hubs(o)), ok_chuan(o) and o["so_nut"] <= o["tham_so"]["tran"]
          and [x["ma"] for x in o["bi_cat"] if x["ly_do"] == "hub"] == ["TMA31"])
    may = [x for x in o["buoc"][1]["nut"] if x["loai"] == "equipment"]
    check("(a) buoc 2 may = doc lap (JOIN tay 'chua' tu tram PO cum quet), tu tram 11, chua / xuoi / thang, ma that",
          sorted(x["id"] for x in may) == doc_lap_may(F, [B + 1, B + 2]) == [B + 81, B + 82]
          and {(x["tu"], x["rel"], x["chieu"], x["do_chac"]) for x in may}
          == {(("work_station", B + 11), "chua", "xuoi", "thang")} and [x["ma"] for x in may] == ["TEQ81", "TEQ82"])
    o4 = ln.lan(F, run, cum=CUM, buoc=4)
    check("(a) buoc 4: tram 13 (toi qua hien tuong, PO khong quet) -> khong may 83, bi_cat tram_khong_quet; "
          "may khong bao gio la nguon", ("equipment", 83) not in nut(o4, 4)
          and [(x["buoc"], x["ids"]) for x in o4["bi_cat"] if x["ly_do"] == "tram_khong_quet"] == [(4, [B + 13])]
          and not any(x["tu"][0] == "equipment" for b in o4["buoc"] for x in b["nut"]))
    b1 = {(x["loai"], x["id"] - B): x for x in o["buoc"][0]["nut"]}
    check("(a) tram 11 n_rows 7 (cong 2 ngay), thang; nhan VT qua_po; ma that",
          (b1[("work_station", 11)]["n_rows"], b1[("work_station", 11)]["do_chac"], b1[("work_station", 11)]["ma"],
           b1[("nhan_vt", 51)]["do_chac"], b1[("nhan_vt", 51)]["ma"]) == (7, "thang", "TWO11", "qua_po", "TV51"))
    allv = [(x["loai"], x["id"]) for b in o["buoc"] for x in b["nut"]]
    check("(a) khong nut hub (PO / nhan VT 20k / 50k), khong line / model", not any(
        i >= B + 100000 or t in ln.THUOC_TINH_LOAI or i == MODEL for t, i in allv))
    tt = {(x["loai"], x["id"] - B if x["id"] else x["ma"], x["rel"]): (x["so_po_cum"], x["so_po_lan"])
          for x in o["thuoc_tinh"]}
    check("(a) thuoc tinh line / model / loi o line / ca / nha may co so dem %s" % tt, tt == {
        ("line", 61, "po_tren_line"): (2, 3), ("material", 71, "po_lam_model"): (2, 3),
        ("line", 61, "po_co_loi"): (1, 1), ("ca", "1", None): (1, 1), ("ca", "2", None): (1, 2),
        ("factory", F, None): (2, 3)}
          and tt[("line", 61, "po_tren_line")][1] == doc_lap_line(F, [B + 1, B + 2, B + 3]))
    # Ranh nhanh N / N+1 tren SQL that
    o6, o5 = (ln.lan(F, run, po_ids=[B + 1], nhanh=nh, buoc=2) for nh in (6, 5))
    check("(a) ranh nhanh 6 mo PO 1 (6 canh) / 5 -> PO 1 hub",
          ("po", B + 1) not in hubs(o6) and len(o6["buoc"][0]["nut"]) == 5 and hubs(o5) == [("po", B + 1)])
    o = ln.lan(F, run, cum=CUM, tran=5)
    # Tram 11 o buoc 2 tu PO 3: 4 canh moi khong phai may (hien tuong, PO 1 qua 2 rel, PO 2) + may 81, 82 (khong dem,
    # H25 c) -> nhanh 4 mo het; nhanh 3 -> tram 11 hub, khong PO / hien tuong nhung VAN ra may 81 / 82
    o4, o3 = (ln.lan(F, run, po_ids=[B + 3], nhanh=nh, buoc=2) for nh in (4, 3))
    check("(a) ranh tram: nhanh 4 mo het + may; nhanh 3 -> tram 11 hub, chi ra may 81 / 82 %s %s %s" % (
        nut(o4, 2), nut(o3, 2), hubs(o3)), ("work_station", B + 11) not in hubs(o4)
          and [x for x in nut(o4, 2) if x[0] == "equipment"] == [("equipment", 81), ("equipment", 82)]
          and ("symptom", 21) in nut(o4, 2) and hubs(o3) == [("work_station", B + 11)]
          and sorted((x["loai"], x["id"] - B) for x in o3["buoc"][1]["nut"] if x["tu"] == ("work_station", B + 11))
          == [("equipment", 81), ("equipment", 82)])
    o = ln.lan(F, run, cum=CUM, tran=5)
    check("(a) tran 5 -> 5 nut, bi_cat tran + het_tran", o["so_nut"] == 5
          and [x["ly_do"] for x in o["bi_cat"]] == ["tran", "het_tran"])
    # Id trung FAC01 / DJVN1
    o = ln.lan(J, run, po_ids=[B + 1])
    check("(a) DJVN PO 1: chi tram 13 ma DJVN, thuoc tinh DJVN %s" % o["buoc"][0]["nut"],
          [(x["loai"], x["id"] - B, x["ma"]) for x in o["buoc"][0]["nut"]] == [("work_station", 13, "DWO13")]
          and o["nut_dau"]["po"][0]["ma"] == "DPO1"
          and {(x["loai"], x["rel"]): x["so_po_cum"] for x in o["thuoc_tinh"]}
          == {("line", "po_tren_line"): 1, ("ca", None): 1, ("factory", None): 1})
    check("(a) DJVN PO 1 buoc 2: may 81 tram 13 DJVN (ma DJVN) = doc lap, khong may FAC01 %s" % nut(o, 2),
          [(x["loai"], x["id"] - B, x["ma"]) for x in o["buoc"][1]["nut"]] == [("equipment", 81, "DEQ81")]
          and doc_lap_may(J, [B + 1]) == [B + 81])
    o = ln.lan(J, run, cum=CUM)
    check("(a) cum DJVN cung line id: chi PO 3 DJVN = doc lap", [x["id"] for x in o["nut_dau"]["po"]] == [B + 3]
          == doc_lap_cum(J))
    o = ln.lan(F, run, po_ids=[B + 9])
    check("(a) PO chi o DJVN hoi tu FAC01 -> khong_co_nut_dau, khong nhac DJVN",
          o["trang_thai"] == "khong_co_nut_dau" and o["nut_dau"]["khong_co_po"] == [B + 9] and J not in str(o))
    o = ln.lan(F, run, cum=dict(CUM, line_id=B + 99))
    check("(a) cum 0 PO -> khong_co_nut_dau", o["trang_thai"] == "khong_co_nut_dau" and o["buoc"] == [])
    o = ln.lan(F, run, cum=dict(CUM, symptom_id=B + 21))
    check("(a) cum loc hien tuong -> PO 1", [x["id"] for x in o["nut_dau"]["po"]] == [B + 1])
    # Nut nhan doi trong kho (kg_node / kg_tt_node khong UNIQUE): ket qua khong duoc nhan dong / doi so dem
    truoc = ln.lan(F, run, cum=CUM)
    q("INSERT INTO core_tms.kg_node SELECT * FROM core_tms.kg_node WHERE node_id IN (%d, %d, %d); "
      "INSERT INTO core_tms.kg_tt_node SELECT * FROM core_tms.kg_tt_node WHERE node_id = %d"
      % (B + 1, B + 11, MX, B + 51))
    try:
        check("(a) nut nhan doi -> ket qua y het", ln.lan(F, run, cum=CUM) == truoc)
    finally:
        for t in ("kg_node", "kg_tt_node"):
            q("DELETE FROM core_tms.%s a USING core_tms.%s b WHERE a.ctid > b.ctid AND a.node_type = b.node_type "
              "AND a.node_id = b.node_id AND a.node_id >= %d" % (t, t, B))
    # Chuoi doc qua $n
    ne = q("SELECT (SELECT count(*) FROM core.kg_edge) || '|' || (SELECT count(*) FROM core.kg_tt_edge)")
    for m in ("X'; DROP TABLE core_tms.kg_edge; --", "$1", "a\\'b", " TL1", "TL​1", "모델", "A" * 100):
        try:
            o = ln.lan(F, run, label_nos=[m])
            ok = o["trang_thai"] == "khong_co_nut_dau" and o["nut_dau"]["nhan_khong_noi"] == [m]
        except Exception as e:  # noqa: BLE001
            print("     (%r: %s: %s)" % (m[:30], type(e).__name__, e))
            ok = False
        check("(a) ma doc %r qua $n: 0 khop, khong loi SQL" % (m[:30],), ok)
    check("(a) kho con nguyen sau chuoi doc",
          q("SELECT (SELECT count(*) FROM core.kg_edge) || '|' || (SELECT count(*) FROM core.kg_tt_edge)") == ne)


def dot_bien():
    goc_buoc, goc_cum, goc_tach = ln.sql_buoc, ln.sql_po_cum_loi, ln._tach
    goc_di, goc_lb, goc_dc = ln.DI_TIEP, ln.LOAI_BIEN, ln.DO_CHAC

    def thay(ten, f, a, b):
        def moi(*x, **kw):
            s = f(*x, **kw)
            if a not in s:
                raise AssertionError("khong tim thay chuoi dot bien %r trong %s" % (a, ten))
            return s.replace(a, b)
        setattr(ln, ten, moi)

    try:
        thay("sql_buoc", goc_buoc, "WHERE e.factory = $1::text AND", "WHERE $1::text IS NOT NULL AND")
        o = ln.lan(F, run, cum=CUM)
        check("(b) dot bien bo loc nha may o canh -> lech tinh tay (bat) %s" % nut(o, 1), not ok_chuan(o))
        ln.sql_buoc = goc_buoc
        thay("sql_po_cum_loi", goc_cum, "f.po_factory_code = $1::text AND ", "")
        o = ln.lan(F, run, cum=CUM)
        check("(b) dot bien bo po_factory_code o cum -> PO nha may kia lot vao (bat)",
              [x["id"] for x in o["nut_dau"]["po"]] != [B + 1, B + 2] or o["nut_dau"]["khong_co_po"])
        ln.sql_po_cum_loi = goc_cum
        thay("sql_buoc", goc_buoc, "PARTITION BY g.nt, g.ni, ", "PARTITION BY g.nt, g.ni, g.oi, ")
        dong_moi_nguon.dem = {}
        o = ln.lan(F, dong_moi_nguon, cum=CUM)
        check("(b) dot bien bo tran nhanh -> SQL keo het canh hub (bat) %d" % max(dong_moi_nguon.dem.values()),
              max(dong_moi_nguon.dem.values()) > ln.NHANH_MAC_DINH + 1)
        ln.sql_buoc = goc_buoc
        ln._tach = lambda rows, nh: goc_tach(rows, nh + 1)
        o = ln.lan(F, run, cum=CUM, nhanh=2)
        check("(b) dot bien nhanh + 1 -> nut > nhanh canh moi (bat)", nhanh_max(o) > 2)
        ln._tach = goc_tach
        ln.DI_TIEP = goc_di + ((ln.DM, "po", "po_tren_line", "line", "xuoi"),
                               (ln.DM, "po", "po_tren_line", "line", "nguoc"))
        ln.LOAI_BIEN = goc_lb + ("line",)
        ln.DO_CHAC = dict(goc_dc, po_tren_line="thang")
        o = ln.lan(F, run, cum=CUM)
        check("(b) dot bien cho line di tiep -> line thanh nut (bat)", not ok_chuan(o)
              and any(x["loai"] == "line" for b in o["buoc"] for x in b["nut"]))
        # May tu line thay vi tu tram -> may 83 (tram PO khong qua) lot vao
        chua_may = (ln.DM, "work_station", bc.KG_TREE_REL, "equipment", "xuoi")
        ln.DI_TIEP = tuple(x for x in goc_di if x != chua_may) + (
            (ln.DM, "po", "po_tren_line", "line", "xuoi"), (ln.DM, "line", "may_dung", "equipment", "xuoi"))
        ln.DO_CHAC = dict(goc_dc, po_tren_line="thang", may_dung="thang")
        o = ln.lan(F, run, cum=CUM)
        check("(b) dot bien may tu line -> may 83 / may khong tu tram (bat)", not ok_chuan(o) and any(
            x["loai"] == "equipment" and (x["id"] == B + 83 or x["tu"][0] != "work_station")
            for b in o["buoc"] for x in b["nut"]))
        ln.DI_TIEP, ln.LOAI_BIEN, ln.DO_CHAC = tuple(x for x in goc_di if x != chua_may), goc_lb, goc_dc
        o = ln.lan(F, run, cum=CUM)
        check("(b) dot bien bo luat tram -> may -> buoc 2 thieu may (bat)", not ok_chuan(o)
              and not any(x["loai"] == "equipment" for b in o["buoc"] for x in b["nut"]))
    finally:
        ln.sql_buoc, ln.sql_po_cum_loi, ln._tach = goc_buoc, goc_cum, goc_tach
        ln.DI_TIEP, ln.LOAI_BIEN, ln.DO_CHAC = goc_di, goc_lb, goc_dc
    check("(b) tra lai ham goc -> dung lai", ok_chuan(ln.lan(F, run, cum=CUM)))


def ca_hub_may():
    """H25 c tren SQL that: tram 13 DJVN (1 may 81) co 16 PO quet (> nhanh 10) -> hub: khong lan sang PO khac, van ra
    dung 1 may = doc lap. Dot bien bo ngoai le (MAY_NGOAI_HUB = None) -> 0 may (bat). Chay SAU cung (them canh)."""
    g = "generate_series(%d, %d) k" % (B + 300000, B + 300014)
    q("INSERT INTO %s.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, last_date, "
      "time_kind, shift) SELECT 'DJVN1', 'danh_muc', 'po', k, 'po_quet_tram', 'work_station', %d, 1, '2026-09-10', "
      "'2026-09-10', 'su_kien', '1' FROM %s" % (SCH[J], B + 13, g))
    o = ln.lan(J, run, po_ids=[B + 1], nhanh=10, buoc=2)
    check("(c) tram 13 DJVN hub (16 PO) -> buoc 2 chi may 81 (ma DJVN) = doc lap, khong PO khac %s %s" % (
        nut(o, 2), hubs(o)), hubs(o) == [("work_station", B + 13)]
          and [(x["loai"], x["id"] - B, x["ma"], x["rel"]) for x in o["buoc"][1]["nut"]]
          == [("equipment", 81, "DEQ81", "chua")] and doc_lap_may(J, [B + 1]) == [B + 81]
          and [x["so_canh_moi_toi_thieu"] for x in o["bi_cat"] if x["ly_do"] == "hub"] == [11])
    goc = ln.MAY_NGOAI_HUB
    try:
        ln.MAY_NGOAI_HUB = None
        o = ln.lan(J, run, po_ids=[B + 1], nhanh=10, buoc=2)
        check("(c) dot bien bo ngoai le hub cho may -> tram 13 hub ra 0 may (bat) %s" % nut(o, 2),
              hubs(o) == [("work_station", B + 13)] and nut(o, 2) == [])
    finally:
        ln.MAY_NGOAI_HUB = goc


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b10b3a_")
    saved = {k: os.environ.get(k) for k in SAVED}
    try:
        os.environ.pop(bc.READER_PW_ENV, None)
        os.environ.pop("DW_BUILD_LOCK_TIMEOUT", None)
        if not start_container(cname, check):
            return
        for db, fac in ((T, F), (D, J)):
            lr.psql("CREATE DATABASE %s" % db)
            load_fixture(cname, db, check)
            seed(db, fac)
        bc.build_db(T, F)
        bc.build_db(D, J)
        check("dung sun_core -> 0", bsc.main(["--dest", tmp]) == 0)
        seed_do_thi()
        q("ANALYZE")
        ca_chinh()
        dot_bien()
        ca_hub_may()
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


if docker_ok():
    docker_part()
else:
    print("BO QUA phan docker — khong co docker")
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
