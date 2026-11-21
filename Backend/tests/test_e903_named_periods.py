# -*- coding: utf-8 -*-
'''KHOAN-E903 (GS E903, E904): named periods, vi/en/ko.

(a) Flat ticket -> ticket_adapter.to_legacy_obj -> hieu_cau.kiem_khung ->
kieu_thoi_gian.doi_moc, today fixed at 2026-11-21, loai san_xuat unless
noted. (A) One named half of a year answers H1 01-01..06-30 / H2
07-01..12-31 of that year; a bare half, two half tokens, or a half token
on a non-year frame asks back (khong_ro). No year -> the current year;
H2 this year is cut to today by _cat_mo (07-01..12-31 -> 07-01..2026-11-21,
the cut line is the H2-nay case below). (B) 'N months at the start/end
of the year' answers months 1..N / 13-N..12; N outside 1..12 asks back;
'digit after the unit' still names the month ('thang 6' stays June). (C)
A position inside a month asks back with the new reason ranh_trong_thang.
(D) The fiscal year asks back (khong_ro). TON + 'cuoi thang N' stays the
closing day of month N (GS E904 (1)). Counter-checks keep the old law.

Real path, no LLM / MES / DB / Redis. Hangul here is written as \\u escapes.

Run: python tests/test_e903_named_periods.py (from Backend, python3).
'''
import copy
import datetime as _dt
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, '..'))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
os.environ.update({'TOOL_SCHEMA_ENABLED': 'true', 'REDIS_ENABLED': 'false',
                   'DATABASE_ENABLED': 'false'})

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print('SAI ', name, '->', repr(got)[:300])


from app.planner import kieu_thoi_gian as _kt  # noqa: E402
from app.planner import ticket_adapter as _ta  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

_HN = _dt.date(2026, 11, 21)
_BG = _dt.datetime(2026, 11, 21, 12, 0, tzinfo=_dt.timezone.utc)


def _ticket(tg):
    return {'loai_cau': 'du_lieu', 'cong_cu': 'san_luong', 'chi_so': ['san_luong'],
            'thoi_gian': tg}


def _via_kh(cau, tk):
    leg = _ta.to_legacy_obj(copy.deepcopy(tk), question=cau)
    kh = kiem_khung(leg, cau, {})
    if not isinstance(kh, dict):
        return None, None
    return kh, kh.get('thoi_gian')


def _moc(fr, loai='san_xuat'):
    return _kt.doi_moc(fr, _HN, _BG, loai) if isinstance(fr, dict) else None


def _kl(nv, dv='nam', vt='nay'):
    return {'kieu': 'ky_lich', 'nguyen_van': nv, 'don_vi': dv, 'vi_tri': vt}


def _nt(nv, **kw):
    d = {'kieu': 'ngay_ten', 'nguyen_van': nv}
    d.update(kw)
    return d


def _khoang(whole, tu, den):
    return {'kieu': 'khoang', 'nguyen_van': whole,
            'tu_nguyen_van': tu, 'den_nguyen_van': den}


def _rng(name, cau, tg, frm, to, loai='san_xuat'):
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr, loai)
    check(name, isinstance(m, dict) and (m.get('from'), m.get('to')) == (frm, to),
          (fr, m))


def _ask(name, cau, tg, ly_do, loai='san_xuat'):
    _kh, fr = _via_kh(cau, _ticket(tg))
    m = _moc(fr, loai)
    got = getattr(m, 'ly_do', None) if isinstance(m, _kt.HoiLai) else m
    check(name, isinstance(m, _kt.HoiLai) and got == ly_do, (fr, m))

# (A) named half-year -----------------------------------------------------
_rng('A vi nua dau nam', 'sản lượng nửa đầu năm', _kl('nửa đầu năm'),
     '2026-01-01', '2026-06-30')
_rng('A vi nua cuoi nam (cut: 07-01..12-31 -> today)', 'sản lượng nửa cuối năm',
     _kl('nửa cuối năm'), '2026-07-01', '2026-11-21')
_rng('A vi nua dau 2025', 'sản lượng nửa đầu năm 2025', _kl('nửa đầu năm 2025'),
     '2025-01-01', '2025-06-30')
_rng('A vi nua cuoi ngoai', 'sản lượng nửa cuối năm ngoái',
     _kl('nửa cuối năm ngoái', vt='truoc'), '2025-07-01', '2025-12-31')
_rng('A en first half', 'output in the first half of the year',
     _kl('first half of the year'), '2026-01-01', '2026-06-30')
_rng('A en second half', 'output in the second half of the year',
     _kl('second half of the year'), '2026-07-01', '2026-11-21')
_rng('A en H1 2025', 'output H1 2025', _kl('H1 2025'), '2025-01-01', '2025-06-30')
_rng('A en H2 2025', 'output H2 2025', _kl('H2 2025'), '2025-07-01', '2025-12-31')
_rng('A ko sangbangi', '\uc0c1\ubc18\uae30 \uc0dd\uc0b0\ub7c9', _kl('\uc0c1\ubc18\uae30'),
     '2026-01-01', '2026-06-30')
_rng('A ko habangi', '\ud558\ubc18\uae30 \uc0dd\uc0b0\ub7c9', _kl('\ud558\ubc18\uae30'),
     '2026-07-01', '2026-11-21')
_rng('A ko 2025 sangbangi', '2025\ub144 \uc0c1\ubc18\uae30 \uc0dd\uc0b0\ub7c9', _kl('2025\ub144 \uc0c1\ubc18\uae30'),
     '2025-01-01', '2025-06-30')
_rng('A ko 2025 habangi', '2025\ub144 \ud558\ubc18\uae30 \uc0dd\uc0b0\ub7c9', _kl('2025\ub144 \ud558\ubc18\uae30'),
     '2025-07-01', '2025-12-31')
_rng('A ngay_ten nua dau 2025', 'sản lượng nửa đầu năm 2025',
     _nt('nửa đầu năm 2025', nam_nguyen_van='2025'), '2025-01-01', '2025-06-30')
_ask('A bare nua nam', 'sản lượng nửa năm', _kl('nửa năm'), 'khong_ro')
_ask('A two halves', 'sản lượng nửa đầu năm và nửa cuối năm',
     _kl('nửa đầu năm và nửa cuối năm'), 'khong_ro')
_ask('A bare half year', 'output in the half year', _kl('half year'), 'khong_ro')
_ask('A bare ko bangi', '\ubc18\uae30 \uc0dd\uc0b0\ub7c9', _kl('\ubc18\uae30'), 'khong_ro')
_ask('A half on month', 'sản lượng nửa đầu tháng này',
     _kl('nửa đầu tháng này', dv='thang'), 'khong_ro')
_ask('A half next year (explicit)', 'output in the first half of 2027',
     _kl('first half of 2027'), 'tuong_lai')
_ask('A half next year (vi_tri sau)', 'sản lượng nửa đầu năm sau',
     _kl('nửa đầu năm sau', vt='sau'), 'tuong_lai')

# (B) N months at the start/end of the year -------------------------------
_rng('B vi 6 dau', 'sản lượng 6 tháng đầu năm', _kl('6 tháng đầu năm', dv='thang'),
     '2026-01-01', '2026-06-30')
_rng('B vi 6 cuoi (cut)', 'sản lượng 6 tháng cuối năm', _kl('6 tháng cuối năm', dv='thang'),
     '2026-07-01', '2026-11-21')
_rng('B vi 3 cuoi 2025', 'sản lượng 3 tháng cuối năm 2025',
     _kl('3 tháng cuối năm 2025', dv='thang'), '2025-10-01', '2025-12-31')
_rng('B vi 12 dau (whole year, cut)', 'sản lượng 12 tháng đầu năm 2026',
     _kl('12 tháng đầu năm 2026', dv='thang'), '2026-01-01', '2026-11-21')
_rng('B vi thang 6 stays June', 'sản lượng tháng 6 đầu năm',
     _kl('tháng 6 đầu năm', dv='thang'), '2026-06-01', '2026-06-30')
_rng('B en first 6', 'output in the first 6 months of the year',
     _kl('first 6 months of the year', dv='thang'), '2026-01-01', '2026-06-30')
_rng('B en last 6', 'output in the last 6 months of the year',
     _kl('last 6 months of the year', dv='thang'), '2026-07-01', '2026-11-21')
_rng('B en first 3 2025', 'output in the first 3 months of 2025',
     _kl('first 3 months of 2025', dv='thang'), '2025-01-01', '2025-03-31')
_rng('B en last 3 2025', 'output in the last 3 months of 2025',
     _kl('last 3 months of 2025', dv='thang'), '2025-10-01', '2025-12-31')
_rng('B ko first 6', '\uc62c\ud574 \uccab 6\uac1c\uc6d4 \uc0dd\uc0b0\ub7c9', _kl('\uc62c\ud574 \uccab 6\uac1c\uc6d4', dv='thang'),
     '2026-01-01', '2026-06-30')
_rng('B ko last 6', '\uc62c\ud574 \ub9c8\uc9c0\ub9c9 6\uac1c\uc6d4 \uc0dd\uc0b0\ub7c9', _kl('\uc62c\ud574 \ub9c8\uc9c0\ub9c9 6\uac1c\uc6d4', dv='thang'),
     '2026-07-01', '2026-11-21')
_rng('B ko first 3 2025', '2025\ub144 \uccab 3\uac1c\uc6d4 \uc0dd\uc0b0\ub7c9', _kl('2025\ub144 \uccab 3\uac1c\uc6d4', dv='thang'),
     '2025-01-01', '2025-03-31')
_rng('B ko last 3 2025', '2025\ub144 \ub9c8\uc9c0\ub9c9 3\uac1c\uc6d4 \uc0dd\uc0b0\ub7c9', _kl('2025\ub144 \ub9c8\uc9c0\ub9c9 3\uac1c\uc6d4', dv='thang'),
     '2025-10-01', '2025-12-31')
_ask('B 13 thang', 'sản lượng 13 tháng đầu năm', _kl('13 tháng đầu năm', dv='thang'), 'khong_ro')
_ask('B 0 thang', 'sản lượng 0 tháng đầu năm 2026', _kl('0 tháng đầu năm 2026', dv='thang'), 'khong_ro')
_ask('B en first 13', 'output in the first 13 months of 2026',
     _kl('first 13 months of 2026', dv='thang'), 'khong_ro')
_ask('B two counts', 'sản lượng 6 tháng đầu năm và 3 tháng cuối năm',
     _kl('6 tháng đầu năm và 3 tháng cuối năm', dv='thang'), 'khong_ro')
# bare counted spans keep the old trailing-span reading (gan_day)
_kh1, fr1 = _via_kh('output in the last 6 months', _ticket(_kl('last 6 months', dv='thang', vt='truoc')))
_kh2, fr2 = _via_kh('sản lượng 6 tháng gần nhất', _ticket(_kl('6 tháng gần nhất', dv='thang', vt='truoc')))
_m1 = _moc(fr1)
_m2 = _moc(fr2)
check('B bare last 6 months unchanged',
      isinstance(_m1, dict) and _m1 == _m2 and _m1.get('to') == '2026-11-21', (_m1, _m2))

# (C) position inside a month --------------------------------------------
_ask('C vi dau thang', 'sản lượng đầu tháng', _kl('đầu tháng', dv='thang'), 'ranh_trong_thang')
_ask('C vi giua thang', 'sản lượng giữa tháng', _kl('giữa tháng', dv='thang'), 'ranh_trong_thang')
_ask('C vi cuoi thang', 'sản lượng cuối tháng', _kl('cuối tháng', dv='thang'), 'ranh_trong_thang')
_ask('C vi dau thang 10', 'sản lượng đầu tháng 10', _kl('đầu tháng 10', dv='thang'), 'ranh_trong_thang')
_ask('C en early', 'output early this month', _kl('early this month', dv='thang'), 'ranh_trong_thang')
_ask('C en mid', 'output mid this month', _kl('mid this month', dv='thang'), 'ranh_trong_thang')
_ask('C en late', 'output late this month', _kl('late this month', dv='thang'), 'ranh_trong_thang')
_ask('C en end', 'output at the end of this month', _kl('end of this month', dv='thang'), 'ranh_trong_thang')
_ask('C ko idal cho', '\uc774\ub2ec \ucd08 \uc0dd\uc0b0\ub7c9', _kl('\uc774\ub2ec \ucd08', dv='thang'), 'ranh_trong_thang')
_ask('C ko idal jungsun', '\uc774\ub2ec \uc911\uc21c \uc0dd\uc0b0\ub7c9', _kl('\uc774\ub2ec \uc911\uc21c', dv='thang'), 'ranh_trong_thang')
_ask('C ko idal mal', '\uc774\ub2ec \ub9d0 \uc0dd\uc0b0\ub7c9', _kl('\uc774\ub2ec \ub9d0', dv='thang'), 'ranh_trong_thang')
_ask('C ko 10wol mal', '10\uc6d4 \ub9d0 \uc0dd\uc0b0\ub7c9', _kl('10\uc6d4 \ub9d0', dv='thang'), 'ranh_trong_thang')
_rng('C guard dau nam', 'sản lượng đầu năm', _kl('đầu năm'), '2026-01-01', '2026-11-21')
_kh, fr = _via_kh('sản lượng cuối tuần', _ticket(_kl('cuối tuần', dv='tuan')))
_m = _moc(fr)
check('C guard cuoi tuan', isinstance(_m, dict) and _m.get('to') == '2026-11-21', (fr, _m))

# (D) fiscal year ----------------------------------------------------------
_ask('D vi nam tai chinh', 'sản lượng năm tài chính', _kl('năm tài chính'), 'khong_ro')
_ask('D vi nam tai chinh 2025', 'sản lượng năm tài chính 2025', _kl('năm tài chính 2025'), 'khong_ro')
_ask('D en fiscal year', 'output in the fiscal year', _kl('fiscal year'), 'khong_ro')
_ask('D en fiscal year 2025', 'output in fiscal year 2025', _kl('fiscal year 2025'), 'khong_ro')
_ask('D ko hoegye yeondo', '\ud68c\uacc4\uc5f0\ub3c4 \uc0dd\uc0b0\ub7c9', _kl('\ud68c\uacc4\uc5f0\ub3c4'), 'khong_ro')
_ask('D ko 2025 hoegye', '2025\ub144 \ud68c\uacc4\uc5f0\ub3c4 \uc0dd\uc0b0\ub7c9', _kl('2025\ub144 \ud68c\uacc4\uc5f0\ub3c4'), 'khong_ro')

# TON closing day (GS E904 (1)): TON + 'cuoi thang N' = closing day -------
_rng('TON vi cuoi thang 10', 'tồn kho cuối tháng 10',
     _nt('cuối tháng 10', thang_nguyen_van='tháng 10', chot='cuoi'),
     '2026-10-31', '2026-10-31', loai='kho')
_rng('TON en end of October', 'stock at the end of October',
     _nt('end of October', thang_nguyen_van='October', chot='cuoi'),
     '2026-10-31', '2026-10-31', loai='kho')
_rng('TON ko 10wol mal', '10\uc6d4 \ub9d0 \uc7ac\uace0',
     _nt('10\uc6d4 \ub9d0', thang_nguyen_van='10\uc6d4', chot='cuoi'),
     '2026-10-31', '2026-10-31', loai='kho')

# Counter-checks: the old law keeps working --------------------------------
_rng('K thang truoc', 'sản lượng tháng trước', _kl('tháng trước', dv='thang', vt='truoc'),
     '2026-10-01', '2026-10-31')
_rng('K nam ngoai', 'sản lượng năm ngoái', _kl('năm ngoái', vt='truoc'),
     '2025-01-01', '2025-12-31')
_rng('K quy nay', 'sản lượng quý này', _kl('quý này', dv='quy'),
     '2026-10-01', '2026-11-21')
_rng('K quy truoc', 'sản lượng quý trước', _kl('quý trước', dv='quy', vt='truoc'),
     '2026-07-01', '2026-09-30')
_rng('K tuan nay', 'sản lượng tuần này', _kl('tuần này', dv='tuan'),
     '2026-11-16', '2026-11-21')
_rng('K tuan truoc', 'sản lượng tuần trước', _kl('tuần trước', dv='tuan', vt='truoc'),
     '2026-11-09', '2026-11-15')
_rng('K 2 tuan gan day', 'sản lượng 2 tuần gần đây', _kl('2 tuần gần đây', dv='tuan', vt='truoc'),
     '2026-11-08', '2026-11-21')
_rng('K khoang T1-T6', 'sản lượng từ tháng 1 đến tháng 6',
     _khoang('từ tháng 1 đến tháng 6', 'tháng 1', 'tháng 6'),
     '2026-01-01', '2026-06-30')
_rng('K tu-moc dau thang', 'sản lượng từ đầu tháng đến giờ',
     {'kieu': 'tu_moc_den_nay', 'nguyen_van': 'từ đầu tháng đến giờ', 'don_vi': 'thang', 'vi_tri': 'nay'},
     '2026-11-01', '2026-11-21')
_rng('K tu-moc dau thang toi nay', 'sản lượng từ đầu tháng tới nay',
     {'kieu': 'tu_moc_den_nay', 'nguyen_van': 'từ đầu tháng tới nay', 'don_vi': 'thang', 'vi_tri': 'nay'},
     '2026-11-01', '2026-11-21')
_rng('K tu-moc en early', 'output from early this month',
     {'kieu': 'tu_moc_den_nay', 'nguyen_van': 'from early this month', 'don_vi': 'thang', 'vi_tri': 'nay'},
     '2026-11-01', '2026-11-21')
_rng('K tu-moc ko idal cho', '\uc774\ub2ec \ucd08\ubd80\ud130 \uc9c0\uae08 \uc0dd\uc0b0\ub7c9',
     {'kieu': 'tu_moc_den_nay', 'nguyen_van': '\uc774\ub2ec \ucd08\ubd80\ud130 \uc9c0\uae08', 'don_vi': 'thang', 'vi_tri': 'nay'},
     '2026-11-01', '2026-11-21')
_ask('K quy sau', 'sản lượng quý sau', _kl('quý sau', dv='quy', vt='sau'), 'tuong_lai')

print('TONG: %d' % total)
print('DAT/HONG %d/%d' % (total - fails, fails))
print('Passed: %d/%d' % (total - fails, total))
