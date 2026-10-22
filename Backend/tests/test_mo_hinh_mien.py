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
# DOI VI TAI LIEU (khong phai de test xanh): 22/10 chu SP duyet cay Ca (work_form, detail_time) va nhan loi bat buoc ten cho
# MOI loai B dung (material_group, material_master) -> 15 + 4 = 19 loai co ten.
check("ten_loai co 19 loai, du 3 ngon ngu", len(b["ten_loai"]) == 19 and all(
    v.get(n) for v in b["ten_loai"].values() for n in mhm.NGON_NGU))
# DOI VI TAI LIEU: cay Ca work_form -> shift_info -> detail_time them 2 canh 'chua' (tai lieu dau trang, ban duyet 22/10).
check("vai tro canh: 12 chua / 3 phan loai / 2 tham chieu", (len(b["vai_tro_canh"]["chua"]), len(b["vai_tro_canh"]["phan_loai"]),
      len(b["vai_tro_canh"]["tham_chieu"])) == (12, 3, 2))
check("chi so: 9 dong", len(b["chi_so"]) == 9)
# DOI VI TAI LIEU: muc 2.4 ban duyet 22/10 co luat 6 (phan tu moi trong ngay).
check("luat: L1..L6", [x["ma"] for x in b["luat"]] == ["L1", "L2", "L3", "L4", "L5", "L6"])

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

    def phai_loi(ten, sua_b=None, sua_a=None, mong=None):
        e = nap_loi(sua_b, sua_a)
        check("vong2 %s: nap_b PHAI bao loi" % ten, e is not None and (mong is None or mong in e), e)

    # 5.1 HQ = lr.LIVE (tai lieu muc 4: FAC01 + DJVN1, bo *_CLOUD) — nap_b phai bat khi lech
    phai_loi("hq thieu DJVN1", lambda d: d["hq"].update(nha_may={"TMS": "FAC01"}), mong="hq.nha_may")
    phai_loi("hq them ma *_CLOUD", lambda d: d["hq"]["nha_may"].update(CLOUD="FAC01_CLOUD"), mong="hq.nha_may")
    phai_loi("hq doi ma DJVN1 -> DJVN2", lambda d: d["hq"]["nha_may"].update(DJVN="DJVN2"), mong="hq.nha_may")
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
        for e in d["kg"]["cay_to_chuc"]:
            s |= {e["cha"], e["con"]}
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
    phai_loi("L4 cap shift_info -> line (sai cay)",
             lambda d: [x.update(cap=["line"]) for x in d["luat"] if x["ma"] == "L4"], mong="L4")
    phai_loi("L1 them equipment_group (khong trong cay to chuc)",
             lambda d: d["luat"][0].update(cap=d["luat"][0]["cap"] + ["equipment_group"]), mong="equipment_group")
    phai_loi("L1 thieu cay", lambda d: d["luat"][0].pop("cay", None), mong="L1")
    phai_loi("L4 cay la loai khong co trong A",
             lambda d: [x.update(cay=["zzz_la"]) for x in d["luat"] if x["ma"] == "L4"], mong="zzz_la")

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
    check("L4 co truc san_xuat + lich", set(l4.get("truc") or {}) == {"san_xuat", "lich"}, l4.get("truc"))
    check("L4 truc san_xuat: gio bat dau tu t_md_factory_configuration, KHONG dat cung gio",
          (l4.get("truc") or {}).get("san_xuat", {}).get("gio_bat_dau_tu") == "t_md_factory_configuration"
          and "0600" not in json.dumps(l4.get("truc"), ensure_ascii=False))
    phai_loi("L4 truc: chi so la", lambda d: [x["truc"]["san_xuat"]["chi_so"].append("zzz") for x in d["luat"]
                                              if x["ma"] == "L4"], mong="zzz")
    phai_loi("L4 truc: san_luong o ca hai truc",
             lambda d: [x["truc"]["lich"]["chi_so"].append("san_luong") for x in d["luat"] if x["ma"] == "L4"],
             mong="san_luong")
    phai_loi("L4 truc: bo truc lich", lambda d: [x["truc"].pop("lich") for x in d["luat"] if x["ma"] == "L4"], mong="L4")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
