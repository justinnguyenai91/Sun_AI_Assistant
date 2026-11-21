# -*- coding: utf-8 -*-
"""KHOAN-E933-1-KHONG-IN-PLACEHOLDER-V2 — cau() never returns a raw placeholder.

Law (brief GS E933): a template that needs a parameter must never leak
'%(name)s' / '%(name)d' (or a bare '%s' / '%d') when the caller passes no
parameter or too few of them. A template without a '%(' placeholder is
literal text (a bare '%' such as 'OEE 95%' stays as-is). Full parameters
keep the old formatted sentence byte-identical.

Checks (placeholder names / fake values are derived per language from the
template itself; the expected sentences below are hand-written):
  (a) every _CAU key x vi/en/ko with a placeholder, called with no params
      and with exactly one key missing -> output has no '%(', '%s', '%d'
      and is not empty;
  (b) every key with full fake params -> exactly template % params;
  (c) ds_khung_tuong_lai with no params -> the new no-parameter variant
      in all three languages (same for the other three ds_* variants);
  (d) the real path: HoiLai('khung_tuong_lai') rendered through
      HoiLai.text() (the function app.py uses), and a future-day ticket
      frame through khung_tu_phieu -> the same variant, no '%(';
  (e) a key with a placeholder and no variant falls back to the existing
      generic ask-back 'llm_unclear';
  (f) every key without a placeholder, called with no params and with an
      unrelated extra param -> exactly the raw template (V2: a bare '%'
      such as cr_dv_oee_pct '%' must not turn into llm_unclear);
  (3) an unknown key still raises KeyError.
Run: python tests/test_e933_no_raw_placeholder.py (from Backend).
"""
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ.setdefault("BACKEND", "groq")

from app.adapters import dem_serial_service as D  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402

LOCALES = ("vi", "en", "ko")
PH_RE = re.compile(r"%\(([A-Za-z_][A-Za-z0-9_]*)\)[0-9.]*([a-zA-Z%])")
BAD = ("%(", "%s", "%d")

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def _clean(out):
    return isinstance(out, str) and bool(out) and not any(b in out for b in BAD)


def _fake(template):
    found = PH_RE.findall(template)
    params = {name: 7 for name, conv in found if conv in "diouxXfFeEgG"}
    for name, conv in found:
        params.setdefault(name, "X")
    return params


# (a) (b) (f): every key, every language.
for _ma, _triple in sorted(ktl._CAU.items()):
    for _idx, _loc in enumerate(LOCALES):
        _mau = _triple[_idx]
        _fake_params = _fake(_mau)
        if PH_RE.search(_mau):
            _out = ktl.cau(_ma, _loc)
            check("(a) %s/%s no params" % (_ma, _loc), _clean(_out), _out)
            _first = PH_RE.findall(_mau)[0][0]
            _partial = {k: v for k, v in _fake_params.items() if k != _first}
            _out = ktl.cau(_ma, _loc, **_partial)
            check("(a) %s/%s missing 1 key (%s)" % (_ma, _loc, _first), _clean(_out), _out)
            _out = ktl.cau(_ma, _loc, **_fake_params)
            check("(b) %s/%s full params" % (_ma, _loc), _out == _mau % _fake_params, _out)
        else:
            _out = ktl.cau(_ma, _loc)
            check("(b) %s/%s no placeholder" % (_ma, _loc), _out == _mau, _out)
            _out = ktl.cau(_ma, _loc, k="X")
            check("(f) %s/%s no placeholder + extra param" % (_ma, _loc), _out == _mau, _out)
# (c): the four no-parameter variants, exact sentences in all languages.
VARIANTS = {
    "ds_khung_tuong_lai": (
        "Khung giờ bạn hỏi ở ngày chưa tới nên chưa có số. Bạn muốn đếm ngày nào đã qua? Ví dụ *hôm qua* hoặc *15/10*.",
        "The window you asked about is on a day that has not come yet, so there is no data. Which past day should I count? E.g. *yesterday* or *15/10*.",
        "\ubb3c\uc5b4\ubcf4\uc2e0 \uc2dc\uac04\ub300\ub294 \uc544\uc9c1 \uc624\uc9c0 \uc54a\uc740 \ub0a0\uc785\ub2c8\ub2e4. \uc9c0\ub09c \ub0a0\uc9dc \uc911 \uc5b4\ub290 \ub0a0\ub85c \uc9d1\uacc4\ud560\uae4c\uc694? \uc608: *\uc5b4\uc81c* \ub610\ub294 *15/10*."),
    "ds_khung_qua_nua_dem": (
        "Khung giờ bạn hỏi vắt qua nửa đêm; mình chỉ đếm trong một ngày. Bạn tách thành hai khung trong cùng một ngày, kèm ngày nhé.",
        "The window you asked about crosses midnight; I can only count within one day. Please split it into two windows within one day, with the day.",
        "\ubb3c\uc5b4\ubcf4\uc2e0 \uc2dc\uac04\ub300\ub294 \uc790\uc815\uc744 \ub118\uc2b5\ub2c8\ub2e4. \ud558\ub8e8 \uc548\uc5d0\uc11c\ub9cc \uc9d1\uacc4\ud560 \uc218 \uc788\uc73c\ub2c8 \ub0a0\uc9dc\uc640 \ud568\uaed8 \ud558\ub8e8 \uc548\uc758 \ub450 \uc2dc\uac04\ub300\ub85c \ub098\ub220 \uc8fc\uc138\uc694."),
    "ds_khung_hong": (
        "Mình không đọc được mốc thời gian bạn hỏi. Bạn cho lại khung giờ, ví dụ *từ 19h04 đến 20h04* nhé.",
        "I could not read the time you asked about. Please give the window again, e.g. *from 19:04 to 20:04*.",
        "\ubb3c\uc5b4\ubcf4\uc2e0 \uc2dc\uac01\uc744 \uc77d\uc744 \uc218 \uc5c6\uc2b5\ub2c8\ub2e4. \uc2dc\uac04\ub300\ub97c \ub2e4\uc2dc \uc54c\ub824 \uc8fc\uc138\uc694. \uc608: *19:04\ubd80\ud130 20:04\uae4c\uc9c0*."),
    "ds_chua_vao_ca": (
        "Chưa vào ca hôm nay nên chưa có số serial để đếm.",
        "Today's shift has not started yet, so there are no serials to count.",
        "\uc624\ub298 \uad50\ub300\uac00 \uc544\uc9c1 \uc2dc\uc791\ub418\uc9c0 \uc54a\uc544 \uc9d1\uacc4\ud560 \uc2dc\ub9ac\uc5bc\uc774 \uc5c6\uc2b5\ub2c8\ub2e4."),
}
LY_DO = {"ds_khung_tuong_lai": "khung_tuong_lai", "ds_khung_qua_nua_dem": "khung_qua_nua_dem",
         "ds_khung_hong": "khung_hong", "ds_chua_vao_ca": "chua_vao_ca"}
for _ma, _triple in VARIANTS.items():
    for _idx, _loc in enumerate(LOCALES):
        _out = ktl.cau(_ma, _loc)
        check("(c) %s/%s variant" % (_ma, _loc), _out == _triple[_idx], _out)

# (d): the real render path — HoiLai.text() is what app.py calls.
for _ma, _ly_do in LY_DO.items():
    for _idx, _loc in enumerate(LOCALES):
        _out = D.HoiLai(_ly_do).text(_loc)
        check("(d) HoiLai(%s)/%s" % (_ly_do, _loc), _out == VARIANTS[_ma][_idx], _out)
_err = None
try:
    D.khung_tu_phieu({"thoi_gian": {"kieu": "ky_lich", "nguyen_van": "ngay mai",
                                    "don_vi": "ngay", "vi_tri": "sau"}})
except D.HoiLai as _ex:
    _err = _ex
check("(d) khung_tu_phieu(ngay mai) -> HoiLai khung_tuong_lai",
      _err is not None and _err.ly_do == "khung_tuong_lai", getattr(_err, "ly_do", None))
if _err is not None:
    for _idx, _loc in enumerate(LOCALES):
        _out = _err.text(_loc)
        check("(d) khung_tu_phieu render/%s" % _loc, _out == VARIANTS["ds_khung_tuong_lai"][_idx], _out)
else:
    check("(d) khung_tu_phieu render (no HoiLai raised)", False, None)

# (e): a placeholder key with no variant falls back to the generic ask-back.
for _idx, _loc in enumerate(LOCALES):
    _out = ktl.cau("ds_hoi_ngay", _loc)
    check("(e) ds_hoi_ngay missing k -> llm_unclear/%s" % _loc,
          _out == ktl._CAU["llm_unclear"][_idx], _out)

# (3): an unknown key still raises KeyError (a programming error, not swallowed).
try:
    ktl.cau("khong_co_ma_nay", "vi")
    check("(3) unknown key -> KeyError", False, None)
except KeyError:
    check("(3) unknown key -> KeyError", True)

print("Passed: %d/%d" % (total - fails, total))
sys.exit(1 if fails else 0)
