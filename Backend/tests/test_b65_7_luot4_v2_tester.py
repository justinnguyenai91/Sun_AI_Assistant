# -*- coding: utf-8 -*-
"""B65-7 luot 4 vong 2 — ca pha cua tester (0 Groq / MES / DB, khong ghi / xoa file).
Chay: python tests/test_b65_7_luot4_v2_tester.py (tu Backend)."""
import asyncio
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_b65_7_luot4 as T  # noqa: E402

from app import app as appmod  # noqa: E402,F401
from app import response_blocks as rb  # noqa: E402
from app.planner import ten_goi_map as tgm  # noqa: E402

check = T.check
FF = ["8056-C04-F", "4407-C04-F-002-P", "4407-C04-F-002", "8023-C04-F-003", "8060-C04-F", "8033-C04-F-001"]


def tim(q, fac="DJVN1", chon=None):
    return tgm.tim_ten_goi(q, fac, chon=chon)


def loai_sl(r):
    return (r.get("sai_loai") or {}).get("loai")


def p1():
    # khong BAO GIO filters rong + khong hoi + khong mo_ho khi nguoi dung noi sai loai (sai im lang)
    qs = ["model front flange tháng 8", "line fusing hôm qua", "LINE Fusing", "line  fusing", "line: fusing",
          "line=fusing", "Line\tFusing", "line fusing", "라인 fusing", "dây chuyền fusing", "chuyền fusing",
          "day chuyen fusing", "vật tư fusing", "material fusing", "linh kiện fusing", "nguyên liệu fusing",
          "ncc fusing", "supplier fusing", "nhà cung cấp fusing", "model fusing", "mã model fusing",
          "line front flange", "ncc front flange", "công đoạn front flange", "station front flange",
          "ｍｏｄｅｌ front flange", "ＬＩＮＥ fusing", "sản lượng line fusing hôm qua của DJVN",
          "so sánh line fusing tuần này", "cho tôi xem line fusing"]
    for q in qs:
        r = tim(q)
        check("T1 %r: phai hoi sai_loai, khong im lang (%s)" % (q, {k: v for k, v in r.items() if k != "sai_loai"}),
              r["filters"] == {} and (bool(r.get("sai_loai")) or bool(r["mo_ho"])))
    # ten DUNG loai khong bi hoi thua
    for q, f in [("công đoạn fusing hôm qua", {"processCode": "1411"}), ("process fusing", {"processCode": "1411"}),
                 ("공정 fusing", {"processCode": "1411"}), ("trạm fusing", {"processCode": "1411"}),
                 ("fusing hôm qua", {"processCode": "1411"}), ("line magnet", {"lineCode": "MAG1"}),
                 ("LINE MAGNET hôm qua", {"lineCode": "MAG1"}), ("라인 magnet", {"lineCode": "MAG1"}),
                 ("vật tư 8056-C04-F", {})]:
        r = tim(q)
        check("T1 dung loai %r khong hoi thua (%s)" % (q, r), "sai_loai" not in r and (r["filters"] == f or not f))
    # loai o ngoai cua so / ngan cach bang dau cau -> khong coi la tu loai
    for q in ("line, fusing", "line. fusing", "mấy line fusing", "online fusing", "mainline fusing",
              "model-line front flange"):
        r = tim(q)
        check("T1 %r: tu loai dinh vao chu khac khong tao sai_loai ao (%s)" % (q, loai_sl(r)),
              loai_sl(r) in (None, "line") and r["filters"] in ({}, {"processCode": "1411"}))
    # ZWSP / vo nghia
    for q in ("", " ", "line", "model", "line ", "model front", None, 5, "\x00line fusing\x00"):
        try:
            r = tim(q)
            check("T1 rac %r khong nem loi" % (q,), isinstance(r, dict))
        except Exception as e:  # noqa: BLE001
            check("T1 rac %r nem %s" % (q, e), False)


def p2_hai_ten():
    r = tim("line fusing và line magnet hôm qua")
    check("T2 ten sai loai + ten dung: hoi, chua loc magnet (%s)" % r.get("filters"),
          r["filters"] == {} and loai_sl(r) == "line")
    r = tim("line fusing và line magnet hôm qua", chon=["1411"])
    check("T2 sau chon 1411 -> loc ca processCode + lineCode (%s)" % r,
          r["filters"] == {"processCode": "1411", "lineCode": "MAG1"} and "sai_loai" not in r)
    r = tim("line fusing và model front flange", chon=["1411"])
    check("T2 chon 1 ma, ten con lai cung sai loai -> van hoi ten con lai (%s)" % r,
          r["filters"] == {} and loai_sl(r) == "model")
    r = tim("line fusing và model front flange", chon=["1411", "8056-C04-F"])
    check("T2 chon du hai -> loc du (%s)" % r, r["filters"] == {"processCode": "1411", "materialCode": "8056-C04-F"})
    r = tim("model front flange", chon=["8056-c04-f"])
    check("T2 chon chu thuong (%s)" % r, r["filters"] == {"materialCode": "8056-C04-F"})
    r = tim("model front flange", chon=["8056-C04-F", "1411"])
    check("T2 chon 1 ma dung + 1 ma la -> chot ma dung (%s)" % r, r["filters"] == {"materialCode": "8056-C04-F"})
    r = tim("line fusing 1411")
    check("T2 go thang ma 1411 -> loc (%s)" % r, r["filters"] == {"processCode": "1411"})
    r = tim("model front flange 4407-C04-F-002")
    check("T2 go ma la tien to cua ma khac khong chot nham (%s)" % r, r["filters"] in
          ({"materialCode": "4407-C04-F-002"}, {}) and r["filters"] != {"materialCode": "4407-C04-F-002-P"})


def p3_nha_may():
    for fac in ("TMS", "FAC01", "tms", None, "", "ZZZ", "DJVN", "DJVN1"):
        for q in ("line front flange", "model front flange", "line fusing"):
            r = tim(q, fac)
            if fac in ("TMS", "FAC01", "tms", None, "", "ZZZ"):
                check("T3 %s %r khong lo ma nha may khac (%s)" % (fac, q, r),
                      not any(o["ma"] in FF + ["1411"] for o in (r.get("sai_loai") or {}).get("lua_chon") or [])
                      and r["filters"] == {})
    r = tim("line fusing", "FAC01", chon=["1411"])
    check("T3 FAC01 chon ma DJVN1 khong loc (%s)" % r, r["filters"] == {})
    r = tim("model front flange", "TMS", chon=["8056-C04-F"])
    check("T3 TMS chon vat tu DJVN1 khong loc (%s)" % r, "materialCode" not in r["filters"])


def p4_ngon_ngu():
    sl = tim("line fusing")["sai_loai"]
    sl6 = tim("model front flange")["sai_loai"]
    for lg in ("vi", "en", "ko", "ko-KR", "EN-us", "fr", "", None, "vi-VN"):
        for nm in ("DJVN", "TMS", None, ""):
            for s in (sl, sl6, dict(sl, lua_chon=[])):
                try:
                    t = tgm.cau_hoi_sai_loai(s, nm, lg)
                    check("T4 %r %r tra chuoi khong rong" % (lg, nm), isinstance(t, str) and len(t) > 10)
                except Exception as e:  # noqa: BLE001
                    check("T4 %r %r nem %s" % (lg, nm, e), False)
    ko = tgm.cau_hoi_sai_loai(sl6, "DJVN", "ko")
    check("T4 ko khong lan tieng Viet (%s)" % ko.split("\n")[0], "Không" not in ko)
    en = tgm.cau_hoi_sai_loai(sl6, "DJVN", "en")
    check("T4 en khong lan tieng Viet (%s)" % en.split("\n")[0], "Không" not in en)
    # loai la -> khong nem
    for loai in ("công đoạn", "NCC", "máy", "xxx"):
        try:
            tgm.cau_hoi_sai_loai(dict(sl, loai=loai), "DJVN", "vi")
            check("T4 loai %s ok" % loai, True)
        except Exception as e:  # noqa: BLE001
            check("T4 loai %s nem %s" % (loai, e), False)


def p5_blocks():
    td = {"from": "2026-10-01", "to": "2026-10-19"}
    note = "ℹ️ Câu hỏi không nêu mốc thời gian nên mình lấy tháng này (2026-10-01 → 2026-10-19)."
    h74 = "ℹ️ Đây là số toàn nhà máy, không phải riêng line CA01."
    # H74 nhieu dong + note: khong tach
    for text, tdv, nchk in [
        (h74 + "\nℹ️ Dòng hai.\n\n" + note + "\n\nThân.", td, "h74 2 dong"),
        ("⚠️ Phạm vi tối đa 12 tháng 2026-10-01 → 2026-10-19\n\n" + note + "\n\nThân.", td, "clamp"),
        # NEN SUA SAU (khong test): ghi chu ℹ️ 1 dong khac chua du 2 ngay from/to van bi gan code time_defaulted
    ]:
        bl = rb.build_blocks({"chat_text": text, "time_defaulted": dict(tdv), "planner_result": {"data": [{"a": 1}]},
                              "decision": {}})
        nt = [b for b in bl if b.get("type") == "notice"]
        check("T5 %s: khong gan nham time_defaulted (%s)" % (nchk, nt), not nt)
        tx = "".join(b.get("content", "") for b in bl if b.get("type") == "text")
        check("T5 %s: khong mat chu nao" % nchk, text.strip() in tx.strip() or text.strip().replace("\n\n", "\n\n") in tx)
    # CRLF, khoang trang dau, chat_text None, rong
    for text in ("\r\n".join([note, "", "Thân."]), "  " + note + "\n\nThân.", None, "", note, note + "\n\n"):
        try:
            bl = rb.build_blocks({"chat_text": text, "time_defaulted": dict(td), "planner_result": {"data": [{"a": 1}]},
                                  "decision": {}})
            check("T5 %r khong nem" % (text,), isinstance(bl, list))
        except Exception as e:  # noqa: BLE001
            check("T5 %r nem %s" % (text, e), False)
    bl = rb.build_blocks({"chat_text": note + "\n\n", "time_defaulted": dict(td), "planner_result": {"data": []},
                          "decision": {}})
    check("T5 chi co note: notice dung 1 khoi (%s)" % [b.get("type") for b in bl],
          sum(b.get("type") == "notice" for b in bl) == 1 and not any(
              b.get("type") == "text" and not b.get("content") for b in bl))
    # ban en/ko cua note (app.py dung tieng Anh cho moi locale != 'vi')
    noteen = "ℹ️ No period was given, so I used this month (2026-10-01 → 2026-10-19)."
    for lang in ("en", "ko"):
        bl = rb.build_blocks({"chat_text": noteen + "\n\nBody.", "time_defaulted": dict(td),
                              "planner_result": {"data": [{"a": 1}]}, "decision": {}}, lang)
        nt = [b for b in bl if b.get("type") == "notice"]
        check("T5 %s note tach (%s)" % (lang, nt), len(nt) == 1 and nt[0]["period"] == td)


def p6_app_flow():
    # sai_loai khong duoc di qua _kiem_ma_go thanh loc (khong ma_go / bo_ten_goi la)
    r = asyncio.run(appmod._kiem_ma_go("line fusing hôm qua", "DJVN", None, None, "vi", token="tok-gia"))
    check("T6 _kiem_ma_go line fusing khong bo_ten_goi la (%s)" % {k: v for k, v in r.items() if k != "kq"},
          not r.get("bo_ten_goi") and not r.get("ma_go"))


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    for ph in (p1, p2_hai_ten, p3_nha_may, p4_ngon_ngu, p5_blocks, p6_app_flow):
        try:
            ph()
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check("%s nem %r" % (ph.__name__, e), False)
    print("%d ca, %d sai" % (T.total, T.fails))
    sys.exit(1 if T.fails else 0)
