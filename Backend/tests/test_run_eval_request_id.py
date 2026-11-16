# -*- coding: utf-8 -*-
"""KHOAN-LOG-CAU-THO-KIEMSO-V3 — request_id from eval run to log replay.

Expectations, stated in words from the brief (GS E389, option (a)):

A. run_eval stores the response's x-request-id header on the eval record
   under the one new key "request_id"; no header -> None. Every other
   field, the score and the key order are exactly as before the change
   (same fake data, record before-style vs after). No extra request is
   sent: one ask = one POST.
B. The replay tool joins a current-format log record (question stored
   only as its safe form) to the case whose eval record carries the same
   request_id, with that record's so_cau / so_la; a different request_id
   never joins. An old eval record (no request_id) facing a
   current-format log reports 'khong ghep duoc (file eval khong co
   request_id)' on the case and does not crash or guess another key.
   An old-format log record still joins by the old question key.

Fake transport only: httpx.post is replaced, no real network, 0$.
Run: python tests/test_run_eval_request_id.py (from Backend).
"""
import importlib.util
import io
import json
import os
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(_HERE, "..")))
sys.path.insert(0, os.path.join(_HERE, "eval"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import run_eval  # noqa: E402
from app.ai import kiem_so as ks  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "kiem_so_chay_lai", os.path.join(_HERE, "eval", "kiem_so_chay_lai.py"))
cl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cl)

_N = [0]
_SAI = [0]


def check(ten, ok, chi_tiet=""):
    _N[0] += 1
    if not ok:
        _SAI[0] += 1
    print("%s %s %s" % ("DUNG" if ok else "SAI ", ten, chi_tiet if not ok else ""))


_PAYLOAD = {"decision": {"entity": "production"},
            "planner_result": {"data": [{"a": 100}]},
            "blocks": [], "chat_text": "San luong L1 la 100 sp, tong 999 sp."}
_CASE = {"id": "x1", "question": "san luong hom nay theo line"}


class _Resp:
    def __init__(self, headers):
        self.headers = headers

    def raise_for_status(self):
        pass

    def json(self):
        return dict(_PAYLOAD)


def _fake_post_factory(resp_headers, counter):
    def fake_post(url, **kw):
        counter[0] += 1
        return _Resp(resp_headers)
    return fake_post


def _part_a():
    orig_post = run_eval.httpx.post
    orig_ask = run_eval.ask
    try:
        counter = [0]
        run_eval.httpx.post = _fake_post_factory({"x-request-id": "rid-001"}, counter)
        got = run_eval.ask("http://fake", "k", dict(_CASE), 5)
        check("A ask returns the payload unchanged", dict(got) == _PAYLOAD and list(got) == list(_PAYLOAD))
        check("A ask carries the header request_id", getattr(got, "request_id", None) == "rid-001")
        check("A ask sends exactly one request", counter[0] == 1, str(counter))
        run_eval.httpx.post = _fake_post_factory({}, counter)
        got2 = run_eval.ask("http://fake", "k", dict(_CASE), 5)
        check("A no header -> request_id None", getattr(got2, "request_id", "X") is None)
        run_eval.httpx.post = _fake_post_factory({"x-request-id": "rid-001"}, counter)
        rec_new = run_eval.run_one("http://fake", "k", dict(_CASE), 5)
        run_eval.ask = lambda *a, **k: dict(_PAYLOAD)
        rec_old_style = run_eval.run_one("http://fake", "k", dict(_CASE), 5)
        check("A record stores the header request_id", rec_new.get("request_id") == "rid-001", str(rec_new.get("request_id")))
        check("A stand-in ask (no header) -> request_id None", rec_old_style.get("request_id", "X") is None)
        strip = lambda r: {k: v for k, v in r.items() if k not in ("request_id", "seconds")}
        check("A all other fields identical before/after", strip(rec_new) == strip(rec_old_style),
              str({k: (strip(rec_new).get(k), strip(rec_old_style).get(k)) for k in strip(rec_new) if strip(rec_new).get(k) != strip(rec_old_style).get(k)}))
        check("A key order identical apart from the added key at the end",
              list(rec_new) == list(rec_old_style) and list(rec_new)[-1] == "request_id")
        check("A score unchanged (ok, no errors)", rec_new["ok"] is True and rec_new["errors"] == [])
    finally:
        run_eval.httpx.post = orig_post
        run_eval.ask = orig_ask


def _cau(cid, q, text, gia_tri, rid=None):
    c = {"id": cid, "cau_hoi": q, "text": text,
         "nguon": {"rows": [[{"a": gia_tri}]], "nhan_dinh": [], "van_ban": []}}
    if rid is not None:
        c["request_id"] = rid
    return c


def _rec(q, text, nguon, rid=None):
    kq = ks.kiem(text, q, nguon)
    r = {"cau_hoi": te.safe_log_text(q), "so_cau": kq["so_cau"],
         "so_la": kq["so_la"], "so_la_tong": len(kq["so_la"])}
    if rid is not None:
        r["request_id"] = rid
    return r


def _part_b():
    q1, t1 = "san luong hom nay theo line", "San luong L1 la 100 sp, tong 999 sp."
    q2, t2 = "loi hom nay theo line", "Loi L1 la 50 sp, tong 888 sp."
    c1 = _cau("c1", q1, t1, 100, rid="rid-1")
    c2 = _cau("c2", q2, t2, 50, rid="rid-2")
    r1 = _rec(q1, t1, _cau("c1", q1, t1, 100)["nguon"], rid="rid-1")
    r2 = _rec(q2, t2, _cau("c2", q2, t2, 50)["nguon"], rid="rid-2")
    check("B fixtures are current-format (safe form only)", r1["cau_hoi"].startswith("len="))
    check("B two cases join their own records by request_id", cl.noi_log(ks, [c1, c2], [r2, r1]) == 2)
    check("B joined records carry each case's so_cau / so_la",
          c1["log"]["so_cau"] == r1["so_cau"] and [x["gia_tri"] for x in c1["log"]["so_la"]] == [x["gia_tri"] for x in r1["so_la"]]
          and c2["log"]["so_cau"] == r2["so_cau"] and [x["gia_tri"] for x in c2["log"]["so_la"]] == [x["gia_tri"] for x in r2["so_la"]])
    c = _cau("c1", q1, t1, 100, rid="rid-9")
    check("B different request_id joins 0", cl.noi_log(ks, [c], [dict(r1)]) == 0 and "log" not in c)
    c = _cau("c1", q1, t1, 100)
    check("B old eval record joins 0 on a current log", cl.noi_log(ks, [c], [dict(r1)]) == 0 and "log" not in c)
    check("B old eval record is flagged with the reason",
          c.get("khong_ghep") == "khong ghep duoc (file eval khong co request_id)", str(c.get("khong_ghep")))
    c = _cau("c1", q1, t1, 100)
    r_old = _rec(q1, t1, c["nguon"])
    r_old["cau_hoi"] = ks._lam_sach(q1)[:ks.CAU_HOI_LOG]
    check("B old-format log still joins 1", cl.noi_log(ks, [c], [r_old]) == 1)
    with tempfile.TemporaryDirectory() as td:
        p_new = os.path.join(td, "eval_new.json")
        p_old = os.path.join(td, "eval_old.json")
        base = {"id": "c1", "question": q1, "session_id": "s1",
                "raw": {"chat_text": t1, "planner_result": {"data": [{"a": 100}]}, "blocks": []}}
        with open(p_new, "w", encoding="utf-8") as f:
            json.dump({"results": [dict(base, request_id="rid-1")]}, f)
        with open(p_old, "w", encoding="utf-8") as f:
            json.dump({"results": [base]}, f)
        cau_new = cl.doc_cau([p_new])
        cau_old = cl.doc_cau([p_old])
        check("B doc_cau carries request_id from the eval file",
              len(cau_new) == 1 and cau_new[0].get("request_id") == "rid-1")
        check("B doc_cau reads an old eval file (request_id None, no crash)",
              len(cau_old) == 1 and cau_old[0].get("request_id") is None)
        log_p = os.path.join(td, "log.txt")
        with open(log_p, "w", encoding="utf-8") as f:
            f.write("[KiemSo] " + json.dumps(r1, ensure_ascii=False) + "\n")
        out = io.StringIO()
        rc = cl.main([p_old, "--goc", os.path.join(_HERE, "..", "app", "ai", "kiem_so.py"),
                      "--log", log_p], out=out)
        check("B main reports the unjoinable old case, exit 0",
              rc == 0 and "khong ghep duoc (file eval khong co request_id)" in out.getvalue(),
              out.getvalue()[:200])


def main():
    _part_a()
    _part_b()
    print("TONG: %d kiem, %d sai" % (_N[0], _SAI[0]))
    print("%s — %d loi / %d ca" % ("DAT" if _SAI[0] == 0 else "HONG", _SAI[0], _N[0]))
    return 1 if _SAI[0] else 0


if __name__ == "__main__":
    sys.exit(main())
