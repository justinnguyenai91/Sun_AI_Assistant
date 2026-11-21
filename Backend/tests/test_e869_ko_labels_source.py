# -*- coding: utf-8 -*-
"""KHOAN-E869-M2-BAI59-4-FILE-V1: Korean column labels and the Korean
period-end marker come from the shared ontology source, not from literals
in app code (GS E867).

Cases (expectations from BAO-KHOANH-E867B and the pre-fix behaviour, not
from product tables):
(a) NHAN ko/vi/en for the 9 moved keys equal the old values char-for-char
    (the labels now load from khung.korean_column_labels in ontology.yaml);
(b) _dau_cuoi_ky() still returns the base list ['cuoi', 'end', <end marker>]
    and an August-end phrase still ends with one of its markers;
(c) the real consumer path still reads a month-end through those markers
    (_la_cuoi_thang_nay on a bare month-end phrase is True, while another
    month's end phrase is not this month's end);
(d) a missing ontology list falls back to 'end' still working.
Mutation: deleting one key from korean_column_labels makes (a) fail
(KeyError at import); deleting period_end_markers makes (b) fail.
Run: python tests/test_e869_ko_labels_source.py (from Backend)."""
import io, os, sys
from datetime import date
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import _groq_keys_fallback as _gkf  # noqa: E402
_gkf.install_if_missing()
from app.columns import NHAN  # noqa: E402
from app.planner import kieu_thoi_gian as _ktg  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if cond:
        print("OK  ", name)
    else:
        fails += 1
        print("SAI ", name)


# Old (vi, en, ko) triples, char-for-char (ko written as \u escapes).
EXPECTED = {
    "group": ("Nh\u00f3m", "Group", "\uadf8\ub8f9"),
    "may": ("M\u00e1y", "Machine", "\uc124\ube44"),
    "ngay": ("Ng\u00e0y", "Date", "\ub0a0\uc9dc"),
    "gio_tu": ("T\u1eeb gi\u1edd", "From", "\uc2dc\uc791 \uc2dc\uac01"), 
    "gio_den": ("\u0110\u1ebfn gi\u1edd", "To", "\uc885\ub8cc \uc2dc\uac01"),
    "so_serial": ("S\u1ed1 serial", "Serials", "\uc2dc\ub9ac\uc5bc \uc218"),
    "so_luot": ("S\u1ed1 l\u01b0\u1ee3t qu\u00e9t", "Scans", "\uc2a4\uce94 \ud69f\uc218"),
    "manual_dong": ("D\u00f2ng nh\u1eadp tay", "Manual rows", "\uc218\ub3d9 \uc785\ub825 \ud589"),
    "manual_qty": ("SL nh\u1eadp tay", "Manual qty", "\uc218\ub3d9 \uc785\ub825 \uc218\ub7c9"),
}

for _key, _want in EXPECTED.items():
    _got = NHAN[_key]
    check("NHAN %s == old triple char-for-char" % _key,
          (_got["vi"], _got["en"], _got["ko"]) == _want)

_markers = _ktg._dau_cuoi_ky()
check("_dau_cuoi_ky() unchanged from base",
      _markers == ["cuoi", "end", "\ub9d0"])
check("August-end phrase ends with a period-end marker",
      "2024\ub144 8\uc6d4\ub9d0".endswith(tuple(_markers)))
check("real path: bare month-end phrase is this month end",
      _ktg._la_cuoi_thang_nay("\uc6d4\ub9d0", date(2024, 8, 15)))
check("real path: another month end is not this month end",
      not _ktg._la_cuoi_thang_nay("7\uc6d4\ub9d0", date(2024, 8, 15)))

_orig_doc_yaml = _ktg._doc_yaml
try:
    _ktg._doc_yaml = lambda *a, **k: {}
    check("missing ontology list -> 'end' still works",
          _ktg._dau_cuoi_ky() == ["end"])
finally:
    _ktg._doc_yaml = _orig_doc_yaml

print("%s - %d loi / %d ca" % ("CO LOI" if fails else "DAT", fails, total))
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
