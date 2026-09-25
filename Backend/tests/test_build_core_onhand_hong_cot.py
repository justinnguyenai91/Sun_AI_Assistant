# -*- coding: utf-8 -*-
"""Ca co tinh lam hong fact_stock_onhand (B03e3), phan 2/3: them cot cam (ke ca ten viet hoa co khoang trang, van ban
tu do cua bang nhan), blocked sai chieu, trang thai la, doi bin, stock_qty NULL / doi kieu (o6..o11) -> --check phai
SAI, dung lai sach; dong KHONG nhan (o12) phai dung + --check sach.
Tach tu test_build_core_onhand_hong.py (B20b, ca giu nguyen); nen chung o _onhand_base.py. Ca (o1) chi nam o phan 1:
o day dung nen khong tinh ca, nen hong thi van in SAI.

Chay:  python tests/test_build_core_onhand_hong_cot.py   (tu thu muc Backend). Khong goi Groq / MES.
Tao container tam `sun_test_<ngau nhien>`, xong `docker rm -f -v` dung ten do; thu muc tam mkdtemp xoa qua dung
bien do. Khong dung toi sun_dw, sun_postgres hay _data.
"""
import io
import logging
import os
import secrets
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from _fact_base import ENV_KEYS, IMAGE, Clock, Env, docker_ok, insert, restore_env, sh, start_db  # noqa: E402
from _onhand_base import base_ready, make_bad, oh_errs  # noqa: E402

logging.basicConfig(level=logging.CRITICAL, stream=sys.stdout, format="  log %(levelname)s %(message)s")
fails = 0
n_checks = 0
CLOCK = Clock("nen")
CLOCK.install()
blk = CLOCK.blk


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    CLOCK.count(1)
    if not cond:
        fails += 1
        print("SAI ", name)


def setup(name, cond):
    """Buoc dung nen (khong phai ca, da tinh o phan 1): hong van in SAI de run_all bao HONG."""
    global fails
    if not cond:
        fails += 1
        print("SAI  nen:", name)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bco_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, setup):
            return
        E = Env(tmp)
        db = E.db
        q, run, chk, n = E.q, E.run, E.chk, E.n
        e = base_ready(E, db)
        setup("dung nen sach %s" % e, e == [])
        if e:
            return
        bad = make_bad(E, db, check)
        blk("(o6-11)")
        # (o6) cot cam: ten thuong, ten viet hoa co khoang trang
        bad("o6", "ALTER TABLE mes_core.fact_stock_onhand ADD COLUMN gr_pic text", "fact_stock_onhand.gr_pic")
        bad("o6b", "ALTER TABLE mes_core.fact_stock_onhand ADD COLUMN \" GR_PIC \" text", "fact_stock_onhand. GR_PIC ")
        bad("o6c", "ALTER TABLE mes_core.fact_stock_onhand ADD COLUMN i_usr_log_u text", "fact_stock_onhand.i_usr_log_u")
        # B03e3c: van ban tu do cua t_label / t_label_detail
        bad("o6d", "ALTER TABLE mes_core.fact_stock_onhand ADD COLUMN re_print_reason text",
            "fact_stock_onhand.re_print_reason")
        bad("o6e", "ALTER TABLE mes_core.fact_stock_onhand ADD COLUMN \"Remark\" text", "fact_stock_onhand.Remark")
        bad("o6f", "ALTER TABLE mes_core.fact_stock_onhand ADD COLUMN reason text", "fact_stock_onhand.reason")
        # (o7) blocked sai chieu, (o8) trang thai la, (o9) doi bin
        bad("o7", "UPDATE mes_core.fact_stock_onhand SET blocked = NOT blocked WHERE src_id = 9003", "blocked")
        bad("o8", "UPDATE mes_core.fact_stock_onhand SET stock_status = 'D025009' WHERE src_id = 9004",
            "stock_status la: D025009")
        bad("o9", "UPDATE mes_core.fact_stock_onhand SET bin_code = 'B1' WHERE src_id = 9002", "doc lap")
        # (o10) stock_qty NULL -> NOT NULL
        bad("o10", "UPDATE mes_core.fact_stock_onhand SET stock_qty = NULL WHERE src_id = 9004", "stock_qty NULL")
        # (o11) kieu cot: stock_qty thanh text
        bad("o11", "ALTER TABLE mes_core.fact_stock_onhand ALTER COLUMN stock_qty TYPE text", "stock_qty kieu text")

        blk("(o12)")
        # (o12) dong KHONG nhan (label_id NULL, song): core_90 co y giu (khong co gi de khu) -> dung + --check
        # phai SACH (label_id khong NOT NULL), hai dong NULL khong bi coi la trung nhan, so dong va tong ton
        # cua chung duoc dem (tester vong 1: truoc day --check SAI "label_id NULL"). Raw 20/09: 0 dong.
        insert(db, "t_stock_movement", "FAC01", stock_movement_id=9100, label_id=None, i_gr_plan_id=800, bin_id=1,
               stock_status="D025001", operation_type="D026001", gr_qty=5, total_gi_qty=0, stock_qty=5,
               i_state="RUNNING")
        insert(db, "t_stock_movement", "FAC01", stock_movement_id=9101, label_id=None, i_gr_plan_id=800, bin_id=1,
               stock_status="D025002", operation_type="D026001", gr_qty=2, total_gi_qty=2, stock_qty=0,
               i_state="RUNNING")
        rc = run()
        st = {}
        e = oh_errs(db, stats=st)
        check("(o12) dong khong nhan -> dung 0, --check sach %s" % e, rc == 0 and e == [] and chk() == 0)
        check("(o12) giu ca hai dong khong nhan", n("fact_stock_onhand") == 6 and st.get("onhand_rows") == (6, 6))
        check("(o12) dem dong khong nhan (dong, con ton, tong ton) %s" % (st.get("onhand_no_label"),),
              st.get("onhand_no_label") == (2, 1, "5"))
        check("(o12) tong ton theo trang thai co dong khong nhan %s" % (st.get("onhand_by_status"),),
              st.get("onhand_by_status") == {"D025001": (4, "26.5"), "D025002": (2, "3")})
        # nhan that trung van SAI khi co dong NULL (kiem trung chi bo qua NULL)
        q("UPDATE mes_core.fact_stock_onhand SET label_id = 9002 WHERE src_id = 9001")
        e = oh_errs(db)
        check("(o12) trung nhan that van bat khi co dong NULL %s" % e, any("trung label_id" in x for x in e))
        q("DELETE FROM public.t_stock_movement WHERE stock_movement_id IN (9100, 9101)")
        rc = run()
        check("sau (o12) sach", rc == 0 and oh_errs(db) == [] and n("fact_stock_onhand") == 4)
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


_ENV0 = {k: os.environ.get(k) for k in ENV_KEYS}
if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)

restore_env(_ENV0)
CLOCK.show()
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n_checks))
sys.exit(1 if fails else 0)
