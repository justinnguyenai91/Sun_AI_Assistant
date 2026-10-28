# -*- coding: utf-8 -*-
"""B57c (a): _defect_rows_all_zero khi ke hoach khong co measure.field ma co dong.

Bat bien: True CHI KHI rows rong, hoac ke hoach co cot do xac dinh va moi dong
doc duoc deu bang 0. Ke hoach khong co cot do xac dinh + co >= 1 dong -> False
(vi planner dem moi dong la 1 khi khong khai cot do, nen cau tra loi that
khong phai 0). Chay: python tests/test_defect_rows_all_zero_b57c.py (tu Backend).
Khong DB / MES that: duong cong khai dung gia kho/API nhu test_defect_note_b57.py.
"""
import asyncio
import io
import math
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


def AD():
    return object.__new__(maa.ApiDataAdapter)


def plan(measure="__GIU__"):
    p = {"entity": "defect"}
    if measure != "__GIU__":
        p["measure"] = measure
    return p


def f(measure, rows):
    return AD()._defect_rows_all_zero(plan(measure), rows)


ZERO = [{"defectQty": 0}]
ZERO_NEST = [{"processDefect": {"defectQty": 0}}]

# (1) measure thieu / khong xac dinh + co dong -> False (du qty doc ra 0).
for ten, meas in (("thieu khoa measure", "__GIU__"),
                  ("measure None", None),
                  ("measure khong phai dict", "sum"),
                  ("measure rong", {}),
                  ("field rong", {"field": ""}),
                  ("field khoang trang", {"field": "   "}),
                  ("field list rong", {"field": []}),
                  ("field list rong chuoi", {"field": [""]}),
                  ("field list toan rong", {"field": ["", "   "]}),
                  ("field so", {"field": 123}),
                  ("field dict", {"field": {"x": 1}}),
                  ("field list toan khong phai chuoi", {"field": [123, None]})):
    check("L1 %s + dong qty 0 -> False" % ten, f(meas, ZERO) is False)
    check("L1 %s + dong thieu qty -> False" % ten, f(meas, [{"foo": 1}]) is False)

# (2) field hop le / nhieu cot: hanh vi cu con nguyen.
check("L2 field chuoi qty 0 -> True", f({"field": "defectQty"}, ZERO) is True)
check("L2 field list qty 0 -> True", f({"field": ["defectQty"]}, ZERO) is True)
check("L2 field list long qty 0 -> True",
      f({"field": ["processDefect.defectQty", "defectQty"]}, ZERO_NEST) is True)
check("L2 field qty chuoi 0 -> True", f({"field": "qty"}, [{"qty": "0"}]) is True)
check("L2 field qty 0 nhieu dong -> True",
      f({"field": "defectQty"}, [{"defectQty": 0}, {"defectQty": 0.0}]) is True)
check("L2 field qty > 0 -> False", f({"field": "defectQty"}, [{"defectQty": 1}]) is False)
check("L2 field qty abc -> False", f({"field": "defectQty"}, [{"defectQty": "abc"}]) is False)
check("L2 field qty NaN -> False",
      f({"field": "defectQty"}, [{"defectQty": float("nan")}]) is False)
check("L2 field qty am -> False", f({"field": "defectQty"}, [{"defectQty": -1}]) is False)
check("L2 field qty thieu, khong assume -> True",
      f({"field": "defectQty"}, [{"foo": 1}]) is True)
check("L2 field qty thieu, assume_one -> False",
      f({"field": "defectQty", "assume_one_if_missing": True}, [{"foo": 1}]) is False)
check("L2 op count -> False",
      f({"field": "defectQty", "op": "count"}, ZERO) is False)
check("L2 phan tu khong phai dict -> False",
      f({"field": "defectQty"}, [0]) is False)
check("L2 rows khong phai list -> False", f({"field": "defectQty"}, None) is False)

# (3) rows rong: van True du ke hoach thieu field; 1 dong thieu field qty 0: False.
check("L3 rows rong + thieu measure -> True", f("__GIU__", []) is True)
check("L3 rows rong + field rong -> True", f({"field": ""}, []) is True)
check("L3 rows rong + field hop le -> True", f({"field": "defectQty"}, []) is True)
check("L3 1 dong thieu field qty 0 -> False", f("__GIU__", ZERO) is False)
check("L3 1 dong thieu field qty 5 -> False",
      f("__GIU__", [{"defectQty": 5}]) is False)

# (4) cot long dau cham / cot khong ton tai (field xac dinh: giu hanh vi cu).
check("L4 cot long a.b = 0 -> True", f({"field": "a.b"}, [{"a": {"b": 0}}]) is True)
check("L4 cot long a.b > 0 -> False", f({"field": "a.b"}, [{"a": {"b": 5}}]) is False)
check("L4 cot long a.b thieu -> True (nhu cu, khong assume)",
      f({"field": "a.b"}, [{"a": {}}]) is True)
check("L4 cot khong ton tai, khong assume -> True (nhu cu)",
      f({"field": "khong_co"}, ZERO) is True)
check("L4 cot khong ton tai, assume_one -> False",
      f({"field": "khong_co", "assume_one_if_missing": True}, ZERO) is False)
check("L4 field list co 1 cot hop le trong do -> True",
      f({"field": ["", "defectQty"]}, ZERO) is True)

# Duong cong khai: ApiDataAdapter.execute -> _undeclared_defect_note.
# Gia kho/API theo test_defect_note_b57.py (khong MES/DB that).
REAL = {"_run": dw_reader._run, "_execute_api": maa.ApiDataAdapter._execute_api}
SPAN = {"DJVN1": (None, 0)}
DEFECT = "/process-defect/search-v2"


class Kho:
    def __init__(self):
        self.calls = []

    async def run(self, *queries):
        out = []
        for sql, args in queries:
            self.calls.append((sql, args))
            if sql not in dw_reader.ALL_SQL:
                raise dw_reader.DwUnavailable("ngoai ALL_SQL")
            first, n = SPAN.get(args[0], (None, 0))
            out.append([{"first_date": first, "n": n}])
        return out


KHO = Kho()


class Api:
    rows = []


async def fake_execute_api(self, plan):
    return Api.rows


def plan_pub(measure):
    p = {"entity": "defect", "action": "statistic", "endpoint": DEFECT, "method": "GET",
         "filters": {"from": "2026-09-01", "to": "2026-09-30", "factoryCode": "DJVN"},
         "template_id": "quality.process_defect.raw"}
    if measure is not None:
        p["measure"] = measure
    return p


def run_pub(p, rows):
    Api.rows = rows
    dw_reader._span_cache.clear()
    KHO.calls.clear()
    os.environ["DW_READ_ENABLED"] = "1"
    os.environ["DW_READ_DSN"] = "postgresql://gia@khong-noi:1/x"
    data_notes.begin()
    out = asyncio.run(maa.ApiDataAdapter().execute(p))
    return out, data_notes.snapshot()["notes"]


dw_reader._run = KHO.run
maa.ApiDataAdapter._execute_api = fake_execute_api
try:
    # Duong cong khai, field xac dinh, qty 0 -> co 1 ghi chu (loi ghi chu doc tu san pham).
    _, notes = run_pub(plan_pub({"var": "defect_count", "op": "sum",
                                 "field": ["processDefect.defectQty", "defectQty", "qty"]}),
                        ZERO_NEST)
    check("cong khai field hop le qty 0 -> 1 ghi chu DJVN",
          len(notes) == 1 and notes[0][0].startswith("DJVN:") and notes[0][1].startswith("DJVN:"))
    # B57c-V2 public path, missing field, row qty 0 -> note (ii), NOT silence and NOT the old empty/0 note.
    # The warehouse IS read (span must be 0) exactly as for the old note.
    _, notes = run_pub(plan_pub(None), ZERO_NEST)
    check("public missing field row qty 0 -> note (ii), warehouse read",
          len(notes) == 1 and notes[0][0].startswith("DJVN:")
          and "kế hoạch không khai đo lỗi nên không tính được tỉ lệ lỗi" in notes[0][0]
          and "defect rate cannot be calculated" in notes[0][1]
          and "rỗng/0" not in notes[0][0] and "empty/0" not in notes[0][1]
          and len(KHO.calls) == 1)
    ko_lines = data_notes.warnings(False, False, lang="ko")
    check("public missing field row qty 0 -> ko note says defect rate cannot be calculated",
          any("불량률" in line and "계산할 수 없습니다" in line for line in ko_lines))
    # Duong cong khai, thieu field, rows rong -> van co ghi chu (nhanh rows rong).
    _, notes = run_pub(plan_pub(None), [])
    check("cong khai thieu field rows rong -> 1 ghi chu DJVN",
          len(notes) == 1 and notes[0][0].startswith("DJVN:"))
    # B57c-V2: every undeclared-measure form + a row -> note (ii) in vi/en, never the old note.
    for label, meas in (("no measure key", None),
                        ("measure not dict", "sum"), ("measure empty", {}),
                        ("field empty", {"field": ""}), ("field blank", {"field": "   "}),
                        ("field empty list", {"field": []}), ("field all blank list", {"field": ["", "   "]}),
                        ("field number", {"field": 123}), ("field dict", {"field": {"x": 1}}),
                        ("field non-string list", {"field": [123, None]})):
        _, notes = run_pub(plan_pub(meas), ZERO_NEST)
        check("public %s + row -> note (ii) vi/en, not old note" % label,
              len(notes) == 1 and "kế hoạch không khai đo lỗi nên không tính được tỉ lệ lỗi" in notes[0][0]
              and "defect rate cannot be calculated" in notes[0][1]
              and "rỗng/0" not in notes[0][0])
    # B57c-V2: declared field + all rows 0 -> the OLD note, not note (ii).
    _, notes = run_pub(plan_pub({"var": "defect_count", "op": "sum",
                                 "field": ["processDefect.defectQty", "defectQty", "qty"]}), ZERO_NEST)
    check("public declared field qty 0 -> old empty/0 note, not note (ii)",
          len(notes) == 1 and "rỗng/0" in notes[0][0] and "không tính được tỉ lệ lỗi" not in notes[0][0])
    # B57c-V2: undeclared field + rows, but a non-zero-looking row -> still note (ii):
    # no column is guessed, so the rate cannot be calculated from any raw value.
    _, notes = run_pub(plan_pub(None), [{"defectQty": 5}])
    check("public missing field row qty 5 -> note (ii)",
          len(notes) == 1 and "kế hoạch không khai đo lỗi nên không tính được tỉ lệ lỗi" in notes[0][0])
    _p = plan_pub(None)
    _p["measure"] = None
    _, notes = run_pub(_p, ZERO_NEST)
    check("public measure None + row -> note (ii)",
          len(notes) == 1 and "kế hoạch không khai đo lỗi nên không tính được tỉ lệ lỗi" in notes[0][0])
finally:
    dw_reader._run = REAL["_run"]
    maa.ApiDataAdapter._execute_api = REAL["_execute_api"]

print("%d/%d ca dung" % (total - fails, total))
print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)

