# -*- coding: utf-8 -*-
"""MUSE-R-P4-GHEP-V3 — test cham cheo (M2) cho bai MUSE-MHM-P4-GHEP-V3.
Ky vong lay tu de bai cham + de bai goc: hau to am/pm la chuyen cua dang gio,
ap cho moi ngon ngu qua cau hinh yaml; '8h'/'08:00'/gio Han giu dung gio.
Cac cau duoi day KHONG co trong test moi cua bai (10am/10pm/8 AM/12 AM):
gia tri gio khac, canh gioi 12 PM/12:30 AM, vi 8h30/08:00, ko 9 gio.
Chay: cd Backend && ../.venv/bin/python tests/test_rv_MHM_P4_GHEP_V3.py
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')))

from app.planner import thoi_gian_ghep as tg  # noqa: E402

HOM = date(2026, 10, 21)
LOI = []


def check(ten, dk, got=None):
    if not dk:
        LOI.append(ten)
        print('SAI ', ten, '-> %r' % (got,))


# Parse qua mau yaml (khong sao regex san pham): moc cuoi / moc dau phai ra HH:MM dung.
f = tg.parse('Dem serial from this morning to 11pm', today=HOM)
check('rv en to 11pm', f is not None and f['moc_cuoi'] == '23:00', f)
f = tg.parse('Dem serial from 12 PM to now', today=HOM)
check('rv en from 12 PM', f is not None and f['neo_dau'] == '12:00' and f['moc_cuoi'] == 'bay_gio', f)
f = tg.parse('Dem serial from 12:30 AM to now', today=HOM)
check('rv en from 12:30 AM', f is not None and f['neo_dau'] == '00:30' and f['moc_cuoi'] == 'bay_gio', f)
f = tg.parse('Dem serial from this morning to 9am', today=HOM)
check('rv en to 9am', f is not None and f['moc_cuoi'] == '09:00', f)
f = tg.parse('Dem serial may EOLE 1 tu sang den 8h30', today=HOM)
check('rv vi den 8h30', f is not None and f['moc_cuoi'] == '08:30', f)
f = tg.parse('Dem serial may EOLE 1 tu sang den 08:00', today=HOM)
check('rv vi den 08:00', f is not None and f['moc_cuoi'] == '08:00', f)
f = tg.parse('TMS \uc624\ub298 \uc544\uce68\ubd80\ud130 9\uc2dc\uae4c\uc9c0', today=HOM)
check('rv ko den 9 gio', f is not None and f['moc_cuoi'] == '09:00', f)
f = tg.parse('TMS 9\uc2dc\ubd80\ud130 \uc9c0\uae08\uae4c\uc9c0 \uc0dd\uc0b0\ub7c9', today=HOM)
check('rv ko tu 9 gio', f is not None and f['neo_dau'] == '09:00' and f['moc_cuoi'] == 'bay_gio', f)

# Ham chuyen gio truc tiep (tang da sua): hau to khong phu thuoc ngon ngu cau,
# chi phu thuoc dang gio; cac dang khong hau to giu nguyen.
# Goi boc try: tren ma TRUOC ham con doi tham so lang nen se SAI gon (khong crash),
# tren ma SAU (ma duoc cham) phai DAT het.
def gio(chuoi):
    try:
        return tg._gio_tu_chuoi(chuoi)
    except Exception:
        return None


for chuoi, ky in [('11pm', '23:00'), ('12pm', '12:00'), ('12am', '00:00'),
                   ('8h', '08:00'), ('08:00', '08:00'), ('10pm', '22:00')]:
    check('rv gio %s' % chuoi, gio(chuoi) == ky, gio(chuoi))

print('DAT' if not LOI else 'HONG - %d loi' % len(LOI))
print('%s %s %d loi' % ('CO LOI' if LOI else 'DAT', '—', len(LOI)))
sys.exit(1 if LOI else 0)
