# -*- coding: utf-8 -*-
"""B55a — tester: ca bien tim them ngoai test_ca_nhan.py cua coder.

KHONG DB, khong Docker, khong Groq/MES. Chay doc lap, khong phu thuoc thu tu import voi test_ca_nhan.py (import
ca_nhan tươi, chi doc bien MES_FACTORY_BASE_URLS qua os.environ truoc khi import module factory_registry/
scope_filters lan dau — knowledge: cac module nay cache ket qua trong bien module-level, nen test PHAI chay o
tien trinh rieng (python tests/test_b55a_tester1.py) hoac truoc khi module khac import chung; __main__ o day
dam bao chay doc lap qua run_all (moi bo = 1 tien trinh con).

1. (Da bo 08/10: ca "TMS/DJVN khong co trong .env.docker" la bao nham — tester doc ban .env.docker cu trong git;
   ban that dang chay co du TMS/DJVN/FAC01/DJVN1.)
2. Ca bien khac (PHAI qua, dang ky run_all): tieng Han/Nhat, bien dong (31/12 - 01/01), nha may la dang chuoi
   rat dai / co byte NUL, factory=None vs "", kiem_ma duong vong qua dau cach/tab, hop_le_user_id voi chuoi rong.

Chay: python tests/test_b55a_tester1.py (tu Backend/).
"""
import os
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ============================================================ 2. Ca bien khac (phai qua)
def part_khac():
    from app import ca_nhan as cn

    # Tieng Han/Nhat: khong khop, khong crash
    for t in ("私のラインの生産量", "제 라인 생산량", "내 공장은 어디입니까"):
        check("Khac: tieng Nhat/Han khong khop cum ca nhan (%r -> %s)" % (t, cn.tim_cum_ca_nhan(t)),
              cn.tim_cum_ca_nhan(t) == [])
        check("Khac: tieng Nhat/Han khong la cau khai (%r -> %s)" % (t, cn.tach_khai_bao(t)),
              cn.tach_khai_bao(t) is None)

    # Bien dong nam: cau khai co ngay 31/12 hoac 01/01 -> co moc thoi gian -> KHONG phai cau khai (la cau hoi so
    # lieu), khong crash, khong roi vao nhanh khai sai.
    for t in ("chuyền của tôi là line rotor a ngày 31/12/2026", "chuyền của tôi là line rotor a 01/01/2027",
              "chuyền của tôi là line rotor a cuối năm 2026"):
        kb = cn.tach_khai_bao(t)
        check("Khac: khai co moc thoi gian bien nam -> None (khong luu nham) (%r -> %s)" % (t, kb), kb is None)

    # nha may la rat dai / co NUL -> tu choi an toan, khong crash
    for x in ("x" * 5000, "tms\x00", "tms\n\n\n" * 500):
        try:
            ok = cn._la_nha_may(x)
        except Exception as e:  # noqa: BLE001
            check("Khac: _la_nha_may(%r) khong crash (%s)" % (x[:20], e), False)
        else:
            check("Khac: _la_nha_may chuoi la/NUL -> False, khong crash (%r)" % x[:20], ok is False)

    # factory=None vs "" cho kiem_ma: ca hai deu coi nhu "khong biet nha may" (tim ca hai), khong khac nhau
    r_none = cn.kiem_ma("line", "rotor a", None)
    r_rong = cn.kiem_ma("line", "rotor a", "")
    check("Khac: kiem_ma factory=None va factory='' giong nhau (%s / %s)" % (r_none, r_rong), r_none == r_rong)

    # kiem_ma: khoang trang / tab du trong gia tri khong lam sai khop
    check("Khac: kiem_ma co tab/khoang trang du van khop (%s)" % cn.kiem_ma("line", "  rotor\ta  ", "TMS"),
          cn.kiem_ma("line", "  rotor\ta  ", "TMS") == cn.kiem_ma("line", "rotor a", "TMS"))

    # hop_le_user_id: chuoi rong -> None (tu choi), khong duoc coi la hop le
    check("Khac: hop_le_user_id('') -> None", cn.hop_le_user_id("") is None)
    # user_id toan dau cach + tab + newline (khong phai Cf/Cc/Zs/Zl/Zp het, \t la Cc, \n la Cc) -> van tu choi
    check("Khac: hop_le_user_id(' \\t\\n ') -> None", cn.hop_le_user_id(" \t\n ") is None)
    # user_id dung 1 ky tu in duoc -> hop le
    check("Khac: hop_le_user_id('a') -> hop le", cn.hop_le_user_id("a") == "a")

    # gop_vao_ten_goi: planner_request khong co _ten_goi (None thay vi dict) khong crash
    pr = {"_ten_goi": None}
    cn.gop_vao_ten_goi(pr, {"lineCode": "RA01"})
    check("Khac: gop_vao_ten_goi voi _ten_goi=None khong crash (%s)" % pr, pr["_ten_goi"] == {"lineCode": "RA01"})
    pr2 = {}
    cn.gop_vao_ten_goi(pr2, {})
    check("Khac: gop_vao_ten_goi voi loc rong -> _ca_nhan rong, khong crash (%s)" % pr2, pr2["_ca_nhan"] == [])


def main():
    part_khac()


main()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
