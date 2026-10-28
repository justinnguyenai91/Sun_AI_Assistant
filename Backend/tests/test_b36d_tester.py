# -*- coding: utf-8 -*-
"""B36d — kiem thu doc lap: canh cay 'chua' last = least(ngay xoa con, ngay xoa cha) (H12=a).

Ca pha ma test cua coder chua phu:
  - cha chi co o nha may khac (line 50 DJVN1 DELETED co ngay): con tro (50, FAC01) khong canh; con tro (50, DJVN1)
    an dung ngay xoa do. (id trung giua hai nha may trong mot raw -> kg_node trung, --check da chan tu truoc.)
  - cha DELETED u = i (line 98) -> con RUNNING NULL; dot bien u > i -> u >= i phai do.
  - nhieu tang: part 7 DELETED, line 70 RUNNING, process 71 RUNNING -> 7->70 co ngay, 70->71 NULL (chi cha truc tiep).
  - cha DELETED nhung u < i (rac) -> bo qua; cha HIDDEN sua sau tao -> khong phai xoa; 'deleted' chu thuong -> khong.
  - cha DELETED u > i cung ngay tao con -> last = first (khong dem dao).
  - ranh gioi nam: cha xoa 31/12/2025 23:30, con tao 01/01/2026 00:10 -> last 31/12 < first 01/01 (chi dem), con xoa
    02/01 -> least giu 31/12.
  - tang tram -> may: tram 120 DELETED co ngay, may 35 RUNNING -> ngay tram.
  - dot bien: bo least cha trong core_98_kg.sql (ban chep trong mkdtemp: ca 8 tang / chi tang line->process / chi tang
    tram->may) va trong _kg_edge_src_sql (bo cha / u > i thanh u >= i) -> --check SAI.
Container tam sun_test_<ngau nhien>; khong dung sun_dw, khong Groq / MES.
Chay: python tests/test_b36d_tester.py (tu Backend).
"""
import io
import logging
import os
import secrets
import shutil
import sys
import tempfile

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
PARENT_CASE = "CASE WHEN p.i_state = 'DELETED' AND p.i_dte_log_u > p.i_dte_log_i THEN p.i_dte_log_u::date END"


def check(name, cond):
    global fails, n
    n += 1
    print(("DAT  " if cond else "SAI  ") + name)
    if not cond:
        fails += 1


def seed_tester(db):
    ins = lambda t, fac="FAC01", **kw: insert(db, t, fac, **kw)  # noqa: E731
    # trung id cha khac nha may
    # (id trung giua hai nha may trong mot raw -> kg_node trung, --check da chan tu truoc: khong dung ca do)
    ins("t_md_line", "DJVN1", line_id=50, part_id=1, i_code="L50", i_name="L50 djvn", i_state="DELETED")
    ins("t_md_process", process_id=60, line_id=50, i_code="P60", name="p60", final_yn="N", i_state="RUNNING")
    ins("t_md_process", process_id=61, line_id=50, line_i_factory_code="DJVN1", i_code="P61", name="p61",
        final_yn="N", i_state="RUNNING")
    # nhieu tang
    ins("t_md_part", part_id=7, group_id=1, i_code="PA7", i_name="pa7", i_state="DELETED")
    ins("t_md_line", line_id=70, part_id=7, i_code="L70", i_name="L70", i_state="RUNNING")
    ins("t_md_process", process_id=71, line_id=70, i_code="P71", name="p71", final_yn="N", i_state="RUNNING")
    # cha rac / khong phai xoa
    ins("t_md_line", line_id=80, part_id=1, i_code="L80", i_name="L80", i_state="DELETED")
    ins("t_md_process", process_id=81, line_id=80, i_code="P81", name="p81", final_yn="N", i_state="RUNNING")
    ins("t_md_line", line_id=82, part_id=1, i_code="L82", i_name="L82", i_state="HIDDEN")
    ins("t_md_process", process_id=83, line_id=82, i_code="P83", name="p83", final_yn="N", i_state="RUNNING")
    ins("t_md_line", line_id=84, part_id=1, i_code="L84", i_name="L84", i_state="deleted")
    ins("t_md_process", process_id=85, line_id=84, i_code="P85", name="p85", final_yn="N", i_state="RUNNING")
    # cung ngay
    ins("t_md_line", line_id=90, part_id=1, i_code="L90", i_name="L90", i_state="DELETED")
    ins("t_md_process", process_id=91, line_id=90, i_code="P91", name="p91", final_yn="N", i_state="RUNNING")
    # ranh gioi nam
    ins("t_md_line", line_id=95, part_id=1, i_code="L95", i_name="L95", i_state="DELETED")
    ins("t_md_process", process_id=96, line_id=95, i_code="P96", name="p96", final_yn="N", i_state="RUNNING")
    ins("t_md_process", process_id=97, line_id=95, i_code="P97", name="p97", final_yn="N", i_state="DELETED")
    # cha DELETED u = i (khong de lai ngay xoa) -> con RUNNING NULL
    ins("t_md_line", line_id=98, part_id=1, i_code="L98", i_name="L98", i_state="DELETED")
    ins("t_md_process", process_id=99, line_id=98, i_code="P99", name="p99", final_yn="N", i_state="RUNNING")
    # tram -> may
    ins("t_md_work_station", workstation_id=120, process_id=10, i_code="W120", i_name="ws120", i_state="DELETED")
    ins("t_md_equipment_id", i_equipment_id_id=35, i_equipment_code_id=20, i_equipment_group_id=1, i_code="EQ35",
        i_name="may 35", i_state="RUNNING", i_equipment_workstation_id=120)
    lr.psql("; ".join("UPDATE public.%s SET i_dte_log_i = '2026-01-10 08:00', i_dte_log_u = '2026-01-10 08:00'" % t
                      for t in _TREE), db)
    u = ("UPDATE public.t_md_line SET i_dte_log_u = '2026-03-05 10:00' WHERE line_id = 50 AND i_factory_code = 'DJVN1'; "
         "UPDATE public.t_md_part SET i_dte_log_u = '2026-02-20 10:00' WHERE part_id = 7; "
         "UPDATE public.t_md_line SET i_dte_log_i = '2026-02-01 10:00', i_dte_log_u = '2026-01-15 10:00' "
         "WHERE line_id = 80; "
         "UPDATE public.t_md_line SET i_dte_log_u = '2026-03-01 10:00' WHERE line_id IN (82, 84); "
         "UPDATE public.t_md_line SET i_dte_log_i = '2026-01-01 06:00', i_dte_log_u = '2026-04-04 23:59' "
         "WHERE line_id = 90; "
         "UPDATE public.t_md_process SET i_dte_log_i = '2026-04-04 07:00', i_dte_log_u = '2026-04-04 07:00' "
         "WHERE process_id = 91; "
         "UPDATE public.t_md_line SET i_dte_log_i = '2025-06-01 08:00', i_dte_log_u = '2025-12-31 23:30' "
         "WHERE line_id = 95; "
         "UPDATE public.t_md_process SET i_dte_log_i = '2026-01-01 00:10', i_dte_log_u = '2026-01-01 00:10' "
         "WHERE process_id = 96; "
         "UPDATE public.t_md_process SET i_dte_log_i = '2026-01-01 00:10', i_dte_log_u = '2026-01-02 09:00' "
         "WHERE process_id = 97; "
         "UPDATE public.t_md_work_station SET i_dte_log_u = '2026-02-14 11:00' WHERE workstation_id = 120")
    lr.psql(u, db)


def edges(q, where):
    return q("SELECT string_agg(src_id || '>' || dst_id || ':' || coalesce(first_date::text, '-') || ':' || "
             "coalesce(last_date::text, '-'), ',' ORDER BY src_id, dst_id) FROM mes_core.kg_edge WHERE rel = 'chua' "
             "AND " + where)


def with_sql(pairs, fn):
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


# ---- phan thuan: tim cau goc trong SQL de dot bien co cho bam
# MHM-P2b1: canh cay KG SINH (bc._kg_cay_canh_sql) ghep vao dong danh dau luc load_sql -> doc SQL DA GHEP (SQL chay that)
_core_txt = bc._ghep_sinh("core_98_kg.sql", open(os.path.join(bc.SQL_DIR, "core_98_kg.sql"), encoding="utf-8").read())


def build_da_ghep(T, d):
    """build_db tren ban sao da ghi SQL DA GHEP: tat ghep (bc.SQL_SINH rong) trong luc build, tra lai sau."""
    sinh = dict(bc.SQL_SINH)
    bc.SQL_SINH.clear()
    try:
        bc.build_db(T, "FAC01", sql_dir=d)
    finally:
        bc.SQL_SINH.update(sinh)
check("core_98_kg: %d CASE cha (moi tang cay)" % _core_txt.count(PARENT_CASE),
      _core_txt.count(PARENT_CASE) == len(bc.KG_TREE))
_src = bc._kg_edge_src_sql("DJVN1", sorted(set(bc.KG_TREE_RELS.values())))  # MHM-P2b1: moi rel cay (chua + phan_loai)
check("_kg_edge_src_sql DJVN1: cha doc theo (pk, nha may cua con) o moi tang",
      _src.count("WHERE (y.") >= 2 * len(bc.KG_TREE) and "AND y.i_state = 'DELETED'" in _src)
try:
    bc._kg_edge_src_sql("XYZ1", [bc.KG_TREE_REL])
    check("nha may la -> CoreError", False)
except bc.CoreError:
    check("nha may la -> CoreError", True)


def mutate_build(T, label, old, new, count=None):
    """Chep thu muc SQL vao mkdtemp, thay chuoi trong core_98_kg.sql, dung lai core, --check phai SAI."""
    tmp = tempfile.mkdtemp(prefix="b36d_tester_")
    try:
        d = os.path.join(tmp, "sql")
        shutil.copytree(bc.SQL_DIR, d)
        p = os.path.join(d, "core_98_kg.sql")
        txt = bc._ghep_sinh("core_98_kg.sql", open(p, encoding="utf-8").read())
        k = txt.count(old)
        txt2 = txt.replace(old, new) if count is None else txt.replace(old, new, count)
        open(p, "w", encoding="utf-8").write(txt2)
        check("dot bien %s: tim thay %d cho" % (label, k), k >= 1 and txt2 != txt)
        build_da_ghep(T, d)
        e = bc.check_db(T, "FAC01", {})
        check("dot bien %s -> --check SAI (%d loi)" % (label, len(e)), len(e) > 0)
    finally:
        shutil.rmtree(tmp)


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
        seed_tester(T)
        try:
            bc.build_db(T, "FAC01")
            check("build_db", True)
        except Exception as e:  # noqa: BLE001
            check("build_db: %s" % str(e)[:300], False)
            return
        q = lambda s: lr.psql(s, T)  # noqa: E731

        # MHM-B1-LOC: canh cay loc theo nha may — KG FAC01 khong duoc chua canh cua DJVN1 (truoc day ro ri
        # qua tap ngoai le cay to chuc). Con tro cheo nha may (process 60: FAC01 tro line DJVN1; process 61:
        # FAC01 tro line DJVN1 qua line_i_factory_code) khong thuoc KG nao: canh chi ton tai khi ca hai dau
        # deu cua cung nha may. An ngay xoa cua con tro DJVN1 o tang line->process van duoc bao boi cac ca
        # cung nha may (line 90/95/98) va cac tang khac (part 7, tram 120).
        got = edges(q, "src_type = 'line' AND src_id = 50")
        check("line 50 chi co o DJVN1: KG FAC01 khong canh %s" % got, got == [])
        bc.build_db(T, "DJVN1")
        got = edges(q, "src_type = 'line' AND src_id = 50")
        check("line 50 chi co o DJVN1: KG DJVN1 cung khong canh cheo %s" % got, got == [])
        bc.build_db(T, "FAC01")
        got = edges(q, "(src_type = 'part' AND src_id = 7) OR (src_type = 'line' AND src_id = 70)")
        check("nhieu tang: part 7 xoa -> 7>70 co ngay, 70>71 NULL (chi cha truc tiep) %s" % got,
              got == ["7>70:2026-01-10:2026-02-20,70>71:2026-01-10:-"])
        got = edges(q, "src_type = 'line' AND src_id IN (80, 82, 84)")
        check("cha DELETED u < i / HIDDEN / 'deleted' thuong -> NULL %s" % got,
              got == ["80>81:2026-02-01:-,82>83:2026-01-10:-,84>85:2026-01-10:-"])
        got = edges(q, "src_type = 'line' AND src_id = 98")
        check("cha DELETED u = i -> con RUNNING NULL %s" % got, got == ["98>99:2026-01-10:-"])
        got = edges(q, "src_type = 'line' AND src_id = 90")
        check("cha xoa 23:59 cung ngay con tao -> last = first %s" % got, got == ["90>91:2026-04-04:2026-04-04"])
        got = edges(q, "src_type = 'line' AND src_id = 95")
        check("ranh gioi nam: cha xoa 31/12 23:30, con tao 01/01 -> last 2025-12-31 %s" % got,
              got == ["95>96:2026-01-01:2025-12-31,95>97:2026-01-01:2025-12-31"])
        got = edges(q, "src_type = 'work_station' AND src_id = 120")
        check("tram 120 xoa -> may 35 RUNNING an ngay tram %s" % got, got == ["120>35:2026-01-10:2026-02-14"])
        got = q("SELECT count(*) FROM mes_core.kg_edge WHERE rel = 'chua' AND last_date < first_date")
        st = {}
        e = bc.check_db(T, "FAC01", st)
        check("--check sach %s" % [x[:200] for x in e][:3], e == [])
        rev = (st.get("kg_time_hl_rev") or {}).get("FAC01|chua")
        check("last < first: core %s = --check dem %s (95>96, 95>97)" % (got, rev),
              got == [str(rev)] and rev is not None and rev >= 2)

        # ---- dot bien phep tinh lai
        k, e1 = with_sql([("y.i_dte_log_u > y.i_dte_log_i)::date)", "y.i_dte_log_u >= y.i_dte_log_i)::date)")],
                         lambda: bc.check_db(T, "FAC01", {}))
        check("dot bien tinh lai u > i -> u >= i cua cha: tim %d, --check SAI (%d loi)" % (k, len(e1)),
              k >= 1 and len(e1) > 0)
        k, e1 = with_sql([("AND y.i_state = 'DELETED' AND y.i_dte_log_u > y.i_dte_log_i", "AND false")],
                         lambda: bc.check_db(T, "FAC01", {}))
        check("dot bien tinh lai bo ngay cha: tim %d, --check SAI (%d loi)" % (k, len(e1)), k >= 1 and len(e1) > 0)

        # ---- dot bien SQL core (ban chep trong mkdtemp); cuoi cung vi dung lai mes_core
        mutate_build(T, "core bo least cha moi tang cay", PARENT_CASE, "NULL::date")
        # tang line->process la CASE cha thu 6, tram->may thu 8: bo tung cai
        parts = _core_txt.split(PARENT_CASE)
        for idx, lab in ((5, "line->process"), (7, "tram->may")):
            tmp = tempfile.mkdtemp(prefix="b36d_tester_")
            try:
                d = os.path.join(tmp, "sql")
                shutil.copytree(bc.SQL_DIR, d)
                txt = "".join(parts[i] + (("NULL::date" if i == idx else PARENT_CASE) if i < len(parts) - 1 else "")
                              for i in range(len(parts)))
                open(os.path.join(d, "core_98_kg.sql"), "w", encoding="utf-8").write(txt)
                check("dot bien core chi tang %s: doi dung 1 cho" % lab,
                      txt.count(PARENT_CASE) == len(bc.KG_TREE) - 1)
                build_da_ghep(T, d)
                e = bc.check_db(T, "FAC01", {})
                check("dot bien core chi tang %s -> --check SAI (%d loi)" % (lab, len(e)), len(e) > 0)
            finally:
                shutil.rmtree(tmp)
        # dung lai ban that -> sach
        bc.build_db(T, "FAC01")
        check("dung lai SQL that -> --check sach", bc.check_db(T, "FAC01", {}) == [])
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
