# E312 CHI-RA-TOP SONG: fresh cases for the live chi_ra_top rules (E312).
#
# Each group (top-N count span, negation, scope / named object, loss_count)
# gets one fresh case in vi / en / ko, with wording different from the 23
# converted cases, plus control cases where the frame carries no such field
# (the spec must stay as before) and two frame-only proofs: a question whose
# text looks like a top-N / negated question must still give a spec when the
# frame carries no so_luong / phu_dinh, because nhan_dien_tu_phieu reads only
# the validated frame, never the question text.
#
# No network, no LLM, no MES call: frames are validated by kiem_khung only.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.ai import chi_ra_top as crt  # noqa: E402
from app.planner import hieu_cau as _hc  # noqa: E402
from app.planner import ticket_adapter as _ta  # noqa: E402

OK = 0
BAD = 0


def check(name, cond, detail=""):
    global OK, BAD
    if cond:
        OK += 1
    else:
        BAD += 1
        print("SAI: %s %s" % (name, detail))


_TOOL = {"loss_time": "dung_may", "defect": "loi", "oee": "oee",
         "production": "san_luong"}


def _khung(cau, chi_so, chieu=None, nguyen_van=None, entity="production",
           so_luong=None, phu_dinh=False, pham_vi=None, doi_tuong=None, chua_hieu=None):
    khung = {"loai_cau": "data"}
    if chi_so:
        khung["chi_so"] = list(chi_so)
    if chieu:
        _sx = {"chieu": chieu, "nguyen_van": nguyen_van}
        if so_luong:
            _sx["so_luong_nguyen_van"] = so_luong
        khung["sap_xep"] = _sx
    if pham_vi:
        khung["pham_vi"] = pham_vi
    if doi_tuong:
        khung["doi_tuong"] = doi_tuong
    if chua_hieu:
        khung["chua_hieu"] = chua_hieu
    _obj = {"kind": "data", "tool": _TOOL.get(entity, "san_luong"), "args": {}, "khung": khung}
    if phu_dinh:
        _obj["phep_tinh"] = {"phu_dinh": True}
    return _hc.kiem_khung(_obj, cau, {}) or {}


def _t(spec):
    # nhan_dien returns a dict spec; compare only its kind / order / metric.
    if not spec:
        return None
    return (spec.get("kind"), spec.get("order"), spec.get("metric"))


def _spec(cau, chi_so, chieu, nguyen_van, entity="production", group_by=None, **them):
    plan = {"khung": _khung(cau, chi_so, chieu, nguyen_van, entity, **them)}
    if group_by:
        plan["args"] = {"group_by": list(group_by)}
    return _t(crt.nhan_dien_tu_phieu(plan, entity))


# ---------------------------------------------------------------- top-N count span -> None
check("topN vi", _spec("top 5 line OEE thấp nhất", ["oee"], "tang", "thấp nhất", "oee",
                       ["line"], so_luong="top 5") is None)
check("topN en", _spec("top 2 machines with the longest downtime", ["loss_minutes"],
                       "giam", "longest", "loss_time", ["equipment"], so_luong="top 2") is None)
check("topN ko", _spec("\uac00\uc7a5 \uc624\ub798 \uc815\uc9c0\ud55c \uae30\uacc4 3\ub300",
                       ["loss_minutes"], "giam", "\uac00\uc7a5 \uc624\ub798",
                       "loss_time", ["equipment"], so_luong="3\ub300") is None)

# ---------------------------------------------------------------- GS E834: digits limit, bare comparative does not
check("top3 vi", _spec("top 3 máy dừng lâu nhất", ["loss_minutes"], "giam", "lâu nhất",
                       "loss_time", ["equipment"], so_luong="top 3") is None)
check("superlative vi", _spec("máy nào dừng lâu nhất", ["loss_minutes"], "giam", "lâu nhất",
                               "loss_time", ["equipment"], so_luong="lâu nhất")
      == ("equipment", "desc", "loss_minutes"))
check("top1 vi", _spec("top 1 line OEE thấp nhất", ["oee"], "tang", "thấp nhất", "oee",
                       ["line"], so_luong="top 1") == ("line", "asc", "oee_pct"))
check("top5 en", _spec("top 5 lines with the lowest OEE", ["oee"], "tang", "lowest", "oee",
                       ["line"], so_luong="top 5") is None)
check("superlative en", _spec("which machine stopped the most?", ["loss_minutes"],
                               "giam", "the most", "loss_time", ["equipment"], so_luong="the most")
      == ("equipment", "desc", "loss_minutes"))
check("top3 ko", _spec("\uc0c1\uc704 3 \uae30\uacc4\uc911 \uac00\uc7a5 \uc624\ub798 \uc815\uc9c0\ud55c \uae30\uacc4\ub294?",
                       ["loss_minutes"], "giam", "\uac00\uc7a5 \uc624\ub798",
                       "loss_time", ["equipment"], so_luong="\uc0c1\uc704 3") is None)


# ---------------------------------------------------------------- negation -> None
check("neg vi", _spec("máy nào không dừng lâu nhất", ["loss_minutes"], "giam", "lâu nhất",
                      "loss_time", ["equipment"], phu_dinh=True) is None)
check("neg en", _spec("which line did not have the most defects?", ["defect_count"],
                      "giam", "most", "defect", ["line"], phu_dinh=True) is None)
check("neg ko", _spec("\uac00\uc7a5 \ub9ce\uc774 \uc815\uc9c0\ud558\uc9c0 \uc54a\uc740 "
                      "\uae30\uacc4\ub294?", ["loss_minutes"], "giam",
                      "\uac00\uc7a5 \ub9ce\uc774", "loss_time", ["equipment"],
                      phu_dinh=True) is None)

# ---------------------------------------------------------------- scope / named object -> None
check("scope vi", _spec("line nào OEE ca 1 thấp nhất", ["oee"], "tang", "thấp nhất", "oee",
                        ["line"],
                        pham_vi={"ca": {"gia_tri": "ca_1", "nguyen_van": "ca 1"}}) is None)
check("obj en", _spec("which machine on line MO01 stopped the longest?", ["loss_minutes"],
                      "giam", "longest", "loss_time", ["equipment"],
                      doi_tuong=[{"nguyen_van": "MO01", "loai": "line"}]) is None)
check("scope ko", _spec("\uc57c\uac04\uc870\uc5d0\uc11c OEE\uac00 \uac00\uc7a5 "
                        "\ub0ae\uc740 \ub77c\uc778\uc740?", ["oee"], "tang",
                        "\uac00\uc7a5 \ub0ae\uc740", "oee", ["line"],
                        pham_vi={"ca": {"gia_tri": "ca_dem", "nguyen_van": "\uc57c\uac04\uc870"}})
      is None)

# ---------------------------------------------------------------- loss_count kept -> spec
check("count vi", _spec("máy nào dừng nhiều lần nhất tháng 9?", ["loss_count"], "giam",
                        "nhiều lần nhất", "loss_time", ["equipment"])
      == ("equipment", "desc", "loss_count"))
check("count en", _spec("which machine stopped the most times last week?", ["loss_count"],
                        "giam", "most times", "loss_time", ["equipment"])
      == ("equipment", "desc", "loss_count"))
check("count ko", _spec("\uc815\uc9c0 \ud69f\uc218\uac00 \uac00\uc7a5 \ub9ce\uc740 "
                        "\uae30\uacc4\ub294?", ["loss_count"], "giam",
                        "\uac00\uc7a5 \ub9ce\uc740", "loss_time", ["equipment"])
      == ("equipment", "desc", "loss_count"))

# ---------------------------------------------------------------- control: no extra field -> spec as before
check("ctrl vi", _spec("line nào sản lượng cao nhất", ["actual_production_qty"], "giam",
                       "cao nhất", "production", ["line"]) == ("line", "desc", "san_luong"))
check("ctrl en", _spec("which line has the lowest OEE?", ["oee"], "tang", "lowest", "oee",
                       ["line"]) == ("line", "asc", "oee_pct"))
check("ctrl ko", _spec("OEE\uac00 \uac00\uc7a5 \ub0ae\uc740 \ub77c\uc778\uc740?",
                       ["oee"], "tang", "\uac00\uc7a5 \ub0ae\uc740", "oee", ["line"])
      == ("line", "asc", "oee_pct"))

# ---------------------------------------------------------------- frame only, never the question text
# The question text says top-N / negation, but the frame carries neither:
# a spec must still come out, proving nhan_dien reads only the frame.
check("frame-only topN", _spec("top 3 máy dừng lâu nhất", ["loss_minutes"], "giam", "lâu nhất",
                               "loss_time", ["equipment"]) == ("equipment", "desc", "loss_minutes"))
check("frame-only neg", _spec("line nào không bị lỗi nhiều nhất", ["defect_count"], "giam",
                              "nhiều nhất", "defect", ["line"]) == ("line", "desc", "defect_count"))

# ---------------------------------------------------------------- plumbing: kiem_khung keeps the new fields
_k = _khung("top 5 line OEE thấp nhất", ["oee"], "tang", "thấp nhất", "oee", so_luong="top 5")
check("keep so_luong", _k.get("sap_xep", {}).get("so_luong_nguyen_van") == "top 5", str(_k))
_k = _khung("máy nào không dừng lâu nhất", ["loss_minutes"], "giam", "lâu nhất",
            "loss_time", "equipment", phu_dinh=True)
check("keep phu_dinh", _k.get("phep_tinh", {}).get("phu_dinh") is True, str(_k))
_k = _khung("máy nào dừng nhiều lần nhất tháng 9?", ["loss_count"], "giam",
            "nhiều lần nhất", "loss_time", "equipment")
check("keep loss_count", _k.get("chi_so") == ["loss_count"], str(_k))

# ---------------------------------------------------------------- adapter: ticket phu_dinh survives to_legacy_obj
_ticket = {
    "loai_cau": "du_lieu", "cong_cu": "dung_may", "chi_so": ["loss_minutes"],
    "sap_xep": {"chieu": "giam", "so_luong_nguyen_van": "lâu nhất"},
    "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": "", "phu_dinh": True},
    "doi_tuong": [], "pham_vi": [], "chia_theo": ["equipment"],
    "thoi_gian": {"kieu": "khong_co", "nguyen_van": "", "gia_tri": "", "khoang": [],
                  "buoi": "", "nam": None, "thang": None, "tuan": None},
}
_legacy = _ta.to_legacy_obj(_ticket)
check("adapter phu_dinh", _legacy.get("phep_tinh", {}).get("phu_dinh") is True, str(_legacy))
check("adapter spec None", crt.nhan_dien_tu_phieu(_legacy, "loss_time") is None)

print("TONG: %d dat, %d sai" % (OK, BAD))
print("%s — %d loi" % ("DAT" if BAD == 0 else "HONG", BAD))
sys.exit(1 if BAD else 0)

