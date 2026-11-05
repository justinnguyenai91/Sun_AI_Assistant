# -*- coding: utf-8 -*-
"""Grade one replay build against CHAM-405-SPEC section 3, offline.

Usage:
  python tests/replay_grade_405.py --real <real.jsonl> --runs <a.jsonl> [<b.jsonl>...] --approved <fixture.yaml> --out <dir>

Each output row has exactly one status: DAT, LOI, CAN_NGUOI or KHONG_CHAM,
plus a code with its rule and an origin. Run files are loaded in order and
a later record wins for the same key, matching the replay loader rule.
Scoring of a matched approved turn rebuilds its expected period at the
run time (reanchor_expected) instead of dropping from/to. A catalog
sentence (E9) is only a suggestion: its text comes from the shared
khung_tra_loi source, never from a hardcoded copy in this module.
"""
import argparse
import csv
import json
import os
import re
import sys

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)
_BACKEND_DIR = os.path.dirname(_TESTS_DIR)
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

import replay_real_turns as rr

try:
    import hoi_quy_chat_that as hq
except ImportError:
    hq = None

MES_ERROR_CODES = ("mes_unreachable", "mes_http_error")
_CATALOG_TEXTS = None


def _require_hq():
    if hq is None:
        raise SystemExit("hoi_quy_chat_that is not importable; run from the Backend/tests tree.")
    return hq


def load_runs(paths):
    """Run rows by key; a later file, and a later row in a file, wins."""
    rows = {}
    for path in paths or []:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    row = json.loads(line)
                    rows[str(row.get("key") or "")] = row
    rows.pop("", None)
    return rows


def load_approved(path):
    mod = _require_hq()
    if path and os.path.exists(path):
        return mod.doc_fixture(path)
    return []


def _catalog_texts():
    global _CATALOG_TEXTS
    if _CATALOG_TEXTS is None:
        texts = []
        try:
            from app.ai import khung_tra_loi as ktl
            for lang in ("vi", "en", "ko"):
                try:
                    texts.append(ktl.cau("kg_not_in_catalog", lang))
                except Exception:
                    continue
        except Exception:
            texts = []
        _CATALOG_TEXTS = texts
    return _CATALOG_TEXTS

def _norm(text):
    return " ".join(str(text or "").split()).lower()


def _normalized_factory(value):
    """Factory code -> canonical factory, through the shared grader function."""
    if hq is not None and hasattr(hq, "_nha_may"):
        return hq._nha_may(value)
    return str(value or "").strip().upper()


def _plan_factory(plan):
    """Factory of a plan: nha_may when set, else the factoryCode filter.

    The filter code is normalized through the same function the grader
    uses for nha_may, so FAC01 and TMS_CLOUD both read as TMS and DJVN1
    reads as DJVN. Returns None when the plan names no factory at all.
    """
    if not isinstance(plan, dict):
        return None
    if str(plan.get("nha_may") or "").strip():
        return plan.get("nha_may")
    other = plan.get("bo_loc_khac") if isinstance(plan.get("bo_loc_khac"), dict) else {}
    code = other.get("factoryCode")
    if not code:
        return None
    return _normalized_factory(code) or None


def _graded_that(row, that):
    """The answer dict as graded, built once before any comparison.

    The effective kind of the row (measurement fix (c), shared with
    replay_real_turns.effective_kind) replaces the recorded kind: a
    clarify decision is a clarification answer (hoi_lai) even when the
    converted answer kept loai du_lieu. A plan whose nha_may is empty
    takes its factory from bo_loc_khac.factoryCode (see _plan_factory).
    The recorded answer itself is never mutated.
    """
    graded = that
    plan = that.get("ke_hoach") if isinstance(that.get("ke_hoach"), dict) else None
    loai = rr.effective_kind(row)
    if loai is not None and loai != that.get("loai"):
        graded = dict(graded)
        graded["loai"] = loai
    if plan is not None:
        factory = _plan_factory(plan)
        if factory is not None and factory != plan.get("nha_may"):
            if graded is that:
                graded = dict(graded)
            graded_plan = dict(plan)
            graded_plan["nha_may"] = factory
            graded["ke_hoach"] = graded_plan
    return graded


def _cham_code(reasons, expected_loai, actual_loai):
    for reason in reasons or []:
        if reason.startswith(("ghi chu:", "can cham tay:", "mot_phan:")):
            continue
        prefix = reason.split(":", 1)[0]
        if prefix == "loai":
            if expected_loai == "du_lieu" and actual_loai in ("hoi_lai", "chat"):
                return "E1"
            if expected_loai == "hoi_lai" and actual_loai in ("du_lieu", "bieu_do"):
                return "E2"
            return "E10"
        if prefix == "entity":
            return "E8"
        if prefix == "nha_may":
            return "E7"
        if prefix in ("from", "to"):
            return "E4"
        if prefix == "group_by":
            return "E3"
        return "E10"
    return "E10"


def _fixture_status(match):
    mod = _require_hq()
    try:
        return mod._ma_trang_thai(match)
    except Exception:
        ma = (match.get("trang_thai_ky_vong") or {}).get("ma")
        try:
            return int(ma) if ma is not None else None
        except (TypeError, ValueError):
            return None


def grade_turn(turn, row, match, prior_questions, prev_fields=None, prev_is_chat=False):
    """Grade one turn. Returns key/status/code/rule/origin."""
    mod = _require_hq()
    key = rr.turn_key(turn)
    if row is None:
        return {"key": key, "status": "KHONG_CHAM", "code": "T4", "rule": "chua_chay", "origin": "no_record"}
    that = row.get("that") if isinstance(row.get("that"), dict) else {}
    fields = rr.row_fields(row)
    error_code = that.get("error_code") or row.get("error_code")
    if error_code in MES_ERROR_CODES:
        return {"key": key, "status": "KHONG_CHAM", "code": "T1", "rule": "mes_error", "origin": "error_code:%s" % error_code}
    if error_code is None and that.get("tra_loi") and re.search(r"\b599\b", str(that.get("tra_loi"))):
        return {"key": key, "status": "KHONG_CHAM", "code": "T1", "rule": "mes_599_text", "origin": "tra_loi"}
    if row.get("status") == "busy" or row.get("http_status") == 429:
        return {"key": key, "status": "KHONG_CHAM", "code": "T3", "rule": "busy", "origin": "status"}
    if row.get("status") == "auth":
        return {"key": key, "status": "KHONG_CHAM", "code": "T4", "rule": "auth", "origin": "status"}
    if row.get("http_status") is None:
        return {"key": key, "status": "KHONG_CHAM", "code": "T4", "rule": "http_none", "origin": "status"}
    if row.get("is_500") or row.get("has_traceback"):
        return {"key": key, "status": "LOI", "code": "E12", "rule": "traceback_500", "origin": "row"}
    if row.get("status") == "error":
        return {"key": key, "status": "KHONG_CHAM", "code": "T4", "rule": "error", "origin": "status"}
    if not that:
        return {"key": key, "status": "KHONG_CHAM", "code": "T4", "rule": "empty_answer", "origin": "row"}

    if match is not None:
        ky_vong = match.get("ky_vong") or {}
        origin = "L0 %s" % (match.get("id") or "")
        status_code = _fixture_status(match)
        if status_code in (1, 2, 3, 4) and not ky_vong.get("chap_nhan_hoi_lai"):
            code = "E2" if fields.get("loai") in ("du_lieu", "bieu_do") else "A6"
            return {"key": key, "status": "CAN_NGUOI", "code": code, "rule": "L0_status_1_4", "origin": origin}
        rebuilt, reason = mod.reanchor_expected(ky_vong, match, row.get("ran_at"), entity=fields.get("entity"))
        if rebuilt is None:
            return {"key": key, "status": "CAN_NGUOI", "code": "N2", "rule": "reanchor:%s" % reason, "origin": origin}
        passed, reasons = mod.cham(rebuilt, _graded_that(row, that), so_ngay=True)
        if passed:
            return {"key": key, "status": "DAT", "code": "-", "rule": "cham_pass", "origin": origin}
        code = _cham_code(reasons, ky_vong.get("loai"), fields.get("loai"))
        hard = next((r for r in reasons if not r.startswith(("ghi chu:", "can cham tay:", "mot_phan:"))), "")
        return {"key": key, "status": "LOI", "code": code, "rule": hard, "origin": origin}
    tra_loi_norm = _norm(that.get("tra_loi"))
    for text in _catalog_texts():
        if text and _norm(text) in tra_loi_norm:
            return {"key": key, "status": "CAN_NGUOI", "code": "E9", "rule": "catalog_text_suggestion", "origin": "tra_loi"}
    if error_code == "mes_chua_co_api":
        return {"key": key, "status": "CAN_NGUOI", "code": "N4", "rule": "mes_chua_co_api", "origin": "error_code"}
    if prev_is_chat and prev_fields is not None and fields.get("factory") is not None and prev_fields.get("factory") is not None and fields.get("factory") != prev_fields.get("factory"):
        return {"key": key, "status": "CAN_NGUOI", "code": "N1", "rule": "factory_after_greeting", "origin": "prev_turn"}
    if fields.get("loai") == "hoi_lai" and re.search(r"thang\s+\d|\bmonth\b", _norm(rr.turn_question(turn))):
        return {"key": key, "status": "CAN_NGUOI", "code": "E1", "rule": "ask_back_with_month", "origin": "question"}
    return {"key": key, "status": "CAN_NGUOI", "code": "-", "rule": "no_suggestion", "origin": "no_L0_match"}


def _same_fields(fa, fb):
    if fa is None or fb is None:
        return False
    return all(fa.get(k) == fb.get(k) for k in ("loai", "entity", "from", "to", "group_by", "factory"))


def grade_all(turns, rows, approved):
    """Grade every turn. Returns rows plus the (a)-(e) count block."""
    mod = _require_hq()
    results = []
    prior_by_conv = {}
    prev_by_conv = {}
    last_factory_by_conv = {}
    chat_since_factory_by_conv = {}
    seen_conv = set()
    first_by_question = {}
    counts = {"a_string_group_by": 0, "c_reclassified": 0, "d_text_not_turn": 0,
              "e_dropped_before": 0, "e_dropped_after": 0, "e_reanchored": 0}
    for turn in turns:
        key = rr.turn_key(turn)
        conv = rr.turn_conversation(turn)
        prior = prior_by_conv.setdefault(conv, [])
        row = rows.get(key)
        match = rr.match_approved(turn, approved, prior) if approved else None
        prev = prev_by_conv.get(conv)
        prev_fields = last_factory_by_conv.get(conv)
        prev_is_chat = chat_since_factory_by_conv.get(conv, False)
        result = grade_turn(turn, row, match, prior, prev_fields=prev_fields, prev_is_chat=prev_is_chat)
        if row is not None:
            that = row.get("that") if isinstance(row.get("that"), dict) else {}
            plan = that.get("ke_hoach") if isinstance(that.get("ke_hoach"), dict) else {}
            if isinstance(plan.get("group_by"), str):
                counts["a_string_group_by"] += 1
            if rr.effective_kind(row) != that.get("loai"):
                counts["c_reclassified"] += 1
        if approved and match is None and rr.has_text_match(turn, approved):
            counts["d_text_not_turn"] += 1
        if match is not None and row is not None:
            fixture_day = str(match.get("thoi_diem_vn") or "")[:10]
            ran_day = str(row.get("ran_at") or "")[:10]
            if fixture_day and ran_day and fixture_day != ran_day:
                counts["e_dropped_before"] += 1
            rebuilt, _reason = mod.reanchor_expected(match.get("ky_vong") or {}, match, row.get("ran_at"), entity=rr.row_fields(row).get("entity"))
            if rebuilt is None:
                counts["e_dropped_after"] += 1
            else:
                counts["e_reanchored"] += 1
        is_first = conv not in seen_conv
        seen_conv.add(conv)
        if is_first and row is not None:
            question = rr._norm_text(rr.turn_question(turn))
            fields = rr.row_fields(row)
            if question in first_by_question and _same_fields(fields, first_by_question[question][1]):
                result["origin"] += "; nhu #%s" % first_by_question[question][0]
            elif question not in first_by_question:
                first_by_question[question] = (key, fields)
        if prev and prev["status"] == "LOI" and result["status"] == "LOI":
            result["origin"] += "; he_qua #%s" % prev["key"]
        results.append(result)
        prior.append(rr.turn_question(turn))
        if row is not None:
            prev_by_conv[conv] = {"key": key, "status": result["status"], "fields": rr.row_fields(row)}
            fields_now = rr.row_fields(row)
            if fields_now.get("factory") is not None:
                last_factory_by_conv[conv] = fields_now
                chat_since_factory_by_conv[conv] = False
            elif fields_now.get("loai") == "chat":
                chat_since_factory_by_conv[conv] = True
    return {"rows": results, "counts": counts}


def _cell(value):
    return str(value or "").replace("|", " ").replace("\n", " ")


def _code_rule(row):
    return ("%s %s" % (row["code"], row["rule"])).strip()


def write_outputs(result, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    rows = result["rows"]
    counts = result["counts"]
    totals = {}
    for row in rows:
        totals[row["status"]] = totals.get(row["status"], 0) + 1
    lines = ["# 405 grade", "", "## Totals", ""]
    for status in ("DAT", "LOI", "CAN_NGUOI", "KHONG_CHAM"):
        lines.append("- %s: %s" % (status, totals.get(status, 0)))
    lines += ["", "## Measurement fixes (a)-(e)", "",
              "- (a) string group_by mangled by the old table: before %s, after 0" % counts["a_string_group_by"],
              "- (b) template comparison: not applicable to a single-build grade (entity compared, template never compared)",
              "- (c) rows reclassified from a structured clarify marker: before %s misclassified, after 0" % counts["c_reclassified"],
              "- (d) text matches that are a different turn: before %s used wrongly, after 0 used" % counts["d_text_not_turn"],
              "- (e) matched periods with from/to dropped: before %s, after %s (reanchored %s)" % (counts["e_dropped_before"], counts["e_dropped_after"], counts["e_reanchored"]),
              "", "## Rows", "", "| key | status | code + rule | origin |", "|---|---|---|---|"]
    for row in rows:
        lines.append("| %s | %s | %s | %s |" % (_cell(row["key"]), _cell(row["status"]), _cell(_code_rule(row)), _cell(row["origin"])))
    with open(os.path.join(out_dir, "grade.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    with open(os.path.join(out_dir, "grade.csv"), "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["key", "status", "code_rule", "origin"])
        writer.writeheader()
        for row in rows:
            writer.writerow({"key": row["key"], "status": row["status"], "code_rule": _code_rule(row), "origin": row["origin"]})
    return totals


def main(argv=None):
    parser = argparse.ArgumentParser(description="Grade one replay build (405 table).")
    parser.add_argument("--real", required=True)
    parser.add_argument("--runs", nargs="+", required=True)
    parser.add_argument("--approved", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    turns = rr.load_turns(args.real)
    rows = load_runs(args.runs)
    approved = load_approved(args.approved)
    result = grade_all(turns, rows, approved)
    totals = write_outputs(result, args.out)
    counts = result["counts"]
    print("turns=%d DAT=%d LOI=%d CAN_NGUOI=%d KHONG_CHAM=%d" % (len(turns), totals.get("DAT", 0), totals.get("LOI", 0), totals.get("CAN_NGUOI", 0), totals.get("KHONG_CHAM", 0)))
    print("(a) string group_by: before=%d after=0" % counts["a_string_group_by"])
    print("(b) template comparison: single-build grade, entity compared")
    print("(c) clarify reclassified: before=%d after=0" % counts["c_reclassified"])
    print("(d) text-not-turn: before=%d after=0 used" % counts["d_text_not_turn"])
    print("(e) from/to dropped: before=%d after=%d reanchored=%d" % (counts["e_dropped_before"], counts["e_dropped_after"], counts["e_reanchored"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

