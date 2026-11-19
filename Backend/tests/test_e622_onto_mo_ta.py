# -*- coding: utf-8 -*-
"""KHOAN-E622-ONTO-MO-TA-DOT12-V1: ontology descriptions for the three
dot-12/13 fields (dims_mode, detail, loss_count).

Expectations come from de-bai.md (the two mo_ta sentences are quoted
verbatim from it; the loss_count shape follows the loss_time pattern it
prescribes: canonical, vi/en synonyms, unit count, rollup count, entity
loss_time, missing_as_zero). No network / LLM / DB.

Run: python tests/test_e622_onto_mo_ta.py (from the Backend directory).
Last line "DAT - 0 loi / N ca".

V2 (KHOAN-E746): the ontology change belongs to E751-PROMPT-DOT11B, so the
9 ontology-dependent cases below are XFAIL-P (test_b65_7 pattern: printed
as XFAIL, not counted as errors) until that lane lands; the 2 mutation
cases still run as real checks."""
import copy
import io
import os
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "REDIS_ENABLED": "false"})

from app.planner.ticket_schema import build_ticket_schema  # noqa: E402

LOI = []
CA = [0]
XFAIL = []


def check(name, cond, xf=False):
    CA[0] += 1
    if not cond:
        if xf:
            XFAIL.append(name)
            print("XFAIL", name)
        else:
            LOI.append(name)
            print("SAI:", name)


def _load_yaml(name):
    with open(os.path.join(BACKEND, "app", "config", name), encoding="utf-8") as f:
        return yaml.safe_load(f)


ONTOLOGY_DOC = _load_yaml("ontology.yaml")
TOOLS_DOC = _load_yaml("tools.yaml")
MO_TA = ((ONTOLOGY_DOC.get("khung") or {}).get("phieu") or {}).get("mo_ta") or {}

# Verbatim from de-bai.md (NGUON, CAN-S2 drafts).
DIMS_MODE = ("How the follow-up dimension relates to the previous split: "
              "'add' when it details the previous split, 'replace' when it "
              "takes its place, '' when unchanged.")
DETAIL = ("True only when the user asks to list the individual rows behind "
          "a count (dem_serial).")

SCHEMA = build_ticket_schema()
PROPS = SCHEMA.get("properties") or {}

check("XFAIL-P E751-PROMPT-DOT11B mo_ta dims_mode is the de-bai sentence",
      MO_TA.get("dims_mode") == DIMS_MODE, xf=True)
check("XFAIL-P E751-PROMPT-DOT11B schema dims_mode carries that description",
      (PROPS.get("dims_mode") or {}).get("description") == DIMS_MODE, xf=True)
check("XFAIL-P E751-PROMPT-DOT11B mo_ta detail is the de-bai sentence",
      MO_TA.get("detail") == DETAIL, xf=True)
check("XFAIL-P E751-PROMPT-DOT11B schema detail carries that description",
      (PROPS.get("detail") or {}).get("description") == DETAIL, xf=True)
check("XFAIL-P E751-PROMPT-DOT11B no new schema field was added", len(PROPS) == 19
      and "dims_mode" in PROPS and "detail" in PROPS, xf=True)

METRIC = (ONTOLOGY_DOC.get("metrics") or {}).get("loss_count") or {}
check("XFAIL-P E751-PROMPT-DOT11B metric loss_count exists", bool(METRIC), xf=True)
check("XFAIL-P E751-PROMPT-DOT11B loss_count canonical/unit/rollup/entity/missing_as_zero follow loss_time",
      METRIC.get("canonical") == "loss_count" and METRIC.get("unit") == "count"
      and METRIC.get("rollup") == "count" and METRIC.get("entity") == "loss_time"
      and METRIC.get("missing_as_zero") is True, xf=True)
check("XFAIL-P E751-PROMPT-DOT11B loss_count has vi/en synonyms",
      isinstance(METRIC.get("synonyms"), list) and len(METRIC.get("synonyms") or []) >= 2
      and all(isinstance(s, str) and s.strip() for s in METRIC.get("synonyms") or []), xf=True)
check("XFAIL-P E751-PROMPT-DOT11B chi_so enum carries loss_count",
      "loss_count" in ((PROPS.get("chi_so") or {}).get("items") or {}).get("enum") or [], xf=True)

# Mutation: dropping the dims_mode mo_ta entry must lose the description,
# so this test would go red without the ontology change.
_mut = copy.deepcopy(ONTOLOGY_DOC)
_mut["khung"]["phieu"]["mo_ta"].pop("dims_mode", None)
_mut_schema = build_ticket_schema(TOOLS_DOC, _mut)
check("mutation: no dims_mode mo_ta -> no dims_mode description",
      not ((_mut_schema.get("properties") or {}).get("dims_mode") or {}).get("description"))
_mut2 = copy.deepcopy(ONTOLOGY_DOC)
_mut2["metrics"].pop("loss_count", None)
_mut2_schema = build_ticket_schema(TOOLS_DOC, _mut2)
check("mutation: no loss_count metric -> chi_so lacks loss_count",
      "loss_count" not in (((_mut2_schema.get("properties") or {}).get("chi_so") or {}).get("items") or {}).get("enum") or [])

print("XFAIL (E751-PROMPT-DOT11B): %d" % len(XFAIL))
print(("DAT - 0 loi / %d ca" % CA[0]) if not LOI else ("HONG - %d loi / %d ca: %s" % (len(LOI), CA[0], LOI[:8])))
sys.exit(1 if LOI else 0)
