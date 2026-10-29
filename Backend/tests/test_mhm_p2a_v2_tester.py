# -*- coding: utf-8 -*-
"""MHM-P2a vong 2 - tester S3 (doc lap) - sun/MHM-P2a-s3c d887e236.

Y: moi cot FK/PK cua cay KG (phia CON lan phia CHA) phai lay tu luoc do A, khong con danh sach viet tay.
  Y. Y het 16b89d6c: dau van tay (sha256) KG_TREE / KG_NODE_SOURCE / CATALOG_UNIQUE / SQL kg_edge FAC01 + DJVN1, do bang
     CHINH script nay chay tren worktree 16b89d6c (khong phai chep tay cua coder).
  P. Doi ten NHAT QUAN mot cot PK trong A (id nut hoac cot nha may) -> KG_TREE o 3 / 8, KG_NODE_SOURCE, CATALOG_UNIQUE,
     KG_TREE_NHA_MAY va dieu kien `(y.<id>, y.<nha may>)` trong SQL kg_edge phai THEO A, cho >= 3 nut moi muc.
  B. A thieu / hong khoa (khong co PK, rong, 2 cot, lech giua nha may, khong co trong cot, bang mat o 1 nha may) ->
     MoHinhMienLoi nhac ten loai / bang, khong im lang chon bua. Nut ngoai cay (material, symptom, equipment) va bang
     CATALOG cung vay.
  Q. quet_luoc_do: PK thieu / ghep / 2 cot nha may; FK tro UNIQUE khac PK, cha khong co PK -> fk_lech_khoa nhac ra.
  M. Dot bien: sua MA ve viet tay (7 cho) tren ban sao Backend -> bo Y/P/B (P2AV2T_CON=1) phai DO; sua A (1 cho) -> DO.
  E. Dau-cuoi: tests/test_mhm_p2a_chat.py (cau chat -> POST /analyze) tren ban sao Backend: A that -> DAT; A hong khoa
     (process mat PK) -> khong chay yen, nhac MoHinhMienLoi.
Chay tu Backend:  python tests/test_mhm_p2a_v2_tester.py   (P2AV2T_CON=1: chi Y/P/B/Q, bo M/E). Khong DB / Groq / MES.
"""
import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
from app.dw import build_core as bc  # noqa: E402
from app.dw import mo_hinh_mien as mhm  # noqa: E402
from app.dw import quet_luoc_do as qld  # noqa: E402

LA_CON = os.environ.get("P2AV2T_CON") == "1"
fails = 0
total = 0


def check(name, cond, chi_tiet=""):
    global fails, total
    total += 1
    if cond:
        print("ok  ", name)
    else:
        fails += 1
        print("SAI ", name, ("| " + str(chi_tiet)[:400]) if chi_tiet != "" else "")


TAM = tempfile.mkdtemp(prefix="sun_p2av2t_")
DUONG_A = os.path.join(BACKEND, "app", "config", "luoc_do_mes.json")
A = json.load(open(DUONG_A, encoding="utf-8"))
NM = sorted(A["nha_may"])
SO_THU_TU = [0]


def sha(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def lc(a, nm, loai):
    return a["nha_may"][nm]["loai_cap"]["t_md_" + loai]


def nap(sua, ten="a"):
    """Ban sao A -> sua(a) -> ghi mkdtemp -> nap_b. -> (b, None) | (None, thong diep MoHinhMienLoi)."""
    a = copy.deepcopy(A)
    sua(a)
    SO_THU_TU[0] += 1
    p = os.path.join(TAM, "%s_%d.json" % (re.sub(r"\W+", "_", ten)[:40], SO_THU_TU[0]))
    json.dump(a, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    try:
        return mhm.nap_b(duong_a=p), None
    except mhm.MoHinhMienLoi as e:
        return None, str(e)


def doi_ten(loai, truong, moi, nm_list=None):
    """Doi ten NHAT QUAN (moi nha may) cot PK `truong` ('khoa' | 'khoa_nha_may') cua t_md_<loai>: ca trong truong lan trong `cot`."""
    def sua(a):
        for nm in (nm_list or NM):
            v = lc(a, nm, loai)
            cu = v[truong][0]
            v[truong] = [moi]
            v["cot"] = sorted([moi if c == cu else c for c in v["cot"]])
    return sua


def sinh_het(b):
    """Moi thu build_core sinh tu A: -> dict. SQL kg_edge dung KG_TREE / KG_TREE_NHA_MAY cua b (monkeypatch roi tra lai)."""
    ns = mhm.sinh_node_source(b, bc.KG_NODE_KHAI)
    tree = mhm.sinh_kg_tree(b, ns)
    nmay = mhm.sinh_kg_nha_may(b)
    cat = mhm.khoa_cac_bang(b, bc.CATALOG_KHAI)
    cu = (bc.KG_TREE, bc.KG_TREE_NHA_MAY)
    bc.KG_TREE, bc.KG_TREE_NHA_MAY = tree, nmay
    try:
        sql = {f: bc._kg_edge_src_sql(f, None, "2026-01-31") for f in ("FAC01", "DJVN1")}
    finally:
        bc.KG_TREE, bc.KG_TREE_NHA_MAY = cu
    return {"ns": ns, "tree": tree, "nmay": nmay, "cat": cat, "sql": sql}


def dk_cha(sql, bang_cha):
    """Cap cot phia cha trong `FROM public.<bang_cha> y WHERE (y.<id>, y.<nha may>) =` cua SQL (moi lan xuat hien)."""
    return set(re.findall(r"FROM public\.%s y WHERE \(y\.(\w+), y\.(\w+)\) = " % bang_cha, sql))


# ======================================================================================================== Y. y het 16b89d6c
# Dau van tay do tren worktree 16b89d6c (KG_TREE, KG_NODE_SOURCE, CATALOG_UNIQUE, SQL _kg_edge_src_sql(.., None, '2026-01-31')).
b0, l0 = nap(lambda a: None, "goc")
check("Y nap_b A + B repo khong loi", b0 is not None, l0)
if b0 is not None:
    S0 = sinh_het(b0)
    HASH_CU = {
        "KG_TREE": "f8893ccd93b371d33be07d8ee13f3ab919192446da3592068d35bcbb8277184e",
        "NS": "e1b7670bdb89d94704c79a825e922fdd82d8322f257b5dfd6689c751e7bac482",
        "CAT": "ceb6100f867aa232294030ecf8fb341d411a337e2db7146859c7dd1fd83527cd",
        # MUSE-42-NO (GHIM-CU): FAC01/DJVN1 updated from 16b89d6c values by MHM-B1-LOC,
        # which added factory WHERE to org-tree edges in _kg_edge_src_sql; KG_TREE, NS
        # and CAT hashes are unchanged, so only the B1-LOC WHERE is the difference.
        "FAC01": "e119f2c977f3a660c339166f5daf57a97fa8af9f09be08acdcc18da140c999e5",
        "DJVN1": "bb259d786c8dc18d2066f9fd42925cd329a302b9d68235f7afba2685c16a9306",
    }
    # MHM-P2b1: KG them cay moi theo B kg.rel (Kho / Ca ...): dau van tay 16b89d6c do tren PHAN CU (cay to chuc 8 hang dau,
    # 14 nut dau, catalog tru 4 bang cay moi, SQL kg_edge dung KG_TREE[:8]); phan them kiem doi chieu DDL o test_mhm_p2b1.
    # t_md_detail_time bo (chu SP chot Q3=b 24/10, MHM-P2b1: detail_time KHONG vao KG) -> 4 bang cay moi
    BANG_MOI = ("t_md_stock", "t_md_zone", "t_md_work_form", "t_md_shift_info")
    _cu = (bc.KG_TREE, bc.KG_TREE_NHA_MAY)
    bc.KG_TREE, bc.KG_TREE_NHA_MAY = S0["tree"][:8], S0["nmay"]
    try:
        sql_cu = {f: bc._kg_edge_src_sql(f, None, "2026-01-31") for f in ("FAC01", "DJVN1")}
    finally:
        bc.KG_TREE, bc.KG_TREE_NHA_MAY = _cu
    check("Y KG_TREE phan to chuc == 16b89d6c (sha256), co cay moi phia sau",
          sha([list(x) for x in S0["tree"][:8]]) == HASH_CU["KG_TREE"] and len(S0["tree"]) > 8)
    check("Y KG_NODE_SOURCE phan cu == 16b89d6c (sha256)", sha([list(x) for x in S0["ns"][:14]]) == HASH_CU["NS"])
    check("Y CATALOG_UNIQUE tru 4 bang cay moi == 16b89d6c (sha256)",
          sha([list(x) for x in S0["cat"] if x[0] not in BANG_MOI]) == HASH_CU["CAT"]
          and [x[0] for x in S0["cat"][-4:]] == list(BANG_MOI))
    for f in ("FAC01", "DJVN1"):
        check("Y SQL kg_edge %s (bo cay moi) == 16b89d6c (sha256), ban day du dai hon" % f,
              sha(sql_cu[f]) == HASH_CU[f] and len(S0["sql"][f]) > len(sql_cu[f]))
    check("Y build_core.* import == sinh lai tu A (khong con bien thu hai)",
          (bc.KG_TREE, bc.KG_NODE_SOURCE, bc.CATALOG_UNIQUE, bc.KG_TREE_NHA_MAY) == (S0["tree"], S0["ns"], S0["cat"], S0["nmay"]))

    # ================================================================================================== P. theo A khi A doi
    # Muc 1+2 (cot phia cha, nap_b lay id cha + cot nha may cha): doi ten PK id cua nut CHA, >= 3 nut khac nhau
    CHA = [("plant", "plant_id", "plant_id_moi", "t_md_plant"), ("team", "team_id", "team_id_moi", "t_md_team"),
           ("process", "process_id", "process_id_moi", "t_md_process"),
           ("work_station", "workstation_id", "ws_id_moi", "t_md_work_station")]
    for loai, cu_id, moi, bang in CHA:
        b, l = nap(doi_ten(loai, "khoa", moi), "id_" + loai)
        if b is None:
            check("P id cha %s doi ten %s -> nap_b theo A" % (loai, moi), False, l)
            continue
        s = sinh_het(b)
        as_cha = [x for x in s["tree"] if x[6] == bang]
        as_con = [x for x in s["tree"] if x[1] == bang]
        ten_kg = {"work_station": "work_station"}.get(loai, loai)
        check("P id cha %s: nap_b._id theo A (%s)" % (loai, moi), b["_id"][loai] == moi, b["_id"])
        check("P id cha %s: KG_TREE o 8 (id cha) cua %d canh con theo A" % (loai, len(as_cha)),
              as_cha and all(x[7] == moi for x in as_cha), as_cha)
        check("P id cha %s: KG_TREE o 3 (id nut khi la con) theo A" % loai, all(x[2] == moi for x in as_con), as_con)
        check("P id cha %s: KG_NODE_SOURCE id nut theo A" % loai,
              [x[2] for x in s["ns"] if x[1] == "public." + bang] == [moi], [x for x in s["ns"] if x[1] == "public." + bang])
        check("P id cha %s: CATALOG_UNIQUE id theo A" % loai, [x[1] for x in s["cat"] if x[0] == bang] == [moi])
        for f in ("FAC01", "DJVN1"):
            check("P id cha %s: SQL kg_edge %s dieu kien cha (y.%s, y.i_factory_code)" % (loai, f, moi),
                  dk_cha(s["sql"][f], bang) == {(moi, "i_factory_code")}, dk_cha(s["sql"][f], bang))
            check("P id cha %s: SQL %s khong con dieu kien cha voi id cu y.%s" % (loai, f, cu_id),
                  ("(y.%s," % cu_id) not in s["sql"][f].split("bom_con")[0].replace("FROM public.t_md_line y", "") or loai == "line", "")
    # Muc 4 (cot nha may cua cha trong SQL) + muc 2: doi ten cot nha may PK
    NMAY = [("plant", "t_md_plant", "plant_fc_moi"), ("line", "t_md_line", "line_fc_moi"),
            ("work_station", "t_md_work_station", "ws_fc_moi"), ("part", "t_md_part", "part_fc_moi")]
    for loai, bang, moi in NMAY:
        b, l = nap(doi_ten(loai, "khoa_nha_may", moi), "nm_" + loai)
        if b is None:
            check("P nha may cha %s doi ten %s -> nap_b theo A" % (loai, moi), False, l)
            continue
        s = sinh_het(b)
        check("P nha may cha %s: nap_b._nha_may theo A" % loai, b["_nha_may"][loai] == moi, b["_nha_may"])
        check("P nha may cha %s: KG_TREE_NHA_MAY theo A" % loai, s["nmay"][loai] == moi, s["nmay"])
        check("P nha may cha %s: CATALOG_UNIQUE cot nha may theo A" % loai,
              [x[2] for x in s["cat"] if x[0] == bang] == [moi])
        for f in ("FAC01", "DJVN1"):
            co = dk_cha(s["sql"][f], bang)
            ok = len(co) == 1 and list(co)[0][1] == moi
            check("P nha may cha %s: SQL kg_edge %s dieu kien cha (y.<id>, y.%s)" % (loai, f, moi), ok, co)
        # phia CON cua cung canh (cot nha may cua cha TRONG bang con, tu canh A) khong bi dong vao: giu nguyen
        check("P nha may cha %s: KG_TREE o 5 (cot nha may cha trong con) khong doi" % loai,
              [x[4] for x in s["tree"]] == [x[4] for x in S0["tree"]])
    # Doi ten dong thoi 2 nut + 2 muc cung luc: moi nut theo A cua rieng no
    def doi_nhieu(a):
        doi_ten("team", "khoa", "t_id")(a)
        doi_ten("team", "khoa_nha_may", "t_fc")(a)
        doi_ten("group", "khoa", "g_id")(a)
    b, l = nap(doi_nhieu, "nhieu")
    if b is not None:
        s = sinh_het(b)
        check("P nhieu cung luc: SQL cha team (t_id, t_fc), cha group (g_id, i_factory_code)",
              dk_cha(s["sql"]["FAC01"], "t_md_team") == {("t_id", "t_fc")} and
              dk_cha(s["sql"]["FAC01"], "t_md_group") == {("g_id", "i_factory_code")},
              (dk_cha(s["sql"]["FAC01"], "t_md_team"), dk_cha(s["sql"]["FAC01"], "t_md_group")))
    else:
        check("P nhieu cung luc nap duoc", False, l)
    # Muc 3 ngoai cay: nut khong thuoc KG_TREE (material, symptom, equipment) cung lay id tu A
    for loai_kg, bang, loai in (("material", "t_md_material_master", "material_master"),
                                ("symptom", "t_md_defect_symptom_detail", "defect_symptom_detail"),
                                ("line", "t_md_line", "line")):
        b, l = nap(doi_ten(loai, "khoa", "id_moi_" + loai), "ns_" + loai)
        if b is None:
            check("P nut %s doi id theo A" % loai_kg, False, l)
            continue
        ns = mhm.sinh_node_source(b, bc.KG_NODE_KHAI)
        check("P KG_NODE_SOURCE nut %s: id theo A (id_moi_%s)" % (loai_kg, loai),
              [x[2] for x in ns if x[0] == loai_kg] == ["id_moi_" + loai], [x for x in ns if x[0] == loai_kg])
    # Dau vao khac: tuple khai tay cho bang ngoai t_md_* van giu (partner, po, loss_cause) - khong bi A ghi de
    check("P bang ngoai t_md_* (partner / po / loss_cause) giu id khai tay, co ly do trong KG_NODE_KHAI",
          {x[0]: x[2] for x in S0["ns"] if not x[1].startswith("public.t_md_")} ==
          {"partner": "i_partner_code_id", "po": "po_id", "loss_cause": "loss_cause_id"})

    # ================================================================================================== B. A thieu / hong khoa
    def sua_loai(loai, ham, nm_list=None):
        def sua(a):
            for nm in (nm_list or NM):
                ham(lc(a, nm, loai), a, nm)
        return sua

    def bo_truong(truong):
        return lambda v, a, nm: v.pop(truong, None)

    def gan(truong, gt):
        return lambda v, a, nm: v.__setitem__(truong, gt)

    def hai_cot(v, a, nm):
        v["khoa"] = v["khoa"] + ["i_rank"]

    def bo_khoi_cot(truong):
        def f(v, a, nm):
            v["cot"] = [c for c in v["cot"] if c not in v[truong]]
        return f

    def mat_bang(v, a, nm):
        del a["nha_may"][nm]["loai_cap"]["t_md_" + CUR[0]]

    def khac_co_san(truong, hau_to):
        def f(v, a, nm):
            kd = sorted(c for c in v["cot"] if c not in v[truong])
            v[truong] = [([c for c in kd if c.endswith(hau_to)] or kd)[0]]
        return f

    CUR = [None]
    BANG_HONG = (
        ("khong co khoa (A cu)", lambda loai: sua_loai(loai, bo_truong("khoa"))),
        ("khoa rong", lambda loai: sua_loai(loai, gan("khoa", []))),
        ("khoa 2 cot khong phai nha may", lambda loai: sua_loai(loai, hai_cot)),
        ("khoa_nha_may rong", lambda loai: sua_loai(loai, gan("khoa_nha_may", []))),
        ("khoa_nha_may 2 cot", lambda loai: sua_loai(loai, gan("khoa_nha_may", ["i_factory_code", "i_rank"]))),
        ("khoa khong co trong cot", lambda loai: sua_loai(loai, bo_khoi_cot("khoa"))),
        ("khoa_nha_may khong co trong cot", lambda loai: sua_loai(loai, bo_khoi_cot("khoa_nha_may"))),
        ("chi DJVN mat khoa", lambda loai: sua_loai(loai, bo_truong("khoa"), ["DJVN"])),
        ("chi DJVN khoa = MOT cot khac CO SAN trong cot (lech TMS)", lambda loai: sua_loai(loai, khac_co_san("khoa", "_id"), ["DJVN"])),
        ("chi DJVN khoa_nha_may = MOT cot khac CO SAN trong cot (lech TMS)", lambda loai: sua_loai(loai, khac_co_san("khoa_nha_may", "factory_code"), ["DJVN"])),
        ("chi DJVN khoa doi ten (lech TMS)", lambda loai: sua_loai(loai, gan("khoa", ["id_lech"]), ["DJVN"])),
        ("chi DJVN khoa_nha_may doi ten (lech TMS)", lambda loai: sua_loai(loai, gan("khoa_nha_may", ["fc_lech"]), ["DJVN"])),
    )
    for loai in ("process", "team", "factory"):
        for ten, mk in BANG_HONG:
            b, l = nap(mk(loai), "%s_%s" % (loai, ten))
            check("B %s: %s -> MoHinhMienLoi nhac '%s'" % (loai, ten, loai), b is None and l and loai in l, l or "nap_b KHONG loi")
    for loai in ("process", "line", "work_station"):
        def mat(a, loai=loai):
            del a["nha_may"]["DJVN"]["loai_cap"]["t_md_" + loai]
        b, l = nap(mat, "matbang_" + loai)
        check("B %s: bang mat o DJVN -> MoHinhMienLoi nhac '%s'" % (loai, loai), b is None and l and loai in l, l or "nap_b KHONG loi")
    # Nut ngoai cay + CATALOG: nap_b qua, sinh_* phai bao
    for loai_kg, loai in (("material", "material_master"), ("symptom", "defect_symptom_detail"), ("equipment", "equipment_id")):
        for ten, mk in (("mat khoa", sua_loai(loai, bo_truong("khoa"))), ("khoa khong trong cot", sua_loai(loai, bo_khoi_cot("khoa"))),
                        ("DJVN lech", sua_loai(loai, gan("khoa", ["id_lech"]), ["DJVN"]))):
            b, l = nap(mk, "ns_hong_%s" % loai)
            if b is None:  # nap_b da bat duoc cung dat yeu cau (loi ro, khong im lang)
                check("B nut %s: %s -> loi ro (nap_b)" % (loai_kg, ten), loai in (l or ""), l)
                continue
            try:
                mhm.sinh_node_source(b, bc.KG_NODE_KHAI)
                r = None
            except mhm.MoHinhMienLoi as e:
                r = str(e)
            check("B nut %s: %s -> sinh_node_source MoHinhMienLoi nhac '%s'" % (loai_kg, ten, loai_kg), r and (loai in r or loai_kg in r), r or "KHONG loi")
    for bang in ("t_md_bom", "t_md_uom", "t_md_bin", "t_md_work_calendar"):
        loai = bang[len("t_md_"):]
        for ten, mk in (("mat khoa", sua_loai(loai, bo_truong("khoa"))), ("mat khoa_nha_may", sua_loai(loai, bo_truong("khoa_nha_may"))),
                        ("khoa 2 cot", sua_loai(loai, hai_cot))):
            b, l = nap(mk, "cat_" + loai)
            if b is None:
                check("B CATALOG %s: %s -> loi ro (nap_b)" % (bang, ten), True)
                continue
            try:
                mhm.khoa_cac_bang(b, bc.CATALOG_KHAI)
                r = None
            except mhm.MoHinhMienLoi as e:
                r = str(e)
            check("B CATALOG %s: %s -> khoa_cac_bang MoHinhMienLoi nhac '%s'" % (bang, ten, loai), r and loai in r, r or "KHONG loi")
    # Khai tay (hai nguon) bi chan
    for ten, kh in (("id khai tay cho t_md_team", tuple((x[0], x[1], "team_id" if x[0] == "team" else x[2]) + tuple(x[3:])
                                                        for x in bc.KG_NODE_KHAI)),):
        try:
            mhm.sinh_node_source(b0, kh)
            r = None
        except mhm.MoHinhMienLoi as e:
            r = str(e)
        check("B %s -> MoHinhMienLoi (hai nguon)" % ten, r and "team" in r, r or "KHONG loi")
    try:
        mhm.khoa_cac_bang(b0, tuple(bc.CATALOG_KHAI) + (("t_md_uom", "i_uom_id", "i_factory_code"),))
        r = None
    except mhm.MoHinhMienLoi as e:
        r = str(e)
    check("B CATALOG khai tay tuple cho bang t_md_* -> MoHinhMienLoi", r and "t_md_uom" in r, r or "KHONG loi")
    # sinh_kg_tree khong de node_source lech A
    ns_lech = tuple((x[0], x[1], "id_tay") + tuple(x[3:]) if x[0] == "process" else x for x in S0["ns"])
    try:
        mhm.sinh_kg_tree(b0, ns_lech)
        r = None
    except mhm.MoHinhMienLoi as e:
        r = str(e)
    check("B sinh_kg_tree: KG_NODE_SOURCE process id lech A -> MoHinhMienLoi", r and "process" in r, r or "KHONG loi")

    # ================================================================================================== Q. quet_luoc_do (PK / FK lech)
    def ddl(*dong):
        return "\n".join(dong) + "\n"
    CT = ("CREATE TABLE public.t_md_cha (\n    cha_id bigint NOT NULL,\n    cha_ma text,\n    i_factory_code text NOT NULL\n);\n"
          "CREATE TABLE public.t_md_con (\n    con_id bigint NOT NULL,\n    cha_id bigint,\n    cha_fc text,\n    i_factory_code text NOT NULL\n);\n")
    PK_CHA = "ALTER TABLE ONLY public.t_md_cha\n    ADD CONSTRAINT pk_cha PRIMARY KEY (cha_id, i_factory_code);\n"
    FK = "ALTER TABLE ONLY public.t_md_con\n    ADD CONSTRAINT fk_con FOREIGN KEY (cha_id, cha_fc) REFERENCES public.t_md_cha(%s);\n"

    def lech(sql):
        bang, fk, khoa = qld.phan_tich_ddl(sql)
        return qld.fk_lech_khoa(fk, khoa), khoa

    r, k = lech(CT + PK_CHA + FK % "cha_id, i_factory_code")
    check("Q FK tro dung PK (id, nha may) -> khong lech; PK doc duoc", r == [] and k.get("t_md_cha") == ["cha_id", "i_factory_code"], (r, k))
    r, _k = lech(CT + PK_CHA + "ALTER TABLE ONLY public.t_md_cha\n    ADD CONSTRAINT u_ma UNIQUE (cha_ma, i_factory_code);\n" + FK % "cha_ma, i_factory_code")
    check("Q FK tro UNIQUE khac PK -> lech, nhac bang cha + PK", len(r) == 1 and "t_md_cha" in r[0] and "cha_id" in r[0], r)
    r, _k = lech(CT + FK % "cha_id, i_factory_code")
    check("Q cha KHONG co PK -> lech '(khong co)'", len(r) == 1 and "khong co" in r[0], r)
    r, _k = lech(CT + "ALTER TABLE ONLY public.t_md_cha\n    ADD CONSTRAINT pk_cha PRIMARY KEY (i_factory_code, cha_id);\n" + FK % "cha_id, i_factory_code")
    check("Q PK khai thu tu khac FK (nha may truoc) -> khong lech (so sanh khong theo thu tu)", r == [], r)
    r, _k = lech(CT + PK_CHA + FK % "cha_id")
    check("Q FK tro 1 cot trong khi PK ghep 2 cot -> lech", len(r) == 1, r)
    check("Q tach_khoa_chinh PK ghep (id, nha may) -> ([id], [nha may])", qld.tach_khoa_chinh(["cha_id", "i_factory_code"]) == (["cha_id"], ["i_factory_code"]))
    check("Q tach_khoa_chinh PK 2 cot nha may -> 2 cot nha may (nap_b se tu choi)",
          qld.tach_khoa_chinh(["x_id", "a_factory_code", "i_factory_code"]) == (["x_id"], ["a_factory_code", "i_factory_code"]))
    check("Q tach_khoa_chinh PK khong co cot nha may -> ([id], [])", qld.tach_khoa_chinh(["x_id"]) == (["x_id"], []))

    # A trong repo: moi nut cua KG_TREE co khoa + khoa_nha_may DUY NHAT, giong nhau o ca hai nha may
    for loai in b0["_id"]:
        v = [(lc(A, nm, loai)["khoa"], lc(A, nm, loai)["khoa_nha_may"]) for nm in NM]
        check("Q A repo %s: khoa + khoa_nha_may moi 1 cot, giong nhau o %s" % (loai, "/".join(NM)),
              all(len(x[0]) == 1 and len(x[1]) == 1 for x in v) and len({json.dumps(x) for x in v}) == 1, v)

# ======================================================================================================== M. dot bien (ban goc)
if not LA_CON:
    d = tempfile.mkdtemp(prefix="sun_p2av2t_m_", dir=TAM)
    dst = os.path.join(d, "Backend")
    shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", ".env*", "chat_test_log_*"))
    env = dict(os.environ, P2AV2T_CON="1")

    def chay_con():
        rr = subprocess.run([sys.executable, "tests/test_mhm_p2a_v2_tester.py"], cwd=dst, capture_output=True, text=True,
                            timeout=900, env=env)
        sai = [x for x in rr.stdout.splitlines() if x.startswith("SAI")]
        return rr.returncode, sai, rr.stderr[-300:]

    rc, sai, err = chay_con()
    check("M ban sao nguyen ven: bo Y/P/B/Q (P2AV2T_CON=1) DAT", rc == 0 and not sai, (sai[:3], err))

    DOT = (
        ("build_core: cot nha may cha trong SQL kg_edge viet cung i_factory_code",
         "app/dw/build_core.py", "pnm=KG_TREE_NHA_MAY[p_t]", 'pnm="i_factory_code"'),
        ("mo_hinh_mien.sinh_kg_tree: id cha lai la ten_loai + _id viet tay",
         "app/dw/mo_hinh_mien.py", 'TIEN_TO + e["cha"], b["_id"][e["cha"]]))', 'TIEN_TO + e["cha"], e["cha"].replace("work_station", "workstation") + "_id"))'),
        ("mo_hinh_mien.sinh_kg_tree: id con viet tay",
         "app/dw/mo_hinh_mien.py", 'TIEN_TO + e["con"], b["_id"][e["con"]], b["_cot_fk"][k]',
         'TIEN_TO + e["con"], e["con"].replace("work_station", "workstation") + "_id", b["_cot_fk"][k]'),
        ("mo_hinh_mien.sinh_node_source: id nut viet tay (loai + _id)",
         "app/dw/mo_hinh_mien.py", 'cot_id, l = _cot_khoa_a(b["_a"], loai, "khoa")', 'cot_id, l = loai + "_id", None'),
        ("mo_hinh_mien.khoa_cac_bang: khoa viet tay (loai + _id, i_factory_code)",
         "app/dw/mo_hinh_mien.py", 'r = [_cot_khoa_a(b["_a"], x[len(TIEN_TO):], t) for t in ("khoa", "khoa_nha_may")]',
         'r = [(x[len(TIEN_TO):] + "_id", None), ("i_factory_code", None)]'),
        ("mo_hinh_mien.sinh_kg_nha_may: cot nha may cha viet cung",
         "app/dw/mo_hinh_mien.py", "return {ten_kg(b, loai): cot for loai, cot in b[\"_nha_may\"].items()}",
         'return {ten_kg(b, loai): "i_factory_code" for loai, cot in b["_nha_may"].items()}'),
        ("mo_hinh_mien._cot_khoa_a: bo kiem khoa co trong cot",
         "app/dw/mo_hinh_mien.py", "return (None, loi) if loi else (cot, _thieu_cot(a, loai, cot, truong))",
         "return (None, loi) if loi else (cot, None)"),
        ("mo_hinh_mien._mot_cot: bo kiem giong nhau giua nha may",
         "app/dw/mo_hinh_mien.py", "if len(ds[0]) != 1 or any(v != ds[0] for v in ds):", "if len(ds[0]) != 1:"),
    )
    for ten, rel, cu, moi in DOT:
        p = os.path.join(dst, rel)
        goc = open(p, encoding="utf-8").read()
        if goc.count(cu) != 1:
            check("M dot bien '%s': doan sua xuat hien dung 1 lan" % ten, False, goc.count(cu))
            continue
        try:
            open(p, "w", encoding="utf-8").write(goc.replace(cu, moi))
            rc, sai, err = chay_con()
        finally:
            open(p, "w", encoding="utf-8").write(goc)
        check("M dot bien '%s' -> bo Y/P/B DO (%d SAI, ma %d)" % (ten, len(sai), rc), rc != 0, err)
    # Dot bien DU LIEU: sua A (khoa process quay ve sai) -> Y phai do
    pa = os.path.join(dst, "app", "config", "luoc_do_mes.json")
    ga = open(pa, encoding="utf-8").read()
    a = json.loads(ga)
    for nm in NM:
        a["nha_may"][nm]["loai_cap"]["t_md_process"]["khoa"] = ["line_id"]
    try:
        json.dump(a, open(pa, "w", encoding="utf-8"), ensure_ascii=False)
        rc, sai, err = chay_con()
    finally:
        open(pa, "w", encoding="utf-8").write(ga)
    check("M dot bien DU LIEU: A khoa process = line_id -> bo Y/P/B DO (%d SAI)" % len(sai), rc != 0 and len(sai) >= 1, err)

    # ================================================================================================ E. dau-cuoi cau chat -> /analyze
    def chat():
        rr = subprocess.run([sys.executable, "tests/test_mhm_p2a_chat.py"], cwd=dst, capture_output=True, text=True, timeout=900)
        return rr.returncode, rr.stdout, rr.stderr

    rc, out, err = chat()
    cuoi = (out.strip().splitlines() or [""])[-1]
    check("E cau chat 'vi sao loi line FC01 thang 9/2026 tang?' -> POST /analyze -> hoi_sau: A that DAT", rc == 0 and cuoi.startswith("DAT"), cuoi + err[-200:])
    a = json.loads(ga)
    for nm in NM:
        del a["nha_may"][nm]["loai_cap"]["t_md_process"]["khoa"]
    try:
        json.dump(a, open(pa, "w", encoding="utf-8"), ensure_ascii=False)
        rc, out, err = chat()
    finally:
        open(pa, "w", encoding="utf-8").write(ga)
    gop = out + err
    check("E cung cau chat tren A mat khoa process -> KHONG chay yen (ma != 0) va nhac MoHinhMienLoi / process",
          rc != 0 and "MoHinhMienLoi" in gop and "process" in gop, (rc, gop[-300:]))
    check("E ... va khong in 'DAT' (khong tra loi bang KG sai)", "\nDAT" not in "\n" + out, out[-200:])

shutil.rmtree(TAM, ignore_errors=True)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
