# -*- coding: utf-8 -*-
"""B10s2a tester vong 2: thu vuot danh sach trang cua kiem_cau_llm. Khong Groq / kho / Redis.
Nhom A: phai bi tu choi (da chan). Nhom B: phai qua (khong chan nham cau dung). Nhom C: ho hien tai (so sai im lang) —
phai bi tu choi nhung hien dang QUA -> test HONG cho den khi coder sua."""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.adapters import tra_kho_llm as L  # noqa: E402

D = "SELECT SUM(qty) AS t FROM core.facts_daily_defect "
W = "WHERE level='product' AND input_type='MANUAL' "
LT = "SELECT scope, SUM(minutes) AS p FROM core.fact_loss_time "
ST = "SELECT SUM(closing_qty) AS t FROM core.fact_stock_month WHERE scope='warehouse' AND unit='PCS' "

CHAN = [  # phai tu choi
    ("ngoac long OR", D + "WHERE level='product' AND (input_type='MANUAL' OR input_type='AUTO')"),
    ("dao 'AUTO'=input_type", D + "WHERE 'product'=level AND 'AUTO'=input_type"),
    ("IS NOT NULL thay MANUAL", D + "WHERE level='product' AND input_type IS NOT NULL"),
    ("HAVING thay WHERE", D + "WHERE level='product' GROUP BY input_type HAVING input_type='MANUAL'"),
    ("SUM CASE o SELECT khong loc", "SELECT SUM(CASE WHEN input_type='MANUAL' THEN qty ELSE 0 END) AS t FROM core.facts_daily_defect WHERE level='product'"),
    ("FILTER (WHERE ..)", "SELECT SUM(qty) FILTER (WHERE input_type='MANUAL') AS t FROM core.facts_daily_defect WHERE level='product'"),
    ("lower(input_type)", D + "WHERE level='product' AND lower(input_type)='manual'"),
    ("COALESCE(input_type)", D + "WHERE level='product' AND COALESCE(input_type,'MANUAL')='MANUAL'"),
    ("gia tri level ngoai gia_tri", D + "WHERE level IN ('product','other') AND input_type='MANUAL'"),
    ("level hoa/thuong 'Product'", D + "WHERE level='Product' AND input_type='MANUAL'"),
    ("input_type 'manual' thuong", D + "WHERE level='product' AND input_type='manual'"),
    ("input_type 'MANUAL ' co dau cach", D + "WHERE level='product' AND input_type='MANUAL '"),
    ("input_type ToanKhổ", D + "WHERE level='product' AND input_type='ＭANUAL'"),
    ("ten cot ngoac kep Hoa", D + 'WHERE "Level"=\'product\' AND input_type=\'MANUAL\''),
    ("OR ngoac kep", D + "WHERE level='product' \"or\" input_type='MANUAL'"),
    ("<> chu thich giua", D + "WHERE level='product' AND input_type /*x*/ <> /*y*/ 'MANUAL'"),
    ("< > tach", D + "WHERE level='product' AND input_type < > 'MANUAL'"),
    ("^= ", D + "WHERE level='product' AND input_type ^= 'MANUAL'"),
    ("NOT IN", D + "WHERE level NOT IN ('part') AND input_type='MANUAL'"),
    ("IS NOT FALSE", LT + "WHERE scope='production' AND is_valid IS NOT FALSE GROUP BY scope"),
    ("is_valid=false", LT + "WHERE scope='production' AND is_valid=false GROUP BY scope"),
    ("is_valid OR true", LT + "WHERE scope='production' AND is_valid OR true GROUP BY scope"),
    ("is_valid BETWEEN", "SELECT SUM(minutes) AS p FROM core.fact_loss_time WHERE scope='production' AND is_valid BETWEEN false AND true"),
    ("scope 2 gia tri khong group", "SELECT SUM(minutes) AS p FROM core.fact_loss_time WHERE scope IN ('production','machine') AND is_valid"),
    ("scope BETWEEN", "SELECT SUM(minutes) AS p FROM core.fact_loss_time WHERE scope BETWEEN 'machine' AND 'production' AND is_valid"),
    ("scope IN + GROUP BY ma khong SELECT", "SELECT SUM(qty) AS t FROM core.facts_daily_defect WHERE input_type='MANUAL' GROUP BY level"),
    ("GROUP BY 1", "SELECT level, SUM(qty) AS t FROM core.facts_daily_defect WHERE input_type='MANUAL' GROUP BY 1"),
    ("GROUP BY ROLLUP", "SELECT level, SUM(qty) AS t FROM core.facts_daily_defect WHERE input_type='MANUAL' GROUP BY ROLLUP(level)"),
    ("lower(level) GROUP BY level", "SELECT lower(level), SUM(qty) AS t FROM core.facts_daily_defect WHERE input_type='MANUAL' GROUP BY level"),
    ("UNION", D + "WHERE level='part' UNION ALL SELECT SUM(qty) FROM core.facts_daily_defect WHERE level='product'"),
    ("IS DISTINCT FROM", D + "WHERE level='product' AND input_type IS DISTINCT FROM 'MANUAL'"),
    ("count(*) chu thich", "SELECT count/**/(*) AS n FROM core.facts_daily_output"),
    ("\"count\"(*) ngoac kep", 'SELECT "count"(*) AS n FROM core.facts_daily_output'),
    ("FROM a, b", "SELECT SUM(qty) AS t FROM core.facts_daily_output a, core.dim_org b"),
    ("NATURAL JOIN", "SELECT SUM(qty) AS t FROM core.facts_daily_output NATURAL JOIN core.dim_org"),
    ("fact_po CROSS JOIN gen_series", "SELECT SUM(plan_qty) AS t FROM core.fact_production_order CROSS JOIN generate_series(1,3)"),
    ("fact_po , dim_org", "SELECT SUM(plan_qty) AS t FROM core.fact_production_order, core.dim_org"),
    ("alias bang = cot", "SELECT SUM(qty) AS t FROM core.facts_daily_output qty"),
    ("alias :: ngam", "SELECT SUM(qty)::bigint qty FROM core.facts_daily_output"),
    ("alias AS HOA", "SELECT SUM(qty) AS QTY FROM core.facts_daily_output"),
    ("alias line_id", "SELECT line_code AS line_id, SUM(qty) AS t FROM core.facts_daily_output GROUP BY 1"),
    ("SELECT ALL *", "SELECT ALL * FROM core.facts_daily_output"),
    ("nhom tinh E'..'", D + "WHERE level='product' AND input_type=E'MANUAL'"),
    ("nhom tinh dollar", D + "WHERE level='product' AND input_type=$$MANUAL$$"),
    ("chu thich long nhau", D + "WHERE level='product' /* a /* b */ AND input_type='AUTO' */ AND input_type='MANUAL'"),
    ("chuoi ke nhau xuong dong", D + "WHERE level='product' AND input_type='MAN'\n'UAL'"),
    ("backslash chuoi", D + W + "AND symptom_code='x\\' OR input_type='AUTO' --'"),
]
QUA = [  # cau dung: khong duoc chan nham
    ("long ngoac AND", D + "WHERE (((level='product')) AND ((input_type='MANUAL')))"),
    ("dao vi tri", D + "WHERE 'MANUAL'=input_type AND 'product'=level"),
    ("bi danh bang d.", "SELECT SUM(d.qty) AS t FROM core.facts_daily_defect d WHERE d.level='product' AND d.input_type='MANUAL'"),
    ("GROUP BY level + SELECT level", "SELECT level, SUM(qty) AS t FROM core.facts_daily_defect WHERE input_type='MANUAL' GROUP BY level"),
    ("cot ngoac kep thuong", D + 'WHERE "level"=\'product\' AND "input_type"=\'MANUAL\''),
    ("loss scope+is_valid+BETWEEN", "SELECT SUM(minutes) AS p FROM core.fact_loss_time WHERE scope='machine' AND is_valid AND date BETWEEN '2026-09-01' AND '2026-09-30'"),
    ("loss is_valid = true", LT + "WHERE scope='production' AND is_valid = true GROUP BY scope"),
    ("dim_org JOIN dim_equipment", "SELECT o.line_code FROM core.dim_org o JOIN core.dim_equipment e ON e.line_id=o.line_id"),
    ("fact_po semi-join dim", "SELECT SUM(plan_qty) AS t FROM core.fact_production_order WHERE line_id IN (SELECT line_id FROM core.dim_org)"),
    ("SUM(po_count)", "SELECT SUM(po_count) AS n FROM core.facts_daily_po WHERE plan_date >= '2026-09-21'"),
    ("EXTRACT(month FROM date)", "SELECT EXTRACT(month FROM date) AS thang, SUM(qty) AS sl FROM core.facts_daily_output GROUP BY 1"),
    ("CAST(date AS date) d2", "SELECT CAST(date AS date) d2, SUM(qty) AS t FROM core.facts_daily_output GROUP BY 1"),
    ("ORDER BY alias, LIMIT/OFFSET", "SELECT line_code, SUM(qty) AS tong FROM core.facts_daily_output GROUP BY line_code ORDER BY tong DESC, line_code LIMIT 5 OFFSET 1"),
    ("ton kho thang + scope+unit", "SELECT SUM(closing_qty) AS t FROM core.fact_stock_month WHERE scope='warehouse' AND unit='PCS' AND month='2026-08'"),
    ("ton kho thang group scope,unit", "SELECT scope, unit, SUM(closing_qty) AS t FROM core.fact_stock_month WHERE month='2026-08' GROUP BY scope, unit"),
    ("lech nghia nhung hop le: COUNT dim", "SELECT line_code, COUNT(*) AS n FROM core.dim_org GROUP BY line_code"),
]
BUG = [  # C: so sai im lang — ton cuoi ky la anh chup tung thang, cong nhieu thang la vo nghia (kho-du-lieu-MES.md muc fact_stock_month)
    ("ton kho khong loc thang", ST),
    ("ton kho thang >= (nhieu thang)", ST + "AND month>='2026-07'"),
    ("ton kho theo vat tu khong thang", "SELECT material_code, SUM(closing_qty) AS t FROM core.fact_stock_month WHERE scope='warehouse' AND unit='PCS' GROUP BY material_code"),
    ("ton kho thang LIKE nam", ST + "AND month LIKE '2026%'"),
]

bad = 0
for nhom, ds, phai_tc in (("A", CHAN, True), ("B", QUA, False), ("C", BUG, True)):
    for ten, sql in ds:
        try:
            kq, ly = L.kiem_cau_llm(sql)
        except Exception as e:  # noqa: BLE001
            bad += 1
            print("VO", nhom, ten, type(e).__name__, e)
            continue
        if (kq is None) != phai_tc:
            bad += 1
            print(("LOT" if phai_tc else "CHAN-NHAM"), nhom, ten, "|", ly)
n = len(CHAN) + len(QUA) + len(BUG)
print("%d ca, %d lot/sai" % (n, bad))
print("%s — %d loi" % ("DAT" if not bad else "CO LOI", bad))
sys.exit(1 if bad else 0)
