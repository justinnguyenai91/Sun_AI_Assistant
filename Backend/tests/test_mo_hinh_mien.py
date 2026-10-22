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
    return (nut(KG_TREE_CU) - nut(tree), canh(KG_TREE_CU) - canh(tree), set(tree) ^ set(KG_TREE_CU))


# ---- 1. KG moi == KG cu ----------------------------------------------------------------------------------------
check("KG_TREE sinh == ban viet tay cu (thu tu, tung o)", bc.KG_TREE == KG_TREE_CU, str(bc.KG_TREE))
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
check("SQL canh cay (_kg_edge_src_sql) giong het ban cu", sql_moi == sql_cu)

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
check("ten_loai co 15 loai, du 3 ngon ngu", len(b["ten_loai"]) == 15 and all(
    v.get(n) for v in b["ten_loai"].values() for n in mhm.NGON_NGU))
check("vai tro canh: 10 chua / 3 phan loai / 2 tham chieu", (len(b["vai_tro_canh"]["chua"]), len(b["vai_tro_canh"]["phan_loai"]),
      len(b["vai_tro_canh"]["tham_chieu"])) == (10, 3, 2))
check("chi so: 9 dong", len(b["chi_so"]) == 9)
check("luat: L1..L5", [x["ma"] for x in b["luat"]] == ["L1", "L2", "L3", "L4", "L5"])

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
    check("ban sao khong sua nap duoc, KG_TREE == cu", mhm.sinh_kg_tree(bb, bc.KG_NODE_SOURCE) == KG_TREE_CU)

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

    # doi cot nha may -> nap duoc nhung KG_TREE phai KHAC cu (test so sanh cu bat)
    def b_doi_cot(d):
        d["kg"]["cay_to_chuc"][6]["cot_nha_may_cha"] = "process_i_factory_code"
    jb, ja = ban_sao("doi cot", sua_b=b_doi_cot)
    t = mhm.sinh_kg_tree(mhm.nap_b(jb, ja), bc.KG_NODE_SOURCE)
    check("dot bien doi cot_nha_may_cha: KG_TREE khac cu", t != KG_TREE_CU and any(so_voi_cu(t)))

    # bo mot canh cay -> thieu canh cu
    def b_bo_canh(d):
        del d["kg"]["cay_to_chuc"][1]
    jb, ja = ban_sao("bo canh", sua_b=b_bo_canh)
    t = mhm.sinh_kg_tree(mhm.nap_b(jb, ja), bc.KG_NODE_SOURCE)
    nut_t, canh_t, khac = so_voi_cu(t)
    check("dot bien bo canh plant->team: thieu canh cu", ("plant", "team") in canh_t, (nut_t, canh_t))

    # HQ lech lr.LIVE
    def b_hq(d):
        d["hq"]["nha_may"] = {"TMS": "FAC01"}
    jb, ja = ban_sao("hq", sua_b=b_hq)
    hq = mhm.sinh_kg_them(mhm.nap_b(jb, ja))["hq"]
    check("dot bien HQ chi TMS: lech lr.LIVE (test HQ bat)", set(hq["nha_may"]) != set(lr.LIVE.values()))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
