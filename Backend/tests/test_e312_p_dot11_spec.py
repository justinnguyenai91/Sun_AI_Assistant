# -*- coding: utf-8 -*-
"""E312 P-DOT11 spec SUA-V1 (GS E590/E591, candidate prompt only): CAT11
cuts 1-7 plus the kept new rules (follow-up depth, P04 do_moi), with the
5 dead fields REMOVED from the ticket schema (S2 SUA item 2):
phep_tinh.cot, phep_tinh.dong, phep_tinh.phu_dinh, nguong.chi_so,
nguong.huong. The P07/P08/P09 sentences that relied on them are gone
from the prompt too, and their verbatim text is recorded in XONG.txt.

The 3 E597 clauses are kept verbatim (R2.1 follow-up, R2.2 explain /
translate / present-or-chart, R3.2 factory-only follow-up); the mutation
check is that cutting any one of them fails this file.

Wired end to end through kiem_khung via ticket_adapter.to_legacy_obj:
chia_theo (depth: line -> line+symptom) and y_dinh do_moi.

No Groq / MES / DB. New example sentences grep to 0 in Backend/tests.

Run:  python tests/test_e312_p_dot11_spec.py   (from the Backend directory)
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
CAU = "loi hom nay cua LX01 la bao nhieu"
CAU_NGUONG = "nhac toi khi OEE duoi 80%"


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


# --- 1. Schema: the 5 dead fields are gone, the rest is unchanged --------
_schema = build_ticket_schema()
_props = _schema.get("properties") or {}
_pt = (_props.get("phep_tinh") or {}).get("properties") or {}
_ng = (_props.get("nguong") or {}).get("properties") or {}
_dt_props = ((_props.get("doi_tuong") or {}).get("items") or {}).get("properties") or {}
check("schema phep_tinh has only loai + muc_tieu_nguyen_van",
      list(_pt) == ["loai", "muc_tieu_nguyen_van"], _pt)
check("schema phep_tinh required has only loai + muc_tieu_nguyen_van",
      (_props.get("phep_tinh") or {}).get("required") == ["loai", "muc_tieu_nguyen_van"],
      (_props.get("phep_tinh") or {}).get("required"))
check("schema nguong has only che_do + nguyen_van",
      list(_ng) == ["che_do", "nguyen_van"], _ng)
check("schema nguong required has only che_do + nguyen_van",
      (_props.get("nguong") or {}).get("required") == ["che_do", "nguyen_van"],
      (_props.get("nguong") or {}).get("required"))
check("schema doi_tuong items stay [loai, nguyen_van] (P11 dropped)",
      list(_dt_props) == ["loai", "nguyen_van"], _dt_props)
_stats = ticket_stats(_schema)
check("schema chars within 3000-9000", 3000 <= _stats.get("chars", 0) <= 9000, _stats)
check("schema optional_count is 0", _stats.get("optional_count") == 0, _stats)
check("schema max_depth is 7", _stats.get("max_depth") == 7, _stats)
check("schema format description within 3000 chars", len(describe_ticket_format(_schema)) <= 3000,
      len(describe_ticket_format(_schema)))

# --- 2. Prompt: each kept new rule appears exactly once -------------------
_prompt = pb.build_system_prompt()
_NEW_SENTENCES = {
    "depth": "In a follow-up asking for more detail, keep the previous `chia_theo` and append the new child dimension: detail by `symptom` for each `line` keeps `line` and adds `symptom`.",
    "P04": "When the user asks to measure something new, fill `y_dinh` with do_moi.",
}
for _name, _s in _NEW_SENTENCES.items():
    check("prompt has new rule %s exactly once" % _name, _prompt.count(_s) == 1, _prompt.count(_s))

# --- 2b. E597 clauses are kept verbatim (mutation target) -----------------
_E597 = {
    "R2.1": "and a follow-up that changes one thing (period, factory, dimension, filter) of the table on screen",
    "R2.2": "explain it, translate it, present or chart it differently",
    "R3.2": "A follow-up that names only a factory switches factory and keeps the rest of the table on screen.",
}
for _name, _s in _E597.items():
    check("E597 clause %s kept verbatim exactly once" % _name, _prompt.count(_s) == 1, _prompt.count(_s))

# --- 2c. Removed sentences and fields are gone from the prompt ------------
_REMOVED_SENTENCES = {
    "P07": "Fill `phep_tinh.cot` with the column the user names and `phep_tinh.dong` with the rows the user names, only when named.",
    "P08": "When the user refuses a calculation, set `phep_tinh.phu_dinh` to true and fill no other calculation field.",
    "P09": "Fill `nguong.chi_so` with the metric the threshold is about and `nguong.huong` with the direction it points to.",
}
for _name, _s in _REMOVED_SENTENCES.items():
    check("removed sentence %s is gone from the prompt" % _name, _s not in _prompt)
for _f in ("phep_tinh.cot", "phep_tinh.dong", "phep_tinh.phu_dinh", "nguong.chi_so", "nguong.huong"):
    check("removed field %s is gone from the prompt" % _f, _f not in _prompt)

# --- 3. Prompt: CAT11 cut text is gone ------------------------------------
_CUT = ["Two mistakes cost the user most",
        "production, quality, warehouse and maintenance staff",
        "(see NGU CANH and HISTORY)",
        "even after using NGU CANH and HISTORY",
        "state what was understood from that turn",
        "a confirmation asking to go ahead after a data turn follows R4.4",
        "(follow, compare, find the cause, report, check a plan, or other)",
        "(an unknown period phrase, an object you cannot classify)",
        "a request for the lines that are 'not the highest'",
        "the ontology's priority phrases for each tool, one form per phrase."]
for _s in _CUT:
    check("prompt no longer has %r" % _s[:40], _s not in _prompt)

# --- 4. Prompt: budgets kept ----------------------------------------------
_sections = pb.section_stats()
check("parameters within 4027 (KHOAN-PROMPT-GON-DOT13-V1 E300, supersedes 3539)", _sections["parameters"]["chars"] <= 4027, _sections["parameters"])
check("history_askback still 1027", _sections["history_askback"]["chars"] == 1027, _sections["history_askback"])
check("spec total within 24100", sum(v["chars"] for v in _sections.values()) <= 24100,
      sum(v["chars"] for v in _sections.values()))

# --- 5. Follow-up depth through kiem_khung --------------------------------
_legacy, _kh = _run(_ticket(chia_theo=["line", "symptom"], tham_chieu="cau_truoc"))
check("depth: line+symptom kept", bool(_kh) and _kh.get("chieu") == ["line", "symptom"], _kh)
_legacy, _kh = _run(_ticket(chia_theo=["line"]))
check("depth: single line kept", bool(_kh) and _kh.get("chieu") == ["line"], _kh)
_legacy, _kh = _run(_ticket(chia_theo=["line", "no_such_dim"]))
check("depth: unknown dimension dropped, line kept", bool(_kh) and _kh.get("chieu") == ["line"], _kh)

# --- 6. P04 y_dinh do_moi through kiem_khung ------------------------------
_legacy, _kh = _run(_ticket(y_dinh="do_moi"))
check("P04: do_moi kept", bool(_kh) and _kh.get("y_dinh") == "do_moi", _kh)
_legacy, _kh = _run(_ticket(y_dinh=""))
check("P04: empty y_dinh dropped", bool(_kh) and "y_dinh" not in _kh, _kh)
_legacy, _kh = _run(_ticket(y_dinh=123))
check("P04: non-string y_dinh dropped", bool(_kh) and "y_dinh" not in _kh, _kh)

# --- 7. Adapter phep_tinh (no removed fields) through kiem_khung ----------
_legacy, _kh = _run(_ticket(phep_tinh={"loai": "tong", "muc_tieu_nguyen_van": ""}))
check("adapter: phep_tinh loai kept with empty cot/dong defaults",
      _legacy.get("phep_tinh") == {"loai": "tong", "cot": "", "dong": [], "muc_tieu": None}, _legacy.get("phep_tinh"))
check("adapter: kiem_khung sees only loai in phep_tinh",
      bool(_kh) and _kh.get("phep_tinh") == {"loai": "tong"}, _kh)

# --- 8. lenh_nguong frame (no removed fields) ------------------------------
_tk_ng = {"loai_cau": "lenh_nguong", "cong_cu": "", "chi_so": ["oee"],
          "thoi_gian": {"kieu": "hom_nay", "nguyen_van": "hom nay"},
          "doi_tuong": [],
          "nguong": {"che_do": "ke_lai", "nguyen_van": ["duoi 80%"]},
          "tham_chieu": "khong", "thieu": [], "chua_hieu": []}
_legacy, _kh = _run(_tk_ng, CAU_NGUONG)
check("frame: lenh_nguong parsed", bool(_kh) and _kh.get("kind") == "lenh_nguong", _kh)
check("frame: chi_so/huong absent from lenh_nguong",
      bool(_kh) and "chi_so" not in (_kh.get("lenh_nguong") or {}) and "huong" not in (_kh.get("lenh_nguong") or {}), _kh)

print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
