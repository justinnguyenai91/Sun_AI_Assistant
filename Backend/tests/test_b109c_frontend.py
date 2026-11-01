"""MUSE-B109C: frontend label handling (D1 fallback, D3 ko) checked from
shared sources, plus the node columnTitle suite when node is available.

Run: python3 tests/test_b109c_frontend.py (from Backend/)
No product label table is copied here: ko expectations are structural
(Hangul present, differs from en/vi, comes from the shared json bundles).
"""
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FE = os.path.join(ROOT, "..", "Frontend", "src")
FE = os.path.normpath(FE)
fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:500] if got is not None else "")


def read(rel):
    with open(os.path.join(FE, rel), encoding="utf-8") as f:
        return f.read()


def load_json(rel):
    with open(os.path.join(FE, rel), encoding="utf-8") as f:
        return json.load(f)


HANGUL = re.compile(r"[\uac00-\ud7a3]")
terms_en = load_json("i18n/terms.en.json")
terms_vi = load_json("i18n/terms.vi.json")
terms_ko = load_json("i18n/terms.ko.json")
ui_en = load_json("i18n/ui.en.json")
ui_vi = load_json("i18n/ui.vi.json")
ui_ko = load_json("i18n/ui.ko.json")

# D3 shared source: ko bundles cover the keys the three functions need.
for key in ("date", "week", "month", "quarter", "year", "lineName", "productionStatus",
            "processType", "plannedQty", "actualQty"):
    check("D3 terms.ko has %s in Hangul" % key,
          bool(terms_ko.get(key)) and bool(HANGUL.search(terms_ko[key]))
          and terms_ko[key] != terms_en.get(key), terms_ko.get(key))
for key in ("dataBy", "dataTable", "groupHideWarning", "confirmHideGroupBy"):
    check("D3 ui.ko has %s in Hangul" % key,
          bool(ui_ko.get(key)) and bool(HANGUL.search(ui_ko[key])), ui_ko.get(key))
    check("D3 ui en/vi keep %s" % key, bool(ui_en.get(key)) and bool(ui_vi.get(key)),
          (ui_en.get(key), ui_vi.get(key)))

# D3: no scattered frame strings in the three functions; they go via t().
i18n_src = read("utils/i18n.js")
check("D3 i18n.js knows ko bundle", "terms.ko.json" in i18n_src and "ui.ko.json" in i18n_src
      and '"ko"' in i18n_src or "'ko'" in i18n_src, i18n_src[:200])
msg_src = read("components/MessageBubble.jsx")
check("D3 getTableTitle uses dimTitle + t()",
      "dimTitle" in msg_src and 't("ui.dataBy"' in msg_src and 't("ui.dataTable"' in msg_src, msg_src[2000:2600])
check("D3 groupHideWarning uses t()",
      't("ui.groupHideWarning"' in msg_src, "groupHideWarning" in msg_src)
app_src = read("App.jsx")
check("D3 dimsToPhrase takes labels and uses dimTitle",
      "dimTitle" in app_src and "dimsToPhrase" in app_src
      and "column_labels" in app_src, "dimsToPhrase" in app_src)
check("D3 App merges derived_column_labels",
      "derived_column_labels" in app_src and "mergeColumnLabels" in app_src, app_src[:500])
title_src = read("utils/columnTitle.js")
check("D3 columnTitle exports dimTitle + mergeColumnLabels",
      "export function dimTitle" in title_src and "export function mergeColumnLabels" in title_src)
agg_src = read("utils/aggregateRows.js")
check("D1 aggregateRows exports DIM_KEYS", "export const DIM_KEYS" in agg_src)
col_src = read("utils/columnI18n.js")
check("D1 columnI18n uses terms.ko for ko", "terms.ko.json" in col_src)
chart_src = read("components/TopLinesChart.jsx")
check("D1 chart legend uses backend labels first",
      "chooseColumnTitle" in chart_src and "columnLabels" in chart_src)

# Node suite for the pure label helpers (the repo's own FE test route).
if shutil.which("node"):
    env = dict(os.environ)
    r = subprocess.run(["node", "--test", "src/utils/columnTitle.test.mjs"],
                       cwd=os.path.normpath(os.path.join(FE, "..")), capture_output=True,
                       text=True, timeout=120, env=env)
    check("FE node columnTitle suite passes", r.returncode == 0, (r.stdout[-500:], r.stderr[-500:]))
else:
    check("FE node available", False, "node not found")

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "CO LOI", fails, total))
