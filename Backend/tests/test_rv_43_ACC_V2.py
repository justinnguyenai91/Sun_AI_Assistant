# -*- coding: utf-8 -*-
"""Cross-review probes for MUSE-43-ACC-V2 (reviewer M2, lane MUSE-R-43-ACC-V2).

Extra section-7 probes in the SAME classes the article suite covers, using
fixture names the article suite does not list. They are NOT counted as errors
of the article suite in REVIEW.md: the article brief required only the listed
additions (phan_loai groups, station/process, missing factory index), not an
exhaustive enumeration of every fixture name. Their status is:
  - RED on the pre-G1 resolver in this tree (the same status as the article
    acceptance suite itself, 50/63 red) because no section-7 resolver exists.
  - GREEN on an independent section-7 reference resolver built in /tmp during
    the review (it also passes the article acceptance suite 63/63), which
    shows the probed classes generalise and are not per-value patches.
Two probes are coverage notes, also not counted as errors (see REVIEW.md):
  - the sorted multi-factory other_factory probe uses a synthetic third
    factory, because the fixture has only two factories, so sorting is
    unobservable in the article suite itself;
  - the nhom_may / loai_may probes use frame kinds from ontology
    khung.doi_tuong_loai that the article suite's declared kind universe
    does not list.

Run (from Backend, on the article tree): python3 tests/test_rv_43_ACC_V2.py
Expectations are hand-written from tests/du_lieu/kg_gia_43.json, never
derived by calling the code under test, and no product table or regex is
copied into this file.
"""
import copy
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
import logging  # noqa: E402

logging.disable(logging.CRITICAL)

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:300],))


with open(os.path.join(HERE, "du_lieu", "kg_gia_43.json"), encoding="utf-8") as f:
    INDEXES = json.load(f)

try:
    import yaml

    from app.dw import mo_hinh_mien

    B = dict(mo_hinh_mien.nap_b())
    with open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8") as f:
        _ontology = yaml.safe_load(f)
    B["doi_tuong_loai"] = dict(_ontology["khung"]["doi_tuong_loai"])
    for _loai, _node_type in (("may", "equipment_id"), ("tram", "work_station"),
                              ("cong_doan", "process"), ("vat_tu", "material_master")):
        B["doi_tuong_loai"][_loai] = _node_type
    B_ERR = None
except Exception as e:  # noqa: BLE001
    B, B_ERR = None, "%s: %s" % (type(e).__name__, e)

try:
    from app.planner import node_resolver

    RESOLVE = node_resolver.resolve
    MOD_ERR = None
except Exception as e:  # noqa: BLE001
    RESOLVE, MOD_ERR = None, "%s: %s" % (type(e).__name__, e)


def call(items, factory, indexes):
    if RESOLVE is None:
        raise RuntimeError("app.planner.node_resolver unavailable: %s" % MOD_ERR)
    if B is None:
        raise RuntimeError("mo_hinh_mien.nap_b() failed: %s" % B_ERR)
    return RESOLVE(items, indexes, factory, B)


def entry_for(entries, text):
    for e in entries or []:
        if isinstance(e, dict) and e.get("nguyen_van") == text:
            return e
    return None


def leaf_ids(entry):
    out = set()
    for lf in (entry or {}).get("leaves") or []:
        if isinstance(lf, dict):
            out.add(lf.get("node_id"))
        elif isinstance(lf, (list, tuple)) and lf:
            out.add(lf[-1])
        else:
            out.add(lf)
    return out
# (label, text, loai, factory, node_type, node_id, code, leaf node_id set)
PROBES = [
    ("zone B -> its bin", "zone B", "khu", "FAC01", "zone", 612, "Z-B", {623}),
    ("bin B01-01 by name", "bin B01-01", "bin", "FAC01", "bin", 623, "B01-01", {623}),
    ("process C in DJVN -> its machines", "Process C", "cong_doan", "DJVN1", "process", 161, "PR-C", {351, 352}),
    ("station C1 in DJVN -> its machines", "Station C1", "tram", "DJVN1", "work_station", 251, "WS-C1", {351, 352}),
    ("solder printer resolved in DJVN", "solder printer", "may", "DJVN1", "equipment_id", 351, "SP-01", {351}),
    ("DJVN warehouse -> its bin", "DJVN Warehouse", "kho", "DJVN1", "stock", 651, "WH-DJ", {671}),
    ("shift 2 by ko alias", "2\uC870", "ca", "FAC01", "shift_info", 512, "D001002", {512}),
    ("line B by vi alias", "d\u00e2y chuy\u1ec1n B", "line", "FAC01", "line", 102, "CA02", {311, 312, 322, 333}),
    ("final tester 1 by name", "Final Tester 1", "may", "FAC01", "equipment_id", 311, "FT-01", {311}),
    ("equipment group by en alias", "air leak machines", "may", "FAC01", "equipment_group", 401, "AIR LEAK", {301, 302}),
    ("frame kind nhom_may -> equipment group", "AIR LEAK", "nhom_may", "FAC01", "equipment_group", 401, "AIR LEAK", {301, 302}),
    ("frame kind loai_may -> equipment class", "air leak tester", "loai_may", "FAC01", "equipment_code", 411, "ALT", {301, 302}),
]
for _label, _text, _loai, _fac, _ntype, _nid, _code, _leaves in PROBES:
    try:
        _r = call([{"nguyen_van": _text, "loai": _loai}], _fac, INDEXES)
        _e = entry_for(_r.get("resolved"), _text) if isinstance(_r, dict) else None
        check(_label, isinstance(_r, dict) and _e is not None and _e.get("node_type") == _ntype
              and _e.get("node_id") == _nid and _e.get("code") == _code and leaf_ids(_e) == set(_leaves), _r)
    except Exception as ex:  # noqa: BLE001
        check(_label, False, "%s: %s" % (type(ex).__name__, ex))

try:
    _idx3 = copy.deepcopy(INDEXES)
    _fac02 = copy.deepcopy(INDEXES["DJVN1"])
    _fac02["factory"] = "FAC02"
    _idx3["FAC02"] = _fac02
    _r = call([{"nguyen_van": "line C", "loai": "line"}], "FAC01", _idx3)
    _e = entry_for(_r.get("not_found"), "line C") if isinstance(_r, dict) else None
    check("sorted multi-factory other_factory for line C", isinstance(_r, dict) and _e is not None
          and _e.get("other_factory") == ["DJVN1", "FAC02"], _r)
except Exception as ex:  # noqa: BLE001
    check("sorted multi-factory other_factory for line C", False, "%s: %s" % (type(ex).__name__, ex))

print("DAT \u2014 0 loi / %d ca" % total if fails == 0 else "HONG \u2014 %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
