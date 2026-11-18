# -*- coding: utf-8 -*-
"""KHOAN-KHONG-CO-HOI-LAI-SUA-V1: a data turn stating no period at all
must ask with the generic period menu, not with the unclear-period
question carrying an empty phrase.

T1: no tier-2 reason -> reconcile_with_text returns time_result
{kieu: "khong_co"}; the period gate still asks, and _hoi_ky renders
the generic menu, identical to _hoi_ky(locale, None), in vi/en/ko,
with no empty quotes and no "None".
T2 (regression): khong_ro + a phrase keeps the unclear-period
question with that phrase.
T3 (regression): a real tier-2 reason (tuong_lai, from doi_moc on a
next-week frame) keeps its own question, not the menu.
T4: an inherited period / a chat turn does not ask at all.
No LLM / Groq / MES / DB."""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu-khong-co", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
    "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false", "DATABASE_ENABLED": "false",
})
for _k in ("HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(_k, None)

from app import app as appmod  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:300],))


def resolve(text, frame=None, saved=None, kind="data"):
    # E300B (b): duong song thay SemanticResolver: khung cua phieu (da kiem)
    # -> reconcile_with_text cho time_result + args from/to; ky ke thua tu
    # saved context van qua ctx nhu truoc. Tra ve dang giong cu de gate() dung.
    try:
        ts._khung_luot.set({"thoi_gian": frame} if frame is not None else None)
        plan = {"kind": kind, "entity": "production", "args": {"factory": "FAC01"}}
        if frame is not None:
            plan["khung"] = {"thoi_gian": frame}
        out = ts.reconcile_with_text(plan, text, saved or {})
    finally:
        ts._khung_luot.set(None)
    args = out.get("args") or {}
    params = {}
    if args.get("from") and args.get("to"):
        params["time_range"] = {"from": str(args["from"])[:10], "to": str(args["to"])[:10]}
    return {"time_result": out.get("time_result"), "params": params, "entity": "production"}


def gate(res, frame, kind="data"):
    tr = res.get("time_result")
    tp = {"kind": kind, "entity": res.get("entity"), "args": {},
          "khung": {"thoi_gian": frame or {}}, "time_result": tr}
    pr = (res.get("params") or {}).get("time_range")
    if pr:
        tp["args"] = {"from": pr["from"], "to": pr["to"]}
    return appmod._needs_period_question(tp, {}, time_result=tr)


# T1: no period stated, no tier-2 reason.
_r1 = resolve("s\u1ea3n l\u01b0\u1ee3ng theo line", {"kieu": "khong_co"})
check("T1-1 time_result is {kieu: khong_co}", _r1.get("time_result") == {"kieu": "khong_co"}, _r1.get("time_result"))
check("T1-2 gate still asks", gate(_r1, {"kieu": "khong_co"}) is True)
for _lc in ("vi", "en", "ko"):
    _q = appmod._hoi_ky(_lc, time_result=_r1.get("time_result"))
    _menu = appmod._hoi_ky(_lc, None)
    check("T1-3 %s: question is the generic menu" % _lc, _q == _menu, _q)
    check("T1-4 %s: no empty quotes" % _lc, "\u201c\u201d" not in _q, _q)
    check("T1-5 %s: no None" % _lc, "None" not in _q, _q)

# T2: khong_ro + phrase keeps the unclear-period question with the phrase.
_r2 = resolve("s\u1ea3n l\u01b0\u1ee3ng tu\u1ea7n 3 theo line",
              {"kieu": "khong_ro", "nguyen_van": "tu\u1ea7n 3"})
check("T2-1 time_result keeps hoi_lai khong_ro + phrase",
      _r2.get("time_result") == {"hoi_lai": "khong_ro", "nguyen_van": "tu\u1ea7n 3", "phrase": "tu\u1ea7n 3"},
      _r2.get("time_result"))
check("T2-2 gate still asks", gate(_r2, {"kieu": "khong_ro", "nguyen_van": "tu\u1ea7n 3"}) is True)
for _lc in ("vi", "en", "ko"):
    _q2 = appmod._hoi_ky(_lc, time_result=_r2.get("time_result"))
    check("T2-3 %s: question echoes the phrase" % _lc, "tu\u1ea7n 3" in _q2, _q2)

# T3: a real tier-2 reason (tuong_lai) keeps its own question.
_r3 = resolve("s\u1ea3n l\u01b0\u1ee3ng tu\u1ea7n sau theo line",
              {"kieu": "ky_lich", "don_vi": "tuan", "vi_tri": "sau",
               "ngay_tuan": "thu2", "nguyen_van": "tu\u1ea7n sau"})
check("T3-1 time_result keeps hoi_lai tuong_lai",
      (_r3.get("time_result") or {}).get("hoi_lai") == "tuong_lai", _r3.get("time_result"))
check("T3-2 time_result keeps the phrase",
      (_r3.get("time_result") or {}).get("phrase") == "tu\u1ea7n sau", _r3.get("time_result"))
check("T3-3 gate still asks", gate(_r3, {"kieu": "ky_lich"}) is True)
for _lc in ("vi", "en", "ko"):
    _q3 = appmod._hoi_ky(_lc, time_result=_r3.get("time_result"))
    check("T3-4 %s: own question, not the menu" % _lc, _q3 != appmod._hoi_ky(_lc, None), _q3)
check("T3-5 vi: future question names the future",
      "t\u01b0\u01a1ng lai" in appmod._hoi_ky("vi", time_result=_r3.get("time_result")))
check("T3-6 en: future question names the future",
      "future" in appmod._hoi_ky("en", time_result=_r3.get("time_result")))

# T4a: inherited period -> no ask-back at all.
_r4a = resolve("s\u1ea3n l\u01b0\u1ee3ng theo line \u0111i", None,
               {"last_time_from": "2026-11-01", "last_time_to": "2026-11-30"})
check("T4a-1 no time_result", _r4a.get("time_result") is None, _r4a.get("time_result"))
check("T4a-2 period inherited from saved context",
      (( _r4a.get("params") or {}).get("time_range") or {}).get("from") == "2026-11-01",
      _r4a.get("params"))
check("T4a-3 gate does not ask", gate(_r4a, None) is False)

# T4b: a chat turn -> no ask-back at all.
_r4b = resolve("ch\u00e0o b\u1ea1n", None, kind="chat")
check("T4b-1 no time_result", _r4b.get("time_result") is None, _r4b.get("time_result"))
check("T4b-2 gate does not ask", gate(_r4b, None, kind="chat") is False)

print("DAT %d / %d, SAI %d" % (total - fails, total, fails))
print("%d/%d ca dung" % (total - fails, total))
raise SystemExit(1 if fails else 0)
