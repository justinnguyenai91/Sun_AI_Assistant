# -*- coding: utf-8 -*-
"""B10b-0c — tester: ca cố phá bổ sung cho fact_serial_verification (ngoài test_build_core_serial_verif.py của
coder):
(1) bảng rỗng hoàn toàn (không seed gì thêm ngoài fixture nền) -> core rỗng, --check sạch.
(2) số âm (plan_qty / actual_qty < 0, MES cho phép điều chỉnh âm ở nhiều bảng khác) -> giữ nguyên, không văng lỗi.
(3) ranh giới năm 31/12–01/01: 23:00 UTC 31/12 -> 01/01 năm sau VN (+7h qua năm); 16:59 UTC 31/12 -> vẫn 31/12 VN.
(4) nhà máy lạ "ZZ99" (không có trong GO_LIVE_MONTH) -> không có mốc go-live (coi như TMS), không văng lỗi.
(5) bảng con (`t_serial_label_verification_scan` / `_construction`) có `i_factory_code` của CHÍNH NÓ lệch nhà máy
    so với dòng cha (dữ liệu bẩn/ghi lệch) -> JOIN theo (id, nhà máy) không nối nhầm, dòng cha giữ nguyên như
    không có construction/scan, `--check` không văng lỗi (chỉ có thể log).

Chạy:  python tests/test_build_core_serial_verif_tester.py   (từ thư mục Backend). Không gọi Groq / MES.
Container tạm `sun_test_svt_<ngẫu nhiên>` xoá bằng `docker rm -f -v` đúng tên đó; thư mục tạm mkdtemp xoá qua
đúng biến đó.
"""
import io
import os
import secrets
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402

from _fact_base import DB, IMAGE, docker_ok, insert, restore_env, sh  # noqa: E402
from _sun_core_base import SAVED_KEYS, start  # noqa: E402

fails = 0
n_checks = 0
SV = "fact_serial_verification"
V, S, C = "t_serial_label_verification", "t_serial_label_verification_scan", "t_serial_label_construction"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def ver(vid, state="RUNNING", db=DB, fac="FAC01", **kw):
    base = dict(serial_label_verification_id=vid, i_state=state, serial_label_verification_type="SERIAL",
                i_dte_log_i="2026-09-30 18:00", i_dte_log_u="2026-09-30 18:00", plan_qty=1.5, actual_qty=1,
                serial_label_id=700 + vid, i_material_master_id=40, workstation_id=100)
    base.update(kw)
    insert(db, V, fac, **base)


def scan(vid, no, t="2026-09-30 18:00:05", db=DB, fac="FAC01", **kw):
    base = dict(serial_label_verification_id=vid, serial_label_no=no, scan_time=t)
    base.update(kw)
    insert(db, S, fac, **base)


def main():
    cname = "sun_test_svt_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b10b0c_tester_")
    saved = {k: os.environ.get(k) for k in SAVED_KEYS}
    try:
        if start(cname, tmp, check) is None:
            return
        # ---- (1) bang rong hoan toan: start() da build mes_core mot lan, chua seed gi vao V -> core rong
        n = lr.psql("SELECT count(*) FROM mes_core.%s" % SV, DB)
        check("(1) chua seed gi -> core rong ngay sau start() %s" % n, n == ["0"])
        bc.build_db(DB, "FAC01")
        n = lr.psql("SELECT count(*) FROM mes_core.%s" % SV, DB)
        check("(1) dung lai tren bang rong -> van rong %s" % n, n == ["0"])
        e = bc.check_db(DB, "FAC01")
        check("(1) --check sach tren bang rong %s" % e, e == [])

        # ---- (2) so am: plan_qty / actual_qty < 0 -> giu nguyen, khong vang loi
        ver(1, plan_qty=-5.5, actual_qty=-1)
        bc.build_db(DB, "FAC01")
        r = lr.psql("SELECT plan_qty || '|' || actual_qty FROM mes_core.%s WHERE src_id = 1" % SV, DB)
        check("(2) so am giu nguyen %s" % r, r == ["-5.5|-1"])
        e = bc.check_db(DB, "FAC01")
        check("(2) --check sach voi so am %s" % e, e == [])

        # ---- (3) ranh gioi nam: 31/12 23:00 UTC -> 01/01 nam sau VN (+7h qua nam)
        ver(2, i_dte_log_i="2026-12-31 23:00")
        ver(3, i_dte_log_i="2026-12-31 16:59")  # truoc 17:00 UTC -> van la 31/12 VN (ranh duoi)
        bc.build_db(DB, "FAC01")
        r2 = lr.psql("SELECT date::text FROM mes_core.%s WHERE src_id = 2" % SV, DB)
        r3 = lr.psql("SELECT date::text FROM mes_core.%s WHERE src_id = 3" % SV, DB)
        check("(3) 31/12 23:00 UTC -> 01/01/2027 VN %s" % r2, r2 == ["2027-01-01"])
        check("(3b) 31/12 16:59 UTC -> van 31/12/2026 VN %s" % r3, r3 == ["2026-12-31"])
        e = bc.check_db(DB, "FAC01")
        check("(3) --check sach qua ranh nam %s" % e, e == [])

        # ---- (4) nha may la "ZZ99": fact_filter/go_live_date rieng SV khong tu chan (ke thua mau _fact_base
        # chung moi fact), nhung toan bo build_db/check_db van bi CHAN boi onhand_filter (danh sach dong cua kho,
        # khong phai luat rieng SV) -> nha may la khong bao gio lot duoc qua nhanh SV mot minh.
        check("(4) SV rieng khong tu chan nha may la (ke thua mau chung)",
              bc.go_live_date("ZZ99") is None and bc.fact_filter(SV, "ZZ99") == bc.SV_FILTER)
        try:
            bc.check_db(DB, "ZZ99")
            check("(4) check_db nha may la phai CoreError", False)
        except bc.CoreError as ex:
            check("(4) toan kho chan nha may la o muc check_db (khong rieng SV) %s" % ex, "nha may la" in str(ex))
        try:
            bc.build_db(DB, "ZZ99")
            check("(4) build_db nha may la phai CoreError", False)
        except bc.CoreError as ex:
            check("(4) build_db cung chan nha may la %s" % ex, "nha may la" in str(ex))

        # ---- (5) bang con i_factory_code lech nha may CHINH NO (du lieu ban) -> JOIN theo (id, nha may)
        # khong noi nham, dong cha giu nguyen nhu khong co construction/scan, --check khong vang loi
        ver(4)
        insert(DB, C, "FAC01", serial_label_verification_id=4, construction_type="BAD")
        scan(4, "SNBAD", fac="FAC01")
        lr.psql("UPDATE public.%s SET i_factory_code = 'DJVN1' WHERE serial_label_verification_id = 4" % C, DB)
        lr.psql("UPDATE public.%s SET i_factory_code = 'DJVN1' WHERE serial_label_no = 'SNBAD'" % S, DB)
        bc.build_db(DB, "FAC01")
        r = lr.psql("SELECT coalesce(construction_type, '-') || '|' || coalesce(scanned_no, '-') "
                    "FROM mes_core.%s WHERE src_id = 4" % SV, DB)
        check("(5) construction/scan nha may lech khong noi vao dong cha %s" % r, r == ["-|-"])
        e = bc.check_db(DB, "FAC01")
        check("(5) --check khong vang loi (chi co the log) %s" % e, isinstance(e, list))
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


_ENV0 = {k: os.environ.get(k) for k in SAVED_KEYS}
if docker_ok():
    main()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env(_ENV0)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
