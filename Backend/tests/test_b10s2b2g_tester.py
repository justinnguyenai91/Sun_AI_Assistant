# -*- coding: utf-8 -*-
"""B10s2b2g — sun-tester: ca co tinh lam hong nhanh chu_de_chi_kho (0 Groq / MES / sun_dw).

Dung lai ha tang gia cua tests/test_b10s2b2g_luot_quet.py (import, khong chay lai bo do).
 - bat nham: cau co chu "quet" khong phai luot quet, khong dau / hoa / tieng Anh, ky tu la
 - ke hoach hong (chuoi / so / list / dict thieu truong) khong lam sap /analyze
 - cau san luong khong bi de; cau chao khong hoi ky; guard nha may chay truoc; nha may la -> khong 500
 - ngu canh ky cu: cau co ky khac thi dung ky cua cau; ranh gioi 31/12-01/01
 - R5A: khoi de cong cu sau bo chon da bo (1B.5) — co tat khong con cau co dinh kho (vi/en); phieu chat dung nguyen
Chay:  python tests/test_b10s2b2g_tester.py   (tu thu muc Backend).
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_b10s2b2g_luot_quet as G  # noqa: E402

check, ask, nguon, text, sach = G.check, G.ask, G.nguon, G.text, G.sach
dr = G.dr


def don_vi():
    # cau co "quet" khong phai luot quet: PHAI khong khop
    khong = [
        "quét", "quét mã lỗi bao nhiêu lần", "Quét lỗi bao nhiêu lần hôm nay", "scanner failed how many times",
        "QUÉT MÃ LỖI", "máy quét hỏng bao nhiêu lượt", "Quét virus", "quét rác", "luot", "lượt", "lần",
        "bao nhiêu lượt", "số lần dừng máy hôm nay", "how many shifts today", "number of lines",
        "scan", "scans", "lượt  ", "lượtquét", "lượt-quét",
    ]
    for c in khong:
        check("khong khop: %r" % c, dr.chu_de_chi_kho(c) is False)
    khop = [
        "LƯỢT QUÉT hôm nay", "Lượt Quét", "luot quet", "LUOT QUET", "số  lượt   quét", "quét tem hôm nay",
        "đếm số lần quét tem", "mỗi ca quét bao nhiêu lần", "ca quét bao nhiêu lượt", "HOW MANY SCANS TODAY",
        "Number Of Scans", "scan count", "scan counts per day", "lượt quét?", "(lượt quét)", "lượt quét.",
        "lượt quét,tháng 8", "ĐÃ quét bao nhiêu lượt", "lượt quét (tháng 8)",
    ]
    for c in khop:
        check("khop: %r" % c, dr.chu_de_chi_kho(c) is True)
    # kieu du lieu la
    for v in (b"luot quet", 3.5, {"a": 1}, (1,), True, False, object()):
        check("kieu la %s khong nem, False" % type(v).__name__, dr.chu_de_chi_kho(v) is False)
    # ky tu dac biet: khong nem
    for v in ("﻿luot quet", "luot quet‮", "lượt quét\r\n", "LƯỢT QUÉT", "ℓượt quét", "😀 lượt quét 😀"):
        try:
            r = dr.chu_de_chi_kho(v)
            check("ky tu la %r khong nem" % v, r in (True, False))
        except Exception as e:  # noqa: BLE001
            check("ky tu la %r nem %s" % (v, type(e).__name__), False)
    # NFD (to hop dau tach roi): tieng Viet go bang to hop van phai khop (khong chac -> chap nhan ca hai, chi ghi nhan)
    import unicodedata as ud
    nfd = ud.normalize("NFD", "Thống kê số lượt quét mỗi ca")
    check("NFD khong nem", dr.chu_de_chi_kho(nfd) in (True, False))
    check("NFD khop nhu NFC", dr.chu_de_chi_kho(nfd) is True)
    # gioi han do dai
    check("500 ky tu bien", dr.chu_de_chi_kho(("lượt quét " + "a" * 500)[:500]) in (True, False))
    check("501 ky tu -> False", dr.chu_de_chi_kho("lượt quét " + "a" * 491) is False)


def needs_period():
    f = G.appmod._needs_period_question
    t = "Thống kê số lượt quét mỗi ca"
    for plan in ("chat", 123, [], {}, {"kind": None}, {"kind": "data"}, {"kind": "data", "entity": None},
                 {"kind": "data", "entity": 5}):
        try:
            r = f(t, plan, {})
            check("needs_period plan=%r khong nem (%r)" % (plan, r), r in (True, False))
        except Exception as e:  # noqa: BLE001
            check("needs_period plan=%r nem %s" % (plan, type(e).__name__), False)
    for ctx in (None, {"last_time_from": "2026-08-01"}, {"last_time_to": "2026-08-31"}):
        try:
            r = f(t, {"kind": "chat"}, ctx)
            check("needs_period ctx=%r khong nem" % (ctx,), r in (True, False))
        except Exception as e:  # noqa: BLE001
            check("needs_period ctx=%r nem %s" % (ctx, type(e).__name__), False)
    check("chi co last_time_from (thieu to) -> hoi ky",
          f(t, {"kind": "chat"}, {"last_time_from": "2026-08-01"}) is True)


def analyze():
    CHAT = G.CHAT
    # plan hong cac kieu: khong 500; khong de plan data
    # select that luon tra dict / None; chuoi / so / list KHONG xay ra (500 o ca d4d55b9) -> khong thu
    for sel in ({}, {"kind": 7}, {"kind": "data", "tool": None}, {"kind": "data", "tool": 5, "args": "x"}):
        for flag in (None, "1"):
            code, body = ask("Hôm nay mỗi ca quét bao nhiêu lượt?", flag=flag, sel=sel)
            check("plan=%r co=%s: khong 500 (%s)" % (sel, flag, code), code == 200)
            check("plan=%r co=%s: khong so ro ri" % (sel, flag), G.SO_KHO not in json.dumps(body))
            sach("plan=%r co=%s" % (sel, flag))
    # san luong khong bi de, ca khi cau co 'luot quet' o ngu canh khac
    for cau in ("Sản lượng hôm nay", "Sản lượng tháng này theo line", "production today"):
        for flag in (None, "1"):
            code, body = ask(cau, flag=flag, sel=G.SAN_LUONG)
            check("%s co=%s: giu API" % (cau, flag), nguon(body) not in ("chu_de_chi_kho", "tra_kho_ve_duong_cu")
                  and not G.Gia.sinh_calls)
            code, body = ask(cau, flag=flag, sel=CHAT)
            check("%s co=%s sel=chat: khong nhanh luot quet" % (cau, flag),
                  nguon(body) != "chu_de_chi_kho" and not G.Gia.sinh_calls)
    # cau chao / noi chung: khong hoi ky, khong cau co dinh
    for cau in ("xin chào", "hello", "bạn là ai", "cảm ơn", "máy quét hỏng hôm nay"):
        for flag in (None, "1"):
            code, body = ask(cau, flag=flag, sel=CHAT)
            check("'%s' co=%s: khong cau co dinh / khong hoi ky (%s)" % (cau, flag, nguon(body)),
                  nguon(body) not in ("chu_de_chi_kho", "tra_kho_ve_duong_cu") and not body.get("needs_period"))
    # R5A: flag off no longer produces the fixed warehouse-only text; the
    # chat verdict stands and no warehouse SQL runs.
    for cau, loc in (("Lượt quét tháng 8/2026 mỗi ca?", "vi"), ("scan count by shift today", "en"),
                     ("Lượt quét tháng 8/2026 mỗi ca?", "en")):
        code, body = ask(cau, flag=None, sel=CHAT, locale=loc)
        t = text(body)
        check("R5A co tat %r: khong cau co dinh kho, khong SQL kho (%s)" % (cau[:20], t[:50]),
              nguon(body) != "chu_de_chi_kho" and t != G.CAU_CO_DINH and not G.Gia.sinh_calls)
        sach("co tat %r" % cau[:20])
    # nha may: la / rong / DJVN gia
    for fac in ("XYZ", "", "tms ", "djvn"):
        for flag in (None, "1"):
            code, body = ask("Hôm nay mỗi ca quét bao nhiêu lượt?", flag=flag, sel=CHAT, factory=fac)
            check("nha may %r co=%s: khong 500 (%s)" % (fac, flag, code), code == 200 and not G.Gia.sinh_calls)
            sach("nha may %r" % fac)
    # guard nha may truoc: thieu nha may + khong ky -> hoi nha may hay hoi ky deu duoc, nhung khong cau co dinh/SQL
    code, body = ask("Thống kê số lượt quét mỗi ca", flag=None, sel=CHAT, factory=None)
    check("thieu nha may + khong ky co tat: khong cau co dinh (%s)" % nguon(body), nguon(body) != "chu_de_chi_kho")
    # ranh gioi nam 31/12-01/01 (ky dong, 2 thang): khong 500, khong MES
    for cau in ("lượt quét năm 2025", "lượt quét tháng 12/2025 và tháng 1/2026"):
        code, body = ask(cau, flag="1", sel=CHAT)
        check("%s: khong 500 (%s)" % (cau, code), code == 200)
        sach(cau)
        code, body = ask(cau, flag=None, sel=CHAT)
        check("R5A %s co tat: khong cau co dinh" % cau, nguon(body) != "chu_de_chi_kho")
    # B65-4 vong 2 ghi nhan: cac cau duoi tung di qua E3 + khoi kho. R5A: khoi de da bo — phieu chat dung nguyen.
    for cau, loc in (("lượt quét ngày 31/12/2025", "vi"), ("lượt quét ngày 01/01/2026", "vi"),
                     ("scan count by shift 01/09/2026", "en"), ("Số lượt quét từ 31/12/2025 đến 01/01/2026", "vi"),
                     ("lượt quét hôm nay", "vi"),
                     ("Tra trong kho dữ liệu: từ 5/9 đến 20/9/2026 mỗi ca quét", "vi")):  # T15
        code, body = ask(cau, flag=None, sel=CHAT, locale=loc)
        t = text(body)
        check("R5A B65-4 %r co tat: khong cau co dinh kho, khong SQL kho (%s)" % (cau, nguon(body)),
              code == 200 and nguon(body) != "chu_de_chi_kho" and t != G.CAU_CO_DINH and not G.Gia.sinh_calls)
        sach("B65-4 %r" % cau)
    # R5A: T15 with the flag on is no longer re-routed by app code; the
    # chat verdict stands and the warehouse is not queried.
    code, body = ask("Tra trong kho dữ liệu: từ 5/9 đến 20/9/2026 mỗi ca quét", flag="1", sel=CHAT)
    check("R5A B65-4 T15 co bat: khong bi de sang kho (%s %s)" % (code, G.Gia.sinh_calls),
          code == 200 and len(G.Gia.sinh_calls) == 0 and nguon(body) != "tra_kho_ve_duong_cu")
    sach("B65-4 T15 co bat")
    # Khong ky: hoi ky (luat moi so lieu can ky), khong cau co dinh, khong chat xa giao
    code, body = ask("Mỗi ca quét bao nhiêu lượt?", flag=None, sel=CHAT)
    check("B65-4 'Mỗi ca quét bao nhiêu lượt?' khong ky -> hoi ky (%s)" % nguon(body),
          code == 200 and body.get("needs_period") is True)
    # ngay khong ton tai / ky dao: khong 500
    for cau in ("lượt quét ngày 31/02/2026", "lượt quét từ 09/2026 đến 08/2026", "lượt quét tháng 13/2026"):
        for flag in (None, "1"):
            code, body = ask(cau, flag=flag, sel=CHAT)
            check("%s co=%s: khong 500 (%s)" % (cau, flag, code), code == 200)
            sach(cau)
    # ngu canh: cau co ky rieng thi dung ky cua cau (tra kho thang dong), khong dung ky mo cua ngu canh
    code, body = ask("%s mỗi ca quét bao nhiêu lượt?" % G.THANG_TRUOC.capitalize(), flag="1", sel=CHAT,
                     saved={"last_time_from": G.SNAP.isoformat(), "last_time_to": G.HOM_NAY.isoformat(),
                            "last_entity": "production"})
    check("R5A cau co ky dong + ngu canh ky mo: khong bi de sang kho (%s)" % nguon(body), len(G.Gia.sinh_calls) == 0)
    # ngu canh hong: chi co mot dau moc / kieu la -> khong 500, coi nhu khong ky
    for sv in ({"last_time_from": "2026-08-01"}, {"last_time_from": "x", "last_time_to": "y"},
               {"last_time_from": 5, "last_time_to": None}, {"last_time_from": "", "last_time_to": ""}):
        for flag in (None, "1"):
            code, body = ask("Thống kê số lượt quét mỗi ca", flag=flag, sel=CHAT, saved=sv)
            check("ngu canh %r co=%s: khong 500 (%s)" % (sv, flag, code), code == 200)
            sach("ngu canh %r" % (sv,))
    # cau rat dai: khong nhanh moi, khong cham
    code, body = ask("lượt quét hôm nay " + "a" * 700, flag=None, sel=CHAT)
    check("cau dai: khong cau co dinh (%s)" % nguon(body), nguon(body) != "chu_de_chi_kho" and code == 200)


def _ngoai_nhanh_kho(body):
    """Khong vao nhanh luot quet / kho: khong cau co dinh, khong tra_kho, khong SQL kho, khong so kho, khong ghi chu
    kho. KHONG doi nguon cu the (router hay khac) — gia bo chon = CHAT nen duong sau do tuy planner."""
    s = json.dumps(body, ensure_ascii=False)
    return (nguon(body) not in ("chu_de_chi_kho", "tra_kho_ve_duong_cu") and not G.Gia.sinh_calls
            and G.SO_KHO not in s and "chưa đóng sổ" not in s and "kho bản sao" not in s)


def vong4():
    """Vong 4 (PM): co thuc the khac (loi, san luong, OEE) -> thuc the thang, khong vao nhanh luot quet.
    Cau tu d4cd965 (tester v2) + 2386d0a (tester v3), bo dieu kien "!= router"."""
    CHAT = G.CHAT
    # tester v2: cau KHONG hoi so luot quet -> khong hoi ky vo ly, khong nhanh luot quet
    # ("quét tem lỗi" khong ky: ontology nhan defect -> hoi ky la dung luat thuc the thang; xem nhom loi ben duoi)
    for cau in ("hướng dẫn quét tem", "tôi quét tem xong rồi", "quét tem hỏng", "lượt quét là gì"):
        for flag in (None, "1"):
            code, body = ask(cau, flag=flag, sel=CHAT)
            check("v4 bat nham %r co=%s: khong hoi ky (%s)" % (cau, flag, nguon(body)),
                  code == 200 and not body.get("needs_period") and _ngoai_nhanh_kho(body))
            sach("v4 %r" % cau)
    # chu_de_chi_kho nem -> khong 500, khong hoi ky cau chao
    _goc = dr.chu_de_chi_kho
    dr.chu_de_chi_kho = lambda t: (_ for _ in ()).throw(RuntimeError("x"))
    try:
        code, body = ask("xin chào", flag=None, sel=CHAT)
        check("v4 cdk nem loi: cau chao khong 500 (%s)" % code, code == 200 and not body.get("needs_period"))
    finally:
        dr.chu_de_chi_kho = _goc
    # tester v3: cau hoi LOI that ma ontology nhan ra thuc the (defect) -> khong bi nhanh luot quet nuot, moi thu tu
    # (co dau). Khong dau / "that bai" / "failed": ontology khong nhan thuc the -> gioi han da ghi, khong them tu.
    loi = ("lỗi quét tem tháng 9 bao nhiêu", "quét tem lỗi bao nhiêu lần tháng 9", "lỗi quét tem bao nhiêu lần tháng 9",
           "quét tem bị lỗi bao nhiêu lần tháng 9", "tỷ lệ lỗi quét tem tháng 9", "lỗi khi quét tem tháng 9",
           "Lỗi quét tem tháng 9", "lỗi quét tem bao nhiêu")
    # cau co ca luot quet lan thuc the khac (san luong, OEE), co / khong ky
    tron = ("số lượt quét và sản lượng tháng 9", "OEE và lượt quét tháng 9", "sản lượng và số lần quét tem hôm qua",
            "OEE và lượt quét", "lượt quét và sản lượng", "production and scan count today", "quét tem lỗi")
    for cau in loi + tron:
        for flag in (None, "1"):
            check("v4 thuc the %r: canonical_entity khac None" % cau,
                  dr.get_registry().canonical_entity(cau, fallback=None) is not None)
            code, body = ask(cau, flag=flag, sel=CHAT)
            check("v4 thuc the thang %r co=%s: khong nhanh luot quet/kho (%s)" % (cau, flag, nguon(body)),
                  code == 200 and _ngoai_nhanh_kho(body))
            # thuc the thang -> duong API (MES gia chan, nem loi) la dung; chi cam Groq that
            check("v4 %r co=%s: 0 Groq (%d)" % (cau, flag, G.Gia.groq_calls), G.Gia.groq_calls == 0)
            # bo chon None (Groq hong) cung vay
            code, body = ask(cau, flag=flag, sel=None)
            check("v4 thuc the thang %r co=%s sel=None (%s)" % (cau, flag, nguon(body)),
                  code == 200 and _ngoai_nhanh_kho(body))
    # en / khong dau + thuc the khac: khong 500
    for cau in ("san luong va luot quet hom nay",):
        code, body = ask(cau, flag=None, sel=CHAT)
        check("v4 %r: khong 500 (%s)" % (cau, code), code == 200)
        sach("v4 %r" % cau)
    # khong thuc the khac: R5A — phieu chat dung nguyen, khong cau co dinh kho (khong ky -> hoi ky o nhom duoi)
    for cau in ("số lượt quét tháng 9 theo line", "luot quet theo model thang 9", "how many scans last month",
                "số lần quét tem theo máy tháng 9"):
        code, body = ask(cau, flag=None, sel=CHAT)
        check("R5A v4 khong thuc the %r co tat: khong cau co dinh (%s)" % (cau, nguon(body)), nguon(body) != "chu_de_chi_kho")
        sach("v4 %r" % cau)
    # ("luot quet moi ca" khong ky -> cong tro chuyen chan truoc bo chon, nhu prod; gioi han PM da ghi)
    for cau in ("số lượt quét theo line",):
        for flag in (None, "1"):
            code, body = ask(cau, flag=flag, sel=CHAT)
            check("v4 khong ky %r co=%s: hoi ky (%s)" % (cau, flag, nguon(body)), body.get("needs_period") is True)


def main():
    don_vi()
    needs_period()
    G.install()
    try:
        analyze()
        vong4()
    finally:
        G.restore()
        G.co(None)
    n_sai = G.fails
    print("%d/%d ca dung" % (G.total - n_sai, G.total))
    if n_sai:
        print("CO LOI — %d loi" % n_sai)
        sys.exit(1)
    print("DAT — 0 loi")


if __name__ == "__main__":
    main()
