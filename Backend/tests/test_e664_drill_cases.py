"""Drill-down cases for defect counts by line (CT-1911-02/03).

Cases only: no production code, prompt, or old test is changed.
Run ``python3 Backend/tests/test_e664_drill_cases.py`` to check the
cases, or ``python3 Backend/tests/test_e664_drill_cases.py --dump
<out.yaml>`` to write the cases as YAML for S2.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

import yaml

ALLOWED_EXPECTATION_KEYS = {
    "loai",
    "cong_cu",
    "nha_may",
    "from",
    "to",
    "group_by",
    "chieu",
    "doi_tuong",
}
LANGUAGES = ("vi", "en", "ko")
FACTORIES = ("TMS", "DJVN")
OVERLAP_LEN = 20

CASES_YAML = """
- id: e664_d2_vi_1_1
  hoi_thoai: 992001
  thoi_diem_vn: '2026-11-20 09:30:00'
  nha_may_phien: TMS
  khoi_dong: true
  cau: Cho tôi xem số lỗi ngày hôm qua, tách riêng theo từng line.
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: TMS, from: '2026-11-19', to: '2026-11-19', group_by: [line]}
# muon: chi_so=[defect_count] giu nhu luot truoc
- id: e664_d2_vi_1_2
  hoi_thoai: 992001
  thoi_diem_vn: '2026-11-20 09:31:00'
  nha_may_phien: TMS
  cau: Mở rộng từng line ra xem lỗi gồm những loại nào.
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: TMS, from: '2026-11-19', to: '2026-11-19', group_by: [line, symptom]}
- id: e664_d2_en_1_1
  hoi_thoai: 992002
  thoi_diem_vn: '2026-11-20 09:30:00'
  nha_may_phien: DJVN
  khoi_dong: true
  cau: Show me today's defect counts broken down by line.
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: DJVN, from: '2026-11-20', to: '2026-11-20', group_by: [line]}
# muon: chi_so=[defect_count] giu nhu luot truoc
- id: e664_d2_en_1_2
  hoi_thoai: 992002
  thoi_diem_vn: '2026-11-20 09:31:00'
  nha_may_phien: DJVN
  cau: Break each line down further by symptom type.
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: DJVN, from: '2026-11-20', to: '2026-11-20', group_by: [line, symptom]}
- id: e664_d2_ko_1_1
  hoi_thoai: 992003
  thoi_diem_vn: '2026-11-20 09:30:00'
  nha_may_phien: TMS
  khoi_dong: true
  cau: \uc774\ubc88 \uc8fc \ub77c\uc778\ubcc4 \ubd88\ub7c9 \uac74\uc218\ub97c \ubcf4\uc5ec \uc8fc\uc138\uc694.
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: TMS, from: '2026-11-16', to: '2026-11-20', group_by: [line]}
# muon: chi_so=[defect_count] giu nhu luot truoc
- id: e664_d2_ko_1_2
  hoi_thoai: 992003
  thoi_diem_vn: '2026-11-20 09:31:00'
  nha_may_phien: TMS
  cau: \uac01 \ub77c\uc778\ubcc4\ub85c \uc5b4\ub5a4 \ubd88\ub7c9 \uc720\ud615\uc774 \uc788\uc5c8\ub294\uc9c0 \ub098\ub220\uc11c \ubcf4\uc5ec \uc8fc\uc138\uc694.
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: TMS, from: '2026-11-16', to: '2026-11-20', group_by: [line, symptom]}

- id: e664_d2_vi_2_1
  hoi_thoai: 992004
  thoi_diem_vn: '2026-11-20 09:30:00'
  nha_may_phien: DJVN
  khoi_dong: true
  cau: Thống kê số lỗi 7 ngày vừa rồi theo từng line cho tôi.
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: DJVN, from: '2026-11-14', to: '2026-11-20', group_by: [line]}
# muon: chi_so=[defect_count] giu nhu luot truoc
- id: e664_d2_vi_2_2
  hoi_thoai: 992004
  thoi_diem_vn: '2026-11-20 09:31:00'
  nha_may_phien: DJVN
  cau: Chi tiết hơn, trong mỗi line thì các loại lỗi chiếm bao nhiêu.
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: DJVN, from: '2026-11-14', to: '2026-11-20', group_by: [line, symptom]}
- id: e664_d3_en_1_1
  hoi_thoai: 992005
  thoi_diem_vn: '2026-11-20 09:30:00'
  nha_may_phien: TMS
  khoi_dong: true
  cau: How many defects did each line record yesterday?
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: TMS, from: '2026-11-19', to: '2026-11-19', group_by: [line]}
- id: e664_d3_en_1_2
  hoi_thoai: 992005
  thoi_diem_vn: '2026-11-20 09:31:00'
  nha_may_phien: TMS
  cau: Which line had the highest count?
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: TMS, from: '2026-11-19', to: '2026-11-19', group_by: [line]}
# muon: chi_so=[defect_count] giu nhu luot truoc
- id: e664_d3_en_1_3
  hoi_thoai: 992005
  thoi_diem_vn: '2026-11-20 09:32:00'
  nha_may_phien: TMS
  cau: Now show me that same breakdown split by symptom for every line.
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: TMS, from: '2026-11-19', to: '2026-11-19', group_by: [line, symptom]}
- id: e664_d3_ko_1_1
  hoi_thoai: 992006
  thoi_diem_vn: '2026-11-20 09:30:00'
  nha_may_phien: DJVN
  khoi_dong: true
  cau: \uc624\ub298 \ub77c\uc778\ubcc4 \ubd88\ub7c9 \uac74\uc218\uac00 \uc5b4\ub5bb\uac8c \ub3fc\uc694?
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: DJVN, from: '2026-11-20', to: '2026-11-20', group_by: [line]}
- id: e664_d3_ko_1_2
  hoi_thoai: 992006
  thoi_diem_vn: '2026-11-20 09:31:00'
  nha_may_phien: DJVN
  cau: \uc544\uae4c \uadf8 \ud45c\ub97c \ub2e4\uc2dc \ubcf4\uc5ec \uc8fc\uc138\uc694.
  ky_vong: {loai: ve_ket_qua}
# muon: chi_so=[defect_count] giu nhu luot truoc
- id: e664_d3_ko_1_3
  hoi_thoai: 992006
  thoi_diem_vn: '2026-11-20 09:32:00'
  nha_may_phien: DJVN
  cau: \uadf8 \ud45c\ub97c \ub77c\uc778\ubcc4, \ubd88\ub7c9 \uc720\ud615\ubcc4\ub85c \uc790\uc138\ud788 \ub098\ub220\uc11c \ubcf4\uc5ec \uc8fc\uc138\uc694.
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: DJVN, from: '2026-11-20', to: '2026-11-20', group_by: [line, symptom]}
- id: e664_d3_vi_1_1
  hoi_thoai: 992007
  thoi_diem_vn: '2026-11-20 09:30:00'
  nha_may_phien: TMS
  khoi_dong: true
  cau: Từ đầu tháng đến giờ mỗi line có bao nhiêu lỗi?
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: TMS, from: '2026-11-01', to: '2026-11-20', group_by: [line]}
- id: e664_d3_vi_1_2
  hoi_thoai: 992007
  thoi_diem_vn: '2026-11-20 09:31:00'
  nha_may_phien: TMS
  cau: Line nào nhiều lỗi nhất tháng này?
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: TMS, from: '2026-11-01', to: '2026-11-20', group_by: [line]}
# muon: chi_so=[defect_count] giu nhu luot truoc
- id: e664_d3_vi_1_3
  hoi_thoai: 992007
  thoi_diem_vn: '2026-11-20 09:32:00'
  nha_may_phien: TMS
  cau: Cho xem lỗi chi tiết theo từng line và từng loại lỗi.
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: TMS, from: '2026-11-01', to: '2026-11-20', group_by: [line, symptom]}
- id: e664_doi_regroup_en_1_1
  hoi_thoai: 992008
  thoi_diem_vn: '2026-11-20 09:30:00'
  nha_may_phien: DJVN
  khoi_dong: true
  cau: Give me yesterday's defect counts by line.
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: DJVN, from: '2026-11-19', to: '2026-11-19', group_by: [line]}
# muon: chi_so=[defect_count] giu nhu luot truoc
- id: e664_doi_regroup_en_1_2
  hoi_thoai: 992008
  thoi_diem_vn: '2026-11-20 09:31:00'
  nha_may_phien: DJVN
  cau: No, split it by model instead.
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: DJVN, from: '2026-11-19', to: '2026-11-19', group_by: [model]}
- id: e664_doi_regroup_ko_1_1
  hoi_thoai: 992009
  thoi_diem_vn: '2026-11-20 09:30:00'
  nha_may_phien: TMS
  khoi_dong: true
  cau: \uc624\ub298 \ub77c\uc778\ubcc4 \ubd88\ub7c9 \uac74\uc218\ub97c \uc54c\ub824 \uc8fc\uc138\uc694.
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: TMS, from: '2026-11-20', to: '2026-11-20', group_by: [line]}
# muon: chi_so=[defect_count] giu nhu luot truoc
- id: e664_doi_regroup_ko_1_2
  hoi_thoai: 992009
  thoi_diem_vn: '2026-11-20 09:31:00'
  nha_may_phien: TMS
  cau: \ub77c\uc778 \ub9d0\uace0 \ubd88\ub7c9 \uc720\ud615\ubcc4\ub85c \ub098\ub220\uc11c \ubcf4\uc5ec \uc8fc\uc138\uc694.
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: TMS, from: '2026-11-20', to: '2026-11-20', group_by: [symptom]}
- id: e664_doi_rate_vi_1_1
  hoi_thoai: 992010
  thoi_diem_vn: '2026-11-20 09:30:00'
  nha_may_phien: DJVN
  khoi_dong: true
  cau: Tuần này lỗi ở mỗi line đếm được bao nhiêu?
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: DJVN, from: '2026-11-16', to: '2026-11-20', group_by: [line]}
# muon: chi_so=[defect_rate]
- id: e664_doi_rate_vi_1_2
  hoi_thoai: 992010
  thoi_diem_vn: '2026-11-20 09:31:00'
  nha_may_phien: DJVN
  cau: Vậy quy ra phần trăm thì lỗi ở mỗi line là bao nhiêu?
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: DJVN, from: '2026-11-16', to: '2026-11-20', group_by: [line]}
- id: e664_doi_rate_en_1_1
  hoi_thoai: 992011
  thoi_diem_vn: '2026-11-20 09:30:00'
  nha_may_phien: TMS
  khoi_dong: true
  cau: Show me defect counts by line for the last 7 days.
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: TMS, from: '2026-11-14', to: '2026-11-20', group_by: [line]}
# muon: chi_so=[defect_rate]
- id: e664_doi_rate_en_1_2
  hoi_thoai: 992011
  thoi_diem_vn: '2026-11-20 09:31:00'
  nha_may_phien: TMS
  cau: For the same stretch, give me each line's defect share.
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: TMS, from: '2026-11-14', to: '2026-11-20', group_by: [line]}
- id: e664_doi_total_ko_1_1
  hoi_thoai: 992012
  thoi_diem_vn: '2026-11-20 09:30:00'
  nha_may_phien: DJVN
  khoi_dong: true
  cau: \uc5b4\uc81c \uc804\uccb4 \ubd88\ub7c9 \uac74\uc218\uac00 \uba87 \uac74\uc774\uc5c8\uc5b4\uc694?
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: DJVN, from: '2026-11-19', to: '2026-11-19'}
# CAN GS: docs do not state which dimension a bare detail request picks when turn 1 was a single total; assumed first breakdown by line (docs line 134 default).
- id: e664_doi_total_ko_1_2
  hoi_thoai: 992012
  thoi_diem_vn: '2026-11-20 09:31:00'
  nha_may_phien: DJVN
  cau: \uc790\uc138\ud788 \ub098\ub220\uc11c \ubcf4\uc5ec \uc8fc\uc138\uc694.
  ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: DJVN, from: '2026-11-19', to: '2026-11-19', group_by: [line]}
"""


def load_cases():
    """Parse the embedded YAML cases."""
    cases = yaml.safe_load(CASES_YAML)
    if not isinstance(cases, list):
        raise ValueError("cases must be a YAML list")
    return cases


def _parse_moment(value):
    if isinstance(value, datetime):
        return value
    return datetime.strptime(str(value), "%Y-%m-%d %H:%M:%S")


def _parse_day(value):
    return datetime.strptime(str(value), "%Y-%m-%d").date()


def _language_of(case_id):
    for lang in LANGUAGES:
        if "_%s_" % lang in case_id:
            return lang
    return None


def _test_files():
    root = Path(__file__).resolve().parents[2]
    tests = root / "Backend" / "tests"
    self_path = Path(__file__).resolve()
    for pattern in ("**/*.py", "**/*.json", "**/*.yaml", "**/*.txt"):
        for path in sorted(tests.glob(pattern)):
            if path.resolve() != self_path:
                yield path


def _corpus_text():
    """All text of Backend/tests files except this file."""
    parts = []
    for path in _test_files():
        try:
            parts.append(path.read_text(encoding="utf-8", errors="ignore"))
        except OSError:
            continue
    return "\n".join(parts)


def _find_owner(window):
    for path in _test_files():
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if window in text:
            return str(path)
    return "?"
def check_cases(cases):
    """Return (errors, language counts, factory counts)."""
    errors = []
    ids = [case.get("id") for case in cases]
    if len(ids) != len(set(ids)):
        errors.append("duplicate ids")
    grouped = {}
    for case in cases:
        grouped.setdefault(case.get("hoi_thoai"), []).append(case)
    if len(grouped) < 12:
        errors.append("need at least 12 conversations, found %d" % len(grouped))
    lang_count = {lang: 0 for lang in LANGUAGES}
    factory_count = {factory: 0 for factory in FACTORIES}
    corpus = _corpus_text()
    for convo_id, turns in grouped.items():
        if not 2 <= len(turns) <= 3:
            errors.append("conversation %s has %d turns" % (convo_id, len(turns)))
        starts = [turn for turn in turns if turn.get("khoi_dong") is True]
        if len(starts) != 1 or starts[0] is not turns[0]:
            errors.append("conversation %s needs exactly one khoi_dong on turn 1" % convo_id)
        moments = []
        factories = set()
        for turn in turns:
            turn_id = str(turn.get("id", ""))
            if _language_of(turn_id) is None:
                errors.append("turn %s has no language in id" % turn_id)
            expected = turn.get("ky_vong")
            if not isinstance(expected, dict):
                errors.append("turn %s has no ky_vong dict" % turn_id)
                continue
            extra = set(expected) - ALLOWED_EXPECTATION_KEYS
            if extra:
                errors.append("turn %s has unexpected keys %s" % (turn_id, sorted(extra)))
            if expected.get("nha_may") is not None:
                factories.add(expected.get("nha_may"))
            moment = _parse_moment(turn.get("thoi_diem_vn"))
            moments.append(moment)
            for key in ("from", "to"):
                if key in expected and _parse_day(expected[key]) > moment.date():
                    errors.append("turn %s has %s after thoi_diem_vn" % (turn_id, key))
            cau = str(turn.get("cau", ""))
            for start in range(len(cau) - OVERLAP_LEN + 1):
                window = cau[start:start + OVERLAP_LEN]
                if window in corpus:
                    errors.append(
                        "turn %s shares 20 chars %r with %s"
                        % (turn_id, window, _find_owner(window))
                    )
                    break
        if moments != sorted(moments) or len(set(moments)) != len(moments):
            errors.append("conversation %s timestamps are not increasing" % convo_id)
        if len(factories) != 1:
            errors.append("conversation %s mixes factories %s" % (convo_id, sorted(factories)))
        else:
            factory_count[next(iter(factories))] += 1
        lang = _language_of(str(turns[0].get("id", "")))
        if lang is not None:
            lang_count[lang] += 1
    if len(set(lang_count.values())) != 1:
        errors.append("language split is not even: %s" % lang_count)
    if len(set(factory_count.values())) != 1:
        errors.append("factory split is not even: %s" % factory_count)
    return errors, lang_count, factory_count


def main(argv=None):
    """Check the cases, or dump them as YAML with --dump."""
    parser = argparse.ArgumentParser(description="Check or dump the drill-down cases.")
    parser.add_argument("--dump", metavar="OUT.yaml", default=None,
                        help="write the cases as YAML to OUT.yaml")
    args = parser.parse_args(argv)
    cases = load_cases()
    if args.dump:
        out = Path(args.dump)
        if str(out.parent):
            out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(CASES_YAML.strip() + "\n", encoding="utf-8")
        print("Dumped %d turns to %s" % (len(cases), out))
        return 0
    errors, lang_count, factory_count = check_cases(cases)
    print("conversations: %d, turns: %d"
          % (len({case.get("hoi_thoai") for case in cases}), len(cases)))
    print("languages: %s" % lang_count)
    print("factories: %s" % factory_count)
    for error in errors:
        print("LOI: %s" % error)
    print("DAT \u2014 %d loi / %d ca" % (len(errors), len(cases)))
    return 1 if errors else 0


def test_e664_drill_cases():
    errors, _, _ = check_cases(load_cases())
    assert not errors, "\n".join(errors)


if __name__ == "__main__":
    sys.exit(main())
