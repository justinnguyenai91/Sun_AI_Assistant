# -*- coding: utf-8 -*-
"""B65-8f vong 2 — bo cau so sanh voi goc aba9a07 (buoi x so x duoi x 2 vi tri). Dung chung cho test va cho viec
chup fixture goc (tests/fixtures/b65_8f_goc_aba9a07.json). Khong chay mot minh."""

SO = ["7-9", "1-3", "10-11"]
VI_DV = ["ngày", "ngay", "tháng", "thang", "tuần", "tuan", "năm", "nam", "quý", "quy", "tiếng", "tieng", "phút",
         "phut", "giây", "giay"]
EN_DV = ["day", "days", "month", "months", "week", "weeks", "year", "years", "hour", "hours", "minutes", "seconds"]
KO_DV = ["일", "월", "주", "년", "시간", "분", "초", "개월"]
# don vi + duoi tao thanh MOT moc ngay/ky that ("ngay hom qua", "tuan truoc", "day before yesterday"): chu don vi
# MO DAU moc -> "7-9" van la khung gio gan moc do. Con "tuan hom qua", "phut hom qua", "7-9일 어제": don vi that, moc
# ke sau la moc rieng ("roi") -> doi sang ca ngay/ky la DUNG, khong tinh la lui.
MO_DAU = {
    "ngày": ["hôm qua", "hôm nay", "mai", "kia", "15/10", "15", "trước", "10", "hôm kia"],
    "ngay": ["hôm qua", "hôm nay", "mai", "15/10", "15", "truoc"],
    "tuần": ["này", "trước", "sau", "10"], "tuan": ["nay", "truoc", "sau"],
    "tháng": ["này", "trước", "sau", "10"], "thang": ["nay", "truoc", "sau"],
    "năm": ["nay", "ngoái", "này", "trước"], "nam": ["nay", "ngoai"],
    "quý": ["này", "trước"], "quy": ["nay", "truoc"],
    "day": ["before yesterday"], "week": ["ago"], "weeks": ["ago"], "month": ["ago"], "days": ["ago"],
}
ROI = ["hôm qua", "hôm nay", "yesterday", "today", "어제", "오늘"]
LANG = {  # ngon ngu -> (buoi, don vi, moc tran)
    "vi": (["sáng", "chiều", "buổi tối", "sang", "toi"], VI_DV, ["hôm qua", "ngày mai", "ngày 15/10", "ngày 15",
           "tuần trước", "tuần này", "tuần sau", "tháng này", "năm nay", "hôm kia"]),
    "en": (["morning", "afternoon", "evening"], EN_DV, ["day before yesterday", "yesterday", "today", "last week",
                                                         "this month"]),
    "ko": (["오전", "오후", "저녁"], KO_DV, ["어제", "오늘", "지난주", "이번 달", "15일"]),
}


def corpus():
    """Danh sach cau: (cau, nhom): 'dv' don vi tran, 'dv_moc' don vi + duoi tao thanh moc (kiem LUI), 'roi' don vi +
    moc rieng, 'moc' moc khong don vi (kiem LUI). Moi cum co 2 vi tri buoi (truoc / sau); ko them dang "7-9일"."""
    qs = []
    for lang, (buois, dvs, mtran) in LANG.items():
        for b in buois:
            for so in SO:
                for dv in dvs:
                    ds = [(dv, "dv")] + [(dv + " " + m, "dv_moc") for m in MO_DAU.get(dv, [])] \
                        + [(dv + " " + m, "roi") for m in ROI if m not in MO_DAU.get(dv, [])]
                    for d, nhom in ds:
                        qs += [("%s %s %s" % (b, so, d), nhom), ("%s %s %s" % (so, d, b), nhom)]
                        if lang == "ko":
                            qs += [("%s %s%s" % (b, so, d), nhom), ("%s%s %s" % (so, d, b), nhom)]
                for m in mtran:
                    qs += [("%s %s %s" % (b, so, m), "moc"), ("%s %s %s" % (so, m, b), "moc")]
    seen, out = set(), []
    for q, n in qs:
        if q not in seen:
            seen.add(q)
            out.append((q, n))
    return out


def phan_loai(te, q, H):
    """WIN hh-hh@tu..den | ASK (co hoi lai) | CA (co moc ngay/ky, khong khung gio, khong hoi lai) | NONE."""
    r = te.find(q, H)
    hs = te.hieu_thoi_gian(q, H)
    if r and r["key"] == "time_window":
        return "WIN %s-%s@%s" % (r["gio_tu"][:2], r["gio_den"][:2], r["from"])
    if any(x["loai"] == "hoi_lai" for x in hs):
        return "ASK"
    if r is not None or any(x["loai"] == "moc" for x in hs):
        return "CA"
    return "NONE"
