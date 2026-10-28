# -*- coding: utf-8 -*-
# MUSE-R-CT5-V2-L2 - reviewer verification test for the MUSE-CT5-V2 fix.
# Run: cd Backend && python3 tests/test_rv_CT5_V2.py
# Behaviour only: the shared key list is read from the product source at
# test time, never copied here, so a new key added there is covered too.
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if BACKEND not in sys.path:
    sys.path.insert(0, BACKEND)

import _goi_analyze as helper  # noqa: E402
from app.adapters import mes_token as mes_token_module  # noqa: E402

FAILURES = []
PASSED = [0]


def check(name, actual, expected):
    if actual == expected:
        PASSED[0] += 1
    else:
        FAILURES.append("%s: got %r, expected %r" % (name, actual, expected))


class FakeClient:
    """Minimal stand-in for a test client: records post() calls."""

    def __init__(self):
        self.calls = []

    def post(self, path, **kwargs):
        self.calls.append((path, kwargs))
        return "ok"


def main():
    # Every key the shared source currently declares must be respected:
    # a body that already carries one must come back unchanged.
    for key in mes_token_module.USER_TOKEN_KEYS:
        out = helper.them_token({"input": "x", "context": {key: "own-token"}})
        check("shared_key_respected:" + key, out["context"], {key: "own-token"})
    # A key added to the shared source after import must also be respected:
    # this only passes if the helper reads the source at call time. The fake
    # key name differs from the guard suite's own fake key on purpose.
    original_keys = mes_token_module.USER_TOKEN_KEYS
    fake_key = "reviewerAddedTokenKey"
    try:
        mes_token_module.USER_TOKEN_KEYS = original_keys + (fake_key,)
        out = helper.them_token({"input": "x", "context": {fake_key: "fake-token"}})
        check("added_key_respected", out["context"], {fake_key: "fake-token"})
    finally:
        mes_token_module.USER_TOKEN_KEYS = original_keys
    check("shared_keys_restored", tuple(mes_token_module.USER_TOKEN_KEYS), tuple(original_keys))
    # No token key present: the test token is injected, original body untouched.
    body = {"input": "x", "context": {"locale": "vi"}}
    out = helper.them_token(body)
    check("missing_key_injects_mes_token", out["context"], {"locale": "vi", "mesToken": helper.TOKEN_TEST})
    check("original_body_unchanged", body, {"input": "x", "context": {"locale": "vi"}})
    # Explicit opt-out passes the body through unchanged (same object).
    body_opt_out = {"input": "x", "context": {"locale": "vi"}}
    check("opt_out_passthrough", helper.them_token(body_opt_out, khong_token=True) is body_opt_out, True)
    # The goi_analyze entry point applies the same rules to a client call.
    client = FakeClient()
    check("goi_analyze_returns_client_result", helper.goi_analyze(client, "/analyze", json={"input": "x", "context": {}}), "ok")
    check("goi_analyze_injects_token", client.calls[0][1]["json"]["context"], {"mesToken": helper.TOKEN_TEST})
    client_opt_out = FakeClient()
    helper.goi_analyze(client_opt_out, "/analyze", khong_token=True, json={"input": "x", "context": {"locale": "vi"}})
    check("goi_analyze_opt_out_unchanged", client_opt_out.calls[0][1]["json"], {"input": "x", "context": {"locale": "vi"}})
    print("RV-CT5-V2 PASS %d, FAIL %d" % (PASSED[0], len(FAILURES)))
    for failure in FAILURES:
        print("SAI", failure)
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
