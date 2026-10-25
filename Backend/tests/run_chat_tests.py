# Thêm sys.path để import được app
import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

# Tự động load biến môi trường từ .env.docker nếu có python-dotenv và TEST_MODE được bật (TRUE/FALSE)
if os.getenv("TEST_MODE", "FALSE").upper() == "TRUE":
    try:
        from dotenv import load_dotenv
        dotenv_path = os.path.join(os.path.dirname(__file__), '..', '.env.docker')
        if os.path.exists(dotenv_path):
            load_dotenv(dotenv_path)
    except ImportError:
        pass

def test_groq_identity():
    # Lazy import: app.settings requires env vars, which the standalone
    # HTTP runner below must not depend on.
    from app.ai.llm_router import route_llm
    messages = [
        {"role": "user", "content": "Bạn là ai ?"}
    ]
    result = route_llm(messages)
    assert "MES" in result or "Assistant" in result or "MES Assistant" in result
import argparse
import json
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx
import yaml


def _now_stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _safe_json(obj: Any) -> str:
    try:
        return json.dumps(obj, ensure_ascii=False, indent=2)
    except Exception:
        return str(obj)


def _get_path(obj: Any, path: str) -> Any:
    cur = obj
    for part in path.split("."):
        if cur is None:
            return None
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


@dataclass
class CaseResult:
    case_id: str
    title: str
    ok: bool
    status_code: int | None
    warnings: list[str]
    errors: list[str]
    elapsed_seconds: float


def _validate_response(case: dict, resp: httpx.Response) -> tuple[list[str], list[str]]:
    warnings: list[str] = []
    errors: list[str] = []

    expect = case.get("expect") or {}

    exp_status = expect.get("status_code")
    if isinstance(exp_status, int) and resp.status_code != exp_status:
        errors.append(f"Expected status_code={exp_status}, got {resp.status_code}")
        return warnings, errors

    try:
        body = resp.json()
    except Exception:
        errors.append("Response is not JSON")
        return warnings, errors

    for p in expect.get("json_paths_exist") or []:
        if not isinstance(p, str) or not p.strip():
            continue
        if _get_path(body, p) is None:
            errors.append(f"Missing json path: {p}")

    data = _get_path(body, "planner_result.data")
    if data is None:
        return warnings, errors

    min_rows = expect.get("min_rows")
    if isinstance(min_rows, int):
        if not isinstance(data, list):
            errors.append("planner_result.data is not a list")
        elif len(data) < min_rows:
            errors.append(f"Expected at least {min_rows} rows, got {len(data)}")

    # Optional columns: warn (not fail) if rows exist but columns are missing.
    optional_cols = [str(x) for x in (expect.get("optional_columns") or []) if str(x).strip()]
    if optional_cols and isinstance(data, list) and len(data) > 0:
        keys = set()
        for r in data:
            if isinstance(r, dict):
                keys.update(r.keys())
        for c in optional_cols:
            if c not in keys:
                warnings.append(f"Optional column not present: {c}")

    required_cols = [str(x) for x in (expect.get("required_columns") or []) if str(x).strip()]
    if required_cols and isinstance(data, list) and len(data) > 0:
        keys = set()
        for r in data:
            if isinstance(r, dict):
                keys.update(r.keys())
        for c in required_cols:
            if c not in keys:
                errors.append(f"Missing required column: {c}")

    # Cot cam: bang chat khong duoc lo truong audit / JSON tho cua MES
    forbidden_cols = [str(x) for x in (expect.get("forbidden_columns") or []) if str(x).strip()]
    if forbidden_cols and isinstance(data, list) and len(data) > 0:
        keys = set()
        for r in data:
            if isinstance(r, dict):
                keys.update(r.keys())
        for c in forbidden_cols:
            if c in keys:
                errors.append(f"Forbidden column leaked to UI: {c}")

    # Conversational checks (rewriter/QA/synthesis flows)
    max_rows = expect.get("max_rows")
    if isinstance(max_rows, int) and isinstance(data, list) and len(data) > max_rows:
        errors.append(f"Expected at most {max_rows} rows, got {len(data)}")

    chat_text = body.get("chat_text") or ""
    if expect.get("chat_text_non_empty") is True and not str(chat_text).strip():
        errors.append("Expected non-empty chat_text")

    contains_any = [str(x) for x in (expect.get("chat_text_contains_any") or []) if str(x).strip()]
    if contains_any:
        low = str(chat_text).lower()
        if not any(s.lower() in low for s in contains_any):
            errors.append(f"chat_text contains none of: {contains_any}")

    # Kiem nha may / ky THUC SU da truy van (thay cho viec kiem cau da viet lai:
    # tu 18/09 lop schema khong viet lai cau nua nen truong do luon rong).
    _flt = ((body.get("decision") or {}).get("filters") or {})
    want_fac = expect.get("factory")
    if want_fac and str(_flt.get("factoryCode") or "") != str(want_fac):
        errors.append("factoryCode: can %s, nhan %s" % (want_fac, _flt.get("factoryCode")))
    want_from = expect.get("period_from")
    if want_from and str(_flt.get("from") or "") != str(want_from):
        errors.append("ky from: can %s, nhan %s" % (want_from, _flt.get("from")))

    rewritten = body.get("rewritten_input") or ""
    rew_contains = [str(x) for x in (expect.get("rewritten_contains") or []) if str(x).strip()]
    if rew_contains:
        low = str(rewritten).lower()
        for s in rew_contains:
            if s.lower() not in low:
                errors.append(f"rewritten_input missing: {s!r} (got: {rewritten!r})")

    return warnings, errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Run chat-style /analyze test cases and write a transcript log.")
    parser.add_argument("--cases", default=os.path.join(os.path.dirname(__file__), "chat_test_cases.yaml"))
    parser.add_argument("--out", default=None, help="Output log file path. Default: Backend/tests/chat_test_log_<timestamp>.txt")
    parser.add_argument("--only", default=None, help="Run only a single case id")
    parser.add_argument("--base-url", default=os.getenv("SUN_ANALYZE_BASE_URL", "http://localhost:19000"))
    parser.add_argument("--api-key", default=os.getenv("SUN_API_KEY", "dev-key-123"))
    parser.add_argument("--timeout", type=float, default=None)
    parser.add_argument("--delay", type=float, default=0.0,
                        help="Nghi giua cac case (giay) de tranh tu gay rate-limit LLM")

    args = parser.parse_args()

    with open(args.cases, "r", encoding="utf-8") as f:
        raw = f.read()
    # {RUN_ID} placeholder -> unique per run, so multi-turn sessions never
    # inherit stale Redis context from a previous run.
    raw = raw.replace("{RUN_ID}", _now_stamp())
    doc = yaml.safe_load(raw) or {}

    meta = doc.get("meta") or {}
    cases = doc.get("cases") or []
    if not isinstance(cases, list) or not cases:
        print("No cases found.")
        return 2

    if args.only:
        cases = [c for c in cases if str(c.get("id")) == args.only]
        if not cases:
            print(f"No case matched --only {args.only}")
            return 2

    timeout = args.timeout
    if timeout is None:
        try:
            timeout = float(meta.get("default_timeout_seconds") or 60)
        except Exception:
            timeout = 60

    out_path = args.out
    if not out_path:
        out_path = os.path.join(os.path.dirname(__file__), f"chat_test_log_{_now_stamp()}.txt")

    analyze_url = args.base_url.rstrip("/") + "/analyze"

    results: list[CaseResult] = []

    with open(out_path, "w", encoding="utf-8") as log:
        log.write("CHAT TEST RUN\n")
        log.write(f"Started: {datetime.now().isoformat(timespec='seconds')}\n")
        log.write(f"Analyze URL: {analyze_url}\n")
        log.write(f"Cases file: {os.path.abspath(args.cases)}\n")
        log.write("\n")

        headers = {"Authorization": f"Bearer {args.api_key}", "Content-Type": "application/json"}

        with httpx.Client(timeout=timeout) as client:
            for idx, case in enumerate(cases, start=1):
                if args.delay and idx > 1:
                    time.sleep(args.delay)
                case_id = str(case.get("id") or f"case_{idx}")
                title = str(case.get("title") or "")
                prompt = case.get("input")
                context = dict(case.get("context") or {})
                # B111: /analyze khong token -> "can dang nhap MES" (0 luot MES) -> gui token test (env, mac dinh gia)
                if "mesToken" not in context:
                    context["mesToken"] = os.environ.get("SUN_EVAL_MES_TOKEN") or "token-mes-test-eval-gia"

                log.write("=" * 80 + "\n")
                log.write(f"CASE {idx}/{len(cases)}: {case_id}\n")
                if title:
                    log.write(f"Title: {title}\n")
                log.write(f"User: {prompt}\n")
                log.write("\n")

                started = time.time()
                status_code: int | None = None
                warnings: list[str] = []
                errors: list[str] = []

                try:
                    resp = client.post(analyze_url, headers=headers, json={"input": prompt, "context": context})
                    status_code = resp.status_code
                    warnings, errors = _validate_response(case, resp)

                    log.write(f"HTTP {resp.status_code}\n")
                    try:
                        body = resp.json()
                        log.write("Assistant (JSON):\n")
                        log.write(_safe_json(body))
                        log.write("\n")
                    except Exception:
                        log.write("Assistant: <non-JSON response>\n")
                        log.write(resp.text[:8000] + ("\n...<truncated>\n" if len(resp.text) > 8000 else "\n"))

                except Exception as e:
                    errors.append(f"Request failed: {e.__class__.__name__}: {e}")

                elapsed = time.time() - started

                ok = len(errors) == 0
                if warnings:
                    log.write("Warnings:\n")
                    for w in warnings:
                        log.write(f"- {w}\n")
                if errors:
                    log.write("Errors:\n")
                    for er in errors:
                        log.write(f"- {er}\n")

                log.write(f"Result: {'PASS' if ok else 'FAIL'} ({elapsed:.2f}s)\n")
                log.write("\n")

                results.append(
                    CaseResult(
                        case_id=case_id,
                        title=title,
                        ok=ok,
                        status_code=status_code,
                        warnings=warnings,
                        errors=errors,
                        elapsed_seconds=elapsed,
                    )
                )

        # Summary
        passed = sum(1 for r in results if r.ok)
        failed = len(results) - passed

        log.write("=" * 80 + "\n")
        log.write("SUMMARY\n")
        log.write(f"Passed: {passed}\n")
        log.write(f"Failed: {failed}\n")
        log.write("\n")
        for r in results:
            log.write(f"- {r.case_id}: {'PASS' if r.ok else 'FAIL'} ({r.elapsed_seconds:.2f}s)\n")
        log.write("\n")
        log.write(f"Finished: {datetime.now().isoformat(timespec='seconds')}\n")

    for r in results:
        if not r.ok:
            print(f"FAIL {r.case_id}")
    print(f"Passed: {passed}/{len(results)}")
    print(f"Wrote log: {out_path}")

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
