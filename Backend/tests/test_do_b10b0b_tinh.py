# -*- coding: utf-8 -*-
"""B10b-0b — test tinh cho SQL do `app/dw/sql/do_b10b0b_po_gi.sql` (canh nhan SP -> PO -> lo qua GI production).

File chay bang `psql -U sun_dw` (chu so huu kho) nen moi cau ghi lot vao la ghi that. Bo kiem chi doc
(tach() / kiem(): SELECT/WITH, tu ghi, ham cam, cot cam, SELECT *, CTE nha may f) lay tu test_do_b10b0_tinh - khong
chep, sua mot cho la ca hai file cung doi. Them luat rieng cua B10b-0b:
  E. moi lan noi t_md_production_order theo (id, nha may) — po_no / id trung giua hai nha may (ke hoach B10b-0b).
  F. moi cau doc t_serial_label bo nhan SP chet (t_label va t_label_detail DELETED, luat B09c2b6) — mau so = Q3 B10b-0.
  G. moi lan doc mes_core.fact_stock_move co loc factory theo f; GI chi lay move_type production; moc DJVN 2026-06.
  H. moi lan doc t_good_issue_result (g) phai bo ket qua xuat DA XOA (g.i_state DISTINCT FROM 'DELETED') — gap tester
     tim thay 08/10: kiem_b ban dau chi kiem DELETED cho pattern t_serial_label, KHONG kiem cho t_good_issue_result;
     bo dong "AND g.i_state IS DISTINCT FROM 'DELETED'" trong Q1 van lot qua (kiem_b tra [] im lang). File that van
     dung (co dong nay), chi bo kiem (test) la thieu luoi an toan cho cot/bang MOI gia nhap o B10b-0b.
  D. dot bien ban sao trong tempfile.mkdtemp() -> bo kiem phai bat.
Chay:  python tests/test_do_b10b0b_tinh.py   (tu thu muc Backend). Khong goi kho / MES / Groq.
"""
import io
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from test_do_b10b0_tinh import CAM, Loi, kiem, tach  # noqa: E402

SQL_PATH = os.path.join(os.path.dirname(__file__), "..", "app", "dw", "sql", "do_b10b0b_po_gi.sql")
SO_CAU = 6  # Q0..Q5

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# (id, nha may): sau "t_md_production_order <alias> ON" phai co ca dieu kien id va i_factory_code truoc JOIN/WHERE ke
PO_JOIN_RX = re.compile(r"\bt_md_production_order\s+(\w+)\s+ON\b(.*?)(?=\b(?:LEFT\s+)?JOIN\b|\bWHERE\b|\bGROUP\b|\)|$)",
                        re.I | re.S)


def bo_chu_thich(sql):
    """Bo -- va /* */ (long nhau), giu nguyen chuoi '..' ('' la dau nhay). Chuoi E'..' / $tag$ khong ho tro -> Loi
    (file do khong dung; gap thi bao chu khong doan sai ranh chuoi)."""
    out = []
    i, n = 0, len(sql)
    while i < n:
        if sql.startswith("--", i):
            j = sql.find("\n", i)
            i = n if j < 0 else j
            out.append(" ")
        elif sql.startswith("/*", i):
            depth, i = 1, i + 2
            while i < n and depth:
                if sql.startswith("/*", i):
                    depth, i = depth + 1, i + 2
                elif sql.startswith("*/", i):
                    depth, i = depth - 1, i + 2
                else:
                    i += 1
            out.append(" ")
        elif sql[i] == "'":
            if i > 0 and sql[i - 1] in "eE":
                raise Loi("chuoi E'' khong ho tro")
            j = i + 1
            while True:
                j = sql.find("'", j)
                if j < 0:
                    raise Loi("chuoi khong dong")
                if sql.startswith("''", j):
                    j += 2
                    continue
                break
            out.append(sql[i:j + 1])
            i = j + 1
        elif sql[i] == "$":
            raise Loi("chuoi $ khong ho tro")
        else:
            out.append(sql[i])
            i += 1
    return "".join(out)


def kiem_b(sql):
    """Luat rieng B10b-0b tren van ban da bo chu thich + chuoi (tu khoa trong chuoi / chu thich khong tinh)."""
    loi = list(kiem(sql))
    if loi:
        return loi
    try:
        sach = tach(sql)
    except Loi as e:
        return ["khong tach duoc: %s" % e]
    # tach() thay chuoi bang '' -> gia tri chuoi ('DELETED', 'GI') kiem tren ban bo chu thich NHUNG giu chuoi
    # (bo chu thich truoc chuoi thi '--' nuot phan sau cua dong, ca bien muc 5)
    try:
        goc = bo_chu_thich(sql)
    except Loi as e:
        return ["khong tach duoc: %s" % e]
    cau = [c for c in sach.split(";") if c.strip()]
    cau_goc = [c for c in goc.split(";") if c.strip()]
    if len(cau) != len(cau_goc):
        return ["so cau lech khi bo chuoi (%d / %d)" % (len(cau), len(cau_goc))]
    for k, (c, cg) in enumerate(zip(cau, cau_goc), 1):
        for m in PO_JOIN_RX.finditer(c):
            a, dk = m.group(1), m.group(2)
            if not re.search(r"\b%s\s*\.\s*i_prod_order_id\s*=" % a, dk, re.I) \
                    or not re.search(r"\b%s\s*\.\s*i_factory_code\s*=" % a, dk, re.I):
                loi.append("cau %d noi PO khong theo (id, nha may)" % k)
        if re.search(r"\bt_serial_label\s+sl\b", c, re.I):
            if not (re.search(r"\bl\s*\.\s*i_state\s+IS\s+DISTINCT\s+FROM\s+'DELETED'", cg, re.I)
                    and re.search(r"\bd\s*\.\s*i_state\s+IS\s+DISTINCT\s+FROM\s+'DELETED'", cg, re.I)):
                loi.append("cau %d khong bo nhan SP chet" % k)
        # H (them 08/10): t_good_issue_result g phai bo ket qua xuat da xoa, khong chi t_serial_label
        if re.search(r"\bt_good_issue_result\s+g\b", c, re.I):
            if not re.search(r"\bg\s*\.\s*i_state\s+IS\s+DISTINCT\s+FROM\s+'DELETED'", cg, re.I):
                loi.append("cau %d khong bo GI result da xoa" % k)
        n_fact = len(re.findall(r"\bmes_core\s*\.\s*fact_stock_move\b", c, re.I))
        n_loc = len(re.findall(r"\b\w+\s*\.\s*factory\s*=\s*\(\s*SELECT\s+fac\s+FROM\s+f\s*\)", c, re.I))
        if n_loc < n_fact:
            loi.append("cau %d doc fact_stock_move %d lan, loc nha may %d lan" % (k, n_fact, n_loc))
        n_gi = len(re.findall(r"\.\s*kind\s*=\s*'GI'", cg, re.I))
        n_gi_sx = len(re.findall(r"\.\s*kind\s*=\s*'GI'\s+AND\s+\w+\s*\.\s*move_type\s*=\s*'production'", cg, re.I))
        if n_gi != n_gi_sx:
            loi.append("cau %d co GI khong loc production" % k)
    return loi


def main():
    with open(SQL_PATH, "rb") as fh:
        raw = fh.read()
    sql = raw.decode("utf-8")
    # ---- C. file that ----
    check("C file that dat: %s" % kiem_b(sql), kiem_b(sql) == [])
    check("C khong byte 0x08", raw.count(bytes([8])) == 0)
    check("C du Q0..Q5", all(("'Q%d' AS q" % k) in sql for k in range(0, SO_CAU)))
    check("C %d cau" % SO_CAU, len([c for c in tach(sql).split(";") if c.strip()]) == SO_CAU)
    check("C ca hai nha may", "'FAC01'" in sql and "'DJVN1'" in sql)
    check("C moc DJVN 2026-06 o Q2..Q4", sql.count("DATE '2026-06-01'") >= 3)
    check("C noi PO it nhat 4 lan (Q0..Q3)", len(PO_JOIN_RX.findall(tach(sql))) >= 4)
    check("C cam lay tu module", len(CAM) >= 20 and "i_email" in CAM)
    check("C Q1 xuat co bo GI result da xoa", "AND g.i_state IS DISTINCT FROM 'DELETED'" in sql)

    # ---- E/F/G/H. ca am / ca duong tren mau nho ----
    f = ("WITH f AS (SELECT CASE WHEN current_database() LIKE 'raw\\_tms\\_%' THEN 'FAC01' END AS fac)\n")
    po_ok = (f + "SELECT count(*) FROM public.t_production_scan s JOIN public.t_md_production_order o "
             "ON o.i_prod_order_id = s.i_prod_order_id AND o.i_factory_code = s.i_prod_order_factory_code "
             "WHERE s.i_factory_code = (SELECT fac FROM f)")
    fact_ok = (f + "SELECT count(*) FROM mes_core.fact_stock_move m WHERE m.factory = (SELECT fac FROM f) "
               "AND m.kind = 'GI' AND m.move_type = 'production'")
    sl_ok = (f + "SELECT count(*) FROM public.t_serial_label sl JOIN public.t_label l ON l.label_id = sl.label_id "
             "LEFT JOIN public.t_label_detail d ON d.label_detail_id = l.label_detail_id "
             "WHERE sl.i_factory_code = (SELECT fac FROM f) "
             "AND l.i_state IS DISTINCT FROM 'DELETED' AND d.i_state IS DISTINCT FROM 'DELETED'")
    gi_ok = (f + "SELECT count(*) FROM public.t_good_issue_result g "
             "WHERE g.i_factory_code = (SELECT fac FROM f) AND g.i_state IS DISTINCT FROM 'DELETED'")
    for ten, s in {"PO (id, nha may)": po_ok, "fact loc du": fact_ok, "nhan SP song": sl_ok,
                   "GI result song": gi_ok,
                   "PO noi o cuoi cau": po_ok.replace(" WHERE s.i_factory_code = (SELECT fac FROM f)", "")
                   .replace("SELECT count(*)", "SELECT (SELECT fac FROM f), count(*)")}.items():
        check("E/F/G/H ca am im: %s -> %s" % (ten, kiem_b(s + ";")), kiem_b(s + ";") == [])
    duong = {
        "PO chi theo id": po_ok.replace(" AND o.i_factory_code = s.i_prod_order_factory_code", ""),
        "PO chi theo nha may": po_ok.replace("o.i_prod_order_id = s.i_prod_order_id AND ", ""),
        "PO hoa thuong, thieu nha may": po_ok.replace(" AND o.i_factory_code = s.i_prod_order_factory_code", "")
        .replace("t_md_production_order", "T_MD_PRODUCTION_ORDER"),
        "nha may PO chi nam trong chu thich": po_ok.replace(" AND o.i_factory_code = s.i_prod_order_factory_code",
                                                            " /* AND o.i_factory_code = x */"),
        "fact thieu loc nha may": fact_ok.replace("m.factory = (SELECT fac FROM f) AND ", "")
        .replace("FROM mes_core", "FROM f, mes_core") + " AND m.label_no = (SELECT fac FROM f)",
        "hai fact, mot loc": fact_ok + " AND EXISTS (SELECT 1 FROM mes_core.fact_stock_move r WHERE r.kind = 'GR')",
        "GI khong loc production": fact_ok.replace(" AND m.move_type = 'production'", ""),
        "chuoi '--' giau GI khong production": fact_ok.replace(" AND m.kind = 'GI' AND m.move_type = 'production'",
                                                               " AND m.label_no <> '--' AND m.kind = 'GI'"),
        "chuoi $ khong ho tro": fact_ok + " AND m.label_no <> $q$x$q$",
        "nhan SP khong bo l DELETED": sl_ok.replace("l.i_state IS DISTINCT FROM 'DELETED' AND ", ""),
        "nhan SP khong bo d DELETED": sl_ok.replace(" AND d.i_state IS DISTINCT FROM 'DELETED'", ""),
        "DELETED chi trong chu thich": sl_ok.replace(" AND d.i_state IS DISTINCT FROM 'DELETED'",
                                                     "\n-- AND d.i_state IS DISTINCT FROM 'DELETED'\n"),
        "GI result khong bo DELETED": gi_ok.replace(" AND g.i_state IS DISTINCT FROM 'DELETED'", ""),
        "GI result DELETED chi trong chu thich": gi_ok.replace(" AND g.i_state IS DISTINCT FROM 'DELETED'",
                                                                "\n-- AND g.i_state IS DISTINCT FROM 'DELETED'\n"),
        "cot cam i_email": po_ok.replace("count(*)", "o.i_email"),
        "ghi": po_ok + "; DELETE FROM public.t_md_production_order",
    }
    for ten, s in duong.items():
        check("E/F/G/H ca duong bat: %s" % ten, kiem_b(s + ";") != [])

    # ---- D. dot bien file that (ban sao trong mkdtemp) ----
    def bo(s, cu, moi=""):
        assert cu in s, cu
        return s.replace(cu, moi, 1)

    dot_bien = {
        "Q1 noi PO bo nha may": lambda s: bo(s, " AND o.i_factory_code = h.po_fac"),
        "Q3 noi PO bo nha may": lambda s: bo(s, "\n                                     AND o.i_factory_code = "
                                                "sd.i_prod_order_factory_code"),
        "Q2 bo nhan dot in DELETED": lambda s: bo(s[:s.index("-- Q2")], "") + bo(
            s[s.index("-- Q2"):], " AND d.i_state IS DISTINCT FROM 'DELETED'"),
        "Q4 bo loc nha may fact": lambda s: s[:s.index("-- Q4")] + bo(
            s[s.index("-- Q4"):], "WHERE m.factory = (SELECT fac FROM f) AND m.kind", "WHERE m.kind"),
        "Q5 GI bo production": lambda s: s[:s.index("-- Q5")] + bo(
            s[s.index("-- Q5"):], " AND m.kind = 'GI' AND m.move_type = 'production'", " AND m.kind = 'GI'"),
        "Q0 them i_usr_log_i": lambda s: bo(s, "SELECT sl.label_id,", "SELECT sl.label_id, l.i_usr_log_i,"),
        "Q5 SELECT *": lambda s: bo(s, "SELECT 'Q5' AS q,", "SELECT *, 'Q5' AS q,"),
        "them DELETE cuoi": lambda s: s + "\n-- x\nDELETE FROM public.t_label;\n",
        "them \\o": lambda s: "\\o /tmp/x\n" + s,
        # H (them 08/10): bo dong GI result DELETED cua Q1 (truoc khi them rule H, cau nay lot qua kiem_b tra [])
        "Q1 xuat bo GI result DELETED": lambda s: bo(s, " AND g.i_state IS DISTINCT FROM 'DELETED'"),
    }
    t = tempfile.mkdtemp(prefix="b10b0b_test_")
    try:
        for ten, fn in dot_bien.items():
            p = os.path.join(t, "dot_bien.sql")
            moi = fn(sql)
            check("D dot bien thuc su doi file: %s" % ten, moi != sql)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(moi)
            with open(p, encoding="utf-8") as fh:
                check("D dot bien bi bat: %s" % ten, kiem_b(fh.read()) != [])
    finally:
        shutil.rmtree(t)

    print("%d kiem tra" % total)
    print("DAT — 0 loi" if fails == 0 else "HONG — %d loi" % fails)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
