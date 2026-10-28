# -*- coding: utf-8 -*-
"""B36 — tester vong 1: co tinh lam hong moc thoi gian cua kg_edge (time_kind / first_date / last_date).

Ca:
  * cay: cha DELETED ma con RUNNING; con doi cha (u > i, khong DELETED); con DELETED qua ranh gioi nam; con tao truoc
    cha (first = ngay cha); con DELETED truoc khi cha duoc tao (last < first — do hanh vi --check);
  * PO: actual_end < plan_date; plan_date NULL co / khong co actual_*; actual_end < actual_start; qua ranh gioi nam;
    plan_date dang 'YYYYMMDD';
  * bom_con: cung cap cha-con nhieu valid_from (rac, rong, NULL, 29/02 nhuan / khong nhuan, thang 13, '0000-01-01');
  * hai nha may: dong line id 1 cua FAC02 lot vao raw TMS voi ngay tao khac -> first_date khong lay ngay FAC02;
    DJVN dung ngay cua DJVN;
  * _check_kg_time tren bang kg_edge rong -> [] va kg_time {}.

Container tam sun_test_<ngau nhien>, thu muc mkdtemp xoa qua dung bien do. Khong dung sun_dw / _data. Khong Groq/MES.
Chay:  python tests/test_tester_b36.py   (tu thu muc Backend).
"""
import io
import logging
import os
import secrets
import shutil
import sys
import tempfile

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from _fact_base import DB, IMAGE, docker_ok, insert, restore_env, sh  # noqa: E402
from _sun_core_base import DJVN, SAVED_KEYS, start  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def has(errs, *wants):
    return all(any(w in e for e in errs) for w in wants)


_TREE = ("t_md_factory", "t_md_plant", "t_md_team", "t_md_group", "t_md_part", "t_md_line", "t_md_process",
         "t_md_work_station", "t_md_equipment_id")


def seed(T):
    ins = T.ins
    # moc chung cho moi dong cay co san
    T.q("; ".join("UPDATE public.%s SET i_dte_log_i = '2026-01-10 08:00', i_dte_log_u = '2026-01-10 08:00'" % t
                  for t in _TREE))
    # cha DELETED (process 20) ma con RUNNING (tram 200)
    ins("t_md_process", process_id=20, line_id=1, i_code="P20", name="p20", final_yn="N", i_state="DELETED",
        i_dte_log_i="2026-01-05 08:00", i_dte_log_u="2026-03-03 09:00")
    ins("t_md_work_station", workstation_id=200, process_id=20, i_code="W200", i_name="w200", i_state="RUNNING",
        i_dte_log_i="2026-01-06 08:00", i_dte_log_u="2026-01-06 08:00")
    # con doi cha: tram 201 RUNNING, tao 2025-06-01 (truoc process 10), sua 2026-05-05
    ins("t_md_work_station", workstation_id=201, process_id=10, i_code="W201", i_name="w201", i_state="RUNNING",
        i_dte_log_i="2025-06-01 08:00", i_dte_log_u="2026-05-05 08:00")
    # con DELETED qua ranh gioi nam (31/12 23:00 -> 01/01 00:30), cha process 10 tao 2025-12-01
    T.q("UPDATE public.t_md_process SET i_dte_log_i = '2025-12-01 08:00' WHERE process_id = 10")
    ins("t_md_work_station", workstation_id=203, process_id=10, i_code="W203", i_name="w203", i_state="DELETED",
        i_dte_log_i="2025-12-31 23:00", i_dte_log_u="2026-01-01 00:30")
    # con DELETED truoc khi cha duoc tao: process 21 tao 2026-06-01, tram 202 tao 2025-01-01 xoa 2025-06-01
    ins("t_md_process", process_id=21, line_id=1, i_code="P21", name="p21", final_yn="N", i_state="RUNNING",
        i_dte_log_i="2026-06-01 08:00", i_dte_log_u="2026-06-01 08:00")
    ins("t_md_work_station", workstation_id=202, process_id=21, i_code="W202", i_name="w202", i_state="DELETED",
        i_dte_log_i="2025-01-01 08:00", i_dte_log_u="2025-06-01 08:00")

    def po(pid, plan, start=None, end=None):
        ins("t_md_production_order", i_prod_order_id=pid, i_prod_order_no="PO%d" % pid, line_id=1, model_id=42,
            i_plan_date=plan, i_actual_start_time=start, i_actual_end_time=end, i_prod_status="D019003",
            i_po_type="D020001", i_plan_qty=10, i_actual_qty=1, i_state="RUNNING")
    po(600, "2026-09-20", "2026-09-10 07:00", "2026-09-12 17:00")   # xong truoc ke hoach
    po(601, None, "2026-09-15 23:59")                               # khong ke hoach, dang chay
    po(602, None, "2026-09-15 08:00", "2026-09-14 08:00")           # end < start (rac)
    po(603, "2025-12-31", "2025-12-31 22:00", "2026-01-01 02:00")   # qua ranh gioi nam
    po(604, "20260918")                                             # ke hoach dang YYYYMMDD
    # BOM: cung cap 40 -> 45 nhieu valid_from; cap 40 -> 46 chi co '0000-01-01'
    for mid in (45, 46):
        ins("t_md_material_master", i_material_master_id=mid, i_code="M%d" % mid, i_name="m%d" % mid,
            i_state="RUNNING")
    vf = {80: "2026-01-01", 81: "2025-12-31", 82: None, 83: "", 84: "2024-02-29", 85: "2023-02-29", 86: "2025-13-01",
          87: "2024-02-28T00:00", 88: "2024/01/01"}
    for i, (bid, v) in enumerate(sorted(vf.items())):
        ins("t_md_flatting_bom", i_bom_id=bid, material_top_model_code_id=40 + i, material_parent_code_id=40,
            material_child_code_id=45, level=1 + i % 3, total_qty=1, i_state="RUNNING", i_valid_from=v)
    ins("t_md_flatting_bom", i_bom_id=89, material_top_model_code_id=40, material_parent_code_id=40,
        material_child_code_id=46, level=1, total_qty=1, i_state="RUNNING", i_valid_from="0000-01-01")


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b36_")
    saved = {k: os.environ.get(k) for k in SAVED_KEYS}
    try:
        got = start(cname, tmp, check)
        if got is None:
            return
        T, D = got
        q = T.q
        seed(T)
        try:
            bc.build_db(DB, "FAC01")
            built = True
        except bc.CoreError as ex:
            built = False
            print("   build loi:", str(ex)[-400:])
        check("dung TMS voi du lieu ban B36 xong", built)
        if not built:
            return

        def edge(where):
            r = q("SELECT coalesce(string_agg(concat_ws(':', coalesce(first_date::text, '-'), "
                  "coalesce(last_date::text, '-'), time_kind), ',' ORDER BY src_id, dst_id), '<khong>') "
                  "FROM mes_core.kg_edge WHERE " + where)
            return r[0] if r else "<rong>"

        st = {}
        e = bc.check_db(DB, "FAC01", st)
        # Chi ca 202 (con xoa truoc khi cha tao) duoc phep lam SAI; ghi ro de bao cao
        rest = [x for x in e if "chua: 1 canh last_date < first_date" not in x]
        check("du lieu ban B36 (tru ca 202) -> --check khong loi khac %s" % rest, rest == [])
        check("khong co lech tinh lai doc lap %s" % e, not has(e, "lech phep tinh lai doc lap"))

        # cay
        g = edge("rel = 'chua' AND src_type = 'line' AND dst_type = 'process' AND dst_id = 20")
        check("line 1 -> process 20 DELETED: first 2026-01-10 (ngay line), last 2026-03-03 %s" % g,
              g == "2026-01-10:2026-03-03:hieu_luc")
        g = edge("rel = 'chua' AND src_type = 'process' AND src_id = 20")
        # B36d (B36c-1 = a, H12 = a): last = least(ngay xoa con, ngay xoa cha) -> con RUNNING lay ngay xoa cha
        check("process 20 DELETED -> tram 200 RUNNING: first 2026-01-06, last 2026-03-03 (ngay xoa cha, B36d) %s" % g,
              g == "2026-01-06:2026-03-03:hieu_luc")
        g = edge("rel = 'chua' AND dst_type = 'work_station' AND dst_id = 201")
        check("tram 201 doi cha (RUNNING, u > i): first = ngay process 10, last NULL %s" % g,
              g == "2025-12-01:-:hieu_luc")
        g = edge("rel = 'chua' AND dst_type = 'work_station' AND dst_id = 203")
        check("tram 203 xoa qua ranh gioi nam: 2025-12-31 -> 2026-01-01 %s" % g, g == "2025-12-31:2026-01-01:hieu_luc")
        g = edge("rel = 'chua' AND dst_type = 'work_station' AND dst_id = 202")
        check("tram 202 xoa 2025-06-01, cha tao 2026-06-01: first 2026-06-01 last 2025-06-01 %s" % g,
              g == "2026-06-01:2025-06-01:hieu_luc")
        # Dieu phoi 27/09 (vong 2): hieu_luc last < first do raw bat thuong KHONG chan — giu gia tri raw, chi dem
        check("tram 202: --check KHONG SAI vi last < first cua canh hieu_luc %s" % e,
              not any("last_date < first_date" in x for x in e))
        check("tram 202: dem hieu_luc last < first = 1 %s" % st.get("kg_time_hl_rev"),
              st.get("kg_time_hl_rev") == {"FAC01|chua": 1})

        # PO. 602 (end 14/09 < start 15/09, raw rac): tu B36 vong 3 first = least(plan, start, end) -> 14/09, giu
        # dung raw, khong doan ngay nao sai
        for pid, want in ((600, "2026-09-10:2026-09-20"), (601, "2026-09-15:2026-09-15"),
                          (602, "2026-09-14:2026-09-15"), (603, "2025-12-31:2026-01-01"),
                          (604, "2026-09-18:2026-09-18")):
            for rel in ("po_tren_line", "po_lam_model"):
                g = edge("src_type = 'po' AND src_id = %d AND rel = '%s'" % (pid, rel))
                check("PO %d %s -> %s:su_kien %s" % (pid, rel, want, g), g == want + ":su_kien")

        # BOM
        g = q("SELECT concat_ws(':', coalesce(first_date::text, '-'), coalesce(last_date::text, '-'), time_kind, n_rows, "
              "bom_level) FROM mes_core.kg_edge WHERE rel = 'bom_con' AND src_id = 40 AND dst_id = 45")
        check("bom 40->45 nhieu valid_from: min hop le 2024-02-29, 9 top, lv 1 %s" % g,
              g == ["2024-02-29:-:hieu_luc:9:1"])
        g = q("SELECT coalesce(first_date::text, '-') FROM mes_core.kg_edge WHERE rel = 'bom_con' AND src_id = 40 "
              "AND dst_id = 46")
        check("bom 40->46 chi '0000-01-01' -> NULL %s" % g, g == ["-"])
        kt = st.get("kg_time") or {}
        check("kg_time co FAC01|po_tren_line day du %s" % kt.get("FAC01|po_tren_line"),
              (kt.get("FAC01|po_tren_line") or [0, -1, -2])[0] == (kt.get("FAC01|po_tren_line") or [0, -1, -2])[1]
              == (kt.get("FAC01|po_tren_line") or [0, -1, -2])[2])

        # PO khong ke hoach, chua chay: luat B03x "plan_date NULL di qua" (kho-du-lieu-MES.md: o NULL giu thanh mot
        # nhom, khong loc) -> PO hop le trong kho, --check KHONG duoc SAI chi vi canh PO khong co ngay. B36 vong 1 lam
        # SAI ca lan dung (4 bo tang 1 cu HONG vi dung dieu nay).
        insert(DB, "t_md_production_order", "FAC01", i_prod_order_id=605, i_prod_order_no="PO605", line_id=1,
               model_id=42, i_plan_date=None, i_prod_status="D019001", i_po_type="D020001", i_plan_qty=10,
               i_state="RUNNING")
        # B36 vong 3 (tu test_tester_b36v2 cua tester): PO 700 khong ke hoach, khong ngay bat dau, co ngay ket thuc
        # -> first cung lay ngay ket thuc (least gom actual_end), khong de first NULL roi SAI "(nguon co ngay)"
        insert(DB, "t_md_production_order", "FAC01", i_prod_order_id=700, i_prod_order_no="PO700", line_id=1,
               model_id=42, i_plan_date=None, i_actual_start_time=None, i_actual_end_time="2026-09-16 10:00",
               i_prod_status="D019003", i_po_type="D020001", i_plan_qty=10, i_actual_qty=1, i_state="RUNNING")
        bc.build_db(DB, "FAC01")
        e2 = bc.check_db(DB, "FAC01")
        g700 = edge("src_type = 'po' AND src_id = 700")
        check("PO 700 (plan NULL, start NULL, end 16/09) -> 2026-09-16:2026-09-16 x2 %s" % g700,
              g700 == "2026-09-16:2026-09-16:su_kien,2026-09-16:2026-09-16:su_kien")
        check("PO 700 -> khong lech tinh lai %s" % e2, not has(e2, "lech phep tinh lai doc lap"))
        in_core = q("SELECT count(*) FROM mes_core.fact_production_order WHERE po_id = 605")
        check("PO 605 plan_date NULL, chua chay: con trong fact_production_order %s" % in_core, in_core == ["1"])
        bad605 = [x for x in e2 if "po_" in x]
        check("PO 605 plan_date NULL, chua chay -> --check khong SAI vi canh PO %s" % bad605, bad605 == [])
        g605 = edge("src_type = 'po' AND src_id = 605")
        check("PO 605: neu con canh thi first/last NULL (khong doan ngay) %s" % g605,
              g605 in ("<khong>", "-:-:su_kien,-:-:su_kien"))
        q("DELETE FROM public.t_md_production_order WHERE i_prod_order_id IN (605, 700); "
          "DELETE FROM public.t_md_work_station WHERE workstation_id = 202")
        bc.build_db(DB, "FAC01")
        e3 = bc.check_db(DB, "FAC01")
        check("bo PO 605 + tram 202 -> --check sach %s" % e3, e3 == [])

        # dot bien core_98_kg.sql tren du lieu B36 -> --check SAI (hoac dung loi o ca ep kieu)
        smut = (
            ("PO last bo actual_end", "o.actual_start::date, o.actual_end::date)", "o.actual_start::date)", 2),
            ("cay last lay ngay sua cua cha", "THEN c.i_dte_log_u::date END", "THEN p.i_dte_log_u::date END", 8),
            ("cay first least thay greatest", "greatest(c.i_dte_log_i, p.i_dte_log_i)::date",
             "least(c.i_dte_log_i, p.i_dte_log_i)::date", 8),
            ("cay first +7 gio (doi mui gio)", "greatest(c.i_dte_log_i, p.i_dte_log_i)::date",
             "(greatest(c.i_dte_log_i, p.i_dte_log_i) + interval '7 hours')::date", 8),
            ("bom bo pg_input_is_valid", "AND pg_input_is_valid(btrim(x.i_valid_from), 'date')", "", 1),
        )
        for name, old, new, cnt in smut:
            d = os.path.join(tmp, "sql_" + str(abs(hash(name))))
            shutil.copytree(bc.SQL_DIR, d)
            f = os.path.join(d, "core_98_kg.sql")
            # MHM-P2b1: canh cay KG SINH -> ghi SQL DA GHEP roi sua; build tat ghep (bc.SQL_SINH rong) — xem duoi
            s0 = bc._ghep_sinh("core_98_kg.sql", open(f, encoding="utf-8").read())
            if s0.count(old) < 1:
                check("dot bien SQL '%s': khong tim thay doan can sua" % name, False)
                continue
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(s0.replace(old, new, cnt))
            sinh = dict(bc.SQL_SINH)
            bc.SQL_SINH.clear()
            try:
                try:
                    bc.build_db(DB, "FAC01", sql_dir=d)
                finally:
                    bc.SQL_SINH.update(sinh)
                em = bc.check_db(DB, "FAC01")
                check("dot bien SQL '%s' -> --check SAI lech tinh lai %s" % (name, em),
                      has(em, "kg_edge lech phep tinh lai doc lap"))
            except bc.CoreError as ex:
                check("dot bien SQL '%s' -> dung loi (chap nhan: on ao) %s" % (name, str(ex)[-120:]),
                      name == "bom bo pg_input_is_valid")
        bc.build_db(DB, "FAC01")
        check("dung lai SQL that sau dot bien -> sach", bc.check_db(DB, "FAC01") == [])

        # hai nha may: line id 1 FAC02 lot vao raw TMS, ngay tao 2027-06-06
        insert(DB, "t_md_line", "FAC02", line_id=1, part_id=1, i_code="L01X", i_name="l1 fac02", i_state="RUNNING",
               i_dte_log_i="2027-06-06 08:00", i_dte_log_u="2027-06-06 08:00")
        bc.build_db(DB, "FAC01")
        g = edge("rel = 'chua' AND src_type = 'line' AND src_id = 1 AND dst_type = 'process' AND dst_id = 10")
        check("line 1 FAC02 (tao 2027) khong keo first cua line1->process10 (FAC01) %s" % g, g == "2026-01-10:-:hieu_luc")
        e4 = bc.check_db(DB, "FAC01")
        check("line 1 FAC02 lot vao: khong lech tinh lai o canh (moc tinh dung nha may) %s" % e4,
              not any("kg_edge lech phep tinh lai" in x for x in e4))
        q("DELETE FROM public.t_md_line WHERE i_factory_code = 'FAC02'")
        bc.build_db(DB, "FAC01")
        check("bo dong FAC02 -> sach", bc.check_db(DB, "FAC01") == [])
        # DJVN: moc lay tu DB DJVN
        D.q("UPDATE public.t_md_process SET i_dte_log_i = '2024-04-04 08:00' WHERE process_id = 10; "
            "UPDATE public.t_md_line SET i_dte_log_i = '2024-03-03 08:00' WHERE line_id = 1")
        bc.build_db(DJVN, "DJVN1")
        g = bc.lr.psql("SELECT concat_ws(':', factory, first_date) FROM mes_core.kg_edge WHERE rel = 'chua' "
                       "AND src_type = 'line' AND src_id = 1 AND dst_id = 10", DJVN)
        check("DJVN line1->process10 first 2024-04-04 (ngay DJVN) %s" % g, g == ["DJVN1:2024-04-04"])
        check("DJVN --check sach", bc.check_db(DJVN, "DJVN1") == [])

        # _check_kg_time tren bang rong
        q("DELETE FROM mes_core.kg_edge")
        s = {}
        e5 = bc._check_kg_time(DB, s, "FAC01")
        check("_check_kg_time bang rong -> [] %s" % e5, e5 == [])
        check("_check_kg_time bang rong -> kg_time {} %s" % s.get("kg_time"), s.get("kg_time") == {})
        try:
            ok = bc.check([bc_src for bc_src in ("TMS",)]) is False
            check("check() dong tong ket khong vo khi kg_time rong (tra False vi bang rong)", ok)
        except Exception as ex:  # noqa: BLE001
            check("check() dong tong ket voi kg_edge rong nem %s: %s" % (type(ex).__name__, ex), False)
        _ = D
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


_ENV0 = {k: os.environ.get(k) for k in SAVED_KEYS}
if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env(_ENV0)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
