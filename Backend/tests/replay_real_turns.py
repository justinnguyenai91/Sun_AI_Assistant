# -*- coding: utf-8 -*-
"""Replay real chat turns against /analyze and compare two builds.

Commands:
  run      --input turns.jsonl --base-url URL --out run.jsonl [--label prod|1B]
             [--limit N] [--delay-s X] [--max-gap-s Y] [--retry-cap-s S]
             [--run-id ID]
  compare  --a run_prod.jsonl --b run_1b.jsonl --input turns.jsonl
             [--approved tests/fixtures/hoi_quy_chat_that.yaml]
             --out bang.md --csv bang.csv [--show-text]
  summary  run.jsonl

Input rows come from Tools/replay_export.sql (one JSON object per user
turn). Turns are grouped by conversation and replayed in created_at order;
each conversation gets ONE fresh session, so a later turn sees the earlier
turns of its own conversation on the build under test. Scoring and answer
classification reuse hoi_quy_chat_that (cham, phan_hoi_sang_that,
la_menu_chung, doc_fixture); the request body/header mirror its _goi.
The API key is read from the HOI_QUY_API_KEY environment variable and is
never printed or written to an output file. Question and answer text is
never printed to stdout unless --show-text is given.
"""
import argparse
import csv
import hashlib
import json
import os
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

try:
    import hoi_quy_chat_that as hq
except ImportError:  # pragma: no cover - the module ships with the L0 suite
    hq = None

DEFAULT_APPROVED = os.path.join(_TESTS_DIR, "fixtures", "hoi_quy_chat_that.yaml")
MAX_ATTEMPTS = 3
BUSY_ERROR_CODES = ("llm_busy", "rate_limited", "too_many_requests", "overloaded")
COMPARE_FIELDS = ("loai", "entity", "from", "to", "group_by", "factory")


def _require_hq():
    if hq is None:
        raise SystemExit("hoi_quy_chat_that is not importable; run from the Backend/tests tree.")
    return hq


def turn_key(turn):
    """Stable key of one exported turn: its message id."""
    return str(turn.get("message_id") or turn.get("id") or "")


def turn_question(turn):
    return turn.get("question") or turn.get("content") or turn.get("cau") or ""


def turn_conversation(turn):
    return str(turn.get("conversation_id") or turn.get("hoi_thoai")
               or turn.get("session_id") or "")


def turn_factory(turn):
    return turn.get("factory_code") or turn.get("nha_may_phien") or "TMS"


def _parse_ts(value):
    s = str(value or "").strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        return None


def load_turns(path):
    turns = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                turns.append(json.loads(line))
    return turns


def group_turns(turns):
    """Group turns by conversation, each group sorted by created_at.

    Returns a list of (conversation_id, [turn, ...]) ordered by the first
    turn of each conversation, so replay order is deterministic.
    """
    groups = {}
    for turn in turns:
        groups.setdefault(turn_conversation(turn), []).append(turn)
    ordered = []
    for conv, items in groups.items():
        items = sorted(items, key=lambda t: (str(t.get("created_at") or ""), turn_key(t)))
        ordered.append((conv, items))
    ordered.sort(key=lambda pair: (str(pair[1][0].get("created_at") or ""), pair[0]))
    return ordered


def session_for(label, run_id, index):
    """One replay session id per conversation (index is 1-based)."""
    return "replay-%s-%s-%d" % (label, run_id, index)


def default_run_id(turns):
    raw = "\n".join(turn_key(t) for t in turns).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:8]


def existing_keys(out_path):
    keys = set()
    if out_path and os.path.exists(out_path):
        with open(out_path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    keys.add(str(json.loads(line).get("key") or ""))
                except ValueError:
                    continue
    keys.discard("")
    return keys

_BUSY_TEXTS = []


def _busy_texts():
    """Leading text of the fixed busy answers (chat_ban of the prod build), every locale; cached."""
    if not _BUSY_TEXTS:
        try:
            backend = os.path.dirname(_TESTS_DIR)
            if backend not in sys.path:
                sys.path.insert(0, backend)
            from app.ai import khung_tra_loi as ktl
            for key in ("chat_ban",):
                for t in ktl._CAU.get(key, ()):
                    if isinstance(t, str) and t.strip():
                        _BUSY_TEXTS.append(t.split("%(")[0].strip()[:40])
        except Exception:  # noqa: BLE001 - no Backend source: structured fields only
            pass
        _BUSY_TEXTS.append("\0")  # computed once even when empty
    return [t for t in _BUSY_TEXTS if t != "\0"]


def _is_busy_payload(resp):
    """True when a parsed /analyze body reports overload in a structured field."""
    if not isinstance(resp, dict):
        return False
    if resp.get("busy") is True or resp.get("status") == "busy":
        return True
    # 1B.6 busy reply: HTTP 200 with intent.source llm_busy (no error code).
    intent = resp.get("intent") if isinstance(resp.get("intent"), dict) else {}
    if intent.get("source") == "llm_busy":
        return True
    # Prod build: the chat LLM failed -> the fixed chat_ban sentence (no structured field).
    text = resp.get("chat_text") if isinstance(resp.get("chat_text"), str) else ""
    if text and any(text.startswith(t) for t in _busy_texts()):
        return True
    code = resp.get("error") if isinstance(resp.get("error"), str) else None
    if code is None and isinstance(resp.get("error_code"), str):
        code = resp.get("error_code")
    return code in BUSY_ERROR_CODES


def _turn_state(status, resp):
    """ok / busy / auth / error for one recorded reply."""
    if status == 429 or _is_busy_payload(resp):
        return "busy"
    body = resp if isinstance(resp, dict) else {}
    if body.get("error") == "no_permission" and body.get("error_ly_do") == "token_het_han":
        # MES rejected the replay token (session kicked by another sign-in): not an answer of the build.
        return "auth"
    if status is None or status >= 400:
        return "error"
    return "ok"


def _send_once(base_url, key, question, session_id, factory):
    """POST one turn to /analyze with the same body/header as hoi_quy _goi.

    Returns (http_status, parsed_body_or_None, headers, raw_text). HTTP
    error statuses are returned, not raised, so the caller can record and
    retry them; transport errors raise urllib.error.URLError.
    """
    token = os.environ.get("SUN_EVAL_MES_TOKEN") or "token-mes-test-eval-gia"
    body = json.dumps({"input": question,
                       "context": {"session_id": session_id, "factoryCode": factory,
                                   "locale": "vi", "mesToken": token}}).encode("utf-8")
    req = urllib.request.Request(base_url.rstrip("/") + "/analyze", data=body, method="POST",
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + key})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read().decode("utf-8", "replace")
            status, headers = resp.status, dict(resp.headers.items())
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", "replace") if err.fp else ""
        status, headers = err.code, dict((err.headers or {}).items())
    try:
        parsed = json.loads(raw) if raw.strip() else None
    except ValueError:
        parsed = None
    return status, parsed, headers, raw


def _retry_after_s(headers, cap_s):
    raw = None
    for name, value in (headers or {}).items():
        if name.lower() == "retry-after":
            raw = value
            break
    try:
        wait = float(raw) if raw is not None else 1.0
    except (TypeError, ValueError):
        wait = 1.0
    return max(0.0, min(wait, cap_s))


def _empty_that():
    return {"loai": None, "entity": None, "ke_hoach": None, "tra_loi": None}

def run_turns(turns, base_url, label, out_path, limit=None, delay_s=0.0,
              max_gap_s=30.0, retry_cap_s=20.0, run_id=None, api_key=None,
              sleep=time.sleep):
    """Replay turns grouped by conversation; append one JSON row per turn.

    Turns whose key is already present in out_path are skipped, so a run
    can be resumed by invoking it again with the same --out.
    """
    mod = _require_hq()
    key = (api_key if api_key is not None
           else (os.environ.get("HOI_QUY_API_KEY") or "")).strip()
    if not key:
        raise ValueError("HOI_QUY_API_KEY is not set")
    run_id = run_id or default_run_id(turns)
    done = existing_keys(out_path)
    sent = 0
    skipped = 0
    with open(out_path, "a", encoding="utf-8") as out:
        for index, (_conv, items) in enumerate(group_turns(turns), start=1):
            sid = session_for(label, run_id, index)
            prev_ts = None
            for turn in items:
                tkey = turn_key(turn)
                ts = _parse_ts(turn.get("created_at"))
                if tkey and tkey in done:
                    skipped += 1
                    prev_ts = ts or prev_ts
                    continue
                if limit is not None and sent >= limit:
                    return {"sent": sent, "skipped": skipped, "run_id": run_id}
                if prev_ts is not None:
                    real_gap = 0.0
                    if ts is not None:
                        real_gap = max((ts - prev_ts).total_seconds(), 0.0)
                    wait = max(min(real_gap, max_gap_s), delay_s)
                    if wait > 0:
                        sleep(wait)
                row = _replay_one(mod, turn, base_url, key, label, sid, retry_cap_s, sleep)
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
                out.flush()
                if tkey:
                    done.add(tkey)
                sent += 1
                prev_ts = ts or prev_ts
    return {"sent": sent, "skipped": skipped, "run_id": run_id}

def _replay_one(mod, turn, base_url, key, label, session_id, retry_cap_s, sleep):
    status = None
    resp = None
    headers = {}
    raw = ""
    attempts = 0
    started = time.monotonic()
    while attempts < MAX_ATTEMPTS:
        attempts += 1
        try:
            status, resp, headers, raw = _send_once(
                base_url, key, turn_question(turn), session_id, turn_factory(turn))
        except urllib.error.URLError:
            status, resp, headers, raw = None, None, {}, ""
            break
        busy = status == 429 or _is_busy_payload(resp)
        if busy and attempts < MAX_ATTEMPTS:
            sleep(_retry_after_s(headers, retry_cap_s))
            continue
        break
    latency_ms = int((time.monotonic() - started) * 1000)
    body = resp if isinstance(resp, dict) else {}
    dec = body.get("decision") if isinstance(body.get("decision"), dict) else {}
    that = mod.phan_hoi_sang_that(body) if resp is not None else _empty_that()
    state = _turn_state(status, resp)
    return {
        "key": turn_key(turn),
        "conversation_id": turn_conversation(turn),
        "session_id": session_id,
        "label": label,
        "http_status": status,
        "status": state,
        "latency_ms": latency_ms,
        "attempts": attempts,
        "that": that,
        "needs_period": bool(body.get("needs_period")),
        "decision_mode": dec.get("mode"),
        "block_types": [b.get("type") for b in body.get("blocks") if isinstance(b, dict) and b.get("type")] if isinstance(body.get("blocks"), list) else [],
        "has_traceback": "traceback" in raw.lower() or bool(body.get("traceback")),
        "is_500": status == 500,
        "request_id": body.get("request_id") or headers.get("X-Request-Id"),
        "factory_code": turn_factory(turn),
        "ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }

def _read_run(path):
    rows = {}
    if not path or not os.path.exists(path):
        return rows
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            rows.setdefault(str(row.get("key") or ""), row)
    return rows


def _gb_key(value):
    """Single source for group_by normalization: hoi_quy_chat_that._gb."""
    mod = _require_hq() if hq is not None else None
    if mod is not None and hasattr(mod, "_gb"):
        return tuple(sorted(mod._gb(value)))
    if value is None:
        return ()
    items = [value] if isinstance(value, str) else list(value)
    out = []
    for item in items:
        s = str(item).strip().lower()
        out.append("line" if s == "linecode" else s)
    return tuple(sorted(out))


def effective_kind(row):
    """Effective answer kind of a recorded row, including old records.

    Old records already carry decision_mode and needs_period as separate
    fields even when the converted answer kept loai du_lieu, so a clarify
    decision or a period menu is a clarification question (hoi_lai) here.
    New records already carry that loai from phan_hoi_sang_that.
    """
    if not row:
        return None
    if row.get("decision_mode") == "clarify" or row.get("needs_period"):
        return "hoi_lai"
    if "clarify" in (row.get("block_types") or []):
        return "hoi_lai"
    that = row.get("that") if isinstance(row.get("that"), dict) else {}
    return that.get("loai")


def row_fields(row):
    """Comparable fields of one run row, taken from its converted answer."""
    if not row:
        return {"loai": None, "entity": None, "from": None, "to": None,
                "group_by": None, "factory": None}
    that = row.get("that") if isinstance(row.get("that"), dict) else {}
    plan = that.get("ke_hoach") if isinstance(that.get("ke_hoach"), dict) else {}
    other = plan.get("bo_loc_khac") if isinstance(plan.get("bo_loc_khac"), dict) else {}
    return {
        "loai": effective_kind(row),
        "entity": that.get("entity") or plan.get("entity"),
        "from": plan.get("from"),
        "to": plan.get("to"),
        "group_by": plan.get("group_by"),
        "factory": plan.get("nha_may"),
        "template_id": plan.get("template_id"),
        "detail": bool(other.get("detail")),
    }


def _fields_equal(fa, fb):
    for name in COMPARE_FIELDS:
        va, vb = fa.get(name), fb.get(name)
        if name == "group_by":
            if _gb_key(va) != _gb_key(vb):
                return False
        elif va != vb:
            return False
    return True


def _norm_text(value):
    return " ".join(unicodedata.normalize("NFC", str(value or "")).split()).lower()


def _created_at_vn(turn):
    """Replay turn created_at (UTC) as naive Vietnam wall time."""
    dt = _parse_ts(turn.get("created_at"))
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone(timezone(timedelta(hours=7))).replace(tzinfo=None)
    return dt + timedelta(hours=7)


def _fixture_time_vn(turn):
    """Fixture thoi_diem_vn is already Vietnam wall time."""
    dt = _parse_ts(turn.get("thoi_diem_vn"))
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone(timezone(timedelta(hours=7))).replace(tzinfo=None)
    return dt


def _context_values(value):
    if value is None:
        return None
    if isinstance(value, str):
        return [_norm_text(value)]
    if isinstance(value, list):
        return [_norm_text(turn_question(v) if isinstance(v, dict) else v) for v in value]
    return [_norm_text(value)]


def _is_subsequence(needles, haystack):
    it = iter(haystack)
    return all(any(n == h for h in it) for n in needles)


def has_text_match(turn, approved):
    question = _norm_text(turn_question(turn))
    return any(_norm_text(t.get("cau")) == question for t in approved)


def match_approved(turn, approved, prior_questions=None):
    """Match an input turn to its own approved fixture turn, or None.

    Same text alone is never enough: a fixture turn with hoi_thoai must
    share the replay conversation and be within 300 seconds of the turn
    (created_at UTC shifted to Vietnam time versus thoi_diem_vn); a fixture
    turn without hoi_thoai must also be within 300 seconds and its
    ngu_canh_truoc questions must appear, in order, among the earlier
    questions of the replay conversation. Among the turns that pass, the
    nearest in time wins. A text match that fails here is a different turn.
    """
    question = _norm_text(turn_question(turn))
    cands = [t for t in approved if _norm_text(t.get("cau")) == question]
    if not cands:
        return None
    conv = turn_conversation(turn)
    turn_vn = _created_at_vn(turn)
    prior = [_norm_text(q) for q in (prior_questions or [])]
    kept = []
    for cand in cands:
        fixture_conv = cand.get("hoi_thoai")
        if fixture_conv is not None and str(fixture_conv) != conv:
            continue
        fixture_vn = _fixture_time_vn(cand)
        if turn_vn is None or fixture_vn is None:
            continue
        delta = abs((turn_vn - fixture_vn).total_seconds())
        if delta > 300:
            continue
        if fixture_conv is None:
            ctx = _context_values(cand.get("ngu_canh_truoc"))
            if ctx is not None and not _is_subsequence(ctx, prior):
                continue
        kept.append((delta, cand))
    if not kept:
        return None
    return min(kept, key=lambda pair: pair[0])[1]


_match_approved = match_approved


def _is_period_menu(mod, row):
    if not row:
        return False
    if row.get("needs_period"):
        return True
    that = row.get("that") if isinstance(row.get("that"), dict) else {}
    return bool(mod.la_menu_chung(that.get("tra_loi")))


def _busyish(row):
    return bool(row) and (row.get("status") == "busy" or row.get("http_status") == 429)

def compare_runs(a_path, b_path, input_path, approved_path=None):
    """Compare run A (baseline) against run B (candidate), turn by turn.

    A turn is changed when a comparable field differs (loai, entity,
    period from/to, group_by, factory); answer text and its digits are
    never compared. A turn matched to the approved fixture is scored with
    cham() for both sides; broken means A passed and B did not.
    """
    mod = _require_hq()
    turns = load_turns(input_path)
    run_a = _read_run(a_path)
    run_b = _read_run(b_path)
    approved = []
    notes = []
    if approved_path:
        if os.path.exists(approved_path):
            approved = mod.doc_fixture(approved_path)
        else:
            notes.append("approved fixture not found: %s (approved columns empty)" % approved_path)
    totals = {"turns": 0, "changed": 0, "broken": 0, "scored": 0,
              "menu_period_busy_a": 0, "menu_period_busy_b": 0,
              "errors_500_a": 0, "errors_500_b": 0,
              "busy_a": 0, "busy_b": 0, "missing_a": 0, "missing_b": 0,
              "auth_a": 0, "auth_b": 0, "not_comparable": 0,
              "khop_chu_khac_luot": 0, "reanchor_need_human": 0}
    prior_by_key = {}
    for _conv, _items in group_turns(turns):
        _prior = []
        for _t in _items:
            prior_by_key[turn_key(_t)] = list(_prior)
            _prior.append(turn_question(_t))
    rows = []
    for turn in turns:
        key = turn_key(turn)
        ra, rb = run_a.get(key), run_b.get(key)
        fa, fb = row_fields(ra), row_fields(rb)
        # A busy / token-rejected reply is not an answer of the build: never counted changed or broken.
        comparable = bool(ra and rb) and not any((r.get("status") in ("busy", "auth")) for r in (ra, rb))
        changed = comparable and not _fields_equal(fa, fb)
        approved_a = None
        approved_b = None
        broken = 0
        fixture_turn = match_approved(turn, approved, prior_by_key.get(key)) if approved else None
        if fixture_turn is not None:
            totals["scored"] += 1
            for row, side in ((ra, "a"), (rb, "b")):
                if row is None:
                    continue
                rebuilt, _reason = mod.reanchor_expected(fixture_turn.get("ky_vong"), fixture_turn, row.get("ran_at"), entity=(row.get("that") or {}).get("entity"))
                if rebuilt is not None:
                    passed = bool(mod.cham(rebuilt, row.get("that"), so_ngay=True)[0])
                else:
                    totals["reanchor_need_human"] += 1
                    passed = bool(mod.cham(fixture_turn.get("ky_vong"), row.get("that"), so_ngay=False)[0])
                if side == "a":
                    approved_a = passed
                else:
                    approved_b = passed
            broken = 1 if (comparable and approved_a and not approved_b) else 0
        elif approved and has_text_match(turn, approved):
            totals["khop_chu_khac_luot"] += 1
        totals["turns"] += 1
        totals["not_comparable"] += 0 if comparable else 1
        totals["changed"] += 1 if changed else 0
        totals["broken"] += broken
        if _busyish(ra) and _is_period_menu(mod, ra):
            totals["menu_period_busy_a"] += 1
        if _busyish(rb) and _is_period_menu(mod, rb):
            totals["menu_period_busy_b"] += 1
        for row, suffix in ((ra, "a"), (rb, "b")):
            if row is None:
                totals["missing_" + suffix] += 1
                continue
            if row.get("is_500") or row.get("has_traceback"):
                totals["errors_500_" + suffix] += 1
            if row.get("status") == "busy":
                totals["busy_" + suffix] += 1
            if row.get("status") == "auth":
                totals["auth_" + suffix] += 1
        rows.append({"key": key, "question": turn_question(turn),
                     "a": fa, "b": fb, "changed": changed,
                     "approved_a": approved_a, "approved_b": approved_b,
                     "broken": broken,
                     "status_a": (ra or {}).get("status"), "status_b": (rb or {}).get("status")})
    if totals["khop_chu_khac_luot"]:
        notes.append("%d turn(s) match an approved question in text but not in conversation/time: "
                     "no approved answer was used" % totals["khop_chu_khac_luot"])
    if totals["reanchor_need_human"]:
        notes.append("%d scored side(s) had an unrebuildable expected period: "
                     "cham(so_ngay=False), from/to not compared" % totals["reanchor_need_human"])
    return {"rows": rows, "totals": totals, "notes": notes}

def _period_str(fields):
    return "%s..%s" % (fields.get("from") or "-", fields.get("to") or "-")


def _gb_str(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return ",".join(str(v) for v in value)


def _yn(value):
    if value is None:
        return ""
    return "yes" if value else "no"


def write_csv(result, path):
    cols = ["key", "question", "loai_a", "loai_b", "entity_a", "entity_b",
            "period_a", "period_b", "group_by_a", "group_by_b",
            "factory_a", "factory_b", "changed", "approved_a", "approved_b",
            "broken", "status_a", "status_b"]
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=cols)
        writer.writeheader()
        for row in result["rows"]:
            writer.writerow({
                "key": row["key"], "question": row["question"],
                "loai_a": row["a"].get("loai") or "", "loai_b": row["b"].get("loai") or "",
                "entity_a": row["a"].get("entity") or "", "entity_b": row["b"].get("entity") or "",
                "period_a": _period_str(row["a"]), "period_b": _period_str(row["b"]),
                "group_by_a": _gb_str(row["a"].get("group_by")),
                "group_by_b": _gb_str(row["b"].get("group_by")),
                "factory_a": row["a"].get("factory") or "", "factory_b": row["b"].get("factory") or "",
                "changed": "yes" if row["changed"] else "no",
                "approved_a": _yn(row["approved_a"]), "approved_b": _yn(row["approved_b"]),
                "broken": "yes" if row["broken"] else "no",
                "status_a": row["status_a"] or "", "status_b": row["status_b"] or ""})


def _md_cell(value):
    return str(value if value is not None else "").replace("|", " ").replace("\n", " ")[:80]


def write_markdown(result, path):
    totals = result["totals"]
    lines = ["# Replay comparison (A = baseline, B = candidate)", "",
             "## Totals", ""]
    for name in ("turns", "changed", "broken", "scored", "khop_chu_khac_luot", "reanchor_need_human",
                 "menu_period_busy_a", "menu_period_busy_b",
                 "errors_500_a", "errors_500_b", "busy_a", "busy_b",
                 "auth_a", "auth_b", "not_comparable",
                 "missing_a", "missing_b"):
        lines.append("- %s: %s" % (name, totals[name]))
    for note in result["notes"]:
        lines.append("- note: %s" % note)
    lines += ["", "## Turns", "",
              "| key | question | loai A | loai B | entity A | entity B | period A | period B "
              "| group_by A | group_by B | factory A | factory B | changed | approved A | approved B | broken |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for row in result["rows"]:
        cells = [row["key"], row["question"], row["a"].get("loai"), row["b"].get("loai"),
                 row["a"].get("entity"), row["b"].get("entity"),
                 _period_str(row["a"]), _period_str(row["b"]),
                 _gb_str(row["a"].get("group_by")), _gb_str(row["b"].get("group_by")),
                 row["a"].get("factory"), row["b"].get("factory"),
                 "yes" if row["changed"] else "no",
                 _yn(row["approved_a"]), _yn(row["approved_b"]),
                 "yes" if row["broken"] else "no"]
        lines.append("| " + " | ".join(_md_cell(c) for c in cells) + " |")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def summarize_run(path):
    rows = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
    totals = {"turns": len(rows), "ok": 0, "busy": 0, "error": 0, "auth": 0,
              "errors_500": 0, "needs_period": 0}
    for row in rows:
        if row.get("status") in ("ok", "busy", "error", "auth"):
            totals[row["status"]] += 1
        if row.get("is_500") or row.get("has_traceback"):
            totals["errors_500"] += 1
        if row.get("needs_period"):
            totals["needs_period"] += 1
    return totals

def main(argv=None):
    parser = argparse.ArgumentParser(description="Replay real chat turns and compare two builds.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_run = sub.add_parser("run")
    p_run.add_argument("--input", required=True)
    p_run.add_argument("--base-url", required=True)
    p_run.add_argument("--out", required=True)
    p_run.add_argument("--label", default="prod")
    p_run.add_argument("--limit", type=int, default=None)
    p_run.add_argument("--delay-s", type=float, default=0.0)
    p_run.add_argument("--max-gap-s", type=float, default=30.0)
    p_run.add_argument("--retry-cap-s", type=float, default=20.0)
    p_run.add_argument("--run-id", default=None)
    p_cmp = sub.add_parser("compare")
    p_cmp.add_argument("--a", required=True)
    p_cmp.add_argument("--b", required=True)
    p_cmp.add_argument("--input", required=True)
    p_cmp.add_argument("--approved", default=DEFAULT_APPROVED)
    p_cmp.add_argument("--out", required=True)
    p_cmp.add_argument("--csv", required=True)
    p_cmp.add_argument("--show-text", action="store_true")
    p_sum = sub.add_parser("summary")
    p_sum.add_argument("run_file")
    args = parser.parse_args(argv)
    if args.command == "run":
        try:
            result = run_turns(load_turns(args.input), args.base_url, args.label, args.out,
                               limit=args.limit, delay_s=args.delay_s,
                               max_gap_s=args.max_gap_s, retry_cap_s=args.retry_cap_s,
                               run_id=args.run_id)
        except ValueError as err:
            print("error: %s" % err)
            return 2
        print("run label=%s sent=%d skipped=%d run_id=%s out=%s"
              % (args.label, result["sent"], result["skipped"], result["run_id"], args.out))
        return 0
    if args.command == "compare":
        result = compare_runs(args.a, args.b, args.input, approved_path=args.approved)
        write_markdown(result, args.out)
        write_csv(result, args.csv)
        totals = result["totals"]
        print("turns=%d changed=%d broken=%d scored=%d busy_a=%d busy_b=%d "
              "errors_500_a=%d errors_500_b=%d menu_period_busy_a=%d menu_period_busy_b=%d"
              % (totals["turns"], totals["changed"], totals["broken"], totals["scored"],
                 totals["busy_a"], totals["busy_b"], totals["errors_500_a"],
                 totals["errors_500_b"], totals["menu_period_busy_a"],
                 totals["menu_period_busy_b"]))
        if args.show_text:
            for row in result["rows"]:
                print("%s %s changed=%s broken=%s" % (row["key"], row["question"],
                                                      row["changed"], row["broken"]))
        return 0
    totals = summarize_run(args.run_file)
    print("turns=%(turns)d ok=%(ok)d busy=%(busy)d error=%(error)d "
          "errors_500=%(errors_500)d needs_period=%(needs_period)d" % totals)
    return 0


if __name__ == "__main__":
    sys.exit(main())
