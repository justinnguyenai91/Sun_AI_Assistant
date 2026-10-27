# -*- coding: utf-8 -*-
# BAI59-dong — dong gate 수급: luat LOP, danh tu chu de = token SAT 수급 (sau khi boc tro tu); moc thoi gian la
# bo ngu dung truoc, do TANG THOI GIAN nhan TRON token (time_expressions.la_moc_thoi_gian_tron).
# Chay: cd Backend && python tests/test_bai59_dong.py   (in DAT/LOI, exit != 0 khi co LOI)
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner.domain_registry import DomainRegistry

REG = DomainRegistry()
LOI = []
DEM = [0]
MC = "material_coverage"


def kiem(ten, that, kv):
    DEM[0] += 1
    if that != kv:
        LOI.append("%s: duoc %r, ky vong %r" % (ten, that, kv))


def ent(s):
    return REG.canonical_entity(s, fallback=None)


def _tron(te, t):
    try:
        return te.la_moc_thoi_gian_tron(t)
    except AttributeError:
        return "API_CHUA_CO"


def main():
    # (a) hoi quy chan deploy: moc + danh tu ngoai lop -> None
    for c in ["올해 인력 수급", "3월 인력 수급", "이번주 인력 수급", "지난달 인력 수급", "오늘 쌀 수급",
              "올해 물 수급", "2026년 인력수급", "이번 주 인력 수급", "올해 3월 인력 수급",
              "지난주 전기 수급", "내년 인재 수급", "오늘의 인력 수급", "금주 인력 수급", "분기 인력수급"]:
        kiem("a_" + c, ent(c), None)
    # (b) moc thoi gian tron -> material_coverage
    for c in ["금주수급", "분기 수급", "분기수급", "매주 수급", "주말 수급", "금월 수급", "전년 수급", "월말 수급",
              "연말 수급", "올 한해 수급", "금월수급", "전년수급", "월말수급", "연말수급", "한해 수급",
              "매달 수급", "매달수급", "주말수급", "이번 주 수급", "지난달 수급", "올해 수급", "오늘 수급"]:
        kiem("b_" + c, ent(c), MC)
    # doi chung
    for c in ["인력 수급", "물 수급", "쌀 수급", "인재 수급", "전기 수급", "인력수급", "인재수급", "인력의 수급"]:
        kiem("ctrl_none_" + c, ent(c), None)
    for c in ["자재 수급 현황", "수급", "부재료 수급", "포장재의 수급", "올해 소모품 수급", "3월 원재료 수급",
              "이번 주 수급", "지난달 수급", "자재수급", "원재료수급", "부재료수급", "수급은"]:
        kiem("ctrl_mc_" + c, ent(c), MC)
    # cung lop tu nghi: moc + vat tu -> mc ; moc + ngoai lop -> None ; ma Latin -> mc
    for c in ["올해 원부자재 수급", "이번 달 반제품 수급", "지난주 완제품 수급", "내년 철강 수급",
              "분기 자재 수급", "금주 부품 수급", "오늘 재료 수급 현황", "3월 자재류 수급", "올해 3월 자재 수급",
              "연말 소재의 수급", "ABC123 수급", "올해 ABC123 수급"]:
        kiem("cl_mc_" + c, ent(c), MC)
    for c in ["내년 근로자 수급", "이번 달 직원 수급", "올해 에너지 수급", "3월 가스 수급", "연말 예산 수급",
              "자재 인력 수급", "인력 올해 수급"]:
        kiem("cl_none_" + c, ent(c), None)
    # tang thoi gian la noi duy nhat: khong con ham hau to theo ky tu trong gate
    from app.planner import domain_registry as dr
    kiem("khong_con_fallback_ky_tu", hasattr(dr, "_LEGACY_MONTH_ORD"), False)
    from app.planner import time_expressions as te
    for t in ["올해", "3월", "이번주", "지난달", "오늘", "2026년", "금주", "분기", "매주", "주말", "금월", "전년",
              "월말", "연말", "올", "한해", "매달"]:
        kiem("te_tron_" + t, _tron(te, t), True)
    for t in ["올해 인력", "인력", "쌀", "물", "민주", "자재", "", "이번"]:
        kiem("te_khong_" + t, _tron(te, t), False)
    print("DONG-BAI59 DAT %d, LOI %d" % (DEM[0] - len(LOI), len(LOI)))
    for l in LOI:
        print("SAI", l)
    return 1 if LOI else 0


if __name__ == "__main__":
    sys.exit(main())
