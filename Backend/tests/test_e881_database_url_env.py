# -*- coding: utf-8 -*-
"""E881: DATABASE_URL chi lay tu env, khong co DSN mac dinh.

(a) DATABASE_ENABLED=true + thieu DATABASE_URL -> loi ro, exit != 0, thong
    diep chi neu ten bien DATABASE_URL, khong chua DSN/gia tri.
(b) Co DATABASE_URL (gia) -> module dung dung gia tri env.
(c) DATABASE_ENABLED=false + thieu env -> import binh thuong.
(d) database.py khong con chuoi '@localhost:5432' kem mat khau va khong con
    gia tri mac dinh cho DATABASE_URL (kiem bang regex, khong chua mat khau).
Chay bang subprocess python -c import, env dieu khien rieng tung ca.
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

# (a) bat + thieu env -> loi ro, exit != 0, chi neu ten bien, khong DSN
r = _run({"DATABASE_ENABLED": "true"}, IMPORT_CODE)
combined = (r.stdout or "") + (r.stderr or "")
check("(a) DATABASE_ENABLED=true + thieu DATABASE_URL -> exit != 0",
      r.returncode != 0, r.returncode)
check("(a) thong diep loi neu ten bien DATABASE_URL",
      "DATABASE_URL" in combined and "environment variable" in combined, combined[-300:])
check("(a) stdout+stderr khong chua DSN ('://', host, cong)",
      "://" not in combined and "localhost" not in combined and "5432" not in combined,
      combined[-300:])

# (b) co env (gia) -> dung dung gia tri env
r = _run({"DATABASE_ENABLED": "true",
          "DATABASE_URL": "postgresql://u:p@h:5432/d"},
         "import app.models.database as m; "
         "print('ASYNC_OK' if m.ASYNC_DATABASE_URL == "
         "'postgresql+asyncpg://u:p@h:5432/d' else 'ASYNC_BAD')")
check("(b) co DATABASE_URL -> ASYNC_DATABASE_URL dung gia tri env",
      r.returncode == 0 and "ASYNC_OK" in (r.stdout or ""),
      (r.returncode, r.stdout, r.stderr[-300:]))

# (c) tat + thieu env -> import binh thuong
r = _run({"DATABASE_ENABLED": "false"}, IMPORT_CODE)
check("(c) DATABASE_ENABLED=false + thieu env -> import binh thuong",
      r.returncode == 0, (r.returncode, r.stderr[-300:]))

# (d) nguon khong con DSN mac dinh
src = (BACKEND / "app" / "models" / "database.py").read_text(encoding="utf-8")
check("(d) database.py khong con '@localhost:5432'",
      re.search(r"@localhost:5432", src) is None, "")
check("(d) database.py khong con gia tri mac dinh cho DATABASE_URL",
      re.search(r'getenv\(\s*"DATABASE_URL"\s*,', src) is None, "")

print()
print("Passed: %d/%d" % (TOTAL[0] - len(FAILS), TOTAL[0]))
sys.exit(1 if FAILS else 0)
