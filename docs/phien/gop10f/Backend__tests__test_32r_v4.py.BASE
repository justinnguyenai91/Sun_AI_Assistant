# -*- coding: utf-8 -*-
"""3.2-R round 4 (MUSE-32R-V4): the time tier against REAL LLM frames.

The first three rounds were only tested with clean hand-written frames. Round 4
replays the 120 frames a real Groq run actually produced on 2026-11-01
(tests/du_lieu/frames_real_llm_20261101.json, copied from the task package)
through kiem_khung_thoi_gian + doi_moc, with the context of each sentence in
tests/du_lieu/cau_kieu_thoi_gian.yaml, and compares against ket_qua / hoi_lai.

Gate on the OLD real frames: 0 silent-wrong results (a mark that differs from
the expected one without asking back). Sentences whose real frame carries no
usable time information at all (kieu khong_ro / khong_co, or a missing
sub-frame) cannot be repaired by the deterministic tier alone; they depend on
the new prompt (part A) and MUST come out as an ask-back here, never silently
wrong. Those sentences are listed in PROMPT_DEPENDENT.

Parts:
  R1 replay of the 120 real frames (per-language score, silent-wrong count)
  R2 prompt part A: every taught shape has vi/en/ko examples in the built
     prompt, and the prompt carries the classification rules
  R3 hand-built dirty-string cases for the shared parsers (part B)
  R4 determinism: same frame twice -> same result (part C)
  R5 round 2 (S2 real re-measurement): relative-day words decide vi_tri,
     day-parts missing from the frame, empty frames with a certain phrase,
     invented calendar-day frames, and the 00:09 not-yet-in-shift ask-back
  R6 round 3 (S2 real re-measurement): shift evidence the frame dropped
     (class 9), hour ranges behind empty frames (class 5b), and the prompt
     instructions assembled from the ontology declaration

Run: python tests/test_32r_v4.py (from Backend). Prints "SAI <name>" per red case.
"""
import copy
import io
import json
import logging
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
logging.disable(logging.CRITICAL)

import yaml  # noqa: E402

from app.planner import hieu_cau as hc  # noqa: E402
from app.planner import kieu_thoi_gian as KT  # noqa: E402
from app.planner import time_understanding as TU  # noqa: E402

VN = timezone(timedelta(hours=7))
HOM_NAY = date(2026, 10, 21)  # Wednesday, the yaml default context
BAY_GIO = "10:30"

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (str(got)[:300],))


# ---------------------------------------------------------------- fake shift calendar (same fixture as the tier-2 acceptance suite)
def _utc(ngay, hhmm):
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return datetime(ngay.year, ngay.month, ngay.day, h, m, tzinfo=VN).astimezone(timezone.utc)


def _seg(line, ca_ma, ca_ten, tu, den, ngay):
    a, b = _utc(ngay, tu), _utc(ngay, den)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": ngay.isoformat(), "state": "RUNNING",
            "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}},
            "shift": {"code": ca_ma, "name": ca_ten},
            "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


def _lich_8h():
    from app.ai import lich_ca
    out = {}
    d = date(2026, 10, 18)
    while d <= date(2026, 10, 22):
        out[d] = lich_ca.doan_tu_api([_seg("CA01", "D001001", "SHIFT 1", "08:00", "17:00", d),
                                      _seg("CA01", "D001002", "SHIFT 2", "20:00", "05:00", d)], d)
        d += timedelta(days=1)
    return out


LICH = {"LICH_8H": _lich_8h(),
        "LICH_TRONG": {HOM_NAY: {"doan": [], "dau_ca_ngay_lich": [], "ghi_chu": []}},
        "LICH_LOI": {HOM_NAY: {"_loi": "mes"}}}


def _hh(d, gio):
    return datetime(d.year, d.month, d.day, int(gio[:2]), int(gio[3:5]), tzinfo=VN)


def _run_frame(frame, cau, bc):
    hn = date.fromisoformat(bc["hom_nay"]) if bc.get("hom_nay") else HOM_NAY
    bg = _hh(hn, bc.get("bay_gio") or BAY_GIO)
    loai = bc.get("loai_so", "san_xuat")
    kw = {"lich": LICH[bc["lich"]]} if bc.get("lich") else {}
    cleaned = hc.kiem_khung_thoi_gian(copy.deepcopy(frame), cau)
    return KT.doi_moc(cleaned, hn, bg, loai, **kw)


def _matches(result, exp):
    if not isinstance(result, dict):
        return False
    if str(result.get("from"))[:10] != exp["from"] or str(result.get("to"))[:10] != exp["to"]:
        return False
    if "gio_tu" in exp and not (result.get("gio_tu") and str(result["gio_tu"])[:5] == exp["gio_tu"]):
        return False
    if "gio_den" in exp and not (result.get("gio_den") and str(result["gio_den"])[:5] == exp["gio_den"]):
        return False
    if exp.get("khong_gio_tu") and result.get("gio_tu") not in (None, ""):
        return False
    return True


# ---------------------------------------------------------------- R1: replay the 120 real frames
# Sentences whose real frame has no usable time content (kieu khong_ro /
# khong_co, or the sub-frame is missing entirely): only the new prompt (part A)
# can fix the frame itself, so here they must ask back, never answer silently.
PROMPT_DEPENDENT = {
    "sản lượng ngày 21/10",            # frame was khong_ro, no phrase kept
    "lỗi ngày 5/10",                  # frame was khong_ro
    "san luong ngay 22/10",           # frame was khong_ro
    "doanh số ngày 21/12",            # frame was khong_ro
    "lỗi từ 25/12 tới giờ",           # frame was khong_ro
    "output from 15/10 to 1/10",      # frame was khong_ro (ask-back reason may differ)
    "10월 1일부터 지금까지 생산량",      # tu_moc frame without its moc sub-frame
    "sản lượng sáng giờ",             # E158: empty frame, was repaired from the sentence
    "sản lượng từ đầu ca tới giờ",    # E158: empty frame, was repaired from the sentence
    "output since the beginning of the year",  # E158: empty frame, was repaired from the sentence
}
# Round 2 had removed three sentences from this list: their empty frames were
# repaired deterministically from the sentence itself (a morning phrase, a
# shift-start phrase, a period-start phrase), so they were checked against
# the yaml ket_qua like every other sentence. E158 change (cu -> moi, ly do):
# that repair read the raw question — the no-ticket path E158 removed — so
# with the ticket gone the empty frame asks back (kieu_la) and the three
# sentences are prompt-dependent again.


def case_replay():
    with open(os.path.join(HERE, "du_lieu", "cau_kieu_thoi_gian.yaml"), encoding="utf-8") as f:
        cases = yaml.safe_load(f)
    with open(os.path.join(HERE, "du_lieu", "frames_real_llm_20261101.json"), encoding="utf-8") as f:
        frames = json.load(f)
    by_sentence = {}
    for item in frames:
        by_sentence.setdefault(item["sentence"], item["frame"])
    check("R1 fixture covers all 120 sentences", len(by_sentence) == 120 and len(cases) == 120,
          (len(by_sentence), len(cases)))
    stats = {}
    for case in cases:
        cau, lang = case["cau"], case["ngon_ngu"]
        st = stats.setdefault(lang, {"n": 0, "dung": 0, "sai_lang": 0})
        st["n"] += 1
        frame = by_sentence.get(cau)
        if frame is None:
            check("R1 frame exists: " + cau, False)
            continue
        result = _run_frame(frame, cau, case.get("boi_canh") or {})
        is_ask = isinstance(result, KT.HoiLai)
        exp_ask, exp_mark = case.get("hoi_lai"), case.get("ket_qua")
        if cau in PROMPT_DEPENDENT:
            check("R1 prompt-dependent asks back, not silent: " + cau, is_ask, result)
            if is_ask:
                st["dung"] += 1
            else:
                st["sai_lang"] += 1
            continue
        if exp_ask is not None:
            ok = is_ask and (exp_ask is True or getattr(result, "ly_do", None) == exp_ask)
            silent = not is_ask
        else:
            ok = _matches(result, exp_mark)
            silent = isinstance(result, dict) and not ok
        if ok:
            st["dung"] += 1
        if silent:
            st["sai_lang"] += 1
        check("R1 real frame resolves as expected: " + cau, ok, result)
    for lang in sorted(stats):
        st = stats[lang]
        print("R1 %s: %d/%d dung (%.1f%%), sai_lang=%d" % (lang, st["dung"], st["n"],
                                                           100.0 * st["dung"] / st["n"], st["sai_lang"]))
        check("R1 zero silent-wrong (%s)" % lang, st["sai_lang"] == 0, st)

# ---------------------------------------------------------------- R2: prompt part A
def _lang_of(text):
    """Language of an example text (acceptance contract C3): Hangul -> ko,
    Vietnamese diacritics -> vi, otherwise en."""
    if any("\uac00" <= ch <= "\ud7a3" for ch in text):
        return "ko"
    if any(ch in "ăâđêôơưáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ" for ch in text.lower()):
        return "vi"
    return "en"


def case_prompt():
    from app.planner.domain_registry import get_registry
    doc = getattr(get_registry(), "_doc", None) or {}
    table = (doc.get("khung") or {}).get("thoi_gian_kieu") or {}
    prompt = TU.build_prompt("san luong", "vi")
    # The classification rules for the shapes that slipped in round 3.
    for frag in ("ngay_ten, never ky_lich", "vi_tri=nay", "don_vi=tuan",
                 "gan_day, so_nguyen_van keeps its unit", "bat_dau=dau_ca ket_thuc=bay_gio",
                 "bat_dau=gio, copy the whole hour phrase", "vi_tri=truoc_nua"):
        check("R2 prompt rule present: " + frag, frag in prompt)
    # Every kind that carries examples has at least one example per language,
    # and every example text reaches the prompt verbatim.
    for kind, spec in sorted(table.items()):
        examples = [e for e in (spec.get("examples") or []) if isinstance(e, dict) and e.get("text")]
        if kind in ("khong_co", "khong_ro"):
            continue
        langs = {_lang_of(e["text"]) for e in examples}
        check("R2 kind %s has vi/en/ko examples" % kind, langs == {"vi", "en", "ko"}, langs)
        for e in examples:
            check("R2 example reaches prompt (%s)" % kind, e["text"] in prompt, e["text"])
    # The newly taught shapes, one per language: (kind, predicate on the frame).
    shapes = [
        ("absolute day", "ngay_ten", lambda f: "ngay_nguyen_van" in f),
        ("absolute month+year", "ngay_ten", lambda f: "nam_nguyen_van" in f and "thang_nguyen_van" in f),
        ("morning is shift start", "trong_ngay", lambda f: f.get("bat_dau") == "dau_ca"),
        ("hour with day-part", "trong_ngay", lambda f: f.get("bat_dau") == "gio" and "gio_bat_dau_nguyen_van" in f),
        ("counted span in weeks", "gan_day", lambda f: f.get("don_vi") == "tuan"),
        ("current-period or weekday start", "tu_moc_den_nay",
         lambda f: isinstance(f.get("moc"), dict) and f["moc"].get("vi_tri") == "nay"),
        ("absolute range ends", "khoang",
         lambda f: isinstance(f.get("tu"), dict) and f["tu"].get("kieu") == "ngay_ten"),
        ("before last", "ky_lich", lambda f: f.get("vi_tri") == "truoc_nua"),
    ]
    for name, kind, pred in shapes:
        examples = [e for e in (table.get(kind) or {}).get("examples") or [] if isinstance(e, dict)]
        for lang in ("vi", "en", "ko"):
            hit = [e for e in examples if _lang_of(e.get("text") or "") == lang
                   and isinstance(e.get("frame"), dict) and pred(e["frame"])]
            check("R2 shape '%s' taught in %s (%s)" % (name, lang, kind), bool(hit))


# ---------------------------------------------------------------- R3: dirty strings through the shared parsers (part B)
def case_dirty_strings():
    hn, bg = HOM_NAY, _hh(HOM_NAY, BAY_GIO)
    # Hour string with a Vietnamese day-part suffix: "6h sang" is 06:00.
    r = KT.doi_moc({"kieu": "trong_ngay", "nguyen_van": "tu 6h sang toi gio", "ngay": {"vi_tri": "nay"},
                    "bat_dau": "gio", "gio_bat_dau_nguyen_van": "6h sáng", "ket_thuc": "bay_gio"}, hn, bg, "san_xuat")
    check("R3 hour with day-part suffix parses", _matches(r, {"from": "2026-10-21", "to": "2026-10-21",
                                                              "gio_tu": "06:00", "gio_den": "10:30"}), r)
    # Count string that keeps its unit: "2 weeks" is a counted span of 2 weeks.
    r = KT.doi_moc({"kieu": "gan_day", "nguyen_van": "the last 2 weeks", "don_vi": "tuan",
                    "so_nguyen_van": "2 weeks"}, hn, bg, "san_xuat")
    check("R3 counted span keeps its unit word", _matches(r, {"from": "2026-10-07", "to": "2026-10-21"}), r)
    # A bare afternoon word is not a morning start and not an hour: ask back.
    r = KT.doi_moc({"kieu": "trong_ngay", "nguyen_van": "tu chieu toi gio", "ngay": {"vi_tri": "nay"},
                    "bat_dau": "gio", "gio_bat_dau_nguyen_van": "chiều", "ket_thuc": "bay_gio"}, hn, bg, "san_xuat")
    check("R3 bare afternoon word asks back", isinstance(r, KT.HoiLai), r)
    # An absolute month+year squeezed into ky_lich resolves to that month.
    r = KT.doi_moc({"kieu": "ky_lich", "nguyen_van": "tháng 9 năm 2025", "don_vi": "thang", "vi_tri": "nay"},
                   hn, bg, "san_xuat")
    check("R3 absolute month+year in ky_lich", _matches(r, {"from": "2025-09-01", "to": "2025-09-30"}), r)


# ---------------------------------------------------------------- R4: determinism (part C)
def case_determinism():
    with open(os.path.join(HERE, "du_lieu", "cau_kieu_thoi_gian.yaml"), encoding="utf-8") as f:
        cases = yaml.safe_load(f)
    with open(os.path.join(HERE, "du_lieu", "frames_real_llm_20261101.json"), encoding="utf-8") as f:
        frames = json.load(f)
    by_sentence = {item["sentence"]: item["frame"] for item in frames}
    def norm(r):
        return ("HoiLai", r.ly_do) if isinstance(r, KT.HoiLai) else ("mark", json.dumps(r, sort_keys=True, default=str))
    for case in cases:
        cau = case["cau"]
        r1 = _run_frame(by_sentence[cau], cau, case.get("boi_canh") or {})
        r2 = _run_frame(by_sentence[cau], cau, case.get("boi_canh") or {})
        check("R4 deterministic: " + cau, norm(r1) == norm(r2), (norm(r1), norm(r2)))


# ---------------------------------------------------------------- R5: round 2 (S2 real re-measurement frames)
def case_round2():
    hn, bg = HOM_NAY, _hh(HOM_NAY, BAY_GIO)
    # Raw frames exactly as the S2 Groq re-run produced them (PHAN-HOI-v2).
    raw = [
        # Class 7: vi_tri contradicts the relative-day word (deterministic).
        ("10 word only", {"kieu": "ky_lich", "nguyen_van": "yesterday", "don_vi": "ngay", "vi_tri": "truoc_nua"},
         "production yesterday", {"from": "2026-10-20", "to": "2026-10-20", "gio_tu": "06:00"}),
        ("10 whole phrase", {"kieu": "ky_lich", "nguyen_van": "production yesterday", "don_vi": "ngay", "vi_tri": "truoc_nua"},
         "production yesterday", {"from": "2026-10-20", "to": "2026-10-20", "gio_tu": "06:00"}),
        # Class 8: the model dropped the morning day-part from the frame.
        ("51 morning dropped", {"kieu": "ky_lich", "nguyen_van": "오늘", "don_vi": "ngay", "vi_tri": "nay"},
         "오늘 오전 생산량", {"from": "2026-10-21", "to": "2026-10-21", "gio_tu": "06:00", "gio_den": "10:30"}),
    ]
    for name, frame, cau, exp in raw:
        r = _run_frame(frame, cau, {})
        check("R5 raw frame " + name, _matches(r, exp), r)
    # Class 5: empty frame, but the sentence reads with certainty.
    # E158 change (cu -> moi, ly do): the certainty used to be read from the
    # raw sentence behind the empty frame; with the no-ticket path removed the
    # empty frame asks back (kieu_la), never a window from the sentence.
    for name, cau in (("88 empty since period start", "scrap since the start of the quarter"),
                      ("42 empty since morning", "output since morning")):
        r = _run_frame({"kieu": "khong_ro"}, cau, {})
        check("R5 empty frame asks back: " + name,
              isinstance(r, KT.HoiLai) and r.ly_do == "kieu_la", r)
    # Class 5 twin: an invented calendar-day frame for a phrase with no
    # relative-day word anywhere -> ask back, never a silent day.
    r = _run_frame({"kieu": "ky_lich", "nguyen_van": "추석 즈음", "don_vi": "ngay", "vi_tri": "truoc_nua"},
                   "추석 즈음 생산량", {})
    check("R5 invented day frame asks back", isinstance(r, KT.HoiLai), r)
    # A khong_ro that still carries its phrase is an explicit verdict on
    # that phrase (3.2-R-c contract): it stays an ask-back, no fallback.
    r = _run_frame({"kieu": "khong_ro", "nguyen_van": "từ đầu ca tới giờ"},
                   "sản lượng từ đầu ca tới giờ", {})
    check("R5 phrased khong_ro stays ask-back", isinstance(r, KT.HoiLai), r)
    # Relative-day table: vi / en / ko, accented and unaccented. The frame
    # always carries the WRONG position; the word in the sentence decides.
    table = [
        ("sản lượng hôm nay", "hôm nay", "truoc", "2026-10-21"),
        ("sản lượng hôm qua", "hôm qua", "nay", "2026-10-20"),
        ("sản lượng hôm kia", "hôm kia", "truoc", "2026-10-19"),
        ("san luong hom nay", "hom nay", "truoc", "2026-10-21"),
        ("san luong hom qua", "hom qua", "nay", "2026-10-20"),
        ("san luong hom kia", "hom kia", "truoc", "2026-10-19"),
        ("production today", "today", "truoc", "2026-10-21"),
        ("production yesterday", "yesterday", "truoc_nua", "2026-10-20"),
        ("production day before yesterday", "day before yesterday", "truoc", "2026-10-19"),
        ("오늘 생산량", "오늘", "truoc", "2026-10-21"),
        ("어제 생산량", "어제", "nay", "2026-10-20"),
        ("그저께 생산량", "그저께", "truoc", "2026-10-19"),
    ]
    for cau, nv, wrong, day in table:
        r = _run_frame({"kieu": "ky_lich", "nguyen_van": nv, "don_vi": "ngay", "vi_tri": wrong}, cau, {})
        check("R5 relative day word decides: " + cau,
              _matches(r, {"from": day, "to": day, "gio_tu": "06:00"}), r)
    # Day-part table: a morning part missing from the frame -> intraday
    # shift-start frame; another day-part -> ask back, never the whole day.
    mornings = [
        ("sản lượng sáng nay", "sáng nay"),
        ("production this morning", "this morning"),
        ("오늘 오전 생산량", "오늘"),
    ]
    for cau, nv in mornings:
        r = _run_frame({"kieu": "ky_lich", "nguyen_van": nv, "don_vi": "ngay", "vi_tri": "nay"}, cau, {})
        check("R5 morning part restored: " + cau,
              _matches(r, {"from": "2026-10-21", "to": "2026-10-21", "gio_tu": "06:00", "gio_den": "10:30"}), r)
    others = [
        ("sản lượng chiều nay", "chiều nay"),
        ("production this afternoon", "this afternoon"),
        ("오늘 오후 생산량", "오늘"),
    ]
    for cau, nv in others:
        r = _run_frame({"kieu": "ky_lich", "nguyen_van": nv, "don_vi": "ngay", "vi_tri": "nay"}, cau, {})
        check("R5 other day-part asks back: " + cau, isinstance(r, KT.HoiLai), r)
    # Item 4 (B1 at 00:09): all three owner sentences ask "not in shift yet",
    # never "reversed range".
    night = {"bay_gio": "00:09"}
    night_cases = [
        ("from 6am", {"kieu": "trong_ngay", "nguyen_van": "Từ 6h sáng tới giờ", "ngay": {"vi_tri": "nay"},
                       "bat_dau": "gio", "gio_bat_dau_nguyen_van": "6h sáng", "ket_thuc": "bay_gio"},
         "Từ 6h sáng tới giờ sản lượng"),
        ("morning so far", {"kieu": "trong_ngay", "nguyen_van": "sáng giờ", "ngay": {"vi_tri": "nay"},
                             "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}, "sáng giờ sản lượng"),
        ("early morning", {"kieu": "trong_ngay", "nguyen_van": "sáng sớm tới giờ", "ngay": {"vi_tri": "nay"},
                            "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}, "sáng sớm tới giờ sản lượng"),
    ]
    for name, frame, cau in night_cases:
        r = _run_frame(frame, cau, night)
        check("R5 00:09 not-yet-in-shift: " + name,
              isinstance(r, KT.HoiLai) and r.ly_do == "chua_vao_ca", r)
    # An explicitly reversed pair the user named still asks khung_dao.
    r = KT.doi_moc({"kieu": "trong_ngay", "nguyen_van": "tu 10h toi 6h", "ngay": {"vi_tri": "nay"},
                    "bat_dau": "gio", "gio_bat_dau_nguyen_van": "10h", "ket_thuc": "gio",
                    "gio_ket_thuc_nguyen_van": "6h"}, hn, bg, "san_xuat")
    check("R5 named reversed hours still khung_dao",
          isinstance(r, KT.HoiLai) and r.ly_do == "khung_dao", r)


# ---------------------------------------------------------------- R6: round 3 (S2 real re-measurement)
def case_round3():
    # Raw frames exactly as the S2 Groq re-run produced them (PHAN-HOI-v3).
    r = _run_frame({"kieu": "ky_lich", "nguyen_van": "yesterday", "don_vi": "ngay", "vi_tri": "truoc"},
                   "output of shift 2 yesterday", {"lich": "LICH_8H"})
    check("R6 raw frame 61 shift dropped from frame",
          _matches(r, {"from": "2026-10-20", "to": "2026-10-21", "gio_tu": "20:00", "gio_den": "05:00"}), r)
    # E158 change (cu -> moi, ly do): the hour range used to be read from the
    # raw sentence behind the empty frame; the empty frame now asks back.
    r = _run_frame({"kieu": "khong_co"}, "어제 8시부터 10시까지 생산량", {})
    check("R6 raw frame 50 empty frame with hour range asks back",
          isinstance(r, KT.HoiLai) and r.ly_do == "kieu_la", r)
    # Shift table: vi / en / ko x (calendar-day frame that dropped the shift,
    # correct shift frame). Both must land on the same calendar window.
    shifts = [
        ("sản lượng ca 1 hôm qua", "hôm qua", "ca 1", "ca 1 hôm qua",
         {"from": "2026-10-20", "to": "2026-10-20", "gio_tu": "08:00", "gio_den": "17:00"}),
        ("sản lượng ca 2 hôm qua", "hôm qua", "ca 2", "ca 2 hôm qua",
         {"from": "2026-10-20", "to": "2026-10-21", "gio_tu": "20:00", "gio_den": "05:00"}),
        ("output of shift 1 yesterday", "yesterday", "shift 1", "shift 1 yesterday",
         {"from": "2026-10-20", "to": "2026-10-20", "gio_tu": "08:00", "gio_den": "17:00"}),
        ("output of shift 2 yesterday", "yesterday", "shift 2", "shift 2 yesterday",
         {"from": "2026-10-20", "to": "2026-10-21", "gio_tu": "20:00", "gio_den": "05:00"}),
        ("어제 1조 생산량", "어제", "1조", "어제 1조",
         {"from": "2026-10-20", "to": "2026-10-20", "gio_tu": "08:00", "gio_den": "17:00"}),
        ("어제 2조 생산량", "어제", "2조", "어제 2조",
         {"from": "2026-10-20", "to": "2026-10-21", "gio_tu": "20:00", "gio_den": "05:00"}),
    ]
    for cau, nv, ca_nv, full_nv, exp in shifts:
        r = _run_frame({"kieu": "ky_lich", "nguyen_van": nv, "don_vi": "ngay", "vi_tri": "truoc"},
                       cau, {"lich": "LICH_8H"})
        check("R6 shift restored from sentence: " + cau, _matches(r, exp), r)
        r = _run_frame({"kieu": "ca", "nguyen_van": full_nv, "ca_nguyen_van": ca_nv,
                        "ngay": {"vi_tri": "truoc"}}, cau, {"lich": "LICH_8H"})
        check("R6 correct shift frame kept: " + cau, _matches(r, exp), r)
    # Shift evidence that cannot name a numbered shift -> ask back, never
    # the whole day: a named night shift and a split-by-shift question.
    unresolvable = [
        ("output for the night shift yesterday", "yesterday"),
        ("sản lượng ca đêm hôm qua", "hôm qua"),
        ("어제 야간 교대 생산량", "어제"),
        ("sản lượng theo ca hôm qua", "hôm qua"),
        ("output by shift yesterday", "yesterday"),
    ]
    for cau, nv in unresolvable:
        r = _run_frame({"kieu": "ky_lich", "nguyen_van": nv, "don_vi": "ngay", "vi_tri": "truoc"},
                       cau, {"lich": "LICH_8H"})
        check("R6 unresolvable shift asks back: " + cau, isinstance(r, KT.HoiLai), r)
    # Hour-range table: vi / en / ko x (no day word, relative-day word,
    # reversed marks) behind an empty frame; 0 silent-wrong allowed.
    ranges = [
        ("sản lượng từ 8 giờ đến 10 giờ", {"from": "2026-10-21", "to": "2026-10-21", "gio_tu": "08:00", "gio_den": "10:00"}),
        ("sản lượng hôm qua từ 8 giờ đến 10 giờ", {"from": "2026-10-20", "to": "2026-10-20", "gio_tu": "08:00", "gio_den": "10:00"}),
        ("output from 8 to 10", {"from": "2026-10-21", "to": "2026-10-21", "gio_tu": "08:00", "gio_den": "10:00"}),
        ("output 8am-10am", {"from": "2026-10-21", "to": "2026-10-21", "gio_tu": "08:00", "gio_den": "10:00"}),
        ("output yesterday from 8 to 10", {"from": "2026-10-20", "to": "2026-10-20", "gio_tu": "08:00", "gio_den": "10:00"}),
        ("8시부터 10시까지 생산량", {"from": "2026-10-21", "to": "2026-10-21", "gio_tu": "08:00", "gio_den": "10:00"}),
        ("어제 8시부터 10시까지 생산량", {"from": "2026-10-20", "to": "2026-10-20", "gio_tu": "08:00", "gio_den": "10:00"}),
    ]
    # E158 change (cu -> moi, ly do): exp is the window the sentence used to
    # supply behind the empty frame; the empty frame now asks back (kieu_la).
    for cau, exp in ranges:
        for empty in ({"kieu": "khong_co"}, {"kieu": "khong_ro"}):
            r = _run_frame(empty, cau, {})
            check("R6 hour range behind empty frame asks back: " + cau,
                  isinstance(r, KT.HoiLai) and r.ly_do == "kieu_la", r)
    for cau in ("sản lượng từ 10 giờ đến 8 giờ", "output from 10 to 8", "어제 10시부터 8시까지 생산량"):
        r = _run_frame({"kieu": "khong_co"}, cau, {})
        check("R6 reversed hour range asks back: " + cau, isinstance(r, KT.HoiLai), r)
    # Class 9 hour evidence on a calendar-day frame: a certain range
    # resolves; a lone clock time asks back instead of the whole day.
    r = _run_frame({"kieu": "ky_lich", "nguyen_van": "hôm qua", "don_vi": "ngay", "vi_tri": "truoc"},
                   "sản lượng hôm qua từ 8 giờ đến 10 giờ", {})
    check("R6 hour range beats calendar-day frame",
          _matches(r, {"from": "2026-10-20", "to": "2026-10-20", "gio_tu": "08:00", "gio_den": "10:00"}), r)
    r = _run_frame({"kieu": "ky_lich", "nguyen_van": "hôm qua", "don_vi": "ngay", "vi_tri": "truoc"},
                   "sản lượng lúc 8 giờ hôm qua", {})
    check("R6 lone clock time asks back", isinstance(r, KT.HoiLai), r)
    # The prompt is assembled from the ontology declaration: its first lines
    # are exactly khung.thoi_gian_huong_dan, in order (test_bai56 I1 fix).
    from app.planner.domain_registry import get_registry
    doc = getattr(get_registry(), "_doc", None) or {}
    declared = (doc.get("khung") or {}).get("thoi_gian_huong_dan") or []
    prompt = TU.build_prompt("san luong", "vi")
    check("R6 prompt instructions come from the ontology",
          bool(declared) and prompt.startswith("\n".join(str(x) for x in declared)), declared)


# ---------------------------------------------------------------- R7: S2 round-3 grading (rejected frame)
def case_rejected_frame():
    # Raw Groq frames of round-3 grading: the model got the meaning right but
    # paraphrased or translated a *_nguyen_van, so the checker rejects the
    # frame. A rejected frame must still get the sentence-only fallback.
    month = {"from": "2026-10-01", "to": "2026-10-21"}
    quarter = {"from": "2026-10-01", "to": "2026-10-21"}
    raw = [
        ({"kieu": "tu_moc_den_nay", "nguyen_van": "since the start of the month",
          "moc": {"kieu": "ky_lich", "nguyen_van": "start of month", "don_vi": "thang", "vi_tri": "nay"}},
         "output since the start of the month", month),
        ({"kieu": "tu_moc_den_nay", "nguyen_van": "since the start of the quarter",
          "moc": {"kieu": "ky_lich", "nguyen_van": "đầu quý", "don_vi": "quy", "vi_tri": "nay"}},
         "scrap since the start of the quarter", quarter),
        ({"kieu": "tu_moc_den_nay", "nguyen_van": "từ đầu tháng tới giờ",
          "moc": {"kieu": "ky_lich", "nguyen_van": "start of the month", "don_vi": "thang", "vi_tri": "nay"}},
         "sản lượng từ đầu tháng tới giờ", month),
    ]
    # E158 change (cu -> moi, ly do): the sentence fallback read the raw
    # sentence behind the rejected frame; with the no-ticket path removed the
    # rejected frame asks back (kieu_la). exp is the window it used to get.
    for frame, cau, exp in raw:
        r = _run_frame(frame, cau, {})
        check("R7 rejected frame asks back: " + cau,
              isinstance(r, KT.HoiLai) and r.ly_do == "kieu_la", r)
    # A phrase the shared tables do not read: right window or ask back, never
    # a silently wrong window.
    r = _run_frame({"kieu": "tu_moc_den_nay", "nguyen_van": "이번 달 초부터 지금까지",
                    "moc": {"kieu": "ky_lich", "nguyen_van": "start of month", "don_vi": "thang", "vi_tri": "nay"}},
                   "이번 달 초부터 지금까지 생산량", {})
    check("R7 rejected frame, unread phrase: right or ask back",
          isinstance(r, KT.HoiLai) or _matches(r, month), r)
    # A rejected frame keeps nothing of itself: invented digits with no
    # certain phrase in the sentence still ask back.
    r = _run_frame({"kieu": "ky_lich", "nguyen_van": "tháng 9", "don_vi": "thang", "vi_tri": "nay"},
                   "sản lượng EOLE", {})
    check("R7 rejected frame without sentence phrase asks back", isinstance(r, KT.HoiLai), r)


def case_intraday_number_types():
    # MES sends serialQty as JSON int. The image runs Python 3.11, where int
    # has no is_integer(); tier 1 runs 3.12, so check the type, not only the
    # text (B1 real MES 02/11: AttributeError in _fmt on every answer).
    from app.adapters import production_intraday as PI
    for v in (5, 5.0, "5", 7.5, "7.5"):
        check("R8 _num gives float for %r" % (v,), type(PI._num(v)) is float, PI._num(v))
    check("R8 _fmt int", PI._fmt(12) == "12", PI._fmt(12))
    check("R8 _fmt float", PI._fmt(7.5) == "7.5", PI._fmt(7.5))
    t0 = datetime(2026, 11, 2, 6, 0, tzinfo=timezone(timedelta(hours=7)))
    rows = [{"productionTime": "2026-11-02T00:30:00Z", "serialQty": 3, "lineCode": "L1"},
            {"productionTime": "2026-11-02T01:30:00Z", "serialQty": 4, "lineCode": "L1"}]
    out = PI.sum_window(rows, t0, t0 + timedelta(hours=3), None)
    check("R8 sum_window int rows", PI._fmt(out.get("total")) == "7", out)


case_replay()
case_prompt()
case_intraday_number_types()
case_dirty_strings()
case_determinism()
case_round2()
case_round3()
case_rejected_frame()
print("TONG: %d kiem, %d sai" % (total, fails))
print("%d/%d ca dung" % (total - fails, total))
print("DAT" if fails == 0 else "HONG")
sys.exit(1 if fails else 0)

