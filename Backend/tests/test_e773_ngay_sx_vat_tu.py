# -*- coding: utf-8 -*-
"""KHOAN-E773-M3-NGAY-SX-VAT-TU-V1: production date of a material from IQC reports.

Fake MES only (no real MES / LLM / DB). Expectations are hand-written from
de-bai.md: the new views_service branch reads /inspection/search, keeps only
IQC (PURCHASE) rows whose material_code matches the asked code exactly
(normalized like the other code filters), and does NOT require attachedFiles;
the old report-list branch keeps dropping rows without files. A row with an
empty productionDate is kept and marked 'khong co ngay SX'; a material with
no row in the period yields a data_notes note saying there is no IQC report
for that code in the period (not an ask-back). kiem_khung must keep the new
ontology metric production_date in the frame for vi/en/ko questions.

Run: python tests/test_e773_ngay_sx_vat_tu.py (from the Backend directory).
"""
import asyncio
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "REDIS_ENABLED": "false"})

fails = 0
n_ca = 0


def check(name, cond, got=None):
    global fails, n_ca
    n_ca += 1
    if not cond:
        fails += 1
        print("  SAI  %s%s" % (name, (("  -> %r" % (got,))[:300] if got is not None else "")))


from app.adapters import data_notes  # noqa: E402
from app.adapters import views_service as vs  # noqa: E402
from app.planner import hieu_cau as hc  # noqa: E402

COMMON = {"factoryCode": "F", "factoryPks": "F-6"}


def _row(code, pdate, plan_date, gr_no, gtype="PURCHASE", files=None):
    r = {"qty": 100, "ngQty": 0, "sampleQty": 10, "qcResult": {"name": "PASS"},
         "action": {"name": "A"}, "productionDate": pdate,
         "goodReceiptPlan": {"goodReceiptPlanType": gtype, "planDate": plan_date, "grNo": gr_no,
                             "material": {"code": code, "name": "Name " + code,
                                          "materialType": {"name": "RAW"}}}}
    if files is not None:
        r["attachedFiles"] = files
    return r


_FILE = [{"relativePath": "f/a.pdf", "fileName": "a.pdf", "contentType": "application/pdf"}]
RAW = [
    _row("MAT-A", "2026-09-15", "2026-10-03", "GR-A1", files=[]),
    _row("MAT-A", "2026-08-20", "2026-10-10", "GR-A2"),
    _row("MAT-B", "", "2026-10-05", "GR-B1", files=[]),
    _row("MAT-A2", "2026-01-01", "2026-10-06", "GR-X1", files=[]),
    _row("MAT-X", "2026-02-02", "2026-10-07", "GR-X2", files=[]),
    _row("MAT-A", "2026-07-07", "2026-10-08", "GR-P1", gtype="PRODUCTION", files=[]),
    _row("MAT-A", "2026-06-06", "2026-10-09", "GR-F1", files=_FILE),
]


def _svc(raw):
    svc = vs.ViewsService.__new__(vs.ViewsService)

    async def _f(*a, **k):
        return raw
    svc._fetch = _f
    return svc


def _dates(code, raw=RAW):
    return asyncio.run(_svc(raw)._production_dates("TMS", COMMON, "2026-10-01", "2026-10-31", code))


# --- A: material with two reports -> both production dates, exact rows
rows = _dates("MAT-A")
check("A: 3 IQC rows for MAT-A (2 without files + 1 with file)", len(rows) == 3, rows)
check("A: production dates", sorted(r["production_date"] for r in rows) == ["2026-06-06", "2026-08-20", "2026-09-15"], rows)
check("A: receipt pairs", sorted((r["receipt_no"], r["receipt_date"]) for r in rows)
      == [("GR-A1", "2026-10-03"), ("GR-A2", "2026-10-10"), ("GR-F1", "2026-10-09")], rows)
check("A: all rows carry the asked code and IQC type",
      all(r["material_code"] == "MAT-A" and r["inspection_type"] == "IQC" for r in rows), rows)
check("A: no empty-date note on dated rows", all(r["production_date_note"] == "" for r in rows), rows)
check("A: code match is normalized (case/space)", len(_dates(" mat-a ")) == 3)
check("A: superstring code MAT-A2 is not a substring match", len(_dates("MAT-A2")) == 1 and _dates("MAT-A2")[0]["receipt_no"] == "GR-X1")
check("A: PRODUCTION-type row of MAT-A is not read (IQC only)", all(r["receipt_no"] != "GR-P1" for r in rows), rows)

# --- B: report exists but productionDate is empty -> kept, marked
rows_b = _dates("MAT-B")
check("B: 1 row for MAT-B", len(rows_b) == 1, rows_b)
check("B: production_date stays None", bool(rows_b) and rows_b[0]["production_date"] is None, rows_b)
check("B: row is marked 'khong co ngay SX'", bool(rows_b) and rows_b[0]["production_date_note"] == "khong co ngay SX", rows_b)

# --- C: no row for the code in the period -> empty + explicit note, no ask-back
data_notes.begin()
rows_c = _dates("MAT-C")
check("C: no rows for MAT-C", rows_c == [], rows_c)
_notes = [n for pair in data_notes.snapshot()["notes"] for n in pair]
check("C: note says there is no IQC report for MAT-C in the period",
      any("IQC" in n and "MAT-C" in n for n in _notes), _notes)

# --- Old branch unchanged: report list still drops rows without attachedFiles
old = asyncio.run(_svc(RAW)._reports("TMS", COMMON, "2026-10-01", "2026-10-31", ""))
check("OLD: only the row with a file is listed", len(old) == 1 and old[0]["receipt_no"] == "GR-F1", old)
check("OLD: listed row still carries its report_file", bool(old) and "report_file" in old[0], old)

# --- Plan carriers used by execute() routing
check("PLAN: material from filters", vs._plan_material_code({"filters": {"materialCode": "MAT-A"}}) == "MAT-A")
check("PLAN: material from args", vs._plan_material_code({"args": {"material": "MAT-B"}}) == "MAT-B")
check("PLAN: no material -> ''", vs._plan_material_code({"filters": {}}) == "")
check("PLAN: production_date metric seen", vs._plan_has_metric({"chi_so": ["production_date"]}, "production_date"))
check("PLAN: other metric not seen", not vs._plan_has_metric({"chi_so": ["report_file"]}, "production_date"))

# --- kiem_khung keeps the new metric (vi/en/ko, 2 questions each)
_CAULIST = [
    "ngày sản xuất của vật tư MAT-A tháng này",
    "cho tôi ngày sản xuất của vật tư MAT-B",
    "production date of material MAT-A",
    "manufacturing date of material MAT-B please",
    "\uc790\uc7ac MAT-A\uc758 \uc0dd\uc0b0\uc77c",
    "\uc790\uc7ac MAT-B \uc81c\uc870\uc77c\uc774 \uc5b8\uc81c\uc778\uac00\uc694",
]
for _cau in _CAULIST:
    _code = "MAT-A" if "MAT-A" in _cau else "MAT-B"
    _r = hc.kiem_khung({"kind": "data", "tool": "bien_ban_kiem_tra", "args": {}, "khung": {
        "loai_cau": "data", "chi_so": ["production_date"],
        "doi_tuong": [{"loai": "vat_tu", "nguyen_van": _code}]}}, _cau, {}) or {}
    check("KK: chi_so production_date kept for %r" % _cau[:28], _r.get("chi_so") == ["production_date"], _r.get("chi_so"))
    check("KK: vat_tu object kept for %r" % _cau[:28],
          any(d.get("loai") == "vat_tu" and d.get("nguyen_van") == _code for d in _r.get("doi_tuong") or []), _r.get("doi_tuong"))

# --- Prompt line for bien_ban_kiem_tra (E802): short English extra, no Vietnamese
os.environ["PROMPT_BUILD"] = "spec"
from app.planner import prompt_build as pb  # noqa: E402
_PROMPT = pb.build_system_prompt()
_LINE = next((ln for ln in _PROMPT.splitlines() if ln.startswith("- bien_ban_kiem_tra:")), "")
check("PROMPT: bien_ban_kiem_tra line has 'material: code if named'", "material: code if named" in _LINE, _LINE)
check("PROMPT: bien_ban_kiem_tra line has no unaccented Vietnamese extra", "Ma vat tu" not in _LINE and "neu ro" not in _LINE, _LINE)

print("DAT - 0 loi / %d ca" % n_ca if not fails else "HONG - %d loi / %d ca" % (fails, n_ca))
sys.exit(1 if fails else 0)
