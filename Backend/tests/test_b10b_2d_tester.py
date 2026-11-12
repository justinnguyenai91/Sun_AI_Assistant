# -*- coding: utf-8 -*-
"""B10b-2d tester (S3) — ca pha nhanh "cong kho hong o cau truy vet -> cau co dinh, 0 LLM, khong so".
Luoi: 16 kieu hong (kho tat, moi kieu ngoai le khi doc kho, snapshot hong / la, ket qua la nhieu dang) x 2 chieu
(nguoc nhan SP, xuoi lo) x 3 ngon ngu; locale la / rac cho ghi_chu_kho_hong; cong hong do CAU HOI giu duong cu;
kho tot sau lan hong van ra bang; dot bien (bo nhanh / bot ly do) tren module dang chay.
Dung khung TestClient / kho gia cua tests/test_truy_vet_chat.py (nhu test_b10b_2d). 0 Groq / MES / sun_dw / Redis / DB.
Chay: python tests/test_b10b_2d_tester.py (tu Backend)."""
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

ask, text_of, src, Kho, Dem, dw_reader, tvs = (G["ask"], G["text_of"], G["src"], G["Kho"], G["Dem"], G["dw_reader"],
                                               G["tvs"])
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:200])


CAU = {
    ("nguoc", "vi"): "truy vết nhãn SP1", ("nguoc", "en"): "please trace label SP1 back to the supplier",
    ("nguoc", "ko"): "trace label SP1 이 라벨 추적",
    ("xuoi", "vi"): "lô L1 đã dùng cho sản phẩm nào", ("xuoi", "en"): "lot L1 used in which product labels",
}
# GHI NHAN (co san, ngoai B10b-2d): cau xuoi tieng Han ("lot L1 은 어떤 제품에 사용됐나요", "로트 L1 이 사용된 제품 추적") khong vao
# nhanh truy vet (router tra loi bang cu); "which products used lot L1" locale en -> app doan ngon ngu la vi tu cau.


class LoiKetNoi(OSError):
    pass


def _raise(e):
    async def f(*a, **k):
        raise e
    return f


def _tra(v):
    async def f(*a, **k):
        return v
    return f


# (ten, cach gay hong): moi cach la (thuoc tinh dw_reader, ham thay) hoac "kho_tat"
HONG = [
    ("kho tat", "kho_tat"),
    ("doc: DwUnavailable", ("truy_vet", _raise(dw_reader.DwUnavailable("x")))),
    ("doc: OSError ket noi", ("truy_vet", _raise(LoiKetNoi("refused")))),
    ("doc: TimeoutError", ("truy_vet", _raise(TimeoutError("t")))),
    ("doc: ValueError", ("truy_vet", _raise(ValueError("v")))),
    ("doc: RuntimeError", ("truy_vet", _raise(RuntimeError("r")))),
    ("doc: KeyError", ("truy_vet", _raise(KeyError("k")))),
    ("doc: ZeroDivisionError", ("truy_vet", _raise(ZeroDivisionError()))),
    ("snapshot: DwUnavailable", ("snapshot_date", _raise(dw_reader.DwUnavailable("s")))),
    ("snapshot: OSError", ("snapshot_date", _raise(OSError("s")))),
    ("ket qua: None", ("truy_vet", _tra(None))),
    ("ket qua: dict rong", ("truy_vet", _tra({}))),
    ("ket qua: trang_thai None", ("truy_vet", _tra({"trang_thai": None}))),
    ("ket qua: trang_thai 'OK' hoa", ("truy_vet", _tra({"trang_thai": "OK"}))),
    ("ket qua: chuoi", ("truy_vet", _tra("ok"))),
    ("ket qua: so", ("truy_vet", _tra(5))),
]


def hoi(chieu, loc, cach):
    q = CAU[(chieu, loc)]
    if cach == "kho_tat":
        os.environ["DW_READ_ENABLED"] = "0"
        try:
            return ask(q, locale=loc)
        finally:
            os.environ["DW_READ_ENABLED"] = "true"
    ten, f = cach
    sav = getattr(dw_reader, ten)
    setattr(dw_reader, ten, f)
    try:
        return ask(q, locale=loc)
    finally:
        setattr(dw_reader, ten, sav)


def luoi(tag_them=""):
    for ten, cach in HONG:
        for chieu, loc in sorted(CAU):
            code, body = hoi(chieu, loc, cach)
            t = text_of(body)
            nh = "%s%s %s %s" % (tag_them, ten, chieu, loc)
            check("%s: 200 + cau co dinh dung ngon ngu" % nh, code == 200 and t == tvs.ghi_chu_kho_hong(loc), (code, t[:90]))
            check("%s: 0 LLM" % nh, Dem.groq == 0 and Dem.route == 0 and Dem.parse == 0 and Dem.analysis == 0,
                  (Dem.groq, Dem.route, Dem.parse, Dem.analysis))
            check("%s: khong so, khong bang" % nh, not re.search(r"\d", t)
                  and (body.get("planner_result") or {}).get("count") == 0, t[:60])


try:
    G["install"]()
    # E158: lop phieu bo sung cho cac cau cua rieng bo nay ma bang phieu cua khung truy_vet_chat chua co
    # (nguoc en/ko + xuoi vi/en): phat phieu dung dang prod, cau con lai giu nguyen duong khung.
    import _fake_selector as _fs2d
    import _phieu as _ph2d

    def _phieu_2d(q):
        if q in (CAU[("nguoc", "en")], CAU[("nguoc", "ko")]):
            return _ph2d.phieu("truy_vet", doi_tuong=[{"loai": "nhan", "nguyen_van": "SP1"}])
        if q in (CAU[("xuoi", "vi")], CAU[("xuoi", "en")]):
            return _ph2d.phieu("truy_vet", doi_tuong=[{"loai": "lo", "nguyen_van": "L1"}],
                               pham_vi=[{"khoa": "huong_truy_vet", "gia_tri": "xuoi",
                                         "nguyen_van": "đã dùng" if q == CAU[("xuoi", "vi")] else "used in"}])
        return None

    _fs2d.install(_phieu_2d)
    # ---- 1. ghi_chu_kho_hong: locale la / rac -> mot trong 3 cau, khong vo, khong so
    t3 = {l: tvs.ghi_chu_kho_hong(l) for l in ("vi", "en", "ko")}
    for loc, ky in (("vi-VN", "vi"), ("VI", "vi"), ("en-US", "en"), ("EN", "en"), ("ko-KR", "ko"), ("KO", "ko"),
                    (None, "vi"), ("", "vi"), ("fr", "en"), ("zh-CN", "en"), (0, "vi"), (1, "vi"), (True, "vi"),
                    (False, "en"), ([], "vi"), ({}, "vi")):
        # BAI56 v4 + C24L (S1 chot 21/10, docs/phien/S3-viec.md): khong phai chuoi -> vi; bool True=vi, False=en
        # (truoc do ghi_chu_kho_hong tu ep: 1/True -> en, False -> vi)
        try:
            r = tvs.ghi_chu_kho_hong(loc)
        except Exception as ex:  # noqa: BLE001
            r = "EXC:" + type(ex).__name__
        check("1 ghi_chu_kho_hong(%r) -> %s" % (loc, ky), r == t3[ky], r)
    for l, t in t3.items():
        check("1 %s: khong chu so" % l, not re.search(r"\d", t), t)
        check("1 %s: noi ro khong doan" % l, any(w in t for w in ("không đoán", "not guess", "추측하지")), t)
    # ---- 2. luoi hong x chieu x ngon ngu
    luoi()
    # ---- 3. cong hong do CAU HOI: giu duong cu (khong dung cau kho hong)
    for tag, kw in (("khong token", {"tok": None}), ("routing test", {"factory": "FAC01_TEST"})):
        code, body = ask(CAU[("nguoc", "vi")], **kw)
        check("3 %s: khong dung cau kho hong" % tag, text_of(body) != tvs.ghi_chu_kho_hong("vi"), text_of(body)[:80])
    # ---- 4. kho tot sau mot lan hong: van ra bang that (khong ket trang thai)
    hoi("nguoc", "vi", HONG[1][1])
    code, body = ask(CAU[("nguoc", "vi")])
    check("4 kho tot sau lan hong: bang du lieu, nguon truy_vet", src(body) == "truy_vet"
          and (body.get("planner_result") or {}).get("count"), (src(body), text_of(body)[:60]))
    # ---- 5. dot bien tren module dang chay
    goc = tvs.LY_DO_KHO_HONG
    for ten, moi in (("bo nhanh (tap rong)", frozenset()), ("bot ket_qua_la", goc - {"ket_qua_la"}),
                     ("bot kho_tat", goc - {"kho_tat"})):
        f0, n0 = fails, total
        tvs.LY_DO_KHO_HONG = moi
        try:
            sav = sys.stdout
            sys.stdout = io.StringIO()
            try:
                luoi("[dot bien] ")
            finally:
                sys.stdout = sav
        finally:
            tvs.LY_DO_KHO_HONG = goc
        do = fails - f0
        fails, total = f0, n0
        check("5 dot bien '%s' phai lam test do" % ten, do > 0, do)
finally:
    G["restore"]()

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
