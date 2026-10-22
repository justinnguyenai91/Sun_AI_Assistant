# -*- coding: utf-8 -*-
"""Kiem thu B53a — eval hoi thoai nhieu luot (tests/eval/cases_hoithoai.yaml + run_eval.py che do chuoi).

Chay:  python tests/test_b53a_hoithoai.py      (tu thu muc Backend). Khong goi Sun / Groq / MES that:
httpx.post bi thay bang ham gia tra phan hoi dung san. Ban ghi MES (tests/eval/snapshots, gitignore) co thi kiem
moi spec numbers ra du lieu khong rong, khong co thi in BO QUA.
"""
import gzip
import io
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
EVAL_DIR = os.path.join(BACKEND, "tests", "eval")
sys.path.insert(0, EVAL_DIR)

import httpx  # noqa: E402

import expected as exp  # noqa: E402
import run_eval  # noqa: E402
from app.planner import ten_goi_map as tm  # noqa: E402

YAML_H = os.path.join(EVAL_DIR, "cases_hoithoai.yaml")

fails = 0
cases = 0


def check(name, cond):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name)


TMP = tempfile.mkdtemp(prefix="b53a_")
run_eval.MISSING_LOG = os.path.join(TMP, "missing.log")
run_eval.CHAN_LOG = os.path.join(TMP, "chan.log")
run_eval.REPORT_DIR = os.path.join(TMP, "reports")


# ---------------------------------------------------------------- 1. khung YAML
cases_h, chains = run_eval.load_suite(YAML_H)
known = {n for n in dir(run_eval.Checker) if not n.startswith("_")}
check("lop H khong co cau le (chi chuoi)", cases_h == [])
# B53a3: H11/H12/H14 dua lai sau khi ghi them ban ghi MES that tren 113 -> du 14 chuoi
check(">= 14 chuoi (co %d)" % len(chains), len(chains) >= 14)
check("H11/H12/H14 co lai trong bo (B53a3)", {"H11", "H12", "H14"} <= {c["id"] for c in chains})
check("id chuoi khong trung", len({c["id"] for c in chains}) == len(chains))
# B65-1: H437 la cau that 14/10 (3 luot), chay record voi MES that -> khong co dap an snapshot cho numbers; so
# cham bang ty_le_gop (tu chinh bang Sun tra). Luot 2 chua cham o B65-1 (ky vong thuoc B65-4).
# B65-4d: H1859 cau that 15/10 (10 luot), record nhu H437
# B65-4d luot 4: H1860 lop "can cong cu chua co" -> dung la 0 dong, khong co luot kiem so (khong_so)
CHUOI_RECORD = {"H437": {"min_luot": 3, "chua_cham": {"H437.2"}}, "H1859": {"min_luot": 10},
                "H1860": {"min_luot": 3, "khong_so": True},
                # B65-3b: nguong gia dinh — so do ma dem tren bang, khong luot numbers
                "H7383": {"min_luot": 6, "khong_so": True}}
for ch in chains:
    cid = ch["id"]
    rec = CHUOI_RECORD.get(cid) or {}
    min_luot = rec.get("min_luot", 4)
    check("%s >= %d luot (co %d)" % (cid, min_luot, len(ch["turns"])), len(ch["turns"]) >= min_luot)
    check("%s co chu de" % cid, bool(ch.get("topic")))
    check("%s co nha may" % cid, ch.get("factory") in ("TMS", "DJVN"))
    n_numbers = 0
    for t in ch["turns"]:
        tid = t["id"]
        check("%s co cau hoi" % tid, bool(str(t.get("question") or "").strip()))
        ex = t.get("expect")
        if tid in rec.get("chua_cham", ()):
            check("%s chua cham: khong co expect" % tid, not ex)
        else:
            check("%s co expect" % tid, isinstance(ex, dict) and len(ex) > 0)
        for name, spec in (ex or {}).items():
            check("%s checker %s co trong Checker" % (tid, name), name in known)
            if name == "ty_le_gop" and cid in CHUOI_RECORD:
                n_numbers += 1
                check("%s ty_le_gop co tu / mau" % tid, isinstance(spec, dict) and spec.get("tu") and spec.get("mau"))
            if name == "numbers":
                n_numbers += 1
                check("%s numbers.fn %s co trong expected.CALCULATORS" % (tid, spec.get("fn")),
                      spec.get("fn") in exp.CALCULATORS)
                check("%s numbers co map" % tid, isinstance(spec.get("map"), dict) and spec["map"])
                check("%s numbers co khoa key_col (null = tong bang)" % tid, "key_col" in spec)
        if t.get("context_extra") is not None:
            check("%s context_extra la dict" % tid, isinstance(t["context_extra"], dict))
    if rec.get("khong_so"):
        check("%s khong_so: khong co luot numbers / ty_le_gop" % cid, n_numbers == 0)
    else:
        check("%s co >= 1 luot kiem so (numbers%s)" % (cid, " / ty_le_gop" if rec else ""), n_numbers >= 1)
check("co chuoi tieng Anh", any(all(t.get("locale") == "en" for t in c["turns"]) for c in chains))
check("co chuoi DJVN", any(c["factory"] == "DJVN" for c in chains))
check("co chuoi doi sang DJVN giua chung (numbers.factory DJVN trong chuoi TMS)",
      any(c["factory"] == "TMS" and any((t["expect"].get("numbers") or {}).get("factory") == "DJVN"
                                        for t in c["turns"]) for c in chains))
check("co luot tra loi ten goi bang context_extra.ten_goi",
      any((t.get("context_extra") or {}).get("ten_goi") for c in chains for t in c["turns"]))
check("co luot 'tai sao' chi kiem hanh vi (khong numbers)",
      any(("tại sao" in t["question"] or t["question"].lower().startswith("why")) and "numbers" not in t["expect"]
          for c in chains for t in c["turns"]))
# luot "tai sao" KHONG duoc kiem so: LLM giai thich, so khong co cot de doi chieu
for c in chains:
    for t in c["turns"]:
        if "tại sao" in t["question"] or t["question"].lower().startswith("why"):
            check("%s luot tai sao khong kiem numbers" % t["id"], "numbers" not in t["expect"])

# ten goi trong YAML phai khop ban do ten goi da duyet cua Sun (khong thi luot clarify sai tu de)
for c in chains:
    for t in c["turns"]:
        ex = t["expect"]
        fac = {"TMS": "TMS", "DJVN": "DJVN"}[c["factory"]]
        if "hoi_ten_goi" in ex and not t.get("context_extra"):
            r = tm.tim_ten_goi(t["question"], fac)
            got = sorted(o["ma"] for o in (r.get("mo_ho") or []))
            check("%s hoi_ten_goi khop ban do ten goi (%s)" % (t["id"], got), got == sorted(ex["hoi_ten_goi"]))
        chon = (t.get("context_extra") or {}).get("ten_goi")
        if chon and "bo_loc" in ex:
            r = tm.tim_ten_goi(t["question"], fac, chon=chon)
            want = {k: v for k, v in ex["bo_loc"].items() if v is not None}
            check("%s chon %s -> bo loc %s (nhan %s)" % (t["id"], chon, want, r.get("filters")),
                  not r.get("mo_ho") and all(r.get("filters", {}).get(k) == v for k, v in want.items()))

# ---------------------------------------------------------------- gia lap Sun
CALLS = []
SCRIPT = {}       # cau hoi -> ham(body) tra dict phan hoi / nem loi


class _Resp:
    def __init__(self, data, status=200):
        self._d = data
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            req = httpx.Request("POST", "http://gia/analyze")
            raise httpx.HTTPStatusError("loi %d" % self.status_code, request=req,
                                        response=httpx.Response(self.status_code, request=req))

    def json(self):
        return self._d


def fake_post(url, json=None, headers=None, timeout=None):
    CALLS.append(json)
    fn = SCRIPT.get(json["input"])
    if fn is None:
        return _Resp({"decision": {}, "planner_result": {"data": []}, "blocks": [], "chat_text": "ok"})
    out = fn(json)
    return out if isinstance(out, _Resp) else _Resp(out)


run_eval.httpx.post = fake_post


def resp(entity="production", rows=None, text="Câu trả lời", **filters):
    return {"decision": {"entity": entity, "filters": filters, "group_by": []},
            "planner_result": {"data": rows or []}, "blocks": [], "chat_text": text}


# ---------------------------------------------------------------- 2. session_id + context_extra
mini = [
    {"id": "X1", "topic": "t", "factory": "TMS", "turns": [
        {"id": "X1.1", "question": "q1", "factory": "TMS", "locale": "vi", "expect": {"entity": "production"}},
        {"id": "X1.2", "question": "q2", "factory": "TMS", "locale": "vi", "expect": {"entity": "production"},
         "context_extra": {"ten_goi": ["TMS-020-0001"]}},
        {"id": "X1.3", "question": "q3", "factory": "TMS", "locale": "vi", "expect": {"entity": "loss_time"}},
        {"id": "X1.4", "question": "q4", "factory": "TMS", "locale": "vi", "expect": {"entity": "production"}},
    ]},
    {"id": "X2", "topic": "t2", "factory": "DJVN", "turns": [
        {"id": "X2.1", "question": "q1", "factory": "DJVN", "locale": "en", "expect": {"entity": "production"}},
        {"id": "X2.2", "question": "q2", "factory": "DJVN", "locale": "en", "expect": {"entity": "production"}},
    ]},
]
SCRIPT.update({"q1": lambda b: resp(), "q2": lambda b: resp(), "q3": lambda b: resp(),
               "q4": lambda b: resp()})
CALLS.clear()
r1 = run_eval.run_chain("http://gia", "k", mini[0], 5)
r2 = run_eval.run_chain("http://gia", "k", mini[1], 5)
s1 = {c["context"]["session_id"] for c in CALLS[:4]}
s2 = {c["context"]["session_id"] for c in CALLS[4:]}
check("chay du 6 luot (4 + 2)", len(CALLS) == 6)
check("cung chuoi cung session_id", len(s1) == 1 and len(s2) == 1)
check("khac chuoi khac session_id", s1 != s2)
check("session_id ghi vao ket qua chuoi", r1["session_id"] in s1 and all(t["session_id"] in s1 for t in r1["turns"]))
check("context_extra tron vao context (ten_goi)", CALLS[1]["context"].get("ten_goi") == ["TMS-020-0001"])
check("context_extra chi o luot co khai bao", "ten_goi" not in CALLS[0]["context"]
      and "ten_goi" not in CALLS[2]["context"])
check("context giu nha may cua chuoi", CALLS[1]["context"].get("factoryCode") == "TMS"
      and CALLS[4]["context"].get("factoryCode") == "DJVN")
check("context giu locale cua luot", CALLS[4]["context"].get("locale") == "en")
CALLS.clear()
r1b = run_eval.run_chain("http://gia", "k", mini[0], 5)
check("chay lai cung chuoi -> phien moi (khong dinh lich su lan truoc)", r1b["session_id"] != r1["session_id"])

# che do mot cau cu giu nguyen: khong session_id -> EV-<id>-..., khong ten_goi
CALLS.clear()
run_eval.run_one("http://gia", "k", {"id": "A99", "question": "q1", "factory": "TMS", "expect": {}}, 5)
check("che do mot cau: session EV-<id>-", CALLS[0]["context"]["session_id"].startswith("EV-A99-"))
check("che do mot cau: khong co ten_goi", "ten_goi" not in CALLS[0]["context"])
check("load_cases cu van doc cases_a.yaml", len(run_eval.load_cases("cases_a.yaml")) >= 10)
_cs, _chs = run_eval.load_suite("cases_a.yaml")
check("cases_a.yaml khong co chuoi", _chs == [])

# ---------------------------------------------------------------- 3. cham chuoi + chay tiep khi sai
SCRIPT["q1"] = lambda b: resp()
SCRIPT["q2"] = lambda b: resp(entity="defect")            # sai entity
SCRIPT["q3"] = lambda b: resp(entity="loss_time")
SCRIPT["q4"] = lambda b: resp()
CALLS.clear()
ra = run_eval.run_chain("http://gia", "k", mini[0], 5)
check("luot 2 sai van chay luot 3, 4", len(CALLS) == 4 and len(ra["turns"]) == 4)
check("luot 2 sai, luot 1/3/4 dat", [t["ok"] for t in ra["turns"]] == [True, False, True, True])
check("chuoi co luot sai -> chuoi sai", ra["ok"] is False)
SCRIPT["q2"] = lambda b: resp()
rb = run_eval.run_chain("http://gia", "k", mini[1], 5)
check("chuoi moi luot dat -> chuoi dat", rb["ok"] is True)
sc = run_eval.score_chains([ra, rb])
check("diem theo luot 5/6", (sc["turns_passed"], sc["turns_total"]) == (5, 6))
check("diem luot 2-4: 3/4 (X1 luot 2,3,4 + X2 luot 2)", (sc["later_passed"], sc["later_total"]) == (3, 4))
check("diem theo chuoi 1/2", (sc["chains_passed"], sc["chains_total"]) == (1, 2))
check("diem phan tram", sc["turn_score"] == 83.3 and sc["chain_score"] == 50.0)
check("score_chains rong khong chia 0", run_eval.score_chains([])["turn_score"] == 0.0)

# luot 5 tro di khong tinh vao '2-4'
long_chain = {"id": "L", "turns": [{"ok": True}] + [{"ok": False}] * 3 + [{"ok": True}]}
sl = run_eval.score_chains([long_chain])
check("luot 2-4 chi lay luot 2,3,4", (sl["later_passed"], sl["later_total"]) == (0, 3))


# ---------------------------------------------------------------- 4. 599 / 429 dem rieng
def _q1_missing(b):
    with open(run_eval.MISSING_LOG, "a", encoding="utf-8") as f:
        f.write("TMS GET /api/rest/v1/x?from=2026-07-01\n")
    return resp(rows=[])


SCRIPT["q1"] = _q1_missing
SCRIPT["q2"] = lambda b: _Resp({}, status=429)
SCRIPT["q3"] = lambda b: resp(entity="loss_time")
SCRIPT["q4"] = lambda b: {"decision": {"entity": "production"}, "planner_result": {"data": []},
                          "blocks": [], "chat_text": "x", "error": "mes_http_error", "mes_status": 599}
rc = run_eval.run_chain("http://gia", "k", mini[0], 5)
m = [t["missing"] for t in rc["turns"]]
rl = [t["rate_limited"] for t in rc["turns"]]
check("luot them dong missing.log -> thieu ban ghi", m[0] is True)
check("luot error mes_http_error + mes_status 599 -> thieu ban ghi", m[3] is True)
check("luot binh thuong khong thieu ban ghi", m[1] is False and m[2] is False)
check("HTTP 429 tu Sun -> rate_limited, luot sai", rl == [False, True, False, False] and rc["turns"][1]["ok"] is False)
check("429 van chay tiep luot sau", rc["turns"][2]["ok"] is True)
s4 = run_eval.score_chains([rc])
check("dem rieng: 2 thieu ban ghi, 1 loi 429", (s4["missing"], s4["rate_limited"]) == (2, 1))
check("loi Sun error rate_limit -> 429", run_eval._is_429(None, {"error": "rate_limit_exceeded"}))
check("khong co missing.log -> 0 dong", run_eval._missing_lines() >= 0)

# ---------------------------------------------------------------- 5. main --only <chuoi> + bao cao
SCRIPT.clear()
CALLS.clear()
_argv = sys.argv
sys.argv = ["run_eval.py", "--cases", YAML_H, "--only", chains[0]["id"], "--base-url", "http://gia",
            "--api-key", "k"]
_old = sys.stdout
sys.stdout = io.StringIO()
try:
    rcode = run_eval.main()
    out = sys.stdout.getvalue()
finally:
    sys.stdout = _old
    sys.argv = _argv
check("--only <id chuoi> chay dung so luot cua chuoi do",
      len(CALLS) == len(chains[0]["turns"]))
check("--only: moi luot cung mot session", len({c["context"]["session_id"] for c in CALLS}) == 1)
check("main in dong DIEM (run_all doc duoc)", "DIEM: " in out)
check("main in diem hoi thoai + dem rieng thieu ban ghi / 429",
      "HOI THOAI:" in out and "luot 2-4" in out and "thieu ban ghi" in out and "429" in out)
check("main ma thoat 0 khi khong dat --min-score", rcode == 0)
reps = sorted(os.listdir(run_eval.REPORT_DIR)) if os.path.isdir(run_eval.REPORT_DIR) else []
js = [f for f in reps if f.endswith(".json")]
check("co bao cao json + md", js and any(f.endswith(".md") for f in reps))
if js:
    with open(os.path.join(run_eval.REPORT_DIR, js[-1]), encoding="utf-8") as f:
        rep = json.load(f)
    check("bao cao json co phan chuoi + summary", "chains" in rep and "summary" in rep["chains"]
          and rep["chains"]["summary"]["chains_total"] == 1)
sys.argv = ["run_eval.py", "--cases", YAML_H, "--only", "KHONG-CO", "--base-url", "http://gia"]
sys.stdout = io.StringIO()
try:
    rc_none = run_eval.main()
finally:
    sys.stdout = _old
    sys.argv = _argv
check("--only id khong co -> ma thoat 1", rc_none == 1)


# ---------------------------------------------------------------- 6. expected.prod_by_month + numbers.factory
def _write_snap(fac, path, params, rows_):
    d = os.path.join(TMP, "snap", fac)
    os.makedirs(d, exist_ok=True)
    n = len(os.listdir(d))
    with gzip.open(os.path.join(d, "%03d.json.gz" % n), "wt", encoding="utf-8") as f:
        json.dump({"path": path, "params": params, "body": json.dumps({"data": {"content": rows_}})}, f)


def _po(pk, date, line, plan, actual, model="M1"):
    return {"factoryPk": pk, "planDate": date, "line": {"code": line}, "planQty": plan, "actualQty": actual,
            "defectQty": 1, "modelId": {"parentCode": {"code": model}}}


P = [["from", "2026-07-01"], ["to", "2026-08-31"]]
_write_snap("FA", "/api/rest/v1/productionOrder/search", P,
            [_po("a", "2026-07-03", "L1", 100, 90), _po("b", "2026-07-30", "L2", 50, 40),
             _po("c", "2026-08-02", "L1", 80, 60), _po("d", "2026-09-01", "L1", 999, 999),
             _po("a", "2026-07-03", "L1", 100, 90)])          # trung pk -> bo
_write_snap("FB", "/api/rest/v1/productionOrder/search", P, [_po("z", "2026-08-05", "Q9", 7, 5)])
_snap_old = exp.SNAP_DIR
exp.SNAP_DIR = os.path.join(TMP, "snap")
exp._INDEX.clear()
pm = exp.prod_by_month("FA", "2026-07-01", "2026-08-31")
check("prod_by_month tach dung hai thang tu planDate", sorted(pm) == ["2026-07", "2026-08"])
check("prod_by_month T7 = 90+40 (bo dong trung pk)", pm.get("2026-07", {}).get("actual") == 130.0)
check("prod_by_month T8 = 60, bo dong ngoai ky", pm.get("2026-08", {}).get("actual") == 60.0)
check("prod_by_month chenh lech T8-T7 = -70", pm["2026-08"]["actual"] - pm["2026-07"]["actual"] == -70.0)
check("prod_by_month ke hoach", pm["2026-07"]["plan"] == 150.0 and pm["2026-08"]["plan"] == 80.0)
check("prod_by_month khop prod_total", sum(g["actual"] for g in pm.values())
      == exp.prod_total("FA", "2026-07-01", "2026-08-31")["_total"]["actual"])
check("prod_by_month goi qua compute", exp.compute("prod_by_month", "FA",
                                                   {"d_from": "2026-07-01", "d_to": "2026-08-31"}) == pm)
check("prod_by_month khong co ban ghi -> rong", exp.prod_by_month("FA", "2026-06-01", "2026-06-30") == {})

# Checker.numbers: key month + factory override (chuoi TMS hoi DJVN)
ck = run_eval.Checker({"factory": "FA"}, resp(rows=[{"month": "2026-07", "totalActualQty": 130},
                                                     {"month": "2026-08", "totalActualQty": 60}]))
spec = {"fn": "prod_by_month", "args": {"d_from": "2026-07-01", "d_to": "2026-08-31"}, "key_col": "month",
        "map": {"actual": "totalActualQty"}, "tolerance": 1}
check("numbers theo thang dung -> dat", ck.numbers(spec) == [])
ck2 = run_eval.Checker({"factory": "FA"}, resp(rows=[{"month": "2026-07", "totalActualQty": 130},
                                                      {"month": "2026-08", "totalActualQty": 100}]))
check("numbers theo thang sai T8 -> sai", ck2.numbers(spec) != [])
ckf = run_eval.Checker({"factory": "FA"}, resp(rows=[{"lineCode": "Q9", "totalActualQty": 5}]))
spf = {"fn": "prod_by_line", "args": {"d_from": "2026-07-01", "d_to": "2026-08-31"}, "key_col": "lineCode",
       "map": {"actual": "totalActualQty"}}
check("numbers.factory = FB -> dap an cua FB (dat)", ckf.numbers(dict(spf, factory="FB")) == [])
check("khong co numbers.factory -> dap an cua nha may chuoi FA (sai)", ckf.numbers(spf) != [])


# ---------------------------------------------------------------- 8. vong 1: loi cham tester tim thay
def _loss(pk, eq, name, secs=None, mins=None):
    r = {"factoryPk": pk, "lossDate": "2026-08-03", "equipmentID": {"code": eq, "name": name}}
    if secs is not None:
        r["lossTime"] = secs
    if mins is not None:
        r["lossMinutes"] = mins
    return r


P8 = [["from", "2026-08-01"], ["to", "2026-08-31"]]
_write_snap("FC", "/api/rest/v1/loss-time/machine/search-v2", P8,
            [_loss("1", "E1", "STA01-040", secs=3600), _loss("2", "E1", "STA01-040", secs=1800),
             _loss("3", "E2", "STA01-040", secs=600), _loss("4", "E3", "CAS01-020", mins=5)])
FC_PO = ([dict(_po("p1", "2026-07-02", "CA01", 100, 90), line={"code": "CA01", "name": "CASE ASS'Y - A"}),
             dict(_po("p2", "2026-07-02", "PR01", 100, 30), line={"code": "PR01", "name": "PRESS-Line A"}),
             dict(_po("p3", "2026-07-02", "BA00", 100, 95), line={"code": "BA00", "name": "BASE"}),
             dict(_po("p4", "2026-08-02", "CA01", 100, 80), line={"code": "CA01", "name": "CASE ASS'Y - A"}),
             dict(_po("p5", "2026-08-02", "PR01", 100, 20), line={"code": "PR01", "name": "PRESS-Line A"}),
             dict(_po("p6", "2026-08-02", "BA00", 100, 15), line={"code": "BA00", "name": "BASE"}),
             dict(_po("p7", "2026-08-02", "ZZ01", 0, 0), line={"code": "ZZ01", "name": "ZETA-Line Z"})])
# MES tra theo tham so goi -> ghi cung danh sach cho ca ky gop, rieng T8, rieng T7 (_po_rows loc lai theo planDate)
for _pp in (P, P8, [["from", "2026-07-01"], ["to", "2026-07-31"]]):
    _write_snap("FC", "/api/rest/v1/productionOrder/search", _pp, FC_PO)
exp._INDEX.clear()

# 8.1 lossTime la GIAY -> phut (H04.1 truoc day can 67168, Sun dung 1119,5)
lb = exp.loss_by_machine("FC", "2026-08-01", "2026-08-31")
check("loss_by_machine: lossTime giay /60 (3600+1800 s = 90 phut)", lb["E1"]["minutes"] == 90.0)
check("loss_by_machine: 600 s = 10 phut", lb["E2"]["minutes"] == 10.0)
check("loss_by_machine: lossMinutes (khong co lossTime) giu nguyen phut", lb["E3"]["minutes"] == 5.0)
check("loss_by_machine: so lan dung", lb["E1"]["count"] == 2.0)
SPL = {"fn": "loss_by_machine", "args": {"d_from": "2026-08-01", "d_to": "2026-08-31"}, "key_col": "equipment",
       "map": {"minutes": "loss_minutes"}, "tolerance": 1}
ck = run_eval.Checker({"factory": "FC"}, resp("loss_time", rows=[{"equipment": "E1", "loss_minutes": 90},
                                                               {"equipment": "E2", "loss_minutes": 10},
                                                               {"equipment": "E3", "loss_minutes": 5}]))
check("numbers dung may theo phut cua Sun -> dat", ck.numbers(SPL) == [])
ck = run_eval.Checker({"factory": "FC"}, resp("loss_time", rows=[{"equipment": "E1", "loss_minutes": 5400},
                                                               {"equipment": "E2", "loss_minutes": 600},
                                                               {"equipment": "E3", "loss_minutes": 5}]))
check("numbers dung may tra GIAY (lech 60 lan) -> sai", ck.numbers(SPL) != [])

# 8.2 cong cac dong cung khoa (bang may x thang)
mx = [{"equipment": "E1", "month": "2026-07", "loss_minutes": 60}, {"equipment": "E1", "month": "2026-08",
                                                                    "loss_minutes": 30},
      {"equipment": "E2", "month": "2026-08", "loss_minutes": 10}, {"equipment": "E3", "month": "2026-08",
                                                                    "loss_minutes": 5}]
ck = run_eval.Checker({"factory": "FC"}, resp("loss_time", rows=mx))
check("numbers: 2 dong cung may (2 thang) cong lai = 90 -> dat", ck.numbers(SPL) == [])
ck = run_eval.Checker({"factory": "FC"}, resp("loss_time", rows=mx[1:]))
check("numbers: chi co mot thang (30) so voi ca ky 90 -> sai", ck.numbers(SPL) != [])
ckr = run_eval.Checker({"factory": "FA"}, resp(rows=[{"lineCode": "L1", "plan_attainment_percent": 90},
                                                      {"lineCode": "L1", "plan_attainment_percent": 75}]))
_e = ckr.numbers({"fn": "prod_by_line", "args": {"d_from": "2026-07-01", "d_to": "2026-08-31"},
                  "key_col": "lineCode", "map": {"achievement_pct": "plan_attainment_percent"}})
check("numbers: cot ty le trung khoa khong cong -> bao loi ro", any("ty le" in e for e in _e))

# 8.3 chi_ra_top: ma HOAC ten line, khong dat khi liet ke ca danh sach
SPT = {"fn": "prod_by_line", "args": {"d_from": "2026-08-01", "d_to": "2026-08-31"}, "metric": "achievement_pct",
       "order": "asc", "where_positive": "plan", "kind": "line"}


def _top(text, spec=SPT, rows=None):
    return run_eval.Checker({"factory": "FC"}, resp(rows=rows, text=text)).chi_ra_top(spec)


check("names: ma -> ten line tu snapshot", exp.names("FC", "line").get("PR01") == "PRESS-Line A")
check("names: ma -> ten may", exp.names("FC", "equipment").get("E3") == "CAS01-020")
check("chi_ra_top: bo line ke hoach 0 (ZZ01 0%) -> thap nhat BA00 15%", _top("BA00 thấp nhất 15%") == [])
check("chi_ra_top: goi bang ma -> dat", _top("Line BA00 đạt 15%, thấp nhất.") == [])
check("chi_ra_top: goi bang ten 'BASE' -> dat", _top("Line BASE chỉ đạt 15%.") == [])
check("chi_ra_top: ma + 1 line khac (max_others 1) -> dat", _top("BA00 15%, sau đó PRESS-Line A 20%") == [])
check("chi_ra_top: liet ke ca 3 line -> SAI (dat gia truoc day)",
      _top("CA01 80%, PRESS-Line A 20%, BA00 15%") != [])
check("chi_ra_top: chi ra sai line -> SAI", _top("PR01 thấp nhất") != [])
check("chi_ra_top: khong nhac line nao -> SAI", _top("Không có dữ liệu") != [])
SPT7 = dict(SPT, args={"d_from": "2026-07-01", "d_to": "2026-07-31"})
check("chi_ra_top: ten co gach noi U+2011 'PRESS‑Line A' -> dat (H06.3 sai gia truoc day)",
      _top("Line PRESS‑Line A đạt thấp nhất 30%", SPT7) == [])
check("chi_ra_top: ten khong phan biet hoa thuong / dau gach 'press line a' -> dat",
      _top("press line a thấp nhất", SPT7) == [])
_hit = run_eval.Checker({"factory": "FC"}, resp(text="CASE ASS’Y – A"))._mentioned("FC", "line", [])[0]
check("'CASE ASS’Y – A' (dau nhay cong, gach dai) nhan la ten CA01", _hit("CA01") and not _hit("PR01"))
_hit = run_eval.Checker({"factory": "FC"}, resp(text="PRESS-Line AB"))._mentioned("FC", "line", [])[0]
check("so theo tu: 'PRESS-Line AB' khong khop ten 'PRESS-Line A'", not _hit("PR01"))
_e = _top("CASE ASS'Y - A thấp nhất", {"kind": "line"})
check("chi_ra_top khong fn: dung 1 line -> SAI '[chua co dap an]' (B53a3 vong 2, khong DAT oan)",
      len(_e) == 1 and _e[0].startswith("[chua co dap an]") and "CA01" in _e[0])
check("chi_ra_top khong fn: ca bang 3 line -> SAI", _top("CA01, PR01, BA00", {"kind": "line"}) != [])
check("chi_ra_top khong fn: khong nhac line -> SAI", _top("OEE thấp", {"kind": "line"}) != [])

# 8.4 numbers top: 1 phai chi ra mot dong, tra lai ca bang la SAI
SP1 = dict(SPL, top=1)
full = [{"equipment": "E1", "loss_minutes": 90}, {"equipment": "E2", "loss_minutes": 10},
        {"equipment": "E3", "loss_minutes": 5}]


def _t1(text, rows):
    return run_eval.Checker({"factory": "FC"}, resp("loss_time", rows=rows, text=text)).numbers(SP1)


check("top 1: ca bang + loi van khong chi ra may -> SAI", _t1("Bảng thời gian dừng máy", full) != [])
check("top 1: ca bang + loi van liet ke moi may -> SAI", _t1("E1 90, E2 10, E3 5 phút", full) != [])
check("top 1: ca bang + loi van chi ra E1 -> dat", _t1("Máy E1 dừng nhiều nhất: 90 phút", full) == [])
check("top 1: bang mot dong dung may -> dat", _t1("Kết quả", full[:1]) == [])
check("top 1: bang mot dong sai may -> SAI", _t1("Kết quả", [{"equipment": "E2", "loss_minutes": 10}]) != [])
check("top 1: ten may dung chung 2 ma (STA01-040) khong tinh la 'may khac'",
      _t1("E1 (STA01-040) dừng 90 phút", full) == [])
SP3 = dict(SPL, top=3)
check("top 3 giu nhu cu: ca bang -> dat",
      run_eval.Checker({"factory": "FC"}, resp("loss_time", rows=full, text="bảng")).numbers(SP3) == [])

# 8.5 so_trong_tra_loi + muc giam theo line
pd = exp.prod_drop_by_line("FC", "2026-07-01", "2026-08-31")
check("prod_drop_by_line: BA00 95 -> 15 giam 80", pd["BA00"]["drop"] == 80.0)
check("prod_drop_by_line: line chi co T8 -> giam am", pd["ZZ01"]["drop"] == 0.0 and pd["CA01"]["drop"] == 10.0)
check("prod_drop_total: 215 - 115 = 100", exp.prod_drop_total("FC", "2026-07-01", "2026-08-31")["_total"]["drop"]
      == 100.0)
SPD = {"fn": "prod_drop_total", "args": {"d_from": "2026-07-01", "d_to": "2026-08-31"}, "metric": "drop",
       "tolerance": 1}


def _so(text, rows=None):
    return run_eval.Checker({"factory": "FC"}, resp(rows=rows, text=text)).so_trong_tra_loi(SPD)


check("so_trong_tra_loi: 'giảm 100 sản phẩm' -> dat", _so("Tháng 8 giảm 100 sản phẩm") == [])
check("so_trong_tra_loi: chi neu tong 330 (dat gia H03.2 truoc day) -> SAI", _so("Tổng 2 tháng: 330") != [])
check("so_trong_tra_loi: so nam trong bang (-100) -> dat", _so("xem bảng", [{"delta": -100}]) == [])
check("_text_numbers: '43.833' (vi) -> 43833", 43833.0 in run_eval._text_numbers("giảm 43.833 sp"))
check("_text_numbers: '43,833' (en) -> 43833", 43833.0 in run_eval._text_numbers("down 43,833 units"))
check("_text_numbers: '1.119,5' -> 1119.5", 1119.5 in run_eval._text_numbers("1.119,5 phút"))
check("_text_numbers: dau cach thuong khong noi hai so", 793986.0 not in run_eval._text_numbers("T7 93.986"))
SPB = {"fn": "prod_drop_by_line", "args": {"d_from": "2026-07-01", "d_to": "2026-08-31"}, "metric": "drop",
       "order": "desc", "kind": "line"}
check("chi_ra_top giam nhieu nhat: BASE -> dat", _top("Line BASE giảm mạnh nhất (80)", SPB) == [])
check("chi_ra_top giam nhieu nhat: tra lai tong (khong chi line) -> SAI", _top("Tổng giảm 100", SPB) != [])
exp.SNAP_DIR = _snap_old
exp._INDEX.clear()

# 8.6 thieu ban ghi: chi dong /api/ cua chinh luot; tach chan / phu
with open(run_eval.MISSING_LOG, "a", encoding="utf-8") as f:
    f.write("TMS GET /api/rest/v1/cu?from=2026-01-01\n")           # cua luot truoc -> khong tinh


def _scan(b):
    with open(run_eval.MISSING_LOG, "a", encoding="utf-8") as f:
        f.write("TMS GET /pools/default/buckets?skipMap=true\n")
    return resp()


def _phu(b):
    with open(run_eval.MISSING_LOG, "a", encoding="utf-8") as f:
        f.write("TMS GET /api/rest/v1/production-result/details/search?state=RUNNING\n")
    return resp()


def _chan(b):
    with open(run_eval.MISSING_LOG, "a", encoding="utf-8") as f:
        f.write("TMS POST /api/rest/v1/process-defect/search-v2?from=2026-08-01\n")
    return resp(entity="defect", rows=[])


SCRIPT.update({"q1": _scan, "q2": _phu, "q3": _chan, "q4": lambda b: resp()})
mini_m = {"id": "M", "factory": "TMS", "turns": [
    {"id": "M.%d" % i, "question": "q%d" % i, "factory": "TMS", "expect": {"entity": e}}
    for i, e in ((1, "production"), (2, "production"), (3, "production"), (4, "production"))]}
rm = run_eval.run_chain("http://gia", "k", mini_m, 5)
mt = rm["turns"]
check("may quet goi cong proxy (/pools/...) khong tinh thieu ban ghi", mt[0]["missing"] is False)
check("dong missing cu (truoc luot) khong tinh", mt[3]["missing"] is False)
check("OEE ghep them bi 599, luot van dat -> thieu PHU", mt[1]["missing"] and mt[1]["ok"]
      and not mt[1]["missing_blocking"])
check("luot sai + co thieu -> thieu CHAN", mt[2]["missing"] and mt[2]["missing_blocking"])
check("ket qua ghi duong bi thieu cua luot", mt[2]["missing_paths"]
      and "process-defect" in mt[2]["missing_paths"][0])
sm = run_eval.score_chains([rm])
check("score_chains dem chan 1 / phu 1", (sm["missing"], sm["missing_blocking"], sm["missing_minor"]) == (2, 1, 1))
check("ket qua luu raw de cham lai offline", mt[0]["raw"].get("decision", {}).get("entity") == "production")

# 8.7 khoa API: khong co mac dinh, 403 bao ro va dung ca loat
_env_key = os.environ.pop("SUN_API_KEY", None)


def _main(argv):
    sys.argv = ["run_eval.py"] + argv
    sys.stdout = io.StringIO()
    try:
        code = run_eval.main()
        txt = sys.stdout.getvalue()
    finally:
        sys.stdout = _old
        sys.argv = _argv
    return code, txt


CALLS.clear()
code, txt = _main(["--cases", YAML_H, "--only", chains[0]["id"], "--base-url", "http://gia"])
check("thieu SUN_API_KEY -> ma thoat 2, khong goi Sun", code == 2 and not CALLS)
check("thieu khoa -> in huong dan SUN_API_KEY", "SUN_API_KEY" in txt)
SCRIPT.clear()
_old_post = run_eval.httpx.post
run_eval.httpx.post = lambda *a, **k: (CALLS.append(1), _Resp({}, status=403))[1]
CALLS.clear()
code, txt = _main(["--cases", YAML_H, "--only", chains[0]["id"], "--base-url", "http://gia", "--api-key", "sai"])
check("403 -> ma thoat 2 va dung (khong chay chuoi khac)", code == 2 and len(CALLS) <= len(chains[0]["turns"]))
check("403 -> loi nhac SUN_API_KEY", "SUN_API_KEY" in txt and "403" in txt)
run_eval.httpx.post = _old_post
if _env_key is not None:
    os.environ["SUN_API_KEY"] = _env_key

# 8.8 --rescore: cham lai tu bao cao luu, khong goi Sun
rs_dir = os.path.join(TMP, "rs")
os.makedirs(rs_dir)
ch0 = chains[0]
saved = {"results": [{"id": t["id"], "question": t["question"], "ok": False, "errors": ["cu"], "seconds": 1,
                      "missing": False, "session_id": "EVH-x",
                      "raw": {"decision": {"entity": "khac"}, "planner_result": {"data": []}, "blocks": [],
                              "chat_text": "x"}} for t in ch0["turns"]]}
saved["results"][-1].pop("raw")                                      # luot thieu raw -> giu nguyen
rs_file = os.path.join(rs_dir, "eval_cu.json")
with open(rs_file, "w", encoding="utf-8") as f:
    json.dump(saved, f)
CALLS.clear()
code, txt = _main(["--cases", YAML_H, "--only", ch0["id"], "--rescore", rs_file])
check("--rescore khong goi Sun, khong can khoa", code == 0 and not CALLS)
check("--rescore in so luot co raw", "CHAM LAI offline" in txt and "%d/%d" % (len(ch0["turns"]) - 1,
                                                                              len(ch0["turns"])) in txt)
check("--rescore cham bang bo cham hien tai (loi moi, khong phai 'cu')",
      "loai du lieu" in open(sorted(os.path.join(run_eval.REPORT_DIR, f) for f in os.listdir(run_eval.REPORT_DIR)
                                    if f.endswith("_rescore.md"))[-1], encoding="utf-8").read())

# ---------------------------------------------------------------- 7. snapshot that: moi spec ra du lieu
# SUN_EVAL_SNAP_DIR (nhu test_b53e1): worktree khong co snapshot (gitignore) van chay duoc nhanh nay, chi doc
_snap7_old = exp.SNAP_DIR
exp.SNAP_DIR = os.environ.get("SUN_EVAL_SNAP_DIR") or exp.SNAP_DIR
exp._INDEX.clear()
snap_ok = all(os.path.isdir(os.path.join(exp.SNAP_DIR, f)) and os.listdir(os.path.join(exp.SNAP_DIR, f))
              for f in ("TMS", "DJVN"))
if not snap_ok:
    print("BO QUA kiem du lieu snapshot: khong co tests/eval/snapshots/TMS + DJVN (gitignore, chep tu repo chinh)")
else:
    n_spec = 0
    for c in chains:
        for t in c["turns"]:
            spec = t["expect"].get("numbers")
            if not spec:
                continue
            n_spec += 1
            fac = spec.get("factory") or c["factory"]
            want = exp.compute(spec["fn"], fac, spec.get("args") or {})
            check("%s %s/%s ra du lieu khong rong" % (t["id"], spec["fn"], fac), bool(want))
            if spec.get("key_col") is None:
                tot = want.get("_total") or {}
                check("%s tong bang co du khoa %s va khac 0" % (t["id"], list(spec["map"])),
                      all(k in tot for k in spec["map"]) and any(tot.get(k) for k in spec["map"]))
            else:
                check("%s moi dong dap an co khoa %s" % (t["id"], list(spec["map"])),
                      all(all(k in v for k in spec["map"]) for v in want.values()))
                check("%s top %s <= so dong dap an" % (t["id"], spec.get("top")),
                      int(spec.get("top") or 0) <= len(want))
    pmj = exp.prod_by_month("TMS", "2026-07-01", "2026-08-31")
    check("snapshot: prod_by_month TMS co T7, T8", sorted(pmj) == ["2026-07", "2026-08"])
    check("snapshot: tong hai thang = prod_total 07-01..08-31",
          abs(sum(g["actual"] for g in pmj.values())
              - exp.prod_total("TMS", "2026-07-01", "2026-08-31")["_total"]["actual"]) < 0.01)
    check("snapshot: T8 = prod_total thang 8 (ban ghi rieng)",
          abs(pmj["2026-08"]["actual"] - exp.prod_total("TMS", "2026-08-01", "2026-08-31")["_total"]["actual"]) < 0.01)
    print("snapshot: %d spec numbers da kiem" % n_spec)
    # vong 1: dap an dung may theo PHUT (truoc day giay), chi_ra_top / so_trong_tra_loi tinh duoc tu snapshot
    lm8 = exp.loss_by_machine("TMS", "2026-08-01", "2026-08-31")
    check("snapshot: TMS-024-0001 T8 = 1119,5 phut (khop Sun, khong phai 67168)",
          abs(lm8["TMS-024-0001"]["minutes"] - 1119.47) < 0.1)
    check("snapshot: muc giam T7->T8 = 43.833",
          exp.prod_drop_total("TMS", "2026-07-01", "2026-08-31")["_total"]["drop"] == 43833.0)
    check("snapshot: ten PR01 = PRESS-Line A", exp.names("DJVN", "line").get("PR01") == "PRESS-Line A")
    for c in chains:
        for t in c["turns"]:
            sp = t["expect"].get("chi_ra_top")
            if sp and sp.get("fn"):
                want = exp.compute(sp["fn"], sp.get("factory") or c["factory"], sp["args"])
                check("%s chi_ra_top %s co dap an va co metric %s" % (t["id"], sp["fn"], sp["metric"]),
                      bool(want) and all(sp["metric"] in v for v in want.values()))
            sp = t["expect"].get("so_trong_tra_loi")
            if sp:
                want = exp.compute(sp["fn"], sp.get("factory") or c["factory"], sp["args"])
                check("%s so_trong_tra_loi co so khac 0" % t["id"],
                      (want.get(sp.get("key", "_total")) or {}).get(sp["metric"]))
    # H06.3: Sun goi bang ten (tester do that) -> phai dat; H01.4 liet ke ca 5 line -> phai sai
    h06 = next(c for c in chains if c["id"] == "H06")["turns"][2]
    ckh = run_eval.Checker(h06, resp(text="Line PRESS‑Line A đạt thấp nhất 28,42%"))
    check("H06.3 that: 'PRESS‑Line A' -> dat", ckh.chi_ra_top(h06["expect"]["chi_ra_top"]) == [])
    h01 = next(c for c in chains if c["id"] == "H01")["turns"][3]
    ckh = run_eval.Checker(h01, resp(text="CA01 82,24% · MO01 83,41% · RA01 93,08% · BA00 99,65% · SA01 100%"))
    check("H01.4 that: liet ke ca 5 line -> sai", ckh.chi_ra_top(h01["expect"]["chi_ra_top"]) != [])

    # 9b. B53a3: ban ghi that ghi tren 113 (04/10 13:10 UTC) phai co de phat lai H12.1 / H14 ...
    import mes_recorder as mr
    _det = "/api/rest/v1/production-result/details/search"
    for fac, pk, d1, d2 in (("TMS", "FAC01-6", "2026-08-01", "2026-08-31"),
                            ("DJVN", "DJVN1-13", "2026-07-01", "2026-07-31")):
        prm = [["factoryCode", pk.split("-")[0]], ["factoryPks", pk], ["from", d1], ["to", d2],
               ["displayType", "actual"], ["finalYn", "Y"], ["reflect", "Y"], ["state", "RUNNING"],
               ["page", "0"], ["size", "500"]]
        rec = mr._load(fac, mr._key(fac, _det, prm, "GET"))
        if rec is None:
            # kho chinh chua co ban ghi B53a3 (may khac / chua chep) -> chi bao, khong tinh loi
            print("BO QUA %s details %s..%s: chua co ban ghi B53a3" % (fac, d1, d2))
            continue
        check("ban ghi %s details %s..%s status 200, co du lieu" % (fac, d1, d2),
              rec["status"] == 200 and len(rec["body"]) > 1000)
    hc = {c["id"]: c for c in chains}
    # ... va cham dung nhu tester do: H14.2 Sun tra ca bang 3 may -> SAI; chi ra may dau bang -> dat
    lm7 = exp.loss_by_machine("DJVN", "2026-07-01", "2026-07-31")
    top7 = max(lm7, key=lambda k: lm7[k]["minutes"])
    check("snapshot: DJVN T7 may dung lau nhat = 0605GB03-085-0001 1901,7 phut (%s)" % top7,
          top7 == "0605GB03-085-0001" and abs(lm7[top7]["minutes"] - 1901.7) < 0.1)
    h142 = hc["H14"]["turns"][1]
    bang = [{"equipment": k, "loss_minutes": round(lm7[k]["minutes"], 1)}
            for k in sorted(lm7, key=lambda k: -lm7[k]["minutes"])[:3]]
    ck = run_eval.Checker(h142, resp("loss_time", rows=bang, text="Bảng thời gian dừng máy"))
    check("H14.2 that: tra ca bang 3 may -> SAI", ck.numbers(h142["expect"]["numbers"]) != [])
    ck = run_eval.Checker(h142, resp("loss_time", rows=bang[:1], text="Máy dừng lâu nhất"))
    check("H14.2: bang mot dong dung may -> dat", ck.numbers(h142["expect"]["numbers"]) == [])
    # H12.2: B53e1 da co dap an OEE doc lap (oee_by_line) -> cham dung/sai that, khong con nhanh "[chua co dap an]"
    h122 = hc["H12"]["turns"][1]
    s122 = h122["expect"].get("chi_ra_top") or {}
    check("H12.2 kiem chi_ra_top oee_by_line, oee tang dan, kind line (%s)" % s122,
          s122.get("fn") == "oee_by_line" and s122.get("metric") == "oee" and s122.get("order") == "asc"
          and s122.get("kind") == "line")
    oe8 = {k: v for k, v in exp.oee_by_line("TMS", "2026-08-01", "2026-08-31").items()
           if k != "_total" and v.get("oee")}
    low8 = min(oe8, key=lambda k: oe8[k]["oee"]) if oe8 else None
    check("snapshot: TMS T8 OEE thap nhat = CA01 74,74 %% (%s)" % low8,
          low8 == "CA01" and round(oe8[low8]["oee"], 2) == 74.74)
    ck = run_eval.Checker(h122, resp("oee", text="BA00 · CA01 · MO01 · RA01 · SA01"))
    check("H12.2 that: liet ke 5 line -> SAI", ck.chi_ra_top(s122) != [])
    ck = run_eval.Checker(h122, resp("oee", text="Line %s có OEE thấp nhất" % low8))
    check("H12.2: chi ra dung line thap nhat -> dat", ck.chi_ra_top(s122) == [])
    _khac = sorted(k for k in oe8 if k != low8)[:1]
    check("H12.2: co line khac de thu chi sai", bool(_khac))
    if _khac:
        ck = run_eval.Checker(h122, resp("oee", text="Line %s có OEE thấp nhất" % _khac[0]))
        _e = ck.chi_ra_top(s122)
        check("H12.2: chi ra sai line -> SAI 'khong chi ra %s' (%s)" % (low8, _e),
              any(e.startswith("khong chi ra %s" % low8) for e in _e))
    # H11.4 doi chieu san luong T8: bang dung dap an -> dat, lech 10% -> SAI
    h114 = hc["H11"]["turns"][3]
    pl8 = exp.prod_by_line("TMS", "2026-08-01", "2026-08-31")
    ok_rows = [{"lineCode": k, "totalPlanQty": v["plan"], "totalActualQty": v["actual"]} for k, v in pl8.items()
               if k != "_total"]
    ck = run_eval.Checker(h114, resp(rows=ok_rows))
    check("H11.4: bang san luong T8 dung -> dat", ck.numbers(h114["expect"]["numbers"]) == [])
    bad = [dict(r, totalActualQty=r["totalActualQty"] * 1.1 + 100) for r in ok_rows]
    ck = run_eval.Checker(h114, resp(rows=bad))
    check("H11.4: san luong lech -> SAI", ck.numbers(h114["expect"]["numbers"]) != [])
exp.SNAP_DIR = _snap7_old
exp._INDEX.clear()

# ---------------------------------------------------------------- 9. B53a3: ghi tren 113 khong can SSH
import mes_recorder as mr  # noqa: E402
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402
import threading  # noqa: E402

_src = open(os.path.join(EVAL_DIR, "record_and_eval.py"), encoding="utf-8").read()
check("record_and_eval khong import ssh_forward o dau file (113 khong can paramiko)",
      "import mes_recorder, ssh_forward" not in _src
      and "mes_recorder.chon_upstream()" in _src)
check("paramiko chi trong requirements-dev.txt",
      "paramiko" in open(os.path.join(BACKEND, "requirements-dev.txt"), encoding="utf-8").read()
      and "paramiko" not in open(os.path.join(BACKEND, "requirements.txt"), encoding="utf-8").read())

# chon_upstream: 127.0.0.1 khong voi toi, 172.17.0.1 voi toi -> doi FACTORIES, khong SSH
_fac_old, _r_old = dict(mr.FACTORIES), mr._reachable
_env_old = os.environ.pop("SUN_MES_HOST", None)
mr._reachable = lambda h, p, timeout=3.0: h == "172.17.0.1"
check("chon_upstream: thay 172.17.0.1 -> True", mr.chon_upstream() is True)
check("chon_upstream: FACTORIES tro 172.17.0.1:19083/19084",
      mr.FACTORIES[8091][1] == "http://172.17.0.1:19083" and mr.FACTORIES[8092][1] == "http://172.17.0.1:19084")
mr._reachable = lambda h, p, timeout=3.0: False
check("chon_upstream: khong host nao -> False (may dev dung ssh_forward)", mr.chon_upstream() is False)
os.environ["SUN_MES_HOST"] = "10.9.9.9"
mr._reachable = lambda h, p, timeout=3.0: h == "172.17.0.1"
check("chon_upstream: SUN_MES_HOST dat tay -> chi thu host do", mr.chon_upstream() is False)
mr.FACTORIES.clear()
mr.FACTORIES.update(_fac_old)
mr._reachable = _r_old
os.environ.pop("SUN_MES_HOST", None)
if _env_old is not None:
    os.environ["SUN_MES_HOST"] = _env_old

# proxy ghi: chi chuyen /api/ sang MES, dung o tran luot ghi
_hits = []


class _Up(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        _hits.append(self.path)
        b = b'{"content": []}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


_up = ThreadingHTTPServer(("127.0.0.1", 0), _Up)
threading.Thread(target=_up.serve_forever, daemon=True).start()
_snap_mr, _max_old = mr.SNAP_DIR, mr.GHI_TOI_DA
mr.SNAP_DIR = os.path.join(TMP, "snap_mr")
mr.GHI_TOI_DA = 2
mr._DA_GHI["n"] = 0
_px = mr.serve(0, "TMS", "http://127.0.0.1:%d" % _up.server_address[1], "record", bind="127.0.0.1")
_pu = "http://127.0.0.1:%d" % _px.server_address[1]
r1 = httpx.get(_pu + "/pools/default/buckets", timeout=10)
check("proxy ghi: duong ngoai /api/ -> 599, khong goi MES", r1.status_code == 599 and _hits == [])
r2 = httpx.get(_pu + "/api/rest/v1/a?x=1", timeout=10)
r3 = httpx.get(_pu + "/api/rest/v1/a?x=1", timeout=10)
check("proxy ghi: /api/ -> goi MES 1 lan, lan 2 lay ban ghi", r2.status_code == 200 and r3.status_code == 200
      and len(_hits) == 1)
r4 = httpx.get(_pu + "/api/rest/v1/b", timeout=10)
r5 = httpx.get(_pu + "/api/rest/v1/c", timeout=10)
check("proxy ghi: tran 2 luot -> luot 3 bi chan (599), MES chi nhan 2",
      r4.status_code == 200 and r5.status_code == 599 and len(_hits) == 2)
_px.shutdown()
_up.shutdown()
mr.SNAP_DIR, mr.GHI_TOI_DA = _snap_mr, _max_old


# ---------------------------------------------------------------- 10. B53a tester vong 1: them ca co tinh lam hong (giu so ca 9.x)
# 9.1 nha may la (khong phai TMS/DJVN) -> khong vo, tra rong thay vi nem loi
check("names: nha may la -> rong (khong vo)", exp.names("XYZ-NHAMAY-LA", "line") == {})
check("prod_drop_by_line: nha may la -> rong", exp.prod_drop_by_line("XYZ-NHAMAY-LA", "2026-07-01", "2026-08-31") == {})
_ck_la = run_eval.Checker({"factory": "XYZ-NHAMAY-LA"}, resp(text="khong co du lieu"))
check("chi_ra_top nha may la, khong fn -> SAI ro rang (khong crash)",
      _ck_la.chi_ra_top({"kind": "line"}) != [])

# 9.2 van ban tieng Han / tieng Anh khong trung ma/ten nao -> bao SAI ro, khong nham la dat
exp.SNAP_DIR = os.path.join(TMP, "snap")  # khop thu muc _write_snap dung (TMP/snap/<fac>)
_write_snap("FKR", "/api/rest/v1/productionOrder/search", [["from", "2026-08-01"], ["to", "2026-08-31"]],
            [_po("a", "2026-08-02", "L1", 100, 50)])
exp._INDEX.clear()
spec_kr = {"fn": "prod_by_line", "args": {"d_from": "2026-08-01", "d_to": "2026-08-31"}, "metric": "actual",
           "order": "desc", "kind": "line"}
ck_kr = run_eval.Checker({"factory": "FKR"}, resp(text="데이터가 없습니다 (Korean: no data)"))
check("chi_ra_top: van ban Han khong nhac line nao -> SAI", ck_kr.chi_ra_top(spec_kr) != [])
ck_en_wrong = run_eval.Checker({"factory": "FKR"}, resp(text="There is no line data available in English."))
check("chi_ra_top: van ban Anh khong nhac line nao -> SAI", ck_en_wrong.chi_ra_top(spec_kr) != [])

# 9.3 ranh gioi nam 31/12 -> 01/01: khoa thang van tach dung qua nam
_write_snap("FNY", "/api/rest/v1/productionOrder/search", [["from", "2025-12-01"], ["to", "2026-01-31"]],
            [_po("a", "2025-12-31", "L1", 100, 90), _po("b", "2026-01-01", "L1", 50, 10)])
exp._INDEX.clear()
pd_ny = exp.prod_drop_by_line("FNY", "2025-12-01", "2026-01-31")
check("prod_drop_by_line qua ranh gioi nam: T12 90 -> T1 10, giam 80", pd_ny["L1"]["drop"] == 80.0)
_write_snap("FNY", "/api/rest/v1/productionOrder/search", [["from", "2025-12-01"], ["to", "2025-12-31"]],
            [_po("c", "2025-12-05", "L1", 100, 90), _po("d", "2025-12-20", "L1", 50, 30)])
exp._INDEX.clear()
pd_1m = exp.prod_drop_by_line("FNY", "2025-12-01", "2025-12-31")
check("prod_drop_by_line ky gon 1 thang -> drop=0 (khong coi ca san luong la muc giam)",
      pd_1m["L1"]["drop"] == 0.0)
exp._INDEX.clear()
pm_ny = exp.prod_by_month("FNY", "2025-12-01", "2026-01-31")
check("prod_by_month qua ranh gioi nam: tach dung '2025-12' / '2026-01'", sorted(pm_ny) == ["2025-12", "2026-01"])

# 9.4 bang rong (rows=[]) voi top:1 -> phai bao SAI (thieu dong), khong duoc coi la dat
exp._INDEX.clear()
ck_rong = run_eval.Checker({"factory": "FNY"}, resp("production", rows=[], text=""))
spec_top1_rong = {"fn": "prod_by_line", "args": {"d_from": "2025-12-01", "d_to": "2026-01-31"},
                  "key_col": "lineCode", "map": {"actual": "totalActualQty"}, "top": 1}
check("numbers top:1 bang rong + loi van rong -> SAI", ck_rong.numbers(spec_top1_rong) != [])

# 9.5 so am trong cau tra loi (dau '-') van nhan dung tri tuyet doi
spec_so_ny = {"fn": "prod_drop_total", "args": {"d_from": "2025-12-01", "d_to": "2026-01-31"}, "metric": "drop",
              "tolerance": 1}
ck_neg = run_eval.Checker({"factory": "FNY"}, resp(text="sản lượng giảm -80 sản phẩm"))
check("so_trong_tra_loi: so am '-80' trong van ban van nhan dung (|drop|=80)",
      ck_neg.so_trong_tra_loi(spec_so_ny) == [])

# 9.6 cot trung ten trong map (2 khoa metric -> cung mot cot Sun): phai bao sai ro rang khi 2 gia tri dap an
# khac nhau nhung Sun chi tra 1 cot dung chung
exp._INDEX.clear()
ck_dup = run_eval.Checker({"factory": "FNY"}, resp("production", rows=[{"lineCode": "L1", "qty": 90}]))
# L1 ca ky (2025-12-01..2026-01-31, khop tham so da ghi snapshot FNY): actual = 90+10=100, plan = 100+50=150
spec_dup_col = {"fn": "prod_by_line", "args": {"d_from": "2025-12-01", "d_to": "2026-01-31"}, "key_col": "lineCode",
                "map": {"actual": "qty", "plan": "qty"}}       # 2 metric -> cung 1 cot "qty" (loi khai bao YAML)
_e_dup = ck_dup.numbers(spec_dup_col)
check("numbers: map 2 metric trung 1 cot Sun, dap an khac nhau -> bao SAI (khong im lang dat gia)",
      _e_dup != [])

# 9.7 top:1 + bang NHIEU dong CUNG khoa (vd may x thang, numbers() cong dung ve 1 may), loi van khong nhac lai
# ma/ten -> bang da chi dung 1 doi tuong nen phai DAT (giong H10.2 that); bang 2 khoa khac nhau van SAI
exp.compute = lambda fn, factory, args: {"E1": {"minutes": 90.0}, "E2": {"minutes": 10.0}}
spec_top1_multi = {"fn": "loss_by_machine", "args": {}, "key_col": "equipment", "map": {"minutes": "loss_minutes"},
                   "tolerance": 1, "top": 1}
ck_multi_same_key = run_eval.Checker({"factory": "FNY"}, resp("loss_time",
                                      rows=[{"equipment": "E1", "loss_minutes": 45},
                                            {"equipment": "E1", "loss_minutes": 45}],
                                      text="Dưới đây là bảng kết quả"))
check("numbers top:1: 2 dong CUNG khoa E1 cong dung = dap an, loi van khong nhac ma -> DAT",
      ck_multi_same_key.numbers(spec_top1_multi) == [])
ck_multi_2key = run_eval.Checker({"factory": "FNY"}, resp("loss_time",
                                  rows=[{"equipment": "E1", "loss_minutes": 90},
                                        {"equipment": "E2", "loss_minutes": 10}],
                                  text="Dưới đây là bảng kết quả"))
check("numbers top:1: bang 2 khoa khac nhau (E1, E2), loi van khong chi ra may -> SAI",
      ck_multi_2key.numbers(spec_top1_multi) != [])

# 9.8 tester vong sua reviewer — them ca co tinh lam hong nham vao _singled (one_row) va numbers()
# 9.8.1 rows rong -> van phai bao SAI (khong duoc coi la "chi ra mot doi tuong" khi khong co dong nao)
exp.compute = lambda fn, factory, args: {"E1": {"minutes": 90.0}, "E2": {"minutes": 10.0}}
exp.names = lambda factory, kind: {}
ck_98_rong = run_eval.Checker({"factory": "FNY"}, resp("loss_time", rows=[],
                               text="Duoi day la bang ket qua"))
check("9.8.1 numbers top:1 rows rong -> SAI (khong duoc dat oan)",
      ck_98_rong.numbers(spec_top1_multi) != [])

# 9.8.2 dong None lan trong bang, cac dong that deu cung khoa E1 -> _singled bo qua dong None, phai DAT
ck_98_none = run_eval.Checker({"factory": "FNY"}, resp("loss_time",
                               rows=[None, {"equipment": "E1", "loss_minutes": 45},
                                     {"equipment": "E1", "loss_minutes": 45}],
                               text="Duoi day la bang ket qua"))
_e_98_none = ck_98_none.numbers(spec_top1_multi)
check("9.8.2 dong None + bang cung khoa E1 -> DAT (cham la %s)" % _e_98_none, _e_98_none == [])
ck_98_chi_none = run_eval.Checker({"factory": "FNY"}, resp("loss_time", rows=[None],
                                   text="Duoi day la bang ket qua"))
check("9.8.2b bang chi co dong None -> SAI (khong dat oan)", ck_98_chi_none.numbers(spec_top1_multi) != [])

# 9.8.3 key_col thieu o mot dong (dong con lai khong co truong 'equipment') -> mo ho, dung la phai bao SAI
ck_98_miss = run_eval.Checker({"factory": "FNY"}, resp("loss_time",
                               rows=[{"equipment": "E1", "loss_minutes": 45}, {"loss_minutes": 45}],
                               text="Duoi day la bang ket qua"))
check("9.8.3 numbers top:1: 1 dong thieu cot equipment -> SAI (mo ho, dung hanh vi)",
      ck_98_miss.numbers(spec_top1_multi) != [])

# 9.8.4 khoa dang so (int) cho ca key_col va ten dap an -> PHAT HIEN: sorted(set(candidates) | set(names))
# trong _mentioned so sanh int voi str -> TypeError, lam vo ca bai cham (crash) thay vi tra SAI/DAT ro rang.
exp.compute = lambda fn, factory, args: {1: {"minutes": 90.0}, "E2": {"minutes": 10.0}}
ck_98_intkey = run_eval.Checker({"factory": "FNY"}, resp("loss_time",
                                 rows=[{"equipment": 1, "loss_minutes": 90}],
                                 text="Duoi day la bang ket qua"))
try:
    _e_98_intkey = ck_98_intkey.numbers(spec_top1_multi)
    _crash = None
except TypeError as exc:
    _e_98_intkey, _crash = None, exc
check("9.8.4 khoa dang so (int) tron str -> khong crash (%s)" % (_crash or _e_98_intkey), _crash is None)
exp.compute = lambda fn, factory, args: {"E1": {"minutes": 90.0}, "E2": {"minutes": 10.0}}

# 9.8.5 top la TEN thay vi MA trong bang (dung hanh vi: khong duoc tinh la "da chi ra", van phai SAI)
exp.names = lambda factory, kind: {"E1": "May ep so mot"}
ck_98_name = run_eval.Checker({"factory": "FNY"}, resp("loss_time",
                               rows=[{"equipment": "May ep so mot", "loss_minutes": 90}],
                               text="Duoi day la bang ket qua"))
check("9.8.5 numbers top:1: bang ghi TEN thay ma trong cot equipment -> SAI (khong duoc coi la chi ra dung ma)",
      ck_98_name.numbers(spec_top1_multi) != [])
exp.names = lambda factory, kind: {}

# 9.9 tester vong sua reviewer — ca giu duong bien cho prod_drop_by_line (ky 1 thang = 0)
# 9.9.1 ky vat 2 thang CUNG mot nam (khong qua ranh gioi nam) -> drop PHAI tinh binh thuong, KHONG duoc ve 0
_write_snap("FMM", "/api/rest/v1/productionOrder/search", [["from", "2026-01-15"], ["to", "2026-02-10"]],
            [_po("a", "2026-01-20", "L1", 100, 80), _po("b", "2026-02-05", "L1", 50, 20)])
exp._INDEX.clear()
pd_mm = exp.prod_drop_by_line("FMM", "2026-01-15", "2026-02-10")
check("9.9.1 prod_drop_by_line 2 thang cung nam (khong qua ranh gioi nam): T1 80 -> T2 20, giam 60 (khong ve 0)",
      pd_mm["L1"]["drop"] == 60.0)

# 9.9.2 so am trong actualQty (du lieu loi / tra hang) -> van tru dung dau, khong lay tri tuyet doi nham
_write_snap("FNEG", "/api/rest/v1/productionOrder/search", [["from", "2026-03-01"], ["to", "2026-04-30"]],
            [_po("a", "2026-03-10", "L1", 100, -20), _po("b", "2026-04-10", "L1", 50, 30)])
exp._INDEX.clear()
pd_neg = exp.prod_drop_by_line("FNEG", "2026-03-01", "2026-04-30")
check("9.9.2 prod_drop_by_line actualQty am: first=-20, last=30, drop=-50 (dung dau, khong crash)",
      pd_neg["L1"]["drop"] == -50.0)

# 9.9.3 nha may la (khong co snapshot nao) -> tra bang rong, khong crash
exp._INDEX.clear()
pd_la = exp.prod_drop_by_line("FACKHONGTONTAI_9_9_3", "2026-01-01", "2026-02-28")
check("9.9.3 prod_drop_by_line nha may la (khong co du lieu) -> {} , khong crash", pd_la == {})

exp.SNAP_DIR = _snap_old if "_snap_old" in dir() else exp.SNAP_DIR


shutil.rmtree(TMP, ignore_errors=True)       # TMP do mkdtemp o tren tao
print("%d/%d ca dung" % (cases - fails, cases))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
