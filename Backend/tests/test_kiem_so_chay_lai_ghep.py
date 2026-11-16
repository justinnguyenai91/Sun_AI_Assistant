# -*- coding: utf-8 -*-
"""KHOAN-LOG-CAU-THO-KIEMSO-V2 item 2 — noi_log joining after GS E385.

The replay tool (tests/eval/kiem_so_chay_lai.py) only reads pre-existing
eval files and log files; it never sends a request, and the eval files
carry a case id, not the per-request id that was logged. A request_id
join is therefore impossible there (CAN-S2), and the V1 hash join must
be gone. Expectations, stated in words from the brief:

A. A pre-V1 log record (cleaned question in cau_hoi) still joins its own
   case, with that case's so_cau / so_la.
B. A current log record (cau_hoi is only the safe form) joins nothing
   for a case without request_id: no hash join is kept. Since V3 the
   eval record can carry request_id, and then the same current record
   joins that case by request_id (B2 in main()).
C. A record belonging to a different question never joins a case, and
   two cases each join only their own record.
D. The replay tool source has no hashlib, no _safe_form, no sha256: the
   safe form is never recomputed by a copied formula.

Run: python tests/test_kiem_so_chay_lai_ghep.py (from Backend). 0$, no LLM.
"""
import importlib.util
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.ai import kiem_so as ks  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "kiem_so_chay_lai", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     "eval", "kiem_so_chay_lai.py"))
cl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cl)

_N = [0]
_SAI = [0]


def check(ten, ok, chi_tiet=""):
    _N[0] += 1
    if not ok:
        _SAI[0] += 1
    print("%s %s %s" % ("DUNG" if ok else "SAI ", ten, chi_tiet if not ok else ""))


def _cau(cid, q, text, gia_tri, rid=None):
    c = {"id": cid, "cau_hoi": q, "text": text,
         "nguon": {"rows": [[{"a": gia_tri}]], "nhan_dinh": [], "van_ban": []}}
    if rid is not None:
        c["request_id"] = rid
    return c


def _rec(q, text, nguon, dang_moi=False, rid=None):
    kq = ks.kiem(text, q, nguon)
    r = {"cau_hoi": ks._lam_sach(q)[:ks.CAU_HOI_LOG], "so_cau": kq["so_cau"],
         "so_la": kq["so_la"], "so_la_tong": len(kq["so_la"])}
    if dang_moi:
        r["cau_hoi"] = te.safe_log_text(q)
    if rid is not None:
        r["request_id"] = rid
    return r


def main():
    q1, t1 = "san luong hom nay theo line", "San luong L1 la 100 sp, tong 999 sp."
    q2, t2 = "loi hom nay theo line", "Loi L1 la 50 sp, tong 888 sp."
    # A: pre-V1 record joins its own case
    c = _cau("c1", q1, t1, 100)
    r = _rec(q1, t1, c["nguon"])
    check("A fixture has a flagged number", len(r["so_la"]) == 1, str(r))
    check("A old-format record joins 1 case", cl.noi_log(ks, [c], [dict(r)]) == 1)
    check("A joined case carries that record", c.get("log") is not None
          and c["log"]["so_cau"] == r["so_cau"]
          and [x["gia_tri"] for x in c["log"]["so_la"]] == [x["gia_tri"] for x in r["so_la"]])
    # B: current-format record (safe form only) joins nothing
    c = _cau("c1", q1, t1, 100)
    r_new = _rec(q1, t1, c["nguon"], dang_moi=True)
    check("B fixture record is safe-form only", r_new["cau_hoi"].startswith("len="))
    check("B new-format record joins 0 cases", cl.noi_log(ks, [c], [dict(r_new)]) == 0)
    check("B case stays unjoined", "log" not in c)
    # B2 (V3): the same current record joins a case whose eval record
    # carries the same request_id; a different request_id joins nothing.
    r_rid = _rec(q1, t1, _cau("c1", q1, t1, 100)["nguon"], dang_moi=True, rid="rid-1")
    c = _cau("c1", q1, t1, 100, rid="rid-1")
    check("B2 new-format record joins by request_id", cl.noi_log(ks, [c], [dict(r_rid)]) == 1)
    check("B2 joined case carries that record", c.get("log", {}).get("so_cau") == r_rid["so_cau"]
          and [x["gia_tri"] for x in c["log"]["so_la"]] == [x["gia_tri"] for x in r_rid["so_la"]])
    c = _cau("c1", q1, t1, 100, rid="rid-2")
    check("B2 different request_id joins 0", cl.noi_log(ks, [c], [dict(r_rid)]) == 0 and "log" not in c)
    c = _cau("c1", q1, t1, 100)
    cl.noi_log(ks, [c], [dict(r_rid)])
    check("B2 no-request_id case is flagged on a current log",
          c.get("khong_ghep") == "khong ghep duoc (file eval khong co request_id)")
    # C: another question's record never joins; two cases join only their own
    c = _cau("c1", q1, t1, 100)
    r_other = _rec(q2, t2, _cau("c2", q2, t2, 50)["nguon"])
    check("C other question's record joins 0", cl.noi_log(ks, [c], [r_other]) == 0)
    c1, c2 = _cau("c1", q1, t1, 100), _cau("c2", q2, t2, 50)
    r1 = _rec(q1, t1, _cau("c1", q1, t1, 100)["nguon"])
    r2 = _rec(q2, t2, _cau("c2", q2, t2, 50)["nguon"])
    check("C two cases join 2 records", cl.noi_log(ks, [c1, c2], [r2, r1]) == 2)
    check("C each case joins its own record",
          c1.get("log", {}).get("cau_hoi") == ks._lam_sach(q1)[:ks.CAU_HOI_LOG]
          and c2.get("log", {}).get("cau_hoi") == ks._lam_sach(q2)[:ks.CAU_HOI_LOG])
    # D: no copied safe-form formula left in the replay tool
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "eval", "kiem_so_chay_lai.py"), encoding="utf-8") as f:
        src = f.read()
    check("D no hashlib / _safe_form / sha256 in replay tool",
          "hashlib" not in src and "_safe_form" not in src and "sha256" not in src)
    print("TONG: %d kiem, %d sai" % (_N[0], _SAI[0]))
    print("%s — %d loi / %d ca" % ("DAT" if _SAI[0] == 0 else "HONG", _SAI[0], _N[0]))
    return 1 if _SAI[0] else 0


if __name__ == "__main__":
    sys.exit(main())
