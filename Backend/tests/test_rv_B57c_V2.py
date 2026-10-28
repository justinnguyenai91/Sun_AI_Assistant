# -*- coding: utf-8 -*-
"""Review probes for MUSE-B57c-V2 (cross-review, reviewer M1).
Spec under review (owner decision 27/10, option (a)): when the plan declares
no defect measure column, Sun must say the defect rate cannot be calculated,
instead of staying silent or claiming zero defects. When the plan DOES declare
a column and every row is 0, the old empty/0 note stays. Expectations come
from that decision and the review brief, not from the product code.
Run from Backend: python tests/test_rv_B57c_V2.py. No real MES/DB: the
warehouse and MES API are faked, as in the pre-existing defect-note tests.
"""
import asyncio
import io
import os
import sys
from datetime import date
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
from app.adapters import data_notes, dw_reader  # noqa: E402
from app.adapters import mes_api_adapter as maa  # noqa: E402
fails = 0
total = 0
def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)
def make_adapter():
    return object.__new__(maa.ApiDataAdapter)
def all_zero(plan, rows):
    return make_adapter()._defect_rows_all_zero(plan, rows)
SPAN = {"DJVN1": (None, 0), "FAC01": (date(2024, 3, 1), 1234)}
DEFECT_ENDPOINT = "/process-defect/search-v2"
REAL = {"_run": dw_reader._run, "_execute_api": maa.ApiDataAdapter._execute_api}
class FakeWarehouse:
    def __init__(self):
        self.calls = []
    async def run(self, *queries):
        out = []
        for sql, args in queries:
            self.calls.append((sql, args))
            if sql not in dw_reader.ALL_SQL:
                raise dw_reader.DwUnavailable("outside ALL_SQL")
            first, n = SPAN.get(args[0], (None, 0))
            out.append([{"first_date": first, "n": n}])
        return out
WAREHOUSE = FakeWarehouse()
class FakeApi:
    rows = []
async def fake_execute_api(self, plan):
    return FakeApi.rows
def make_plan(measure, factory="DJVN", endpoint=DEFECT_ENDPOINT):
    plan = {"entity": "defect", "action": "statistic", "endpoint": endpoint,
            "method": "GET",
            "filters": {"from": "2026-09-01", "to": "2026-09-30",
                        "factoryCode": factory},
            "template_id": "quality.process_defect.raw"}
    if measure is not None:
        plan["measure"] = measure
    return plan
def run_public(plan, rows):
    FakeApi.rows = rows
    dw_reader._span_cache.clear()
    WAREHOUSE.calls.clear()
    os.environ["DW_READ_ENABLED"] = "1"
    os.environ["DW_READ_DSN"] = "postgresql://fake@example.test:1/x"
    data_notes.begin()
    asyncio.run(maa.ApiDataAdapter().execute(plan))
    return data_notes.snapshot()["notes"]
def is_new_note(notes):
    return (len(notes) == 1
            and "không tính được tỉ lệ lỗi" in notes[0][0]
            and "defect rate cannot be calculated" in notes[0][1]
            and "rỗng/0" not in notes[0][0]
            and "empty/0" not in notes[0][1]
            and "lỗi bằng 0" not in notes[0][0])
def is_old_note(notes):
    return (len(notes) == 1
            and "rỗng/0" in notes[0][0]
            and "không tính được tỉ lệ lỗi" not in notes[0][0])
dw_reader._run = WAREHOUSE.run
maa.ApiDataAdapter._execute_api = fake_execute_api
try:
    notes = run_public(make_plan(None), [{"defectQty": 0}])
    check("no_measure_row_zero_is_new_note", is_new_note(notes))
    notes = run_public(make_plan({"var": "defect_count", "op": "sum"}), [{"defectQty": 0}])
    check("op_sum_without_field_is_new_note", is_new_note(notes))
    notes = run_public(make_plan(None), [{"defectQty": "0"}])
    check("no_measure_row_string_zero_is_new_note", is_new_note(notes))
    notes = run_public(make_plan(None), [{"processDefect": {"defectQty": 0}}])
    check("no_measure_nested_row_is_new_note", is_new_note(notes))
    notes = run_public(make_plan(None), [{"defectQty": 5}])
    check("no_measure_row_nonzero_is_new_note", is_new_note(notes))
    notes = run_public(make_plan({"op": "count"}), [{"defectQty": 0}])
    check("count_op_missing_field_is_new_note", is_new_note(notes))
    notes = run_public(make_plan(None), [{"defectQty": 0}])
    ko_lines = data_notes.warnings(False, False, lang="ko")
    check("no_measure_korean_note_says_rate_incalculable",
          any("불량률" in line and "계산할 수 없습니다" in line for line in ko_lines)
          and not any("등록되어 있지 않아" in line for line in ko_lines))
    notes = run_public(make_plan(None), [{"defectQty": 0}])
    en_lines = data_notes.warnings(False, False, lang="en")
    check("no_measure_english_note_says_rate_incalculable",
          any("defect rate cannot be calculated" in line for line in en_lines)
          and not any("empty/0" in line for line in en_lines))
    notes = run_public(make_plan({"var": "defect_count", "op": "sum", "field": ["processDefect.defectQty", "defectQty", "qty"]}), [{"processDefect": {"defectQty": 0}}])
    check("declared_column_all_zero_is_old_note", is_old_note(notes))
    notes = run_public(make_plan({"op": "sum", "field": "quantity"}), [{"quantity": 0}])
    check("declared_quantity_zero_is_old_note", is_old_note(notes))
    notes = run_public(make_plan({"op": "sum", "field": "qty"}), [{"qty": "0"}])
    check("declared_qty_string_zero_is_old_note", is_old_note(notes))
    SPAN["DJVN1"] = (date(2024, 3, 1), 7)
    try:
        notes = run_public(make_plan(None), [{"defectQty": 0}])
        check("no_measure_warehouse_has_rows_is_silent", notes == [])
    finally:
        SPAN["DJVN1"] = (None, 0)
    notes = run_public(make_plan(None, factory="FAC01"), [{"defectQty": 0}])
    check("no_measure_cloud_factory_is_silent", notes == [])
    notes = run_public(make_plan(None, endpoint="/production/search"), [{"defectQty": 0}])
    check("no_measure_wrong_endpoint_is_silent", notes == [])
    notes = run_public(make_plan({"op": "sum", "field": "defectQty"}), [{"defectQty": 5}])
    check("declared_column_nonzero_is_silent", notes == [])
    check("all_zero_op_sum_without_field_is_false", all_zero({"measure": {"op": "sum"}}, [{"defectQty": 0}]) is False)
    check("all_zero_mixed_list_with_valid_column_is_true", all_zero({"measure": {"field": ["", "qty"]}}, [{"qty": 0}]) is True)
    check("all_zero_underscore_field_is_true", all_zero({"measure": {"field": "defect_qty"}}, [{"defect_qty": 0}]) is True)
    check("all_zero_empty_rows_without_measure_is_true", all_zero({}, []) is True)
    notes = run_public(make_plan(None), [])
    check("no_measure_empty_rows_is_old_note", is_old_note(notes))
finally:
    dw_reader._run = REAL["_run"]
    maa.ApiDataAdapter._execute_api = REAL["_execute_api"]
print("%d/%d ca dung" % (total - fails, total))
print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)

