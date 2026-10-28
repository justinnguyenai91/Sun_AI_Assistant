# -*- coding: utf-8 -*-
"""MHM-P1 (22/10) — tep khai tay B (app/config/mo_hinh_mien.yaml) + KG_TREE SINH tu A + B.
Tai lieu: docs/mo-hinh-mien-20261022.md muc 2, 4, 5.2, 7.

  1. KG_TREE sinh == ban VIET TAY cu (chep nguyen van vao day) tung nut / canh; KG_RELS phan 'chua' va SQL canh cay
     (_kg_edge_src_sql) giong het ban cu -> hanh vi chat khong doi.
  2. Phan THEM: cap plant co trong cay; HQ ao = FAC01 + DJVN1 (= lr.LIVE), bo *_CLOUD, ten vi/en/ko; co la_cuoi
     (final_yn) cho process / tram; loai tram may / nguoi / khong (nguoi + khong: cho P2).
  3. B day du: ten loai 3 ngon ngu, vai tro canh, chi so, luat L1..L5.
  4. Dot bien (ban sao trong tempfile.mkdtemp): B tham chieu loai khong co trong A; bo mot loai khoi A; canh khong co trong A;
     doi cot nha may -> KG_TREE khac cu; mat mot ngon ngu; HQ lech lr.LIVE; bo mot canh cay -> khac cu. Moi cai PHAI do.
  5. MHM-P2a: A (sinh tu backup) GIU cot ma nha may cua cha cho moi canh cay va cot final_yn cua process, o ca TMS lan
     DJVN; B khong khai tay cac cot do. Dot bien: doi ten cot cha trong A -> KG_TREE khac cu; bo final_yn khoi A; B
     tham chieu cot la; DJVN lech TMS; B khai lai cot_nha_may_cha; A ban cu (khong giu cot) -> nap loi.
     (MHM-P2a-v3: ap len cau truc P1 cuoi — B khai `kg.to_chuc.goc`, canh suy tu 'chua'; cot cua canh tu A.)
"""
import copy
import json
import os
import shutil
import sys
import tempfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
from app.dw import build_core as bc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from app.dw import mo_hinh_mien as mhm  # noqa: E402

fails = 0
total = 0


def check(name, cond, chi_tiet=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, chi_tiet)


# Ban VIET TAY cu cua build_core.KG_TREE (commit 2c8caefe), chep nguyen van lam chuan so sanh.
KG_TREE_CU = (
    ("plant", "t_md_plant", "plant_id", "factory_id", "factory_i_factory_code", "factory", "t_md_factory", "factory_id"),
    ("team", "t_md_team", "team_id", "plant_id", "plant_i_factory_code", "plant", "t_md_plant", "plant_id"),
    ("group", "t_md_group", "group_id", "team_id", "team_i_factory_code", "team", "t_md_team", "team_id"),
    ("part", "t_md_part", "part_id", "group_id", "group_i_factory_code", "group", "t_md_group", "group_id"),
    ("line", "t_md_line", "line_id", "part_id", "part_i_factory_code", "part", "t_md_part", "part_id"),
    ("process", "t_md_process", "process_id", "line_id", "line_i_factory_code", "line", "t_md_line", "line_id"),
    ("work_station", "t_md_work_station", "workstation_id", "process_id", "pr_i_factory_code", "process",
     "t_md_process", "process_id"),
    ("equipment", "t_md_equipment_id", "i_equipment_id_id", "i_equipment_workstation_id", "workstation_i_factory_code",
     "work_station", "t_md_work_station", "workstation_id"),
)


def so_voi_cu(tree):
    """-> (nut cu thieu, canh cu thieu, thua) cua mot KG_TREE so voi ban cu."""
    canh = lambda t: {(x[5], x[0]) for x in t}  # noqa: E731
    nut = lambda t: {x[0] for x in t} | {x[5] for x in t}  # noqa: E731
    tree = tree[:len(KG_TREE_CU)]   # MHM-P2b1: cay to chuc dung dau KG_TREE; cay moi (Kho / Thiet bi / Ca) o test_mhm_p2b1
    return (nut(KG_TREE_CU) - nut(tree), canh(KG_TREE_CU) - canh(tree), set(tree) ^ set(KG_TREE_CU))


# ---- 1. KG moi == KG cu ----------------------------------------------------------------------------------------
# MHM-P2b1: KG_TREE = cay to chuc (== ban cu, dung dau, thu tu giu nguyen) + cay moi theo B (kg.rel); cay moi kiem doi
# chieu oracle FK cua DDL backup o test_mhm_p2b1. O day: phan to chuc khong doi tung o, phan sau khong chen loai to chuc.
check("KG_TREE sinh: phan cay to chuc == ban viet tay cu (thu tu, tung o)", bc.KG_TREE[:len(KG_TREE_CU)] == KG_TREE_CU,
      str(bc.KG_TREE))
_loai_tc = {x[0] for x in KG_TREE_CU} | {x[5] for x in KG_TREE_CU}
check("KG_TREE: phan sau cay to chuc khong co canh 'chua' moi vao loai to chuc",
      not {x[0] for x in bc.KG_TREE[len(KG_TREE_CU):] if bc.KG_TREE_RELS[(x[5], x[0])] == "chua"} & _loai_tc,
      bc.KG_TREE[len(KG_TREE_CU):])
nut_t, canh_t, khac = so_voi_cu(bc.KG_TREE)
check("khong thieu nut / canh cu", not nut_t and not canh_t and not khac, (nut_t, canh_t, khac))
check("KG_RELS phan 'chua' giong ban cu",
      tuple((p, "chua", c) for c, _t, _i, _pi, _pf, p, _pt, _pc in KG_TREE_CU) == bc.KG_RELS[:len(KG_TREE_CU)])
sql_moi = bc._kg_edge_src_sql("DJVN1", [bc.KG_TREE_REL])
_goc = bc.KG_TREE
try:
    bc.KG_TREE = KG_TREE_CU
    sql_cu = bc._kg_edge_src_sql("DJVN1", [bc.KG_TREE_REL])
finally:
    bc.KG_TREE = _goc
# MHM-P2b1: SQL cay to chuc giong het ban cu va dung DAU; phan sau la canh cay moi
check("SQL canh cay (_kg_edge_src_sql): ban cu la doan dau giong het", sql_moi.startswith(sql_cu) and len(sql_moi) > len(sql_cu))

# ---- 2. phan THEM ----------------------------------------------------------------------------------------------
check("cap plant nam giua factory va team", ("factory", "plant") in {(x[5], x[0]) for x in bc.KG_TREE}
      and ("plant", "team") in {(x[5], x[0]) for x in bc.KG_TREE})
check("HQ ma 'HQ'", bc.KG_HQ["ma"] == "HQ")
check("HQ = TMS + DJVN = lr.LIVE (FAC01, DJVN1)", set(bc.KG_HQ["nha_may"]) == set(lr.LIVE.values()) == {"FAC01", "DJVN1"})
check("HQ bo *_CLOUD, khong co ma nao *_CLOUD", bc.KG_HQ["bo"] == ("*_CLOUD",)
      and not any(m.endswith("_CLOUD") for m in bc.KG_HQ["nha_may"]))
check("HQ ten vi/en/ko", bc.KG_HQ["ten_vi"] == ("toàn công ty",) and bc.KG_HQ["ten_en"] == ("company-wide",)
      and bc.KG_HQ["ten_ko"] == ("전사",))
check("la_cuoi: process cot final_yn='Y'; tram = tu process va khong co may",
      bc.KG_LA_CUOI["process"] == {"cot": "final_yn", "gia_tri": "Y"}
      and bc.KG_LA_CUOI["work_station"] == {"tu_cap_cha": "process", "va_khong_co": ["equipment_id"]})
check("loai tram: may / nguoi / khong; nguoi + khong CHO P2 (chua doan)",
      set(bc.KG_LOAI_TRAM) == {"may", "nguoi", "khong"} and bc.KG_LOAI_TRAM["nguoi"]["trang_thai"] == "cho_P2"
      and bc.KG_LOAI_TRAM["khong"]["trang_thai"] == "cho_P2" and "trang_thai" not in bc.KG_LOAI_TRAM["may"])

# ---- 3. B day du -----------------------------------------------------------------------------------------------
b = bc.MO_HINH_MIEN
# DOI VI TAI LIEU (khong phai de test xanh): 22/10 chu SP duyet cay Ca (work_form, detail_time) va nhan loi bat buoc ten cho
# MOI loai B dung (material_group, material_master) -> 15 + 4 = 19 loai co ten. chu SP chot Q3=b 24/10 (MHM-P2b1): detail_time KHONG vao KG, gio nghi la thuoc tinh cua ca -> bo
# canh shift_info -> detail_time va ten loai detail_time: 18 loai.
check("ten_loai co 18 loai, du 3 ngon ngu", len(b["ten_loai"]) == 18 and all(
    v.get(n) for v in b["ten_loai"].values() for n in mhm.NGON_NGU))
# DOI VI TAI LIEU: cay Ca work_form -> shift_info -> detail_time them 2 canh 'chua' (tai lieu dau trang, ban duyet 22/10).
# chu SP chot Q3=b 24/10 (MHM-P2b1): detail_time KHONG vao KG, gio nghi la thuoc tinh cua ca -> cay Ca chi con work_form -> shift_info: 11 chua.
check("vai tro canh: 11 chua / 3 phan loai / 2 tham chieu", (len(b["vai_tro_canh"]["chua"]), len(b["vai_tro_canh"]["phan_loai"]),
      len(b["vai_tro_canh"]["tham_chieu"])) == (11, 3, 2))
check("chi so: 9 dong", len(b["chi_so"]) == 9)
# DOI VI TAI LIEU: muc 2.4 ban duyet 22/10 co luat 6 (phan tu moi trong ngay).
check("luat: L1..L6", [x["ma"] for x in b["luat"]] == ["L1", "L2", "L3", "L4", "L5", "L6"])

# ---- 5. MHM-P2a: A giu cot, B chi tham chieu ------------------------------------------------------------------
A = mhm.nap_a()
B_THO = yaml.safe_load(open(mhm.DUONG_B, encoding="utf-8"))
for x in KG_TREE_CU:
    con, cha = x[1], x[6]
    for nm in ("TMS", "DJVN"):
        e = [c for c in A["nha_may"][nm]["canh"] if (c["con"], c["cha"]) == (con, cha)]
        check("A %s giu cot nha may cua cha %s -> %s = %s (ban viet tay cu)" % (nm, cha, con, x[4]),
              len(e) == 1 and e[0].get("cot_nha_may") == [x[4]] and e[0].get("cot") == [x[3]], e)
for nm in ("TMS", "DJVN"):
    check("A %s giu cot cua t_md_process, co final_yn" % nm,
          "final_yn" in (A["nha_may"][nm]["loai_cap"]["t_md_process"].get("cot") or []))
check("B khong khai tay cot_nha_may_cha (lay tu A)",
      "cot_nha_may_cha" not in B_THO["kg"]["to_chuc"] and "cot_nha_may_cha" not in json.dumps(B_THO))

# ---- 4. dot bien -----------------------------------------------------------------------------------------------
tmp = tempfile.mkdtemp()
try:
    def ban_sao(ten, sua_b=None, sua_a=None):
        thu = tempfile.mkdtemp(dir=tmp)
        jb, ja = os.path.join(thu, "b.yaml"), os.path.join(thu, "a.json")
        shutil.copy(mhm.DUONG_B, jb)
        shutil.copy(mhm.DUONG_A, ja)
        if sua_b:
            d = yaml.safe_load(open(jb, encoding="utf-8"))
            sua_b(d)
            yaml.safe_dump(d, open(jb, "w", encoding="utf-8"), allow_unicode=True)
        if sua_a:
            d = json.load(open(ja, encoding="utf-8"))
            sua_a(d)
            json.dump(d, open(ja, "w", encoding="utf-8"), ensure_ascii=False)
        return jb, ja

    # goc: ban sao khong sua phai nap duoc va ra dung KG_TREE cu
    jb, ja = ban_sao("goc")
    bb = mhm.nap_b(jb, ja)
    check("ban sao khong sua nap duoc, KG_TREE == bc.KG_TREE, phan to chuc == cu",
          mhm.sinh_kg_tree(bb, bc.KG_NODE_SOURCE) == bc.KG_TREE and bc.KG_TREE[:len(KG_TREE_CU)] == KG_TREE_CU)

    def do_loi(ten, sua_b=None, sua_a=None, mong=None):
        jb, ja = ban_sao(ten, sua_b, sua_a)
        try:
            mhm.nap_b(jb, ja)
        except mhm.MoHinhMienLoi as e:
            check("dot bien %s: loi ro rang" % ten, mong is None or mong in str(e), str(e)[:200])
            return
        check("dot bien %s: PHAI nap loi" % ten, False, "khong loi")

    def b_loai_la(d):
        d["vai_tro_canh"]["chua"][6]["con"] = "tram_khong_co"
    do_loi("B tham chieu loai khong co trong A", sua_b=b_loai_la, mong="tram_khong_co")

    def a_bo_loai(d):
        for nm in d["nha_may"].values():
            nm["loai_cap"].pop("t_md_work_station")
    do_loi("bo loai work_station khoi A", sua_a=a_bo_loai, mong="work_station")

    def b_canh_la(d):
        d["vai_tro_canh"]["chua"].append({"cha": "line", "con": "plant"})
    do_loi("canh khong co trong A (line->plant)", sua_b=b_canh_la, mong="line -> plant")

    def b_thieu_ko(d):
        del d["ten_loai"]["plant"]["ten_ko"]
    do_loi("thieu ten_ko cua plant", sua_b=b_thieu_ko, mong="ten_ko")

    def a_chi_mot_nha_may_mat_canh(d):
        d["nha_may"]["DJVN"]["canh"] = [e for e in d["nha_may"]["DJVN"]["canh"]
                                        if not (e["cha"] == "t_md_plant" and e["con"] == "t_md_team")]
    do_loi("A DJVN mat canh plant->team", sua_a=a_chi_mot_nha_may_mat_canh, mong="DJVN")

    def canh_a(d, nm, con, cha):
        return [e for e in d["nha_may"][nm]["canh"] if (e["con"], e["cha"]) == (con, cha)][0]

    # doi cot nha may (MHM-P2a: o A, nhu MES doi ten cot) -> nap duoc nhung KG_TREE phai KHAC cu (test so sanh cu bat)
    def a_doi_cot(d):
        for nm in d["nha_may"]:
            canh_a(d, nm, "t_md_work_station", "t_md_process")["cot_nha_may"] = ["process_i_factory_code"]
            # MES doi ten cot thi bang con cung mang ten moi (MHM-P2a vong 2: cot canh phai nam trong cot cua A)
            cot = d["nha_may"][nm]["loai_cap"]["t_md_work_station"]["cot"]
            cot[cot.index("pr_i_factory_code")] = "process_i_factory_code"
    jb, ja = ban_sao("doi cot", sua_a=a_doi_cot)
    t = mhm.sinh_kg_tree(mhm.nap_b(jb, ja), bc.KG_NODE_SOURCE)
    check("dot bien doi ten cot nha may cua cha trong A: KG_TREE khac cu", t != bc.KG_TREE and any(so_voi_cu(t)))
    check("dot bien doi ten cot nha may cua cha trong A: KG_TREE mang ten moi",
          any(x[4] == "process_i_factory_code" for x in t))

    def a_bo_final_yn(d):
        d["nha_may"]["TMS"]["loai_cap"]["t_md_process"]["cot"].remove("final_yn")
    do_loi("bo final_yn khoi t_md_process cua A (TMS)", sua_a=a_bo_final_yn, mong="'final_yn' khong co trong A (TMS)")

    def b_cot_la(d):
        d["kg"]["la_cuoi"]["process"]["cot"] = "cot_la_xyz"
    do_loi("B la_cuoi tham chieu cot la", sua_b=b_cot_la, mong="cot_la_xyz")

    def a_djvn_lech(d):
        canh_a(d, "DJVN", "t_md_line", "t_md_part")["cot_nha_may"] = ["part_factory_code"]
    do_loi("A DJVN lech TMS cot nha may cua cha", sua_a=a_djvn_lech, mong="DJVN ['part_factory_code']")

    def a_nhieu_cot(d):
        for nm in d["nha_may"]:
            canh_a(d, nm, "t_md_line", "t_md_part")["cot_nha_may"].append("x_factory_code")
    do_loi("A canh co hai cot nha may", sua_a=a_nhieu_cot, mong="khong duy nhat")

    # MHM-P2a-v3: cau truc P1 cuoi (kg.to_chuc) — khai lai cot nha may cua cha o B, du dung gia tri A, van loi (hai nguon)
    def b_khai_lai(d):
        d["kg"]["to_chuc"]["cot_nha_may_cha"] = {"process": "pr_i_factory_code"}
    do_loi("B khai lai cot_nha_may_cha (hai nguon)", sua_b=b_khai_lai, mong="cot_nha_may_cha")

    def a_ban_cu(d):
        for nm in d["nha_may"].values():
            for e in nm["canh"]:
                e.pop("cot_nha_may", None)
            for v in nm["loai_cap"].values():
                v.pop("cot", None)
    do_loi("A ban cu (truoc P2a, khong giu cot)", sua_a=a_ban_cu, mong="khong giu")

    # bo cot nha may cua cha o mot canh cay (A) -> nap_b tu choi va chi dung canh (truoc P2a: bo cot o B)
    def a_bo_canh(d):
        for nm in d["nha_may"]:
            canh_a(d, nm, "t_md_team", "t_md_plant")["cot_nha_may"] = []
    jb, ja = ban_sao("bo canh", sua_a=a_bo_canh)
    try:
        mhm.nap_b(jb, ja)
        e_bo = None
    except mhm.MoHinhMienLoi as ex:
        e_bo = str(ex)
    check("dot bien bo canh plant->team: nap_b bao thieu canh", e_bo is not None and "plant -> team" in e_bo, e_bo)

    # HQ lech lr.LIVE
    def b_hq(d):
        d["hq"]["nha_may"] = {"TMS": "FAC01"}
    # DOI VI loader (khong phai de test xanh): truoc day nap_b cho lot, test doc ra HQ lech; nay nap_b la tang kiem hop le
    # nen HQ lech lr.LIVE phai bi tu choi ngay luc nap (xem muc 5.1).
    jb, ja = ban_sao("hq", sua_b=b_hq)
    try:
        mhm.nap_b(jb, ja)
        check("dot bien HQ chi TMS: nap_b tu choi", False, "khong loi")
    except mhm.MoHinhMienLoi as e:
        check("dot bien HQ chi TMS: nap_b tu choi (lech lr.LIVE)", "hq.nha_may" in str(e), str(e)[:200])

    # ---- 5. vong sua 2 (tester KHONG DUYET): nap_b la tang so huu viec kiem hop le cua B --------------------------
    def nap_loi(sua_b=None, sua_a=None):
        jb, ja = ban_sao("x", sua_b, sua_a)
        try:
            mhm.nap_b(jb, ja)
        except mhm.MoHinhMienLoi as e:
            return str(e)
        return None

    def _dat(d, duong, gt):
        """Dat gia tri `gt` tai `duong` (list khoa / chi so) cua dict B `d`; duong rong = thay ca B."""
        cha = d
        for k in duong[:-1]:
            cha = cha[k]
        cha[duong[-1]] = gt

    def phai_loi(ten, sua_b=None, sua_a=None, mong=None):
        e = nap_loi(sua_b, sua_a)
        check("vong2 %s: nap_b PHAI bao loi" % ten, e is not None and (mong is None or mong in e), e)

    # 5.1 HQ = lr.LIVE (tai lieu muc 4: FAC01 + DJVN1, bo *_CLOUD) — nap_b phai bat khi lech
    phai_loi("hq thieu DJVN1", lambda d: d["hq"].update(nha_may={"TMS": "FAC01"}), mong="hq.nha_may")
    phai_loi("hq them ma *_CLOUD", lambda d: d["hq"].update(nha_may={"TMS": "FAC01", "DJVN": "DJVN1", "CLOUD": "FAC01_CLOUD"}), mong="hq.nha_may")
    phai_loi("hq doi ma DJVN1 -> DJVN2", lambda d: d["hq"].update(nha_may={"TMS": "FAC01", "DJVN": "DJVN2"}), mong="hq.nha_may")
    phai_loi("hq doi nguon TMS <-> DJVN", lambda d: d["hq"].update(nha_may={"TMS": "DJVN1", "DJVN": "FAC01"}),
             mong="hq.nha_may")

    # 5.2 MOI loai ma B dung o BAT KY dau (canh, phan loai, tham chieu, chi so, luat, kg.*) phai co ten vi/en/ko.
    #     Tap loai dung tinh DOC LAP voi loader: duyet moi chuoi trong cac muc co loai.
    def loai_dung(d):
        s = set()
        for vai in d["vai_tro_canh"].values():
            for e in vai:
                s |= {e["cha"], e["con"]}
        for v in d["chi_so"].values():
            s |= set(v["cap_thap_nhat"]) | set(v["cap_loc_api"])
        for lu in d["luat"]:
            s |= set(lu.get("cap") or [])
        s |= {d["kg"]["to_chuc"]["goc"]}
        s |= set(d["kg"]["ten_loai_kg"])
        for k, v in d["kg"]["la_cuoi"].items():
            s |= {k, v.get("tu_cap_cha")} | set(v.get("va_khong_co") or [])
        return s - {None}

    b_that = yaml.safe_load(open(mhm.DUONG_B, encoding="utf-8"))
    dung = loai_dung(b_that)
    check("B that: moi loai dung deu co ten_loai", dung <= set(b_that["ten_loai"]), sorted(dung - set(b_that["ten_loai"])))
    check("B that: ten_loai khong thua loai nao khong dung", set(b_that["ten_loai"]) <= dung,
          sorted(set(b_that["ten_loai"]) - dung))
    for k in sorted(dung):
        phai_loi("bo ten_loai.%s (loai B dung)" % k, lambda d, k=k: d["ten_loai"].pop(k, None), mong=k)
    # loai chi dung o 1 cho duy nhat, khong o canh chua: chi so / luat / kg.ten_loai_kg
    phai_loi("loai chi dung o chi_so co ten rong", lambda d: d["ten_loai"]["shift_info"].update(ten_ko=[]), mong="ten_ko")

    # 5.3 `cap:` cua luat phai dung nghia: luat khai cay (goc) no noi toi; moi cap nam trong cay do (canh 'chua')
    # vong 3: bo "L4 cap shift_info -> line", "L1 thieu cay", "L4 cay la loai khong co": khoa `cay` da bo (goc cay suy tu canh 'chua'),
    # "cap=line" la hop le theo cay nen loader khong con quyet duoc; phan "cap dung nhu tai lieu" do kiem_b / LUAT_CAP_DOC cua tester giu.
    phai_loi("L1 them equipment_group (khong trong cay to chuc)",
             lambda d: d["luat"][0].update(cap=d["luat"][0]["cap"] + ["equipment_group"]), mong="equipment_group")

    # 5.4 mot canh chi mang MOT vai tro
    phai_loi("canh stock->line vua tham_chieu vua chua",
             lambda d: d["vai_tro_canh"]["chua"].append({"cha": "stock", "con": "line"}), mong="stock -> line")
    phai_loi("canh equipment_code->equipment_id vua phan_loai vua tham_chieu",
             lambda d: d["vai_tro_canh"]["tham_chieu"].append({"cha": "equipment_code", "con": "equipment_id"}),
             mong="equipment_code -> equipment_id")
    phai_loi("canh khai hai lan trong cung vai tro",
             lambda d: d["vai_tro_canh"]["chua"].append(dict(d["vai_tro_canh"]["chua"][0])), mong="factory -> plant")

    # 5.5 L4 tach hai truc ngay (muc 2.4/8 cau 5): chi so sx 06:00 (gio lay tu Factory Configuration), kho / mua hang lich
    l4 = {x["ma"]: x for x in b_that["luat"]}["L4"]
    check("L4 co truc san_xuat + lich", set(l4.get("truc") or {}) == {"san_xuat", "lich", "khong_gan"}, l4.get("truc"))
    check("L4 truc san_xuat: gio bat dau tu t_md_factory_configuration, KHONG dat cung gio",
          (l4.get("truc") or {}).get("san_xuat", {}).get("gio_bat_dau_tu") == "t_md_factory_configuration"
          and "0600" not in json.dumps(l4.get("truc"), ensure_ascii=False))
    phai_loi("L4 truc: chi so la", lambda d: [x["truc"]["san_xuat"]["chi_so"].append("zzz") for x in d["luat"]
                                              if x["ma"] == "L4"], mong="zzz")
    phai_loi("L4 truc: san_luong o ca hai truc",
             lambda d: [x["truc"]["lich"]["chi_so"].append("san_luong") for x in d["luat"] if x["ma"] == "L4"],
             mong="san_luong")
    phai_loi("L4 truc: bo truc lich", lambda d: [x["truc"].pop("lich") for x in d["luat"] if x["ma"] == "L4"], mong="truc")

    # ---- 6. vong 3 (tester vong 2: NUA = va trieu chung): mot nguon su that cho nha may HQ, schema B chat, bo khoa `cay` ----
    def ok_nap(ten, sua_b=None, sua_a=None):
        e = nap_loi(sua_b, sua_a)
        check("vong3 %s: nap_b nap duoc" % ten, e is None, e)

    # 6.1 danh sach nha may cua HQ KHONG la ban sao trong B: B chi giu quy tac loai tru; nha may lay tu load_raw.LIVE
    check("B that khong con hq.nha_may", "nha_may" not in b_that["hq"], b_that["hq"].keys())
    ok_nap("B khong khai hq.nha_may", lambda d: d["hq"].pop("nha_may", None))
    phai_loi("B khai hq.nha_may (du dung gia tri LIVE) -> van phai bao", lambda d: d["hq"].update(nha_may=dict(lr.LIVE)),
             mong="nha_may")
    check("nha_may_hq(B) == lr.LIVE tru quy tac bo_ma_nha_may", hasattr(mhm, "nha_may_hq")
          and mhm.nha_may_hq(b_that) == lr.LIVE, getattr(mhm, "nha_may_hq", None))
    live0 = dict(lr.LIVE)
    try:
        lr.LIVE["CLOUD"] = "FAC01_CLOUD"   # ma *_CLOUD thi bi quy tac loai tru
        lr.LIVE["X3"] = "FAC77"            # nha may that thu 3 thi HQ theo, KHONG can sua B
        hq = mhm.sinh_kg_them(b_that)["hq"]
        check("sinh_kg_them: HQ theo lr.LIVE (them FAC77, bo *_CLOUD), khong doc ban sao trong B",
              set(hq["nha_may"]) == {"FAC01", "DJVN1", "FAC77"}, hq["nha_may"])
    except Exception as e:  # noqa: BLE001
        check("sinh_kg_them: HQ theo lr.LIVE", False, repr(e))
    finally:
        lr.LIVE.clear()
        lr.LIVE.update(live0)
    phai_loi("bo_ma_nha_may loai het nha may", lambda d: d["hq"].update(bo_ma_nha_may=["*"]), mong="hq")
    phai_loi("A mat nha may DJVN (A != lr.LIVE)", sua_a=lambda a: a["nha_may"].pop("DJVN"), mong="DJVN")
    phai_loi("A them nha may la", sua_a=lambda a: a["nha_may"].update(X9=a["nha_may"]["TMS"]), mong="X9")

    # 6.2 schema chat: khoa la o MOI muc -> loi; sai kieu o MOI cho -> MoHinhMienLoi (khong AttributeError / TypeError ...)
    def sec(d, *duong):
        for k in duong:
            d = d[k]
        return d

    KHOA_LA = [("luat", 0), ("chi_so", "oee"), ("hq",), ("kg",), ("vai_tro_canh",), ("vai_tro_canh", "chua", 0),
               ("ten_loai", "plant"), ("kg", "to_chuc"), ("kg", "la_cuoi", "process"), ("kg", "loai_tram", "may"),
               ("gop_len_cha",), ("luat", 3, "truc"), ("luat", 3, "truc", "san_xuat"), ("luat", 3, "truc", "lich")]
    for duong in KHOA_LA:
        phai_loi("khoa la o %s" % ".".join(map(str, duong)), lambda d, duong=duong: sec(d, *duong).update(khoa_la_zz=1),
                 mong="khoa_la_zz")
    check("L4 la luat so 4 (chi so duong dan test)", b_that["luat"][3]["ma"] == "L4")
    phai_loi("khoa la o goc B", lambda d: d.update(khoa_la_zz=1), mong="khoa_la_zz")
    KIEU_SAI = [("luat", 0, "cap", "x"), ("luat", 0, "cap", [["x"]]), ("luat", 0, "ma", ["L1"]), ("luat", 0, "noi_dung", 5),
                ("chi_so", "oee", None), ("chi_so", "oee", "cap_thap_nhat", "line"), ("chi_so", "oee", "cap_loc_api", [5]),
                ("chi_so", "oee", "can_kiem", "co"), ("hq", "ma", 5), ("hq", "bo_ma_nha_may", "*_CLOUD"),
                ("hq", "ten_vi", "x"), ("kg", "ten_loai_kg", []), ("kg", "to_chuc", []), ("kg", "la_cuoi", "x"),
                ("kg", "loai_tram", []), ("kg", "loai_tram", "may", "dieu_kien", 3), ("vai_tro_canh", "chua", ["plant"]),
                ("vai_tro_canh", "chua", 0, "con", ["plant"]), ("vai_tro_canh", "chua", 0, "cha", None),
                ("vai_tro_canh", "chua", 0, "con", 5), ("vai_tro_canh", "chua", "x"), ("vai_tro_canh", [1]),
                ("ten_loai", []), ("ten_loai", "plant", "ten_vi", [["x"]]), ("ten_loai", "plant", "ten_vi", [5]),
                ("gop_len_cha", "so_dem", ["cong"]), ("gop_len_cha", "so_dem", "tru"), ("luat", 3, "truc", "san_xuat", "gio_bat_dau_tu", ["t_md_factory_configuration"]),
                ("luat", 3, "truc", "lich", "chi_so", [["oee"]]), ("luat", 3, "truc", "khong_gan", "bao_tri"), ("luat", "L9"),
                ("chi_so", []), ("luat", {}), ("hq", [])]

    for duong in KIEU_SAI:
        *dd, gt = duong
        e = None
        try:
            jb, ja = ban_sao("kieu", lambda d, dd=dd, gt=gt: _dat(d, dd, gt))
            mhm.nap_b(jb, ja)
            e = "nap duoc"
        except mhm.MoHinhMienLoi:
            e = None
        except Exception as ex:  # noqa: BLE001
            e = "nem %s" % type(ex).__name__
        check("vong3 sai kieu %s = %r: MoHinhMienLoi (khong ngoai le tran)" % (".".join(map(str, dd)), gt), e is None, e)

    # 6.3 bo khoa `cay` tu dat: goc cay suy ra tu canh 'chua' (loai khong co cha 'chua'); cap luat phai thuoc mot cay do
    check("B that khong con khoa `cay` o luat", all("cay" not in x for x in b_that["luat"]))
    phai_loi("luat khai `cay` (khoa tu dat)", lambda d: d["luat"][0].update(cay=["factory"]), mong="cay")
    ok_nap("luat.cap ngoai khoa `cay` van nap duoc", None)
    phai_loi("L1 cap them material_master (khong thuoc cay chua nao)", lambda d: d["luat"][0]["cap"].append("material_master"),
             mong="material_master")
    phai_loi("L1 cap them equipment_group (phan_loai, khong thuoc cay chua nao)",
             lambda d: d["luat"][0]["cap"].append("equipment_group"), mong="equipment_group")
    phai_loi("L3 cap = [loai khong co trong A] khi cap khac rong", lambda d: d["luat"][2].update(cap=["ten_la_zz"]), mong="ten_la_zz")

    # 6.4 NEN: lo kiem tester vong 2
    # MHM-P2a-v3: cot nha may cua cha o A -> lo kiem cu (B bo / rong cot) doi thanh: B khai bat ky dang nao -> loi
    phai_loi("kg.to_chuc khai cot_nha_may_cha rong", lambda d: d["kg"]["to_chuc"].update(cot_nha_may_cha={}), mong="cot_nha_may_cha")
    phai_loi("equipment_id co hai cha 'chua'",
             lambda d: (d["vai_tro_canh"]["phan_loai"].remove({"cha": "equipment_code", "con": "equipment_id"}),
                        d["vai_tro_canh"]["chua"].append({"cha": "equipment_code", "con": "equipment_id"})), mong="equipment_id")
    phai_loi("gio_bat_dau_tu = t_md_stock (bang co trong A nhung khong phai bang tai lieu neu)",
             lambda d: d["luat"][3]["truc"]["san_xuat"].update(gio_bat_dau_tu="t_md_stock"), mong="gio_bat_dau_tu")
    phai_loi("chi so moi khong gan truc va khong khai khong_gan",
             lambda d: d["chi_so"].update(moi={"cap_thap_nhat": ["line"], "cap_loc_api": []}), mong="moi")
    phai_loi("bo_tri khai ca khong_gan lan truc lich",
             lambda d: d["luat"][3]["truc"]["lich"]["chi_so"].append("bao_tri"), mong="bao_tri")
    phai_loi("hai luat cung ma L1", lambda d: d["luat"].append(copy.deepcopy(d["luat"][0])), mong="L1")
    phai_loi("thieu luat L4 (truc ngay)", lambda d: d["luat"].pop(3), mong="L4")
    for ng in mhm.NGON_NGU:
        phai_loi("%s trung giua plant va factory" % ng,
                 lambda d, ng=ng: d["ten_loai"]["plant"].update({ng: d["ten_loai"]["factory"][ng]}), mong=ng)
    phai_loi("ten trung khac hoa thuong", lambda d: d["ten_loai"]["plant"].update(ten_en=["Factory"]), mong="ten_en")
    # ten_loai thua: ten cho loai ma B khong dung o dau (cau hinh chet) -> loi
    thua = sorted(set.intersection(*[{t[5:] for t in v["loai_cap"]} for v in json.load(open(mhm.DUONG_A))["nha_may"].values()])
                  - set(b_that["ten_loai"]))[0]
    phai_loi("ten_loai co ten cho loai B khong dung (%s)" % thua,
             lambda d: d["ten_loai"].update({thua: {"ten_vi": ["x"], "ten_en": ["x"], "ten_ko": ["x"]}}), mong=thua)
    ok_nap("L4 truc khong khai khong_gan nhung moi chi so da co truc", lambda d: [d["chi_so"].pop(x) for x in ("bao_tri", "nhan_luc")] and
           d["luat"][3]["truc"].pop("khong_gan"))
    # ---- 7. vong 4 (tester vong 3: NUA): YAML trung khoa, chuan hoa ten, cay to chuc suy tu canh chua ----------------------
    def nap_van_ban(ten, sua_text):
        """Sua THANG van ban yaml (ban sao) roi nap_b -> thong bao loi hoac None (safe_dump khong the tao khoa trung)."""
        thu = tempfile.mkdtemp(dir=tmp)
        jb, ja = os.path.join(thu, "b.yaml"), os.path.join(thu, "a.json")
        t = open(mhm.DUONG_B, encoding="utf-8").read()
        t2 = sua_text(t)
        check("vong4 %s: van ban yaml da doi" % ten, t2 != t)
        open(jb, "w", encoding="utf-8").write(t2)
        shutil.copy(mhm.DUONG_A, ja)
        try:
            mhm.nap_b(jb, ja)
        except mhm.MoHinhMienLoi as e:
            return str(e)
        return None

    def phai_loi_text(ten, sua_text, mong):
        e = nap_van_ban(ten, sua_text)
        check("vong4 %s: nap_b PHAI bao loi" % ten, e is not None and mong in e, e)

    # 7.1 khoa trung (khoa sau thang -> nuot im): moi do sau, trong list-of-dict, goc, luat, kg
    phai_loi_text("khoa trung o goc B (hq: hai lan)", lambda t: t + "\nhq:\n  ma: HQ\n", "hq")
    phai_loi_text("khoa trung long sau (chi_so.ton_kho.cap_thap_nhat hai lan)",
                  lambda t: t.replace("  ton_kho:\n", "  ton_kho:\n    cap_thap_nhat: [stock]\n", 1), "cap_thap_nhat")
    phai_loi_text("khoa trung trong list-of-dict (mot canh chua co cha hai lan)",
                  lambda t: t.replace("    - {cha: factory, con: plant}", "    - {cha: factory, cha: stock, con: plant}", 1), "cha")
    phai_loi_text("khoa trung trong luat (luat L1 co hai `cap`)",
                  lambda t: t.replace("  - ma: L1\n", "  - ma: L1\n    cap: [line]\n", 1), "cap")
    phai_loi_text("khoa trung o truc (lich.chi_so hai lan)",
                  lambda t: t.replace("      lich:       # ngay lich 00:00 -> 24:00\n", "      lich:       # ngay lich 00:00 -> 24:00\n        chi_so: [ton_kho]\n", 1), "chi_so")
    phai_loi_text("khoa trung o ten_loai (plant hai lan)", lambda t: t.replace("\nten_loai:\n", "\nten_loai:\n  plant: {ten_vi: [x], ten_en: [x], ten_ko: [x]}\n", 1), "plant")
    ok_nap("khoa khac nhau khong bi coi la trung", None)

    # 7.2 ten trung sau chuan hoa Unicode (NFC/NFD/NFKC, hoa thuong, khoang trang, tieng Han)
    import unicodedata as _u
    for ten, gt in [("NFD cua 'nhà máy'", _u.normalize("NFD", "nhà máy")), ("NFC hoa 'NHÀ MÁY'", "NHÀ MÁY"),
                    ("NFD + hoa + khoang trang", "  " + _u.normalize("NFD", "NHÀ MÁY") + " "),
                    ("NFKC: ky tu do rong 'ｆａｃｔｏｒｙ' vs en", None)]:
        if gt is None:
            phai_loi("ten_en plant = 'ｆａｃｔｏｒｙ' trung factory (NFKC)",
                     lambda d: d["ten_loai"]["plant"].update(ten_en=["ｆａｃｔｏｒｙ"]), mong="ten_en")
        else:
            phai_loi("ten_vi plant trung factory dang %s" % ten, lambda d, gt=gt: d["ten_loai"]["plant"].update(ten_vi=[gt]), mong="ten_vi")
    phai_loi("ten_ko plant trung factory dang NFD (Han)",
             lambda d: d["ten_loai"]["plant"].update(ten_ko=[_u.normalize("NFD", d["ten_loai"]["factory"]["ten_ko"][0])]), mong="ten_ko")
    phai_loi("ten_en 'Straße' trung 'STRASSE' (casefold)",
             lambda d: (d["ten_loai"]["plant"].update(ten_en=["Straße"]), d["ten_loai"]["team"].update(ten_en=["STRASSE"])), mong="ten_en")

    # 7.3 cay to chuc SUY RA tu canh chua: B chi khai goc (cot tu A, MHM-P2a); thu tu KG_TREE khong phu thuoc thu tu khai
    check("B that: kg.to_chuc co goc factory", b_that["kg"].get("to_chuc", {}).get("goc") == "factory" and "cay_to_chuc" not in b_that["kg"])
    phai_loi("kg.cay_to_chuc (khai tay lap canh chua) bi cam", lambda d: d["kg"].update(cay_to_chuc=[]), mong="cay_to_chuc")
    t_cu = bc.KG_TREE   # MHM-P2b1: ca cay moi (Kho / Ca) cung khong doi thu tu theo thu tu khai
    for ten, sua in [("dao thu tu vai_tro_canh.chua", lambda d: d["vai_tro_canh"]["chua"].reverse()),
                     ("xao thu tu: cay Ca len dau", lambda d: d["vai_tro_canh"]["chua"].sort(key=lambda e: e["cha"]))]:
        jb, ja = ban_sao("v4", sua_b=sua)
        try:
            tt = mhm.sinh_kg_tree(mhm.nap_b(jb, ja), bc.KG_NODE_SOURCE)
            check("vong4 %s: KG_TREE == cu (khong doi thu tu)" % ten, repr(tt) == repr(t_cu))
        except Exception as e:  # noqa: BLE001
            check("vong4 %s: nap duoc" % ten, False, repr(e)[:200])
    phai_loi("to_chuc.goc khong phai goc cay chua (plant)", lambda d: d["kg"]["to_chuc"].update(goc="plant"), mong="goc")
    phai_loi("to_chuc.goc la loai la", lambda d: d["kg"]["to_chuc"].update(goc="zzz_la"), mong="zzz_la")
    phai_loi("to_chuc khai cot cua loai khong la cha (equipment_id)",
             lambda d: d["kg"]["to_chuc"].update(cot_nha_may_cha={"equipment_id": "x"}), mong="cot_nha_may_cha")

finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
