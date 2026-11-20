# -*- coding: utf-8 -*-
"""E849 V3 - no test in Backend/tests may point at the prod DB.

Static scan of every file Backend/tests/**/*.py (no fixtures, no
imports, no DB connection). Keeps the two V1 rules (ban the prod port
string 15432; ban setdefault DATABASE_URL pointing at a DSN) and adds
a scan for password DSNs of the form <scheme>://<user>:<pass>@<host>/<db>
matching one of 3 prod signals: (a) user is the prod DB role; (b)
host:port is the DB service in Sun docker-compose (host 'postgres',
port 5432) or port 15432; (c) DB path is the prod DB name ('/sun_mes')
with a password that is not obviously fake.

Why not ban every password DSN outright: S2 counted ~228 test files
using fake DSNs of the form u:p@ (fake user, fake host, fake DB) - a
flat ban would be a sweeping change outside this scope; if GS wants a
flat ban that is a separate round.

'Obviously fake' (only for (c)): the password, after % decoding
(unquote) and lowercasing, contains one of the markers in
_FAKE_PASSWORD_MARKERS (only markers that read as placeholders, never
a realistic-looking password).

Exemption by LINE CONTENT, not by file: only the two fixture lines in
test_ra_soat.py that the rewrite-DSN check must carry in prod form
(lines 285 and 288 today) are exempt - and only when the line number
AND that line's own markers are present (see _EXEMPT_LINE_MARKERS).
A new line in the same file is still scanned. The markers name no
password and no DSN.

Violation report: only file:line + signal name (a/b/c), NEVER the DSN
or password (also in XONG, logs and test failure output).

Self-scan: prod names and DSN samples in this file are built by
joining fragments or _join(...) so this file holds no verbatim banned
sample.

Run: python tests/test_e849_no_prod_db_port.py (from Backend).
"""
import os
import re
import sys
from urllib.parse import unquote

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("FAIL ", name, "" if got is None else "-> %r" % (got,))


def _join(*parts):
    return "".join(parts)


# Banned strings in V1: joined so this file holds no verbatim banned string.
_BANNED_PORT = ":" + "15432"
_BANNED_SETDEFAULT = "setdefault(" + '"DATABASE_URL"'

# Prod signals: joined so this file holds no verbatim prod name.
_PROD_USER = "sun_" + "user"
_PROD_HOST = "post" + "gres"
_PROD_PORT = "5432"
_PROD_DB = "sun_" + "mes"
_FAKE_PASSWORD_MARKERS = ("fake", "test", "example", "dummy", "changeme",
        "placeholder", "xxx", "password", "p@ss")
_DSN_RE = re.compile('[a-z][a-z0-9+.-]*://[^ " \'<>]+')
_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))

# Per-line exemption: file test_ra_soat.py, line number -> markers that
# must all be present in that exact line. Line 285 writes the prod-form
# fixture into a temp env file for dsn_tu_env; line 288 is the expected
# rewritten DSN. No marker holds a password or a DSN.
_EXEMPT_FILE = "test_ra_soat.py"
_EXEMPT_LINE_MARKERS = {285: ("DATABASE_URL=", "X=1"), 288: ("d ==", "25999")}


def _is_exempt_line(filename, lineno, line):
    """True only for a known fixture line: right file, right line number,
    and every marker of that line present in the line content."""
    if filename != _EXEMPT_FILE:
        return False
    markers = _EXEMPT_LINE_MARKERS.get(lineno)
    if markers is None:
        return False
    return all(marker in line for marker in markers)


def _check_dsn(line):
    """Prod signals {'a', 'b', 'c'} of password DSNs in one line.
    Scans EVERY DSN in the line, not only the first one."""
    signals = set()
    for match in _DSN_RE.finditer(line):
        rest = match.group(0).split("://", 1)[1]
        parts = rest.split("/", 1)
        authority = parts[0]
        db = parts[1].split("?", 1)[0].split("/")[0] if len(parts) > 1 else ""
        if "@" not in authority:
            continue
        credentials, host = authority.rsplit("@", 1)
        if ":" not in credentials:
            continue
        user, password = credentials.split(":", 1)
        if not password:
            continue
        if user == _PROD_USER:
            signals.add("a")
        if ":" in host:
            host_name, port = host.rsplit(":", 1)
            if port.isdigit() and (port == _BANNED_PORT[1:]
                                   or (host_name == _PROD_HOST and port == _PROD_PORT)):
                signals.add("b")
        if db == _PROD_DB:
            decoded = unquote(password).lower()
            if not any(marker in decoded for marker in _FAKE_PASSWORD_MARKERS):
                signals.add("c")
    return signals


_port_violations = []
_setdefault_violations = []
_dsn_violations = {"a": [], "b": [], "c": []}
for _root, _dirs, _files in os.walk(_TESTS_DIR):
    _dirs.sort()
    for _name in sorted(_files):
        if not _name.endswith(".py"):
            continue
        _path = os.path.join(_root, _name)
        with open(_path, encoding="utf-8", errors="ignore") as _f:
            for _lineno, _line in enumerate(_f, 1):
                _rel = os.path.relpath(_path, _TESTS_DIR)
                if _BANNED_PORT in _line:
                    _port_violations.append("%s:%d" % (_rel, _lineno))
                if _BANNED_SETDEFAULT in _line and "://" in _line:
                    _setdefault_violations.append("%s:%d" % (_rel, _lineno))
                if not _is_exempt_line(_name, _lineno, _line):
                    for _signal in sorted(_check_dsn(_line)):
                        _dsn_violations[_signal].append("%s:%d (%s)" % (_rel, _lineno, _signal))

check("no banned prod DB port string in Backend/tests/**/*.py",
      not _port_violations, _port_violations[:5])
check("no setdefault DATABASE_URL pointing at a DSN in Backend/tests/**/*.py",
      not _setdefault_violations, _setdefault_violations[:5])
check("no DSN with prod DB user password (a)",
      not _dsn_violations["a"], _dsn_violations["a"][:5])
check("no DSN pointing at prod DB host:port (b)",
      not _dsn_violations["b"], _dsn_violations["b"][:5])
check("no DSN pointing at prod DB (c)",
      not _dsn_violations["c"], _dsn_violations["c"][:5])

# Self-checks for _check_dsn on joined samples (no verbatim sample).
_prod_sample = _join("postgresql+asyncpg://", "sun_", "user", ":", "abc", "@",
                     "post", "gres", ":5432", "/sun_", "mes")
check("S2 mutation (i): full prod DSN flagged a+b+c",
      _check_dsn(_prod_sample) == {"a", "b", "c"})
check("mutation (ii): port 15432 flagged (b)",
      _check_dsn(_join("postgresql://", "x", ":", "y", "@", "127.0.0.1:",
                       "15432", "/d")) == {"b"})
check("mutation (iii): plain fake DSN not flagged",
      _check_dsn(_join("postgresql://", "x", ":", "y", "@", "localhost",
                       "/x")) == set())
check("obviously fake password on prod DB not flagged (c)",
      _check_dsn(_join("postgresql://", "u", ":", "PwFake", "123", "@", "h",
                       "/sun_", "mes")) == set())
check("prod DB user flagged even with fake password (a)",
      _check_dsn(_join("postgresql://", "sun_", "user", ":", "%s", "@",
                       "127.0.0.1:1", "/other_db")) == {"a"})
check("rewrite-fixture sample flagged if in another file (b)",
      _check_dsn(_join("postgresql+asyncpg://", "u", ":", "p%40ss", "@",
                       "post", "gres", ":5432", "/sun_", "mes")) == {"b"})
check("DSN without password not flagged",
      _check_dsn("postgresql://h:5432/d") == set())
check("S2 mutation (1): full prod DSN on a non-exempt line is still flagged",
      _check_dsn(_prod_sample) == {"a", "b", "c"}
      and not _is_exempt_line(_EXEMPT_FILE, 999, _prod_sample)
      and not _is_exempt_line(_EXEMPT_FILE, 285, _prod_sample))
_line_285 = _join('f.write("X=1', "\\nDATABASE_URL=", '...")')
_line_288 = _join('d == "', "x", "25999", '"')
check("S2 mutation (1): exempt lines need their own markers and line number",
      _is_exempt_line(_EXEMPT_FILE, 285, _line_285)
      and _is_exempt_line(_EXEMPT_FILE, 288, _line_288)
      and not _is_exempt_line(_EXEMPT_FILE, 285, 'f.write("DATABASE_URL=...")')
      and not _is_exempt_line("test_other.py", 285, _line_285))
check("S2 mutation (2): second DSN in one line is scanned (fake first, prod second)",
      _check_dsn(_join("postgresql://", "x", ":", "y", "@", "localhost", "/x",
                       " ", "postgresql+asyncpg://", "sun_", "user", ":", "abc",
                       "@", "post", "gres", ":5432", "/sun_", "mes")) == {"a", "b", "c"})
check("S2 mutation (2): first DSN in one line is scanned (prod first, fake second)",
      _check_dsn(_join("postgresql+asyncpg://", "sun_", "user", ":", "abc",
                       "@", "post", "gres", ":5432", "/sun_", "mes",
                       " ", "postgresql://", "x", ":", "y", "@", "localhost",
                       "/x")) == {"a", "b", "c"})

print("E849-NO-PROD-DB-PORT: %d/%d cases passed" % (total - fails, total))
print("PASS - 0 failures / %d cases" % total if not fails else "FAIL - %d failures / %d cases" % (fails, total))
print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
