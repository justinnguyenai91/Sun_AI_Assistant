# -*- coding: utf-8 -*-
"""MHM-P2a vong 2 (S3-5, 23/10) — phia CHA cua FK cay KG lay tu A, khong viet tay.

Goc: A (quet_luoc_do) chi giu nua CON cua FK; id nut (KG_TREE o 3), id cha (o 8), cot nha may cua cha (chu
'i_factory_code' trong _kg_edge_src_sql) va khoa (id, nha may) cua CATALOG_UNIQUE van viet tay o build_core.
Sua: A giu KHOA CHINH (PK) cua moi loai cap (khoa + khoa_nha_may, cung luat tach voi FK); quet kiem MOI FK t_md->t_md tro
dung PK cha (lech -> ma 3, khong ghi A); nap_b suy id / cot nha may cua moi nut cay tu PK trong A (mot cot, giong nhau
o moi nha may, co trong `cot`); KG_NODE_SOURCE / CATALOG_UNIQUE lay cot id tu A (bang ngoai t_md_* moi khai tay).

  P. quet: phan_tich_ddl doc PK; tach_khoa_chinh; fk_lech_khoa; main ma 3 + khong ghi JSON; ve_json / so_sanh khoa.
  R. A trong repo: moi loai cap co khoa / khoa_nha_may == PK trong DDL backup (bo doc rieng theo dong) — co backup.
  N. nap_b: id nut / cot nha may cua cha tu A; A mat cot (id la, goc, cot nha may cha, cot fk con, cot nha may con),
     khoa lech nha may, khoa 2 cot, A khong giu khoa -> MoHinhMienLoi; doi ten nhat quan trong A -> KG_TREE / SQL theo.
  S. KG_NODE_SOURCE / CATALOG_UNIQUE == ban viet tay cu; khai tay id cho bang A / cot la / bang ngoai A thieu id -> loi.
  E. e2e: tests/test_mhm_p2a_chat.py (/analyze that + SQL canh cay) tren ban sao A doi ten cot nha may cua t_md_process
     (nhat quan): phan 1 (chat) van xanh, phan 2 (SQL canh cay) DO — SQL doc cot nha may cha tu A.
Chay: python tests/test_mhm_p2a_v2.py (tu Backend). Khong DB, khong MES, khong Groq.
"""
import copy
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
from app.dw import mo_hinh_mien as mhm  # noqa: E402
from app.dw import quet_luoc_do as q  # noqa: E402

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


def thu(f, *a, **kw):
    """-> (ket qua, None) | (None, 'Loai: thong diep') — ham chua co / loi deu thanh SAI, khong lam do ca bo."""
    try:
        return f(*a, **kw), None
    except Exception as e:  # noqa: BLE001
        return None, "%s: %s" % (type(e).__name__, e)


TAM = tempfile.mkdtemp(prefix="sun_p2av2_")
A = json.load(open(os.path.join(BACKEND, "app", "config", "luoc_do_mes.json"), encoding="utf-8"))
NM = sorted(A["nha_may"])
DUONG_B = os.path.join(BACKEND, "app", "config", "mo_hinh_mien.yaml")

# Ban VIET TAY cu (16b89d6c) — chuan "sinh ra y het"
KG_NODE_SOURCE_CU = (
    ("factory", "public.t_md_factory", "factory_id", "i_factory_code", "i_name", "i_state"),
    ("plant", "public.t_md_plant", "plant_id", "i_code", "i_name", "i_state"),
    ("team", "public.t_md_team", "team_id", "i_code", "i_name", "i_state"),
    ("group", "public.t_md_group", "group_id", "i_code", "i_name", "i_state"),
    ("part", "public.t_md_part", "part_id", "i_code", "i_name", "i_state"),
    ("line", "public.t_md_line", "line_id", "i_code", "i_name", "i_state"),
    ("process", "public.t_md_process", "process_id", "i_code", "name", "i_state"),
    ("work_station", "public.t_md_work_station", "workstation_id", "i_code", "i_name", "i_state"),
    ("equipment", "public.t_md_equipment_id", "i_equipment_id_id", "i_code", "i_name", "i_state"),
    ("material", "public.t_md_material_master", "i_material_master_id", "i_code", "i_name", "i_state"),
    ("partner", "public.t_partner_code", "i_partner_code_id", "i_code", "i_national_name", "i_state"),
    ("po", "mes_core.fact_production_order", "po_id", "po_no", "NULL", "state"),
    ("symptom", "public.t_md_defect_symptom_detail", "i_symptom_detail_id", "i_code", "name", "i_state"),
    ("loss_cause", "public.t_loss_cause", "loss_cause_id", "NULL", "loss_cause", "i_state"),
)
CATALOG_UNIQUE_CU = (
    ("t_md_factory", "factory_id", "i_factory_code"), ("t_md_plant", "plant_id", "i_factory_code"),
    ("t_md_team", "team_id", "i_factory_code"), ("t_md_group", "group_id", "i_factory_code"),
    ("t_md_part", "part_id", "i_factory_code"), ("t_md_line", "line_id", "i_factory_code"),
    ("t_md_process", "process_id", "i_factory_code"), ("t_md_work_station", "workstation_id", "i_factory_code"),
    ("t_md_equipment_id", "i_equipment_id_id", "i_factory_code"),
    ("t_md_equipment_code", "i_equipment_code_id", "i_factory_code"),
    ("t_md_equipment_group", "i_equipment_group_id", "i_factory_code"),
    ("t_md_material_master", "i_material_master_id", "i_factory_code"),
    ("t_md_material_group", "i_material_group_id", "i_factory_code"), ("t_md_bom", "i_bom_id", "i_factory_code"),
    ("t_md_uom", "i_uom_id", "i_factory_code"), ("t_md_bin", "i_bin_id", "i_factory_code"),
    ("t_md_loss_master", "loss_master_id", "i_factory_code"),
    ("t_md_defect_symptom_detail", "i_symptom_detail_id", "i_factory_code"),
    ("t_md_good_receipt_plan", "i_gr_plan_id", "i_factory_code"),
    ("t_md_purchase_gr_plan", "i_gr_plan_id", "i_factory_code"),
    ("t_md_production_gr_plan", "i_gr_plan_id", "i_factory_code"),
    ("t_md_good_issue_plan", "i_gi_plan_id", "i_factory_code"),
    ("t_md_shipping_gi_plan", "i_gi_plan_id", "i_factory_code"),
    ("t_md_production_gi_plan", "i_gi_plan_id", "i_factory_code"),
    ("t_md_production_order", "i_prod_order_id", "i_factory_code"),
    ("t_md_work_calendar", "i_work_calendar_id", "i_factory_code"),
    ("t_partner_code", "i_partner_code_id", "i_factory_code"), ("t_loss_cause", "loss_cause_id", "i_factory_code"),
    ("t_md_period_closing", "i_period_closing_item_id", "i_factory_code"),
    ("t_md_purchase_order", "i_purchase_order_id", "i_factory_code"),
)
CAY = ("factory", "plant", "team", "group", "part", "line", "process", "work_station", "equipment_id")
ID_CU = {"factory": "factory_id", "plant": "plant_id", "team": "team_id", "group": "group_id", "part": "part_id",
         "line": "line_id", "process": "process_id", "work_station": "workstation_id",
         "equipment_id": "i_equipment_id_id"}

# ============================================================================================ P. quet_luoc_do
DDL = """CREATE TABLE public.t_md_a (
    a_id bigint NOT NULL,
    a_ma text,
    i_factory_code text NOT NULL
);

CREATE TABLE public.t_md_b (
    b_id bigint NOT NULL,
    a_id bigint,
    a_fc text,
    i_factory_code text NOT NULL
);

ALTER TABLE ONLY public.t_md_a
    ADD CONSTRAINT t_md_a_pkey PRIMARY KEY (a_id, i_factory_code);

ALTER TABLE ONLY public.t_md_b
    ADD CONSTRAINT t_md_b_pkey PRIMARY KEY (i_factory_code, b_id);

ALTER TABLE ONLY public.t_md_a
    ADD CONSTRAINT t_md_a_ma_key UNIQUE (a_ma, i_factory_code);

ALTER TABLE ONLY public.t_md_b
    ADD CONSTRAINT fk_b_a FOREIGN KEY (a_id, a_fc) REFERENCES public.t_md_a(a_id, i_factory_code);
"""
FK_UQ = ("\nALTER TABLE ONLY public.t_md_b\n    ADD CONSTRAINT fk_b_a_ma FOREIGN KEY (a_id, a_fc) "
         "REFERENCES public.t_md_a(a_ma, i_factory_code);\n")

r, l = thu(q.phan_tich_ddl, DDL) if hasattr(q, "phan_tich_ddl") else (None, "chua co q.phan_tich_ddl")
check("P phan_tich_ddl -> (bang, fk, khoa); khoa = PK theo thu tu DDL",
      r is not None and r[2] == {"t_md_a": ["a_id", "i_factory_code"], "t_md_b": ["i_factory_code", "b_id"]}, r or l)
check("P phan_tich_ddl: bang + fk nhu cu",
      r is not None and r[0]["t_md_b"] == ["b_id", "a_id", "a_fc", "i_factory_code"]
      and r[1] == [("t_md_b", ["a_id", "a_fc"], "t_md_a", ["a_id", "i_factory_code"], "fk_b_a")], r or l)
TK = getattr(q, "tach_khoa_chinh", None)
for pk, mong in ((["a_id", "i_factory_code"], (["a_id"], ["i_factory_code"])),
                 (["i_factory_code", "b_id"], (["b_id"], ["i_factory_code"])),
                 (["x_id", "y_id", "plant_factory_code"], (["x_id", "y_id"], ["plant_factory_code"])),
                 (["factory_code"], (["factory_code"], [])), ([], ([], []))):
    kq, l = thu(TK, pk) if TK else (None, "chua co q.tach_khoa_chinh")
    check("P tach_khoa_chinh %s -> %s" % (pk, mong), kq is not None and (list(kq[0]), list(kq[1])) == mong, kq or l)
FL = getattr(q, "fk_lech_khoa", None)
if r is not None and FL:
    bang, fk, khoa = r
    check("P fk_lech_khoa: FK tro dung PK cha (thu tu khac) -> []", FL(fk, khoa) == [], FL(fk, khoa))
    _b, fk2, k2 = q.phan_tich_ddl(DDL + FK_UQ)
    lech = FL(fk2, k2)
    check("P fk_lech_khoa: FK tro UNIQUE (khong phai PK) -> 1 dong nhac rang buoc", len(lech) == 1 and "fk_b_a_ma" in lech[0],
          lech)
    k3 = dict(khoa)
    k3.pop("t_md_a")
    lech = FL(fk, k3)
    check("P fk_lech_khoa: bang cha khong co PK -> lech", len(lech) == 1 and "fk_b_a" in lech[0], lech)
    check("P fk_lech_khoa: FK ra ngoai t_md_* khong xet",
          FL(fk + [("t_md_b", ["x"], "ngoai", ["y"], "fk_ngoai")], khoa) == [])
else:
    check("P fk_lech_khoa co", False, "chua co")

# main: pg_restore gia tren PATH; FK lech -> ma 3, khong ghi JSON, stderr nhac rang buoc
gia = os.path.join(TAM, "bin")
os.makedirs(gia)
pr = os.path.join(gia, "pg_restore")
with open(pr, "w", encoding="utf-8") as f:
    f.write("#!/bin/sh\n# gia: -s -f - <file> -> in file; -a -> rong\nfor a in \"$@\"; do last=$a; done\n"
            "case \"$1\" in -s) cat \"$last\";; *) exit 0;; esac\n")
os.chmod(pr, os.stat(pr).st_mode | stat.S_IEXEC)
for ten, noi in (("dung", DDL), ("lech", DDL + FK_UQ)):
    for nm in ("TMS", "DJVN"):
        open(os.path.join(TAM, "%s_%s.sql" % (ten, nm)), "w", encoding="utf-8").write(noi)


def chay_main(ten, ra):
    env = dict(os.environ, PATH=gia + os.pathsep + os.environ.get("PATH", ""))
    return subprocess.run([sys.executable, "-m", "app.dw.quet_luoc_do", "--khong-dem", "--manifest", "/khong/co",
                           "--backup", "TMS=" + os.path.join(TAM, "%s_TMS.sql" % ten),
                           "--backup", "DJVN=" + os.path.join(TAM, "%s_DJVN.sql" % ten), "--json", ra],
                          cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120)


ra = os.path.join(TAM, "a_dung.json")
p = chay_main("dung", ra)
jd = json.load(open(ra, encoding="utf-8")) if p.returncode == 0 and os.path.exists(ra) else None
check("P main DDL dung: ma 0, ghi JSON (%s)" % p.returncode, jd is not None, p.stderr[-300:])
if jd:
    lc = jd["nha_may"]["TMS"]["loai_cap"]
    check("P ve_json: loai cap giu khoa + khoa_nha_may (t_md_a)",
          lc["t_md_a"].get("khoa") == ["a_id"] and lc["t_md_a"].get("khoa_nha_may") == ["i_factory_code"], lc["t_md_a"])
    check("P ve_json: PK nha may dung truoc -> khoa van la id (t_md_b)",
          lc["t_md_b"].get("khoa") == ["b_id"] and lc["t_md_b"].get("khoa_nha_may") == ["i_factory_code"], lc["t_md_b"])
    check("P ve_json: canh khong them truong (phia cha = PK cua cha, khong chep vao tung canh)",
          [sorted(c) for c in jd["nha_may"]["TMS"]["canh"]] == [["cha", "con", "cot", "cot_nha_may", "nguon"]],
          jd["nha_may"]["TMS"]["canh"])
    j2 = copy.deepcopy(jd)
    j2["nha_may"]["DJVN"]["loai_cap"]["t_md_a"]["khoa_nha_may"] = ["a_fc_moi"]
    kh = q.so_sanh(jd, j2)
    check("P so_sanh: doi cot nha may cua PK -> bao 'doi khoa' kem ten cu/moi, chi DJVN",
          len(kh) == 1 and kh[0].startswith("DJVN: doi khoa") and "t_md_a khoa_nha_may [i_factory_code] -> [a_fc_moi]"
          in kh[0], kh)
    j3 = copy.deepcopy(jd)
    for nm in NM:
        for v in j3["nha_may"][nm]["loai_cap"].values():
            v.pop("khoa", None)
            v.pop("khoa_nha_may", None)
    check("P so_sanh: ban truoc chua giu khoa -> khong bao doi khoa gia", q.so_sanh(j3, jd) == [], q.so_sanh(j3, jd))
ra2 = os.path.join(TAM, "a_lech.json")
p = chay_main("lech", ra2)
check("P main FK tro UNIQUE khong phai PK: ma %s == 3, KHONG ghi JSON" % p.returncode,
      p.returncode == getattr(q, "EXIT_FK_LECH", -1) == 3 and not os.path.exists(ra2), (p.stdout + p.stderr)[-300:])
check("P main FK lech: stderr nhac rang buoc fk_b_a_ma", "fk_b_a_ma" in p.stderr, p.stderr[-300:])

# ============================================================================================ R. A trong repo
check("R A: moi loai cap (moi nha may) co khoa + khoa_nha_may, moi truong MOT cot",
      all(len(v.get("khoa") or []) == 1 and len(v.get("khoa_nha_may") or []) == 1
          for nm in NM for v in A["nha_may"][nm]["loai_cap"].values()),
      [(nm, t, v.get("khoa"), v.get("khoa_nha_may")) for nm in NM for t, v in A["nha_may"][nm]["loai_cap"].items()
       if len(v.get("khoa") or []) != 1 or len(v.get("khoa_nha_may") or []) != 1][:5])
check("R A: cot khoa nam trong cot cua chinh loai cap",
      all(set(v.get("khoa", []) + v.get("khoa_nha_may", [])) <= set(v["cot"])
          for nm in NM for v in A["nha_may"][nm]["loai_cap"].values()))


def thu_muc_backup():
    for d in (os.environ.get("DW_BACKUP_DIR", "").strip(), "/data/backups",
              os.path.join(os.path.dirname(os.path.dirname(BACKEND)), "_data", "backups"),
              "/home/sun_agent/sun/_data/backups"):
        if d and os.path.isdir(d):
            return d
    return None


def pk_doc_lap(text):
    """PK theo dong (khong dung regex cua quet_luoc_do): ALTER TABLE ONLY public.x / ADD CONSTRAINT .. PRIMARY KEY (..)"""
    kq, alter = {}, None
    for ln in text.split("\n"):
        if ln.startswith("ALTER TABLE ONLY public."):
            alter = ln[len("ALTER TABLE ONLY public."):].split()[0]
        elif alter and " PRIMARY KEY (" in ln:
            kq[alter] = [c.strip().strip('"') for c in ln.split(" PRIMARY KEY (", 1)[1].split(")", 1)[0].split(",")]
            alter = None
        elif ln.strip():
            alter = None if not ln.startswith((" ", "\t")) else alter
    return kq


bd = thu_muc_backup()
if bd:
    for nm in NM:
        fs = sorted(x for x in os.listdir(bd) if x.startswith(nm + "_backup_") and x.endswith(".sql"))
        if not fs:
            continue
        txt = subprocess.run(["pg_restore", "-s", "-f", "-", os.path.join(bd, fs[-1])], capture_output=True,
                             timeout=900).stdout.decode("utf-8", "replace")
        pk = pk_doc_lap(txt)
        sai = [(t, v.get("khoa"), v.get("khoa_nha_may"), pk.get(t)) for t, v in A["nha_may"][nm]["loai_cap"].items()
               if sorted((v.get("khoa") or []) + (v.get("khoa_nha_may") or [])) != sorted(pk.get(t) or ["?"])]
        check("R %s: khoa + khoa_nha_may cua %d loai cap == PK trong DDL %s" % (nm, len(A["nha_may"][nm]["loai_cap"]),
                                                                               fs[-1]), not sai, sai[:4])
else:
    print("GHI-CHU (khong tinh HONG): khong co thu muc backup -> bo qua R doi chieu DDL")

# ============================================================================================ N. nap_b
from app.dw import build_core as bc  # noqa: E402


def ghi_a(a, ten):
    p = os.path.join(TAM, "a_%s.json" % ten)
    json.dump(a, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    return p


def bien_a(ten, sua):
    a = copy.deepcopy(A)
    sua(a)
    return thu(mhm.nap_b, duong_a=ghi_a(a, ten))


def lc(a, nm, loai):
    return a["nha_may"][nm]["loai_cap"]["t_md_" + loai]


b0, l0 = thu(mhm.nap_b)
check("N nap_b A + B repo: khong loi", b0 is not None, l0)
check("N nap_b: id moi nut cay suy tu PK trong A == id viet tay cu",
      b0 is not None and {k: v for k, v in b0["_id"].items() if k in ID_CU} == ID_CU   # MHM-P2b1: + nut cay moi
      and set(b0["_id"]) == {y for e in mhm.canh_kg(b0) for y in (e["cha"], e["con"])}, (b0 or {}).get("_id"))
check("N nap_b: cot nha may (PK) moi nut cay tu A == i_factory_code",
      b0 is not None and {k: v for k, v in b0["_nha_may"].items() if k in CAY} == {k: "i_factory_code" for k in CAY}
      and set(b0["_nha_may"]) == set(b0["_id"]), (b0 or {}).get("_nha_may"))   # MHM-P2b1: cay moi kiem o test_mhm_p2b1


def bo_cot(loai, cot, ca_khoa=False):
    def sua(a):
        for nm in NM:
            v = lc(a, nm, loai)
            v["cot"].remove(cot)
            if ca_khoa:
                for t in ("khoa", "khoa_nha_may"):
                    if cot in v.get(t, []):
                        v[t] = []
    return sua


# Cung lop voi 2 ca K cua tester (id cha process_id, id nut workstation_id) nhung o NOI KHAC cua cay
for ten, sua, chu in (
        ("A mat cot id la t_md_equipment_id.i_equipment_id_id", bo_cot("equipment_id", "i_equipment_id_id"),
         "i_equipment_id_id"),
        ("A mat cot id goc t_md_factory.factory_id", bo_cot("factory", "factory_id"), "factory_id"),
        ("A mat cot nha may (PK) cua cha t_md_line.i_factory_code", bo_cot("line", "i_factory_code"), "i_factory_code"),
        ("A mat cot fk o con t_md_line.part_id (canh van giu)", bo_cot("line", "part_id"), "part_id"),
        ("A mat cot nha may cha o con t_md_work_station.pr_i_factory_code (canh van giu)",
         bo_cot("work_station", "pr_i_factory_code"), "pr_i_factory_code"),
        ("A mat id t_md_team.team_id ca o cot lan khoa", bo_cot("team", "team_id", True), "team")):
    b, l = bien_a(ten.replace(" ", "_")[:40], sua)
    check("N %s -> MoHinhMienLoi (nhac '%s')" % (ten, chu), b is None and l and l.startswith("MoHinhMienLoi") and chu in l,
          l or "nap_b KHONG loi")


def khoa_djvn_khac(a):
    lc(a, "DJVN", "team")["khoa"] = ["team_ma"]
    lc(a, "DJVN", "team")["cot"].append("team_ma")


def khoa_hai_cot(a):
    for nm in NM:
        lc(a, nm, "part")["khoa"] = ["part_id", "group_id"]


def a_khong_khoa(a):
    for nm in NM:
        for v in a["nha_may"][nm]["loai_cap"].values():
            v.pop("khoa", None)
            v.pop("khoa_nha_may", None)


for ten, sua, chu in (("khoa t_md_team DJVN khac TMS", khoa_djvn_khac, "khac giua nha may"),
                      ("khoa t_md_part 2 cot", khoa_hai_cot, "khong duy nhat"),
                      ("A (ban truoc) khong giu khoa", a_khong_khoa, "sinh lai A")):
    b, l = bien_a(ten.replace(" ", "_"), sua)
    check("N %s -> MoHinhMienLoi (nhac '%s')" % (ten, chu), b is None and l and chu in l, l or "nap_b KHONG loi")


# Doi ten NHAT QUAN trong A (nhu MES doi ten that, sinh lai A): KG phai theo, khong giu chu cu
def doi_ten(loai, truong, cu, moi):
    def sua(a):
        for nm in NM:
            v = lc(a, nm, loai)
            v["cot"] = [moi if c == cu else c for c in v["cot"]]
            v[truong] = [moi if c == cu else c for c in v.get(truong, [])]
    return sua


b, l = bien_a("doi_id_line", doi_ten("line", "khoa", "line_id", "lid_moi"))
kt, l2 = thu(mhm.sinh_kg_tree, b, mhm.sinh_node_source(b, bc.KG_NODE_KHAI)) if b and hasattr(bc, "KG_NODE_KHAI") \
    else (None, l or "chua co bc.KG_NODE_KHAI")
d = {x[0]: x for x in kt or ()}
check("N doi ten id t_md_line (nhat quan) -> KG_TREE: id nut line (o 3) va id cha cua process (o 8) = lid_moi",
      bool(d) and d["line"][2] == "lid_moi" and d["process"][7] == "lid_moi", kt or l2)
b, l = bien_a("doi_nm_process", doi_ten("process", "khoa_nha_may", "i_factory_code", "pfc_moi"))
nmc = thu(mhm.sinh_kg_nha_may, b)[0] if b and hasattr(mhm, "sinh_kg_nha_may") else None
check("N doi ten cot nha may PK t_md_process -> sinh_kg_nha_may['process'] = pfc_moi, cac nut khac giu",
      nmc is not None and nmc.get("process") == "pfc_moi" and nmc.get("line") == "i_factory_code", nmc or l)
if nmc is not None and hasattr(bc, "KG_TREE_NHA_MAY"):
    goc = bc.KG_TREE_NHA_MAY
    try:
        bc.KG_TREE_NHA_MAY = nmc
        # MHM-P2b1: moi rel cay (chua + phan_loai cua B) -> du len(KG_TREE) nhanh
        s = bc._kg_edge_src_sql("FAC01", sorted(set(bc.KG_TREE_RELS.values())))
    finally:
        bc.KG_TREE_NHA_MAY = goc
    nhanh = [x for x in s.split(" UNION ALL ") if "public.t_md_process y" in x]
    check("N _kg_edge_src_sql: canh work_station>process doc y.pfc_moi (3 cho), canh line>... van y.i_factory_code",
          len(nhanh) == 1 and nhanh[0].count("y.pfc_moi") == 3 and "y.i_factory_code" not in nhanh[0]
          and s.count("y.i_factory_code") == 3 * (len(bc.KG_TREE) - 1), nhanh)
else:
    check("N _kg_edge_src_sql doc cot nha may cha tu A (bc.KG_TREE_NHA_MAY)", False, "chua co")

# ============================================================================================ S. nguon nut / catalog
# MHM-P2b1: phan cu giu nguyen tung o; phan them = nut SINH cua cay moi (KG_NODE_SINH) / 4 bang cay moi (t_md_detail_time bo: Q3=b 24/10) o CATALOG_KHAI
check("S build_core.KG_NODE_SOURCE: phan cu == ban viet tay cu (tung o), phan them == KG_NODE_SINH",
      bc.KG_NODE_SOURCE[:len(KG_NODE_SOURCE_CU)] == KG_NODE_SOURCE_CU
      and bc.KG_NODE_SOURCE[len(KG_NODE_SOURCE_CU):] == bc.KG_NODE_SINH, bc.KG_NODE_SOURCE)
# t_md_detail_time bo khoi CATALOG_KHAI: chu SP chot Q3=b 24/10 (MHM-P2b1): detail_time KHONG vao KG, gio nghi la thuoc tinh cua ca (core khong JOIN bang nay)
check("S build_core.CATALOG_UNIQUE: phan cu == ban viet tay cu (tung o), them dung 4 bang cay moi",
      bc.CATALOG_UNIQUE[:len(CATALOG_UNIQUE_CU)] == CATALOG_UNIQUE_CU
      and [x[0] for x in bc.CATALOG_UNIQUE[len(CATALOG_UNIQUE_CU):]] == [
          "t_md_stock", "t_md_zone", "t_md_work_form", "t_md_shift_info"], bc.CATALOG_UNIQUE)
KH = getattr(bc, "KG_NODE_KHAI", None)
check("S KG_NODE_KHAI: moi bang public.t_md_* KHONG khai tay cot id (None = lay tu A)",
      KH is not None and all((x[2] is None) == x[1].startswith("public.t_md_") for x in KH), KH)
if KH is not None and b0 is not None:
    def khai_sua(i, o, v):
        k = [list(x) for x in KH]
        k[i][o] = v
        return tuple(tuple(x) for x in k)

    i_line = [x[0] for x in KH].index("line")
    i_po = [x[0] for x in KH].index("po")
    for ten, khai, chu in (
            ("khai tay id cho bang A (line)", khai_sua(i_line, 2, "line_id"), "hai nguon"),
            ("cot ma khong co trong A (line.i_code_x)", khai_sua(i_line, 3, "i_code_x"), "i_code_x"),
            ("cot ten khong co trong A (line.ten_x)", khai_sua(i_line, 4, "ten_x"), "ten_x"),
            ("bang ngoai A thieu id (po)", khai_sua(i_po, 2, None), "po"),
            ("bang t_md_* khong co trong A", khai_sua(i_line, 1, "public.t_md_khong_co"), "t_md_khong_co")):
        r, l = thu(mhm.sinh_node_source, b0, khai)
        check("S sinh_node_source: %s -> MoHinhMienLoi (nhac '%s')" % (ten, chu),
              r is None and l and l.startswith("MoHinhMienLoi") and chu in l, l or r)
    KC = getattr(bc, "CATALOG_KHAI", None)
    check("S CATALOG_KHAI: bang t_md_* chi ghi ten (cot tu A); tuple chi cho bang ngoai t_md_*",
          KC is not None and all(x.startswith("t_md_") if isinstance(x, str) else not x[0].startswith("t_md_")
                                 for x in KC), KC)
    r, l = thu(mhm.khoa_cac_bang, b0, (("t_md_line", "line_id", "i_factory_code"),))
    check("S khoa_cac_bang: khai tay khoa cho bang t_md_* -> MoHinhMienLoi", r is None and l and "hai nguon" in l, l or r)
    r, l = thu(mhm.khoa_cac_bang, b0, ("t_partner_code",))
    check("S khoa_cac_bang: bang ngoai A chi ghi ten -> MoHinhMienLoi", r is None and l and "t_partner_code" in l, l or r)
    # KG_NODE_SOURCE vong qua sinh_node_source (viet tay, id lech A) / thieu nut -> sinh_kg_tree khong im lang dung no
    NS = tuple(bc.KG_NODE_SOURCE)
    i_ns = [x[0] for x in NS].index("line")
    for ten, ns, chu in (
            ("id nut line viet tay lech A", NS[:i_ns] + ((NS[i_ns][:2] + ("line_cu",) + NS[i_ns][3:]),) + NS[i_ns + 1:],
             "lech A"),
            ("bang nut line viet tay lech A", NS[:i_ns] + ((NS[i_ns][:1] + ("public.t_md_khac",) + NS[i_ns][2:]),)
             + NS[i_ns + 1:], "lech A"),
            ("thieu nut line", NS[:i_ns] + NS[i_ns + 1:], "khong co trong KG_NODE_SOURCE")):
        r, l = thu(mhm.sinh_kg_tree, b0, ns)
        check("S sinh_kg_tree: %s -> MoHinhMienLoi (nhac '%s')" % (ten, chu),
              r is None and l and l.startswith("MoHinhMienLoi") and chu in l, l or r)

# ============================================================================================ E. e2e /analyze
d = tempfile.mkdtemp(prefix="sun_p2av2_e_")
try:
    dst = os.path.join(d, "Backend")
    shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", ".env*", "chat_test_log_*"))
    pa = os.path.join(dst, "app", "config", "luoc_do_mes.json")
    a = json.load(open(pa, encoding="utf-8"))
    doi_ten("process", "khoa_nha_may", "i_factory_code", "pfc_moi")(a)
    json.dump(a, open(pa, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    rr = subprocess.run([sys.executable, "tests/test_mhm_p2a_chat.py"], cwd=dst, capture_output=True, text=True,
                        timeout=900)
    sai = [x for x in rr.stdout.splitlines() if x.startswith("SAI")]
    print("   E test_mhm_p2a_chat tren A doi ten cot nha may PK t_md_process:", (rr.stdout.strip().splitlines()
                                                                                  or [rr.stderr[-200:]])[-1])
    for x in sai:
        print("     ", x[:200])
    check("E /analyze (phan 1) van xanh tren A doi ten (duong chat doc kg_edge, khong doi)",
          not [x for x in sai if x.startswith("SAI  1 ")] and "Traceback" not in rr.stderr, rr.stderr[-300:])
    check("E SQL canh cay (phan 2) DO ca FAC01 + DJVN1 — doc cot nha may cha tu A",
          len([x for x in sai if x.startswith("SAI  2 ")]) == 2, sai)
finally:
    shutil.rmtree(d, ignore_errors=True)

shutil.rmtree(TAM, ignore_errors=True)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
