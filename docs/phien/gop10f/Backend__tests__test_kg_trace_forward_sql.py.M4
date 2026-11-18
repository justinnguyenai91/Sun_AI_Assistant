# -*- coding: utf-8 -*-
"""KHOAN-KG-TRUYVET-XUOI-V1 — sql_nhan_sp_cua_po / sql_nhan_vt_cua_po dung som theo PO.

(a) Ket qua cau moi == cau cu tren fixture dict (khong DB, khong postgres): nhieu PO,
1 cap nhieu canh, PO khong co nhan, LIMIT cat giua PO, ma code trung, 2 nha may trung id.
Ky vong viet tay tu de bai. Kho gia doc chuoi SQL (khong nhan dien theo ten ham): no chi lay
3 thu tu chuoi SQL — loc factory, min(first_date) / sum-min-max, thu tu ORDER BY cuoi — nen
dot bien bo min / doi thu tu / bo loc factory deu lam (a) do.
(b) Ghim hinh dang SQL moi: gom theo tung PO qua LATERAL (dst_id/src_id = p.po), khong con
GROUP BY tren toan ANY($2) truoc LIMIT; ORDER BY dung p.po (cot danh sach PO da sap xep).

Chay: python tests/test_kg_trace_forward_sql.py (tu thu muc Backend). Khong DB / Groq / MES.
"""
import datetime as dt
import io
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import truy_vet as tv  # noqa: E402

fails = 0
n_checks = 0
D = dt.date
F = "FAC01"


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def _nut(nodes, f, t, i):
    r = sorted((c, s, l or "") for (ff, tt, ii, c, s, l) in nodes if ff == f and tt == t and ii == i)
    return (r[0][0], r[0][1], r[0][2] or None) if r else (None, None, None)


def _order_key(sql):
    ms = re.findall(r"ORDER BY ([0-9, ]+) LIMIT", sql)
    idx = [int(x) for x in ms[-1].split(",")]

    def key(row):
        return tuple((1, "") if row[j - 1] is None else (0, row[j - 1]) for j in idx)

    return key


class Kho:
    """Gia lap run() tren dict: gom canh theo cap, tra nut kem (code, ...) nho nhat."""

    def __init__(self):
        self.sp_n, self.sp_e, self.vt_n, self.vt_e = [], [], [], []

    def run_sp(self, sql, f, pos, lim):
        fac = "e.factory = $1::text" in sql
        use_min = "min(e.first_date)" in sql
        g = {}
        for (ff, src, dst, d0) in self.sp_e:
            if dst not in pos or (fac and ff != f):
                continue
            k = (dst, src)
            if k not in g:
                g[k] = d0
            elif use_min:
                g[k] = min(g[k], d0)
        rows = []
        for (po, sp), d0 in g.items():
            code, state, _lot = _nut(self.sp_n, f, "nhan_sp", sp)
            rows.append((po, sp, code, state, d0))
        rows.sort(key=_order_key(sql))
        return rows[:lim]

    def run_vt(self, sql, f, pos, lim):
        fac = "e.factory = $1::text" in sql
        use_min = "min(e.first_date)" in sql
        use_max = "max(e.last_date)" in sql
        g = {}
        for (ff, po, vt, n, d0, d1) in self.vt_e:
            if po not in pos or (fac and ff != f):
                continue
            a = g.setdefault((po, vt), [0, d0, d1])
            a[0] += n
            if use_min:
                a[1] = min(a[1], d0)
            if use_max:
                a[2] = max(a[2], d1)
        rows = []
        for (po, vt), a in g.items():
            code, state, lot = _nut(self.vt_n, f, "nhan_vt", vt)
            rows.append((po, vt, code, lot, state, a[0], a[1], a[2]))
        rows.sort(key=_order_key(sql))
        return rows[:lim]


# ----------------------------------------------------------------------------- fixture viet tay
def kho_mau():
    k = Kho()
    for (i, code) in ((41, "A-41"), (11, "A-11"), (12, "A-12"), (13, "B-13"), (21, "TRUNG"), (22, "TRUNG"), (31, "A-31"), (32, "C-32")):
        k.sp_n.append((F, "nhan_sp", i, code, "RUNNING", None))
    k.sp_n.append(("DJVN1", "nhan_sp", 11, "DJ-11", "RUNNING", None))
    k.sp_n.append(("DJVN1", "nhan_sp", 9001, "DJ-9001", "RUNNING", None))
    for (src, dst, d0) in ((41, 499, D(2026, 9, 1)), (11, 500, D(2026, 9, 12)), (11, 500, D(2026, 9, 10)), (11, 500, D(2026, 9, 11)), (12, 500, D(2026, 9, 5)), (21, 500, D(2026, 9, 3)), (22, 500, D(2026, 9, 4)), (13, 500, D(2026, 9, 6)), (31, 501, D(2026, 9, 2)), (32, 501, D(2026, 9, 7))):
        k.sp_e.append((F, src, dst, d0))
    k.sp_e.append(("DJVN1", 11, 500, D(2025, 1, 1)))
    k.sp_e.append(("DJVN1", 9001, 500, D(2025, 1, 2)))
    for (i, code, lot) in ((71, "VT-A", "L1"), (72, "VT-B", "L2"), (73, "VT-A", "L0")):
        k.vt_n.append((F, "nhan_vt", i, code, "RUNNING", lot))
    for (po, vt, n, d0, d1) in ((500, 71, 2, D(2026, 9, 5), D(2026, 9, 3)), (500, 71, 3, D(2026, 9, 1), D(2026, 9, 4)), (500, 72, 1, D(2026, 9, 6), D(2026, 9, 6)), (500, 73, 4, D(2026, 9, 7), D(2026, 9, 8)), (501, 71, 1, D(2026, 9, 9), D(2026, 9, 9)), (499, 72, 2, D(2026, 9, 10), D(2026, 9, 11))):
        k.vt_e.append((F, po, vt, n, d0, d1))
    k.vt_e.append(("DJVN1", 500, 71, 99, D(2025, 1, 1), D(2025, 1, 1)))
    return k


# Cau cu (neo so sanh, viet lai tu ban goc ae8b3800) — chi dung lam moc, khong chay san xuat.
OLD_SP = ("SELECT e.po, e.sp, n.code, n.state, e.d0 FROM (SELECT e.dst_id AS po, e.src_id AS sp, "
          "min(e.first_date) AS d0 FROM {v}.kg_tt_edge e WHERE e.factory = $1::text AND e.src_type = 'nhan_sp' "
          "AND e.rel = '{r}' AND e.dst_type = 'po' AND e.dst_id = ANY($2::bigint[]) GROUP BY 1, 2) e "
          + tv._nut_tt(tv.V, "nhan_sp", "e.sp") + " ORDER BY 1, 3, 2 LIMIT $3::int").format(v=tv.V, r=tv.REL_SP_PO)
OLD_VT = ("SELECT e.po, e.vt, n.code, n.lot_no, n.state, e.luot, e.d0, e.d1 FROM (SELECT e.src_id AS po, "
          "e.dst_id AS vt, sum(e.n_rows) AS luot, min(e.first_date) AS d0, max(e.last_date) AS d1 "
          "FROM {v}.kg_tt_edge e WHERE e.factory = $1::text AND e.src_type = 'po' AND e.rel = '{r}' "
          "AND e.dst_type = 'nhan_vt' AND e.src_id = ANY($2::bigint[]) GROUP BY 1, 2) e "
          + tv._nut_tt(tv.V, "nhan_vt", "e.vt") + " ORDER BY 1, 3, 2 LIMIT $3::int").format(v=tv.V, r=tv.REL_PO_VT)

# Ky vong viet tay, sap theo (po, code, sp/vt)
EXP_SP = [(499, 41, "A-41", "RUNNING", D(2026, 9, 1)),
          (500, 11, "A-11", "RUNNING", D(2026, 9, 10)),
          (500, 12, "A-12", "RUNNING", D(2026, 9, 5)),
          (500, 13, "B-13", "RUNNING", D(2026, 9, 6)),
          (500, 21, "TRUNG", "RUNNING", D(2026, 9, 3)),
          (500, 22, "TRUNG", "RUNNING", D(2026, 9, 4)),
          (501, 31, "A-31", "RUNNING", D(2026, 9, 2)),
          (501, 32, "C-32", "RUNNING", D(2026, 9, 7))]
EXP_VT = [(499, 72, "VT-B", "L2", "RUNNING", 2, D(2026, 9, 10), D(2026, 9, 11)),
          (500, 71, "VT-A", "L1", "RUNNING", 5, D(2026, 9, 1), D(2026, 9, 4)),
          (500, 73, "VT-A", "L0", "RUNNING", 4, D(2026, 9, 7), D(2026, 9, 8)),
          (500, 72, "VT-B", "L2", "RUNNING", 1, D(2026, 9, 6), D(2026, 9, 6)),
          (501, 71, "VT-A", "L1", "RUNNING", 1, D(2026, 9, 9), D(2026, 9, 9))]
POS = [502, 500, 501, 499, 500]


def ca_a():
    k = kho_mau()
    new_sp, new_vt = tv.sql_nhan_sp_cua_po(), tv.sql_nhan_vt_cua_po()
    for lim in (1, 3, 6, 100):
        check("a/sp cu==moi lim=%d" % lim, k.run_sp(OLD_SP, F, POS, lim) == k.run_sp(new_sp, F, POS, lim))
        check("a/sp moi==ky vong lim=%d" % lim, k.run_sp(new_sp, F, POS, lim) == EXP_SP[:lim])
        check("a/sp cu==ky vong lim=%d" % lim, k.run_sp(OLD_SP, F, POS, lim) == EXP_SP[:lim])
        check("a/vt cu==moi lim=%d" % lim, k.run_vt(OLD_VT, F, POS, lim) == k.run_vt(new_vt, F, POS, lim))
        check("a/vt moi==ky vong lim=%d" % lim, k.run_vt(new_vt, F, POS, lim) == EXP_VT[:lim])
        check("a/vt cu==ky vong lim=%d" % lim, k.run_vt(OLD_VT, F, POS, lim) == EXP_VT[:lim])
    check("a/sp PO 502 khong nhan", k.run_sp(new_sp, F, [502], 10) == [])
    check("a/vt PO 502 khong nhan", k.run_vt(new_vt, F, [502], 10) == [])
    check("a/sp cap nhieu canh lay min 09-10", k.run_sp(new_sp, F, [500], 10)[0][4] == D(2026, 9, 10))


def _hinh_dang_moi(sql, cot_po):
    return ("JOIN LATERAL (SELECT e." in sql and "unnest($2::bigint[])" in sql
            and "SELECT DISTINCT p.id AS po" in sql and cot_po in sql
            and "GROUP BY 1, 2) g" in sql and "= ANY($2::bigint[])" not in sql
            and "GROUP BY 1, 2) e" not in sql)


def ca_b():
    new_sp, new_vt = tv.sql_nhan_sp_cua_po(), tv.sql_nhan_vt_cua_po()
    check("b/sp moi dung som theo PO", _hinh_dang_moi(new_sp, "e.dst_id = p.po"))
    check("b/vt moi dung som theo PO", _hinh_dang_moi(new_vt, "e.src_id = p.po"))
    check("b/sp moi khac cu", new_sp != OLD_SP)
    check("b/vt moi khac cu", new_vt != OLD_VT)
    check("b/sp cu khong dung som", not _hinh_dang_moi(OLD_SP, "e.dst_id = p.po"))
    check("b/vt cu khong dung som", not _hinh_dang_moi(OLD_VT, "e.src_id = p.po"))


def ca_dot_bien():
    k = kho_mau()
    new_sp, new_vt = tv.sql_nhan_sp_cua_po(), tv.sql_nhan_vt_cua_po()
    mut = new_sp.replace("min(e.first_date) AS d0", "e.first_date AS d0")
    check("dot bien b1/sp: da bo duoc min", mut != new_sp)
    check("dot bien b1/sp: bo min thi (a) do", k.run_sp(mut, F, POS, 100) != EXP_SP)
    mut = new_vt.replace("min(e.first_date) AS d0", "e.first_date AS d0")
    check("dot bien b1/vt: da bo duoc min", mut != new_vt)
    check("dot bien b1/vt: bo min thi (a) do", k.run_vt(mut, F, POS, 100) != EXP_VT)
    mut = new_sp.replace("ORDER BY 1, 3, 2 LIMIT", "ORDER BY 2 LIMIT")
    check("dot bien b2/sp: da doi duoc thu tu", mut != new_sp)
    check("dot bien b2/sp: doi thu tu thi (a) do", k.run_sp(mut, F, POS, 100) != EXP_SP)
    mut = new_vt.replace("ORDER BY 1, 3, 2 LIMIT", "ORDER BY 2 LIMIT")
    check("dot bien b2/vt: da doi duoc thu tu", mut != new_vt)
    check("dot bien b2/vt: doi thu tu thi (a) do", k.run_vt(mut, F, POS, 100) != EXP_VT)
    mut = new_sp.replace("e.factory = $1::text AND ", "")
    check("dot bien c/sp: da bo duoc loc factory", mut != new_sp)
    check("dot bien c/sp: bo loc factory thi (a) do", k.run_sp(mut, F, POS, 100) != EXP_SP)
    mut = new_vt.replace("e.factory = $1::text AND ", "")
    check("dot bien c/vt: da bo duoc loc factory", mut != new_vt)
    check("dot bien c/vt: bo loc factory thi (a) do", k.run_vt(mut, F, POS, 100) != EXP_VT)


def main():
    ca_a()
    ca_b()
    ca_dot_bien()
    print("DAT — 0 loi / %d ca" % n_checks if fails == 0 else "HONG — %d loi / %d ca" % (fails, n_checks))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
