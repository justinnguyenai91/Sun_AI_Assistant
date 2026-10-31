# -*- coding: utf-8 -*-
"""MHM-P2a tester S3 (doc lap, khong phai tac gia) — sun/MHM-P2a-s1 16b89d6c.

R. Goc re: DDL that tu backup `_data/backups/*_2026-10-21_2200.sql` (pg_restore -s ra file trong mkdtemp, KHONG noi DB).
   Bo doc DDL RIENG (theo dong, khong dung regex cua quet_luoc_do): moi bang t_md_* -> cot; moi FK -> canh. Doi chieu
   luoc_do_mes.json (A): cot cua MOI loai cap, `cot` + `cot_nha_may` cua MOI canh fk (cot nha may = cot con tro toi cot
   *factory_code cua CHA), moi FK t_md_* khong co trong A phai la canh bac cau (cha la to tien qua duong khac trong A),
   canh "ten" khong co FK. 13 canh CHEP TAY tu DDL (8 canh cay KG + 4 canh S1 noi A cu ghi nham + 1) — kiem ca chuoi
   DDL nguyen van lan A; 4 canh do trong A cu (ad542f73) dung la co cot nha may trong khoa.
T. tach_cot_nha_may theo cot CHA: FK don, FK chi cot nha may, FK ghep cha khong co *factory_code, ten con la nhung tro
   *factory_code cua cha, con ten *factory_code nhung cha khong, 2 cot tro *factory_code, dao thu tu; canh_cha_con gop
   nhieu FK cung cap. Khong co ten bang t_md_* viet tay trong quet_luoc_do (AST).
N. nap_b: A thieu canh / thieu cot_nha_may / thieu cot loai cap / lech DJVN / ban cu v1 / cot_nha_may rong / 2 cot;
   B khai lai cot_nha_may_cha (ke ca dung gia tri) / la_cuoi cot la -> MoHinhMienLoi. KG_TREE == ban viet tay cu.
J. Job dem (fixture, khong chay job): dung DUNG lenh cua buoc job (`python -m app.dw.quet_luoc_do --json <log>/
   luoc_do_mes.json --so-sanh`), DW_BACKUP_DIR = thu muc gia, pg_restore GIA tren PATH tra DDL fixture (DDL that).
   Dem 1 tren JSON v1 (A cua ad542f73): ma 6 MOT lan (phien ban 1 -> 2 + dung 4 canh doi cot); dem 2: ma 0; MES them
   cot: ma 6 kem ten; dem sau: 0; DJVN doi ten cot nha may cua cha: ma 6 kem ten + nap_b tren A moi -> MoHinhMienLoi.
H. Luat H: dot bien 1 canh KG trong A (ca hai nha may, nap_b van hop le) -> chay test_mhm_p2a_chat tren ban sao: phai do;
   ghi ro phan nao bat (phan 1 /analyze hay phan 2 SQL canh cay).
D. >= 8 dot bien ma + du lieu tren ban sao Backend trong mkdtemp: tester (P2A_CON=1: R/T/N/J) phai do.
Chay tu Backend: python tests/test_mhm_p2a_tester.py. Can pg_restore + backup 2026-10-21_2200 (khong co -> R/J ghi chu).
"""
import ast
import atexit
import copy
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
from app.dw import mo_hinh_mien as mhm  # noqa: E402
from app.dw import quet_luoc_do as qld  # noqa: E402

LA_CON = os.environ.get("P2A_CON") == "1"
GOC_P1 = "ad542f73"  # truoc P2a (A v1)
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


def nap_loi(**kw):
    """nap_b -> (b, None) | (None, thong diep MoHinhMienLoi). Loi khac lot ra ngoai (test do)."""
    try:
        return mhm.nap_b(**kw), None
    except mhm.MoHinhMienLoi as e:
        return None, str(e)


TAM = tempfile.mkdtemp(prefix="sun_p2a_t_")
atexit.register(shutil.rmtree, TAM, True)  # ca khi bo chet giua chung (A hong lam import no)
A = json.load(open(os.path.join(BACKEND, "app", "config", "luoc_do_mes.json"), encoding="utf-8"))
DUONG_B = os.path.join(BACKEND, "app", "config", "mo_hinh_mien.yaml")
B_GOC = yaml.safe_load(open(DUONG_B, encoding="utf-8"))
NM = sorted(A["nha_may"])


# ---------------------------------------------------------------------------------------------------------- bo dem
def thu_muc_backup():
    ds = [os.environ.get("DW_BACKUP_DIR", "").strip(), "/data/backups"]
    try:
        chung = subprocess.run(["git", "-C", BACKEND, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                               capture_output=True, text=True, timeout=30).stdout.strip()
        if chung:
            ds.append(os.path.join(os.path.dirname(chung), "_data", "backups"))
    except (OSError, subprocess.SubprocessError):
        pass
    ds.append(os.path.join(os.path.dirname(BACKEND), "_data", "backups"))
    for d in ds:
        if d and all(os.path.isfile(os.path.join(d, A["nha_may"][nm]["file"])) for nm in NM):
            return d, {nm: A["nha_may"][nm]["file"] for nm in NM}
    # MHM-P2a-v3: backup tren 113 xoay vong hang ngay -> tep A ghi (dem quet) mat sau mot ngay va R/J/K + 5 dot bien D
    # chi R bat duoc bi bo qua IM LANG o tang 1. Khong thay tep dung ten thi doi chieu A voi DDL cua backup MOI NHAT cung
    # nha may (luoc do -s; A phai khop luoc do MES hien tai — lech thi do, dung y "A cu -> sinh lai").
    for d in ds:
        if not (d and os.path.isdir(d)):
            continue
        moi = {nm: sorted(f for f in os.listdir(d) if re.fullmatch(r"%s_backup_\d{4}-\d{2}-\d{2}_\d{4}\.sql" % nm, f))
               for nm in NM}
        if all(moi.values()):
            tep = {nm: v[-1] for nm, v in moi.items()}
            print("GHI-CHU (khong tinh HONG): khong thay %s -> doi chieu voi backup moi nhat %s"
                  % ([A["nha_may"][nm]["file"] for nm in NM], sorted(tep.values())))
            return d, tep
    return None, None


def chuan_bi_ddl():
    """{nm: van ban DDL} tu pg_restore -s (cache qua P2A_DDL cho ban sao dot bien). None neu khong co backup."""
    d = os.environ.get("P2A_DDL")
    if d:
        return {nm: open(os.path.join(d, nm + ".sql"), encoding="utf-8").read() for nm in NM}
    bk, tep = thu_muc_backup()
    if not bk:
        return None
    out = {}
    for nm in NM:
        f = os.path.join(TAM, nm + ".sql")
        subprocess.run(["pg_restore", "-s", "-f", f, os.path.join(bk, tep[nm])], check=True,
                       timeout=600, capture_output=True)
        out[nm] = open(f, encoding="utf-8").read()
    os.environ["P2A_DDL"] = TAM
    return out


def chuan_bi_v1():
    p = os.environ.get("P2A_V1")
    if p:
        return json.load(open(p, encoding="utf-8"))
    r = subprocess.run(["git", "-C", BACKEND, "show", "%s:Backend/app/config/luoc_do_mes.json" % GOC_P1],
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        return None
    p = os.path.join(TAM, "v1.json")
    open(p, "w", encoding="utf-8").write(r.stdout)
    os.environ["P2A_V1"] = p
    return json.loads(r.stdout)


# ------------------------------------------------------------------------------------- bo doc DDL doc lap (theo dong)
_BO_DONG = ("CONSTRAINT", "PRIMARY", "UNIQUE", "CHECK", "EXCLUDE", "FOREIGN")


def doc_ddl(text):
    """-> (bang {ten: [cot]}, fk [(con, [cot con], cha, [cot cha])]). Theo dong cua pg_restore -s."""
    bang, fk = {}, []
    cur, alter = None, None
    for ln in text.split("\n"):
        if cur is not None:
            if ln.startswith(")"):
                cur = None
                continue
            s = ln.strip()
            if s and s.split()[0].upper() not in _BO_DONG:
                bang[cur].append(s.split()[0].strip('"'))
            continue
        if ln.startswith("CREATE TABLE public.") and ln.rstrip().endswith("("):
            cur = ln[len("CREATE TABLE public."):].split()[0]
            bang[cur] = []
            continue
        if ln.startswith("ALTER TABLE ONLY public."):
            alter = ln[len("ALTER TABLE ONLY public."):].split()[0]
            continue
        if alter and ln.startswith((" ", "\t")) and " FOREIGN KEY (" in ln:
            sau = ln.split(" FOREIGN KEY (", 1)[1]
            con_c, phai = sau.split(") REFERENCES ", 1)
            cha, cha_c = phai.split("(", 1)
            cha = cha.strip()
            cha = cha[len("public."):] if cha.startswith("public.") else cha
            fk.append((alter, [c.strip().strip('"') for c in con_c.split(",")], cha,
                       [c.strip().strip('"') for c in cha_c.split(")", 1)[0].split(",")]))
            continue
        if not ln.startswith((" ", "\t")):
            alter = None
    return bang, fk


def la_md(t):
    return t.startswith("t_md_") and not t.endswith("_history")


def cot_nm_cha(bang, cha):
    """Cot ma nha may cua bang cha theo DDL: ten la factory_code hoac ket thuc '_factory_code'."""
    return {c for c in bang.get(cha, []) if c == "factory_code" or c.endswith("_factory_code")}


def ky_vong_canh(bang, fk):
    """{(con, cha): (cot khoa, cot nha may)} gop moi FK giua hai bang t_md_* (khong tu tro), tinh doc lap."""
    kq = {}
    for con, cc, cha, pc in fk:
        if not (la_md(con) and la_md(cha)) or con == cha:
            continue
        fc = cot_nm_cha(bang, cha)
        nm = [c for c, p in zip(cc, pc) if p in fc]
        khoa = [c for c in cc if c not in nm]
        if not khoa:
            khoa, nm = list(cc), []
        k, n = kq.setdefault((con, cha), (set(), set()))
        k.update(khoa)
        n.update(nm)
    return kq


def den_duoc(canh_a, tu, toi, bo):
    """Co duong tu -> toi qua canh A (con -> cha), khong dung canh `bo`."""
    cha_cua = {}
    for c in canh_a:
        if (c["con"], c["cha"]) != bo:
            cha_cua.setdefault(c["con"], set()).add(c["cha"])
    di, thay = [tu], set()
    while di:
        x = di.pop()
        for y in cha_cua.get(x, ()):
            if y == toi:
                return True
            if y not in thay:
                thay.add(y)
                di.append(y)
    return False


# 13 canh CHEP TAY tu DDL backup 2026-10-21_2200 (TMS va DJVN giong nhau), nguyen van dong FOREIGN KEY
TAY = [
    ("t_md_plant", "t_md_factory", ["factory_id"], ["factory_i_factory_code"],
     "FOREIGN KEY (factory_id, factory_i_factory_code) REFERENCES public.t_md_factory(factory_id, i_factory_code)"),
    ("t_md_team", "t_md_plant", ["plant_id"], ["plant_i_factory_code"],
     "FOREIGN KEY (plant_id, plant_i_factory_code) REFERENCES public.t_md_plant(plant_id, i_factory_code)"),
    ("t_md_group", "t_md_team", ["team_id"], ["team_i_factory_code"],
     "FOREIGN KEY (team_id, team_i_factory_code) REFERENCES public.t_md_team(team_id, i_factory_code)"),
    ("t_md_part", "t_md_group", ["group_id"], ["group_i_factory_code"],
     "FOREIGN KEY (group_id, group_i_factory_code) REFERENCES public.t_md_group(group_id, i_factory_code)"),
    ("t_md_line", "t_md_part", ["part_id"], ["part_i_factory_code"],
     "FOREIGN KEY (part_id, part_i_factory_code) REFERENCES public.t_md_part(part_id, i_factory_code)"),
    ("t_md_process", "t_md_line", ["line_id"], ["line_i_factory_code"],
     "FOREIGN KEY (line_id, line_i_factory_code) REFERENCES public.t_md_line(line_id, i_factory_code)"),
    ("t_md_work_station", "t_md_process", ["process_id"], ["pr_i_factory_code"],
     "FOREIGN KEY (process_id, pr_i_factory_code) REFERENCES public.t_md_process(process_id, i_factory_code)"),
    ("t_md_equipment_id", "t_md_work_station", ["i_equipment_workstation_id"], ["workstation_i_factory_code"],
     "FOREIGN KEY (i_equipment_workstation_id, workstation_i_factory_code) REFERENCES "
     "public.t_md_work_station(workstation_id, i_factory_code)"),
    ("t_md_document_version", "t_md_material_master", ["i_material_id"], ["i_material_code"],
     "FOREIGN KEY (i_material_id, i_material_code) REFERENCES public.t_md_material_master(i_material_master_id, "
     "i_factory_code)"),
    ("t_md_daily_workforce_info", "t_md_employee_info", ["i_employee_info_id"], ["i_employee_info_code"],
     "FOREIGN KEY (i_employee_info_id, i_employee_info_code) REFERENCES public.t_md_employee_info(employee_info_id, "
     "i_factory_code)"),
    ("t_md_document_version", "t_md_document_master_data", ["i_document_master_data_id"],
     ["i_document_master_data_code"],
     "FOREIGN KEY (i_document_master_data_id, i_document_master_data_code) REFERENCES "
     "public.t_md_document_master_data(i_document_master_data_id, i_factory_code)"),
    ("t_md_factory_inspection_item", "t_md_inspection_item_detail", ["inspection_item_id"], ["factory_inspection_item"],
     "FOREIGN KEY (inspection_item_id, factory_inspection_item) REFERENCES "
     "public.t_md_inspection_item_detail(inspection_item_id, i_factory_code)"),
    ("t_md_factory_inspection_item", "t_md_material_master", ["i_material_master_id"],
     ["material_master_i_factory_code"],
     "FOREIGN KEY (i_material_master_id, material_master_i_factory_code) REFERENCES "
     "public.t_md_material_master(i_material_master_id, i_factory_code)"),
]
BON_CANH_S1 = TAY[8:12]
# BIET (khong thuoc P2a, co tu P0 — A ad542f73 cung thieu): rut_gon_bac_cau gap vong gr_planning <-> purchase_gr_plan
# (FK tro nhau) bo CA HAI canh toi cha chung (moi canh "bac cau" nho canh kia) -> 5 FK mat khoi A, cha khong den duoc.
BIET_VONG = sorted([("t_md_gr_planning", "t_md_good_receipt_plan"), ("t_md_gr_planning", "t_md_material_master"),
                    ("t_md_gr_planning", "t_md_purchase_order_detail"), ("t_md_purchase_gr_plan", "t_md_good_receipt_plan"),
                    ("t_md_purchase_gr_plan", "t_md_purchase_order_detail")])
# FK co trong DDL nhung la bac cau (equipment_id tro thang line) -> KHONG duoc la canh cua A
BAC_CAU_TAY = ("t_md_equipment_id", "t_md_line",
               "FOREIGN KEY (i_equipment_line_id, line_i_factory_code) REFERENCES public.t_md_line(line_id, i_factory_code)")

# Ban VIET TAY cu cua build_core.KG_TREE (truoc MHM-P1), chep doc lap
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

DDL = chuan_bi_ddl()
V1 = chuan_bi_v1()

# ================================================================================================ R. goc re
if DDL is None:
    print("GHI-CHU (khong tinh HONG): khong thay backup %s -> bo qua R (DDL) va J" % [A["nha_may"][n]["file"] for n in NM])
else:
    for nm in NM:
        bang, fk = doc_ddl(DDL[nm])
        a = A["nha_may"][nm]
        md = sorted(t for t in bang if la_md(t))
        check("R %s: bo doc doc lap thay bang t_md_* (%d) va FK (%d)" % (nm, len(md), len(fk)), len(md) > 50 and len(fk) > 500)
        check("R %s: tap loai cap A == bang t_md_* (khong *_history) trong DDL" % nm, sorted(a["loai_cap"]) == md,
              sorted(set(a["loai_cap"]) ^ set(md))[:10])
        lech_cot = [t for t in md if sorted(bang[t]) != a["loai_cap"].get(t, {}).get("cot")]
        check("R %s: cot cua MOI loai cap trong A == DDL (%d bang)" % (nm, len(md)), not lech_cot, lech_cot[:5])
        check("R %s: t_md_process co final_yn trong DDL va A" % nm,
              "final_yn" in bang["t_md_process"] and "final_yn" in a["loai_cap"]["t_md_process"]["cot"])
        kv = ky_vong_canh(bang, fk)
        ghep = [x for x in fk if la_md(x[0]) and la_md(x[2]) and x[0] != x[2] and len(x[1]) > 1]
        ghep_nm = [x for x in ghep if any(p in cot_nm_cha(bang, x[2]) for p in x[3])]
        print("   %s: FK t_md_*->t_md_* ghep %d, trong do co cot nha may cua cha %d; cap (con, cha) %d" % (
            nm, len(ghep), len(ghep_nm), len(kv)))
        canh_fk = [c for c in a["canh"] if c["nguon"] == "fk"]
        sai = []
        for c in canh_fk:
            k = (c["con"], c["cha"])
            if k not in kv:
                sai.append("%s>%s khong co FK" % k)
                continue
            if c["cot"] != sorted(kv[k][0]) or c["cot_nha_may"] != sorted(kv[k][1]):
                sai.append("%s>%s A %s/%s DDL %s/%s" % (k + (c["cot"], c["cot_nha_may"], sorted(kv[k][0]),
                                                                sorted(kv[k][1]))))
        check("R %s: `cot` + `cot_nha_may` cua TUNG canh fk (%d) == tinh doc lap tu DDL" % (nm, len(canh_fk)), not sai, sai[:5])
        co_nm = [c for c in canh_fk if c["cot_nha_may"]]
        print("   %s: canh fk %d, co cot_nha_may %d, canh ten %d, bo_bac_cau %d" % (
            nm, len(canh_fk), len(co_nm), len(a["canh"]) - len(canh_fk), a["bo_bac_cau"]))
        cap_a = {(c["con"], c["cha"]) for c in a["canh"]}
        thieu = sorted(k for k in kv if k not in cap_a and not den_duoc(a["canh"], k[0], k[1], k))
        check("R %s: moi FK t_md_* khong co trong A la bac cau, tru dung %d cap BIET (vong 2 bang tro nhau, co tu P0)"
              % (nm, len(BIET_VONG)), thieu == BIET_VONG, thieu)
        vong = {(c["con"], c["cha"]) for c in a["canh"]}
        check("R %s: moi cap BIET deu tu bang nam trong vong x<->y cua A" % nm,
              all(any((x, y) in vong and (y, x) in vong for y in {c["cha"] for c in a["canh"] if c["con"] == x})
                  for x, _ in BIET_VONG))
        bo_fk = len([k for k in kv if k not in cap_a])
        check("R %s: so cap FK bi bo (%d) <= bo_bac_cau cua A (%d, gom ca canh ten bi rut gon)" % (
            nm, bo_fk, a["bo_bac_cau"]), bo_fk <= a["bo_bac_cau"])
        co_fk = {(con, x) for con, cc, _c, _p in fk for x in cc}
        ten_sai = [c for c in a["canh"] if c["nguon"] == "ten" and (
            (c["con"], c["cot"][0]) in co_fk or c["cot_nha_may"] or c["cha"] not in bang)]
        check("R %s: canh 'ten' khong co FK, khong co cot_nha_may, bang cha co that" % nm, not ten_sai, ten_sai[:3])
        for con, cha, khoa, nmc, dong in TAY:
            check("R %s TAY %s>%s: dong FK co nguyen van trong DDL" % (nm, con, cha),
                  ("ALTER TABLE ONLY public.%s\n    ADD CONSTRAINT" % con) in DDL[nm] and dong in DDL[nm])
        con, cha, dong = BAC_CAU_TAY
        check("R %s TAY bac cau %s>%s: co trong DDL, KHONG la canh cua A" % (nm, con, cha),
              dong in DDL[nm] and (con, cha) not in cap_a)
for nm in NM:
    cap = {(c["con"], c["cha"]): c for c in A["nha_may"][nm]["canh"]}
    for con, cha, khoa, nmc, _d in TAY:
        c = cap.get((con, cha))
        check("R %s TAY %s>%s: A cot %s, cot_nha_may %s, nguon fk" % (nm, con, cha, khoa, nmc),
              c is not None and c["cot"] == khoa and c["cot_nha_may"] == nmc and c["nguon"] == "fk",
              c and (c["cot"], c["cot_nha_may"]))
if V1 is not None:
    for nm in NM:
        cap1 = {(c["con"], c["cha"]): c for c in V1["nha_may"][nm]["canh"]}
        for con, cha, khoa, nmc, _d in BON_CANH_S1:
            c = cap1.get((con, cha))
            check("R %s A cu %s: %s>%s ghi NHAM cot nha may vao khoa (%s)" % (nm, GOC_P1, con, cha, c and c["cot"]),
                  c is not None and c["cot"] == sorted(khoa + nmc))
        lech = [k for k, c in cap1.items()
                if k not in {(x[0], x[1]) for x in BON_CANH_S1}
                and c["cot"] != {(e["con"], e["cha"]): e for e in A["nha_may"][nm]["canh"]}.get(k, {}).get("cot")]
        check("R %s: ngoai 4 canh do, `cot` moi canh A cu == A moi" % nm, not lech, lech[:5])
        check("R %s: A cu (v1) khong giu cot loai cap / cot_nha_may" % nm,
              V1.get("phien_ban") == 1 and all("cot" not in v for v in V1["nha_may"][nm]["loai_cap"].values())
              and all("cot_nha_may" not in c for c in V1["nha_may"][nm]["canh"]))

# ================================================================================== T. tach_cot_nha_may
T = qld.tach_cot_nha_may
for ten, cot, cha, mong in (
        ("FK don", ["x_id"], ["id"], (["x_id"], [])),
        ("FK don chi cot nha may", ["factory_code"], ["i_factory_code"], (["factory_code"], [])),
        ("FK ghep, cha khong co *factory_code", ["a_id", "b_code"], ["id", "code"], (["a_id", "b_code"], [])),
        ("FK ghep dung dang MES", ["x_id", "x_i_factory_code"], ["id", "i_factory_code"], (["x_id"], ["x_i_factory_code"])),
        ("con ten la (i_x_code) tro i_factory_code cua cha", ["x_id", "i_x_code"], ["id", "i_factory_code"],
         (["x_id"], ["i_x_code"])),
        ("con ten la (factory_inspection_item) tro i_factory_code", ["inspection_item_id", "factory_inspection_item"],
         ["inspection_item_id", "i_factory_code"], (["inspection_item_id"], ["factory_inspection_item"])),
        ("con ten *factory_code nhung cha KHONG phai", ["x_id", "y_factory_code"], ["id", "plant_code"],
         (["x_id", "y_factory_code"], [])),
        ("2 cot tro *factory_code cua cha", ["x_id", "a_fc", "b_fc"], ["id", "i_factory_code", "src_factory_code"],
         (["x_id"], ["a_fc", "b_fc"])),
        ("dao thu tu (cot nha may dung dau)", ["x_fc", "x_id"], ["i_factory_code", "id"], (["x_id"], ["x_fc"])),
        ("tat ca cot tro *factory_code (khoa la ma nha may)", ["f1", "f2"], ["i_factory_code", "factory_code"],
         (["f1", "f2"], []))):
    kq = T(cot, cha)
    check("T tach_cot_nha_may %s -> %s" % (ten, mong), (list(kq[0]), list(kq[1])) == mong, kq)
bang_t = {"t_md_a": ["a_id", "i_factory_code"], "t_md_b": ["b_id", "a_id", "a_fc", "a2_id", "a2_fc", "x_factory_code"],
          "t_md_c": ["c_id", "b_id", "b_code_nm"], "ngoai": ["n_id", "i_factory_code"]}
fk_t = [("t_md_b", ["a_id", "a_fc"], "t_md_a", ["a_id", "i_factory_code"], "f1"),
        ("t_md_b", ["a2_id", "a2_fc"], "t_md_a", ["a_id", "i_factory_code"], "f2"),
        ("t_md_c", ["b_id", "b_code_nm"], "t_md_b", ["b_id", "x_factory_code"], "f3"),
        ("t_md_b", ["x_factory_code"], "ngoai", ["n_id"], "f4"),
        ("t_md_a", ["a_id", "i_factory_code"], "t_md_a", ["a_id", "i_factory_code"], "f5")]
canh_t, tu_tro_t, ngoai_t = qld.canh_cha_con(bang_t, fk_t)
check("T canh_cha_con: 2 FK cung cap gop cot + cot_nha_may",
      sorted(canh_t[("t_md_b", "t_md_a")]["cot"]) == ["a2_id", "a_id"]
      and sorted(canh_t[("t_md_b", "t_md_a")]["cot_nha_may"]) == ["a2_fc", "a_fc"], canh_t.get(("t_md_b", "t_md_a")))
check("T canh_cha_con: con b_code_nm tro x_factory_code cua cha -> cot nha may",
      canh_t[("t_md_c", "t_md_b")]["cot"] == {"b_id"} and canh_t[("t_md_c", "t_md_b")]["cot_nha_may"] == {"b_code_nm"},
      canh_t.get(("t_md_c", "t_md_b")))
check("T canh_cha_con: FK ra ngoai cot x_factory_code (cha n_id) giu la khoa",
      ngoai_t.get("t_md_b") == {"ngoai(x_factory_code)"}, dict(ngoai_t))
check("T canh_cha_con: tu tro chi ghi cot khoa", tu_tro_t.get("t_md_a") == ["a_id"], dict(tu_tro_t))
src_q = open(qld.__file__, encoding="utf-8").read()
ten_tay = sorted({n.value for n in ast.walk(ast.parse(src_q)) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                  and re.fullmatch(r"t_md_\w+", n.value)})
check("T quet_luoc_do khong co ten bang t_md_* viet tay (AST)", not ten_tay, ten_tay)
fn = [n for n in ast.walk(ast.parse(src_q)) if isinstance(n, ast.FunctionDef) and n.name == "tach_cot_nha_may"]
check("T tach_cot_nha_may xet cot CHA (zip cot, cot_cha), khong xet ten cot con",
      bool(fn) and "cot_cha" in ast.unparse(fn[0]) and "_la_cot_nha_may(c)" not in ast.unparse(fn[0]))

# ================================================================================== N. nap_b
# build_core nap B + A luc import (KG_TREE) -> A hong lam import no; ghi SAI thay vi chet ca bo
try:
    from app.dw import build_core as bc  # noqa: E402
    l_bc = None
except Exception as e:  # noqa: BLE001
    bc, l_bc = None, "%s: %s" % (type(e).__name__, str(e)[:300])
check("N import build_core (nap_b A + B trong repo luc import) khong loi", bc is not None, l_bc)
if bc is None:
    print("%s — %d loi / %d ca" % ("HONG", fails, total))
    sys.exit(1)
b0, l0 = nap_loi()
check("N nap_b A + B trong repo: khong loi", b0 is not None, l0)
if b0 is not None:
    # MHM-P2b1: KG_TREE = cay to chuc (8 hang dau, == ban cu tung o) + cay moi theo B kg.rel (kiem o test_mhm_p2b1)
    check("N sinh_kg_tree(A+B): phan cay to chuc == KG_TREE viet tay cu (tung o), toan bo == build_core",
          mhm.sinh_kg_tree(b0, bc.KG_NODE_SOURCE)[:len(KG_TREE_CU)] == KG_TREE_CU
          and mhm.sinh_kg_tree(b0, bc.KG_NODE_SOURCE) == bc.KG_TREE, mhm.sinh_kg_tree(b0, bc.KG_NODE_SOURCE))
check("N build_core.KG_TREE: phan cay to chuc == KG_TREE viet tay cu", bc.KG_TREE[:len(KG_TREE_CU)] == KG_TREE_CU)
# MHM-P2a-v3 (dang B cua P1 cuoi: kg.to_chuc.goc, canh suy tu 'chua'): to_chuc CHI co goc, canh cay khong mang cot
check("N B (repo) khong khai cot_nha_may_cha", set(B_GOC["kg"]["to_chuc"]) == {"goc"}
      and all(set(e) == {"cha", "con"} for e in mhm.canh_to_chuc(B_GOC)), B_GOC["kg"]["to_chuc"])


def ghi_a(a, ten):
    p = os.path.join(TAM, "a_%s.json" % ten)
    json.dump(a, open(p, "w", encoding="utf-8"), ensure_ascii=False)
    return p


def ghi_b(b, ten):
    p = os.path.join(TAM, "b_%s.yaml" % ten)
    yaml.safe_dump(b, open(p, "w", encoding="utf-8"), allow_unicode=True, sort_keys=False)
    return p


def canh_a(a, nm, con, cha):
    return [c for c in a["nha_may"][nm]["canh"] if c["con"] == con and c["cha"] == cha][0]


def bien_a(ten, sua):
    a = copy.deepcopy(A)
    sua(a)
    return nap_loi(duong_a=ghi_a(a, ten))


WS, PR = "t_md_work_station", "t_md_process"
CA_A = [
    ("A thieu canh process->work_station (DJVN)", lambda a: a["nha_may"]["DJVN"]["canh"].remove(
        canh_a(a, "DJVN", WS, PR)), "work_station"),
    ("A canh thieu truong cot_nha_may (TMS)", lambda a: canh_a(a, "TMS", WS, PR).pop("cot_nha_may"), "cot_nha_may"),
    ("A loai cap process thieu truong cot (TMS)", lambda a: a["nha_may"]["TMS"]["loai_cap"][PR].pop("cot"), "process"),
    ("A process mat final_yn (DJVN)", lambda a: a["nha_may"]["DJVN"]["loai_cap"][PR]["cot"].remove("final_yn"),
     "final_yn"),
    ("A lech: DJVN cot_nha_may khac TMS", lambda a: canh_a(a, "DJVN", WS, PR).update(cot_nha_may=["i_factory_code"]),
     "non-unique across factories"),
    ("A lech: DJVN cot khoa khac TMS", lambda a: canh_a(a, "DJVN", "t_md_line", "t_md_part").update(cot=["part_code"]),
     "part"),
    ("A canh cay cot_nha_may rong (ca hai)", lambda a: [canh_a(a, n, "t_md_team", "t_md_plant").update(cot_nha_may=[])
                                                         for n in NM], "team"),
    ("A canh cay 2 cot nha may (ca hai)", lambda a: [canh_a(a, n, "t_md_team", "t_md_plant").update(
        cot_nha_may=["plant_i_factory_code", "x_factory_code"]) for n in NM], "team"),
    ("A thieu nha may nao (rong)", lambda a: a["nha_may"].clear(), "LIVE"),
]
for ten, sua, chu in CA_A:
    b, l = bien_a(re.sub(r"\W+", "_", ten), sua)
    check("N %s -> MoHinhMienLoi (nhac '%s')" % (ten, chu), b is None and l and chu in l, (l or "")[:300])
if V1 is not None:
    b, l = nap_loi(duong_a=ghi_a(V1, "v1"))
    # BAI 56 REST: internal error messages are short English ("old A, regenerate: ...")
    check("N A ban cu v1 (ad542f73) -> MoHinhMienLoi kem lenh sinh lai", b is None and l and "regenerate" in l, (l or "")[:200])
for ten, sua, chu in (
        ("B khai lai cot_nha_may_cha (dung gia tri A)", lambda b: b["kg"]["to_chuc"].update(
            cot_nha_may_cha={"process": "pr_i_factory_code"}), "cot_nha_may_cha"),
        ("B khai lai cot_nha_may_cha trong canh 'chua' (dung gia tri A)",
         lambda b: [e.update(cot_nha_may_cha="pr_i_factory_code") for e in b["vai_tro_canh"]["chua"]
                    if (e["cha"], e["con"]) == ("process", "work_station")], "cot_nha_may_cha"),
        ("B la_cuoi.process.cot la", lambda b: b["kg"]["la_cuoi"]["process"].update(cot="final_yn_x"), "final_yn_x"),
        ("B cay_to_chuc canh khong co trong A", lambda b: b["vai_tro_canh"]["chua"].append({"cha": "line", "con": "plant"}),
         "plant")):
    bb = copy.deepcopy(B_GOC)
    sua(bb)
    b, l = nap_loi(duong_b=ghi_b(bb, re.sub(r"\W+", "_", ten)))
    check("N %s -> MoHinhMienLoi" % ten, b is None and l and chu in l, (l or "")[:300])

# MUSE-42-FIX round 3: exactly one extra change is allowed in dem 1, and
# only as a whole item: the MES schema change after 2026-10-22 added
# i_work_form_id / i_work_form_factory_code to t_md_daily_workforce_info,
# which adds this name-derived edge in both factories. Any other added /
# removed table, edge or column still fails the check below.
DEM1_ALLOWED_EXTRA = {
    "DJVN: them canh t_md_daily_workforce_info>t_md_work_form(ten)",
    "TMS: them canh t_md_daily_workforce_info>t_md_work_form(ten)",
}


# ================================================================================== J. job dem (fixture)
LENH = [sys.executable, "-m", "app.dw.quet_luoc_do", "--json", "{log}/luoc_do_mes.json", "--so-sanh"]


def lenh_job():
    """Lay args cua buoc quet_luoc_do tu job_dem.STEPS (khong chep tay) -> doi {log_dir}."""
    from app.dw import job_dem as jd
    st = [s for s in jd.STEPS if s.name == jd.LUOC_DO_STEP][0]
    return st.module, list(st.args)


if DDL is not None:
    mod, args = lenh_job()
    check("J buoc job dem = quet_luoc_do --json {log_dir}/luoc_do_mes.json --so-sanh",
          mod == "quet_luoc_do" and args == ["--json", "{log_dir}/luoc_do_mes.json", "--so-sanh"], (mod, args))
    jd_dir = tempfile.mkdtemp(prefix="sun_p2a_job_", dir=TAM)
    dest, log, fix, binp = (os.path.join(jd_dir, x) for x in ("backups", "logs", "fix", "bin"))
    for d in (dest, log, fix, binp):
        os.makedirs(d)
    for nm in NM:
        open(os.path.join(dest, A["nha_may"][nm]["file"]), "w").close()
        open(os.path.join(fix, nm + ".sql"), "w", encoding="utf-8").write(DDL[nm])
    gia = os.path.join(binp, "pg_restore")
    open(gia, "w").write('#!/bin/sh\n# pg_restore GIA (fixture tester P2a): -s -> DDL fixture theo ten file; khac -> rong\n'
                         'for a; do cuoi="$a"; done\n'
                         'case " $* " in *" -s "*) b=$(basename "$cuoi"); cat "$P2A_FIX/${b%%_backup_*}.sql";; esac\n'
                         'exit 0\n')
    os.chmod(gia, os.stat(gia).st_mode | stat.S_IXUSR)
    env = dict(os.environ, DW_BACKUP_DIR=dest, P2A_FIX=fix, PATH=binp + os.pathsep + os.environ.get("PATH", ""))
    jf = os.path.join(log, "luoc_do_mes.json")

    def dem():
        r = subprocess.run([sys.executable, "-m", "app.dw." + mod] + [x.format(log_dir=log) for x in args], cwd=BACKEND,
                           env=env, capture_output=True, text=True, timeout=900)
        kq = [x for x in r.stdout.splitlines() if x.startswith("KET QUA:")]
        return r.returncode, (kq[-1] if kq else r.stdout[-200:] + r.stderr[-300:])

    def muc(line):
        return line.split(" — ", 1)[1].split("; ") if " — " in line else []

    if V1 is not None:
        json.dump(V1, open(jf, "w", encoding="utf-8"))
        rc, line = dem()
        m = muc(line)
        doi = {nm: sorted(x for x in m if x.startswith(nm + ": doi cot canh ")) for nm in NM}
        mong = sorted("%s>%s cot [%s] -> [%s]" % (con, cha, ",".join(sorted(k + n)), ",".join(k))
                      for con, cha, k, n, _d in BON_CANH_S1)
        check("J dem 1 (A dem truoc = v1 ad542f73): ma 6 (%s)" % rc, rc == qld.EXIT_DOI, line[:300])
        check("J dem 1: bao 'phien ban JSON 1 -> 2'", "phien ban JSON 1 -> 2" in m, m[:3])
        for nm in NM:
            ds = doi[nm][0][len(nm + ": doi cot canh "):].split(", ") if doi[nm] else []
            gop, cur = [], ""
            for x in ds:  # tach lai theo canh (moi muc co dang con>cha truong [..] -> [..])
                cur = x if not cur else cur + ", " + x
                if cur.count("[") == 2 and cur.endswith("]") and cur.count("]") == 2:
                    gop.append(cur)
                    cur = ""
            check("J dem 1 %s: doi cot canh DUNG 4 canh S1 (%d)" % (nm, len(gop)), sorted(gop) == mong, gop)
        lot = [x for x in m if not (x.startswith("phien ban") or " doi cot canh " in x or x in DEM1_ALLOWED_EXTRA)]
        check("J dem 1: MES 2026-10-22 workforce>work_form(ten) edge present in both factories",
              all(x in m for x in DEM1_ALLOWED_EXTRA), m)
        check("J dem 1: khong bao gi khac (them/mat bang, canh, cot)", not lot, lot[:3])
        rc, line = dem()
        check("J dem 2: ma 0, 'luoc do khong doi' (%s)" % rc, rc == 0 and "luoc do khong doi" in line, line[:200])
    else:
        print("GHI-CHU (khong tinh HONG): khong doc duoc A %s -> bo qua dem 1 v1" % GOC_P1)
        rc, line = dem()
    moi = json.load(open(jf, encoding="utf-8"))
    rg = [(nm, t) for nm in NM for t in A["nha_may"][nm]["loai_cap"]
          if moi["nha_may"][nm]["loai_cap"].get(t, {}).get("cot") != A["nha_may"][nm]["loai_cap"][t]["cot"]]
    rc_ = [nm for nm in NM if [{k: c[k] for k in ("con", "cha", "cot", "cot_nha_may", "nguon")}
                               for c in moi["nha_may"][nm]["canh"]] != A["nha_may"][nm]["canh"]]
    check("J A sinh lai tu backup == A trong repo (cot loai cap, canh) — A khong sua tay", not rg and not rc_,
          (rg[:3], rc_))
    b, l = nap_loi(duong_a=jf)
    check("J A sinh lai -> nap_b + KG_TREE == ban cu",
          b is not None and mhm.sinh_kg_tree(b, bc.KG_NODE_SOURCE)[:len(KG_TREE_CU)] == KG_TREE_CU
          and mhm.sinh_kg_tree(b, bc.KG_NODE_SOURCE) == bc.KG_TREE, l)   # MHM-P2b1: + cay moi
    for nm in NM:
        open(os.path.join(fix, nm + ".sql"), "w", encoding="utf-8").write(DDL[nm].replace(
            "CREATE TABLE public.t_md_process (\n", "CREATE TABLE public.t_md_process (\n    cot_moi_p2a text,\n", 1))
    rc, line = dem()
    m = muc(line)
    check("J MES them cot t_md_process: ma 6 (%s)" % rc, rc == qld.EXIT_DOI, line[:200])
    check("J MES them cot: KET QUA co ten cot o ca hai nha may",
          all("%s: them cot t_md_process.cot_moi_p2a" % nm in m for nm in NM), m)
    check("J MES them cot: chi bao them cot", len(m) == len(NM), m)
    rc, line = dem()
    check("J dem sau khi them cot: ma 0 (%s)" % rc, rc == 0 and "luoc do khong doi" in line, line[:200])
    dj = open(os.path.join(fix, "DJVN.sql"), encoding="utf-8").read()
    open(os.path.join(fix, "DJVN.sql"), "w", encoding="utf-8").write(re.sub(r"\bpr_i_factory_code\b", "pr_fc_doi_ten", dj))
    rc, line = dem()
    m = muc(line)
    check("J DJVN doi ten cot nha may cua cha (pr_i_factory_code): ma 6 (%s)" % rc, rc == qld.EXIT_DOI, line[:200])
    check("J DJVN doi ten: bao doi cot_nha_may canh work_station>process kem ten cu/moi",
          any(x.startswith("DJVN: doi cot canh") and "t_md_work_station>t_md_process cot_nha_may [pr_i_factory_code] -> "
              "[pr_fc_doi_ten]" in x for x in m), m)
    check("J DJVN doi ten: bao mat/them cot t_md_work_station",
          any(x.startswith("DJVN: mat cot") and "t_md_work_station.pr_i_factory_code" in x for x in m)
          and any(x.startswith("DJVN: them cot") and "t_md_work_station.pr_fc_doi_ten" in x for x in m), m)
    check("J DJVN doi ten: TMS khong bao gi", not [x for x in m if x.startswith("TMS")], m)
    b, l = nap_loi(duong_a=jf)
    check("J A dem DJVN doi ten -> nap_b MoHinhMienLoi (khong dung KG sai im lang)",
          b is None and l and "process -> work_station" in l, (l or "")[:300])

# ================================================================================== K. cham giai phap (S2 19:13)
# KG_TREE = (con, bang con, id con, fk cha trong con, nha may cha trong con, cha, bang cha, id cha). P2a lay o 4, 5 tu A;
# o 3, 8 (va cot nha may CUA CHA, chu "i_factory_code" trong _kg_edge_src_sql) van tu KG_NODE_SOURCE / chu viet tay.
# FK trong DDL noi ca hai phia -> doi chieu DDL; A khong giu phia cha -> bo cot do khoi A thi nap_b phai bao.
# Chi ban goc: ban con (P2A_CON) bo qua de dot bien D khong do "san" vi K.
# MHM-P2a-v3: phan doi chieu DDL cua K di cung duong "khong co backup -> bo qua" nhu R/J (truoc: DDL None -> TypeError,
# ca bo sap); co backup thi kiem y nhu cu.
if not LA_CON and DDL is None:
    print("GHI-CHU (khong tinh HONG): khong thay backup -> bo qua phan doi chieu DDL cua K (FK DDL, khai quat khop FK DDL)")
if not LA_CON:
    for nm in (NM if DDL is not None else ()):
        _b, fk = doc_ddl(DDL[nm])
        for c_t, c_tab, c_id, c_pid, c_pfc, p_t, p_tab, p_id in bc.KG_TREE:
            khop = [(cc, pc) for con, cc, cha, pc in fk
                    if con == c_tab and cha == p_tab and sorted(cc) == sorted([c_pid, c_pfc])]
            phia_cha = dict(zip(*khop[0])) if khop else {}
            check("K %s KG_TREE %s>%s: FK DDL (%s, %s) -> %s(%s, i_factory_code)" % (nm, c_t, p_t, c_pid, c_pfc, p_tab, p_id),
                  phia_cha.get(c_pid) == p_id and phia_cha.get(c_pfc) == "i_factory_code", khop)
            check("K %s cot id con %s.%s co trong A" % (nm, c_tab, c_id),
                  c_id in (A["nha_may"][nm]["loai_cap"][c_tab].get("cot") or []))

    def bo_cot_a(bang, cot):
        def sua(a):
            for n in NM:
                a["nha_may"][n]["loai_cap"][bang]["cot"].remove(cot)
        return sua

    for ten, sua, chu in (
            ("A mat cot id CHA t_md_process.process_id (FK work_station tro toi)", bo_cot_a(PR, "process_id"),
             "process_id"),
            ("A mat cot id nut t_md_work_station.workstation_id", bo_cot_a(WS, "workstation_id"), "workstation_id")):
        b, l = bien_a(re.sub(r"\W+", "_", ten), sua)
        kt = mhm.sinh_kg_tree(b, bc.KG_NODE_SOURCE) if b is not None else None
        check("K PHAI SUA: %s -> MoHinhMienLoi (nhac '%s')" % (ten, chu), b is None and l and chu in l,
              "nap_b KHONG loi; KG_TREE van dung cot da mat: %s" % [x for x in (kt or ()) if chu in x])

    # Khai quat (dau vao khac ca S1 viet): canh vai_tro ngoai cay KG — cot fk + cot nha may lay tu A, mot cot, khop DDL
    _l, canh_tat = mhm._loai_a(A)
    ngoai = [(vai, e["cha"], e["con"]) for vai in ("chua", "phan_loai", "tham_chieu") for e in B_GOC["vai_tro_canh"][vai]
             if {"cha": e["cha"], "con": e["con"]} not in [{"cha": x["cha"], "con": x["con"]} for x in mhm.canh_to_chuc(B_GOC)]]
    check("K khai quat: >= 3 canh vai tro ngoai cay KG", len(ngoai) >= 3, ngoai)
    for vai, cha, con in ngoai:
        r = [mhm._cot_canh_a(canh_tat, cha, con, t) for t in ("cot", "cot_nha_may")]
        ok_ddl = True
        for nm in (NM if DDL is not None else ()):
            _b, fk = doc_ddl(DDL[nm])
            ok_ddl &= any(cc_ == "t_md_" + con and ch == "t_md_" + cha and r[0][0] in cc and r[1][0] in cc
                          and dict(zip(cc, pc)).get(r[1][0], "").endswith("factory_code")
                          for cc_, cc, ch, pc in fk) if not (r[0][1] or r[1][1]) else False
        check("K khai quat %s %s>%s: cot %s / nha may %s tu A, khop FK DDL" % (vai, cha, con, r[0][0], r[1][0]),
              not (r[0][1] or r[1][1]) and ok_ddl, [x[1] for x in r])

# ================================================================================== H + D (chi ban goc)
DOT = {
    # --- ma
    "tach theo ten cot CON (luat cu)": [("app/dw/quet_luoc_do.py", "if _la_cot_nha_may(p)]", "if _la_cot_nha_may(c)]")],
    "tach: khoa rong khong quay ve ca FK": [("app/dw/quet_luoc_do.py", "return (khoa, nha_may) if khoa else (list(cot), [])",
                                             "return (khoa, nha_may)")],
    "canh khong giu cot_nha_may": [("app/dw/quet_luoc_do.py", 'v["cot_nha_may"].update(cot_nm)', "pass")],
    "ve_json bo cot loai cap": [("app/dw/quet_luoc_do.py", ', "cot": sorted(k["bang"][b])}', "}")],
    "so_sanh bo so cot_nha_may": [("app/dw/quet_luoc_do.py", 'for truong in ("cot", "cot_nha_may"):',
                                   'for truong in ("cot",):')],
    "so_sanh bo them/mat cot": [("app/dw/quet_luoc_do.py", '("them cot", cot_b - cot_a), ("mat cot", cot_a - cot_b), ',
                                 "")],
    "so_sanh khong bao doi phien ban": [("app/dw/quet_luoc_do.py", 'if cu.get("phien_ban") != moi.get("phien_ban"):',
                                         "if False:")],
    # MHM-P2a-v3: B chan cot_nha_may_cha bang SCHEMA (khoa la) -> dot bien = SCHEMA cho phep khai lai
    "nap_b khong chan cot_nha_may_cha": [("app/dw/mo_hinh_mien.py", '"to_chuc": OBJ({"goc": LOAI}),',
                                          '"to_chuc": OBJ({"goc": LOAI}, {"cot_nha_may_cha": DICT(STR_NE, STR_NE)}),')],
    "nap_b khong so giua nha may": [("app/dw/mo_hinh_mien.py", "if len(ds[0]) != 1 or any(v != ds[0] for v in ds):",
                                     "if len(ds[0]) != 1:")],
    "nap_b khong kiem la_cuoi.cot": [("app/dw/mo_hinh_mien.py", 'elif v["cot"] not in tap[k]:', "elif False:")],
    # --- du lieu
    "A: 4 canh S1 quay ve khoa cu": "A4",
    "A: DJVN process mat final_yn": "AF",
    "A: line mat 1 cot (lech DDL)": "AL",
    # MHM-P2a-v3: dang B P1 cuoi (to_chuc.goc) -> khai lai cot_nha_may_cha duoi to_chuc (dung gia tri A)
    "B: khai lai cot_nha_may_cha": [("app/config/mo_hinh_mien.yaml", "  to_chuc:\n    goc: factory\n",
                                     "  to_chuc:\n    goc: factory\n    cot_nha_may_cha: {process: pr_i_factory_code}\n")],
}


def sua_a(p, kieu):
    a = json.load(open(p, encoding="utf-8"))
    for nm in NM:
        if kieu == "A4":
            for con, cha, k, n, _d in BON_CANH_S1:
                c = canh_a(a, nm, con, cha)
                c["cot"], c["cot_nha_may"] = sorted(k + n), []
        elif kieu == "AF" and nm == "DJVN":
            a["nha_may"][nm]["loai_cap"][PR]["cot"].remove("final_yn")
        elif kieu == "AL":
            a["nha_may"][nm]["loai_cap"]["t_md_line"]["cot"].pop()
    json.dump(a, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)


def ban_sao(tien_to):
    d = tempfile.mkdtemp(prefix=tien_to)
    dst = os.path.join(d, "Backend")
    shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", ".env*", "chat_test_log_*"))
    return d, dst


def ap(dst, sua):
    if isinstance(sua, str):
        sua_a(os.path.join(dst, "app", "config", "luoc_do_mes.json"), sua)
        return None
    for f, a, b in sua:
        p = os.path.join(dst, f)
        s = open(p, encoding="utf-8").read()
        if s.count(a) != 1:
            return "moc %r xuat hien %d lan trong %s" % (a[:60], s.count(a), f)
        open(p, "w", encoding="utf-8").write(s.replace(a, b))
    return None


if not LA_CON:
    # ---- H: dot bien 1 canh KG trong A (ca hai nha may, nap_b van hop le) -> test_mhm_p2a_chat phai do
    d, dst = ban_sao("sun_p2a_h_")
    try:
        p = os.path.join(dst, "app", "config", "luoc_do_mes.json")
        a = json.load(open(p, encoding="utf-8"))
        for nm in NM:
            canh_a(a, nm, WS, PR)["cot_nha_may"] = ["i_factory_code"]
        json.dump(a, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
        r = subprocess.run([sys.executable, "tests/test_mhm_p2a_chat.py"], cwd=dst, capture_output=True, text=True,
                           timeout=900)
        sai = [x for x in r.stdout.splitlines() if x.startswith("SAI")]
        print("   H test_mhm_p2a_chat tren A dot bien:", (r.stdout.strip().splitlines() or [r.stderr[-200:]])[-1])
        for x in sai:
            print("     ", x[:200])
        check("H dot bien canh KG work_station>process (cot_nha_may -> i_factory_code) -> test_mhm_p2a_chat DO",
              r.returncode != 0 and bool(sai), r.stdout[-300:] + r.stderr[-300:])
        p1 = [x for x in sai if x.startswith("SAI  1 ")]
        p2 = [x for x in sai if x.startswith("SAI  2 ")]
        print("GHI-CHU H (khong tinh HONG): phan 1 (/analyze -> hoi_sau, dau van tay SQL chat) %s; phan 2 (SQL canh cay "
              "_kg_edge_src_sql, goi thang build_core) %s" % ("DO %d" % len(p1) if p1 else "VAN XANH",
                                                              "DO %d" % len(p2) if p2 else "VAN XANH"))
    finally:
        shutil.rmtree(d, ignore_errors=True)

    # ---- D: dot bien ma + du lieu -> tester (R/T/N/J) phai do
    con_env = dict(os.environ, P2A_CON="1")
    # Only section R (A vs backup DDL) can catch these: scanner mutations and A drifting from the DDL.
    # Without a backup R is skipped, so they are skipped too and named on a note (never a silent DAT).
    need_ddl = {"ve_json bo cot loai cap", "so_sanh bo so cot_nha_may", "so_sanh bo them/mat cot",
                "so_sanh khong bao doi phien ban", "A: line mat 1 cot (lech DDL)"} & set(DOT)
    if DDL is None and need_ddl:
        print("GHI-CHU (khong tinh HONG): thieu backup -> bo qua %d dot bien chi R bat duoc: %s"
              % (len(need_ddl), sorted(need_ddl)))
    for ten, sua in DOT.items():
        if DDL is None and ten in need_ddl:
            continue
        d, dst = ban_sao("sun_p2a_db_")
        try:
            loi = ap(dst, sua)
            if loi:
                check("D %s: ap duoc" % ten, False, loi)
                continue
            r = subprocess.run([sys.executable, "tests/test_mhm_p2a_tester.py"], cwd=dst, env=con_env,
                               capture_output=True, text=True, timeout=1800)
            sai = [x for x in r.stdout.splitlines() if x.startswith("SAI")]
            check("D dot bien '%s' -> tester do (%d SAI)" % (ten, len(sai)), r.returncode != 0 and bool(sai),
                  r.stdout[-300:] + r.stderr[-300:])
            if sai:
                print("      vd:", sai[0][:160])
        finally:
            shutil.rmtree(d, ignore_errors=True)

shutil.rmtree(TAM, ignore_errors=True)
# When the backup is missing, R/J/K sections were skipped: say so on the
# result line itself (run_all only shows the tail), never as a bare DAT.
if DDL is None:
    print("%s — %d loi / %d ca (BO QUA R/J/K: thieu backup)" % ("DAT" if not fails else "HONG", fails, total))
else:
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
