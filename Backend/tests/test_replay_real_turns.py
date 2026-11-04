# -*- coding: utf-8 -*-
"""Acceptance tests for replay_real_turns (MUSE-1B7a).

All data is synthetic, written by hand below: 3 conversations, 7 turns,
one follow-up turn that does not restate its period. A fake /analyze
server (http.server on 127.0.0.1, ephemeral port) records every request.
No real chat data, no network beyond loopback, no product code is touched.

Run: python tests/test_replay_real_turns.py (from the Backend directory).
"""
import contextlib
import csv
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(TESTS_DIR))
sys.path.insert(0, TESTS_DIR)

# The L0 module ships with the full tree but is excluded from this package
# (muse_loai group C). When it is absent, install a small stand-in with the
# same documented contract so this suite can still run; when it is present
# the real module is used and nothing here changes.
_STUB_SRC = '''
import unicodedata
import yaml

_MENU = ("ban muon xem so lieu cua khoang thoi gian nao",
         "ban hoi kem nha may (tms/djvn), loai so lieu va moc thoi gian")

def _norm(s):
    return " ".join(unicodedata.normalize("NFC", str(s or "")).split()).lower()

def _fac(v):
    s = str(v or "").strip().upper()
    if s.endswith("_CLOUD"):
        s = s[:-6]
    return {"FAC01": "TMS", "DJVN1": "DJVN"}.get(s, s)

def la_menu_chung(text):
    s = _norm(text)
    return any(m in s for m in _MENU)

def phan_hoi_sang_that(resp):
    resp = resp if isinstance(resp, dict) else {}
    intent = resp.get("intent") if isinstance(resp.get("intent"), dict) else {}
    dec = resp.get("decision") if isinstance(resp.get("decision"), dict) else {}
    flt = dec.get("filters") if isinstance(dec.get("filters"), dict) else {}
    blocks = resp.get("blocks") if isinstance(resp.get("blocks"), list) else []
    if (any(isinstance(b, dict) and b.get("type") == "clarify" for b in blocks)
            or resp.get("needs_factory") or resp.get("needs_period") or resp.get("needs_name") or resp.get("needs_profile")
            or dec.get("mode") == "clarify"):
        loai = "hoi_lai"
    elif intent.get("source") == "chart":
        loai = "bieu_do"
    elif dec.get("mode") == "abstain":
        loai = "tu_choi"
    elif dec.get("mode") == "chat":
        loai = "chat"
    else:
        loai = "du_lieu"
    kh = None
    if loai == "du_lieu" and dec:
        khac = {k: v for k, v in flt.items() if k not in ("from", "to", "factory")}
        kh = {"entity": dec.get("entity"), "template_id": dec.get("template_id"),
              "nha_may": dec.get("nha_may") or dec.get("factory") or flt.get("factory"),
              "from": flt.get("from") or dec.get("from"), "to": flt.get("to") or dec.get("to"),
              "group_by": dec.get("group_by"), "bo_loc_khac": khac or None}
    return {"loai": loai, "entity": dec.get("entity") or None, "ke_hoach": kh,
            "tra_loi": resp.get("chat_text")}

def cham(ky_vong, ket_qua, so_ngay=True):
    kv = ky_vong or {}
    kq = ket_qua or {}
    want = {"chao": "chat", "cam_xuc": "chat", "huong_dan_mes": "chat"}.get(kv.get("loai"), kv.get("loai"))
    if kq.get("loai") != want:
        return False, ["loai"]
    kh = kq.get("ke_hoach") if isinstance(kq.get("ke_hoach"), dict) else {}
    if kv.get("loai") == "du_lieu" and kq.get("loai") == "du_lieu":
        if kv.get("nha_may") is not None and _fac(kv["nha_may"]) != _fac(kh.get("nha_may")):
            return False, ["nha_may"]
        if so_ngay:
            for k in ("from", "to"):
                if kv.get(k) is not None and str(kv[k])[:10] != str(kh.get(k) or "")[:10]:
                    return False, [k]
        if kv.get("group_by") is not None:
            have = {str(x).lower() for x in (kh.get("group_by") or [])}
            if any(str(x).lower() not in have for x in kv["group_by"]):
                return False, ["group_by"]
    return True, []

def doc_fixture(path):
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)["luot"]
'''

if not os.path.exists(os.path.join(TESTS_DIR, "hoi_quy_chat_that.py")):
    _stub_dir = tempfile.mkdtemp(prefix="hq_stub_")
    with open(os.path.join(_stub_dir, "hoi_quy_chat_that.py"), "w", encoding="utf-8") as _fh:
        _fh.write(_STUB_SRC)
    sys.path.insert(0, _stub_dir)

import replay_real_turns as rr  # noqa: E402

fails = 0
cases = 0


def check(name, cond, extra=""):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)
    else:
        print("DUNG", name)

API_KEY = "fake-replay-key-123"
Q_PROD = "production output in january"
Q_FOLLOW = "and by line?"
Q_FLAKY = "defect count in january"
Q_BUSY = "loss time in january"
Q_MENU = "output without a period"
Q_500 = "oee today"
Q_SAME = "hello there"
# The fake server answers with the exact fixed period-menu sentence the
# product sends (the text hoi_quy_chat_that.la_menu_chung recognizes).
MENU_TEXT = "Bạn muốn xem số liệu của khoảng thời gian nào?"

TURNS = [
    {"message_id": "m3", "conversation_id": "C2", "factory_code": "TMS",
     "question": Q_FLAKY, "created_at": "2026-11-01T08:05:00"},
    {"message_id": "m1", "conversation_id": "C1", "factory_code": "TMS",
     "question": Q_PROD, "created_at": "2026-11-01T08:00:00"},
    {"message_id": "m5", "conversation_id": "C3", "factory_code": "TMS",
     "question": Q_MENU, "created_at": "2026-11-01T08:10:00"},
    {"message_id": "m2", "conversation_id": "C1", "factory_code": "TMS",
     "question": Q_FOLLOW, "created_at": "2026-11-01T08:01:00"},
    {"message_id": "m7", "conversation_id": "C3", "factory_code": "TMS",
     "question": Q_SAME, "created_at": "2026-11-01T08:12:00"},
    {"message_id": "m4", "conversation_id": "C2", "factory_code": "TMS",
     "question": Q_BUSY, "created_at": "2026-11-01T08:06:00"},
    {"message_id": "m6", "conversation_id": "C3", "factory_code": "TMS",
     "question": Q_500, "created_at": "2026-11-01T08:11:00"},
]


def data_resp(entity, frm, to, group_by):
    return {"chat_text": "Output was 120 units.", "intent": {"source": "data"},
            "decision": {"mode": "data", "entity": entity,
                         "filters": {"from": frm, "to": to, "factory": "FAC01"},
                         "group_by": group_by},
            "request_id": "req-" + entity}


class FakeAnalyze:
    """Scripted /analyze server; records (session_id, question, auth, context)."""

    def __init__(self):
        self.records = []
        self.hits = {}
        self.lock = threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                ctx = body.get("context") or {}
                with outer.lock:
                    outer.records.append((ctx.get("session_id"), body.get("input"),
                                          self.headers.get("Authorization"), dict(ctx)))
                    outer.hits[body.get("input")] = outer.hits.get(body.get("input"), 0) + 1
                    hit = outer.hits[body.get("input")]
                status, payload, extra = outer.answer(body.get("input"), ctx.get("session_id"), hit)
                raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
                self.send_response(status)
                for name, value in extra.items():
                    self.send_header(name, value)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def url(self):
        return "http://127.0.0.1:%d" % self.port

    def reset(self):
        with self.lock:
            self.records = []
            self.hits = {}

    def answer(self, question, sid, hit):
        prod = "replay-prod-" in (sid or "")
        if question == Q_FLAKY and hit == 1:
            return 429, {"error": "too_many_requests"}, {"Retry-After": "1"}
        if question == Q_BUSY:
            return 429, {"error": "too_many_requests"}, {"Retry-After": "0"}
        if question == Q_500:
            return 500, b"Traceback (most recent call last): fake failure", {}
        if question == Q_MENU:
            if prod:
                return 200, {"busy": True, "needs_period": True, "chat_text": MENU_TEXT,
                             "intent": {"source": "chat"}, "decision": {"mode": "chat"}}, {}
            return 200, {"busy": True, "chat_text": "System busy, please retry.",
                         "intent": {"source": "chat"}, "decision": {"mode": "chat"}}, {}
        if question == Q_PROD:
            if prod:
                return 200, data_resp("production", "2026-01-01", "2026-01-31", ["line"]), {}
            return 200, data_resp("defect", "2026-02-01", "2026-02-28", ["line"]), {}
        if question == Q_FOLLOW:
            return 200, data_resp("production", "2026-01-01", "2026-01-31", ["line"]), {}
        if question == Q_FLAKY:
            return 200, data_resp("defect", "2026-01-01", "2026-01-31", ["line"]), {}
        return 200, {"chat_text": "Hello!", "intent": {"source": "chat"},
                     "decision": {"mode": "chat"}}, {}

def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_jsonl(path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def session_core_failures(mod, fake, tmp, tag):
    """Core run checks shared by the original and the mutated module:
    per-conversation order and exactly one session per conversation."""
    fake.reset()
    out_path = os.path.join(tmp, "core_%s.jsonl" % tag)
    mod.run_turns(TURNS, fake.url(), "prod", out_path, delay_s=0.0, max_gap_s=0.0,
                  retry_cap_s=2.0, run_id="core", api_key=API_KEY)
    bad = 0
    got = [(sid, q) for sid, q, _a, _c in fake.records if q in (Q_PROD, Q_FOLLOW)]
    if [q for _s, q in got] != [Q_PROD, Q_FOLLOW]:
        bad += 1
    if len({sid for sid, _q in got}) != 1:
        bad += 1
    by_conv = {}
    for sid, q, _a, _c in fake.records:
        by_conv.setdefault(q, sid)
    if by_conv.get(Q_PROD) == by_conv.get(Q_FLAKY):
        bad += 1
    if by_conv.get(Q_MENU) == by_conv.get(Q_PROD):
        bad += 1
    return bad


def main():
    fake = FakeAnalyze()
    fake.thread.start()
    tmp = tempfile.mkdtemp(prefix="replay_test_")
    try:
        input_path = os.path.join(tmp, "turns.jsonl")
        with open(input_path, "w", encoding="utf-8") as fh:
            for turn in TURNS:
                fh.write(json.dumps(turn, ensure_ascii=False) + "\n")
        os.environ["HOI_QUY_API_KEY"] = API_KEY

        # ---- run, label prod, through the CLI entry point ----
        out_a = os.path.join(tmp, "run_prod.jsonl")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = rr.main(["run", "--input", input_path, "--base-url", fake.url(),
                          "--out", out_a, "--label", "prod", "--delay-s", "0",
                          "--max-gap-s", "0", "--retry-cap-s", "2"])
        check("run CLI returns 0", rc == 0)
        check("run stdout carries no question text", Q_PROD not in buf.getvalue()
              and Q_SAME not in buf.getvalue())
        rows_a = read_jsonl(out_a)
        by_key_a = {r["key"]: r for r in rows_a}
        check("run wrote 7 rows", len(rows_a) == 7, len(rows_a))
        seq = [q for _s, q, _a, _c in fake.records]
        check("requests in conversation order", seq == [Q_PROD, Q_FOLLOW, Q_FLAKY, Q_FLAKY,
              Q_BUSY, Q_BUSY, Q_BUSY, Q_MENU, Q_MENU, Q_MENU, Q_500, Q_SAME], seq)
        sids = {}
        for sid, q, _auth, _ctx in fake.records:
            sids.setdefault(q, sid)
        check("one session inside C1", sids[Q_PROD] == sids[Q_FOLLOW])
        check("sessions differ across conversations",
              len({sids[Q_PROD], sids[Q_FLAKY], sids[Q_MENU]}) == 3)
        check("session names carry the label", all(
            str(s).startswith("replay-prod-") for s in {sids[Q_PROD], sids[Q_FLAKY], sids[Q_MENU]}))
        check("Authorization header is the env key, body like _goi",
              all(auth == "Bearer " + API_KEY for _s, _q, auth, _c in fake.records)
              and all(ctx.get("factoryCode") == "TMS" and ctx.get("mesToken")
                      and ctx.get("locale") == "vi" for _s, _q, _a, ctx in fake.records))
        with open(out_a, encoding="utf-8") as fh:
            check("api key never lands in the run file", API_KEY not in fh.read())
        check("flaky 429 retried then ok", by_key_a["m3"]["status"] == "ok"
              and by_key_a["m3"]["attempts"] == 2, by_key_a.get("m3"))
        check("429 forever recorded busy, no crash", by_key_a["m4"]["status"] == "busy"
              and by_key_a["m4"]["attempts"] == 3 and by_key_a["m4"]["http_status"] == 429)
        check("500 recorded with traceback flag, run continued",
              by_key_a["m6"]["status"] == "error" and by_key_a["m6"]["is_500"]
              and by_key_a["m6"]["has_traceback"] and by_key_a["m7"]["status"] == "ok")
        check("row carries converted answer and request id",
              by_key_a["m1"]["that"]["loai"] == "du_lieu"
              and by_key_a["m1"]["request_id"] == "req-production"
              and isinstance(by_key_a["m1"]["latency_ms"], int))
        # ---- resume: same --out sends nothing again ----
        hits_before = dict(fake.hits)
        again = rr.run_turns(TURNS, fake.url(), "prod", out_a, delay_s=0.0,
                             max_gap_s=0.0, retry_cap_s=2.0, api_key=API_KEY)
        check("resume skips all recorded keys", again["sent"] == 0 and again["skipped"] == 7
              and fake.hits == hits_before, again)
        # ---- run, label 1B ----
        fake.reset()
        out_b = os.path.join(tmp, "run_1b.jsonl")
        res_b = rr.run_turns(TURNS, fake.url(), "1B", out_b, delay_s=0.0,
                             max_gap_s=0.0, retry_cap_s=2.0, api_key=API_KEY)
        check("run 1B sent 7", res_b["sent"] == 7, res_b)
        check("summary counts", rr.summarize_run(out_a) == {
            "turns": 7, "ok": 4, "busy": 2, "error": 1, "auth": 0, "errors_500": 1, "needs_period": 1},
            rr.summarize_run(out_a))
        # ---- approved fixture + compare ----
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        approved_path = os.path.join(tmp, "approved.yaml")
        with open(approved_path, "w", encoding="utf-8") as fh:
            fh.write("luot:\n")
            fh.write("  - id: F1\n")
            fh.write("    cau: \"%s\"\n" % Q_PROD)
            # True same-turn match under match_approved: conversation C1 and
            # 15:00 Vietnam time = m1 created_at 08:00 UTC on 2026-11-01.
            fh.write("    hoi_thoai: C1\n")
            fh.write("    thoi_diem_vn: \"2026-11-01 15:00\"\n")
            fh.write("    ky_vong: {loai: du_lieu, nha_may: TMS, from: \"2026-01-01\", "
                     "to: \"2026-01-31\", group_by: [line]}\n")
        result = rr.compare_runs(out_a, out_b, input_path, approved_path=approved_path)
        tot = result["totals"]
        # Busy turns (m3 429 both sides, m5 busy menu) are not answers: not changed, counted not_comparable.
        check("compare totals: 7 turns, 1 changed, 1 broken, 2 not comparable",
              tot["turns"] == 7 and tot["changed"] == 1 and tot["broken"] == 1
              and tot["not_comparable"] == 2, tot)
        check("compare scored only the matched turn", tot["scored"] == 1, tot)
        check("compare menu-period busy counts A only",
              tot["menu_period_busy_a"] == 1 and tot["menu_period_busy_b"] == 0, tot)
        check("compare 500 and busy totals per side",
              tot["errors_500_a"] == 1 and tot["errors_500_b"] == 1
              and tot["busy_a"] == 2 and tot["busy_b"] == 2, tot)
        row_m1 = [r for r in result["rows"] if r["key"] == "m1"][0]
        check("changed row: A approved, B not, broken",
              row_m1["changed"] and row_m1["approved_a"] is True
              and row_m1["approved_b"] is False and row_m1["broken"] == 1, row_m1)
        row_m2 = [r for r in result["rows"] if r["key"] == "m2"][0]
        check("identical turn is not changed", row_m2["changed"] is False
              and row_m2["broken"] == 0, row_m2)
        # ---- token rejected mid-run on side B (status auth): excluded like busy ----
        out_auth = os.path.join(tmp, "run_auth.jsonl")
        with open(out_auth, "w", encoding="utf-8") as fh:
            for row in read_jsonl(out_b):
                if row["key"] == "m1":
                    row = dict(row, status="auth")
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        res_auth = rr.compare_runs(out_a, out_auth, input_path, approved_path=approved_path)
        row_auth = [r for r in res_auth["rows"] if r["key"] == "m1"][0]
        check("auth row is neither changed nor broken", row_auth["changed"] is False and row_auth["broken"] == 0, row_auth)
        check("auth counted per side", res_auth["totals"]["auth_b"] == 1 and res_auth["totals"]["auth_a"] == 0,
              res_auth["totals"])
        check("auth classified from the sign-in body", rr._turn_state(
            200, {"error": "no_permission", "error_ly_do": "token_het_han", "chat_text": "x"}) == "auth")
        md_path = os.path.join(tmp, "bang.md")
        csv_path = os.path.join(tmp, "bang.csv")
        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            rc2 = rr.main(["compare", "--a", out_a, "--b", out_b, "--input", input_path,
                           "--approved", approved_path, "--out", md_path, "--csv", csv_path])
        check("compare CLI ok, stdout has no question text",
              rc2 == 0 and Q_PROD not in buf2.getvalue())
        with open(md_path, encoding="utf-8") as fh:
            md = fh.read()
        check("markdown has totals and the question column", "- broken: 1" in md and Q_PROD in md)
        with open(csv_path, encoding="utf-8") as fh:
            csv_rows = list(csv.DictReader(fh))
        check("csv row for m1 is broken",
              [r for r in csv_rows if r["key"] == "m1"][0]["broken"] == "yes")
        # ---- export SQL: static checks ----
        with open(os.path.join(REPO_ROOT, "Tools", "replay_export.sql"), encoding="utf-8") as fh:
            sql = fh.read()
        check("export SQL has no write or DDL statement",
              re.search(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE)\b",
                        sql, re.I) is None)
        check("export SQL is one SELECT with JSON builders and exclusion parameter",
              sql.count(";") == 1 and "SELECT" in sql.upper()
              and "json_build_object" in sql and "row_to_json" in sql
              and ":'exclude_ilike'" in sql and "ILIKE" in sql.upper())
        # ---- mutations ----
        check("original module passes the session core",
              session_core_failures(rr, fake, tmp, "orig") == 0)
        with open(os.path.join(TESTS_DIR, "replay_real_turns.py"), encoding="utf-8") as fh:
            src = fh.read()
        anchor1 = "row = _replay_one(mod, turn, base_url, key, label, sid, retry_cap_s, sleep)"
        assert anchor1 in src, "mutation anchor 1"
        mut1_path = os.path.join(tmp, "mut_replay_session.py")
        with open(mut1_path, "w", encoding="utf-8") as fh:
            fh.write(src.replace(anchor1, "row = _replay_one(mod, turn, base_url, key, label, "
                                          "sid + \"-\" + tkey, retry_cap_s, sleep)", 1))
        mod1 = load_module(mut1_path, "mut_replay_session")
        check("mutation one-session-per-turn turns the session core red",
              session_core_failures(mod1, fake, tmp, "mut1") > 0)
        anchor2 = "broken = 1 if (comparable and approved_a and not approved_b) else 0"
        assert anchor2 in src, "mutation anchor 2"
        mut2_path = os.path.join(tmp, "mut_replay_broken.py")
        with open(mut2_path, "w", encoding="utf-8") as fh:
            fh.write(src.replace(anchor2, "broken = 1 if (comparable and approved_b and not approved_a) else 0", 1))
        mod2 = load_module(mut2_path, "mut_replay_broken")
        check("mutation swapped A/B turns the broken count red",
              mod2.compare_runs(out_a, out_b, input_path,
                                approved_path=approved_path)["totals"]["broken"] != 1)
    finally:
        fake.server.shutdown()
    print("%d/%d cases passed" % (cases - fails, cases))
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, cases))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
