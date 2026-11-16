# -*- coding: utf-8 -*-
"""MUSE-N9-REG: domain_registry cold start and matching equivalence.

(a) Cold start in a fresh subprocess -- get_registry() plus the first
    nhieu_line.tim_cac_line call -- measured INTERLEAVED against the
    prod reference tree in the same run (A,B,A,B,... >= 3 runs each side,
    fresh subprocess each time, same python), median per side. PASS when
    median_test <= 1.15 x median_ref. The ref tree comes from env
    N9_REF_COMMIT, else the newest deploy-* tag (prod), taken with
    git archive into a temp dir (no .env / groq_keys are read or copied).
    When no ref tree can be obtained, the test prints
    'N9 KHONG CO MOC PROD' and falls back to the absolute 0.8 s limit
    (no automatic pass). This is the cost that used to make every B65-5
    probe subprocess pay ~3.5 s of pure start-up.
(b) Synonym matching must be IDENTICAL to the root implementation
    (sun/job 6ef9083c): every synonym in ontology.yaml is replayed in
    boundary contexts (Hangul/Latin/digit edges, excluded_before stems,
    subject_gate subjects, upper-case forms) and the finditer spans per
    matcher plus the public API results are compared with the fixture
    recorded from the root code in fixtures/n9_registry_cold_fixture.json.
(c) Mutation sensitivity: if _compile_synonyms is slowed down by
    recompiling every pattern in a loop, the (a) measurement must blow
    past the (a) threshold -- 1.15 x the prod ref median when a ref
    tree is available, else 0.8 s -- i.e. the gate in (a) really catches
    a slow registry build.

Pure Python, offline. Code and comments in English.
"""
import io
import json
import os
import shutil
import statistics
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)

from app.planner.domain_registry import get_registry  # noqa: E402
from app.yaml_chat import nap_chat  # noqa: E402

LIMIT_S = 0.8
RATIO_LIMIT = 1.15
REF_ENV = "N9_REF_COMMIT"
REPO_ROOT = os.path.dirname(BACKEND)
fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("  SAI:", name, str(info)[:300])


# ---------------------------------------------------------------- (a) ----
_COLD_PROGRAM = """
import sys, time
sys.path.insert(0, {backend!r})
from app.planner.domain_registry import get_registry
from app.planner import nhieu_line as nl, thuc_the as tt
CM = tt.tao_chi_muc_ma([("line", "CA01"), ("line", "RA01"), ("line", "BA01")])
t0 = time.perf_counter()
get_registry()
nl.tim_cac_line("line ZZ99 CA01", "FAC01", CM)
print("%.3f" % (time.perf_counter() - t0))
"""

_SLOW_PATCH = """
import re
import app.planner.domain_registry as _dr
_orig_compile = _dr._compile_synonyms
def _slowed(mapping):
    out = _orig_compile(mapping)
    for _m in out:
        for _i in range(150):
            re.purge()
            re.compile(_m.pattern.pattern, re.IGNORECASE)
    return out
_dr._compile_synonyms = _slowed
"""


def run_cold_once(backend=BACKEND, extra=""):
    program = _COLD_PROGRAM.format(backend=backend)
    if extra:
        lines = program.split("\n")
        # insert the patch right after the imports of domain_registry
        idx = lines.index("from app.planner.domain_registry import get_registry") + 1
        lines.insert(idx, extra)
        program = "\n".join(lines)
    env = dict(os.environ)
    env["PYTHONPATH"] = backend + os.pathsep + env.get("PYTHONPATH", "")
    out = subprocess.run(
        [sys.executable, "-c", program],
        cwd=backend, capture_output=True, text=True, timeout=300, env=env,
    )
    if out.returncode != 0:
        raise RuntimeError("cold-start subprocess failed: %s" % out.stderr[-500:])
    return float(out.stdout.strip().splitlines()[-1])


def _latest_deploy_tag():
    try:
        out = subprocess.run(
            ["git", "describe", "--tags", "--match", "deploy-*", "--abbrev=0"],
            cwd=REPO_ROOT, capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.strip() or None


def resolve_ref_tree():
    """Return (commit, backend_dir, tmpdir) for the prod ref tree.

    Ref commit: env N9_REF_COMMIT if set, else the newest deploy-* tag.
    The tree comes from `git archive <commit> Backend` into a temp dir
    (tracked files only -- no .env / groq_keys are read or copied).
    Returns (None, None, None) when no ref tree can be obtained.
    """
    commit = os.environ.get(REF_ENV) or _latest_deploy_tag()
    if not commit:
        return None, None, None
    try:
        out = subprocess.run(
            ["git", "archive", commit, "Backend"],
            cwd=REPO_ROOT, capture_output=True, timeout=300,
        )
    except (OSError, subprocess.SubprocessError):
        return None, None, None
    if out.returncode != 0 or not out.stdout:
        return None, None, None
    tmpdir = tempfile.mkdtemp(prefix="n9_ref_")
    try:
        with tarfile.open(fileobj=io.BytesIO(out.stdout), mode="r:") as tf:
            tf.extractall(tmpdir)
    except (tarfile.TarError, OSError, EOFError):
        shutil.rmtree(tmpdir, ignore_errors=True)
        return None, None, None
    ref_backend = os.path.join(tmpdir, "Backend")
    if not os.path.isfile(os.path.join(ref_backend, "app", "planner",
                                       "domain_registry.py")):
        shutil.rmtree(tmpdir, ignore_errors=True)
        return None, None, None
    return commit, ref_backend, tmpdir


def part_a():
    ref_commit, ref_backend, ref_tmp = resolve_ref_tree()
    try:
        if ref_backend is None:
            print("N9 KHONG CO MOC PROD")
            runs = [run_cold_once() for _ in range(3)]
            med = statistics.median(runs)
            print("cold runs (s):", [round(r, 3) for r in runs],
                  "median", round(med, 3))
            check("(a) cold start median <= 0.8 s (no prod ref)",
                  med <= LIMIT_S, med)
            return None
        print("N9 ref commit (prod):", ref_commit)
        test_runs, ref_runs = [], []
        for _ in range(3):
            test_runs.append(run_cold_once(BACKEND))
            ref_runs.append(run_cold_once(ref_backend))
        med_test = statistics.median(test_runs)
        med_ref = statistics.median(ref_runs)
        ratio = med_test / med_ref if med_ref else float("inf")
        print("test runs (s):", [round(r, 3) for r in test_runs],
              "median", round(med_test, 3))
        print("ref runs (s):", [round(r, 3) for r in ref_runs],
              "median", round(med_ref, 3))
        print("ratio test/ref:", round(ratio, 3))
        check("(a) cold start median <= 1.15 x prod ref median",
              med_test <= RATIO_LIMIT * med_ref, ratio)
        return med_ref
    finally:
        if ref_tmp:
            shutil.rmtree(ref_tmp, ignore_errors=True)


def part_c(ref_med=None):
    threshold = RATIO_LIMIT * ref_med if ref_med else LIMIT_S
    slowed = run_cold_once(extra=_SLOW_PATCH)
    print("slowed-by-mutation cold run (s):", round(slowed, 3),
          "threshold (s):", round(threshold, 3))
    check("(c) recompile-in-a-loop mutation breaks the gate (slowed > %.3f s)" % threshold, slowed > threshold, slowed)


# ---------------------------------------------------------------- (b) ----
# Probe enumeration walks the ontology DATA only (synonym lists, stems,
# gate subjects). Expected results come solely from the fixture recorded
# from the root implementation -- no product pattern or table is copied.
_CONTEXTS = [
    ("", ""),
    (" ", " "),
    ("x", ""),
    ("9", ""),
    ("_", ""),
    ("", "9"),
    ("", "x"),
    ("\uac00", ""),
    ("", "\uac00"),
    ("\u00ea", ""),
    ("", "\u00ea"),
]


def _load_doc():
    path = os.path.join(BACKEND, "app", "config", "ontology.yaml")
    with open(path, encoding="utf-8") as f:
        return nap_chat(f)


def _sections(doc):
    entities = doc.get("entities") or {}
    dimensions = doc.get("dimensions") or {}
    return [
        ("entity", "_entity_matchers", entities),
        ("priority", "_priority_entity_matchers",
         {k: {"canonical": (v or {}).get("canonical"), "synonyms": (v or {}).get("priority_synonyms"),
              "excluded_before": (v or {}).get("excluded_before"),
              "subject_gate": (v or {}).get("subject_gate")}
          for k, v in entities.items() if isinstance(v, dict) and v.get("priority_synonyms")}),
        ("action", "_action_matchers", doc.get("actions") or {}),
        ("dimension", "_dimension_matchers", dimensions),
        ("metric", "_metric_matchers", doc.get("metrics") or {}),
        ("dimension_ask", "_dimension_ask_matchers",
         {k: {"canonical": (v or {}).get("canonical"), "synonyms": (v or {}).get("dang_hoi")}
          for k, v in dimensions.items() if isinstance(v, dict) and v.get("dang_hoi")}),
    ]


def _clean_list(values):
    out = []
    for s in values or []:
        s = str(s or "").strip().lower()
        if s:
            out.append(s)
    return out


def build_probes(doc):
    probes = []  # (section_name, text)
    for sec_name, _attr, specs in _sections(doc):
        for _k, spec in specs.items():
            if not isinstance(spec, dict):
                continue
            if not str(spec.get("canonical") or "").strip():
                continue
            syns = _clean_list(spec.get("synonyms"))
            if not syns:
                continue
            excl = _clean_list(spec.get("excluded_before"))
            gate = spec.get("subject_gate") if isinstance(spec.get("subject_gate"), dict) else {}
            bare = str(gate.get("bare") or "").strip().lower()
            material = _clean_list(gate.get("material"))
            for s in syns:
                for pre, suf in _CONTEXTS:
                    probes.append((sec_name, pre + s + suf))
                if s.upper() != s:
                    probes.append((sec_name, " " + s.upper() + " "))
                probes.append((sec_name, s + " " + s))
                for e in excl:
                    probes.append((sec_name, e + s))
                    probes.append((sec_name, e + " " + s))
                    probes.append((sec_name, "zz " + e + " " + s))
            if bare and bare in syns:
                for m in material:
                    probes.append((sec_name, m + " " + bare))
                    probes.append((sec_name, m + bare))
                probes.append((sec_name, "\uacf5\uc7a5 " + bare))
                probes.append((sec_name, "nha may " + bare))
    return probes


def part_b():
    fixture_path = os.path.join(HERE, "fixtures", "n9_registry_cold_fixture.json")
    with open(fixture_path, encoding="utf-8") as f:
        fixture = json.load(f)
    doc = _load_doc()
    probes = build_probes(doc)
    # No early return when the probe set grows: compare every probe the
    # fixture already covers (keyed by (section, text), so a new ontology
    # entry shifting later probes does not hide the comparison), and list
    # the new probes separately instead of failing on the count alone.
    fixture_by_key = {}
    for i, (sec, text) in enumerate(zip(fixture["sections"], fixture["probes"])):
        fixture_by_key.setdefault((sec, text), fixture["results"][i])
    generated_keys = [(sec, text) for sec, text in probes]
    common = [k for k in generated_keys if k in fixture_by_key]
    new_probes = [k for k in generated_keys if k not in fixture_by_key]
    lost = [k for k in fixture_by_key if k not in set(generated_keys)]
    print("(b) generated %d probes, fixture covers %d, common %d, new %d, lost %d"
          % (len(probes), len(fixture_by_key), len(common), len(new_probes), len(lost)))
    if new_probes:
        print("(b) new probes (not in fixture):")
        for sec, text in new_probes:
            print("    new: [%s] %r" % (sec, text))
    check("(b) no fixture probe lost", not lost, "%d lost" % len(lost))
    reg = get_registry()
    attr_of = dict((name, attr) for name, attr, _specs in _sections(doc))
    mismatches = 0
    for sec_name, text in common:
        spans = {}
        for j, m in enumerate(getattr(reg, attr_of[sec_name])):
            hits = [list(h.span(1)) for h in m.pattern.finditer(text)]
            if hits:
                spans[str(j)] = hits
        api = [
            reg.canonical_entity(text),
            reg.priority_entity(text),
            reg.canonical_action(text),
            reg.parse_group_by(text),
            reg.parse_metrics(text),
            reg.parse_chieu_hoi(text),
        ]
        expected = fixture_by_key[(sec_name, text)]
        if spans != expected["spans"] or api != expected["api"]:
            mismatches += 1
            if mismatches <= 5:
                print("  SAI: (b) probe %r\n    spans got %s want %s\n    api got %s want %s"
                      % (text, spans, expected["spans"], api, expected["api"]))
    check("(b) all %d common probes identical to fixture" % len(common), mismatches == 0,
          "%d mismatches" % mismatches)


ref_med = part_a()
part_b()
part_c(ref_med)

print(("DAT — %d loi / %d ca" if not fails else "HONG — %d loi / %d ca") % (fails, total))
sys.exit(1 if fails else 0)
