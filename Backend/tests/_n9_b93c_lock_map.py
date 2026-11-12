"""MUSE-N9-B93C: named old -> new lock maps for the Vietnamese single-month cases.

A single month in the question ("... tháng 9/2026") is a time filter, not a grouping
dimension (fixed in SemanticResolver). Old locks of test_b93b / test_b102_tester were
taken while that bug was live, so they carry an extra 'month' grouping. These maps drop
exactly that, only for the named cases; every other case passes through unchanged.
"""
import copy
import re

B93B_CASES = ("dung_vi_ok_user", "loi_vi_ok_user")
B102_CHAINS = ("b_nhom_ok", "g_rong")
_MONTH_FILLER = re.compile(
    r"^.*Tháng \d{4}-\d{2} không có dữ liệu — dòng chỉ điền cho đủ khoảng, không phải số đo\.\n",
    re.MULTILINE)


def _drop_month(seq):
    return [g for g in seq if g != "month"] if isinstance(seq, list) else seq


def old_to_new_b93c_b93b(old, case_name):
    """Old test_b93b body (parsed) -> new: drop 'month' from decision.group_by, month template -> plain."""
    out = copy.deepcopy(old)
    if case_name not in B93B_CASES or not isinstance(out, dict):
        return out
    decision = out.get("decision")
    if isinstance(decision, dict):
        # E172: chuan() in test_b93b already drops decision.group_by on both sides; drop 'month' only when the key is present, never re-add it.
        if isinstance(decision.get("group_by"), list):
            decision["group_by"] = _drop_month(decision.get("group_by"))
        if decision.get("template_id") == "loss.machine.month":
            decision["template_id"] = "loss.machine"
    return out


def old_to_new_b93c_b102(old_turn, chain_name):
    """Old test_b102_tester turn -> new: drop 'month' from ctx.last_group_by and the empty-month filler line."""
    out = copy.deepcopy(old_turn)
    if chain_name not in B102_CHAINS or not isinstance(out, dict):
        return out
    ctx = out.get("ctx")
    if isinstance(ctx, dict):
        ctx["last_group_by"] = _drop_month(ctx.get("last_group_by"))
    if isinstance(out.get("chat_text"), str):
        out["chat_text"] = _MONTH_FILLER.sub("", out["chat_text"])
    return out
