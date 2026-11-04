# -*- coding: utf-8 -*-
"""3.5 NHIEU (multi-metric) tier-2 ACCEPTANCE suite - written BEFORE the code (ATDD). The coding lane (Muse) must NOT edit it.

Contract under test (docs/phien/thiet-ke-3.5-nhieu-chi-so.md section 4, 5, 8):

    from app.planner.multi_metric import plan_metrics
    plan_metrics(frame, ontology, tools, prior_frame=None)
        -> {"runs": [{"metric", "tool", "args"}...],
            "unsupported": [{"name", "reason"}...],     # reason in {"no_tool", "not_recognized"}
            "clarify": None | <non-empty reason>}       # ask the user again; runs and unsupported are then empty

  - frame = an already-sanitised tier-1 frame (hieu_cau.kiem_khung output): frame["chi_so"] = metric keys of the closed set
    ontology.metrics, frame["chua_hieu"] = [{"nguyen_van", "loai"}], frame["thoi_gian"] / cum_ky_nguyen_van = shared period.
  - ontology = the ontology document (registry._doc); tools = tool_selector.tools() style list of {"name", "entity", ...}.
  - Metric -> tool mapping (same source the single-metric path uses): tools.yaml tool metrics lists; among tools
    whose metrics contain the key, the tool whose entity equals ontology.metrics.<key>.entity wins, else the
    first such tool in tools.yaml order. A key is "no_tool" when no tool in `tools` has the key in its metrics list.
  - One run per distinct key that has a tool, in the order the LLM gave them. A key without a tool -> unsupported (no_tool),
    never a run. A chua_hieu item with loai "chi_so" -> unsupported (not_recognized), name == its nguyen_van verbatim.
  - Limit ontology.khung.max_metrics_per_question (distinct keys): above it -> clarify. A chua_hieu item with loai "ky"
    (different periods per metric) -> clarify. No period in the frame and no prior_frame -> clarify (never "this month").
    A frame without a period but with prior_frame that has one -> inherits (no clarify).

Real ontology keys used (Backend/app/config/ontology.yaml, entity -> tools.yaml tool):
    defect_count     (ontology.yaml:799, entity defect    -> tool "loi"),
    defect_percent   (:900,              entity defect    -> tool "loi"),
    actual_production_qty (:778,         entity production-> tool "san_luong"),
    plan_qty         (:758,              entity production-> tool "san_luong"),
    oee              (:1009,             entity oee       -> tool "oee"),
    loss_minutes     (:1022,             entity loss_time -> tool "dung_may")  = "stopped machine / dung may".
  Every ontology metric has a tool in the real tools.yaml, so the "key without a tool" cases use a tools list with one tool
  removed (oee removed = OEE has no tool; dung_may removed = loss_minutes has no tool). This is the only honest way to
  get a real key without a tool and it also exercises the `tools` parameter.

MUTATIONS (run by the grader / Muse on a copy of multi_metric.py; each must turn at least one case red):
  M1 drop the "unsupported" list (always return []):
       red cases: any case whose expected unsupported is non-empty, e.g. C09 (humidity), C10 (korean unknown), C13 (no tool).
  M2 execute only runs[0] (truncate runs to one element):
       red cases: every 2+ metric case, e.g. C02 (2 metrics), C03 (3 metrics), C06 (order kept).
  M3 put a key WITHOUT a tool into runs (instead of unsupported):
       red cases: C13 (oee, tools without oee) and C14 (loss_minutes with dung_may removed) - runs would contain a tool-less key.
The harness also reports a mutation canary: it re-runs a few cases against deliberately wrong results through the same
comparer (check_wrong_is_caught) so a vacuous comparer is itself caught.

Run (from Backend): ../.venv/bin/python tests/test_multi_metric_acceptance.py   (module missing -> every case SAI, no crash)
"""
import copy
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false"})

import logging  # noqa: E402

logging.disable(logging.CRITICAL)

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:400],))


try:
    from app.planner import tool_selector as _ts  # noqa: E402
    from app.planner.domain_registry import get_registry  # noqa: E402
    ONTOLOGY = copy.deepcopy(get_registry()._doc)
    TOOLS = [dict(t) for t in _ts.tools()]
    _SETUP_ERR = None
except Exception as e:  # noqa: BLE001 - a broken environment must show up as SAI lines, not a crash
    ONTOLOGY, TOOLS, _SETUP_ERR = {}, [], repr(e)

try:
    from app.planner.multi_metric import plan_metrics  # noqa: E402
    _IMPORT_ERR = None
except Exception as e:  # noqa: BLE001 - module not written yet: every case is SAI
    plan_metrics, _IMPORT_ERR = None, repr(e)


def tools_without(*names):
    return [t for t in TOOLS if t.get("name") not in names]


def ontology_with_limit(n):
    o = copy.deepcopy(ONTOLOGY)
    o.setdefault("khung", {})["max_metrics_per_question"] = n
    return o


def period(text="hôm nay", unit="ngay", pos="nay"):
    return {"kieu": "ky_lich", "nguyen_van": text, "don_vi": unit, "vi_tri": pos}


def frame(metrics, unknown=(), thoi_gian="default", extra_unclear=()):
    """Hand-written sanitised frame. unknown = verbatim texts for chua_hieu loai chi_so; extra_unclear = (text, loai) pairs."""
    f = {"kind": "data", "chi_so": list(metrics)}
    chua = [{"nguyen_van": t, "loai": "chi_so"} for t in unknown] + [{"nguyen_van": t, "loai": l} for t, l in extra_unclear]
    if chua:
        f["chua_hieu"] = chua
    if thoi_gian == "default":
        f["thoi_gian"] = period()
        f["cum_ky_nguyen_van"] = "hôm nay"
    elif thoi_gian is not None:
        f["thoi_gian"] = thoi_gian
    return f


DEF, DEFP, ACT, PLAN, OEE, LOSS = ("defect_count", "defect_percent", "actual_production_qty", "plan_qty", "oee",
                                   "loss_minutes")
T_DEF, T_PROD, T_OEE, T_LOSS = "loi", "san_luong", "oee", "dung_may"

# prior frame of "lỗi 20/10": its period is what a bare "Dừng máy ?" inherits
PRIOR = {"kind": "data", "chi_so": [DEF], "thoi_gian": period("20/10", "ngay", "nay"), "cum_ky_nguyen_van": "20/10"}
PRIOR_NO_PERIOD = {"kind": "data", "chi_so": [DEF]}

# Each case: id, lang, note, frame, ontology, tools, prior, expected
# expected = {"runs": [(metric, tool)...], "unsup": [(name_or_None, reason)...], "clarify": False|True}
# name None = only "name is a non-empty string" is required (display name source is the design's call).
CASES = []


def case(cid, lang, note, f, runs=(), unsup=(), clarify=False, onto=None, tools=None, prior=None):
    CASES.append({"id": cid, "lang": lang, "note": note, "frame": f, "runs": list(runs), "unsup": list(unsup),
                  "clarify": clarify, "onto": onto, "tools": tools, "prior": prior})


# ---------------- 1 / 2 / 3 metrics, order kept
case("C01", "vi", "one metric -> one run", frame([DEF]), runs=[(DEF, T_DEF)])
case("C02", "vi", "two metrics: order = LLM order", frame([DEF, LOSS]), runs=[(DEF, T_DEF), (LOSS, T_LOSS)])
case("C03", "en", "three metrics, three different tools", frame([ACT, DEF, OEE]),
     runs=[(ACT, T_PROD), (DEF, T_DEF), (OEE, T_OEE)])
case("C04", "ko", "two metrics korean sentence, reversed order kept", frame([LOSS, DEF]),
     runs=[(LOSS, T_LOSS), (DEF, T_DEF)])
case("C05", "vi", "two metrics sharing one tool -> two runs (same tool, different metric)", frame([PLAN, ACT]),
     runs=[(PLAN, T_PROD), (ACT, T_PROD)])
case("C06", "en", "order is NOT alphabetical / ontology order", frame([OEE, ACT, DEFP]),
     runs=[(OEE, T_OEE), (ACT, T_PROD), (DEFP, T_DEF)])
# ---------------- duplicates
case("C07", "vi", "duplicate key collapses, first position kept", frame([DEF, LOSS, DEF]), runs=[(DEF, T_DEF), (LOSS, T_LOSS)])
case("C08", "en", "same key three times -> one run", frame([OEE, OEE, OEE]), runs=[(OEE, T_OEE)])
# ---------------- chua_hieu loai chi_so -> unsupported not_recognized, name = verbatim
case("C09", "vi", "humidity (vi) next to a known metric", frame([DEF], unknown=["độ ẩm"]),
     runs=[(DEF, T_DEF)], unsup=[("độ ẩm", "not_recognized")])
case("C10", "ko", "korean unknown term", frame([DEF], unknown=["온습도"]),
     runs=[(DEF, T_DEF)], unsup=[("온습도", "not_recognized")])
case("C11", "en", "english unknown term", frame([DEF], unknown=["humidity"]),
     runs=[(DEF, T_DEF)], unsup=[("humidity", "not_recognized")])
case("C12", "vi", "unknown only: no run at all, still named (nothing silently dropped)", frame([], unknown=["nhiệt độ lò"]),
     runs=[], unsup=[("nhiệt độ lò", "not_recognized")])
# ---------------- real key but no tool
case("C13", "en", "oee has no tool in this tools list -> unsupported no_tool, not a run", frame([DEF, OEE]),
     runs=[(DEF, T_DEF)], unsup=[(None, "no_tool")], tools=tools_without("oee"))
case("C14", "vi", "loss_minutes has no tool (dung_may removed)", frame([LOSS, ACT]),
     runs=[(ACT, T_PROD)], unsup=[(None, "no_tool")], tools=tools_without("dung_may"))
case("C15", "ko", "two keys without tools, order kept, no run", frame([OEE, LOSS]),
     runs=[], unsup=[(None, "no_tool"), (None, "no_tool")], tools=tools_without("oee", "dung_may"))
case("C16", "vi", "mix: tool key, no-tool key, unknown text, in that order",
     frame([DEF, OEE], unknown=["độ ẩm"]),
     runs=[(DEF, T_DEF)], unsup=[(None, "no_tool"), ("độ ẩm", "not_recognized")], tools=tools_without("oee"))
case("C17", "ko", "korean + unknown + two tools", frame([DEF, LOSS], unknown=["온습도"]),
     runs=[(DEF, T_DEF), (LOSS, T_LOSS)], unsup=[("온습도", "not_recognized")])
case("C18", "en", "two unknown terms keep their given order", frame([ACT], unknown=["humidity", "oven temperature"]),
     runs=[(ACT, T_PROD)], unsup=[("humidity", "not_recognized"), ("oven temperature", "not_recognized")])
case("C19", "vi", "duplicate unknown text appears once", frame([DEF], unknown=["độ ẩm", "độ ẩm"]),
     runs=[(DEF, T_DEF)], unsup=[("độ ẩm", "not_recognized")])
case("C20", "vi", "unknown that merely LOOKS like a key name is still free text (not a lookup by name)",
     frame([DEF], unknown=["oee_x"]), runs=[(DEF, T_DEF)], unsup=[("oee_x", "not_recognized")])
# ---------------- chua_hieu of other kinds is not a metric -> not listed as unsupported
case("C21", "vi", "chua_hieu doi_tuong is not an unsupported METRIC", frame([DEF], extra_unclear=[("EOLE", "doi_tuong")]),
     runs=[(DEF, T_DEF)])
case("C22", "en", "chua_hieu khac / pham_vi are not metrics either",
     frame([DEF, LOSS], extra_unclear=[("whatever", "khac"), ("night", "pham_vi")]),
     runs=[(DEF, T_DEF), (LOSS, T_LOSS)])
# ---------------- limit max_metrics_per_question -> ask again (never cut silently)
case("C23", "vi", "4 distinct > limit 3 -> clarify", frame([DEF, LOSS, ACT, OEE]), clarify=True, onto=ontology_with_limit(3))
case("C24", "en", "exactly the limit passes", frame([DEF, LOSS, ACT]), onto=ontology_with_limit(3),
     runs=[(DEF, T_DEF), (LOSS, T_LOSS), (ACT, T_PROD)])
case("C25", "ko", "duplicates are not counted twice toward the limit", frame([DEF, DEF, DEF, LOSS]), onto=ontology_with_limit(3),
     runs=[(DEF, T_DEF), (LOSS, T_LOSS)])
case("C26", "vi", "limit 2 with 3 distinct -> clarify (limit comes from ontology, not a constant)",
     frame([DEF, LOSS, OEE]), clarify=True, onto=ontology_with_limit(2))
case("C27", "en", "limit 5 with the same 3 distinct -> runs (same frame, other ontology value)", frame([DEF, LOSS, OEE]),
     onto=ontology_with_limit(5), runs=[(DEF, T_DEF), (LOSS, T_LOSS), (OEE, T_OEE)])
# ---------------- different periods per metric -> ask again
case("C28", "vi", "'loi hom nay va dung may tuan truoc': LLM marks the second period as chua_hieu ky -> clarify",
     frame([DEF, LOSS], extra_unclear=[("tuần trước", "ky")]), clarify=True)
case("C29", "en", "english, different periods", frame([DEF, OEE], extra_unclear=[("last week", "ky")]), clarify=True)
case("C30", "ko", "korean, different periods", frame([DEF, LOSS], extra_unclear=[("지난주", "ky")]), clarify=True)
# ---------------- period inheritance
case("C31", "vi", "'Dung may ?' after the 20/10 defect turn: no period, prior has one -> inherits (no clarify)",
     frame([LOSS], thoi_gian=None), runs=[(LOSS, T_LOSS)], prior=PRIOR)
case("C32", "vi", "same bare question, NO prior frame -> ask (rule 6; never 'this month')", frame([LOSS], thoi_gian=None),
     clarify=True)
case("C33", "en", "bare question, prior frame also has no period -> ask", frame([LOSS], thoi_gian=None), clarify=True,
     prior=PRIOR_NO_PERIOD)
case("C34", "ko", "kieu khong_co (no period phrase) + prior with period -> inherits",
     frame([LOSS, DEF], thoi_gian={"kieu": "khong_co"}), runs=[(LOSS, T_LOSS), (DEF, T_DEF)], prior=PRIOR)
case("C35", "en", "own period present: prior is ignored (no clarify, own period kept)", frame([DEF]),
     runs=[(DEF, T_DEF)], prior=PRIOR)
# ---------------- empty
case("C36", "vi", "no metric and nothing unknown: nothing to plan, no invented run", frame([]), runs=[])


def _norm_runs(res):
    return [(r.get("metric"), r.get("tool")) for r in (res.get("runs") or [])]


def compare(c, res):
    """-> list of mismatch strings (empty = same). Pure, so the canary can reuse it."""
    bad = []
    if not isinstance(res, dict):
        return ["result is not a dict: %r" % (res,)]
    if c["clarify"]:
        if not res.get("clarify"):
            bad.append("expected clarify, got %r" % (res.get("clarify"),))
        if res.get("runs"):
            bad.append("clarify must come with no runs: %r" % (res.get("runs"),))
        return bad
    if res.get("clarify"):
        bad.append("unexpected clarify %r" % (res.get("clarify"),))
    if _norm_runs(res) != c["runs"]:
        bad.append("runs %r != %r" % (_norm_runs(res), c["runs"]))
    un = res.get("unsupported") or []
    if len(un) != len(c["unsup"]):
        bad.append("unsupported count %d != %d: %r" % (len(un), len(c["unsup"]), un))
    else:
        for got, (name, reason) in zip(un, c["unsup"]):
            if got.get("reason") != reason:
                bad.append("reason %r != %r" % (got.get("reason"), reason))
            if name is None:
                if not (isinstance(got.get("name"), str) and got["name"].strip()):
                    bad.append("name missing: %r" % (got,))
            elif got.get("name") != name:
                bad.append("name %r != %r (must be the user's verbatim text)" % (got.get("name"), name))
    # a no_tool / unknown key must never be a run (guards mutation M3 even if counts match by accident)
    return bad


def run_case(c):
    onto = c["onto"] if c["onto"] is not None else ONTOLOGY
    tools = c["tools"] if c["tools"] is not None else TOOLS
    f = copy.deepcopy(c["frame"])
    if c["prior"] is not None:
        return plan_metrics(f, onto, tools, prior_frame=copy.deepcopy(c["prior"]))
    return plan_metrics(f, onto, tools)


check("setup: ontology and tools loaded", _SETUP_ERR is None and ONTOLOGY.get("metrics") and TOOLS, _SETUP_ERR)
check("module app.planner.multi_metric importable", plan_metrics is not None, _IMPORT_ERR)

for c in CASES:
    name = "%s %s %s" % (c["id"], c["lang"], c["note"])
    if plan_metrics is None:
        check(name, False, "import failed: %s" % _IMPORT_ERR)
        continue
    try:
        res = run_case(c)
    except Exception as e:  # noqa: BLE001 - one crashing case must not hide the others
        check(name, False, "raised %r" % (e,))
        continue
    bad = compare(c, res)
    check(name, not bad, "; ".join(bad))
    if not c["clarify"] and isinstance(res, dict):
        # keys without a tool / unknown texts are never runs
        run_keys = {r.get("metric") for r in (res.get("runs") or [])}
        tool_names = {t.get("name") for t in (c["tools"] if c["tools"] is not None else TOOLS)}
        check(name + " [every run has a tool that exists]",
              all(r.get("tool") in tool_names for r in (res.get("runs") or [])), res.get("runs"))
        check(name + " [no key duplicated in runs]", len(run_keys) == len(res.get("runs") or []), res.get("runs"))


def check_wrong_is_caught():
    """Canary: the comparer itself must reject the three mutations on a real expected case (a vacuous comparer would pass)."""
    by_id = {c["id"]: c for c in CASES}
    good_unsup = {"runs": [{"metric": DEF, "tool": T_DEF, "args": {}}],
                  "unsupported": [{"name": "độ ẩm", "reason": "not_recognized"}], "clarify": None}
    check("canary: correct result accepted (C09)", not compare(by_id["C09"], good_unsup))
    m1 = dict(good_unsup, unsupported=[])
    check("canary M1 (unsupported dropped) rejected", bool(compare(by_id["C09"], m1)))
    c03 = by_id["C03"]
    full = {"runs": [{"metric": m, "tool": t, "args": {}} for m, t in c03["runs"]], "unsupported": [], "clarify": None}
    check("canary: correct result accepted (C03)", not compare(c03, full))
    m2 = dict(full, runs=full["runs"][:1])
    check("canary M2 (only runs[0]) rejected", bool(compare(c03, m2)))
    c13 = by_id["C13"]
    ok13 = {"runs": [{"metric": DEF, "tool": T_DEF, "args": {}}], "unsupported": [{"name": "OEE", "reason": "no_tool"}],
            "clarify": None}
    check("canary: correct result accepted (C13)", not compare(c13, ok13))
    m3 = {"runs": ok13["runs"] + [{"metric": OEE, "tool": None, "args": {}}], "unsupported": ok13["unsupported"],
          "clarify": None}
    check("canary M3 (tool-less key in runs) rejected", bool(compare(c13, m3)))


def check_corpus():
    """tests/du_lieu/cau_nhieu_chi_so.yaml (real-LLM eval corpus) is well-formed: size, languages, keys, verbatim names."""
    import yaml
    path = os.path.join(HERE, "du_lieu", "cau_nhieu_chi_so.yaml")
    try:
        rows = yaml.safe_load(open(path, encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        check("corpus loads", False, e)
        return
    check("corpus has at least 60 sentences", isinstance(rows, list) and len(rows) >= 60, len(rows or []))
    keys = set((ONTOLOGY.get("metrics") or {}))
    for lang in ("vi", "en", "ko"):
        check("corpus has at least 15 %s sentences" % lang, sum(1 for r in rows if r.get("lang") == lang) >= 15)
    check("corpus sentences are unique", len({r["cau"] for r in rows}) == len(rows))
    for r in rows:
        cau = r["cau"]
        check("corpus %r: chi_so keys exist in ontology.metrics" % cau, all(k in keys for k in r["chi_so"]), r["chi_so"])
        check("corpus %r: chua_hieu names are verbatim substrings" % cau, all(n in cau for n in r["chua_hieu"]), r["chua_hieu"])
        check("corpus %r: ky is verbatim or null" % cau, r["ky"] is None or r["ky"] in cau, r["ky"])
        check("corpus %r: hoi_lai valid" % cau, r.get("hoi_lai") in (None, "ky_khac_nhau", "thieu_ky"), r.get("hoi_lai"))
        check("corpus %r: thieu_ky iff ky is null" % cau, (r.get("hoi_lai") == "thieu_ky") == (r["ky"] is None))


check_wrong_is_caught()
check_corpus()
check("at least 30 hand-written cases", len(CASES) >= 30, len(CASES))
check("languages vi/en/ko all present", {c["lang"] for c in CASES} == {"vi", "en", "ko"})

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
