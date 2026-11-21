# -*- coding: utf-8 -*-
"""B107 reconcile step (GS E816 / E817): the answer must carry exactly the
object set / period / metric / factory of the ticket. One common step
compares the ticket frame (khung, after to_legacy_obj) with the executed
plan and the MES rows that came back, and turns every mismatch into ONE
short data note at the end of the answer (GS E817: at most one line).

The ticket is the ONLY source of the request (GS E816): frame fields
(doi_tuong / thoi_gian via plan time_result / nha_may) are compared with
the plan and the rows; the raw question is never re-read. Speech only:
no figure is changed, no plan is changed, no extra tool is called. A
mismatch an existing note already states is dropped (never said twice).
No frame, or a frame without the field, means nothing is said.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional

# Row keys that carry one object dimension, by ticket object kind (frame
# doi_tuong loai). A kind absent here is checked against every key: the
# rows decide whether the dimension can be judged at all.
_DIM_KEYS: Dict[str, tuple] = {
    "may": ("equipmentCode", "equipment", "machineCode"),
    "line": ("lineCode", "line"),
    "tram": ("processCode", "process", "stationCode", "station", "workStationCode"),
    "model": ("modelCode", "model"),
}
_ALL_DIM_KEYS = tuple(dict.fromkeys(k for v in _DIM_KEYS.values() for k in v))

# Row keys that prove a table really is split by one requested dimension
# (frame chieu). A dimension absent here is judged by its own name as the
# column key, so an unknown dimension never silences on another column.
_SPLIT_KEYS: Dict[str, tuple] = {
    "shift": ("shift", "shiftCode", "shift_code", "shiftName"),
    "line": ("lineCode", "line", "line_code"),
    "process": ("processCode", "process", "processType", "stationCode", "station", "workStationCode"),
    "processType": ("processCode", "process", "processType", "stationCode", "station", "workStationCode"),
    "tram": ("processCode", "process", "stationCode", "station", "workStationCode"),
    "model": ("modelCode", "model"),
    "may": ("equipmentCode", "equipment", "machineCode"),
    "equipment": ("equipmentCode", "equipment", "machineCode"),
    "date": ("date",),
    "week": ("week",),
    "month": ("month",),
    "symptom": ("symptom", "symptomCode"),
    "prodStatus": ("prodStatus", "status"),
}

# Existing note codes that already state a breakdown was not done (B105
# unsupported sentence names the dimension), so s4 stays silent.
_SPLIT_COVER = frozenset(("multi_unsupported",))


def _canon_dim(value: Any) -> str:
    """Canonical dimension name: the process/processType alias pair is one."""
    text = str(value or "").strip()
    return "processType" if text in ("process", "processType") else text


def _executed_group_by(plan: Dict[str, Any]) -> set:
    """Dimensions the executed plan really groups by (plan args group_by,
    string or list; process/processType count as one)."""
    args = plan.get("args") if isinstance(plan.get("args"), dict) else {}
    raw = args.get("group_by")
    if raw is None:
        raw = plan.get("group_by")
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return set()
    return {_canon_dim(v) for v in raw if str(v).strip()}
_CODE_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*-[0-9][A-Za-z0-9-]*|[A-Za-z]+[0-9]+[A-Za-z0-9]*")

# Existing note codes that already state the same mismatch (brief item 2).
_OBJECT_COVER = frozenset(("nl_khong_dong", "nlc_khong_ma", "nlc_ngoai_dm",
                           "sf_khong_dong", "multi_unsupported",
                           "wh_unreceived", "wh_unreceived_docs"))
_PERIOD_COVER = frozenset(("cat_pham_vi", "mac_dinh_ky"))
_FACTORY_COVER = frozenset(("multi_unsupported",))


def _norm(value: Any) -> str:
    return str(value or "").strip().upper()


def _code_of(phrase: Any) -> Optional[str]:
    """The code a stated object carries (ZZ-999, CA01), else None: a phrase
    with no code of its own cannot be matched against rows, so the step
    stays silent instead of guessing."""
    if not isinstance(phrase, str):
        return None
    m = _CODE_RE.search(phrase)
    return m.group(0).upper() if m else None


def _plan_values(plan: Dict[str, Any]) -> set:
    """Every scalar value the executed plan carries (args + filters),
    upper-cased: whether the plan itself still names a stated object."""
    out = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, (list, tuple)):
            for v in node:
                walk(v)
        elif isinstance(node, (str, int, float)):
            out.add(_norm(node))

    for key in ("args", "filters"):
        walk(plan.get(key))
    return out


def _executed_end(plan: Dict[str, Any]) -> Optional[str]:
    for source in (plan.get("filters"), plan.get("args")):
        if isinstance(source, dict):
            tr = source.get("time_range")
            if isinstance(tr, dict) and str(tr.get("to") or "")[:10]:
                return str(tr["to"])[:10]
            if str(source.get("to") or "")[:10]:
                return str(source["to"])[:10]
    return None


def _requested_end(plan: Dict[str, Any]) -> Optional[str]:
    """The ticket's own resolved period end: plan time_result, which the
    selector stores uncut (the cut open period lands in args / filters)."""
    tr = plan.get("time_result")
    if not isinstance(tr, dict) or not tr.get("from") or not tr.get("to"):
        return None
    if tr.get("loi") or (tr.get("hoi_lai") and tr.get("hoi_lai") != "tuong_lai"):
        return None
    return str(tr["to"])[:10]


def _factory_code(value: Any) -> Optional[str]:
    """Registry code for a factory value (display name, verbatim span or
    API code), else None. The registry (factory_registry.LIVE_MAP) is the
    only source; an unknown value resolves to nothing."""
    if not isinstance(value, str) or not value.strip():
        return None
    from . import factory_registry as fr

    want = re.sub(r"\s+", "", value).upper()
    for name, code in fr.LIVE_MAP.items():
        if want in (re.sub(r"\s+", "", str(name)).upper(), _norm(code)):
            return str(code)
    # A verbatim span ("nha may DJVN" as the model wrote it): the factory
    # counts only when exactly one registry name / code appears as a token.
    tokens = {t for t in re.split(r"[^A-Za-z0-9]+", value.upper()) if t}
    found = {str(code) for name, code in fr.LIVE_MAP.items()
             if re.sub(r"\s+", "", str(name)).upper() in tokens or _norm(code) in tokens}
    return found.pop() if len(found) == 1 else None


def _factory_display(code: str) -> str:
    from . import factory_registry as fr

    for name, c in fr.LIVE_MAP.items():
        if _norm(c) == _norm(code):
            return str(name)
    return code


def _ddmm(iso: str) -> str:
    parts = str(iso or "")[:10].split("-")
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        return "%02d/%02d" % (int(parts[2]), int(parts[1]))
    return str(iso or "")


def find_mismatches(frame: Any, plan: Any, rows: Any,
                    covered: Iterable[str] = (),
                    note_texts: Iterable[str] = ()) -> List[Dict[str, str]]:
    """Mismatch list [{loai, truong, yeu_cau, nhan}] of one turn.

    frame: the ticket frame (khung after to_legacy_obj). plan: the plan
    that ran, as {args, time_result, filters, session_factory}. rows: the
    MES rows that came back. covered: codes of notes already recorded for
    this turn; note_texts: their texts. Either one stating the same
    mismatch drops it here.
    """
    if not isinstance(frame, dict) or not frame:
        return []
    plan = plan if isinstance(plan, dict) else {}
    cov = {str(c) for c in covered or ()}
    texts = "\n".join(str(t) for t in note_texts or ()).upper()
    out: List[Dict[str, str]] = []

    # S2: open period cut back to today (H67 keeps the cut; only the
    # speech is new). Neutral wording (GS E817): figures through the
    # executed end, never "cut" or "missing".
    if isinstance(frame.get("thoi_gian"), dict) and frame.get("thoi_gian"):
        req_to, exec_to = _requested_end(plan), _executed_end(plan)
        if req_to and exec_to and exec_to < req_to \
                and not (cov & _PERIOD_COVER) \
                and exec_to not in texts and _ddmm(exec_to) not in texts:
            out.append({"loai": "s2", "truong": "ky",
                        "yeu_cau": req_to, "nhan": exec_to})

    # S3: the ticket named one factory, the figures are another one's.
    # Speech only (GS E817): the chosen factory is never changed here.
    named = frame.get("nha_may_nguyen_van")
    if isinstance(named, str) and named.strip():
        req_code = _factory_code(named)
        filters = plan.get("filters") if isinstance(plan.get("filters"), dict) else {}
        args = plan.get("args") if isinstance(plan.get("args"), dict) else {}
        exec_code = (_factory_code(filters.get("factoryCode"))
                     or _factory_code(args.get("factory"))
                     or _factory_code(plan.get("session_factory")))
        if req_code and exec_code and req_code != exec_code:
            disp = _factory_display(exec_code)
            if not (cov & _FACTORY_COVER) and disp.upper() not in texts \
                    and exec_code.upper() not in texts:
                out.append({"loai": "s3", "truong": "nha_may",
                            "yeu_cau": named.strip(), "nhan": disp})

    # S4: a requested breakdown the executed plan dropped (E916: the tool
    # declares group_by [] so _validate drops it) and the returned rows do
    # not carry either: the answer would show a TOTAL the user reads as
    # split. A table that does carry the dimension column really is split,
    # so it stays silent, as does an empty table or no requested breakdown.
    row_list = [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    if row_list:
        executed = _executed_group_by(plan)
        dims = frame.get("chieu") if isinstance(frame.get("chieu"), list) else []
        seen_dims = set()
        for dim in dims:
            canon = _canon_dim(dim)
            if not canon or canon in seen_dims:
                continue
            seen_dims.add(canon)
            if canon in executed or (cov & _SPLIT_COVER):
                continue
            keys = _SPLIT_KEYS.get(canon, (canon,))
            if any(r.get(k) for r in row_list for k in keys):
                continue
            out.append({"loai": "s4", "truong": "chieu", "yeu_cau": canon})

    # S1 + missing object: a stated object with a code of its own that no
    # returned row carries. Judged only when the rows carry that object's
    # dimension at all; empty rows and code-less phrases stay silent.
    if row_list:
        plan_vals = _plan_values(plan)
        seen = set()
        for item in frame.get("doi_tuong") or []:
            if not isinstance(item, dict):
                continue
            code = _code_of(item.get("nguyen_van"))
            if not code or code in seen:
                continue
            seen.add(code)
            keys = _DIM_KEYS.get(str(item.get("loai") or "").strip().lower(), _ALL_DIM_KEYS)
            row_vals = {_norm(r.get(k)) for r in row_list for k in keys if r.get(k)}
            if not row_vals or code in row_vals:
                continue
            if (cov & _OBJECT_COVER) or code in texts:
                continue
            out.append({"loai": "thieu" if code in plan_vals else "s1",
                        "truong": "doi_tuong", "yeu_cau": code,
                        "nhan": str(item.get("nguyen_van") or "")})
    return out


def fragment(mismatch: Dict[str, str], locale: Any) -> str:
    """One mismatch as a short clause in one language (khung_tra_loi)."""
    from app.ai import khung_tra_loi as ktl

    loai = mismatch.get("loai")
    if loai in ("s1", "thieu"):
        return ktl.cau("lech_khong_dong", locale, ma=mismatch["yeu_cau"])
    if loai == "s2":
        return ktl.cau("lech_ky_mo", locale, ngay=_ddmm(mismatch["nhan"]))
    if loai == "s3":
        return ktl.cau("lech_nha_may", locale, nhan=mismatch["nhan"],
                       yeu_cau=mismatch["yeu_cau"])
    if loai == "s4":
        from app.planner import unsupported_reason as _ur
        i = ktl.ngon_ngu(locale)
        name = _ur.label("dimension", mismatch["yeu_cau"], i)
        if not name:
            generic = _ur._generic_sentence("unsupported_dimension_generic").get(_ur._LOCALES[i]) or ""
            name = generic or str(mismatch["yeu_cau"])
        return ktl.cau("lech_chua_chia", locale, chieu=name)
    raise KeyError(loai)


def emit(mismatches: List[Dict[str, str]]) -> int:
    """Record the mismatches as ONE data note (GS E817: at most one short
    line at the end of the answer). Returns 1 when a note was recorded."""
    if not mismatches:
        return 0
    from app.adapters import data_notes

    def joined(lg: str) -> str:
        text = "; ".join(fragment(m, lg) for m in mismatches)
        return text[:1].upper() + text[1:] if text else text

    data_notes.ghi_cau("lech_doi_chieu", ds=joined)
    return 1


def reconcile_turn(frame: Any, plan: Any, rows: Any,
                   covered: Iterable[str] = (),
                   note_texts: Iterable[str] = ()) -> List[Dict[str, str]]:
    """The common step: find the mismatches, speak them once, return them."""
    mismatches = find_mismatches(frame, plan, rows, covered, note_texts)
    emit(mismatches)
    return mismatches
