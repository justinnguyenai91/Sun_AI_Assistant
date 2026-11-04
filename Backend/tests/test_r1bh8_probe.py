# -*- coding: utf-8 -*-
"""MUSE-R-1BH8 cross-review probe (offline, no LLM / DB / Redis): how the thoi_gian prompt block is rendered.

Questions from the task (verdicts in XONG.txt):
  Q1 Does any renderer still print ontology metadata as a field the model can copy back as a key?
     Every kind in ontology.khung.thoi_gian_kieu must get a "text: " line listing exactly its
     nguyen_van_cho_phep values, and every other rendered "name=" / "name.sub=" token in the live
     block must be a real checkable field of that kind (from the ontology spec minus metadata).
     The second renderer of the same table, time_understanding.build_prompt, is checked too.
  Q2 The plan cache key (tool_selector._khoa_cache) must be shown to ignore the prompt text, so a
     plan built with the old prompt can still be served after deploy; the harm is bounded by the
     cache TTL, which is recorded here. Full-prompt size (< 12000) is covered by test_1b3 C2.
  Q3 The strict frame check must drop a thoi_gian carrying any of the newly copyable stray keys
     ("text", "khung_con", "nguyen_van_cho_phep" at the top level, "text" inside ngay), while the
     good "Sang gio" frame is kept. (K10 itself and its two mutations are verified separately.)
  Q4 Whether the live model obeys the new wording cannot be checked offline: no case here claims it.
Run: python tests/test_r1bh8_probe.py (from Backend, venv python). Last line "DAT/HONG - loi / ca".
"""
import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

os.environ.update({
    "BACKEND": "groq", "API_KEYS": "test-key-r1bh8", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true",
    "DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "GROQ_API_KEYS": "gsk_fake_r1bh8",
})
for k in ("ONE_BRAIN", "CONTEXT_TURNS", "CONTEXT_TOKEN_CAP", "HIEU_CAU_KHUNG", "HIEU_CAU_THOI_GIAN",
          "TOOL_SCHEMA_CACHE_TTL"):
    os.environ.pop(k, None)

from app.planner import time_understanding as tu  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.domain_registry import get_registry  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402

ERRORS = []
COUNT = [0]


def check(name, ok, detail=""):
    COUNT[0] += 1
    if not ok:
        ERRORS.append(name)
        print("SAI %s %s" % (name, detail))


bang = ((getattr(get_registry(), "_doc", None) or {}).get("khung") or {}).get("thoi_gian_kieu") or {}
block = ts._khoi_thoi_gian_prompt()
lines = block.split("\n")
dong_lines = [ln for ln in lines if ln.startswith("%s: " % next(iter(bang)))] if bang else []
dong_line = dong_lines[0] if dong_lines else ""
segments = {}
for seg in dong_line.split(" | "):
    if ": " in seg:
        segments[seg.split(": ", 1)[0]] = seg

# ---- Q1: the live block -------------------------------------------------
check("P1_table_present", isinstance(bang, dict) and len(bang) >= 5, "kinds=%s" % list(bang))
check("P1_no_metadata_key_in_live_block", "nguyen_van_cho_phep" not in block, block[:300])
check("P1_khung_con_never_a_field", "khung_con=" not in block and "khung_con." not in block, block[:300])
print("NOTE khung_con token form: %s" % ("khung_con(" if "khung_con(" in block else "absent"))
METADATA = ("khung_con", "examples", "nguyen_van_cho_phep")
for kieu, dac in bang.items():
    dac = dac if isinstance(dac, dict) else {}
    nv = dac.get("nguyen_van_cho_phep")
    seg = segments.get(kieu, "")
    ok_text = isinstance(nv, list) and bool(nv) and ("text: " + ", ".join(str(x) for x in nv)) in seg
    check("P1_text_line_%s" % kieu, ok_text, seg[:200])
    real_fields = {k for k in dac if k not in METADATA}
    rendered = set()
    for part in seg.split("; "):
        part = part.split(": ", 1)[-1] if part.startswith(kieu + ": ") else part
        m = re.match(r"([a-z_]+)(?:\.[a-z_]+)?=", part.strip())
        if m:
            rendered.add(m.group(1))
    check("P1_fields_real_%s" % kieu, rendered <= real_fields,
          "rendered=%s real=%s" % (sorted(rendered), sorted(real_fields)))

# ---- Q1: the second renderer of the same ontology table -----------------
dead_prompt = tu.build_prompt("san luong tuan truoc")
check("P1_time_understanding_prompt_has_no_metadata_field",
      "nguyen_van_cho_phep" not in dead_prompt, dead_prompt[:400])
print("NOTE time_understanding.build_prompt renders metadata as field: %s"
      % ("nguyen_van_cho_phep=" in dead_prompt))

# ---- Q2: cache key / TTL / size -----------------------------------------
key_before = ts._khoa_cache("cau hoi thu", {}, "vi")
_original_block_fn = ts._khoi_thoi_gian_prompt
try:
    ts._khoi_thoi_gian_prompt = lambda: "A COMPLETELY DIFFERENT TIME BLOCK"
    key_after = ts._khoa_cache("cau hoi thu", {}, "vi")
finally:
    ts._khoi_thoi_gian_prompt = _original_block_fn
check("P2_cache_key_ignores_prompt_text", key_before == key_after, "%s vs %s" % (key_before, key_after))
check("P2_cache_ttl_default_600", ts.CACHE_TTL == 600, "CACHE_TTL=%s" % ts.CACHE_TTL)
check("P2_block_nonempty_bounded", 0 < len(block) < 3000, "block_chars=%d" % len(block))
check("P2_law_line_once", block.count("ngay has only its listed keys") == 1, block[:200])
print("NOTE block_chars=%d CACHE_TTL=%s" % (len(block), ts.CACHE_TTL))

# ---- Q3: strict check against the newly copyable stray keys --------------
q = "Sáng giờ sản lượng line của TMS nào năng suất nhất nhỉ ?"
good = {"kieu": "trong_ngay", "nguyen_van": "Sáng giờ", "ngay": {"vi_tri": "nay"},
        "bat_dau": "dau_ngay_lam_viec", "ket_thuc": "bay_gio"}


def kept_time(tg):
    obj = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"},
           "khung": {"loai_cau": "data", "cum_ky_nguyen_van": "Sáng giờ", "thoi_gian": tg}}
    return (kiem_khung(obj, q, {}) or {}).get("thoi_gian")


check("P3_good_frame_kept", (kept_time(good) or {}).get("kieu") == "trong_ngay", str(kept_time(good)))
for name, extra in (("text_key", {"text": "Sáng giờ"}),
                    ("metadata_key", {"nguyen_van_cho_phep": "nguyen_van"}),
                    ("khung_con_key", {"khung_con": "ky_lich"})):
    check("P3_stray_top_%s_dropped" % name, kept_time(dict(good, **extra)) is None,
          str(kept_time(dict(good, **extra))))
bad_ngay = dict(good, ngay=dict(good["ngay"], text="Sáng giờ"))
check("P3_stray_text_in_ngay_dropped", kept_time(bad_ngay) is None, str(kept_time(bad_ngay)))

print("%s - %d loi / %d ca" % ("DAT" if not ERRORS else "HONG", len(ERRORS), COUNT[0]))
sys.exit(1 if ERRORS else 0)
