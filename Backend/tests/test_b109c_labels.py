"""MUSE-B109C: per-table column labels (D2) and derived-column labels (D1).

Run: python3 tests/test_b109c_labels.py (from Backend/)
Expectations come from the task, not from the code under test: the
per-table label is read from columns.NHAN_THEO_BANG, the generic label
from columns.NHAN, and derived keys are the keys aggregateRows creates
(month/total*/avg*) which must all carry a label in columns.NHAN.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import columns  # noqa: E402
from app import response_blocks  # noqa: E402

LG = ("vi", "en", "ko")
fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:500] if got is not None else "")


for lg in LG:
    row = [{"material_code": "M1", "po_code": "P1"}]
    generic = columns.nhan_cot(row, lg)
    per_table = columns.nhan_cot(row, lg, "truy_vet")
    check("D2 %s truy_vet material_code == NHAN_THEO_BANG" % lg,
          per_table.get("material_code") == columns.NHAN_THEO_BANG["truy_vet"]["material_code"][lg],
          per_table.get("material_code"))
    check("D2 %s generic material_code == NHAN" % lg,
          generic.get("material_code") == columns.NHAN["material_code"][lg],
          generic.get("material_code"))
    if lg != "vi":
        check("D2 %s per-table label differs from generic" % lg,
              per_table.get("material_code") != generic.get("material_code"),
              (per_table.get("material_code"), generic.get("material_code")))
    check("D2 %s table=None keeps old contract (data keys only)" % lg,
          set(generic) == {"material_code", "po_code"}, set(generic))
    check("D2 %s unknown table falls back to generic" % lg,
          columns.nhan_cot(row, lg, "bang_khong_co").get("material_code") == generic.get("material_code"),
          columns.nhan_cot(row, lg, "bang_khong_co"))

check("D2 table_for_entity trace", columns.table_for_entity("trace") == "truy_vet", columns.table_for_entity("trace"))
check("D2 table_for_entity unknown -> None",
      columns.table_for_entity("stock") is None and columns.table_for_entity("") is None
      and columns.table_for_entity(None) is None,
      (columns.table_for_entity("stock"), columns.table_for_entity(None)))
for lg in LG:
    check("D2 %s nhan_cot(table_for_entity) == nhan_cot(truy_vet)" % lg,
          columns.nhan_cot([{"material_code": 1}], lg, columns.table_for_entity("trace"))
          == columns.nhan_cot([{"material_code": 1}], lg, "truy_vet"))

sec = response_blocks.TRACE_SECTIONS[0][0]
for lg in LG:
    blocks = response_blocks._truy_vet_tables([{"section": sec, "material_code": "M1"}], lg)
    cols = [c for b in blocks for c in b.get("columns") or [] if c.get("key") == "material_code"]
    labels = columns.nhan_cot([{"material_code": "M1"}], lg, "truy_vet")
    check("D2 blocks %s truy_vet material_code == column_labels" % lg,
          bool(cols) and all(c["label"] == labels["material_code"] for c in cols), cols)

DERIVED = ("month", "date", "week", "quarter", "year", "lineCode", "lineId", "lineName",
           "modelCode", "modelName", "productionStatusCode", "productionStatusLabel",
           "processTypeCode", "processTypeLabel", "totalPlanQty", "totalActualQty",
           "totalDefectQty", "avgTactTime")
for lg in LG:
    all_labels = columns.all_labels(lg)
    missing = [k for k in DERIVED if k not in all_labels]
    check("D1 %s all derived keys have a label" % lg, not missing, missing)
    check("D1 %s derived labels == NHAN labels" % lg,
          all(k in columns.NHAN and all_labels[k] == columns.NHAN[k][lg] for k in DERIVED),
          {k: all_labels.get(k) for k in DERIVED[:3]})
    check("D1 %s derived labels are not the raw key" % lg,
          all(all_labels.get(k) != k for k in DERIVED), {k: all_labels.get(k) for k in DERIVED if all_labels.get(k) == k})
    per = columns.all_labels(lg, "truy_vet")
    check("D1 %s all_labels(truy_vet) keeps per-table label" % lg,
          per.get("material_code") == columns.NHAN_THEO_BANG["truy_vet"]["material_code"][lg],
          per.get("material_code"))

for lg in LG:
    check("NEG %s unknown key absent from nhan_cot and all_labels" % lg,
          "khoa_la_b109c" not in columns.nhan_cot([{"khoa_la_b109c": 1}], lg)
          and "khoa_la_b109c" not in columns.all_labels(lg))
    check("NEG %s empty / junk rows -> {}" % lg,
          columns.nhan_cot([], lg) == {} and columns.nhan_cot("x", lg) == {}
          and columns.nhan_cot([{"khoa_la_b109c": 1}], lg) == {})

app_src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "app", "app.py"), encoding="utf-8").read()
check("WIRE app.py uses table_for_entity", "table_for_entity" in app_src)
check("WIRE app.py publishes derived_column_labels", "derived_column_labels" in app_src)

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "CO LOI", fails, total))
