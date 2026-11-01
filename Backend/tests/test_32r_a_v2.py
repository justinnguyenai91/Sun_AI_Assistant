# -*- coding: utf-8 -*-
"""MUSE-32R-a round 2 (PHAN-HOI-v2): every tier-2 HoiLai reason gets its own
period question, and a failed doi_moc never leaves a time_window behind.

Reason list is NOT hand-copied: it is enumerated from the AST of
planner/kieu_thoi_gian.py (every HoiLai(...) call). A new reason added to
tier 2 without an ontology table row turns this suite red. No Groq / MES / DB."""
import ast
import io
import os
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu-32r-v2", "RATE_LIMIT": "100000",
    "ALLOW_ORIGINS": "http://localhost", "PORT": "8000", "REDIS_ENABLED": "false",
    "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false", "DATABASE_ENABLED": "false",
})
for _k in ("HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN"):
    os.environ.pop(_k, None)

from app import app as appmod  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.yaml_chat import nap_chat  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:300],))


def reasons_from_code():
    src = open(os.path.join(BACKEND, "app", "planner", "kieu_thoi_gian.py"), encoding="utf-8").read()
    out = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "HoiLai":
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                out.add(node.args[0].value)
    return out


def table_from_ontology():
    with open(os.path.join(BACKEND, "app", "config", "ontology.yaml"), encoding="utf-8") as f:
        doc = nap_chat(f) or {}
    return (doc.get("khung") or {}).get("thoi_gian_hoi_lai") or {}


GENERIC = "hoi_ky_khong_ro"
reasons = reasons_from_code()
table = table_from_ontology()
check("v2-1 tier-2 reasons enumerated from AST (non-empty)", bool(reasons), reasons)
check("v2-2 ontology table covers exactly the tier-2 reasons", set(table) == reasons,
      "missing=%r extra=%r" % (sorted(reasons - set(table)), sorted(set(table) - reasons)))
for ma in sorted(set(table.values())):
    check("v2-3 template %s exists in khung_tra_loi" % ma, ma in ktl._CAU)
    if ma in ktl._CAU:
        check("v2-4 template %s has vi/en/ko text" % ma,
              len(ktl._CAU[ma]) == 3 and all(isinstance(x, str) and x.strip() for x in ktl._CAU[ma]))
for lc in ("vi", "en", "ko"):
    menu = appmod._hoi_ky(lc)
    texts = {}
    for r in sorted(reasons):
        q = appmod._hoi_ky(lc, time_result={"hoi_lai": r, "phrase": "sáng giờ", "nguyen_van": "sáng giờ"})
        texts[r] = q
        check("v2-5 %s: %s asks its own question, not the generic menu" % (lc, r),
              isinstance(q, str) and q.strip() and q != menu, q)
    own = {r: q for r, q in texts.items() if table.get(r) != GENERIC}
    check("v2-6 %s: own-question reasons ask distinct things" % lc, len(set(own.values())) == len(own), own)
    gen = ktl.cau(GENERIC, lc, phrase="sáng giờ")
    check("v2-7 %s: broken-frame reasons share the generic question with the phrase" % lc,
          all(texts[r] == gen for r in reasons if table.get(r) == GENERIC))
    check("v2-8 %s: khong_ro echoes the phrase" % lc, "sáng giờ" in texts.get("khong_ro", ""))
    unmapped = appmod._hoi_ky(lc, time_result={"hoi_lai": "ly_do_moi_chua_map", "phrase": "sáng giờ"})
    check("v2-9 %s: unmapped reason falls back to generic, not the menu" % lc, unmapped == gen, unmapped)

def reconcile(text, tg):
    os.environ["HIEU_CAU_THOI_GIAN"] = "bat"
    try:
        ts._khung_luot.set({"thoi_gian": tg})
        t = ts.tool_by_name("san_luong")
        plan = {"kind": "data", "tool": "san_luong", "entity": t["entity"], "args": {"factory": "TMS"}}
        return ts.reconcile_with_text(plan, text, {})
    finally:
        ts._khung_luot.set(None)
        os.environ.pop("HIEU_CAU_THOI_GIAN", None)


p1 = reconcile("sản lượng hôm qua từ đầu ca tới hết ca",
               {"kieu": "trong_ngay", "nguyen_van": "từ đầu ca hôm qua tới hết ca",
                "ngay": {"vi_tri": "truoc"}, "bat_dau": "dau_ca", "ket_thuc": "het_ca"})
check("v2-10 het_ca_la: time_result carries hoi_lai", (p1.get("time_result") or {}).get("hoi_lai") == "het_ca_la", p1.get("time_result"))
check("v2-11 het_ca_la: no time_window alongside hoi_lai", "time_window" not in (p1.get("args") or {}), p1.get("args"))
p2 = reconcile("sản lượng từ đầu ngày làm việc hôm qua tới giờ",
               {"kieu": "trong_ngay", "nguyen_van": "từ đầu ngày làm việc hôm qua tới giờ",
                "ngay": {"vi_tri": "truoc"}, "bat_dau": "dau_ngay_lam_viec", "ket_thuc": "bay_gio"})
check("v2-12 khung_nhieu_ngay: time_result carries hoi_lai", (p2.get("time_result") or {}).get("hoi_lai") == "khung_nhieu_ngay", p2.get("time_result"))
check("v2-13 khung_nhieu_ngay: no time_window alongside hoi_lai", "time_window" not in (p2.get("args") or {}), p2.get("args"))
# Feedback note: dau_ngay_lam_viec resolves to ISO 06:00, and the day comes
# from the frame (not from cutting a failed mark at 06:00).
w = ts._time_window_for_frame({"kieu": "trong_ngay", "nguyen_van": "từ đầu ngày làm việc tới giờ",
                                "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ngay_lam_viec", "ket_thuc": "bay_gio"},
                               None, date(2026, 10, 21))
check("v2-14 dau_ngay_lam_viec -> ISO 06:00 start", (w or {}).get("start") == "2026-10-21T06:00+07:00", w)
w2 = ts._time_window_for_frame({"kieu": "trong_ngay", "nguyen_van": "từ đầu ngày làm việc hôm qua tới giờ",
                                 "ngay": {"vi_tri": "truoc"}, "bat_dau": "dau_ngay_lam_viec", "ket_thuc": "bay_gio"},
                                None, date(2026, 10, 21))
check("v2-15 failed mark: day comes from the frame (yesterday), not a mark cut", (w2 or {}).get("day") == "2026-10-20", w2)

print("DAT %d / %d, SAI %d" % (total - fails, total, fails))
raise SystemExit(1 if fails else 0)
