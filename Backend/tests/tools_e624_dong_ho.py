# -*- coding: utf-8 -*-
"""E624 clock sweep: run each pure test file twice with a fake VN clock.
Fake clock is injected from outside the product: a sitecustomize.py in a
temp dir patches app.dw.gio_vn.bay_gio / hom_nay at import time. No
Backend/app file is changed. A=04:30 VN, B=10:00 VN, same date.
Usage (from Backend): python3 tests/tools_e624_dong_ho.py --out /tmp/e624.jsonl
"""
import argparse, json, os, re, subprocess, sys, tempfile
SITE = '''
import os, sys, datetime as _dt
_FAKE = os.environ.get("E624_FAKE_VN")
if _FAKE:
    _FIXED = _dt.datetime.fromisoformat(_FAKE)
    _VN = _dt.timezone(_dt.timedelta(hours=7))
    if _FIXED.tzinfo is None:
        _FIXED = _FIXED.replace(tzinfo=_VN)
    import importlib.abc as _abc
    class _F(_abc.MetaPathFinder):
        def find_spec(self, fullname, path=None, target=None):
            if fullname != "app.dw.gio_vn":
                return None
            for _f in list(sys.meta_path):
                if _f is self:
                    continue
                _s = _f.find_spec(fullname, path, target) if hasattr(_f, "find_spec") else None
                if _s is not None:
                    _o = _s.loader.exec_module
                    def _e(_m, _o=_o):
                        _o(_m)
                        _rb, _rh = _m.bay_gio, _m.hom_nay
                        _m.bay_gio = lambda now=None: _FIXED if now is None else _rb(now)
                        _m.hom_nay = lambda now=None: _FIXED.date() if now is None else _rh(now)
                    _s.loader.exec_module = _e
                    return _s
            return None
    sys.meta_path.insert(0, _F())
    import types as _types, importlib.machinery as _mach
    class _G(_abc.MetaPathFinder):
        def find_spec(self, fullname, path=None, target=None):
            if fullname != "app.ai.groq_keys":
                return None
            _spec = _mach.ModuleSpec(fullname, _GLoader())
            return _spec
    class _GLoader:
        def create_module(self, spec):
            return None
        def exec_module(self, mod):
            async def _nope(*a, **k):
                raise RuntimeError("groq_keys stub: no live LLM in sweep")
            def _nope_sync(*a, **k):
                raise RuntimeError("groq_keys stub: no live LLM in sweep")
            mod.GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
            mod.has_keys = lambda: False
            mod.chat_async = _nope
            mod.chat_sync = _nope_sync
            mod._chat_async_groq = _nope
            mod._chat_sync_groq = _nope_sync
            mod._is_claude_provider = lambda *a, **k: False
            mod.soonest_wait = lambda: 0.0
            mod.status = lambda: {}
            mod.keys_overview = lambda: []
    sys.meta_path.insert(0, _G())
'''
CLOCK_RE = re.compile(r"gio_vn|bay_gio|hom_nay|datetime\.now|date\.today|time\.time")
SUM_RE = re.compile(r"(DAT|CO LOI|HONG)[^0-9]*?(\d+)\s+loi\s*/\s*(\d+)\s+ca")
LOI_RE = re.compile(r"(DAT|CO LOI|HONG)[^0-9]*?(\d+)\s+loi")

def run_once(fake_dir, path, fake_iso, timeout):
    env = dict(os.environ)
    env["E624_FAKE_VN"] = fake_iso
    env["PYTHONPATH"] = fake_dir + os.pathsep + env.get("PYTHONPATH", "")
    try:
        p = subprocess.run([sys.executable, path], cwd=os.path.dirname(os.path.dirname(path)), env=env, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return None, "TIMEOUT"

def summary(out):
    m = SUM_RE.findall(out)
    if m:
        s, f, t = m[-1]
        return [s, int(f), int(t)]
    m = LOI_RE.findall(out)
    if m:
        s, f = m[-1]
        return [s, int(f), -1]
    lines = [x.strip() for x in out.strip().splitlines() if x.strip()]
    return ["NO_SUMMARY", -1, -1, lines[-1][:200] if lines else ""]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tests-dir", default=os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--date", default="2026-11-19")
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--clock-only", action="store_true")
    ap.add_argument("--files", nargs="*", default=None)
    a = ap.parse_args()
    names = a.files if a.files else sorted(f for f in os.listdir(a.tests_dir) if f.startswith("test_") and f.endswith(".py"))
    with tempfile.TemporaryDirectory(prefix="e624_fake_") as fd:
        open(os.path.join(fd, "sitecustomize.py"), "w", encoding="utf-8").write(SITE)
        with open(a.out, "a", encoding="utf-8") as fh:
            for name in names:
                path = os.path.join(a.tests_dir, name)
                if not os.path.isfile(path):
                    continue
                text = open(path, encoding="utf-8", errors="ignore").read()
                if a.clock_only and not CLOCK_RE.search(text):
                    continue
                if re.search(r"docker\s+run|docker\.run", text):
                    fh.write(json.dumps({"file": name, "verdict": "BO", "reason": "needs docker"}, ensure_ascii=False) + "\n")
                    print(name, "BO docker", flush=True)
                    continue
                rc_a, out_a = run_once(fd, path, a.date + "T04:30:00+07:00", a.timeout)
                rc_b, out_b = run_once(fd, path, a.date + "T10:00:00+07:00", a.timeout)
                sa, sb = summary(out_a), summary(out_b)
                if rc_a is None or rc_b is None:
                    verdict = "TIMEOUT"
                elif sa[0] != "NO_SUMMARY" and sb[0] != "NO_SUMMARY":
                    verdict = "LECH" if (sa[1], sa[2]) != (sb[1], sb[2]) else "GIONG"
                else:
                    verdict = "LECH" if rc_a != rc_b else "GIONG"
                rec = {"file": name, "verdict": verdict, "rc_a": rc_a, "rc_b": rc_b, "sum_a": sa, "sum_b": sb, "tail_a": out_a.strip().splitlines()[-1][:300] if out_a.strip() else "", "tail_b": out_b.strip().splitlines()[-1][:300] if out_b.strip() else ""}
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                fh.flush()
                print(name, verdict, sa, sb, "rc", rc_a, rc_b, flush=True)

if __name__ == "__main__":
    main()
