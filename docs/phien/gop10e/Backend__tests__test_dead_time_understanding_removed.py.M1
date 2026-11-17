# -*- coding: utf-8 -*-
"""Dead-code removal guard: time_understanding is gone, its ontology key is
gone, and the live spec prompt is byte-identical to the base commit.

The tier-1 time-understanding module (Backend/app/planner/
time_understanding.py: build_prompt, understand_time and its helpers) had no
caller on the real chat path: the live /analyze path understands time inside
tool_selector's single one-brain call. Its only reader of the ontology key
khung.thoi_gian_huong_dan was the same module, so the key goes with it.
The live time table khung.thoi_gian_kieu stays: tool_selector, hieu_cau,
prompt_build and the ticket code still render it.

Run: python tests/test_dead_time_understanding_removed.py (from Backend).
"""
import hashlib
import importlib.util
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(TESTS_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.planner import prompt_build as pb  # noqa: E402
from app.planner.domain_registry import get_registry  # noqa: E402

fails = 0
cases = 0


def check(name, cond, extra=""):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)
    else:
        print("DUNG", name)


# sha256 of the prompt built on the base commit (cd29c647), before removal.
# The prompt embeds vi/en/ko time examples from khung.thoi_gian_kieu.
BASE_PROMPT_SHA256 = "f880f695ecc32baef620bed6fe21a12779ee615407f5db2568f5246fe9caabb6"
BASE_TIME_EXAMPLES_SHA256 = "c6fed34023340b3e4188834b6672cf8ae7c5f9a1d5e6e1d8271c9e916bc01eb3"

# The 14 classification rules deleted from ontology.yaml
# (khung.thoi_gian_huong_dan); none of them may reach the prompt.
DELETED_INSTRUCTIONS = [
    "classify time phrase only",
    "return JSON frame",
    "copy *_nguyen_van exactly",
    "never invent numbers",
    "enum values only",
    "no time: khong_co",
    "absolute day/month/year numbers (5/10, month 9, year 2025): ngay_ten, never ky_lich",
    "start of week/month/quarter/year: ky_lich with vi_tri=nay",
    "weekday name (Monday, Tuesday): ky_lich don_vi=tuan vi_tri=nay",
    "counted past span (last 2 weeks, last 1 month): gan_day, so_nguyen_van keeps its unit",
    "bare latest with no number (gan nhat, latest, choegeun gyeolgwa): latest_day_with_data",
    "morning until now (sang gio, this morning): trong_ngay bat_dau=dau_ca ket_thuc=bay_gio",
    "hour with day-part (6h sang, 7am, 8am): bat_dau=gio, copy the whole hour phrase",
    "before last (the month before last, hom kia): vi_tri=truoc_nua",
]

# --- 1. ontology key is gone, live table stays ---------------------------
doc = getattr(get_registry(), "_doc", None) or {}
khung = doc.get("khung") or {}
check("ontology has no thoi_gian_huong_dan key", "thoi_gian_huong_dan" not in khung)
check("ontology still has the live thoi_gian_kieu table",
      isinstance(khung.get("thoi_gian_kieu"), dict) and "ky_lich" in khung["thoi_gian_kieu"])
with open(os.path.join(BACKEND_DIR, "app", "config", "ontology.yaml"), encoding="utf-8") as fh:
    raw_yaml = fh.read()
check("ontology.yaml text has no thoi_gian_huong_dan", "thoi_gian_huong_dan" not in raw_yaml)

# --- 2. module is gone, nothing in app/ references it --------------------
check("time_understanding module is gone",
      importlib.util.find_spec("app.planner.time_understanding") is None)
try:
    import app.planner.time_understanding  # noqa: F401
    gone = False
except ImportError:
    gone = True
check("importing time_understanding raises ImportError", gone)
app_root = os.path.join(BACKEND_DIR, "app")
stale = []
for root, _dirs, files in os.walk(app_root):
    if "__pycache__" in root:
        continue
    for fn in files:
        if not fn.endswith(".py"):
            continue
        p = os.path.join(root, fn)
        with open(p, encoding="utf-8", errors="ignore") as fh:
            src = fh.read()
        if "time_understanding" in src or "thoi_gian_huong_dan" in src:
            stale.append(os.path.relpath(p, BACKEND_DIR))
check("no app module references the deleted module or key", not stale, str(stale))

# --- 3. live prompt byte-identical to base -------------------------------
prompt = pb.build_system_prompt()
check("built prompt is byte-identical to base",
      hashlib.sha256(prompt.encode("utf-8")).hexdigest() == BASE_PROMPT_SHA256,
      "chars=%d" % len(prompt))
examples = pb.time_examples_text()
check("time_examples section is byte-identical to base",
      hashlib.sha256(examples.encode("utf-8")).hexdigest() == BASE_TIME_EXAMPLES_SHA256)
# The live builder renders one example per kind (all vi, the first of each
# kind) plus the contrast groups (vi/ko); it renders no en time example.
# That is pre-existing builder behaviour, unchanged by this removal, so the
# byte-identical sha256 above is the vi/en/ko proof: the full prompt string
# (vi + ko examples, English spec rules) is unchanged.
for lang, sample in (("vi", "sản lượng tuần trước của nhà máy"),
                     ("ko", "9월 생산 실적")):
    check("time_examples still carries the %s example" % lang, sample in examples)
check("time_examples keeps its English header", "thoi_gian examples:" in examples)
leaked = [s for s in DELETED_INSTRUCTIONS if s in prompt]
check("no deleted instruction reaches the prompt", not leaked, str(leaked))

print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, cases))
sys.exit(1 if fails else 0)
