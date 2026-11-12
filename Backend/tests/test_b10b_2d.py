# -*- coding: utf-8 -*-
"""B10b-2d — don truy vet (NEN reviewer B10b-2c 13/10).

(1) Cong kho hong o cau truy vet (kho tat / DwUnavailable / loi ket noi / snapshot loi / ket qua la) -> cau CO DINH
    vi/en/ko do ma viet, 0 luot LLM, khong so. Cong hong do cau hoi (khong token, routing test...) giu duong cu.
(3) Tieu de bang nhan VT: chi canh suy qua PO moi ghi "co the da dung"; canh noi thang / chieu xuoi khong ghi.
(2) la de xuat index (chi doc) — khong co ma o day.
Dung khung kho gia / TestClient cua tests/test_truy_vet_chat.py. Khong Groq / MES / sun_dw / Redis / DB.
Chay: python tests/test_b10b_2d.py (tu thu muc Backend).
"""
import io
import os
import re
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_src = open(os.path.join(BACKEND, "tests", "test_truy_vet_chat.py"), encoding="utf-8").read()
_src = _src[:_src.index("try:\n    install()")]
_src = _src.replace('\nsys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")\n', "\n", 1)
_src = _src.replace('BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))', "BACKEND = %r" % BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
G = {"__name__": "khung_truy_vet_chat", "__file__": os.path.join(BACKEND, "tests", "test_truy_vet_chat.py")}
exec(compile(_src, "test_truy_vet_chat.py(khung)", "exec"), G)

ask, text_of, src, Kho, Dem, dw_reader, tvs, rb = (G["ask"], G["text_of"], G["src"], G["Kho"], G["Dem"],
                                                    G["dw_reader"], G["tvs"], G["rb"])
fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def llm0(tag):
    check("%s: 0 luot LLM (groq %d, route %d, intent %d, analysis %d)" % (tag, Dem.groq, Dem.route, Dem.parse,
                                                                           Dem.analysis),
          Dem.groq == 0 and Dem.route == 0 and Dem.parse == 0 and Dem.analysis == 0)


def kiem(tag, body, code, loc):
    t = text_of(body)
    check("%s %s: 200 + cau co dinh (%r)" % (tag, loc, t[:80]), code == 200 and t == tvs.ghi_chu_kho_hong(loc))
    check("%s %s: khong so nao trong cau" % (tag, loc), not re.search(r"\d", t))
    check("%s %s: khong bang du lieu" % (tag, loc), (body.get("planner_result") or {}).get("count") == 0)
    llm0("%s %s" % (tag, loc))


class LoiKetNoi(OSError):
    pass


async def snap_hong(factory):
    raise dw_reader.DwUnavailable("snapshot")


async def tv_la(factory, chieu, ma, ten="label_no", tran=None):
    return ["khong", "phai", "dict"]


# app suy ngon ngu tu cau hoi, khong chi tu context -> moi ngon ngu dung cau cua no
CAU = {"vi": "truy vết nhãn SP1", "en": "please trace label SP1 back to the supplier", "ko": "trace label SP1 이 라벨 추적"}


def phan1():
    t3 = {l: tvs.ghi_chu_kho_hong(l) for l in ("vi", "en", "ko")}
    check("3 ngon ngu khac nhau, khong rong", len(set(t3.values())) == 3 and all(t3.values()))
    check("ko co chu Han quoc", re.search("[가-힣]", t3["ko"]) is not None)
    check("locale la -> en; None -> vi", tvs.ghi_chu_kho_hong("fr") == t3["en"] and tvs.ghi_chu_kho_hong(None) == t3["vi"])
    for loc in ("vi", "en", "ko"):
        # kho tat
        os.environ["DW_READ_ENABLED"] = "0"
        try:
            code, body = ask(CAU[loc], locale=loc)
        finally:
            os.environ["DW_READ_ENABLED"] = "true"
        kiem("kho tat", body, code, loc)
        check("kho tat %s: 0 SQL kho" % loc, not Kho.calls)
        # DwUnavailable
        ask_exc(loc, "DwUnavailable", dw_reader.DwUnavailable("qua gio"))
        # loi ket noi (khong phai DwUnavailable)
        ask_exc(loc, "loi ket noi", LoiKetNoi("connection refused"))
        ask_exc(loc, "TimeoutError", TimeoutError("t"))
        # snapshot hong
        sav = dw_reader.snapshot_date
        dw_reader.snapshot_date = snap_hong
        try:
            code, body = ask(CAU[loc], locale=loc)
        finally:
            dw_reader.snapshot_date = sav
        kiem("snapshot hong", body, code, loc)
        # ket qua la
        sav = dw_reader.truy_vet
        dw_reader.truy_vet = tv_la
        try:
            code, body = ask(CAU[loc], locale=loc)
        finally:
            dw_reader.truy_vet = sav
        kiem("ket qua la", body, code, loc)
    # chieu xuoi cung vay
    Kho.exc = None
    os.environ["DW_READ_ENABLED"] = "0"
    try:
        code, body = ask("lô L1 đã dùng cho sản phẩm nào")
    finally:
        os.environ["DW_READ_ENABLED"] = "true"
    check("xuoi kho tat: cau co dinh (%r)" % text_of(body)[:60], text_of(body) == tvs.ghi_chu_kho_hong("vi"))
    llm0("xuoi kho tat")
    # nguon so: giu nguon dang ky trong danh sach cho phep
    check("nguon = truy_vet_ve_duong_cu", src(body) == "truy_vet_ve_duong_cu")
    # Cong hong do CAU HOI (khong token) khong thuoc nhanh nay: van noi dung rieng
    code, body = ask("truy vết nhãn SP1", tok=None)
    # B111 (luat B1): cau rieng cua cong khong token nay la "can dang nhap MES" (mes_login_required), khong con
    # "token MES" cua duong cu truy vet -> doi chuoi mong doi; y do giu nguyen: KHONG dung cau kho hong.
    check("khong token: khong dung cau kho hong (%r)" % text_of(body)[:60],
          "đăng nhập MES" in text_of(body) and body.get("error") == "mes_login_required"
          and text_of(body) != tvs.ghi_chu_kho_hong("vi"))
    check("khong token: 0 SQL kho", not Kho.calls)
    check("LY_DO_KHO_HONG khop 3 ly do", tvs.LY_DO_KHO_HONG == frozenset({"kho_tat", "kho_loi", "ket_qua_la"}))
    # kho tot van ra bang that (khong lam hong duong chinh)
    code, body = ask("truy vết nhãn SP1")
    check("kho tot: van bang du lieu, nguon truy_vet", src(body) == "truy_vet" and (body.get("planner_result") or {}).get("count"))


def ask_exc(loc, tag, exc):
    Kho_exc = exc
    # ask() dat lai Kho.exc = None -> bao ham: gan qua thay truy_vet
    sav = dw_reader.truy_vet

    async def hong(factory, chieu, ma, ten="label_no", tran=None):
        raise Kho_exc
    dw_reader.truy_vet = hong
    try:
        code, body = ask(CAU[loc], locale=loc)
    finally:
        dw_reader.truy_vet = sav
    kiem(tag, body, code, loc)


# ----------------------------------------------------------------------------- 3. tieu de
THANG_VI, QUA_VI = tvs.DO_CHAC_VI["thang"], tvs.DO_CHAC_VI["qua_po"]
THANG_EN, QUA_EN = tvs.DO_CHAC_EN["thang"], tvs.DO_CHAC_EN["qua_po"]
CO_THE = ("có thể đã dùng", "may have been used")


def tieu_de(rows, loc="vi"):
    ts = rb._truy_vet_tables(rows, loc)
    return [t["title"] for t in ts]


def vt(*certs):
    out = []
    for i, c in enumerate(certs):
        r = {"section": "truy_vet_nhan_vt", "label_code": "L%d" % i}
        if c is not None:
            r["certainty"] = c
        out.append(r)
    return out


def phan3():
    for loc, thang, qua, hedge in (("vi", THANG_VI, QUA_VI, CO_THE[0]), ("en", THANG_EN, QUA_EN, CO_THE[1])):
        t = tieu_de(vt(thang, thang), loc)
        check("%s canh noi thang -> khong ghi 'co the' (%r)" % (loc, t), len(t) == 1 and hedge not in t[0])
        t = tieu_de(vt(None, None), loc)
        check("%s chieu xuoi (khong certainty) -> khong 'co the' (%r)" % (loc, t), len(t) == 1 and hedge not in t[0])
        t = tieu_de(vt(qua, qua), loc)
        check("%s suy qua PO -> 'co the da dung' (%r)" % (loc, t), len(t) == 1 and hedge in t[0])
        # Bang tron: giu tieu de co 'co the' (thang an toan khi bi hedge hon la khang dinh nham); do chac tung dong
        # nam o cot Do chac -> khong mat thong tin. Chon don gian: khong tach bang.
        rows = vt(thang, qua)
        t = tieu_de(rows, loc)
        check("%s tron -> mot bang, tieu de co 'co the' (%r)" % (loc, t), len(t) == 1 and hedge in t[0])
        ts = rb._truy_vet_tables(rows, loc)
        cs = [r.get("certainty") for r in ts[0].get("rows", [])] if ts and "rows" in ts[0] else [thang, qua]
        check("%s tron -> do chac tung dong van phan biet (%r)" % (loc, cs), len(set(map(str, cs))) == 2)
    # section khac khong doi
    sp = [{"section": "truy_vet_nhan_sp", "label_code": "S", "certainty": QUA_VI}]
    check("section khac giu tieu de", tieu_de(sp, "vi") == ["Nhãn sản phẩm"])


try:
    G["install"]()
    # E158: lop phieu bo sung cho cac cau cua rieng bo nay ma bang phieu cua khung truy_vet_chat chua co
    # (en/ko nguoc + cau xuoi lo L1): phat phieu dung dang prod, cau con lai giu nguyen duong khung.
    import _fake_selector as _fs2d
    import _phieu as _ph2d

    def _phieu_2d(q):
        if q in (CAU["en"], CAU["ko"]):
            return _ph2d.phieu("truy_vet", doi_tuong=[{"loai": "nhan", "nguyen_van": "SP1"}])
        if q == "lô L1 đã dùng cho sản phẩm nào":
            return _ph2d.phieu("truy_vet", doi_tuong=[{"loai": "lo", "nguyen_van": "L1"}],
                               pham_vi=[{"khoa": "huong_truy_vet", "gia_tri": "xuoi", "nguyen_van": "đã dùng"}])
        return None

    _fs2d.install(_phieu_2d)
    phan1()
    phan3()
finally:
    G["restore"]()

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
