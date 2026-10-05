# -*- coding: utf-8 -*-
"""B09d2 vong sua 1, phia loi thanh pham (B09d1) — cung hai cong voi lenh SX (dung lai bo gia test_dw_month_b09d1):
  (1) tham so pham vi falsy (modelId=0, linePks=False) van gui MES -> cong kho phai coi la co -> API
  (3) do phu: moi thang trong [from, to] phai co >= 1 dong loi MANUAL trong kho, thieu -> API
Chay:  python tests/test_dw_month_b09d1_sua1.py   (tu thu muc Backend). Khong goi Groq / MES / sun_dw.
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import test_dw_month_b09d1 as B  # noqa: E402  (boc lai sys.stdout utf-8)
from app.adapters import dw_reader, mes_gateway  # noqa: E402

fails = 0
total = 0
TID, GB = "quality.defect.symptom.line", ["line", "symptom"]


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def path(res):
    """'kho' (0 luot MES du lieu, co ghi chu kho) / 'api' (1 luot MES du lieu, khong ghi chu kho) / mo ta khac."""
    rows, checks, fetches, dcalls, notes = res
    if isinstance(rows, list) and not fetches and dcalls and notes:
        return "kho"
    if isinstance(rows, list) and len(fetches) == 1 and not notes:
        return "api"
    return "khac %r" % ((type(rows).__name__, len(fetches), len(dcalls), len(notes)),)


def case_scope():
    for k, v in (("modelId", 0), ("linePks", False), ("linePks", 0), ("linePks", [])):
        r = B.run(B.splan(TID, GB, extra={k: v}))
        check("(1) %s=%r -> api: %s" % (k, v, path(r)), path(r) == "api")
        check("(1) ... khong doc kho", r[3] == [])
    for v in (None, "", "  "):
        r = B.run(B.splan(TID, GB, extra={"linePks": v}))
        check("(1) linePks=%r -> kho: %s" % (v, path(r)), path(r) == "kho")


def case_coverage():
    jul = B.drow(date(2026, 7, 9), "MO01", "MDL1", "S1", "Tray xuoc", 4)
    aug = B.drow(date(2026, 8, 3), "MO01", "MDL1", "S1", "Tray xuoc", 5)
    r = B.run(B.splan(TID, GB, frm="2026-07-01", to="2026-08-31"), rows=[aug])
    check("(3) 07..08/2026 kho chi co thang 08 -> api: %s" % path(r), path(r) == "api" and len(r[3]) == 1)
    r = B.run(B.splan(TID, GB, frm="2026-07-01", to="2026-08-31"), rows=[jul])
    check("(3) kho chi co thang 07 -> api: %s" % path(r), path(r) == "api")
    r = B.run(B.splan(TID, GB, frm="2026-07-01", to="2026-08-31"), rows=[jul, aug])
    check("(3) du 2 thang -> kho (dot bien: khong chan nham): %s" % path(r), path(r) == "kho")
    r = B.run(B.splan(TID, GB, frm="2026-08-01", to="2026-08-31"), rows=[aug])
    check("(3) mot thang co dong -> kho: %s" % path(r), path(r) == "kho")


def main():
    mes_gateway.request = B.MES.request
    dw_reader._run = B.KHO.run
    B.maa.ApiDataAdapter._enrich_defect_with_line_info = B.fake_enrich
    try:
        B.env()
        case_scope()
        case_coverage()
    finally:
        mes_gateway.request = B.REAL["request"]
        dw_reader._run = B.REAL["_run"]
        B.maa.ApiDataAdapter._enrich_defect_with_line_info = B.REAL["enrich"]
        for k, v in B.SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
