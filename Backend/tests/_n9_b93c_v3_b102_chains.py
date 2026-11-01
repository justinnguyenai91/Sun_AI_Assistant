# MUSE-N9-B93C round 3: driver for the two test_b102_tester chains named in
# PHAN-HOI-v3, run through the package probe _b102_hanh_vi (fake MES, 0
# real data). Usage: python _n9_b93c_v3_b102_chains.py <Backend dir> <out.json>
# Chain b_nhom_ok: production by line, TMS, September 2026, then "what about
# DJVN?" in the same session. Chain g_rong: production by line, TMS, July
# 2026, then the same question for May 2026 (single-month cases only).
import contextlib
import io
import json
import logging
import os
import sys

BACKEND_DIR = sys.argv[1]
OUT = sys.argv[2]
sys.argv = ["_b102_hanh_vi.py", BACKEND_DIR]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _b102_hanh_vi as _probe  # noqa: E402

_OK = ("ok", None)
_probe.CHUOI = [
    ("b_nhom_ok", "vi", [("sản lượng theo line TMS tháng 9/2026", _OK),
                         ("còn DJVN thì sao?", _OK)]),
    ("g_rong", "vi", [("sản lượng theo line TMS tháng 7/2026", _OK),
                      ("sản lượng theo line TMS tháng 5/2026", _OK)]),
]
_log = io.StringIO()
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(_log):
    logging.basicConfig(stream=_log, level=logging.WARNING, force=True)
    _out = _probe.main(set())
with open(OUT, "w", encoding="utf-8") as _fh:
    json.dump({"kq": _out}, _fh, ensure_ascii=False)
print("wrote %s" % OUT)
