# -*- coding: utf-8 -*-
"""C2 (GS E64): a chart asked without a type gets `default` in the schema and
code picks the type from the data: time axis -> line, share -> pie, groups -> bar.

Class test: every metric in tools.yaml x named/unnamed type x vi/en/ko.
Rows and questions are hand-written for this test; no sentence comes from the
real chat fixture. Run: python tests/test_chart_default.py (from Backend).
Last line "DAT — 0 loi / N ca".
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import yaml  # noqa: E402

from app.planner import chart_spec as cs  # noqa: E402
from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner import ticket_args as targs  # noqa: E402
from app.planner.ticket_schema import build_ticket_schema  # noqa: E402

ERRORS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    if not ok:
        ERRORS.append(name)
        print("SAI %s %s" % (name, detail))


with open(os.path.join(BACKEND, "app", "config", "tools.yaml"), encoding="utf-8") as _fh:
    _DOC = yaml.safe_load(_fh) or {}
_METRICS = sorted({str(m) for t in (_DOC.get("tools") or []) if isinstance(t, dict)
                   for m in (t.get("metrics") or [])})
check("metrics cover every tool", len(_METRICS) >= 10, _METRICS)

_TEXT_NO_TYPE = {"vi": "vẽ biểu đồ", "en": "draw a chart", "ko": "차트 그려줘"}
_TEXT_SHARE = {"vi": "vẽ biểu đồ tỉ lệ", "en": "draw a chart of the share", "ko": "비율 차트 그려줘"}


def _is_pct_metric(metric):
    return "%" in metric or metric.endswith("_pct") or metric.endswith("percent")


for _m in _METRICS:
    _rows_date = [{"date": "2026-09-01", _m: 120}, {"date": "2026-09-02", _m: 140}]
    _rows_line = [{"lineCode": "CA01", _m: 120}, {"lineCode": "MO01", _m: 140}]
    _pct = _is_pct_metric(_m)
    for _lang, _txt in _TEXT_NO_TYPE.items():
        _spec = cs._build_chart_spec(_rows_date, _txt, ctype="default")
        check("C2 default %s %s date -> line" % (_m, _lang),
              _spec is not None and _spec["type"] == "line", _spec)
        _spec = cs._build_chart_spec(_rows_line, _txt, ctype="default")
        check("C2 default %s %s line -> %s" % (_m, _lang, "pie" if _pct else "bar"),
              _spec is not None and _spec["type"] == ("pie" if _pct else "bar"), _spec)
    if _pct:
        for _lang, _txt in _TEXT_SHARE.items():
            _spec = cs._build_chart_spec(_rows_line, _txt, ctype="default")
            check("C2 default %s %s share -> pie" % (_m, _lang),
                  _spec is not None and _spec["type"] == "pie" and _spec["value_type"] == "percent", _spec)

# A named type always wins, whatever the data shape.
_spec = cs._build_chart_spec([{"date": "2026-09-01", "actual_production_qty": 120},
                              {"date": "2026-09-02", "actual_production_qty": 140}],
                             "vẽ biểu đồ cột", ctype="bar")
check("C2 named bar wins on date rows", _spec is not None and _spec["type"] == "bar", _spec)
_spec = cs._build_chart_spec([{"lineCode": "CA01", "actual_production_qty": 120},
                              {"lineCode": "MO01", "actual_production_qty": 140}],
                             "vẽ biểu đồ đường", ctype="line")
check("C2 named line wins on line rows", _spec is not None and _spec["type"] == "line", _spec)
_spec = cs._build_chart_spec([{"lineCode": "CA01", "actual_production_qty": 120},
                              {"lineCode": "MO01", "actual_production_qty": 140}],
                             "vẽ biểu đồ tròn", ctype="pie")
check("C2 named pie wins, one series",
      _spec is not None and _spec["type"] == "pie" and len(_spec["y"]) == 1, _spec)

# No rows -> no chart, even for default.
check("C2 default without rows is None", cs._build_chart_spec([], "vẽ biểu đồ", ctype="default") is None)

# Schema: the enum offers default and the field description says when to use it.
with open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8") as _fh:
    _ONTO = yaml.safe_load(_fh) or {}
_hien_thi = ((_ONTO.get("khung") or {}).get("hien_thi") or {})
check("C2 ontology bieu_do offers default", "default" in (_hien_thi.get("bieu_do") or []), _hien_thi)
_SCHEMA = build_ticket_schema()
_bd = _SCHEMA["properties"]["hien_thi"]["properties"]["bieu_do"]
check("C2 ticket schema bieu_do offers default", "default" in (_bd.get("enum") or []), _bd.get("enum"))
check("C2 ticket schema bieu_do describes default", "default" in (_bd.get("description") or ""), _bd.get("description"))

# Display-only path: a chart asked without a type is a view of the table.
_ticket = {"loai_cau": "hoi_lai", "thieu": ["chu_de"], "hien_thi": {"bieu_do": "default"},
           "cong_cu": "", "chi_so": [], "doi_tuong": [], "tham_chieu": ""}
check("C2 display-only default is ve_ket_qua",
      ta._display_only_as_result_view(_ticket).get("loai_cau") == "ve_ket_qua")
_ctx = {"_ticket": {"hien_thi": {"bieu_do": "default"}}, "args": {}}
targs._apply_hien_thi(_ctx)
check("C2 args carry bieu_do default", _ctx["args"].get("hien_thi", {}).get("bieu_do") == "default", _ctx["args"])

n, fails = COUNT[0], len(ERRORS)
print(("DAT — 0 loi / %d ca" % n) if not fails else ("HONG — %d loi / %d ca" % (fails, n)))
sys.exit(1 if fails else 0)
