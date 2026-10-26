# -*- coding: utf-8 -*-
"""B65-7 luot 4 — ca pha cua tester (0 Groq / MES / DB, khong ghi / xoa file).
Chay: python tests/test_b65_7_luot4_tester.py (tu Backend)."""
import asyncio
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_b65_7_luot4 as T  # noqa: E402  (dat env, nap app; chi chay ca khi goi phan_*)

from app.adapters import data_notes  # noqa: E402
from app.planner import ten_goi_map as tgm  # noqa: E402
from app.planner import thuc_the as tt  # noqa: E402
from app.planner import scope_filters as sf  # noqa: E402
from app import app as appmod  # noqa: E402

check, row, Kho, km, plan_cuoi = T.check, T.row, T.Kho, T.km, T.plan_cuoi


def ghi(name, cond):
    """NEN SUA SAU: in GHI, khong tinh vao so loi (tester B65-7 L4)."""
    if not cond:
        print("GHI ", name)

DM_DJ, FS_A, FS_B = T.DM_DJ, T.FS_A, T.FS_B


def hoi(q, dm=None, fac="DJVN1", chon=None):
    return bool(tt.ten_tran_trung_may(q, fac, DM_DJ if dm is None else dm, chon).get("hoi"))


def phan_1_hoi_thua():
    # cau da du ro -> KHONG duoc hoi lai
    for q in ("công đoạn fusing hôm qua", "cong doan fusing hom qua", "CÔNG ĐOẠN FUSING", "công đoạn: fusing",
              "công đoạn\xa0fusing hôm qua", "công  đoạn   fusing", "process fusing yesterday", "공정 Fusing 어제",
              "라인 fusing 어제", "máy fusing", "설비 fusing 어제", "Fusing B hôm qua"):
        check("1 %r khong hoi" % q, not hoi(q))
    # "trạm" = chinh chu cua ten_danh_muc cong doan 1411 ('trạm: FUSING'); "station" tuong tu
    for q in ("trạm FUSING hôm qua", "tram fusing hom qua", "station fusing yesterday"):
        ghi("1b %r (tram = cong doan) khong nen hoi lai" % q, not hoi(q))
    # fusing tran that su mo ho -> hoi
    for q in ("fusing hôm qua", "Fusing tháng 8", "FUSING", "hôm qua fusing lỗi", "Fusing 어제 생산량", "fusing?",
              "(fusing) hôm qua", "fusing, tháng 8", "\xa0Fusing​"):
        check("1c %r hoi" % q, hoi(q))
    # ranh tu
    for q in ("fusingx hôm qua", "prefusing hôm qua", "fusing_x", "xfusing", "fusing2 hôm qua", "fusingB hôm qua",
              "fus ing", "fus​ing hôm qua"):
        check("1d %r (ranh tu) khong hoi" % q, not hoi(q))
    for q in ("Fusing-B hôm qua", "fusing – A hôm qua"):
        # tim_may phai chot Fusing B / A; ten tran khong duoc hoi chen
        r = km(q)
        h = (r.get("hoi") or ("",))[0]
        check("1e %r khong ten_nhieu_loai (%s)" % (q, h), h != "ten_nhieu_loai")


def phan_2_quyen_nha_may():
    dm = DM_DJ + [row("FAC01", "TMS-099-0001", "Fusing X (TMS)"), row("DJVN1", "D-DEL", "Fusing Z")]
    dm[-1]["state"] = "DELETED"
    r = tt.ten_tran_trung_may("fusing hôm qua", "DJVN1", dm)
    vals = [o["ma"] for o in r.get("hoi") or []]
    check("2 khong lo may nha may khac / may da xoa (%s)" % vals,
          "TMS-099-0001" not in vals and "D-DEL" not in vals and FS_A in vals)
    # dm chi co may nha may khac -> khong hoi
    check("2 chi may FAC01 -> khong hoi", not hoi("fusing hôm qua", [row("FAC01", "TMS-099-0001", "Fusing X")]))
    # may chi con DELETED -> van hoi duoc nhung khong crash
    d = row("DJVN1", "D-DEL", "Fusing Z"); d["state"] = "DELETED"
    r = tt.ten_tran_trung_may("fusing hôm qua", "DJVN1", [d])
    check("2 chi may DELETED -> khong crash (%s)" % r, isinstance(r, dict))
    # qua app: lua chon hoi lai khong chua ma FAC01 khi hoi DJVN
    old = Kho.may["DJVN1"]
    try:
        Kho.may["DJVN1"] = dm
        h = km("fusing hôm qua").get("hoi") or ("", "", [])
        vals = [o["value"] for o in h[2] or []]
        check("2 app lua chon khong lo FAC01 (%s)" % vals, "TMS-099-0001" not in vals and "TMS-099-0001" not in h[1])
    finally:
        Kho.may["DJVN1"] = old


def phan_3_opts_chon_lai():
    h = km("fusing hôm qua").get("hoi")
    check("3 hoi ton tai", bool(h))
    opts = h[2]
    hop_le = {"1411", FS_A, FS_B}
    check("3 moi value la ma hop le (%s)" % [o["value"] for o in opts], {o["value"] for o in opts} == hop_le)
    check("3 moi option co label+group", all(o.get("label") and o.get("group") for o in opts))
    check("3 khong trung value", len({o["value"] for o in opts}) == len(opts))
    for o in opts:
        r = km("fusing hôm qua", chon=[o["value"]])
        if o["value"] == "1411":
            ok = not r.get("hoi") and not r.get("bo_ten_goi")
        else:
            ok = not r.get("hoi") and r.get("ma_go") == {o["value"]: "equipmentCode"} and r.get("bo_ten_goi")
        check("3 chon %s di dung duong (%s)" % (o["value"], r), ok)
        # chon lower-case (FE co the doi hoa thuong)
        r2 = km("fusing hôm qua", chon=[o["value"].lower()])
        check("3 chon %s viet thuong khong hoi lai vo han (%s)" % (o["value"], r2.get("hoi") and r2["hoi"][0]),
              not r2.get("hoi"))
    # chon bang chuoi thay vi list
    r = km("fusing hôm qua", chon="1411")
    check("3 chon chuoi '1411' khong hoi", not r.get("hoi"))
    # sau khi chon may, tim_ten_goi cung chon -> phai co the bo processCode
    r = km("fusing hôm qua", chon=[FS_A])
    tg = tgm.tim_ten_goi("fusing hôm qua", "DJVN1", chon=[FS_A])
    left = {k: v for k, v in tg["filters"].items() if r["bo_ten_goi"].get(k) != v}
    check("3 chon may: processCode bi bo (%s)" % left, "processCode" not in left)
    # chon mot ma ngoai lua chon -> van hoi
    check("3 chon ma la -> van hoi", bool(km("fusing hôm qua", chon=["ZZ-1"]).get("hoi")))
    # en
    h = km("fusing yesterday", locale="en").get("hoi")
    check("3 en cau hoi tieng Anh", bool(h) and "which" in h[1].lower() and "vừa" not in h[1])
    # ko: khong crash
    h = km("Fusing 어제 생산량", locale="ko").get("hoi")
    check("3 ko khong crash", bool(h))


def phan_4_khong_doi_cau_khong_ten():
    for q in ("hôm qua sản lượng bao nhiêu", "", "   ", "line CA01 hôm qua", "máy hôm qua", "?" * 50):
        r = km(q, fac="DJVN")
        check("4 %r khong hoi ten_nhieu_loai" % q, not r.get("hoi") or r["hoi"][0] != "ten_nhieu_loai")
    check("4 rac dau vao ten_tran_trung_may", tt.ten_tran_trung_may(123, "DJVN1", DM_DJ) == {}
          and tt.ten_tran_trung_may("fusing", None, DM_DJ) == {} and tt.ten_tran_trung_may("fusing", 5, DM_DJ) == {}
          and tt.ten_tran_trung_may("fusing", "DJVN1", [None, "x", 3]) == {}
          and tt.ten_tran_trung_may("fusing", "DJVN1", {"a": 1}) == {}
          and tt.ten_tran_trung_may("fusing", "ZZ", DM_DJ) == {})
    import time
    t0 = time.process_time()
    q = ("công đoạn " + "x" * 50 + " ") * 400 + "fusing"
    km(q)
    check("4 cau 20k ky tu < 3 s (%.2f)" % (time.process_time() - t0), time.process_time() - t0 < 3)
    # danh muc 5000 may
    big = [row("DJVN1", "M-%d" % i, "Fusing %d" % i) for i in range(5000)]
    t0 = time.process_time()
    r = tt.ten_tran_trung_may("fusing hôm qua", "DJVN1", big)
    n = len((r.get("hoi") or []))
    check("4 danh muc 5000 may: nhanh (%.2f)" % (time.process_time() - t0), time.process_time() - t0 < 3)
    ghi("4 lua chon hoi lai khong bung (%d)" % n, n <= 25)


def phan_5_may_bao_nhieu():
    for q, mong in [("mấy main box lỗi hôm qua", True), ("hôm qua có mấy main box", True),
                    ("máy main box lỗi", False), ("mấy máy main box", False), ("MẤY main box", True),
                    ("may main box hom qua", False)]:
        r = tgm.tim_ten_goi(q, "TMS")
        check("5 %r mo_ho>=2 = %s (%d)" % (q, mong, len(r["mo_ho"])), (len(r["mo_ho"]) >= 2) == mong
              or (not mong and not r["filters"].get("materialCode")))
    check("5 chi_la_may_bao_nhieu rac", tgm._chi_la_may_bao_nhieu(None) is False and
          tgm._chi_la_may_bao_nhieu(5) is False and tgm._chi_la_may_bao_nhieu("") is False)


def phan_6_h74():
    for q in ("Line CA01 và line CA01 tháng 8", "line CA01 và ca01", "Line CA01 tháng 8, năm 2026", "line CA01 và Line"):
        p, notes, kq = plan_cuoi(q, line="CA01")
        check("6 %r khong ghi chu H74 (%s)" % (q, notes), "chưa tách" not in notes)
    for q, ms in [("Line CA01 với RA01", ("CA01", "RA01")), ("CA01 & RA01", ("CA01", "RA01")),
                  ("CA01 + RA01", ("CA01", "RA01")), ("CA01 và/hoặc RA01", ("CA01", "RA01")),
                  ("CA01, RA01 và BA01", ("CA01", "RA01", "BA01")), ("CA01 vs. RA01", ("CA01", "RA01")),
                  ("CA01 hay RA01", ("CA01", "RA01")), ("CA01 cùng RA01", ("CA01", "RA01")),
                  ("CA01、RA01", ("CA01", "RA01")), ("CA01 와 RA01", ("CA01", "RA01")),
                  ("CA01 ; RA01", ("CA01", "RA01")), ("ca01\nra01", ("CA01", "RA01"))]:
        p, notes, kq = plan_cuoi(q, line="CA01")
        ok = "chưa tách" in notes and all(m in notes for m in ms) and not p.get("lineCode") and not p.get("lineCodes")
        check("6 %r kich hoat H74 (%s | %s)" % (q, p.get("lineCode"), notes[:90]), ok)
        if ok:
            vi = data_notes.warnings(True, False)
            check("6 %r note dau tien (%s)" % (q, vi[:1]), vi and vi[0].startswith("ℹ️ Đây là số") and ms[0] in vi[0])
    # nha may DJVN: ten nha may trong note phai la DJVN1, khong FAC01
    data_notes.begin()
    kq = tt.phan_loai_ma_go("line GL01 hoặc DA01", "DJVN1", T.CM_DJ)
    ma_go = {c["ma"]: c["khoa"] for c in kq["chon"]}
    args = {"from": "2026-08-01", "to": "2026-08-31", "factory": "DJVN", "line": "GL01"}
    req = {"_tool_plan": {"entity": "production", "tool": "san_luong", "args": args}, "context": {"factoryCode": "DJVN"},
           "user_input": "line GL01 hoặc DA01", "original_input": "line GL01 hoặc DA01", "_ten_goi_bo": {},
           "_ma_go": ma_go}
    T.P._semantic_phase(req)
    vi = data_notes.warnings(True, False)
    check("6 DJVN note noi DJVN1 (%s)" % vi[:1], vi and "DJVN1" in vi[0] and "FAC01" not in vi[0])
    # thu tu: note H74 dung dau du co warnings khac them SAU khi mark
    data_notes.mark_truncated("/x", 5, 100)
    data_notes.mark_origin("warehouse", "2026-08-01")
    data_notes.mark_note("khac", "other")
    vi = data_notes.warnings(True, False)
    check("6 H74 van dong dau voi nhieu canh bao (%s)" % [x[:25] for x in vi], vi[0].startswith("ℹ️ Đây là số"))
    # mark_note dau=True goi hai lan -> khong lap
    data_notes.begin()
    data_notes.mark_note("a", "b", None, dau=True)
    data_notes.mark_note("a", "b", None, dau=True)
    check("6 mark_note dau khong lap (%s)" % data_notes.warnings(True, False), len(data_notes.warnings(True, False)) == 1)
    # begin() moi -> note dau cu bi xoa (khong ro ri sang cau sau)
    data_notes.begin()
    check("6 begin() xoa notes_dau", data_notes.warnings(True, False) == [])


def phan_7_blocks():
    from app import response_blocks as rb
    # nhu app.py: _dn (gom H74) duoc ghep len dau SAU note thoi gian mac dinh
    data_notes.begin()
    plan_cuoi("CA01 hoặc RA01 tháng 8", line="CA01")
    dn = data_notes.warnings(True, False)
    td = "ℹ️ Câu hỏi không nêu mốc thời gian nên mình lấy tháng này (2026-10-01 → 2026-10-19)."
    text = ("\n".join(dn) + "\n\n" + td + "\n\n" + "Sản lượng 100.")
    bl = rb.build_blocks({"chat_text": text, "time_defaulted": {"from": "2026-10-01", "to": "2026-10-19"},
                          "planner_result": {"data": [{"a": 1}]}, "decision": {}}, "vi")
    first = bl[0]
    check("7 khoi dau noi 'Đây là số toàn' (%s)" % str(first)[:120], "Đây là số toàn" in str(first.get("message") or first))
    ghi("7 khoi time_defaulted khong nuot nham ghi chu H74 (code=%s)" % first.get("code"),
          first.get("code") != "time_defaulted" or "Đây là số toàn" not in first.get("message", ""))


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    goc = (tt.nap_danh_muc_ma, tt.nap_danh_muc_may, appmod._nha_may_co_quyen, sf._FACTORY_CACHE)
    tt.nap_danh_muc_ma, tt.nap_danh_muc_may = Kho.nap_ma, Kho.nap_may
    appmod._nha_may_co_quyen = Kho.co_quyen
    sf._FACTORY_CACHE = {"FAC01", "DJVN1"}
    try:
        for ph in (phan_1_hoi_thua, phan_2_quyen_nha_may, phan_3_opts_chon_lai, phan_4_khong_doi_cau_khong_ten,
                   phan_5_may_bao_nhieu, phan_6_h74, phan_7_blocks):
            try:
                ph()
            except Exception as e:  # noqa: BLE001
                import traceback
                traceback.print_exc()
                check("%s nem loi %s: %s" % (ph.__name__, type(e).__name__, e), False)
    finally:
        tt.nap_danh_muc_ma, tt.nap_danh_muc_may, appmod._nha_may_co_quyen, sf._FACTORY_CACHE = goc
    print("%s — %d loi / %d ca" % ("DAT" if not T.fails else "HONG", T.fails, T.total))
    sys.exit(1 if T.fails else 0)
