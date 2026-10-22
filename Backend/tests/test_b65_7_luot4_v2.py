# -*- coding: utf-8 -*-
"""B65-7 luot 4 — vong sua theo reviewer (0 Groq / MES / DB, khong ghi / xoa file).

1. tim_ten_goi: cau noi ro loai (line / model / cong doan / vat tu / NCC) ma ten goi chi co ung vien loai khac -> KHONG
   loc im lang ({} = so toan nha may), tra sai_loai de app hoi lai; rieng "may" giu duong tim_may / may_khong_thay.
2. response_blocks: khoi notice time_defaulted chi tach khi doan dau dung la cau mac dinh thoi gian; ghi chu H74
   ("Day la so toan ...") ghep truoc thi o lai khoi text, dung dau.
3. "tram" / "station" la tu loai cong doan; thu tu mark_note(dau=True) ban tieng Han.
Chay: python tests/test_b65_7_luot4_v2.py (tu Backend)."""
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_b65_7_luot4 as T  # noqa: E402  (dat env, nap app)

from app import response_blocks as rb  # noqa: E402
from app.adapters import data_notes  # noqa: E402
from app.planner import ten_goi_map as tgm  # noqa: E402
from app.planner import thuc_the as tt  # noqa: E402

check, plan_cuoi = T.check, T.plan_cuoi
FF = ["8056-C04-F", "4407-C04-F-002-P", "4407-C04-F-002", "8023-C04-F-003", "8060-C04-F", "8033-C04-F-001"]


def tim(q, fac="DJVN1", chon=None):
    return tgm.tim_ten_goi(q, fac, chon=chon)


def ma_sl(r):
    return [o["ma"] for o in (r.get("sai_loai") or {}).get("lua_chon") or []]


def phan_1_sai_loai():
    for q, loai in [("model front flange tháng 8", "model"), ("Model Front Flange tháng 8", "model"),
                    ("model front flange in August", "model"), ("모델 front flange 8월", "model"),
                    ("mã model: front flange", "model"), ("công đoạn front flange hôm qua", "công đoạn"),
                    ("process front flange", "công đoạn"), ("공정 front flange 어제", "công đoạn"),
                    ("line front flange", "line"), ("ncc front flange", "NCC")]:
        r = tim(q)
        sl = r.get("sai_loai") or {}
        check("1 %r: khong loc im lang (%s)" % (q, r["filters"]), r["filters"] == {} and not r["mo_ho"])
        check("1 %r: sai_loai %s, 6 ung vien vat tu (%s)" % (q, loai, sl.get("loai")),
              sl.get("loai") == loai and ma_sl(r) == FF and sl.get("khoa") == tgm.KHOA_LOC[loai])
    for q, loai in [("line fusing hôm qua", "line"), ("LINE FUSING", "line"), ("라인 fusing 어제", "line"),
                    ("line fusing yesterday", "line"), ("vật tư fusing", "vật tư"), ("model fusing", "model")]:
        r = tim(q)
        check("1 %r: mot ung vien khac loai van hoi (%s)" % (q, r), r["filters"] == {}
              and (r.get("sai_loai") or {}).get("loai") == loai and ma_sl(r) == ["1411"])
    # ky tu trang la quanh tu loai / ten
    # (ZWSP ngay sau tu loai: chuan() co y khong bo zero-width (b07g "ROTOR<ZWSP>A" khong doan) -> tu loai khong nhan;
    # front flange van hoi mo_ho, khong im lang. Ghi NEN SUA SAU, khong test o day.)
    for q in ("model\xa0front flange", " MODEL  front   flange ", "model:\tfront flange"):
        check("1 %r: van sai_loai model" % q, (tim(q).get("sai_loai") or {}).get("loai") == "model")
    # quyen nha may: ung vien chi cua nha may dang hoi (front flange chi co o DJVN1)
    r = tim("model front flange", "TMS")
    check("1 TMS model front flange: khong lo ma DJVN1 (%s)" % r, not r.get("sai_loai") and r["filters"] == {})
    # cau dai: khong treo
    import time as _t
    t0 = _t.monotonic()
    tim("model " * 3000 + "front flange")
    tim(("model front flange " * 300)[:20000])
    check("1 cau dai < 2 s (%.2f)" % (_t.monotonic() - t0), _t.monotonic() - t0 < 2)
    # TMS: ten cua hai loai khac (cong doan + NCC) -> hoi ca hai
    r = tim("line vi kiet tháng 8", "TMS")
    check("1 line vi kiet TMS -> hoi 1398 + CTVK (%s)" % ma_sl(r), sorted(ma_sl(r)) == ["1398", "CTVK"])


def phan_2_chot():
    r = tim("model front flange tháng 8", chon=["8056-C04-F"])
    check("2 bam 8056-C04-F -> loc vat tu (%s)" % r, r["filters"] == {"materialCode": "8056-C04-F"}
          and "sai_loai" not in r)
    r = tim("model front flange 8060-C04-F tháng 8")
    check("2 go thang ma trong cau -> chot (%s)" % r, r["filters"] == {"materialCode": "8060-C04-F"})
    r = tim("line fusing hôm qua", chon=["1411"])
    check("2 bam 1411 -> processCode (%s)" % r, r["filters"] == {"processCode": "1411"})
    for rac in (["ZZZ"], [None], "", None, 5, [""]):
        r = tim("model front flange", chon=rac)
        check("2 chon rac %r -> van hoi" % (rac,), r["filters"] == {} and ma_sl(r) == FF)
    # chon ca hai ung vien -> khong chac -> van hoi
    r = tim("model front flange", chon=FF[:2])
    check("2 chon hai ma -> van hoi", r["filters"] == {} and bool(r.get("sai_loai")))


def phan_3_giu_cu():
    # "may": duong tim_may / may_khong_thay lo, tim_ten_goi khong hoi
    for q in ("máy fusing hôm qua", "machine fusing", "설비 Fusing", "Máy Magnet bonding số 1 line BA00 hôm qua"):
        fac = "TMS" if "Magnet" in q else "DJVN1"
        r = tim(q, fac)
        check("3 %r: may -> khong sai_loai, khong loc (%s)" % (q, r),
              "sai_loai" not in r and not r["mo_ho"] and "materialCode" not in r["filters"]
              and "processCode" not in r["filters"])
    check("3 공정 VI KIET -> 1398", tim("공정 VI KIET 어제", "TMS")["filters"] == {"processCode": "1398"})
    check("3 công đoạn vĩ kiệt -> 1398", tim("công đoạn vĩ kiệt", "TMS")["filters"] == {"processCode": "1398"})
    for q in ("hôm qua mấy main box lỗi", "mấy main box"):
        r = tim(q, "TMS")
        check("3 %r: van mo_ho, khong sai_loai (%d)" % (q, len(r["mo_ho"])), len(r["mo_ho"]) >= 2 and "sai_loai" not in r)
    check("3 line Magnet -> MAG1", tim("line Magnet hôm qua")["filters"] == {"lineCode": "MAG1"})
    check("3 line rotor a -> RA01", tim("line rotor a tháng 8", "TMS")["filters"] == {"lineCode": "RA01"})
    check("3 BASE tran van mo_ho", len(tim("BASE tháng 8", "TMS")["mo_ho"]) >= 2)
    r = tim("front flange tháng 8")
    check("3 front flange khong tu loai -> mo_ho 6 (khong sai_loai)", len(r["mo_ho"]) == 6 and "sai_loai" not in r)
    check("3 cau khong ten -> dung {} cu", tim("sản lượng hôm qua") == {"filters": {}, "mo_ho": []})
    # mo_ho dung truoc thi hoi mo_ho truoc (mot cau hoi mot luc), sai_loai khong lam mat mo_ho
    r = tim("front flange và line fusing")
    check("3 mo_ho + sai_loai -> hoi mo_ho truoc", len(r["mo_ho"]) == 6)


def phan_4_chong_cho():
    goc = tgm._data
    try:
        vt = {"nha_may": "DJVN1", "loai": "vật tư", "ten_goi": "front flange", "ma": "VT-1", "ten_danh_muc": "",
              "dong": 1}
        md = {"nha_may": "DJVN1", "loai": "model", "ten_goi": "flange", "ma": "MD-1", "ten_danh_muc": "", "dong": 2}
        ln = {"nha_may": "DJVN1", "loai": "công đoạn", "ten_goi": "gamma", "ma": "CD-1", "ten_danh_muc": "", "dong": 3}
        tgm._data = {"DJVN1": [("front flange", [vt]), ("gamma", [ln]), ("flange", [md])]}
        r = tim("model front flange")
        check("4 ten ngan hon DUNG loai trong cum -> loc model, khong hoi (%s)" % r,
              r["filters"] == {"modelCode": "MD-1"} and "sai_loai" not in r)
        r = tim("line gamma va model front flange")
        check("4 hai ten: model front flange lay flange; line gamma hoi (%s)" % r,
              r.get("sai_loai", {}).get("ten_goi") == "gamma" and r["filters"] == {})
        tgm._data = {"DJVN1": [("front flange", [vt]), ("gamma", [ln])]}
        r = tim("line gamma, model front flange")
        check("4 hai ten sai loai -> hoi ten dung truoc (%s)" % r.get("sai_loai", {}).get("ten_goi"),
              r.get("sai_loai", {}).get("ten_goi") == "gamma")
    finally:
        tgm._data = goc


def phan_5_cau_hoi():
    sl6 = tim("model front flange tháng 8")["sai_loai"]
    sl1 = tim("line fusing hôm qua")["sai_loai"]
    vi = tgm.cau_hoi_sai_loai(sl6, "DJVN", "vi")
    check("5 vi 6 ma (%s)" % vi.split("\n")[0], vi.startswith("Không có model “front flange” ở nhà máy DJVN;")
          and "6 vật tư" in vi and all(m in vi for m in FF))
    en = tgm.cau_hoi_sai_loai(sl6, "DJVN", "en")
    check("5 en 6 ma (%s)" % en.split("\n")[0], en.startswith("There is no model “front flange” at factory DJVN;")
          and "6 different materials" in en and all(m in en for m in FF))
    ko = tgm.cau_hoi_sai_loai(sl6, "DJVN", "ko-KR")
    check("5 ko 6 ma (%s)" % ko.split("\n")[0], ko.startswith("DJVN 공장에 모델 “front flange”이(가) 없습니다.")
          and "자재 6개" in ko and all(m in ko for m in FF))
    vi1 = tgm.cau_hoi_sai_loai(sl1, "DJVN", "vi")
    check("5 vi 1 ma (%s)" % vi1.split("\n")[0],
          vi1.split("\n")[0] == "Không có line “FUSING” ở nhà máy DJVN; “FUSING” là công đoạn 1411 — ý bạn là công đoạn này?")
    en1 = tgm.cau_hoi_sai_loai(sl1, "DJVN", "en")
    check("5 en 1 ma", en1.split("\n")[0] == "There is no line “FUSING” at factory DJVN; “FUSING” is process 1411 — "
                                             "did you mean this process?")
    ko1 = tgm.cau_hoi_sai_loai(sl1, "DJVN", "ko")
    check("5 ko 1 ma (%s)" % ko1.split("\n")[0], "라인 “FUSING”" in ko1 and "공정 1411" in ko1)
    # ung vien hai loai -> "ma" chung
    slv = tim("line vi kiet", "TMS")["sai_loai"]
    check("5 hai loai ung vien -> 'mã' chung", "2 mã" in tgm.cau_hoi_sai_loai(slv, "TMS", "vi"))
    # khong ung vien -> bao khong thay, khong nut
    sl0 = dict(sl1, lua_chon=[])
    for lg, mau in (("vi", "Mình không tìm thấy line “FUSING” ở nhà máy DJVN."), ("en", "I could not find line “FUSING”"),
                    ("ko", "DJVN 공장에서 라인 “FUSING”을(를) 찾지 못했습니다.")):
        c = tgm.cau_hoi_sai_loai(sl0, "DJVN", lg)
        check("5 khong ung vien %s (%s)" % (lg, c), c.startswith(mau) and "•" not in c)
    for rac in ({}, {"lua_chon": "x"}, {"lua_chon": [None, 1, {"ma": ""}]}, {"khoa": None}):
        try:
            tgm.cau_hoi_sai_loai(rac, None, None)
            check("5 rac %r khong nem loi" % (rac,), True)
        except Exception as e:  # noqa: BLE001
            check("5 rac %r nem %s" % (rac, e), False)
    # khoi clarify nhu app.py dung
    opts = sl6["lua_chon"]
    resp = {"needs_name": True, "chat_text": vi, "intent": {"intent": "clarify", "source": "ten_goi"},
            "name_options": [{"value": o["ma"], "label": tgm.nhan_lua_chon(o), "group": o.get("loai")} for o in opts]}
    bl = rb.build_blocks(resp)
    check("5 B106 text (chat_text) truoc clarify", [b["type"] for b in bl] == ["text", "clarify"]
          and bl[0]["content"] == vi.strip() and bl[1]["text_ref"] == bl[0]["id"])
    bl = bl[1:]
    check("5 khoi clarify ten_goi 6 nut", len(bl) == 1 and bl[0]["field"] == "ten_goi" and len(bl[0]["options"]) == 6
          and bl[0]["question"].startswith("Không có model"))
    src = open(os.path.join(os.path.dirname(tgm.__file__), "..", "app.py"), encoding="utf-8").read()
    check("5 app.py co nhanh sai_loai", 'isinstance(_tg.get("sai_loai"), dict)' in src and "cau_hoi_sai_loai" in src)


def phan_6_tram():
    for q in ("trạm FUSING hôm qua", "tram fusing hom qua", "station fusing yesterday", "workstation fusing",
              "Trạm: Fusing"):
        r = tim(q)
        check("6 %r -> 1411 (%s)" % (q, r["filters"]), r["filters"] == {"processCode": "1411"} and "sai_loai" not in r)
        check("6 %r -> khong hoi trung may" % q, not tt.ten_tran_trung_may(q, "DJVN1", T.DM_DJ).get("hoi"))
    # ranh tu: "trams" / "ostation" khong phai tu loai -> "front flange" van la ten tran (mo_ho), khong sai_loai
    for q in ("trams front flange", "ostation front flange"):
        r = tim(q)
        check("6 %r khong coi la tu loai (%s)" % (q, r.get("sai_loai")), "sai_loai" not in r and len(r["mo_ho"]) == 6)
    r = tim("trạm front flange")
    check("6 tram + ten chi la vat tu -> hoi sai_loai cong doan", (r.get("sai_loai") or {}).get("loai") == "công đoạn")
    check("6 'tram' khong lam hong 'trạm vĩ kiệt' TMS", tim("trạm vĩ kiệt", "TMS")["filters"] == {"processCode": "1398"})


def _h74(lang):
    data_notes.begin()
    plan_cuoi("CA01 hoặc RA01 tháng 8", line="CA01")
    return data_notes.warnings(lang == "vi", False, lang=lang)


def phan_7_blocks():
    td = {"from": "2026-10-01", "to": "2026-10-19"}
    for lang in ("vi", "en", "ko"):
        note = ("ℹ️ Câu hỏi không nêu mốc thời gian nên mình lấy tháng này (2026-10-01 → 2026-10-19)." if lang == "vi"
                else "ℹ️ No period was given, so I used this month (2026-10-01 → 2026-10-19).")
        body = "Sản lượng 100." if lang == "vi" else "Output 100."
        dn = _h74(lang)
        h74 = dn[0]
        check("7 %s co H74 (%s)" % (lang, h74[:40]), h74.startswith("ℹ️ ") and ("CA01" in h74))
        rows = {"data": [{"a": 1}]}
        for co_td in (True, False):
            for co_h in (True, False):
                text = note + "\n\n" + body if co_td else body
                if co_h:
                    text = "\n".join(dn) + "\n\n" + text
                resp = {"chat_text": text, "planner_result": rows, "decision": {}}
                if co_td:
                    resp["time_defaulted"] = dict(td)
                bl = rb.build_blocks(resp, lang)
                tag = "7 %s td=%s h74=%s" % (lang, co_td, co_h)
                notices = [b for b in bl if b.get("type") == "notice"]
                # B106: khoi text cua notice (text_ref) la chu cua notice, khong phai than tra loi
                refs = {b.get("text_ref") for b in notices}
                texts = [b["content"] for b in bl if b.get("type") == "text" and b.get("id") not in refs]
                if co_h:
                    check(tag + ": khoi dau la text bat dau bang H74 (%s)" % str(bl[0])[:80],
                          bl[0].get("type") == "text" and bl[0]["content"].startswith(h74))
                    check(tag + ": khong notice time_defaulted nuot H74", not any(
                        n.get("code") == "time_defaulted" for n in notices))
                    if co_td:
                        check(tag + ": cau mac dinh thoi gian van con trong text", note in texts[0]
                              and texts[0].index(h74) < texts[0].index(note))
                elif co_td:
                    check(tag + ": notice time_defaulted dung cau + period (%s)" % notices,
                          len(notices) == 1 and notices[0]["code"] == "time_defaulted"
                          and notices[0]["message"] == note.replace("ℹ️", "").strip()
                          and notices[0]["period"] == td and bl[1] is notices[0]
                          and bl[0].get("id") == notices[0].get("text_ref") and bl[0]["content"] == notices[0]["message"])
                    check(tag + ": text chi con than", texts == [body])
                else:
                    check(tag + ": chi text", not notices and texts == [body])
    # ghi chu dau khac (khong phai cau thoi gian, khong co ngay) -> khong gan code time_defaulted
    bl = rb.build_blocks({"chat_text": "ℹ️ Ghi chú khác.\n\nThân.", "time_defaulted": dict(td),
                          "planner_result": {"data": [{"a": 1}]}, "decision": {}})
    check("7 ghi chu ℹ️ khac dau -> khong notice", not [b for b in bl if b.get("type") == "notice"])
    # time_defaulted rac / thieu ngay -> khong tach, khong nem loi
    for tdr in ({}, {"from": None}, {"from": "2026-10-01"}, "x"):
        bl = rb.build_blocks({"chat_text": "ℹ️ Câu hỏi không nêu mốc (2026-10-01 → 2026-10-19).\n\nThân.",
                              "time_defaulted": tdr, "planner_result": {"data": []}, "decision": {}})
        check("7 time_defaulted rac %r -> khong notice" % (tdr,), not [b for b in bl if b.get("type") == "notice"])


def phan_8_ko_thu_tu():
    data_notes.begin()
    data_notes.mark_note("thuong vi", "normal en", "보통 ko")
    data_notes.mark_note("dau vi", "first en", "먼저 ko", dau=True)
    data_notes.mark_note("dau2 vi", "first2 en", None, dau=True)
    ko = data_notes.warnings(False, False, lang="ko")
    check("8 ko: ghi chu dau truoc, theo thu tu, ban ko (%s)" % ko,
          ko == ["ℹ️ 먼저 ko", "ℹ️ first2 en", "ℹ️ 보통 ko"])
    vi = data_notes.warnings(True, False, lang="vi")
    check("8 vi: cung thu tu (%s)" % vi, vi[:2] == ["ℹ️ dau vi", "ℹ️ dau2 vi"] and "thuong vi" in vi[2])
    # ghi chu thuong goi lai voi dau=True -> chuyen len dau, khong lap
    data_notes.mark_note("thuong vi", "normal en", "보통 ko", dau=True)
    ko = data_notes.warnings(False, False, lang="ko")
    check("8 ko: thuong -> dau khong lap (%s)" % ko, ko.count("ℹ️ 보통 ko") == 1 and ko[-1] == "ℹ️ 보통 ko"
          and len(ko) == 3)


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    for ph in (phan_1_sai_loai, phan_2_chot, phan_3_giu_cu, phan_4_chong_cho, phan_5_cau_hoi, phan_6_tram,
               phan_7_blocks, phan_8_ko_thu_tu):
        try:
            ph()
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check("%s nem loi %s: %s" % (ph.__name__, type(e).__name__, e), False)
    print("%s — %d loi / %d ca" % ("DAT" if not T.fails else "HONG", T.fails, T.total))
    sys.exit(1 if T.fails else 0)
