# -*- coding: utf-8 -*-
# MUSE-R-B110v2 - test cham cheo vong 2 (chi them file test, khong sua san pham).
# Chay: cd Backend && python3 tests/test_rv_B110v2.py
# Y nghia: cac ca nay DO tren ban TRUOC (goc, khong co patch V2) va XANH tren ban
# cua bai (patch V2). Tren ban cua bai, file nay khong tim thay loi moi: no giu
# cac ca T3 (tro tu Han chua liet ke trong bo chap nhan) khong tai phat.
import os, sys
os.environ['MES_FACTORY_BASE_URLS'] = '{"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid", "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}'
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, '..'))
if BACKEND not in sys.path: sys.path.insert(0, BACKEND)
from app.planner import thuc_the, ten_goi_map
from app.planner.scope_filters import extract_scope_filters
LOI = []; DEM = [0]
def kiem(ten, that, kv):
    DEM[0] += 1
    if that != kv: LOI.append('%s: duoc %r, ky vong %r' % (ten, that, kv))
def main():
    sf = extract_scope_filters
    nm = thuc_the.nha_may_trong_cau
    tim = ten_goi_map.tim_ten_goi
    # T3: tro tu Han ghep / chua co trong bo chap nhan, dung sau tu loai.
    # Truoc V2, tim_ten_goi bao nham tro tu la ten la (khong_thay '에서는'/'부터').
    kiem('t3 tim LA01 라인에서는 khong bao nham', tim('LA01 라인에서는 어제 불량 알려줘', 'FAC01').get('khong_thay', []), [])
    kiem('t3 tim CA01 라인부터 khong bao nham', tim('CA01 라인부터 어제 불량 알려줘', 'FAC01').get('khong_thay', []), [])
    kiem('t3 tim rotor a 라인에서 khong bao nham', tim('rotor a 라인에서 불량 알려줘', 'FAC01').get('khong_thay', []), [])
    # T3: ma dinh tro tu, dung TRUOC tu loai Han (loi B mo rong sang '의' + tro tu sau tu loai).
    kiem('t3 scope LA01의 라인에서', sf('LA01의 라인에서 불량 알려줘'), {'lineCode': 'LA01'})
    kiem('t3 scope 라인 LA01의', sf('라인 LA01의 불량 알려줘'), {'lineCode': 'LA01'})
    # Doi chung: cac ca nay xanh ca truoc va sau V2, giu lam neo khong hoi quy.
    kiem('ctrl scope LA01 라인에서는', sf('LA01 라인에서는 어제 불량 알려줘'), {'lineCode': 'LA01'})
    kiem('ctrl scope PRC01 공정의', sf('PRC01 공정의 불량 알려줘'), {'processCode': 'PRC01'})
    kiem('ctrl nm TMS 공장에서는', (nm('TMS 공장에서는 어제 불량 알려줘')['ma'], nm('TMS 공장에서는 어제 불량 알려줘')['la']), (['FAC01'], []))
    print('RV-B110V2 DAT %d, LOI %d' % (DEM[0] - len(LOI), len(LOI)))
    print('%s — %d loi (%d ca)' % ('CO LOI' if LOI else 'DAT', len(LOI), DEM[0]))
    for loi in LOI: print('SAI', loi)
    return 1 if LOI else 0
if __name__ == '__main__': sys.exit(main())
