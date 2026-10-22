# -*- coding: utf-8 -*-
"""B65-7c P3 (a)(c)(d) — 0 Groq / MES / DB, khong ghi / xoa file.

(a) response_blocks tach notice time_defaulted theo co time_note_first (app.py gan), khong do chuoi from/to.
(c) ky tu vo hinh ngay sau tu loai ("line<ZWSP>fusing") khong lam mat tu loai: chuan hoa o MOT cho (ten_goi_map.chuan).
(d) cat danh sach hoi lai: toi da HOI_LAI_TOI_DA muc + "va M muc khac" (vi/en/ko), M dem tu du lieu.
(H74 khi bang rong: luat chua co trong docs -> chua lam, xem bao cao CAN HOI.)
Chay: python tests/test_b65_7c3.py (tu Backend)."""
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_b65_7_luot4 as T  # noqa: E402  (dat env, nap app, danh muc ten goi)

from app import response_blocks as rb  # noqa: E402
from app.planner import ten_goi_map as tgm  # noqa: E402

check = T.check
TD = {"from": "2026-10-01", "to": "2026-10-31"}
NOTE = "ℹ️ Câu hỏi không nêu mốc thời gian nên mình lấy tháng này (2026-10-01 → 2026-10-31)."
NOTE_EN = "ℹ️ No period was given, so I used this month (2026-10-01 → 2026-10-31)."
ROWS = [{"a": 1}]


def notices(resp, loc="vi"):
    return [b for b in rb.build_blocks(resp, locale=loc) if b.get("type") == "notice" and b.get("code") == "time_defaulted"]


def txt(resp, loc="vi"):
    """Than tra loi: khoi text tru khoi la chu cua mot notice / clarify (text_ref, B106)."""
    bl = rb.build_blocks(resp, locale=loc)
    refs = {b.get("text_ref") for b in bl if b.get("text_ref")}
    return " ".join(b.get("content", "") for b in bl if b.get("type") == "text" and b.get("id") not in refs)


def phan_a():
    for loc, note in (("vi", NOTE), ("en", NOTE_EN), ("ko", NOTE_EN)):
        base = {"time_defaulted": dict(TD), "planner_result": {"data": ROWS, "count": 1}}
        # co True: tach theo co, ke ca khi cau mac dinh KHONG chua chuoi from/to (khong do chuoi)
        r = dict(base, chat_text=note + "\n\nTra loi.", time_note_first=True)
        n = notices(r, loc)
        check("a %s co True: tach notice" % loc, len(n) == 1 and n[0]["period"] == TD and "Tra loi." in txt(r, loc)
              and "ℹ" not in n[0]["message"])
        r = dict(base, chat_text="ℹ️ Mac dinh ky la thang nay.\n\nTra loi.", time_note_first=True)
        check("a %s co True, van ban khong chua from/to -> van tach" % loc, len(notices(r, loc)) == 1)
        # co False: dau van ban la canh bao khac, du chua chuoi giong from/to -> KHONG tach
        gia = "ℹ️ Day la so toan nha may 2026-10-01 va 2026-10-31.\n\n" + note + "\n\nTra loi."
        r = dict(base, chat_text=gia, time_note_first=False)
        check("a %s co False + chuoi from/to gia -> khong tach" % loc, not notices(r, loc) and "toan nha may" in txt(r, loc))
        # khong co: nhu cu
        r = dict(base, chat_text=note + "\n\nTra loi.")
        check("a %s khong co -> nhu cu (tach)" % loc, len(notices(r, loc)) == 1)
        r = dict(base, chat_text=gia)
        check("a %s khong co, doan dau chua from/to -> nhu cu (tach)" % loc, len(notices(r, loc)) == 1)
        r = dict(base, chat_text="Day la so toan nha may.\n\n" + note)
        check("a %s khong co, doan dau khong phai ℹ️ -> khong tach" % loc, not notices(r, loc))
        r = dict(base, chat_text="ℹ️ khac.\n\nTra loi.")
        check("a %s khong co, thieu from/to -> khong tach" % loc, not notices(r, loc))
        # co True nhung khong co time_defaulted -> khong tach (khong co period de gan)
        r = {"chat_text": note + "\n\nTra loi.", "time_note_first": True, "planner_result": {"data": ROWS, "count": 1}}
        check("a %s co True thieu time_defaulted -> khong tach" % loc, not notices(r, loc))
        # doan dau nhieu dong: khong tach
        r = dict(base, chat_text=note + "\nthem dong\n\nTra loi.", time_note_first=True)
        check("a %s doan dau nhieu dong -> khong tach" % loc, not notices(r, loc))


INVIS = ["​", "‌", "‍", " ", "﻿", "⁠", " "]
ZW = INVIS[:3] + INVIS[4:6]


def loc_(q, fac="DJVN1"):
    r = tgm.tim_ten_goi(q, fac)
    sl = r.get("sai_loai") or {}
    return (r["filters"], [o["ma"] for o in r["mo_ho"]], sl.get("loai"), [o["ma"] for o in sl.get("lua_chon") or []])


def phan_c():
    mau = [("công đoạn %sfusing", "vi"), ("process %sfusing", "en"), ("line %sfusing", "en"), ("model %sfront flange", "en"),
           ("vật tư %sfusing", "vi"), ("공정 %sfusing", "ko"), ("라인 %sfusing", "ko"), ("station %sfront flange", "en"),
           ("tháng 8 máy %sfusing", "vi")]
    for ch in INVIS:
        for m, lg in mau:
            sach = m.replace("%s", "")          # "line fusing" (khong ky tu)
            sach = sach.replace("  ", " ")
            ngay_sau = m.replace(" %s", "%s")   # ky tu thay cho dau cach: "line<ZW>fusing"
            ngay_sau = ngay_sau % ch
            ca_hai = m % ch                      # dau cach + ky tu: "line <ZW>fusing"
            check("c %r (%s) ngay sau tu loai == khong ky tu" % (ngay_sau, lg), loc_(ngay_sau) == loc_(sach))
            check("c %r (%s) sau dau cach == khong ky tu" % (ca_hai, lg), loc_(ca_hai) == loc_(sach))
        # vi tri dau / cuoi cau
        for q in ("process fusing", "line fusing", "model front flange"):
            check("c %r dau cau" % (ch + q), loc_(ch + q) == loc_(q))
            check("c %r cuoi cau" % (q + ch), loc_(q + ch) == loc_(q))
    # truong hop gay loi that: truoc fix "line<ZW>fusing" mat tu loai -> loc lang le processCode=1411
    for ch in ZW:
        f = loc_("line" + ch + "fusing")
        check("c line%r fusing: khong loc im lang processCode (%s)" % (ch, f), f[0] == {} and f[2] == "line")
        f = loc_("process" + ch + "fusing")
        check("c process%r fusing: processCode 1411" % ch, f[0] == {"processCode": "1411"})
        f = loc_("model" + ch + "front flange")
        check("c model%r front flange: sai_loai model, khong mo_ho" % ch, f[2] == "model" and not f[1])
    # giua ma / giua ten: KHONG doan (b07g) -> khong sinh ma moi, khong nem loi
    for ch in INVIS:
        f = loc_("process fu" + ch + "sing")
        check("c giua ten %r: khong loc nham (%s)" % (ch, f), f[0] == {})
    # khong ReDoS: chuoi dai ky tu vo hinh
    import time
    t0 = time.monotonic()
    loc_("line" + "​" * 20000 + "fusing " * 50)
    loc_("​" * 30000)
    check("c 20000 ZWSP khong treo", time.monotonic() - t0 < 3)
    check("c chuan: ZWSP giua ma van khong dinh (b07g)", tgm.chuan("ROTOR​A") == "rotor​a")
    check("c chuan: sau tu loai thanh dau cach", tgm.chuan("công đoạn​A1") == "cong doan a1")


def phan_d():
    N = tgm.HOI_LAI_TOI_DA
    check("d N mac dinh 8", N == 8)
    for n in (0, 1, 3, N - 1, N, N + 1, N + 2, 50, 1457):
        dong = ["• mc%d" % i for i in range(n)]
        for lg, tail in (("vi", "và %d mục khác"), ("en", "and %d more"), ("ko", "외 %d개")):
            out = tgm.rut_gon_dong(dong, lg)
            ds = out.split("\n") if out else []
            if n <= N:
                check("d n=%d %s: khong cat" % (n, lg), ds == dong)
            else:
                m = n - N
                check("d n=%d %s: %d dong + 'M=%d'" % (n, lg, N, m), ds[:N] == dong[:N] and ds[N] == tail % m and len(ds) == N + 1)
    check("d locale la gia tri la -> vi", tgm.rut_gon_dong(["a"] * 10, None).endswith("và 2 mục khác")
          and tgm.rut_gon_dong(["a"] * 10, "").endswith("và 2 mục khác"))
    check("d dong khong phai chuoi / None", tgm.rut_gon_dong(None) == "" and tgm.rut_gon_dong([1, 2]) == "1\n2")
    # toi_da tuy chon
    check("d toi_da=3", tgm.rut_gon_dong(list("abcde"), "en", 3) == "a\nb\nc\nand 2 more")
    # noi vao cau hoi that: cau_hoi_sai_loai voi 50 ung vien
    opts = [{"ma": "M%02d" % i, "ten": "x", "loai": "vật tư", "khoa": "materialCode", "nha_may": "DJVN1", "ten_danh_muc": "", "ten_goi": "xx", "dong": 1} for i in range(50)]
    sl = {"ten_goi": "xx", "loai": "model", "khoa": "modelCode", "lua_chon": opts}
    for lg, tail in (("vi", "và 42 mục khác"), ("en", "and 42 more"), ("ko", "외 42개")):
        c = tgm.cau_hoi_sai_loai(sl, "DJVN", lg)
        check("d cau_hoi_sai_loai %s: %d bullet + %r" % (lg, N, tail), c.count("•") == N and c.endswith(tail))
    c = tgm.cau_hoi_sai_loai(dict(sl, lua_chon=opts[:3]), "DJVN", "vi")
    check("d cau_hoi_sai_loai 3 muc: khong cat", c.count("•") == 3 and "mục khác" not in c)


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    for ph in (phan_a, phan_c, phan_d):
        try:
            ph()
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check("%s nem loi %s: %s" % (ph.__name__, type(e).__name__, e), False)
    print("%s — %d loi / %d ca" % ("DAT" if not T.fails else "HONG", T.fails, T.total))
    sys.exit(1 if T.fails else 0)
