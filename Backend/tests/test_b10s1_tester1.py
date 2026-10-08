# -*- coding: utf-8 -*-
"""B10s1 — sun-tester: them ca tan cong CHUA co trong tests/test_tra_kho_guard.py (doc static qua tra_kho_guard.kiem_sql,
khong can sun_dw). Tat ca ca trong file nay PHAI bi tu choi (TU_CHOI) hoac — khi hop le — PHAI duoc viet lai dung
khuon (QUA), khong co ca nao duoc ky vong "lot qua ma khong loc nha may / khong boc LIMIT".

Nguon y tuong: (1) OPERATOR(schema.op) de goi toan tu qua ten day du; (2) dinh danh/bi danh dat trung ten SCHEMA
("core") — kiem khong bi loi dung thanh lo ho loc nha may; (3) CTE thu HAI (khong phai dau) la lenh ghi — d04 cua
coder chi thu 1 CTE; (4) FOR UPDATE/SHARE nam SAU, trong truy van con long (khong o cau chinh); (5) dong dang
Cyrillic cua "core" (homoglyph tan cong schema); (6) ep kieu "money" (ngoai _KIEU, kiem khong crash); (7) WITH
RECURSIVE ma CTE thu hai la INSERT.

Chay: python tests/test_b10s1_tester1.py (tu Backend/, khong MES/Groq/sun_dw). Dang ky run_all qua them dong
("tests/test_b10s1_tester1.py", "").
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.adapters import tra_kho_guard as G  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# Moi ca TU CHOI: (ten, sql, doan phai co trong ly_do). Khong ca nao duoc ok=True.
TU_CHOI = [
    ("OPERATOR(pg_catalog.=) thay toan tu =",
     "SELECT * FROM core.dim_org WHERE line_id OPERATOR(pg_catalog.=) 1", "operator("),
    ("alias dat ten = SCHEMA ('core') roi dung lai alias.cot",
     "SELECT * FROM core.dim_org core WHERE core.line_id = 1", "FROM/JOIN"),
    ("CTE thu HAI (khong phai dau) la UPDATE",
     "WITH x AS (SELECT 1 AS a FROM core.dim_org), "
     "y AS (UPDATE core.dim_org SET state = 'x' RETURNING *) SELECT * FROM x, y", "SELECT"),
    ("CTE thu HAI la INSERT, CTE dau la RECURSIVE hop le",
     "WITH RECURSIVE x AS (SELECT 1 AS a FROM core.dim_org), "
     "y AS (INSERT INTO core.dim_org VALUES (1) RETURNING *) SELECT * FROM x, y", "SELECT"),
    ("CTE thu HAI la DELETE, dat sau mot CTE doc hop le",
     "WITH x AS (SELECT line_id FROM core.dim_org), "
     "y AS (DELETE FROM core.dim_org WHERE line_id IN (SELECT line_id FROM x) RETURNING *) "
     "SELECT * FROM y", "SELECT"),
    ("FOR UPDATE trong truy van con WHERE IN (khong o cau chinh)",
     "SELECT * FROM core.dim_org WHERE line_id IN (SELECT line_id FROM core.dim_org FOR UPDATE)", "FOR"),
    ("FOR SHARE trong EXISTS long nhau",
     "SELECT * FROM core.dim_org a WHERE EXISTS "
     "(SELECT 1 FROM core.dim_material m WHERE m.material_code = a.line_code FOR SHARE)", "FOR"),
    ("dong dang Cyrillic cua 'core' (homoglyph U+0441 thay 'c')",
     "SELECT * FROM сore.dim_org", "U+0441"),
    ("dong dang Cyrillic o giua ten (U+0435 thay 'e' trong core)",
     "SELECT * FROM corе.dim_org", "U+0435"),
    ("ep kieu ::money (ngoai danh sach kieu cho phep)",
     "SELECT 100::money FROM core.dim_org", "money"),
    ("CAST(... AS money)",
     "SELECT CAST(100 AS money) FROM core.dim_org", "money"),
    ("alias = SCHEMA roi JOIN bang khac dung lai alias.cot o dieu kien JOIN",
     "SELECT * FROM core.dim_org core JOIN core.dim_material m ON core.line_code = m.material_code", "FROM/JOIN"),
]

# Ca hop le (phai qua, khong bi tu choi nham): dam bao cac mau tren khong lam rong nham cau binh thuong tuong tu.
QUA = [
    ("so am trong WHERE (khong phai dot bien, chi la toan tu -)",
     "SELECT * FROM core.facts_daily_output WHERE qty < -100"),
    ("CTE ten 'core' nhung CA HAI deu la SELECT tu core thuc — khong phai lo ho loc nha may",
     "WITH core AS (SELECT line_id, state FROM core.dim_org) SELECT * FROM core WHERE state <> 'DELETED'"),
]


def main():
    for name, sql, why in TU_CHOI:
        r = G.kiem_sql(sql)
        check("tu choi: %s — can '%s', co '%s'" % (name, why, r.ly_do),
              (not r.ok) and why.lower() in r.ly_do.lower() and r.sql == "")
    for name, sql in QUA:
        r = G.kiem_sql(sql)
        check("qua: %s — ly do: %s" % (name, r.ly_do), r.ok and r.sql.endswith(") AS tra_kho_kq LIMIT 200")
              and "WHERE factory = $1" in r.sql)
    # CTE ten 'core': xac nhan ca viec doc core.dim_org THUC van bi boc factory=$1 (khong bi "nuot" boi ten CTE)
    r = G.kiem_sql(QUA[1][1])
    check("CTE ten 'core': core.dim_org THUC van duoc boc WHERE factory = $1 dung 1 lan",
          r.ok and r.sql.count("WHERE factory = $1") == 1 and r.bang == ("dim_org",))

    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
    return fails


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(1 if main() else 0)
