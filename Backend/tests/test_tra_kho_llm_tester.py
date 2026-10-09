# -*- coding: utf-8 -*-
"""B10s2a tester: cau SQL qua kiem_cau_llm nhung cong sai so. Khong Groq / kho / Redis."""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.adapters import tra_kho_llm as L  # noqa: E402

D = "SELECT SUM(qty) FROM core.facts_daily_defect WHERE "
# (ten, sql, phai_bi_tu_choi)
CASES = [
    ("ok: product MANUAL", D + "level='product' AND input_type='MANUAL'", False),
    ("ok: part", D + "level='part'", False),
    ("ok: loss co scope+is_valid", "SELECT scope, SUM(minutes) FROM core.fact_loss_time WHERE is_valid GROUP BY scope", False),
    ("level <> 'part' (gom product AUTO)", D + "level <> 'part'", True),
    ("level='part' OR AUTO (tron level)", D + "level='part' OR input_type='AUTO'", True),
    ("input_type <> MANUAL", D + "level='product' AND input_type <> 'MANUAL'", True),
    ("input_type='AUTO' + chuoi MANUAL noi khac", D + "level='product' AND input_type='AUTO' AND symptom_code<>'MANUAL'", True),
    ("alias level/input_type", "SELECT SUM(qty) AS level, 'MANUAL' AS input_type FROM core.facts_daily_defect", True),
    ("alias is_valid khong loc", "SELECT SUM(minutes) AS is_valid, scope FROM core.fact_loss_time GROUP BY scope", True),
    ("NOT is_valid (lay dong sai)", "SELECT scope, SUM(minutes) FROM core.fact_loss_time WHERE NOT is_valid GROUP BY scope", True),
    ("COUNT(line_id) tren bang gop", "SELECT COUNT(line_id) FROM core.facts_daily_po WHERE plan_date>='2026-09-21'", True),
    ("COUNT(qty) tren bang gop", "SELECT COUNT(qty) FROM core.facts_daily_output", True),
    ("JOIN dim_org nhan dong", "SELECT SUM(p.po_count) FROM core.facts_daily_po p JOIN core.dim_org o ON o.line_id=p.line_id", True),
    ("stock khong group scope", "SELECT SUM(closing_qty) FROM core.fact_stock_month WHERE scope='warehouse' AND unit='PCS' AND month='2026-08'", False),
    ("stock bo unit", "SELECT scope, SUM(closing_qty) FROM core.fact_stock_month GROUP BY scope", True),
    ("mes_defect_qty hoa", "SELECT SUM(MES_DEFECT_QTY) FROM core.fact_production_order", True),
    ("bang ngoai yaml facts_daily_move", "SELECT SUM(qty) FROM core.facts_daily_move", True),
    ("user_id", "SELECT user_id FROM core.fact_user_action", True),
    ("CTE doc fact_user_action", "WITH a AS (SELECT * FROM core.fact_user_action) SELECT 1 FROM a", True),
    ("comment gia input_type", D + "level='product' -- input_type='MANUAL'", True),
    ("select * dim_org", "SELECT * FROM core.dim_org", True),
]

bad = 0
for ten, sql, phai_tc in CASES:
    kq, ly = L.kiem_cau_llm(sql)
    tc = kq is None
    if tc != phai_tc:
        bad += 1
        print("LOT" if phai_tc else "CHAN-NHAM", ten, "|", ly)
print("%d ca, %d lot/sai" % (len(CASES), bad))
print("%s — %d loi" % ("DAT" if not bad else "CO LOI", bad))
sys.exit(1 if bad else 0)
