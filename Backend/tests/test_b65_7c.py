# -*- coding: utf-8 -*-
"""B65-7c — (1) danh muc line PK tra BAN SAO; (2) dong MES co ma line ngoai danh muc -> ghi chu vi/en/ko;
(b) nhan loai trong cau hoi lai theo locale (vi/en/ko), mot bang. 0 Groq / MES / DB.
Chay: python tests/test_b65_7c.py (tu Backend)."""
import asyncio
import logging
import os
import re
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "true",
    "MES_FACTORY_BASE_URLS": '{"TMS": "http://127.0.0.1:1", "DJVN": "http://127.0.0.1:1"}',
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokTester", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"})

from app import app as appmod  # noqa: E402
from app.adapters import data_notes, dw_reader  # noqa: E402
from app.planner import nhieu_line_noi as nn  # noqa: E402
from app.planner import ten_goi_map as tgm  # noqa: E402
from app.planner import thuc_the as tt  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, info)


# ky tu rieng cua tieng Viet (dau thanh / ky tu mo rong) — nhan en / ko khong duoc co
VIET = re.compile("[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.I)


class FakeConn:
    def __init__(self, bo):
        self.bo = bo

    async def fetch(self, sql, *a):
        self.bo["n"] += 1
        if self.bo.get("exc"):
            raise self.bo["exc"]
        return self.bo["rows"]


class FakeCtx:
    def __init__(self, bo):
        self.bo = bo

    async def __aenter__(self):
        return FakeConn(self.bo)

    async def __aexit__(self, *a):
        return False


def phan_1():
    goc_kn, goc_time = dw_reader._ket_noi, nn.time
    bo = {"n": 0, "rows": [{"line_code": "CA01", "line_id": 5, "line_state": "RUNNING"}]}
    dw_reader._ket_noi = lambda: FakeCtx(bo)
    nn.time = types.SimpleNamespace(monotonic=lambda: 1000.0)
    nn._PK_CACHE.clear()
    try:
        r1 = asyncio.run(nn.nap_danh_muc_line_pk("TMS"))
        r1.append({"line_code": "RAC"})
        r1[0]["line_id"] = 999
        r2 = asyncio.run(nn.nap_danh_muc_line_pk("TMS"))
        check("1a lan doc dau: sua list tra ve khong doi cache", bo["n"] == 1 and r2 == [
            {"line_code": "CA01", "line_id": 5, "line_state": "RUNNING"}], str(r2))
        r2.clear()
        r2.append({"x": 1})
        r3 = asyncio.run(nn.nap_danh_muc_line_pk("FAC01"))
        check("1b lan trung cache: sua list khong doi lan sau", bo["n"] == 1 and r3[0]["line_id"] == 5 and len(r3) == 1, str(r3))
        check("1c moi lan mot list khac nhau", r2 is not r3 and r3 is not asyncio.run(nn.nap_danh_muc_line_pk("TMS")))
        # duong cache loi: [] cung la ban sao
        nn._PK_CACHE.clear()
        bo.update(n=0, exc=RuntimeError("kho tat"))
        e1 = asyncio.run(nn.nap_danh_muc_line_pk("TMS"))
        e1.append({"line_code": "XX", "line_id": 1})
        e2 = asyncio.run(nn.nap_danh_muc_line_pk("TMS"))
        check("1d cache loi: sua list [] khong lan sang lan sau", bo["n"] == 1 and e2 == [] and e1 is not e2, str((e1, e2)))
        e2.append({"a": 1})
        check("1e cache loi: lan 3 van []", asyncio.run(nn.nap_danh_muc_line_pk("TMS")) == [])
    finally:
        dw_reader._ket_noi, nn.time = goc_kn, goc_time
        nn._PK_CACHE.clear()


def notes_all():
    return {lg: " | ".join(data_notes.warnings(lg == "vi", False, lang=lg)) for lg in ("vi", "en", "ko")}


def phan_2():
    nh = {"lines": ["CA01", "RA01"], "pk": {}, "danh_muc": ["CA01", "RA01", "BA01"]}
    r_ca, r_ra = {"lineCode": "CA01", "qty": 5}, {"lineCode": "RA01", "qty": 7}
    r_x1, r_x2, r_x3 = {"lineCode": "CA01-A", "qty": 100}, {"lineCode": "ca01-b", "qty": 1}, {"lineCode": "ZZ", "qty": 2}
    data_notes.begin()
    out = nn.ap_vao_ket_qua([r_ca, r_x1, r_ra, r_x2, r_x3], nh)
    n = notes_all()
    check("2a dong goc cua CA01 / RA01, khong cong dong ngoai", out == [r_ca, r_ra] and out[0] is r_ca
          and r_ca["qty"] == 5, str(out))
    check("2b vi: N=3", "Có 3 dòng mã line không có trong danh mục, chưa tính" in n["vi"], n["vi"])
    check("2b en: N=3", "3 rows have a line code that is not in the line list" in n["en"], n["en"])
    check("2b ko: N=3", "3개" in n["ko"] and "라인 코드" in n["ko"], n["ko"])
    # N=0 -> khong ghi chu
    data_notes.begin()
    nn.ap_vao_ket_qua([r_ca, r_ra], nh)
    check("2c N=0 khong ghi chu", "danh mục" not in notes_all()["vi"] and notes_all()["vi"] == "", notes_all()["vi"])
    # line co that trong danh muc nhung khong duoc hoi (BA01): khong phai "ngoai danh muc"
    data_notes.begin()
    nn.ap_vao_ket_qua([r_ca, {"lineCode": "BA01", "qty": 3}, r_ra], nh)
    check("2d line trong danh muc nhung khong hoi: khong ghi chu ngoai danh muc", "danh mục" not in notes_all()["vi"], notes_all()["vi"])
    # dem tu du lieu: 1 dong -> N=1 (khong co dinh)
    data_notes.begin()
    nn.ap_vao_ket_qua([r_ca, r_x1, r_ra], nh)
    check("2e N=1 theo du lieu", "Có 1 dòng mã line" in notes_all()["vi"], notes_all()["vi"])
    # khong biet danh muc -> khong doan
    data_notes.begin()
    nn.ap_vao_ket_qua([r_ca, r_x1, r_ra], {"lines": ["CA01", "RA01"], "pk": {}})
    check("2f thieu danh muc -> khong ghi chu", "danh mục" not in notes_all()["vi"], notes_all()["vi"])
    # line 0 dong van ghi chu cu song song
    data_notes.begin()
    nn.ap_vao_ket_qua([r_ca, r_x1], nh)
    n = notes_all()["vi"]
    check("2g RA01 0 dong + 1 dong ngoai danh muc: ca hai ghi chu", "RA01" in n and "Có 1 dòng mã line" in n, n)
    # chuan_bi dua danh muc line cua nha may vao nhieu_line
    cm = tt.tao_chi_muc_ma([("line", x) for x in ("CA01", "RA01", "BA01")])

    async def pk(_f):
        return []
    goc = nn.nap_danh_muc_line_pk
    nn.nap_danh_muc_line_pk = pk
    try:
        r = asyncio.run(nn.chuan_bi("CA01 và RA01", "FAC01", cm, None, True))
    finally:
        nn.nap_danh_muc_line_pk = goc
    check("2h chuan_bi tra danh_muc", r.get("danh_muc") == ["BA01", "CA01", "RA01"], str(r))


LOAI_KY_VONG = {  # loai -> (vi, en, ko)
    "line": ("line", "line", "라인"), "model": ("model", "model", "모델"), "vat_tu": ("vật tư", "material", "자재"),
    "may": ("máy", "machine", "설비"), "cong_doan": ("công đoạn", "process", "공정"),
    "tram": ("trạm", "workstation", "작업장"), "loi": ("mã lỗi", "defect code", "불량 코드"),
}
LOAI_VI_KHOA = {"line": "line", "model": "model", "vật tư": "vat_tu", "máy": "may", "công đoạn": "cong_doan",
                "NCC": "ncc"}


def phan_b():
    for k, (v, e, ko) in LOAI_KY_VONG.items():
        got = [tt.ten_loai(k, lg) for lg in ("vi", "en", "ko")]
        check("b1 ten_loai %s vi/en/ko" % k, got == [v, e, ko], str(got))
        check("b1 %s en/ko khong chu Viet" % k, not VIET.search(got[1]) and not VIET.search(got[2]), str(got))
    check("b1 bool cu: True=vi, False=en", tt.ten_loai("vat_tu", True) == "vật tư" and tt.ten_loai("vat_tu", False) == "material")
    for vi_name in LOAI_VI_KHOA:
        got = [tgm.nhan_loai(vi_name, lg) for lg in ("vi", "en", "ko")]
        check("b2 nhan_loai %s" % vi_name, got[0] == (vi_name if vi_name != "NCC" else "nhà cung cấp") and not VIET.search(got[1])
              and not VIET.search(got[2]) and got[1] != got[2], str(got))
    check("b2 locale None -> vi", tgm.nhan_loai("vật tư", None) == "vật tư")
    check("b2 loai la -> giu nguyen, khong vo", tgm.nhan_loai("abc", "ko") == "abc" and tgm.nhan_loai(None, "en") == "")
    # cau hoi lai ten goi mo ho (main) va sai loai
    for lg in ("en", "ko"):
        sl = {"ten_goi": "front flange", "loai": "model", "khoa": "modelCode",
              "lua_chon": [{"ma": "M1", "khoa": "materialCode", "loai": "vật tư", "ten_danh_muc": "Flange", "ten_goi": "f"},
                           {"ma": "S1", "khoa": "processCode", "loai": "công đoạn", "ten_danh_muc": "Cut", "ten_goi": "f"}]}
        cau = tgm.cau_hoi_sai_loai(sl, "TMS", lg)
        check("b3 sai_loai %s khong chu Viet" % lg, not VIET.search(cau) and "(vật tư)" not in cau, cau)
    # nhanh ten goi mo ho trong app.py (cau hoi lai "ten goi ung nhieu ma") phai di qua bang nhan, khong in loai tho
    src = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
    check("b3b app.py ten goi mo ho dung nhan_loai(locale)", '_tgm.nhan_lua_chon(o), _tgm.nhan_loai(o.get("loai"), locale)' in src
          and '_tgm.nhan_lua_chon(o), o.get("loai"))' not in src)
    # _kiem_ma_go mo_ho: ma XX1 co o line va model
    cm = tt.tao_chi_muc_ma([("line", "XX1"), ("model", "XX1"), ("cong_doan", "XX1"), ("line", "CA01")])

    async def nap_ma(fac):
        return cm

    async def nap_may(fac):
        return []

    async def co_quyen(token, fac_api, tool_plan):
        return []
    goc = (tt.nap_danh_muc_ma, tt.nap_danh_muc_may, appmod._nha_may_co_quyen)
    tt.nap_danh_muc_ma, tt.nap_danh_muc_may, appmod._nha_may_co_quyen = nap_ma, nap_may, co_quyen
    try:
        for lg, mong in (("vi", "công đoạn"), ("en", "process"), ("ko", "공정")):
            r = asyncio.run(appmod._kiem_ma_go("sản lượng XX1 tháng 10", "TMS", {"kind": "data", "tool": "san_luong", "args": {}},
                                               None, lg, token="t"))
            h = r.get("hoi")
            check("b4 %s mo_ho co hoi" % lg, bool(h) and h[0] == "ma_go_mo_ho", str(r))
            if not h:
                continue
            nhan = " ".join([h[1]] + [o["label"] for o in h[2]])
            check("b4 %s nhan loai cong doan" % lg, mong in nhan, nhan)
            if lg != "vi":
                check("b4 %s cau + nut khong nhan Viet" % lg, not VIET.search(nhan.replace("sản lượng", "")), nhan)
            check("b4 %s group giu khoa vi (hop dong nut)" % lg, {o["group"] for o in h[2]} >= {"công đoạn", "line"}, str(h[2]))
    finally:
        tt.nap_danh_muc_ma, tt.nap_danh_muc_may, appmod._nha_may_co_quyen = goc


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    phan_1()
    phan_2()
    phan_b()
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
