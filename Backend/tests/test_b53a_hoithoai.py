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
run_eval.REPORT_DIR = os.path.join(TMP, "reports")


# ---------------------------------------------------------------- 1. khung YAML
cases_h, chains = run_eval.load_suite(YAML_H)
known = {n for n in dir(run_eval.Checker) if not n.startswith("_")}
check("lop H khong co cau le (chi chuoi)", cases_h == [])
check(">= 12 chuoi (co %d)" % len(chains), len(chains) >= 12)
check("id chuoi khong trung", len({c["id"] for c in chains}) == len(chains))
for ch in chains:
    cid = ch["id"]
    check("%s >= 4 luot (co %d)" % (cid, len(ch["turns"])), len(ch["turns"]) >= 4)
    check("%s co chu de" % cid, bool(ch.get("topic")))
    check("%s co nha may" % cid, ch.get("factory") in ("TMS", "DJVN"))
    n_numbers = 0
    for t in ch["turns"]:
        tid = t["id"]
        check("%s co cau hoi" % tid, bool(str(t.get("question") or "").strip()))
        ex = t.get("expect")
        check("%s co expect" % tid, isinstance(ex, dict) and len(ex) > 0)
        for name, spec in (ex or {}).items():
            check("%s checker %s co trong Checker" % (tid, name), name in known)
            if name == "numbers":
                n_numbers += 1
                check("%s numbers.fn %s co trong expected.CALCULATORS" % (tid, spec.get("fn")),
                      spec.get("fn") in exp.CALCULATORS)
                check("%s numbers co map" % tid, isinstance(spec.get("map"), dict) and spec["map"])
                check("%s numbers co khoa key_col (null = tong bang)" % tid, "key_col" in spec)
        if t.get("context_extra") is not None:
            check("%s context_extra la dict" % tid, isinstance(t["context_extra"], dict))
    check("%s co >= 1 luot kiem so (numbers)" % cid, n_numbers >= 1)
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
                          "blocks": [], "chat_text": "x", "error": "mes_http_599"}
rc = run_eval.run_chain("http://gia", "k", mini[0], 5)
m = [t["missing"] for t in rc["turns"]]
rl = [t["rate_limited"] for t in rc["turns"]]
check("luot them dong missing.log -> thieu ban ghi", m[0] is True)
check("luot error chua 599 -> thieu ban ghi", m[3] is True)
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
sys.argv = ["run_eval.py", "--cases", YAML_H, "--only", chains[0]["id"], "--base-url", "http://gia"]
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
exp.SNAP_DIR = _snap_old
exp._INDEX.clear()

# ---------------------------------------------------------------- 7. snapshot that: moi spec ra du lieu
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

shutil.rmtree(TMP, ignore_errors=True)       # TMP do mkdtemp o tren tao
print("%d/%d ca dung" % (cases - fails, cases))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
