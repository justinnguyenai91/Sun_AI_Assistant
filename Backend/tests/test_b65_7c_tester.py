# -*- coding: utf-8 -*-
"""B65-7c — tester S3: ban sao danh muc PK (dict con, cache loi), ghi chu ngoai danh muc (N tinh tay, ma la, nhieu ngon
ngu, nguon so), nhan loai ten_loai (moi loai x locale). 0 Groq / MES / DB that (kho = mock).
Chay: python tests/test_b65_7c_tester.py (tu Backend)."""
import asyncio
import logging
import os
import re
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_b65_7c as base  # noqa: E402  (nhap khong chay main)

nn, tt, tgm, data_notes, dw_reader = base.nn, base.tt, base.tgm, base.data_notes, base.dw_reader
from app.ai import kiem_so  # noqa: E402

fails = 0
total = 0
VIET = base.VIET


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, str(info)[:400])


def notes(lg="vi"):
    return " | ".join(data_notes.warnings(lg == "vi", False, lang=lg))


def chay(rows, nh, lg="vi"):
    data_notes.begin()
    out = nn.ap_vao_ket_qua(rows, nh)
    return out, notes(lg)


def phan_1():
    goc_kn, goc_time = dw_reader._ket_noi, nn.time
    bo = {"n": 0, "rows": [{"line_code": "CA01", "line_id": 5, "line_state": "RUNNING"},
                           {"line_code": "RA01", "line_id": 6, "line_state": "STOP"}]}
    dw_reader._ket_noi = lambda: base.FakeCtx(bo)
    t = {"v": 1000.0}
    nn.time = types.SimpleNamespace(monotonic=lambda: t["v"])
    nn._PK_CACHE.clear()
    try:
        a = asyncio.run(nn.nap_danh_muc_line_pk("TMS"))
        a.pop()
        a[0]["line_code"] = "HONG"
        a[0]["them"] = 1
        b = asyncio.run(nn.nap_danh_muc_line_pk("TMS"))
        check("1a pop + doi khoa dict con lan dau -> cache nguyen", bo["n"] == 1 and len(b) == 2 and b[0] == {
            "line_code": "CA01", "line_id": 5, "line_state": "RUNNING"}, str(b))
        b[1].clear()
        b.reverse()
        c = asyncio.run(nn.nap_danh_muc_line_pk("TMS"))
        check("1b clear dict con + reverse tren ban cache-trung -> lan sau nguyen", c[1]["line_id"] == 6 and c[0]["line_id"] == 5, str(c))
        check("1c dict con khong chung reference giua hai lan", all(x is not y for x, y in zip(b, c)))
        # cache lieu trong _PK_CACHE khong bi lo ra
        raw = nn._PK_CACHE["FAC01"][1]
        check("1d tra ve khong phai chinh list trong cache", c is not raw and all(x is not y for x, y in zip(c, raw)))
        # ten nha may bien the dung chung mot cache / khong lan nha may
        d = asyncio.run(nn.nap_danh_muc_line_pk("tms "))
        check("1e 'tms ' cung nha may FAC01", bo["n"] == 1 and len(d) == 2, str(d))
        bo["rows"] = [{"line_code": "DJ01", "line_id": 9, "line_state": "RUNNING"}]
        e = asyncio.run(nn.nap_danh_muc_line_pk("DJVN"))
        check("1f nha may khac -> danh muc rieng, khong lan", [r["line_code"] for r in e] == ["DJ01"], str(e))
        f = asyncio.run(nn.nap_danh_muc_line_pk("TMS"))
        check("1g TMS khong bi DJVN ghi de", [r["line_code"] for r in f] == ["CA01", "RA01"], str(f))
        # het han cache -> doc lai, ban sao moi
        t["v"] += 10 ** 6
        g = asyncio.run(nn.nap_danh_muc_line_pk("TMS"))
        check("1h het han -> doc lai kho", [r["line_code"] for r in g] == ["DJ01"], str(g))
        # nha may rong / None / khong biet
        check("1i factory None / '' -> []", asyncio.run(nn.nap_danh_muc_line_pk(None)) == []
              and asyncio.run(nn.nap_danh_muc_line_pk("   ")) == [])
        # cache loi: moi lan mot [] moi
        nn._PK_CACHE.clear()
        bo.update(n=0, exc=RuntimeError("tat"))
        x1 = asyncio.run(nn.nap_danh_muc_line_pk("TMS"))
        x2 = asyncio.run(nn.nap_danh_muc_line_pk("TMS"))
        x1.append(1)
        x3 = asyncio.run(nn.nap_danh_muc_line_pk("TMS"))
        check("1j cache loi: ba lan ba list khac nhau, deu rong", x1 is not x2 and x2 is not x3 and x2 == [] and x3 == [], str((x1, x2, x3)))
        check("1k cache loi: list luu khong bi nhiem", nn._PK_CACHE["FAC01"][1] == [])
        bo.pop("exc")
        t["v"] += 10 ** 6
        h = asyncio.run(nn.nap_danh_muc_line_pk("TMS"))
        check("1l het han cache loi -> lay lai duoc", len(h) == 1, str(h))
    finally:
        dw_reader._ket_noi, nn.time = goc_kn, goc_time
        nn._PK_CACHE.clear()


NH = {"lines": ["CA01", "RA01"], "pk": {}, "danh_muc": ["CA01", "RA01", "BA01"]}


def phan_2():
    ca, ra = {"lineCode": "CA01", "qty": 5}, {"lineCode": "RA01", "qty": 7}

    def n_vi(rows, nh=NH):
        return chay(rows, nh)[1]
    # N tinh tay: 4 dong ngoai (CA01-A, ca01-b?, ZZ, zz) ; 'ca01-b' khoa CA01B khac CA01 -> ngoai
    rows = [ca, {"lineCode": "CA01-A", "qty": 1}, ra, {"lineCode": "ca01-b"}, {"lineCode": "ZZ"}, {"lineCode": "zz"}, ca]
    out, v = chay(rows, NH)
    check("2a N=4 tinh tay (ca hoa/thuong khac ma van tinh)", "Có 4 dòng" in v, v)
    check("2b tong khong bi cong: CA01 chi 2 dong goc", out == [ca, ca, ra] or out == [ca, ra, ca] or sorted(
        x["qty"] for x in out) == [5, 5, 7], str(out))
    check("2c qty dong goc khong doi", ca["qty"] == 5 and ra["qty"] == 7)
    # 'CA-01' / 'ca01' / ' CA01 ' cung khoa CA01 -> vao line, khong ghi chu
    out, v = chay([{"lineCode": "ca-01"}, {"lineCode": " CA01 "}, {"lineCode": "Ra01"}], NH)
    check("2d bien the viet cua line hoi -> vao line, 0 ghi chu", "danh mục" not in v and len(out) == 3, v)
    # bien the viet cua line trong danh muc (BA01) nhung khong hoi -> khong ghi chu
    _, v = chay([ca, {"lineCode": "ba-01"}, {"lineCode": "BA01"}], NH)
    check("2e ba-01 trong danh muc: khong ghi chu", "danh mục" not in v, v)
    # ma line rong / None / khoang trang / ZWSP: khong tinh ngoai danh muc
    for nhan, rr in (("None", {"lineCode": None, "x": 1}), ("rong", {"lineCode": ""}), ("khoang trang", {"lineCode": "   "}),
                     ("ZWSP", {"lineCode": "​"}), ("thieu khoa", {"x": 1}), ("so", {"lineCode": 123}),
                     ("khong phai dict", "CA01-A-chuoi"), ("none-dong", None), ("dau cau", {"lineCode": "--"})):
        _, v = chay([ca, rr, ra], NH)
        check("2f ma line %s -> khong vao N ngoai danh muc" % nhan, "danh mục" not in v, v)
    # ZWSP + ma ngoai: ZWSP chen giua ma khong lam 'ZZ' thanh ma khac cua danh muc
    _, v = chay([ca, {"lineCode": "C​A01"}], NH)
    check("2g ZWSP giua CA01 -> khoa CA01 (cung line hoi) khong ghi chu", "danh mục" not in v, v)
    # 0 dong ngoai
    _, v = chay([ca, ra], NH)
    check("2h 0 dong ngoai -> khong ghi chu", v == "", v)
    # danh muc None / [] / sai kieu -> 0
    for dm in (None, [], (), "CA01", {"a": 1}, 5):
        _, v = chay([ca, {"lineCode": "ZZ"}, ra], dict(NH, danh_muc=dm) if dm != "KEY" else NH)
        check("2i danh_muc=%r -> khong ghi chu" % (dm,), "danh mục" not in v if not isinstance(dm, (list, tuple)) or not dm
              else True, v)
    # danh muc tuple, co phan tu rac
    _, v = chay([ca, {"lineCode": "ZZ"}, ra], dict(NH, danh_muc=("CA01", None, 3, "RA01")))
    check("2j danh_muc co phan tu rac -> van dem ZZ = 1", "Có 1 dòng" in v, v)
    # lines hoi co line KHONG co trong danh muc: khong tinh no la ngoai
    _, v = chay([{"lineCode": "QQ9"}, ca], {"lines": ["CA01", "QQ9"], "pk": {}, "danh_muc": ["CA01"]})
    check("2k line duoc hoi du ngoai danh muc -> khong tinh vao N", "danh mục" not in v, v)
    # dong co lineCode khong co nhung line.code dict
    _, v = chay([ca, {"line": {"code": "ZZ"}}, {"line_code": "YY"}, {"line": "XX"}], NH)
    check("2l ma o line.code / line_code / line cung tinh: N=3", "Có 3 dòng" in v, v)
    # lineCode rong nhung line_code co ma ngoai: _ma_row lay khoa tiep theo
    # ngon ngu
    _, e = chay([ca, {"lineCode": "ZZ"}, {"lineCode": "YY"}], NH, "en")
    _, k = chay([ca, {"lineCode": "ZZ"}, {"lineCode": "YY"}], NH, "ko")
    _, v = chay([ca, {"lineCode": "ZZ"}, {"lineCode": "YY"}], NH, "vi")
    check("2m en: dung cau, N=2, khong chu Viet", "2 rows have a line code" in e and not VIET.search(e), e)
    check("2n ko: Han, N=2, khong chu Viet", "2개" in k and "라인" in k and not VIET.search(k), k)
    check("2o vi: dung cau N=2", "Có 2 dòng mã line không có trong danh mục, chưa tính" in v, v)
    check("2p moi ngon ngu chi 1 lan ghi chu ngoai danh muc", e.count("rows have a line code") == 1 and v.count("danh mục") == 1)
    # goi hai lan cung ket qua (trung lap chi giu mot)
    data_notes.begin()
    nn.ap_vao_ket_qua([ca, {"lineCode": "ZZ"}], NH)
    nn.ap_vao_ket_qua([ca, {"lineCode": "ZZ"}], NH)
    check("2q goi lap voi cung N: ghi chu giu mot", notes().count("danh mục") == 1, notes())
    # ket hop khong_ma + ngoai danh muc: hai con so doc lap
    _, v = chay([ca, ra, {"x": 1}, {"lineCode": "ZZ"}], NH)
    check("2r khong_ma 1 + ngoai 1: hai ghi chu rieng", "Có 1 dòng mã line không có trong danh mục" in v and re.search(r"1 .*không có", v) is not None, v)
    # lines rong / nhieu_line sai kieu: tra nguyen
    r0 = [ca, {"lineCode": "ZZ"}]
    data_notes.begin()
    check("2s nhieu_line None -> tra nguyen", nn.ap_vao_ket_qua(r0, None) is r0)
    check("2t rows khong phai list -> tra nguyen", nn.ap_vao_ket_qua("x", NH) == "x")
    # nguon so: N phai co trong tap_hop_le khi qua ghi_nguon(van_ban=warnings) nhu app
    for n_ngoai in (1, 7, 23):
        rr = [ca, ra] + [{"lineCode": "ZZ%d" % i} for i in range(n_ngoai)]
        data_notes.begin()
        nn.ap_vao_ket_qua(rr, NH)
        dn = data_notes.warnings(True, False, lang="vi")
        kiem_so.begin()
        kiem_so.ghi_nguon(van_ban=dn)
        kq = kiem_so.kiem("\n".join(dn), None, kiem_so.nguon_hien_tai())
        check("2u N=%d: kiem_so khong coi la so la" % n_ngoai, not kq["so_la"], str(kq))
        check("2v N=%d: nam trong tap_hop_le" % n_ngoai, float(n_ngoai) in kiem_so.tap_hop_le(kiem_so.nguon_hien_tai()),
              str(kiem_so.tap_hop_le(kiem_so.nguon_hien_tai())))
    # dem nhanh dung ham thuan voi so lon
    rows_l = [{"lineCode": "ZZ%d" % (i % 5)} for i in range(5000)] + [ca] * 10
    check("2w 5000 dong ngoai dem dung", nn._dem_ngoai_danh_muc(rows_l, ["CA01"], ["CA01"]) == 5000)
    # hai nha may khong lan: chuan_bi dung danh muc cm cua tung nha may
    cm_t = tt.tao_chi_muc_ma([("line", x) for x in ("CA01", "RA01")] + [("model", "MD01")])
    cm_d = tt.tao_chi_muc_ma([("line", x) for x in ("DJ01", "DJ02")])
    check("2x _ma_line_danh_muc chi lay loai line", nn._ma_line_danh_muc(cm_t) == ["CA01", "RA01"], str(nn._ma_line_danh_muc(cm_t)))
    check("2y DJVN danh muc rieng", nn._ma_line_danh_muc(cm_d) == ["DJ01", "DJ02"])
    for bad in (None, {}, {"theo_khoa": None}, {"theo_khoa": {"A": None}}, {"theo_khoa": {"A": {"line": None}}},
                {"theo_khoa": {"A": {"line": [1, None, "X1"]}}}, "chuoi", []):
        try:
            got = nn._ma_line_danh_muc(bad)
            ok = isinstance(got, list)
        except Exception as e:
            got, ok = repr(e), False
        check("2z _ma_line_danh_muc(%r) khong sap" % (bad,), ok, got)

    async def pk(_f):
        return []
    goc = nn.nap_danh_muc_line_pk
    nn.nap_danh_muc_line_pk = pk
    try:
        r_t = asyncio.run(nn.chuan_bi("CA01 và RA01", "FAC01", cm_t, None, True))
        # cm rong -> danh_muc [] -> khong doan
        r_e = asyncio.run(nn.chuan_bi("CA01 và RA01", "FAC01", tt.tao_chi_muc_ma([]), None, True))
    finally:
        nn.nap_danh_muc_line_pk = goc
    check("2za chuan_bi TMS danh_muc dung", r_t.get("danh_muc") == ["CA01", "RA01"], str(r_t))
    check("2zb chi muc rong: khong 'lines' hoac danh_muc rong", not r_e.get("lines") or r_e.get("danh_muc") == [], str(r_e))
    if r_e.get("lines"):
        _, v = chay([{"lineCode": "CA01"}, {"lineCode": "ZZ"}], r_e)
        check("2zc chi muc rong -> khong ghi chu bia", "danh mục" not in v, v)


def phan_b():
    ky_vong = base.LOAI_KY_VONG
    for k, (v, e, ko) in ky_vong.items():
        for lg, mong in (("vi", v), ("VI", v), (" vi ", v), ("vi-VN", v), ("vi_VN", v), ("en", e), ("EN", e), ("en-US", e),
                         ("ko", ko), ("KO", ko), ("ko-KR", ko), ("ko_KR", ko), ("ko-kr", ko)):
            check("b1 %s x %r" % (k, lg), tt.ten_loai(k, lg) == mong, tt.ten_loai(k, lg))
    # ncc
    check("b2 ncc vi/en/ko", [tt.ten_loai("ncc", x) for x in ("vi", "en", "ko")] == ["nhà cung cấp", "supplier", "공급사"],
          str([tt.ten_loai("ncc", x) for x in ("vi", "en", "ko")]))
    # locale la -> en (khong sap), khong chu Viet
    for lg in ("zh", "ja", "fr", "xx", "vn?", "kr", "k", "--"):
        got = tt.ten_loai("vat_tu", lg)
        check("b3 locale la %r khong sap + khong bia tieng Viet/Han" % lg, got == "material", got)
    # bool cu / None / 0 / 1
    check("b4 True/1 -> vi", tt.ten_loai("may", True) == "máy" and tt.ten_loai("may", 1) == "máy")
    check("b4 False/0/None -> en", tt.ten_loai("may", False) == "machine" and tt.ten_loai("may", 0) == "machine"
          and tt.ten_loai("may", None) == "machine")
    check("b4 mac dinh (khong tham so) = vi", tt.ten_loai("may") == "máy")
    # ten loai tieng Viet cua ten_goi_map -> map ve khoa
    for vi_name, khoa in (("vật tư", "vat_tu"), ("máy", "may"), ("công đoạn", "cong_doan"), ("trạm", "tram"),
                          ("mã lỗi", "loi"), ("NCC", "ncc"), ("model", "model"), ("line", "line")):
        for lg in ("vi", "en", "ko"):
            check("b5 %r == %r (%s)" % (vi_name, khoa, lg), tt.ten_loai(vi_name, lg) == tt.ten_loai(khoa, lg),
                  (tt.ten_loai(vi_name, lg), tt.ten_loai(khoa, lg)))
    # loai la: khong sap, khong bia
    for la in ("", "xyz", "Vật Tư", "VAT_TU", " line", "LINE", "đồ lạ", "한국어"):
        for lg in ("vi", "en", "ko", None, True, False):
            try:
                got = tt.ten_loai(la, lg)
                ok = got == la
            except Exception as e:
                got, ok = repr(e), False
            check("b6 loai la %r x %r tra nguyen van" % (la, lg), ok, got)
    for la in (None, 5, 1.5):
        try:
            got = tt.ten_loai(la, "ko")
            ok = isinstance(got, str)
        except Exception as e:
            got, ok = repr(e), False
        check("b7 loai %r khong sap" % (la,), ok, got)
    # nhan_loai (ten_goi_map)
    for la in (None, "", "xyz"):
        for lg in ("vi", "en", "ko", None, "", 5, True):
            try:
                got = tgm.nhan_loai(la, lg)
                ok = isinstance(got, str) and (got == (la or ""))
            except Exception as e:
                got, ok = repr(e), False
            check("b8 nhan_loai(%r, %r) khong sap/khong bia" % (la, lg), ok, got)
    for lg, mong in (("vi", "vật tư"), ("en", "material"), ("ko", "자재"), (None, "vật tư"), ("", "vật tư"), ("ko-KR", "자재")):
        check("b9 nhan_loai('vật tư', %r)" % (lg,), tgm.nhan_loai("vật tư", lg) == mong, tgm.nhan_loai("vật tư", lg))
    # locale rong cho ten_loai: khong dung quy uoc cua nhan_loai -> ghi lai (khong phai loi: app luon dua 'or vi')
    # moi loai cua LOAI_MA co mat trong bang ko (khong roi ve en cho ko)
    for k in tt.LOAI_MA:
        check("b10 LOAI_MA[%s] co ban ko khac ban en va khong chu Viet" % k,
              tt.ten_loai(k, "ko") != tt.ten_loai(k, "en") and not VIET.search(tt.ten_loai(k, "ko")), tt.ten_loai(k, "ko"))
    # GHI: ten_goi_map.KHOA_LOC con bang ten loai rieng (cum trong cau, khong phai nhan danh sach) — nen gop sau
    # _kiem_ma_go locale dang 'ko-KR' / 'EN' / None
    cm = tt.tao_chi_muc_ma([("line", "XX1"), ("model", "XX1")])

    async def nap_ma(fac):
        return cm

    async def nap_may(fac):
        return []

    async def co_quyen(token, fac_api, tool_plan):
        return []
    goc = (tt.nap_danh_muc_ma, tt.nap_danh_muc_may, base.appmod._nha_may_co_quyen)
    tt.nap_danh_muc_ma, tt.nap_danh_muc_may, base.appmod._nha_may_co_quyen = nap_ma, nap_may, co_quyen
    try:
        for lg, mong in (("ko-KR", "모델"), ("EN", "model"), ("vi", "model"), ("ko", "모델")):
            r = asyncio.run(base.appmod._kiem_ma_go("sản lượng XX1 tháng 10", "TMS", {"kind": "data", "tool": "san_luong", "args": {}},
                                                    None, lg, token="t"))
            h = r.get("hoi")
            check("b12 locale %r: mo ho hoi, nhan co %r" % (lg, mong), bool(h) and mong in " ".join([h[1]] + [o["label"] for o in h[2]]), str(r)[:300])
            if h:
                check("b12 locale %r: group giu khoa vi" % lg, {o["group"] for o in h[2]} == {"line", "model"}, str(h[2]))
    finally:
        tt.nap_danh_muc_ma, tt.nap_danh_muc_may, base.appmod._nha_may_co_quyen = goc


def phan_c():
    # A6/A1 cua test_b65_7b_noi duoc doi: A6 yeu hon (khong con so khop ca dict) -> chot lai day
    import test_b65_7b_noi as noi
    goc = (tt.nap_danh_muc_ma, tt.nap_danh_muc_may, nn.nap_danh_muc_line_pk, base.appmod._nha_may_co_quyen)
    tt.nap_danh_muc_ma, tt.nap_danh_muc_may = noi.Kho.nap_ma, noi.Kho.nap_may
    nn.nap_danh_muc_line_pk = noi.Kho.nap_pk
    base.appmod._nha_may_co_quyen = noi.Kho.co_quyen
    try:
        r, plan = noi.km("sản lượng CA01 và RA01")
        d = (r.get("nhieu_line") or {})
        check("c1 nhieu_line co dung 3 khoa lines/pk/danh_muc", set(d) == {"lines", "pk", "danh_muc"}, str(r))
        noi.Kho.pk = {}
        try:
            r, plan = noi.km("sản lượng CA01 và RA01")
            d = r.get("nhieu_line") or {}
            check("c2 A6: khong co PK -> pk rong, danh_muc van co, lines dung", d.get("pk") == {} and d.get("lines") == ["CA01", "RA01"]
                  and d.get("danh_muc") == ["BA01", "BA02", "CA01", "RA01"], str(r))
        finally:
            noi.Kho.pk = {"FAC01": noi.PK_TMS}
        check("c3 DJVN danh_muc rieng", nn._ma_line_danh_muc(noi.CM_DJ) == ["FC01"]
              and "FC01" not in nn._ma_line_danh_muc(noi.CM_TMS))
    finally:
        tt.nap_danh_muc_ma, tt.nap_danh_muc_may, nn.nap_danh_muc_line_pk, base.appmod._nha_may_co_quyen = goc


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    phan_1()
    phan_2()
    phan_b()
    phan_c()
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
