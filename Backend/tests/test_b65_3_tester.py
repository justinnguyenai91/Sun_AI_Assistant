# -*- coding: utf-8 -*-
"""B65-3 tester doc lap — ca pha them (0 Groq, 0 MES, khong ghi/xoa file).
Dung lai khung cua test_phep_tinh_noi.py (phan dau + phan D helper)."""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
_S = open(os.path.join(HERE, "test_phep_tinh_noi.py"), encoding="utf-8").read()
_S = _S[:_S.index("# ============================================================== A. bo chon")] + \
    _S[_S.index("# ============================================================== D. /analyze"):_S.index("def phan_d():")]
_S = _S.replace("HERE = os.path.dirname(os.path.abspath(__file__))", "HERE = %r" % HERE)
exec(compile(_S, "test_phep_tinh_noi(khung)", "exec"))  # noqa: S102

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def _chay_pt(cau, rows=SX, **kw):
    return _pt(None, cau, rows, **kw)


def phan_x():
    # --- ReDoS / dau vao rac cua tu khoa du phong
    for s in ("het ca " * 3000, "cuoi " * 5000, ("tinh " * 100 + "ty ") * 100, "a" * 20000, "\ud800" * 2000,
              "d" * 10 + "u bao " * 2000, "mot " * 4000 + "trieu"):
        t0 = time.process_time()
        try:
            P.doan_loai(s)
            ok = True
        except Exception:  # noqa: BLE001
            ok = False
        check("X1 doan_loai ReDoS/rac (%d ky tu) < 0,5 s" % len(s), ok and time.process_time() - t0 < 0.5)
    for rac in (None, "", 0, [], {}, b"x", float("nan")):
        check("X2 doan_loai(%r) khong loi" % (rac,), _try(lambda: P.doan_loai(rac)))
    # --- dau vao rac cua helper
    for plan, cau, rows in ((None, None, SX), ([1], "tổng", SX), ({"phep_tinh": "x"}, "tổng", SX), (7, 7, SX),
                            ({"phep_tinh": {"loai": ["tong"]}}, "x", SX), ({"phep_tinh": {"loai": "tong", "cot": {}}}, "x", SX),
                            (None, "tổng", [None, 3, "a"]), (None, "tổng", [{}, {}]), (None, "tổng", [{"a": None}])):
        check("X3 helper rac %r %r khong nem loi" % (plan, cau), _try(lambda: _pt(plan, cau, rows)))
    k = _pt({"phep_tinh": {"loai": "tong", "cot": "totalActualQty"}}, "x",
            [{"lineCode": "A", "totalActualQty": -5}, {"lineCode": "B", "totalActualQty": -7}])
    check("X4 so am -> tong -12 (khong an) (%r)" % (_so(k),), _so(k) == -12)
    k = _pt({"phep_tinh": {"loai": "ty_trong", "cot": "totalActualQty"}}, "x",
            [{"lineCode": "A", "totalActualQty": 0}, {"lineCode": "B", "totalActualQty": 0}])
    check("X5 ty trong chia 0 -> khong tinh", k and k.get("khong_tinh_duoc"))
    # --- du bao: ranh gioi ngay SX; 1 luot lich; luon ghi 'du bao'
    from datetime import datetime, timedelta, timezone
    vn7 = timezone(timedelta(hours=7))
    for now, tu in ((datetime(2027, 1, 1, 2, 0, tzinfo=vn7), "2026-12-31"), (datetime(2027, 1, 1, 5, 59, tzinfo=vn7), "2026-12-31"),
                    (datetime(2027, 1, 1, 6, 0, tzinfo=vn7), "2027-01-01"), (datetime(2024, 3, 1, 3, 0, tzinfo=vn7), "2024-02-29")):
        k = _pt({"phep_tinh": {"loai": "du_bao_cuoi_ca"}}, "dự báo cuối ca", SX,
                src={"factory": "TMS", "from": tu, "to": tu}, now=now)
        check("X6 ranh %s: lich goi dung ngay SX %s, 1 luot (%r)" % (now, tu, Lich.goi), Lich.goi == [("TMS", tu)])
    k = _pt({"phep_tinh": {"loai": "du_bao_cuoi_ca"}}, "x", SX, now=datetime(2026, 9, 10, 10, 0))  # now khong mui gio
    check("X7 now khong mui gio khong loi, 0 lich (%r)" % (Lich.goi,), Lich.goi == [] and k is not None)
    for src in (None, {}, {"factory": None}, {"factory": "XYZ", "from": NGAY, "to": NGAY},
                {"factory": "TMS", "from": 5, "to": [1]}, {"factory": "DJVN1", "from": NGAY, "to": NGAY}):
        k = _pt({"phep_tinh": {"loai": "du_bao_cuoi_ca"}}, "x", SX, src=src)
        check("X8 du bao src %r -> khong so, 0 lich" % (src,), k and k.get("khong_tinh_duoc") and Lich.goi == [])
    # --- chi du bao: khong hoi thi khong du bao (H-437)
    for cau in ("sản lượng hôm nay", "OEE hôm nay thế nào", "", "dự báo thời tiết"):
        k = _pt(None, cau, SX, chi_du_bao=True)
        if cau == "dự báo thời tiết":
            continue  # tu khoa 'du bao' mo ho: chi ghi nhan
        check("X9 '%s' khong hoi du bao -> None, 0 lich" % cau, k is None and Lich.goi == [])
    # --- qua /analyze
    install()
    synthesis.answer_about_result = cap_about
    oee_service.OeeService.lich_hom_nay = Lich.lich_hom_nay
    appmod._gio_hien_tai = lambda: GIO_CA
    appmod.planner = PlannerSX

    async def llm_ban(**kw):
        CAP["analysis"].append(kw.get("phep_tinh"))
        return None
    synthesis.generate_analysis = llm_ban
    try:
        client = TestClient(appmod.app, raise_server_exceptions=False)
        dbp = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}, "phep_tinh": {"loai": "du_bao_cuoi_ca"},
               "khung": _khung_that("san_luong", _TG_HOM_NAY, "hôm nay TMS đến cuối ca được bao nhiêu")}
        # E758: send the ticket (phieu=True), as pt3 in test_phep_tinh_noi
        # does for this same question/plan. A raw legacy plan as the fake
        # Groq answer never happens in prod (E158: the selector answers
        # a ticket); the ticket path is the prod path.
        code, b = ask2(client, "hôm nay TMS đến cuối ca được bao nhiêu", dbp, "tx1", phieu=True)
        ct = str(b.get("chat_text") or "")
        check("T1 data + Groq ban + hoi du bao -> khoi du bao van toi nguoi dung (%s %r)" % (code, ct[:200]),
              code == 200 and "4,125" in ct.replace(".", ",") or "4125" in ct)
        check("T1b co chu 'dự báo'", "dự báo" in ct.lower())
        code, b = ask2(client, "hôm nay TMS được bao nhiêu", {"kind": "data", "tool": "san_luong",
                                                            "args": {"factory": "TMS"}}, "tx2")
        ct = str(b.get("chat_text") or "")
        # B65-3d L2 (tester S3): ky mo TMS 1 ngay nay lay lich 1 luot cho moc NHIP (khong phai cho du bao) -> "0 lich"
        # doi thanh "<= 1 lich, dung ngay SX, TMS". Khong yeu di: van cam chu "du bao" / khoi phep tinh trong tra loi,
        # cam > 1 luot (khong goi 2 lan), cam lich sai ngay / sai nha may; lich chi 1 lan nho _LICH_LUOT.
        check("T2 data + Groq ban + KHONG hoi -> khong co du bao, <= 1 lich TMS/ngay SX (%r)" % ct[:120],
              "dự báo" not in ct.lower() and "KẾT QUẢ PHÉP TÍNH" not in ct and len(Lich.goi) <= 1
              and all(g[0] in ("TMS", "FAC01") and str(g[1]) == str(NGAY) for g in Lich.goi))
        class PlannerCu(PlannerSX):
            @staticmethod
            async def execute(request):
                r = await PlannerSX.execute(request)
                r["_execution_plan"]["filters"].update({"from": "2026-09-09", "to": "2026-09-09"})
                return r
        appmod.planner = PlannerCu
        code, b = ask2(client, "TMS ngày 2026-09-09 đến cuối ca hôm qua được bao nhiêu",
                       {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}, "tx3")
        ct = str(b.get("chat_text") or "")
        check("T3 ky da dong + 'cuoi ca hom qua' -> khong khoi du bao, 0 lich (%r)" % (Lich.goi,),
              "KẾT QUẢ PHÉP TÍNH" not in ct and Lich.goi == [])
        appmod.planner = PlannerSX
        nc = {"factory_code": "TMS", "last_entity": "production", "last_time_from": NGAY, "last_time_to": NGAY}
        for cau in ("x" * 20000, "", "\ud800 tổng", "tổng " * 3000):
            code, b = ask2(client, cau, {"kind": "about_result"}, "tx4", saved=nc, bang=SX, cat=False)
            check("T4 about_result cau rac (%d) khong 500 (%s)" % (len(cau), code), code in (200, 400, 413, 422))
    finally:
        appmod._gio_hien_tai = _REAL_GIO
        restore()


def _try(f):
    try:
        f()
        return True
    except Exception:  # noqa: BLE001
        return False


if __name__ == "__main__":
    phan_x()
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
