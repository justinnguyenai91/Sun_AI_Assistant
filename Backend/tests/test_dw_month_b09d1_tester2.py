# -*- coding: utf-8 -*-
"""B09d1a (duong loi thanh pham, da deploy) — tester vong 2 cua B09d2: cong pham vi + do phu khong lui.
Dung bo gia test_dw_month_b09d1 (khong Groq/MES/kho that).

Chay:  python tests/test_dw_month_b09d1_tester2.py   (tu thu muc Backend)
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import test_dw_month_b09d1 as B  # noqa: E402  (boc lai sys.stdout utf-8)
from app.adapters import dw_reader, mes_gateway  # noqa: E402
from app.adapters import mes_api_adapter as maa  # noqa: E402

fails = 0
total = 0
TID, GB = "quality.defect.symptom.line", ["line", "symptom"]


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def df_path(res):
    rows, checks, fetches, dcalls, notes = res
    if isinstance(rows, list) and not fetches and dcalls and notes:
        return "kho"
    if isinstance(rows, list) and len(fetches) == 1 and not notes:
        return "api"
    return "khac %r" % ((type(rows).__name__, len(fetches), len(dcalls), len(notes)),)


def case_scope():
    for v in (None, "", " ", "\xa0", "\u3000", "\t\n"):
        r = B.run(B.splan(TID, GB, extra={"linePks": v}))
        check("(1) loi linePks=%r -> kho: %s" % (v, df_path(r)), df_path(r) == "kho")
    for k, v in (("linePks", "0"), ("linePks", "\u200b"), ("modelId", "\ufeff"), ("partPks", -1)):
        r = B.run(B.splan(TID, GB, extra={k: v}))
        check("(1) loi %s=%r -> api: %s" % (k, v, df_path(r)), df_path(r) == "api" and r[3] == [])


def case_coverage():
    d = B.drow
    r = B.run(B.splan(TID, GB, frm="2025-11-01", to="2026-01-31"),
              rows=[d(date(2025, 11, 5), "MO01", "MDL1", "S1", "Tray xuoc", 1),
                    d(date(2026, 1, 5), "MO01", "MDL1", "S1", "Tray xuoc", 1)])
    check("(3) loi 11/2025..01/2026 thieu 12 -> api: %s" % df_path(r), df_path(r) == "api")
    r = B.run(B.splan(TID, GB, frm="2025-11-01", to="2026-01-31"),
              rows=[d(date(2025, 11, 5), "MO01", "MDL1", "S1", "Tray xuoc", 1),
                    d(date(2025, 12, 5), "MO01", "MDL1", "S1", "Tray xuoc", 1),
                    d(date(2026, 1, 5), "MO01", "MDL1", "S1", "Tray xuoc", 1)])
    check("(3) loi 11/2025..01/2026 du -> kho (khong lui B09d1): %s" % df_path(r), df_path(r) == "kho")
    r = B.run(B.splan(TID, GB, frm="2026-07-31", to="2026-08-01"),
              rows=[d(date(2026, 8, 1), "MO01", "MDL1", "S1", "Tray xuoc", 1)])
    check("(3) loi ranh 31/07..01/08 chi co 08 -> api: %s" % df_path(r), df_path(r) == "api")
    r = B.run(B.splan(TID, GB), rows=[d(None, "MO01", "MDL1", "S1", "Tray xuoc", 1)])
    check("(3) loi date None -> api: %s" % df_path(r), df_path(r) == "api")
    r = B.run(B.splan(TID, GB, factory="DJVN", frm="2026-04-01", to="2026-05-31"), rows=[])
    check("(3) DJVN kho 0 dong loi -> api: %s" % df_path(r), df_path(r) == "api")


def main():
    mes_gateway.request = B.MES.request
    dw_reader._run = B.KHO.run
    maa.ApiDataAdapter._enrich_defect_with_line_info = B.fake_enrich
    try:
        B.env()
        for fn in (case_scope, case_coverage):
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                check("%s nem loi %r" % (fn.__name__, e), False)
    finally:
        mes_gateway.request = B.REAL["request"]
        dw_reader._run = B.REAL["_run"]
        maa.ApiDataAdapter._enrich_defect_with_line_info = B.REAL["enrich"]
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
