# -*- coding: utf-8 -*-
"""B65-3d L3 v4 — tester S1t: deny-by-default cua _khoa_loc_hep / _lich_su_cho_bang. dw_reader GIA, 0 Groq, 0 MES, 0 DB.

  A. Moi khoa NGOAI tap trung lap (la, snake, camel, hoa/thuong, khoang trang, khoa khong phai chuoi) co gia tri -> bo + ghi chu, 0 luot kho.
  B. Gia tri long (dict / list / so 0 / False) -> la loc (an toan); rong ""/"  "/None/[]/{}/() -> khong loc.
  C. Chi khoa trung lap (ke ca viet hoa) -> van so nhu L2 (co kho luot).
  D. finalYn/reflect/iReflect: Y / " y " so; N, "", "true", "1", ["Y"], True -> xu ly dung (rong = khong loc).
  E. Tap trung lap khong chua khoa that su loc (moi bien the ten).
  F. Ghi chu: khong so la, gioi han 80 ky tu, khoa dai bi cat, nhieu khoa thi sap xep.
  G. Dot bien: them "lineCode" vao tap trung lap; bo kiem gia tri finalYn -> phai DO.

Chay: python tests/test_b65_3d_l3v4_tester.py (tu Backend).
"""
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
_argv = sys.argv
sys.argv = ["x"]
import test_moc_lich_su_app as T  # noqa: E402
sys.argv = _argv
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8") if not isinstance(sys.stdout, io.TextIOWrapper) \
    or sys.stdout.encoding.lower() != "utf-8" else sys.stdout

A, KhoGia, HIEN, po_theo_khoang, nguon, chay, gio_vn = T.A, T.KhoGia, T.HIEN, T.po_theo_khoang, T.nguon, T.chay, T.gio_vn
fails = 0
n_ca = 0
_ghi_sai = None
NG = nguon("FAC01", "2026-09-01", "2026-09-30")
BASE = {"factoryCode": "TMS", "from": "2026-09-01", "to": "2026-09-30"}


def check(name, cond, got=None):
    global fails, n_ca
    if _ghi_sai is not None:
        if not cond:
            _ghi_sai.append(name)
        return
    n_ca += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


def chay_loc(loc):
    T.dat_ngay(2026, 10, 15)
    k = KhoGia(po=po_theo_khoang)
    r = chay(k, HIEN, NG, loc=loc)
    return k, r


def bi_bo(loc, khoa=None):
    k, r = chay_loc(loc)
    ok = k.so_luot_kho() == 0 and bool(r) and not r[0]["co"] and bool(r[0].get("ghi_chu"))
    if khoa is not None and ok:
        ok = khoa[:30] in r[0]["ghi_chu"][0]
    return ok, k, r


def van_so(loc):
    k, r = chay_loc(loc)
    return bool(r) and r[0]["co"] and k.so_luot_kho() > 0, k, r


def bo_kiem():
    # ---- A. khoa la -> bo
    for kh in ("lineCode", "line_code", "LINECODE", "line", "modelCode", "model_code", "workShift", "shift", "processCode",
               "process", "symptom", "sympClsCode", "customer", "customerCode", "poType", "workerCode", "employeeCode",
               "machineCode", "equipCode", "materialCode", "partDefect", "inspType", "zzKhoaLa", "bomStatus", "supplier",
               "featureCode", "linePks", "teamPks", "status", "type", "keyword", "searchKeyword", "id", "pk", "name",
               "minQty", "threshold", "dept", "departmentCode", "prodOrderNo", "lotNo", "한글키", "khóa-lạ", " lineCode",
               "lineCode ", "factory_code", "final_yn", "FinalYN ", "plantPks", "groupPks"):
        ok, k, r = bi_bo(dict(BASE, **{kh: "X1"}), kh)
        check("A %r la -> bo + ghi chu ten khoa, 0 luot kho" % kh, ok, (k.so_luot_kho(), r))
    ok, k, r = bi_bo({**BASE, 5: "x"})
    check("A khoa khong phai chuoi (5) -> bo, khong nem", ok, r)
    ok, k, r = bi_bo({**BASE, ("a", 1): "x"})
    check("A khoa tuple -> bo, khong nem", ok, r)
    for v in (1, 0, -3, 2.5, True, False, "ZZ", "0", "false", "N"):
        ok, k, r = bi_bo(dict(BASE, lineCode=v), "lineCode")
        check("A gia tri %r cua khoa la -> bo (khong doan 'khong loc')" % (v,), ok, r)

    # ---- B. long / rong
    for v in ({"a": 1}, {"a": ""}, ["SA01"], [""], [None], ("x",), {"x"}, [[]], {"k": {}}):
        ok, k, r = bi_bo(dict(BASE, lineCode=v), "lineCode")
        check("B gia tri long %r -> bo" % (v,), ok, r)
    for v in ("", "   ", "\t\n", None, [], {}, (), set()):
        ok, k, r = van_so(dict(BASE, lineCode=v))
        check("B gia tri rong %r -> khong thu hep -> van so" % (v,), ok, r)
    ok, k, r = van_so(dict(BASE, lineCode="", modelCode=None, shift=[]))
    check("B nhieu khoa rong het -> van so", ok, r)
    ok, k, r = bi_bo(dict(BASE, lineCode="", modelCode="M1"), "modelCode")
    check("B 1 rong + 1 co gia tri -> bo, ghi chu chi khoa co gia tri", ok and "lineCode" not in r[0]["ghi_chu"][0], r)

    # ---- C. chi khoa trung lap -> so
    ca_c = [BASE, {}, {"factoryCode": "TMS"}, {"FACTORYCODE": "TMS", "FROM": "2026-09-01", "TO": "2026-09-30"},
            dict(BASE, pageNumber=1, pageSize=1000),  # B80: pageSize < 1000 (trang thu nho) = thu hep -> khong con o day
            dict(BASE, page=0, size=5000, limit=1000, offset=0, sort="x"),  # B80: order bo (co the la loc so chung tu)
            dict(BASE, orderBy="a", sortBy="b", sortOrder="desc", view="x", displayType="y", searchType="z", locale="vi",
                 lang="en", group_by="line", groupBy="line"),  # B80: state bo (danh muc B67: ~1625 luot gia tri ma)
            dict(BASE, factory="TMS", factoryPks=[1], factoryCodes=["TMS"], timeRange="x", time_range="y", fromDate="a",
                 toDate="b", startDate="c", endDate="d", month="9", week="3", date="2026-09-05", searchBy="q"),
            dict(BASE, finalYn="Y", reflect="Y", iReflect="Y"), dict(BASE, FINALYN="y", ReFlect=" Y ")]
    for i, loc in enumerate(ca_c):
        ok, k, r = van_so(loc)
        check("C%d chi khoa trung lap -> van so (L2)" % i, ok, (list(loc), r))

    # ---- D. finalYn / reflect
    for kh in ("finalYn", "reflect", "iReflect", "FINALYN", "Reflect"):
        for v, co in (("Y", True), (" y ", True), ("y", True), ("\tY\n", True), ("N", False), ("n", False), ("", True),
                      (None, True), ("true", False), ("1", False), ("YES", False), ("YY", False), (True, False),
                      (1, False), (["Y"], False), ("Y,N", False), ("Ｙ", False), ("Y​", False), ("0", False)):
            ok, k, r = (van_so if co else bi_bo)(dict(BASE, **{kh: v}))
            check("D %s=%r -> %s" % (kh, v, "so" if co else "bo"), ok, r)
    ok, k, r = bi_bo(dict(BASE, finalYn="Y", reflect="N"), "reflect")
    check("D finalYn=Y + reflect=N -> bo, ghi chu chi reflect", ok and "finalYn" not in r[0]["ghi_chu"][0], r)

    # ---- E. tap trung lap khong chua khoa that su loc
    ten_loc = ("line", "lines", "lineCode", "line_code", "lineId", "linePk", "linePks", "lineName", "model", "modelCode",
               "model_code", "modelName", "shift", "workShift", "work_shift", "shiftCode", "process", "processCode",
               "processPks", "symptom", "symptomCode", "sympClsCode", "customer", "customerCode", "poType", "po_type",
               "worker", "workerCode", "employeeCode", "machine", "machineCode", "equipCode", "equipment", "partCode",
               "partPks", "materialCode", "supplier", "team", "teamPks", "group", "groupPks", "department", "status",
               "type", "keyword", "q", "search", "searchKeyword", "name", "code", "id", "pk", "product", "item", "shiftNo",
               "operator", "defectCode", "defectType", "min", "max", "minQty", "threshold", "lotNo", "poNo", "buyer",
               "workStation", "workStationPk", "stage", "area", "zone", "plantPks", "featureCode", "metric", "metrics")
    tl = {x.lower() for x in A._KHOA_TRUNG_LAP} | {x.lower() for x in A._KHOA_YN}
    check("E tap trung lap khong chua ten khoa loc nao: %s" % sorted(tl & {x.lower() for x in ten_loc}),
          not (tl & {x.lower() for x in ten_loc}))
    for x in sorted(tl):
        check("E trung lap %r khong chua tu 'line/model/shift/process/symptom/customer/worker/machine'" % x,
              not re.search(r"line|model|shift|process|sympt|custom|worker|machine|equip|employee|part|team|group$", x) or x in ("group_by", "groupby"))
    check("E _khoa_loc_hep ten ham ton tai va nhan dict", A._khoa_loc_hep({"lineCode": "a"}) == ["lineCode"])

    # ---- F. ghi chu
    k, r = chay_loc(dict(BASE, **{"x" * 200: "v", "lineCode": "a"}))
    gc = r[0]["ghi_chu"][0]
    check("F ghi chu bao khoa dai: <= 80 ky tu phan danh sach khoa", len(gc.split(", kho")[0]) <= 140 and len(gc) < 200, len(gc))
    check("F khoa dai bi cat (khong in 200 ky tu)", "x" * 31 not in gc, gc)
    k, r = chay_loc(dict(BASE, zeta="a", alpha="b", mid="c"))
    check("F nhieu khoa -> sap xep", r[0]["ghi_chu"][0].index("alpha") < r[0]["ghi_chu"][0].index("mid")
          < r[0]["ghi_chu"][0].index("zeta"), r)
    check("F ghi chu khong chua chu so la", not re.search(r"\d", r[0]["ghi_chu"][0]), r[0]["ghi_chu"])
    check("F ket qua bo co dang chuan: co False, so [], line [], bo co ly_do loc",
          r[0]["co"] is False and r[0]["so"] == [] and r[0]["line"] == [] and r[0]["bo"][0]["ly_do"] == "loc", r)
    # loc rong / bang trong / ky mo van giu hanh vi cu
    T.dat_ngay(2026, 10, 15)
    k = KhoGia(po=po_theo_khoang)
    check("F bang rong + loc la -> None", chay(k, [], NG, loc={"lineCode": "a"}) is None)
    k = KhoGia(po=po_theo_khoang)
    check("F ky mo (to=15/10) + loc la -> None, 0 luot kho",
          chay(k, HIEN, nguon("FAC01", "2026-10-01", "2026-10-15"), loc={"lineCode": "a"}) is None and k.so_luot_kho() == 0)
    for bad in (None, [], "x", 5, ["lineCode"]):
        try:
            A._khoa_loc_hep(bad)
            ok = A._khoa_loc_hep(bad) == []
        except Exception:  # noqa: BLE001
            ok = False
        check("F _khoa_loc_hep(%r) khong nem, tra []" % (bad,), ok)
    # ky 31/12 - 01/01: ranh nam
    T.dat_ngay(2027, 1, 20)
    k = KhoGia(po=po_theo_khoang)
    r = chay(k, HIEN, nguon("FAC01", "2026-12-01", "2026-12-31"), loc={"modelCode": "M"})
    check("F ranh nam: ky 12/2026 + loc la -> bo, 0 luot", k.so_luot_kho() == 0 and r and not r[0]["co"], r)


_ORIG_HEP = A._khoa_loc_hep
_ORIG_TL = A._KHOA_TRUNG_LAP


def dot_bien():
    global _ghi_sai
    out = []

    def chay_dot(ten, ap, hoan):
        global _ghi_sai
        _ghi_sai = []
        try:
            ap()
            bo_kiem()
        finally:
            hoan()
            gio_vn.bay_gio = T._ORIG
        out.append((ten, _ghi_sai))
        _ghi_sai = None

    def them_line():
        A._KHOA_TRUNG_LAP = frozenset(set(_ORIG_TL) | {"linecode"})
        # _khoa_loc_hep doc bien toan cuc o module nen gan lai la du

    def bo_gia_tri_yn():
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "app.py"), encoding="utf-8").read()
        cu = 'if str(v).strip().upper() != "Y":'
        assert cu in src
        i = src.index("def _khoa_loc_hep")
        j = src.index("async def _lich_su_cho_bang")
        doan = src[i:j].replace(cu, "if False:")
        ns = {}
        exec(compile(doan, "<dot_bien>", "exec"), A.__dict__, ns)
        A._khoa_loc_hep = ns["_khoa_loc_hep"]

    def hoan():
        A._KHOA_TRUNG_LAP = _ORIG_TL
        A._khoa_loc_hep = _ORIG_HEP

    chay_dot("them lineCode vao tap trung lap", them_line, hoan)
    chay_dot("bo kiem gia tri finalYn", bo_gia_tri_yn, hoan)
    return out


if __name__ == "__main__":
    bo_kiem()
    for ten, sai in dot_bien():
        check("G dot bien '%s' bi bat (%d ca do)" % (ten, len(sai)), len(sai) > 0)
    gio_vn.bay_gio = T._ORIG
    print("DAT — 0 loi / %d ca" % n_ca if not fails else "HONG — %d loi / %d ca" % (fails, n_ca))
    sys.exit(1 if fails else 0)
