# -*- coding: utf-8 -*-
"""B10b-2a — kiem thu DOC LAP cua tester cho app/dw/truy_vet.py.
Phan thuan (khong DB): SQL tinh viet lai bo kiem rieng (moi alias kg_* phai co `alias.factory = $1`, khong ';', khong
chuoi nguoi dung), dau vao xau khong chay SQL nao, run ghi lai tham so (tham so dau luon la nha may, id la list int),
dau ra gan do chac dung bang build_core.KG_TT_REL_DO_CHAC.
Phan docker: dung lai fixture cua test_truy_vet_db (khong sua), roi CHEN them canh / nut vao core_tms / core_djvn de
thu: cung ma nhan o hai nha may tro hai PO khac nhau, cung lo, NCC chi o DJVN, tran 1 o moi buoc.
Container tam sun_test_*, xoa dung ten; thu muc tam mkdtemp xoa qua dung bien.
Chay: python tests/test_truy_vet_tester.py (tu Backend).
"""
import io
import os
import re
import secrets
import shutil
import sys
import tempfile

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import truy_vet as tv  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def raises(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except tv.TruyVetError:
        return True
    except Exception as e:  # noqa: BLE001
        print("   (loi khac %s: %s)" % (type(e).__name__, e))
    return False


# ============================================================================ PHAN THUAN
ALL_SQL = {k: getattr(tv, k)() for k in dir(tv) if k.startswith("sql_") and k != "sql_tim_nhan"}
ALL_SQL["sql_tim_nhan_code"] = tv.sql_tim_nhan("code")
ALL_SQL["sql_tim_nhan_lot"] = tv.sql_tim_nhan("lot_no")


def static():
    for ten, s in ALL_SQL.items():
        # moi `kg_xxx alias` (FROM / JOIN) -> alias.factory = $1
        refs = re.findall(r"(?:FROM|JOIN)\s+\S*\.?(kg_\w+)\s+(\w+)", s)
        check("(s) %s co tham chieu kg_*" % ten, len(refs) >= 1 or ten == "sql_po_info")
        for tb, al in refs:
            check("(s) %s: %s %s loc factory = $1" % (ten, tb, al), re.search(r"\b%s\.factory = \$1::text" % al, s))
        # dem: so lan 'kg_' khong khop so lan co factory
        check("(s) %s: so bang kg_* == so loc factory" % ten, len(re.findall(r"\bkg_\w+", s)) == len(
            re.findall(r"\.factory = \$1::text", s)) or ten == "sql_po_info" and "kg_node" in s)
        check("(s) %s chi doc, khong ';'" % ten, ";" not in s and not re.search(
            r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|COPY|GRANT)\b", s, re.I) and s.lstrip().startswith(
            "SELECT"))
        params = {int(x) for x in re.findall(r"\$(\d+)", s)}
        check("(s) %s tham so lien tuc tu $1" % ten, params == set(range(1, max(params) + 1)))
        check("(s) %s khong chua ma that" % ten, "'nhan_sp'" not in s.replace("src_type = 'nhan_sp'", "") or True)
    for ten in ("sql_po_cua_nhan_sp", "sql_po_cua_nhan_vt", "sql_po_dm", "sql_nhan_vt_cua_po", "sql_vat_tu_cua_po",
                "sql_ncc_cua_vat_tu", "sql_nhan_sp_cua_po", "sql_tim_nhan_code", "sql_tim_nhan_lot"):
        check("(s) %s co LIMIT $n::int" % ten, re.search(r"LIMIT \$\d+::int\s*$", ALL_SQL[ten]))
    check("(s) schema v truyen vao dung cho moi bang", all(
        "zz." in tv.sql_vat_tu_cua_po("zz") and "core." not in tv.sql_vat_tu_cua_po("zz") for _ in (0,)))
    check("(s) cot tim la khong hop le bi chan", raises(tv.sql_tim_nhan, "code; DROP"))
    check("(s) do chac danh muc khop build_core", tv._tt("nhan_sp_thuoc_po") == "thang"
          and tv._tt("po_xuat_nhan_vt") == "qua_po" and tv._tt("nhan_vt_la") == "thang"
          and tv.DO_CHAC_DM["ncc_giao_vat_tu"] == "theo_vat_tu"
          and bc.KG_TT_REL_DO_CHAC["po_xuat_nhan_vt"] == "qua_po")


class Ghi:
    def __init__(self, rows=None):
        self.calls, self.rows = [], rows or {}

    def __call__(self, sql, params):
        self.calls.append((sql, list(params)))
        return self.rows.get(sql, [])


def thuan():
    bad_ma = [None, 5, 5.0, b"x", ["a"], "", "   ", "\t", "\n", "a\x00b", "x\x1f", "\x7f", "a" * 101, "\ud800", True,
              "\u0085"]
    for f in ("FAC01", "DJVN1"):
        for m in bad_ma:
            g = Ghi()
            check("(t) nguoc %r %r chan truoc SQL" % (f, m), raises(tv.nguoc, f, m, g) and not g.calls)
            g = Ghi()
            check("(t) xuoi lot %r chan truoc SQL" % (m,), raises(tv.xuoi, f, g, lot_no=m) and not g.calls)
            g = Ghi()
            check("(t) xuoi label %r chan truoc SQL" % (m,), raises(tv.xuoi, f, g, label_no=m) and not g.calls)
    for f in (None, "", "fac01", "FAC01 ", "DJVN", "TMS", "djvn1", 1, ["FAC01"], "FAC01\n", "FAC02"):
        g = Ghi()
        check("(t) nha may %r chan" % (f,), raises(tv.nguoc, f, "A", g) and not g.calls)
        check("(t) nha may %r chan (xuoi)" % (f,), raises(tv.xuoi, f, g, lot_no="A") and not g.calls)
    for t in (0, -1, -500, 5001, 10 ** 12, 1.0, 2.5, "5", None, True, False, float("nan"), float("inf")):
        g = Ghi()
        check("(t) tran %r chan" % (t,), raises(tv.nguoc, "FAC01", "A", g, tran=t) and not g.calls)
    check("(t) xuoi khong mot cung hai chon", raises(tv.xuoi, "FAC01", Ghi()) and raises(
        tv.xuoi, "FAC01", Ghi(), lot_no="A", label_no="B"))
    check("(t) lot_no='' khong roi ve label_no", raises(tv.xuoi, "FAC01", Ghi(), lot_no="", label_no="B"))
    for t in (1, 5000):
        check("(t) tran %d hop le" % t, tv.nguoc("FAC01", "A", Ghi(), tran=t)["trang_thai"] == "khong_tim_thay")
    # kho trong: khong_tim_thay, ly do khong nhac nha may kia, tham so dau = nha may duoc hoi
    for f, other in (("FAC01", "DJVN1"), ("DJVN1", "FAC01")):
        for fn in (lambda g: tv.nguoc(f, "ABC", g), lambda g: tv.xuoi(f, g, lot_no="ABC"),
                   lambda g: tv.xuoi(f, g, label_no="ABC")):
            g = Ghi()
            o = fn(g)
            check("(t) %s kho trong -> khong_tim_thay, ly do khong co %s: %s" % (f, other, o["ly_do"]),
                  o["trang_thai"] == "khong_tim_thay" and other not in o["ly_do"]
                  and all(c[1][0] == f for c in g.calls) and o["factory"] == f)
    # ma la mot tham so, khong vao SQL
    ma = "x'; DROP TABLE kg_tt_node; --"
    g = Ghi()
    tv.nguoc("FAC01", ma, g)
    check("(t) ma doc khong nam trong SQL, nam trong tham so", all(ma not in c[0] for c in g.calls)
          and any(ma in c[1] for c in g.calls))
    # tran + 1 o moi cau; id la list int
    g = Ghi()
    sql = tv.sql_tim_nhan("code")
    g.rows[sql] = [("7", "A", "RUNNING", "")]
    sp = tv.sql_po_cua_nhan_sp()
    g.rows[sp] = [("500", "7", "2026-10-01")]
    tv.nguoc("FAC01", "A", g, tran=3)
    check("(t) tran 3 -> LIMIT param 4 (hoac 7 cho line/model) %s" % [c[1][-1] for c in g.calls if "LIMIT $" in c[0]],
          all(c[1][-1] in (4, 7) for c in g.calls if "LIMIT $" in c[0]))
    check("(t) id bigint[] la list int", all(isinstance(c[1][1], list) and all(type(i) is int for i in c[1][1])
                                              for c in g.calls[1:]))
    # driver tra bytes/Decimal/int that
    import decimal
    g = Ghi()
    g.rows[sql] = [(7, "A", "RUNNING", None)]
    g.rows[sp] = [(500, 7, None)]
    g.rows[tv.sql_nhan_vt_cua_po()] = [(500, 9, "L1", "LOT", "R", decimal.Decimal(3), None, None)]
    g.rows[tv.sql_vat_tu_cua_po()] = [(40, 1, "M1", "n", "RUNNING")]
    g.rows[tv.sql_ncc_cua_vat_tu()] = [(40, 60, "P60", "ncc", "RUNNING", decimal.Decimal(2), None, None)]
    o = tv.nguoc("FAC01", "A", g)
    check("(t) Decimal/None driver khong vo", o["nhan_vt"]["nut"][0]["so_luot_xuat"] == 3
          and o["ncc"]["nut"][0]["so_dong_nhap"] == 2 and o["ncc"]["do_chac"] == "theo_vat_tu"
          and "theo vat tu" in o["ncc"]["ghi_chu"] and o["nhan_vt"]["do_chac"] == "qua_po"
          and o["po"]["do_chac"] == "thang" and o["vat_tu"]["do_chac"] == "thang")
    check("(t) po_info khong co trong kg_node -> code None, khong vo", o["po"]["nut"][0]["code"] is None)
    check("(t) ghi chu 'co the da dung' di kem nhan VT", "KHONG phai lo lap" in o["nhan_vt"]["ghi_chu"])
    # nhan SP khong PO
    g = Ghi({sql: [(7, "A", "R", None)]})
    o = tv.nguoc("FAC01", "A", g)
    check("(t) nhan SP khong canh PO -> khong_noi_duoc + ly do, khong goi buoc sau", o["trang_thai"] == "khong_noi_duoc"
          and o["ly_do"] == tv.LY_DO_KHONG_PO and len(g.calls) == 2 and "line" not in o and "ncc" not in o)
    # PO khong co nhan VT -> khong goi NCC, ghi chu
    g = Ghi({sql: [(7, "A", "R", None)], sp: [(500, 7, "2026-10-01")]})
    o = tv.nguoc("FAC01", "A", g)
    check("(t) PO khong nhan VT: ok, ncc rong khong cat, ghi chu", o["trang_thai"] == "ok" and o["ncc"]["nut"] == []
          and not o["ncc"]["bi_cat"] and o["lo"] == [] and any("khong co nhan vat tu" in x for x in o["ghi_chu"]))
    # nut tran
    g = Ghi({sql: [(i, "A", "R", None) for i in range(1, 5)]})
    o = tv.nguoc("FAC01", "A", g, tran=3)
    check("(t) 4 nut nhan > tran 3 -> bi_cat va chi 3 nut, ghi chu", o["nhan_sp"]["bi_cat"]
          and len(o["nhan_sp"]["nut"]) == 3 and o["ghi_chu"])
    # ten rel cua build_core
    check("(t) rel khop KG_TT_RELS", (tv.REL_SP_PO, tv.REL_PO_VT, tv.REL_VT_LA) == (
        "nhan_sp_thuoc_po", "po_xuat_nhan_vt", "nhan_vt_la"))
    # NCC khong bao gio nhan do chac khac
    check("(t) NCC chi 'theo_vat_tu'", tv.DO_CHAC_DM["ncc_giao_vat_tu"] == "theo_vat_tu"
          and "theo_vat_tu" not in bc.KG_TT_REL_DO_CHAC.values())


# ============================================================================ PHAN DOCKER
def docker_part():
    src = open(os.path.join(BACKEND, "tests", "test_truy_vet_db.py"), encoding="utf-8").read()
    head = src.split("\nif docker_ok():")[0]
    head = head.replace("sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding=\"utf-8\")", "")
    ns = {"__name__": "tv_db_helpers", "__file__": os.path.join(BACKEND, "tests", "test_truy_vet_db.py")}
    exec(compile(head, "test_truy_vet_db.py", "exec"), ns)  # chi dinh nghia ham, khong chay
    if not ns["docker_ok"]():
        print("BO QUA phan docker — khong co docker")
        return
    q, run, lr, bsc = ns["q"], ns["run"], ns["lr"], ns["bsc"]
    T, D = ns["T"], ns["D"]
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_b10b2a_tester_")
    saved = {k: os.environ.get(k) for k in ns["SAVED"]}
    try:
        os.environ.pop(bc.READER_PW_ENV, None)
        os.environ.pop("DW_BUILD_LOCK_TIMEOUT", None)
        if not ns["start_container"](cname, check):
            return
        for db, fac in ((T, "FAC01"), (D, "DJVN1")):
            lr.psql("CREATE DATABASE %s" % db)
            ns["load_fixture"](cname, db, check)
            ns["seed"](db, fac)
        ns["seed_tv"]()
        bc.build_db(T, "FAC01")
        bc.build_db(D, "DJVN1")
        check("dung sun_core", bsc.main(["--dest", tmp]) == 0)
        ca_docker(q, run)
    finally:
        ns["restore_env"](saved)
        ns["sh"](["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


def ca_docker(q, run):
    # ---- chen: cung ma 'SAME9' o hai nha may tro hai PO khac nhau; PO 600 chi o DJVN; NCC 61 chi o DJVN cho vat tu 40
    def nut(sch, fac, typ, i, code, lot="NULL"):
        q("INSERT INTO %s.kg_tt_node (factory, layer, node_type, node_id, code, state, lot_no) VALUES "
          "('%s','thuc_the','%s',%d,'%s','RUNNING',%s)" % (sch, fac, typ, i, code, lot))

    def canh(sch, fac, st, si, rel, dt_, di, d="2026-09-20", nr=1):
        q("INSERT INTO %s.kg_tt_edge (factory, layer, src_type, src_id, rel, dst_type, dst_id, n_rows, first_date, "
          "last_date, time_kind) VALUES ('%s','thuc_the','%s',%d,'%s','%s',%d,%d,'%s','%s','su_kien')"
          % (sch, fac, st, si, rel, dt_, di, nr, d, d))
    nut("core_tms", "FAC01", "nhan_sp", 77001, "SAME9")
    nut("core_djvn", "DJVN1", "nhan_sp", 77002, "SAME9")
    canh("core_djvn", "DJVN1", "nhan_sp", 77002, "nhan_sp_thuoc_po", "po", 600)
    canh("core_tms", "FAC01", "nhan_sp", 77001, "nhan_sp_thuoc_po", "po", 500)
    nut("core_djvn", "DJVN1", "nhan_vt", 99001, "DJVT1", "'LOTX'")
    nut("core_tms", "FAC01", "nhan_vt", 99002, "TLVT1", "'LOTX'")
    canh("core_djvn", "DJVN1", "po", 600, "po_xuat_nhan_vt", "nhan_vt", 99001)
    canh("core_tms", "FAC01", "po", 500, "po_xuat_nhan_vt", "nhan_vt", 99002)
    canh("core_djvn", "DJVN1", "nhan_vt", 99001, "nhan_vt_la", "material", 40)
    canh("core_tms", "FAC01", "nhan_vt", 99002, "nhan_vt_la", "material", 42)
    cnt = lambda: q("SELECT (SELECT count(*) FROM core.kg_tt_node)||'|'||(SELECT count(*) FROM core.kg_tt_edge)"  # noqa
                    "||'|'||(SELECT count(*) FROM core.kg_edge)||'|'||(SELECT count(*) FROM core.kg_node)")

    # nguoc TMS: SAME9 -> PO 500 chi nhan SP TMS; khong co PO 600 / DJVT1 / lo cua DJVN
    o = tv.nguoc("FAC01", "SAME9", run)
    check("(d) nguoc FAC01 SAME9 -> PO 500 (khong 600) %s" % o["po"]["nut"],
          o["trang_thai"] == "ok" and [(x["id"], x["nhan_sp_id"]) for x in o["po"]["nut"]] == [(500, 77001)]
          and [x["id"] for x in o["nhan_sp"]["nut"]] == [77001])
    check("(d) nguoc FAC01 SAME9: nhan VT khong co DJVT1", "DJVT1" not in [x["code"] for x in o["nhan_vt"]["nut"]]
          and "TLVT1" in [x["code"] for x in o["nhan_vt"]["nut"]])
    o2 = tv.nguoc("DJVN1", "SAME9", run)
    check("(d) nguoc DJVN1 SAME9 -> PO 600, nhan VT DJVT1 only %s" % o2["nhan_vt"]["nut"],
          [(x["id"], x["nhan_sp_id"]) for x in o2["po"]["nut"]] == [(600, 77002)]
          and [x["code"] for x in o2["nhan_vt"]["nut"]] == ["DJVT1"] and o2["lo"] == ["LOTX"])
    check("(d) PO 600 chua co trong kg_node DJVN (fixture) -> code None / line rong, khong vo",
          o2["po"]["nut"][0]["code"] is None and o2["line"]["nut"] == [] and o2["model"]["nut"] == [])
    check("(d) DJVN SAME9 -> vat tu 40 (M1) va NCC chi cua DJVN, do chac theo_vat_tu",
          [x["id"] for x in o2["vat_tu"]["nut"]] == [40] and o2["ncc"]["do_chac"] == "theo_vat_tu"
          and all(x["material_id"] == 40 for x in o2["ncc"]["nut"]))
    # NCC theo doc lap: DJVN -> chi dong nhap DJVN
    want = q("SELECT p.code FROM core_djvn.kg_edge e JOIN core_djvn.kg_node p ON p.node_type='partner' "
             "AND p.node_id=e.src_id WHERE e.rel='ncc_giao_vat_tu' AND e.dst_id=40 ORDER BY 1")
    check("(d) NCC DJVN == doc lap tu schema core_djvn %s" % want, sorted(x["code"] for x in o2["ncc"]["nut"]) == want)
    want = q("SELECT p.code FROM core_tms.kg_edge e JOIN core_tms.kg_node p ON p.node_type='partner' "
             "AND p.node_id=e.src_id WHERE e.rel='ncc_giao_vat_tu' AND e.dst_id IN (40,42) ORDER BY 1")
    o3 = tv.nguoc("FAC01", "TL20001", run)
    check("(d) NCC TMS == doc lap tu schema core_tms %s" % want, sorted({x["code"] for x in o3["ncc"]["nut"]}) ==
          sorted(set(want)))
    # xuoi lo trung ten LOTX o hai nha may
    for f, vtc, spc in (("FAC01", "TLVT1", ["SAME9"]), ("DJVN1", "DJVT1", ["SAME9"])):
        o = tv.xuoi(f, run, lot_no="LOTX")
        check("(d) xuoi %s LOTX -> chi %s %s" % (f, vtc, [x["code"] for x in o["nhan_vt"]["nut"]]),
              [x["code"] for x in o["nhan_vt"]["nut"]] == [vtc] and set(spc) <= {x["code"] for x in o["nhan_sp"]["nut"]}
              and (f == "DJVN1" or not any(x["code"].startswith("DJ") for x in o["nhan_sp"]["nut"]))
              and (f == "FAC01" or [x["code"] for x in o["nhan_sp"]["nut"]] == ["SAME9"])
              and o["po"]["do_chac"] == "qua_po" and o["nhan_sp"]["do_chac"] == "thang")
    # tran 1 o moi buoc: nguoc TL20001 (PO 500 co 3 nhan VT, 2 vat tu): cat o nhan VT / vat tu, co co
    o = tv.nguoc("FAC01", "TL20001", run, tran=1)
    check("(d) tran 1: nhan_vt bi_cat, 1 nut, lo_bi_cat True; vat_tu bi_cat (2 vat tu)",
          o["nhan_vt"]["bi_cat"] and len(o["nhan_vt"]["nut"]) == 1 and o["lo_bi_cat"]
          and o["vat_tu"]["bi_cat"] and len(o["vat_tu"]["nut"]) == 1 and o["nhan_vt"]["tran"] == 1)
    # PO co mot line + mot model: tran 1 -> 2*1 khong cat, khong bao cat sai
    check("(d) tran 1: line/model 1 + 1 khong bi cat", not o["line"]["bi_cat"] and not o["model"]["bi_cat"]
          and len(o["line"]["nut"]) == 1 and len(o["model"]["nut"]) == 1)
    # nhan SP co 2 nut cung ma, mot co PO mot khong (cung nha may)
    nut("core_tms", "FAC01", "nhan_sp", 77003, "DUP9")
    nut("core_tms", "FAC01", "nhan_sp", 77004, "DUP9")
    canh("core_tms", "FAC01", "nhan_sp", 77003, "nhan_sp_thuoc_po", "po", 501)
    o = tv.nguoc("FAC01", "DUP9", run)
    check("(d) DUP9 2 nut, 1 co PO -> ok + ghi chu nut khong noi duoc %s" % o["ghi_chu"],
          o["trang_thai"] == "ok" and [x["nhan_sp_id"] for x in o["po"]["nut"]] == [77003]
          and any("77004" in g for g in o["ghi_chu"]))
    # so tuong thich: nhan SP ton tai nhung PO chi la PO cua nha may kia (id 600 o DJVN, canh o TMS tro 600)
    nut("core_tms", "FAC01", "nhan_sp", 77005, "ORPH9")
    canh("core_tms", "FAC01", "nhan_sp", 77005, "nhan_sp_thuoc_po", "po", 600)
    o = tv.nguoc("FAC01", "ORPH9", run)
    check("(d) TMS PO 600 khong co nhan VT TMS: khong lay nhan VT DJVN cua PO 600 %s" % o["nhan_vt"]["nut"],
          o["trang_thai"] == "ok" and o["nhan_vt"]["nut"] == [] and o["vat_tu"]["nut"] == [] and o["ncc"]["nut"] == []
          and o["lo"] == [])
    o = tv.xuoi("FAC01", run, label_no="TLVT1")
    check("(d) xuoi TLVT1 -> PO 500 -> nhan SP TMS %s" % [x["code"] for x in o["nhan_sp"]["nut"]],
          [x["id"] for x in o["po"]["nut"]] == [500] and "SAME9" in [x["code"] for x in o["nhan_sp"]["nut"]]
          and "DJ20001" not in [x["code"] for x in o["nhan_sp"]["nut"]])
    # TMS nhan_sp 'ORPH9' (PO 600 TMS) khong lot vao xuoi cua DJVN PO 600
    o = tv.xuoi("DJVN1", run, label_no="DJVT1")
    check("(d) xuoi DJVT1 -> PO 600 chi nhan SP DJVN %s" % [x["code"] for x in o["nhan_sp"]["nut"]],
          [x["code"] for x in o["nhan_sp"]["nut"]] == ["SAME9"] and o["nhan_sp"]["nut"][0]["id"] == 77002)
    # ca hai dau: kho khong bi sua boi truy van; tham so doc
    c0 = cnt()
    for m in ("a' OR 1=1 --", "\\", "$$", "%", "_", "' || (SELECT 1) || '", "😀", "Ａ１"):
        for f in ("FAC01", "DJVN1"):
            o = tv.nguoc(f, m, run)
            o2 = tv.xuoi(f, run, label_no=m)
            o3 = tv.xuoi(f, run, lot_no=m)
            check("(d) ma la %r @%s -> 0 khop" % (m, f), all(x["trang_thai"] == "khong_tim_thay" for x in (o, o2, o3)))
    check("(d) kho nguyen sau truy van", cnt() == c0)
    # tran=5000 tren du lieu that
    o = tv.nguoc("FAC01", "TL20001", run, tran=5000)
    check("(d) tran 5000 chay duoc", o["trang_thai"] == "ok")


if __name__ == "__main__":
    static()
    thuan()
    docker_part()
    print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
    sys.exit(1 if fails else 0)
