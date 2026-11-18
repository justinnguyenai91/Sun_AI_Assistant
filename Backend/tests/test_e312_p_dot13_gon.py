# -*- coding: utf-8 -*-
"""E312 P-DOT13 GON (candidate prompt only): shrink the spec (step 1, no
rule lost) then add the 4 dot-13 items left over from DOT12: dims_mode,
P-PHU-DINH (refusal, reworded so the removed field name never appears),
P-LOSS-COUNT, P-PHAM-VI.

Step 1: spec 23559 -> 23074 (<= 23100); step 2: -> 23830 (<= 24100).

DOT13-V2 (KHOAN-PROMPT-GON-DOT13-V2): 8 of the 18 shrunken sentences are
reverted to their verbatim originals from 4812d243 (R1.3, R2.2, R2.4, R2.5,
R2.6, R2.7, R2.8, R2.9; +63 chars); the other 10 stay shrunken, each backed
by an existing case (see XONG.txt). Rule 4206 is added to R2.1 (+179 chars):
a follow-up asking for the serials themselves after a serial count stays
`du_lieu` with `detail` true. `detail` is the 19th ticket field (boolean).
Spec 23830 -> 24072 (<= 24100); parameters stay 4027.
Parameters budget raised 3539 -> 4027 (E300 pin updates in
test_pr_prompt_build / test_e312_p_dot11_spec / test_e312_p_dot12; the
raise is a pin change only, no behaviour change). History untouched
(1027). P07/P09 are NOT re-added: their fields were removed in DOT11,
so naming them would break the removed-field checks and b16 B4.
dims_mode wiring through ticket_adapter is M1's file: a ticket carrying
dims_mode passes through to_legacy_obj, but the field is not yet carried
into the legacy frame (CAN-S2).

No Groq / MES / DB. New example sentences grep to 0 in Backend/tests,
/srv/muse/cau_noi/bien_the and the s2-dot10 kho-cht store.

Run:  python tests/test_e312_p_dot13_gon.py   (from the Backend directory)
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


CORE_IDS = ["R1.1", "R1.2", "R1.3", "R2.1", "R2.2", "R2.3", "R2.4",
            "R2.5", "R2.6", "R2.7", "R2.8", "R2.9", "R2.10", "R2.11",
            "R3.1", "R3.2", "R3.3", "R3.4", "R3.9", "R3.5", "R3.6",
            "R3.7", "R3.8", "R3.10", "R4.1", "R4.2", "R4.4", "R4.3"]

_E597 = {
    "R2.1": "and a follow-up that changes one thing (period, factory, dimension, filter) of the table on screen",
    "R2.2": "explain it, translate it, present or chart it differently",
    "R3.2": "A follow-up that names only a factory switches factory and keeps the rest of the table on screen.",
}
_E593 = "Never put a number or date of your own into the output."
_NEW = {
    "dims_mode": "Fill `dims_mode` with how the new dimension relates to the previous split: 'add' when it details the previous split, 'replace' when it takes its place, '' when unchanged. For example, asking for the symptom of each line is 'add'.",
    "loss_count": "A question asking how many times something stopped asks for a count, not minutes: 'may dung bao nhieu lan' is a count.",
    "pham_vi": "In a question asking which one is most, the scope is one of symptom, cause, line or shift: 'trieu chung nao gay dung may nhieu nhat' scopes to symptom.",
    "phu_dinh_refusal": "When the user refuses a calculation, fill no calculation field.",
    "phu_dinh_most": "A negated most-phrase ('chua', 'khong' or 'never' before 'nhieu nhat' or 'most') means the opposite direction: 'khong phai nhieu nhat' asks for the least first, so `sap_xep.chieu` is `tang`.",
}

# V2: the 8 shrunken sentences reverted to their verbatim originals
# (4812d243, recovered from the V1 patch minus-lines). Each must appear
# exactly once in the built prompt.
_REVERTED = {
    "R1.3": "Copy every span exactly as the user typed it: same characters, no translation, no normalisation, codes digit for digit.",
    "R2.2": "`ve_ket_qua`: a question or request about the answer just shown: explain it, translate it, present or chart it differently, or compute a share or difference on it. It only applies while a table is on screen.",
    "R2.4": "`chao_hoi`: greetings, thanks, acknowledgements, and bare numbers, emoji or other symbols that carry no request. Only a bare question mark or interrogative word on its own is not decided here: resolve it from HISTORY under R2.10.",
    "R2.5": "`gop_y`: praise, complaint or emotion about Sun with no request attached.",
    "R2.6": "`khai_niem`: what a term or metric means, or how two terms differ, or what a named code does. Asking if a quantity is supported is `khai_niem` only when R4.3 does not apply (no data topic).",
    "R2.7": "`ngoai_pham_vi`: a request no tool describes that is not about the MES or Sun either.",
    "R2.8": "`khai_bao`: the user states their own role or area of responsibility.",
    "R2.9": "`lenh_nguong`: the user sets, or describes, an alert threshold. Fill `nguong` with that threshold, including its mode (`che_do`) and the user's own words (`nguyen_van`).",
}

# V2 rule 4206 (R2.1): a follow-up asking for the serials themselves after
# a serial count stays du_lieu, same tool/factory/period, detail true.
_R21_4206 = "After a serial count, a follow-up asking for the serials themselves ('xem tung serial', 'list them', '\ubaa9\ub85d') still asks for data: same tool, factory and period, with `detail` true."

# Sentences merged by the step-1 shrink (two sources -> one, meaning kept).
_MERGED = {
    "R1.1": "You read one message from a user of Sun, the Dongjin MES data assistant, from staff of two factories, TMS and DJVN, writing in Vietnamese, Korean or English.",
    "R2.10-bullets": "- the message asks for something but its subject, or one specific object it refers to, cannot be identified;",
    "R2.10-period": "A question naming a period but no object asks about the whole factory.",
}

_R35 = "Fill a scope value when the message states one from the chosen tool's scope list (`pham_vi`). Fill display settings in `hien_thi` (names or codes, chart type, hidden columns) only when this message asks for them. When a multi-value scope key has several values stated, add one pham_vi item per stated value (same khoa), each with its own nguyen_van."
_R42 = "After an ask-back, a message giving only a period, factory or filter continues the asked question: `du_lieu`, same tool, factory and filters, plus the new value, even if the asked value is still missing. A new question or chat (another metric, object or topic) ignores the ask-back."
_R44 = "A brief confirmation to go ahead, with no new subject, only when the immediately preceding turn is a data turn: `du_lieu` with that turn's tool, factory, period and group_by. If the immediately preceding turn is an ask-back of any kind, R4.4 does not apply; follow R4.2. A message carrying only a period, factory or filter is not a confirmation. Never `chao_hoi`."

_prompt = pb.build_system_prompt()


def _hand_ids(spec_doc=None):
    return [r["id"] for s in pb.spec_sections(spec_doc) for r in (s.get("rules") or [])]


# --- (i) E597 + E593 kept verbatim ----------------------------------------
for _name, _s in _E597.items():
    check("E597 clause %s kept verbatim exactly once" % _name, _prompt.count(_s) == 1, _prompt.count(_s))
check("E593 clause kept verbatim exactly once", _prompt.count(_E593) == 1, _prompt.count(_E593))

# --- (ii) every base rule ID still present, in order -----------------------
check("all 28 hand-written rule IDs present in order", _hand_ids() == CORE_IDS, _hand_ids())
for _name, _s in _MERGED.items():
    check("merged sentence %s exists exactly once" % _name, _prompt.count(_s) == 1, _prompt.count(_s))
check("R3.5 text untouched", _prompt.count(_R35) == 1, _prompt.count(_R35))
check("R4.2 text untouched", _prompt.count(_R42) == 1, _prompt.count(_R42))
check("R4.4 text untouched", _prompt.count(_R44) == 1, _prompt.count(_R44))

# --- (iii) the 4 dot-13 items present --------------------------------------
for _name, _s in _NEW.items():
    check("dot-13 item %s present exactly once" % _name, _prompt.count(_s) == 1, _prompt.count(_s))
check("removed field name phep_tinh.phu_dinh never appears", "phep_tinh.phu_dinh" not in _prompt)
check("P07 sentence still gone", "Fill `phep_tinh.cot` with the column the user names and `phep_tinh.dong` with the rows the user names, only when named." not in _prompt)
check("P09 sentence still gone", "Fill `nguong.chi_so` with the metric the threshold is about and `nguong.huong` with the direction it points to." not in _prompt)

# --- (iii-b) V2: the 8 reverted sentences are the verbatim originals ------
for _name, _s in _REVERTED.items():
    check("reverted sentence %s is the verbatim original, exactly once" % _name, _prompt.count(_s) == 1, _prompt.count(_s))
check("rule 4206 sentence present exactly once", _prompt.count(_R21_4206) == 1, _prompt.count(_R21_4206))
check("R2.1 shrunken base clause still present exactly once",
      _prompt.count("a bare metric name or a request to show an earlier data question again also asks for data.") == 1)
# --- (iv) budgets: spec within 24100 ---------------------------------------
_sections = pb.section_stats()
check("parameters within 4027", _sections["parameters"]["chars"] <= 4027, _sections["parameters"])
check("sentence_kind within 3245", _sections["sentence_kind"]["chars"] <= 3245, _sections["sentence_kind"])
check("history_askback still 1027", _sections["history_askback"]["chars"] == 1027, _sections["history_askback"])
check("role_context within 1200", _sections["role_context"]["chars"] <= 1200, _sections["role_context"])
check("spec total within 24100", sum(v["chars"] for v in _sections.values()) <= 24100,
      sum(v["chars"] for v in _sections.values()))
check("built prompt within 24100", len(_prompt) <= 24100, len(_prompt))

# --- 5. Schema: dims_mode is the 18th field --------------------------------
_schema = build_ticket_schema()
_props = _schema.get("properties") or {}
check("top-level fields are the 19 ticket fields with dims_mode + detail after chia_theo",
      list(_props) == ["loai_cau", "cong_cu", "chi_so", "y_dinh", "nha_may", "nha_may_nguyen_van",
                       "thoi_gian", "doi_tuong", "pham_vi", "chia_theo", "dims_mode", "detail", "sap_xep",
                       "phep_tinh", "hien_thi", "tham_chieu", "thieu", "nguong", "chua_hieu"],
      list(_props))
check("detail is a boolean field", (_props.get("detail") or {}).get("type") == "boolean", _props.get("detail"))
check("detail is required", "detail" in (_schema.get("required") or []), _schema.get("required"))
check("dims_mode enum is ['', 'add', 'replace']", (_props.get("dims_mode") or {}).get("enum") == ["", "add", "replace"], _props.get("dims_mode"))
check("dims_mode is required", "dims_mode" in (_schema.get("required") or []), _schema.get("required"))
_stats = ticket_stats(_schema)
check("schema chars within 3000-9000", 3000 <= _stats.get("chars", 0) <= 9000, _stats)
check("schema optional_count is 0", _stats.get("optional_count") == 0, _stats)
check("schema max_depth is 7", _stats.get("max_depth") == 7, _stats)
check("schema format description within 3000 chars and names dims_mode",
      len(describe_ticket_format(_schema)) <= 3000 and "dims_mode" in describe_ticket_format(_schema),
      len(describe_ticket_format(_schema)))

# --- 6. Mutations: (i) and (ii) really catch a deletion --------------------
_doc1 = copy.deepcopy(pb.load_spec())
for _s in _doc1["sections"]:
    for _r in (_s.get("rules") or []):
        if _r["id"] == "R2.1":
            _r["text"] = _r["text"].replace(_E597["R2.1"], "")
_p1 = pb.build_system_prompt(spec_doc=_doc1)
check("mutation: deleting one E597 clause makes (i) red", _E597["R2.1"] not in _p1)
_doc2 = copy.deepcopy(pb.load_spec())
for _s in _doc2["sections"]:
    if _s.get("name") == "parameters":
        _s["rules"] = [_r for _r in (_s.get("rules") or []) if _r["id"] != "R3.7"]
check("mutation: deleting one rule ID makes (ii) red",
      _hand_ids(_doc2) != CORE_IDS and "R3.7" not in _hand_ids(_doc2), _hand_ids(_doc2))

# --- 6b. Mutations: (v) one changed char in a reverted sentence, (vi) rule 4206 deleted
_doc3 = copy.deepcopy(pb.load_spec())
for _s in _doc3["sections"]:
    for _r in (_s.get("rules") or []):
        if _r["id"] == "R1.3":
            _r["text"] = _r["text"].replace("as the user typed it", "as the user typed ix")
_p3 = pb.build_system_prompt(spec_doc=_doc3)
check("mutation (v): one changed char in a reverted sentence makes it red", _REVERTED["R1.3"] not in _p3)
_doc4 = copy.deepcopy(pb.load_spec())
for _s in _doc4["sections"]:
    for _r in (_s.get("rules") or []):
        if _r["id"] == "R2.1":
            _r["text"] = _r["text"].replace(_R21_4206, "")
_p4 = pb.build_system_prompt(spec_doc=_doc4)
check("mutation (vi): deleting rule 4206 makes it red", _R21_4206 not in _p4)

# --- 7. Pass-through: a ticket carrying dims_mode does not break the path --
CTX = {"factory_code": "TMS"}
CAU = "hom nay line LX01 co bao nhieu loi"


def _ticket(**over):
    tk = {"loai_cau": "du_lieu", "cong_cu": "loi",
          "chi_so": ["defect_count"],
          "thoi_gian": {"kieu": "hom_nay", "nguyen_van": "hom nay"},
          "doi_tuong": [{"loai": "line", "nguyen_van": "LX01"}],
          "chia_theo": ["line"], "dims_mode": "add", "y_dinh": "theo_doi",
          "phep_tinh": {"loai": "tong", "muc_tieu_nguyen_van": ""},
          "tham_chieu": "khong", "thieu": [], "chua_hieu": []}
    tk.update(over)
    return tk


_legacy = to_legacy_obj(copy.deepcopy(_ticket()))
_kh = hc.kiem_khung(_legacy, CAU, dict(CTX))
check("dims_mode ticket passes through to_legacy_obj", isinstance(_legacy, dict) and _legacy.get("loai_cau") == "du_lieu", _legacy)
check("existing wiring unaffected: frame keeps chia_theo line", (_legacy.get("khung") or {}).get("chieu") == ["line"], _legacy.get("khung"))
# V2 rule 4206: a ticket carrying detail=True passes through without
# breaking. The adapter (M1 file) does not yet carry detail into args, so
# hieu_cau._args only sees it once that wiring lands (CAN-S2, same as
# dims_mode in V1); _args itself already reads detail (verified by hand).
_legacy_det = to_legacy_obj(copy.deepcopy(_ticket(detail=True)))
check("detail ticket passes through to_legacy_obj", isinstance(_legacy_det, dict) and _legacy_det.get("loai_cau") == "du_lieu", _legacy_det)

print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
