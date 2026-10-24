# -*- coding: utf-8 -*-
"""B36d — canh cay to chuc ('chua'): last_date = least(ngay xoa con, ngay xoa cha).

Chu san pham chot B36c-1 = a (04/10) va H12 = a (06/10). "Ngay xoa" cua mot nut = i_dte_log_u::date khi DELETED va
u > i; least() bo qua NULL. Nghia la: cha DELETED co ngay xoa khep canh du con RUNNING / HIDDEN / DELETED; con xoa
truoc cha giu ngay con; cha DELETED ma u = i (MES khong de lai ngay xoa) -> chi xet con, khong doan.

Nen: _core_base.seed (line 3 DELETED, tram 101 DELETED) + seed_b36d. Chi TMS (FAC01). Container tam sun_test_<ngau
nhien>. Khong dung sun_dw, khong goi Groq / MES.
Ca pha: phep tinh lai bo ngay cha / doi least -> greatest -> --check SAI; sua tay last trong core -> --check SAI.
Chay: python tests/test_build_core_kg_b36d.py (tu Backend).
"""
import io
import logging
import os
import secrets
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from _core_base import insert, load_fixture, seed, sh, start_container  # noqa: E402
from _fact_base import ENV_KEYS, docker_ok, restore_env  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0
_TREE = ("t_md_factory", "t_md_plant", "t_md_team", "t_md_group", "t_md_part", "t_md_line", "t_md_process",
         "t_md_work_station", "t_md_equipment_id")
# Tinh tay (dst_id:first:last) cua canh line 3 (DELETED, tao 01/01, xoa 20/03 22:00 — gio dia phuong, khong +7) ->
#  14 RUNNING tao 10/01: last = ngay xoa cha 20/03
#  15 DELETED xoa 15/02 (truoc cha): giu ngay xoa con 15/02
#  16 DELETED u = i (con khong co ngay xoa): least(NULL, 20/03) = ngay cha
#  17 HIDDEN: khong phai DELETED -> ngay xoa cha
#  18 RUNNING tao 01/05 (sau khi cha xoa): first 01/05 > last 20/03 -> giu, --check chi dem (hl_rev)
#  19 DELETED xoa 10/04 (sau cha): least -> ngay cha 20/03
WANT_L3 = ["14:2026-01-10:2026-03-20", "15:2026-01-10:2026-02-15", "16:2026-01-10:2026-03-20",
           "17:2026-01-10:2026-03-20", "18:2026-05-01:2026-03-20", "19:2026-01-10:2026-03-20"]


def check(name, cond):
    global fails, n
    n += 1
    print(("DAT  " if cond else "SAI  ") + name)
    if not cond:
        fails += 1


def seed_b36d(db, fac):
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731
    for pid, st in ((14, "RUNNING"), (15, "DELETED"), (16, "DELETED"), (17, "HIDDEN"), (18, "RUNNING"),
                    (19, "DELETED")):
        ins("t_md_process", process_id=pid, line_id=3, i_code="P%d" % pid, name="p%d" % pid, final_yn="N",
            i_state=st)
    # may 33 RUNNING / 34 DELETED (co ngay) duoi tram 101 DELETED nhung tram khong co ngay xoa (u = i) -> 33 NULL,
    # 34 giu ngay xoa cua chinh no
    ins("t_md_equipment_id", i_equipment_id_id=33, i_equipment_code_id=20, i_equipment_group_id=1, i_code="EQ33",
        i_name="may 33", i_state="RUNNING", i_equipment_workstation_id=101)
    ins("t_md_equipment_id", i_equipment_id_id=34, i_equipment_code_id=20, i_equipment_group_id=1, i_code="EQ34",
        i_name="may 34", i_state="DELETED", i_equipment_workstation_id=101)
    # insert mac dinh now() -> ghim moc
    lr.psql("; ".join("UPDATE public.%s SET i_dte_log_i = '2026-01-10 08:00', i_dte_log_u = '2026-01-10 08:00'" % t
                      for t in _TREE), db)
    lr.psql("UPDATE public.t_md_line SET i_dte_log_i = '2026-01-01 08:00', i_dte_log_u = '2026-03-20 22:00' "
            "WHERE line_id = 3; "
            "UPDATE public.t_md_process SET i_dte_log_u = '2026-02-15 09:00' WHERE process_id = 15; "
            "UPDATE public.t_md_process SET i_dte_log_u = '2026-04-10 09:00' WHERE process_id = 19; "
            "UPDATE public.t_md_process SET i_dte_log_u = '2026-04-01 09:00' WHERE process_id IN (14, 17); "
            "UPDATE public.t_md_process SET i_dte_log_i = '2026-05-01 07:00', i_dte_log_u = '2026-05-01 07:00' "
            "WHERE process_id = 18; "
            "UPDATE public.t_md_equipment_id SET i_dte_log_u = '2026-02-02 10:00' WHERE i_equipment_id_id = 34", db)


def edges(q, where):
    return q("SELECT string_agg(dst_id || ':' || coalesce(first_date::text, '-') || ':' || "
             "coalesce(last_date::text, '-'), ',' ORDER BY dst_id) FROM mes_core.kg_edge WHERE rel = 'chua' AND " + where)


def with_sql(pairs, fn):
    """Boc bc._psql: thay chuoi trong MOI truy van --check; tra (so truy van bi sua, ket qua fn())."""
    hit, orig = [], bc._psql

    def cut(sql, db):
        new = sql
        for a, b in pairs:
            new = new.replace(a, b)
        if new != sql:
            hit.append(1)
        return orig(new, db)
    bc._psql = cut
    try:
        r = fn()
        return len(hit), r
    finally:
        bc._psql = orig


# ---- phan thuan (khong docker): ca hai phia dung least(ngay xoa con, ngay xoa cha) o moi tang cua cay
# MHM-P2b1: moi rel cay (chua + phan_loai cua B) -> du len(KG_TREE) tang
_s = bc._kg_edge_src_sql("FAC01", sorted(set(bc.KG_TREE_RELS.values())))
check("_kg_edge_src_sql: least(ngay xoa con, ngay xoa cha) o du %d tang" % len(bc.KG_TREE),
      _s.count("least(CASE WHEN x.i_state = 'DELETED' AND x.i_dte_log_u > x.i_dte_log_i") == len(bc.KG_TREE)
      and _s.count("AND y.i_state = 'DELETED' AND y.i_dte_log_u > y.i_dte_log_i") == len(bc.KG_TREE))
# MHM-P2b1: canh cay KG SINH ghep vao dong danh dau -> doc SQL chay that (doan core_98_kg.sql cua load_sql())
_core = bc.load_sql().split("-- >>> core_98_kg.sql\n", 1)[1].split("\n-- >>> ", 1)[0]
check("core_98_kg: moi last cua cay = least(ngay xoa con, ngay xoa cha)",
      _core.count("least(CASE WHEN c.i_state = 'DELETED' AND c.i_dte_log_u > c.i_dte_log_i") == len(bc.KG_TREE)
      and _core.count("CASE WHEN p.i_state = 'DELETED' AND p.i_dte_log_u > p.i_dte_log_i THEN p.i_dte_log_u::date END)")
      == len(bc.KG_TREE))


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    saved = {k: os.environ.get(k) for k in ENV_KEYS}
    try:
        if not start_container(cname, check):
            return
        T = "raw_tms_20260918"
        lr.psql("CREATE DATABASE %s" % T)
        load_fixture(cname, T, check)
        seed(T, "FAC01")
        seed_b36d(T, "FAC01")
        bc.build_db(T, "FAC01")
        q = lambda s: lr.psql(s, T)  # noqa: E731

        got = edges(q, "src_type = 'line' AND src_id = 3")
        check("line 3 DELETED -> con: dung tinh tay %s" % got, got == [",".join(WANT_L3)])
        got = edges(q, "src_type = 'work_station' AND src_id = 101")
        check("tram 101 DELETED u = i -> may 33 NULL, may 34 giu ngay xoa cua no %s" % got,
              got == ["33:2026-01-10:-,34:2026-01-10:2026-02-02"])
        got = edges(q, "src_type = 'line' AND src_id = 1")
        check("line 1 RUNNING -> con RUNNING last NULL (khong doi) %s" % got,
              got == ["10:2026-01-10:-,11:2026-01-10:-"])
        got = edges(q, "src_type = 'part' AND dst_id = 3")
        check("part 1 RUNNING -> line 3 DELETED: ngay xoa con (luat cu) %s" % got, got == ["3:2026-01-10:2026-03-20"])
        got = q("SELECT count(*) FROM mes_core.kg_edge WHERE rel = 'chua' AND last_date IS NOT NULL")
        # 6 canh duoi line 3 + part 1 -> line 3 + tram 101 -> may 34 = 8 (tram 101 khong ngay xoa: 33 NULL)
        check("so canh chua co last = 8 %s" % got, got == ["8"])

        st = {}
        e = bc.check_db(T, "FAC01", st)
        check("--check sach %s" % [x[:200] for x in e][:3], e == [])
        rev = st.get("kg_time_hl_rev") or {}
        check("hieu_luc last < first chi dem (18 tao sau khi cha xoa) %s" % rev, rev.get("FAC01|chua") == 1)

        # ---- ca pha 1: phep tinh lai bo ngay cha (= luat cu) -> lech core -> SAI
        k, e1 = with_sql([("AND y.i_state = 'DELETED' AND y.i_dte_log_u > y.i_dte_log_i", "AND false")],
                         lambda: bc.check_db(T, "FAC01", {}))
        check("dot bien tinh lai bo ngay cha: tim thay (%d)" % k, k >= 1)
        check("dot bien tinh lai bo ngay cha -> --check SAI (%d loi)" % len(e1), len(e1) > 0)
        # ---- ca pha 2: least -> greatest (15 xoa truoc cha, 19 sau cha) -> SAI
        k, e1b = with_sql([("least(CASE WHEN x.i_state", "greatest(CASE WHEN x.i_state")],
                          lambda: bc.check_db(T, "FAC01", {}))
        check("dot bien tinh lai greatest: tim thay (%d)" % k, k >= 1)
        check("dot bien tinh lai greatest -> --check SAI (%d loi)" % len(e1b), len(e1b) > 0)

        # ---- ca pha 3: sua tay last mot canh trong core -> SAI; tra lai -> sach
        q("UPDATE mes_core.kg_edge SET last_date = NULL WHERE rel = 'chua' AND src_type = 'line' AND src_id = 3 "
          "AND dst_id = 14")
        e2 = bc.check_db(T, "FAC01", {})
        check("sua tay last canh 3 -> 14 = NULL -> --check SAI (%d loi)" % len(e2), len(e2) > 0)
        q("UPDATE mes_core.kg_edge SET last_date = '2026-03-21' WHERE rel = 'chua' AND src_type = 'line' "
          "AND src_id = 3 AND dst_id = 14")
        e3 = bc.check_db(T, "FAC01", {})
        check("sua tay last lech 1 ngay -> --check SAI (%d loi)" % len(e3), len(e3) > 0)
        q("UPDATE mes_core.kg_edge SET last_date = '2026-03-20' WHERE rel = 'chua' AND src_type = 'line' "
          "AND src_id = 3 AND dst_id = 14")
        e4 = bc.check_db(T, "FAC01", {})
        check("tra lai -> --check sach", e4 == [])
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])


if __name__ == "__main__":
    if docker_ok():
        docker_part()
    else:
        check("docker co san", False)
    print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n))
    sys.exit(1 if fails else 0)
