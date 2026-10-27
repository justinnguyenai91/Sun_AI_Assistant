# -*- coding: utf-8 -*-
"""MUSE-MHM-P4-GHEP — test don vi rieng (khong qua /analyze) cho dong co thoi gian ghep.
Ky vong lay tu de bai, khong sao chep regex san pham: cac cum 'tu sang toi gio' phai ra
ky ngay tham chieu + neo dau_ca / gio cu the, khong phai hoi_lai; gio ro giu nguyen.
Chay: cd Backend && ../.venv/bin/python tests/test_thoi_gian_ghep.py
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')))

from app.planner import thoi_gian_ghep as tg  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402
tg.bat = lambda: True  # 3.1a: bo nhan cau YAML mac dinh TAT; bo nay thu chinh bo nhan cau nen bat bang monkeypatch

HOM = date(2026, 10, 21)
HQ = date(2026, 10, 20)
LOI = []


def check(ten, dk, got=None):
    if not dk:
        LOI.append(ten)
        print('SAI ', ten, '-> %r' % (got,))


# 1. Ran gioi 06:00: gio mac dinh phai lay tu cau hinh, khong phai so cung trong code moi.
check('mac dinh tu yaml', tg.gio_mac_dinh() == '06:00', tg.gio_mac_dinh())
# 2. Hai cum trong mot cau: cum ghep dau tien van la hom nay, khong bi cum 'hom qua' dung sau keo ve hom qua.
f = tg.parse('Tu sang toi gio dem serial, chieu nay xem lai san luong hom qua', today=HOM)
check('hai cum: cum dau hom nay', f is not None and f['ngay'] == HOM and f['neo_dau'] == 'dau_ca', f)
# 3. Cum nam giua cau dai: van doc duoc, khong can dung dau cau.
f = tg.parse('Cho minh biet, neu duoc, tu dau ca toi gio may EOLE 1 da quet bao nhieu serial nhe', today=HOM)
check('cum giua cau dai', f is not None and f['ngay'] == HOM and f['neo_dau'] == 'dau_ca', f)
# 4. Hom qua dung truoc cum: khong ep ve hom nay.
f = tg.parse('Hom qua tu sang toi gio san luong TMS', today=HOM)
check('hom qua truoc cum', f is not None and f['ngay'] == HQ, f)
# 5. Moc cuoi gio cu the: tu sang den 10h.
f = tg.parse('Dem serial may EOLE 1 tu sang den 10h', today=HOM)
check('sang den 10h', f is not None and f['neo_dau'] == 'dau_ca' and f['moc_cuoi'] == '10:00', f)
# 6. Moc dau gio cu the, moc cuoi bay gio.
f = tg.parse('Tu 8h toi gio san luong TMS', today=HOM)
check('8h toi gio', f is not None and f['neo_dau'] == '08:00' and f['moc_cuoi'] == 'bay_gio', f)
# 7. Gio ro hai dau khong phai ghep: dong co khong nhan.
check('gio ro khong ghep', tg.parse('Tu 8h den 10h san luong TMS', today=HOM) is None,
      tg.parse('Tu 8h den 10h san luong TMS', today=HOM))
# 8. Noi vao hieu_thoi_gian / find: 'sang gio' ra moc hom nay, khong hoi_lai.
xs = te.hieu_thoi_gian('Sang gio san luong TMS the nao', HOM)
check('hieu: sang gio moc hom nay, khong hoi_lai',
      any(x['loai'] == 'moc' and str(x['from'])[:10] == '2026-10-21' and str(x['to'])[:10] == '2026-10-21' for x in xs)
      and not any(x['loai'] == 'hoi_lai' for x in xs), xs)
p = te.find('Sang gio san luong TMS the nao', HOM)
check('find: sang gio hom nay', p is not None and str(p['from'])[:10] == '2026-10-21' and str(p['to'])[:10] == '2026-10-21', p)
# 9. Find hom qua ghep khong ve hom nay (moc hom qua co san nen find tra ngay hom qua).
p = te.find('Hom qua tu sang toi gio san luong TMS', HOM)
check('find: hom qua ghep', p is not None and str(p['from'])[:10] == '2026-10-20' and str(p['to'])[:10] == '2026-10-20', p)
# 10. En + ko qua dong co.
f = tg.parse('TMS production since this morning', today=HOM)
check('en since this morning', f is not None and f['neo_dau'] == 'dau_ca' and f['moc_cuoi'] == 'bay_gio', f)
f = tg.parse('TMS \uc624\ub298 \uc544\uce68\ubd80\ud130 \uc9c0\uae4c\uc9c0 \uc0dd\uc0c1\ub7c9', today=HOM)
check('ko achimbuteo', f is not None and f['neo_dau'] == 'dau_ca', f)

# 11. am/pm tieng Anh qua hau_to_gio trong yaml (khong re nhanh ngon ngu): giu dung gio.
f = tg.parse('Dem serial from this morning to 10am', today=HOM)
check('en to 10am', f is not None and f['moc_cuoi'] == '10:00', f)
f = tg.parse('Dem serial from this morning to 10pm', today=HOM)
check('en to 10pm', f is not None and f['moc_cuoi'] == '22:00', f)
f = tg.parse('Dem serial from 8 AM to now', today=HOM)
check('en from 8 AM to now', f is not None and f['neo_dau'] == '08:00' and f['moc_cuoi'] == 'bay_gio', f)
f = tg.parse('Dem serial from 12 AM to now', today=HOM)
check('en from 12 AM to now', f is not None and f['neo_dau'] == '00:00', f)
# 12. Vi du gio tieng Han (truoc o docstring) nay dat o test: gio cu the tieng Han van ra HH:MM.
f = tg.parse('TMS \uc624\ub298 \uc544\uce68\ubd80\ud130 10\uc2dc\uae4c\uc9c0', today=HOM)
check('ko den 10 gio', f is not None and f['neo_dau'] == 'dau_ca' and f['moc_cuoi'] == '10:00', f)

print('DAT' if not LOI else 'HONG - %d loi' % len(LOI))
print('%s %s %d loi' % ('CO LOI' if LOI else 'DAT', '—', len(LOI)))
sys.exit(1 if LOI else 0)
