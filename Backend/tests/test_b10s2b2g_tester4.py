# -*- coding: utf-8 -*-
"""B10s2b2g vong 4 — tester4: ca bien them cho luat "thuc the co san thang" (0 Groq / MES / sun_dw).
Dung ha tang gia cua test_b10s2b2g_luot_quet.py / test_b10s2b2g_tester.py.
Chay:  python tests/test_b10s2b2g_tester4.py   (tu thu muc Backend).
"""
import json
import os
import sys
import unicodedata as ud

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_b10s2b2g_luot_quet as G  # noqa: E402
import test_b10s2b2g_tester as T  # noqa: E402

check, ask, nguon, text = G.check, G.ask, G.nguon, G.text
dr = G.dr
CHAT = G.CHAT


def main():
    G.install()
    try:
        # 1. cau loi co dau: HOA, NFD, dau cach thua, dau cau, ngay ranh gioi 31/12 - 01/01
        loi = ["LỖI QUÉT TEM THÁNG 9 BAO NHIÊU", "Lỗi   quét   tem tháng 9", "lỗi quét tem tháng 9???",
               "quét tem bị lỗi ngày 31/12", "tỷ lệ lỗi quét tem 01/01", "lỗi quét tem năm 2025 bao nhiêu",
               ud.normalize("NFD", "lỗi quét tem tháng 9 bao nhiêu")]
        for cau in loi:
            ent = dr.get_registry().canonical_entity(cau, fallback=None)
            for flag in (None, "1"):
                code, body = ask(cau, flag=flag, sel=CHAT)
                ok = code == 200 and (ent is None or T._ngoai_nhanh_kho(body))
                check("t4 loi %r ent=%s co=%s (%s)" % (cau[:40], ent, flag, nguon(body)), ok)
                check("t4 loi %r 0 Groq" % cau[:40], G.Gia.groq_calls == 0)
        # 2. luot quet theo PO / lenh san xuat: thuc the production thang. Neu di API san luong thi KHONG duoc
        #    goi so san luong la "luot quet" (tren du lieu gia: chi kiem khong 500, khong cau co dinh kho)
        for cau in ("lượt quét tháng 9 theo PO", "số lượt quét tháng 9 theo lệnh sản xuất"):
            for flag in (None, "1"):
                code, body = ask(cau, flag=flag, sel=G.SAN_LUONG)
                check("t4 PO %r co=%s: khong 500 (%s)" % (cau, flag, code), code == 200)
                check("t4 PO %r co=%s: ra ngoai nhanh kho (%s)" % (cau, flag, nguon(body)), T._ngoai_nhanh_kho(body))
        # 3. thuc the thang ca khi bo chon la tool du lieu khac / ke hoach hong
        for cau in ("quét tem lỗi bao nhiêu lần tháng 9", "OEE và lượt quét tháng 9"):
            for sel in (G.SAN_LUONG, {"kind": "hong"}, {"kind": "data"}, {"kind": "data", "tool": 5}):
                code, body = ask(cau, flag="1", sel=sel)
                check("t4 %r sel=%s: khong 500, ngoai nhanh kho (%s)" % (cau, str(sel)[:30], code),
                      code == 200 and T._ngoai_nhanh_kho(body))
        # 4. khong thuc the: luot quet van vao nhanh, ca khi co nhieu tu "theo"
        for cau in ("lượt quét tháng 9 theo model", "lượt quét theo ca tháng 9", "lượt quét theo nhân viên tháng 9",
                    "số lượt quét ngày 31/12", "số lượt quét ngày 01/01"):
            code, body = ask(cau, flag=None, sel=CHAT)
            check("t4 khong thuc the %r co tat: khong 500 (%s)" % (cau, nguon(body)), code == 200)
        # 5. nha may la / thieu, cau loi
        for fac in ("XYZ", None):
            code, body = ask("lỗi quét tem tháng 9 bao nhiêu", flag="1", sel=CHAT, factory=fac)
            check("t4 loi nha may %r: khong 500 (%s)" % (fac, code), code == 200)
        # (canonical_entity nem loi: semantic_resolver cung goi -> 500 o ngoai diff, khong kiem)
    finally:
        G.restore()
        G.co(None)
    n_sai = G.fails
    print("%d/%d ca dung" % (G.total - n_sai, G.total))
    sys.exit(1 if n_sai else 0)


if __name__ == "__main__":
    main()
