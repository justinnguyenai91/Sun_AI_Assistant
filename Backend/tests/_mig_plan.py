# -*- coding: utf-8 -*-
"""Local plan builders for the 1B gate F suite migration (wraps tests/_fake_selector.py, which stays untouched).

A correct LLM frame for a data question carries the metric key (khung.chi_so, closed set of ontology.metrics):
the multi-metric stage plans its runs from it, so a frame without chi_so answers nothing.
A named month needs a month piece besides nguyen_van (a frame with only nguyen_van is dropped by the validator).
"no period named" is {"kieu": "khong_co"} without nguyen_van (an empty nguyen_van is dropped).
"""
import _fake_selector as fs

# default metric key per tool (the headline metric of the tool); pass cs=[...] for another one
DEFAULT_METRIC = {
    "san_luong": ["actual_production_qty"],
    "loi": ["defect_count"],
    "oee": ["oee"],
    "dung_may": ["loss_minutes"],
}
NO_PERIOD = {"kieu": "khong_co"}


def named(words, day=None):
    """Named month/date; the verbatim words double as the month piece unless a day piece is given."""
    if day:
        return fs.named(words, day=day)
    return fs.named(words, month=words)


def cal(words, unit, pos):
    return fs.calendar(words, unit, pos)


def plan(tool, factory=None, per=None, gb=None, follow=False, nm=None, cs=None, **khung):
    """data plan: tool, factory (arg), period frame (None = no period named), group_by, follow-up flag,
    verbatim factory words, metric keys (default per tool)."""
    args = {"factory": factory} if factory else {}
    if gb:
        args["group_by"] = [gb] if isinstance(gb, str) else list(gb)
    kh = dict(khung)
    if follow:
        kh["tham_chieu_cau_truoc"] = True
    if nm:
        kh["nha_may_nguyen_van"] = nm
    metrics = cs if cs is not None else DEFAULT_METRIC.get(tool)
    if metrics:
        kh["chi_so"] = list(metrics)
    return fs.data(tool, args, period=per or NO_PERIOD, **kh)


def about(**khung):
    """about_result verdict. fs.about_result() sends loai_cau 've_ket_qua', which kiem_khung rejects (the whole frame is
    dropped, so hien_thi / chi_so are lost); the valid value is 'about_result'."""
    return fs.about_result(**dict(khung, loai_cau=khung.get("loai_cau", "about_result")))


def chat(**khung):
    return fs.chat(**khung)
