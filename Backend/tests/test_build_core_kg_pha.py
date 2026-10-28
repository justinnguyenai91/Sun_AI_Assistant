# -*- coding: utf-8 -*-
"""B06 (G10.1) — tester vong 1: co tinh lam hong graph danh muc kg_node / kg_edge.

Nhom ca:
  * du lieu ban trong raw (build phai xong, --check dung): BOM vong / tu tro / nhieu level, doi tac khong ton tai /
    nha may NULL, PO tro line/model nha may khac, NULL *_factory_code o cay, id trung trong raw (--check phai SAI);
  * dot bien tay tren mes_core (--check phai SAI);
  * dot bien core_98_kg.sql (ban sao trong mkdtemp, build_db(sql_dir=...)) -> --check phai SAI;
  * walk_sql: vong BOM khong treo, khong nhay nha may, 0 buoc, chuoi loai nut co dau nhay.
  * B40e walk_sql loc ngay / stop_types: ngay str / datetime / int / bool / lop con date, date_from > date_to, thieu
    mot dau khoang, on_date cung date_*, loai nut la / co dau nhay / chuoi tran / rong -> CoreError.
  * B36 moc thoi gian: valid_from rac ('abc', '2026-02-30', '46083') dung xong ra NULL; dot bien tay (PO mat ngay,
    dao first/last, doi time_kind, gan last cho canh cay con RUNNING) va dot bien SQL (PO chi ngay ke hoach, cay chi
    ngay cha, bom max thay min, bo dieu kien u > i) -> SAI; rel moi chua khai KG_REL_TIME -> SAI.
  * B37 canh luot quet po_quet_tram: n_rows + 1, xoa canh, nhan doi (trung khoa), doi ca, lat co mac dinh, dich ngay,
    first != last, first NULL, rel cu mang ca, gop hai ca cong don, tram khong ton tai, rut khoi KG_REL_TIME -> SAI
    dung cau.
  * B38 canh loi: dot bien core_98_kg_n2.sql (sum(qty) thay count(*), bo loc MANUAL, level hang, bo dieu kien nha may
    PO, bo dieu kien co ngay) -> SAI.
  * B39 canh dung may: dot bien core_98_kg_n3.sql (bo is_valid, sum(minutes), bo loc scope, n_rows + 1, dong lap, ca
    NULL, level khac NULL, WHERE lech) va bo nut loss_cause o core_98_kg.sql -> SAI.
  * B39 tester vong 1 (b39_tester): lan dung ban trong raw — qua dem 31/12 -> 01/01, ca hai bang con, nguyen nhan
    DELETED / nha may khac, 0 / 86400 / 86401 / NaN, ca NULL / DELETED, may doi chuyen, PO id trung hai nha may.

Container tam sun_test_<ngau nhien>, thu muc mkdtemp xoa qua dung bien do. Khong dung sun_dw / _data. Khong Groq/MES.
Chay:  python tests/test_build_core_kg_pha.py   (tu thu muc Backend).
"""
import io
import logging
import os
import re
import secrets
import shutil
import sys
import tempfile

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import build_sun_core as bsc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from _fact_base import DB, IMAGE, docker_ok, restore_env, sh  # noqa: E402
from _sun_core_base import DJVN, SAVED_KEYS, Hoi, start  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def has(errs, *wants):
    return all(any(w in e for e in errs) for w in wants)


# --------------------------------------------------------------------------- phan thuan: walk_sql
check("walk_sql 0 buoc -> 'w.d < 0'", "w.d < 0" in bsc.walk_sql("FAC01", "line", 1, steps=0))
_inj = bsc.walk_sql("FAC01", "line' OR '1'='1", 1)
check("walk_sql: loai nut co dau nhay duoc thoat", "'line'' OR ''1''=''1'" in _inj)
for bad in ("", "fac01", "FAC01 ", None):
    try:
        bsc.walk_sql(bad, "line", 1)
        check("walk_sql tu choi nha may %r" % (bad,), False)
    except bc.CoreError:
        check("walk_sql tu choi nha may %r" % (bad,), True)
    except Exception as ex:  # noqa: BLE001
        check("walk_sql tu choi nha may %r bang CoreError (duoc %r)" % (bad, ex), False)
# B06c: ma nut khong phai so nguyen -> CoreError, khong phai ValueError/TypeError lot ra
for bad in ("abc", "1.5", None, True, False, 1.5, float("nan"), float("inf"), [1]):
    try:
        bsc.walk_sql("FAC01", "line", bad)
        check("walk_sql tu choi ma nut %r" % (bad,), False)
    except bc.CoreError:
        check("walk_sql tu choi ma nut %r" % (bad,), True)
    except Exception as ex:  # noqa: BLE001
        check("walk_sql tu choi ma nut %r bang CoreError (duoc %r)" % (bad, ex), False)
for ok, want in ((0, "(0)::bigint"), (-3, "(-3)::bigint"), ("42", "(42)::bigint"), (7.0, "(7)::bigint")):
    check("walk_sql nhan ma nut %r" % (ok,), want in bsc.walk_sql("FAC01", "line", ok))
# B06c tester: ca pha them. Decimal/Fraction le bi int() cat im lang (cung loi float ma B06c sua);
# so vuot bigint lot qua thanh loi Postgres luc chay thay vi CoreError; chuoi tiem SQL phai bi chan.
from decimal import Decimal  # noqa: E402
from fractions import Fraction  # noqa: E402
for bad in (Decimal("1.5"), Fraction(3, 2), 2 ** 63, -(2 ** 63) - 1, 10 ** 30, "9223372036854775808",
            "0x10", "1e3", "1; DROP TABLE x", "1)--", " ", Decimal("NaN"), Decimal("Infinity")):
    try:
        _s = bsc.walk_sql("FAC01", "line", bad)
        check("walk_sql tu choi ma nut %r (duoc %r)" % (bad, re.search(r"'::text, \((\S+)\)::bigint", _s).group(1)),
              False)
    except bc.CoreError:
        check("walk_sql tu choi ma nut %r" % (bad,), True)
    except Exception as ex:  # noqa: BLE001
        check("walk_sql tu choi ma nut %r bang CoreError (duoc %r)" % (bad, ex), False)
for ok, want in ((" 42 ", "'line'::text, (42)::bigint"), ("-0", "'line'::text, (0)::bigint"),
                 (Decimal("42"), "'line'::text, (42)::bigint"), (2 ** 63 - 1, "(9223372036854775807)::bigint"),
                 (-(2 ** 63), "(-9223372036854775808)::bigint")):
    try:
        check("walk_sql nhan ma nut %r" % (ok,), want in bsc.walk_sql("FAC01", "line", ok))
    except Exception as ex:  # noqa: BLE001
        check("walk_sql nhan ma nut %r (loi %r)" % (ok, ex), False)
# B06c vong 2: chuoi phai la chu so ASCII (int() nhan "4_2", "+5", chu so Unicode); Decimal/float nguyen hop le
_bad_calls = [("ma nut %r" % (b,), dict(node_id=b)) for b in (
    "4_2", "４２", "١٢", "+5", "1.0", "", Decimal("-0.5"), Decimal("sNaN"), Fraction(4, 1),
    float(2 ** 63), -float(2 ** 64), "-9223372036854775809", object())]
_bad_calls += [("so buoc %r" % (b,), dict(steps=b)) for b in (
    None, "abc", "3", 1.5, 4.0, True, False, -1, bsc.KG_WALK_MAX_STEPS + 1, 10 ** 6)]
_bad_calls += [("loai nut %r" % (b,), dict(node_type=b)) for b in (None, 1, b"line", ["line"])]
for name, kw in _bad_calls:
    args = dict(factory="FAC01", node_type="line", node_id=1)
    args.update(kw)
    try:
        bsc.walk_sql(**args)
        check("walk_sql tu choi %s" % name, False)
    except bc.CoreError:
        check("walk_sql tu choi %s" % name, True)
    except Exception as ex:  # noqa: BLE001
        check("walk_sql tu choi %s bang CoreError (duoc %r)" % (name, ex), False)
for ok, want in ((Decimal("-7.000"), "'line'::text, (-7)::bigint"), (float(2 ** 53), "(9007199254740992)::bigint"),
                 ("\t12\n", "'line'::text, (12)::bigint"),
                 ("-9223372036854775808", "(-9223372036854775808)::bigint")):
    try:
        check("walk_sql nhan ma nut %r" % (ok,), want in bsc.walk_sql("FAC01", "line", ok))
    except Exception as ex:  # noqa: BLE001
        check("walk_sql nhan ma nut %r (loi %r)" % (ok, ex), False)
for ok in (0, 1, bsc.KG_WALK_MAX_STEPS):
    try:
        check("walk_sql nhan %d buoc" % ok, "w.d < %d)" % ok in bsc.walk_sql("FAC01", "line", 1, steps=ok))
    except Exception as ex:  # noqa: BLE001
        check("walk_sql nhan %d buoc (loi %r)" % (ok, ex), False)
# B06c tester vong 2: chuoi chu so rat dai -> int() nem ValueError (gioi han 4300 chu so) thay vi CoreError;
# Decimal so mu khong lo -> int() dung so 10**N (treo CPU) truoc khi kiem khoang bigint. Chay trong tien trinh con co
# han gio de test khong treo.
import subprocess as _sp  # noqa: E402
_probe = ("import sys; sys.path.insert(0, %r)\n"
          "from decimal import Decimal\n"
          "from app.dw import build_core as bc, build_sun_core as bsc\n"
          "try:\n"
          "    bsc.walk_sql('FAC01', 'line', %s)\n"
          "    print('NHAN')\n"
          "except bc.CoreError:\n"
          "    print('CORE')\n"
          "except Exception as ex:\n"
          "    print('KHAC', type(ex).__name__)\n")
_backend = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for label, expr in (("chuoi 5000 chu so", "'1' * 5000"), ("chuoi 30 chu so 0 dau", "'0' * 29 + '7'"),
                    ("Decimal 1E+10000000", "Decimal('1E+10000000')"), ("Decimal -1E+10000000", "Decimal('-1E+10000000')"),
                    ("float 1e308", "1e308")):
    try:
        _r = _sp.run([sys.executable, "-c", _probe % (_backend, expr)], capture_output=True, text=True, timeout=5,
                     cwd=_backend)
        _o = _r.stdout.strip() or _r.stderr.strip()[-200:]
    except _sp.TimeoutExpired:
        _o = "TREO >5s"
    _want = "NHAN" if label == "chuoi 30 chu so 0 dau" else "CORE"
    check("walk_sql %s -> %s (duoc %s)" % (label, _want, _o), _o == _want)
# B06c vong 3: bien cua hai chan moi (20 chu so co nghia, adjusted() > 18); repr int > 4300 chu so cung nem ValueError
for bad in (10 ** 5000, "1" + "0" * 19, "-" + "9" * 20, Decimal("1E+19"), Decimal("-1E+19"), Decimal("12345E+15")):
    try:
        bsc.walk_sql("FAC01", "line", bad)
        check("walk_sql tu choi ma nut lon %s" % type(bad).__name__, False)
    except bc.CoreError:
        check("walk_sql tu choi ma nut lon %s" % type(bad).__name__, True)
    except Exception as ex:  # noqa: BLE001
        check("walk_sql tu choi ma nut lon %s bang CoreError (duoc %s)" % (type(bad).__name__, type(ex).__name__), False)
for ok, want in ((Decimal("0E+10000000"), "(0)::bigint"), (Decimal("9.223372036854775807E+18"),
                                                              "(9223372036854775807)::bigint"),
                 ("-" + "0" * 50 + "5", "(-5)::bigint"), (" -0009223372036854775808", "(-9223372036854775808)::bigint")):
    try:
        check("walk_sql nhan ma nut %r" % (ok,), want in bsc.walk_sql("FAC01", "line", ok))
    except Exception as ex:  # noqa: BLE001
        check("walk_sql nhan ma nut %r (loi %r)" % (ok, ex), False)
# B06c tester vong 3: chan "> 19 chu so co nghia" bo 0 dau NHUNG int() dem CA 0 dau vao gioi han 4300 chu so ->
# chuoi 0 dau dai van nem ValueError (phai: nhan dung gia tri, hoac CoreError; khong bao gio ValueError).
# repr() cua doi tuong la co the nem loi khac ValueError -> lot ra thay CoreError.
for label, s, want in (("5000 so 0 + '1'", "0" * 5000 + "1", 1), ("'-' + 5000 so 0 + '7'", "-" + "0" * 5000 + "7", -7),
                       ("khoang trang + 4500 so 0 + '42'", "  " + "0" * 4500 + "42  ", 42), ("5000 so 0", "0" * 5000, 0)):
    try:
        _got = bsc.walk_sql("FAC01", "line", s)
        check("walk_sql chuoi %s -> (%d)::bigint" % (label, want), "(%d)::bigint" % want in _got)
    except bc.CoreError:
        check("walk_sql chuoi %s -> CoreError (chap nhan duoc)" % label, True)
    except Exception as ex:  # noqa: BLE001
        check("walk_sql chuoi %s: nhan hoac CoreError (duoc %s)" % (label, type(ex).__name__), False)


class _ReprHong:
    def __repr__(self):
        raise RuntimeError("repr hong")


# ---- B40e: tham so loc ngay / stop_types sai kieu -> CoreError (khong TypeError, khong chen vao SQL)
import datetime as _dt  # noqa: E402


class _DateGhiDe(_dt.date):
    def isoformat(self):
        return "2026-01-01' OR '1'='1"


_D = _dt.date(2026, 9, 18)
_BAD_WALK = (
    ("on_date str", dict(on_date="2026-09-18")),
    ("on_date datetime", dict(on_date=_dt.datetime(2026, 9, 18, 8, 0))),
    ("on_date int", dict(on_date=20260918)),
    ("on_date bool", dict(on_date=True)),
    ("on_date False", dict(on_date=False)),
    ("on_date lop con date ghi de isoformat", dict(on_date=_DateGhiDe(2026, 9, 18))),
    ("on_date repr nem loi", dict(on_date=_ReprHong())),
    ("date_from str", dict(date_from="2026-09-01", date_to=_D)),
    ("date_to datetime", dict(date_from=_D, date_to=_dt.datetime(2026, 9, 30))),
    ("date_from int", dict(date_from=1, date_to=_D)),
    ("date_to bool", dict(date_from=_D, date_to=True)),
    ("date_from > date_to", dict(date_from=_dt.date(2026, 9, 19), date_to=_D)),
    ("chi date_from", dict(date_from=_D)),
    ("chi date_to", dict(date_to=_D)),
    ("on_date cung date_from", dict(on_date=_D, date_from=_D, date_to=_D)),
    ("on_date cung date_to", dict(on_date=_D, date_to=_D)),
    ("stop_types loai la", dict(stop_types=("materiel",))),
    ("stop_types co dau nhay", dict(stop_types=("material') OR ('1'='1",))),
    ("stop_types chuoi tran (lap tung ky tu)", dict(stop_types="material")),
    ("stop_types rong", dict(stop_types=())),
    ("stop_types so", dict(stop_types=(1,))),
    ("stop_types None trong tuple", dict(stop_types=(None,))),
    ("stop_types dict", dict(stop_types={"material": 1})),
    ("stop_types phan tu repr nem loi", dict(stop_types=[_ReprHong()])),
)
for name, kw in _BAD_WALK:
    try:
        _s = bsc.walk_sql("FAC01", "line", 1, **kw)
        check("B40e walk_sql tu choi %s (duoc SQL %s)" % (name, _s[-160:]), False)
    except bc.CoreError:
        check("B40e walk_sql tu choi %s" % name, True)
    except Exception as ex:  # noqa: BLE001
        check("B40e walk_sql tu choi %s bang CoreError (duoc %s)" % (name, type(ex).__name__), False)
try:
    bsc.walk_sql("FAC01", "line", 1, 4, _D)
    check("B40e on_date chi keyword (khong nhan vi tri)", False)
except TypeError:
    check("B40e on_date chi keyword (khong nhan vi tri)", True)
_ok = bsc.walk_sql("FAC01", "line", 1, date_from=_D, date_to=_D)
check("B40e date_from = date_to nhan, giong on_date", _ok == bsc.walk_sql("FAC01", "line", 1, on_date=_D))
check("B40e stop_types frozenset / list moi loai nut hop le nhan",
      all("'%s'" % t in bsc.walk_sql("FAC01", "line", 1, stop_types=[t]) for t in bc.KG_NODE_TYPES)
      and bsc.walk_sql("FAC01", "line", 1, stop_types=frozenset({"po"})).count("NOT IN ('po')") == 1)


class _IntReprHong(int):
    def __repr__(self):
        raise TypeError("repr hong")


for bad in (_ReprHong(), ):
    try:
        bsc.walk_sql("FAC01", "line", bad)
        check("walk_sql doi tuong repr nem RuntimeError -> CoreError", False)
    except bc.CoreError:
        check("walk_sql doi tuong repr nem RuntimeError -> CoreError", True)
    except Exception as ex:  # noqa: BLE001
        check("walk_sql doi tuong repr nem RuntimeError -> CoreError (duoc %s)" % type(ex).__name__, False)
try:
    check("walk_sql int con repr nem TypeError, gia tri 5 -> (5)::bigint",
          "(5)::bigint" in bsc.walk_sql("FAC01", "line", _IntReprHong(5)))
except Exception as ex:  # noqa: BLE001
    check("walk_sql int con repr nem TypeError, gia tri 5 (duoc %s)" % type(ex).__name__, False)
# Cac bien khac da do tay dung: Decimal he so 5001 chu so mu -5000 (=1), 1.000..(5000 so 0), 1E-10000000, -0, 5E+18,
# chuoi '\t5\n', NBSP, '', '-', '--', bytes, Fraction(4,1), float -0.0 / 1e300.
for ok, want in ((Decimal("1" + "0" * 5000 + "E-5000"), "(1)::bigint"), (Decimal("1." + "0" * 5000), "(1)::bigint"),
                 (Decimal("-0"), "(0)::bigint"), ("\t5\n", "(5)::bigint")):
    try:
        check("walk_sql nhan ma nut %s" % type(ok).__name__, want in bsc.walk_sql("FAC01", "line", ok))
    except Exception as ex:  # noqa: BLE001
        check("walk_sql nhan ma nut %s (loi %s)" % (type(ok).__name__, type(ex).__name__), False)
for bad in (Decimal("1E-10000000"), " 5", "", "-", "--5", b"5"):
    try:
        bsc.walk_sql("FAC01", "line", bad)
        check("walk_sql tu choi %s" % type(bad).__name__, False)
    except bc.CoreError:
        check("walk_sql tu choi %s" % type(bad).__name__, True)
    except Exception as ex:  # noqa: BLE001
        check("walk_sql tu choi %s bang CoreError (duoc %s)" % (type(bad).__name__, type(ex).__name__), False)
# B06d tester vong 1: chuoi ma nut co the den tu chat/LLM. Quy tac: chi bo khoang trang ASCII hai dau va 0 dau; moi
# dang khac (dau phay/cham nghin, so khoa hoc, khoang trang Unicode, dau tru Unicode, tien to 0x/0b/#) -> CoreError,
# khong doan y ("1.234" la 1234 hay 1,234?).
for bad in ("1,234", "1.234", "1.234,5", "1 234", "1 234", "1e3", "1E3", "1e+3", " 42", "42 ",
            "​42", "42　", " 42", "﻿42", "\x1c42", "−42", "4\n2", "42.", ".42", "42L", "#42",
            "0b101", "0o7", "Infinity", "nan", "  -  42", "42\x00"):
    try:
        bsc.walk_sql("FAC01", "line", bad)
        check("walk_sql (chat) tu choi ma nut %r" % (bad,), False)
    except bc.CoreError as ex:
        check("walk_sql (chat) tu choi ma nut %r, thong bao <= 130 ky tu" % (bad,), len(str(ex)) <= 130)
    except Exception as ex:  # noqa: BLE001
        check("walk_sql (chat) tu choi ma nut %r bang CoreError (duoc %s)" % (bad, type(ex).__name__), False)
for ok, want in (("42\n", "(42)::bigint"), ("42\r\n", "(42)::bigint"), ("  42 \t", "(42)::bigint"),
                 ("0042", "(42)::bigint"), ("-0042", "(-42)::bigint"), (1e3, "(1000)::bigint"), (-0.0, "(0)::bigint")):
    try:
        check("walk_sql (chat) nhan ma nut %r" % (ok,), want in bsc.walk_sql("FAC01", "line", ok))
    except Exception as ex:  # noqa: BLE001
        check("walk_sql (chat) nhan ma nut %r (loi %s)" % (ok, type(ex).__name__), False)
# thong bao loi khong phinh theo dau vao (LLM co the tra ca doan van dai vao o ma nut)
try:
    bsc.walk_sql("FAC01", "line", "x" * 10 ** 6)
    check("walk_sql chuoi 1e6 ky tu -> CoreError", False)
except bc.CoreError as ex:
    check("walk_sql chuoi 1e6 ky tu -> CoreError ngan (%d ky tu)" % len(str(ex)), len(str(ex)) <= 130)
except Exception as ex:  # noqa: BLE001
    check("walk_sql chuoi 1e6 ky tu -> CoreError (duoc %s)" % type(ex).__name__, False)


def seed_tms(T):
    ins = T.ins
    ins("t_md_factory", factory_id=1, i_name="TMS", i_state="RUNNING")
    ins("t_md_plant", plant_id=1, factory_id=1, i_code="PL1", i_name="p1", i_state="RUNNING")
    # NULL factory code cua cha: nut, khong canh
    ins("t_md_plant", plant_id=5, factory_id=1, factory_i_factory_code=None, i_code="PL5", i_name="p5 null",
        i_state="RUNNING")
    for mid, code in ((41, "M41"), (42, "M42"), (43, "M43"), (44, "M44")):
        ins("t_md_material_master", i_material_master_id=mid, i_code=code, i_name="m%d" % mid, i_state="RUNNING")
    fb = lambda bid, top, par, chi, lv: ins("t_md_flatting_bom", i_bom_id=bid, material_top_model_code_id=top,  # noqa
                                            material_parent_code_id=par, material_child_code_id=chi, level=lv,
                                            total_qty=1, i_state="RUNNING")
    fb(70, 40, 40, 41, 1)   # vong 40 -> 41 -> 40
    fb(71, 41, 41, 40, 1)
    fb(72, 43, 43, 43, 1)   # tu tro
    fb(73, 40, 40, 42, 3)   # cung cap, 3 level, 2 top -> n_rows 2, bom_level 1
    fb(74, 40, 40, 42, 1)
    fb(75, 44, 40, 42, 2)
    # PO 503: line / model cua nha may khac -> khong canh; PO 504: line khong ton tai
    ins("t_md_production_order", i_prod_order_id=503, i_prod_order_no="PO3", line_id=1, line_factory_code="FAC02",
        model_id=42, model_id_factory_code="FAC02", i_plan_date="2026-09-17", i_prod_status="D019001",
        i_po_type="D020001", i_plan_qty=1, i_state="RUNNING")
    ins("t_md_production_order", i_prod_order_id=504, i_prod_order_no="PO4", line_id=99, model_id=999,
        i_plan_date="2026-09-17", i_prod_status="D019001", i_po_type="D020001", i_plan_qty=1, i_state="RUNNING")
    # process tro line 1 cua FAC02 (id trung) -> khong canh
    ins("t_md_process", process_id=13, line_id=1, line_i_factory_code="FAC02", i_code="P13", name="p13",
        final_yn="N", i_state="RUNNING")
    ins("t_partner_code", i_partner_code_id=60, i_code="PT60", i_national_name="NCC 60", i_state="RUNNING")
    ins("t_md_bin", i_bin_id=1, i_code="B1", i_name="Bin 1", i_state="RUNNING")
    plan = lambda pid, mid: ins("t_md_good_receipt_plan", i_gr_plan_id=pid, gr_no="GR%d" % pid,  # noqa: E731
                                plan_date="2026-09-01", plan_qty=10, gr_type="D020001", material_id=mid,
                                i_state="RUNNING")
    res = lambda rid, pid, d: ins("t_good_receipt_result", gr_result_id=rid, i_gr_plan_id=pid, label_id=rid,  # noqa
                                  label_no="LB%d" % rid, bin_id=1, i_good_receipt_qty=5, i_good_receipt_date=d,
                                  i_state="RUNNING")
    # NCC 60 -> 41: hai lan CUNG NGAY + mot lan qua ranh gioi nam
    plan(810, 41)
    ins("t_md_purchase_gr_plan", i_gr_plan_id=810, pur_order_no="PUR810", supplier_id=60)
    res(8100, 810, "2025-12-31")
    res(8101, 810, "2026-01-01")
    res(8102, 810, "2026-01-01")
    # NCC khong ton tai / nha may NCC NULL -> khong canh
    plan(811, 42)
    ins("t_md_purchase_gr_plan", i_gr_plan_id=811, pur_order_no="PUR811", supplier_id=999)
    res(8110, 811, "2026-09-02")
    plan(812, 43)
    ins("t_md_purchase_gr_plan", i_gr_plan_id=812, pur_order_no="PUR812", supplier_id=60,
        supplier_factory_code=None)
    res(8120, 812, "2026-09-02")
    # B37: nen 3 luot PO 500 tram 100 ngay 17/09 ca D001001 (canh A n 3) + ca D001002 cung ngay (canh B n 2) + ngay
    # 18/09 (canh C n 1)
    ins("t_md_shift_info", i_shift_info_id=2, i_code="D001002", i_state="RUNNING")
    T.scan(2001, i_shift="D001002")
    T.scan(2002, i_shift="D001002")
    T.scan(2003, i_scan_date="2026-09-18", i_scan_time="2026-09-18 09:00")
    # B38: loi. 2000 MANUAL, 2001 input_type NULL (khong canh), 2002 AUTO, 2003 khong ngay; 3000 cung (PO, tram, ngay,
    # ca) voi 2000; 3001 chi cong doan, ca NULL; 3002 PO 500 nha may DJVN1 ngay 18/09
    ins("t_md_defect_symptom_detail", i_symptom_detail_id=70, i_code="S1", name="xuoc", i_state="RUNNING")
    pd = lambda pid, **kw: ins("t_process_defect", process_defect_id=pid, **dict(dict(  # noqa: E731
        workstation_id=100, symptom_detail_id=70, symptom_detail_code="FAC01", i_prod_order_plan_id=500,
        defect_date="2026-09-17", shift="D001001", input_type="MANUAL", i_state="RUNNING"), **kw))
    pd(2000)
    pd(2001, input_type=None)
    pd(2002, input_type="AUTO")
    pd(2003, defect_date=None)
    pa = lambda pid, **kw: ins("t_part_defect", part_defect_id=pid, **dict(dict(  # noqa: E731
        line_id=1, process_id=10, workstation_id=100, material_id=40, prod_order_id=500, defect_qty=2.5,
        defect_date="2026-09-17", shift="D001001", defect_reason="R", action="A", i_state="RUNNING"), **kw))
    pa(3000)
    pa(3001, workstation_id=None, shift=None)
    pa(3002, prod_order_factory_code="DJVN1", defect_date="2026-09-18")
    # B39: dung may. 4100 + 4103 may 32 (chuyen 1) chong lan -> may_dung n 2; 4101 am -> khong canh; 4102 may 33 khong
    # chuyen -> chi may_dung_vi; 4200 dung chuyen PO 500 tram 100 nguyen nhan 90 (cung nguyen nhan voi dung may)
    ins("t_md_equipment_id", i_equipment_id_id=32, i_code="EQ32", i_name="may 32", i_state="RUNNING",
        i_equipment_line_id=1)
    ins("t_md_equipment_id", i_equipment_id_id=33, i_code="EQ33", i_name="may 33", i_state="RUNNING")
    ins("t_loss_cause", loss_cause_id=90, loss_cause="Dut day", i_state="RUNNING")
    for lid, eq, kw in ((4100, 32, {}), (4103, 32, {"loss_start_time": "2026-09-17 08:05"}),
                        (4101, 32, {"loss_time": -60}), (4102, 33, {})):
        T.lo(lid, loss_cause_id=90, **kw)
        ins("t_machine_loss", loss_time_id=lid, i_equipment_id=eq)
    T.lo(4200, loss_cause_id=90)
    ins("t_production_loss", loss_time_id=4200, i_prod_order_id=500, workstation_id=100)


_TREE_TABLES = ("t_md_factory", "t_md_plant", "t_md_team", "t_md_group", "t_md_part", "t_md_line", "t_md_process",
                "t_md_work_station", "t_md_equipment_id")


def seed_dates(T):
    """B36: moc co dinh (insert mac dinh now() cho timestamp NOT NULL). Tram 105 DELETED sua TRUOC tao, 106 DELETED
    sua sau tao; process 10 tao sau line 1; PO 500 chay som hon ke hoach; valid_from rac tren ba cap BOM."""
    ins = T.ins
    ins("t_md_work_station", workstation_id=105, process_id=10, i_code="W5", i_name="w105", i_state="DELETED",
        i_dte_log_i="2026-01-10 08:00", i_dte_log_u="2025-01-01 08:00")
    ins("t_md_work_station", workstation_id=106, process_id=10, i_code="W6", i_name="w106", i_state="DELETED",
        i_dte_log_i="2026-01-10 08:00", i_dte_log_u="2026-04-04 20:00")
    T.q("; ".join("UPDATE public.%s SET i_dte_log_i = '2026-01-10 08:00', i_dte_log_u = '2026-01-10 08:00' "
                  "WHERE NOT (%s)" % (t, "workstation_id IN (105, 106)" if t == "t_md_work_station" else "false")
                  for t in _TREE_TABLES))
    T.q("UPDATE public.t_md_process SET i_dte_log_i = '2026-02-02 08:00' WHERE process_id = 10; "
        "UPDATE public.t_md_production_order SET i_actual_start_time = '2026-09-16 10:00', "
        "i_actual_end_time = '2026-09-19 18:00' WHERE i_prod_order_id = 500; "
        "UPDATE public.t_md_flatting_bom SET i_valid_from = CASE i_bom_id WHEN 70 THEN 'abc' WHEN 71 THEN '2026-02-30' "
        "WHEN 72 THEN '46083' WHEN 73 THEN '2026-03-01' WHEN 74 THEN ' 2025-07-07 ' WHEN 75 THEN '2026-01-01' END")


_B39_LOSS_IDS = "loss_time_id BETWEEN 4300 AND 4499"


def b39_tester(T, q):
    """B39 tester vong 1: lan dung ban trong raw (qua dem 31/12 -> 01/01, ca hai bang con, nguyen nhan DELETED /
    nha may khac, loss_time 0 / 86400 / 86401 / 86400.5 / NaN, ca NULL / ca DELETED, may tro chuyen FAC02, PO nha
    may khac, khong tram, bang con lap, may doi chuyen, PO id trung giua hai nha may) -> --check sach, canh dung quy
    uoc. Moi dong them o day bi xoa lai cuoi ham (DB tam) de phan sau cua bo khong doi."""
    ins = T.ins
    ins("t_md_line", line_id=9, part_id=1, i_code="L09", i_name="l9", i_state="RUNNING")
    for eq, kw in ((36, dict(i_equipment_line_id=1)), (37, {}), (38, dict(i_equipment_line_id=1)),
                   (39, dict(i_equipment_line_id=1, line_i_factory_code="FAC02"))):
        ins("t_md_equipment_id", i_equipment_id_id=eq, i_code="EQ%d" % eq, i_name="may %d" % eq, i_state="RUNNING",
            **kw)
    ins("t_loss_cause", loss_cause_id=92, loss_cause="Nguyen nhan da xoa", i_state="DELETED")
    ins("t_md_shift_info", i_shift_info_id=19, i_code="D001019", i_state="DELETED")

    def ml(lid, eq, **kw):
        T.lo(lid, **kw)
        ins("t_machine_loss", loss_time_id=lid, i_equipment_id=eq)

    def got():
        return q("SELECT coalesce(string_agg(concat_ws(':', rel, src_id, dst_id, first_date, shift, shift_defaulted, "
                 "n_rows), ',' ORDER BY rel, src_id, dst_id, first_date), '-') FROM mes_core.kg_edge WHERE rel IN "
                 "('may_dung', 'may_dung_vi', 'line_dung', 'line_dung_vi') AND first_date >= '2026-10-01'")[0]

    # qua dem: ngay = loss_date (ngay san xuat), khong phai ngay cua moc bat dau / ket thuc
    ml(4300, 36, loss_cause_id=90, loss_date="2026-12-31", loss_start_time="2026-12-31 22:00",
       loss_end_time="2027-01-01 02:00", loss_time=14400)
    ml(4301, 36, loss_cause_id=90, loss_date="2026-12-31", loss_start_time="2027-01-01 01:00",
       loss_end_time="2027-01-01 01:30")
    ml(4302, 36, loss_cause_id=90, loss_date="2027-01-01", loss_start_time="2027-01-01 08:00",
       loss_end_time="2027-01-01 08:30")
    # ca hai bang con (may 37 khong chuyen + dung chuyen tram 100): scope machine, chuyen lay tu tram (nhu core_40)
    ml(4310, 37, loss_cause_id=90, loss_date="2026-10-01")
    ins("t_production_loss", loss_time_id=4310, i_prod_order_id=500, workstation_id=100)
    ml(4330, 36, loss_cause_id=92, loss_date="2026-10-02")
    for lid, lt in ((4340, 86400), (4341, 86401), (4342, 0), (4343, 86400.5)):
        ml(lid, 38, loss_time=lt, loss_date="2026-10-03")
    ml(4344, 38, loss_date="2026-10-03")
    q("UPDATE public.t_loss_time SET loss_time = 'NaN'::float8 WHERE loss_time_id = 4344")
    ml(4350, 38, loss_date="2026-10-04", shift=None)
    ml(4351, 38, loss_date="2026-10-04", shift="D001019", loss_cause_id=90)
    ml(4360, 39, loss_date="2026-10-05", loss_cause_id=90)
    T.lo(4370, loss_date="2026-10-06", loss_cause_id=90)
    ins("t_production_loss", loss_time_id=4370, i_prod_order_id=500, prod_order_factory_code="DJVN1",
        workstation_id=100)
    T.lo(4371, loss_date="2026-10-06", loss_cause_id=90)
    ins("t_production_loss", loss_time_id=4371, i_prod_order_id=500)
    ml(4380, 38, loss_date="2026-10-07", loss_cause_id=90)
    ins("t_machine_loss", loss_time_id=4380, i_equipment_id=38)
    ml(4395, 38, loss_date="2026-10-09", i_state="DELETED")
    ml(4396, 38, loss_date="2026-10-10", loss_cause_id=90, loss_cause_factory_code="DJVN1")
    try:
        bc.build_db(DB, "FAC01")
        st = {}
        e = bc.check_db(DB, "FAC01", st)
        check("B39 tester: qua dem, hai bang con, nguyen nhan DELETED, bien 86400, NaN, ca NULL/DELETED, chuyen FAC02, "
              "PO nha may khac, bang con lap -> --check sach %s" % e, e == [])
        g = got().split(",")
        want = [
            "line_dung_vi:1:90:2026-10-06:D001001:f:1",    # 4370 PO DJVN1: khong line_dung, van _vi; 4371 khong tram
            "may_dung:1:36:2026-10-02:D001001:f:1",
            "may_dung:1:36:2026-12-31:D001001:f:2",        # 4300 + 4301 (bat dau 01/01 nhung loss_date 31/12)
            "may_dung:1:36:2027-01-01:D001001:f:1",
            "may_dung:1:37:2026-10-01:D001001:f:1",        # may 37 khong chuyen, chuyen tu tram (hai bang con)
            "may_dung:1:38:2026-10-03:D001001:f:2",        # 86400 + 0 hop le; 86401 / 86400.5 / NaN khong
            "may_dung:1:38:2026-10-04:D001001:t:2",        # ca NULL + ca chi con DELETED -> ca 1 mac dinh
            "may_dung:1:38:2026-10-07:D001001:f:1",        # bang con lap -> van MOT lan dung
            "may_dung:1:38:2026-10-10:D001001:f:1",        # nguyen nhan tro DJVN1: may_dung co, _vi khong
            "may_dung_vi:36:90:2026-12-31:D001001:f:2",
            "may_dung_vi:36:90:2027-01-01:D001001:f:1",
            "may_dung_vi:36:92:2026-10-02:D001001:f:1",    # nguyen nhan DELETED van la dich
            "may_dung_vi:37:90:2026-10-01:D001001:f:1",
            "may_dung_vi:38:90:2026-10-04:D001001:t:1",
            "may_dung_vi:38:90:2026-10-07:D001001:f:1",
            "may_dung_vi:39:90:2026-10-05:D001001:f:1",    # may tro chuyen FAC02: khong may_dung
        ]
        check("B39 tester: canh dung quy uoc, lech %s" % sorted(set(g) ^ set(want)), g == want)
        nd = q("SELECT concat_ws(':', node_id, coalesce(code, '<NULL>'), name, state) FROM mes_core.kg_node "
               "WHERE node_type = 'loss_cause' AND node_id = 92")
        check("B39 tester: nut loss_cause 92 DELETED, ma NULL %s" % nd, nd == ["92:<NULL>:Nguyen nhan da xoa:DELETED"])
        kl = st.get("kg_loss") or {}
        check("B39 tester: loai ra qua_24_gio 3 (86401, 86400.5, NaN) + minutes_am 1 (4101) %s" % kl.get("invalid"),
              kl.get("invalid") == {"qua_24_gio": 3, "minutes_am": 1})
        # may doi chuyen: MES chi giu chuyen HIEN TAI cua may -> lan dung cu cua may 38 chuyen sang line 9 (ghi nhan
        # hanh vi; --check van phai sach)
        q("UPDATE public.t_md_equipment_id SET i_equipment_line_id = 9 WHERE i_equipment_id_id = 38")
        bc.build_db(DB, "FAC01")
        e = bc.check_db(DB, "FAC01")
        check("B39 tester: may 38 doi sang line 9 -> --check sach %s" % e, e == [])
        m9 = q("SELECT string_agg(DISTINCT src_id::text, ',') FROM mes_core.kg_edge WHERE rel = 'may_dung' "
               "AND dst_id = 38")
        check("B39 tester: may doi chuyen -> may_dung theo chuyen hien tai (line 9) %s" % m9, m9 == ["9"])
        # PO id trung giua hai nha may: PO 509 cua TMS so lenh NULL; lan dung chuyen tro PO 509 cua DJVN1 -> KHONG
        # duoc gan cho PO 509 cua TMS (khong line_dung), lan dung tro PO 509 cua TMS thi co
        ins("t_md_production_order", i_prod_order_id=509, i_prod_order_no=None, line_id=1, model_id=42,
            i_plan_date="2026-10-11", i_prod_status="D019001", i_po_type="D020001", i_plan_qty=1, i_state="RUNNING")
        T.lo(4400, loss_date="2026-10-11", loss_cause_id=90)
        ins("t_production_loss", loss_time_id=4400, i_prod_order_id=509, prod_order_factory_code="DJVN1",
            workstation_id=100)
        T.lo(4401, loss_date="2026-10-12", loss_cause_id=90)
        ins("t_production_loss", loss_time_id=4401, i_prod_order_id=509, workstation_id=100)
        bc.build_db(DB, "FAC01")
        e = bc.check_db(DB, "FAC01")
        check("B39 tester: PO 509 DJVN1 trung id PO 509 TMS so lenh NULL -> --check sach %s" % e, e == [])
        ld = q("SELECT coalesce(string_agg(concat_ws(':', src_id, dst_id, first_date), ',' ORDER BY first_date), '-') "
               "FROM mes_core.kg_edge WHERE rel = 'line_dung' AND src_id = 509")
        check("B39 tester: line_dung PO 509 chi ngay 12/10 (lan dung cua DJVN1 khong gan PO TMS) %s" % ld,
              ld == ["509:1:2026-10-12"])
    except bc.CoreError as ex:
        check("B39 tester: dung loi %s" % str(ex)[-300:], False)
    finally:
        q("DELETE FROM public.t_machine_loss WHERE {w}; DELETE FROM public.t_production_loss WHERE {w}; "
          "DELETE FROM public.t_loss_time WHERE {w}; DELETE FROM public.t_md_equipment_id WHERE i_equipment_id_id "
          "BETWEEN 36 AND 39; DELETE FROM public.t_md_line WHERE line_id = 9; DELETE FROM public.t_loss_cause WHERE "
          "loss_cause_id = 92; DELETE FROM public.t_md_shift_info WHERE i_shift_info_id = 19; "
          "DELETE FROM public.t_md_production_order WHERE i_prod_order_id = 509".format(w=_B39_LOSS_IDS))
        bc.build_db(DB, "FAC01")
    check("B39 tester: xoa dong them -> sach", bc.check_db(DB, "FAC01") == [])


def mutated_sql_dir(root, name, old, new, count=1, fname="core_98_kg.sql"):
    """MHM-P2b1: SQL chay that = load_sql() (manh cay KG SINH ghep vao dong danh dau). Ban sao ghi SQL DA GHEP cua moi file
    (bc._ghep_sinh) roi moi sua -> dot bien trung ca phan sinh; dung voi build_da_ghep (khong ghep lan hai)."""
    d = os.path.join(root, "sql_" + name)
    shutil.copytree(bc.SQL_DIR, d)
    for ten in bc.SQL_SINH:
        q = os.path.join(d, ten)
        if os.path.exists(q):
            g = bc._ghep_sinh(ten, open(q, encoding="utf-8").read())
            open(q, "w", encoding="utf-8").write(g)
    p = os.path.join(d, fname)
    s = open(p, encoding="utf-8").read()
    if s.count(old) < 1:
        return None
    with open(p, "w", encoding="utf-8") as f:
        f.write(s.replace(old, new, count))
    return d


def build_da_ghep(d):
    """build_db tren ban sao mutated_sql_dir: file da chua manh sinh -> tat ghep (bc.SQL_SINH rong) trong luc build."""
    sinh = dict(bc.SQL_SINH)
    bc.SQL_SINH.clear()
    try:
        bc.build_db(DB, "FAC01", sql_dir=d)
    finally:
        bc.SQL_SINH.update(sinh)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_kgpha_")
    saved = {k: os.environ.get(k) for k in SAVED_KEYS}
    try:
        got = start(cname, tmp, check)
        if got is None:
            return
        T, D = got
        seed_tms(T)
        seed_dates(T)
        bc.build_db(DB, "FAC01")
        q = T.q

        st = {}
        e = bc.check_db(DB, "FAC01", st)
        check("du lieu ban (vong BOM, NCC la, PO nha may khac, NULL factory) -> --check sach %s" % e, e == [])
        bom = q("SELECT string_agg(concat_ws(':', src_id, dst_id, n_rows, bom_level), ',' ORDER BY src_id, dst_id) "
                "FROM mes_core.kg_edge WHERE rel = 'bom_con'")
        check("BOM: 40->41, 40->42 (n 2, lv 1), 41->40, 43->43 %s" % bom,
              bom == ["40:41:1:1,40:42:2:1,41:40:1:1,43:43:1:1"])
        ncc = q("SELECT string_agg(concat_ws(':', src_id, dst_id, n_rows, first_date, last_date), ',') "
                "FROM mes_core.kg_edge WHERE rel = 'ncc_da_nhap'")
        check("NCC: chi 60 -> 41, 3 lan, 31/12/2025 - 01/01/2026 %s" % ncc,
              ncc == ["60:41:3:2025-12-31:2026-01-01"])
        po = q("SELECT coalesce(string_agg(concat_ws(':', src_id, rel, dst_id), ',' ORDER BY src_id, rel), '-') "
               "FROM mes_core.kg_edge WHERE src_type = 'po' AND src_id IN (503, 504)")
        check("PO 503 (nha may khac) / 504 (line la): khong canh %s" % po, po == ["-"])
        check("PO 503, 504 van la nut", q("SELECT count(*) FROM mes_core.kg_node WHERE node_type = 'po' "
                                         "AND node_id IN (503, 504)") == ["2"])
        pl = q("SELECT count(*) FROM mes_core.kg_edge WHERE dst_type = 'plant' AND dst_id = 5")
        check("plant 5 (factory code NULL): khong canh %s" % pl, pl == ["0"])
        p13 = q("SELECT count(*) FROM mes_core.kg_edge WHERE dst_type = 'process' AND dst_id = 13")
        check("process 13 tro line FAC02: khong canh %s" % p13, p13 == ["0"])
        base_edges = st.get("kg_edges")
        # ---- B36: valid_from rac -> NULL, dung xong, --check khong chan (da sach o tren)
        bd = q("SELECT string_agg(concat_ws(':', src_id, dst_id, coalesce(first_date::text, '-')), ',' "
               "ORDER BY src_id, dst_id) FROM mes_core.kg_edge WHERE rel = 'bom_con'")
        check("valid_from 'abc' / '2026-02-30' / '46083' -> NULL; ' 2025-07-07 ' la min cua 40->42 %s" % bd,
              bd == ["40:41:-,40:42:2025-07-07,41:40:-,43:43:-"])
        kt = st.get("kg_time") or {}
        check("bom_con 1/4 co first_date, khong chan %s" % kt.get("FAC01|bom_con"), kt.get("FAC01|bom_con") == [4, 1, 0])
        ws = q("SELECT string_agg(concat_ws(':', dst_id, first_date, coalesce(last_date::text, '-')), ',' "
               "ORDER BY dst_id) FROM mes_core.kg_edge WHERE rel = 'chua' AND src_type = 'process' AND src_id = 10")
        check("tram 100 RUNNING / 105 DELETED sua truoc tao / 106 DELETED: last chi o 106; first = ngay process 10 %s"
              % ws, ws == ["100:2026-02-02:-,105:2026-02-02:-,106:2026-02-02:2026-04-04"])
        po5 = q("SELECT string_agg(DISTINCT concat_ws(':', first_date, last_date), ',') FROM mes_core.kg_edge "
                "WHERE src_id = 500 AND rel IN ('po_tren_line', 'po_lam_model')")
        check("PO 500: bat dau 16/09 truoc ke hoach 17/09, xong 19/09 %s" % po5, po5 == ["2026-09-16:2026-09-19"])

        # ---- dot bien tay tren mes_core
        def mut(name, bad, fix, *wants):
            q(bad)
            e = bc.check_db(DB, "FAC01")
            check("%s -> --check SAI %s" % (name, e), e != [] and has(e, *wants))
            q(fix)
            s = {}
            e2 = bc._check_kg(DB, s, "FAC01")
            check("%s -> tra lai sach %s" % (name, e2), e2 == [] and s.get("kg_edges") == base_edges)

        mut("xoa nut process 10 (canh tro vao)",
            "DELETE FROM mes_core.kg_node WHERE node_type = 'process' AND node_id = 10",
            "INSERT INTO mes_core.kg_node VALUES ('FAC01', 'danh_muc', 'process', 10, 'P1', 'p1', 'RUNNING')",
            "canh tro nut khong ton tai", "kg_node process")
        mut("nhan doi canh ncc",
            "INSERT INTO mes_core.kg_edge SELECT * FROM mes_core.kg_edge WHERE rel = 'ncc_da_nhap'",
            "DELETE FROM mes_core.kg_edge WHERE ctid IN (SELECT max(ctid) FROM mes_core.kg_edge "
            "WHERE rel = 'ncc_da_nhap')",
            "kg_edge trung")
        mut("n_rows am",
            "UPDATE mes_core.kg_edge SET n_rows = -1 WHERE rel = 'ncc_da_nhap'",
            "UPDATE mes_core.kg_edge SET n_rows = 3 WHERE rel = 'ncc_da_nhap'",
            "canh gay")
        mut("dao chieu canh cay process 10 -> line 1",
            "UPDATE mes_core.kg_edge SET src_type = 'process', src_id = 10, dst_type = 'line', dst_id = 1 "
            "WHERE src_type = 'line' AND src_id = 1 AND dst_type = 'process' AND dst_id = 10",
            "UPDATE mes_core.kg_edge SET src_type = 'line', src_id = 1, dst_type = 'process', dst_id = 10 "
            "WHERE src_type = 'process' AND src_id = 10 AND dst_type = 'line' AND dst_id = 1",
            "kg_edge quan he la process chua line")
        mut("doi bom_level 1 -> 3",
            "UPDATE mes_core.kg_edge SET bom_level = 3 WHERE rel = 'bom_con' AND src_id = 40 AND dst_id = 42",
            "UPDATE mes_core.kg_edge SET bom_level = 1 WHERE rel = 'bom_con' AND src_id = 40 AND dst_id = 42",
            "kg_edge lech phep tinh lai doc lap")
        mut("doi state nut",
            "UPDATE mes_core.kg_node SET state = 'DELETED' WHERE node_type = 'material' AND node_id = 41",
            "UPDATE mes_core.kg_node SET state = 'RUNNING' WHERE node_type = 'material' AND node_id = 41",
            "kg_node lech phep tinh lai doc lap")
        mut("layer sai",
            "UPDATE mes_core.kg_node SET layer = 'su_kien' WHERE node_type = 'po' AND node_id = 504",
            "UPDATE mes_core.kg_node SET layer = 'danh_muc' WHERE node_type = 'po' AND node_id = 504",
            "nut gay")
        # nut khong canh (PO 504) mang nha may kia: EXCEPT khong so factory, canh khong tro vao -> chi con kiem chung
        mut("nut khong canh mang factory DJVN1 trong DB TMS",
            "UPDATE mes_core.kg_node SET factory = 'DJVN1' WHERE node_type = 'po' AND node_id = 504",
            "UPDATE mes_core.kg_node SET factory = 'FAC01' WHERE node_type = 'po' AND node_id = 504",
            "kg_node")
        # B36: moc thoi gian
        mut("PO mat first_date",
            "UPDATE mes_core.kg_edge SET first_date = NULL WHERE rel = 'po_lam_model' AND src_id = 500",
            "UPDATE mes_core.kg_edge SET first_date = '2026-09-16' WHERE rel = 'po_lam_model' AND src_id = 500",
            "kg_edge FAC01 po_lam_model: 1/1 canh su kien thieu first_date/last_date")
        mut("dao first/last cua PO",
            "UPDATE mes_core.kg_edge SET first_date = last_date, last_date = first_date WHERE rel = 'po_tren_line'",
            "UPDATE mes_core.kg_edge SET first_date = last_date, last_date = first_date WHERE rel = 'po_tren_line'",
            "kg_edge FAC01 po_tren_line: 1 canh last_date < first_date", "kg_edge lech phep tinh lai doc lap")
        mut("time_kind su_kien -> hieu_luc",
            "UPDATE mes_core.kg_edge SET time_kind = 'hieu_luc' WHERE rel = 'po_tren_line'",
            "UPDATE mes_core.kg_edge SET time_kind = 'su_kien' WHERE rel = 'po_tren_line'",
            "kg_edge FAC01 po_tren_line: 1 canh time_kind la hieu_luc (khai su_kien)",
            "kg_edge lech phep tinh lai doc lap")
        mut("ncc mat last_date (su kien)",
            "UPDATE mes_core.kg_edge SET last_date = NULL WHERE rel = 'ncc_da_nhap'",
            "UPDATE mes_core.kg_edge SET last_date = '2026-01-01' WHERE rel = 'ncc_da_nhap'",
            "kg_edge FAC01 ncc_da_nhap: 1/1 canh su kien thieu")
        mut("gan last cho canh cay con RUNNING (tram 100)",
            "UPDATE mes_core.kg_edge SET last_date = '2026-05-05' WHERE rel = 'chua' AND dst_type = 'work_station' "
            "AND dst_id = 100",
            "UPDATE mes_core.kg_edge SET last_date = NULL WHERE rel = 'chua' AND dst_type = 'work_station' "
            "AND dst_id = 100",
            "kg_edge lech phep tinh lai doc lap")
        mut("canh cay last < first",
            "UPDATE mes_core.kg_edge SET last_date = '2026-01-01' WHERE rel = 'chua' AND dst_type = 'work_station' "
            "AND dst_id = 106",
            "UPDATE mes_core.kg_edge SET last_date = '2026-04-04' WHERE rel = 'chua' AND dst_type = 'work_station' "
            "AND dst_id = 106",
            "kg_edge lech phep tinh lai doc lap")
        # khai bao: rel moi quen khai KG_REL_TIME; rel cu bi rut khoi KG_REL_TIME
        _rels, _rt = bc.KG_RELS, dict(bc.KG_REL_TIME)
        try:
            bc.KG_RELS = _rels + (("po", "po_moi", "line"),)
            e = bc._check_kg(DB, {}, "FAC01")
            check("them rel po_moi vao KG_RELS khong khai KG_REL_TIME -> SAI %s" % e,
                  has(e, "kg_edge quan he po_moi chua khai loai moc thoi gian (KG_REL_TIME)"))
            bc.KG_RELS = _rels
            del bc.KG_REL_TIME["bom_con"]
            e = bc._check_kg(DB, {}, "FAC01")
            check("rut bom_con khoi KG_REL_TIME -> SAI %s" % e,
                  has(e, "kg_edge quan he bom_con chua khai", "kg_edge lech phep tinh lai doc lap"))
            bc.KG_REL_TIME["bom_con"] = "tuy_y"
            e = bc._check_kg(DB, {}, "FAC01")
            check("KG_REL_TIME loai la -> SAI %s" % e, has(e, "kg_edge quan he bom_con khai loai moc la 'tuy_y'"))
        finally:
            bc.KG_RELS = _rels
            bc.KG_REL_TIME.clear()
            bc.KG_REL_TIME.update(_rt)
        check("tra lai khai bao -> sach", bc._check_kg(DB, {}, "FAC01") == [])
        mut("canh mang factory DJVN1 trong DB TMS",
            "UPDATE mes_core.kg_edge SET factory = 'DJVN1' WHERE rel = 'ncc_da_nhap'",
            "UPDATE mes_core.kg_edge SET factory = 'FAC01' WHERE rel = 'ncc_da_nhap'",
            "kg_edge")

        # ---- B37: pha canh luot quet po_quet_tram (A = 17/09 ca 1 n 3, B = 17/09 ca 2 n 2, C = 18/09 ca 1 n 1)
        qt = q("SELECT string_agg(concat_ws(':', first_date, shift, shift_defaulted, n_rows), ',' ORDER BY first_date, "
               "shift) FROM mes_core.kg_edge WHERE rel = 'po_quet_tram'")
        check("nen po_quet_tram A/B/C %s" % qt, qt == ["2026-09-17:D001001:f:3,2026-09-17:D001002:f:2,2026-09-18:D001001:f:1"])
        check("nen cong nguoc 0/0, 6 = 6 %s" % st.get("kg_sum"), (st.get("kg_sum") or {}).get("po_quet_tram") == (0, 0, 6, 6, 0))
        # B38: fact_defect 7 dong; po_co_loi 3 (2000, 3000, 3001), hien tuong 1, linh kien 3
        check("nen cong nguoc loi %s" % st.get("kg_sum"),
              {k: v for k, v in (st.get("kg_sum") or {}).items() if k in ("po_co_loi", "loi_hien_tuong", "loi_linh_kien")}
              == {"po_co_loi": (0, 0, 3, 3, 4), "loi_hien_tuong": (0, 0, 1, 1, 6), "loi_linh_kien": (0, 0, 3, 3, 4)})
        E = "UPDATE mes_core.kg_edge SET "
        QA = " WHERE rel = 'po_quet_tram' AND shift = 'D001001' AND first_date = '2026-09-17'"
        QB = " WHERE rel = 'po_quet_tram' AND shift = 'D001002'"
        QC = " WHERE rel = 'po_quet_tram' AND first_date = '2026-09-18'"
        INS_B = ("INSERT INTO mes_core.kg_edge VALUES ('FAC01', 'danh_muc', 'po', 500, 'po_quet_tram', 'work_station', "
                 "100, 2, '2026-09-17', '2026-09-17', 'su_kien', NULL, 'D001002', false)")
        LECH, CONG = "kg_edge lech phep tinh lai doc lap", "kg_edge po_quet_tram cong nguoc sum(n_rows) theo " \
                                                          "(first_date, shift, src_id, dst_id) != count(*) fact_production_scan"
        mut("quet: n_rows + 1", E + "n_rows = n_rows + 1" + QA, E + "n_rows = n_rows - 1" + QA, LECH, CONG + ": 1 nhom")
        mut("quet: xoa canh B", "DELETE FROM mes_core.kg_edge" + QB, INS_B,
            "kg_edge po po_quet_tram work_station 2 canh != 3", LECH, CONG)
        mut("quet: nhan doi canh C -> trung khoa",
            "INSERT INTO mes_core.kg_edge SELECT * FROM mes_core.kg_edge" + QC,
            "DELETE FROM mes_core.kg_edge WHERE ctid IN (SELECT max(ctid) FROM mes_core.kg_edge" + QC + ")",
            "kg_edge trung (src_type, src_id, rel, dst_type, dst_id[, first_date muc ngay], shift, shift_defaulted, "
            "level): 1 dong thua", CONG)
        mut("quet: doi shift B", E + "shift = 'D001009'" + QB,
            E + "shift = 'D001002' WHERE rel = 'po_quet_tram' AND shift = 'D001009'", LECH, CONG)
        mut("quet: lat shift_defaulted A", E + "shift_defaulted = NOT shift_defaulted" + QA,
            E + "shift_defaulted = NOT shift_defaulted" + QA, LECH)
        mut("quet: dich ngay C", E + "first_date = first_date + 1, last_date = last_date + 1" + QC,
            E + "first_date = first_date - 1, last_date = last_date - 1 WHERE rel = 'po_quet_tram' "
            "AND first_date = '2026-09-19'", LECH, CONG)
        mut("quet: last != first", E + "last_date = last_date + 1" + QC, E + "last_date = first_date" + QC,
            "kg_edge FAC01 po_quet_tram: 1/3 canh muc ngay first_date NULL hoac last_date khac first_date", LECH)
        mut("quet: first NULL", E + "first_date = NULL" + QC,
            E + "first_date = '2026-09-18' WHERE rel = 'po_quet_tram' AND first_date IS NULL",
            "kg_edge FAC01 po_quet_tram: 1/3 canh muc ngay first_date NULL hoac last_date khac first_date",
            "kg_edge FAC01 po_quet_tram: 1/3 canh su kien thieu first_date/last_date", LECH)
        mut("rel cu po_tren_line gan shift", E + "shift = 'D001001' WHERE rel = 'po_tren_line'",
            E + "shift = NULL WHERE rel = 'po_tren_line'",
            "kg_edge FAC01 po_tren_line: 1 canh rel khong theo ngay mang shift/shift_defaulted", LECH)
        mut("rel cu po_lam_model gan shift_defaulted", E + "shift_defaulted = false WHERE rel = 'po_lam_model'",
            E + "shift_defaulted = NULL WHERE rel = 'po_lam_model'",
            "kg_edge FAC01 po_lam_model: 1 canh rel khong theo ngay mang shift/shift_defaulted")
        mut("quet: gop hai ca cong don (B vao A)", E + "n_rows = n_rows + 2" + QA + "; DELETE FROM mes_core.kg_edge" + QB,
            E + "n_rows = n_rows - 2" + QA + "; " + INS_B,
            "kg_edge po po_quet_tram work_station 2 canh != 3", LECH, CONG)
        mut("quet: tram khong ton tai", E + "dst_id = 999" + QC,
            E + "dst_id = 100 WHERE rel = 'po_quet_tram' AND dst_id = 999",
            "kg_edge 1 canh tro nut khong ton tai (po:500:po_quet_tram:work_station:999)", LECH, CONG)
        _rt = dict(bc.KG_REL_TIME)
        try:
            del bc.KG_REL_TIME["po_quet_tram"]
            e = bc._check_kg(DB, {}, "FAC01")
            check("rut po_quet_tram khoi KG_REL_TIME -> SAI %s" % e,
                  has(e, "kg_edge quan he po_quet_tram chua khai loai moc thoi gian (KG_REL_TIME)", LECH))
        finally:
            bc.KG_REL_TIME.clear()
            bc.KG_REL_TIME.update(_rt)
        check("tra lai po_quet_tram -> sach", bc._check_kg(DB, {}, "FAC01") == [])

        # ---- dot bien core_98_kg.sql -> --check SAI
        smut = [
            ("bo dieu kien nha may process->line",   # MHM-P2b1: canh cay sinh boi _kg_cay_canh_sql (JOIN / ON hai dong)
             "JOIN public.t_md_line p\n      ON p.line_id = c.line_id AND p.i_factory_code = c.line_i_factory_code",
             "JOIN public.t_md_line p\n      ON p.line_id = c.line_id", ("kg_edge line chua process",)),
            ("bom dem count(*) thay DISTINCT top", "count(DISTINCT b.top_material_id)", "count(*)",
             ("kg_edge lech phep tinh lai doc lap",)),
            ("bom level max thay min", "min(b.level)", "max(b.level)", ("kg_edge lech phep tinh lai doc lap",)),
            ("PO bo loc line noi duoc", "WHERE o.line_code IS NOT NULL", "",
             ("kg_edge po po_tren_line line", "canh tro nut khong ton tai")),
            ("ncc dem DISTINCT ngay", "count(*), min(m.date)", "count(DISTINCT m.date), min(m.date)",
             ("kg_edge lech phep tinh lai doc lap",)),
            ("nut vat tu lay ten = ma", "material_code::text, material_name::text",
             "material_code::text, material_code::text", ("kg_node lech phep tinh lai doc lap",)),
            ("bo nut doi tac", "SELECT 'partner', partner_id::bigint", "SELECT 'partner', partner_id::bigint WHERE false AND",
             ()),
            # B36
            ("PO chi ngay ke hoach", "least(o.plan_date, o.actual_start::date, o.actual_end::date)", "o.plan_date",
             ("kg_edge lech phep tinh lai doc lap",), 2),
            ("cay chi ngay cha", "greatest(c.i_dte_log_i, p.i_dte_log_i)::date", "p.i_dte_log_i::date",
             ("kg_edge lech phep tinh lai doc lap",), len(bc.KG_TREE)),   # MHM-P2b1: moi canh cay (8 to chuc + cay moi)
            ("bom max thay min valid_from", "min(f.valid_from)", "max(f.valid_from)",
             ("kg_edge lech phep tinh lai doc lap",)),
            ("bo dieu kien u > i", "c.i_state = 'DELETED' AND c.i_dte_log_u > c.i_dte_log_i", "c.i_state = 'DELETED'",
             ("kg_edge lech phep tinh lai doc lap",), len(bc.KG_TREE)),
            ("PO time_kind hieu_luc", "'su_kien', NULL\n    FROM mes_core_new.fact_production_order o\n    WHERE o.line_code",
             "'hieu_luc', NULL\n    FROM mes_core_new.fact_production_order o\n    WHERE o.line_code",
             ("kg_edge FAC01 po_tren_line: 1 canh time_kind la hieu_luc (khai su_kien)",)),
            ("ncc bo ngay (su kien thieu)", "count(*), min(m.date),\n           max(m.date), 'su_kien'",
             "count(*), NULL::date,\n           max(m.date), 'su_kien'",
             ("kg_edge FAC01 ncc_da_nhap: 1/1 canh su kien thieu",)),
        ]
        for name, old, new, wants, *cnt in smut:
            if name == "bo nut doi tac":
                # thay bang cach them WHERE false vao nhanh partner
                old = ("SELECT 'partner', partner_id::bigint, partner_code::text, national_name::text, state::text\n"
                       "    FROM mes_core_new.dim_partner")
                new = old + " WHERE false"
                wants = ("kg_node partner 0 nut != bang nguon 1 dong", "canh tro nut khong ton tai")
            d = mutated_sql_dir(tmp, re.sub(r"\W+", "_", name), old, new, *cnt)
            if d is None:
                check("dot bien SQL '%s': khong tim thay doan can sua" % name, False)
                continue
            try:
                build_da_ghep(d)
                e = bc.check_db(DB, "FAC01")
                check("dot bien SQL '%s' -> --check SAI %s" % (name, e), e != [] and has(e, *wants))
            except bc.CoreError as ex:
                check("dot bien SQL '%s' dung loi %s" % (name, str(ex)[-200:]), False)
        # ---- B38: dot bien core_98_kg_n2.sql (chi INSERT dau — po_co_loi — tru khi ghi so lan) -> --check SAI
        PCL = "kg_edge po_co_loi cong nguoc sum(n_rows)"
        n2mut = [
            ("n2 dem sum(qty) thay count(*)", "count(*)::bigint", "sum(d.qty)::bigint",
             ("kg_edge lech phep tinh lai doc lap", PCL)),
            ("n2 bo loc MANUAL", "(d.level = 'part' OR d.input_type = 'MANUAL') AND", "",
             ("kg_edge lech phep tinh lai doc lap", PCL)),
            ("n2 level hang product", "d.level::text\nFROM", "'product'::text\nFROM",
             ("kg_edge trung", "kg_edge lech phep tinh lai doc lap", PCL)),
            ("n2 bo dieu kien nha may PO", "d.po_factory_code = d.factory AND", "",
             ("kg_edge lech phep tinh lai doc lap", PCL)),
            ("n2 dong khong ngay van canh", "WHERE d.date IS NOT NULL AND", "WHERE",
             ("kg_edge FAC01 po_co_loi: 1/4 canh muc ngay first_date NULL", "kg_edge lech phep tinh lai doc lap")),
            ("n2 bo level o ca ba INSERT (level NULL)", "       d.level::text\nFROM", "       NULL::text\nFROM",
             ("canh thieu level", "kg_edge lech phep tinh lai doc lap"), 3),
        ]
        for name, old, new, wants, *cnt in n2mut:
            d = mutated_sql_dir(tmp, re.sub(r"\W+", "_", name), old, new, *(cnt or [1]), fname="core_98_kg_n2.sql")
            if d is None:
                check("dot bien SQL '%s': khong tim thay doan can sua" % name, False)
                continue
            try:
                build_da_ghep(d)
                e = bc.check_db(DB, "FAC01")
                check("dot bien SQL '%s' -> --check SAI %s" % (name, e), e != [] and has(e, *wants))
            except bc.CoreError as ex:
                check("dot bien SQL '%s' dung loi %s" % (name, str(ex)[-200:]), False)
        # ---- B39: dot bien core_98_kg_n3.sql (chi INSERT dau — may_dung — tru khi ghi so lan / doan rieng) -> SAI
        MDC = "kg_edge may_dung cong nguoc sum(n_rows)"
        n3mut = [
            ("n3 bo is_valid", "WHERE l.is_valid AND l.scope = 'machine' AND l.equipment_code IS NOT NULL AND "
             "l.line_code", "WHERE l.scope = 'machine' AND l.equipment_code IS NOT NULL AND l.line_code",
             ("kg_edge lech phep tinh lai doc lap", MDC)),
            ("n3 dem sum(minutes) thay count(*)", "count(*)::bigint", "sum(l.minutes)::bigint",
             ("kg_edge lech phep tinh lai doc lap", MDC)),
            ("n3 bo loc scope line_dung_vi", "l.scope = 'production' AND l.line_code IS NOT NULL AND l.cause_name",
             "l.line_code IS NOT NULL AND l.cause_name",
             ("kg_edge lech phep tinh lai doc lap", "kg_edge line_dung_vi cong nguoc sum(n_rows)")),
            ("n3 n_rows + 1", "count(*)::bigint", "count(*)::bigint + 1", ("kg_edge lech phep tinh lai doc lap", MDC)),
            ("n3 gop theo tung dong (dong lap)", "GROUP BY l.line_id, l.equipment_id, l.date, l.shift, l.shift_defaulted",
             "GROUP BY l.line_id, l.equipment_id, l.date, l.shift, l.shift_defaulted, l.src_id",
             ("kg_edge trung", "kg_edge lech phep tinh lai doc lap")),
            ("n3 shift NULL o ca bon rel", "       l.shift::text,", "       NULL::text,",
             ("canh muc ngay thieu shift/shift_defaulted", "kg_edge lech phep tinh lai doc lap"), 4),
            ("n3 level khac NULL", "       NULL::text\nFROM mes_core_new.fact_loss_time",
             "       'product'::text\nFROM mes_core_new.fact_loss_time",
             ("kg_edge FAC01 may_dung: 1 canh rel khong phai loi mang level", "kg_edge lech phep tinh lai doc lap")),
            ("n3 WHERE lech (bo dieu kien chuyen may_dung)", " AND l.line_code IS NOT NULL\nGROUP BY l.line_id, "
             "l.equipment_id", "\nGROUP BY l.line_id, l.equipment_id", ("canh gay", "kg_edge lech phep tinh lai doc lap")),
        ]
        for name, old, new, wants, *cnt in n3mut:
            d = mutated_sql_dir(tmp, re.sub(r"\W+", "_", name), old, new, *(cnt or [1]), fname="core_98_kg_n3.sql")
            if d is None:
                check("dot bien SQL '%s': khong tim thay doan can sua" % name, False)
                continue
            try:
                build_da_ghep(d)
                e = bc.check_db(DB, "FAC01")
                check("dot bien SQL '%s' -> --check SAI %s" % (name, e), e != [] and has(e, *wants))
            except bc.CoreError as ex:
                check("dot bien SQL '%s' dung loi %s" % (name, str(ex)[-200:]), False)
        old = "    FROM mes_core_new.dim_loss_cause"
        d = mutated_sql_dir(tmp, "bo_nut_loss_cause", old, old + " WHERE false")
        if d is None:
            check("dot bien SQL 'bo nut loss_cause': khong tim thay doan can sua", False)
        else:
            build_da_ghep(d)
            e = bc.check_db(DB, "FAC01")
            check("dot bien SQL 'bo nut loss_cause' -> --check SAI %s" % e,
                  has(e, "kg_node loss_cause 0 nut != bang nguon 1 dong", "canh tro nut khong ton tai"))
        bc.build_db(DB, "FAC01")
        check("dung lai SQL that -> sach", bc.check_db(DB, "FAC01") == [])
        g = q("SELECT string_agg(concat_ws(':', rel, src_id, dst_id, n_rows), ',' ORDER BY rel, src_id, dst_id) "
              "FROM mes_core.kg_edge WHERE rel IN ('may_dung', 'may_dung_vi', 'line_dung', 'line_dung_vi')")
        check("B39 nen dung may: chong lan n 2, am khong canh, may khong chuyen chi _vi %s" % g,
              g == ["line_dung:500:1:1,line_dung_vi:1:90:1,may_dung:1:32:2,may_dung_vi:32:90:2,may_dung_vi:33:90:1"])
        b39_tester(T, q)

        # ---- walk qua sun_core: vong BOM khong treo, khong nhay sang DJVN
        H = Hoi(cname, tmp)
        check("dung sun_core -> 0", H.run() == 0)
        sst = {}
        e = bsc.check_errs(sst)
        check("sun_core --check sach %s" % e, e == [])
        rc, out, err = H.reader(bsc.walk_sql("FAC01", "material", 43, steps=10))
        check("tu tro 43 -> 43, 10 buoc: chi {material:43} %s %s" % (out, err),
              rc == 0 and set(out.splitlines()) == {"material:43"})
        rc, out, err = H.reader(bsc.walk_sql("FAC01", "material", 41, steps=4))
        got = set(out.splitlines())
        check("vong 40<->41: tu 41 toi 40, 42 %s %s" % (sorted(got), err),
              rc == 0 and {"material:40", "material:41", "material:42"} <= got)
        rc, out, err = H.reader(bsc.walk_sql("DJVN1", "material", 40, steps=6))
        got = set(out.splitlines())
        check("DJVN tu material:40 khong thay nut chi TMS co (41, 42, 43, partner 60) %s %s" % (sorted(got), err),
              rc == 0 and not got & {"material:41", "material:42", "material:43", "partner:60"})
        rc, out, err = H.reader(bsc.walk_sql("FAC01", "line", 1, steps=0))
        check("0 buoc -> chi nut dau %s" % out, rc == 0 and out.splitlines() == ["line:1"])
        rc, out, err = H.reader(bsc.walk_sql("FAC01", "line' OR '1'='1", 1))
        check("loai nut co dau nhay: khong loi SQL, khong di dau %s %s" % (out, err),
              rc == 0 and out.splitlines() == ["line' OR '1'='1:1"])
        # Bien bigint chay that: khong ngoac thi -9223372036854775808::bigint tran (:: lien ket truoc dau tru)
        for edge in (-(2 ** 63), 2 ** 63 - 1):
            rc, out, err = H.reader(bsc.walk_sql("FAC01", "line", edge, steps=2))
            check("ma nut bien bigint %d chay that -> chi nut dau %s %s" % (edge, out, err),
                  rc == 0 and out.splitlines() == ["line:%d" % edge])

        # ---- id trung trong raw: dung xong, --check SAI
        T.ins("t_md_line", line_id=1, part_id=1, i_code="L01", i_name="l1 lap", i_state="RUNNING")
        try:
            bc.build_db(DB, "FAC01")
            built = True
        except bc.CoreError as ex:
            built = False
            print("   build loi:", str(ex)[-300:])
        e = bc.check_db(DB, "FAC01") if built else []
        check("line 1 lap trong raw -> dung xong, --check SAI trung nut %s" % e,
              built and has(e, "kg_node trung (node_type, node_id)"))
        check("line 1 lap -> main --check 1", built and bc.main(["--check", "--source", "TMS"]) == 1)
        q("DELETE FROM public.t_md_line WHERE line_id = 1 AND i_name = 'l1 lap'")
        # id trung giua hai nha may trong CUNG DB raw (dong FAC02 lot vao raw TMS)
        T.ins("t_partner_code", i_partner_code_id=60, i_factory_code="FAC02",
              i_code="PTX", i_national_name="NCC FAC02", i_state="RUNNING")
        try:
            bc.build_db(DB, "FAC01")
            e = bc.check_db(DB, "FAC01")
            check("doi tac 60 FAC02 lot vao raw TMS -> --check SAI %s" % e, e != [])
        except bc.CoreError as ex:
            check("doi tac 60 FAC02 lot vao raw TMS -> dung loi %s" % str(ex)[-200:], False)
        q("DELETE FROM public.t_partner_code WHERE i_factory_code = 'FAC02'")
        bc.build_db(DB, "FAC01")
        check("bo dong lap -> sach", bc.check_db(DB, "FAC01") == [])
        # ---- B38 tester vong 1: loi ban trong raw -> dung xong, --check sach, canh dung quy uoc
        ins = T.ins
        pd = lambda pid, **kw: ins("t_process_defect", process_defect_id=pid, **dict(dict(  # noqa: E731
            workstation_id=100, symptom_detail_id=70, symptom_detail_code="FAC01", i_prod_order_plan_id=500,
            defect_date="2026-09-21", shift="D001001", input_type="MANUAL", i_state="RUNNING"), **kw))
        pa = lambda pid, **kw: ins("t_part_defect", part_defect_id=pid, **dict(dict(  # noqa: E731
            line_id=1, process_id=10, workstation_id=100, material_id=40, prod_order_id=500, defect_qty=1,
            defect_date="2026-09-21", shift="D001001", defect_reason="R", action="A", i_state="RUNNING"), **kw))
        # qty am / 0: van la dong loi -> n_rows dem dong (quy uoc B38), khong phai so luong
        pa(3100, defect_qty=-3)
        pa(3101, defect_qty=0)
        pd(2100)
        ins("t_model_process_defect", process_defect_id=2100, defect_qty=0)
        # linh kien khong vat tu (NULL) / vat tu nha may khac: po_co_loi co, loi_linh_kien khong
        pa(3102, material_id=None, defect_date="2026-09-22")
        pa(3103, material_factory_code="DJVN1", defect_date="2026-09-22")
        # thanh pham hien tuong NULL / hien tuong nha may khac: po_co_loi co, loi_hien_tuong khong
        pd(2101, symptom_detail_id=None, defect_date="2026-09-23")
        pd(2102, symptom_detail_code="DJVN1", defect_date="2026-09-23")
        # PO so lenh NULL van la PO that (TMS 51 dong) -> po_co_loi van co, nut PO ma NULL
        ins("t_md_production_order", i_prod_order_id=505, i_prod_order_no=None, line_id=1, model_id=42,
            i_plan_date="2026-09-24", i_prod_status="D019001", i_po_type="D020001", i_plan_qty=1, i_state="RUNNING")
        pd(2103, i_prod_order_plan_id=505, defect_date="2026-09-24")
        pa(3104, prod_order_id=505, defect_date="2026-09-24")
        # B39 vong 2 (B37b(1)): luot quet tro PO 505 cua DJVN1 (trung id PO 505 TMS so lenh NULL) -> KHONG gan cho PO TMS;
        # luot tro PO 505 TMS thi co canh
        T.scan(3070, i_prod_order_id=505, i_prod_order_factory_code="DJVN1", i_scan_date="2026-09-24",
               i_scan_time="2026-09-24 10:00")
        T.scan(3071, i_prod_order_id=505, i_scan_date="2026-09-25", i_scan_time="2026-09-25 10:00")
        # PO nha may NULL -> khong po_co_loi, van loi_hien_tuong
        pd(2104, i_prod_order_plan_factory_code=None, defect_date="2026-09-25")
        # ranh gioi nam: chi defect_time 31/12 23:59 va 01/01 00:01 (khong +7 gio), defect_date uu tien hon time
        pd(2105, defect_date=None, defect_time="2025-12-31 23:59")
        pd(2106, defect_date=None, defect_time="2026-01-01 00:01")
        pd(2107, defect_date="2025-12-31", defect_time="2026-01-01 03:00")
        # ca rong / ca la: giu nguyen nguon, khong gom ve ca 1, shift_defaulted false
        pa(3105, shift="", defect_date="2026-09-26")
        pa(3106, shift="XYZ", defect_date="2026-09-26")
        bc.build_db(DB, "FAC01")
        s38 = {}
        e = bc.check_db(DB, "FAC01", s38)
        check("B38 tester: qty am/0, khong vat tu, hien tuong NULL, PO so NULL, ranh gioi nam, ca la -> --check sach %s"
              % e, e == [])
        eq = lambda rel, cond: q(  # noqa: E731
            "SELECT coalesce(string_agg(concat_ws(':', src_type, src_id, dst_type, dst_id, first_date, "
            "coalesce(shift, '-'), shift_defaulted, level, n_rows), ',' ORDER BY src_type, src_id, dst_type, dst_id, "
            "first_date, shift, level), '-') FROM mes_core.kg_edge WHERE rel = '%s' AND %s" % (rel, cond))
        g = eq("po_co_loi", "first_date = '2026-09-21'")
        check("qty -3 / 0 (part) + model qty 0 (product) van la dong loi: n_rows 2 part, 1 product %s" % g,
              g == ["po:500:work_station:100:2026-09-21:D001001:f:part:2,"
                    "po:500:work_station:100:2026-09-21:D001001:f:product:1"])
        g = eq("po_co_loi", "first_date = '2026-09-22'") + eq("loi_linh_kien", "first_date = '2026-09-22'")
        check("linh kien khong vat tu / vat tu nha may khac: po_co_loi n 2, khong loi_linh_kien %s" % g,
              g == ["po:500:work_station:100:2026-09-22:D001001:f:part:2", "-"])
        g = eq("po_co_loi", "first_date = '2026-09-23'") + eq("loi_hien_tuong", "first_date = '2026-09-23'")
        check("thanh pham hien tuong NULL / nha may khac: po_co_loi n 2, khong loi_hien_tuong %s" % g,
              g == ["po:500:work_station:100:2026-09-23:D001001:f:product:2", "-"])
        g = eq("po_co_loi", "src_id = 505")
        check("PO 505 so lenh NULL van co po_co_loi (product + part) %s" % g,
              g == ["po:505:work_station:100:2026-09-24:D001001:f:part:1,"
                    "po:505:work_station:100:2026-09-24:D001001:f:product:1"])
        g = q("SELECT coalesce(string_agg(concat_ws(':', src_id, dst_id, first_date, n_rows), ',' ORDER BY first_date), "
              "'-') FROM mes_core.kg_edge WHERE rel = 'po_quet_tram' AND src_id = 505")
        check("PO 505 so lenh NULL: luot tro PO 505 DJVN1 khong canh, chi luot TMS 25/09 %s" % g,
              g == ["505:100:2026-09-25:1"])
        check("nut PO 505 ma NULL", q("SELECT coalesce(code, '-') FROM mes_core.kg_node WHERE node_type = 'po' "
                                      "AND node_id = 505") == ["-"])
        g = eq("po_co_loi", "first_date = '2026-09-25'") + eq("loi_hien_tuong", "first_date = '2026-09-25'")
        check("PO nha may NULL: khong po_co_loi, van loi_hien_tuong %s" % g,
              g == ["-", "work_station:100:symptom:70:2026-09-25:D001001:f:product:1"])
        g = eq("loi_hien_tuong", "first_date IN ('2025-12-31', '2026-01-01')")
        check("ranh gioi nam: 31/12 n 2 (23:59 + defect_date uu tien), 01/01 n 1 %s" % g,
              g == ["work_station:100:symptom:70:2025-12-31:D001001:f:product:2,"
                    "work_station:100:symptom:70:2026-01-01:D001001:f:product:1"])
        g = eq("loi_linh_kien", "first_date = '2026-09-26'")
        check("ca rong / ca la giu nguyen, hai canh, shift_defaulted false %s" % g,
              g == ["work_station:100:material:40:2026-09-26::f:part:1,"
                    "work_station:100:material:40:2026-09-26:XYZ:f:part:1"])
        # ---- SET jit = off (KG_CHECK_PLAN) khong lan sang cau sau trong phien psql giu mo (B05r RESET ALL)
        jit0 = lr.psql("SELECT current_setting('jit')", DB)
        with bc._check_session(DB) as ses:
            check("phien kiem giu mo duoc tao", ses is not None and bc._SESSION[0] is ses)
            a1 = bc._psql(bc.KG_CHECK_PLAN + "SELECT current_setting('jit')", DB)
            a2 = bc._psql("SELECT current_setting('jit')", DB)
            a3 = bc._psql(bc.CAL_CHECK_PLAN + bc.KG_CHECK_PLAN + "SELECT current_setting('enable_nestloop')", DB)
            a4 = bc._psql("SELECT current_setting('enable_nestloop') || current_setting('jit')", DB)
            one = ses.n if ses is not None else -1
        check("jit: cau co KG_CHECK_PLAN off, cau sau tro ve mac dinh %s (%s %s)" % (jit0, a1, a2),
              a1 == ["off"] and a2 == jit0 and one == 4)
        check("enable_nestloop + jit khong lan %s %s" % (a3, a4), a3 == ["off"] and a4 == ["on" + jit0[0]])
        # KG_EDGE_SUM bieu thuc la: co '%' / {s} / chu hoa -> van chay, sach; bieu thuc khong {a} -> SAI co thong bao
        _sum0 = bc.KG_EDGE_SUM
        try:
            bc.KG_EDGE_SUM = tuple(
                (r, f, tuple((k, "CASE WHEN {a}.shift LIKE 'D%' THEN {a}.shift ELSE {a}.shift END") if k == "shift"
                             else (k, v) for k, v in pr), w) if r == "loi_linh_kien" else (r, f, pr, w)
                for r, f, pr, w in _sum0)
            e = bc._check_kg(DB, {}, "FAC01")
            check("KG_EDGE_SUM bieu thuc co LIKE 'D%%' -> van sach %s" % e, e == [])
            bc.KG_EDGE_SUM = tuple(
                (r, f, tuple((k, "coalesce({a}.part_material_id, (SELECT min(o.po_id) FROM {s}.fact_production_order o "
                                 "WHERE false))") if k == "dst_id" else (k, v) for k, v in pr), w)
                if r == "loi_linh_kien" else (r, f, pr, w) for r, f, pr, w in _sum0)
            e = bc._check_kg(DB, {}, "FAC01")
            check("KG_EDGE_SUM bieu thuc co {s} + truy van con -> van sach %s" % e, e == [])
            bc.KG_EDGE_SUM = tuple(
                (r, f, tuple((k, "lower(level)") if k == "level" else (k, v) for k, v in pr), w)
                if r == "loi_linh_kien" else (r, f, pr, w) for r, f, pr, w in _sum0)
            e = bc._check_kg(DB, {}, "FAC01")
            check("KG_EDGE_SUM bieu thuc khong {a} -> SAI 'khong cong nguoc duoc' chu khong vo %s" % e,
                  has(e, "kg_edge loi_linh_kien: khong cong nguoc duoc ve fact_defect"))
            bc.KG_EDGE_SUM = tuple(
                (r, f, tuple((k, "{a}.shift || '{x}'") if k == "shift" else (k, v) for k, v in pr), w)
                if r == "loi_linh_kien" else (r, f, pr, w) for r, f, pr, w in _sum0)
            try:
                e = bc._check_kg(DB, {}, "FAC01")
                crash = None
            except Exception as ex:  # noqa: BLE001
                crash = ex
            check("KG_EDGE_SUM bieu thuc co ngoac nhon la '{x}' -> khong vo --check (%r)" % (crash,), crash is None)
        finally:
            bc.KG_EDGE_SUM = _sum0
        check("tra lai KG_EDGE_SUM -> sach", bc._check_kg(DB, {}, "FAC01") == [])
        # DJVN go-live 06/2026: loi 31/05 khong canh, 01/06 co canh
        for pid, d in ((3102, "2026-05-31"), (3103, "2026-06-01")):
            D.ins("t_part_defect", part_defect_id=pid, line_id=1, process_id=10, workstation_id=100, material_id=40,
                  prod_order_id=500, defect_qty=1, defect_date=d, shift="D001001", defect_reason="R", action="A",
                  i_state="RUNNING")
        bc.build_db(DJVN, "DJVN1")
        e = bc.check_db(DJVN, "DJVN1")
        g = D.q("SELECT coalesce(string_agg(DISTINCT first_date::text, ','), '-') FROM mes_core.kg_edge "
                "WHERE rel IN ('po_co_loi', 'loi_linh_kien') AND first_date BETWEEN '2026-05-01' AND '2026-06-30'")
        check("DJVN go-live: 31/05 khong canh, 01/06 co canh, --check sach %s %s" % (g, e), e == [] and g == ["2026-06-01"])
        D.q("DELETE FROM public.t_part_defect WHERE part_defect_id IN (3102, 3103)")
        bc.build_db(DJVN, "DJVN1")
        q("DELETE FROM public.t_process_defect WHERE process_defect_id BETWEEN 2100 AND 2107; "
          "DELETE FROM public.t_model_process_defect WHERE process_defect_id = 2100; "
          "DELETE FROM public.t_part_defect WHERE part_defect_id BETWEEN 3100 AND 3106; "
          "DELETE FROM public.t_md_production_order WHERE i_prod_order_id = 505; "
          "DELETE FROM public.t_production_scan WHERE i_scan_id IN (3070, 3071)")
        bc.build_db(DB, "FAC01")
        check("B38 tester: bo du lieu them -> sach", bc.check_db(DB, "FAC01") == [])
        _ = DJVN, D
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


_ENV0 = {k: os.environ.get(k) for k in SAVED_KEYS}
if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env(_ENV0)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
