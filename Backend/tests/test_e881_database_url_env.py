# -*- coding: utf-8 -*-
"""E881: DATABASE_URL comes only from the environment, no default DSN.

(a) DATABASE_ENABLED=true + missing DATABASE_URL: importing the module
    succeeds (no error at import time); calling init_db() or the lazy
    engine getter fails with a clear error naming only the variable,
    exit != 0, and stdout+stderr contain no DSN.
(b) With DATABASE_URL set (fake value) the module uses the env value.
(c) DATABASE_ENABLED=false + missing env: import succeeds.
(d) database.py has no '@localhost:5432' string and no default value
    for DATABASE_URL (checked by regex on the source; no password here).
Each case runs in a subprocess with its own controlled environment.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
TOTAL = [0]
FAILS = []


def check(label, cond, detail=""):
    TOTAL[0] += 1
    if cond:
        print("OK   %s" % label)
    else:
        FAILS.append(label)
        print("SAI  %s :: %r" % (label, detail))


def _run(env_extra, code):
    env = dict(os.environ)
    env.pop("DATABASE_URL", None)
    env.update(env_extra)
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(BACKEND), env=env,
        capture_output=True, text=True, timeout=120,
    )


IMPORT_CODE = "import app.models.database"

# (a1) enabled + missing env -> import succeeds, no error at import time
r = _run({"DATABASE_ENABLED": "true"}, IMPORT_CODE)
check("(a) DATABASE_ENABLED=true + missing DATABASE_URL -> import OK",
      r.returncode == 0, (r.returncode, r.stderr[-300:]))

# (a2) enabled + missing env -> init_db() fails naming only the variable
r = _run({"DATABASE_ENABLED": "true"},
         "import asyncio, app.models.database as m; asyncio.run(m.init_db())")
combined = (r.stdout or "") + (r.stderr or "")
check("(a) init_db() with missing DATABASE_URL -> exit != 0",
      r.returncode != 0, r.returncode)
check("(a) init_db() error names the DATABASE_URL variable",
      "DATABASE_URL" in combined and "environment variable" in combined,
      combined[-300:])
check("(a) init_db() stdout+stderr contain no DSN ('://', host, port)",
      "://" not in combined and "localhost" not in combined
      and "5432" not in combined, combined[-300:])

# (a3) enabled + missing env -> lazy engine creation fails the same way
r = _run({"DATABASE_ENABLED": "true"},
         "import app.models.database as m; m._get_engine()")
combined = (r.stdout or "") + (r.stderr or "")
check("(a) _get_engine() with missing DATABASE_URL -> exit != 0",
      r.returncode != 0, r.returncode)
check("(a) _get_engine() error names DATABASE_URL, no DSN in output",
      "DATABASE_URL" in combined and "://" not in combined,
      combined[-300:])

# (b) env value present (fake) -> module uses exactly the env value
r = _run({"DATABASE_ENABLED": "true",
          "DATABASE_URL": "postgresql://u:p@h:5432/d"},
         "import app.models.database as m; "
         "print('ASYNC_OK' if m.ASYNC_DATABASE_URL == "
         "'postgresql+asyncpg://u:p@h:5432/d' else 'ASYNC_BAD')")
check("(b) DATABASE_URL set -> ASYNC_DATABASE_URL uses the env value",
      r.returncode == 0 and "ASYNC_OK" in (r.stdout or ""),
      (r.returncode, r.stdout, r.stderr[-300:]))

# (c) disabled + missing env -> import succeeds
r = _run({"DATABASE_ENABLED": "false"}, IMPORT_CODE)
check("(c) DATABASE_ENABLED=false + missing env -> import OK",
      r.returncode == 0, (r.returncode, r.stderr[-300:]))

# (d) source has no default DSN
src = (BACKEND / "app" / "models" / "database.py").read_text(encoding="utf-8")
check("(d) database.py has no '@localhost:5432'",
      re.search(r"@localhost:5432", src) is None, "")
check("(d) database.py has no default value for DATABASE_URL",
      re.search(r'getenv\(\s*"DATABASE_URL"\s*,', src) is None, "")

print()
print("Passed: %d/%d" % (TOTAL[0] - len(FAILS), TOTAL[0]))
sys.exit(1 if FAILS else 0)
