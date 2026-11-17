# -*- coding: utf-8 -*-
"""B53b5 — kiem thu doc lap (tester3, vong 3 — kiem commit 99d8012 sua Decimal trong _so()).

Da xac nhan DUNG (khong lap lai o day, xem _data/bao_cao/B53b5-tester3.md): nhanh Decimal moi
them (isinstance(v, decimal.Decimal) -> float(v), bat ValueError/ArithmeticError) sua dung bug
tester2 tim (Decimal o ten moi plan_qty/actual_production_qty bi loai oan), khong hoi quy T1-T5
cua tester1 / _lay_so cua tester2.

LOI MOI TIM DUOC (khac loai, canh ngay nhanh Decimal vua sua):
  `_so(v)` nhanh `isinstance(v, (int, float))` (dong 111-112 chi_ra_top.py) goi thang `f = float(v)`
  KHONG boc try/except. Voi `float` thi luon an toan (da la so huu han hoac inf/nan, isfinite loc
  sau), nhung voi `int` THUAN (khong phai Decimal) qua lon de bieu dien duoi dang float (vd 10**309,
  vuot max float ~1.7976931348623157e+308) thi CPython nem `OverflowError` ngay tai `float(v)` —
  khac Decimal cung gia tri lon (da duoc bat o nhanh moi bang `except (ValueError, ArithmeticError)`)
  va khac chuoi cung gia tri lon ("1e309" qua float() tra inf, khong nem). Loi nem ra KHONG duoc
  _so() bat, lan thang len _lay_so -> tra_loi -> nguoi goi: ca cau hoi bi vang loi (crash toan bo
  cau tra loi, khong phai chi mot dong tinh sai).

  Khac loai voi ca bien Decimal (B53b5 vong 2/3, da ghi trong docs/ca-bien-thuong-gap.md): o day
  kieu da duoc _so() CHAP NHAN la "so" (int/float), khong phai bi coi la "rac" — nhung mot gia tri
  CU THE trong kieu do (int qua lon) lam ham NEM LOI thay vi tra None nhu phan con lai cua ham da
  cam ket ("So huu han hoac None").

  Muc do: plan_qty / actual_production_qty thuc te hien tai luon la float (oee_service.py,
  wh_service.py tu float(...) truoc khi dua vao result; dw_reader.py ep Decimal->float), va so
  luong san xuat thuc te khong bao gio toi 10**309 -> CHUA LO trong luong du lieu thuc, giong muc
  do cua ca Decimal vong 2. Chi lo khi mot nguon/migrate dua int tho qua lon vao (vd nhan sai don
  vi, hoac loi sinh du lieu test/gia lap).

T1: _so(10**400) PHAI tra None (so "khong doc duoc" theo docstring ham) nhung code NEM OverflowError.
T2: _so(-(10**400)) tuong tu, so am qua lon.
T3: tra_loi qua dong co actual_production_qty = 10**400 (int tho, khong phai Decimal) -> PHAI bo
    dong do (hoac tra None) nhung CA CAU TRA LOI bi crash (ngoai le lan ra ngoai tra_loi).
T4 (doi chung, KHONG phai bug): int lon nhung van trong pham vi float (10**300) phai doc dung, de
    xac nhan day la ca bien o NGUONG qua lon, khong phai moi int deu hong.

Chay: python tests/test_b53b5_tester3.py (tu thu muc Backend). Khong goi Groq / MES / DB.
"""
import copy
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import chi_ra_top as crt  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def an_toan(v):
    try:
        return ("ok", crt._so(v))
    except Exception as e:  # noqa: BLE001 — muon biet co nem loi khong, dung la bug can bat
        return ("loi", type(e).__name__)


CAU_SL = "line nào có sản lượng thấp nhất?"


def t1():
    trang, gt = an_toan(10 ** 400)
    check("T1 _so(10**400) PHAI la None (khong nem loi) nhung tra (%s, %r)" % (trang, gt),
          trang == "ok" and gt is None)


def t2():
    trang, gt = an_toan(-(10 ** 400))
    check("T2 _so(-(10**400)) PHAI la None (khong nem loi) nhung tra (%s, %r)" % (trang, gt),
          trang == "ok" and gt is None)


def t3():
    rows = [{"lineCode": "A", "actual_production_qty": 10 ** 400},
            {"lineCode": "B", "actual_production_qty": 90}]
    try:
        t = crt.tra_loi({"kind": "line", "order": "asc", "metric": "san_luong"}, copy.deepcopy(rows), "vi")
        check("T3 tra_loi qua dong int qua lon PHAI bo dong do va tra B, nhung tra (%s)" % t,
              bool(t) and "B:" in t and "A:" not in t)
    except Exception as e:  # noqa: BLE001
        check("T3 tra_loi qua dong int qua lon PHAI khong crash nhung NEM %s: %s" %
              (type(e).__name__, e), False)


def t4():
    trang, gt = an_toan(10 ** 300)
    check("T4 (doi chung) _so(10**300) van trong pham vi float, PHAI la 1e+300 nhung tra (%s, %r)" %
          (trang, gt), trang == "ok" and gt == 1e300)


t1()
t2()
t3()
t4()

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
if fails == 0:
    print("DAT — 0 loi")
sys.exit(1 if fails else 0)
