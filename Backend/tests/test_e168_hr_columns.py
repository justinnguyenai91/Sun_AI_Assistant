# -*- coding: utf-8 -*-
"""E168 lock: only the worker's name and employee code may reach mes_core, only in an HR person table.

Owner 12/11 (GS E168): serial trace returns "name + employee code" of the assigned worker. Exception to B27a for
exactly two columns (t_hr_employee.i_name -> worker_name, i_code -> worker_code); every other HR column stays raw.

Run:  python tests/test_e168_hr_columns.py   (from Backend). No Groq, no MES, no Docker.
"""
import inspect
import io
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402

fails = 0
n_checks = 0


def check(name, cond):
    global fails, n_checks
    n_checks += 1
    if not cond:
        fails += 1
        print("FAIL", name)


# Every column the B27a rule keeps out of core, under its raw name or a renamed form
OTHER_HR = sorted({"i_user_last_name", "i_user_sex", "i_user_hire_day", "i_user_enroll_name", "i_user_enroll_no",
                   "employee_name"} | bc.HR_PERSON_TABLE_FORBIDDEN)

# 1. The allow-list is exactly the two columns the owner approved
check("HR person columns are exactly worker_name + worker_code",
      bc.HR_PERSON_COLUMNS == {"worker_name", "worker_code"})
check("the 4.12 package adds exactly its workforce-by-shift table as the HR person table",
      bc.HR_PERSON_TABLES == frozenset({"fact_shift_workforce"}))
check("HR person tables, when added, are real core tables", bc.HR_PERSON_TABLES <= set(bc.ALL_TABLES))

# 2. worker_name / worker_code are forbidden in every core table that is not an HR person table
for _t in bc.ALL_TABLES:
    for _c in sorted(bc.HR_PERSON_COLUMNS):
        check("%s.%s forbidden while %s is not an HR person table" % (_t, _c, _t),
              bc.forbidden_column(_t, _c) == (_t not in bc.HR_PERSON_TABLES))

# 3. With an HR person table: name + code allowed there only; every other HR column still forbidden there
_keep = bc.HR_PERSON_TABLES
_person = "fact_line_workforce"  # stand-in table name; only the membership matters
try:
    bc.HR_PERSON_TABLES = frozenset({_person})
    for _c in sorted(bc.HR_PERSON_COLUMNS):
        check("%s allowed in the HR person table" % _c, not bc.forbidden_column(_person, _c))
        check("%s still forbidden in another table" % _c, bc.forbidden_column("fact_production_scan", _c))
    for _c in OTHER_HR:
        check("%s forbidden in the HR person table" % _c, bc.forbidden_column(_person, _c))
    # Columns that are not person data stay allowed (the lock does not empty the table)
    for _c in ("process_id", "work_date", "shift_code", "line_id", "factory_code"):
        check("%s allowed in the HR person table" % _c, not bc.forbidden_column(_person, _c))
finally:
    bc.HR_PERSON_TABLES = _keep

# 4. Global and per-table forbidden lists still apply through the same function
for _c in sorted(bc.FORBIDDEN_COLUMNS):
    check("global %s still forbidden" % _c, bc.forbidden_column("fact_production_scan", _c))
for _t, _cols in sorted(bc.FORBIDDEN_BY_TABLE.items()):
    for _c in sorted(_cols):
        check("%s.%s still forbidden" % (_t, _c), bc.forbidden_column(_t, _c))
check("i_name stays allowed outside HR person tables (product / machine names)",
      not bc.forbidden_column("dim_item", "i_name"))

# 5. --check uses this function (a column check that bypasses it would let worker_name through)
_src = inspect.getsource(bc)
check("--check column test calls forbidden_column", "if forbidden_column(tbl, name):" in _src)


def _code(path):
    with open(path, "r", encoding="utf-8") as fh:
        return "\n".join(ln.split("--", 1)[0] for ln in fh.read().lower().splitlines())


# 6. No core SQL reads raw HR or emits the person columns (until 4.12 adds its table and lists it)
for _f in bc.sql_files():
    _body = _code(_f)
    _name = os.path.basename(_f)
    _tables = set(re.findall(r"create\s+table\s+mes_core_new\.(\w+)", _body))
    if _tables & bc.HR_PERSON_TABLES:
        continue
    for _src_t in bc.HR_SOURCE_TABLES:
        check("%s does not read %s" % (_name, _src_t), not re.search(r"\b%s\b" % _src_t, _body))
    for _c in sorted(bc.HR_PERSON_COLUMNS):
        check("%s does not emit %s" % (_name, _c), not re.search(r"\b%s\b" % _c, _body))

# Result line in the tier-1 contract (run_all._SCORE_RES): "DAT/HONG — N loi"; any other wording scores "?"
print("%s — %d loi (%d checks)" % ("DAT" if fails == 0 else "HONG", fails, n_checks))
sys.exit(1 if fails else 0)
