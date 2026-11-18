# -*- coding: utf-8 -*-
"""E312 P-DOT12 spec (GS E603, candidate prompt only): priority (1) a
follow-up changing tool keeps tham_chieu=cau_truoc, a per-dimension trigger
fills chia_theo; priority (3) P-TOPN fills sap_xep.so_luong_nguyen_van.

DOT13 (KHOAN-PROMPT-GON-DOT13-V1, E300) added dims_mode to the schema
(enum ["", "add", "replace"], 18 top-level fields) and raised the
parameters budget 3539 -> 4027; the checks in sections 1 and 4 were
updated to match. phu_dinh stays a prompt-only rule (no field): the
removed-field checks in test_e312_p_dot11_spec forbid the field name.
Neither new item has an ontology mo_ta description yet (B4 already red
on origin for thoi_gian.chot). The three fields used here already
exist in the schema.

Wired end to end through kiem_khung via ticket_adapter.to_legacy_obj:
chia_theo (equipment), tham_chieu (cau_truoc), sap_xep top-N count ("3"
reaches the tool as args top; "nhung" stays a plural span, no top).

No Groq / MES / DB. New example sentences grep to 0 in Backend/tests
and /srv/muse/cau_noi/bien_the.

Run:  python tests/test_e312_p_dot12.py   (from the Backend directory)
"""
import copy
import os
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)

from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import prompt_build as pb  # noqa: E402
from app.planner.ticket_adapter import to_legacy_obj  # noqa: E402
from app.planner.ticket_schema import (  # noqa: E402
    build_ticket_schema, describe_ticket_format, ticket_stats)

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


CTX = {"factory_code": "TMS"}
CAU = "hom nay line LX01 co bao nhieu loi"
CAU_TOP3 = "hom nay 3 tram dung may lau nhat la tram nao"
CAU_NHUNG = "nhung tram nao dung may lau nhat hom nay"
CAU_THAM = "con tram T01 thi sao"


def _ticket(**over):
    tk = {"loai_cau": "du_lieu", "cong_cu": "loi",
          "chi_so": ["defect_count"],
          "thoi_gian": {"kieu": "hom_nay", "nguyen_van": "hom nay"},
          "doi_tuong": [{"loai": "line", "nguyen_van": "LX01"}],
          "chia_theo": ["line"], "y_dinh": "theo_doi",
          "phep_tinh": {"loai": "tong", "muc_tieu_nguyen_van": ""},
          "tham_chieu": "khong", "thieu": [], "chua_hieu": []}
    tk.update(over)
    return tk


def _run(ticket, cau=CAU):
    legacy = to_legacy_obj(copy.deepcopy(ticket))
    return legacy, hc.kiem_khung(legacy, cau, dict(CTX))


# --- 1. Schema: no new field this round; the three fields exist --------
_schema = build_ticket_schema()
_props = _schema.get("properties") or {}
_pt = (_props.get("phep_tinh") or {}).get("properties") or {}
_ng = (_props.get("nguong") or {}).get("properties") or {}
check("schema has dims_mode (KHOAN-PROMPT-GON-DOT13-V1 E300)", (_props.get("dims_mode") or {}).get("enum") == ["", "add", "replace"], _props.get("dims_mode"))
check("schema phep_tinh still only loai + muc_tieu_nguyen_van",
      list(_pt) == ["loai", "muc_tieu_nguyen_van"], _pt)
check("schema nguong still only che_do + nguyen_van",
      list(_ng) == ["che_do", "nguyen_van"], _ng)
check("schema chia_theo offers equipment",
      "equipment" in ((_props.get("chia_theo") or {}).get("items") or {}).get("enum") or [], _props.get("chia_theo"))
check("schema tham_chieu enum keeps cau_truoc",
      (_props.get("tham_chieu") or {}).get("enum") == ["khong", "cau_truoc", "ket_qua_tren_man"],
      (_props.get("tham_chieu") or {}).get("enum"))
check("schema sap_xep.so_luong_nguyen_van is a string",
      ((_props.get("sap_xep") or {}).get("properties") or {}).get("so_luong_nguyen_van", {}).get("type") == "string")
_stats = ticket_stats(_schema)
check("schema chars within 3000-9000", 3000 <= _stats.get("chars", 0) <= 9000, _stats)
check("schema optional_count is 0", _stats.get("optional_count") == 0, _stats)
check("schema max_depth is 7", _stats.get("max_depth") == 7, _stats)
check("schema format description within 3000 chars", len(describe_ticket_format(_schema)) <= 3000,
      len(describe_ticket_format(_schema)))

# --- 2. Prompt: the three new rules appear exactly once ------------------
_prompt = pb.build_system_prompt()
_NEW = {
    "chia_theo": "Fill `chia_theo` with the dimension named with 'tung', 'moi', 'each' or '\ub9c8\ub2e4'.",
    "topn": "Fill `sap_xep.so_luong_nguyen_van` with the count named, or 'nhung' for several without a number.",
    "tham_chieu": "A follow-up for a different tool continues the earlier turn: set `tham_chieu` to `cau_truoc`.",
}
for _name, _s in _NEW.items():
    check("prompt has new rule %s exactly once" % _name, _prompt.count(_s) == 1, _prompt.count(_s))

# --- 3. E597 clauses kept verbatim; removed P07/P08/P09 still gone -------
_E597 = {
    "R2.1": "and a follow-up that changes one thing (period, factory, dimension, filter) of the table on screen",
    "R2.2": "explain it, translate it, present or chart it differently",
    "R3.2": "A follow-up that names only a factory switches factory and keeps the rest of the table on screen.",
}
for _name, _s in _E597.items():
    check("E597 clause %s kept verbatim exactly once" % _name, _prompt.count(_s) == 1, _prompt.count(_s))
_REMOVED = {
    "P07": "Fill `phep_tinh.cot` with the column the user names and `phep_tinh.dong` with the rows the user names, only when named.",
    "P08": "When the user refuses a calculation, set `phep_tinh.phu_dinh` to true and fill no other calculation field.",
    "P09": "Fill `nguong.chi_so` with the metric the threshold is about and `nguong.huong` with the direction it points to.",
}
for _name, _s in _REMOVED.items():
    check("removed sentence %s is gone from the prompt" % _name, _s not in _prompt)

# --- 4. Prompt: budgets kept ----------------------------------------------
_sections = pb.section_stats()
check("parameters within 4027 (KHOAN-PROMPT-GON-DOT13-V1 E300, supersedes 3539)", _sections["parameters"]["chars"] <= 4027, _sections["parameters"])
check("sentence_kind within 3245", _sections["sentence_kind"]["chars"] <= 3245, _sections["sentence_kind"])
check("history_askback still 1027", _sections["history_askback"]["chars"] == 1027, _sections["history_askback"])
check("spec total within 24100", sum(v["chars"] for v in _sections.values()) <= 24100,
      sum(v["chars"] for v in _sections.values()))

# --- 5. Wiring: chia_theo + tham_chieu through kiem_khung -----------------
_legacy, _kh = _run(_ticket(chia_theo=["equipment"], tham_chieu="cau_truoc"))
check("wiring: frame keeps chia_theo equipment", (_legacy.get("khung") or {}).get("chieu") == ["equipment"], _legacy.get("khung"))
check("wiring: frame flags tham_chieu_cau_truoc", (_legacy.get("khung") or {}).get("tham_chieu_cau_truoc") is True, _legacy.get("khung"))
check("wiring: kiem_khung keeps chieu equipment", bool(_kh) and _kh.get("chieu") == ["equipment"], _kh)
_legacy0, _kh0 = _run(_ticket(chia_theo=["equipment"], tham_chieu="khong"))
check("wiring: tham_chieu khong sets no flag", "tham_chieu_cau_truoc" not in (_legacy0.get("khung") or {}), _legacy0.get("khung"))

# --- 6. Wiring: P-TOPN top-N count and plural span ------------------------
_tk3 = _ticket(cong_cu="dung_may", chi_so=["loss_minutes"], doi_tuong=[], chia_theo=[],
               sap_xep={"chieu": "giam", "so_luong_nguyen_van": "3"})
_legacy3, _kh3 = _run(_tk3, CAU_TOP3)
check("topn: frame keeps sap_xep count 3", (_legacy3.get("khung") or {}).get("sap_xep") == {"chieu": "giam", "nguyen_van": "3"}, _legacy3.get("khung"))
check("topn: count 3 reaches the tool as top", (_legacy3.get("args") or {}).get("top") == 3, _legacy3.get("args"))
check("topn: kiem_khung keeps sort direction", bool(_kh3) and (_kh3.get("sap_xep") or {}).get("chieu") == "giam", _kh3)
check("topn: bare count span does not survive kiem_khung", bool(_kh3) and _kh3.get("sap_xep") == {"chieu": "giam"}, _kh3)
_tkn = _ticket(cong_cu="dung_may", chi_so=["loss_minutes"], doi_tuong=[], chia_theo=[],
               sap_xep={"chieu": "giam", "so_luong_nguyen_van": "nhung"})
_legacyn, _khn = _run(_tkn, CAU_NHUNG)
check("topn: frame keeps sap_xep plural nhung", (_legacyn.get("khung") or {}).get("sap_xep") == {"chieu": "giam", "nguyen_van": "nhung"}, _legacyn.get("khung"))
check("topn: plural span sets no top", (_legacyn.get("args") or {}).get("top") is None, _legacyn.get("args"))
check("topn: kiem_khung keeps plural span", bool(_khn) and _khn.get("sap_xep") == {"chieu": "giam", "nguyen_van": "nhung"}, _khn)

print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
