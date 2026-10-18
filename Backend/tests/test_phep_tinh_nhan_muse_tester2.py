# -*- coding: utf-8 -*-
"""Ca pha vong 2 cua tester cho MUSE-C3 (phep_tinh nhan hien thi). Khong mang/DB.

Chay: cd Backend && python3 tests/test_phep_tinh_nhan_muse_tester2.py
"""
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
logging.disable(logging.CRITICAL)

import app.ai.phep_tinh as P  # noqa: E402
import app.response_blocks as RB  # noqa: E402
from app.ai import synthesis as S  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI  " + name)


def duyet(kq):
    return " | ".join([kq.get("khong_tinh_duoc") or ""] + list(kq.get("ghi_chu") or []))


# 1 ppm voi o san luong khong doc duoc: sau _doi_nhan_van_ban khong con khoa tho
rows = [{"line": "L1", "defect_qty": 3, "totalActualQty": "abc"}, {"line": "L2", "defect_qty": 2, "totalActualQty": 100}]
for loai in ("ppm", "tren_1000"):
    for lang in ("vi", "en"):
        kq = P.tinh({"loai": loai}, rows, lang=lang)
        txt = S._doi_nhan_van_ban(duyet(kq), lang == "vi", bo_khong_nhan=True)
        check("1 %s %s khong con khoa tho sau doi nhan: %r" % (loai, lang, txt), "totalActualQty" not in txt)
# 2 A1d: ghi chu mac dinh chenh_ky co nhan, vi + en, khong khoa tho
bang = [{"period": "2026-07", "totalActualQty": 10, "planQty": 5}, {"period": "2026-08", "totalActualQty": 7, "planQty": 5}]
for lang, nhan in (("vi", "Thực tế"), ("en", "Actual")):
    kq = P.tinh({"loai": "chenh_ky"}, bang, lang=lang)
    t = duyet(kq)
    check("2 chenh_ky %s ghi chu co nhan %r: %r" % (lang, nhan, t), nhan in t and "totalActualQty" not in t)
# 3 cot khong co trong bang: nhan, dedupe, khong van voi cot la/None/dict
for cot in (None, 5, {"a": 1}, ["x"], "actualQty", "totalActualQty", "%s", "Σ" * 300):
    for loai in ("tong", "chenh_lech", "ty_trong", "trung_binh", "chenh_ky"):
        try:
            kq = P.tinh({"loai": loai, "cot": cot}, [{"line": "a", "x": 1}, {"line": "b", "x": 2}], lang="vi")
            check("3 %s cot=%r tra dict" % (loai, str(cot)[:10]), isinstance(kq, dict))
        except Exception as ex:  # noqa: BLE001
            check("3 %s cot=%r van %r" % (loai, str(cot)[:10], ex), False)
# 4 bang rong / mot dong / trung ten cot
for rws in ([], [{}], [{"actualQty": 1, "actual_qty": 2}], [{"actualQty": None}] * 3):
    for loai in ("tong", "ppm", "chenh_lech", "ty_trong", "trung_binh", "con_thieu_ke_hoach", "chenh_ky"):
        try:
            kq = P.tinh({"loai": loai}, rws, lang="en")
            check("4 %s %d dong tra dict" % (loai, len(rws)), isinstance(kq, dict))
        except Exception as ex:  # noqa: BLE001
            check("4 %s %d dong van %r" % (loai, len(rws), ex), False)
# 5 hai khoa cung nhan trong cung bang -> 'chua ro cot nao' chi mot nhan
kq = P.tinh({"loai": "tong"}, [{"line": "a", "actualQty": 1, "actual_qty": 2, "totalActualQty": 3}], lang="vi")
t = duyet(kq)
check("5 ba khoa cung nhan -> khong lap 'Thực tế, Thực tế': %r" % t, "Thực tế, Thực tế" not in t)
# 6 nhan hong lam column_label tra ve non-str / None
orig = RB.column_label
try:
    for bad in (lambda c, l: None, lambda c, l: 123, lambda c, l: (_ for _ in ()).throw(RuntimeError("x")), lambda c, l: ""):
        RB.column_label = bad
        try:
            kq = P.tinh({"loai": "tong", "cot": "zzz"}, [{"line": "a", "x": 1}], lang="vi")
            check("6 column_label hong van ra ly do: %r" % (kq.get("khong_tinh_duoc"),), isinstance(kq.get("khong_tinh_duoc"), str) and kq.get("khong_tinh_duoc"))
        except Exception as ex:  # noqa: BLE001
            check("6 column_label hong van %r" % ex, False)
finally:
    RB.column_label = orig
# 7 bi_phu_dinh: rac -> False, ngoai le -> True, khong ghi cau hoi vao log
class Boom:
    def __str__(self):
        raise RuntimeError("secret-cau-hoi")


for c in (None, 5, "", [], {}, b"x"):
    check("7 bi_phu_dinh rac %r -> False" % (c,), P.bi_phu_dinh(c, "du_bao_cuoi_ca") is False)
check("7b loai None -> False", P.bi_phu_dinh("đừng dự báo cuối ca", None) is False)
check("7c phu dinh that -> True", P.bi_phu_dinh("đừng dự báo cuối ca", "du_bao_cuoi_ca") is True)
check("7d khong phu dinh -> False", P.bi_phu_dinh("dự báo cuối ca", "du_bao_cuoi_ca") is False)
orig_c = P._cac_khop
try:
    def boom(*a, **k):
        raise ValueError("secret-cau-hoi")
    P._cac_khop = boom
    import io
    h = logging.StreamHandler(io.StringIO())
    lg = logging.getLogger(P.logger.name)
    logging.disable(logging.NOTSET)
    lg.addHandler(h)
    lg.setLevel(logging.DEBUG)
    ok = P.bi_phu_dinh("cau bat ky secret-cau-hoi", "tong")
    log = h.stream.getvalue()
    lg.removeHandler(h)
    logging.disable(logging.CRITICAL)
    check("7e ngoai le -> True", ok is True)
    check("7f log khong chua cau hoi/thong diep loi: %r" % log, "secret-cau-hoi" not in log and "cau bat ky" not in log)
finally:
    P._cac_khop = orig_c
    logging.disable(logging.CRITICAL)

print("%s — %d loi / %d ca" % ("HONG" if fails else "DAT", fails, total))
sys.exit(1 if fails else 0)
