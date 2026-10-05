# -*- coding: utf-8 -*-
"""B11a — hoi_sau: kiem dau vao, cham diem thuan (mau 0 / NULL / NaN, 29 sp / 4 ngay, thu tu xep), nhom lich_nhan_luc
luon co; phan SQL tren container tam: so tu / mau khop SQL doc lap, loc nha may / line / model / ngay / AUTO / scope,
walk co stop_types (nut 500 canh khong no, < 1 s), bang chung truy nguoc duoc, DJVN khong nguoi truc -> do phu 0%.

Chay:  python tests/test_hoi_sau.py   (tu thu muc Backend). Khong goi Groq / MES.
Container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do. Khong tao thu muc tam.
"""
import datetime as dt
import io
import logging
import math
import os
import re
import secrets
import sys
from decimal import Decimal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import hoi_sau as hs  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

import _fact_base as fb  # noqa: E402
from _fact_base import ENV_KEYS, IMAGE, docker_ok, restore_env, sh  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout)
fails = 0
n_checks = 0
D = dt.date
KY0, KY1 = D(2026, 6, 1), D(2026, 6, 7)


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def raises(fn, *a):
    try:
        fn(*a)
    except hs.HoiSauError:
        return True
    return False


def close(a, b, eps=1e-9):
    return a is not None and b is not None and abs(float(a) - float(b)) < eps


# ----------------------------------------------------------------------------- thuan
def pure():
    def no_run(sql, params):
        raise AssertionError("run khong duoc goi khi dau vao sai")

    ok = ("FAC01", "loi", 10, "M1", KY0, KY1)
    check("dau vao dung -> khong loi", not raises(hs.kiem, *ok))
    bad = [
        ("FAC01'; DROP TABLE x; --", "loi", 10, None, KY0, KY1),
        ("TMS", "loi", 10, None, KY0, KY1),
        ("FAC01", "oee", 10, None, KY0, KY1),
        ("FAC01", "loi", True, None, KY0, KY1),
        ("FAC01", "loi", "10", None, KY0, KY1),
        ("FAC01", "loi", 2 ** 63, None, KY0, KY1),
        ("FAC01", "loi", 10, "", KY0, KY1),
        ("FAC01", "loi", 10, "M\nX", KY0, KY1),
        ("FAC01", "loi", 10, "M" * 101, KY0, KY1),
        ("FAC01", "loi", 10, 5, KY0, KY1),
        ("FAC01", "loi", 10, None, "2026-06-01", KY1),
        ("FAC01", "loi", 10, None, dt.datetime(2026, 6, 1), KY1),
        ("FAC01", "loi", 10, None, None, KY1),
        ("FAC01", "loi", 10, None, KY0, None),
        ("FAC01", "loi", 10, None, KY1, KY0),
        ("FAC01", "loi", 10, None, D(2025, 1, 1), D(2026, 6, 1)),
    ]
    for b in bad:
        check("dau vao sai bi tu choi %r" % (b,), raises(hs.kiem, *b))
        check("phan_tich khong goi run khi %r" % (b,), raises(hs.phan_tich, *(b + (no_run,))))
    check("run khong goi duoc -> loi", raises(hs.phan_tich, *(ok + (None,))))
    check("ma model co dau gach / cham hop le", not raises(hs.kiem, "DJVN1", "dung", 3, "10106-MO0.A/2", KY0, KY0))
    # Vong 1 sua: model chi qua $n -> chi chan Cc / do dai; ma that NBSP dau giu nguyen
    check("ma model NBSP dau hop le", not raises(hs.kiem, "FAC01", "loi", 3, "\u00a0T66484C", KY0, KY0))
    check("ma model 100 ky tu hop le", not raises(hs.kiem, "FAC01", "loi", 3, "M" * 100, KY0, KY0))
    check("date_from sat date.min -> HoiSauError", raises(hs.phan_tich, "FAC01", "loi", 3, None, D(1, 1, 5),
                                                          D(1, 1, 6), no_run))
    w = hs.sql_walk("FAC01", [("line", 20)], KY0, KY1)
    check("walk co ORDER BY hang loai, k truoc LIMIT",
          "ORDER BY CASE split_part(k, ':', 1) WHEN 'symptom' THEN 0" in w
          and "ELSE 4 END, k LIMIT %d" % hs.WALK_NUT_TOI_DA in w)
    check("bang chung lay %d nut de biet bi cat" % (hs.WALK_NUT_TOI_DA + 1),
          "LIMIT %d" % (hs.WALK_NUT_TOI_DA + 1) in hs.sql_bang_chung("FAC01", [("line", 20)], KY0, KY1))

    # SQL khong chua gia tri nguoi dung: moi gia tri vao qua $n
    for s in (hs.sql_cham_diem("loi"), hs.sql_cham_diem("dung"), hs.sql_lich()):
        check("SQL co du $1..$6", all("$%d" % i in s for i in range(1, 7)))
        check("SQL khong chua ma nha may / ngay viet tay", "FAC01" not in s and "2026" not in s)
    check("chi_so la -> loi", raises(hs.sql_cham_diem, "x"))
    check("stop_types mac dinh", hs.STOP_TYPES_MAC_DINH == ("factory", "plant", "team", "group", "line", "material"))
    check("nen 28 ngay", hs.nen_tu(KY0) == D(2026, 5, 4))

    # ty le: mau 0 / NULL / NaN / rong / am -> None, khong chia 0
    for m in (0, None, "", "NaN", Decimal("NaN"), float("nan"), float("inf"), -5, "abc"):
        check("ty_le mau %r -> None" % (m,), hs.ty_le(3, m) is None)
    check("ty_le tu NULL -> 0", hs.ty_le(None, 10) == 0.0)
    check("ty_le chuoi so", close(hs.ty_le("3", "12.5"), 0.24))
    check("29 sp 4 ngay -> thieu mau", not hs.du_mau(29, 4))
    check("29 sp 5 ngay -> thieu mau", not hs.du_mau(29, 5))
    check("30 sp 4 ngay -> thieu mau", not hs.du_mau(30, 4))
    check("30 sp 5 ngay -> du mau", hs.du_mau(30, 5))
    check("NaN sp -> thieu mau", not hs.du_mau(float("nan"), 9))

    # cham_diem: chi cong tu / mau roi chia; thu tu: du mau truoc, chenh lon truoc, mau 0 cuoi
    rows = [("mau", None, None, "t", "60", "6", "60"), ("mau", None, None, "f", "100", "10", "100"),
            ("tu", "symptom", "S1", "t", "6", "3", None), ("tu", "symptom", "S1", "f", "2", "1", None),
            ("tu", "symptom", "S2", "t", "1", "1", None), ("tu", "symptom", "S2", "f", "5", "2", None),
            ("tu", "part_material", "P1", "t", "2.5", "1", None)]
    m, ds, n = hs.cham_diem(rows)
    check("cham_diem: 3 nghi pham", n == 3 and [x["ma"] for x in ds] == ["S1", "P1", "S2"])
    s1 = ds[0]
    check("S1 ty le ky 0.1 nen 0.02 chenh 0.08 he so 5",
          close(s1["ty_le_ky"], 0.1) and close(s1["ty_le_nen"], 0.02) and close(s1["chenh_lech"], 0.08)
          and close(s1["he_so"], 5))
    check("P1 nen 0 -> he so None, chenh = ty le ky", ds[1]["he_so"] is None and close(ds[1]["chenh_lech"], 2.5 / 60))
    check("du mau", m["du_mau"] and s1["du_mau"])
    # 29 sp / 4 ngay o ky: van in so, co du_mau False
    m, ds, _n = hs.cham_diem([("mau", None, None, "t", "29", "4", "29"), ("mau", None, None, "f", "100", "10", "100"),
                              ("tu", "symptom", "S1", "t", "29", "2", None)])
    check("29 sp / 4 ngay: so van in, thieu mau", not m["du_mau"] and close(ds[0]["ty_le_ky"], 1.0)
          and ds[0]["so_ky"] == 29 and not ds[0]["du_mau"])
    # mau ky NaN, mau nen NULL -> khong van, ty le None, xep cuoi
    m, ds, _n = hs.cham_diem([("mau", None, None, "t", "NaN", "3", "NaN"), ("tu", "symptom", "S9", "t", "4", "1", None),
                              ("tu", "symptom", None, "f", "1", "1", None)])
    check("mau NaN / thieu nen -> ty le None", all(x["ty_le_ky"] is None and x["chenh_lech"] is None for x in ds))
    check("ma NULL van la mot nghi pham (khong giau)", any(x["ma"] is None for x in ds))
    # xep: thieu mau xuong duoi du chenh lon hon (ham khoa thuan)
    a = {"du_mau": True, "chenh_lech": 0.01, "so_ky": 1, "loai": "symptom", "ma": "A"}
    b = {"du_mau": False, "chenh_lech": 0.9, "so_ky": 9, "loai": "symptom", "ma": "B"}
    c = {"du_mau": True, "chenh_lech": None, "so_ky": 9, "loai": "symptom", "ma": "C"}
    check("xep: du mau truoc, None cuoi nhom", [x["ma"] for x in sorted([b, c, a], key=hs._khoa_xep)] == ["A", "C", "B"])

    # tong_lich: khong nguoi truc -> do phu 0; khong san luong -> None (khong chia 0)
    r = [("2026-06-01", "t", "600", "D001001", "60", "2", "3", "", "", "10"),
         ("2026-06-02", "f", "", "", "", "0", "0", "", "", "5"),
         ("2026-05-31", "t", "500", "D001001", "0", "1", "1", "", "", "0")]
    lt = hs.tong_lich(r, KY0)
    check("lich: 2 ngay ky, ngay khong lich 02/06", len(lt["ngay"]) == 2 and lt["ky"]["ngay_khong_lich"] == [D(2026, 6, 2)])
    check("lich: do phu 0 khi khong truc", lt["ky"]["do_phu_nguoi_truc"] == 0.0)
    check("lich: nen khong san luong -> do phu None", lt["nen"]["do_phu_nguoi_truc"] is None)
    check("lich: chenh phut tb ngay 600-500", close(lt["chenh"]["phut_tb_ngay_co_lich"], 100))

    # phan_tich voi run gia: nhom lich_nhan_luc luon co, ca khi khong nghi pham nao
    def fake(sql, params):
        fake.calls.append((sql, params))
        return []
    fake.calls = []
    out = hs.phan_tich("DJVN1", "dung", 7, None, KY0, KY1, fake)
    check("run gia: lich_nhan_luc co du ngay ky", out["lich_nhan_luc"]["loai"] == "lich_nhan_luc"
          and len(out["lich_nhan_luc"]["ngay"]) == 0 and out["nghi_pham"] == [])
    check("run gia: tham so $n dung thu tu", fake.calls[0][1] == ["DJVN1", 7, None, KY0, KY1, D(2026, 5, 4)])
    check("run gia: khong nghi pham -> khong goi walk", len(fake.calls) == 2)

    # B11b2: model chi co ban DELETED (sql_model_nut tra rong) -> walk chi tu line va PHAI ghi chu, khong im lang
    fake.calls = []
    out = hs.phan_tich("FAC01", "loi", 10, "T66484C", KY0, KY1, fake)
    check("model chi DELETED: nut_dau chi line:10 (%s)" % out["walk"]["nut_dau"], out["walk"]["nut_dau"] == ["line:10"])
    check("model chi DELETED: co ghi chu 'khong co nut dang dung'",
          any("khong co nut dang dung" in g and "T66484C" in g for g in out["ghi_chu"]))
    out = hs.phan_tich("FAC01", "loi", 10, None, KY0, KY1, fake)
    check("khong loc model: khong ghi chu nut model", not any("khong co nut dang dung" in g for g in out["ghi_chu"]))


# ----------------------------------------------------------------------------- SQL
DDL = """
CREATE SCHEMA core;
CREATE TABLE core.facts_daily_output (factory text, date date, shift text, line_id bigint, line_code text,
  model_code text, rows bigint, qty numeric);
CREATE TABLE core.facts_daily_defect (factory text, date date, level text, input_type text, line_id bigint,
  line_code text, model_code text, symptom_code text, part_material_code text, rows bigint, qty numeric,
  scrap_qty numeric);
CREATE TABLE core.facts_daily_loss (factory text, date date, scope text, is_valid boolean, productivity text,
  line_id bigint, line_code text, workstation_code text, equipment_code text, rows bigint, minutes numeric);
CREATE TABLE core.facts_daily_line_oee (factory text, line_id bigint, line_code text, date date, work_minutes numeric,
  line_loss_minutes numeric, out_qty numeric, defect_qty_manual numeric, fixed_shifts bigint, overlap boolean,
  night_scan_no_calendar boolean);
CREATE TABLE core.fact_work_calendar (factory text, src_id bigint, date date, shift text, calendar_type text,
  process_id bigint, process_code text, line_id bigint, line_code text, start_time time, end_time time,
  start_at timestamp, end_at timestamp, minutes numeric, rest_minutes numeric, over_minutes numeric, is_valid boolean,
  invalid_reason text, state text, fixed_start_at timestamp, fixed_end_at timestamp, fixed_minutes numeric,
  fixed_rest_minutes numeric, fix_rule text, excluded boolean, fixed_is_valid boolean);
CREATE TABLE core.fact_line_workforce (factory text, line_id bigint, line_code text, date date, headcount bigint,
  src_rows bigint, shifts text);
CREATE TABLE core.kg_node (factory text, layer text, node_type text, node_id bigint, code text, name text,
  state text);
CREATE TABLE core.kg_edge (factory text, layer text, src_type text, src_id bigint, rel text, dst_type text,
  dst_id bigint, n_rows bigint, first_date date, last_date date, time_kind text, bom_level int, shift text,
  shift_defaulted boolean, level text);
CREATE INDEX ON core.kg_edge (factory, src_type, src_id);
CREATE INDEX ON core.kg_edge (factory, dst_type, dst_id);
"""


def days(d0, n):
    return [d0 + dt.timedelta(days=i) for i in range(n)]


def seed():
    q = []

    def out(f, d, line, model, qty):
        q.append("INSERT INTO core.facts_daily_output VALUES ('%s', '%s', 'D001001', %d, 'L%d', %s, 1, %s)"
                 % (f, d, line, line, "NULL" if model is None else "'%s'" % model, qty))

    def dfx(f, d, level, it, line, model, sym, part, qty):
        q.append("INSERT INTO core.facts_daily_defect VALUES ('%s', '%s', '%s', %s, %d, 'L%d', %s, %s, %s, 1, %s, 0)"
                 % (f, d, level, "NULL" if it is None else "'%s'" % it, line, line,
                    "NULL" if model is None else "'%s'" % model, "NULL" if sym is None else "'%s'" % sym,
                    "NULL" if part is None else "'%s'" % part, qty))

    def loss(f, d, scope, valid, prod, line, ws, eq, mins):
        q.append("INSERT INTO core.facts_daily_loss VALUES ('%s', '%s', '%s', %s, '%s', %d, 'L%d', '%s', '%s', 1, %s)"
                 % (f, d, scope, valid, prod, line, line, ws, eq, mins))

    def oee(f, line, d, wm, oq):
        q.append("INSERT INTO core.facts_daily_line_oee VALUES ('%s', %d, 'L%d', '%s', %s, 0, %s, 0, 0, false, false)"
                 % (f, line, line, d, wm, oq))

    def cal(f, d, shift, proc, line, mins, over, excluded=False, valid=True):
        cal.n += 1
        q.append("INSERT INTO core.fact_work_calendar (factory, src_id, date, shift, process_id, line_id, minutes, "
                 "over_minutes, is_valid, excluded, fixed_minutes, fixed_is_valid) VALUES ('%s', %d, '%s', '%s', %d, "
                 "%d, %s, %s, %s, %s, %s, %s)" % (f, cal.n, d, shift, proc, line, mins, over, valid, excluded, mins,
                                                 valid and not excluded))
    cal.n = 0

    def node(f, t, i, code):
        q.append("INSERT INTO core.kg_node VALUES ('%s', 'danh_muc', '%s', %d, %s, NULL, 'RUNNING')"
                 % (f, t, i, "NULL" if code is None else "'%s'" % code))

    def edge(f, st, si, rel, dt_, di, d0=None, d1=None, n=1):
        q.append("INSERT INTO core.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, "
                 "last_date) VALUES ('%s', 'danh_muc', '%s', %d, '%s', '%s', %d, %d, %s, %s)"
                 % (f, st, si, rel, dt_, di, n, "NULL" if d0 is None else "'%s'" % d0,
                    "NULL" if d1 is None else "'%s'" % d1))

    ky = days(KY0, 6)                      # 01..06/06 co san xuat, 07/06 khong
    nen = days(D(2026, 5, 10), 10)         # 10 ngay trong nen 04/05..31/05
    for d in ky:
        out("FAC01", d, 10, "M1", 10)
        oee("FAC01", 10, d, 600, 10)
        cal("FAC01", d, "D001001", 100, 10, 480, 60)
        cal("FAC01", d, "D001001", 101, 10, 480, 30)
        out("DJVN1", d, 10, "M1", 7)       # DJVN cung id line: phai tach theo factory
        oee("DJVN1", 10, d, 500, 7)
    cal("FAC01", D(2026, 6, 2), "D001002", 100, 10, 300, 15)
    cal("FAC01", D(2026, 6, 7), "D001001", 100, 10, 480, 0, excluded=True)  # doan bi loai -> 07/06 van khong lich
    for d in nen:
        out("FAC01", d, 10, "M1", 10)
        oee("FAC01", 10, d, 500, 10)
        cal("FAC01", d, "D001001", 100, 10, 420, 0)
    out("FAC01", KY0, 10, "M2", 1000)      # model khac: chi tinh khi khong loc model
    out("FAC01", D(2026, 5, 3), 10, "M1", 999)   # ngoai nen
    out("FAC01", D(2026, 6, 8), 10, "M1", 999)   # ngoai ky
    out("FAC01", KY0, 11, "M1", 999)       # line khac
    # loi
    dfx("FAC01", D(2026, 6, 2), "product", "MANUAL", 10, "M1", "S1", None, 4)
    dfx("FAC01", D(2026, 6, 3), "product", "MANUAL", 10, "M1", "S1", None, 2)
    dfx("FAC01", D(2026, 5, 12), "product", "MANUAL", 10, "M1", "S1", None, 2)
    dfx("FAC01", D(2026, 6, 4), "product", "MANUAL", 10, "M1", "S2", None, 1)
    dfx("FAC01", D(2026, 5, 15), "product", "MANUAL", 10, "M1", "S2", None, 5)
    # part that luon input_type NULL (sun_core 05/10) -> khong duoc loc MANUAL o part
    dfx("FAC01", D(2026, 6, 3), "part", None, 10, "M1", None, "P1", 2.5)
    # part khong ghi model: bi loai khi loc model -> dem vao ghi chu (ky 1 dong, nen 2 dong; DJVN khong tinh)
    dfx("FAC01", D(2026, 6, 3), "part", None, 10, None, None, "P9", 1.5)
    dfx("FAC01", D(2026, 5, 20), "part", None, 10, None, None, "P9", 4)
    dfx("FAC01", D(2026, 5, 21), "part", None, 10, None, None, "P9", 1)
    dfx("DJVN1", D(2026, 6, 3), "part", None, 10, None, None, "P9", 9)
    dfx("FAC01", D(2026, 6, 2), "product", "AUTO", 10, "M1", "S1", None, 100)   # AUTO: khong tinh
    dfx("FAC01", D(2026, 6, 2), "product", "MANUAL", 11, "M1", "S1", None, 100)  # line khac
    dfx("FAC01", D(2026, 6, 2), "product", "MANUAL", 10, "M2", "S1", None, 50)   # model khac
    dfx("FAC01", D(2026, 6, 8), "product", "MANUAL", 10, "M1", "S1", None, 100)  # ngoai ky
    dfx("DJVN1", D(2026, 6, 2), "product", "MANUAL", 10, "M1", "S1", None, 70)   # nha may khac
    # dung
    loss("FAC01", D(2026, 6, 2), "production", "true", "Y", 10, "W1", "E1", 60)
    loss("FAC01", D(2026, 5, 20), "production", "true", "Y", 10, "W1", "E1", 30)
    loss("FAC01", D(2026, 6, 2), "machine", "true", "Y", 10, "W1", "E1", 999)
    loss("FAC01", D(2026, 6, 2), "production", "false", "Y", 10, "W1", "E1", 999)
    loss("FAC01", D(2026, 6, 2), "production", "true", "N", 10, "W1", "E1", 999)
    # nguoi truc: chi TMS, 2 ngay ky
    q.append("INSERT INTO core.fact_line_workforce VALUES ('FAC01', 10, 'L10', '2026-06-01', 5, 5, 'D001004'), "
             "('FAC01', 10, 'L10', '2026-06-02', 7, 7, 'D001004,D001005')")
    # 29 sp / 4 ngay (line 30) + line 31 co loi khong san luong + line 32 san luong NaN
    for i, d in enumerate(days(KY0, 4)):
        out("FAC01", d, 30, "M3", 8 if i < 3 else 5)
    for d in nen:
        out("FAC01", d, 30, "M3", 10)
    dfx("FAC01", D(2026, 6, 2), "product", "MANUAL", 30, "M3", "S1", None, 3)
    dfx("FAC01", D(2026, 6, 2), "product", "MANUAL", 31, "M3", "S1", None, 3)
    out("FAC01", D(2026, 6, 2), 32, "M3", "'NaN'")
    dfx("FAC01", D(2026, 6, 2), "product", "MANUAL", 32, "M3", "S1", None, 3)
    # graph
    for f in ("FAC01", "DJVN1"):
        node(f, "line", 10, "L10")
    node("FAC01", "process", 100, "P100")
    node("FAC01", "work_station", 200, "W1")
    node("FAC01", "symptom", 300, "S1")
    node("FAC01", "symptom", 301, "S2")
    node("FAC01", "material", 400, "M1")
    node("FAC01", "material", 401, "P1")
    node("FAC01", "equipment", 500, "E1")
    node("DJVN1", "symptom", 300, "S1")
    edge("FAC01", "line", 10, "chua", "process", 100)
    edge("FAC01", "process", 100, "chua", "work_station", 200)
    edge("FAC01", "work_station", 200, "loi_hien_tuong", "symptom", 300, D(2026, 6, 2), D(2026, 6, 2), 2)
    edge("FAC01", "work_station", 200, "loi_hien_tuong", "symptom", 301, D(2026, 5, 15), D(2026, 5, 15))  # ngoai ky
    edge("FAC01", "work_station", 200, "loi_linh_kien", "material", 401, D(2026, 6, 3), D(2026, 6, 3))
    edge("FAC01", "line", 10, "may_dung", "equipment", 500, D(2026, 6, 2), D(2026, 6, 2))
    edge("DJVN1", "line", 10, "chua", "symptom", 300)  # canh DJVN cung id: khong duoc lot sang TMS
    # nut trung tam: line 20 -> 500 vat tu -> moi vat tu mot NCC
    vals = []
    for i in range(500):
        vals.append("('FAC01', 'danh_muc', 'line', 20, 'line_nhan_vat_tu', 'material', %d, 1, '2026-06-02', "
                    "'2026-06-02')" % (1000 + i))
        vals.append("('FAC01', 'danh_muc', 'partner', %d, 'ncc_giao_vat_tu', 'material', %d, 1, '2026-06-02', "
                    "'2026-06-02')" % (5000 + i, 1000 + i))
    q.append("INSERT INTO core.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, "
             "last_date) VALUES " + ", ".join(vals))
    lr.psql(DDL + ";\n".join(q) + ";\nANALYZE;", "sun_dw")


def _lit(v):
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, dt.date):
        return lr._lit(v.isoformat())
    if isinstance(v, list):
        return "ARRAY[%s]::text[]" % ", ".join(_lit(x) for x in v) if v else "ARRAY[]::text[]"
    return lr._lit(str(v))


def run(sql, params):
    """Nhu driver that: $n la tham so (PREPARE / EXECUTE), khong noi chuoi vao SQL."""
    run.calls += 1
    stmt = "PREPARE p AS %s; EXECUTE p(%s)" % (sql, ", ".join(_lit(x) for x in params))
    return [tuple(ln.split("|")) for ln in lr.psql(stmt, "sun_dw")]


run.calls = 0


def one(sql):
    r = lr.psql(sql, "sun_dw")
    return float(r[0]) if r and r[0] != "" else None


def by(out, ma):
    # B11b1: loi tach hai bang (symptom / part_material) -> tim ca hai
    return next((x for x in out["nghi_pham"] + out.get("nghi_pham_linh_kien", []) if x["ma"] == ma), None)


def sql_part():
    seed()
    # --- loi, line 10 model M1
    o = hs.phan_tich("FAC01", "loi", 10, "M1", KY0, KY1, run)
    base = ("factory = 'FAC01' AND line_id = 10 AND model_code = 'M1'")
    mk = one("SELECT sum(qty) FROM core.facts_daily_output WHERE %s AND date BETWEEN '2026-06-01' AND '2026-06-07'" % base)
    mn = one("SELECT sum(qty) FROM core.facts_daily_output WHERE %s AND date BETWEEN '2026-05-04' AND '2026-05-31'" % base)
    check("mau so ky / nen khop SQL doc lap (60 / 100): %s" % o["mau_so"],
          mk == 60 and mn == 100 and o["mau_so"]["ky"]["so"] == mk and o["mau_so"]["nen"]["so"] == mn)
    check("du mau 6 ngay / 10 ngay", o["mau_so"]["du_mau"] and o["mau_so"]["ky"]["ngay"] == 6)
    for ma, lv, col in (("S1", "product", "symptom_code"), ("S2", "product", "symptom_code"),
                        ("P1", "part", "part_material_code")):
        it = " AND input_type = 'MANUAL'" if lv == "product" else ""
        tk = one("SELECT coalesce(sum(qty), 0) FROM core.facts_daily_defect WHERE %s AND level = '%s'%s "
                 "AND %s = '%s' AND date BETWEEN '2026-06-01' AND '2026-06-07'" % (base, lv, it, col, ma))
        tn = one("SELECT coalesce(sum(qty), 0) FROM core.facts_daily_defect WHERE %s AND level = '%s'%s "
                 "AND %s = '%s' AND date BETWEEN '2026-05-04' AND '2026-05-31'" % (base, lv, it, col, ma))
        x = by(o, ma)
        check("%s: so ky / nen khop SQL doc lap (%s / %s): %s" % (ma, tk, tn, x and (x["so_ky"], x["so_nen"])),
              x is not None and close(x["so_ky"], tk) and close(x["so_nen"], tn)
              and close(x["ty_le_ky"], tk / mk) and close(x["ty_le_nen"], tn / mn))
    check("S1 so 6 (AUTO / line / model / nha may / ngoai ky khong lot)", by(o, "S1")["so_ky"] == 6)
    check("B11b1 hai bang: nghi_pham S1 > S2, linh kien P1, tong rieng",
          [x["ma"] for x in o["nghi_pham"]] == ["S1", "S2"] and o["so_nghi_pham"] == 2
          and [x["ma"] for x in o["nghi_pham_linh_kien"]] == ["P1"] and o["so_nghi_pham_linh_kien"] == 1)
    check("loai dung", by(o, "P1")["loai"] == "part_material" and by(o, "S1")["loai"] == "symptom")
    s1 = by(o, "S1")
    bc_ = s1["bang_chung"]
    check("bang chung S1: nut symptom:300 toi duoc, canh loi_hien_tuong tu work_station:200: %s" % bc_["walk"],
          s1["id"] == [300] and bc_["walk"][0]["toi_tu_nut_dau"]
          and bc_["walk"][0]["canh"][0]["rel"] == "loi_hien_tuong"
          and bc_["walk"][0]["canh"][0]["dau_kia"] == "work_station:200")
    check("bang chung co bang nguon + khoa + ghi chu chuyen tram (B38c)",
          "facts_daily_defect" in bc_["tu_so"] and "facts_daily_output" in bc_["mau_so"]
          and bc_["khoa"]["line_id"] == 10 and bc_["khoa"]["ky"] == [KY0, KY1] and "TRAM" in bc_["ghi_chu"])
    s2 = by(o, "S2")
    check("S2: canh chi o nen -> khong toi trong ky, van co trong bang (khong bo): %s" % s2["bang_chung"]["walk"],
          s2["id"] == [301] and s2["bang_chung"]["walk"][0]["toi_tu_nut_dau"] is False
          and s2["bang_chung"]["walk"][0]["canh"] == [])
    check("P1: material:401 qua loi_linh_kien", by(o, "P1")["bang_chung"]["walk"][0]["canh"][0]["rel"] == "loi_linh_kien")
    check("walk: nut dau line:10 + material:400", o["walk"]["nut_dau"] == ["line:10", "material:400"])
    # khong loc model -> M2 vao mau so va tu so
    o2 = hs.phan_tich("FAC01", "loi", 10, None, KY0, KY1, run)
    check("khong model: mau 1060, S1 56", o2["mau_so"]["ky"]["so"] == 1060 and by(o2, "S1")["so_ky"] == 56)

    # --- lich_nhan_luc
    lt = o["lich_nhan_luc"]
    ph = one("SELECT sum(work_minutes) FROM core.facts_daily_line_oee WHERE factory = 'FAC01' AND line_id = 10 AND "
             "date BETWEEN '2026-06-01' AND '2026-06-07'")
    check("lich: phut ke hoach ky khop SQL doc lap 3600: %s" % lt["ky"]["phut_ke_hoach"], lt["ky"]["phut_ke_hoach"] == ph == 3600)
    check("lich: 7 ngay ky, 07/06 khong lich (doan excluded khong tinh)",
          len(lt["ngay"]) == 7 and lt["ky"]["ngay_khong_lich"] == [D(2026, 6, 7)] and lt["ky"]["ngay_co_lich"] == 6)
    d2 = lt["ngay"][1]
    check("lich 02/06: ca D001001,D001002, tang ca max theo process 75, 2 cong doan: %s" % d2,
          d2["ca"] == "D001001,D001002" and d2["tang_ca"] == 75 and d2["so_cong_doan"] == 2 and d2["nguoi_truc"] == 7)
    check("lich: ca moi so nen = D001002", lt["chenh"]["ca_moi"] == ["D001002"])
    check("lich: nen 28 ngay, 10 co lich, phut tb 500", lt["nen"]["so_ngay"] == 28 and lt["nen"]["ngay_co_lich"] == 10
          and close(lt["nen"]["phut_tb_ngay_co_lich"], 500))
    check("lich: do phu TMS 20/60 (thap van in)", close(lt["ky"]["do_phu_nguoi_truc"], 1 / 3)
          and lt["ky"]["ngay_co_nguoi_truc"] == 2)
    check("lich: nen khong truc -> do phu 0", lt["nen"]["do_phu_nguoi_truc"] == 0.0)

    # --- DJVN: khong workforce -> do phu 0%, van co nhom
    oj = hs.phan_tich("DJVN1", "loi", 10, "M1", KY0, KY1, run)
    check("DJVN: S1 70 / 42 (khong lot TMS)", by(oj, "S1")["so_ky"] == 70 and oj["mau_so"]["ky"]["so"] == 42)
    check("DJVN: lich_nhan_luc co, do phu 0%", oj["lich_nhan_luc"]["ky"]["do_phu_nguoi_truc"] == 0.0
          and oj["lich_nhan_luc"]["ky"]["ngay_co_nguoi_truc"] == 0)
    check("DJVN: canh line->symptom cua DJVN, id 300", by(oj, "S1")["bang_chung"]["walk"][0]["canh"][0]["dau_kia"]
          == "line:10")

    # --- dung
    od = hs.phan_tich("FAC01", "dung", 10, "M1", KY0, KY1, run)
    e1, w1 = by(od, "E1"), by(od, "W1")
    check("dung: E1 / W1 60 phut ky, 30 nen (machine / invalid / N khong lot)",
          e1 and w1 and e1["so_ky"] == 60 and e1["so_nen"] == 30 and w1["so_ky"] == 60 and w1["loai"] == "work_station")
    check("dung: mau work_minutes 3600 / 5000, ty le 60/3600",
          od["mau_so"]["ky"]["so"] == 3600 and od["mau_so"]["nen"]["so"] == 5000 and close(e1["ty_le_ky"], 60 / 3600))
    check("dung: bang chung E1 may_dung tu line:10", e1["bang_chung"]["walk"][0]["canh"][0]["rel"] == "may_dung"
          and "scope='production'" in e1["bang_chung"]["tu_so"])
    check("dung: model khong vao khoa (bang dung khong co model)", e1["bang_chung"]["khoa"]["model_code"] is None)

    # --- 29 sp / 4 ngay; mau 0; NaN
    o3 = hs.phan_tich("FAC01", "loi", 30, "M3", KY0, KY1, run)
    check("29 sp / 4 ngay: thieu mau, so van in: %s" % o3["mau_so"]["ky"],
          o3["mau_so"]["ky"]["so"] == 29 and o3["mau_so"]["ky"]["ngay"] == 4 and not o3["mau_so"]["du_mau"]
          and by(o3, "S1")["so_ky"] == 3 and close(by(o3, "S1")["ty_le_ky"], 3 / 29) and not by(o3, "S1")["du_mau"])
    o4 = hs.phan_tich("FAC01", "loi", 31, "M3", KY0, KY1, run)
    check("mau 0: khong van, ty le None, so 3 van in", by(o4, "S1")["ty_le_ky"] is None and by(o4, "S1")["so_ky"] == 3)
    o5 = hs.phan_tich("FAC01", "loi", 32, "M3", KY0, KY1, run)
    check("mau NaN: ty le None", by(o5, "S1")["ty_le_ky"] is None and o5["mau_so"]["ky"]["so"] is None)
    check("lich line khong lich: 7 ngay khong lich", len(o5["lich_nhan_luc"]["ky"]["ngay_khong_lich"]) == 7)

    # --- nut trung tam 500 canh: material la stop -> khong lan sang NCC; < 1 s
    w = hs.sql_walk("FAC01", [("line", 20)], KY0, KY1)
    nodes = lr.psql(w, "sun_dw")
    check("hub: 501 nut (line + 500 vat tu), khong NCC: %d" % len(nodes),
          len(nodes) == 501 and not any(x.startswith("partner:") for x in nodes))
    w_all = hs.sql_walk("FAC01", [("line", 20)], KY0, KY1, stop_types=("factory",))
    check("doi chung: bo chan material -> lan sang 500 NCC", sum(x.startswith("partner:") for x in lr.psql(w_all, "sun_dw")) == 500)
    w_cap = hs.sql_walk("FAC01", [("line", 20)], KY0, KY1, toi_da=50)
    check("gioi han nut cat 50", len(lr.psql(w_cap, "sun_dw")) == 50)
    ex = "\n".join(lr.psql("EXPLAIN (ANALYZE, TIMING OFF) " + w, "sun_dw"))
    m = re.search(r"Execution Time: ([0-9.]+) ms", ex)
    check("hub walk < 1000 ms: %s" % (m and m.group(1)), m is not None and float(m.group(1)) < 1000.0)
    check("walk ms ghi trong ket qua", isinstance(o["walk"]["ms"], float) and not math.isnan(o["walk"]["ms"]))
    # Vong 1 sua: model chi chan Cc / do dai -> chuoi doc di toi DB nhung chi qua $n (khop 0 dong, bang con nguyen)
    od = hs.phan_tich("FAC01", "loi", 10, "M1'; DROP TABLE core.kg_edge; --", KY0, KY1, run)
    check("model doc qua $n: 0 san luong, 0 nghi pham", od["mau_so"]["ky"]["so"] is None and od["nghi_pham"] == [])
    check("bang kg_edge con nguyen", one("SELECT count(*) FROM core.kg_edge") == 1007)

    # dong part khong model bi loai khi loc model -> ghi chu dem tu du lieu (ky 1, nen 2; DJVN khong tinh)
    nk = one("SELECT count(*) FROM core.facts_daily_defect WHERE factory = 'FAC01' AND line_id = 10 AND level = 'part' "
             "AND model_code IS NULL AND date BETWEEN '2026-06-01' AND '2026-06-07'")
    nn = one("SELECT count(*) FROM core.facts_daily_defect WHERE factory = 'FAC01' AND line_id = 10 AND level = 'part' "
             "AND model_code IS NULL AND date BETWEEN '2026-05-04' AND '2026-05-31'")
    gb = [g for g in o["ghi_chu"] if "khong ghi model" in g]
    check("ghi chu part khong model: %d dong (ky %s / nen %s): %s" % (nk + nn, nk, nn, gb),
          nk == 1 and nn == 2 and len(gb) == 1 and gb[0].startswith("Loc model_code: 3 dong")
          and "ky 1 dong" in gb[0] and "nen 2 dong" in gb[0])
    check("khong model -> khong ghi chu part bi loai", not any("khong ghi model" in g for g in o2["ghi_chu"]))
    check("khong model: P9 (part khong model) vao bang", by(o2, "P9") is not None and by(o2, "P9")["so_ky"] == 1.5)

    # walk: so nut / bi cat that tren DB
    check("walk khong cat: so_nut > 0, bi_cat False: %s" % ((o["walk"]["so_nut"], o["walk"]["bi_cat"]),),
          isinstance(o["walk"]["so_nut"], int) and o["walk"]["so_nut"] > 0 and o["walk"]["bi_cat"] is False)
    goc = hs.WALK_NUT_TOI_DA
    try:
        # B11b1 (d): tap walk ky line 10 / M1 = symptom:300, work_station:200, equipment:500, material:400/401,
        # line:10, process:100. Cat 1 nut -> giu symptom:300 (hang 0), khong phai line:10 (dau bang chu cai)
        hs.WALK_NUT_TOI_DA = 1
        oc = hs.phan_tich("FAC01", "loi", 10, "M1", KY0, KY1, run)
        hs.WALK_NUT_TOI_DA = 4  # giu symptom, work_station, equipment, material:400 -> material:401 (P1) bi cat
        oc4 = hs.phan_tich("FAC01", "loi", 10, "M1", KY0, KY1, run)
        hs.WALK_NUT_TOI_DA = 5
        oc5 = hs.phan_tich("FAC01", "loi", 10, "M1", KY0, KY1, run)
    finally:
        hs.WALK_NUT_TOI_DA = goc
    s1c, p1c = by(oc, "S1")["bang_chung"], by(oc, "P1")["bang_chung"]
    check("walk cat o 1 nut: so_nut 1, bi_cat True: %s" % ((oc["walk"]["so_nut"], oc["walk"]["bi_cat"]),),
          oc["walk"]["so_nut"] == 1 and oc["walk"]["bi_cat"] is True)
    check("bi cat 1 nut: S1 (symptom, hang dau) van toi; P1 toi False kem 'co the do cat': %s / %s"
          % (s1c["walk"], p1c["walk"]),
          s1c["walk"][0]["toi_tu_nut_dau"] is True and "do cat" not in s1c["ghi_chu"]
          and p1c["walk"][0]["toi_tu_nut_dau"] is False and "co the do cat" in p1c["ghi_chu"]
          and any("bi cat" in g and "symptom > work_station > equipment > material" in g for g in oc["ghi_chu"]))
    check("bi cat 4 nut: material:400 giu (ma nho), material:401 (P1) cat: %s" % by(oc4, "P1")["bang_chung"]["walk"],
          by(oc4, "P1")["bang_chung"]["walk"][0]["toi_tu_nut_dau"] is False
          and by(oc4, "S1")["bang_chung"]["walk"][0]["toi_tu_nut_dau"] is True)
    check("bi cat 5 nut: P1 giu lai (line / process bi cat truoc)",
          by(oc5, "P1")["bang_chung"]["walk"][0]["toi_tu_nut_dau"] is True and oc5["walk"]["bi_cat"] is True)
    check("khong cat: ghi chu S2 khong noi 'do cat'", "do cat" not in by(o, "S2")["bang_chung"]["ghi_chu"])


def vong2_tester(cname):
    """B11a tester vong 2: driver that (asyncpg, $n bind that) voi chuoi doc; ORDER BY on dinh; bien 5000/5001 nut;
    ghi chu part khong model khop dem SQL doc lap (ca '' va ranh gioi ngay); '' + NULL cong don. Chay SAU sql_part
    (them du lieu rieng line 40/41/50, khong doi so cua cac ca truoc)."""
    import asyncio
    import asyncpg

    lr.psql("CREATE ROLE t_reader LOGIN PASSWORD 't_reader_pw'; GRANT USAGE ON SCHEMA core TO t_reader; "
            "GRANT SELECT ON ALL TABLES IN SCHEMA core TO t_reader; "
            "ALTER ROLE t_reader SET default_transaction_read_only = on", "sun_dw")
    ip = sh(["docker", "exec", cname, "hostname", "-i"]).stdout.strip().split()[0]
    loop = asyncio.new_event_loop()
    conn = loop.run_until_complete(asyncpg.connect(host=ip, port=5432, user="t_reader", password="t_reader_pw",
                                                   database="sun_dw", timeout=20))

    def run_ap(sql, params):
        run_ap.calls += 1
        return [tuple(r) for r in loop.run_until_complete(conn.fetch(sql, *params))]
    run_ap.calls = 0
    try:
        # --- A. driver that: ket qua M1 trung voi run PREPARE
        a = hs.phan_tich("FAC01", "loi", 10, "M1", KY0, KY1, run_ap)
        b = hs.phan_tich("FAC01", "loi", 10, "M1", KY0, KY1, run)
        check("asyncpg = PREPARE: nghi pham M1",
              [(x["loai"], x["ma"], x["so_ky"], x["so_nen"]) for x in a["nghi_pham"]]
              == [(x["loai"], x["ma"], x["so_ky"], x["so_nen"]) for x in b["nghi_pham"]] and a["nghi_pham"])
        check("asyncpg = PREPARE: walk so_nut / bi_cat / ghi chu",
              (a["walk"]["so_nut"], a["walk"]["bi_cat"], a["ghi_chu"]) == (b["walk"]["so_nut"], b["walk"]["bi_cat"],
                                                                          b["ghi_chu"]))
        doc = ["M1'; DROP TABLE core.kg_edge; --", "$1", "$3::text); DROP TABLE core.kg_node; --", "\\", "a\\'b",
               "M1\\", "%s%s%d", "' OR '1'='1", "모델", "Mẫu", " ", "​M1", "M1 ", " M1", " M1",
               "M" * 100, "'" * 100, "\\" * 100]
        ne0, nn0 = one("SELECT count(*) FROM core.kg_edge"), one("SELECT count(*) FROM core.kg_node")
        for m in doc:
            try:
                o = hs.phan_tich("FAC01", "loi", 10, m, KY0, KY1, run_ap)
                ok = o["model_code"] == m and o["nghi_pham"] == [] and o["mau_so"]["ky"]["so"] is None
            except Exception as e:  # noqa: BLE001
                print("     (model %r: %s: %s)" % (m, type(e).__name__, e))
                ok = False
            check("asyncpg: model doc %r qua $n, 0 khop, khong loi SQL" % (m[:40],), ok)
        check("asyncpg: kg_edge / kg_node con nguyen sau chuoi doc",
              ne0 == 1007 and one("SELECT count(*) FROM core.kg_edge") == ne0
              and one("SELECT count(*) FROM core.kg_node") == nn0)
        n0 = run_ap.calls
        for m in ("M1\x00", "\x00", "M\n1", "M\t1", "M\r", "\x7f", "M\x85", "\x1b[31m", "M" * 101, "", "\x9f"):
            check("Cc / do dai %r bi tu choi truoc SQL" % (m[:12],),
                  raises(hs.phan_tich, "FAC01", "loi", 10, m, KY0, KY1, run_ap))
        check("Cc: khong cau SQL nao chay", run_ap.calls == n0)
        # surrogate le: khong ma hoa duoc UTF-8 -> phai la HoiSauError, khong phai loi driver
        try:
            hs.phan_tich("FAC01", "loi", 10, "M\ud800", KY0, KY1, run_ap)
            sur = "khong loi"
        except hs.HoiSauError:
            sur = "HoiSauError"
        except Exception as e:  # noqa: BLE001
            sur = type(e).__name__
        print("     (thong tin) surrogate le '\\ud800': %s" % sur)

        # --- B. ORDER BY on dinh: cat 50 nut hub giong nhau duoi moi ke hoach, = 50 ma nho nhat
        w50 = hs.sql_walk("FAC01", [("line", 20)], KY0, KY1, toi_da=50)
        full = sorted(lr.psql(hs.sql_walk("FAC01", [("line", 20)], KY0, KY1, toi_da=100000), "sun_dw"))
        sets = []
        for pre in ("", "SET enable_hashagg = off; ", "SET enable_sort = off; SET enable_hashagg = off; ",
                    "SET work_mem = '64kB'; SET enable_indexscan = off; SET enable_bitmapscan = off; "):
            sets.append(lr.psql(pre + w50, "sun_dw"))
        # B11b1 (d): thu tu = (hang loai, ma) -> 50 nut material ma nho nhat, line:20 (hang khac) bi cat truoc
        hang = {t: i for i, t in enumerate(hs.LOAI_UU_TIEN)}
        full = sorted(full, key=lambda k: (hang.get(k.split(":", 1)[0], len(hang)), k))
        check("ORDER BY: cat 50 giong nhau duoi 4 ke hoach va = 50 nut dau theo (hang loai, ma)",
              all(s == sets[0] for s in sets) and sets[0] == full[:50] and len(full) == 501
              and "line:20" not in sets[0])

        # --- C. bien 5000 / 5001 nut that
        q = []
        for line, nm in ((40, 4999), (41, 5000)):
            q.append("INSERT INTO core.kg_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, "
                     "first_date, last_date) SELECT 'FAC01', 'danh_muc', 'line', %d, 'line_nhan_vat_tu', 'material', "
                     "g, 1, '2026-06-02', '2026-06-02' FROM generate_series(%d, %d) g"
                     % (line, line * 100000, line * 100000 + nm - 1))
            for d in days(KY0, 6) + days(D(2026, 5, 10), 10):
                q.append("INSERT INTO core.facts_daily_output VALUES ('FAC01', '%s', 'D001001', %d, 'L%d', 'MX', 1, 10)"
                         % (d, line, line))
            q.append("INSERT INTO core.facts_daily_defect VALUES ('FAC01', '2026-06-02', 'product', 'MANUAL', %d, "
                     "'L%d', 'MX', 'S1', NULL, 1, 3, 0)" % (line, line))
        lr.psql(";\n".join(q) + ";\nANALYZE;", "sun_dw")
        o40 = hs.phan_tich("FAC01", "loi", 40, None, KY0, KY1, run_ap)
        o41 = hs.phan_tich("FAC01", "loi", 41, None, KY0, KY1, run_ap)
        dem40 = len(lr.psql(hs.sql_walk("FAC01", [("line", 40)], KY0, KY1, toi_da=100000), "sun_dw"))
        dem41 = len(lr.psql(hs.sql_walk("FAC01", [("line", 41)], KY0, KY1, toi_da=100000), "sun_dw"))
        check("bien: dem doc lap 5000 / 5001 nut: %d / %d" % (dem40, dem41), dem40 == 5000 and dem41 == 5001)
        check("5000 nut: so_nut 5000, bi_cat False: %s" % ((o40["walk"]["so_nut"], o40["walk"]["bi_cat"]),),
              o40["walk"]["so_nut"] == 5000 and o40["walk"]["bi_cat"] is False)
        check("5000 nut: khong ghi chu 'bi cat'", not any("bi cat" in g for g in o40["ghi_chu"])
              and "do cat" not in by(o40, "S1")["bang_chung"]["ghi_chu"])
        check("5001 nut: so_nut 5000, bi_cat True: %s" % ((o41["walk"]["so_nut"], o41["walk"]["bi_cat"]),),
              o41["walk"]["so_nut"] == 5000 and o41["walk"]["bi_cat"] is True)
        check("5001 nut: S1 toi False + ghi chu 'co the do cat' (ca bang chung lan ket qua)",
              by(o41, "S1")["bang_chung"]["walk"][0]["toi_tu_nut_dau"] is False
              and "co the do cat" in by(o41, "S1")["bang_chung"]["ghi_chu"]
              and any("bi cat" in g for g in o41["ghi_chu"]))
        check("so nghi pham / so_ky khong doi khi bi cat", by(o41, "S1")["so_ky"] == by(o40, "S1")["so_ky"] == 3)

        # --- D. ghi chu part khong model: '' + NULL, ranh gioi ngay, khop dem SQL doc lap
        q = []
        for d, model, qty in (("2026-06-07", "''", 2), ("2026-06-08", "NULL", 50), ("2026-05-04", "''", 4),
                              ("2026-05-03", "NULL", 70)):
            q.append("INSERT INTO core.facts_daily_defect VALUES ('FAC01', '%s', 'part', NULL, 10, 'L10', %s, NULL, "
                     "'P9', 1, %s, 0)" % (d, model, qty))
        lr.psql(";\n".join(q), "sun_dw")
        o = hs.phan_tich("FAC01", "loi", 10, "M1", KY0, KY1, run_ap)
        base = ("FROM core.facts_daily_defect WHERE factory = 'FAC01' AND line_id = 10 AND level = 'part' "
                "AND (model_code IS NULL OR model_code = '') AND date BETWEEN ")
        nk, qk = one("SELECT count(*) " + base + "'2026-06-01' AND '2026-06-07'"), \
            one("SELECT sum(qty) " + base + "'2026-06-01' AND '2026-06-07'")
        nn, qn = one("SELECT count(*) " + base + "'2026-05-04' AND '2026-05-31'"), \
            one("SELECT sum(qty) " + base + "'2026-05-04' AND '2026-05-31'")
        gb = [g for g in o["ghi_chu"] if "khong ghi model" in g]
        mong = "Loc model_code: %d dong goc MES (sum rows) loi linh kien (level='part') khong ghi model bi loai " \
               "(ky %d dong / qty %g, nen %d dong / qty %g)" % (nk + nn, nk, qk, nn, qn)
        check("ghi chu khop dem doc lap (ky %s/%s, nen %s/%s): %s" % (nk, qk, nn, qn, gb),
              len(gb) == 1 and gb[0].startswith(mong) and nk == 2 and nn == 3)
        check("dong '' / NULL khong vao tu part_material khi loc model",
              by(o, "P9") is None)
        od = hs.phan_tich("FAC01", "dung", 10, "M1", KY0, KY1, run_ap)
        check("chi_so dung: khong ghi chu part", not any("khong ghi model" in g for g in od["ghi_chu"]))
        oj = hs.phan_tich("DJVN1", "loi", 10, "M1", KY0, KY1, run_ap)
        gj = [g for g in oj["ghi_chu"] if "khong ghi model" in g]
        check("DJVN: chi dem dong DJVN (1 dong ky qty 9): %s" % gj,
              len(gj) == 1 and gj[0].startswith("Loc model_code: 1 dong") and "ky 1 dong / qty 9" in gj[0])

        # --- E. '' va NULL ma symptom cong don (line 50)
        q = []
        for d in days(KY0, 6) + days(D(2026, 5, 10), 10):
            q.append("INSERT INTO core.facts_daily_output VALUES ('FAC01', '%s', 'D001001', 50, 'L50', 'MZ', 1, 10)" % d)
        for sym, qty in (("''", 2), ("NULL", 5), ("''", 1)):
            q.append("INSERT INTO core.facts_daily_defect VALUES ('FAC01', '2026-06-03', 'product', 'MANUAL', 50, "
                     "'L50', 'MZ', %s, NULL, 1, %s, 0)" % (sym, qty))
        lr.psql(";\n".join(q), "sun_dw")
        oe = hs.phan_tich("FAC01", "loi", 50, None, KY0, KY1, run_ap)
        sn = [x for x in oe["nghi_pham"] if x["loai"] == "symptom" and x["ma"] is None]
        check("'' + NULL symptom cong don: 1 dong so_ky 8: %s" % [(x["so_ky"],) for x in sn],
              len(sn) == 1 and sn[0]["so_ky"] == 8)

        # --- F. B11b1: dw_reader.hoi_sau tren driver that (role chi doc, cau noi thread, line_code -> id kg_node)
        b11b1_dw(ip)
        b11b1_tester2(ip)
    finally:
        loop.run_until_complete(conn.close())
        loop.close()


def b11b1_dw(ip):
    import asyncio
    from app.adapters import dw_reader

    lr.psql("INSERT INTO core.kg_node VALUES ('FAC01', 'to_chuc', 'line', 10, 'L10', 'Line 10', 'RUNNING'), "
            "('DJVN1', 'to_chuc', 'line', 10, 'L10', 'Line 10', 'RUNNING'), "
            "('FAC01', 'to_chuc', 'line', 60, 'LDUP', 'a', 'RUNNING'), "
            "('FAC01', 'to_chuc', 'line', 61, 'LDUP', 'b', 'DELETED'), "
            # hai ban song trung ma (RUNNING + HIDDEN) + mot ban DELETED -> van loi, danh sach chi ban song
            "('FAC01', 'to_chuc', 'line', 62, 'LSONG', 'a', 'RUNNING'), "
            "('FAC01', 'to_chuc', 'line', 63, 'LSONG', 'b', 'HIDDEN'), "
            "('FAC01', 'to_chuc', 'line', 64, 'LSONG', 'c', 'DELETED'), "
            # FAC01 13/19 line HIDDEN co facts -> HIDDEN / NULL phai giu
            "('FAC01', 'to_chuc', 'line', 65, 'LHID', 'a', 'HIDDEN'), "
            "('FAC01', 'to_chuc', 'line', 66, 'LNUL', 'a', NULL), "
            # chi con ban DELETED -> 0 nut (khong lay nut chet)
            "('FAC01', 'to_chuc', 'line', 67, 'LCHET', 'a', 'DELETED'), "
            # DJVN1 114 ma model: 3 id nho nhat DELETED, ban song nam sau -> walk phai xuat phat tu ban song
            "('FAC01', 'danh_muc', 'material', 410, 'MDEL', 'a', 'DELETED'), "
            "('FAC01', 'danh_muc', 'material', 411, 'MDEL', 'b', 'DELETED'), "
            "('FAC01', 'danh_muc', 'material', 412, 'MDEL', 'c', 'DELETED'), "
            "('FAC01', 'danh_muc', 'material', 413, 'MDEL', 'd', 'RUNNING'), "
            "('FAC01', 'danh_muc', 'material', 414, 'MDEL', 'e', NULL)", "sun_dw")
    keys = ("DW_READ_DSN", "DW_READER_PASSWORD", "DW_READ_TIMEOUT_S")
    saved = {k: os.environ.get(k) for k in keys}
    os.environ.update({"DW_READ_DSN": "postgresql://t_reader@%s:5432/sun_dw" % ip,
                       "DW_READER_PASSWORD": "t_reader_pw", "DW_READ_TIMEOUT_S": "10"})
    dw_reader._sem = None

    def goi(*a):
        async def _go():
            try:
                return await dw_reader.hoi_sau(*a)
            except dw_reader.DwUnavailable as e:
                return e
        return asyncio.run(_go())
    try:
        o = goi("FAC01", "loi", "L10", "M1", KY0, KY1)
        b = hs.phan_tich("FAC01", "loi", 10, "M1", KY0, KY1, run)
        ok = isinstance(o, dict)
        check("dw_reader.hoi_sau that: dict (%r)" % (o if not ok else "",), ok)
        if ok:
            k = ("loai", "ma", "so_ky", "so_nen", "id")
            check("dw_reader.hoi_sau = phan_tich(run PREPARE): ca hai bang, walk",
                  [[x[c] for c in k] for x in o["nghi_pham"]] == [[x[c] for c in k] for x in b["nghi_pham"]]
                  and [[x[c] for c in k] for x in o["nghi_pham_linh_kien"]]
                  == [[x[c] for c in k] for x in b["nghi_pham_linh_kien"]]
                  and o["walk"]["so_nut"] == b["walk"]["so_nut"] and o["line_id"] == 10 and o["line_code"] == "L10")
            check("dw_reader.hoi_sau that: lich_nhan_luc khop", o["lich_nhan_luc"]["ky"] == b["lich_nhan_luc"]["ky"])
        od = goi("DJVN1", "dung", "L10", None, KY0, KY1)
        check("dw_reader.hoi_sau that DJVN dung: mot bang", isinstance(od, dict) and "nghi_pham_linh_kien" not in od)
        e0 = goi("FAC01", "loi", "KHONG_CO", None, KY0, KY1)
        e2 = goi("FAC01", "loi", "LDUP", None, KY0, KY1)
        check("line 0 nut -> DwLineKhongRo []: %r" % (e0,), isinstance(e0, dw_reader.DwLineKhongRo) and e0.ids == [])
        # B11b1 vong sua 1: DJVN1 FC01 = 45 DELETED + 50 RUNNING -> phai ra ban RUNNING, khong tu choi
        check("line RUNNING + DELETED -> dung ban RUNNING 60: %r" % (e2 if not isinstance(e2, dict) else "",),
              isinstance(e2, dict) and e2["line_id"] == 60 and e2["line_code"] == "LDUP")
        es = goi("FAC01", "loi", "LSONG", None, KY0, KY1)
        check("hai ban song trung ma -> DwLineKhongRo [62, 63] (khong kem DELETED 64): %r" % (es,),
              isinstance(es, dw_reader.DwLineKhongRo) and es.ids == [62, 63])
        for ma, i in (("LHID", 65), ("LNUL", 66)):
            eh = goi("FAC01", "loi", ma, None, KY0, KY1)
            check("line %s (HIDDEN / NULL) giu -> id %d: %r" % (ma, i, eh if not isinstance(eh, dict) else ""),
                  isinstance(eh, dict) and eh["line_id"] == i)
        ec = goi("FAC01", "loi", "LCHET", None, KY0, KY1)
        check("line chi co ban DELETED -> DwLineKhongRo []: %r" % (ec,),
              isinstance(ec, dw_reader.DwLineKhongRo) and ec.ids == [])
        em = goi("FAC01", "loi", "L10", "MDEL", KY0, KY1)
        check("model 3 id nho nhat DELETED -> nut dau walk la ban song 413, 414: %r"
              % (em["walk"]["nut_dau"] if isinstance(em, dict) else em,),
              isinstance(em, dict) and em["walk"]["nut_dau"] == ["line:10", "material:413", "material:414"])
        # doi chung: bo dieu kien DELETED thi chinh du lieu nay bat duoc (ca tren khong xanh vo dieu kien)
        bo = " AND n.state IS DISTINCT FROM 'DELETED'"
        check("doi chung: cau line / model co dieu kien DELETED",
              bo in hs.sql_line_nut() and bo in hs.sql_model_nut())
        check("doi chung: bo DELETED -> LDUP ra [60, 61], MDEL ra [410, 411, 412]",
              [int(r[0]) for r in run(hs.sql_line_nut().replace(bo, ""), ["FAC01", "LDUP"])] == [60, 61]
              and [int(r[0]) for r in run(hs.sql_model_nut().replace(bo, ""), ["FAC01", "MDEL"])] == [410, 411, 412])
        check("dw_reader.hoi_sau that: tra du luot", dw_reader._sem[1]._value == dw_reader.DW_MAX_CONCURRENT)
    finally:
        dw_reader._sem = None
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def b11b1_tester2(ip):
    """B11b1 tester vong 2: pha bo loc DELETED cua sql_line_nut / sql_model_nut tren driver that. Id 900+ rieng."""
    import asyncio
    from app.adapters import dw_reader

    q = ["('FAC01', 'to_chuc', 'line', %d, 'LNHIEU', 'x', 'DELETED')" % i for i in range(900, 925)]
    q.append("('FAC01', 'to_chuc', 'line', 925, 'LNHIEU', 'song', 'RUNNING')")
    q += ["('FAC01', 'to_chuc', 'line', 926, 'LCHAI', 'a', 'DELETED')",
          "('FAC01', 'to_chuc', 'line', 927, 'LCHAI', 'b', NULL)",
          # cung ma: FAC01 song, DJVN1 chi DELETED -> DJVN1 khong muon nut FAC01
          "('FAC01', 'to_chuc', 'line', 928, 'LHAI', 'a', 'RUNNING')",
          "('DJVN1', 'to_chuc', 'line', 929, 'LHAI', 'a', 'DELETED')",
          # chu thuong / co khoang trang: kho that chi co 'DELETED' hoa -> giu dung chuoi
          "('FAC01', 'to_chuc', 'line', 930, 'LTHUONG', 'a', 'deleted')",
          # model chi co ban DELETED
          "('FAC01', 'danh_muc', 'material', 931, 'MCHET', 'a', 'DELETED')",
          "('FAC01', 'danh_muc', 'material', 932, 'MCHET', 'b', 'DELETED')"]
    # model 4 ban DELETED + 5 ban song -> LIMIT 3 lay 3 ban song nho nhat (loc truoc LIMIT)
    q += ["('FAC01', 'danh_muc', 'material', %d, 'MNHIEU', 'd', 'DELETED')" % i for i in range(940, 944)]
    q += ["('FAC01', 'danh_muc', 'material', %d, 'MNHIEU', 's', %s)" % (i, "'HIDDEN'" if i == 945 else "'RUNNING'")
          for i in range(944, 949)]
    # model song o DJVN1, chi DELETED o FAC01 -> FAC01 khong lay nut DJVN1
    q += ["('DJVN1', 'danh_muc', 'material', 950, 'MKHAC', 'a', 'RUNNING')",
          "('FAC01', 'danh_muc', 'material', 951, 'MKHAC', 'a', 'DELETED')"]
    lr.psql("INSERT INTO core.kg_node VALUES " + ", ".join(q), "sun_dw")

    keys = ("DW_READ_DSN", "DW_READER_PASSWORD", "DW_READ_TIMEOUT_S")
    saved = {k: os.environ.get(k) for k in keys}
    os.environ.update({"DW_READ_DSN": "postgresql://t_reader@%s:5432/sun_dw" % ip,
                       "DW_READER_PASSWORD": "t_reader_pw", "DW_READ_TIMEOUT_S": "10"})
    dw_reader._sem = None

    def goi(*a):
        async def _go():
            try:
                return await dw_reader.hoi_sau(*a)
            except dw_reader.DwUnavailable as e:
                return e
        return asyncio.run(_go())

    def lid(o):
        return o["line_id"] if isinstance(o, dict) else o
    try:
        o = goi("FAC01", "loi", "LNHIEU", None, KY0, KY1)
        check("T2 25 DELETED + 1 RUNNING (vuot LINE_NUT_TOI_DA 20) -> id 925: %r" % (lid(o),),
              isinstance(o, dict) and o["line_id"] == 925)
        o = goi("FAC01", "loi", "LCHAI", None, KY0, KY1)
        check("T2 DELETED + NULL -> ban NULL 927: %r" % (lid(o),), isinstance(o, dict) and o["line_id"] == 927)
        o = goi("FAC01", "dung", "LHAI", None, KY0, KY1)
        check("T2 LHAI FAC01 song -> 928: %r" % (lid(o),), isinstance(o, dict) and o["line_id"] == 928)
        o = goi("DJVN1", "dung", "LHAI", None, KY0, KY1)
        check("T2 LHAI DJVN1 chi DELETED -> DwLineKhongRo [] (khong muon nut FAC01): %r" % (o,),
              isinstance(o, dw_reader.DwLineKhongRo) and o.ids == [])
        o = goi("FAC01", "loi", "LTHUONG", None, KY0, KY1)
        check("T2 state 'deleted' chu thuong khong bi loc (so dung chuoi; kho that 0 dong) -> 930: %r" % (lid(o),),
              isinstance(o, dict) and o["line_id"] == 930)
        o = goi("FAC01", "loi", " LDUP", None, KY0, KY1)
        check("T2 line_code co khoang trang dau -> khong khop, DwLineKhongRo []: %r" % (o,),
              isinstance(o, dw_reader.DwLineKhongRo) and o.ids == [])
        o = goi("FAC01", "loi", "ldup", None, KY0, KY1)
        check("T2 line_code chu thuong -> khong khop (khong doan): %r" % (o,),
              isinstance(o, dw_reader.DwLineKhongRo) and o.ids == [])
        o = goi("FAC01", "loi", "L10", "MCHET", KY0, KY1)
        check("T2 model chi co ban DELETED -> nut dau chi line:10: %r" % (o["walk"]["nut_dau"] if isinstance(o, dict)
                                                                      else o,),
              isinstance(o, dict) and o["walk"]["nut_dau"] == ["line:10"])
        o = goi("FAC01", "loi", "L10", "MNHIEU", KY0, KY1)
        check("T2 model 4 DELETED + 5 song -> 3 ban song nho nhat 944..946 (co HIDDEN 945): %r"
              % (o["walk"]["nut_dau"] if isinstance(o, dict) else o,),
              isinstance(o, dict) and o["walk"]["nut_dau"] == ["line:10", "material:944", "material:945",
                                                                "material:946"])
        o = goi("FAC01", "loi", "L10", "MKHAC", KY0, KY1)
        check("T2 model song o DJVN1, FAC01 chi DELETED -> FAC01 khong lay 950: %r"
              % (o["walk"]["nut_dau"] if isinstance(o, dict) else o,),
              isinstance(o, dict) and o["walk"]["nut_dau"] == ["line:10"])
        o = goi("DJVN1", "dung", "L10", "MKHAC", KY0, KY1)
        check("T2 DJVN1 model MKHAC -> material:950: %r" % (o["walk"]["nut_dau"] if isinstance(o, dict) else o,),
              isinstance(o, dict) and o["walk"]["nut_dau"] == ["line:10", "material:950"])
        check("T2 tra du luot", dw_reader._sem[1]._value == dw_reader.DW_MAX_CONCURRENT)
    finally:
        dw_reader._sem = None
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def main():
    cname = "sun_test_" + secrets.token_hex(4)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw",
                "-e", "POSTGRES_PASSWORD=" + secrets.token_hex(12), "-e", "POSTGRES_DB=sun_dw", IMAGE])
        if r.returncode != 0:
            check("docker run: " + r.stderr.strip(), False)
            return
        if not fb.wait_container(cname):
            check("postgres trong %s khong san sang" % cname, False)
            return
        os.environ.update({"DW_PG_EXEC": "docker exec -i " + cname, "DW_PG_USER": "sun_dw"})
        sql_part()
        vong2_tester(cname)
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])


pure()
_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
if docker_ok():
    main()
else:
    print("BO QUA phan SQL — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env(_ENV0)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
