# -*- coding: utf-8 -*-
"""KHOAN-E655: tests/_groq_keys_fallback.install_if_missing contract.

Each case runs in a child process so import state never leaks between
them (and the parent never imports app.ai.groq_keys itself):
  (a) a module already present under the name app.ai.groq_keys is kept:
      install returns False and sys.modules keeps the same object;
  (b) the module is missing (a meta_path finder raises
      ModuleNotFoundError with name='app.ai.groq_keys'): install returns
      True, the stub has has_keys() False, chat_async/chat_sync raise
      RuntimeError, and every name the app/tests read exists on it;
  (c) the import fails for another module (ModuleNotFoundError with
      name='httpx', as when the real groq_keys.py exists but a dependency
      is missing): the error is re-raised and nothing is stubbed.
Run: python tests/test_groq_keys_fallback.py (from Backend). No DB/LLM."""
import io
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

fails = 0
total = 0


def check(name, ok, detail=""):
    global fails, total
    total += 1
    if not ok:
        fails += 1
        print("SAI %s %s" % (name, detail))


_PRELUDE = (
    "import os, sys\n"
    "sys.path.insert(0, %r)\n"
    "sys.path.insert(0, %r)\n"
    "from _groq_keys_fallback import install_if_missing\n" % (BACKEND, HERE)
)

_BLOCKER = (
    "class _Blocker:\n"
    "    def find_spec(self, fullname, path=None, target=None):\n"
    "        if fullname == 'app.ai.groq_keys':\n"
    "            raise ModuleNotFoundError('simulated', name=%r)\n"
    "        return None\n"
    "sys.meta_path.insert(0, _Blocker())\n"
    "sys.modules.pop('app.ai.groq_keys', None)\n"
    "import app.ai as _pkg\n"
    "if hasattr(_pkg, 'groq_keys'):\n"
    "    delattr(_pkg, 'groq_keys')\n"
)

CASE_A = _PRELUDE + (
    "import types\n"
    "import app.ai as _pkg\n"
    "_sentinel = types.ModuleType('app.ai.groq_keys')\n"
    "sys.modules['app.ai.groq_keys'] = _sentinel\n"
    "_pkg.groq_keys = _sentinel\n"
    "assert install_if_missing() is False, 'present module must not be stubbed'\n"
    "assert sys.modules['app.ai.groq_keys'] is _sentinel, 'sys.modules object changed'\n"
    "assert _pkg.groq_keys is _sentinel, 'package attribute changed'\n"
    "print('CASE_A_OK')\n"
)

CASE_B = _PRELUDE + (_BLOCKER % "app.ai.groq_keys") + (
    "import asyncio\n"
    "assert install_if_missing() is True, 'missing module must be stubbed'\n"
    "_mod = sys.modules['app.ai.groq_keys']\n"
    "import app.ai as _pkg\n"
    "assert _pkg.groq_keys is _mod, 'package attribute is not the stub'\n"
    "assert _mod.has_keys() is False, 'stub has_keys must be False'\n"
    "for _name in ('GROQ_URL', 'PROVIDER_COUNTS', 'has_keys', 'chat_async', 'chat_sync',\n"
    "              '_chat_async_groq', '_chat_sync_groq', '_is_claude_provider',\n"
    "              'soonest_wait', 'status', 'keys_overview'):\n"
    "    assert hasattr(_mod, _name), 'stub misses ' + _name\n"
    "try:\n"
    "    asyncio.run(_mod.chat_async({}))\n"
    "    raise AssertionError('chat_async must raise')\n"
    "except RuntimeError:\n"
    "    pass\n"
    "try:\n"
    "    _mod.chat_sync({})\n"
    "    raise AssertionError('chat_sync must raise')\n"
    "except RuntimeError:\n"
    "    pass\n"
    "print('CASE_B_OK')\n"
)

CASE_C = _PRELUDE + (_BLOCKER % "httpx") + (
    "try:\n"
    "    install_if_missing()\n"
    "    raise AssertionError('other import errors must be re-raised')\n"
    "except ModuleNotFoundError as _exc:\n"
    "    assert _exc.name == 'httpx', 'wrong error re-raised: %r' % (_exc.name,)\n"
    "assert 'app.ai.groq_keys' not in sys.modules, 'nothing may be stubbed on other errors'\n"
    "print('CASE_C_OK')\n"
)


def run_case(name, script, marker):
    proc = subprocess.run([sys.executable, "-c", script], cwd=BACKEND,
                          capture_output=True, text=True, timeout=120)
    tail = (proc.stdout + proc.stderr).strip().splitlines()
    check(name, proc.returncode == 0 and marker in proc.stdout,
          "rc=%s tail=%s" % (proc.returncode, tail[-1] if tail else ""))


run_case("a_real_module_kept", CASE_A, "CASE_A_OK")
run_case("b_missing_module_stubbed", CASE_B, "CASE_B_OK")
run_case("c_other_import_error_reraised", CASE_C, "CASE_C_OK")

print("%s \u2014 %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
