# -*- coding: utf-8 -*-
"""Ca co tinh lam hong fact_stock_onhand (B03e3), phan 1/3: dung co ban (o1) va sua tay so ton / xoa dong / chen dong
DELETED / sua vat tu, nguon vat tu, don vi, ten (o2..o5h) -> moi ca --check phai SAI; dung lai thi sach.
Phan 2/3 (cot cam, blocked, trang thai, kieu cot, dong khong nhan): test_build_core_onhand_hong_cot.py.
Phan 3/3 (dot bien SQL, canh gac, DJVN1 moc go-live): test_build_core_onhand_hong_dot.py.
Tach (B20b, ca giu nguyen, tong 110) vi mot file ~29 phut, vuot tran 25 phut/bo cua run_all; nen chung o
_onhand_base.py.

Chay:  python tests/test_build_core_onhand_hong.py   (tu thu muc Backend). Khong goi Groq / MES.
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

from _fact_base import ENV_KEYS, IMAGE, Clock, Env, docker_ok, restore_env, sh, start_db  # noqa: E402
from _onhand_base import base_ready, make_bad  # noqa: E402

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


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_bco_")
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_db(cname, check):
            return
        E = Env(tmp)
        db = E.db
        q, run, chk = E.q, E.run, E.chk
        blk("(o1)")
        # ------------------------------------------------------------------ (o1) co ban
        # Nen chung voi hai bo tach (B20c): seed + dung + --check qua _onhand_base.base_ready, khong lap lai o day
        st = {}
        e = base_ready(E, db, st)
        check("(o1) dung 0, --check sach %s" % e, e == [] and chk() == 0)
        check("(o1) 4 dong, vat tu theo nhan (9002 khac ke hoach, 9003 khong ke hoach) / chi tiet mo coi -> khong co",
              q("SELECT string_agg(src_id || ':' || coalesce(material_code, '-') || ':' || coalesce(material_source, '-') "
                "|| ':' || stock_qty, ',' ORDER BY src_id) FROM mes_core.fact_stock_onhand")
              == ["9001:M5:t_label:10,9002:M1:t_label:7.5,9003:M1:t_label:3,9004:-:-:4"])
        check("(o1) stats %s" % ({k: v for k, v in st.items() if k.startswith("onhand")},),
              st.get("onhand_rows") == (4, 4) and st.get("onhand_key_diff") == (0, 0)
              and st.get("onhand_by_status") == {"D025001": (3, "21.5"), "D025002": (1, "3")}
              and st.get("onhand_label_miss") == {"chi_tiet_mo_coi": (1, 1, "4")})

        bad = make_bad(E, db, check)
        blk("(o2-5)")
        # (o2) sua tay so ton: tong theo stock_status lech + phep tinh lai doc lap lech
        bad("o2", "UPDATE mes_core.fact_stock_onhand SET stock_qty = 11 WHERE src_id = 9001", "doc lap")
        bad("o2b", "UPDATE mes_core.fact_stock_onhand SET stock_qty = 11 WHERE src_id = 9001", "tong stock_qty")
        # (o3) xoa dong -> so dong lech raw
        bad("o3", "DELETE FROM mes_core.fact_stock_onhand WHERE src_id = 9002", "4 dong")
        # (o4) chen lai dong raw DELETED (9000, nhan 9001) -> so dong + trung nhan + doc lap
        bad("o4", "INSERT INTO mes_core.fact_stock_onhand (factory, as_of, src_id, label_id, material_code, stock_status, "
                  "blocked, stock_qty, before_go_live, state) VALUES ('FAC01', DATE '2026-09-18', 9000, 9001, 'M5', "
                  "'D025001', false, 999, false, 'DELETED')", "trung label_id")
        # (o5) doi vat tu -> chi phep tinh lai doc lap bat (tong ton khong doi)
        bad("o5", "UPDATE mes_core.fact_stock_onhand SET material_code = 'M1' WHERE src_id = 9001", "doc lap")
        # (o5b) doi vat tu ve theo ke hoach (M5) o dong nhan noi M1 -> doc lap bat
        bad("o5b", "UPDATE mes_core.fact_stock_onhand SET material_code = 'M5' WHERE src_id = 9002", "doc lap")
        # (o5c) B03e3c: doi nguon vat tu (ma giu nguyen) -> doc lap bat
        bad("o5c", "UPDATE mes_core.fact_stock_onhand SET material_source = 'gr_plan' WHERE src_id = 9001", "doc lap")
        bad("o5d", "UPDATE mes_core.fact_stock_onhand SET material_source = 't_label' WHERE src_id = 9004", "doc lap")
        # (o5e..g) tester B03e3c t5/t6: sua id / don vi / ten vat tu, GIU material_code -> doc lap phai bat
        bad("o5e", "UPDATE mes_core.fact_stock_onhand SET unit = 'EA' WHERE src_id = 9001", "doc lap")
        bad("o5f", "UPDATE mes_core.fact_stock_onhand SET unit = NULL WHERE src_id = 9001", "doc lap")
        bad("o5g", "UPDATE mes_core.fact_stock_onhand SET material_id = 41 WHERE src_id = 9002", "doc lap")
        bad("o5h", "UPDATE mes_core.fact_stock_onhand SET material_name = 'ten sai' WHERE src_id = 9003", "doc lap")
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
