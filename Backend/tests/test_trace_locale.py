# -*- coding: utf-8 -*-
"""KHOAN-TRACE-LOCALE-V1: unaccented Vietnamese trace questions carrying a
serial / lot / label code must stay Vietnamese (the code is a neutral token,
not English evidence), and trace answers must name the factory by its
display name (TMS / DJVN), never the raw routing code (FAC01 / DJVN1).

Expectations are hand-written from the brief (GS E256): the three production
sentences L1/L2/L3, real-English sentences with a code, Korean, the B53e4
keep-previous-locale law for ambiguous short turns, and the factory display
names from the user-facing factory list. No LLM / MES / warehouse.

Run: python tests/test_trace_locale.py   (from Backend)
"""
import io
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.locale_detect import effective_locale  # noqa: E402
from app.adapters import truy_vet_service as tvs  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, info)


SERIAL = "T695046-H-20261112-00005"
L1 = "truy vet serial " + SERIAL
L2 = "serial DJVN1F202611120005556 o DJVN di qua nhung tram nao, lo nao?"

# --- 1. effective_locale: (text, client, previous, expected) -----------------
LOCALE_CASES = [
    (L1, "vi", None, "vi"),                      # L1 was "en" on the root
    (L1, "vi", "en", "vi"),                      # even after an English turn
    (L2, "vi", "en", "vi"),                      # L2 inherited "en" from L1
    (L2, "vi", "vi", "vi"),
    ("serial ABC-XYZ-2026 di qua tram nao", "vi", "en", "vi"),   # hyphen code variant
    ("truy vet lo LOT-2026-001 o TMS", "vi", "en", "vi"),       # lot code variant
    ("kiem tra tem NHAN-88-2026 o line nao", "vi", None, "vi"),  # label code variant
    ("truy vết serial " + SERIAL, "en", None, "vi"),             # accented Vietnamese
    ("trace serial T695046-H-20261113-00001 at TMS", "vi", None, "en"),  # real English + code
    ("which stations did serial " + SERIAL + " pass", "vi", None, "en"),
    ("show me the trace of serial " + SERIAL, "vi", None, "en"),
    ("시리얼 " + SERIAL + " 추적", "vi", None, "ko"),
    ("trace serial T695046-H-20261113-00001", "vi", "en", "en"),  # L3 ambiguous -> B53e4 keeps previous
    ("why?", "vi", "en", "en"),                  # B53e4
    ("ok?", "vi", "en", "en"),                   # B53e4
    ("TMS line 2", "vi", None, "vi"),            # ambiguous -> client locale as before
    ("TMS line 2", "ko", None, "ko"),
    ("san luong tms thang 9", "en", "en", "en"),  # no code: B112 law, follows previous turn
    ("san luong tms thang 9", "en", "vi", "vi"),
]
for text, client, prev, want in LOCALE_CASES:
    got = effective_locale(text, client, prev)
    check("locale %r prev=%s" % (text[:38], prev), got == want, (got, want))

# --- 2. factory display name in sentences ------------------------------------
for raw, want in (("FAC01", "TMS"), ("DJVN1", "DJVN"), ("FAC01_PROD", "TMS"),
                  ("DJVN1_PROD", "DJVN"), ("TMS", "TMS"), ("DJVN", "DJVN"), ("XYZ9", "XYZ9")):
    check("display %s" % raw, tvs._factory_display_name(raw) == want, tvs._factory_display_name(raw))

SNAP = date(2026, 11, 14)
SERIAL_OUT = {
    "serial_no": "S-TEST-1",
    "header": {"line_code": "CA01", "po_code": "PO-1", "model_code": "M-1", "lot_no": "L-1"},
    "steps": [{"scan_time_vn": datetime(2026, 11, 12, 8, 5), "workstation_code": "ST1",
               "process_code": "P1", "equipment": None, "shift": {}}],
}

t = tvs.serial_answer_text(SERIAL_OUT, "FAC01", SNAP, "vi")
check("serial vi: Vietnamese title with (TMS), no FAC01",
      t.startswith("Truy vết serial **S-TEST-1** (TMS):") and "FAC01" not in t, t[:120])
t = tvs.serial_answer_text(SERIAL_OUT, "FAC01", SNAP, "en")
check("serial en: English title with (TMS), no FAC01",
      t.startswith("Serial trace **S-TEST-1** (TMS):") and "FAC01" not in t, t[:120])
t = tvs.serial_answer_text(SERIAL_OUT, "DJVN1", SNAP, "ko")
check("serial ko: Korean title with (DJVN), no DJVN1",
      "(DJVN)" in t and "추적:" in t and "DJVN1" not in t, t[:120])
t = tvs.serial_answer_text(SERIAL_OUT, "DJVN1_PROD", SNAP, "vi")
check("serial vi DJVN routing key: (DJVN), no DJVN1",
      "(DJVN)" in t and "DJVN1" not in t, t[:120])

LOT_OUT = {"serial_no": "S-TEST-1", "lot": {"lot_no": "L-1", "model_code": "M-1"},
           "serials": [], "total": 0, "notes": []}
t = tvs.same_lot_answer_text(LOT_OUT, "FAC01", SNAP, "vi")
check("same-lot vi: title names TMS, no FAC01",
      "Các serial cùng lô" in t and "· TMS:" in t and "FAC01" not in t, t[:160])
t = tvs.same_lot_answer_text(LOT_OUT, "DJVN1", SNAP, "en")
check("same-lot en: title names DJVN, no DJVN1",
      "same lot" in t and "· DJVN:" in t and "DJVN1" not in t, t[:160])

BACK_OUT = {"chieu": "nguoc", "label_no": "LBL-1", "nhan_sp": {"nut": []},
            "po": {"nut": []}, "nhan_vt": {"nut": []}, "lo": []}
t = tvs.cau_tra_loi(BACK_OUT, "FAC01", SNAP, "vi")
check("label trace vi: title/source name TMS, no FAC01",
      "(TMS)" in t and "FAC01" not in t, t[:160])
FWD_OUT = {"chieu": "xuoi", "lot_no": "L-1", "nhan_vt": {"nut": []},
           "po": {"nut": []}, "nhan_sp": {"nut": []}}
t = tvs.cau_tra_loi(FWD_OUT, "DJVN1", SNAP, "en")
check("lot trace en: title/source name DJVN, no DJVN1",
      "(DJVN)" in t and "DJVN1" not in t, t[:160])

e = tvs._serial_error_reply({"status": "not_found", "factory": "DJVN1"}, ("serial_no", "S-1"))
check("serial not_found: vi/en name DJVN, no DJVN1",
      "ở DJVN" in e.vi and "at DJVN" in e.en and "DJVN1" not in e.vi and "DJVN1" not in e.en, (e.vi, e.en))
e = tvs._same_lot_error_reply({"status": "no_lot", "factory": "FAC01"}, ("serial_no", "S-1"))
check("same-lot no_lot: vi names TMS, no FAC01",
      "ở TMS" in e.vi and "FAC01" not in e.vi, e.vi)

rows = tvs.flatten_serial_chain(SERIAL_OUT, "vi")
check("rows keep raw values (no display substitution in data rows)",
      rows and rows[0]["serial_no"] == "S-TEST-1" and rows[0]["line_code"] == "CA01"
      and rows[0]["workstation_code"] == "ST1", rows)

# --- 3. composition: question locale drives the answer language --------------
loc = effective_locale(L1, "vi", "en")
t = tvs.serial_answer_text(SERIAL_OUT, "FAC01", SNAP, loc)
check("L1 end to end: Vietnamese answer, (TMS), no FAC01",
      loc == "vi" and t.startswith("Truy vết serial") and "(TMS)" in t and "FAC01" not in t, (loc, t[:120]))
loc = effective_locale("trace serial T695046-H-20261113-00001 at TMS", "vi", None)
t = tvs.serial_answer_text(SERIAL_OUT, "FAC01", SNAP, loc)
check("English question end to end: English answer, (TMS)",
      loc == "en" and t.startswith("Serial trace") and "(TMS)" in t, (loc, t[:120]))

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)

