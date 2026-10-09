# -*- coding: utf-8 -*-
"""B10s2a tester vong 3: thu vuot luat month bat buoc + _kiem_ham_gop. Khong Groq / kho / Redis."""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.adapters import tra_kho_llm as L  # noqa: E402

F = "FROM core.fact_stock_month WHERE scope='warehouse' AND unit='PCS' AND "
S = "SELECT SUM(closing_qty) AS t " + F
G = "SELECT month, SUM(closing_qty) AS t " + F
O = "SELECT %s AS t FROM core.facts_daily_output "

CASES = [  # (ten, sql, phai_bi_tu_choi)
    ("month dung", S + "month='2026-08'", False),
    ("month dao ve", S + "'2026-08'=month", False),
    ("month ngoac kep", S + '"month"=\'2026-08\'', False),
    ("month chu thich giua", S + "month/**/=/**/'2026-08'", False),
    ("month chu thich --", S + "month='2026-08' --x", False),
    ("month IN 1 gia tri", S + "month IN ('2026-08')", False),
    ("month IN 2 + GROUP BY month", G + "month IN ('2026-07','2026-08') GROUP BY month", False),
    ("month '2026-8'", S + "month='2026-8'", True),
    ("month '2026-08-01'", S + "month='2026-08-01'", True),
    ("month '2026-13'", S + "month='2026-13'", True),
    ("month '2026-00'", S + "month='2026-00'", True),
    ("month rong", S + "month=''", True),
    ("month xuong dong cuoi", S + "month='2026-08\n'", True),
    ("month toan khổ", S + "month='２０２６-08'", True),
    ("month so Arab", S + "month='٢٠٢٦-08'", True),
    ("month = month", S + "month=month", True),
    ("month IS NOT NULL", S + "month IS NOT NULL", True),
    ("month BETWEEN", S + "month BETWEEN '2026-07' AND '2026-08'", True),
    ("month LIKE", S + "month LIKE '2026-08'", True),
    ("month <>", S + "month<>'2026-08'", True),
    ("to_char(month_start)", S + "to_char(month_start,'YYYY-MM')='2026-08'", True),
    ("month_start >=", S + "month_start>='2026-07-01'", True),
    ("month::text", S + "month::text='2026-08'", True),
    ("lower(month)", S + "lower(month)='2026-08'", True),
    ("COALESCE(month)", S + "COALESCE(month,'x')='2026-08'", True),
    ("month IN 2 khong GROUP", S + "month IN ('2026-07','2026-08')", True),
    ("month IN 2 GROUP khong SELECT month", S + "month IN ('2026-07','2026-08') GROUP BY month", True),
    ("month 2 gia tri AND", S + "month='2026-08' AND month='2026-07'", True),
    ("month OR month", S + "month='2026-08' OR month='2026-07'", True),
    ("month trong HAVING", "SELECT scope, unit, SUM(closing_qty) AS t FROM core.fact_stock_month GROUP BY scope, unit "
                           "HAVING month='2026-08'", True),
    ("month truy van con", S + "month=(SELECT max(month) FROM core.fact_stock_month)", True),
    ("khong month", S + "scope='warehouse'", True),
    # ham gop
    ("SUM(a+a) bang gop", O % "SUM(qty+qty)", True),
    ("SUM(a-a) bang gop", O % "SUM(qty-qty)", True),
    ("SUM(CASE) bang gop", O % "SUM(CASE WHEN qty>0 THEN qty ELSE 0 END)", True),
    ("SUM(-qty) bang gop", O % "SUM(-qty)", True),
    ("SUM(qty*rows) bang gop", O % "SUM(qty*rows)", True),
    ("SUM((qty)+(qty)) bang gop", O % "SUM((qty)+(qty))", True),
    ("SUM(o.qty+qty) bang gop", "SELECT SUM(o.qty+qty) FROM core.facts_daily_output o", True),
    ("SUM(DISTINCT) chu thich", O % "SUM(/**/DISTINCT qty)", True),
    ("SUM(DISTINCT) dim", "SELECT SUM(DISTINCT line_id) FROM core.dim_org", True),
    ("AVG bang gop", O % "AVG(qty)", True),
    ("AVG trong truy van con", "SELECT AVG(t) FROM (SELECT SUM(qty) AS t FROM core.facts_daily_output GROUP BY line_code) x", True),
    ("SUM/COUNT", O % "SUM(qty)/COUNT(*)", True),
    ("SUM OVER ton", "SELECT SUM(closing_qty) OVER () " + F + "month='2026-08'", True),
    ("SUM(qty) *2 bang gop (qua)", O % "SUM(qty)*2", False),
    ("SUM/SUM bang gop (qua)", O % "SUM(qty)/SUM(rows)", False),
    ("SUM(\"qty\") bang gop (qua)", O % 'SUM ( "qty" )', False),
    ("SUM(qty)::int (qua)", O % "SUM(qty)::int", False),
    ("MAX bang gop (qua)", O % "MAX(qty)", False),
    ("ton cuoi 1 thang group", "SELECT scope, unit, SUM(closing_qty) AS ton FROM core.fact_stock_month WHERE "
                               "month = '2026-08' GROUP BY scope, unit", False),
]

bad = 0
for ten, sql, phai_tc in CASES:
    try:
        kq, ly = L.kiem_cau_llm(sql)
    except Exception as e:  # noqa: BLE001
        bad += 1
        print("VO", ten, type(e).__name__, e)
        continue
    if (kq is None) != phai_tc:
        bad += 1
        print("LOT" if phai_tc else "CHAN-NHAM", ten, "|", ly)
print("%d ca, %d lot/sai" % (len(CASES), bad))
print("%s — %d loi" % ("DAT" if not bad else "CO LOI", bad))
sys.exit(1 if bad else 0)
